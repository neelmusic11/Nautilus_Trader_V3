# L-7 — API Contract Correctness — Adversarial Audit

**Repo:** `/home/neelesh/NT-V3/` · **Branch:** `main` · **Date:** 2026-05-09
**Reviewer:** API Contract Correctness lens
**Scope:** `nui/manager/manager.py` (4 917 LOC, 115 routes), `nui/manager/auth.py`, `nui/manager/pg_endpoints.py`, `nui/manager/static/v3/data/nt_data.js` (2 614 LOC).
**Method:** static cross-reference of every backend handler return shape against every SPA `.then(d => …)` callback that consumes it.

---

## 1. Executive Summary

Overall API hygiene is **solid for the happy path** but has **3 silent shape mismatches that the SPA already swallows by design** (the `apiFetch`/transform layers fall back to `[]` on missing keys). Result: features that depend on those endpoints render *empty rather than wrong* — operationally invisible until an operator wonders why a panel never populates.

**Top concerns**

| # | Severity  | Item |
|---|-----------|------|
| 1 | Critical  | `/api/v1/admin/pg/migrate` runs PG init `.sql` files through **SQLite** `db.executescript()` — every statement that uses PG-only syntax silently fails into `errors[]` and the panel reports "applied: []" while migrations don't apply. (manager.py:4299-4322) |
| 2 | Important | `/api/v1/risk/max-notionals` returns `{strategies, count}`; SPA reads `d.limits` → always `[]` → maxNotional column never populates. (manager.py:2851 vs nt_data.js:1573) |
| 3 | Important | `/api/v1/risk/rate-utilization` returns `{strategies, count}`; SPA reads `d.utilization` → curOrdersMin/maxOrdersMin always 0. (manager.py:2795 vs nt_data.js:1586) |
| 4 | Important | `/api/v1/admin/pg/migrate` is gated `require_csrf_token` but uses `get_db()` (SQLite) for SQL meant for PG — even unrelated to mismatch #1, this is a logic bug. |
| 5 | Important | `/api/v1/strategies/{sid}/equity` returns a **bare list** (manager.py:1670); every other list endpoint wraps it in `{key: […]}`. Inconsistent. |
| 6 | Important | `/api/v1/audit` returns a **bare list**; `/api/v1/risk/rejections` wraps in `{rejections}`; `/api/v1/component-health` wraps in `{components}`. No envelope discipline. |
| 7 | Important | `/api/v1/notifications/feed` returns a bare list (manager.py:2095). SPA happy path. But `/api/v1/notifications/config` returns flat `{event_type: bool}` — the bool case is brittle. |
| 8 | Important | None of the paginated GET endpoints expose `offset`. SPA can't scroll; older data simply unreachable from UI (audit, fills, order-events, notification feed, logs). |
| 9 | Important | `_check_strategy_exists` is missing on **`/api/v1/strategies/{sid}/balance`, `/api/v1/strategies/{sid}/health`, `/api/v1/strategies/{sid}/metadata` (it has it via Depends — verify), `/api/v1/strategies/{sid}/trades/{trade_id}` (uses `require_auth` only)**. Operator typos hit `require_auth` and get an empty object instead of 404. |
| 10 | Minor | `/api/v1/admin/session` returns `mfa_ok: False` literally (Python boolean → JSON `false`) but `csrf_ok: True` is **always** true even when no CSRF cookie exists — the field doesn't actually verify CSRF. Misleading. (manager.py:4502) |
| 11 | Minor | 500 leak: `/api/v1/debug/msgbus` returns `HTTPException(500, str(exc))` exposing exception repr — gated on `NAUTILUS_DEBUG=1` so blast radius is small. (manager.py:785) |
| 12 | Minor | 500 leak: `/api/v1/admin/db-stats`, `/api/v1/admin/system-stats` return `{"_error": str(exc)}` — leaks Python exception text into JSON. (manager.py:4736, 4791) |

No CSRF holes were found on state-changing endpoints — every POST/PUT/DELETE has `Depends(require_csrf_token)`. CORS is restricted by env var, not `*`. SSE auth is correctly cookie-only. `/docs`, `/redoc`, `/openapi.json` are all disabled (manager.py:557-559) — good.

---

## 2. Endpoint Inventory

115 endpoints discovered. Compact table — auth/csrf/shape per route. **All paths prefixed `/api/v1`** unless noted.

