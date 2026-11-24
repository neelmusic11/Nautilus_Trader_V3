# Subaccount Baseline V2 Governance Amendment Design

## Status and authority

This document is the focused design amendment for the
`Subaccount Baseline V2 Canonical Recovery and Qualification Plan`. It resolves the
context-correctness and adversarial findings recorded against canonical plan content
SHA-256 `a8beafeae2a5c7997b216ae129f239ca79d753907021b9a408cfbdd86bcc6d1e`.
The canonical plan remains the sole executable task sequence; this amendment defines
the requirements that the plan must implement.

The authorized pre-freeze v2 authority transition also resolves two predicates found
only after the first RED inventory: the repository-local migration command selected an
unpinned operator checkout through the companion NT004 fallback, and the static
accounting classifier's blanket dynamic-import prohibition contradicted the required
source/schema set, whose two semantic-auditor nodes use one fixed
`tests/accounting/conftest.py` bridge. Authority
lock v1 remains an immutable predecessor. A new documentation-source commit followed
by a single-purpose direct-child lock-transition commit installs authority lock v2;
neither commit discards, rewrites, or retroactively edits v1.

The pre-classifier audit then found one ambiguity in v2 wording: its generic rejection
of a fallback filesystem walk also described the existing auditor's bounded, read-only
`root.rglob("*")` error branch. Authority lock v2 remains preserved at transition
commit `e604fe9c34972f86f36c3407c55e8b68d319a78b`, blob
`16f0e3298c1753ff2508c9ce2cfad0940ee64c43`, and byte SHA-256
`a08a301c320cc48583561f55a54b6f5b9043d7d4c4d0a7dc75a34b94ff2aa384`.
A second documentation-source/direct-child transition installs lock v3 and narrows the
rule without permitting a new import, process, path, write, or node-ID exception.

The first classifier RED also proved that the third mandated node,
`test_phase3_hard_do_not_create_registry`, is pure static and does not use the bridge.
Lock v3 remains preserved at transition commit
`0a641867288dae391b407303348ecda0f887bf69`, blob
`9e37e0d31854181881847a278cd8858b0dbef972`, and byte SHA-256
`60dd798469f156ecda95a056eacad9b3baaa33da77fa2ff77425dc061e9ec471`.
Lock v4 corrects only that factual classifier contract: two exact nodes require the
fixed bridge, while the Phase-3 node must prove a process-free, import-free reachable
graph. It is not approved by name alone.

A post-freeze authority audit then found that schema v4 used repository identity
`neelmusic11/NT-V3`, while configured `origin` and GitHub identify the repository as
`neelmusic11/Nautilus_Trader_V3`. The user also authorized companion option 1 and the
exact clean companion branch is now remotely readable at commit
`1f40e1b779cff9789bec382081040adf329f483e`, tree
`100ac0143a533046fe49ecb6199ce525006684c6`. Lock v4 remains preserved at transition
commit `149f2e94fba4800372bff74ab68bc1466aaa60ee`, blob
`830ebb614fd7f8b3baaaf5ed413489d8f0242bcd`, and byte SHA-256
`939a42fff5876f996fc9d544c7a3a3912b13d47828a62beb1b0c58d3801db0ca`.
A documentation-source/direct-child schema-v5 transition corrects the primary
repository identity and binds the exact companion authority without changing the
16-path scope contract.

The five exact Task-6 static nodes then proved that the schema-v5 companion object is
not a viable qualification object. A clean Phase-4 integration object passes four of
the five nodes; the remaining NT004 failure is isolated to four deprecated mixin imports
in the active S99 canonical template. The user authorized a bounded companion
remediation. A documentation-source/direct-child schema-v6 transition authorizes a new
branch from that exact clean Phase-4 base and exactly two changed paths. After the
remediation is statically GREEN and non-force pushed, a separate
documentation-source/direct-child schema-v7 transition binds the resulting exact
commit/tree as operational companion authority. The existing companion branches and
all earlier locks remain immutable.

The first authorized branch object exists at exact commit
`f1134fd041cf020e49cd81ea6ce22e0c68fe718c`, tree
`192e980de03b4aa038c7fc2499653e4cbde845fc`, and schema v7 immutably records it. The
required second sequential review rejected it because four local terminal-order
handlers lost the legacy lifecycle audit call and its daily-kill service activated a
configuration value that the retired mixin path never assigned. Schema v7 remains
historical evidence; it is not the final operational companion authority.

