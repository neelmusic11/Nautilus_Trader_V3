"""System endpoints — fourth router in the A3.T1 (AUD-002, LD-5) carve.

Five small public endpoints, all under ``/api/v1``:

  GET /ping            — pong (no auth, no deps)
  GET /version         — API version constant
  GET /health          — public liveness probe (no auth; for Docker
                         HEALTHCHECK / load balancers / smoke tests)
  GET /healthz         — liveness + readiness; 200 only if
                         _db_change_broadcaster polled PG within 30s,
                         else 503
  GET /debug/msgbus    — MessageBus subscription diagnostic
                         (NAUTILUS_DEBUG=1 gated)

The first four are no-auth public endpoints — the authoritative
auth-gated subsystem health snapshot lives at ``/api/v1/admin/health``
(routers/admin.py).

Import topology (same pattern as routers/auth.py + admin.py + sse.py)
---------------------------------------------------------------------

Module load only imports stdlib + fastapi.  ``API_VER`` is a static
constant on manager.py, but accessing it via ``_mgr.API_VER`` (late
lookup) keeps the import surface consistent with the other routers
and means a future bump to ``API_VER`` requires only one edit (in
manager.py) — no router rebuild.  ``_last_pg_poll_ok_ts`` and
``_pg_conn`` are lifespan-managed so ``_mgr.X`` lookup is mandatory
(direct import would freeze the initial ``0.0`` / ``None``).
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from nui.manager._http_errors import http_error

router = APIRouter(prefix="/api/v1", tags=["system"])


@router.get("/ping")
def ping():
    return {"status": "pong"}


@router.get("/version")
def version():
    from nui.manager import manager as _mgr
    return {"version": _mgr.API_VER}


@router.get("/health")
def health():
    """Public liveness probe (no auth). Used by:
      * Docker HEALTHCHECK
      * External monitors / load balancers
      * Smoke tests

    Authoritative subsystem health snapshot is at /api/v1/admin/health
    (auth-gated, returns per-subsystem detail).
    """
    from nui.manager import manager as _mgr
    return {
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": _mgr.API_VER,
    }


@router.get("/healthz")
def healthz():
    """No-auth liveness + readiness probe. Used by Docker HEALTHCHECK.
    Returns 200 only when _db_change_broadcaster successfully polled PG
    within the last 30 seconds. Returns 503 when PG is unreachable or
    the broadcaster has stalled.
    """
    from nui.manager import manager as _mgr
    age = time.time() - _mgr._last_pg_poll_ok_ts
    if age >= 30:
        raise HTTPException(
            status_code=503,
            detail={"ok": False, "pg_poll_age_s": round(age, 1)},
        )
    return {"ok": True, "pg_poll_age_s": round(age, 1)}


@router.get("/debug/msgbus")
def debug_msgbus():
    """AL-P3-MSGBUS-001: MessageBus subscription diagnostic.

    Returns the latest MSGBUS_DIAGNOSTIC payload published by each strategy's
    NUIBridgeActor (via pg_notify → PG events table). Gated on NAUTILUS_DEBUG=1.
    Strategies publish a snapshot on demand by calling get_msgbus_snapshot().
    """
    from nui.manager import manager as _mgr

    if not os.environ.get("NAUTILUS_DEBUG"):
        raise HTTPException(status_code=404, detail="Not found")
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PG unavailable")
    try:
        # PR_STACK_REVIEW_2026_05_28 finding #23 (P2): _pg_conn is a
        # ConnectionPool manager — `.cursor()` only exists on a real
        # psycopg2 connection. Acquire via `.connection()` first (the
        # context-manager API returns the connection from the pool +
        # auto-releases on exit), then open a cursor on it. Without
        # this fix the endpoint raises AttributeError under
        # NAUTILUS_DEBUG=1 (the only path that ever calls it).
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT DISTINCT ON (payload->>'strategy_id')
                        payload->>'strategy_id' AS strategy_id,
                        payload,
                        created_at
                    FROM events
                    WHERE event_type = 'MSGBUS_DIAGNOSTIC'
                    ORDER BY payload->>'strategy_id', created_at DESC
                    """,
                )
                rows = cur.fetchall()
        return {
            "strategies": [
                {
                    "strategy_id": r[0],
                    "snapshot": r[1] if isinstance(r[1], dict) else json.loads(r[1] or "{}"),
                    "as_of": str(r[2]),
                }
                for r in rows
            ]
        }
    except Exception as exc:
        raise http_error(500, "msgbus diagnostic query failed", exc, log=_mgr.log)
