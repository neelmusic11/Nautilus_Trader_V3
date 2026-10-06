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
  (T-P2-08: the GET history route was removed with the legacy `commands` table.)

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
from datetime import datetime, timezone  # T-P2-05: timestamptz (pair_locks.created_at + metadata.updated_at)
from typing import Annotated, Optional

from fastapi import APIRouter, Body, Cookie, Depends, HTTPException, Path as FPath, Query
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
    enqueue_command,
    enqueue_durable_command,
)

router = APIRouter(prefix="/api/v1", tags=["strategies-mutating"])

_REACTIVATION_DURABLE_ACTIONS = frozenset({"RESUME_ENTRIES", "RESET_CIRCUIT_BREAKER"})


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
        raise HTTPException(404, "Strategy not found")
    return sid


# ─────────────────────────────────────────────────────────────────────────────
# Lifecycle commands (via command bus)
# ─────────────────────────────────────────────────────────────────────────────

def _require_terminal_latch_reset(sid: str) -> None:
    """Permit start/resume only after the explicit terminal-latch reset.

    Absence is the compatible pre-latch NOT_KILLED state. Any database error,
    malformed row, or non-NOT_KILLED latch is fail-closed: only the authenticated
    `/admin/kill_switch/reset` endpoint can move a KILLED row to NOT_KILLED.
    """
    from nui.manager import manager as _mgr
    try:
        with _mgr.get_db() as db:
            row = db.execute(
                "SELECT state, version FROM strategy_terminal_kill_latch WHERE strategy_id=?",
                (sid,),
            ).fetchone()
    except Exception as exc:
        raise HTTPException(503, "terminal kill state unavailable; start/resume blocked") from exc
    if row is None:
        return
    state = str(row["state"] if hasattr(row, "keys") else row[0]).strip()
    version = row["version"] if hasattr(row, "keys") else row[1]
    if state != "NOT_KILLED" or not isinstance(version, int) or isinstance(version, bool) or version <= 0:
        raise HTTPException(409, "terminal KILLED/UNKNOWN state; explicit kill-switch reset required")

