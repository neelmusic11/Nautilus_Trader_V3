"""SSE endpoint — third router in the A3.T1 (AUD-002, LD-5) carve.

One endpoint:

  GET /api/v1/events  — Server-Sent Events stream (authenticated via the
                        HttpOnly session cookie set at /api/v1/token/login).
                        Optional ``?strategy=<sid>`` filters server-side.

Why the SSE infrastructure stays in manager.py
----------------------------------------------

``_broadcast_sse`` is called from ~10 sites across manager.py background
threads (heartbeat monitor, db-change broadcaster, kill-switch handler) and
from external modules (``upnl_stream`` workers that take the broadcast
callable as dependency injection).  ``sse_generator`` reads the same
``_sse_queues`` / ``_sse_lock`` / ``_sse_replay_buffer`` / ``_sse_metrics``
state that ``_broadcast_sse`` writes, and that state must live in a single
module so the lifespan startup can take ``_event_loop = asyncio.get_running_loop()``
once and stamp it onto the SSE side without a layer of indirection.

The router therefore carves only the **API surface** (the FastAPI handler);
the generator + broadcast helpers + state remain colocated in manager.py
where every caller already imports them.  This matches the small-PR rule
(LD-31) — moving the SSE state would also pull six background-thread call
sites into the diff.  When B+ ships per-strategy SSE topics (plan §4.6),
that's the right moment to extract a dedicated ``sse_state`` module.

Import topology (same pattern as routers/auth.py + routers/admin.py)
--------------------------------------------------------------------

Module load only imports stdlib + fastapi + ``nui.manager.auth``.
Cross-references to manager.py (``sse_generator``) go through
``_mgr.X`` lookup inside the handler body — live attribute lookup at
request time, picks up lifespan-managed state.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Cookie, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from nui.manager.auth import (
    _SESSION_COOKIE,
    verify_token,
)

router = APIRouter(prefix="/api/v1", tags=["sse"])


@router.get("/events")
async def sse_stream(
    request: Request,
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
    strategy: Optional[str] = Query(default=None, description="Filter events to a single strategy_id"),
):
    """
    Server-Sent Events. Authenticated via HttpOnly session cookie only.

    The browser sends the cookie set at /api/v1/token/login automatically on
    same-origin EventSource connections — the token never appears in the URL,
    server logs, or JavaScript.

    W4-004: Optional ``?strategy=<sid>`` query parameter filters events
    server-side so the client only receives events for the given strategy.
    Omit the parameter to receive all events (backward compatible).
    """
    from nui.manager import manager as _mgr

    if not session_token:
        raise HTTPException(401, "No authentication — session cookie required")
    verify_token(session_token, "access")

    return StreamingResponse(
        _mgr.sse_generator(request, strategy_filter=strategy),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
