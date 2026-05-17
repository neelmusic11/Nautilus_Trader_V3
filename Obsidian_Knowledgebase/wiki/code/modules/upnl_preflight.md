---
title: upnl_preflight module
category: code-module
source-file: ../../../../strategy_actor/shared/upnl_preflight.py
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
[[../../../../strategy_actor/shared/upnl_preflight.py]]

## Purpose
Fail-fast guard for UPL-1 live mark-price wiring. Blocks strategy startup when `upnl_stream_enabled=true` but the strategy source has no `subscribe_mark_prices()` or `subscribe_quote_ticks()` call sites.

## Responsibilities
**Primary**: `assert_upnl_wiring(strategy_file, enabled)` — regex-scan the strategy `.py` source at runner boot and raise `UpnlWiringError` if UPL-1 is enabled but subscriptions are absent.
**Secondary**: `resolve_strategy_file(cfg, strategy_dir)` — resolve `cfg['strategy_path']` (`"ModuleName:StrategyClass"` format) to an absolute `.py` file path.

## Background
UPL-1 is the push-driven unrealized P&L stream. A strategy with `nui.upnl_stream_enabled=true` but missing subscription call sites silently falls back to stale mark data — the exact bug UPL-1 was introduced to fix. This preflight runs before class instantiation (static regex analysis, not AST) to catch this drop-out at boot.

## Dependencies
**stdlib**: `logging`, `re`, `pathlib.Path`
**nautilus-core**: none
**third-party**: none
**local**: none

## Public interface

### `UpnlWiringError(RuntimeError)`
Custom exception raised by `assert_upnl_wiring`. Caller (runner) lets it propagate to abort startup.

### `assert_upnl_wiring(strategy_file: str | Path, *, enabled: bool) -> None`
- If `enabled=False`: logs info "skipped" and returns immediately.
- Reads source file (raises `FileNotFoundError` if missing — runner must not proceed with unresolved path).
- Searches for `subscribe_mark_prices(` or `subscribe_quote_ticks(` using `\b` word-boundary anchors.
- If zero matches found and `enabled=True`: raises `UpnlWiringError` with actionable message.
- If matches found: logs info with count and matched function names.

Regex: `r"\b(subscribe_mark_prices|subscribe_quote_ticks)\s*\("` — `\b` prevents false matches on similarly-named disabled variants in comments.

### `resolve_strategy_file(cfg: dict, strategy_dir: str | Path) -> Path`
Parses `cfg['strategy_path']` (`"ModuleName:StrategyClass"` format), extracts the module leaf name, and returns `Path(strategy_dir) / f"{leaf}.py"`. Raises `ValueError` on missing/empty `strategy_path`; raises `FileNotFoundError` if file not found.

## Nautilus Trader integration
None — pure file analysis, no NT runtime objects.

## State management
Module-level `_SUBSCRIBE_PATTERN: re.Pattern` — constant compiled at import.

## Data access
Reads strategy `.py` source file from disk.

## Configuration
- Controlled by `cfg['nui']['upnl_stream_enabled']` (boolean, default `True` per caller convention)

## Financial data types
None.

## Error handling
- `assert_upnl_wiring`: raises `UpnlWiringError` (a `RuntimeError`) on missing wiring — abort semantics, not warn.
- `assert_upnl_wiring`: lets `FileNotFoundError` from `path.read_text()` propagate — caller should not proceed.
- `resolve_strategy_file`: raises `ValueError` on empty `strategy_path`; raises `FileNotFoundError` on missing file.

## Known issues
- Regex analysis cannot detect subscriptions defined in a base class or a helper function imported by the strategy. If the strategy delegates `on_start` to a mixin that calls `subscribe_mark_prices()`, this preflight will falsely raise `UpnlWiringError`. Workaround: add a direct call site in the strategy file or set `upnl_stream_enabled=false` for such strategies.

## Test coverage
Test file: MISSING.
Untested: `enabled=False` skip path, missing file `FileNotFoundError`, zero-match raise, multi-match log, `resolve_strategy_file` with dotted module path, empty `strategy_path`.
