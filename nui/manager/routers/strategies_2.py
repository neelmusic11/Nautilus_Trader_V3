"""Strategies mutating + lifecycle router — A3.T1.5b (AUD-002, LD-5).

Part 2 of the strategies carve.  A3.T1.5a (PR #11) moved 28 read-only /
analytics endpoints into ``routers/strategies.py``.  This module owns the
mutating lifecycle commands + pair-locks + risk + sysinfo + notifications +
durable-command bus endpoints.

A3.T1.6 (follow-up) carves the trade-mutating endpoints (forceexit,
/trades/* DELETE/POST, /orders/resubmit, /reconcile, /recon/adopt,
/recon/accept) — held last because A3.T2 single-writer enforcement also
refactors them.

Endpoints (17)
--------------

Lifecycle commands (via command bus):
  POST /api/v1/strategies/{sid}/start
  POST /api/v1/strategies/{sid}/stop
  POST /api/v1/strategies/{sid}/pause
  POST /api/v1/strategies/{sid}/resume
  POST /api/v1/strategies/{sid}/reload_config
  POST /api/v1/strategies/{sid}/reset_halt

Risk + kill-switch:
  POST /api/v1/risk/set-state
  POST /api/v1/kill-switch

Pair locks (DP-35 upsert semantics):
  GET    /api/v1/strategies/{sid}/locks
  POST   /api/v1/strategies/{sid}/locks
  DELETE /api/v1/strategies/{sid}/locks/{lock_id}

System info + Telegram notifications:
  GET  /api/v1/sysinfo
  GET  /api/v1/notifications/config
  POST /api/v1/notifications/config
  GET  /api/v1/notifications/feed

Durable command bus (Sprint-6 PG-backed):
  POST /api/v1/strategies/{sid}/commands
  GET  /api/v1/strategies/{sid}/commands

Why this is a separate router from strategies.py
-------------------------------------------------

The A3.T1.5 carve splits along read-vs-mutate: A3.T1.5a holds the analytics
+ listing endpoints (no CSRF tokens, no command-bus enqueues); this module
holds the endpoints that require CSRF + enqueue durable commands (or write
to nui_commands directly).  Mixing them in one router would inflate a
single PR past LD-31 budget — the admin carve set the same precedent with
two sub-PRs (#7 + #8).

Import topology (same pattern as routers/auth.py + admin.py + sse.py + system.py + strategies.py)
-------------------------------------------------------------------------------------------------

Module load only imports stdlib + fastapi + ``nui.manager.auth`` +
``nui.manager.commands`` (direct: ``_queue_command``,
``_strategy_capability_enabled``, ``_write_audit_log``).  All manager.py
helpers accessed via inline ``from nui.manager import manager as _mgr``:
  _broadcast_sse, get_db, _pg_conn, log

``_require_authed`` for the ``Depends`` chain uses ``_require_authed_local``
wrapper (same as auth.py + admin.py + strategies.py).
``_check_strategy_exists`` uses ``_check_strategy_exists_local`` wrapper
(same as strategies.py).
"""
from __future__ import annotations

import json
import time
from typing import Annotated, Optional

import psycopg2.extras

from fastapi import APIRouter, Cookie, Depends, HTTPException, Path as FPath, Query
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, RootModel

from nui.manager.auth import (
    security,
    _SESSION_COOKIE,
    require_csrf_token,
)

# Direct imports from sibling extracted module (no circular dep on manager.py).
from nui.manager.commands import (
    _queue_command,
    _strategy_capability_enabled,
    _write_audit_log,
)

router = APIRouter(prefix="/api/v1", tags=["strategies-mutating"])


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    """Late-bound wrapper around ``nui.manager.manager._require_authed``.

    Identical pattern to routers/auth.py + admin.py + strategies.py.
    """
    from nui.manager.manager import _require_authed as _impl
    return _impl(credentials=credentials, session_token=session_token)


def _check_strategy_exists_local(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    _auth: dict = Depends(_require_authed_local),
) -> str:
    """Same as routers/strategies.py wrapper — verifies sid exists."""
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        row = db.execute("SELECT 1 FROM strategies WHERE id=?", (sid,)).fetchone()
    if not row:
        raise HTTPException(404, f"Strategy '{sid}' not found")
    return sid


# ─────────────────────────────────────────────────────────────────────────────
# Lifecycle commands (via command bus)
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/strategies/{sid}/start")
def start_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    return _queue_command(sid, "start", {})


