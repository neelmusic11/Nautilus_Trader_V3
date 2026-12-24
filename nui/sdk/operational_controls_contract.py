"""Pure PF7.2/PF7.3 security, health, and alert contract evaluators.

The functions in this module validate already-observed evidence and return
immutable, explicit records. They do not authenticate a request, contact a
service, persist a receipt, dispatch a command, calculate accounting, or
perform an operational repair.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
import math
import re
from typing import Any


SECURITY_CONTRACT_ID = "V4-PF7.2"
OBSERVABILITY_CONTRACT_ID = "V4-PF7.3"
SCHEMA_VERSION = "1.0.0"

_ALLOWED_PROXY_VERBS = frozenset({"GET", "HEAD"})
_ROLE_ACTIONS = {
    ("viewer", "declared_read_scope"): frozenset({"GET", "HEAD"}),
    ("operator", "assigned_strategy_scope"): frozenset({"pause", "resume", "reduce"}),
    ("recovery_operator", "assigned_recovery_scope"): frozenset({"reconcile", "restore_prepare"}),
    ("authority_operator", "assigned_authority_scope"): frozenset({"authority_transfer"}),
    ("restore_operator", "assigned_restore_scope"): frozenset({"restore"}),
    ("incident_operator", "assigned_strategy_scope"): frozenset(
        {"remove_or_undeploy", "force_exit_or_flatten"}
    ),
    ("credential_admin", "assigned_account_scope"): frozenset({"credential_rotation"}),
    ("approver", "separate_approval_scope"): frozenset({"approve_two_person_action"}),
}
_TWO_PERSON_ACTIONS = frozenset(
    {
        "authority_transfer",
        "restore",
        "remove_or_undeploy",
        "force_exit_or_flatten",
        "credential_rotation",
    }
)
_DURABLE_OPERATION_ACTIONS = frozenset(
    {"reconcile", "restore_prepare", "restore", "remove_or_undeploy"}
)
_PROBE_STATES = frozenset({"healthy", "ready", "not_ready", "unknown", "failed"})
_FRESHNESS_STATES = frozenset({"fresh", "stale", "unknown", "error"})
_OPERATION_STATES = frozenset({"known", "unknown", "failed"})
_ALERT_SEVERITIES = frozenset({"critical", "high", "medium", "low"})
_DELIVERY_RESULTS = frozenset({"delivered", "failed"})
_ESCALATION_RESULTS = frozenset({"delivered", "failed", "not_required"})


def _mapping(name: str, value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    return value


def _text(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text")
    return value


def _bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be boolean")
    return value


def _non_negative_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _bounded_number(name: str, value: Any, *, upper: float) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or value < 0
        or value > upper
        or not math.isfinite(value)
    ):
        raise ValueError(f"{name} must be a number between 0 and {upper}")
    return float(value)


def _text_list(name: str, value: Any) -> list[str]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError(f"{name} must be a list")
    result = [_text(f"{name} item", item) for item in value]
    if len(set(result)) != len(result):
        raise ValueError(f"{name} must not contain duplicates")
    return result


def _required_mapping_fields(
    name: str, value: Mapping[str, Any], fields: set[str], *, optional: tuple[str, ...] = ()
) -> None:
    keys = set(value)
    missing = fields - keys
    if missing:
        raise ValueError(f"{name} is missing fields: {sorted(missing)}")
    if keys.difference(fields, optional):
        raise ValueError(f"{name} contains unsupported fields")


def _mark_target_view(target: dict[str, Any]) -> None:
    # JSON erases the distinction between a mapping view and a plain object.
    # Keep the rejected identity visible without emitting a reusable binding.
    if isinstance(target, _CapturedView) or isinstance(target.get("labels"), _CapturedView):
        target.setdefault("invalid_evidence", "non_plain_target")


def _authorization_record(
    *,
    request: Mapping[str, Any],
    principal: str,
    scope: str,
    action: str,
    target: Mapping[str, Any],
    operation: Mapping[str, Any],
    decision: str,
    reason: str,
) -> dict[str, Any]:
    # Copy the graph once so shared approval targets and subtrees stay shared.
    receipt_target, approvals = deepcopy((target, request["approvals"]))
    _mark_target_view(receipt_target)
    for approval in approvals:
        if isinstance(approval.get("target"), dict):
            _mark_target_view(approval["target"])
    return {
        "contract": SECURITY_CONTRACT_ID,
        "schema_version": SCHEMA_VERSION,
        "decision": decision,
        "reason": reason,
        "principal": principal,
        "subject_id": request.get("subject_id") if _identity(request.get("subject_id")) else None,
        "scope": scope,
        "action": action,
        "target": receipt_target,
        "operation": deepcopy(dict(operation)),
        "approvals": approvals,
        "session": {
            key: deepcopy(request["session"][key])
            for key in (
                "tls",
                "httponly",
                "csrf_valid",
                "reauth_age_ms",
                "token_visible_to_js",
                "session_rotation",
            )
        },
        "server_side": True,
        "proxy_verb": _text("proxy_verb", request["proxy_verb"]).upper(),
        "venue_mutation": False,
        "auto_remediation": False,
    }


def _identity(value: Any) -> bool:
    # Canonical synthetic identifiers; no alias, case or whitespace folding.
    return type(value) is str and re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", value) is not None


def _immutable_target(value: Any) -> bool:
    if type(value) is not dict or set(value) != {
        "project_id", "container_id", "image_digest", "labels"
    }:
        return False
    labels = value["labels"]
    return bool(
        _identity(value["project_id"])
        and type(value["container_id"]) is str
        and value["container_id"] != "0" * 64
        and re.fullmatch(r"[0-9a-f]{64}", value["container_id"])
        and type(value["image_digest"]) is str
        and value["image_digest"] != "sha256:" + "0" * 64
        and re.fullmatch(r"sha256:[0-9a-f]{64}", value["image_digest"])
        and type(labels) is dict
        and set(labels) == {"account_uid", "strategy_id"}
        and all(_identity(item) for item in labels.values())
    )


def _approval_bound(row, subject, action, operation, target):
    return (
        _identity(row["approver_id"])
        and _identity(row["approval_id"])
        and _immutable_target(row.get("target"))
        and row == {
            "approver_id": row["approver_id"],
            "approval_id": row["approval_id"],
            "action": action,
            "operation_id": operation["operation_id"],
            "subject_id": subject,
            "target_key": f"{target['project_id']}/{target['container_id']}",
            "target": target,
        }
    )


class _CapturedView(dict):
    """Detached mapping view, deliberately not a plain dict for _immutable_target."""


def _capture_evidence(family: str, request: Mapping[str, Any], companion: Any = None):
    # A Mapping can be a live view. Validate and report the same observations,
    # including nested targets and receipts, rather than reading its fields again later.
    # Keep the source alive too: a view may yield short-lived containers.
    snapshots: dict[int, tuple[Any, Any, int]] = {}

    # Maximum five containers: a strategy lease or an approval target's labels.
    def capture(value: Any, remaining: int = 5) -> tuple[Any, int]:
        mapping = isinstance(value, Mapping)
        if not mapping and (not isinstance(value, Sequence) or isinstance(value, (str, bytes))):
            return value, 0
        key_id = id(value)
        if key_id in snapshots:
            _, previous, height = snapshots[key_id]
            if previous is None:
                raise ValueError(f"cyclic {family} evidence")
            if height > remaining:
                raise ValueError(f"{family} evidence is too deep")
            return previous, height
        if not remaining:
            raise ValueError(f"{family} evidence is too deep")
        snapshots[key_id] = (value, None, 0)
        height = 1
        observed: Any = {} if mapping else []
        if mapping and type(value) is not dict:
            observed = _CapturedView()
        for key, item in (value.items() if mapping else enumerate(value)):
            if mapping and key in observed:
                raise ValueError(f"duplicate {family} evidence field")
            child, child_height = capture(item, remaining - 1)
            height = max(height, child_height + 1)
            if mapping:
                observed[key] = child
            else:
                observed.append(child)
        snapshots[key_id] = (value, observed, height)
        return observed, height

    request_map, _ = capture(_mapping("request", request))
    independent, _ = capture(companion)
    return request_map, independent


def evaluate_authorization(
    request: Mapping[str, Any], *, expected_target: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Evaluate already-observed authorization evidence fail-closed.

    This is a policy-evidence evaluator, not an authentication or request
    middleware implementation. Every decision is explicit and copied.
    """

    request_map, expected_target = _capture_evidence("policy", request, expected_target)
    _required_mapping_fields(
        "request",
        request_map,
        {
            "principal",
            "scope",
            "scope_match",
            "action",
            "server_policy_evaluated",
            "proxy_verb",
            "target",
            "target_match",
            "session",
            "approvals",
            "operation",
        },
        optional=("subject_id",),  # Missing actor evidence gets a typed scope denial.
    )
    principal = _text("principal", request_map["principal"])
    scope = _text("scope", request_map["scope"])
    action = _text("action", request_map["action"])
    scope_match = _bool("scope_match", request_map["scope_match"])
    server_policy_evaluated = _bool(
        "server_policy_evaluated", request_map["server_policy_evaluated"]
    )
    proxy_verb = _text("proxy_verb", request_map["proxy_verb"]).upper()
    target = _mapping("target", request_map["target"])
    _text("target.project_id", target.get("project_id"))
    target_has_immutable_id = "container_id" in target
    if not target_has_immutable_id:
        _text("target.name", target.get("name"))
    else:
        _text("target.container_id", target.get("container_id"))
        _text("target.image_digest", target.get("image_digest"))
        labels = _mapping("target.labels", target.get("labels"))
        if not labels:
            raise ValueError("target.labels must not be empty")
    target_match = _bool("target_match", request_map["target_match"])
    session = _mapping("session", request_map["session"])
    _required_mapping_fields(
        "session",
        session,
        {
            "tls",
            "httponly",
            "csrf_valid",
            "reauth_age_ms",
            "token_visible_to_js",
            "session_rotation",
        },
    )
    tls = _bool("session.tls", session["tls"])
    httponly = _bool("session.httponly", session["httponly"])
    csrf_valid = _bool("session.csrf_valid", session["csrf_valid"])
    reauth_age_ms = _non_negative_int("session.reauth_age_ms", session["reauth_age_ms"])
    token_visible_to_js = _bool(
        "session.token_visible_to_js", session["token_visible_to_js"]
    )
    session_rotation = _text("session.session_rotation", session["session_rotation"])
    approvals = request_map["approvals"]
    if isinstance(approvals, (str, bytes)) or not isinstance(approvals, Sequence):
        raise ValueError("approvals must be a list")
    approval_records = []
    for index, approval in enumerate(approvals):
        approval_map = _mapping(f"approvals[{index}]", approval)
        approval_records.append(
            {
                "approver_id": _text(
                    f"approvals[{index}].approver_id", approval_map.get("approver_id")
                ),
                "approval_id": _text(
                    f"approvals[{index}].approval_id", approval_map.get("approval_id")
                ),
                "action": _text(
                    f"approvals[{index}].action", approval_map.get("action")
                ),
                "target_key": _text(
                    f"approvals[{index}].target_key", approval_map.get("target_key")
                ),
            }
        )
    operation = _mapping("operation", request_map["operation"])
    _required_mapping_fields(
        "operation", operation, {"operation_id", "durable", "manager_restart_behavior"}
    )
    operation_copy = {
        "operation_id": _text("operation.operation_id", operation["operation_id"]),
        "durable": _bool("operation.durable", operation["durable"]),
        "manager_restart_behavior": _text(
            "operation.manager_restart_behavior", operation["manager_restart_behavior"]
        ),
    }

    if not server_policy_evaluated:
        return _authorization_record(
            request=request_map,
            principal=principal,
            scope=scope,
            action=action,
            target=target,
            operation=operation_copy,
            decision="DENY",
            reason="DENY_CLIENT_ONLY_AUTHORIZATION",
        )
    subject = request_map.get("subject_id")
    if (
        not scope_match
        or not _identity(subject)
        or action not in _ROLE_ACTIONS.get((principal, scope), ())
        or (action in _ALLOWED_PROXY_VERBS and action != proxy_verb)
    ):
        return _authorization_record(
            request=request_map,
            principal=principal,
            scope=scope,
            action=action,
            target=target,
            operation=operation_copy,
            decision="DENY",
            reason="DENY_SCOPE_MISMATCH",
        )
    if not target_has_immutable_id:
        return _authorization_record(
            request=request_map,
            principal=principal,
            scope=scope,
            action=action,
            target=target,
            operation=operation_copy,
            decision="DENY",
            reason="DENY_ARBITRARY_NAME_TARGET",
        )
    if (
        not target_match
        or not _immutable_target(target)
        or not _immutable_target(expected_target)
        or target != expected_target
    ):
        return _authorization_record(
            request=request_map,
            principal=principal,
            scope=scope,
            action=action,
            target=target,
            operation=operation_copy,
            decision="DENY",
            reason="DENY_TARGET_MISMATCH",
        )
    if proxy_verb not in _ALLOWED_PROXY_VERBS:
        return _authorization_record(
            request=request_map,
            principal=principal,
            scope=scope,
            action=action,
            target=target,
            operation=operation_copy,
            decision="DENY",
            reason="DENY_UNAPPROVED_PROXY_VERB",
        )
    if (
        not tls
        or not httponly
        or not csrf_valid
        or reauth_age_ms > 300_000
        or session_rotation != "on_auth_and_privilege_change"
    ):
        return _authorization_record(
            request=request_map,
            principal=principal,
            scope=scope,
            action=action,
            target=target,
            operation=operation_copy,
            decision="DENY",
            reason="DENY_SESSION_OR_CSRF_OR_REAUTH_FAILURE",
        )
    if token_visible_to_js:
        return _authorization_record(
            request=request_map,
            principal=principal,
            scope=scope,
            action=action,
            target=target,
            operation=operation_copy,
            decision="DENY",
            reason="DENY_TOKEN_EXPOSURE",
        )
    if not _identity(operation_copy["operation_id"]):
        return _authorization_record(
            request=request_map,
            principal=principal,
            scope=scope,
            action=action,
            target=target,
            operation=operation_copy,
            decision="DENY",
            reason="DENY_INVALID_OPERATION_ID",
        )
    if action in _TWO_PERSON_ACTIONS:
        approver_ids = [item["approver_id"] for item in approval_records]
        approval_ids = [item["approval_id"] for item in approval_records]
        if (
            len(approval_records) < 2
            or len(set(approver_ids)) != len(approver_ids)
            or len(set(approval_ids)) != len(approval_ids)
            or subject in approver_ids
            or not all(
                _approval_bound(row, subject, action, operation_copy, target)
                for row in approvals
            )
        ):
            return _authorization_record(
                request=request_map,
                principal=principal,
                scope=scope,
                action=action,
                target=target,
                operation=operation_copy,
                decision="DENY",
                reason="DENY_INCOMPLETE_TWO_PERSON_APPROVAL",
            )
    if action in _DURABLE_OPERATION_ACTIONS and (
        not operation_copy["durable"]
        or operation_copy["manager_restart_behavior"]
        not in {"resume_or_unknown", "durable"}
    ):
        return _authorization_record(
            request=request_map,
            principal=principal,
            scope=scope,
            action=action,
            target=target,
            operation=operation_copy,
            decision="DENY",
            reason="DENY_NON_DURABLE_RECOVERY_OPERATION",
        )
    return _authorization_record(
        request=request_map,
        principal=principal,
        scope=scope,
        action=action,
        target=target,
        operation=operation_copy,
        decision="ALLOW",
        reason="AUTHORIZED",
    )


