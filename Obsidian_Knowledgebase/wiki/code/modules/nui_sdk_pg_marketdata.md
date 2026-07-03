---
title: nui/sdk/pg_marketdata module
category: code-module
source-file: ../../../../nui/sdk/pg_marketdata.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: nui-sdk
language: python
status: active
layer: sdk
linked-code: []
linked-db: [candles, candles_5m, funding_rates, market_caps]
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: ["OHLCV values: float() cast from PG rows — indicator data, not financial transactions"]
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../nui/sdk/pg_marketdata.py]]

## Purpose
PostgreSQL market data reads for all strategies. Replaces SQLite reads in S6, S1, and S11 strategies. All functions open a fresh connection, execute a single query, close, and return — no persistent connections.

## Responsibilities
**Primary**: Provide per-strategy warm-up and calibration data loaders: candles (S6, S1, S11), funding rates (S6, S1), market caps (S6), 5m bars (S11).
**Secondary**: Timestamp conversion from PG `timestamptz` (aware datetime) → integer nanoseconds.

## Dependencies
**stdlib**: `logging`, `datetime.timezone`
**nautilus-core**: none
**third-party**: `psycopg2`, `pandas`
**local**: none

## Public interface

### `_ts_to_ns(ts) -> int`
Converts psycopg2 `datetime` (aware) to nanoseconds. None → 0. Adds UTC tzinfo if naive.

### S6 — AdaptiveTrend V11 HO
| Function | Purpose | Returns |
|---|---|---|
| `load_candles_warmup(dsn, symbols, venue, timeframe, max_bars)` | Recent OHLCV bars per symbol for buffer warmup | `dict[symbol, DataFrame]` |
| `load_candles_for_calibration(dsn, venue, timeframe, since_ns, until_ns)` | All symbols for calibration over a time range | `DataFrame` |
| `load_funding_rates(dsn, max_rows_per_sym=250)` | Most recent N funding rows per symbol | `list[tuple(symbol, ts_ns, rate)]` |
| `load_market_caps(dsn, limit=10000)` | Most recent market cap rows | `DataFrame` |

### S1 — VisionDonchian
| Function | Purpose | Returns |
|---|---|---|
| `load_candles_s1(dsn, db_path_unused, max_bars)` | Universe discovery (DISTINCT symbols, 60d window) + DataFrame stub | `(set[str], DataFrame)` |
| `load_candles_s1_per_symbol(dsn, symbol, venue, timeframe, max_bars, until_ns)` | 1h bars for single symbol | `DataFrame` |
| `load_first_bar_per_symbol_s1(dsn, venue, timeframe)` | Earliest ts_ns per symbol for RC1 filter | `dict[symbol, int]` |
| `load_funding_rates_s1(dsn, lookback_days=720)` | Rolling funding rates for G2 gate | `DataFrame[symbol, ts_ns, rate]` |

### S11 — Newstrategy4dca
| Function | Purpose | Returns |
|---|---|---|
| `load_candles_s11_btc_1h(dsn, limit=300)` | BTC 1h close prices for S13/S14 gates | `list[tuple(ts_ns, close)]` |
| `load_candles_s11_1h_pair(dsn, symbol, limit)` | 1h OHLCV for single pair | `list[tuple(ts_ns, o, h, l, c, v)]` |
| `load_candles_s11_5m_pair(dsn, symbol, limit)` | 5m OHLCV for single pair (from `candles_5m`) | `list[tuple]` |
| `has_5m_candles(dsn)` | Check whether `candles_5m` has any rows | `bool` |

## Performance notes
- `load_candles_s1` and `load_first_bar_per_symbol_s1`: issue `SET LOCAL statement_timeout = '60s'` before the slow DISTINCT/GROUP BY query (overrides the global 10s). Needed for large hypertables at concurrent strategy boot.
- `load_candles_s1`: uses a 60-day rolling window for universe discovery (avoids full-table DISTINCT scan that would exceed default timeout).

## Nautilus Trader integration
None — pure PG data readers.

## State management
None — each function opens a fresh connection and closes in `finally`.

## Data access
PG tables:
| Table | Queries | Used by |
|---|---|---|
| `candles` | SELECT by symbol/venue/timeframe + time range | S6, S1, S11 |
| `candles_5m` | SELECT by symbol/venue | S11 |
| `funding_rates` | SELECT with ROW_NUMBER window function | S6, S1 |
| `market_caps` | SELECT ORDER BY date DESC LIMIT | S6 |

## Configuration
All parameters passed as function arguments. Connection config: timeout=3s, statement_timeout=10s (60s override for slow queries).

## ⚠️ Financial data types
OHLCV values coerced to `float()` from PG rows (e.g. `float(close_price)`). These are market data/indicator values, not financial transaction values. **WARNING-level** float use — appropriate for candle data.

## Error handling
All functions raise on PG failure — `raises on failure so strategy startup logs clearly if data cannot be loaded` (per module docstring). The `finally: conn.close()` pattern ensures connections are always released even on exception.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: 60-day discovery window filtering, `has_5m_candles` when table empty, `until_ns` gate for S1, timezone handling for naive timestamps.
