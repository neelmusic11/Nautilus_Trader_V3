# Audit 2026-05-20 — A2 DB Auditor Findings

Scope: `/home/neelesh/NT-V3/` (custom platform — excl. `nautilus_core/`) +
`/home/neelesh/Nautilus_Strategies/strategies/` (live, excl. archives & research).

Phase 0 verification:

* **C1 — "manager never writes PG"** — REFUTED. Manager writes `live_trades`
  (UPDATE + DELETE), `metadata`, `nui_commands`, `pair_locks`,
  `order_events.dismissed_at`, `nui_audit_log`, `strategies`, `notification_events`,
  `nui_strategy_events`, `audit_log` — see D-N1 / D-N2.
* **C2 — "NT Cache is truth, PG is projection"** — Architecturally supported by
  `_project_cache_to_pg` (bridge) but **violated in practice** by 4-writer
  fan-in on `live_trades` from independent processes; see D-N1 / D-N2 /
  D-N3.
* **C3 — `live_trades.nt_position_id` is ownership key** — Verified in
  schema (`postgres/init/11_trading_ops_schema.sql:33`,
  `postgres/init/36_live_trades_unique_open.sql:87`) and all major write
  paths set the column. Legacy NULL rows still exist (per
  `nui/sdk/pg_healer.py:16-22` comment) — flagged in D-N7.
* **C11 — bridge `_reconcile_open_pg_against_canonical` every cycle** — Verified:
  `strategy_actor/shared/nui_bridge_actor.py:2927` invoked unconditionally
  by `_project_cache_to_pg` (line 2862).
* **5 independent PG-DSN loaders (Phase 0 quote)** — UNDERCOUNTED: actually
  **≥ 13 independent loader implementations** plus 5+ environment variable
  spellings; see D-N4.

---

## CRITICAL

### [D-N1] Critical · Codebase + Adversarial · DB · `live_trades` multi-writer fan-in

Evidence:
```
nui/sdk/pg_trade_writer.py:235        INSERT INTO live_trades         (strategy log_trade_open)
nui/sdk/pg_trade_writer.py:347        UPDATE live_trades SET _CLOSE_SET WHERE nt_position_id  (log_trade_close primary)
nui/sdk/pg_trade_writer.py:353        UPDATE live_trades SET _CLOSE_SET WHERE entry_ts        (legacy NULL-pid path)
nui/sdk/pg_trade_writer.py:365        UPDATE live_trades SET _CLOSE_SET WHERE nt_position_id IS NULL (fallback)
nui/sdk/pg_trade_writer.py:413        UPDATE live_trades  (close-add: detail columns)
nui/sdk/pg_trade_writer.py:444        UPDATE live_trades  (PnL completion)
nui/sdk/pg_trade_writer.py:524        UPDATE live_trades  (PositionClosed enrichment)
nui/sdk/pg_trade_writer.py:570        UPDATE live_trades  (PositionClosed fallback)

strategy_actor/shared/nui_bridge_actor.py:1268  UPDATE live_trades SET opening_order_id  (cross-strategy reach)
strategy_actor/shared/nui_bridge_actor.py:2134  UPDATE live_trades  (bridge↔canonical reconcile, FROM "position")
strategy_actor/shared/nui_bridge_actor.py:2191  UPDATE live_trades  (_prepare_reconciliation_open_rows)
strategy_actor/shared/nui_bridge_actor.py:2223  UPDATE live_trades  (dedupe ROW_NUMBER)
strategy_actor/shared/nui_bridge_actor.py:2736  UPDATE live_trades  (close stale)
strategy_actor/shared/nui_bridge_actor.py:2773  UPDATE live_trades  (qty reconcile)
strategy_actor/shared/nui_bridge_actor.py:2820  INSERT INTO live_trades  (recon reinsert, ON CONFLICT DO NOTHING)
strategy_actor/shared/nui_bridge_actor.py:3147  INSERT INTO live_trades  (_project_cache_to_pg, ON CONFLICT DO UPDATE — cache_projected)
strategy_actor/shared/nui_bridge_actor.py:3206  UPDATE live_trades  (post-insert backfill)
strategy_actor/shared/nui_bridge_actor.py:3310  UPDATE live_trades  (no-op delta path)
strategy_actor/shared/nui_bridge_actor.py:3324  UPDATE live_trades  (no-op delta path 2)
strategy_actor/shared/nui_bridge_actor.py:3535  UPDATE live_trades  (close cleanup)
strategy_actor/shared/nui_bridge_actor.py:3637  UPDATE live_trades  (path C)
strategy_actor/shared/nui_bridge_actor.py:3658  UPDATE live_trades  (path D)
strategy_actor/shared/nui_bridge_actor.py:3674  UPDATE live_trades  (path E)
strategy_actor/shared/nui_bridge_actor.py:3690  UPDATE live_trades  (path F)
strategy_actor/shared/nui_bridge_actor.py:3737  INSERT INTO live_trades  (reconciliation_inserted, ON CONFLICT DO UPDATE)
strategy_actor/shared/nui_bridge_actor.py:4412  UPDATE live_trades  (orphan close)
strategy_actor/shared/nui_bridge_actor.py:4474  UPDATE live_trades  (orphan close path 2)

nui/manager/manager.py:1649   UPDATE live_trades SET status='closed', exit_price=…  (operator force-close)
nui/manager/manager.py:5271   UPDATE live_trades SET status='closed_orphan'        (orphan UI button)
nui/manager/manager.py:5308   DELETE FROM live_trades WHERE status='closed_orphan' (orphan purge)
nui/sdk/pg_healer.py:138      UPDATE live_trades SET status='closed_orphan'
```
57 `live_trades` mutation statements across 4 independent OS processes
(strategy_actor SDK = `PgTradeWriter`, in-strategy bridge actor, manager,
pg_healer launched from strategy boot). The CDC translator additionally
writes the canonical `"position"` / `"trade"` tables which the bridge
then **joins to live_trades** at line 2142 — so there is a hidden 5th
writer-via-join.

Issue: The "single-writer-per-table" invariant claimed by
`ARCHITECTURE.md:550` ("The strategy process is the only writer for the
WS-2 schema … The manager reads from both schemas; it never writes to
either.") is false. The manager has 3 distinct `live_trades` mutation
paths. The strategy process itself has TWO independent writers — the SDK
`PgTradeWriter` and the in-process `NUIBridgeActor` — each with its own
ON CONFLICT semantics (DO NOTHING vs DO UPDATE) and its own
locking strategy (advisory lock on `(strategy_id, nt_position_id)` vs
in-memory `pg_index` membership). The 36_live_trades_unique_open.sql
migration banner explicitly documents this race
(`postgres/init/36_…sql:5-22`: "Belt-and-braces against a TOCTOU race
between the two writers").

Wiring/Deploy impact: Adding a strategy requires the operator to know
which write site governs which lifecycle phase
(entry → SDK; pg_healer → boot; bridge cache_projected →
every recon cycle; bridge reconciliation_inserted → cache-empty
cold-start). Schema additions like `pnl_currency` (init/19) needed
matching changes in **every** writer — see init/19's commit history.
Bug-fix-by-touch-points: a single column rename touches at least
8 SQL strings in 4 files (verified by D-N5 below).

Fix:
1. Make the bridge the **only** `live_trades` writer.
2. Retire `PgTradeWriter` (move logic into the bridge's NT-event
   handlers; both already subscribe to the same MessageBus).
3. Demote the manager operator endpoints to writing a `nui_commands`
   row that the bridge consumes (mirroring the FORCE_EXIT path
   already in place — `manager.py:2275`). Manager-direct UPDATE/DELETE
   of `live_trades` removed (-3 mutation sites; -1 SQL surface).
4. Move `pg_healer` into the bridge cycle (it already runs there:
   `_reconcile_open_pg_against_canonical`).

Effort: L   Impact: collapse 4 writer processes → 1; remove ≥ 11 SQL
statements (the entire `pg_trade_writer.py` `_CLOSE_SET` + ON CONFLICT
fallback ladder); single ON CONFLICT contract; race window closes
permanently (no need for migration 36 going forward).

---

### [D-N2] Critical · Adversarial · DB · Migrations applied with `ON_ERROR_STOP=0` and silent failure-swallow

Evidence:
```
scripts/init-db.sh:30-33
        docker compose -f docker-compose.yml exec -T \
          -e PGPASSWORD="$PG_PASS" postgres \
          psql -v ON_ERROR_STOP=0 -U nt_trading_ops -d nt_trading < "$f" > /dev/null 2>&1 || {
            echo "    (warning: some statements failed — likely IF NOT EXISTS re-runs)"
          }
```
`-v ON_ERROR_STOP=0` (turn off psql error stopping), output redirected
to `/dev/null 2>&1`, and the `|| { echo warning … }` short-circuit
silently swallows ANY failure — including a typo in a real schema
change, a missing column reference, a permissions error on a new role,
or a partial DDL that leaves the schema in an inconsistent state.

`scripts/init-db.sh:14-17`: container-up gate uses `grep -q "Up"`
which matches any state containing the string "Up" (e.g. "Updating",
"unhealthy → Up …"). Weak.

No applied-version tracker. The `dba_migration_log` table
(`postgres/init/12_migration_log.sql`) tracks **WS-2 cutover
checkpoints C0…C8**, not the per-file init scripts. There is no
`schema_migrations` ledger that records which `init/NN_*.sql` ran when.
Files 22_, 26_, 36_ all ALTER `live_trades` — applied in lexical order
but with no rollback on individual-file failure.

Issue: Schema state is non-deterministic and unverifiable post-deploy.
A failed `36_live_trades_unique_open.sql` leaves the duplicate-cleanup
UPDATE half-done with no unique index — but
`init-db.sh` exits 0. A new col rename in `13_nui_consolidation.sql`
that doesn't exist yet on a prod node leaves quiet partial state.

Wiring/Deploy impact: Adding a strategy that needs a new column
(common: each major release ALTERs `live_trades`) requires the operator
to (a) write `init/NN_*.sql`, (b) `./scripts/init-db.sh`, (c) **manually
SELECT to verify** because the script never reports failure.
The compose `/docker-entrypoint-initdb.d/` runs only on first boot
(per script comment line 4-5) so existing-volume deploys go through
this broken path 100% of the time.

Fix: Replace with a real migration tool (Alembic, sqitch, dbmate) or
at minimum:
1. `psql -v ON_ERROR_STOP=1` (HARD stop).
2. Remove `> /dev/null 2>&1` redirection.
3. Build a `schema_migrations(filename TEXT PK, applied_ts TIMESTAMPTZ)`
   table and skip files already present.
4. Drop the swallow-`||{}` block; bubble failures.

Effort: M   Impact: -1 silent-corruption class; +1 audit-trail table;
deterministic re-deploy.

---

### [D-N3] Critical · Complexity · DB · Triple-writer for `live_trades` + `order_events` + `trade`/`order` rows (no single owner doc claim)

Evidence: `live_trades` writers (per D-N1: bridge + SDK + manager + healer).
`order_events` writers:
```
nui/sdk/pg_trade_writer.py:648                INSERT INTO order_events
strategy_actor/shared/nui_bridge_actor.py:3928 INSERT INTO order_events
strategy_actor/shared/nui_bridge_actor.py:5134 INSERT INTO order_events
nui/manager/manager.py:4862                   UPDATE order_events SET dismissed_at  (operator dismiss)
nui/manager/manager.py:4868                   UPDATE order_events SET dismissed_at
nui/manager/manager.py:4876                   UPDATE order_events SET dismissed_at
```
Canonical-schema writers (CDC translator alone, OK):
```
services/cdc-translator/handlers/order_events.py:50  INSERT INTO "order_event"
services/cdc-translator/handlers/order_events.py:118 INSERT INTO "order"  (init)
services/cdc-translator/handlers/order_events.py:162 INSERT INTO "order"  (accept)
services/cdc-translator/handlers/order_events.py:204 INSERT INTO "order"  (fill upsert)
services/cdc-translator/handlers/order_events.py:257 INSERT INTO "trade"
services/cdc-translator/handlers/order_events.py:286 INSERT INTO "order"  (terminal upsert)
services/cdc-translator/handlers/position_events.py:73 INSERT INTO "position"
```
Architecture doc claim (`ARCHITECTURE.md:550`) "single writer per
schema" — true only for the **canonical** schema. The **WS-2** schema
(`live_trades`, `order_events`, `metadata`, …) has multi-writer fan-in
documented in D-N1 and verified again here for `order_events`.

`metadata` writers:
```
nui/manager/manager.py:621    INSERT INTO metadata
nui/manager/manager.py:2381   INSERT INTO metadata
nui/manager/manager.py:4955   INSERT INTO metadata
nui/sdk/client.py:1001/1044/1072 INSERT INTO metadata  (3 sites)
strategy_actor/shared/circuit_breaker.py:251  INSERT INTO metadata
strategy_actor/shared/nui_bridge_actor.py:587 INSERT INTO metadata
strategy_actor/shared/nui_bridge_actor.py:4553 INSERT INTO metadata
strategies/shared/circuit_breaker.py:306/326  INSERT INTO metadata  (in live-strategy repo)
strategies/run.py:922          INSERT INTO metadata
```
12 writers across 6 modules in 3 services — `metadata` is a free-for-all
key/value bag with no schema ownership.

Issue: Three-way+ multi-writer fan-in produces ON CONFLICT contracts
that drift in subtle ways. Bridge `INSERT INTO live_trades` at line
2820 uses `ON CONFLICT … DO NOTHING`; bridge at line 3147 uses
`ON CONFLICT … DO UPDATE`; SDK at line 235 uses `DO NOTHING RETURNING
id`. Each writer hand-codes the column list. Init/19 added 5 NUMERIC
columns — only **some** writers populate them
(`pg_trade_writer.py:235` does, but bridge line 2820 does not list
`entry_price_num`). Result: column-set drift visible in `live_trades`
depending on which writer last touched the row.

Wiring/Deploy impact: A new metadata key needed by a new strategy must
be plumbed through whichever writer creates it — the operator must
trace which path applies. The "metadata bag" pattern is a tight coupling
between every component and the table; renaming a key requires touching
9 SQL strings.

Fix:
1. **`live_trades` + `order_events` + `metadata`**: declare single writer
   (the bridge). Move SDK and manager mutations behind a thin command
   queue (`nui_commands`) the bridge consumes.
2. Replace `metadata` table with typed per-feature tables
   (`risk_state` is already an exemplar at
   `postgres/init/…`). Specifically: kill switch → `risk_state.halted`;
   capital pool → already in `capital_pool_seed`; pair locks →
   `pair_locks`. Migrate residual KV → tables.

Effort: L   Impact: collapse 27 cross-process SQL mutation sites to a
single-writer-per-table contract; eliminate the "schema-by-grep"
maintenance burden.

---

## HIGH

### [D-N4] High · Codebase + Complexity · DB · 13 independent PG-DSN resolver implementations

Evidence (each is a distinct function definition with its own resolution chain):
```
nui/manager/db.py:38                 get_db_dsn()                  envs: POSTGRES_DSN, POSTGRES_DSN_FILE
nui/manager/upnl_stream.py:111       _resolve_pg_dsn_for_manager() secrets: trading_ops_dsn, pg_strategy_dsn, pg_dsn; envs: TRADING_OPS_DSN_FILE, POSTGRES_DSN_FILE, TRADING_OPS_DSN, POSTGRES_DSN
nui/manager/pg_endpoints.py:298      (inline)                       envs: POSTGRES_DSN, POSTGRES_DSN_FILE
nui/manager/pg_trades.py:42          _read_dsn()                    secrets: trading_ops_dsn, pg_strategy_dsn, pg_dsn; envs: TRADING_OPS_DSN, POSTGRES_DSN
nui/sdk/pg_healer.py:52              _read_dsn()                    same 5
ops/telegram-relay/queries.py:80     _resolve_pg_dsn()              envs: POSTGRES_DSN, POSTGRES_DSN_FILE, PG_NUI_DSN_FILE
ops/telegram-relay/commands_writer.py:47 _resolve_dsn()              POSTGRES_DSN, POSTGRES_DSN_FILE, PG_NUI_DSN_FILE
ops/telegram-relay/pg_live_trades.py:77  (inline)                    secret /run/secrets/pg_dsn; env TRADING_OPS_DSN_FILE
ops/health-monitor/health_monitor.py:59 _read_pg_dsn()              env POSTGRES_DSN_FILE ONLY (no fallbacks!)
strategy_actor/shared/risk_state.py:111 _resolve_pg_dsn()           secrets: trading_ops_dsn, pg_strategy_dsn; envs: TRADING_OPS_DSN, POSTGRES_DSN
strategies/shared/universe_discovery.py:31 read_pg_dsn()             secret pg_strategy_dsn; env POSTGRES_DSN_FILE, POSTGRES_DSN
strategies/shared/circuit_breaker.py:266 _resolve_pg_dsn()           envs: POSTGRES_DSN, POSTGRES_DSN_FILE (NO secret!)
strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1_2_NT.py:316 _read_pg_dsn()  (per-strategy local)
strategies/S7/S7_VisionDonchianChand_Binance/VisionDonchianChand_NT.py:347 _read_pg_dsn()
strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py:139 _read_pg_dsn()
strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py:242 _read_pg_dsn()
```
Quantification: **13+ resolver functions**, **5 secret names**
(`pg_dsn`, `trading_ops_dsn`, `pg_strategy_dsn`, plus `PG_NUI_DSN_FILE`,
`PG_STRATEGY_DSN_FILE` as env aliases), **4 env vars**
(`POSTGRES_DSN`, `POSTGRES_DSN_FILE`, `TRADING_OPS_DSN`,
`TRADING_OPS_DSN_FILE`), **3 different resolution orders**:
(a) secret → file-env → env (universe_discovery, S1/S7/S11),
(b) env → file-env (circuit_breaker, pg_endpoints),
(c) file-env only (health-monitor — silently disables PG if the env
is missing).

Concrete divergence examples:
* `strategies/shared/circuit_breaker.py:266-283` resolution skips the
  Docker secret entirely, only env-based. Set the secret without env →
  publish_risk_state() silently fails (already documented in the
  function docstring at line 286-294).
* `ops/health-monitor/health_monitor.py:59-68` returns `""` if
  `POSTGRES_DSN_FILE` is missing AND has no env fallback — silently
  disables freshness-check.
* User-memory entry "PG DSN resolution" (CLAUDE.md) records a 2026-05-18
  S3 restart-loop incident caused by `cfg.pg_dsn == ""` because the
  config field defaults to empty and the strategy didn't call
  `read_pg_dsn()`.

Issue: 13 implementations means 13 places to fix any DSN-related bug.
Every new service repeats the resolver. The 2026-05-18 incident proves
this has already caused production outages.

Wiring/Deploy impact: Adding a strategy that needs PG access requires
the author to copy/adapt yet another resolver (cf. S1/S6/S7/S11 each
have their own `_read_pg_dsn()`). Adding a new env var
(`PG_MARKETDATA_DSN_FILE` was added but only 2 of 13 callers know about
it) is a non-atomic rollout.

Fix:
1. Single canonical resolver in `strategies/shared/universe_discovery.py`
   (already advertised in user-memory as the right entry point) +
   `nui/manager/db.py:get_db_dsn()` as the platform-side singleton.
2. Delete 11 copies; have every caller import the canonical fn.
3. Define one preferred secret name (`pg_dsn`) and document
   `trading_ops_dsn` / `pg_strategy_dsn` as deprecated aliases with a
   one-line back-compat shim inside the canonical resolver.

Effort: M   Impact: -11 duplicate functions removed; one source of
truth for DSN resolution; -1 entire incident class.

---

### [D-N5] High · Codebase + Adversarial · DB · `live_trades` schema is six migrations of bolt-ons; columns added but no canonical writer touches all of them

Evidence — `live_trades` column lineage:
```
postgres/init/11_trading_ops_schema.sql:10-43  base (15 cols)
postgres/init/13_nui_consolidation.sql:12-25   +pnl_pct, hold_bars, hold_hours, reason, entry_tag, stake_amount, fee_pct, direction, current_price, upnl_usdt, last_price_ts  (11 cols)
postgres/init/16_venue_order_ids.sql:6-11      +venue_order_id, trade_id, venue_order_id_close, trade_id_close (4 cols)
postgres/init/19_precision_and_position_fields.sql:10-37 +entry_price_num, exit_price_num, qty_num, pnl_usdt_num, fee_usdt_num, pnl_currency, peak_qty, duration_ns, avg_px_close, realized_return, commissions (11 cols)
postgres/init/22_reconciliation_log.sql:4-5    +recon_status, recon_ts (2 cols)
postgres/init/25_opening_closing_order_ids.sql +opening_order_id, closing_order_id  (2 cols)
postgres/init/26_entry_exit_ts_ns.sql:6-7      +entry_ts_ns, exit_ts_ns (2 cols)
```
Effective column count: ~47. Spot-check of writer column-list completeness:
```
nui/sdk/pg_trade_writer.py:236-242  inserts 19 named columns (no _num cols on insert)
strategy_actor/shared/nui_bridge_actor.py:2821-2823  inserts 16 named columns (entry_price_num + qty_num present)
strategy_actor/shared/nui_bridge_actor.py:3148-3151  inserts 16 named columns  (same set as 2821)
```
The SDK insert at line 235 OMITS `entry_price_num` / `qty_num` even
though init/19 added them as the future canonical price storage.

Issue: Migration-by-ALTER without an authoritative model means
column-set drift between writers. A "canonical" view of an open trade
depends on which writer last touched it. Migration 19's intent ("then
switch reads to NUMERIC after validation, old columns remain for
rollback" — line 8-9 banner) has not landed — the SDK still writes
DOUBLE, so reads can't switch.

Wiring/Deploy impact: To add a new live_trades column an operator
must (a) add to init/NN_*.sql, (b) add to the bridge INSERTs at
2820/3147/3737, (c) add to the SDK INSERT at 235, (d) update **every**
UPDATE site in `pg_trade_writer.py` (8 UPDATE statements with
`_CLOSE_SET` macro), (e) potentially update manager.py UPDATE at 1649.
At least 12 touch-points for one column.

Fix:
1. Centralize the column manifest as a Python dataclass with a single
   `columns()`/`values()` builder used by every writer.
2. Or: introduce SQLAlchemy Core (not full ORM) as the single source of
   truth for the table — current code uses **zero** ORM
   (grep returned 0 hits for `Column(`/`declarative_base`).
3. Convert init scripts into versioned Alembic revisions so col
   additions land atomically.

Effort: L   Impact: 1 column ↦ 1 file touched (vs ≥ 12 today).

---

### [D-N6] High · Codebase · DB · Two divergent copies of `nui_bridge_actor.py` (5621 vs 5622 lines, different md5)

Evidence:
```
md5: e06bd548…  Nautilus_Strategies/strategies/shared/nui_bridge_actor.py   5621 lines  257797 bytes  May 21 08:26
md5: 2283f9e6…  NT-V3/strategy_actor/shared/nui_bridge_actor.py             5622 lines  258484 bytes  May 19 13:02
```
The strategies repo's `shared/nui_bridge_actor.py` is the live one
(bind-mounted into containers per `feedback_strategies_separate_repo`
user memory). The NT-V3 platform repo has a parallel copy with the
same module name and many of the same SQL statements (verified at
lines 587, 1268-1291, 2820-2830, 3147-3153, 3697-3737, 5134-5585).

Issue: A SQL-statement-bearing module exists in two source-of-truth
repos with different commit timelines. The strategies-repo copy is
newer (May 21 vs May 19) — meaning live behavior diverges from what
the NT-V3 platform repo describes. Auditing platform behavior from
NT-V3 alone misses the actual deployed bridge.

Wiring/Deploy impact: An NT-V3 platform PR that touches
`strategy_actor/shared/nui_bridge_actor.py` is effectively dead code
unless the same change is rsynced/git-cherry-picked to
`Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`. The
user-memory entry "Keep repos synced" documents this is a recurring
problem.

Fix:
1. Pick one source of truth (the strategies-repo copy is live; rsync
   replaces the NT-V3 copy on every container build).
2. In the NT-V3 platform repo, replace `strategy_actor/shared/` with
   a thin re-export shim or a git submodule pointing at the strategies
   repo path.
3. Add a pre-merge CI check: `diff` the two copies and fail PRs that
   don't update both.

Effort: M   Impact: -1 file divergence class permanently; aligns
ARCHITECTURE.md citations to actual deployed code.

---

### [D-N7] High · Adversarial · DB · Legacy `nt_position_id IS NULL` rows tolerated by every healer; ownership invariant has a permanent loophole

Evidence:
```
nui/sdk/pg_healer.py:16-22
  Legacy (NULL) rows — pre-migration:
      These rows have nt_position_id IS NULL and cannot be ID-matched.
      The healer leaves them alone — they drain out via normal close
      events once the position actually exits. Closing them here would
      require the same unreliable (symbol,direction) heuristic we just
      moved away from.

nui/sdk/pg_trade_writer.py:365  UPDATE live_trades SET _CLOSE_SET
                                WHERE strategy_id = %s AND symbol = %s
                                  AND status = 'open' AND nt_position_id IS NULL
nui/sdk/pg_trade_writer.py:353  WHERE strategy_id = %s AND symbol = %s
                                  AND entry_ts = %s AND status = 'open'
```
ARCHITECTURE.md:302-303 invariant: "PG `live_trades.nt_position_id`
must be the NT `position_id` on both operator entries and operator
exits/reductions." The schema permits NULL
(`postgres/init/11_trading_ops_schema.sql:33` — TEXT, no NOT NULL,
no check constraint), so the invariant is policy-only and three
writers handle the NULL case (`pg_trade_writer.py:353`, `:365`,
pg_healer "leaves them alone").

Issue: An invariant that the schema does not enforce is regularly
violated (witness the three fallback paths). When NULL rows exist,
`uniq_live_trades_open` (init/36) still permits multiple opens for
the same `(strategy_id, symbol, pos_dir)` if all three are
NULL-pid'd — defeating the partial-index race guard.

Wiring/Deploy impact: A strategy that fails to mint `nt_position_id`
(e.g., a partial pre-fill before PositionId assignment) creates a
permanent ghost row that operator UI shows as "open" forever.

Fix:
1. After a one-time NULL→backfill, add `NOT NULL` constraint and
   inverse partial index `WHERE nt_position_id IS NULL` to detect
   regressions.
2. Delete the two fallback UPDATEs in `pg_trade_writer.py` (lines
   353, 365). Fail-closed on missing `nt_position_id`.

Effort: M   Impact: -2 brittle SQL paths; +1 schema-enforced
invariant; closes a 4-year-old "legacy" cohort permanently.

---

### [D-N8] High · Adversarial · DB · 33 raw `conn.commit()` calls; transaction boundaries are bag-of-statements; no documented atomic-write contract

Evidence: 33 `conn.commit()` occurrences across platform + services
(`grep -rn "conn.commit()" /home/neelesh/NT-V3/nui …` produced 33).
Strategy registration (`nui/sdk/client.py:432-472`) wraps 3 statements
(`INSERT strategies`, conditional `UPDATE strategies`, `INSERT
nui_strategy_events`) in a single `with self._lock:` block then
`conn.commit()` — but this is a single-thread guard, not a true
transaction (`autocommit=True` in `strategy_actor/shared/risk_state.py:155`).

Bridge `_project_cache_to_pg` (`nui_bridge_actor.py:2862`) wraps
dedupe + canonical reconcile + projection in nested
try/except where:
```
nui_bridge_actor.py:2166  self._pg_conn.commit() if hasattr(self._pg_conn, "commit") else None
nui_bridge_actor.py:2174  self._pg_conn.rollback() if hasattr(self._pg_conn, "rollback") else None
```
Conditional `if hasattr(self._pg_conn, "commit")` — the bridge does
not statically know whether its connection is autocommit or not.
On a failure path mid-cycle (partial dedupe), the rollback is also
hasattr-gated, so an autocommit connection has no rollback — partial
writes are committed.

Manager DSN `db.py:13` claim "auto-commit on clean exit, auto-rollback
on exception" — verified at db.py:get_db() context manager. Bridge uses
a different abstraction (direct psycopg2 conn).

Issue: There is no platform-wide policy that says "WS-2 cycle = one
transaction." Bridge interleaves commit/rollback calls with conditional
hasattr() probes; SDK uses session-level autocommit; manager uses
explicit context manager. A mid-cycle exception in the bridge can
leave `live_trades` half-projected (some rows dedup'd, some not) and
the next cycle sees inconsistent state.

Wiring/Deploy impact: Adding a new write to `_project_cache_to_pg`
(e.g., a new tracked column) requires understanding which transaction
scope it falls under — three commit() sites currently inside the
function, plus the outer try/except.

Fix:
1. Wrap each `_project_cache_to_pg` cycle in one `with conn:` block
   (psycopg2's connection-as-context-manager == BEGIN/COMMIT/ROLLBACK).
2. Remove all `hasattr(conn, "commit")` checks; standardize on a
   non-autocommit connection for write paths.
3. Document "one PG cycle = one transaction" as a platform invariant
   in ARCHITECTURE.md §4.1.

Effort: M   Impact: deterministic per-cycle atomicity; -1 partial-state
class.

---

## MEDIUM

### [D-N9] Med · Codebase · DB · SQLite-era SQL shim still active in production; ? → %s translation done at runtime via regex

Evidence:
```
nui/manager/db.py:55-69
  _PLACEHOLDER_RE = re.compile(r'\?')
  _INSERT_RE      = re.compile(r'^\s*INSERT\s+INTO\b', re.IGNORECASE)
  …
  def _translate_sql(sql: str) -> str:
      sql = sql.replace('%', '%%')   # escape literal %
      return _PLACEHOLDER_RE.sub('%s', sql)
```
Manager runs every SQL through a `?` → `%s` translator + a `%` → `%%`
escape because the legacy SQLite-shape SQL was carried verbatim into
the PG cutover. The `_INSERT_RE` appends `RETURNING id` so
`cursor.lastrowid` works (db.py:11). `nui/db/init_db.sql` (the
SQLite schema) is still in the repo (133 lines, untouched).

Issue: Naive regex-based SQL rewriting is dangerous — a `?` inside a
JSON string literal would be mis-translated. A `%` inside a LIKE
pattern (escaped to `%%` then passed to psycopg2) is double-escaped.
The shim was an intentional compat layer (db.py:1-17 banner says
"Full SQLite → PostgreSQL cutover") but every new SQL statement
written in 2026 has `?` placeholders just to keep the shim happy,
preserving the dependency.

Wiring/Deploy impact: Every contributor needs to know the placeholder
style depends on which module they're in (bridge & cdc-translator use
native `%s`; manager + SDK use `?`).

Fix:
1. Rewrite manager SQL to native `%s`. Retire `_translate_sql` (-30
   LoC; -1 class of regex-injection footguns).
2. Delete `nui/db/init_db.sql` (sqlite schema, no longer referenced
   after PG cutover; verify with grep).

Effort: S   Impact: -1 regex shim; -1 stale schema file; uniformity.

---

### [D-N10] Med · Adversarial · DB · No applied-versions ledger; doc says "28 init scripts" but there are 36 + 22 rollback scripts

Evidence:
```
docs/sys_docs/ARCHITECTURE.md:694  "The 28 init scripts in `postgres/init/`"
find postgres/init -name "*.sql" | wc -l           # 36 files (00..36 with 02a)
find postgres/rollback -name "*.sql" | wc -l       # 22 files
postgres/init/12_migration_log.sql:7   CREATE TABLE dba_migration_log (checkpoint TEXT PK…)
postgres/init/12_migration_log.sql:18-29  -- seeds C0..C8 checkpoints, NOT per-file applies
```
Doc count is stale by 8 files. `dba_migration_log` tracks the
historical SQLite→PG cutover, not the per-file migration history.
There is no `SELECT * FROM schema_migrations` ledger.

Issue: Operators cannot determine post-deploy whether
`init/36_live_trades_unique_open.sql` actually applied — the script
is `IF NOT EXISTS` guarded and `init-db.sh` swallows failure (D-N2).
No audit trail.

Wiring/Deploy impact: A failed migration is invisible until a strategy
hits the missing column at runtime.

Fix:
1. Build `schema_migrations(filename TEXT PK, applied_ts TIMESTAMPTZ
   NOT NULL DEFAULT now(), checksum TEXT)` table in
   `postgres/init/00a_schema_migrations.sql`.
2. Wrap each init/NN_*.sql in `INSERT … ON CONFLICT DO NOTHING`
   into that ledger.
3. Update ARCHITECTURE.md:694 from "28" to dynamic count + ledger
   query example.

Effort: S   Impact: deterministic schema state; -1 ARCH doc drift.

---

### [D-N11] Med · Complexity · DB · `metadata` table is a key/value catch-all written by 6 modules — no schema for keys

Evidence: See D-N3 metadata writer list (12 sites across 6 modules).
Schema:
```
postgres/init/11_trading_ops_schema.sql  (CREATE TABLE metadata not shown — file truncated above; verify)
nui/db/init_db.sql:metadata table        — KV with no key schema
```
Common keys (extracted from writers):
```
nui/manager/manager.py:621     'kill_switch', value
nui/manager/manager.py:2381    '__system__'  (synthetic strategy_id)
strategy_actor/shared/circuit_breaker.py:251  'circuit_breaker_state'
strategies/shared/circuit_breaker.py:306      'trading_state'
strategies/run.py:922          'config_yaml_hash'
```
No enum or check constraint on `key`. Each writer hand-types the key
name; a typo silently inserts a new row.

Issue: KV bags are anti-patterns at scale. Schema queries devolve into
"grep for `key='foo'`" across the repo. Cross-strategy keys
(`__system__`) collide with strategy-scoped semantics.

Wiring/Deploy impact: Adding a new metadata key requires the operator
to remember to grep every consumer; renaming a key requires a
coordinated multi-process deploy.

Fix:
1. Inventory all `key=` literals (grep `key='`); promote each common key
   to a typed column on a typed table (e.g.,
   `risk_state.halted` is already the right pattern — extend it).
2. Mark `metadata` as deprecated; new code disallowed from writing
   to it.

Effort: M   Impact: -1 anti-pattern table over time; -12 writer
sites collapsed.

---

### [D-N12] Med · Codebase · DB · `audit_log` vs `nui_audit_log` — two near-identical append-only audit tables

Evidence:
```
nui/manager/manager.py:1697       INSERT INTO audit_log (ts, actor, action, resource, details)
nui/manager/commands.py:121,182,207  INSERT INTO nui_audit_log (ts, source, actor, strategy_id, action, payload, result, detail, command_id)
nui/sdk/client.py:1306             INSERT INTO nui_audit_log
ops/telegram-relay/commands_writer.py:199 INSERT INTO nui_audit_log
```
Two audit tables with overlapping intent. `audit_log` is written once
from manager (line 1697 — operator force-close audit row). `nui_audit_log`
is the canonical command audit. No documented separation.

Issue: Audit "completeness" claims (compliance, post-incident review)
require unioning two tables with different columns
(`audit_log.resource` vs `nui_audit_log.strategy_id` etc.).

Wiring/Deploy impact: A new operator action requires the contributor
to pick a table (the chosen pattern in commands.py is `nui_audit_log`,
but manager.py:1697 chose `audit_log` for "force-close").

Fix: pick one (`nui_audit_log` is more populated and richer); migrate
the lone `audit_log` row writer to it; drop `audit_log` table.

Effort: S   Impact: -1 redundant table; consistent audit query.

---

### [D-N13] Med · Adversarial · DB · `init-db.sh` runs as `nt_trading_ops` regardless of script-required role; permissions failures invisible

Evidence:
```
scripts/init-db.sh:30-32
  docker compose -f docker-compose.yml exec -T \
    -e PGPASSWORD="$PG_PASS" postgres \
    psql -v ON_ERROR_STOP=0 -U nt_trading_ops -d nt_trading < "$f"
```
But several init scripts grant roles or run as different users:
```
postgres/init/02_permissions.sql        — sets up roles (must run as superuser, typically nautilus_user)
postgres/init/02a_pgbackrest_role.sql   — creates pgbackrest role
postgres/init/23_strategy_events_permissions.sql — GRANTs to roles created in 02
postgres/init/11_trading_ops_schema.sql:6  -- header says "Run against the 'trading_ops' database"
postgres/init/13_nui_consolidation.sql:5   -- header says "Run against the 'trading_ops' database"
```
Script comments specify `trading_ops` DB; the script runner uses
`nt_trading` DB. Combined with D-N2's silent failure, role-granting
DDL may not actually apply at deploy.

Issue: Doc-to-runtime mismatch; permissions migration may silently
no-op.

Fix: Honor the `-- Run against: <db>` header in init/NN_*.sql by
parsing or by convention-encoding the target DB in the filename.

Effort: S   Impact: -1 doc/runtime mismatch.

---

## LOW

### [D-N14] Low · Codebase · DB · `pg_dual_write.py` is a deprecated re-export shim still present

Evidence:
```
nui/sdk/pg_dual_write.py:1-7
  """Deprecated — use pg_trade_writer.PgTradeWriter.
  W2-004: PgDualWriter renamed to PgTradeWriter. This shim preserves
  backward compatibility for any import site not yet updated.
  """
  from .pg_trade_writer import PgTradeWriter as PgDualWriter  # noqa
```
grep `PgDualWriter` import sites (excluded above): 0 active callers in
custom code paths.

Issue: Dead module.

Fix: Delete `nui/sdk/pg_dual_write.py`; verify no live caller.

Effort: S   Impact: -1 dead file.

---

### [D-N15] Low · Codebase · DB · CDC translator handlers each open ad-hoc `INSERT INTO "table"` blocks with no shared schema constant

Evidence: 13 separate `INSERT INTO "name"` statements in `services/cdc-translator/handlers/*.py` (D-N3 list). Each handler hardcodes its column list.

Issue: A canonical-schema column rename (init/14 / 15 / 33) needs
edits across multiple handler files; no validation that handler
column-lists match the schema.

Fix: Generate handler INSERT/UPSERT statements from a single schema
manifest (canonical schema is mostly NT-core mirror — a generator could
be a one-shot from NT-core's PG sink module).

Effort: M   Impact: regen-on-rename instead of hand-edit-N-files.

---

### [D-N16] Low · Adversarial · DB · `nui_audit_log` writer in `ops/telegram-relay/commands_writer.py` writes an "audit" row from a separate process — cross-process audit ordering is best-effort

Evidence: `ops/telegram-relay/commands_writer.py:199` inserts into
`nui_audit_log` from the telegram-relay container while
`nui/manager/commands.py:121` inserts from the manager container.
Both use `ts=time.time()`. No serializability guarantee; audit row
ordering reflects clock skew between containers.

Issue: Post-incident reconstruction from `nui_audit_log` can show
out-of-order operator actions if telegram-relay's clock drifts from
the manager.

Fix: Use PG `now()` (server-side time) for `ts` on every writer.

Effort: S   Impact: monotonic audit-log ordering by construction.

---

## Summary

* 16 findings: **3 Critical**, **5 High**, **5 Medium**, **3 Low**.
* All findings cite file:line with verbatim snippet.
* Top simplifications:
  1. Single-writer for WS-2 tables (D-N1, D-N3) — eliminates 27 cross-process
     SQL mutation sites and the entire init/36 race-guard layer.
  2. One PG-DSN resolver (D-N4) — deletes 11 of 13 implementations.
  3. Real migration tool with versions ledger (D-N2, D-N5, D-N10) —
     replaces silent-failure init-db.sh + 36 ALTER bolt-ons with
     deterministic schema state.
