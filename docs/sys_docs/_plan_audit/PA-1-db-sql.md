# Plan Audit — PA-1 · DB / SQL / Scripts Layer
_Auditor: adversarial code review pass_
_Date: 2026-05-09_
_Plan file: `/home/neelesh/NT-V3/docs/sys_docs/NUI_WAVE5_IMPL_PLAN.md`_
_Codebase root: `/home/neelesh/NT-V3/`_

---

## DP-01 — Audit log immutability
**Verdict:** CONFIRMED with one GAP

**Root cause check:**
`postgres/init/27_manager_tables.sql:148` confirmed — line 148 reads exactly:
```sql
REVOKE UPDATE, DELETE ON nui_audit_log FROM strategy_user;
```
The plan's claim is accurate: only `strategy_user` is restricted; `nt_trading_ops` retains full mutation rights (inherited from table ownership). Verified at lines 139–152 of `27_manager_tables.sql`.

The reaper exploit confirmed: `commands.py:157–163` issues two raw UPDATEs against `nui_audit_log` — one resetting `result='pending'` (line 160) and one setting `result='failed'` (line 179). Both use `get_db()`, which is a PostgreSQL connection (`PGConnection`, `db.py:203–218`), confirming the reaper mutates PG audit rows directly.

**Fix check:**
The `35_audit_log_immutability.sql` migration is technically sound:
- Extension, ownership transfer, REVOKE/GRANT sequence is correct.
- Hash-chain trigger function uses `SECURITY DEFINER` — correct for accessing the table as `postgres` after ownership transfer.
- Amendment INSERT in `commands.py` fix correctly replaces both UPDATE blocks (reset at line 160 AND failed at line 179).

**Issues:**
1. **GAP — only one UPDATE block shown in the fix.** The plan's `commands.py` fix (plan lines 188–201) shows a single amendment INSERT replacing the `result='pending'` UPDATE. However, the actual code has a *second* UPDATE block at `commands.py:176–181` that sets `result='failed'` on max-retry exhaustion. The plan says "Also update any other code that reads..." but never provides the amendment INSERT for the failed-state path. The fix as written leaves the `failed` UPDATE in place, which still breaks immutability.
2. **GAP — `created_at` column not in `nui_audit_log` schema.** The hash trigger at plan line 115 references `NEW.created_at` but `27_manager_tables.sql:122–134` shows the table uses `ts` (DOUBLE PRECISION), not `created_at`. The trigger will either fail or hash a NULL value, breaking the chain computation. The plan's amendment INSERT (line 194) also writes `created_at=NOW()` — that column does not exist; it would fail at runtime.
3. **Minor** — the rollback SQL (plan line 211) contains `REVOKE ALL ON nui_audit_log FROM nt_trading_ops; GRANT ALL ON nui_audit_log TO nt_trading_ops;` — the REVOKE is redundant since the GRANT that follows re-grants ALL. Not a correctness issue, just confusing.

---

## DP-09 — FIFO realized PnL ignores fees
**Verdict:** CONFIRMED with one FIX-BUG

**Root cause check:**
`pg_endpoints.py:437–446` confirmed — the SELECT at lines 437–446 reads exactly:
```python
SELECT id, symbol, side, fill_price, fill_qty, fill_ts
FROM fills
WHERE strategy_id = %s
  AND fill_ts > NOW() - INTERVAL '30 days'
ORDER BY symbol, fill_ts, id
```
`exchange_fee` is absent. Confirmed at actual file lines 437–446.

`db.py:399–441` confirmed — `_compute_realized_pnl_from_fills()` at lines 399–441 performs FIFO matching with no fee subtraction anywhere. The function returns `realized_pnl` at line 441 with no fee deduction. Both root causes are exactly as described.

**Fix check:**
The structural approach is correct: add `exchange_fee` to the SELECT and sum/subtract at function end.

