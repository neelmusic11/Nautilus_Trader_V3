"""SSE infrastructure — A3.T1.7+ helper extraction (post-chunks-2-5).

Owns the SSE state (queues, metrics, registry, replay buffer) plus the
``_broadcast_sse`` thread-safe broadcaster and the ``sse_generator``
asynchronous handler. Imported by:

  * ``manager.py`` — lifespan() assigns ``_event_loop`` here at boot,
    then re-exports the public symbols (``_broadcast_sse``,
    ``sse_generator``, ``_sse_registry``, ``_sse_metrics``, ...) so
    routers using ``_mgr.X`` late-binding keep working.
  * ``routers/sse.py`` — wraps ``sse_generator`` in a StreamingResponse.
  * ``background.py`` — sync threads call ``_mgr._broadcast_sse``.

Per plan §4.4.1 + LD-31. The previous in-manager.py placement was
documented as deferred until B+ ships per-strategy SSE topics; the
A3.T1.7+ helper-extraction pass landed it earlier because all the
background-thread call sites had already moved to background.py via
late-binding, removing the original blocker.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import threading
import time
from collections import deque
from decimal import Decimal
from typing import AsyncGenerator, Optional


def _sse_json_default(o):
    """json.dumps default= for the SSE sinks. T-P2-04: after migration 004 the
    equity_snapshots money columns are NUMERIC → psycopg2 returns Decimal, which stdlib
    json.dumps cannot serialize (it would raise TypeError out of the live generator and
    kill the client's entire event stream). Coerce Decimal→float here so every broadcast
    payload is serializable regardless of its DB column types. A non-finite Decimal
    (NaN/±Inf) becomes null rather than the non-standard `NaN`/`Infinity` JSON tokens that
    strict EventSource clients reject (R2 L-1 hardening; not reachable in practice — NUMERIC
    rejects Infinity and report_equity refuses non-finite writes — but belt-and-suspenders)."""
    if isinstance(o, Decimal):
        f = float(o)
        return f if math.isfinite(f) else None
    raise TypeError(f"Object of type {type(o).__name__} is not JSON serializable")

from fastapi import Request

log = logging.getLogger("nautilus_ui")

# ─────────────────────────────────────────────────────────────────────────────
# Module-level SSE state. ``_event_loop`` is assigned by lifespan() in
# manager.py once the event loop is running.
# ─────────────────────────────────────────────────────────────────────────────

_event_loop: asyncio.AbstractEventLoop | None = None
_sse_queues: list[tuple[asyncio.Queue, asyncio.Queue]] = []  # (critical_q, bulk_q) per subscriber
_sse_lock = threading.Lock()

CRITICAL_SSE_EVENTS = frozenset({
    "kill_switch_ack", "force_exit_ack", "halt_ack",
    "risk_state", "recon_alert",
})

# NT-AUDIT-P2-001 — SSE counters. Increments happen inside `_put`, which
# runs on the event loop (single-threaded), so writes are race-free.
_sse_metrics = {
    "broadcasts_total":            0,
    "queue_drops_total":           0,
    "subscribers_dropped_total":   0,
}

# DP-36: SSE client registry — populated/cleared by sse_generator.
_sse_registry: dict = {"clients": [], "topics": {}}
_sse_registry_lock = threading.Lock()

# DP-37: monotonic event counter + bounded replay buffer for reconnect.
_sse_event_counter: int = 0
_sse_replay_buffer: deque = deque(maxlen=200)
_SSE_RETRY_MS: int = 3000


def set_event_loop(loop: asyncio.AbstractEventLoop) -> None:
    """Called from manager.lifespan() once the event loop is running.

    Kept as a setter (not a direct module-attr write at the caller) so
    the assignment site is greppable and the global-write convention is
    explicit.
    """
    global _event_loop
    _event_loop = loop


def _broadcast_sse(event_type: str, payload: dict) -> None:
    """Thread-safe. Called from sync background threads."""
    if _event_loop is None:
        return
    msg = {"type": event_type, "payload": payload, "ts": time.time()}

    def _put():
        # DP-37: stamp a monotonic event ID and snapshot to replay buffer
        # before touching queues (single writer on event loop — no mutex needed).
        global _sse_event_counter
        _sse_event_counter += 1
        msg["eid"] = _sse_event_counter
        _sse_replay_buffer.append(dict(msg))
        with _sse_lock:
            for (crit_q, bulk_q) in list(_sse_queues):
                if msg.get("type") in CRITICAL_SSE_EVENTS:
                    try:
                        crit_q.put_nowait(msg)
                        _sse_metrics["broadcasts_total"] += 1
                    except asyncio.QueueFull:
                        log.error(f"[SSE] CRITICAL queue full — event {msg.get('type')} may be lost")
                        _sse_metrics["queue_drops_total"] += 1
                else:
                    try:
                        bulk_q.put_nowait(msg)
                        _sse_metrics["broadcasts_total"] += 1
                    except asyncio.QueueFull:
                        try:
                            bulk_q.get_nowait()
                            _sse_metrics["queue_drops_total"] += 1
                        except asyncio.QueueEmpty:
                            pass
                        try:
                            bulk_q.put_nowait(msg)
                        except asyncio.QueueFull:
                            pass

    _event_loop.call_soon_threadsafe(_put)


async def sse_generator(
    request: Request,
    strategy_filter: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    # Cookie auth is verified in sse_stream before this generator is called.
    # DP-03: two-queue architecture — critical events use a small priority
    # queue (maxsize=50); bulk events use a large drop-oldest queue (maxsize=500).
    # DP-36: register each client in _sse_registry for admin monitoring.
    # DP-37: send retry directive + replay missed events via Last-Event-ID header.
    crit_q: asyncio.Queue = asyncio.Queue(maxsize=50)
    bulk_q: asyncio.Queue = asyncio.Queue(maxsize=500)
    client_id = f"{int(time.time() * 1000)}-{id(crit_q)}"
    client_info: dict = {
        "id":           client_id,
        "ip":           (request.client.host if request.client else ""),
        "ua":           request.headers.get("user-agent", "")[:120],
        "connected_at": time.time(),
        "sent":         0,
    }
    with _sse_lock:
        _sse_queues.append((crit_q, bulk_q))
    with _sse_registry_lock:
        _sse_registry["clients"].append(client_info)
    # DP-37: snapshot replay buffer BEFORE the first yield so that events
    # broadcast while the retry frame is in flight cannot be both replayed
    # AND delivered via the queue (duplicate-delivery race — audit Q3).
    _replay_snapshot = list(_sse_replay_buffer)
    try:
        yield f"retry: {_SSE_RETRY_MS}\n\n"

        last_eid_hdr = request.headers.get("last-event-id", "").strip()
        if last_eid_hdr:
            try:
                last_eid = int(last_eid_hdr)
                for m in _replay_snapshot:
                    if m.get("eid", 0) <= last_eid:
                        continue
                    if strategy_filter:
                        pl = m.get("payload", {})
                        msid = pl.get("strategy_id") or pl.get("id")
                        if msid and msid != strategy_filter:
                            continue
                    eid = m.get("eid", 0)
                    event_type = str(m.get("type") or "message")
                    data_obj = m.get("payload", m)
                    client_info["sent"] += 1
                    yield f"id: {eid}\nevent: {event_type}\ndata: {json.dumps(data_obj, default=_sse_json_default)}\n\n"
            except (ValueError, TypeError):
                pass

        while True:
            if await request.is_disconnected():
                break
            msg = None
            try:
                msg = crit_q.get_nowait()
            except asyncio.QueueEmpty:
                pass
            if msg is None:
                try:
                    msg = await asyncio.wait_for(bulk_q.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    try:
                        msg = crit_q.get_nowait()
                    except asyncio.QueueEmpty:
                        yield ": keepalive\n\n"
                        continue
            if msg is None:
                yield ": keepalive\n\n"
                continue
            if strategy_filter:
                payload = msg.get("payload", {})
                sid = payload.get("strategy_id") or payload.get("id")
                if sid and sid != strategy_filter:
                    continue
            eid = msg.get("eid", 0)
            event_type = str(msg.get("type") or "message")
            data_obj = msg.get("payload", msg)
            client_info["sent"] += 1
            yield f"id: {eid}\nevent: {event_type}\ndata: {json.dumps(data_obj, default=_sse_json_default)}\n\n"
    finally:
        with _sse_lock:
            _sse_queues[:] = [(c, b) for (c, b) in _sse_queues if c is not crit_q]
        with _sse_registry_lock:
            _sse_registry["clients"][:] = [
                c for c in _sse_registry["clients"] if c.get("id") != client_id
            ]
