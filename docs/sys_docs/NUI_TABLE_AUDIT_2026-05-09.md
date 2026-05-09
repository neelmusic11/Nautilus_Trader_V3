# NUI table-by-table wiring audit — 2026-05-09

Triggered by operator: "i cannot see the capital/slice data in the strategy position table. there are a few more such errors. do a detailed playwright pass for each and every table and check each and every little wiring and connection."

Method: live Playwright walk through every page (Portfolio, Strategy detail × 9 tabs, Logs & Reports × 5 tabs, Health) capturing each table's headers + sample rows, with parallel `curl` against the corresponding backend endpoint to compare what's wired vs what's rendered. For every cell, traced backend field → transform (`nt_data.js`) → store key → render JSX.

Manager state: pg pool 0/32, all watchdogs running, all P0/P1 endpoints 200.

---

## Bugs found and fixed in this pass

### F-1 (P0) · CAPITAL · SLICE column rounds tiny values to "$0 / 0.0%"

- **What the operator sees:** Strategy NS4 → Open positions → DYDX row · `Capital · slice = $0 / 0.0%`. Backend returns `notional_usd: 0.000826`, `slice_pct: 2.01e-05`. Rendering: `$fmt.usd(0.000826, 0)` rounds to `$0`; `slicePct.toFixed(1)` produces `0.0%`. Operator concludes the cell is broken.
- **Fix (`helpers.js` + `v3_app.jsx:1273` + `v3_ext.jsx:1023`):** new `$fmt.usdSmart(n)` and `$fmt.pctSmart(n)` adaptive-precision helpers. `usdSmart`: 0dp ≥ $1, 4dp ≥ $0.01, 6dp otherwise. `pctSmart`: 1dp ≥ 1%, 2dp ≥ 0.01%, `<0.01%` below. Now renders `$0.000826 / <0.01%` — operationally meaningful.

### F-2 (P0) · `/admin/containers` returns HTTP 500 intermittently

- **Cause:** in `_collect_container_stats`, `concurrent.futures.as_completed(..., timeout=…)` raises `TimeoutError` when any future is still pending at the deadline. Uncaught → bubbles up as 500. The 30 s response cache then masked the issue most cycles, but every cache-miss tick had a chance to crash.
- **Fix (`manager.py:3968-3992`):** replaced `as_completed` with `concurrent.futures.wait(..., timeout=5.0, return_when=ALL_COMPLETED)` which never raises on timeout — returns `(done, not_done)` sets. Pending futures are cancelled after the budget. Partial results land in the cache; missing entries render as `—`.

### F-3 (P1) · Recent reports table showed raw class name (`Newstrategy4dcaCTL_NTStrategy-000`)

- **Cause:** the resolver added in commit `570fd48` was only defined in nt_data.js but the call-site at line 1749 still used `codeMap[f.strategy_id]` (the un-resolved lookup).
- **Fix (`nt_data.js:1749`):** replaced with `resolveCode(f.strategy_id)`. Live verified: `fills.strats = ["NS4", "NS4", "NS4", "NS4"]`.

### F-4 (P1) · Strategy → Performance Statistics table renders 7540 rows

- **Cause:** backend `/stats` returns up to thousands of per-symbol stats per strategy (`Win Rate_ZRX`, `Win Rate_币安人生`, …). UI rendered all of them in one non-paginated table — slow to scroll, slow to filter, the gibberish names also indicate a backend/encoding issue (out of UI scope).
- **Fix (`v3_ext.jsx`):** new `ExtendedStatsBlock` component — paginates 50 rows by default, search input filters, "Show 200 more" button. Displays "N of M" count so operators see the dataset size at a glance.

### F-5 (P1) · Datafeeds table cell concatenated `"3m ago" + "0h ago"`

- **Cause (`v3_app.jsx:2255`):** backend returns both `lastFetchMs` and `ageS`. UI rendered both back-to-back without separator; for any age <1 hour the secondary `"0h ago"` was useless padding.
- **Fix:** only render the `ageS` sub-line when `f.ageS >= 3600` (≥1 h), prefixed with `"·"` and a space.

### F-6 (P1) · Risk-engine "Drawdown vs halt" sub-cell always rendered "—"

- **Cause (`v3_app.jsx:2004`):** `haltThresh` is stored as a NEGATIVE fraction (e.g. `-0.25` = halt at -25 % drawdown). The conditional `row.haltThresh > 0` was unreachable for any real strategy, so `% of halt` always rendered as `"—"`. Operators couldn't tell how close a strategy was to its halt.
- **Fix:** compare against `Math.abs(row.haltThresh)` and gate on `row.haltThresh !== 0` instead of `> 0`. Now shows `0% of halt` correctly when drawdown=0 and halt=-25%.

### F-7 (P1) · Recent rejections row showed "0s ago" for a rejection from yesterday

- **Cause (`nt_data.js:937-947`):** `ts_event` from `/risk/rejections` is BIGINT nanoseconds (NT-core convention). The transform's only conversion was the `< 1e12` seconds path; nanoseconds (>1e15) went through unchanged. `Date.now() - 1.778e18` becomes hugely negative, `Math.max(0, …)` clamps to 0, `$fmt.ago` returns "0s ago".
- **Fix:** apply the same `>= 1e15 → /1e6` conversion the fills and order-events transforms already use.

### F-8 (P1) · ReconPanel `state.toUpperCase()` crashed on Health page

(Already fixed in commit `570fd48` — listed here for completeness because it was caught in this same Playwright sweep.)

### F-9 (P1) · Strategy → Detailed → Process panel rendered `NaN GB` / `null%`

(Already fixed in commit `570fd48` for the Detailed-view PROCESS panel sub-cells.)

