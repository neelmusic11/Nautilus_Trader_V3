"""Allowlisted NUI manual recovery operations.

This module intentionally does not provide a generic shell or Docker exec
surface. Browser input selects a fixed action id and, for strategy actions, an
optional container name that is revalidated against Docker labels server-side.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Any
from urllib.parse import quote
import json
import ipaddress
import os
import re
import threading
import time
import uuid

from fastapi import HTTPException


STARTUP_SLOT_KEY = "fleet:startup:slot"
RECOVERY_LEASE_KEY = "nui:recovery:mutating_lease"
RECOVERY_LEASE_TTL_S = 1800

MAX_OPS = 100
MAX_LOG_LINES = 200
TERMINAL_OP_TTL_S = 86400

_CONTAINER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")

PLATFORM_CONTAINERS = {
    "nt-v3-postgres",
    "nt-v3-manager",
    "nt-v3-health-monitor",
    "nt-v3-binance-data-updater",
    "nt-v3-docker-socket-proxy",
    "nt-v3-redis",
    "nt-v3-backup-scheduler",
    "nt-v3-telegram-relay",
    "nt-v3-backup-socket-proxy",
    "nt-v3-instrument-provider",
}

_SENSITIVE_LOG_KEYS = {
    "Env",
    "Mounts",
    "HostConfig",
    "NetworkSettings",
    "Networks",
    "IPAddress",
    "Config",
}


@dataclass(frozen=True)
class RecoveryAction:
    id: str
    label: str
    severity: str
    mutates: bool
    requires_container: bool = False
    description: str = ""


ACTIONS: dict[str, RecoveryAction] = {
    "pg_freshness": RecoveryAction(
        "pg_freshness",
        "PG freshness",
        "low",
        False,
        description="Check PG marketdata freshness for candles and funding.",
    ),
    "redis_startup_slot_status": RecoveryAction(
        "redis_startup_slot_status",
        "Check Redis startup slot",
        "low",
        False,
        description="Inspect fleet startup throttle slot without returning raw value.",
    ),
    "redis_startup_slot_clear": RecoveryAction(
        "redis_startup_slot_clear",
        "Clear stale Redis startup slot",
        "med",
        True,
        description="Delete fleet startup throttle slot only when it is stale.",
    ),
    "data_updater_startup_catchup": RecoveryAction(
        "data_updater_startup_catchup",
        "Restart updater: startup catch-up",
        "med",
        True,
        description="Restart the updater to trigger startup catch-up for 6h, 1d, and funding.",
    ),
    "strategy_clean_restart": RecoveryAction(
        "strategy_clean_restart",
        "Clean restart strategy",
        "high",
        True,
        requires_container=True,
        description="Clear stale startup slot, restart one strategy, and wait for health.",
    ),
    "strategy_direct_restart": RecoveryAction(
        "strategy_direct_restart",
        "Direct restart strategy",
        "high",
        True,
        requires_container=True,
        description="Restart one validated strategy container and wait for health.",
    ),
    "fleet_quiet_restart": RecoveryAction(
        "fleet_quiet_restart",
        "Quiet fleet restart",
        "high",
        True,
        description="Restart validated strategy containers sequentially.",
    ),
    "fleet_restart_reconcile": RecoveryAction(
        "fleet_restart_reconcile",
        "Restart + reconcile all",
        "high",
        True,
        description="Quiet fleet restart, then enqueue reconciliation for every strategy.",
    ),
}


class RecoveryBusy(RuntimeError):
    def __init__(self, current_op_id: str | None):
        super().__init__("recovery operation already running")
        self.current_op_id = current_op_id


@dataclass
class RecoveryOperation:
    op_id: str
    action_id: str
    actor: str
    mutates: bool
    status: str = "queued"
    created_ts: float = field(default_factory=time.time)
    updated_ts: float = field(default_factory=time.time)
    finished_ts: float | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    logs: deque = field(default_factory=lambda: deque(maxlen=MAX_LOG_LINES))

    def add_log(self, entry: Any) -> None:
        self.logs.append(_sanitize_log_entry(entry))
        self.updated_ts = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "op_id": self.op_id,
            "action_id": self.action_id,
            "status": self.status,
            "mutates": self.mutates,
            "created_ts": self.created_ts,
            "updated_ts": self.updated_ts,
            "finished_ts": self.finished_ts,
            "result": self.result or {},
            "error": self.error,
            "logs": list(self.logs),
        }


_ops: dict[str, RecoveryOperation] = {}
_ops_lock = threading.Lock()


def _sanitize_log_entry(entry: Any) -> dict[str, Any]:
    if isinstance(entry, str):
        return {"ts": time.time(), "message": entry[:1000]}
    if not isinstance(entry, dict):
        return {"ts": time.time(), "message": str(entry)[:1000]}
    out: dict[str, Any] = {"ts": time.time()}
    for key, value in entry.items():
        if key in _SENSITIVE_LOG_KEYS:
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            out[key] = value if not isinstance(value, str) else value[:1000]
        elif key in {"message", "status", "container", "action", "http_status"}:
            out[key] = str(value)[:1000]
    return out


def _cleanup_ops() -> None:
    now = time.time()
    with _ops_lock:
        expired = [
            op_id
            for op_id, op in _ops.items()
            if op.finished_ts is not None and now - op.finished_ts > TERMINAL_OP_TTL_S
        ]
        for op_id in expired:
            _ops.pop(op_id, None)
        if len(_ops) > MAX_OPS:
            for op_id, _op in sorted(_ops.items(), key=lambda item: item[1].created_ts)[: len(_ops) - MAX_OPS]:
                _ops.pop(op_id, None)


def require_recovery_admin(payload: dict) -> None:
    allowed = {
        s.strip()
        for s in os.environ.get("NUI_RECOVERY_ADMINS", "admin").split(",")
        if s.strip()
    }
    if payload.get("sub") not in allowed:
        raise HTTPException(status_code=403, detail="Recovery admin permission required")


def list_actions() -> list[dict[str, Any]]:
    return [
        {
            "id": a.id,
            "label": a.label,
            "severity": a.severity,
            "mutates": a.mutates,
            "requires_container": a.requires_container,
            "description": a.description,
        }
        for a in ACTIONS.values()
    ]


def evaluate_recovery_episode(episode: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a PF6.2 recovery episode without persistence or dispatch.

    This is a static contract seam. It deliberately does not call the existing
    Redis, database, Docker, thread or venue helpers in this module. A runtime
    recovery implementation must consume equivalent durable evidence and keep
    reconcile-only work observe-only.
    """
    identity_fields = (
        "account_uid",
        "account_mode",
        "strategy_id",
        "config_identity",
        "source_identity",
        "accounting_epoch",
    )
    allowed_postconditions = {
        "flat_or_verified",
        "positionless_or_protected",
        "no_uncertain_commands",
        "fresh_reconciliation",
        "accounting_tied_out",
        "rollback_delta_preserved",
    }

    def valid_text(value: Any) -> bool:
        return type(value) is str and value.isprintable() and bool(value) and value == value.strip()

    reasons: list[str] = []
    if not isinstance(episode, dict):
        return {
            "outcome": "denied",
            "reasons": ["episode_not_object"],
            "dispatch_allowed": False,
            "venue_mutation": False,
            "observe_only": True,
            "terminal": False,
            "restart_safe": False,
        }

    if episode.get("schema_version") != "nt-v4-pf6-recovery/v1":
        reasons.append("schema_version_mismatch")
    episode_id = episode.get("episode_id")
    operation_id = episode.get("operation_id")
    if not episode_id or not operation_id:
        reasons.append("episode_identity_missing")
    if not valid_text(episode_id) or not valid_text(operation_id):
        reasons.append("episode_identity_invalid")

    for field_name in identity_fields:
        value = episode.get(field_name)
        if not valid_text(value):
            reasons.append(f"missing_{field_name}")

    if episode.get("account_mode") not in ("HEDGING", "NETTING"):
        reasons.append("unsupported_account_mode")

    action = episode.get("action")
    if not valid_text(action) or action not in {"reconcile_only", "exchange_mutation"}:
        action = None
        reasons.append("unsupported_action")

    expected_version = episode.get("expected_version")
    observed_version = episode.get("observed_version")
    if (
        not isinstance(expected_version, int)
        or isinstance(expected_version, bool)
        or expected_version < 0
    ):
        reasons.append("invalid_expected_version")
    if (
        not isinstance(observed_version, int)
        or isinstance(observed_version, bool)
        or observed_version < 0
    ):
        reasons.append("invalid_observed_version")
    if isinstance(expected_version, int) and isinstance(observed_version, int):
        if expected_version != observed_version:
            reasons.append("cas_version_mismatch")

    lease = episode.get("lease")
    if not isinstance(lease, dict):
        reasons.append("lease_missing")
    else:
        if lease.get("state") != "HELD":
            reasons.append("lease_not_held")
        owner = lease.get("owner")
        expected_owner = lease.get("expected_owner")
        if not valid_text(owner):
            reasons.append("lease_owner_missing")
        if not valid_text(expected_owner):
            reasons.append("lease_owner_binding_missing")
        elif owner != expected_owner:
            reasons.append("lease_owner_binding_mismatch")
        if lease.get("operation_id") != operation_id:
            reasons.append("lease_operation_binding_mismatch")
        generation = lease.get("generation")
        expected_generation = lease.get("expected_generation")
        if not isinstance(generation, int) or not isinstance(expected_generation, int):
            reasons.append("lease_generation_missing")
        elif (
            isinstance(generation, bool)
            or isinstance(expected_generation, bool)
            or generation < 1
            or expected_generation < 1
        ):
            reasons.append("lease_generation_invalid")
        elif generation != expected_generation:
            reasons.append("stale_lease_generation")

    intent = episode.get("intent")
    if not isinstance(intent, dict) or not intent.get("id"):
        reasons.append("intent_missing")
    else:
        if not valid_text(intent.get("id")):
            reasons.append("intent_identity_invalid")
        if intent.get("episode_id") != episode_id:
            reasons.append("intent_episode_binding_mismatch")
        if intent.get("operation_id") != operation_id:
            reasons.append("intent_operation_binding_mismatch")
        if (
            intent.get("persisted") is not True
            or intent.get("pre_dispatch") is not True
        ):
            reasons.append("pre_dispatch_intent_missing")

    durable = episode.get("durable")
    if not isinstance(durable, dict):
        reasons.append("restart_durability_missing")
    else:
        if durable.get("episode_id") != episode_id:
            reasons.append("durable_episode_binding_mismatch")
        if durable.get("operation_id") != operation_id:
            reasons.append("durable_operation_binding_mismatch")
        if (
            durable.get("persisted") is not True
            or durable.get("survives_restart") is not True
        ):
            reasons.append("restart_durability_missing")

    restart = episode.get("restart")
    if not isinstance(restart, dict):
        reasons.append("restart_reconciliation_missing")
    else:
        if restart.get("episode_id") != episode_id:
            reasons.append("restart_episode_binding_mismatch")
        if restart.get("operation_id") != operation_id:
            reasons.append("restart_operation_binding_mismatch")
        if restart.get("recovered") is not True:
            reasons.append("restart_reconciliation_missing")

    idempotency = episode.get("idempotency")
    if not isinstance(idempotency, dict) or not idempotency.get("key"):
        reasons.append("idempotency_key_missing")
    else:
        if not valid_text(idempotency.get("key")):
            reasons.append("idempotency_identity_invalid")
        if not isinstance(idempotency.get("prior_terminal"), bool) or not isinstance(
            idempotency.get("duplicate_conflict"), bool
        ):
            reasons.append("idempotency_state_invalid")
        if idempotency.get("episode_id") != episode_id:
            reasons.append("idempotency_episode_binding_mismatch")
        if idempotency.get("operation_id") != operation_id:
            reasons.append("idempotency_operation_binding_mismatch")
        if idempotency.get("duplicate_conflict") is True:
            reasons.append("idempotency_conflict")

    retry = episode.get("retry")
    if not isinstance(retry, dict):
        reasons.append("retry_policy_missing")
    else:
        attempt = retry.get("attempt")
        max_attempts = retry.get("max_attempts")
        if (
            not isinstance(attempt, int)
            or isinstance(attempt, bool)
            or not isinstance(max_attempts, int)
            or isinstance(max_attempts, bool)
            or max_attempts <= 0
            or attempt < 0
            or attempt > max_attempts
        ):
            reasons.append("retry_policy_invalid")
        elif attempt >= max_attempts:
            pending_outcome = episode.get("outcome")
            pending_type = (
                pending_outcome.get("type")
                if isinstance(pending_outcome, dict)
                else None
            )
            if not valid_text(pending_type) or pending_type not in {"NO_OP", "TERMINAL_SUCCESS", "FAILED"}:
                reasons.append("retry_budget_exhausted")

    policy = episode.get("policy")
    account_uid = episode.get("account_uid")
    if not isinstance(policy, dict):
        reasons.append("policy_missing")
    else:
        if policy.get("allowed") is not True:
            reasons.append("policy_denied")
        if policy.get("scope") != f"account:{account_uid}":
            reasons.append("policy_scope_mismatch")
        policy_identity = policy.get("identity")
        if not isinstance(policy_identity, dict):
            reasons.append("policy_identity_missing")
        else:
            for field_name in identity_fields:
                if policy_identity.get(field_name) != episode.get(field_name):
                    reasons.append("policy_identity_mismatch")
                    break

    risk = episode.get("risk")
    if not isinstance(risk, dict):
        reasons.append("risk_denied")
    else:
        if risk.get("episode_id") != episode_id:
            reasons.append("risk_episode_binding_mismatch")
        if risk.get("operation_id") != operation_id:
            reasons.append("risk_operation_binding_mismatch")
        if risk.get("allowed") is not True:
            reasons.append("risk_denied")

    postconditions = episode.get("postconditions")
    if not isinstance(postconditions, dict):
        reasons.append("postconditions_missing")
    else:
        if postconditions.get("episode_id") != episode_id:
            reasons.append("postconditions_episode_binding_mismatch")
        if postconditions.get("operation_id") != operation_id:
            reasons.append("postconditions_operation_binding_mismatch")
        required = postconditions.get("required")
        if action == "exchange_mutation" and (not isinstance(required, list) or not required):
            reasons.append("postconditions_required")
        elif not isinstance(required, list) or any(
            not valid_text(condition) or condition not in allowed_postconditions
            for condition in required
        ) or len(required) != len(set(required)):
            reasons.append("postconditions_invalid")
        if (required or "satisfied" in postconditions) and postconditions.get("satisfied") is not True:
            reasons.append("postconditions_incomplete")

    outcome = episode.get("outcome")
    # Optional context cannot contradict the episode, even on evidence
    # whose required v1 fields bind only a subset of the identity.
    for record in (
        lease, intent, durable, restart, idempotency, retry, policy,
        policy.get("identity") if isinstance(policy, dict) else None,
        risk, postconditions, outcome,
    ):
        if isinstance(record, dict) and any(
            key in record and (not valid_text(record[key]) or record[key] != episode.get(key))
            for key in ("episode_id", "operation_id", *identity_fields)
        ):
            reasons.append("evidence_identity_mismatch")
            break

    outcome_type = outcome.get("type") if isinstance(outcome, dict) else None
    outcome_known = outcome.get("known") if isinstance(outcome, dict) else False
    if not valid_text(outcome_type):
        outcome_type = None
    if outcome_type not in {
        "RECONCILED",
        "NO_OP",
        "TERMINAL_SUCCESS",
        "DISPATCH_PENDING",
        "UNCERTAIN",
        "FAILED",
    }:
        reasons.append("outcome_type_invalid")
    if outcome_known is not True or outcome_type == "UNCERTAIN":
        reasons.append("uncertain_outcome")

    allowed_outcomes = {
        "reconcile_only": {"RECONCILED", "NO_OP", "UNCERTAIN"},
        "exchange_mutation": {
            "NO_OP",
            "TERMINAL_SUCCESS",
            "DISPATCH_PENDING",
            "UNCERTAIN",
            "FAILED",
        },
    }
    if action in allowed_outcomes and outcome_type not in allowed_outcomes[action]:
        reasons.append("action_outcome_mismatch")

    if action == "exchange_mutation" and (
        not isinstance(policy, dict) or policy.get("scope_approved") is not True
    ):
        reasons.append("explicit_scope_approval_required")

    duplicate_terminal = (
        isinstance(idempotency, dict) and idempotency.get("prior_terminal") is True
    )
    if duplicate_terminal and outcome_type not in {
        "RECONCILED",
        "NO_OP",
        "TERMINAL_SUCCESS",
        "FAILED",
    }:
        reasons.append("idempotency_outcome_mismatch")
    hard_denial_reasons = {
        "idempotency_conflict",
        "idempotency_outcome_mismatch",
        "idempotency_state_invalid",
    }
    if duplicate_terminal and not reasons:
        final_outcome = "terminal_no_op"
    elif reasons:
        final_outcome = (
            "denied"
            if hard_denial_reasons.intersection(reasons)
            or "uncertain_outcome" not in reasons
            else "uncertain"
        )
    elif action == "reconcile_only":
        final_outcome = "reconcile_only"
    elif outcome_type == "NO_OP":
        final_outcome = "terminal_no_op"
    elif outcome_type == "TERMINAL_SUCCESS":
        final_outcome = "terminal_success"
    elif outcome_type == "FAILED":
        final_outcome = "terminal_failure"
    else:
        final_outcome = "ready_for_scoped_dispatch"

    return {
        "outcome": final_outcome,
        "reasons": list(dict.fromkeys(reasons)),
        "dispatch_allowed": final_outcome == "ready_for_scoped_dispatch",
        "venue_mutation": False,
        "observe_only": action == "reconcile_only",
        "terminal": final_outcome
        in {"terminal_no_op", "terminal_success", "terminal_failure"},
        "restart_safe": not reasons,
    }


