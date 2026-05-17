---
title: sl_gate_mixin module
category: code-module
source-file: ../../../../strategy_actor/shared/sl_gate_mixin.py
date: 2026-05-17
version: wiki/bulk-ingest-2026-05-16
engine-component: strategy-engine
language: python
status: active
layer: strategy
linked-code: [gates]
linked-db: []
linked-bugs: []
linked-tests: []
linked-strategy: []
float-violations: ["_sl_g9_liq_ok:initial_equity/max_open_trades float arithmetic for stake computation", "_sl_load_funding:float(rate) cast from SQLite row"]
open-todos: 0
nt-hooks: [on_start, on_bar]
---

## Source
[[../../../../strategy_actor/shared/sl_gate_mixin.py]]

## Purpose
Mixin providing the 8 extended gates (G2, S13, S14, REG-V11, G9-LIQ, G2-HO, VSCORE, GAMMA stub) that were declared but not wired in the original SL strategy ports.

## Responsibilities
**Primary**: Provide `_sl_entry_blocked(canon)` → `(blocked, reason)` and `_sl_size_mult(canon)` → `float` for every Strategy League strategy via mixin inheritance.
**Secondary**: Manage rolling BTC regime state (SMA, ATR history, sorted mirror for O(log n) percentile), funding rate data from SQLite, and per-symbol vol/liquidity computations.

## Dependencies
**stdlib**: `bisect`, `logging`, `math`, `sqlite3`, `time`, `collections.{defaultdict, deque}`, `typing.Optional`
**nautilus-core**: none (reads `self._btc_closes`, `self._btc_highs`, `self._btc_lows`, `self._sym`/`self._s`, `self.cfg` via duck-typed `getattr`)
**third-party**: none
**local**: none (self-contained; wraps logic from [[gates]] conceptually but re-implements inline)

## Public interface

### `_sl_gates_init() -> None`
Call once from `on_start()` after BTC buffer creation. Initialises all mixin state: BTC buffer auto-detection, REG-V11 rolling structures, funding load. G8/F15.2 idempotency guard: warns loudly if called after bars have been processed (`_sl_reg_prev_close is not None`).

### `_sl_on_btc_bar(high: float, low: float) -> None`
Call from `on_bar()` when processing BTC bars. Feeds `_btc_highs`/`_btc_lows`, advances rolling SMA sum, TR deque, ATR history deque, and sorted mirror.

### `_sl_entry_blocked(canon: str) -> tuple[bool, str]`
Runs S13 → S14 → G2 → G9-LIQ → SIZE=0 guard in order. Returns `(True, reason)` if any gate fires, `(False, "")` if all pass. Call after G1/G9/RC1 in `on_bar()`.

### `_sl_size_mult(canon: str) -> float`
Combines REG-V11, G2-HO, VSCORE multipliers. Returns float in (0, 1.3]. Multiply base position size by this value.

### `_sl_reload_funding() -> bool`
Manual reload hook for periodic recovery from SQLite failures. Returns `True` iff funding loaded and fresh. Intended for strategy timer callbacks.

### Private gate helpers (not part of external contract but documented)
| Method | Gate | Logic |
|---|---|---|
| `_sl_s13_ok()` | S13 | BTC close > EMA(200, alpha=2/201) |
| `_sl_s14_ok()` | S14 | EMA(200) now > EMA(200) 24 bars ago |
| `_sl_g2_ok(canon)` | G2 | funding[-1] ≤ threshold; fail-closed if data missing/stale/errored |
| `_sl_g9_liq_ok(canon)` | G9-LIQ | avg 5-bar notional ≥ stake × 10 |
| `_sl_regime_state()` | REG-V11 | 4-state: A(1.0/1.0), B(0.7/0.7), C(0.5/1.0), D(0.0/0.5) |
| `_sl_g2_ho_mult(canon)` | G2-HO | carry pct-rank: ≥0.80 → 0.7×; 0.40-0.80 building → 1.3×; else 1.0× |
| `_sl_vscore(canon)` | VSCORE | annualised RV vs vol_floor=1.50; clips 0–1.0 |
| GAMMA | stub | Not implemented — placeholder in `_sl_entry_blocked` |

## Nautilus Trader integration
| Hook | Role |
|---|---|
| `on_start` | Call `_sl_gates_init()` after BTC buffer init |
| `on_bar` | Call `_sl_on_btc_bar(high, low)` for BTC bars; call `_sl_entry_blocked(canon)` before entry |

Reads these strategy attrs via `getattr` (no NT import required):
- `self.cfg` — gate enable flags, `db_path`, `btc_sma_bars`, `initial_equity`, `max_open_trades`, `g2_thresholds`, `universe`
- `self._btc_closes` / `self._btc_sma_buf` / `self._btc_1h` — BTC close buffer (auto-detected)
- `self._btc_highs`, `self._btc_lows` — BTC OHLC (created by mixin if absent)
- `self._sym` / `self._s` — per-symbol state dict for liquidity / VSCORE

