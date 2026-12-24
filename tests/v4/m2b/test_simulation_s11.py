from __future__ import annotations

import hashlib
import importlib
from pathlib import Path
from decimal import Decimal

import numpy as np
import pytest
import yaml
from nautilus_trader.model.data import Bar, BarSpecification, BarType
from nautilus_trader.model.enums import BarAggregation, PriceType
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Currency, Money, Price, Quantity

from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter
from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
from ntv4.validation.observer import BoundObservationCollector
from ntv4.validation.simulation import (
    DeterministicSimulationRunner,
    SimulationInput,
    ordered_simulation_inputs,
    simulation_input_order_key,
)
from ntv4.validation.trace import (
    TraceBuilder,
    evaluation_reference,
    trace_schemas_for_binding,
)


REPO = Path(__file__).resolve().parents[3]
STRATEGY_ROOT = Path("/home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-observer")
S11_ROOT = STRATEGY_ROOT / "strategies/S11/S11_ns4dca_Binance"
GOLDEN_PATH = REPO / "tests/v4/m2b/fixtures/s11_positive_hashes.json"
VENUE = Venue("BINANCE")


def _adapter_and_target() -> tuple[S11Ns4dcaAdapter, dict[str, object]]:
    lock = yaml.safe_load((REPO / "config/v4/fleet.lock.yaml").read_text())
    target = lock["validation_targets"]["s11_ns4dca"]
    source_files = {
        record["path"]: (STRATEGY_ROOT / record["path"]).read_bytes()
        for record in target["component_files"].values()
    }
    return S11Ns4dcaAdapter.from_source_files(target, source_files), target


def _instrument(*, max_quantity: str | None = None) -> CurrencyPair:
    return CurrencyPair(
        instrument_id=InstrumentId(Symbol("BTCUSDT"), VENUE),
        raw_symbol=Symbol("BTCUSDT"),
        base_currency=Currency.from_str("BTC"),
        quote_currency=Currency.from_str("USDT"),
        price_precision=2,
        size_precision=6,
        price_increment=Price.from_str("0.01"),
        size_increment=Quantity.from_str("0.000001"),
        lot_size=None,
        max_quantity=(
            None if max_quantity is None else Quantity.from_str(max_quantity)
        ),
        min_quantity=Quantity.from_str("0.000001"),
        max_notional=None,
        min_notional=Money.from_str("10 USDT"),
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
    bar_type: BarType,
    *,
    open_value: float,
    high_value: float,
    low_value: float,
    close_value: float,
    volume_value: float,
    ts_ns: int,
) -> Bar:
    return Bar(
        bar_type=bar_type,
        open=Price.from_str(f"{open_value:.2f}"),
        high=Price.from_str(f"{high_value:.2f}"),
        low=Price.from_str(f"{low_value:.2f}"),
        close=Price.from_str(f"{close_value:.2f}"),
        volume=Quantity.from_str(f"{volume_value:.6f}"),
        ts_event=ts_ns,
        ts_init=ts_ns,
    )


