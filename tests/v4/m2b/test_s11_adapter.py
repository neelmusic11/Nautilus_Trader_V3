from __future__ import annotations

import ast
import copy
import hashlib
from pathlib import Path

import pytest
import yaml

from ntv4.validation.contracts import (
    DependencyKind,
    GateOutcome,
    InstrumentRole,
    validate_pipeline_descriptors,
    validate_simulation_requirements,
)


REPO = Path(__file__).resolve().parents[3]
LOCK_PATH = REPO / "config" / "v4" / "fleet.lock.yaml"

BEHAVIOR_BASE_COMMIT = "69db9b679cea0276ddbf13fb6698cf4cd9ca93fa"
BEHAVIOR_BASE_TREE = "0ebbf73b986cea75a1b0ce65f458b1af63641dc8"
OBSERVATION_OVERLAY_COMMIT = "058c7b49087f0b298b75127c1fba7e462153206e"
OBSERVATION_OVERLAY_TREE = "16721f4d11ad7e1a335728f2d1a1e40920cf0778"
OBSERVER_SHA256 = "cdd6b68feb1d0d8a3c71c4109d4731d9791cfbd5190f543745aca267e42afc1c"
S11_SHA256 = "f92d4ac8a27d1712ee0c3e8b53b95da00e303075c8f0fd6101c0f44671ebd3dc"
S11_BASE_SHA256 = "a76e41cbf0119e6477cbfad58c6bc2dc63edc903ccb162ccd9f1f34b849d823e"
ORDER_SIZING_SHA256 = "c906df2d82ac6434822d061677ab9d57055340ea3fbea1ade5a050a7d8eb76cb"
ORDER_SIZING_BASE_SHA256 = (
    "bb999e7037c4053d614bf33d577ddc368a6cbd4cd646b34ec6b43113223a0c02"
)
ORDER_SIZING_TEST_SHA256 = (
    "ad073a2559cbd2712f51a78b7ce9f6efc34ff37be50193569a21cc74ea261fce"
)
ORDER_SIZING_TEST_BASE_SHA256 = (
    "b08c32b665f657a3e95cec8759f5de52c4cd8db8c9ccea3b46f16dab78ca43e3"
)
TASK7_TEST_SHA256 = "f89bd5eae3bd8cc247d1c7b93c34207959d97e15b4ad584c149df1e4898b6812"

EXPECTED_ENTRY_STAGES = (
    "global_warmup",
    "position_available",
    "capacity",
    "operator_pause",
    "warmup",
    "g1",
    "g9",
    "indicators_5m",
    "indicators_1h",
    "entry_signals",
    "signal_priority",
    "s13",
    "s14",
    "liquidity",
    "recovery",
    "execution_path",
    "instrument_resolution",
    "sizing",
    "precision",
    "minimum_quantity",
    "minimum_notional",
    "entry_decision",
)

EXPECTED_GATE_IDS = (
    "global_warmup",
    "position_available",
    "capacity",
    "operator_pause",
    "warmup",
    "g1",
    "g9",
    "s13",
    "s14",
    "liquidity",
    "recovery",
    "execution_path",
    "instrument_resolution",
    "sizing",
    "precision",
    "minimum_quantity",
    "minimum_notional",
)

EXPECTED_STAGE_KINDS = {
    "global_warmup": "gate",
    "position_available": "gate",
    "capacity": "gate",
    "operator_pause": "readiness",
    "warmup": "readiness",
    "g1": "gate",
    "g9": "gate",
    "indicators_5m": "indicator",
    "indicators_1h": "indicator",
    "entry_signals": "signal",
    "signal_priority": "signal",
    "s13": "gate",
    "s14": "gate",
    "liquidity": "gate",
    "recovery": "gate",
    "execution_path": "gate",
    "instrument_resolution": "gate",
    "sizing": "sizing",
    "precision": "gate",
    "minimum_quantity": "gate",
    "minimum_notional": "gate",
    "entry_decision": "decision",
}

EXPECTED_ACTOR_CHARACTERIZATION = (
    "if self._bars_processed < WARMUP_BARS:",
    "if not self._has_open_position(sym):",
    "if self._get_open_count() < self._cfg.max_open_trades:",
    "if self._cfg.g1_enabled and not self._btc_g1_bull:",
    "if self._cfg.g9_enabled:",
    "vol_buf = self._volume_buffers.get(sym)",
    "close_buf = self._close_buffers.get(sym)",
    "compute_entry_signals(ind5m, ind1h, PARAMS)",
    'if tag == "clucha_signal" and not self._btc_ema200_bull:',
    'if tag == "nfix29" and not self._btc_ema200_slope_pos:',
    'ind5m["close"][-LIQUIDITY_LOOKBACK_BARS:]',
    'ind5m["volume"][-LIQUIDITY_LOOKBACK_BARS:]',
    "if not self._recovery_complete:",
    "from strategies.shared.order_sizing import QuantitySizingAudit, quantize_qty_to_step",
    '"global_warmup",',
    '"position_available",',
    '"capacity",',
    "sizing_audit = QuantitySizingAudit()",
    "qty = quantize_qty_to_step(",
    "self._emit_quantity_sizing_observation(",
    '"precision",',
    '"minimum_quantity",',
    '"minimum_notional",',
)


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _checked_lock() -> dict[str, object]:
    loaded = yaml.safe_load(LOCK_PATH.read_text(encoding="utf-8"))
    assert type(loaded) is dict
    return loaded


def _component(role: str, path: str, body: bytes) -> tuple[str, dict[str, str]]:
    return role, {"path": path, "sha256": _sha(body)}


