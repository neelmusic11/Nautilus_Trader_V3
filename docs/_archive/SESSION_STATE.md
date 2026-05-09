# Session State

## Convention — these 4 living docs are LOCAL-ONLY

`.gitignore:16-22` excludes `INTEGRATION_CHECKLIST.md`, `NUI_INTEGRATION_MAP.md`, `OPEN_QUESTIONS.md`, `SESSION_STATE.md` as "Local working / session docs (not part of the shipped manual)". **Never `git add` these four files.** Source code edits (jsx, py, sql) follow the normal one-commit-per-item flow.

## Current Session

Started:                    2026-04-25 13:24 (UTC+4)
Git hash at session start:  `9104b8d` (working tree was clean of intentional content; B1 telegram-relay was in progress in parallel and landed at `0a30d5f` during this session)
Git hash now:               `32cd0a8` (`origin/main`, in sync, working tree CLEAN)
Resumed from:               fresh start (bootstrap)

## Mid-session events (not driven by this agent session)

| Time | Hash | Author | What |
|---|---|---|---|
| 15:45:30 +04 | `0a30d5f` | neelesh | **B1: V3-native telegram-relay port** — landed `ops/telegram-relay/` (full service, ~7670 LOC), `docker-compose.yml` +49 (nt-v3-telegram-relay), `postgres/init/28_telegram_relay_tables.sql` (+ rollback), `tests/test_b1_telegram_relay.py`, modified `tests/test_s1_strategy_plugin_layout.py` |
| 15:46:47 +04 | `32cd0a8` | neelesh | docs(migration): mark B1 complete; A3 deferred per operator |

These bring `nt-v3-telegram-relay` into the V3 stack. The relay produces events that the V3 UI does not yet consume — **in scope** for this integration audit (Section E + likely new Section I components).

## Last Completed Item

ID:      INT-011
Title:   Wire modify-stop dialog new_sl input — 3/3 tests passing, manager rebuilt + restarted healthy on :8096, awaiting browser verification by operator
Commit:  pending
Date:    2026-04-25

## Previously Completed

ID:      BOOTSTRAP
Title:   Initialize NUI integration session — 4 living docs (now confirmed local-only via .gitignore) + memory correction (design vs implementation distinction) + auth resolved + dep audit + B1 telegram-relay folded into scope
Commit:  N/A by design — the 4 living docs are gitignored. Memory updates applied to `~/.claude/projects/-home-neelesh/memory/{project_nt_v3_ui_integration.md, reference_nt_v3_paths.md}`.
Date:    2026-04-25

## In Progress

ID:      DISCOVERY
Title:   Step 1 — Discovery (1A complete; 1B nearly complete — nt_data.js + v3_app.jsx + v3_ext.jsx all read; remaining backend deep-read deferred until INT items execute)
At step: post-1B-jsx; awaiting operator review of 11 INT items, then INT-005/006/007/008/009/010/011 execution order
Last action: Read v3_app.jsx (2138 lines, 3 chunks) and v3_ext.jsx (1262 lines, 2 chunks) end-to-end. Found 5 mock-content violations missed by grep (LOG_LINES generator, BTC regime hardcoded card, heart-beat chip, runtime-safe badge fakery, "How it trades" paragraph) + 1 unwired action (Modify stop has no input). All filed as INT-006 through INT-011. OQ-6 (runbooks) resolved lenient with STATIC-DOC marker policy. Total checklist: 11 items, all P0/P1 except 3 P2/P3 cleanup.
Resume:  Begin Step 1A — fetch the design source (Anthropic Design handle `52eqT8oU0saztd5w9eX3mw`, `Nautilus Trader UI v3.html`) via WebFetch; extract every page, component, field, action, mock value into NUI_INTEGRATION_MAP.md. Then Step 1B — read [manager.py](nui/manager/manager.py) (178 KB, in chunks), [pg_endpoints.py](nui/manager/pg_endpoints.py), [pg_trades.py](nui/manager/pg_trades.py), [notifications.py](nui/manager/notifications.py), [upnl_stream.py](nui/manager/upnl_stream.py), [commands.py](nui/manager/commands.py), [db.py](nui/manager/db.py), [pnl_decomposition.py](nui/manager/pnl_decomposition.py), [regime_timeline.py](nui/manager/regime_timeline.py), [init_db.sql](nui/db/init_db.sql), and the JSX components [v3_app.jsx](nui/manager/static/v3/components/v3_app.jsx), [v3_ext.jsx](nui/manager/static/v3/components/v3_ext.jsx), and the data shims [nt_data.js](nui/manager/static/v3/data/nt_data.js), [helpers.js](nui/manager/static/v3/data/helpers.js), [mock.js](nui/manager/static/v3/data/mock.js), [mock_ext.js](nui/manager/static/v3/data/mock_ext.js). Then Step 1C — populate component map. Then Step 1D — generate INT-NNN items into the checklist.
Uncommitted files: docs/sys_docs/NUI_INTEGRATION_MAP.md, docs/INTEGRATION_CHECKLIST.md, docs/SESSION_STATE.md, docs/OPEN_QUESTIONS.md (all new — bootstrap commit will introduce all four atomically).

