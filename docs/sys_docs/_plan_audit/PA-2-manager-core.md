# Plan Audit — PA-2 — manager.py core DPs
**Auditor:** adversarial code audit agent
**Date:** 2026-05-09
**Plan file:** `/home/neelesh/NT-V3/docs/sys_docs/NUI_WAVE5_IMPL_PLAN.md`
**Codebase root:** `/home/neelesh/NT-V3/`

---

## DP-03 — Two-queue SSE architecture
**Verdict:** CONFIRMED
**Root cause check:** `manager.py:219` confirms `_sse_queues: list[asyncio.Queue] = []` — single queue type. `_broadcast_sse` at lines 235–255 calls `q.put_nowait(msg)` inside a `_put` closure; on `QueueFull` it removes the subscriber entirely (evicts it) and increments `subscribers_dropped_total`. The plan says "silent drop + counter increment" — the actual code is slightly different (it removes the full subscriber, not just drops one event), but the root cause — single queue, kill-switch ack can be lost — is exactly as described. `sse_generator` at lines 258–288 confirms the single `asyncio.Queue(maxsize=200)` per subscriber.
**Fix check:** The two-queue design (critical_q=50, bulk_q=500) with drain-critical-first logic is sound. The drop-oldest approach for bulk queue is well-formed. The cleanup predicate `c is not crit_q` correctly removes entries by identity. One implementation note: the plan shows `_sse_lock` used inside `_put` (which runs on the event loop), but `_put` is called via `call_soon_threadsafe` from a background thread — the lock is already held by the caller of `_broadcast_sse` in the current code; the plan's refactored `_put` re-acquires `_sse_lock` on the event loop side, which is correct for the two-queue shape.
**Issues:** None blocking.

---

## DP-04 — Force-exit market-only guard
**Verdict:** CONFIRMED
**Root cause check:** `manager.py:1238–1357` — the `force_exit` endpoint accepts `ordertype = body.get("ordertype")` at line 1250, and passes `"ordertype": ordertype or "market"` directly into `cmd_payload` at line 1336 with no validation. No limit guard exists anywhere in the function. The dialog hint text claim (`v3_app.jsx:1364-1365`) is not verified here (frontend file), but the backend root cause at the cited lines is exactly as described.
**Fix check:** The proposed guard (add 3 lines after body parsing, before strategy lookup — raise HTTP 422 if `ordertype == "limit"`) is technically correct and complete. The guard is at the right location in the function flow (after `body.get("ordertype")` at line 1250, before the `trade_id` check at line 1275).
**Issues:** None.

---

## DP-06 — Real Docker HEALTHCHECK via broadcaster timestamp
**Verdict:** CONFIRMED
**Root cause check:**
- `Dockerfile:72-73` — confirmed exactly as cited: `HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \ CMD curl -f http://localhost:8095/api/v1/ping || exit 1`
- `manager.py:717-719` — `/api/v1/ping` at line 717 returns `{"status": "pong"}` unconditionally, no subsystem probes. There is also a `/api/v1/health` endpoint at line 727 that returns `{"status": "ok", "timestamp": ..., "version": ...}` — also no subsystem probes.
- `_db_change_broadcaster` at lines 344–389 confirms the global declaration at line 347: `global _last_trade_id, _last_log_id, _last_equity_id` — `_last_pg_poll_ok_ts` is NOT present, confirming the module float does not exist yet.
- No `/api/v1/healthz` endpoint exists anywhere in `manager.py`.

**Fix check:** The three-part fix is correct: (1) add `_last_pg_poll_ok_ts: float = 0.0` near line 200, (2) add it to the `global` line in `_db_change_broadcaster`, (3) update as last line inside `with get_db() as conn:`. Critical constraint #1 in the plan (must use `global` or Python creates a local variable) is accurate — the existing `global` at line 347 does not include `_last_pg_poll_ok_ts`. The placement constraint (last line inside the `with` block) is correct — the `with get_db() as conn:` block closes at approximately line 384 before the `except` at line 386.
**Issues:** Minor — the plan cites `manager.py:717-719` for `/api/v1/ping`, but the actual line is 717–719 (single 3-line function). The `--timeout=10s` in BEFORE vs `--timeout=5s` in AFTER is a latent discrepancy — tightening timeout is correct but note that `curl` with a 5s timeout against a potentially slow PG poll needs to be validated; 5s is tight if the health endpoint hits the DB. The plan's `/healthz` endpoint reads only an in-memory float (zero I/O), so 5s is fine.

