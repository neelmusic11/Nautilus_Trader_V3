# Phase F — PostgreSQL Hardening (promoted ahead of B migrations)

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

## Execution header
- **Status:** active, promoted ahead of B migrations where it protects live correctness, DB health, and migration trust. F-004 (incl. RC-002) is the first F item — migration trust must be restored before any other DB change.
- **Milestone:** F-004(=RC-002+F-004b)/F-002/F-001/F-003 → M1–M2; F-005/F-006 → M3; F-007/F-008 → post-correctness (P2).
- **Depends on:** RC-002 migration ledger (everything F depends on trustworthy migrations); M0 (live-DB evidence is in the PG audit, captured).
- **Blocks:** B.2/B.3 migrations (F-002 safety, F-001 DB pressure), BP-002 mutating CLI (F-003 atomic commands).
- **Locked decisions:** §7.7 Phase F spec; rule 1 (Done = query-plan/row-growth/restart artifacts); rule 9 (`CREATE INDEX CONCURRENTLY` on live, backup before live apply); ordering — do NOT bundle high-risk schema constraints (F-008) with index-only changes (F-005).
- **Source status (DOC-003):** `postgres/audits/PG_AUDIT_01_2026-06-07.md` is working-tree evidence — mark canonical/committed before F sign-off.
- **Definition of Done (phase):** per item — F-004 reports 200 + migration tests green; F-002 close `pnl_usdt` non-null + halt/HWM survives restart; F-001 bounded row growth + indexed query plans; F-003 duplicate consumer executes once + op_id idempotency; F-005 query plans use new indexes; F-006 retention prunes only eligible rows; F-007 no cross-strategy leakage / no live write break; F-008 each migration has tests + rollback.
- **Kill criterion:** any F migration that cannot ship with a rollback SQL + tested data does not ship (F-008 especially).
- **Per-item loop:** 8-step + 2×2 review + human checkpoint; tests-exist-first for F-001/F-002/F-003 (writer/query-plan/close-logging/duplicate-consumer).

## Items (status in 00_INDEX dashboard)
RC-002/F-004a migration ledger · F-004b reports endpoint · F-001 portfolio_stats · F-002 pnl/risk persistence · F-003 atomic commands · F-005 indexes · F-006 retention · F-007 security · F-008 schema.

---

## Carried verbatim from canonical master — Phase F spec (§7.7); PART 3 Phase-F table + per-item detail (RC-002/F-004a, F-004b, F-001…F-008)

### Phase F

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| F-001 | `portfolio_stats` upsert/index/retention | Open | P0 after migration drift is fixed. |
| F-002 | `pnl_usdt` and risk persistence | Open | P0 before restarts/migrations. |
| F-003 | Atomic/idempotent commands | Open | P0 before mutating lifecycle CLI. |
| F-004 | Reports endpoint + migration drift | Open | First F implementation item. |
| F-005 | Missing indexes | Open | After migration gate. |
| F-006 | Retention sweep | Open | After F-001/F-005 design is known. |
| F-007 | Security hardening | Open | After correctness-critical DB work. |
| F-008 | Schema hardening | Open | Split into small migrations; high-risk. |



<!-- ───────── carried section ───────── -->

### RC-002 / F-004a - Migration 36 Ledger and Init Count

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-002 / F-004a |
| Audit Finding Source | PG audit SCH-004; roadmap audit Section 11 |
| Current Code Location | `postgres/init/36_nui_commands_status_check.sql:1-38`; `tests/test_init_file_count.py:27` |
| Current Runtime Path | Postgres init/migration drift CI gates before DB changes. |
| Current Behavior | Migration 36 ends at `COMMIT;` without schema ledger row; expected count remains 37. |
| Expected Behavior | Migration file records itself and init-count test matches actual files. |
| Complexity Problem | Schema truth is split between file execution and ledger state. |
| Correctness Problem | Drift tests fail and cannot prove DB state. |
| Robustness Problem | Future migrations can be applied on an untrustworthy baseline. |
| Evidence | Revalidated exact lines with `nl`/`rg`. |

