# NUI + NT-V3 Adversarial Audit — Aggregated Report
**Date:** 2026-05-09
**Operator-approved scope:** all 8 lenses + Playwright deep-dive (L-6 Deep) = 9 reports
**Method:** parallel adversarial-mindset reviewers, each focused on one lens, file:line citations, no shared bias. This document aggregates the findings, surfaces cross-lens themes, builds a unified risk register, and proposes INT-NNN follow-ups.
**Per-lens raw reports:** `docs/sys_docs/_audit/L-{1..8}-*.md`

---

## 0 · Executive summary — go/no-go for live trading

| Decision | Verdict | Limit |
|---|---|---|
| **Continue current 4-strategy live trading (attended)** | **GO** with caveats | Operator must keep one tab open, reload hourly, and treat the dashboard as advisory rather than authoritative for PnL/risk numbers. |
| **Unattended overnight live trading** | **NO-GO** | L-5 trading lens explicitly: kill-switch is a client-side fan-out with silent per-strategy failure (C1) and refuses HALT for capability-missing strategies (C2). Force-exit limit→market 30 s escalation is a UI-only label (L-5 C3). The SPA's Logs panel freezes on first SSE log (L-6 Deep I-3, confirmed). |
| **Multi-operator deployment** | **NO-GO** | L-1 C-1 + L-5 C4: `nui_audit_log` is mutable by the manager DB role (REVOKE only binds `strategy_user`). Audit-trail tamper-resistance is application-layer-only — regulatory blocker. L-5 H2: every action is recorded as `actor='web_ui'` regardless of which operator authenticated. |
| **Trade-sizing decisions off the dashboard** | **NO** without venue cross-check | L-3 lens: headline `aggPnlToday`/`aggPnl7d` are hardcoded `0`; Sharpe/Calmar fetched from wrong endpoint (always 0); equity-curve x-axis labelled wrong by ~30×; V1 vs V1.2 fills mis-attributed. |

**Top 5 risks (cross-lens, ranked by operational impact):**

1. **Kill-switch is unreliable end-to-end** (L-2 C4 + L-5 C1+C2 + L-2 C2): client-side fan-out, silent partial failures, SSE queue drops the kill-switch ack on first QueueFull, UI's `killArmed` never resets to false. After clicking "Kill switch", the operator may have ≥1 strategy still trading with no error signal.
2. **Audit log is mutable by the manager DB role** (L-1 C-1 + L-5 C4): `REVOKE UPDATE/DELETE` only binds `strategy_user`; the manager role still has full mutation rights, and the reaper actively `UPDATE`s audit rows. Regulatory-grade tamper-resistance is not enforced at schema level.
3. **Headline financial numbers cannot be trusted** (L-3 CF-1/2/3/4/10): `aggPnlToday=0` hardcoded; FIFO realized PnL ignores fees; equity curve x-axis off by 30×; Sharpe/Calmar endpoints mis-wired (always 0); V1 vs V1.2 fills cross-attributed.
4. **fetchAllData firehose under-architected** (L-6 Deep NEW-1 + C-3): SPA fires 45-endpoint refresh on ~10 SSE event types, sustaining 20+ req/s baseline, 50+ during reconciliation. Each accidental re-login adds another parallel 30 s interval (no `clearInterval`). Manager-side PG pool is exposed to this load.
5. **Operator visibility lies in three places** (L-4 C2 + L-7 I-13 + L-7 I-7 + L-8 C-7): Docker `HEALTHCHECK` returns "ok" regardless of PG state (manager flapping looks healthy); `/admin/sse_clients` returns `{clients: [], topics: []}` always (registry never populated); `/admin/session.csrf_ok` is hardcoded `True`; backup-freshness Telegram alert is a stub (silent backup outage paged to nobody).

**Audit volume:** 35 unique Critical findings, 78 Important, 45 Minor, 56 Cleared concerns across 9 lenses. After cross-lens deduplication: **30 distinct Critical risks**.

---

## 1 · Cross-lens themes — where ≥2 lenses independently flagged the same root cause

### Theme A · Audit-log mutability is application-layer-only
**Lenses:** L-1 (C-1) + L-5 (C4)
**Evidence:**
- `postgres/init/27_manager_tables.sql:148` — `REVOKE UPDATE, DELETE ON nui_audit_log FROM strategy_user`. The manager's role retains UPDATE.
- `commands.py:160,178` — reaper actively `UPDATE`s `nui_audit_log` rows during stale-command recovery.
- L-5 quote: *"audit immutability is enforced **only by application code discipline**, not by the schema."*
**Risk:** any future bug, any compromise of the manager DB password, any operator with PG shell access can rewrite history. MiFID II / equivalent requires storage-layer immutability.
**Aggregated severity: Critical (regulatory blocker).**