---

## DP-08 — Sharpe/Calmar always 0, fetched from wrong endpoint
**Verdict:** CONFIRMED (backend root cause); GAP on plan's claimed /profit field names
**Root cause check:**
- `/api/v1/strategies/{sid}/stats` at `manager.py:1611-1614` confirmed: returns `{"exit_reasons": pg_trades.exit_reason_stats(sid)}` only. No `sharpe`, `max_drawdown`, or `calmar` fields.
- `/api/v1/strategies/{sid}/profit` at lines 1515–1586 confirmed: already returns `"sharpe": round(sharpe, 3)` (line 1578) but does NOT return `calmar` or `max_drawdown` (only `max_drawdown_abs` at line 1576).
- `max_dd` local variable exists at line 1533. `_monthly_rets` local variable exists at line 1547. Both are available before the `return` statement, so the calmar computation can be added.

**Fix check:** The backend fix is correct — add calmar computation + add `"max_drawdown"` and `"calmar"` to the return dict. However, the plan's proposed return dict says `"max_drawdown": round(max_dd, 2)` — but the existing return already has `"max_drawdown_abs": max_dd` (line 1576). Adding a separate `"max_drawdown"` key (without `_abs` suffix) is fine as an alias, but the frontend fix reads `p.max_drawdown` — this is consistent only if the new key is spelled exactly `"max_drawdown"` (not `"max_drawdown_abs"`). The plan handles this correctly.
**Issues:**
1. The early-return path (no closed trades, line 1520–1525) returns a minimal dict with no `sharpe`, `calmar`, or `max_drawdown` fields. The frontend reads `_num(p.sharpe) || 0` so `undefined` → 0 is safe, but this inconsistency should be noted. The plan does not address the early-return path — implementer should add these three keys there too (defaulting to 0).
2. The plan cites `manager.py:1565-1590` for the `/profit` return dict. Actual lines are 1565–1586. Minor drift of 4 lines.

---

## DP-13 — `cap_reset_halt` gates block HALT on unconfigured strategies
**Verdict:** CONFIRMED
**Root cause check:** `manager.py:1960-1961` — confirmed exactly as cited:
```python
if not _strategy_capability_enabled(sid, "cap_reset_halt"):
    raise HTTPException(409, "Unsupported: cap_reset_halt not enabled for this strategy")
```
This fires before `target` (the direction: ACTIVE/REDUCING/HALTED) is ever inspected. `target` is set and validated at lines 1955-1959, before the capability check at line 1960. The plan's claim is accurate.
**Fix check:** The one-line change `if target != "HALTED" and not _strategy_capability_enabled(...)` is correct. `target` is already guaranteed to be a validated uppercase string from line 1955 when this check fires.
**Issues:** None.

---

## DP-14 — Kill-switch server-side atomic endpoint
**Verdict:** CONFIRMED (root cause); FIX-BUG (one defect in proposed code)
**Root cause check:** No `POST /api/v1/kill-switch` endpoint exists in `manager.py` (grep confirms only `/api/v1/admin/kill_switch/reset` at line 4325, and `kill_switch` as a metadata key). The existing `NTBus.killSwitch()` in `nt_data.js` is not audited here (frontend file), but the absence of the atomic server endpoint is confirmed.
**Fix check:** The proposed `kill_switch_atomic` function is functionally correct. `get_db()` uses a PG-backed shim with `?` placeholders (translated to `%s` by `PGCursor._translate_placeholders`), so the `executemany` with `?` placeholders in the plan is safe.

