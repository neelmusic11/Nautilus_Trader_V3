# NT-V3 Integration Checklist

Generated: 2026-04-25
Last updated: 2026-04-25 (4 initial INT items filed from operator policy decisions)

## Operator Policy (binding for every item)

1. **No mocks anywhere** — all UI data from live backend; loading/empty/error states only.
2. **`tweaks-panel.jsx` is permanently out of scope** — design-only feature, never ported.
3. Operating standards #1–14 apply to every item without exception.

## Summary

| Category | Total | Done | Remaining |
|---|---|---|---|
| Mock replacements (Section A) | 7 | 0 | 7 |
| Broken connections (Section B) | 1 | 0 | 1 |
| Unwired actions (Section C) | 0 | 0 | 0 |
| Missing endpoints (Section D) | 0 | 0 | 0 |
| Shape mismatches (Section F) | 0 | 0 | 0 |
| SSE handler gaps (Section G) | 0 | 0 | 0 |
| Error/empty states (Section H) | 0 | 0 | 0 |
| New UI components (Section I) | 0 | 0 | 0 |
| Cleanup (Section J) | 3 | 0 | 3 |
| **Total** | **11** | **0** | **11** |

## Verified Healthy (no INT items needed)

- **REST coverage:** 36/36 endpoints called by `nt_data.js` exist in `manager.py`
- **SSE coverage:** 38/38 event types broadcast by backend are subscribed by UI
- **JSX `mock|fake|sample` grep on identifiers:** 0 matches in `v3_app.jsx` + `v3_ext.jsx` (fake CONTENT discovered by full read — see Section A INT-006/007/008/009/010)
- **`nt_data.js` adapter:** Mock-free thin RPC + SSE adapter; explicit anti-mock policy comments
- **Auth fully integrated:** login → cookie + Bearer + CSRF + auto-relogin on 401
- **Empty states:** Most tables have proper "No X" rows; `Spark` returns null on empty; `StrategyPage` shows "Loading strategies…" when sid not yet found
- **Action dispatcher:** `_dispatchAction` (v3_app.jsx:1873-2057) maps confirm-dialog actions to NTBus calls — comprehensive coverage with honest "Not yet wired" fallback toast

_(Sections A, J seeded from operator policy. More items added during Step 1B–1D after JSX + nt_data.js read.)_

_Populated during Step 1D (after discovery). Each item is written completely before the next is added._

## Section A — Mock Data Replacements (P0/P1)

_Targets: any inline hardcoded values / mock fallbacks inside `nt_data.js` and the impl `.jsx` files. (The standalone `mock.js`/`mock_ext.js` files themselves are removed via Section J INT-001.)_

