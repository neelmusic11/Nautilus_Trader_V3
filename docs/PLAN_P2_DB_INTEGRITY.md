# PLAN_P2 — Phase 2: Database Integrity & Schema (v2 Hardening Engagement)

**Date:** 2026-07-03 · **Status:** PLAN COMMITTED — implementation not started
**Entry criteria:** Phase 0 merged (PR #109, main `e150d4b`); Phase 1 plan committed (PR #110). **Exit criteria (mission):** recon against Binance passes after a simulated crash; **no float on any financial column**; every redundant table documented with removal evidence + removed under drain-check; **migrations version-checked on startup** (a version mismatch on restart is DETECTED, never silently corrupting).
**Method per item:** this plan → failing test → NT Core validation → fix + `FIX_LOG_P2.md` entry → validation → one commit `[P2-NN]: title — Tests: N/N passing`. Never bundle. Cross-repo changes are atomic (NT-V3 gate/init edited in lockstep with the NS writer). Every destructive DDL is drain-checked (`pg_stat_activity`, per `feedback_pg_drain_check_before_ddl`) and verify-before-destroy'd (row counts alone are NOT sufficient, per `feedback_verify_before_destroy`).

**Provenance:** authored by an Opus 4.8 planning agent with live-DB verification (read-only `information_schema`/`pg_constraint` queries against `nt-v3-postgres`/`nt_trading`), then independently cross-checked by the orchestrator — two of the agent's ledger claims were CORRECTED after re-query because a **concurrent session applied migrations 45/46 mid-planning (2026-07-03 07:01 UTC)**. That live event is itself the proof of P2-01's necessity: schema changed under a running fleet and nothing detected it. All figures below are the post-correction live truth.

Items ordered by risk/dependency. LIVE = needs a live DB apply/maintenance window; CODE = pure code/test/init-file.

---

## The three structural facts this phase is built on (live-verified 2026-07-03, post-correction)

1. **Migration ledger drift — 2 files applied-nowhere + 1 applied-with-no-file, and it drifted DURING planning.** `schema_migrations` = **47 rows** (columns `filename, applied_ts, applied_by, checksum`). On-disk `postgres/init/` files **absent from the ledger and absent live**: `44_funding_adjustments_unique.sql` (no unique index on funding_adjustments — only pkey + 3 non-unique idx live) and `50_nui_commands_command_lowercase_check.sql` (nui_commands has only `chk_nui_commands_status_valid` + `chk_nui_commands_lifecycle_valid`). Conversely the ledger holds **`51_order_events_tags.sql` (applied 2026-07-03 01:58 UTC) with NO init file on disk** — a fresh initdb rebuild silently DROPS `order_events.tags` (`text[]`, I-4 H1 attribution column). During planning, `45_live_trades_status_check.sql` and `46_strategy_id_foreign_keys.sql` moved from unapplied→applied (07:01 UTC; `chk_live_trades_status_valid` + `fk_live_trades_strategy`/`fk_nui_commands_strategy`/`fk_risk_state_strategy` now live) with zero detection anywhere.
2. **`live_trades` dual-column float migration (init 19) started, never finished.** NUMERIC(20,8) companions `entry_price_num/exit_price_num/qty_num/pnl_usdt_num/fee_usdt_num` sit alongside still-primary `double precision` columns; the SDK writer writes only the float columns (`nui/sdk/pg_trade_writer.py:280-295` open, `_CLOSE_SET :92-97`); `pnl_usdt_num`/`fee_usdt_num` are written by NOTHING; reader `nui/manager/pg_trades.py:227-232` is float-primary with `_num` fallback. Largest float-on-finance surface; kill-switch daily-loss/drawdown aggregates these floats.
3. **The boot gate is existence-only and REQUIRES the dead tables.** `run_dbv3_startup_gates` (`Nautilus_Strategies/strategies/run.py:2088-2247`) checks `to_regclass()` non-null for a hardcoded list including `commands, order_attempts, fills, position_snapshots, strategy_state, audit_log` (`:2223-2229`); it never reads `schema_migrations` or `alembic_version`. Removals must edit this list in the same PR; version-drift detection does not exist.

---

## P2-01 — Schema-version-on-restart gate: detect ledger drift, fail loud — CODE+LIVE — M

**Problem (evidence):** Mission requires version mismatch on restart to be DETECTED, never silently corrupting. Today nothing checks it — `run_dbv3_startup_gates` (`run.py:2088`) asserts table existence only (`_pg_table_exists`/`to_regclass`, `run.py:2060-2065`, lists `:2128,2223-2234`), never the ledger or alembic head. Live proof: migrations 45/46 were applied to the running DB mid-planning (07:01 UTC 2026-07-03) with zero detection; 44 + 50-lowercase remain silently unapplied; ledger row `51_order_events_tags.sql` has no file → rebuild drops `order_events.tags text[]`. `alembic_version` = `002_drop_dead_tables`; init `02c_alembic_baseline_stamp.sql` stamps baseline; nothing cross-checks at boot.

**Current behavior:** strategies boot green against a schema missing migrations the repo believes exist and carrying a column the repo can't recreate; `rearm-infra.sh`/initdb rebuild would silently change constraint behavior and drop `tags`.

**Fix specifics — pinpointed:**
1. **New gate `_check_schema_version(ops_conn)` in `run.py`**, called inside `run_dbv3_startup_gates` after the ops-table existence loop (`run.py:2244` region). Compares live ledger vs a repo-committed manifest `postgres/init/EXPECTED_LEDGER.txt` (one `filename<TAB>checksum` per init file, generated by new `scripts/gen_expected_ledger.sh` using the same checksum algorithm as `00a_schema_migrations.sql`). Assert: (a) every on-disk init file is in `schema_migrations` with matching checksum; (b) every ledger row maps to an on-disk file (catches the 51 orphan); (c) `alembic_version.version_num` == repo alembic head. On mismatch → `log.error("[DBV3] DECISION=BLOCK_START schema_version_drift=<detail>")` + `SystemExit(2)` (same fail-closed exit path as the existing gates, `run.py:2246` region).
2. **Manager-side mirror** (defense in depth — manager runs alembic): startup assertion in `nui/manager/manager.py` `lifespan()` (`:265-295`) that `alembic_version` == head; on drift, fail the readiness probe and surface on the Health page (manager must stay up to REPORT drift, not crash).
3. **Ordering:** P2-02 must land first (make the live ledger clean) or this gate blocks every boot fleet-wide.

**Acceptance tests:** `NS/tests/test_p2_schema_version_gate.py::test_missing_ledger_row_blocks_boot` (SystemExit 2), `::test_ledger_row_without_disk_file_blocks_boot` (the 51 case), `::test_checksum_mismatch_blocks_boot`, `::test_clean_ledger_passes`. Behavioral, not AST (per `feedback_test_gates_must_be_behavioral`). Restart coverage: gate runs on every boot by construction (inside `run_dbv3_startup_gates`, invoked `run.py:2389`); test asserts identical firing on a second simulated boot.
**NT Core validation:** custom-justified — engine never writes PG (14f); the ledger/alembic model is ours.
**Files expected to change:** `Nautilus_Strategies/strategies/run.py:2088-2247` (+gate), new `postgres/init/EXPECTED_LEDGER.txt`, new `scripts/gen_expected_ledger.sh`, `nui/manager/manager.py:265-295`, new NS+NT-V3 tests.
**Blocked-on-operator:** none to author; fleet-enable gated on P2-02 completing.

---

## P2-02 — Reconcile ledger drift: apply 44 + 50-lowercase, seal 51 into an init file — LIVE — M *(scope reduced from 4+1 to 2+1 after the mid-planning 45/46 apply)*

**Problem (evidence):** Remaining drift after the concurrent session's 45/46 apply:
- **44_funding_adjustments_unique.sql** — UNIQUE on `funding_adjustments(position_id, ts_event, adjustment_type)`; absent live (pg_indexes: pkey + 3 non-unique only). Its header mandates a **COUPLED cross-repo writer edit**: the bridge INSERT (`Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:5810`, `_insert_funding_adjustment`) must become `INSERT ... ON CONFLICT (position_id, ts_event, adjustment_type) DO NOTHING` in the same deployment or every replay raises `unique_violation`.
- **50_nui_commands_command_lowercase_check.sql** — lowercase CHECK on `nui_commands.command`; absent live (only status/lifecycle CHECKs); 2 live rows to validate against.
- **51_order_events_tags.sql** — in ledger (checksum `c3d8a64ff2a8b4501ab45de078de6a01`), no file on disk; live column `order_events.tags text[]` (type verified — closes agent UNKNOWN U-P2a).
- Known-open item per `NT-V3/CLAUDE.md §6` (44/45/46 "merged but NOT applied live… owe pre-APPLY + NOT VALID/VALIDATE runbooks at a writers-quiesced window") — 45/46 now applied by the concurrent session; **confirm with that session's operator log that they followed the runbook, then update CLAUDE.md §6**.

**Fix specifics — pinpointed:**
1. **Seal 51 first (CODE, no live op):** author `postgres/init/51_order_events_tags.sql` reproducing the live DDL exactly (`ALTER TABLE order_events ADD COLUMN IF NOT EXISTS tags text[]` + any index — capture `\d order_events` first) with a ledger INSERT carrying the already-recorded checksum. Makes rebuild-safe; satisfies P2-01 check (b).
2. **Apply 44 at a writers-quiesced window (LIVE), cross-repo-atomic:** drain-check (`SELECT pid,state,query FROM pg_stat_activity WHERE datname='nt_trading' AND state<>'idle'`); land the NS `ON CONFLICT DO NOTHING` edit (`nui_bridge_actor.py:5810`) in lockstep; build the unique index `CONCURRENTLY`; ledger-insert 44. (Low risk today — writer is dormant, F9 — but the coupling rule still applies for when Phase 5 activates it.)
3. **Apply 50-lowercase:** `ADD CONSTRAINT ... NOT VALID` → `SELECT count(*) FROM nui_commands WHERE command <> lower(command)` (expect 0; I-2 lowercased ingress) → `VALIDATE CONSTRAINT` → ledger-insert.
4. **Evidence:** before/after `\d funding_adjustments` / `\d nui_commands` + row counts into `docs/sys_docs/_evidence/2026-07/p2-02-ledger-reconcile.md`.

**Acceptance tests:** `NT-V3/tests/test_p2_ledger_reconcile.py::test_expected_ledger_matches_init_dir` (manifest == `ls postgres/init/*.sql` — CI-enforces the 51 file forever), `::test_44_writer_on_conflict_idempotent` (double-insert same funding event → 1 row, PG-backed), post-apply constraint-presence assertions. Restart coverage: fresh boot passes `run_dbv3_startup_gates` + P2-01 gate after apply.
**NT Core validation:** custom-justified; funding writer rides NT `PositionAdjusted` (`nui_bridge_actor.py:1453`) but constraint/idempotency is ours.
**Files:** new `postgres/init/51_order_events_tags.sql`, `nui_bridge_actor.py:5810`, `postgres/init/EXPECTED_LEDGER.txt`, evidence, tests. **LIVE applies** (44, 50-lowercase).
**Blocked-on-operator:** **Q-P2a** — authorize the writers-quiesced maintenance window + live applies.

---

## P2-03 — Finish the `live_trades` float→NUMERIC migration; switch reads/writes to NUMERIC — CODE+LIVE — L

**Problem (evidence):** `live_trades` holds **13 double-precision financial columns** live: `entry_price, exit_price, qty, pnl_usdt, fee_usdt, pnl_pct, fee_pct, stake_amount, current_price, upnl_usdt, entry_carry_mult, hold_hours` (`realized_return` already NUMERIC). Init 19 (`postgres/init/19_precision_and_position_fields.sql`) added NUMERIC(20,8) companions for 5 with a "dual-write then switch" plan that never completed: SDK writer writes float-only (`pg_trade_writer.py:280-295`, `_CLOSE_SET :92-97`); `pnl_usdt_num/fee_usdt_num` never written by any path (corroborated `postgres/audits/PG_AUDIT_01_2026-06-07.md:850-869`); reader float-primary (`pg_trades.py:102,227,232`, `_pg_row_to_sqlite_shape` casts `float()` on read); kill-switch aggregates `SUM(pnl_usdt)` over float (`nui/manager/pg_live_trades.py`, `ops/telegram-relay/kill_switch_daemon.py`). 133 live rows. Error magnitude today ~1e-14/row (PG_AUDIT_01) but categorically banned, and it feeds halt decisions.

**Current behavior:** money stored/summed in binary float; NUMERIC companions half-populated, unused as primary.

**Fix specifics — pinpointed:**
1. **Complete dual-write:** extend `pg_trade_writer.log_trade_open` INSERT (`:280-295`) + `_CLOSE_SET` (`:92-97`) to also write `entry_price_num/qty_num/exit_price_num/pnl_usdt_num/fee_usdt_num` via `Decimal(str(x))`. Resolve the bridge-vs-SDK writer divergence so ONE path owns `live_trades` writes (U-P2b: trace the deployed bind-mounted copy first).
2. **Backfill 133 rows:** idempotent live UPDATE `SET <num> = <float>::numeric(20,8) WHERE <num> IS NULL AND <float> IS NOT NULL` (init-19 backfill covered only 3 of 5 columns).
3. **Switch reads NUMERIC-primary:** `pg_trades.py:227-232` and every aggregation site → `COALESCE(<num>, <float>::numeric)`; keep float columns one release as rollback — **do NOT drop in the same PR** (drop = post-soak follow-up).
4. **Python round-trip:** psycopg2 returns `Decimal` for NUMERIC — readers surface Decimal, `float()` only at display/JSON boundary; audit every `float(row[...])` on these columns.
5. **Missing companions:** new `postgres/init/52_live_trades_numeric_completion.sql` adding NUMERIC companions for the unambiguous-money columns (`stake_amount, current_price, upnl_usdt`); derived ratios (`pnl_pct, fee_pct, hold_hours, entry_carry_mult`) per operator scope decision Q-P2b.

**Acceptance tests:** `NT-V3/tests/test_p2_live_trades_numeric.py::test_open_writes_numeric_columns`, `::test_close_writes_pnl_fee_numeric`, `::test_reader_returns_decimal_not_float`, `::test_killswitch_pnl_aggregation_uses_numeric`, `::test_backfill_idempotent`. Restart coverage: write trade → simulated crash+recon → `_num` values exact vs venue truth (no float drift).
**NT Core validation:** NT-native — aligns the PG projection with NT `Money/Quantity/Price` (Decimal-backed, `nautilus_trader/model/objects.pyx`); the defect is our float cast on write.
**Files:** `nui/sdk/pg_trade_writer.py:92-97,280-295`, `nui/manager/pg_trades.py:102,227-232`, `nui/manager/pg_live_trades.py`, `ops/telegram-relay/kill_switch_daemon.py` (aggregation sites), `nui_bridge_actor.py` (writer parity), new `postgres/init/52_*.sql`, tests. **LIVE backfill.**
**Blocked-on-operator:** **Q-P2b** (NUMERIC scope: money-only vs derived ratios too) + rides Q-P2a window.

---

## P2-04 — Float-on-finance sweep: operational tables (equity/risk/strategies/portfolio/quotes) — CODE+LIVE — L

**Problem (evidence):** Live `information_schema` sweep found these double-precision financial columns beyond live_trades:

| Table | Float financial columns | Writer site |
|---|---|---|
| `equity_snapshots` | `equity, open_pnl, drawdown_pct` (+ `ts` float-epoch → P2-05) | `nui/sdk/client.py:1140` |
| `risk_state` | `peak_equity` | **DDL-in-code** `NS shared/risk_state.py:32` (`DOUBLE PRECISION`) |
| `strategies` | `initial_equity, equity_peak` | `nui/sdk/client.py:1159` (already `CAST(? AS NUMERIC)` against a float column — type-confused) |
| `portfolio_stats` | `stat_value` (metrics incl. money rows) | `nui_bridge_actor.py:6091,6120` |
| `quote_snapshots` | `bid_price, ask_price, bid_size, ask_size, spread, spread_bps` | `nui_bridge_actor.py:6012` |

Template for correctness already in-schema: `order_events` (`price, quantity, commission, …` = NUMERIC) and `funding_adjustments` (NUMERIC(20,8)). Equity HWM / drawdown / peak — the kill-switch drawdown inputs — are float today.

**Fix specifics — pinpointed:**
1. New `postgres/init/53_operational_numeric.sql`: in-place `ALTER COLUMN <col> TYPE NUMERIC(20,8) USING <col>::numeric(20,8)` for low-frequency tables (`equity_snapshots`, `risk_state`, `strategies`, `portfolio_stats`) after drain-check; **companion+cutover** (P2-03 pattern) for hot-path `quote_snapshots` (or in-place if U-P2e write-rate measurement says safe).
2. **Fix DDL-in-code in lockstep:** `NS shared/risk_state.py:32` `peak_equity DOUBLE PRECISION` → `NUMERIC(20,8)` — this module CREATEs the table on fresh strategies; must change atomically with the live ALTER (anti-drift rule 10).
3. Writer edits: `client.py:1140,1159`, `nui_bridge_actor.py:6012,6091,6120` emit `Decimal(str(...))`; reader round-trip discipline as P2-03.

**Acceptance tests:** `NT-V3/tests/test_p2_operational_numeric.py` — per-table live-type assertion post-migration; `::test_risk_state_ddl_is_numeric` (parse the CREATE in risk_state.py); `::test_killswitch_drawdown_uses_numeric_peak`. Restart coverage: persist peak_equity → strategy restart → exact reload.
**NT Core validation:** NT-native Decimal objects upstream; projections custom.
**Files:** new `postgres/init/53_*.sql`, `nui/sdk/client.py:1140,1159`, `NS shared/risk_state.py:32`, `nui_bridge_actor.py:6012,6091,6120`, tests. **LIVE ALTERs** (drain-checked).
**Blocked-on-operator:** rides Q-P2a.

---

## P2-05 — Timestamp integrity: kill float-epoch columns, standardize timestamptz + documented ns-epoch — CODE+LIVE — M

**Problem (evidence):** Live sweep: **zero naive `timestamp without time zone` columns** (good). Three conventions coexist: (1) `timestamptz` — correct majority (`live_trades.entry_ts/exit_ts/created_ts`, `order_events.created_at`, …); (2) **BIGINT ns-epoch, documented** — correct (`order_events.ts_event/ts_init`, `funding_adjustments.ts_event/ts_init`, `live_trades.*_ns`; convention documented `26_entry_exit_ts_ns.sql:6-7`); (3) **DOUBLE PRECISION float-epoch — defect (~18 columns):** `metadata.updated_at`, `nui_logs.ts`, `nui_audit_log.ts`, `notification_events.created_at/sent_at`, `nui_commands.issued_at/completed_at/lease_expires_ts`, `equity_snapshots.ts` (redundant with its own `ts_ns`), `pair_locks.created_at`, `command_log.created_ts/sent_ts` (moot after P2-09), `strategies.last_heartbeat/last_data_ts/registered_at/peak_seeded_at`. All written by Python `time.time()` — verified sites: `nui/manager/helpers.py:47`, `nui/sdk/client.py:885,1143`, `nui/manager/commands.py:232,361,556`, `nui/manager/background.py:56`, `ops/telegram-relay/commands_writer.py:400`, `nui/manager/routers/strategies_2.py:357`; zero use `NOW()`.

**Fix specifics — pinpointed:**
1. **Convention (decision D-P2c):** recommend `timestamptz` for all float-epoch columns (none are NT-event hot paths; they're app/command/log stamps). New `postgres/init/54_timestamp_convention.sql`: `ALTER COLUMN <col> TYPE timestamptz USING to_timestamp(<col>)`. Drop redundant `equity_snapshots.ts` in favor of `ts_ns` (or convert and drop `ts_ns` — one convention per table).
2. Writer edits at the 10 verified sites: SQL `NOW()` (or tz-aware datetime param) replaces `time.time()`.
3. Retention jobs (`32_retention_policy.sql`, `42_operational_log_retention.sql`) compare these columns — update comparisons to timestamptz; update `tests/test_f006_operational_retention.py:167` (writes `ts` via `extract(epoch…)`).
4. Document the surviving BIGINT-ns convention (which columns, why: NT clock fidelity) in `docs/sys_docs/ARCHITECTURE.md` — mission requires the epoch convention be "documented".

**Acceptance tests:** `NT-V3/tests/test_p2_timestamp_convention.py::test_no_float_epoch_timestamp_columns` (live information_schema sweep — zero double-precision timestamp-named columns), `::test_writers_emit_tz_aware` (behavioral: written value is timestamptz; plus no `time.time()` at the 10 sites), `::test_retention_jobs_work_on_timestamptz`. Restart coverage: retention job runs correctly across a restart boundary.
**NT Core validation:** custom-justified (app timestamps; NT ns-epoch preserved on model tables).
**Files:** new `postgres/init/54_*.sql`, the 10 writer sites above, `tests/test_f006_operational_retention.py:167`, `docs/sys_docs/ARCHITECTURE.md`, tests. **LIVE ALTERs.**
**Blocked-on-operator:** **D-P2c** + rides Q-P2a.

---

## P2-06 — Recon-after-crash acceptance: prove "Binance is source of truth" for live_trades — CODE — M

**Problem (evidence):** Mission domain (b) + phase acceptance: recon passes after a simulated crash. Mechanism exists — NT engine recon gates trader start (`nautilus_core/.../system/kernel.py:1025-1037`); bridge PG↔venue lane: 60s jittered cycle (`nui_bridge_actor.py:868-901`), orphan/`cache_says_closed` pass (`:3558-3620`) — but **no crash-recon test exists** (Phase 0 §7). And the adapter error-swallow path (`adapters/binance/execution.py:548-550,619-621,670-672`) can mark recon success against empty venue state — "Binance is truth" degrades to "empty is truth". That adapter fix is **Phase 4**; Phase 2 owns the DB-side invariant + pins the gap.

**Fix specifics — pinpointed:**
1. New behavioral test `NS/tests/test_p2_recon_after_crash.py`: seed `live_trades` divergent (open row venue says closed, and inverse), run bridge recon against stubbed venue truth, assert PG converges (status/recon fields updated, orphan closed); re-run across a simulated actor restart (`on_start` re-executes).
2. Guard test: a `-1003`-induced EMPTY venue response must NOT close PG rows — will fail today; encode as `xfail(strict=True, reason="Phase 4: adapter error propagation")` — never `pytest.skip` (per `feedback_skip_in_acceptance_gates_is_silent_failure`).
3. No schema change; this is the mission-named acceptance deliverable + honest Phase-4 boundary pin.

**Acceptance tests:** `::test_pg_converges_to_venue_after_restart` (green), `::test_empty_venue_does_not_close_pg_rows` (strict xfail → flips green in Phase 4). Restart coverage: central.
**NT Core validation:** NT-native recon (`live/execution_engine.py`) + custom bridge lane — cite both.
**Files:** new `NS/tests/test_p2_recon_after_crash.py`; minimal test-seam in `nui_bridge_actor.py` recon entry if needed.

---

## P2-07 — Remove dead 01/11 cluster (fills, order_attempts, position_snapshots, strategy_state, ab_test_results, legacy audit_log) — CODE+LIVE — L

**Problem (evidence, all re-verified with fresh greps + live counts):** all 6 tables = 0 rows. Corrections vs the Phase 0 audit:
- `fills` is **NOT reader-free**: two live routes read it — `_fetch_realized_pnl_30d` (`nui/manager/pg_endpoints.py:426`, SELECT `:435-443`) → `GET /dashboard/overview` (`routers/dashboard.py:40,64`); and `compute_pnl_decomposition` (`nui/manager/pnl_decomposition.py:29`, 4× `FROM fills` `:81,90,99,108`) → `GET /strategies/{sid}/pnl_decomposition` (`routers/strategies.py:708,732`). Both permanently return empty (no writer) but must be neutralized BEFORE any drop.
- `ab_test_results`: one writer exists but in archived code (`NS strategies/archived/S7/S7_FundingCarryP1/ab_test.py:75`) — not deployed.
- `audit_log`: ONE live writer `nui/manager/routers/trades.py:445` (`reconcile_trade_closed` repair action) — repoint first.
- `order_attempts`, `position_snapshots`, `strategy_state`: zero writers/readers (fresh greps; NT-native `Cache.position_snapshots` is what code actually uses, `NS shared/seq_recovery.py:235`).
- **Boot-gate coupling:** `run.py:2223-2229` requires all 6 to exist — trim in same PR.

**Fix specifics — pinpointed (strict order):**
1. Repoint `trades.py:445` → `nui_audit_log` via the existing hash-chained writer (`nui/manager/commands.py:361` pattern), preserving the chain.
2. Neutralize `fills` readers: drop the fills-derived field from `/dashboard/overview` (`pg_endpoints.py:426-443`) or derive from `order_events`; delete or repoint `/pnl_decomposition` (`pnl_decomposition.py` + `routers/strategies.py:708-732`) — operator decision **Q-P2d** (it's an operator-facing affordance).
3. Trim boot gate `run.py:2223-2229` (keep `events`).
4. DROP via `alembic/versions/003_drop_dead_01_11_cluster.py` modeled exactly on `002_drop_dead_tables.py` (upgrade `DROP TABLE IF EXISTS … CASCADE`; faithful downgrade from `pg_dump --schema-only` capture in `backups/`). Init files stay FROZEN (baseline rule): init creates on fresh build, `alembic upgrade head` drops — matching live.
5. Drain-check + verify-before-destroy: pg_stat_activity clear; count=0 on each immediately pre-drop PLUS the grep-proven zero-writer evidence (the sufficient part); `\d` captures → `docs/sys_docs/_evidence/2026-07/p2-07-drop-cluster.md`.

**Acceptance tests:** `NT-V3/tests/test_p2_drop_dead_cluster.py::test_audit_write_lands_in_nui_audit_log`, `::test_dashboard_overview_no_fills_dependency`, `::test_boot_gate_no_dead_tables`, `::test_alembic_003_upgrade_downgrade_roundtrip`. Restart coverage: strategy boots green post-trim+drop.
**NT Core validation:** NT owns fills/positions/strategy state natively (`cache/cache.pyx` — position_snapshots, update_strategy; fills projected in order_events) — removal aligns with NT ownership.
**Files:** `nui/manager/routers/trades.py:445`, `pg_endpoints.py:426-443`, `pnl_decomposition.py` (+`routers/strategies.py:708-732`), `routers/dashboard.py:64`, `NS run.py:2223-2229`, new `alembic/versions/003_*.py`, evidence, tests. **LIVE alembic upgrade.**
**Blocked-on-operator:** **Q24** + **Q-P2d**.

---

## P2-08 — Remove legacy `commands` table + repoint command-history endpoint — CODE+LIVE — M

**Problem (evidence):** `commands` = 0 rows live; zero `INSERT INTO commands` in either repo. Only touchpoints: reader `GET /api/v1/strategies/{sid}/commands` (`routers/strategies_2.py:513-524`, `FROM commands` `:519`) — **UI command history reads the wrong table** (writes go to `nui_commands`; Plan 15 M-CL6 mandate still open); a can-never-match reaper UPDATE (`nui/manager/background.py:144-150`); boot-gate requirement (`run.py:2224`).

**Fix specifics — pinpointed:** (1) repoint `list_commands` → `FROM nui_commands` with column mapping from live `\d nui_commands` (`issued_at/lifecycle_state/…` — note `issued_at` becomes timestamptz after P2-05); (2) delete the dead reaper (`background.py:144-150`; `nui_commands` has its own stuck-command detection `commands.py:49-87`); (3) trim `run.py:2224`; (4) DROP in alembic 003 (or sibling 004) + drain-check + count-0 verify + evidence.
**Acceptance tests:** `NT-V3/tests/test_p2_drop_legacy_commands.py::test_command_history_reads_nui_commands` (seed nui_commands row → endpoint returns it), `::test_reaper_removed`, `::test_boot_gate_no_commands`. Restart: endpoint correct post-restart.
**NT Core validation:** custom-justified (durable command bus; NT `Trader.start/stop_strategy` in-process only).
**Files:** `routers/strategies_2.py:513-524`, `background.py:144-150`, `NS run.py:2224`, alembic, evidence, tests. **LIVE drop.** **Blocked:** **Q24**.

---

## P2-09 — Remove `command_log` (superseded by nui_commands.lifecycle_state) — CODE+LIVE — S/M

**Problem (evidence):** Live = **36 rows** (audit said 0 — CORRECTED). Writer only: `ops/telegram-relay/commands_writer.py:318` (`_write_command_log`, block `:299-327`); zero readers both repos. Lifecycle superseded by `nui_commands.lifecycle_state` (init 48). Float-epoch cols moot on drop. Not in boot gate.
**Fix specifics:** delete `_write_command_log` + call sites (`commands_writer.py:299-327`); capture the 36 rows to `docs/sys_docs/_evidence/2026-07/p2-09-command_log-rows.md` (operator-reviewable) before DROP; drain-check relay (stop/pause telegram-relay); alembic drop + faithful downgrade (init `28_telegram_relay_tables.sql:16` frozen).
**Acceptance tests:** `::test_no_command_log_writer`, `::test_lifecycle_available_from_nui_commands`, `::test_alembic_roundtrip`. Restart: relay restarts clean.
**NT Core validation:** custom-justified. **Files:** `commands_writer.py:299-327`, alembic, evidence, tests. **LIVE drop.** **Blocked:** **Q24**.

---

## P2-10 — Remove `order_book_snapshots` + bridge writer — CODE+LIVE — S/M

**Problem (evidence):** 0 rows; writer `nui_bridge_actor.py:6346` (`_upsert_order_book_snapshot`, called from `on_order_book_deltas` `:2188`); zero readers. Write-only copy of NT-native `Cache.order_book`. Also a bridge PG write-pressure/lock-contention surface (`nui_bridge_actor.py:501,581` comments).
**Fix specifics:** delete `_upsert_order_book_snapshot` (`:6338-6435`) + the write call (`:2160-2192`); **U-P2c first**: trace `on_order_book_deltas` for non-snapshot consumers — if snapshot-only, drop the book-deltas subscription too (no orphan path); alembic drop (init `21_sprint7_schema.sql:19` frozen) + downgrade; cross-repo atomic; drain-check bridge.
**Acceptance tests:** `::test_no_writer`, `::test_bridge_starts_without_snapshotter`, `::test_alembic_roundtrip`. Restart: bridge `on_start` clean.
**NT Core validation:** NT-native `Cache.order_book` is the source — removal aligns. **Files:** `nui_bridge_actor.py:2160-2192,6338-6435`, alembic, tests. **LIVE drop.** **Blocked:** **Q24**.

---

## P2-11 — Remove `queue_fill_alerts` → fold alert into `events` — CODE+LIVE — S

**Problem (evidence):** 0 rows; writer only `nui_bridge_actor.py:6445` (`_insert_queue_fill_alert` ← `_check_queue_fill` `:4785`); zero readers; alert duplicated to `log.warning`.
**Fix specifics:** repoint the alert to an `events` row (`category='queue_fill_alert'`) via the bridge's existing unified-events writer (init 43) — keeps the signal in the durable feed the UI reads; delete `_insert_queue_fill_alert`; alembic drop (init `21:75` frozen); cross-repo atomic; drain-check.
**Acceptance tests:** `::test_alert_lands_in_events`, `::test_no_queue_fill_alerts_writer`, `::test_alembic_roundtrip`. Restart: bridge clean.
**NT Core validation:** custom-justified. **Files:** `nui_bridge_actor.py` (writer→events), alembic, tests. **LIVE drop.** **Blocked:** **Q24**.

---

## P2-12 — Data-domain conformance register (a)–(e) + schema readiness — CODE — S

**Problem (evidence):** Mission enumerates five domains. Live-verified mapping:

| Domain | Satisfying tables (live) | Status / gap |
|---|---|---|
| (a) Binance raw data | `candles`, `candles_5m`, `funding_rates`, `market_caps`, `instruments` | Auto-updated (data-updater loop); boot freshness-gated (`run.py:2128-2207`). Gaps: "per-strategy customizable subscription on signup" is YAML-driven, not schema — recommend defer (Q-P2e); OHLCV columns are double-precision — market data, not position money; operator call whether the no-float rule extends here (Q-P2f, rec: price fields yes, LOW priority) |
| (b) Live trades, Binance = truth | `live_trades` + `order_events`, `reconciliation_log`, `strategy_instrument_claims` | Enforced by bridge recon + NT recon; proven by P2-06; float fixed by P2-03; swallow-gap = Phase 4 |
| (c) Per-strategy logs from inception | `nui_logs` (6052), `order_events` (1121), `events` (488), `nui_audit_log` (52, hash-chained) | Satisfied — BUT retention jobs (`32`,`42`) trim; verify cold-archive-before-trim (U-P2d) or decide inception-history policy (Q-P2g) |
| (d) User-command table, full history | `nui_commands` (lifecycle/correlation/idempotency) + `nui_audit_log` | Satisfied after P2-08/09 remove the two legacy shadows |
| (e) Per-strategy PnL: real, fees excluded+adjustable, funding accounted | `live_trades.pnl/fee(_num)`, `funding_adjustments`, `portfolio_stats`, `equity_snapshots` | **Partial.** Funding: schema READY (NUMERIC + BIGINT-ns; writer `_insert_funding_adjustment` `nui_bridge_actor.py:5810` wired to NT `PositionAdjusted` `:1453`) but **dormant at root cause — the Binance adapter never emits PositionAdjusted** (grep `nautilus_core/.../adapters/binance/` = zero `generate_position_adjusted`). Income-poller writer = **Phase 5** (accounting behavior, not schema). "Manually adjustable" = NO schema affordance exists — Q-P2h |

**Fix specifics:** (1) funding: Phase 2 = P2-02 unique constraint + idempotent writer only; pin Phase-5 dependency explicitly; (2) manual PnL adjustments: recommend a new append-only `pnl_manual_adjustments` table (`strategy_id, trade_id NULL, amount NUMERIC(20,8), currency, reason, operator, ts timestamptz`) via `postgres/init/55_pnl_manual_adjustments.sql` — auditable, never mutates the venue-truth projection (vs a live_trades column) — operator picks (Q-P2h); UI/command wiring = later phase; (3) deliverable `docs/sys_docs/DATA_DOMAINS_P2.md` (expanded register) + `NT-V3/tests/test_p2_data_domain_conformance.py` tying P2-03/04/05 type assertions together.
**Acceptance tests:** `::test_funding_adjustments_schema_ready`, `::test_pnl_manual_adjustments_schema` (if Q-P2h=build), `::test_command_history_complete_post_legacy_drop`.
**NT Core validation:** funding rides NT `PositionAdjusted` (`model/events/position.pyx`); manual adjustment custom-justified.
**Files:** new `docs/sys_docs/DATA_DOMAINS_P2.md`, optional `postgres/init/55_*.sql`, tests.
**Blocked-on-operator:** **Q-P2e/f/g/h**.

---

## Blocked-on-operator register

| # | Decision | Items |
|---|----------|-------|
| Q24 | Approve §6.3 removal list | P2-07/08/09/10/11 |
| Q-P2a | Writers-quiesced maintenance window + live ADD CONSTRAINT / ALTER TYPE / backfill applies | P2-02/03/04/05 (+07-11 drops) |
| Q-P2b | live_trades NUMERIC scope: money-only vs derived ratios too | P2-03 |
| D-P2c | Float-epoch timestamp convention: timestamptz (rec.) vs BIGINT-ns | P2-05 |
| Q-P2d | Keep vs delete `/strategies/{sid}/pnl_decomposition` endpoint | P2-07 |
| Q-P2e | Per-strategy raw-data subscription table now or later? (rec. later) | P2-12a |
| Q-P2f | Does no-float extend to OHLCV market data? (rec. price fields, LOW) | P2-12a |
| Q-P2g | Log "history from inception" vs retention trim — cold-archive policy | P2-12c |
| Q-P2h | Manual-PnL adjustment: append-only table (rec.) vs live_trades column | P2-12e |

## Non-goals (deferred, with owning phase)

Adapter recon error-propagation / -1003 false-success / zombie-node exit / order-query pagination → **Phase 4** (P2-06 pins as strict-xfail) · funding income-poller writer + equity fold-in → **Phase 5** · manual-adjustment UI/command → later phase · dropping retained float rollback columns → post-soak follow-up PR (never same PR as the read-switch) · dead-UI command wiring (M-CL4) + Telegram stale hard-codes → **Phase 9** · Redis stream publish-disable → deferred follow-up (not PG) · per-strategy data-subscription feature → feature phase · RLS/row-level security → security follow-up.

## UNKNOWN register (phase-local)

- ~~U-P2a~~ **RESOLVED by orchestrator cross-check:** `order_events.tags` is `text[]` (live information_schema, 2026-07-03) — init 51 can be authored.
- **U-P2b** (→P2-03): bridge vs SDK — which writer path owns `live_trades` in the deployed (bind-mounted) copy; trace per `feedback_audit_verify_through_mixin_chain` before touching writers.
- **U-P2c** (→P2-10): does `on_order_book_deltas` have any non-snapshot consumer? Determines whether the subscription itself is dropped.
- **U-P2d** (→P2-12c): do retention jobs cold-archive before trim (`32_retention_policy.sql` + `31_cold_archive_log.sql` job logic)?
- **U-P2e** (→P2-04): `quote_snapshots` write rate — companion-cutover vs in-place ALTER; measure at the window.
- **U-P2f** (new, →P2-02): confirm with the concurrent session's operator log that the 2026-07-03 07:01 UTC live apply of 45/46 followed the NOT VALID/VALIDATE runbook, then update the stale `NT-V3/CLAUDE.md §6` note ("44/45/46 not applied" — now only 44 remains).

## FIX_LOG

Append-only implementation record: [`FIX_LOG_P2.md`](FIX_LOG_P2.md). A fix/DDL without a FIX_LOG entry is a process violation → revert and redo. Every LIVE apply additionally records its drain-check output + before/after `\d` evidence path.

---

## Verification notes

**Planning-agent verification (live DB + fresh greps both repos, 2026-07-03):** full `information_schema` financial-column and timestamp sweeps across all 38 tables; float-epoch writer sites (10, all `time.time()`, zero `NOW()`); init-19 dual-column state + writer/reader float-primacy; boot gate read directly (`run.py:2088-2247`); removal candidates re-greped with corrections vs Phase 0 (`command_log`=36 rows not 0; `fills` has 2 wired-but-empty readers); `funding_adjustments` dormancy root-caused (adapter never emits `PositionAdjusted`); alembic `002_drop_dead_tables.py` read as the drop template.

**Orchestrator cross-check (same day, later):** re-queried the ledger and constraints — **corrected the agent's ledger claims**: ledger = 47 rows (not 45); `45_live_trades_status_check` + `46_strategy_id_foreign_keys` were applied live at 2026-07-03 07:01 UTC (mid-planning, by the concurrent session) — `chk_live_trades_status_valid` + 3 strategy FKs confirmed live; remaining unapplied = **44 + 50-lowercase only**; 51 remains ledger-only-no-file; `order_events.tags` = `text[]` (closes U-P2a); `command_log` 36 rows and `fills` reader sites independently confirmed. The undetected mid-planning schema change is Exhibit A for P2-01.

**Not verified this session (carried as UNKNOWNs):** U-P2b bridge-writer parity region (cited "~:6012" from prior audit); U-P2c/U-P2d/U-P2e as listed.
