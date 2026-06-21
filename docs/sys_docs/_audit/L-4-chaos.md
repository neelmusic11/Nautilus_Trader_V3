# L-4 · Chaos / Failure-Mode Audit — NUI + NT-V3 Manager

**Reviewer:** Chaos / Failure-Mode lens (1 of 8 parallel reviewers)
**Date:** 2026-05-09
**Scope:** `nui/manager/manager.py`, `pg_endpoints.py`, `upnl_stream.py`, `static/v3/data/nt_data.js`, `static/v3/components/v3_app.jsx` + `v3_ext.jsx`, `docker-compose.yml`, `nui/manager/Dockerfile`.

Adversarial mindset: for every external dependency the manager touches, model the worst behaviour and trace exactly what happens to the manager + UI in that scenario. The text below cites file:line everywhere it can; sections marked **not traced** call out the gaps.

---

## 1. Executive summary

### Where the system genuinely degrades gracefully
- **Brief PG outages (< watchdog cycle):** `_PGConnManager.connection()` runs `SELECT 1` on every checkout and re-fetches a live connection on failure (`pg_endpoints.py:91-119`). Endpoints raise `HTTPException(500/503)`; the SPA catches with `apiFetch` per-promise `.catch` and renders "—". The pool watchdog (`_start_pool_watchdog`) emits `pool_alert` SSE.
- **PG NOTIFY subscriber stall:** INT-014 watchdog (`upnl_stream.py:149-205`) detects "connected but silent for >120 s", fires `subscriber_stale` SSE alert, sets `_upnl_force_reconnect`, and the subscriber inner loop drops the connection on the next select() cycle (lines 263-265). Confirmed working post-incident on 2026-05-09.
- **Single endpoint timeout:** INT-015 per-fetch `AbortController` with default 25 s timeout (`nt_data.js:355-371`) prevents one hung handler from wedging `fetchAllData`.
- **Component-level UI crashes:** Each route + sub-tab is wrapped in an `ErrorBoundary` (`v3_app.jsx:2589-2642`) so a single `dangerouslySetInnerHTML` or `.toUpperCase()` crash on a malformed log row only blanks one panel.
- **Session expiry:** Refresh-token singleton (`_refreshTokenOnce`, `nt_data.js:437-467`) with 10 s abort; concurrent 401s share one in-flight promise.
- **Backup advisory-lock leakage:** INT-013-FOLLOWUP-2 dedicated backup conn (`manager.py:4231-4292`) auto-releases the session-scoped advisory lock when the conn is closed, even on manager crash mid-dump.

### Where the system silently drops or misleads
- **Health endpoint lies:** `/api/v1/health` (used by the Docker `HEALTHCHECK`) returns `{"status":"ok"}` regardless of PG state (`manager.py:727-741`). A manager flapping on PG outage stays "healthy" from Docker's perspective. **Critical for ops visibility.**
- **Future-dated `last_price_ts` masquerades as fresh:** `Math.max(0, (Date.now() - lastPriceMs)/1000)` clamps negative ages to 0 (`nt_data.js:702`). A clock-skewed strategy (or a spoofed payload, since the bridge actor signs nothing) renders "fresh" indefinitely. **Critical: a stale price could trigger a stop-loss check at the wrong perceived value.**
- **Account-state staleness invisible:** `_accountState` is overwritten by SSE `account_state` events (`nt_data.js:2377-2384`). If the bridge actor stops publishing (Binance disconnect), the UI keeps showing the last snapshot with no "as-of" age decoration in the Portfolio KPI (`v3_app.jsx:535` only checks `walletTotal>0`).
- **Unbounded UI buffers under SSE flood:** `_componentAlerts`, `_signalEvents`, `_externalOrders`, `_heartbeatStale`, `_heartbeatRecovered`, `_cacheIntegrityFails`, `_queueAlerts`, `_posCheckDisc`, `NTStore.alerts`, `_reconOrderEvents` are all `unshift`ed without length caps (`nt_data.js:2398-2538`). Long-lived browser tab + chatty alert source = OOM. Only `_logBuffer`, `_fundingRates`, `_reconAlerts`, `_indexPrices` are capped.
- **`_db_change_broadcaster` silent retry:** broad `except` resets `_initialized=False` and sleeps 2 s (`manager.py:386-389`). If an error persists (table missing, malformed row), no event is broadcast and no alert is raised — the operator sees an unchanging "last update X" timestamp.
- **CLOSE_POSITION/CLOSE_ALL idempotency:** Two rapid clicks both insert separate `commands` rows (`manager.py:2354-2362`). Strategy-side dedup is out of scope but the manager does no client-side or server-side idempotency check. Second close on a flat position will fail at strategy-side and surface as a generic 500 toast.

### Top chaos-tier risks (severity ranking)
| # | Finding | Severity |
|---|---------|----------|
| C1 | Future-dated `last_price_ts` clamps to 0 → fake "fresh" mark | **Critical** |
| C2 | Docker `HEALTHCHECK` doesn't probe PG → flapping looks healthy | **Critical** |
| C3 | Unbounded SSE alert buffers in browser → memory leak in long sessions | **Important** |
| C4 | `_db_change_broadcaster` swallows persistent errors silently | **Important** |
| C5 | Account-state freshness not surfaced when bridge actor goes silent | **Important** |
| C6 | No idempotency on Force Exit / kill-switch double-click | **Important** |
| C7 | Pool recreate during PG-down blocks on `min=2` connections | **Minor** but operator-visible |

---

## 2. Per-scenario walkthrough

### Scenario 1 — Postgres goes down for 30 s

**Severity:** Important (degrades correctly, but ops visibility partial)