### Theme B · Kill-switch is structurally unsafe
**Lenses:** L-2 (C2 + C4) + L-5 (C1 + C2 + H1)
**Evidence:**
- `nt_data.js:1105-1116` — `NTBus.killSwitch` is a client-side `Promise.all(sids.map(...))` fan-out with `.catch` swallowing per-strategy failures.
- `manager.py:1957-1962` — `set_risk_state` checks `cap_reset_halt` BEFORE direction; missing-capability strategies cannot be halted.
- `manager.py:235-288` — SSE queue silently drops a slow subscriber on first QueueFull; `kill_switch_ack` / `force_exit_ack` lost.
- `v3_app.jsx:2672-2674` — `killArmed` `useEffect` only sets `true`; never resets to `false`.
**Operational impact:** operator clicks "Kill switch", sees green toast, ≥1 strategy may still be trading. UI's red "ARMED" badge persists forever after one trigger.
**Aggregated severity: Critical (P0).**

### Theme C · Silent shape mismatches between manager and SPA
**Lenses:** L-7 (C-2a, C-2b) + L-3 (CF-4) + L-6 Deep (NEW-3) + L-7 (I-13)
**Evidence:**
- `manager.py:2851` returns `{strategies, count}`; `nt_data.js:1573` reads `d.limits` → `_riskLimits` always empty → maxNotional column always `$0`.
- `manager.py:2795` returns `{strategies, count}`; `nt_data.js:1586` reads `d.utilization` → `_riskRateUtil` always empty → curOrdersMin always `0`.
- `nt_data.js:1939-1949` reads `p.sharpe`/`p.max_drawdown`/`p.calmar` from `/stats`, but `/stats` returns only `{exit_reasons}` (sharpe lives in `/profit`).
- `app.state._sse_registry` is never populated; `/admin/sse_clients` always returns empty.
- `NTStore.alerts` race: SSE-pushed pool/subscriber alerts are overwritten by the next `fetchAllData` `notifFeed.slice(0,4)` replacement within 6 s.
**Operational impact:** four risk-relevant panels render with hardcoded zeros; operator has no signal that the data is missing.
**Aggregated severity: Critical (silent data corruption).**

### Theme D · Future-dated timestamps clamp to "fresh"
**Lenses:** L-4 (C1, CC-2)
**Evidence:**
- `nt_data.js:702` — `staleSecs = Math.max(0, (Date.now() - lastPriceMs)/1000)`. Future ts → negative age → clamped to 0 → "fresh" green dot.
- Vector: NTP misconfig on a strategy host, or any code path that writes `live_trades.last_price_ts`.
**Operational impact:** operator's trade decisions anchored on stale prices that look fresh. Force-exit decision is poisoned even though execution itself uses venue-current price.
**Aggregated severity: Critical (operator decision integrity).**

### Theme E · Healthcheck dishonesty — ops blind spot
**Lenses:** L-4 (C2) + L-7 (I-13) + L-8 (C-7)
**Evidence:**
- `Dockerfile:73` curls `/api/v1/health`, which returns `{status:"ok"}` unconditionally (`manager.py:737-741`). PG can be down, manager flapping, SSE silent — Docker reports healthy.
- `/admin/sse_clients` (L-7 I-13): registry never populated; returns `{clients:[],topics:[]}`. Health page always shows "0 SSE clients".
- `backup-freshness-check.sh:90-94` (L-8 C-7): Telegram alert is a stub. Silent backup outage paged to no one.
**Operational impact:** the three signals an operator most relies on for system health are all misleading.
**Aggregated severity: Critical (ops visibility).**

### Theme F · fetchAllData firehose + interval multiplication
**Lenses:** L-6 (C-3) + L-6 Deep (NEW-1, NEW-8) + L-2 (C1 - cross-link to pool)
**Evidence:**
- `nt_data.js:2596` — `setInterval(fetchAllData, 30000)` discards the return value; no `clearInterval` exists.
- ~10 SSE event types (`order_event`, `position_changed`, `trade_update`, etc.) directly call `fetchAllData()`. Live measurement: 20 req/s baseline, 50+ during recon.
- Each `fetchAllData` issues 45+ HTTP requests (44 per-strategy endpoints alone for the 4-strategy fleet).
- Each accidental re-login adds another 30 s interval (no clear). After 3 re-logins: 4 parallel firehoses.
**Operational impact:** PG pool stress; manager FastAPI worker exhaustion under multi-tab; per-event refresh of 45 endpoints regardless of which slice changed.
**Aggregated severity: Critical (architectural).**

