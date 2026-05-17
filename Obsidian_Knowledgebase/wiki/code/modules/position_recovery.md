---
title: position_recovery module
category: code-module
source-file: ../../../../strategy_actor/shared/position_recovery.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [signing, symbol_normalization]
linked-db: [live_trades]
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: ["RecoveredOpenTrade.qty:float", "RecoveredOpenTrade.entry_price:float", "query_binance_open_futures_symbols:float(positionAmt) comparison — financial values stored as float in dataclass"]
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/position_recovery.py]]

## Purpose
Provides NT-native external order claim builders and a PG-backed `live_trades` recovery fallback for strategies that need to re-discover open positions after a container restart.

## The EXTERNAL position problem
On restart, NT's `LiveExecutionEngine` reconciles positions via `generate_position_status_reports`. A reconciled fill without a matching local order triggers `get_external_order_claim(instrument_id)`. If no strategy claims the instrument, NT tags the position `StrategyId("EXTERNAL")`, which is then invisible to `cache.positions_open(strategy_id=self.id)` forever.

The NT-native fix is `StrategyConfig.external_order_claims` — a list of `InstrumentId` registered at boot before reconciliation runs (`trader.py:435`). Any venue position for a claimed instrument is re-tagged with the claiming strategy's id.

## Responsibilities
**Primary**: Build `external_order_claims` lists via `futures_claims_for_symbols`, `spot_claims_for_symbols`, `query_binance_open_futures_symbols` + `futures_claims_from_venue_symbols`.
**Secondary**: PG-backed fallback via `load_open_positions_from_pg` for cases where an NT claim miss leaves a position stranded.

## Dependencies
**stdlib**: `hashlib`, `hmac`, `json`, `time`, `urllib.parse`, `urllib.request`, `dataclasses.dataclass`, `typing.{Iterable, Optional}`
**nautilus-core**: `InstrumentId` (try/except guarded — safe outside NT container)
**third-party**: none
**local**: none (uses stdlib HMAC/urllib directly rather than [[signing]] module)

## Public interface

### Claim-list builders
| Function | Purpose | Returns |
|---|---|---|
| `futures_claims_for_symbols(symbols, *, futures_symbol_map=None)` | Build `InstrumentId` list for known USDT-M futures universe | `list[InstrumentId]` |
| `spot_claims_for_symbols(symbols)` | Build `InstrumentId` list for USDT spot universe | `list[InstrumentId]` |
| `futures_claims_from_venue_symbols(venue_symbols)` | Convert raw Binance symbols (`"BTCUSDT"`) to `InstrumentId` (`"BTCUSDT-PERP.BINANCE"`) | `list[InstrumentId]` |

All three are deduplicated and return `[]` if `InstrumentId` not importable.

### Dynamic universe
`query_binance_open_futures_symbols(api_key, api_secret, base_url, *, timeout=5.0, recv_window_ms=10000) -> list[str]`

- Calls Binance `GET /fapi/v2/positionRisk` (signed with HMAC-SHA256 via stdlib)
- Returns raw venue symbols (e.g. `"BTCUSDT"`, `"1000PEPEUSDT"`) where `positionAmt ≠ 0.0`
- Failures (network, auth, JSON) return `[]` — safe for strategies to treat as "no claims"
- Used by V1C/V1.2 whose universe is only known at runtime (dynamic G9 filter)

### PG fallback
`load_open_positions_from_pg(pg_conn, strategy_id, *, min_qty=0.0) -> list[RecoveredOpenTrade]`

- Queries `live_trades WHERE strategy_id = %s AND status = 'open' AND qty > %s`
- Returns `list[RecoveredOpenTrade]` ordered by `entry_ts DESC`
- Returns `[]` on any error (no raise)

### `RecoveredOpenTrade` dataclass (frozen)
| Field | Type | Notes |
|---|---|---|
| `symbol` | `str` | Canonical symbol |
| `side` | `str` | Binance fill side `"buy"`/`"sell"` |
| `pos_dir` | `int` | 1 = long, -1 = short |
| `qty` | `float` | Position size in base units |
| `entry_price` | `float` | Fill price |
| `entry_ts_ns` | `int` | Nanosecond timestamp from PG `entry_ts` |
| `nt_position_id` | `str\|None` | NT PositionId value if recorded |

## Nautilus Trader integration
`futures_claims_for_symbols` / `spot_claims_for_symbols` / `futures_claims_from_venue_symbols` return `list[InstrumentId]` suitable for `StrategyConfig.external_order_claims`. This list must be passed at strategy config time (before `node.start()`).

## State management
None — pure functions. All state managed by caller.

## Data access
- `query_binance_open_futures_symbols`: `GET /fapi/v2/positionRisk` (Binance REST; no [[signing]] module — uses stdlib urllib + HMAC directly)
- `load_open_positions_from_pg`: reads `live_trades` table via passed `pg_conn`

## Configuration
Binance credentials and base_url passed as arguments to `query_binance_open_futures_symbols`.

## ⚠️ Financial data types — CRITICAL violations
- `RecoveredOpenTrade.qty: float` — position size in base units; CRITICAL: should be `Decimal`
- `RecoveredOpenTrade.entry_price: float` — fill price; CRITICAL: should be `Decimal`
- `load_open_positions_from_pg`: `float(qty or 0.0)` and `float(entry_price or 0.0)` — explicit float cast on financial values from DB
- `query_binance_open_futures_symbols`: `float(rec.get("positionAmt", 0))` — used only for `!= 0.0` comparison, not stored; WARNING-level

The `RecoveredOpenTrade` dataclass is used for recovery purposes to re-seed strategy state — any downstream sizing computations inherit the float imprecision from these fields.

## Error handling
- `query_binance_open_futures_symbols`: bare `except Exception: return []` on both network and JSON parse. Intentionally swallows all errors.
- `load_open_positions_from_pg`: `except Exception: return []` on query failure. Per-row try/except skips malformed rows.
- All claim builders: `if InstrumentId is None: return []` guard.

## Known issues
- `RecoveredOpenTrade.qty` and `.entry_price` are `float` — CRITICAL violation for financial precision.
- Uses stdlib `hmac`/`urllib` for Binance signing rather than the shared [[signing]] module — minor inconsistency.

## Test coverage
Test file: MISSING.
Untested: futures_symbol_map transform, dynamic universe query, PG query failure path, float-to-EXTERNAL tag recovery flow, `futures_claims_from_venue_symbols` with 1000X prefix symbols.
