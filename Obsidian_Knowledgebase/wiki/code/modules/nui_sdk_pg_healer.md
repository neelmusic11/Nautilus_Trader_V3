---
title: nui/sdk/pg_healer module
category: code-module
source-file: ../../../../nui/sdk/pg_healer.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: nui-sdk
language: python
status: active
layer: sdk
linked-code: [nui_sdk_client]
linked-db: [live_trades]
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: []
open-todos: 0
nt-hooks: [on_start]
---

## Source
[[../../../../nui/sdk/pg_healer.py]]

## Purpose
ID-based startup orphan healer for `live_trades`. Marks PG rows as `closed_orphan` if their `nt_position_id` is not present in the current NT cache — the only safe orphan detection method post C9.7 root-cause (mutable symbol/direction keys caused false-positive closes).

## Design change (C9.7)
Prior healer used `(symbol, direction)` tuple matching, which let duplicate rows slip through. New design: match by `nt_position_id` (immutable, unique per position). Legacy rows with `nt_position_id IS NULL` are **explicitly skipped** — they drain naturally via normal close events.

## Responsibilities
**Primary**: `heal(strategy_id, nt_position_ids)` — one-shot startup heal. Returns summary dict.
**Secondary**: `fetch_open_rows(strategy_id)`, `mark_closed_orphan(ids)` — lower-level helpers.

## Dependencies
**stdlib**: `logging`, `os`, `threading`, `pathlib.Path`, `typing.Iterable`
**nautilus-core**: none
**third-party**: `psycopg2`, `psycopg2.extras.RealDictCursor` (guarded import)
**local**: none

## Public interface

### `available() -> bool`
Returns True if PG connection can be established. Used by strategy to gate heal call.

### `fetch_open_rows(strategy_id: str) -> list[dict]`
Returns `[{id, nt_position_id, symbol, pos_dir, side, entry_ts}]` from `live_trades WHERE status='open'` ordered by `entry_ts DESC`.

### `mark_closed_orphan(ids: Iterable[int]) -> int`
UPDATEs `live_trades SET status='closed_orphan', exit_ts=now() WHERE id = ANY(%s) AND status='open'`. Returns count. Safe on empty list.

### `heal(strategy_id: str, nt_position_ids: Iterable[str]) -> dict`
Returns: `{checked, candidates, closed, legacy_null_skipped, kept, divergent}`.

Logic:
1. Build `truth_ids` = set of current NT PositionId strings
2. Fetch all PG open rows
3. For each row:
   - `nt_position_id IS NULL` → `legacy_null_skipped++` (skip)
   - `nt_position_id in truth_ids` → `kept++`
   - else → `candidates++`, add to `to_close`
4. Call `mark_closed_orphan(to_close)` → `closed` count

## Nautilus Trader integration
| Hook | Role |
|---|---|
| `on_start` | Call `heal(strategy.id, [str(p.id) for p in strategy.cache.positions_open()])` after Binance rehydration |

Caller provides `nt_position_ids` from `strategy.cache.positions_open()` — the post-reconciliation ground truth.

## State management
Module-level process-wide connection singleton (`_conn`, protected by `_conn_lock`). `autocommit=True`. Health-checked on each `_get_conn()` call.

## Data access
- **DB table read**: `live_trades` — `SELECT id, nt_position_id, symbol, pos_dir ... WHERE status='open'`
- **DB table written**: `live_trades` — `UPDATE SET status='closed_orphan', exit_ts=now()`
- DSN resolution: `/run/secrets/trading_ops_dsn` → `/run/secrets/pg_strategy_dsn` → `/run/secrets/pg_dsn` → `TRADING_OPS_DSN` → `POSTGRES_DSN`

## Configuration
Connection timeout: 3s. Statement timeout: 10s.

## Financial data types
None.

## Error handling
`heal()` wraps entire flow in a broad try/except returning empty summary dict on any failure. Never raises. Strategy boot is not gated on PG availability. Each lower-level function also wraps its PG operation in try/except and logs WARNING.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: orphan detection, legacy NULL skip, `mark_closed_orphan` UPDATE count, PG unavailable fallback, DSN fallback chain.