#### 2. Nautilus Core Engine Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. This is NT-V3 PostgreSQL schema governance. |
| Which Nautilus class/function/component is relevant? | None. |
| Is current NT-V3 code duplicating Nautilus behavior? | No. |
| Can the wrapper be removed? | No wrapper. |
| Can the code path be made more direct? | Yes, one migration ledger pattern across all migrations. |
| Is custom functionality truly required? | Yes, NT-V3 DB schema state. |
| Final decision | Keep migration ledger, repair drift directly. |

#### 3. Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Ledger row checksum expression differs from existing pattern | Existing migrations vary | Medium | Medium | Match established `schema_migrations` insert pattern exactly. |
| Live DB has stale renamed rows | PG audit `:273-286` | High | Medium | Separate on-disk fix from live ledger reconciliation; document operator step. |
| Updating count hides unintended extra init files | `EXPECTED_COUNT` gate | Low | Medium | Inspect file list before bump. |

#### 4. Implementation Instruction - RC-002 / F-004a

**Goal:** Restore migration trust before any Phase F database implementation.

**Files to Inspect**
- `postgres/init/36_nui_commands_status_check.sql:1-38`
- `postgres/init/*.sql`
- `tests/test_init_file_count.py:1-50`
- `tests/test_schema_migrations_drift.py`

**Files to Modify**
- `postgres/init/36_nui_commands_status_check.sql`
- `tests/test_init_file_count.py`
- Possibly docs/runbook for live ledger reconciliation

**Required Code Changes**
- Append the same `INSERT INTO schema_migrations(filename, checksum) ... ON CONFLICT DO NOTHING` pattern used by other migrations.
- Bump `EXPECTED_COUNT` only after confirming current init SQL count.
- Add or update test expectations for migration 36 ledger row.
- Document live DB remediation separately from code change.

**Code to Remove**
- None unless stale comments incorrectly describe A2.T3 count.

**Code to Keep**
- Keep the existing idempotent CHECK constraint body.

**Nautilus Core Alignment**
- Not Nautilus-owned. This is NT-V3 persistence governance.

**Complexity Impact**
- Reduces schema-state ambiguity.

**Correctness Impact**
- Makes migration gates trustworthy.

**Robustness Impact**
- Prevents future DB changes from stacking on a broken baseline.

**Dependencies and Co-dependencies**
- F-001/F-003/F-005/F-006/F-008 all depend on this.

**Blast Radius**
- Postgres init, CI, deployment runbooks. No strategy behavior change.

**Rollback Plan**
- Revert migration/test changes; do not alter live ledger until tested.

#### 5. Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Unit/CI | `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_schema_migrations_drift.py tests/test_init_file_count.py` | Validate migration gates | Pass | DB schema governance still broken |
| Static | `rg -n "36_nui_commands_status_check.sql|schema_migrations" postgres/init/36_nui_commands_status_check.sql` | Confirm ledger insert | Row present | Migration still untracked |



<!-- ───────── carried section ───────── -->

### F-004b - Reports Endpoint Schema Drift

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | F-004b |
| Audit Finding Source | PG audit SCH-003 |
| Current Code Location | `nui/manager/routers/reports.py:229` |
| Current Runtime Path | Manager `/reports/positions` API queries `live_trades`. |
| Current Behavior | Query orders by `opened_at`, a non-existent `live_trades` column per PG audit. |
| Expected Behavior | Query orders by existing `entry_ts`. |
| Complexity Problem | API assumes stale schema vocabulary. |
| Correctness Problem | Endpoint returns 500. |
| Robustness Problem | UI/report consumers lose position visibility. |
| Evidence | Revalidated `reports.py:229`. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. This is UI/reporting over NT-V3 DB. |
| Relevant Nautilus component | None directly; data originates from strategy/order events. |
| Is NT-V3 duplicating Nautilus behavior? | Reporting duplicates visibility, not execution. It remains custom. |
| Can wrapper be removed? | No; manager API is custom UI bridge. |
| Can code path be made more direct? | Yes, use current `live_trades.entry_ts`. |
| Is custom functionality required? | Yes for UI/reporting. |
| Final decision | Minimal schema-name fix plus regression test. |

#### Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Other reports still use stale columns | One confirmed line | Medium | Medium | Search reports/router code for `opened_at`. |
| Sorting changes behavior | `entry_ts` is intended entry timestamp | Low | Low | Confirm API expected newest positions first. |

