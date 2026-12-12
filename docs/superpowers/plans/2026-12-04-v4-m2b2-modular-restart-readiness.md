# V4-2B.2 Modular Restart, Reconciliation, and Readiness Implementation Plan

> **Execution instruction:** Use `executing-plans` or
> `subagent-driven-development` only after V4-2B.1 is independently accepted
> and the user separately authorizes B.2. Execute in a new isolated worktree.
> This plan does not authorize production data/service access, exchange access,
> deployment, release, Git push, pull request, or merge.

**Goal:** Prove that the reusable validation kernel can recover a selected
strategy in a fresh process from immutable market inputs, a canonical durable
journal, desired-control history, and a versioned adapter projection—without
duplicate economic effects, premature entries, or strategy-specific branches
in the restart harness.

**Architecture:** A fixed generic restart envelope binds the accepted B.1
generation, engine/source identities, checkpoint, watermarks, canonical
journal, control version, observer sequence, generic engine state digests, and
one schema-validated adapter payload. `ReplayStateGate` applies each verified
transition exactly once to the fresh engine. `JournalPersistenceSink` verifies
the durable prefix without appending it again and atomically appends only an
interrupted deterministic suffix. Strategy-specific save/load, protected-state,
readiness, and reconciliation fields live inside registered projections. A
synthetic projection is implemented before S11 to prevent S11-shaped kernel
code.

**Tech stack:** Python 3.12, NautilusTrader `1.224.0`, pytest, Ruff,
multi-process test harnesses, canonical JCS records, fsync/atomic publication,
optional isolated PostgreSQL/Redis projections only where existing readers or
transport must be exercised.

**Normative inputs:**

- Approved modular design:
  `docs/superpowers/specs/2026-12-04-v4-m2b-s11-reuse-first-validation-design.md`.
- Accepted B.1 plan and exact accepted platform/strategy commits.
- One immutable accepted B.1 generation ID, receipt, catalog inventory,
  instrument set, trace schema, and engine manifest.

**CLI outcomes:** B.2 imports the one shared numeric mapping from
`ntv4.validation.outcomes` defined by the accepted B.1 plan: `0` success, `2`
configuration/window/universe, `3` source/binding, `4` acquisition/network,
`5` artifact/checksum, `6` normalization/coverage, `7` catalog, `8`
simulation/trace, `9` restart/readiness, `10` mixed expected aggregate, and
`70` internal/unexpected. A B.2 command may not redefine or renumber it.

---

## Entry and stop gates

- [ ] Confirm B.1 is accepted, its external P1Y qualification is reviewed, and
  exact platform/strategy commits plus B.1 generation are immutable and
  readable.
- [ ] Confirm free bytes remain at least `25,000,000,000` after projected B.2
  staging/final generations.
- [ ] Confirm no existing dirty worktree or task resource overlaps the planned
  isolated roots/names.
- [ ] Recheck worktree/branch/resource collision and create exactly one isolated
  platform worktree from the exact accepted B.1 platform commit:

```bash
git -C <platform-root> worktree add \
  -b codex/nt-v4-m2b2-restart-readiness \
  <isolated-b2-platform-root> <accepted-b1-platform-sha>
```

- [ ] Verify the new worktree is clean, its `HEAD` and tree equal the accepted
  B.1 source, the branch/root are unique, and disk still satisfies the projected
  post-run 25 GB floor. Stop on any mismatch; do not reset another worktree.
- [ ] Do not modify the accepted B.1 generation; B.2 creates a separately
  content-addressed generation that references it.
- [ ] Stop if recovery would require changing S11 alpha, risk, indicators,
  signals, gate order, order behavior, or the controlled B.1 trace.
- [ ] Stop rather than claim Redis message transport is Nautilus cache
  persistence or a portable native snapshot.

## Planned platform paths

