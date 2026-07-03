# L-2 — Concurrency / Race Conditions Audit

**Reviewer:** Concurrency lens
**Repo:** /home/neelesh/NT-V3 @ main
**Scope:** nui/manager/manager.py, pg_endpoints.py, upnl_stream.py, db.py, static/v3/data/nt_data.js, static/v3/components/v3_app.jsx, v3_ext.jsx
**Date:** 2026-05-09

---

## 1. Executive summary

Five classes of race emerged. (1) **Pool-recreate corrupts in-flight handlers**: `_PGConnManager.connection()` reads `self._pool` twice (checkout vs return); `recreate()` swaps the attribute between them, leaving the conn in *limbo* (checked out from old pool, returned to new pool — putconn raises "key not found"). (2) **SSE subscribers silently die** on a single QueueFull: the entire client queue is removed from `_sse_queues` after the first overflow; the client's generator keeps yielding keepalives forever and the browser never sees a reconnect trigger. Operator loses event stream without knowing it. (3) **Command reaper TOCTOU**: SELECT then UPDATE on `nui_commands` lets a strategy ack a command between the two — the reaper then writes a stale `pending`/`failed` audit row over a real `done` one. (4) **`_db_change_broadcaster` last-id cursor races with PG fetch_trades_since**: globals `_last_trade_id`/`_last_log_id`/`_last_equity_id` updated without lock; not catastrophic but skip-message scenarios exist on PG re-init. (5) **Frontend kill-switch state never resets**: the React useEffect on `[_tick]` sets `killArmed=true` from NTStore but has no branch to set false; after disarm via SSE the UI is permanently stuck armed.

Several other races are smaller but actionable: live-rate-limit defaultdict not locked (allows parallel-attempt slip-by, plus IP-keyed memory leak); upnl watchdog uses `last_event_ts` that's only updated for `UPNL_TICK` (false-positive reconnect when fleet has no open positions); `_apply`/SSE-handler mutations to NTStore.positions are wiped by 30 s `_applyPortfolio`; `_pg_conn.cursor()` call at line 760 is wrong (object has no .cursor()).

---

## 2. Critical findings

### C1. `_PGConnManager.connection()` — checkout/return on different pool after recreate

**Files:** `nui/manager/pg_endpoints.py:64-89`, `pg_endpoints.py:145-193`

The context manager reads `self._pool` twice:

```python
@contextmanager
def connection(self):
    conn = self._probe_or_reconnect(self._pool.getconn())   # read #1
    try:
        ...
        yield conn
    finally:
        ...
        self._pool.putconn(conn)                            # read #2
```

`recreate()` (line 174-176) does:
```python
old_pool = self._pool
new_pool = psycopg2.pool.ThreadedConnectionPool(...)
self._pool = new_pool          # atomic single attr write
...
old_pool.closeall()             # after up to 10 s drain
```

**Interleaving that triggers the bug:**
1. Handler thread H enters `connection()`. Reads `self._pool` → `old_pool`. Calls `old_pool.getconn()` → conn `C` (now in `old_pool._used`).
2. Watchdog thread W triggers `recreate()`. Sets `self._pool = new_pool`.
3. H proceeds with conn `C` happily — query runs against valid PG conn.
4. W enters drain loop; `old_pool._used` still contains `C` so `in_use != 0` → polls 0.5 s × 20 = 10 s drain timeout.
5. H finishes work. Enters `finally`. Calls `self._pool.putconn(C)` — but `self._pool` is now `new_pool`. `new_pool._used` does NOT contain `C`. psycopg2 raises `PoolError("trying to put unkeyed connection")`. The exception propagates from the context manager's `__exit__`, bubbling out of every endpoint that used `_pg_conn.connection()`.
6. Operator sees HTTP 500 with `PoolError` for every in-flight request that was hit by recreate. Worse: conn `C` stays in `old_pool._used` forever — `closeall()` (line 188) closes the underlying socket but never removes the entry, so the conn leaks file descriptors until process exit.

**Mitigation:**
```python
@contextmanager
def connection(self):
    pool = self._pool                       # capture once
    conn = self._probe_or_reconnect_in(pool, pool.getconn())
    try:
        ...
    finally:
        try:
            pool.putconn(conn)              # always return to SAME pool
        except psycopg2.pool.PoolError:
            try: conn.close()
            except Exception: pass
```