### Theme G · Unbounded UI buffers + dead-code DOM map
**Lenses:** L-6 (C-1, C-2) + L-4 (CC-3) + L-6 Deep (NEW-2)
**Evidence:**
- 10 `NTData._*` arrays `unshift`-fed by SSE, no length cap (8 in static catalogue + `_queueAlerts`, `_posCheckDisc` discovered live).
- `NTStore.alerts` uncapped between `fetchAllData` polls (transient burst risk).
- `<NotifDrawer>` is dead code (75 lines of unreachable component) — the "14 400 DOM nodes" claim is **REFUTED**, but the per-render `O(n) .filter(a=>a.strat===s.code)` on PortfolioPage and StrategyPage is the real cost.
**Operational impact:** transient burst risk during incidents (5000+ alerts in <50 ms is achievable), but steady-state heap is flat. Logs panel I-3 is the user-visible bug.
**Aggregated severity: Important (downgrade from static-pass Critical).**

### Theme H · Financial-correctness disagreements
**Lenses:** L-3 (CF-1 thru CF-10) + L-5 (H4 reduce_qty no clamp)
**Evidence:**
- `db.py:399-441` — FIFO PnL ignores fees; SQL fallback subtracts fees → two endpoints disagree.
- `nt_data.js:1521-1526` — `aggPnlToday`/`aggPnl7d` hardcoded 0, never updated.
- `v3_app.jsx:1029-1034` — equity-curve cadence label is hardcoded daily; data is 3-min-snapshot → x-axis off by ~30×.
- `nt_data.js:1939-1949` — Sharpe/Calmar/MDD wired to `/stats` (returns only exit_reasons) → always 0.
- `manager.py:3108-3117` — `sma200 = sum(closes[:200]) / min(len, 200)` — silently SMA-N for any N ≥ 50.
- `manager.py:3214-3215` — ATR rank `<=` includes itself → biased high.
- `pnl_decomposition.py:99-122` — slippage sign violates docstring; SHORTS missed entirely.
- `nt_data.js:1720-1741` — V1.2 fills mis-attributed to V1 via lossy `visiondonchianv1` fragment match.
**Operational impact:** PnL attribution by strategy is wrong; risk-adjusted ranking is impossible (all sharpe=0); equity curve overlays drawdown on a 30× wrong x-axis.
**Aggregated severity: Critical (sizing-decision integrity).**

### Theme I · Documentation drift breaks recovery paths
**Lenses:** L-8 (C-1 thru C-9) + L-7 (C-1) + L-5 (H5)
**Evidence:**
- L-8 C-1: `pg-backup.sh` and `rotate_nui_password.sh` default to port 8096 (manager listens on 8095).
- L-8 C-2: docs claim 24-hour hourly backup retention; code keeps 6.
- L-8 C-3: `OPERATIONS.md §4 Path B/C` references retired `data/postgres-wal/`.
- L-8 C-4: `MIGRATING_FROM_V2.md` does not exist.
- L-8 C-9: `OPERATIONS.md §7` JWT rotation writes to `secrets/jwt_secret.secret`; the actual file is `secrets/nautilus_ui_secret.secret` — rotation silently no-ops.
- L-7 C-1: `/admin/pg/migrate` runs PG SQL through SQLite `executescript` — every migration silently fails (or worse, mutates the wrong DB).
- L-5 H5: halt-on-drawdown semantics (inception-to-now drawdown, persists across restart) not documented operator-facing.
**Operational impact:** 30-min recovery SLA achievable only for Path A. Path C (PITR) is broken. JWT rotation false-succeeds.
**Aggregated severity: Critical (operational safety).**

### Theme J · LogsTable freeze + no Page Visibility integration
**Lenses:** L-6 (I-3, I-6) + L-6 Deep (CONFIRMED both)
**Evidence:**
- `v3_app.jsx:1830` — `useMemo([lv,strat,q,liveRows])` — `liveRows` reference is stable (array mutated in-place by `unshift`); memo never re-runs on new log push. **CONFIRMED in live Playwright run**: synthetic marker absent from DOM until filter chip clicked.
- `grep visibilitychange|pageshow|pagehide` returns 0 hits across all JS files. Tab backgrounded 30+ min → SSE drops + setInterval throttled → operator returns to hours-stale data with no warning.
**Operational impact:** Logs panel appears frozen; operator backgrounded for >30 min has no signal of staleness.
**Aggregated severity: Important (operational visibility).**