The user authorized correction under the same two-path amendment boundary. The
corrected additive successor is exact commit
`6459d02e87c91940a77d3e11556e36595e1b28d8`, tree
`2ce59d12ecb54960e3cfef664e4eaab9933386b0`, and the remote ref resolves to that same
object. Its exact ordered-handler AST contract preserves FILLED, REJECTED, CANCELED,
and EXPIRED audit logging before `super()` delegation, and it preserves the legacy
effective daily-kill threshold `0.08` without activating the previously unwired config
field. The complete base-to-head diff remains the same two authorized paths. A
documentation-source/direct-child schema-v8 transition must bind this object and its
new RED/GREEN evidence before any NT-V3 workflow, marker, manifest, or test pin changes.

The NT-V3 portion of the amendment remains documentation and governance work. The only
companion-source authority is the two-path S99 structural remediation defined below.
It authorizes no strategy execution, image, wheel, container, frontend, release,
accounting compatibility, venue, deployment, or trading action. The deployed system,
its behavior, and its supported data cadence remain unchanged and are not requalified
by this amendment.

After the draft PR existed, two hosted-only failures required a further additive
successor. Schema v9 binds the already-completed Python-3.12 classifier correction and
authorizes one exact accounting-static dependency pin. It is a Task-8 cause contract;
it does not reopen the original manifest or any completed qualification task.

## Problem statement

The baseline history and repository facts are correct, but the prior plan does not
fully enforce its own fail-closed claims:

1. the current canonical plan is not content-addressed by a separate authority lock;
2. a failed GitHub Actions classifier would skip dependent jobs, while GitHub treats a
   skipped required check as successful;
3. neither the pull-request route nor the first-main-push route is bound to the exact
   reviewed authority, base, manifest anchor, or changed-path contract;
4. the frozen-manifest test validates a self-hash without validating the normative
   per-ID contract;
5. raw remote output can expose credentials before redaction, and the named-pattern
   scanner covers too few credential forms;
6. the repository cannot currently enforce branch protection or required checks on its
   private-repository plan, while merge, squash, and rebase methods are enabled; and
7. the wording that every post-deployment change follows the failure manifest conflicts
   with the necessary governance-document bootstrap;
8. `tests/test_nt004_no_v1_imports.py` can silently select an unpinned sibling or
   operator-specific companion checkout, so a repository-local inventory can vary with
   unrelated workstation state; and
9. the static classifier requires three source/schema tests, two of which traverse a
   fixed `importlib` bridge, while the prior wording rejects every dynamic import,
   making the mandated allowlist internally unsatisfiable.
10. the schema-v4 classifier names a repository that does not equal the configured
    GitHub repository, so the real pull request would be blocked; and
11. Task 6 must edit the hash-bound accounting test after manifest freeze, so treating
    one AST digest as both historical freeze evidence and current-source authority
    creates a self-invalidating contract.
12. the initial hosted classifier inherited a mutable runner-default interpreter instead
    of the plan's Python 3.12 authority; and
13. the hosted accounting-static job did not install the existing exact binary psycopg2
    dependency reached while collecting its authority-selected evidence test.

## Goals

- Bind the amended design and plan by path, SHA-256, Git blob ID, source commit, and
  source tree before qualification begins.
- Preserve the existing recovered history without rebase, squash, amend, force-push,
  or copied implementation from the superseded branch.
- Make classifier failure, missing output, skipped prerequisites, and ambiguous events
  produce failed existing check names rather than skipped-success conclusions.
- Select the reduced static route only for the exact reviewed baseline change.
- Prove the initial failure manifest matches the eight normative contracts before its
  immutable projection is anchored.
- Prevent credential-bearing values from reaching terminal output or accepted evidence.
- Preserve every authority-lock version by exact commit, blob, and SHA-256 while
  installing each successor through an auditable direct-parent transition.
- Bind the configured primary GitHub repository and the authorized companion
  repository/ref/commit/tree/read-secret-name as distinct exact identities.
- Preserve the frozen historical AST digest while placing the post-amendment current
  source hashes and inventory digest in a versioned marker successor.
- Separate the always-local NT004 scan and positive control from the companion NT004
  scan; run the latter only against the exact clean companion commit authorized later.
- Permit only the fixed, hash-bound accounting `conftest.py` bridge and continue to
  reject unresolved imports, unknown helpers, and unproved process effects.
- Pin Python 3.12 before hosted classification and keep migration/accounting dependency
  sets exact, separate, binary-only, and independently governed.
- Represent GitHub enforcement capability truthfully and stop before merge when the
  platform cannot enforce the required policy.
- Keep the qualification static-only and preserve the existing no-runtime boundary.

## Non-goals

- No Task-0, architecture-authority reconstruction, or later migration work.
- No runtime execution, venue access, accounting, database, or trading-behavior change;
  the S99 source edit is limited to behavior-preserving composition substitution.