def _positive_inputs(
    instrument: CurrencyPair,
) -> tuple[tuple[SimulationInput, ...], tuple[str, str, str, str]]:
    one_hour = BarType(
        instrument.id,
        BarSpecification(1, BarAggregation.HOUR, PriceType.LAST),
    )
    five_minute = BarType(
        instrument.id,
        BarSpecification(5, BarAggregation.MINUTE, PriceType.LAST),
    )
    inputs: list[SimulationInput] = []
    hour_ns = 3_600_000_000_000
    for sequence in range(480):
        ts_ns = (sequence + 1) * hour_ns
        inputs.append(
            SimulationInput(
                "btc_usdt_1h",
                str(instrument.id),
                sequence,
                _bar(
                    one_hour,
                    open_value=100.0,
                    high_value=100.1,
                    low_value=99.9,
                    close_value=100.0,
                    volume_value=1000.0,
                    ts_ns=ts_ns,
                ),
            )
        )

    generator = np.random.default_rng(1)
    full_count = 600
    returns = generator.normal(0.0, 0.01, full_count)
    closes = np.round(100.0 * np.exp(np.cumsum(returns)), 2)
    opens = np.concatenate(([closes[0]], closes[:-1]))
    spreads = np.abs(generator.normal(0.005, 0.003, full_count))
    highs = np.round(np.maximum(opens, closes) * (1.0 + spreads), 2)
    lows = np.round(np.minimum(opens, closes) * (1.0 - spreads), 2)
    volumes = np.round(np.exp(generator.normal(6.0, 1.0, full_count)), 3)
    start_ns = 480 * hour_ns
    for sequence in range(597):
        ts_ns = start_ns + (sequence + 1) * 300_000_000_000
        inputs.append(
            SimulationInput(
                "btc_usdt_5m",
                str(instrument.id),
                sequence,
                _bar(
                    five_minute,
                    open_value=float(opens[sequence]),
                    high_value=float(highs[sequence]),
                    low_value=float(lows[sequence]),
                    close_value=float(closes[sequence]),
                    volume_value=float(volumes[sequence]),
                    ts_ns=ts_ns,
                ),
            )
        )
    final_five_minute = inputs[-1]
    inputs.append(
        SimulationInput(
            "btc_usdt_1h",
            str(instrument.id),
            480,
            _bar(
                one_hour,
                open_value=100.0,
                high_value=100.1,
                low_value=99.9,
                close_value=100.0,
                volume_value=1000.0,
                ts_ns=final_five_minute.data.ts_init,
            ),
        )
    )
    adapter, _ = _adapter_and_target()
    final_key = simulation_input_order_key(
        final_five_minute, adapter.simulation_requirements()
    )
    return tuple(inputs), final_key


def _blocking_inputs(
    instrument: CurrencyPair,
) -> tuple[tuple[SimulationInput, ...], tuple[str, str, str, str]]:
    bar_type = BarType(
        instrument.id,
        BarSpecification(5, BarAggregation.MINUTE, PriceType.LAST),
    )
    item = SimulationInput(
        "btc_usdt_5m",
        str(instrument.id),
        0,
        _bar(
            bar_type,
            open_value=100.0,
            high_value=101.0,
            low_value=99.0,
            close_value=100.0,
            volume_value=1000.0,
            ts_ns=300_000_000_000,
        ),
    )
    adapter, _ = _adapter_and_target()
    key = simulation_input_order_key(item, adapter.simulation_requirements())
    return (item,), key


def _input_digest(item: SimulationInput) -> str:
    data = item.data
    body = canonical_json_bytes(
        {
            "schema_version": "nt-v4-simulation-input/v1",
            "stream_id": item.stream_id,
            "instrument_id": item.instrument_id,
            "source_sequence": item.source_sequence,
            "bar": {
                "bar_type": str(data.bar_type),
                "close": str(data.close),
                "high": str(data.high),
                "low": str(data.low),
                "open": str(data.open),
                "ts_event_ns": str(data.ts_event),
                "ts_init_ns": str(data.ts_init),
                "volume": str(data.volume),
            },
        }
    )
    return hashlib.sha256(body).hexdigest()


class _ObservedInputRuntime:
    def __init__(
        self,
        *,
        actor,
        adapter: S11Ns4dcaAdapter,
        observer_module,
        observed_key: tuple[str, str, str, str],
    ) -> None:
        binding = adapter.observation_contract()
        strategy_binding = observer_module.ValidationObservationBinding(
            stages=tuple(
                observer_module.ValidationStageBinding(
                    component_kind=stage.component_kind,
                    component_id=stage.component_id,
                    component_version=stage.component_version,
                    implementation_digest=binding.observer_source_sha256,
                    configuration_digest=binding.configuration_digest,
                    output_payload_schema_version=(stage.output_payload_schema_version),
                )
                for stage in binding.stages
            )
        )
        self.binding = binding
        self.collector = BoundObservationCollector(binding)
        self.session = observer_module.ValidationObserverSession(
            binding=strategy_binding,
            strategy_instance_id="s11-fixture-actor",
        )
        self.session.replace_observer(self.collector)
        self.actor = actor
        self.observer_module = observer_module
        self.observed_key = observed_key
        self.scope = None
        self.attached = False

    def before_input(self, item, input_total_order_key) -> None:
        if input_total_order_key != self.observed_key:
            return None
        if self.attached:
            raise RuntimeError("observed input key was repeated")
        self.actor.set_validation_observer(self.session)
        self.attached = True
        digest = _input_digest(item)
        context = self.observer_module.ValidationInputContext(
            input_total_order_key=input_total_order_key,
            causation_id=f"input:{digest}",
            input_digest=digest,
        )
        self.scope = self.session.scoped_input_context(context)
        return None

    def after_input(self, item, input_total_order_key) -> None:
        del item
        if input_total_order_key != self.observed_key:
            return None
        assert self.scope is not None
        if not self.scope.consumed:
            self.scope.cancel()
        self.session.drain()
        self.session.raise_if_failed()
        self.session.assert_quiescent()
        return None

    def finalize(self) -> None:
        if not self.attached:
            raise RuntimeError("observed input key was never reached")
        self.session.raise_if_failed()
        self.session.assert_quiescent()
        self.session.close()
        self.collector.finalize()
        return None


