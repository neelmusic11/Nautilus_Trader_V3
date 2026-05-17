---
title: seq_recovery module
category: code-module
source-file: ../../../../strategy_actor/shared/seq_recovery.py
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
nt-hooks: [on_start]
---

## Source
[[../../../../strategy_actor/shared/seq_recovery.py]]

## Purpose
Seeds a strategy's per-symbol `ClientOrderId` sequence counter from the NT order cache on restart, preventing duplicate CID collisions. Implements Week 1 audit G1 / K-07.

## The restart problem
Strategies that mint structured `ClientOrderId` values of the form `{PREFIX}-{sym}-{seq}` maintain an in-memory `_order_seq` counter. Container restart resets the counter to zero — the next submit collides with a pre-existing order's CID and the exchange rejects it as a duplicate.

## Responsibilities
**Primary**: `recover_max_order_seq(strategy, parse_cid)` — walk `strategy.cache.orders(strategy_id)` and return `{symbol: max_seq_seen}`.
**Secondary**: `prefix_sym_seq_parser(*prefixes)` — factory for the common `{PREFIX}-{sym}-{seq}` CID schema.

## Dependencies
**stdlib**: `typing.{Callable, Optional}`
**nautilus-core**: `strategy.cache.orders(strategy_id=strategy.id)` (duck-typed — no import)
**third-party**: none
**local**: none

## Public interface

### `CidParser = Callable[[str], Optional[tuple[str, int]]]`
Type alias for the CID parser callable.

### `recover_max_order_seq(strategy, parse_cid: CidParser) -> dict[str, int]`
Walks all orders in `strategy.cache.orders(strategy_id=strategy.id)`. Calls `parse_cid(str(order.client_order_id))` for each. Returns `{symbol: max_seq}` dict.

- Returns `{}` for fresh containers (no matching CIDs)
- Caller is responsible for `+1` when seeding the live counter (raw max returned for logging/metrics)
- `parse_cid` that raises is treated as hard error — wrap in try/except inside parser for tolerance

### `prefix_sym_seq_parser(*prefixes: str) -> CidParser`
Factory that builds a CID parser for schemas of the form `{PREFIX}-{sym}-{seq}`.

- Accepts multiple prefixes in one call (e.g. `"V12-LENTRY"`, `"V12-SENTRY"`)
- Splits on the **last** hyphen to extract sequence — robust against hyphenated symbols
- First matching prefix wins; register longest/most specific prefix first

Example:
```python
parse = prefix_sym_seq_parser("V12-LENTRY", "V12-SENTRY")
seeds = recover_max_order_seq(self, parse_cid=parse)
for sym, max_seq in seeds.items():
    self._order_seq[sym] = max_seq + 1
```

## CID schemas by strategy
| Strategy | Schema | Example |
|---|---|---|
| S1 V1.2 | `V12-LENTRY-{sym}-{seq}` / `V12-SENTRY-{sym}-{seq}` | `V12-LENTRY-BTC-42` |
| S1 V1C (archived) | `S1-TRAIL-{sym}-{seq}` / `S1-ENTRY-{sym}-{seq}` | — |
| S6, S11 | NT-auto-minted (NT handles dedup) | n/a |

## Nautilus Trader integration
| Hook | Role |
|---|---|
| `on_start` | Call `recover_max_order_seq` after `node.build()` and before first order submission |

Reads `strategy.cache.orders(strategy_id=strategy.id)` — all historical orders replayed from the execution DB during NT startup are available.

## State management
Pure functions. No module-level state. State (seeded counters) owned by caller.

## Data access
None — reads NT in-memory cache only.

## Configuration
Gated at call site by `seq_recovery_enabled: bool = True` strategy config knob.

## Financial data types
None.

## Error handling
- `recover_max_order_seq`: no try/except — a `parse_cid` that raises is a hard error (intentional). Parser authors should handle malformed CIDs within their parser.
- `prefix_sym_seq_parser`'s inner `_parse`: returns `None` on `ValueError` (non-integer tail); returns `None` if head or tail missing.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: fresh container (empty cache), multiple prefixes disambiguation, hyphenated symbol, seq collision detection, `+1` seeding convention.
