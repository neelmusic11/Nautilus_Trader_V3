"""Purpose-built minimal Strategy for parity-harness self-parity test — STUB.

Per the operator-locked architecture decision (2026-06-04 session):

  "Ship `tests/migration/_demo_parity_strategy.py` — a thin Strategy
  subclass that uses the shared mixin chain + canonical gate stack but
  stubs PG/NUI/force-exit/BTC/bnb-check. Zero NS-side changes; harness
  ships self-contained; real B.2 PRs use the real strategy classes."

Mixin chain (canonical MRO from DemoStrategy_NT.py):

  OrderLifecycleMixin      # 1st: 16-event super()-chain logger
  PositionMetadataMixin    # 2nd: NT-native metadata keyed by PositionId
  SLGateMixin              # 3rd: G2/S13/S14/REG-V11/G9-LIQ/VSCORE/GAMMA/G-VWAP
  DailyPnLKillMixin        # 4th: daily -X% drawdown kill arithmetic
  Strategy                 # 5th: NT base class (always last)

All four mixins are stdlib-only at import time (no PG/NUI/runner deps);
the production-side coupling is at runtime in the init methods.

Stubbed surfaces (skipped in this purpose-built strategy):

  - init_nui_and_pg()      — production-side bridge; stub to None
  - register_force_exit_callback() — production-side hook; stub to noop
  - BTC 1h bar subscription — production-side; not needed when G1 is mocked
  - assert_bnb_burn_disabled() — production-side; stub to True
  - b0_enter_phase1()      — Phase D scope; stub to noop
  - SQLite db_path         — set to ":memory:" or skipped

What IS exercised (the harness's purpose):

  - super().on_start() through the full MRO chain (proves mixin order)
  - _init_order_lifecycle / _init_metadata_mixin / _daily_pnl_kill_reset_baseline
    inits run (proves the mixin inits don't crash without production-side wiring)
  - on_bar dispatch with a deterministic alpha (proves the harness records
    per-bar decisions)
  - Gate-decision recording surface (G1, G9, G7, REG-V11 — the ones demo enables)
  - Deterministic entry/exit emission via a hook the harness can wire

Cross-repo imports: this stub needs ``tests/conftest.py`` to be extended
with ``sys.path.insert(0, "/home/neelesh/Nautilus_Strategies/strategies")``
so ``from shared.order_lifecycle_mixin import OrderLifecycleMixin`` resolves.

STATUS: SCAFFOLD STUB. See
``~/.claude/projects/-home-neelesh/memory/project_b1_t4_handover.md``
for the implementation plan + acceptance criteria.
"""
from __future__ import annotations

# Real implementation lands in subsequent session per the locked scaffold plan.

_STUB_MSG = (
    "_demo_parity_strategy.py is a B1.T4 scaffold stub; "
    "see project_b1_t4_handover.md for the implementation brief."
)


class DemoParityStrategy:
    """Stub. Real implementation will subclass NT-core Strategy + canonical mixins."""

    def __init__(self, *args, **kwargs) -> None:
        raise NotImplementedError(_STUB_MSG)