def _health_record(
    *,
    request: Mapping[str, Any],
    probes: Mapping[str, str],
    freshness: Mapping[str, Mapping[str, Any]],
    operations: Mapping[str, Mapping[str, Any]],
    trading_readiness: str,
    entry_admission: str,
    reason: str,
) -> dict[str, Any]:
    return {
        "contract": OBSERVABILITY_CONTRACT_ID,
        "schema_version": SCHEMA_VERSION,
        "as_of_ms": _non_negative_int("as_of_ms", request["as_of_ms"]),
        "declared_services": deepcopy(list(request["declared_services"])),
        "observed_services": deepcopy(list(request["observed_services"])),
        "declared_strategies": deepcopy(list(request["declared_strategies"])),
        "observed_strategies": deepcopy(list(request["observed_strategies"])),
        "probes": deepcopy(dict(probes)),
        "freshness": deepcopy(dict(freshness)),
        "operations": deepcopy(dict(operations)),
        "trading_readiness": trading_readiness,
        "entry_admission": entry_admission,
        "reason": reason,
        "venue_mutation": False,
        "auto_remediation": False,
    }


_FRESHNESS_LIMIT_SECONDS = {"command": 30, "recovery": 30, "accounting": 30, "market_data": 60}


def _current_leases(
    authority: Mapping[str, Any],
    strategies: list[str],
    expected: Mapping[str, int] | None,
    as_of_ms: int,
) -> bool:
    leases = authority.get("leases")
    if (
        set(authority) != {"state", "lease", "leases"}
        or authority["lease"] != "current"
        or not isinstance(expected, Mapping)
        or not isinstance(leases, Mapping)
        or set(expected) != set(strategies)
        or set(leases) != set(strategies)
    ):
        return False
    for strategy in strategies:
        lease = leases[strategy]
        if (
            not isinstance(lease, Mapping)
            or set(lease) != {"generation", "renewed_at_ms", "expires_at_ms"}
            or any(type(value) is not int or value <= 0 for value in lease.values())
            or type(expected[strategy]) is not int
            or lease["generation"] != expected[strategy]
            or not 0 <= as_of_ms - lease["renewed_at_ms"] < 30_000
            or as_of_ms >= lease["expires_at_ms"]
        ):
            return False
    return True