#### Implementation Instruction - F-004b

Modify `nui/manager/routers/reports.py:229` to use `entry_ts`. Add or update a reports endpoint test that builds a row with `entry_ts` and asserts the endpoint/query does not reference `opened_at`. Keep route shape unchanged. Roll back by reverting the one-line query change.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Static regression | New test in manager reports tests | Ensure no `opened_at` in positions query | Pass | Stale schema remains |
| API smoke | `/reports/positions` against test DB | Endpoint works | 200 | Query still broken |



<!-- ───────── carried section ───────── -->

### F-001 - `portfolio_stats` Upsert, Index, and Retention

Pre-fix audit: `nui_bridge_actor.py:5538-5576` still plain-inserts portfolio stats; `diagnostics.py:431-449` and `risk.py:240-301` still use latest-value `DISTINCT ON` query shapes; PG audit `:65-110` confirms live CPU/disk impact.

Nautilus cross-check: Nautilus does not own UI portfolio stats. Custom DB projection remains required, but it should be an explicit latest-value projection, not unbounded history hidden behind the bridge actor.

Implementation instruction: add a migration with concurrent indexes suitable for the three query shapes; convert `_insert_portfolio_stat` and `_insert_portfolio_stats_batch` to upsert against the selected unique key; add retention only if historical stats remain. Do not change strategy trading behavior. Add writer tests and query-plan tests. Runtime validation must prove bounded row growth and lower query latency. Rollback: disable upsert change, drop new indexes if needed, restore insert path from backup.

### F-002 / ST-003 - PnL and Risk-State Persistence

Pre-fix audit: PG audit `:17-18` reports `pnl_usdt` NULL and false risk persistence; S11 config evidence includes `ns4dca_ctl_nt_config.yaml:288` and `ns4dca_ctl_nt_futures_config.yaml:59`; strategy code has persistence branches such as `Newstrategy4dcaCTL_NT_Futures.py:691`, `:1126`, `:1419`, `:1442`.

Nautilus cross-check: Nautilus can expose account/position state, but NT-V3 kill-switch persistence and `live_trades.pnl_usdt` are custom safety projections. Keep custom code, but make it direct and testable.

Implementation instruction: audit all `log_trade_close()` and close writer call sites for missing `pnl_abs`; set risk persistence true in configs sequentially with operator approval; add restart persistence test and close PnL test. Do not alter strategy sizing or exits. Rollback one strategy config at a time and restore risk_state row if needed.

### F-003 / BP-002 - Atomic and Idempotent Commands

Pre-fix audit: `nui/sdk/client.py:1290-1309` selects pending commands then updates rows without `status='pending'` guard or row lock; manager command queries/updates exist in `nui/manager/commands.py:55-66`, `:332`, `:431`, `:463`; bridge command updates exist in `nui_bridge_actor.py:4756`, `:5103`, `:5120`.

Nautilus cross-check: Nautilus does not own NT-V3 operator command persistence. Custom command bus remains required, but lifecycle commands must map explicitly to Nautilus strategy actions and not duplicate execution state.

Implementation instruction: write a failing duplicate-consumer test first. Replace select-then-update with transactional claim semantics. In PostgreSQL, prefer `SELECT ... FOR UPDATE SKIP LOCKED` or atomic `UPDATE ... WHERE status='pending' RETURNING`. If SQLite compatibility is required in tests, implement equivalent guarded update behavior without hiding DB differences. Add `op_id` uniqueness only with an idempotency test and migration. Block BP-002 until this passes.

> **CORRECTED ACCEPTANCE 2026-06-16 (drift, forensics `_forensics/2026-06-16/FINDING_force_exit_bridge_silent_noop_drift.md`).** The original duplicate-consumer test verified the **wrong invariant**: it proved a row is claimed exactly once, but not that the *capable* consumer executed it. The bridge fallback poll co-claimed `force_exit` yet cannot submit orders, so a bridge-won claim was a silent no-op marked `success=True`. **A correct acceptance test asserts that after a duplicate-consumer race on a `force_exit` row, a venue order was actually submitted by the capable consumer (the SDK), not merely that one row reached `done`.** Canonical fix (2026-06-16): force_exit is BRIDGE-EXCLUSIVE — the SDK excludes it from `check_commands`; the in-process NUIBridgeActor claims it and EXECUTES synchronously on the node loop via `cache.strategy()._handle_force_exit_command()`, marking the row done/failed from the result (no SDK-vs-bridge race; the prior silent ACK no-op is gone). Reaper now fails stale `pending`>180s rows (`no_consumer_claimed_timeout`) so a force_exit with no live consumer surfaces loudly instead of rotting. End-to-end venue-submission soak remains gated to Re-Arm.

