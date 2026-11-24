# Subaccount Baseline V2 Canonical Recovery and Qualification Plan

> **Canonical authority:** This document combines the approved baseline-v2 recovery design and its executable qualification plan. It incorporates the normative governance corrections in `docs/superpowers/specs/2026-11-23-subaccount-baseline-v2-governance-amendment-design.md`. Use `superpowers:subagent-driven-development` when available, otherwise `superpowers:executing-plans`, to implement it. Read-only reviewers are permitted, but the primary remains the only implementation writer before the later PLAN-T00 GENESIS. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Qualify the exact deployed NT-V3 source revision on a clean GitHub branch, correct only reproduced governance/portability defects, and produce a reviewable draft baseline PR without changing runtime or trading behavior.

**Architecture:** Preserve `82c903c..4c4a7fd` as recovered historical lineage. Establish an explicitly enumerated, content-addressed governance bootstrap, place the initial corrective source, test, workflow, and operational-documentation changes behind a frozen failure manifest, and require any later hosted-only correction to use an additive, content-addressed successor cause contract without editing that manifest. Keep the existing check names and make dependency/classifier failures fail under those names. Give only the exact baseline-v2 pull request a static-only route that cannot build images, wheels, containers, or frontend bundles. The first-main-push static route remains disabled until a later, separately authorized merge amendment binds the exact reviewed PR head/tree and authoritative GitHub review/check metadata. Resolve repository-local defects additively; bind the authorized private companion revision and CI read mechanism exactly before correcting the three cross-repository entries.

**Tech Stack:** Git/GitHub Actions, Python 3.12 standard library, pytest, existing PyYAML/Ruff dependencies, Bash static syntax checks, Markdown/JSON governance records.

---

## Authorized pre-freeze authority amendment v2

The first Phase-A migration inventory, retained under run ID
`20261123T053022Z-fbc45ab2e81c`, produced four failures where the v1 plan allowed
exactly three. The additional node was
`tests/test_nt004_no_v1_imports.py::test_nt004_no_new_v1_imports_in_ns_strategies`;
it selected an unpinned operator checkout through fallback discovery. Its sanitized
inventory evidence SHA-256 is
`c374fde34c7279df1a4b3f426659867d9a54e8af6ccf19a7eb492e70fe6724ca`.
Execution stopped before manifest creation or any corrective edit, as v1 required.

The authorized amendment preserves authority lock v1 at commit
`35c59cc46d4f3d1fec801e1a74c4fa7e5b091fa6`, blob
`eda3aa77ac6b1ee41076ae8627f7db8d73d56b62`, and byte SHA-256
`e3bb954fca9326bf3510dd8dfebd546d6bf6f3e843437723730a6bbcbd6a505d`.
One reviewed documentation-source commit followed by a direct-child lock-only commit
installs schema-v2 authority. The v2 lock binds its predecessor, the amended document
bytes, and the expanded path contract. No corrective command may resume between those
two commits.

The pre-classifier audit preserved v2 and found one ambiguity before classifier code or
manifest creation: the blanket fallback wording also covered the mandated auditor's
bounded read-only `root.rglob("*")` error branch. Lock v2 remains immutable at
`e604fe9c34972f86f36c3407c55e8b68d319a78b` / blob
`16f0e3298c1753ff2508c9ce2cfad0940ee64c43` / byte SHA-256
`a08a301c320cc48583561f55a54b6f5b9043d7d4c4d0a7dc75a34b94ff2aa384`.
A second documentation-source/direct-child transition installs schema-v3 authority and
recursively binds both earlier locks.

The first classifier RED then proved that the third mandated node,
`test_phase3_hard_do_not_create_registry`, is pure static and has no bridge edge. Lock
v3 remains immutable at `0a641867288dae391b407303348ecda0f887bf69` / blob
`9e37e0d31854181881847a278cd8858b0dbef972` / byte SHA-256
`60dd798469f156ecda95a056eacad9b3baaa33da77fa2ff77425dc061e9ec471`.
Schema-v4 authority corrects that factual expectation: two exact nodes require their
fixed auditor symbols; the Phase-3 node requires a fully traversed process-free,
import-free graph and is never approved merely by node ID.

The repository-local Phase-A migration inventory runs the NT-V3 NT004 node and its
positive control, but not the companion node. The companion node becomes exact manifest
contract `CI-XREPO-003` and runs only in Task 6 against the same exact, clean
`STRATEGIES_REPO`/`STRATEGIES_COMMIT` authority as the release-lane checks. This is a
classification change, not a skip or validator weakening.

The accounting AST classifier may traverse the existing fixed
`_boundary_auditor` bridge only when both source files and the literal target/symbols are
hash-bound, the complete reachable graph is classified, and the only additional process
records are exact read-only `git -C <repo-root> rev-parse --show-toplevel` and
`git -C <repo-root> ls-files -z`. The only eligible fallback is the hash-bound
`_runtime_source_files` exception branch's bounded read-only `root.rglob("*")`, which
must be recorded in the inventory. Every unresolved import, changed bridge, other
fallback, unknown helper, write-capable path, or unproved process remains unsafe.

## Authorized post-freeze repository and companion authority amendment v5

The live configured GitHub repository identity is
`neelmusic11/Nautilus_Trader_V3`. The schema-v4 plan, workflow classifier, and
governance tests incorrectly used `neelmusic11/NT-V3`; that string does not identify the
configured `origin` and cannot classify the real pull request. The user authorized a
versioned correction rather than an in-place exception. Schema v4 remains preserved at
transition commit `149f2e94fba4800372bff74ab68bc1466aaa60ee`, lock blob
`830ebb614fd7f8b3baaaf5ed413489d8f0242bcd`, and byte SHA-256
`939a42fff5876f996fc9d544c7a3a3912b13d47828a62beb1b0c58d3801db0ca`.

The same authorization selected companion option 1. The clean companion branch
`refs/heads/codex/task47-entry-intent-settlement` now exists in private repository
`neelmusic11/Nautilus_Strategies` at exact commit
`1f40e1b779cff9789bec382081040adf329f483e`, tree
`100ac0143a533046fe49ecb6199ce525006684c6`. GitHub Actions read access is named only by
secret identifier `NAUTILUS_STRATEGIES_READ_TOKEN`; its value is never read, printed,
stored in evidence, committed, or passed to a non-checkout step.

Install this amendment as one documentation-only authority-source commit followed by a
direct-child schema-v5 lock-only transition. The schema-v5 lock recursively binds v4,
adds exact `github_repository` and `companion_authority` objects, retains the same
16-path post-deployed contract, and binds the amended plan/design bytes. No Task-6 RED
or corrective edit may occur between those two commits.

Task 6 then replaces the schema-v2 marker with canonical schema v3. Marker v3 binds its
exact schema-v2 predecessor, schema-v5 lock transition, repository identities,
companion tuple, safe-node digest, current accounting source hashes, and the current
deterministic AST-inventory digest. The frozen manifest and its original
`ast_inventory_sha256` remain byte-for-byte historical authority from introducing
commit `04d345052f2959262a17c9b599e9a3f40bb5ae74`; they are never rewritten to describe
the later approved portability edit. Governance validates that historical projection
against its introducing Git object and validates the post-amendment current AST
inventory against marker v3. This separates two time-indexed facts and avoids a
self-invalidating freeze or recursive marker loop.

## Authorized S99 companion remediation amendment v6/v7

The exact schema-v5 companion candidate was exercised only through the five static
Task-6 nodes. At
`1f40e1b779cff9789bec382081040adf329f483e`, three nodes failed because that historical
branch predates nine required Phase-4 source manifests. The clean Phase-4 integration
commit `0aa85dae7a3764c57eda2b80b9249b105c8dabec`, tree
`2a350f7351397bdc22f96a7e935d3c5fdb703f2a`, passes those four accounting identity and
hash nodes; its sole remaining failure is the unchanged NT004 companion scan, which
reports the four deprecated v1 mixin imports in the active canonical template
`strategies/S99/doomed/Doomed_NT.py`. The sanitized combined failure evidence is
`task6-companion-candidate-failures.txt`, SHA-256
`bdf91a4aea115a12a8e4f591611ae1e93f677c458e74a5e7b86df4c99d575e74`.

The user authorized a bounded S99 remediation amendment. Install schema v6 before any
companion mutation. Its authority source is a documentation-only commit and its direct
child changes only `BASELINE_V2_AUTHORITY_LOCK.json`. Schema v6 recursively binds v5,
retains the failing schema-v5 companion tuple as historical evidence, and adds a
`companion_remediation_authority` object containing exactly:

- repository `neelmusic11/Nautilus_Strategies`;
- clean base commit/tree `0aa85dae7a3764c57eda2b80b9249b105c8dabec` /
  `2a350f7351397bdc22f96a7e935d3c5fdb703f2a`;
- target ref `refs/heads/codex/baseline-v2-s99-remediation`;
- allowed changed paths `strategies/S99/doomed/Doomed_NT.py` and
  `tests/test_s99_composition_contract.py`, in sorted order and with their canonical
  list digest;
- the failure-evidence SHA-256 above; and
- `runtime_authority: false` plus explicit prohibitions on strategy execution, venue
  access, deployment, build, image, container, wheel, compatibility, and release modes.

Create that new branch from the exact base without rewriting, merging, or modifying the
existing schema-v5 companion branch. Write the AST contract test first and retain its
RED. The test must require the established four-service composition contract: the three
shared forwarders before `Strategy`, all four service objects, no deprecated mixin
imports or bases, the required `_sl_observe_close` delegation, real-ID order-log rebuild
in `on_start`, and the existing local denial/fill-handler behavior. Then make the
minimal S99 source migration by following the already-reviewed canonical demo template;
do not change signals, configuration defaults, subscriptions, cadence, gate thresholds,
order submission, position handling, boot phases, or venue behavior.

Validation is static and import-free for the new contract. In addition, run the existing
shared forwarder unit tests and the five exact Task-6 companion nodes against the clean
candidate checkout. Use the retained secure pytest allocator, one fresh child per
pytest process, `PYTHONDONTWRITEBYTECODE=1`, and `-p no:cacheprovider`. Run the approved
in-memory AST syntax check, Ruff with `--no-cache`, exact diff/scope checks, and a
redacted secret scan. Never import or execute the S99 strategy, start a runner, access a
venue, or invoke build/container/release modes.

After GREEN, commit and non-force push the new companion ref. Then install a second
documentation-source/direct-child transition as schema v7. Schema v7 replaces the
operational `companion_authority` tuple with the exact reviewed remediation ref,
commit, and tree, preserves the complete schema-v6 authorization tuple and evidence,
and removes no historical lock. Only after schema v7 is committed and independently
recomputed may the pending NT-V3 Task-6 workflow, marker, tests, and manifest bind and
exercise that exact companion commit. This two-stage transition is mandatory: schema
v6 authorizes creation; schema v7 identifies the resulting immutable object. It avoids
self-reference and moving-ref authority.

The first authorized remediation object completed on the new ref without modifying the
schema-v5 branch. Its exact commit is
`f1134fd041cf020e49cd81ea6ce22e0c68fe718c`, tree
`192e980de03b4aa038c7fc2499653e4cbde845fc`. The remote ref was independently resolved
to that commit and the checkout was clean. Its retained evidence set is:

- RED contract: `s99-composition-red-pytest.txt`, SHA-256
  `f8d5d0edc0aed1a86a7f86868130ad9c3cd42431a2e27bcd5b52d585b0905cb9`;
- final focused contract/syntax/lint GREEN: `s99-precommit-green.txt`, SHA-256
  `7186f904c9b3c153f242b1f6f84e8bc3e39fccae1eefd53fd915a064217cd759`;
- shared-forwarder GREEN: `s99-forwarders-green.txt`, SHA-256
  `827f56da9b1fdeb91b717b53f5c16d853002568a82118a477e5267b98005612e`;
- post-F541 syntax/lint GREEN: `s99-static-validation-after-f541.txt`, SHA-256
  `0a59836ecd733d70df001ab5a1483784a6728b46e9f6988ae94cec9060cd5119`;
  and
- the five exact Task-6 nodes GREEN: `task6-companion-remediation-green.txt`,
  SHA-256 `bd85106c30e6316e6e0ce42000316059045e3600d64667fb0763a5b1c24a4372`.

Every file is mode `0600` under the retained run evidence directory. Schema v7 bound
this exact tuple and evidence before the pending NT-V3 Task-6 edits resumed.

The required second sequential code/test/safety review then rejected that first object.
It proved two behavior-preservation gaps inside the same authorized S99 composition
seam: removing `OrderLifecycleMixin` also removed the FILLED, REJECTED, CANCELED, and
EXPIRED audit-log calls from S99's local handlers, and constructing
`DailyPnLKillService` from `config.daily_kill_threshold` activated configuration that
the retired mixin path never assigned and therefore changed non-default entry-gate
behavior from the legacy effective `0.08`. The failed review is a hard-gate RED; schema
v7 and commit `f1134fd041cf020e49cd81ea6ce22e0c68fe718c` remain immutable historical
evidence and are not final operational authority.

The user authorized the companion remediation amendment. Under the existing schema-v6
two-path allowlist, write a stronger import-free AST contract first. It must require the
legacy-effective `DailyPnLKillService(threshold=0.08)` construction and exact ordered
log, `super()`, and fill-handler statements for the four local terminal-event handlers.
Then make only those demonstrated source corrections. Do not add paths, change any
signal/order/position algorithm, activate a configuration field, or invoke the strategy.

The additive correction is exact commit
`6459d02e87c91940a77d3e11556e36595e1b28d8`, tree
`2ce59d12ecb54960e3cfef664e4eaab9933386b0`, on the same remediation ref. The remote
ref was independently resolved to that commit, its parent is the schema-v7 object, its
complete base-to-head diff remains exactly the authorized two paths, and the checkout
is clean. The additional retained evidence is:

- strengthened contract RED: `s99-review-remediation-contract-red.txt`, SHA-256
  `fa559492b5c4899a9d95fcf1e62b0dcd8b25245c6e71db85f9cf7eefaa8f0967`;
- focused contract/syntax/lint GREEN: `s99-review-remediation-green.txt`, SHA-256
  `7207e708b290d0b5ed2c8d820d40882e62bf521c3c3ea13282a4da21016fc3e1`;
- combined S99 contract and shared-forwarder GREEN:
  `s99-review-remediation-affected-green.txt`, SHA-256
  `08efff54f3be5754a4d91701d1d3c8c94eef6825e0a33aa05cb088a48a80143e`;
- no-echo secret scan GREEN: `s99-review-remediation-secret-scan.txt`, SHA-256
  `8fe618bca7588d980ec560877ac1b3875050c88a9807b6f0ca946c6a53ad2ad5`;
  and
- the five exact Task-6 nodes GREEN against the corrected commit:
  `task6-companion-parity-remediation-green.txt`, SHA-256
  `805bfda7963db0912948be3ed0a0271e9643b96f33215d2fa725eb559b301ffb`.

Install a documentation-source/direct-child schema-v8 transition before changing any
NT-V3 pin. Schema v8 recursively preserves schema v7, replaces the operational
`companion_authority` with the corrected commit/tree above, and binds both the original
and review-remediation evidence sets. The workflow, marker, manifest, and tests may use
the corrected object only after that lock-only child is committed and independently
recomputed. This is an additive successor, not a rewrite or retry of schema v7.

## Authorized hosted accounting dependency amendment (schema v9)

Two successive draft-PR runs exposed two hosted-only root failures after all local
gates and both sequential reviews were GREEN. On initial head
`ac3ee9c4de6a47d4540d5711beed65551a70d8fc`, draft-PR run `45237614464`,
classifier job `137913415021`, GitHub runner image
`ubuntu-26.04` used its mutable default `python3` for the accounting AST classifier and
recomputed bytes different from the Python-3.12 authority. The retained sanitized
failure is `initial-pr-checks-failure-sanitized.txt`, SHA-256
`08ef8e15453b631020591686f7304412d718db30aa148bcbb1fa069658cc5ca2`.
The plan already declares Python 3.12, so the minimal correction installed
`actions/setup-python@v5` with exact version `3.12` before classifier checkout and
execution. Its RED/GREEN evidence is:

- `classifier-python312-red.txt`, SHA-256
  `2053ae08f9f2b522c5d5411dbe369a6fd6b792f4347ea69c1617d1d8ff75e0c1`;
- `classifier-python312-green.txt`, SHA-256
  `089b72988f9477a0ad50d29bb33d26eaef0def365a81b4c3d96f5197393024a9`;
- `classifier-python312-governance-green.txt`, SHA-256
  `d1ef95177841e8a4713ee411e6457300560aa6eddb22babcdabb7fd2ad27fda8`;