- Create `ntv4/validation/restart/__init__.py`.
- Create `ntv4/validation/restart/contracts.py`.
- Create `ntv4/validation/restart/registry.py`.
- Create `ntv4/validation/restart/journal.py`.
- Create `ntv4/validation/restart/control.py`.
- Create `ntv4/validation/restart/checkpoint.py`.
- Create `ntv4/validation/restart/replay.py`.
- Create `ntv4/validation/restart/reconcile.py`.
- Create `ntv4/validation/restart/process_harness.py`.
- Create `ntv4/validation/restart/publication.py`.
- Create `ntv4/validation/adapters/synthetic_restart.py`.
- Create `ntv4/validation/adapters/s11_restart.py`.
- Create `scripts/v4-m2b-restart-qualify.py`.
- Create tests under `tests/v4/m2b/restart/`.
- Modify `config/v4/fleet.lock.yaml`,
  `scripts/verify-v4-source-lock.py`, and `.github/workflows/ci.yml` only for
  exact B.2 bindings/gates.

No strategy-repository production code change is expected. If implementation
proves the accepted observer/on_save/on_load surface is insufficient, stop for
design review rather than adding an unplanned strategy mutation.

---

## Task 0: Revalidate accepted B.1 and create isolation

**Files:** None.

- [ ] Fetch and verify the accepted platform/strategy commits, trees, required
  checks, reviews, and source-lock canonical digest.
- [ ] Verify the chosen B.1 generation by recomputing request,
  data-requirements, dataset, instrument-set, generation, receipt, catalog, and
  trace hashes before any B.2 work.
- [ ] Record worktree and Docker inventories and choose unique task labels.
- [ ] Perform disk projection and create the isolated B.2 worktree only after
  it passes.
- [ ] Run the complete B.1 fixture contract unchanged as the starting GREEN.

**No commit.**

## Task 1: Define the generic restart envelope and complete journal union

**Files:**

- Create `ntv4/validation/restart/{__init__,contracts,journal}.py`.
- Create `ntv4/validation/restart/registry.py`.
- Create `tests/v4/m2b/restart/test_contracts.py`.
- Create `tests/v4/m2b/restart/test_journal.py`.
- Create `tests/v4/m2b/restart/test_registry.py`.

- [ ] Write RED tests for the exact generic restart envelope fields and an
  opaque schema-validated adapter projection.
- [ ] Define the envelope identity over the complete validated outer document,
  including the opaque adapter payload/schema/hash but excluding any derived
  ID field:

```text
restart_envelope_id = SHA256(
  "nt-v4-validation-restart-envelope/v1\0" ||
  JCS(restart_envelope_document)
)
```

  Write RED tests for the exact domain bytes, whole-document preimage,
  duplicate/noncanonical input, changed outer field, changed adapter payload,
  and supplied-ID mismatch.
- [ ] Write RED registry tests for versioned ID/factory lookup, duplicate and
  unknown IDs, raw import/entry-point rejection, projection schema/capability
  mismatch, and source-lock mismatch. Create only the fixed explicit registry
  mechanism here; adapters are registered in Tasks 4 and 5.
- [ ] Write RED tests for all journal variants: input/bar, order command, order
  event, fill, position transition, balance change, commission change, desired
  control, observer stage, and recovery decision.
- [ ] Require every durable record to contain canonical payload bytes/object,
  payload schema, recomputed payload hash, deterministic sequence/group ordinal,
  causation, and exact type-specific natural identity.
- [ ] Add identical identity/bytes success, same-identity/different-bytes
  failure, changed ordinal, missing/extra record, duplicate key, unknown field,
  and missing payload-blob failure tests.
- [ ] Implement only fixed outer contracts and registered payload validators;
  do not import an adapter or mention S11 fields.
- [ ] Run focused tests and Ruff, then commit.

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
python3 -m pytest -p no:cacheprovider -q \
  tests/v4/m2b/restart/test_contracts.py \
  tests/v4/m2b/restart/test_journal.py \
  tests/v4/m2b/restart/test_registry.py
