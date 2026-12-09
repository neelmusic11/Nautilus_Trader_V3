# V4-2B.1 Task 13 Evidence-Based Storage Estimation Implementation Plan

> **For agentic workers:** REQUIRED: Use subagent-driven-development (if
> subagents are available) or executing-plans, plus test-driven-development, to
> implement this plan. Steps use checkbox syntax for tracking; stop at every
> explicit authority gate.

**Status:** Approved 2026-12-07 for credential-free/offline implementation
only; implementation candidate exists at `c05ba85`
**Authority boundary:** Excludes Task 13 acquisition, the six-month pilot,
external qualification, release, deployment, production action, and V4-2B.2.
**Goal:** Replace the unusable cap-multiplied Task 13 disk estimate with a
source-locked empirical estimator and streaming output path while preserving
the 25 GB floor and all integrity controls, then support a separately
authorized six-calendar-month pilot that cannot satisfy the P1Y gate.
**Architecture:** Generic modules consume exact requirements and an attested
observation profile. Provider code chooses exact remote alternatives. Trace and
comparison outputs stream to content-addressed artifacts instead of being held
or redundantly expanded in memory. Pilot receipts and P1Y qualification
evidence are different fail-closed schemas.
**Tech Stack:** Python 3, canonical JSON, strict YAML, SHA-256, deterministic
gzip, SQLite-backed bounded state where needed, pytest, Ruff, Git source locks.
**Design authority:**
`docs/superpowers/specs/2026-12-07-v4-m2b1-evidence-based-storage-estimation-design.md`

---

## Startup classification and gate

- `gate_mode`: `hard-gate`
- `project_type`: existing-repository bugfix/design amendment
- `risk_level`: critical/high because the output controls a trading-strategy
  qualification gate
- `repo_state`: known clean feature worktree at planning time; revalidate exact
  branch, HEAD, tree, and dirt before implementation
- `data_boundary`: public historical fixture/data plumbing only; no live,
  account, credential, production, or private data
- `selected_workflow`: evidence freeze -> strict RED/GREEN TDD -> complete
  offline gates -> bounded independent review -> scoped local commit
- `implementation_allowed`: **yes**, limited to credential-free/offline
  implementation under the recorded 2026-12-07 approval

Planning-document edits are not runtime development. The approval decision was
recorded before implementation; this status reconciliation does not broaden
the execution boundary below.

## Non-negotiable execution boundary

This plan authorizes no network operation. Even after implementation approval:

- do not run Task 13 acquisition;
- do not run the six-month external pilot;
- do not issue public `HEAD`, `GET`, or REST requests;
- do not access credentials, accounts, live exchanges, production services,
  production databases, or runners;
- do not install or download dependencies;
- do not push, open/update a PR, merge, tag, sign, publish, release, deploy, or
  begin V4-2B.2;
- keep `external_p1y_qualified=false` and `release_eligible=false`; and
- use only injected fixture probes and local evidence for tests.

## Task 0: Freeze the approved amendment and current identities

**Files:**

- Verify
  `docs/superpowers/specs/2026-12-07-v4-m2b1-evidence-based-storage-estimation-design.md`.
- Verify
  `docs/superpowers/plans/2026-12-07-v4-m2b1-task13-storage-estimation-correction.md`.
- Create/update the normal startup/risk/checklist records only if required by
  the repository's governance contract.

- [x] Record the user's exact approval and its scope: implementation only, no
  external acquisition.
- [ ] Re-read the original design, original plan, 2026-12-06 amendment,
  completion handover, startup record, risk snapshot, checklist, checkpoints,
  and memory documents completely.
- [ ] Verify platform and all strategy worktree branches, HEADs, trees, clean
  status, remotes without fetching, and exact relevant authority hashes.
- [ ] Verify the current free-space measurement and inventory existing
  task-owned generations without deleting anything.
- [ ] Confirm unrelated worktrees and ignored caches remain untouched.
- [ ] Commit the approved design and plan amendment in their own scoped local
  documentation commit before source implementation. Do not push.

Suggested local commit:

```bash
git add -- \
  docs/superpowers/specs/2026-12-07-v4-m2b1-evidence-based-storage-estimation-design.md \
  docs/superpowers/plans/2026-12-07-v4-m2b1-task13-storage-estimation-correction.md
git commit -m "docs(v4): approve evidence-based M2B storage planning"
```

## Task 1: Add a generic, source-locked observation profile

**Files:**