- No Docker build, image pull, container execution, wheel build, release mode,
  Playwright, npm, or frontend build.
- No branch-protection purchase, repository visibility change, permission change,
  merge, or ready-for-review transition.
- No correction outside the eight frozen baseline failures except the explicitly
  versioned S99 behavior-preservation successor and the schema-v9 hosted-only Task-8
  cause contract. No implementation precedes its applicable authority transition, and
  neither successor edits or reopens the frozen manifest.

## Amendment architecture

### 1. Content-addressed authority lock

Qualification introduced
`docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_AUTHORITY_LOCK.json`
before any RED execution or corrective edit. Authority lock v1 is preserved at
introducing commit `35c59cc46d4f3d1fec801e1a74c4fa7e5b091fa6`, blob
`eda3aa77ac6b1ee41076ae8627f7db8d73d56b62`, and byte SHA-256
`e3bb954fca9326bf3510dd8dfebd546d6bf6f3e843437723730a6bbcbd6a505d`.

Authority locks v2 through v4 are preserved at their bound tuples and recursively bind
their predecessors. The schema-v5 predecessor contains exactly:

- `schema_version` equal to `5`;
- `lineage` equal to `codex/subaccount-baseline-v2`;
- `runtime_authority` equal to `false`;
- a `predecessor` object containing the exact v4 schema version, authority-source
  commit/tree, lock-transition commit, lock blob, and prefixed byte SHA-256 above;
- `github_repository` equal to `neelmusic11/Nautilus_Trader_V3`;
- exact GitHub-main and deployed-anchor commit/tree tuples;
- the authority-source commit and tree that contain the reviewed amendment design and
  canonical plan;
- both document paths, SHA-256 values with a `sha256:` prefix, and Git blob IDs; and
- `companion_authority` containing repository
  `neelmusic11/Nautilus_Strategies`, ref
  `refs/heads/codex/task47-entry-intent-settlement`, commit
  `1f40e1b779cff9789bec382081040adf329f483e`, tree
  `100ac0143a533046fe49ecb6199ce525006684c6`, and read-secret name
  `NAUTILUS_STRATEGIES_READ_TOKEN`; and
- the exact sorted post-deployed qualification changed-path contract (the diff from the
  locked deployed anchor, not the much larger recovered `main..deployed` range) and its
  canonical SHA-256 digest.

The current authority-source commit is the reviewed documentation commit immediately
preceding the lock-transition commit. In that source commit the lock path must still
contain the exact predecessor bytes. The current transition commit must have exactly one
parent, that parent must be the current authority-source commit, and it may change only
the lock path. Its
lock blob must equal the current lock blob. The anchor resolver enumerates the ancestry
path from the current authority-source commit, selects the commit whose sole parent's
lock blob equals the bound predecessor blob and whose own lock blob equals the current
blob, and
requires exactly one candidate. Zero candidates, multiple candidates, a merge, a
non-direct parent, an additional changed path, or differing bytes is a hard failure.
Governance tests recursively load v2 and v1 with `git show`, verify their blobs and byte
digests, and prove the original v1 introduction plus every direct-child transition from
its own authority source. The lock never claims to contain its own current transition
commit ID.

Marker schema v3 copies the authority-source tuple, current lock-transition commit,
lock digest, both document digests, repository identities, companion authority, and
changed-path digest. It also binds the safe-node digest, current accounting source
hashes, and current deterministic AST-inventory digest. Its predecessor object binds
the exact schema-v2 marker introducing commit, blob, and byte SHA-256. A copied or
regenerated marker whose values differ from the anchored lock/current classifier is
invalid. The schema-v2 marker remains immutable in its Git object; schema v3 is an
auditable successor, not a rewrite.

### 1A. Two-stage S99 companion authority

Schema v6 preserves schema v5 as its exact predecessor and preserves the schema-v5
`companion_authority` as the failed candidate record. It adds exactly one
`companion_remediation_authority` object. That object binds repository
`neelmusic11/Nautilus_Strategies`; clean base commit
`0aa85dae7a3764c57eda2b80b9249b105c8dabec`; base tree
`2a350f7351397bdc22f96a7e935d3c5fdb703f2a`; target ref
`refs/heads/codex/baseline-v2-s99-remediation`; the sorted two-path allowlist
`strategies/S99/doomed/Doomed_NT.py` and
`tests/test_s99_composition_contract.py`; the canonical allowlist digest computed as
SHA-256 over compact, ASCII JSON (`sort_keys=True`, separators `(',', ':')`, no trailing
newline); failure
evidence SHA-256
`bdf91a4aea115a12a8e4f591611ae1e93f677c458e74a5e7b86df4c99d575e74`; and
`runtime_authority: false`. Its prohibited-action list covers strategy execution,
venue access, deployment, build, image, container, wheel, compatibility, and release
modes. No other companion path or action is authorized.

