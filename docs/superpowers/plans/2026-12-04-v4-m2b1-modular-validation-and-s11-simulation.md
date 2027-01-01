# V4-2B.1 Modular Validation Kernel and S11 Simulation Implementation Plan

> **Execution instruction (amended 2026-12-06):** Execute in isolated
> worktrees under the approved
> [`2026-12-06 trusted-source/completion/GitHub-sync amendment`](2026-12-06-v4-m2b1-trusted-source-completion-and-github-sync-amendment.md).
> The user has authorized scoped local commits and normal non-force pushes of
> the two reviewed `codex/...` feature branches after offline closeout. This
> still does not authorize Task 13's external P1Y download, a pull request,
> merge, protected/default-branch update, tag, release, deployment, credential
> use, production access, or V4-2B.2.

**Goal:** Build a reusable, strategy-neutral validation kernel and qualify S11
as its first source-locked adapter using configurable public Binance Spot data,
native NautilusTrader catalog/backtest APIs, and exact decision/accounting
traces.

**Architecture:** The platform owns fixed contracts, canonical identities,
provider orchestration, acquisition, publication, catalog materialization,
simulation, and trace verification. Provider adapters own provider symbol,
interval, endpoint, and artifact semantics. Strategy adapters own universe,
requirements, indicators, signals, gates, engine settings, and payload schemas.
The real strategy actor evaluates each component exactly once; a non-returning
observer records already-computed results. A synthetic non-S11 adapter and
fixture provider prove that the kernel contains no S11, BTC, USDT, 5m/1h,
ten-signal, or gate-order assumptions.

**Tech stack:** Python 3.12, NautilusTrader `1.224.0`, pytest, Ruff, RFC 8785
JCS-compatible canonical JSON, Binance public Spot archive/checksum and public
REST endpoints, `ParquetDataCatalog`, Git/GitHub Actions.

**Normative design:**
`docs/superpowers/specs/2026-12-04-v4-m2b-s11-reuse-first-validation-design.md`
at the exact reviewed SHA recorded in the planning handoff, as narrowly amended
by
`docs/superpowers/plans/2026-12-06-v4-m2b1-trusted-source-completion-and-github-sync-amendment.md`.

---

## Non-negotiable boundaries

- [ ] Work only on `V4-2B.1`; do not start B.2, V4-2C, release, deployment, or
  production work.
- [ ] Use public market-data endpoints only. Do not read exchange credentials,
  user data, account data, production DSNs, or production services.
- [ ] Preserve the strategy behavior oracle at
  `69db9b679cea0276ddbf13fb6698cf4cd9ca93fa`. Any observation overlay must be a
  separately identified, behavior-neutral descendant with an exact allowed
  diff.
- [ ] Do not hard-code 155, 156, BTC, a symbol list, dates, 5m/1h, signal
  names/count, gate order, thresholds, or S11 defaults in generic modules.
- [ ] The selected actor is the sole calculation and decision state owner.
  Validation code must not calculate an indicator, signal, or gate a second
  time during simulation.
- [ ] Full data remains outside Git. Only fixtures, schemas, manifests,
  summaries, receipts/digests, and reviewed evidence may be committed.
- [ ] Treat adapter/provider implementations as trusted, reviewed,
  source-locked project code. The registry is a symbolic allowlist and integrity
  control, not a same-process Python sandbox. Do not accept configuration-supplied
  imports/code, and do not expand speculative runtime object-graph hardening.
- [ ] Report the exact completion state: `development_complete`,
  `external_qualification_complete`, or `release_eligible`. Task 13 blocks the
  latter two states, not fixture-based development completion or feature-branch
  sync.
- [ ] Stop before creating worktrees or downloading if free bytes are below
  `25,000,000,000`, or if projected post-run headroom cannot retain that floor.
- [ ] Use `apply_patch` for source-controlled file changes and exact-path
  staging. The coordinating implementation agent is the sole Git writer.

## Planned repositories and paths

Platform repository (`Nautilus_Trader_V3`):

- Create `ntv4/__init__.py`.
- Create `ntv4/validation/__init__.py`.
- Create `ntv4/validation/contracts.py`.
- Create `ntv4/validation/canonical.py`.
- Create `ntv4/validation/config.py`.
- Create `ntv4/validation/registry.py`.
- Create `ntv4/validation/outcomes.py`.
- Create `ntv4/validation/window.py`.
- Create `ntv4/validation/coverage.py`.
- Create `ntv4/validation/acquisition.py`.
- Create `ntv4/validation/normalization.py`.
- Create `ntv4/validation/dataset.py`.
- Create `ntv4/validation/publication.py`.
- Create `ntv4/validation/catalog.py`.
- Create `ntv4/validation/observer.py`.
- Create `ntv4/validation/trace.py`.
- Create `ntv4/validation/simulation.py`.
- Create `ntv4/validation/comparison.py`.
- Create `ntv4/validation/providers/__init__.py`.
- Create `ntv4/validation/providers/binance_spot_public.py`.
- Create `ntv4/validation/providers/fixture_public.py`.
- Create `ntv4/validation/adapters/__init__.py`.
- Create `ntv4/validation/adapters/s11_ns4dca.py`.
- Create `ntv4/validation/adapters/synthetic.py`.
- Create `ntv4/marketdata/__init__.py`.
- Create `ntv4/marketdata/binance_public.py`.
- Modify `ops/binance-data-updater/scripts/binance_fetcher.py` only through a
  behavior-preserving shared-client extraction.
