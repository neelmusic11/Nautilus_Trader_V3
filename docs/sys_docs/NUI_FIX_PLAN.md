# NUI Fix Plan — comprehensive, prioritised, dependency-ordered

Source review: [`docs/NUI_REVIEW_2026-05-09.md`](NUI_REVIEW_2026-05-09.md) (live system audit, manager 8096, paper-black, Chrome 148 via Playwright + curl ground-truth)

Continuation of: [`docs/_archive/INTEGRATION_CHECKLIST.md`](_archive/INTEGRATION_CHECKLIST.md) — INT-001 through INT-011 are **all complete** as of 2026-04-25; this plan opens **INT-012 onward** to address the regressions and new defects observed on 2026-05-09.

This file replaces the gitignored `INTEGRATION_CHECKLIST.md` for the new wave. **It IS committed** (the prior 4 living docs were local-only; we discovered them in `docs/_archive/` and are deliberately moving the active checklist into the repo so it survives session loss).

---

## 0. Updateable status (edit this block at the top of every session)

Last updated: **2026-05-10 09:54 UTC** · operator: neelesh · agent: claude-opus-4-7 · branch: `main`

| Wave | Total | Done | In progress | Remaining | Blockers |
|---|---:|---:|---:|---:|---|
| Wave 1 — Stop the bleed (P0) | 5 | **5** | 0 | **0** | ✅ COMPLETE (commit `1e80983`) |
| Wave 2 — Backend correctness (P0/P1) | 4 | **4** | 0 | **0** | ✅ COMPLETE (commit `93592f7`) |
| Wave 3 — UX correctness (P1) | 8 | **8** | 0 | **0** | ✅ COMPLETE (commit `93592f7`) |
| Wave 4 — Cosmetic + cleanup (P2/P3) | 6 | **6** | 0 | **0** | ✅ COMPLETE (pending commit) |
| **Wave 5 — Adversarial audit (operator-driven, pull-as-needed)** | **42** | **42** | 0 | **0** | ✅ COMPLETE — shipped as 44 DPs across `f9f5987` / `290f098` / `694d054` / `549e4bf` / `bda3750`. See [`NUI_WAVE5_IMPL_PLAN.md`](NUI_WAVE5_IMPL_PLAN.md) for the per-DP → INT-AUDIT mapping. |
| **Total** | **65** | **65** | **0** | **0** | All waves shipped |

> **Wave 5 prioritization model (Path C, operator-chosen 2026-05-09):** items in Wave 5 are NOT scheduled as a sprint. Each is auto-converted from a Critical or Important finding in [`NUI_ADVERSARIAL_AUDIT_2026-05-09.md`](NUI_ADVERSARIAL_AUDIT_2026-05-09.md) and lives in §12 below as a pull-when-needed backlog. Operator picks individual INT items by incident, pain-point, or quarterly hardening sprint. No fixed timeline. No batch commits — each fix lands as its own PR with the audit report citation.

### Wave 4 progress (2026-05-09 — ✅ ALL 6 ITEMS COMPLETE)

| INT | Status | Tests | What changed |
|---|---|---|---|
| INT-029 ALL SYSTEMS tally | ✅ | 2/2 | SystemStatus parses `{components: [...]}` array correctly + includes `/admin/health` subsystems (sqlite/pg/pg_upnl). Live: chip reads `8/8` (was `1/2`) |
| INT-030 Docker stats | ✅ | 4/4 | `/admin/containers` populates `cpu_pct`/`ram_mb` via concurrent `/containers/{id}/stats` calls (4 s timeout, 30 s cache). UI renders `—` when null. Live: 14/14 containers report RAM, 11/14 report CPU |
| INT-031 localStorage migration | ✅ | 2/2 | One-time IIFE migrates `v2.theme/route/sview` → `v3.*`; old keys removed. Runtime paths use `v3.*` exclusively |
| INT-032 living-docs policy | ✅ | 1/1 | `docs/_archive/README.md` documents the decision: `NUI_FIX_PLAN.md` is the new committable canonical plan; old gitignored 4-doc set archived as historical record |
| INT-033 mock re-audit | ✅ | 2/2 | grep clean — no `mock`/`fake` tokens in jsx/data outside permitted comments |
| INT-013-FOLLOWUP-1 auto-DDL hunt | ✅ | — | Self-resolved after `pg_terminate_backend` of zombie sessions; PG logs show 0 ALTER TABLE statements in 30+ min. Cluster now: 0 active, 0 lock-waits, 3 idle-in-txn (expected baseline) |
| INT-034 final Playwright re-verify | ✅ | — | Visual verification on Portfolio (renamed cards + 4 distinct chips + Recent history · 2 cycles), Strategy detail (full equity curve, container metrics in header `up 43h · 7% cpu · 0.7G`, RECON CLEAN with valid lastRunS), Health (15-row Docker table with real CPU/RAM, all subsystems green) |

### Wave 2 + Wave 3 progress (P1, 2026-05-09 — ✅ ALL 12 ITEMS COMPLETE)

| INT | Status | Tests | What changed |
|---|---|---|---|
| INT-017 nui_metadata baseline | ✅ | 2/2 | startup `_seed_nui_metadata_baseline()` writes 7 keys with `ON CONFLICT DO NOTHING`; live: `count=7` |
| INT-018 transfers honest empty state | ✅ | 1/1 | UI renders empty-state message + INT-018-FOLLOWUP reference instead of empty table |
| INT-019 Portfolio cards renamed | ✅ | 1/1 | Operator chose Option A: `Allocated equity` / `Allocated free` / `Venue margin` |
| INT-020 strategy code uniqueness | ✅ | 2/2 | `V1.2 → V12` regex update + `_ensureUniqueCodes` post-pass adds `_2`/`_3` suffixes on collision |
| INT-021 unified HB thresholds | ✅ | 3/3 | `helpers.js::HB_THRESHOLDS` shared; per-row + Portfolio header now consistent |
| INT-022 recon awaiting state | ✅ | 3/3 | reconcile defaults `state:null/lastRunS:null`; ReconChip renders "RECON · awaiting"; post-pass only updates when data present |
| INT-023 equity-curve empty | ✅ | 1/1 | "No equity samples yet" instead of "2026-05-10 → 2026-05-09" |
| INT-024 LogsReports count | ✅ | 1/1 | "tailing N strategies" derived from `NTStore.strategies.length` |
| INT-025 filter chips first-paint | ✅ | — | Transitively fixed by INT-015 (chips already recompute per render) |
| INT-026 open-position scalar | ✅ | 1/1 | Strategies-table count = `s.openPositions` (scalar); split = `0L/0S` from rows or `—` if rows empty but scalar > 0 |
| INT-027 container metrics join | ✅ | 2/2 | `/admin/containers` fan-out maps `sid → nt-v3-{slug}` and populates `s.uptimeHrs/cpuPct/memMb`; header shows `—` until joined |
| INT-028 Recent history count | ✅ | 1/1 | `Recent history · ${r.history.length} cycles` |

### Wave 1 progress (2026-05-09 — ✅ ALL FIVE P0 ITEMS COMPLETE)

| INT | Status | Tests | Live verify |
|---|---|---|---|
| INT-012 ErrorBoundary | ✅ COMPLETE | 9/9 | Performance tab renders (was blanking the app) |
| INT-013A Cluster config | ✅ COMPLETE | 5/5 | `idle_in_transaction_session_timeout=5min` active; per-role timeouts confirmed |
| INT-013B Pool hygiene + watchdog | ✅ COMPLETE | 7/7 | Pool 32 slots, `SET statement_timeout` per checkout, `[pool-watchdog] started` in logs |
| INT-013C Backup hardening | ✅ COMPLETE | 4/4 | `pg_try_advisory_lock` + `--lock-wait-timeout=120000` + 30 min wall-clock kill |
| INT-014 upnl subscriber watchdog | ✅ COMPLETE | 7/7 | thread `upnl-watchdog` started; SSE `subscriber_stale`/`subscriber_recovered` wired UI-side |
| INT-015 Promise.allSettled | ✅ COMPLETE | 9/9 | First-paint Portfolio shows 4 strategies + 1 leg without forceUpdate |
| INT-016 silent auth refresh | ✅ COMPLETE | 6/6 | `nautilus_refresh` HttpOnly cookie set at login (path=/api/v1/token); cookie-only refresh test rotated session cookie successfully |

Combined live result (post-deploy 2026-05-09 03:18): all five previously-500ing endpoints now return HTTP 200; pool saturation `0 / 32`; cluster self-healing confirmed (operator-DDL re-issue from unknown source now fails-fast at 5 s `lock_timeout` instead of piling up).

### Open follow-ups

- **INT-013-FOLLOWUP-1** — find what re-issues `ALTER TABLE live_trades` every few seconds. Cluster is healthy because INT-013A absorbs the failed attempts (5 s lock_timeout), but the noise is undesirable. See section under INT-013 for hunt details.

