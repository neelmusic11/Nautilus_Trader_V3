# Binance Accounting Task 4.7 Demo Reset Deployment Preparation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents are available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prepare the reviewed Phase 4 accounting release for a clean Binance demo-account reset, then stop until the operator confirms the external reset is complete.

**Architecture:** Extend the existing exact-head release contract with one independently tagged accounting-coordinator artifact; do not overwrite operational `latest` tags during preparation. Preserve the Task 4.6 runner, manager, and relay artifacts as immutable reviewed inputs, render the six strategy overlays with default-off reservation wiring, and retain a fail-closed deployment packet for a later reset/restart window. The reset stage starts from a new demo-account baseline: five Futures strategies receive fixed capital of `400 USDT` with leverage bounded to at most `3x`; S11 remains unleveraged Spot with `400 USDT`; all remaining signed balance belongs to HOUSE.

**Tech Stack:** Bash release contracts, Docker/Compose, Python 3.12, pytest, PostgreSQL/Alembic, NautilusTrader, YAML strategy overlays.

---

## Operator decisions and immutable boundaries

- [x] Current exchange state is disposable Binance demo state and does not block offline development.
- [x] The operator will reset the Binance demo account externally after preparation; automation must stop before that reset checkpoint.
- [x] S6 is AdaptiveTrend V11 HO: `at_v11_ho_binance_nt`, overlay `at-v11-ho.yml`, Strategies folder `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance`.
- [x] Fixed opening target is exactly `400 USDT` for S3, S4, S5, S6, S8, and S11; total fixed allocation is `2400 USDT`; signed residual is HOUSE.
- [x] S3/S4/S5/S6/S8 are Futures and may use at most `3x`, so each strategy's gross exposure ceiling is `1200 USDT`.
- [x] S11 is Spot and unleveraged; its inventory ceiling is `400 USDT`.
- [x] Default non-USDT Spot balances are excluded from strategy capital and retained as `HOUSE/UNALLOCATED_ASSETS`. They become strategy-accounting inputs only after an explicit user-selected trading-market opt-in; the reviewed S11 universe does not opt into USDC.
- [x] Existing strategy regime logic may select leverage below `3x`; preparation must not force every strategy to use exactly `3x`.
- [x] No signed exchange read, order cancellation, position close, demo reset, database reset/migration, container recreation, mode change, `latest` retag, or deployment occurs during offline preparation.
- [x] The dirty runtime worktree and protected evidence remain untouched; deployment consumes reviewed artifacts and separately backed-up ignored overlays.
- [x] Standing operator pre-approval for every reviewed Phase 4 and Phase 5
  demo step is recorded in
  `2026-11-19-binance-accounting-phase4-phase5-standing-authorization.md`.
  This removes repeat approval prompts but does not waive any evidence gate or
  stop condition.

## Chunk 1: Reconcile startup and release scope

### Task 1: Record the Task 4.7 hard gate

**Files:**
- Modify: `PROJECT_STARTUP_RECORD.md`
- Modify: `RISK_SNAPSHOT.md`
- Modify: `INITIAL_EXECUTION_CHECKLIST.md`
- Modify: `docs/superpowers/plans/2026-10-30-binance-pnl-phase4-execution.md`
- Create: `docs/sys_docs/_forensics/accounting/phase4/2026-11-19-task47-preparation.md`

- [x] Record exact NT/Strategies heads, Task 4.6 image IDs, live runtime worktree/image drift, database head `014`, stale pool, reconstructing epoch, zero active allocations, stopped coordinator, and unhealthy Futures runners.
- [x] Record the operator's disposable-demo decision and the separate external reset checkpoint without weakening database, artifact, or audit safety.
- [x] Record the six exact strategy IDs and the `400 USDT` / `3x` ceilings, including the S11 Spot exception.
- [x] Mark implementation allowed for offline preparation only; keep reset, migration, restart, observe, enforce, and canary actions unchecked.
- [x] Run `git diff --check` and verify protected untracked evidence is unchanged.
- [x] Commit only the reviewed startup/plan amendment with subject `docs(accounting): authorize task47 demo preparation` (`300da07`).

## Chunk 2: Add exact-head coordinator artifact proof

### Task 2: Capture release-contract RED

**Files:**
- Modify: `tests/accounting/test_release_lane.py`
- Modify: `scripts/test-accounting-release.sh`

- [x] Add failing tests requiring a Task 4.7 coordinator tag `nt-v3-accounting-task47-coordinator:<12sha>` with source `accounting-phase4-task47` and component label `accounting-coordinator`.
- [x] Require coordinator build inputs: `ops/accounting-coordinator/Dockerfile`, `Dockerfile.dockerignore`, `requirements.txt`, `main.py`, `repository.py`, `ledger.py`, `reconciliation.py`, `attribution.py`, and coordinator-used `nui/sdk` modules.
- [x] Require exact embedded file hashes plus offline import/construction smoke under `--pull=never --network none --read-only --rm`.
- [x] Require retained `pip freeze` and `dpkg-query` closure hashes, before/after image identity, and zero container references.
- [x] Require exactly one coordinator image build and forbid retagging operational `nt-v3-accounting-coordinator:latest`.
- [x] Run the focused tests and retain the expected RED before changing production release logic.

### Task 3: Implement the minimal coordinator release contract

**Files:**
- Modify: `scripts/test-accounting-release.sh`
- Modify: `tests/accounting/test_release_lane.py`

- [x] Extend the planned/build-input manifests without changing accounting runtime behavior.
- [x] Archive one clean Git context and build the coordinator once with exact revision/source/tree/component labels.
- [x] Verify coordinator source bytes, dependency closure, importability, default-off settings, and non-starting construction seams without secrets or network access.
- [x] Keep the Task 4.6 runner/manager/relay IDs immutable; Task 4.7 preparation does not rebuild them unless a reviewed product input changes.
- [x] Run focused tests, the full release-lane test file, `bash -n`, Ruff for touched Python, and `git diff --check`.
- [x] Commit with subject `test(accounting): verify task47 coordinator artifact` (`c2482f9`).

## Chunk 3: Prepare overlay and capital contracts

### Task 4: Validate all six strategy identities and reservation seams

**Files:**
- Modify only if a tracked contract is missing: `strategies.d/ns4dca-ctl.yml`
- Modify only if a template contract is missing: `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example`
- Modify: `tests/accounting/test_release_lane.py`
- Create: `docs/sys_docs/_forensics/accounting/phase4/task47-demo-reset/overlay-inventory.json`

- [x] Prove S3/S4/S5/S6/S8/S11 IDs against the Strategies source tree and historical fleet documents.
- [x] Prove the tracked S11 overlay and template use default-off `CAPITAL_RESERVATION_MODE`.
- [x] Inventory the five ignored operator overlays by path, mode, owner, bytes, SHA-256, compose project, and current service/container identity without copying them into Git.
- [x] Produce an exact reviewable patch that adds `CAPITAL_RESERVATION_MODE: ${CAPITAL_RESERVATION_MODE-off}` to each ignored overlay; do not apply it yet. This deliberately preserves the reviewed explicit-empty rejection contract; `${CAPITAL_RESERVATION_MODE:-off}` would silently convert an explicit empty value to `off`.
- [x] Render each proposed overlay with reservation mode `off` and `observe`, using dummy/non-secret environment placeholders where necessary; fail on missing or ambiguous interpolation.
- [x] Prove the current operational overlays, images, containers, and files remain byte-identical after preparation.

### Task 5: Freeze the allocation and leverage packet

**Files:**
- Create: `docs/sys_docs/_forensics/accounting/phase4/task47-demo-reset/fixed-targets.json`
- Create: `docs/sys_docs/_forensics/accounting/phase4/task47-demo-reset/reset-checklist.md`
- Test: `tests/accounting/test_release_lane.py`