- [x] **INT-006** `Replace-Mock` — **Delete `LOG_LINES` synthetic log generator (v3_app.jsx:1376-1406); V3 log path is verified live, just remove the fallback**
      Priority:    P0
      Type:        Replace-Mock
      Effort:      S

      Backend verification (2026-04-25 — see OPEN_QUESTIONS.md OQ-7):
        ✅ `nui_logs` is a live PG table (postgres/init/27_manager_tables.sql:113)
        ✅ Strategies write to it via NautilusUIClient.log() at nui/sdk/client.py:554
        ✅ Manager polls every 2s via PG-wrapped sqlite3-compat shim (nui/manager/db.py:5,65,141 → translates `?` → `%s` for psycopg2)
        ✅ Manager broadcasts each new row via `_broadcast_sse("log", dict(log_row))` at manager.py:325
        ✅ Broadcaster thread starts at manager.py:380
        ✅ nt_data.js handler subscribes at nt_data.js:2055-2063, pushes to _logBuffer
        ✅ LogsTable reads _logBuffer at v3_app.jsx:1412 (currently falls back to LOG_LINES mock when empty)

      Current State:
        UI   nui/manager/static/v3/components/v3_app.jsx:1376-1406 — 60-line hardcoded mock generator (`const LOG_LINES = (() => {...})()`); fake severities/strategies/messages/timestamps
        UI   nui/manager/static/v3/components/v3_app.jsx:1412 — `const liveRows = (NTData._logBuffer && NTData._logBuffer.length) ? NTData._logBuffer : LOG_LINES;`

      Problem: When SSE `log` events haven't filled `NTData._logBuffer` yet (page load, slow SSE, no events in window), the LogsTable falls back to fabricated lines naming "S1", "S6", "BTCUSDT 68120.4", etc. — direct violation of operator policy. **No re-wiring needed — the live path is already complete.**

      Target State:
        UI change:      Delete the entire `LOG_LINES` IIFE. Change line 1412 to `const liveRows = NTData._logBuffer || [];`. The existing empty-state at line 1434 (`<div>No logs match.</div>`) handles the empty case correctly.
        Backend change: None — V3 log path is verified end-to-end alive.

      Steps:
        1. Read v3_app.jsx:1376-1412 in full
        2. Delete `const LOG_LINES = (() => {...})();` block
        3. Replace `liveRows` ternary with `const liveRows = NTData._logBuffer || [];`
        4. Rebuild via `npm run build` in static/v3/
        5. Browser test: load `/`, navigate to Logs & Reports, verify empty state shows "No logs match." until first SSE log arrives

      Files:
        - nui/manager/static/v3/components/v3_app.jsx — modify (delete + 1-line edit)
        - nui/manager/static/v3/dist/v3_app.js — regenerated

      Acceptance Criteria:
        - [ ] grep `LOG_LINES` repo-wide returns 0 matches
        - [ ] grep `BTCUSDT 68120` repo-wide returns 0 matches
        - [ ] Browser network tab shows real SSE events feeding the log table
        - [ ] Empty state renders correctly when buffer is empty

      Depends on: None
      Blocks: INT-001 (mock cleanup)

- [x] **INT-007** `Fix-Shape` — **AggKpi BTC regime card displays hardcoded "A · Bull+Stable" / "BTC 68,120 · ATR rank 28%"**
      Priority:    P0
      Type:        Fix-Shape (mock-shaped placeholder text)
      Effort:      S

      Current State:
        UI   nui/manager/static/v3/components/v3_app.jsx:434 —
             ```jsx
             <div className="kpi"><div className="k-l">BTC regime</div><div className="k-v" style={{fontFamily:"var(--font-mono)"}}>A · Bull+Stable</div><div className="k-s">BTC 68,120 · ATR rank 28%</div></div>
             ```
        BE   `GET /api/v1/regime` exposes state, btcPrice, atrRank — already populated into `NTStore.regime`

      Problem: KPI card shows fake "A · Bull+Stable" / "BTC 68,120 · ATR rank 28%" instead of live values. NTStore.regime is fully populated by /api/v1/regime + transform — UI just isn't reading it.

      Target State:
        UI change:      Replace hardcoded strings with `${r.state} · ${r.stateLabel}` and `BTC ${$fmt.usd(r.btcPrice,0)} · ATR rank ${(r.atrRank*100).toFixed(0)}%`
        Backend change: None — endpoint already returns the data.

      Steps:
        1. In AggKpi, read `const r = NTStore.regime;` (already declared elsewhere — pull into AggKpi scope)
        2. Replace the hardcoded card content with live values + safe defaults for "—" when data not yet loaded
        3. Rebuild + browser test

      Acceptance Criteria:
        - [ ] No string "A · Bull+Stable" anywhere in repo
        - [ ] No string "BTC 68,120" anywhere in repo
        - [ ] No string "ATR rank 28%" anywhere in repo
        - [ ] Card shows live regime state derived from /api/v1/regime
        - [ ] Loading state ("—") renders before first fetch

      Depends on: None
      Blocks: None