ruff check --no-cache ntv4/validation/restart tests/v4/m2b/restart
git add -- ntv4/validation/restart tests/v4/m2b/restart
git commit -m "feat(v4): add generic restart and journal contracts"
```

## Task 2: Implement desired-control authority and atomic checkpoints

**Files:**

- Create `ntv4/validation/restart/control.py`.
- Create `ntv4/validation/restart/checkpoint.py`.
- Create `tests/v4/m2b/restart/test_control.py`.
- Create `tests/v4/m2b/restart/test_checkpoint.py`.

- [ ] Write RED tests for monotonic control versions, stale/conflicting
  versions, exact input-group boundaries, latest-authority precedence, and
  canonical payload hashing.
- [ ] Write RED tests for clean-group quiescence, journal/observer fsync before
  checkpoint, watermarks, allocator projections, incomplete checkpoint denial,
  and tampered hashes.
- [ ] Implement task-owned file authority with atomic replace/fsync; do not use
  Redis or PostgreSQL as canonical control/checkpoint truth.
- [ ] Prove checkpoint creation fails while callback/risk/execution queues or an
  observer stage sequence remain unsettled.
- [ ] Commit the control/checkpoint slice.

```bash
git add -- ntv4/validation/restart/control.py \
  ntv4/validation/restart/checkpoint.py \
  tests/v4/m2b/restart/test_control.py \
  tests/v4/m2b/restart/test_checkpoint.py
git commit -m "feat(v4): persist restart controls and checkpoints"
```

## Task 3: Separate fresh-state application from journal persistence dedupe

**Files:**

- Create `ntv4/validation/restart/replay.py`.
- Create `tests/v4/m2b/restart/test_replay_state_gate.py`.
- Create `tests/v4/m2b/restart/test_journal_persistence_sink.py`.
- Create `tests/v4/m2b/restart/test_interrupted_group.py`.

- [ ] Write a RED test where a durable order/fill/account prefix must advance a
  new engine exactly once while producing zero new journal appends.
- [ ] Write a RED test where the same delivery in the same reconstruction is
  intercepted before a second state mutation and before a second append.
- [ ] Write RED tests for interrupted groups at `intent_recorded`,
  `order_submitted`, `fill_recorded`, and `position_applied`.
- [ ] Implement `ReplayStateGate` with a per-reconstruction applied-identity
  set and exact sequence enforcement.
- [ ] Implement `JournalPersistenceSink` in verification mode for the durable
  prefix and append mode only for the missing deterministic suffix.
- [ ] Fail on different payloads, ordinal drift, missing expected records,
  unexpected records, or replay after a watermark gap.
- [ ] Commit after the focused replay suite is GREEN.

```bash
git add -- ntv4/validation/restart/replay.py \
  tests/v4/m2b/restart/test_replay_state_gate.py \
  tests/v4/m2b/restart/test_journal_persistence_sink.py \
  tests/v4/m2b/restart/test_interrupted_group.py