def evaluate_recovery_replay(replay: dict[str, Any]) -> dict[str, Any]:
    """Evaluate an adversarial recovery replay without I/O or mutation.

    PF6.3 uses this pure seam as a disposable in-memory simulator contract. It
    consumes event evidence, suppresses duplicate or conflicting re-dispatch,
    and fails closed on ambiguity. It never talks to a database, supervisor,
    Docker, credential store, exchange, or Nautilus runtime.
    """
    expected_schema = "nt-v4-pf6-recovery-replay/v1"
    allowed_event_types = {
        "COMMAND_INTENT",
        "INTENT_PERSISTED",
        "DISPATCH_ATTEMPT",
        "VENUE_ACK",
        "DISCONNECT",
        "TIMEOUT",
        "DB_FAILURE",
        "DB_RECOVERED",
        "PROCESS_RESTART",
        "OWNER_OBSERVED",
        "RECONCILIATION",
        "FILL",
        "CANCEL_REQUEST",
        "CANCEL_ACK",
        "PROTECTION_OBSERVED",
        "OPERATOR_RESUME",
    }
    identity_fields = (
        "account_uid",
        "account_mode",
        "strategy_id",
        "config_identity",
        "source_identity",
        "accounting_epoch",
        "owner_id",
    )

    def valid_text(value: Any) -> bool:
        return type(value) is str and bool(value) and value.isprintable() and value == value.strip()

    def result_template() -> dict[str, Any]:
        return {
            "outcome": "DENIED",
            "reasons": [],
            "converged": False,
            "redispatch_allowed": False,
            "auto_cancel_allowed": False,
            "auto_resume": False,
            "readiness": "STOPPED",
            "protective_orders_retained": False,
            "protection_required": False,
            "unknown_owner": False,
            "uncertain": True,
            "duplicate_events_suppressed": 0,
            "out_of_order": False,
            "observed_dispatch_attempts": 0,
            "duplicate_dispatch_suppressed": False,
            "opposite_order_suppressed": False,
            "venue_mutation": False,
            "runtime_effect": False,
        }

    result = result_template()
    reasons: list[str] = []

    def add_reason(reason: str) -> None:
        if reason not in reasons:
            reasons.append(reason)

    if not isinstance(replay, dict):
        result["reasons"] = ["replay_not_object"]
        return result
    if replay.get("schema_version") != expected_schema:
        add_reason("schema_version_mismatch")
    for field_name in identity_fields:
        if not valid_text(replay.get(field_name)):
            add_reason(f"missing_{field_name}")
    if replay.get("account_mode") not in ("NETTING", "HEDGING"):
        add_reason("unsupported_account_mode")
    if not valid_text(replay.get("desired_state")) or replay["desired_state"] not in {
        "RUNNING",
        "PAUSED",
        "REDUCING",
        "KILLED",
        "STOPPED",
    }:
        add_reason("invalid_desired_state")

    raw_events = replay.get("events")
    if not isinstance(raw_events, list) or not raw_events:
        add_reason("events_missing")
        result["reasons"] = reasons
        return result

    def plain_json(value: Any) -> bool:
        if type(value) is dict:
            return all(type(key) is str and plain_json(item) for key, item in value.items())
        if type(value) is list:
            return all(plain_json(item) for item in value)
        return value is None or type(value) in (str, int, float, bool)

    payloads: dict[str, str] = {}
    unique_events: dict[str, dict[str, Any]] = {}
    input_sequences: list[int] = []
    for event in raw_events:
        if not isinstance(event, dict):
            add_reason("event_not_object")
            continue
        event_id = event.get("event_id")
        sequence = event.get("sequence")
        event_type = event.get("type")
        if not valid_text(event_id):
            add_reason("event_identity_invalid")
            continue
        if (
            not isinstance(sequence, int)
            or isinstance(sequence, bool)
            or sequence < 1
        ):
            add_reason("event_sequence_invalid")
            continue
        if not valid_text(event_type) or event_type not in allowed_event_types:
            add_reason("event_type_invalid")
            continue
        if any(
            name in event and (not valid_text(event[name]) or event[name] != replay.get(name))
            for name in identity_fields
        ):
            add_reason("event_context_mismatch")
        if "operation_id" in event and not valid_text(event["operation_id"]):
            add_reason("event_operation_identity_invalid")
            continue
        # Compare the delivery envelope separately. Escaping to ASCII can
        # alias distinct Unicode strings; sequence is already an integer.
        try:
            if not plain_json(event):
                raise ValueError("non-JSON replay evidence")
            payload = {k: v for k, v in event.items() if k not in ("event_id", "sequence")}
            encoded = json.dumps(payload, sort_keys=True, allow_nan=False, ensure_ascii=False)
        except (ValueError, TypeError, RecursionError):
            add_reason("acknowledgement_invalid" if event_type == "VENUE_ACK" else "event_payload_invalid")
            continue
        if event_id in unique_events:
            previous = unique_events[event_id]
            if previous["sequence"] == sequence and payloads[event_id] == encoded:
                result["duplicate_events_suppressed"] += 1
            else:
                if previous["type"] == event_type == "COMMAND_INTENT":
                    result["opposite_order_suppressed"] = True
                add_reason("conflicting_duplicate_event")
            continue
        payloads[event_id] = encoded
        unique_events[event_id] = event
        input_sequences.append(sequence)

    if not unique_events:
        add_reason("events_invalid")
        result["reasons"] = reasons
        return result

    ordered_events = sorted(
        unique_events.values(), key=lambda event: (event["sequence"], event["event_id"])
    )
    ordered_sequences = [event["sequence"] for event in ordered_events]
    if input_sequences != ordered_sequences or len(set(ordered_sequences)) != len(
        ordered_sequences
    ):
        result["out_of_order"] = True
        add_reason("events_out_of_order")
    if any(sequence != i for i, sequence in enumerate(ordered_sequences, start=1)):
        add_reason("event_sequence_gap")

    operation_id: str | None = None
    command_fingerprint: tuple[Any, ...] | None = None
    intent_persisted = False
    dispatch_observed = False
    acknowledgement_observed = False
    first_ack: str | None = None
    database_failed = False
    database_recovered = False
    restarted = False
    explicit_resume = False
    unknown_owner = False
    reconciled = False
    reconciliation_resolved = False
    reconciliation_seen = False
    reconciliation_stale = False
    command_state: str | None = None
    protection_required = False
    protection_retained = False
    protection_missing = False
    fill_seen = False
    cancel_seen = False
    canceled_observed = False
    ambiguous_command = False

    operation_event_types = {
        "COMMAND_INTENT",
        "INTENT_PERSISTED",
        "DISPATCH_ATTEMPT",
        "VENUE_ACK",
        "DISCONNECT",
        "TIMEOUT",
        "PROCESS_RESTART",
        "FILL",
        "CANCEL_REQUEST",
        "CANCEL_ACK",
        "PROTECTION_OBSERVED",
        "OPERATOR_RESUME",
        "OWNER_OBSERVED",
        "RECONCILIATION",
    }

    for event in ordered_events:
        event_type = event["type"]
        event_operation_id = event.get("operation_id")
        # A prior approval cannot authorize a new observation or reconciliation.
        if event_type != "OPERATOR_RESUME":
            explicit_resume = False
        if event_type in {
            "COMMAND_INTENT",
            "INTENT_PERSISTED",
            "DISPATCH_ATTEMPT",
            "VENUE_ACK",
            "DISCONNECT",
            "TIMEOUT",
            "DB_FAILURE",
            "DB_RECOVERED",
            "PROCESS_RESTART",
            "OWNER_OBSERVED",
            "FILL",
            "CANCEL_REQUEST",
            "CANCEL_ACK",
            "PROTECTION_OBSERVED",
        }:
            if reconciliation_seen:
                reconciliation_stale = True
            reconciliation_resolved = False
        # DB events may describe a global outage; an explicit binding
        # still has to identify the same operation, even before an intent.
        if event_type in operation_event_types or "operation_id" in event:
            if not valid_text(event_operation_id):
                add_reason("event_operation_identity_invalid")
                continue
            if operation_id is None:
                operation_id = event_operation_id
            elif operation_id != event_operation_id:
                add_reason("event_operation_binding_mismatch")
                ambiguous_command = True
                continue

        if (event_type == "COMMAND_INTENT" and intent_persisted) or (
            event_type in {"COMMAND_INTENT", "INTENT_PERSISTED"} and dispatch_observed
        ):
            add_reason("command_phase_regressed")

        if event_type == "COMMAND_INTENT":
            fingerprint = (
                event.get("command"),
                event.get("side"),
                event.get("quantity"),
            )
            if not all(valid_text(value) for value in fingerprint):
                add_reason("command_intent_invalid")
                continue
            if command_fingerprint is None:
                command_fingerprint = fingerprint
            elif command_fingerprint != fingerprint:
                ambiguous_command = True
                result["opposite_order_suppressed"] = True
                add_reason("conflicting_command_intent")
            continue

        if event_type == "INTENT_PERSISTED":
            if command_fingerprint is None:
                add_reason("persistence_without_intent")
            elif database_failed:
                add_reason("persistence_during_database_failure")
                ambiguous_command = True
            else:
                intent_persisted = True
            continue

        if event_type == "DISPATCH_ATTEMPT":
            if dispatch_observed:
                # Identical event redeliveries were already removed above.
                add_reason("multiple_dispatch_attempts")
            dispatch_observed = True
            result["observed_dispatch_attempts"] += 1
            if not intent_persisted:
                add_reason("dispatch_before_persistence")
                ambiguous_command = True
            if database_failed:
                add_reason("dispatch_during_database_failure")
                ambiguous_command = True
            continue

        if event_type == "VENUE_ACK":
            if not dispatch_observed:
                add_reason("ack_without_dispatch")
                ambiguous_command = True
            payload_text = payloads[event["event_id"]]
            if first_ack is None:
                first_ack = payload_text
            elif first_ack != payload_text:
                add_reason("conflicting_acknowledgement")
            elif dispatch_observed:
                add_reason("duplicate_acknowledgement_suppressed")
            acknowledgement_observed = True
            continue

        if event_type in {"DISCONNECT", "TIMEOUT"}:
            if dispatch_observed and not acknowledgement_observed:
                ambiguous_command = True
                add_reason("dispatch_result_unknown")
            continue

        if event_type == "DB_FAILURE":
            database_failed = True
            database_recovered = False
            ambiguous_command = True
            add_reason("database_unavailable")
            continue

        if event_type == "DB_RECOVERED":
            database_recovered = True
            continue

        if event_type == "PROCESS_RESTART":
            restarted = True
            if dispatch_observed and not acknowledgement_observed:
                ambiguous_command = True
                add_reason("restart_with_uncertain_command")
            if not intent_persisted and dispatch_observed:
                add_reason("restart_persistence_gap")
            continue

        if event_type == "OWNER_OBSERVED":
            owner_state = event.get("owner_state")
            if owner_state not in ("KNOWN", "UNKNOWN"):
                add_reason("reconciliation_state_invalid")
            if owner_state != "KNOWN" or event.get("owner_id") != replay.get("owner_id"):
                unknown_owner = True
                add_reason("unknown_owner")
            continue

        if event_type == "RECONCILIATION":
            reconciliation_seen = True
            reconciliation_stale = False
            complete_value = event.get("complete")
            complete = complete_value is True
            owner_state = event.get("owner_state")
            command_state = event.get("command_state")
            protection_state = event.get("protection_state")
            # A missing delivery does not erase a terminal observation.
            fill_seen = fill_seen or command_state == "FILLED"
            canceled_observed = canceled_observed or command_state == "CANCELED"
            if (
                not isinstance(complete_value, bool)
                or not isinstance(event.get("uncertain_commands", False), bool)
                or owner_state not in ("KNOWN", "UNKNOWN")
                or command_state not in ("NONE", "OPEN", "FILLED", "CANCELED", "UNKNOWN")
                or protection_state not in ("RETAINED", "ABSENT", "NOT_REQUIRED", "UNKNOWN")
            ):
                add_reason("reconciliation_state_invalid")
            if owner_state != "KNOWN":
                unknown_owner = True
                add_reason("unknown_owner")
            if command_state == "UNKNOWN":
                ambiguous_command = True
                add_reason("command_state_unknown")
            protection_retained = complete and protection_state == "RETAINED"
            if protection_state == "ABSENT":
                protection_missing = True
            if protection_state == "UNKNOWN":
                add_reason("protection_unknown")
            elif complete and protection_retained and "protection_unknown" in reasons:
                reasons.remove("protection_unknown")
            reconciled = complete and owner_state == "KNOWN"
            reconciliation_resolved = reconciled and command_state != "UNKNOWN"
            if event.get("uncertain_commands") is True:
                ambiguous_command = True
                add_reason("uncertain_commands_present")
            continue

        if event_type == "FILL":
            fill_seen = True
            fill_state = event.get("fill_state")
            if fill_state not in ("PARTIAL", "FULL"):
                add_reason("fill_state_invalid")
                ambiguous_command = True
            if fill_state == "PARTIAL":
                protection_required = True
            continue

        if event_type in {"CANCEL_REQUEST", "CANCEL_ACK"}:
            cancel_seen = True
            if event_type == "CANCEL_REQUEST" and unknown_owner:
                add_reason("unknown_owner_cancel_suppressed")
            continue

        if event_type == "PROTECTION_OBSERVED":
            protection_state = event.get("protection_state")
            if (
                type(event.get("required")) is not bool
                or protection_state not in ("RETAINED", "ABSENT", "UNKNOWN", "NOT_REQUIRED")
                or (event.get("required") is True and protection_state == "NOT_REQUIRED")
            ):
                add_reason("reconciliation_state_invalid")
            protection_required = event.get("required") is True or protection_required
            protection_retained = protection_state == "RETAINED"
            if protection_state == "UNKNOWN":
                add_reason("protection_unknown")
            elif protection_state == "ABSENT":
                protection_missing = True
            continue

        if event_type == "OPERATOR_RESUME":
            if type(event.get("approved")) is not bool:
                add_reason("reconciliation_state_invalid")
            explicit_resume = reconciliation_resolved and event.get("approved") is True

    # IOC remainders may be canceled without a local request or ACK.
    # Both histories lack remaining-goal proof; only one proves a race.
    unresolved_cancel_fill = fill_seen and (cancel_seen or canceled_observed)
    if fill_seen and cancel_seen:
        add_reason("cancel_fill_race")
    if fill_seen and canceled_observed:
        add_reason("cancel_fill_goal_unverified")
    if protection_required and not protection_retained:
        protection_missing = True
        add_reason("protection_not_retained")
    if unknown_owner:
        result["unknown_owner"] = True
        result["auto_cancel_allowed"] = False
    if restarted and not intent_persisted and dispatch_observed:
        ambiguous_command = True
    if database_failed and not database_recovered:
        ambiguous_command = True
    if reconciliation_resolved and not result["out_of_order"] and not unknown_owner:
        ambiguous_command = False
        reasons = [
            reason
            for reason in reasons
            if reason
            not in {
                "dispatch_result_unknown",
                "restart_with_uncertain_command",
                "command_state_unknown",
            }
        ]
        if database_recovered:
            reasons = [
                reason for reason in reasons if reason != "database_unavailable"
            ]
    if protection_missing or unresolved_cancel_fill or result["out_of_order"]:
        ambiguous_command = True

    if reconciliation_stale:
        reconciled = False
        add_reason("reconciliation_incomplete")
    elif not reconciled:
        add_reason("reconciliation_incomplete")

    # A cancel/fill race can coexist with independently confirmed protection.
    # Never derive retention from ambiguous, malformed or cross-operation evidence.
    result["protective_orders_retained"] = (
        protection_retained and reconciled and not protection_missing
        and not unknown_owner and not result["out_of_order"]
        and set(reasons) <= {
            "cancel_fill_race", "cancel_fill_goal_unverified",
            "duplicate_acknowledgement_suppressed",
        }
    )
    result["protection_required"] = protection_required
    # Only an identical, suppressed acknowledgement is informational.
    # Unknown failure reasons must never implicitly grant readiness.
    result["uncertain"] = bool(
        set(reasons) - {"duplicate_acknowledgement_suppressed"}
        or ambiguous_command or unknown_owner or protection_missing or unresolved_cancel_fill
        or (protection_required and not result["protective_orders_retained"])
    )
    result["reasons"] = reasons

    structural_reasons = {
        "schema_version_mismatch",
        "missing_account_uid",
        "missing_account_mode",
        "unsupported_account_mode",
        "event_context_mismatch",
        "missing_strategy_id",
        "missing_config_identity",
        "missing_source_identity",
        "missing_accounting_epoch",
        "missing_owner_id",
        "invalid_desired_state",
        "events_missing",
        "events_invalid",
        "event_not_object",
        "event_identity_invalid",
        "event_sequence_invalid",
        "event_type_invalid",
        "event_operation_identity_invalid",
        "command_intent_invalid",
        "fill_state_invalid",
        "reconciliation_state_invalid",
    }
    if structural_reasons.intersection(reasons):
        result["outcome"] = "DENIED"
        result["uncertain"] = True
        return result

    result["converged"] = bool(
        reconciled
        and not result["uncertain"]
        and not unknown_owner
        and not protection_missing
        and not unresolved_cancel_fill
        and not result["out_of_order"]
    )
    if result["converged"]:
        result["outcome"] = "CONVERGED_STOPPED"
    elif unknown_owner:
        result["outcome"] = "STOPPED_UNKNOWN_OWNER"
    elif protection_missing:
        result["outcome"] = "STOPPED_UNPROTECTED"
    elif result["out_of_order"] or unresolved_cancel_fill:
        result["outcome"] = "STOPPED_RECONCILE_REQUIRED"
    elif database_failed and not database_recovered:
        result["outcome"] = "STOPPED_DATABASE_UNAVAILABLE"
    elif not reconciled:
        result["outcome"] = "STOPPED_RECONCILE_REQUIRED"
    elif result["uncertain"]:
        result["outcome"] = "STOPPED_UNCERTAIN"

    if result["converged"] and explicit_resume and replay.get("desired_state") == "RUNNING":
        result["readiness"] = "READY"
    result["auto_resume"] = False
    result["redispatch_allowed"] = False
    result["auto_cancel_allowed"] = False
    result["outcome"] = result["outcome"]
    return result