- [x] Record exact fixed targets as Decimal strings: six entries of `400`, total `2400`, residual HOUSE.
- [x] Record Futures gross ceilings as Decimal strings: five entries of `1200`; record S11 Spot ceiling `400` and leverage `1`/not-applicable.
- [x] Prove S6 and S8 regime schedules never exceed `3x`; prove every other Futures deployment target is explicitly bounded to `3x` before a signed configuration mutation can occur.
- [x] Keep sizing fractions, slot rules, quantity flooring, exits, and lower regime leverage unchanged.
- [x] Add a fail-closed preflight: reset must refuse signed balance below `2400 USDT`, non-flat state, any open order, wrong pool/epoch, stale signed evidence, or any target/vector mismatch.
- [x] Record that no Binance withdrawal is used as a test.

## Chunk 4: Verify preparation and stop for operator reset

### Task 6: Run the complete offline preparation gate

**Files:**
- Modify: `docs/sys_docs/_forensics/accounting/phase4/2026-11-19-task47-preparation.md`
- Modify: `docs/superpowers/plans/2026-10-30-binance-pnl-phase4-execution.md`

- [x] Run Task 4.7 release-contract tests, full accounting tests, Strategies capital/entry-path tests, Compose renders, immutable migration hashes, Ruff, syntax/pycompile, and diff/status checks.
- [x] Build exactly one isolated coordinator image only after all non-build gates pass; retain its exact digest, labels, closures, smokes, and zero-reference proof.
- [x] Verify Task 4.6 runner/manager/relay artifacts are unchanged and still have zero runtime references.
- [x] Retain a deployment command packet but do not execute backup, migration, overlay mutation, retag, recreation, reset, signed read, or mode change.
- [x] Obtain sequential specification and quality/security reviews.
- [x] Commit the reviewed preparation evidence only after both reviews are clean.
- [x] Stop and ask the operator to reset the Binance demo account.

## Post-reset gate — subsequently authorized by the standing record

The preparation plan itself stopped at this boundary. The operator's later
standing authorization now covers the reviewed post-reset Phase 4 and Phase 5
demo steps, subject to every gate below and the authorization record's stop
conditions.

- [x] Operator confirms the Binance demo reset is complete.
- [x] Run fresh signed read-only proof of balance, flat positions, and zero open orders. The proof found `5000 USDT` Futures, `5000 USDT` Spot, zero Futures positions, zero Futures/Spot orders, and the expected unselected default `5000 USDC` booked to HOUSE rather than strategy capital.
- [x] Correct the two observed Binance demo position-row shapes with TDD while preserving fail-closed handling for non-flat zero leverage and unpaired margin evidence.
- [x] Re-run full accounting at the final product head: `1011 passed` with only the known UTC deprecation warning.
- [x] Build the final exact-head runner, manager, relay and coordinator artifacts once, run canonical Phase3 exact-runner reuse without a rebuild, and retain offline construction/closure proof.
- [x] Complete fresh specification and quality/security review of the post-reset proof and final artifacts.
- [x] Commit only the reviewed post-reset evidence and plan update.
- [x] Back up PostgreSQL and runtime overlays; record exact rollback paths.
- [x] Apply the reviewed migration chain through revision 018, including revisions 015 and 016, through the reviewed manager artifact.
- [x] Apply reviewed overlay patches and recreate only the named demo services with exact image IDs.
- [x] Activate new reconciled Spot and Futures epochs with the exact six-strategy vector and HOUSE residual.
- [x] Start in `STRATEGY_ACCOUNTING_MODE=shadow` and `CAPITAL_RESERVATION_MODE=observe`.
- [x] Correct the coordinator-only `order_events` read grant after the live
  observation path failed closed; prove least privilege and restart the valid
  observation baseline at `2026-11-19T23:38:47.535Z` without restarting or
  replacing the deployed coordinator.
- [ ] Complete at least 24 hours plus one funding event before any enforce canary.
- [x] Apply the standing operator pre-approval before `enforce` or a reviewed
  capital adjustment only after every immediately preceding evidence gate
  passes; stop and request input on any discrepancy rather than asking for the
  same approval again.
