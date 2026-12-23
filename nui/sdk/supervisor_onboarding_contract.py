"""Pure PF8.1 supervisor, onboarding, and CLI contract evaluators.

These helpers evaluate already-observed synthetic evidence. They deliberately
do not read files, contact a manager, access a database, control a process,
read credentials, dispatch a command, or mutate a venue.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import re
from typing import Any
from urllib.parse import urlsplit


PF81_CONTRACT_ID = "V4-PF8.1"
PF81_STATES = (
    "OFFLINE",
    "RUNNING",
    "PAUSED",
    "STOPPED",
    "REDUCING",
    "KILLED",
)

_MANIFEST_FIELDS = (
    "strategy_id",
    "strategy_version",
    "config_id",
    "config_sha256",
    "source_commit",
    "executable_path",
    "config_path",
    "dependencies",
    "data",
    "native",
    "risk",
    "deployment",
)
_EVIDENCE_FIELDS = (
    "executable_present",
    "config_present",
    "dependencies_satisfied",
    "data_ready",
    "warmup_complete",
    "native_adapter_registered",
    "oms_account_mode_match",
    "risk_declared",
    "source_bound",
    "config_bound",
    "synthetic_only",
)
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_GIT_OBJECT_ID = re.compile(r"^[0-9a-f]{40}$")
_MUTATING_ACTIONS = frozenset(
    {"start", "pause", "resume", "restart", "stop", "remove", "force_exit"}
)


def _mapping(name: str, value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    return value


def _text(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text")
    return value.strip()


def _bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be boolean")
    return value


def _non_negative_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _static_result(
    *,
    outcome: str,
    reason: str,
    command_id: Any = None,
    **fields: Any,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "contract": PF81_CONTRACT_ID,
        "outcome": outcome,
        "reason": reason,
        "entry_admission": "DENY",
        "venue_mutation": False,
    }
    if command_id is not None:
        result["command_id"] = command_id
    result.update(fields)
    return result


def resolve_signed_manager_url(config: Mapping[str, Any]) -> str:
    """Return a manager URL only from an already-verified install manifest.

    Signature verification belongs to the signed installer/release layer. This
    pure seam accepts only its explicit verification result and rejects every
    implicit or malformed target; it has no hard-coded localhost fallback.
    """

    config_map = _mapping("signed_install_config", config)
    if config_map.get("signature_verified") is not True:
        raise ValueError("signed install config signature is not verified")
    url = _text("signed_install_config.manager_url", config_map.get("manager_url"))
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("signed install config manager_url must be a clean HTTPS URL")
    return url.rstrip("/")


def _valid_manifest(manifest: Mapping[str, Any]) -> bool:
    try:
        for field in (
            "strategy_id",
            "strategy_version",
            "config_id",
            "config_sha256",
            "source_commit",
            "executable_path",
            "config_path",
        ):
            _text(f"manifest.{field}", manifest.get(field))
        if not _HEX64.fullmatch(str(manifest["config_sha256"])):
            return False
        if not _GIT_OBJECT_ID.fullmatch(str(manifest["source_commit"])):
            return False
        dependencies = manifest["dependencies"]
        if (
            isinstance(dependencies, (str, bytes))
            or not isinstance(dependencies, Sequence)
            or not dependencies
            or any(not isinstance(item, str) or not item.strip() for item in dependencies)
        ):
            return False
        _mapping("manifest.data", manifest["data"])
        native = _mapping("manifest.native", manifest["native"])
        _text("manifest.native.adapter", native.get("adapter"))
        _text("manifest.native.oms_type", native.get("oms_type"))
        _text("manifest.native.account_mode", native.get("account_mode"))
        risk = _mapping("manifest.risk", manifest["risk"])
        if _bool("manifest.risk.declared", risk.get("declared")) is not True:
            return False
        _text("manifest.risk.authority", risk.get("authority"))
        deployment = _mapping("manifest.deployment", manifest["deployment"])
        for field in ("livenode_id", "deployment_id", "digest"):
            _text(f"manifest.deployment.{field}", deployment.get(field))
    except (KeyError, TypeError, ValueError):
        return False
    return True


def evaluate_onboarding(
    manifest: Mapping[str, Any], evidence: Mapping[str, Any]
) -> dict[str, Any]:
    """Evaluate synthetic onboarding evidence without enabling deployment."""

    try:
        manifest_map = _mapping("manifest", manifest)
        evidence_map = _mapping("evidence", evidence)
    except ValueError:
        return _static_result(
            outcome="DENY",
            reason="MANIFEST_OR_EVIDENCE_INVALID",
            deployment="DISABLED_SYNTHETIC_ONLY",
        )

    if not _valid_manifest(manifest_map):
        return _static_result(
            outcome="DENY",
            reason="MANIFEST_INVALID",
            deployment="DISABLED_SYNTHETIC_ONLY",
        )
    missing = [field for field in _EVIDENCE_FIELDS if field not in evidence_map]
    if missing:
        return _static_result(
            outcome="DENY",
            reason="EVIDENCE_MISSING",
            deployment="DISABLED_SYNTHETIC_ONLY",
        )
    try:
        for field in _EVIDENCE_FIELDS:
            _bool(f"evidence.{field}", evidence_map[field])
    except ValueError:
        return _static_result(
            outcome="DENY",
            reason="EVIDENCE_INVALID",
            deployment="DISABLED_SYNTHETIC_ONLY",
        )

    failures = (
        ("executable_present", "EXECUTABLE_EVIDENCE_MISSING"),
        ("config_present", "CONFIG_EVIDENCE_MISSING"),
        ("dependencies_satisfied", "DEPENDENCY_EVIDENCE_MISSING"),
        ("data_ready", "DATA_NOT_READY"),
        ("warmup_complete", "WARMUP_INCOMPLETE"),
        ("native_adapter_registered", "NATIVE_REGISTRATION_MISSING"),
        ("oms_account_mode_match", "ACCOUNT_MODE_MISMATCH"),
        ("risk_declared", "RISK_DECLARATION_MISSING"),
        ("source_bound", "SOURCE_BINDING_MISSING"),
        ("config_bound", "CONFIG_BINDING_MISSING"),
        ("synthetic_only", "NON_SYNTHETIC_DEPLOYMENT_DENIED"),
    )
    for field, reason in failures:
        if not evidence_map[field]:
            return _static_result(
                outcome="DENY",
                reason=reason,
                deployment="DISABLED_SYNTHETIC_ONLY",
            )
    return _static_result(
        outcome="ALLOW",
        reason="ONBOARDING_VALID",
        deployment="DISABLED_SYNTHETIC_ONLY",
        runtime_effect=False,
    )


def evaluate_onboarding_command(
    action: str,
    manifest: Mapping[str, Any],
    evidence: Mapping[str, Any],
    *,
    command_id: str | None = None,
) -> dict[str, Any]:
    """Evaluate register/validate/deploy semantics without performing them."""

    action_name = str(action).strip().lower()
    if action_name not in {"register", "validate", "deploy"}:
        return _static_result(outcome="DENY", reason="UNKNOWN_ONBOARDING_ACTION")
    result = evaluate_onboarding(manifest, evidence)
    if result["outcome"] != "ALLOW":
        if command_id is not None:
            result["command_id"] = _text("command_id", command_id)
        return result
    if action_name == "validate":
        result["command_id"] = _text("command_id", command_id) if command_id else None
        if result["command_id"] is None:
            result.pop("command_id")
        return result
    return _static_result(
        outcome="DISABLED",
        reason=(
            "REGISTRATION_DISABLED_STATIC_NON_LIVE"
            if action_name == "register"
            else "DEPLOYMENT_DISABLED_STATIC_NON_LIVE"
        ),
        command_id=_text("command_id", command_id) if command_id else None,
        deployment="DISABLED_SYNTHETIC_ONLY",
    )


def _state(value: Any) -> str:
    return _text("observed_state", value).upper()


def _command_id(value: Any) -> str | None:
    if value is None:
        return None
    return _text("command_id", value)


def evaluate_supervisor_lifecycle(
    action: str,
    *,
    observed_state: str,
    supervisor_owned: bool = False,
    persistence_succeeded: bool = True,
    restart_policy: str | None = None,
    reconciliation_complete: bool = False,
    gates_current: bool = False,
    uncertain_commands: int = 0,
    native_state_known: bool = False,
    operator_stop: bool = False,
    risk_stop: bool = False,
    command_id: str | None = None,
    remove_decision: str | None = None,
    open_orders: int = 0,
    open_positions: int = 0,
    protection_orders: int = 0,
    force_exit_outcome: str | None = None,
) -> dict[str, Any]:
    """Evaluate desired/observed lifecycle semantics fail-closed."""

    action_name = str(action).strip().lower()
    if action_name not in _MUTATING_ACTIONS:
        return _static_result(
            outcome="DENY",
            reason="UNKNOWN_ACTION",
        )
    try:
        state = _state(observed_state)
        command = _command_id(command_id)
        persistence = _bool("persistence_succeeded", persistence_succeeded)
        owner = _bool("supervisor_owned", supervisor_owned)
        recon = _bool("reconciliation_complete", reconciliation_complete)
        gates = _bool("gates_current", gates_current)
        native_known = _bool("native_state_known", native_state_known)
        operator_stop_value = _bool("operator_stop", operator_stop)
        risk_stop_value = _bool("risk_stop", risk_stop)
        uncertain = _non_negative_int("uncertain_commands", uncertain_commands)
        orders = _non_negative_int("open_orders", open_orders)
        positions = _non_negative_int("open_positions", open_positions)
        protection = _non_negative_int("protection_orders", protection_orders)
    except ValueError:
        return _static_result(
            outcome="DENY",
            reason="INVALID_LIFECYCLE_EVIDENCE",
        )

    if state not in PF81_STATES:
        return _static_result(
            outcome="DENY",
            reason="INVALID_OBSERVED_STATE",
        )
    if action_name in {"start", "pause", "stop", "remove", "force_exit"} and not persistence:
        return _static_result(
            outcome="FAILED",
            reason="DESIRED_STATE_PERSISTENCE_FAILED",
            command_id=command,
        )
    if action_name in {"start", "restart"} and not owner:
        return _static_result(
            outcome="DENY",
            reason="SUPERVISOR_REQUIRED",
            command_id=command,
        )
    if action_name in {"resume", "restart"} and (operator_stop_value or risk_stop_value):
        return _static_result(
            outcome="DENY",
            reason="PERSISTENT_STOP_ACTIVE",
            command_id=command,
        )

    if action_name == "start":
        if state != "OFFLINE":
            return _static_result(
                outcome="DENY", reason="START_REQUIRES_OFFLINE", command_id=command
            )
        return _static_result(
            outcome="QUEUED",
            reason="SUPERVISOR_START_ACCEPTED",
            command_id=command,
            desired_state="RUNNING",
            dispatch_owner="SUPERVISOR",
            dispatch="START_OFFLINE",
        )

    if action_name == "pause":
        if state not in {"RUNNING", "PAUSED"}:
            return _static_result(
                outcome="DENY", reason="PAUSE_REQUIRES_RUNNING", command_id=command
            )
        return _static_result(
            outcome="QUEUED",
            reason="PAUSE_ACCEPTED",
            command_id=command,
            desired_state="PAUSED",
            exit_and_protection="CONTINUE_MANAGED",
            flatten=False,
        )

    if action_name == "stop":
        if state not in {"RUNNING", "PAUSED", "REDUCING"}:
            return _static_result(
                outcome="DENY", reason="STOP_REQUIRES_ACTIVE_STATE", command_id=command
            )
        return _static_result(
            outcome="QUEUED",
            reason="STOP_ACCEPTED",
            command_id=command,
            desired_state="STOPPED",
            restart_fenced=restart_policy is not None,
            process_termination="REQUIRED",
            stays_stopped=True,
            flatten=False,
            history_deleted=False,
        )

    if action_name in {"resume", "restart"}:
        allowed_states = {"PAUSED"} if action_name == "resume" else {"STOPPED", "OFFLINE"}
        if state not in allowed_states:
            return _static_result(
                outcome="DENY",
                reason="INVALID_OBSERVED_STATE_FOR_ACTION",
                command_id=command,
            )
        if not recon:
            return _static_result(
                outcome="DENY",
                reason="RECONCILIATION_INCOMPLETE",
                command_id=command,
            )
        if uncertain:
            return _static_result(
                outcome="DENY",
                reason="UNCERTAIN_STATE",
                command_id=command,
            )
        if not native_known:
            return _static_result(
                outcome="DENY",
                reason="NATIVE_STATE_UNKNOWN",
                command_id=command,
            )
        if not gates:
            return _static_result(
                outcome="DENY",
                reason="FRESH_GATES_REQUIRED",
                command_id=command,
            )
        return _static_result(
            outcome="QUEUED",
            reason=f"{action_name.upper()}_ACCEPTED",
            command_id=command,
            desired_state="RUNNING",
            entry_admission="ALLOW",
            reconcile_before_entries=True,
        )

    if action_name == "remove":
        if remove_decision is None:
            return _static_result(
                outcome="DENY",
                reason="EXPLICIT_REMOVE_DECISION_REQUIRED",
                command_id=command,
                flatten=False,
                history_deleted=False,
            )
        if remove_decision != "TOMBSTONE":
            return _static_result(
                outcome="DENY",
                reason="REMOVE_DECISION_DENIED",
                command_id=command,
                flatten=False,
                history_deleted=False,
            )
        if state != "STOPPED":
            return _static_result(
                outcome="DENY",
                reason="REMOVE_REQUIRES_STOPPED",
                command_id=command,
                flatten=False,
                history_deleted=False,
            )
        if orders or positions or protection or uncertain:
            return _static_result(
                outcome="DENY",
                reason="REMOVE_REQUIRES_EMPTY_STATE",
                command_id=command,
                flatten=False,
                history_deleted=False,
            )
        return _static_result(
            outcome="QUEUED",
            reason="TOMBSTONE_ACCEPTED",
            command_id=command,
            tombstone=True,
            flatten=False,
            history_deleted=False,
        )

    # Force-exit is deliberately a typed observation; the evaluator never
    # fabricates a successful flatten or submits an order.
    if action_name == "force_exit":
        if force_exit_outcome == "VERIFIED" and positions == 0 and orders == 0 and protection == 0:
            return _static_result(
                outcome="VERIFIED",
                reason="FORCE_EXIT_VERIFIED",
                command_id=command,
                desired_state="STOPPED",
                flatten=True,
            )
        if force_exit_outcome == "VERIFIED":
            return _static_result(
                outcome="DENY",
                reason="FORCE_EXIT_REQUIRES_FLAT_STATE",
                command_id=command,
                desired_state="REDUCING",
                exit_and_protection="CONTINUE_MANAGED",
            )
        if force_exit_outcome in {"FAILED", "UNCERTAIN"}:
            return _static_result(
                outcome=force_exit_outcome,
                reason="FORCE_EXIT_OUTCOME_NOT_VERIFIED",
                command_id=command,
                desired_state="REDUCING",
                exit_and_protection="CONTINUE_MANAGED",
            )
        return _static_result(
            outcome="DENY",
            reason="FORCE_EXIT_EVIDENCE_REQUIRED",
            command_id=command,
            desired_state="REDUCING",
        )

    return _static_result(
        outcome="DENY",
        reason="UNKNOWN_ACTION",
        command_id=command,
    )


def evaluate_cli_command(
    *,
    action: str,
    command_id: str,
    target: Mapping[str, Any],
    expected_target: Mapping[str, Any],
    rbac_allowed: bool,
    mutating_controls_enabled: bool,
) -> dict[str, Any]:
    """Return a truthful static CLI receipt after target/RBAC checks."""

    try:
        command = _text("command_id", command_id)
        target_map = _mapping("target", target)
        expected_map = _mapping("expected_target", expected_target)
        allowed = _bool("rbac_allowed", rbac_allowed)
        enabled = _bool("mutating_controls_enabled", mutating_controls_enabled)
    except ValueError:
        return _static_result(outcome="DENY", reason="INVALID_CLI_EVIDENCE")

    if not {"project_id", "container_id", "image_digest", "labels"} <= set(target_map):
        return _static_result(
            outcome="DENY",
            reason="ARBITRARY_NAME_TARGET_DENIED",
            command_id=command,
        )
    if dict(target_map) != dict(expected_map):
        return _static_result(
            outcome="DENY",
            reason="EXACT_TARGET_MISMATCH",
            command_id=command,
        )
    if not allowed:
        return _static_result(
            outcome="DENY",
            reason="RBAC_DENIED",
            command_id=command,
        )
    if str(action).strip().lower() in _MUTATING_ACTIONS and not enabled:
        return _static_result(
            outcome="DISABLED",
            reason="MUTATION_DISABLED_STATIC_NON_LIVE",
            command_id=command,
        )
    return _static_result(
        outcome="DENY",
        reason="MUTATING_CONTROLS_NOT_AUTHORIZED",
        command_id=command,
    )
