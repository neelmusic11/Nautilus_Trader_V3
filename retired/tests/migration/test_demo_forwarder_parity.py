"""BP-003 — DemoParityStrategy forwarder-migration parity gate (LD-22).

Proves the composed-service + forwarder migration of the demo parity fixture is
behavior-preserving: the pre-migration 4-mixin class (frozen verbatim in
``_demo_parity_strategy_v1_frozen.DemoParityStrategyV1``) and the post-migration
class (composed services + forwarder mixins; ``_demo_parity_strategy.
DemoParityStrategy``) produce IDENTICAL traces under LD-22 strict equality when
run through ``ParityRunner`` against the synthetic catalog at
``tests/migration/data/``.

This is the v1-vs-v2 backstop for the demo template migration. The scaffold
``strategies/demo_strategy/DemoStrategy_NT.py`` is validated by import/MRO/
scaffold-gen tests (it is not harness-runnable); this fixture — which mirrors the
template's wiring and IS harness-runnable — carries the trade-equality proof.

Run (both repos mounted; PYTHONPATH spans NT-V3 + Nautilus_Strategies)::

  docker run --rm \
    -v /home/neelesh/Nautilus_Strategies:/work -v /home/neelesh/NT-V3:/nt \
    -w /nt -e PYTHONPATH=/nt:/work -e NT_V3_NS_STRATEGIES_DIR=/work/strategies \
    --entrypoint python nt-v3-nautilus-runner-test:latest \
    -m pytest tests/migration/test_demo_forwarder_parity.py -q
"""
from __future__ import annotations

from pathlib import Path

from tests.migration._demo_parity_strategy import (
    DemoParityStrategy,
    DemoParityStrategyConfig,
)
from tests.migration._demo_parity_strategy_v1_frozen import (
    DemoParityStrategyV1,
    DemoParityStrategyConfig as DemoParityStrategyConfigV1,
)
from tests.migration._parity_harness import (
    ParityRunner,
    ParityTrace,
    assert_ld22_equality,
)

CATALOG_DIR = Path(__file__).parent / "data"
SYMBOLS = ("BTCUSDT-PERP", "ETHUSDT-PERP")


def _run(strategy_cls, config_cls) -> ParityTrace:
    config = config_cls(
        strategy_id="PARITY-DEMO-001",
        order_id_tag="PARITY-DEMO",
        universe=SYMBOLS,
    )
    return ParityRunner(
        strategy_cls,
        strategy_config=config,
        catalog_dir=CATALOG_DIR,
        symbols=SYMBOLS,
    ).run()


def test_demo_v1_vs_v2_forwarder_parity_zero_drift() -> None:
    """LD-22: the 4-mixin v1 and the composed-service+forwarder v2 produce
    byte-identical traces. Drift must be zero."""
    trace_v1 = _run(DemoParityStrategyV1, DemoParityStrategyConfigV1)
    trace_v2 = _run(DemoParityStrategy, DemoParityStrategyConfig)

    # Sanity: both actually processed bars (non-empty gate trace), no trades
    # (stub alpha), matching starting balance — the same expected shape as the
    # self-parity gate.
    assert isinstance(trace_v1, ParityTrace) and isinstance(trace_v2, ParityTrace)
    assert len(trace_v1.gate_decisions) > 0 and len(trace_v2.gate_decisions) > 0
    assert trace_v1.entry_events == () and trace_v2.entry_events == ()
    assert trace_v1.exit_events == () and trace_v2.exit_events == ()
    assert trace_v1.starting_balance_usdt == trace_v2.starting_balance_usdt

    assert_ld22_equality(trace_v1, trace_v2)


def test_frozen_v1_baseline_is_still_the_4_mixin_chain() -> None:
    """Guard (R1-B): the parity gate only has teeth because v1 and v2 genuinely
    differ. If a future edit "helpfully" migrates the frozen v1 onto the
    forwarders too, the gate above becomes vacuous (v2-vs-v2, always passes).
    Pin the frozen baseline to the deprecated 4-mixin chain + no v2 marker."""
    base_names = {b.__name__ for b in DemoParityStrategyV1.__mro__}
    assert {
        "OrderLifecycleMixin", "PositionMetadataMixin",
        "SLGateMixin", "DailyPnLKillMixin",
    } <= base_names, (
        "the frozen v1 baseline must keep the 4 deprecated mixins — it appears to "
        "have been migrated, which makes test_demo_v1_vs_v2_forwarder_parity vacuous"
    )
    assert not hasattr(DemoParityStrategyV1, "_NTV3_COMPOSED_SERVICES"), (
        "the frozen v1 baseline must NOT declare the composed-service marker"
    )