def build_health_snapshot(
    request: Mapping[str, Any], *, expected_generations: Mapping[str, int] | None = None
) -> dict[str, Any]:
    """Build a complete, fail-closed health and trading-readiness snapshot."""

    request_map, expected_generations = _capture_evidence("health", request, expected_generations)
    _required_mapping_fields(
        "request",
        request_map,
        {
            "declared_services",
            "observed_services",
            "declared_strategies",
            "observed_strategies",
            "probes",
            "freshness",
            "operations",
            "no_unsafe_auto_remediation",
            "as_of_ms",
        },
    )
    declared_services = _text_list(
        "declared_services", request_map["declared_services"]
    )
    observed_services = _text_list(
        "observed_services", request_map["observed_services"]
    )
    declared_strategies = _text_list(
        "declared_strategies", request_map["declared_strategies"]
    )
    observed_strategies = _text_list(
        "observed_strategies", request_map["observed_strategies"]
    )
    _non_negative_int("as_of_ms", request_map["as_of_ms"])
    no_unsafe_auto_remediation = _bool(
        "no_unsafe_auto_remediation", request_map["no_unsafe_auto_remediation"]
    )
    probes = _mapping("probes", request_map["probes"])
    # Extra probe names have a dedicated DENY_PROBE_STATE_INCOMPLETE receipt.
    probe_copy = {
        name: _text(f"probes.{name}", probes.get(name))
        for name in ("liveness", "readiness", "trading_readiness")
    }
    for name, state in probe_copy.items():
        if state not in _PROBE_STATES:
            raise ValueError(f"unsupported probes.{name} state: {state}")

    base_request = {
        **dict(request_map),
        "declared_services": declared_services,
        "observed_services": observed_services,
        "declared_strategies": declared_strategies,
        "observed_strategies": observed_strategies,
    }
    if (
        set(declared_services) != set(observed_services)
        or set(declared_strategies) != set(observed_strategies)
        or any(
            type(name) is not str or not name.isprintable() or name != name.strip()
            for group in (declared_services, observed_services, declared_strategies, observed_strategies)
            for name in group
        )
    ):
        return _health_record(
            request=base_request,
            probes=probe_copy,
            freshness={},
            operations={},
            trading_readiness="DENY",
            entry_admission="DENY",
            reason="DENY_INCOMPLETE_INVENTORY",
        )
    if set(probes) != set(probe_copy) or any(
        probe_copy[name] != expected
        for name, expected in (
            ("liveness", "healthy"),
            ("readiness", "ready"),
            ("trading_readiness", "ready"),
        )
    ):
        return _health_record(
            request=base_request,
            probes=probe_copy,
            freshness={},
            operations={},
            trading_readiness="DENY",
            entry_admission="DENY",
            reason="DENY_PROBE_STATE_INCOMPLETE",
        )

    freshness = _mapping("freshness", request_map["freshness"])
    freshness_copy: dict[str, dict[str, Any]] = {}
    for name in _FRESHNESS_LIMIT_SECONDS:
        if name not in freshness:
            raise ValueError(f"freshness is missing dimension: {name}")
        dimension = _mapping(f"freshness.{name}", freshness[name])
        state = _text(f"freshness.{name}.state", dimension.get("state"))
        if state not in _FRESHNESS_STATES:
            raise ValueError(f"unsupported freshness.{name}.state: {state}")
        age_seconds = dimension.get("age_seconds")
        if age_seconds is not None:
            _non_negative_int(f"freshness.{name}.age_seconds", age_seconds)
        freshness_copy[name] = deepcopy(dict(dimension))
    if set(freshness) != set(_FRESHNESS_LIMIT_SECONDS) or any(
        set(item) != {"state", "age_seconds"}
        or item["state"] != "fresh"
        or item["age_seconds"] is None
        or item["age_seconds"] >= _FRESHNESS_LIMIT_SECONDS[name]
        for name, item in freshness_copy.items()
    ):
        return _health_record(
            request=base_request,
            probes=probe_copy,
            freshness=freshness_copy,
            operations={},
            trading_readiness="DENY",
            entry_admission="DENY",
            reason="DENY_FRESHNESS_NOT_FRESH",
        )

    operations = _mapping("operations", request_map["operations"])
    operations_copy: dict[str, dict[str, Any]] = {}
    for name in ("backup", "disk", "rate", "authority"):
        if name not in operations:
            raise ValueError(f"operations is missing dimension: {name}")
        dimension = _mapping(f"operations.{name}", operations[name])
        state = _text(f"operations.{name}.state", dimension.get("state"))
        if state not in _OPERATION_STATES:
            raise ValueError(f"unsupported operations.{name}.state: {state}")
        if name == "backup":
            age_seconds = dimension.get("age_seconds")
            if state == "known" or age_seconds is not None:
                _non_negative_int("operations.backup.age_seconds", age_seconds)
        elif name == "disk":
            headroom_percent = dimension.get("headroom_percent")
            if state == "known" or headroom_percent is not None:
                _bounded_number(
                    "operations.disk.headroom_percent",
                    headroom_percent,
                    upper=100,
                )
        elif name == "rate":
            budget_fraction = dimension.get("budget_fraction")
            if state == "known" or budget_fraction is not None:
                _bounded_number(
                    "operations.rate.budget_fraction",
                    budget_fraction,
                    upper=1,
                )
        else:
            lease = dimension.get("lease")
            if state == "known" or lease is not None:
                _text("operations.authority.lease", lease)
        operations_copy[name] = deepcopy(dict(dimension))
    if any(item["state"] != "known" for item in operations_copy.values()):
        return _health_record(
            request=base_request,
            probes=probe_copy,
            freshness=freshness_copy,
            operations=operations_copy,
            trading_readiness="DENY",
            entry_admission="DENY",
            reason="DENY_OPERATIONAL_STATE_UNKNOWN",
        )
    if not no_unsafe_auto_remediation:
        return _health_record(
            request=base_request,
            probes=probe_copy,
            freshness=freshness_copy,
            operations=operations_copy,
            trading_readiness="DENY",
            entry_admission="DENY",
            reason="DENY_UNSAFE_AUTO_REMEDIATION_POLICY",
        )
    backup = operations_copy["backup"]
    disk = operations_copy["disk"]
    rate = operations_copy["rate"]
    runners = {f"runner:{strategy}" for strategy in declared_strategies}
    if (
        not declared_strategies
        or "manager" not in declared_services
        or runners != {name for name in declared_services if name.startswith("runner:")}
    ):
        reason = "DENY_INCOMPLETE_INVENTORY"
    elif (
        set(operations) != set(operations_copy)
        or set(backup) != {"state", "age_seconds"}
        or backup["age_seconds"] > 86_400
        or set(disk) != {"state", "headroom_percent"}
        or disk["headroom_percent"] < 30
        or set(rate) != {"state", "budget_basis", "budget_fraction"}
        or rate["budget_basis"] != "used"
        or rate["budget_fraction"] >= 1
        or not _current_leases(
            operations_copy["authority"], declared_strategies, expected_generations,
            request_map["as_of_ms"],
        )
    ):
        reason = "DENY_OPERATIONAL_STATE_UNSAFE"
    else:
        reason = "HEALTHY"
    return _health_record(
        request=base_request,
        probes=probe_copy,
        freshness=freshness_copy,
        operations=operations_copy,
        trading_readiness="READY" if reason == "HEALTHY" else "DENY",
        entry_admission="ALLOW" if reason == "HEALTHY" else "DENY",
        reason=reason,
    )


