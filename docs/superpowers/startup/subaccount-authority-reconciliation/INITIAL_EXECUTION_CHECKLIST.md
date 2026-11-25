# Subaccount Architecture-Authority Reconciliation — Initial Execution Checklist

- [x] Gate mode recorded as hard-gate.
- [x] Project classified as a critical trading-system architecture migration.
- [x] Repository inspected before restoration.
- [x] Live GitHub `main` verified at
  `3af26a9536547dbe7df61ae0c9224a2eb4007546`.
- [x] PR #150 merge commit verified as the exact deployed base.
- [x] PR #151 remote head, checks, and open-draft state inspected.
- [x] Fifteen-commit-ahead dirty local revert continuation preserved and excluded.
- [x] Preserved authority commit/tree and byte-identical nine-document source set
  verified.
- [x] New branch/worktree created from the exact deployed base with no inherited
  commits.
- [x] Replacement remote branch confirmed absent before publication.
- [x] Storage headroom confirmed above the 10 GB stop threshold.
- [x] Documentation-only implementation boundary recorded.
- [x] Reconciliation plan independently reviewed and approved.

## Remaining gate

- [ ] Reconciled authority has passing link, fragment, contract, DAG, source-hash,
  fixed-base scope, and secret/path scans.
- [ ] Independent final architecture review has no unresolved critical or important
  finding.
- [ ] Final HEAD contains `[skip ci]` in its commit message.
- [ ] Remote tip, draft PR shape, no-workflow state, and PR #151 closed-not-merged
  disposition are verified.

Completion creates only a draft architecture-authority PR and the stopped PLAN-T00
handoff. Merge and PLAN-T00 each remain separately unauthorized.
