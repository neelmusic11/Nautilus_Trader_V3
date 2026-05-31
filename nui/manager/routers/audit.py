"""Audit router — A3.T1.7+ chunk 2 carve (AUD-002, LD-5).

Owns the single ``GET /api/v1/audit`` endpoint previously colocated in
``manager.py``.

Per canonical plan §4.4.1 (manager.py ≤ 800 LoC target).

Import topology mirrors routers/reports.py:
  * Module load imports stdlib + fastapi + ``nui.manager.auth``.
  * Manager-side helpers (``get_db``) accessed via inline
    ``from nui.manager import manager as _mgr`` inside handler bodies.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Query
from fastapi.security import HTTPAuthorizationCredentials

from nui.manager.auth import security, _SESSION_COOKIE

router = APIRouter(prefix="/api/v1", tags=["audit"])


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    from nui.manager import manager as _mgr
    return _mgr._require_authed(credentials=credentials, session_token=session_token)


@router.get("/audit")
def get_audit_log(
    limit:  int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    source: Optional[str] = None,
    strategy_id: Optional[str] = None,
    _=Depends(_require_authed_local),
):
    """
    Query the unified audit log. Filters: source (telegram|web_ui|system|strategy),
    strategy_id. Returns most recent entries first.
    """
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        sql = "SELECT * FROM nui_audit_log WHERE 1=1"
        params = []
        if source:
            sql += " AND source = ?"
            params.append(source)
        if strategy_id:
            sql += " AND strategy_id = ?"
            params.append(strategy_id)
        sql += " ORDER BY ts DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        rows = db.execute(sql, params).fetchall()
    return [dict(r) for r in rows]