- Create `ntv4/validation/storage.py`.
- Create `config/v4/validation/storage/ntv3-observed-v1.yaml`.
- Create `tests/v4/m2b/test_storage_profile.py`.
- Modify `config/v4/fleet.lock.yaml`.
- Modify `scripts/verify-v4-source-lock.py`.
- Modify `tests/v4/test_source_lock.py`.

- [ ] Write RED tests for an exact duplicate-safe profile schema containing
  evidence identities, retained-row ratio, retained materialization count,
  trace-size observations, deterministic compression observation, one planning
  margin, fixed evidence bytes, schema version, and canonical profile digest.
- [ ] Reject floats, ambiguous units, negative/zero ratios, unknown keys,
  duplicate keys, missing evidence, inconsistent arithmetic, and unbound
  profiles.
- [ ] Require exact rational integers for every ratio and overflow-check every
  operation.
- [ ] Keep `storage.py` provider- and strategy-neutral. It must not contain
  `S11`, `Binance`, `BTC`, `USDT`, symbol counts, timeframe names, dates, or the
  NT-V3 measured constants.
- [ ] Bind the profile and each local evidence document by path and SHA-256 in
  the development overlay.
- [ ] Add positive and tamper source-lock tests, including changed evidence,
  profile values, profile ID, and canonical serialization.
- [ ] Make the focused tests GREEN, then run affected source-lock tests.

## Task 2: Correct provider source selection and disk arithmetic

**Files:**

- Modify `ntv4/validation/coverage.py`.
- Modify `ntv4/validation/providers/binance_spot_public.py`.
- Modify `tests/v4/m2b/test_disk_preflight.py`.
- Modify `tests/v4/m2b/test_binance_archive.py`.
- Modify `tests/v4/m2b/test_provider_neutrality.py` or the existing equivalent
  import-boundary test.

- [ ] Add RED tests proving that exact selected content lengths change the
  estimate.
- [ ] Add RED tests proving monthly `200` excludes all daily alternatives and
  monthly `404` selects only the necessary daily `200` paths.
- [ ] Reject unknown status, unknown/missing/nonpositive length, incomplete
  ZIP/checksum pairs, duplicate selections, unresolved periods, and arithmetic
  overflow.
- [ ] Prove retry count does not multiply retained corpus bytes.
- [ ] Prove individual response caps still reject oversized ZIP, member,
  checksum, and REST responses.
- [ ] Introduce a versioned preflight result that reports exact source,
  market-state, trace, metadata/comparison, planning-margin, working-set,
  current-free, floor, and projected-free components.
- [ ] Preserve validation for legacy fixture results if existing public code
  needs it, but route the reviewed CLI through the new schema.
- [ ] Model same-device atomic rename once. Existing generations and failed
  staging affect the measured current-free value, not a duplicate future-final
  term.
- [ ] Assert that the inherited floor cannot be configured below
  `25,000,000,000` bytes.
- [ ] Add a regression using the frozen observation profile/current plan that
  produces a GB-scale result and cannot reproduce the 616 TB cap product.
- [ ] Add a six-calendar-month regression using explicit UTC endpoints and the
  same complete requirements. It must produce the exact fixture-derived result
  without dividing a stored P1Y result inside production code.
- [ ] Keep archive-selection logic only in the provider adapter; keep arithmetic
  and profile consumption generic.

## Task 3: Implement a complete streaming trace artifact

**Files:**

- Modify `ntv4/validation/trace.py`.
- Modify `ntv4/validation/simulation.py`.
- Modify `tests/v4/m2b/test_trace.py`.
- Create `tests/v4/m2b/test_trace_streaming.py`.
- Modify focused simulation tests only where the external writer seam is
  required.

- [ ] Write RED tests that the existing small trace emitted through the new
  streaming writer reconstructs to byte-identical canonical bytes and the same
  SHA-256 as `TraceBuilder`.
- [ ] Stream records one at a time through the existing schema and causal/stage
  validators; do not accumulate a full-run Python list.
- [ ] Write deterministic gzip members with fixed parameters and ordered
  content-addressed names.
- [ ] Bind schema, record/evaluation counts, sequence ranges, per-segment
  compressed/uncompressed hashes and sizes, compression identity, and
  reconstructed canonical trace hash in a strict manifest.
- [ ] Add RED/GREEN tests for missing, duplicate, reordered, truncated,
  malformed, and bit-tampered segments.
- [ ] Prove duplicate/missing actor stages and broken causal links still fail
  closed across segment boundaries.
- [ ] Keep only bounded validation state in memory; use a task-owned local
  SQLite index when exact global uniqueness cannot be proven from contiguous
  ordering.
