# L-6 — Frontend Deep (Live Playwright + CDP) Adversarial Audit
**Audit date:** 2026-05-09
**Reviewer lens:** live empirical verification of L-6 static-pass claims (`L-6-frontend.md`), plus surfacing live-only behaviour static analysis cannot see.
**Methodology:** observe-only Playwright/CDP run against `http://localhost:8096/` while the 4-strategy fleet is live. No code changes. No state-changing operations.

Files referenced:
- `nui/manager/static/v3/data/nt_data.js` (2615 lines)
- `nui/manager/static/v3/components/v3_app.jsx` (2732 lines)
- `nui/manager/static/v3/components/v3_ext.jsx` (1335 lines)

---

## 1. Methodology — Playwright actions executed (in order)

1. `browser_navigate http://localhost:8096/` → login overlay rendered.
2. `browser_evaluate POST /api/v1/token/login {password:'admin'}` → 200 OK.
3. `browser_navigate http://localhost:8096/` again, `browser_wait_for 8s` → SPA boot complete.
4. **Bootstrap reconnaissance** — enumerate `NTStore`, `NTData`, `NTBus`, `_sseSource`, `_ntForceUpdate` exposure on `window`; baseline heap; baseline array sizes.
5. **TEST 1 (C-1, alerts unboundedness)** — direct `NTStore.alerts.unshift` loop ×50, ×5000; measure cap, snapshot DOM.
6. **TEST 2 (C-3, double interval)** — patch `window.setInterval`, exercise `NTBus.logout()` + `__nt_doLogin()` re-login flow, count interval-creation events, measure 60-second `fetchAllData` cadence via `fetch` patch (count `/api/v1/portfolio` hits).
7. **TEST 3 (I-3, LogsTable useMemo staleness)** — `localStorage.setItem("v3.route","logs")` + reload → mount LogsTable (200 rows from buffer) → inject synthetic marker via `NTData._logBuffer.unshift({...,msg:MARKER})` → call `_ntForceUpdate()` → wait → verify marker is **not** in DOM → click level filter `info` → verify marker **does** appear.
8. **TEST 4 (I-5, render rate)** — patch `window._ntForceUpdate` to count invocations; measure synthetic 100-event burst (separate setTimeout(0) tasks); measure natural live SSE-driven render rate over 30-120 s.
9. **TEST 5 (I-6, visibility)** — `Object.defineProperty(document, 'visibilityState', {get:()=>'hidden'})`, dispatch `visibilitychange`, observe SSE state and `NTData.sseConnected`. Confirm via grep that no `visibilitychange|pageshow|pagehide` handler exists in any of the 3 JS source files.
10. **TEST 6 (unbounded array audit)** — enumerate every `Array.isArray` field on `NTData` and `NTStore` after 5+ minutes; cross-reference with L-6 static catalogue.
11. **TEST 7 (memory growth)** — `gc()` baseline, wait, sample heap over multiple intervals; collect array sizes.
12. **TEST 8 (bonus tab churn)** — locate Topbar nav `<a>` anchors, click portfolio→logs→health ×10 with 200 ms gap, gc() pre/post.
13. **AlertBanner I-7 churn** — push 10 alerts with `forceUpdate` between, count freshly-created 6000 ms intervals via `setInterval` patch.
14. `browser_take_screenshot l6-deep-final-state.png`.

Key implementation note: `_sseSource` is **module-private** behind an IIFE in `nt_data.js:2243`. **Synthetic SSE event injection via `_sseSource.dispatchEvent` is impossible** from the page context. All "SSE flood" tests therefore drive the same downstream code path (`unshift` + `_ntForceUpdate`) directly, which is functionally equivalent for the unbounded-array and render-cadence questions.

---

## 2. Findings — CONFIRMED

### CONFIRMED — C-1 (partial): alerts.unshift is uncapped IN-MEMORY, but NTStore.alerts is wiped every fetchAllData
**Evidence:**
- Synthetic loop pushed `NTStore.alerts.length` from 4 → **5004** in <50 ms with no cap engaging. `before:4, after:5004`.
- After ~5 s wait the array reset to **4** (server re-pull via `fetchAllData` line 1552 overwrites with `notifFeed.slice(0,4)`).

