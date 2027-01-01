# V4-2B.1 Evidence-Based Storage Estimation Design Amendment

**Status:** Approved 2026-12-07 for credential-free/offline implementation
only; implementation candidate exists at `c05ba85`
**Authority boundary:** Excludes Task 13 acquisition, the six-month pilot,
external qualification, release, deployment, production action, and V4-2B.2.
**Risk:** Critical, hard-gated, non-live
**Applies to:** V4-2B.1 Task 13 storage planning and the supporting
credential-free development only
**Amends:**
`2026-12-04-v4-m2b-s11-reuse-first-validation-design.md`,
`2026-12-04-v4-m2b1-modular-validation-and-s11-simulation.md`, and only the
storage/output-shape clauses identified below

## 1. Decision requested

Replace the current corpus-wide maximum-cap calculation with an attested,
evidence-based working-set estimate. The estimator will use:

1. exact `HEAD` status and `Content-Length` for the archive/checksum objects
   actually selected by the provider plan;
2. a source-locked observation profile derived from NT-V3 retained storage and
   V4 fixture artifacts;
3. streaming, deterministic compression for the required full actor trace;
4. a bounded exact accounting/trace-manifest projection for the deployed
   comparison instead of copying every full-trace leaf into the report;
5. one explicit 30% measurement margin, not per-object maximum response caps;
6. actual byte measurements replacing projections at each later phase; and
7. the unchanged `25,000,000,000`-byte post-run free-space floor.

This amendment does **not** authorize Task 13 acquisition. The recorded
2026-12-07 approval authorized only the credential-free code, tests,
configuration, fixture calibration, and offline review described in the
companion implementation plan. The candidate recorded at `c05ba85` does not
establish `development_complete`, external qualification, release eligibility,
or any runtime state.

If that development is completed and a later session receives separate public
acquisition authority, the first external exercise will be a six-calendar-month
pilot over explicit UTC dates. The pilot exercises the complete acquisition,
coverage, catalog, simulation, trace, repeatability, and deployed-comparison
path, but it is not P1Y qualification evidence.

## 2. Scope and precedence

The original specification and plans remain authoritative except for these
five narrow corrections:

1. storage-security caps are not multiplied across the whole planned corpus;
2. mutually exclusive monthly and daily archive alternatives are not counted
   simultaneously;
3. an atomic staging-to-final rename is not charged as two simultaneous copies
   of the same generation; and
4. the external P1Y deployed comparison classifies every field of a bounded,
   exact comparison projection rather than materializing a leaf record for
   every field of the full per-bar trace; and
5. a separately authorized six-calendar-month pilot may run before P1Y, but is
   structurally excluded from the `m2b-p1y-qualification` acceptance gate.

All other requirements remain in force. In particular:

- the provider may access only approved public Binance Spot data in the later,
  separately authorized pilot or Task 13 run;
- checksums, coverage, provenance, canonical serialization, duplicate-safe
  parsing, source locks, and fail-closed behavior remain mandatory;
- the primary P1Y actor trace remains complete, external, content-addressed,
  and independently verifiable;
- the pilot uses the complete derived universe and required 5m/1h streams for
  its exact window; it does not reduce symbols or sample bars;
- every real actor evaluation remains observed exactly once and in exact stage
  order;
- no indicator, signal, gate, sizing, order, or accounting calculation moves
  into validation code;
- `external_p1y_qualified` and `release_eligible` remain false during this
  development amendment; and
- Task 13, remote Git, release, signing, deployment, production access, and
  V4-2B.2 still require their existing separate gates.

## 3. Evidence from NT-V3

The protected PostgreSQL and backup directories were not opened and no live
service was queried. The storage baseline comes from existing audited NT-V3
documents and artifacts already on disk.