- [ ] Add a digest-only repeat mode and prove a second run can establish exact
  equality without retaining a second full trace.
- [ ] Add a segment-boundary free-space callback that stops before crossing the
  floor and never publishes a partial generation.
- [ ] Preserve observation neutrality and the real actor as sole calculation
  owner.

## Task 4: Bound the external deployed comparison without weakening exactness

**Files:**

- Modify `ntv4/validation/comparison.py`.
- Modify `tests/v4/m2b/test_deployed_delta_report.py`.
- Create `tests/v4/m2b/test_deployed_delta_streaming.py` if separation keeps the
  existing fixture test clear.

- [ ] Keep the Task 10 small fixture's every-trace/summary-leaf regression
  unchanged and GREEN.
- [ ] Write RED tests for the external comparison projection defined by the
  design amendment.
- [ ] Require both exact source/config identities; dataset/instrument/engine/
  schema identities; ordered trace segment digests and counts; complete final
  strategy-local and native accounting; order/fill/position aggregate
  identities; final state; and declared non-comparability reasons.
- [ ] Classify every projection leaf as exactly `equal`, `changed`, or
  `not_comparable`, retaining both values/hashes, reason, and source identities.
- [ ] Reject scores, tolerances, blanket parity booleans, thresholds, missing
  fields, unknown fields, and unbound trace manifests.
- [ ] Stream the deployed trace into manifest hashes and bounded comparison
  state without retaining a redundant full trace.
- [ ] Add a regression documenting the measured legacy fixture sizes
  (41,693-byte trace; 4,632,914-byte report; 208,228-byte gzip report) and prove
  the external projection does not scale by duplicating every trace leaf.
- [ ] Preserve exact diagnostic linkage from a changed segment digest to the
  separately content-addressed primary segment inventory.

## Task 5: Wire phase gates into the reviewed CLI and publisher

**Files:**

- Modify `scripts/v4-m2b-validate.py`.
- Modify `ntv4/validation/publication.py`.
- Modify `tests/v4/m2b/test_cli.py`.
- Modify `tests/v4/m2b/test_publication.py` or the existing equivalent.
- Modify `tests/v4/m2b/test_external_qualification_contract.py` only to preserve
  denial and bind the new preflight schema.

- [ ] Write RED tests for the no-GET preflight command using injected fixture
  probe evidence.
- [ ] Bind selected/excluded alternatives, exact lengths, profile ID/hash,
  formula version, component arithmetic, current free bytes, floor, and result
  hash in the preflight receipt.
- [ ] Add actual-byte replacement gates after acquisition, catalog, trace, and
  before/after publication.
- [ ] Prove a larger actual value reduces headroom and cannot be hidden by the
  earlier projection.
- [ ] Prove an exact smaller value may replace its projection without changing
  any source/data identity.
- [ ] Prove staging becomes final by same-device atomic rename and the estimator
  does not charge a duplicate final copy.
- [ ] Prove failed/incomplete staging is never accepted by readers or silently
  deleted.
- [ ] Keep `preflight` network-free in tests; only the separately authorized
  future `acquire` command may be wired for allowlisted public egress.
- [ ] Keep candidate status `candidate_unreviewed`; fixture or self-declared
  evidence must remain unable to satisfy B.1.
- [ ] Add a strict `pilot_only` receipt for explicit six-calendar-month runs.
  It must include the exact window, complete requirement/universe identities,
  preflight/profile identity, output manifests, and false qualification/release
  fields.
- [ ] Prove pilot commands are limited to `preflight`, `acquire`, `verify`,
  `catalog`, `simulate`, and comparison. The qualification script's `run` and
  `seal-reviewed` operations must reject a pilot receipt/window before writing
  evidence.
- [ ] Prove a pilot cannot write the checked P1Y evidence path, use
  `candidate_unreviewed`, satisfy `m2b-p1y-qualification`, or change the fleet's
  external/release flags.

## Task 6: Freeze calibration and repin the development overlay last

**Files:**

- Modify `config/v4/validation/storage/ntv3-observed-v1.yaml` with the final
  fixture-calibrated fixed metadata/comparison value.
- Modify `config/v4/fleet.lock.yaml` last.
- Modify `scripts/verify-v4-source-lock.py` and
  `tests/v4/test_source_lock.py` only as required by the final lock schema.
- Update the two amendment documents only if implementation evidence requires
  a correction; do not silently change an approved decision.

- [ ] Record the exact calibration command, fixture inputs, platform/dependency
  identity, component observations, rational arithmetic, and canonical profile
  SHA-256.
