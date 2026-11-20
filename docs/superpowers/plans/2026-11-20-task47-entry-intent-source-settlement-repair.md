# Task 4.7 Entry-Intent and Source-Settlement Repair Implementation Plan

> **Execution rule:** REQUIRED: Use superpowers:executing-plans in the current task. Do not delegate or spawn implementation agents unless the user explicitly requests it. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist exact observe-mode entry intent for all six strategies and replace transient Futures source-lag `BROKEN` cycles with a server-authoritative, fail-closed 180-second settlement state machine.

**Architecture:** Revision 019 splits Spot and Futures reconciliation authority, computes Futures wallet/margin truth under the pool/epoch lock, and owns an advisory-first watermark writer plus durable settlement windows. Strategies share one intent persistence helper, while six narrow entry adapters bind the recorded ID, quantity, and notional to the actual submitted order. Existing runtime remains on deployed `4c4a7fd` images; this plan ends at offline verified source and does not migrate, build, deploy, restart, change modes, or place/cancel orders.

**Tech Stack:** Python 3.12, PostgreSQL/Alembic, psycopg, pytest, Nautilus Trader strategy code, React/Babel checked-in dist, Playwright 1.65.0, Bash release contracts.

**Reviewed specification:** `docs/superpowers/specs/2026-11-20-task47-entry-intent-source-settlement-design.md` at NT `3784fb6b0e92545d29f1617f18608a23436103d7`; Strategies baseline `0aa85dae7a3764c57eda2b80b9249b105c8dabec`.

**Safety boundary:** The hourly `task47-shadow-observation` automation continues read-only. Development uses fresh Task 4.7 worktrees and disposable test databases/containers. Never read signed live credentials, call Binance, mutate the deployed database, touch running containers, reset accounts, change `shadow`/`observe`, or enable enforcement.

**Review rule:** Implementation stays in this task; the active governance rule forbids spawning implementation agents unless the user explicitly requests subagents. After each task commit, reuse the existing read-only reviewers for specification conformance followed by quality/security review. A finding is fixed by a separate RED/GREEN commit (never amend), the affected/full gates are rerun, and both reviews repeat before the next task.

---

## File map

### NT-V3

- Create `alembic/versions/019_accounting_source_settlement.py`: schema, protected reconciliation APIs, protected watermark writer, effective-state/expiry helpers, exact reader replacements, grants, and downgrade restoration.
- Create `tests/accounting/test_019_accounting_source_settlement.py`: static, upgrade/downgrade, state-machine, malformed-input, grants, parity, and no-window tests.
- Modify `ops/accounting-coordinator/repository.py`: protected watermark calls, split Spot/Futures reconciliation methods, typed settlement result, and expiry call.
- Modify `ops/accounting-coordinator/main.py`: cycle-start expiry, Futures settlement result, display gating/reasons, Spot-only reconciliation call.
- Modify `tests/accounting/test_observation_coordinator.py`: source outage/restart, margin, display, watermark, and exact coordinator behavior.
- Modify `tests/accounting/test_reservation_concurrency_pg.py`: both-order journal/watermark/reconciliation barriers and deadlock prevention.
- Modify `tests/accounting/test_strategy_wallet_api.py`: pending/expired/BROKEN/attribution-incomplete fail-closed API projections.
- Modify `tests/test_capital_summary_core_projection.py`: exact settlement reason propagation and no fallback.
- Modify `nui/manager/routers/reports.py`: require effective settlement `HEALTHY` in addition to attribution/freshness before exposing authoritative money and propagate exact settlement reason.
- Modify `tests/ui/manager_db_fixture_server.py`: deterministic Task 4.7 settlement fixture states only if RED proves the existing fixture cannot express them.
- Modify `tests/ui/accounting_strategy_wallets_manager.spec.js`: four protocol flows and retained screenshot assertions.
- Modify `scripts/test-accounting-release.sh`: revision-019 and Task 4.7 repair source hashes, exact test arrays, planned checks, and final Strategies head.
- Modify `tests/accounting/test_release_lane.py`: RED/GREEN release-manifest and command-contract tests.
- Modify `nui/manager/static/v3/nt_data.js`, `nui/manager/static/v3/components/v3_app.jsx`, or their checked-in dist outputs only if a witnessed API/UI RED proves existing fail-closed rendering is insufficient.

### Nautilus_Strategies

- Modify `strategies/shared/strategy_capital.py`: one private intent normalizer/persister used by off/observe/enforce paths.
- Modify `tests/test_fixed_capital_authorization.py`: authority-free/blocked/fresh observe intent and write-failure behavior.
- Modify `tests/test_strategy_accounting_entry_paths.py`: six-path actual ID/quantity/notional parity matrix.
- Modify the six reviewed adapters:
  - `strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py`
  - `strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py`
  - `strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py`
  - `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py`
  - `strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py`
  - `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py`
- Modify `strategies/S4/S4_RalliV1_Binance/tests/test_pending_state_registration.py`, `strategies/S5/S5_ElliotV5HO_30m_Binance/tests/test_pending_state_registration.py`, and path-local tests only where a specific adapter RED needs direct coverage.

---

## Task 0: Create and verify fresh Task 4.7 worktrees

**Source worktrees (read-only after creation):**
- NT reviewed plan head: `/home/neelesh/.config/superpowers/worktrees/NT-V3/binance-accounting-phase4-integration`; resolve and record its exact HEAD only after this corrected plan receives a CLEAN re-review
- Strategies reviewed baseline: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration` at `0aa85dae7a3764c57eda2b80b9249b105c8dabec`

**Fresh implementation worktrees:**
- NT: `/home/neelesh/.config/superpowers/worktrees/NT-V3/task47-entry-intent-settlement`
- Strategies: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/task47-entry-intent-settlement`

- [ ] **Step 1: Prove branch/worktree targets are absent**

Immediately after the reviewer returns CLEAN, write that exact reviewed NT commit to `/tmp/task47-reviewed-plan-head` and record the reviewer verdict beside it. This external lock is created after review to avoid a self-referential commit hash. Every Task 0 block must compare the integration worktree to the locked hash before acting.