Schema v6 is creation authority, not final checkout authority. The target ref must be
absent before creation, the new branch must have the exact bound base, and its final
diff must equal the two-path allowlist. History rewrite, force-push, merge, rebase,
amend, branch deletion, and edits to the existing schema-v5 branch are prohibited.
Static RED evidence precedes the source edit. Static GREEN includes the new import-free
AST contract, the existing shared forwarder tests, NT004, and the four exact accounting
identity/hash nodes. A secret match, dirty checkout, unexpected path, different base,
runtime reachability, or any additional failed node blocks without retrying unchanged.

Schema v7 is final object authority. It recursively binds the full schema-v6 tuple,
replaces operational `companion_authority` with the exact new ref/commit/tree, and binds
the GREEN evidence digests. It is installed only after the companion commit is pushed
without force and the remote ref is independently resolved to the same object. NT-V3
workflow/marker/test/manifest corrections may use the new object only after the v7
lock-only direct child is committed. The two transitions cannot be collapsed: an
unknown future commit cannot be content-addressed by the authority that permits its
creation, and a moving branch must never substitute for the final immutable tuple.

The schema-v7 operational tuple is repository `neelmusic11/Nautilus_Strategies`, ref
`refs/heads/codex/baseline-v2-s99-remediation`, commit
`f1134fd041cf020e49cd81ea6ce22e0c68fe718c`, tree
`192e980de03b4aa038c7fc2499653e4cbde845fc`, and read-secret name
`NAUTILUS_STRATEGIES_READ_TOKEN`. Its `companion_validation_evidence` object contains
the five basename/SHA-256 pairs in the canonical plan and no secret value, raw output,
or workstation path.

### 1B. Review-remediation successor authority

Schema v8 preserves schema v7 as its exact predecessor and records why the schema-v7
object failed the mandatory second review. It changes no remediation repository, ref,
base, allowlist, prohibition, runtime authority, or NT-V3 changed-path contract. It
replaces only the operational companion commit/tree with
`6459d02e87c91940a77d3e11556e36595e1b28d8` /
`2ce59d12ecb54960e3cfef664e4eaab9933386b0` and extends
`companion_validation_evidence` with the five review-remediation basename/digest pairs
listed in the canonical plan. The corrected commit must be a normal descendant of the
schema-v7 object, the remote ref must resolve exactly, and the complete diff from the
schema-v6 base must remain exactly the same two paths.

The stronger contract requires the literal legacy-effective service threshold `0.08`
and the exact ordered lifecycle-log, `super()`, and existing fill-handler statements.
Removing the log call, moving it after delegation, changing the threshold back to the
config field, expanding scope, or weakening the exact AST comparison fails. The
contract remains import-free and static. No S99 strategy import/execution, venue access,
build, image, container, wheel, release, deployment, or trading action is authorized.

Schema v8 is installed by one documentation-source commit followed by one direct-child
lock-only commit. After independent recomputation, NT-V3 may update the exact workflow,
marker, manifest, and governance tests to the schema-v8 tuple. The schema-v7 lock and
its companion object remain immutable and auditable; schema v8 is an additive
behavior-preservation correction, not a history rewrite.

### 1C. Hosted accounting dependency successor authority

This section is the design summary. The canonical plan's literal
`hosted_qualification_amendment` JSON and ordered Task-8 Step 4A/Step-5 sequence are the
normative executable contract.

The initial draft-PR classifier ran before an explicit interpreter setup on GitHub's
mutable `ubuntu-latest` image and rejected the Python-3.12 AST authority. The additive
commit `60234010c58412d6820bdb97a082f17d79a60aec`, tree
`adb663f00fe9e7d9b8c09dfc1cc8c0ee3933cdf7`, pins Python 3.12 before classification;
the next hosted run proved the classifier, lint, and migration routes GREEN. That run's
accounting job then failed during collection because the selected evidence test reaches
the existing `nui.sdk.client` import of `psycopg2`, while the static accounting
environment installed only pytest and PyYAML. The canonical plan binds the sanitized
failed-run and classifier RED/GREEN evidence digests.