## Next Item

ID:      DISCOVERY (will produce INT-NNN entries)
Title:   Step 1 — Discovery: build NUI_INTEGRATION_MAP and INTEGRATION_CHECKLIST from design source + backend audit
Priority: required before any P0 work

## Checklist Progress

Total: 11 | Complete: 0 | In Progress: 0 | Remaining: 11

### Section A — Mock Data Replacements (7)
- INT-003 (P0): Audit nt_data.js — already verified mock-free; remaining work = add STATIC-DOC marker for runbooks
- INT-004 (P0): Audit jsx for inline mocks — superseded by INT-006/007/008/009/010 (specific finds)
- INT-006 (P0): Delete LOG_LINES synthetic log generator (v3_app.jsx:1376-1406)
- INT-007 (P0): AggKpi BTC regime card hardcoded "A · Bull+Stable" / "BTC 68,120" (v3_app.jsx:434)
- INT-008 (P1): PortfolioPage heart-beats chip hardcoded "all green · 42s" (v3_app.jsx:449)
- INT-009 (P0): StrategyConfig runtime-safe badge fakery i%3===0 (v3_app.jsx:1339)
- INT-010 (P1): StrategyOverview "How it trades" prose hardcoded (v3_app.jsx:833-839)

### Section B — Broken UI→Backend Connections (1)
- INT-011 (P0): "Modify stop" dialog has no SL input → action always fails (v3_app.jsx:917)

### Section J — Cleanup (3)
- INT-001 (P1): Delete mock.js + mock_ext.js (depends on INT-006/007/008/009/010)
- INT-002 (P3): Document permanent exclusion of standalone tweaks-panel.jsx (depends on INT-005)
- INT-005 (P2): Remove inline V3TweaksPanel from v3_ext.jsx + v3_app.jsx (mounts at v3_app.jsx:2134)

### Recommended execution order
1. **INT-011** (Modify stop) — smallest, unblocks operator action; do first to validate workflow
2. **INT-007** (BTC regime card) — highest visibility mock, single string change
3. **INT-006** (LOG_LINES) — eliminates the largest mock blob
4. **INT-008** (heart-beats chip) — single line, derives from existing live data
5. **INT-005** (V3TweaksPanel) — code removal across 3 files, then npm rebuild
6. **INT-009** (runtime-safe badge) — needs decision: extend backend or drop column
7. **INT-010** (How it trades) — needs decision on replacement source
8. **INT-001 + INT-002** (cleanup) — after content-level INTs complete

## Pre-Bootstrap Verification (2026-04-25)

### Git State
| Check | Result |
|---|---|
| Local in sync with origin/main | ✅ `Already up to date` |
| Commit hash | `9104b8d6cd991ded64a5e54ac03cc2cae06f60d5` |
| Working tree relative to bootstrap | ✅ The 4 new `docs/` files are the only intended bootstrap content. **Out-of-scope orphan changes were detected and explicitly excluded from this commit:** `docker-compose.yml` modification (+49 lines, telegram-relay service block), `ops/telegram-relay/` (full new service tree), `postgres/init/28_telegram_relay_tables.sql`, `postgres/rollback/28_telegram_relay_tables.rollback.sql`. Those are independent in-progress work owned elsewhere — flagged to operator, untouched by bootstrap, NOT staged. |

