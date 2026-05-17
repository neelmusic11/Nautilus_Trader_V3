---
title: position_metadata_mixin module
category: code-module
source-file: ../../../../strategy_actor/shared/position_metadata_mixin.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [state_persistence_mixin, order_lifecycle_mixin]
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: []
open-todos: 0
nt-hooks: [on_position_opened, on_position_closed, on_save, on_load]
---

## Source
[[../../../../strategy_actor/shared/position_metadata_mixin.py]]

## Purpose
Replaces shadow position dicts (`_open_positions: dict[str, OpenPosition]`) across all production strategies with a thin metadata overlay keyed by NT `PositionId`. Implements RR-W1-001.

## Responsibilities
**Primary**: Store strategy-specific metadata (entry_tag, weight, regime, peak_price, etc.) keyed by `PositionId.value` (str). NT cache/portfolio remains the canonical source for position state (qty, side, pnl).
**Secondary**: Provide on_save/on_load serialization, pending order context management, and cache-reconciliation helper.

## Design principles
1. NT cache is single source of truth for position existence/state
2. Metadata keyed by `PositionId` (not symbol string) — avoids AP-8 (symbol collision in multi-position scenarios)
3. Strategy defines its own `EntryMetadata` dataclass via `_metadata_class()`
4. Mixin provides `_save_metadata_state`/`_load_metadata_state` for `StatePersistenceMixin` integration
5. Entry gating uses `portfolio.is_flat(iid)`, NOT shadow dict length
6. Position enumeration uses `cache.positions_open()`, NOT shadow dict

## Dependencies
**stdlib**: `json`, `logging`, `dataclasses.{asdict, dataclass, fields}`, `typing.Any`
**nautilus-core**: `self.cache.positions_open()`, `self.portfolio.is_flat()` (accessed via duck-typed `self.cache`/`self.portfolio`)
**third-party**: none
**local**: none (integrates with [[state_persistence_mixin]] via duck-typed `hasattr` check)

## Public interface

### `BaseEntryMetadata` dataclass
Minimal base: `entry_tag: str = ""`. Strategies extend by subclassing or defining their own dataclass returned from `_metadata_class()`.

### `_init_metadata_mixin() -> None`
Call from strategy `__init__` to initialize internal state. Creates `_position_metadata`, `_pending_entry_ctx`, `_pending_exit_ctx`.

### Pending order context
| Method | Purpose |
|---|---|
| `register_pending_entry(client_order_id_value, metadata)` | Store metadata for in-flight entry order |
| `register_pending_exit(client_order_id_value, symbol)` | Track in-flight exit (dedup guard) |
| `pop_pending_entry_context(client_order_id_value)` | Consume entry context on fill |
| `pop_pending_exit_context(client_order_id_value)` | Consume exit context on fill |
| `clear_pending_order(client_order_id_value)` | Clear both maps for canceled/rejected orders |

### Metadata CRUD
| Method | Purpose |
|---|---|
| `attach_metadata(position_id_value, metadata)` | Called from `on_position_opened` |
| `detach_metadata(position_id_value)` | Called from `on_position_closed`; returns metadata |
| `get_metadata(position_id_value)` | Non-destructive read |
| `has_metadata(position_id_value)` | Existence check |
| `open_metadata_count` | Property: len of metadata dict |
| `all_metadata()` | Shallow copy of entire metadata dict |

### NT cache delegates
| Method | Replaces | Uses |
|---|---|---|
| `open_position_count()` | `len(self._open_positions)` | `cache.positions_open(strategy_id)` |
| `is_flat_for(instrument_id)` | `sym not in self._open_positions` | `portfolio.is_flat(instrument_id)` |
| `get_open_position_for(instrument_id)` | `self._open_positions.get(sym)` | `cache.positions_open(strategy_id, instrument_id)` |
| `iter_open_positions()` | Loop over `_open_positions` | Yields `(Position, metadata\|None)` tuples |

### State persistence helpers
- `_save_metadata_state() -> dict[str, bytes]` — JSON-encodes metadata dict to `{"position_metadata": bytes}`. Returns `{}` if empty.
- `_load_metadata_state(state) -> int` — Restores metadata from saved state dict; filters to known fields (forward-compat). Returns count of restored entries.

### `reconcile_metadata_with_cache() -> tuple[int, int]`
Removes stale metadata (metadata but no open cache position) and logs orphan positions (cache open but no metadata). Returns `(stale_removed, orphan_count)`.

## Nautilus Trader integration
| Hook | Role |
|---|---|
| `on_position_opened` | Call `attach_metadata(event.position_id.value, ctx)` after `pop_pending_entry_context` |
| `on_position_closed` | Call `detach_metadata(event.position_id.value)` to consume metadata |
| `on_save` | Call `_save_metadata_state()` and merge into state dict (or use [[state_persistence_mixin]] auto-integration) |
| `on_load` | Call `_load_metadata_state(state)` to restore |

NT core refs: `Position` (model/position.pyx:38), `PositionOpened/Closed` (model/events/position.pyx), `cache.positions_open` (cache/cache.pyx:5362), `portfolio.is_flat` (portfolio/portfolio.pyx:1640).

## State management
| Attribute | Type | Purpose |
|---|---|---|
| `_position_metadata` | `dict[str, Any]` | PositionId.value → EntryMetadata instance |
| `_pending_entry_ctx` | `dict[str, Any]` | client_order_id.value → EntryMetadata |
| `_pending_exit_ctx` | `dict[str, str]` | client_order_id.value → symbol |

## Data access
- `self.cache.positions_open(strategy_id=self.id)` — NT cache query
- `self.portfolio.is_flat(instrument_id)` — NT portfolio query
- No DB access.

## Configuration
None.

## Financial data types
None in the mixin itself. Strategy-specific metadata dataclasses may contain financial fields — convention is the strategy's responsibility.

## Error handling
- `_load_metadata_state`: wraps JSON decode in try/except; logs WARNING on decode failure.
- `_load_metadata_state`: wraps each metadata instance creation in try/except; logs WARNING per entry; skips bad entries without aborting restore.
- `reconcile_metadata_with_cache`: logs INFO for stale removals, WARNING for orphans.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: `reconcile_metadata_with_cache` stale+orphan logic, `_load_metadata_state` forward-compat field filter, `_save_metadata_state` on empty dict, pending-order context lifecycle.