def _load_actor_modules(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(STRATEGY_ROOT))
    monkeypatch.syspath_prepend(str(S11_ROOT))
    actor_module = importlib.import_module(
        "strategies.S11.S11_ns4dca_Binance.Newstrategy4dcaCTL_NT"
    )
    observer_module = importlib.import_module("strategies.shared.validation_observer")
    fill_handlers = importlib.import_module("strategies.shared.fill_handlers")
    entry_finalize = importlib.import_module("strategies.shared.entry_finalize")

    monkeypatch.setattr(actor_module, "heartbeat", lambda: None)
    monkeypatch.setattr(
        actor_module, "warn_on_currently_open_drift", lambda _actor: None
    )
    actor_class = actor_module.Newstrategy4dcaCTL_NTStrategy
    for method_name in (
        "_init_nui",
        "_init_pg",
        "_init_trades_db",
        "_load_historical_data",
        "_nui_heartbeat",
        "_nui_log",
        "_reconcile_open_positions",
    ):
        monkeypatch.setattr(actor_class, method_name, lambda self, *a, **k: None)
    monkeypatch.setattr(
        fill_handlers,
        "check_commission_currency_on_first_fill",
        lambda _strategy, _event: None,
    )
    monkeypatch.setattr(
        entry_finalize,
        "submit_hard_floor_stop",
        lambda **_kwargs: None,
    )
    monkeypatch.setattr(
        entry_finalize,
        "record_open",
        lambda *_args, **_kwargs: 1,
    )
    return actor_module, observer_module


def _actor_projection(actor) -> dict[str, object]:
    return {
        "bars_processed": actor._bars_processed,
        "btc_ema200_bull": actor._btc_ema200_bull,
        "btc_ema200_slope_pos": actor._btc_ema200_slope_pos,
        "equity": float(actor._equity).hex(),
        "five_minute_buffer_count": len(actor._close_buffers.get("BTC", ())),
        "one_hour_buffer_count": len(actor._1h_close_buffers.get("BTC", ())),
        "pending_entry_ids": sorted(actor._pending_entries),
        "recovery_complete": actor._recovery_complete,
    }


def _strategy_local_accounting(actor) -> dict[str, object]:
    return {
        "configured_fee": float(actor._cfg.fee).hex(),
        "equity": float(actor._equity).hex(),
    }


