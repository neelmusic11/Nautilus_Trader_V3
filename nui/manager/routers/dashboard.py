"""Dashboard router — A3.T1.7+ chunk 3 carve (AUD-002, LD-5).

Owns:
  * ``GET /``                         — HTML shell
  * ``GET /api/v1/dashboard/overview`` — strategy summary

Both endpoints previously colocated in manager.py.

Per canonical plan §4.4.1 (manager.py ≤ 800 LoC target).

Late-binding pattern: all heavy lookups go through
``from nui.manager import manager as _mgr`` inside handler bodies.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Cookie, Depends
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials

from nui.manager.auth import security, _SESSION_COOKIE

# Two routers: one for the prefixed JSON API + one for the root HTML
# (FastAPI requires the root route to be on a router with prefix="").
api_router = APIRouter(prefix="/api/v1", tags=["dashboard"])
root_router = APIRouter(tags=["dashboard"])


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    from nui.manager import manager as _mgr
    return _mgr._require_authed(credentials=credentials, session_token=session_token)


@api_router.get("/dashboard/overview")
def dashboard_overview(_=Depends(_require_authed_local)):
    """
    Summary of all registered strategies: state, open positions, 30-day realized
    P&L, regime state, last heartbeat.
    NOTE: pnl_30d is REALIZED P&L only (paired FIFO fills).
    Unrealized P&L of open positions is NOT included — the response contains
    pnl_30d_note to make this explicit.
    """
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute(
            "SELECT id, display_name, status, last_heartbeat, mode FROM strategies"
        ).fetchall()

    result = []
    for row in rows:
        sid           = row["id"]
        pnl_30d       = 0.0
        pnl_today     = 0.0
        n_positions   = 0

        if _mgr._pg_conn is not None:
            try:
                with _mgr._pg_conn.connection() as pg_conn:
                    pnl_30d = _mgr._fetch_realized_pnl_30d(pg_conn, sid)
                    pnl_today = _mgr._fetch_realized_pnl_today(pg_conn, sid)
                    n_positions = len(_mgr.pg_trades.fetch_open_trades(sid))
            except Exception as exc:
                _mgr.log.warning(f"[OVERVIEW] PG query failed for {sid}: {exc}")

        result.append({
            "strategy_id":    sid,
            "display_name":   row["display_name"] or sid,
            "status":         row["status"],
            "mode":           row["mode"],
            "n_positions":    n_positions,
            "pnl_realized_today": pnl_today,
            "pnl_today":      pnl_today,
            "pnl_30d":        pnl_30d,
            "pnl_30d_note":   "realized only — unrealized P&L of open positions not included",
            # T-P2-05: last_heartbeat is timestamptz post-migration 005 → datetime;
            # launder to float epoch SECONDS to preserve the numeric JSON contract the
            # v3 UI expects (nt_data.js does `last_heartbeat * 1000`).
            "last_heartbeat": (
                row["last_heartbeat"].timestamp()
                if hasattr(row["last_heartbeat"], "timestamp")
                else row["last_heartbeat"]
            ),
        })

    return {"strategies": result}


@root_router.get("/", response_class=HTMLResponse)
def dashboard():
    from nui.manager import manager as _mgr
    return HTMLResponse(
        _mgr._get_dashboard_html(),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )
