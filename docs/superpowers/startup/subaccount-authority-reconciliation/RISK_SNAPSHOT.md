# Subaccount Architecture-Authority Reconciliation — Risk Snapshot

**Risk level:** critical

## Primary risks

- Importing the abandoned revert or the preserved authority's runtime history would
  create a lineage that is not descended cleanly from deployed GitHub `main`.
- Treating historical migration 019 as present on current `main` would make Task 2's
  migration dependency false and could collide with a reserved revision identity.
- Silently changing PLAN-T00…PLAN-T18, their reciprocal hashes, or approved safety
  decisions would create an unreviewed authority successor.
- Opening a normal PR without CI suppression could start build/container work that is
  outside this documentation-only authorization.
- Treating merge as authorization to implement could start a critical trading-system
  migration without a fresh post-merge gate.

## Required controls

- Fixed base and merge-base:
  `3af26a9536547dbe7df61ae0c9224a2eb4007546`.
- Documentation-only fixed-base diff; staged, unstaged, untracked, commit-range, and
  remote-range checks are all required.
- Migration 019 remains reserved forensic history. Current canonical migration head is
  018; planned migration 020 must descend from 018.
- All 19 plan contracts and all 19 reciprocal audit entries must retain a strict
  one-to-one relationship with recomputed canonical hashes.
- Local links, heading fragments, immutable forensic URLs, current-source hashes, and
  the task DAG must be mechanically checked.
- Independent architecture review is required before publication.
- Final commit message must contain the exact `[skip ci]` token, and publication must
  prove that no prohibited workflow run or check suite started.

## Stop conditions

Stop without publication if GitHub `main` moves, the replacement remote branch appears
unexpectedly, the fixed merge-base changes, the preserved authority commit/tree is
unavailable, any changed path is not an enumerated Markdown authority path, any local or
immutable cross-reference fails, any contract/hash/source assertion fails, review finds
an unresolved critical or important issue, or a prohibited workflow starts.

No cleanup, branch deletion, force-push, migration, build, deployment, venue, account,
key, funding, transfer, canary, order, or trading action is an allowed recovery.