### Theme K · Silent retry without alert (broadcaster, watchdogs, reapers)
**Lenses:** L-4 (CC-4) + L-2 (C5) + L-7 (C-1)
**Evidence:**
- `manager.py:339-389` — `_db_change_broadcaster` resets `_initialized=False` on ANY exception; transient PG hiccup loses trades from the live feed.
- `manager.py:392-424` — `_reap_stale_pg_commands` 24h threshold; force-exit-stuck-pending invisible for 24h.
- `manager.py:4308-4322` — `pg_migrate` silently catches all errors into `errors[]`; SPA renders "already current".
- All these handlers `log.warning` and continue. None emit SSE alerts.
**Operational impact:** subsystems can be silently broken for hours.
**Aggregated severity: Important.**

---

## 2 · Risk register (unified)

Format: `id | lens | what could break | likelihood | impact | mitigation | status`

| ID | Lens | What could break | Likelihood | Impact | Status |
|---|---|---|---|---|---|
| **R-01** | L-1+L-5 | Audit log mutated by manager role / reaper UPDATEs | Low (today) | Critical (regulatory) | OPEN — needs role split |
| **R-02** | L-1 | No JWT revocation list; logout doesn't invalidate token | Low | Important | OPEN |
| **R-03** | L-2 | `_PGConnManager.connection()` reads `self._pool` twice → in-flight handler corruption during `recreate()` | Medium | Critical | OPEN — capture-once fix |
| **R-04** | L-2 | SSE QueueFull silently drops subscriber; ack events lost | Medium | Critical | OPEN — surface drop to client |
| **R-05** | L-2 | Command reaper TOCTOU UPDATE without `result!='done'` guard → overwrites done rows | Low | High | OPEN |
| **R-06** | L-2+L-5 | `killArmed` UI never resets to `false` | High | Critical | OPEN |
| **R-07** | L-2 | `_db_change_broadcaster` resets `_initialized` on any exception → trade event loss | Low (per cycle) | High | OPEN |
| **R-08** | L-3 | FIFO realized PnL ignores fees; SQL fallback subtracts → two-path disagreement | High | Critical | OPEN |
| **R-09** | L-3 | `aggPnlToday`/`aggPnl7d` hardcoded 0 | High | Critical | OPEN — 1-line |
| **R-10** | L-3 | Equity curve x-axis cadence off by ~30× | High | Critical | OPEN |
| **R-11** | L-3 | Sharpe/Calmar wired to `/stats` (returns exit_reasons only) → always 0 | High | Critical | OPEN |
| **R-12** | L-3 | SMA200 silently SMA-N for N<200 → state classifier flips | Medium | High | OPEN |
| **R-13** | L-3 | ATR rank `<=` includes itself → biased high | Medium | Medium | OPEN |
| **R-14** | L-3 | pnl_decomposition slippage sign violates contract; SHORTS missed | Medium | High | OPEN |
| **R-15** | L-3 | V1.2 fills mis-attributed to V1 via fragment match | High | High | OPEN — partial fix landed |
| **R-16** | L-4 | `Math.max(0, ts)` clamps future timestamp to "fresh" | Medium | Critical | OPEN |
| **R-17** | L-4 | Docker HEALTHCHECK doesn't probe PG → flapping looks healthy | High (during outage) | Critical | OPEN |
| **R-18** | L-4 | Account-state freshness invisible when bridge silent | Medium | Important | OPEN |
| **R-19** | L-4 | Force Exit double-click queues two commands; no idempotency | Medium | Important | OPEN |
| **R-20** | L-5 | Kill-switch client-fan-out silent partial failure | High | Critical | OPEN |
| **R-21** | L-5 | `cap_reset_halt` blocks HALTING (not just un-halting) | High | Critical | OPEN |
| **R-22** | L-5 | Force-exit "30 s timeout escalates to market" is UI label only | Medium | Critical | OPEN |
| **R-23** | L-5 | `actor='web_ui'` hardcoded; no operator id in audit | Low today, High future | Medium | OPEN |
| **R-24** | L-5 | `modify_stop` no LTP-sanity, accepts unmanaged rows | Low (UI removed) | High | OPEN |
| **R-25** | L-5 | `reduce_qty` no upper-bound check (UI sends pct only) | Low | Medium | OPEN |
| **R-26** | L-5 | `recon_adopt`/`recon_accept` not typed-confirm; no before-state | Medium | High | OPEN |
| **R-27** | L-5 | Orphan purge no typed-confirm; row contents lost on DELETE | Low | Medium | OPEN |
| **R-28** | L-5 | Stale force-exit pending-command reaper 24h; no UI alert | Medium | High | OPEN |
| **R-29** | L-5 | `clear_stale_heartbeats` race nullifies just-resumed heartbeat | Low | Medium | OPEN |
| **R-30** | L-6 + Deep | `LogsTable` `useMemo` does not invalidate on `_logBuffer` mutation | High | Important | OPEN — 1-line |
| **R-31** | L-6 + Deep | `setInterval(fetchAllData)` not cleared; double on re-login | High | Critical | OPEN |
| **R-32** | L-6 Deep | fetchAllData firehose 20+ req/s baseline (45 endpoints × 10 SSE event triggers) | High | Critical | OPEN — refactor |
| **R-33** | L-6 + Deep | Page Visibility API not integrated → silent stale on resume | High | Important | OPEN |
| **R-34** | L-6 + Deep | 10 `NTData._*` arrays uncapped + alerts replace-vs-unshift race | Medium | Important | OPEN |
| **R-35** | L-6 Deep | `NTBus`/`NTStore`/`NTData`/`_ntForceUpdate` writable on `window` | Low | Important (XSS amp) | OPEN |
| **R-36** | L-7 | `/admin/pg/migrate` runs PG SQL through SQLite `executescript()` | Low (operator-triggered) | Critical | OPEN |
| **R-37** | L-7 | `/risk/max-notionals` and `/rate-utilization` shape mismatches | High | Important | OPEN — 2-key fix |
| **R-38** | L-7 | 500-leak handlers expose Python exception text | Low | Minor | OPEN |
| **R-39** | L-7 | No `offset` on paginated GET endpoints (audit, fills, orders, etc.) | Medium | Important | OPEN |
| **R-40** | L-7 | `/strategies/{sid}/locks` POST not idempotent → duplicate rows | Medium | Important | OPEN |
| **R-41** | L-7 | `/admin/sse_clients` registry never populated; returns empty always | High | Important | OPEN |
| **R-42** | L-7 | `/admin/session.csrf_ok` hardcoded `True` | Low | Minor | OPEN |
| **R-43** | L-7 | SSE has no `retry:`/`id:` directives; events during reconnect gap lost | Medium | Important | OPEN |
| **R-44** | L-8 | `pg-backup.sh` + `rotate_nui_password.sh` default port 8096 vs 8095 | High | Critical | OPEN — 2-line fix |
| **R-45** | L-8 | Hourly backup retention: docs say 24, code keeps 6 | High | Critical (RPO claim) | OPEN |
| **R-46** | L-8 | OPERATIONS.md §4 Path C references retired `data/postgres-wal/` | High (during incident) | Critical | OPEN |
| **R-47** | L-8 | `MIGRATING_FROM_V2.md` does not exist | Low (single migration) | Critical (when needed) | OPEN |
| **R-48** | L-8 | `00_cluster_config.sql` has no rollback | Low | Important | OPEN |
| **R-49** | L-8 | pg_dump truncated dump on wall-clock kill not SHA-verified | Medium | Critical | OPEN |
| **R-50** | L-8 | `backup-freshness-check.sh` Telegram alert is stub | High (over time) | Critical | OPEN |
| **R-51** | L-8 | OPERATIONS.md §7 JWT rotation writes wrong file → silent no-op | High (during rotation) | Critical | OPEN |