def _fixture_source() -> tuple[dict[str, object], dict[str, bytes]]:
    from ntv4.validation.adapters.s11_ns4dca import ordered_universe_sha256

    actor = b"""from strategies.shared.order_sizing import QuantitySizingAudit, quantize_qty_to_step

class FixtureActor:
    def on_bar(self, bar):
        if self._bars_processed < WARMUP_BARS:
            return
        sym = "PAIR"
        self._emit_entry_observation(observation, sym, "global_warmup", "PASS", {})
        if not self._has_open_position(sym):
            self._emit_entry_observation(observation, sym, "position_available", "PASS", {})
            if self._get_open_count() < self._cfg.max_open_trades:
                self._emit_entry_observation(observation, sym, "capacity", "PASS", {})
                self._check_entry(sym)

    def _check_entry(self, sym):
        if self._cfg.g1_enabled and not self._btc_g1_bull:
            return
        if self._cfg.g9_enabled:
            vol_buf = self._volume_buffers.get(sym)
            close_buf = self._close_buffers.get(sym)
        sigs = compute_entry_signals(ind5m, ind1h, PARAMS)
        if tag == "clucha_signal" and not self._btc_ema200_bull:
            return
        if tag == "nfix29" and not self._btc_ema200_slope_pos:
            return
        recent_notional = (
            ind5m["close"][-LIQUIDITY_LOOKBACK_BARS:]
            * ind5m["volume"][-LIQUIDITY_LOOKBACK_BARS:]
        )

    def _open_position(self, sym):
        if not self._recovery_complete:
            return
        sizing_audit = QuantitySizingAudit()
        qty = quantize_qty_to_step(
            raw_quantity,
            instrument,
            price=price,
            audit=sizing_audit,
        )
        self._emit_quantity_sizing_observation(
            observation,
            sym,
            raw_quantity=raw_quantity,
            quantized_quantity=qty,
            audit=sizing_audit,
        )
        for component_id in (
            "precision",
            "minimum_quantity",
            "minimum_notional",
        ):
            pass
"""
    config = b"""strategy:
  fee: 0.001
  g1_enabled: false
  g9_enabled: true
  initial_equity: 400.0
  max_open_trades: 15
  timeframe: 5m
  universe:
  - BTC
  - 1INCH
  - ETH
  venue: binance
"""
    core_config = b"PARAMS = {}\n"
    indicators = b"def compute_all_5m(): pass\ndef compute_all_1h(): pass\n"
    signals = b"def compute_entry_signals(): pass\n"
    catalog_utils = b"def fixture(): pass\n"
    order_sizing = b"""class QuantitySizingAudit: pass

def quantize_qty_to_step(qty_raw, instrument, price=None, *, audit=None):
    return instrument.make_qty(qty_raw)
"""
    order_sizing_tests = b"def test_quantity_sizing_fixture(): pass\n"
    observer = b"class ValidationObserverSession: pass\n"
    observer_tests = b"def test_fixture(): pass\n"
    files = {
        "strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py": actor,
        "strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml": config,
        "strategies/S11/S11_ns4dca_Binance/core/config.py": core_config,
        "strategies/S11/S11_ns4dca_Binance/core/indicators.py": indicators,
        "strategies/S11/S11_ns4dca_Binance/core/signals.py": signals,
        "strategies/shared/catalog_utils.py": catalog_utils,
        "strategies/shared/order_sizing.py": order_sizing,
        "strategies/shared/validation_observer.py": observer,
        "tests/test_order_sizing.py": order_sizing_tests,
        "tests/test_s11_validation_observer.py": observer_tests,
    }
    components = dict(
        (
            _component(
                "strategy_actor",
                next(
                    path for path in files if path.endswith("Newstrategy4dcaCTL_NT.py")
                ),
                actor,
            ),
            _component(
                "strategy_config",
                next(
                    path for path in files if path.endswith("ns4dca_ctl_nt_config.yaml")
                ),
                config,
            ),
            _component(
                "core_config",
                next(path for path in files if path.endswith("core/config.py")),
                core_config,
            ),
            _component(
                "indicators",
                next(path for path in files if path.endswith("core/indicators.py")),
                indicators,
            ),
            _component(
                "signals",
                next(path for path in files if path.endswith("core/signals.py")),
                signals,
            ),
            _component(
                "catalog_utils", "strategies/shared/catalog_utils.py", catalog_utils
            ),
            _component(
                "order_sizing", "strategies/shared/order_sizing.py", order_sizing
            ),
            _component(
                "order_sizing_tests",
                "tests/test_order_sizing.py",
                order_sizing_tests,
            ),
            _component(
                "validation_observer",
                "strategies/shared/validation_observer.py",
                observer,
            ),
            _component(
                "validation_observer_tests",
                "tests/test_s11_validation_observer.py",
                observer_tests,
            ),
        )
    )
    instrument_keys = ["BTC/USDT", "1INCH/USDT", "ETH/USDT"]
    target: dict[str, object] = {
        "adapter_files": {},
        "adapter_id": "s11_ns4dca/v1",
        "allowed_overlay_diff": [],
        "behavior_base": {"commit": "a" * 40, "tree": "b" * 40},
        "common_requirements": {
            "cutoff_alignment_ns": "300000000000",
            "market_type": "spot",
            "provider_adapter_id": "binance_spot_public/v1",
            "provider_capability_id": "binance-spot-public/v1",
            "schema_version": "nt-v4-validation-data-requirements/v1",
            "stream_count": 6,
            "venue": "BINANCE",
        },
        "component_files": components,
        "config_binding": {
            "fee": "0.001",
            "g1_enabled": False,
            "g9_enabled": True,
            "initial_equity": "400",
            "max_open_trades": 15,
        },
        "contract_digests": {},
        "observation_overlay": {"commit": "c" * 40, "tree": "d" * 40},
        "ordered_universe": {
            "derived_count": len(instrument_keys),
            "instrument_keys": instrument_keys,
            "reference_instrument_keys": ["BTC/USDT"],
            "sha256": ordered_universe_sha256(tuple(instrument_keys)),
        },
        "payload_schema_versions": [],
        "real_engine_parity": {
            "owner_task": "V4-2B.1-Task-9",
            "required": True,
            "status": "pending",
        },
        "remote": "https://github.com/example/strategy-fixture",
        "simulation_requirements": {},
        "source_binding_id": "fixture-s11-overlay/v1",
    }
    return target, files