- Create `config/v4/validation/s11.yaml`.
- Create `config/v4/validation/upstream/binance-public.lock.json`.
- Create `scripts/v4-m2b-validate.py`.
- Create `scripts/v4-m2b-p1y-qualification.py`.
- Modify `config/v4/fleet.lock.yaml`.
- Modify `scripts/verify-v4-source-lock.py`.
- Modify `.github/workflows/ci.yml`.
- Create tests under `tests/v4/m2b/` and small fixtures under
  `tests/v4/m2b/fixtures/`.
- Add checked evidence only after the external qualification succeeds.

The checked external result path is
`docs/sys_docs/_evidence/v4-m2b1/m2b-p1y-qualification.json`. Raw archives,
REST bodies, catalogs, and large traces remain outside Git.

Strategy repository (`Nautilus_Strategies`):

- Create `strategies/shared/validation_observer.py`.
- Modify
  `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py` only at
  already-computed stage boundaries.
- Create `tests/test_s11_validation_observer.py`.

If fresh inspection proves a listed path or public API is wrong, stop and amend
the plan; do not invent a parallel layout during implementation.

## Shared CLI outcome contract

All B.1 and B.2 entry points import one mapping from
`ntv4.validation.outcomes`; scripts may not define private exit codes:

| Code | Stable outcome |
| ---: | --- |
| `0` | success |
| `2` | invalid configuration, window, or universe |
| `3` | source identity or binding mismatch |
| `4` | acquisition or public-network unavailable |
| `5` | checksum or source-artifact mismatch |
| `6` | timestamp, OHLCV, duplicate, normalization, or coverage failure |
| `7` | catalog materialization or inventory mismatch |
| `8` | simulation, golden, trace, or comparison-generation mismatch |
| `9` | restart or readiness mismatch |
| `10` | aggregate required-item failure spanning two or more nonzero classes |
| `70` | internal or unexpected failure |

One failed required child returns its class. Two or more distinct expected
classes return `10`; any unexpected exception returns `70`. Aggregate success
is impossible while any required child failed. Tests must exercise every code,
single-class aggregation, mixed-class aggregation, and unexpected exceptions.

---

## Task 0: Revalidate authority, storage, and isolation

**Files:** None.

- [ ] Record current UTC time, platform/strategy remotes, remote refs, commit
  trees, worktree inventory, status, and `df -B1` output in task evidence.
- [ ] Fetch both repositories without modifying a checkout and verify the
  approved behavior commit/tree and platform base are locally available.
- [ ] Verify the strategy behavior files and config still match the hashes in
  the approved specification.
- [ ] Resolve and record immutable upstream convention evidence before coding:
  the exact public `binance/binance-public-data` commit/tree and relevant blob
  hashes, plus HTTPS response-byte hashes, retrieval timestamps, media types,
  and canonical URLs for the public Spot kline/API documentation used. Store
  the preflight record outside the repository; Task 5 seals its reviewed small
  binding at `config/v4/validation/upstream/binance-public.lock.json`. Large
  response bytes remain content-addressed outside Git. Stop if the evidence
  cannot be fetched or reconciled with the sealed specification.
- [ ] Use public HEAD requests or archive indexes to estimate ZIP bytes; include
  all three worktrees below and apply a conservative
  expansion/catalog/staging multiplier before proving the 25 GB post-run floor
  and allowing any data GET.
- [ ] Create three isolated worktrees only after both gates pass:

```bash
git -C <platform-root> worktree add -b codex/nt-v4-m2b1-validation \
  <isolated-platform-root> <fresh-platform-main-sha>
git -C <strategy-root> worktree add -b codex/nt-v4-m2b1-observer \
  <isolated-strategy-root> 69db9b679cea0276ddbf13fb6698cf4cd9ca93fa
git -C <strategy-root> worktree add -b codex/nt-v4-m2b1-deployed-observer \
  <isolated-deployed-strategy-root> 0aa85dae7a3764c57eda2b80b9249b105c8dabec
```

- [ ] Recheck all three worktrees are clean, non-overlapping, on the exact
  intended base commits/trees, and have no path/branch/resource collision.
- [ ] Stop on remote drift, dirty overlap, missing objects, insufficient disk,
  or an unexpectedly advanced strategy lineage that makes the exact overlay
  unsafe.

**No commit.**

## Task 1: Install the approved planning authority

**Platform files:**

- Create `docs/superpowers/specs/2026-12-04-v4-m2b-s11-reuse-first-validation-design.md`.
- Create `docs/superpowers/plans/2026-12-04-v4-m2b1-modular-validation-and-s11-simulation.md`.
- Create `docs/superpowers/plans/2026-12-04-v4-m2b2-modular-restart-readiness.md`.
- Create `docs/superpowers/startup/v4-m2b/PROJECT_STARTUP_RECORD.md`.
- Create `docs/superpowers/startup/v4-m2b/RISK_SNAPSHOT.md`.
- Create `docs/superpowers/startup/v4-m2b/INITIAL_EXECUTION_CHECKLIST.md`.
- Create `tests/v4/m2b/test_planning_authority.py`.

- [ ] Write the planning-authority test first and witness RED because the exact
  reviewed files/hashes are not installed in the isolated worktree.
- [ ] Copy the exact independently reviewed planning bytes, not a reconstructed
  summary.
- [ ] Make `tests/v4/m2b/test_planning_authority.py` pin every planning SHA-256
  and state
  `implementation_authorized=true` only after the separate execution approval.
- [ ] Run the focused document/hash test and `git diff --check`.
- [ ] Commit only these authority files.