```bash
set -euo pipefail
test -s /tmp/task47-reviewed-plan-head
REVIEWED_NT_TASK47_BASE="$(cat /tmp/task47-reviewed-plan-head)"
test "$(git rev-parse HEAD)" = "$REVIEWED_NT_TASK47_BASE"
NT_TASK47_BASE="$(git rev-parse HEAD)"
test -n "$NT_TASK47_BASE"
test ! -e /home/neelesh/.config/superpowers/worktrees/NT-V3/task47-entry-intent-settlement
test ! -e /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/task47-entry-intent-settlement
test -z "$(git branch --list codex/task47-entry-intent-settlement)"
test -z "$(git -C /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration branch --list codex/task47-entry-intent-settlement)"
```

- [ ] **Step 2: Create both worktrees from exact reviewed commits**

```bash
set -euo pipefail
test -s /tmp/task47-reviewed-plan-head
REVIEWED_NT_TASK47_BASE="$(cat /tmp/task47-reviewed-plan-head)"
test "$(git rev-parse HEAD)" = "$REVIEWED_NT_TASK47_BASE"
NT_TASK47_BASE="$(git rev-parse HEAD)"
test -n "$NT_TASK47_BASE"
git worktree add -b codex/task47-entry-intent-settlement \
  /home/neelesh/.config/superpowers/worktrees/NT-V3/task47-entry-intent-settlement \
  "$NT_TASK47_BASE"
git -C /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration \
  worktree add -b codex/task47-entry-intent-settlement \
  /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/task47-entry-intent-settlement \
  0aa85dae7a3764c57eda2b80b9249b105c8dabec
```

- [ ] **Step 3: Prove complete cleanliness and record immutable baselines**

```bash
set -euo pipefail
test -z "$(git -C /home/neelesh/.config/superpowers/worktrees/NT-V3/task47-entry-intent-settlement status --porcelain=v1 --untracked-files=all)"
test -z "$(git -C /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/task47-entry-intent-settlement status --porcelain=v1 --untracked-files=all)"
git -C /home/neelesh/.config/superpowers/worktrees/NT-V3/task47-entry-intent-settlement rev-parse HEAD^{tree}
git -C /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/task47-entry-intent-settlement rev-parse HEAD^{tree}
```

Expected: both status commands emit nothing. Record heads, tree hashes, and immutable revision 014/015/016 Git-object and SHA256 baselines in the external execution ledger. Do not copy any protected forensic files or `test-results/` into the new worktrees.

- [ ] **Step 4: Run focused clean-baseline tests before feature work**

From the fresh NT worktree:

```bash
set -euo pipefail
python3 -m pytest -q \
  tests/accounting/test_018_epoch_owned_accounting_progress.py \
  tests/accounting/test_observation_coordinator.py \
  tests/accounting/test_reservation_concurrency_pg.py \
  tests/accounting/test_strategy_wallet_api.py \
  tests/test_capital_summary_core_projection.py \
  tests/accounting/test_release_lane.py
```

From the fresh Strategies worktree:

```bash
set -euo pipefail
PYTHONPATH=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/task47-entry-intent-settlement \
python3 -m pytest -q \
  tests/test_fixed_capital_authorization.py \
  tests/test_strategy_accounting_entry_paths.py
```

Expected: both PASS before any feature edit. Use the already provisioned system/project toolchains; do not install or update dependencies, lockfiles, or shared environments. If either baseline fails, stop and classify before implementation.

All following NT commands run from the fresh NT worktree. All `Workdir: Nautilus_Strategies` commands run from the fresh Strategies worktree.

### Per-task review gate (Tasks 1–8)

After every task commit, stop with both implementation worktrees clean. Reuse the existing specification reviewer to compare the commit with the reviewed design, then reuse the existing quality/security reviewer. Do not start the next task until both are CLEAN. A finding must first receive a focused failing regression, then the minimum correction in a separate commit; rerun the focused and task-level full gates and repeat both reviews. This satisfies review separation without spawning a new implementation agent, which the active governance rule forbids unless the user explicitly requests subagents.

---

## Chunk 1: Database authority and durable settlement

### Task 1: Lock the revision-019 public contract with static REDs

**Files:**
- Create: `tests/accounting/test_019_accounting_source_settlement.py`
- Test: `tests/accounting/test_release_lane.py`

- [ ] **Step 1: Write static tests for exact revision identity and API surface**

Assert revision/down-revision, immutable 014/015/016 hashes, exact function signatures, fixed search paths, private/public grants, generic legacy rename/revoke, direct watermark DML revoke, three reader replacements, and downgrade restoration strings.

```python
def test_revision_019_declares_split_reconciliation_and_watermark_authority():
    source = REVISION_019.read_text()
    for fragment in (
        'revision = "019_accounting_source_settlement"',
        'down_revision = "018_epoch_owned_progress"',
        'record_spot_account_reconciliation_run',
        'record_futures_account_reconciliation_with_settlement',
        'advance_accounting_ingestion_watermark',
        '_effective_futures_source_settlement_state_019',
        'materialize_futures_source_settlement_expiry',
    ):
        assert fragment in source
```

- [ ] **Step 2: Run the static test and witness RED**

Run: `python3 -m pytest -q tests/accounting/test_019_accounting_source_settlement.py -x`

Expected: FAIL because revision 019 does not exist.

- [ ] **Step 3: Add the minimal revision scaffold**

Create the migration with only revision metadata and named SQL constants/functions sufficient for import; do not implement behavior yet.

- [ ] **Step 4: Re-run the static slice**

Run: `python3 -m pytest -q tests/accounting/test_019_accounting_source_settlement.py -x`

Expected: the API-name test passes; behavioral tests remain absent.

- [ ] **Step 5: Commit the contract scaffold**

```bash
git add alembic/versions/019_accounting_source_settlement.py tests/accounting/test_019_accounting_source_settlement.py
git commit -m "test(accounting): define task47 settlement contract"
```

### Task 2: Implement the protected watermark writer by TDD

**Files:**
- Modify: `alembic/versions/019_accounting_source_settlement.py`
- Modify: `tests/accounting/test_019_accounting_source_settlement.py`
- Modify: `ops/accounting-coordinator/repository.py`
- Modify: `tests/accounting/test_observation_coordinator.py`