Also `_probe_or_reconnect` (line 91-119) re-reads `self._pool` for the retry path — same bug. Pass `pool` as an argument.

**Severity: CRITICAL.** Recreate is rare (95 % saturation × 5 ticks = 150 s sustained), but when it fires it's already an emergency, and bombing every in-flight request with HTTP 500 turns a slow-pool incident into a UI blackout.

---

### C2. SSE subscriber silently dropped on a single QueueFull

**File:** `nui/manager/manager.py:235-288`

`_broadcast_sse._put` (line 241-253):
```python
with _sse_lock:
    dead = []
    for q in _sse_queues:
        try:
            q.put_nowait(msg)
        except asyncio.QueueFull:
            dead.append(q)
            _sse_metrics["queue_drops_total"] += 1
    for q in dead:
        _sse_queues.remove(q)
        _sse_metrics["subscribers_dropped_total"] += 1
```

`sse_generator` (line 260):
```python
queue: asyncio.Queue = asyncio.Queue(maxsize=200)
```

**Interleaving that triggers the bug:**
1. Operator opens browser, EventSource connects, `_sse_queues.append(queue)`.
2. Operator switches to a different desktop / iconifies window. Tab is alive but the JS event-loop runs slowly (browser throttles background tabs). The queue fills up at ~upnl 1Hz × 4 strats + many quote_ticks → 200 events take ~30 s of background.
3. Next broadcast: `put_nowait` raises `QueueFull` → queue removed from `_sse_queues`.
4. Tab returns to foreground. `sse_generator` is still running (request not disconnected), still calls `await queue.get()` — succeeds, drains the 200 backlogged events. After backlog: blocks forever on `queue.get()`. Times out every 20 s, yields `: keepalive\n\n`.
5. EventSource on the client continues to receive keepalive bytes — `onerror` is NEVER fired (the connection is healthy, just empty). Operator UI sits with stale data. SSE-driven refreshes (`order_event`, `position_changed`, `kill_switch_ack`, `force_exit_ack`) never arrive. `kill_switch_ack` and `force_exit_ack` are the kind of events whose loss matters to a live trading desk.
6. The client never reconnects because `EventSource` only auto-reconnects on `onerror`.

**Mitigation:** drop OLDEST in-queue (`q.get_nowait()` then retry put), not the SUBSCRIBER. Also: forcibly close the underlying request stream when subscribing-out, e.g. set a `dead` flag the generator polls. A tighter fix: use `request.is_disconnected()` polling AND a sentinel message ("__resync__") that the client treats as a hard reconnect signal.

**Severity: CRITICAL** for live operator UX. A laptop coming out of sleep is a routine event; losing kill_switch_ack and force_exit_ack is not.

---

### C3. Command reaper TOCTOU — stale audit overwrite of `done` rows

**File:** `nui/manager/commands.py:107-194`

```python
reset_ids = [r[0] for r in db.execute(
    "SELECT id FROM nui_commands WHERE status='processing' AND lease_expires_ts < ? AND retry_count < ?",
    (now, MAX_RETRIES)).fetchall()]      # snapshot at T0
...
db.execute(
    "UPDATE nui_commands SET status='pending', ... WHERE status='processing' AND lease_expires_ts < ? AND retry_count < ?",
    (now, MAX_RETRIES))                  # T1, only updates rows STILL processing
...
if reset_ids:
    db.execute(
        f"UPDATE nui_audit_log SET result='pending', detail='reaper_reset' "
        f"WHERE command_id IN ({qmarks}) AND (result IS NULL OR result!='done')",
        reset_ids)                       # T2 — uses T0 snapshot!
```

**Interleaving:**
1. Reaper at T0 selects `reset_ids = [123, 124, 125]` (all in PROCESSING, lease expired).
2. Strategy 124 wakes up at T0+1ms, runs the command, writes `nui_commands SET status='done'` + writes `nui_audit_log SET result='done'`.
3. Reaper at T1 runs UPDATE — only 123 and 125 still match `status='processing'`; 124 skipped → reset_n = 2.
4. Reaper at T2 runs `UPDATE nui_audit_log SET result='pending', detail='reaper_reset' WHERE command_id IN (123,124,125) AND result!='done'`. The `result!='done'` predicate SAVES 124's audit row. Good.