The user authorized one accounting-only dependency correction. A
documentation-source/direct-child schema-v9 transition recursively preserves schema v8
and adds `hosted_qualification_amendment` with exact failed-run identity, evidence
digests, package sets, job/step scope, runtime prohibition, and the existing two
`psycopg2-binary==2.9.13` wheel hashes from `runner/requirements-runtime.lock`.
The canonical plan's literal JSON value is the exact and complete object schema: no key,
array member, or value may be omitted, added, or substituted. It binds PR 150; first
failed head/tree `ac3ee9c4de6a47d4540d5711beed65551a70d8fc` /
`795299581770b597e7c6ebc76fe5fe78263a8463`, run/job
`45237614464` / `137913415021`; corrected head/tree
`60234010c58412d6820bdb97a082f17d79a60aec` /
`adb663f00fe9e7d9b8c09dfc1cc8c0ee3933cdf7`, run/accounting job
`45238992163` / `137918502650`; and every named evidence digest. Schema v9 does not
authorize consuming that lock file or another requirements file.

The exact schema-v8 predecessor is authority source/tree
`268123b7e0169c9c417cc740e663f1743a53a831` /
`86fb03669ef33817b5deca0fbe58bf4d0e38bcb3`, transition commit
`1962fde07299a826d2cd69a8fab8d06ae7f72617`, lock blob
`ac38976027c264d0fb2fcd72511786fa7c2d9e90`, and lock byte SHA-256
`88d77123e0d2deb0442b593cf10648fb534e0ed34a70805238db26eb2afbefa3`.
Schema v9 uses the existing five-field top-level predecessor shape: those exact
authority source and tree, transition commit, lock blob, `sha256:`-prefixed lock digest,
and `schema_version: 8`; it does not nest the complete schema-v8 lock. Its exact
top-level key set is the schema-v8 key set plus `hosted_qualification_amendment`. Only
`authority_source`, `documents`, `predecessor`, `schema_version`, and the new hosted
object may differ from v8; every other top-level value remains exact. Recursive
validation loads the complete v8 bytes from the bound transition/blob.
The schema-v9 documentation-source commit must be the direct child of
`60234010c58412d6820bdb97a082f17d79a60aec` and change only the canonical plan and this
design. Its direct child changes only the authority lock. Governance must recursively
validate the unique v1-through-v9 transition chain and reject a copied, missing,
multiple, or non-direct schema-v9 transition.

The unchanged runtime-lock provenance is path `runner/requirements-runtime.lock`, Git
blob `fef742f26c4fc66eebb05eec17173e6ddf259440`, full-file SHA-256
`751f20946565aadb3d7e5d309b26545f2a7f9c54cb6704b78ccd11d7c4c0790f`, and exact
`psycopg2-binary==2.9.13` line with the two wheel SHA-256 values in the canonical object.
Those wheel hashes are provenance-only: CI enforces the exact version and binary-only
resolution, while governance enforces the unchanged lock object and bytes. This
amendment does not authorize `--require-hashes`, installing the runtime lock, adding a
requirements file, or downloading/verifying wheel artifacts separately.

After schema v9 is committed and independently recomputed, only the static
`accounting-contract` install step may add `psycopg2-binary==2.9.13`. The static
migration install remains exactly pytest 9.0.2 plus PyYAML 6.0.3; the accounting install
is exactly those two packages plus the one psycopg2 binary pin. Both retain
`--only-binary=:all:` and `pip check`. No pip upgrade, dependency range, additional
direct dependency, skip, stub, lazy import, production-source edit, test-selection
change, or heavy-route change is allowed. Workflow governance tests must compare the
two jobs separately and fail on package leakage in either direction.

The schema-v9 implementation scope is limited to `.github/workflows/ci.yml`,
`tests/test_subaccount_baseline_v2_governance.py`, and
`docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json`.
That three-path restriction applies to the remediation commit only; it neither consumes
nor replaces the later one-time Task-8 `PROJECT_STARTUP_RECORD.md` metadata checkpoint.
The authority documents and lock change only through the two-stage transition.

Marker schema 3 remains schema 3 and preserves its schema-v2 predecessor, repository,
lineage, deployed anchor, final-path digest, companion authority, current accounting
inventory, canonical encoding, and `runtime_authority: false`. Only `canonical_plan`,
`amendment_design`, `authority_source`, `authority_lock_sha256`, and
`authority_lock_transition_commit` are refreshed to schema-v9 identities. The marker
must not contain a self-referential candidate commit or digest.
Its exact pre-refresh object is the schema-3 marker last changed by commit
`805bcdcc68dbb8bb03edc1af7210a893f433f3eb`, blob
`495b655ba725c612421b1c0937e19091fbeb8cc1`, byte SHA-256
`5f085da2665ad7ac4a165d03332a80bfed7997844e4a2ac16f1b754403f3934d`;
the remediation diff may alter only those five named fields relative to those bytes.

