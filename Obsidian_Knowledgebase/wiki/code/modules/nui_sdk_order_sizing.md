---
title: nui/sdk/order_sizing module
category: code-module
source-file: ../../../../nui/sdk/order_sizing.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: nui-sdk
language: python
status: active
layer: sdk
linked-code: []
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: ["qty_raw:float — financial value used in LOT_SIZE computation"]
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../nui/sdk/order_sizing.py]]

## Purpose
Binance-compatible order quantity quantization for NT instruments. Floors to `size_increment` (LOT_SIZE step) before `make_qty()` so Binance never returns `-1013 Filter failure: LOT_SIZE`. Mirror of `strategies/shared/order_sizing.py` for SDK use without a `strategies.shared` dependency.

## Background
NT's `Instrument.make_qty(raw)` rounds to `size_precision` (decimal places) but Binance enforces a stricter `size_increment` step. For BABYUSDT (`size_precision=8`, `size_increment=1.0`), `make_qty(3976.14314115)` → `3976.14314115` → Binance rejects with `-1013`. Discovered 2026-05-03 (WS-3 Option E Phase 5 soak); extended to exit path 2026-05-04.

## Responsibilities
**Primary**: `quantize_qty_to_step(qty_raw, instrument, price)` — floor to LOT_SIZE step, apply min_quantity and min_notional gates, then call `instrument.make_qty()`.

## Dependencies
**stdlib**: `math`, `typing.Optional`
**nautilus-core**: `instrument.size_increment`, `instrument.min_quantity`, `instrument.min_notional`, `instrument.make_qty()` (duck-typed)
**third-party**: none
**local**: none

## Public interface

### `quantize_qty_to_step(qty_raw: float, instrument, price: float|None=None) -> Quantity|None`
1. Returns `None` if `qty_raw` is None, non-finite, or ≤ 0
2. Reads `instrument.size_increment` via `_to_float()` (handles NT `Quantity`/`Decimal`/`float`)
3. If no step: falls back to `instrument.make_qty(qty_raw)`
4. Floors: `qty_floored = floor(qty_raw / step) * step`
5. Returns `None` if `qty_floored ≤ 0` or `< instrument.min_quantity`
6. If `price` supplied: returns `None` if `qty_floored × price < instrument.min_notional`
7. Returns `instrument.make_qty(qty_floored)`

**Always rounds DOWN** — never crosses caller's intended budget.
**Returns `None`** (not `Quantity(0)`) to make "skip this order" intent explicit.

## Nautilus Trader integration
Duck-typed access to NT instrument attributes. Compatible with any object exposing `size_increment`, `min_quantity`, `min_notional`, `make_qty()`.

## State management
None — pure function.

## Data access
None.

## Configuration
None.

## ⚠️ Financial data types
- `qty_raw: float` — financial value (position size in base units). WARNING-level: used in LOT_SIZE floor computation; result is passed to `make_qty()` which produces an NT `Quantity`.
- `price: float` — mark or fill price for notional check. WARNING-level: used in gate calculation only.

## Error handling
`_to_float(value)`: tries `value.as_double()` first, then `float(value)`. Returns `None` on any failure. No raises in `quantize_qty_to_step` itself — all edge cases return `None`.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: step floor with BABYUSDT repro case, min_quantity rejection, min_notional rejection, None step fallback, `_to_float` with Quantity/Decimal/float inputs.
