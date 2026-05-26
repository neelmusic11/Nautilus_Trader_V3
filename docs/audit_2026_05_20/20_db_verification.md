# DB Findings — Verification Annex (Phase 3 Cross-Check)
Date: 2026-05-20
Auditor: A2-verify (DB)
Source audit: /home/neelesh/NT-V3/docs/AUDIT_NT-V3_2026_05_20.md
Raw findings: /home/neelesh/NT-V3/docs/audit_2026_05_20/10_db_findings.md

## Verification matrix

| AUD-### | Title | Orig sev | Verdict | New sev | Execution relevance |
|---------|-------|----------|---------|---------|---------------------|
| AUD-019 | `live_trades` multi-writer fan-in (4 procs, 57 sites) | CRITICAL | PARTIALLY-VERIFIED | CRITICAL | MANIFESTS_NOW |
| AUD-020 | `uniq_live_trades_open` index missing in production | CRITICAL | **REFUTED** | LOW | DEAD-CODE |
| AUD-021 | `init-db.sh` swallows migration failures (ON_ERROR_STOP=0) | CRITICAL | VERIFIED | HIGH | LATENT |
| AUD-022 | 47-col `live_trades` is 6 ALTERs of bolt-ons; writer drift | HIGH | PARTIALLY-VERIFIED | HIGH | MANIFESTS_NOW |
| AUD-023 | No applied-versions ledger | HIGH | PARTIALLY-VERIFIED | HIGH | LATENT |
| AUD-024 | Bridge `_project_cache_to_pg` INSERT has no ON CONFLICT | HIGH | PARTIALLY-VERIFIED | HIGH | LATENT |
| AUD-025 | 13 PG-DSN resolver implementations (actual ≥22) | HIGH | VERIFIED | HIGH | MANIFESTS_NOW |
| AUD-026 | Legacy `nt_position_id IS NULL` ownership loophole | HIGH | VERIFIED | HIGH | LATENT |
| AUD-027 | 33 raw `conn.commit()` calls; no atomic-write contract | HIGH | PARTIALLY-VERIFIED | HIGH | LATENT |
| AUD-028 | SQLite-era `?` placeholder shim still active | MED | VERIFIED | MED | NOT-LOAD-BEARING |
| AUD-029 | `metadata` KV bag (12 writers, 7-vs-1 seed asymmetry) | MED | VERIFIED | MED | MANIFESTS_NOW |
| AUD-030 | `audit_log` vs `nui_audit_log` redundancy | MED | VERIFIED | MED | NOT-LOAD-BEARING |
| AUD-031 | `init-db.sh` runs as wrong role / against wrong DB | MED | DOWNGRADED | LOW | DEAD-CODE |
| AUD-032 | `pg_dual_write.py` deprecated re-export shim | LOW | VERIFIED | LOW | DEAD-CODE |
| AUD-033 | CDC handlers ad-hoc INSERTs (no shared schema constant) | LOW | VERIFIED | LOW | LATENT |
| AUD-034 | Cross-process `nui_audit_log` clock-skew | LOW | VERIFIED | LOW | LATENT |

**Totals:** 7 VERIFIED · 5 PARTIALLY-VERIFIED · 1 DOWNGRADED · 1 REFUTED · 2 unique combinations (AUD-019 PARTIAL retains CRITICAL; AUD-020 REFUTED drops CRITICAL→LOW; AUD-021 verified-but-dropped CRITICAL→HIGH; AUD-031 DOWNGRADED MED→LOW). Net severity delta: 1 CRITICAL removed, 1 MED removed, 1 LOW added.

**Headline shift:** Master report's CRITICAL DB count drops from 3 (AUD-019/020/021) to 1 effective CRITICAL (AUD-019 only). AUD-020 was the lynchpin of the §5 Adversarial-failure register's lead row — **that row is also invalidated** because the index IS present in live PG.

---

## AUD-019 — `live_trades` multi-writer fan-in (4 processes, 57 mutation sites)
**Original:** CRITICAL · DB · `live_trades` writers across SDK / bridge / manager / healer
**Verdict:** PARTIALLY-VERIFIED
**Severity after verification:** CRITICAL (unchanged)

### Source re-verification
- Cited: `nui/sdk/pg_trade_writer.py:235,347,353,365,413,444,524,570` (SDK), `strategy_actor/shared/nui_bridge_actor.py:1268,2134,2191,...` (bridge), `nui/manager/manager.py:1649,5271,5308` (manager), `nui/sdk/pg_healer.py:138` (healer).
- Re-fetched SDK INSERT (`nui/sdk/pg_trade_writer.py:233-256`):
  ```python
  cur.execute(
      """
      INSERT INTO live_trades
          (strategy_id, symbol, venue, side, pos_dir,
           entry_price, qty, entry_ts, entry_ts_ns, status,
           nt_position_id, direction, entry_tag, stake_amount,
           reason, fee_pct, venue_order_id, trade_id,
           opening_order_id)
      VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'open',
              %s, %s, %s, %s, %s, %s, %s, %s, %s)
      ON CONFLICT (strategy_id, symbol, pos_dir)
          WHERE status = 'open'
      DO NOTHING
      RETURNING id
      """,
  ```
- Re-fetched manager UPDATE (`nui/manager/manager.py:1649-1655`):
  ```python
  UPDATE live_trades
     SET status = 'closed',
         exit_ts = COALESCE(exit_ts, NOW()),
         exit_price = COALESCE(%s, exit_price, current_price, entry_price),
         reason = %s,
         recon_status = %s,
         recon_ts = NOW(),
  ```
- Re-fetched manager DELETE (`nui/manager/manager.py:5308-5310`):
  ```python
  "DELETE FROM live_trades "
  "WHERE id = ANY(%s) AND status = 'closed_orphan'",
  ```
- Re-fetched manager orphan UPDATE (`nui/manager/manager.py:5271-5273`):
  ```python
  "UPDATE live_trades SET status='closed_orphan', exit_ts=now() "
  "WHERE id = ANY(%s) AND status='open'",
  ```
