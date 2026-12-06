# V4-2B.1 Plan Amendment — Trusted Sources, Completion Gates, and GitHub Sync

**Status:** Approved by the user on 2026-12-06 (Asia/Dubai)
**Risk:** Critical, hard-gated, non-live
**Applies to:** V4-2B.1 only
**Amends:**
`2026-12-04-v4-m2b-s11-reuse-first-validation-design.md` and
`2026-12-04-v4-m2b1-modular-validation-and-s11-simulation.md`

## 1. Purpose and precedence

This amendment removes an accidental development bottleneck without weakening
the controls that protect trading behavior, source provenance, market-data
integrity, or release decisions.

The original specification and implementation plan remain authoritative except
where this amendment explicitly changes:

1. the adapter threat model;
2. the meaning and ordering of completion gates;
3. the evidence needed for a blocking review finding; and
4. authorization to commit and normally push the two reviewed feature branches.

Every other original requirement remains in force. In particular, this
amendment does **not** authorize Task 13's external P1Y download, authenticated
exchange access, credentials, production data or services, V4-2B.2, a pull
request, merge, tag, release artifact, deployment, or cutover.

If wording conflicts, apply this amendment only to the four subjects above and
preserve the original text for everything else. Do not use the amendment as a
reason to redesign completed modules or reopen unrelated decisions.

## 2. Why this amendment is needed

NT-V3 kept raw market data outside Git and used small deterministic fixtures for
development. V4 follows the same data boundary. The new bottleneck did not arise
because V4 needs to put raw data in Git; it arose because Task 8 gradually treated
reviewed, source-controlled adapter factories as though they were hostile
same-process plugins.

That expanded the registry from a source-locked allowlist into a general Python
runtime-tamper detector. It invited an open-ended sequence of hypothetical
closure, module-global, metaclass, descriptor, import, native-object, aliasing,
and object-graph attacks that Python cannot reliably sandbox inside the same
interpreter. Repository visibility does not solve that problem. A private
repository reduces public visibility, but it neither turns same-process Python
into a security boundary nor changes the rule that raw market data and secrets
must remain outside Git.

The approved correction is to state the real boundary: V4-2B.1 adapters are
trusted, reviewed project code selected through a strict source-locked registry.
Arbitrary third-party or untrusted adapters are not supported by this milestone.

## 3. Approved trust model

### 3.1 Trusted code, constrained configuration

For V4-2B.1:

- adapter/provider factories are project-owned code reviewed in the normal Git
  workflow;
- their repositories, commits, trees, files, configuration, and implementation
  identities are hash-bound by the fleet/source lock;
- operator configuration may select an approved symbolic ID only;
- configuration may not supply a module path, entry point, code string,
  executable path, package name, or arbitrary constructor arguments; and
- execution occurs through the reviewed CLI from a freshly started process.

The registry is an integrity and selection control. It is not a Python sandbox.

### 3.2 Required registry contract

The blocking Task 8 registry contract is limited to the following observable
requirements:

1. use an explicit in-source allowlist of versioned symbolic IDs;
2. reject duplicate registrations and duplicate configuration keys;
3. reject unknown IDs and every configuration-supplied import/code mechanism;
4. bind each registration to the expected source-lock/configuration identity;
5. fail closed when a supplied expected identity does not exactly match;
6. return a fresh adapter/provider product for each supported construction when
   the registration declares fresh-product semantics;
7. keep generic modules free of S11-specific imports and constants; and
8. construct and use the registry in a clean CLI process for qualification.

Exact repository/file/config hashes, canonical parsing, immutable contracts,
source-lock verification, behavior-neutral observation, fixture/no-network CI,
and release denial remain mandatory.

### 3.3 Out-of-scope same-process attacks

V4-2B.1 does not promise to remain safe after trusted project code, imported
modules, Python globals, classes, metaclasses, function objects, descriptors, or
interpreter state are maliciously changed in the same running process after
review. Such mutation already has code-execution authority and is outside the
registry's security boundary.

Existing defense-in-depth checks may remain if they are deterministic, green,
and do not reject supported trusted adapters. They must not:

- create new V4-2B.1 acceptance requirements;
- trigger further speculative adversarial review rounds;
- be described as a security sandbox; or
- block `development_complete` without a reproducible violation of section 3.2
  or another unchanged normative invariant.

Do not expand the runtime object-graph/tamper mechanism. If it breaks a supported
trusted adapter or materially obstructs maintenance, simplify it in a separate
tests-first commit while preserving section 3.2. Do not rewrite currently green
code merely to reduce line count during closeout.

### 3.4 Future untrusted adapters