def _redis_db0():
    from nui.manager import manager as _mgr

    if not _mgr._REDIS_AVAILABLE:
        raise RuntimeError("redis client library unavailable")
    return _mgr._redis_lib.Redis(
        host=os.environ.get("REDIS_HOST", "nt-v3-redis"),
        port=int(os.environ.get("REDIS_PORT", 6379)),
        db=0,
        socket_connect_timeout=2,
        socket_timeout=2,
        decode_responses=True,
    )


def startup_slot_status() -> dict[str, Any]:
    r = _redis_db0()
    exists = bool(r.exists(STARTUP_SLOT_KEY))
    ttl = int(r.ttl(STARTUP_SLOT_KEY)) if exists else -2
    stale = exists and ttl <= 0
    return {"key": STARTUP_SLOT_KEY, "exists": exists, "ttl": ttl, "stale": stale}


def clear_stale_startup_slot() -> dict[str, Any]:
    status = startup_slot_status()
    if not status["exists"] or not status["stale"]:
        return {**status, "deleted": 0}
    deleted = int(_redis_db0().delete(STARTUP_SLOT_KEY))
    return {**status, "deleted": deleted}


def acquire_mutating_lease(op_id: str) -> None:
    r = _redis_db0()
    acquired = bool(r.set(RECOVERY_LEASE_KEY, op_id, nx=True, ex=RECOVERY_LEASE_TTL_S))
    if not acquired:
        current = r.get(RECOVERY_LEASE_KEY)
        raise RecoveryBusy(str(current) if current else None)


