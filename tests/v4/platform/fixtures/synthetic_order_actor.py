"""Minimal platform-owned order actor and deterministic market-data fixtures."""

from __future__ import annotations

from decimal import Decimal

from nautilus_trader.model.data import Bar, BarSpecification, BarType, QuoteTick
from nautilus_trader.model.enums import (
    BarAggregation,
    OrderSide,
    PriceType,
    TimeInForce,
)
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Currency, Price, Quantity
from nautilus_trader.trading.config import StrategyConfig
from nautilus_trader.trading.strategy import Strategy


QUOTE_STREAM_ID = "synthetic_usd_quote"
STREAM_ID = "synthetic_usd_5m"
VENUE = Venue("XEUR")


class _SyntheticOrderConfig(StrategyConfig, frozen=True):
    pass


class SyntheticOrderActor(Strategy):
    """Submit one native IOC market order when the first subscribed bar arrives."""

    def __init__(
        self,
        bar_type: BarType,
        target_instrument_id: InstrumentId,
        quantity: str,
    ) -> None:
        super().__init__(_SyntheticOrderConfig())
        self.bar_type = bar_type
        self.target_instrument_id = target_instrument_id
        self.quantity = quantity
        self.order = None
        self.status_after_submit: str | None = None
        self.status_before_next_input: str | None = None

    def on_start(self) -> None:
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar: Bar) -> None:
        del bar
        if self.order is not None:
            self.status_before_next_input = self.order.status.name
            return
        self.order = self.order_factory.market(
            instrument_id=self.target_instrument_id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_str(self.quantity),
            time_in_force=TimeInForce.IOC,
        )
        self.submit_order(self.order)
        self.status_after_submit = self.order.status.name


def synthetic_instrument(
    symbol: str = "ALPHAUSD",
    base: str = "ALPHA",
    *,
    min_quantity: str = "0.000001",
) -> CurrencyPair:
    """Return a synthetic USD cash instrument accepted by the native engine."""

    return CurrencyPair(
        instrument_id=InstrumentId(Symbol(symbol), VENUE),
        raw_symbol=Symbol(symbol),
        base_currency=Currency.from_str(base),
        quote_currency=Currency.from_str("USD"),
        price_precision=2,
        size_precision=6,
        price_increment=Price.from_str("0.01"),
        size_increment=Quantity.from_str("0.000001"),
        lot_size=None,
        max_quantity=None,
        min_quantity=Quantity.from_str(min_quantity),
        max_notional=None,
        min_notional=None,
        max_price=None,
        min_price=None,
        margin_init=Decimal("0"),
        margin_maint=Decimal("0"),
        maker_fee=Decimal("0.001"),
        taker_fee=Decimal("0.001"),
        ts_event=0,
        ts_init=0,
    )


def synthetic_bar(
    instrument: CurrencyPair,
    *,
    ts_ns: int,
    close: str = "100.00",
    volume: str = "2.000000",
) -> tuple[BarType, Bar]:
    """Return one deterministic five-minute last-price bar."""

    bar_type = BarType(
        instrument.id,
        BarSpecification(5, BarAggregation.MINUTE, PriceType.LAST),
    )
    return bar_type, Bar(
        bar_type=bar_type,
        open=Price.from_str("95.00"),
        high=Price.from_str("110.00"),
        low=Price.from_str("90.00"),
        close=Price.from_str(close),
        volume=Quantity.from_str(volume),
        ts_event=ts_ns,
        ts_init=ts_ns,
    )


def synthetic_quote(
    instrument: CurrencyPair,
    *,
    ts_ns: int,
    price: str = "100.00",
    size: str = "20.000000",
) -> QuoteTick:
    """Return one deterministic two-sided quote for native cash-risk checks."""

    return QuoteTick(
        instrument_id=instrument.id,
        bid_price=Price.from_str(price),
        ask_price=Price.from_str(price),
        bid_size=Quantity.from_str(size),
        ask_size=Quantity.from_str(size),
        ts_event=ts_ns,
        ts_init=ts_ns,
    )


__all__ = [
    "QUOTE_STREAM_ID",
    "STREAM_ID",
    "SyntheticOrderActor",
    "synthetic_bar",
    "synthetic_instrument",
    "synthetic_quote",
]
