---
title: position_reconciler module
category: code-module
source-file: ../../../../strategy_actor/shared/position_reconciler.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [symbol_normalization, nui_bridge_actor]
linked-db: [live_trades]
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: []
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/position_reconciler.py]]

## Purpose
Pure-Python three-way position reconciliation primitives for AL-P1-RECON-002. Classifies discrepancies between Binance venue-truth, PG `live_trades`, and optional NT cache snapshots into typed `ReconciliationAction` objects. No NT imports — the live actor applies the actions.

## Responsibilities
**Primary**: `reconcile(binance_positions, pg_open_trades, strategy_id, ...)` — produce a typed list of reconciliation actions.
**Secondary**: `ReconciliationAction` — structured action object with `action_type`, `severity`, state snapshots, and `expected_update`.

## Dependencies
**stdlib**: `decimal.{Decimal, InvalidOperation}`, `typing.{Any, Iterable, Mapping}`
**nautilus-core**: none (intentionally excluded — pure Python)
**third-party**: none
**local**: [[symbol_normalization]] (`normalize_logical_symbol`)

## Public interface

### `ReconciliationAction`
`__slots__` class. Key attributes:

| Field | Type | Purpose |
|---|---|---|
| `action_type` | `str` | See action taxonomy below |
| `severity` | `str` | `"P0"`, `"WARN"`, `"INFO"` |
| `strategy_id` | `str` | Owning strategy |
| `symbol` | `str` | Normalized logical symbol |
| `direction` | `str` | `"long"` or `"short"` |
| `binance_state` | `dict` | Venue position snapshot |
| `pg_state` | `dict` | PG live_trades row snapshot |
| `nt_state` | `dict` | NT cache position snapshot |
| `resolved` | `bool` | Whether action is auto-resolvable |
| `reason` | `str` | Human-readable explanation |
| `expected_update` | `dict` | Suggested PG UPDATE fields |
| `is_state_changing` | `bool (property)` | True for GHOST_CLOSED, MISSED_INSERTED, QTY_CORRECTED, PRICE_CORRECTED |

`to_log_row(cycle_id)` — serializes to a dict for PG reconciliation log table.

### Action taxonomy
| Action type | Severity | Trigger |
|---|---|---|
| `VERIFIED` | INFO | Binance and PG match within tolerance |
| `GHOST_CLOSED` | WARN | PG open but absent from Binance |
| `MISSED_INSERTED` | WARN | Binance/NT open but missing from PG |
| `QTY_CORRECTED` | WARN | Qty differs > tolerance |
| `PRICE_CORRECTED` | WARN | Entry price differs > tolerance |
| `STRATEGY_CONFLICT` | P0 | Two strategies claim same venue position |
| `PHANTOM_POSITION` | P0 | NT/PG open but absent from Binance |
| `MARGIN_MODE_MISMATCH` | P0 | Binance margin mode ≠ config |
| `LEVERAGE_MISMATCH` | WARN | Binance leverage ≠ config |
| `OTHER_STRATEGY_OWNED` | INFO | Binance position belongs to another strategy |
| `UNMANAGED_ALERT` | P0 | Strategy not running but Binance has open position |
| `EXTERNAL_FLAGGED` | WARN | Binance position has no PG/NT owner |

### `reconcile(...) -> list[ReconciliationAction]`
Key parameters:

| Parameter | Type | Notes |
|---|---|---|
| `binance_positions` | `list[dict]` | From Binance positionRisk API |
| `pg_open_trades` | `list[dict]` | From live_trades WHERE status='open' |
| `strategy_id` | `str` | Owning strategy |
| `other_strategy_symbols` | `Iterable` | Positions claimed by sibling strategies |
| `nt_positions` | `list[dict]\|None` | NT cache snapshot (optional) |
| `managed_symbols` | `Iterable[str]\|None` | Strategy's universe (for MISSED_INSERTED detection) |
| `expected_margin_modes` | `Mapping[str, Any]\|None` | Expected margin mode per symbol |
| `expected_leverages` | `Mapping[str, Any]\|None` | Expected leverage per symbol |
| `strategy_running` | `bool` | False triggers UNMANAGED_ALERT for unowned Binance positions |
| `qty_tolerance` | `Decimal` | Default `0.00000001` |
| `price_tolerance` | `Decimal` | Default `0.00000001` |

## Nautilus Trader integration
None — deliberately has no NT imports. The calling actor (`nui_bridge_actor` or a reconciliation script) applies the returned actions to PG.

## State management
None — pure function. All state in `ReconciliationAction` instances returned by `reconcile()`.

## Data access
None — reads from caller-supplied dicts, not from any DB directly.

## Configuration
Tolerances passed as `qty_tolerance`/`price_tolerance` arguments. All other configuration via caller.

## ⚠️ Financial data types
All quantity and price comparisons use `Decimal` via `_decimal()` helper. `_decimal(value)` coerces via `Decimal(str(value))` — correct for string inputs from Binance API and PG. `expected_update` dicts store `Decimal` values as `str(Decimal(...))`. **No float violations in this module** — this is the correct pattern.

## Error handling
- `_decimal(value)`: returns `Decimal("0")` on `InvalidOperation`, `ValueError`, or `None` — never raises.
- `_symbol(value)`: delegates to `normalize_logical_symbol` which is safe on all inputs.
- `_direction(row)`: falls back through multiple fields; defaults to `"long"`.
- `reconcile`: no try/except — all helper functions are safe; caller-supplied dicts are trusted.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: STRATEGY_CONFLICT detection, PHANTOM_POSITION detection, all 12 action types, tolerance boundary cases, `managed_symbols` MISSED_INSERTED path, multi-strategy `other_strategy_symbols` exclusion.
