---
title: gates module
category: code-module
source-file: ../../../../strategy_actor/shared/gates.py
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
float-violations: ["stake_amount:float — used in g9_liq_ok notional check"]
open-todos: 0
nt-hooks: []
---

## Source
[[../../../../strategy_actor/shared/gates.py]]

## Purpose
Implements the canonical gate stack (G1, G2, G9, and extensions) that every Strategy League NT port uses to decide whether to allow a new long/short entry at each bar.

## Responsibilities
**Primary**: Encapsulate all Strategy League entry-filter logic — BTC trend (G1), funding crowding (G2), volume universe filter (G9), and capacity cap — in one reusable `GateStack` class.
**Secondary**: Provide extensions: 4-state regime leverager (G1-REG), BTC EMA200 level (S13), EMA200 slope (S14), per-entry intraday liquidity (G9-LIQ), listing-age filter (RC1), carry size scaler (G2-HO), and volatility size scaler (VSCORE).

## Gate semantics

| Gate | Failure action | Description |
|---|---|---|
| G1 | Block entry + force-exit all open positions | BTC price below SMA(btc_sma_bars) |
| G2 | Block entry only (no force-exit) | Symbol funding rate above IS-calibrated percentile |
| G9 | Symbol excluded at universe selection | Avg daily USDT volume < min threshold; also blacklists LUNA/LUNC/USTC |
| capacity | Block entry | Open trade count ≥ max_open_trades |
| S13/S14 | Soft suppress (no force-exit) | BTC EMA200 level / slope gate alternatives to G1 |

## Dependencies
**stdlib**: `math`, `sqlite3`, `collections.{deque, defaultdict}`, `datetime.{datetime, timedelta}`, `pathlib.Path`, `typing.Optional`
**nautilus-core**: none
**third-party**: none
**local**: none

## Public interface

### `GateStack` class

**Constructor** `__init__(btc_sma_bars, vol_min_usdt_1d, max_open_trades, ...)`:
All parameters are keyword-with-defaults. Key parameters:
- `btc_sma_bars: int = 4800` — 4800 for sub-daily strategies (1h BTC bars = 200 days); 200 for 1d strategies
- `vol_min_usdt_1d: float = 1_000_000` — G9 daily USDT volume floor
- `max_open_trades: int = 10` — capacity hard cap
- `g2_pct: float = 99.0` — IS-calibrated funding percentile threshold

**`g1_ok(btc_closes: deque) -> bool`**
Returns `True` if BTC price > SMA(btc_sma_bars). Returns `False` (block + force-exit required) if below or insufficient warmup bars.

**`calibrate_g2(db_path, is_start, is_end, symbols=None) -> None`**
Reads `funding_rates` table from SQLite, computes per-symbol G2 threshold = g2_pct-th percentile over the IS period. Call once in strategy `on_start()`.

**`g2_ok(symbol: str, current_funding_rate: float) -> bool`**
Returns `True` if funding rate ≤ IS threshold (or symbol not calibrated).

**`g9_ok(symbol: str, avg_daily_vol_usdt: float) -> bool`**
Returns `True` if volume ≥ min threshold. Unconditionally blocks: `LUNA`, `LUNC`, `USTC`.

**`capacity_ok(current_open_count: int) -> bool`**
Returns `True` if `current_open_count < max_open_trades`.

**`g1_regime_state(btc_closes, btc_highs, btc_lows) -> tuple[str, float, float]`**
4-state regime classifier. Returns `(state, long_mult, short_mult)`:
- `"A"` Bull+Stable → (1.00, 1.00)
- `"B"` Bull+Chaotic → (0.70, 0.70)
- `"C"` Bear+Stable → (0.50, 1.00)
- `"D"` Bear+Chaotic → (0.00, 0.50)
Returns `("D", 0.0, 0.5)` on insufficient history (conservative).

**`s13_ok(btc_closes: deque) -> bool`** — BTC EMA200 level gate (soft suppress).

**`s14_ok(btc_closes: deque) -> bool`** — BTC EMA200 slope gate (soft suppress).

**`g9_liq_ok(recent_closes: list, recent_volumes: list) -> bool`**
Returns `True` if avg notional over last `liquidity_lookback_bars` bars ≥ `stake_amount × liquidity_multiple`.

**`rc1_ok(first_bar_ts: datetime, reference_date: datetime) -> bool`**
Returns `True` if symbol has ≥ `min_history_months` months of history before `reference_date`.

**`g2_ho_mult(symbol: str, funding_history: list) -> float`**
Returns carry-based size multiplier: `1.30×` (favourable carry), `0.70×` (crowded), or `1.00×` (neutral).

**`vscore(recent_closes: list) -> float`**
Returns volatility-based size scaler in [0, 1.0]. Below `vol_floor` (150%/yr) → 1.0. Above `2 × vol_floor` → 0.0. Linear between.

**`all_entry_gates_ok(...) -> tuple[bool, str]`**
Runs G1 → G9 → G2 → capacity in order. Returns `(True, "")` or `(False, "G1"|"G9"|"G2"|"MAX_OPEN")`.

## State management
| Attribute | Type | When set |
|---|---|---|
| `_g2_thresholds` | `dict[str, float]` | After `calibrate_g2()` call |
| `_vol_cache` | `dict[str, float]` | (Present but not populated by public methods — reserved for caching) |

## Data access
- `calibrate_g2` reads from a SQLite DB (`funding_rates` table). The path is passed by the caller.
- No PostgreSQL, no message bus, no external APIs.

## Configuration
All gate parameters passed at construction. No env vars or config files read.

## ⚠️ Financial data types

`g9_liq_ok` uses `stake_amount: float` (default 100.0) to compute `stake_amount × liquidity_multiple` for the notional threshold. `stake_amount` represents a dollar position size — it should be `Decimal`.

`⚠️ CRITICAL: stake_amount: float used for financial value (position size in USD) — should be Decimal`

Other `float` usages (`vol_min_usdt_1d`, `g2_pct`, ATR values, EMA values) are indicator/statistical calculations, not financial transaction values. These are WARNING-level only.

## Error handling
- All gates return defensively (`False` / `1.0` / `("D", 0.0, 0.5)`) on insufficient history.
- `calibrate_g2`: no exception handling — SQLite errors propagate. Call this from `on_start()` and let it crash at boot if the DB is missing.
- `_wilder_atr` / `_ema`: return `float("nan")` on insufficient data; callers check with `math.isnan`.

## Known issues
- G7 (volume burst filter) is **intentionally omitted** — not implementable in event-driven NT (requires simultaneous cross-symbol visibility). Comment in source: `G7 is intentionally OMITTED`.
- `_vol_cache` dict is declared but never populated by any public method — appears to be reserved for future use.

## Test coverage
Test file: MISSING.
Untested: G1 with insufficient warmup, G2 calibration from empty DB, regime state transitions, S13/S14 comparison, RC1 edge cases, VSCORE clip bounds.