---

## Tables verified clean (no fixes needed)

These render correctly with current backend data; any blank cell is an honest empty state:

### Portfolio page

| Table | Rows | Status |
|---|---|---|
| Failed entries · action required | 1 | OK — DYDX `CUM_NOTIONAL_EXCEEDS_FREE_BALANCE` from yesterday, retry button correctly disabled (RiskEngine denial has no side/qty) |
| Strategies | 4 | OK — V11/NS4/V12/V1 codes distinct (INT-020), heartbeat thresholds aligned (INT-021), recon awaiting (INT-022) |
| All open positions (`PositionsReport`) | 1 | OK after F-1 fix |

### Strategy detail (NS4 example)

| Table / panel | Status |
|---|---|
| Open positions (per-strategy) | OK after F-1 |
| Performance Peer comparison | OK — 4 distinct codes, all metrics 0 (no closed trades yet) |
| Performance PnL by Period chart | OK |
| Performance Execution quality cards | OK — defensive reads (INT-012) |
| Performance Statistics | OK after F-4 (paginated) |
| Orders → Fills | OK after F-3 (NS4 4 fills visible) |
| Orders → Event stream | OK |
| Logs (filtered to NS4) | OK — 200 lines, V11/V12/NS4/V1 chips |
| Commands (3 panels) | OK — buttons wired to `_dispatchAction` |
| Risk parameters | OK — RISK PARAMETERS table now scope-filtered (commit `570fd48`) |
| Plan | OK — derives from `show_config` + adapter_config; "not published" honest empty state for missing keys |
| Config | OK after `570fd48` (cross-strategy bleed fixed) |
| Metadata | OK — 7 baseline keys (INT-017) |

### Logs & Reports

| Tab | Tables | Status |
|---|---|---|
| Live logs | LogsTable + ReportsTable | OK — 200 logs, 4 fills with correct codes |
| Orders & fills | ReportsTable | OK after F-3 |
| Account | Asset balances · Transfers | OK — 1 USDT row; Transfers honest "not wired" placeholder (INT-018-FOLLOWUP backend gap) |
| Audit | AuditLog | OK — 48 rows, severity filter functional |
| Runbooks | 9 RB-* cards | OK — STATIC-DOC carve-out per policy |

### Health page

| Section / table | Status |
|---|---|
| Live services cards (8) | OK — pgUpnl/SSE/recon all reflect backend |
| Risk engine · per-strategy limits | OK after F-6; "no limit set" sub-text is correct (`/risk/max-notionals` returns `{strategies:{}, count:0}` — no operator-set limits yet) |
| Recent rejections | OK after F-7 |
| Docker containers · 15 | OK after F-2; CPU shows real % for active containers, "—" for idle |
| Database · PostgreSQL 16 cards (4) | OK — schema=1.0, conn=32/100, open_trades=1, uptime=216 h |
| NT component health | OK — 4 strategies all RUNNING |
| Data feeds | OK after F-5 |
| Data pipeline · SSE/uPnL/PG subs cards | OK |
| SSE topics | OK — 0 rows (no live consumers) |
| **PG subscribers** (`live_trades_writer` etc.) | **3 writers ERROR state — backend pipeline issue** (out of UI scope; not a wiring bug). Logged for ops follow-up. |
| Reconciliation per-strategy | OK after `570fd48` (null defaults) |
| Instrument locks | OK — 0 active |
| Orphan trades | OK — 0 orphans, threshold filter works |

---

## Backend gaps surfaced (not UI bugs — file as ops follow-ups)

1. **`/risk/max-notionals` returns `{strategies:{}, count:0}`** — no operator-set risk limits. UI correctly renders "no limit set". Ops decision: configure max notional / max position / max orders/min per strategy.
2. **PG subscribers all ERROR**: `live_trades_writer`, `order_events_writer`, `fills_writer` show `state=error, last_write_s=9999`. The CDC translator pipeline appears broken; UI honestly reports it. Investigate `cdc-translator` container.
3. **`/stats` returns thousands of per-symbol stats** including malformed names like `Win Rate_币安人生` (Chinese characters). Likely an encoding bug or row-explosion in the backend's portfolio-stats writer. **F-4 above paginates it on the UI side; the backend should also be cleaned up.**
4. **`/portfolio.open_trades[].atr` and `.liquidation_price` are null** on spot accounts (NS4). Backend doesn't populate ATR for spot strategies. UI renders "—" honestly.
5. **`/reports/transfers` not implemented** (INT-018-FOLLOWUP). Account → Transfers shows the planned placeholder.

---

## Closed before this audit (in earlier waves)

These were recently observed and fixed before this audit pass, but worth noting for continuity:

- v3_app.jsx ErrorBoundary (INT-012)
- ReconPanel null state (570fd48)
- StrategyConfig cross-strategy bleed (570fd48)
- Strategy header metrics — Number.isFinite guard (570fd48)
- Recent reports class-name → code resolver (570fd48 + this audit completed the call-site wire)

---

## File summary

| File | Bugs fixed in this pass |
|---|---|
| `nui/manager/static/v3/data/helpers.js` | + `usdSmart`, `pctSmart` |
| `nui/manager/static/v3/components/v3_app.jsx` | F-1 (positions Capital·slice), F-5 (datafeeds), F-6 (drawdown halt) |
| `nui/manager/static/v3/components/v3_ext.jsx` | F-1 (positions Capital·slice in PositionsReport), F-4 (`ExtendedStatsBlock`) |
| `nui/manager/static/v3/data/nt_data.js` | F-3 (fills resolver call-site), F-7 (rejections ns timestamp) |
| `nui/manager/manager.py` | F-2 (`as_completed` → `wait`) |
