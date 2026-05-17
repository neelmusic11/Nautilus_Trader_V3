---
title: symbol_normalization module
category: code-module
source-file: ../../../../strategy_actor/shared/symbol_normalization.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [position_reconciler, nui_bridge_actor]
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: []
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/symbol_normalization.py]]

## Purpose
Converts Binance's raw symbol names (which embed multiplier prefixes and exchange suffixes) into canonical logical base-asset symbols used consistently across the strategy layer.

## Responsibilities
**Primary**: Resolve Binance's `1000PEPE`, `1M*`, and `1000000MOG` prefix conventions to their logical coin name.
**Secondary**: Strip exchange suffixes (`.BINANCE`), contract suffixes (`-PERP`), and quote asset (`USDT`) from full NT InstrumentId strings.

## Dependencies
**stdlib**: none
**nautilus-core**: none
**third-party**: none
**local**: none

## Public interface

### `normalize_binance_base(base: str) -> str`
Strips Binance multiplier prefixes from a raw base-asset string.
- `"1000PEPE"` → `"PEPE"` (via prefix-strip)
- `"1000000MOG"` → `"MOG"` (via `_FUTURES_PREFIX_MAP`)
- `"1MBABYDOGE"` → `"BABYDOGE"` (via `1M` strip)
- Plain symbols pass through unchanged.
- Input is coerced `str(base or "").upper().strip()` — safe on `None`.

### `normalize_logical_symbol(value: str) -> str`
Normalizes full symbols/tickers to canonical logical symbols.
- Strips `.BINANCE` exchange suffix
- Strips `-PERP` contract suffix
- Strips `USDT` quote asset
- Then applies `normalize_binance_base`
- Example: `"1000PEPEUSDT-PERP.BINANCE"` → `"PEPE"`

## State management
Module-level `_FUTURES_PREFIX_MAP: dict[str, str]` is effectively constant (not mutated at runtime). The mapping is hardcoded to known Binance futures multiplier symbols.

Known entries in `_FUTURES_PREFIX_MAP`:
`1000PEPE`, `1000SHIB`, `1000BONK`, `1000FLOKI`, `1000XEC`, `1000LUNC`, `1000SATS`, `1000RATS`, `1000CAT`, `1000CHEEMS`, `1000000MOG`.

## Data access
None.

## Configuration
None.

## Financial data types
None — operates on symbol strings only.

## Error handling
Both functions defensively coerce input via `str(value or "").upper().strip()` — safe on `None` and non-string inputs.

## Known issues
`_FUTURES_PREFIX_MAP` is hardcoded. New Binance `1000X` or `1M` symbols added by Binance will silently fall through to the prefix-strip path — which may produce wrong results for symbols where the `1000` prefix does NOT follow this convention (rare; Binance convention is consistent). No mechanism to update the map without a code change.

## Test coverage
Test file: MISSING.
Untested: `None` input, non-string input, unknown `1000X` symbols, `1000000` prefix.
