# NUI Wave 5 — Plan Adversarial Audit
**Date:** 2026-05-09
**Method:** 4 parallel agents, each attacking a slice of the 45 DPs against actual codebase truth.
**Per-agent reports:** `_plan_audit/PA-{1..4}-*.md`
**Plan source:** `docs/sys_docs/NUI_WAVE5_IMPL_PLAN.md`
**Codebase root:** `/home/neelesh/NT-V3/`

**Summary:** 45 DPs reviewed. 5 Critical blockers (runtime failures/silent data loss), 4 High, 10 Medium, 7 Low, 1 Stale. 7 build-sequence issues, 2 of which are Critical ordering errors.

---

## PART 1 — Critical Blockers
_These will cause runtime failures or silent data corruption. Plan must be corrected before implementation begins._

---

### C-1 · DP-01 — Hash-chain trigger references non-existent column `created_at`

**Source:** PA-1  
**Affected file:** `postgres/init/35_audit_log_immutability.sql` (plan-proposed new file)  
**Actual table schema:** `postgres/init/27_manager_tables.sql:122-134`

The `nui_audit_log` table uses column `ts` (DOUBLE PRECISION). The hash-chain trigger in the plan references `NEW.created_at` in both the `digest(...)` call and in the plan's amendment INSERT (`created_at=NOW()`). Neither `created_at` column exists on this table. The trigger will fail at the first INSERT with `ERROR: record "new" has no field "created_at"`, completely breaking the audit trail from the moment the migration runs.

**Also:** The plan's `commands.py` reaper fix shows only one amendment INSERT (replacing the `result='pending'` UPDATE at line 160). The actual reaper has a **second UPDATE** at `commands.py:176-181` that sets `result='failed'` on max-retry exhaustion — this path is not covered by the fix and still breaks immutability.

**Fix required:** Replace every `created_at` reference in `35_audit_log_immutability.sql` with `ts`. Fix the reaper's `failed` UPDATE path at `commands.py:176-181` with a second amendment INSERT.

---

### C-2 · DP-14 — Kill-switch atomic endpoint missing `db.commit()`

**Source:** PA-2  
**Affected file:** `nui/manager/manager.py` (proposed `kill_switch_atomic` endpoint)

The plan's proposed endpoint body calls `db.executemany(...)` and `_write_audit_log(...)` inside a `with get_db() as db:` block but never calls `db.commit()`. Every other write-path handler using `get_db()` explicitly calls `db.commit()` (e.g., `_queue_command` at `commands.py:87`, `add_lock` at `manager.py:2002`). Without the commit, the queued kill-switch commands and audit entry are silently discarded when the context manager exits cleanly (it calls `rollback()` on normal exit per `db.py:213`).

**Operational impact:** Operator clicks Kill Switch → toast shows success → zero commands actually written to DB → all strategies continue trading.

**Fix required:** Add `db.commit()` after the `executemany` + `_write_audit_log` calls, before the `return` statement.

---

### C-3 · DP-25 — pnl_decomposition UNION ALL double-counts ALL bidir trades

**Source:** PA-4  
**Affected file:** `nui/manager/pnl_decomposition.py:60-135`

The three root-cause bugs (LONG-only CTE, slippage sign, gross_pnl sign) are all confirmed at the exact cited lines. However, the proposed fix introduces a critical structural defect:

The `short_entries` CTE filters `f.side = 'sell'` — which is **identical** to the `long_exits` CTE. The `short_exits` CTE filters `f.side = 'buy'` — identical to `long_entries`. Without a `direction` column in `fills`, there is no way to distinguish a SHORT entry (`side='sell'`) from a LONG exit (`side='sell'`). For any bidir strategy, the UNION ALL produces **double the correct trade count** and double the fees for every trade.

The plan's "Known limitation" comment calls this an "edge case for same-symbol bidir in the same period." This is wrong — it is **structurally guaranteed for every bidir strategy every time**. The fix is safe only for LONG-only strategies.

**Fix required:** Either (a) add a `direction TEXT NOT NULL` column to `fills` as a prerequisite schema migration and filter by direction in the CTEs, or (b) revert the SHORT CTEs and keep the fix as LONG-only with correct slippage sign, documenting the bidir limitation clearly.