This successor is an immutable post-freeze Task-8 cause contract, not a new failure
manifest entry. Tasks 1–7 and the frozen manifest are not reopened, rerun, edited, or
re-frozen. Task 8 installs the documentation-source commit, then lock-only commit, then
focused RED, then the three-path implementation and GREEN/adversarial verification,
then sequential reviews and one non-force push. All four governance-required hosted
checks must pass before the existing one-time metadata checkpoint is written. No
runtime, strategy, venue, build, image, container, wheel, release, deployment, or
trading behavior is authorized.

Governance also performs a deterministic whole-workflow delta proof. Starting from
the `.github/workflows/ci.yml` bytes in the schema-v9 authority-source commit, the
current workflow must equal exactly two unique substitutions: the embedded classifier's
`V7_LOCK_BLOB` reference becomes `V8_LOCK_BLOB`, and the accounting static install pair
becomes the exact accounting triplet. The migration job and every other ordinary,
static, and heavy-route byte remain identical.

The single later `PROJECT_STARTUP_RECORD.md` checkpoint records both failed hosted
runs, the pre-metadata amended head/tree and four successful run/job results, schema-v9
authority/document/marker identities, review verdicts, storage/residual state, and the
complete false-mode proof. That proof uses the 12 exact canonical literal names from the
hosted object: `accounting_compatibility_mode`, `build`, `container`,
`core_wheel_mode`, `deployment`, `image`, `release`, `runtime`,
`strategy_execution`, `trading`, `venue_access`, and `wheel`. It may refresh only those
fact families defined by Task 8;
it binds no metadata-commit object and cannot recursively checkpoint itself.

The S99 code change is architectural substitution only. It replaces the four deprecated
behavior-mixin bases with the repository's existing three forwarding bases and four
composed services. It preserves the S99 signal logic, configuration, subscriptions,
gate calls, order/position handlers, boot sequence, and local event overrides. The
contract test parses source with the standard-library AST and never imports or executes
the strategy. No venue, runtime, build, image, container, wheel, compatibility, release,
deployment, or trading authority is granted.

### 2. Exact event and scope classifier

The classifier has three internal results: `static`, `ordinary`, and `blocked`. It emits
the job output `static_route=true` only for `static`, `static_route=false` only for
`ordinary`, and exits nonzero without a route output for `blocked`.

A baseline pull request is `static` only when all of these predicates hold:

- event is an internal pull request to `main`;
- base SHA is the locked GitHub-main commit;
- head ref is exactly `codex/subaccount-baseline-v2`;
- base is an ancestor of head and their merge base is exactly the locked base;
- deployed anchor, authority-source commit, and current lock-transition commit are ancestors
  of head;
- current authority lock, amendment design, canonical plan, marker, manifest immutable
  projection, safe-node allowlist, and AST inventory match their anchors; and
- `deployed-anchor...head` has exactly the locked post-deployed qualification path set,
  while the exact deployed anchor commit/tree binds the recovered range, with no runtime,
  migration, Dockerfile, compose, release-script, strategy, venue, or trading path.

The current qualification does not enable a static first-`main`-push route. Until a
separately authorized merge amendment creates a content-addressed merge-authorization
record, every candidate first `main` push is `blocked`. That later record must bind at
least the exact repository and PR number, reviewed PR head commit and tree, base commit,
four successful governance-check run IDs and conclusions for that head, approving review
ID and reviewed commit, post-deployed qualification-path digest, and
authorization-record digest. The main-push classifier must query authoritative GitHub
PR, review, and check-run metadata
and require an exact match to that record; branch names, commit messages, or a locally
constructed merge are not evidence of association.

The authorization record's `authorization_record_sha256` is not a recursive self-hash.
It is SHA-256 over canonical UTF-8 JSON with sorted keys and compact separators after
removing only `authorization_record_sha256`; the stored value uses the `sha256:` prefix.
The later amendment must independently anchor the exact full record bytes and reject a
missing field, a second excluded field, or any projection/digest mismatch.

Only after that separate amendment may the first `main` push be `static`, and then all
pull-request authority predicates that apply to the pushed tree must hold and:

- `before` equals the locked GitHub-main commit;
- `after` is a two-parent merge commit whose first parent equals `before`;
- the second parent and its tree equal the authorized reviewed PR head and tree;
- GitHub reports the bound PR as merged with `merge_commit_sha` equal to `after`, the
  locked base, the exact internal head repository and ref, the bound approving review on
  the authorized head, and the bound successful check runs on that same head;