```bash
git add -- docs/superpowers/specs docs/superpowers/plans \
  docs/superpowers/startup/v4-m2b \
  tests/v4/m2b/test_planning_authority.py
git commit -m "docs(v4): install approved M2B modular validation authority"
```

## Task 2: Build fixed common contracts, canonical encoding, and registries

**Platform files:**

- Create `ntv4/__init__.py`.
- Create
  `ntv4/validation/{__init__,contracts,canonical,config,registry,outcomes}.py`.
- Create `tests/v4/m2b/test_contracts.py`.
- Create `tests/v4/m2b/test_canonical.py`.
- Create `tests/v4/m2b/test_config.py`.
- Create `tests/v4/m2b/test_registry.py`.
- Create `tests/v4/m2b/test_outcomes.py`.

- [ ] Write RED tests for frozen `DataRequirements`, provider selector,
  `SimulationRequirements`, observation envelope, instrument-set, and tagged
  trace unions.
- [ ] Write separate RED schema tests for
  `IndicatorPipelineDescriptor` (input streams, warmup, configuration digest,
  ordered feature IDs, output schema, implementation identity),
  `SignalPipelineDescriptor` (required feature IDs, ordered signal IDs,
  priority/fallback semantics, configuration digest, output schema,
  implementation identity), and `EntryGatePipelineDescriptor` (ordered gate
  IDs, typed dependencies, `PASS`/`BLOCK`/`NOT_APPLICABLE` outcome schema,
  final-decision schema, actor implementation identity). Reject a generic
  catch-all component descriptor.
- [ ] Require one fixed common `DataRequirements` shape plus separately hashed
  provider selector and strategy extension payloads.
- [ ] Write RED tests for duplicate keys, noncanonical decimals/timestamps,
  unknown fields, unresolved references, capability mismatches, and bad payload
  hashes.
- [ ] Write RED tests proving registry configuration rejects Python import
  paths, entry points, duplicate IDs, and unknown IDs.
- [ ] Write RED tests for every numeric outcome in the shared table above,
  single-class aggregation, mixed-class `10`, success-with-failed-child denial,
  and unexpected `70`.
- [ ] Implement the smallest frozen dataclasses/protocols and strict validators.
- [ ] Implement canonical JCS bytes, length-prefixed stream hashing, decimal and
  unsigned-integer grammars, and domain-separated IDs.
- [ ] Register factories explicitly in source; do not add dynamic discovery.
- [ ] Run:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
python3 -m pytest -p no:cacheprovider -q \
  tests/v4/m2b/test_contracts.py \
  tests/v4/m2b/test_canonical.py \
  tests/v4/m2b/test_config.py \
  tests/v4/m2b/test_registry.py \
  tests/v4/m2b/test_outcomes.py
ruff check --no-cache ntv4 tests/v4/m2b
```

- [ ] Commit the common kernel contract slice.

```bash
git add -- ntv4 tests/v4/m2b/test_contracts.py \
  tests/v4/m2b/test_canonical.py tests/v4/m2b/test_config.py \
  tests/v4/m2b/test_registry.py tests/v4/m2b/test_outcomes.py
git commit -m "feat(v4): add strategy-neutral validation contracts"
```

## Task 3: Extract the proven public Binance client without behavior drift

**Platform files:**

- Create `ntv4/marketdata/{__init__,binance_public}.py`.
- Modify `ops/binance-data-updater/scripts/binance_fetcher.py`.
- Create `tests/v4/m2b/test_binance_public_client.py`.
- Create `tests/v4/m2b/test_existing_updater_compatibility.py`.

- [ ] Characterize existing Spot discovery, symbol resolution, pagination,
  retry/backoff, progress guard, final-bar filtering, and OHLCV output using a
  scripted fake HTTP transport.
- [ ] Record RED for the absent shared module before moving any implementation.
- [ ] Extract only credential-free low-level public client behavior to
  `ntv4.marketdata.binance_public`; keep the existing updater's callable names
  and return/error behavior through thin compatibility wrappers.
- [ ] Prove existing updater tests/characterization remain byte-equivalent.
- [ ] Do not make the operational updater adopt the validation pipeline's
  fail-closed aggregate policy; that stricter policy belongs to the provider
  adapter in Task 5.
- [ ] Run the focused tests plus all pre-existing updater tests discovered by
  `rg`, then Ruff on changed Python paths.
- [ ] Commit the behavior-preserving extraction.

```bash
git add -- ntv4/marketdata \
  ops/binance-data-updater/scripts/binance_fetcher.py \
  tests/v4/m2b/test_binance_public_client.py \
  tests/v4/m2b/test_existing_updater_compatibility.py
git commit -m "refactor(data): share credential-free Binance client"
```

## Task 4: Implement configurable windows, exact coverage, and disk preflight

**Platform files:**

- Create `ntv4/validation/window.py`.
- Create `ntv4/validation/coverage.py`.
- Create `tests/v4/m2b/test_window.py`.
- Create `tests/v4/m2b/test_coverage.py`.
- Create `tests/v4/m2b/test_disk_preflight.py`.

- [ ] Write RED tests for explicit versus `P1Y` mutual exclusion, leap-day
  resolution, UTC-only boundaries, configurable dates, settle buffer, and
  adapter-provided cutoff alignment.
- [ ] Write RED tests using 15m and non-5m/1h streams before implementing the
  slot formula.
- [ ] Write RED tests for pre-listing evidence, exact missing slots, identical
  versus conflicting duplicates, and forming bars.
- [ ] Implement generic window/coverage logic using only fixed common
  requirements, never provider interval strings.
- [ ] Implement HEAD/estimate/free-space preflight with explicit projected
  staging, final-generation, and safety-floor values.
- [ ] Run focused tests and commit.

```bash
git add -- ntv4/validation/window.py ntv4/validation/coverage.py \
  tests/v4/m2b/test_window.py tests/v4/m2b/test_coverage.py \
  tests/v4/m2b/test_disk_preflight.py
