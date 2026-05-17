---
title: catalog_utils module
category: code-module
source-file: ../../../../strategy_actor/shared/catalog_utils.py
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
float-violations: []
open-todos: 1
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/catalog_utils.py]]

## Purpose
Wraps NT's `ParquetDataCatalog`, `StreamingFeatherWriter`, `DataBackendSession`, and `BarDataWrangler` into a unified, try/except-guarded API for production data persistence. Implements AL-P2-CAT-002..008.

## Responsibilities
**Primary**: Provide `init_catalog`, `catalog_write_bars`, `catalog_query_bars`, `catalog_write_funding_rates`, `streaming_writer_factory`, `backend_session_factory`, `wrangle_bars_from_df`.
**Secondary**: Provide `register_custom_signal_types` stub placeholder for AL-P2-CAT-010.

## Dependencies
**stdlib**: `logging`, `pathlib.Path`, `typing.Any`
**nautilus-core**: `ParquetDataCatalog`, `StreamingFeatherWriter`, `DataBackendSession`, `BarDataWrangler`, `Bar`, `TradeTick`, `register_serializable_type` (all lazy imports, guarded with try/except)
**third-party**: none
**local**: none

## Public interface

| Function | Purpose | Returns |
|---|---|---|
| `init_catalog(catalog_path)` | Init `ParquetDataCatalog`; creates dir | `ParquetDataCatalog\|None` |
| `catalog_write_bars(catalog, bars)` | Write `Bar` objects to catalog | `int` (count written) |
| `catalog_write_trade_ticks(catalog, trades)` | Write `TradeTick` objects | `int` |
| `catalog_query_bars(catalog, instrument_id, start, end, bar_type)` | Query bars by instrument and time range | `list[Bar]` |
| `catalog_query_trade_ticks(catalog, instrument_id, start, end)` | Query trade ticks | `list[TradeTick]` |
| `catalog_write_funding_rates(catalog, funding_rates)` | Write custom funding rate data | `int` |
| `streaming_writer_factory(catalog_path, rotation_mode)` | Create `StreamingFeatherWriter` | writer or None |
| `backend_session_factory(catalog_path)` | Create `DataBackendSession` | session or None |
| `wrangle_bars_from_df(df, instrument, bar_spec)` | Convert OHLCV DataFrame to `Bar` objects | `list[Bar]` |
| `register_custom_signal_types()` | Register custom `@customdataclass` signal types | None (stub) |

## Nautilus Trader integration
All NT imports are lazy (inside function bodies) with `ImportError` catch. If NT persistence module not installed, functions return `None`/`[]`/`0` with WARNING log — no hard dependency for strategies that don't use catalog features.

`catalog_query_bars`: tries `catalog.bars(**kwargs)` first (newer NT), falls back to `catalog.query(Bar, **kwargs)` (older API).

## State management
None — pure utility functions, no module-level state.

## Data access
- Writes/reads Parquet files in the specified `catalog_path` directory via NT's `ParquetDataCatalog`.
- `StreamingFeatherWriter` writes Feather-format event audit files.
- `DataBackendSession` enables streaming queries for large datasets.

## Configuration
All paths passed as arguments. No env vars or config files.

## Financial data types
None. Operates on NT data objects (`Bar`, `TradeTick`, etc.) — not raw financial values.

## Error handling
All functions wrap NT calls in `try/except Exception`; log WARNING on failure; return safe default (`None`, `[]`, `0`). `ImportError` for lazy imports returns `None`/`[]` with WARNING log.

## Known issues
- `register_custom_signal_types` is a stub — logs a placeholder message. `signal_types.py` does not exist yet; actual registration must be wired when that module is created.
- `backend_session_factory` note in source: `DataBackendSession` is deprecated in newer NT versions.

## ⚠️ Open TODOs
1. `register_custom_signal_types` — placeholder, not yet wired to actual signal types

## Test coverage
Test file: MISSING.
Untested: catalog write/read round-trip, API version fallback (`bars` vs `query`), import failure graceful degradation, `wrangle_bars_from_df` with real instrument.