- the marker is added exactly once in `before..after`, with anchored bytes;
- `deployed-anchor...authorized-second-parent` has exactly the locked post-deployed
  qualification path set; and
- no additional parent, commit range, path, or marker mutation is present.

Missing merge authorization, base drift, missing history, direct pushes, octopus merges,
rebased/squashed history, PR/head/tree/review/check mismatch, marker modification, extra
paths, stale authority, or classifier error is `blocked`.
A later valid `main` push that does not touch the marker is `ordinary` and retains the
existing heavy route.

### 3. Existing check names fail closed

`lint`, `test`, and `accounting-contract` depend on `baseline-route` and use job-level
`if: ${{ always() }}`. Each starts with a no-checkout dependency gate:

- `lint` fails unless `baseline-route.result == 'success'` and the route output is
  exactly `true` or `false`;
- `test` and `accounting-contract` additionally fail unless `lint.result == 'success'`;
- no checkout, installation, test, upload, or heavy step runs before that gate; and
- every later step requires the relevant successful dependency result plus its exact
  static or ordinary route condition.

This converts missing outputs and failed prerequisites into failures under the existing
check names instead of skipped conclusions. The separate classifier remains a fourth
governance-required check.

### 4. GitHub enforcement capability boundary

Startup records the branch-protection API result, repository-ruleset capability, allowed
merge methods, and whether each governance-required check is actually server-enforced.
The current observed state is `ENFORCEMENT_UNAVAILABLE`: the private repository returns
HTTP 403 for protection/ruleset capability and permits merge, rebase, and squash.

A draft PR may be opened and its four checks observed, but the plan must call them
`governance-required` until GitHub enforcement is proven. Merge authorization remains
disabled while enforcement is unavailable. Enabling protection, changing repository
visibility or subscription, changing merge methods, or installing an external enforcing
integration requires separate user authorization and a plan amendment.

### 5. Normative manifest contracts

The governance test defines one exact immutable contract per ID. Each constant includes
the ID, command identifier, failed predicate, affected paths, allowed paths, and initial
disposition. The test compares the introduced manifest against those constants; a digest
computed from the manifest itself is not sufficient.

Initial-state tests load the manifest from its introducing commit and require:

- the exact eight contracts in sorted order;
- `CORRECT_IN_SCOPE` for the five repository-local entries;
- `STOP_FOR_AMENDMENT` for the three companion-repository entries; and
- empty resolution and GREEN evidence fields.

Current-state tests separately permit only `disposition`, `resolution`,
`green_exit_status`, `green_evidence_path`, and `green_sha256` to transition. Every other
field, entry order, and initial value remains protected by the introducing-commit anchor.

The manifest's `ast_inventory_sha256` is part of that immutable historical projection.
It continues to identify the classifier result at manifest introduction and is compared
with the exact introducing Git object; it is not overwritten after the authorized
Task-6 edit. Marker v3 separately binds the current source hashes and current inventory
digest. Current workflow classification requires both time-indexed proofs. This avoids
making the frozen manifest mutable and avoids requiring a marker to hash itself.

`CI-XREPO-003` records the deterministic defect in the companion NT004 gate: the test
can select a sibling or operator-specific directory without an exact Git commit or clean
checkout proof. Phase-A repository-local inventory runs only
`test_nt004_no_new_v1_imports_in_ntv3` and `test_nt004_has_teeth`. The companion node is
not skipped or weakened; Task 6 runs it against the same exact `STRATEGIES_REPO` and
`STRATEGIES_COMMIT` authority used by the other companion checks. Its correction removes
all fallback discovery, fails loudly on absent/mismatched/dirty authority, and leaves the
NT004 detection rules unchanged.

### 6. Deterministic accounting classifier bridge

The static classifier rejects unresolved imports and every dynamic import except one
closed bridge already present in `tests/accounting/test_release_lane.py`:
`_boundary_auditor` may load only `tests/accounting/conftest.py` through the literal
`importlib.util.spec_from_file_location` / `module_from_spec` / `exec_module` sequence.
Approval requires exact source hashes for both files, the literal target path, a literal
auditor name in `{audit_hard_do_not_create_registry, audit_accounting_reuse}`, traversal
of both modules' reachable call graphs, and constant resolution of every process record.
The only extra process argv forms permitted through that bridge are exact read-only
`git -C <repo-root> rev-parse --show-toplevel` and
`git -C <repo-root> ls-files -z`. The sole fallback eligible for approval is the
hash-bound `_runtime_source_files` exception branch's bounded, read-only
`root.rglob("*")`; it is recorded explicitly in the inventory and cannot launch a
process, escape `root`, or write. A changed bridge, unknown symbol, unresolved value,
any other fallback, additional import, shell string, environment-dependent argv, or
other process API is unsafe. This is a semantic classifier rule, not a node-ID exception.
The exact bridge expectation is
`test_hard_do_not_create_registry -> audit_hard_do_not_create_registry` and
`test_designated_reuse_seams_remain_canonical -> audit_accounting_reuse`.
`test_phase3_hard_do_not_create_registry` must have no bridge edge; it is safe only when
its entire reachable same-module graph contains no process launcher, dynamic execution,
dynamic import, or write-capable filesystem call. Missing, added, or changed bridge
edges are semantic drift and block classification.

