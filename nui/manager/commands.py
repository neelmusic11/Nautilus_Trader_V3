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
                # A3.T5-β.1 (PR_STACK_REVIEW_2026_05_28.md finding #10):
                # Drive the audit-log + NOTIFY from the UPDATE…RETURNING set
                # so we operate on rows that ACTUALLY flipped, not a
                # pre-SELECT snapshot. The prior pattern captured ids via
                # SELECT and then UPDATE'd separately — if a row's status
                # changed between the two statements (e.g. a delayed
                # strategy completion arrived), the strategy_id was still
                # in the NOTIFY list and the audit-log INSERT used a
                # potentially stale id set. Single source of truth here.
                reset_rows = list(db.execute(
                    """UPDATE nui_commands
                       SET status='pending', retry_count=retry_count+1, acked_at=NULL,
                           lease_expires_ts=NULL, lease_id=NULL
                       WHERE status='processing'
                         AND lease_expires_ts < ?
                         AND retry_count < ?
                       RETURNING id, strategy_id""",
                    (now, MAX_RETRIES)
                ).fetchall())
                reset_ids = [int(r[0]) for r in reset_rows]
                reset_strategy_ids = sorted({str(r[1]) for r in reset_rows})
                reset_n = len(reset_rows)

                # A3.T5-γ: tell each affected strategy to re-poll now that
                # its re-queued row is claimable again. NOTIFY rides in the
                # same transaction, so a rollback discards the wake too.
                # Only strategies whose rows ACTUALLY flipped are notified
                # (β.1 finding #10 fix — was previously notifying every
                # strategy in the pre-SELECT snapshot).
                for sid in reset_strategy_ids:
                    db.execute("SELECT pg_notify('nui_cmd_pending', ?)", (sid,))

                failed_ids = [
                    int(r[0]) for r in db.execute(
                        """SELECT id FROM nui_commands
                           WHERE status='processing'
                             AND lease_expires_ts < ?
                             AND retry_count >= ?""",
                        (now, MAX_RETRIES),
                    ).fetchall()
                ]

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
