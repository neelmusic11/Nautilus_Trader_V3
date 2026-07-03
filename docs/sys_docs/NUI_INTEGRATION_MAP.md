# NUI Integration Map
> **⚠ DRIFT NOTICE (2026-07-03, Phase 0 audit v2):** this map is stale. Routes moved from `manager.py` `@app.*` decorators into `nui/manager/routers/*` (registered `manager.py:655-747`) and now number **119 across 12 routers**; cited line numbers below are dead. Missing newer surfaces: `/api/v1/kill-switch` (halt_flat, M-CL5), `/api/v1/admin/kill_switch/reset`, `/reports/failed-entries/dismiss`, `/dashboard/overview`, current orphan-endpoint shapes. The "36/36 REST, 38/38 SSE CONNECTED" claims are no longer verifiable at the cited locations. Current verified wiring: [`docs/PHASE0_AUDIT_V2_2026_07_03.md`](../PHASE0_AUDIT_V2_2026_07_03.md) §5.4–§5.6. A full rewrite is queued for the NUI phase (Phase 10) of the v2 engagement.


Generated: 2026-04-25
Last updated: 2026-04-25 (Step 1A + nt_data.js read complete; REST + SSE coverage verified)
Session: `32cd0a8` (post-B1)

## Sources

- **Design source (spec):** Anthropic Design handle `52eqT8oU0saztd5w9eX3mw`. **Local copy** at `/home/neelesh/Downloads/Nautilus Trader UI V3/`.
- **Implementation path (artifact):** `nui/manager/static/v3/`
- **Backend (manager runtime):** `nui/manager/*.py`
- **Telegram relay (B1):** `ops/telegram-relay/` + `nt-v3-telegram-relay` container (committed `0a30d5f`)
- **Manager URL:** `http://${HOST:-localhost}:${NT_V3_MANAGER_PORT:-8096}` → container 8095
- **UI shell route:** `GET /` → `_get_dashboard_html_v3()` ([ui_assets.py:32](nui/manager/ui_assets.py#L32))
- **Rollback shell:** `GET /v2` ([manager.py:2266](nui/manager/manager.py#L2266)) — **out of scope**

## Operator Policy (2026-04-25)

**No mocks. Anywhere. Ever.**
- All UI **data** must come from the live backend (FastAPI manager + PG + telegram-relay).
- `mock.js` and `mock_ext.js` are to be **deleted** from `nui/manager/static/v3/data/`.
- Any inline mock fallback, hardcoded sample value, or mock-shaped default must be replaced with a real endpoint call + loading/empty/error states.
- `tweaks-panel.jsx` (design-only) **stays out of the repo** AND the inline `V3TweaksPanel` in `v3_ext.jsx` **must be removed**.
- Loading/empty/error states are valid (and required) — they are NOT mocks.

**Robustness carve-out — static operational reference documentation is permitted inline.**

This carve-out exists because runbooks are read PRECISELY when the backend is unhealthy — the policy must not make the system fragile at the worst possible moment. Examples of what IS permitted inline:
- `NTStore.runbooks` (9 operational runbooks RB-01 through RB-09 at [nt_data.js:125-236](nui/manager/static/v3/data/nt_data.js#L125-L236))
- Help text, tooltip copy
- Error-code → user-action mappings (e.g. "HTTP 503 → 'Backend unreachable; check connectivity'")
- Severity → color/icon maps

What is NOT permitted inline (still mock policy):
- Any value that should reflect live system state (strategy IDs, prices, P&L, equity, positions, alerts from real events, container names, dates, counts, status)
- Sample/example data of any kind

**Disambiguation marker:** static reference content must be flagged with a `// STATIC-DOC:` comment marker so future audits can grep `STATIC-DOC` to find every legitimate inline-content site and know everything else is a mock-policy violation.

## Auth (resolved pre-discovery — see OPEN_QUESTIONS.md OQ-1)

- Login: `POST /api/v1/token/login` body `{"password": "..."}` → sets `nautilus_session` (HttpOnly) + `nautilus_csrf` (JS-readable) cookies, returns `{access_token, refresh_token}`
- Browser auth: cookies (automatic on same-origin requests including SSE)
- API auth: `Authorization: Bearer <jwt>` header
- State-changing requests: also need `X-CSRF-Token: <value of nautilus_csrf cookie>` header
- SSE: cookie-only (Bearer not accepted)
- 82 of 111 routes protected; 34 also CSRF-gated

## Status Legend

| Status | Meaning |
|---|---|
| CONNECTED | Wired end-to-end, verified in browser network tab |
| MOCK | Hardcoded value, must be replaced |
| MISSING | UI expects something backend does not provide |
| PARTIAL | Some fields wired, others not |
| UNKNOWN | Cannot confirm from source — see OPEN_QUESTIONS.md |
| WIRED | User action calls correct endpoint with correct payload |
| NOT_WIRED | Action exists in UI but makes no backend call |
| NO_ENDPOINT | Action needs an endpoint that does not exist |
| NOT_PORTED | Design has it; implementation does not include it |

## Step 1A — Design vs Implementation File Diff

| File | Design (lines) | Impl (lines) | Δ | Status |
|---|---:|---:|---:|---|
| `components/tweaks-panel.jsx` | 419 | 0 (file)/inlined as `V3TweaksPanel` | n/a | **INT-005 — remove inline** |
| `components/v3_app.jsx` | 1638 | 2138 | +500 | Modified — impl extends design (live-data hooks, etc.) |
| `components/v3_ext.jsx` | 945 | 1262 | +317 | Modified — impl extends design |
| `data/helpers.js` | 87 | 80 | −7 | Modified |
| `data/mock.js` | 421 | 421 | 0 | Byte-identical, **NOT loaded** — INT-001 deletes |
| `data/mock_ext.js` | 193 | 185 | −8 | **NOT loaded** — INT-001 deletes |
| `data/nt_data.js` | (none) | 2103 | +2103 | **Implementation-only — verified mock-free RPC adapter** |
| `Nautilus Trader UI v3.html` | 282 | rendered by `ui_assets.py::_get_dashboard_html_v3()` | n/a | Pre-compiled JSX path; no CDN babel |

## Step 1B (partial) — `nt_data.js` Architecture

`nt_data.js` is the **mock-free RPC + SSE adapter** between UI and backend. Self-documents at lines 1–39:

> "All data displayed in the UI originates exclusively from the backend API and SSE event stream. No synthetic or default data is used."
> "If a fetch fails the field stays at its empty default — never falls back to synthesized data."

### Components

| Layer | Function | Detail |
|---|---|---|
| Auth | `apiFetch()`, `doLogin()`, `_wireLoginForm()` | Bearer + cookie + auto-CSRF; 401 → relogin overlay |
| Store | `window.NTStore` | Empty-default contract object; ~30 fields |
| Transforms | `_transformStrategies/Positions/Regime/Audit/NotifFeed/Account/SystemHealth/RiskEngine/Locks/Fills` | Pure backend-shape → NTStore-shape mappers |
| Pull | `fetchAllData()` | 26 parallel REST + per-strategy fan-out; runs every 30 s |
| Push | `connectSSE()` | 38 SSE event handlers via `EventSource("/api/v1/events")` |
| Actions | `window.NTBus.*` | 30+ command methods → `apiFetch` POST → toast + refresh |
| Toast | `_toast()` | Visual feedback for every NTBus action |

## REST Endpoints — `nt_data.js` ↔ `manager.py` (36/36 = 100%)

### Global pulls (in `fetchAllData()`)
| Endpoint | Source line | manager.py | Status |
|---|---|---|---|
| `GET /api/v1/portfolio` | nt_data.js:1308 | exists | ✅ CONNECTED |
| `GET /api/v1/regime` | nt_data.js:1312 | exists | ✅ CONNECTED |
| `GET /api/v1/admin/health` | nt_data.js:1316 | exists | ✅ CONNECTED |
| `GET /api/v1/audit?limit=100` | nt_data.js:1320 | exists | ✅ CONNECTED |
| `GET /api/v1/notifications/feed?limit=50` | nt_data.js:1324 | exists | ✅ CONNECTED |
| `GET /api/v1/account-state` | nt_data.js:1335 | exists | ✅ CONNECTED |
| `GET /api/v1/risk-status` | nt_data.js:1340 | exists | ✅ CONNECTED |
| `GET /api/v1/risk/rejections?limit=50` | nt_data.js:1341 | exists | ✅ CONNECTED |
| `GET /api/v1/risk/max-notionals` | nt_data.js:1347 | exists | ✅ CONNECTED |
| `GET /api/v1/risk/rate-utilization` | nt_data.js:1360 | exists | ✅ CONNECTED |
| `GET /api/v1/component-health` | nt_data.js:1370 | exists | ✅ CONNECTED |
| `GET /api/v1/admin/upnl_stream_metrics` | nt_data.js:1374 | exists | ✅ CONNECTED |
| `GET /api/v1/admin/session` | nt_data.js:1391 | exists | ✅ CONNECTED |
| `GET /api/v1/notifications/config` | nt_data.js:1406 | exists | ✅ CONNECTED |
| `GET /api/v1/admin/nui_metadata` | nt_data.js:1427 | exists | ✅ CONNECTED |
| `GET /api/v1/admin/datafeeds` | nt_data.js:1435 | exists | ✅ CONNECTED |
| `GET /api/v1/admin/sse_clients` | nt_data.js:1452 | exists | ✅ CONNECTED |
| `GET /api/v1/admin/pg_subscribers` | nt_data.js:1471 | exists | ✅ CONNECTED |
| `GET /api/v1/reports/order-events?limit=200` | nt_data.js:1483 | exists | ✅ CONNECTED |
| `GET /api/v1/reports/failed-entries?limit=50` | nt_data.js:1224 (NTBus.refreshFailedEntries) | exists | ✅ CONNECTED |
| `GET /api/v1/admin/containers` | nt_data.js:1509 | exists | ✅ CONNECTED |
| `GET /api/v1/quotes` | nt_data.js:1530 | exists | ✅ CONNECTED |
| `GET /api/v1/admin/system-stats` | nt_data.js:1547 | exists | ✅ CONNECTED |
| `GET /api/v1/admin/db-stats` | nt_data.js:1552 | exists | ✅ CONNECTED |
| `GET /api/v1/adapter-config` | nt_data.js:1557 | exists | ✅ CONNECTED |
| `GET /api/v1/stats` | nt_data.js:1563 | exists | ✅ CONNECTED |

### Per-strategy pulls
| Endpoint | manager.py | Status |
|---|---|---|
| `GET /api/v1/strategies/{sid}/profit` | exists | ✅ CONNECTED |
| `GET /api/v1/strategies/{sid}/stats` | exists | ✅ CONNECTED |
| `GET /api/v1/strategies/{sid}/trades?status=closed&limit=50` | exists | ✅ CONNECTED |
| `GET /api/v1/strategies/{sid}/locks` | exists | ✅ CONNECTED |
| `GET /api/v1/strategies/{sid}/equity?limit=120` | exists | ✅ CONNECTED |
| `GET /api/v1/strategies/{sid}/{daily,weekly,monthly}` | exists | ✅ CONNECTED |
| `GET /api/v1/strategies/{sid}/execution_quality?days=30` | exists | ✅ CONNECTED |
| `GET /api/v1/strategies/{sid}/show_config` | exists | ✅ CONNECTED |
| `GET /api/v1/risk/funding?strategy={sid}&days=1` | exists | ✅ CONNECTED |

### Action endpoints (POST/DELETE — via NTBus)
| Endpoint | manager.py | Status |
|---|---|---|
| `POST /api/v1/strategies/{sid}/{start,stop,pause,resume,reload_config,reset_halt}` | exists | ✅ WIRED |
| `POST /api/v1/strategies/{sid}/forceexit` | exists | ✅ WIRED |
| `POST /api/v1/risk/set-state` (kill switch) | exists | ✅ WIRED |
| `POST /api/v1/strategies/{sid}/locks` + `DELETE .../locks/{id}` | exists | ✅ WIRED |
| `POST /api/v1/notifications/config` | exists | ✅ WIRED |
| `POST /api/v1/strategies/{sid}/trades/{id}/{modify_stop,reduce}` | manager.py:3153, 3174 | ✅ WIRED |
| `POST /api/v1/strategies/{sid}/orders/resubmit` | exists | ✅ WIRED |
| `POST /api/v1/admin/reconcile`, `POST /api/v1/strategies/{sid}/{reconcile,recon/{adopt,accept}}` | exists | ✅ WIRED |
| `GET /api/v1/admin/orphans?stale_hours=`, `POST /api/v1/admin/orphans/{mark-closed,purge}` | exists | ✅ WIRED |
| `POST /api/v1/admin/container/{name}/{restart,stop}` | exists | ✅ WIRED |
| `POST /api/v1/admin/heartbeats/clear` | exists | ✅ WIRED |
| `POST /api/v1/admin/manager/restart` | exists | ✅ WIRED |
| `POST /api/v1/admin/pg/{vacuum,backup,migrate}` | exists | ✅ WIRED |
| `GET /api/v1/admin/logs/archive?hours=`, `GET /api/v1/admin/container-logs?...` | exists | ✅ WIRED |

**REST coverage: 36/36 confirmed**.

## SSE Events — `nt_data.js` ↔ backend (38/38 = 100%)

Backend emits via `_broadcast_sse(event_type, payload)` ([manager.py:186](nui/manager/manager.py#L186)). Sources:
- **PG NOTIFY → SSE map** ([upnl_stream.py:43-77](nui/manager/upnl_stream.py#L43-L77)) — 33 events
- **UPNL_TICK special path** ([upnl_stream.py:212](nui/manager/upnl_stream.py#L212)) — coalesced into `upnl_tick`
- **Direct `_broadcast_sse` calls in manager.py** ([manager.py:276/314/325/334](nui/manager/manager.py#L276)) — 4 events: `strategy_update`, `trade_update`, `log`, `equity_update`

| Event | Backend source | UI handler | Status |
|---|---|---|---|
| `upnl_tick` | UPNL coalesce | nt_data.js:1861 | ✅ CONNECTED |
| `quote_tick` | NOTIFY map | nt_data.js:1891 | ✅ CONNECTED |
| `trade_tick` | NOTIFY map | nt_data.js:1909 | ✅ CONNECTED |
| `order_event` | NOTIFY map | nt_data.js:1919 | ✅ CONNECTED |
| `position_changed` | NOTIFY map | nt_data.js:1920 | ✅ CONNECTED |
| `position_adjusted` | NOTIFY map | nt_data.js:1921 | ✅ CONNECTED |
| `trade_update` | direct (manager.py:314) | nt_data.js:1922 | ✅ CONNECTED |
| `trade_entry` / `trade_exit` | NOTIFY map | nt_data.js:1923-24 | ✅ CONNECTED |
| `equity_update` | direct (manager.py:334) | nt_data.js:1925 | ✅ CONNECTED |
| `component_state` | NOTIFY map | nt_data.js:1928 | ✅ CONNECTED |
| `strategy_update` | direct (manager.py:276) | nt_data.js:1938 | ✅ CONNECTED |
| `kill_switch` / `kill_switch_ack` / `force_exit_ack` | NOTIFY map | nt_data.js:1948/57/58 | ✅ CONNECTED |
| `account_state` / `funding_rate` / `index_price` | NOTIFY map | nt_data.js:1961/69/77 | ✅ CONNECTED |
| `component_alert` / `ws_health` / `instrument_status` / `instrument_alert` | NOTIFY map | nt_data.js:1982/85/93/96 | ✅ CONNECTED |
| `reconciliation_log` / `reconciliation_alert` / `reconciliation_status` / `recon_order_event` | NOTIFY map | nt_data.js:2001/02/10/13 | ✅ CONNECTED |
| `risk_state_change` / `queue_alert` / `position_check_discrepancy` | NOTIFY map | nt_data.js:2018/30/33 | ✅ CONNECTED |
| `heartbeat_stale` / `heartbeat_recovered` / `cache_integrity_fail` / `signal_event` / `external_order` | NOTIFY map | nt_data.js:2038/41/44/47/50 | ✅ CONNECTED |
| `log` | direct (manager.py:325) | nt_data.js:2055 | ✅ CONNECTED |
| `msgbus_diagnostic` | NOTIFY map | nt_data.js:2066 | ✅ CONNECTED |
| `stats_calculated` | NOTIFY map | nt_data.js:2071 | ✅ CONNECTED |
| `venue_positions_snapshot` | NOTIFY map | nt_data.js:2078 | ✅ CONNECTED |

**SSE coverage: 38/38 confirmed**.

## Telegram Relay Surface (B1 — added to scope 2026-04-25)

### Strategy metadata read path (W1.T3 / AUD-009 — 2026-05-22)

`/strategy_config <sid>` in the Telegram bot resolves via
[`ops/telegram-relay/queries.py::get_strategy_config`](ops/telegram-relay/queries.py).
**The implementation is PG-only**: `SELECT key,value FROM metadata WHERE strategy_id=%s AND key LIKE 'config_%%'`,
prefix-stripped, returned as a flat dict.

The legacy YAML reparse path (`_load_strategy_yaml` + `_flatten_strategy_yaml_config`)
was **dropped in commit TBD** (W1.T3). Telegram-relay's container does NOT
bind-mount `CONFIG_DIR`, so the legacy path returned `{}` for every strategy
(AUD-009 PARTIALLY-VERIFIED HIGH; manifested as a sparse `/strategy_config` reply
for 9 of 10 strategies). The metadata table is the canonical source.

The 6 canonical `config_*` keys per strategy:
`config_initial_equity`, `config_venue`, `config_timeframe`, `config_dry_run`,
`config_max_long_trades`, `config_max_short_trades` (plus `config_account`
written separately by [`nui_bridge_actor.py:587`](strategies/shared/nui_bridge_actor.py#L587)).

How they get into PG:
1. **Runner seed at strategy boot** (forward-looking, every restart):
   `strategies.shared.nui_pg_wiring.seed_strategy_config_metadata(client, cfg)` —
   called automatically by `init_nui_and_pg` (covers S2/S3/S4/S5/S8/demo)
   and called inline in custom-init strategies (S1V1C/S1V12/S6/S7/S11).
2. **One-shot backfill of existing strategy_ids** (historical state repair):
   [`postgres/init/37_aud009_backfill_strategy_config_metadata.sql`](postgres/init/37_aud009_backfill_strategy_config_metadata.sql)
   UPSERTs 54 rows with `ON CONFLICT DO NOTHING` so runner-seeded values are preserved.

CI gate: [`tests/test_telegram_strategy_config_nonsparse.py`](tests/test_telegram_strategy_config_nonsparse.py)
asserts `len(get_strategy_config(sid)) >= 6` for every live strategy.

### Other relay surfaces

| Surface | Backend source | UI presence today | Suggested integration |
|---|---|---|---|
| Notification feed | `notification_events` table; populated by relay [relay.py:243-253](ops/telegram-relay/relay.py#L243-L253); already exposed via `GET /api/v1/notifications/feed` | **CONNECTED** via nt_data.js:1324 → `NTStore.notifFeed` | Already plumbed; verify rendering during JSX read |
| Command log | `command_log` table (postgres/init/28) | None | Section I — "Command History" page |
| Kill switch state (in-memory) | `KillSwitchState` in relay; PG writes via metadata table | Partially — `NTStore.manager.killSwitch` derived from nui_metadata; no UI for arming relay-side kill | Section C/I — confirm Kill Switch UI talks to the SAME state the relay daemon watches |
| Mute state | `MuteState` in-memory (relay-only) | None | Section D + I — needs API (`/api/v1/notifications/mute`) AND UI toggle |
| Bot status / chat ID | `chat_id_store.py`; relay reads at startup | None | Section D + I — needs `GET /api/v1/admin/telegram-status` returning `{bot_username, chat_id_set, last_message_at}` |
| Auto-remediation history | `auto_remediation.py` rules engine; logs to `notification_events` | Indirect via notif feed | Section H — surface as filterable feed view |

## Component Map

_To be populated during JSX deep-read (in progress)._

## Backend Inventory Summary

### Endpoints
- **Total `@app.METHOD` routes:** 111
- **Auth-gated (require_auth):** 82
- **CSRF-gated (require_csrf_token):** 34
- **Public:** 6 (ping, version, health, login, refresh, debug/msgbus)
- **HTML shells:** 2 (`/`, `/v2`)
- **Used by nt_data.js:** 36 unique paths (all confirmed exist)
- **Possibly unused by UI (Section E candidates — full enumeration pending):** ~73 endpoints — many are per-strategy variants of confirmed endpoints; genuine "no UI consumer" count likely small. Will enumerate during Step 1B continuation.

### SSE
- **Distinct event types broadcast:** 38
- **UI handlers:** 38
- **Coverage: 100%**

### DB Tables
- Existing core: `strategies`, `equity_snapshots`, `metadata`, `pair_locks`, `nui_commands`, `nui_audit_log`, `notification_events`, `events` (NOTIFY queue), plus all per-strategy analytics tables
- **B1 additions (postgres/init/28):** `command_log`, `relay_state`

### Background Workers
- **Manager-side:** SSE broadcaster (in-process), `_upnl_pg_subscriber` (threading), `_upnl_sse_flusher` (asyncio coalescer)
- **Telegram relay (separate container):** 11+ asyncio tasks (bot-poller, docker-events, restart-poller, staleness-poller, stats-poller, daily-summary, kill-switch, margin-poller, auto-remediation, pg-sub)
- **Health monitor container** + **binance-data-updater container** + **postgres** + **docker-socket-proxy**

## Summary Table

_Per-component breakdown to be filled during JSX read._

## Unconsumed Backend Features (preliminary)

| Endpoint / SSE Event | Source | Should surface in | Priority |
|---|---|---|---|
| `command_log` table | postgres/init/28 | Command History page | P2 |
| `relay_state` table | postgres/init/28 | (operator-only debug) | P3 |
| Kill switch arming on relay daemon | KillSwitchState in relay | Confirm UI kill talks to same state | P0 |
| Mute toggle for telegram alerts | MuteState in relay | Settings → Notifications → Mute switch | P1 |
| Bot status / chat ID | chat_id_store | Settings → Telegram bot status | P2 |
| `/api/v1/debug/msgbus` (NAUTILUS_DEBUG=1) | manager.py:567 | Operator debug tab | P3 |
| Per-strategy endpoints not yet called by nt_data.js (e.g. `/profit_all`, `/performance`, `/entries`, `/exits`, `/mix_tags`, `/count`, `/balance`, `/metadata`, `/metadata_schema`, `/health`, `/logs`) | manager.py | Verify needed during JSX read | P2 |