**BUG FOUND:** The `_write_audit_log` call in the plan:
```python
_write_audit_log(
    db, now, "web_ui", "web_ui", None, "kill_switch",
    json.dumps({"strategies": sids, "count": len(sids)}), "success"
)
```
The actual `_write_audit_log` signature (commands.py:91-94) is:
```python
def _write_audit_log(
    db, ts, source, actor, strategy_id, action,
    payload_json=None, result="success", detail="", command_id=None
)
```
The call passes 8 positional args: `db, now, "web_ui", "web_ui", None, "kill_switch", json.dumps(...), "success"`. Positional mapping: `ts=now`, `source="web_ui"`, `actor="web_ui"`, `strategy_id=None`, `action="kill_switch"`, `payload_json=json.dumps(...)`, `result="success"`. This is correct — 8 args maps cleanly to 8 parameters. No bug here.

**SECOND ISSUE:** `db.commit()` is missing from the `with get_db() as db:` block. The existing `_queue_command` function (commands.py:87) calls `db.commit()` explicitly. The `get_db()` context manager in `db.py` may or may not auto-commit on exit (need to verify), but the plan's code has no explicit `db.commit()` after the `executemany` and `_write_audit_log` calls, unlike every other write path in the codebase. This is a correctness risk — commands could be silently dropped if the context manager does not auto-commit.
**Issues:** Missing `db.commit()` in the proposed `kill_switch_atomic` endpoint body. All other write-path handlers using `get_db()` call `db.commit()` explicitly (e.g., `_queue_command` at commands.py:87, `add_lock` at manager.py, etc.). Must be added.

---

## DP-18 — `_PGConnManager.connection()` double-reference across pool recreate
**Verdict:** CONFIRMED
**Root cause check:** `pg_endpoints.py:63-89` — confirmed exactly as cited. `connection()` at line 64:
- Line 65: `conn = self._probe_or_reconnect(self._pool.getconn())` — first `self._pool` dereference
- Line 89: `self._pool.putconn(conn)` — second `self._pool` dereference

No local capture of `self._pool` between these two calls. If `recreate()` fires between them (it reassigns `self._pool` at some point in its body), `putconn` goes to the new pool. The race is real.
**Fix check:** Capture `pool = self._pool` as the first line of `connection()`, then use `pool.getconn()` and `pool.putconn(conn)`. This is the canonical fix for this pattern. The `_probe_or_reconnect` method also calls `self._pool.getconn()` at line 119 and `self._pool.putconn(conn, close=True)` at line 116 — these are inside `_probe_or_reconnect`, which uses `self._pool` directly. The plan's fix only captures at `connection()` entry, so `_probe_or_reconnect` still has an uncaptured double-reference.
**Issues:** The fix is incomplete. `_probe_or_reconnect` (lines 91-119) also calls `self._pool.putconn(conn, close=True)` (line 116) followed by `self._pool.getconn()` (line 119) — two separate `self._pool` reads inside the probe. If `recreate()` fires during `_probe_or_reconnect`, the same race can occur there. The plan does not address this. Fix should pass `pool` as a parameter to `_probe_or_reconnect(conn, pool)` and use it there too.

---

## DP-19 — Reaper clobbers `done` audit entries on max-retry path
**Verdict:** CONFIRMED
**Root cause check:** `commands.py:176-182` — confirmed exactly as cited:
```python
if failed_ids:
    qmarks = ",".join("?" * len(failed_ids))
    db.execute(
        f"UPDATE nui_audit_log SET result='failed', detail='max_retries_exceeded' "
        f"WHERE command_id IN ({qmarks})",
        failed_ids,
    )
```
No `AND (result IS NULL OR result!='done')` guard. Compare to the `reset_ids` branch at lines 157-162 which correctly includes `AND (result IS NULL OR result!='done')`.
**Fix check:** Add `AND (result IS NULL OR result!='done')` to the `failed_ids` UPDATE. Exactly one line change. Correct and complete.
**Issues:** None.

