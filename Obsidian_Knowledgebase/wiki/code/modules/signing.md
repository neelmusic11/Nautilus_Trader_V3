---
title: signing module
category: code-module
source-file: ../../../../strategy_actor/shared/signing.py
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
[[../../../../strategy_actor/shared/signing.py]]

## Purpose
Provides the three primitives required by every signed Binance REST call — timestamp, canonical query-string construction with HMAC-SHA256 signature, and API key header — as a shared helper with zero I/O or state.

## Responsibilities
**Primary**: Implement Binance's SIGNED request scheme: `urlencode(params)` + HMAC-SHA256 hexdigest appended as `&signature=<hex>`.
**Secondary**: Support Ed25519 and RSA PEM private keys as alternatives to HMAC (lazy import of `cryptography`).

## Dependencies
**stdlib**: `base64`, `hashlib`, `hmac`, `time`, `urllib.parse.{quote, urlencode}`
**nautilus-core**: none
**third-party**: `cryptography` (lazy import only for PEM keys)
**local**: none

## Public interface

### `now_timestamp_ms() -> int`
Returns current wall-clock time in milliseconds since epoch. Used as the `timestamp` request parameter.

### `sign_query(params: dict, api_secret: str) -> str`
Produces canonical signed query string.
- Copies `params` (never mutates caller's dict)
- Auto-populates `timestamp` (current ms) and `recvWindow` (10,000 ms) if absent
- URL-encodes via `urlencode(params, doseq=True)`
- Dispatches to HMAC-SHA256 (hex), Ed25519 (URL-safe base64), or RSA-PKCS1v15-SHA256 (URL-safe base64) based on `api_secret` content
- Returns `"{qs}&signature={hex}"` ready to append to URL or POST body
- Raises: `ValueError` if `api_secret` is empty; `ValueError` if PEM key type is unsupported

### `binance_headers(api_key: str) -> dict`
Returns `{"X-MBX-APIKEY": api_key}`.
Raises: `ValueError` if `api_key` is empty.

## State management
None — pure functions, no mutable state, no caching.

## Configuration

| Key | Source | Value | Effect |
|---|---|---|---|
| `_DEFAULT_RECV_WINDOW_MS` | hardcoded | 10,000 ms | Binance recvWindow for signed requests |

> **Note**: `_DEFAULT_RECV_WINDOW_MS` was doubled from 5,000 to 10,000 ms on 2026-05-04 after production `-1021` errors (timestamp outside recvWindow) at 04:45 UTC under transient API gateway latency. 10s is well below Binance's 60s maximum.

## Financial data types
None — operates on strings and integers only. Timestamps are plain `int`.

## Error handling
- `sign_query`: raises `ValueError` on empty secret; raises `ValueError` on unknown PEM key type; never swallows exceptions from `cryptography`.
- `binance_headers`: raises `ValueError` on empty key.
- No internal try/except — all errors propagate to caller.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: PEM Ed25519 key signing, PEM RSA key signing, empty `api_secret`, `recvWindow` override by caller.