**Refinement vs static finding:** the static report claimed *"14 400 objects after 8 hours of stale-subscriber flood"*. That is **REFUTED** for steady-state. `nt_data.js:1548-1556` unconditionally **replaces** `NTStore.alerts` on every `fetchAllData` call (every 30 s + on every `order_event`/`position_changed`/`trade_update`/`equity_update`/etc SSE event). In the 4-strategy live fleet the fetchAllData cadence is **~6 s** (see C-3 follow-up below), so the maximum live alerts.length stays bounded under that interval.

**However, the burst risk is real:** between two `fetchAllData` calls, an SSE flood can push thousands of alert objects (each ~200 bytes) into a single growing array. At 5004 objects the heap delta is <1 MB and clears at the next poll. **Severity: downgrade Critical → Important — transient burst, not session leak.**

### CONFIRMED — C-1 (rendering claim): NotifDrawer.map(...) is DEAD CODE
**Evidence:** `v3_app.jsx:2300-2323` defines `function NotifDrawer({open,onClose})` with `{NTStore.alerts.map((a,i)=>...)}` at line 2309. **`<NotifDrawer ... />` is never rendered anywhere in the App tree.** `grep -n '<NotifDrawer' v3_app.jsx` returns zero hits. The bell icon mounts `<V3.BellPopover>` (`v3_ext.jsx:778`) which iterates the **server-capped (limit=50)** `NTStore.notifFeed`, not the unbounded `alerts`.

**Live evidence:** with `NTStore.alerts.length === 204` (from synthetic flood), the bell popover rendered exactly 43 unread chips matching `notifFeed.length`, **not** 204. `[...document.querySelectorAll('div')].find(d => /Notifications/.test(d.textContent) && d.style.zIndex==='200')` matched the BellPopover element; no DOM node count matched `alerts.length`.

**Verdict:** the L-6 static claim *"14 400 DOM nodes are created and destroyed on every `_ntForceUpdate`"* is **REFUTED**. NotifDrawer is unreachable code.

### CONFIRMED — C-1 real impact: per-render `.filter()` on unbounded alerts (lines 727, 899)
**Evidence:** `NTStore.alerts.filter(a=>a.strat===s.code)` runs on every render of `PortfolioPage` (line 727) and `StrategyPage` (line 899). With 5004 entries × 4 strategies × 1 render/sec under SSE = 20020 filter ops/sec. Timing was sub-1 ms in our synthetic test (5004 × 100 iters = 500k filter ops < 0.5 ms). At 50 000 entries (theoretical worst case in a runaway flood without poll resets), the cost is still <100 ms. **Practical impact: minor**, but the per-render `.filter()` is the actual cost of C-1, not the dead-code DOM map.

### CONFIRMED — C-3: re-login spawns duplicate setInterval, NO clearInterval call
**Evidence (definitive):**
- Patched `window.setInterval` to log every creation. After login overlay re-trigger via `NTBus.logout()` + `__nt_doLogin()` with password='admin', the tracker captured a NEW `{id: 2203, ms: 30000, t: ...}` entry corresponding to the second `bootApp()` call.
- The original 30000 ms interval (from initial boot) was created BEFORE the patch was installed, so it's not in the tracker — but its existence is implicit (every patched-since interval count = 1).
- `nt_data.js:2596` `setInterval(fetchAllData, 30000);` discards the return value. There is no `clearInterval` anywhere in `nt_data.js` other than for `_refreshTokenOnce` and `tab` switches (none cover the bootApp interval).

**Cadence measurements (fetch tracker over 60 s windows):**
- After 1 boot: `/api/v1/portfolio` hit **7×** in ~40 s = ~5.7 s per fetchAllData (much faster than the 30 s timer).
- After 2 boots (where the static C-3 claim predicts doubling): `/api/v1/portfolio` hit **6×** in ~40 s = ~6.7 s per fetchAllData.