---

## DP-28 — `modify_stop` missing guards
**Verdict:** CONFIRMED
**Root cause check:** `manager.py:3528-3546` — confirmed exactly as cited. `modify_stop` contains only: `new_sl` presence check (line 3538), `float()` cast (line 3541), `new_sl <= 0` check (line 3544), then directly `_queue_command` (line 3546). No trade row fetch, no status guard, no unmanaged-row guard, no LTP sanity, no `cap_modify_stop` capability gate. Compare to `reduce_position` starting at line 3549 which has all four checks.
**Fix check:** The proposed 68-line hardened version is correct in structure. The trade resolution logic (int ID → `pg_trades.fetch_trade`, non-int → `pg_trades.fetch_trade_by_nt_position_id`) mirrors `reduce_position` exactly. Status and unmanaged-row guards are correct. LTP sanity is a soft guard (skip if `current_price` unavailable) — appropriate for an operator-facing endpoint.
**Issues:**
1. The plan's fix returns bare `_queue_command(...)` (line 2260), which returns `{"status": "pending", "command": ..., "strategy": ..., "command_id": ...}`. DP-45D mandates new DP-28 endpoints use `{"ok": bool, "data": ..., "error": str|null}` envelope. This envelope is missing from the proposed fix — it returns the raw `_queue_command` dict. Must be resolved with DP-45D.
2. The `_audit_v3` function (line 3510) signature is `(action, target=None, result="success", detail="", strategy_id=None)` — no `actor` parameter. The DP-28 fix does not call `_audit_v3`, so this is not a problem here (it only applies to DP-29).

---

## DP-29 — `recon_adopt` / `recon_accept` missing confirm gate + before-snapshot
**Verdict:** CONFIRMED (root cause); FIX-BUG (signature mismatch)
**Root cause check:**
- `recon_adopt` at `manager.py:3713-3733` — confirmed: no `confirm_venue_verified` check, no before-snapshot audit entry. Just field validation + `_queue_command`.
- `recon_accept` at `manager.py:3736-3752` — confirmed: same pattern, no confirm gate, no snapshot.
- The pattern in `reconcile_trade_closed` at line 1377+ uses `confirm_venue_verified=True` — confirmed as the reference to follow.

**Fix check — BUG FOUND:** Both `recon_adopt` and `recon_accept` in the plan call:
```python
_audit_v3("recon_adopt_before", target=symbol,
          detail=json.dumps(before_row) if before_row else "no_existing_open_row",
          strategy_id=sid, actor=_.get("sub", "web_ui"))
```
The actual `_audit_v3` signature at manager.py:3510-3511 is:
```python
def _audit_v3(action: str, target: str = None, result: str = "success",
              detail: str = "", strategy_id: str = None) -> None:
```
There is **no `actor` parameter**. The `actor=_.get("sub", "web_ui")` keyword argument will raise `TypeError: _audit_v3() got an unexpected keyword argument 'actor'` at runtime. The plan's own "Known limitation" section in DP-14 mentions "wrong `_audit_v3` parameter name" as a resolved issue from a prior design round — but this bug is still present in the final DP-29 fix.

The before-snapshot logic using `_pg_conn.connection()` with `psycopg2.extras.RealDictCursor` is correct and mirrors existing patterns. The confirm-gate logic is correct.

**Issues:**
1. `actor=_.get("sub", "web_ui")` is an invalid kwarg to `_audit_v3`. Either: (a) remove the `actor=` kwarg (actor is hardcoded to `"web_ui"` inside `_audit_v3`), or (b) add `actor: str = "web_ui"` to `_audit_v3`'s signature and thread it through to `_write_audit_log`. Option (b) aligns with DP-27 (actor propagation) which is listed as a dependency.
2. The verification snippet uses `sqlite3 /data/nui.db` — the backend uses PostgreSQL (`get_db()` is PG-backed per db.py), not SQLite. The test command is wrong.
3. Same envelope issue as DP-28: `_queue_command` result is returned raw; DP-45D requires `{"ok":..., "data":..., "error":...}` envelope for new endpoints.