---

## 3 · Critical findings auto-converted to INT-NNN follow-ups

Per operator approval: surface every Critical finding as an INT item immediately. Suggested titles, file:line, and priority:

### Wave 5 (P0 — before next 8-hour live session)

| INT id (suggested) | Lens | Title | File:line | Risk | Effort |
|---|---|---|---|---|---|
| INT-AUDIT-001 | L-1+L-5 | Split DB roles: manager INSERT-only on `nui_audit_log`; reaper UPDATE via stored procedure | `27_manager_tables.sql:148`, `commands.py:158-178` | R-01 | 4h |
| INT-AUDIT-002 | L-2+L-5 | Server-side `POST /api/v1/risk/kill-all-flat` (atomic, bypass cap_reset_halt for HALT, per-strategy results) | new endpoint; replace `nt_data.js:1105,1146` | R-20+R-21+R-06 | 6h |
| INT-AUDIT-003 | L-2 | Reset `killArmed` to false after 30 s success window or on any failed strategy | `v3_app.jsx:2672-2674` | R-06 | 30 min |
| INT-AUDIT-004 | L-2 | Capture `pool = self._pool` once in `_PGConnManager.connection()`; survive recreate() | `pg_endpoints.py:91-119` | R-03 | 1h |
| INT-AUDIT-005 | L-2 | SSE: surface QueueFull drop to client (subscriber metrics + close); fix `manager.py:235-288` | `manager.py:235-288` | R-04 | 2h |
| INT-AUDIT-006 | L-2 | Command reaper add `AND result!='done'` guard | `commands.py:158-163` | R-05 | 15 min |
| INT-AUDIT-007 | L-3 | `aggPnlToday`/`aggPnl7d` compute from strategies array | `nt_data.js:1521-1526` | R-09 | 15 min |
| INT-AUDIT-008 | L-3 | Wire Sharpe/Calmar from `/profit` endpoint instead of `/stats` | `nt_data.js:1939-1949`, `manager.py:1565-1614` | R-11 | 30 min |
| INT-AUDIT-009 | L-3 | FIFO realized PnL subtract `exchange_fee` per fill | `db.py:399-441` | R-08 | 1h |
| INT-AUDIT-010 | L-3 | Equity curve cadence: server-aggregate to daily OR client-bucket from `ts` | `manager.py:1662-1670`, `v3_app.jsx:1029-1034` | R-10 | 4h |
| INT-AUDIT-011 | L-3 | V1.2 fills resolver: add `visiondonchianv1_2` fragment BEFORE `visiondonchianv1` OR ship YAML id from server | `nt_data.js:1720-1741` | R-15 | 30 min |
| INT-AUDIT-012 | L-4 | `Math.max(0, ts)` → treat negative age as suspect (large value or null) | `nt_data.js:702` | R-16 | 30 min |
| INT-AUDIT-013 | L-4+L-7 | Add `/api/v1/healthz` (no-auth, probes PG + subscriber); update Docker HEALTHCHECK | `manager.py:727`, `Dockerfile:72-73` | R-17 | 2h |
| INT-AUDIT-014 | L-5 | Force-exit limit→market: either implement server-side enforcement OR remove the limit option from per-leg force-exit dialogs | `manager.py:1238-1357`, `v3_app.jsx:1364` | R-22 | 4h |
| INT-AUDIT-015 | L-6+Deep | LogsTable `useMemo` dep `liveRows` → `liveRows.length` | `v3_app.jsx:1830` | R-30 | 5 min |
| INT-AUDIT-016 | L-6+Deep | Store `setInterval` return; clearInterval before re-spawning in `bootApp` | `nt_data.js:2596` | R-31 | 30 min |
| INT-AUDIT-017 | L-6 | Cap 10 `NTData._*` arrays (incl `_queueAlerts`, `_posCheckDisc`); cap `NTStore.alerts` at 50 | `nt_data.js:2399-2538` | R-34 | 1h |
| INT-AUDIT-018 | L-6+Deep | Add `visibilitychange` handler — reconnect SSE + fetchAllData on resume | `nt_data.js:2592` | R-33 | 1h |
| INT-AUDIT-019 | L-7 | Fix `/risk/max-notionals` and `/rate-utilization` SPA reader keys (`d.strategies` not `d.limits`/`d.utilization`) | `nt_data.js:1573,1586` | R-37 | 15 min |
| INT-AUDIT-020 | L-7 | `/admin/pg/migrate` execute against PG via `_pg_conn.connection()`, not SQLite | `manager.py:4308-4322` | R-36 | 1h |
| INT-AUDIT-021 | L-8 | Change default port to 8095 in `pg-backup.sh:51` and `rotate_nui_password.sh:30` | scripts | R-44 | 5 min |
| INT-AUDIT-022 | L-8 | OPERATIONS.md §7 JWT rotation: correct file name `secrets/nautilus_ui_secret.secret` + cross-link `SESSION_AND_PASSWORD.md` | `OPERATIONS.md:388-392` | R-51 | 15 min |