def _fixture_adapter():
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source()
    adapter = S11Ns4dcaAdapter.from_source_files(target, files)
    target["contract_digests"] = adapter.contract_digests()
    target["payload_schema_versions"] = list(adapter.payload_schema_versions())
    target["simulation_requirements"] = adapter.simulation_lock_binding()
    adapter.validate_target_contract(target)
    return adapter, target, files


def _replace_fixture_config(
    target: dict[str, object],
    files: dict[str, bytes],
    body: bytes,
) -> None:
    record = target["component_files"]["strategy_config"]
    path = record["path"]
    files[path] = body
    record["sha256"] = _sha(body)


def _fixture_source_with_universe(
    bases: list[str],
) -> tuple[dict[str, object], dict[str, bytes]]:
    from ntv4.validation.adapters.s11_ns4dca import ordered_universe_sha256

    target, files = _fixture_source()
    record = target["component_files"]["strategy_config"]
    config = yaml.safe_load(files[record["path"]])
    config["strategy"]["universe"] = bases
    body = yaml.safe_dump(config, sort_keys=True).encode("utf-8")
    _replace_fixture_config(target, files, body)
    instrument_keys = [f"{base}/USDT" for base in bases]
    target["ordered_universe"] = {
        "derived_count": len(instrument_keys),
        "instrument_keys": instrument_keys,
        "reference_instrument_keys": ["BTC/USDT"],
        "sha256": ordered_universe_sha256(tuple(instrument_keys)),
    }
    target["common_requirements"]["stream_count"] = 2 * len(instrument_keys)
    return target, files


def test_checked_fleet_lock_adds_s11_target_without_replacing_selected_strategy() -> (
    None
):
    lock = _checked_lock()

    assert lock["selected_strategy"]["strategy_id"] == "S1"
    assert lock["selected_strategy"]["variant"] == "V1C"
    target = lock["validation_targets"]["s11_ns4dca"]
    assert target["adapter_id"] == "s11_ns4dca/v1"
    assert target["behavior_base"] == {
        "commit": BEHAVIOR_BASE_COMMIT,
        "tree": BEHAVIOR_BASE_TREE,
    }
    assert target["observation_overlay"] == {
        "commit": OBSERVATION_OVERLAY_COMMIT,
        "tree": OBSERVATION_OVERLAY_TREE,
    }
    assert target["component_files"]["strategy_actor"]["sha256"] == S11_SHA256
    assert target["component_files"]["order_sizing"] == {
        "path": "strategies/shared/order_sizing.py",
        "sha256": ORDER_SIZING_SHA256,
    }
    assert target["component_files"]["order_sizing_tests"] == {
        "path": "tests/test_order_sizing.py",
        "sha256": ORDER_SIZING_TEST_SHA256,
    }
    assert target["component_files"]["validation_observer"]["sha256"] == (
        OBSERVER_SHA256
    )
    assert target["component_files"]["validation_observer_tests"]["sha256"] == (
        TASK7_TEST_SHA256
    )
    assert target["allowed_overlay_diff"] == [
        {
            "base_sha256": S11_BASE_SHA256,
            "overlay_sha256": S11_SHA256,
            "path": ("strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py"),
            "status": "modified",
        },
        {
            "base_sha256": ORDER_SIZING_BASE_SHA256,
            "overlay_sha256": ORDER_SIZING_SHA256,
            "path": "strategies/shared/order_sizing.py",
            "status": "modified",
        },
        {
            "base_sha256": None,
            "overlay_sha256": OBSERVER_SHA256,
            "path": "strategies/shared/validation_observer.py",
            "status": "added",
        },
        {
            "base_sha256": ORDER_SIZING_TEST_BASE_SHA256,
            "overlay_sha256": ORDER_SIZING_TEST_SHA256,
            "path": "tests/test_order_sizing.py",
            "status": "modified",
        },
        {
            "base_sha256": None,
            "overlay_sha256": TASK7_TEST_SHA256,
            "path": "tests/test_s11_validation_observer.py",
            "status": "added",
        },
    ]


def test_checked_universe_is_ordered_hash_bound_and_count_is_derived() -> None:
    from ntv4.validation.adapters.s11_ns4dca import ordered_universe_sha256

    target = _checked_lock()["validation_targets"]["s11_ns4dca"]
    universe = target["ordered_universe"]
    instruments = tuple(universe["instrument_keys"])

    assert universe["derived_count"] == len(instruments) == 156
    assert len(set(instruments)) == len(instruments)
    assert instruments[0] == "BTC/USDT"
    assert tuple(universe["reference_instrument_keys"]) == ("BTC/USDT",)
    assert universe["sha256"] == ordered_universe_sha256(instruments)


def test_s11_adapter_parses_config_into_requirements_roles_and_streams() -> None:
    adapter, _target, _files = _fixture_adapter()

    requirements = adapter.data_requirements()

    assert tuple(item.instrument_key for item in requirements.instrument_selectors) == (
        "BTC/USDT",
        "1INCH/USDT",
        "ETH/USDT",
    )
    assert requirements.instrument_selectors[0].roles == (
        InstrumentRole.TRADABLE,
        InstrumentRole.REFERENCE,
    )
    assert requirements.instrument_selectors[1].roles == (InstrumentRole.TRADABLE,)
    assert requirements.instrument_selectors[2].roles == (InstrumentRole.TRADABLE,)
    assert len(requirements.streams) == 6
    assert {item.duration_ns for item in requirements.streams} == {
        "300000000000",
        "3600000000000",
    }
    assert tuple(item.minimum_observations for item in requirements.warmup[:3]) == (
        480,
        480,
        480,
    )
    assert tuple(item.minimum_observations for item in requirements.warmup[3:]) == (
        220,
        220,
        220,
    )
    assert requirements.strategy_extension.payload["fee"] == "0.001"
    assert requirements.strategy_extension.payload["max_open_trades"] == 15


