"""Native platform execution tests with no strategy-repository dependency."""

from __future__ import annotations

import ast
import inspect
import os
from pathlib import Path
import subprocess
import sys

from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.model.instruments import CurrencyPair

from ntv4.validation.contracts import (
    DATA_REQUIREMENTS_SCHEMA_VERSION,
    SIMULATION_REQUIREMENTS_SCHEMA_VERSION,
    AccountSettings,
    DataRequirements,
    DataStreamWarmup,
    EngineSettings,
    FeeModelSettings,
    FillModelSettings,
    InputOrderRule,
    InstrumentRole,
    InstrumentSelector,
    LatencySettings,
    MarketType,
    SimulationRequirements,
    StrategyExtensionPayload,
    StreamKind,
    StreamRequirement,
)
from ntv4.validation.simulation import (
    DeterministicSimulationRunner,
    SimulationInput,
    SimulationResult,
)
from tests.v4.platform.fixtures.synthetic_order_actor import (
    QUOTE_STREAM_ID,
    STREAM_ID,
    SyntheticOrderActor,
    synthetic_bar,
    synthetic_instrument,
    synthetic_quote,
)
import tests.v4.platform.fixtures as fixture_package
import tests.v4.platform.fixtures.synthetic_order_actor as actor_fixture


ADAPTER_ID = "platform_synthetic_order/v1"


def _data_requirements() -> DataRequirements:
    return DataRequirements(
        schema_version=DATA_REQUIREMENTS_SCHEMA_VERSION,
        strategy_adapter_id=ADAPTER_ID,
        source_binding_id="platform-synthetic-native-execution/v1",
        provider_adapter_id="platform_fixture/v1",
        provider_capability_id="platform-market-data/v1",
        venue="XEUR",
        market_type=MarketType.SPOT,
        instrument_selectors=(
            InstrumentSelector.create(
                instrument_key="ALPHA/USD",
                roles=(InstrumentRole.TRADABLE,),
                selector_schema_version="platform-synthetic-selector/v1",
                selector_payload={"instrument_code": "ALPHAUSD"},
            ),
        ),
        streams=(
            StreamRequirement(
                stream_id=STREAM_ID,
                instrument_key="ALPHA/USD",
                data_kind=StreamKind.BAR,
                duration_ns="300000000000",
                price_type="last",
                aggregation_type="external",
                required_provider_capability_id="platform-market-data/v1",
            ),
            StreamRequirement(
                stream_id=QUOTE_STREAM_ID,
                instrument_key="ALPHA/USD",
                data_kind=StreamKind.QUOTE,
                duration_ns="300000000000",
                price_type="bid_ask",
                aggregation_type="external",
                required_provider_capability_id="platform-market-data/v1",
            ),
        ),
        warmup=(
            DataStreamWarmup(
                stream_id=STREAM_ID,
                minimum_observations=1,
                max_staleness_ns="600000000000",
            ),
            DataStreamWarmup(
                stream_id=QUOTE_STREAM_ID,
                minimum_observations=1,
                max_staleness_ns="600000000000",
            ),
        ),
        cutoff_alignment_ns="300000000000",
        required_metadata_field_ids=(
            "currency",
            "price_precision",
            "size_precision",
        ),
        strategy_extension=StrategyExtensionPayload.create(
            schema_version="platform-synthetic-order-extension/v1",
            payload={"risk_bypass": False},
        ),
    )