@router.post("/strategies/{sid}/stop")
def stop_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Stop the strategy. Docker restart: unless-stopped will auto-restart the container."""
    if not _strategy_capability_enabled(sid, "cap_cooperative_stop"):
        raise HTTPException(409, "Unsupported: cap_cooperative_stop not enabled for this strategy")
    return _queue_command(sid, "stop", {})


@router.post("/strategies/{sid}/pause")
def pause_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Pause new entries; keep managing exits. Equivalent to Freqtrade POST /pause"""
    if not _strategy_capability_enabled(sid, "cap_pause_entries"):
        raise HTTPException(409, "Unsupported: cap_pause_entries not enabled for this strategy")
    return _queue_command(sid, "pause", {})


@router.post("/strategies/{sid}/resume")
def resume_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    if not _strategy_capability_enabled(sid, "cap_pause_entries"):
        raise HTTPException(409, "Unsupported: cap_pause_entries not enabled for this strategy")
    return _queue_command(sid, "resume", {})


@router.post("/strategies/{sid}/reload_config")
def reload_config_cmd(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    return _queue_command(sid, "reload_config", {})


@router.post("/strategies/{sid}/reset_halt")
def reset_halt_cmd(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Reset the circuit-breaker halt flag so the strategy resumes new entries.

    The circuit breaker fires automatically when drawdown from peak exceeds
    max_drawdown_halt (default -25%). It auto-resets when drawdown recovers
    above half the halt threshold (-12.5%). This endpoint provides an operator
    override to force-reset the halt immediately, e.g. after investigating the
    drawdown and deciding to resume manually.
    """
    if not _strategy_capability_enabled(sid, "cap_reset_halt"):
        raise HTTPException(409, "Unsupported: cap_reset_halt not enabled for this strategy")
    return _queue_command(sid, "reset_halt", {})


# ─────────────────────────────────────────────────────────────────────────────
# Risk + kill-switch
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/risk/set-state")
def set_risk_state_cmd(body: dict, _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Set strategy RiskEngine state to ACTIVE/REDUCING/HALTED via command bus."""
    sid = str(body.get("strategy_id", "") or "").strip()
    target = str(body.get("state", "") or "").strip().upper()
    if not sid:
        raise HTTPException(400, "strategy_id is required")
    if target not in {"ACTIVE", "REDUCING", "HALTED"}:
        raise HTTPException(422, "state must be one of ACTIVE | REDUCING | HALTED")
    if target != "HALTED" and not _strategy_capability_enabled(sid, "cap_reset_halt"):
        raise HTTPException(409, "Unsupported: cap_reset_halt not enabled for this strategy")
    return _queue_command(sid, "set_risk_state", {"state": target})


@router.post("/kill-switch")
def kill_switch_atomic(_: dict = Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Fleet-wide atomic halt — 1 connection, 1 commit, O(1) at any fleet size.

    Reads strategy list from DB (not stale client-side array). All-or-nothing:
    if PG fails mid-insert, transaction rolls back, HTTP 500 returned.
    """
    from nui.manager import manager as _mgr
    now = time.time()
    with _mgr.get_db() as db:  # auto-commits on clean exit
        sids = [r["id"] for r in db.execute("SELECT id FROM strategies").fetchall() if r["id"]]
        if not sids:
            return {"halted": [], "count": 0, "warning": "no_strategies_registered"}
        db.executemany(
            "INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status) "
            "VALUES (?,?,?,?,?)",
            [(sid, "set_risk_state", json.dumps({"state": "HALTED"}), now, "pending")
             for sid in sids],
        )
        _write_audit_log(
            db, now, _.get("sub", "web_ui"), "web_ui", None, "kill_switch",
            json.dumps({"strategies": sids, "count": len(sids)}), "success",
        )
    _mgr._broadcast_sse("kill_switch_ack", {"halted": sids, "count": len(sids)})
    return {"halted": sids, "count": len(sids)}


# ─────────────────────────────────────────────────────────────────────────────
# Pair locks
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/strategies/{sid}/locks")
def get_locks(sid: str = Depends(_check_strategy_exists_local)):
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute(
            "SELECT * FROM pair_locks WHERE strategy_id=? AND is_active=1 ORDER BY created_at DESC",
            (sid,)
        ).fetchall()
    return {"locks": [dict(r) for r in rows], "lock_count": len(rows)}


class AddLockRequest(BaseModel):
    pair: str
    until: str
    reason: str = "manual"
    side: str = "both"


@router.post("/strategies/{sid}/locks", status_code=201)
def add_lock(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: AddLockRequest, _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    from nui.manager import manager as _mgr
    if not _strategy_capability_enabled(sid, "cap_pair_locks"):
        raise HTTPException(409, "Unsupported: cap_pair_locks not enabled for this strategy")
    pair = body.pair.strip().upper()
    # Normalize common venue suffixes so locks match strategy logical symbols.
    if "USDT" in pair:
        pair = pair.split("USDT")[0]
    if "-" in pair:
        pair = pair.split("-")[0]
    with _mgr.get_db() as db:
        # DP-35: deactivate any existing active lock for this strategy+pair before
        # inserting — gives upsert semantics so re-locking doesn't accumulate rows.
        db.execute(
            "UPDATE pair_locks SET is_active=0 WHERE strategy_id=? AND pair=? AND is_active=1",
            (sid, pair),
        )
        db.execute(
            "INSERT INTO pair_locks (strategy_id, pair, locked_until, reason, side, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (sid, pair, body.until, body.reason, body.side, time.time())
        )
        db.commit()
    _queue_command(sid, "add_lock", {"pair": pair, "until": body.until,
                                      "reason": body.reason, "side": body.side})
    return {"result": f"Lock added for {pair} until {body.until}"}


@router.delete("/strategies/{sid}/locks/{lock_id}")
def delete_lock(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], lock_id: int, _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    from nui.manager import manager as _mgr
    if not _strategy_capability_enabled(sid, "cap_pair_locks"):
        raise HTTPException(409, "Unsupported: cap_pair_locks not enabled for this strategy")
    with _mgr.get_db() as db:
        db.execute(
            "UPDATE pair_locks SET is_active=0 WHERE strategy_id=? AND id=?", (sid, lock_id)
        )
        db.commit()
    _queue_command(sid, "delete_lock", {"lock_id": lock_id})
    return {"result": f"Lock {lock_id} deleted"}


# ─────────────────────────────────────────────────────────────────────────────
# System & notifications
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/sysinfo")
def sysinfo(_=Depends(_require_authed_local)):
    try:
        import psutil
        return {"cpu_pct": psutil.cpu_percent(interval=0.1), "ram_pct": psutil.virtual_memory().percent}
    except ImportError:
        return {"cpu_pct": None, "ram_pct": None, "note": "install psutil"}


@router.get("/notifications/config")
def get_notification_config(_=Depends(_require_authed_local)):
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute(
            "SELECT key, value FROM metadata WHERE strategy_id='__system__' AND key LIKE 'notify_%'"
        ).fetchall()
    return {r["key"].replace("notify_", "", 1): r["value"] != "false" for r in rows}


class NotificationConfigRequest(RootModel[dict[str, bool]]):
    pass


@router.post("/notifications/config", status_code=201)
def set_notification_config(body: NotificationConfigRequest, _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        for event_type, enabled in body.root.items():
            db.execute(
                "INSERT INTO metadata (strategy_id, key, value, updated_at) VALUES ('__system__',?,?,?) "
                "ON CONFLICT(strategy_id, key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (f"notify_{event_type}", str(enabled).lower(), time.time())
            )
        db.commit()
    return {"status": "updated", "config": body.root}


@router.get("/notifications/feed")
def get_notification_feed(
    limit:  int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    status_filter: Optional[str] = Query(None, alias="status"),
    _=Depends(_require_authed_local),
):
    """
    Sprint 6 UI-002: Notification event feed for the Telegram screen.
    Returns recent notification_events (sent, pending, failed, skipped).
    """
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        if status_filter:
            rows = db.execute(
                "SELECT id, strategy_id, event_type, payload, created_at, sent_at, status "
                "FROM notification_events WHERE status=? ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (status_filter, limit, offset),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT id, strategy_id, event_type, payload, created_at, sent_at, status "
                "FROM notification_events ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
    result = []
    for r in rows:
        payload = {}
        try:
            payload = json.loads(r["payload"]) if r["payload"] else {}
        except Exception:
            payload = {"raw": r["payload"]}
        result.append({
            "id":          r["id"],
            "strategy_id": r["strategy_id"],
            "event_type":  r["event_type"],
            "payload":     payload,
            "created_at":  r["created_at"],
            "sent_at":     r["sent_at"],
            "status":      r["status"],
        })
    return result


# ─────────────────────────────────────────────────────────────────────────────
# Durable command bus (Sprint-6 PG-backed) + SQLite fallback
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/strategies/{sid}/commands")
def submit_command(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    body: dict,
    _: dict = Depends(_require_authed_local),
    _csrf=Depends(require_csrf_token),
):
    """
    Submit a durable command to a strategy via PostgreSQL.
    Fallback: NautilusUI SQLite command channel when PG is unavailable.
    Valid actions: PAUSE_ENTRIES, RESUME_ENTRIES, CLOSE_ALL, CLOSE_POSITION,
                   TRIGGER_CALIBRATION, RESET_CIRCUIT_BREAKER
    """
    from nui.manager import manager as _mgr

    _VALID_ACTIONS = {
        "PAUSE_ENTRIES", "RESUME_ENTRIES", "CLOSE_ALL",
        "CLOSE_POSITION", "TRIGGER_CALIBRATION", "RESET_CIRCUIT_BREAKER",
    }
    action  = body.get("action")
    payload = body.get("payload", {})

    if action not in _VALID_ACTIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid action '{action}'. Valid: {sorted(_VALID_ACTIONS)}",
        )

    def _runtime_command_from_action(action_name: str, raw_payload: dict) -> tuple[str, dict]:
        payload_copy = dict(raw_payload or {})
        mapping = {
            "PAUSE_ENTRIES": "pause",
            "RESUME_ENTRIES": "resume",
            "CLOSE_ALL": "force_exit",
            "CLOSE_POSITION": "force_exit",
            "TRIGGER_CALIBRATION": "trigger_calibration",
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

    def _mirror_to_runtime_bus(
        strategy_id: str,
        action_name: str,
        raw_payload: dict,
        *,
        issued_at: float,
        durable_command_id: int | None = None,
    ) -> dict:
        runtime_command, runtime_payload = _runtime_command_from_action(action_name, raw_payload)
        with _mgr.get_db() as db:
            exists = db.execute(
                "SELECT 1 FROM strategies WHERE id=?",
                (strategy_id,),
            ).fetchone()
            if not exists:
                raise HTTPException(status_code=404, detail=f"Strategy '{strategy_id}' not found")
            cursor = db.execute(
                """
                INSERT INTO nui_commands (strategy_id, command, payload, issued_at, status)
                VALUES (?, ?, ?, ?, 'pending')
                """,
                (strategy_id, runtime_command, json.dumps(runtime_payload), issued_at),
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
                _.get("sub", "web_ui"),
                "web_ui",
                strategy_id,
                action_name,
                json.dumps(raw_payload),
                "pending",
                detail=detail,
                command_id=durable_command_id or local_cmd_id,
            )
            db.commit()
        return {"local_command_id": local_cmd_id, "command": runtime_command}

    now = time.time()

    if _mgr._pg_conn is not None:
        try:
            with _mgr._pg_conn.connection() as pg_conn:
                with pg_conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO commands (strategy_id, action, payload, state)
                        VALUES (%s, %s, %s, 'PENDING')
                        RETURNING id
                        """,
                        (sid, action, psycopg2.extras.Json(payload)),
                    )
                    cmd_id = cur.fetchone()[0]
                pg_conn.commit()
            try:
                mirror = _mirror_to_runtime_bus(
                    sid,
                    action,
                    payload,
                    issued_at=now,
                    durable_command_id=cmd_id,
                )
            except Exception as mirror_exc:
                _mgr.log.error(
                    f"[CMD] Runtime mirror failed for durable command {cmd_id} "
                    f"({sid}/{action}): {mirror_exc}",
                )
                try:
                    with _mgr._pg_conn.connection() as pg_conn:
                        with pg_conn.cursor() as cur:
                            cur.execute(
                                """
                                UPDATE commands
                                   SET state='FAILED',
                                       processed_ts=now(),
                                       result_msg=%s
                                 WHERE id=%s
                                """,
                                (f"runtime_mirror_failed: {mirror_exc}", cmd_id),
                            )
                        pg_conn.commit()
                except Exception as update_exc:
                    _mgr.log.error(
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
        except Exception as exc:
            _mgr.log.error(f"[CMD] PG command insert failed for {sid}/{action}: {exc}")
            # Fall through to SQLite fallback

    # SQLite fallback — not durable across PG failures
    mirror = _mirror_to_runtime_bus(
        sid,
        action,
        payload,
        issued_at=now,
        durable_command_id=None,
    )
    return {"state": "PENDING", "durable": False, "runtime_mirror": mirror}


@router.get("/strategies/{sid}/commands")
def list_commands(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    limit: int = Query(20, ge=1, le=200),
    _=Depends(_require_authed_local),
):
    """Recent command history with execution state from PostgreSQL."""
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT id, action, payload, state, created_ts, processed_ts, result_msg
                    FROM commands
                    WHERE strategy_id = %s
                    ORDER BY created_ts DESC
                    LIMIT %s
                    """,
                    (sid, limit),
                )
                rows = cur.fetchall()
    except Exception as exc:
        _mgr.log.error(f"[CMD] list_commands query failed for {sid}: {exc}")
        raise HTTPException(status_code=500, detail="Commands query failed")

    result = []
    for r in rows:
        d = dict(r)
        for ts_key in ("created_ts", "processed_ts"):
            if d.get(ts_key) and hasattr(d[ts_key], "isoformat"):
                d[ts_key] = d[ts_key].isoformat()
        result.append(d)

    return {"strategy_id": sid, "commands": result}
