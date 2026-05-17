---
title: order_lifecycle_mixin module
category: code-module
source-file: ../../../../strategy_actor/shared/order_lifecycle_mixin.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [position_metadata_mixin, nui_bridge_actor]
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: []
open-todos: 0
nt-hooks: [on_order_initialized, on_order_emulated, on_order_released, on_order_submitted, on_order_accepted, on_order_canceled, on_order_expired, on_order_triggered, on_order_updated, on_order_pending_cancel, on_order_pending_update, on_order_filled, on_order_denied, on_order_rejected, on_order_cancel_rejected, on_order_modify_rejected]
---

## Source
[[../../../../strategy_actor/shared/order_lifecycle_mixin.py]]

## Purpose
Adds structured logging for all 16 NT order event types via a mixin. Implements AL-P1-OEVT-001. NT order events that strategies did not previously handle were silently dropped; this mixin ensures every event type has a handler with `super()` delegation to the NT base.

## Responsibilities
**Primary**: Provide `on_order_<event>` implementations for all 16 NT order event types, each logging at DEBUG (normal events) or WARNING (denial-class events) and unconditionally calling `super()`.
**Secondary**: Ensure `NUIBridgeActor` (which handles PG persistence via MessageBus) is always upstream in the handler chain.

## Dependencies
**stdlib**: `logging`, `typing.TYPE_CHECKING`
**nautilus-core**: All 16 `Order*` event types (TYPE_CHECKING only — no runtime import)
**third-party**: none
**local**: none

## Public interface

### `_init_order_lifecycle() -> None`
Call from `on_start()`. Initialises `_olm_strategy_id` for log context.

### 12 non-failure handlers (DEBUG level)
`on_order_initialized`, `on_order_emulated`, `on_order_released`, `on_order_submitted`, `on_order_accepted`, `on_order_canceled`, `on_order_expired`, `on_order_triggered`, `on_order_updated`, `on_order_pending_cancel`, `on_order_pending_update`, `on_order_filled` — each logs `client_order_id`, `instrument_id`, `strategy_id` at DEBUG, then calls `super()`.

### 4 denial/failure handlers (WARNING level)
`on_order_denied`, `on_order_rejected`, `on_order_cancel_rejected`, `on_order_modify_rejected` — each logs at WARNING with `error_code` and `reason` fields, then calls `super()`.

Log format for denial events:
```
[OrderLifecycle] DENIED | client_order_id=... instrument_id=... strategy_id=... error_code=... reason=... severity=WARNING
```

## MRO contract
`OrderLifecycleMixin` **must appear before `Strategy`** in the inheritance list. Strategies that override event handlers must call `super()` at the **end** so the mixin's super()-chain reaches the NT Strategy base handler.

```python
class MyStrategy(OrderLifecycleMixin, PositionMetadataMixin, Strategy):
    def on_order_filled(self, event):
        self._process_fill(event)  # strategy logic first
        super().on_order_filled(event)  # mixin log + NT base
```

## Nautilus Trader integration
All 16 NT order event hooks are implemented. `TYPE_CHECKING` import ensures no runtime NT dependency — event objects are duck-typed via `getattr`.

NT note: `NUIBridgeActor` handles PG persistence for order events via MessageBus independently of this mixin. This mixin adds per-strategy structured logging only.

## State management
`_olm_strategy_id: str` — cached strategy ID string for log context.

## Data access
None.

## Configuration
None.

## Financial data types
None.

## Error handling
All handlers use `getattr(event, ...)` duck-typing — safe against unexpected event shapes. No try/except needed (getattr defaults to `""`).

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: WARNING path for all 4 denial event types, DEBUG path for 12 non-failure types, MRO chain correctness, `_init_order_lifecycle` fallback for missing `id`.