def test_s11_descriptors_bind_real_components_dependencies_and_stage_order() -> None:
    adapter, _target, _files = _fixture_adapter()
    requirements = adapter.data_requirements()

    indicator, signal, entry_gate = adapter.pipeline_descriptors()
    observation = adapter.observation_contract()

    assert (
        indicator.implementation_identity.source_sha256
        != (_target["component_files"]["indicators"]["sha256"])
    )
    assert (
        signal.implementation_identity.source_sha256
        != (_target["component_files"]["signals"]["sha256"])
    )
    assert (
        entry_gate.actor_implementation_identity.source_sha256
        != (_target["component_files"]["strategy_actor"]["sha256"])
    )
    assert indicator.ordered_feature_ids == (
        "s11.indicators_5m",
        "s11.indicators_1h",
    )
    assert signal.required_feature_ids == indicator.ordered_feature_ids
    assert signal.ordered_signal_ids == (
        "dip_signal",
        "break_signal",
        "clucha_signal",
        "nfix39",
        "nfix29",
        "local_uptrend",
        "vwap",
        "nfi_44",
        "nfi_37",
        "nfi_7",
    )
    assert signal.selection_semantics.priority_order == tuple(
        reversed(signal.ordered_signal_ids)
    )
    assert signal.selection_semantics.fallback_signal_id == "dip_signal"
    assert entry_gate.ordered_gate_ids == EXPECTED_GATE_IDS
    assert entry_gate.outcome_schema.outcomes == (
        GateOutcome.PASS,
        GateOutcome.BLOCK,
        GateOutcome.NOT_APPLICABLE,
    )
    assert tuple(stage.component_id for stage in observation.stages) == (
        EXPECTED_ENTRY_STAGES
    )
    assert {
        stage.component_id: stage.component_kind for stage in observation.stages
    } == EXPECTED_STAGE_KINDS
    validate_pipeline_descriptors(requirements, indicator, signal, entry_gate)


def test_s11_gate_dependencies_project_pinned_actor_inputs_and_pre_entry_flow() -> None:
    adapter, _target, _files = _fixture_adapter()
    _indicator, _signal, entry_gate = adapter.pipeline_descriptors()

    actual = {
        (dependency.gate_id, dependency.dependency_kind, dependency.dependency_id)
        for dependency in entry_gate.dependencies
    }
    expected = {
        ("global_warmup", DependencyKind.ACTOR_STATE, "global_warmup_ready"),
        ("position_available", DependencyKind.GATE, "global_warmup"),
        ("position_available", DependencyKind.ACTOR_STATE, "position_available"),
        ("capacity", DependencyKind.GATE, "position_available"),
        ("capacity", DependencyKind.ACTOR_STATE, "capacity_available"),
        ("operator_pause", DependencyKind.GATE, "capacity"),
        ("operator_pause", DependencyKind.ACTOR_STATE, "operator_paused"),
        ("warmup", DependencyKind.GATE, "operator_pause"),
        ("warmup", DependencyKind.ACTOR_STATE, "symbol_warmup_ready"),
        ("g1", DependencyKind.GATE, "warmup"),
        ("g1", DependencyKind.ACTOR_STATE, "g1_enabled"),
        ("g1", DependencyKind.ACTOR_STATE, "btc_g1_bull"),
        ("g9", DependencyKind.GATE, "g1"),
        ("g9", DependencyKind.ACTOR_STATE, "g9_enabled"),
        ("g9", DependencyKind.ACTOR_STATE, "symbol_close_history"),
        ("g9", DependencyKind.ACTOR_STATE, "symbol_volume_history"),
        ("s13", DependencyKind.GATE, "g9"),
        ("s13", DependencyKind.ACTOR_STATE, "btc_ema200_bull"),
        ("s13", DependencyKind.SIGNAL, "clucha_signal"),
        ("s14", DependencyKind.GATE, "s13"),
        ("s14", DependencyKind.ACTOR_STATE, "btc_ema200_slope_pos"),
        ("s14", DependencyKind.SIGNAL, "nfix29"),
        ("liquidity", DependencyKind.GATE, "s14"),
        ("liquidity", DependencyKind.FEATURE, "s11.indicators_5m"),
        ("recovery", DependencyKind.GATE, "liquidity"),
        ("recovery", DependencyKind.ACTOR_STATE, "recovery_complete"),
        ("execution_path", DependencyKind.GATE, "recovery"),
        ("instrument_resolution", DependencyKind.GATE, "execution_path"),
        ("sizing", DependencyKind.GATE, "instrument_resolution"),
        ("precision", DependencyKind.GATE, "sizing"),
        ("minimum_quantity", DependencyKind.GATE, "precision"),
        ("minimum_notional", DependencyKind.GATE, "minimum_quantity"),
    }

    assert entry_gate.ordered_gate_ids == EXPECTED_GATE_IDS
    assert set(entry_gate.actor_state_ids) == {
        "btc_ema200_bull",
        "btc_ema200_slope_pos",
        "btc_g1_bull",
        "capacity_available",
        "g1_enabled",
        "g9_enabled",
        "global_warmup_ready",
        "operator_paused",
        "position_available",
        "recovery_complete",
        "symbol_close_history",
        "symbol_volume_history",
        "symbol_warmup_ready",
    }
    assert actual == expected
    assert (
        tuple(stage.component_id for stage in adapter.observation_contract().stages)
        == EXPECTED_ENTRY_STAGES
    )


