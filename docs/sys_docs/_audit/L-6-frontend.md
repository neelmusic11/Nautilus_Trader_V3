# L-6 — Frontend State / Memory / Reactivity
**Audit date:** 2026-05-09  
**Reviewer lens:** adversarial — long-session resilience (8 h of live trading)  
**Files examined:**
- `nui/manager/static/v3/data/nt_data.js` (2615 lines)
- `nui/manager/static/v3/components/v3_app.jsx` (2732 lines)
- `nui/manager/static/v3/components/v3_ext.jsx` (1300 lines)
- `nui/manager/static/v3/data/helpers.js` (146 lines)
- `nui/manager/ui_assets.py` (HTML shell)
- `nui/manager/static/v3/styles.css` (referenced, not fully read)

---

## 1. Executive Summary

After 8 hours of live trading the SPA will still be **mostly usable** — the critical rendering loop is sound, the `_logBuffer` cap is enforced, and every `useEffect` that adds a `mousedown` listener properly removes it on cleanup. However there are **two unbounded memory leaks** that grow without a cap for the entire session lifetime, and **one SSE flood problem** that can push React to re-render far faster than 60 fps. Neither of these is an immediate crash risk, but across an 8-hour session they accumulate measurably.

The most operationally dangerous issue is **question 8 (tab discard / background resume)**: the SPA has no Page Visibility API integration. If a browser tab is backgrounded for 30+ minutes, the operator returns to data that may be hours stale with no visual warning. During a live trading session this is a safety risk.

**Go/no-go for live trading:** go with caveats. The two unbounded arrays should be capped before the first production 8-hour session. The tab-discard scenario should be documented as a known risk immediately.

---

## 2. Critical Findings

### C-1 — `NTStore.alerts` grows without bound (unlimited `unshift`)

**File:** `nt_data.js:2457-2519`  
**Severity:** Critical — this is the only array in the system pushed by multiple independent SSE event types AND by the ErrorBoundary, with no cap.

Five separate SSE event handlers call `alerts.unshift(...)` with no subsequent length truncation:

```
subscriber_stale    → nt_data.js:2458
subscriber_recovered → nt_data.js:2472
pool_alert          → nt_data.js:2487
pool_recovered      → nt_data.js:2502
pool_recreated      → nt_data.js:2514
```

Each push is followed only by `_ntForceUpdate()`. None of the five handlers contains a length check such as `if (alerts.length > N) alerts.length = N`.

Additionally, `ErrorBoundary.componentDidCatch` at `v3_app.jsx:2599` does `NTStore.alerts.unshift(...)` — also no cap.

The `subscriber_stale` event fires on a 2-second backend watchdog cycle. If the PG subscriber enters a stale loop (a known scenario — the backend has a watchdog for exactly this), the array accumulates one object every 2 seconds: **1800 objects per hour**, each holding a JS object with timestamp, strings, etc. After 8 hours of a stale-subscriber incident: 14 400 objects. Each object is small (~100 bytes), so absolute heap cost is under 2 MB, but the `NotifDrawer` at `v3_app.jsx:2309` maps the **entire** `NTStore.alerts` array on every render with no slice or virtualization:

```jsx
{NTStore.alerts.map((a,i)=>(
  <div key={i} ...>...</div>
))}
```

This means 14 400 DOM nodes are created and destroyed on every `_ntForceUpdate` call while the drawer is open — which happens after every SSE event.

The `AlertBanner` at `v3_app.jsx:294-316` reads `alerts.length` for its rotation interval and index guard, which is safe, but its `useEffect` dep array includes `alerts.length` — meaning the interval is cleared and re-created on every push. At high push rates (every 2 s) this creates interval churn.

**Fix:** add `if (alerts.length > 50) alerts.length = 50;` after every `unshift` into `NTStore.alerts`, consistent with the pattern already used for `_reconAlerts` (capped at 100) and `_fundingRates` (capped at 100). In `NotifDrawer`, change `NTStore.alerts.map(...)` to `NTStore.alerts.slice(0, 50).map(...)`.

---

### C-2 — Five unbounded `NTData` arrays with no length cap

**File:** `nt_data.js`

The following arrays are `unshift`-fed by SSE events with **no length enforcement**:

| Array | Event handler | File:line |
|---|---|---|
| `NTData._componentAlerts` | `component_alert` | 2399 |
| `NTData._instrumentAlerts` | `instrument_status`, `instrument_alert` | 2410, 2413 |
| `NTData._heartbeatStale` | `heartbeat_stale` | 2525 |
| `NTData._heartbeatRecovered` | `heartbeat_recovered` | 2528 |
| `NTData._cacheIntegrityFails` | `cache_integrity_fail` | 2531 |
| `NTData._signalEvents` | `signal_event` | 2534 |
| `NTData._externalOrders` | `external_order` | 2537 |
| `NTData._reconOrderEvents` | `recon_order_event` | 2430 |

For comparison, `_fundingRates`, `_reconAlerts`, and `_logBuffer` all have caps (100, 100, 200 respectively). The eight arrays above are missing equivalent guards.

Growth rate assessment for a quiet session:
- `_heartbeatStale` / `_heartbeatRecovered`: 4 strategies × (potentially multiple stale/recovered events per day) → bounded in practice for healthy sessions, but during a noisy network period can accumulate dozens per hour.
- `_signalEvents`: fires on every strategy signal. A strategy running 15-minute bars with 4 instruments can emit 4× 96 events/day = 384/day ≈ 0.04/min. Low risk in isolation but after 8 hours × multiple strategies: easily 200+ objects.
- `_instrumentAlerts`: fires on exchange instrument status changes. During a Binance maintenance window these can flood — potentially hundreds in an hour.
- `_reconOrderEvents`: fires on every reconciliation order event, which can be frequent during active recon cycles.

**Combined memory ceiling (worst case, 8-hour incident):** if `_signalEvents` fires once per minute across 4 strategies and `_instrumentAlerts` fires 5/min during a maintenance window, after 8 hours: ~2400 + ~2400 = 4800 objects × ~200 bytes each ≈ ~1 MB. Not catastrophic in isolation, but compounded with C-1, total growth is in the 2–5 MB range above the initial heap.

**Fix:** add `if (NTData._X.length > 200) NTData._X.length = 200;` after every `unshift` for each of the eight arrays above.

---

### C-3 — `setInterval(fetchAllData, 30000)` is never cleared; double intervals if SPA remounts

**File:** `nt_data.js:2596`

```js
function bootApp() {
  fetchAllData().then(function () {
    connectSSE();
    _seedLogBuffer();
    setInterval(fetchAllData, 30000);  // ← return value discarded
  });
}
```

The interval ID is not stored. There is no cleanup path. If `bootApp` is called twice — which happens when the user logs out and back in, because `doLogin` at `nt_data.js:278` calls `bootApp()` on success and the auto-login path at `nt_data.js:2607` also calls `bootApp()` — a second 30-second interval is spawned. Two overlapping intervals means `fetchAllData` (which issues ~30+ HTTP requests) runs twice every 30 seconds: ~60 requests per 30 s instead of 30. After 3 logout/login cycles: 4 intervals × 30 requests = 120 concurrent requests every 30 s.

In the specific flow: auto-login fires `bootApp()` (path: `autoLogin → bootApp`). If the token expires and `showLoginOverlay` is called and then the operator logs in again, `doLogin → bootApp` fires a second time, spawning a second interval. The first interval is never cleared because there is no reference to it.

**Fix:** `var _fetchInterval = null;` at module scope. In `bootApp`: `if (_fetchInterval) clearInterval(_fetchInterval); _fetchInterval = setInterval(fetchAllData, 30000);`

---

### C-4 — SSE `EventSource` listeners are added inside `connectSSE()` but `connectSSE()` can be called multiple times; duplicate listeners accumulate

**File:** `nt_data.js:2244-2570`

`connectSSE()` opens a new `EventSource` and immediately calls `_sseSource.addEventListener(...)` for ~30 event types. The preamble at line 2245 does `_sseSource.close()` on the old source before replacing it — that properly closes the old connection. Because each call creates a fresh `EventSource` object and adds listeners to it, there is **no listener accumulation on the same object**. Each `EventSource` instance has its own listener map; the old instance is discarded.

**Verdict:** this specific concern is cleared. No duplicate listeners accumulate across `connectSSE()` calls. Each `_sseSource` replacement is clean.

However, there is a secondary concern: `connectSSE()` is called from `bootApp()`, which itself can be called twice (see C-3). If the interval spawn creates two parallel `fetchAllData` pumps, the SSE itself is fine (only one `EventSource` at a time), but the data layer races.

