---
title: trade_logging module
category: code-module
source-file: ../../../../strategy_actor/shared/trade_logging.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [nui_bridge_actor]
linked-db: [live_trades]
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: ["entry_price:float", "qty:float", "size_usdt:float", "theta/alpha/l_val/is_sharpe/weight:float"]
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/trade_logging.py]]

## Purpose
Thin wrapper around `PgTradeWriter.log_trade_open()` that centralises dry-run qty computation and enforces the SDK's non-zero qty contract, preventing silent `0.0` writes introduced by BUG-CONFIG-VIS-001 (2026-04-16).

## Responsibilities
**Primary**: `record_open()` — accept either `qty=` (live fill) or `size_usdt=` (dry-run shortcut) and validate before forwarding to `pg.log_trade_open()`.
**Secondary**: Be a no-op when `pg is None` (removes `if self._pg:` guards from call sites).

## Dependencies
**stdlib**: `typing.Optional`
**nautilus-core**: none
**third-party**: none
**local**: `nui_sdk.pg_trade_writer.PgTradeWriter` (duck-typed — passed as `pg` argument)

## Public interface

### `record_open(pg, *, symbol, direction, entry_price, entry_time_ns, strategy_version, dry_run, qty=None, size_usdt=None, ...) -> None`

| Parameter | Type | Notes |
|---|---|---|
| `pg` | `PgTradeWriter\|None` | `None` → silent no-op |
| `symbol` | `str` | Canonical symbol |
| `direction` | `str` | `"long"` or `"short"` |
| `entry_price` | `float` | Fill price or bar close |
| `entry_time_ns` | `int` | Nanosecond timestamp |
| `strategy_version` | `str` | e.g. `"s4-ralli-v1"` |
| `dry_run` | `bool` | Live or dry-run flag |
| `qty` | `float` optional | Base-unit qty from fill event (live path) |
| `size_usdt` | `float` optional | USDT notional (dry-run path; converted via qty = size_usdt / entry_price) |
| `month_key`, `theta`, `alpha`, `l_val`, `is_sharpe`, `weight` | `float`/`str` | Optional metadata |
| `stop_at_entry`, `nt_position_id`, `venue_order_id`, `trade_id` | optional | Forwarded verbatim to SDK |

Raises `ValueError` if: both `qty` and `size_usdt` are provided; neither is provided; `size_usdt` given with `entry_price ≤ 0`; SDK rejects qty (≤ 0).

## Nautilus Trader integration
None — delegates to `PgTradeWriter`, not directly to NT.

## State management
None — pure function.

## Data access
- **DB table written**: `live_trades` (via `pg.log_trade_open()`)

## Configuration
None — all parameters passed explicitly.

## ⚠️ Financial data types
All numeric parameters (`entry_price`, `qty`, `size_usdt`, `theta`, `alpha`, `l_val`, `is_sharpe`, `weight`) are `float`. These are indicator/statistical values or compute inputs being passed to a DB-write boundary, not internal financial state. **WARNING-level** float use: the `entry_price` and `qty` are DB-emission values (the boundary is `pg.log_trade_open`). These should ideally be `Decimal` passed through to the SDK, but the SDK itself uses `float` parameters at this boundary.

The dry-run path: `qty = float(size_usdt) / float(entry_price)` — explicit float cast at computation point.

## Error handling
Raises `ValueError` for three invalid call patterns (both/neither qty+size_usdt, nonpositive entry_price with size_usdt). Lets SDK `ValueError` propagate on `qty ≤ 0`. No try/except.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: `pg=None` no-op, dry-run qty computation, both-provided error, neither-provided error, nonpositive entry_price error, SDK rejection propagation.
