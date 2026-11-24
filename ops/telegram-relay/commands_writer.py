"""
commands_writer.py — Write operator commands to V3's PostgreSQL command queue.

V2 → V3 conversion (B1 port): replaces the SQLite NUI database writes with
direct psycopg2 access to V3's PG schema. The strategy-facing command queue
is `nui_commands` (V2-compatible columns: command, status, issued_at REAL).
Audit + lifecycle records land in `nui_audit_log`; the authoritative command
lifecycle is the `nui_commands` row itself (status / lifecycle_state). The
separate `command_log` table was dropped in T-P2-09 (alembic 008) as redundant.

Strategy `_command_poll_loop()` already polls `nui_commands` via the V3 SDK.
This module is the relay-side writer; strategies pick up commands within one
poll interval (default 1800 s).

Supported commands (handled by strategy_runtime._execute_command):
  PAUSE_ENTRIES   — block new entries; payload: {}
  RESUME_ENTRIES  — unblock entries; payload: {}
  FORCE_EXIT      — close position(s).
                    Payload shapes (the default force_exit callback in
                    Nautilus_Strategies/strategies/shared/nui_pg_wiring.py
                    reads `tradeid` first, then falls back to the legacy
                    alias `trade_row_id`):
                      {"tradeid": "all"}             — close every open position
                      {"tradeid": <int>}             — close one live_trades row by id
                      {"tradeid": <int>, "symbol": "<SYM>"}
                                                     — close one row, symbol hint
                      {"trade_row_id": <int>}        — legacy alias for tradeid
                    DO NOT use {"symbol": "all"} or {"symbol": "<SYM>"}
                    as the only payload. Symbol-only payloads are refused
                    with "missing tradeid/trade_row_id" on every strategy
                    that uses the default callback (S2, S3, S4, S5, S8).
                    See the 2026-06-03 incident report.
  CLOSE_ALL       — handled by the manager's durable command bus
                    (NT-V3 nui/manager/commands.py:_runtime_command_from_
                    action), which rewrites the action to "force_exit"
                    with payload {"tradeid": "all"} before insertion.
                    Telegram-relay paths should write FORCE_EXIT directly
                    rather than CLOSE_ALL — this module does NOT
                    implement the alias rewrite.
  RESET_CIRCUIT_BREAKER — reset the halted flag; payload: {}
  TRIGGER_CALIBRATION   — re-calibrate on next bar; payload: {}
  RELOAD_CONFIG   — re-read YAML and apply config; payload: {}
  SET_PARAM       — change one runtime parameter; payload: {"key": ..., "value": ...}
  BLACKLIST       — add symbol to exclusion list; payload: {"symbol": "<SYM>"}
  BLACKLIST_DELETE— remove symbol from exclusion; payload: {"symbol": "<SYM>"}

Command name case
-----------------
Command names are normalised to UPPERCASE at the runtime poller (see
nui/sdk/client.py:_dispatch_command which uppercases aliases like
"FORCE_EXIT" → "force_exit" then dispatches on lowercase). Both forms
work at the SQL layer but UPPERCASE is the convention used by the daemon,
the Telegram bot, and the manager's audit log — keep the convention so
audit-log greps are predictable.
"""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone  # T-P2-05: timestamptz (issued_at + created_at/sent_at)
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import psycopg2
import psycopg2.extras

# Phase 15 M-CL1c — canonical command normalization + idempotency (vendored
# mirror of nui/manager/commands.py; drift-gated by test_command_norm_vendor_sync).
from command_norm import compute_idempotency_key, normalize_command

log = logging.getLogger(__name__)


# ── DSN resolution ───────────────────────────────────────────────────────────
# Order: POSTGRES_DSN env, POSTGRES_DSN_FILE secret, PG_NUI_DSN_FILE secret
# (the third is the V2 name; supported for compatibility with operator
# configs migrated from V2's telegram-relay).

def _resolve_dsn() -> str:
    """Resolve PG DSN via canonical resolver (AUD-025). Raises DSNUnresolvedError
    on miss (which is a RuntimeError subclass — preserves caller back-compat)."""
    from dsn import resolve_dsn
    return resolve_dsn("trading_ops")