- [x] **INT-008** `Fix-Shape` — **PortfolioPage chip "all heart-beats green · last recon 42s ago" is hardcoded**
      Priority:    P1
      Type:        Fix-Shape
      Effort:      S

      Current State:
        UI   nui/manager/static/v3/components/v3_app.jsx:449 — `<span className="chip"><span className="dot pos"></span>all heart-beats green · last recon 42s ago</span>`
        BE   `NTStore.systemHealth.recon.lastRunS` and `NTStore.manager.staleHeartbeats.length` are populated

      Problem: Static label that lies — claims "all green · 42s" regardless of actual state.

      Target State:
        UI change:      Compute `staleN = NTStore.manager.staleHeartbeats.length`, `reconAgoS = NTStore.systemHealth.recon.lastRunS`. Render `${staleN === 0 ? "all heart-beats green" : staleN + " stale heart-beat(s)"} · last recon ${reconAgoS}s ago` with appropriate dot color (`pos` if staleN===0 else `warn`/`neg`).
        Backend change: None.

      Acceptance Criteria:
        - [ ] No string "all heart-beats green · last recon 42s" anywhere in repo
        - [ ] Chip color reflects real state
        - [ ] Recon age comes from systemHealth

      Depends on: None
      Blocks: None

- [x] **INT-009** `Fix-Shape` — **Replace `i%3===0` runtime-safe fakery with real per-key metadata via existing `declare_metadata_schema` primitive (no shortcuts)**
      Priority:    P0
      Type:        Fix-Shape (fake-by-index → live source-of-truth)
      Effort:      M

      Current State:
        UI    nui/manager/static/v3/components/v3_app.jsx:1339 —
              ```jsx
              <td><span className={"chip "+(i%3===0?"warn":"pos")} style={{fontSize:10}}>{i%3===0?"restart reqd":"hot-reload"}</span></td>
              ```
        BE    Existing primitive (currently UNUSED by UI):
              - SDK: NautilusUIClient.declare_metadata_schema(schema) at nui/sdk/client.py:869
              - Endpoint: GET /api/v1/strategies/{sid}/metadata_schema at manager.py:1582
              - Strategies call declare_metadata_schema({key: {type, runtime_safe, bounds, description}}) at startup
              - Manager reads from storage when UI requests
        Other UI consumers calling /metadata_schema today: none — nt_data.js does not yet fetch it (verified by grep)

      Problem: Every 3rd row in the StrategyConfig table shows "restart reqd" based purely on `i%3===0`. Operators acting on this badge could break things (e.g. paste a "hot-reload" change that actually requires restart). Source-of-truth for runtime-safety lives in the strategy code; the UI must read it from there, not invent it.

      Target State:
        UI change:        nt_data.js fetches /metadata_schema per strategy in the perStratJobs fan-out; stores in NTData._configMeta[sid]. v3_app.jsx StrategyConfig joins each config row with the schema entry and renders the real `runtime_safe` flag.
        Backend change:   None — endpoint already exists.
        Per-strategy:     Each strategy adds (or updates) a startup call: client.declare_metadata_schema({key: {type, runtime_safe, bounds, description, enum?}}). This is per-strategy maintainer work and can land incrementally — UI degrades to "—" for keys without schema.

      Steps:
        1. Verify GET /api/v1/strategies/{sid}/metadata_schema response shape on a running strategy (curl)
        2. Add fetch in nt_data.js perStratJobs (mirroring show_config pattern):
             apiFetch("/api/v1/strategies/" + sid + "/metadata_schema").then(r => r.json()).then(d => {
               NTData._configMeta = NTData._configMeta || {};
               NTData._configMeta[sid] = d || {};
             }).catch(()=>{})
        3. In v3_app.jsx StrategyConfig, look up `meta = (NTData._configMeta?.[s.id] || {})[c.key]` for each row
        4. Replace the badge logic with:
             const rt = meta?.runtime_safe;
             const cls = rt === true ? "pos" : rt === false ? "warn" : "";
             const lbl = rt === true ? "hot-reload" : rt === false ? "restart reqd" : "—";
        5. (Optional same INT) Also wire `meta.type`, `meta.bounds`, `meta.description` into the existing Type / Bounds columns (they're currently sourced from a derived guess — schema is more accurate)
        6. Rebuild via `npm run build`
        7. Browser verify: load a strategy with declared schema → real labels; load a strategy without → "—" labels
        8. File a follow-up tracking ticket per running strategy (S1, S6, S11, S7, etc.) to add `declare_metadata_schema` calls — those are owned by strategy maintainers and not part of this UI INT

      Files:
        - nui/manager/static/v3/data/nt_data.js — modify (add fetch + store)
        - nui/manager/static/v3/components/v3_app.jsx — modify (StrategyConfig join + render)
        - nui/manager/static/v3/dist/v3_app.js — regenerated by `npm run build`
        - tests/test_metadata_schema_wiring.py — create (verify nt_data.js fetches the endpoint and UI reads `_configMeta`)

      Acceptance Criteria:
        - [ ] grep `i%3===0` repo-wide returns 0 matches
        - [ ] grep `runtime_safe` in nt_data.js shows the new fetch+store
        - [ ] StrategyConfig table renders "—" for keys without schema (loading/honest-empty state)
        - [ ] StrategyConfig table renders real "hot-reload"/"restart reqd" for keys with schema
        - [ ] Browser network tab shows GET /metadata_schema fired per strategy
        - [ ] No console errors on a strategy that has not yet called declare_metadata_schema

      Depends on: None (endpoint already exists; UI work is self-contained)
      Blocks: None
      Follow-up (out of UI scope): per-strategy `declare_metadata_schema()` calls in S1, S6, S11, S7, AT-V11, ns4dca, etc. — file as separate non-UI tickets

- [x] **INT-010** `Fix-Shape` — **StrategyOverview "How it trades" paragraph hardcoded with fake parameters**
      Priority:    P1
      Type:        Fix-Shape
      Effort:      S

      Current State:
        UI   nui/manager/static/v3/components/v3_app.jsx:833-839 — hardcoded prose about "5% default, 20% cap per signal", "trailing ATR(14) stop", "BTC-regime gate"
        BE   Real strategy params live in `NTStore.config` (per-strategy show_config); strategy class metadata in `s.metadata`

      Problem: Generic prose pretending to describe THIS strategy. Reads like documentation but shows different prose for the same parameters across strategies. Operators may believe it's strategy-specific.

      Target State:
        UI change:      Either (a) replace with `s.description` (already a strategy-specific field in NTStore.strategies), (b) compose from real config rows ("Stake: ${stake_pct}, ATR mult: ${atr_mult}…"), or (c) remove the paragraph entirely.
        Backend change: None.

      Acceptance Criteria:
        - [ ] No hardcoded prose about ATR(14) / 5% / BTC-regime
        - [ ] Per-strategy description either from s.description or composed from config

      Depends on: None
      Blocks: None

## Section B — Broken UI→Backend Connections (P0/P1)

- [x] **INT-011** `Wire-UI` — **"Modify stop" action is unwired — dialog has no input for new SL price**
      Priority:    P0
      Type:        Wire-Action
      Effort:      S

      Current State:
        UI   nui/manager/static/v3/components/v3_app.jsx:917 — onAction call for "Modify stop" has no `inputs` array
        UI   nui/manager/static/v3/components/v3_app.jsx:1999-2002 — dispatcher checks `vals.new_sl == null` → toasts "Missing new SL price" and returns
        BE   `POST /api/v1/strategies/{sid}/trades/{trade_id}/modify_stop` exists at manager.py:3153 and works

      Problem: Modify stop button shows a confirmation but provides no input field. Click "Confirm" → "Missing new SL price" warning. Action is broken end-to-end.

      Target State:
        UI change:      Add `inputs: [{key:"new_sl", kind:"number", label:"New stop loss (USDT)", step:0.01, default: p.stop || p.ltp, hint: ...}]` to the Stop onAction at line 917
        Backend change: None.

      Acceptance Criteria:
        - [x] Modify stop dialog shows a number input for new SL (with hint showing distance from LTP and tighter/looser vs current)
        - [x] Submitting calls POST /trades/{id}/modify_stop with `{new_sl: <value>}` (dispatcher already wired at v3_app.jsx:1999-2002)
        - [ ] Browser network tab confirms request with correct body — **PENDING operator browser verification**
        - [ ] Backend returns success — **PENDING operator browser verification**
        - [ ] Toast shows "modify stop @<value> · {strategy code}" — **PENDING operator browser verification**

      Depends on: None
      Blocks: None

      --- COMPLETION RECORD ---
      Status:  COMPLETE (code) — 2026-04-25 | Commit: pending
      UI diff:
        v3_app.jsx:917 — replaced single-line onAction with multi-line block adding inputs[{key:"new_sl",kind:"number",label:"New stop loss (USDT)",step:0.01,default:p.stop||p.ltp,hint:fn}] + effects:(vals)=>fn (dynamic from inputs) + confirmLabel:"Modify stop"
      BE diff: none — endpoint POST /api/v1/strategies/{sid}/trades/{trade_id}/modify_stop already exists at manager.py:3153
      Tests:   3/3 passing — tests/test_int011_modify_stop_input.py
        ✅ test_jsx_source_has_new_sl_number_input
        ✅ test_compiled_bundle_contains_new_sl_input
        ✅ test_dispatcher_reads_new_sl
      Build:   `npm run build` in static/v3/ succeeded; dist/v3_app.js regenerated; new_sl count went from 2 (old: dispatcher only) → 5 (new: dispatcher + input key + default + hint refs + effects refs)
      Deploy:  `docker compose build manager && docker compose up -d manager` — container restarted healthy in ~5s; `curl http://localhost:8096/static/v3/dist/v3_app.js | grep -c new_sl` = 5; `/api/v1/health` returns 200
      Browser verify: PENDING — operator should: (a) open https://localhost:8096/, log in, (b) navigate to a strategy with open positions, (c) click Stop on a position, (d) confirm dialog shows numeric input + hint text, (e) submit and verify network tab shows POST with {new_sl: <value>}, (f) verify toast appears
      Pre-existing failures NOT caused by this change: tests/test_frontend_build.py::test_data_files_exist (looks for non-existent nt_store.js — actual is nt_data.js), tests/test_frontend_build.py::test_no_babel_standalone_cdn_in_ui_assets (CDN comment trips check)


- [ ] **INT-003** `Replace-Mock` — **Audit `nt_data.js` (2103 lines) for inline mocks → replace with live endpoint or loading/empty state**
      Priority:    P0
      Type:        Replace-Mock
      Effort:      L

      Current State:
        UI   nt_data.js: 2103-line live-data shim — internals unread; per OQ-5 likely contains hardcoded fallbacks for endpoints the backend doesn't yet serve
        BE   `manager.py` exposes 111 routes (82 auth-gated); not yet matched against what `nt_data.js` calls

      Problem: Operator policy "no mocks anywhere" requires every hardcoded value, default, or fake response shape inside `nt_data.js` to be replaced with a real backend call + loading/empty/error state.

      Target State:
        UI change:      Every function in `nt_data.js` either (a) hits a real endpoint with real response handling, or (b) returns explicit `{loading: true}` / `{empty: true}` / `{error: ...}` — never a fake datum.
        Backend change: For each call site that hits a missing endpoint, file a Section D INT item and link to it.
        Data contract:  Each `nt_data` function documents `endpoint`, `method`, `auth`, `response shape`, `error shape`.

      Steps:
        1. Read nt_data.js end-to-end (Step 1B in progress)
        2. Catalog every function, its current behavior (real call / mock fallback / hybrid)
        3. For each mock fallback: identify the target endpoint; confirm exists in manager.py or file Section D INT item
        4. Replace fallback with proper async call + state machine
        5. Add pytest for each replaced function via httpx test client
        6. Browser verify the affected component renders loading/data/empty/error correctly

      Files:
        - nui/manager/static/v3/data/nt_data.js — modify (most work here)
        - tests/test_nt_data_*.py — create per function group

      Acceptance Criteria:
        - [ ] grep `nt_data.js` for "mock|fake|sample|hardcoded|TODO|FIXME" returns matches ONLY in lines marked with `// STATIC-DOC:` (runbooks carve-out per OQ-6)
        - [ ] Every fetch in fetchAllData has explicit `.catch` that logs only — never injects synthetic data
        - [ ] `NTStore.runbooks` is preceded by a `// STATIC-DOC:` comment marker so future audits know it is the legitimate inline-docs carve-out
        - [ ] Browser network tab shows real API calls for every UI surface
        - [ ] No console errors on slow/failed backend calls — only graceful states (already verified by code read 2026-04-25 — adapter is mock-free; this item now mainly enforces the STATIC-DOC marker)

      Depends on: None (read complete 2026-04-25)
      Blocks: Most other Section A items, Section F, Section G items

- [ ] **INT-004** `Replace-Mock` — **Audit `v3_app.jsx` + `v3_ext.jsx` (impl) for inline mocks → replace with live data or loading/empty/error state**
      Priority:    P0
      Type:        Replace-Mock
      Effort:      L

      Current State:
        UI   nui/manager/static/v3/components/v3_app.jsx (2138 lines, +500 vs design) and v3_ext.jsx (1262 lines, +317 vs design) — internals unread

      Problem: Operator policy requires no mock data to leak into rendered components. JSX files may contain inline default props, `mockStrategies = [...]` fallbacks, or hardcoded sample values used when `nt_data` returns nothing.

      Target State:
        UI change:      Every component receives data via `nt_data.js` or props passed from a parent that uses `nt_data.js`. No inline arrays of fake strategies, fake trades, fake notifications.
        Backend change: None (handled by INT-003 if endpoint is missing).
        Data contract:  Each component declares the prop shape it expects.

      Steps:
        1. Read both JSX files end-to-end (Step 1B in progress)
        2. grep for `mock|fake|sample|placeholder|"S1"|"BTC"|/^\s*const \w+ = \[/` patterns
        3. For each mock fallback: replace with `nt_data` call wired through React state
        4. Add unit tests for any pure-function helpers extracted from the components

      Files:
        - nui/manager/static/v3/components/v3_app.jsx — modify
        - nui/manager/static/v3/components/v3_ext.jsx — modify
        - tests/test_v3_components_*.py — create

      Acceptance Criteria:
        - [ ] grep both jsx files for "mock|fake|sample|hardcoded" returns ZERO matches outside of comments explaining what was removed
        - [ ] Browser shows loading skeleton when backend is slow, empty state when no data, error when backend fails
        - [ ] No hardcoded strategy IDs, symbols, prices, or P&L values in jsx

      Depends on: INT-003 (the data layer must exist before components can consume it)
      Blocks: Most Section H items

## Section B — Broken UI→Backend Connections (P0/P1)

_UI calls an endpoint that returns wrong shape, 404s, or never returns._

## Section C — Unwired User Actions (P0/P1)

_Buttons / inputs / toggles that fire no backend call._

## Section D — Missing Backend Endpoints (P1/P2)

_Actions that need an endpoint which does not exist in `nui/manager/*.py`._

## Section E — Unconsumed Backend Features (P1/P2)

_Endpoints / SSE events that exist in the backend but no UI surface uses them._

## Section F — Shape / Field Mismatches (P1)

_UI expects field X, backend returns field Y; or types differ (string vs Decimal)._

## Section G — SSE Event Handler Gaps (P1)

_SSE events broadcast but UI has no handler, or UI handler expects an event the backend never emits._

## Section H — Error & Empty State Handling (P2)

_Components that crash or render blank on error / empty backend response._

## Section I — New UI Components Needed (P2)

_Backend exposes a feature with no UI surface in the design — needs a new component proposed against the design source._

## Section J — Cleanup (P3)

_Dead code, unused imports, stale mock files, vestigial endpoints._

- [x] **INT-001** `Remove-Dead` — **Delete `mock.js` and `mock_ext.js` from implementation tree**
      Priority:    P1
      Type:        Remove-Dead
      Effort:      S

      Current State:
        UI   nui/manager/static/v3/data/mock.js (421 lines, byte-identical to design)
        UI   nui/manager/static/v3/data/mock_ext.js (185 lines)
        BE   No backend reference; not loaded by V3 shell ([ui_assets.py:405-409](nui/manager/ui_assets.py#L405-L409))

      Problem: Operator policy "no mocks anywhere" — these files have zero runtime role and represent latent risk if a future jsx edit accidentally references them.

      Target State:
        UI change:      Both files deleted. Builder Dockerfile stage and `.gitignore`/`package.json` checked for any reference.
        Backend change: None.

      Steps:
        1. grep entire repo for "mock.js", "mock_ext.js", "data/mock" — confirm zero references outside the files themselves
        2. `git rm nui/manager/static/v3/data/mock.js nui/manager/static/v3/data/mock_ext.js`
        3. Rebuild manager image to confirm no Dockerfile reference
        4. Run pytest + smoke browser load to confirm no regression

      Files:
        - nui/manager/static/v3/data/mock.js — delete
        - nui/manager/static/v3/data/mock_ext.js — delete

      Acceptance Criteria:
        - [ ] Both files removed from working tree and git history (this commit)
        - [ ] grep entire repo for "mock.js" / "mock_ext.js" / "data/mock" returns ZERO matches
        - [ ] Manager image rebuilds; container restarts healthy
        - [ ] `/` loads in browser without console errors
        - [ ] All existing tests still pass

      Depends on: INT-003 + INT-004 (must complete first to ensure no inline references remain)
      Blocks: None

- [x] **INT-002** `Remove-Dead` — **Document permanent exclusion of standalone `tweaks-panel.jsx` design file**
      Priority:    P3
      Type:        Remove-Dead
      Effort:      S

      Current State:
        UI (design) /home/neelesh/Downloads/Nautilus Trader UI V3/components/tweaks-panel.jsx (419 lines, NOT in repo — operator-local design source)
        UI (impl)   nui/manager/static/v3/components/ — has NO standalone tweaks-panel.jsx file (correct)
        BUT — the FUNCTIONALITY is inlined: see INT-005

      Problem: Future design refreshes might re-add tweaks-panel.jsx as a separate file. Need a README note recording the exclusion decision so it doesn't get re-included by accident.

      Target State:
        UI change:      `nui/manager/static/v3/components/README.md` documents that tweaks-panel.jsx is intentionally not a separate file (and per INT-005, the inline V3TweaksPanel is removed too).

      Steps:
        1. Wait for INT-005 to remove the inline V3TweaksPanel
        2. Add a short note to `nui/manager/static/v3/components/README.md` (create if absent) recording the exclusion + reason + date

      Files:
        - nui/manager/static/v3/components/README.md — create or modify

      Acceptance Criteria:
        - [ ] grep returns zero references to "tweaks-panel" / "TweaksPanel" / "tweaks_panel" anywhere in repo
        - [ ] README.md exists and explicitly documents the exclusion
        - [ ] Future design refreshes will see this note before re-import attempts

      Depends on: INT-005
      Blocks: None

- [x] **INT-005** `Remove-Dead` — **Remove inline `V3TweaksPanel` component from impl (operator: design-only feature, drop from deployment)**
      Priority:    P2
      Type:        Remove-Dead
      Effort:      M

      Current State:
        UI   nui/manager/static/v3/components/v3_ext.jsx:1039 — `function V3TweaksPanel(){` (start of definition)
        UI   nui/manager/static/v3/components/v3_ext.jsx:1260 — exported as `V3TweaksPanel,` in V3 module exports
        UI   nui/manager/static/v3/components/v3_app.jsx:2134 — mounted as `<V3.V3TweaksPanel/>`
        BE   No backend involvement (it's UI-only — density / tabular nums / kpi accent toggles, presumably stored in localStorage or document.documentElement attrs)

      Problem: Operator decision (2026-04-25) — "tweaks panel is just a design feature and needs to be dropped from deployment." Current implementation has it inlined in v3_ext.jsx and mounted in v3_app.jsx; both must be removed.

      Target State:
        UI change:      Delete `V3TweaksPanel` function body in v3_ext.jsx; remove from V3 module exports; remove `<V3.V3TweaksPanel/>` mount from v3_app.jsx; remove any CSS attrs it mutated (`data-density`, `data-table-lines`, `data-kpi-accent`, `data-mono`) ONLY IF they have no other consumer; otherwise leave the CSS in place.
        Backend change: None.

      Steps:
        1. Read tweaks-panel.jsx (design source) AND the V3TweaksPanel function in v3_ext.jsx in full to understand exactly what state it owns and which CSS attributes it sets
        2. grep `data-density|data-table-lines|data-kpi-accent|data-mono` in styles.css and inline `<style>` to determine which attributes have other consumers
        3. Remove `V3TweaksPanel` function body in v3_ext.jsx (lines around 1039)
        4. Remove `V3TweaksPanel,` from the exported V3 object in v3_ext.jsx (around line 1260)
        5. Remove `<V3.V3TweaksPanel/>` mount in v3_app.jsx (line 2134) — check if it's wrapped in any conditional
        6. Recompile via `npm run build` in static/v3/
        7. Rebuild manager image
        8. Browser test: load `/`, log in, confirm dashboard renders without console errors and without missing tweaks panel

      Files:
        - nui/manager/static/v3/components/v3_ext.jsx — modify (remove function + export)
        - nui/manager/static/v3/components/v3_app.jsx — modify (remove mount)
        - nui/manager/static/v3/dist/v3_ext.js — regenerated by `npm run build`
        - nui/manager/static/v3/dist/v3_app.js — regenerated by `npm run build`

      Acceptance Criteria:
        - [ ] grep entire repo for "V3TweaksPanel" / "tweaks-panel" / "TweaksPanel" returns ZERO matches
        - [ ] Manager image rebuilds; container restarts healthy
        - [ ] `/` loads in browser without console errors
        - [ ] No visual regression (dashboard layout unchanged minus the dropped panel)
        - [ ] All tests still pass

      Depends on: None
      Blocks: INT-002

---

## Item Format (template — copy when adding items)

- [ ] **[INT-NNN]** `[TYPE]` — **[Title]**
      Priority:    P0 / P1 / P2 / P3
      Type:        Replace-Mock / Wire-UI / Wire-Action / Add-Endpoint /
                   Fix-Shape / Add-SSE-Handler / Add-UI-Component / Remove-Dead
      Effort:      S / M / L / XL

      Current State:
        UI   [file:line]: [paste exact current code]
        BE   [file:line]: [paste exact current backend code]

      Problem: [one sentence — what is wrong, missing, or fake]

      Target State:
        UI change:      [exact JSX replacement targeting nui/manager/static/v3/components/]
        Backend change: [exact Python addition/modification, or "none"]
        Data contract:  [exact JSON shape — no approximations]

      Steps:
        1. [specific edit with file and line reference]
        2. [specific edit with file and line reference]
        3. [test command]

      Files:
        - [path] — [modify/create/delete]

      Acceptance Criteria:
        - [ ] Network tab shows real call with real response — no mock shape
        - [ ] Component renders correctly with live data
        - [ ] Empty state renders correctly when backend returns no data
        - [ ] Error state renders correctly when backend call fails
        - [ ] [specific observable behavior]

      Depends on: [IDs or None]
      Blocks:     [IDs or None]

      --- COMPLETION RECORD (filled in when done) ---
      Status:  COMPLETE — [date] | Commit: [hash]
      UI diff: [before/after code]
      BE diff: [before/after code, or "no backend change"]
      Tests:   [N passing — paste pytest output]
      Browser: [what was observed in network tab and UI]
      Criteria: all YES