But the failed-id path is buggy:
```python
if failed_ids:
    db.execute(
        f"UPDATE nui_audit_log SET result='failed', detail='max_retries_exceeded' "
        f"WHERE command_id IN ({qmarks})", failed_ids)   # NO `AND result!='done'` GUARD
```

**Same interleaving with `failed_ids` instead** → command 124 just completed successfully but its audit row is overwritten with `result='failed', detail='max_retries_exceeded'`. Operator sees their command "failed" in audit history despite the strategy actually executing it.

**Mitigation:** add `AND (result IS NULL OR result NOT IN ('done','complete','success'))` to the failed-ids UPDATE. Ideally do the whole reaper as a single multi-statement transaction with RETURNING — capture only the IDs the UPDATE actually touched:
```sql
WITH reset AS (
  UPDATE nui_commands SET status='pending', ... WHERE ... RETURNING id
)
UPDATE nui_audit_log SET result='pending', detail='reaper_reset'
WHERE command_id IN (SELECT id FROM reset);
```

**Severity: CRITICAL for audit integrity.** The audit log is the operator's after-the-fact source of truth on what was executed. Wrong audit rows cost more trust than the operational hiccup of a delayed retry.

---

### C4. Frontend kill-switch state never resets to false

**File:** `nui/manager/static/v3/components/v3_app.jsx:2672-2674`, `static/v3/data/nt_data.js:2364-2374`

```jsx
useEffect(()=>{
  if (window.NTStore && NTStore.manager && NTStore.manager.killSwitch) setKillArmed(true);
},[_tick]);
```

**Interleaving:**
1. Operator arms kill switch via UI → `setKillArmed(true)` (line 2689) → `NTStore.manager.killSwitch = true` (sync via SSE `kill_switch` listener line 2364-2371).
2. Operator disarms via API call (or another UI session). Backend updates `metadata.kill_switch=false`. Some channel resets `NTStore.manager.killSwitch = false`.
3. `fetchAllData` runs, bumps `_tick` → useEffect fires → condition `NTStore.manager.killSwitch` is false → **NO `setKillArmed(false)` branch** → killArmed stays `true`.
4. Topbar still renders the kill banner. Operator confused: backend says disarmed, UI says armed.

There's also no SSE event for kill-switch DISARM in `nt_data.js`: only `kill_switch` (set true) and `kill_switch_ack` (only triggers `fetchAllData`). The topbar kill banner therefore never receives the negative edge.

**Mitigation:**
```jsx
useEffect(()=>{
  const armed = !!(window.NTStore?.manager?.killSwitch);
  setKillArmed(armed);
},[_tick]);
```

**Severity: CRITICAL** (UX correctness for a high-severity control). An operator who can't trust the kill-switch indicator is one who can't trust the panel.

---

### C5. `_db_change_broadcaster` global cursor race + lost messages on PG re-init

**File:** `nui/manager/manager.py:339-389`

```python
_last_trade_id  = 0
_last_log_id    = 0
_last_equity_id = 0

def _db_change_broadcaster():
    global _last_trade_id, _last_log_id, _last_equity_id
    _initialized = False
    while True:
        try:
            with get_db() as conn:
                if not _initialized:
                    _last_trade_id  = pg_trades.max_trade_id()
                    ...
                    _initialized = True
                new_trades = pg_trades.fetch_trades_since(_last_trade_id)
                ...
        except Exception:
            _initialized = False     # ← RESET ON ANY EXCEPTION
        time.sleep(2)
```

**Interleaving:**
1. Manager starts, `_initialized = False` → `_last_trade_id = max_trade_id() = 5000`.
2. Loop runs for an hour, `_last_trade_id = 5500`.
3. PG transient hiccup at trade 5501: `fetch_trades_since(5500)` raises `OperationalError`. Outer except sets `_initialized = False`.
4. Next iteration: `_initialized = False` → `_last_trade_id = pg_trades.max_trade_id()`. If trades 5501-5510 have been written in the meantime → `_last_trade_id = 5510`. Trades 5501-5510 are NEVER re-broadcast as SSE `trade_update` events — clients silently miss them.
5. Reverse: if PG was unreachable so `max_trade_id()` raises again → `_initialized` stays False, `_last_trade_id` stays 5500. After PG recovers, the next loop body broadcasts 5501-onwards correctly.