def build_alert_receipt(request: Mapping[str, Any]) -> dict[str, Any]:
    """Build an alert evidence receipt without delivering or escalating it."""

    def record(name, raw, fields):
        row = dict(_mapping(name, raw))
        if set(row) != fields:
            raise ValueError(f"{name} fields do not match the alert contract")
        return row

    def identity(name, raw):
        if type(raw) is not str or not raw or raw != raw.strip() or not raw.isprintable():
            raise ValueError(f"invalid {name}")
        return raw

    captured, _ = _capture_evidence("alert", request)
    request_map = record(
        "request",
        captured,
        {
            "alert_id",
            "severity",
            "raised_at_ms",
            "delivery_attempts",
            "acknowledgement",
            "escalation",
            "delivery_required",
            "handler_auto_remediation",
            "as_of_ms",
        },
    )
    alert_id = identity("alert_id", request_map["alert_id"])
    severity = _text("severity", request_map["severity"])
    if severity not in _ALERT_SEVERITIES:
        raise ValueError(f"unsupported alert severity: {severity}")
    raised_at_ms = _non_negative_int("raised_at_ms", request_map["raised_at_ms"])
    as_of_ms = _non_negative_int("as_of_ms", request_map["as_of_ms"])
    delivery_required = _bool("delivery_required", request_map["delivery_required"])
    handler_auto_remediation = _bool(
        "handler_auto_remediation", request_map["handler_auto_remediation"]
    )
    delivery_attempts = request_map["delivery_attempts"]
    if isinstance(delivery_attempts, (str, bytes)) or not isinstance(
        delivery_attempts, Sequence
    ):
        raise ValueError("delivery_attempts must be a list")
    delivery_copy = []
    delivery_receipt_ids: set[str] = set()
    for index, attempt in enumerate(delivery_attempts):
        attempt_map = record(
            f"delivery_attempts[{index}]", attempt, {"channel", "receipt_id", "result"}
        )
        receipt_id = identity(
            f"delivery_attempts[{index}].receipt_id", attempt_map.get("receipt_id")
        )
        if receipt_id in delivery_receipt_ids:
            raise ValueError("delivery_attempts receipt_id must be unique")
        delivery_receipt_ids.add(receipt_id)
        delivery_copy.append(
            {
                "channel": identity(
                    f"delivery_attempts[{index}].channel", attempt_map.get("channel")
                ),
                "result": _text(
                    f"delivery_attempts[{index}].result", attempt_map.get("result")
                ),
                "receipt_id": receipt_id,
            }
        )
        if delivery_copy[-1]["result"] not in _DELIVERY_RESULTS:
            raise ValueError("unsupported delivery result")
    acknowledgement = record(
        "acknowledgement", request_map["acknowledgement"], {"status", "deadline_ms"}
    )
    acknowledgement_copy = {
        "status": _text("acknowledgement.status", acknowledgement.get("status")),
        "deadline_ms": _non_negative_int(
            "acknowledgement.deadline_ms", acknowledgement.get("deadline_ms")
        ),
    }
    if acknowledgement_copy["status"] not in {"acknowledged", "pending"}:
        raise ValueError("unsupported acknowledgement status")
    deadline_ms = acknowledgement_copy["deadline_ms"]
    if not (raised_at_ms <= as_of_ms < 2**53 and raised_at_ms <= deadline_ms < 2**53):
        raise ValueError("invalid alert chronology or unsafe integer timestamp")
    escalation = request_map["escalation"]
    if isinstance(escalation, (str, bytes)) or not isinstance(escalation, Sequence):
        raise ValueError("escalation must be a list")
    escalation_copy = []
    for index, attempt in enumerate(escalation):
        attempt_map = record(f"escalation[{index}]", attempt, {"recipient", "result"})
        result = _text(f"escalation[{index}].result", attempt_map.get("result"))
        if result not in _ESCALATION_RESULTS:
            raise ValueError("unsupported escalation result")
        escalation_copy.append(
            {
                "recipient": identity(
                    f"escalation[{index}].recipient", attempt_map.get("recipient")
                ),
                "result": result,
            }
        )

    outcome = "VERIFIED"
    activation_allowed = True
    if handler_auto_remediation:
        outcome = "DENY_UNSAFE_AUTO_REMEDIATION"
        activation_allowed = False
    elif (
        not delivery_required
        or not delivery_copy
        or any(item["result"] != "delivered" for item in delivery_copy)
    ):
        outcome = "DENY_DELIVERY_UNVERIFIED"
        activation_allowed = False
    elif acknowledgement_copy["status"] != "acknowledged":
        outcome = "DENY_ACKNOWLEDGEMENT_REQUIRED"
        activation_allowed = False
    elif severity == "critical" and (
        not escalation_copy
        or any(item["result"] != "delivered" for item in escalation_copy)
    ):
        outcome = "DENY_ESCALATION_REQUIRED"
        activation_allowed = False

    return {
        "contract": OBSERVABILITY_CONTRACT_ID,
        "schema_version": SCHEMA_VERSION,
        "alert_id": alert_id,
        "severity": severity,
        "raised_at_ms": raised_at_ms,
        "as_of_ms": as_of_ms,
        "delivery_attempts": delivery_copy,
        "acknowledgement": acknowledgement_copy,
        "escalation": escalation_copy,
        "activation_allowed": activation_allowed,
        "outcome": outcome,
        "venue_mutation": False,
        "auto_remediation": False,
    }