git commit -m "feat(v4): replay durable state exactly once"
```

## Task 4: Prove the kernel with a non-S11 restart adapter first

**Files:**

- Create `ntv4/validation/restart/process_harness.py`.
- Create `ntv4/validation/restart/reconcile.py`.
- Create `ntv4/validation/adapters/synthetic_restart.py`.
- Modify `ntv4/validation/restart/registry.py`.
- Modify `tests/v4/m2b/restart/test_registry.py`.
- Create `tests/v4/m2b/restart/test_synthetic_projection.py`.
- Create `tests/v4/m2b/restart/test_synthetic_process_restart.py`.
- Add small synthetic restart fixtures under
  `tests/v4/m2b/fixtures/restart/`.

- [ ] Before writing the adapter, write RED tests for a differently named
  minimal projection with no S11 `on_save` keys, no BTC, different readiness
  fields, and a different control payload.
- [ ] Write a RED uninterrupted reference, checkpoint, destroy-process, new
  operating-system process, prefix-replay, protected-load, reconcile, and resume
  test.
- [ ] Implement only the smallest synthetic restart adapter needed to make
  those tests pass; do not branch in the common restart kernel.
- [ ] Register `synthetic_restart/v1` in the explicit source registry only
  after RED unknown-ID coverage. Prove version/schema/capability/source-binding
  selection works without direct adapter imports in the harness or config.
- [ ] Implement the real generic process harness and reconciliation dispatcher
  now, before any S11 restart code. It accepts only the fixed restart envelope,
  registered adapter projection, accepted B.1 inputs, and generic lifecycle
  protocols; it may not import S11 or inspect adapter payload fields.
- [ ] Assert observer watermark, pipeline state, allocations, orders/fills,
  accounting, final state, and next IDs are identical.
- [ ] Add static tests proving generic restart modules contain no adapter/S11
  imports or field constants.
- [ ] Run the synthetic lifecycle through those actual generic modules and
  require GREEN before Task 5 creates any S11 restart code. Freeze the common
  harness/reconciliation interfaces at this boundary; later S11 needs are not
  permission to add strategy-shaped branches.
- [ ] Commit only after the full synthetic lifecycle is GREEN.

```bash
git add -- ntv4/validation/restart/process_harness.py \
  ntv4/validation/restart/reconcile.py \
  ntv4/validation/restart/registry.py \
  ntv4/validation/adapters/synthetic_restart.py \
  tests/v4/m2b/restart/test_registry.py \
  tests/v4/m2b/restart/test_synthetic_projection.py \
  tests/v4/m2b/restart/test_synthetic_process_restart.py \
  tests/v4/m2b/fixtures/restart
git commit -m "test(v4): prove strategy-neutral restart lifecycle"
```

## Task 5: Implement the source-locked S11 restart projection

**Files:**

- Create `ntv4/validation/adapters/s11_restart.py`.
- Modify `ntv4/validation/restart/registry.py`.
- Create `tests/v4/m2b/restart/test_s11_projection.py`.
- Create `tests/v4/m2b/restart/test_s11_protected_load.py`.
- Create `tests/v4/m2b/restart/test_s11_reconciliation.py`.
- Modify `tests/v4/m2b/restart/test_registry.py`.
- Modify `config/v4/fleet.lock.yaml`.
- Modify `scripts/verify-v4-source-lock.py`.
- Modify `tests/v4/test_source_lock.py`.

- [ ] Write RED tests for exact S11 `on_save` byte maps, buffer/readiness,
  position metadata, equity/peak/trailing, desired pause, recovery flag, and
  observer pipeline projection.
- [ ] Write RED registry coverage for absent `s11_ns4dca_restart/v1`, then add
  that exact ID/factory/schema/capability binding. Reject wrong B.1 target,
  source lock, projection version, or payload schema.
- [ ] Bind the S11 projection schema/config/source identities in the adapter and
  fleet validation target; do not add S11 fields to common contracts.
- [ ] Replay to a checkpoint, retain the replayed actor, capture protected state,
  call the pinned public `on_load` on that same actor, and require protected
  state and next allocators remain identical.
- [ ] Reconcile strategy position metadata with native/journal position truth.
  Missing/conflicting metadata must keep entries blocked.
- [ ] Fail the task for design review if the accepted public lifecycle cannot
  load without erasing replayed buffers or allocators; do not transfer partial
  state into a second actor.
- [ ] Commit the S11 adapter projection and focused tests.

```bash
git add -- ntv4/validation/adapters/s11_restart.py \
  ntv4/validation/restart/registry.py \
  tests/v4/m2b/restart/test_registry.py \
  tests/v4/m2b/restart/test_s11_projection.py \
  tests/v4/m2b/restart/test_s11_protected_load.py \
  tests/v4/m2b/restart/test_s11_reconciliation.py \
  config/v4/fleet.lock.yaml scripts/verify-v4-source-lock.py \
  tests/v4/test_source_lock.py