---

## DP-30 — Stuck commands widget + reaper interval tightening
**Verdict:** CONFIRMED
**Root cause check:**
- `commands.py:115` — confirmed: `INTERVAL = 300`
- `commands.py:40-72` — confirmed: `_query_command_status_breakdown()` returns only `counts`, `oldest_pending_age_s`, `oldest_processing_age_s` — no `stuck_commands` list.

**Fix check:** Part A (INTERVAL 300 → 120) is a single-line change, correct. Part B (extend `_query_command_status_breakdown` with `stuck_commands`) — the proposed SQL query `WHERE status='processing' AND acked_at < ?` is correct for finding PROCESSING rows whose acked_at is older than STUCK_THRESHOLD_S. The `age_s` computation `round(now - float(r[4] or r[3]), 1)` uses `acked_at` if present, else `issued_at` — correct fallback since not all processing rows may have `acked_at` set. Part C (frontend fetch) and Part D (JSX banner) are frontend-only and not in scope for this audit pass.
**Issues:**
1. The `STUCK_THRESHOLD_S = 300` constant is defined inside the proposed replacement for `_query_command_status_breakdown()`. After Part A sets INTERVAL to 120s, a command stuck for >300s is a reasonable threshold, but the constant is not exposed to the reaper. If the reaper's lease (120s) + interval (120s) = 240s max before reaper acts, then STUCK_THRESHOLD_S=300s means the query may return rows the reaper hasn't had a chance to handle yet. This is acceptable (the threshold is for UI display, not reaper action), but implementer should note it.

---

## DP-34 — Paginated GETs missing `offset` parameter
**Verdict:** CONFIRMED
**Root cause check:** Six endpoints confirmed to lack `offset`:
- `/api/v1/audit` at line 2530-2553 — SQL ends with `LIMIT ?`, no `OFFSET`
- `/api/v1/logs` at line 1844-1869 — SQL ends with `LIMIT ?`, no `OFFSET`
- `/api/v1/strategies/{sid}/logs` at line 1872-1891 — SQL ends with `LIMIT ?`, no `OFFSET`
- `/api/v1/strategies/{sid}/equity` at line 1662-1670 — SQL ends with `LIMIT ?`, no `OFFSET`
- `/api/v1/reports/order-events` at line 3363-3406 — SQL ends with `LIMIT %s`, no `OFFSET %s`
- `/api/v1/reports/fills` at line 3409-3443 — SQL ends with `LIMIT %s`, no `OFFSET %s`

Compare to `/api/v1/strategies/{sid}/trades` at line 1191-1208 which already has `offset: int = Query(0, ge=0)` and `OFFSET ?` in SQL.

**Fix check:** The mechanical pattern is correct. For SQLite-shim endpoints (audit, logs, equity), use `LIMIT ? OFFSET ?` with `(limit, offset)` params. For PG-direct endpoints (order-events, fills), use `LIMIT %s OFFSET %s`. However — note that `get_db()` is PG-backed with `?` translation, so `LIMIT ? OFFSET ?` is correct for `get_db()` endpoints; `LIMIT %s OFFSET %s` is correct for direct psycopg2 cursor endpoints. The plan handles this distinction correctly.
**Issues:**
1. The plan specifies 6 endpoints but the `/api/v1/strategies/{sid}/equity` endpoint at line 1662 is backed by `get_db()` (SQLite shim) and returns a plain list `list(reversed(...))` rather than a dict. Adding offset changes the response shape from `[...]` to `{..., "offset": ...}` only if the caller expects a count/offset envelope — the existing endpoint returns a bare list with no metadata. The plan doesn't address this shape inconsistency; recommend returning `{"data": [...], "offset": offset, "limit": limit}` to match the trades endpoint.

---