- [ ] **Step 1: Add disposable-PostgreSQL RED cases**

Cover exact pool/epoch association, Futures endpoint, signed Spot symbol registry and endpoint allowlist, NULL/infinity/future/before-cutoff/overlap-after-cursor, blank/oversized revision, cursor/overlap regression, cross-domain calls, direct DML denial, Futures identity at/before cursor, and Spot identity NULL. Snapshot the watermark before each invalid call and assert byte-for-byte equality afterward.

- [ ] **Step 2: Run writer tests and witness RED**

Run: `python3 -m pytest -q tests/accounting/test_019_accounting_source_settlement.py -k 'watermark' -x`

Expected: FAIL because the writer/grants do not exist.

- [ ] **Step 3: Implement the six-argument SECURITY DEFINER writer**

The implementation must acquire `lock_accounting_pool_epoch` before watermark-row access, capture `clock_timestamp()` server-side, reject invalid/regressing input, derive only the bounded Futures cursor identity, preserve Spot NULL identity, and return the committed row.

- [ ] **Step 4: Replace repository direct watermark DML**

Add one private repository helper and call it from `persist_income_batch`, `persist_spot_batch`, and `advance_spot_watermarks`. Preserve the surrounding transaction and source-event conflict checks.

```python
def _advance_ingestion_watermark(self, cur, *, pool_id, epoch_id, endpoint,
                                 cursor_event_time, overlap_boundary):
    cur.execute(
        "SELECT * FROM public.advance_accounting_ingestion_watermark(%s,%s,%s,%s,%s,%s)",
        (pool_id, epoch_id, endpoint, cursor_event_time,
         overlap_boundary, self.revision),
    )
    return cur.fetchone()
```

- [ ] **Step 5: Run writer and repository GREEN**

Run: `python3 -m pytest -q tests/accounting/test_019_accounting_source_settlement.py tests/accounting/test_observation_coordinator.py -k 'watermark or persist_income_batch or persist_spot_batch'`

Expected: PASS; no direct runtime watermark DML remains in repository code.

- [ ] **Step 6: Commit the writer seam**

```bash
git add alembic/versions/019_accounting_source_settlement.py ops/accounting-coordinator/repository.py tests/accounting/test_019_accounting_source_settlement.py tests/accounting/test_observation_coordinator.py
git commit -m "fix(accounting): serialize ingestion watermarks"
```

### Task 3: Implement split reconciliation authority and state machine

**Files:**
- Modify: `alembic/versions/019_accounting_source_settlement.py`
- Modify: `ops/accounting-coordinator/repository.py`
- Modify: `tests/accounting/test_019_accounting_source_settlement.py`
- Modify: `tests/accounting/test_reservation_concurrency_pg.py`

- [ ] **Step 1: Add REDs for API/grants/no-window behavior**

Prove direct generic/private Futures calls fail, Spot wrapper returns a run ID unchanged, no-window/no-run is `RECONSTRUCTING`, initial exact tie is `HEALTHY`, and a forged expected amount or stale watermark is rejected.

- [ ] **Step 2: Add REDs for settlement and margin transitions**

Cover first coherent lag -> PENDING/STALE; repeated lag preserves deadline; aligned income -> RESOLVED/HEALTHY; deadline -> EXPIRED/BROKEN; wallet tie with margin mismatch -> immediate closed EXPIRED/BROKEN; PENDING then contradiction -> no open row and exact contradiction reason.

- [ ] **Step 3: Add REDs for reconciliation row compatibility**

Assert `evidence_watermark == locked_snapshot.raw_payload_hash`, symbol-risk lease succeeds after exact healthy settlement, and expiry reuses the same signed snapshot evidence while remaining authorization false.

- [ ] **Step 4: Add SQL-vs-Python expected-wallet differential REDs**

In real disposable PostgreSQL, seed the same baseline/journal into the SQL projection and the existing Python ledger oracle. Compare exact Decimal expected wallet for baseline-only, income, correction, and reclassification cases. Include reordered journal insertion and prove the server function uses the final locked durable classification rather than caller input.

- [ ] **Step 5: Add concurrency REDs before production code**

Barrier-test journal append, income reclassification, existing-row watermark update, and two simultaneous coordinators against reconciliation in both commit orders. Assert the later operation blocks then consumes newest committed state, no deadlock, exactly one open settlement window, one resolution/expiry transition, and no partial/duplicate reconciliation.

- [ ] **Step 6: Add full upgrade/downgrade lifecycle REDs**

Before upgrade, capture catalog/behavior for all three replaced readers, the legacy reconciliation API name/signature/owner/ACL, and the watermark table owner/ACL including `accounting_ingest` DML. After upgrade verify replacements, protected writer/new objects, legacy split/revokes, and direct DML denial. Downgrade with no settlement evidence and assert exact pre-019 definitions, owners, ACLs, dependencies, API name, and watermark DML grant are restored; separately assert downgrade refuses when evidence exists.

- [ ] **Step 7: Run every database RED before production implementation**

```bash
python3 -m pytest -q \
  tests/accounting/test_019_accounting_source_settlement.py \
  tests/accounting/test_reservation_concurrency_pg.py \
  -k 'reconciliation or settlement or margin or no_window or symbol_risk or expected_wallet_parity or two_coordinator or downgrade' \
  -x
```

Expected: FAIL on missing table/functions.

- [ ] **Step 8: Implement the migration behavior minimally**

Implement the table/constraints/index, server expected-wallet helper, generic legacy rename/revoke, Spot wrapper, Futures function, effective reader, expiry materializer, and the three exact reader replacements. The Futures function owns status; callers cannot pass it. It reads the locked watermark/snapshot, computes expected wallet/margin, validates signed margin identity, and returns `reconciliation_run_id` plus all reviewed state fields.

- [ ] **Step 9: Implement typed repository methods**

Replace `record_reconciliation` with `record_spot_reconciliation` and `record_futures_reconciliation_with_settlement`; add a frozen result dataclass and `materialize_futures_source_settlement_expiry`.

- [ ] **Step 10: Run the complete database GREEN**

