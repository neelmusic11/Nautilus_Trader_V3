"""
pg_subscriber.py — Async PostgreSQL LISTEN subscriber for the telegram-relay.

Drop-in replacement for redis_subscriber.py. Listens on the PG
``nautilus_events`` channel via LISTEN/NOTIFY. Each notification payload
is a JSON envelope published by PgEventPublisher (INSERT into
strategy_events → trigger fires pg_notify).

The envelope schema is identical to the old Redis messages:
  {
    "strategy_id": "at_v11_ho_binance",
    "venue":       "BINANCE",
    "dry_run":     true,
    "event":       "TRADE_ENTRY",
    "ts":          1711363200.0,
    "data":        { ... }
  }

The ``on_event`` callback receives ``(event_type: str, merged_data: dict)``
— same contract as redis_subscriber.
"""
from __future__ import annotations

import asyncio
import json
import logging
import select
from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)

_CHANNEL = "nautilus_events"     # PG channel name (pg_notify target)
_RECONNECT_DELAY = 5.0          # seconds between reconnect attempts

# Strong refs to in-flight event-handler tasks — prevents premature GC.
_INFLIGHT: set[asyncio.Task] = set()


async def run_pg_subscriber(
    pg_dsn:    str,
    on_event:  Callable[[str, dict], Awaitable[None]],
) -> None:
    """
    Continuously LISTEN on ``nautilus_events`` and call on_event for each
    notification. Reconnects automatically on connection loss.
    Never returns unless cancelled.
    """
    loop = asyncio.get_running_loop()

    while True:
        conn = None
        try:
            import psycopg2
            import psycopg2.extensions

            log.info("[pg_sub] Connecting to PG for LISTEN...")
            conn = psycopg2.connect(pg_dsn, connect_timeout=5)
            conn.set_isolation_level(
                psycopg2.extensions.ISOLATION_LEVEL_AUTOCOMMIT
            )
            with conn.cursor() as cur:
                cur.execute(f"LISTEN {_CHANNEL}")
            log.info(f"[pg_sub] Listening on channel {_CHANNEL!r}")

            # Poll for notifications using select() so we don't block
            # the asyncio event loop. We run the blocking select in a
            # thread executor.
            while True:
                # Wait for data on the PG connection fd (up to 10s timeout
                # to allow periodic liveness checks).
                ready = await loop.run_in_executor(
                    None,
                    lambda: select.select([conn], [], [], 10.0),
                )
                if not ready[0]:
                    # Timeout — no notification. Connection still alive.
                    continue

                conn.poll()
                while conn.notifies:
                    notify = conn.notifies.pop(0)
                    _handle_raw(notify.payload, on_event)

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning(
                f"[pg_sub] Connection error ({type(exc).__name__}): {exc} "
                f"— retrying in {_RECONNECT_DELAY}s"
            )
            await asyncio.sleep(_RECONNECT_DELAY)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass


def _handle_raw(
    raw:      str,
    on_event: Callable[[str, dict], Awaitable[None]],
) -> None:
    """Parse one NOTIFY payload and schedule on_event.

    Logic is identical to redis_subscriber._handle_raw — same envelope
    validation, field merging, and task scheduling.
    """
    try:
        envelope = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        log.debug(f"[pg_sub] Bad JSON: {exc}  raw={raw!r:.200}")
        return

    if not isinstance(envelope, dict):
        log.debug("[pg_sub] Envelope is not a dict — skipping")
        return

    # Handle truncated payloads (oversized events that hit the 8KB limit).
    if envelope.get("truncated"):
        log.debug(
            f"[pg_sub] Truncated event id={envelope.get('id')} "
            f"type={envelope.get('event')} — skipping NOTIFY, "
            "consumer should query table for full payload"
        )
        return

    event_type = envelope.get("event") or envelope.get("type", "")
    if not isinstance(event_type, str) or not event_type:
        log.debug("[pg_sub] Missing or non-string 'event'/'type' field — skipping")
        return

    # NTI-071 validation (identical to redis_subscriber)
    sid = envelope.get("strategy_id", "")
    if sid and (not isinstance(sid, str) or len(sid) > 200):
        sid = str(sid)[:200]
        envelope["strategy_id"] = sid

    ts = envelope.get("ts")
    if ts is not None and not isinstance(ts, (int, float)):
        log.warning(f"[pg_sub] Non-numeric ts={ts!r} — discarding field")
        envelope.pop("ts")

    # Merge base envelope fields into data for formatters. NUIBridgeActor
    # publishes compact envelopes with top-level "type" and payload fields,
    # while legacy PgEventPublisher envelopes use "event" + nested "data".
    data = dict(envelope.get("data") or {})
    for key, value in envelope.items():
        if key in ("event", "type", "data", "truncated"):
            continue
        data.setdefault(key, value)

    # Schedule on_event on the running event loop.
    try:
        loop = asyncio.get_running_loop()
        task = loop.create_task(on_event(event_type, data))
        _INFLIGHT.add(task)
        task.add_done_callback(_INFLIGHT.discard)
    except RuntimeError:
        log.debug(f"[pg_sub] No running loop for event {event_type!r}")