def renew_mutating_lease(op_id: str) -> None:
    r = _redis_db0()
    if r.get(RECOVERY_LEASE_KEY) == op_id:
        r.expire(RECOVERY_LEASE_KEY, RECOVERY_LEASE_TTL_S)


def release_mutating_lease(op_id: str) -> None:
    try:
        r = _redis_db0()
        if r.get(RECOVERY_LEASE_KEY) == op_id:
            r.delete(RECOVERY_LEASE_KEY)
    except Exception:
        pass


def _decode_docker_body(body: bytes | str | None) -> str:
    if body is None:
        return ""
    if isinstance(body, bytes):
        return body.decode("utf-8", errors="replace")
    return str(body)


def _docker_json(method: str, path: str, timeout: int = 10) -> Any:
    from nui.manager import manager as _mgr

    code, body = _mgr._docker_request(method, path, timeout=timeout)
    if code < 200 or code >= 300:
        raise RuntimeError(f"docker proxy returned HTTP {code}")
    text = _decode_docker_body(body)
    return json.loads(text or "null")


def _container_path(name: str, suffix: str) -> str:
    return "/containers/" + quote(name, safe="") + suffix


def _container_name(container: dict[str, Any]) -> str:
    names = container.get("Names") or []
    if not names:
        return ""
    return str(names[0]).lstrip("/")