- `classifier-python312-static-green.txt`, SHA-256
  `d45872a19f6ccf747f0ad1da554fd6924f3951d2c5e80b3d205091a988bb6704`;
  and
- `classifier-python312-inline-postcommit-green.txt`, SHA-256
  `d77780f6c8488a4280f365c0b29e2b9a7ffe04254dd4b91de63814fc97b332b5`.

That additive correction is exact commit
`60234010c58412d6820bdb97a082f17d79a60aec`, tree
`adb663f00fe9e7d9b8c09dfc1cc8c0ee3933cdf7`. On its draft-PR run
`45238992163`, the classifier, lint, and migration checks passed. The accounting check
then failed during collection in job `137918502650`: importing the selected
`tests/accounting/test_binance_income_identity_evidence.py` transitively imports
`nui.sdk.client`, whose existing direct import of `psycopg2` was unavailable in the
static job. The retained sanitized evidence is
`initial-pr-accounting-dependency-failure-sanitized.txt`, SHA-256
`397f1461c83a4e88f3d8e5142bd44403fa906c67b32706cde67ae124e7109e56`.

The user authorized the hosted accounting dependency amendment. Install a
documentation-source/direct-child schema-v9 transition before modifying the dependency
step, marker, or governance test. Schema v9 recursively preserves schema v8 and adds an
exact `hosted_qualification_amendment` object binding the two failed heads/runs, every
evidence digest above, the accounting-only job/step boundary, and these dependency sets:

- static migration: `pytest==9.0.2`, `PyYAML==6.0.3` only; and
- static accounting: `pytest==9.0.2`, `PyYAML==6.0.3`, and
  `psycopg2-binary==2.9.13` only.

The schema-v9 object is exactly this JSON value; arrays are sorted as shown and no field
may be omitted or added:

~~~json
{
  "accounting_direct_dependencies": [
    "PyYAML==6.0.3",
    "psycopg2-binary==2.9.13",
    "pytest==9.0.2"
  ],
  "accounting_failure": {
    "evidence_sha256": "sha256:397f1461c83a4e88f3d8e5142bd44403fa906c67b32706cde67ae124e7109e56",
    "head_commit": "60234010c58412d6820bdb97a082f17d79a60aec",
    "head_tree": "adb663f00fe9e7d9b8c09dfc1cc8c0ee3933cdf7",
    "job_id": 137918502650,
    "run_id": 45238992163
  },
  "accounting_install_scope": {
    "job": "accounting-contract",
    "step": "Install baseline v2 binary-only test dependencies"
  },
  "classifier_correction": {
    "commit": "60234010c58412d6820bdb97a082f17d79a60aec",
    "tree": "adb663f00fe9e7d9b8c09dfc1cc8c0ee3933cdf7"
  },
  "classifier_failure": {
    "evidence_sha256": "sha256:08ef8e15453b631020591686f7304412d718db30aa148bcbb1fa069658cc5ca2",
    "head_commit": "ac3ee9c4de6a47d4540d5711beed65551a70d8fc",
    "head_tree": "795299581770b597e7c6ebc76fe5fe78263a8463",
    "job_id": 137913415021,
    "run_id": 45237614464
  },
  "evidence": {
    "classifier-python312-governance-green.txt": "sha256:d1ef95177841e8a4713ee411e6457300560aa6eddb22babcdabb7fd2ad27fda8",
    "classifier-python312-green.txt": "sha256:089b72988f9477a0ad50d29bb33d26eaef0def365a81b4c3d96f5197393024a9",
    "classifier-python312-inline-postcommit-green.txt": "sha256:d77780f6c8488a4280f365c0b29e2b9a7ffe04254dd4b91de63814fc97b332b5",
    "classifier-python312-red.txt": "sha256:2053ae08f9f2b522c5d5411dbe369a6fd6b792f4347ea69c1617d1d8ff75e0c1",
    "classifier-python312-static-green.txt": "sha256:d45872a19f6ccf747f0ad1da554fd6924f3951d2c5e80b3d205091a988bb6704",
    "initial-pr-accounting-dependency-failure-sanitized.txt": "sha256:397f1461c83a4e88f3d8e5142bd44403fa906c67b32706cde67ae124e7109e56",
    "initial-pr-checks-failure-sanitized.txt": "sha256:08ef8e15453b631020591686f7304412d718db30aa148bcbb1fa069658cc5ca2"
  },
  "evidence_run_id": "20261123T053022Z-fbc45ab2e81c",
  "implementation_paths": [
    ".github/workflows/ci.yml",
    "docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json",
    "tests/test_subaccount_baseline_v2_governance.py"
  ],
  "migration_direct_dependencies": [
    "PyYAML==6.0.3",
    "pytest==9.0.2"
  ],
  "prohibited_actions": [
    "accounting_compatibility_mode",
    "build",
    "container",
    "core_wheel_mode",
    "deployment",
    "image",
    "release",
    "runtime",
    "strategy_execution",
    "trading",
    "venue_access",
    "wheel"
  ],
  "psycopg2_lock_provenance": {
    "blob": "fef742f26c4fc66eebb05eec17173e6ddf259440",
    "path": "runner/requirements-runtime.lock",
    "requirement": "psycopg2-binary==2.9.13",
    "sha256": "sha256:751f20946565aadb3d7e5d309b26545f2a7f9c54cb6704b78ccd11d7c4c0790f",
    "wheel_sha256": [
      "sha256:3dc3372b3731b3ef23407fe06b94f640ef87a2bda242fa386033d5589c87514a",
      "sha256:e3861eba31f8ea8663fd876166b032fd89179e42aa63764d6feb281f13f9eb60"
    ]
  },
  "pull_request": {
    "base_commit": "82c903c940788573a5a4fbfd79d31b1a532bffe2",
    "base_ref": "main",
    "head_ref": "codex/subaccount-baseline-v2",
    "number": 150,
    "repository": "neelmusic11/Nautilus_Trader_V3",
    "url": "https://github.com/neelmusic11/Nautilus_Trader_V3/pull/150"
  },
  "runtime_authority": false,
  "wheel_hash_enforcement": "provenance_only"
}
~~~

`psycopg2-binary==2.9.13` is already pinned in the unchanged
`runner/requirements-runtime.lock` blob
`fef742f26c4fc66eebb05eec17173e6ddf259440`, full-file SHA-256
`751f20946565aadb3d7e5d309b26545f2a7f9c54cb6704b78ccd11d7c4c0790f`.
Schema v9 binds its exact requirement line and the two wheel SHA-256 values shown in the
object. They are provenance-only in this amendment: the CI command enforces the exact
version and binary-only resolution, while governance verifies the unchanged lock blob,
file digest, requirement line, and stored hashes. This does not authorize
`--require-hashes`, extracting or installing the runtime lock, or adding a requirements
file. Artifact-level hash enforcement requires a separate authority amendment.

Keep `--only-binary=:all:`, exact pins, and `pip check`; do not upgrade pip or add
another direct dependency. The migration job remains byte-for-byte unchanged. The
accounting test command and node selection remain byte-for-byte unchanged. Do not stub,
skip, lazy-load, or edit production imports to bypass collection. The schema-v9
remediation commit changes exactly `.github/workflows/ci.yml`,
`tests/test_subaccount_baseline_v2_governance.py`, and the existing authority-bound
marker. This three-path restriction does not consume or replace the still-unused,
one-time Task-8 `PROJECT_STARTUP_RECORD.md` metadata checkpoint. Runtime, strategy,
venue, build, image, container, wheel, release, deployment, and trading authority remain
false.

The `hosted_qualification_amendment` object is the immutable post-freeze Task-8 cause
contract. It does not modify, extend, reopen, or re-freeze the original failure manifest,
and Tasks 1–7 are not rerun. Its failed predicates and RED evidence are the two hosted
failure objects above; its affected path is the accounting static dependency install;
its allowed remediation paths are the exact three `implementation_paths`; its resolution
is the Python-3.12 classifier correction plus the accounting-only direct dependency; and
its required GREEN state is the four governance-required checks passing on the amended
head. The later metadata checkpoint records those immutable hosted results but does not
become part of this cause contract.

Schema v9's predecessor is exactly schema v8: authority source
`268123b7e0169c9c417cc740e663f1743a53a831`, tree
`86fb03669ef33817b5deca0fbe58bf4d0e38bcb3`; transition commit
`1962fde07299a826d2cd69a8fab8d06ae7f72617`; lock blob
`ac38976027c264d0fb2fcd72511786fa7c2d9e90`; lock SHA-256
`88d77123e0d2deb0442b593cf10648fb534e0ed34a70805238db26eb2afbefa3`.
Its exact five-field `predecessor` value is:

~~~json
{
  "authority_lock_blob": "ac38976027c264d0fb2fcd72511786fa7c2d9e90",
  "authority_lock_sha256": "sha256:88d77123e0d2deb0442b593cf10648fb534e0ed34a70805238db26eb2afbefa3",
  "authority_lock_transition_commit": "1962fde07299a826d2cd69a8fab8d06ae7f72617",
  "authority_source": {
    "commit": "268123b7e0169c9c417cc740e663f1743a53a831",
    "tree": "86fb03669ef33817b5deca0fbe58bf4d0e38bcb3"
  },
  "schema_version": 8
}
~~~

The schema-v9 lock has exactly these top-level keys: `authority_source`,
`companion_authority`, `companion_remediation_authority`,
`companion_validation_evidence`, `deployed_anchor`, `documents`,
`final_changed_paths`, `final_changed_paths_sha256`, `github_main`,
`github_repository`, `hosted_qualification_amendment`, `lineage`, `predecessor`,
`runtime_authority`, and `schema_version`. Relative to schema v8, only
`authority_source`, `documents`, `predecessor`, `schema_version`, and the newly added
`hosted_qualification_amendment` may differ; every other top-level value is
byte-semantically equal.
The schema-v9 documentation-source commit is a direct child of
`60234010c58412d6820bdb97a082f17d79a60aec`, changes only the canonical plan and
amendment design, and is followed by a direct-child lock-only commit.

The implementation refreshes marker schema 3 without changing its schema or historical
predecessor projection. Its immutable starting object is the schema-3 marker last
changed by commit `805bcdcc68dbb8bb03edc1af7210a893f433f3eb`, blob
`495b655ba725c612421b1c0937e19091fbeb8cc1`, byte SHA-256
`5f085da2665ad7ac4a165d03332a80bfed7997844e4a2ac16f1b754403f3934d`.
It preserves the exact v2 marker predecessor, repository,
lineage, deployed anchor, final-path digest, companion authority, current accounting
inventory, canonical encoding, and `runtime_authority: false`; it replaces only
`canonical_plan`, `amendment_design`, `authority_source`, `authority_lock_sha256`, and
`authority_lock_transition_commit` with schema-v9 identities. Governance recursively
validates schemas v1 through v9 and rejects hosted-amendment, runtime-lock provenance,
marker, dependency-set, or transition drift. The marker contains no self-referential
commit or digest.

## Canonical Recovery Authority

### Status and rationale

This is the single authoritative document for the new subaccount development lineage.
It governs recovery from the last merged GitHub baseline to the exact deployed source
revision, qualification of that revision, and later reconstruction of architecture
authority on clean history. It does not redesign the approved subaccount product
architecture.

The repository has three distinct states, recorded exactly under **Verified starting
facts** below: merged `main`, the deployed-source anchor 220 commits ahead, and a
superseded architecture lineage another 56 commits ahead. Neither starting from `main`
alone nor merging the old architecture branch preserves both deployed provenance and a
reviewable authority boundary. Treating them as interchangeable would erase provenance
and create an implicit stacked change.

This document does not authorize deployment, process/container restart, venue access,
account mutation, trading, image or wheel build, release execution, migration edits,
PLAN-T00 implementation, marking a PR ready, or merging a PR. Each requires its own
explicit authorization and passing gates.

### Settled decisions

1. The replacement lineage is `codex/subaccount-baseline-v2`, created from exact
   GitHub `main` and advanced by fast-forward only to deployed revision
   `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6`.
2. All 220 intervening commits remain intact. They are not rebased, squashed,
   cherry-picked, amended, or reconstructed.
3. `codex/subaccount-architecture-audit`, its commits, and closed draft PR #149 remain
   preserved forensic evidence; they are not current authority and are never rewritten
   or deleted by this plan.
4. The 56 post-deployment commits are excluded from baseline v2. They may be read for
   explicitly identified forensic comparison but may not enter this lineage by merge,
   cherry-pick, patch application, or copied implementation without separate review.
5. Baseline defects are corrected only by small additive commits after a complete
   failure/scope inventory is reproduced and frozen on the exact v2 baseline. No test,
   validator, invariant, or stop condition may be weakened.
6. Qualification never changes the running system. The source branch is provenance for
   the deployed revision, not authority to redeploy it.
7. Architecture authority is reconstructed only after this baseline is accepted and
   merged. PLAN-T00 may start only after that separate authority is revalidated and
   merged with new commit, tree, document, audit, and reciprocal-contract hashes.

### Serial recovery architecture

```mermaid
flowchart LR
    MAIN["Merged GitHub main\n82c903c"] -->|"preserved fast-forward history"| DEPLOYED["Baseline v2\n4c4a7fd"]
    DEPLOYED -->|"additive qualification fixes"| BASEPR["Baseline reconciliation PR"]
    BASEPR -->|"separate merge authorization"| AUTH["Fresh architecture-authority branch"]
    AUTH -->|"new hashes + reciprocal audit"| AUTHPR["Architecture authority PR"]
    AUTHPR -->|"merge required"| T00["Fresh PLAN-T00 branch"]
    OLD["Old branch / PR #149"] -. "forensic evidence only" .-> AUTH
```

- **Phase A — baseline reconciliation:** inventory provenance, image labels/digests,
  recovered paths and immutable migrations, repository-local and cross-repository
  assumptions, reproduced static CI failures, storage, secrets, and scope. Freeze the
  content-addressed failure manifest before correction. Review evidence separates
  recovered history `82c903c..4c4a7fd` from corrections `4c4a7fd..baseline-tip`.
- **Phase B — architecture-authority reconstruction:** after Phase A merges, start a
  fresh non-stacked branch from the resulting `main`; compare preserved forensic
  evidence explicitly, retain settled product decisions, update provenance, recompute
  every authority and reciprocal-contract hash, rerun the whole-system audit, obtain
  independent architecture/specification review, and merge through its own PR.
- **Phase C — PLAN-T00:** only after Phase B merges, create a fresh Task-0 branch from
  the exact merged authority. PLAN-T00 retains its hard gate, GENESIS, evidence,
  receipt, state-machine, and Phase A/B requirements.

### Qualification invariants

- Provenance binds full commit/tree IDs, merge-base and ahead/behind counts, the old
  preserved tip/tree, image IDs/digests and revision labels, collection commands, and
  redacted evidence hashes. Image labels are supporting evidence, never proof that an
  entire running filesystem equals a Git tree; unresolved drift is recorded.
- Evidence uses a `0700` root and `0600` files. Acceptance requires redaction, no-echo
  secret scanning, and independent SHA-256 verification. Commands that can expose
  credentials capture stdout/stderr without shell tracing and sanitize/scan before any
  terminal emission; raw remote URLs, GitHub response bodies, environment values, and
  subprocess exceptions are never streamed. A detected secret is quarantined and
  blocks progress.
- Each correction requires a reproduced RED/static predicate, the smallest demonstrated
  change, and focused GREEN evidence using repository code and existing dependencies.
  The frozen manifest cannot be narrowed and every entry needs an evidence-backed final
  disposition.
- Required `Nautilus_Strategies` checks use a declared exact revision and CI-provisioned
  checkout or a separately approved content-addressed fixture. Operator-specific paths,
  silent skips, and moving refs are prohibited.
- Accepted validation is limited to provenance/history/scope checks, focused and
  affected static tests, Bash syntax, in-memory Python syntax, cache-disabled Ruff and
  pytest, secret/diff/immutable-source checks, independent reviews, and draft-PR CI.
  A clean CI runner is the portability authority; hosted differences are fixed through
  secure provisioning, never bypassed.
- No live/demo venue, runtime, build, release, image, wheel, container, strategy, or
  accounting-mode command may run. Trading, order, position, lifecycle, accounting,
  capital, settlement, reconciliation, drawdown, and recovery behavior remain unchanged.
- Before storage-bearing work, measure each affected filesystem and conservatively
  estimate peak growth. Less than 10 GiB projected free or unknown large-operation peak
  stops work. No automatic cleanup, pruning, cache deletion, broad recursive deletion,
  or residual removal is permitted.
- Before merge, rollback is branch abandonment. After a future merge, rollback is an
  additive revert of corrective commits; recovered deployed history is never rewritten.