@contextmanager
def _pg_conn() -> Iterator[psycopg2.extensions.connection]:
    """Short-lived PG connection with auto-commit on clean exit, rollback on error."""
    dsn = _resolve_dsn()
    conn = psycopg2.connect(dsn, connect_timeout=5)
    try:
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


# ── Strategy command queue (nui_commands) ────────────────────────────────────

def write_command(
    strategy_id: str,
    command:     str,
    payload:     dict | None = None,
    source:      str = "telegram",
    actor:       str = "",
    *,
    ensure_reducible: bool = False,
    require_terminal_latch_reset: bool = False,
    **_legacy,                           # tolerate V2 callers passing nui_db=
) -> int | None:
    """
    Insert one command row into V3's `nui_commands` queue. Strategies poll this
    table and execute pending commands within one poll interval.

    Returns the new row id on success, None on failure. The nui_commands row and
    its nui_audit_log row are written in the same transaction so a relay crash
    post-INSERT leaves a consistent forensic trail.

    ``ensure_reducible`` (2026-06-21, Bug 2) — INTERNAL trusted contract,
    identical to the manager's ``enqueue_durable_command`` kwarg: when True, sets
    ``payload['ensure_reducible']`` so the strategy's force_exit lifecycle moves a
    HALTED/paused strategy to REDUCING before submitting the reduce-only close
    (M-CL5). Set ONLY by the autonomous kill-switch fan-out — a regular telegram
    command must NEVER un-HALT a strategy, so any caller-supplied value is
    STRIPPED first and the flag is re-set iff this trusted kwarg asked (mirrors
    the manager-side R3-F1 hardening).
    """
    # M-CL1c: normalize the verb (FORCE_EXIT→force_exit etc. — match what the
    # consumers claim) + stamp correlation_id/idempotency_key + lifecycle_state so
    # telegram-issued commands are full lifecycle citizens, not a parallel bypass.
    payload = dict(payload or {})
    payload.pop("ensure_reducible", None)   # strip any forged value (R3-F1)
    if ensure_reducible:
        payload["ensure_reducible"] = True
    canonical = normalize_command(command)
    payload_json = json.dumps(payload)
    now = time.time()
    # T-P2-05: separate tz-dt for the issued_at timestamptz bind ONLY; float `now`
    # stays for the idempotency-key bucket + the nui_audit_log.ts write.
    now_dt = datetime.now(timezone.utc)
    correlation_id = uuid.uuid4().hex
    idem = compute_idempotency_key(strategy_id, canonical, payload, now)
    try:
        with _pg_conn() as conn:
            with conn.cursor() as cur:
                if require_terminal_latch_reset:
                    cur.execute("SELECT id FROM strategies WHERE id=%s FOR UPDATE", (strategy_id,))
                    if cur.fetchone() is None:
                        raise RuntimeError("reactivation strategy does not exist")
                    cur.execute(
                        "SELECT state, version FROM strategy_terminal_kill_latch "
                        "WHERE strategy_id=%s FOR UPDATE",
                        (strategy_id,),
                    )
                    latch = cur.fetchone()
                    if latch is None:
                        cur.execute(
                            "INSERT INTO strategy_terminal_kill_latch "
                            "(strategy_id,state,reason,source,latched_at,version) "
                            "VALUES (%s,'NOT_KILLED',%s,'reactivation_baseline',%s,1)",
                            (
                                strategy_id,
                                "initial trusted reactivation baseline",
                                now_dt,
                            ),
                        )
                        latch = ("NOT_KILLED", 1)
                    if latch is not None:
                        state, version = latch[0], latch[1]
                        if state != "NOT_KILLED" or not isinstance(version, int) or isinstance(version, bool) or version <= 0:
                            raise RuntimeError("terminal KILLED/UNKNOWN state; reactivation blocked")
                cur.execute(
                    """
                    INSERT INTO nui_commands
                      (strategy_id, command, payload, issued_at, status,
                       lifecycle_state, correlation_id, idempotency_key)
                    VALUES (%s, %s, %s, %s, 'pending', 'queued', %s, %s)
                    RETURNING id
                    """,
                    # T-P2-05: timestamptz (issued_at) — now_dt bind; float now for idem + audit
                    (strategy_id, canonical, payload_json, now_dt, correlation_id, idem),
                )
                row = cur.fetchone()
                row_id = int(row[0]) if row else None

                _write_audit(
                    cur, ts=now, source=source, actor=actor,
                    strategy_id=strategy_id, action=canonical,
                    payload_json=payload_json, result="queued",
                    detail=None, command_id=row_id,
                )
                # A3.T5-γ: push delivery — wake the strategy bridge/SDK
                # immediately. NOTIFY rides on the same connection's
                # transaction so it is discarded on rollback.
                cur.execute(
                    "SELECT pg_notify('nui_cmd_pending', %s)",
                    (strategy_id,),
                )
        log.info(f"[cmd_writer] Issued {command!r} → {strategy_id!r} (id={row_id})")
        return row_id
    except Exception as exc:
        # T-P2-09: the command_log "failed" breadcrumb was dropped with the table;
        # this warning is the retained record for a total nui_commands-write failure
        # — it carries strategy_id so fan-out callers can identify which
        # strategy's write failed.
        log.warning(
            f"[cmd_writer] Failed to write command {command!r} for "
            f"{strategy_id!r}: {exc}"
        )
        return None


