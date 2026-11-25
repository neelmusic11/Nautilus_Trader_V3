# NT-V3 Subaccount Architecture-Authority Reconciliation Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development
> (if subagents are available) or superpowers:executing-plans to implement this plan.
> Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restore the approved USDT-M subaccount architecture authority on a clean
lineage from GitHub `main` at
`3af26a9536547dbe7df61ae0c9224a2eb4007546`, abandon the PR #151 revert attempt, and
produce a non-authorizing PLAN-T00 handoff.

**Architecture:** Mechanically restore only the reviewed plan/spec/audit/startup
documents from preserved authority commit
`964fa955bed25995c0f820ac4dfae73fdf0ad632`, then make the smallest documentation-only
amendments needed to bind them to the current `main` tree. Preserve the approved product
safety decisions and stable task IDs, reserve the unmerged historical migration-019
identity, recompute every reciprocal task-contract hash, and add no runtime code,
dependency, authority-schema successor, or compatibility layer.

**Tech Stack:** Markdown, Git, GitHub CLI, and Python 3 standard-library validation.

---

## Chunk 1: Recover and Reconcile Authority

### Task 1: Freeze Phase-0 evidence and restore the reviewed document set

**Files:**

- Create: `docs/superpowers/plans/2026-11-21-usdtm-subaccount-master-implementation-plan.md`
- Create: `docs/superpowers/plans/2026-11-21-usdtm-subaccount-migration-proposal.md`
- Create: `docs/superpowers/specs/2026-11-21-usdtm-subaccount-architecture-audit.md`
- Create: `docs/superpowers/specs/2026-11-22-development-governance-and-strategy-lifecycle-design.md`
- Create: `docs/superpowers/specs/2026-11-22-usdtm-subaccount-context-authority-and-validity-audit-design.md`
- Create: `docs/superpowers/startup/usdtm-subaccount-migration/INITIAL_EXECUTION_CHECKLIST.md`
- Create: `docs/superpowers/startup/usdtm-subaccount-migration/PROJECT_STARTUP_RECORD.md`
- Create: `docs/superpowers/startup/usdtm-subaccount-migration/RISK_SNAPSHOT.md`
- Create: `docs/superpowers/startup/usdtm-subaccount-migration/WHOLE_SYSTEM_VALIDITY_AUDIT.md`

- [ ] Record the exact GitHub `main`, PR #150, PR #151, remote revert head, local
  abandoned worktree, preserved authority commit/tree, and new branch/worktree facts.
- [ ] Fail closed unless the active branch is exactly
  `codex/subaccount-authority-reconciliation`, live GitHub `main` is exactly
  `3af26a9536547dbe7df61ae0c9224a2eb4007546`, the fixed merge-base is that same
  commit, and the branch initially has no inherited commits above it.
- [ ] Require preserved authority commit
  `964fa955bed25995c0f820ac4dfae73fdf0ad632` and its recorded tree to remain
  available, and require the replacement remote branch to be absent before its first
  publication. Abort on any lineage or remote-state drift.
- [ ] Restore the nine reviewed documents byte-for-byte from the preserved authority
  commit before applying reconciliation amendments.
- [ ] Verify the restored set introduces no runtime, migration, workflow, test, build,
  container, wheel, image, deployment, venue, account, key, transfer, or order change.

### Task 2: Reconcile the approved authority to current `main`

**Files:**

- Modify: `docs/superpowers/plans/2026-11-21-usdtm-subaccount-master-implementation-plan.md`
- Modify: `docs/superpowers/plans/2026-11-21-usdtm-subaccount-migration-proposal.md`
- Modify: `docs/superpowers/specs/2026-11-21-usdtm-subaccount-architecture-audit.md`
- Modify: `docs/superpowers/specs/2026-11-22-development-governance-and-strategy-lifecycle-design.md`
- Modify: `docs/superpowers/specs/2026-11-22-usdtm-subaccount-context-authority-and-validity-audit-design.md`
- Modify: `docs/superpowers/startup/usdtm-subaccount-migration/INITIAL_EXECUTION_CHECKLIST.md`
- Modify: `docs/superpowers/startup/usdtm-subaccount-migration/PROJECT_STARTUP_RECORD.md`
- Modify: `docs/superpowers/startup/usdtm-subaccount-migration/RISK_SNAPSHOT.md`
- Modify: `docs/superpowers/startup/usdtm-subaccount-migration/WHOLE_SYSTEM_VALIDITY_AUDIT.md`

- [ ] Bind the active documentation lineage to exact `main` commit/tree and to the
  preserved reviewed authority commit/tree without importing its runtime history.
- [ ] State that canonical `main` ends at migration 018 and that the unmerged historical
  migration-019 source-settlement identity is reserved forensic evidence, not an
  executable dependency or a file to import.
- [ ] Keep planned migrations 020/021/022, with Task 2 explicitly starting 020 from
  canonical head 018; preserve all product safety decisions and PLAN-T00 through
  PLAN-T18 identifiers.
- [ ] Replace missing local Task-4.7 document links with immutable commit-qualified
  forensic links or explicit non-authoritative references.
- [ ] Refresh current-source hashes and source-evidence identifiers where `main`
  differs from the preserved audit baseline; retain retired identifiers with their
  replacement rather than silently reusing them.
- [ ] Recompute all 19 canonical PLAN-T00..PLAN-T18 JSON contract hashes and update the
  reciprocal AUDIT-T00..AUDIT-T18 entries.
- [ ] Recompute governing specification SHA-256 values after the final content settles.