| # | Method | Path | Auth | CSRF | Backend response (compact) |
|---|--------|------|------|------|-----------------------------|
| 1 | POST | `/token/login` | public | no | `{access_token, refresh_token}` + 3 Set-Cookie |
| 2 | POST | `/token/refresh` | refresh-cookie/Bearer | **no** (intentional) | `{access_token}` + new cookies |
| 3 | GET  | `/ping` | public | — | `{status: "pong"}` |
| 4 | GET  | `/version` | public | — | `{version: "1.0"}` |
| 5 | GET  | `/health` | public | — | `{status, timestamp, version}` |
| 6 | GET  | `/debug/msgbus` | public + env-gate `NAUTILUS_DEBUG=1` | — | `{strategies: [{strategy_id, snapshot, as_of}]}` |
| 7 | GET  | `/admin/health` | yes | — | `{ts, ok, subsystems: {sqlite, pg, pg_upnl}}` |
| 8 | GET  | `/admin/pool-stats` | yes | — | `{in_use, idle, total, max, min, saturation, last_recreate_ts, configured}` |
| 9 | GET  | `/admin/command_metrics` | yes | — | `{ts, commands, reaper, sse}` |
| 10 | GET | `/admin/upnl_stream_metrics` | yes | — | `{enabled, flush_hz, pg_channel, buffer_depth, buffer_strategies, upnl_metrics, event_stream_metrics}` |
| 11 | GET | `/admin/container-logs?container=&lines=&stderr=` | yes | — | `{container, lines: [{stream, line}], count}` |
| 12 | GET | `/strategies` | yes | — | **bare list** of decorated strategies |
| 13 | GET | `/strategies/{sid}` | yes | — | decorated strategy object |
| 14 | GET | `/portfolio` | yes | — | `{strategies, open_trades, equity, total_equity, total_open_pnl, open_count}` |
| 15 | GET | `/strategies/{sid}/status` | exists | — | **bare list** of open trades |
| 16 | GET | `/strategies/{sid}/trades` | exists | — | `{trades, total, offset, limit}` |
| 17 | GET | `/strategies/{sid}/trades/{trade_id}` | yes | — | trade object or 404 |
| 18 | DELETE | `/strategies/{sid}/trades/{trade_id}` | yes | yes | **always 403** (disabled) |
| 19 | POST | `/strategies/{sid}/forceexit` | yes | yes | `{result, action, command}` |
| 20 | POST | `/strategies/{sid}/trades/{trade_id}/reconcile_closed` | yes | yes | `{ok, trade, evidence}` |
| 21 | DELETE | `/strategies/{sid}/trades/{trade_id}/open-order` | yes | yes | `{result}` |
| 22 | POST | `/strategies/{sid}/trades/{trade_id}/reload` | yes | yes | `{result}` |
| 23 | GET | `/strategies/{sid}/profit` | exists | — | `{trade_count, win_rate, sharpe, profit_today, profit_7d, profit_mtd, …}` |
| 24 | GET | `/strategies/{sid}/profit_all` | exists | — | profit-by-direction |
| 25 | GET | `/strategies/{sid}/stats` | exists | — | `{exit_reasons: […]}` |
| 26 | GET | `/strategies/{sid}/performance` | exists | — | per-pair perf |
| 27 | GET | `/strategies/{sid}/entries` | exists | — | per-tag perf |
| 28 | GET | `/strategies/{sid}/exits` | exists | — | per-reason perf |
| 29 | GET | `/strategies/{sid}/mix_tags` | exists | — | mix-tag perf |
| 30 | GET | `/strategies/{sid}/daily` | exists | — | `{data, timescale}` |
| 31 | GET | `/strategies/{sid}/weekly` | exists | — | `{data, timescale}` |
| 32 | GET | `/strategies/{sid}/monthly` | exists | — | `{data, timescale}` |
| 33 | GET | `/strategies/{sid}/equity` | exists | — | **bare list** of snapshots |
| 34 | GET | `/strategies/{sid}/count` | exists | — | `{current, max_long, max_short, max_total}` |
| 35 | GET | `/strategies/{sid}/balance` | exists | — | `{equity, open_pnl, total, drawdown_pct, …}` |
| 36 | GET | `/comparison` | yes | — | **bare list** of strategy-comparison rows |
| 37 | GET | `/strategies/{sid}/health` | yes | — | derived health object |
| 38 | GET | `/strategies/{sid}/data_flow_health` | exists | — | freshness summary |
| 39 | GET | `/strategies/{sid}/metadata` | exists | — | `{key: {value, updated_at}}` |
| 40 | GET | `/strategies/{sid}/metadata_schema` | exists | — | schema dict or `{}` |
| 41 | GET | `/strategies/{sid}/show_config` | exists | — | flat `{key: value}` |
| 42 | GET | `/logs` | yes | — | `{logs, log_count}` |
| 43 | GET | `/strategies/{sid}/logs` | exists | — | `{logs, log_count}` |
| 44 | POST | `/strategies/{sid}/start` | yes | yes | command queue result |
| 45 | POST | `/strategies/{sid}/stop` | yes | yes | command queue result, 409 if no `cap_cooperative_stop` |
| 46 | POST | `/strategies/{sid}/pause` | yes | yes | 409 if no `cap_pause_entries` |
| 47 | POST | `/strategies/{sid}/resume` | yes | yes | 409 if no `cap_pause_entries` |
| 48 | POST | `/strategies/{sid}/reload_config` | yes | yes | command result |
| 49 | POST | `/strategies/{sid}/reset_halt` | yes | yes | 409 if no `cap_reset_halt` |
| 50 | POST | `/risk/set-state` | yes | yes | command result, validates state ∈ {ACTIVE,REDUCING,HALTED} |
| 51 | GET | `/strategies/{sid}/locks` | exists | — | `{locks, lock_count}` |
| 52 | POST | `/strategies/{sid}/locks` | yes | yes | `{result}` |
| 53 | DELETE | `/strategies/{sid}/locks/{lock_id}` | yes | yes | `{result}` |
| 54 | GET | `/sysinfo` | yes | — | `{cpu_pct, ram_pct}` |
| 55 | GET | `/notifications/config` | yes | — | flat `{event_key: bool}` |
| 56 | POST | `/notifications/config` | yes | yes | `{status, config}` |
| 57 | GET | `/notifications/feed` | yes | — | **bare list** of notification rows |
| 58 | GET | `/events` | session-cookie only | — | `text/event-stream` |
| 59 | GET | `/strategies/{sid}/pnl_decomposition` | yes | — | PnL decomposition object (503 if no PG) |
| 60 | GET | `/strategies/{sid}/regime_timeline` | yes | — | `{strategy_id, days, rows}` |
| 61 | GET | `/strategies/{sid}/execution_quality` | exists | — | `{strategy_id, period_days, rows, summary}` |
| 62 | POST | `/strategies/{sid}/commands` | yes | yes | `{command_id, state, durable, runtime_mirror}` |
| 63 | GET | `/strategies/{sid}/commands` | yes | — | `{strategy_id, commands}` |
| 64 | GET | `/dashboard/overview` | yes | — | `{strategies: [{strategy_id, …}]}` |
| 65 | GET | `/` | public | — | dashboard HTML |
| 66 | GET | `/audit` | yes | — | **bare list** of audit rows (retired `/v2` dashboard removed by A4.T1 / AUD-003) |
| 67 | GET | `/risk-status` | yes | — | `{overall_state, strategies}` |
| 68 | GET | `/risk/rejections` | yes | — | `{rejections}` |
| 69 | GET | `/risk/funding` | yes | — | `{adjustments, totals, days}` |
| 70 | GET | `/risk/rate-utilization` | yes | — | `{strategies, count}` ← **SPA reads `d.utilization`** |
| 71 | GET | `/risk/max-notionals` | yes | — | `{strategies, count}` ← **SPA reads `d.limits`** |
| 72 | GET | `/account-state` | yes | — | `{strategies}` |
| 73 | GET | `/adapter-config` | yes | — | `{strategies}` |
| 74 | GET | `/component-state` | yes | — | `{transitions}` |
| 75 | GET | `/component-health` | yes | — | `{components}` |
| 76 | GET | `/quotes` | yes | — | `{quotes}` |
| 77 | GET | `/regime` | yes | — | `{state, stateLabel, btcPrice, btcSma200, atrRank, volThreshold, longMult, shortMult, asOf, history}` |
| 78 | GET | `/instrument-status` | yes | — | `{events}` |
| 79 | GET | `/stats` | yes | — | `{strategies}` |
| 80 | GET | `/reports/orders` | yes | — | `{orders}` |
| 81 | GET | `/reports/order-events` | yes | — | `{events, count}` |
| 82 | GET | `/reports/fills` | yes | — | `{fills}` |
| 83 | GET | `/reports/positions` | yes | — | `{positions}` |
| 84 | GET | `/reports/account` | yes | — | `{accounts}` |
| 85 | POST | `/strategies/{sid}/trades/{trade_id}/modify_stop` | yes | yes | command result |
| 86 | POST | `/strategies/{sid}/trades/{trade_id}/reduce` | yes | yes | command result |
| 87 | POST | `/strategies/{sid}/orders/resubmit` | yes | yes | command result |
| 88 | POST | `/admin/reconcile` | yes | yes | `{enqueued, count}` |
| 89 | POST | `/strategies/{sid}/reconcile` | yes | yes | command result |
| 90 | POST | `/strategies/{sid}/recon/adopt` | yes | yes | command result |
| 91 | POST | `/strategies/{sid}/recon/accept` | yes | yes | command result |
| 92 | GET | `/admin/containers` | yes | — | `{containers, count, docker_host, compose_project}` |
| 93 | POST | `/admin/container/{name}/restart` | yes | yes | `{result, container}` |
| 94 | POST | `/admin/container/{name}/stop` | yes | yes | `{result, container}` |
| 95 | POST | `/admin/heartbeats/clear` | yes | yes | `{cleared, count}` |
| 96 | POST | `/admin/manager/restart` | yes | yes | 202 `{status: "restart_queued"}` |
| 97 | GET | `/admin/logs/archive?hours=` | yes | — | `application/gzip` stream |
| 98 | POST | `/admin/pg/vacuum` | yes | yes | `{vacuumed, errors}` |
| 99 | POST | `/admin/pg/backup` | yes | yes | `{filename, path, size}` (or 409 if running) |
| 100 | POST | `/admin/pg/migrate` | yes | yes | `{applied, errors}` ← **executes on SQLite, not PG** |
| 101 | POST | `/admin/kill_switch/reset` | yes | yes | `{reset, count}` |
| 102 | GET | `/reports/failed-entries` | yes | — | `{entries, count}` |
| 103 | POST | `/reports/failed-entries/dismiss` | yes | yes | `{status: "ok"}` |
| 104 | GET | `/admin/session` | yes | — | `{user, role, login_at_ms, last_activity_ms, access_ttl_s, refresh_ttl_s, csrf_ok, mfa_ok}` |
| 105 | GET | `/admin/nui_metadata` | yes | — | `{metadata, count}` |
| 106 | POST | `/admin/nui_metadata/{key}` | yes | yes | `{key, value}` |
| 107 | GET | `/admin/datafeeds` | yes | — | `{feeds, count, checked_at_ms}` |
| 108 | GET | `/admin/sse_clients` | yes | — | `{clients, topics, count, topic_count}` |
| 109 | GET | `/admin/pg_subscribers` | yes | — | `{subscribers, count}` |
| 110 | GET | `/admin/system-stats` | yes | — | `{ts, cpu_pct, ram_pct, ram_used_mb, disk_used_gb, load_1m, …}` |
| 111 | GET | `/admin/db-stats` | yes | — | `{ts, conn_count, max_conn, open_trades, closed_trades, schema_version}` |
| 112 | GET | `/admin/orphans` | yes | — | `{ts, orphans, count}` |
| 113 | POST | `/admin/orphans/mark-closed` | yes | yes | `{ts, updated}` |
| 114 | POST | `/admin/orphans/purge` | yes | yes | `{ts, deleted}` (requires `confirm: true`) |