```bash
python3 -m pytest -q \
  tests/accounting/test_019_accounting_source_settlement.py \
  tests/accounting/test_reservation_concurrency_pg.py \
  -k 'reconciliation or settlement or margin or no_window or symbol_risk or expected_wallet_parity or two_coordinator or watermark_reconciliation or downgrade'
```

Expected: PASS with real disposable PostgreSQL.

- [ ] **Step 11: Commit the database state machine**

```bash
git add alembic/versions/019_accounting_source_settlement.py ops/accounting-coordinator/repository.py tests/accounting/test_019_accounting_source_settlement.py tests/accounting/test_reservation_concurrency_pg.py
git commit -m "feat(accounting): add bounded source settlement"
```

- [ ] **Step 12: Run per-task reviews**

At the exact clean commit, request specification conformance review, then quality/security review. Any finding receives a new RED/GREEN commit and re-runs Steps 10–12; never amend.

---

## Chunk 2: Coordinator and strategy behavior

### Task 4: Integrate expiry, reconciliation, and display in the coordinator

**Files:**
- Modify: `ops/accounting-coordinator/main.py`
- Modify: `ops/accounting-coordinator/repository.py`
- Modify: `tests/accounting/test_observation_coordinator.py`

- [ ] **Step 1: Write coordinator REDs**

Add tests for cycle-start expiry before external fetch; account outage; income outage; no-new-snapshot; restart after deadline; exact run ID passed to daily baseline; Spot wrapper unchanged; pending/expired/margin reasons; and display eligibility equal to `settlement HEALTHY AND attribution ready`.

- [ ] **Step 2: Run RED**

Run: `python3 -m pytest -q tests/accounting/test_observation_coordinator.py -k 'settlement or expiry or display or spot_reconciliation' -x`

Expected: FAIL because `run_once()` still uses generic reconciliation and attribution-only display.

- [ ] **Step 3: Implement minimal coordinator integration**

Materialize expiry immediately after pool/epoch resolution and before venue I/O. Call the split Futures/Spot methods, use returned authoritative amounts/status/run ID, mark pool state with exact reason precedence, and compute display eligibility only from healthy settlement plus attribution readiness.

- [ ] **Step 4: Run GREEN and core projection parity**

Run: `python3 -m pytest -q tests/accounting/test_observation_coordinator.py tests/accounting/test_futures_ledger.py`

Expected: PASS; existing pure-Python reconciliation remains a caller assertion/differential oracle.

- [ ] **Step 5: Commit coordinator integration**

```bash
git add ops/accounting-coordinator/main.py ops/accounting-coordinator/repository.py tests/accounting/test_observation_coordinator.py
git commit -m "fix(accounting): settle delayed futures evidence"
```

### Task 5: Add the shared intent helper RED/GREEN

**Workdir:** Nautilus_Strategies

**Files:**
- Modify: `strategies/shared/strategy_capital.py`
- Modify: `tests/test_fixed_capital_authorization.py`

- [ ] **Step 1: Write shared-seam REDs**

Cover observe with absent/blocked/malformed/fresh authority; exact authority-free payload; no reservation/claim/lease; write failure diagnostic; enforce denial; byte-identical replay; and no replacement client ID.

- [ ] **Step 2: Run RED**

Run: `python3 -m pytest -q tests/test_fixed_capital_authorization.py -k 'observe and intent' -x`

Expected: FAIL because observe returns before intent on absent authority.

- [ ] **Step 3: Implement one private normalizer/persister**

Both `record_shadow_entry_intent` and `prepare_fixed_capital_entry` call the helper. Observe catches only evidence-write failure and always returns the original submitted quantity; enforce retains exact fail-closed behavior.

- [ ] **Step 4: Run GREEN**

Run: `python3 -m pytest -q tests/test_fixed_capital_authorization.py`

Expected: PASS.

- [ ] **Step 5: Commit shared seam**

```bash
git add strategies/shared/strategy_capital.py tests/test_fixed_capital_authorization.py
git commit -m "fix(accounting): persist observational entry intent"
```

### Task 6: Bind all six adapters to actual submitted economics

**Workdir:** Nautilus_Strategies

**Files:**
- Modify: six strategy files listed in the file map
- Modify: `tests/test_strategy_accounting_entry_paths.py`
- Modify: path-local S4/S5 tests when needed

- [ ] **Step 1: Expand the six-path RED matrix**

For each S3/S4/S5/S6/S8/S11 entry, capture the submitted order and recorded intent. Assert one stable ID and exact Decimal quantity/notional equality. Include failure before the seam, persistence failure, failure after the seam, fresh observe authority with evaluated quantity different from legacy submission, and enforce approval.

- [ ] **Step 2: Run RED**

Run: `python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py`

Expected: FAIL on at least the pre-seam attempt and S4/S5 quantity mismatch cases.

- [ ] **Step 3: Make narrow adapter changes one strategy at a time**

Create the client order ID once before observe-only evidence reads, compute the actual quantity/notional before intent, pass those exact values, narrow catch scopes, and submit the same order object. Do not change signals, sizing, leverage, order class, or route behavior.

- [ ] **Step 4: Run each adapter GREEN before moving on**

Run after each path, in this order:

```bash
set -euo pipefail
python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py -k 's3'
python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py -k 's4'
python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py -k 's5'
python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py -k 's6'
python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py -k 's8'
python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py -k 's11'
```

Expected: selected strategy cases PASS and no duplicate order.

- [ ] **Step 5: Run the complete Strategies boundary**

Run:

```bash
python3 -m pytest -q \
  tests/test_fixed_capital_authorization.py \
  tests/test_strategy_accounting_entry_paths.py \
  strategies/S4/S4_RalliV1_Binance/tests/test_pending_state_registration.py \
  strategies/S5/S5_ElliotV5HO_30m_Binance/tests/test_pending_state_registration.py \
  strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_integration.py \
  strategies/S3/S3_MacheteV8b_Binance/tests/test_capacity_drift_guard.py
```

Expected: PASS.

- [ ] **Step 6: Commit six adapters**

```bash
git add \
  strategies/shared/strategy_capital.py \
  tests/test_fixed_capital_authorization.py \
  tests/test_strategy_accounting_entry_paths.py \
  strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py \
  strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py \
  strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py \
  strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py \
  strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py \
  strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py
git commit -m "fix(accounting): bind intent to submitted entries"
```