| Evidence | Observed storage fact | SHA-256 |
|---|---:|---|
| `NT-V3/docs/QUICKSTART.md` | about 38 million seed rows occupy about 6-8 GB compressed | `c09c94a8ad298470609d9c40aea699c1e40eddd4d7a0116fcc6bf2dd0625e81c` |
| `NT-V3/docs/sys_docs/STORAGE_TIERING.md` | 1.5 GB hot PostgreSQL + 3 GB pgBackRest + 5 GB cold archive = about 9.5 GB retained; pre-tiering was about 36 GB | `d192ad9c7610558fc945c67f2843a75ec82c69b85bc07727056debf77132ed06` |
| `NT-V3/docs/sys_docs/DATA_DOMAINS_P2.md` | 16,300,052 5m candle rows and 4,264,835 other candle rows in the recorded snapshot | `fcacb1afec213212f2e4d4b9ec2f06692c37cc1e3b82e4de22e4232638165993` |
| `NT-V3/docs/_artifacts/ws1-stage2-dryrun-2026-05-01.txt` | `candles` 2,609 MB, `candles_5m` 1,521 MB, `funding_rates` 272 MB, `portfolio_stats` 703 MB | `db787cbb52fc5d34c6657f8d77da450300adf6060d636297900c00b9a835ab49` |
| `NT-V3/.git/baseline-v2-evidence/20261123T053022Z-fbc45ab2e81c/storage.txt` | host storage snapshot used for historical corroboration | `e20a5cbb6893962f0c654b25c1b009a1ff114d1390bb4a4cf0011bc68c42a8fb` |

The high end of the documented seed observation gives the profile value:

```text
ceil(8,000,000,000 bytes / 38,000,000 rows) = 211 bytes/retained row
```

The independently recorded relation sizes corroborate that scale: the three
market-data relations total about 4,402 MB for 21,078,811 recorded rows, or
about 209 decimal bytes per row before rounding to the 211-byte profile value.

That value is an observed retained-storage ratio, not a maximum archive-body
cap. It is stored in a reviewed profile rather than hard-coded in generic
modules.

## 4. V4-specific measurements

NT-V3 market-data storage alone is not the whole Task 13 working set. The
approved V4 design requires a complete actor-stage trace for every real 5m
evaluation.

The current checked P1Y plan resolves to:

| Measurement | Value |
|---|---:|
| Total expected 5m and 1h bars | 17,765,124 |
| Real 5m actor evaluations | 16,398,564 |
| Current source-length observation recorded by the original startup authority | 626,563,085 bytes |

Four existing S11 fixture scenarios were measured in memory without writing
bytecode or using network access:

| Scenario | Canonical trace bytes for one evaluation |
|---|---:|
| warmup block | 35,927 |
| post-warmup no signal | 38,043 |
| later no signal | 38,039 |
| submitted-order path | 41,737 |
| observed arithmetic mean used by the draft profile | 38,436.5 |

The existing positive fixture produced 41,693 canonical bytes and 4,389 bytes
under deterministic gzip level 9 (`mtime=0`), an observed compression ratio of
`41,693 / 4,389 = 9.499430394...`.

The current deployed-delta representation was also measured:

| Artifact | Canonical bytes | Deterministic gzip bytes |
|---|---:|---:|
| one positive actor trace | 41,693 | 4,389 |
| its exact leaf-by-leaf comparison report | 4,632,914 | 208,228 |

The compressed comparison is 47.44 times the compressed trace for this fixture.
Directly extrapolating that representation across 16,398,564 evaluations would
produce about 3.414 TB of compressed comparison duplication. That is not a
market-data requirement and is not retained by this design.

Task 6 froze the final offline calibration with this exact command:

```text
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/v4/m2b/test_storage_profile.py::test_checked_profile_fixture_calibration
```

The command ran at platform commit
`de1c7b819c5d6c8f8991af82d744409dd7cef337` on Linux
`7.0.0-44-generic` x86_64 with glibc 2.39, CPython 3.12.3, PyYAML 6.0.1,
zlib 1.3, and pytest 9.0.2. Its exact V4 fixture inputs were:

| Fixture input | SHA-256 |
|---|---|
| `ntv4/validation/comparison.py` | `a4173a98bf8837beddd3ae534684d946fefaea1e5eb8542158f057b20c5cd4a1` |
| `tests/v4/m2b/test_deployed_delta_streaming.py` | `9c671abe086a92d765623c740a754876002c8de4f32ad8f82b8c9db4f27fbc62` |
| `ntv4/validation/publication.py` | `9f299f9ed54ccb956000a209f70e40c8fcd8c2786a167f4033de389d8b506d49` |
| `tests/v4/m2b/test_publication.py` | `ffa5dafdfae3db85a09b8686963297825edc448003995b932e50787dee2b13b2` |
| `ntv4/validation/simulation.py` | `eccd3b8c735adbe4a6566fcbf4a7380e91e9b507cfc1b52fdbc4a22f670cbcb3` |
| `ntv4/validation/trace.py` | `6d3a59925b2021de16eb264ffcada70fe80a436b2921a1450616a266df9b29dd` |

The canonical one-, two-, and eight-segment fixtures each measured 2,359
baseline-projection bytes, 2,345 deployed-projection bytes, and 36,221 report
bytes, for 40,925 bytes total and 44 classified report fields. The publication
fixture's staged generation before `COMMITTED.json` measured 9,994 bytes:
13 selected-source bytes, 476 retained-market bytes, 20 trace bytes, and a
9,485-byte fixed metadata/receipt residual. Therefore the frozen combined
fixed component is:

```text
C = 40,925 + 9,485 = 50,410 bytes
```

## 5. Why the existing estimate is invalid

The current provider preflight reports a requirement of
`616,384,854,063,232` bytes (about 616 TB) because it combines unrelated
security bounds as if every bound were simultaneously retained:

- it plans all monthly archive paths and all daily fallback paths together;
- it counts 117,624 possible archive URLs rather than only the selected `200`
  paths;
- it multiplies each URL by every retry attempt;
- it substitutes the 64 MiB compressed and 512 MiB uncompressed per-response
  rejection caps for measured object lengths;
- it validates exact `HEAD` lengths but then does not use those lengths in the
  corpus estimate; and
- it adds a complete staging generation to a duplicate final generation even
  though publication atomically renames staging on the same device.

Those caps remain valuable resource-abuse controls. They are not evidence that
every response will have the maximum size, that every retry is retained, or
that mutually exclusive provider paths coexist.

## 6. Considered approaches

### A. Exact selected sources plus an attested observation profile — selected

Use exact selected remote lengths, empirical retained-row and trace-output
ratios, streaming output, one measurement margin, and phase-by-phase actuals.
This is auditable, generic, and consistent with the original plan's instruction
to use content lengths and a conservative expansion estimate.

### B. Restore the original fixed `24x` source allowance — rejected alone

The original startup record used a `24x` allowance over 626,563,085 source
bytes. It produces a sensible market-data-scale number, but it predates the
measured full-trace cost and therefore cannot represent the complete Task 13
working set by itself.

### C. Retain the response-cap maximum formula — rejected

This is fail-safe but operationally meaningless. It conflates a security
rejection boundary with expected retained bytes and creates the 616 TB result.

### D. Download a small public sample before deciding — rejected

That would improve calibration but would itself be Task 13 external
acquisition. It conflicts with the requirement to obtain separate approval and
pass the full preflight before beginning the corpus. Existing offline evidence
is sufficient to implement and test the estimator first.

## 7. Storage observation profile

The estimator consumes an immutable, canonical, source-locked profile. Generic
code knows only the profile schema; it does not embed NT-V3, S11, Binance,
symbol counts, timeframes, dates, or the values below.

The first reviewed profile records:

- evidence paths and SHA-256 values from sections 3 and 4;
- observed retained bytes per normalized row: `211`;
- retained market-data materializations: `3` (normalized acquisition state,
  catalog working state, and published native catalog/raw evidence);
- observed canonical trace bytes per evaluation, represented as an exact
  rational mean of the four fixture scenarios;