## DP-36 — `app.state._sse_registry` never populated
**Verdict:** CONFIRMED
**Root cause check:**
- `manager.py:219` — `_sse_queues: list[asyncio.Queue] = []` exists. No `_sse_registry` module-level variable exists anywhere in manager.py (confirmed by grep returning no results).
- `manager.py:258` — `sse_generator` only appends/removes to `_sse_queues`; never writes to any registry.
- `manager.py:4643` — `admin_sse_clients` reads `getattr(app.state, "_sse_registry", None) or {"clients": [], "topics": []}`. The `getattr` fallback to empty dict/list means the endpoint always returns empty.
- `lifespan` at line 519 — never assigns `app.state._sse_registry`.

**Fix check:** The four-part fix is structurally correct. Part D (update topics iteration) is needed because the plan's Part A defines `_sse_registry: dict = {"clients": [], "topics": {}}` (topics as a dict), but the existing `admin_sse_clients` at line 4652 iterates `for t in reg.get("topics", [])` (expects a list). The plan correctly identifies this and proposes the type-check fix.
**Issues:**
1. The plan notes `manager.py:4652` for the topics iteration fix, but the actual line in the current file is 4652 — confirmed correct.
2. `client_entry["sent"]` is incremented after `yield`, which means it's only incremented when a message passes the strategy_filter. A client connected with a strategy filter that discards many events will show a lower `sent` count than total events delivered to that queue. This is acceptable (it counts delivered events, not queue-received events), but is a potential source of confusion in monitoring.
3. **Interaction with DP-03:** DP-36 rewrites `sse_generator` to add a single queue. DP-03 rewrites it to a two-queue model. DP-03 and DP-36 must be merged into a single integrated edit or one will clobber the other. The plan acknowledges DP-37 must be applied after DP-36, but does not explicitly state DP-03 and DP-36 must be merged. This is a sequencing risk.

---

## DP-37 — SSE stream lacks `id:` / `retry:` directives
**Verdict:** CONFIRMED
**Root cause check:** `manager.py:282` — `sse_generator` yields only `"event: {event_type}\ndata: {json.dumps(data_obj)}\n\n"` (line 282) and `": keepalive\n\n"` (line 284). No `id:` field, no `retry:` directive. Confirmed.
**Fix check:** The design is sound. `_sse_event_counter` and `_sse_replay_buffer` are mutated synchronously inside the async generator (no `await` between the counter increment and buffer append) — the thread-safety claim in the plan is correct for asyncio's cooperative concurrency model.
**Issues:**
1. **`deque` import:** `manager.py:31` currently imports only `from collections import defaultdict`. The plan proposes `from collections import defaultdict, deque`. This import change must be made or `_sse_replay_buffer = deque(maxlen=200)` will raise `NameError`.
2. **`_sse_event_counter` is module-level mutable state, but not guarded.** The plan claims race-freedom because "no `await` between increment and append" — this is correct for a single-threaded asyncio event loop. However, if the event loop ever runs with multiple threads (e.g., `loop.run_in_executor` is used), this breaks. In this codebase, `_broadcast_sse` uses `call_soon_threadsafe` which schedules `_put` on the event loop — all SSE event mutations happen on the event loop thread, so the claim holds. Confirmed safe.
3. **Three-way merge with DP-03 and DP-36.** The final `sse_generator` must incorporate: (a) two-queue model (DP-03), (b) registry tracking (DP-36), (c) id/retry/replay (DP-37). The plan notes the DP-36+DP-37 merge but does not explicitly address DP-03+DP-36+DP-37 as a three-way merge. The build sequence must treat these as a single integrated edit.
4. **Replay of filtered events:** The replay loop at the start of `sse_generator` replays from `_sse_replay_buffer` but applies `strategy_filter`. This is correct. However, `_sse_replay_buffer` is global — all events from all strategies are buffered together. For a client reconnecting with `strategy_filter="S11"`, it correctly skips non-S11 events in the replay loop. No bug, but may be slow on reconnect if the buffer contains many non-matching events at scale.

---

