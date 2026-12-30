"""
NT-AUDIT-P2-002 extraction #4 — Command bus, reaper thread, and audit logging.

Extracted from manager.py to reduce monolith size. Contains:
  - Command enqueueing (_queue_command)
  - Audit log writing (_write_audit_log, _ensure_audit_table)
  - Command reaper background thread (_run_command_reaper)
  - Strategy capability gating (_strategy_capability_enabled)
  - Command status breakdown query (_query_command_status_breakdown)
  - Reaper metrics dict and lock
"""
# A3.T3: import-tolerance-allowlist:manager-sibling-fallbacks — db sibling import


import time
import json
import hashlib
import uuid
import threading
import logging
import re
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone, timedelta  # T-P2-05: timestamptz binds/age math

from fastapi import HTTPException

try:
    from .db import get_db  # type: ignore
except ImportError:
    from db import get_db  # type: ignore

log = logging.getLogger("nautilus_ui")

# NT-AUDIT-P2-001 — command reaper counters. Mutated only inside the reaper
# thread (single writer); readers take `_reaper_metrics_lock` for a snapshot.
_reaper_metrics_lock = threading.Lock()
_reaper_metrics = {
    "runs_total":     0,    # reaper sweeps completed (success or caught error)
    "runs_failed":    0,    # sweeps that raised
    "reset_total":    0,    # processing → pending rows updated cumulatively
    "failed_total":   0,    # processing → failed rows updated cumulatively
    "manual_action_total": 0,  # 3f: lease-free processing → manual_action_required (no_consumer)
    "no_consumer_sweep_failed": 0,  # F5: 3f sweep raised (e.g. init 49 not applied)
    "last_no_consumer_error": None, # F5: repr of last 3f sweep error
    "last_run_ts":    0.0,  # epoch seconds of last sweep start
    "last_error":     None, # repr of last sweep exception, if any
}