If a later milestone needs third-party or untrusted adapter code, it requires a
new design and explicit user approval. The minimum credible boundary is a
separate OS process or container with a narrow serialized protocol, read-only
code, controlled filesystem, no inherited secrets, no network by default,
resource limits, and an independently reviewed artifact signature. It is not a
V4-2B.1 task.

## 4. Three explicit completion states

The ambiguous phrase "B.1 accepted" is replaced by the following labels. Every
handoff and status report must name the exact state rather than using "complete"
without qualification.

| State | Required evidence | What it permits |
|---|---|---|
| `development_complete` | Tasks 1–12 implemented and committed; offline Task 14A gates green on exact local SHAs; trusted-source contract satisfied; fixture CI definition present; `external_p1y_qualified=false` | The development branches may be normally pushed to GitHub and reviewed. No external-qualification, release, deployment, or B.2 claim. |
| `external_qualification_complete` | `development_complete` plus separately authorized Task 13; full reviewed P1Y candidate sealed; checked result bound to exact code/data identities | Records that the external dataset and run were qualified. It still does not authorize a merge, release, deployment, or live use. |
| `release_eligible` | `external_qualification_complete` plus exact-remote-SHA protected CI, required repository reviews/integration controls, no unresolved blocking findings, and explicit user release/integration approval | Permits the separately approved integration/release workflow only. It is not itself deployment authority. |

Task 13 remains mandatory for `external_qualification_complete` and
`release_eligible`. It does not block ordinary fixture-based development,
commits, branch sync, or the `development_complete` state.

V4-2B.2 remains separately prohibited until the user accepts the B.1 external
qualification and explicitly authorizes B.2, as required by the original plan.

## 5. Bounded review contract

Security and correctness reviews remain required because the project is
critical. A finding may block a completion state only when it contains all of:

1. the exact approved requirement or unchanged invariant that is violated;
2. the affected path and behavior;
3. a deterministic minimal reproduction, failing test, or verifiable evidence;
4. the concrete consequence for that completion state; and
5. a severity justified against the approved V4-2B.1 boundary.

Hypothetical attacks that require arbitrary same-process code execution,
requirements invented during review, generalized Python sandbox expectations,
style preferences, and future hardening ideas are non-blocking backlog items.

Each planned review lane gets one primary review and one focused re-review of
the resulting fixes. A newly discovered, reproducible breach of an unchanged
non-negotiable invariant can still block; the reviewer may not expand the threat
model or restart a broad exploratory audit during focused re-review.

Critical/Important findings that meet the five-part test are fixed with RED then
GREEN evidence. Other findings are recorded with owner/milestone and do not
prevent `development_complete`.

## 6. Current implementation checkpoint

At amendment drafting time, both worktrees were clean:

| Repository | Branch | Exact local commit | Exact tree | Remote feature branch |
|---|---|---|---|---|
| `Nautilus_Trader_V3` | `codex/nt-v4-m2b1-validation` | `1897119680302e182e650ed0d2c5544d2004810b` | `8dc56d6b1a49338e80f53e291886026174e7c30f` | absent |
| `Nautilus_Strategies` | `codex/nt-v4-m2b1-observer` | `058c7b49087f0b298b75127c1fba7e462153206e` | `16721f4d11ad7e1a335728f2d1a1e40920cf0778` | absent |

The platform portions of Tasks 1–6 and 8–12 have scoped local commits through
`1897119`; strategy Task 7 has scoped local commits through `058c7b4`. This
table is a restart anchor, not permission to ignore newer legitimate work. A
continuation must re-read status and reconcile any difference before editing or
pushing.

Available space was `33,191,473,152` bytes at the same inspection. That is above
the absolute 25 GB floor, but it is not by itself a passing Task 13 projected
post-run headroom check.

## 7. Amended execution order

### Amendment Task A — Reconcile authority without reopening completed work

1. Read this amendment, the original specification/plan, startup records, and
   current handoff before acting.
2. Confirm both repositories, branches, commits, trees, remotes, and clean/dirty
   state. Preserve any newer user/session work.
3. Refresh `test_planning_authority.py` for the amended authority bytes and
   semantics, refresh the fleet lock's corresponding development-overlay
   records, add this amendment to that explicit overlay, and commit the six
   documentation paths, authority test, and `config/v4/fleet.lock.yaml` as one
   exact-path authority/source-lock commit.
4. Perform one focused conformance review of the existing registry against
   section 3.2. Existing extra hardening is defense-in-depth, not a new gate.
5. Make code changes only if a concrete section 3.2 violation exists or an extra
   mechanism rejects supported trusted behavior. Use TDD and a separate scoped
   commit; do not mix code cleanup with documentation.

