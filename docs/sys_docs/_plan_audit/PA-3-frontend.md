# PA-3 — Frontend JS Layer Adversarial Audit
**Plan:** `/home/neelesh/NT-V3/docs/sys_docs/NUI_WAVE5_IMPL_PLAN.md`
**Auditor:** adversarial pass, 2026-05-09
**Files read:** `nt_data.js` (2614 lines), `v3_app.jsx` (2724+ lines)

---

## DP-02 — Kill-switch Halt/Flat picker dialog
**Verdict:** DRIFT + GAP

**Root cause check:**
- `nt_data.js:1105-1116` (`killSwitch`) confirmed at exact lines: fan-out `Promise.all` to `/api/v1/risk/set-state` per strategy, no mode choice. `killSwitchFlat` confirmed at lines 1146-1158 — already exists as a separate function.
- `v3_app.jsx:2672-2674`: the `useEffect` that only ever calls `setKillArmed(true)` — confirmed at exact lines. Never resets to `false`.
- However, the actual kill-switch UI is *not* a simple confirm button. Lines 2682-2703 show `handleKill()` and `handleFlat()` already implement a two-step `ConfirmDialog` via `setPending(...)`. The current code already separates Halt (`handleKill`) from Halt+Flat (`handleFlat`) as two distinct button actions in the topbar. The plan's characterisation that "the current UI provides no such option" is partially incorrect — there are already *two separate* kill buttons in the UI (`onKill`/`onFlat` props at line 2711). What is missing is the *picker modal*; the two actions are already separately wired.

