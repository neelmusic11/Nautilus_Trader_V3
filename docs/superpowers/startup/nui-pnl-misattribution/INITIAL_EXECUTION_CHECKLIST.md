# Initial Execution Checklist

## Startup Gate

- [x] Startup state reported explicitly and acknowledged by the operator.
- [x] Gate mode confirmed as `hard-gate`.
- [x] Project type confirmed as `bugfix`.
- [x] Risk level confirmed as `critical`.
- [x] Repo state confirmed as clean isolated fix worktrees created from committed heads.
- [x] Selected workflow confirmed as systematic-debugging, using-git-worktrees,
  test-driven-development, subagent-driven-development, and verification-before-completion.
- [x] Required startup artifacts identified: project record, risk snapshot, and this checklist.
- [x] Immediate next step and conditional implementation permission stated.

## Repository Isolation

- [x] NT-V3 fix worktree created at base
  `741efbecf7e71e9b50724aaacacbb310389762f4`.
- [x] Nautilus_Strategies fix worktree created at base
  `cf404b42d04101d4c67b7a1b71c612acc691a0d7`.
- [x] Both fix worktrees were clean immediately after creation.
- [x] Dirty runtime-worktree files are explicitly excluded from modification, staging, cleanup,
  reset, overwrite, or incorporation.
- [x] Task 1 commit contains exactly the three intended NT-V3 startup files and no other changes.
- [x] Post-commit NT-V3 and Nautilus_Strategies fix-worktree statuses are clean.
- [x] Task 1 startup-record commit has passed required review.

## Truth and Data Boundaries

- [x] Canonical strategy source recorded as the `live_trades`/epoch journal.
- [x] Canonical account source recorded as signed account observation.
- [x] Account truth is explicitly separated from strategy/allocation truth.
- [x] Unknown PnL is required to remain unknown through SQL, API, and UI.
- [x] Current runner/image health caveat and stale/unscoped snapshot gap are recorded.
- [x] Coordinator lane is separately authorization-gated and Chunk 2 remains blocked.
- [x] Database contradiction is recorded without inferring a correction.

## Safety Boundary

- [x] Local-only implementation boundary recorded.
- [x] In scope: isolated diagnosis, RED tests, minimum reviewed local fix, review, and local
  verification under the reviewed plan.
- [x] Out of scope: container restarts, signed reads, accounting resets, allocation/baseline
  changes, display mode, deployment, order submission/cancellation, position closure,
  coordinator activation/mutation, Phase 4, runtime-worktree edits, and reviewed-plan edits.
- [x] Stop conditions recorded in `RISK_SNAPSHOT.md`.
- [x] No signed calls or broadened runtime probes are required for Task 1.

## Task 2 Entry Gate

- [x] Task 1 commit and required reviews are complete.
- [x] Both fix worktrees are clean and the current truth, safety, and authorization boundaries
  remain intact.
- [x] The next action is writing the focused failing test in the appropriate clean fix worktree.

Task 2 may begin only after all three entry-gate items above are satisfied. The failing test is
the first Task 2 action, not a prerequisite result. Documentation-only Task 1 does not invent a
RED test.

## Task 2 Execution and Exit Checkpoints

- [ ] The failing test proves the target misattribution or unknown-propagation behavior for the
  correct canonical truth boundary.
- [ ] Implementation remains limited to the minimum code required to pass reviewed tests.
- [ ] Focused and regression verification passes before any completion claim.
- [ ] Independent review and verification-before-completion evidence are recorded.