def test_s11_fixture_characterizes_the_pinned_actor_control_flow() -> None:
    target, files = _fixture_source()
    actor_path = target["component_files"]["strategy_actor"]["path"]
    actor_source = files[actor_path].decode("utf-8")

    for fragment in EXPECTED_ACTOR_CHARACTERIZATION:
        assert fragment in actor_source


def test_s11_adapter_rejects_actor_source_that_breaks_characterization() -> None:
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source()
    actor_record = target["component_files"]["strategy_actor"]
    actor_path = actor_record["path"]
    changed = files[actor_path].replace(b"self._btc_g1_bull", b"self._btc_g1_bear")
    files[actor_path] = changed
    actor_record["sha256"] = _sha(changed)

    with pytest.raises(ValueError, match="actor characterization"):
        S11Ns4dcaAdapter.from_source_files(target, files)


def test_s11_simulation_contract_pins_engine_account_fee_latency_and_input_order() -> (
    None
):
    adapter, _target, _files = _fixture_adapter()
    requirements = adapter.data_requirements()

    simulation = adapter.simulation_requirements()

    assert simulation.account.to_dict() == {
        "venue": "BINANCE",
        "oms_type": "NETTING",
        "account_type": "CASH",
        "base_currency": "USDT",
        "starting_balance": "400",
        "allow_cash_borrowing": False,
        "frozen_account": False,
        "leverage": "1",
    }
    assert simulation.engine.to_dict() == {
        "use_random_ids": False,
        "use_position_ids": True,
        "routing": False,
        "honor_reduce_only": True,
        "internal_message_queue": True,
        "bar_execution": True,
        "adaptive_high_low_ordering": False,
        "trade_execution": False,
        "liquidity_consumption": False,
        "queue_position": False,
    }
    assert simulation.fill_model.to_dict() == {
        "probability_fill_on_limit": "1",
        "probability_slippage": "0",
        "random_seed": 0,
        "use_market_order_acks": False,
        "price_protection": False,
    }
    assert simulation.fee_model.to_dict() == {
        "model_id": "maker_taker",
        "maker_fee": "0.001",
        "taker_fee": "0.001",
    }
    assert simulation.latency.to_dict() == {
        "base_ns": "0",
        "insert_ns": "0",
        "update_ns": "0",
        "cancel_ns": "0",
    }
    ordered = tuple(item.stream_id for item in simulation.input_order)
    assert ordered == tuple(
        item.stream_id
        for item in sorted(
            requirements.streams,
            key=lambda item: (
                0 if item.duration_ns == "3600000000000" else 1,
                item.instrument_key,
            ),
        )
    )
    validate_simulation_requirements(simulation, requirements)


def test_s11_input_order_contract_projects_the_approved_total_order() -> None:
    adapter, _target, _files = _fixture_adapter()

    total_order = adapter.input_total_order_contract()
    simulation = adapter.simulation_requirements()

    assert total_order["schema_version"] == "nt-v4-input-total-order/v1"
    assert total_order["key_fields"] == [
        "ts_init",
        "interval_priority",
        "instrument_id",
        "source_sequence",
    ]
    assert total_order["interval_priorities"] == {"1h": 0, "5m": 1}
    assert total_order["source_sequence_semantics"] == "normalized_row_sequence"
    assert [
        (item["interval_priority"], item["instrument_id"], item["stream_id"])
        for item in total_order["stream_order"]
    ] == [
        (0, "1INCHUSDT.BINANCE", "1inch_usdt_1h"),
        (0, "BTCUSDT.BINANCE", "btc_usdt_1h"),
        (0, "ETHUSDT.BINANCE", "eth_usdt_1h"),
        (1, "1INCHUSDT.BINANCE", "1inch_usdt_5m"),
        (1, "BTCUSDT.BINANCE", "btc_usdt_5m"),
        (1, "ETHUSDT.BINANCE", "eth_usdt_5m"),
    ]
    assert [item["flattened_priority"] for item in total_order["stream_order"]] == (
        list(range(6))
    )
    assert [item.to_dict() for item in simulation.input_order] == [
        {
            "priority": item["flattened_priority"],
            "stream_id": item["stream_id"],
        }
        for item in total_order["stream_order"]
    ]
    compact = adapter.simulation_lock_binding()["input_order"]
    assert compact["policy"] == (
        "ts-init-interval-priority-instrument-id-source-sequence/v1"
    )
    assert compact["key_fields"] == total_order["key_fields"]
    assert compact["interval_priorities"] == {"1h": 0, "5m": 1}
    assert compact["source_sequence_semantics"] == "normalized_row_sequence"
    assert compact["derived_stream_count"] == len(total_order["stream_order"])
    assert len(compact["sha256"]) == 64


def test_s11_input_order_sorts_resolved_nautilus_ids_not_selector_keys() -> None:
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source_with_universe(["BTC", "S", "SAHARA"])
    adapter = S11Ns4dcaAdapter.from_source_files(target, files)

    assert tuple(
        selector.instrument_key
        for selector in adapter.data_requirements().instrument_selectors
    ) == ("BTC/USDT", "S/USDT", "SAHARA/USDT")
    assert [
        item["instrument_id"]
        for item in adapter.input_total_order_contract()["stream_order"]
        if item["interval_priority"] == 0
    ] == [
        "BTCUSDT.BINANCE",
        "SAHARAUSDT.BINANCE",
        "SUSDT.BINANCE",
    ]