git commit -m "feat(v4): add configurable windows and exact coverage"
```

## Task 5: Add generic acquisition/normalization, provider adapters, and publication

**Platform files:**

- Create `ntv4/validation/acquisition.py`.
- Create `ntv4/validation/normalization.py`.
- Create `ntv4/validation/dataset.py`.
- Create `ntv4/validation/providers/{__init__,binance_spot_public,fixture_public}.py`.
- Create `ntv4/validation/publication.py`.
- Create `config/v4/validation/upstream/binance-public.lock.json`.
- Create `tests/v4/m2b/test_acquisition.py`.
- Create `tests/v4/m2b/test_normalization.py`.
- Create `tests/v4/m2b/test_dataset_identity.py`.
- Create `tests/v4/m2b/test_upstream_binding.py`.
- Create `tests/v4/m2b/test_provider_contract.py`.
- Create `tests/v4/m2b/test_binance_archive.py`.
- Create `tests/v4/m2b/test_rest_repair.py`.
- Create `tests/v4/m2b/test_publication.py`.
- Create small ZIP/checksum/REST fixtures under `tests/v4/m2b/fixtures/`.

- [ ] Write RED coordinator tests proving `acquisition.py` accepts only the
  canonical fixed `DataRequirements`, generic window/storage policy, and a
  registered provider ID. It must not accept strategy YAML, an import path,
  provider symbols, interval tokens, endpoint fragments, or the opaque
  strategy extension.
- [ ] Write RED tests proving a provider sees the fixed common view and its own
  selector payload but cannot access the strategy extension. First make the
  fixture provider plan/fetch a non-USDT instrument and 15m stream through the
  unchanged generic coordinator; do not special-case it in coordinator,
  normalizer, dataset identity, publication, or catalog code.
- [ ] Write Binance RED tests for exact archive URL grammar, redirect/host/path
  denial, `.CHECKSUM` grammar, verify-before-extract, ZIP member safety,
  monthly/daily/REST precedence, retry classification, and raw response-byte
  retention.
- [ ] Write RED normalization tests for documented millisecond/microsecond
  detection, open/close source-unit agreement, exact inclusive-close
  validation, interval alignment, `ts_event=o_ns+D_ns`, `ts_init=ts_event`,
  positive/consistent OHLCV, forming bars, row ordering, and provenance. Raw
  Binance decoding/unit selection stays in the Binance adapter; generic
  `normalization.py` validates and canonicalizes the provider-produced common
  candidate without knowing Binance tokens.
- [ ] Write RED dataset tests for identical logical-row dedupe versus conflict,
  canonical normalized-bar bytes, numeric series ordering, uint64 length
  prefixes, `row_stream_sha256`, empty/duplicate-key denial, exact
  `dataset_content_document`, and domain-separated `dataset_content_id`.
- [ ] Write RED tests that the upstream lock has one exact public-data
  commit/tree/blob set and immutable API-document retrieval evidence, and that
  a changed URL, response hash, commit, or convention fails source binding.
- [ ] Implement the smallest generic acquisition coordinator, canonical
  normalizer, and logical dataset builder. Provider URL/symbol/interval,
  archive/listing, timestamp-unit detection, and REST behavior remain inside
  the registered provider adapter.
- [ ] Implement `binance_spot_public/v1` using the shared public REST client and
  the sealed upstream binding; all unresolved items aggregate to a nonzero
  shared outcome code.
- [ ] Write RED tests for request lock contention, interrupted staging,
  canonical receipt, fsync/atomic rename, idempotent retry, and tampered commit
  marker.
- [ ] Add RED lifecycle tests for same-device staging; finalized/fsynced catalog
  inventory; a capability-scoped, read-only internal staging handle; denial of
  staging to external/general readers; catalog immutability while simulation
  runs; trace finalization after catalog reads; exact generation preimage;
  commit-marker-last; atomic rename; and destination-parent fsync.
- [ ] Implement single-root content-addressed publication. Acquisition,
  normalization, catalog, and trace all remain under one task-owned staging
  root. The simulation may read only the finalized catalog through the internal
  read-only staging handle; no external reader may observe staging. Publish
  exactly once, after the trace/inventory are final, and never mutate a
  committed generation.
- [ ] Run all acquisition/publication tests offline using fixtures.
- [ ] Commit this slice.

```bash
git add -- ntv4/validation/acquisition.py \
  ntv4/validation/normalization.py ntv4/validation/dataset.py \
  ntv4/validation/providers ntv4/validation/publication.py \
  config/v4/validation/upstream/binance-public.lock.json \
  tests/v4/m2b/test_acquisition.py \
  tests/v4/m2b/test_normalization.py \
  tests/v4/m2b/test_dataset_identity.py \
  tests/v4/m2b/test_upstream_binding.py \
  tests/v4/m2b/test_provider_contract.py \
  tests/v4/m2b/test_binance_archive.py tests/v4/m2b/test_rest_repair.py \
  tests/v4/m2b/test_publication.py tests/v4/m2b/fixtures
