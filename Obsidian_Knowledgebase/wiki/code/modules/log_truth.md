---
title: log_truth module
category: code-module
source-file: ../../../../strategy_actor/shared/log_truth.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [nui_bridge_actor, position_reconciler]
linked-db: [live_trades]
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: []
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/log_truth.py]]

## Purpose
Filters NT cache positions to eliminate cross-strategy phantoms by applying two admission rules sourced from PG `live_trades`. Implements WS-2.1 (2026-05-01), mitigating the AT_V11→S1_VD DOGE-PERP phantom incident.

## Responsibilities
**Primary**: Provide `admit_cache_position()` — the single call-site filter each strategy applies before acting on a cache-derived position.
**Secondary**: Maintain STRATEGY_PREFIX_TOKENS fleet-wide set; provide helpers `is_strategy_owned_position`, `position_sym_dir`, `fetch_log_truth_keys`.

## Two admission rules (WS-2.1)
| Rule | Check | Source |
|---|---|---|
| (a) prefix marker | `nt_position_id` contains a known ownership-marker substring | `STRATEGY_PREFIX_TOKENS` |
| (b) log-truth key | `(logical_symbol, direction)` is in the strategy's PG open log | `live_trades WHERE status='open'` |

A position is admitted if **either** rule passes. Rule (a) is fast (substring match); rule (b) requires a live PG query. `admit_cache_position` checks (a) first.

## Dependencies
**stdlib**: `logging`, `typing.{Any, Iterable, Optional}`
**nautilus-core**: NT `Position` object attributes accessed via `getattr` (duck-typed — no import)
**third-party**: none
**local**: none (caller passes `pg_helper` from `nui_sdk.pg_trade_writer`)

## Public interface

### `STRATEGY_PREFIX_TOKENS: frozenset[str]`
Fleet-wide union of all strategy ownership markers. **WARNING**: multi-strategy deployments sharing one venue account MUST pass an explicit per-strategy subset to `is_strategy_owned_position`/`admit_cache_position` — the fleet-wide default will falsely admit sibling positions. The default is safe only for single-strategy deployments and the bridge L3 projector.

Current tokens: `"ATV11-"`, `"S1-"`, `"S1V12-"`, `"NS4DCA-"`, `"NEWSTRATEGY"`, `"VISION"`, `"ADAPTIVE"`, `"-EXTERNAL"`.

### `is_strategy_owned_position(position, prefix_tokens) -> bool`
Returns `True` if the position's `id.value` contains any prefix token (case-insensitive). NETTING-default phantom ids (`<INSTR>-LONG`/`-SHORT`) cannot contain these tokens by construction → zero false-positives on sound deployments.

### `position_sym_dir(position, normalize_symbol=None) -> tuple[str, str]`
Extracts `(logical_symbol_upper, direction)` from an NT Position. Applies NT suffix stripping (`-PERP`, `.BINANCE`, `USDT`/`USDC`/etc). Optional `normalize_symbol` callable invoked first; failures fall back silently to manual stripping.

### `fetch_log_truth_keys(pg_helper, strategy_id) -> set[tuple[str, str]]`
Queries `live_trades WHERE strategy_id = %s AND status = 'open'` via the pg_helper's `._conn`. Returns `set[tuple[str, str]]`. **PG-fail-closed**: returns empty set on any error. See below.

**CRITICAL — idle-in-transaction fix (2026-05-16)**: After the SELECT, calls `conn.rollback()` in a `finally` block. PgTradeWriter opens connections with `autocommit=False`; without the rollback, each call left the connection `idle in transaction` indefinitely. An 8.5-day-old idle-in-tx session from this function (PIDs 160545/160661) blocked the Phase 2 NEW-1 `CREATE UNIQUE INDEX` for 4 hours, causing manager healthz 503s every 5s.

### `admit_cache_position(position, log_truth_keys, prefix_tokens, normalize_symbol) -> bool`
Main admission filter. Applies rule (a) then rule (b). Strategies should `continue` past positions where this returns `False`, with a warning-level log.

## PG-fail-closed semantics
When PG is unavailable:
- `fetch_log_truth_keys` returns `set()` (empty)
- Rule (b) admits nothing
- Rule (a) (prefix marker) still works for own positions with strategy-prefix ids
- Post-restart venue rediscovery uses NETTING-default ids → no rule (a) match → those positions are unexitable via cache until PG recovers
- This is the deliberate trade-off: fail-closed preferred over fail-open (phantom risk)

## Nautilus Trader integration
No direct NT imports. All NT objects are duck-typed via `getattr`. Mirrors the bridge L3 filter in `nui_bridge_actor._project_cache_to_pg`.

## State management
Module-level `STRATEGY_PREFIX_TOKENS` (frozenset, effectively constant).

## Data access
- **DB table read**: `live_trades` — `SELECT symbol, pos_dir WHERE strategy_id = %s AND status = 'open'`
- Connection passed by caller (`pg_helper._conn`)

## Configuration
None — tokens and admission rules are hardcoded.

## ⚠️ Financial data types
None. All operations on strings and position metadata. No price/quantity arithmetic.

## Error handling
- `position_sym_dir`: wraps `normalize_symbol` call in `try/except Exception`; debug-logs failure; falls back to manual stripping.
- `fetch_log_truth_keys`: `try/except Exception` on the full query block; logs exception; returns empty set.
- `fetch_log_truth_keys`: `finally` block ensures `conn.rollback()` always called (idle-in-tx prevention); inner rollback failure logs at ERROR but does not reraise.
- `admit_cache_position`: calls helpers defensively; no raises.

## Known issues
- `STRATEGY_PREFIX_TOKENS` must be kept in sync with `nui_bridge_actor.NUIBridgeActor._STRATEGY_PREFIX_TOKENS` (comment in source). No automated enforcement.
- Multi-strategy deployments must pass per-strategy subset; the default fleet-wide set is a latent trap documented with WARNING comments.

## Test coverage
Test file: MISSING.
Untested: PG-fail-closed path, idle-in-tx rollback path, multi-strategy false-positive trap, normalize_symbol failure fallback, NETTING-default id rejection.