The bug is that ANY exception flips `_initialized = False`, including transient ones AFTER the cursor was already bumped. There is no test for "did the previous tick complete successfully past the broadcast loop?".

**Plus**: `_last_trade_id`, `_last_log_id`, `_last_equity_id` are read+modified without a lock, and a separate handler that calls `pg_trades.max_trade_id()` for, say, an admin endpoint cannot affect them — but the broadcaster reads its own state inconsistently on the lost-init path.

**Mitigation:** only reset `_initialized = False` if the FAILURE was during the init read; preserve the cursor through transient `fetch_trades_since` errors.

**Severity: CRITICAL for SSE-driven UI consistency.** A trade update that never fires means the UI's positions panel does not refresh until the next 30 s fetchAllData tick — a 30 s blind window during which the operator may act on stale state.

---

## 3. Important findings

### I1. `_pg_conn.cursor()` call on the wrapper object — endpoint always 500s

**File:** `nui/manager/manager.py:760`

```python
@app.get("/api/v1/debug/msgbus")
def debug_msgbus():
    ...
    if _pg_conn is None: ...
    try:
        with _pg_conn.cursor() as cur:        # _pg_conn is _PGConnManager — has no .cursor()
            cur.execute(...)
```

`_pg_conn` is a `_PGConnManager` (pg_endpoints.py:33). The class exposes `.connection()` (context manager) and `.close()`, NOT `.cursor()`. Same bug previously documented in `_reap_stale_pg_commands` (manager.py:392-401 docstring); fixed there but not here. Endpoint always raises `AttributeError` and returns 500.

Same bug at `pg_endpoints.py:436` and `pg_endpoints.py:489` — `_fetch_realized_pnl_30d` and `_fetch_realized_pnl_today` accept a `pg_conn` parameter and call `pg_conn.cursor(cursor_factory=...)`. **If callers pass the `_PGConnManager` instance instead of a checked-out conn, every realized-PnL query crashes with AttributeError.** Audit the call sites.

**Severity: IMPORTANT.** Easy fix; depends on whether anyone hits `/debug/msgbus` (gated on NAUTILUS_DEBUG=1).

---

### I2. `_upnl_subscriber_watchdog` false-positive reconnect when fleet has no open positions

**File:** `nui/manager/upnl_stream.py:149-205, 318-319`

Subscriber updates `_upnl_pg_state["last_event_ts"]` ONLY for `UPNL_TICK` payloads (line 318-319). The watchdog (line 178) flags `connected AND silent for > threshold_s (120 s)` as stale. Other event types (QUOTE_TICK, ORDER_EVENT, position changes, etc.) flowing through the same conn DO NOT advance `last_event_ts`.

**Interleaving:**
1. All 4 strategies are flat (e.g. weekend close, or a market regime that has them all in `pause_entries`).
2. No strategy publishes UPNL_TICK because there are no open positions (verify in strategies — the publisher is gated on open positions).
3. Other events (heartbeat, quote_tick, account_state) continue. PG conn is healthy.
4. After 120 s, `now - last_event_ts > 120` → watchdog sets `_upnl_force_reconnect`.
5. Subscriber reconnects (drops conn, re-LISTENs). Brief loss of in-flight events during reconnect (~50-200 ms).
6. Repeats every 30 s (the watchdog tick period after the threshold has been crossed).

**Mitigation:** track last_event_ts for ALL events received (move the update outside the UPNL_TICK branch — line 318 should run for every successfully-parsed event), or add a heartbeat NOTIFY from PG side every 60 s.

**Severity: IMPORTANT.** Low impact when fleet is busy; adds reconnect storm during quiet periods, increasing the chance of missing edge events during the reconnect window.

---

### I3. Concurrent `force_exit` for the same trade → duplicate CLOSE_POSITION commands

**File:** `nui/manager/manager.py:1239-1357`, `manager.py:2257-2415`

No idempotency on `(strategy_id, action, payload.tradeid)`. Two operator clicks (or one click + one auto-retry) within ~50 ms each insert a fresh row in `commands` and `nui_commands`.