def _run_real_actor(
    monkeypatch: pytest.MonkeyPatch,
    *,
    inputs: tuple[SimulationInput, ...],
    observed_key: tuple[str, str, str, str] | None,
    instrument: CurrencyPair | None = None,
):
    adapter, target = _adapter_and_target()
    actor_module, observer_module = _load_actor_modules(monkeypatch)
    binding = target["config_binding"]
    universe = tuple(
        key.partition("/")[0] for key in target["ordered_universe"]["instrument_keys"]
    )
    actor = actor_module.Newstrategy4dcaCTL_NTStrategy(
        actor_module.Newstrategy4dcaCTL_NTConfig(
            universe=universe,
            initial_equity=float(binding["initial_equity"]),
            dry_run=False,
            max_open_trades=binding["max_open_trades"],
            fee=float(binding["fee"]),
            g1_enabled=binding["g1_enabled"],
            g9_enabled=binding["g9_enabled"],
            quote_tick_enabled=False,
            nui_heartbeat_interval_m=1_000_000,
        )
    )
    runtime = None
    if observed_key is not None:
        runtime = _ObservedInputRuntime(
            actor=actor,
            adapter=adapter,
            observer_module=observer_module,
            observed_key=observed_key,
        )
    runner = DeterministicSimulationRunner(
        adapter.simulation_requirements(), adapter.data_requirements()
    )
    runner.add_instrument(_instrument() if instrument is None else instrument)
    runner.add_inputs(inputs)
    result = runner.run(
        actor,
        actor_projection=_actor_projection,
        strategy_local_accounting=_strategy_local_accounting,
        observation_runtime=runtime,
    )
    runner.dispose()
    return adapter, runtime, result


def _trace_artifact(adapter, runtime, result):
    binding = adapter.observation_contract()
    builder = TraceBuilder(binding, trace_schemas_for_binding(binding))
    records = runtime.collector.records
    for record in records:
        builder.append_actor_stage(
            record,
            ts_event_ns=record.evaluation_id.input_total_order_key[0],
            ts_init_ns=record.evaluation_id.input_total_order_key[0],
            scope=record.evaluation_id.input_total_order_key[2],
        )
    causal = evaluation_reference(records[0].evaluation_id)
    key = records[0].evaluation_id.input_total_order_key
    causation_id = records[0].causation_id
    event_ordinal = 0
    for record_type, schema, rows in (
        ("order", "nt-v4-order-event/v1", result.orders),
        ("fill", "nt-v4-fill-event/v1", result.fills),
        ("position", "nt-v4-position-event/v1", result.positions),
        ("accounting", "nt-v4-accounting-event/v1", result.native_accounting),
    ):
        for row in rows:
            builder.append_lifecycle_event(
                record_type=record_type,
                ts_event_ns=key[0],
                ts_init_ns=key[0],
                scope=str(row.get("instrument_id", "BINANCE")),
                input_total_order_key=key,
                causation_id=causation_id,
                payload_schema_version=schema,
                payload=dict(row),
                event_id=f"{record_type}:{event_ordinal}",
                event_ordinal=event_ordinal,
                causal_evaluation_id=causal,
            )
            event_ordinal += 1
    return builder.finalize()


def test_s11_orders_one_hour_before_five_minute_at_equal_timestamp() -> None:
    adapter, _ = _adapter_and_target()
    instrument = _instrument()
    one_hour = BarType(
        instrument.id,
        BarSpecification(1, BarAggregation.HOUR, PriceType.LAST),
    )
    five_minute = BarType(
        instrument.id,
        BarSpecification(5, BarAggregation.MINUTE, PriceType.LAST),
    )
    timestamp = 3_600_000_000_000
    inputs = (
        SimulationInput(
            "btc_usdt_5m",
            str(instrument.id),
            0,
            _bar(
                five_minute,
                open_value=100,
                high_value=101,
                low_value=99,
                close_value=100,
                volume_value=1000,
                ts_ns=timestamp,
            ),
        ),
        SimulationInput(
            "btc_usdt_1h",
            str(instrument.id),
            0,
            _bar(
                one_hour,
                open_value=100,
                high_value=101,
                low_value=99,
                close_value=100,
                volume_value=1000,
                ts_ns=timestamp,
            ),
        ),
    )

    ordered = ordered_simulation_inputs(inputs, adapter.simulation_requirements())
    assert [item.stream_id for item in ordered] == [
        "btc_usdt_1h",
        "btc_usdt_5m",
    ]