### Wave 6 (P1 — within one week)

| INT id | Lens | Title | Risk |
|---|---|---|---|
| INT-AUDIT-023 | L-3 | pnl_decomposition: rewrite CTE to pair by direction/position_id; flip slippage sign; cover SHORTS | R-14 |
| INT-AUDIT-024 | L-3 | SMA200 require N≥200; ATR rank strict `<` | R-12+R-13 |
| INT-AUDIT-025 | L-5 | Propagate JWT `sub` claim into `_write_audit_log`/`_audit_v3` | R-23 |
| INT-AUDIT-026 | L-5 | `modify_stop` re-add unmanaged-row, status, LTP-sanity guards; gate by `cap_modify_stop` | R-24 |
| INT-AUDIT-027 | L-5 | `recon_adopt`/`recon_accept` typed-confirm `confirm_venue_verified=true`, capture `before` snapshot | R-26 |
| INT-AUDIT-028 | L-5 | Surface stuck commands widget; tighten reaper to 5min for trade-affecting actions | R-28 |
| INT-AUDIT-029 | L-6 Deep | `_ntForceUpdate` debounce 50ms trailing edge | (I-5) |
| INT-AUDIT-030 | L-6 Deep | Decouple fetchAllData from SSE events: per-event slice refresh only | R-32 |
| INT-AUDIT-031 | L-6 Deep | Move `NTBus`/`NTStore`/`NTData`/`_ntForceUpdate` off window; closure-only access | R-35 |
| INT-AUDIT-032 | L-7 | Add `offset`/cursor to paginated GETs (audit, fills, order-events, equity, logs) | R-39 |
| INT-AUDIT-033 | L-7 | `/strategies/{sid}/locks` POST: ON CONFLICT UPSERT | R-40 |
| INT-AUDIT-034 | L-7 | Populate `app.state._sse_registry` from queue lifecycle | R-41 |
| INT-AUDIT-035 | L-7 | SSE: emit `retry:` and `id:` directives; support last-event-id replay | R-43 |
| INT-AUDIT-036 | L-8 | Reconcile docs: hourly retention `KEEP=24` OR docs say 6 (pick one in 3 sites) | R-45 |
| INT-AUDIT-037 | L-8 | Rewrite `OPERATIONS.md §4 Path B/C` around `pgbackrest-restore.sh --type=time` | R-46 |
| INT-AUDIT-038 | L-8 | Author `MIGRATING_FROM_V2.md` covering cutover, migrate, decommission, rollback | R-47 |
| INT-AUDIT-039 | L-8 | Create `postgres/rollback/00_cluster_config.rollback.sql` | R-48 |
| INT-AUDIT-040 | L-8 | Add `pg_restore --list "$TIER_DIR/$TS_NAME"` smoke test to `pg-backup.sh:106` | R-49 |
| INT-AUDIT-041 | L-8 | Wire `backup-freshness-check.sh` Telegram path (or interim mail) | R-50 |
| INT-AUDIT-042 | L-1 | Add JWT revocation list (Redis-backed) for logout-time invalidation | R-02 |