**Interleaving:**
1. Operator A, Operator B in two browser tabs both click "force exit AAVEUSDT" at T0.
2. Tab A request: handler thread runs `submit_command` → INSERT commands row id=901 → INSERT nui_commands → commit. Returns 200.
3. Tab B request running in parallel: same. Inserts id=902.
4. Strategy bridge polls commands → picks up 901 (ack) → places MARKET sell (full position) → fills → position closed → commits 901 done.
5. Strategy picks up 902. Position is now flat. Strategy logic: depending on the close-position handler, may either no-op (good) or attempt a second MARKET sell of the original quantity (BAD — opens an opposite-direction short). Audit `force_exit` handler in strategies for this guard.

**Mitigation:** at the manager, before INSERT, check for an existing PENDING/PROCESSING command with same (strategy_id, action, payload.tradeid) inserted within last N seconds. Or: rely on the strategy-side guard (must verify it exists).

**Severity: IMPORTANT.** Race window is small per click but trivially reproducible by automation or operator panic-double-click.

---

### I4. NTStore.positions live-update wiped by 30 s `_applyPortfolio` tick

**File:** `nui/manager/static/v3/data/nt_data.js:1490-1527`, `nt_data.js:2257-2305`

SSE upnl_tick handler mutates `existing.ltp`, `existing.pnl`, `existing.pnlPct` **on the SAME object** that's in NTStore.positions. fetchAllData on a 30 s timer calls `_applyPortfolio` which calls `_transformPositions` which builds a **fresh array** of fresh objects from `/portfolio` response and assigns `window.NTStore.positions = positions`. The previously-mutated objects are orphaned.

**Interleaving:**
1. Initial fetch: NTStore.positions = [{sym:"AAVE",ltp:42.10,pnl:0,...}].
2. SSE upnl_tick at T+5 s: mutates that object's `pnl` to 12.34.
3. Periodic fetchAllData fires at T+30 s. Backend `/portfolio` returns positions but with `pnl=0` (because `_transformPositions` zeros it from server data — verify).
4. `_applyPortfolio` replaces the array. New object: ltp=42.10, pnl=0. UI flashes pnl=$0 momentarily until next upnl_tick (~1 s).

This is the same class of bug fixed for top-level KPIs in `_applyPortfolio` (lines 1494-1515 — preservedKeys merge for the strategies array). Positions array got NO equivalent merge.

**Mitigation:** apply the same prev-by-id merge for positions, preserving `ltp`, `pnl`, `pnlPct` if the new row has 0/null and the prev row had a value.

**Severity: IMPORTANT for UX clarity.** Operators report "pnl flickers to zero every 30 s".

---

### I5. SSE `_sse_lock` serializes ALL broadcasts — throughput cap

**File:** `nui/manager/manager.py:235-253`

`_put` holds `_sse_lock` for the entire iteration over `_sse_queues`. With N subscribers, every broadcast is O(N) under a single mutex. With N=50 and broadcast rate ~100 evt/s (4 strats × upnl + quote_ticks fanned out), that's 5000 lock-protected `put_nowait` calls/sec on the asyncio loop thread.

**Interleaving:** all `_broadcast_sse` calls schedule `_put` via `call_soon_threadsafe`, queueing them on the loop. They serialize. Compounded with the loop already handling SSE `yield` for each subscriber's generator, the loop becomes the bottleneck under realistic burst load (e.g. 50 quote ticks fanning to 50 clients = 2500 puts in one loop tick).

**Mitigation:** use per-queue lock (or no lock — asyncio.Queue is loop-safe inside the loop), and a separate snapshot copy when iterating.

**Severity: IMPORTANT.** May bite during incident-spike events (kill_switch storm broadcasting to many SSE clients).

---

### I6. `_login_attempts` defaultdict not locked + IP-keyed memory leak

**File:** `nui/manager/auth.py:78-93`

```python
_login_attempts: dict[str, list[float]] = defaultdict(list)
def _check_login_rate_limit(ip: str):
    now = time.time()
    attempts = _login_attempts[ip]
    _login_attempts[ip] = [t for t in attempts if now - t < _LOGIN_WINDOW]
    if len(_login_attempts[ip]) >= _LOGIN_MAX_ATTEMPTS: ...
    _login_attempts[ip].append(now)
```

