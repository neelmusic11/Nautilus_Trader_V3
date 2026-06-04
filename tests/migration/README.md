# `tests/migration/` — Phase B.1.T4 parity test scaffold

Per **canonical plan §5.1.4** (LD-22, LD-34): a Pytest-driven backtest
harness that runs both v1 and v2 strategy code against the last 30d
catalog, records per-bar gate decisions + entry/exit timestamps + PnL,
and asserts the LD-22 strict equality rules:

- per-bar gate decisions match 100%
- every entry/exit `timestamp+symbol+side` matches
- PnL within 1bp on last 30d

## Status

**SCAFFOLD STUB** — empty files with locked architecture in docstrings.
Implementation lands in a subsequent session per
[`project_b1_t4_handover.md`](../../../.claude/projects/-home-neelesh/memory/project_b1_t4_handover.md).

## File map

| Path | Status | Purpose |
|---|---|---|
| `__init__.py` | stub | Package marker + B1.T4 context |
| `_parity_harness.py` | stub | `ParityTrace`, `ParityRunner`, `assert_ld22_equality` (library) |
| `_demo_parity_strategy.py` | stub | Purpose-built minimal Strategy for self-parity (canonical mixin chain + production-side stubs) |
| `test_demo_strategy_parity.py` | stub | Self-parity test — runs demo twice, asserts zero drift |
| `test_strategy_parity_template.py.template` | scaffold | Copy-target for B.2 / B.3 / D.0.2 per-strategy migrations |
| `data/__init__.py` | scaffold | Catalog data marker |
| `data/generate_synthetic_catalog.py` | stub | Generator for the tiny synthetic catalog committed to the repo |

## Locked architecture decisions (operator-confirmed 2026-06-04)

See [project_b1_t4_handover.md](../../../.claude/projects/-home-neelesh/memory/project_b1_t4_handover.md) for the full Decision D1–D10 table and acceptance criteria. Brief:

- **D1 — Self-parity** as the first green run (demo run twice, assert 0 drift)
- **D2 — NT-core BacktestEngine** as the backtest driver
- **D3 — Tiny synthetic catalog** committed to repo (2 symbols × 3 days × 5m bars)
- **D4 — Demo stub alpha** stays as-is (harness handles 0 trades)
- **D5 — Gate recording** on demo-enabled gates: G1, G9, G7, REG-V11
- **D6 — Realised PnL** on closed positions + final equity
- **D7 — Cross-repo strategy import** via extended `tests/conftest.py` (sys.path)
- **D8 — First-run equality scope**: per-bar gates equal; PnL drift = 0.0; entry/exit lists empty
- **D9 — Per-strategy template** at ~30 LoC with `STRATEGY_V1`/`STRATEGY_V2`/`CATALOG_PATH` placeholders
- **D10 — Un-populated template fails LOUDLY** with `AssertionError` listing missing placeholders
- **D-extra — Purpose-built parity strategy** uses canonical 4-mixin chain (OrderLifecycleMixin + PositionMetadataMixin + SLGateMixin + DailyPnLKillMixin + Strategy) but stubs PG/NUI/force-exit/BTC/bnb-check

## Reference

- Spec: canonical plan §5.1.4 + §5.1.8 mini-acceptance gate
- BacktestEngine pattern: `nautilus_core/examples/backtest/example_01_load_bars_from_custom_csv/`
- Mixin chain: `Nautilus_Strategies/strategies/shared/{order_lifecycle_mixin,position_metadata_mixin,sl_gate_mixin,daily_pnl_kill_mixin}.py`
- Discipline: `NT-V3/CLAUDE.md §1` — 2×2 review mandatory before merge