def discover_strategy_containers() -> list[str]:
    from nui.manager import manager as _mgr

    code, body = _mgr._docker_request("GET", "/containers/json?all=1", timeout=10)
    if code != 200:
        raise RuntimeError(f"docker proxy returned HTTP {code}")
    arr = json.loads(_decode_docker_body(body) or "[]")
    names: list[str] = []
    for container in arr:
        labels = container.get("Labels") or {}
        name = _container_name(container)
        if labels.get("nautilus.monitor") != "true":
            continue
        if not name.startswith("nt-v3-"):
            continue
        if name in PLATFORM_CONTAINERS:
            continue
        if not _CONTAINER_RE.fullmatch(name):
            continue
        names.append(name)
    return sorted(set(names))


def validate_strategy_container(name: str) -> str:
    if not _CONTAINER_RE.fullmatch(str(name or "")):
        raise ValueError("invalid container name")
    if name not in discover_strategy_containers():
        raise ValueError(f"{name} is not a strategy container")
    return name


def list_targets() -> list[dict[str, Any]]:
    targets = []
    for name in discover_strategy_containers():
        row = {"name": name}
        try:
            state = inspect_container(name).get("State") or {}
            row["state"] = "running" if state.get("Running") else "stopped"
            row["health"] = (state.get("Health") or {}).get("Status") or "missing_healthcheck"
        except Exception as exc:
            row["state"] = "unknown"
            row["health"] = "unknown"
            row["detail"] = str(exc)[:200]
        targets.append(row)
    return targets


