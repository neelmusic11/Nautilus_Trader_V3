---
title: futures_risk module
category: code-module
source-file: ../../../../strategy_actor/shared/futures_risk.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [signing]
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: ["get_strategy_equity:float return — financial equity value", "initial_equity/realized_pnl_tally:float inputs", "margin_ratio_ok:all params float — financial values used in gate calculation"]
open-todos: 0
nt-hooks: [on_start]
---

## Source
[[../../../../strategy_actor/shared/futures_risk.py]]

## Purpose
Binance USD-M futures risk and leverage facility. Provides per-strategy equity isolation (Architecture B2), idempotent leverage/margin-type configuration, and a margin gate check for pre-entry validation.

## Responsibilities
**Primary**: `set_symbol_leverage` — signed Binance REST calls to configure leverage and margin type per symbol; idempotent via process-local cache.
**Secondary**: `get_strategy_equity` — isolated per-strategy equity computation (initial_equity + realized_pnl_tally + mark-to-market unrealized PnL from NT cache). `margin_ratio_ok` — pre-entry margin buffer gate.

## Per-strategy equity isolation
Multiple strategies share one Binance sub-account. Using raw account balance for sizing creates a collision — every strategy sizes against the same pool. The correct accounting is:

```
strategy_equity(s) = cfg(s).initial_equity
                   + s._realized_pnl_tally
                   + sum(pos.unrealized_pnl(mark) for pos in positions_open(strategy_id=s.id)
                         if mark in s._latest_mark)
```

NT tags every position with `strategy_id`, so `cache.positions_open(strategy_id=strategy.id)` returns only positions belonging to this strategy even when multiple strategies coexist in the same NT runtime.

## Dependencies
**stdlib**: `random`, `threading`, `time`, `typing.{TYPE_CHECKING, Optional}`
**nautilus-core**: `Strategy` (TYPE_CHECKING only); `strategy.cache.positions_open`, `pos.unrealized_pnl(mark)`, `pos.instrument_id` (duck-typed at runtime)
**third-party**: `requests`
**local**: `signing` (`binance_headers`, `sign_query`)

## Exception hierarchy
| Exception | Condition |
|---|---|
| `FuturesRiskError` | Base class |
| `FuturesRiskAuthError` | HTTP 401/403 — bad credentials |
| `FuturesRiskRateLimited` | HTTP 418/429 after all retries |
| `FuturesRiskSymbolError` | HTTP 4xx with Binance error code (bad symbol/params) |
| `FuturesRiskServerError` | Network error, HTTP 5xx, or invalid JSON after retries |

## Public interface

### Module-level singleton management
- `configure(api_key, api_secret, base_url=fapi.binance.com) -> None` — initialise process singleton; call once from `on_start()`. Thread-safe (locks `_client_lock`). Safe to call again with new credentials.
- `set_symbol_leverage(symbol, leverage, margin_type) -> None` — delegate to singleton; raises `FuturesRiskError` subclass on failure. `configure()` must have been called first.
- `get_strategy_equity(strategy) -> float` — per-strategy equity; never raises (falls back to `initial_equity + realized_pnl_tally` on any error).
- `margin_ratio_ok(*, new_notional, equity, free_margin, leverage, buffer) -> bool` — returns True iff `free_after_entry ≥ buffer × equity`.

### `FuturesRiskClient` class
Signed Binance REST client with idempotency and retry.

| Method | Purpose |
|---|---|
| `set_symbol_leverage(symbol, leverage, margin_type)` | POST `/fapi/v1/marginType` + `/fapi/v1/leverage`; cache key `(symbol, lev_int, margin_type_norm)` |
| `_post_signed(path, params)` | Internal signed POST with exponential backoff retry |

Retry config: `max_retries=3`, `backoff_base=0.5s`, `cap=4.0s` + jitter 0–0.25s.
Binance error `-4046` ("no need to change margin type") is swallowed — idempotent success.
`Content-Type: application/x-www-form-urlencoded` is set explicitly to prevent `-1022` signature errors on some gateways.

## Nautilus Trader integration
`get_strategy_equity` accesses:
- `strategy.config.initial_equity`
- `strategy._realized_pnl_tally`
- `strategy._latest_mark` (UPL-1 mark-price cache: `dict[InstrumentId, Price]`)
- `strategy.cache.positions_open(strategy_id=strategy.id)`
- `pos.unrealized_pnl(mark).as_double()`

## State management
| Attribute | Type | Purpose |
|---|---|---|
| `_client` | `FuturesRiskClient\|None` | Process singleton REST client |
| `_client_lock` | `threading.Lock` | Protects singleton assignment |
| `FuturesRiskClient._applied` | `set` | Idempotency cache: `(symbol, lev_int, margin_type_norm)` |
| `FuturesRiskClient._lock` | `threading.Lock` | Protects `_applied` set |

## Data access
- Binance REST: `POST /fapi/v1/marginType`, `POST /fapi/v1/leverage` (signed)

## Configuration
| Key | Source | Default |
|---|---|---|
| `api_key` | Passed to `configure()` | — |
| `api_secret` | Passed to `configure()` | — |
| `base_url` | Passed to `configure()` | `https://fapi.binance.com` |

## ⚠️ Financial data types
- `get_strategy_equity`: returns `float` for equity in USDT — this is a financial value. WARNING-level: used as a computation input to position sizing, not a stored financial record.
- `initial_equity`, `_realized_pnl_tally`: `float` inputs from strategy config/state — WARNING-level (same pattern: sizing computation).
- `margin_ratio_ok`: all financial parameters (`new_notional`, `equity`, `free_margin`, `leverage`) are `float` — WARNING-level (gate calculation, not transaction record).

## Error handling
- `get_strategy_equity`: all attribute reads wrapped in try/except; missing attributes fall back to 0.0 with WARNING log; `positions_open` failure returns floor equity (initial + realized); individual position `unrealized_pnl` failures skip that position and increment `missing_marks` counter.
- `FuturesRiskClient._post_signed`: retries 418/429/5xx with exponential backoff; immediate raise on 401/403; `FuturesRiskSymbolError` on 4xx with Binance code.
- `configure`: raises `ValueError` on empty api_key/api_secret.
- `_get_client`: raises `RuntimeError` if `configure()` not called.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: idempotency cache hit/miss, -4046 swallow, retry backoff, all exception subtypes, `get_strategy_equity` missing marks fallback, multi-strategy isolation, `margin_ratio_ok` all edge cases.