**Issues:**
1. **FIX-BUG — fallback path also ignores fees but fix does not touch it.** `pg_endpoints.py:450–478` contains a second code path: when `fills_pnl` is approximately zero (line 448: `if abs(fills_pnl) > 1e-12`), it falls back to `live_trades`-based PnL. The fallback SQL at lines 451–476 already subtracts `COALESCE(fee_usdt, 0)` from `live_trades`, so that path is fee-aware. However, the fix description says "No frontend changes. The corrected number propagates automatically" without acknowledging that after the fix, a strategy with fees will now return a non-zero `fills_pnl` (fee-reduced), which may cause the fallback branch to *never* fire for strategies that previously had near-zero fills PnL. This is a behavioral change that could expose strategies relying on the fallback — not a bug per se, but a missing risk note that warrants attention.
2. **GAP — `row.get("exchange_fee")` assumes dict-like rows.** The fix uses `row.get("exchange_fee")` on `fill_rows`. These rows come from `cur.fetchall()` on a `psycopg2.extras.RealDictCursor` (line 436), so `.get()` is valid. No bug here, but the plan note "safe even if the column is absent" is only true for RealDictCursor rows, not plain tuples — low risk given the cursor type is hardcoded.

---

## DP-10 — Equity curve x-axis off by ~30×
**Verdict:** CONFIRMED with one GAP

**Root cause check:**
`manager.py:1662–1670` confirmed — the `/equity` endpoint at lines 1662–1670 reads:
```python
@app.get("/api/v1/strategies/{sid}/equity")
def get_equity(sid: str, limit: int = Query(500, ge=1, le=10000), _=Depends(_check_strategy_exists)):
    with get_db() as db:
        rows = db.execute(
            "SELECT ts, equity, open_pnl, drawdown_pct, open_positions "
            "FROM equity_snapshots WHERE strategy_id=? ORDER BY ts DESC LIMIT ?",
            (sid, limit)
        ).fetchall()
    return list(reversed([dict(r) for r in rows]))
```
No `range` parameter, no aggregation, raw `LIMIT 500` — root cause 1 confirmed exactly at plan-cited location.

The equity SSE broadcast at `manager.py:378–384` fires `equity_update` events which trigger `fetchAllData` on the frontend. This confirms the SSE-overwrites-aggregated-data risk (root causes 2–5 are frontend; not verified against JS source files in this pass, but the backend root cause is solid).

**Fix check:**
The `EQUITY_RANGE_MAP` + dual-path backend design is technically correct. SQL uses `DATE_TRUNC` and `TO_TIMESTAMP` with proper timezone handling. The "All" path correctly avoids `-infinity` literals.

**Issues:**
1. **GAP — `range` parameter validation absent in the AFTER code snippet.** The plan's proposed endpoint replacement accepts a `range` query param but does not validate it against `EQUITY_RANGE_MAP` before interpolating `trunc` and `cutoff` into the SQL string (plan lines 940–950). The lookup dict approach is described as "no injection risk" (plan line 925) and that is correct IF the dict lookup gates access — but the exact Python code for the endpoint is not shown (only the SQL template and the dict are given). The implementer must ensure a `KeyError` or HTTP 400 is raised for an unknown range value rather than falling through to the raw path with an unvalidated `trunc` string. This is not explicit in the plan.
2. The `_audit_v3` call in the existing endpoint is absent from the plan's replacement code — likely fine (this endpoint is read-only and not audited), but worth noting for the implementer.

---

## DP-22 — `/admin/pg/migrate` silently eats DDL errors; wrong SQL engine
**Verdict:** CONFIRMED (both root causes verified exactly)

**Root cause check:**
Root cause 1: `db.py:169–178` confirmed — `PGConnection.executescript()` at exact lines 169–178:
```python
def executescript(self, script: str) -> None:
    statements = [s.strip() for s in _EXECUTESCRIPT_RE.split(script) if s.strip()]
    cur = self._conn.cursor()
    for stmt in statements:
        try:
            cur.execute(stmt)
        except Exception as exc:
            log.warning(f"executescript statement failed (continuing): {exc!r}\nSQL: {stmt[:120]}")
    cur.close()
```
Every statement error is caught and swallowed. Confirmed at actual file lines 169–178.