@router.post("/strategies/{sid}/start")
def start_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    _require_terminal_latch_reset(sid)
    return _queue_command(sid, "start", {}, require_terminal_latch_reset=True)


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
    _require_terminal_latch_reset(sid)
    return _queue_command(sid, "resume", {}, require_terminal_latch_reset=True)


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
    return _queue_command(sid, "reset_halt", {}, require_terminal_latch_reset=True)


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
def kill_switch_atomic(
    body: dict = Body(default=None),
    _: dict = Depends(_require_authed_local),
    _csrf=Depends(require_csrf_token),
):
    """Fleet-wide atomic kill switch — O(1) at any fleet size, graceful-partial.

    Mode (request body ``{"mode": ...}``, default ``"halt"``):

      * ``halt``      — set every strategy to **HALTED** (block all trading;
                        open positions stay, protected by their working stops).
                        No flatten. (Backward-compatible default — a body-less
                        POST behaves exactly as before.)
      * ``halt_flat`` — **M-CL5.** Set every strategy to **REDUCING** then enqueue
                        **CLOSE_ALL** per strategy to market-close all open positions
                        via the force_exit lifecycle. REDUCING (not HALTED) is
                        deliberate: a HALTED RiskEngine DENIES every order submission
                        incl. the reduce-only close (``engine.pyx`` ``_execution_gateway``),
                        so the close must run under REDUCING (blocks new entries,
                        allows reduce-only). Ends in REDUCING; once every strategy is
                        flat the operator issues a plain Halt to reach HALTED (see
                        ``next_step`` in the response).

    Prior to M-CL5 the endpoint took no body, so the frontend ``mode="halt_flat"``
    ("Flat now") was silently dropped and the kill switch NEVER flattened positions.

    Reads the strategy list from the DB (not a stale client array). Graceful-partial:
    block/flatten as many strategies as possible and report any that failed — better
    for a kill switch than rolling the whole fleet back because one row failed.
    """
    from nui.manager import manager as _mgr
    actor = _.get("sub", "web_ui")
    mode = str((body or {}).get("mode", "halt") or "halt").strip().lower()
    if mode not in ("halt", "halt_flat"):
        mode = "halt"  # fail-safe: an unknown mode NEVER flattens
    flat = mode == "halt_flat"
    # halt_flat blocks new entries via REDUCING so the reduce-only closes are allowed;
    # plain halt uses HALTED (denies everything; positions stay protected by stops).
    entry_state = "REDUCING" if flat else "HALTED"

    with _mgr.get_db() as db:
        sids = [r["id"] for r in db.execute("SELECT id FROM strategies").fetchall() if r["id"]]
    if not sids:
        return {"mode": mode, "halted": [], "halted_count": 0, "count": 0,
                "warning": "no_strategies_registered"}

    halted: list = []          # entry-block (REDUCING for halt_flat, HALTED for halt) landed
    failed: list = []          # entry-block enqueue failed
    flattened: list = []       # CLOSE_ALL enqueued (halt_flat only)
    flatten_failed: list = []  # CLOSE_ALL enqueue failed (halt_flat only)
    for sid in sids:
        # Phase 1 — block new entries.
        try:
            enqueue_command(sid, "set_risk_state", {"state": entry_state}, source="web_ui", actor=actor)
            halted.append(sid)
        except Exception as exc:  # noqa: BLE001 — block as many as possible; report the rest
            _mgr.log.error(f"[kill_switch] enqueue {entry_state} failed for {sid}: {exc}")
            failed.append(sid)
            continue  # do NOT flatten a strategy whose entries we couldn't even block
        # Phase 2 — flatten (halt_flat only). CLOSE_ALL → force_exit lifecycle
        # (reduce-only market closes), allowed under REDUCING. `ensure_reducible`
        # tells the force_exit dispatch to move a still-HALTED strategy to REDUCING on
        # the submitting thread right before the close (closes the cross-consumer race
        # vs the Phase-1 set_risk_state above). This flag is ONLY set on the
        # kill-switch path — a regular operator force_exit must NEVER un-HALT a strategy
        # (e.g. one halted by the autonomous drawdown breaker); its close stays denied
        # under HALTED as before.
        if flat:
            try:
                enqueue_durable_command(
                    sid, "CLOSE_ALL", {"ordertype": "market"},
                    actor_sub=actor, ensure_reducible=True,
                )
                flattened.append(sid)
            except Exception as exc:  # noqa: BLE001
                _mgr.log.error(f"[kill_switch] enqueue CLOSE_ALL failed for {sid}: {exc}")
                flatten_failed.append(sid)

    # Aggregate kill_switch audit row (the per-strategy set_risk_state / CLOSE_ALL
    # rows are audited individually by the ingress).
    audit_result = "success" if not (failed or flatten_failed) else "partial"
    try:
        with _mgr.get_db() as db:
            _write_audit_log(
                db, time.time(), actor, "web_ui", None, "kill_switch",
                json.dumps({
                    "mode": mode, "entry_state": entry_state,
                    "blocked": halted, "block_failed": failed,
                    "flattened": flattened, "flatten_failed": flatten_failed,
                    "count": len(halted),
                }),
                audit_result,
            )
            db.commit()
    except Exception as exc:  # noqa: BLE001 — audit is best-effort; the commands already landed
        _mgr.log.error(f"[kill_switch] aggregate audit write failed: {exc}")
    _mgr._broadcast_sse("kill_switch_ack", {
        "mode": mode, "halted": halted, "failed": failed,
        "flattened": flattened, "flatten_failed": flatten_failed, "count": len(halted),
    })

    result = {
        "mode": mode,
        "halted": halted,
        "halted_count": len(halted),
        "count": len(halted),  # back-compat
    }
    if failed:
        result["failed"] = failed
    if flat:
        result["entry_state"] = "REDUCING"
        result["flattened"] = flattened
        if flatten_failed:
            result["flatten_failed"] = flatten_failed
        result["next_step"] = (
            "Positions are market-closing and new entries are blocked (REDUCING). "
            "Once every strategy is flat, issue Halt to move them to HALTED."
        )
    return result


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
            # T-P2-05: timestamptz (pair_locks.created_at); locked_until stays as-is
            (sid, pair, body.until, body.reason, body.side, datetime.now(timezone.utc))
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
    except ImportError:  # OK: import-tolerance:optional-dep — psutil is optional in stripped-down container builds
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
                # T-P2-05: timestamptz (metadata.updated_at)
                (f"notify_{event_type}", str(enabled).lower(), datetime.now(timezone.utc))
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
        # T-P2-05: notification_events.created_at/sent_at are timestamptz
        # post-migration 005 → datetime; launder to float epoch seconds to keep the
        # numeric JSON contract the v3 UI notif feed expects (nt_data.js _num()).
        _ca = r["created_at"]
        _sa = r["sent_at"]
        result.append({
            "id":          r["id"],
            "strategy_id": r["strategy_id"],
            "event_type":  r["event_type"],
            "payload":     payload,
            "created_at":  _ca.timestamp() if hasattr(_ca, "timestamp") else _ca,
            "sent_at":     _sa.timestamp() if hasattr(_sa, "timestamp") else _sa,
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
    Submit a durable command to a strategy via PostgreSQL `nui_commands`.

    Post-A3.T5-β (PR_STACK_REVIEW_2026_05_28 finding #29 closure):
    `nui_commands` is the canonical durable bus. If PG is unavailable
    the endpoint fails loudly with 503 — there's no longer a silent
    SQLite-fallback path. The stale "Fallback: NautilusUI SQLite
    command channel when PG is unavailable" line was removed because
    it advertised behavior that the β migration retired.

    Valid actions: PAUSE_ENTRIES, RESUME_ENTRIES, CLOSE_ALL, CLOSE_POSITION,
                   TRIGGER_CALIBRATION, RESET_CIRCUIT_BREAKER

    A3.T2.0b: enqueue logic lives in nui/manager/commands.py
    (``enqueue_durable_command``) so routers/trades.py::force_exit can call
    it without the prior inter-router import.
    """
    from nui.manager import manager as _mgr
    action = body.get("action")
    return enqueue_durable_command(
        sid=sid,
        action=action,
        payload=body.get("payload", {}),
        actor_sub=_.get("sub", "web_ui"),
        pg_conn=_mgr._pg_conn,
        require_terminal_latch_reset=action in _REACTIVATION_DURABLE_ACTIONS,
    )


# T-P2-08: the GET /strategies/{sid}/commands history route was DELETED. It read
# the legacy `commands` table (0 rows, no writer — always returned an empty list),
# had no live UI consumer (the v3 CommandsTab issues actions; the DP-30 panel reads
# /admin/command_metrics over nui_commands), and is dropped in migration 009. The
# durable command bus is nui_commands; command status/history is served by
# /admin/command_metrics and /commands/stuck. Removing the dead route rather than
# repointing it keeps zero auth-exposed, untested, zero-consumer surface.
