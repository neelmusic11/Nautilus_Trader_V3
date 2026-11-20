# Task 4.7 Entry-Intent and Source-Settlement Repair Implementation Plan

> **Execution rule:** REQUIRED: Use superpowers:executing-plans in the current task. Do not delegate or spawn implementation agents unless the user explicitly requests it. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist exact observe-mode entry intent for all six strategies and replace transient Futures source-lag `BROKEN` cycles with a server-authoritative, fail-closed 180-second settlement state machine.

**Architecture:** Revision 019 splits Spot and Futures reconciliation authority, computes Futures wallet/margin truth under the pool/epoch lock, and owns an advisory-first watermark writer plus durable settlement windows. Strategies share one intent persistence helper, while six narrow entry adapters bind the recorded ID, quantity, and notional to the actual submitted order. Existing runtime remains on deployed `4c4a7fd` images; this plan ends at offline verified source and does not migrate, build, deploy, restart, change modes, or place/cancel orders.

**Tech Stack:** Python 3.12, PostgreSQL/Alembic, psycopg, pytest, Nautilus Trader strategy code, React/Babel checked-in dist, Playwright 1.65.0, Bash release contracts.

**Reviewed specification:** `docs/superpowers/specs/2026-11-20-task47-entry-intent-source-settlement-design.md` at NT `3784fb6b0e92545d29f1617f18608a23436103d7`; Strategies baseline `0aa85dae7a3764c57eda2b80b9249b105c8dabec`.

**Safety boundary:** The hourly `task47-shadow-observation` automation continues read-only. Development uses only isolated worktrees and disposable test databases/containers. Never read signed live credentials, call Binance, mutate the deployed database, touch running containers, reset accounts, change `shadow`/`observe`, or enable enforcement.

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
        'down_revision = "018_epoch_owned_accounting_progress"',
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

- [ ] **Step 4: Run state-machine tests and witness RED**

Run: `python3 -m pytest -q tests/accounting/test_019_accounting_source_settlement.py -k 'reconciliation or settlement or margin or no_window or symbol_risk' -x`

Expected: FAIL on missing table/functions.

- [ ] **Step 5: Implement the migration behavior minimally**

Implement the table/constraints/index, server expected-wallet helper, generic legacy rename/revoke, Spot wrapper, Futures function, effective reader, expiry materializer, and the three exact reader replacements. The Futures function owns status; callers cannot pass it. It reads the locked watermark/snapshot, computes expected wallet/margin, validates signed margin identity, and returns `reconciliation_run_id` plus all reviewed state fields.

- [ ] **Step 6: Implement typed repository methods**

Replace `record_reconciliation` with `record_spot_reconciliation` and `record_futures_reconciliation_with_settlement`; add a frozen result dataclass and `materialize_futures_source_settlement_expiry`.

- [ ] **Step 7: Run focused GREEN**

Run: `python3 -m pytest -q tests/accounting/test_019_accounting_source_settlement.py`

Expected: PASS with real disposable PostgreSQL.

- [ ] **Step 8: Add and run concurrency barriers**

Test journal append, reclassification, and existing-row watermark update against reconciliation in both commit orders. Assert the later operation blocks then uses newest committed state, no deadlock, one window, and no partial reconciliation.

Run: `python3 -m pytest -q tests/accounting/test_reservation_concurrency_pg.py -k 'source_settlement or watermark_reconciliation'`

Expected: PASS.

- [ ] **Step 9: Add downgrade parity and run it**

Capture pre-upgrade `pg_get_functiondef`, owner, ACL, and dependencies for the three readers; upgrade 019; verify replacements; downgrade with no settlement rows; compare exact pre/post state. Separately assert downgrade refuses with evidence.

Run: `python3 -m pytest -q tests/accounting/test_019_accounting_source_settlement.py -k 'upgrade or downgrade or immutable'`

Expected: PASS; 014/015/016 Git-object and SHA256 hashes unchanged.

- [ ] **Step 10: Commit the database state machine**

```bash
git add alembic/versions/019_accounting_source_settlement.py ops/accounting-coordinator/repository.py tests/accounting/test_019_accounting_source_settlement.py tests/accounting/test_reservation_concurrency_pg.py
git commit -m "feat(accounting): add bounded source settlement"
```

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

Run after each path: `python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py -k '<strategy_id>'`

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
- Modify: `tests/ui/accounting_strategy_wallets_manager.spec.js`
- Modify conditionally: manager fixture/source/dist files listed in the file map

- [ ] **Step 1: Write API/core REDs**

Add pending, effective-expired, margin-BROKEN, cold-start healthy, and healthy-but-attribution-incomplete responses. Assert exact reason precedence, `available=false`, null authoritative money, and no runner/YAML fallback.

- [ ] **Step 2: Run RED**

Run: `python3 -m pytest -q tests/accounting/test_strategy_wallet_api.py tests/test_capital_summary_core_projection.py -k 'settlement or attribution_incomplete' -x`