Root cause 2: `db.py:61` confirmed — `_EXECUTESCRIPT_RE = re.compile(r';\s*')` at exact line 61. Splits on every semicolon blindly.

`manager.py:4306–4322` confirmed — the migrate endpoint at lines 4306–4322 calls `get_db()` → `db.executescript()`. Note: the title says "wrong SQL engine" but `get_db()` already returns a `PGConnection` (psycopg2-backed, `db.py:203–218`). The "wrong engine" label refers to the fact that `executescript()` was ported from SQLite behavior where the method is native — here it is a broken compatibility shim.

**Fix check:**
The approved design (drop client-side splitting; call `cur.execute(f.read_text())` via `_pg_conn.connection()`) is correct and well-reasoned. psycopg2 simple query protocol handles multi-statement SQL and dollar-quoted bodies natively.

**Issues:**
1. **GAP — `cur.execute(f.read_text())` will be pre-processed by `PGCursor._execute()` which calls `_translate_sql()`.** Wait — the fix uses `_pg_conn.connection()` (plan line 1781) which returns a raw psycopg2 connection, and then `conn.cursor()` (plan line 1782) gives a raw psycopg2 cursor — NOT a `PGCursor`. So `_translate_sql()` is NOT called. This means any `%` characters in migration SQL (e.g., in `LIKE` patterns) will NOT be doubled, and psycopg2 will treat them as parameter markers and raise `ProgrammingError`. The existing migration files must be checked for `%` literals. Files like `02_permissions.sql` (mentioned in the plan) should be audited before this fix lands. This is a realistic risk that is not flagged in the plan.
2. **Minor** — `conn.commit()` is called at plan line 1784, but `_pg_conn.connection()` yields a raw psycopg2 connection with `autocommit=False` explicitly set at `pg_endpoints.py:67–68`. The commit is correct and necessary; just worth confirming the `finally` block in `connection()` calls `rollback()` (it does, at `pg_endpoints.py:84–88`), which means an exception after `cur.execute()` but before `conn.commit()` correctly rolls back. No bug.

---

## DP-35 — `/strategies/{sid}/locks` POST accumulates duplicate active locks
**Verdict:** CONFIRMED with one GAP

**Root cause check:**
`manager.py:1996–2004` confirmed — `add_lock()` at lines 1996–2002 performs a plain `INSERT INTO pair_locks` with no deactivation of prior active locks. Confirmed exactly at stated line range.

Schema confirmed: `postgres/init/27_manager_tables.sql:77–87` — `pair_locks` table has no UNIQUE constraint on `(strategy_id, pair, side)`. Only a non-unique index `idx_locks_active (strategy_id, is_active)`.

**Fix check:**
The deactivation-before-insert approach is correct and does not require a schema migration.

**Issues:**
1. **GAP — plan cites "init_db.sql:123-132" for the schema.** No such file exists. The actual file is `postgres/init/27_manager_tables.sql:77–87`. This is a stale/wrong file reference in the plan — not a fix defect but will mislead implementers trying to verify the schema.
2. **GAP — `db.commit()` in the fix is redundant.** The `get_db()` context manager auto-commits on clean exit (`db.py:213`). The existing `add_lock` code also calls `db.commit()` (line 2002) redundantly. The proposed fix preserves this pattern, so it is consistent with existing style. No functional bug, but the `commit()` call inside a `get_db()` block is a style inconsistency throughout the codebase.
3. **GAP — verification snippet uses `sqlite3` CLI.** The test signal at plan line 2871 reads `sqlite3 /data/nui.db "SELECT ..."`. The database is PostgreSQL — `nui.db` does not exist. The verification command is wrong and will fail. Correct verification would use `docker exec nt-v3-postgres-1 psql -U nt_trading_ops -d nt_trading -c "SELECT ..."`.

---

## DP-38 — Hourly backup retention KEEP=6 vs KEEP=24
**Verdict:** CONFIRMED

**Root cause check:**
`scripts/pg-backup.sh:29` confirmed — exact text:
```bash
hourly)  KEEP=6  ;;
```
Found at actual line 29. Header comment at line 9 reads `hourly  → keep 24`. All documentation references cited in the plan (OPERATIONS.md, DEPLOYMENT.md) state 24. Root cause is exactly as described.