## Chunk 2: Governance Records and PLAN-T00 Handoff

### Task 3: Record controlled abandonment and startup controls

**Files:**

- Create: `docs/superpowers/startup/subaccount-authority-reconciliation/PROJECT_STARTUP_RECORD.md`
- Create: `docs/superpowers/startup/subaccount-authority-reconciliation/RISK_SNAPSHOT.md`
- Create: `docs/superpowers/startup/subaccount-authority-reconciliation/INITIAL_EXECUTION_CHECKLIST.md`
- Create: `docs/superpowers/startup/subaccount-authority-reconciliation/PR_151_ABANDONMENT.md`

- [ ] Record hard-gate, critical-risk, inspect-first classification and the complete
  no-runtime/no-trading prohibition.
- [ ] Record PR #151 as a failed raw-revert recovery path and the local 15-commit dirty
  continuation as preserved, non-authoritative history that is not copied.
- [ ] State rollback-before-merge as branch/PR abandonment and preserve all historical
  branches and commits; do not delete or rewrite them.
- [ ] State that closing PR #151 is administrative abandonment, not a merge, deployment,
  rollback, or runtime action.

### Task 4: Create the exact non-authorizing PLAN-T00 handoff

**Files:**

- Create: `docs/superpowers/startup/usdtm-subaccount-migration/PLAN_T00_HANDOFF.md`
- Modify: `README.md`

- [ ] Point to the master plan as the only executable product plan and to
  WHOLE_SYSTEM_VALIDITY_AUDIT as its reciprocal audit.
- [ ] Require the architecture-authority PR to merge first; PLAN-T00 must then use a
  fresh `codex/` branch and worktree from the exact merged `main`.
- [ ] State that merge is necessary but insufficient: starting PLAN-T00 requires a
  separate, explicit post-merge authorization after exact merged-`main` validation.
- [ ] Keep PLAN-T00, GENESIS, product code, migrations, builds, containers, wheels,
  images, deployments, account/key creation, funding, transfers, venue actions,
  orders, and trading disabled in this PR.
- [ ] Link the restored authority, reconciliation record, and handoff from `README.md`.

## Chunk 3: Verification, Review, and Draft PR

### Task 5: Run static authority verification

- [ ] Before commit, inspect staged, unstaged, and untracked state independently with
  `git diff --cached --name-only`, `git diff --name-only`, and
  `git status --porcelain=v1 --untracked-files=all`; require the union to contain only
  the enumerated Markdown governance paths.
- [ ] After commit and again after push, inspect the complete fixed-base range
  `3af26a9536547dbe7df61ae0c9224a2eb4007546..HEAD` (and its remote counterpart),
  including every commit and changed path; require no inherited or non-documentation
  change.
- [ ] Parse every Markdown link and fragment in each restored/new governance and
  handoff document; require local targets and headings to exist, and require each
  commit-qualified forensic link to name the expected immutable commit and repository
  path. For `README.md`, require every newly added link to resolve and require the
  unrelated pre-existing missing-link set to remain byte-for-byte identical to the
  fixed-base set.
- [ ] Parse strict JSON blocks with duplicate-key rejection; require exactly 19 plan
  tasks and 19 reciprocal audit entries, matching IDs, anchors, dependency fields, and
  canonical SHA-256 values.
- [ ] Verify the dependency graph is acyclic and PLAN-T17 remains outside the critical
  path.
- [ ] Verify every source hash claimed for current `main` against repository bytes.
- [ ] Search the complete diff for workstation paths, secrets, conflict markers,
  accidental authority-schema files, and prohibited runtime/build changes.

### Task 6: Review, publish, and hand off

- [ ] Obtain an independent architecture/specification review and resolve every
  critical or important finding.
- [ ] Re-run all static verification after review fixes and inspect the final diff.
- [ ] Immediately before publication, re-query live GitHub `main`, the target remote
  branch, the fixed merge-base, and the preserved authority commit/tree. Abort if
  `main` moved, the remote branch appeared or changed unexpectedly, or the lineage no
  longer consists solely of this reconciliation's documentation commits above the
  fixed base.
- [ ] Put the exact GitHub-supported skip token `[skip ci]` in the final HEAD commit
  message because this authorization prohibits the repository's build/container-heavy
  ordinary PR route; verify the token from `git log -1 --format=%B` before opening the
  PR.
- [ ] Push `codex/subaccount-authority-reconciliation` without force.
- [ ] Open exactly one draft PR from `codex/subaccount-authority-reconciliation` to
  `main`, describing the no-runtime boundary and PLAN-T00 stop gate.
- [ ] Immediately verify that no pull-request workflow run or check suite was created;
  if one exists, stop publication handling and fail closed rather than allowing a
  prohibited build, container, image, wheel, deployment, or runtime path to proceed.
- [ ] Verify the published remote tip equals local `HEAD` and exactly one open
  replacement PR exists; it is draft with base `main`, the exact head branch, and the
  expected head OID.
- [ ] Close PR #151 with an abandonment comment that links the now-existing replacement
  draft PR; do not delete its branch.
- [ ] Verify PR #151 is closed-not-merged and its remote branch is still preserved.

## Completion Boundary

This plan completes only a draft architecture-authority PR and a PLAN-T00 handoff. It
does not authorize marking that PR ready, merging it, starting PLAN-T00, or performing
any runtime, migration, build, container, wheel, image, deployment, account, key,
funding, transfer, venue, or order action. Even after merge, PLAN-T00 remains stopped
until a separate explicit authorization validates the exact merged `main` and opens a
fresh branch/worktree for that phase.