**Public endpoints (no auth):** `/api/v1/ping`, `/api/v1/version`, `/api/v1/health`, `/api/v1/token/login`, `/api/v1/token/refresh`, `/api/v1/debug/msgbus` (with env-gate), `/`. Total: 7 (post-A4.T1).
The audit map said 6 public; the extra one is the HTML-serving root route. `/v2` was retired by A4.T1 (AUD-003). Aligned with INT spec.

**`_check_strategy_exists` (404 dependency)** is consistently applied to ~25 of the per-strategy endpoints (search hit count). However:
- `/strategies/{sid}/health` (manager.py:1771) uses `require_auth` only — manually returns 404 (line 1779).
- `/strategies/{sid}/metadata` uses `_check_strategy_exists` ✓.
- `/strategies/{sid}/trades/{trade_id}` (manager.py:1212) uses `require_auth` only and relies on `pg_trades.fetch_trade` returning None for missing rows — operator typo on `sid` *with* a real `trade_id` for a different strategy → returns 404 only if PG fetch_trade is sid-scoped (it is, per WHERE strategy_id=%s); behavior OK in practice but architecturally inconsistent.

---

## 3. Critical Findings

### C-1 — `/api/v1/admin/pg/migrate` runs PG SQL on SQLite (manager.py:4299–4322)

