---
title: halt_detection_gate module
category: code-module
source-file: ../../../../strategy_actor/shared/halt_detection_gate.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [circuit_breaker]
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: []
open-todos: 0
nt-hooks: [on_start]
---

## Source
[[../../../../strategy_actor/shared/halt_detection_gate.py]]

## Purpose
Checks NT RiskEngine state at strategy startup and provides a subscription helper for real-time `TradingStateChanged` events. Implements RR-W1-006 / NT-B7.

## Responsibilities
**Primary**: At `on_start()`, query `circuit_breaker` module to detect if RiskEngine is HALTED or REDUCING; log appropriate warning and return a bool.
**Secondary**: Subscribe a strategy instance to the `events.risk` message bus topic via NT's `_msgbus` attribute so it can react to live state transitions.

## Dependencies
**stdlib**: `logging`, `typing.{Any, Callable}`
**nautilus-core**: `_msgbus` (strategy attribute accessed via `getattr`); subscribes to `events.risk` topic
**third-party**: none
**local**: `circuit_breaker` (`is_halted`, `is_reducing` — lazy import inside function body)

## Public interface

### `check_halt_on_start(strategy: Any) -> bool`
Queries `circuit_breaker.is_halted()` and `is_reducing()`. Returns `True` if HALTED (critical log). Returns `False` with a warning log if REDUCING. Returns `False` silently if ACTIVE. Falls back to `False` if `circuit_breaker` not bound (dry-run / tests).

### `subscribe_trading_state(strategy: Any, handler: Callable) -> None`
Subscribes `handler` to topic `"events.risk"` on the NT msgbus. Attempts both `strategy._msgbus` and `strategy.msgbus` attribute lookups. Logs WARNING if no msgbus found; logs WARNING if subscribe raises. Never raises to caller.

## Nautilus Trader integration
| Hook | Role |
|---|---|
| `on_start` | Call `check_halt_on_start(self)` to detect pre-existing halted state |
| `on_start` | Call `subscribe_trading_state(self, handler)` to track live transitions |
| `events.risk` topic | NT RiskEngine publishes `TradingStateChanged` events here (risk/engine.pyx:258) |

NT core refs: `TradingStateChanged` (common/messages.pyx), `events.risk` topic, RiskEngine states: ACTIVE, REDUCING, HALTED.

## State management
None — both functions are stateless. State lives in `circuit_breaker` module.

## Data access
None. No DB, no REST, no bus writes.

## Configuration
None — fully driven by the live RiskEngine state.

## Financial data types
None.

## Error handling
- `check_halt_on_start`: lazy import of `circuit_breaker` — if not importable (tests/dry-run), falls back to `False`.
- `subscribe_trading_state`: wraps the whole subscribe call in `try/except Exception` and logs WARNING on failure. Never raises.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: HALTED path, REDUCING path, missing msgbus, subscribe exception, dry-run fallback.