**Fix check:**
Single-line change: `KEEP=6` → `KEEP=24`. Trivially correct.

**Issues:** None. The fix is a one-line correction consistent with all documentation.

---

## DP-41 — Missing `postgres/rollback/00_cluster_config.rollback.sql`
**Verdict:** CONFIRMED

**Root cause check:**
`postgres/rollback/` directory confirmed to exist and was listed. All 34 rollback files for `01_schema` through `34_initial_backfill_log` are present. `00_cluster_config.rollback.sql` is absent — confirmed by directory listing. `postgres/init/00_cluster_config.sql` exists (confirmed in init file listing).

**Fix check:**
The proposed SQL content is technically sound:
- `ALTER SYSTEM RESET` for all four GUCs set in `00_cluster_config.sql`
- `SELECT pg_reload_conf()` to apply — correct (these are reload-safe, not restart-required)
- Per-role `RESET` for `nt_trading_ops`, `strategy_user`, `backup_user`
- `IF EXISTS` guards in `DO $$ ... $$` blocks protect against roles not existing

**Issues:**
1. **GAP — `ALTER ROLE nt_trading_ops RESET statement_timeout` at plan line 3276 is NOT wrapped in an IF EXISTS guard.** If `nt_trading_ops` were dropped before running this rollback, it would raise `ERROR: role "nt_trading_ops" does not exist`. The `strategy_user` and `backup_user` blocks are correctly guarded but `nt_trading_ops` is not. Low risk in practice (nt_trading_ops is required for the platform to function), but inconsistent with the stated design rationale.
2. **Minor** — the rollback resets `lock_timeout` on `nt_trading_ops` but `00_cluster_config.sql` should be verified to confirm it actually sets `lock_timeout` on that role (not audited against the actual init file in this pass). If `00_cluster_config.sql` does not set `lock_timeout` for `nt_trading_ops`, the RESET is a no-op but not harmful.

---

## DP-42 — No integrity check on dump file after `pg-backup.sh` writes it
**Verdict:** CONFIRMED

**Root cause check:**
`scripts/pg-backup.sh:100–117` confirmed — after the dump is moved to the tier directory at line 104 (`mv "$HOST_SRC" "$TIER_DIR/$TS_NAME"`), the script immediately logs success (line 105) and then enters the rotation block (lines 107–117). No integrity check exists between move and rotation. A corrupt dump would silently replace a good one.

**Fix check:**
The proposed `pg_restore --list` smoke test via `docker exec` is sound:
- Reads from stdin (pipe from host file) — avoids copying the dump into the container
- Hard-fails and deletes corrupt dump before rotation — correct
- Warn-and-continue when container is absent — appropriate degradation

**Issues:**
1. **GAP — `docker exec -i "$PG_CTR" pg_restore --list - < "$TIER_DIR/$TS_NAME"` reads via stdin redirect.** This requires the host `pg_restore` binary to not be involved — the stdin is piped to `docker exec`. This is correct, but `docker exec -i` with stdin redirect only works when the command inside the container reads from stdin. `pg_restore --list -` explicitly reads from stdin (`-` argument), so this is correct. No bug.
2. **GAP — The plan insertion point is described as "after line 105, before rotation block (line 107)".** Looking at the actual file, line 105 is `_log "ok: ${SIZE} bytes → $TIER_DIR/$TS_NAME"` and line 107 is `# 4. Rotate: keep $KEEP newest, delete the rest`. The insertion point is accurate.
3. **GAP — `pg_restore --list` on a custom-format dump is correct, but `pg-backup.sh` must use `pg_dump --format=custom` for this check to work.** If the dump format is plain SQL (`--format=plain`), `pg_restore --list` will fail even on a valid dump. The plan does not verify or state the dump format. This must be confirmed against the backup API endpoint in `manager.py` before implementing.

---

## DP-43 — `backup-freshness-check.sh` has no notification path
**Verdict:** DRIFT / partial GAP

