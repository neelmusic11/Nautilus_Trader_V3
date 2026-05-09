# NUI rehab wave — production-readiness code review

**Review window:** 2026-05-09 · 3 commits on `main` (`8e4a8cc..20f82a5`, NUI-only paths)
**Commits in scope:** `1e80983` (Wave 1), `93592f7` (Wave 2+3), `20f82a5` (Wave 4)
**Plan:** `docs/NUI_FIX_PLAN.md` (23/23 INT items reportedly green; tests 125/125)
**Reviewer focus:** durability under partial failure, concurrency, auth/cookie security, error containment, fragile UI joins
**Excluded:** the 3 data-updater commits in the same range (`b2a17af`/`c0d70bb`/`df6d418`).

The shipped work is meaningfully better than what it replaced — the 7-layer PG self-healing and Promise.allSettled changes alone justify the wave. But there are several **production-grade defects** that will bite the next time this stack hits unhappy-path conditions, and one **security-relevant** correctness gap. This file enumerates them and maps each to the line of code it affects.

---

## 1 · Strengths (worth preserving / amplifying)

- **`postgres/init/00_cluster_config.sql:16-54`** — defensive layering done correctly: cluster-wide `idle_in_transaction_session_timeout=5min` is the right floor; per-role overrides (60 s for `nt_trading_ops`, 120 s + 60 s idle-cap for `strategy_user`, 30 min + 120 s lock-wait for `backup_user`) match the actual workload profiles. The DO-block guards on `pg_roles` for `strategy_user` / `backup_user` mean the SQL is genuinely re-runnable. The accompanying `scripts/apply_pg_cluster_config.sh` is a clean idempotent applicator with verification probes.
- **`nui/manager/pg_endpoints.py:33-89`** — `_PGConnManager` has the right shape: probe-on-checkout (`_probe_or_reconnect`), per-checkout `SET statement_timeout / lock_timeout`, rollback in `finally`. The pattern-matches NT-core best practice and is robust against PG bounces.
- **`nui/manager/pg_endpoints.py:165-253`** — pool watchdog has good hysteresis (3-tick crit, 5-tick fatal at 30 s ticks) and emits SSE before recreating, giving operators a window to react. `was_alerted` flag prevents alert spam.
- **`nui/manager/upnl_stream.py:142-205`** — `_upnl_subscriber_watchdog` paired with `_upnl_force_reconnect: threading.Event` is the right primitive for the detect-then-force-reconnect handoff. Uses `is_set()` inside the inner select() loop so the wakeup is deterministic.
- **`nui/manager/static/v3/data/nt_data.js:345-420`** — `apiFetch` with `AbortController`+`setTimeout` and a single `_clearTimer` shared between resolve/reject is a textbook clean implementation. Default 25 s with `opts.timeout` override is the right knob.
- **`nui/manager/static/v3/data/nt_data.js:1858-2181`** — replacing both Promise.all chains with `Promise.allSettled` plus moving `lastFetchTs = Date.now()` into `.finally()` *correctly* changes the freeze-on-first-failure semantics. The `.catch(...).finally(...)` ordering is the only one that survives both rejected jobs and a throw inside the recompute body.
- **`nui/manager/static/v3/components/v3_app.jsx:2571-2621`** — `ErrorBoundary` correctly uses `getDerivedStateFromError` (sync state) + `componentDidCatch` (side effects) and wraps `NTStore.alerts.unshift` in try/catch so a mutation throw cannot recurse into another render error. Per-route + per-strategy-tab boundaries are the right granularity.
- **`nui/manager/auth.py:107-125`** — bounded env-overridable TTLs with explicit `[lo, hi]` clamping and warn-and-default-on-bad-value is exactly the right defensive pattern; closes the "typo produces 1-second session" footgun.
- **`scripts/rotate_nui_password.sh`** — interactive / one-shot / `--random` modes, `chmod 600` enforced, password never logged, post-rotate `/api/v1/token/login` smoke test. A model rotation script.
- **`nui/manager/manager.py:468-503`** — `_seed_nui_metadata_baseline` uses `ON CONFLICT (strategy_id, key) DO NOTHING`, opens its own `get_db()` connection (bypasses the pool, can't deadlock the app pool against itself), wrapped in try/except so a seed failure is *non-fatal* to startup. Good isolation.

---

## 2 · Issues — ranked by severity

### Critical (must fix before next operator trades against this stack)

#### C-1 · pg_dump advisory lock holds a pool slot for up to 30 minutes
`nui/manager/manager.py:4157-4194`

```python
with _pg_conn.connection() as _lock_conn:                 # checkout from 32-slot pool
    with _lock_conn.cursor() as _lc:
        _lc.execute("SELECT pg_try_advisory_lock(%s)", ...)
    ...
    p.communicate(timeout=1800)                            # holds the conn 30 min
    ...
    finally:
        _lc2.execute("SELECT pg_advisory_unlock(%s)", ...)
```

The advisory lock (an int8 session lock) must be held by **the same connection** for the entire dump, so the conn is pinned for up to 1800 s. The pool is 32 slots; under sustained UI poll + SSE fan-out + admin handlers, a stuck dump now narrows the effective pool to 31. Worse, the per-checkout `SET statement_timeout = 60_000` from `pg_endpoints.py:74-78` will **fire on the `pg_advisory_unlock`** call and cause the unlock query to error after 60 s — at which point the contextmanager's `finally: rollback() / putconn()` returns the conn to the pool **with the advisory lock still held** (rollback does not release session-level advisory locks; only `pg_advisory_unlock` or session end does). The lock now leaks until that conn is recycled by `closeall()` or the watchdog recreates the pool.

Compounding: the `SET statement_timeout` is applied via `with conn.cursor() as _cur: _cur.execute("SET statement_timeout = …; SET lock_timeout = …")` (`pg_endpoints.py:73-79`). PG's `SET` (not `SET LOCAL`) persists for the *session* — so the 60 s ceiling is in force for the whole 30 min lock-hold. The immediate `conn.rollback()` on line 79 closes the implicit txn but does *not* reset `SET` — those are session-scope settings.

**Mitigation:**
1. Use `SET LOCAL statement_timeout` inside an explicit `BEGIN`, OR
2. Take the lock from a **dedicated raw `psycopg2.connect()`** for the dump (don't pool it), OR
3. Use a transaction-scoped advisory lock (`pg_try_advisory_xact_lock`) inside a single explicit transaction that wraps the dump — but pg_dump runs out-of-band, so option (2) is the only correct path.

The current shape will leak conns under any backup that exceeds ~60 s, which is most production dumps once the DB grows past a few hundred MB.

#### C-2 · `_refreshTokenOnce` has no timeout — a hung refresh wedges the entire SPA
`nui/manager/static/v3/data/nt_data.js:428-450`

```js
_refreshInflight = fetch("/api/v1/token/refresh", {
    method: "POST",
    credentials: "include",
}).then(...)
```

Every other `apiFetch` call now goes through an `AbortController` with a 25 s default timeout. `_refreshTokenOnce` was bypassed because the author wrote it as a separate `fetch`, not via `apiFetch`. If `/api/v1/token/refresh` hangs (manager process busy, PG pool saturated, network issue), every subsequent 401 awaits `_refreshInflight` indefinitely. Symptom: the UI silently freezes at the moment the access cookie expires, with no overlay — exactly the failure mode INT-015/016 was supposed to eliminate.

The `_refreshInflight = null` reset (line 446) is also inside the `.then(ok => {...})` of the success path; if the underlying promise never resolves, the singleton lock is never released, so calling `_refreshTokenOnce()` again returns the same forever-pending promise.

**Mitigation:** wrap the inner `fetch` with the same AbortController + 10 s timeout; on abort, reset `_refreshInflight = null` and return `false` so the caller falls back to the relogin overlay.

#### C-3 · Strategy Detail "Process" panel renders `NaN GB`/`null%` when container metrics aren't joined
`nui/manager/static/v3/components/v3_app.jsx:1151-1153`

```jsx
<div className="hl-cell">…<div className="h-v">{s.uptimeHrs}h</div></div>
<div className="hl-cell">…<div className="h-v">{(s.memMb/1024).toFixed(1)} GB</div></div>
<div className="hl-cell">…<div className="h-v">{s.cpuPct}%</div></div>
```

After INT-027 + INT-030, `s.memMb` and `s.cpuPct` can legitimately be `null` (container not in compose project, slug join missed, docker stats timeout). When `null`:

- `(null/1024).toFixed(1)` → `"NaN GB"`
- `null%` → renders as `"null%"`
- `s.uptimeHrs` → renders as `"0h"` (cosmetic-only)

The Strategies-table header at `v3_app.jsx:921-923` *does* guard with `Number.isFinite`. The Strategy Detail panel does not. `tests/test_wave4_cleanup.py::test_030_ui_renders_dash_when_null` only asserts the header path — it grep's `Number.isFinite(s.cpuPct)` once, finds the header occurrence, and passes. Test gap.

**Mitigation:** apply the same `Number.isFinite` guard at lines 1151-1153, and add a regression assertion against the StrategyConfig section (the test today is structurally insufficient).

#### C-4 · INT-027 sid → container slug derivation is brittle and falls back unsafely
`nui/manager/static/v3/data/nt_data.js:1779-1812`

```js
var slug = String(s.id || "")
  .replace(/_binance_nt$/, "")
  .replace(/_ctl_/, "-ctl-")
  .replace(/_v12_bidir/, "-v12-bidir")
  .replace(/_/g, "-");
var candidates = ["nt-v3-" + slug, "nt-v3-" + slug.replace(/^s1-/, "s1-"), "nt-v3-" + slug.split("-")[0]];
// Fallback: prefix match
if (!match) {
  var prefix = "nt-v3-" + (slug.split("-")[0] || "");
  for (var k in containerByName) {
    if (k.indexOf(prefix) === 0) { match = containerByName[k]; break; }
  }
}
```

Issues:

1. The second candidate `slug.replace(/^s1-/, "s1-")` is a no-op — likely a typo for a different normalisation that never happened.
2. The fallback prefix-match grabs the **first** container whose name starts with `nt-v3-{first-token}`. For two strategies whose ids share a first token (e.g. `s1_vd_binance_nt` and `s1_vd_v12_bidir_binance_nt`), both will iterate the same container map, and `for (var k in containerByName)` is **insertion-order in modern JS** — so both strategies match the **same** container (`nt-v3-s1-vd`), silently mis-attributing CPU/RAM of one strategy to the other.
3. The `_v12_bidir` rule is hard-coded for one strategy variant; the next operator who introduces `_v13_*` or `_quad_short` will get no metrics until they edit this regex. There is no test asserting the join coverage.
4. The whole derivation should live server-side: the manager already has the strategy YAML registry and the docker compose project label; it can return `container_name` directly in `/api/v1/strategies` or `/api/v1/portfolio.strategies`. Doing it in the browser via stringly-typed transforms is a permanent maintenance tax.

**Mitigation:** add `container_name` to the strategy registration record on the manager side and join server-side. Until then, restrict the prefix fallback to the case where exactly **one** container matches the prefix; otherwise leave `match=null` so the UI shows `—`.

#### C-5 · Pool watchdog `recreate()` invalidates checked-out conns held by other threads
`nui/manager/pg_endpoints.py:145-162`

```python
def recreate(self) -> None:
    ...
    self._pool.closeall()
    self._pool = psycopg2.pool.ThreadedConnectionPool(self._min, self._max, self._dsn)
```

`ThreadedConnectionPool.closeall()` closes **every** connection — both idle and currently checked-out. A request handler holding a conn at the moment of recreate will see its conn invalidated mid-query, raising an `InterfaceError` that propagates as HTTP 500. The 95% saturation trigger (5 ticks × 30 s = 150 s) means this fires precisely when the system is busiest and the most handlers are mid-flight.

The watchdog is a **last resort** for a permanent leak, but the implementation is too aggressive — it should:

1. Mark the pool as draining (no new checkouts), wait up to N seconds for in-flight handlers to return their conns, then close.
2. OR snapshot the leaked conns (those held > 5 min) and force-close only those, leaving healthy ones alone.

As written, recreate() will turn one leak into a thundering herd of 500s for ~30 s.

**Mitigation:** replace `closeall()` with a per-conn `putconn(close=True)` only on conns whose checkout-age exceeds the leak threshold; or add a "draining" gate around `getconn`/`putconn` using a `RLock` so the recreate happens in a quiescent window.

#### C-6 · `_PGConnManager.__init__` reads `NAUTILUS_UI_PG_POOL_MAX` at instance time, but `recreate()` re-uses `self._max`
`nui/manager/pg_endpoints.py:51-52,159`

Minor consequence of C-5: if the operator changes the env var and the watchdog later calls `recreate()`, the new pool inherits the *original* max — the env change requires a manager restart. Current tests don't cover this; the docstring claims the watchdog rebuilds the pool, but it only rebuilds it at the *original* size. Acceptable behaviour but confusing — document or move the env read into `recreate()`.

### Important (should fix in the next session — meaningful operational risk)

#### I-1 · Refresh cookie is `SameSite=Strict` — silent refresh fails for any cross-site flow including link-back
`nui/manager/manager.py:631-639`, `nui/manager/auth.py:170-174`

The `nautilus_refresh` cookie is set with `samesite="strict"`. `Strict` means the cookie is **never** sent on a top-level navigation that originated from another site (including a click from a Slack/Telegram alert link). When the operator clicks a paged-in alert link, the SPA loads, makes API calls, gets 401, calls `/api/v1/token/refresh` — the refresh cookie was *not* attached to the page-load navigation, BUT it *is* attached to the same-site fetch from the loaded SPA. So the practical impact is:

- Click alert from Telegram → SPA loads cold → first fetch returns 401 → SPA calls /token/refresh → cookie IS sent (same-origin XHR) → works.
- This is fine. The risk is: any operator workflow that bookmarks a deep link (`/?route=strategy:s11b`) and arrives via a third-party redirector will have the same flow. Still works because the cookie is path-scoped and same-site for XHR.

The genuine concern is `samesite="lax"` would be safer for CSRF protection while preserving link-clicks; the cookie is HttpOnly so it's not directly stealable, and the CSRF cookie + double-submit pattern already sit in front of state-changing requests. **Verdict:** `Strict` is overkill but not broken. Leave for now; revisit if operators report login-loop on cold-load from Telegram.

#### I-2 · `apiFetch` retry path swallows the original error object
`nui/manager/static/v3/data/nt_data.js:381-396`

When the first attempt 401s, `_refreshTokenOnce()` succeeds, and the replay also fails (network, timeout, 500), the caller's `.catch` sees the **replay error** but the trace doesn't carry the original-request context. Operator looking at the console will see a generic timeout/HTTP error and not realise it was preceded by a silent token rotation.

**Mitigation:** annotate the thrown error with `err._wasReplay = true` so the toast/log can surface "after silent refresh" — small but high-value.

#### I-3 · The 16-thread Docker stats fan-out can hammer the docker-socket-proxy
`nui/manager/manager.py:3936-3941`, `_collect_container_stats`

```python
with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
    for cid, stats in ex.map(_one, ids):
        ...
```

Every UI poll triggers a fresh ThreadPoolExecutor (no worker reuse), opens up to 16 simultaneous TCP connections to the docker-socket-proxy with a 4 s timeout each. The cache (30 s TTL) does dampen this, but the cache check is *only* hit when `cache["by_id"]` is non-empty — on cold start, the first call has no cache, so all 16 threads fire concurrently. On a host where the docker-socket-proxy is shared with other tooling (CI runners, observability, NT-V2 sibling stack), this will produce noticeable spike.

Also: `ex.map` waits for all futures to complete; if one container's stats endpoint hangs, the whole 4 s budget is consumed before returning. Better to use `as_completed` with an outer wallclock budget.

**Mitigation:** module-level singleton `ThreadPoolExecutor`; reduce `max_workers` to ~8 (median host is 4-8 strategies); use `concurrent.futures.wait(..., timeout=5.0, return_when=ALL_COMPLETED)` and accept partial results — the UI already renders `—` for missing values.

#### I-4 · INT-022 `hasReconSse` / `hasPositionsData` is "true forever" once flipped
`nui/manager/static/v3/data/nt_data.js:2073-2107`

After the first cycle that has positions, both flags become true and stay true. If a reconciliation handler later goes silent (the very condition INT-022 is supposed to expose), `s.reconcile` will still get a non-null state and the chip continues to claim CLEAN. The "awaiting" state is *only* reachable on cold-start before the first poll.

**Mitigation:** add a `lastReconReportedAt` per strategy and revert to `awaiting` when staler than ~5×reconcile interval, OR rely on the heartbeat-stale path to push a `reconcile_stale` SSE.

#### I-5 · `_seed_nui_metadata_baseline` runs on every restart but doesn't refresh `updated_at` on existing rows
`nui/manager/manager.py:482-501`

```python
db.execute(
    "INSERT INTO metadata (strategy_id, key, value, updated_at) VALUES (...) "
    "ON CONFLICT(strategy_id, key) DO NOTHING",
    (key, default, time.time()),
)
```

Behaviour is correct **for the stated goal** (don't clobber operator-set values). But the `updated_at` on a baseline row stays frozen at the timestamp of its very first insert, which can be days/weeks/months ago. Any UI that displays "last updated N min ago" for the metadata page will show the historical timestamp and surprise the operator. Today this isn't user-visible — but worth a `DO UPDATE SET updated_at = …` only if the value is unchanged, or simply accept the cosmetic surprise. **Verdict:** mostly cosmetic; flag for consideration not action.

#### I-6 · Race: `_seed_nui_metadata_baseline` runs at lifespan startup before `_pg_conn` is fully initialised, but `pg_migrate` could be invoked before either
`nui/manager/manager.py:507-525`

```python
async def lifespan(app: FastAPI):
    init_db()                                      # 1) connectivity check via get_db()
    _pg_conn = _init_pg_conn()                     # 2) pool init
    _pg_marketdata_conn = _init_pg_conn_from_env(...)
    _start_background_threads()                    # 3) bg threads
    if _pg_conn is not None:
        _start_pool_watchdog(...)                  # 4) watchdog
    _seed_nui_metadata_baseline()                  # 5) seed
    yield
```

If an operator triggers `POST /api/v1/admin/pg/migrate` (manager.py:4209) while `_seed_nui_metadata_baseline` is running on lifespan startup, both handlers compete for the metadata table. The migrate uses `db.executescript(...)` which runs DDL, and the seed uses INSERT on the same table.

In practice both use `ON CONFLICT IF NOT EXISTS`/`DO NOTHING`, so the worst case is the seed transaction blocks for up to `lock_timeout` (10 s for `strategy_user`, 5 s for `nt_trading_ops`) and bails. Because the seed is wrapped in try/except non-fatal logging, the manager still comes up. **Verdict:** acceptable.

But one nuance: `pg_migrate` cannot be invoked *before* the lifespan completes (FastAPI starts handler routing only after lifespan yields). So the actual race is bounded to operator triggering migrate immediately after first request acceptance. The window is tiny — but worth a one-line note in the seed function ("safe under concurrent migrate because ON CONFLICT/IF NOT EXISTS").

#### I-7 · Pool watchdog tick sleep happens **before** the first stats check
`nui/manager/pg_endpoints.py:184-194`

```python
def _loop():
    period_s = 30.0
    while True:
        try:
            time.sleep(period_s)              # ← 30 s before first read
            s = pg_conn.stats()
```

If the manager comes up under load (cold-start with queued requests), the watchdog won't observe any saturation for the first 30 s. The first 90 s of life are unmonitored — exactly the window where pool exhaustion from a hot-start surge is most likely. Negligible in practice given the typical traffic profile, but a warning log on first tick (`stats: in_use/max`) would help operators sanity-check the watchdog actually ran.

#### I-8 · INT-031 localStorage migration is one-shot but two open tabs race
`nui/manager/static/v3/components/v3_app.jsx:10-22`

```js
(function _ls_migrate_v2_to_v3() {
  try {
    var renames = {"v2.theme": "v3.theme", ...};
    for (var oldK in renames) {
      var newK = renames[oldK];
      if (localStorage.getItem(newK) == null) {
        var v = localStorage.getItem(oldK);
        if (v != null) localStorage.setItem(newK, v);
      }
      localStorage.removeItem(oldK);    // ← unconditional remove
    }
  } catch (_e) {}
})();
```

If two browser tabs load simultaneously:

1. Tab A reads `v2.theme = "dark"`, sets `v3.theme = "dark"`, removes `v2.theme`.
2. Between A's `setItem` and `removeItem`, Tab B reads `v3.theme` (now set) → skips set step → reads `v2.theme = ""/null` → removes (no-op).

Result is correct. But consider the inverse race:

1. Tab A reads `v3.theme == null`, reads `v2.theme = "dark"`.
2. Tab B (concurrent) reads `v3.theme == null`, reads `v2.theme = "dark"`, sets `v3.theme = "dark"`, removes `v2.theme`.
3. Tab A continues: sets `v3.theme = "dark"` (overwrites with same value, fine), removes `v2.theme` (already gone, no-op).

Still correct. **Verdict:** the IIFE is genuinely safe under this race because the operation is idempotent for matching values. No fix needed; calling it out so the next reviewer doesn't worry.

#### I-9 · Refresh endpoint never rotates the refresh cookie (intentional, but undocumented threat trade-off)
`nui/manager/manager.py:664-684`

The comment says rotation would "cause confusion if a subset of tabs used the rotated cookie". Trade-off acknowledged in code, but a stolen refresh cookie is valid for **the full 30-day TTL** unless the operator runs JWT-secret rotation manually. For a system that can place real trades, that is a long blast radius for a credential leak.

**Recommendation:** rotate the refresh cookie on every successful refresh AND emit a `Set-Cookie` clearing the old one with same path scope; cross-tab consistency is solved by the singleton `_refreshInflight` already.

#### I-10 · `apiFetch` AbortController not cleaned up on `_refreshTokenOnce` rejection
`nui/manager/static/v3/data/nt_data.js:382-396`

When `_refreshTokenOnce()` rejects (it's wired with `, function() { return false; }` so it shouldn't, but a thrown `showLoginOverlay` could), the timer for the *outer* `apiFetch` is still scheduled. Eventually it fires, calls `ctrl.abort()` on a request that already completed. Harmless but noisy in dev console. The `_clearTimer` call inside the success path of `apiFetch` (line 380) handles this for the normal path; the retry path doesn't re-clear because the original timer was already cleared. **Verdict:** clean.

#### I-11 · Per-route ErrorBoundary "Retry" doesn't reset state of crashed children
`nui/manager/static/v3/components/v3_app.jsx:2590, 2602-2620`

`_retry()` only resets the boundary's local `hasError` flag. The crashed child component re-mounts with its initial state, but if the underlying `NTStore` mutation that caused the crash hasn't been undone, the re-mounted component will crash again immediately. After two crashes the operator is stuck unless they reload the page or a fresh `fetchAllData` cycle replaces the bad data.

**Mitigation:** make Retry call `forceUpdate` *after* a small `setTimeout` so the next data tick has a chance to run; or provide a "Reset NTStore section" debug action; or document that Retry only helps when the upstream data has changed.

#### I-12 · Seed function's exception-handling makes the failure invisible to ops alerts
`nui/manager/manager.py:502-503`

```python
except Exception as exc:
    log.warning(f"[seed] nui_metadata seed failed (non-fatal): {exc}")
```

A WARNING-level log only. There's no SSE broadcast, no audit-table row, no metric counter increment. If the seed silently fails on a fresh deploy because (e.g.) the `metadata` table DDL hasn't been applied yet, the operator finds out by browsing to MetadataTab and seeing it empty — exactly the failure mode INT-017 is supposed to prevent.

**Mitigation:** on failure, write a row to `nui_audit` (`source='system', action='seed_nui_metadata_failed'`) so operators see it in the audit feed; or bump `_event_stream_metrics["seed_failures"]`.

### Minor (nice to have)

#### M-1 · Inconsistent `slug.replace(/^s1-/, "s1-")` is a typo
`nui/manager/static/v3/data/nt_data.js:1790` — the regex replaces `s1-` with `s1-`, a no-op. Likely a stub for `s1-` → `s1-vd-`. Either delete or fix.

#### M-2 · `BACKUP_ADVISORY_KEY = 8096_8096` is fine but the value is a magic number
`nui/manager/manager.py:4160` — pull into a module-level constant `_BACKUP_ADVISORY_KEY = 8096_8096` with a comment explaining why this number (port-derived).

#### M-3 · `apply_pg_cluster_config.sh` always tails non-error verification in stdout
`scripts/apply_pg_cluster_config.sh:37-43` — fine for human invocation, but if the script is ever wired into a deploy pipeline, the verification queries are unconditional even on prior errors. `set -e` covers most cases.

#### M-4 · `rotate_nui_password.sh` always restarts the manager — no `--no-restart` mode
`scripts/rotate_nui_password.sh:67-75` — for pre-staged deploys (rotate now, restart at next maintenance window) there's no escape hatch. Add `--no-restart` flag.

#### M-5 · `docs/SESSION_AND_PASSWORD.md:174` claims `/api/v1/admin/health.subsystems` does NOT expose auth state
True; but the Settings page surfaces `csrfOk`/`mfaOk` from `/api/v1/admin/session`. Docs reads as if the manager has no auth observability, which is misleading.

#### M-6 · `.env.example` does not document `NAUTILUS_UI_HTTPS`, `NAUTILUS_UI_PG_POOL_MAX`, `NAUTILUS_UI_UPNL_SSE_HZ`
Operators tuning prod will discover these by reading source. Add a "Tuning knobs" section to `.env.example`.

#### M-7 · Watchdog log message labels are inconsistent
`pg_endpoints.py:215, 230, 244` — log lines start with `[pool-watchdog]` but the saturation event uses different formats in WARN vs ERROR. Standardise to the same `key=value` shape so log-parsers can grep cleanly.

#### M-8 · Test `test_p1_wave_2_3.py::test_020_derive_code_supports_v12` line 89 has its regex escaped to match the *source string* not the runtime regex
`tests/test_p1_wave_2_3.py:89` — the assertion is `re.search(r"V\\d\+\(\?:\\.\\d\+\)\?\[A-Z\]\?", body)`. Reading this back: it matches the *literal text* `V\d+(?:\.\d+)?[A-Z]?` in the source. That's correct because we want to grep for the regex *as written in JS source*. It works but is hard to read; consider asserting via Python regex against an extracted regex string for clarity.

#### M-9 · `test_wave4_cleanup.py::test_033_no_mock_or_fake_in_jsx_code` exempts JSX comments only single-line
`tests/test_wave4_cleanup.py:151-154` — multi-line `{/* ... mock ... */}` JSX comments are not detected because the test only checks for both `{/*` and `*/}` on the same line. There aren't any today, but the test will start failing the day someone adds one.

#### M-10 · INT-029 SystemStatus tally hard-codes the subsystems array
`nui/manager/static/v3/components/v3_ext.jsx:37` — `["sqlite","pg","pg_upnl"].map(...)`. If the manager adds a new subsystem (e.g. `redis_msgbus`, `cdc_translator`), the chip will silently miss it. Consider iterating `Object.keys(adminH).filter(k => adminH[k].configured)` instead.

---

## 3 · Production readiness assessment

### Verdict: **CONDITIONAL GO** — ship to live trading after C-1, C-2, C-3 are fixed.

Breakdown:

- **C-1 (advisory lock pinning + leak)** is a slow-motion failure that turns a successful pg_dump into a silent pool degradation. Will not show up in the 5h soak window the team typically runs. *Must fix before next pg_backup is triggered against a database larger than ~200 MB.*
- **C-2 (no timeout on `_refreshTokenOnce`)** re-introduces the exact "UI freezes silently" failure mode that INT-015 was designed to eliminate, just shifted from `apiFetch` to the refresh path. *Must fix within the same wave or the win is partial.*
- **C-3 (`NaN GB` / `null%` on Strategy Detail)** is a UX regression visible the first time a strategy has no docker stats. Cosmetic but immediate. *Must fix to honour the "no honest empty state" contract INT-022/023 set up.*
- **C-4 (sid → container slug)** is acceptable to ship as-is for the current 4-strategy fleet because the operator has personally verified the join. **It will silently mis-attribute container metrics the next time a 5th strategy is added with a non-conforming naming pattern.** Move the join server-side in a follow-up; gate via a server-side mapping check before the next strategy onboarding.
- **C-5 (pool recreate kills in-flight handlers)** is a tail risk, only fires when the pool has saturated for 150 s. *Acceptable to ship; track as INT-013-FOLLOWUP-2.*

The other Important items are operational paper-cuts — they should be cleaned up in the next session but do not block. The Minor items are optional.

The wave delivers real durability: the cluster is now self-healing against idle-in-txn pile-up (the actual 2026-05-09 root cause), the UI no longer goes blank on a single endpoint failure, and the pool has 4× the headroom plus a watchdog. **None of the criticals reverse those gains** — they are correctness gaps in *new* code paths, fixable in 2-4 hours of focused work.

---

## 4 · Risk register

| ID | What could break in production | Likelihood (next 30 d) | Severity | Mitigation |
|---|---|---|---|---|
| C-1 | pg_dump leaks an advisory lock + pool slot when the per-checkout 60 s statement_timeout fires on `pg_advisory_unlock`; subsequent dumps return HTTP 409 forever until manager restart | High (any backup > 60 s) | High (silent backup outage) | Use a dedicated raw psycopg2 connection for the dump; do not pool. |
| C-2 | Hung `/api/v1/token/refresh` wedges every subsequent 401 in the SPA; UI freezes silently with no overlay | Medium (any backend stall ≥ 25 s) | High (operator can't see live state) | Wrap inner fetch with AbortController + 10 s timeout; reset `_refreshInflight` on abort. |
| C-3 | Strategy Detail panel shows `NaN GB` / `null%` for any strategy whose container join fails | High (next stats hiccup) | Low (cosmetic but operator-visible) | Add `Number.isFinite` guards at lines 1151-1153. |
| C-4 | Adding a 5th strategy with non-conforming naming silently mis-attributes container metrics to a sibling strategy | Medium (next deploy) | Medium (incorrect ops data) | Move container-name resolution to manager; return canonical name in `/api/v1/strategies`. |
| C-5 | Pool watchdog `recreate()` invalidates in-flight conns at the moment of highest load; ~30 s of HTTP 500s | Low (requires sustained 95% × 150 s) | Medium (cascade of 500s) | Drain-then-close pattern; only force-close conns whose checkout-age exceeds the leak threshold. |
| I-1 | Operator clicks Telegram alert link, lands on cold SPA, refresh cookie not attached to top-level navigation | Low | Low (one extra login) | Acceptable; `Lax` would be safer if any ops issue arises. |
| I-3 | Docker socket proxy hammered by 16-thread fan-out per UI poll; sibling tooling stalls | Low (single-host today) | Low | Singleton ThreadPoolExecutor; reduce to 8 workers. |
| I-4 | Reconcile component goes silent post-startup; chip stays "CLEAN" forever instead of flipping back to "awaiting" | Low (requires recon failure mode) | Medium (operator unaware of recon outage) | Stale-detector on `lastReconReportedAt`. |
| I-9 | Refresh cookie not rotated on use; stolen cookie valid for 30 days | Very low (no observed leak path) | High (full session takeover) | Rotate refresh cookie on every successful refresh. |
| I-11 | ErrorBoundary Retry only resets the boundary; underlying NTStore state may still crash the child | Medium (stale data) | Low (operator reloads) | Pair Retry with a delay-then-forceUpdate. |
| I-12 | Seed failure on fresh deploy invisible except in WARN log | Low (only on schema drift) | Medium (MetadataTab silently empty) | Audit-table row + counter on seed failure. |

---

## 5 · Suggested follow-ups

These were either deferred by the wave or surfaced by this review. Sort by priority for the next session.

### Already named in `docs/NUI_FIX_PLAN.md`
- **INT-013-FOLLOWUP-1** — auto-DDL hunt: marked self-resolved after `pg_terminate_backend`. Recommend keeping a 24 h watch on `pg_stat_activity` for `query LIKE '%ALTER TABLE%'`; if zero, formally close.
- **INT-018-FOLLOWUP** — wire `/reports/transfers` endpoint backend-side; the UI already has the empty-state placeholder pointing at it.

### New follow-ups raised by this review
- **INT-013-FOLLOWUP-2 — pg_dump dedicated connection** (C-1). Replace the pooled checkout with `psycopg2.connect(dsn, connect_timeout=5)` for the lock + dump duration. Add a regression test: trigger a long-running mock pg_dump (sleep 90 s) and assert pool saturation does not change.
- **INT-016-FOLLOWUP — refresh-token timeout** (C-2). Add a 10 s AbortController to `_refreshTokenOnce`. Test: unit-test a hung refresh resolves to `false` within 11 s.
- **INT-027-FOLLOWUP — server-side container-name resolution** (C-4). Manager publishes canonical container name in `/api/v1/portfolio.strategies` and `/api/v1/strategies/{sid}`. Drop the JS slug derivation entirely.
- **INT-013-FOLLOWUP-3 — graceful pool recreate** (C-5). Implement drain-with-timeout before `closeall`; raise the saturation threshold from 95% to 98% and the streak from 150 s to 300 s.
- **INT-022-FOLLOWUP — recon stale detector** (I-4). Track `lastReconReportedAt` per strategy; revert to `awaiting` after `5 × reconcile_interval`.
- **INT-016A-FOLLOWUP — refresh cookie rotation** (I-9). Rotate `nautilus_refresh` on every successful refresh; remove the "subset of tabs" rationale (the singleton in `_refreshTokenOnce` already serialises tabs).
- **INT-030-FOLLOWUP — singleton thread pool for stats** (I-3). Module-level `_STATS_EXECUTOR = ThreadPoolExecutor(max_workers=8)`; reuse across calls.
- **INT-033-FOLLOWUP — multi-line JSX comment exemption in test** (M-9). Lift the comment-detection helper from `requesting-code-review` skill or use a JSX-aware parser.
- **INT-029-FOLLOWUP — auto-discover subsystems in SystemStatus** (M-10). Iterate `Object.keys(adminH).filter(k => adminH[k].configured)` instead of hard-coding.

### Architecture-level suggestions (no urgency)
- The slug derivation in nt_data.js (C-4 / M-1) and the recon state guesswork (I-4) are both symptoms of a thin server-side data model. Consider a single `/api/v1/strategies` response that returns *everything* the UI needs to render a row: container name, last reconcile run, recent history count, etc. This collapses the `/admin/containers` join and the `_reconStatus` gymnastics into deterministic server-derived fields.
- The advisory-lock pattern in pg_dump (C-1) and the seed function (I-6) both want a "long-running ops connection" abstraction that's not part of the request-handler pool. Consider adding `_ops_pg_conn = psycopg2.connect(dsn)` at startup, kept alive for backups + migrations + seeds, separate from `_pg_conn`.

---

*End of review. Length: ~680 lines. File paths are absolute against the repo root. Every Critical and Important item names the file:line where the fix lands.*