def inspect_container(name: str) -> dict[str, Any]:
    return _docker_json("GET", _container_path(name, "/json"), timeout=10)


def _postgres_client_addr(inspected: dict[str, Any]) -> str:
    networks = ((inspected.get("NetworkSettings") or {}).get("Networks") or {})
    network = networks.get("nt-v3-nautilus-net")
    raw = str(network.get("IPAddress") or "").strip() if isinstance(network, dict) else ""
    try:
        return str(ipaddress.ip_address(raw)) if raw else ""
    except ValueError:
        return ""


def _create_pending_restart_event(
    strategy_id: str,
    container_id: str,
    expected_client_addr: str,
) -> str:
    """Commit PENDING evidence before any operator Docker actuation."""
    from nui.manager import manager as _mgr

    event_id = str(uuid.uuid4())
    correlation_id = str(uuid.uuid4())
    with _mgr.get_db() as db:
        db.execute(
            """
            INSERT INTO strategy_restart_drawdown_events (
                id, strategy_id, container_id, expected_client_addr,
                restart_source, correlation_id, expires_at, state
            ) VALUES (?, ?, ?, ?::inet, 'operator', ?,
                      statement_timestamp() + (15 * INTERVAL '1 minute'), 'PENDING')
            RETURNING id
            """,
            (event_id, strategy_id, container_id, expected_client_addr, correlation_id),
        )
    return event_id


def _terminal_restart_block_reason(db: Any, strategy_id: str, action: str, *, lock: bool) -> str:
    strategy_sql = (
        "SELECT id FROM strategies WHERE id=? FOR UPDATE"
        if lock else "SELECT id FROM strategies WHERE id=?"
    )
    latch_sql = (
        "SELECT state, version FROM strategy_terminal_kill_latch WHERE strategy_id=? FOR UPDATE"
        if lock else "SELECT state, version FROM strategy_terminal_kill_latch WHERE strategy_id=?"
    )
    if db.execute(strategy_sql, (strategy_id,)).fetchone() is None:
        return f"strategy lookup failed; {action} blocked"
    latch = db.execute(latch_sql, (strategy_id,)).fetchone()
    if latch is None:
        return ""
    state = str(latch["state"] if hasattr(latch, "keys") else latch[0]).strip()
    version = latch["version"] if hasattr(latch, "keys") else latch[1]
    if state != "NOT_KILLED" or not isinstance(version, int) or isinstance(version, bool) or version <= 0:
        return f"terminal KILLED/UNKNOWN state; {action} blocked"
    return ""


