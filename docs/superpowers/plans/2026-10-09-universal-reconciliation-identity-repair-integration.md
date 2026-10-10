# Universal Reconciliation Identity Repair Integration Plan

> **For agentic workers:** execute this plan in the isolated integration worktree; do not merge or deploy from this branch. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebase the unpublished Task 0 readiness feature onto current `origin/main`, preserve its guarded non-mutating boundary, verify the changed contracts, and publish it as a review branch.

**Architecture:** A disposable integration branch starts from the feature’s exact commits and is rebased onto current `origin/main`. Conflict resolution is restricted to preserving the core-owned readiness contract and the existing legacy orphan-close behaviour. The branch remains review-only: no compose apply, migration application, container rebuild, or deployment is permitted.

**Tech Stack:** Git worktrees and rebase; Python/pytest; Cython Nautilus core; PostgreSQL migration static checks; GitHub pull-request CI.

---

### Task 1: Integrate without altering deployed state

**Files:**
- Modify only files selected by the rebase conflict set.
- Add: `docs/superpowers/plans/2026-10-09-universal-reconciliation-identity-repair-integration.md`

- [x] Rebase the dedicated integration branch onto the fetched `origin/main`.
- [x] Resolve only conflicts necessary to retain current-main changes and the Task 0 readiness boundary.
- [x] Inspect the resulting diff for unintended deployment, compose, migration, or direct identity-mutation changes.

### Task 2: Verify the core-owned readiness boundary

**Files:**
- Test: `nautilus_core/tests/unit_tests/live/test_execution_client.py`
- Test: `nautilus_core/tests/unit_tests/live/test_execution_engine.py`
- Test: `nautilus_core/tests/unit_tests/live/test_position_readiness_envelope.py`
- Test: `nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py`

- [x] Build the branch-local core runtime and run the Task 0 focused readiness tests.
- [x] Run the schema/init static checks affected by the feature’s migration-count changes.
- [x] Record failures as integration blockers; do not weaken tests or alter deployment configuration to force a pass.

### Task 3: Publish for review and audit status

**Files:**
- Modify: this plan’s checklist status only after command evidence is available.

- [x] Commit only the rebased feature and integration plan after verification evidence is captured.
- [x] Push the integration branch to GitHub and open a draft pull request targeting `main`.
- [ ] Report branch/PR status, exact test results, merge conflicts resolved, and remaining no-go deployment gates.

## Integration evidence

- Rebased against `origin/main` at `82c903c` without modifying `main`, running containers, Compose files, or the original feature worktree.
- Preserved current-main migrations `56_terminal_kill_latch.sql` and `57_restart_drawdown_baselines.sql`; the feature migration is renumbered to `58_reconciliation_identity_repair.sql` with matching rollback and test references.
- Static schema and real throwaway-PostgreSQL verification passed: `82 passed` in `10.87s`.
- Python syntax validation passed for the changed Python files; Cython parsed `messages.pyx` successfully (with pre-existing deprecation warnings from `model.pxd`).
- A branch-local runtime was built from `nautilus_core/` with `make VERBOSE=true build-debug`; smoke imports for `nautilus_trader.core.data` and `nautilus_trader.core.nautilus_pyo3` resolved inside this worktree. Generated ignored build artifacts were preserved.
- The final focused Task 0 suite passed: `221 passed` across execution client, execution engine, readiness-envelope, and Binance Futures integration coverage.
- The isolated core pytest environment lacks the provider for the repository's stale `--new-first --failed-first` addopts. Focused validation therefore used `-o addopts=''`, removing only those ordering options without suppressing assertions or changing test selection.
- Independent audit found and the branch corrected three readiness defects through recorded RED -> GREEN cycles: generation reset after bounded eviction, actionable native proof without verified mode metadata, and a canceled-before-first-step flight poisoning its key. Independent spec-compliance and code-quality re-reviews approved the corrected boundary.