def _simulation_requirements(
    data_requirements: DataRequirements,
) -> SimulationRequirements:
    return SimulationRequirements(
        schema_version=SIMULATION_REQUIREMENTS_SCHEMA_VERSION,
        strategy_adapter_id=ADAPTER_ID,
        data_requirements_id=data_requirements.requirements_id,
        random_seed=0,
        account=AccountSettings(
            venue="XEUR",
            oms_type="NETTING",
            account_type="CASH",
            base_currency="USD",
            starting_balance="400",
            allow_cash_borrowing=False,
            frozen_account=False,
            leverage="1",
        ),
        engine=EngineSettings(
            use_random_ids=False,
            use_position_ids=True,
            routing=True,
            honor_reduce_only=True,
            internal_message_queue=True,
            bar_execution=True,
            adaptive_high_low_ordering=False,
            trade_execution=False,
            liquidity_consumption=False,
            queue_position=False,
        ),
        fill_model=FillModelSettings(
            probability_fill_on_limit="1",
            probability_slippage="0",
            random_seed=0,
            use_market_order_acks=False,
            price_protection=False,
        ),
        fee_model=FeeModelSettings(
            model_id="maker_taker",
            maker_fee="0.001",
            taker_fee="0.001",
        ),
        latency=LatencySettings(
            base_ns="0",
            insert_ns="0",
            update_ns="0",
            cancel_ns="0",
        ),
        input_order=(
            InputOrderRule(stream_id=QUOTE_STREAM_ID, priority=0),
            InputOrderRule(stream_id=STREAM_ID, priority=1),
        ),
    )


def _run(
    actor: SyntheticOrderActor,
    instruments: tuple[CurrencyPair, ...],
    inputs: tuple[SimulationInput, ...],
) -> tuple[BacktestEngine, bool, SimulationResult]:
    data_requirements = _data_requirements()
    runner = DeterministicSimulationRunner(
        _simulation_requirements(data_requirements), data_requirements
    )
    engine = runner.engine
    try:
        for instrument in instruments:
            runner.add_instrument(instrument)
        runner.add_inputs(inputs)
        result = runner.run(
            actor,
            actor_projection=lambda value: {
                "status_after_submit": value.status_after_submit,
                "status_before_next_input": value.status_before_next_input,
            },
            strategy_local_accounting=lambda _value: {},
        )
        risk_bypassed = bool(engine.kernel.risk_engine.is_bypassed)
        return engine, risk_bypassed, result
    finally:
        runner.dispose()


def test_submit_is_visible_before_native_full_fill_settles() -> None:
    instrument = synthetic_instrument()
    bar_type, first_bar = synthetic_bar(instrument, ts_ns=300_000_000_000)
    _, second_bar = synthetic_bar(
        instrument,
        ts_ns=600_000_000_000,
        close="101.00",
    )

    _, _, result = _run(
        SyntheticOrderActor(bar_type, instrument.id, "0.250000"),
        (instrument,),
        (
            SimulationInput(STREAM_ID, str(instrument.id), 0, first_bar),
            SimulationInput(STREAM_ID, str(instrument.id), 1, second_bar),
        ),
    )

    assert len(result.orders) == 1
    assert len(result.fills) == 1
    assert result.actor_projection["status_after_submit"] == "SUBMITTED"
    assert result.actor_projection["status_before_next_input"] == "FILLED"
    assert result.orders[0]["order_status"] == "FILLED"
    assert result.orders[0]["order_type"] == "MARKET"
    assert result.orders[0]["order_side"] == "BUY"
    assert result.orders[0]["time_in_force"] == "IOC"
    assert result.fills[0]["last_quantity"] == "0.250000"
    assert result.fills[0]["last_price"] == "100.00"
    assert result.fills[0]["commission"] == "0.03 USD"
    assert result.native_accounting[0]["commissions"] == [
        {"currency": "USD", "money": "0.03 USD"}
    ]
    assert result.native_accounting[0]["balances"] == [
        {
            "currency": "ALPHA",
            "free": "0.25000000 ALPHA",
            "locked": "0.00000000 ALPHA",
            "total": "0.25000000 ALPHA",
        },
        {
            "currency": "USD",
            "free": "374.97 USD",
            "locked": "0.00 USD",
            "total": "374.97 USD",
        },
    ]


