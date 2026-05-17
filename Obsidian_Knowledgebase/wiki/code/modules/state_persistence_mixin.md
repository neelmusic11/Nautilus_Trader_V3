---
title: state_persistence_mixin module
category: code-module
source-file: ../../../../strategy_actor/shared/state_persistence_mixin.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [position_metadata_mixin]
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: []
open-todos: 0
nt-hooks: [on_save, on_load]
---

## Source
[[../../../../strategy_actor/shared/state_persistence_mixin.py]]

## Purpose
Standardized envelope for NT's `on_save`/`on_load` dict[str, bytes] contract with schema versioning, SHA-256 checksum integrity, key validation, and automatic `PositionMetadataMixin` integration. Implements RR-W1-005.

## Responsibilities
**Primary**: Implement `on_save()` and `on_load()` with: schema version tagging, checksum computation/verification, fail-closed unknown-key validation, and `PositionMetadataMixin` delegation.
**Secondary**: Provide `_encode_json`/`_decode_json` static helpers for deterministic JSON serialization.

## Dependencies
**stdlib**: `hashlib`, `json`, `logging`, `typing.Any`
**nautilus-core**: NT `on_save`/`on_load` contract (Actor.on_save: common/actor.pyx:205, Actor.on_load: common/actor.pyx:223)
**third-party**: none
**local**: `position_metadata_mixin` (duck-typed — checks `hasattr(self, "_save_metadata_state")`)

## Public interface

### Subclass hooks (override in each strategy)
| Method | Signature | Purpose |
|---|---|---|
| `_schema_version()` | `-> int` | Current schema version; bump on field changes |
| `_allowed_state_keys()` | `-> frozenset[str]` | Valid custom key names for fail-closed validation |
| `_serialize_custom_state()` | `-> dict[str, bytes]` | Strategy-specific fields to save |
| `_deserialize_custom_state(state, schema_version)` | `-> None` | Restore strategy-specific fields |
| `_accepted_schema_versions()` | `-> set[int]` | Accepted versions on load (default: current + current−1) |
| `_on_load_schema_mismatch(stored_version)` | `-> None` | Called on version outside accepted set |

### `on_save() -> dict[str, bytes]`
Composes: `state_schema_version` + custom fields + `position_metadata` (if mixin present) + `state_checksum` (SHA-256 of all prior keys sorted).

### `on_load(state: dict[str, bytes]) -> None`
Validates and restores. Steps in order:
1. Parse `state_schema_version` (skip on missing/unparseable)
2. Check version in `_accepted_schema_versions()` (call `_on_load_schema_mismatch` if not)
3. Verify `state_checksum` if present (skip if absent — old v1 states may lack it)
4. Validate all keys against `_allowed_state_keys() | _MIXIN_RESERVED_KEYS` (fail-closed)
5. Call `_deserialize_custom_state(state, stored_version)`
6. Call `_load_metadata_state(state)` if `PositionMetadataMixin` present

### `_encode_json(obj: Any) -> bytes`
`json.dumps(obj, sort_keys=True, default=str).encode("utf-8")` — deterministic output; datetimes and Decimals coerced to strings via `default=str`.

### `_decode_json(raw: bytes) -> Any`
JSON decode; returns `None` on `JSONDecodeError`/`UnicodeDecodeError` with WARNING log.

## Reserved keys (managed by mixin)
`state_schema_version`, `position_metadata`, `state_checksum` — strategies must NOT include these in `_allowed_state_keys()`.

## Nautilus Trader integration
| Hook | Role |
|---|---|
| `on_save` | NT calls this to snapshot strategy state (Actor.on_save pyx:205) |
| `on_load` | NT calls this to restore state after restart (Actor.on_load pyx:223) |

## State management
None — the mixin itself has no instance state. All persisted state is owned by the strategy subclass and composed at save/load time.

## Data access
None. The mixin operates purely on in-memory dicts[str, bytes].

## Configuration
None — schema version and allowed keys declared by each strategy subclass.

## Financial data types
None — the mixin handles bytes serialization only. Any financial values in the strategy's custom state are the strategy's responsibility (use `_encode_json` which coerces Decimal to str via `default=str`).

## Error handling
- `on_load`: all validation failures result in `return` (skip restore) with a WARNING log. Never raises.
- `_decode_json`: returns `None` on failure with WARNING. Never raises.
- `_on_load_schema_mismatch`: default implementation logs WARNING and returns. Subclasses can override to raise for fail-closed behaviour.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: checksum mismatch path, unknown keys fail-closed path, schema version migration path, `PositionMetadataMixin` integration, `_on_load_schema_mismatch` override.