### F-005 - Missing Concurrent Indexes

Pre-fix audit: PG audit lines `:292-361`, `:365-379`, `:985-999` identify missing indexes for `nui_commands`, `equity_snapshots`, `candles`, `funding_rates`, and `live_trades`. Revalidate each query shape before implementation with `rg` and, if safe, `EXPLAIN`.

Nautilus cross-check: DB indexes are NT-V3 persistence concerns, not Nautilus core.

Implementation instruction: after F-004, add migrations using `CREATE INDEX CONCURRENTLY` where live DB requires it. Do not bundle all high-risk schema constraints with index-only changes. Tests must verify SQL files, migration ledger rows, and query plan usage where available.

### F-006 - Retention Sweep

Pre-fix audit: PG audit says `nui_commands`, `equity_snapshots`, `strategy_events`, notification/audit/component logs lack retention. Revalidate current scripts (`scripts/hot-tier-trim.sh`, `postgres/init/32_retention_policy.sql`) before modifying.

Nautilus cross-check: Not Nautilus-owned.

Implementation instruction: add explicit retention jobs/windows per table, with conservative defaults and operator-configured periods. Never delete open trades or active command rows. Tests must seed old/new rows and prove only eligible rows are pruned.

### F-007 - DB Security Hardening

Pre-fix audit: PG audit `:52-57` covers RLS, NOTIFY payload sensitivity, privileges, raw exception leakage, audit hash chain. Revalidate each file before implementation.

Nautilus cross-check: Security around NT-V3 DB/API is custom; Nautilus does not solve cross-strategy DB exposure.

Implementation instruction: split into separate PRs: API exception sanitization, NOTIFY payload reduction, privilege scope, RLS, audit hash-chain fix. Operator decision required for RLS rollout. Tests must prove no cross-strategy leakage and no live write breakage.

### F-008 - Long-Term Schema Hardening

Pre-fix audit: PG audit `:45-49` covers financial `NUMERIC`, FK constraints, CHECK constraints, uniqueness, pooling. These are high-risk migrations.

Implementation instruction: do not start until F-004/F-005/F-006 are green. Split by table/constraint family. Each migration needs rollback, test data, and live write compatibility validation.



<!-- ───────── carried section ───────── -->

### 7.7 Phase F — PostgreSQL Hardening (NEW 2026-06-07, parallel workstream)

> Phase F is a separate parallel workstream, not a sub-phase of any other Phase. The §7.7 numbering reflects insertion position in this document. The canonical audit is at `postgres/audits/PG_AUDIT_01_2026-06-07.md` (86KB, 95 confirmed findings, 64 subagents) — read that first for full finding bodies with file:line and exact fix SQL.

**Source incident.** 2026-06-07 production investigation: PostgreSQL CPU was at constant 90%+ saturation. Root-cause tracing revealed the `portfolio_stats` DISTINCT ON query as the immediate trigger, but a full adversarial audit of all NT-V3 PostgreSQL patterns surfaced 13 CRITICAL and 32 HIGH additional findings spanning performance, trading correctness, concurrency, schema design, retention, and security.

**Disk exhaustion ETA: ~39 days from 2026-06-07 at current write rate.** F.1 and F.2 are time-critical.

**Sub-phases (8, all parallel-shippable unless noted):**