If a path-local regression test changed, append only that exact file to this command after reviewing `git diff --name-only`; never stage a strategy directory wholesale.

Record the exact Strategies commit; NT release manifests must bind it and no later Strategies edit is allowed without refreshing/re-running the contract.

---

## Chunk 3: Consumer evidence, manifests, and final gates

### Task 7: Prove API/UI fail-closed behavior

**Files:**
- Modify: `tests/accounting/test_strategy_wallet_api.py`
- Modify: `tests/test_capital_summary_core_projection.py`
- Modify: `nui/manager/routers/reports.py`
- Modify: `tests/ui/accounting_strategy_wallets_manager.spec.js`
- Modify conditionally: manager fixture/source/dist files listed in the file map

- [ ] **Step 1: Write API/core REDs**

Add pending, effective-expired, margin-BROKEN, cold-start healthy, and healthy-but-attribution-incomplete responses. Assert exact reason precedence, `available=false`, null authoritative money, and no runner/YAML fallback.

- [ ] **Step 2: Add four Playwright protocol RED flows before consumer code**

Use `verifyWalletFlow` and exact flow names from the spec. Each Portfolio/Account click must capture before+after, reasons must match, all dependent money must be em dashes, and failures must write the next `NNN_error_*` frame.

- [ ] **Step 3: Bootstrap exact Playwright 1.65.0 privately**

Use a fresh `/tmp` runtime and the audited four ignored root links (`.bin/playwright`, `@playwright/test`, `playwright`, `playwright-core`). Write the exact runtime prefix to `/tmp/task47-playwright-runtime.current`, verify all four links resolve to the same 1.65.0 prefix, and route every Playwright `--output` below the private runtime. Do not change `package.json`, lockfiles, or preserved frontend `node_modules`; never allow the default unignored repository `test-results/` path to materialize.

- [ ] **Step 4: Run backend and UI REDs**

```bash
set -uo pipefail
TASK47_BACKEND_RED_LOG="$(mktemp /tmp/task47-backend-red.XXXXXXXX.log)"
TASK47_UI_RED_LOG="$(mktemp /tmp/task47-ui-red.XXXXXXXX.log)"
set +e
python3 -m pytest -q \
  tests/accounting/test_strategy_wallet_api.py \
  tests/test_capital_summary_core_projection.py \
  -k 'settlement or attribution_incomplete' -x \
  |& tee "$TASK47_BACKEND_RED_LOG"
TASK47_BACKEND_RED_STATUS="${PIPESTATUS[0]}"
npx playwright test --config tests/ui/playwright.config.js \
  tests/ui/accounting_strategy_wallets_manager.spec.js \
  --output="$(cat /tmp/task47-playwright-runtime.current)/test-results-red" \
  --grep 'Task 4.7|settlement|margin' \
  |& tee "$TASK47_UI_RED_LOG"
TASK47_UI_RED_STATUS="${PIPESTATUS[0]}"
set -e
test "$TASK47_BACKEND_RED_STATUS" -ne 0
test "$TASK47_UI_RED_STATUS" -ne 0
grep -E 'FAILED|ERROR' "$TASK47_BACKEND_RED_LOG"
grep -E 'failed|error' "$TASK47_UI_RED_LOG"
```

Expected: backend FAIL on missing settlement reason/status propagation and UI FAIL because the fixture/API cannot yet produce the reviewed states safely.

- [ ] **Step 5: Implement only the minimal consumer and fixture changes**

Update `nui/manager/routers/reports.py` so authoritative money requires effective settlement `HEALTHY` plus attribution/freshness and exact reason precedence. Add only the deterministic fixture states required by the RED. Change manager JavaScript only if the RED shows the existing unavailable-money rendering accepts an unsafe shape. If JSX changes, rebuild checked-in Babel dist and require byte parity.

- [ ] **Step 6: Run focused backend and UI GREEN**

```bash
set -euo pipefail
python3 -m pytest -q \
  tests/accounting/test_strategy_wallet_api.py \
  tests/test_capital_summary_core_projection.py \
  tests/test_frontend_build.py
npx playwright test --config tests/ui/playwright.config.js \
  tests/ui/accounting_strategy_wallets_manager.spec.js \
  --output="$(cat /tmp/task47-playwright-runtime.current)/test-results-green" \
  --grep 'Task 4.7|settlement|margin'
```

Expected: backend PASS (with only the existing intentional frontend skip, if still present) and focused Playwright PASS with gap-free frames.

- [ ] **Step 7: Run full clean-root UI**

Remove only `tmp/screenshots/AccountingStrategyWallets`, then run:

`npx playwright test --config tests/ui/playwright.config.js tests/ui/accounting_strategy_wallets_manager.spec.js --output="$(cat /tmp/task47-playwright-runtime.current)/test-results-full"`

Expected: all tests PASS; inventory equals one unique directory per UI test (excluding request-only tests); zero unexpected error frames. Visually inspect and hash the decisive pending, expired, margin-BROKEN, and attribution-incomplete Portfolio/Account frames.

- [ ] **Step 8: Remove the temporary Playwright shim/runtime**

Confirm all four links, the temp prefix, `/tmp/task47-playwright-runtime.current`, and repository `test-results/` are absent; preserve frontend `node_modules` and screenshot evidence under ignored `tmp/`.

- [ ] **Step 9: Commit consumer/UI proof**

```bash
git add \
  tests/accounting/test_strategy_wallet_api.py \
  tests/test_capital_summary_core_projection.py \
  nui/manager/routers/reports.py \
  tests/ui/accounting_strategy_wallets_manager.spec.js
git commit -m "test(accounting): prove settlement display fails closed"
```

Append `tests/ui/manager_db_fixture_server.py` and only the exact manager source/dist files if their witnessed RED required changes. Stage only paths actually changed; never stage the whole static tree, screenshot artifacts, or protected prior forensics.

### Task 8: Bind the release contract to final cross-repo source

**Files:**
- Modify: `tests/accounting/test_release_lane.py`
- Modify: `scripts/test-accounting-release.sh`

- [ ] **Step 1: Write release-contract REDs**