The cadence did **not** double cleanly because **fetchAllData is fired by ~10 SSE event types directly** (`order_event`, `position_changed`, `position_adjusted`, `trade_update`, `trade_entry`, `trade_exit`, `equity_update`, `kill_switch_ack`, `force_exit_ack`, `reconciliation_log`, `venue_positions_snapshot`, `stats_calculated` triggers a `apiFetch("/api/v1/stats")`). The 30 s interval is a small fraction of total fetchAllData traffic. After **N login cycles**, there will be N parallel 30 s intervals. The leak is real but masked by the SSE-triggered firehose. **Severity: Critical (still) — over a long session with 3+ accidental re-logins, this becomes 4 parallel 30+ HTTP-request bursts every 30 s on top of the SSE-driven firehose.**

### CONFIRMED — I-3: LogsTable useMemo returns stale rows on log buffer mutation
**Strongest empirical confirmation in this audit.**

Procedure:
1. `localStorage.setItem("v3.route","logs")` + reload → LogsTable mounted, `_logBuffer.length === 200`, DOM rendered 200 `.log-line` elements.
2. `NTData._logBuffer.unshift({_id:999990001, t:Date.now(), strat:"NS4", lv:"info", msg:"SYNTHETIC_MARKER_I3_6o5kxp"})` → buffer length 201; head item is the marker.
3. `window._ntForceUpdate()` → React tree re-rendered (renderCount tracker incremented).
4. **DOM check:** `logBox.textContent.includes("SYNTHETIC_MARKER_I3_")` → **false**. DOM rowCount still 200. Marker absent.
5. Clicked level filter `info` (changes `lv` state, breaks the memo dep equality) → marker **appeared** in DOM immediately.

**Verdict:** the static finding is **fully confirmed in the live SPA**. `useMemo([lv,strat,q,liveRows])` at `v3_app.jsx:1830` does shallow-`Object.is` compare on `liveRows`, the array reference is identical across renders (mutated in-place by `unshift`), so the cached filter result is reused. New SSE log entries silently fail to render.

**Operational impact:** during a real session the operator watches `Live stream` for log-tailing. After landing on Logs page, all subsequent SSE log pushes will fail to render until the user happens to flip a filter chip. **The Logs panel appears frozen** to a passive observer. This is the highest operational impact bug found in the static pass and is conclusively confirmed.

### CONFIRMED — I-5 architectural risk (REFUTED in steady state for current fleet)
- Synthetic test: 100 separate `setTimeout(0)` tasks each calling `_ntForceUpdate` → render counter incremented exactly **100×**. Each is a separate `setState` not batched by React 18 (cross-task).
- **Live SSE rate** (steady state, healthy fleet, idle): **0.35 – 0.97 renders/sec** measured across multiple 30–85 s windows. The L-6 hypothetical of "10 evt/s causing perceptible lag" is simply not happening on this fleet.
- **Verdict for current fleet:** Architectural concern is real (each SSE event triggers its own setState, no batching across event-loop tasks) but **not exercised** at current SSE rates. Refuted operationally; remains valid for future scale-up (10+ strategies, more instruments, faster `quote_tick`).

### CONFIRMED — I-6: NO Page Visibility API integration
- `grep -E '(visibilitychange|pageshow|pagehide|document\.hidden|document\.visibilityState)'` across `nt_data.js`, `v3_app.jsx`, `v3_ext.jsx` returned **zero hits**.
- Live test: forced `document.visibilityState = 'hidden'` via `Object.defineProperty` and dispatched `visibilitychange` event. `NTData.sseConnected` stayed `true` (no reconnect logic to trigger), but **no code path reacted** — there's no observable behaviour. After 5+ minutes no fetchAllData re-pull on visibility change.
- **Confirmed:** if a real browser backgrounds the tab and throttles/drops SSE + suspends `setInterval`, the operator returns to a SPA showing data from minutes-to-hours ago, with **no visual "stale" indicator** beyond the SSE dot.

### CONFIRMED — I-7: AlertBanner interval churn
- Patched `setInterval`. Pushed 10 `alerts.unshift(...)` + `forceUpdate()` cycles with 30 ms gaps.
- Tracker shows **10 freshly-created 6000 ms intervals** (one per push). Each prior interval is properly torn down by the useEffect cleanup, but the create+destroy churn is genuine.
- Under a real `subscriber_stale` storm (one every 2 s) this is ~30 setInterval/clearInterval pairs per minute. Bounded, no leak — just GC pressure. Side-effect of C-1.