---

### C-4 · DP-29 — `_audit_v3` called with invalid `actor=` keyword argument

**Source:** PA-2  
**Affected file:** `nui/manager/manager.py` (recon_adopt and recon_accept endpoints)

The actual `_audit_v3` signature at `manager.py:3510-3511`:
```python
def _audit_v3(action: str, target: str = None, result: str = "success",
              detail: str = "", strategy_id: str = None) -> None:
```
There is no `actor` parameter. The plan's replacement code for both `recon_adopt` and `recon_accept` calls `_audit_v3(..., actor=_.get("sub","web_ui"))`. This raises `TypeError: _audit_v3() got an unexpected keyword argument 'actor'` at runtime on every reconciliation action.

Note: DP-27 adds `actor` to `_audit_v3`'s signature. If DP-27 lands first (step 3.25 before 3.29), DP-29 would be fine. But the plan does not list DP-27 as a dependency of DP-29, and the build step table makes it possible to apply DP-29 independently.

**Fix required:** Either (a) add DP-27 as an explicit dependency of DP-29 and ensure DP-27 lands first, or (b) change the DP-29 `_audit_v3` calls to omit `actor=` until DP-27 is applied.

---

### C-5 · DP-44 — JWT revocation fix has three implementation blockers

**Source:** PA-2  
**Affected files:** `nui/manager/auth.py`, `nui/manager/manager.py`

Three independent blockers:

1. **Library mismatch:** `auth.py` implements JWT manually using `hmac` and `base64` (no external JWT library). The plan's `verify_token` replacement uses `jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])` — a `python-jose`/`PyJWT` style call. No `jwt` library is installed. This will raise `NameError: name 'jwt' is not defined` at startup.

2. **Missing `redis` dependency:** The plan imports `redis as _redis` but `redis` is not in `requirements.txt`. The import will fail at startup, taking down the entire manager.

3. **Circular import:** Making `require_auth` (in `auth.py`) call a Redis revocation check that uses `_get_redis()` (defined in `manager.py`) creates `auth.py → manager.py → auth.py`. FastAPI cannot resolve this at startup.

**Fix required:** Rewrite the JTI revocation check to use the existing custom HMAC verification pattern in `auth.py`. Add `redis` to `requirements.txt`. Resolve the import chain by moving `_get_redis()` and the revocation logic into `auth.py` directly, or by injecting the Redis client via FastAPI `Depends`.

---

## PART 2 — High Severity

---

### H-1 · DP-21 — Proposed fix introduces a new listener leak

**Source:** PA-3  
**Affected file:** `nui/manager/static/v3/data/nt_data.js`

The plan's `bootApp()` rewrite adds `document.addEventListener("visibilitychange", ...)` inside `bootApp()`. Since `bootApp()` fires on every login, each re-login adds another `visibilitychange` listener. On second login: two handlers fire on tab resume, doubling fetches. This is the same root cause as the `setInterval` leak fixed by DP-15, and the fix creates a new instance of it.

**Fix required:** Move the `visibilitychange` listener registration outside `bootApp()` — add it once at module init time (end of IIFE, after `bootApp` is defined). Only the `setInterval`/`clearInterval` logic belongs inside `bootApp()`.

---

### H-2 · DP-33 — NTStore enumerability not fixed by proposed shim

**Source:** PA-3  
**Affected file:** `nui/manager/static/v3/data/nt_data.js`

`window.NTStore = {...}` is assigned at line 46, **outside the IIFE**, before the `Object.defineProperty(window, '__NUI', ...)` block. The shim `window.NTStore = window.__NUI.store` is a plain `=` assignment. Plain assignment does NOT change enumerability — `NTStore` remains discoverable via `Object.keys(window)` because its property descriptor was created enumerable at line 46 and a plain reassignment leaves the descriptor intact.

To actually remove enumerability: `Object.defineProperty(window, 'NTStore', { value: ..., enumerable: false })`.

**Fix required:** Either move the `NTStore` object construction inside the IIFE, or use `Object.defineProperty` for the shim (not plain `=`) for all three globals.

---

### H-3 · DP-03/36/37 — Three DPs that all rewrite `sse_generator` must be a single edit

**Source:** PA-2, PA-4  
**Affected file:** `nui/manager/manager.py`