**Interleaving:**
1. Threads A and B both call `_check_login_rate_limit("1.2.3.4")` at the same moment, IP currently has 4 attempts.
2. A reads `_login_attempts[ip]` = list of 4.
3. B reads `_login_attempts[ip]` = list of 4 (or A's filtered list if A already wrote line 86 — depends on GIL switch).
4. A filters → 4. Checks `len < 5` → True. Appends → 5.
5. B filters → 4 or 5 depending on GIL. Checks `len < 5` → may be True. Appends → 5 or 6.

Net: rate limit overshoots by at most one per concurrent burst. Not catastrophic for security but the limit isn't crisp.

**Memory leak:** `_login_attempts` keys grow with every unique source IP. A network scanner targeting `/api/v1/token/login` from 100k IPs allocates 100k empty lists. Eventually OOMs the manager. There is no eviction.

**Mitigation:** wrap in a `threading.Lock`; periodically prune keys with empty lists.

**Severity: IMPORTANT** (rate limit) / **MINOR** (memory; mitigated if behind a load balancer).

---

### I7. Two-tab refresh-token race accepted by backend without revocation

**File:** `nui/manager/manager.py:659-709`, `auth.py:142-158`

The refresh endpoint mints a new access AND a new refresh token, sets both as cookies. Backend has NO jti tracking, NO refresh-token revocation list — `verify_token` only checks signature and expiry.

**Interleaving:**
1. Tab A and Tab B share cookie jar. Both have refresh_cookie R0 (still valid).
2. Tab A's apiFetch hits 401 → fires refresh with R0 → server returns A1, R1, sets cookie R1.
3. **Within ~50 ms**, Tab B's apiFetch (started before R1 arrived) also hits 401 → calls `_refreshTokenOnce` (its own per-tab singleton — DIFFERENT from Tab A's). Browser sends current cookie which is *still R0* if R1's set-cookie hasn't been processed by the browser yet. Server validates R0 (still valid, not revoked) → returns A2, R2, sets cookie R2.
4. Net: tabs end up with whichever cookie was set last. Both A1 and A2 are valid until natural expiry (~15 min). R0, R1, R2 are all server-side valid until exp.

The frontend mitigation (line 433-466) uses `_refreshInflight` — but per tab, not per browser. `localStorage` could share a refresh lock cross-tab but isn't used here.

**Real-world risk:** if R0 leaked (e.g. accidentally pasted into a shared chat), it remains valid for 30 days even after the user does a "rotate refresh" by hitting refresh in their browser, because nothing on the server INVALIDATES R0.

**Mitigation:** track the latest issued jti per user in a small in-memory or PG store. On refresh, accept only tokens whose jti matches the latest. Rotation invalidates the prior. This also makes cross-tab consistency explicit.

**Severity: IMPORTANT (security)** / **MINOR (concurrency).**

---

### I8. `_check_login_rate_limit` raises BEFORE recording the attempt

**File:** `nui/manager/auth.py:82-93`

Ordering: filter → if over limit → raise; ELSE append. So a 6th-in-burst attempt RAISES but DOES NOT COUNT toward the limit window. Fine. But: the function also raises 429 without recording, which means an attacker can spam `/login` at high rate without growing the list (same effect every time). The list never gets larger than `_LOGIN_MAX_ATTEMPTS`. So I6's memory leak is per UNIQUE IP, not per attempt. Tens of thousands of unique IPs are still possible.

(This is a secondary observation, severity already counted in I6.)

---

## 4. Minor findings

### M1. `_upnl_force_reconnect.is_set()` then `clear()` race (1 line apart)

**File:** `nui/manager/upnl_stream.py:263-265`

If watchdog calls `set()` between the subscriber's `is_set()` (returns True) and `clear()`, the second set is "eaten" — but the subscriber is going to reconnect anyway, so the subsequent reconnect cycle will see `is_set() = False` and won't extra-reconnect. **No bug.** Documented for the audit record.

---

### M2. `_start_background_threads()` — no idempotency guard

**File:** `nui/manager/manager.py:427-455`

If lifespan ever fires twice (uvicorn `--reload` in dev, or future code path), we'd get 2 of every background thread. Not currently triggered in production (single-worker uvicorn). Add a one-shot guard `if _bg_started: return` for safety.

---