git commit -m "feat(v4): add verified public-data acquisition"
```

## Task 6: Materialize and verify the native Nautilus catalog

**Platform files:**

- Create `ntv4/validation/catalog.py`.
- Create `tests/v4/m2b/test_catalog.py`.
- Create `tests/v4/m2b/test_instrument_set.py`.

- [ ] Write RED tests for generic instrument envelopes, provider metadata,
  strategy overrides, and missing filter/precision failures.
- [ ] Write RED tests for multiple durations including the synthetic 15m case,
  deterministic row order, `BarDataWrangler` close-exclusive timestamps,
  catalog inventory hashes, idempotency, and tampering.
- [ ] Implement catalog materialization using pinned public Nautilus APIs.
- [ ] Before simulation, finalize and fsync the staging receipt/catalog
  inventory, verify every hash, obtain the capability-scoped read-only staging
  handle from Task 5, and prove catalog bytes cannot change while that handle
  exists. General readers still require a committed generation and reject
  staging.
- [ ] Run focused tests with network disabled and commit.

```bash
git add -- ntv4/validation/catalog.py \
  tests/v4/m2b/test_catalog.py tests/v4/m2b/test_instrument_set.py
git commit -m "feat(v4): materialize verified Nautilus catalogs"
```

## Task 7: Add a reusable non-returning observer to the strategy repository

**Strategy files:**

- Create `strategies/shared/validation_observer.py`.
- Modify `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py`.
- Create `tests/test_s11_validation_observer.py`.

- [ ] Write RED tests for default-disabled observation, immutable envelopes,
  stage ordering, no return channel, no state mutation, and exactly one stage
  sequence per real `_check_entry` evaluation.
- [ ] Add the smallest shared observer protocol/no-op helper usable by later
  strategies. It must not import the platform repository.
- [ ] Add S11 calls only after existing values are computed and at existing
  branch/gate outcomes. Do not move, copy, reorder, or re-evaluate indicators,
  signals, gates, sizing, or orders.
- [ ] Run an enabled-versus-disabled characterization fixture and require
  byte-identical orders, fills, actor projection, and final state.
- [ ] Run the affected S11 tests plus the exact strategy CI gate; use no live
  runner, venue, credential, or DSN.
- [ ] Commit exact strategy paths, request independent review, and only after a
  separate Git authorization push the feature branch for exact-SHA CI.
- [ ] A protected merge, if separately approved, must retain the exact behavior
  base and produce a recorded validation-overlay commit/tree. If that cannot be
  proven, stop and keep platform finalization blocked.

```bash
git add -- strategies/shared/validation_observer.py \
  strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py \
  tests/test_s11_validation_observer.py
git commit -m "feat(validation): expose behavior-neutral strategy observation"
```

## Task 8: Implement synthetic and S11 adapters plus source locking

**Amended threat model:** The factories in this task are trusted reviewed
project code bound by repository/file/config identities. The blocking registry
contract is the explicit versioned allowlist, rejection of unknown/duplicate
IDs and configuration-supplied executable references, exact source-lock
matching, import neutrality, and declared fresh-product behavior in a clean CLI
process. Existing additional same-process tamper checks are defense-in-depth:
do not expand them or let speculative mutations of trusted interpreter state
create new acceptance gates. Apply the bounded-finding rules in the 2026-12-06
amendment.

**Platform files:**

- Create `ntv4/validation/adapters/{__init__,synthetic,s11_ns4dca}.py`.
- Modify `ntv4/validation/registry.py`.
- Modify `config/v4/fleet.lock.yaml`.
- Modify `scripts/verify-v4-source-lock.py`.
- Create `tests/v4/m2b/test_synthetic_adapter.py`.
- Create `tests/v4/m2b/test_s11_adapter.py`.
- Create `tests/v4/m2b/test_import_boundaries.py`.
- Modify `tests/v4/test_source_lock.py`.

- [ ] Write static RED tests forbidding S11/BTC/Binance/USDT/5m/1h constants and
  strategy imports outside adapter/provider modules.
- [ ] Write RED synthetic tests before adapter code. Require a non-USDT
  instrument, 15m stream, different provider, no reference symbol, and three
  separately versioned indicator/signal/entry-gate descriptors with different
  feature names, signal count, dependencies, priority/fallback rules, gate
  order, outcomes, and payload schemas.
- [ ] Write S11 RED tests for exact source/config/core hashes, ordered config
  universe, derived count, BTC role, requirements, descriptors, and engine
  settings.
- [ ] Implement the synthetic adapter first and make it complete the entire
  data-requirements, three-descriptor, observer, and engine contract without a
  generic-kernel edit or branch. Then implement S11 parsing inside its adapter.
- [ ] For both adapters, validate exact descriptor dependencies, ordering,
  configuration/implementation digests, output schemas, and outcomes. The
  descriptors are provenance only; neither adapter nor kernel may invoke a
  second calculation path during simulation.
- [ ] Keep all S11 parsing inside its adapter only. Never maintain a second
  symbol list or operator count.
- [ ] Extend the fleet lock with `validation_targets.s11_ns4dca` without
  changing `selected_strategy`. Bind behavior base, observation overlay,
  allowed overlay diff, component/config hashes, common requirements,
  universe digest, payload schemas, and simulation requirements.
- [ ] Extend the verifier with hermetic positive/tamper fixtures and a real
  checked-artifact contract that can run in CI without the full dataset.
- [ ] Run source-lock development success and expected release denial.
- [ ] Commit only adapter/source-lock paths.

```bash
git add -- ntv4/validation/adapters ntv4/validation/registry.py \
  config/v4/fleet.lock.yaml scripts/verify-v4-source-lock.py \
  tests/v4/m2b/test_synthetic_adapter.py \
  tests/v4/m2b/test_s11_adapter.py \
  tests/v4/m2b/test_import_boundaries.py tests/v4/test_source_lock.py
