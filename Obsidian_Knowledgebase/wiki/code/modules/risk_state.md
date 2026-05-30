---
title: risk_state module
category: code-module
source-file: ../../../../strategy_actor/shared/risk_state.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: []
linked-db: [risk_state_table]
linked-bugs: [R-002]
linked-tests: []
linked-strategy: []
float-violations: ["peak_equity:DOUBLE PRECISION in DB schema", "load_peak:return_float(row[0])", "save_peak:float(peak)"]
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/risk_state.py]]

## Purpose
Persists a strategy's `peak_equity` (equity high-water mark) and `halted` (kill-switch flag) to PostgreSQL so that container restarts do not reset the circuit-breaker baseline to the wrong value.

## Responsibilities
**Primary**: Read and write two fields (`peak_equity`, `halted`) for a given `strategy_id` from/to the `risk_state` PostgreSQL table using UPSERT semantics.
**Secondary**: Maintain a process-wide lazy psycopg2 connection with a threading lock; never raise to callers (fail-safe returns fallback values on any PG error).

## Problem this solves
Without persistence, a container restart resets `_peak_equity = initial_equity` and the drawdown circuit breaker measures from the wrong baseline. Example: equity was $12,500 (HWM), restarts to $10,000, dips to $9,500 — real 24% drawdown from HWM appears as only −5% and the kill-switch is deaf.

## Dependencies
**stdlib**: `logging`, `os`, `threading`, `time`, `pathlib.Path`, `typing.Any`
**nautilus-core**: none
**third-party**: `psycopg2` (lazy import via `_get_conn`)
**local**: none

## Public interface

### `load_peak(strategy_id: str, *, fallback: float) -> float`
Returns persisted HWM or `fallback` on any failure. Never raises.
- Queries `SELECT peak_equity FROM risk_state WHERE strategy_id = %s`
- Returns `float(fallback)` if: PG unavailable, row missing, value unparseable
- Logs at WARNING on parse failure; DEBUG on connection failure

### `save_peak(strategy_id: str, peak: float) -> bool`
UPSERT `peak_equity` for `strategy_id`. Returns `True` on success, `False` on failure. Never raises.

### `load_halted(strategy_id: str, *, fallback: bool) -> bool`
Returns persisted halted flag or `fallback`. Never raises.

### `save_halted(strategy_id: str, halted: bool) -> bool`
UPSERT `halted` for `strategy_id`. Returns `True` on success, `False` on failure. Never raises.

### `_set_conn_for_test(fake: Any) -> None`
Test/diagnostic hook to inject a fake connection. Not for production use.

## Nautilus Trader integration
None.

## State management
| Attribute | Type | When set | Invariant |
|---|---|---|---|
| `_conn` | `psycopg2.connection \| None` | On first successful PG connect | Recycled on health-check failure |
| `_lock` | `threading.Lock` | Module load | Protects `_conn` across threads |
| `_last_warn_ts` | `float` | On PG connect failure | Throttles warning log to 1/60s |

## Data access
- **DB table read**: `risk_state` — `SELECT peak_equity / halted WHERE strategy_id = %s`
- **DB table written**: `risk_state` — `INSERT ... ON CONFLICT DO UPDATE` (UPSERT)
- **DSN resolution**: checks `/run/secrets/trading_ops_dsn`, `/run/secrets/pg_strategy_dsn`, `TRADING_OPS_DSN`, `POSTGRES_DSN` in order.

## Configuration
Gated by `risk_state_persistence_enabled: bool` flag in each strategy's config. When `False`, these functions are never called and there is zero behavioural change.

| Key | Source | Default | Effect |
|---|---|---|---|
| `trading_ops_dsn` | Docker secret | — | PG DSN for trading_ops DB |
| `TRADING_OPS_DSN` | env var | — | Fallback DSN |
| `POSTGRES_DSN` | env var | — | Second fallback DSN |

## ⚠️ Financial data types — CRITICAL VIOLATIONS

The `risk_state` table schema (per the docstring) defines:
```sql
peak_equity DOUBLE PRECISION
```
`DOUBLE PRECISION` is a floating-point type. This means the equity high-water mark is stored with binary floating-point precision, which can introduce rounding errors on values like `$12,499.999999...`.

Violations:
- `⚠️ CRITICAL: float used for financial value — DB column `peak_equity DOUBLE PRECISION` — must be NUMERIC(18,8)`
- `save_peak`: calls `float(peak)` before writing — any Decimal passed in is converted to float
- `load_peak`: returns `float(row[0])` — precision lost on read

These are flagged in [[moc/risk-register]] as R-002.

## Error handling
All four public functions catch any exception (`except Exception`) at the PG query level, call `_invalidate_conn()`, and return the fallback. The module logs at DEBUG for transient errors and WARNING for sustained connectivity issues (rate-limited to once per 60s).

## Known issues
- `peak_equity` stored as `DOUBLE PRECISION` (float) — should be `NUMERIC` for financial precision. Logged in [[moc/risk-register]] R-002.
- PG connection is process-wide (no per-strategy isolation). Two strategies in the same process share one connection — neither strategy container runs multiple strategies, so this is low risk in practice.

## Test coverage
Test file: MISSING.
Untested: PG failure fallback behaviour, `_set_conn_for_test` injection, concurrent access, legacy DSN fallback order.