### Task 14A — Offline development closeout

Task 14A can run before Task 13 and establishes `development_complete`:

1. run the complete fixture/M2B and source-lock test suites with caches and
   bytecode disabled;
2. run the exact affected strategy observer tests at `058c7b4` or its reconciled
   descendant;
3. run Ruff check/format-check, compile/AST checks, duplicate-safe JSON/YAML
   checks, shell syntax checks, `git diff --check`, cache/large-file/secret scans,
   and changed-path inventories;
4. prove the development source verifier succeeds and release mode still denies
   because external qualification/release evidence is absent;
5. complete the bounded specification/correctness and security/provenance reviews
   under section 5; and
6. write a handoff containing exact SHAs, trees, tests/counts, review verdicts,
   known backlog, and explicit `external_p1y_qualified=false` and
   `release_eligible=false` statements.

### GitHub branch sync — newly authorized scope

After Task 14A is green and all intended changes are committed, the continuation
may sync the exact feature branches to GitHub. This is the only newly authorized
remote mutation:

1. push the strategy branch first because platform source/CI bindings depend on
   its exact commit;
2. verify with `git ls-remote` that the remote strategy branch equals local
   `HEAD` exactly;
3. push the platform branch;
4. verify the remote platform branch equals local `HEAD` exactly;
5. record both local/remote SHAs and check URLs/statuses; and
6. if CI starts automatically, observe it and fix only reproducible in-scope
   failures using new scoped commits followed by normal pushes.

Use the existing authenticated Git session. Never request, print, store, or paste
a token. Use a normal non-force push to the named `codex/...` branches. If either
push is non-fast-forward, rejected, points to an unexpected remote, or would
overwrite remote work, stop and reconcile; do not force push.

This authority does not include opening or merging a pull request, pushing to a
protected/default branch, tagging, releasing, publishing artifacts, or deploying.
Prepare a PR-ready summary, but leave those actions for separate approval.

### Task 13 — External qualification, still separately gated

Do not run Task 13 merely to finish development or branch sync. It begins only
after a new explicit download/execution instruction and a fresh conservative
size/headroom calculation proving at least `25,000,000,000` bytes remain after
the projected run. All raw archives, REST bodies, catalogs, candidates, review
bodies, and large traces stay outside Git. Only the small reviewed result and
approved ledgers may be committed under the original Task 13 procedure.

### Task 14B — External/release closeout

After Task 13 is independently sealed, rerun exact-SHA gates, update the checked
qualification evidence, and establish `external_qualification_complete`.
`release_eligible` additionally requires protected CI/integration review and
explicit user approval. Stop before PR/merge/release/deployment unless that
authority is later granted.

## 8. Commit and data hygiene

- Keep one logical concern per commit: amendment docs plus their authority-test
  and fleet source-lock refresh form one authority commit; any registry
  conformance fix, unrelated test/CI fix, and external evidence must not be
  combined with it or each other.
- Stage with exact paths; inspect `git diff --cached --check` and the staged path
  list before each commit.
- Do not amend, squash, rebase, reset, or rewrite the existing scoped history
  merely for aesthetics during closeout.
- Never add raw market data, external candidate/review bodies, catalogs, large
  traces, credentials, tokens, local environment files, caches, or generated
  runtime trees to Git—even if the repository becomes private.
- A repository-visibility change is a separate GitHub administration decision.
  It is not required to reach `development_complete` and does not relax any
  source/data/secret control in this amendment.

## 9. Stop conditions

Stop and report rather than improvise if:

- either repository has unexplained work, an unexpected branch/remote, or a
  changed source identity;
- a required test fails and the cause cannot be reproduced locally;
- satisfying a review asks for a broader threat model than section 3;
- a push would be non-fast-forward or target a protected/default branch;
- Task 13 would leave less than the 25 GB post-run floor;
- any step needs credentials, authenticated exchange endpoints, production
  access, strategy behavior changes, B.2 work, PR/merge/release/deploy authority,
  or a destructive Git operation; or
- the requested action would put raw data, secrets, or large external artifacts
  into Git.

## 10. Required final report

Report separately:

1. `development_complete`: true/false and exact evidence;
2. `github_branches_synced`: true/false and exact local/remote SHAs;
3. `external_qualification_complete`: true/false;
4. `release_eligible`: true/false;
5. tests, static gates, reviews, CI statuses, and remaining reproducible blockers;
6. deferred/backlog hardening that did not block; and
7. confirmation that no raw data, secret, credential, production service,
   protected branch, PR merge, release, or deployment was used.