- observed deterministic compression numerator and denominator: `4389/41693`;
- one variable-output planning margin: `13/10`;
- one combined fixed metadata, receipt, and bounded comparison-projection
  allowance measured from fixtures: `40,925 + 9,485 = 50,410` bytes; and
- profile schema, profile ID, creation command, platform commit, dependency
  identity, and canonical SHA-256.

Task 6 calibrated and froze the fixed metadata/comparison-projection component
at `50,410` bytes. Its unsigned canonical profile SHA-256 is
`01abc7c4c92135bb85635f6cfaffc4223511f1d97f04b391cab6e2cdfda9f892`;
this value and the profile file bytes are separately
bound by the development overlay.

## 8. Exact provider source selection

Preflight resolves alternatives before summing bytes:

1. Probe the preferred monthly ZIP and checksum.
2. If both return `200` with valid positive lengths, select that pair and do not
   count its daily alternatives.
3. If the monthly ZIP is an evidenced `404`, probe and select only the daily
   ZIP/checksum pairs needed for that period.
4. Any other status, missing length, ZIP/checksum disagreement, unresolved
   period, or unknown alternative fails closed.
5. An HTTP retry replaces the failed response; it does not retain another
   complete corpus object. Actual retained `.part` bytes are measured.
6. Per-response compressed, uncompressed, checksum, and REST limits remain
   strict rejection controls.

The preflight receipt binds every probe result, selected/excluded alternative,
exact content length, URL, artifact identity, and selection reason. `404`
objects contribute zero bytes but remain in the evidence log.

## 9. Working-set arithmetic

For the selected plan, define:

```text
S = sum(exact selected ZIP and checksum Content-Length values)
R = exact expected normalized row count from DataRequirements
E = exact expected actor-evaluation count from SimulationRequirements
B = observed retained bytes per row from the source-locked profile
M = retained market-data materialization count from the profile
Tn/Td = observed deterministic compressed-trace bytes/canonical-trace bytes
C = measured combined fixed metadata, receipt, and bounded
    comparison-projection bytes
P = the single planning-margin rational from the profile

market_bytes = S + (R * B * M)
trace_bytes = ceil(E * observed_canonical_trace_bytes_per_evaluation * Tn / Td)
working_bytes = ceil((market_bytes + trace_bytes) * P) + C
required_free_bytes = working_bytes + 25,000,000,000
projected_free_after_bytes = current_free_bytes - working_bytes
```

Every multiplication and sum remains unsigned-overflow checked. The result is
`PASS` only when `projected_free_after_bytes >= 25,000,000,000`.

The estimate intentionally does not add `staging_bytes + final_bytes` for the
same generation. Existing committed generations already reduce
`current_free_bytes`; the new staging directory becomes the final directory by
same-device atomic rename. Quarantined failed staging is measured as existing
usage before a later run and is never silently deleted.

## 10. Streaming trace contract

The current in-memory `TraceBuilder` remains valid for small fixture artifacts.
The external run gains a streaming implementation with identical record
validation and canonical meaning:

- records are validated and serialized one at a time;
- canonical bytes feed an uncompressed SHA-256 as they are emitted;
- deterministic gzip members are written to ordered content-addressed
  segments;
- the manifest binds the schema, complete record/evaluation counts, sequence
  ranges, segment order, compressed and uncompressed sizes/hashes, compression
  parameters, and reconstructed canonical trace SHA-256;
- missing, duplicated, reordered, truncated, or tampered segments fail closed;
- the existing small fixture must reconstruct to byte-identical canonical
  bytes and the same SHA-256 through both builders; and
- only the primary characterization trace is retained in full.

The repeated deterministic run streams through the same validator and hashes
but does not retain a second full copy. It must produce the same canonical
trace and summary hashes before its temporary task-owned segment is released.

## 11. Bounded deployed comparison contract

Task 10's existing small fixture continues to classify every canonical
trace/summary leaf and remains a regression test.