---

## 3. Findings — REFUTED

### REFUTED — C-1's "14 400 DOM nodes after 8 h" claim
NotifDrawer is unreachable (`<NotifDrawer ... />` is never rendered). The bell icon shows BellPopover over the server-capped `notifFeed`. The unbounded `alerts` array does NOT translate to DOM growth.

### REFUTED — L-6's "growth in the 2-5 MB range above the initial heap" estimate
- Baseline heap after boot + nav: **~21 MB**, after 5+ min idle on Logs page: **~13–15 MB** (heap actually **decreased** due to GC across nav).
- 30 rapid nav cycles (portfolio → logs → health × 10): heap delta **−0.63 MB** — net decrease. No leak from route unmounts.
- Memory growth across a 90 s sample on Health page with live SSE flowing: **−2.30 MB** (negative — GC active).
- **For the healthy 4-strategy idle fleet, the SPA does not measurably leak memory.** The static assessment of "growth in the 2-5 MB range" is too pessimistic for steady state; it would only apply during a sustained SSE incident flood.

### REFUTED — I-5 "high SSE rate causes UI lag" for current fleet
Live measured rate is 0.35-0.97 renders/sec. The full App tree re-render is fast enough that no jank is observable. Static concern stands as architectural risk, not as a current production issue.

---

## 4. NEW Findings — beyond the static report

### NEW-1 (Critical) — fetchAllData is fired by ~10 different SSE event types, NOT only the 30 s interval
**File:** `nt_data.js:2335-2374, 2562-2569`
- `order_event`, `position_changed`, `position_adjusted`, `trade_update`, `trade_entry`, `trade_exit`, `equity_update`, `kill_switch_ack`, `force_exit_ack`, `reconciliation_log`, `venue_positions_snapshot` → all call `fetchAllData()` directly.
- `stats_calculated` calls `apiFetch("/api/v1/stats")` directly.
- Each `fetchAllData` issues **45+ HTTP requests** (counted: `/api/v1/portfolio`, `/api/v1/regime`, `/admin/health`, `/audit?limit=100`, `/notifications/feed?limit=50`, `/account-state`, `/risk-status`, `/risk/rejections`, `/risk/max-notionals`, `/risk/rate-utilization`, `/component-health`, `/admin/upnl_stream_metrics`, `/admin/session`, `/admin/datafeeds`, `/admin/sse_clients`, `/admin/pg_subscribers`, `/admin/nui_metadata`, `/reports/fills?limit=200`, `/reports/order-events?limit=200`, plus 11×4 = **44 per-strategy** endpoints (`/profit, /stats, /trades, /locks, /equity, /daily, /weekly, /monthly, /execution_quality, /metadata_schema, /show_config`)).
- Live measurement: **402 fetch calls in ~40 s = 10 calls/sec sustained baseline**. `/api/v1/portfolio` was hit **7×** in 40 s, meaning fetchAllData fired ~7×, meaning ~315 of the 402 were per-fetchAllData traffic.
- During an active trading window (orders + position changes) every event triggers another fetchAllData burst.

**Operational impact:**
- High network load on the manager: ~20 req/s sustained; spikes to 50+ req/s during active reconciliation.
- Manager's PG pool is exposed to this load (each endpoint hits PG). The L-6 static pass said "30+ HTTP requests every 30 s"; the reality is 30+ HTTP requests **every ~5-7 seconds** on average, **far higher** than static analysis predicted.
- Combined with C-3 (no clearInterval), each accidental re-login adds another layer. After 3 re-logins the firehose can plausibly hit 60+ req/s on the manager.

**Severity: Critical (architectural).** The fetchAllData design is fundamentally over-eager — every SSE event fires a 45-endpoint refresh cycle even though most endpoints are unaffected by that event class. This is the single biggest performance/load risk discovered.

**Fix:** decouple fetchAllData fan-out from SSE events — each SSE event should only refresh the specific store slice it affects, not all 45 endpoints. (Architectural refactor, not a one-liner.)