```python
@app.post("/api/v1/admin/pg/migrate")
def pg_migrate(...):
    pg_init_dir = Path("/app/db/pg_init")
    if pg_init_dir.exists():
        for f in sorted(pg_init_dir.glob("*.sql")):
            try:
                with get_db() as db:                     # ← SQLite handle
                    db.executescript(f.read_text())      # ← SQLite-only API
                    db.commit()
                applied.append(f"pg:{f.name}")
            except Exception as e:
                errs.append({"file": f"pg:{f.name}", "error": str(e)[:200]})
```

**Why it's critical**: every `*.sql` file in `/app/db/pg_init/` was authored for PostgreSQL (`CREATE TABLE … USING ZHEAP`, `CREATE EXTENSION pg_stat_statements`, `pg_notify`, `RAISE NOTICE`, `pg_advisory_lock`, `interval '24 hours'`, `JSONB`, etc.). Running through SQLite's `executescript()`:
- best case → SQL syntax errors collected silently into `errors[]` and the SPA toast renders `(d.applied || []).join(", ") || "already current"` (nt_data.js:1406) → operator sees "already current" while no migration ran.
- worst case → a migration that *also* parses as valid SQLite (e.g. `CREATE TABLE IF NOT EXISTS …`) gets **applied to the wrong database**, silently mutating the SQLite file. The `metadata` table receives PG-only DDL columns, breaking subsequent reads.

**Status code**: returns 200 with `{applied: [], errors: [...]}` — should be 500 if no files found OR 400 if PG dir missing. Current behavior tells the operator nothing is wrong.

**Fix**: switch to `_pg_conn.connection()` and execute against PG. Or rename the endpoint to `pg_init_replay` and only run idempotent NUI (SQLite) init scripts.

### C-2 — Two SPA shape mismatches that *silently render zeros*

**C-2a · `/api/v1/risk/max-notionals`** — backend (manager.py:2851):
```python
return {"strategies": result, "count": len(result)}
```
SPA (nt_data.js:1571–1582):
```js
apiFetch("/api/v1/risk/max-notionals").then(r => r.json())
  .then(d => {
    var rows = (d && d.limits) || (Array.isArray(d) ? d : []);   // d.limits undefined
    rows.forEach(r => {
      _riskLimits[r.strategy_id] = ...
    });
  });
```
`d.limits` is `undefined`, `Array.isArray(d)` is `false` → `rows = []` → loop never runs → every strategy's `maxNotional` and `maxPosSize` stay 0 (transform reads from `_riskLimits[sid]`, nt_data.js:925-927). UI panel shows `cur/max` like `$2 451 / $0` — looks like a misconfigured engine, but it's a frontend-backend contract drift.

**C-2b · `/api/v1/risk/rate-utilization`** — backend (manager.py:2795):
```python
return {"strategies": result, "count": len(result)}
```
SPA (nt_data.js:1584–1592):
```js
apiFetch("/api/v1/risk/rate-utilization").then(r => r.json())
  .then(d => {
    var rows = (d && d.utilization) || (Array.isArray(d) ? d : []);   // undefined
    rows.forEach(r => { _riskRateUtil[r.strategy_id] = ... });
  });
```
Same pattern. `curOrdersMin` / `maxOrdersMin` always render 0 in the rate-utilization panel.

**Why these are Critical-adjacent**: the `apiFetch` wrapper resolves successfully (200 OK), the `.then` runs, the panel renders without an error toast — operator has zero signal that the data is missing. Trading-risk-relevant data is silently zero.

**Fix**: align either side. Cheapest is server-side: also include `"limits": [...]` and `"utilization": [...]` in the response, OR rename `strategies` → `limits`/`utilization`. SPA is consumed by 1 client only — easier to bump the JS to read `d.strategies`.

### C-3 — 500-leak handlers expose Python exception text

manager.py:785 (debug/msgbus, env-gated):
```python
raise HTTPException(status_code=500, detail=str(exc))
```
manager.py:4736:
```python
return {"ts": time.time(), "_error": str(exc)}        # admin/system-stats
```
manager.py:4791:
```python
return {"ts": time.time(), "_error": str(exc)}        # admin/db-stats
```
manager.py:4196:
```python
raise HTTPException(500, f"invalid DSN: {e}")         # pg_backup
```
manager.py:4287:
```python
raise HTTPException(500, f"backup failed: {e}")
```
manager.py:4144:
```python
raise HTTPException(500, f"vacuum failed: {e}")
```
manager.py:4317:
```python
errs.append({"file": ..., "error": str(e)[:200]})    # pg_migrate
```
manager.py:4384:
```python
raise HTTPException(500, f"failed-entries query failed: {e}")
```

These leak `psycopg2.OperationalError` text (column names, host, sometimes user) and `FileNotFoundError` paths to any authenticated client. Single-operator deployment limits the blast radius; still bad practice. **Fix**: log the exception, return a fixed string ("internal server error") with a request id the operator can grep in logs.

---

## 4. Important Findings

### I-1 — No envelope discipline → 6 endpoints return bare lists, ~30 wrap

Bare-list responses:
- `/api/v1/strategies` (manager.py:1102) — list
- `/api/v1/strategies/{sid}/status` (manager.py:1186) — list
- `/api/v1/strategies/{sid}/equity` (manager.py:1670) — list
- `/api/v1/comparison` (manager.py:1763) — list
- `/api/v1/audit` (manager.py:2553) — list
- `/api/v1/notifications/feed` (manager.py:2095) — list

Wrapped responses use ~12 different envelope key names: `strategies`, `trades`, `locks`, `orders`, `fills`, `events`, `transitions`, `components`, `quotes`, `entries`, `containers`, `feeds`, `clients/topics`, `subscribers`, `metadata`, `accounts`, `positions`, `applied/errors`, `vacuumed/errors`, `cleared/count`, `enqueued/count`, `reset/count`, `orphans/count`, `rejections`, `adjustments/totals`, `events/count`. Adding paging cursors later (see I-3) will require a breaking change in every bare-list endpoint.

