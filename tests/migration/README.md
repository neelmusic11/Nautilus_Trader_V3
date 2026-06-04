# `tests/migration/` — Phase B.1.T4 parity test scaffold

Per **canonical plan §5.1.4** (LD-22, LD-34): a Pytest-driven backtest
harness that runs both v1 and v2 strategy code against the last 30d
catalog, records per-bar gate decisions + entry/exit timestamps + PnL,
and asserts the LD-22 strict equality rules:

- per-bar gate decisions match 100%
- every entry/exit `timestamp+symbol+side` matches
- PnL within 1bp on last 30d

## Status

**Implemented (2026-06-04).** The harness + self-parity test are
operational on this branch. Per-strategy parity tests for B.2 / B.3 /
D.0.2 migrations copy `test_strategy_parity_template.py.template` and
populate the five required placeholders. See
[`project_b1_t4_handover.md`](../../../.claude/projects/-home-neelesh/memory/project_b1_t4_handover.md)
for the locked architecture decisions + audit history.

## File map

| Path | Kind | Purpose |
|---|---|---|
| `__init__.py` | package | Module marker + B1.T4 context docstring |
| `_parity_harness.py` | library | `ParityTrace`, `ParityRunner`, `assert_ld22_equality` |
| `_demo_parity_strategy.py` | library | Purpose-built minimal Strategy for self-parity (canonical mixin chain + production-side stubs) |
| `conftest.py` | fixture | Session preflight: NS-dir check + autouse synthetic-catalog regen (xdist-aware) |
| `test_demo_strategy_parity.py` | test | Self-parity test — runs demo twice, asserts zero drift |
| `test_catalog_matches_generator.py` | test | CI gate that committed CSVs match the generator's output (catches generator/CSV drift) |
| `test_template_placeholders.py` | test | Unit test for the per-strategy template's loud-fail behaviour |
| `test_strategy_parity_template.py.template` | template | Copy-target for B.2 / B.3 / D.0.2 per-strategy migrations |
| `data/__init__.py` | package | Catalog data marker |
| `data/generate_synthetic_catalog.py` | tool | Deterministic generator for the synthetic catalog committed to the repo |
| `data/BTCUSDT-PERP_5m.csv` | data | Synthetic 3-day × 5m bars (864 rows) |
| `data/ETHUSDT-PERP_5m.csv` | data | Synthetic 3-day × 5m bars (864 rows) |

## Environment overrides

- **`NT_V3_PARITY_LOG_LEVEL`** — defaults to `ERROR`. Set to `DEBUG` /
  `INFO` when debugging a strategy that crashes during `on_start` and
  the harness otherwise reports it as "gate_decisions is empty" with
  no traceback. Read at `ParityRunner.__init__` time (env mutation
  between two `run()` calls in the same process is ignored).
- **`NT_V3_NS_STRATEGIES_DIR`** — points at the
  `Nautilus_Strategies/strategies/` directory if the default sibling
  path doesn't apply (e.g. CI checkout layout). Used by both
  `tests/conftest.py` (path insert) and `tests/migration/conftest.py`
  (preflight check).

## Locked architecture decisions (operator-confirmed 2026-06-04)

See [project_b1_t4_handover.md](../../../.claude/projects/-home-neelesh/memory/project_b1_t4_handover.md) for the full Decision D1–D10 table and acceptance criteria. Brief:

- **D1 — Self-parity** as the first green run (demo run twice, assert 0 drift)
- **D2 — NT-core BacktestEngine** as the backtest driver
- **D3 — Tiny synthetic catalog** committed to repo (2 symbols × 3 days × 5m bars)
- **D4 — Demo stub alpha** stays as-is (harness handles 0 trades)
- **D5 — Gate recording** on demo-enabled gates: G1, G9, G7, REG-V11
- **D6 — Realised + unrealised PnL** at end-of-run + final equity
- **D7 — Cross-repo strategy import** via extended `tests/conftest.py` (sys.path)
- **D8 — First-run equality scope**: per-bar gates equal; PnL drift = 0.0; entry/exit lists empty
- **D9 — Per-strategy template** with `STRATEGY_V1` / `STRATEGY_V2` / `STRATEGY_CONFIG_V1` / `STRATEGY_CONFIG_V2` / `CATALOG_PATH` placeholders (split to handle real v1→v2 config-shape divergence)
- **D10 — Un-populated template fails LOUDLY** with `AssertionError` listing missing placeholders
- **D-extra — Purpose-built parity strategy** uses canonical 4-mixin chain (OrderLifecycleMixin + PositionMetadataMixin + SLGateMixin + DailyPnLKillMixin + Strategy) but stubs PG/NUI/force-exit/BTC/bnb-check

## Entry/exit trace wiring (for B.2 / B.3 / D.0.2 migration authors)

Per-strategy parity tests require both v1 and v2 strategies to populate
three trace lists from the strategy's lifecycle events. The harness
reads them after `engine.run()` returns:

```python
class MyMigratedStrategy(OrderLifecycleMixin, ..., Strategy):
    def __init__(self, config):
        super().__init__(config)
        # Three trace lists — populate from on_event / on_order_filled.
        self.gate_trace: list[dict] = []
        self.entry_trace: list[dict] = []
        self.exit_trace: list[dict] = []

    def _process_bar(self, canon: str, bar: Bar) -> None:
        # Record gate state every bar regardless of entry/exit.
        self.gate_trace.append({
            "bar_ts_ns": int(bar.ts_event),
            "symbol": canon,
            "g1_ok": self._g1_ok(),
            # ... other gates ...
        })
        # ... strategy logic ...

    def on_order_filled(self, event):
        # Entry fills append to entry_trace; exit fills to exit_trace.
        if event.client_order_id.value in self._pending_entry_ctx:
            self.entry_trace.append({
                "ts_ns": int(event.ts_event),
                "symbol": str(event.instrument_id.symbol),
                "side": event.order_side.name,
            })
        elif event.client_order_id.value in self._pending_exit_ctx:
            self.exit_trace.append({
                "ts_ns": int(event.ts_event),
                "symbol": str(event.instrument_id.symbol),
                "side": event.order_side.name,
            })
```

Required keys on each entry/exit dict: `ts_ns: int`, `symbol: str`,
`side: str`. Extra keys are allowed but must be deterministic (the
strict-equality assertion compares the dicts as-is).

## Reference

- Spec: canonical plan §5.1.4 + §5.1.8 mini-acceptance gate
- BacktestEngine pattern: `nautilus_core/examples/backtest/example_01_load_bars_from_custom_csv/`
- Mixin chain: `Nautilus_Strategies/strategies/shared/{order_lifecycle_mixin,position_metadata_mixin,sl_gate_mixin,daily_pnl_kill_mixin}.py`
- Discipline: `NT-V3/CLAUDE.md §1` — 2×2 review mandatory before merge