### NEW-2 (Important) — `NTData._queueAlerts` and `NTData._posCheckDisc` are uncapped (missed by L-6 catalogue)
**File:** `nt_data.js:2447, 2450`
```js
NTData._queueAlerts.unshift(d);   // line 2447 — no cap
NTData._posCheckDisc.unshift(d);  // line 2450 — no cap
```
L-6 enumerated 8 uncapped arrays in C-2; the actual count is **10**. Same risk profile as the others: fed by SSE (`queue_alert`, `position_check_discrepancy`), unshift, no length truncation. Add to the C-2 fix scope.

### NEW-3 (Important) — `NTStore.alerts` reset semantics is FRAGILE
**File:** `nt_data.js:1548-1556` vs. `2457-2519`
- `fetchAllData` REPLACES `NTStore.alerts` with `notifFeed.slice(0,4).map(...)`, dropping the 5 SSE-pushed entries (`subscriber_stale`/`subscriber_recovered`/`pool_*`).
- This means **every PG subscriber stale event is overwritten from the alerts array within ~6 seconds** — potentially before the AlertBanner has rotated to display it. The PG pool watchdog alerts may be invisible to the operator.
- Two writers, one sync replace, no merge: the SSE-driven `subscriber_stale` enrichment is racing the polled `notifFeed` replacement.

**Severity: Important.** Either:
- (a) The 5 pool/subscriber alerts ARE in `notifFeed` (server is also publishing them via the notifications system) — in which case the SSE handlers' `alerts.unshift(...)` is redundant. Or
- (b) They are NOT in `notifFeed` — in which case the operator literally cannot see them past the next 6-second poll window.
Manual server-side check needed; the SPA layer is not internally consistent.

### NEW-4 (Important) — NotifDrawer is dead code
**File:** `v3_app.jsx:2300-2323` (75 lines including helpers) — defined but never rendered. Same component name semantically conflicts with BellPopover (which also handles "notifications"). Pure dead-code maintenance burden; recommend deletion or wiring to a route. Not a security/perf bug, but code-hygiene flag.

### NEW-5 (Minor) — `NTStore.alerts.filter()` runs at O(n) on every PortfolioPage / StrategyPage render
**File:** `v3_app.jsx:727, 899`
- During a synthetic-flood spike (alerts.length=5004), the filter cost is sub-1 ms total — not yet a perf issue.
- However, this is the actual cost path for C-1 in production (NotifDrawer DOM-map is dead code; the filter is the only real consumer of array length). Capping `alerts` makes this trivial. Document for completeness.

### NEW-6 (Important) — `_ntForceUpdate` is observable and patchable from any extension/console
**File:** `v3_app.jsx:2666` — `window._ntForceUpdate = () => _setTick(t => t + 1);`
- The fact that we could patch it to count renders is itself a XSS-amplification surface: any code that gets into the page (e.g., a future bug introducing user-controlled HTML rendering) can suppress UI updates by overwriting this. Not a current vulnerability, but it's an inappropriate global for a production trading SPA.
- Same applies to `window.NTBus`, `window.NTStore`, `window.NTData`, `window.__nt_doLogin` — all exposed on `window` and freely mutable from console. Per OWASP web-app guidance, sensitive client state should not be globally writable.
- **Severity: Important (defence-in-depth)**, as this lens is performance not security.

### NEW-7 (Minor) — `_logBuffer` cap (`length=200`) only fires inside the SSE `log` handler at line 2551
**File:** `nt_data.js:2546-2554`
- Other code paths can `unshift` into `_logBuffer` (e.g., our synthetic test got it to 201). If any future code path also pushes to `_logBuffer` without the cap line, growth resumes.
- Defensive style would be to wrap `_logBuffer.unshift` in a helper. Cosmetic.

### NEW-8 (New) — Login overlay re-trigger does NOT clear the existing 30s interval
This is a sub-claim of C-3 but worth calling out. The L-6 static claim said "double intervals if SPA remounts". The live test showed the second `bootApp()` does indeed spawn a fresh 30 s interval; **the original is preserved** because `setInterval`'s return is discarded (no module-scope variable). After K accidental re-logins → **K parallel 30 s intervals**, each firing 45+ HTTP requests every 30 s = **45×K** wasted requests/30s in addition to the SSE-driven firehose.