## State management
All state created in `_sl_gates_init()`:

| Attribute | Type | Purpose |
|---|---|---|
| `_sl_btc_closes_ref` | `str` | Name of the BTC closes attr on the strategy |
| `_btc_highs`, `_btc_lows` | `deque` | Created if not present; maxlen = btc_sma_bars + 9000 |
| `_sl_reg_sma_sum` | `float` | Rolling sum of last sma_bars BTC closes |
| `_sl_reg_prev_close` | `float\|None` | Previous BTC close (TR computation) |
| `_sl_reg_tr_deque` | `deque(maxlen=168)` | Last 168 TRs for ATR calculation |
| `_sl_reg_tr_sum` | `float` | Rolling sum of TR deque |
| `_sl_reg_atr_hist` | `deque(maxlen=8761)` | ATR history for percentile rank |
| `_sl_reg_atr_sorted` | `list[float]` | G8/F15.3 sorted mirror of atr_hist; enables O(log n) bisect rank |
| `_sl_funding` | `dict[str, list[float]]` | Per-symbol funding rate history |
| `_sl_funding_loaded` | `bool` | Whether last load succeeded |
| `_sl_funding_loaded_at` | `float` | Monotonic timestamp of last successful load |
| `_sl_funding_load_error` | `str\|None` | Last error repr from `_sl_load_funding` |
| `_sl_g2_fail_closed_count` | `int` | Counter for NUI/ops visibility |
| `_sl_g2_load_failures` | `int` | Load failure counter |

## Data access
- `_sl_load_funding`: reads `funding_rates` table from SQLite at `cfg.db_path`. Columns: `symbol`, `ts_ns`, `rate`.
- No PostgreSQL reads.

## Configuration
All parameters from `self.cfg`:
| Key | Default | Effect |
|---|---|---|
| `g2_enabled` | False | Enable G2 funding crowding block |
| `s13_enabled` | False | Enable S13 BTC EMA200 level gate |
| `s14_enabled` | False | Enable S14 BTC EMA200 slope gate |
| `reg_v11_enabled` | False | Enable REG-V11 regime scaler |
| `g9_liq_enabled` | False | Enable G9-LIQ liquidity gate |
| `g2_ho_enabled` | False | Enable G2-HO carry scaler |
| `vscore_enabled` | False | Enable VSCORE vol scaler |
| `gamma_enabled` | False | Enable GAMMA gate (stub) |
| `g2_fail_mode` | `"closed"` | `"open"` to restore pre-P06 fail-open behaviour |
| `btc_sma_bars` | 4800 | BTC SMA period for G1/REG-V11 |
| `db_path` | `""` | Path to funding-rate SQLite DB |

## ⚠️ Financial data types
- `_sl_g9_liq_ok`: computes `stake = initial_equity / max_open_trades` as `float` arithmetic. `initial_equity` is a financial value — WARNING-level float use (indicator/threshold calculation, not transaction recording).
- `_sl_load_funding`: `float(rate)` cast on each SQLite row — rates are statistical values, not financial transaction values. WARNING-level.

## Error handling
- `_sl_load_funding`: wraps SQLite connect+execute in `try/except Exception`; logs ERROR; records `_sl_funding_load_error`. Does NOT reset existing funding data on failure (last-good-curve bridging).
- `_sl_g2_ok`: checks `data_missing or data_stale or load_failed` → fail-closed (or fail-open if `g2_fail_mode="open"`). Increments `_sl_g2_fail_closed_count`.
- `_sl_g9_liq_ok`, `_sl_vscore`: return `True`/`1.0` on missing data (conservative — allows entry).
- `_sl_entry_blocked`: all sub-checks are safe; SIZE=0 guard prevents zero-size entries.

## Known issues
- G8/F15.2: calling `_sl_gates_init()` after bar processing resets rolling state; warned but not blocked.
- GAMMA gate is a stub (not implemented); the enable flag has no effect beyond logging at init.
- VSCORE fallback returns 1.0 when strategy lacks a `closes` deque per symbol — most SL strategies hit this fallback. VSCORE is effectively disabled unless the strategy tracks per-symbol closes.
- `_FUNDING_PRELOAD_BARS = 200` is declared but not enforced — the load query fetches all history for the universe.

## Test coverage
Test file: MISSING.
Untested: G8/F15.2 double-init warning, REG-V11 sorted-mirror eviction, G2 fail-closed path, G2 fail-open rollback, funding staleness TTL, VSCORE with closes deque, all regime state transitions.