def test_s11_source_and_contract_tampering_fail_closed() -> None:
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    adapter, target, files = _fixture_adapter()
    config_path = target["component_files"]["strategy_config"]["path"]
    changed_files = dict(files)
    changed_files[config_path] += b"# tampered\n"

    with pytest.raises(ValueError, match="source SHA-256 mismatch"):
        S11Ns4dcaAdapter.from_source_files(target, changed_files)

    changed_target = copy.deepcopy(target)
    changed_target["contract_digests"]["signal_descriptor_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="contract digest mismatch"):
        adapter.validate_target_contract(changed_target)


def _descriptor_provenance(adapter) -> dict[str, str]:
    indicator, signal, entry_gate = adapter.pipeline_descriptors()
    return {
        "indicator_implementation": (indicator.implementation_identity.source_sha256),
        "indicator_configuration": indicator.configuration_digest,
        "signal_implementation": signal.implementation_identity.source_sha256,
        "signal_configuration": signal.configuration_digest,
        "gate_implementation": (entry_gate.actor_implementation_identity.source_sha256),
        "observation_configuration": (
            adapter.observation_contract().configuration_digest
        ),
        "observation_implementation": (
            adapter.observation_contract().observer_source_sha256
        ),
    }


@pytest.mark.parametrize(
    ("role", "changed_fields"),
    [
        (
            "strategy_actor",
            {
                "indicator_implementation",
                "signal_implementation",
                "gate_implementation",
                "observation_implementation",
            },
        ),
        (
            "core_config",
            {
                "indicator_configuration",
                "signal_configuration",
                "gate_implementation",
            },
        ),
        (
            "indicators",
            {"indicator_implementation", "gate_implementation"},
        ),
        ("signals", {"signal_implementation", "gate_implementation"}),
        (
            "order_sizing",
            {"gate_implementation", "observation_implementation"},
        ),
        (
            "strategy_config",
            {
                "indicator_configuration",
                "signal_configuration",
                "gate_implementation",
                "observation_configuration",
            },
        ),
    ],
)
def test_s11_descriptor_provenance_binds_every_contributing_component(
    role: str,
    changed_fields: set[str],
) -> None:
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source()
    baseline = S11Ns4dcaAdapter.from_source_files(target, files)
    record = target["component_files"][role]
    path = record["path"]
    files[path] += b"\n# reviewed provenance mutation\n"
    record["sha256"] = _sha(files[path])

    changed = S11Ns4dcaAdapter.from_source_files(target, files)
    before = _descriptor_provenance(baseline)
    after = _descriptor_provenance(changed)

    assert {name for name in before if before[name] != after[name]}.issuperset(
        changed_fields
    )


def test_s11_observation_provenance_binds_actor_hook_callsites() -> None:
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source()
    baseline = S11Ns4dcaAdapter.from_source_files(target, files)
    actor_record = target["component_files"]["strategy_actor"]
    actor_path = actor_record["path"]
    files[actor_path] += b"\n# changed observation hook callsite\n"
    actor_record["sha256"] = _sha(files[actor_path])

    changed = S11Ns4dcaAdapter.from_source_files(target, files)

    assert (
        changed.observation_contract().observer_source_sha256
        != baseline.observation_contract().observer_source_sha256
    )


def test_s11_yaml_rejects_duplicate_keys_even_when_the_last_value_matches_lock() -> (
    None
):
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source()
    record = target["component_files"]["strategy_config"]
    path = record["path"]
    files[path] = files[path].replace(
        b"  fee: 0.001\n",
        b"  fee: 0.002\n  fee: 0.001\n",
    )
    record["sha256"] = _sha(files[path])

    with pytest.raises(ValueError, match="duplicate YAML key"):
        S11Ns4dcaAdapter.from_source_files(target, files)


def test_s11_yaml_preserves_exact_decimal_scalar_text() -> None:
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source()
    record = target["component_files"]["strategy_config"]
    path = record["path"]
    files[path] = files[path].replace(
        b"  fee: 0.001\n",
        b"  fee: 0.10000000000000001\n",
    )
    record["sha256"] = _sha(files[path])
    target["config_binding"]["fee"] = "0.10000000000000001"

    adapter = S11Ns4dcaAdapter.from_source_files(target, files)

    assert adapter.data_requirements().strategy_extension.payload["fee"] == (
        "0.10000000000000001"
    )
    assert adapter.simulation_requirements().fee_model.maker_fee == (
        "0.10000000000000001"
    )


@pytest.mark.parametrize(
    ("replacement", "message"),
    [
        (
            b"  venue: &venue binance\n  venue_copy: *venue\n",
            "YAML aliases are forbidden",
        ),
        (b"  fee: !!str 0.001\n", "explicit YAML tags are forbidden"),
        (b"  <<: {unused: value}\n", "YAML merge keys are forbidden"),
        (b"  7: unused\n", "YAML mapping keys must be strings"),
    ],
)
def test_s11_yaml_rejects_ambiguous_or_non_string_syntax(
    replacement: bytes,
    message: str,
) -> None:
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source()
    record = target["component_files"]["strategy_config"]
    original = files[record["path"]]
    if replacement.startswith(b"  venue:"):
        body = original.replace(b"  venue: binance\n", replacement)
    elif replacement.startswith(b"  fee:"):
        body = original.replace(b"  fee: 0.001\n", replacement)
    else:
        body = original.replace(b"strategy:\n", b"strategy:\n" + replacement)
    _replace_fixture_config(target, files, body)

    with pytest.raises(ValueError, match=message):
        S11Ns4dcaAdapter.from_source_files(target, files)


@pytest.mark.parametrize(
    ("probe", "message"),
    [
        (b"#" + b"x" * 300_000 + b"\n", "YAML byte limit exceeded"),
        (
            b"  resource_probe:\n" + b"".join(b"  - value\n" for _ in range(5000)),
            "YAML node limit exceeded",
        ),
        (b"  resource_probe: " + b"x" * 20_000 + b"\n", "YAML scalar limit exceeded"),
    ],
)
def test_s11_yaml_enforces_resource_bounds(probe: bytes, message: str) -> None:
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source()
    record = target["component_files"]["strategy_config"]
    original = files[record["path"]]
    body = (
        original + probe
        if probe.startswith(b"#")
        else original.replace(b"strategy:\n", b"strategy:\n" + probe)
    )
    _replace_fixture_config(target, files, body)

    with pytest.raises(ValueError, match=message):
        S11Ns4dcaAdapter.from_source_files(target, files)


def test_s11_yaml_depth_limit_never_leaks_recursion_error() -> None:
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source()
    record = target["component_files"]["strategy_config"]
    nested = "leaf"
    for _ in range(500):
        nested = "{child: " + nested + "}"
    probe = f"  resource_probe: {nested}\n".encode()
    body = files[record["path"]].replace(b"strategy:\n", b"strategy:\n" + probe)
    _replace_fixture_config(target, files, body)

    with pytest.raises(ValueError, match="YAML depth limit exceeded"):
        S11Ns4dcaAdapter.from_source_files(target, files)


@pytest.mark.parametrize(
    ("field_name", "scalar", "bound_value", "message"),
    [
        ("fee", "1e1001", "1" + "0" * 1001, "decimal exponent limit exceeded"),
        ("fee", "0." + "1" * 1025, "0." + "1" * 1025, "decimal digit limit exceeded"),
        ("fee", ".inf", None, "must be a finite decimal value"),
        ("initial_equity", "true", None, "must be a finite decimal value"),
    ],
)
def test_s11_yaml_rejects_unbounded_or_nonfinite_decimals(
    field_name: str,
    scalar: str,
    bound_value: str | None,
    message: str,
) -> None:
    from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter

    target, files = _fixture_source()
    record = target["component_files"]["strategy_config"]
    path = record["path"]
    old_scalar = "0.001" if field_name == "fee" else "400.0"
    body = files[path].replace(
        f"  {field_name}: {old_scalar}\n".encode(),
        f"  {field_name}: {scalar}\n".encode(),
    )
    _replace_fixture_config(target, files, body)
    if bound_value is not None:
        target["config_binding"][field_name] = bound_value

    with pytest.raises(ValueError, match=message):
        S11Ns4dcaAdapter.from_source_files(target, files)


@pytest.mark.parametrize(
    ("getter_name", "attribute_name", "poisoned_value"),
    [
        ("data_requirements", "source_binding_id", "poisoned-source/v1"),
        ("pipeline_descriptors", "pipeline_id", "poisoned.pipeline/v1"),
        ("observation_contract", "strategy_adapter_id", "poisoned_adapter/v1"),
        ("simulation_requirements", "random_seed", 999),
    ],
)
def test_s11_adapter_getters_reconstruct_fresh_contracts(
    getter_name: str,
    attribute_name: str,
    poisoned_value: object,
) -> None:
    adapter, _target, _files = _fixture_adapter()
    expected, _target, _files = _fixture_adapter()
    getter = getattr(adapter, getter_name)
    expected_getter = getattr(expected, getter_name)
    first = getter()
    expected_value = expected_getter()
    if getter_name == "pipeline_descriptors":
        object.__setattr__(first[0], attribute_name, poisoned_value)
        second = getter()
        assert second is not first
        assert second[0] is not first[0]
        assert second[0].to_dict() == expected_value[0].to_dict()
    else:
        object.__setattr__(first, attribute_name, poisoned_value)
        second = getter()
        assert second is not first
        assert second.to_dict() == expected_value.to_dict()


def test_reviewed_adapter_registry_creates_only_explicit_source_locked_adapters() -> (
    None
):
    from ntv4.validation.adapters import build_reviewed_adapter_registry
    from ntv4.validation.registry import SourceLock

    target, files = _fixture_source()
    registry = build_reviewed_adapter_registry(
        s11_target=target,
        s11_source_files=files,
    )

    assert registry.ids == ("synthetic_portable/v1", "s11_ns4dca/v1")
    for registry_id in registry.ids:
        source_lock = registry.resolve(registry_id).source_lock
        assert (
            registry.create(
                registry_id,
                expected_source_lock=source_lock,
            ).adapter_id
            == registry_id
        )
    with pytest.raises(KeyError, match="unknown registry ID"):
        registry.create("unknown_adapter/v1")
    s11_lock = registry.resolve("s11_ns4dca/v1").source_lock
    with pytest.raises(ValueError, match="source-lock mismatch"):
        registry.create(
            "s11_ns4dca/v1",
            expected_source_lock=SourceLock(s11_lock.source_id, "0" * 64),
        )


def test_attested_adapter_registry_dispatch_is_owned_by_adapter_package() -> None:
    from ntv4.validation.adapters import build_attested_adapter_registry

    target, files = _fixture_source()
    registry = build_attested_adapter_registry(
        target=target,
        source_files=files,
    )

    assert registry.ids == ("synthetic_portable/v1", "s11_ns4dca/v1")
    unknown = copy.deepcopy(target)
    unknown["adapter_id"] = "unreviewed/v1"
    with pytest.raises(ValueError, match="unreviewed adapter ID"):
        build_attested_adapter_registry(target=unknown, source_files=files)


def test_reviewed_adapter_registry_snapshots_mutable_s11_inputs() -> None:
    from ntv4.validation.adapters import build_reviewed_adapter_registry

    target, files = _fixture_source()
    registry = build_reviewed_adapter_registry(
        s11_target=target,
        s11_source_files=files,
    )
    exposed = registry.resolve("s11_ns4dca/v1")
    source_lock = exposed.source_lock
    target["adapter_id"] = "attacker/v1"
    files.clear()
    object.__setattr__(exposed.factory, "target_document", b"{}")

    created = registry.create(
        "s11_ns4dca/v1",
        expected_source_lock=source_lock,
    )

    assert created.adapter_id == "s11_ns4dca/v1"


def test_reviewed_adapter_registry_pins_synthetic_module_class_binding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ntv4.validation.adapters.synthetic as synthetic_module
    from ntv4.validation.adapters import build_reviewed_adapter_registry

    target, files = _fixture_source()
    expected_type = synthetic_module.SyntheticValidationAdapter
    registry = build_reviewed_adapter_registry(
        s11_target=target,
        s11_source_files=files,
    )
    source_lock = registry.resolve("synthetic_portable/v1").source_lock

    class Substitute:
        adapter_id = "synthetic_portable/v1"

    monkeypatch.setattr(synthetic_module, "SyntheticValidationAdapter", Substitute)

    created = registry.create(
        "synthetic_portable/v1",
        expected_source_lock=source_lock,
    )

    assert type(created) is expected_type


def test_reviewed_adapter_registry_rejects_synthetic_class_code_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ntv4.validation.adapters.synthetic as synthetic_module
    from ntv4.validation.adapters import build_reviewed_adapter_registry

    target, files = _fixture_source()
    registry = build_reviewed_adapter_registry(
        s11_target=target,
        s11_source_files=files,
    )
    source_lock = registry.resolve("synthetic_portable/v1").source_lock

    def substituted_init(self) -> None:
        self.substituted = True

    monkeypatch.setattr(
        synthetic_module.SyntheticValidationAdapter,
        "__init__",
        substituted_init,
    )

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create(
            "synthetic_portable/v1",
            expected_source_lock=source_lock,
        )


@pytest.mark.parametrize("public_path", ("resolve", "create"))
def test_reviewed_adapter_registry_rejects_synthetic_data_descriptor_injection(
    monkeypatch: pytest.MonkeyPatch,
    public_path: str,
) -> None:
    from ntv4.validation.adapters import build_reviewed_adapter_registry
    from ntv4.validation.adapters.synthetic import SyntheticValidationAdapter

    target, files = _fixture_source()
    registry = build_reviewed_adapter_registry(
        s11_target=target,
        s11_source_files=files,
    )
    source_lock = registry.resolve("synthetic_portable/v1").source_lock

    class InjectedDescriptor:
        def __get__(self, instance, owner):
            del instance, owner
            return "0" * 64

        def __set__(self, instance, value) -> None:
            del instance, value

    monkeypatch.setattr(
        SyntheticValidationAdapter,
        "_source_sha256",
        InjectedDescriptor(),
        raising=False,
    )

    with pytest.raises(ValueError, match="runtime binding"):
        if public_path == "resolve":
            registry.resolve(
                "synthetic_portable/v1",
                expected_source_lock=source_lock,
            )
        else:
            registry.create(
                "synthetic_portable/v1",
                expected_source_lock=source_lock,
            )


@pytest.mark.parametrize(
    "registry_id",
    ["synthetic_portable/v1", "s11_ns4dca/v1"],
)
def test_reviewed_adapter_registry_rejects_live_factory_helper_substitution(
    monkeypatch: pytest.MonkeyPatch,
    registry_id: str,
) -> None:
    import ntv4.validation.adapters as adapters_module
    from ntv4.validation.adapters import build_reviewed_adapter_registry

    target, files = _fixture_source()
    registry = build_reviewed_adapter_registry(
        s11_target=target,
        s11_source_files=files,
    )
    source_lock = registry.resolve(registry_id).source_lock

    monkeypatch.setattr(
        adapters_module,
        "_verify_factory_source_locks",
        lambda _locks: None,
    )

    with pytest.raises(ValueError, match="runtime binding"):
        registry.create(registry_id, expected_source_lock=source_lock)


def test_reviewed_adapter_registry_reconstructs_every_created_adapter() -> None:
    from ntv4.validation.adapters import build_reviewed_adapter_registry

    target, files = _fixture_source()
    registry = build_reviewed_adapter_registry(
        s11_target=target,
        s11_source_files=files,
    )

    for registry_id in registry.ids:
        source_lock = registry.resolve(registry_id).source_lock
        first = registry.create(registry_id, expected_source_lock=source_lock)
        second = registry.create(registry_id, expected_source_lock=source_lock)

        assert first is not second
        assert first.data_requirements() is not second.data_requirements()
        assert (
            first.data_requirements().to_dict() == second.data_requirements().to_dict()
        )


def test_s11_adapter_source_does_not_duplicate_universe_or_derived_count() -> None:
    source = REPO / "ntv4" / "validation" / "adapters" / "s11_ns4dca.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))

    integers = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and type(node.value) is int
    }
    instrument_sequence_literals = tuple(
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.List, ast.Tuple))
        and len(node.elts) > 20
        and all(
            isinstance(item, ast.Constant)
            and type(item.value) is str
            and item.value.endswith("/USDT")
            for item in node.elts
        )
    )

    assert 156 not in integers
    assert instrument_sequence_literals == ()