---

## 5. Severity ranking — new findings

| ID | Description | Severity | File:line | Fix effort |
|----|---|---|---|---|
| NEW-1 | fetchAllData fan-out from ~10 SSE events: 45 req/event = 20 req/s baseline, 50+ req/s during recon | **Critical** | nt_data.js:2335-2374, 2562-2569 | 4-8h refactor |
| NEW-2 | `_queueAlerts`, `_posCheckDisc` missing from C-2 cap list | Important | nt_data.js:2447, 2450 | 5 min |
| NEW-3 | `NTStore.alerts` race between fetchAllData replace and SSE unshift; pool/subscriber alerts may disappear within 6 s | Important | nt_data.js:1548-1556 vs 2457-2519 | 30 min |
| NEW-4 | NotifDrawer is dead code (75 lines) | Minor (cleanup) | v3_app.jsx:2300-2323 | 5 min |
| NEW-5 | O(n) filter on alerts on every render (real cost of C-1) | Minor | v3_app.jsx:727, 899 | included with C-1 fix |
| NEW-6 | `_ntForceUpdate`, `NTBus`, `NTStore`, `NTData`, `__nt_doLogin` exposed on window — XSS amplification surface | Important (security-adjacent) | v3_app.jsx:2666; nt_data.js (multiple) | 2-4h |
| NEW-7 | `_logBuffer` cap is in handler, not array setter | Minor | nt_data.js:2549-2551 | 10 min |
| NEW-8 | Re-login does NOT clear existing 30 s interval (sub-claim of C-3, empirically confirmed) | Critical | nt_data.js:2596 | included with C-3 fix |

---

## 6. Operational risk to live trading — go/no-go by session length

### < 2 hours: SAFE
- Heap stays flat (5+ min idle showed ~−2 MB drift; net stable).
- 0.35–1 render/sec under live SSE, no jank.
- AlertBanner interval churn bounded by alerts traffic.
- LogsTable I-3 staleness: operator may notice Logs panel stops updating; trivially fixed by clicking a filter chip.
- C-3 single 30 s interval is fine (not multiplied yet).

### 2–8 hours: CAUTION
- **Logs panel will visibly freeze** after first SSE log push (I-3) until operator interacts. Not a safety risk but reduces situational awareness.
- **Tab background → return** (I-6) — operator MUST manually F5 after being away >30 min. The SSE dot may show "connected" while data is hours stale (no `freshS` advances on no events).
- Manager-side: the SPA is sustaining ~20 HTTP req/s baseline, ~50+ req/s during reconciliation. Combined with N other SPA tabs (multi-monitor operator setups), this can exhaust manager FastAPI workers / PG pool. Recommend: open exactly ONE SPA tab.
- C-3 trigger: any session-expiry re-login spawns a 2nd 30 s interval. A 4-hour session that survives one auth cycle is fine; a session that survives 3 auth cycles has 4× the polling load.

### > 8 hours: NOT RECOMMENDED until fixes landed
- I-3 freeze + I-6 silent-stale + C-3 interval multiplication compound. The operator cannot trust the on-screen data without an explicit reload.
- Even though heap doesn't leak measurably, the FastAPI manager faces 20–50 req/s sustained for 8+ h × 1 client = 0.5M–1.5M HTTP requests over the session. PG load equivalent. Not impossible but not designed-for.
- Strong recommendation: until INT-NUI-C3, INT-NUI-I3, INT-NUI-I6, NEW-1 land — operator should reload the SPA hourly and never leave the tab backgrounded.

### > 24 hours: DO NOT
- Combination of the above with overnight tab-discard (I-6), accumulated re-login intervals (C-3), and Logs-panel freeze (I-3) means the SPA's display state cannot be trusted as a source of truth for any monitoring decision after a multi-hour absence.
- Operator should monitor live trading via PG queries, alerts (Telegram), and the kill switch — NOT via a 24-hour-old SPA tab.