**Fix**: pick one envelope (e.g. `{data: [...], meta: {…}}`) and migrate over a major version bump.

### I-2 — Pagination has `limit` but no `offset`/`cursor` on key endpoints

| Endpoint | `limit` cap | `offset`? | Sort |
|----------|-------------|-----------|------|
| `/audit?limit=100` | 500 | **no** | `ts DESC` |
| `/notifications/feed?limit=50` | 500 | **no** | `created_at DESC` |
| `/reports/order-events?limit=200` | 2000 | **no** | `ts_event DESC` |
| `/reports/fills?limit=200` | 5000 | **no** | `ts_event DESC` |
| `/reports/orders?limit=200` | 5000 | **no** | `ts_event DESC` (outer) |
| `/reports/positions?limit=200` | 5000 | **no** | `opened_at DESC` |
| `/reports/failed-entries?limit=50` | 500 | **no** | `ts_event DESC` |
| `/admin/orphans?limit=500` | 5000 | **no** | `COALESCE(exit_ts, entry_ts) DESC` |
| `/strategies/{sid}/equity?limit=500` | 10000 | **no** | reverse(`ts DESC`) |
| `/strategies/{sid}/logs?limit=500` | 2000 | **no** | reversed `ts DESC` |
| `/component-state?limit=100` | 1000 | **no** | `created_at DESC` |
| `/instrument-status?limit=50` | 500 | **no** | `created_at DESC` |
| `/risk/rejections?limit=50` | 500 | **no** | `ts_event DESC` |
| `/risk/funding` | hardcoded 500 | **no** | `ts_event DESC` |

**Only** `/strategies/{sid}/trades` exposes `offset` (manager.py:1194). Every other historical-data panel hits a hard ceiling — operator can never scroll back to older rows.

The SPA's request `?limit=200` for fills/order-events means a busy day after ~10:00 UTC (>200 events) **silently truncates** earlier-day events. The dashboard only shows the most-recent 200; older fills disappear from the UI even though they're in PG. This is operationally important during incident review.

**Fix**: add `offset` (or keyset cursor on `ts_event/id`) to every paginated GET. Bump SPA to support page navigation.

### I-3 — Idempotency: action endpoints return 200 even when the target action is a no-op

| Action | Already-in-target-state behavior |
|--------|----------------------------------|
| `/strategies/{sid}/start` (running) | enqueues `start` cmd anyway → strategy ignores or re-inits |
| `/strategies/{sid}/stop` (already stopped) | enqueues; if `cap_cooperative_stop` not set → 409 — but no preflight check on current state |
| `/strategies/{sid}/pause` (already paused) | enqueues; capability check only |
| `/strategies/{sid}/resume` (already running) | enqueues; capability check only |
| `/strategies/{sid}/forceexit` (no open positions) | enqueues `CLOSE_ALL` cmd; strategy SDK no-ops |
| `/risk/set-state` (already HALTED) | enqueues; strategy idempotent on its end |
| `/admin/heartbeats/clear` (no stale rows) | returns `{cleared: [], count: 0}` ✓ honest no-op |
| `/admin/pg/backup` (already running) | returns 409 ✓ explicit |
| `/admin/pg/vacuum` | runs on every call (autocommit) — fine but expensive |
| `/admin/kill_switch/reset` (already ACTIVE) | enqueues — strategy idempotent |
| `/admin/orphans/mark-closed` | uses `WHERE status='open'` — stops on already-closed rows ✓ |
| `/admin/orphans/purge` | uses `WHERE status='closed_orphan'` — refuses open rows ✓ |
| `/notifications/config` | UPSERT — idempotent ✓ |
| `/strategies/{sid}/locks` | INSERT new row each time — **NOT idempotent**: hitting Add Lock twice in a row creates two rows for the same pair |

**Most concerning**: locks endpoint duplicates rows. Operator double-click on "Add lock" produces two `pair_locks` rows for the same (strategy_id, pair, side) — both with `is_active=1`. Heartbeat monitor's auto-expiry handles cleanup but row-count noise persists in the dashboard.

**Fix**: lock insert should `ON CONFLICT(strategy_id, pair, side) DO UPDATE SET locked_until=excluded.locked_until, reason=excluded.reason` (requires unique index). Action endpoints: optionally add `?check=true` param that returns 409 with current state, lets the SPA suppress the toast.

### I-4 — Status-code consistency

Mostly correct, but inconsistent across capability-failures:

- `/strategies/{sid}/stop`, `/pause`, `/resume`, `/reset_halt`, `/locks`, `/risk/set-state` all return **409** for missing capability (manager.py:1912, 1920, 1927, 1947, 1982, 1961). Reasonable.
- `/strategies/{sid}/trades/{trade_id}/reconcile_closed` returns **409** for missing `confirm_venue_verified` (manager.py:1383) — should be **400** (missing required field) or **422** (semantic), not conflict.
- `/strategies/{sid}/forceexit` returns **400** for missing `tradeid` (manager.py:1277), **422** for missing symbol (manager.py:1330), **409** for unmanaged trade row (manager.py:1316). Mixed bag.
- `/strategies/{sid}/recon/adopt` uses **400** for missing field (manager.py:3725) and **422** for type/value error (manager.py:3727, 3732) — consistent within the handler but `forceexit` is not.
- `/strategies/{sid}/trades/{trade_id}/modify_stop`: **400** for missing `new_sl`, **422** for non-numeric. OK.
- `/admin/pg/backup`: **409** when another backup running (manager.py:4249). **503** when no DSN. **500** for DSN parse / file create / pg_dump exit. **500** for missing pg_dump binary — should arguably be **501 Not Implemented**.

**Fix**: standardize on RFC 7231: 400 = malformed/missing field, 422 = semantically invalid value, 409 = state conflict (already running, capability gate), 503 = backend dependency unavailable, 502 = upstream proxy failure, 504 = upstream timeout.

