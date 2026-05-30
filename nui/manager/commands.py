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
import threading
import logging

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
            now = time.time()
            row = db.execute(
                "SELECT MIN(issued_at) FROM nui_commands WHERE status='pending'"
            ).fetchone()
            if row and row[0] is not None:
                oldest_pending_age_s = max(0.0, now - float(row[0]))
            row = db.execute(
                "SELECT MIN(acked_at) FROM nui_commands WHERE status='processing'"
            ).fetchone()
            if row and row[0] is not None:
                oldest_processing_age_s = max(0.0, now - float(row[0]))
            # DP-30: commands stuck in PROCESSING > 120s with retries remaining
            stuck_rows = db.execute(
                """SELECT id, strategy_id, command, issued_at, retry_count
                   FROM nui_commands
                   WHERE status='processing'
                     AND lease_expires_ts < ?
                     AND retry_count < 3
                   ORDER BY issued_at ASC
                   LIMIT 20""",
                (now,),
            ).fetchall()
            for r in stuck_rows:
                stuck_commands.append({
                    "id":          r[0],
                    "strategy_id": r[1],
                    "command":     r[2],
                    "age_s":       round(max(0.0, now - float(r[3] or now)), 1),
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


def _queue_command(sid: str, command: str, payload: dict, source: str = "web_ui", actor: str = "") -> dict:
    now = time.time()
    with get_db() as db:
        row = db.execute("SELECT id FROM strategies WHERE id=?", (sid,)).fetchone()
        if not row:
            raise HTTPException(404, f"Strategy {sid} not found")
        cursor = db.execute(
            "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status) VALUES (?,?,?,?,?)",
            (sid, command, json.dumps(payload), now, "pending")
        )
        cmd_id = cursor.lastrowid
        _write_audit_log(db, now, source, actor, sid, command, json.dumps(payload), "pending", command_id=cmd_id)
        # A3.T5-γ: push delivery — consumers LISTEN on 'nui_cmd_pending' and
        # drain matching rows on receipt; safety polls remain as backup.
        db.execute("SELECT pg_notify('nui_cmd_pending', ?)", (sid,))
        db.commit()
    return {"status": "pending", "command": command, "strategy": sid, "command_id": cmd_id}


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


def _runtime_command_from_action(action_name: str, raw_payload: dict) -> tuple[str, dict]:
    """Map durable-bus action → runtime command + payload (legacy SQLite
    poller still uses the lowercase runtime command names)."""
    payload_copy = dict(raw_payload or {})
    mapping = {
        "PAUSE_ENTRIES":         "pause",
        "RESUME_ENTRIES":        "resume",
        "CLOSE_ALL":             "force_exit",
        "CLOSE_POSITION":        "force_exit",
        "TRIGGER_CALIBRATION":   "trigger_calibration",
        "RESET_CIRCUIT_BREAKER": "reset_halt",
    }
    cmd = mapping.get(action_name, str(action_name or "").lower())
    if action_name == "CLOSE_ALL":
        payload_copy.setdefault("tradeid", "all")
    elif action_name == "CLOSE_POSITION":
        payload_copy.setdefault(
            "tradeid",
            payload_copy.get("trade_row_id")
            or payload_copy.get("tradeid")
            or "all",
        )
    return cmd, payload_copy


def _mirror_command_to_sqlite(
    sid: str,
    action_name: str,
    raw_payload: dict,
    *,
    actor_sub: str,
    issued_at: float,
    durable_command_id: int | None,
) -> dict:
    """Mirror a durable PG command to the legacy SQLite nui_commands bus
    so the existing runtime poller picks it up.  Returns
    {local_command_id, command}.  Raises HTTPException 404 if the
    strategy id isn't registered."""
    runtime_command, runtime_payload = _runtime_command_from_action(action_name, raw_payload)
    with get_db() as db:
        exists = db.execute(
            "SELECT 1 FROM strategies WHERE id=?",
            (sid,),
        ).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail=f"Strategy {sid} not found")
        cursor = db.execute(
            """
            INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status)
            VALUES (?, ?, ?, ?, 'pending')
            """,
            (sid, runtime_command, json.dumps(runtime_payload), issued_at),
        )
        local_cmd_id = int(cursor.lastrowid)
        detail = (
            f"runtime_mirror local_id={local_cmd_id}"
            if durable_command_id is None
            else f"runtime_mirror local_id={local_cmd_id} durable_id={durable_command_id}"
        )
        _write_audit_log(
            db,
            issued_at,
            actor_sub,
            "web_ui",
            sid,
            action_name,
            json.dumps(raw_payload),
            "pending",
            detail=detail,
            command_id=durable_command_id or local_cmd_id,
        )
        db.commit()
    return {"local_command_id": local_cmd_id, "command": runtime_command}


def enqueue_durable_command(
    sid: str,
    action: str,
    payload: dict,
    actor_sub: str = "web_ui",
    *,
    pg_conn=None,
) -> dict:
    """Durable command bus producer → `nui_commands` (post-A3.T5).

    Validates ``action`` is in _VALID_DURABLE_ACTIONS, inserts a row with
    status='pending' into PostgreSQL ``nui_commands`` (when ``pg_conn`` is
    available — required for durability), mirrors the command into the
    SQLite ``nui_commands`` legacy table for any non-bridge consumer
    still polling it, and returns the standardised response shape.

    Post-A3.T5 schema (per `postgres/init/27_manager_tables.sql` +
    `postgres/init/36_nui_commands_status_check.sql`):

        nui_commands(id BIGSERIAL, strategy_id TEXT NOT NULL,
                     command TEXT NOT NULL, payload TEXT,
                     issued_at DOUBLE PRECISION NOT NULL,
                     acked_at DOUBLE PRECISION,
                     completed_at DOUBLE PRECISION,
                     status TEXT NOT NULL DEFAULT 'pending',
                     lease_expires_ts DOUBLE PRECISION,
                     lease_id TEXT,
                     retry_count INTEGER NOT NULL DEFAULT 0,
                     error_detail TEXT)

    CHECK constraint (init 36) enforces status IN ('pending','processing',
    'done','failed'). Field-name translation from the legacy `commands`
    table this helper used to write:

        action  → command
        state   → status      (PENDING uppercase → pending lowercase)
        payload(JSONB) → payload(TEXT — json.dumps required)
        processed_ts → completed_at
        result_msg   → error_detail

    Args:
        sid: strategy id (validated against the SQLite ``strategies``
            table by the mirror step; PG insert is unconditional).
        action: one of _VALID_DURABLE_ACTIONS — raises 400 otherwise.
        payload: free-form dict associated with the action.
        actor_sub: actor identifier for the audit log (typically
            ``request_auth_payload.get("sub", "web_ui")``).
        pg_conn: lifespan-managed PG pool manager (caller passes
            ``_mgr._pg_conn`` so this helper stays free of late-binding
            on the manager module).  When ``None``, falls back to the
            SQLite-only path (non-durable; legacy bus).

    Returns:
        ``{command_id, state, durable, runtime_mirror}`` on durable path
        or ``{state, durable, runtime_mirror}`` on fallback.  ``state``
        is always the upper-case external API vocabulary ('PENDING' etc)
        independent of the PG-canonical lowercase storage vocabulary.
        Raises HTTPException on validation / mirror failure.

    Migration history:
        2026-05-30 — retargeted from legacy `commands` table to
        `nui_commands` (PR_STACK_REVIEW_2026_05_28 finding #17 closure;
        prereq for A3.T2.3). The `commands` table is DROPped by
        A3.T5-δ (PR #23); this helper would have crashed post-merge
        without the migration.
    """
    if action not in _VALID_DURABLE_ACTIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid action '{action}'. Valid: {sorted(_VALID_DURABLE_ACTIONS)}",
        )

    now = time.time()
    payload_json = json.dumps(payload)

    if pg_conn is not None:
        try:
            with pg_conn.connection() as _pg:
                with _pg.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO nui_commands
                            (strategy_id, command, payload, issued_at, status)
                        VALUES (%s, %s, %s, %s, 'pending')
                        RETURNING id
                        """,
                        (sid, action, payload_json, now),
                    )
                    cmd_id = cur.fetchone()[0]
                _pg.commit()
            try:
                mirror = _mirror_command_to_sqlite(
                    sid,
                    action,
                    payload,
                    actor_sub=actor_sub,
                    issued_at=now,
                    durable_command_id=cmd_id,
                )
            except Exception as mirror_exc:
                log.error(
                    f"[CMD] Runtime mirror failed for durable command {cmd_id} "
                    f"({sid}/{action}): {mirror_exc}",
                )
                try:
                    with pg_conn.connection() as _pg:
                        with _pg.cursor() as cur:
                            cur.execute(
                                """
                                UPDATE nui_commands
                                   SET status='failed',
                                       completed_at=%s,
                                       error_detail=%s
                                 WHERE id=%s
                                """,
                                (time.time(), f"runtime_mirror_failed: {mirror_exc}", cmd_id),
                            )
                        _pg.commit()
                except Exception as update_exc:
                    log.error(
                        f"[CMD] Failed to mark durable command {cmd_id} failed "
                        f"after runtime mirror error: {update_exc}",
                    )
                raise HTTPException(status_code=500, detail="Command mirror failed")
            return {
                "command_id": cmd_id,
                "state": "PENDING",
                "durable": True,
                "runtime_mirror": mirror,
            }
        except HTTPException:
            raise
        except Exception as exc:
            log.error(f"[CMD] PG command insert failed for {sid}/{action}: {exc}")
            # Fall through to SQLite-only fallback

    # SQLite fallback — not durable across PG failures
    mirror = _mirror_command_to_sqlite(
        sid,
        action,
        payload,
        actor_sub=actor_sub,
        issued_at=now,
        durable_command_id=None,
    )
    return {"state": "PENDING", "durable": False, "runtime_mirror": mirror}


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


def _run_command_reaper() -> None:
    """
    Background thread: resets stale PROCESSING commands back to PENDING.
    A command stuck in PROCESSING beyond its lease (120s) indicates the strategy
    crashed mid-execution. The reaper makes it visible and retryable.
    Runs every 120 seconds. Max 3 retries before marking FAILED.
    """
    MAX_RETRIES = 3
    INTERVAL    = 120

    log.info("[REAPER] Command reaper started")
    while True:
        time.sleep(INTERVAL)
        now = time.time()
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
                             AND lease_expires_ts < ?
                             AND retry_count < ?""",
                        (now, MAX_RETRIES),
                    ).fetchall()
                ]
                reset_ids = [rid for rid, _sid in reset_rows]
                reset_strategy_ids = sorted({sid for _rid, sid in reset_rows})
                failed_ids = [
                    int(r[0]) for r in db.execute(
                        """SELECT id FROM nui_commands
                           WHERE status='processing'
                             AND lease_expires_ts < ?
                             AND retry_count >= ?""",
                        (now, MAX_RETRIES),
                    ).fetchall()
                ]

                # Reset expired PROCESSING → PENDING (up to max retries).
                cur_reset = db.execute(
                    """UPDATE nui_commands
                       SET status='pending', retry_count=retry_count+1, acked_at=NULL,
                           lease_expires_ts=NULL, lease_id=NULL
                       WHERE status='processing'
                         AND lease_expires_ts < ?
                         AND retry_count < ?""",
                    (now, MAX_RETRIES)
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
                       SET status='failed', completed_at=?, error_detail='max_retries_exceeded'
                       WHERE status='processing'
                         AND lease_expires_ts < ?
                         AND retry_count >= ?""",
                    (now, now, MAX_RETRIES)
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

                db.commit()
            with _reaper_metrics_lock:
                _reaper_metrics["runs_total"]   += 1
                _reaper_metrics["reset_total"]  += reset_n
                _reaper_metrics["failed_total"] += failed_n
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