### Wave 7 (P2 — backlog)

INT-AUDIT-043 thru -058: minor findings (typed Pydantic models, envelope discipline, status-code standardization, tighten `{name}` regex against `..`, etc.). Tracked in audit lens reports §5/§6.

---

## 4 · Architecture observations (cross-lens)

**Observation 1 — Client-side fan-out is the wrong primitive for safety-critical commands.**
Pattern repeated in `killSwitch`, `killSwitchFlat`. Promise.all across N independent requests with `.catch` swallowing per-strategy failures is fine for refresh/polling but inappropriate for "halt every strategy now". A single server-side endpoint with atomic transaction + per-strategy result envelope is the correct primitive. (R-20+R-21+R-06.)

**Observation 2 — Audit immutability was treated as a code-discipline concern, not isolation.**
The bridge `audit_log` table (`11_trading_ops_schema.sql:118-129`) at least REVOKEs UPDATE from `trading_ops_writer`. `nui_audit_log` does not — it grants UPDATE to `strategy_user` then revokes, but the manager role is unrestricted. A separate amendments table OR INSERT-only role + reaper-via-stored-procedure is the correct model. (R-01.)

**Observation 3 — fetchAllData is over-eager.**
~10 SSE event types each fire a 45-endpoint refresh cycle, regardless of which slice the event affects. A `position_changed` event refreshes `/admin/sse_clients`, `/admin/datafeeds`, `/risk/funding`, etc. This is a fundamental architecture choice that needs per-slice refresh routing. (R-32.)

**Observation 4 — Strategy-side trust boundary not validated.**
The manager treats every PG field (written by strategy/bridge actors) as truthful: `last_price_ts`, `current_price`, `nt_position_id`, equity peaks. A misbehaving strategy can poison operator decisions via future timestamps, wrong-by-orders-of-magnitude prices, orphan rows that look real. The fix is either signing strategy→bridge→PG payloads (heavy) or display-side range/sanity checks (light, e.g. flag if price outside 50% band of last quote). (R-16.)