def test_checked_contract_digests_are_sha256_and_task9_parity_remains_pending() -> None:
    target = _checked_lock()["validation_targets"]["s11_ns4dca"]

    assert set(target["contract_digests"]) == {
        "data_requirements_sha256",
        "entry_gate_descriptor_sha256",
        "indicator_descriptor_sha256",
        "observation_contract_sha256",
        "signal_descriptor_sha256",
        "simulation_requirements_sha256",
    }
    assert all(
        len(value) == 64 and set(value) <= set("0123456789abcdef")
        for value in target["contract_digests"].values()
    )
    assert target["real_engine_parity"] == {
        "owner_task": "V4-2B.1-Task-9",
        "required": True,
        "status": "pending",
    }
    input_order = target["simulation_requirements"]["input_order"]
    assert input_order["policy"] == (
        "ts-init-interval-priority-instrument-id-source-sequence/v1"
    )
    assert input_order["key_fields"] == [
        "ts_init",
        "interval_priority",
        "instrument_id",
        "source_sequence",
    ]
    assert input_order["interval_priorities"] == {"1h": 0, "5m": 1}
    assert input_order["source_sequence_semantics"] == "normalized_row_sequence"
    assert (
        input_order["derived_stream_count"]
        == 2 * target["ordered_universe"]["derived_count"]
    )
    assert len(input_order["sha256"]) == 64
