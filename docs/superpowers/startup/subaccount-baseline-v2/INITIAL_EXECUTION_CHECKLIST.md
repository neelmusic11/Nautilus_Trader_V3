# Subaccount Baseline V2 Initial Execution Checklist

## Hard gate

- [x] Worktree is clean and on `codex/subaccount-baseline-v2`.
- [x] Live GitHub `main` is exactly `82c903c940788573a5a4fbfd79d31b1a532bffe2`.
- [x] Deployed anchor is exactly 220 commits ahead of that main commit.
- [x] Superseded branch tip/tree and closed PR #149 are recorded as forensic evidence.
- [x] No live baseline-v2 branch or pull request existed at startup.
- [x] Branch protection and ruleset capability are recorded as unavailable.
- [x] All affected filesystems exceed the 10 GiB projected-free threshold.
- [x] Docker and Git retained-object inventories were captured read-only.
- [x] Authority lock was independently verified and committed as a direct child of its source.
- [x] Evidence and secure pytest roots are unique, retained, non-symlink mode-`0700` directories.
- [x] The per-invocation pytest allocator is mode `0600`, hashed, scanned, and validated.

## Qualification sequence

- [ ] Write governance RED tests before corrective implementation.
- [ ] Run the full pre-freeze static inventory and retain every result.
- [ ] Reproduce all seven exact-baseline predicates without retrying unchanged inputs.
- [ ] Freeze the manifest, safe-node allowlist, AST inventory, and immutable main-push marker.
- [ ] Anchor immutable manifest fields to the introducing Git object.
- [ ] Implement the fail-closed static CI route under `CI-SAFE-001`.
- [ ] Correct only the three repository-local migration contracts.
- [ ] Prove secure hosted-test-root provisioning.
- [ ] Stop at the private companion-repository authority gate if exact refs/read authority remain unavailable.
- [ ] Run accepted static GREEN, adversarial, syntax, lint, scope, secret, migration, and evidence checks.
- [ ] Obtain sequential architecture/specification and code/test/safety reviews.
- [ ] Push only after a clean final checkpoint and open one draft baseline-v2 PR.

## Prohibited throughout this plan

- [ ] No Docker build, pull, run, start, stop, removal, or Compose execution mode.
- [ ] No image, wheel, frontend, release, accounting compatibility, or core-wheel build.
- [ ] No runtime, venue, account, strategy, trading, order, position, settlement, or deployment action.
- [ ] No migration edit or immutable-source rewrite.
- [ ] No force-push, amend, rebase, squash, history deletion, branch deletion, or tag deletion.
- [ ] No automatic cleanup, pruning, cache deletion, broad recursive deletion, or residual removal.
- [ ] No PLAN-T00 or later migration work.

Unchecked items in the prohibited section are required to remain unchecked: they record
actions that must never occur. Every command failure is retained once; it is retried
only after a documented material input or state change.
