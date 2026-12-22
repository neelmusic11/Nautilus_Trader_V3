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
from typing import Any


SECURITY_CONTRACT_ID = "V4-PF7.2"
OBSERVABILITY_CONTRACT_ID = "V4-PF7.3"
SCHEMA_VERSION = "1.0.0"

_ALLOWED_PROXY_VERBS = frozenset({"GET", "HEAD"})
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
        or not math.isfinite(value)
        or value < 0
        or value > upper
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
    name: str, value: Mapping[str, Any], fields: set[str]
) -> None:
    missing = fields - set(value)
    if missing:
        raise ValueError(f"{name} is missing fields: {sorted(missing)}")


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
    return {
        "contract": SECURITY_CONTRACT_ID,
        "schema_version": SCHEMA_VERSION,
        "decision": decision,
        "reason": reason,
        "principal": principal,
        "scope": scope,
        "action": action,
        "target": deepcopy(dict(target)),
        "operation": deepcopy(dict(operation)),
        "approvals": deepcopy(list(request["approvals"])),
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


def evaluate_authorization(request: Mapping[str, Any]) -> dict[str, Any]:
    """Evaluate already-observed authorization evidence fail-closed.

    This is a policy-evidence evaluator, not an authentication or request
    middleware implementation. Every decision is explicit and copied.
    """

    request_map = _mapping("request", request)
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
    if not scope_match:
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
    if not target_match:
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
    if action in _TWO_PERSON_ACTIONS:
        approver_ids = [item["approver_id"] for item in approval_records]
        approval_ids = [item["approval_id"] for item in approval_records]
        expected_target_key = (
            f"{target['project_id']}/{target['container_id']}"
            if target_has_immutable_id
            else ""
        )
        if (
            len(approval_records) < 2
            or len(set(approver_ids)) != len(approver_ids)
            or len(set(approval_ids)) != len(approval_ids)
            or principal in approver_ids
            or any(item["action"] != action for item in approval_records)
            or any(
                item["target_key"] != expected_target_key for item in approval_records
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


def build_health_snapshot(request: Mapping[str, Any]) -> dict[str, Any]:
    """Build a complete, fail-closed health and trading-readiness snapshot."""

    request_map = _mapping("request", request)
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
    _required_mapping_fields(
        "probes", probes, {"liveness", "readiness", "trading_readiness"}
    )
    probe_copy = {
        name: _text(f"probes.{name}", probes[name])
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
    if set(declared_services) != set(observed_services) or set(
        declared_strategies
    ) != set(observed_strategies):
        return _health_record(
            request=base_request,
            probes=probe_copy,
            freshness={},
            operations={},
            trading_readiness="DENY",
            entry_admission="DENY",
            reason="DENY_INCOMPLETE_INVENTORY",
        )
    if any(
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
    for name in ("command", "recovery", "accounting", "market_data"):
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
    if any(item["state"] != "fresh" for item in freshness_copy.values()):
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
    return _health_record(
        request=base_request,
        probes=probe_copy,
        freshness=freshness_copy,
        operations=operations_copy,
        trading_readiness="READY",
        entry_admission="ALLOW",
        reason="HEALTHY",
    )


def build_alert_receipt(request: Mapping[str, Any]) -> dict[str, Any]:
    """Build an alert evidence receipt without delivering or escalating it."""

    request_map = _mapping("request", request)
    _required_mapping_fields(
        "request",
        request_map,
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
    alert_id = _text("alert_id", request_map["alert_id"])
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
        attempt_map = _mapping(f"delivery_attempts[{index}]", attempt)
        receipt_id = _text(
            f"delivery_attempts[{index}].receipt_id", attempt_map.get("receipt_id")
        )
        if receipt_id in delivery_receipt_ids:
            raise ValueError("delivery_attempts receipt_id must be unique")
        delivery_receipt_ids.add(receipt_id)
        delivery_copy.append(
            {
                "channel": _text(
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
    acknowledgement = _mapping("acknowledgement", request_map["acknowledgement"])
    acknowledgement_copy = {
        "status": _text("acknowledgement.status", acknowledgement.get("status")),
        "deadline_ms": _non_negative_int(
            "acknowledgement.deadline_ms", acknowledgement.get("deadline_ms")
        ),
    }
    if acknowledgement_copy["status"] not in {"acknowledged", "pending"}:
        raise ValueError("unsupported acknowledgement status")
    escalation = request_map["escalation"]
    if isinstance(escalation, (str, bytes)) or not isinstance(escalation, Sequence):
        raise ValueError("escalation must be a list")
    escalation_copy = []
    for index, attempt in enumerate(escalation):
        attempt_map = _mapping(f"escalation[{index}]", attempt)
        result = _text(f"escalation[{index}].result", attempt_map.get("result"))
        if result not in _ESCALATION_RESULTS:
            raise ValueError("unsupported escalation result")
        escalation_copy.append(
            {
                "recipient": _text(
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
        or not any(item["result"] == "delivered" for item in escalation_copy)
        or any(item["result"] == "failed" for item in escalation_copy)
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
