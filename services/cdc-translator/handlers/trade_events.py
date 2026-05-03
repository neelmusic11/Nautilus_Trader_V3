"""
Trade-tick handler — projects NT-core data.trade.* events into the
canonical "trade" PG table.

Most "trade" rows are inserted by the order_events handler at fill time
(see _on_filled). This handler is only used if you wire up data-tick
subscriptions to be persisted (rare in production — usually skipped to
keep the canonical schema small).

Topic shape: `data.trade.<instrument_id>` (e.g. `data.trade.BTCUSDT-PERP.BINANCE`).
"""
from __future__ import annotations

import logging

log = logging.getLogger("cdc.trade")


def handle(topic: str, payload: dict, cur) -> None:
    # Skip data ticks by default — order_events.handle inserts the trade
    # row at fill time with the full execution context. Data ticks are
    # tape-level prints and would explode the trade table size.
    log.debug("[cdc.trade] skipping data tick topic=%s", topic)
    return
