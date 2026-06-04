"""Parity harness library — STUB (B1.T4 scaffold).

The harness library drives two strategy runs (v1 and v2) through NT-core's
BacktestEngine against the same catalog data, records the per-run trace, and
asserts LD-22 strict equality.

Locked architecture (decided in 2026-06-04 session before implementation):

  D1 "First green run" semantic        — Self-parity (run demo twice, assert 0 drift)
  D2 Backtest driver                   — NT-core BacktestEngine
  D3 Catalog data                      — Tiny synthetic catalog committed to repo
  D4 Demo strategy alpha               — Existing stubs; harness must handle 0 trades cleanly
  D5 Gate-decision recording           — Subset of canonical gates demo enables
                                         (G1 BTC SMA, G9 volume filter, G7 volume sort,
                                         REG-V11 regime size)
  D6 PnL granularity                   — Realised PnL on closed positions + final equity
  D7 Cross-repo strategy import        — Extend tests/conftest.py with NS strategies path
  D8 Equality scope on first run       — Per-bar gates equal; PnL drift = 0.0; entry/exit
                                         lists empty (stub alpha)
  D9 Per-strategy template shape       — ~30-LoC file with STRATEGY_V1/STRATEGY_V2/CATALOG
                                         placeholders + assert_ld22_equality call
  D10 Un-populated template behaviour  — Loud AssertionError listing un-populated
                                         placeholders (per feedback_skip_in_acceptance_gates_is_silent_failure)
  D-extra (operator-locked):           — Use `_demo_parity_strategy.py` purpose-built
                                         minimal Strategy that uses canonical 4-mixin
                                         chain + stubs PG/NUI/force-exit/BTC/bnb-check.

Public API (planned):

  ``class ParityTrace``: dataclass with fields ``gate_decisions: list[dict]``,
  ``entry_events: list[dict]``, ``exit_events: list[dict]``, ``final_pnl: float``,
  ``final_equity: float``.

  ``class ParityRunner``: takes strategy class + strategy config + catalog path,
  spins NT-core BacktestEngine, returns ParityTrace.

  ``def assert_ld22_equality(trace_a: ParityTrace, trace_b: ParityTrace) -> None``:
  raises AssertionError on any drift per LD-22 strict equality rules
  (per-bar gates 100%, entry/exit timestamp+symbol+side, PnL within 1bp).

Reference: see ``nautilus_core/examples/backtest/example_01_load_bars_from_custom_csv/``
for the canonical BacktestEngine setup pattern (engine.add_venue +
engine.add_instrument + BarDataWrangler + engine.add_data + engine.add_strategy
+ engine.run + engine.dispose).
"""
from __future__ import annotations

# The full implementation lands in a subsequent session per the locked
# scaffold plan. See ~/.claude/projects/-home-neelesh/memory/project_b1_t4_handover.md.

_SCAFFOLD_NOT_IMPLEMENTED = (
    "tests/migration/_parity_harness.py is a B1.T4 scaffold stub. "
    "The library has not been implemented yet. See "
    "~/.claude/projects/-home-neelesh/memory/project_b1_t4_handover.md "
    "for the locked architecture and the next-session pickup brief."
)


def _not_implemented(_name: str) -> None:
    raise NotImplementedError(_SCAFFOLD_NOT_IMPLEMENTED + f" Called: {_name}.")


class ParityTrace:
    """Stub. Real implementation per session handover."""

    def __init__(self, *args, **kwargs) -> None:
        _not_implemented("ParityTrace.__init__")


class ParityRunner:
    """Stub. Real implementation per session handover."""

    def __init__(self, *args, **kwargs) -> None:
        _not_implemented("ParityRunner.__init__")

    def run(self) -> ParityTrace:
        _not_implemented("ParityRunner.run")
        raise AssertionError("unreachable")


def assert_ld22_equality(
    trace_a: ParityTrace,  # noqa: ARG001
    trace_b: ParityTrace,  # noqa: ARG001
) -> None:
    """Stub. Real implementation per session handover."""
    _not_implemented("assert_ld22_equality")
