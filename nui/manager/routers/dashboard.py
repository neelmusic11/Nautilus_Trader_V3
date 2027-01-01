"""Dashboard router — A3.T1.7+ chunk 3 carve (AUD-002, LD-5).

Owns:
  * ``GET /``                         — HTML shell
  * ``GET /api/v1/dashboard/overview`` — strategy summary
  * ``GET /api/v4/dashboard``          — scoped read-only projection

The first two endpoints were previously colocated in manager.py.

Per canonical plan §4.4.1 (manager.py ≤ 800 LoC target).

Late-binding pattern: all heavy lookups go through
``from nui.manager import manager as _mgr`` inside handler bodies.
"""

from __future__ import annotations

import time
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials

from nui.manager.auth import security, _SESSION_COOKIE
from nui.manager.v4_dashboard import reader_projection, dashboard_unavailable

# Two routers: one for the V1 JSON API + one for root HTML and V4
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


@root_router.get("/api/v4/dashboard")
def v4_dashboard(
    request: Request, response: Response, session: dict = Depends(_require_authed_local),
):
    """The server-owned reader must select only evidence visible to this subject."""
    subject = session.get("sub")
    scopes = session.get("scopes")
    if (
        not isinstance(subject, str) or not subject.strip()
        or not isinstance(scopes, list)
        or not all(isinstance(scope, str) for scope in scopes)
        or "dashboard:read" not in scopes
    ):
        raise HTTPException(status_code=403, detail="Dashboard access denied")

    response.headers["Cache-Control"] = "no-store"
    reader = getattr(request.app.state, "v4_dashboard_reader", None)
    if reader is None:
        return dashboard_unavailable("unknown")
    try:
        evidence = reader(subject)
    except PermissionError:
        raise HTTPException(status_code=403, detail="Dashboard access denied") from None
    except Exception:
        return dashboard_unavailable("error")
    return reader_projection(evidence, subject, now_ms=time.time_ns() // 1_000_000)


@root_router.get("/", response_class=HTMLResponse)
def dashboard():
    from nui.manager import manager as _mgr
    return HTMLResponse(
        _mgr._get_dashboard_html(),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )
