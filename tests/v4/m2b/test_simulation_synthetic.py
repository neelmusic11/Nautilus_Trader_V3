from __future__ import annotations

from decimal import Decimal
import inspect

from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.model.data import Bar, BarSpecification, BarType
from nautilus_trader.model.enums import BarAggregation, PriceType
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Currency, Price, Quantity
from nautilus_trader.trading.config import StrategyConfig
from nautilus_trader.trading.strategy import Strategy

from ntv4.validation.adapters.synthetic import SyntheticValidationAdapter
from ntv4.validation.simulation import (
    DeterministicSimulationRunner,
    SimulationInput,
)


class _ProbeConfig(StrategyConfig, frozen=True):
    pass


class _ProbeActor(Strategy):
    def __init__(self, config: _ProbeConfig, bar_type: BarType) -> None:
        super().__init__(config)
        self.bar_type = bar_type
        self.bars_seen = 0

    def on_start(self) -> None:
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar: Bar) -> None:
        assert bar.bar_type == self.bar_type
        self.bars_seen += 1


def _instrument() -> CurrencyPair:
    base = Currency.from_str("ALPHA")
    quote = Currency.from_str("EUR")
    return CurrencyPair(
        instrument_id=InstrumentId(Symbol("ALPHAEUR"), Venue("XEUR")),
        raw_symbol=Symbol("ALPHA-EUR"),
        base_currency=base,
        quote_currency=quote,
        price_precision=2,
        size_precision=3,
        price_increment=Price.from_str("0.01"),
        size_increment=Quantity.from_str("0.001"),
        lot_size=None,
        max_quantity=None,
        min_quantity=Quantity.from_str("0.001"),
        max_notional=None,
        min_notional=None,
        max_price=None,
        min_price=None,
        margin_init=Decimal("0"),
        margin_maint=Decimal("0"),
        maker_fee=Decimal("0"),
        taker_fee=Decimal("0"),
        ts_event=0,
        ts_init=0,
    )


def _bar(bar_type: BarType) -> Bar:
    return Bar(
        bar_type=bar_type,
        open=Price.from_str("10.00"),
        high=Price.from_str("10.20"),
        low=Price.from_str("9.80"),
        close=Price.from_str("10.10"),
        volume=Quantity.from_str("100.000"),
        ts_event=900_000_000_000,
        ts_init=900_000_000_000,
    )


def _run_once(observation_runtime=None, result_writer=None):
    adapter = SyntheticValidationAdapter()
    requirements = adapter.simulation_requirements()
    data_requirements = adapter.data_requirements()
    instrument = _instrument()
    bar_type = BarType(
        instrument.id,
        BarSpecification(15, BarAggregation.MINUTE, PriceType.LAST),
    )
    actor = _ProbeActor(_ProbeConfig(), bar_type)
    runner = DeterministicSimulationRunner(requirements, data_requirements)
    assert type(runner.engine) is BacktestEngine
    runner.add_instrument(instrument)
    runner.add_inputs(
        (
            SimulationInput(
                stream_id="alpha_eur_15m",
                instrument_id=str(instrument.id),
                source_sequence=0,
                data=_bar(bar_type),
            ),
        )
    )
    result = runner.run(
        actor,
        actor_projection=lambda value: {"bars_seen": value.bars_seen},
        strategy_local_accounting=lambda _value: {},
        observation_runtime=observation_runtime,
        result_writer=result_writer,
    )
    runner.dispose()
    return runner, result


def test_synthetic_adapter_runs_through_a_fresh_real_backtest_engine() -> None:
    first_runner, first = _run_once()
    second_runner, second = _run_once()

    assert first_runner.engine is not second_runner.engine
    assert first.actor_projection == {"bars_seen": 1}
    assert first.orders == ()
    assert first.fills == ()
    assert first.input_order_keys == (
        (
            "900000000000",
            "0",
            "ALPHAEUR.XEUR",
            "0",
        ),
    )
    assert first.summary_sha256 == second.summary_sha256
    assert first.summary_bytes == second.summary_bytes


def test_generic_runner_has_no_strategy_or_provider_defaults() -> None:
    import ntv4.validation.simulation as module

    source = inspect.getsource(module)
    for forbidden in ("S11", "Binance", "BTC", "USDT", "5m", "1h"):
        assert forbidden not in source
    signature = inspect.signature(DeterministicSimulationRunner)
    assert tuple(signature.parameters) == ("requirements", "data_requirements")


def test_observation_runtime_brackets_each_input_and_finishes_after_settlement() -> (
    None
):
    class _Runtime:
        def __init__(self) -> None:
            self.events = []

        def before_input(self, item, input_total_order_key) -> None:
            self.events.append(("before", item.stream_id, input_total_order_key))

        def after_input(self, item, input_total_order_key) -> None:
            self.events.append(("after", item.stream_id, input_total_order_key))

        def finalize(self) -> None:
            self.events.append(("finalize",))

    runtime = _Runtime()
    _, enabled = _run_once(runtime)
    _, disabled = _run_once()

    key = ("900000000000", "0", "ALPHAEUR.XEUR", "0")
    assert runtime.events == [
        ("before", "alpha_eur_15m", key),
        ("after", "alpha_eur_15m", key),
        ("finalize",),
    ]
    assert enabled.summary_bytes == disabled.summary_bytes


def test_external_result_writer_observes_but_cannot_replace_actor_result() -> None:
    class _Writer:
        def __init__(self) -> None:
            self.results = []

        def write_result(self, result) -> None:
            self.results.append(result)

    writer = _Writer()
    _, enabled = _run_once(result_writer=writer)
    _, disabled = _run_once()

    assert writer.results == [enabled]
    assert enabled.summary_bytes == disabled.summary_bytes
    assert enabled.actor_projection == disabled.actor_projection