**Trace:**
- Active queries inside `_PGConnManager.connection()` raise `psycopg2.InterfaceError` or `OperationalError` on the next `cur.execute`. The `with conn.cursor()` block exits via finally, `conn.rollback()` swallowed in the except, conn returned to pool (`pg_endpoints.py:83-89`).
- Next checkout: `_probe_or_reconnect` runs `SELECT 1`, which fails; the dead conn is closed via `putconn(conn, close=True)`, then `getconn()` returns a fresh slot — but **the fresh slot still tries to dial `dsn`** (psycopg2 internals). Within the 30 s window the dial fails too, and `getconn()` raises `OperationalError`. The original handler returns `HTTPException(500/503)`.
- `_db_change_broadcaster` (line 386) catches the broad exception, logs `[DB broadcaster error: ...]`, sets `_initialized=False`, sleeps 2 s, retries. **No SSE alert is raised** for this state.
- `_upnl_pg_subscriber` (line 335) catches, logs `[event-sub] disconnected`, marks `_upnl_pg_state.connected=False`, retries with exponential backoff (1 → 30 s).
- Pool watchdog (`_start_pool_watchdog`): every 30 s reads `pg_conn.stats()` — if checkouts return errors fast enough, `in_use` actually drops; saturation falls; **no recreate triggered**.
- `_probe_pg(pg_conn)` (`pg_endpoints.py:369-425`): on the next admin-health poll, `cur.execute` raises, `_probe_pg` returns `{"ok": False, "reason": "OperationalError: ..."}`. `/api/v1/admin/health` returns overall `ok=false`.
- UI: SPA's 30 s `fetchAllData` poll hits `/api/v1/admin/health`, picks up `ok=false`. Banner state is computed from `adminHealth.ok` (`nt_data.js:892`); UI shows "degraded" ntCore badge.
- Per-endpoint failures: each `apiFetch(...).then(r=>r.json()).catch(...)` independently logs the failure; the affected widget shows "—". The `staleSecs` metric on positions remains whatever it last was (positions table is fed from `/api/v1/portfolio` which returns the cached row from PG — but if PG is down, that endpoint 500s and `NTStore.positions` doesn't update).

**What's broken:**
- **C2 (critical):** Docker `HEALTHCHECK` curls `/api/v1/health` (`Dockerfile:73`) — that endpoint returns `{status:"ok"}` unconditionally (`manager.py:737-741`). Docker's view of the manager stays healthy through any PG outage of any duration.
- **Important:** No SSE alert is broadcast when `_db_change_broadcaster` is failing. Operators on the Portfolio page would see stale timestamps but no banner. The page-level "—" + the auth-gated `/admin/health` `ok=false` are the only signals.

**Recovery:** auto. Fresh PG conns succeed once PG is back; `_initialized` is reset; broadcaster resumes from `MAX(id)`.

### Scenario 2 — Postgres goes down for 5 min

**Severity:** Important — stronger than scenario 1; pool-recreate path not blocking startup, but **does** block the watchdog tick.

**Trace:**
- All of scenario 1 holds.
- `_start_pool_watchdog` waits for sustained saturation > 95% for 5 ticks (150 s) before calling `recreate()` (`pg_endpoints.py:217-285`). With PG down, in-flight queries fail fast → `_used` actually shrinks → **saturation never crosses 95%, so recreate is not triggered.** Good (avoids meaningless pool churn).
- If saturation HAD crossed (e.g. handlers blocking on TCP timeout): `recreate()` is called (line 251) → `psycopg2.pool.ThreadedConnectionPool(new_min, new_max, dsn)` is constructed (line 175). The constructor **opens `min` connections eagerly** by default. If PG is still down, this `psycopg2.connect()` blocks for the OS-default TCP timeout (~75 s on Linux per connection × `min=2`).
- The pool-watchdog thread is daemon and dedicated; the constructor blocking does NOT block FastAPI handlers, but the OLD pool reference `self._pool` was already swapped to `new_pool` BEFORE the eager dials succeed. **Race window:** between line 176 (`self._pool = new_pool`) and successful eager connect, incoming `connection()` calls dispatch to a pool that hasn't completed initialization. Verified — `ThreadedConnectionPool.__init__` builds `min` conns synchronously, so `self._pool = new_pool` is reached only after eager connects. **If PG is down, line 175 raises and `self._pool` is NOT swapped.** The exception propagates to the watchdog `_loop`'s broad `except Exception as exc: log.debug(...)` (line 279) — silently consumed, watchdog continues with the OLD pool. Acceptable.

**What's broken:**
- Watchdog repeatedly tries to recreate every 30 s during the outage, each attempt logging only at DEBUG. **Important:** missed operator-visible signal — no SSE alert that "pool recreate failed because PG is down". Operator looking at /admin/pool-stats sees `last_recreate_ts` not advancing but no error reason.

**Recovery:** when PG comes back, the watchdog's next recreate attempt succeeds.

### Scenario 3 — Postgres goes down for 30 min and comes back

**Severity:** Critical (thundering herd + audit gap)

**Trace:**
- Scenarios 1+2 hold for 30 minutes.
- When PG returns: every blocked-on-retry subsystem unblocks within the next subscriber backoff cycle (max 30 s for `_upnl_pg_subscriber`).
- `_db_change_broadcaster` re-runs `MAX(id)` queries on `nui_logs`, `equity_snapshots` and `pg_trades.max_trade_id()` (`manager.py:351-358`). **It then immediately broadcasts every row > _last_*_id**. Counters were preserved across the outage (`global` declarations) → the broadcaster correctly skips the gap.
- BUT: PG-side any new INSERTs that happened in PG (e.g. via the strategy actor still writing fills during the outage if PG itself was reachable — it wasn't, but in a partial-network scenario between manager and PG yes) get streamed all at once. The 50-row `LIMIT` per query (line 370) means catch-up is rate-limited but bursts SSE.
- **Thundering herd risk:** every browser tab's `fetchAllData` cycle was failing during the outage. On recovery, all 30 endpoints fire in parallel from each tab. With 32-slot pool and 4 tabs × 30 endpoints = 120 concurrent reads — saturates pool immediately. The 70%/90%/95% watchdog will alert via SSE, then recreate. **Pool recreate during burst means in-flight handlers use the OLD pool but new requests get the NEW pool.** Drain timeout 10 s per `recreate()` (line 145) — if the burst exceeds 10 s, old-pool handlers' conns are force-closed by `closeall()` (line 188). Those handlers will return 500.
- **Audit-trail gap:** `_audit_v3` writes via `get_db()` → SQLite, not PG. Audit trail is intact across the outage. Confirmed by inspecting `_audit_v3` (`manager.py:3510-3526`).
- **Risk:** `_upnl_pg_subscriber` does `cur.execute(f"LISTEN nautilus_events")` on reconnect — but **no replay**. Any NOTIFY events PG accumulated during the outage (PG buffers up to a configurable limit; default `max_notify_queue_pages` ≈ 64 MB) that exceed the buffer are dropped silently. NOTIFY is not durable. **For UPNL_TICK this is OK** (next tick supersedes). **For TRADE_ENTRY/TRADE_EXIT/RECONCILIATION_ALERT this means missed events in the SSE feed.** Operators on the live dashboard would not see entries that happened during the outage; they appear in the next `fetchAllData` poll though.

**What's broken:**
- **Important:** thundering-herd → pool saturation → some 500s for users during recovery. Not money-affecting but visibly bad UX.
- **Important:** missed SSE events during outage — audit-trail-completeness implication for L-5 (trading-specific). Logged here for cross-reference.

**Recovery:** auto. Pool stabilizes after the fetchAllData burst settles.

### Scenario 4 — Redis (msgbus) goes down

**Severity:** Important — invisible to manager directly, but breaks live data integrity.

**Trace:**
- Manager has **no direct Redis client** — confirmed (`grep "import redis" /home/neelesh/NT-V3/nui/manager/*.py` returns nothing). Strategy actors use Redis msgbus; manager only reads via PG NOTIFY.
- Redis down → strategy actors can't publish ticks → bridge actor's UPNL_TICK PG NOTIFY stops → `_upnl_pg_subscriber` is connected but silent.
- INT-014 watchdog catches: 120 s threshold (`upnl_stream.py:149,_UPNL_STALE_THRESHOLD_S`). Fires `subscriber_stale` SSE; UI alerts unshift. **But forcing a reconnect won't fix Redis.** This is a class of "watchdog reconnects when the upstream is the issue" — useless thrash, but not harmful (PG is still up; the reconnect succeeds, just no events flow).
- UI: alert visible. Dashboard falls back to last-known mark prices. `staleSecs` on positions starts climbing. **C1 risk:** if any strategy posts a future-dated `last_price_ts` (e.g. recovery race), staleSecs clamps to 0 — see Scenario 10.
- `/api/v1/admin/health.subsystems.pg_upnl.ok=false` after 120 s (`upnl_stream.py:386-445`). UI degraded badge.

**What's broken:**
- **Important:** No specific "Redis down" alert — operator must infer from "all strategies silent + bridge actor logs". The /admin/health probe doesn't differentiate "Redis down" vs "strategy actor crashed" vs "bridge stopped publishing". 
- The `subscriber_stale` watchdog's reconnect attempts are wasted CPU + log noise during an extended Redis outage.

**Recovery:** auto when Redis returns and strategies reconnect.

### Scenario 5 — Network partition between manager and Binance

**Severity:** Important — invisible to operator.

**Trace:**
- Manager doesn't talk to Binance (confirmed: no `import binance` or HTTP calls to `*.binance.com` in manager.py / pg_endpoints.py / upnl_stream.py).
- Account state freshness depends on the strategy actor → bridge actor → PG NOTIFY ACCOUNT_STATE event chain. If Binance partition isolates the strategy actors, ACCOUNT_STATE events stop arriving.
- `account_state` SSE event handler (`nt_data.js:2377-2384`) overwrites `NTData._accountState` and `NTStore.account` unconditionally — there is no "last seen" timestamp tracked in `NTStore.account` at the field level.
- Portfolio KPI (`v3_app.jsx:535`): `Venue margin` shows `mrPct.toFixed(1)+"%"` if `walletTotal>0`. **No staleness warning.** The KPI subtitle says "futures wallet · liquidation >80%" — gives the impression it's live.
- The /api/v1/account-state endpoint (`manager.py:2862-2887`) reads from PG (`live_trades`/`account_snapshots`-equivalent — not traced exactly, but the SSE stream is the live feed).

**What's broken:**
- **C5 (important):** Operator sees `Total $24,996` from a snapshot 30 min old without indication. `Health` page may have a "last account_state event" timestamp but it's not on the Portfolio dashboard tile. **Cross-reference L-3 (financial) — money-affecting.**

**Recovery:** auto when network heals.

### Scenario 6 — Disk fills (`/backups`, `/logs`, postgres data dir)

**Severity:** Critical for PG data dir; Important for /backups.

**Trace:**
- **/backups full:** `pg_backup` endpoint opens `with open(path, "wb") as fh:` (`manager.py:4265`). subprocess `pg_dump` writes to fh; **OSError on `os.write` from the shell, but pg_dump writes via stdout fd inherited from Python**. When disk is full, pg_dump writes fail with EFAULT/ENOSPC; pg_dump exits non-zero; `p.communicate()` returns; `p.returncode != 0` raises RuntimeError (line 4271). The except handler at line 4284-4287 calls `os.remove(path)` to clean up. Good — partial file is cleaned up. **However:** the dedicated `_backup_conn` is closed in the outer finally (line 4291) which also releases the advisory lock. Good.
- **/logs full:** Logging writes from the manager use Python's stdout/stderr, which the Docker JSON file driver writes to the host. With `max-size: 10m, max-file: 3` on the manager service (`docker-compose.yml:288-292`), logging itself caps at 30 MB. But the host's `./logs/pgbackrest:/var/log/pgbackrest` mount could fill (uncapped). pgBackRest is independent; not in our scope.
- **postgres data dir full:** PG enters a fail-state where it refuses writes; existing connections get `ERROR: could not extend file ... No space left on device`. Manager handlers raise 500. `_db_change_broadcaster` errors out. Pool watchdog doesn't help (it's a write-side problem, not a saturation problem).
- The UI's fail-fast catch `apiFetch(...).catch` shows "—". The `pool_alert` SSE doesn't fire (no saturation). `pg_upnl` watchdog will fire `subscriber_stale` because no NEW events flow. **The Portfolio page would show stale data with a `subscriber_stale` toast.**

**What's broken:**
- **Important:** pg_backup partial file IS cleaned up — verified at line 4284-4286.
- **Critical:** disk-full on PG data dir → no Telegram alert fires in this code path. The `notifications` thread (`notifications.py`) writes to PG → fails → silent. The only operator signal is the SSE `subscriber_stale` (after 120 s). 

**Recovery:** manual — operator must free disk and likely restart PG.

### Scenario 7 — Manager OOM-killed mid-write to `nui_audit_log`

**Severity:** Important.

**Trace:**
- `_audit_v3` (`manager.py:3510-3526`) writes to SQLite. If the manager is OOM-killed mid-`db.commit()`, SQLite's journal recovers on next open: either the row is fully present or fully absent.
- For trade-affecting actions: looking at `force_exit` (line 1238-1357), the audit log is written ONLY in `_audit_reject` failure paths (line 1256-1273) — **not on success**. The success path delegates to `submit_command` (line 1289), which writes the audit log at line 2333-2344, **AFTER** the PG INSERT INTO commands at line 2354-2362.
- Sequence on success: (1) PG INSERT INTO commands, (2) `_mirror_to_runtime_bus` runs, (3) inside that mirror SQLite INSERT INTO nui_commands + INSERT INTO nui_audit_log + commit (line 2345). Atomic at SQLite level.
- **Race window:** if manager is OOM-killed between PG commit (step 1, line 2363) and SQLite commit (step 3, line 2345), the durable command exists in PG but no audit row exists. Strategy still picks up the command and executes — operator sees the action happen with no audit trail. **This violates the "trade-affecting actions logged BEFORE execution" principle that the prompt assumes.**

**What's broken:**
- **Important:** audit-trail completeness gap on OOM. The PG `commands` table itself contains the action + payload + state — that's the durable record. But `nui_audit_log` (the operator-facing Audit tab) is missing this row. Operator looking at the audit log doesn't see the force-exit; the strategy executed it; reconciliation finds the position closed.
- **Mitigating:** PG `commands` table IS the source of truth for "what was queued"; the audit log is the human-readable trail. `list_commands` (line 2418) shows the durable PG row. Fine for forensic reconstruction; bad for at-a-glance visibility.

**Recovery:** auto. Future commands work. Lost audit row stays lost.

### Scenario 8 — Container restart loop (manager keeps OOM-ing)

**Severity:** Critical for ops visibility.

**Trace:**
- docker-compose restart: `unless-stopped` (`docker-compose.yml:234`). Indefinite retries.
- HEALTHCHECK: `curl -f http://localhost:8095/api/v1/health` every 30 s (`docker-compose.yml:266-271`, `Dockerfile:72-73`). 
- `/api/v1/health` returns `{"status":"ok",...}` UNCONDITIONALLY (`manager.py:727-741`). Does NOT touch PG, SSE, subscriber, anything. **As long as the FastAPI loop is alive, healthcheck passes.**
- mem_limit: 512m (`docker-compose.yml:287`). If the manager's working set climbs above 512 m (e.g. SSE queue full of un-drained client queues — Scenario 17), it OOMs. Container restarts; healthcheck passes within 15 s (start_period); Docker reports healthy.
- Operator sees manager "running" in `docker ps`. No restart counter on the dashboard. The Health page shows whatever the freshly-restarted manager has (which is fresh → looks fine).

**What's broken:**
- **C2 (critical):** healthcheck doesn't probe PG, doesn't probe subscriber, doesn't probe SSE liveness. A manager flapping every 60 s looks healthy from outside.
- The `restart_manager` admin endpoint (line 4053) DOES emit an audit row before `os._exit(0)` (line 4060). But OOM kill doesn't go through that path — pure SIGKILL → no audit, no SSE.
- The /admin/health endpoint DOES check PG + sqlite + pg_upnl. **But it's auth-gated.** Docker can't use it without a token.

**Recovery:** depends on root cause. Restart loop can persist forever with healthcheck = OK.

### Scenario 9 — Clock skew between manager and PG

**Severity:** Minor unless extreme.

**Trace:**
- PG uses `NOW()` in queries (e.g. `_probe_pg`, `_reap_stale_pg_commands`).
- Manager uses `time.time()` for timestamps (e.g. `_heartbeat_monitor` line 304).
- Cross-reference: `_heartbeat_monitor` (line 295-336) computes `elapsed = now - s["last_heartbeat"]` where `last_heartbeat` is written by the strategy actor's heartbeat handler — **needs verification** whether that's `time.time()` (manager) or `NOW()` (PG) on insert. Not traced — would require strategy code or NUI heartbeat ingestion.
- If skew is 60 s: minimal impact (heartbeat threshold is 2.5 × 1800 s = 75 min; 60 s skew is noise).
- If skew is hours: manager's `time.time() - last_heartbeat` could compute negative or wildly inflated. `_heartbeat_monitor` line 310 `if elapsed > threshold` would trigger immediately if clock jumps backward; mass-mark-offline event. SSE storm of `strategy_update` events. Operators sees "all strategies down".
- `idle_in_transaction_session_timeout` is PG-side; safe.
- SSE event timestamps come from `time.time()` in `_broadcast_sse` (line 239). UI displays `t: tsMs || Date.now()` (e.g. `nt_data.js:762`). If manager clock is 1 h fast, alerts show future times — cosmetic.

**What's broken:**
- **Minor** unless skew is hours. No NTP monitor is built into the manager.
- **Cross-link to C1:** `staleSecs` clamp (Scenario 10) is the dangerous form of clock-skew handling.

**Recovery:** manual NTP fix.

### Scenario 10 — Strategy actor sends `last_price_ts` from the future

**Severity:** **Critical** (this is C1 in the executive summary).

**Trace:**
- Position objects come from `/api/v1/portfolio` → backend reads from `live_trades.last_price_ts` (set by strategy/bridge actor).
- `nt_data.js:697-702`:
  ```js
  if (t.last_price_ts) {
    var parsed = Date.parse(t.last_price_ts);
    if (!isNaN(parsed)) lastPriceMs = parsed;
  }
  var staleSecs = lastPriceMs != null ? Math.max(0, (Date.now() - lastPriceMs) / 1000) : null;
  ```
- A future-dated `last_price_ts` (e.g. clock-skewed strategy or malicious strategy with code-exec) → `(Date.now() - lastPriceMs)` is negative → `Math.max(0, …)` clamps to 0.
- UI renders `staleSecs=0` → "fresh" green dot on the position row → operator trusts the LTP shown.
- **Cross-link to L-5 trading-specific:** if the operator triggers a Force Exit on this position, the manager-side flow uses the strategy-supplied symbol/tradeid; the strategy will execute at venue-current price, so the actual trade isn't at the stale price — the **operator's decision** is poisoned (they thought the price was X based on the green dot; they're getting Y).

**Fix:** clamp the OTHER way. Treat negative ages as a STAILER signal, not fresher. Suggested:
```js
var staleSecs = lastPriceMs != null ? Math.max(0, (Date.now() - lastPriceMs) / 1000) : null;
// becomes:
var rawAge = lastPriceMs != null ? (Date.now() - lastPriceMs) / 1000 : null;
var staleSecs = rawAge != null ? (rawAge < 0 ? 1e9 : rawAge) : null;
// or just rawAge < 0 → null + render "?" in UI
```

**What's broken:**
- **Critical:** an attacker (any code path that can write `live_trades.last_price_ts`) can disguise stale prices as fresh. Most realistic vector: NTP misconfig on a strategy host. Less realistic: malicious strategy module. Either way, the UI lies.

**Recovery:** clock fix → real timestamps resume → next tick overwrites.

### Scenario 11 — `/quotes` returns a price way off market (data corruption)

**Severity:** Critical for operator decision-making, low likelihood.

**Trace:**
- `/api/v1/quotes` (`manager.py:3010-3037`) reads from PG. If PG's row is corrupted (e.g. unit conversion bug, decimal-place error, BEP-style 1000SHIB vs SHIB confusion), the UI displays the bad price.
- Operator sees wrong LTP → may trigger Force Exit at a wrong perceived price.
- **No sanity-check filter** in the manager (e.g. "if price changed > 50% from last quote, flag as suspect"). The bridge actor and strategy code could have such a filter — out of scope.

**What's broken:**
- **Critical** but low likelihood. No sanity filter before display.
- **Mitigating:** the strategy itself executes at venue-current price; the manager doesn't price the order. But the operator's **decision** is anchored on a wrong number.

**Recovery:** manual.

### Scenario 12 — pg_dump runs during a schema migration

**Severity:** Important.

**Trace:**
- INT-013C: `pg_backup` adds `--lock-wait-timeout=120000` to pg_dump argv (`manager.py:4263`). If pg_dump can't acquire the schema lock within 120 s, it fails fast.
- INT-013-FOLLOWUP-2: dedicated `_backup_conn` holds advisory lock `8096_8096` to prevent two concurrent dumps (line 4218).
- Migration: `pg_migrate` endpoint (`manager.py:4299-4322`) reads `/app/db/pg_init/*.sql` and runs `db.executescript(f.read_text())` — but wait, that's `get_db()` which is **SQLite**, not PG. **This endpoint is mis-named or broken** — it's running SQL against the local SQLite, not the PG cluster. Not directly related to chaos but worth noting.
- Real PG migration would be operator-side `psql -f` or via Alembic — out of band. If operator runs ALTER TABLE during pg_dump:
  - DDL takes AccessExclusiveLock; pg_dump holds AccessShareLock on every table.
  - DDL waits for pg_dump to finish (or vice versa, depending on order).
  - With `--lock-wait-timeout=120000`, pg_dump fails after 120 s.
- The endpoint surfaces the failure as `RuntimeError(err.decode...)` → HTTP 500 (`manager.py:4271-4287`). The audit row is written via `_audit_v3("pg_backup_skipped"...)` ONLY if the advisory lock isn't acquired (line 4248). For a `--lock-wait-timeout` failure during dump, **no audit_v3 row is written** — the exception propagates, and the FastAPI raises 500, but `_audit_v3("pg_backup", ...)` only fires on success (line 4295).

**What's broken:**
- **Important:** failed backup due to lock contention has no audit trail beyond the FastAPI error log. Operator clicking "Backup" in the UI sees a generic error toast. They might retry, succeed, but the prior failure is invisible in the Audit tab.
- **Aside:** `pg_migrate` runs against SQLite — that's a separate bug (cross-link to L-7 API contract).

**Recovery:** auto retry by operator.

### Scenario 13 — Operator triggers backup, then logs out before it finishes

**Severity:** Minor.

**Trace:**
- pg_backup is a synchronous request. The FastAPI handler runs `subprocess.Popen(...).communicate(timeout=1800)` (line 4266-4269) on the thread that handled the request.
- Logging out doesn't kill server-side handler threads — FastAPI's session is stateless beyond the cookie. The HTTP request stays open until the subprocess returns.
- Browser closes the connection (logout = navigate away or `EventSource.close()` doesn't apply here, just regular fetch). FastAPI sees the disconnect via `Request.is_disconnected()` — but `pg_backup` doesn't check for it. The handler continues to completion.
- pg_dump finishes; `_audit_v3("pg_backup", ...)` writes the audit row (line 4295). Backup file persists in `/backups/`.

**What's broken:** Nothing — the operation completes correctly. Not even an issue: the audit row is written even after operator logs out. **CLEARED.**

### Scenario 14 — `/token/refresh` returns 200 OK with malformed JSON

**Severity:** Minor.

**Trace:**
- `nt_data.js:453-461`:
  ```js
  }).then(function (r) {
    if (!r.ok) return settle(false);
    return r.json().then(function (d) {
      if (d && d.access_token) { _accessToken = d.access_token; return settle(true); }
      return settle(false);
    }).catch(function () { return settle(false); });
  ```
- `r.json()` rejects on malformed JSON; the `.catch` returns `settle(false)`.
- `settle(false)` clears the timer and releases the singleton (`_refreshInflight = null`, line 446).
- Next 401 retry surfaces login overlay. Acceptable.

**What's broken:** Nothing. **CLEARED.**

### Scenario 15 — Two tabs both 401 simultaneously

**Severity:** Important — close-but-not-quite.

**Trace:**
- Tab A: `apiFetch` → 401 → `_refreshTokenOnce()` → fetch /token/refresh in flight; `_refreshInflight = promise`.
- Tab B: `apiFetch` → 401 → `_refreshTokenOnce()` → since `_refreshInflight` is per-window (not shared across tabs), **Tab B fires its own refresh request.** The singleton dedup is **per-tab only**, not cross-tab.
- Backend: `refresh_token` endpoint (`manager.py:658-709`) succeeds; mints new tokens; rotates refresh cookie.
- **Race:** Tab A's refresh request lands first; sets cookies (httpOnly nautilus_session, nautilus_csrf, nautilus_refresh). Tab B's refresh request uses the OLD nautilus_refresh cookie. INT-016A-FOLLOWUP rotates the refresh cookie on every refresh (line 700-708). So Tab B's request might use the OLD refresh token — **which is still valid** (the JWT itself hasn't expired, but the cookie was rotated).
- Worst case: A succeeds, B succeeds with the old refresh token (since nothing on the server tracks token revocation — JWTs are stateless). Both tabs get fresh tokens. Both work. The server just rotated the cookie twice; the browser keeps the latest one.
- **Edge case:** if A returns false (refresh JWT expired) AND B returns false simultaneously:
  - Both tabs see false → both call `showLoginOverlay("Session expired")`.
  - Operator types password in Tab A; A's `doLogin` (`nt_data.js:265-298`) fetches `/api/v1/token/login`; Set-Cookie lands on the SHARED domain → all tabs get the new cookies.
  - Tab B's overlay is still showing. There's no auto-detect. Operator must click Login in Tab B too, OR refresh — Tab B's first apiFetch will succeed because cookies are in place. **In practice the overlay just sits there**; Tab B has no SSE handler that triggers a re-check.
- The `connectSSE`/`autoLogin` in `nt_data.js:2601-2612` runs only at boot, not on overlay close.

**What's broken:**
- **Important UX:** Tab B's login overlay does not auto-dismiss after Tab A logs in. Not a security bug, but operator sees ghost overlay.

**Recovery:** click anywhere on Tab B → overlay close, tab works.

### Scenario 16 — Operator changes `NAUTILUS_UI_ACCESS_TTL_S` while sessions are active

**Severity:** Minor.

**Trace:**
- `auth.py:124` reads env at module load. Change requires container restart.
- After restart: `_ACCESS_TOKEN_TTL` is the new value. Existing JWTs were minted with the OLD `exp` claim — those continue to validate until their original expiry.
- New JWTs (login + refresh paths) use the new TTL.
- The cookies' `max_age` (set in `login`/`refresh_token` handlers) uses `_ACCESS_TOKEN_TTL` at the time of issuance. Old cookie's max_age is still its original value; new cookies use the new value. Cookie deletion/re-issuance happens on next refresh.

**What's broken:** Nothing — behaviour is "old tokens drain, new tokens use new TTL". Operator might be surprised but not insecure. **CLEARED.**

### Scenario 17 — SSE consumer (browser tab) closes mid-broadcast

**Severity:** Important.

**Trace:**
- `sse_generator` (`manager.py:258-289`):
  ```python
  queue: asyncio.Queue = asyncio.Queue(maxsize=200)
  with _sse_lock: _sse_queues.append(queue)
  try:
      while True:
          if await request.is_disconnected(): break
          try:
              msg = await asyncio.wait_for(queue.get(), timeout=20.0)
              ...
              yield ...
          except asyncio.TimeoutError:
              yield ": keepalive\n\n"
  finally:
      with _sse_lock:
          if queue in _sse_queues:
              _sse_queues.remove(queue)
  ```
- The `finally` block removes the queue from `_sse_queues` — good.
- BUT: detection of disconnect relies on `await request.is_disconnected()` at the top of each loop iteration. If a client closes mid-`yield` (e.g. SSE network drop), the next `yield` raises `ConnectionResetError` or similar. The `try` covers `asyncio.TimeoutError` only — any other exception propagates out, hits the `finally`, queue is cleaned up. Good.
- **Race in `_broadcast_sse`** (line 235-255): the `_put` callback on the loop iterates `_sse_queues` and `put_nowait`s. If a queue is full (subscriber slow), it's added to `dead`. After the loop, dead queues are removed and `_sse_metrics["subscribers_dropped_total"]` increments. Good — this prevents a slow consumer from accumulating memory.
- **Memory leak risk:** if many tabs open and close rapidly, the `_sse_queues` list grows transiently. The `with _sse_lock` ensures atomicity but doesn't bound size. With 200-msg queue × 200 subscribers × payload size = could reach 100s of MB. mem_limit=512m means manager OOM at high churn. Realistic? Probably not — operator workstation has limited tabs.

**What's broken:**
- **Important** but not critical: cleanup is correct on graceful close. Edge case is when an HTTP/2 stream hangs in CLOSE_WAIT — the `request.is_disconnected()` check might not fire until the next iteration (max 20 s after last keepalive). 20 s of accumulating queue messages × 200 cap = bounded, fine.

**Recovery:** auto.

### Scenario 18 — Strategy actor PID-files an old `last_heartbeat`, container restarts, dual-heartbeat race

**Severity:** Important.

**Trace:**
- `_heartbeat_monitor` (line 295-336) reads `last_heartbeat` from SQLite `strategies` table. Updated by the strategy's heartbeat handler — not traced (registration logic is on the strategy SDK side or via PG NOTIFY).
- If A and A2 are both alive briefly (cross-fade): both write `last_heartbeat=t_now`. SQLite: last writer wins. The race is inherent and unbounded — if t1 < t2 < t1' < t2', the final value is whichever arrives last.
- For `_heartbeat_monitor`: it reads the row, computes elapsed, updates status — all within a single `with get_db()` block (line 299). The block holds the conn lock briefly. Multi-writer is serialized by SQLite WAL.

**What's broken:** Nothing concretely. **CLEARED** for the manager-side; strategy-side coordination is out of scope.

### Scenario 19 — PG advisory lock orphaned after manager crash

**Severity:** Minor.

**Trace:**
- INT-013-FOLLOWUP-2 (commit `570fd48`) uses dedicated psycopg2 conn for `pg_dump` (`manager.py:4234`).
- If the manager process crashes (SIGKILL, OOM): the OS closes the TCP socket; PG sees EOF; the session ends; **session-scoped advisory locks auto-release.** Confirmed PG behaviour.
- The `finally` block (line 4288-4293) tries to close on exception but the OS does it for us anyway.

**What's broken:** Nothing. **CLEARED.**

### Scenario 20 — Operator clicks "Force Exit" twice in quick succession

**Severity:** Important.

**Trace:**
- `force_exit` endpoint (`manager.py:1238-1357`): no idempotency check. Each click POSTs to `/api/v1/strategies/{sid}/forceexit`.
- Each call inserts a new row into PG `commands` (via `submit_command` line 2354-2362) AND a new row into SQLite `nui_commands` + `nui_audit_log` (via `_mirror_to_runtime_bus` line 2304-2346).
- Strategy-side: receives two CLOSE_POSITION commands. First closes the position; second hits an already-flat position and returns an error (or no-op, depending on strategy SDK). The SDK behaviour determines UX.
- UI: `force_exit_ack` SSE handler (`nt_data.js:2374`) → `fetchAllData()`. First click's ack arrives → UI refreshes → position is gone (or `unmanaged`). Second click might already have been issued (operator double-click within 200 ms) — its ack arrives → UI refreshes again → no change. Or its execution fails → SSE `recon_order_event` with the error → toast.

**What's broken:**
- **Important UX:** no client-side debounce on the Force Exit button. No server-side dedup. Operator may panic-click during a fat-finger moment.
- Mitigating: in the UI, there's a confirm dialog (`v3_app.jsx:794` "Flatten every open leg…description") that requires confirmation. So a true double-click is two confirmation flows. But two intentional clicks (operator nervous, hit twice) → two queued commands.

**Recovery:** auto. Second command no-ops.

---

## 3. Cross-cutting findings

### CC-1 · Healthcheck dishonesty
**Affected scenarios:** 1, 2, 3, 8.
The Docker `HEALTHCHECK` (Dockerfile:72-73) calls `/api/v1/health`, which returns `{"status":"ok"}` regardless of subsystem state. This means:
- Container restart loops look healthy from outside.
- External monitors (e.g. Uptime Kuma) get false positives.
- The richer `/api/v1/admin/health` exists but is auth-gated.
**Fix suggestion:** add an unauthenticated `/api/v1/healthz` that probes `_pg_conn.stats()` and `_upnl_pg_state.connected` and returns 503 when degraded. Keep `/api/v1/health` as a pure-liveness for backward compat.

### CC-2 · Future-timestamp clamps everywhere
**Affected scenarios:** 9, 10.
`Math.max(0, ...)` in `nt_data.js:702` is the dangerous form. Audit grep:
```
grep -n "Math.max(0," /home/neelesh/NT-V3/nui/manager/static/v3/data/nt_data.js
grep -n "Math.max(0," /home/neelesh/NT-V3/nui/manager/static/v3/components/v3_app.jsx
```
should be run; any age computation needs to treat negative as suspect, not zero.

### CC-3 · Unbounded UI alert buffers
**Affected scenarios:** 4, 5, 6, 8, 17.
Long-lived browser tab + chatty alert source → memory leak. Buffers without `length` cap (verified):
- `NTStore.alerts` (line 2458, 2487, 2502, 2514, 2598)
- `NTData._componentAlerts` (line 2399)
- `NTData._instrumentAlerts` (line 2410, 2413)
- `NTData._heartbeatStale` (line 2525)
- `NTData._heartbeatRecovered` (line 2528)
- `NTData._cacheIntegrityFails` (line 2531)
- `NTData._signalEvents` (line 2534)
- `NTData._externalOrders` (line 2537)
- `NTData._queueAlerts` (line 2447)
- `NTData._posCheckDisc` (line 2450)
- `NTData._reconOrderEvents` (line 2430)
**Fix:** apply the same `if (xxx.length > 100) xxx.length = 100` pattern used by `_logBuffer` (line 2551) and `_fundingRates` (line 2389). Could be one helper `pushBounded(arr, item, max)`.

### CC-4 · Silent-retry-without-alert pattern
**Affected scenarios:** 1, 2, 3, 6.
`_db_change_broadcaster` (line 386-389), `_reap_stale_pg_commands` (line 423-424), pool watchdog (line 279) all `log.warning` and continue on persistent errors. None emit SSE alerts. Result: subsystems can be silently broken for hours. The INT-014 watchdog DOES emit SSE — that pattern should be applied to the other subsystems.

### CC-5 · Audit-trail completeness on partial-success
**Affected scenarios:** 7, 12.
Multiple write paths log audit only on success or only on rejection — not both. Examples:
- `pg_backup` lock-wait-timeout failure path (Scenario 12)
- `force_exit` success path delegates audit to `submit_command`'s mirror — atomicity gap if OOM mid-write (Scenario 7)
**Fix:** centralize "command issued + audit" in a single PG transaction where possible; for SQLite mirror, accept the gap is theoretical and add a periodic reconciler from PG `commands` → `nui_audit_log`.

### CC-6 · Manager↔strategy data trust boundary
**Affected scenarios:** 10, 11.
The manager treats every field from PG (written by strategy/bridge actors) as truthful. `last_price_ts`, `current_price`, `nt_position_id` — none are validated. A misbehaving strategy can poison operator decisions via:
- Future timestamps (C1)
- Wrong-by-orders-of-magnitude prices
- Orphan position rows that look real
The fix is either (a) sign payloads from strategy→bridge→PG (heavy), or (b) display range/sanity checks in the UI (light, e.g. flag if price outside 50% band of last quote).

---

## 4. Cleared concerns

| # | Scenario | Why cleared |
|---|----------|-------------|
| 13 | Operator logs out mid-backup | Server-side handler runs to completion; audit row written. |
| 14 | /token/refresh malformed JSON | `.catch(()=>settle(false))` properly handles. |
| 16 | TTL change with active sessions | Old tokens drain naturally; new tokens use new TTL. |
| 18 | Dual-heartbeat race | Last-writer-wins is acceptable; SQLite WAL serializes. |
| 19 | Advisory lock orphan after crash | Session-scoped lock auto-releases on conn close. |

---

## 5. Severity rollup

| Severity | Count | Items |
|----------|-------|-------|
| **Critical** | 3 | C1 (future-ts clamp, Scenario 10), C2 (healthcheck dishonesty, Scenarios 1/2/3/8), Scenario 11 (data-corrupted /quotes) |
| **Important** | 11 | Scenarios 1/2/3/4/5/6/7/12/15/17/20 — degraded behaviour with operator-invisible signals or recovery friction |
| **Minor** | 4 | Scenarios 9, 13, 14, 16, 18, 19 — cosmetic or already-handled |

Severity for cross-cutting: CC-1 inherits Critical from C2; CC-2 inherits Critical from C1; CC-3/4/5/6 are Important.

---

## 6. Suggested follow-up INT items

| ID | Lens | Description | File:line | Priority |
|----|------|-------------|-----------|----------|
| INT-CHAOS-1 | L-4 | Add `/api/v1/healthz` (no-auth, probes PG + subscriber). Update Docker HEALTHCHECK. | `manager.py:727`, `Dockerfile:72` | High |
| INT-CHAOS-2 | L-4 | Treat `staleSecs < 0` as suspect, render "?" or large value. | `nt_data.js:702` | High |
| INT-CHAOS-3 | L-4 | Bound all SSE alert buffers (CC-3 list). | `nt_data.js:2399-2538` | High |
| INT-CHAOS-4 | L-4 | Add SSE `db_broadcaster_stale` watchdog mirroring INT-014. | `manager.py:344-389` | Medium |
| INT-CHAOS-5 | L-4 | Surface "account_state freshness" age on Portfolio KPI. | `v3_app.jsx:535` | Medium |
| INT-CHAOS-6 | L-4 | Sanity-check `/quotes` LTP (e.g. ±50% band vs last) before render. | `v3_app.jsx`, `nt_data.js:1878` | Medium |
| INT-CHAOS-7 | L-4 | Audit row for `pg_backup` lock-wait-timeout / pg_dump non-zero exit. | `manager.py:4271-4287` | Low |
| INT-CHAOS-8 | L-4 | Periodic reconciler PG `commands`.id → `nui_audit_log.command_id` to backfill on OOM gap. | `manager.py:_audit_v3` + new bg thread | Low |
| INT-CHAOS-9 | L-4 | Cross-tab refresh-token broadcast via BroadcastChannel — Tab B auto-dismisses overlay when Tab A logs in. | `nt_data.js:265, 437` | Low |
| INT-CHAOS-10 | L-4 | Client-side debounce on Force Exit button (1 s); server-side rate-limit on `/forceexit` per (sid, trade_id) pair. | `v3_app.jsx:794`, `manager.py:1238` | Medium |

---

## 7. Methodology and limits

This is a static + structural analysis. Tools used: Read + Grep on the listed files; manual trace of each scenario through the call graph. Not run: live load tests, actual outage drills, browser memory profiling.

**What this audit cannot verify:**
- Actual subscriber-stale recovery time under real network partitions (only reasoned about via the watchdog code).
- Strategy-side dedup of duplicate force-exit commands (out of scope).
- PG NOTIFY drop behaviour at extreme queue pressure (PG version-specific; not exercised).
- Browser memory growth under multi-day session — would need real telemetry.

**Confidence calibration:**
- C1 (future-ts clamp): **High** — code path is unambiguous.
- C2 (healthcheck): **High** — Dockerfile + endpoint code are definitive.
- C3 (unbounded buffers): **High** — grep + length-cap check is mechanical.
- Scenario 7 (OOM mid-audit): **Medium** — depends on exact OOM timing, hard to repro.
- Scenario 11 (corrupted /quotes): **Medium** — likelihood low, impact reasoned.

End of L-4 chaos audit. Total scenarios: 20 + 6 cross-cutting = 26 risk surfaces examined. 3 Critical, 11 Important, 6 Minor, 6 Cleared.
