---
title: nui/sdk/liveness module
category: code-module
source-file: ../../../../nui/sdk/liveness.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: nui-sdk
language: python
status: active
layer: sdk
linked-code: [nui_sdk_client]
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: ["equity_tick.equity:float", "equity_tick.open_pnl:float", "equity_tick.drawdown_pct:float"]
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../nui/sdk/liveness.py]]

## Purpose
Shared liveness helpers for both S6 (custom runtime poll-loop) and S7/native NT strategies. Provides heartbeat, market-data freshness, and Docker health-file writes on one consistent API.

## Responsibilities
**Primary**: `StrategyLivenessReporter` — aggregate health reporter that writes health files and calls SDK client methods.
**Secondary**: `bind_periodic_timer` — guard wrapper around NT's `clock.set_timer()` that enforces explicit callbacks.

## Dependencies
**stdlib**: `time`, `dataclasses.dataclass`, `pathlib.Path`, `typing.{Any, Optional}`
**nautilus-core**: `clock.set_timer` (via duck-typed argument)
**third-party**: none
**local**: [[nui_sdk_client]] (duck-typed as `client` attribute)

## Public interface

### `bind_periodic_timer(clock, *, name, interval, callback, fire_immediately=False)`
Wrapper enforcing that `callback` is not None. Raises `ValueError` on None callback. Prevents silent fallback to actor default event handler.

### `StrategyLivenessReporter` dataclass
| Attribute | Type | Notes |
|---|---|---|
| `client` | `Any\|None` | NautilusUIClient or compatible duck-type |
| `health_file` | `Path\|str\|None` | Docker health file path |
| `logger` | `Any\|None` | Strategy logger (duck-typed) |
| `label` | `str` | Display label for log messages |

**Methods**:
- `runtime_tick(status="online")` — writes health file + calls `client.heartbeat(status=status)`. Called from strategy's periodic timer callback.
- `data_tick(ts=None)` — calls `client.report_data_seen(ts)`. Called when market data arrives.
- `equity_tick(*, equity, open_pnl=0.0, drawdown_pct=None, open_positions=0)` — calls `client.report_equity(...)`. Called on position updates.

## Nautilus Trader integration
Duck-typed: reads `clock.set_timer` via `bind_periodic_timer`. `StrategyLivenessReporter` holds a reference to the NT clock-driven strategy's client.

## State management
None — stateless dataclass.

## Data access
Writes a health file at `health_file` path (Docker health check file).

## Configuration
All configuration via dataclass constructor.

## ⚠️ Financial data types
`equity_tick` parameters:
- `equity: float` — financial value. WARNING-level: passed to SDK reporting method, not stored internally.
- `open_pnl: float` — unrealized PnL. WARNING-level: same boundary.
- `drawdown_pct: float|None` — statistical ratio. WARNING-level.

## Error handling
- `_call(label, fn, ...)`: wraps all calls in `try/except Exception`; logs WARNING with label; returns False on failure.
- `_write_health()`: wraps file write in try/except; logs WARNING on failure.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: health file write failure, client method failure fallback, None client/logger defensiveness.