**Root cause check:**
`scripts/backup-freshness-check.sh` actual content contradicts the plan's framing. The plan states the script "only writes to stdout/stderr" with no Telegram path. The actual script already has a Telegram opt-in path:

```bash
if [[ "${BACKUP_FRESHNESS_TELEGRAM:-0}" == "1" ]]; then
    # Stub — depends on telegram-relay's exposed alert endpoint contract.
    # When wired, this should curl-POST the alert message to the relay.
    echo "$(ts) [backup-freshness] WARN Telegram alert opt-in but relay endpoint stub not implemented" >&2
fi
```

The Telegram block EXISTS but is an **unimplemented stub** — it only prints a warning to stderr. The opt-in env var `BACKUP_FRESHNESS_TELEGRAM=1` is required and is off by default.

So the finding is partially correct: there IS a notification *intent* but it is a stub with no actual `curl` call. The root cause is "stub not implemented," not "no notification path at all."

**Fix check:**
The plan's proposed fix adds a `_telegram_alert` helper using `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. This is reasonable and aligns with the existing stub intent.

**Issues:**
1. **DRIFT — the plan's root-cause description is inaccurate.** The script does NOT "only write to stdout/stderr" — it has an explicit Telegram opt-in block at lines 78–82. The plan should say "Telegram stub is present but unimplemented." This is a factual error in the plan, not in the fix direction.
2. **GAP — `BACKUP_FRESHNESS_TELEGRAM` opt-in variable ignored in the fix.** The plan's proposed fix fires unconditionally when `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set — it does not preserve the `BACKUP_FRESHNESS_TELEGRAM=1` opt-in gate that already exists in the script. The existing opt-in was deliberate ("off by default so first deployments don't spam during initial seeding"). The fix should either preserve the opt-in flag or document the deliberate removal of it.
3. **GAP — the fix posts to `api.telegram.org` directly** using `TELEGRAM_BOT_TOKEN`, but the existing infrastructure uses the `nt-v3-telegram-relay` service (referenced in the script header: "alerts via the existing nt-v3-telegram-relay"). The plan's fix bypasses the relay and posts directly, which is inconsistent with the rest of the platform's Telegram pattern. The relay may enforce rate limiting, formatting, or routing not available in a raw bot API call.
4. **GAP — `TELEGRAM_CHAT_ID` and `TELEGRAM_BOT_TOKEN` are not in `.env` for this script's context.** `backup-freshness-check.sh` runs from the `nt-v3-backup-scheduler` container crontab (per the script header). The plan assumes these vars are "already available in `.env` / secrets" but does not confirm they are injected into the `backup-scheduler` container's environment. The `docker-compose.yml` service for `backup-scheduler` must be audited to confirm these env vars are passed through.

---

## Summary Table

| DP | Verdict | Critical Issues |
|----|---------|-----------------|
| DP-01 | CONFIRMED + GAP | Second reaper UPDATE (failed-state, line 179) not covered by fix; `created_at` column in trigger/INSERT does not exist (table uses `ts`) |
| DP-09 | CONFIRMED + FIX-BUG | Fix silently changes fallback-path trigger threshold; undocumented behavioral change |
| DP-10 | CONFIRMED + GAP | Range param validation path not explicit; `%` in SQL files risk if using raw psycopg2 cursor |
| DP-22 | CONFIRMED | `%` literal risk in migration SQL when using raw psycopg2 cursor (no `_translate_sql` escaping) |
| DP-35 | CONFIRMED + GAP | Wrong schema file cited (`init_db.sql` does not exist); verification snippet uses wrong DB client (`sqlite3`) |
| DP-38 | CONFIRMED | Clean — no issues with fix |
| DP-41 | CONFIRMED + GAP | `nt_trading_ops` RESET not guarded by IF EXISTS (inconsistent with other role blocks) |
| DP-42 | CONFIRMED + GAP | Dump format assumption: `pg_restore --list` only works on custom-format dumps |
| DP-43 | DRIFT + GAP | Telegram stub already present (plan description inaccurate); fix bypasses existing opt-in gate and relay service |
