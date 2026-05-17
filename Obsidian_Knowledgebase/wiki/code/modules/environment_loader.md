---
title: environment_loader module
category: code-module
source-file: ../../../../strategy_actor/shared/environment_loader.py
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
[[../../../../strategy_actor/shared/environment_loader.py]]

## Purpose
Single module-level registry that maps all Binance endpoints, Docker secrets, environment variable names, and cross-strategy defaults to canonical Python dicts — replacing scattered hardcoded constants across strategies.

## Responsibilities
**Primary**: Own the authoritative mapping from logical config keys to Binance REST hosts, mounted secret paths, env var names, and per-default values.
**Secondary**: Provide `read_secret` and `read_binance_credentials` resolvers that implement the `secrets → env-file → env-var` fallback chain.

## Dependencies
**stdlib**: `os`, `pathlib.Path`, `typing.Optional`
**nautilus-core**: none
**third-party**: `cryptography` (lazy import; only for Ed25519/RSA PEM keys)
**local**: none

## Public interface

### `BINANCE_ENVS: dict[str, dict[str, str]]`
Maps mode (`"live"`, `"demo"`, `"testnet"`) → `{futures_http, spot_http}`.
- `demo.futures_http`: `demo-fapi.binance.com` (canonical Demo Trading host)
- `testnet.futures_http`: `testnet.binancefuture.com` (legacy alias, still resolves)

### `SECRETS: dict[str, str]`
Logical secret name → Docker mounted filename under `/run/secrets/`.
Historical convention: `binance_api_key` (target) sourced from `binance_demo_api_key.secret` on host.

### `LEGACY_SECRETS: dict[str, list[str]]`
Fallback secret names probed when the canonical path is missing. Supports containers not yet migrated to the non-demo naming convention.

### `ENV_VARS: dict[str, str]`
Logical key → env var name (e.g. `"binance_api_key"` → `"BINANCE_API_KEY"`).

### `DEFAULTS: dict[str, object]`
Cross-strategy defaults: `heartbeat_interval_min=3`, `redis_socket_timeout_s=3`, `subscribe_batch_size=50`, `healthcheck_max_age_s=900`, `upnl_stream_interval_ms=5000`.

### `SYMBOL_TEMPLATES: dict[tuple[str, str], str]`
`(venue, account)` → InstrumentId format string:
- `("binance", "spot")` → `"{base}USDT.BINANCE"`
- `("binance", "futures")` → `"{base}USDT-PERP.BINANCE"`

### `resolve_mode(demo: bool, testnet: bool) -> str`
Returns `"demo"` | `"testnet"` | `"live"`.

### `binance_futures_http(mode: str) -> str`
Returns REST host for signed `/fapi` calls.

### `binance_spot_http(mode: str) -> str`
Returns REST host for signed `/api` calls.

### `secret_path(logical: str) -> str`
Returns `/run/secrets/<canonical-name>`.

### `secret_candidates(logical: str) -> list[str]`
Returns canonical + legacy paths; callers probe in order, first existing file wins.

### `env_var(logical: str) -> str`
Returns env var name for a logical key.

### `default(key: str) -> Any`
Returns a cross-strategy default value.

### `symbol_template(venue: str, account: str) -> str`
Returns InstrumentId template. Raises `KeyError` if `(venue, account)` not registered.

### `read_secret(logical, *, env_fallback, env_file_fallback) -> str`
Resolution order: `/run/secrets/` (canonical + legacy) → env-file var → env var directly. Returns `""` on complete miss. Never raises.

### `read_binance_credentials(mode: str) -> tuple[str, str, str]`
Returns `(api_key, api_secret, futures_http)` or `("", "", "")` on miss. Base URL overridable via `BINANCE_FAPI_BASE_URL` env var.

### `apply_env_defaults(mode: str) -> None`
Writes `BINANCE_FAPI_BASE_URL` and `BINANCE_SPOT_BASE_URL` to `os.environ` using `setdefault` (explicit overrides win). Called once by `run.py` at strategy boot.

## Nautilus Trader integration
None — this module has no NT dependencies.

## State management
All state is module-level dicts (immutable at runtime). No mutable state. Tests/tools patch dicts in a context manager — never edit at runtime.

## Data access
None. No DB, no bus, no external APIs.

## Configuration
All configuration IS this module — it is the source of truth. No external config read.

## Financial data types
None. All values are strings (endpoints, secret paths, env var names) or ints (intervals in ms/s). No Price, Quantity, or Decimal.

## Error handling
- `secret_path` / `secret_candidates`: no raises; returns paths regardless of existence.
- `read_secret`: silently swallows `OSError`, `PermissionError` on file reads; returns `""` on miss.
- `read_binance_credentials`: returns `("", "", "")` on missing key/secret.
- `symbol_template`: raises `KeyError` for unregistered `(venue, account)`.
- `apply_env_defaults`: no error handling — if `os.environ` is broken, that's a fatal boot failure.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING — no dedicated test for this module.
Untested scenarios: legacy secret fallback chain, apply_env_defaults idempotency, testnet mode resolution.