DP-03 (two-queue model), DP-36 (registry tracking), and DP-37 (id:/retry:/replay) all rewrite `sse_generator` at `manager.py:258-288`. The plan acknowledges DP-36 → DP-37 must be merged, but does not explicitly call out the DP-03 dimension. If applied sequentially as three separate edits, each later edit overwrites the previous one's changes. The build step table worsens this by placing DP-03 at step 3.12, while DP-36/37 are at steps 3.42-3.48.

**Fix required:** Delete step 3.12 from the table. Add a note that step 3.44 (DP-36 sse_generator rewrite) must incorporate DP-03's two-queue model and DP-37's id:/retry: logic as a single integrated edit. The three DPs produce one final function.

---

### H-4 · DP-18 — Fix incomplete: `_probe_or_reconnect` has same double-reference

**Source:** PA-2  
**Affected file:** `nui/manager/pg_endpoints.py`

The plan fixes `connection()` by capturing `pool = self._pool` at entry. However, `_probe_or_reconnect` at lines 91-119 also calls `self._pool.putconn(conn, close=True)` (line 116) and `self._pool.getconn()` (line 119) — two separate `self._pool` reads. If `recreate()` fires during `_probe_or_reconnect`, the race can occur there too.

**Fix required:** Pass the captured `pool` object as a parameter to `_probe_or_reconnect(conn, pool)` and use it internally. Don't access `self._pool` inside that method.

---

## PART 3 — Medium Severity

---

### M-1 · DP-11 — STALE: fill resolver ordering already fixed in codebase

**Source:** PA-3  
**File:** `nui/manager/static/v3/data/nt_data.js:1728-1730`

The V1.2 bidir entries are already ordered before the V1 catch-all in the hints array. The plan says "no code change needed / deferred until V1 decommission" — this is correct, but the root cause description ("V1.2 fills attributed to V1 catch-all") is stale. DP-11 is dead work — no action needed and the implementation step table should remove it.

---

### M-2 · DP-32 — Two more `fetchAllData()` SSE handlers not covered

**Source:** PA-3  
**File:** `nui/manager/static/v3/data/nt_data.js`

The plan covers 9 SSE handlers that call `fetchAllData()`. Two additional handlers were found:
- `reconciliation_log` at line 2417 — calls `fetchAllData()`
- `venue_positions_snapshot` at line 2569 — calls `fetchAllData()`

Both must be addressed. `reconciliation_log` can use `_fetchPortfolioSlice()`. `venue_positions_snapshot` warrants `fetchAllData()` (positions changed outside normal trade flow) but should be acknowledged explicitly.

---

### M-3 · DP-43 — Fix bypasses existing telegram-relay service and opt-in gate

**Source:** PA-1  
**File:** `scripts/backup-freshness-check.sh`

