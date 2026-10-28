# Fleet Capacity Phase 1: Ownership Foundation Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the forward-compatible durable claim lifecycle, account namespace, and narrow PostgreSQL function boundary required by fleet capacity enforcement.

**Architecture:** Alembic revision 014 re-keys the existing claim table without editing frozen init SQL. Strategy runners retain SELECT plus narrowly scoped security-definer functions; direct mutation is denied. Existing active rows migrate to `QUARANTINED` and require evidence-based repair.

**Tech Stack:** PostgreSQL 16, Alembic, psycopg2, pytest

---

## Chunk 1: Schema, Functions, and Grants

**Spec:** `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/docs/superpowers/specs/2026-10-28-fleet-position-capacity-and-demo-mode-design.md`

### Task 1: Lock the migration contract with failing tests

**Files:**
- Create: `tests/test_014_position_capacity_claims.py`
- Create: `tests/test_position_capacity_claims_pg.py`
- Modify: `tests/test_assert_alembic_head_messages.py`

- [ ] Write tests asserting revision `014_position_capacity_claims` descends from `013_accounting_transfer_type`, creates the lifecycle columns/constraints, migrates legacy active rows to `QUARANTINED`, preserves `source`, `note`, `updated_at`, inactive history, and leaves one Alembic head.
- [ ] Add PostgreSQL integration tests for missing/invalid pool keys, no default namespace, same-pool conflict, different namespace/mode/account-type separation, stricter cross-strategy opposite-side conflict, exact numeric quantities, request idempotency, monotonic transitions, two consecutive entries on one instrument across a process restart, advisory-lock concurrency, and uncertain retry lookup.
- [ ] Add grant tests proving `strategy_user` cannot directly mutate the table but can execute the named reserve/update/read/quarantine functions.
- [ ] Run `pytest -q tests/test_014_position_capacity_claims.py tests/test_assert_alembic_head_messages.py`; expect failures because revision 014 does not exist.
- [ ] Run `NT_V3_PG_IMAGE=nt-v3-postgres:16-pgbr NT_V3_MANAGER_IMAGE=nt-v3-manager:latest pytest -q tests/test_position_capacity_claims_pg.py`; it reuses `tests.test_initdb_replay.fresh_initdb_container` and must fail only because the functions are absent.

### Task 2: Implement revision 014

**Files:**
- Create: `alembic/versions/014_position_capacity_claims.py`
- Modify: `scripts/role-separation-grants.sql`

