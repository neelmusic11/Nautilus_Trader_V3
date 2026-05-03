"""
Position event handler — projects NT-core PositionOpened/Changed/Closed
events into the canonical "position" PG table.

Topic shape: `events.position.<event_type>`.

Common payload fields (post-decode):
    position_id   : str  NT-core PositionId
    trader_id     : str
    strategy_id   : str
    instrument_id : str
    account_id    : str
    side          : str  LONG | SHORT | FLAT
    quantity      : str  Decimal
    avg_px_open   : str  Decimal
    avg_px_close  : str  Decimal (optional, set on close)
    realized_pnl  : str  Decimal (optional, set on close)
    ts_event      : int  nanoseconds
    ts_opened     : int  optional
    ts_closed     : int  optional
"""
from __future__ import annotations

import logging

log = logging.getLogger("cdc.position")


def _event_type(topic: str) -> str:
    return topic.rsplit(".", 1)[-1]


def handle(topic: str, payload: dict, cur) -> None:
    et = _event_type(topic)
    position_id = payload.get("position_id")
    if not position_id:
        log.warning("[cdc.position] missing position_id on topic=%s", topic)
        return

    if et == "opened":
        cur.execute(
            """
            INSERT INTO "position" (
                id, trader_id, strategy_id, instrument_id, account_id,
                side, quantity, avg_px_open,
                ts_init, ts_opened
            ) VALUES (
                %(id)s, %(trader_id)s, %(strategy_id)s, %(instrument_id)s, %(account_id)s,
                %(side)s, %(quantity)s, %(avg_px_open)s,
                %(ts_event)s, %(ts_event)s
            )
            ON CONFLICT (id) DO NOTHING
            """,
            {
                "id": position_id,
                "trader_id": payload.get("trader_id"),
                "strategy_id": payload.get("strategy_id"),
                "instrument_id": payload.get("instrument_id"),
                "account_id": payload.get("account_id"),
                "side": payload.get("side"),
                "quantity": payload.get("quantity"),
                "avg_px_open": payload.get("avg_px_open"),
                "ts_event": payload.get("ts_event"),
            },
        )
    elif et == "changed":
        cur.execute(
            """
            UPDATE "position"
               SET quantity = %(quantity)s,
                   avg_px_open = COALESCE(%(avg_px_open)s, avg_px_open),
                   ts_event = GREATEST(COALESCE(ts_event, 0), %(ts_event)s)
             WHERE id = %(id)s
            """,
            {
                "id": position_id,
                "quantity": payload.get("quantity"),
                "avg_px_open": payload.get("avg_px_open"),
                "ts_event": payload.get("ts_event"),
            },
        )
    elif et == "closed":
        cur.execute(
            """
            UPDATE "position"
               SET ts_closed = %(ts_event)s,
                   avg_px_close = %(avg_px_close)s,
                   realized_pnl = %(realized_pnl)s,
                   closing_order_id = %(closing_order_id)s
             WHERE id = %(id)s
            """,
            {
                "id": position_id,
                "ts_event": payload.get("ts_event"),
                "avg_px_close": payload.get("avg_px_close"),
                "realized_pnl": payload.get("realized_pnl"),
                "closing_order_id": payload.get("closing_order_id"),
            },
        )
    else:
        log.debug("[cdc.position] no state projection for et=%s", et)