def test_real_observed_s11_positive_fixture_is_repeatable_and_behavior_neutral(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instrument = _instrument()
    inputs, observed_key = _positive_inputs(instrument)
    adapter, first_runtime, first = _run_real_actor(
        monkeypatch,
        inputs=inputs,
        observed_key=observed_key,
    )
    _, second_runtime, second = _run_real_actor(
        monkeypatch,
        inputs=inputs,
        observed_key=observed_key,
    )
    _, _, disabled = _run_real_actor(
        monkeypatch,
        inputs=inputs,
        observed_key=None,
    )
    first_trace = _trace_artifact(adapter, first_runtime, first)
    second_trace = _trace_artifact(adapter, second_runtime, second)

    assert first.summary_bytes == second.summary_bytes == disabled.summary_bytes
    assert first.summary_sha256 == second.summary_sha256
    assert first_trace.canonical_bytes == second_trace.canonical_bytes
    assert first_trace.sha256 == second_trace.sha256
    assert first.orders == disabled.orders
    assert first.fills == disabled.fills
    assert first.positions == disabled.positions
    assert first.actor_projection == disabled.actor_projection
    assert first.native_accounting == disabled.native_accounting

    stages = {item.component_id: item for item in first_runtime.collector.records}
    assert stages["indicators_5m"].stage_outcome == "PASS"
    assert stages["indicators_5m"].output_payload["last_values"]
    assert stages["indicators_1h"].output_payload["mode"] == "computed"
    assert stages["entry_signals"].output_payload["entry"] is True
    assert stages["entry_signals"].output_payload["signal_values"]["nfi_7"] is True
    assert stages["signal_priority"].output_payload["selected"] == "nfi_7"
    assert stages["g9"].stage_outcome == "PASS"
    assert stages["liquidity"].stage_outcome == "PASS"
    assert stages["sizing"].output_payload["raw_quantity"] is not None
    assert stages["precision"].stage_outcome == "PASS"
    assert stages["minimum_quantity"].stage_outcome == "PASS"
    assert stages["minimum_notional"].stage_outcome == "PASS"
    assert stages["entry_decision"].final_decision == "ORDER_SUBMITTED"

    assert len(first.orders) == len(first.fills) == len(first.positions) == 1
    assert first.orders[0]["order_status"] == "FILLED"
    assert first.fills[0]["last_price"] == "76.81"
    assert first.fills[0]["liquidity_side"] == "TAKER"
    assert first.fills[0]["commission"] == "0.09999994 USDT"
    assert first.strategy_local_accounting == {
        "configured_fee": float(0.001).hex(),
        "equity": float(400.0).hex(),
    }
    assert first.native_accounting[0]["commissions"] == [
        {"currency": "USDT", "money": "0.09999994 USDT"}
    ]

    golden = load_json_strict(GOLDEN_PATH.read_bytes())
    assert golden == {
        "schema_version": "nt-v4-m2b-task9-s11-positive/v1",
        "summary_sha256": first.summary_sha256,
        "trace_sha256": first_trace.sha256,
    }


def test_real_observed_s11_blocking_fixture_emits_no_native_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inputs, observed_key = _blocking_inputs(_instrument())
    _, runtime, result = _run_real_actor(
        monkeypatch,
        inputs=inputs,
        observed_key=observed_key,
    )

    stages = runtime.collector.records
    assert stages[0].component_id == "global_warmup"
    assert stages[0].stage_outcome == "BLOCK"
    assert stages[-1].component_id == "entry_decision"
    assert stages[-1].final_decision == "BLOCK"
    assert stages[-1].final_reason == "global_warmup_incomplete"
    assert result.orders == ()
    assert result.fills == ()
    assert result.positions == ()


def test_real_observed_s11_native_instrument_rejection_is_traced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instrument = _instrument(max_quantity="1.000000")
    inputs, observed_key = _positive_inputs(instrument)
    _, runtime, result = _run_real_actor(
        monkeypatch,
        inputs=inputs,
        observed_key=observed_key,
        instrument=instrument,
    )

    stages = {item.component_id: item for item in runtime.collector.records}
    assert stages["sizing"].stage_outcome == "PASS"
    assert stages["entry_decision"].final_decision == "ORDER_SUBMITTED"
    assert result.orders[0]["order_status"] == "DENIED"
    assert result.orders[0]["terminal_event_type"] == "OrderDenied"
    assert result.orders[0]["terminal_reason"] == (
        "quantity 1.301913 invalid (> maximum trade size of 1.000000)"
    )
    assert result.fills == ()
    assert result.positions == ()
    assert result.native_accounting[0]["commissions"] == []
