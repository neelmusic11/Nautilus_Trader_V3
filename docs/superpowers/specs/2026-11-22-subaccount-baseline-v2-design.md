# Subaccount Development Baseline V2

## Status

This document defines the user-approved recovery direction for a new subaccount
development lineage. It records how the repository will move from the currently
merged GitHub baseline to the exact source revision identified on the running
deployment, qualify that revision, and then recreate the approved architecture
authority on clean history.

This is a development-governance and provenance design. It does not authorize a
deployment, container or process restart, venue access, account mutation, trading
action, image or wheel build, release, migration edit, or PLAN-T00 implementation.
The previously approved subaccount product architecture is not redesigned here.

## Problem Statement

The repository has three distinct states:

| State | Commit | Tree | Meaning |
|---|---|---|---|
| GitHub `main` | `82c903c940788573a5a4fbfd79d31b1a532bffe2` | `ef639624f19466d796faf17327d0e8162ef1d032` | Last merged GitHub authority, PR #145 |
| Observed deployed source revision | `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6` | `8e30117f9974fb59b35c587cd131dcca64252c17` | Source revision reported by the inspected running core images |
| Superseded architecture lineage | `964fa955bed25995c0f820ac4dfae73fdf0ad632` | `b9a3bafc1aa16366ebd92eb94c277a83984343b2` | Former PLAN-T00 authority on closed draft PR #149 |

The deployed source revision is 220 commits ahead of `main`. The superseded
architecture lineage is a further 56 commits ahead of the deployed revision.
Consequently, neither "start from GitHub main" nor "merge the old architecture
PR" identifies both what is running and a reviewable new authority. Treating any
of these states as interchangeable would erase provenance and could turn the old
unmerged history into an implicit stacked change.

## Settled Decisions

The following decisions are fixed for this recovery:

1. Create the replacement lineage as `codex/subaccount-baseline-v2` from exact
   GitHub `main`, then advance it by fast-forward only to exact deployed revision
   `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6`.
2. Preserve all 220 intervening commits. Do not rebase, squash, cherry-pick,
   amend, or reconstruct them.
3. Preserve the superseded branch `codex/subaccount-architecture-audit` and its
   commits as historical evidence. Draft PR #149 is closed as superseded; its
   branch is not deleted and its commits are not rewritten.
4. Exclude the 56 post-deployment commits from the v2 baseline. They may be read
   as non-authoritative evidence, but they cannot enter the new lineage by merge,
   cherry-pick, or copy without a separately reviewed change.
5. Correct baseline defects only through small additive commits after a fresh
   failure inventory on the exact v2 branch. A correction must address a
   reproduced failure and must not weaken a test, validator, invariant, or stop
   condition.
6. Do not change the running system while qualifying the source baseline. The
   source branch is evidence of the deployed revision, not authorization to
   redeploy it.
7. Recreate and revalidate architecture authority only after the baseline is
   accepted and merged. PLAN-T00 can start only from that later merged authority,
   with new commit, tree, document, and reciprocal-contract hashes.

## Selected Recovery Architecture

The recovery has three serial, non-stacked pull-request boundaries.

```mermaid
flowchart LR
    MAIN["Merged GitHub main\n82c903c"] -->|"fast-forward history"| DEPLOYED["Baseline v2\n4c4a7fd"]
    DEPLOYED -->|"additive qualification fixes"| BASEPR["Baseline reconciliation PR"]
    BASEPR -->|"merge required"| AUTH["Fresh architecture-authority branch"]
    AUTH -->|"new hashes + reciprocal audit"| AUTHPR["Architecture authority PR"]
    AUTHPR -->|"merge required"| T00["Fresh PLAN-T00 branch"]
    OLD["Old branch / PR #149"] -. "preserved historical evidence" .-> AUTH
```

### Phase A — Baseline reconciliation

The current branch contains the exact deployed source revision and no later
architecture commits. Qualification begins with a read-only inventory of:

- the Git commit/tree and relationship to `origin/main`;
- the observed image revision labels and immutable image digests;
- the changed paths and immutable migration set across the 220-commit interval;
- repository-local and cross-repository test assumptions;
- every CI failure reproduced on a clean, non-runtime path; and
- the storage, secret, scope, and provenance evidence required for review.

Before any corrective edit, the complete reproduced failure and scope inventory
is frozen as a content-addressed manifest. Each entry records the exact command,
failure predicate, affected path, and one disposition: `CORRECT_IN_SCOPE`,
`STOP_FOR_AMENDMENT`, or `DEMONSTRABLY_IRRELEVANT` with evidence. The manifest
cannot be narrowed after edits begin, and Phase A cannot exit while an entry is
unresolved.

Corrections are limited to failures demonstrated by that inventory. Known
classes from the superseded PR, such as unsafe evidence-path assumptions,
machine-specific cross-repository paths, documentation linkage, and static
release-contract mismatches, are hypotheses only until reproduced on baseline
v2. They do not authorize pre-emptive edits.

The baseline PR must make the recovered source reviewable and CI-portable. Its
review evidence must separate the recovered historical range
`82c903c940788573a5a4fbfd79d31b1a532bffe2..4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6`
from the new qualification/corrective range
`4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6..baseline-tip`. The recovered range
contains the source changes already represented by the deployed revision. New
corrective commits must not add product/runtime behavior changes, approved
architecture documents from the superseded branch, or PLAN-T00 governance
implementation.

### Phase B — Architecture-authority reconstruction

After Phase A merges, a new branch starts from the resulting `main`. The approved
architecture content may then be recovered only through an explicit comparison
against the preserved historical evidence and the new baseline. This phase must:

- retain settled product decisions unless a concrete contradiction requires a
  plan amendment;
- update all repository and provenance facts to the new base;
- recompute every authority document hash and the reciprocal contract hash;
- run the whole-system reciprocal audit against the new exact Git state;
- receive independent architecture/specification review; and
- merge as its own PR before implementation begins.

The old hashes, including the former PLAN-T00 contract hash, remain historical
identifiers. They cannot authorize work on the v2 lineage.

### Phase C — PLAN-T00

Only after Phase B merges may a new Task-0 branch be created. The new authority
must name its exact starting commit and tree. PLAN-T00 then follows its own hard
gate, GENESIS, evidence, receipt, state-machine, and Phase A/B requirements.
Nothing in this baseline design relaxes those requirements.

## Baseline Qualification Contract

### Provenance

The baseline provenance record must bind, by full SHA-256 or Git object ID as
applicable:

- `origin/main` commit and tree;
- deployed source commit and tree;
- old preserved branch tip and tree;
- merge-base and ahead/behind counts;
- inspected image IDs/digests and source-revision labels;
- the exact commands used to collect the record; and
- the redacted, secret-scanned evidence objects containing command results.

Evidence collection uses a `0700` staging/evidence directory and `0600`
evidence files. An object is accepted only after redaction, secret scanning, and
independent SHA-256 verification. Secret detection quarantines the object and
blocks progress without echoing the detected value.

An image label is supporting evidence, not proof that an entire running
container filesystem equals a Git tree. Any claimed deployed equivalence must
state the evidence boundary and unresolved drift explicitly.

### Corrective-change rules

Each corrective commit must have a reproducing RED or static failing predicate,
the smallest demonstrated correction, and focused GREEN evidence. Corrections
must use repository code and existing dependencies unless a separately approved
amendment authorizes more.

The frozen failure/scope manifest is the correction boundary. Every reproduced
CI or required static failure must have an evidence-backed final disposition,
and no unresolved entry may be omitted from the baseline PR exit decision.

The following are prohibited:

- weakening or deleting a failing test or validator to obtain green CI;
- hard-coding a developer workstation or worktree path;
- trusting a world-writable or otherwise unsafe evidence path;
- silently skipping a required companion-repository contract;
- editing immutable migrations or historical evidence;
- building or running images, containers, wheels, releases, accounting modes,
  strategies, or venue-connected commands during qualification; and
- changing trading, order, position, lifecycle, accounting, capital,
  settlement, reconciliation, drawdown, or recovery behavior.

If qualification proves that a required correction would cross one of these
boundaries, work stops for an explicit amendment.

### Cross-repository checks

Tests that genuinely require `Nautilus_Strategies` must use a declared revision
and a CI-provisioned checkout or another repository-defined fixture. They must
not infer an operator-specific adjacent worktree. If the required revision or
authorization is absent, the check fails closed with an actionable reason; it
does not silently pass.

### Evidence paths

Evidence-writing tests and tools must create a private path with restrictive
permissions and validate its ownership and ancestry. GitHub Actions paths must
be provisioned to satisfy the same security contract as local paths. The
security validator is not relaxed merely because a hosted runner uses a
different directory layout.

## Validation Strategy

Phase A uses no live/demo venue, runtime, build, release, image, wheel, or
container modes. The accepted validation set is restricted to:

1. Git provenance, history, tree, scope, and immutable-source checks.
2. Focused tests reproducing each baseline defect.
3. Repository unit and static-contract tests affected by a correction.
4. Bash syntax/static checks for modified shell paths without executing their
   build or runtime modes.
5. Python in-memory syntax checks with bytecode and pytest cache disabled.
6. Ruff with cache disabled for changed Python paths.
7. Secret scanning, diff checks, and exact-path inventory checks.
8. Independent code/test/safety review of the final baseline diff.
9. GitHub CI on the pushed draft PR.

A clean CI runner is the portability authority. A local pass cannot override a
GitHub failure. Conversely, a hosted-runner difference must be corrected by
secure provisioning or portable inputs, not by bypassing the failed contract.

## Failure and Storage Policy

Every failure is retained with its command, output, status, and evidence digest.
An unchanged failed command is not retried. A retry requires a material input or
state change and records that change.

Before storage-bearing operations, affected filesystems are measured and peak
growth is conservatively estimated. If available or projected free space falls
below 10 GiB, or a large-operation peak is unknown, work stops without automatic
cleanup. No `git clean`, recursive broad deletion, Docker pruning, cache
deletion, or automatic residual removal is permitted.

## Review and Merge Boundaries

The new baseline PR remains draft until its exact validation contract is green
and independent reviews have no blocking findings. Closing the superseded PR is
not a merge and does not transfer its approval or authority to v2.

No agent is authorized by this design to merge, mark a PR ready, force-push,
delete a branch, rewrite history, deploy, restart, or mutate a running system.
Those actions require their own explicit authorization and passing gates.

## Rollback and Preservation

Before the baseline PR merges, rollback is simply abandoning the v2 branch; the
merged `main`, deployed system, and preserved old branch are unchanged. After a
future merge, rollback is a normal additive revert of the relevant corrective
commit. The 220 recovered commits are historical deployed lineage and are never
rewritten as a rollback mechanism.

The old architecture branch and closed PR #149 remain the forensic source for
the prior audit and design. They are explicitly non-authoritative for new work.

## Exit Criteria

This recovery design is satisfied only when:

- baseline v2 provenance is complete and independently reviewed;
- the pre-edit failure/scope manifest is content-addressed and every entry has a
  resolved, evidence-backed disposition;
- all accepted baseline corrections have reproduced RED and focused GREEN
  evidence;
- required GitHub CI is green without bypasses;
- no runtime, build, container, venue, trading, or immutable-migration action
  occurred;
- the baseline reconciliation PR is merged through normal review;
- a separate architecture-authority PR is subsequently revalidated and merged;
  and
- PLAN-T00 starts only from the resulting exact merged authority.

Until then, PLAN-T00 and all later migration tasks remain disabled.