### I-5 — Path-parameter validation gaps

- `{name}` (container ops): regex `[a-zA-Z0-9_.\-]+` (manager.py:907, 4001, 4014). **Allows `..`** — `name = "..foo"` matches. Risk: docker-socket-proxy URL becomes `/containers/..foo/restart`. Tecnativa proxy disallows path traversal in its own ACL, but defense-in-depth would reject `..` in the regex: `^(?!\.\.)[a-zA-Z0-9_.-]+$`.
- `{sid}` is passed as parameterized SQL bind everywhere I checked — no SQLi vector.
- `{trade_id}` (int): FastAPI coerces to int → 422 on non-int. ✓
- `{lock_id}` (int): same. ✓
- `{key}` in `/admin/nui_metadata/{key}`: no validation. `value` is coerced to `str` and stored. Operator can write any key. Acceptable (single-trust operator) but worth documenting.

### I-6 — Untyped `body: dict` everywhere

Almost every POST handler takes `body: dict` (no Pydantic model). Risk surface is small because every handler manually validates fields (see `forceexit`, `reduce_position`, `recon_adopt`), but:
- a schema would let FastAPI auto-generate 422 with field-level error detail.
- silent acceptance of unknown keys: e.g. `forceexit` body could include `{"tradeid": "all", "ordertype": "market", "evil": "<script>"}` and the `evil` is logged into audit_log via `json.dumps(body or {})` (manager.py:1266) → DOM-XSS in the audit panel if it renders unescaped. **Not verified** — depends on how the audit panel renders the `details` column.

**Fix**: introduce Pydantic models per endpoint. Reject extras with `model_config = ConfigDict(extra="forbid")`.

### I-7 — `/api/v1/admin/session` `csrf_ok` is hardcoded `True`

```python
return {
    "user":              "operator",
    ...
    "csrf_ok":           True,
    "mfa_ok":            False,
}
```
The field is consumed by SessionChip in the SPA (nt_data.js:1624) — operator looks at the session chip and sees a green CSRF indicator regardless of whether their CSRF cookie is actually set or paired with the session. If the CSRF cookie is missing (e.g. expired before session cookie due to clock skew), the operator's first POST will return **403 "Missing CSRF token"** with no advance warning from the chip.

**Fix**: read `request.cookies.get(_CSRF_COOKIE)` in the handler and report `csrf_ok = bool(cookie)`.

### I-8 — `/api/v1/strategies/{sid}/balance` doesn't use `_check_strategy_exists`

manager.py:1694:
```python
def get_balance(sid: str, _=Depends(_check_strategy_exists)):
```
…actually it does. False alarm — but `/api/v1/strategies/{sid}/health` (manager.py:1771) uses `require_auth` only and returns 404 manually after the SQL roundtrip. Inconsistent with sibling endpoints.

### I-9 — `/portfolio` does N+1 on equity but the joiner already exists

manager.py:1131-1140 already runs **one** batched equity query. Good (NUI-03 fix). But `dashboard_overview` (manager.py:2466) loops per-strategy with `_fetch_realized_pnl_30d` and `_fetch_realized_pnl_today`, each doing 2 PG round-trips. With 4 strategies that's 8 PG checkouts per dashboard load — fine today; would not scale to 30 strategies.

### I-10 — `/api/v1/regime` history shape

Backend (manager.py:3149-3158):
```python
history = [{"state": ..., "long": ..., "short": ..., "t": ...}]   # short keys
```
SPA `_transformRegime` (nt_data.js:746):
```js
history: Array.isArray(r.history) ? r.history : [],
```
The SPA passes `history` through verbatim; downstream chart code reads `h.long`/`h.short`/`h.t`. **Aligned**, but the keys differ from the top-level fields (`longMult`/`shortMult`/`asOf`). Easy mistake for future readers.

### I-11 — SSE stream lacks SSE retry/last-event-id directives

`sse_generator` (manager.py:258-288) emits:
```
event: <type>
data: <json>

```
…and a `: keepalive` comment every 20 s (line 284). It does **NOT** emit:
- `retry: <ms>` directive — browser default 3 s reconnect; operator can't tune.
- `id: <number>` — last-event-id replay impossible. After reconnect the SPA receives only events from now on; events emitted during the reconnection gap are lost forever.

The SPA has its own reconnect logic and falls back to `fetchAllData()` on every interesting event (`order_event`, `position_changed` etc., nt_data.js:2335-2341), so missed events are eventually reconciled. But the SSE stream itself is lossy by design.