git commit -m "feat(v4): add source-locked S11 restart projection"
```

## Task 6: Build the fresh-process harness and required scenarios

**Files:**

- Create `tests/v4/m2b/restart/test_s11_process_restart.py`.
- Create `tests/v4/m2b/restart/test_readiness_failures.py`.
- Create `tests/v4/m2b/restart/test_pause_and_exit.py`.
- Add small S11 scenario fixtures under
  `tests/v4/m2b/fixtures/restart/s11/`.

- [ ] Write every S11 scenario below as a RED test against the already-GREEN
  generic process harness before adding its S11 scenario wiring/fixtures.
- [ ] Launch restart legs as separate operating-system processes with explicit
  immutable input/output roots; never rely on a Python object surviving.
- [ ] Implement and test restart before warmup, immediately after warmup, no
  position, open position with peak/trailing, and entry/exit submission/fill
  boundaries.
- [ ] Test missing/stale pair and reference streams based on adapter roles, not
  generic BTC or 5m/1h constants.
- [ ] Test identical/conflicting duplicates, out-of-order inputs, saved-state
  schema tamper, desired-control version conflicts, and metadata/native cache
  disagreement.
- [ ] Prove paused entries remain blocked after restart while risk exits remain
  available.
- [ ] Compare uninterrupted and restarted decisions, traces, orders, fills,
  positions, accounting, final projection, and next allocators byte-exactly.
- [ ] Commit the S11 scenario suite and fixtures.

```bash
git add -- tests/v4/m2b/restart/test_s11_process_restart.py \
  tests/v4/m2b/restart/test_readiness_failures.py \
  tests/v4/m2b/restart/test_pause_and_exit.py \
  tests/v4/m2b/fixtures/restart/s11
git commit -m "test(v4): prove S11 restart and readiness equivalence"
```

## Task 7: Add atomic B.2 publication without mutating B.1

**Files:**

- Create `ntv4/validation/restart/publication.py`.
- Create `tests/v4/m2b/restart/test_publication.py`.

- [ ] Write RED tests proving every B.2 generation binds one immutable B.1
  generation plus journal payload bytes, controls, checkpoints, reference and
  restarted traces, adapter projection schema, and scenario results.
- [ ] Define the exact `nt-v4-validation-restart-commit-body/v1` preimage with
  only: schema version, accepted B.1 generation ID, restart envelope ID,
  journal/control/checkpoint manifest hashes, reference/restarted trace hashes,
  adapter projection schema hash, scenario-summary hash, and a complete ordered
  file SHA-256/size inventory. Define
  `b2_generation_id = SHA256("nt-v4-validation-restart-generation/v1\0" ||
  JCS(commit_body))`.
- [ ] Write RED tests for the exact B.1-generation binding, domain separator and
  preimage, same-device staging, complete inventory/fsync, commit-marker-last,
  atomic rename, destination-parent fsync, idempotent retry, and
  collision/tamper denial.
- [ ] Recompute `restart_envelope_id` from the complete canonical envelope using
  the Task 1 formula immediately before forming the commit body. Reject a
  supplied/stored ID mismatch; never trust an adapter-provided envelope ID.
- [ ] Implement `restart/publication.py` only as a B.2 manifest/domain adapter
  over the accepted `ntv4.validation.publication` atomic publisher. Do not copy
  or fork locking, staging, fsync, rename, or committed-generation logic.
- [ ] Prove B.2 cannot append to or rewrite any B.1 path.
- [ ] Commit publication code/tests.

```bash
git add -- ntv4/validation/restart/publication.py \
  tests/v4/m2b/restart/test_publication.py