| Sub-phase | Scope | Priority | Estimated effort | Dependencies |
|---|---|---|---|---|
| **F.1** | `portfolio_stats` upsert + retention + covering indexes | CRITICAL — disk bomb | 1 day | Independent |
| **F.2** | Safety-critical data: `pnl_usdt` NULL fix + `risk_state_persistence_enabled: true` for all 10 fleet YAMLs | CRITICAL — kill-switch defeated | <1 day | Independent |
| **F.3** | Concurrency/TOCTOU: `pg_healer` single-transaction fix, `nui_bridge_actor` atomic recon-adopt lease claim, `client.py` non-atomic SELECT→UPDATE | CRITICAL — latent position corruption | 1-2 days | Independent |
| **F.4** | Schema drift: `reports.py:229` `opened_at` → `entry_ts`, migration 36 ledger INSERT, `test_init_file_count.py` EXPECTED_COUNT fix | CRITICAL — broken endpoint + broken CI | <1 day | Independent |
| **F.5** | Index remediation fleet: `nui_commands` partial index on status, `equity_snapshots` composite index, `candles` (instrument_id, timeframe, ts DESC), `funding_rates` (symbol, ts DESC), `live_trades` (strategy_id, entry_ts DESC) | HIGH — constant CPU/IO | 1 day | Independent; apply CONCURRENTLY |
| **F.6** | Retention policy sweep: `strategy_events` cron job, `nui_commands` DELETE done rows, `equity_snapshots` retention, `notification_events`/`nui_audit_log`/`nui_strategy_events`/`component_state_log` | HIGH — unbounded table growth | 1-2 days | Independent |
| **F.7** | Security hardening: Row-Level Security on `live_trades`, restrict `pg_notify ACCOUNT_STATE` payload, reduce `strategy_user` privilege scope, scrub raw exception leakage from API responses, fix audit log hash chain to cover `id` column | HIGH — cross-strategy data exposure | 2-3 days | Operator decision required on RLS rollout strategy |
| **F.8** | Long-term schema hardening: `DOUBLE PRECISION → NUMERIC` for financial columns, FK constraints on `strategy_id` across 15+ tables, CHECK constraints on `live_trades.status`, unique constraint on `funding_adjustments(position_id, ts_event)`, connection pool replacing per-call TCP opens | MEDIUM — structural correctness | 3-5 days | Schema changes require migration files |

**Recommended kickoff sequence:**

1. **F.2 immediately** — no schema change, no migration. Two actions: add `risk_state_persistence_enabled: true` to each of the 10 fleet strategy YAML configs; add `pnl_abs=pnl` to every `log_trade_close()` call site that omits it (NS4DCA lines 1147-1154 + 1459-1466; audit remaining strategies fleet-wide). Both changes have zero blast radius and directly restore kill-switch correctness.
2. **F.1 next** — disk exhaustion in ~39 days. Three-part fix: add covering CONCURRENTLY indexes, convert `_insert_portfolio_stats_batch()` from plain INSERT to upsert (requires a new unique index migration `40_portfolio_stats_covering_indexes.sql`), and revisit the 2026-04-30 "NEVER" retention override.
3. **F.4** — broken endpoint fix is a 1-line change to `reports.py:229` + a 3-line append to migration 36. No risk.
4. **F.5** — index suite, all CONCURRENTLY, zero downtime. Eliminates the constant seq scan CPU load across 6 tables.
5. **F.3** — latent TOCTOU bugs; safe to fix now before `pg_healer` is activated.
6. **F.6** — retention cron jobs; the tables are growing but not yet critical (unlike F.1).
7. **F.7** — security hardening; important but requires operator decision on RLS scope.
8. **F.8** — long-term structural work; ship as a background PR series.

**Standing rules** (same as all phases, per CLAUDE.md §1):

- 2×2 audit discipline + human checkpoint + 3-cycle cap on every Phase F PR
- Behavioural tests, not AST-only
- For F.1/F.5 (index migrations): apply via `CREATE INDEX CONCURRENTLY` — never block the live `live_trades` or `portfolio_stats` write path
- For F.2 (YAML config changes): restart each strategy container sequentially per `feedback_fleet_startup_throttle.md` — fleet restart sequential, never parallel
- For F.8 (schema changes): every `ALTER TABLE` ships as a numbered migration in `postgres/init/` with a matching rollback in `postgres/rollback/`; apply the same `schema_migrations` ledger INSERT pattern that migration 36 was missing

**Full finding bodies** (file:line + SQL + verification evidence for all 95 confirmed findings): `postgres/audits/PG_AUDIT_01_2026-06-07.md`

---