The plan states "the script only writes to stdout/stderr — no notification path." This is inaccurate: the script has an existing `BACKUP_FRESHNESS_TELEGRAM=1` opt-in block (lines 78-82) that is an unimplemented stub. The proposed fix fires unconditionally when `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set, bypassing the existing opt-in gate. It also posts directly to `api.telegram.org` instead of routing through `nt-v3-telegram-relay`, inconsistent with the rest of the platform.

**Fix required:** Preserve the `BACKUP_FRESHNESS_TELEGRAM=1` opt-in gate. Route through the relay endpoint (`nt-v3-telegram-relay`) rather than direct Bot API.

---

### M-4 · DP-35 — Test verification snippet uses wrong database client

**Source:** PA-1  
**File:** `nui/manager/manager.py:1996-2004` (fix is correct; test signal is wrong)

The plan's test signal at line 2871 reads:
```bash
sqlite3 /data/nui.db "SELECT is_active, COUNT(*) ..."
```
The database is PostgreSQL. `/data/nui.db` does not exist. The verification command will always fail regardless of whether the fix works. Correct command:
```bash
docker exec nt-v3-postgres-1 psql -U nt_trading_ops -d nt_trading -c "SELECT is_active, COUNT(*) FROM pair_locks WHERE strategy_id='...' GROUP BY is_active;"
```
Also: the plan cites schema file `init_db.sql:123-132` which does not exist. The actual file is `postgres/init/27_manager_tables.sql:77-87`.

---

### M-5 · DP-02 — Root cause description partially stale

**Source:** PA-3  
**File:** `nui/manager/static/v3/components/v3_app.jsx:2682-2711`

The plan states "the current UI provides no such option" for halt vs halt+flat. In fact, `handleKill()` and `handleFlat()` already implement two separate `ConfirmDialog`-backed actions in the topbar. The two actions are separately wired at line 2711. The picker modal DP-02 proposes replaces a two-button design, not a single-button design. The plan's risk description overstates the gap.

Minor: `const [killMode, setKillMode] = useState("halt")` insertion point is not specified (component state starts around line 2615).

---

### M-6 · Build sequence Issue 1 — DP-03 ordered before its dependencies (DP-36, DP-37)

**Source:** PA-4

Step 3.12 applies DP-03 (two-queue SSE, `sse_generator` rewrite). Steps 3.44-3.48 apply DP-36/37 (registry and id:/retry: rewrites of the same function). DP-03 must come AFTER DP-36/37. The table order implies DP-03 is a standalone edit at step 3.12, creating a false intermediate state that DP-36/37 then clobbers. 

**Fix:** Delete step 3.12. Note in step 3.44 that the DP-36 rewrite must incorporate DP-03 and DP-37 as a single edit.

---

### M-7 · Build sequence Issue 2 — Backend changes mislabeled as "frontend" in Pass 3

**Source:** PA-4

Pass 3 is labelled "Frontend only (nt_data.js + v3_app.jsx)." However, steps 3.22-3.30 and 3.40-3.48 modify `manager.py`, `commands.py`, and `pnl_decomposition.py` — Python backend files. The Pass 3 commit message includes DP-25/26/27/28/29/30/34/35/36/37 all labelled as "frontend hardening." If a backend change in Pass 3 causes a regression, reverting the Pass 3 commit also rolls back all frontend JS/JSX changes.

**Fix:** Split Pass 3 into two sub-passes: Pass 3A (backend `manager.py` + `pnl_decomposition.py` + `commands.py`) and Pass 3B (frontend `nt_data.js` + `v3_app.jsx`). Restart manager between 3A and 3B.

---

### M-8 · Build sequence Issue 3 — DP-29 actor kwarg gap if applied after DP-27

**Source:** PA-4

Steps 3.25-3.27 (DP-27) add `actor` parameter to `_audit_v3`. Steps 3.29-3.30 (DP-29) add `_audit_v3(..., actor=_.get("sub","web_ui"))` calls. If applied sequentially, DP-29 code must use the new signature, but the plan does not show `actor=` in the DP-29 replacement code body. A developer applying the plan literally may omit `actor=` in the DP-29 `_audit_v3` calls.

**Fix:** Add explicit `actor=_.get("sub","web_ui")` to the `_audit_v3` calls in the DP-29 replacement code block in the plan. Add DP-27 to DP-29's dependencies list.

---

## PART 4 — Low Severity / Minor Gaps

| ID | DP | Finding |
|----|----|---------|
| L-1 | DP-08 | Early-return path of `/profit` (no closed trades, lines 1520-1525) returns dict without `sharpe`, `calmar`, `max_drawdown`. Frontend `|| 0` catches it safely but the inconsistency should be fixed. Add three keys defaulting to 0 in the early-return. |
| L-2 | DP-10 | Range param validation not explicitly shown — implementer must ensure unknown range values raise HTTP 400, not fall through to unvalidated SQL interpolation. Add explicit `EQUITY_RANGE_MAP` key check with `HTTPException(400)`. |
| L-3 | DP-22 | Migration files with `%` characters (e.g., `LIKE` clauses) will raise `ProgrammingError` when run through the raw psycopg2 cursor (no `_translate_sql()` escaping). Audit all `postgres/init/*.sql` for `%` literals before applying DP-22. |
| L-4 | DP-27 | Line references off by one: plan cites `1262` for empty actor (actual: `1263`); plan cites `2336` (actual: `2337`). Off-by-one in file:line citations, fix logic is correct. |
| L-5 | DP-34 | `/equity` endpoint currently returns a bare list `[...]`. After adding `offset`, the plan's proposed response shape may become inconsistent with the `/trades` endpoint which returns `{data, total, offset, limit}`. Confirm shape with DP-10's `/equity` range endpoint changes. |
| L-6 | DP-39 | The new Path B runbook completely removes the legacy `pg_restore` fallback. Operators on systems without WS-1 Stage 3 (pgBackRest not yet applied) will have no recovery path. Add a pre-flight check for the pgBackRest repo or retain the pg_restore block as a commented fallback. |
| L-7 | DP-41 | `ALTER ROLE nt_trading_ops RESET statement_timeout` is not wrapped in IF EXISTS unlike the `strategy_user` and `backup_user` blocks. Inconsistent guard behavior. |
| L-8 | DP-42 | `pg_restore --list` only works on custom-format (`--format=custom`) dumps. The backup script's dump format must be verified before implementing this check. |
| L-9 | DP-07 | Plan states "DP-08 must land first or simultaneously" — this is incorrect. `s.pnlToday` and `s.pnl7d` are already populated by the existing `/profit` handler at lines 1929/1932. DP-07 is independent of DP-08. |
| L-10 | DP-45 | `BaseModel` (for 45A Pydantic models) and `Path as FPath` (for 45C path regex) are not in `manager.py`'s current imports at line 45. Both must be added. DP-45D ("envelope format for new endpoints") is not reflected in DP-28/29's proposed return statements — contradiction must be resolved. |
| L-11 | Build seq | DP-45D has no build step in the Pass 2 table. If it requires code changes (wrapping DP-28/29 responses in `{"ok", "data", "error"}` envelope), it will be silently skipped. |
| L-12 | Build seq | DP-24 docs change (`OPERATIONS.md:390,406`) placed at step 3.21 (Pass 3) — should be Pass 1 step 1.5 alongside DP-39 which also edits `OPERATIONS.md`. Two edits to the same file in different passes risk a merge conflict. |

---

## PART 5 — Confirmed Clean (no issues)

| DP | Title | Verdict |
|----|-------|---------|
| DP-04 | Force-exit market-only guard | CONFIRMED — exact root cause, correct fix |
| DP-05 | Freshness clock skew (±5s tolerance) | CONFIRMED — exact line, correct fix |
| DP-06 | Real Docker HEALTHCHECK | CONFIRMED — exact lines, correct fix |
| DP-09 | FIFO PnL ignores fees | CONFIRMED — note: silent behavioral change in fallback path trigger (low risk) |
| DP-12 | Capital utilization panels always $0 | CONFIRMED — exact lines, minimal two-line fix |
| DP-13 | cap_reset_halt blocks HALT | CONFIRMED — exact line, one-line fix |
| DP-15 | setInterval handle leak | CONFIRMED — exact line, correct fix |
| DP-16 | LogsTable useMemo freeze | CONFIRMED — exact lines, correct array-replace pattern |
| DP-17 | killArmed never reset | CONFIRMED — exact lines, two-way mirror fix |
| DP-19 | Reaper clobbers done audit entries | CONFIRMED — exact lines, correct guard |
| DP-20 | Unbounded arrays (count understated 7→16 call sites) | CONFIRMED — fix correct, count in risk description wrong but no implementation impact |
| DP-23 | Scripts port 8096 → 8095 | CONFIRMED — exact lines, clean one-liner fix |
| DP-24 | OPERATIONS.md wrong secret filename | CONFIRMED — wrong pass (should be Pass 1), fix itself is correct |
| DP-26 | SMA200 N<200; ATR rank <= | CONFIRMED — all three lines exact, fixes correct |
| DP-28 | modify_stop missing guards | CONFIRMED — exact lines, 68-line replacement sound (note DP-45D envelope gap) |
| DP-30 | Stuck commands widget | CONFIRMED — exact lines, fix correct |
| DP-31 | _ntForceUpdate debounce | CONFIRMED — exact lines, 50ms trailing-edge correct |
| DP-36 | _sse_registry never populated | CONFIRMED — must merge with DP-03/37 (see H-3) |
| DP-37 | SSE lacks id:/retry: | CONFIRMED — missing `deque` import (add to line 31); merge with DP-03/36 |
| DP-38 | KEEP=6 → KEEP=24 | CONFIRMED — clean one-liner |
| DP-40 | No MIGRATING_FROM_V2.md | CONFIRMED — file absent, all 3 scripts present |

---

## PART 6 — Pre-Implementation Checklist

Before writing a single line of code, the following plan corrections are required:

### Must fix in plan (will cause runtime failure if implemented as-is):
- [ ] **C-1 DP-01**: Change all `created_at` → `ts` in `35_audit_log_immutability.sql`; add amendment INSERT for `result='failed'` path at `commands.py:179`
- [ ] **C-2 DP-14**: Add `db.commit()` to `kill_switch_atomic` endpoint body
- [ ] **C-3 DP-25**: Either add `direction` column to `fills` schema, or keep fix LONG-only and remove SHORT CTEs
- [ ] **C-4 DP-29**: Confirm `actor=` kwarg is valid by ensuring DP-27 signature change applies first; add DP-27 as explicit dependency
- [ ] **C-5 DP-44**: Rewrite using existing HMAC JWT pattern; add `redis` to `requirements.txt`; resolve circular import

### Must fix in plan before implementation of that DP:
- [ ] **H-1 DP-21**: Move `visibilitychange` listener outside `bootApp()` (module init, not per-login)
- [ ] **H-2 DP-33**: Use `Object.defineProperty` for shim (not plain `=`) to actually remove enumerability
- [ ] **H-3 DP-03/36/37**: Delete step 3.12; make DP-03 part of the single DP-36/37 `sse_generator` edit at step 3.44
- [ ] **H-4 DP-18**: Extend fix to `_probe_or_reconnect` — pass captured `pool` parameter

### Must address before build:
- [ ] **M-1 DP-11**: Remove from build step table — already fixed in codebase
- [ ] **M-2 DP-32**: Add `reconciliation_log` (line 2417) and `venue_positions_snapshot` (line 2569) to the SSE handler conversion
- [ ] **M-3 DP-43**: Preserve `BACKUP_FRESHNESS_TELEGRAM=1` opt-in gate; route through `nt-v3-telegram-relay` not direct Bot API
- [ ] **M-4 DP-35**: Fix test verification command (`sqlite3` → `psql`); fix schema file reference
- [ ] **M-6 Seq**: Delete step 3.12; merge DP-03 into step 3.44 as single integrated edit
- [ ] **M-7 Seq**: Split Pass 3 into 3A (backend) and 3B (frontend)
- [ ] **M-8 Seq**: Add explicit `actor=_.get("sub","web_ui")` to DP-29 replacement code; add DP-27 as dependency

---

## Risk Register (aggregated)

| ID | DP(s) | Risk | Likelihood | Impact | Status |
|----|-------|------|-----------|--------|--------|
| R-01 | DP-01 | Trigger `created_at` column fail → audit trail silently broken | Certain | Critical | Must fix |
| R-02 | DP-01 | Second reaper UPDATE path → immutability breach | Certain | Critical | Must fix |
| R-03 | DP-14 | Missing commit → kill-switch commands silently dropped | Certain | Critical | Must fix |
| R-04 | DP-25 | UNION ALL double-counting → all bidir PnL reports wrong | Certain | Critical | Must fix |
| R-05 | DP-29 | TypeError on `actor=` kwarg → recon operations crash | Certain | Critical | Must fix |
| R-06 | DP-44 | jwt.decode NameError → manager fails to start | Certain | Critical | Must fix |
| R-07 | DP-44 | redis ImportError → manager fails to start | Certain | Critical | Must fix |
| R-08 | DP-21 | Listener leak → each re-login doubles tab-resume fetches | High | High | Must fix |
| R-09 | DP-33 | NTStore still enumerable → security gap not closed | Certain | Medium | Must fix |
| R-10 | DP-03/36/37 | Sequential application clobbers `sse_generator` | Certain | High | Must fix |
| R-11 | DP-18 | `_probe_or_reconnect` still has race | Medium | Medium | Must fix |
| R-12 | DP-32 | 2 SSE handlers still call fetchAllData (firehose survives) | Certain | Medium | Fix |
| R-13 | DP-43 | Telegram notification bypasses relay | Certain | Low | Fix |
| R-14 | DP-22 | `%` in migration SQL → ProgrammingError | Low-Med | Medium | Audit first |