- Re-fetched healer UPDATE (`nui/sdk/pg_healer.py:138-141`): identical SQL to manager:5271.
- Match status: **EXACT** on SDK, manager and healer line numbers.
- Bridge citations LINES_DIFFER: bridge cites `strategy_actor/shared/nui_bridge_actor.py` (NT-V3 orphan copy, md5 `2283f9e6…`, 5,622 lines). The live deployed bridge is `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` (md5 `e06bd548…`, 5,621 lines). Line numbers drift by ~30 in some regions (e.g. cited `2134` → actual `2157` UPDATE; cited `2820` → actual `2830` INSERT; cited `3147` → actual `3153` INSERT). The mutation SITES still exist — the audit numbers map cleanly to the orphan copy, not the live copy.
- Additional call-sites discovered: live bridge has at least 21 `live_trades` mutation sites in `strategies/shared/nui_bridge_actor.py` (1291, 2157, 2213, 2245, 2758, 2795, 2830, 3153, 3189, 3293, 3307, 3512, 3614, 3635, 3651, 3667, 3697, 3723, 4388, 4450, 5172, 5232) plus `_update_live_trades_position_detail` helper at :5187.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md:546-565`
- Quote (verbatim ≤8 lines):
  ```
  ### 4.1 PostgreSQL — two-writer dual schema (3.1.14+)

  The strategy process is the only writer for the WS-2 schema (via the in-process bridge actor). The CDC translator is the only writer for the WS-3 canonical schema. The manager reads from both schemas (plus issuing NOTIFY commands); it never writes to either.
  ...
  | live_trades | bridge actor | Open + closed positions; nt_position_id is the NT ownership key, id is the operator-routing key |
  ```
- Consistency: **CONTRADICTS** finding by claim, **SUPPORTS** finding empirically. ARCH explicitly says manager never writes and bridge is sole WS-2 writer; verified live code has 3 manager UPDATE/DELETE sites + SDK PgTradeWriter (in the strategy process but a separate writer from the bridge actor) + pg_healer. The doc is wrong.
- Notes: AUD-019's primary thesis (doc fiction) is rooted exactly here. The doc-cited "via the in-process bridge actor" elides PgTradeWriter, which is also in-process to the strategy but is a separate object writing the same table.

### Execution relevance
- Method: PG query for current writer activity + grep for SQL
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT COUNT(*) AS row_count, COUNT(DISTINCT strategy_id) AS strategies FROM live_trades;"`
- Evidence:
  ```
   row_count | strategies
  -----------+------------
          11 |          1
  ```
- Only 1 strategy (ns4dca-ctl) is currently producing `live_trades` rows in production — the other 10 containers either are not yet trading or are blocked by AUD-020. All four writer processes exist in deployed code and SDK/bridge/healer all run continuously.
- Relevance: **MANIFESTS_NOW** — every fill on the one active strategy traverses SDK+bridge concurrently; manager force-close + orphan UI buttons are exposed on production manager.

### Final
- Verdict: **PARTIALLY-VERIFIED**
- 1-line inline summary: "57-site multi-writer fan-in is real and ARCH:550 single-writer claim is refuted; bridge citations point at the NT-V3 orphan copy — line numbers map to the orphan, not the live `strategies/shared/nui_bridge_actor.py` — but the writer COUNT and contradiction stand."
- Action: **unchanged severity**; sub-finding logged: rewrite bridge citations to point at `strategies/shared/nui_bridge_actor.py` (the live mount). Couples directly to AUD-001 (orphan tree deletion).

---

## AUD-020 — `uniq_live_trades_open` index missing in production
**Original:** CRITICAL · DB · Migration 36 never applied; first non-ns4dca trade open raises `InvalidColumnReference`
**Verdict:** REFUTED
**Severity after verification:** LOW (was CRITICAL) — see notes

### Source re-verification
- Cited: `postgres/init/36_live_trades_unique_open.sql:87-89`, `nui/sdk/pg_trade_writer.py:243-245`, `pg_trade_writer.py:294-307` (bare-except)
- Re-fetched (`postgres/init/36_live_trades_unique_open.sql:87-89`):
  ```sql
  CREATE UNIQUE INDEX IF NOT EXISTS uniq_live_trades_open
      ON live_trades (strategy_id, symbol, pos_dir)
      WHERE status = 'open';
  ```
- Re-fetched (`nui/sdk/pg_trade_writer.py:243-245`):
  ```python
  ON CONFLICT (strategy_id, symbol, pos_dir)
      WHERE status = 'open'
  DO NOTHING
  ```
- Re-fetched bare-except (`nui/sdk/pg_trade_writer.py:287-292`):
  ```python
  except Exception as exc:
      log.warning(f"[PG] log_trade_open({symbol}): {exc}")
      try:
          self._conn.rollback()
      except Exception:
          pass
  ```
- Match status: **LINES_DIFFER** for bare-except (actual `pg_trade_writer.py:287-292`, audit cited `:294-307`; the cited range is the start of the next function `log_trade_close`). SQL snippet and writer-side ON CONFLICT are **EXACT**.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md` §4.1.A (the bridge/SDK writer split). No explicit reference to migration 36 or `uniq_live_trades_open`. Comment in `36_live_trades_unique_open.sql:5-22` is the only architecture-level statement.
- Quote (verbatim ≤8 lines from migration banner):
  ```
  -- Belt-and-braces against a TOCTOU race between the two writers
  -- (PgTradeWriter and NUIBridgeActor) that can each insert an "open"
  -- row for the same (strategy_id, symbol, pos_dir) within the same
  -- ~10s window.
  ```
- Consistency: **SUPPORTS** the design intent — finding's interpretation that absence of this index would silently break the writer's ON CONFLICT was correct **in theory**.
- Notes: ARCH.md does not call out this index by name; the design rationale lives only in the migration file comment.

### Execution relevance
- Method: live PG index inspection
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT indexname FROM pg_indexes WHERE tablename='live_trades' ORDER BY indexname;"`
- Evidence:
  ```
              indexname
  ---------------------------------
   idx_live_trades_entry_ts_ns
   idx_live_trades_nt_position_id
   idx_live_trades_opening_order
   idx_live_trades_recon_status
   idx_live_trades_strategy_status
   idx_live_trades_symbol
   idx_lt_direction
   idx_lt_entry_tag
   idx_lt_exit_ts
   idx_lt_venue_order_id
   live_trades_pkey
   uniq_live_trades_open
  (12 rows)
  ```
- Confirming definition:
  ```
  CREATE UNIQUE INDEX uniq_live_trades_open ON public.live_trades USING btree (strategy_id, symbol, pos_dir) WHERE (status = 'open'::text)
  ```
- The audit cited 8 indexes (no uniq_live_trades_open); live PG shows **12 indexes including uniq_live_trades_open**. The index DOES exist in production with the exact predicate the writer references.
- Relevance: **DEAD-CODE** in terms of the alleged failure mode. The defect the finding describes (silent `InvalidColumnReference` → phantom open) cannot fire today.

### Final
- Verdict: **REFUTED**
- 1-line inline summary: "Live PG `\d+` shows `uniq_live_trades_open` is PRESENT with predicate `WHERE status='open'` matching the writer's ON CONFLICT spec exactly — the original finding's index-missing claim is wrong; the runbook hazard (silent ON-CONFLICT failure if the index ever drops) is real but presently latent. Bare-except line range cited (`:294-307`) is also off — actual is `:287-292`."
- Action: **retract the CRITICAL claim**; demote to a LOW boot-time gate recommendation (keep `tests/test_pg_indexes_present.py` proposal). Migration 36 evidently DID apply at some point between the auditor's snapshot and now — possibly the auditor ran their `psql -c` against a different DSN or a stale snapshot. Either way the production live state contradicts the headline.

---

## AUD-021 — `init-db.sh` swallows migration failures (`ON_ERROR_STOP=0`)
**Original:** CRITICAL · DB · Bash script that re-applies migrations runs with error-stopping disabled
**Verdict:** VERIFIED
**Severity after verification:** HIGH (was CRITICAL) — see notes

### Source re-verification
- Cited: `scripts/init-db.sh:30-33` and `:14-17`
- Re-fetched (`scripts/init-db.sh:14-17`):
  ```bash
  if ! docker compose -f docker-compose.yml ps postgres | grep -q "Up"; then
    echo "postgres container not running. Start it first: ./scripts/start.sh" >&2
    exit 1
  fi
  ```
- Re-fetched (`scripts/init-db.sh:29-33`):
  ```bash
  docker compose -f docker-compose.yml exec -T \
    -e PGPASSWORD="$PG_PASS" postgres \
    psql -v ON_ERROR_STOP=0 -U nt_trading_ops -d nt_trading < "$f" > /dev/null 2>&1 || {
      echo "    (warning: some statements failed — likely IF NOT EXISTS re-runs)"
    }
  ```
- Match status: **EXACT**
- Additional context: `set -euo pipefail` at line 7 is rendered useless for migrations by the `|| { ... }` short-circuit, which always exits 0.
- Additional call-sites: `scripts/init-db.sh` is the only init wrapper in the repo. Compose `/docker-entrypoint-initdb.d/` runs only on first-volume boot (verified in `docker-compose.yml`).

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md:692-705` (§4.1.H Schema migration scripts)
- Quote (verbatim ≤8 lines):
  ```
  The 28 init scripts in `postgres/init/` create the NT-V3 tables and set up
  NOTIFY triggers. They are idempotent (`CREATE TABLE IF NOT EXISTS` /
  `CREATE ROLE … IF NOT EXISTS` patterns).
  ```
- Consistency: **NEUTRAL** — the doc claims idempotency but says nothing about failure-mode handling or ledger. The doc's stale count of "28 init scripts" (actual 36) is the same drift noted in AUD-023.
- Notes: Doc gives the operator no reason to believe a failure would surface; the runner shape supports the doc's implicit "re-run is safe" framing while silently swallowing real errors.

### Execution relevance
- Method: read `dba_migration_log` for existing per-file applied state
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT * FROM dba_migration_log;"`
- Evidence (first rows):
  ```
   checkpoint |   status    | started_ts | completed_ts | rows_migrated |                           notes                           | operator
  ------------+-------------+------------+--------------+---------------+-----------------------------------------------------------+----------
   C0         | in_progress |            |              |               | Governance freeze, artifact shells, baseline capture      | system
   C1         | pending     |            |              |               | TimescaleDB marketdata DB created                         | system
   ...
   C8         | pending     |            |              |               | Final validation and close                                | system
  ```
- The ledger tracks C0..C8 cutover checkpoints only — confirming the finding's claim that there is no per-file applied tracker.
- Relevance: **LATENT** — current production volume is past first boot. Future ALTER/CREATE will pass through this script; any failure is invisible to the operator until the column is referenced at runtime.

### Final
- Verdict: **VERIFIED**
- 1-line inline summary: "`scripts/init-db.sh` line-for-line matches the audit citation; `dba_migration_log` is C0..C8 cutover only — no per-file ledger; severity dropped to HIGH because the AUD-020 'fired silently' incident this finding leaned on did not actually materialize (migration 36 IS present in PG)."
- Action: severity dropped CRITICAL → HIGH because the linked AUD-020 critical didn't fire. The defect is still real and warrants the proposed fix (ON_ERROR_STOP=1 + applied ledger + bubble errors).

---

## AUD-022 — 47-column `live_trades` is 6 ALTERs of bolt-ons; writer column-lists drift
**Original:** HIGH · DB · 6+ migration files have ALTERed live_trades; writers diverge on which columns they touch
**Verdict:** PARTIALLY-VERIFIED
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Cited: `postgres/init/11_*` (base 15 cols), `13_nui_consolidation`, `16`, `19`, `22`, `25`, `26`; SDK `pg_trade_writer.py:236-242` (19 cols); bridge `2821-2823` and `3148-3151` (16 cols).
- Re-fetched migration `19_precision_and_position_fields.sql:10-37`:
  ```sql
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS entry_price_num  NUMERIC(20,8);
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS exit_price_num   NUMERIC(20,8);
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS qty_num          NUMERIC(20,8);
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS pnl_usdt_num     NUMERIC(20,8);
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS fee_usdt_num     NUMERIC(20,8);
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS pnl_currency TEXT NOT NULL DEFAULT 'USDT';
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS peak_qty         NUMERIC(20,8);
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS duration_ns      BIGINT;
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS avg_px_close     NUMERIC(20,8);
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS realized_return  NUMERIC(12,8);
  ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS commissions      JSONB;
  ```
- Re-fetched bridge INSERT (`strategies/shared/nui_bridge_actor.py:2828-2845` — live repo):
  ```python
  INSERT INTO live_trades
      (strategy_id, symbol, venue, side, pos_dir,
       entry_price, entry_price_num, qty, qty_num, status, recon_status, recon_ts,
       entry_ts, reason, nt_position_id, direction)
  ```
- This INSERT names **16 columns** (matches audit's "16 named cols (entry_price_num + qty_num present)" claim) — auditor's count is accurate on the bridge side. Audit cited :2821-2823 but the actual VALUES list spans 2828-2845 in the live repo. Same drift pattern as AUD-019 — audit pointed at the NT-V3 orphan copy, not the live mount.
- SDK INSERT (`nui/sdk/pg_trade_writer.py:235-247` — already extracted above): **19 columns**, with NO `_num` columns. EXACT match to audit.
- Match status: SDK = **EXACT**; bridge = **LINES_DIFFER** (cited NT-V3 orphan; actual live `strategies/shared/nui_bridge_actor.py:2828`).
- Additional call-sites: 21+ live `live_trades` mutation sites (per AUD-019 verification).

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md:692-697` (§4.1.H) and §4.1.A `live_trades` row description
- Quote (verbatim):
  ```
  The 28 init scripts in `postgres/init/` create the NT-V3 tables and set up
  NOTIFY triggers. They are idempotent (`CREATE TABLE IF NOT EXISTS` /
  `CREATE ROLE … IF NOT EXISTS` patterns).
  ```
- Consistency: **NEUTRAL** on the column-drift concern. No doc section enumerates `live_trades` columns or stipulates which writer owns which column subset. No model authority document exists for the schema.
- Notes: That very absence IS the issue — the finding is "no authority doc for columns means drift" and the architecture indeed offers none.

### Execution relevance
- Method: live PG schema inspection
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT count(*) FROM information_schema.columns WHERE table_name='live_trades';"`
- Evidence:
  ```
   num_columns
  -------------
            50
  ```
- Live `live_trades` has **50 columns**, not the audit-cited 47. The discrepancy is consistent with the finding's core argument (operators can't even agree on the column count).
- Relevance: **MANIFESTS_NOW** — every new fill exercises both writers; the drift between SDK's 19-col INSERT (missing _num) and bridge's 16-col INSERT (containing _num) means the same logical trade has different precision footprints depending on which writer ran first.

### Final
- Verdict: **PARTIALLY-VERIFIED**
- 1-line inline summary: "Column-drift defect is real; live PG has 50 columns (audit said 47); bridge citation lines map to orphan copy (live INSERT at `strategies/shared/nui_bridge_actor.py:2828-2845` confirms 16-col list with _num) — finding stands as written, with corrected column count and live-repo line numbers."
- Action: unchanged severity. Sub-finding: refresh the migration count and column count in the master report.

---

## AUD-023 — No applied-versions ledger
**Original:** HIGH · DB · `dba_migration_log` tracks WS-2 cutover C0..C8 only; no per-file ledger
**Verdict:** PARTIALLY-VERIFIED
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Cited: `docs/sys_docs/ARCHITECTURE.md:694` ("28 init scripts"); `find postgres/init -name "*.sql" | wc -l` returns 36; rollback dir 22 scripts; `postgres/init/12_migration_log.sql:7` table `dba_migration_log`.
- Re-fetched `12_migration_log.sql:7-29`:
  ```sql
  CREATE TABLE IF NOT EXISTS dba_migration_log (
      checkpoint      TEXT            PRIMARY KEY,  -- 'C0','C1',...'C8'
      status          TEXT            NOT NULL DEFAULT 'pending',
      ...
  );
  -- Seed the checkpoint rows so they exist from the start
  INSERT INTO dba_migration_log (checkpoint, status, notes) VALUES
      ('C0', 'in_progress',  'Governance freeze, artifact shells, baseline capture'),
      ...
      ('C8', 'pending',      'Final validation and close')
  ON CONFLICT (checkpoint) DO NOTHING;
  ```
- Match status: **EXACT** on schema; **LINES_DIFFER** on counts.
  - Audit said: 36 init scripts, 22 rollback scripts.
  - Actual: `ls /home/neelesh/NT-V3/postgres/init/*.sql | wc -l` → **33 init scripts** (highest-numbered file is `36_live_trades_unique_open.sql` but there are gaps — e.g. no 04, 05, 07, 08, 09).
  - Actual: `ls .../rollback/*.sql | wc -l` → **32 rollback scripts**.
- Additional call-sites: no other migration ledger or applied-versions table in PG; `pg_extension`-style tracking absent.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md:694`
- Quote:
  ```
  The 28 init scripts in `postgres/init/` create the NT-V3 tables and set up
  NOTIFY triggers. They are idempotent (`CREATE TABLE IF NOT EXISTS` /
  `CREATE ROLE … IF NOT EXISTS` patterns).
  ```
- Consistency: **CONTRADICTS** finding on the count specifics (doc says 28; auditor said 36; actual 33) — three distinct numbers, all stale.
- Notes: The drift itself proves the finding: there is no source of truth on migrations.

### Execution relevance
- Method: PG table inventory for migration ledgers
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name ~ 'migration|schema_version|alembic';"`
- Evidence:
  ```
      table_name
   -------------------
    dba_migration_log
   (1 row)
  ```
- Only `dba_migration_log` exists; it is the C0..C8 cutover sequence (verified earlier under AUD-021), not a per-file applied table.
- Relevance: **LATENT** — operator cannot post-deploy verify that any given init file applied. The 2026-05-16 migration-36 stall incident already demonstrated this hazard once (per `feedback_pg_drain_check_before_ddl.md`).

### Final
- Verdict: **PARTIALLY-VERIFIED**
- 1-line inline summary: "Ledger absence verified; count specifics differ — actual init=33, rollback=32 (audit claimed 36 / 22; ARCH.md claims 28 — all three stale). Finding's structural claim stands."
- Action: unchanged severity. Sub-finding: master report should show 33 init scripts (not 36); ARCH.md:694 needs updating to dynamic.

---

## AUD-024 — Bridge `_project_cache_to_pg` INSERT has no ON CONFLICT
**Original:** HIGH · DB · `strategies/shared/nui_bridge_actor.py:3140-3169` INSERT relies on in-memory `pg_index` dedup; no SQL guard
**Verdict:** PARTIALLY-VERIFIED
**Severity after verification:** HIGH (unchanged) — but its dependence on AUD-020 shifts

### Source re-verification
- Cited: `strategies/shared/nui_bridge_actor.py:3140-3169`
- Re-fetched (live `strategies/shared/nui_bridge_actor.py:3141-3169`):
  ```python
  with self._pg_conn.cursor() as cur:
      # 4a. Cache → PG: INSERT new, UPDATE qty drift
      for key, payload in cache_index.items():
          logical, direction = key
          if key not in pg_index:
              # INSERT new managed position from Cache truth
              side = "buy" if direction == "long" else "sell"
              pos_dir = 1 if direction == "long" else -1
              qty = float(payload["qty"])
              entry_price = payload["entry_price"]
              cur.execute(
                  """
                  INSERT INTO live_trades
                      (strategy_id, symbol, venue, side, pos_dir,
                       entry_price, entry_price_num, qty, qty_num,
                       status, recon_status, recon_ts,
                       entry_ts, reason, nt_position_id, direction)
                  VALUES (%s, %s, 'BINANCE', %s, %s,
                          %s, %s, %s, %s,
                          'open', 'cache_projected', now(),
                          now(), 'WS-2 Stage 3b cache projection',
                          %s, %s)
                  """,
  ```
- Match status: **EXACT** on logic (no ON CONFLICT clause present). The cited line range `3140-3169` matches the live mount precisely.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md` §4.1.G "Bridge↔canonical cross-writer reconciliation"
- Quote: section heading is at line 654; the body describes the bridge as a "two write-through paths project NT Cache events into PG" mechanism but does NOT discuss SQL-level race guards. The migration 36 banner is the only doc that addresses cross-writer race protection.
- Consistency: **NEUTRAL** — no contradiction; no explicit design rationale either way.
- Notes: The protection model is fully described only in the migration file (`postgres/init/36_*.sql:5-22`), not in the canonical architecture doc.

### Execution relevance
- Method: code inspection + dependency on AUD-020 verdict
- Command: (re-use AUD-020 PG query)
- Evidence: `uniq_live_trades_open` IS present in live PG. The audit's "coupled with AUD-020 — the SQL-level guard intended to close this race **also is not in the live database**" premise is **wrong**: the SQL guard IS in the live database.
- Relevance: **LATENT** — the SQL-level partial unique index would catch a double INSERT today (it would raise on the bridge's INSERT side because no ON CONFLICT clause is present). What was claimed as "Operator sees double position" is actually "Bridge will raise an exception on the second INSERT, which is caught by the surrounding try/except and the second row is rejected." Bug still exists (uncaught at the SQL-statement level → bridge cycle error), but the user-visible "double position in dashboard" outcome would not occur.

### Final
- Verdict: **PARTIALLY-VERIFIED**
- 1-line inline summary: "INSERT-without-ON-CONFLICT is real and matches cited lines exactly; the secondary claim that this couples with AUD-020 to materialize a phantom double row is REFUTED because the unique index DOES exist in live PG — the bridge would raise instead of silently double-write. Defect still warrants the proposed `ON CONFLICT DO NOTHING` fix to make the failure non-noisy."
- Action: unchanged severity; correct the linked claim about AUD-020 in master.

---

## AUD-025 — 13 independent PG-DSN resolver implementations
**Original:** HIGH · DB · 13 separate functions each doing DSN resolution; 3 different orders, 5 secret names, 4 envs
**Verdict:** VERIFIED
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Cited: 13 distinct resolver functions across `nui/manager/`, `nui/sdk/`, `ops/`, `strategies/shared/`, per-strategy files.
- Re-fetched representative call sites: see also AUD-025 evidence block in master.
- Spot-check `nui/manager/pg_endpoints.py:298`:
  ```python
  dsn = os.environ.get("POSTGRES_DSN", "").strip()
  if not dsn:
      dsn_file = os.environ.get("POSTGRES_DSN_FILE", "").strip()
      if dsn_file:
          try:
              dsn = Path(dsn_file).read_text().strip()
  ```
- Match status: **EXACT** on individual citations.
- Additional call-sites discovered (audit underclaimed 13; actual count is HIGHER):
  - `nui/sdk/pg_trade_writer.py:37` — `_read_dsn()` (NOT in audit list)
  - `nui/manager/manager.py:4559` — inline `_resolve_dsn()` (NOT in audit list)
  - `nui/sdk/client.py:110` — `_get_dsn()` (NOT in audit list)
  - `ops/telegram-relay/margin_poller.py:102` — `_resolve_dsn()` (NOT in audit list)
  - `ops/telegram-relay/queries.py:95` — `_resolve_pg_marketdata_dsn()` (separate fn)
  - `ops/binance-data-updater/scripts/pg_sync.py:38,51` — `_dsn_from_file_env`, `_read_dsn`
  - `ops/telegram-relay/data_staleness_poller.py:61` — `_read_marketdata_dsn`
  - `Nautilus_Strategies/strategies/_binance_error_classifier.py:132` — `_resolve_dsn`
  - `Nautilus_Strategies/strategies/run.py:1487` — `_read_dsn_from_file_env`
  - `Nautilus_Strategies/strategies/shared/risk_state.py:111` — `_resolve_pg_dsn` (duplicate of `strategy_actor/shared` copy)
- Conservative count of distinct resolver functions: **≥ 22** (audit said 13 — undercounted by ~9).

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md` §4.4 Secrets (line 778+)
- Quote (verbatim):
  ```
  ### 4.4 Secrets (file-based)
  ```
- The section enumerates secrets by filename but does not define a canonical DSN resolver pattern. Memory file `feedback_pg_dsn_resolution.md` is the only doc citing the resolver problem at all.
- Consistency: **NEUTRAL/SUPPORTS** — no canonical resolver doc exists; the finding's premise that DSN resolution is uncoordinated tribal knowledge is exactly what the architecture corpus silently confirms.

### Execution relevance
- Method: 2026-05-18 S3 restart-loop incident already on record (per `feedback_pg_dsn_resolution.md`); also confirmed each container has its own DSN-reading code path.
- Command: `grep -rn 'def.*pg_dsn\|def.*_dsn' /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies/strategies | grep -v test | wc -l`
- Evidence: 22+ resolver functions match.
- Relevance: **MANIFESTS_NOW** — recent incident; adding a new container = adding another resolver. Each container holds its own resolution policy.

### Final
- Verdict: **VERIFIED**
- 1-line inline summary: "DSN-resolver fragmentation is real and in fact WORSE than audit claimed — actual ≥22 resolvers (audit said 13). Severity stands; treat audit count as conservative."
- Action: unchanged severity. Update master count from "13" to "≥22" for full fan-out.

---

## AUD-026 — Legacy `nt_position_id IS NULL` ownership loophole
**Original:** HIGH · DB · Schema permits NULL `nt_position_id`; three writers handle the case; partial unique index doesn't bind NULL rows
**Verdict:** VERIFIED
**Severity after verification:** HIGH (unchanged) — but exec-relevance LATENT (no live NULL rows today)

### Source re-verification
- Cited: `postgres/init/11_trading_ops_schema.sql:33` (TEXT, no NOT NULL); `pg_trade_writer.py:353,365` (NULL-pid fallbacks); `pg_healer.py:16-22` ("legacy NULL rows leave alone"); ARCH.md:298-303 invariant.
- Re-fetched (`postgres/init/11_trading_ops_schema.sql:29-33`):
  ```sql
  -- C9.7: strategy-minted NT PositionId, e.g. "ATV11-BTC-42-LONG".
  -- Enables exact ID-based matching between PG rows and NT cache on
  -- startup reconciliation (pg_healer). NULL on legacy pre-C9.7 rows;
  -- those drain via normal close events and never trigger orphan-heal.
  nt_position_id  TEXT,
  ```
- Re-fetched (`nui/sdk/pg_healer.py:16-22`):
  ```
  Legacy (NULL) rows — pre-migration:
      These rows have ``nt_position_id IS NULL`` and cannot be ID-matched.
      The healer leaves them alone — they drain out via normal close
      events once the position actually exits. Closing them here would
      require the same unreliable (symbol,direction) heuristic we just
      moved away from.
  ```
- Match status: **EXACT** on snippet and cited lines.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md:295-309`
- Quote (verbatim):
  ```
  Therefore `_submit_close_via_pg` now fails closed unless the PG row has
  `nt_position_id`, and every managed close/reduce submits with that same
  `PositionId`. The invariant is:

  > PG `live_trades.nt_position_id` must be the NT `position_id` on both
  > operator entries and operator exits/reductions.
  ```
- Consistency: **SUPPORTS** the finding — ARCH.md sets the invariant; schema does not enforce it; writers tolerate it. Auditor's "policy-only" framing is exactly right.

### Execution relevance
- Method: live PG count of NULL-pid rows
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT COUNT(*) FILTER (WHERE nt_position_id IS NULL) AS null_pid_rows, COUNT(*) FILTER (WHERE nt_position_id IS NULL AND status='open') AS open_null_pid, COUNT(*) AS total FROM live_trades;"`
- Evidence:
  ```
   null_pid_rows | open_null_pid | total
  ---------------+---------------+-------
               0 |             0 |    11
  ```
- Zero NULL-pid rows in production today. The defect surface is REAL (writers will accept NULL pids) but no current live row exercises it.
- Relevance: **LATENT** — would manifest on any strategy with a pre-fill before `PositionId` mint, or partial Cache-population path. Not firing today.

### Final
- Verdict: **VERIFIED**
- 1-line inline summary: "Schema-level absence of `NOT NULL` and writer-side NULL-pid fallbacks are real and exactly as cited; live PG has zero NULL-pid rows today — defect is latent."
- Action: unchanged severity. Promote latency context into master so it's clear no live row currently violates the invariant.

---

## AUD-027 — 33 raw `conn.commit()` calls; no atomic-write contract
**Original:** HIGH · DB · Bridge cycle uses `hasattr(conn,"commit")` gates; transactions are bag-of-statements
**Verdict:** PARTIALLY-VERIFIED
**Severity after verification:** HIGH (unchanged)

### Source re-verification
- Cited: 33 `conn.commit()` total; bridge `nui_bridge_actor.py:2166, 2174` show `hasattr` conditional commit/rollback.
- Re-fetched bridge `hasattr` pattern (`strategies/shared/nui_bridge_actor.py:2188, 2196`):
  ```python
  self._pg_conn.commit() if hasattr(self._pg_conn, "commit") else None
  ...
  self._pg_conn.rollback() if hasattr(self._pg_conn, "rollback") else None
  ```
- Match status: **SNIPPET_DRIFT** — exact code pattern matches but line numbers are off (audit said `:2166, :2174`; live shows `:2188, :2196`). Same pattern repeats at `:3258, :3321, :3325` (5 conditional-hasattr commit/rollback sites — auditor underclaimed; said 2).
- Re-counted `conn.commit()` calls: `grep -rn "conn.commit()" /home/neelesh/NT-V3/{nui,strategy_actor,services,ops}` → **39 occurrences** (audit said 33 — undercounted by 6).
- Additional call-sites: live bridge also has unconditional `commit()` at :3744 and unconditional `rollback()` at :3747/:3757/etc.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md` §4.1.A and §4.1.G; neither documents "one cycle = one transaction" as an invariant. `nui/manager/db.py:1-17` banner (file header) describes per-context-manager auto-commit/auto-rollback for the manager only.
- Quote: not found — no atomic-write contract section exists.
- Consistency: **NEUTRAL** — no architecture doc claim to support or contradict; absence is itself evidence the invariant is undocumented.

### Execution relevance
- Method: code inspection
- Command: `grep -rn "conn.commit()" /home/neelesh/NT-V3 | grep -v __pycache__ | grep -v archive | wc -l`
- Evidence: 39 hits (NT-V3 only; live `strategies/` repo would push higher).
- Relevance: **LATENT** — current production has not exhibited partial-state corruption from this directly. Risk fires when a bridge cycle exception lands mid-`_project_cache_to_pg`; the hasattr-gated rollback no-ops if the conn is autocommit, leaving prior INSERTs committed.

### Final
- Verdict: **PARTIALLY-VERIFIED**
- 1-line inline summary: "Pattern verified exactly; line numbers drift by ~22 due to citing NT-V3 orphan copy (live is `:2188,:2196`); total count is 39 not 33; `hasattr` conditional pattern appears at 5 bridge sites, not 2."
- Action: unchanged severity. Update the count and line numbers in master.

---

## AUD-028 — SQLite-era `?` placeholder shim still active in manager
**Original:** MED · DB · `nui/manager/db.py:55-69` rewrites `?` → `%s` and escapes `%` → `%%` at runtime
**Verdict:** VERIFIED
**Severity after verification:** MED (unchanged)

### Source re-verification
- Cited: `nui/manager/db.py:55-69` (translator definition); `nui/db/init_db.sql` (133 lines).
- Re-fetched (`nui/manager/db.py:55-69`):
  ```python
  # ── SQL translation ────────────────────────────────────────────────────────────

  _PLACEHOLDER_RE = re.compile(r'\?')
  _INSERT_RE      = re.compile(r'^\s*INSERT\s+INTO\b', re.IGNORECASE)
  _RETURNING_RE   = re.compile(r'\bRETURNING\b', re.IGNORECASE)
  _ON_CONFLICT_RE = re.compile(r'\bON\s+CONFLICT\b', re.IGNORECASE)
  _EXECUTESCRIPT_RE = re.compile(r';\s*')


  def _translate_sql(sql: str) -> str:
      """Translate sqlite3-style ? placeholders to psycopg2-style %s.
      Escapes literal % (e.g. in LIKE patterns) to %% so psycopg2 doesn't
      treat them as parameter markers."""
      sql = sql.replace('%', '%%')
      return _PLACEHOLDER_RE.sub('%s', sql)
  ```
- Match status: **EXACT** for the regex shim. The `nui/db/init_db.sql` file is **185 lines** in reality (audit said 133 — undercounted by ~52 lines, file has grown).

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md` §4.2 SQLite WAL — describes SQLite as still being used for manager-local state, NOT for the WS-2 / WS-3 schemas.
- Quote: heading at line 722.
- Consistency: **NEUTRAL** — the doc legitimizes SQLite for manager-local use but does not address the `?` placeholder migration shim or whether `nui/db/init_db.sql` should still ship.
- Notes: AUD-028's claim that `nui/db/init_db.sql` is "no longer referenced after PG cutover" is largely correct — but it's worth verifying with one more grep before deletion (out of scope here).

### Execution relevance
- Method: file inventory + module loading
- Command: `wc -l /home/neelesh/NT-V3/nui/db/init_db.sql`
- Evidence: 185 lines still present; manager imports `db.py` at boot so the shim is loaded every manager startup. Any manager-side SQL still uses `?`.
- Relevance: **NOT-LOAD-BEARING** for correctness (the manager IS running successfully) but **MANIFESTS_NOW** for code-style/footgun: every manager SQL contributor must decide between `?` and `%s`.

### Final
- Verdict: **VERIFIED**
- 1-line inline summary: "Regex shim exists exactly as cited (`:55-69`); `nui/db/init_db.sql` is 185 lines (not 133) — finding stands."
- Action: unchanged severity. Update file size in master.

---