def write_reactivation_command(
    strategy_id: str,
    command: str,
    payload: dict | None = None,
    source: str = "telegram",
    actor: str = "",
) -> int | None:
    """Queue a command that may re-enable entries under the terminal latch lock."""
    if normalize_command(command) not in {"resume", "reset_halt", "start"}:
        log.warning("[cmd_writer] Refusing non-reactivation command on latch-guarded writer: %r", command)
        return None
    return write_command(
        strategy_id, command, payload, source, actor,
        require_terminal_latch_reset=True,
    )


def write_kill_latched_pause(
    strategy_id: str,
    payload: dict | None,
    *,
    reason: str,
    source: str,
    actor: str = "",
) -> int | None:
    """Atomically persist KILLED and enqueue the matching per-strategy pause.

    This is intentionally separate from ``write_command``: a threshold kill
    cannot leave a durable terminal latch without a queued pause, or vice versa.
    The only permitted transition here is to KILLED; manager's explicit reset is
    the sole path that can write NOT_KILLED.
    """
    sid = str(strategy_id or "").strip()
    reason_text = str(reason or "").strip()
    source_text = str(source or "").strip()
    if not sid or not reason_text or not source_text:
        log.warning("[cmd_writer] Refusing terminal-kill write with blank identity or evidence")
        return None
    command = normalize_command("pause")
    payload_json = json.dumps(dict(payload or {}))
    now = time.time()
    now_dt = datetime.now(timezone.utc)
    correlation_id = uuid.uuid4().hex
    idem = compute_idempotency_key(sid, command, json.loads(payload_json), now)
    try:
        with _pg_conn() as conn:
            with conn.cursor() as cur:
                # Serialize with exact restart/start actuation.  This locks
                # the parent row even before an initial latch exists.
                cur.execute("SELECT id FROM strategies WHERE id=%s FOR UPDATE", (sid,))
                if cur.fetchone() is None:
                    raise RuntimeError("terminal kill strategy does not exist")
                cur.execute(
                    """
                    INSERT INTO nui_commands
                      (strategy_id, command, payload, issued_at, status,
                       lifecycle_state, correlation_id, idempotency_key)
                    VALUES (%s, %s, %s, %s, 'pending', 'queued', %s, %s)
                    RETURNING id
                    """,
                    (sid, command, payload_json, now_dt, correlation_id, idem),
                )
                row = cur.fetchone()
                row_id = int(row[0]) if row else None
                if row_id is None:
                    raise RuntimeError("terminal kill pause command insert returned no id")
                cur.execute(
                    """
                    INSERT INTO strategy_terminal_kill_latch
                      (strategy_id, state, reason, source, latched_at, version)
                    VALUES (%s, 'KILLED', %s, %s, now(), 1)
                    ON CONFLICT (strategy_id) DO UPDATE SET
                      state = 'KILLED',
                      reason = EXCLUDED.reason,
                      source = EXCLUDED.source,
                      latched_at = EXCLUDED.latched_at,
                      version = strategy_terminal_kill_latch.version + 1
                    WHERE strategy_terminal_kill_latch.state IN ('KILLED', 'NOT_KILLED')
                    RETURNING version
                    """,
                    (sid, reason_text, source_text),
                )
                if cur.fetchone() is None:
                    raise RuntimeError("terminal kill latch rejected unexpected prior state")
                _write_audit(
                    cur, ts=now, source=source_text, actor=actor,
                    strategy_id=sid, action="terminal_kill_pause",
                    payload_json=payload_json, result="queued", detail=reason_text,
                    command_id=row_id,
                )
                cur.execute("SELECT pg_notify('nui_cmd_pending', %s)", (sid,))
        log.warning("[cmd_writer] Latched KILLED and issued pause for %r (id=%s)", sid, row_id)
        return row_id
    except Exception as exc:
        log.warning("[cmd_writer] Failed atomic terminal-kill pause for %r: %s", sid, exc)
        return None