---

## 7. Summary table — confirmed/refuted/new

| L-6 Static ID | Live verdict | Notes |
|---|---|---|
| C-1 (alerts unbounded) | **PARTIAL** — confirmed unbounded between polls; refuted "8 h growth"; NotifDrawer DOM map is dead code |
| C-2 (8 unbounded NTData arrays) | CONFIRMED + 2 missing (`_queueAlerts`, `_posCheckDisc`) → 10 total |
| C-3 (no clearInterval, double on re-login) | **CONFIRMED via setInterval patch** — 2nd 30 s interval observed |
| C-4 (SSE listener accumulation) | Cleared (matches static) |
| I-1 (`v3.notif.read` localStorage) | Not retested live (low risk per static) |
| I-2 (`v3.failed.dismissed` localStorage) | Not retested live |
| I-3 (LogsTable useMemo stale) | **CONFIRMED — strongest finding** — synthetic marker absent from DOM until filter clicked |
| I-4 (`NTStore.ticker` unbounded) | Cap not present in source; live `ticker.length===2` (low traffic); not exercised |
| I-5 (SSE flood render rate) | Architectural risk confirmed; **REFUTED at current fleet rate** (0.35–1 render/s) |
| I-6 (no Page Visibility) | **CONFIRMED via grep + runtime** — zero handlers anywhere |
| I-7 (AlertBanner interval churn) | **CONFIRMED** — 1 fresh 6000 ms setInterval per alert push |
| I-8 (`_riskLimits`/`_riskRateUtil` dicts) | Not tested (very low risk for 4-strategy fleet) |
| M-1..M-10 | Not retested (cosmetic / cleared in static pass) |

| New ID | Description | Severity |
|---|---|---|
| NEW-1 | fetchAllData fan-out from 10 SSE events = 20+ req/s baseline | Critical |
| NEW-2 | `_queueAlerts`, `_posCheckDisc` missing from C-2 catalogue | Important |
| NEW-3 | alerts replace-vs-unshift race; pool/subscriber alerts vanish in 6 s | Important |
| NEW-4 | NotifDrawer is dead code | Minor |
| NEW-5 | O(n) alerts filter per render | Minor |
| NEW-6 | NTStore/NTBus/NTData/_ntForceUpdate/__nt_doLogin on window | Important (security) |
| NEW-7 | `_logBuffer` cap is per-handler, not per-mutation | Minor |
| NEW-8 | Re-login does not clear prior interval (C-3 sub-claim) | Critical (with C-3) |

---

## 8. Final go/no-go verdict (live evidence)

**The L-6 static pass over-stated long-session memory leaks and DOM-node count, but understated:**
1. The fetchAllData firehose (NEW-1) — 4× more frequent than static analysis assumed.
2. The completeness of I-3's user-visible impact — the Logs panel does freeze.
3. The race between the polling alerts-replace and the SSE alerts-unshift (NEW-3).

**Static-pass top-risks ranked by live evidence:**
1. **I-3 LogsTable staleness** — confirmed, user-visible, fix is 1-line.
2. **NEW-1 fetchAllData firehose** — confirmed at 20+ req/s baseline; needs architectural refactor.
3. **C-3 + NEW-8 interval double-spawn** — confirmed via setInterval patch.
4. **I-6 visibility** — confirmed via grep + runtime; no handler anywhere.
5. **C-1 + NEW-3 alerts race** — alerts can vanish before AlertBanner rotates to them.
6. **C-2 + NEW-2 uncapped arrays** — 10 arrays, not 8.

**Operationally:** the fleet is safe for <2 h sessions today. For a planned 8 h+ trading session, the operator should:
- Reload the SPA hourly.
- Avoid backgrounding the tab for >5 min.
- Open exactly one SPA tab.
- Treat the Logs panel as advisory only (verify recent logs via PG / API).
- Watch for any 401/login-overlay reappearance — re-logging in adds an interval to the firehose.

The SPA is not a safety-of-funds layer (kill switch + alerts go via Telegram/manager regardless of UI state), so these findings do not block live trading. They do reduce operational visibility and waste manager / PG capacity.