Single in-flight rule: **at most one INT item `in progress` at a time** (per Operating Standard #1, sequential only). Mark `[x]` only after the operator browser-verifies AND the tests pass.

---

## 1. Operating principles for this wave

These are derived from `feedback_long_term_fixes.md`, `feedback_design_before_code.md`, `feedback_multi_round_audits.md`, `feedback_verify_before_implement.md`, and the lessons from the prior session.

1. **No band-aids.** Every fix addresses the root cause. If a UI symptom comes from a backend leak, fix the leak — do not paper over with optional chaining unless that is *also* needed for general defensive code.
2. **No cyclical fixes.** A fix must not re-introduce the symptom on a different code path. Each item lists the *failure mode it permanently eliminates*.
3. **Verify before destroy** — before deleting any code or running any irreversible op, do a count + content diff (per `feedback_verify_before_destroy.md`).
4. **Tests first, browser second** — every INT item ships with a pytest that fails before the change and passes after. Browser verification is the second gate.
5. **One commit per INT item**, message format `int(NNN): <title>` plus body referencing this file.
6. **Cite file:line** in every Current State / Target State block (per Operating Standard #2).
7. **Multi-round adversarial audits** for any item touching write paths or persistence (per `feedback_multi_round_audits.md`).
8. **No mocks ever** (Operator Policy carries forward from prior wave).

---

## 2. Wave 1 — Stop the bleed (P0, do first, do all five)

The whole UI is currently misleading or broken. Wave 1 restores the operator's ability to trust what they see. **No Wave 2 / Wave 3 items begin until all five Wave-1 items are merged and operator-verified.**

### INT-012 · `Add-Error-Boundary` — wrap `App` and `StrategyPage` so a single failed endpoint cannot blank the page

- Status: ☐ pending · Priority: **P0** · Effort: S · Owner: agent
- Failure mode permanently eliminated: any `TypeError`/`undefined` in a child component blanks the whole app because there is no error boundary anywhere.

**Current state**
```
nui/manager/static/v3/components/v3_ext.jsx:165   const eq = NTStore.execQuality.find(e=>e.strat===s.code) || NTStore.execQuality[0];
nui/manager/static/v3/components/v3_ext.jsx:192   …eq.slippageBps>3?…   ← throws when execQuality is empty (it is, because /execution_quality returns 500)
nui/manager/static/v3/components/v3_app.jsx:2496  function App(){ … }   ← no <ErrorBoundary>
```

Reproduces: `Strategy page → Performance tab` → entire viewport blanks; console: `TypeError: Cannot read properties of undefined (reading 'slippageBps')` + React stack `at PerformanceTab (v3_ext.js:143:29)`.

**Target state**
1. Add an `ErrorBoundary` class component in `v3_app.jsx` (above `App`).
2. Wrap `<App />` root in it; also wrap each top-level page (`<PortfolioPage>`, `<StrategyPage>`, `<LogsReportsPage>`, `<HealthPage>`) and each strategy sub-tab body in nested boundaries so a tab-level crash isolates to that tab.
3. The boundary renders a structured fallback: `Component crashed · click to copy details · [retry button]`. The fallback must NOT swallow the error — log to console and add to `NTStore.alerts` as `level: "error"` so the operator sees it.
4. Independently fix the immediate `slippageBps` access:
   ```jsx
   const eq = NTStore.execQuality.find(e=>e.strat===s.code) || NTStore.execQuality[0] || {};
   const slipBps = Number.isFinite(eq.slippageBps) ? eq.slippageBps : null;
   // render: slipBps == null ? "—" : slipBps.toFixed(1)
   ```
   This is defensive code, not a substitute for the boundary — both are required.

**Steps**
- [ ] Add `class ErrorBoundary extends React.Component { … componentDidCatch(error, info){ console.error(...); NTStore.alerts.unshift({level:"error", title:"UI crash · "+this.props.label, body:String(error), t: Date.now()}); window.NTBus?.forceUpdate?.(); } render(){ if(this.state.hasError) return <Fallback…/>; return this.props.children; } }`
- [ ] Wrap mount: `<ErrorBoundary label="App"><App/></ErrorBoundary>`
- [ ] Wrap each route body: `{root==="portfolio" && <ErrorBoundary label="Portfolio"><PortfolioPage…/></ErrorBoundary>}` × 4
- [ ] Wrap strategy sub-tabs at `v3_app.jsx:906-914` similarly.
- [ ] Patch `PerformanceTab` `eq.slippageBps` read (and similar lines for `slippageP95Bps`, `latencyMs`, `fillRatePct` — every direct `eq.X` in v3_ext.jsx:191-220).
- [ ] `npm run build` in `static/v3/`.
- [ ] Test: `tests/test_int012_error_boundary.py` —
  - pytest fixture sends `/api/v1/strategies/{sid}/execution_quality` 500 (mock manager) and asserts the dist bundle includes `componentDidCatch` and the fallback string.
  - selenium/playwright pytest navigates to Strategy → Performance with execution_quality 500 → asserts Strategy page header still renders + tab body shows fallback (regex match on fallback string).
- [ ] Browser verify (operator): Strategy → Performance loads with "Component crashed" fallback when execution_quality is 500; rest of strategy page (Overview/Orders/Logs/Commands/Metadata) still functions.

**Files**
- `nui/manager/static/v3/components/v3_app.jsx` — add ErrorBoundary, wrap mounts
- `nui/manager/static/v3/components/v3_ext.jsx:165, :192-220` — defensive reads
- `nui/manager/static/v3/dist/{v3_app,v3_ext}.js` — regenerated
- `tests/test_int012_error_boundary.py` — create

**Acceptance**
- [ ] Inducing 500 on any per-strategy or global endpoint never blanks the App
- [ ] `eq.slippageBps` style throws no longer reach React render
- [ ] Operator can read every other panel while one is in fallback
- [ ] `NTStore.alerts` shows the crash
- [ ] All existing tests still pass

Depends on: none. Blocks: INT-013 (next P0 fix needs the boundary so partial UI remains usable while debugging).

---

### INT-013 · `Self-Healing-PG` — eliminate PostgreSQL lock pile-up + connection-pool exhaustion (7-layer defense)

- Status: 🟡 **Diagnosis complete · manual recovery DONE 2026-05-09 03:07 UTC · permanent fixes in flight**
- Priority: **P0** · Effort: M (split into seven sub-items)
- Failure mode permanently eliminated: any single mis-behaving caller (strategy actor, operator DDL, scheduled pg_dump) being able to choke the entire database for hours and silently degrade every UI surface that touches PG.

#### Diagnosis (verified live 2026-05-09 02:55 UTC, written before any code change)

The original "PoolError: connection pool exhausted" message at the manager (`pg_endpoints.py:38` `psycopg2.pool.ThreadedConnectionPool(1, 8, dsn)`) is a **downstream symptom**. The actual cause is a four-link chain at the cluster level:

1. **Strategy-actor connections leave SELECTs `idle in transaction`.** Two PIDs (160545, 160661) ran `SELECT symbol, pos_dir FROM live_trades WHERE strategy_id = …`, never `COMMIT`'d, and held row locks on `live_trades`. Pattern likely originates from the `LISTEN force_exit` connections (also pids 160xxx) — they open a txn for the SELECT and the LISTEN keeps the conn alive without ever closing the txn.
2. **A 12-hour-old `NOTIFY nautilus_events` (pid 467397)** sat in `idle in transaction` ClientRead-waiting since 2026-05-08 15:13. The trigger that issued that NOTIFY never had its enclosing transaction committed, so the row lock from the originating UPDATE/INSERT was held for the entire 12 h.
3. **Operator-issued DDL queued behind those locks.** `ALTER TABLE live_trades ADD COLUMN pnl_pct` (pid 460621) and `CREATE INDEX idx_live_trades_strategy_status` (pid 461135), both started ~13:50 yesterday, waited for `AccessExclusiveLock`. They came from `postgres/init/13_nui_consolidation.sql` and `11_trading_ops_schema.sql` — `IF NOT EXISTS` no-ops, but they still acquire the lock before checking. Some startup or migration script keeps re-running them (still TBD; tracked as **INT-013-FOLLOWUP-1**).
4. **Hourly `pg_dump` piled up.** With the DDL stuck in front of them, every hourly backup-scheduler tick added another `pg_dump` in `LOCK TABLE` wait. After ~13 hours we observed 9 stacked pg_dumps, each holding an open connection.

Once PostgreSQL had ~50 active sessions all blocked on locks, the **manager's 8-slot pool** drained because every request that called `pg_conn.connection()` got a conn whose `SELECT 1` probe (or first real query) blocked on the same lock chain — slots stayed checked out while waiting. `psycopg2.pool.PoolError("connection pool exhausted")` is what surfaced at the manager API layer.

**Manual recovery executed 2026-05-09 03:07 UTC** (operator-approved, snapshot at [`docs/_artifacts/pg-pool-leak-2026-05-09.csv`](_artifacts/pg-pool-leak-2026-05-09.csv)):
- `pg_cancel_backend` on 160545, 160661 (idle-in-txn SELECTs) → released row locks
- `pg_cancel_backend` on 460621, 461135 (queued DDL)
- `pg_cancel_backend` on 467397 (12-h NOTIFY idle-in-txn)
- `pg_terminate_backend` on the stuck pg_dumps
- Result: `/api/v1/admin/health.subsystems.pg.ok = true`, `pg_upnl.connected = true`. Pool drained.

**Without the permanent fixes below, the same incident WILL recur** — the very next hourly `pg_dump` started piling up again within seconds (still_blocked=6 on the post-recovery snapshot).

#### Root-cause map (each row maps to a layer of the permanent fix)

| # | Root cause | Why it caused today's incident | Permanent fix |
|---|---|---|---|
| RC-1 | Strategy actors leave SELECTs `idle in transaction` (no autocommit, no explicit COMMIT) | Held row locks for minutes-to-hours; blocked operator DDL | INT-013D (strategy-side audit) **+** INT-013A (`idle_in_transaction_session_timeout`) catches the recurrence even if the actor bug isn't fixed first |
| RC-2 | Operator DDL re-runs on a hot table without `lock_timeout` | `ALTER TABLE` waited 13 h for the lock; couldn't be cancelled until manual intervention | INT-013E (DDL wrapper enforces `SET lock_timeout`) |
| RC-3 | `pg_dump` runs without `--lock-wait-timeout` | Each hourly dump piled up forever behind RC-2 | INT-013C (`pg_dump --lock-wait-timeout=120000` + skip-if-running) |
| RC-4 | Manager pool has no `statement_timeout` | A slow query holds a pool slot until it returns or the conn dies | INT-013B (`SET statement_timeout` on every checkout) |
| RC-5 | Manager pool size 8 vs ~25 parallel REST handlers | Healthy PG turns over fast, but slow PG saturates instantly | INT-013B (raise to 32, sized to expected concurrency) |
| RC-6 | No alert / no self-heal when pool exhausted | The cluster bled for 13 h before user noticed (UI showed stale data) | INT-013F (pool watchdog + SSE `pool_alert`) |
| RC-7 | No alert / no log on long-running queries | The 12-h NOTIFY idle-in-txn was invisible | INT-013A (`log_lock_waits=on`, `log_min_duration_statement=5000`) **+** INT-013G (cluster-state SSE event) |

#### Self-healing design — 7 layers, defense-in-depth

The discipline is: **even if one layer fails, the layer below catches it.** Today's incident slipped through because every layer was missing or unconfigured.

```
Layer 1 (cluster):   PG-side timeouts auto-kill misbehaving sessions
        │
Layer 2 (manager):   Pool conns scoped + statement_timeout cap
        │
Layer 3 (backups):   pg_dump fails fast, skips if previous still running
        │
Layer 4 (clients):   Strategy actors don't leave idle-in-txn (autocommit / explicit COMMIT)
        │
Layer 5 (watchdog):  Background reaper kills stuck queries / stuck idle-in-txn
        │
Layer 6 (telemetry): Pool + lock metrics on Health page; Telegram alert
        │
Layer 7 (ops):       Wrapper script for operator DDL (SET lock_timeout)
```

#### INT-013A · `Cluster-Config` — Postgres-level timeouts and lock-wait logging

- Status: ☐ pending · Effort: S · Owner: agent

**Why first:** this single change closes RC-1, RC-7, and reduces the blast radius of every other failure mode. It is also the most database-portable (works with any caller, including future code we haven't written).

**Current state**
- `idle_in_transaction_session_timeout = 0` (default — never kill idle-in-txn)
- `statement_timeout = 0` (default — never kill long queries)
- `lock_timeout = 0` (default — wait for locks indefinitely)
- `log_lock_waits = off` (default — silent lock contention)
- `log_min_duration_statement = -1` (default — no slow query log)

**Target state** (set via `postgres/init/00_cluster_config.sql` plus `ALTER ROLE` per service-account):
```sql
-- Cluster defaults (postgresql.conf override via ALTER SYSTEM)
ALTER SYSTEM SET idle_in_transaction_session_timeout = '5min';
ALTER SYSTEM SET log_lock_waits = on;
ALTER SYSTEM SET deadlock_timeout = '1s';
ALTER SYSTEM SET log_min_duration_statement = 5000;          -- log queries >5 s
SELECT pg_reload_conf();

-- Per-role timeouts so policy varies by caller
ALTER ROLE nt_trading_ops          SET statement_timeout      = '60s';   -- manager API
ALTER ROLE nt_trading_ops          SET lock_timeout           = '5s';
ALTER ROLE strategy_user           SET statement_timeout      = '120s';  -- strategy I/O
ALTER ROLE strategy_user           SET idle_in_transaction_session_timeout = '60s';
-- Backup user gets longer statement timeout (pg_dump can run minutes) but
-- short lock_timeout so it fails fast under contention.
CREATE ROLE backup_user WITH LOGIN INHERIT ENCRYPTED PASSWORD :'pwd';
GRANT pg_read_all_data TO backup_user;
ALTER ROLE backup_user             SET statement_timeout      = '30min';
ALTER ROLE backup_user             SET lock_timeout           = '120s';
```

**Self-healing claim:** with this in place, today's exact incident self-resolves within 5 minutes — the idle-in-txn SELECTs and the 12-h NOTIFY would both have been auto-killed by the cluster, so the operator DDL would have completed, and pg_dump would have run normally.

**Acceptance**
- [ ] `SHOW idle_in_transaction_session_timeout` returns `5min`
- [ ] `SHOW log_lock_waits` returns `on`
- [ ] Per-role `statement_timeout` confirmed via `SELECT rolname, rolconfig FROM pg_roles WHERE rolname IN (...)`
- [ ] Test: open a connection, `BEGIN; SELECT 1;`, wait 6 minutes → connection auto-killed
- [ ] Test: hold a lock, run `ALTER TABLE` from `nt_trading_ops` → fails after 5 s with `lock_timeout`
- [ ] No regression in normal manager / strategy traffic over a 30 min soak

#### INT-013B · `Manager-Pool-Hygiene` — `statement_timeout` + appropriate sizing + watchdog

- Status: ☐ pending · Effort: M · Owner: agent

**Current state**
- [`pg_endpoints.py:38`](nui/manager/pg_endpoints.py#L38) `psycopg2.pool.ThreadedConnectionPool(1, int(os.environ.get("NAUTILUS_UI_PG_POOL_MAX", "8")), dsn)` — pool of 8 by default.
- [`pg_endpoints.py:44–57`](nui/manager/pg_endpoints.py#L44) `connection()` context manager — does NOT set `statement_timeout`.
- The `_PGConnManager._probe_or_reconnect` runs `SELECT 1` on checkout but does not enforce a timeout on real queries downstream.

**Target state**
1. Bump default pool size to `32` (sized for ~25 parallel REST handlers + 4 background threads + headroom). Operators can override with `NAUTILUS_UI_PG_POOL_MAX`.
2. On every checkout, after the `SELECT 1` probe, run `SET LOCAL statement_timeout = 60000; SET LOCAL lock_timeout = 5000;` so even if Layer 1 (cluster role config) is missed, the manager enforces its own ceiling.
3. Add a `_pool_watchdog` daemon thread:
   - Every 30 s, query `pool._used` (count of checked-out conns).
   - WARN log when `used / max > 0.7`.
   - ERROR log + `_broadcast_sse("pool_alert", {used, max, oldest_held_age_s, blocker_chain})` when `> 0.9` for 3 consecutive checks.
   - At `> 0.95` for 5 consecutive checks: graceful pool-recreate (`pool.closeall()` + new `ThreadedConnectionPool`) so a leak can't permanently disable the manager.
4. Add a long-query reaper:
   - Every 60 s, run a single read against `pg_stat_activity` for any conn with the manager's `application_name` AND `state='active' AND state_change < now() - interval '90s'`.
   - Log each row found. (No automatic cancel — Layer 1 already enforces `statement_timeout`.)

**Acceptance**
- [ ] Pool default 32; environment override still honoured
- [ ] Every conn checkout sets `statement_timeout` (verified by injecting a `SELECT pg_sleep(70)` and asserting it dies at 60 s)
- [ ] Watchdog WARN/ERROR thresholds verified by stub (set to 0.5 in test) — assert log lines present
- [ ] Pool-recreate path verified by integration test that holds 32 conns across 35 s and asserts new conns become available within 5 s
- [ ] Tests: `tests/test_int013b_pool_hygiene.py`

#### INT-013C · `Backup-Scheduler-Hardening` — `pg_dump --lock-wait-timeout` + skip-if-running

- Status: ☐ pending · Effort: S · Owner: agent

**Current state** (inferred — operator confirmation pending)
- The `nt-v3-backup-scheduler` container runs `pg_dump` hourly with no lock timeout; failures or stuck dumps pile up.

**Target state**
1. `pg_dump --lock-wait-timeout=120000` (ms) — fails fast if locks aren't available within 120 s.
2. Wrap the cron in a script that uses a PG advisory lock: `SELECT pg_try_advisory_lock(8096);` — if false, log + skip this tick.
3. Per-dump max wall-clock: kill the `pg_dump` process after 30 min via the cron wrapper.
4. Health endpoint: `/api/v1/admin/backup-status` returns the timestamp + size + outcome of the last 24 h of dumps. Health page surfaces it.
5. Telegram alert if 2 consecutive hourly dumps fail.

**Acceptance**
- [ ] `ps -ef | grep pg_dump` ever shows ≤1 active pg_dump process
- [ ] Operator-induced lock contention causes the next hourly dump to fail within 120 s and emit a notif
- [ ] Health page surfaces backup freshness
- [ ] Tests: `tests/test_int013c_backup_scheduler.py`

#### INT-013D · `Strategy-Actor-Audit` — eliminate the idle-in-txn SELECT pattern

- Status: ☐ pending · Effort: M · Owner: agent + strategy-maintainer (per-strategy)
- **Note:** this is strategy-side; the cluster-level timeout (INT-013A) catches it even if this is delayed. But the goal is to never trigger that safety net.

**Current state**
- Strategy actors (the `nui/sdk/`-using processes) open a psycopg2 conn, run `SELECT symbol, pos_dir FROM live_trades …`, and the LISTEN-loop keeps the conn alive without committing the read txn.

**Target state**
1. Audit every `psycopg2.connect(...)` in `nui/sdk/` and `runner/` — confirm `conn.autocommit = True` is set immediately after, OR every SELECT is wrapped in `with conn: ...` (which auto-commits) OR every code path calls `conn.commit()` after the SELECT.
2. Add a sanity check at strategy startup: `assert conn.autocommit or conn.status == STATUS_READY` after every database operation. Log WARN otherwise.
3. Add a soak test: a strategy-actor harness that holds a LISTEN conn for 1 h. Assert no `idle in transaction` rows from that role accumulate in `pg_stat_activity`.

**Acceptance**
- [ ] grep `psycopg2.connect` in `nui/sdk/` + `runner/` — every site followed by `autocommit = True` or wrapped in `with conn:`
- [ ] 1-hour soak test: 0 idle-in-txn rows from strategy roles
- [ ] Tests: `tests/test_int013d_strategy_actor_no_idle_in_txn.py`

#### INT-013E · `Operator-DDL-Wrapper` — every operator DDL must `SET lock_timeout` first

- Status: ☐ pending · Effort: S · Owner: agent

**Current state**
- Operator runs `ALTER TABLE live_trades …` directly via psql; if a row lock is held, the ALTER queues forever.

**Target state**
1. Provide `scripts/run_ddl.sh` wrapper:
   ```bash
   #!/usr/bin/env bash
   # Usage: scripts/run_ddl.sh "ALTER TABLE …;"
   docker exec nt-v3-postgres psql -U "$PGUSER" -d nt_trading -v ON_ERROR_STOP=1 \
     -c "SET lock_timeout = '30s'; SET statement_timeout = '5min';" \
     -c "$1"
   ```
2. `postgres/init/*.sql` files that contain hot-table DDL must `SET lock_timeout = '30s'` at the top so the init-time application doesn't queue forever either.
3. Document in `docs/OPERATIONS.md`: every manual schema change goes through `run_ddl.sh`.

**Acceptance**
- [ ] grep `ALTER TABLE\|CREATE INDEX` in `postgres/init/*.sql` — every file has `SET lock_timeout` at top
- [ ] `run_ddl.sh` exists and is documented
- [ ] Smoke test: hold a row lock, attempt ALTER via wrapper → fails in 30 s

#### INT-013F · `Pool-Watchdog-SSE` — surface pool exhaustion in the UI within 30 s

- Status: ☐ pending · Effort: S · Owner: agent

(Already covered in INT-013B's watchdog — listed here as the **UI-side** half: subscribe to `pool_alert` SSE in `nt_data.js`, render a top-banner alert, and append to `NTStore.alerts`. Operator sees a red ribbon "PG pool 96% saturated · oldest conn 2 m 30 s · investigate" instead of "stale data" symptoms.)

**Acceptance**
- [ ] SSE `pool_alert` event handler in `nt_data.js`
- [ ] Banner renders with click-to-Health-page link
- [ ] Disappears on `pool_recovered` event

#### INT-013G · `Cluster-Health-Page` — surface idle-in-txn count + lock-wait queue + longest active query on Health page

- Status: ☐ pending · Effort: S · Owner: agent

New `/api/v1/admin/pg_diagnostics` endpoint returning:
- `idle_in_txn_count`, `idle_in_txn_oldest_age_s`
- `lock_wait_count`, `longest_lock_wait_s`
- `active_query_count`, `longest_active_query_s`, `longest_active_query_sample` (first 80 chars)

Health page renders these in a new "PostgreSQL diagnostics" panel, refreshed every 30 s. Operators see incidents brewing instead of waiting for `STALE_DATA` to fire downstream.

**Acceptance**
- [ ] Endpoint returns within 200 ms (it's a metadata query)
- [ ] Panel renders on Health page with thresholds: green/amber/red
- [ ] Tests: `tests/test_int013g_pg_diagnostics.py`

---

#### INT-013 dependency order (sub-items)

```
INT-013A (cluster config) ──┬── INT-013D (strategy actor audit, slowest)
                            │
INT-013B (manager pool) ────┼── INT-013F (pool-alert SSE → banner)
                            │
INT-013C (backup scheduler) ┘
                            ┌── INT-013E (DDL wrapper)
                            │
                            └── INT-013G (cluster health panel)
```

INT-013A is the keystone — once cluster-level timeouts are in place, the system self-heals from RC-1 and RC-2 alone within 5 minutes regardless of any other layer's state. Implement A → B → C as a tight three-PR bundle; D/E/F/G follow.

#### INT-013-FOLLOWUP-1 · Find the source of the recurring `ALTER TABLE live_trades` re-issue

- Status: ☐ open · Priority: P2 · Owner: agent (when bandwidth permits)
- Symptom: every few seconds, the postgres logs show `ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS …` and `DROP TRIGGER IF EXISTS trg_live_trades_*` being issued by `application_name='psql'`, `client_addr` empty (Unix socket OR no client_hostname). With INT-013A's 5 s `lock_timeout` these now fail fast and the cluster stays healthy, but the noise consumes some PG CPU and pollutes audit logs.

**What we know (verified 2026-05-09 03:23 UTC):**
- Sessions appear with `application_name='psql'`, `client_port=-1`, `client_addr` NULL
- `usename='nt_trading_ops'`
- The DDL matches statements in `postgres/init/13_nui_consolidation.sql` and `postgres/init/25_opening_closing_order_ids.sql`
- Statements run in groups (column adds + trigger drops) suggesting a wholesale re-run of init SQL files
- No process inside the postgres container is launching psql (verified via `ps -ef` inside the container)
- No grep match for these statements in any strategy / runner / service code
- Manager's `/admin/pg/migrate` endpoint runs init SQL on demand but is not on a schedule
- Backup-scheduler's crontab does NOT include schema migration

**Hypothesis:** something in the `nt-v3-nautilus-runner` image or one of its strategy startup paths runs `psql -f /path/to/init.sql` over a `docker exec` channel. Or there's a hidden cron entry inside another container. Needs investigation:

- [ ] Check each strategy container's startup script + image: `docker inspect nt-v3-{ns4dca-ctl,at-v11-ho,s1-vd,s1-vd-v12-bidir} | grep -E 'Cmd|Entrypoint'`
- [ ] grep the runner image for `init.sql`, `psql -f`, `psycopg2.connect.*ALTER`
- [ ] Try stopping ONE strategy at a time and watch postgres logs for the DDL flood to slow / stop — that identifies the offender
- [ ] If found in strategy code: the right fix is to run init only ONCE (idempotent advisory-lock guard), or move the DDL into a managed migration system

**Note:** with INT-013A live, this is a noise problem, not a stability problem. Mark P2 and address when convenient.

#### Combined acceptance for the full INT-013 wave

- [ ] After 7 days of normal operation, `pg_stat_activity` never shows >5 idle-in-txn rows OR any session older than 5 min in idle-in-txn
- [ ] Manager pool `used / max` peaks below 0.7 under realistic UI load
- [ ] Hourly pg_dump completes within 5 min OR fails-fast within 120 s; never stacks
- [ ] Operator-induced lock contention (e.g. forgetting `lock_timeout` in psql) cannot freeze the cluster — Layer-1 timeout cancels the offending session within 5 min
- [ ] Health page surfaces idle-in-txn / lock-wait / long-query counts in real time

Depends on: INT-012 (so the UI doesn't blank while we test). Blocks: INT-018, INT-022, INT-024 (UI items consuming previously-500ing endpoints).

---

### INT-014 · `Fix-Backend` — restart-and-watchdog the upnl PG-NOTIFY subscriber

- Status: ☐ pending · Priority: **P0** · Effort: S · Owner: agent
- Failure mode permanently eliminated: the subscriber stays "connected" while no events flow for hours; live uPnL / position / regime / recon / ws-health ticks all silent in the UI without any visible alert.

**Current state**
```
GET /api/v1/admin/health.subsystems.pg_upnl
  → {"ok": false, "connected": true, "reason": "no UPNL_TICK in 42128s (threshold 120s)"}
nui/manager/upnl_stream.py
  _upnl_pg_subscriber thread — connects, then loop reads NOTIFY; if connection silently goes idle (PG idle-in-transaction killer? proxy timeout?) it stays in `connected: true` but emits nothing.
```

Note: this is independent from the pool leak; this is a single dedicated connection that has gone zombie.

**Target state**
- Subscriber tracks `last_event_ts` already; add a self-watchdog: if `connected==true` and `now - last_event_ts > 120 s`, log WARN and force-reconnect (`conn.close()`, sleep 1 s, reconnect).
- Manager `/admin/health` already reports the staleness — wire it to also broadcast `subscriber_stale` SSE so the Health page badges flip without a refresh.
- Acceptance metric: with the data updater running healthily, `last_event_age_s` should never exceed 5 minutes; if it does, the subscriber must already have attempted ≥1 reconnect.

**Steps**
- [ ] Add `_self_watchdog` inside `_upnl_pg_subscriber` (or as a sibling thread) that checks `last_event_ts` and triggers reconnect.
- [ ] Add SSE event `subscriber_stale` and broadcast on threshold breach (also `subscriber_recovered` on next successful event).
- [ ] Add UI handler in `nt_data.js` connectSSE for both events → toast + update `NTStore.systemHealth.upnl`.
- [ ] Add `tests/test_int014_upnl_watchdog.py`:
  - Inject a mock subscriber that goes silent → assert reconnect within (threshold + 5 s).
  - Assert `subscriber_stale` SSE fires.

**Acceptance**
- [ ] After a forced silent connection, subscriber reconnects automatically
- [ ] UI Health page shows `subscriber_stale` chip when triggered
- [ ] uPnL events resume within 60 s of recovery

Depends on: INT-012. Independent of INT-013 (pool fix doesn't affect this dedicated conn).

---

### INT-015 · `Fix-DataFlow` — make `fetchAllData()` use `Promise.allSettled` and always advance `lastFetchTs`

- Status: ☐ pending · Priority: **P0** · Effort: S · Owner: agent
- Failure mode permanently eliminated: when ANY one endpoint rejects, `Promise.all` short-circuits, `NTData.lastFetchTs` is never set, the App's `useEffect([lastFetchTs])` never re-runs, and pages render empty even though `NTStore` already has data. This is the **reactivity bug** observed on every page in the 2026-05-09 review.

**Current state**
```
nui/manager/static/v3/data/nt_data.js  (~line 1290 fetchAllData entry, ~line 1880 finally)
  await Promise.all([
    apiFetch("/api/v1/portfolio")…,
    apiFetch("/api/v1/quotes")…,        ← currently 500s → entire Promise.all rejects
    …
  ]);
  NTData.lastFetchTs = Date.now();      ← never reached on rejection
```

Verified at runtime: `NTData.lastFetchTs == 0` after multi-second wait, while `NTStore.strategies.length == 4` — proves the early returns landed before the rejection point, but the timestamp never advanced.

**Target state**
- All top-level fetches in `fetchAllData()` and the per-strategy fan-out use `Promise.allSettled` at the gather step.
- A single per-call `try/catch` around each `apiFetch(…).then(transform).then(store)` — failures `console.warn` once and do not propagate.
- `NTData.lastFetchTs = Date.now()` lives in a `try{…} finally { … }` block so it ALWAYS advances, even when every single call fails.
- After advancing `lastFetchTs`, call `NTBus.forceUpdate?.()` so React subscribers flip without waiting for the next 30 s tick.
- Same pattern applied to `connectSSE()`'s onmessage handlers — a single bad event must not stop the loop.

**Steps**
- [ ] Convert `fetchAllData` to use `Promise.allSettled([…])` for both the global pull and the per-strategy fan-out.
- [ ] Wrap each store-write in `try {…} catch {…}` (each transform mutates `NTStore` independently).
- [ ] Move `NTData.lastFetchTs = Date.now()` + `NTBus.forceUpdate?.()` into a `finally` block.
- [ ] Audit `connectSSE()` onmessage: confirm `try/catch` per event-type branch.
- [ ] Add `tests/test_int015_promise_allsettled.py`:
  - Mock manager returns 500 on `/quotes` and `/component-health` → assert `NTData.lastFetchTs > 0` after one cycle.
  - Mock returns valid data on `/portfolio` → assert `NTStore.strategies.length === 4` AND a forceUpdate was dispatched.
- [ ] Browser verify: with `/quotes` 500 (current state), Portfolio page paints fully on first load (no empty Strategies table, no `NTBus.forceUpdate()` workaround needed).

**Acceptance**
- [ ] grep `Promise.all\(` returns ZERO matches inside `fetchAllData`/`_runPerStratJobs`/SSE handler files
- [ ] First paint after login fully renders Portfolio (Strategies table populated, KPIs correct)
- [ ] First paint after navigating to `/strategy:<sid>` skips the "Loading strategies…" stuck state
- [ ] No console warnings except the per-endpoint per-cycle WARN for the 500s

Depends on: INT-012 (defensive code preview), independent of INT-013/14 (this is a UI-side correctness fix that benefits even before backend is healthy).

---

### INT-016 · `Fix-Auth` — auto-refresh on 401 instead of bouncing the operator to login

- Status: ☐ pending · Priority: **P0** · Effort: S · Owner: agent
- Failure mode permanently eliminated: 15 minutes after login, any tab change → "Session expired" overlay → operator types password again. Refresh-token cookie (30 days) is present but unused.

**Current state**
```
nui/manager/static/v3/data/nt_data.js   apiFetch() 401 handler — currently shows the relogin overlay
nui/manager/manager.py:527-532          POST /api/v1/token/refresh — accepts Bearer with refresh JWT, returns new access JWT + sets cookie
nui/manager/auth.py                     access TTL 900s, refresh TTL 30d
```

**Target state**
1. On `401`, `apiFetch` first attempts `POST /api/v1/token/refresh` once with `credentials:'include'` (the browser sends the refresh cookie automatically — verify the backend accepts cookie auth on refresh; if not, expose the refresh token from the JWT body or send the access JWT and let backend pick the refresh part).
2. If refresh succeeds, replay the original request once with the new token.
3. Only on the *replay's* 401 do we surface the relogin overlay.
4. Concurrency: queue all in-flight 401s through a single in-progress refresh promise so we don't fire 20 parallel refresh calls.

**Steps**
- [ ] Read `nui/manager/manager.py:527-532` to confirm the refresh contract precisely (what auth method it accepts).
- [ ] Implement `_refreshTokenOnce()` in nt_data.js as a memoized in-flight promise.
- [ ] Wrap `apiFetch` 401 branch: `await _refreshTokenOnce()` then retry the call once.
- [ ] Add `tests/test_int016_auth_refresh.py`:
  - Force access expiry → assert next API call returns the data (not the login overlay)
  - Force refresh expiry → assert overlay surfaces
  - Fire 10 concurrent calls during expiry → assert exactly 1 refresh request hits the backend
- [ ] Browser verify (operator): leave NUI idle for >15 min, click any tab, verify no relogin prompt and the call succeeds.

**Acceptance**
- [ ] After 16 min idle, tab switch works without re-typing password
- [ ] Network tab shows exactly one `/token/refresh` per access-expiry event (not per request)
- [ ] After 30 days, refresh fails → relogin overlay appears

Depends on: nothing (orthogonal). Blocks: nothing — but quality of life for every operator action.

---

## 3. Wave 2 — Backend correctness (P0/P1, after Wave 1)

Now that the UI is robust to backend errors, fix the backend numbers.

### INT-017 · `Fix-Backend` — `nui_metadata` is empty; manager state is never persisted

- Status: ☐ pending · Priority: **P1** · Effort: M
- Symptom: `GET /api/v1/admin/nui_metadata → {metadata:[], count:0}`. UI's `Metadata` tab renders empty for every strategy, and several derived flags (`manager.killSwitch` etc.) are missing.

**Current state**
```
postgres/init/27_manager_tables.sql  ← nui_metadata table exists
manager.py                           ← writes? (verify with grep) — appears not to populate
```

**Step 0 — Diagnose**
- [ ] grep `INSERT INTO nui_metadata` in `nui/manager/*.py` — if zero matches, the table is never written.
- [ ] grep `nui_metadata` in `postgres/init/*.sql` — confirm the schema and any expected publishers.
- [ ] Decide: should the manager publish key state (`kill_switch_armed`, `last_recon_ts`, `last_pg_backup_ts`, etc.) to nui_metadata? OR should we delete the table + endpoint + UI tab?

**Target state** (decide based on diagnosis)
- **Option A (publish):** manager writes a row on each material state transition; UI reads via existing endpoint.
- **Option B (delete):** drop endpoint, drop UI tab, drop table.

Pick A only if there's a real consumer; B otherwise.

**Steps**
- [ ] Diagnose, decide, document.
- [ ] Implement A or B.
- [ ] Test for the chosen path.

**Acceptance**
- [ ] Either the endpoint returns rows reflecting real manager state, OR the endpoint and UI tab are both removed cleanly.

Depends on: INT-013 (PG pool healthy).

---

### INT-018 · `Fix-Backend` — verify `/api/v1/reports/transfers` exists; wire if it does not

- Status: ☐ pending · Priority: **P1** · Effort: S
- Symptom: Account tab → "Transfers · last 30D" table is empty; component looks for an endpoint we have not confirmed exists.

**Steps**
- [ ] grep `manager.py` for `/reports/transfers` and `transfers` route definitions.
- [ ] Read `nt_data.js` to find the actual endpoint AccountReport hits.
- [ ] If the endpoint exists but returns 0: confirm with PG query. (OK to be empty if no transfers happened.)
- [ ] If the endpoint does not exist: file as either Section D (add endpoint) or Section J (remove the table from UI).

**Acceptance**
- [ ] Either real transfers populate the table, or the empty state has a tooltip "No transfers in last 30 days · venue: BINANCE_USDT_FUTURES"
- [ ] If the endpoint is missing, this INT splits into INT-018A (add endpoint) + INT-018B (wire UI)

Depends on: INT-013, INT-015.

---

### INT-019 · `Fix-Aggregation` — disambiguate Portfolio top-cards vs Account-tab cards

- Status: ☐ pending · Priority: **P1** · Effort: S
- Failure mode permanently eliminated: operator confusion from seeing `Total $7,594 / Free $7,594 / Margin 33%` on Portfolio and `Total $24,996 / Free $19,997 / Margin 20%` on the Account tab — same operator, same data, different aggregation, no labels.

**Current state**
```
v3_app.jsx:413  AggKpi  → reads NTStore.strategies (allocated equity from YAML initial_equity + open uPnL)
v3_ext.jsx:1033 AccountReport → reads NTStore.account (venue balance from /api/v1/account-state, deduped by account)
```

The tooltip on each card already explains the right number — but the card *value* matches the wrong source.

**Target state** (operator decision required — pick A or B before coding):
- **Option A — Rename the Portfolio cards:** `Total equity → Allocated equity`, `Free equity → Allocated free`, `Margin ratio` removed (it does not apply to allocated capital). Then the Account tab is the canonical venue view.
- **Option B — Switch the values:** AggKpi uses `NTStore.account.total/free/marginRatio` (same as Account tab). Then we drop the per-strategy allocated breakdown, OR add a third KPI card "Allocated/Deployable".

**Recommendation: Option A.** It preserves the per-strategy view that operators rely on for capital allocation, and the venue view stays one click away. **Wait for operator confirmation before implementing.**

**Steps** (assuming Option A)
- [ ] AskUserQuestion to operator (A vs B vs hybrid)
- [ ] Update `AggKpi` labels accordingly; remove `Margin ratio` from Portfolio top-cards or compute it from venue (option B).
- [ ] Add a small "venue" link below the cards that anchors to the Account tab.
- [ ] `tests/test_int019_kpi_label_mismatch.py` asserting strings.
- [ ] Browser verify Portfolio + Account both render coherently.

**Acceptance**
- [ ] Cards on Portfolio match their tooltips
- [ ] Account tab values still come from venue
- [ ] No ambiguous "$" amount appears with two different meanings on the same screen

Depends on: INT-015. Operator decision required.

---

### INT-020 · `Fix-Aggregation` — strategy `code` collision (`s1_vd_*` siblings both reduce to `V1`)

- Status: ☐ pending · Priority: **P1** · Effort: S
- Failure mode permanently eliminated: two strategy rows display the same chip "V1"; PositionsReport filter chips lose one of the V1 strategies; logs filter cannot disambiguate.

**Current state**
```
nt_data.js _transformStrategies — code derivation collapses s1_vd_v12_bidir_binance_nt → V1 (same as s1_vd_binance_nt → V1)
v3_app.jsx PositionsReport filter chips dedup by code → loses one strategy
```

**Target state**
- `_transformStrategies` enforces uniqueness at code-derivation time:
  ```js
  // first pass: derive natural code
  const natural = (s.id.includes("v12_bidir") ? "V12" : s.id.startsWith("s1_vd_") ? "V1" : … );
  // second pass: if code already used, append _2, _3, …
  ```
- Decide canonical mapping with operator (recommend `V1` for `s1_vd_binance_nt`, `V12` for `s1_vd_v12_bidir_binance_nt`, `NS4` for ns4dca, `V11` for at_v11_ho).

**Steps**
- [ ] Implement uniqueness pass in `_transformStrategies`.
- [ ] Update any place that hardcodes the chip label (audit map + grep `"V1"` in jsx).
- [ ] Add `tests/test_int020_code_unique.py` asserting `Object.keys(strategies).every(k => uniqueCodes.has(k))`.
- [ ] Browser verify Portfolio Strategies table chips, PositionsReport filter chips, Logs & Reports filter chips all show 4 distinct codes.

**Acceptance**
- [ ] Every strategy row, filter chip, and audit reference shows a UNIQUE code
- [ ] Existing strategy IDs unchanged (the code is a UI affordance only)

Depends on: INT-015.

---

## 4. Wave 3 — UX correctness (P1, after Wave 2)

### INT-021 · `Fix-Display` — heartbeat thresholds: header chip vs per-row label disagree

- Status: ☐ pending · Priority: **P1** · Effort: S

**Current state**
```
v3_app.jsx:530  PortfolioPage   staleN  = NTStore.manager.staleHeartbeats.length    (>120 s threshold)
v3_app.jsx Heartbeat per-row    >30 s green, 30-60 amber, >60 red                  (different thresholds)
```
Result: row says `hb 3m` but header says "all heart-beats green".

**Target state**
- One source of truth: `Heartbeat.classify(ageS)` returns `{state: "green"|"amber"|"red", label: …}`. Header chip aggregates over all rows: `"green"` if all green, `"amber"` if any amber but none red, `"red"` if any red. Threshold values defined ONCE at top of `helpers.js`.

**Steps**
- [ ] Define thresholds in `nui/manager/static/v3/data/helpers.js`: `export const HEARTBEAT_THRESHOLDS = {green: 30, amber: 60}`.
- [ ] Replace both Header chip and per-row Heartbeat to import these thresholds.
- [ ] Header chip rule = max severity across rows.
- [ ] `tests/test_int021_heartbeat_threshold.py` asserts the same thresholds compile into both.
- [ ] Browser verify: with V11 at 190 s, header chip shows red, row shows red.

**Acceptance**
- [ ] Header chip never disagrees with the worst row label
- [ ] Operator-perceived heartbeat state is consistent everywhere

Depends on: INT-015.

---

### INT-022 · `Fix-Display` — recon CLEAN/0s ago is misleading when no recon has run

- Status: ☐ pending · Priority: **P1** · Effort: S

**Current state**
- `lastRunS` defaults to 0 (treated as "just now") when reconciliation_status SSE never delivered.
- ReconChip shows `CLEAN · 0 ok / 0 pend / 0 conf / 0 unmg · last 0s ago` when the only truthful answer is "never reported".

**Target state**
- `_transformReconStatus` initialises every reconcile field to `null` (not 0).
- `ReconChip` renders `state == null` → label "RECON ·" with grey dot and tooltip "Reconciliation has not reported yet". Only shows CLEAN when state is the literal string "CLEAN" AND lastRunS is finite and < 6 h.

**Steps**
- [ ] nt_data.js: change defaults to null in `_transformReconStatus`.
- [ ] v3_app.jsx ReconChip: handle null state explicitly.
- [ ] PortfolioPage header chip: handle null reconAgoS.
- [ ] `tests/test_int022_recon_null_default.py`.
- [ ] Browser verify with PG NOTIFY listener stopped → chips show "—" not CLEAN.

**Acceptance**
- [ ] Recon chip never says "CLEAN · 0s ago" when no recon ran
- [ ] Once a recon runs, the chip immediately reflects it

Depends on: INT-013, INT-014, INT-015.

---

### INT-023 · `Fix-Display` — equity-curve chart inverted date range

- Status: ☐ pending · Priority: **P1** · Effort: S

**Current state**
- Strategy Overview NET PNL · EQUITY CURVE renders `2026-05-10 → 2026-05-09 · 0 daily points` when there's <1 day of data.

**Target state**
- When `daily.length < 2`: render the raw equity series (the 5 hourly samples) as a sparkline, label `last N samples · ${oldest_ts} → ${newest_ts}`.
- When `daily.length >= 2`: render the daily aggregation as today.
- Always assert `start <= end` before rendering the date range string.

**Steps**
- [ ] Patch the daily-bucket function to return the raw series when `<2` daily buckets.
- [ ] Add an invariant check in render: `assert(samples.length===0 || tStart <= tEnd)`.
- [ ] `tests/test_int023_equity_curve_short_window.py`.

**Acceptance**
- [ ] Newly-deployed strategy shows a sensible curve from hour 1
- [ ] Date range is never inverted

Depends on: INT-015.

---

### INT-024 · `Fix-Display` — Logs & Reports "tailing five strategies + sys" hardcoded

- Status: ☐ pending · Priority: **P1** · Effort: S

**Current state**
- `v3_app.jsx:1700-…` LogsReportsPage live-logs subtitle: `"JSON-structured, tailing five strategies + sys"`.

**Target state**
- Subtitle derives N from `NTStore.strategies.length`: `"JSON-structured, tailing ${N} strateg${N===1?"y":"ies"} + sys"`.

**Steps**
- [ ] grep `tailing five` repo-wide; replace.
- [ ] `tests/test_int024_no_hardcoded_strategy_count.py`.

**Acceptance**
- [ ] grep `tailing five` returns 0 matches
- [ ] When the universe shrinks/grows the label tracks

Depends on: INT-015.

---

### INT-025 · `Fix-Display` — STRATEGY filter chips on Logs & Reports lose chips on first paint

- Status: ☐ pending · Priority: **P1** · Effort: S

**Current state**
- Filter chip set is `useMemo(() => …)` with empty deps; computed once when NTStore.strategies is empty.

**Target state**
- `useMemo(() => …, [strategies.length, …strategies.map(s=>s.id).join(",")])` so it recomputes when the universe arrives.
- Or simpler: read directly from `NTStore.strategies` per render (cheap).

**Steps**
- [ ] Locate the relevant `useMemo`s in `LogsReportsPage` (live logs filter + recent reports filter).
- [ ] Either fix deps or drop the memo.
- [ ] `tests/test_int025_filter_chips.py`.

**Acceptance**
- [ ] First paint of Logs & Reports shows all 4 strategy chips

Depends on: INT-015, INT-020.

---

### INT-026 · `Fix-Display` — open positions never populate Strategy / Portfolio (NS4 has 1 open per equity stream)

- Status: ☐ pending · Priority: **P1** · Effort: M
- Failure mode permanently eliminated: the equity-snapshots row says `open_positions: 1` for ns4dca, but `NTStore.positions` is empty so all UI position counts read 0.

**Current state**
- `NTStore.positions` is populated by `_transformPositions(portfolio.open_trades || [])` in nt_data.js + SSE `position_changed` updates.
- The equity snapshot's `open_positions` count is a SCALAR (count of open positions on the strategy at sample time), not the position rows themselves. The mismatch is between two different concepts that the UI displays as one number.

**Target state**
- Decide source of truth:
  - For **count badge** ("0 · 0L/0S") on the Strategies table: use `s.openPositions` from `/portfolio` (already a number) instead of `(NTStore.positions||[]).filter(p=>p.strat===s.code).length`.
  - For **the actual rows** in PositionsReport: continue using `NTStore.positions`.
- Diagnose why `portfolio.open_trades` is empty: the manager joins from PG; if the PG pool was exhausted at fetch time, it returns empty silently. This INT is partly subsumed by INT-013 (pool fix).
- Add an "open count vs positions row count" invariant alarm in the Health page: if `sum(s.openPositions) != positions.length`, show an alert.

**Steps**
- [ ] Patch the Strategies table count cell to read `s.openPositions` (the scalar) for the leading number, while still showing `NL/NS` from the rows where available.
- [ ] After INT-013, re-verify `portfolio.open_trades` populates correctly under load.
- [ ] Add the consistency alarm in `HealthPage`.
- [ ] `tests/test_int026_position_consistency.py`.

**Acceptance**
- [ ] NS4 row shows `1 · 1L/0S` (or `1 · 0L/1S` per actual direction) when ns4dca has 1 open
- [ ] PositionsReport shows that 1 row
- [ ] If they ever disagree, Health page lights up

Depends on: INT-013 + INT-015.

---

### INT-027 · `Fix-Display` — strategy header `up 0h · 0% cpu · 0.0G` — wire container metrics

- Status: ☐ pending · Priority: **P1** · Effort: S

**Current state**
- Strategy page header renders `up 0h · 0% cpu · 0.0G` because container metrics are not joined to the strategy.

**Target state**
- Per-strategy fan-out adds a join: find the container whose name matches `nt-v3-{strategy_short_name}` (e.g. ns4dca-ctl, at-v11-ho, s1-vd, s1-vd-v12-bidir) in `/admin/containers` response, and copy `uptime_s, cpu_pct, ram_mb` to NTStore.strategies[s.id].

**Steps**
- [ ] In `_transformStrategies`, after the basic transform, run a second pass that maps each strategy id → container name (operator-confirmed mapping table).
- [ ] Header reads from these new fields with proper fallback to "—".
- [ ] `tests/test_int027_container_metrics.py`.

**Acceptance**
- [ ] Strategy header shows real uptime / CPU / RSS
- [ ] If the mapping fails (e.g. unmapped strategy), header shows "—" not "0"

Depends on: INT-015.

---

### INT-028 · `Fix-Display` — "Recent history · 12 cycles" hardcoded

- Status: ☐ pending · Priority: **P1** · Effort: XS

**Current state**
- BtcRegimePanel: literal string "Recent history · 12 cycles" regardless of `regime.history.length`.

**Target state**
- Render `Recent history · ${regime.history.length} cycle${n===1?"":"s"}`.

**Steps**
- [ ] grep `12 cycles`; replace with template.
- [ ] `tests/test_int028_no_hardcoded_cycles.py`.

**Acceptance**
- [ ] Label matches `regime.history.length`

Depends on: INT-015.

---

## 5. Wave 4 — Cosmetic + cleanup (P2/P3)

### INT-029 · `Fix-Display` — topbar `ALL SYSTEMS 1/2` tally rule

- Status: ☐ pending · Priority: **P2** · Effort: XS
- Either include `pg_upnl` in the tally (so it reads `1/3` reflecting reality) or document the chosen subsystem set.

### INT-030 · `Fix-Display` — Docker container CPU 0% / RAM 0% for several rows

- Status: ☐ pending · Priority: **P2** · Effort: S
- Diagnose `_get_container_stats` cgroup path; fix or label "—" when stats unavailable.

### INT-031 · `Cleanup` — rename `localStorage` key `v2.route` / `v2.sview` → `v3.route` / `v3.sview`

- Status: ☐ pending · Priority: **P3** · Effort: XS
- Migration: read old key on first boot, write new, delete old; remove old read after 1 release.

### INT-032 · `Recreate-living-docs` — restore the gitignored four-doc set into `docs/_archive/_index.md` + decide policy

- Status: ☐ pending · Priority: **P3** · Effort: S
- The prior `INTEGRATION_CHECKLIST.md` / `SESSION_STATE.md` / `OPEN_QUESTIONS.md` survived in `docs/_archive/` (good). Decide: keep them archived (this file becomes the new canonical commitable plan), OR keep the archive policy AND maintain those three files locally per session (operator preference). Document the chosen policy in `docs/_archive/README.md`.

### INT-033 · `Audit` — re-run the Apr 25 mock-content sweep on current jsx

- Status: ☐ pending · Priority: **P3** · Effort: S
- Operator policy: no mocks anywhere. INT-006 through INT-010 caught 5 mock-content sites; ensure none have re-emerged between Apr 25 and now (`git log -p — nui/manager/static/v3/components/`).
- If any new mocks appear → file as INT-033A/B/C…

### INT-034 · `Verify-Restoration` — full-page UI run-through after Waves 1–3

- Status: ☐ pending · Priority: **P2** · Effort: M
- After Waves 1–3 land, redo the 2026-05-09 Playwright pass and write `docs/NUI_REVIEW_2026-05-XX.md` confirming each finding is closed.
- This is the last item; closes the review loop.

### INT-035 · `Fix-Display` — EquityChart y-axis wrong/inaccurate for sub-dollar equity band (2026-07-14)

- Status: ✅ done · Priority: **P2** · Effort: S
- Symptom: post-reset fleet equity sits in a ~$1 band around the $400 stake. `EquityChart` (`v3_app.jsx`) used a raw `min..max` scale with `"$"+Math.round(v)` tick labels → five identical `$400` ticks (axis literally wrong), and flat curves pinned to the frame floor reading like a crash.
- Fix: Heckbert "nice-number" (Graphics Gems, 1990) padded domain (8% headroom; symmetric ±0.25% band for flat series) + step-derived, magnitude-aware tick decimals in `fmtY` (no adjacent-tick label collision at $, k, or M scale) + `-$x` sign formatting + finite-subset domain guard. Gridline solid/dashed edge logic generalised from hardcoded `k===4` to `k===yTicks.length-1`.
- Verified: isolated Playwright render harness over real `equity_snapshots` data (s8/at-v11/s3/ns4dca), before/after. Deployed via manager image rebuild.

---

## 6. Dependency graph

```
                  ┌── INT-012 (ErrorBoundary) ──┐
                  │                             │
   INT-013 (PG pool) ───┐    INT-014 (upnl wd) ─┤
                        │                       │
          INT-015 (Promise.allSettled) ─────────┤
                        │                       │
                  INT-016 (auth refresh) ───────┘ <- Wave 1 complete
                        │
       ┌────────────────┴────────────────┐
       │                                 │
   INT-017 (nui_metadata)         INT-018 (transfers endpoint)
       │                                 │
       │     INT-019 (KPI mismatch — operator decision)
       │                                 │
       │     INT-020 (code uniqueness)
       │                                 │
       └─────────────┬───────────────────┘ <- Wave 2 complete
                     │
       ┌─────────────┼─────────────┐
       │             │             │
   INT-021 (HB)  INT-022 (recon)   INT-023 (equity)
   INT-024 (label)  INT-025 (chips)  INT-026 (positions)
   INT-027 (container metrics)  INT-028 (cycles)   <- Wave 3 complete
                     │
       ┌─────────────┼─────────────┐
   INT-029 / INT-030 / INT-031 / INT-032 / INT-033
                     │
                INT-034 (verify) <- review loop closed
```

No cycles. Every Wave-N item depends only on Waves ≤ N-1 (or has no deps).

---

## 7. Per-INT tracking template (paste under section 8 when starting work)

```
- [ ] **INT-NNN** `<TYPE>` — <Title>
  - Status: in_progress | pending | complete | blocked
  - Started: YYYY-MM-DD HH:MM UTC
  - Branch: feature/intNNN-<short-slug>
  - PR: #NNN
  - Notes:
  - Acceptance:
    - [ ] tests pass
    - [ ] browser verified
    - [ ] no regression in Wave-1 behaviour
    - [ ] commit pushed
```

## 8. In-flight tracker (edit as you work)

> *(Empty. Move INT items here from Wave 1–4 sections when in progress; promote back when complete.)*

## 9. Closed (most-recent first)

> *(Empty for this wave. The prior wave's closed items live in [`docs/_archive/INTEGRATION_CHECKLIST.md`](_archive/INTEGRATION_CHECKLIST.md): INT-001 through INT-011.)*

---

## 10. Verification matrix (quick sanity check after every merge)

| Check | Command | Expected after Wave 1 | Expected after Wave 4 |
|---|---|---|---|
| PG pool healthy | `curl -s localhost:8096/api/v1/admin/health \| jq .subsystems.pg` | `ok=true` | `ok=true` |
| upnl subscriber emitting | `curl -s localhost:8096/api/v1/admin/health \| jq .subsystems.pg_upnl.last_event_age_s` | < 120 | < 120 |
| Failing endpoints | `for ep in quotes component-health risk/rejections risk/max-notionals risk/rate-utilization reports/order-events reports/fills; do echo -n "$ep: "; curl -sb cookies -o /dev/null -w "%{http_code}\n" localhost:8096/api/v1/$ep; done` | all 200 | all 200 |
| Reactivity | open NUI, count `tr.clickable` rows in Strategies table on first paint | == 4 | == 4 |
| ErrorBoundary | force /execution_quality 500 in mock manager; click Performance tab | tab body shows fallback, rest of page intact | n/a |
| Auth refresh | wait 16 min then click Logs | no relogin overlay | no relogin overlay |
| Code uniqueness | `curl localhost:8096/api/v1/portfolio \| jq '[.strategies[].id]'` then check NUI chips | 4 distinct chips | 4 distinct chips |
| KPI labels | Portfolio top-card text vs Account-tab values | distinct labels, no overlap | distinct labels |

---

## 11. References

- Source review with full evidence: [`docs/NUI_REVIEW_2026-05-09.md`](NUI_REVIEW_2026-05-09.md)
- **Adversarial audit (8-lens + Playwright deep) aggregated report:** [`NUI_ADVERSARIAL_AUDIT_2026-05-09.md`](NUI_ADVERSARIAL_AUDIT_2026-05-09.md)
- Per-lens raw reports: [`_audit/L-1-security.md`](_audit/L-1-security.md), [`L-2-concurrency.md`](_audit/L-2-concurrency.md), [`L-3-financial.md`](_audit/L-3-financial.md), [`L-4-chaos.md`](_audit/L-4-chaos.md), [`L-5-trading.md`](_audit/L-5-trading.md), [`L-6-frontend.md`](_audit/L-6-frontend.md), [`L-6-frontend-deep.md`](_audit/L-6-frontend-deep.md), [`L-7-api.md`](_audit/L-7-api.md), [`L-8-ops.md`](_audit/L-8-ops.md)
- Prior wave checklist (CLOSED): [`docs/_archive/INTEGRATION_CHECKLIST.md`](_archive/INTEGRATION_CHECKLIST.md)
- Prior wave session state (CLOSED): [`docs/_archive/SESSION_STATE.md`](_archive/SESSION_STATE.md)
- Prior wave open questions (RESOLVED): [`docs/_archive/OPEN_QUESTIONS.md`](_archive/OPEN_QUESTIONS.md)
- Prior wave integration map (canonical): [`docs/NUI_INTEGRATION_MAP.md`](NUI_INTEGRATION_MAP.md)
- Operating standards (14 non-negotiable rules): `feedback_nt_v3_operating_standards.md` in operator memory
- Long-term-fix discipline: `feedback_long_term_fixes.md`
- Multi-round adversarial audits required for write paths: `feedback_multi_round_audits.md`
- Verify-before-destroy: `feedback_verify_before_destroy.md`
- Backtest-before-indicator-swap (relevant if any strategy logic shifts): `feedback_backtest_before_indicator_swap.md`

---

## 12. Wave 5 — Adversarial Audit backlog (operator pull-as-needed)

> **2026-05-10 update — Wave 5 SHIPPED.** All 42 INT-AUDIT items in this section were addressed via the 44-DP implementation track in [`NUI_WAVE5_IMPL_PLAN.md`](NUI_WAVE5_IMPL_PLAN.md). The per-DP → INT-AUDIT mapping is in each DP section header. Commits: Pass 1 `f9f5987`, Pass 2 `290f098` (+ NameError fix `3986e17`), Pass 3 `694d054` source / `549e4bf` build / `bda3750` Playwright wiring fix. The row-level Status column below was not auto-rewritten — refer to the impl plan for ground truth on each item's resolution. DP-11 deferred (self-heals on V1 decommission).

**Source:** all items below auto-converted from Critical/Important findings in [`NUI_ADVERSARIAL_AUDIT_2026-05-09.md`](NUI_ADVERSARIAL_AUDIT_2026-05-09.md). Each row cites the lens (L-N), the cross-lens risk register id (R-NN), and the file:line evidence. Pull individual items by incident, pain-point, or hardening sprint; do not treat as a sprint backlog.

**Pull discipline:**

1. Operator picks an INT-AUDIT-NNN by incident or quarterly priority.
2. Move row to §8 In-flight tracker.
3. Land as its own PR; PR description must cite the audit report and the R-NN risk id.
4. Mark complete in this table (✅) and link the merged commit/PR.

### 12.1 Critical-tier — go-no-go-blocking risks (22 items)

These were Wave 5 P0 in the audit. Pull these first if any of: (a) overnight unattended trading is needed, (b) multi-operator deployment is planned, (c) trade-sizing decisions will reference dashboard headlines.

| INT id | Lens / Risk | Title | File:line | Status |
|---|---|---|---|---|
| INT-AUDIT-001 | L-1+L-5 / R-01 | Split DB roles: manager INSERT-only on `nui_audit_log`; reaper UPDATE via stored procedure or amendments table | `27_manager_tables.sql:148`, `commands.py:158-178` | ⬜ pending |
| INT-AUDIT-002 | L-2+L-5 / R-20+R-21+R-06 | Server-side `POST /api/v1/risk/kill-all-flat` (atomic, bypass `cap_reset_halt` for HALT direction, per-strategy results) | new endpoint; replace `nt_data.js:1105,1146` | ⬜ pending |
| INT-AUDIT-003 | L-2 / R-06 | Reset `killArmed` to `false` after 30 s success window OR on any failed strategy | `v3_app.jsx:2672-2674` | ⬜ pending |
| INT-AUDIT-004 | L-2 / R-03 | Capture `pool = self._pool` once in `_PGConnManager.connection()`; survive `recreate()` mid-handler | `pg_endpoints.py:91-119` | ⬜ pending |
| INT-AUDIT-005 | L-2 / R-04 | SSE: surface QueueFull drop to client (subscriber metrics + close); end the silent-drop pattern | `manager.py:235-288` | ⬜ pending |
| INT-AUDIT-006 | L-2 / R-05 | Command reaper: add `AND result!='done'` guard to UPDATE | `commands.py:158-163` | ⬜ pending |
| INT-AUDIT-007 | L-3 / R-09 | `aggPnlToday`/`aggPnl7d` compute from strategies array (currently hardcoded 0) | `nt_data.js:1521-1526` | ⬜ pending |
| INT-AUDIT-008 | L-3 / R-11 | Wire Sharpe/Calmar/MDD-true from `/profit` endpoint (currently fetched from `/stats` which returns only exit_reasons) | `nt_data.js:1939-1949`, `manager.py:1565-1614` | ⬜ pending |
| INT-AUDIT-009 | L-3 / R-08 | FIFO realized PnL: subtract `exchange_fee` per fill; align with SQL fallback path | `db.py:399-441` | ⬜ pending |
| INT-AUDIT-010 | L-3 / R-10 | Equity curve cadence: server-aggregate to daily OR client-bucket from `ts` (currently x-axis off by ~30×) | `manager.py:1662-1670`, `v3_app.jsx:1029-1034` | ⬜ pending |
| INT-AUDIT-011 | L-3 / R-15 | V1.2 fills resolver: add `visiondonchianv1_2` fragment BEFORE `visiondonchianv1` OR ship YAML strategy id from server | `nt_data.js:1720-1741` | ⬜ pending |
| INT-AUDIT-012 | L-4 / R-16 | `Math.max(0, ts)` clamp: treat negative age as suspect (large value or null), not "fresh" | `nt_data.js:702` | ⬜ pending |
| INT-AUDIT-013 | L-4+L-7 / R-17 | Add `/api/v1/healthz` (no-auth, probes PG + subscriber); update Docker HEALTHCHECK | `manager.py:727`, `Dockerfile:72-73` | ⬜ pending |
| INT-AUDIT-014 | L-5 / R-22 | Force-exit limit→market: implement server-side enforcement OR remove `limit` ordertype from per-leg force-exit dialog | `manager.py:1238-1357`, `v3_app.jsx:1364` | ⬜ pending |
| INT-AUDIT-015 | L-6+Deep / R-30 | LogsTable `useMemo` dep `liveRows` → `liveRows.length` (panel currently freezes after first SSE log push) | `v3_app.jsx:1830` | ⬜ pending |
| INT-AUDIT-016 | L-6+Deep / R-31 | Store `setInterval` return value; `clearInterval` before re-spawning in `bootApp` (re-login currently doubles polling) | `nt_data.js:2596` | ⬜ pending |
| INT-AUDIT-017 | L-6 / R-34 | Cap 10 `NTData._*` arrays (incl. `_queueAlerts`, `_posCheckDisc`); cap `NTStore.alerts` at 50 | `nt_data.js:2399-2538` | ⬜ pending |
| INT-AUDIT-018 | L-6+Deep / R-33 | Add `visibilitychange` handler — reconnect SSE + `fetchAllData` on tab resume | `nt_data.js:2592` | ⬜ pending |
| INT-AUDIT-019 | L-7 / R-37 | Fix SPA reader keys for `/risk/max-notionals` and `/risk/rate-utilization` (currently reads `d.limits`/`d.utilization`; backend returns `d.strategies`) | `nt_data.js:1573,1586` | ⬜ pending |
| INT-AUDIT-020 | L-7 / R-36 | `/admin/pg/migrate`: execute against PG via `_pg_conn.connection()`, NOT SQLite `executescript()` | `manager.py:4308-4322` | ⬜ pending |
| INT-AUDIT-021 | L-8 / R-44 | Change default port to 8095 in `pg-backup.sh:51` and `rotate_nui_password.sh:30` (currently default 8096) | scripts | ⬜ pending |
| INT-AUDIT-022 | L-8 / R-51 | OPERATIONS.md §7 JWT rotation: correct file name `secrets/nautilus_ui_secret.secret` + cross-link `SESSION_AND_PASSWORD.md` | `OPERATIONS.md:388-392` | ⬜ pending |

### 12.2 Important-tier — operational hardening (20 items)

Pull these to harden multi-operator readiness, recovery paths, and operational visibility.

| INT id | Lens / Risk | Title | File:line | Status |
|---|---|---|---|---|
| INT-AUDIT-023 | L-3 / R-14 | pnl_decomposition: rewrite CTE to pair entries by direction/position_id; flip slippage sign per dataclass contract; cover SHORTS | `pnl_decomposition.py:99-122` | ⬜ pending |
| INT-AUDIT-024 | L-3 / R-12+R-13 | SMA200 require N≥200 (not min(len,200)); ATR rank strict `<` instead of `<=` | `manager.py:3108-3215` | ⬜ pending |
| INT-AUDIT-025 | L-5 / R-23 | Propagate JWT `sub` claim into `_write_audit_log`/`_audit_v3` (currently `actor='web_ui'` hardcoded) | `commands.py:91-104`, `manager.py:3510-3521` | ⬜ pending |
| INT-AUDIT-026 | L-5 / R-24 | `modify_stop`: re-add unmanaged-row, status, LTP-sanity guards mirror `reduce`; gate by `cap_modify_stop` | `manager.py:3528-3546` | ⬜ pending |
| INT-AUDIT-027 | L-5 / R-26 | `recon_adopt`/`recon_accept`: require `confirm_venue_verified=true`; capture `before` snapshot in audit detail; bump UI severity to high | `manager.py:3713-3752`, `v3_ext.jsx:716-720` | ⬜ pending |
| INT-AUDIT-028 | L-5 / R-28 | Surface stuck commands widget (PENDING force_exit/set_risk_state/kill >60 s); tighten reaper threshold for trade-affecting actions to 5–15 min | `manager.py:392-424` | ⬜ pending |
| INT-AUDIT-029 | L-6 Deep / I-5 | `_ntForceUpdate` debounce 50 ms trailing edge | `v3_app.jsx:2666` | ⬜ pending |
| INT-AUDIT-030 | L-6 Deep / R-32 | Decouple fetchAllData from SSE events: per-event slice refresh only (currently 45 endpoints × 10 SSE event types = 20+ req/s baseline) | `nt_data.js:2335-2374,2562-2569` | ⬜ pending |
| INT-AUDIT-031 | L-6 Deep / R-35 | Move `NTBus`/`NTStore`/`NTData`/`_ntForceUpdate`/`__nt_doLogin` off `window`; closure-only access | `v3_app.jsx:2666`, `nt_data.js` (multiple) | ⬜ pending |
| INT-AUDIT-032 | L-7 / R-39 | Add `offset`/keyset cursor to paginated GETs (audit, fills, order-events, equity, logs, etc.) | `manager.py` multiple | ⬜ pending |
| INT-AUDIT-033 | L-7 / R-40 | `/strategies/{sid}/locks` POST: ON CONFLICT UPSERT on `(strategy_id, pair, side)` | `manager.py:1996-2002` | ⬜ pending |
| INT-AUDIT-034 | L-7 / R-41 | Populate `app.state._sse_registry` from queue lifecycle so `/admin/sse_clients` returns real data | `manager.py:4633-4662` | ⬜ pending |
| INT-AUDIT-035 | L-7 / R-43 | SSE: emit `retry:` and `id:` directives; support `last-event-id` replay | `manager.py:258-289` | ⬜ pending |
| INT-AUDIT-036 | L-8 / R-45 | Reconcile docs vs code: hourly retention `KEEP=24` OR docs say 6 (pick one in 3 sites: OPERATIONS.md §8, QUICKSTART.md §7, QUICKSTART.md disk-filling) | `pg-backup.sh:29` | ⬜ pending |
| INT-AUDIT-037 | L-8 / R-46 | Rewrite `OPERATIONS.md §4 Path B/C` around `pgbackrest-restore.sh --type=time --target-time=…`; remove retired `data/postgres-wal/` references | `OPERATIONS.md:226-271` | ⬜ pending |
| INT-AUDIT-038 | L-8 / R-47 | Author `MIGRATING_FROM_V2.md`: cutover, migrate, decommission, ROLLBACK procedure | new doc | ⬜ pending |
| INT-AUDIT-039 | L-8 / R-48 | Create `postgres/rollback/00_cluster_config.rollback.sql` (the only init script without rollback) | new file | ⬜ pending |
| INT-AUDIT-040 | L-8 / R-49 | Add `pg_restore --list "$TIER_DIR/$TS_NAME"` smoke test to `pg-backup.sh:106`; gate rotation on success | `pg-backup.sh:79-105` | ⬜ pending |
| INT-AUDIT-041 | L-8 / R-50 | Wire `backup-freshness-check.sh` Telegram alert (currently a stub: stderr only); interim mail fallback | `backup-freshness-check.sh:90-94` | ⬜ pending |
| INT-AUDIT-042 | L-1 / R-02 | Add JWT revocation list (Redis-backed) for logout-time invalidation | `auth.py` | ⬜ pending |

### 12.3 Backlog (P2 / minor) — not auto-converted

Per L-1..L-8 reports, additional Important + Minor findings remain (typed Pydantic models, envelope discipline, status-code standardization per RFC 7231, tighten `{name}` regex against `..` traversal, dedupe `_transformAccount` poll branch, `last_price_ts` age in per-leg dialogs, etc.). These are tracked in the per-lens reports' §5/§6 sections; pull individually as needed by quoting the lens report directly. They are intentionally NOT promoted into this checklist to keep §12 focused on cross-lens / risk-register-mapped findings.

### 12.4 Operator-driven prioritization heuristics

Suggested order if no specific incident drives the choice:

| Trigger | Pull these first |
|---|---|
| Planning overnight unattended trade | INT-AUDIT-002, -003, -005, -006, -012, -014, -017, -028 |
| Multi-operator deployment | INT-AUDIT-001, -025, -042 |
| Operator distrusts dashboard headline numbers | INT-AUDIT-007, -008, -009, -010, -011, -023, -024 |
| Monitoring/visibility incident | INT-AUDIT-013, -034, -041 |
| Recovery-path incident (PG/backup) | INT-AUDIT-020, -021, -022, -036, -037, -038, -039, -040 |
| UX freeze / stale data complaint | INT-AUDIT-015, -016, -017, -018, -029, -030, -033 |
| API shape / endpoint correctness | INT-AUDIT-019, -020, -032, -033, -035 |
