# V2 → V3 Cutover Port Log

> Forensic record of every regression introduced by the NUI V3 cutover and every fix applied to restore parity with the V2 stable state.

---

## 🛡️ Durability layer (Tier A — installed 2026-04-27)

Every new deployment of NT-V3 inherits these by default. Bind paths are RELATIVE to the compose-file directory so the layout works on any host.

| ID | Lever | How it's installed on a fresh deploy |
|---|---|---|
| **A1** | PG data on host bind-mount (`./data/postgres/`) instead of a Docker named volume → survives `docker volume rm`, snapshots are trivial | `bash scripts/setup-host-dirs.sh && docker compose up -d` |
| **A4** | WAL archiving on (`./data/postgres-wal/`) with `archive_timeout=300` → point-in-time recovery to any second since last backup | Already in `docker-compose.yml` postgres service `command:` block — no operator action needed |
| **A3** | Rolling pg_dump backups: hourly (24-keep), daily (7-keep at 00:30 UTC), weekly (4-keep, Sunday 02:00 UTC). WAL pruning runs daily so the archive doesn't grow unbounded | `bash scripts/install-backup-cron.sh` (idempotent) |

Recovery time after a Docker volume wipe or DB corruption:
- **Last hour of state**: < 60 sec — restore newest dump in `./backups/hourly/`
- **Specific point in time**: < 5 min — restore older dump + replay WAL up to target timestamp

Tier B (off-site backup) and Tier C (replica + filesystem snapshots) remain on the to-be-developed list — see operator's separate decisions.

---

## 🔭 Future feature work (not regressions, scoped here for visibility)

