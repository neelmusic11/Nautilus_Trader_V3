"""
Event-type → handler dispatch for NT-core MessageBus events.

Dispatch is by the `type` field on the decoded payload (semantic event class
name like `OrderFilled`, `PositionOpened`, `AccountState`), NOT by topic
prefix. This is more reliable because NT-core's topic structure varies
slightly across event categories — e.g. fills come on `events.fills.<INST>`
but order accepts on `events.order.<STRATEGY>`. Using `payload['type']`
gives us the canonical event class regardless of topic.

Add a new handler:
  1. Create handlers/<name>.py with `def handle(payload, cur)`
  2. Map the relevant payload['type'] keys to it in TYPE_ROUTES below
  3. Restart the translator container

Unknown / uninteresting types (QuoteTick, TradeTick from market data,
ComponentStateChanged, GenerateExecutionMassStatus, etc.) are silently
skipped.
"""
from __future__ import annotations

import logging
from typing import Callable

from . import account_events, instrument_events, order_events, position_events

log = logging.getLogger("cdc.dispatch")

# Tracks event types seen without a handler — warn once per type, not per message.
_SEEN_UNROUTED_TYPES: set[str] = set()

# event class → handler.handle(payload, cur)
TYPE_ROUTES: dict[str, Callable[[dict, object], None]] = {
    # Reference data — populates FK targets for position/trade/order
    "CurrencyPair": instrument_events.handle,
    "Equity": instrument_events.handle,
    "Future": instrument_events.handle,
    "Option": instrument_events.handle,
    "Crypto": instrument_events.handle,
    # 2026-05-03 Phase 2.3: at-v11-ho (futures) surfaced FK violations
    # because Binance USD-M perpetuals publish as CryptoPerpetual / CryptoFuture
    # in NT-core, not Crypto. The instrument_events handler already accepts
    # every CryptoPerpetual field via payload.get(...) — only the route was
    # missing. OptionsContract added defensively for the same reason.
    "CryptoPerpetual": instrument_events.handle,
    "CryptoFuture": instrument_events.handle,
    "OptionsContract": instrument_events.handle,

    # Order lifecycle
    "OrderInitialized": order_events.handle,
    "OrderAccepted": order_events.handle,
    "OrderFilled": order_events.handle,
    "OrderCanceled": order_events.handle,
    "OrderRejected": order_events.handle,
    "OrderExpired": order_events.handle,
    "OrderModified": order_events.handle,
    "OrderUpdated": order_events.handle,
    "OrderCancelRejected": order_events.handle,
    "OrderModifyRejected": order_events.handle,
    "OrderTriggered": order_events.handle,
    "OrderPendingUpdate": order_events.handle,
    "OrderPendingCancel": order_events.handle,
    "OrderSubmitted": order_events.handle,
    "OrderEmulated": order_events.handle,
    "OrderReleased": order_events.handle,
    "OrderDenied": order_events.handle,

    # Position lifecycle
    "PositionOpened": position_events.handle,
    "PositionChanged": position_events.handle,
    "PositionClosed": position_events.handle,

    # Account
    "AccountState": account_events.handle,
}

# Skip these silently — not canonical-schema relevant
SKIP_TYPES: frozenset[str] = frozenset({
    "QuoteTick",
    "TradeTick",
    "Bar",
    "OrderBookDelta",
    "OrderBookDeltas",
    "OrderBookDepth10",
    "ComponentStateChanged",
    "TradingStateChanged",
    "GenerateExecutionMassStatus",
    "ExecutionMassStatus",
    "PositionStatusReport",
    "OrderStatusReport",
    "FillReport",
    "MarkPriceUpdate",
    "IndexPriceUpdate",
    "FundingRateUpdate",
    "InstrumentStatus",
    "InstrumentClose",
})


def dispatch(topic: str, payload: dict, cur) -> None:
    """Dispatch a decoded NT-core MessageBus event to the right handler."""
    if not isinstance(payload, dict):
        log.debug("[cdc.dispatch] non-dict payload on topic=%s, skipping", topic)
        return

    event_type = payload.get("type")
    if not event_type:
        log.debug("[cdc.dispatch] no `type` field in payload on topic=%s", topic)
        return

    if event_type in SKIP_TYPES:
        return

    handler = TYPE_ROUTES.get(event_type)
    if handler is None:
        if event_type not in _SEEN_UNROUTED_TYPES:
            _SEEN_UNROUTED_TYPES.add(event_type)
            log.warning(
                "[cdc.dispatch] unrouted event type=%s (first occurrence) topic=%s "
                "— canonical tables will not be updated for this type",
                event_type, topic,
            )
        return

    handler(payload, cur)