def _query_command_status_breakdown() -> dict:
    """
    Snapshot of the nui_commands table status distribution + age of the
    oldest still-actionable rows. Read-only, single query batch.
    DP-30: also returns stuck_commands (processing > 120s with retries remaining).
    """
    counts = {"pending": 0, "processing": 0, "done": 0, "failed": 0}
    oldest_pending_age_s    = None
    oldest_processing_age_s = None
    stuck_commands: list = []
    try:
        with get_db() as db:
            rows = db.execute(
                "SELECT status, COUNT(*) FROM nui_commands GROUP BY status"
            ).fetchall()
            for status, n in rows:
                counts[str(status)] = int(n)
            # T-P2-05: timestamptz — MIN(issued_at)/MIN(acked_at)/issued_at now return
            # datetime (psycopg2); use tz-aware now_dt for datetime age math + the
            # lease_expires_ts comparison bind. now_dt - <dt> yields a timedelta.
            now_dt = datetime.now(timezone.utc)
            row = db.execute(
                "SELECT MIN(issued_at) FROM nui_commands WHERE status='pending'"
            ).fetchone()
            if row and row[0] is not None:
                oldest_pending_age_s = max(0.0, (now_dt - row[0]).total_seconds())
            row = db.execute(
                "SELECT MIN(acked_at) FROM nui_commands WHERE status='processing'"
            ).fetchone()
            if row and row[0] is not None:
                oldest_processing_age_s = max(0.0, (now_dt - row[0]).total_seconds())
            # DP-30: commands stuck in PROCESSING > 120s with retries remaining
            stuck_rows = db.execute(
                """SELECT id, strategy_id, command, issued_at, retry_count
                   FROM nui_commands
                   WHERE status='processing'
                     AND lease_expires_ts < ?
                     AND retry_count < 3
                   ORDER BY issued_at ASC
                   LIMIT 20""",
                (now_dt,),  # T-P2-05: timestamptz (lease_expires_ts < now)
            ).fetchall()
            for r in stuck_rows:
                stuck_commands.append({
                    "id":          r[0],
                    "strategy_id": r[1],
                    "command":     r[2],
                    # T-P2-05: timestamptz — issued_at is datetime; timedelta age
                    "age_s":       round(max(0.0, (now_dt - (r[3] or now_dt)).total_seconds()), 1),
                    "retry_count": r[4],
                })
    except Exception as e:
        log.warning(f"[METRICS] command breakdown query failed: {e}")
    return {
        "counts": counts,
        "oldest_pending_age_s":    oldest_pending_age_s,
        "oldest_processing_age_s": oldest_processing_age_s,
        "stuck_commands":          stuck_commands,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Phase 15 M-CL1 — Universal command lifecycle: ONE canonical ingress.
#
# `enqueue_command` is the single producer entry point for ALL operator/system
# commands. It normalizes the verb (kills the FORCE_EXIT/force_exit/CLOSE_ALL,
# pause/PAUSE_ENTRIES case chaos), assigns correlation_id + idempotency_key
# (dedupes retries/double-clicks/reaper re-fires via the active-idempotency
# UNIQUE index from init 48), persists at lifecycle_state='queued' (status
# 'pending' kept as a back-compat mirror), audits, and NOTIFYs. The legacy
# `_queue_command` / `enqueue_durable_command` now delegate to it so every
# manager producer funnels through one code path.
# ─────────────────────────────────────────────────────────────────────────────

# alias (any case) → canonical lowercase verb
_CANONICAL_ALIASES = {
    "FORCE_EXIT": "force_exit", "CLOSE_ALL": "force_exit", "CLOSE_POSITION": "force_exit",
    "PAUSE_ENTRIES": "pause", "RESUME_ENTRIES": "resume",
    "RESET_CIRCUIT_BREAKER": "reset_halt", "SET_RISK_STATE": "set_risk_state",
    "RELOAD_CONFIG": "reload_config", "SET_PARAM": "set_param",
    "BLACKLIST": "blacklist", "BLACKLIST_DELETE": "blacklist_delete",
    "CANCEL_OPEN_ORDER": "cancel_order", "TRIGGER_CALIBRATION": "trigger_calibration",
}
CANONICAL_COMMANDS = frozenset({
    "force_exit", "reduce_position", "resubmit_order", "cancel_order", "modify_stop",
    "pause", "resume", "start", "stop", "reset_halt", "set_risk_state", "reload_config",
    "set_param", "blacklist", "blacklist_delete", "reload_trade", "reconcile_now",
    "recon_adopt", "recon_accept", "add_lock", "delete_lock", "trigger_calibration",
    # kill_switch is primarily a bridge PG-NOTIFY flatten signal, but include it in
    # the canonical vocabulary so a kill_switch row (if ever enqueued) normalizes
    # to the lowercase verb the bridge claim expects.
    "kill_switch",
})
# Commands that result in NT order submission (executed on the NT loop, tracked
# by the CommandProjectionActor via order events). Non-order commands complete
# on strategy ack.
ORDER_COMMANDS = frozenset({
    "force_exit", "reduce_position", "resubmit_order", "cancel_order", "modify_stop",
})
# The fine-grained lifecycle terminal set — used by the M-CL2 CommandProjectionActor
# (single definition of "terminal"). NOTE: the active-idempotency index +
# _lookup_active_command key off the `status` mirror ('done'/'failed'), NOT this
# set, because consumers advance `status` today while lifecycle_state is only
# advanced once projection lands (see init 48 comment).
TERMINAL_LIFECYCLE_STATES = frozenset({
    "completed", "failed", "cancelled", "rejected",
    "nt_denied", "exchange_rejected", "timed_out",
})


# ─────────────────────────────────────────────────────────────────────────────
# V4-PF3.2 — static/non-live lifecycle control contract.
#
# This model is deliberately pure.  The existing ``nui_commands`` schema does
# not yet admit the PF3.2 states ``dispatched``, ``uncertain`` and ``verified``;
# a future database task must add that vocabulary before any writer persists
# them.  Keeping the candidate state machine here makes the safety semantics
# executable without applying DDL, opening a database, or dispatching a venue
# command during this bounded phase.
# ─────────────────────────────────────────────────────────────────────────────

PF32_LIFECYCLE_STATES = (
    "queued",
    "claimed",
    "dispatched",
    "uncertain",
    "verified",
    "failed",
)
PF32_OBSERVED_STATES = frozenset(
    {"offline", "running", "paused", "stopped", "reducing", "killed"}
)
PF32_TERMINAL_LIFECYCLE_STATES = frozenset({"verified", "failed"})
PF32_ALLOWED_LIFECYCLE_TRANSITIONS = {
    "queued": {"claimed", "failed"},
    "claimed": {"dispatched", "failed"},
    "dispatched": {"uncertain", "verified", "failed"},
    "uncertain": {"verified", "failed"},
    "verified": set(),
    "failed": set(),
}

PF33_NATIVE_ORDER_PHASES = frozenset({
    "intent_recorded",
    "submitted",
    "acknowledged",
    "partially_filled",
    "filled",
    "cancel_pending",
    "cancelled",
    "protection_pending",
    "protected",
})
PF33_ACTIVE_PROTECTION_STATUSES = frozenset(
    {"ACTIVE", "ACCEPTED", "OPEN", "PROTECTED", "WORKING"}
)

# V4-PF4.2 — persistent stop/protection control is a pure evidence seam.
# The runtime terminal-latch table and native risk engine remain the future
# authorities; this vocabulary is deliberately not a persistence schema.
PF42_STOP_STATES = frozenset(
    {"ACTIVE", "PAUSED", "STOPPED", "REDUCING", "HALTED", "KILLED"}
)


class LifecycleCASConflict(RuntimeError):
    """The caller tried to update a lifecycle row from a stale version."""


class LifecycleClaimantConflict(PermissionError):
    """A lifecycle transition was attempted by a different claimant."""


class InvalidLifecycleTransition(ValueError):
    """The requested lifecycle transition is not permitted by PF3.2."""


def _lifecycle_id(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip() and value.isprintable()


def _lifecycle_generation(actual: object, expected: object) -> bool:
    return _lifecycle_id(actual) and _lifecycle_id(expected) and actual == expected


def transition_lifecycle(
    record: dict,
    target_state: str,
    *,
    expected_version: int,
    claimant: str | None = None,
    verification_evidence: dict | None = None,
    expected_generation: str | None = None,
) -> dict:
    """Return a CAS-advanced lifecycle record without mutating the input.

    This is the in-process contract used by PF3.2 tests and future persistence
    adapters.  The immutable input/output shape makes a stale claimant
    observable and prevents a terminal state from being replayed or silently
    downgraded.  It performs no database or venue I/O.
    """
    if type(record) is not dict:
        raise TypeError("lifecycle record must be a mapping")
    if not all(type(key) is str for key in record) or record.keys() - {
        "command_id", "lifecycle_state", "version", "claimant",
    }:
        raise ValueError("unexpected lifecycle record fields")
    if not _lifecycle_id(record.get("command_id")):
        raise ValueError("invalid lifecycle command identity")
    actual_version = record.get("version")
    if type(actual_version) is not int or actual_version < 0:
        raise ValueError("lifecycle record version must be an integer")
    if type(expected_version) is not int or expected_version < 0:
        raise ValueError("expected_version must be an integer")
    if actual_version != expected_version:
        raise LifecycleCASConflict(
            f"stale lifecycle version: expected {expected_version}, "
            f"actual {actual_version}"
        )

    current_state = record.get("lifecycle_state")
    target = target_state
    if not _lifecycle_id(current_state) or not _lifecycle_id(target):
        raise InvalidLifecycleTransition("invalid lifecycle state")
    if current_state not in PF32_ALLOWED_LIFECYCLE_TRANSITIONS:
        raise InvalidLifecycleTransition(f"unknown lifecycle state: {current_state!r}")
    if target not in PF32_LIFECYCLE_STATES:
        raise InvalidLifecycleTransition(f"unknown lifecycle target: {target!r}")
    if target not in PF32_ALLOWED_LIFECYCLE_TRANSITIONS[current_state]:
        raise InvalidLifecycleTransition(
            f"cannot transition lifecycle {current_state!r} -> {target!r}"
        )
    existing_claimant = record.get("claimant")
    requested_claimant = claimant
    for identity in (existing_claimant, requested_claimant):
        if identity is not None and not _lifecycle_id(identity):
            raise ValueError("invalid lifecycle claimant")
    if current_state == "queued" and existing_claimant is not None:
        raise ValueError("queued lifecycle record already carries a claimant")
    if target == "claimed":
        if not requested_claimant:
            raise ValueError("claimant is required when claiming a lifecycle record")
    elif current_state != "queued":
        if not existing_claimant:
            raise ValueError("claimed lifecycle record is missing its claimant")
        if requested_claimant != existing_claimant:
            raise LifecycleClaimantConflict(
                "lifecycle transition requires the current claimant"
            )

    if target == "verified":
        if type(verification_evidence) is not dict:
            raise ValueError("verification evidence is required for verified state")
        evidence = verification_evidence
        if (
            not all(type(key) is str for key in evidence)
            or set(evidence) != {
                "command_id", "evidence_type", "outcome", "complete", "uncertain_commands",
                "generation", "open_orders", "open_positions", "protection",
                "entry_ready", "venue_mutation",
            }
            or not _lifecycle_id(evidence["evidence_type"])
            or evidence["evidence_type"] != "reconciliation"
            or not _lifecycle_id(evidence["outcome"])
            or evidence["outcome"] != "verified"
            or evidence["complete"] is not True
            or evidence["entry_ready"] is not False
            or evidence["venue_mutation"] is not False
            or type(evidence["uncertain_commands"]) is not int
            or evidence["uncertain_commands"] != 0
            or not _lifecycle_id(evidence["command_id"])
            or evidence["command_id"] != record["command_id"]
            or not _lifecycle_generation(evidence["generation"], expected_generation)
            or any(_lifecycle_inventory(evidence[key]) is None
                   for key in ("open_orders", "open_positions", "protection"))
        ):
            raise ValueError("verification evidence is incomplete")

    next_record = dict(record)
    next_record["lifecycle_state"] = target
    next_record["version"] = actual_version + 1
    if target == "claimed":
        next_record["claimant"] = requested_claimant
    return next_record


def _lifecycle_inventory(values: object) -> list[str] | None:
    if type(values) not in (tuple, list) or not all(map(_lifecycle_id, values)):
        return None
    return list(values) if len(set(values)) == len(values) else None


def evaluate_lifecycle_control(
    action: str,
    *,
    observed_state: str,
    persistence_succeeded: bool = False,
    gates_current: bool = False,
    reconciliation_complete: bool = False,
    uncertain_commands: int | None = None,
    generation: str | None = None,
    expected_generation: str | None = None,
    open_orders: tuple[str, ...] | list[str] | None = None,
    open_positions: tuple[str, ...] | list[str] | None = None,
    protection: tuple[str, ...] | list[str] | None = None,
    restart_policy: str | None = None,
    restart_fenced: bool = False,
    supervisor_owned: bool = False,
) -> dict:
    """Evaluate supplied evidence only. An intent never grants entry authority."""
    def failed(reason: str) -> dict:
        return {"outcome": "failed", "reason": reason, "entry_ready": False}

    if not _lifecycle_id(action):
        return failed("unsupported_lifecycle_action")
    if not _lifecycle_id(observed_state) or observed_state not in PF32_OBSERVED_STATES:
        return failed("invalid_observed_state")

    clear = type(uncertain_commands) is int and uncertain_commands == 0
    current = _lifecycle_generation(generation, expected_generation)
    if action == "reconcile":
        orders = _lifecycle_inventory(open_orders)
        positions = _lifecycle_inventory(open_positions)
        stops = _lifecycle_inventory(protection)
        complete = (
            reconciliation_complete is True and clear and current
            and orders is not None and positions is not None and stops is not None
        )
        return {
            "outcome": "verified" if complete else "uncertain",
            "evidence_type": "reconciliation",
            "complete": complete,
            "uncertain_commands": uncertain_commands if type(uncertain_commands) is int
            and uncertain_commands >= 0 else None,
            "generation": generation if current else None,
            "open_orders": orders,
            "open_positions": positions,
            "protection": stops,
            "entry_ready": False,
            "venue_mutation": False,
        }

    if observed_state in {"killed", "reducing"}:
        return failed("safety_stop_active")
    if action == "pause":
        if observed_state not in {"running", "paused"}:
            return failed("invalid_pause_state")
        intent = {"desired_state": "PAUSED", "acknowledged": False, "entry_admission": "blocked"}
        if persistence_succeeded is not True:
            return {**intent, **failed("desired_state_persistence_failed")}
        return {
            **intent, "outcome": "queued", "flatten": False,
            "protection": "managed_until_flat_or_replaced",
        }

    if action == "stop":
        if persistence_succeeded is not True:
            return {**failed("desired_state_persistence_failed"), "desired_state": "STOPPED"}
        # The configured restart policy is not proof that it was fenced.
        if restart_fenced is not True:
            return failed("restart_fence_unproven")
        return {
            "outcome": "queued",
            "desired_state": "STOPPED",
            "restart_fenced": True,
            "auto_restart_allowed": False,
            "flatten": False,
            "history_deleted": False,
        }

    allowed = {
        "start": {"offline", "stopped"},
        "resume": {"paused"},
        "restart": {"running", "stopped"},
    }
    if action not in allowed:
        return failed("unsupported_lifecycle_action")
    if observed_state not in allowed[action]:
        return failed("invalid_transition")
    if action in {"resume", "restart"}:
        if gates_current is not True:
            return failed("fresh_gates_required")
        if reconciliation_complete is not True:
            return failed("reconciliation_incomplete")
        if not clear:
            return failed("uncertain_commands_unresolved")
        if not current:
            return failed("generation_unproven")
    if action in {"start", "restart"} and supervisor_owned is not True:
        return failed("supervisor_required")
    if persistence_succeeded is not True:
        return failed("desired_state_persistence_failed")
    # Keep existing Resume failures first. Ownership permits queuing
    # the intent, never dispatching a process restart.
    if action == "resume" and supervisor_owned is not True:
        return failed("supervisor_required")

    result = {"outcome": "queued", "desired_state": "RUNNING", "entry_ready": False}
    if action == "start":
        result["dispatch_owner"] = "supervisor"
        result["dispatch"] = f"start_{observed_state}_runner"
    else:
        result["reconcile_before_entries"] = True
        if action == "restart":
            result["dispatch"] = "restart_after_reconciliation"
    return result


def evaluate_native_restart_control(
    action: str,
    *,
    observed_state: str,
    desired_state: str,
    native_state: dict,
    operator_stop: bool | None = None,
    risk_stop: bool | None = None,
    supervisor_owned: bool | None = None,
) -> dict:
    """Evaluate restart/resume against native state evidence only.

    This is a PF3.3 static seam.  It returns a fail-closed decision and never
    persists state, starts a process, reconciles a venue or mutates an order.
    """
    def _ascii_token(value: object) -> bool:
        return type(value) is str and value.isascii() and value.isidentifier()

    if not _ascii_token(action) or normalize_command(action) not in {"restart", "resume"}:
        return {"outcome": "failed", "reason": "unsupported_restart_action", "entry_ready": False}

    # Neither a stale RUNNING request nor contradictory flags release a latch.
    if _ascii_token(observed_state) and observed_state.lower() in {"killed", "reducing"}:
        blocked = {
            "outcome": "blocked",
            "reason": "safety_stop_active",
            "desired_state": observed_state.upper(),
            "protection": "managed_until_flat_or_replaced",
            "entry_ready": False,
            "venue_mutation": False,
        }
        if operator_stop is True:
            blocked["restart_fenced"] = True
        return blocked

    # Persisted stops remain binding even when restart evidence is unavailable.
    if operator_stop is True or risk_stop is True:
        blocked = {
            "outcome": "blocked",
            "reason": "operator_stop_persisted" if operator_stop is True else "risk_stop_persisted",
            "desired_state": "STOPPED" if operator_stop is True else "REDUCING",
            "entry_ready": False,
            "venue_mutation": False,
        }
        if operator_stop is True:
            blocked["restart_fenced"] = True
        if risk_stop is True:
            blocked["protection"] = "managed_until_flat_or_replaced"
        return blocked

    if not _ascii_token(observed_state) or observed_state.lower() not in PF32_OBSERVED_STATES:
        return {
            "outcome": "failed",
            "reason": "invalid_observed_state",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }
    restarting = normalize_command(action) == "restart"
    if observed_state.lower() not in ({"running", "stopped"} if restarting else {"paused"}):
        return {
            "outcome": "failed",
            "reason": "invalid_transition",
            "entry_ready": False,
            "venue_mutation": False,
        }
    if not _ascii_token(desired_state) or desired_state.upper() != "RUNNING":
        return {
            "outcome": "failed",
            "reason": "running_desired_state_required",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }
    if supervisor_owned is not True:
        return {
            "outcome": "failed",
            "reason": "supervisor_required",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }
    if type(native_state) is not dict:
        return {
            "outcome": "failed",
            "reason": "native_state_evidence_required",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }

    if operator_stop is not False or risk_stop is not False:
        return {
            "outcome": "failed",
            "reason": "invalid_stop_evidence",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }
    if (
        native_state.get("authority") != "nautilus_trader"
        or native_state.get("position_authority") != "nautilus_trader"
        or native_state.get("protection_authority") != "nautilus_trader"
    ):
        return {
            "outcome": "failed",
            "reason": "native_authority_required",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }
    phase = native_state.get("order_phase")
    if not _ascii_token(phase) or phase.lower() not in PF33_NATIVE_ORDER_PHASES:
        return {
            "outcome": "failed",
            "reason": "unknown_native_order_phase",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }
    from .order_reconciler import _restart_rows, _valid_restart_id

    if not _valid_restart_id(native_state.get("generation")):
        return {
            "outcome": "failed",
            "reason": "fresh_reconciliation_generation_required",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }
    if native_state.get("reconciliation_complete") is not True or native_state.get("complete") is not True:
        return {
            "outcome": "failed",
            "reason": "reconciliation_incomplete",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }
    try:
        orders = _restart_rows("orders", native_state.get("orders"))
        positions = _restart_rows("positions", native_state.get("positions"))
        pending = _restart_rows("pending_commands", native_state.get("pending_commands"))
    except ValueError:
        return {
            "outcome": "failed",
            "reason": "invalid_native_state_evidence",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }

    uncertain_commands = native_state.get("uncertain_commands")
    if type(uncertain_commands) is not int or uncertain_commands != len(pending):
        return {
            "outcome": "failed",
            "reason": "invalid_uncertain_command_evidence",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }
    if pending:
        return {
            "outcome": "failed",
            "reason": "uncertain_native_command",
            "desired_state": "STOPPED_OR_REDUCING",
            "entry_ready": False,
        }

    try:
        protection = _restart_rows("protection", native_state.get("protection"))
    except ValueError:
        protection = None
    position_ids = [row["native_id"] for row in positions]
    protected_position_ids = {
        row["position_native_id"]
        for row in protection or ()
        if row["status"] in PF33_ACTIVE_PROTECTION_STATUSES
    }
    # A pending stop can still become active, even after the leg goes flat
    # or a replacement covers it. Reconcile its outcome before queuing.
    if (
        protection is None
        or any(row["status"] == "PENDING" for row in protection)
        or set(position_ids) != protected_position_ids
    ):
        return {
            "outcome": "blocked",
            "reason": "protection_not_attested",
            "desired_state": "REDUCING",
            "entry_ready": False,
            "venue_mutation": False,
        }

    return {
        "outcome": "queued",
        "desired_state": "RUNNING",
        **({"dispatch": "restart_after_native_state_reconciliation"} if restarting else {}),
        "entry_ready": False,
        "reconcile_before_entries": True,
        "native_state_preserved": True,
        "preserved_native_ids": {
            "orders": [row["native_id"] for row in orders],
            "positions": position_ids,
            "protection": [row["native_id"] for row in protection],
        },
        "venue_mutation": False,
    }


def evaluate_risk_stop_control(
    action: str,
    *,
    observed_state: str,
    desired_state: str,
    stop_snapshot: dict | None,
    requested_quantity: str | None = None,
    maximum_quantity: str | None = None,
    native_risk_ready: bool = False,
    native_authority: str = "",
    protection_evidence: dict | None = None,
    reset_authorized: bool = False,
    supervisor_owned: bool = False,
) -> dict:
    """Evaluate PF4.2 stop and protection intent without runtime effects.

    ``stop_snapshot`` is the immutable evidence a future authority store will
    persist.  This helper only validates that evidence and returns a typed
    decision: it never writes the latch, changes a restart policy, submits a
    reduce-only order, or dispatches to a venue.  Entry admission is bounded
    by an exact-Decimal quantity comparison; exit and protection intent remain
    available under a persisted entry stop when native evidence qualifies.
    """

    def _blocked(reason: str, target: str = "STOPPED_OR_REDUCING", **extra: object) -> dict:
        if target not in PF42_STOP_STATES or target == "ACTIVE":
            target = "STOPPED_OR_REDUCING"
        result = {
            "outcome": "blocked",
            "reason": reason,
            "desired_state": target,
            "entry_admitted": False,
            "reduce_only_admitted": False,
            "protection_admitted": False,
            "native_dispatch": False,
            "venue_mutation": False,
        }
        result.update(extra)
        return result

    def exact_text(value: object) -> bool:
        return type(value) is str and bool(value) and value.isprintable() and value == value.strip()

    if type(stop_snapshot) is not dict:
        return _blocked("stop_state_unavailable")
    state = stop_snapshot.get("state")
    version = stop_snapshot.get("version")
    generation = stop_snapshot.get("generation")
    evidence_id = stop_snapshot.get("evidence_id")
    bool_fields = ("operator_stop", "risk_stop", "terminal_latch", "persistent")
    if (
        not exact_text(state)
        or state not in PF42_STOP_STATES
        or stop_snapshot.get("persistent") is not True
        or isinstance(version, bool)
        or not isinstance(version, int)
        or version <= 0
        or isinstance(generation, bool)
        or not isinstance(generation, int)
        or generation <= 0
        or not exact_text(evidence_id)
        or any(not isinstance(stop_snapshot.get(key), bool) for key in bool_fields)
        or stop_snapshot.get("terminal_latch") is not (state == "KILLED")
        or (
            state == "ACTIVE"
            and (stop_snapshot.get("operator_stop") or stop_snapshot.get("risk_stop"))
        )
    ):
        return _blocked("invalid_persisted_stop_state")

    if not exact_text(action) or not action.isascii():
        return _blocked("invalid_control_input", state)
    normalized_action = action.lower()
    if normalized_action == "reduce_only":
        normalized_action = "exit"
    if normalized_action == "restart" and state == "KILLED":
        return _blocked("terminal_killed_latch_persisted", "KILLED", restart_fenced=True)
    if not exact_text(observed_state) or not observed_state.isascii():
        return _blocked("invalid_observed_state", state)
    normalized_observed = observed_state.lower()
    if normalized_observed not in PF32_OBSERVED_STATES:
        return _blocked("invalid_observed_state", state)
    if not exact_text(desired_state) or not desired_state.isascii():
        return _blocked("invalid_control_input", state)
    requested_target_state = desired_state.upper()
    if requested_target_state not in PF42_STOP_STATES | {"RUNNING"}:
        return _blocked("invalid_control_input", state)
    target_state = state if state != "ACTIVE" else requested_target_state
    if normalized_action in {"exit", "protection"}:
        if "KILLED" in (state, requested_target_state, normalized_observed.upper()):
            target_state = "KILLED"
        elif state == "ACTIVE" and normalized_observed != "running":
            target_state = "REDUCING"
    if normalized_action == "reset":
        if state != "KILLED":
            return _blocked("terminal_kill_latch_required", state)
        if supervisor_owned is not True:
            return _blocked("supervisor_required", "KILLED")
        if normalized_observed != "killed" or requested_target_state != "KILLED":
            return _blocked("inconsistent_reset_state", "KILLED")
        if reset_authorized is not True:
            return _blocked("authorized_reset_required", "KILLED")
        return {
            "outcome": "reset_authorized",
            "reason": "explicit_reset_authorized",
            "desired_state": "ACTIVE",
            "entry_admitted": False,
            "reduce_only_admitted": False,
            "protection_admitted": False,
            "latch_cleared": False,
            "reset_requires_persistence": True,
            "native_dispatch": False,
            "venue_mutation": False,
        }

    if normalized_action == "restart":
        if supervisor_owned is not True:
            return _blocked("supervisor_required", "STOPPED_OR_REDUCING")
        if state != "ACTIVE":
            return _blocked("persistent_stop_requires_explicit_resolution", state)
        if normalized_observed not in {"offline", "stopped"} or target_state != "RUNNING":
            return _blocked("inconsistent_restart_state")
        return {
            "outcome": "allowed",
            "reason": "restart_deferred_to_native_reconciliation",
            "desired_state": target_state,
            "entry_admitted": False,
            "reduce_only_admitted": False,
            "protection_admitted": False,
            "native_dispatch": False,
            "venue_mutation": False,
        }

    if normalized_action == "entry":
        if state != "ACTIVE":
            reason = (
                "terminal_killed_latch_persisted"
                if state == "KILLED"
                else "entry_blocked_by_persisted_stop"
            )
            return _blocked(reason, state)
        if normalized_observed != "running" or target_state != "RUNNING":
            return _blocked("inconsistent_entry_state")
        if native_authority != "nautilus_trader":
            return _blocked("native_authority_required", "STOPPED_OR_REDUCING")
        if native_risk_ready is not True:
            return _blocked("native_risk_not_ready", "STOPPED_OR_REDUCING")
        if any(
            type(value) is not str or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value)
            for value in (requested_quantity, maximum_quantity)
        ):
            return _blocked("invalid_order_size")
        try:
            requested = Decimal(requested_quantity)
            maximum = Decimal(maximum_quantity)
        except (InvalidOperation, TypeError, ValueError):
            return _blocked("invalid_order_size")
        if (
            not requested.is_finite()
            or not maximum.is_finite()
            or requested <= 0
            or maximum <= 0
        ):
            return _blocked("invalid_order_size")
        if requested > maximum:
            return _blocked("order_size_exceeds_limit")
        return {
            "outcome": "admitted_to_native_risk",
            "reason": "entry_admitted",
            "desired_state": "ACTIVE",
            "entry_admitted": True,
            "reduce_only_admitted": False,
            "protection_admitted": False,
            "native_authority": "nautilus_trader",
            "native_dispatch": False,
            "venue_mutation": False,
        }

    if normalized_action == "exit":
        if native_authority != "nautilus_trader":
            return _blocked("native_authority_required", target_state)
        return {
            "outcome": "allowed",
            "reason": "reduce_only_allowed_under_persisted_stop",
            "desired_state": target_state,
            "entry_admitted": False,
            "reduce_only_admitted": True,
            "protection_admitted": False,
            "native_authority": "nautilus_trader",
            "native_dispatch": False,
            "venue_mutation": False,
        }

    if normalized_action == "protection":
        if not isinstance(protection_evidence, dict):
            return _blocked("protection_not_attested", target_state)
        try:
            expected_generation = str(generation)
        except ValueError:
            return _blocked("protection_not_attested", target_state)
        required_ids = protection_evidence.get("required_position_ids")
        qualified_ids = protection_evidence.get("qualified_position_ids")
        missing_ids = protection_evidence.get("missing_position_ids")
        if (
            native_authority not in ("", "nautilus_trader")
            or protection_evidence.get("outcome") != "attested"
            or protection_evidence.get("reason") != "every_native_leg_protected"
            or protection_evidence.get("authority") != "nautilus_trader"
            or protection_evidence.get("protection_authority") != "nautilus_trader"
            or protection_evidence.get("complete") is not True
            or protection_evidence.get("all_legs_qualified") is not True
            or protection_evidence.get("generation") != expected_generation
            or protection_evidence.get("venue_mutation") is not False
            or not isinstance(required_ids, list)
            or not isinstance(qualified_ids, list)
            or not isinstance(missing_ids, list)
            or not required_ids
            or any(not exact_text(item) for item in required_ids)
            or any(not exact_text(item) for item in qualified_ids)
            or len(qualified_ids) != len(required_ids)
            or len(set(required_ids)) != len(required_ids)
            or set(qualified_ids) != set(required_ids)
            or missing_ids != []
        ):
            return _blocked("protection_not_attested", target_state)
        return {
            "outcome": "allowed",
            "reason": "protection_allowed_under_persisted_stop",
            "desired_state": target_state,
            "entry_admitted": False,
            "reduce_only_admitted": True,
            "protection_admitted": True,
            "native_authority": "nautilus_trader",
            "native_dispatch": False,
            "venue_mutation": False,
        }

    return _blocked("unsupported_risk_stop_action", target_state)


def normalize_command(command: str) -> str:
    """Map any producer's verb (any case / alias) to the canonical lowercase verb."""
    raw = str(command or "").strip()
    return _CANONICAL_ALIASES.get(raw.upper(), raw.lower())


def compute_idempotency_key(sid: str, canonical: str, payload: dict, ts: float, window_s: int = 5) -> str:
    """Stable dedupe key: same strategy+canonical-command+payload within a 5s window."""
    blob = json.dumps(payload or {}, sort_keys=True, separators=(",", ":"))
    bucket = int(ts // window_s)
    return hashlib.sha256(f"{sid}|{canonical}|{blob}|{bucket}".encode()).hexdigest()


def _extract_targets(payload: dict) -> tuple:
    """Best-effort (symbol, order_id, position_id) from a command payload for UI/recon."""
    p = payload or {}

    def _s(v):
        return str(v) if v is not None else None
    sym = p.get("symbol") or p.get("target_symbol")
    oid = p.get("order_id") or p.get("order_event_id") or p.get("target_order_id")
    pid = (p.get("position_id") or p.get("nt_position_id") or p.get("target_position_id")
           or p.get("trade_row_id") or p.get("tradeid") or p.get("trade_id"))
    return _s(sym), _s(oid), _s(pid)


def _lookup_active_command(db, idempotency_key: str):
    """Return (id, correlation_id, lifecycle_state) of an ACTIVE command with this
    idempotency key, or None. "Active" is keyed off the `status` mirror
    ('done'/'failed' = terminal) — see init 48 + the active-idempotency UNIQUE
    index — because consumers advance `status` today; lifecycle_state release
    lands with the M-CL2 projection."""
    return db.execute(
        "SELECT id, correlation_id, lifecycle_state FROM nui_commands "
        "WHERE idempotency_key=? AND status NOT IN ('done', 'failed') "
        "ORDER BY id DESC LIMIT 1",
        (idempotency_key,),
    ).fetchone()


def enqueue_command(
    sid: str,
    command: str,
    payload: dict | None = None,
    *,
    source: str = "web_ui",
    actor: str = "",
    validate_strategy: bool = True,
    require_terminal_latch_reset: bool = False,
) -> dict:
    """Canonical single ingress for ALL commands (Phase 15 M-CL1).

    Returns ``{command_id, correlation_id, command, lifecycle_state, deduped}``.
    Idempotent within a 5s window: an identical active command returns the
    existing row (``deduped=True``) instead of creating a duplicate.
    """
    canonical = normalize_command(command)
    payload = dict(payload or {})
    now = time.time()
    # T-P2-05: separate tz-dt for the issued_at timestamptz bind ONLY; float `now`
    # is still used for the idempotency-key window bucket + nui_audit_log.ts write.
    now_dt = datetime.now(timezone.utc)
    idem = compute_idempotency_key(sid, canonical, payload, now)
    corr = uuid.uuid4().hex
    tgt_symbol, tgt_order, tgt_pos = _extract_targets(payload)
    payload_json = json.dumps(payload)

    with get_db() as db:
        if validate_strategy:
            strategy_query = (
                "SELECT id FROM strategies WHERE id=? FOR UPDATE"
                if require_terminal_latch_reset
                else "SELECT id FROM strategies WHERE id=?"
            )
            if not db.execute(strategy_query, (sid,)).fetchone():
                raise HTTPException(404, f"Strategy {sid} not found")
        if require_terminal_latch_reset:
            latch = db.execute(
                "SELECT state, version FROM strategy_terminal_kill_latch WHERE strategy_id=? FOR UPDATE",
                (sid,),
            ).fetchone()
            if latch is None:
                db.execute(
                    "INSERT INTO strategy_terminal_kill_latch "
                    "(strategy_id,state,reason,source,latched_at,version) "
                    "VALUES (?,'NOT_KILLED',?,'reactivation_baseline',?,1)",
                    (
                        sid,
                        "initial trusted reactivation baseline",
                        now_dt,
                    ),
                )
                latch = ("NOT_KILLED", 1)
            if latch is not None:
                state = str(latch["state"] if hasattr(latch, "keys") else latch[0]).strip()
                version = latch["version"] if hasattr(latch, "keys") else latch[1]
                if state != "NOT_KILLED" or not isinstance(version, int) or isinstance(version, bool) or version <= 0:
                    raise HTTPException(409, "terminal KILLED/UNKNOWN state; reactivation blocked")
        # Fast-path dedupe (pre-check); the UNIQUE active-idempotency index is the
        # race backstop below.
        existing = _lookup_active_command(db, idem)
        if existing:
            return {"command_id": int(existing[0]), "correlation_id": existing[1],
                    "command": canonical, "lifecycle_state": existing[2], "deduped": True}
        try:
            cursor = db.execute(
                "INSERT INTO nui_commands "
                "(strategy_id, command, payload, issued_at, status, lifecycle_state, "
                " correlation_id, idempotency_key, target_symbol, target_order_id, target_position_id) "
                "VALUES (?,?,?,?,'pending','queued',?,?,?,?,?)",
                # T-P2-05: timestamptz (issued_at) — now_dt bind; float now stays for idem/audit
                (sid, canonical, payload_json, now_dt, corr, idem, tgt_symbol, tgt_order, tgt_pos),
            )
            cmd_id = int(cursor.lastrowid)
        except Exception as exc:
            # Only a unique-violation on the active-idempotency index means we lost
            # the dedupe race → return the winner. ANY other error (e.g. a missing
            # column on a not-yet-migrated DB, a CHECK violation) must propagate so
            # it surfaces loudly rather than being masked as a benign dedupe.
            is_idem_race = (
                "uq_nui_commands_idempotency" in str(exc)
                or exc.__class__.__name__ == "UniqueViolation"
            )
            try:
                db.rollback()
            except Exception:
                pass
            if is_idem_race:
                existing = _lookup_active_command(db, idem)
                if existing:
                    return {"command_id": int(existing[0]), "correlation_id": existing[1],
                            "command": canonical, "lifecycle_state": existing[2], "deduped": True}
            raise
        _write_audit_log(db, now, source, actor, sid, canonical, payload_json, "queued", command_id=cmd_id)
        # A3.T5-γ: push delivery — consumers LISTEN on 'nui_cmd_pending' and
        # drain matching rows on receipt; safety polls remain as backup.
        db.execute("SELECT pg_notify('nui_cmd_pending', ?)", (sid,))
        db.commit()
    return {"command_id": cmd_id, "correlation_id": corr, "command": canonical,
            "lifecycle_state": "queued", "deduped": False}


def _queue_command(
    sid: str,
    command: str,
    payload: dict,
    source: str = "web_ui",
    actor: str = "",
    *,
    require_terminal_latch_reset: bool = False,
) -> dict:
    """Legacy shim — delegates to the canonical enqueue_command (Phase 15 M-CL1).
    Preserved return shape so existing router call sites keep working."""
    r = enqueue_command(
        sid, command, payload, source=source, actor=actor,
        require_terminal_latch_reset=require_terminal_latch_reset,
    )
    return {"status": "pending", "command": r["command"], "strategy": sid,
            "command_id": r["command_id"], "correlation_id": r["correlation_id"],
            "deduped": r["deduped"]}


# ─────────────────────────────────────────────────────────────────────────────
# A3.T2.0b — Shared durable command-bus helper (extracted from
# routers/strategies_2.py::submit_command so both routers/strategies_2.py
# and routers/trades.py can call it without an inter-router import).
# ─────────────────────────────────────────────────────────────────────────────
#
# Background: PR #12 (A3.T1.5b) carved submit_command from manager.py into
# routers/strategies_2.py.  PR #13 (A3.T1.6) then needed it for
# force_exit's CLOSE_ALL/CLOSE_POSITION dispatch and used an inter-router
# import as a transient fix.  This extraction removes that coupling:
# both routers now import enqueue_durable_command from commands.py and
# the routers themselves stop depending on each other.
#
# Sprint-6 durable bus: writes go to PostgreSQL `commands` table (state
# PENDING) and are mirrored to the SQLite `nui_commands` table for the
# legacy runtime poller to pick up.  On PG failure the SQLite mirror
# alone is used (non-durable across PG outages, but the strategy still
# sees the command).  On mirror failure, the PG row is marked FAILED
# (best-effort) and HTTPException 500 is raised so the caller knows.

_VALID_DURABLE_ACTIONS = frozenset({
    "PAUSE_ENTRIES",
    "RESUME_ENTRIES",
    "CLOSE_ALL",
    "CLOSE_POSITION",
    "TRIGGER_CALIBRATION",
    "RESET_CIRCUIT_BREAKER",
})
def enqueue_durable_command(
    sid: str,
    action: str,
    payload: dict,
    actor_sub: str = "web_ui",
    *,
    pg_conn=None,
    ensure_reducible: bool = False,
    require_terminal_latch_reset: bool = False,
) -> dict:
    """Durable command-bus producer — Phase 15 M-CL1 delegates to enqueue_command.

    Validates ``action`` against ``_VALID_DURABLE_ACTIONS`` (preserved 400), then
    funnels through the single canonical ingress (normalize verb + correlation_id
    + idempotency_key + lifecycle_state='queued' + audit + NOTIFY). The CLOSE_ALL /
    CLOSE_POSITION ``tradeid`` defaulting is preserved here so the runtime payload
    is unchanged. ``pg_conn`` is accepted for signature back-compat and ignored
    (get_db() is the PG connection post-cutover). Return shape preserved.
    """
    if action not in _VALID_DURABLE_ACTIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid action '{action}'. Valid: {sorted(_VALID_DURABLE_ACTIONS)}",
        )
    payload = dict(payload or {})
    # `ensure_reducible` is an INTERNAL kill-switch contract (it lets a force_exit
    # un-HALT the strategy before its close). It MUST be set only via this kwarg —
    # never accepted from a caller-supplied payload — so a generic command ingress
    # (e.g. POST /strategies/{sid}/commands, which forwards raw payload) cannot use it
    # to un-HALT a strategy halted by the autonomous breaker (R3-F1). Strip any
    # externally-provided value, then set it iff the trusted kwarg asked for it.
    payload.pop("ensure_reducible", None)
    if ensure_reducible:
        payload["ensure_reducible"] = True
    if action == "CLOSE_ALL":
        payload.setdefault("tradeid", "all")
    elif action == "CLOSE_POSITION":
        payload.setdefault(
            "tradeid",
            payload.get("trade_row_id") or payload.get("tradeid") or "all",
        )
    r = enqueue_command(
        sid, action, payload, source="web_ui", actor=actor_sub,
        require_terminal_latch_reset=require_terminal_latch_reset,
    )
    return {
        "command_id": r["command_id"],
        "state": "PENDING",
        "durable": True,
        "correlation_id": r["correlation_id"],
        "deduped": r["deduped"],
        "runtime_mirror": {"local_command_id": r["command_id"], "command": r["command"]},
    }


def _write_audit_log(
    db, ts: float, source: str, actor: str, strategy_id: str,
    action: str, payload_json: str = None, result: str = "success",
    detail: str = "", command_id: int = None,
) -> None:
    """Write one nui_audit_log row. Fire-and-forget within an existing connection."""
    try:
        db.execute(
            "INSERT INTO nui_audit_log (ts, source, actor, strategy_id, action, payload, result, detail, command_id) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (ts, source, actor or "web_ui", strategy_id, action, payload_json, result, detail or None, command_id),
        )
    except Exception as exc:
        log.debug(f"[manager] nui_audit_log write failed: {exc}")


# 3f backstop (M-CL3): a force_exit the bridge claimed LEASE-FREE (publishes
# commands.exec.{sid}, lease_expires_ts NULL) but the projection never completed
# → manual_action_required after this age. Must exceed a legit in-flight
# close→fill→PositionClosed→projection cycle so a normal force_exit is never
# false-flagged (a market force-close that hasn't flattened in 5 min is genuinely
# stuck — no consumer, strategy down, or fills never arrived).
PROCESSING_NO_CONSUMER_SECS = 300


def _sweep_no_consumer(db, now: float) -> int:
    """3f backstop sweep (extracted for behavioral testing).

    force_exit is claimed LEASE-FREE by the bridge (it publishes
    commands.exec.{sid} and leaves lease_expires_ts NULL), so the lease-based
    reaper sweeps never touch it (a NULL lease is not ``< now``). When the
    CommandProjection never completes such a row (no strategy subscriber /
    strategy down / fills never arrived) it would rot ``processing`` forever and
    the operator would see neither success nor failure. This moves every
    lease-free ``processing`` row aged past ``PROCESSING_NO_CONSUMER_SECS`` to
    ``manual_action_required`` (status mirror ``failed``) with
    ``failure_stage='no_consumer'`` + still-open target evidence.

    Still-open targets use the SAME proof-of-flat polarity as the projection: a
    target is reported still-open unless live_trades confirms it
    ``closed``/``reconciled_closed`` (so a ``closed_orphan`` / missing-row target
    — possibly still live on the venue — is surfaced, never hidden).

    ``db`` is a manager ``PGConnection`` (``?`` placeholders). Caller owns the
    transaction (commit/rollback). Returns the number of rows transitioned.
    """
    # T-P2-05: timestamptz — acked_at/completed_at are now datetime; derive a
    # tz-aware now_dt from the float `now` param for the comparison bind + age math.
    now_dt = datetime.fromtimestamp(now, tz=timezone.utc)
    stuck_rows = db.execute(
        """SELECT id, strategy_id, target_position_ids, acked_at
           FROM nui_commands
           WHERE status='processing'
             AND lower(command) <> 'rebind_position_identity'
             AND lease_expires_ts IS NULL
             AND acked_at IS NOT NULL
             AND acked_at < ?""",
        (now_dt - timedelta(seconds=PROCESSING_NO_CONSUMER_SECS),),  # T-P2-05: timestamptz (acked_at <)
    ).fetchall()
    manual_n = 0
    for srow in stuck_rows:
        cmd_id = int(srow[0])
        s_sid = str(srow[1])
        targets = list(srow[2]) if srow[2] else []
        # T-P2-05: acked_at is datetime (psycopg2), not float
        acked = srow[3] if srow[3] is not None else now_dt
        still_open = targets
        if targets:
            proven = {
                pr[0] for pr in db.execute(
                    "SELECT nt_position_id FROM live_trades "
                    "WHERE nt_position_id = ANY(?) "
                    "AND status IN ('closed','reconciled_closed')",
                    (targets,),
                ).fetchall()
            }
            still_open = [t for t in targets if t not in proven]
        if still_open:
            next_action = (
                f"No strategy consumed this command within "
                f"{PROCESSING_NO_CONSUMER_SECS}s (the strategy may be down or "
                f"restarting). {len(still_open)} target position(s) may still be "
                f"open — verify on the venue and re-issue if the action is still "
                f"required."
            )
        else:
            next_action = (
                f"No strategy consumed this command within "
                f"{PROCESSING_NO_CONSUMER_SECS}s (the strategy may be down or "
                f"restarting). Verify the strategy is running and re-issue if "
                f"needed."
            )
        evidence = json.dumps({
            "stage": "no_consumer",
            "still_open_targets": still_open,
            "age_s": round((now_dt - acked).total_seconds(), 1),  # T-P2-05: datetime age
        })
        # Guard on status='processing' AND lease NULL so a row the projection just
        # completed (status→done) between the SELECT and this UPDATE is left
        # untouched (no clobber of a legitimate completion).
        cur_manual = db.execute(
            """UPDATE nui_commands
               SET status='failed',
                   lifecycle_state='manual_action_required',
                   completed_at=?,
                   failure_stage='no_consumer',
                   error_detail='no_consumer_processing_timeout',
                   next_action=?,
                   venue_raw=COALESCE(venue_raw, ?::jsonb)
               WHERE id=? AND status='processing'
                 AND lower(command) <> 'rebind_position_identity'
                 AND lease_expires_ts IS NULL""",
            (now_dt, next_action, evidence, cmd_id),  # T-P2-05: timestamptz (completed_at)
        )
        if (cur_manual.rowcount or 0) > 0:
            manual_n += 1
            audit_payload = json.dumps({
                "new_result": "manual_action_required",
                "reason": "no_consumer",
                "still_open_targets": still_open,
            })
            db.execute(
                "INSERT INTO nui_audit_log "
                "(action, strategy_id, payload, result, actor, source, ts, orig_id, command_id) "
                "VALUES ('audit_amendment', ?, ?, 'failed', 'system_reaper', 'system', "
                "EXTRACT(EPOCH FROM NOW()), ?, ?)",
                (s_sid, audit_payload, cmd_id, cmd_id),
            )
    return manual_n


def _run_command_reaper() -> None:
    """
    Background thread: resets stale PROCESSING commands back to PENDING.
    A command stuck in PROCESSING beyond its lease (120s) indicates the strategy
    crashed mid-execution. The reaper makes it visible and retryable.
    Runs every 120 seconds. Max 3 retries before marking FAILED.
    """
    MAX_RETRIES = 3
    INTERVAL    = 120
    # C1 backstop: fail rows stuck 'pending' (never claimed by any consumer)
    # older than this. Must be >> fast-path latency + bridge 30s safety poll.
    STALE_PENDING_SECS = 180

    log.info("[REAPER] Command reaper started")
    while True:
        time.sleep(INTERVAL)
        now = time.time()
        # T-P2-05: tz-dt for all timestamptz binds below (lease_expires_ts/issued_at
        # comparisons + completed_at writes); float `now` stays for last_run_ts metric
        # and is passed to _sweep_no_consumer (which derives its own now_dt).
        now_dt = datetime.fromtimestamp(now, tz=timezone.utc)
        with _reaper_metrics_lock:
            _reaper_metrics["last_run_ts"] = now
        try:
            with get_db() as db:
                # Capture IDs + strategy_ids first so we can also update
                # nui_audit_log rows AND, after the reset, NOTIFY each
                # strategy that re-queued rows are now claimable (A3.T5-γ).
                reset_rows = [
                    (int(r[0]), str(r[1])) for r in db.execute(
                        """SELECT id, strategy_id FROM nui_commands
                           WHERE status='processing'
                             AND lower(command) <> 'rebind_position_identity'
                             AND lease_expires_ts < ?
                             AND retry_count < ?""",
                        (now_dt, MAX_RETRIES),  # T-P2-05: timestamptz (lease_expires_ts <)
                    ).fetchall()
                ]
                reset_ids = [rid for rid, _sid in reset_rows]
                reset_strategy_ids = sorted({sid for _rid, sid in reset_rows})
                failed_ids = [
                    int(r[0]) for r in db.execute(
                        """SELECT id FROM nui_commands
                           WHERE status='processing'
                             AND lower(command) <> 'rebind_position_identity'
                             AND lease_expires_ts < ?
                             AND retry_count >= ?""",
                        (now_dt, MAX_RETRIES),  # T-P2-05: timestamptz (lease_expires_ts <)
                    ).fetchall()
                ]

                # Reset expired PROCESSING → PENDING (up to max retries).
                cur_reset = db.execute(
                    """UPDATE nui_commands
                       SET status='pending', retry_count=retry_count+1, acked_at=NULL,
                           lease_expires_ts=NULL, lease_id=NULL
                       WHERE status='processing'
                         AND lower(command) <> 'rebind_position_identity'
                         AND lease_expires_ts < ?
                         AND retry_count < ?""",
                    (now_dt, MAX_RETRIES)  # T-P2-05: timestamptz (lease_expires_ts <)
                )
                reset_n = cur_reset.rowcount or 0

                # A3.T5-γ: tell each affected strategy to re-poll now that
                # its re-queued row is claimable again. NOTIFY rides in the
                # same transaction, so a rollback discards the wake too.
                for sid in reset_strategy_ids:
                    db.execute("SELECT pg_notify('nui_cmd_pending', ?)", (sid,))

                if reset_ids:
                    qmarks_r = ",".join("?" * len(reset_ids))
                    db.execute(
                        f"INSERT INTO nui_audit_log"
                        f" (action, strategy_id, payload, result, actor, source, ts, orig_id, command_id)"
                        f" SELECT 'audit_amendment', strategy_id,"
                        f" '{{\"new_result\":\"pending\",\"reason\":\"reaper_reset\"}}',"
                        f" 'pending', 'system_reaper', 'system', EXTRACT(EPOCH FROM NOW()), id, command_id"
                        f" FROM nui_audit_log"
                        f" WHERE command_id IN ({qmarks_r})"
                        f" AND (result IS NULL OR result != 'done')",
                        reset_ids,
                    )

                # Mark permanently failed after max retries
                cur_failed = db.execute(
                    """UPDATE nui_commands
                       SET status='failed',
                           lifecycle_state='failed',
                           completed_at=?,
                           error_detail='max_retries_exceeded'
                       WHERE status='processing'
                         AND lower(command) <> 'rebind_position_identity'
                         AND lease_expires_ts < ?
                         AND retry_count >= ?""",
                    (now_dt, now_dt, MAX_RETRIES)  # T-P2-05: timestamptz (completed_at + lease_expires_ts <)
                )
                failed_n = cur_failed.rowcount or 0

                if failed_ids:
                    qmarks_f = ",".join("?" * len(failed_ids))
                    db.execute(
                        f"INSERT INTO nui_audit_log"
                        f" (action, strategy_id, payload, result, actor, source, ts, orig_id, command_id)"
                        f" SELECT 'audit_amendment', strategy_id,"
                        f" '{{\"new_result\":\"failed\",\"reason\":\"max_retries_exceeded\"}}',"
                        f" 'failed', 'system_reaper', 'system', EXTRACT(EPOCH FROM NOW()), id, command_id"
                        f" FROM nui_audit_log"
                        f" WHERE command_id IN ({qmarks_f})"
                        f" AND (result IS NULL OR result != 'done')",
                        failed_ids,
                    )

                # C1 backstop (2026-06-16, forensics
                # _forensics/2026-06-16/FINDING_force_exit_bridge_silent_noop_drift.md):
                # a row stuck 'pending' beyond STALE_PENDING_SECS means NO
                # consumer (strategy SDK poller down / strategy not running /
                # bridge wedged) ever claimed it. The reaper otherwise only
                # touches 'processing', so such a row — including a force_exit —
                # would rot forever and the operator would see neither success
                # nor failure. Fail it LOUDLY so the UI/audit log surface it.
                # Threshold (180s) >> the fast nui_cmd_pending wake (<1s) and the
                # 30s bridge safety poll, so a normal in-flight row is never
                # false-failed.
                stale_pending_ids = [
                    int(r[0]) for r in db.execute(
                        """SELECT id FROM nui_commands
                           WHERE status='pending'
                             AND lower(command) <> 'rebind_position_identity'
                             AND issued_at < ?""",
                        (now_dt - timedelta(seconds=STALE_PENDING_SECS),),  # T-P2-05: timestamptz (issued_at <)
                    ).fetchall()
                ]
                cur_stale = db.execute(
                    """UPDATE nui_commands
                       SET status='failed',
                           lifecycle_state='failed',
                           completed_at=?,
                           error_detail='no_consumer_claimed_timeout'
                       WHERE status='pending'
                         AND lower(command) <> 'rebind_position_identity'
                         AND issued_at < ?""",
                    # T-P2-05: timestamptz (completed_at + issued_at <)
                    (now_dt, now_dt - timedelta(seconds=STALE_PENDING_SECS)),
                )
                stale_n = cur_stale.rowcount or 0

                if stale_pending_ids:
                    qmarks_s = ",".join("?" * len(stale_pending_ids))
                    db.execute(
                        f"INSERT INTO nui_audit_log"
                        f" (action, strategy_id, payload, result, actor, source, ts, orig_id, command_id)"
                        f" SELECT 'audit_amendment', strategy_id,"
                        f" '{{\"new_result\":\"failed\",\"reason\":\"no_consumer_claimed_timeout\"}}',"
                        f" 'failed', 'system_reaper', 'system', EXTRACT(EPOCH FROM NOW()), id, command_id"
                        f" FROM nui_audit_log"
                        f" WHERE command_id IN ({qmarks_s})"
                        f" AND (result IS NULL OR result != 'done')",
                        stale_pending_ids,
                    )

                db.commit()

            # 3f backstop (M-CL3): force_exit is claimed LEASE-FREE by the bridge
            # (publishes commands.exec.{sid}; lease_expires_ts NULL), so the
            # lease-based sweeps above never touch it (a NULL lease is not
            # `< now`). If the projection never completes it (no strategy
            # subscriber / strategy down / fills never arrived) it rots
            # 'processing' forever and the operator sees neither success nor
            # failure. Move such rows to manual_action_required with
            # stage=no_consumer + still-open target evidence (PROVEN-flat polarity,
            # matching the projection: a target NOT confirmed closed/reconciled_closed
            # is reported still-open). Runs in its OWN transaction so a DB without
            # init 49 (target_position_ids) — possible during the rollout window —
            # raises here and is logged, WITHOUT aborting the shared transaction of
            # the lease/stale sweeps above (a failed statement poisons the whole PG
            # tx). manual_n stays 0 in that case.
            manual_n = 0
            sweep_3f_error = None
            try:
                with get_db() as db2:
                    manual_n = _sweep_no_consumer(db2, now)
                    db2.commit()
            except Exception as e3f:
                # F5 (audit 3h): a persistently-unapplied init 49 would otherwise be
                # log-only and invisible. Surface it as a metric so a stuck rollout
                # (the backstop silently doing nothing) is observable, not buried.
                sweep_3f_error = repr(e3f)
                log.warning(
                    f"[REAPER] 3f no-consumer sweep skipped/failed "
                    f"(is init 49 target_position_ids applied?): {e3f}"
                )

            with _reaper_metrics_lock:
                _reaper_metrics["runs_total"]   += 1
                _reaper_metrics["reset_total"]  += reset_n
                _reaper_metrics["failed_total"] += failed_n + stale_n
                _reaper_metrics["manual_action_total"] += manual_n
                if sweep_3f_error is not None:
                    _reaper_metrics["no_consumer_sweep_failed"] += 1
                    _reaper_metrics["last_no_consumer_error"] = sweep_3f_error
                _reaper_metrics["last_error"]    = None
        except Exception as e:
            log.warning(f"[REAPER] Error: {e}")
            with _reaper_metrics_lock:
                _reaper_metrics["runs_failed"] += 1
                _reaper_metrics["last_error"]   = repr(e)


def _strategy_capability_enabled(strategy_id: str, cap_key: str) -> bool:
    """
    Capability gate for safety-critical operator controls.

    Source of truth: NUI SQLite `metadata` table.
    Missing key == unsupported (fail closed).
    """
    try:
        with get_db() as db:
            row = db.execute(
                "SELECT value FROM metadata WHERE strategy_id=? AND key=?",
                (strategy_id, cap_key),
            ).fetchone()
        if not row:
            return False
        val = str(row[0] or "").strip().lower()
        return val in ("1", "true", "yes", "on", "enabled")
    except Exception:
        return False