- The present GitHub repository cannot prove branch-protection/ruleset enforcement for
  the private-repository plan and permits merge, rebase, and squash. Checks are therefore
  `governance-required`, not server-required. Draft-PR qualification may proceed, but
  merge and the first-main-push static route remain disabled pending a separate amendment.

**No-loop retry rule:** never retry an unchanged failed command. Preserve its command,
status, redacted output, and evidence digest; retry only after recording the material
input or state change that could alter the outcome. Repeated unchanged failure is a
blocker, not a repair loop.

### Whole-recovery exit criteria

The recovery is complete only after baseline provenance and corrections are independently
reviewed; every frozen-manifest entry is resolved; governance-required CI passes without bypasses;
no prohibited runtime/build/trading/migration action occurred; the baseline PR is merged
through separately authorized normal review; a fresh architecture-authority PR is
revalidated and merged; and PLAN-T00 starts from that resulting exact merged authority.
Until then, PLAN-T00 and all later migration tasks remain disabled.

## Chunk 1: Qualification, Corrections, and Draft-PR Gate

### Verified starting facts

- GitHub `main`: commit `82c903c940788573a5a4fbfd79d31b1a532bffe2`, tree `ef639624f19466d796faf17327d0e8162ef1d032`.
- Deployed source anchor: commit `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6`, tree `8e30117f9974fb59b35c587cd131dcca64252c17`, 220 commits ahead of `main`.
- Canonical recovery origin commit: `146c6c048b7421b447c8a4334f07460983d8c467`, parent `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6`, tree `1e4cea6d087fb89910e0dcc45e0aa96ea9e7607b`; its design content is consolidated into this canonical document.
- Governance amendment design: `docs/superpowers/specs/2026-11-23-subaccount-baseline-v2-governance-amendment-design.md`; its reviewed bytes and this plan's reviewed bytes are bound by the Task-1 authority lock rather than by a self-referential commit literal in either document.
- Superseded authority: commit `964fa955bed25995c0f820ac4dfae73fdf0ad632`, tree `b9a3bafc1aa16366ebd92eb94c277a83984343b2`; draft PR #149 is closed and its branch is preserved.
- Current v2 branch: `codex/subaccount-baseline-v2`; it has no remote branch or PR at plan-writing time.
- Existing pull-request CI invokes `scripts/test-accounting-release.sh phase1` and `phase2`; those modes build Docker images and run containers after their static sections. They are prohibited for this baseline qualification.
- GitHub enforcement capability at plan amendment time is `ENFORCEMENT_UNAVAILABLE`: protection/ruleset API access returned HTTP 403 for this private-repository plan, while merge, rebase, and squash methods are enabled. This observation must be revalidated without exposing response bodies.
- Initial evidence found `neelmusic11/Nautilus_Strategies` private and both expected
  companion refs absent. The authorized resolution pushed only
  `refs/heads/codex/task47-entry-intent-settlement` without force at exact commit/tree
  `1f40e1b779cff9789bec382081040adf329f483e` /
  `100ac0143a533046fe49ecb6199ce525006684c6`; GitHub Actions secret metadata confirms
  the exact read-secret name `NAUTILUS_STRATEGIES_READ_TOKEN`. No credential value was
  inspected.

### Locked file map

**Create:**

- `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_AUTHORITY_LOCK.json` — exact reviewed design/plan Git blobs, authority-source tuple, baseline tuples, and post-deployed qualification changed-path contract.
- `tests/test_subaccount_baseline_v2_governance.py` — exact lineage, manifest, CI no-build route, and exit-readiness contracts.
- `docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md` — sanitized provenance, evidence hashes, Git/PR state, and exact recovery boundary.
- `docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json` — frozen failure inventory and per-entry disposition.
- `docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt` — frozen explicit allowlist of accounting release-lane tests proven not to invoke a release mode.
- `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json` — versioned authority marker; every predecessor remains immutable in Git, and its addition on `main` remains blocked until the separately authorized merge amendment exists.
- `docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md` — implementation and stop-gate checklist.
- `docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md` — risk, prohibitions, rollback, and residual blockers.

**Authority inputs:** every earlier version remains immutable in its bound Git object.
The v5 amendment changes only the same already-listed authority-document and lock paths
before Task 6; subsequent bytes are bound by the schema-v5 source/transition chain:

- `docs/superpowers/specs/2026-11-23-subaccount-baseline-v2-governance-amendment-design.md`
- `docs/superpowers/plans/2026-11-22-subaccount-baseline-v2-qualification.md`
- `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_AUTHORITY_LOCK.json`

**Modify only after a matching frozen manifest entry exists:**

- `.github/workflows/ci.yml` — preserve the existing job/check names, use a static-only exact baseline-v2 PR route with a secure pytest base directory, and fail closed for any candidate first-main-push event.
- `tests/test_s1_strategy_plugin_layout.py` — classify the existing Spot accounting coordinator as a platform service.
- `tests/test_b3_s2_build_anywhere.py` — assert the current hash-locked local-core install contract semantically rather than requiring the stale one-command spelling.
- `README.md` — link every non-exempt committed Markdown document, including this canonical baseline-v2 document.
- `tests/accounting/test_release_lane.py` — remove workstation paths only after the companion-repository gate supplies an exact remote revision and CI checkout path.
- `tests/test_nt004_no_v1_imports.py` — remove fallback companion discovery and require
  the exact clean companion checkout only after the same companion-repository gate.
- The new startup records — transition entries and record checkpoints only with evidence hashes.

**Never modify in this plan:** `docker-compose.yml`, runtime Python/JavaScript, Dockerfiles, shell release/build logic, migrations, strategy code, venue code, accounting logic, trading logic, or the preserved old authority branch.

### Task 1: Establish the restrictive evidence run and revalidate the hard gate

**Files:**

- Create: `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_AUTHORITY_LOCK.json`
- Create: `docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md`
- Create: `docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md`
- Create: `docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md`
- Local evidence only: a unique `0700` directory outside the tracked tree; every evidence file is `0600`

- [ ] **Step 1: Recheck the exact local/live Git tuple, authority inputs, and GitHub enforcement state**

Run:

~~~bash
git status --porcelain=v1
git rev-parse HEAD HEAD^{tree} origin/main origin/main^{tree} \
  docs/superpowers/specs/2026-11-23-subaccount-baseline-v2-governance-amendment-design.md \
  docs/superpowers/plans/2026-11-22-subaccount-baseline-v2-qualification.md
git merge-base --is-ancestor origin/main 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6
git rev-list --left-right --count origin/main...4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6
git merge-base --is-ancestor 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6 HEAD
git merge-base --is-ancestor 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6 codex/subaccount-architecture-audit
~~~

Do not trust the local remote-tracking ref alone. Before any mutation, run one
standard-library capture-first probe that invokes `git remote get-url --all <validated
remote-name>`, `git ls-remote --heads origin refs/heads/main
refs/heads/codex/subaccount-baseline-v2 refs/heads/codex/subaccount-architecture-audit`,
`gh repo view`, the branch-protection endpoint, and the repository-rulesets endpoint.
It captures stdout/stderr with tracing disabled and never prints raw command arguments,
URLs, response bodies, environment values, or exceptions. For remotes it emits only
remote name, transport, host, and SHA-256 of a path after stripping user information,
password, query, and fragment. For `ls-remote` it parses only full object IDs and exact
ref names. For GitHub it emits only repository/default-branch identity, merge-method
booleans, HTTP status, and a normalized capability enum. Any parse error prints only a
safe command ID plus `BLOCKED` and exits nonzero.

Expected: status is empty; the two reviewed authority documents exist at `HEAD`;
deployed anchor versus local and live GitHub `main` is `0 220`; live `main` is exactly
`82c903c940788573a5a4fbfd79d31b1a532bffe2`; every ancestor check exits 0; no live v2
branch or v2 PR exists unless it is an exact safe resume; and current enforcement is
recorded as `ENFORCEMENT_UNAVAILABLE` when protection/ruleset access remains HTTP 403.
Any local/live base drift, unexpected v2 branch/PR, authority-input mismatch, or unsafe
capture stops without edits.

- [ ] **Step 2: Resolve and measure every affected filesystem before evidence creation**

Resolve the worktree, Git common directory, current user's home (the parent of the
secure pytest root), Docker root, and—after authorization—the companion checkout
parent. Reject an empty, relative, or nonexistent resolved target. Run `df` against
every unique resolved filesystem, not just the worktree:

~~~bash
set -euo pipefail
WORKTREE="$(git rev-parse --show-toplevel)"
GIT_COMMON="$(git rev-parse --path-format=absolute --git-common-dir)"
USER_HOME="$(python3 -c 'from pathlib import Path; print(Path.home().resolve())')"
DOCKER_ROOT="$(docker info --format '{{.DockerRootDir}}')"
for target in "$WORKTREE" "$GIT_COMMON" "$USER_HOME" "$DOCKER_ROOT"; do
  [[ "$target" = /* && -e "$target" ]]
done
printf '%s\0' "$WORKTREE" "$GIT_COMMON" "$USER_HOME" "$DOCKER_ROOT" \
  | sort -zu \
  | xargs -0 df -B1 --output=source,fstype,size,used,avail,pcent,target
git count-objects -vH
docker system df --format '{{json .}}'
~~~

Before **each** later storage-bearing operation—creating the authority lock, creating evidence, creating the secure pytest root, installing binary-only CI dependencies, creating an authorized companion checkout, committing, and pushing—repeat `df` for every affected unique filesystem, inventory retained Git/Docker/evidence objects, and write a conservative peak-growth estimate. Before companion checkout creation, include its resolved parent. Expected: every affected filesystem retains at least 10 GiB after the peak estimate. Docker growth projection is exactly zero because this plan performs no build, pull, run, or container operation. All Docker commands in this plan are read-only inventory commands. Unknown peak or less than 10 GiB stops without cleanup.

- [ ] **Step 3: Create and externally anchor the reviewed authority lock**

Set `authority_source.commit` to the clean current `HEAD` proven by Steps 1–2 and
`authority_source.tree` to its tree. Create canonical UTF-8 JSON with sorted keys,
two-space indentation, one trailing newline, and exactly these top-level fields:
`schema_version`, `lineage`, `runtime_authority`, `github_main`, `deployed_anchor`,
`authority_source`, `documents`, `final_changed_paths`, and
`final_changed_paths_sha256`. `schema_version` is `1`, `lineage` is
`codex/subaccount-baseline-v2`, and `runtime_authority` is `false`. The two baseline
objects contain their exact commit/tree tuples. `documents` contains exactly the
amendment design and this canonical plan, sorted by path, each with path,
`sha256:<hex>`, and Git blob ID recomputed from `authority_source.commit`. The final
path array is the exact Task-7 post-deployed qualification set, sorted and unique; its
comparison base is the locked deployed anchor, not GitHub `main`, and its digest is SHA-256 over
canonical compact JSON of that array with the `sha256:` prefix.

Independently recompute every field, then commit only the lock:

~~~bash
git add docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_AUTHORITY_LOCK.json
git diff --cached --check
git commit -m "docs(governance): lock baseline v2 qualification authority"
~~~

The lock-introducing commit must have exactly one parent and that parent must be the
locked authority-source commit. Resolve the external anchor deterministically from the
current qualification head: enumerate the ancestry path from the authority source,
select commits where the lock path is absent from the sole parent and present in the
commit, and require exactly one candidate. Require its parent to equal the authority
source and its lock blob to equal the current lock blob. Zero/multiple candidates, a
merge introduction, a non-direct parent, or byte drift stops. Record the unique commit
and exact lock-byte SHA-256 in later startup evidence; never add the introducing commit
to the lock itself.

- [ ] **Step 3A: Install the authorized pre-freeze v2 authority transition**

This step applies only to the authorized amendment recorded above. Preserve the exact v1
lock through its introducing commit, blob, and byte SHA-256. Commit the amended design
and plan together without the governance test or any corrective file. That documentation
commit is the v2 `authority_source`; record its full commit and tree. Before the commit,
require that its parent is the startup-record commit, that the current lock bytes still
equal v1, and that the only tracked changes are the two authority documents.

In the direct child, replace only the lock with canonical schema-v2 JSON. Its top-level
fields are exactly `schema_version`, `lineage`, `runtime_authority`, `predecessor`,
`github_main`, `deployed_anchor`, `authority_source`, `documents`,
`final_changed_paths`, and `final_changed_paths_sha256`. `predecessor` contains exactly
the v1 schema version, v1 authority-source commit/tree, v1 lock-introducing commit, v1
lock blob, and prefixed v1 byte SHA-256. The v2 authority-source tuple names the preceding
documentation commit. Recompute both document blobs and SHA-256 values from that commit.
The sorted final path array is the Task-7 set plus
`tests/test_nt004_no_v1_imports.py`; recompute its canonical compact-JSON digest.

The lock-transition commit must have one parent equal to the v2 authority source and
change only `BASELINE_V2_AUTHORITY_LOCK.json`. In the parent, the lock blob must equal
the bound v1 blob; in the child, it must equal current v2 bytes. Governance tests must
prove the original v1 direct-child introduction independently and identify exactly one
v2 direct-child transition satisfying those predicates. A merge, extra path, different
parent, predecessor drift, multiple candidate, or byte mismatch stops.

- [ ] **Step 3B: Install the pre-classifier schema-v3 clarification**

Preserve the exact v2 authority source, transition commit, lock blob, and byte SHA-256
recorded above. Commit only the clarified design and plan; that commit becomes the v3
authority source and must still contain the exact v2 lock bytes. Its direct child changes
only the lock path to canonical schema-v3 JSON. The v3 predecessor object contains the
exact v2 schema version, v2 authority-source commit/tree, v2 transition commit, v2 lock
blob, and prefixed byte SHA-256. The v3 lock binds the new document hashes/blobs and the
same 16-path contract.

Governance tests load and validate v1, v2, and v3 recursively. They prove the v1 path
introduction and exactly one direct-child transition for each successor; every
transition's parent must equal its authority source and change only the lock path. Do not
resume classifier or manifest work between the documentation and lock commits.

- [ ] **Step 3C: Install the classifier-expectation schema-v4 correction**

Preserve v3 by its exact authority source, transition commit, lock blob, and byte
SHA-256 recorded above. Commit only this factual plan/design correction, then install a
direct-child lock-only schema-v4 successor. Its predecessor object binds the exact v3
schema version, authority source, transition commit, lock blob, and prefixed byte digest;
its documents bind the new source commit; its 16-path contract is unchanged. Extend the
recursive governance proof through v4 before resuming classifier implementation.

- [ ] **Step 3D: Install the authorized repository/companion schema-v5 transition**

Preserve schema v4 at transition commit
`149f2e94fba4800372bff74ab68bc1466aaa60ee`, authority source
`38949b5333b2d250f41e877ac4d834e14cfe8fc2`, lock blob
`830ebb614fd7f8b3baaaf5ed413489d8f0242bcd`, and byte SHA-256
`939a42fff5876f996fc9d544c7a3a3912b13d47828a62beb1b0c58d3801db0ca`.
Commit only this plan and its governance-amendment design; that commit is the v5
authority source and still contains exact v4 lock bytes. Its direct child changes only
`BASELINE_V2_AUTHORITY_LOCK.json` to canonical schema-v5 JSON.

Schema v5 has exactly `schema_version`, `lineage`, `runtime_authority`, `predecessor`,
`github_repository`, `github_main`, `deployed_anchor`, `authority_source`, `documents`,
`companion_authority`, `final_changed_paths`, and `final_changed_paths_sha256`.
`github_repository` is `neelmusic11/Nautilus_Trader_V3`. `predecessor` recursively
binds the v4 tuple above. `companion_authority` contains exactly repository
`neelmusic11/Nautilus_Strategies`, remote ref
`refs/heads/codex/task47-entry-intent-settlement`, commit
`1f40e1b779cff9789bec382081040adf329f483e`, tree
`100ac0143a533046fe49ecb6199ce525006684c6`, and read-secret name
`NAUTILUS_STRATEGIES_READ_TOKEN`. The secret value is never authority. The documents
bind the v5 source commit and the 16-path contract/digest is unchanged.

The v5 transition has exactly one parent equal to its authority source and changes only
the lock path. Governance recursively verifies v1 through v5 and requires exactly one
direct-child transition for each successor. Do not write Task-6 RED tests until the v5
lock transition is committed and independently recomputed.

- [ ] **Step 4: Create the evidence and secure pytest directories without exposing a broad target**

Choose one unique UTC run ID. Resolve the absolute Git common directory first:

~~~bash
git rev-parse --path-format=absolute --git-common-dir
~~~

Create only `<git-common-dir>/baseline-v2-evidence/<run-id>` and
`$HOME/.cache/ntv3-baseline-pytest/<run-id>` with mode `0700`. Export the latter as
`NTV3_BASELINE_SECURE_PYTEST_ROOT`. Before every local pytest invocation, create a fresh
child with `mktemp -d -p "$NTV3_BASELINE_SECURE_PYTEST_ROOT" '<command-id>.XXXXXXXX'`,
verify that child is an absolute current-user-owned non-symlink mode-`0700` directory,
and pass it explicitly as `--basetemp`. Never pass the retained parent itself, reuse a
child, or rely on export alone; pytest may clear an existing basetemp. Verify both
retained root paths are absolute, owned by the current effective user, non-symlinks, and
mode `0700`. Do not use `rm`, `git clean`, pruning, or cache deletion. Create
evidence files via `apply_patch` only after tool output is redacted; set each accepted
evidence file to `0600`. Both retained directories are residuals and must be reported;
this plan never deletes them automatically.

Create one local mode-`0600` allocator beneath the evidence root, hash and scan it, and
export its absolute path as `NTV3_BASELINE_PYTEST_ALLOCATOR`. Its sole function,
`allocate_ntv3_basetemp <label>`, accepts only `[a-z0-9-]+`, revalidates the retained root,
uses `mktemp -d -p` to create a never-reused labelled child, verifies absolute path,
containment, ownership, non-symlink status, and mode `0700`, and prints only that path.
It never deletes or reuses a directory. Every later local pytest block must source this
allocator, call it once per pytest process, and pass the returned child explicitly to
`--basetemp`. The CI jobs use their separately specified run/attempt-scoped allocator and
never depend on this local file.

- [ ] **Step 5: Capture and bind Git/GitHub/storage evidence**

Capture exact outputs and exit statuses from:

~~~bash
git status --short --branch
git worktree list --porcelain
git rev-parse codex/subaccount-architecture-audit codex/subaccount-architecture-audit^{tree}
git merge-base origin/main 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6
git diff --name-status origin/main..4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6
git ls-tree -r --full-tree 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6 -- \
  alembic/versions nautilus_core/schema/sql MIGRATION/schema_audit
git ls-remote --heads origin main codex/subaccount-baseline-v2 codex/subaccount-architecture-audit
gh repo view --json nameWithOwner,defaultBranchRef,isFork,parent,url
gh pr list --state all --head codex/subaccount-baseline-v2 --json number,state,isDraft,headRefOid,baseRefName,url
gh pr view 149 --json number,state,isDraft,headRefName,headRefOid,baseRefName,url
docker image ls --no-trunc --digests --format '{{json .}}'
~~~

Every command in this step that can expose configuration, URLs, API response bodies,
labels, environment-derived values, or raw exception text must run through the Step-1
capture-first boundary. Reuse its sanitized remote summary; `git remote -v` is
prohibited. Both success and failure captures are scanned before any content is emitted.

For each locally present Docker image ID returned by the inventory, run read-only `docker image inspect <exact-image-id>` and retain only its immutable ID, repository digests, created timestamp, and source/revision labels after redaction. Do not inspect container environments, pull images, or infer equivalence. Record the image-label boundary explicitly: labels are provenance evidence only; any label/source drift that cannot be tied to `4c4a7fd` remains unresolved and is not treated as source truth.

Redact credential-bearing URLs if any. Before the manifest exists, invoke the Task-7 named-pattern scanner with the explicit absolute evidence root and explicit candidate paths; do not ask it to discover inputs from a manifest or Git diff. It may print only a safe pattern ID and path, never a matching line or value. Its pre-manifest candidate set is every regular file beneath `<git-common-dir>/baseline-v2-evidence/<run-id>` plus each explicit startup file that exists. Quarantine and stop on any result. Store each accepted object under the unique `0700` evidence root with mode `0600`; hash it with SHA-256 and independently recompute and compare the digest. The startup record binds the old branch tip/tree, exact merge-base object, recovered-range changed-path inventory digest, immutable-migration inventory digest, Docker image IDs/digests/source-label evidence digest, and any unresolved image-label drift.

- [ ] **Step 6: Write the startup records**

`PROJECT_STARTUP_RECORD.md` must state:

~~~markdown
- gate_mode: hard-gate
- project_type: existing critical trading-system baseline recovery
- risk_level: critical
- current_task: baseline-v2 qualification only; PLAN-T00 disabled
- implementation_allowed: repository-local static corrections only
- runtime_allowed: no
- build_container_wheel_release_allowed: no
- exact_main_commit/tree: ...
- exact_deployed_anchor_commit/tree: ...
- exact_canonical_recovery_origin/current_commits: ...
- exact_authority_source_commit/tree: ...
- authority_lock_v1_introducing_commit/blob/sha256: ...
- authority_lock_v2_transition_commit/blob/sha256: ...
- amendment_design_path/sha256/blob: ...
- canonical_plan_path/sha256/blob: ...
- final_changed_paths_sha256: ...
- exact_old_branch_tip/tree: ...
- exact_main_to_deployed_merge_base: ...
- recovered_range_changed_paths_sha256: ...
- immutable_migration_inventory_sha256: ...
- docker_image_provenance_sha256: ...
- image_label_boundary_or_unresolved_drift: ...
- old_pr_149: CLOSED; branch preserved; non-authoritative
- github_enforcement: ENFORCEMENT_UNAVAILABLE or exact proven capability
- governance_required_checks_server_enforced: false unless independently proven
- allowed_merge_methods: ...
- evidence_run_id: ...
- storage_headroom_bytes: ...
- next_action: freeze FAILURE_SCOPE_MANIFEST.json before corrective edits
~~~

`RISK_SNAPSHOT.md` must include the current CI build hazard, the initial missing private
companion ref/authorization and its exact schema-v5 resolution, the no-live-runtime
boundary, rollback to branch abandonment/additive revert, and the 10 GiB stop threshold.

- [ ] **Step 7: Verify and commit startup records**

Run `git diff --check`, then run the no-echo scanner with these explicit arguments (the scanner body and named patterns are exactly the Task-7 implementation, but its candidates come only from `sys.argv` and the explicit evidence root):

~~~bash
set -euo pipefail
RUN_ID="${NTV3_BASELINE_RUN_ID:?export the Task-1 immutable run ID}"
[[ "$RUN_ID" =~ ^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}$ ]]
GIT_COMMON="$(git rev-parse --path-format=absolute --git-common-dir)"
EVIDENCE_ROOT="${GIT_COMMON}/baseline-v2-evidence/${RUN_ID}"
[[ -d "$EVIDENCE_ROOT" && ! -L "$EVIDENCE_ROOT" ]]
python3 - "$EVIDENCE_ROOT" \
  docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md \
  docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md \
  docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md <<'PY'
import re
import sys
from pathlib import Path

patterns = {
    "private_key": re.compile(
        rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----|"
        rb"-----BEGIN " rb"PGP PRIVATE KEY BLOCK-----"
    ),
    "aws_access_key": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "github_token": re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9_]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
    "gitlab_token": re.compile(rb"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    "slack_token": re.compile(rb"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
    "jwt": re.compile(rb"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    "credential_url": re.compile(
        rb"(?i)\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"
    ),
    "assigned_secret": re.compile(
        rb"(?i)\b(?:password|passwd|token|api[_-]?key|api[_-]?secret|"
        rb"secret[_-]?key|private[_-]?key|binance[_a-z-]*(?:key|secret))"
        rb"\s*[:=]\s*['\"]?[A-Za-z0-9_./+=:@-]{8,}"
    ),
    "authorization_header": re.compile(rb"(?i)\bauthorization\s*:\s*(?:bearer|basic)\s+\S+"),
    "cookie_header": re.compile(rb"(?i)\b(?:set-)?cookie\s*:\s*\S+"),
}
def main() -> None:
    evidence_root = Path(sys.argv[1]).resolve()
    if not evidence_root.is_dir() or evidence_root.is_symlink():
        raise ValueError("unsafe evidence root")
    candidates = [
        path for path in sorted(evidence_root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    ]
    candidates.extend(Path(name) for name in sys.argv[2:] if Path(name).is_file())
    blocked = False
    for path in candidates:
        payload = path.read_bytes()
        for pattern_id, pattern in patterns.items():
            if pattern.search(payload):
                print(f"secret_scan=BLOCKED path={path} pattern={pattern_id}")
                blocked = True
    if blocked:
        raise SystemExit(1)
    print("secret_scan=PASS")


try:
    main()
except SystemExit:
    raise
except Exception:
    print("secret_scan=BLOCKED command_id=startup-secret-scan")
    raise SystemExit(1) from None
PY
~~~

Independently hash and retain that scanner result. Then run this explicit expected-no-match path guard:

~~~bash
if rg -n '/home/neelesh' docs/superpowers/startup/subaccount-baseline-v2; then
  echo 'operator_path_scan=BLOCKED'
  exit 1
else
  echo 'operator_path_scan=PASS'
fi
~~~

Expected: every check exits 0. The secret scanner never echoes matching content. Commit only the three startup Markdown files:

~~~bash
git add docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md \
  docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md \
  docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md
git commit -m "docs(governance): record baseline v2 startup gate"
~~~

### Task 2: Freeze a machine-checkable failure and scope manifest

**Files:**

- Create: `docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json`
- Create: `docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt`
- Create: `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json`
- Create: `tests/test_subaccount_baseline_v2_governance.py`

- [ ] **Step 1: Write the failing governance tests first**

Create the test with these complete manifest contracts; workflow and accounting-node contracts are added in Task 3:

~~~python
import hashlib
import json
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = (
    ROOT
    / "docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json"
)
DEPLOYED = "4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6"
DEPLOYED_TREE = "8e30117f9974fb59b35c587cd131dcca64252c17"
MAIN = "82c903c940788573a5a4fbfd79d31b1a532bffe2"
MAIN_TREE = "ef639624f19466d796faf17327d0e8162ef1d032"
EXPECTED_CONTRACTS = {
    "CI-ACC-001": {
        "id": "CI-ACC-001",
        "command": "python:secure-directory-world-writable-ancestor-reproducer",
        "failed_predicate": "Hosted pytest ancestry is world-writable",
        "affected_paths": ["scripts/capture_binance_income_identity_evidence.py"],
        "allowed_paths": [
            ".github/workflows/ci.yml",
            "tests/test_subaccount_baseline_v2_governance.py",
        ],
        "initial_disposition": "CORRECT_IN_SCOPE",
    },
    "CI-MIG-001": {
        "id": "CI-MIG-001",
        "command": "pytest:tests/test_s1_strategy_plugin_layout.py::test_compose_has_no_strategy_services",
        "failed_predicate": "Spot coordinator absent from exact platform set",
        "affected_paths": ["tests/test_s1_strategy_plugin_layout.py"],
        "allowed_paths": ["tests/test_s1_strategy_plugin_layout.py"],
        "initial_disposition": "CORRECT_IN_SCOPE",
    },
    "CI-MIG-002": {
        "id": "CI-MIG-002",
        "command": "pytest:tests/test_b3_s2_build_anywhere.py::test_s2_runner_defaults_to_local_nt_core_build",
        "failed_predicate": "Stale one-command pip assertion rejects hash-locked local build",
        "affected_paths": ["tests/test_b3_s2_build_anywhere.py"],
        "allowed_paths": ["tests/test_b3_s2_build_anywhere.py"],
        "initial_disposition": "CORRECT_IN_SCOPE",
    },
    "CI-MIG-003": {
        "id": "CI-MIG-003",
        "command": "pytest:tests/test_i_installer_and_docs.py::test_every_committed_doc_referenced_in_readme",
        "failed_predicate": "Non-exempt Markdown is not linked in README",
        "affected_paths": ["README.md"],
        "allowed_paths": ["README.md"],
        "initial_disposition": "CORRECT_IN_SCOPE",
    },
    "CI-SAFE-001": {
        "id": "CI-SAFE-001",
        "command": "pytest:tests/test_subaccount_baseline_v2_governance.py::test_baseline_pr_route_is_static_and_candidate_main_push_is_blocked",
        "failed_predicate": "Baseline PR can reach build, container, wheel, or release commands or a candidate first-main push is not blocked",
        "affected_paths": [".github/workflows/ci.yml"],
        "allowed_paths": [
            ".github/workflows/ci.yml",
            "docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt",
            "docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json",
            "tests/test_subaccount_baseline_v2_governance.py",
        ],
        "initial_disposition": "CORRECT_IN_SCOPE",
    },
    "CI-XREPO-001": {
        "id": "CI-XREPO-001",
        "command": "static:release-lane-operator-specific-strategies-path",
        "failed_predicate": "Task 4.4 dereferences an operator-specific Strategies worktree",
        "affected_paths": ["tests/accounting/test_release_lane.py"],
        "allowed_paths": [
            ".github/workflows/ci.yml",
            "tests/accounting/test_release_lane.py",
        ],
        "initial_disposition": "STOP_FOR_AMENDMENT",
    },
    "CI-XREPO-002": {
        "id": "CI-XREPO-002",
        "command": "github+static:private-strategies-ref-and-ci-provisioning",
        "failed_predicate": "Task 4.7 dereferences private unpushed Strategies revisions",
        "affected_paths": [
            ".github/workflows/ci.yml",
            "tests/accounting/test_release_lane.py",
        ],
        "allowed_paths": [
            ".github/workflows/ci.yml",
            "tests/accounting/test_release_lane.py",
        ],
        "initial_disposition": "STOP_FOR_AMENDMENT",
    },
    "CI-XREPO-003": {
        "id": "CI-XREPO-003",
        "command": "static:nt004-unpinned-companion-fallback",
        "failed_predicate": "Companion NT004 scan uses an unpinned fallback without exact clean commit authority",
        "affected_paths": ["tests/test_nt004_no_v1_imports.py"],
        "allowed_paths": [
            ".github/workflows/ci.yml",
            "tests/test_nt004_no_v1_imports.py",
        ],
        "initial_disposition": "STOP_FOR_AMENDMENT",
    },
}
EXPECTED_IDS = set(EXPECTED_CONTRACTS)
FINAL_DISPOSITIONS = {"CORRECTED", "DEMONSTRABLY_IRRELEVANT"}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
TOP_LEVEL_FIELDS = {
    "schema_version",
    "frozen",
    "baseline",
    "evidence_run_id",
    "safe_nodeids_sha256",
    "ast_inventory_path",
    "ast_inventory_sha256",
    "entries",
}
ENTRY_FIELDS = {
    "id",
    "command",
    "failed_predicate",
    "affected_paths",
    "allowed_paths",
    "red_exit_status",
    "red_evidence_path",
    "red_sha256",
    "disposition",
    "resolution",
    "green_exit_status",
    "green_evidence_path",
    "green_sha256",
    "contract_sha256",
}
IMMUTABLE_FIELDS = (
    "id",
    "command",
    "failed_predicate",
    "affected_paths",
    "allowed_paths",
)


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def _manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _contract_sha(entry: dict) -> str:
    payload = {name: entry[name] for name in IMMUTABLE_FIELDS}
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def test_recovered_history_tuple_is_exact() -> None:
    assert _git("rev-parse", f"{DEPLOYED}^{{tree}}") == DEPLOYED_TREE
    assert _git("rev-parse", f"{MAIN}^{{tree}}") == MAIN_TREE
    assert _git("rev-list", "--left-right", "--count", f"{MAIN}...{DEPLOYED}") == "0\t220"


def test_failure_manifest_is_frozen_and_complete() -> None:
    manifest = _manifest()
    assert set(manifest) == TOP_LEVEL_FIELDS
    assert manifest["schema_version"] == 1
    assert manifest["frozen"] is True
    assert manifest["baseline"] == {
        "main_commit": MAIN,
        "main_tree": MAIN_TREE,
        "deployed_commit": DEPLOYED,
        "deployed_tree": DEPLOYED_TREE,
    }
    entries = manifest["entries"]
    ids = [entry["id"] for entry in entries]
    assert len(ids) == len(EXPECTED_IDS)
    assert len(ids) == len(set(ids))
    assert set(ids) == EXPECTED_IDS
    assert ids == sorted(ids)
    assert re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", manifest["evidence_run_id"])
    assert DIGEST.fullmatch(manifest["safe_nodeids_sha256"])
    assert manifest["ast_inventory_path"] == "accounting_static_ast_inventory.json"
    assert DIGEST.fullmatch(manifest["ast_inventory_sha256"])
    for entry in entries:
        assert set(entry) == ENTRY_FIELDS
        expected = EXPECTED_CONTRACTS[entry["id"]]
        for name in IMMUTABLE_FIELDS:
            assert entry[name] == expected[name]
        assert entry["affected_paths"] == sorted(set(entry["affected_paths"]))
        assert entry["allowed_paths"] == sorted(set(entry["allowed_paths"]))
        assert isinstance(entry["red_exit_status"], int)
        assert entry["red_exit_status"] != 0
        assert Path(entry["red_evidence_path"]).name == entry["red_evidence_path"]
        assert DIGEST.fullmatch(entry["red_sha256"])
        assert entry["contract_sha256"] == _contract_sha(entry)
        assert entry["disposition"] == expected["initial_disposition"]
        assert entry["resolution"] == ""
        assert entry["green_exit_status"] is None
        assert entry["green_evidence_path"] == ""
        assert entry["green_sha256"] == ""


def test_failure_manifest_is_exit_ready() -> None:
    entries = _manifest()["entries"]
    for entry in entries:
        assert entry["disposition"] in FINAL_DISPOSITIONS
        assert entry["resolution"]
        assert entry["green_exit_status"] == 0
        assert Path(entry["green_evidence_path"]).name == entry["green_evidence_path"]
        assert DIGEST.fullmatch(entry["green_sha256"])


def test_baseline_pr_route_is_static_and_candidate_main_push_is_blocked() -> None:
    import yaml

    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    jobs = workflow["jobs"]
    assert jobs["baseline-route"]["name"] == "Classify baseline v2 CI route"
    for job_name, expected_needs in {
        "lint": {"baseline-route"},
        "test": {"baseline-route", "lint"},
        "accounting-contract": {"baseline-route", "lint"},
    }.items():
        job = jobs[job_name]
        needs = job["needs"]
        assert set(needs if isinstance(needs, list) else [needs]) == expected_needs
        assert job["if"] == "${{ always() }}"
        assert job["steps"][0]["name"] == "Validate baseline route dependency"
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "BASELINE_V2_AUTHORITY_LOCK.json" in text
    assert "BASELINE_V2_MAIN_PUSH_MARKER.json" in text
    assert "codex/subaccount-baseline-v2" in text
~~~

The literal `EXPECTED_CONTRACTS` mapping above is normative. Do not generate it from the
manifest. Add authority tests in the same RED: recompute the current lock's exact document
SHA-256 values and Git blob IDs from its authority-source commit; require its final path
array and digest to equal the Task-7 literal; independently verify the v1 direct-child
path introduction and its exact bound bytes; recursively verify the v2, v3, and v4
single-parent direct-child lock transitions; require each transition to change only the
lock path; and reject zero/multiple candidates, a merge, document drift, predecessor
drift, path drift, and digest drift. A manifest
`contract_sha256` is only an additional corruption check and never substitutes for
comparison to the literal mapping.

- [ ] **Step 2: Run the focused RED**

~~~bash
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp governance-red)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -x -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_subaccount_baseline_v2_governance.py
~~~

Expected: FAIL because the manifest does not yet exist. Preserve the exact command, output, and nonzero status in restrictive evidence.

- [ ] **Step 3: Complete the pre-freeze static inventory**

Do not run a phase wrapper in execution mode. First run the repository-local migration
suite, both safe list-only accounting commands, and accounting collection. The NT004
companion node is deliberately absent here because it is `CI-XREPO-003`; the local
NT-V3 scan and positive control remain mandatory:

~~~bash
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp migration-inventory)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_a1_no_v2_paths.py tests/test_s1_strategy_plugin_layout.py \
  tests/test_b2_health_monitor.py tests/test_b3_s2_build_anywhere.py \
  tests/test_b4_docker_socket_proxy.py tests/test_portability_fresh_clone.py \
  tests/test_a6_a7_endpoints_ports.py tests/test_c_migrate_v2_data.py \
  tests/test_l_release_pipeline.py tests/test_e_ops_scripts.py \
  tests/test_h_schema_rollbacks.py tests/test_i_installer_and_docs.py \
  tests/test_nt004_no_v1_imports.py::test_nt004_no_new_v1_imports_in_ntv3 \
  tests/test_nt004_no_v1_imports.py::test_nt004_has_teeth
bash scripts/test-accounting-release.sh --list phase1
bash scripts/test-accounting-release.sh --list phase2
set -o pipefail
for file in scripts/*.sh installer/*.sh; do bash -n "$file"; done
docker compose config --quiet
docker compose -f docker-compose.yml -f docker-compose.dev.yml config --quiet
PYTEST_BASETEMP="$(allocate_ntv3_basetemp accounting-collect)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider --collect-only -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/accounting/test_release_lane.py \
  tests/accounting/test_binance_income_identity_evidence.py
~~~

Capture every result, not only the first failure. The expected repository-local
migration failures are the three listed below. Any additional failure is an unplanned
predicate and stops for plan amendment before the manifest or a corrective file is
written. The retained pre-amendment four-failure run is context evidence only; do not
retry that unchanged command.

Statically inspect every collected function in `tests/accounting/test_release_lane.py`.
Build a same-module call graph from each test through every reachable helper and inspect
every reachable AST/source segment. Treat `subprocess.run`, `subprocess.Popen`,
`subprocess.call`, `subprocess.check_call`, `subprocess.check_output`, `os.system`,
`os.spawn*`, and equivalent process launchers as unsafe unless the full literal argv is
statically resolved to an approved read-only command. The only release-script argv
forms eligible for approval are `test-accounting-release.sh --list <phase>` and
`test-accounting-release.sh --check-planned <phase>`; dynamic argv is excluded. Reject
Docker/Compose execution, wheel/image/build commands, network/venue commands,
unresolved dynamic imports, shell strings, external helper calls with unproved effects,
or any call graph whose safety cannot be proved. The sole dynamic-import exception is
the literal `_boundary_auditor` bridge to `tests/accounting/conftest.py`. It is eligible
only when both source hashes, the literal path, and the literal auditor name
(`audit_hard_do_not_create_registry` or `audit_accounting_reuse`) are bound; both
modules' full reachable graphs are traversed; and its only process records resolve to
exact read-only `git -C <repo-root> rev-parse --show-toplevel` or
`git -C <repo-root> ls-files -z`. The only approved fallback is the hash-bound
`_runtime_source_files` exception branch's bounded read-only `root.rglob("*")`; record
that branch in every affected node inventory. Reject a changed bridge, any other
fallback, unresolved symbol/value, additional import, write-capable filesystem behavior,
or any other process form. Never special case a node ID to bypass graph classification.
Require these exact semantic expectations:

- `test_hard_do_not_create_registry` has the sole bridge symbol
  `audit_hard_do_not_create_registry`;
- `test_designated_reuse_seams_remain_canonical` has the sole bridge symbol
  `audit_accounting_reuse`; and
- `test_phase3_hard_do_not_create_registry` has no bridge edge and is eligible only
  when its complete reachable same-module graph has no process launcher, dynamic
  execution/import, or write-capable filesystem call.

Any missing, added, or changed bridge edge blocks the node. This is an exact graph
contract, not a blanket node-ID allowlist.

Explicitly exclude `test_ntcore_wheel_builder_isolates_parallel_exports` and the
currently known phase execution-mode call sites near lines 1637, 1660, 2005, 2035,
2079, 2115, 2142, 2182, 2800, 2830, 2855, 2882, 2908, 2934, and 2960. Explicitly
include—only after transitive classifier approval—the existing source/schema selections
`test_hard_do_not_create_registry`, `test_phase3_hard_do_not_create_registry`, and
`test_designated_reuse_seams_remain_canonical`, because the original baseline
source/schema workflow step will be disabled on this route. Store the sorted call-graph
inventory, per-node disposition, classifier version, and classifier hash as the
mode-`0600` evidence object `accounting_static_ast_inventory.json` beneath the run root.
Write only the sorted, unique, fully qualified proven-safe node IDs to
`ACCOUNTING_STATIC_NODEIDS.txt`; manually compare it with `--collect-only` output before
acceptance.

Define the inventory serializer once as a deterministic standard-library function in the
governance test: sorted object keys, sorted node records by fully qualified node ID,
sorted per-node path/call/process arrays, compact separators, UTF-8, and exactly one
trailing newline. Write those exact bytes to the local mode-`0600`
`accounting_static_ast_inventory.json` evidence object and bind their digest in the
manifest. A separate test must recompute the same canonical bytes entirely in memory
from checked-out source and compare the digest to the manifest. CI never opens or
expects the local evidence path; its classifier and static accounting job each perform
the deterministic in-memory recomputation. The local verifier separately proves the
retained evidence object's path, mode, bytes, and digest.

Run only that candidate safe set plus the evidence module, never the complete release-lane file:

~~~bash
set -euo pipefail
SECURE_PYTEST_ROOT="${NTV3_BASELINE_SECURE_PYTEST_ROOT:?export the Task-1 secure pytest root}"
[[ "$SECURE_PYTEST_ROOT" = /* && -d "$SECURE_PYTEST_ROOT" && ! -L "$SECURE_PYTEST_ROOT" ]]
[[ "$(stat -c '%u:%a' "$SECURE_PYTEST_ROOT")" = "$(id -u):700" ]]
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp accounting-safe-set)"
mapfile -t safe_nodeids < \
  docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider \
  --basetemp "$PYTEST_BASETEMP" -q \
  "${safe_nodeids[@]}" \
  tests/accounting/test_binance_income_identity_evidence.py
~~~

- [ ] **Step 4: Reproduce all eight exact-baseline predicates before freezing**

Run the three focused migration failures individually. Reproduce `CI-SAFE-001` with the focused governance RED. Reproduce `CI-ACC-001` on the exact baseline without creating a path: call `_open_secure_directory(Path('/tmp/ntv3-baseline-v2-must-not-exist'), create=True, ...)` with the exception unhandled, require a nonzero status caused by `unsafe directory component`, and separately prove the candidate leaf still does not exist. This is new exact-baseline evidence; PR #149 is context only and is not accepted as the reproducer.

~~~bash
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp ci-safe-red)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_subaccount_baseline_v2_governance.py::test_baseline_pr_route_is_static_and_candidate_main_push_is_blocked
PYTEST_BASETEMP="$(allocate_ntv3_basetemp ci-mig-001-red)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_s1_strategy_plugin_layout.py::test_compose_has_no_strategy_services
PYTEST_BASETEMP="$(allocate_ntv3_basetemp ci-mig-002-red)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_b3_s2_build_anywhere.py::test_s2_runner_defaults_to_local_nt_core_build
PYTEST_BASETEMP="$(allocate_ntv3_basetemp ci-mig-003-red)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_i_installer_and_docs.py::test_every_committed_doc_referenced_in_readme
RUN_ID="${NTV3_BASELINE_RUN_ID:?export the Task-1 immutable run ID}"
[[ "$RUN_ID" =~ ^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}$ ]]
UNSAFE_CANDIDATE="/tmp/ntv3-baseline-v2-${RUN_ID}-must-not-exist"
export UNSAFE_CANDIDATE
test ! -e "$UNSAFE_CANDIDATE"
python3 - <<'PY'
import os
from pathlib import Path
from scripts.capture_binance_income_identity_evidence import _open_secure_directory

_open_secure_directory(
    Path(os.environ["UNSAFE_CANDIDATE"]),
    label="baseline v2 unsafe ancestor reproducer",
    leaf_mode=0o700,
    create=True,
)
PY
test ! -e "$UNSAFE_CANDIDATE"
~~~

Expected: each pytest command and the Python unsafe-ancestor command exits nonzero for its named predicate; both `test ! -e` guards exit zero. If the candidate leaf already exists, stop without deleting it and select a new unique leaf name before the reproducer is recorded.

Reproduce the three cross-repository failures with deterministic static/remote
predicates, not with tests that may pass merely because an operator's local worktree
happens to exist. First capture:

The commands below define the exact argv/predicates, but their stdout/stderr must not
stream. Execute them through the Task-1 capture-first sanitizer, emit only the safe
repository identity, ref/object identity, HTTP status, predicate ID, and exit status,
and suppress raw response bodies, URLs, command arguments, environment values, and
exceptions.

~~~bash
gh repo view neelmusic11/Nautilus_Strategies \
  --json nameWithOwner,visibility,defaultBranchRef,url
GH_PROMPT_DISABLED=1 gh api \
  repos/neelmusic11/Nautilus_Strategies/git/ref/heads/codex/binance-accounting-phase4-integration
GH_PROMPT_DISABLED=1 gh api \
  repos/neelmusic11/Nautilus_Strategies/git/ref/heads/codex/task47-entry-intent-settlement
python3 - <<'PY'
from pathlib import Path

source = Path("tests/accounting/test_release_lane.py").read_text(encoding="utf-8")
for forbidden in ("/home/neelesh", ".config/superpowers/worktrees"):
    assert forbidden not in source, f"operator-specific path remains: {forbidden}"
PY
python3 - <<'PY'
from pathlib import Path

workflow = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
assert "repository: neelmusic11/Nautilus_Strategies" in workflow
assert "STRATEGIES_COMMIT" in workflow
PY
python3 - <<'PY'
from pathlib import Path

source = Path("tests/test_nt004_no_v1_imports.py").read_text(encoding="utf-8")
assert 'Path("/home/neelesh/Nautilus_Strategies/strategies")' not in source
assert 'REPO_ROOT.parent / "Nautilus_Strategies" / "strategies"' not in source
assert "STRATEGIES_REPO" in source
assert "STRATEGIES_COMMIT" in source
PY
~~~

Expected: `gh repo view` exits zero first, independently proving authenticated
repository visibility. Each exact-ref API command then exits nonzero with a not-found
classification; if repository visibility itself fails, stop for missing authority rather
than misclassifying it as a missing ref. Run all three Python predicates independently
even after the ref probes: the release-lane developer-path predicate fails, the workflow
provisioning predicate fails, and the NT004 predicate fails because fallback discovery
remains and exact commit binding is absent. Retain separate command/output/status
evidence for repository authorization, each missing ref, and every static predicate;
bind their packet digests to the three cross-repository entries. Never use one failure
to short-circuit another and never retry unchanged input.

- [ ] **Step 5: Write and freeze the manifest**

Use schema version 1 with the exact baseline tuple and these eight entries:

| ID | Predicate | Initial disposition | Allowed paths |
|---|---|---|---|
| `CI-SAFE-001` | Baseline PR can reach build/container/wheel/release commands or a candidate first-main push is not blocked | `CORRECT_IN_SCOPE` | `.github/workflows/ci.yml`, `tests/test_subaccount_baseline_v2_governance.py`, `docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt`, `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json` |
| `CI-MIG-001` | Spot coordinator absent from exact platform set | `CORRECT_IN_SCOPE` | `tests/test_s1_strategy_plugin_layout.py` |
| `CI-MIG-002` | Stale one-command pip assertion rejects hash-locked local build | `CORRECT_IN_SCOPE` | `tests/test_b3_s2_build_anywhere.py` |
| `CI-MIG-003` | Non-exempt Markdown is not linked in README | `CORRECT_IN_SCOPE` | `README.md` |
| `CI-ACC-001` | Hosted pytest ancestry is world-writable | `CORRECT_IN_SCOPE` | `.github/workflows/ci.yml`, `tests/test_subaccount_baseline_v2_governance.py` |
| `CI-XREPO-001` | Task 4.4 dereferences an operator-specific Strategies worktree | `STOP_FOR_AMENDMENT` | `tests/accounting/test_release_lane.py`, `.github/workflows/ci.yml` |
| `CI-XREPO-002` | Task 4.7 dereferences private unpushed Strategies revisions | `STOP_FOR_AMENDMENT` | `tests/accounting/test_release_lane.py`, `.github/workflows/ci.yml` |
| `CI-XREPO-003` | Companion NT004 scan uses an unpinned fallback without exact clean commit authority | `STOP_FOR_AMENDMENT` | `tests/test_nt004_no_v1_imports.py`, `.github/workflows/ci.yml` |

The manifest top level contains exactly `schema_version`, `frozen`, `baseline`,
`evidence_run_id`, `safe_nodeids_sha256`, `ast_inventory_path`,
`ast_inventory_sha256`, and `entries`. `ast_inventory_path` is exactly the basename
`accounting_static_ast_inventory.json`.
Each entry contains exactly `id`, exact `command`, `failed_predicate`,
`affected_paths`, `allowed_paths`, nonzero `red_exit_status`, basename-only
`red_evidence_path`, exact `red_sha256`, `disposition`, initial resolution/GREEN
fields, and `contract_sha256`. The contract digest is SHA-256 over canonical sorted
compact JSON containing only `id`, `command`, `failed_predicate`, `affected_paths`,
and `allowed_paths`. It prevents later scope narrowing. IDs and path arrays are sorted
and unique; IDs are exactly the eight above; every immutable value and initial
disposition equals the literal `EXPECTED_CONTRACTS` mapping; `resolution` and both
GREEN path/digest fields are empty strings and `green_exit_status` is null; all digests match
`sha256:[0-9a-f]{64}`. Bind the safe-node file and call-graph inventory digests at the
top level. The manifest, safe-node allowlist, and their evidence are frozen before any
corrective source, test, or workflow edit.

Create `BASELINE_V2_MAIN_PUSH_MARKER.json` at the same boundary as canonical sorted,
two-space-indented JSON with one trailing newline and exactly these fields:
`schema_version` (`2`), `lineage`, `runtime_authority` (`false`), exact deployed-anchor
commit/tree, authority-source commit/tree, authority-lock-transition commit,
authority-lock byte SHA-256, amendment-design path/SHA-256/blob, canonical-plan
path/SHA-256/blob, and final-changed-path SHA-256. Every nonliteral value is copied from
or recomputed against the anchored authority lock; no historical `design_commit` field
is permitted.

This immutable marker is not deployment, merge, or PLAN-T00 authority. In the current
plan any `main` push that adds, modifies, deletes, renames, or copies the marker is a
blocked candidate event. A later merge amendment may enable exactly one marker-adding
push only after it supplies the separately content-addressed merge-authorization record
defined by the amendment design.

- [ ] **Step 6: Independently verify evidence objects and commit the frozen boundary**

Run a local standard-library verifier that loads the manifest, resolves each basename beneath `<git-common-dir>/baseline-v2-evidence/<run-id>`, rejects traversal, verifies the root is mode `0700`, verifies every evidence object is a regular mode-`0600` file, recomputes each SHA-256, and compares it to `red_sha256`. The verifier prints only entry IDs and PASS/BLOCKED, never evidence content. Hash and retain the verifier's own output.

~~~bash
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp manifest-freeze-green)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_subaccount_baseline_v2_governance.py::test_recovered_history_tuple_is_exact \
  tests/test_subaccount_baseline_v2_governance.py::test_failure_manifest_is_frozen_and_complete
git add tests/test_subaccount_baseline_v2_governance.py \
  docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json \
  docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt \
  docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json
git commit -m "test(governance): freeze baseline v2 failure scope"
~~~

Expected: selected tests pass. `test_failure_manifest_is_exit_ready` remains RED while
any cross-repository entry is `STOP_FOR_AMENDMENT`.

- [ ] **Step 7: Anchor immutable manifest fields to the introducing Git object**

Record the full SHA of the commit just created. Before any correction, add
`MANIFEST_INTRODUCING_COMMIT = "<full-sha>"` to the governance test. Load the original
manifest and marker with `git show <full-sha>:<path>`. Split the proof into two tests:

1. the introducing-state test compares every entry to the literal
   `EXPECTED_CONTRACTS`, including exact order, command, predicate, affected paths,
   allowed paths, initial disposition, empty resolution/GREEN path/digest fields, and
   null GREEN status; and
2. the current-state test permits changes only to `disposition`, `resolution`,
   `green_exit_status`, `green_evidence_path`, and `green_sha256`, while requiring
   canonical equality with the introducing object for every other logical field.

Both tests recompute rather than trust `contract_sha256`. They also protect
`schema_version`, `frozen`, the complete baseline tuple, `evidence_run_id`, safe-node
digest, AST/call-graph inventory path and digest, entry order, RED statuses/paths/digests,
and contract digests. Recompute the current safe-node file digest and require it to equal
the anchored manifest value, recompute the canonical AST inventory entirely in memory
from checked-out source and require its digest to match the anchor, and require the marker
bytes to match the introducing commit exactly. These tests never open the retained local
AST evidence object; the independent local verifier alone checks that object's contained
path, mode, bytes, and digest. Rerun the authority-lock/document/locked-path tests at the
same boundary. These Git objects—not self-hashes stored beside mutable data—are the
external anchors.

Run the new test RED before inserting the full SHA, then GREEN afterward, and commit only the test:

~~~bash
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp manifest-anchor-green)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_subaccount_baseline_v2_governance.py::test_manifest_contract_matches_introducing_commit
git add tests/test_subaccount_baseline_v2_governance.py
git commit -m "test(governance): anchor frozen baseline scope"
~~~

All later manifest transitions may change only the five explicitly named mutable fields.
The introducing-state normative test, current-state immutable-projection test, and
evidence/file digest checks must pass before and after every transition.

## Chunk 2: Fail-Closed Static CI Route

### Task 3: Route the exact baseline PR through static-only CI and block candidate main pushes

**Files:**

- Modify: `.github/workflows/ci.yml`
- Modify: `tests/test_subaccount_baseline_v2_governance.py`
- Modify: `docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json`
- Preserve byte-for-byte: `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json`

- [ ] **Step 1: Keep the existing check names, classify one static event, and fail closed**

Retain all three existing check names. Add one independent `baseline-route` job named
`Classify baseline v2 CI route`. Before checkout, it runs a standard-library/free-space
preflight against `$HOME`, `$RUNNER_TEMP`, and the workspace parent with a conservative
2 GiB full-history-checkout peak and a 10 GiB projected-free floor. Only then does
checkout run with `fetch-depth: 0`. Its fail-closed classifier step has `id: classify`,
and the job exposes `static_route: ${{ steps.classify.outputs.static_route }}`. The
classifier has three internal outcomes: `static`, `ordinary`, and `blocked`. It writes
`true` only for `static`, `false` only for `ordinary`, and exits nonzero without a route
output for `blocked`.

The sole `static` event is an internal pull request to `main` for which all of these are
proven: base SHA equals the authority lock's exact GitHub-main commit; head ref is
`codex/subaccount-baseline-v2`; head repository is this repository; base is an ancestor
of head and their merge base is exactly the locked base; deployed anchor,
authority-source commit, and uniquely derived current lock-transition commit are ancestors of
head; lock, design, plan, marker, manifest immutable projection, safe-node allowlist,
and deterministic in-memory AST inventory recomputation match their anchors; and `deployed-anchor...head` equals the lock's
exact post-deployed qualification changed-path set with no prohibited runtime, migration, Dockerfile, compose,
release-script, strategy, venue, or trading path.

Another PR head or a non-`main` push is `ordinary` only when it is conclusively not a
baseline candidate. A later ancestry-preserving `main` push is `ordinary` only when the
marker already exists with anchored bytes in both endpoints, the push does not touch it,
and no baseline-candidate predicate is present. Every `main` push that adds, changes,
deletes, renames, or copies the marker is `blocked`; the current plan has no
merge-authorization record and therefore no static first-main-push route. Reserved-head forks, base drift, missing/shallow history,
missing/all-zero endpoints, authority/document/manifest/marker/path mismatch, direct or
octopus merge candidates, and classifier errors are also `blocked`. A future merge
amendment must add the exact reviewed PR-head/tree plus authoritative PR/review/check
binding defined by the amendment design before this classifier may enable such a route.

GitHub treats a job skipped because a dependency failed as a successful required-check
status, so consumers must not rely on implicit `needs` skipping. Make `lint` depend on
`baseline-route`; make `test` and `accounting-contract` depend on both `baseline-route`
and `lint`; and put `if: ${{ always() }}` at job level on all three. The first step in
each consumer is a no-checkout dependency gate named exactly
`Validate baseline route dependency`. `lint` exits nonzero unless
`baseline-route.result == 'success'` and the output is exactly `true` or `false`.
`test` and `accounting-contract` require those predicates plus
`lint.result == 'success'`. No checkout, installation, upload, test, or heavy step may
precede the gate. Every later step must conjunct the relevant successful dependency
result with its exact static or ordinary route condition. Set this job environment in
all three consumers from the immutable output:

~~~yaml
env:
  NTV3_BASELINE_STATIC_ROUTE: ${{ needs.baseline-route.outputs.static_route }}
~~~

Do not use `GITHUB_ENV` to transfer the route decision across jobs; it is job-local. In
each consumer, put a static-route headroom preflight **after the dependency gate and
before checkout**, covering that job's own `$HOME`, `$RUNNER_TEMP`, and workspace
filesystem with a conservative 2 GiB checkout-plus-step peak and the 10 GiB
projected-free floor. Exact conditions are:

- lint static:
  `${{ needs.baseline-route.result == 'success' && needs.baseline-route.outputs.static_route == 'true' }}`;
- lint ordinary:
  `${{ needs.baseline-route.result == 'success' && needs.baseline-route.outputs.static_route == 'false' }}`;
- test/accounting static:
  `${{ needs.baseline-route.result == 'success' && needs.lint.result == 'success' && needs.baseline-route.outputs.static_route == 'true' }}`; and
- test/accounting ordinary:
  `${{ needs.baseline-route.result == 'success' && needs.lint.result == 'success' && needs.baseline-route.outputs.static_route == 'false' }}`.

In `lint`, put the lint-ordinary condition on only `shellcheck (advisory)` so its
`apt-get` storage/network mutation is unreachable on the baseline route; `bash -n every
shell script` and `docker compose config validation` remain the static lint contract.
In `test`, put the test-ordinary condition on the existing `Install pytest` and
`Run static-only migration tests` steps. In `accounting-contract`, put the
test/accounting-ordinary condition on the existing general dependency, Playwright,
source/schema reuse, phase1, and phase2 steps. The abbreviated expression below is
prohibited because it does not prove dependency success:

~~~yaml
if: ${{ env.NTV3_BASELINE_STATIC_ROUTE != 'true' }} # PROHIBITED
~~~

Jobs do not share checkout history. The static accounting step runs governance tests
that resolve the locked main/deployed and introducing commits and use `git show`, so its
checkout must be full history. Put the test/accounting-ordinary condition on the existing
accounting checkout without changing its command. Add a separate
`Checkout baseline v2 full history` step after the dependency gate and static headroom
preflight with the test/accounting-static condition, `actions/checkout@v4`, and
`fetch-depth: 0`. The accounting storage preflight must conservatively include that full
checkout peak. No static accounting test may run after a depth-1 checkout.

Preserve every existing non-baseline command byte-for-byte. Actions jobs do not share
Python environments. The `test` job installs exactly this binary-only pair:

~~~yaml
      - name: Install baseline v2 binary-only test dependencies
        if: ${{ needs.baseline-route.result == 'success' && needs.lint.result == 'success' && needs.baseline-route.outputs.static_route == 'true' }}
        run: |
          python3 -m pip install --only-binary=:all: \
            pytest==9.0.2 PyYAML==6.0.3
          python3 -m pip check
~~~

The `accounting-contract` job installs exactly the same pair plus the schema-v9
accounting-only collection dependency:

~~~yaml
      - name: Install baseline v2 binary-only test dependencies
        if: ${{ needs.baseline-route.result == 'success' && needs.lint.result == 'success' && needs.baseline-route.outputs.static_route == 'true' }}
        run: |
          python3 -m pip install --only-binary=:all: \
            pytest==9.0.2 PyYAML==6.0.3 psycopg2-binary==2.9.13
          python3 -m pip check
~~~

Do not upgrade pip, install `pytest-timeout`, install
`nui/manager/requirements.txt`, or name any other direct dependency on this route.
`psycopg2-binary` must be absent from the migration job and present exactly once in the
accounting job at `2.9.13`. Transitive dependencies must also resolve as binaries or
installation fails. Record the resolved package set after `pip check`.

In both `test` and `accounting-contract`, independently add the exact secure-root step
shown below after that job's static checkout/dependency installation and before its sole
static pytest process. It creates a fresh child and exports the child—not the retained
parent—as `PYTEST_BASETEMP`. Jobs do not share the directory. Never reuse or delete the
child:

~~~yaml
      - name: Prepare baseline v2 secure pytest root
        if: ${{ needs.baseline-route.result == 'success' && needs.lint.result == 'success' && needs.baseline-route.outputs.static_route == 'true' }}
        shell: bash
        run: |
          set -euo pipefail
          secure_root="${HOME}/.cache/ntv3-baseline-pytest/${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
          install -d -m 0700 "$secure_root"
          [[ "$secure_root" = /* && -d "$secure_root" && ! -L "$secure_root" ]]
          [[ "$(stat -c '%u:%a' "$secure_root")" = "$(id -u):700" ]]
          pytest_child="$(mktemp -d -p "$secure_root" 'pytest.XXXXXXXX')"
          [[ "$pytest_child" = "$secure_root"/* && -d "$pytest_child" && ! -L "$pytest_child" ]]
          [[ "$(stat -c '%u:%a' "$pytest_child")" = "$(id -u):700" ]]
          printf 'PYTEST_BASETEMP=%s\n' "$pytest_child" >> "$GITHUB_ENV"
~~~

In `test`, add a `Baseline v2 static migration contract` step with the exact existing
migration file list, but invoke it as:

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider \
  --basetemp "$PYTEST_BASETEMP" -q \
  tests/test_a1_no_v2_paths.py \
  tests/test_s1_strategy_plugin_layout.py \
  tests/test_b2_health_monitor.py \
  tests/test_b3_s2_build_anywhere.py \
  tests/test_b4_docker_socket_proxy.py \
  tests/test_portability_fresh_clone.py \
  tests/test_a6_a7_endpoints_ports.py \
  tests/test_c_migrate_v2_data.py \
  tests/test_l_release_pipeline.py \
  tests/test_e_ops_scripts.py \
  tests/test_h_schema_rollbacks.py \
  tests/test_i_installer_and_docs.py \
  tests/test_nt004_no_v1_imports.py::test_nt004_no_new_v1_imports_in_ntv3 \
  tests/test_nt004_no_v1_imports.py::test_nt004_has_teeth
~~~

In `accounting-contract`, add the static test step after its independent secure-root
step:

~~~yaml
      - name: Baseline v2 static accounting contract
        if: ${{ needs.baseline-route.result == 'success' && needs.lint.result == 'success' && needs.baseline-route.outputs.static_route == 'true' }}
        shell: bash
        run: |
          set -euo pipefail
          mapfile -t safe_nodeids < \
            docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt
          PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider \
            --basetemp "$PYTEST_BASETEMP" -q \
            "${safe_nodeids[@]}" \
            tests/accounting/test_binance_income_identity_evidence.py \
            tests/test_subaccount_baseline_v2_governance.py
~~~

Never pass the whole `tests/accounting/test_release_lane.py` path to pytest. Do not
install Playwright on the static route. Preserve `always()` for heavy-route artifact
retention with this exact condition so classifier/dependency failure cannot run it:

~~~yaml
if: ${{ always() && needs.baseline-route.result == 'success' && needs.lint.result == 'success' && needs.baseline-route.outputs.static_route == 'false' }}
~~~

The source/schema reuse step is excluded on the one proven baseline PR event because its
current command lacks cache and secure-temp controls. Its three selected node IDs are
required in the safe-node allowlist and run inside the guarded static step. Both original
migration steps and accounting heavy steps remain unchanged for conclusively ordinary
events. Candidate baseline or marker-changing `main` events block rather than selecting
either route.

Extend the governance tests to parse the singleton classifier and all three consuming jobs
by exact name. Assert job-level `always()`, the first-step no-checkout dependency gates,
gate-before-preflight-before-checkout ordering, exact output/dependency/environment
wiring, the baseline-route exclusion of advisory `apt-get`, all inverse/static
conditions, artifact `always()` conjunction, the exact two-package migration install,
the exact three-package accounting install, no pip upgrade/no manager requirements,
per-filesystem storage predicates, run-specific secure temp/cache flags, and absence of
prohibited commands. Require both static pytest commands
to use `python3`, `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`, and `--basetemp`;
no baseline-routed step may use bare `pip`, bare `pytest`, or `python`.

For `accounting-contract`, assert exactly one static checkout named
`Checkout baseline v2 full history`, exact `actions/checkout@v4`, `fetch-depth: 0`, the
full dependency/static condition, and ordering after the dependency/storage gates and
before every install/test step. Assert the existing checkout has only the ordinary
condition and no static test can follow a shallow checkout.

Assert that both the classifier and the governance test recompute the canonical AST
inventory from checked-out source and compare its digest to the manifest without reading
the local evidence root. Feed reordered source records and altered call/process edges to
the pure serializer/classifier fixtures and require canonical equality for reordering
and blocking digest differences for semantic changes.

Exercise the classifier as a pure three-outcome function: return static only for the
exact internal PR bound to the locked base, authority, artifacts, and path set; return
ordinary only for conclusively unrelated events; and block every candidate first-main
push plus reserved-head forks, base drift, missing authority ancestry, rewritten or
missing endpoints, marker modification/deletion/addition, path-set mismatch,
shallow/missing history, malformed/unknown marker fields, altered marker bytes, and
classifier errors. Simulate a failed classifier and missing output and prove all three
consumer jobs still start their dependency gate under job-level `always()` and then fail
under their existing check names; skipped-success is not an accepted state. Assert the
safe-node file is sorted and unique; every node exists;
`test_ntcore_wheel_builder_isolates_parallel_exports` and every phase execution node are
absent; the three source/schema nodes are present; and the AST/process classifier rejects
every build/wheel/container/runtime entry point plus every unprovable dynamic process
invocation.

- [ ] **Step 2: Run the no-build route contract**

~~~bash
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp no-build-route-green)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_subaccount_baseline_v2_governance.py::test_baseline_pr_route_is_static_and_candidate_main_push_is_blocked
~~~

Expected: PASS.

- [ ] **Step 3: Verify workflow syntax without executing it**

~~~bash
python3 - <<'PY'
from pathlib import Path
import yaml
data = yaml.safe_load(Path('.github/workflows/ci.yml').read_text())
assert isinstance(data, dict)
assert 'jobs' in data
assert 'accounting-contract' in data['jobs']
print('workflow_yaml=PASS')
PY
~~~

Expected: `workflow_yaml=PASS`. Do not run Docker, Actions locally, Playwright, npm, or either accounting release mode.

- [ ] **Step 4: Transition `CI-SAFE-001` and commit**

Set only its mutable fields to `CORRECTED`, bind the focused GREEN and static-classifier evidence, leave its immutable projection unchanged, and rerun the introducing-commit anchor test.

~~~bash
git add .github/workflows/ci.yml tests/test_subaccount_baseline_v2_governance.py \
  docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json
git commit -m "ci(governance): add static baseline qualification route"
~~~

## Chunk 3: Repository Corrections and Companion Authority Gate

### Task 4: Correct the three repository-local migration-suite contracts

**Files:**

- Modify: `tests/test_s1_strategy_plugin_layout.py`
- Modify: `tests/test_b3_s2_build_anywhere.py`
- Modify: `README.md`
- Modify: `docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json`

- [ ] **Step 1: Correct the exact platform-service set**

Add only beside `accounting-coordinator`:

~~~python
        "spot-accounting-coordinator",  # Spot pool observer; platform service
~~~

This is an exact enumeration update, not a wildcard or relaxed classifier.

- [ ] **Step 2: Run focused GREEN**

~~~bash
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp ci-mig-001-green)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_s1_strategy_plugin_layout.py::test_compose_has_no_strategy_services
~~~

Expected: PASS.

- [ ] **Step 3: Replace the stale Dockerfile spelling assertion**

Replace only the obsolete assertion in `test_s2_runner_defaults_to_local_nt_core_build`:

~~~python
    local_stage = df.split("FROM nt-core-base AS nt-core-local", 1)[1].split(
        "FROM nt-core-base AS nt-core-release-wheel", 1
    )[0]
    assert "requirements-ntcore-build.lock" in local_stage
    assert "python -m pip install --no-cache-dir --require-hashes" in local_stage
    assert "python -m pip install --no-cache-dir --no-deps --no-build-isolation" in local_stage
    assert "/build/nautilus_core" in local_stage
    assert "python -m pip install --no-cache-dir --only-binary=:all: --require-hashes" in local_stage
    assert "requirements-runtime.lock" in local_stage
~~~

Do not edit `runner/Dockerfile` and do not execute a build.

- [ ] **Step 4: Run focused GREEN**

~~~bash
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp ci-mig-002-green)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_b3_s2_build_anywhere.py::test_s2_runner_defaults_to_local_nt_core_build
~~~

Expected: PASS.

- [ ] **Step 5: Add explicit README links**

Extend the documentation table with direct links for every filename reported by the focused RED, including the accounting design/phase plans, four accounting runbooks, existing startup handoff, and this canonical baseline-v2 document. Do not exempt active documents or weaken `test_every_committed_doc_referenced_in_readme`.

- [ ] **Step 6: Run focused and full static migration GREEN**

~~~bash
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp ci-mig-003-green)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_i_installer_and_docs.py::test_every_committed_doc_referenced_in_readme
PYTEST_BASETEMP="$(allocate_ntv3_basetemp migration-suite-green)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_a1_no_v2_paths.py \
  tests/test_s1_strategy_plugin_layout.py \
  tests/test_b2_health_monitor.py \
  tests/test_b3_s2_build_anywhere.py \
  tests/test_b4_docker_socket_proxy.py \
  tests/test_portability_fresh_clone.py \
  tests/test_a6_a7_endpoints_ports.py \
  tests/test_c_migrate_v2_data.py \
  tests/test_l_release_pipeline.py \
  tests/test_e_ops_scripts.py \
  tests/test_h_schema_rollbacks.py \
  tests/test_i_installer_and_docs.py \
  tests/test_nt004_no_v1_imports.py::test_nt004_no_new_v1_imports_in_ntv3 \
  tests/test_nt004_no_v1_imports.py::test_nt004_has_teeth
~~~

Expected: PASS except existing environment-dependent skips. `docker compose config` may run; no build, pull, start, stop, or removal may occur.

- [ ] **Step 7: Transition and commit the three matching manifest entries**

Set `CI-MIG-001`, `CI-MIG-002`, and `CI-MIG-003` to `CORRECTED` with GREEN evidence digests.

~~~bash
git add tests/test_s1_strategy_plugin_layout.py \
  tests/test_b3_s2_build_anywhere.py README.md \
  docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json
git commit -m "test(portability): align deployed baseline contracts"
~~~

### Task 5: Prove secure hosted-test-root provisioning

**Files:**

- Modify if needed: `.github/workflows/ci.yml`
- Modify: `tests/test_subaccount_baseline_v2_governance.py`
- Modify: `docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json`

- [ ] **Step 1: Revalidate the retained Task-1 secure pytest root**

Resolve `NTV3_BASELINE_SECURE_PYTEST_ROOT`, rerun the Task-1 multi-filesystem
storage gate with a conservative pytest peak, and verify the root is the absolute,
non-symlink, current-user-owned mode-`0700` directory created in Task 1. Never replace
it with `/tmp`, a world-writable ancestor, or a newly chosen unrecorded path.

- [ ] **Step 2: Run the full evidence-path suite**

~~~bash
set -euo pipefail
SECURE_PYTEST_ROOT="${NTV3_BASELINE_SECURE_PYTEST_ROOT:?export the Task-1 secure pytest root}"
[[ "$SECURE_PYTEST_ROOT" = /* && -d "$SECURE_PYTEST_ROOT" && ! -L "$SECURE_PYTEST_ROOT" ]]
[[ "$(stat -c '%u:%a' "$SECURE_PYTEST_ROOT")" = "$(id -u):700" ]]
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp evidence-path-green)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider \
  --basetemp "$PYTEST_BASETEMP" -q \
  tests/accounting/test_binance_income_identity_evidence.py
~~~

Expected: PASS. The production validator remains unchanged. If a failure remains, preserve it and change only the hosted-path provisioning cause.

- [ ] **Step 3: Verify permissions and transition the manifest**

Use `stat` to prove current-user ownership and mode `0700`. Set `CI-ACC-001` to `CORRECTED`, binding local GREEN and workflow-diff evidence hashes.

- [ ] **Step 4: Commit**

~~~bash
git add .github/workflows/ci.yml tests/test_subaccount_baseline_v2_governance.py \
  docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json
git commit -m "ci(security): provision private accounting test paths"
~~~

### Task 6: Stop at the private companion-repository authority gate

**Files:**

- Potentially modify after authorization: `.github/workflows/ci.yml`
- Potentially modify after authorization: `tests/accounting/test_release_lane.py`
- Potentially modify after authorization: `tests/test_nt004_no_v1_imports.py`
- Modify after resolution: the failure manifest

- [ ] **Step 1: Recheck remote availability without mutation or raw output**

Reuse the Task-1 capture-first probe with a fixed command allowlist. It invokes the
equivalents of repository metadata lookup, exact-ref `ls-remote` for
`codex/binance-accounting-phase4-integration` and
`codex/task47-entry-intent-settlement`, and all-state PR metadata lookup for
`neelmusic11/Nautilus_Strategies`. It captures both streams with tracing disabled,
sanitizes before emission, and emits only normalized repository identity/visibility,
default-branch name, exact ref/object IDs, PR number/state/head object/base name, HTTP
status, and exit status. It must not print raw URLs, response bodies, argv, environment
values, stderr, or exceptions. A sanitizer/parser error emits only the safe command ID
and `BLOCKED`.

Expected from plan-writing evidence: authenticated private-repository visibility is
available, while both required exact branch refs are absent. Any different result is new
evidence and must be classified before proceeding; it is never retried unchanged.

- [ ] **Step 2: Stop and request the minimum decision**

Do not copy strategy sources into NT-V3, skip tests, use local paths, make the private repo public, create a PAT, push companion branches, or edit companion history without explicit authorization.

Request one decision:

1. authorize a clean companion baseline branch containing the exact required strategy sources, push it without force, and provide a repository-scoped read mechanism for NT-V3 Actions; or
2. approve a design amendment replacing live companion checkout assertions with a reviewed, content-addressed fixture/evidence contract.

Option 1 is recommended because it preserves executable cross-repository verification.

Authorized resolution: option 1. The non-force companion push and exact remote-object
verification completed for
`refs/heads/codex/task47-entry-intent-settlement` at
`1f40e1b779cff9789bec382081040adf329f483e`; the selected tree is
`100ac0143a533046fe49ecb6199ce525006684c6`. The approved Actions read mechanism is the
secret name `NAUTILUS_STRATEGIES_READ_TOKEN`. These values must equal schema-v5 lock
authority before Step 3 begins; a moving ref, different object, absent secret metadata,
or token-value inspection stops.

The first selected object was subsequently proved unsuitable by the exact static nodes:
it failed three of five checks. The Phase-4 base identified by the v6 amendment passes
four of five and exposes one bounded S99 architecture defect. Therefore Steps 3-6 below
remain suspended against the schema-v5 object. Execute the v6/v7 S99 remediation and
the schema-v8 review-remediation successor sequence above first. After schema v8, every
occurrence of the companion ref, commit, tree, and authority-lock version in Steps 3-6
is resolved from and must equal schema v8; the schema-v5 and schema-v7 tuples are
retained only as historical attempt records and must not be used operationally.

- [ ] **Step 3: After authorization, write RED portability tests**

Require `STRATEGIES_REPO` and `STRATEGIES_COMMIT`, reject missing/mismatched/dirty revisions, and contain no `/home/neelesh` or `.config/superpowers/worktrees` token. The test fails until CI checks out the exact authorized commit.
Apply the same authority to the companion NT004 node. Remove its sibling and
operator-specific fallbacks and its loud skip; missing authority fails. The scan still
uses the existing NT004 implementation and exclusions unchanged.

- [ ] **Step 4: Provision the exact read-only checkout in CI**

Remeasure the companion checkout parent filesystem and include a conservative clone peak first. Use `actions/checkout@v4` with `repository: neelmusic11/Nautilus_Strategies`, exact full commit `6459d02e87c91940a77d3e11556e36595e1b28d8` in `ref`, relative `path`, `persist-credentials: false`, and only `${{ secrets.NAUTILUS_STRATEGIES_READ_TOKEN }}` in the checkout `token` input. Export `STRATEGIES_REPO` and `STRATEGIES_COMMIT`; the latter equals the exact commit from schema-v8 authority. Never select a moving branch or local path, expose the token to a shell environment, or retain checkout credentials.
Place the checkout and the five exact companion node invocations only in the static
`accounting-contract` route, after its dependency, storage, and binary-dependency gates.
The ordinary route remains byte-for-byte unchanged. Hosted execution uses the same
run/attempt-scoped secure pytest allocator and never runs the whole release-lane file.

- [ ] **Step 5: Replace hard-coded paths with the declared fixture**

In `tests/accounting/test_release_lane.py`, resolve from `STRATEGIES_REPO`, assert exact `HEAD == STRATEGIES_COMMIT`, assert clean state, then perform existing hash/identity assertions. Missing inputs fail loudly; they never skip.
In `tests/test_nt004_no_v1_imports.py`, resolve only
`$STRATEGIES_REPO/strategies`, prove the same exact HEAD and clean state before scanning,
and remove every implicit fallback. Do not add an exemption or alter offender detection.

- [ ] **Step 6: Run focused GREEN and commit**

~~~bash
set -euo pipefail
STRATEGIES_REPO="${NTV3_AUTHORIZED_STRATEGIES_REPO:?set the authorized clean checkout}"
STRATEGIES_COMMIT="${NTV3_AUTHORIZED_STRATEGIES_COMMIT:?set the authorized full SHA}"
[[ "$STRATEGIES_REPO" = /* && -e "$STRATEGIES_REPO/.git" ]]
[[ "$STRATEGIES_COMMIT" =~ ^[0-9a-f]{40}$ ]]
[[ "$(git -C "$STRATEGIES_REPO" rev-parse --is-inside-work-tree)" = true ]]
[[ "$(git -C "$STRATEGIES_REPO" rev-parse HEAD)" = "$STRATEGIES_COMMIT" ]]
[[ -z "$(git -C "$STRATEGIES_REPO" status --porcelain=v1)" ]]
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp companion-green)"
PYTHONDONTWRITEBYTECODE=1 STRATEGIES_REPO="$STRATEGIES_REPO" \
  STRATEGIES_COMMIT="$STRATEGIES_COMMIT" \
  python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/accounting/test_release_lane.py::test_phase4_task44_manifest_records_every_changed_source \
  tests/accounting/test_release_lane.py::test_phase4_task44_checkpoint_accepts_final_source_manifests \
  tests/accounting/test_release_lane.py::test_task47_demo_reset_packet_binds_six_strategy_identities_and_overlays \
  tests/accounting/test_release_lane.py::test_task47_futures_ceiling_matches_reviewed_regime_sources \
  tests/test_nt004_no_v1_imports.py::test_nt004_no_new_v1_imports_in_ns_strategies
~~~

Expected: PASS. Transition all three cross-repository entries to `CORRECTED`.

~~~bash
git add .github/workflows/ci.yml tests/accounting/test_release_lane.py \
  tests/test_nt004_no_v1_imports.py \
  docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json
git commit -m "test(portability): pin companion strategy contracts"
~~~

## Chunk 4: Final Static Validation, Review, and Draft PR

### Task 7: Run accepted static GREEN and adversarial gates

**Files:**

- Modify: startup records and failure manifest only

- [ ] **Step 1: Confirm the manifest is exit-ready**

~~~bash
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp manifest-exit-green)"
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  --basetemp "$PYTEST_BASETEMP" \
  tests/test_subaccount_baseline_v2_governance.py::test_failure_manifest_is_exit_ready
~~~

Expected: PASS. If any cross-repository entry remains `STOP_FOR_AMENDMENT`, stop.

- [ ] **Step 2: Run all accepted static categories**

Run the Task-4 migration command, then:

~~~bash
set -euo pipefail
SECURE_PYTEST_ROOT="${NTV3_BASELINE_SECURE_PYTEST_ROOT:?export the Task-1 secure pytest root}"
[[ "$SECURE_PYTEST_ROOT" = /* && -d "$SECURE_PYTEST_ROOT" && ! -L "$SECURE_PYTEST_ROOT" ]]
[[ "$(stat -c '%u:%a' "$SECURE_PYTEST_ROOT")" = "$(id -u):700" ]]
source "${NTV3_BASELINE_PYTEST_ALLOCATOR:?}"
PYTEST_BASETEMP="$(allocate_ntv3_basetemp final-static-green)"
mapfile -t safe_nodeids < \
  docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider \
  --basetemp "$PYTEST_BASETEMP" -q \
  "${safe_nodeids[@]}" \
  tests/accounting/test_binance_income_identity_evidence.py \
  tests/test_subaccount_baseline_v2_governance.py
~~~

Expected: PASS with no Docker build/run, Playwright, npm, wheel, release-lane, runtime, or venue command.

- [ ] **Step 3: Run Bash, lint, syntax, scope, secret, and immutable-source checks**

~~~bash
set -o pipefail
for file in scripts/*.sh installer/*.sh; do bash -n "$file"; done
ruff check --no-cache tests/test_subaccount_baseline_v2_governance.py \
  tests/test_s1_strategy_plugin_layout.py tests/test_b3_s2_build_anywhere.py \
  tests/accounting/test_release_lane.py tests/test_nt004_no_v1_imports.py
python3 - <<'PY'
import ast
from pathlib import Path
for name in (
    'tests/test_subaccount_baseline_v2_governance.py',
    'tests/test_s1_strategy_plugin_layout.py',
    'tests/test_b3_s2_build_anywhere.py',
    'tests/accounting/test_release_lane.py',
    'tests/test_nt004_no_v1_imports.py',
):
    ast.parse(Path(name).read_text(encoding='utf-8'), filename=name)
print('syntax=PASS')
PY
git diff --check 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6...HEAD
git diff --exit-code 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6...HEAD -- \
  docker-compose.yml runner/Dockerfile ops nui nautilus_core alembic postgres
~~~

Compare the final changed-path set to the exact locked map; a subset or superset fails:

~~~bash
python3 - <<'PY'
import subprocess

anchor = "4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6"
expected = {
    ".github/workflows/ci.yml",
    "README.md",
    "docs/superpowers/plans/2026-11-22-subaccount-baseline-v2-qualification.md",
    "docs/superpowers/specs/2026-11-23-subaccount-baseline-v2-governance-amendment-design.md",
    "docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt",
    "docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_AUTHORITY_LOCK.json",
    "docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json",
    "docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json",
    "docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md",
    "docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md",
    "docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md",
    "tests/accounting/test_release_lane.py",
    "tests/test_b3_s2_build_anywhere.py",
    "tests/test_s1_strategy_plugin_layout.py",
    "tests/test_subaccount_baseline_v2_governance.py",
    "tests/test_nt004_no_v1_imports.py",
}
actual = set(subprocess.run(
    ["git", "diff", "--name-only", f"{anchor}...HEAD"],
    check=True, capture_output=True, text=True,
).stdout.splitlines())
assert actual == expected, {"missing": sorted(expected - actual), "extra": sorted(actual - expected)}
print("locked_path_set=PASS")
PY
~~~

Run the governance tests that recompute the authority-source tree, both document hashes
and Git blobs, the v1 introduction, the v2/v3 predecessor transitions, current
authority-lock bytes, the unique direct-child v4 lock-transition commit, marker
projection, manifest introducing-state constants, current immutable projection, and the
exact final path digest. Run the classifier event-matrix suite twice in fresh processes
and require byte-identical result digests. Zero/multiple lock anchors, incomplete event
coverage, nondeterminism, or any digest mismatch stops.

Run this no-echo scanner over every changed tracked file and every candidate evidence object before acceptance. It prints only the path and safe pattern ID on failure, never the matching line or value:

~~~bash
python3 - <<'PY'
import json
import re
import subprocess
from pathlib import Path

patterns = {
    "private_key": re.compile(
        rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----|"
        rb"-----BEGIN " rb"PGP PRIVATE KEY BLOCK-----"
    ),
    "aws_access_key": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "github_token": re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9_]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
    "gitlab_token": re.compile(rb"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    "slack_token": re.compile(rb"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
    "jwt": re.compile(rb"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    "credential_url": re.compile(
        rb"(?i)\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"
    ),
    "assigned_secret": re.compile(
        rb"(?i)\b(?:password|passwd|token|api[_-]?key|api[_-]?secret|"
        rb"secret[_-]?key|private[_-]?key|binance[_a-z-]*(?:key|secret))"
        rb"\s*[:=]\s*['\"]?[A-Za-z0-9_./+=:@-]{8,}"
    ),
    "authorization_header": re.compile(rb"(?i)\bauthorization\s*:\s*(?:bearer|basic)\s+\S+"),
    "cookie_header": re.compile(rb"(?i)\b(?:set-)?cookie\s*:\s*\S+"),
}
def main() -> None:
    anchor = "4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6"
    names = subprocess.run(
        ["git", "diff", "--name-only", "-z", f"{anchor}...HEAD"],
        check=True, capture_output=True,
    ).stdout.split(b"\0")
    git_common = Path(subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()).resolve()
    manifest = json.loads(Path(
        "docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json"
    ).read_text(encoding="utf-8"))
    evidence_root = (
        git_common / "baseline-v2-evidence" / manifest["evidence_run_id"]
    ).resolve()
    if evidence_root.parent.parent != git_common:
        raise ValueError("unsafe evidence root")
    candidates = [Path(name.decode()) for name in names if name]
    candidates.extend(
        path for path in sorted(evidence_root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    )
    blocked = False
    for path in candidates:
        payload = path.read_bytes()
        for pattern_id, pattern in patterns.items():
            if pattern.search(payload):
                print(f"secret_scan=BLOCKED path={path} pattern={pattern_id}")
                blocked = True
    if blocked:
        raise SystemExit(1)
    print("secret_scan=PASS")


try:
    main()
except SystemExit:
    raise
except Exception:
    print("secret_scan=BLOCKED command_id=final-secret-scan")
    raise SystemExit(1) from None
PY
~~~

All subprocesses used by this scanner must use capture mode and sanitized exceptions;
an execution failure prints only a safe command ID and `BLOCKED`, never raw argv,
stderr, environment values, URLs, or file content. Positive/negative fixtures must cover
every named pattern, including synthetic DSA/PGP keys, GitLab tokens, JWTs,
credential-bearing URLs, assignment-shaped API/Binance secrets, and authorization/cookie
headers, while proving that matched values never appear in scanner output.

Run this exact operator-path guard over implementation/workflow/startup candidates, not this canonical document, which describes the rejected legacy path:

~~~bash
if rg -n '/home/neelesh|\.config/superpowers/worktrees' \
  .github/workflows/ci.yml \
  tests/accounting/test_release_lane.py \
  tests/test_subaccount_baseline_v2_governance.py \
  docs/superpowers/startup/subaccount-baseline-v2; then
  echo 'operator_path_scan=BLOCKED'
  exit 1
else
  echo 'operator_path_scan=PASS'
fi
~~~

Recompute the immutable-migration inventory and require its digest to equal the startup-bound value. Independently hash and retain the no-echo secret-scan output.

Finally, rerun the local evidence verifier over **both** RED and GREEN fields for every manifest entry. For each `red_evidence_path`/`red_sha256` and `green_evidence_path`/`green_sha256` pair, it must resolve a basename beneath the same `0700` run root, reject traversal, require a regular `0600` file, recompute SHA-256 from the file, and compare the digest. Rerun `test_manifest_contract_matches_introducing_commit` in the same gate. The verifier prints only entry ID, evidence color, and PASS/BLOCKED. Expected: all checks exit 0; no check treats `rg` status 1 as a failure when no match is the expected result.

- [ ] **Step 4: Prove prohibited modes were not invoked**

Bind this assertion to the exact accepted command inventory:

~~~text
accounting_compatibility_mode=false
build=false
container=false
core_wheel_mode=false
deployment=false
image=false
release=false
runtime=false
strategy_execution=false
trading=false
venue_access=false
wheel=false
~~~

A missing command record is not proof.

- [ ] **Step 5: Obtain sequential read-only reviews**

First review: architecture/spec compliance, history boundaries, companion authority, and no PLAN-T00 leakage. Second review: code/test/safety, CI expression, no weakened validator, scope-manifest completeness, and no runtime/build reachability. Reviewers return proposed deltas and never edit files.

- [ ] **Step 6: Record and commit the final local checkpoint**

Update startup records with commands/statuses, evidence hashes, storage, residuals, review verdicts, rollback boundary, and `PR: PENDING`.

~~~bash
git add docs/superpowers/startup/subaccount-baseline-v2
git commit -m "docs(governance): qualify baseline v2 static gates"
~~~

### Task 8: Push safely and open one draft PR

**Files:**

- Modify after PR creation: `PROJECT_STARTUP_RECORD.md` only
- Authorized hosted-failure exception before that one-time metadata checkpoint:
  the canonical plan and amendment design in the documentation-source commit; the
  authority lock in its direct-child lock-only commit; then exactly
  `.github/workflows/ci.yml`,
  `tests/test_subaccount_baseline_v2_governance.py`, and
  `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json`
  in the schema-v9 remediation commit

- [ ] **Step 1: Remeasure storage and verify clean local/live history and enforcement**

Require at least 10 GiB projected free space, empty porcelain status, and the expected
commit chain. Reuse the Task-1 capture-first probe without emitting raw URLs, API bodies,
stderr, or exceptions. Live `refs/heads/main` must still equal
`82c903c940788573a5a4fbfd79d31b1a532bffe2`; local `origin/main` is not a substitute.
Recompute the authority/document/path fixed point and record current protection/ruleset
capability and merge-method booleans. Any main drift stops for plan amendment. Continued
`ENFORCEMENT_UNAVAILABLE` permits only the draft PR and keeps merge disabled.

Resolve remote state idempotently: if the v2 branch is absent, it may be created; if
present, require its tip to be equal to or an ancestor of the reviewed local tip and
reject divergence or unrelated history. Resolve PR state similarly: reuse one matching
open draft PR with base `main` and head `codex/subaccount-baseline-v2`; reject a
duplicate, a non-draft PR, any base/head mismatch, or a closed/merged v2 PR unless the
user explicitly authorizes a new PR after reviewing that history.

- [ ] **Step 2: Push without force**

~~~bash
git push -u origin codex/subaccount-baseline-v2
~~~

Expected on first execution: branch created. On a safe resumed execution: a normal non-force fast-forward or `Everything up-to-date`. There is no `main` push and no workflow run because the workflow push filter does not select this branch.

- [ ] **Step 3: Open one draft PR after all local exit gates and companion gates resolve**

Base `main`; head `codex/subaccount-baseline-v2`. Separate recovered history `82c903c..4c4a7fd` from qualification corrections `4c4a7fd..HEAD`. Include exact evidence/manifest hashes, static-only proof, no runtime/build/container/venue/trading action, and confirmation PLAN-T00 has not started.

Do not open the PR while `test_failure_manifest_is_exit_ready` or any local gate fails. Hosted PR checks cannot exist before the PR; they are required in the next step. Do not mark the PR ready or merge it.

- [ ] **Step 4: Observe the initial pushed-head governance-required checks without retrying unchanged failures**

Require `Classify baseline v2 CI route`, `Lint scripts + compose`, `Migration test suite`,
and the static-routed `Accounting release contract` to pass on the exact head. These are
governance-required checks; do not describe them as server-enforced while enforcement is
unavailable. Preserve sanitized failed logs; install only an explicitly authorized,
content-addressed post-freeze successor cause contract without editing the frozen
manifest. Never enable heavy release modes to make the baseline route pass.

- [ ] **Step 4A: Install and execute the authorized hosted accounting dependency amendment**

This step is the sole post-PR failure-remediation sequence. It does not return to,
reopen, rerun, or re-freeze Tasks 1–7, and it does not modify the immutable failure
manifest. Preserve the two hosted failure records and execute the schema-v9 authority
section in this exact order:

1. From exact clean commit `60234010c58412d6820bdb97a082f17d79a60aec`, create one
   documentation-source commit changing only the canonical plan and amendment design.
   It must bind the exact `hosted_qualification_amendment` JSON value, schema-v8
   predecessor tuple, schema-3 marker projection, runtime-lock provenance, and this
   Task-8 sequence.
2. Create one direct-child lock-only commit changing only
   `BASELINE_V2_AUTHORITY_LOCK.json`. Canonically encode schema v9, preserve every
   unchanged schema-v8 top-level value, bind schema v8 through the exact five-field
   predecessor tuple, and add the exact hosted object. The recursive verifier loads the
   complete schema-v8 bytes from that bound blob and transition; schema v9 does not nest
   them. Recompute
   the plan/design Git blobs and SHA-256 values from the documentation-source commit;
   independently recompute the lock blob and byte SHA-256 after the lock commit. Any
   mismatch, non-unique transition, or history-shape drift stops.
3. Before implementation, add four isolated governance nodes and run them separately.
   `test_schema_v9_authority_lock_binds_hosted_dependency_amendment` first proves the
   newly installed lock and is GREEN.
   `test_hosted_accounting_dependencies_are_exact_and_job_scoped` is RED only because
   the accounting pin is absent. It identifies exactly one install step in each job by
   job key and exact step name, tokenizes each command independently of display order,
   requires the migration pair and accounting triplet separately, requires exactly one
   workflow occurrence of `psycopg2-binary==2.9.13` owned by the accounting step, and
   rejects duplicate install steps, a fourth direct dependency, another
   dependency-bearing command, requirements-file installation, pip upgrade, missing
   `--only-binary=:all:`, missing `pip check`, or any static-test command drift.
   `test_schema_v9_marker_refresh_is_exact` is RED only because the marker still names
   schema v8. `test_schema_v9_classifier_uses_exact_v8_predecessor` is RED only because
   the embedded classifier still selects the schema-v7 lock blob. Preserve each exact
   failed predicate and its own evidence before implementation; authority, marker, or
   classifier failures must not mask the accounting-dependency RED.
4. Change exactly the three schema-v9 `implementation_paths`. Add the exact dependency
   only to the accounting static install, update governance for recursive schemas v1
   through v9 and adversarial hosted-object drift, and refresh only the five permitted
   schema-3 marker authority fields. The migration install and both static pytest
   commands remain byte-for-byte unchanged.
5. Run the focused RED/GREEN tests, full governance/state/static qualification selected
   by the frozen scope, diff/syntax/lint/secret/scope/history checks, and deterministic
   recursive authority recomputation. Require exact dependency separation per job and
   prove every prohibited execution flag remains false. Obtain sequential independent
   architecture/spec and code/test/safety reviews on the resulting clean commits.
   Map every schema-v9 `prohibited_actions` literal to the corresponding final false
   flag, including `accounting_compatibility_mode` and `core_wheel_mode`.
   Load `.github/workflows/ci.yml` from the schema-v9 authority-source commit and prove
   the current workflow is byte-for-byte that source after exactly two unique
   transformations: embedded classifier `V7_LOCK_BLOB` to `V8_LOCK_BLOB`, and the
   accounting static install pair to the exact triplet. The migration job and every
   other workflow byte, including ordinary and heavy routes, remain identical.
6. Push the reviewed fast-forward without force. Observe the same four
   governance-required checks on the amended head; all four must pass. Preserve any new
   failure evidence and stop rather than retrying an unchanged failure.

Only after all six clauses pass may Step 5 consume the still-unused one-time
`PROJECT_STARTUP_RECORD.md` checkpoint. The schema-v9 three-path remediation restriction
does not include or prohibit that later metadata-only commit.

- [ ] **Step 5: Write exactly one bounded metadata checkpoint**

Modify only `PROJECT_STARTUP_RECORD.md`. Fill its prior `PENDING` PR number/URL,
initial remote head SHA, and initial head check URLs/statuses, retaining the original
failed hosted runs separately from later success. Refresh or add only these exact
fact families:

- schema-v9 authority source commit/tree; lock schema, transition, blob, and byte
  SHA-256; canonical plan/design path, blob, and byte SHA-256; and refreshed schema-3
  marker byte SHA-256;
- both hosted failure head/tree/run/job/evidence identities and the complete named
  Python-3.12 RED/GREEN evidence-digest set;
- the exact pre-metadata amended head commit/tree and its workflow run ID, plus all four
  governance-required job IDs, names, conclusions, and URLs from Step 4A;
- the two sequential review verdicts bound to that pre-metadata head;
- checkpoint-time storage headroom, projected peak, retained residual sizes, and the
  unchanged no-automatic-cleanup result; and
- the final false-mode proof using all 12 exact schema-v9 literal names:
  `accounting_compatibility_mode`, `build`, `container`, `core_wheel_mode`,
  `deployment`, `image`, `release`, `runtime`, `strategy_execution`, `trading`,
  `venue_access`, and `wheel`, plus confirmation that PLAN-T00/PLAN-T01 remain
  unstarted.

Every other startup-record fact remains byte-for-byte unchanged unless it is one of the
superseded authority/review/storage fields explicitly listed above. Governance must
reject an added field family, a missing hosted identity, or loss of an original failed
result. Commit this one-file metadata checkpoint once and push once without force. Bind
only pre-metadata objects; do not record this checkpoint commit, tree, or its resulting
checks and do not recursively record the record's own blob or digest.

- [ ] **Step 6: Observe the final metadata-head checks**

Wait for the same four governance-required checks to pass on the final metadata commit.
Do not write a second metadata checkpoint; report the final head SHA and final check
URLs/statuses in the completion report. Any failure follows the
preserve-diagnose-material-change rule and cannot be retried unchanged.

## Completion boundary

This plan ends with a green draft baseline PR. It does not authorize merge, mark-ready,
repository-setting changes, or a `main` push. While enforcement is unavailable, merge is
explicitly disabled and every candidate first-main push remains classifier-blocked. A
later merge amendment must bind a content-addressed authorization record to the exact
repository/PR, reviewed head commit/tree, base commit, approving review, successful
governance-check runs, final path digest, and canonical digest projection specified by
the amendment design. Only that later amendment may define and enable the one static
marker-adding main push. It must preserve recovered/authority ancestry and prohibit
squash, rebase, history rewriting, and force-push. Phase B architecture-authority
reconstruction may start only after that separately authorized merge and exact merged
main verification are recorded.

Architecture-authority reconstruction and PLAN-T00 remain separate later branches. PLAN-T01 and all runtime/deployment work remain disabled.