- [ ] Implement stable `claim_id`, `request_id`, `pool_key`, `position_side`, venue/client identity, exact quantities, lifecycle, timestamps, and audit/reconciliation fields while preserving legacy `strategy_id`, `instrument_id`, `account_type`, `venue`, `source`, `active`, `updated_at`, and `note`. Map `active=true` for `QUARANTINED|RESERVED|SUBMITTED|PARTIAL|OPEN|EXIT_PENDING|FLAT_RETAINED` and `active=false` only for `RELEASED`; test the current runner's exact legacy SELECT after upgrade.
- [ ] Migrate every legacy active row to `QUARANTINED`; never infer flatness or ownership side. Constrain `position_side` to `LONG|SHORT|BOTH|SPOT`, mapping legacy Futures rows to `BOTH` and legacy Spot rows to `SPOT` while they remain quarantined.
- [ ] Add these exact SQL APIs, each `SECURITY DEFINER SET search_path = pg_catalog, public`, revoked from `PUBLIC`, owned by `nt_trading_ops`, and granted only to `strategy_user`: `reserve_strategy_position_claim(TEXT,UUID,TEXT,TEXT,TEXT,TEXT)`, `attach_strategy_position_claim_submission(TEXT,UUID,TEXT,TEXT)`, `advance_strategy_position_claim(TEXT,UUID,TEXT,TEXT,NUMERIC,NUMERIC,TEXT)`, `read_strategy_position_claims(TEXT,TEXT)`, and `quarantine_strategy_position_claim(TEXT,UUID,TEXT)`; reserve returns `(decision,claim_id,lifecycle_state,reason)` and every mutation returns the resulting lifecycle.
- [ ] Derive a transaction advisory lock from the first signed 64 bits of SHA-256 over `pool_key || E'\\x1f' || instrument_id`; hash collisions serialize conservatively. Validate the strategy exists. Any non-`RELEASED` claim by another strategy conflicts regardless of LONG/SHORT/BOTH in revision 014; the same request is idempotent.
- [ ] Enforce transitions `QUARANTINED->{OPEN|FLAT_RETAINED|RELEASED}`, `RESERVED->{SUBMITTED|QUARANTINED|RELEASED}`, `SUBMITTED->{PARTIAL|OPEN|QUARANTINED|RELEASED}`, `PARTIAL->{OPEN|EXIT_PENDING|QUARANTINED}`, `OPEN->{EXIT_PENDING|QUARANTINED}`, `EXIT_PENDING->{OPEN|FLAT_RETAINED|QUARANTINED}`, and `FLAT_RETAINED->{RELEASED|QUARANTINED}`; no transition leaves `RELEASED`. Release from `RESERVED|SUBMITTED` requires both quantities zero. A consecutive entry never reuses a retained request: under the same pool/instrument advisory lock, atomically retire the old `FLAT_RETAINED` row to `RELEASED` and create a new `RESERVED` claim with a fresh immutable `request_id`. Prove this across two entries and a restart.
- [ ] Insert an append-only `events(category='position_capacity', type=<action>, strategy_id, instrument_id, payload)` row in the same transaction for every accepted mutation, including reserve, attach-submission, every lifecycle advance, quarantine, and retained-row retirement/new-request creation; test mutation and audit roll back together.
- [ ] Revoke direct claim-table DML from `strategy_user`; grant SELECT and function EXECUTE only.
- [ ] Run the focused unit and PG suites; expect all Phase 1 tests to pass.
- [ ] Implement downgrade refusal before DDL when any strategy is online/paused or any row is outside legacy-compatible `QUARANTINED|FLAT_RETAINED|RELEASED`; test refusal leaves rows, functions, indexes, grants, and `alembic_version` intact.
- [ ] Run `NT_V3_PG_IMAGE=nt-v3-postgres:16-pgbr NT_V3_MANAGER_IMAGE=nt-v3-manager:latest pytest -q tests/test_initdb_replay.py tests/test_position_capacity_claims_pg.py`; expect one head `014_position_capacity_claims` with zero safety-test skips.
- [ ] Commit with `feat: add durable position capacity claims`.

### Task 3: Align configuration and documentation contracts

**Files:**
- Modify: `.env.example`
- Modify: `docs/QUICKSTART.md`
- Modify: `docs/OPERATOR_GUIDE.md`
- Modify: `docs/superpowers/plans/2026-10-25-binance-pnl-rolling-wallet-phased-implementation.md`

- [ ] Document required non-secret `NTV3_ACCOUNT_NAMESPACE`, pool-key derivation, immutability, and maintenance-only ownership transfer.
- [ ] Verify the accounting plan references revisions 015/016 and consumes rather than re-keys revision 014.
- [ ] Run `rg -n '013_extend_strategy_accounting|014_capital_reservations' docs/superpowers/plans/2026-10-25-binance-pnl-rolling-wallet-phased-implementation.md`; expect no matches.
- [ ] Run `git diff --check` and commit with `docs: document capacity ownership foundation`.

### Task 4: Phase verification

- [ ] Run `NT_V3_PG_IMAGE=nt-v3-postgres:16-pgbr NT_V3_MANAGER_IMAGE=nt-v3-manager:latest pytest -q tests/test_014_position_capacity_claims.py tests/test_position_capacity_claims_pg.py tests/test_initdb_replay.py tests/test_assert_alembic_head_messages.py tests/test_schema_migrations_drift.py`; require zero failures and zero safety-test skips.
- [ ] Run `git status --short` and confirm only known pre-existing user files remain untracked.
- [ ] Do not apply the migration to the live database until Phase 6 rollout; record the exact tested revision/hash.
