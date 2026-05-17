---
title: custom_statistics module
category: code-module
source-file: ../../../../strategy_actor/shared/custom_statistics.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: []
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: ["_total_funding_pnl:float", "pnl values coerced to float via _coerce_numeric_series"]
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/custom_statistics.py]]

## Purpose
Provides two custom `PortfolioStatistic` implementations for Nautilus Trader's analysis layer: funding-adjusted Sharpe and regime-conditional Sharpe.

## Responsibilities
**Primary**: Implement `FundingAdjustedSharpe` (funding PnL added per-trade before Sharpe computation) and `RegimeConditionalSharpe` (per-regime bucketed Sharpe breakdown).
**Secondary**: Provide `normalize_regime_bucket` (regime label normalisation) and `_coerce_numeric_series` (input normalisation from numpy/dict/iterable).

## Dependencies
**stdlib**: `math`, `statistics`, `collections.abc.Iterable`, `typing.Any`
**nautilus-core**: `nautilus_trader.analysis.statistic.PortfolioStatistic` (try/except guarded — falls back to stub if NT not available for tests)
**third-party**: none
**local**: none

## Public interface

### `normalize_regime_bucket(raw_state: str | None) -> str`
Maps regime state labels to canonical buckets: `"bull"` (A/B/BULL), `"bear"` (C/D/BEAR), `"range"` (RANGE/SIDEWAYS), `"unknown"` (anything else). Case-insensitive.

### `FundingAdjustedSharpe(PortfolioStatistic)`
Adjusts each trade's PnL by a per-trade share of the strategy's total funding PnL before computing Sharpe.

- `set_total_funding_pnl(total_funding_pnl)` — Set the total funding PnL; coerced to float.
- `calculate_from_realized_pnls(realized_pnls)` — Returns funding-adjusted Sharpe (float) or None if < 2 trades.
- Formula: `adjusted_pnl[i] = pnl[i] + total_funding_pnl / n_trades`; then standard Sharpe.

### `RegimeConditionalSharpe(PortfolioStatistic)`
Computes per-regime Sharpe values and returns their mean.

- `set_regime_pnls(regime_pnls: dict[str, list[float]] | None)` — Set per-regime PnL lists; normalises regime labels via `normalize_regime_bucket`.
- `regime_sharpes() -> dict[str, float]` — Returns last computed per-bucket Sharpe dict.
- `calculate_from_realized_pnls(realized_pnls)` — Computes Sharpe per bucket; caches in `_last_regime_sharpes`; returns `fmean` of all bucket Sharpes, or None if all empty.

## Nautilus Trader integration
Both classes inherit from `PortfolioStatistic` — registered with NT's analysis layer. The try/except guard on the import allows running the module in unit tests without the NT runtime.

## State management
| Attribute | Type | Owner |
|---|---|---|
| `_total_funding_pnl` | `float` | FundingAdjustedSharpe |
| `_regime_pnls` | `dict[str, list[float]]` | RegimeConditionalSharpe |
| `_last_regime_sharpes` | `dict[str, float]` | RegimeConditionalSharpe |

## Data access
None.

## Configuration
None.

## ⚠️ Financial data types
All PnL values are `float` — these are statistical/analysis computation inputs, not financial transaction values. **WARNING-level** (analysis-layer float use, not internal-state financial representation).

## Error handling
- `_coerce_numeric_series`: skips None values and unparseable values silently.
- `set_total_funding_pnl`: coerces to float with fallback to 0.0 on TypeError/ValueError.
- `_sharpe`: returns None on insufficient data (< 2 values) or zero stdev.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: `normalize_regime_bucket` all branches, `FundingAdjustedSharpe` funding spread across trades, `RegimeConditionalSharpe` multi-bucket mean, NT runtime fallback stub.