git commit -m "feat(v4): bind modular adapters and S11 validation target"
```

## Task 9: Implement deterministic simulation and tagged traces

**Platform files:**

- Create `ntv4/validation/{observer,trace,simulation}.py`.
- Create `tests/v4/m2b/test_observer.py`.
- Create `tests/v4/m2b/test_trace.py`.
- Create `tests/v4/m2b/test_simulation_synthetic.py`.
- Create `tests/v4/m2b/test_simulation_s11.py`.
- Create `tests/v4/m2b/test_simulation_account_semantics.py`.
- Create `tests/v4/m2b/test_simulation_fill_semantics.py`.
- Create deterministic fixture/golden files under `tests/v4/m2b/fixtures/`.

- [ ] Write RED tests for tagged actor-stage versus lifecycle records, required
  nulls, payload schemas, causal links, stage order, duplicate/missing stages,
  and trace tampering.
- [ ] Drive the synthetic adapter through a fresh BacktestEngine and prove the
  generic runner uses only `SimulationRequirements`.
- [ ] Reuse established parity-harness engine setup patterns, but do not import
  production code from `tests/` or revive the retired stubbed S11 gate.
- [ ] Drive the real observed S11 actor over positive/blocking fixtures and
  assert real indicators, signals, gates, sizing, orders, IOC fills/rejections,
  fees, positions, and accounting.
- [ ] Before implementing the S11 runner, witness RED named fixtures for exact
  `BINANCE`/CASH/NETTING starting balance and no-borrowing semantics; bound
  maker/taker fee authority and quote-currency `Money` rounding; zero
  insert/update/cancel latency; deterministic venue/position IDs; no random
  slippage; and separate strategy-local versus native account/commission
  fields.
- [ ] Witness RED full-fill, deterministic bar-volume partial-fill-plus-IOC-
  cancel, no-fill/native-reject, and pre-execution account/risk/instrument
  rejection fixtures. Assert current-bar close price/L1 quantity, fixed OHLC
  ordering, synchronous settlement, and the absence of probabilistic partial
  fill or one-tick slippage.
- [ ] Pin 1h-before-5m ordering and close-price liquidity semantics for the S11
  adapter only.
- [ ] Prove repeated runs have identical canonical trace/summary hashes.
- [ ] Commit runner/trace and fixture goldens.

```bash
git add -- ntv4/validation/observer.py ntv4/validation/trace.py \
  ntv4/validation/simulation.py tests/v4/m2b/test_observer.py \
  tests/v4/m2b/test_trace.py tests/v4/m2b/test_simulation_synthetic.py \
  tests/v4/m2b/test_simulation_s11.py \
  tests/v4/m2b/test_simulation_account_semantics.py \
  tests/v4/m2b/test_simulation_fill_semantics.py tests/v4/m2b/fixtures
git commit -m "feat(v4): run deterministic adapter simulations"
```

## Task 10: Characterize the deployed accounting delta without a parity claim

**Platform files:**

- Create `ntv4/validation/comparison.py`.
- Create `tests/v4/m2b/test_deployed_delta_report.py`.
- Modify `config/v4/fleet.lock.yaml`.
- Modify `scripts/verify-v4-source-lock.py`.
- Modify `tests/v4/test_source_lock.py`.

**Strategy comparison files (in the deployed-delta worktree):**

- Create or reuse `strategies/shared/validation_observer.py` with bytes matching
  the independently accepted shared observer.
- Modify
  `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py` only at
  already-computed stage boundaries.
- Create `tests/test_s11_validation_observer_deployed_delta.py`.

**Strategy comparison root:** the Task 0 isolated worktree based exactly on
`0aa85dae7a3764c57eda2b80b9249b105c8dabec` (tree
`2a350f7351397bdc22f96a7e935d3c5fdb703f2a`). Its bytes, clean status, and
headroom were verified before creation; it is comparison-only and never
becomes golden authority.

- [ ] Write RED report tests first. Every canonical trace/summary field must be
  classified as exactly `equal`, `changed`, or `not_comparable`, with baseline
  value/hash, deployed value/hash, reason, and both source identities. Reject a
  score, tolerance, blanket parity boolean, or threshold.
- [ ] Verify the deployed commit/tree and the source hashes from the sealed
  specification. Reuse the same immutable dataset, instrument-set envelope,
  trace schema, canonical comparison code, and deterministic engine contract;
  record fields that cannot validly share inputs/settings as `not_comparable`.
- [ ] Materialize a second, separately committed and reviewed observation-only
  overlay on the exact deployed base. Its allowed diff is limited to the shared
  non-returning observer and calls after already-computed stage boundaries.
  Prove observer enabled/disabled produces byte-identical orders, fills, actor
  projection, and final state on the deployed source before using its trace.
- [ ] Extend `validation_targets.s11_ns4dca` with a comparison-only deployed
  binding containing the exact base/tree, overlay commit/tree, allowed diff,
  config/component hashes, and descriptor/trace schemas. It must not replace
  the golden binding or `selected_strategy`.
- [ ] Run both candidates through the same fixture generation and produce the
  structured comparison. Assert expected configuration/capital/accounting
  differences are reported, never converted to a pass/fail parity threshold.
- [ ] Commit and independently review the deployed-delta observer overlay
  before recording it in the platform lock:

```bash
git add -- strategies/shared/validation_observer.py \
  strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py \
  tests/test_s11_validation_observer_deployed_delta.py