**Fix check:**
- The plan proposes a new picker modal replacing what it assumes is a single confirm button. The proposed JSX is technically valid.
- Critical gap: the plan's fix calls `NTBus.killSwitch()` and `NTBus.killSwitchFlat()` — but `NTBus.killSwitch()` at line 1105 only sends HALT (no flat), and `killSwitchFlat` at line 1146 sends flat+HALT. This pairing is correct for the picker UI. However, `NTBus.killSwitch()` is deprecated by DP-14 (new atomic endpoint). The plan says "No changes to these functions needed for this decision point" but DP-14 replaces `killSwitch()` body — these two DPs must land together or DP-02's Confirm path will call the old fan-out until DP-14 lands. The plan marks DP-02 as having no dependencies on DP-14, but DP-14 marks DP-02 as "compatible as-is." This is correct for ordering but the plan should note that DP-14 affects the DP-02 code path.
- The `killMode` state variable is not shown as initialized (`useState("halt")` instruction is present in text but the plan says "Add `const [killMode, setKillMode] = useState("halt");` to component state" without specifying exactly where in the ~300-line component function. The plan's existing `handleFlat()` at line 2692 already does the Halt+Flat confirmation flow, making the picker partially redundant — DP-02's picker would coexist with `handleFlat()`.

**Issues:**
1. **Line accuracy drift**: Plan claims the UI has "no such option" for halt vs halt+flat — but `handleKill` and `handleFlat` are already separate. The picker modal is new but it replaces a two-button design, not a single-button design. The plan's risk description is partially stale.
2. **Missing dependency**: DP-02 Confirm button calls `NTBus.killSwitch()` which DP-14 replaces — if DP-14 lands after DP-02, the picker correctly calls the old function temporarily. This is acceptable but undocumented.
3. **No `killMode` insertion point given**: plan says to add `useState("halt")` but doesn't specify the line; the component state declarations start around line 2615. Minor but a build-pass risk.

---

## DP-05 — Freshness indicator hides dead pipeline on clock skew
**Verdict:** CONFIRMED

**Root cause check:**
`nt_data.js:702` reads exactly:
```javascript
var staleSecs = lastPriceMs != null ? Math.max(0, (Date.now() - lastPriceMs) / 1000) : null;
```
This matches the plan verbatim. The issue is real: negative age → `Math.max(0, negative)` = 0 → green dot even when feed is dead.

**Fix check:**
The proposed two-line replacement is technically correct:
```javascript
var ageSecs   = lastPriceMs != null ? (Date.now() - lastPriceMs) / 1000 : null;
var staleSecs = (ageSecs == null || ageSecs < -5) ? null : Math.max(0, ageSecs);
```
Logic: `ageSecs < -5` means timestamp is >5s in the future → null (grey). `ageSecs` between -5 and 0 → clamped to 0 (green, within tolerance). Positive → actual staleness. Correct.

**Issues:** None. The fix is minimal, correct, and self-contained at the exact cited line.

---

## DP-07 — aggPnlToday / aggPnl7d headline KPIs always $0
**Verdict:** CONFIRMED + GAP

**Root cause check:**
`nt_data.js:1521-1524` confirmed:
```javascript
window.NTStore.summary = {
  aggEquity:    aggEq,
  aggPnlToday:  0,
  aggPnl7d:     0,
  aggOpenPos:   positions.length,
};
```
Hardcoded zeros confirmed. Per-strategy `/profit` fetches at lines 1923-1937 populate `s.pnlToday` and `s.pnl7d` — but the summary is never recomputed after these settle.

**Fix check:**
The fix appends aggregation to the `.then()` after `Promise.allSettled(perStratJobs)` at line 2110. The code correctly sums `.pnlToday` and `.pnl7d` across `NTStore.strategies`. The logic is sound.

**Issues:**
1. **Dependency order bug in the plan itself**: The plan says "DP-08 must land first or simultaneously" because DP-08 adds the `s.sharpe`/`s.mdd`/`s.calmar` reads to the `/profit` `.then()` handler. But looking at the actual code (lines 1929-1935), `s.pnlToday` and `s.pnl7d` are already populated by the existing `/profit` handler — the plan's claim that "DP-08 ensures s.pnlToday is actually populated" is **incorrect**. `s.pnlToday` / `s.pnl7d` are already written at lines 1929 and 1932. DP-07 does NOT depend on DP-08 for the PnL fields. The Sharpe/Calmar fields are separate and belong only to DP-08.
2. This is a plan-level documentation error but does not affect the fix code itself. The fix for DP-07 is complete and correct independently.

---

## DP-11 — V1.2 fills resolver ordering
**Verdict:** CONFIRMED (deferred correctly) + DRIFT (code already partially fixed)

**Root cause check:**
The plan states this "self-heals on V1 decommission" and requires no code change. Examination of `nt_data.js:1724-1740` shows the resolver `hints` array already has V1.2-bidir entries ordered *before* the catch-all V1 entry:
```javascript
{frag: "visiondonchianv1bidir", contains: "v12_bidir"},  // line 1728
{frag: "visiondonchianv12bidir", contains: "v12_bidir"}, // line 1729
{frag: "visiondonchianv1",  contains: "s1_vd"},          // line 1730
```
This ordering (`v1bidir` before `v1`) means `visiondonchianv1bidir` matches *before* the `visiondonchianv1` catch-all — which is the correct fix. The ordering problem described in the plan may already have been resolved in a prior Wave.

**Fix check:**
The plan says "no code change needed" — confirmed; the code already has the correct ordering. The deferred status is appropriate, but the plan's root cause description ("V1.2 fills attributed to V1 via the `visiondonchianv1` catch-all") is now STALE. The catch-all is already guarded by the bidir-specific entries above it. The real residual risk is only if `s1_vd` (V1) is still live alongside V1.2, causing the `s1_vd` hint to match both — but this is the `contains: "s1_vd"` heuristic which matches `s1_vd_v12_bidir_binance_nt` also. The fix is correct direction: ordering already guards this.

**Issues:**
1. **Root cause is STALE**: The ordering fix appears to already be in the codebase at lines 1728-1730. The plan describes a bug that may no longer exist. The deferred status is still appropriate but for the wrong reason.

---

## DP-12 — Capital utilization panels always show $0
**Verdict:** CONFIRMED

**Root cause check:**
`nt_data.js:1573` confirmed:
```javascript
var rows = (d && d.limits) || (Array.isArray(d) ? d : []);
```
`nt_data.js:1586` confirmed:
```javascript
var rows = (d && d.utilization) || (Array.isArray(d) ? d : []);
```
Both lines match the plan exactly. Backend returns `{"strategies": [...]}` but frontend reads `d.limits` / `d.utilization` — both `undefined`, both fallbacks also fail (object, not array). Capital data is silently discarded.

**Fix check:**
The proposed fix adds `d.strategies` as fallback:
```javascript
var rows = (d && (d.limits || d.strategies)) || (Array.isArray(d) ? d : []);
```
This is correct. The `d.limits || d.strategies` pattern is backward-compatible. The fix resolves the bug exactly as described.

**Issues:** None. Minimal two-line fix, both lines confirmed at exact plan-cited locations.

---

## DP-15 — setInterval handle leak on re-login
**Verdict:** CONFIRMED

**Root cause check:**
`nt_data.js:2596` confirmed:
```javascript
setInterval(fetchAllData, 30000);
```
Return value discarded, no `clearInterval` call exists anywhere in the file. Every `bootApp()` call (fired on login) creates a new timer without clearing the old one. Root cause is exactly as described.

**Fix check:**
The plan proposes:
```javascript
if (NTData._fetchTimer) clearInterval(NTData._fetchTimer);
NTData._fetchTimer = setInterval(fetchAllData, 30000);
```
Plus `NTData._fetchTimer = null;` in the NTData defaults.

This is correct and sufficient. Note: the plan's DP-21 section also includes these lines in its `bootApp()` rewrite — both DPs touch the same function. The plan correctly notes "implement DP-15 and DP-21 together in one edit."

**Issues:**
1. **NTData defaults**: The plan says add `NTData._fetchTimer = null;` to `NTData` defaults (object literal at lines 1023-1059). This is technically correct, but `_fetchTimer` is not needed in the NTData literal if it's assigned before use in `bootApp()`. The guard `if (NTData._fetchTimer) clearInterval(...)` already handles `undefined` correctly (falsy). Minor style issue, not a bug.

---

## DP-16 — LogsTable useMemo ref-stable freeze
**Verdict:** CONFIRMED

**Root cause check:**
`nt_data.js:2549-2551` confirmed:
```javascript
NTData._logBuffer = NTData._logBuffer || [];
NTData._logBuffer.unshift(_normalizeLogRow(d));
if (NTData._logBuffer.length > 200) NTData._logBuffer.length = 200;
```
Array reference never changes after first assignment. `v3_app.jsx:1829-1830` confirmed:
```javascript
const liveRows = NTData._logBuffer || [];
const rows = useMemo(()=>liveRows.filter(...),[lv,strat,q,liveRows]);
```
`liveRows` is the same object reference on every render → `useMemo` never invalidates → rows frozen. Root cause confirmed at exact cited lines.

**Fix check:**
The proposed fix replaces the 3-line mutation with:
```javascript
var row = _normalizeLogRow(d);
if (row) {
  var buf = NTData._logBuffer || [];
  NTData._logBuffer = [row].concat(buf.length >= 200 ? buf.slice(0, 199) : buf);
}
```
This creates a new array reference on every push → `useMemo` invalidates. Correct.

The adversarial audit checklist in the plan is thorough and each point is valid. The `_seedLogBuffer` function at line 2581 already replaces the reference (`NTData._logBuffer = rows.map(...)`) — compatible with the fix.

One additional note: `_normalizeLogRow` could theoretically return a falsy value (null/undefined). The `if (row)` guard handles this correctly — no push on null row, buffer unchanged. However, `NTData._logBuffer` was previously always mutated (even with `_normalizeLogRow(d)` returning null, `unshift(null)` would push null into the array). The fix's `if (row)` guard changes this behavior: null rows are silently dropped rather than inserted as null elements. This is an improvement, not a regression.

**Issues:** None. Fix is correct and complete.

---

## DP-17 — killArmed never reset after success
**Verdict:** CONFIRMED

**Root cause check:**
`v3_app.jsx:2672-2674` confirmed:
```javascript
useEffect(()=>{
  if (window.NTStore && NTStore.manager && NTStore.manager.killSwitch) setKillArmed(true);
},[_tick]);
```
One-way sync: only ever sets `true`. No `else setKillArmed(false)` branch. State can never go `true → false` via backend sync.

**Fix check:**
```javascript
useEffect(()=>{
  if (window.NTStore && NTStore.manager) setKillArmed(!!NTStore.manager.killSwitch);
},[_tick]);
```
Two-way mirror: unconditionally mirrors the backend boolean. This is correct.

**Issues:**
1. **Interaction with DP-02**: DP-02's Cancel and Confirm buttons both call `setKillArmed(false)` directly. With DP-17's fix, the next `_tick` will re-sync from backend. If `NTStore.manager.killSwitch` is still `true` on the backend (e.g., kill was confirmed, backend state not yet cleared), the next tick fires `setKillArmed(true)` again, re-arming the banner. This is correct behavior (the backend *is* halted), but the plan's DP-02 test step 5 ("Trigger kill-switch → Confirm → trigger again → picker shows again") only works correctly if the backend clears `killSwitch` between actions. This is an integration concern, not a bug in the fix itself.
2. The `_tick` increment is debounced in DP-31 — the sync fires within 50ms + polling latency. Acceptable.

---

## DP-20 — Unbounded NTData._* arrays crash browser on long uptime
**Verdict:** CONFIRMED + GAP

**Root cause check:**
Lines 2399, 2410, 2413, 2430, 2447, 2450, 2458, 2472, 2487, 2502, 2514, 2525, 2528, 2531, 2534, 2537 all confirmed as uncapped `.unshift()` calls. The plan claims "11 arrays" but counting the actual uncapped arrays:
- `_componentAlerts` (2399)
- `_instrumentAlerts` (2410, 2413 — same array, two handlers)
- `_reconOrderEvents` (2430)
- `_queueAlerts` (2447)
- `_posCheckDisc` (2450)
- `NTStore.alerts` (2458, 2472, 2487, 2502, 2514 — five handlers, one array)
- `_heartbeatStale` (2525)
- `_heartbeatRecovered` (2528)
- `_cacheIntegrityFails` (2531)
- `_signalEvents` (2534)
- `_externalOrders` (2537)

That is 11 distinct arrays (counting `_instrumentAlerts` once and `NTStore.alerts` once), across 16 `.unshift()` call sites. The plan lists 15 cap lines to add (some arrays appear in multiple handlers). Count matches.

The plan's claim that `_reconAlerts` and `_fundingRates` are already capped is confirmed: line 2422 (`_reconAlerts`, cap 100) and line 2389 (`_fundingRates`, cap 100).

**Fix check:**
The plan uses the `arr.length = N` truncation pattern (in-place). This is correct for single-threaded JavaScript. The cap values (20 for operational arrays, 100 for `NTStore.alerts`) are reasonable.

**Issues:**
1. **GAP — `_logBuffer` already has a cap at line 2551 but the fix for DP-16 changes its pattern to a new-reference approach**. If DP-20 and DP-16 are implemented in the same pass, the `_logBuffer` handler at lines 2549-2551 is entirely replaced by DP-16's fix. There is no conflict here but the auditor notes that DP-20 must NOT add a `length = 200` line to `_logBuffer` — it's handled by DP-16's `buf.slice(0,199)` pattern instead. The plan correctly excludes `_logBuffer` from DP-20's list.
2. **GAP — plan counts are slightly off**: The plan header says "Seven SSE event handlers" but then lists caps for 15 distinct call sites across 11 arrays. The "seven" figure in the Risk description is understated. No impact on implementation.
3. **GAP — `NTStore.alerts` initial value**: `NTStore.alerts` is initialized as `[]` at file line ~58 (in the initial `window.NTStore = {...}` object). The SSE handlers reference it as `window.NTStore.alerts || (window.NTStore.alerts = [])`. After the fix, the cap fires on each of the 5 handler paths independently. This is correct — each handler adds one item, then caps at 100. No issue.

---

## DP-21 — No visibilitychange handler: stale dashboard on tab resume
**Verdict:** CONFIRMED

**Root cause check:**
`nt_data.js:2592-2598` confirmed: `bootApp()` has no `document.addEventListener("visibilitychange", ...)`. The `_sseSource.onerror` at line 2252 sets `NTData.sseConnected = false` but performs no reconnection. `connectSSE()` at line 2244 is only called from `bootApp()`. Root cause confirmed exactly as described.

**Fix check:**
The plan's proposed `bootApp()` rewrite:
```javascript
function bootApp() {
  fetchAllData().then(function () {
    connectSSE();
    _seedLogBuffer();
    if (NTData._fetchTimer) clearInterval(NTData._fetchTimer);
    NTData._fetchTimer = setInterval(fetchAllData, 30000);
  });
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState !== "visible") return;
    if (!_sseSource || _sseSource.readyState !== 1) connectSSE();
    fetchAllData();
  });
}
```

This is correct. `_sseSource.readyState !== 1` (not OPEN = 1) correctly detects CLOSED (2) or CONNECTING (0).

**Issues:**
1. **GAP — listener accumulates on multiple logins**: `document.addEventListener("visibilitychange", ...)` is called inside `bootApp()`. Since `bootApp()` fires on every login, each login adds another `visibilitychange` listener. On second login: two handlers fire, double-fetching on tab resume. This is the same pattern as the `setInterval` leak that DP-15 fixes. The plan does not address this. The fix should use `document.removeEventListener` before adding, or move the `visibilitychange` registration outside `bootApp()` (e.g., at module init time, once). This is a **real bug introduced by the proposed fix**.
2. The plan correctly folds DP-15's `clearInterval` fix into this same `bootApp()` rewrite.

---

## DP-31 — _ntForceUpdate missing debounce causes render burst
**Verdict:** CONFIRMED

**Root cause check:**
`v3_app.jsx:2665-2669` confirmed:
```javascript
useEffect(()=>{
  window._ntForceUpdate = () => _setTick(t => t + 1);
  window.__nuiReactRendered = true;
  return () => { if (window._ntForceUpdate) window._ntForceUpdate = null; };
},[]);
```
Unbounded direct setter, no rate limiting. Each SSE handler call produces a full render pass. Root cause confirmed at exact lines.

**Fix check:**
The proposed 50ms trailing-edge debounce is technically correct:
```javascript
useEffect(()=>{
  var _dbt = null;
  window._ntForceUpdate = function() {
    if (_dbt) clearTimeout(_dbt);
    _dbt = setTimeout(function() { _dbt = null; _setTick(function(t){ return t + 1; }); }, 50);
  };
  window.__nuiReactRendered = true;
  return function() {
    if (_dbt) clearTimeout(_dbt);
    if (window._ntForceUpdate) window._ntForceUpdate = null;
  };
}, []);
```

The closure captures `_dbt` correctly. Cleanup cancels any pending timer on unmount.

**Issues:**
1. **GAP — `NTBus.forceUpdate` bypass**: `nt_data.js:1084` defines `NTBus.forceUpdate = function () { if (window._ntForceUpdate) window._ntForceUpdate(); }`. This will correctly go through the debounced path after the fix — no bypass.
2. **GAP — `_seedLogBuffer` at line 2582 calls `window._ntForceUpdate()` directly**: After DP-31, this call is also debounced. Since `_seedLogBuffer` is called once at boot, this is fine.
3. **50ms trailing-edge caveat**: For the kill-switch confirmation flow (operator clicks Kill → expects immediate UI feedback), a 50ms debounce on the force-update is imperceptible. However, if a burst of 10 SSE events arrives with the last one at t=0ms and debounce fires at t=50ms, the UI reflects all 10 events in a single render. This is the intended behavior.

---

## DP-32 — SSE handlers call fetchAllData() instead of per-event slice refresh
**Verdict:** CONFIRMED + GAP

**Root cause check:**
`nt_data.js:2335-2341` confirmed:
```javascript
_sseSource.addEventListener("order_event",       function () { fetchAllData(); });
_sseSource.addEventListener("position_changed",  function () { fetchAllData(); });
_sseSource.addEventListener("position_adjusted", function () { fetchAllData(); });
_sseSource.addEventListener("trade_update",      function () { fetchAllData(); });
_sseSource.addEventListener("trade_entry",       function () { fetchAllData(); });
_sseSource.addEventListener("trade_exit",        function () { fetchAllData(); });
_sseSource.addEventListener("equity_update",     function () { fetchAllData(); });
```
`nt_data.js:2373-2374` confirmed:
```javascript
_sseSource.addEventListener("kill_switch_ack",  function () { fetchAllData(); });
_sseSource.addEventListener("force_exit_ack",   function () { fetchAllData(); });
```
All 9 calls confirmed at exact cited lines. Root cause is real.

**Fix check:**
The proposed slice helpers `_fetchPortfolioSlice()` and `_fetchRiskSlice()` are correct. They call only `/portfolio` or the risk pair, not the full 12-endpoint suite.

**Issues:**
1. **GAP — `reconciliation_log` at line 2417 also calls `fetchAllData()`**: 
   ```javascript
   _sseSource.addEventListener("reconciliation_log", function () { fetchAllData(); });
   ```
   This is a 10th `fetchAllData()` call in an SSE handler — not listed in the plan's fix. The plan says "Nine SSE handlers" but there are at least 10. This handler should also be converted (likely to `_fetchPortfolioSlice()` or just `_ntForceUpdate()`).
2. **GAP — `venue_positions_snapshot` at line 2569 calls `fetchAllData()`**:
   ```javascript
   _sseSource.addEventListener("venue_positions_snapshot", function () { fetchAllData(); });
   ```
   This is an 11th uncovered call. A venue positions snapshot legitimately warrants a full portfolio refresh (positions may have changed outside normal trade flow), so this one *could* be intentional — but the plan doesn't acknowledge it.
3. **GAP — `_fetchPortfolioSlice` is called then `.then(function(){ if(window._ntForceUpdate)... })` in the fix**: This double-fires `_ntForceUpdate` — once from `_applyPortfolio`'s internal call (if any) and once from the SSE handler's `.then()`. Reading `_applyPortfolio` (it does not call `_ntForceUpdate` internally), so the single call in the `.then()` is correct and non-duplicated.
4. **GAP — `equity_update` handler change**: The plan changes `equity_update` from `fetchAllData()` to `if(window._ntForceUpdate) window._ntForceUpdate()` (no fetch). This is based on "the portfolio response already includes equity data." However, the portfolio endpoint does not return per-strategy equity snapshots (equity curves are a separate `/equity` endpoint). The `_applyPortfolio` function at lines 1519-1526 does compute `aggEquity` from `s.equity` scalars, but raw equity curve data lives in `NTStore.equity[sid]` / `NTStore.equityRaw[sid]` — not refreshed by the portfolio slice. This is acceptable if `equity_update` only signals that a new equity data point is available (which the next 30s cycle will pick up), but the plan should acknowledge this limitation.

---

## DP-33 — NTBus/NTStore/NTData exposed as enumerable window globals
**Verdict:** CONFIRMED + FIX-BUG

**Root cause check:**
- `nt_data.js:46`: `window.NTStore = {...}` — top-level, outside IIFE, writable enumerable global. Confirmed.
- `nt_data.js:1023`: `window.NTData = {...}` — inside IIFE. Confirmed.
- `nt_data.js:1081`: `window.NTBus = {...}` — inside IIFE. Confirmed.
- `v3_app.jsx:2666`: `window._ntForceUpdate = () => _setTick(...)` — writable enumerable global. Confirmed.

Note: there is also `window.NTBus = window.NTBus || {}` at line 2587 (a guard stash before the real assignment at 1081 — this is a quirk of the IIFE structure). The plan doesn't mention this second assignment at line 2587, but it's just a no-op guard that preserves the already-assigned object.

**Fix check:**
```javascript
Object.defineProperty(window, '__NUI', {
  value: { store: NTStore, data: NTData, bus: NTBus, _forceUpdate: null },
  writable: false,
  enumerable: false,
  configurable: false,
});
window.NTStore = window.__NUI.store;   // shim
window.NTData  = window.__NUI.data;    // shim
window.NTBus   = window.__NUI.bus;     // shim
```

**Issues:**
1. **FIX-BUG — `window.NTStore` is assigned OUTSIDE the IIFE (line 46)**: The proposed fix places the `Object.defineProperty` block "inside the IIFE, after both objects are constructed." But `NTStore` is constructed at line 46, *before* the IIFE that constructs `NTData` and `NTBus`. The `__NUI` namespace must be created after all three are constructed. If the `defineProperty` block is placed inside the IIFE, `NTStore` is already a bare enumerable global at that point (from line 46). The shim `window.NTStore = window.__NUI.store` re-assigns it, but `NTStore` was already enumerable from line 46. To fully hide it, the code needs to either: (a) move `NTStore` construction inside the IIFE, or (b) use `Object.defineProperty(window, 'NTStore', {enumerable: false, ...})` for the shim instead of a plain assignment. The plan's shim `window.NTStore = window.__NUI.store` is a plain `=` assignment which does NOT change enumerability — `NTStore` remains discoverable via `Object.keys(window)`. This is a partial security fix only.
2. **FIX-BUG — `__NUI._forceUpdate` is `null` at defineProperty time**: The `__NUI` object is constructed with `_forceUpdate: null` before React mounts. React's `useEffect` later assigns it. Since `writable: false` applies to the `__NUI` property *on window* (not to the `__NUI` object's own properties), setting `window.__NUI._forceUpdate = fn` is still possible (it mutates the object, not the window property). This is correct behavior but should be stated explicitly. The plan says "the cleanup properly cancels..." — this is correct.
3. **GAP — `window.NTBus = window.NTBus || {}` at line 2587**: This re-assigns `window.NTBus` *after* the `__NUI` shim is set. If the IIFE executes `window.NTBus = window.__NUI.bus` in the `__NUI` block, and then later line 2587 fires `window.NTBus = window.NTBus || {}`, it will re-assign `window.NTBus` to itself (the `|| {}` branch is not taken since it's already truthy). No-op, but it adds a confusing double-assignment. Should be removed in Phase 1.
4. The Phase 2 steps are correctly documented. The plan's verification snippet is accurate (`Object.keys(window).filter(k => k.startsWith('NT'))` will still show the three shims).