For the external P1Y run, the comparison input is explicitly bounded to an
exact projection containing:

- both complete source identities and configuration identities;
- dataset, instrument-set, engine, trace-schema, and simulation-contract
  identities;
- primary and deployed trace manifest SHA-256 values, record/evaluation counts,
  and ordered segment digests;
- complete final strategy-local and native account/commission summaries;
- complete orders/fills/positions aggregate identities and counts;
- final actor and portfolio state projections; and
- any declared `not_comparable` leaf with its exact reason.

Every leaf of that projection is still classified exactly as `equal`,
`changed`, or `not_comparable`, with baseline/deployed values and hashes,
reason, and both source identities. No score, tolerance, parity boolean, or
threshold is introduced. The deployed run streams its trace into hashes and
the projection; it does not persist a redundant full deployed trace solely to
inflate the report.

This change removes redundant per-bar value replication without weakening the
primary complete trace or the exact accounting delta.

## 12. Phase gates and actual-byte replacement

The later separately authorized Task 13 run must pass all of these gates:

1. **Before GET:** exact selected-source lengths plus the attested profile and
   fresh free bytes preserve the 25 GB floor.
2. **After acquisition/checksum:** replace `S` with actual retained source
   bytes and recompute before normalization/catalog work.
3. **After catalog:** replace market-data projections with actual source,
   spool, SQLite, catalog, receipt, and inventory sizes before simulation.
4. **During trace:** check task-root free bytes at every segment boundary and
   stop before the floor can be crossed.
5. **Before publication:** compute the exact final inventory, projected rename
   occupancy, and free bytes; refuse publication on any mismatch.
6. **After publication:** verify the actual final generation and remaining free
   bytes, requiring the unchanged floor.

A projection may be replaced only by an equal or better exact measurement. A
larger actual component reduces remaining headroom; it never gets hidden by an
earlier estimate. No broad filesystem, Docker, Git, cache, or user-data cleanup
is authorized.

## 13. P1Y preliminary planning estimate

Using only the current checked measurements:

```text
source bytes                                         626,563,085
3 retained market states * 17,765,124 * 211       11,245,323,492
market before the single margin                    11,871,886,577

representative canonical trace/evaluation               38,436.5 bytes
observed deterministic compression ratio                    9.4994
compressed primary trace before margin             66,351,705,211

market + trace before margin                       78,223,591,788
ceil(variable bytes * 13/10)                      101,690,669,325
bounded comparison projection                              40,925
fixed metadata and receipt residual                         9,485
combined fixed C                                            50,410
estimated working bytes                           101,690,719,735
required free including 25 GB floor               126,690,719,735
```

This is exact rational arithmetic for the planning inputs
`S=626,563,085`, `R=17,765,124`, and `E=16,398,564`. The trace term is
`ceil(E * (76,873/2) * 4,389/41,693)`, the variable sum receives the single
`13/10` margin, and `C=50,410` is added exactly once outside that margin.

At the final planning inspection, free space was `33,897,246,720` bytes.
Therefore:

- estimator/streaming development is locally feasible;
- Task 13 acquisition remains prohibited;
- the current preliminary shortfall is `92,793,473,015` bytes; and
- a fresh preflight after implementation, approval, and available-space
  provisioning is still mandatory.

The planning result is about **127 GB free at run start**, not 500-616 TB. It
is also not merely the 9.5 GB NT-V3 retained footprint because the approved V4
full actor trace is the dominant additional artifact.

## 14. Six-calendar-month pilot

The pilot window is one contiguous interval expressed as exact reviewed UTC
`[start,end_exclusive)` dates whose endpoints are six calendar months apart.
The dates are frozen before any public probe or download. A duration label
alone is insufficient because calendar months have different lengths.

The pilot preserves the production-shaped validation contract:

- derive the current full instrument universe through the reviewed adapter;
- acquire both required 5m and 1h streams for every derived instrument;
- require zero unresolved streams, gaps, conflicts, checksum failures, or
  catalog mismatches inside the pilot window;