def _container_action_guarded(name: str, action: str, timeout: int = 30) -> dict[str, Any]:
    """Act on one exact container, blocking strategy latch bypasses.

    Operator recovery is allowed for non-strategy infrastructure containers,
    but a label-backed strategy is authorized only inside a transaction which
    locks the same parent row used by the terminal-kill writer.  Docker is
    addressed by the inspected immutable ID, never the mutable request name.
    """
    from nui.manager import manager as _mgr

    if action not in {"restart", "start"} or not _CONTAINER_RE.fullmatch(str(name or "")):
        raise ValueError("invalid container name")
    inspected = inspect_container(name)
    actual_name = str(inspected.get("Name") or "").lstrip("/")
    container_id = str(inspected.get("Id") or "").strip()
    labels = (inspected.get("Config") or {}).get("Labels") or {}
    strategy_id = str(labels.get("nautilus.strategy_id") or "").strip()
    if actual_name != name or not container_id:
        raise RuntimeError(f"container mapping changed; {action} blocked")
    if strategy_id:
        try:
            with _mgr.get_db() as db:
                precheck_reason = _terminal_restart_block_reason(db, strategy_id, action, lock=False)
        except Exception as exc:
            raise RuntimeError(f"terminal state unavailable; {action} blocked") from exc
        if precheck_reason:
            raise RuntimeError(precheck_reason)
    expected_client_addr = _postgres_client_addr(inspected) if strategy_id else ""
    if strategy_id and not expected_client_addr:
        raise RuntimeError(f"exact PostgreSQL network address unavailable; {action} blocked")

    def _post() -> tuple[int, bytes]:
        suffix = f"/{action}" if action == "start" else f"/restart?t={timeout}"
        return _mgr._docker_request(
            "POST", _container_path(container_id, suffix), timeout=45,
        )

    event_id = ""
    baseline_state = ""
    docker_error = ""
    if strategy_id:
        event_id = _create_pending_restart_event(strategy_id, container_id, expected_client_addr)
        # Keep this transaction open through the POST. A concurrent terminal
        # kill writer locks the same strategies row before updating its latch.
        try:
            with _mgr.get_db() as db:
                blocked_reason = _terminal_restart_block_reason(db, strategy_id, action, lock=True)
                # Re-inspect the immutable target while the parent/latch lock is
                # held.  Both the strategy label and the exact PostgreSQL source
                # address must still match the durable event.
                if not blocked_reason:
                    current = inspect_container(container_id)
                    current_labels = (current.get("Config") or {}).get("Labels") or {}
                    if str(current.get("Id") or "").strip() != container_id:
                        blocked_reason = f"container mapping changed; {action} blocked"
                    elif str(current_labels.get("nautilus.strategy_id") or "").strip() != strategy_id:
                        blocked_reason = f"container strategy mapping changed; {action} blocked"
                    elif _postgres_client_addr(current) != expected_client_addr:
                        blocked_reason = f"container PostgreSQL network mapping changed; {action} blocked"
                if blocked_reason:
                    code, body = 0, b""
                    docker_error = blocked_reason
                else:
                    try:
                        code, body = _post()
                    except Exception as exc:
                        code, body = 0, b""
                        docker_error = str(exc)[:1000]
                if code in (204, 304):
                    updated = db.execute(
                        """
                        UPDATE strategy_restart_drawdown_events
                           SET state = 'ACTUATED',
                               restart_succeeded_at = statement_timestamp(),
                               failure_reason = NULL,
                               version = version + 1
                         WHERE id = ? AND state = 'PENDING'
                        RETURNING id
                        """,
                        (event_id,),
                    ).fetchone()
                    if updated is None:
                        raise RuntimeError("restart event transition to ACTUATED was refused")
                    baseline_state = "ACTUATED"
                else:
                    reason = docker_error or f"docker {action} failed HTTP {code}"
                    updated = db.execute(
                        """
                        UPDATE strategy_restart_drawdown_events
                           SET state = 'FAILED', failure_reason = ?, version = version + 1
                         WHERE id = ? AND state = 'PENDING'
                        RETURNING id
                        """,
                        (reason[:1000], event_id),
                    ).fetchone()
                    if updated is None:
                        raise RuntimeError("restart event transition to FAILED was refused")
                    baseline_state = "FAILED"
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"terminal state unavailable; {action} blocked") from exc
    else:
        # A container without the strategy label is infrastructure and has no
        # per-strategy latch. It remains operator-restartable by exact ID.
        code, body = _post()
    if code not in (204, 304):
        # Inspect after ambiguous errors so an operator does not retry blindly.
        state = {}
        try:
            state = inspect_container(name).get("State") or {}
        except Exception:
            pass
        detail = docker_error or f"docker {action} failed HTTP {code}"
        raise RuntimeError(f"{detail}; state={state.get('Status') or 'unknown'}")
    result = {"container": name, "http_status": code}
    if event_id:
        result.update({"restart_event_id": event_id, "baseline_state": baseline_state})
    return result


def restart_container_guarded(name: str, timeout: int = 30) -> dict[str, Any]:
    """Restart one exact container, blocking strategy latches fail-closed."""
    return _container_action_guarded(name, "restart", timeout)


def docker_restart(name: str) -> dict[str, Any]:
    """Backward-compatible name; all callers now receive guarded semantics."""
    return restart_container_guarded(name)


def docker_start(name: str) -> dict[str, Any]:
    """Backward-compatible exact, terminal-latch-guarded start."""
    return _container_action_guarded(name, "start")


def wait_container_healthy(name: str, timeout_s: int = 900) -> dict[str, Any]:
    deadline = time.time() + max(0, timeout_s)
    while True:
        state = (inspect_container(name).get("State") or {})
        if state.get("Running") is False:
            return {"container": name, "status": "exited"}
        health = state.get("Health")
        if not health:
            return {"container": name, "status": "missing_healthcheck"}
        status = str(health.get("Status") or "unknown")
        if status == "healthy":
            return {"container": name, "status": "healthy"}
        if status == "unhealthy":
            return {"container": name, "status": "unhealthy"}
        if time.time() >= deadline:
            if status == "starting":
                return {"container": name, "status": "starting_timeout"}
            return {"container": name, "status": status}
        time.sleep(5)