Expected: FAIL on missing settlement reason/status propagation.

- [ ] **Step 3: Implement only the minimal consumer change proved necessary**

Prefer SQL projection/coordinator response changes. Change manager JavaScript only if the RED shows the existing unavailable-money rendering accepts an unsafe shape. If JSX changes, rebuild checked-in Babel dist and require byte parity.

- [ ] **Step 4: Run API/core GREEN**

Run: `python3 -m pytest -q tests/accounting/test_strategy_wallet_api.py tests/test_capital_summary_core_projection.py tests/test_frontend_build.py`

Expected: PASS (with only the existing intentional frontend skip, if still present).

- [ ] **Step 5: Add four Playwright protocol flows**

Use `verifyWalletFlow` and exact flow names from the spec. Each Portfolio/Account click must capture before+after, reasons must match, all dependent money must be em dashes, and failures must write the next `NNN_error_*` frame.

- [ ] **Step 6: Bootstrap exact Playwright 1.65.0 privately**

Use a fresh `/tmp` runtime and the audited four ignored root links (`.bin/playwright`, `@playwright/test`, `playwright`, `playwright-core`). Verify all resolve to the same 1.65.0 prefix. Do not change `package.json`, lockfiles, or preserved frontend `node_modules`.

- [ ] **Step 7: Run focused RED then GREEN**

Run: `npx playwright test --config tests/ui/playwright.config.js tests/ui/accounting_strategy_wallets_manager.spec.js --grep 'Task 4.7|settlement|margin'`

Expected RED before fixture/API implementation; expected GREEN afterward with gap-free per-flow frames.

- [ ] **Step 8: Run full clean-root UI**

Remove only `tmp/screenshots/AccountingStrategyWallets`, then run:

`npx playwright test --config tests/ui/playwright.config.js tests/ui/accounting_strategy_wallets_manager.spec.js`

Expected: all tests PASS; inventory equals one unique directory per UI test (excluding request-only tests); zero unexpected error frames. Visually inspect and hash the decisive pending, expired, margin-BROKEN, and attribution-incomplete Portfolio/Account frames.

- [ ] **Step 9: Remove the temporary Playwright shim/runtime**

Confirm all four links and the temp prefix are absent; preserve frontend `node_modules` and screenshot evidence.

- [ ] **Step 10: Commit consumer/UI proof**

```bash
git add \
  tests/accounting/test_strategy_wallet_api.py \
  tests/test_capital_summary_core_projection.py \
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

- [ ] **Step 4: Run GREEN**

Run: `python3 -m pytest -q tests/accounting/test_release_lane.py`

Then: `STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration bash scripts/test-accounting-release.sh --check-planned phase4`

Expected: PASS at exact clean heads; no Docker build.

- [ ] **Step 5: Commit release contract**

```bash
git add scripts/test-accounting-release.sh tests/accounting/test_release_lane.py
git commit -m "test(accounting): bind task47 repair release inputs"
```

### Task 9: Full offline verification and sequential reviews

**Files:**
- No production edits expected
- Update plan checkboxes/evidence only after commands finish

- [ ] **Step 1: Verify exact heads and clean tracked/index state**

Record NT and Strategies commits, source-tree hashes, diff-check, protected untracked inventory, immutable 014/015/016 Git objects and SHA256, and absence of disposable containers/build clients.

- [ ] **Step 2: Run complete focused Task 4.7 backend gate**

```bash
python3 -m pytest -q \
  tests/accounting/test_019_accounting_source_settlement.py \
  tests/accounting/test_observation_coordinator.py \
  tests/accounting/test_reservation_concurrency_pg.py \
  tests/accounting/test_strategy_wallet_api.py \
  tests/test_capital_summary_core_projection.py \
  tests/accounting/test_release_lane.py
```

Expected: PASS; only explicitly known historical warnings.

- [ ] **Step 3: Run full accounting**

Run: `python3 -m pytest -q tests/accounting`

Expected: PASS with retained exact output and exit status.

- [ ] **Step 4: Run final Strategies suite at the manifest-bound head**

Use the Task 4.7 plus existing Phase4 strategy arrays from `scripts/test-accounting-release.sh`; expected PASS with no later source changes.

- [ ] **Step 5: Run deterministic frontend and full Playwright again**

Run `npm --prefix nui/manager/static/v3 run build`, assert zero tracked source/dist drift, run frontend contracts, then the full clean-root Playwright protocol. Preserve inventory/hashes and remove the private shim.

- [ ] **Step 6: Run static and immutable gates**

Run canonical Ruff scope, `py_compile`, JS syntax, `bash -n`, `git diff --check`, release manifest/build-input checks, default-off tests, and exact immutable migration hashes.

- [ ] **Step 7: Request fresh sequential reviews**

First request a full specification review at exact final heads. Only after CLEAN request a quality/security review. Any finding returns to RED/GREEN in a separate no-amend commit and re-runs affected/full gates.

- [ ] **Step 8: Stop before build/deployment**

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
