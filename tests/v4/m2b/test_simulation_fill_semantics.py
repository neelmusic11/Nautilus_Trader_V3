from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import yaml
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

from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter
from ntv4.validation.simulation import (
    DeterministicSimulationRunner,
    SimulationInput,
)


REPO = Path(__file__).resolve().parents[3]
STRATEGY_ROOT = Path("/home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-observer")
VENUE = Venue("BINANCE")


class _OrderConfig(StrategyConfig, frozen=True):
    pass


class _OrderOnBar(Strategy):
    def __init__(
        self,
        bar_type: BarType,
        target_instrument_id: InstrumentId,
        quantity: str,
    ) -> None:
        super().__init__(_OrderConfig())
        self.bar_type = bar_type
        self.target_instrument_id = target_instrument_id
        self.quantity = quantity
        self.order = None
        self.status_before_next_input = None

    def on_start(self) -> None:
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar: Bar) -> None:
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


def _adapter() -> S11Ns4dcaAdapter:
    lock = yaml.safe_load((REPO / "config/v4/fleet.lock.yaml").read_text())
    target = lock["validation_targets"]["s11_ns4dca"]
    source_files = {
        record["path"]: (STRATEGY_ROOT / record["path"]).read_bytes()
        for record in target["component_files"].values()
    }
    return S11Ns4dcaAdapter.from_source_files(target, source_files)