def write_command_all_strategies(
    command:      str,
    payload:      dict | None = None,
    strategy_ids: list[str] | None = None,
    *,
    ensure_reducible: bool = False,
    **_legacy,
) -> int:
    """
    Issue the same command to every given strategy_id (or every registered
    strategy if None). Returns the number of rows successfully written.

    ``ensure_reducible`` is forwarded to ``write_command`` (the autonomous
    kill-switch close-all uses it so a paused/HALTED strategy still accepts the
    reduce-only close — see ``write_command``).
    """
    targets = strategy_ids if strategy_ids is not None else _get_all_strategy_ids()
    count = 0
    for sid in targets:
        if write_command(sid, command, payload, ensure_reducible=ensure_reducible) is not None:
            count += 1
    return count


def get_all_strategy_ids() -> list[str]:
    """Return all registered strategy IDs from V3's strategies table."""
    return _get_all_strategy_ids()


def _get_all_strategy_ids() -> list[str]:
    """Return all registered strategy IDs from V3's strategies table."""
    try:
        with _pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM strategies ORDER BY id")
                return [r[0] for r in cur.fetchall()]
    except Exception as exc:
        log.debug(f"[cmd_writer] strategy_ids query failed: {exc}")
        return []


# ── Audit log (nui_audit_log) — V2-identical schema in V3 ────────────────────