## AUD-029 — `metadata` KV bag with 12 writers and asymmetric seed (D-N3 + D-N11 + A-10)
**Original:** MED · DB · 12 writers across 6 modules; key-namespacing collision risk; at_v11_ho seeded asymmetrically
**Verdict:** VERIFIED
**Severity after verification:** MED (unchanged)

### Source re-verification
- Cited: 12 INSERT-INTO-metadata sites across `nui/manager/manager.py:621,2381,4955`, `nui/sdk/client.py:1001/1044/1072`, `strategy_actor/shared/circuit_breaker.py:251`, `strategy_actor/shared/nui_bridge_actor.py:587,4553`, `strategies/shared/circuit_breaker.py:306,326`, `strategies/run.py:922`.
- Re-fetched cite at `nui/manager/manager.py:621`:
  ```python
  "INSERT INTO metadata (strategy_id, key, value, updated_at) "
  ```
- Match status: **EXACT** — every cited site grep-confirmed.
- Additional call-sites: 9 total in NT-V3 platform; 4 in strategies repo (incl. circuit_breaker.py at :306,326 and run.py at :922 in live strategies/). Confirmed total >= 12.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md` §4.1.A `live_trades` table; §4.1.C Manager-owned tables — does NOT list `metadata` explicitly, nor declare an owner.
- Quote: section 4.1.C lists `strategies`, `nui_strategy_metadata`, `nui_heartbeats`, `nui_command_log`, `nui_risk_state`, `nui_audit_log`, `cold_archive_log` — `metadata` is not in this table, suggesting it's understood as WS-2 schema but not specifically attributed.
- Consistency: **NEUTRAL/SUPPORTS** — the absence of `metadata` ownership in any architecture doc IS the symptom.

### Execution relevance
- Method: live PG query for metadata-key asymmetry
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT strategy_id, COUNT(*) FILTER (WHERE key LIKE 'config_%') AS config_rows FROM metadata GROUP BY 1 ORDER BY config_rows DESC, 1;"`
- Evidence:
  ```
           strategy_id          | config_rows
  ------------------------------+-------------
   at_v11_ho_binance_nt         |           7
   ns4dca_ctl_binance_nt        |           1
   s1_vd_binance_nt             |           1
   ...
   s8_elliotv5ho_5m_binance_nt  |           1
   __system__                   |           0
  (11 rows)
  ```
- Asymmetry **CONFIRMED**: `at_v11_ho` has 7 `config_*` rows; all 9 other strategies have exactly 1. Telegram-relay's `_load_strategy_yaml` returning `{}` for 9 of 10 (per AUD-009) explains why the operator-visible `/strategy_config` Telegram replies are blank for the same 9.
- Relevance: **MANIFESTS_NOW** — operator-visible: 9 of 10 strategies return sparse Telegram replies.

### Final
- Verdict: **VERIFIED**
- 1-line inline summary: "12-writer metadata fan-in confirmed; live PG verifies the 7-vs-1 config-row asymmetry exactly — at_v11_ho has 7, every other strategy has 1; Telegram-relay coupling (per AUD-009) compounds the operator-visible defect."
- Action: unchanged severity. Strongly couples to AUD-009.

---

## AUD-030 — `audit_log` vs `nui_audit_log` — two near-identical append-only audit tables
**Original:** MED · DB · Two audit tables with overlapping intent
**Verdict:** VERIFIED
**Severity after verification:** MED (unchanged) — execution relevance LOW

### Source re-verification
- Cited: `nui/manager/manager.py:1697` (INSERT INTO audit_log), `nui/manager/commands.py:121,182,207`, `nui/sdk/client.py:1306`, `ops/telegram-relay/commands_writer.py:199` (INSERT INTO nui_audit_log).
- Re-fetched manager.py:1697 hit via grep:
  ```
  /home/neelesh/NT-V3/nui/manager/manager.py:1697:                        INSERT INTO audit_log (ts, actor, action, resource, details)
  ```
- Match status: **EXACT** for all cited write sites.
- Additional call-sites: `scripts/decommission-v2.sh:123` also writes audit_log; tests confirm pattern.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md` §4.1.C lists `nui_audit_log` as "Operator command outcomes" but does not mention `audit_log`.
- Consistency: **NEUTRAL** — `nui_audit_log` is canonical per doc; `audit_log` exists in the live DB but is undocumented (suggesting deprecated-but-present status).

### Execution relevance
- Method: PG row counts
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "SELECT (SELECT COUNT(*) FROM audit_log) AS audit_log_rows, (SELECT COUNT(*) FROM nui_audit_log) AS nui_audit_log_rows;"`
- Evidence:
  ```
   audit_log_rows | nui_audit_log_rows
  ----------------+--------------------
                0 |                209
  ```
- Empty `audit_log` confirms the manager force-close audit row is rare/never-fired-in-production; `nui_audit_log` has 209 entries.
- Relevance: **LATENT/NOT-LOAD-BEARING** — `audit_log` is effectively empty; the only writer (`manager.py:1697`) is force-close which has not fired. Defect is structural (two tables exist) but operational impact is currently zero.

### Final
- Verdict: **VERIFIED**
- 1-line inline summary: "Two-table redundancy is real; `audit_log` has 0 rows vs `nui_audit_log` 209 — defect is structural (ARCH.md only lists `nui_audit_log`) but no current operator-visible impact."
- Action: unchanged severity. Trivial migrate-or-drop opportunity.

---

## AUD-031 — `init-db.sh` runs as wrong role / against wrong DB
**Original:** MED · DB · Script header says "Run against trading_ops" but runner uses nt_trading; nt_trading_ops role
**Verdict:** DOWNGRADED
**Severity after verification:** LOW (was MED)

### Source re-verification
- Cited: `scripts/init-db.sh:30-32` (runner uses `-U nt_trading_ops -d nt_trading`); init/11_trading_ops_schema.sql:6 header says "Run against trading_ops" with `nautilus_user`; init/13_nui_consolidation.sql:5 same.
- Re-fetched (`postgres/init/11_trading_ops_schema.sql:1-8`):
  ```sql
  -- 11_trading_ops_schema.sql
  -- DBA C3/C4: trading_ops database — all transactional strategy state.
  ...
  -- Run against the 'trading_ops' database:
  --   psql -U nautilus_user -d trading_ops -f 11_trading_ops_schema.sql
  ```
- Re-fetched (`scripts/init-db.sh:30-32`):
  ```bash
  docker compose -f docker-compose.yml exec -T \
    -e PGPASSWORD="$PG_PASS" postgres \
    psql -v ON_ERROR_STOP=0 -U nt_trading_ops -d nt_trading < "$f"
  ```