### M3. Subscriber re-attempts Connect during `_upnl_force_reconnect.set()` window

**File:** `nui/manager/upnl_stream.py:243-265`

The watchdog might `set()` while the subscriber is in the outer `psycopg2.connect(dsn, connect_timeout=5)`. The `is_set()` check is only inside the inner LISTEN loop. So a watchdog signal during reconnect waits up to 5 s for connect_timeout to elapse, then upon entering the inner loop the flag is honoured immediately and we reconnect AGAIN. Net effect: an extra reconnect attempt. Acceptable.

---

### M4. ErrorBoundary potential recursion via NTStore.alerts.unshift

**File:** `nui/manager/static/v3/components/v3_app.jsx:2592-2642`

```js
componentDidCatch(error, info){
  ...
  NTStore.alerts.unshift({...});
  if (window.NTBus && typeof NTBus.forceUpdate === "function") NTBus.forceUpdate();
}
```

If a child component crashed because `NTStore.alerts` was malformed, the boundary unshifts a new alert and forces re-render. The next render mounts the *fallback* (not the crashed child), so the malformed alert isn't actually re-read. **No recursion.** But: NTStore.alerts grows by one entry per crash. Bounded by user retry frequency — acceptable.

---

### M5. ErrorBoundary `clipboard.writeText` async ignores rejection

**File:** `nui/manager/static/v3/components/v3_app.jsx:2617-2620`

```js
navigator.clipboard.writeText(txt);
this.setState({ copied:true });
```

If the clipboard write rejects (permissions, document not focused), `copied:true` is set anyway. Cosmetic — the user sees "Copied" but nothing is in their clipboard. Wrap in `.then(...).catch(...)`.

---

### M6. `setTimeout(..., 100)` for anchor cleanup

**File:** `nui/manager/static/v3/data/nt_data.js:1415, 1476`

```js
setTimeout(function () { a.remove(); }, 100);
```

If the user logs out (UI re-mounts) within 100 ms, the timer fires after unmount and tries to `remove()` the anchor that was already cleaned up by the new render. `Element.remove()` on a detached element is a no-op. Safe.

But: `URL.revokeObjectURL(url)` in line 1476 — if the browser hasn't started the download yet (slow tab) and the URL is revoked, the download fails. 100 ms is usually enough but flaky on overloaded systems.

---

### M7. `useMemo([failedEntries])` after in-place backend mutations

**File:** `nui/manager/static/v3/components/v3_app.jsx:550-567`, `nt_data.js:1428`

```js
const failedEntries = NTStore.failedEntries || [];
const dedupedFailedEntries = useMemo(() => {...}, [failedEntries]);
```

`refreshFailedEntries` (line 1428) ASSIGNS a NEW ARRAY: `window.NTStore.failedEntries = d.entries.filter(...)`. So `failedEntries` gets a new identity each refresh → useMemo invalidates → recomputes. **Correct.**

But: if any code path pushes/splices in place into `NTStore.failedEntries`, the memo would NOT re-run. None spotted in the codebase. Documented for hygiene.

---

### M8. `_pg_conn.connection()` retry on probe failure can leak conn during recreate

**File:** `nui/manager/pg_endpoints.py:91-119`

```python
def _probe_or_reconnect(self, conn):
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1")
        ...
        return conn
    except Exception:
        try:
            self._pool.putconn(conn, close=True)   # could be NEW pool
        except Exception:
            pass
        return self._pool.getconn()                # might be new pool
```

Same pool-swap window as C1 but for the probe path. The `try/except` swallows the PoolError so it's not user-visible, but the conn from the OLD pool is still leaked to old_pool._used. Same fix: pass `pool` parameter explicitly.

---

## 5. Cleared concerns

### Cleared 1. Pool advisory-lock + dedicated backup conn race

**File:** `nui/manager/manager.py:4151-4296`

Two operators triggering `pg_backup` simultaneously: PG `pg_try_advisory_lock` is atomic at the cluster level. Second caller's `pg_try_advisory_lock` returns false → 409. The dedicated conn is opened per-request, so no pool starvation. `finally: _backup_conn.close()` runs idempotently (conn.close() on already-closed conn is a no-op). **No race.**

If the connect itself hangs (DSN unreachable): `connect_timeout=5` caps the wait. Endpoint returns 503. No lock taken. **No race.**

