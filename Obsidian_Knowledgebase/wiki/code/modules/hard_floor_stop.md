---
title: hard_floor_stop module
category: code-module
source-file: ../../../../strategy_actor/shared/hard_floor_stop.py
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
float-violations: ["entry_price:float", "quantity:float", "floor_price:float — financial values used in price computation"]
open-todos: 0
nt-hooks: [on_order_filled]
---

## Source
[[../../../../strategy_actor/shared/hard_floor_stop.py]]

## Purpose
Submits an exchange-level `StopMarketOrder` at a fixed percentage below (long) or above (short) entry price as catastrophic protection that survives strategy process crashes. Implements AL-P1-ORD-001.

## Responsibilities
**Primary**: `submit_hard_floor_stop` — compute floor trigger price, build a `GTC StopMarketOrder` with `reduce_only=True`, submit to exchange, and track in `strategy._hard_floor_stops`.
**Secondary**: `cancel_hard_floor_stop` — find and cancel the stop on normal position close; `compute_floor_price` — pure price arithmetic.

## Why exchange-level
The stop lives on the exchange order book, not in Python memory. A strategy process crash after entry does not remove it — the catastrophic protection survives a container restart.

## Dependencies
**stdlib**: `logging`, `typing.TYPE_CHECKING`
**nautilus-core**: `OrderSide`, `TriggerType`, `TimeInForce` (direct runtime imports); `InstrumentId`, `PositionId`, `Strategy` (TYPE_CHECKING only)
**third-party**: none
**local**: none

## Public interface

### `DEFAULT_FLOOR_PCT: float = 0.20`
Module-level default: 20% catastrophic floor distance.

### `compute_floor_price(entry_price, direction, floor_pct) -> float`
Pure computation. Raises `ValueError` if `floor_pct ≤ 0` or `> 1`; raises `ValueError` if direction not `"long"`/`"short"`.
- Long: `entry_price × (1 − floor_pct)`
- Short: `entry_price × (1 + floor_pct)`

### `submit_hard_floor_stop(strategy, instrument_id, direction, entry_price, quantity, position_id=None, position_key="", floor_pct=0.20, reduce_only=True, trigger_type=LAST_PRICE) -> None`
1. Ensures `strategy._hard_floor_stops` dict exists
2. Derives `position_key` from `instrument_id` if not provided
3. No-op if stop already tracked for this key (dedup)
4. Looks up instrument via `strategy.cache.instrument()` — returns on miss with ERROR log
5. Calls `compute_floor_price`, then `instrument.make_price(floor_price)` for exchange precision
6. Creates `GTC StopMarketOrder` with tag `"hard_floor"` via `strategy.order_factory.stop_market()`
7. Stores `client_order_id` in `strategy._hard_floor_stops[position_key]`
8. Calls `strategy.submit_order(stop, position_id=position_id)` (includes position_id for HEDGING OMS)

### `cancel_hard_floor_stop(strategy, position_key) -> None`
Pops `client_order_id` from `strategy._hard_floor_stops`. Searches `cache.orders_open()` for that COID; calls `strategy.cancel_order()` if found. Safe no-op if stop already filled/canceled.

## Nautilus Trader integration
| Hook | Role |
|---|---|
| `on_order_filled` | Call `submit_hard_floor_stop()` for entry fills, `cancel_hard_floor_stop()` for exit fills |

Uses:
- `strategy.cache.instrument(instrument_id)` — instrument lookup
- `instrument.make_price(float)` — price precision rounding
- `instrument.make_qty(float)` — quantity precision rounding
- `strategy.order_factory.stop_market(...)` — order creation
- `strategy.submit_order(stop, position_id=...)` — submission
- `strategy.cache.orders_open(strategy_id=...)` — open order lookup for cancel

## State management
Tracks open hard floor stops in `strategy._hard_floor_stops: dict[str, ClientOrderId]` — a dict created on demand on the strategy instance. Keyed by `position_key` (typically the symbol string).

## Data access
None.

## Configuration
- `floor_pct`: per-call parameter, default `DEFAULT_FLOOR_PCT = 0.20`
- `reduce_only`: per-call parameter, default `True`
- `trigger_type`: per-call parameter, default `TriggerType.LAST_PRICE`

## ⚠️ Financial data types
- `entry_price: float` — financial value (fill price). WARNING-level: used to compute exchange order trigger price.
- `quantity: float` — financial value (position size in base units). WARNING-level: passed to `instrument.make_qty()` which rounds to exchange precision.
- `floor_price: float` — derived financial value for exchange order. WARNING-level: same computation context.

These float values are at an emission boundary (exchange order submission) rather than internal financial state, so they are WARNING-level rather than CRITICAL. Ideally `Decimal` or NT `Price`/`Quantity` would be used end-to-end.

## Error handling
- `submit_hard_floor_stop`: returns (no raise) if `strategy.cache.instrument()` returns None; logs ERROR.
- `cancel_hard_floor_stop`: safe no-op if `_hard_floor_stops` dict doesn't exist, or key not found, or stop not in open orders.
- `compute_floor_price`: raises `ValueError` on invalid inputs.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: duplicate stop dedup, missing instrument fallback, cancel on already-filled stop, HEDGING vs one-way position_id routing, precision rounding via `make_price`/`make_qty`.