git commit -m "feat(v4): publish immutable restart qualification"
```

## Task 8: Exercise existing PostgreSQL/Redis boundaries only if required

**Files:** None. This task may start and remove only exact task-labeled
disposable resources; it performs no source-controlled file or configuration
mutation and has no commit.

- [ ] First prove all canonical recovery with task-owned files and native
  in-process state. PostgreSQL/Redis are projections/transports only.
- [ ] If existing reconciliation readers require PostgreSQL, create a unique
  disposable Compose project/network/volume, populate only from the accepted
  B.1 fixture/generation, and assert explicit Spot market type.
- [ ] If message transport must be characterized, use a task-owned disposable
  Redis instance and prove deleting it does not remove canonical restart truth.
- [ ] Run with `--pull never --no-build` against already approved local images,
  or stop for separate build authority. Do not use production DSNs or mounts.
- [ ] Inventory resources before/after and remove only exact task labels after
  tests; retain qualification evidence.
- [ ] If no reader/transport test needs these services, record `not_required`
  with evidence rather than starting containers gratuitously.
- [ ] If exercising a required reader/transport would need any file or config
  change, stop. Amend and independently review this plan with exact paths,
  RED/GREEN tests, staging, and commit boundary before proceeding; do not infer
  mutation authority from this optional task.

**No commit.**

## Task 9: Add the B.2 CLI and fixture CI contract

**Files:**

- Create `scripts/v4-m2b-restart-qualify.py`.
- Create `tests/v4/m2b/restart/test_cli.py`.
- Modify `.github/workflows/ci.yml`.
- Modify `tests/v4/m2b/test_ci_contract.py`.

- [ ] Before CLI/workflow implementation, write RED tests for absent
  `verify-input`, `reference`, `checkpoint`, `resume`, `compare`, and `qualify`
  commands; exact shared numeric outcomes; network/production-path denial; and
  the extended fixture job.
- [ ] Implement those subcommands using the accepted shared numeric outcome
  mapping. Exercise every code, single-class aggregation, mixed-class `10`,
  and unexpected `70`; restart/readiness mismatches are exactly `9`.
- [ ] Require explicit accepted B.1 generation and scenario manifest; reject
  production paths, raw imports, strategy overrides, or network requests.
- [ ] Require one versioned `restart_projection_id` resolved only through the
  source-controlled restart registry. Add CLI RED tests for unknown/duplicate
  ID, import path/entry point, schema/capability mismatch, and source-lock drift.
- [ ] Require `qualify` to emit only a canonical external
  `candidate_unreviewed` result. CLI tests must prove this candidate, an absent
  review, an assigned-but-incomplete review, or a failed review cannot produce
  checked success; sealing reviewed evidence belongs only to Task 11.
- [ ] Extend `m2b-fixture-contract` with synthetic and small S11 restart cases.
  It must remain network-free and state `external_restart_qualified=false`.
- [ ] Keep all ordinary required CI lanes active and exact action/dependency
  pins intact.
- [ ] Commit CLI/workflow tests after local GREEN.

```bash
git add -- scripts/v4-m2b-restart-qualify.py \
  tests/v4/m2b/restart/test_cli.py .github/workflows/ci.yml \
  tests/v4/m2b/test_ci_contract.py
git commit -m "ci(v4): add modular restart qualification gate"
```

## Task 10: Bind source/projection schemas and run full qualification

**Files:**

- Modify `config/v4/fleet.lock.yaml`.
- Modify `scripts/verify-v4-source-lock.py` only if the approved schema needs a
  B.2 material category.
- Modify `tests/v4/test_source_lock.py`.

- [ ] First add RED source-binding tests for the B.2 material category and for
  an explicitly unreviewed qualification state. It must reject a changed B.1
  generation, envelope, payload, journal identity, projection schema, control,
  scenario result, or summary hash, and it must never treat
  `candidate_unreviewed` as accepted evidence.
- [ ] Add hashes for every generic restart module/schema/test, synthetic
  projection, S11 projection, CLI/workflow, and exact accepted B.1 authority.
- [ ] Add the remaining hermetic positive/tamper fixtures before changing the
  verifier; witness RED for each new evidence class, then implement the minimum
  verifier support.
- [ ] Run all required scenarios against the accepted B.1 generation with
  network disabled and publish one immutable B.2 qualification generation.
- [ ] Independently recompute every content ID/hash and compare reference versus
  restarted outputs.
- [ ] Make `qualify` emit only an external canonical
  `restart-qualification.candidate.json` with status `candidate_unreviewed`.
  It binds accepted B.1/B.2 generation IDs, scenarios, source/schema IDs,
  journal/control/checkpoint/projection identities, reference/restarted trace
  and state hashes, disposable-resource status, and disk measurements, but it
  cannot satisfy acceptance or claim independent review.
- [ ] Commit the source/projection schema and explicit unreviewed-state binding;
  do not commit the candidate, journals, or large traces:

```bash
git add -- config/v4/fleet.lock.yaml scripts/verify-v4-source-lock.py \
  tests/v4/test_source_lock.py
