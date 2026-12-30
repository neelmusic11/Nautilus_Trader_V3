"""Pure PF8.1 supervisor, onboarding, and CLI contract evaluators.

These helpers evaluate already-observed synthetic evidence. They deliberately
do not read files, contact a manager, access a database, control a process,
read credentials, dispatch a command, or mutate a venue.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
from ipaddress import IPv4Address, IPv6Address
import json
import re
from typing import Any
from urllib.parse import unquote_to_bytes, urlsplit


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
    if value != value.strip() or any(ord(char) < 32 for char in value):
        raise ValueError(f"{name} must be canonical text")
    return value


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
    if not _digest(config_map.get("manifest_digest")):
        raise ValueError("missing verified install manifest identity")
    return normalize_manager_url(config_map.get("manager_url"))


def normalize_manager_url(value: object, *, allow_http: bool = False) -> str:
    """Validate a preverified HTTPS target or an explicit operator override."""
    url = _text("manager_url", value)
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ({"https", "http"} if allow_http else {"https"})
        or not parsed.hostname
        or parsed.port == 0
        or parsed.netloc.endswith(":")
        or parsed.username is not None
        or parsed.password is not None
        or any(c.isspace() or c in "\\?#" for c in url)
        or "%" in parsed.netloc
        or not re.fullmatch(r"[a-zA-Z0-9._~!$&'()*+,;=:@/%-]*", parsed.path)
        or re.search(r"%(?![0-9a-fA-F]{2})", parsed.path)
        or any(c < 32 or c in (92, 127) for c in unquote_to_bytes(parsed.path))
    ):
        raise ValueError("invalid manager URL")
    host = parsed.hostname
    if "[" in parsed.netloc:
        if not re.fullmatch(r"\[[^]]+\](?::[0-9]+)?", parsed.netloc):
            raise ValueError("invalid IPv6 authority")
        IPv6Address(host)
    elif re.fullmatch(r"[0-9.]+", host):
        IPv4Address(host)
    elif len(host) > 253 or any(
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in host.split(".")
    ):
        raise ValueError("invalid manager hostname")
    return url.rstrip("/")


def _digest(value: Any) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None
    )


def _onboarding_text(name: str, value: Any) -> str:
    if type(value) is not str or not value.isprintable():
        raise ValueError(f"{name} must be printable text")
    return _text(name, value)


def _valid_manifest(manifest: Mapping[str, Any]) -> bool:
    try:
        if set(manifest) != set(_MANIFEST_FIELDS):
            return False
        for field in (
            "strategy_id",
            "strategy_version",
            "config_id",
            "config_sha256",
            "source_commit",
            "executable_path",
            "config_path",
        ):
            _onboarding_text(f"manifest.{field}", manifest.get(field))
        config_hash = manifest["config_sha256"]
        if not _HEX64.fullmatch(config_hash) or config_hash == "0" * 64:
            return False
        if (
            not _GIT_OBJECT_ID.fullmatch(manifest["source_commit"])
            or manifest["source_commit"] == "0" * 40
        ):
            return False
        for key in ("config_path", "executable_path"):
            path = manifest[key]
            if (
                "\\" in path
                or ":" in path
                or any(p in {"", ".", ".."} for p in path.split("/"))
            ):
                return False
        dependencies = manifest["dependencies"]
        if (
            isinstance(dependencies, (str, bytes))
            or not isinstance(dependencies, Sequence)
            or not dependencies
            or any(
                type(item) is not str or not item.isprintable() or item != item.strip() or not item
                for item in dependencies
            )
        ):
            return False
        native_pins = [
            item
            for item in dependencies
            if re.match(r"nautilus[-_.]+trader(?![a-z0-9_.-])", item.strip(), re.I)
        ]
        if native_pins != ["nautilus_trader==1.224.0"] or len(set(dependencies)) != len(
            dependencies
        ):
            return False
        data = _mapping("manifest.data", manifest["data"])
        if set(data) != {"instrument", "bar_type", "warmup_bars"}:
            return False
        _onboarding_text("instrument", data.get("instrument"))
        _onboarding_text("bar_type", data.get("bar_type"))
        _non_negative_int("warmup_bars", data.get("warmup_bars"))
        native = _mapping("manifest.native", manifest["native"])
        if (
            set(native) != {"adapter", "oms_type", "account_mode"}
            or native.get("adapter") != "SYNTHETIC_NATIVE"
            or native.get("oms_type") not in ("NETTING", "HEDGING")
            or native.get("account_mode") != native["oms_type"]
        ):
            return False
        risk = _mapping("manifest.risk", manifest["risk"])
        if (
            set(risk) != {"declared", "authority"}
            or risk.get("declared") is not True
            or risk.get("authority") != "nautilus_trader_native_risk"
        ):
            return False
        deployment = _mapping("manifest.deployment", manifest["deployment"])
        if set(deployment) != {"livenode_id", "deployment_id", "digest"}:
            return False
        for field in ("livenode_id", "deployment_id"):
            _onboarding_text(f"manifest.deployment.{field}", deployment.get(field))
        digest = deployment["digest"]
        if not _digest(digest) or digest == "sha256:" + "0" * 64:
            return False
    except (KeyError, TypeError, ValueError):
        return False
    return True


def _onboarding_records(manifest, evidence):
    """Detach the two-level v1 records as supplied, before checking any flags."""
    seen = {}

    def capture(value, depth, *, root=False):
        if value is None or type(value) in (bool, int, str, float):
            return value
        # No valid v1 container is repeated: nested records have disjoint
        # schemas and dependencies are the only sequence.
        if not root and type(value) not in (dict, list, tuple):
            raise ValueError("unsupported nested onboarding record")
        if depth == 0 or id(value) in seen:
            raise ValueError("ambiguous onboarding observation")
        seen[id(value)] = value
        if isinstance(value, (list, tuple)):
            return [capture(item, depth - 1) for item in value]
        result = {}
        for key, item in _mapping("onboarding record", value).items():
            if type(key) is not str or key in result:
                raise ValueError("invalid or duplicate onboarding field")
            result[key] = capture(item, depth - 1)
        return result

    try:
        return (
            capture(_mapping("manifest", manifest), 2, root=True),
            capture(_mapping("evidence", evidence), 1, root=True),
        )
    except (IndexError, RuntimeError) as exc:
        raise ValueError("unstable onboarding observation") from exc


def evaluate_onboarding(
    manifest: Mapping[str, Any], evidence: Mapping[str, Any]
) -> dict[str, Any]:
    """Evaluate synthetic onboarding evidence without enabling deployment."""

    try:
        manifest_map, evidence_map = _onboarding_records(manifest, evidence)
    except (KeyError, TypeError, ValueError):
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
    missing = [
        field
        for field in (*_EVIDENCE_FIELDS, "manifest_sha256")
        if field not in evidence_map
    ]
    if missing:
        return _static_result(
            outcome="DENY",
            reason="EVIDENCE_MISSING",
            deployment="DISABLED_SYNTHETIC_ONLY",
        )
    try:
        if set(evidence_map) != {*_EVIDENCE_FIELDS, "manifest_sha256"}:
            raise ValueError("unexpected onboarding evidence")
        for field in _EVIDENCE_FIELDS:
            _bool(f"evidence.{field}", evidence_map[field])
    except ValueError:
        return _static_result(
            outcome="DENY",
            reason="EVIDENCE_INVALID",
            deployment="DISABLED_SYNTHETIC_ONLY",
        )

    try:
        encoded = json.dumps(
            dict(manifest_map), sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        if (
            hashlib.sha256(encoded.encode("ascii")).hexdigest()
            != evidence_map["manifest_sha256"]
        ):
            raise ValueError("manifest identity mismatch")
    except (TypeError, ValueError):
        return _static_result(
            outcome="DENY",
            reason="MANIFEST_BINDING_MISMATCH",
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

    action_name = action.lower() if type(action) is str and action.isascii() else ""
    if action_name not in {"register", "validate", "deploy"}:
        return _static_result(outcome="DENY", reason="UNKNOWN_ONBOARDING_ACTION")
    try:
        command = _onboarding_text("command_id", command_id)
    except ValueError:
        return _static_result(outcome="DENY", reason="INVALID_COMMAND_ID")
    result = evaluate_onboarding(manifest, evidence)
    if result["outcome"] != "ALLOW" or action_name == "validate":
        return dict(result, command_id=command)
    return _static_result(
        outcome="DISABLED",
        reason=(
            "REGISTRATION_DISABLED_STATIC_NON_LIVE"
            if action_name == "register"
            else "DEPLOYMENT_DISABLED_STATIC_NON_LIVE"
        ),
        command_id=command,
        deployment="DISABLED_SYNTHETIC_ONLY",
    )


def evaluate_data_bound_onboarding_command(
    action: str,
    manifest: Mapping[str, Any],
    evidence: Mapping[str, Any],
    *,
    command_id: str | None = None,
    request: dict[str, Any],
    observation: dict[str, Any],
    expected_request_sha256: str,
    expected_evidence_sha256: str,
) -> dict[str, Any]:
    """Compare one synthetic closed-minute cut with independent PF2.2 pins."""
    try:
        manifest, evidence = _onboarding_records(manifest, evidence)
    except (KeyError, TypeError, ValueError):
        return _static_result(
            outcome="DENY", reason="MANIFEST_OR_EVIDENCE_INVALID",
            deployment="DISABLED_SYNTHETIC_ONLY", runtime_effect=False,
        )
    result = evaluate_onboarding_command(
        action, manifest, evidence, command_id=command_id
    )
    if result["outcome"] == "DENY":
        return result

    def deny(reason: str) -> dict[str, Any]:
        return _static_result(
            outcome="DENY", reason=reason, command_id=command_id,
            deployment="DISABLED_SYNTHETIC_ONLY", runtime_effect=False,
        )

    try:
        from ntv4.marketdata.readiness import (
            DataReadinessEvidence,
            DataReadinessRequest,
            ReadinessStatus,
            evaluate_data_readiness,
        )

        req = DataReadinessRequest.from_dict(request)
        observed = DataReadinessEvidence.from_dict(observation)
        encoded = json.dumps(req.to_dict(), sort_keys=True, separators=(",", ":"))
        request_pin = hashlib.sha256(encoded.encode("ascii")).hexdigest()
        manifest_pin = evidence["manifest_sha256"]
        if (
            type(expected_request_sha256) is not str
            or expected_request_sha256 != request_pin
            or type(expected_evidence_sha256) is not str
            or type(manifest_pin) is not str
        ):
            return deny("READINESS_BINDING_MISMATCH")

        data = manifest["data"]
        bar = data["bar_type"]
        instrument = data["instrument"]
        if (
            req.data_requirements_id != "pf8:" + manifest_pin
            or req.source_binding_id != manifest["source_commit"]
            or req.provider_adapter_id != "synthetic"
            or req.instrument_set_id != instrument
            or req.dependency_ids != tuple(manifest["dependencies"])
            or observed.dependency_ids != req.dependency_ids
            or req.subscription_ids != (instrument + ":" + bar,)
            or len(req.streams) != 1
            or bar != "1-MINUTE-LAST-EXTERNAL"
            or req.streams[0].stream_id != bar
            or req.streams[0].duration_ns != 60_000_000_000
            or req.streams[0].warmup_observations != data["warmup_bars"]
        ):
            return deny("READINESS_MANIFEST_MISMATCH")
        receipt = evaluate_data_readiness(req, observed)
    except (ImportError, KeyError, TypeError, ValueError, OverflowError):
        return deny("READINESS_UNAVAILABLE")
    if receipt.evidence_sha256 != expected_evidence_sha256:
        return deny("READINESS_BINDING_MISMATCH")
    if receipt.status is not ReadinessStatus.READY:
        return deny("READINESS_BLOCKED")
    return dict(
        result, runtime_effect=False, manifest_sha256=manifest_pin,
        request_sha256=request_pin, evidence_sha256=receipt.evidence_sha256,
        checkpoint_generation=receipt.checkpoint_generation,
    )


def evaluate_source_bound_onboarding_command(
    action: str,
    manifest: Mapping[str, Any],
    evidence: Mapping[str, Any],
    *,
    command_id: str | None = None,
    request: dict[str, Any],
    observation: dict[str, Any],
    expected_request_sha256: str,
    expected_evidence_sha256: str,
    identity: object = None,
    expected_identity_sha256: str | None = None,
    materials: dict[str, bytes] | None = None,
) -> dict[str, Any]:
    """Check supplied synthetic bytes without reading files or importing a strategy."""
    try:
        manifest, evidence = _onboarding_records(manifest, evidence)
    except (KeyError, TypeError, ValueError):
        return _static_result(
            outcome="DENY", reason="MANIFEST_OR_EVIDENCE_INVALID",
            deployment="DISABLED_SYNTHETIC_ONLY", runtime_effect=False,
        )
    result = evaluate_data_bound_onboarding_command(
        action, manifest, evidence, command_id=command_id,
        request=request, observation=observation,
        expected_request_sha256=expected_request_sha256,
        expected_evidence_sha256=expected_evidence_sha256,
    )
    if result["outcome"] == "DENY":
        return result

    denied = _static_result(
        outcome="DENY", reason="SOURCE_BINDING_MISMATCH", command_id=command_id,
        deployment="DISABLED_SYNTHETIC_ONLY", runtime_effect=False,
    )
    try:
        from dataclasses import asdict, replace

        from ntv4.runtime.native_host import NativeSourceIdentity

        if (
            type(identity) is not NativeSourceIdentity
            or type(expected_identity_sha256) is not str
            or type(materials) is not dict
        ):
            return denied
        # Snapshot and revalidate even a previously constructed record.
        bound = replace(identity)
        files = materials.copy()
        encoded = json.dumps(asdict(bound), sort_keys=True, separators=(",", ":"))
        pin = hashlib.sha256(encoded.encode("ascii")).hexdigest()
    except (ImportError, AttributeError, TypeError, ValueError):
        return denied

    if (
        pin != expected_identity_sha256
        or bound.strategy_id != manifest["strategy_id"]
        or bound.strategy_version != manifest["strategy_version"]
        or bound.config_id != manifest["config_id"]
        or bound.source_commit != manifest["source_commit"]
        or bound.strategy_path != manifest["executable_path"]
        or bound.config_path != manifest["config_path"]
        or bound.config_sha256 != manifest["config_sha256"]
        or bound.strategy_path == bound.config_path
        or len(files) != 2
        or any(type(k) is not str or type(v) is not bytes or not v for k, v in files.items())
        or set(files) != {bound.strategy_path, bound.config_path}
    ):
        return denied
    source_pin = hashlib.sha256(files[bound.strategy_path]).hexdigest()
    config_pin = hashlib.sha256(files[bound.config_path]).hexdigest()
    if source_pin != bound.source_sha256 or config_pin != bound.config_sha256:
        return denied
    return dict(result, identity_sha256=pin, source_sha256=source_pin, config_sha256=config_pin)


def _state(value: Any) -> str:
    return _text("observed_state", value).upper()


def evaluate_supervisor_lifecycle(
    action: str,
    *,
    observed_state: str,
    supervisor_owned: bool = False,
    persistence_succeeded: bool = False,
    restart_fence_verified: bool = False,
    process_absent: bool = False,
    restart_policy: str | None = None,
    reconciliation_complete: bool = False,
    gates_current: bool = False,
    uncertain_commands: int | None = None,
    native_state_known: bool = False,
    operator_stop: bool | None = None,
    risk_stop: bool | None = None,
    command_id: str | None = None,
    remove_decision: str | None = None,
    open_orders: int | None = None,
    open_positions: int | None = None,
    protection_orders: int | None = None,
    force_exit_outcome: str | None = None,
) -> dict[str, Any]:
    """Evaluate desired/observed lifecycle semantics fail-closed."""

    action_name = action.lower() if type(action) is str and action.isascii() else ""
    if action_name not in _MUTATING_ACTIONS:
        return _static_result(
            outcome="DENY",
            reason="UNKNOWN_ACTION",
        )
    activating = action_name in {"start", "resume", "restart"}
    # An unrelated malformed field cannot erase independently known stops.
    observed = observed_state.upper() if type(observed_state) is str and observed_state.isascii() else ""
    preserved = {}
    retained = None
    if activating or action_name in {"pause", "stop", "force_exit"}:
        if observed == "KILLED" or risk_stop is True:
            retained = "KILLED"
        elif observed == "REDUCING" or action_name == "force_exit":
            retained = "REDUCING"
        elif operator_stop is True:
            retained = "STOPPED"
        if retained:
            preserved = dict(desired_state=retained, exit_and_protection="CONTINUE_MANAGED")
    command = None
    try:
        if type(command_id) is not str or not command_id.isprintable():
            raise ValueError("invalid command identity")
        command = _text("command_id", command_id)
        if type(observed_state) is not str or not observed_state.isascii():
            raise ValueError("invalid observed state")
        state = _state(observed_state)
        persistence = _bool("persistence_succeeded", persistence_succeeded)
        owner = _bool("supervisor_owned", supervisor_owned)
        recon = _bool("reconciliation_complete", reconciliation_complete)
        gates = _bool("gates_current", gates_current)
        native_known = _bool("native_state_known", native_state_known)
        if activating or operator_stop is not None:
            _bool("operator_stop", operator_stop)
        if activating or risk_stop is not None:
            _bool("risk_stop", risk_stop)
        if activating:
            _non_negative_int("uncertain_commands", uncertain_commands)
        if action_name == "stop":
            _bool("restart_fence_verified", restart_fence_verified)
            _bool("process_absent", process_absent)
            if restart_policy is not None:
                _text("restart_policy", restart_policy)
        counts = (open_orders, open_positions, protection_orders, uncertain_commands)
        for count in counts:
            if count is not None:
                _non_negative_int("exposure count", count)
    except ValueError:
        return _static_result(
            outcome="DENY",
            reason="INVALID_LIFECYCLE_EVIDENCE",
            command_id=command,
            **preserved,
        )

    if state not in PF81_STATES:
        return _static_result(
            outcome="DENY",
            reason="INVALID_OBSERVED_STATE",
            command_id=command,
            **preserved,
        )
    if not persistence:
        return _static_result(
            outcome="FAILED",
            reason="DESIRED_STATE_PERSISTENCE_FAILED",
            **preserved,
            command_id=command,
        )
    if action_name in {"start", "restart"} and not owner:
        return _static_result(
            outcome="DENY",
            reason="SUPERVISOR_REQUIRED",
            **preserved,
            command_id=command,
        )
    # A persisted operator stop may still need to finish its own fencing.
    completing_stop = action_name == "stop" and retained == "STOPPED" and state in {"RUNNING", "PAUSED"}
    if retained and not completing_stop and action_name != "force_exit":
        return _static_result(
            outcome="DENY",
            reason="PERSISTENT_STOP_ACTIVE",
            command_id=command,
            **preserved,
        )

    if activating and uncertain_commands:
        return _static_result(
            outcome="DENY", reason="UNCERTAIN_STATE", command_id=command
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
        if state not in {"RUNNING", "PAUSED"}:
            return _static_result(
                outcome="DENY", reason="STOP_REQUIRES_ACTIVE_STATE", command_id=command
            )
        return _static_result(
            outcome="QUEUED",
            reason="STOP_ACCEPTED",
            command_id=command,
            desired_state="STOPPED",
            exit_and_protection="CONTINUE_MANAGED",
            restart_fenced=restart_fence_verified,
            process_termination="OBSERVED" if process_absent else "REQUIRED",
            stays_stopped=restart_fence_verified and process_absent,
            flatten=False,
            history_deleted=False,
        )

    if action_name in {"resume", "restart"}:
        required_state = "PAUSED" if action_name == "resume" else "STOPPED"
        if state != required_state:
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
        # Match PF3.3 ownership even for an otherwise valid Resume.
        if owner is not True:
            return _static_result(
                outcome="DENY", reason="SUPERVISOR_REQUIRED", command_id=command
            )
        return _static_result(
            outcome="QUEUED",
            reason=f"{action_name.upper()}_ACCEPTED",
            command_id=command,
            desired_state="RUNNING",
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
        if not (native_known and recon and counts == (0, 0, 0, 0)):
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
        if (
            force_exit_outcome == "VERIFIED"
            and native_known
            and recon
            and counts == (0, 0, 0, 0)
        ):
            return _static_result(
                outcome="VERIFIED",
                reason="FORCE_EXIT_VERIFIED",
                command_id=command,
                desired_state="KILLED" if state == "KILLED" or risk_stop else "STOPPED",
                flatten=True,
            )
        if force_exit_outcome == "VERIFIED":
            return _static_result(
                outcome="DENY",
                reason="FORCE_EXIT_REQUIRES_FLAT_STATE",
                command_id=command,
                **preserved,
            )
        if force_exit_outcome in ("FAILED", "UNCERTAIN"):
            return _static_result(
                outcome=force_exit_outcome,
                reason="FORCE_EXIT_OUTCOME_NOT_VERIFIED",
                command_id=command,
                **preserved,
            )
        return _static_result(
            outcome="DENY",
            reason="FORCE_EXIT_EVIDENCE_REQUIRED",
            command_id=command,
            **preserved,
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

    command = None
    try:
        command = _text("command_id", command_id)
        target_map = _mapping("target", target)
        expected_map = _mapping("expected_target", expected_target)
        allowed = _bool("rbac_allowed", rbac_allowed)
        enabled = _bool("mutating_controls_enabled", mutating_controls_enabled)
    except ValueError:
        return _static_result(
            outcome="DENY", reason="INVALID_CLI_EVIDENCE", command_id=command
        )

    if not {"project_id", "container_id", "image_digest", "labels"} <= set(target_map):
        return _static_result(
            outcome="DENY",
            reason="ARBITRARY_NAME_TARGET_DENIED",
            command_id=command,
        )
    try:
        for identity in (target_map, expected_map):
            if set(identity) != {
                "project_id",
                "container_id",
                "image_digest",
                "labels",
            }:
                raise ValueError("unexpected target fields")
            _text("project_id", identity["project_id"])
            if not _HEX64.fullmatch(_text("container_id", identity["container_id"])):
                raise ValueError("invalid container id")
            if not _digest(identity["image_digest"]):
                raise ValueError("invalid image digest")
            labels = _mapping("labels", identity["labels"])
            _text("strategy_id", labels.get("strategy_id"))
            for key, value in labels.items():
                _text("label", key)
                _text("label value", value)
    except ValueError:
        return _static_result(
            outcome="DENY", reason="INVALID_TARGET", command_id=command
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