def test_native_bar_volume_partially_fills_then_cancels_ioc() -> None:
    instrument = synthetic_instrument()
    bar_type, bar = synthetic_bar(instrument, ts_ns=300_000_000_000)

    _, _, result = _run(
        SyntheticOrderActor(bar_type, instrument.id, "1.000000"),
        (instrument,),
        (SimulationInput(STREAM_ID, str(instrument.id), 0, bar),),
    )

    assert len(result.orders) == 1
    assert len(result.fills) == 1
    assert result.orders[0]["order_status"] == "CANCELED"
    assert result.orders[0]["terminal_event_type"] == "OrderCanceled"
    assert result.orders[0]["order_type"] == "MARKET"
    assert result.orders[0]["order_side"] == "BUY"
    assert result.orders[0]["time_in_force"] == "IOC"
    assert result.orders[0]["quantity"] == "1.000000"
    assert result.orders[0]["filled_quantity"] == "0.500000"
    assert result.fills[0]["last_quantity"] == "0.500000"
    assert result.fills[0]["last_price"] == "100.00"
    assert result.fills[0]["commission"] == "0.05 USD"
    assert result.native_accounting[0]["commissions"] == [
        {"currency": "USD", "money": "0.05 USD"}
    ]


def test_missing_target_market_is_natively_rejected_without_a_fill() -> None:
    target = synthetic_instrument()
    trigger = synthetic_instrument("BETAUSD", "BETA")
    trigger_bar_type, trigger_bar = synthetic_bar(trigger, ts_ns=300_000_000_000)

    _, _, result = _run(
        SyntheticOrderActor(trigger_bar_type, target.id, "0.250000"),
        (target, trigger),
        (SimulationInput(STREAM_ID, str(trigger.id), 0, trigger_bar),),
    )

    assert result.orders[0]["order_status"] == "REJECTED"
    assert result.orders[0]["terminal_event_type"] == "OrderRejected"
    assert result.orders[0]["terminal_reason"] == "no market for ALPHAUSD.XEUR"
    assert result.fills == ()


def test_native_cash_risk_denies_order_and_risk_bypass_is_false() -> None:
    instrument = synthetic_instrument()
    bar_type, bar = synthetic_bar(
        instrument,
        ts_ns=300_000_000_000,
        volume="20.000000",
    )
    quote = synthetic_quote(instrument, ts_ns=bar.ts_init)

    _, risk_bypassed, result = _run(
        SyntheticOrderActor(bar_type, instrument.id, "5.000000"),
        (instrument,),
        (
            SimulationInput(QUOTE_STREAM_ID, str(instrument.id), 0, quote),
            SimulationInput(STREAM_ID, str(instrument.id), 1, bar),
        ),
    )

    assert risk_bypassed is False
    assert result.orders[0]["order_status"] == "DENIED"
    assert result.orders[0]["terminal_event_type"] == "OrderDenied"
    assert result.orders[0]["terminal_reason"] == (
        "NOTIONAL_EXCEEDS_FREE_BALANCE: free=400.00 USD, balance_impact=-500.00 USD"
    )
    assert result.fills == ()


def test_each_case_uses_a_distinct_fresh_native_engine() -> None:
    instrument = synthetic_instrument()
    first_bar_type, first_bar = synthetic_bar(instrument, ts_ns=300_000_000_000)
    second_bar_type, second_bar = synthetic_bar(instrument, ts_ns=300_000_000_000)

    first_engine, first_bypass, _ = _run(
        SyntheticOrderActor(first_bar_type, instrument.id, "0.250000"),
        (instrument,),
        (SimulationInput(STREAM_ID, str(instrument.id), 0, first_bar),),
    )
    second_engine, second_bypass, _ = _run(
        SyntheticOrderActor(second_bar_type, instrument.id, "0.250000"),
        (instrument,),
        (SimulationInput(STREAM_ID, str(instrument.id), 0, second_bar),),
    )

    assert type(first_engine) is BacktestEngine
    assert type(second_engine) is BacktestEngine
    assert first_engine is not second_engine
    assert first_bypass is False
    assert second_bypass is False
    for engine in (first_engine, second_engine):
        assert engine.trader.is_disposed is True
        assert engine.kernel.data_engine.is_disposed is True
        assert engine.kernel.risk_engine.is_disposed is True
        assert engine.kernel.exec_engine.is_disposed is True


