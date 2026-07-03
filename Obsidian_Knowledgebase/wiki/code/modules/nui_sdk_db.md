---
title: nui/sdk/db module
category: code-module
source-file: ../../../../nui/sdk/db.py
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
float-violations: []
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../nui/sdk/db.py]]

## Purpose
sqlite3-compatible `PGCursor`/`PGConnection` wrapper around psycopg2 for the strategy-side SDK. Enables SDK client code written against the sqlite3 `?`-placeholder and `cursor.lastrowid` API to work against PostgreSQL without changes.

## Background
Prior to this module, `nui/sdk/client.py:104` tried `from .db import PGConnection` and fell back to `from db import PGConnection`; both raised `ModuleNotFoundError` inside strategy containers. This silently disabled `client.register()` → `start_command_poller()` → cache rehydration → `on_mark_price` PG writes. Effect: V3 strategies stopped updating `live_trades` after each restart and could not receive operator commands. See MIGRATION_LEDGER.md / 2026-04-25 V3 reconciliation incident.

## Responsibilities
**Primary**: `PGCursor` and `PGConnection` — sqlite3-compatible wrappers that translate `?` placeholders to `%s` and auto-append `RETURNING id` on plain INSERTs.
**Secondary**: `_translate_sql()` — standalone SQL translation utility.

## Dependencies
**stdlib**: `re`, `typing.Optional`
**nautilus-core**: none
**third-party**: `psycopg2`, `psycopg2.extras.DictCursor`
**local**: none

## Public interface

### `_translate_sql(sql: str) -> str`
- Escapes literal `%` → `%%` (prevents psycopg2 from interpreting LIKE patterns as param markers)
- Replaces `?` → `%s`

### `PGCursor`
Wraps a psycopg2 `DictCursor`. Key behaviours:
- `execute(sql, params)` — translates SQL, auto-appends `RETURNING id` on plain INSERTs (not `ON CONFLICT` upserts) to populate `self.lastrowid`
- `executemany(sql, seq_of_params)` — translates SQL only (no RETURNING injection)
- `fetchone()`, `fetchall()`, `__iter__` — delegate to inner psycopg2 cursor
- `rowcount`, `description`, `lastrowid` — compatible with sqlite3 semantics

### `PGConnection`
Wraps a psycopg2 connection. Key behaviours:
- `execute(sql, params)` → `PGCursor` (uses `DictCursor`)
- `executemany(sql, seq_of_params)` → `PGCursor`
- `executescript(script)` — splits on `;`, executes each statement sequentially
- `commit()`, `rollback()`, `close()` — delegate to psycopg2
- `fetchone()`, `fetchall()` — proxy to last cursor

## Nautilus Trader integration
None.

## State management
`PGConnection._last_cursor` tracks the most recently used cursor for connection-level fetch proxying.

## Data access
Wraps the caller-supplied psycopg2 connection. No direct DB access.

## Configuration
None.

## Financial data types
None.

## Error handling
- `PGCursor._execute`: `RETURNING id` fetch failure falls back to `self.lastrowid = None` (try/except on `int(row[0])`).
- All other errors propagate to caller.

## Known issues
- `RETURNING id` auto-append assumes tables have an `id` column. For composite-PK tables (like `metadata`), the `ON CONFLICT` guard prevents the append — correct.
- `PGConnection.fetchone/fetchall` rely on `_last_cursor` — not thread-safe if the connection is shared.

## Test coverage
Test file: MISSING.
Untested: `?` → `%s` translation, RETURNING id injection, `ON CONFLICT` skip, `executescript` splitting, `lastrowid` fallback.