def _instrument(
    symbol: str = "BTCUSDT",
    base: str = "BTC",
    *,
    min_quantity: str = "0.000001",
) -> CurrencyPair:
    return CurrencyPair(
        instrument_id=InstrumentId(Symbol(symbol), VENUE),
        raw_symbol=Symbol(symbol),
        base_currency=Currency.from_str(base),
        quote_currency=Currency.from_str("USDT"),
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


def _bar(
    instrument: CurrencyPair,
    *,
    ts_ns: int,
    close: str = "100.00",
    volume: str = "2.000000",
) -> tuple[BarType, Bar]:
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


def _run(
    actor: _OrderOnBar,
    instruments: tuple[CurrencyPair, ...],
    inputs: tuple[SimulationInput, ...],
):
    adapter = _adapter()
    runner = DeterministicSimulationRunner(
        adapter.simulation_requirements(), adapter.data_requirements()
    )
    for instrument in instruments:
        runner.add_instrument(instrument)
    runner.add_inputs(inputs)
    result = runner.run(
        actor,
        actor_projection=lambda value: {
            "status_before_next_input": value.status_before_next_input
        },
        strategy_local_accounting=lambda _value: {
            "commission": None,
            "configured_fee": "0.001",
            "equity": "400",
        },
    )
    runner.dispose()
    return result


def test_full_fill_uses_current_close_exact_fee_and_settles_before_next_input() -> None:
    instrument = _instrument()
    bar_type, first_bar = _bar(instrument, ts_ns=300_000_000_000)
    _, second_bar = _bar(
        instrument,
        ts_ns=600_000_000_000,
        close="101.00",
    )
    actor = _OrderOnBar(bar_type, instrument.id, "0.250000")

    result = _run(
        actor,
        (instrument,),
        (
            SimulationInput("btc_usdt_5m", str(instrument.id), 0, first_bar),
            SimulationInput("btc_usdt_5m", str(instrument.id), 1, second_bar),
        ),
    )

    assert result.actor_projection == {"status_before_next_input": "FILLED"}
    assert result.orders[0]["order_status"] == "FILLED"
    assert result.orders[0]["position_id"] == ("BTCUSDT.BINANCE-_OrderOnBar-000")
    assert result.orders[0]["venue_order_id"] == "BINANCE-1-001"
    assert result.fills == (
        {
            "client_order_id": "O-19700101-000500-001-000-1",
            "commission": "0.02500000 USDT",
            "instrument_id": "BTCUSDT.BINANCE",
            "last_price": "100.00",
            "last_quantity": "0.250000",
            "liquidity_side": "TAKER",
            "order_side": "BUY",
            "position_id": "BTCUSDT.BINANCE-_OrderOnBar-000",
            "trade_id": "BINANCE-1-002",
            "ts_event_ns": "300000000000",
            "venue_order_id": "BINANCE-1-001",
        },
    )
    assert result.strategy_local_accounting == {
        "commission": None,
        "configured_fee": "0.001",
        "equity": "400",
    }
    assert result.native_accounting[0]["commissions"] == [
        {"currency": "USDT", "money": "0.02500000 USDT"}
    ]
    assert result.native_accounting[0]["balances"] == [
        {
            "currency": "BTC",
            "free": "0.25000000 BTC",
            "locked": "0.00000000 BTC",
            "total": "0.25000000 BTC",
        },
        {
            "currency": "USDT",
            "free": "374.97500000 USDT",
            "locked": "0.00000000 USDT",
            "total": "374.97500000 USDT",
        },
    ]


def test_bar_volume_exhaustion_partially_fills_then_cancels_ioc_without_slippage() -> (
    None
):
    instrument = _instrument()
    bar_type, bar = _bar(instrument, ts_ns=300_000_000_000)
    result = _run(
        _OrderOnBar(bar_type, instrument.id, "1.000000"),
        (instrument,),
        (SimulationInput("btc_usdt_5m", str(instrument.id), 0, bar),),
    )

    assert result.orders[0]["order_status"] == "CANCELED"
    assert result.orders[0]["quantity"] == "1.000000"
    assert result.orders[0]["filled_quantity"] == "0.500000"
    assert result.fills[0]["last_quantity"] == "0.500000"
    assert result.fills[0]["last_price"] == "100.00"
    assert result.fills[0]["commission"] == "0.05000000 USDT"


def test_missing_target_market_produces_native_rejection_and_no_fill() -> None:
    target = _instrument()
    trigger = _instrument("ETHUSDT", "ETH")
    trigger_bar_type, trigger_bar = _bar(trigger, ts_ns=300_000_000_000)
    result = _run(
        _OrderOnBar(trigger_bar_type, target.id, "0.250000"),
        (target, trigger),
        (SimulationInput("eth_usdt_5m", str(trigger.id), 0, trigger_bar),),
    )

    assert result.orders[0]["order_status"] == "REJECTED"
    assert result.orders[0]["terminal_event_type"] == "OrderRejected"
    assert result.orders[0]["terminal_reason"] == ("no market for BTCUSDT.BINANCE")
    assert result.fills == ()


def test_quote_priced_cash_risk_denies_buy_above_free_balance_before_execution() -> (
    None
):
    instrument = _instrument()
    bar_type, bar = _bar(
        instrument,
        ts_ns=300_000_000_000,
        volume="20.000000",
    )
    quote = QuoteTick(
        instrument_id=instrument.id,
        bid_price=Price.from_str("100.00"),
        ask_price=Price.from_str("100.00"),
        bid_size=Quantity.from_str("20.000000"),
        ask_size=Quantity.from_str("20.000000"),
        ts_event=bar.ts_event,
        ts_init=bar.ts_init,
    )
    result = _run(
        _OrderOnBar(bar_type, instrument.id, "5.000000"),
        (instrument,),
        (
            SimulationInput("btc_usdt_5m", str(instrument.id), 0, quote),
            SimulationInput("btc_usdt_5m", str(instrument.id), 1, bar),
        ),
    )

    assert result.orders[0]["order_status"] == "DENIED"
    assert result.orders[0]["terminal_event_type"] == "OrderDenied"
    assert result.orders[0]["terminal_reason"] == (
        "NOTIONAL_EXCEEDS_FREE_BALANCE: free=400.00000000 USDT, "
        "balance_impact=-500.00000000 USDT"
    )
    assert result.fills == ()


def test_instrument_minimum_and_precision_rejections_happen_before_execution() -> None:
    instrument = _instrument(min_quantity="0.100000")
    bar_type, bar = _bar(instrument, ts_ns=300_000_000_000)
    minimum = _run(
        _OrderOnBar(bar_type, instrument.id, "0.010000"),
        (instrument,),
        (SimulationInput("btc_usdt_5m", str(instrument.id), 0, bar),),
    )
    assert minimum.orders[0]["order_status"] == "DENIED"
    assert minimum.orders[0]["terminal_reason"] == (
        "quantity 0.010000 invalid (< minimum trade size of 0.100000)"
    )
    assert minimum.fills == ()

    precise_instrument = _instrument()
    precise_bar_type, precise_bar = _bar(precise_instrument, ts_ns=300_000_000_000)
    precision = _run(
        _OrderOnBar(precise_bar_type, precise_instrument.id, "0.0000001"),
        (precise_instrument,),
        (SimulationInput("btc_usdt_5m", str(precise_instrument.id), 0, precise_bar),),
    )
    assert precision.orders[0]["order_status"] == "DENIED"
    assert precision.orders[0]["terminal_reason"] == (
        "quantity 0.0000001 invalid (precision 7 > 6)"
    )
    assert precision.fills == ()