- [ ] Recompute the preliminary P1Y estimate from the frozen profile and record
  the exact result as planning evidence, not qualification evidence.
- [ ] Recompute the explicit six-calendar-month pilot estimate from the same
  frozen profile and its own exact requirements. Record the preview and make
  clear that later selected `HEAD` lengths replace the projected source bytes.
- [ ] Require a fresh current-free measurement; do not turn the preview number
  into a fixed universal threshold.
- [ ] Repin every changed development-overlay path after all source/test/docs
  bytes are final.
- [ ] Run positive and tamper source-lock checks and expected release denial.

### Task 6 frozen calibration evidence

The exact offline calibration command is:

```text
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/v4/m2b/test_storage_profile.py::test_checked_profile_fixture_calibration
```

It is bound to platform commit
`de1c7b819c5d6c8f8991af82d744409dd7cef337`, Linux
`7.0.0-44-generic` x86_64/glibc 2.39, CPython 3.12.3, PyYAML 6.0.1,
zlib 1.3, and pytest 9.0.2. The exact calibration-code inputs are
`ntv4/validation/comparison.py` at
`a4173a98bf8837beddd3ae534684d946fefaea1e5eb8542158f057b20c5cd4a1`,
`tests/v4/m2b/test_deployed_delta_streaming.py` at
`9c671abe086a92d765623c740a754876002c8de4f32ad8f82b8c9db4f27fbc62`,
`ntv4/validation/publication.py` at
`9f299f9ed54ccb956000a209f70e40c8fcd8c2786a167f4033de389d8b506d49`,
`tests/v4/m2b/test_publication.py` at
`ffa5dafdfae3db85a09b8686963297825edc448003995b932e50787dee2b13b2`,
`ntv4/validation/simulation.py` at
`eccd3b8c735adbe4a6566fcbf4a7380e91e9b507cfc1b52fdbc4a22f670cbcb3`,
and `ntv4/validation/trace.py` at
`6d3a59925b2021de16eb264ffcada70fe80a436b2921a1450616a266df9b29dd`.

Each canonical one-, two-, and eight-segment comparison fixture measures
2,359 baseline bytes, 2,345 deployed bytes, 36,221 report bytes, 40,925 total
bytes, and 44 report fields. The publication fixture measures 9,994 staged
generation bytes before `COMMITTED.json`: 13 source bytes, 476 retained-market
bytes, 20 trace bytes, and a 9,485-byte metadata/receipt residual. Thus the
profile freezes `C = 40,925 + 9,485 = 50,410` bytes. The unsigned canonical
profile SHA-256 is
`01abc7c4c92135bb85635f6cfaffc4223511f1d97f04b391cab6e2cdfda9f892`.

The exact P1Y planning preview is:

```text
S=626,563,085  R=17,765,124  E=16,398,564
market=11,871,886,577
trace=ceil(E * (76,873/2) * 4,389/41,693)=66,351,705,211
margin-adjusted=ceil((market + trace) * 13/10)=101,690,669,325
working=margin-adjusted + C=101,690,719,735
required=working + 25,000,000,000=126,690,719,735
```

The exact `[2025-01-01T00:00:00Z,2025-07-01T00:00:00Z)` six-calendar-month
planning preview is:

```text
S=313,281,543  R=8,809,632  E=8,131,968
market=5,889,778,599
trace=ceil(E * (76,873/2) * 4,389/41,693)=32,903,487,374
margin-adjusted=ceil((market + trace) * 13/10)=50,431,245,765
working=margin-adjusted + C=50,431,296,175
required=working + 25,000,000,000=75,431,296,175
```

These are planning previews only. Exact later selected `HEAD` lengths replace
the projected source terms, exact frozen-window requirements replace the pilot
row/evaluation terms, and a fresh local free-space measurement is always
required. Neither preview qualifies or releases anything, runs a pilot, or
authorizes acquisition.

## Task 7: Complete offline verification and bounded review

- [ ] Run the complete M2B fixture suite with bytecode and pytest cache
  disabled.
- [ ] Run all affected existing coverage/provider/publication/CLI/comparison
  and source-lock tests.
- [ ] Run the clean hermetic source verifier fixture; preserve ignored caches.
- [ ] Run Ruff check and format check on every changed Python path.
- [ ] Parse and compile changed Python in memory only.
- [ ] Parse every changed JSON/YAML file with duplicate-safe loaders and reject
  YAML anchors/aliases where the existing contract requires it.
