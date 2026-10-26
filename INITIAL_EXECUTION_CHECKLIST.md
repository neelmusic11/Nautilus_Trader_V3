# Initial Execution Checklist

## Startup Gate

- [x] Hard-gate mode recorded.
- [x] Project classified as a critical-risk trading/data-system feature with schema and display integration.
- [x] Isolated worktree and branch recorded.
- [x] Exact NT-V3 tested base recorded as `64fe936277b973b985843e74b0bf8a3ad88d4245`.
- [x] Five documentation-only imports and pre-Task-0 HEAD `40ca13e55ed5480e9596b73b1c82abcade94b5ba` recorded.
- [x] Strategies reference-only commit `b0879799c264a592bfa0c3d18786173dfd56706f` recorded; no Strategies changes authorized.
- [x] Implementation worktree confirmed clean before Task 0.
- [x] Source worktree's untracked `_forensics` and `test-results` content declared out of scope and preserved.
- [x] Required startup artifacts refreshed for this Phase 1 session.
- [x] Selected workflow recorded: TDD with a fresh implementation subagent for each task, small task commits, spec-compliance review first, code-quality review second, and verification-before-completion.
- [x] Local Phase 1 implementation permission and all operator-only boundaries stated.

## Data Boundary

- [x] Binance recorded as canonical live/demo account authority.
- [x] Futures and Spot recorded as separate accounting pools.
- [x] Current account, income, reconciliation, bridge, NUI, and daily-boundary cadences recorded.
- [x] Required display target (at most 5 seconds), planned reservation ceiling (initially 15 seconds), and overlapping income-poll requirement recorded.
- [x] Per-runner core portfolio rows classified as diagnostic only.
- [x] Missing durable income ingestion, observation schema, cursor/watermark, coordinator, and explicit state propagation recorded as gaps.

## Safety and Authorization

- [x] No deployment or production mutation authorized.
- [x] No signed Binance read without separate operator approval.
- [x] No Binance/accounting reset or container restart authorized.
- [x] No live-mode or production `ACCOUNTING_MODE` transition authorized.
- [x] No strategy source/YAML, allocation, sizing, reservation, compounding, order/execution, margin/leverage, or core risk-state change authorized.
- [x] No Phase 2–5 schema or behavior authorized.
- [x] Mocks/fixtures required for Binance-facing development until a signed-read canary is approved.

## Baseline Evidence

- [x] Full identity-repair/terminal-latch command recorded as `309 passed, 1 failed in 143.35s`.
- [x] Sole failure identified as `tests/test_terminal_kill_latch_schema.py::test_init_count_is_updated_for_the_new_latched_schema_file`.
- [x] Failure classified as a pre-existing static assertion mismatch: expected literal 56 versus correct exact-base count 57 after migration 58; not a runtime latch failure.
- [x] `tests/test_terminal_kill_latch_schema.py` and `tests/test_init_file_count.py` confirmed unchanged from the exact tested base.
- [x] Failing test intentionally left unchanged in Task 0.

## Next Gates

- [ ] Task 1 release-lane contract begins red, then reaches green with failure propagation proven.
- [ ] Each later task completes focused regression and a single scoped commit before review.
- [ ] Phase 1 release lane, accounting tests, frontend/settings tests, build, and Playwright screenshot-chain verification pass.
- [ ] Reuse/do-not-create assertions and proof of no Strategies source/YAML changes pass.
- [ ] Signed read-only canary receives explicit operator approval.
- [ ] Income pagination, funding-interval/24-hour soak, restart/deduplication, and revision-labelled image gates complete.
- [ ] Operator explicitly approves any deployment or production `observe -> display` transition.

## Immediate Next Step

- [x] Task 0 is limited to startup lineage/baseline documentation.
- [ ] Begin Task 1 only after Task 0 commit and review handoff.