---

## 3. Important Findings

### I-1 — `v3.notif.read` localStorage grows without bound

**File:** `v3_app.jsx:2660-2661`

```js
const markRead = (id) => setReadIds(s => {
  const n = new Set(s); n.add(id);
  try { localStorage.setItem("v3.notif.read", JSON.stringify([...n])); } catch(e){}
  return n;
});
const markAllRead = () => {
  const n = new Set((NTStore.notifFeed||[]).map(x=>x.id||x.t));
  setReadIds(n);
  try { localStorage.setItem("v3.notif.read", JSON.stringify([...n])); } catch(e){}
};
```

`markRead` adds an ID to the Set on every notification read. `markAllRead` replaces the Set with exactly the current feed IDs (capped at 50 from the `/notifications/feed?limit=50` response). This means `markAllRead` **resets** the set to at most 50 items — it does not accumulate.

However, `markRead` adds individual IDs indefinitely. The notification feed rotates: old IDs cycle out of the feed, but the `readIds` Set never evicts them. An operator who individually marks notifications read over 8 hours, with the feed cycling (say, 10 new notifications per hour × 8 hours = 80 IDs) plus the initial pre-existing IDs, will accumulate 80+ IDs in the Set. Each is a numeric or UUID value.

**Actual risk:** the IDs are integers or Unix timestamps (from `x.id||x.t`). At 10/hour over 8 hours: 80 entries. Each JSON integer is ~8 bytes. 80 × 8 bytes = 640 bytes. Not a quota issue in isolation. However over weeks of daily sessions without clearing: thousands of IDs × ~8 bytes = tens of KB. Not a 5 MB quota risk for the values themselves, but the Set in memory after loading holds all historical IDs from localStorage on every boot, inflating the initial React state size.

**Fix:** in `markRead`, after adding the ID, trim the Set to the most recent 200 IDs: `if (n.size > 200) { const arr = [...n]; n.clear(); arr.slice(-200).forEach(x=>n.add(x)); }`. Or: on `markAllRead`, the replacement already bounds. The only leak is in individual `markRead` path.

---

### I-2 — `v3.failed.dismissed` localStorage written but never pruned

**File:** `nt_data.js:1426`

```js
var dismissed = new Set();
try { dismissed = new Set(JSON.parse(localStorage.getItem("v3.failed.dismissed") || "[]")); } catch (_e) {}
```

The `dismissFailedEntries` path writes to `v3.failed.dismissed` via the Skip button in the PortfolioPage. Each dismissed entry ID is added to a persisted array. The array is read on every `refreshFailedEntries` call (which happens on every `fetchAllData` — every 30 seconds). There is no eviction logic in the code visible in `nt_data.js:1422-1455`.

Over time, if the operator marks many entries dismissed, the dismissed set grows. The Skip button writes to it via `NTBus.dismissFailedEntries` which calls a server-side endpoint and then relies on `refreshFailedEntries` to re-read. The localStorage key itself is written by the Skip handler at the Portfolio page level (the Skip button constructs the dismissed set and writes it back to `v3.failed.dismissed` after calling `dismissFailedEntries`). At 100 dismissals per day × 30 days: 3000 IDs. Assuming integer IDs ~6 digits: 3000 × 7 bytes = 21 KB — harmless for quota but noteworthy.

**Cleared concern with note:** quota is not an issue at realistic usage rates, but there is no cleanup.

---

### I-3 — `LogsTable` `useMemo` deps include `liveRows` by reference — stale memoization

**File:** `v3_app.jsx:1829-1830`

```jsx
const liveRows = NTData._logBuffer || [];
const rows = useMemo(()=>liveRows.filter(r => ...),[lv,strat,q,liveRows]);
```

`NTData._logBuffer` is mutated in-place: each SSE `log` event calls `NTData._logBuffer.unshift(d)` then sets `NTData._logBuffer.length = 200`. The `liveRows` variable captures the array **reference** at render time. The `useMemo` dep `liveRows` is the same reference on every render that reads `NTData._logBuffer`, because the array reference never changes (it is `unshift`-mutated, not replaced).

This means `useMemo` sees the same `liveRows` reference even after new log entries are appended, and returns the **cached filtered result** until one of `lv`, `strat`, or `q` changes.