git commit -m "test(validation): observe deployed S11 delta without behavior change"
```

- [ ] Run source-lock positive/tamper tests, development success, and expected
  release denial. Commit exact platform paths; push either repository only
  under separate Git authorization.

```bash
git add -- ntv4/validation/comparison.py \
  tests/v4/m2b/test_deployed_delta_report.py \
  config/v4/fleet.lock.yaml scripts/verify-v4-source-lock.py \
  tests/v4/test_source_lock.py
git commit -m "test(v4): characterize the deployed S11 accounting delta"
```

## Task 11: Add the reviewed configuration and CLI

**Platform files:**

- Create `config/v4/validation/s11.yaml`.
- Create `scripts/v4-m2b-validate.py`.
- Create `scripts/v4-m2b-p1y-qualification.py`.
- Create `tests/v4/m2b/test_cli.py`.
- Create `tests/v4/m2b/test_external_qualification_contract.py`.

- [ ] Write RED tests for the exact manifest schema, explicit adapter IDs,
  source-locked acquisition policy, configurable explicit dates/default `P1Y`,
  single generation root, and disk floor.
- [ ] Reject symbol lists, counts, BTC flags, strategy thresholds, raw module
  paths, and seed/engine overrides in the operator manifest.
- [ ] Add `preflight`, `acquire`, `verify`, `catalog`, `simulate`, and `qualify`
  subcommands using the shared exact numeric outcome mapping. `preflight`
  performs no data GET.
- [ ] Ensure only `acquire` has allowlisted public egress; all later commands
  refuse external network.
- [ ] Write RED tests, then implement the separate local/on-demand gate named
  exactly `m2b-p1y-qualification`. It accepts only a frozen manifest, candidate
  source identities, and external generation root; it must refuse fixture-only
  inputs. Its `run` operation writes an external canonical
  `m2b-p1y-qualification.candidate.json` with status
  `candidate_unreviewed`, never a success claim.
- [ ] Make the always-green negative contract test assert that absent,
  unreviewed, fixture-only, failed, or self-declared external evidence cannot
  satisfy `external_qualification_complete` or `release_eligible`. It must not
  depend on a future checked evidence file.
- [ ] Define a separate `seal-reviewed` operation and final checked-result
  schema. It accepts the frozen candidate plus a completed independent review
  record, recomputes both hashes, and only then may emit terminal success.
- [ ] Require the final reviewed success result to bind `gate_name`, exact
  platform/golden-overlay/deployed-overlay sources, upstream convention lock,
  request/data/instrument/generation/catalog/trace/comparison identities,
  resolved window, derived universe digest/count, disk measurements, and
  independent-review identity/verdict. Missing, assigned-but-incomplete, or
  failed review/child evidence is nonzero under the shared outcome mapping.
- [ ] Run CLI tests entirely against fixtures and commit.

```bash
git add -- config/v4/validation/s11.yaml scripts/v4-m2b-validate.py \
  scripts/v4-m2b-p1y-qualification.py tests/v4/m2b/test_cli.py \
  tests/v4/m2b/test_external_qualification_contract.py
git commit -m "feat(v4): add configurable M2B validation CLI"
```

## Task 12: Add fixture-only CI without weakening ordinary lanes

**Platform files:**

- Modify `.github/workflows/ci.yml`.
- Create or modify CI dependency locks only if a fresh dependency audit proves
  they are required.
- Create `tests/v4/m2b/test_ci_contract.py`.

- [ ] Write RED workflow tests proving the exact job name
  `m2b-fixture-contract`, exact-SHA actions, public exact strategy-overlay
  checkout, fixture-only/no-network execution, and
  `external_p1y_qualified=false` output.
- [ ] Assert fixture CI cannot emit a successful
  `m2b-p1y-qualification` result. The named external gate is invoked only by
  the separately authorized Task 13 and its checked result is independently
  reviewed before `external_qualification_complete` or `release_eligible`.
- [ ] Keep ordinary migration/accounting/security jobs active. Do not route all
  future `codex/nt-v4-*` branches through a narrowed M2B lane.
- [ ] Run the complete fixture contract locally with bytecode/cache disabled.
- [ ] Commit workflow/tests and repin the fleet overlay last.

```bash
git add -- .github/workflows/ci.yml tests/v4/m2b/test_ci_contract.py \
  config/v4/fleet.lock.yaml