These are features the operator wants but were never built (V2 didn't ship them either). Parked at the top so they're not buried in the regression log.

| ID | Title | Why deferred | Estimated effort | Notes |
|---|---|---|---|---|
| **52** | **Modify-stop from UI** — operator-side per-leg stop-loss adjustment via the dashboard. Per-strategy handlers needed in S6 (ATR-trail bookkeeping), S1V12 (Donchian channel rebind). ns4dca excluded — DCA basket has no per-leg stops. | Operator decision (2026-04-26) — not currently a workflow priority; ad-hoc SL changes go through the venue UI for now. UI button + dispatcher removed in commit `[item 52 UI removal]`. The cap_modify_stop capability gate stays in the codebase so re-enabling is a one-line change once handlers ship. | 8-12h: handler code + 90-day backtest replay + ≥95% PnL alignment + verification | NT API: `self.modify_order(order, ..., trigger_price=Price(new_sl, precision))`. V2 cross-check confirmed this was never built — pure new feature work. |

---

**Authoritative dates.** Audit and restoration: 2026-04-25 → 2026-04-26.
**Trigger.** Operator-visible symptoms (KPI tiles stuck at $0, dashboard tables empty, "BTC not present in real account" mismatch) led to a forensic comparison against the last stable V2 codebase at `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/`. The audit revealed that the cutover had stripped roughly 1064 lines from `nui_bridge_actor.py`, dropped 5 shared modules entirely, removed operator force_exit handlers from all production strategies, and replaced honest-failure responses with fake-success ACKs in 8 SDK command paths.

**Reference trees.**
- V2 stable: `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/`
- V3 dev (3603-line bridge): `/home/neelesh/NT-V3/strategy_actor/shared/nui_bridge_actor.py` (was never copied to deployed mount)
- V3 deployed (mounted into runner containers): `/home/neelesh/Nautilus_Strategies/strategies/shared/`
- V3 manager + SDK: `/home/neelesh/NT-V3/nui/`

---

## Index of restorations

| # | Item | Severity | Commit |
|---|---|---|---|
| 1 | SDK `_iso()` UTC marker | P1 | `9d0b244` |
| 2 | NUI useMemo deps for table bodies | P1 | `99ebb90` |
| 3 | StrategyOverview ATR null-guard | P1 | `404b5c7` |
| 4 | Total Equity slice aggregation (not summed wallets) | P0 | `74de6bc` |
| 5 | SDK `_resolve_account_type` auto-probe | P0 | `950b95c` |
| 6 | Bridge writes `config_account` from YAML | P0 | `9459ff3` |
| 7 | Operator `force_exit` handler restored across S6/S11/S1V12 | **P0** | `ffa0759` |
| 8 | SDK `_dispatch_command` returns FAILURE (not fake success) for V3 commands without handler | **P0** | `e8f1526` |
| 9 | 3-way merge: full reconciliation engine + telemetry publishers + shared modules | **P0** | `56b7dde` |
| 10 | NUI Data flow health tile + per-position staleness dot | P2 | `3a98d0a`, `05bef6e` |
| 11 | Bridge `on_trade_tick` symbol-fallback persist (spot strategies) | P1 | `2611e73` |
| 12 | Bridge zombie-mark-price subscription seed | P1 | `5ba2295` |
| 13 | Strategy YAMLs: `reconciliation_lookback_mins=0`, `position_check_lookback_mins=14400` | P1 | `5ba2295` |
| 14 | S6 `_submit_exit(qty_override)` + bool return + PG truth cap + rounding loop | **P0** | `a32b75d` |
| 15 | S11 `_close_position(qty_override, position_id_hint, allow_unmanaged)` + venue spot cap + min-notional gate | **P0** | `a32b75d` |
| 16 | S11 `_compute_effective_sl` (trail1/trail2 active SL) + overlay publisher uses it | **P0** | `a32b75d` |
| 17 | `cap_pause_entries` flag restored on S11 + S1V12 | P1 | `a32b75d` |
| 18 | S1V1C: full force_exit handler + both cap flags + `_resolve_operator_exit_price` | P1 | `a32b75d` |
| 19 | `custom_statistics.py` (FundingAdjustedSharpe + RegimeConditionalSharpe) restored | P1 | `a32b75d` |
| 20 | `order_lifecycle_mixin.py` restored | P1 | `a32b75d` |
| 21 | `catalog_utils.py` restored (10-fn ParquetDataCatalog API) | P1 | `a32b75d` |
| 22 | Bridge actor swallows NT `CalmarRatio.calculate_from_positions` AttributeError (NT version drift) | P2 | `a32b75d` |
| 23 | `notifications._ensure_retry_column` PG live-migration helper restored | P1 | `fe0a741` |
| 24 | OP: PG sequences re-synced (capital_pool_id_seq was at 1 with max id 3; verified all 39 sequences) | OP | (runtime) |
| 25 | SDK `report_equity` PG-incompatible SQL: `MAX(a,b)` → `GREATEST(a,b)` + numeric cast on equity param | **P0** | `35cbc6d` |
| 26 | S6 strategy: thread `initial_equity` from YAML into `NautilusUIClient` (was missing — only S6 was the holdout) | P1 | `905cb2e` |
| 27 | StrategyKpi: removed "init $X" assigned-capital sub-text from Equity tile | P3 | `35cbc6d` |
| 28 | OP: purged `test-s1` test fixture from PG (7 rows across 7 tables: strategies, equity_snapshots, metadata, nui_audit_log, nui_commands, nui_logs, nui_strategy_events) | OP | (runtime) |
| 29 | Failed-entry RETRY/MODIFY uses NT actor name (`Newstrategy4dcaCTL_NTStrategy-000`) as sid → POST `/orders/resubmit` 404 | **P0** | `2533bcf` (manager) + `71d988a` (Nautilus_Strategies bridge) |
| 30 | EXIT ALL sends `trade_id:"all"` to `/forceexit` → 400 (endpoint expects integer trade_id) | **P0** | `91f57dc` |
| 31 | Strategy paused-state never reflected in dashboard (`s.status` stays `"running"` after `pause` cmd processed); operator can't tell if pause took effect, can repeat-pause | **P0** | `2469350` |
| 32 | Qty rounding fix incomplete — 7 raw `.qty`/`.px` cells across 4 tables (Logs/fills + Health unmatched-positions); only dashboard Open Positions got `$fmt.qty()` | P1 | `6a86b74` |
| 33 | `/profit` endpoint omits `profit_today/7d/mtd` fields when `trade_count==0` (early-return at [manager.py:1330](nui/manager/manager.py#L1330)) — frontend coerces to "+$0" but contract is inconsistent | P1 | `8f92092` |
| 34 | ~~401 race on first paint~~ — RECLASSIFIED as expected behavior (item not a bug). `autoLogin` at [nt_data.js:2122-2133](nui/manager/static/v3/data/nt_data.js#L2122) deliberately probes `/api/v1/strategies` to detect auth state; 401 on unauthenticated first-visit is the intended trigger for the login overlay. Verified with `check_401.js`: 0 401s after login + 0 on authenticated refresh | n/a | n/a |
| 35 | `DOWNLOAD LOGS` button silent — no backend call fires; `NTBus.downloadLogArchive(24)` is a no-op | P2 | **not a bug** — Playwright audit filtered non-GET only; the synthesized `<a download>` click is a GET. Verified browser receives 662 KB gzip via `/api/v1/admin/logs/archive`. |
| 36 | `RUN NOW` (cron) button silent — title `"run now"` doesn't match any handler in `_dispatchAction`, falls through to "Not yet wired" toast | P2 | `028bc25` |
| 37 | KPI Total $7,593 ≠ Free $2,942 + In positions $5,248 (Δ=$597); NS4 over-deployed ($5,157 notional vs $4,097 slice), free clamps to 0 leaving visual mismatch | P3 (op-decision) | `45d54be` (Option B per operator: red OVER-LEV chip on In Positions tile when sum(notional) > sum(equity)) |
| 38 | Open Positions table missing per-leg ATR + SL columns (operator can't see risk envelope per row) | P1 | `f6ec71d` |
| 39 | Row-click on position should briefly highlight the matching entry on the strategy page (visual locate) | P2 | `44b8e1f` |
| 40 | Failed Entries actions: audit backend wiring per action + provide a way to clear the queue once handled | **P0** | `1f47b00` |
| 41 | BTC regime panel: "recent cycles" timeline missing + carry multiplier value not displayed | P1 | `ce5e3cd` |
| 42 | Paper white theme: backgrounds incorrect; check theme assets | P2 | `44b8e1f` |
| 43 | Strategy page charts blank (not updating) — equity curve / sparkline / drawdown panels show no data | **P0** | `edf083d` |
| 44 | Strategy descriptions missing logic info (regime model, entry rules, exit rules per strategy) | P2 | `b552f28` |
| 45 | Compounding capital: AUDIO realized PnL ($238) not added to strategy equity / margin / NUI tiles / broker view; capital is dynamic per compounding model, not static initial_equity. SDK now snapshots PG live_trades realized PnL at register() and adds to every report_equity. NS4 equity went from $4,097 → $4,569.38; total dashboard equity $7,591 → $8,064. | **P0** | `4ed370d` |
| 46 | Strategy page logs panel empty / no live logs being populated; cross-check log streaming pipeline | **P0** | `8118426` |
| 47 | Modify-stop: operator did it on 2 strategies — verify backend executed (PG nui_commands + strategy log + actual SL change on venue) + missing telegram notifications for these commands | **P0** | split into 47-A/B/C |
| 47-A | Telegram NOTIFY on every operator command outcome via nui_audit_log trigger + OPERATOR_COMMAND formatter + chat_id bootstrap | **P0** | `b70894c` |
| 47-B | UI gates modify-stop button on cap_modify_stop capability flag (currently false on all strategies — button hidden) | **P0** | `924fff7` |
| 52 | Implement modify_stop strategy handlers in S6/S11/S1V12 (NEW V3 feature — V2 never had it; needs NT modify_order API integration per strategy SL model) | P1 | **deferred — see Future Features section at top of file**. UI button + dispatcher removed 2026-04-26 per operator decision. |
| 53 | Add "capital blocked" column (per-leg notional + cumulative slice utilization) to ALL positions tables: dashboard Open Positions, strategy Overview Positions, Health Orphan candidates. Lets the operator see at a glance how much of each strategy's slice is locked in each open trade. | P1 | `f6ec71d` |
| 48 | Live logs page renders but live-queue JSON table empty; some log rows missing from table; navigating away from page N back to page 1 renders empty (likely state crash); refresh recovers | **P0** | `8118426` |
| 49 | Theme cleanup: retain only sakura-dusk, paper, paper-black; remove all other themes from picker + assets | P2 | `44b8e1f` |
| 50 | Risk engine notifications have many duplicates — apply Failed Entries-style dedup by (component, message) with occurrence counter + last-seen update; add refresh button | P1 | `bad3413` |
| 51 | Health page audit: cross-check every button + function vs backend wiring; verify all tables show real data (no mock / modified); when in doubt refer to NT core engine source AND V2 stable deployment behaviour for pre-existing features | **P0** | split into 51-A/B/C |
| 51-A | Risk envelopes table populates: publish_risk_state SQLite→PG migration + restore V2 runtime binding (bind_risk_engine + bind_nui_metadata + publish_risk_state) lost during V3 cutover | **P0** | `4940518` (Nautilus_Strategies) |
| 51-B | /api/v1/risk/rejections translates NT actor name → manager sid (mirrors item 29 fix on /reports/failed-entries) | **P0** | `0d477b2` |
| 51-C | Remaining environmental Health-page items: KILL SWITCH cap_reset_halt missing, container RESTART/STOP 502 (docker-socket-proxy permission), BACKUP 503 (pg_dump unavailable), DOWNLOAD LOGS / RUN NOW silent. | P1 | resolved |
| 51-C/a | KILL SWITCH `cap_reset_halt` missing on all 4 strategies → `set_metadata("cap_reset_halt","true")` in S6/S11/S1V12 + restart. End-to-end: POST `/risk/set-state {"state":"HALTED"}` queues a command that the bridge actor routes into `circuit_breaker.halt_trading`. | P1 | `e021c3a` (Nautilus_Strategies) |
| 51-C/b | Container RESTART/STOP 502 → docker-socket-proxy `POST + ALLOW_RESTARTS + ALLOW_START + ALLOW_STOP=1` (EXEC stays 0). Manager's self-restart button hidden in UI (would always 502 — restarting the manager from inside itself kills the request mid-flight). | P1 | `45d54be` |
| 51-C/c | BACKUP 503 → install postgresql-client-16 in manager image (PG's apt repo, signed key) + bind-mount `./backups:/backups:rw` so dumps persist + auth-DSN resolved from secret file. Verified: 468 MB `nautilus_pg_*.dump` written. | P1 | `0036b02` |
| 51-C/d | DOWNLOAD LOGS + RUN NOW silent → resolved earlier (`028bc25`, item 36; item 35 reclassified as not-a-bug). | P2 | `028bc25` |

---

## Playwright verification findings (2026-04-26 03:30 UTC)

A full Playwright verification pass was run against the deployed manager at `http://localhost:8096/` after items 1-28 landed. Methodology: scripted browser drove every dashboard surface, every action button (read-only smoke + confirmation modal flow), and validated each fix end-to-end against PG truth (`live_trades`, `equity_snapshots`, `nui_commands`).

### Verified WORKING (matches the fixes in items 1-28)

| Surface | Evidence |
|---|---|
| Failed Entries panel placed below BTC Regime | DOM order: KPIs → BTC Regime → Failed Entries → Strategies → Open Positions |
| Failed Entries deduped by `(strategy, symbol)` with COUNT | 50 raw rows → 4 rendered (`16×`, `11×`, `12×`, `11×`) |
| Strategies-table Positions column shows actual L/S | NS4 `7 · 7L/0S`, V11 `3 · 3L/0S`, both V1 `0 · 0L/0S` — matches PG `live_trades.pos_dir` |
| Open Positions qty rendered via `$fmt.qty()` | AUDIO `78,338.98`; zero raw decimals across all 10 rows |
| 7D PnL column populated for ns4dca | UI shows `+$472`; `/profit` returns `profit_7d=472.3751`, `trade_count=4` |
| AUDIO `+$238.39` closed trade backfilled and surfaces | PG: `pnl_usdt=238.39`, `exit_ts=2026-04-23 12:43`; visible in Logs & Reports → Recent reports |
| KPI tile values internally derived | Total $7,593 = sum(equity), Free $2,942 = sum(max(0, slice−notional)), In positions $5,248 = sum(\|qty×LTP\|) |
| 22 read-only buttons clicked OK across Portfolio/Logs/Health | Tab nav, theme toggle, strategy filters (V1/V11/NS4), log-level filters (info/warn/err/dbg), Logs sub-tabs (Live/Orders/Account/Audit/Runbooks), Health windows (6h/12h/24h/72h), REFRESH, EXPORT CSV, row expand, container LOGS dialog |
| 7 of 18 action buttons fire backend successfully | PAUSE 200 (cmd id=19,28 done), Resume 200 (id=29 done), RECONCILE ALL 200 (×8 ids 20-27 done), CLEAR STALE 200, RESTART MANAGER 202, MIGRATE 200, VACUUM 200 |

### Action button audit (commits #29-#36 above will fix these)

| Action | Endpoint | HTTP | Root cause |
|---|---|---|---|
| RETRY failed entry | `POST /strategies/Newstrategy4dcaCTL_NTStrategy-000/orders/resubmit` | **404** | Frontend sends NT actor name as sid; manager keyed by `ns4dca_ctl_binance_nt`. Source: [v3_app.jsx:565-573](nui/manager/static/v3/components/v3_app.jsx#L565) `_strategy_id` field threaded from failed-entries row |
| MODIFY failed entry | same | **404** | Same actor/sid mapping bug |
| EXIT ALL strategy | `POST /strategies/{sid}/forceexit` body `{"trade_id":"all"}` | **400** | Endpoint expects integer `trade_id`. Frontend at [v3_app.jsx:688](nui/manager/static/v3/components/v3_app.jsx#L688) sends literal `"all"`; backend must iterate per-leg, or frontend must do so |
| Strategy paused-status not reflected | n/a | 200 (cmd succeeds) | After `pause` cmd processed (status=done in nui_commands), dashboard `s.status` stays `"running"`. Operator cannot tell pause took effect; risk of double-pause. Frontend reads stale field; backend may not be publishing `state=paused` event |
| KILL SWITCH | 4× `POST /risk/set-state {"state":"HALTED"}` | **409** | All 4 strategies lack `cap_reset_halt` capability flag in `metadata` (manager.py:1742 hard-rejects) |
| RESET FLAG (cron) | 4× `POST /risk/set-state {"state":"ACTIVE"}` | **409** | Same `cap_reset_halt` capability gap |
| RESTART container | `POST /admin/container/{name}/restart` | **502** | `nt-v3-docker-socket-proxy` cannot restart the manager itself (would suicide); proxy may also lack permission |
| STOP container | `POST /admin/container/{name}/stop` | **502** | Same docker-socket-proxy gap |
| BACKUP pg | `POST /admin/pg/backup` | **503** | Backup service not configured; `pg_dump` unavailable in manager image |
| SKIP failed entry | n/a | by design | Adds to `localStorage["v3.failed.dismissed"]`; no backend call ([v3_app.jsx:2287](nui/manager/static/v3/components/v3_app.jsx#L2287)) |
| DOWNLOAD LOGS | n/a | silent | Modal closes, no fetch fires; `NTBus.downloadLogArchive(24)` is a no-op |
| RUN NOW (cron) | n/a | silent | Title `"run now"` doesn't match any handler in `_dispatchAction`; falls through to "Not yet wired" toast |

### Test side-effects (cleaned up)

- `s1_vd_binance_nt` paused (cmd id=19, 28) and resumed (cmd id=29) — back to running ✅
- Manager container restarted via test (Up 2min at audit close) — recovered cleanly ✅
- 8 reconciliation runs queued + processed against all 4 strategies ✅
- No positions closed (all EXIT ALL clicks 400'd) ✅

### Fix-gap inventory (raw `.qty`/`.px` cells)

| File | Line | Cell | Visible value |
|---|---|---|---|
| [v3_app.jsx](nui/manager/static/v3/components/v3_app.jsx#L560) | 560 | Failed Entries `e.qty` | raw |
| [v3_app.jsx](nui/manager/static/v3/components/v3_app.jsx#L1373) | 1373 | fills `f.px` | raw |
| [v3_app.jsx](nui/manager/static/v3/components/v3_app.jsx#L1374) | 1374 | fills `f.qty` | raw |
| [v3_app.jsx](nui/manager/static/v3/components/v3_app.jsx#L1721) | 1721 | Recent reports `f.px` | `0.0224`, `91.85`, `0.3012` |
| [v3_app.jsx](nui/manager/static/v3/components/v3_app.jsx#L1722) | 1722 | Recent reports `f.qty` | `78417.3974`, `2.95994`, `1166.49234` |
| [v3_ext.jsx](nui/manager/static/v3/components/v3_ext.jsx#L484) | 484 | unmatched positions `f.qty` | raw |
| [v3_ext.jsx](nui/manager/static/v3/components/v3_ext.jsx#L509) | 509 | unmatched positions `e.qty` | raw |
| [v3_ext.jsx](nui/manager/static/v3/components/v3_ext.jsx#L993) | 993 | Health unmatched table `f.qty` | `78338.9801`, `4651.98336`, `5347.07846` |

### Verification artifacts

```
/tmp/pwverify/
  01_login_snapshot.js  02_verify_ui.js  03_kpi_math.js  04_buttons_inventory.js
  05_api_truth.js  06_button_smoke.js  07_other_tabs_qty.js  08_actions_test.js
  09_actions_v2.js  10_debug_modal.js  11_actions_v3.js  resume3.js  util.js
  out/01_state.json … out/11_actions.json
  screenshots/ (10 PNGs across all tabs + modals)
```

---

## How V3 broke each surface

### A. SDK (`nui/sdk/`)

| Loss | V2 location | V3 status before fix | Fix |
|---|---|---|---|
| Account state never published | `_publish_nui_account_state` in S6/S11 (was per-strategy method) | Removed during cutover; SDK `_maybe_report_account_state` silently early-exited because `account_type` was unresolved | (5) SDK auto-probes Binance futures then spot when `account_type` is empty; (6) bridge actor writes `config_account` from YAML's top-level `account` field at on_start so the SDK metadata lookup wins authoritatively |
| `_iso()` stripped UTC marker | `nautilus_ui/manager/pg_trades.py` returned `strftime("%Y-%m-%dT%H:%M:%S")` (no tz) | JS `Date.parse` interpreted as browser local time → every staleness reading off by operator UTC offset (4h for Dubai). Made the new staleness dot read STALE on rows that were actually fresh | (1) `_iso()` now emits `…Z` suffix |
| 8 commands silently ack as success when no callback | `_dispatch_command` lines 1357-1369 | Returned `(True, "<cmd> acknowledged (no handler)")` for force_exit, modify_stop, reduce_position, resubmit_order, reload_config, recon_adopt, cancel_order, reload_trade. Audit log showed ✅ EXECUTED while the strategy did nothing — silent execution failure masquerading as success | (8) Returns `(False, "<cmd> rejected — no handler registered")` for all 8 (recon_adopt remains success at SDK level since bridge actor handles it) |

### B. Strategy code (S6 AdaptiveTrendV11, S11 ns4dca, S1V12 VisionDonchian)

V3 strategy files were 344 lines shorter than V2 equivalents. Methods removed from each:

| Method | Strategies | V3 status before fix | Fix |
|---|---|---|---|
| `_handle_force_exit_command` | all 3 | Removed entirely | (7) Restored from V2; payload-compatible with V3 `_submit_exit` / `_close_position` / `_exit_position` signatures |
| `_resolve_operator_exit_price` | all 3 | Removed entirely | (7) Restored from V2 |
| `set_command_callback("force_exit", ...)` registration | all 3 | Removed | (7) Restored after `register()` call |
| `cap_force_exit_all` capability metadata | all 3 | S6 still set, S11+S1V12 dropped | (7) Restored across S11+S1V12 |
| `_publish_nui_account_state` | S6+S11 | Removed entirely | Replaced by SDK auto-probe (5) instead of restoring per-strategy method |

**P0 lossy replacements (NOT yet restored):**

| Replacement | Lossy in | Impact |
|---|---|---|
| `_submit_exit(qty_override=…)` → `_submit_exit(sym, exit_price, bar_ts, reason)` | S6 | Operator partial-close button silently full-closes |
| `_close_position(qty, reduce_only, tag, ...)` → `_close_position(sym, price, reason)` | S11 | Same partial-close silent failure on spot |
| `_compute_effective_sl(...)` removed | S11 | SL re-arming on DCA legs uses different (entry-merged) formula — silent behaviour change between backtest and live |

These three remain on the P0 follow-up list — they require widening the V3 signatures and re-validating against backtests.

### C. Shared modules (`strategies/shared/`)

V2 had 5 modules absent from the deployed V3 mount:

| Module | V2 lines | V3 deployed | Fix |
|---|---|---|---|
| `position_reconciler.py` | 359 | Missing | (9) Copied verbatim from V2 — pure-Python module, no NT deps, drop-in safe |
| `symbol_normalization.py` | 42 | Missing — but `nui/sdk/venue_binance.py:31` and `ops/binance-data-updater/scripts/binance_fetcher.py:42` import from it — **latent ImportError** | (9) Copied verbatim from V2 |
| `order_lifecycle_mixin.py` | 160 | Missing | Not yet restored — strategies subclass NT `Strategy` directly. Defer until a strategy reaches for it. |
| `catalog_utils.py` | 311 | Missing | Not yet restored — Parquet catalog persistence offline. Defer until backtest replay path is exercised. |
| `custom_statistics.py` | 114 | Missing | Not yet restored — `FundingAdjustedSharpe` / `RegimeConditionalSharpe` PortfolioStatistic classes will require restoration before regime-conditional Sharpe panels populate again. |

### D. `circuit_breaker.py`

| Function | V2 | V3 before fix | Fix |
|---|---|---|---|
| `reduce_trading(reason)` | line 135 | Removed → two-stage breaker (halted → reducing → resumed) collapsed to halted/resumed only | (9) Restored from V2 |
| `get_max_notionals()` | line 263 | Removed → fed `_publish_max_notionals` (also removed) | (9) Restored from V2 |
| `get_rate_stats()` | line 280 | Removed → fed `_publish_rate_stats` (also removed) | (9) Restored from V2 |

### E. `nui_bridge_actor.py` (the big one)

V3 deployed copy was 2539 lines vs. dev tree's 3603 lines vs. final post-merge 3970 lines. 28 methods were missing from deployed. Three-way merge approach: dev tree → deployed (gives full V2 functionality), then re-apply today's V3-only deltas.

**Reconciliation engine** (P0):
- `_run_reconciliation_cycle` — periodic 60s timer
- `_run_reconciliation_history_replay` — startup replay
- `_trigger_reconciliation` — manual trigger
- `_apply_reconciliation_actions` — effect applier
- `_prepare_reconciliation_open_rows` — pre-cycle snapshot
- `_replay_recent_fills` — fill replay after restart (prevents missed/double-counted fills)
- `_fetch_pg_open_trades` — PG truth side
- `_snapshot_nt_positions` — NT cache snapshot
- `_should_suppress_reconciliation_log` — log de-dup
- `_insert_reconciliation_log` — PG audit trail

**Telemetry publishers** (P1):
- `_publish_rate_stats` — Binance rate-limit usage
- `_publish_max_notionals` — margin headroom
- `_publish_emulator_stats` — emulator stats
- `_publish_adapter_config` — adapter config snapshot

**Stats / regime** (P1):
- `_persist_stat_rows`, `_insert_portfolio_stats_batch`
- `_normalize_regime_bucket`, `_load_regime_pnl_buckets`, `_load_total_funding_pnl`

**Safety** (P1):
- `_detect_duplicate_order_ids` — duplicate order-id detection across strategies
- `_fetch_other_strategy_symbols` — symbol-collision detection
- `_handle_ws_component_health` — WS component health alerts

**Replaced lossy** (P2):
- `_persist_mark_price_to_pg` (instrument_id-keyed) replaced today's symbol-keyed reimplementation. Dev tree's version is more complete (3-way symbol match, normalize_symbol import, NOTIFY emission for SSE) — kept dev's, dropped today's `_persist_mark_price_to_pg_by_symbol`.

**V3 deltas re-applied on top of dev tree base:**
- RECON-ADOPT block (5 methods + timer + identifier imports)
- `_capture_nt_strategy_id` wired into `_on_order_event` and `_on_position_event`
- `_last_seen_nt_strategy_id` field
- on_mark_price cache-hit symbol-fallback (when per-position UPDATE matches 0 rows due to legacy `nt_position_id` placeholders)
- on_start `config_account` write
- force_exit response.status `EXECUTED` → `FORWARDED` (honest)

---

## Verification

After restoration:
- Bridge actor running on all 4 strategies (`nt-v3-at-v11-ho`, `nt-v3-ns4dca-ctl`, `nt-v3-s1-vd`, `nt-v3-s1-vd-v12-bidir`)
- All containers `healthy`
- `metadata.config_account`: `at_v11_ho_binance_nt=futures`, `ns4dca_ctl_binance_nt=spot`, `s1_vd*=futures`
- Account state telemetry publishing every 3 min for 3 futures strategies (~$5,011 wallet balance, ~$184 used, ~+$1.5 uPnL)
- Reconciliation log writing rows: `s1_vd` correctly tags BNB/APT/PEPE as `OTHER_STRATEGY_OWNED INFO`; `ns4dca` correctly issues `QTY_CORRECTED WARN` for API3 and `EXTERNAL_FLAGGED WARN` for FIL — exactly the V2 behaviour
- Force_exit pipeline: `[SDK] Command callback registered: force_exit` logged in all 3 production strategies
- NUI Total Equity tile sums per-strategy slices (matches operator's mental model of YAML-allocated capital), Free/Used/Margin Ratio show wallet truth deduplicated by `(account_type, account_source)`

---

## Operational follow-ups required after restoration

1. **PG sequence reset** — Restored telemetry publishers hit `UniqueViolation` on `reconciliation_log` and `portfolio_stats` because the SERIAL sequences were left behind during V3 cutover (max id ~17,155 / ~803,024 vs sequence at ~5). Reset:
   ```
   SELECT setval('reconciliation_log_id_seq', (SELECT MAX(id) FROM reconciliation_log));
   SELECT setval('portfolio_stats_id_seq',     (SELECT MAX(id) FROM portfolio_stats));
   ```
2. **NT API mismatch** — `CalmarRatio.calculate_from_positions` AttributeError fires every 15 min in `_calc_portfolio_stats`. Pre-existing bug from NT version upgrade; not introduced by merge. Skip the failing stat or update the NT API call.

---

## P0 items still pending

| # | Item | Why deferred |
|---|---|---|
| P0-A | Investigate Binance demo spot data feed silence (ns4dca position freshness blocked upstream) | External — Binance demo limitation, not our bug |
| P0-B | Decide live vs demo for production strategies | Operator decision — affects whether reconciliation surfaces real account state |

---

## P1 items still pending

| # | Item | Why deferred |
|---|---|---|
| P1-A | Move `nt-v3-at-v11-ho` and others to live trading, or seed demo account with current real-account positions for parity | Operator decision |
| P1-B | Backtest validation that S11 `_compute_effective_sl` overlay matches live `should_exit` SL for trail1/trail2 cases | Verification only — formula was restored verbatim from V2; no behaviour change vs V2-stable expected |

---

## Files touched during restoration

```
Nautilus_Strategies (deployed strategies repo, bind-mounted into runners):
  strategies/shared/nui_bridge_actor.py             [merged: 2539 → 3970 lines]
  strategies/shared/position_reconciler.py          [restored from V2]
  strategies/shared/symbol_normalization.py         [restored from V2]
  strategies/shared/circuit_breaker.py              [+3 functions from V2]
  strategies/S6/.../AdaptiveTrendV11_NT.py          [+force_exit handler + cap flag]
  strategies/S11/.../Newstrategy4dcaCTL_NT.py       [+force_exit handler + cap flag]
  strategies/S1/.../VisionDonchianV1_2_NT.py        [+force_exit handler + cap flag]
  strategies/S6/.../at_v11_ho_nt_config.yaml        [+lookback config]
  strategies/S11/.../ns4dca_ctl_nt_config.yaml      [+lookback config]
  strategies/S1/.../s1_vd_nt_config.yaml            [+lookback config]
  strategies/S1/.../s1_vd_v12_config.yaml           [+lookback config]
  strategies/run.py                                 [+account_type wiring to bridge]

NT-V3 (manager + SDK + frontend):
  nui/sdk/client.py                                 [_resolve_account_type auto-probe + _dispatch_command honest failure]
  nui/sdk/db.py                                     [created today — strategy-side PG shim]
  nui/manager/manager.py                            [+data_flow_health endpoint]
  nui/manager/pg_trades.py                          [_iso UTC marker + data_flow_health fn]
  nui/manager/static/v3/components/v3_app.jsx       [Data flow health tile + ATR null-guard + AggKpi slice math + useMemo deps]
  nui/manager/static/v3/components/v3_ext.jsx       [PositionsReport staleness dot + useMemo deps]
  nui/manager/static/v3/data/nt_data.js             [staleSecs/lastPriceMs in position transform]
  nui/manager/static/v3/dist/v3_app.js              [babel build]
  nui/manager/static/v3/dist/v3_ext.js              [babel build]
```

---

## Audit methodology (for future cutovers)

Lessons from the post-cutover gap, captured so this doesn't recur:

1. **Diff method counts before any cutover declares victory.** A simple `comm -23 <(grep def v2) <(grep def v3)` would have surfaced every missing public/private method in seconds.
2. **Treat "ack acknowledged (no handler)" as a failure mode.** A successful audit log row for a command that did nothing is more dangerous than an honest failure row. Default SDK behaviour for unhandled commands must be `(False, …)`.
3. **PG sequences are state too.** When migrating tables across instances, the SERIAL sequences must be reset to `MAX(id) + 1` or every restored writer hits `UniqueViolation`.
4. **Maintain one source of truth per file.** Having both `NT-V3/strategy_actor/shared/nui_bridge_actor.py` AND `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` allowed silent divergence. Pick one canonical location and have the other be an explicit symlink or build-time copy.
5. **Capability flags must be co-changed with handlers.** Removing `cap_force_exit_all` is OK if the handler is also removed; removing the handler without dropping the flag (or vice versa) creates a UI lie.
