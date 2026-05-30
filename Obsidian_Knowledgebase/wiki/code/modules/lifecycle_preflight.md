---
title: lifecycle_preflight module
category: code-module
source-file: ../../../../strategy_actor/shared/lifecycle_preflight.py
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
float-violations: []
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/lifecycle_preflight.py]]

## Purpose
Static source analysis at runner boot time to verify that strategy files implement the four critical NT lifecycle event handlers. Implements RR-W0-004.

## Responsibilities
**Primary**: Regex-scan a strategy `.py` file to confirm presence of `on_order_filled`, `on_order_canceled`, `on_order_denied`, `on_order_cancel_rejected` (either as dedicated `def` handlers or via `isinstance()` in `on_event()`).
**Secondary**: Detect the `sys.exit()` anti-pattern which bypasses NT's graceful TradingNode shutdown.

## Dependencies
**stdlib**: `logging`, `re`, `pathlib.Path`
**nautilus-core**: none
**third-party**: none
**local**: none

## Public interface

### `assert_lifecycle_handlers(strategy_file: str | Path) -> list[str]`
Reads the strategy source file and checks each required handler. Returns a list of warning message strings (empty if all handlers found). **Does NOT raise** — strategies are live; the preflight is a safety net, not a gatekeeper.

Two recognition patterns per handler:
1. `def on_order_filled(self, ...` — dedicated method definition
2. `isinstance(event, OrderFilled)` — dispatch in `on_event()`

Anti-pattern check: `sys.exit()` calls → warning appended to list.

Called from `run.py` after UPL-1 preflight, before strategy class instantiation.

## Nautilus Trader integration
None — pure file analysis, no NT runtime objects.

NT core refs (for context on what missing handlers miss):
- `on_order_filled`: strategy.pyx:723
- `on_order_canceled`: strategy.pyx:595
- `on_order_cancel_rejected`: strategy.pyx:691
- `on_order_denied`: strategy.pyx:499

## State management
Module-level `_REQUIRED_HANDLERS: list[tuple[str, list[re.Pattern]]]` and `_SYS_EXIT_PATTERN: re.Pattern` are constants compiled at import time.

## Data access
Reads the strategy `.py` file from disk (path passed by caller). No DB, no bus.

## Configuration
None — all patterns are hardcoded in the module.

## Financial data types
None.

## Error handling
- Returns `[warning_msg]` if `strategy_file` does not exist (does not raise).
- All analysis is read-only with no try/except needed beyond the file-not-found case.

## Known issues
- Regex analysis is not a full AST — could produce false positives/negatives for unusual code styles (e.g., handler defined in a base class imported by the strategy). In practice all SL strategies define handlers directly.
- `sys.exit()` check is conservative — flags even commented-out calls (regex has no concept of comments).

## Test coverage
Test file: MISSING.
Untested: missing file path, dedented dispatch-only handler, sys.exit in comment, all-handlers-present happy path.