**When does it correct itself?** Only when `_ntForceUpdate()` is called (which fires `_setTick(t=>t+1)`) and causes a re-render. On re-render, `liveRows = NTData._logBuffer` captures the same reference (the array object hasn't changed) — so `useMemo` still does NOT re-run. The filtered rows remain stale until one of the filter state values changes.

Wait — on closer inspection: `useMemo` in React compares deps with `Object.is`. For an array reference, `Object.is(liveRows, liveRows)` is always `true` if the array object identity doesn't change. So `useMemo` will return cached rows even after new log entries are `unshift`-ed. The operator looking at the Logs panel sees stale filtered rows until they change a filter.

**Practical impact:** after the initial `_seedLogBuffer()` seed, new SSE log entries push into `_logBuffer` and call `forceUpdate`, which re-renders `LogsTable`, but `useMemo` returns the cached filter output. The operator sees old filtered rows. The display only refreshes when a filter changes. In a live session watching logs stream in, this is a correctness bug — the log display does not update on new entries.

**Fix:** replace `liveRows` reference in the dep array with `liveRows.length` (a primitive) OR use a `_logSeq` counter that is incremented on each push and passed as a dep. The simplest fix: `,[lv,strat,q,liveRows.length]` — this correctly invalidates the memo on each new log push since `_ntForceUpdate` triggers a re-render and `liveRows.length` changes.

---

### I-4 — `NTStore.ticker` grows without bound under `quote_tick` SSE flood

**File:** `nt_data.js:2316-2319`

```js
var t = (window.NTStore.ticker || []).find(function (x) { return x.sym === sym; });
if (t) t.px = mid;
else window.NTStore.ticker.push({sym: sym, px: mid, dPct: 0});
```

New symbols are `push`-ed without a cap. The initial seed at `nt_data.js:1884` already slices to 16 symbols:
```js
window.NTStore.ticker = quotes.slice(0, 16).map(...);
```
But the SSE `quote_tick` handler at 2316-2319 appends any symbol not already in the array. If Binance pushes quotes for symbols not in the initial 16 (e.g., strategy instruments come and go), `ticker` grows beyond 16. Over an 8-hour session with multiple instrument changes: theoretically unbounded.

**Practical risk:** low, because the strategies have a fixed universe. But the cap is not enforced on the live-update path.

**Fix:** after the `else` branch, add `if (window.NTStore.ticker.length > 50) window.NTStore.ticker = window.NTStore.ticker.slice(0, 50);`

---

### I-5 — SSE flood drives `forceUpdate` at data-ingestion rate; no React 18 batching benefit

**File:** `nt_data.js` (all SSE handlers)

Every SSE event handler ends with:
```js
if (window._ntForceUpdate) window._ntForceUpdate();
```

`_ntForceUpdate` is:
```js
window._ntForceUpdate = () => _setTick(t => t + 1);
```

`_setTick` is React's `setState`. SSE handlers run as browser event callbacks, each in a separate micro-task. React 18 batches multiple `setState` calls within a single synchronous event handler, but each SSE `message` event fires independently — each is its own event loop tick. React 18's automatic batching covers multiple state updates within a single event callback, but not across separate event callbacks firing in sequence.

Under a high-frequency SSE flood (e.g., `upnl_tick` + `quote_tick` firing 10 times/second combined), this causes 10 separate React re-renders per second. React 18 will batch within a single event tick but each SSE event is a separate browser `message` event, so batching does not apply across them.

The full App tree re-renders on every `_setTick` increment. The tree is large (2700+ lines of JSX). The re-render cost per tick is non-trivial.

**Is this a crash risk?** No. **Is it a performance risk?** Yes, for high-frequency `quote_tick` or `upnl_tick` streams. The operator should ensure the backend throttles SSE event rate (the `upnl_stream_metrics` endpoint tracks `out_evt_s`). A rate of 1 evt/s is reasonable; 10+/s per topic over many strategies would cause perceptible UI lag.

**Fix:** debounce `_ntForceUpdate` with a 50-100ms trailing edge:
```js
var _forceUpdateTimer = null;
window._ntForceUpdate = function() {
  if (_forceUpdateTimer) return;
  _forceUpdateTimer = setTimeout(function() {
    _forceUpdateTimer = null;
    _setTick(function(t) { return t + 1; });
  }, 50);
};
```
This caps React re-renders at 20/s maximum regardless of SSE event rate, while still being reactive enough for operator UX.

---

### I-6 — Tab discard / resume: no Page Visibility API; data goes stale silently

**File:** `nt_data.js` (boot, no visibility handling)

The SPA does not use `document.addEventListener("visibilitychange", ...)` or `document.addEventListener("pageshow", ...)`. Browser tab discard (Chrome, Firefox after 30+ min of background) kills the SSE connection and suspends the `setInterval` timer.

When the operator returns to a discarded tab:
1. The browser reloads the page from cache (or from network if cache-miss).
2. `bootApp()` fires again, starting a fresh `fetchAllData` + `connectSSE`.
3. BUT: if the tab is NOT discarded — just backgrounded — the `setInterval` may not have run during suspension (browsers throttle timers in backgrounded tabs). The SSE connection drops (server-side timeout) and the `onerror` handler sets `NTData.sseConnected = false`. The next `setInterval` tick calls `fetchAllData` which refreshes data, but the SSE is not reconnected — `connectSSE()` is never called after boot.

**Consequence:** after a tab is backgrounded for 30+ minutes and the browser throttles or suspends timers, the operator returns to:
- SSE disconnected (no live updates)
- Data from the last successful `fetchAllData` — potentially hours stale
- No visual warning (the SSE dot shows stale, but `upnlStream.freshS` is only updated from SSE events, so it stays at the last-known value rather than advancing to show staleness)

**Fix:**
```js
document.addEventListener("visibilitychange", function () {
  if (document.visibilityState === "visible") {
    fetchAllData();
    if (!NTData.sseConnected) connectSSE();
  }
});
```
This ensures the data layer is refreshed and SSE is reconnected whenever the operator returns to the tab.

---

### I-7 — `AlertBanner` `useEffect` creates interval with stale `alerts.length` closure

**File:** `v3_app.jsx:295-299`

```jsx
useEffect(()=>{
  if (dismissed || !alerts.length) return;
  const id = setInterval(()=>setIdx(i=>(i+1)%alerts.length), 6000);
  return ()=>clearInterval(id);
},[dismissed, alerts.length]);
```

The dep array includes `alerts.length`. This means every time `NTStore.alerts` gains a new entry (C-1 above), the effect teardown runs (clears the interval) and re-runs (creates a new interval). This is functionally correct but wasteful — under the subscriber_stale flood scenario (one event every 2 s), the interval is torn down and re-created every 2 s.

Additionally: `alerts` is captured at render time as `const alerts = NTStore.alerts`. It is a direct reference to the mutable `NTStore.alerts` array. When `unshift` is called, the array length changes but the reference does not — however, `alerts.length` in the dep array is read at the time the effect compares deps (i.e., at render time), not inside the effect. So the behavior is: on every render where `alerts.length` increased, the old interval is cleared and a new one is created. The `setIdx(i=>(i+1)%alerts.length)` inside the interval callback captures `alerts.length` from the **closure at interval-creation time**, but it uses a functional update `i=>...%alerts.length`. `alerts.length` inside the callback is read from the closure — which is the `alerts` object reference, and since the array is mutated in place, `alerts.length` inside the running callback always reflects the **current** length. This is actually safe but subtle.

**Cleared with note:** no stale closure bug here, but the interval churn under C-1 conditions is a side-effect.

---

### I-8 — `_riskLimits` and `_riskRateUtil` dicts grow with every strategy registration and are never cleared

**File:** `nt_data.js:904-905`

```js
var _riskLimits   = {};   // sid → {...}
var _riskRateUtil = {};   // sid → {...}
```

These are populated on every `fetchAllData` from `/risk/max-notionals` and `/risk/rate-utilization`. If strategies are deregistered and re-registered under new IDs over time, old keys accumulate. For a 4-strategy fleet this is negligible. For a dynamic fleet with frequent restarts assigning new UUIDs, this could accumulate over days.

**Practical risk:** very low for the current 4-strategy fleet. Noted for completeness.

---

## 4. Minor Findings

### M-1 — `ConfirmDialog` `useEffect` dep misses `action.inputs` content changes

**File:** `v3_app.jsx:65-68`

```jsx
useEffect(()=>{
  if(!action) return;
  const o={}; (action.inputs||[]).forEach(inp=>{ o[inp.key]=inp.default; });
  setVals(o); setTyped("");
},[action]);
```

The dep is `[action]`. `action` is a new object on every `setPending(...)` call (object literal), so the reference changes and the effect re-runs correctly. No stale closure here.

**Cleared.**

---

### M-2 — Numeric `&&` guards in JSX

**File:** `v3_app.jsx` (multiple locations)

Search for `{condition && <Component>}` patterns. The visible patterns checked:
- `{dedupedFailedEntries.length > 0 && <>...</>}` — explicit comparison, safe.
- `{stratAlerts.length>0 && ...}` — explicit comparison, safe.
- `{alerts.length===0 && ...}` — explicit comparison, safe.
- `{!alerts.length && ...}` — `!0` is `true`, `!N` is `false` for any positive N. Safe.

No numeric `{n && <X/>}` patterns found in the audited sections that would render a `0` in the DOM.

**Cleared.**

---

### M-3 — `LogsTable` log lines: no `<pre>` wrapping; long messages may reflow

**File:** `v3_app.jsx:1843-1849`

```jsx
<div key={i} className="log-line">
  <span className="dim">{$fmt.time(r.t)}</span>
  <span className={"lv "+r.lv}>{r.lv.toUpperCase().padEnd(4)}</span>
  <span className="dim">{r.strat}</span>
  <span>{r.msg}</span>
</div>
```

`r.msg` is rendered in a `<span>` inside a `div`. The container at `v3_app.jsx:1842` has `overflow:"auto"` and `maxHeight:360`. Long messages (e.g., a 10 KB exception traceback in a single log line) will wrap within the container. This is better than clipping, but very long lines cause many DOM text nodes and may cause layout thrash.

**Recommendation:** add `white-space: pre-wrap; word-break: break-word;` to the `.log-line` class (or inline on the message span) to preserve newlines inside messages and prevent over-wide single lines from forcing horizontal scroll. The container's `overflow: auto` already provides horizontal scroll fallback.

---

### M-4 — `pctSmart` handles exponential-notation input correctly

**File:** `helpers.js:61-68`

```js
pctSmart(n) {
  if (!Number.isFinite(n)) return "—";
  if (n === 0) return "0.0%";
  const a = Math.abs(n);
  if (a >= 1)        return n.toFixed(1) + "%";
  if (a >= 0.01)     return n.toFixed(2) + "%";
  return (n < 0 ? "-" : "") + "<0.01%";
},
```

For `n = 2.015355259946302e-05` (a real `slice_pct` value): `a = 2.01e-05`, which is `< 0.01`, so it returns `"<0.01%"`. This is correct and safe — the exponential-notation edge case is handled by the magnitude comparison without any string parsing.

`usdSmart` similarly uses magnitude comparison on `Math.abs(n)` — safe for sub-cent values.

**Cleared.**

---

### M-5 — React key warnings in lists

**File:** `v3_app.jsx`

Keyed lists audited:
- `NTStore.strategies.map((s,i)=>...)` — some lists use `key={i}` (index-keyed). e.g., `v3_app.jsx:1843: key={i}` in `LogsTable`. Index keys cause incorrect reconciliation when rows are inserted at the head (which is the `unshift` pattern used). After a log push, React sees `key=0` pointing to a new row — it will diff the new key-0 against the old key-0's DOM, causing the wrong row's DOM to be updated. This manifests as brief visual flicker but not a data error.
  
- `NTStore.alerts.map((a,i)=>...)` at `v3_app.jsx:2309`: `key={i}` — same issue. When `unshift` adds a new alert at position 0, all existing alerts shift their indices by one. React re-renders all rows unnecessarily.

**Recommendation:** key alerts by `a.t` (timestamp) since alerts lack a stable `id` field: `key={a.t + a.title}`. Key log rows by `r._id` (PG row id, available from `_normalizeLogRow`): `key={r._id || i}`.

---

### M-6 — `ThemeMenu` and other popovers: `mousedown` cleanup is correct

**File:** `v3_app.jsx:336-340`, `v3_ext.jsx:11-15`, `v3_ext.jsx:129-132`

All three popover components follow the identical pattern:
```js
useEffect(()=>{
  const h = e => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
  document.addEventListener("mousedown", h);
  return ()=>document.removeEventListener("mousedown", h);
},[]);
```
Cleanup is correct. The return function removes exactly the same handler reference. Empty dep array is intentional — the handler identity is stable (closure captured at mount). `ref.current` is read inside the handler, not at registration time, so it always reflects the current DOM node.

**Cleared.**

---

### M-7 — `Clock` interval: correct cleanup, 1-second granularity

**File:** `v3_app.jsx:44`
```js
useEffect(()=>{const id=setInterval(()=>setT(Date.now()),1000);return()=>clearInterval(id);},[]);
```
Returns cleanup correctly. The `Clock` component is mounted in `Topbar` which stays mounted for the full session lifetime — no mount/unmount cycles. The interval runs throughout the session at 1/s, which is negligible.

**Cleared.**

---

### M-8 — `ErrorBoundary` recursion protection is adequate

**File:** `v3_app.jsx:2595-2608`

`componentDidCatch` wraps the entire body in `try { ... } catch(_){}`. If `NTStore.alerts.unshift` throws (e.g., NTStore is null), the outer `try` catches it and `this.setState({ info })` still runs — the boundary enters its fallback UI without recursion. The `NTBus.forceUpdate()` call is also inside the try block.

The fallback UI contains a `<button onClick={()=>this._retry()}>`. `_retry()` calls `setState({ hasError:false })`, causing a re-render of the children. If the children throw again, `getDerivedStateFromError` fires again and `componentDidCatch` fires again — this is the normal React error boundary retry loop, not infinite recursion. React will not recurse more than one level.

**Cleared.** The only risk is if clicking "Retry" repeatedly against a permanently broken subtree floods `NTStore.alerts` via `componentDidCatch`. Each retry → throw → `componentDidCatch` → `NTStore.alerts.unshift`. Bounded by C-1's cap fix.

---

### M-9 — Theme persistence on corrupt localStorage

**File:** `v3_app.jsx:2645-2650`
```js
const [theme,setTheme] = useState(()=>{
  const stored = localStorage.getItem("v3.theme") || "paper-dark";
  return THEMES_VALID.has(stored) ? stored : "paper-dark";
});
```

If `localStorage.getItem("v3.theme")` returns a corrupt/unexpected string, `THEMES_VALID.has(corrupt)` is `false` and the default `"paper-dark"` is used. The read is not wrapped in try/catch, but `localStorage.getItem` does not throw on valid string values (it only throws on quota exceeded or in private-mode restrictions). The `THEMES_VALID.has("")` guard handles the empty-string case.

**Cleared.**

---

### M-10 — `_forceUpdate` null-cleanup on App unmount creates a gap

**File:** `v3_app.jsx:2665-2669`

```js
useEffect(()=>{
  window._ntForceUpdate = () => _setTick(t => t + 1);
  window.__nuiReactRendered = true;
  return () => { if (window._ntForceUpdate) window._ntForceUpdate = null; };
},[]);
```

If `App` unmounts (e.g., React DevTools unmounts it, or a hot-reload in development), `_ntForceUpdate` is set to null. SSE handlers and the `setInterval` callback that call `if (window._ntForceUpdate) window._ntForceUpdate()` will silently skip the update — no crash, but data will be silently stale until `App` remounts and re-registers the hook.

In production this is a non-issue since `App` is never unmounted. In development, it can cause confusion.

**Cleared for production.**

---

## 5. Cleared Concerns

| # | Concern | Finding |
|---|---|---|
| Q1 | `_logBuffer` cap | **Enforced.** `nt_data.js:2551` sets `.length = 200` after every `unshift`. |
| Q1 | `_fundingRates` cap | **Enforced.** `nt_data.js:2389` sets `.length = 100`. |
| Q1 | `_reconAlerts` cap | **Enforced.** `nt_data.js:2422` sets `.length = 100`. |
| Q1 | `NTStore.audit` growth | **Not a leak.** Each `fetchAllData` overwrites `NTStore.audit` with `_transformAudit(d)` where `d` comes from `/api/v1/audit?limit=100` — a bounded response. |
| Q2 | SSE listener duplication on `connectSSE` re-call | **Cleared.** Each call creates a fresh `EventSource` object; old listeners go with the old object. |
| Q2 | `useEffect` mousedown cleanup | **Cleared.** All three popover components (ThemeMenu, SystemStatus, CompStatesChips) have correct `removeEventListener` in the effect return. |
| Q2 | No `ResizeObserver` or `IntersectionObserver` | **None found** in any of the audited files. No observer leaks possible. |
| Q3 | `App` `useEffect([], [])` stale `_setTick` closure | **Cleared.** `_setTick` is a stable React `setState` dispatcher — its identity does not change across renders. The closure captures a stable reference. |
| Q3 | `ConfirmDialog` effect dep | **Cleared.** `action` reference changes on every `setPending(...)` call. |
| Q6 | `_setTick(t => t + 1)` deduplication | React does not deduplicate increments — each call schedules a re-render. But the functional updater form `t => t + 1` is correct and does not cause stale state issues. |
| Q7 | ErrorBoundary recursion | **Cleared.** Full try/catch in `componentDidCatch`. Retry loop is bounded by React's own error handling. |
| Q9 | `v3.theme` corrupt value | **Cleared.** `THEMES_VALID.has()` guard + `"paper-dark"` default. |
| Q11 | `pctSmart` with exponential notation | **Cleared.** Magnitude comparison handles sub-1e-4 values correctly. |
| Q12 | `_deriveCode` + `_ensureUniqueCodes` for key uniqueness | **Adequate.** INT-020 enforces unique codes; strategies map to stable codes during a session. |
| Q13 | Numeric `&&` guard rendering `0` | **None found** in audited sections. All guards use explicit comparisons. |
| Q15 | `apiFetch` retry strategy | **Single retry on 401 via `_refreshTokenOnce` singleton.** Other failures are surfaced to the caller. Acceptable. |
| Q17 | Theme persistence | **Cleared.** THEMES_VALID guard with "paper-dark" fallback. |

---

## 6. Summary Risk Table

| ID | Description | Severity | File:line | Fix effort |
|---|---|---|---|---|
| C-1 | `NTStore.alerts` grows forever; 5 SSE handlers + ErrorBoundary, no cap | Critical | `nt_data.js:2457-2519`, `v3_app.jsx:2599` | 1h |
| C-2 | 8 `NTData._*` arrays have no length cap | Critical | `nt_data.js:2399-2537` | 1h |
| C-3 | `setInterval` handle not stored; double intervals on re-login | Critical | `nt_data.js:2596` | 30 min |
| I-1 | `v3.notif.read` grows unbounded in localStorage | Important | `v3_app.jsx:2660` | 30 min |
| I-3 | `LogsTable` `useMemo` does not invalidate on `_logBuffer` mutation | Important | `v3_app.jsx:1830` | 15 min |
| I-4 | `NTStore.ticker` grows past initial 16 symbols with no cap | Important | `nt_data.js:2318` | 15 min |
| I-5 | SSE flood drives one React re-render per event; no debounce | Important | `nt_data.js` (all handlers) | 1h |
| I-6 | No Page Visibility API; stale data after tab backgrounded 30+ min | Important | `nt_data.js:2592` | 1h |
| M-3 | Log lines: no `pre-wrap` CSS; long messages cause layout issues | Minor | `v3_app.jsx:1843` | 15 min |
| M-5 | `key={i}` in alerts and log lists; `unshift` invalidates all keys | Minor | `v3_app.jsx:2309,1843` | 30 min |

---

## 7. Recommended INT Items

**Priority 1 (before next 8-hour live session):**
- **INT-NUI-C1:** Cap `NTStore.alerts` at 50 in all five SSE handlers and in `ErrorBoundary`. Add `.slice(0, 50)` in `NotifDrawer` render.
- **INT-NUI-C2:** Add `if (arr.length > 200) arr.length = 200` after every `unshift` in the eight uncapped `NTData._*` arrays.
- **INT-NUI-C3:** Store `setInterval` return value; clear before re-spawning in `bootApp`.
- **INT-NUI-I6:** Add `visibilitychange` handler to reconnect SSE and trigger `fetchAllData` on tab resume.

**Priority 2 (within one week):**
- **INT-NUI-I3:** Fix `LogsTable` `useMemo` dep to use `liveRows.length` instead of `liveRows` reference.
- **INT-NUI-I5:** Debounce `_ntForceUpdate` to a 50ms trailing edge.
- **INT-NUI-I4:** Cap `NTStore.ticker` at 50 in the `quote_tick` SSE handler.
- **INT-NUI-M5:** Key alerts by `a.t+a.title` and log rows by `r._id||i`.

**Priority 3 (cosmetic / maintenance):**
- **INT-NUI-M3:** Add `white-space: pre-wrap` to log message rendering.
- **INT-NUI-I1:** Trim `v3.notif.read` Set to most recent 200 IDs in `markRead`.
