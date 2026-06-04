"""Failure-mode tests for the parity harness library (R3-EG-4).

The self-parity test exercises the happy path. This file exercises every
``AssertionError`` raise in ``_parity_harness.py`` so a future refactor
can't accidentally relax one of the loud-fail boundaries to a silent
no-op.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.migration._demo_parity_strategy import (
    DemoParityStrategy,
    DemoParityStrategyConfig,
)
from tests.migration._parity_harness import (
    ParityRunner,
    ParityTrace,
    _check_trace_consistency,
    assert_ld22_equality,
)

CATALOG_DIR = Path(__file__).resolve().parent / "data"
SYMBOLS = ("BTCUSDT-PERP", "ETHUSDT-PERP")


def _good_config() -> DemoParityStrategyConfig:
    return DemoParityStrategyConfig(
        strategy_id="PARITY-DEMO-001",
        order_id_tag="PARITY-DEMO",
        universe=SYMBOLS,
    )


# ── ParityRunner.__init__ fail-fast paths ──────────────────────────────────


def test_missing_strategy_cls_raises_with_template_pointer() -> None:
    with pytest.raises(AssertionError) as ei:
        ParityRunner(
            None,
            strategy_config=_good_config(),
            catalog_dir=CATALOG_DIR,
        )
    msg = str(ei.value)
    assert "strategy_cls" in msg
    assert "placeholders" in msg
    assert "skip" in msg.lower() and "xfail" in msg.lower()


def test_missing_strategy_config_raises() -> None:
    with pytest.raises(AssertionError) as ei:
        ParityRunner(
            DemoParityStrategy,
            strategy_config=None,
            catalog_dir=CATALOG_DIR,
        )
    assert "strategy_config" in str(ei.value)


def test_missing_catalog_dir_raises() -> None:
    with pytest.raises(AssertionError) as ei:
        ParityRunner(
            DemoParityStrategy,
            strategy_config=_good_config(),
            catalog_dir=None,
        )
    assert "catalog_dir" in str(ei.value)


def test_unknown_dangling_policy_raises() -> None:
    with pytest.raises(AssertionError) as ei:
        ParityRunner(
            DemoParityStrategy,
            strategy_config=_good_config(),
            catalog_dir=CATALOG_DIR,
            dangling_policy="boom",  # type: ignore[arg-type]
        )
    assert "dangling_policy" in str(ei.value)
    assert "'raise'" in str(ei.value)


def test_nonexistent_catalog_dir_raises() -> None:
    with pytest.raises(AssertionError) as ei:
        ParityRunner(
            DemoParityStrategy,
            strategy_config=_good_config(),
            catalog_dir="/nonexistent/path/that/will/never/exist",
        )
    assert "Catalog directory does not exist" in str(ei.value)


def test_duplicate_symbols_raises() -> None:
    with pytest.raises(AssertionError) as ei:
        ParityRunner(
            DemoParityStrategy,
            strategy_config=DemoParityStrategyConfig(
                strategy_id="PARITY-DEMO-001",
                order_id_tag="PARITY-DEMO",
                universe=("BTCUSDT-PERP", "BTCUSDT-PERP", "ETHUSDT-PERP"),
            ),
            catalog_dir=CATALOG_DIR,
            symbols=("BTCUSDT-PERP", "BTCUSDT-PERP", "ETHUSDT-PERP"),
        )
    assert "duplicates" in str(ei.value)


def test_unknown_symbol_factory_raises() -> None:
    with pytest.raises(AssertionError) as ei:
        ParityRunner(
            DemoParityStrategy,
            strategy_config=DemoParityStrategyConfig(
                strategy_id="PARITY-DEMO-001",
                order_id_tag="PARITY-DEMO",
                universe=("UNKNOWN-PERP",),
            ),
            catalog_dir=CATALOG_DIR,
            symbols=("UNKNOWN-PERP",),
        )
    msg = str(ei.value)
    assert "No instrument factory registered" in msg
    assert "UNKNOWN-PERP" in msg


def test_universe_mismatch_raises() -> None:
    with pytest.raises(AssertionError) as ei:
        ParityRunner(
            DemoParityStrategy,
            strategy_config=DemoParityStrategyConfig(
                strategy_id="PARITY-DEMO-001",
                order_id_tag="PARITY-DEMO",
                universe=("BTCUSDT-PERP",),
            ),
            catalog_dir=CATALOG_DIR,
            symbols=("BTCUSDT-PERP", "ETHUSDT-PERP"),
        )
    msg = str(ei.value)
    assert "disagree" in msg
    assert "BTCUSDT-PERP" in msg and "ETHUSDT-PERP" in msg


# ── _check_trace_consistency paths ─────────────────────────────────────────


def test_trace_consistency_zero_pnl_returns_quietly() -> None:
    _check_trace_consistency(
        gate_decisions=({"k": 1},),
        entry_events=(),
        exit_events=(),
        final_pnl=0.0,
        strategy_name="Demo",
        dangling_policy="raise",
    )


def test_trace_consistency_both_empty_with_pnl_raises() -> None:
    with pytest.raises(AssertionError) as ei:
        _check_trace_consistency(
            gate_decisions=({"k": 1},),
            entry_events=(),
            exit_events=(),
            final_pnl=10.0,
            strategy_name="Demo",
            dangling_policy="raise",
        )
    assert "both entry_events and exit_events are empty" in str(ei.value)


def test_trace_consistency_half_wired_raises_on_raise_policy() -> None:
    with pytest.raises(AssertionError) as ei:
        _check_trace_consistency(
            gate_decisions=({"k": 1},),
            entry_events=({"ts_ns": 1, "symbol": "X", "side": "BUY"},),
            exit_events=(),  # half-wired
            final_pnl=10.0,
            strategy_name="Demo",
            dangling_policy="raise",
        )
    assert "exit_events is empty" in str(ei.value)


def test_trace_consistency_half_wired_tolerated_under_include_policy() -> None:
    # Should NOT raise — dangling_policy != "raise" means open positions
    # carry through with no exit event, which is a legitimate scenario.
    _check_trace_consistency(
        gate_decisions=({"k": 1},),
        entry_events=({"ts_ns": 1, "symbol": "X", "side": "BUY"},),
        exit_events=(),
        final_pnl=10.0,
        strategy_name="Demo",
        dangling_policy="include",
    )


# ── assert_ld22_equality input validation ──────────────────────────────────


def _make_trace(**overrides) -> ParityTrace:
    defaults = {
        "gate_decisions": ({"k": 1},),
        "entry_events": (),
        "exit_events": (),
        "realised_pnl": 0.0,
        "unrealised_pnl": 0.0,
        "final_equity": 400.0,
        "starting_balance_usdt": 400.0,
    }
    defaults.update(overrides)
    return ParityTrace(**defaults)


def test_ld22_equality_rejects_non_parity_trace_args() -> None:
    with pytest.raises(AssertionError) as ei:
        assert_ld22_equality(_make_trace(), object())  # type: ignore[arg-type]
    assert "requires ParityTrace instances" in str(ei.value)


def test_ld22_equality_detects_gate_drift() -> None:
    a = _make_trace(gate_decisions=({"k": 1},))
    b = _make_trace(gate_decisions=({"k": 2},))
    with pytest.raises(AssertionError) as ei:
        assert_ld22_equality(a, b)
    assert "gate-decision drift" in str(ei.value)


def test_ld22_equality_detects_entry_drift() -> None:
    a = _make_trace(entry_events=({"ts_ns": 1, "symbol": "X", "side": "BUY"},))
    b = _make_trace(entry_events=())
    with pytest.raises(AssertionError) as ei:
        assert_ld22_equality(a, b)
    assert "entry-event drift" in str(ei.value)


def test_ld22_equality_detects_pnl_drift_above_1bp() -> None:
    a = _make_trace(realised_pnl=0.0)
    b = _make_trace(realised_pnl=1.0)  # 25 bp of 400 starting balance
    with pytest.raises(AssertionError) as ei:
        assert_ld22_equality(a, b)
    assert "realised PnL drift exceeds 1 bp" in str(ei.value)


def test_ld22_equality_tolerates_pnl_drift_under_1bp() -> None:
    # 0.01 USDT drift on 400 USDT base = 0.25 bp; under 1bp threshold.
    a = _make_trace(realised_pnl=0.0)
    b = _make_trace(realised_pnl=0.01)
    assert_ld22_equality(a, b)


def test_ld22_equality_detects_starting_balance_disagreement() -> None:
    a = _make_trace(starting_balance_usdt=400.0)
    b = _make_trace(starting_balance_usdt=500.0)
    with pytest.raises(AssertionError) as ei:
        assert_ld22_equality(a, b)
    assert "starting_balance_usdt disagrees" in str(ei.value)


# ── Template copy-and-edit workflow (R3-RT-6) ──────────────────────────────


def test_template_4_of_5_populated_still_loud_fails() -> None:
    """Per R3-RT-6: simulating "copy template + populate 4 of 5 placeholders +
    run" must still surface the remaining unpopulated placeholder loudly.
    """
    import importlib.util
    import sys as _sys
    from importlib.machinery import SourceFileLoader

    template_path = (
        Path(__file__).resolve().parent / "test_strategy_parity_template.py.template"
    )
    name = "tests.migration._template_partial_under_test"
    loader = SourceFileLoader(name, str(template_path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    _sys.modules[name] = module
    try:
        loader.exec_module(module)
        # Populate 4 of 5 — leave CATALOG_PATH unpopulated.
        module.STRATEGY_V1 = object  # type: ignore[attr-defined]
        module.STRATEGY_V2 = object  # type: ignore[attr-defined]
        module.STRATEGY_CONFIG_V1 = object()  # type: ignore[attr-defined]
        module.STRATEGY_CONFIG_V2 = object()  # type: ignore[attr-defined]
        # CATALOG_PATH stays None.

        # The module's local _check_placeholders reads its own module
        # globals — but we monkeypatched the module's attrs; we need to
        # call the function such that it reads the patched values. The
        # function uses bare names (closure-bound at definition time on
        # the module), so reload the function bindings.
        with pytest.raises(AssertionError) as ei:
            # Manually re-run the check with the current module state.
            module._check_placeholders()
        msg = str(ei.value)
        assert "CATALOG_PATH" in msg
        # The 4 populated ones should NOT be listed:
        for populated in (
            "STRATEGY_V1", "STRATEGY_V2", "STRATEGY_CONFIG_V1", "STRATEGY_CONFIG_V2",
        ):
            # Tolerate them appearing in the explanatory text but not in
            # the leading "not populated: X, Y" list.
            leading = msg.split("Fill in the five")[0]
            assert populated not in leading, (
                f"{populated} was populated but still listed as unpopulated: {msg}"
            )
    finally:
        _sys.modules.pop(name, None)