**Observation 5 — Capability-gate enforcement is asymmetric.**
HALT-direction commands gated by `cap_reset_halt` (refused if missing) — but a circuit breaker that REFUSES to halt because a capability flag isn't set is the wrong default. Capability checks should permissively allow safety actions (HALT, force_exit) and restrictively allow recovery actions (un-HALT, modify_stop). (R-21.)

**Observation 6 — Operator id propagation is missing.**
Every audit row captures `actor='web_ui'`. JWT subject, client IP, session_id are all available in the `verify_token` payload but never threaded through to `_write_audit_log`. Single-operator deployments work; multi-operator/on-call deployments don't. (R-23.)

**Observation 7 — Documentation drift exceeds code drift.**
L-8 surfaced 9 Critical doc-vs-code mismatches; many are 1-line edits. The recovery infrastructure (pgBackRest, scheduler container, DR drill rehearsal, Redis-loss rehearsal) is well-built — but operator docs point at it incorrectly. The 30-min new-operator recovery SLA is achievable for Path A only.

---

## 5 · Confidence calibration

| Confidence | Findings |
|---|---|
| **High (file:line + verification)** | All L-1, L-2, L-3, L-7, L-8 findings; all L-6 Deep CONFIRMED items; L-4 C1, C2 (Dockerfile + endpoint code definitive); L-5 C1, C2, C4 (capability semantic + REVOKE clause definitive). |
| **Medium (reasoned + unverifiable in scope)** | L-4 Scenario 7 (OOM mid-audit) — depends on exact OOM timing; L-5 C3 (force-exit limit→market enforcement) — strategy-side honesty out of scope; L-4 Scenario 11 (corrupted /quotes) — likelihood low, impact reasoned; L-3 IF-2 (`pre_session_realized_pnl` race). |
| **Low (refuted by deep dive)** | L-6 C-1 "14 400 DOM nodes after 8h" (NotifDrawer is dead code); L-6 "2-5 MB heap growth" (live shows flat heap); L-6 I-5 "high SSE rate causes UI lag" (current fleet 0.35-1 render/s, no jank). |

---

## 6 · What was NOT exercised (limits of this audit)

- Live load tests / actual outage drills (chaos lens is structural).
- Strategy-side dedup of duplicate force-exit commands (out of scope — strategy code).
- PG NOTIFY drop behaviour at extreme queue pressure (PG version-specific; not exercised).
- Browser memory growth under multi-day session — only 8 h Playwright, not week-scale.
- Network partition behaviour (manager→PG, manager→Binance) — only reasoned via watchdog code.
- `nui/sdk/client.py` strategy-side write paths (out of scope per audit plan §1).
- Multi-tab / multi-operator concurrent action behaviour (single-tab Playwright).

---

## 7 · Files referenced

All raw lens reports under `docs/sys_docs/_audit/`:
- L-1-security.md (~268 lines)
- L-2-concurrency.md (601 lines)
- L-3-financial.md (473 lines)
- L-4-chaos.md (520 lines)
- L-5-trading.md (538 lines)
- L-6-frontend.md (~330 lines)
- L-6-frontend-deep.md (~330 lines, live Playwright)
- L-7-api.md (597 lines)
- L-8-ops.md (~942 lines)

This aggregated report consumes findings file:line; refer to per-lens reports for full evidence trails.

---

## 8 · Operator's next decisions

The operator now has three orthogonal choices:

**A) Proceed with INT Wave 5 (P0) before next overnight session.** 22 items, est. ~30 hours. Hardens kill-switch (R-20+R-21+R-06+R-22), unblocks dashboard truth (R-09+R-10+R-11), closes ops blind spots (R-17+R-44+R-45+R-51). Live trading remains attended through the work.

**B) Proceed with INT Wave 5 + Wave 6 in parallel, freeze new features for ~1 week.** 42 items total. Achieves multi-operator readiness (R-01+R-23) and removes regulatory blocker. Worktree-isolated work could go in parallel via subagents; 4-5 working-day estimate with concurrency.

**C) Author NUI_FIX_PLAN.md updates auto-converting all 35 Criticals → INT items, then prioritize per-incident.** Operator-driven prioritization; fixes are pulled forward by need rather than bucket schedule. Lower throughput, higher signal-to-noise.

End of L-1..L-8 + L-6 Deep aggregated audit. Per-lens reports remain canonical for evidence; this document is the operator-facing summary.