git commit -m "chore(v4): bind modular restart qualification schemas"
```

## Task 11: Final review, exact-SHA CI, and stop gate

**Files:**

- Create
  `docs/sys_docs/_evidence/v4-m2b2/restart-qualification.json`.
- Create `tests/v4/m2b/restart/test_qualification_evidence.py`.
- Modify `config/v4/fleet.lock.yaml`.
- Update `SESSION_MEMORY.md` and `CHANGELOG.md`; update project memory outside
  Git only after the repository ledger is stable.

- [ ] Have a fresh independent qualification reviewer recompute the frozen
  external candidate and inspect every scenario/result identity. Persist a
  completed external review record with candidate hash, reviewer identity,
  verdict, checks, and timestamp; reviewer assignment alone is insufficient.
- [ ] Add `test_qualification_evidence.py` and witness RED because the sealed
  result/fleet binding are absent. Seal the checked success artifact only from
  the unchanged candidate plus completed successful review record; bind both
  hashes, reviewer identity/verdict, and every candidate field.
- [ ] Refresh the fleet binding and make the positive checked-evidence test
  GREEN while all unreviewed/failed/tampered negative tests remain GREEN.
- [ ] Commit only the exact reviewed result, positive test, fleet refresh, and
  stable ledgers:

```bash
git add -- docs/sys_docs/_evidence/v4-m2b2/restart-qualification.json \
  tests/v4/m2b/restart/test_qualification_evidence.py \
  config/v4/fleet.lock.yaml SESSION_MEMORY.md CHANGELOG.md
git commit -m "docs(v4): bind reviewed M2B restart qualification evidence"
```

- [ ] Freeze the candidate and run all B.1+B.2 focused tests, affected ordinary
  regression tests, source verifier, expected release denial, Ruff, compile,
  shell syntax, duplicate-safe JSON/YAML parsing, `git diff --check`, resource
  inventory, cache scan, and disk check.
- [ ] Obtain independent specification/correctness and security/provenance
  reviews. Resolve every Critical/Important finding with TDD and rerun the full
  exact gate.
- [ ] If either final review changes a checked byte, repeat qualification
  candidate/review/seal rather than relabeling stale evidence; otherwise record
  the unchanged exact evidence-commit SHA.
- [ ] Push only with separate Git authorization; verify remote exact SHA and
  all required CI checks.
- [ ] Do not create/merge a PR without separate authorization and independent
  repository review.
- [ ] Stop at the next approval gate. Do not start V4-2C, deployment, release,
  live/paper exchange work, or production migration.

---

## B.2 completion evidence

The handoff must include accepted B.1 and B.2 generation IDs, source commits and
trees, changed-path inventory, plan/spec hashes, test counts, exact CI run/check
IDs, scenario matrix, checkpoint/journal/control/projection schema hashes,
reference/restarted trace and final-state hashes, disposable-resource
inventory/cleanup, disk measurements, independent review verdicts, and explicit
confirmation that no exchange credential, production service/database/data,
release, image, wheel, deployment, or V4-2C action was used.
