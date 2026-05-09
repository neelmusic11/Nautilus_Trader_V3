# NUI Review — 2026-05-09 (live system, paper-black, manager 8096)

Operator: neelesh · Reviewer: Claude (Opus 4.7) · Method: backend curl ground-truth + Playwright on Chrome 148 (1600×1100) · Login: `admin`

> **TL;DR — root causes of "stale or wrong" data**
> 1. Manager's PostgreSQL connection pool is **exhausted** → 7 endpoints return HTTP 500, `db-stats`, `component-health`, `quotes`, `risk/rejections`, `risk/max-notionals`, `risk/rate-utilization`, `reports/order-events`, `reports/fills`, `strategies/*/execution_quality`, `strategies/*/risk/funding`.
> 2. The PG → SSE upnl_pg subscriber has not received an event for **~11.7 h** (`last_event_age_s = 42128`, threshold 120 s). All live uPnL ticks, position-update ticks, regime ticks, recon ticks, ws-health ticks etc. are silent.
> 3. `admin/sse_clients = 0` and `admin/pg_subscribers = 0` — the broadcaster has no live consumers. SSE events never reach the browser.
> 4. **Reactivity bug in NUI** — `fetchAllData()` populates `window.NTStore` but the React tree only re-renders parts of itself. Several pages still show "Loading strategies…" or empty tables until you call `NTBus.forceUpdate()`. Until that lands, every freshly opened page is wrong on first paint.
> 5. **PerformanceTab crashes the whole app** — `eq.slippageBps` (v3_ext.jsx:192) has no guard. Whenever `execution_quality` returns 500 the React tree blanks. There is no error boundary, so a single failing endpoint detonates the UI.
> 6. **Auth sliding refresh broken** — 15 min after login a tab change pushes the operator to the login screen. Refresh-token cookie (30 d) is present but not auto-applied on 401.

---

## 1. Backend ground-truth (sampled at 2026-05-09 01:31 UTC, ~15 min after the screenshots)

| Endpoint | Result | Note |
|---|---|---|
| `GET /api/v1/version` | 200 `{"version":"1.0"}` | OK |
| `GET /api/v1/health` | 200 `{"status":"ok"}` | Public liveness |
| `POST /api/v1/token/login` (`{password:"admin"}`) | 200 + cookies | OK |
| `GET /api/v1/admin/health` | 200 but `ok:false` | **`pg.ok=false PoolError: connection pool exhausted`** · **`pg_upnl.ok=false no UPNL_TICK in 42128s`** |
| `GET /api/v1/portfolio` | 200 — 4 strategies | Equity peak/heartbeat/last_data_ts populated |
| `GET /api/v1/account-state` | 200 — 4 strategies | Each `balance_total=5000`, `margin_used=0`, `unrealized_pnl=0`, `account_type="futures"`, `source="binance_fapi_v2_account"` |
| `GET /api/v1/regime` | 200 | `state=B`, `btcPrice=80320.56`, `asOf=2026-05-09 01:10 UTC`, `history=[A@2026-05-07,B@2026-05-08]` |
| `GET /api/v1/quotes` | **500** `{"detail":"Quotes query failed"}` | PG pool |
| `GET /api/v1/component-health` | **500** `{"detail":"Component health query failed"}` | PG pool |
| `GET /api/v1/risk-status` | 200 — 4 strategies ACTIVE | NS4 equity=4094, V11=1500, V1=V12=1000 each |
| `GET /api/v1/risk/rejections?limit=5` | **500** `{"detail":"Rejection query failed"}` | PG pool |
| `GET /api/v1/risk/max-notionals` | **500** | PG pool |
| `GET /api/v1/risk/rate-utilization` | **500** | PG pool |
| `GET /api/v1/admin/datafeeds` | 200 | 5 feeds, all "fresh" (4 strategy market-data + PG candles ageS=5498) |
| `GET /api/v1/admin/containers` | 200 | 15 containers, all healthy except postgres-dr `degraded` |
| `GET /api/v1/admin/sse_clients` | 200 | `count=0, topic_count=0` — **no live SSE consumers** |
| `GET /api/v1/admin/pg_subscribers` | 200 | `count=0` — **no PG-NOTIFY listeners** |
| `GET /api/v1/admin/upnl_stream_metrics` | 200 | Last emit `1778248170` ≈ 24 h ago. `received=7581`, `coalesced=55`, `flushed=7526` |
| `GET /api/v1/admin/system-stats` | 200 | host load_5m=2.25, ram=55%, disk=84%, uptime 8d15h |
| `GET /api/v1/admin/db-stats` | 200 but `_error="connection pool exhausted"` | PG pool |
| `GET /api/v1/admin/nui_metadata` | 200 | `metadata=[], count=0` — **manager state never written** |
| `GET /api/v1/audit?limit=5` | 200 | 42 entries, latest "received" `/diagnose` from telegram |
| `GET /api/v1/notifications/feed?limit=5` | 200 | 37 entries, last is STALE_DATA_RECOVERED on candles_1h |
| `GET /api/v1/reports/order-events?limit=5` | **500** `{"detail":"Order events query failed"}` | PG pool |
| `GET /api/v1/strategies/ns4dca_ctl_binance_nt/equity?limit=5` | 200 | 5 rows ~3 min apart, equity 4094.034..., `open_positions: 1` |
| `GET /api/v1/strategies/at_v11_ho_binance_nt/equity?limit=5` | 200 | 5 rows, `open_positions: 0` |
| `GET /api/v1/strategies/{sid}/execution_quality?days=30` | **500** all four | **Crashes PerformanceTab** |
| `GET /api/v1/risk/funding?strategy={sid}&days=1` | **500** all four | PG pool |