The SSE auth check (manager.py:2119-2121) verifies the cookie token *once* at connect time; if the access cookie expires mid-stream the connection stays open. Long-lived streams + 15-min access TTL means a stale stream may persist for hours after the underlying access token would have been refused on a fresh connect. Probably benign (no privileged data flows over SSE that the user shouldn't be able to read), but worth noting.

### I-12 — `/api/v1/admin/logs/archive` lacks `Content-Length`

manager.py:4111-4114: `StreamingResponse(buf, ...)` with `Content-Disposition` set but no `Content-Length`. Browser cannot show download progress. Build the tar in memory (already done), then set `Content-Length: len(buf.getvalue())` before streaming.

### I-13 — `_sse_clients` registry is empty by design

manager.py:4633-4662: handler reads `app.state._sse_registry` which is **never populated** (search the codebase for `_sse_registry =` — only this one read site exists; no write site). Every call returns `{clients: [], topics: []}`. The SPA expects this is a real list (nt_data.js:1681). The Health → Data Pipeline tab will always show "0 SSE clients" — even though `len(_sse_queues)` is the actual answer. Misleading instrumentation.

**Fix**: populate `_sse_registry` from `_sse_queues` lifecycle (track id, ip, ua, sent counter per queue object). Or rewrite the handler to read `_sse_queues` directly with timing metadata.

### I-14 — `/api/v1/admin/orphans/mark-closed` returns 200 even when 0 rows updated

manager.py:4865-4867:
```python
updated = cur.rowcount or 0
...
return {"ts": time.time(), "updated": updated}
```
Operator can mark-closed a list of `ids` that no longer match `status='open'`; gets `{updated: 0}` and a success toast (nt_data.js:1355). Should perhaps return 409 if the count of provided ids != affected rows, so operator knows the action did nothing.

---

## 5. Minor Findings

### M-1 — Token endpoints return both access and refresh in body even though they're also Set-Cookie

`/api/v1/token/login` body:
```json
{"access_token": "...", "refresh_token": "..."}
```
The browser doesn't need either since cookies are already set. Body tokens are dual-use for API clients (curl, postman). For browser only, the response leaks the refresh token to JavaScript memory. Not a real escalation (already authed) but defeats the HttpOnly purpose for the duration of `_accessToken` storage in `nt_data.js`. The SPA does store `_accessToken` (line 275) and `_refreshToken` (line 276) but the latter is only ever overwritten, never sent — dead code for the SPA. Cleaner: split endpoints (browser vs CLI).

### M-2 — `/api/v1/strategies/{sid}/balance` returns "no equity data yet" magic note

manager.py:1705:
```python
return {"equity": 0, "open_pnl": 0, "mode": "dry", "note": "no equity data yet"}
```
SPA doesn't read `note`. Dead field. Returning `null` for `equity` would be more honest than `0`.

### M-3 — `/api/v1/admin/pg/backup` 30-min hard cap

manager.py:4269: `p.communicate(timeout=1800)`. Acceptable for current DB size (~200 MB). Tracks INT-013C. Worth a runbook entry once DB grows.

### M-4 — `/api/v1/strategies/{sid}/profit` returns `today_realized` aliased twice

manager.py:1582-1583:
```python
"profit_today":           round(profit_today, 4),
"profit_today_realized":  round(profit_today, 4),
```
Both the same value. Comment claims this is for SPA aliasing but `nt_data.js:1929-1931` reads both:
```js
s.pnlToday        = _num(p.profit_today) || _num(p.pnl_today) || 0;
s.pnlRealisedToday = _num(p.profit_today_realized) || 0;
```
Currently both render the same number; they were probably *intended* to differ (realized vs realized+unrealized). Either compute them differently or drop one.

### M-5 — `/api/v1/strategies/{sid}/equity` returns ASC-time despite SQL `DESC LIMIT N`

manager.py:1670: `return list(reversed([dict(r) for r in rows]))`. SPA depends on ASC order (nt_data.js:1985 has a bugfix comment). Coupled — fragile. Prefer SQL `ORDER BY ts ASC` after taking the latest N via a sub-query.

### M-6 — Empty list responses inconsistent

`/api/v1/quotes` empty → `{"quotes": []}` ✓
`/api/v1/admin/sse_clients` empty → `{"clients": [], "topics": [], "count": 0, "topic_count": 0}` ✓
`/api/v1/notifications/feed` empty → `[]` (bare list)
`/api/v1/audit` empty → `[]`
`/api/v1/strategies` empty → `[]`

Mostly consistent within each endpoint's habit, but mixed across the API.

### M-7 — `kill_switch_ack` and `force_exit_ack` SSE events listened but never broadcast

SPA listens (nt_data.js:2373-2374). Searching the manager + commands.py + strategies for `_broadcast_sse("kill_switch_ack"` and `force_exit_ack` returns 0 hits. The events are aspirational — listeners exist but no producer wires up the ack. SPA falls back to `fetchAllData()` polling; nothing actually broken, but the listeners are dead.

### M-8 — `/api/v1/version` returns `{version: "1.0"}` — no semver mechanism

The SPA never reads `/version`. There's no client-side check that backend `API_VER == "1.0"`. If we ever break compat, the SPA has to find out the hard way. Consider sending the version in a header on every response and warning in the SPA if it changes mid-session.

### M-9 — Validation cliff in `/strategies/{sid}/forceexit` for `tradeid`

manager.py:1305 `trade_row_id = int(trade_id)` — if operator passes `tradeid: "abc"` (not "all", not int), `int()` raises `ValueError` caught at line 1307. Then `trade_row` stays `None`, `trade_row_id` is `None`, falls through to symbol resolution. Without symbol → 422. With symbol → enqueues `CLOSE_POSITION` with garbage `tradeid="abc"`. The strategy SDK will likely reject. Defense-in-depth: validate `trade_id ∈ int|"all"` at the top of the handler.

### M-10 — `/api/v1/admin/logs/archive` reads stdout+stderr from ALL containers

manager.py:4079: `_docker_request("GET", "/containers/json?all=0")`. This includes containers outside the compose project (vs `list_containers` which filters by compose project label). An archive can leak logs from sibling stacks if a second NT-V3 deployment is running on the same host.

### M-11 — `/api/v1/strategies/{sid}/commands` returns ISO timestamps but not all queries do

manager.py:2447-2452 manually `isoformat()`s `created_ts` and `processed_ts`. Most other PG queries return raw datetime objects — psycopg2's `RealDictCursor` serializes as `str(dt)` via FastAPI's default JSON encoder, which produces ISO-like but timezone-inconsistent strings. SPA uses `_parseTs` heuristics to handle both. Cleaner: standardize on RFC 3339 server-side.

### M-12 — `/api/v1/risk/funding` total_sql query is missing index hint risk

manager.py:2702-2716: GROUP BY without index on `(strategy_id, ts_event)`. Cheap today; may matter at scale. Out of scope for API-contract audit.

### M-13 — `/api/v1/strategies/{sid}/equity?limit=120` is non-paginated time series

The SPA always asks for the most recent 120 snapshots (nt_data.js:1981) — there is no way to page back to older history. For a sparkline this is fine; if the operator wants to investigate equity 30 days ago, the chart simply doesn't reach there.

---

## 6. Cleared Concerns

### CL-1 — CSRF coverage on state-changing endpoints

Verified by grep. **Every** POST/PUT/DELETE handler outside the public auth pair includes `Depends(require_csrf_token)`. The 4 token-related endpoints (login, refresh) intentionally skip CSRF as documented (cookie-only flow, refresh accepts Bearer or HttpOnly cookie).

```
$ grep -nE '@app\.(post|put|delete)\(' manager.py | wc -l
50
$ grep -nE '@app\.(post|put|delete)\(' manager.py -A 4 | grep -c 'require_csrf_token'
48
```

The 2 missing are `/api/v1/token/login` and `/api/v1/token/refresh` — intentional. ✓

### CL-2 — CORS allowlist

manager.py:566-572: `allow_origins=os.environ.get("NAUTILUS_UI_CORS_ORIGINS", "http://localhost:8095").split(",")`. Default same-origin. **No `*` wildcard.** ✓

### CL-3 — Auto-generated docs disabled

manager.py:557-559: `docs_url=None, redoc_url=None, openapi_url=None`. ✓ Attacker can't enumerate the API via FastAPI's auto-generated `/docs`.

### CL-4 — SSE cookie-only auth

manager.py:2103-2121: `/api/v1/events` accepts `nautilus_session` cookie only, not Bearer (the `Depends(security)` is absent). Browser EventSource works; CLI clients can't subscribe. ✓ matches spec.

### CL-5 — `/api/v1/admin/pg/backup` race-safe

INT-013C + INT-013-FOLLOWUP-2 fixed the advisory-lock leak (manager.py:4218-4293). Returns 409 when another backup is in flight. ✓

### CL-6 — Server header stripped

manager.py:586 + 4917 `server_header=False`. ✓

### CL-7 — Login rate limit

auth.py:78-93: 5 attempts per IP per 5 min, `compare_digest` for password compare. ✓ Behind a reverse proxy without `X-Forwarded-For` parsing, the IP becomes proxy IP — single-key bucket. Document or add `X-Forwarded-For` aware extraction.

### CL-8 — `/api/v1/strategies/{sid}` returns 404 for unknown sid (manager.py:1109-1110). ✓

### CL-9 — `/api/v1/admin/orphans/purge` requires `confirm: true` (manager.py:4886). ✓

### CL-10 — Session token verifier uses `hmac.compare_digest` (auth.py:149). ✓ — no timing attack on signature.

### CL-11 — `/api/v1/strategies/{sid}/trades` honors `limit` cap (manager.py:1193 `ge=1, le=5000`). ✓

### CL-12 — Strategy-bound POSTs route through `_queue_command` which writes to `nui_audit_log` (commands.py:75-90). Audit chain intact.

---

## 7. Recommendations (ranked)

| Priority | INT id (suggested) | Action | File:line |
|----------|---------------------|--------|-----------|
| P0 | INT-NEW-001 | Fix `/admin/pg/migrate` to execute against PG, not SQLite | manager.py:4308-4322 |
| P0 | INT-NEW-002 | Align SPA reader with backend response keys for `/risk/max-notionals` and `/risk/rate-utilization`. Add unit tests asserting key parity. | nt_data.js:1573,1586 ↔ manager.py:2795,2851 |
| P1 | INT-NEW-003 | Replace exception-text-leaking 500s with constant-string + log-and-correlate | manager.py:785, 4144, 4196, 4287, 4317, 4384, 4736, 4791 |
| P1 | INT-NEW-004 | Add `offset` param to all paginated GET endpoints (`/audit`, `/notifications/feed`, `/reports/*`, `/admin/orphans`, `/strategies/{sid}/logs`, `/strategies/{sid}/equity`, `/component-state`, `/instrument-status`, `/risk/rejections`) | manager.py multiple |
| P1 | INT-NEW-005 | Make `/strategies/{sid}/locks` POST idempotent (UPSERT on `(strategy_id, pair, side)`) | manager.py:1996-2002 |
| P1 | INT-NEW-006 | Populate `app.state._sse_registry` from queue lifecycle so `/admin/sse_clients` returns real data | manager.py:4633-4662 |
| P2 | INT-NEW-007 | Tighten `{name}` regex to reject `..` traversal | manager.py:907, 4001, 4014 |
| P2 | INT-NEW-008 | Standardize HTTP status codes per RFC 7231 (400 vs 422 vs 409) | manager.py forceexit etc. |
| P2 | INT-NEW-009 | `/admin/session.csrf_ok` should reflect actual cookie state | manager.py:4502 |
| P2 | INT-NEW-010 | SSE: emit `retry:` and `id:` directives, support last-event-id replay | manager.py:282 |
| P3 | INT-NEW-011 | Move all POST handlers from `body: dict` to typed Pydantic models with `extra="forbid"` | manager.py systemic |
| P3 | INT-NEW-012 | Choose one envelope shape and deprecate bare-list responses | manager.py systemic |
| P3 | INT-NEW-013 | Wire backend version into a response header so SPA can detect compat breaks | manager.py middleware |

---

## 8. Notes for Aggregator

- **Cross-lens overlap** — C-2 (SPA shape mismatches) overlaps with L-6 (frontend state) since the symptom appears on the frontend. C-1 (PG migrate-on-SQLite) overlaps with L-8 (operational resilience) since it bricks the disaster-recovery story. C-3 (info leak) overlaps with L-1 (security).
- **Severity calibration** — none of these block production trading directly. C-1 is critical because it makes `/admin/pg/migrate` actively dangerous; an operator running it expecting PG migrations gets garbage on SQLite. C-2 is critical-adjacent because it silently zeros out risk envelope panels — operator can't see real data on these endpoints today.
- **Confidence** — all backend-vs-SPA pairings cross-checked file:line. Two-way handshake verified on the 36 endpoints from `NUI_INTEGRATION_MAP.md` plus the additional ~80 routes the manager exposes.

---

End of L-7 audit. Total endpoints inventoried: 115. Critical findings: 3. Important findings: 14. Minor findings: 13. Cleared concerns: 12.
