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
    Snapshot of the `commands` table status distribution + age of the
    oldest still-actionable rows. Read-only, single SQLite query batch.
    """
    counts = {"pending": 0, "processing": 0, "done": 0, "failed": 0}
    oldest_pending_age_s    = None
    oldest_processing_age_s = None
    try:
        with get_db() as db:
            rows = db.execute(
                "SELECT status, COUNT(*) FROM commands GROUP BY status"
            ).fetchall()
            for status, n in rows:
                counts[str(status)] = int(n)
            now = time.time()
            row = db.execute(
                "SELECT MIN(issued_at) FROM commands WHERE status='pending'"
            ).fetchone()
            if row and row[0] is not None:
                oldest_pending_age_s = max(0.0, now - float(row[0]))
            row = db.execute(
                "SELECT MIN(acked_at) FROM commands WHERE status='processing'"
            ).fetchone()
            if row and row[0] is not None:
                oldest_processing_age_s = max(0.0, now - float(row[0]))
    except Exception as e:
        log.warning(f"[METRICS] command breakdown query failed: {e}")
    return {
        "counts": counts,
        "oldest_pending_age_s":    oldest_pending_age_s,
        "oldest_processing_age_s": oldest_processing_age_s,
    }


def _queue_command(sid: str, command: str, payload: dict, source: str = "web_ui", actor: str = "") -> dict:
    now = time.time()
    with get_db() as db:
        row = db.execute("SELECT id FROM strategies WHERE id=?", (sid,)).fetchone()
        if not row:
            raise HTTPException(404, f"Strategy {sid} not found")
        cursor = db.execute(
            "INSERT INTO commands (strategy_id, command, payload, issued_at, status) VALUES (?,?,?,?,?)",
            (sid, command, json.dumps(payload), now, "pending")
        )
        cmd_id = cursor.lastrowid
        # Write audit_log entry
        _write_audit_log(db, now, source, actor, sid, command, json.dumps(payload), "pending", command_id=cmd_id)
        db.commit()
    return {"status": "pending", "command": command, "strategy": sid, "command_id": cmd_id}


def _write_audit_log(
    db, ts: float, source: str, actor: str, strategy_id: str,
    action: str, payload_json: str = None, result: str = "success",
    detail: str = "", command_id: int = None,
) -> None:
    """Write one audit_log row. Fire-and-forget within an existing connection."""
    try:
        _ensure_audit_table(db)
        db.execute(
            "INSERT INTO audit_log (ts, source, actor, strategy_id, action, payload, result, detail, command_id) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (ts, source, actor or "web_ui", strategy_id, action, payload_json, result, detail or None, command_id),
        )
    except Exception as exc:
        log.debug(f"[manager] audit_log write failed: {exc}")


_audit_table_ready = False

def _ensure_audit_table(db) -> None:
    """Create audit_log table if not present (idempotent)."""
    global _audit_table_ready
    if _audit_table_ready:
        return
    db.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            ts          REAL NOT NULL DEFAULT (unixepoch()),
            source      TEXT NOT NULL,
            actor       TEXT,
            strategy_id TEXT,
            action      TEXT NOT NULL,
            payload     TEXT,
            result      TEXT DEFAULT 'pending',
            detail      TEXT,
            command_id  INTEGER
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts DESC)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_audit_strategy ON audit_log(strategy_id, ts DESC)")
    _audit_table_ready = True


def _run_command_reaper() -> None:
    """
    Background thread: resets stale PROCESSING commands back to PENDING.
    A command stuck in PROCESSING beyond its lease (120s) indicates the strategy
    crashed mid-execution. The reaper makes it visible and retryable.
    Runs every 300 seconds. Max 3 retries before marking FAILED.
    """
    MAX_RETRIES = 3
    INTERVAL    = 300

    log.info("[REAPER] Command reaper started")
    while True:
        time.sleep(INTERVAL)
        now = time.time()
        with _reaper_metrics_lock:
            _reaper_metrics["last_run_ts"] = now
        try:
            with get_db() as db:
                # Capture IDs first so we can also update audit_log rows.
                reset_ids = [
                    int(r[0]) for r in db.execute(
                        """SELECT id FROM commands
                           WHERE status='processing'
                             AND lease_expires_ts < ?
                             AND retry_count < ?""",
                        (now, MAX_RETRIES),
                    ).fetchall()
                ]
                failed_ids = [
                    int(r[0]) for r in db.execute(
                        """SELECT id FROM commands
                           WHERE status='processing'
                             AND lease_expires_ts < ?
                             AND retry_count >= ?""",
                        (now, MAX_RETRIES),
                    ).fetchall()
                ]

                # Reset expired PROCESSING → PENDING (up to max retries).
                # lease_id is cleared so a stale `complete_command(WHERE lease_id=?)` from
                # the original holder cannot clobber a subsequent re-claim (G3 / F7.4).
                cur_reset = db.execute(
                    """UPDATE commands
                       SET status='pending', retry_count=retry_count+1, acked_at=NULL,
                           lease_expires_ts=NULL, lease_id=NULL
                       WHERE status='processing'
                         AND lease_expires_ts < ?
                         AND retry_count < ?""",
                    (now, MAX_RETRIES)
                )
                reset_n = cur_reset.rowcount or 0

                if reset_ids:
                    qmarks = ",".join("?" * len(reset_ids))
                    db.execute(
                        f"UPDATE audit_log SET result='pending', detail='reaper_reset' "
                        f"WHERE command_id IN ({qmarks}) AND (result IS NULL OR result!='done')",
                        reset_ids,
                    )

                # Mark permanently failed after max retries
                cur_failed = db.execute(
                    """UPDATE commands
                       SET status='failed', completed_at=?, error_detail='max_retries_exceeded'
                       WHERE status='processing'
                         AND lease_expires_ts < ?
                         AND retry_count >= ?""",
                    (now, now, MAX_RETRIES)
                )
                failed_n = cur_failed.rowcount or 0

                if failed_ids:
                    qmarks = ",".join("?" * len(failed_ids))
                    db.execute(
                        f"UPDATE audit_log SET result='failed', detail='max_retries_exceeded' "
                        f"WHERE command_id IN ({qmarks})",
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