Require revision 019, repository/coordinator, API/core/UI tests, every changed strategy adapter/shared test, exact final Strategies head, immutable 014/015/016 hashes, and Task 4.7 prebuild commands. Require the currently deployed observation images to remain historical and never be retagged.

- [ ] **Step 2: Run RED**

Run: `python3 -m pytest -q tests/accounting/test_release_lane.py -k 'task47 or planned or manifest' -x`

Expected: FAIL on stale source hashes/missing revision and tests.

- [ ] **Step 3: Update only exact hashes/lists/commands**

Do not build an image. Add `--check-planned phase4`/`--verify-build-inputs phase4` coverage for final NT and Strategies inputs and the new UI protocol source.

- [ ] **Step 4: Run unit GREEN while the release-contract files are dirty**

Run: `python3 -m pytest -q tests/accounting/test_release_lane.py`

Expected: PASS. Do not run the clean-source manifest commands yet; they must reject a tracked dirty tree.

- [ ] **Step 5: Commit release contract**

```bash
git add scripts/test-accounting-release.sh tests/accounting/test_release_lane.py
git commit -m "test(accounting): bind task47 repair release inputs"
```

- [ ] **Step 6: Run clean committed-head manifest gates**

```bash
set -euo pipefail
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/task47-entry-intent-settlement \
  bash scripts/test-accounting-release.sh --check-planned phase4
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/task47-entry-intent-settlement \
  bash scripts/test-accounting-release.sh --verify-build-inputs phase4
```

Expected: both PASS at exact clean heads; no Docker build. A failure is corrected in a new commit, never by amend, followed by both commands again.

### Task 9: Full offline verification and sequential reviews

**Files:**
- Create only after all commands pass: `docs/sys_docs/_forensics/accounting/phase4/2026-11-20-task47-offline-repair-verification.md`
- Create only after all commands pass: `docs/sys_docs/_forensics/accounting/phase4/task47-offline-repair-verification/` containing the complete raw ledger and `index.json`
- No product/test edits expected

**Execution contract for Steps 1–7:** Run these steps in one persistent Bash PTY/session. Start the session exactly as Step 1 specifies and do not split later code blocks into fresh shells. `set -euo pipefail` makes any failed producer/tee pipeline terminate the session. `set -x` plus the UTC `PS4` records every command, working directory, and timestamp in the raw session transcript. If the session is lost or any command fails, retain the failed ledger; before restarting, move only `/tmp/task47-offline-verification.current` into that failed ledger as `restart-pointer-<UTC>.txt`, then create a fresh unique ledger from Step 1. Never append to or reuse a prior ledger.

- [ ] **Step 1: Create an external durable command ledger and verify clean heads**

```bash
set -euo pipefail
NT_TASK47=/home/neelesh/.config/superpowers/worktrees/NT-V3/task47-entry-intent-settlement
STRATEGIES_TASK47=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/task47-entry-intent-settlement
if [[ -e /tmp/task47-offline-verification.current ]]; then
  FAILED_TASK47_LEDGER="$(cat /tmp/task47-offline-verification.current)"
  case "$FAILED_TASK47_LEDGER" in
    /tmp/task47-offline-verification.*) ;;
    *) exit 1 ;;
  esac
  test -d "$FAILED_TASK47_LEDGER"
  mv /tmp/task47-offline-verification.current \
    "$FAILED_TASK47_LEDGER/restart-pointer-$(date -u +%Y%m%dT%H%M%S.%NZ).txt"
fi
test ! -e /tmp/task47-offline-verification.current
TASK47_LEDGER="$(mktemp -d /tmp/task47-offline-verification.XXXXXXXX)"
printf '%s\n' "$TASK47_LEDGER" > /tmp/task47-offline-verification.current
PS4='+ $(date -u +%Y-%m-%dT%H:%M:%S.%NZ) cwd=$PWD command: '
set -x
exec > >(tee "$TASK47_LEDGER/session.log") 2>&1
git -C "$NT_TASK47" status --porcelain=v1 --untracked-files=all | tee "$TASK47_LEDGER/nt-status-before.log"
git -C "$STRATEGIES_TASK47" status --porcelain=v1 --untracked-files=all | tee "$TASK47_LEDGER/strategies-status-before.log"
test ! -s "$TASK47_LEDGER/nt-status-before.log"
test ! -s "$TASK47_LEDGER/strategies-status-before.log"
git -C "$NT_TASK47" rev-parse HEAD HEAD^{tree} | tee "$TASK47_LEDGER/nt-head-tree.log"
git -C "$STRATEGIES_TASK47" rev-parse HEAD HEAD^{tree} | tee "$TASK47_LEDGER/strategies-head-tree.log"
cd "$NT_TASK47"
```

Expected: both status logs are empty. Record UTC start/completion, cwd, exact command, exit status, bytes, and SHA256 for every following log. Record immutable 014/015/016 Git objects/SHA256 and absence of disposable containers/build clients before testing.

- [ ] **Step 2: Run complete focused Task 4.7 backend gate**

```bash
set -o pipefail
python3 -m pytest -q \
  tests/accounting/test_019_accounting_source_settlement.py \
  tests/accounting/test_observation_coordinator.py \
  tests/accounting/test_reservation_concurrency_pg.py \
  tests/accounting/test_strategy_wallet_api.py \
  tests/test_capital_summary_core_projection.py \
  tests/accounting/test_release_lane.py \
  |& tee "$TASK47_LEDGER/focused-backend.log"
```

Expected: PASS; only explicitly known historical warnings.

- [ ] **Step 3: Run full accounting with retained output**

```bash
python3 -m pytest -q tests/accounting |& tee "$TASK47_LEDGER/full-accounting.log"
```

Expected: PASS with retained exact output and exit status.

- [ ] **Step 4: Run the exact final Strategies suite**

From `$STRATEGIES_TASK47`:

```bash
set -o pipefail
cd "$STRATEGIES_TASK47"
PYTHONPATH="$STRATEGIES_TASK47" python3 -m pytest -q \
  tests/test_fixed_capital_authorization.py \
  tests/test_capital_reservation_lifecycle.py \
  tests/test_futures_risk.py \
  tests/test_order_sizing.py \
  tests/test_phase3_fill_funding_evidence.py \
  tests/test_s11_order_cancel_coverage.py \
  tests/test_s6_live_stop_regressions.py \
  tests/test_strategy_accounting_runner.py \
  tests/test_strategy_capital_config.py \
  tests/test_strategy_accounting_entry_paths.py \
  strategies/shared/tests/test_fill_handlers.py \
  strategies/S4/S4_RalliV1_Binance/tests/test_pending_state_registration.py \
  strategies/S5/S5_ElliotV5HO_30m_Binance/tests/test_pending_state_registration.py \
  strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_integration.py \
  strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_leverage.py \
  |& tee "$TASK47_LEDGER/strategies-main.log"
PYTHONPATH="$STRATEGIES_TASK47" python3 -m pytest -q \
  strategies/S3/S3_MacheteV8b_Binance/tests/test_capacity_drift_guard.py \
  |& tee "$TASK47_LEDGER/strategies-s3.log"
```

Expected: PASS and the Strategies head/status is unchanged afterward.

- [ ] **Step 5: Run deterministic frontend contracts**

```bash
cd "$NT_TASK47"
npm --prefix nui/manager/static/v3 run build |& tee "$TASK47_LEDGER/frontend-build.log"
git diff --exit-code -- nui/manager/static/v3 |& tee "$TASK47_LEDGER/frontend-diff.log"
python3 -m pytest -q \
  tests/test_frontend_build.py \
  tests/test_capital_summary_core_projection.py \
  tests/test_sdk_settings.py \
  |& tee "$TASK47_LEDGER/frontend-contracts.log"
```

- [ ] **Step 6: Run the full clean-root Playwright protocol and inventory it**

Bootstrap the same audited private Playwright 1.65.0 runtime/four links from Task 7, remove only `tmp/screenshots/AccountingStrategyWallets`, then:

```bash
npx playwright test --config tests/ui/playwright.config.js \
  tests/ui/accounting_strategy_wallets_manager.spec.js \
  --output="$TASK47_LEDGER/playwright-test-results" \
  |& tee "$TASK47_LEDGER/playwright-full.log"
find tmp/screenshots/AccountingStrategyWallets -type f -name '*.png' -print0 \
  | sort -z | xargs -0 sha256sum > "$TASK47_LEDGER/screenshot-sha256.txt"
find tmp/screenshots/AccountingStrategyWallets -mindepth 1 -maxdepth 1 -type d \
  | sort > "$TASK47_LEDGER/screenshot-flow-dirs.txt"
find tmp/screenshots/AccountingStrategyWallets -type f -name '*error*' \
  | sort > "$TASK47_LEDGER/screenshot-error-frames.txt"
test "$(find tmp/screenshots/AccountingStrategyWallets -mindepth 1 -maxdepth 1 -type d | wc -l)" -eq 46
test "$(find tmp/screenshots/AccountingStrategyWallets -type f -name '*.png' | wc -l)" -eq 389
test "$(find tmp/screenshots/AccountingStrategyWallets -type f -name '*error*' | wc -l)" -eq 2
grep -Fx 'tmp/screenshots/AccountingStrategyWallets/task45_insufficient_house/014_error_insufficient_house.png' \
  "$TASK47_LEDGER/screenshot-error-frames.txt"
grep -Fx 'tmp/screenshots/AccountingStrategyWallets/task45_insufficient_strategy_free_capital/014_error_insufficient_strategy_free_capital.png' \
  "$TASK47_LEDGER/screenshot-error-frames.txt"
while IFS= read -r flow_dir; do
  expected=1
  while IFS= read -r png; do
    number="$(basename "$png" | cut -d_ -f1)"
    test "$number" = "$(printf '%03d' "$expected")"
    expected=$((expected + 1))
  done < <(find "$flow_dir" -maxdepth 1 -type f -name '*.png' | sort)
done < "$TASK47_LEDGER/screenshot-flow-dirs.txt"
```

Expected: 47 Playwright tests PASS, exactly 46 UI flow directories (one request-only test has no flow), 389 PNGs, gap-free numbering, and only the two pre-existing explicitly expected insufficient-capital error frames. Visually inspect and hash the ten-frame pending, expired, margin-BROKEN, and attribution-incomplete flows, including decisive Portfolio and Account frames. No matching external design-reference images exist for these data-state flows; record that explicitly instead of claiming pixel-reference parity. Remove and prove absent all four private links and the temp runtime afterward.

- [ ] **Step 7: Run exact static/default-off/manifest gates**

```bash
NT_REVIEWED_BASE="$(git merge-base HEAD codex/binance-accounting-phase4-integration)"
test -n "$NT_REVIEWED_BASE"
mapfile -d '' NT_CHANGED_PY < <(git diff --diff-filter=ACMR --name-only -z "$NT_REVIEWED_BASE"..HEAD -- '*.py')
test "${#NT_CHANGED_PY[@]}" -gt 0
python3 -m ruff check "${NT_CHANGED_PY[@]}"
python3 -m py_compile "${NT_CHANGED_PY[@]}"
cd "$STRATEGIES_TASK47"
mapfile -d '' STRATEGIES_CHANGED_PY < <(git diff --diff-filter=ACMR --name-only -z 0aa85dae7a3764c57eda2b80b9249b105c8dabec..HEAD -- '*.py')
test "${#STRATEGIES_CHANGED_PY[@]}" -gt 0
# The six frozen monolithic adapters intentionally retain historical section-local
# imports and compact arithmetic (E402/E702/E741 plus legacy unused compatibility
# imports). Apply Ruff's fatal correctness rules to every changed Strategies Python
# file, then the complete configured rule set to the new shared seam and its tests.
python3 -m ruff check --select E9,F63,F7,F82 "${STRATEGIES_CHANGED_PY[@]}"
python3 -m ruff check \
  strategies/shared/strategy_capital.py \
  tests/test_fixed_capital_authorization.py \
  tests/test_strategy_accounting_entry_paths.py
python3 -m py_compile "${STRATEGIES_CHANGED_PY[@]}"
cd "$NT_TASK47"
node --check tests/ui/accounting_strategy_wallets_manager.spec.js
bash -n scripts/test-accounting-release.sh
git diff --check
python3 -m pytest -q \
  tests/accounting/test_release_lane.py::test_phase3_platform_and_runner_mode_wiring_defaults_off \
  tests/test_sdk_settings.py::test_from_env_defaults_when_unset \
  tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_accepts_only_supported_values \
  tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_defaults_off_and_is_immutable \
  tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_rejects_unsupported_values
STRATEGIES_REPO="$STRATEGIES_TASK47" bash scripts/test-accounting-release.sh --check-planned phase4
STRATEGIES_REPO="$STRATEGIES_TASK47" bash scripts/test-accounting-release.sh --verify-build-inputs phase4
git status --porcelain=v1 --untracked-files=all | tee "$TASK47_LEDGER/nt-status-after.log"
git -C "$STRATEGIES_TASK47" status --porcelain=v1 --untracked-files=all | tee "$TASK47_LEDGER/strategies-status-after.log"
test ! -s "$TASK47_LEDGER/nt-status-after.log"
test ! -s "$TASK47_LEDGER/strategies-status-after.log"
```