### Container Health (9 NT-V3 containers — all healthy)
| Container | Port mapping | Status |
|---|---|---|
| `nt-v3-manager` | `0.0.0.0:8096 → 8095/tcp` | Up 43m (healthy) |
| `nt-v3-postgres` | `127.0.0.1:5433 → 5432/tcp` | Up 43m (healthy) |
| `nt-v3-health-monitor` | — | Up 43m (healthy) |
| `nt-v3-binance-data-updater` | — | Up 43m (healthy) |
| `nt-v3-docker-socket-proxy` | `2375/tcp` | Up 43m (healthy) |
| `nt-v3-s1-vd` | — | Up 43m (healthy) |
| `nt-v3-s1-vd-v12-bidir` | — | Up 43m (healthy) |
| `nt-v3-ns4dca-ctl` | — | Up 4m (healthy) |
| `nt-v3-at-v11-ho` | — | Up 43m (healthy) |

### Endpoint Probe
- `GET http://localhost:8096/api/v1/health` → `200 {"status":"ok","version":"1.0"}`

### Dependency Audit ([nui/manager/requirements.txt](nui/manager/requirements.txt))

| Package | Declared | In container | Imported in manager | Verdict |
|---|---|---|---|---|
| fastapi | 0.115.0 | 0.115.0 | yes | ✅ keep |
| uvicorn[standard] | 0.30.0 | 0.30.0 | yes | ✅ keep |
| psycopg2-binary | >=2.9.9 | 2.9.12 | yes | ✅ keep |
| psutil | 5.9.8 | 5.9.8 | yes (cpu/mem/disk in manager.py) | ✅ keep |
| **python-jose[cryptography]** | 3.3.0 | 3.3.0 | **NO** — auth.py uses stdlib `hmac` + `base64` | ❌ **DEAD — file as Section J cleanup** |
| **passlib[bcrypt]** | 1.7.4 | 1.7.4 | **NO** — login uses `hmac.compare_digest` on plaintext | ❌ **DEAD — file as Section J cleanup** |
| starlette | (transitive) | 0.38.6 | yes (BaseHTTPMiddleware) | ✅ ok as transitive |

**SDK split (correct, no action):** `nui/sdk/pg_marketdata.py` imports `pandas` but `nui/sdk/` is **not COPYed into the manager container** ([Dockerfile:28–39](nui/manager/Dockerfile#L28-L39) only copies `manager/*.py`). The SDK is loaded by the strategy_actor / runner containers, which have their own deps.

**Frontend toolchain (host):** node v18.19.1, npm 9.2.0, `static/v3/node_modules/@babel/{cli,core,preset-react}` all installed. `dist/v3_app.js` and `dist/v3_ext.js` committed (per [.gitignore comment](nui/manager/static/v3/.gitignore) "compiled output IS committed so deploy doesn't need npm").

**No bootstrap blockers.** Two dead deps will become Section J cleanup items during Step 1D. Manager runs cleanly with current deps.

## Open Questions

Both pre-bootstrap OQs resolved with file:line citations — see [OPEN_QUESTIONS.md](docs/OPEN_QUESTIONS.md):
- ✅ OQ-1 (auth mechanism) — full architecture documented, login/SSE/CSRF flows mapped
- ✅ OQ-2 (UI scope) — V3 (`/`) is the integration target; V2 (`/v2`) is rollback only, out of scope

## Health at Session End (Bootstrap)

Backend starts cleanly:  YES — `nt-v3-manager` healthy 43+ min, `/api/v1/health` returns 200
SSE stream active:       UNVERIFIED — first sprint check will probe `/api/v1/events`
Frontend loads:          UNVERIFIED — first browser-verify item will load `/`
All tests passing:       UNVERIFIED — first sprint check will run pytest
Live strategies OK:      YES — all 4 strategy containers healthy (s1-vd, s1-vd-v12-bidir, ns4dca-ctl, at-v11-ho)

## Notes

- Existing `docs/` already contains 13 ops docs (API.md, ARCHITECTURE.md, etc.) — the 4 NUI integration docs sit alongside without name collision.
- Manager port: host `8096` → container `8095` (per `docker ps` and `.env`).
- Health endpoint confirmed: `GET http://localhost:8096/api/v1/health` → `200 {"status":"ok","version":"1.0"}`.
- The React UI implementation lives at `nui/manager/static/v3/`; the design source is the Anthropic Design handle, NOT a committed `.html` file in the repo.
- Two route surfaces only: `/` (V3 — production), `/v2` (V2 — rollback). V3 is the sole integration target.
- Mock data is NOT auto-loaded by the V3 shell — must be hunted inside `nt_data.js` + `*.jsx` during Step 1.