git commit -m "ci(v4): add M2B modular fixture contract"
```

## Task 13: Run the external configurable P1Y qualification

**Authority:** Requires a separate explicit execution/download approval and a
passing fresh disk/headroom preflight. It is not implied by plan approval.
It is also not required for `development_complete`, committing the reviewed
fixture-based implementation, or normally pushing the two feature branches.

**Platform files created/modified only after successful qualification:**

- Create
  `docs/sys_docs/_evidence/v4-m2b1/m2b-p1y-qualification.json`.
- Create `tests/v4/m2b/test_external_qualification_evidence.py`.
- Modify `config/v4/fleet.lock.yaml` only to bind the final checked evidence.
- Modify `SESSION_MEMORY.md` and `CHANGELOG.md` at the final stable ledger step.

- [ ] Freeze the exact candidate platform and strategy overlay commits; record
  clean trees and command/tool versions.
- [ ] Resolve the checked manifest once. Confirm the current selected config
  derives its ordered universe (expected current fact: 155 tradable pairs plus
  BTC) without comparing to a hard-coded acceptance count.
- [ ] Record exact `[start,end_exclusive)`; default to `P1Y` but permit reviewed
  explicit UTC dates through configuration.
- [ ] Download only official public Binance Spot archives/checksums and use
  public REST only for evidenced tail/gap repair.
- [ ] Require zero unresolved symbols, streams, gaps, conflicts, checksum
  failures, or catalog mismatches.
- [ ] Finalize/fsync the catalog inventory inside task staging, run simulation
  with network disabled through the internal read-only staging handle, finalize
  the trace/inventory, and publish the whole content-addressed generation once.
  Recompute the exact preimage and verify commit-marker-last, atomic rename, and
  destination-parent fsync; no committed generation is extended afterward.
- [ ] Run a second deterministic simulation against the same generation and
  require equal trace/summary hashes.
- [ ] Run the source-bound deployed accounting comparison over that identical
  dataset/trace schema and bind its `equal`/`changed`/`not_comparable` report
  identity without imposing a parity threshold.
- [ ] Run the gate's `run` operation. Require an external candidate whose
  `gate_name` is exactly `m2b-p1y-qualification`, status is exactly
  `candidate_unreviewed`, and identities recompute. It binds the exact upstream
  public-data commit/blob and API-document retrieval evidence, but cannot
  satisfy acceptance.
- [ ] Have an independent reviewer recompute the candidate and inspect a
  sampled symbol/interval/source set plus complete aggregate coverage. Persist
  a completed review record outside Git with candidate hash, reviewer identity,
  verdict, checks, and timestamp; reviewer assignment alone is insufficient.
- [ ] Before creating checked evidence, add
  `tests/v4/m2b/test_external_qualification_evidence.py` and witness RED because
  the reviewed result/fleet binding is absent. Run `seal-reviewed` with the
  frozen candidate and completed review record, then write the small final
  checked result at the exact path above. Bind candidate/review hashes,
  generation, receipt, catalog inventory, source commits, commands, window,
  derived universe digest/count, deployed-delta report, upstream convention
  evidence, disk measurements, and terminal success. Do not commit raw market
  data, candidate/review bodies, or large traces.
- [ ] Bind the final result in the fleet lock and make the positive checked-
  evidence test GREEN. The earlier negative contract test must remain GREEN.
  Commit only the exact reviewed result, its positive test, fleet-lock refresh,
  and stable ledgers:

```bash
git add -- \
  docs/sys_docs/_evidence/v4-m2b1/m2b-p1y-qualification.json \
  tests/v4/m2b/test_external_qualification_evidence.py \
  config/v4/fleet.lock.yaml SESSION_MEMORY.md CHANGELOG.md
git commit -m "docs(v4): bind reviewed M2B P1Y qualification evidence"
```

## Task 14: Development closeout, GitHub sync, and protected integration gate

### Task 14A — offline `development_complete` and feature-branch sync

- [ ] Run the exact fixture suite, existing affected tests, source verifier,
  expected release denial, Ruff, compile, JSON/YAML duplicate-safe parsing,
  `bash -n`, `git diff --check`, cache/large-file/secret scan, scope inventory,
  and free-space check on the frozen candidate.
- [ ] Run the specification/correctness and security/provenance reviews under
  the bounded review contract in the 2026-12-06 amendment. Resolve every
  reproducible Critical/Important violation of an approved requirement with RED
  then GREEN evidence; record speculative/future hardening as non-blocking
  backlog.
- [ ] Exact-path stage and commit the six amendment documents together with
  `tests/v4/m2b/test_planning_authority.py` and the required
  `config/v4/fleet.lock.yaml` development-overlay refresh. Keep any later
  in-scope code fix in a separate logical commit. Do not rewrite the existing
  scoped history.
- [ ] Declare `development_complete` only when local fixture/offline gates are
  green and the handoff explicitly says `external_p1y_qualified=false` and
  `release_eligible=false`.
- [ ] Under the user's 2026-12-06 Git authorization, normally push
  `codex/nt-v4-m2b1-observer` first and then
  `codex/nt-v4-m2b1-validation`. Never force push. Verify each remote feature
  branch equals its local exact SHA and record automatically triggered CI.
- [ ] Do not open or merge a PR, update a protected/default branch, tag,
  release, publish, or deploy without separate authorization.

### Task 14B — external qualification and release eligibility

- [ ] Only after separately authorized Task 13 is independently sealed, bind
  the checked result and declare `external_qualification_complete`.
- [ ] Require exact-remote-SHA protected CI including `m2b-fixture-contract`,
  repository integration/review controls, no unresolved blocking findings, and
  explicit user approval before declaring `release_eligible`.
- [ ] Stop before PR/merge/release/deployment unless those actions receive
  separate authority. B.2 remains prohibited until the user accepts B.1's
  external qualification and separately authorizes B.2.

---

## B.1 completion evidence

The handoff must report the three states separately:

- `development_complete`: exact platform/strategy commits and trees, changed
  path inventories, reviewed spec/plan/amendment hashes, source-lock canonical
  digest, fixture test counts, local review verdicts, remote feature-branch SHAs
  if synced, CI statuses if triggered, and explicit
  `external_p1y_qualified=false` / `release_eligible=false` statements.
- `external_qualification_complete`: all development evidence plus external
  generation/receipt/catalog IDs, resolved window, derived universe
  digest/count, trace/summary hashes, disk measurements, the exact reviewed
  `m2b-p1y-qualification` checked-result hash, upstream convention binding, and
  deployed-delta report identity.
- `release_eligible`: all preceding evidence plus exact-remote-SHA protected CI,
  required integration/repository review, and explicit user approval.

Every state must explicitly confirm that no live exchange, credential,
production database/service, unauthorized protected-branch update, release
artifact, or deployment was used.