Recompute and compare immutable 014/015/016 Git-object and SHA256 baselines, prove both tracked/index states clean, and prove no labelled disposable containers/build clients remain. Do not prune or mutate images/cache in this offline source cycle.

- [ ] **Step 8: Commit one documentation-only evidence handoff**

End the persistent Steps 1–7 shell so `session.log` is closed and flushed. In a new shell, read and validate the unique ledger pointer, create `docs/sys_docs/_forensics/accounting/phase4/task47-offline-repair-verification/`, and copy the complete ledger into it without editing the raw bytes. Create `index.json` covering every non-index file with semantic name, exact command/section, UTC start/completion basis from `session.log`, cwd, exit status, bytes, and SHA256; assert the index has no missing/stale/unhashed local file. Remove `/tmp/task47-offline-verification.current` only after the committed bundle matches the source ledger byte-for-byte.

Create `docs/sys_docs/_forensics/accounting/phase4/2026-11-20-task47-offline-repair-verification.md` with exact source heads, every command/result/log SHA, screenshot inventory/hash, immutable hashes, explicit no-reference-image status, and the continuing runtime blockers. Stage only the handoff and complete indexed raw bundle, then commit:

```bash
set -euo pipefail
TASK47_LEDGER="$(cat /tmp/task47-offline-verification.current)"
case "$TASK47_LEDGER" in
  /tmp/task47-offline-verification.*) ;;
  *) exit 1 ;;
esac
test -d "$TASK47_LEDGER"
TASK47_BUNDLE=docs/sys_docs/_forensics/accounting/phase4/task47-offline-repair-verification
test ! -e "$TASK47_BUNDLE"
cp -a -- "$TASK47_LEDGER" "$TASK47_BUNDLE"
diff -qr --exclude=index.json -- "$TASK47_LEDGER" "$TASK47_BUNDLE"
```

Now create `index.json` and the Markdown handoff with `apply_patch`; review both. Then validate and commit in a fresh fail-fast shell:

```bash
set -euo pipefail
TASK47_LEDGER="$(cat /tmp/task47-offline-verification.current)"
case "$TASK47_LEDGER" in
  /tmp/task47-offline-verification.*) ;;
  *) exit 1 ;;
esac
TASK47_BUNDLE=docs/sys_docs/_forensics/accounting/phase4/task47-offline-repair-verification
test -d "$TASK47_LEDGER"
test -d "$TASK47_BUNDLE"
diff -qr --exclude=index.json -- "$TASK47_LEDGER" "$TASK47_BUNDLE"
test -f "$TASK47_BUNDLE/index.json"
python3 - "$TASK47_BUNDLE" <<'PY'
import hashlib, json, pathlib, sys
bundle = pathlib.Path(sys.argv[1])
index = json.loads((bundle / "index.json").read_text())
records = {record["local_file"]: record for record in index["records"]}
actual = {str(path.relative_to(bundle)) for path in bundle.rglob("*") if path.is_file() and path.name != "index.json"}
assert set(records) == actual
for relative, record in records.items():
    data = (bundle / relative).read_bytes()
    assert record["bytes"] == len(data)
    assert record["sha256"] == hashlib.sha256(data).hexdigest()
PY
git add \
  docs/sys_docs/_forensics/accounting/phase4/2026-11-20-task47-offline-repair-verification.md \
  docs/sys_docs/_forensics/accounting/phase4/task47-offline-repair-verification
git diff --cached --check -- ':!docs/sys_docs/_forensics/accounting/phase4/task47-offline-repair-verification/*.log'
git commit -m "docs(accounting): record task47 offline repair proof"
```

Then rerun `git diff --check`, both clean statuses, immutable comparisons, raw-bundle index completeness/SHA validation, `--check-planned phase4`, and `--verify-build-inputs phase4` at the documentation-only head. Any failure is fixed in a separate commit and all these head/provenance gates repeat.

- [ ] **Step 9: Request fresh sequential final reviews**

First request a full specification review at exact final heads. Only after CLEAN request a quality/security review. Any finding returns to RED/GREEN in a separate no-amend commit and re-runs affected/full gates.

- [ ] **Step 10: Stop before build/deployment**

Report the reviewed clean source heads, test counts, screenshot evidence, manifest hashes, and remaining rollout blockers. Do not build, migrate, deploy, restart, reset, change modes, or enable enforcement without a separate explicit checkpoint.

---

## Completion checklist

- [ ] Every production change has a witnessed, correctly failing RED first.
- [ ] No test was weakened to accommodate implementation.
- [ ] Spot behavior and watermark identity remain unchanged.
- [ ] Observe submission behavior is unchanged; intent equals actual submitted ID/quantity/notional.
- [ ] Futures settlement cannot authorize on caller-selected expected/status/watermark.
- [ ] Margin contradiction, outage, restart, and concurrency paths are fail-closed.
- [ ] UI screenshot chains are gap-free and show dashes/no fallback.
- [ ] Revisions 014/015/016 remain byte/object immutable.
- [ ] Both repositories are clean and exact release manifests pass.
- [ ] Deployed `4c4a7fd` runtime remains untouched; hourly monitoring continues.
