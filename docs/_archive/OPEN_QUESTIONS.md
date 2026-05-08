# Open Questions

Format for each entry:

```
### OQ-N: [Question]
Source of uncertainty: [exact passage from source that caused it]
Needs:    [what must be done to resolve — read file X / run command / ask Neelesh]
Blocks:   [checklist item IDs that cannot proceed until resolved]
Status:   OPEN / RESOLVED — [resolution if resolved]
```

---

## Active

### OQ-3: Should `tweaks-panel.jsx` (419 lines) from the design source be ported into the implementation, or formally dropped?

Status: **RESOLVED — 2026-04-25** with caveat. Operator policy: drop from deployment.

**Discovered after operator decision:** the implementation has `tweaks-panel.jsx` ALREADY INLINED as `V3TweaksPanel` inside `v3_ext.jsx`:
- Defined at [v3_ext.jsx:1039](nui/manager/static/v3/components/v3_ext.jsx#L1039) `function V3TweaksPanel(){`
- Exported at [v3_ext.jsx:1260](nui/manager/static/v3/components/v3_ext.jsx#L1260) as `V3TweaksPanel,`
- Mounted at [v3_app.jsx:2134](nui/manager/static/v3/components/v3_app.jsx#L2134) as `<V3.V3TweaksPanel/>`

So "drop from deployment" means actively REMOVE the inline `V3TweaksPanel` from the implementation, not merely "don't copy the design file." Filed as **INT-005** (Section J — remove inline V3TweaksPanel + the mount point + any state it owns).

INT-002 (verify-no-port) remains valid for the standalone design file; INT-005 covers the inline removal.

### OQ-4: Are the design's `mock.js` / `mock_ext.js` (preserved verbatim in implementation) actually referenced anywhere in `nt_data.js` or the `.jsx` files at runtime?

Status: **RESOLVED — 2026-04-25**. Verified: **NOT referenced**.

Evidence:
- The V3 shell ([ui_assets.py:405-409](nui/manager/ui_assets.py#L405-L409)) only loads `helpers.js` + `nt_data.js` + `dist/v3_app.js` + `dist/v3_ext.js` — never `mock.js` or `mock_ext.js`.
- `grep -ciE "mock|fake|sample" nui/manager/static/v3/components/v3_*.jsx` → **0 matches in both files**.
- `grep "mock" nui/manager/static/v3/data/nt_data.js` → 1 match: a comment at line 1248 (`"// No rejections in window — show empty, not stale mock"`) — explicitly anti-mock.
- `nt_data.js:4-5` header: `"All data displayed in the UI originates exclusively from the backend API and SSE event stream. No synthetic or default data is used."` — codified policy.
- `nt_data.js:42-45`: `"If a fetch fails the field stays at its empty default — never falls back to synthesized data."` — explicit anti-mock contract.

Operator policy holds and is already implemented. INT-001 (delete the unused files) and INT-003/INT-004 (verify-and-enforce-going-forward) remain valid as safeguards. Effort downgraded — INT-003 and INT-004 are now ~1-hour audits, not multi-day rewrites.

### OQ-5: What does the implementation's `nt_data.js` (2103 lines) actually contain — is it a thin RPC adapter, or does it have its own hardcoded fallbacks / mock-shaped responses for endpoints the backend doesn't yet provide?

Status: **RESOLVED — 2026-04-25** (full file read).

`nt_data.js` is a **thin, mock-free, well-documented RPC + SSE adapter**. Architecture:
- **NTStore** (window-level): clean empty-default contract object (~30 fields). Components read from NTStore. Never gets synthetic data — fields stay at empty defaults if a fetch fails.
- **apiFetch** wrapper: handles auth (Bearer + cookie), CSRF (auto from `nautilus_csrf` cookie), 401 → re-prompt login, 4xx/5xx → throws with parsed `detail`/`message`.
- **fetchAllData()**: 26 parallel REST calls → `Promise.all`, then per-strategy fan-out (~7 endpoints × N strategies). Errors logged via `console.warn`, never crash, never inject mock.
- **Transforms**: `_transformStrategies / _transformPositions / _transformRegime / _transformAudit / _transformNotifFeed / _transformAccount / _transformSystemHealth / _transformRiskEngine / _transformLocks / _transformFills` — pure backend-shape → NTStore-shape mappers.
- **NTBus**: 30+ action methods (start/stop/pause/resume/forceExit/killSwitch/locks/notifications/modify-stop/reduce/recon/orphans/containers/admin), each `apiFetch` → toast + refresh.
- **connectSSE()**: 38 SSE event handlers covering tick/account/component/recon/risk/heartbeat/log/msgbus events.
- **Auto-login** at boot: tries `/api/v1/ping` then `/api/v1/strategies`; if either 401s → shows login overlay.
- **30s polling** + SSE for delta updates.

**One semi-hardcoded item to flag for operator decision:** `NTStore.runbooks` (lines 125-236) — 9 inline operational runbooks (RB-01 through RB-09). Code comment calls them "Static operational reference." This is documentation, not data, but technically violates strict "all data from backend" — see OQ-6.

### OQ-6: Should `NTStore.runbooks` (9 inline operational runbooks at nt_data.js:125-236) move to a backend endpoint, or stay inline as static operational reference?

Status: **RESOLVED — 2026-04-25 (operator: lenient, keep inline)**.

Decision: runbooks stay inline as **static operational reference documentation** (like a man page bundled with a CLI tool). They are NOT data; they are documentation that must be available even when the backend is unhealthy — which is exactly when operators reach for them.

**Robustness rationale:** zero runtime dependency on backend, PG, network. RB-01 ("Container restart loop"), RB-02 ("Container unhealthy"), RB-08 ("Circuit breaker active") are read PRECISELY when the backend is unhealthy — moving them server-side would make the system fragile at the worst possible moment.

**Policy carve-out applied:** the "no mocks anywhere" policy is updated in `NUI_INTEGRATION_MAP.md` to explicitly permit **static operational reference documentation** (runbooks, help text, tooltip copy, error-code → user-action mappings). This is **NOT** a license for mock data — it covers documentation only. Distinguishing markers:
- ✅ Allowed inline: arrays of human-readable docs (titles, steps, escalation procedures, help text) where the *content* IS the artifact
- ❌ NOT allowed inline: any value that should reflect the live system state (strategy IDs, prices, P&L, equity, positions, alerts from real events)

INT-003 acceptance criteria updated to exclude `NTStore.runbooks` from "no inline values" check, with a contextual marker comment requested in nt_data.js to make the carve-out unambiguous to future audits.

### OQ-5: What does the implementation's `nt_data.js` (2103 lines) actually contain — is it a thin RPC adapter, or does it have its own hardcoded fallbacks / mock-shaped responses for endpoints the backend doesn't yet provide?

Source of uncertainty: `nt_data.js` is the largest single integration-scope artifact (2103 lines, larger than `v3_app.jsx`). It is the contract layer between the UI and the FastAPI backend, but its internals are unread.

Needs: Step 1B — read `nt_data.js` end-to-end. Catalog every function, every endpoint it calls, every SSE event it subscribes to, every fallback / hardcoded value.

Blocks: Section A (Mock Data Replacements), Section F (Shape Mismatches), Section G (SSE Handler Gaps) — most discoveries will originate here.

Status: OPEN

---

## Resolved

### OQ-7: Is the V3 log SSE path actually wired to a live source, or is the manager broadcaster pointing at a dead V2-leftover table?

Source of uncertainty: [manager.py:295-340 `_db_change_broadcaster`](nui/manager/manager.py#L295-L340) uses SQLite-style `?` placeholders against `nui_logs` table — looked like V2 leftover, raised concern that real strategy logs might never reach the SSE stream in V3.

Status: **RESOLVED — 2026-04-25 (V3 log path fully alive)**.

**Verified end-to-end V3 log path:**

1. **PG table:** `nui_logs` defined at [postgres/init/27_manager_tables.sql:113](postgres/init/27_manager_tables.sql#L113) — column `-- renamed from 'logs'` confirms the V2→V3 rename is complete; this is a live PG table.
2. **Writers (every strategy):** `NautilusUIClient.log()` at [nui/sdk/client.py:554](nui/sdk/client.py#L554) `INSERT INTO nui_logs (strategy_id, ts, level, message) VALUES (?,?,?,?)` — every strategy that uses the SDK writes here.
3. **The `?` placeholders are intentional:** [`nui/manager/db.py:5,65,141`](nui/manager/db.py#L5) defines a `PGConnection` wrapper class explicitly described as "a sqlite3-compatible shim so the rest of manager.py can use" SQLite-style API. The wrapper translates `?` → `%s` before executing against psycopg2. Used via `with get_db() as conn:` ([manager.py:302](nui/manager/manager.py#L302)).
4. **Broadcaster thread:** `_db_change_broadcaster` runs every 2s ([manager.py:380](nui/manager/manager.py#L380) `threading.Thread(target=_db_change_broadcaster, daemon=True).start()`), polls `SELECT * FROM nui_logs WHERE id > ?`, broadcasts each new row via `_broadcast_sse("log", dict(log_row))` ([manager.py:325](nui/manager/manager.py#L325)).
5. **SSE consumer:** [nt_data.js:2055-2063](nui/manager/static/v3/data/nt_data.js#L2055-L2063) handler pushes to `NTData._logBuffer` (rolling 200 entries).
6. **UI render:** [v3_app.jsx:1412](nui/manager/static/v3/components/v3_app.jsx#L1412) reads `_logBuffer` first, falls back to `LOG_LINES` mock — INT-006 removes that fallback.

**Conclusion for INT-006:** No broker re-wiring needed. The complete fix is to delete the `LOG_LINES` IIFE and change the fallback to `[]`. Real strategy logs flow as soon as strategies emit them. Empty state ("No logs match.") is correct UX before the first log arrives.

### OQ-8: Where does the "runtime-safe" property of strategy config keys live in V3 — does the backend already expose per-key metadata, or does this require new infrastructure?

Source of uncertainty: INT-009 needed to know whether `restart-required` vs `hot-reload` is recorded anywhere authoritative, or whether the UI's `i%3===0` faking was filling a real gap.

Status: **RESOLVED — 2026-04-25 (existing primitive found, no new infrastructure needed)**.

**The right primitive already exists in the codebase** — currently unused by `nt_data.js`:

1. **SDK declaration:** `NautilusUIClient.declare_metadata_schema(self, schema: dict)` at [nui/sdk/client.py:869](nui/sdk/client.py#L869). Called by each strategy at startup with a dict like `{key: {type, runtime_safe, bounds, description, enum, ...}}`. Stored in PG so the manager can read it.
2. **Backend endpoint:** `GET /api/v1/strategies/{sid}/metadata_schema` at [manager.py:1582](nui/manager/manager.py#L1582) — returns whatever the strategy declared. No code change needed.
3. **Source of truth = strategy code itself.** Each strategy declares its own param semantics in the same module that uses them. No risk of backend/strategy drift.

**Why this is the no-shortcut robust fix:**
- The truth lives where the parameter is consumed
- No new endpoint, no new table, no new schema — just plumbing the existing endpoint into `nt_data.js` and the UI
- Strategies migrate incrementally — UI degrades gracefully to "—" until each strategy adds the declaration
- Aligns with the existing "strategies declare their own contract" pattern

**Effort allocation for INT-009 (revised):**
- ~30 min in `nt_data.js`: add per-strategy `apiFetch("/api/v1/strategies/{sid}/metadata_schema")` to the perStratJobs fan-out, store in `NTData._configMeta[sid]`
- ~5 min in `v3_app.jsx`: in `StrategyConfig`, join each config row with `_configMeta[sid][row.key]` and render real `runtime_safe` from `meta.runtime_safe ?? null` (null → "—")
- Per-strategy: ~5-10 lines added to each strategy's startup calling `client.declare_metadata_schema({...})` — owned by strategy maintainers, can land incrementally
- UI works correctly from day 1 (shows "—" for keys without schema)

### OQ-1: Authentication mechanism for the integration session — does the test browser session need to log in, and if so, what credentials?

Source of uncertainty: `nui/manager/auth.py` exists (6,652 bytes) and rule 12 mandates "Auth line 1" on every endpoint. Two secret files present: `secrets/nautilus_ui_secret.secret`, `secrets/nautilus_ui_password.secret`. Mode of auth (basic / bearer / cookie / session) not yet read.

Needs: Read `nui/manager/auth.py` in full; document how endpoints authenticate so test calls in Step 6 (browser verify) and pytest fixtures know how to authenticate.

Blocks: All Step 6 browser verification; all pytest endpoint tests.

Status: **RESOLVED — 2026-04-25** (read [auth.py](nui/manager/auth.py) end-to-end + traced all usages in [manager.py](nui/manager/manager.py))

**Auth architecture (verified):**

| Component | Detail | Source |
|---|---|---|
| **Token type** | Custom HS256 JWT (stdlib `hmac` + `base64`, no PyJWT/jose) | [auth.py:96–131](nui/manager/auth.py#L96-L131) |
| **Access TTL** | 900 s (15 min) | [auth.py:101](nui/manager/auth.py#L101) |
| **Refresh TTL** | 30 days | [auth.py:102](nui/manager/auth.py#L102) |
| **Secret** | `NAUTILUS_UI_SECRET` env → `NAUTILUS_UI_SECRET_FILE` (Docker secret) → ephemeral random | [auth.py:28–47](nui/manager/auth.py#L28-L47) |
| **Password** | `NAUTILUS_UI_PASSWORD_FILE` (Docker secret) → `NAUTILUS_UI_PASSWORD` env → disabled | [auth.py:53–75](nui/manager/auth.py#L53-L75) |
| **Login** | `POST /api/v1/token/login` body `{"password": "..."}` | [manager.py:479–524](nui/manager/manager.py#L479-L524) |
| **Login rate limit** | 5 attempts / IP / 5 min → HTTP 429 | [auth.py:77–93](nui/manager/auth.py#L77-L93) |
| **Timing-attack defence** | `hmac.compare_digest` on password compare | [manager.py:487](nui/manager/manager.py#L487) |
| **Session cookie** | `nautilus_session` — HttpOnly, SameSite=strict, Secure(prod) | [auth.py:140](nui/manager/auth.py#L140), [manager.py:500–508](nui/manager/manager.py#L500-L508) |
| **CSRF cookie** | `nautilus_csrf` — JS-readable, SameSite=strict, echoed via `X-CSRF-Token` header | [auth.py:141–142, 145–152](nui/manager/auth.py#L141-L152), [manager.py:512–520](nui/manager/manager.py#L512-L520) |
| **Refresh** | `POST /api/v1/token/refresh` with `Authorization: Bearer <refresh_jwt>` | [manager.py:527–532](nui/manager/manager.py#L527-L532) |

**Endpoint coverage (manager.py):**
- 111 total `@app.METHOD` routes
- **82** protected with `Depends(require_auth)` — accept either `Authorization: Bearer` header (API clients) OR `nautilus_session` cookie (browser)
- **34** of those also gated by `Depends(require_csrf_token)` — all state-changing (POST/PUT/DELETE)
- ~29 public: `/api/v1/ping`, `/api/v1/version`, `/api/v1/health`, `/api/v1/token/login`, `/api/v1/token/refresh`, `/api/v1/debug/msgbus` (gated by `NAUTILUS_DEBUG=1`), and the dashboard HTML routes `/`, `/v2` (UI shell — auth happens client-side)

**SSE special case (`GET /api/v1/events`):** cookie-only auth (Bearer not accepted) — EventSource cannot set custom headers, so the HttpOnly cookie is the only mechanism. Supports `?strategy=<sid>` filter. [manager.py:1850–1875](nui/manager/manager.py#L1850-L1875)

**For browser verification (Step 7):** navigate to `http://localhost:8096/`, use the login form to call `POST /api/v1/token/login`, the cookies handle everything else.

**For pytest (Step 6):** test client must call `POST /api/v1/token/login` first, capture both cookies from response, send them on subsequent requests, and echo the CSRF cookie value as `X-CSRF-Token` header on POST/PUT/DELETE.

**Credentials:** Container reads from `secrets/nautilus_ui_password.secret` (mode-600, root-owned per S1313 hardening). For local browser testing the operator already has the password — never paste it into docs or commits.

---

### OQ-2: Is `static/v3/` the only UI surface, or are there other pages served by the manager?

Source of uncertainty: `manager.py` is 178 KB and `ui_assets.py` is 370 KB — substantial enough to potentially serve multiple UI surfaces beyond v3. Need to confirm whether v3 is the only design target or whether older surfaces (v1, v2) coexist and need scoping decisions.

Needs: During Step 1B, grep `manager.py` for route handlers serving HTML/JSX and enumerate; also read `ui_assets.py` header.

Blocks: Scope of integration map (which UI surfaces are in scope).

Status: **RESOLVED — 2026-04-25**

**Two HTML surfaces, exactly:**

| Route | Surface | Renderer | Status |
|---|---|---|---|
| `GET /` | **V3** (Claude Design V3, multi-theme, 8 themes, mobile-first) | `_get_dashboard_html_v3()` in [ui_assets.py:32](nui/manager/ui_assets.py#L32) | **Production / integration target** |
| `GET /v2` | V2 (Claude Design V2, Paper Dark/Light) | `_get_dashboard_html_v2()` | **Rollback only — out of scope** |

[manager.py:2258–2271](nui/manager/manager.py#L2258-L2271). [ui_assets.py docstring lines 1–11](nui/manager/ui_assets.py): "V3 (current) … V2 (rollback) … Dispatching: `_get_dashboard_html()` → `_get_dashboard_html_v3()` (production)".

**V3 shell loads** (per [ui_assets.py:405–409](nui/manager/ui_assets.py#L405-L409)):
- `/static/v3/data/helpers.js`
- `/static/v3/data/nt_data.js`  ← live-data shim (where backend wiring will land)
- `/static/v3/dist/v3_app.js`   ← compiled from `components/v3_app.jsx`
- `/static/v3/dist/v3_ext.js`   ← compiled from `components/v3_ext.jsx`

**V3 shell does NOT load** `data/mock.js` or `data/mock_ext.js` in the production HTML — meaning mock data is referenced from inside the JSX components or `nt_data.js` itself, not auto-loaded as a script tag. **Significant for Section A scoping** — mock detection must scan `nt_data.js` + `*.jsx` rather than just removing `<script>` tags.

**Static mount:** `/static/*` is served from `nui/manager/static/` via [manager.py:446](nui/manager/manager.py#L446) `app.mount("/static", StaticFiles(directory=str(STATIC_DIR)))`.

**Scope decision:** The integration audit targets `/` (V3) only. V2 stays as rollback path; no edits to `_get_dashboard_html_v2()` or v2 mock data unless explicitly requested.
