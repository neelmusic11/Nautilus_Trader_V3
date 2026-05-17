---
title: circuit_breaker module
category: code-module
source-file: ../../../../strategy_actor/shared/circuit_breaker.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [halt_detection_gate, risk_state]
linked-db: [metadata]
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: ["check_drawdown_and_halt:equity/peak_equity float params — drawdown threshold calculation"]
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/circuit_breaker.py]]

## Purpose
Process-wide binding to the NT RiskEngine, allowing strategies to trigger HALTED/REDUCING/ACTIVE state changes and check current state without holding a direct engine reference. Implements RR-W1-006.

## Responsibilities
**Primary**: Bind the NT RiskEngine once at boot (`bind_risk_engine`); expose `is_halted`, `is_reducing`, `halt_trading`, `reduce_trading`, `resume_trading`, `check_drawdown_and_halt`.
**Secondary**: Publish risk state changes to NUI metadata SQLite DB (`publish_risk_state`); expose RiskEngine introspection for NUI (`get_max_notionals`, `get_rate_stats`).

## Dependencies
**stdlib**: `logging`, `sqlite3`, `time`, `threading` (via lock on module-level client), `typing.Any`, `os` (test guard only)
**nautilus-core**: `nautilus_trader.core.rust.model.TradingState` (lazy import inside each function)
**third-party**: none
**local**: none

## Public interface

### Setup (call from `run.py` after `node.build()`)
- `bind_risk_engine(engine: Any) -> None` — stores engine in module-level `_risk_engine`
- `bind_nui_metadata(db_path: str, strategy_id: str) -> None` — stores NUI DB coordinates for `publish_risk_state`

### State queries
| Function | Returns | Notes |
|---|---|---|
| `is_halted() -> bool` | True if HALTED | False if no engine bound |
| `is_reducing() -> bool` | True if REDUCING | False if no engine bound |
| `get_trading_state_str() -> str` | `"ACTIVE"/"REDUCING"/"HALTED"/"UNBOUND"/"UNKNOWN"` | String representation |

### State transitions (each calls `publish_risk_state()` on success)
| Function | Effect | Returns |
|---|---|---|
| `halt_trading(reason) -> bool` | Sets RiskEngine → HALTED | True if state changed, False if already halted or unbound |
| `reduce_trading(reason) -> bool` | Sets RiskEngine → REDUCING | True if changed |
| `resume_trading(reason) -> bool` | Sets RiskEngine → ACTIVE | True if changed |

### Drawdown check
`check_drawdown_and_halt(equity, peak_equity, threshold=-0.08) -> bool`
- Computes `dd = (equity - peak_equity) / peak_equity`
- Calls `halt_trading(reason)` if `dd ≤ threshold`
- Returns True if halt was triggered this call
- Returns False if `peak_equity ≤ 0`

### NUI introspection
- `get_max_notionals() -> dict` — `{instrument_id_str: decimal_str}` from RiskEngine max_notional_per_order limits (AL-P2-RISK-003)
- `get_rate_stats() -> dict` — RiskEngine order-rate throttler stats (submit+modify rates, counts, queue size) (AL-P2-ACCT-003)
- `publish_risk_state() -> None` — UPSERTs `risk_trading_state` key into NUI metadata SQLite table

### Test support
- `_bind_for_test(fake_engine)` — Guards with `_assert_test_context()`; only callable in pytest (`PYTEST_CURRENT_TEST`) or with `CIRCUIT_BREAKER_ALLOW_TEST_BIND=1`
- `_unbind()` — Same guard; for test teardown

## NT RiskEngine behaviour when HALTED
- All `SubmitOrder`/`SubmitOrderList` commands → `OrderDenied` event
- `ModifyOrder` commands → rejected
- Cancel commands pass through (positions can be closed)
- `TradingStateChanged` event published on `"events.risk"` topic

NT core refs: `RiskEngine.set_trading_state` (risk/engine.pyx:229), `TradingState` enum (core/rust/model), `TradingStateChanged` (common/messages.pyx), deny on HALTED (risk/engine.pyx:546, 1119).

## State management
| Attribute | Type | Purpose |
|---|---|---|
| `_risk_engine` | `Any\|None` | Bound NT RiskEngine instance |
| `_nui_db_path` | `str` | SQLite path for NUI metadata writes |
| `_nui_strategy_id` | `str` | Strategy ID for NUI metadata writes |

## Data access
- `publish_risk_state`: writes to SQLite `metadata` table — `INSERT ... ON CONFLICT DO UPDATE` on `(strategy_id, key)`. Uses WAL journal mode.

## Configuration
- `bind_risk_engine` called from `run.py` after `node.build()`
- `bind_nui_metadata` called from `run.py` if NUI is enabled

## ⚠️ Financial data types
`check_drawdown_and_halt` accepts `equity: float` and `peak_equity: float` — these represent financial values but are used only for drawdown ratio computation (a statistical threshold check). WARNING-level float use; the function is a gate check, not a financial record write.

## Error handling
- All state-transition functions: wrap `engine.set_trading_state` in `try/except Exception`; log ERROR; return False on failure.
- `is_halted`/`is_reducing`: wrap in `try/except Exception`; return False on failure (fail-open for read-only query).
- `publish_risk_state`: wrap entire SQLite block in `try/except Exception`; log WARNING; never raises.
- `get_max_notionals`/`get_rate_stats`: return empty dict on any exception; log DEBUG.
- `_assert_test_context`: raises `RuntimeError` in non-test context.

## Known issues
None (0 TODOs).

## Test coverage
Test file: MISSING.
Untested: halt/reduce/resume transitions, drawdown threshold boundary, NUI publish failure path, `_bind_for_test` env var guard, `get_rate_stats` internal attribute access.