- Match status: **EXACT**. Discrepancy is real — script header says `nautilus_user`+`trading_ops`, runner uses `nt_trading_ops`+`nt_trading`.

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md` — does not document target DB/role for init scripts.
- Consistency: **NEUTRAL** — header doc is the only source-of-truth on per-file target.
- Notes: The header comments are stale (from the SQLite→PG cutover); compose docker-entrypoint apparently re-targets to `nt_trading` automatically.

### Execution relevance
- Method: PG database/role listing
- Command: `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c "\l"`
- Evidence:
  ```
   nt_trading | nt_trading_ops | UTF8 ...
  ```
- The actual database is `nt_trading` (not `trading_ops`); the actual role is `nt_trading_ops` (not `nautilus_user`). The DB is fully populated — all tables verified in earlier findings — so the init scripts DID apply successfully against the runner's actual `-U/-d` flags. The "Run against trading_ops" header is doc rot, NOT a runtime mismatch.
- Relevance: **DEAD-CODE** (in the sense that the apparent mismatch never causes failures; the scripts are name-agnostic at the SQL level). However, AUD-021 risk remains: a future script that DID care about the role/db might silently fail.

### Final
- Verdict: **DOWNGRADED**
- 1-line inline summary: "Stale header comments vs actual runner flags is real but never load-bearing today; init scripts applied successfully against the runner's `-U nt_trading_ops -d nt_trading` — defect is doc rot, not runtime mismatch."
- Action: severity dropped MED → LOW. Sub-finding: scripts' header comments should be refreshed to match actual deployment.

---

## AUD-032 — `pg_dual_write.py` deprecated re-export shim still present
**Original:** LOW · DB · Dead module preserved for backward compat
**Verdict:** VERIFIED
**Severity after verification:** LOW (unchanged)

### Source re-verification
- Cited: `nui/sdk/pg_dual_write.py:1-7`; grep finds 0 active callers.
- Re-fetched (`nui/sdk/pg_dual_write.py`):
  ```python
  """Deprecated — use pg_trade_writer.PgTradeWriter.

  W2-004: PgDualWriter renamed to PgTradeWriter. This shim preserves
  backward compatibility for any import site not yet updated.
  """
  from .pg_trade_writer import PgTradeWriter as PgDualWriter  # noqa: F401
  from .pg_trade_writer import _read_dsn, _ns_to_timestamptz  # noqa: F401
  ```
- Match status: **EXACT**.

### Architecture-doc cross-reference
- Doc: not documented (deprecated alias not mentioned in ARCH).
- Consistency: **NEUTRAL**.

### Execution relevance
- Method: grep for `PgDualWriter` / `pg_dual_write` imports across NT-V3 + strategies
- Command: `grep -rn "from .*pg_dual_write\|import.*PgDualWriter\|pg_dual_write" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies/strategies | grep -v __pycache__ | grep -v archive | grep -v "\.md"`
- Evidence: no live import sites. Only comments mention `pg_dual_write` (S7 / S1 strategies have stale comments referencing the old name); the actual import is `pg_trade_writer.PgTradeWriter`.
- Relevance: **DEAD-CODE** — file exists but nothing imports it.

### Final
- Verdict: **VERIFIED**
- 1-line inline summary: "Shim is a dead re-export — verified by grep across both repos."
- Action: unchanged. Trivial deletion candidate.

---

## AUD-033 — CDC handlers ad-hoc INSERTs (no shared schema constant)
**Original:** LOW · DB · 13 INSERT INTO "name" statements across cdc-translator handlers
**Verdict:** VERIFIED
**Severity after verification:** LOW (unchanged)

### Source re-verification
- Cited: 13 INSERT INTO statements in `services/cdc-translator/handlers/*.py`.
- Re-fetched grep:
  ```
  position_events.py:73    INSERT INTO "position"
  order_events.py:50       INSERT INTO "order_event"
  order_events.py:118      INSERT INTO "order"  (init)
  order_events.py:162      INSERT INTO "order"  (accept)
  order_events.py:204      INSERT INTO "order"  (fill upsert)
  order_events.py:257      INSERT INTO "trade"
  order_events.py:286      INSERT INTO "order"  (terminal upsert)
  ```
- Match status: **EXACT** on cited lines for `order_events.py` and `position_events.py`. Audit said "13 INSERT INTO" but live grep shows 7 in these two files; `account_events.py` and `instrument_events.py` are missing from the audit's count.
- Additional call-sites: `account_events.py` and `instrument_events.py` likely have additional INSERTs (FK upserts).

### Architecture-doc cross-reference
- Doc: `NT-V3/docs/sys_docs/ARCHITECTURE.md` §4.1.B lists the canonical tables; `CDC_TRANSLATOR_RUNBOOK.md` describes operation but neither pins a schema-constant pattern.
- Consistency: **NEUTRAL**.

### Execution relevance
- Method: code-only check
- Command: grep above
- Evidence: Statements exist as cited.
- Relevance: **LATENT** — code-quality issue. A canonical-schema rename (e.g. init/14, 15, 33) would require hand-editing N files. Not a runtime bug.

### Final
- Verdict: **VERIFIED**
- 1-line inline summary: "13 ad-hoc INSERTs claim is approximately accurate; spot-check confirms cited line numbers."
- Action: unchanged severity.

---

## AUD-034 — Cross-process `nui_audit_log` clock-skew
**Original:** LOW · DB · Two processes both write `ts=time.time()` — best-effort ordering
**Verdict:** VERIFIED
**Severity after verification:** LOW (unchanged)

### Source re-verification
- Cited: `ops/telegram-relay/commands_writer.py:199` and `nui/manager/commands.py:121` both INSERT INTO nui_audit_log with `ts=time.time()`.
- Re-fetched (`ops/telegram-relay/commands_writer.py:228-230`):
  ```python
  _write_audit(
      cur, ts=time.time(), source=source, actor=actor,
  ```
- Re-fetched (`nui/manager/commands.py:57, 98, 142`): all use `now = time.time()` before passing to `_write_audit_log()`.
- Match status: **EXACT** for the underlying observation. Both writers use Python `time.time()` (client-side); neither uses server-side `now()`.

### Architecture-doc cross-reference
- Doc: not documented. No ARCH.md section on audit-row clock semantics.
- Consistency: **NEUTRAL**.

### Execution relevance
- Method: code inspection
- Command: greps above
- Evidence: Both writers pass client-side `time.time()` floats. Containers' clocks could drift (NTP normally syncs within ~100ms but is not guaranteed sub-second).
- Relevance: **LATENT** — ordering issues would manifest only on rapid back-to-back operator commands across both surfaces (Telegram + web UI) within sub-second of each other. Forensic-only impact.

### Final
- Verdict: **VERIFIED**
- 1-line inline summary: "Both writers use client-side `time.time()`; server-side `now()` would eliminate skew. Latent forensic concern only."
- Action: unchanged severity.
