Task 6 changes only portability helpers outside the three selected safe-node reachable
graphs. After that change, the complete current accounting source remains reclassified;
the current inventory and source hashes are bound by marker v3, while the original
manifest digest remains historical. Any safe-node set change, new reachable bridge,
process, import, fallback, write capability, or classifier nondeterminism still blocks.

### 7. Pre-output sanitation and no-echo scanning

No command that can expose credentials may stream raw stdout, stderr, shell tracing, or
exception text to the terminal. Such commands run with tracing disabled and stdout and
stderr captured in memory (or in a mode-`0600` quarantine file when bounded memory cannot
be proven). A standard-library sanitizer and scanner process the capture before any
terminal emission or evidence acceptance. On a match they emit only a safe command ID,
pattern ID, and quarantine reference, then block. Sanitized exceptions must omit command
arguments, environment values, response bodies, and raw URLs.

Remote inspection follows that universal rule. The sanitizer emits only remote name,
transport, host, and a SHA-256 of the path after removing user information, password,
query, and fragment. Raw values are never written to accepted evidence or echoed to the
operator. Other potentially sensitive inspections—including GitHub API responses,
environment-derived configuration, and subprocess failures—use the same capture-first,
scan-before-emission boundary.

The no-echo scanner retains the existing private-key, AWS-access-key, GitHub-token, and
Slack-token identifiers and adds:

- DSA and PGP private-key markers;
- GitLab tokens;
- JWT-shaped bearer values;
- credential-bearing URL user information;
- assignment-shaped password, token, API-key, API-secret, secret-key, and private-key
  values, including Binance-labelled variables; and
- authorization and cookie header assignments.

The scanner prints only safe pattern IDs and paths. A match quarantines the candidate
and blocks acceptance without printing the matching value. Both successful and failed
command captures are scanned before any content is displayed; accepted evidence is
scanned again before it is referenced by a tracked record.

### 8. Bootstrap and manifest wording

The manifest boundary applies to corrective source, test, workflow, and operational
documentation changes. The reviewed amendment design, canonical plan, authority lock,
startup records, governance test skeleton, frozen manifest, marker, safe-node allowlist,
and evidence index are the explicitly enumerated governance bootstrap. They may precede
corrective changes but are themselves path-locked, reviewed, and content-addressed.

## Validation strategy

The amended plan must require:

- exact live-remote comparison without mutating remote-tracking refs;
- exact primary identity `neelmusic11/Nautilus_Trader_V3` and exact companion
  repository/ref/commit/tree/read-secret-name binding, with no credential value read;
- document, lock, marker, and manifest fixed-point tests;
- pure classifier tests for all static, ordinary, and blocked event classes;
- workflow-structure tests proving failed dependencies cannot yield skipped existing
  checks;
- exact post-deployed locked-path equality for the PR head and any later authorized
  first-main-push second parent, with the recovered range bound by its exact anchor;
- no-echo scanner positive and negative fixtures that contain synthetic credentials;
- distinct historical-manifest and current-marker AST-inventory proofs;
- Bash syntax, in-memory Python syntax, cache-disabled Ruff/pytest, diff, immutable
  migration, storage, and residual checks; and
- sequential read-only architecture/specification and code/test/safety reviews.

No validation command may build, pull, run, start, stop, or remove a container; build a
wheel, image, frontend, or release artifact; contact a venue; or execute a strategy.

## Failure, rollback, and completion

Any authority mismatch, remote-base drift, unsupported enforcement claim, skipped check,
extra path, secret match, manifest-contract mismatch, missing companion authority, or
prohibited command stops without fallback. Before merge, rollback remains branch
abandonment. After a future separately authorized merge, rollback is an additive revert
of correction commits; recovered history is never rewritten.

The documentation amendment is complete when this design and the canonical plan agree,
independent document reviews approve them, their hashes are reported, and the branch is
clean. Baseline qualification implementation, authority-lock creation, draft-PR creation,
and all builds remain later work.