def pg_freshness() -> dict[str, Any]:
    from nui.manager import manager as _mgr

    pg = _mgr._pg_marketdata_conn or _mgr._pg_conn
    if pg is None:
        return {"configured": False, "checks": []}
    checks: list[dict[str, Any]] = []
    with pg.connection() as conn:
        with conn.cursor() as cur:
            candle_checks = [
                ("candles_5m", "5m", "SELECT COUNT(*), MAX(ts) FROM candles_5m WHERE venue=%s", ("BINANCE",)),
                ("candles", "1h", "SELECT COUNT(*), MAX(ts) FROM candles WHERE venue=%s AND timeframe=%s", ("BINANCE", "1h")),
                ("candles", "6h", "SELECT COUNT(*), MAX(ts) FROM candles WHERE venue=%s AND timeframe=%s", ("BINANCE", "6h")),
                ("candles", "1d", "SELECT COUNT(*), MAX(ts) FROM candles WHERE venue=%s AND timeframe=%s", ("BINANCE", "1d")),
            ]
            for table, timeframe, sql, params in candle_checks:
                try:
                    cur.execute(sql, params)
                    count, max_ts = cur.fetchone()
                    checks.append({"table": table, "timeframe": timeframe, "count": int(count or 0), "max_ts": str(max_ts) if max_ts else None})
                except Exception as exc:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    checks.append({"table": table, "timeframe": timeframe, "error": str(exc)[:200]})
            try:
                cur.execute("SELECT COUNT(*), MAX(ts) FROM funding_rates WHERE venue=%s", ("BINANCE",))
                count, max_ts = cur.fetchone()
                checks.append({"table": "funding_rates", "count": int(count or 0), "max_ts": str(max_ts) if max_ts else None})
            except Exception as exc:
                try:
                    conn.rollback()
                except Exception:
                    pass
                checks.append({"table": "funding_rates", "error": str(exc)[:200]})
    return {"configured": True, "checks": checks}


def _payload_container(payload: dict[str, Any] | None) -> str:
    payload = validate_payload(payload)
    container = payload.get("container")
    if not container:
        raise ValueError("container is required")
    return validate_strategy_container(container)


def validate_payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    unknown = set(payload) - {"container"}
    if unknown:
        raise ValueError("unknown recovery payload field")
    return dict(payload)


def run_strategy_clean_restart(name: str, log: Callable[[Any], None] | None = None) -> dict[str, Any]:
    log = log or (lambda _entry: None)
    name = validate_strategy_container(name)
    slot = clear_stale_startup_slot()
    log({"message": "startup slot checked", "deleted": slot.get("deleted"), "stale": slot.get("stale")})
    restart = docker_restart(name)
    log({"message": "container restart requested", "container": name, "http_status": restart.get("http_status")})
    health = wait_container_healthy(name)
    log({"message": "container health resolved", "container": name, "status": health.get("status")})
    return {"container": name, "slot": slot, "restart": restart, "health": health}


def run_strategy_direct_restart(name: str, log: Callable[[Any], None] | None = None) -> dict[str, Any]:
    log = log or (lambda _entry: None)
    name = validate_strategy_container(name)
    restart = docker_restart(name)
    log({"message": "container restart requested", "container": name, "http_status": restart.get("http_status")})
    health = wait_container_healthy(name)
    log({"message": "container health resolved", "container": name, "status": health.get("status")})
    return {"container": name, "restart": restart, "health": health}


def run_fleet_quiet_restart(reconcile: bool = False, log: Callable[[Any], None] | None = None) -> dict[str, Any]:
    log = log or (lambda _entry: None)
    targets = discover_strategy_containers()
    results = []
    failures = []
    for name in targets:
        try:
            results.append(run_strategy_clean_restart(name, log=log))
        except Exception as exc:
            failures.append({"container": name, "error": str(exc)[:300]})
            log({"message": "strategy restart failed", "container": name, "status": "failed"})
    reconcile_errors = []
    if reconcile:
        from nui.manager import manager as _mgr

        with _mgr.get_db() as db:
            rows = db.execute("SELECT id FROM strategies").fetchall()
        for row in rows:
            sid = row["id"]
            try:
                _mgr._queue_command(sid, "reconcile_now", {})
                log({"message": "reconcile queued", "strategy": sid})
            except Exception as exc:
                reconcile_errors.append({"strategy": sid, "error": str(exc)[:300]})
    status = "completed" if not failures and not reconcile_errors else "partial_failed"
    return {"status": status, "targets": targets, "results": results, "failures": failures, "reconcile_errors": reconcile_errors}


def restart_updater_startup_catchup(log: Callable[[Any], None] | None = None) -> dict[str, Any]:
    log = log or (lambda _entry: None)
    name = "nt-v3-binance-data-updater"
    restart = docker_restart(name)
    log({"message": "updater restart requested", "container": name, "http_status": restart.get("http_status")})
    health = wait_container_healthy(name, timeout_s=900)
    freshness = pg_freshness()
    return {"container": name, "restart": restart, "health": health, "pg_freshness": freshness}


def run_action(action_id: str, payload: dict[str, Any] | None, log: Callable[[Any], None]) -> dict[str, Any]:
    validate_payload(payload)
    if action_id == "pg_freshness":
        return pg_freshness()
    if action_id == "redis_startup_slot_status":
        return startup_slot_status()
    if action_id == "redis_startup_slot_clear":
        return clear_stale_startup_slot()
    if action_id == "data_updater_startup_catchup":
        return restart_updater_startup_catchup(log=log)
    if action_id == "strategy_clean_restart":
        return run_strategy_clean_restart(_payload_container(payload), log=log)
    if action_id == "strategy_direct_restart":
        return run_strategy_direct_restart(_payload_container(payload), log=log)
    if action_id == "fleet_quiet_restart":
        return run_fleet_quiet_restart(reconcile=False, log=log)
    if action_id == "fleet_restart_reconcile":
        return run_fleet_quiet_restart(reconcile=True, log=log)
    raise ValueError("unknown recovery action")


def start_operation(action_id: str, payload: dict[str, Any] | None, actor: str) -> dict[str, Any]:
    _cleanup_ops()
    action = ACTIONS.get(action_id)
    if action is None:
        raise ValueError("unknown recovery action")
    payload = validate_payload(payload)
    if action.requires_container:
        _payload_container(payload)
    op_id = str(uuid.uuid4())
    if action.mutates:
        acquire_mutating_lease(op_id)
    op = RecoveryOperation(op_id=op_id, action_id=action_id, actor=actor, mutates=action.mutates)
    with _ops_lock:
        _ops[op_id] = op

    def _worker() -> None:
        stop_renew = threading.Event()
        if action.mutates:
            def _renew_loop() -> None:
                while not stop_renew.wait(60):
                    try:
                        renew_mutating_lease(op_id)
                    except Exception as exc:
                        op.add_log({"message": "lease renewal failed", "status": "warn", "error": str(exc)[:200]})

            threading.Thread(target=_renew_loop, name=f"recovery-lease-{op_id[:8]}", daemon=True).start()
        op.status = "running"
        op.updated_ts = time.time()
        try:
            result = run_action(action_id, payload, op.add_log)
            op.result = result
            op.status = result.get("status") if result.get("status") == "partial_failed" else "completed"
        except Exception as exc:
            op.error = str(exc)
            op.status = "failed"
            op.add_log({"message": "operation failed", "status": "failed"})
        finally:
            op.finished_ts = time.time()
            op.updated_ts = op.finished_ts
            if action.mutates:
                stop_renew.set()
                release_mutating_lease(op_id)

    thread = threading.Thread(target=_worker, name=f"recovery-{action_id}", daemon=True)
    thread.start()
    return op.to_dict()


def get_operation(op_id: str) -> dict[str, Any]:
    _cleanup_ops()
    if not re.fullmatch(r"[a-f0-9-]{1,64}", op_id):
        raise KeyError("operation not found")
    with _ops_lock:
        op = _ops.get(op_id)
    if op is None:
        raise KeyError("operation not found")
    return op.to_dict()