- execute the real actor with the complete observer and external trace;
- repeat the simulation and require equal canonical trace/summary hashes;
- run the bounded exact deployed comparison projection; and
- preserve the 25 GB post-run floor at every phase.

The pilot stops before qualification operations. It may use `preflight`,
`acquire`, `verify`, `catalog`, `simulate`, and comparison, but it must not run
the qualification script's `run` or `seal-reviewed` operations, write the
checked P1Y evidence path, bind a P1Y result into the fleet lock, or claim that
the named external gate passed.

The explicit fixture window
`[2025-01-01T00:00:00Z,2025-07-01T00:00:00Z)` gives the following transparent
preview; exact selected `HEAD` lengths and exact row/evaluation counts for the
later user-frozen dates replace these planning inputs before acquisition:

```text
projected source bytes                                313,281,543
projected six-month rows                                8,809,632
projected six-month actor evaluations                  8,131,968
3 retained market states * rows                      5,576,497,056
market before the single margin                      5,889,778,599
compressed primary trace before margin              32,903,487,374

market + trace before margin                        38,793,265,973
ceil(variable bytes * 13/10)                        50,431,245,765
combined fixed C                                            50,410
estimated working bytes                             50,431,296,175
required free including 25 GB floor                 75,431,296,175
```

Against the recorded `33,897,246,720` free bytes, the preliminary pilot
shortfall is `41,534,049,455` bytes. Development remains feasible, but the
pilot itself stays prohibited until a fresh corrected preflight passes and the
user separately approves its exact dates and public acquisition.

Both calculations are planning previews only. Their projected source-length
terms are replaced by exact selected `HEAD` lengths in a separately authorized
preflight, and the six-month row/evaluation terms are replaced by the exact
frozen-window requirements. Neither preview qualifies or releases anything,
executes a pilot, or authorizes acquisition.

The pilot produces a `pilot_only` receipt whose schema rejects any
qualification or release field set to true. It does not produce
`candidate_unreviewed`, because that status belongs to the P1Y qualification
workflow. After reviewing the pilot, the user may authorize the unchanged P1Y
Task 13 or separately approve a new amendment to replace the P1Y requirement.
Silence or pilot success does not make that policy decision automatically.

## 15. Acceptance criteria for the amendment implementation

The credential-free implementation is acceptable only when:

- the estimator consumes only generic requirements and a reviewed profile;
- exact selected `HEAD` lengths influence the result;
- monthly/daily alternatives and `404` exclusions are proven by tests;
- unknown lengths/statuses fail closed;
- response caps still reject oversized individual resources but do not become
  corpus estimates;
- retries do not multiply retained corpus bytes;
- atomic rename occupancy is modeled once;
- the 25 GB floor cannot be lowered;
- the observed profile and every authority hash are source-locked;
- streaming and in-memory fixture traces are byte/hash identical;
- trace segment tamper, loss, duplication, and reorder are rejected;
- the second run proves equal hashes without retaining a duplicate trace;
- the full-run comparison projection preserves exact classifications and
  source identities without materializing full-trace leaves;
- an explicit six-calendar-month pilot window computes from exact endpoints and
  requirements rather than dividing a P1Y result at runtime;
- pilot receipts cannot be parsed, sealed, or bound as P1Y qualification
  evidence;
- qualification operations reject a pilot window before any evidence write;
- generic modules remain strategy- and provider-neutral;
- complete offline suites, Ruff, syntax, duplicate-safe parsing, source-lock
  positive/tamper tests, and independent reviews pass; and
- `external_p1y_qualified=false` and `release_eligible=false` remain explicit.

## 16. Approval boundary

Approval of this document permits implementation and offline verification of
the estimator, streaming trace, bounded comparison projection, and pilot/P1Y
separation controls only. It does not permit any public probe or download, REST
request, six-month pilot execution, Task 13 execution, credential access,
live-service access, remote Git action, release, signing, deployment,
production action, or V4-2B.2 work.
