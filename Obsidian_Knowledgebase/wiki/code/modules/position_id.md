---
title: position_id module
category: code-module
source-file: ../../../../strategy_actor/shared/position_id.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [seq_recovery]
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: []
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/position_id.py]]

## Purpose
Produces Binance-adapter-parseable `PositionId` strings for HEDGING mode (G/F9.1 / K-03). Implements the `LONG`/`SHORT` suffix contract that the NT Binance adapter requires to route orders to the correct position slot.

## Responsibilities
**Primary**: Provide `build_hedging_position_id(prefix, symbol, sequence, side) -> PositionId` — the single authoritative factory for hedge-mode position IDs.

## The adapter contract
NT's Binance adapter parses the `LONG`/`SHORT` suffix at:
- `nautilus_trader/adapters/binance/common/enums.py:666-671`
- `nautilus_trader/adapters/binance/execution.py:734`

The suffix is a **hard contract** — typos (`"Long"`, `"LONG "`, `-LONGX`) silently mis-route reduces and leak open quantity. NT's internal `PositionIdGenerator` produces `P-YYYYMMDD-NNN` format (suffix `BOTH`), which only works in one-way mode.

## Dependencies
**stdlib**: none
**nautilus-core**: `nautilus_trader.model.enums.PositionSide`, `nautilus_trader.model.identifiers.PositionId`
**third-party**: none
**local**: none

## Public interface

### `build_hedging_position_id(prefix, symbol, sequence, side) -> PositionId`
Produces `PositionId(f"{prefix}-{symbol}-{sequence}-{LONG|SHORT}")`.

| Parameter | Type | Notes |
|---|---|---|
| `prefix` | `str` | Strategy namespace: `"S1"`, `"V12"`, `"ATV11"` etc. |
| `symbol` | `str` | Symbol token: `"BTCUSDT"`, `"ETH"` |
| `sequence` | `int` | Monotonic counter; use [[seq_recovery]] to survive restarts |
| `side` | `PositionSide` | Must be `LONG` or `SHORT`; `FLAT`/`NO_POSITION_SIDE` → `ValueError` |

Example: `build_hedging_position_id("V12", "BTCUSDT", 7, PositionSide.LONG)` → `PositionId("V12-BTCUSDT-7-LONG")`

## Nautilus Trader integration
Direct NT import: `PositionSide` (enums), `PositionId` (identifiers). Returns a proper `PositionId` NT value object.

## State management
Module-level `_VALID: frozenset[PositionSide]` = `{LONG, SHORT}` — constant.

## Data access
None.

## Configuration
None.

## Financial data types
None.

## Error handling
Raises `ValueError` if `side` is not `PositionSide.LONG` or `PositionSide.SHORT`. No other error paths.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: FLAT/NO_POSITION_SIDE rejection, string output format, PositionId type, sequence integer range.