---

## 2. Master inventory — page → table/chart/panel → component → endpoints → status

### A. Portfolio page · `PortfolioPage` (v3_app.jsx:505)

| # | Element | Component / line | Endpoints (REST + SSE) | Status today | Issue |
|---|---|---|---|---|---|
| A1 | **Top KPI strip** (Total / Free / In positions / Margin / PnL today / PnL 7d / Open positions / BTC regime) | `AggKpi` (v3_app.jsx:413) | `GET /portfolio`, `GET /account-state`, `GET /regime` | **PARTIAL** | First paint shows `0 strategies · $0` (reactivity bug). After `NTBus.forceUpdate()` the cards populate. **Free = Total = $7,594** is misleading (it sums per-strategy allocated equity); the tooltip's "futures wallet $14,996 / $9,997 / $4,999" is the actually correct number — fix is to either rename the KPIs or show venue values. **Margin Ratio 33.3% in card vs 20% in Account tab** — two different denominators. |
| A2 | **BTC Regime band** (4 state cards + price/SMA200/ATR/multipliers + history dots) | `BtcRegimePanel` (v3_app.jsx:347) | `GET /regime` | **PARTIAL** | "Recent history · 12 cycles" but backend only has 2 entries (May 7 + May 8). Label is hardcoded copy. "as of 26m ago" drifts up because regime is only re-computed every 4 h and the data updater alert fired on candles_1h staleness. |
| A3 | **Failed entries · action required** table | inline in `PortfolioPage` | `GET /reports/failed-entries?limit=50` (NTBus.refreshFailedEntries) + actions `POST /strategies/{sid}/orders/resubmit`, `POST /reports/failed-entries/dismiss` | **CONNECTED** | 1 row (NS4/DYDX, 20h ago, `CUM_NOTIONAL_EXCEEDS_FREE_BALANCE`). Side/Qty=`—/0` (RiskEngine denial). Retry correctly disabled. ✓ |
| A4 | **Strategies** table | inline in `PortfolioPage` | derived from `NTStore.strategies` populated by `GET /portfolio`, `GET /risk-status`, per-strategy `GET /strategies/{sid}/profit`, `GET /strategies/{sid}/equity?limit=120`, `GET /strategies/{sid}/{daily,weekly,monthly}` | **WIRED but stale UX** | (1) Two strategies share `code="V1"` (`s1_vd_binance_nt` and `s1_vd_v12_bidir_binance_nt`); the chip dedup later in PositionsReport drops one filter chip. (2) **Heartbeat chip says `hb 2-3m` but header chip says "all heart-beats green"** — header threshold (>120 s for `staleHeartbeats`) does not match per-row label rule (>60 s = red). V11 row showed `hb 3m`/190 s yet not flagged stale. (3) **All four rows show `0 · 0L/0S` positions** even though `ns4dca` equity stream has `open_positions: 1`. Positions never made it into `NTStore.positions` (PG pool blocking quotes/positions). (4) `RECON CLEAN · 0 ok / 0 pend / 0 conf / 0 unmg · last 0s ago` — `0s ago` is the default for `lastRunS` when never reported; "CLEAN" badge is misleading. (5) PnL today / Unreal / 7d / Trend sparkline all `+$0` — derived from missing fills/order-events. |
| A5 | **Data flow health** chip | inline conditional (`positions.length>0`) | derived from `NTStore.positions[i].staleSecs` | **HIDDEN** | Skipped because positions empty (see A4 #3). When wiring is fixed, this should render. |
| A6 | **All open positions** table | `V3.PositionsReport` (v3_ext.jsx:894) | reads `NTStore.positions` from `GET /portfolio` open_trades + SSE `position_changed`/`upnl_tick` | **EMPTY** | Same upstream issue as A4 #3 + dead PG NOTIFY pipeline. Filter chip duplication (`V11 / V1 / V1 / NS4`). |
| A7 | **Header chip** "all heart-beats green · last recon 0s ago" | inline | `NTStore.manager.staleHeartbeats`, `NTStore.systemHealth.recon.lastRunS` | **WRONG** | `lastRunS=0` because PG-pool blocks reconciliation_status. It says "green" while per-row chips show red-amber heartbeats. |
| A8 | **Topbar status** "ALL SYSTEMS 1/2" | banner | `GET /admin/health` | **CONNECTED** | 1/2 reflects pg/sqlite split (PG pool exhausted). ✓ |
| A9 | **Topbar alert ribbon** | banner status | `GET /notifications/feed` + SSE `notification` | **CONNECTED** | Cycles between `STALE_DATA` and `STALE_DATA_RECOVERED` from candles_1h. ✓ |

### B. Strategy page · `StrategyPage` (v3_app.jsx:817)

| # | Element | Component / line | Endpoints | Status today | Issue |
|---|---|---|---|---|---|
| B0 | **Page guard** "Loading strategies…" | StrategyPage:838 | `NTStore.strategies.find(...)` | **STALE** | First paint after navigation often stays on loading because of the same NTStore reactivity bug. `NTBus.forceUpdate()` clears it. |
| B1 | **Strategy header** (Running / hb / RECON CLEAN / up 0h / 0% cpu / 0.0G) | StrategyPage:824-… | `GET /portfolio`, `GET /admin/containers` | **PARTIAL** | "up 0h", "0% cpu", "0.0G" are placeholder zeros — container metrics not joined to strategy. |
| B2 | **Strategy KPI strip** (Equity / PNL today / PNL 7d / Positions / Last signal) | StrategyPage:… | `GET /portfolio`, `GET /strategies/{sid}/profit`, `GET /strategies/{sid}/equity` | **PARTIAL** | "0 trades total" is correct (no fills). "+$0.00 · realised +$0 · unreal +$0" reflects no closed trades + dead uPnL stream. |
| B3 | **NET PNL · EQUITY CURVE** chart with 1D/1W/1M/3M/YTD/All + Line/Bar + Drawdown overlay | inline `Spark`/`PnlBars` | `GET /strategies/{sid}/equity?limit=120` | **WIRED but UX broken** | Backend returns ~5 hourly samples; chart says **"2026-05-10 → 2026-05-09 · 0 daily points"** — start/end inverted. Likely off-by-one with empty buckets. |
| B4 | **OPEN POSITIONS** per-leg table (LEG/SYM/DIR/QTY/ENTRY/LTP/PNL/SL·DIST/ATR/CAPITAL·SLICE/LIQ/RECON/AGE/PER-LEG ACTIONS) | `StrategyOverview` (v3_app.jsx:947) | `NTStore.positions` filtered by `s.code` + SSE `upnl_tick`, `position_changed` | **EMPTY** | Same as A6. Even ns4dca's known `open_positions:1` doesn't appear. |
| B5 | **Performance** sub-tab | `V3.PerformanceTab` (v3_ext.jsx:143) | `GET /strategies/{sid}/{daily,weekly,monthly}`, `GET /strategies/{sid}/execution_quality?days=30` | **CRASHES** | `eq.slippageBps` at v3_ext.jsx:192 — `eq=undefined` when execution_quality returns 500. **Whole app blanks.** No error boundary. |
| B6 | **Orders** sub-tab | `V3.OrdersTab` (v3_ext.jsx:459) | `GET /strategies/{sid}/trades?status=closed&limit=50`, `GET /reports/order-events`, `GET /reports/fills` | **EMPTY** | order-events/fills both 500. |
| B7 | **Logs** sub-tab | `StrategyLogsTab` (v3_app.jsx:919) | SSE `log` filtered by strategy + `GET /admin/container-logs` | **EMPTY** | SSE has 0 clients → no events. Container-logs available but only on demand. |
| B8 | **Commands** sub-tab | `V3.CommandsTab` (v3_ext.jsx:287) | actions only — POST `/strategies/{sid}/{start,stop,pause,resume,reload_config,reset_halt,forceexit,reconcile,recon/{adopt,accept}}` | not visited | should be functional |
| B9 | **Risk & Funding** (Detailed view only) | `StrategyRisk` (v3_app.jsx:1473) | `GET /risk/funding?strategy={sid}&days=1`, `GET /risk-status`, `GET /risk/max-notionals` | **EMPTY/500** | All three endpoints 500. Tab will likely show empty cards. Not visited (Detailed view not toggled). |
| B10 | **Plan** (Detailed view only) | `StrategyPlan` (v3_app.jsx:1586) | per-strategy plan from `metadata` table via `GET /strategies/{sid}/show_config` or `metadata_schema` | not visited | unknown, not visited |
| B11 | **Config** (Detailed view only) | `StrategyConfig` (v3_app.jsx:1647) | `GET /strategies/{sid}/show_config` | not visited | unknown |
| B12 | **Metadata** sub-tab | `V3.MetadataTab` (v3_ext.jsx:427) | `GET /admin/nui_metadata` | **EMPTY** | `nui_metadata` returns `{metadata:[],count:0}` — manager has never written nui_metadata rows. |

### C. Logs & Reports page · `LogsReportsPage` (v3_app.jsx:1700)

| # | Element | Component / line | Endpoints | Status today | Issue |
|---|---|---|---|---|---|
| C1 | **Live logs** stream + filter bar (LEVEL all/info/warn/err/dbg, STRATEGY chips) | inline (LogsReportsPage:1715-…) | SSE `log` event | **EMPTY** | "Tailing five strategies + sys" — copy says **five** but only **four** strategies exist. SSE = 0 clients so no live events. |
| C2 | **Recent reports** entry/exit/stop table | inline | `GET /reports/order-events?limit=200` | **EMPTY** | endpoint 500 + STRATEGY chip set missing per-strategy chips because `NTStore.strategies` empty at first render. |
| C3 | **Orders & fills** sub-tab | `V3.OrdersTab` style table | `GET /reports/order-events`, `GET /reports/fills` | **EMPTY** | both 500. |
| C4 | **Account** sub-tab | `V3.AccountReport` (v3_ext.jsx:1033) | `GET /account-state`, `GET /portfolio` | **CONNECTED** ✓ | Total $24,996, Free $19,997 (80%), Used $4,999 (20%), Margin Ratio 20%. Asset balances row USDT 24,996.2371. **Mismatch with Portfolio top-cards** ($7,594 / 33.3%). The two tabs use different aggregation rules — operator confusion guaranteed. Transfers · last 30D table empty (no transfers endpoint wired? check `GET /reports/transfers`). |
| C5 | **Audit** sub-tab | `V3.AuditLog` (v3_ext.jsx:855) | `GET /audit?limit=100` | **CONNECTED** ✓ | 42 rows render correctly: pg_backup hourly entries, telegram `/diagnose`, `/restart`, `/menu`, `/details`, `/status`, plus 4 strategy `register` events. Severity filter works. |
| C6 | **Runbooks** sub-tab | `V3.RunbooksPage` (v3_ext.jsx:1199) | static (`NTStore.runbooks` literal) | **STATIC** ✓ | Acceptable per policy — flagged with `// STATIC-DOC:` marker. Not visited in this run. |

### D. Health page · `HealthPage` (v3_app.jsx:1812)

(Sections detected via DOM snapshot — full visual capture in `tmp/screenshots/nui-review/health/013_health_top.png`.)

| # | Element | Endpoints | Status today | Issue |
|---|---|---|---|---|
| D1 | **Live services** card row (NT-core chains / Postgres / CDC translator / SSE feed / uPnL stream / Reconciliation / Manager) | `GET /admin/health`, `GET /admin/upnl_stream_metrics`, `GET /admin/sse_clients`, `GET /admin/pg_subscribers` | **CONNECTED** | Reflects reality: NT-core chains "Degraded NUIBridgeActor · MessageBus", Postgres "Stopped", uPnL "Stopped (disconnected)". CDC translator "Running". Missing detail strings ("not reported") on Binance WS/REST. |
| D2 | **Risk engine · per-strategy limits** table | `GET /risk-status`, `GET /risk/max-notionals` | **PARTIAL** | 4 strategy rows render with `NORMAL` status, but Notional cap / Position cap / Underutilization columns show `no limit set` because `/risk/max-notionals` is 500. |
| D3 | **Recent rejections** table + Refresh button | `GET /risk/rejections?limit=50` | **EMPTY** | 500. Says "No rejections in window 24h" — false-negative because endpoint failed. |
| D4 | **System overview** (host CPU 68.8%, load 2.04/2.18, disk 275/344 GB, uptime 8d15h) | `GET /admin/system-stats` | **CONNECTED** ✓ | Numbers match curl. |
| D5 | **Docker containers · 15** table (name/status/CPU/RAM/uptime/image + Logs/Restart/Stop) | `GET /admin/containers` | **CONNECTED** ✓ | 14 healthy + 1 degraded (postgres-dr). CPU/RAM all show `0% / 0% / 0` — likely the cgroup stats path returns zeros for a few containers (not a UI bug, but worth checking). |
| D6 | **Database · PostgreSQL 16** card row (schema version / connections / disk usage / host uptime) | `GET /admin/db-stats` | **EMPTY** | endpoint returns `_error="connection pool exhausted"`. Cards show blanks. |
| D7 | **Database controls** panel (Run migration / Backup now / Vacuum + Analyze / Reset killswitch flag) | `POST /admin/pg/{migrate,backup,vacuum}`, `POST /admin/heartbeats/clear` | **WIRED** | Buttons mapped but cannot exercise without operator approval. |
| D8 | **Reconciliation · last cycle 0s ago** panel | derived from SSE `reconciliation_status` | **STALE** | shows "0s ago" because never received. |
| D9 | **NT component health** table | `GET /component-health` | **EMPTY** | endpoint 500. Shows "No component rows · PostgreSQL not queryable". Honest fallback ✓. |
| D10 | **Data feeds** table | `GET /admin/datafeeds` | **CONNECTED** ✓ | 5 rows match curl: 4 strategy market-data feeds and `PG candles (OHLCV)` (3,593,931 rows · ageS=5498). All `FRESH`. |
| D11 | **Data pipeline · SSE / uPnL / PG subscribers** cards + tables | `GET /admin/upnl_stream_metrics`, `GET /admin/sse_clients`, `GET /admin/pg_subscribers` | **CONNECTED** | Cards: 0.0/s lag, 0 buffer depth, 0 events. Both tables empty. Reflects reality. |
| D12 | **Reconciliation · Binance as source of truth** card row + per-strategy Action code table (NS4 / V11 / V1 / V1) | `GET /strategies/{sid}/locks`, `GET /admin/orphans`, SSE `reconciliation_*` | **PARTIAL** | Strategy rows render with CLEAN status. Drift cards `not reported`. |
| D13 | **Instrument locks · system-wide** | `GET /strategies/{sid}/locks` | **CONNECTED** ✓ | "0 active across 4 strategies. No active locks · all symbols tradeable." |
| D14 | **Orphan trades scan** (6h/12h/24h/72h filter + Mark closed/Purge) | `GET /admin/orphans?stale_hours=…`, `POST /admin/orphans/{mark-closed,purge}` | **WIRED, EMPTY** | Empty list — could be honest or could be 500 elsewhere. Should be exercised once PG pool is healthy. |

---

## 3. Bug list (ranked by severity)

| # | Severity | Defect | Where | Root cause | Fix sketch |
|---|---|---|---|---|---|
| **1** | **P0** | `PerformanceTab` crashes the whole app when `/execution_quality` returns 500 | `nui/manager/static/v3/components/v3_ext.jsx:165, :192` | `eq = NTStore.execQuality.find(...) || NTStore.execQuality[0]` is `undefined` when array empty; `.slippageBps` throws | (a) Default `eq = … || {slippageBps:0, slippageP95Bps:0, …}`; (b) wrap `StrategyPage` (and ideally App root) in an Error Boundary that shows a per-tab fallback instead of blanking the page |
| **2** | **P0** | Manager PostgreSQL pool **exhausted** | manager runtime (handler holds a conn beyond the request) | seen as `PoolError: connection pool exhausted` in `/admin/health.subsystems.pg.reason`; affected endpoints listed §1 | Hunt the leaking handler (likely the new long-lived listener for `nautilus_events` not releasing back to pool, or `_upnl_pg_subscriber` retry loop). Add a pool-health watchdog that restarts the manager when `pool_in_use > 90%` for >5 min |
| **3** | **P0** | uPnL PG-NOTIFY subscriber dead 11.7 h | `nui/manager/upnl_stream.py` | `last_event_age_s=42128`, threshold 120 s; subscriber connect succeeded but stopped flushing | Restart subscriber when `pg_upnl.connected=true` AND `last_event_age_s>threshold` for ≥2 cycles. Add metric + alert. |
| **4** | **P0** | NUI **reactivity bug** — fetched data lands in `NTStore` but the React tree doesn't re-render | `nui/manager/static/v3/data/nt_data.js::fetchAllData()` and the App root's `useState` hook | A `Promise.all` in `fetchAllData` rejects on the failing endpoints and never updates `NTData.lastFetchTs`. The App-level `useEffect` watching `lastFetchTs` therefore never bumps the render counter | Wrap each REST call in `Promise.allSettled` + per-endpoint try/catch (already partly done for some calls; not consistent). Always set `NTData.lastFetchTs = Date.now()` in the `finally` block. Verify via SSE store mutations that `NTBus.forceUpdate` is called on every store write. |
| **5** | **P0** | 15-min sliding-session breaks on tab change; refresh-token cookie not auto-applied | `nui/manager/static/v3/data/nt_data.js::apiFetch()` (401 handler) | 401 currently shows the relogin overlay instead of trying `POST /api/v1/token/refresh` with the refresh-token cookie | On 401, attempt `POST /token/refresh` once with `credentials:'include'`. If that succeeds, replay the original request; only on its 401 surface the overlay |
| **6** | **P1** | Two strategies share `code="V1"` causing duplicate filter chips and ambiguous per-strategy filtering | `nt_data.js::_transformStrategies` — code derivation collides for `s1_vd_*` siblings | Use `s1_vd_v12_bidir_binance_nt` → `V1B` (or `V12`) and `s1_vd_binance_nt` → `V1`. Make `_transformStrategies` enforce uniqueness with a suffix when needed |
| **7** | **P1** | Portfolio **header chip says "all heart-beats green"** while Strategies table shows `hb 2-3m` rows | `PortfolioPage` (v3_app.jsx:530) vs `Heartbeat` (per-row) | Two thresholds: header uses `staleHeartbeats` (>120 s), per-row uses 30/60 s | Unify thresholds OR change header to "X warnings · Y stale" reflecting the per-row chips |
| **8** | **P1** | "**Recon CLEAN · last 0s ago**" when no recon ever ran | every per-strategy ReconChip + Portfolio header | `lastRunS` defaults to 0 instead of `null` | Initialize `lastRunS = null`; render "—" when null; treat CLEAN only when lastRunS is finite AND recent |
| **9** | **P1** | Equity-curve chart on Strategy Overview shows **inverted date range** "2026-05-10 → 2026-05-09 · 0 daily points" | `StrategyOverview` (v3_app.jsx:947…) | Daily-bucketing of the 5 hourly samples picks `start = ceil(end)+1` when there is <1 day of data | Special-case `len(daily)<2` → render the raw equity series, not the 0-bucket placeholder |
| **10** | **P1** | "Live logs" copy says **tailing five strategies + sys** (only four exist) | `LogsReportsPage` (v3_app.jsx:1700-…) | Hardcoded number | Derive from `NTStore.strategies.length` |
| **11** | **P1** | Account aggregation differs between Portfolio top-cards ($7,594 / 33.3%) and Account tab ($24,996 / 20%) | `AggKpi` vs `AccountReport` | `AggKpi` sums `s.equity` (per-strategy allocated) while `AccountReport` sums `account_state.balance_total` (per venue, deduped) | Either (a) rename Portfolio cards `Allocated equity` / `Allocated free` to disambiguate, or (b) have `AggKpi` use the same `_aggregateAccountState` source. Operator confusion is high — stale-data alarm is conflated with real metric. |
| **12** | **P1** | Filter STRATEGY chips on **Logs & Reports → Orders & fills** lose per-strategy chips on first paint | `LogsReportsPage` Recent reports filter | NTStore.strategies empty at render; chip array `useMemo`'d once and not recomputed | `useMemo` on `[strategies.length]` or recompute every render |
| **13** | **P1** | **Account → Transfers · last 30D** is empty | `AccountReport` (v3_ext.jsx:1033) | Either no transfers exist OR the transfers endpoint is missing/wrong path | Verify `GET /reports/transfers` exists and is wired; otherwise `NO_ENDPOINT`-flag |
| **14** | **P2** | "**Recent history · 12 cycles**" hardcoded (only 2 cycles exist in backend) | `BtcRegimePanel` (v3_app.jsx:347) | Static label | Render `${history.length} cycles` |
| **15** | **P2** | Strategy header zeros: `up 0h · 0% cpu · 0.0G` | StrategyPage:824-… | Container metrics never joined to strategy rows | Pull `admin/containers` row matching the strategy's container name, surface uptime/CPU/RSS |
| **16** | **P2** | Topbar "ALL SYSTEMS 1/2" — only 2 subsystems are checked (sqlite + pg + pg_upnl reported but tally seems to be 1/2) | `admin/health` consumer | The chip text is `${ok}/{total}` from health.subsystems but the tally rule excludes `pg_upnl` | Document or fix: include `pg_upnl` in the tally; today the chip would naturally read 1/3 |
| **17** | **P2** | NUI metadata page renders empty because `nui_metadata` table never written | `MetadataTab` + `GET /admin/nui_metadata` | Manager never persists nui_metadata rows | Either start populating the table on key events, or remove the tab |
| **18** | **P3** | Two competing routing schemes (localStorage `v2.route` + clicking `Logs & Reports` link) | `App` root | localStorage key still uses `v2.` prefix in v3 codebase | Rename to `v3.route` after migration window |
| **19** | **P3** | Some Docker container rows show CPU 0% / RAM 0% / uptime 0 | `D5` Docker table | manager stats path returns zeros for nt-v3-redis, nt-v3-postgres-dr etc. | Check the cgroup-v2 path used by `_get_container_stats`; some socket-proxy paths drop sample |

---

## 4. What was NOT visited (deliberately, for safety / due to crash blockers)

- **Strategy → Detailed view** (Risk & Funding / Plan / Config) — only reachable via the `Detailed` toggle in `StrategyPage`; would also need PG pool healthy for many panels. Recommended: revisit after fix #2 + #5 land.
- **Notification centre popover** (bell-icon "37") — `V3.BellPopover`, fetched from `notifFeed`. Confirmed `notifFeed.length=37` at runtime ✓; visual not captured this run.
- **Mobile bottom nav** `MobileBottomNav` (route Portfolio/Logs/Health, plus notif/kill buttons) — not relevant on a desktop run.
- **Tweaks panel** — per `INTEGRATION_MAP.md` it must be removed (INT-005). Not visible today.
- **Strategy → Performance** (already crashed once; revisit only after fix #1).

---

## 5. Cross-check matrix vs `NUI_INTEGRATION_MAP.md` (Apr 25)

The Apr 25 map asserted **REST 36/36 ✓ · SSE 38/38 ✓ · 100% coverage**. That is the **wiring** picture (request goes to the right URL). What today's run shows is the **runtime** picture — wiring is correct on paper, but:

- 11 of 36 REST endpoints are **broken at runtime** (see §1) — pure backend (PG pool); UI handles them inconsistently (some empty-state OK, one crashes the app).
- 0 SSE clients means **0 of 38 events are reaching the browser** today. The Map's "100% coverage" is a wiring claim; the runtime status is **0% delivered**.
- The Map's "MOCK / MISSING / NOT_PORTED" rows have not regressed — `mock.js`/`mock_ext.js` not loaded, no inline mock fallbacks discovered in this run beyond the static-doc `NTStore.runbooks` which the policy permits.

---

## 6. Suggested order of fixes (smallest blast-radius first)

1. **(fix #1)** Add the `eq` null-default in `PerformanceTab` and an Error Boundary at `StrategyPage` and at `App`. Ship in a single 30-line PR. Restores the strategy detail flow.
2. **(fix #5)** Auto-refresh on 401. Stops the operator being kicked to login every 15 min.
3. **(fix #4)** `Promise.allSettled` + always-update `lastFetchTs`. Fixes first-paint emptiness on every page.
4. **(fix #2)** Diagnose and fix the PG pool leak. Most P0-staleness sources collapse once this is healthy.
5. **(fix #3)** Restart upnl_pg_subscriber + add the watchdog.
6. **(fix #6, #11)** Disambiguate strategy `code`s (V12 vs V1) AND rename Portfolio top KPIs vs Account-tab KPIs to remove the operator-confusing dual aggregation.
7. P1/P2 cosmetic / hardcoded-copy fixes (rows #7, #8, #9, #10, #12, #14, #15, #16, #17).

---

## Artefacts

- Screenshots: `/home/neelesh/tmp/screenshots/nui-review/{portfolio,strategy,logs,health}/*.png` (13 images)
- Network dump (Portfolio, raw): `tmp/screenshots/nui-review/portfolio/network_portfolio.txt`
- Auth cookie used (curl): `/tmp/nui-cookies.txt`
- This doc: `docs/NUI_REVIEW_2026-05-09.md`

> **Status of the four "living docs":** Only `NUI_INTEGRATION_MAP.md` (Apr 25) survives locally. `INTEGRATION_CHECKLIST.md`, `SESSION_STATE.md`, `OPEN_QUESTIONS.md` are absent — they are gitignored and the prior operator session's local copies are gone. They will need to be recreated if the integration audit is to continue from where Apr 25 left off.