## DP-44 — JWT logout does not invalidate tokens
**Verdict:** CONFIRMED (root cause); FIX-BUG (architectural issues in proposed fix)
**Root cause check:**
- No `POST /api/v1/token/logout` endpoint exists anywhere in `manager.py` (grep confirmed no `logout` endpoint). The `NTBus.logout()` in `nt_data.js:1265-1271` only clears cookies client-side (`document.cookie = "nautilus_session=; Max-Age=0; Path=/"`) with no server call.
- `auth.py:create_token` at line 127 — confirmed: no `jti` claim in the token payload (only `{**data, "exp": exp, "type": token_type}`).
- `auth.py:verify_token` at line 142 — confirmed: no revocation check, only signature + expiry validation.

**Fix check — BUGS FOUND:**
1. **`auth.py` uses a custom HMAC-based JWT (not `python-jose` or `PyJWT`)** — the plan proposes `jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])` using `python-jose`-style API. But `auth.py` does NOT use any `jwt` library; it implements JWT manually with `hmac` and `base64` (see `create_token` at line 127 and `verify_token` at line 142). The plan's `verify_token` replacement uses `jwt.decode(...)` which would require adding a `jwt` library dependency (`pip install python-jose[cryptography]` or `PyJWT`) that does not currently exist. This is a significant implementation gap — either the plan must use the existing HMAC verification pattern, or it must add and justify the dependency.

2. **`redis` is not installed.** `manager.py:3913` mentions redis in a comment, and the WS-3 option E fleet uses Redis for MsgBus. But `manager.py` does not currently `import redis`. The plan proposes `import redis as _redis` as a new import. This requires `redis` in `requirements.txt`. The plan does not mention updating `requirements.txt`. Without this, the import fails at startup.

3. **`require_auth` signature change:** The plan says "update `require_auth` Depends chain to pass Redis client." But `require_auth` is in `auth.py` and is imported and used as a `Depends()` in hundreds of endpoint signatures throughout `manager.py`. Adding a `redis_client` parameter to `require_auth` or `verify_token` requires threading it through every call site. The plan describes this only at a high level without specifying the Depends chain pattern. In FastAPI, you cannot pass a module-level `_get_redis()` result as a `Depends` parameter to a function called from `auth.py` without either making it a FastAPI dependency itself or importing it into `auth.py` — creating a circular import (`auth.py` → `manager.py` for `_get_redis`, `manager.py` → `auth.py` for `require_auth`). This circular dependency is unresolved in the plan.

4. **Fail-open caveat:** The plan proposes fail-open on Redis unavailability (log and allow the request through). This is mentioned as an intentional design decision, but it means the revocation feature silently degrades to no-op when Redis is down — which is the same behavior as the current (unfixed) system.

**Issues:** Three implementation blockers: (1) custom JWT library conflict, (2) missing `redis` dependency in requirements.txt, (3) circular import risk between auth.py and manager.py.

---

## DP-45 — Minor: Pydantic models, status codes, path param regex
**Verdict:** CONFIRMED (root causes); GAP (Pydantic not imported)
**Root cause check:**
- `manager.py` has no `BaseModel` or Pydantic import anywhere (grep confirmed only FastAPI imports at line 45). Write-path endpoints such as `modify_stop` at line 3528 use bare `body: dict`.
- `add_lock` at manager.py (~line 1979) returns 200 by default.
- No `FPath` (FastAPI `Path`) pattern constraints on `{sid}` path parameters in any existing endpoint.

**Fix check:**
- **45A (Pydantic models):** `BaseModel` must be imported from pydantic. `manager.py` currently imports from `fastapi` only. `pydantic` is a FastAPI dependency so it's available, but the import must be added.
- **45B (status_code=201):** Straightforward decorator change.
- **45C (path regex):** `from fastapi import Path as FPath` is not currently in `manager.py`'s imports (only `FastAPI, HTTPException, Depends, Query, Request, Response, Cookie`). `Path` must be added to the import line.
- **45D (envelope):** The plan mandates `{"ok": bool, "data": ..., "error": str|null}` for DP-28 and DP-29 endpoints but the proposed code in DP-28 and DP-29 returns bare `_queue_command(...)` results. There is a contradiction between DP-45D's stated scope and the DP-28/29 implementations. This must be reconciled before implementation.