def _write_audit(
    cur,                                  # active psycopg2 cursor
    ts:           float,
    source:       str,
    actor:        str,
    strategy_id:  str,
    action:       str,
    payload_json: str | None = None,
    result:       str = "success",
    detail:       str | None = None,
    command_id:   int | None = None,
) -> None:
    """Write one nui_audit_log row. Never raises — callers must not depend on
    audit success; the calling transaction continues."""
    try:
        cur.execute(
            """
            INSERT INTO nui_audit_log
              (ts, source, actor, strategy_id, action, payload, result, detail, command_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (ts, source, actor or None, strategy_id or None, action,
             payload_json, result, detail, command_id),
        )
    except Exception as exc:
        log.debug(f"[cmd_writer] nui_audit_log write failed: {exc}")


def write_audit(
    action:      str,
    source:      str = "telegram",
    actor:       str = "",
    strategy_id: str = "",
    payload:     dict | None = None,
    result:      str = "success",
    detail:      str = "",
    command_id:  int | None = None,
    **_legacy,
) -> None:
    """
    Public audit-log writer — callable from bot_handler.py for non-command
    actions (e.g. /status command, mute/unmute, etc.).
    """
    try:
        with _pg_conn() as conn:
            with conn.cursor() as cur:
                _write_audit(
                    cur, ts=time.time(), source=source, actor=actor,
                    strategy_id=strategy_id, action=action,
                    payload_json=json.dumps(payload) if payload else None,
                    result=result, detail=detail or None,
                    command_id=command_id,
                )
    except Exception as exc:
        log.debug(f"[cmd_writer] write_audit failed: {exc}")


# ── T-P1-06: durable quarantine of malformed SAFETY-class events ────────────

def write_quarantined_event(
    *,
    event_type:  str,
    strategy_id: str | None,
    payload:     dict,
    missing_keys: list[str],
) -> None:
    """Durably record a malformed safety-class event in the unified ``events``
    table (category ``quarantined_event``) so it survives a relay restart.

    Best-effort: on a PG failure this logs at ERROR and returns without raising
    — the quarantine DECISION (don't forward + alert the operator) is enforced by
    the caller regardless of whether the durable row lands. ``category`` is NOT a
    NOTIFY category (see notify_event()), so this write does not re-enter the
    relay.
    """
    body = {
        "missing_keys": sorted(missing_keys),
        # Stringify defensively — a malformed event may carry non-JSON values.
        "event": {k: str(v) for k, v in payload.items() if k != "raw"},
    }
    try:
        with _pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO events (category, type, strategy_id, severity, payload)
                    VALUES ('quarantined_event', %s, %s, 'error', %s)
                    """,
                    (event_type, strategy_id or None, json.dumps(body)),
                )
    except Exception as exc:
        log.error(
            "[cmd_writer] FAILED to persist quarantined safety event "
            f"{event_type!r} (missing={sorted(missing_keys)}): {exc}. The event "
            "was still blocked from forwarding and the operator was alerted."
        )


# ── Telegram getUpdates offset persistence (NTI-073: replay protection) ─────

def read_update_offset(**_legacy) -> int:
    """Return the last persisted Telegram update_id offset (0 if not set)."""
    try:
        with _pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT value FROM relay_state WHERE key='telegram_update_offset'")
                row = cur.fetchone()
                return int(row[0]) if row else 0
    except Exception as exc:
        log.debug(f"[cmd_writer] read_update_offset failed: {exc}")
        return 0


def write_update_offset(offset: int, **_legacy) -> None:
    """
    Persist the current Telegram update_id offset. Called after each
    successful getUpdates batch. Fire-and-forget — never raises.
    """
    try:
        with _pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO relay_state(key, value)
                    VALUES ('telegram_update_offset', %s)
                    ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                    """,
                    (str(offset),),
                )
    except Exception as exc:
        log.debug(f"[cmd_writer] write_update_offset failed: {exc}")


# ── Outbound notification log (notification_events) ──────────────────────────
# V3 uses notification_events (V3 native — see 27_manager_tables.sql).
# The V2 relay carried separate `severity` and `error_msg` columns; here they
# travel inside the payload JSON so we don't need to extend V3's table.

def write_notification_log(
    event_type:  str,
    strategy_id: str = "system",
    severity:    str = "info",
    payload:     dict | None = None,
    state:       str = "sent",         # V2 'state' → V3 'status' on insert
    error_msg:   str | None = None,
    **_legacy,
) -> None:
    """
    Persist one outbound notification delivery record.

    state: 'sent' | 'failed' | 'muted' | 'rate_limited'
    """
    body = dict(payload or {})
    body.setdefault("severity", severity)
    if error_msg:
        body["error_msg"] = error_msg
    payload_json = json.dumps(body)
    now = datetime.now(timezone.utc)  # T-P2-05: timestamptz (created_at + sent_at)
    sent = now if state in ("sent", "failed") else None
    try:
        with _pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO notification_events
                      (strategy_id, event_type, payload, created_at, sent_at, status, retry_count)
                    VALUES (%s, %s, %s, %s, %s, %s, 1)
                    """,
                    (strategy_id, event_type, payload_json, now, sent, state),
                )
    except Exception as exc:
        log.debug(f"[cmd_writer] notification_events write failed: {exc}")