---

### Cleared 2. `_upnl_buffer` lock discipline

**File:** `nui/manager/upnl_stream.py:313-317, 351-378`

Subscriber takes `_upnl_buffer_lock` when writing. Flusher takes it, snapshots `dict(_upnl_buffer)`, clears. Inside the lock both reads and writes are serialized. Snapshot is shallow but each entry is a fresh dict written by the subscriber, so no concurrent in-place mutation. **No race.**

---

### Cleared 3. `_seed_nui_metadata_baseline` vs concurrent UPSERTs from strategies

**File:** `nui/manager/manager.py:468-516`

Seed uses `ON CONFLICT (strategy_id, key) DO NOTHING` with `strategy_id='__system__'`. Strategies write their own rows under their own strategy_id. The (strategy_id, key) unique constraint serializes any race. **No corruption.**

---

### Cleared 4. `_pg_conn` global initialisation order

**File:** `nui/manager/manager.py:200, 519-538`

`_pg_conn = None` at module load. FastAPI guarantees lifespan completes before serving requests (starlette source verified by docs). All endpoints check `if _pg_conn is None: raise 503`. Background threads are started inside lifespan AFTER `_pg_conn` is set. **No race in startup ordering.**

---

### Cleared 5. SSE `_sse_queues.remove(queue)` on disconnect after already-removed

**File:** `nui/manager/manager.py:286-288`

Generator `finally` guards with `if queue in _sse_queues`. So a previously-evicted (QueueFull) queue won't double-remove. **No race.** (But the eviction itself is the C2 bug.)

---

### Cleared 6. `_db_change_broadcaster` dual writers on globals

The globals are only written by `_db_change_broadcaster` itself; no other thread updates them. Read by handlers? Not found. The globals are loop-local. (The C5 bug is about init-on-error, not dual writers.)

---

### Cleared 7. Watchdog double-spawn prevention via init order

`_start_pool_watchdog` (manager.py:533) is called once in lifespan, after `_start_background_threads` already started subs/flush/upnl-watchdog. Single-spawn. (M2 documents the missing idempotency guard if future code introduces a re-entry.)

---

### Cleared 8. `_refreshTokenOnce` per-tab singleton correctness

**File:** `nui/manager/static/v3/data/nt_data.js:436-467`

The 10 s AbortController + always-release `settle` (line 444) is correct: settle clears the timer AND nulls `_refreshInflight` regardless of success/failure. A hung fetch can no longer wedge the singleton. **No race.**

---

### Cleared 9. `verify_token` signature comparison uses `hmac.compare_digest`

**File:** `nui/manager/auth.py:149`

Constant-time. Login `compare_digest` (manager.py:605). **No timing race.**

---

### Cleared 10. `_pg_conn.cursor()` call at line 760 — already a known bug, not a race

That's a bug independent of concurrency. Listed under Important findings (I1) for visibility but not technically a race condition.

---

## Appendix: file:line index of all findings

| ID | Severity | File | Line(s) |
|----|----------|------|---------|
| C1 | CRITICAL | nui/manager/pg_endpoints.py | 64-89, 145-193 |
| C2 | CRITICAL | nui/manager/manager.py | 235-288 |
| C3 | CRITICAL | nui/manager/commands.py | 107-194 |
| C4 | CRITICAL | nui/manager/static/v3/components/v3_app.jsx | 2672-2674 |
| C5 | CRITICAL | nui/manager/manager.py | 339-389 |
| I1 | IMPORTANT | nui/manager/manager.py, pg_endpoints.py | 760, 436, 489 |
| I2 | IMPORTANT | nui/manager/upnl_stream.py | 149-205, 318-319 |
| I3 | IMPORTANT | nui/manager/manager.py | 1239-1357, 2257-2415 |
| I4 | IMPORTANT | nui/manager/static/v3/data/nt_data.js | 1490-1527, 2257-2305 |
| I5 | IMPORTANT | nui/manager/manager.py | 235-253 |
| I6 | IMPORTANT | nui/manager/auth.py | 78-93 |
| I7 | IMPORTANT | nui/manager/manager.py | 659-709 |
| I8 | NOTE     | nui/manager/auth.py | 82-93 |
| M1-M8 | MINOR | various | see above |

---
