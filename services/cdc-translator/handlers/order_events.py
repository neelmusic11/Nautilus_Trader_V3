"""
Order event handler — projects NT-core OrderInitialized/Accepted/Filled/
Canceled/Rejected/Expired/Modified events into the canonical "order" and
"order_event" PG tables.

Topic shape: `events.order.<event_type>` (e.g. `events.order.filled`).

Payload shape (post msgpack/json decode) varies by event_type. Common
fields:
    order_id            : str  client_order_id
    venue_order_id      : str  optional, set on accept
    instrument_id       : str
    strategy_id         : str
    account_id          : str
    side                : str  BUY | SELL
    order_type          : str  MARKET | LIMIT | STOP_MARKET | ...
    quantity            : str  Decimal
    filled_qty          : str  optional, set on partial/full fill
    price               : str  optional, set on LIMIT
    time_in_force       : str  GTC | IOC | FOK | ...
    ts_event            : int  nanoseconds
    ts_init             : int  nanoseconds
    venue               : str

This handler is idempotent — every INSERT uses ON CONFLICT DO NOTHING /
ON CONFLICT DO UPDATE so the same event being re-delivered is a no-op.
"""
from __future__ import annotations

import logging

log = logging.getLogger("cdc.order")


def _event_type(topic: str) -> str:
    """`events.order.filled` → `filled`."""
    return topic.rsplit(".", 1)[-1]


def handle(topic: str, payload: dict, cur) -> None:
    et = _event_type(topic)
    order_id = payload.get("client_order_id") or payload.get("order_id")
    if not order_id:
        log.warning("[cdc.order] missing order_id on topic=%s", topic)
        return

    # Always log the raw event into "order_event" — fully audit-trail.
    cur.execute(
        """
        INSERT INTO "order_event" (
            id, order_id, event_type, ts_event, ts_init, payload
        ) VALUES (
            %(event_id)s, %(order_id)s, %(event_type)s,
            %(ts_event)s, %(ts_init)s, %(payload)s
        )
        ON CONFLICT (id) DO NOTHING
        """,
        {
            "event_id": payload.get("event_id") or f"{order_id}:{payload.get('ts_event', 0)}",
            "order_id": order_id,
            "event_type": et,
            "ts_event": payload.get("ts_event"),
            "ts_init": payload.get("ts_init"),
            "payload": _payload_blob(payload),
        },
    )

    # Then project the order's current state into "order".
    if et == "initialized":
        _on_initialized(order_id, payload, cur)
    elif et == "accepted":
        _on_accepted(order_id, payload, cur)
    elif et == "filled":
        _on_filled(order_id, payload, cur)
    elif et in ("canceled", "rejected", "expired"):
        _on_terminal(order_id, et, payload, cur)
    elif et == "modified":
        _on_modified(order_id, payload, cur)
    else:
        log.debug("[cdc.order] no state projection for et=%s", et)


def _on_initialized(order_id: str, p: dict, cur) -> None:
    cur.execute(
        """
        INSERT INTO "order" (
            client_order_id, instrument_id, strategy_id, account_id,
            side, order_type, quantity, price, time_in_force,
            status, ts_init, ts_last
        ) VALUES (
            %(client_order_id)s, %(instrument_id)s, %(strategy_id)s, %(account_id)s,
            %(side)s, %(order_type)s, %(quantity)s, %(price)s, %(time_in_force)s,
            'INITIALIZED', %(ts_init)s, %(ts_init)s
        )
        ON CONFLICT (client_order_id) DO NOTHING
        """,
        {
            "client_order_id": order_id,
            "instrument_id": p.get("instrument_id"),
            "strategy_id": p.get("strategy_id"),
            "account_id": p.get("account_id"),
            "side": p.get("side"),
            "order_type": p.get("order_type"),
            "quantity": p.get("quantity"),
            "price": p.get("price"),
            "time_in_force": p.get("time_in_force"),
            "ts_init": p.get("ts_init"),
        },
    )


def _on_accepted(order_id: str, p: dict, cur) -> None:
    cur.execute(
        """
        UPDATE "order"
           SET status = 'ACCEPTED',
               venue_order_id = COALESCE(%(venue_order_id)s, venue_order_id),
               ts_last = GREATEST(ts_last, %(ts_event)s)
         WHERE client_order_id = %(client_order_id)s
        """,
        {
            "client_order_id": order_id,
            "venue_order_id": p.get("venue_order_id"),
            "ts_event": p.get("ts_event"),
        },
    )


def _on_filled(order_id: str, p: dict, cur) -> None:
    # Update the order
    cur.execute(
        """
        UPDATE "order"
           SET status = CASE
                   WHEN COALESCE(%(filled_qty)s::numeric, 0) >= COALESCE(quantity::numeric, 0) THEN 'FILLED'
                   ELSE 'PARTIALLY_FILLED'
               END,
               filled_qty = %(filled_qty)s,
               avg_px = %(last_px)s,
               ts_last = GREATEST(ts_last, %(ts_event)s)
         WHERE client_order_id = %(client_order_id)s
        """,
        {
            "client_order_id": order_id,
            "filled_qty": p.get("filled_qty"),
            "last_px": p.get("last_px"),
            "ts_event": p.get("ts_event"),
        },
    )
    # And insert the trade row
    trade_id = p.get("trade_id") or p.get("execution_id")
    if trade_id:
        cur.execute(
            """
            INSERT INTO "trade" (
                trade_id, order_id, instrument_id, account_id,
                side, quantity, price, ts_event
            ) VALUES (
                %(trade_id)s, %(order_id)s, %(instrument_id)s, %(account_id)s,
                %(side)s, %(quantity)s, %(price)s, %(ts_event)s
            )
            ON CONFLICT (trade_id) DO NOTHING
            """,
            {
                "trade_id": trade_id,
                "order_id": order_id,
                "instrument_id": p.get("instrument_id"),
                "account_id": p.get("account_id"),
                "side": p.get("side"),
                "quantity": p.get("last_qty") or p.get("filled_qty"),
                "price": p.get("last_px"),
                "ts_event": p.get("ts_event"),
            },
        )


def _on_terminal(order_id: str, et: str, p: dict, cur) -> None:
    cur.execute(
        """
        UPDATE "order"
           SET status = %(status)s,
               ts_last = GREATEST(ts_last, %(ts_event)s)
         WHERE client_order_id = %(client_order_id)s
        """,
        {
            "client_order_id": order_id,
            "status": et.upper(),
            "ts_event": p.get("ts_event"),
        },
    )


def _on_modified(order_id: str, p: dict, cur) -> None:
    cur.execute(
        """
        UPDATE "order"
           SET quantity = COALESCE(%(quantity)s, quantity),
               price = COALESCE(%(price)s, price),
               ts_last = GREATEST(ts_last, %(ts_event)s)
         WHERE client_order_id = %(client_order_id)s
        """,
        {
            "client_order_id": order_id,
            "quantity": p.get("quantity"),
            "price": p.get("price"),
            "ts_event": p.get("ts_event"),
        },
    )


def _payload_blob(payload: dict) -> str:
    """Serialise the original event payload as JSON for the audit table.
    Handlers shouldn't trust this for state — it's purely for forensics."""
    import json
    try:
        return json.dumps(payload, default=str)
    except Exception:
        return "{}"