def test_platform_fixture_has_no_adapter_or_strategy_repository_dependency() -> None:
    sources = (
        inspect.getsource(fixture_package),
        inspect.getsource(actor_fixture),
        Path(__file__).read_text(encoding="utf-8"),
    )
    imported_modules: list[str] = []
    for source in sources:
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                imported_modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                imported_modules.append(node.module)

    forbidden_adapter = ".".join(("ntv4", "validation", "adapters"))
    forbidden_strategy = "s" + "11"
    forbidden_repository = "_".join(("Nautilus", "Strategies"))
    forbidden_package = "strategies"
    assert not any(
        name == forbidden_adapter or name.startswith(f"{forbidden_adapter}.")
        for name in imported_modules
    )
    assert not any(
        name == forbidden_package or name.startswith(f"{forbidden_package}.")
        for name in imported_modules
    )
    assert all(forbidden_strategy not in source.lower() for source in sources)
    assert all(forbidden_repository not in source for source in sources)

    repository_part = "_".join(("Nautilus", "Strategies")).lower()
    probe = f"""
from pathlib import Path
import sys

import tests.v4.platform.fixtures

for name, module in tuple(sys.modules.items()):
    if name == {forbidden_adapter!r} or name.startswith({forbidden_adapter + "."!r}):
        raise SystemExit(f'forbidden adapter module loaded: {{name}}')
    if name == {forbidden_package!r} or name.startswith({forbidden_package + "."!r}):
        raise SystemExit(f'forbidden strategy module loaded: {{name}}')
    module_file = getattr(module, '__file__', None)
    if module_file is not None and {repository_part!r} in (
        part.lower() for part in Path(module_file).parts
    ):
        raise SystemExit(f'forbidden strategy repository module loaded: {{name}}')
"""
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=Path(__file__).parents[3],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_native_journal_preserves_full_and_partial_trade_ids() -> None:
    from nautilus_trader.model.events import OrderFilled

    from nui.sdk.execution_events import ExecutionEvent, from_native_event

    for quantity, kind in (
        ("0.250000", "ORDER_FILLED"),
        ("1.000000", "ORDER_PARTIALLY_FILLED"),
    ):
        instrument = synthetic_instrument()
        stream, bar = synthetic_bar(instrument, ts_ns=300000000000)
        actor = SyntheticOrderActor(stream, instrument.id, quantity)
        _run(actor, (instrument,), (SimulationInput(STREAM_ID, str(instrument.id), 0, bar),))
        order = actor.order
        (event,) = (item for item in order.events if isinstance(item, OrderFilled))
        record = from_native_event(event, strategy_id=str(actor.id), order=order)
        assert record.event_type == kind
        assert record.native_event_id == str(event.id)
        assert record.payload["venue_trade_id"] == str(event.trade_id)
        assert "venue_fill_id" not in record.payload
        replay = ExecutionEvent.from_mapping(record.canonical_record())
        assert replay.fingerprint == record.fingerprint


def test_native_unsubmitted_reduce_only_classification() -> None:
    from nautilus_trader.core.uuid import UUID4
    from nautilus_trader.model.enums import OrderSide
    from nautilus_trader.model.identifiers import ClientOrderId, StrategyId, TraderId
    from nautilus_trader.model.objects import Quantity
    from nautilus_trader.model.orders import MarketOrder

    from nui.sdk.execution_events import protection_state_from_order

    for flag, state in ((False, "NONE"), (True, "MANAGED")):
        order = MarketOrder(
            TraderId("TESTER-001"),
            StrategyId("Synthetic-001"),
            synthetic_instrument().id,
            ClientOrderId("probe"),
            OrderSide.SELL,
            Quantity.from_int(1),
            UUID4(),
            1,
            reduce_only=flag,
        )
        assert order.is_reduce_only is flag
        assert protection_state_from_order(order) == state
