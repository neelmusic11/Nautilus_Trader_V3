"""Self-parity demo run — Phase B.1 mini-acceptance gate (§5.1.8).

Runs ``_demo_parity_strategy.DemoParityStrategy`` TWICE through
``_parity_harness.ParityRunner`` against the tiny synthetic catalog at
``tests/migration/data/``, then calls ``assert_ld22_equality`` on the
two traces. Drift must be zero (same code, same data → deterministic).

Per locked decision D1 (project_b1_t4_handover.md): self-parity is the
first-green-run semantic. Real v1-vs-v2 parity tests live in per-strategy
files copied from ``test_strategy_parity_template.py.template`` during B.2 /
B.3 migrations.

This test does NOT use ``pytest.skip`` / ``pytest.xfail`` per
``feedback_skip_in_acceptance_gates_is_silent_failure.md``.
"""
from __future__ import annotations

from pathlib import Path

from tests.migration._demo_parity_strategy import (
    DemoParityStrategy,
    DemoParityStrategyConfig,
)
from tests.migration._parity_harness import (
    ParityRunner,
    ParityTrace,
    assert_ld22_equality,
)

CATALOG_DIR = Path(__file__).parent / "data"
SYMBOLS = ("BTCUSDT-PERP", "ETHUSDT-PERP")


def _build_config() -> DemoParityStrategyConfig:
    return DemoParityStrategyConfig(
        strategy_id="PARITY-DEMO-001",
        order_id_tag="PARITY-DEMO",
        universe=SYMBOLS,
    )


def _build_runner() -> ParityRunner:
    return ParityRunner(
        DemoParityStrategy,
        strategy_config=_build_config(),
        catalog_dir=CATALOG_DIR,
        symbols=SYMBOLS,
    )


def test_demo_self_parity_zero_drift() -> None:
    """Self-parity gate: demo strategy run twice produces identical traces."""
    trace_a = _build_runner().run()
    trace_b = _build_runner().run()

    # D8: first-run expected shape — non-empty gate trace, empty
    # entry/exit traces (stub alpha), zero PnL in both realised + unrealised.
    assert isinstance(trace_a, ParityTrace)
    assert isinstance(trace_b, ParityTrace)
    assert len(trace_a.gate_decisions) > 0, (
        "gate_decisions is empty — strategy never processed a bar; "
        "check the BacktestEngine + BarDataWrangler wiring and that the "
        "synthetic catalog CSVs exist under tests/migration/data/."
    )
    assert trace_a.entry_events == (), (
        f"stub alpha must emit no entry orders; got {trace_a.entry_events!r}"
    )
    assert trace_a.exit_events == (), (
        f"stub alpha must emit no exit orders; got {trace_a.exit_events!r}"
    )
    # Use abs(<1e-9) instead of strict ``== 0.0`` so the test doesn't flake
    # on a Money / Decimal round-trip that emits -0.0 or 1e-16 from the
    # MARGIN account balance with zero positions.
    assert abs(trace_a.realised_pnl) < 1e-9, (
        f"realised_pnl must be ~0.0 with no trades; got {trace_a.realised_pnl!r}"
    )
    assert abs(trace_a.unrealised_pnl) < 1e-9, (
        f"unrealised_pnl must be ~0.0 with no trades; got {trace_a.unrealised_pnl!r}"
    )
    assert trace_a.starting_balance_usdt == trace_b.starting_balance_usdt, (
        "Both runs must carry the same starting balance on the trace."
    )

    # LD-22 strict equality between the two identical runs.
    assert_ld22_equality(trace_a, trace_b)