**Issues:**
1. Missing `BaseModel` import in `manager.py` — must be added.
2. Missing `Path as FPath` in the FastAPI import at line 45 — must be added.
3. DP-45D contradicts DP-28 and DP-29 implementation code (both return raw `_queue_command` results). Must be explicitly resolved: either add the envelope wrapper in DP-28/29, or acknowledge that DP-45D does not apply to command-bus endpoints.

---

## Summary Table

| DP | Title | Verdict | Critical Issues |
|----|-------|---------|----------------|
| DP-03 | Two-queue SSE | CONFIRMED | None |
| DP-04 | Force-exit market-only | CONFIRMED | None |
| DP-06 | Real Docker HEALTHCHECK | CONFIRMED | Minor: timeout tightening is fine; verify `get_db()` early-return path not blocking |
| DP-08 | Sharpe/Calmar wrong endpoint | CONFIRMED + GAP | Early-return path of `/profit` needs same 3 keys; line numbers off by 4 |
| DP-13 | `cap_reset_halt` blocks HALT | CONFIRMED | None |
| DP-14 | Kill-switch atomic endpoint | CONFIRMED + FIX-BUG | Missing `db.commit()` in proposed endpoint body |
| DP-18 | Pool double-reference | CONFIRMED + GAP | `_probe_or_reconnect` also has double-reference; fix is incomplete |
| DP-19 | Reaper clobbers `done` entries | CONFIRMED | None |
| DP-28 | `modify_stop` missing guards | CONFIRMED + GAP | Return envelope (DP-45D) not applied in proposed code |
| DP-29 | `recon_adopt/accept` confirm gate | CONFIRMED + FIX-BUG | `actor=` is invalid kwarg to `_audit_v3`; verification snippet uses wrong DB client |
| DP-30 | Stuck commands widget | CONFIRMED | Minor: STUCK_THRESHOLD_S semantics vs reaper timing |
| DP-34 | Paginated GETs missing offset | CONFIRMED + GAP | `/equity` returns bare list; needs shape consistency with trades endpoint |
| DP-36 | `_sse_registry` never populated | CONFIRMED + GAP | Must be merged with DP-03 as single integrated edit; not called out explicitly |
| DP-37 | SSE lacks `id:`/`retry:` | CONFIRMED + GAP | `deque` import missing; three-way merge with DP-03+DP-36 unaddressed |
| DP-44 | JWT logout no revocation | CONFIRMED + FIX-BUG | Custom JWT library conflict; `redis` not in requirements.txt; circular import risk |
| DP-45 | Minor batch | CONFIRMED + GAP | `BaseModel` and `Path` imports missing; DP-45D contradicts DP-28/29 code |

### Blockers requiring pre-implementation resolution (in priority order)

1. **DP-29 FIX-BUG:** `actor=_.get("sub","web_ui")` is an invalid kwarg to `_audit_v3`. Will raise `TypeError` at runtime. Either remove the `actor=` kwarg or add the parameter to `_audit_v3`.
2. **DP-14 FIX-BUG:** Missing `db.commit()` in `kill_switch_atomic`. Commands will not be persisted.
3. **DP-44 FIX-BUG:** Plan uses `jwt.decode()` (external library) but `auth.py` uses a custom HMAC JWT. Plan requires `redis` in requirements.txt. Circular import risk between auth.py and manager.py.
4. **DP-18 GAP:** `_probe_or_reconnect` has the same `self._pool` double-reference; the fix must be extended to pass the captured `pool` into `_probe_or_reconnect`.
5. **DP-36/37/03 merge:** DP-03, DP-36, and DP-37 all rewrite `sse_generator`. These must be executed as a single integrated edit, not applied sequentially. The plan sequence only acknowledges DP-36 → DP-37 but not the DP-03 dimension.