- [ ] Run `bash -n` on changed shell files, if any.
- [ ] Run `git diff --check`, exact path inventory, ignored-cache inventory,
  large-file scan, and free-space check.
- [ ] Run exactly one bounded specification/correctness review and one bounded
  integrity/provenance review. A blocker must reproduce a violation of the
  approved amendment or an unchanged invariant.
- [ ] Resolve reproducible Critical/Important findings with RED then GREEN
  evidence. Record speculative hardening separately without expanding scope.
- [ ] Confirm no network, credential, live service, production, remote Git,
  release, signing, deployment, six-month pilot, Task 13 acquisition, or
  V4-2B.2 action occurred.
- [ ] Confirm `external_p1y_qualified=false` and `release_eligible=false`.

Suggested scoped local implementation commit after all gates are GREEN:

```bash
git add -- <exact reviewed amendment implementation paths>
git commit -m "fix(v4): use evidence-based M2B storage preflight"
```

Do not push without a separate current Git authorization and revalidated stop
gate.

## Task 8: Stop and request separate pilot execution authority

After the development commit, report:

- exact commits and trees;
- exact changed-path inventory;
- authority and observation-profile hashes;
- complete test counts and review verdicts;
- exact P1Y and six-month preview formulas and results;
- current free bytes and the remaining shortfall, if any;
- primary fixture trace/summary/profile hashes;
- canonical source-lock digest;
- `external_p1y_qualified=false`;
- `release_eligible=false`; and
- the precise provisioning and approval checklist for the six-month pilot and
  the still-deferred P1Y Task 13.

Then stop. The six-month pilot requires all of:

1. enough newly provisioned free space to pass the fresh corrected preflight;
2. a clean frozen platform/strategy candidate;
3. user-approved exact UTC `[start,end_exclusive)` dates six calendar months
   apart;
4. exact public-source probe evidence from the separately authorized session;
5. explicit user approval for external public acquisition and pilot execution;
   and
6. continued prohibition of credentials, account access, live trading,
   production services, release, deployment, and V4-2B.2.

The preliminary planning target is `75,431,296,175` free bytes at pilot start,
including the 25 GB floor. This is not a substitute for the later exact
preflight.

## Task 9: Run the separately authorized six-month pilot

**Authority:** Manually deferred. Do not execute under development-plan
approval. This task requires the separate approval described in Task 8.

- [ ] Freeze the exact clean platform and strategy commits, trees, dependency
  identity, profile identity, and explicit six-calendar-month UTC window.
- [ ] Derive the full current universe and all required 5m/1h streams. Do not
  reduce symbols, sample bars, or accept a partial corpus to fit disk.
- [ ] Run the corrected public-source `HEAD` preflight and require the exact
  selected-source working set to preserve the 25 GB floor.
- [ ] Acquire only the approved official public Binance Spot archives and
  checksums; use public REST only for evidenced repair under the original
  allowlist. Use no credentials, accounts, or live/private endpoints.
- [ ] Require complete checksum, provenance, normalized coverage, catalog, and
  instrument-envelope verification for the exact pilot window.
- [ ] Run the real actor and complete observer trace with network disabled after
  acquisition. Publish one complete content-addressed pilot generation only
  after every invariant passes.
- [ ] Run the digest-only deterministic repeat and require identical canonical
  trace and summary hashes without retaining a second full trace.
- [ ] Run the bounded deployed accounting/trace-manifest comparison and bind
  both exact source identities without a score or threshold.
- [ ] Write only the strict `pilot_only` receipt outside the checked P1Y
  evidence path. Require `external_p1y_qualified=false` and
  `release_eligible=false`.
- [ ] Do not run qualification `run` or `seal-reviewed`, do not bind the pilot
  into the fleet lock as P1Y evidence, and do not claim Task 13 complete.
- [ ] Complete an independent pilot correctness/provenance review and report
  exact bytes, coverage, hashes, trace counts, comparison identity, final free
  bytes, and any reproducible findings.
- [ ] Stop for a user decision. Pilot success does not authorize P1Y,
  integration, release, deployment, production use, or V4-2B.2.

## Task 10: Preserve the original P1Y qualification gate

The original plan's Task 13 remains deferred and unchanged as the requirement
for `external_qualification_complete`. It still requires a separate fresh
P1Y preflight, public-acquisition approval, complete reviewed P1Y candidate,
`seal-reviewed`, checked evidence, and every original stop gate.

Replacing P1Y with the six-month pilot would be a new policy amendment. It is
not implied by this plan, pilot execution approval, or pilot success.
