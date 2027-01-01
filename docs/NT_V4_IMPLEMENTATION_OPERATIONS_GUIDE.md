# NT V4 — Implementation and Operations Guide

**Status:** controlled workflow; PF0, PF1.1, PF1.2, PF1.3, PF2.1, PF2.2, PF3.1, PF3.2, PF3.3, PF4.1 and PF4.2 static/non-live contracts are implemented-verified. PF3.1 is accepted at `4ca57a2149c9d22ad5ba67c3b5144867edd20e78` by exact-head push run `48777190720`; coordinator receipt `fdb32acbfaf1d6f807ab79181f6bf04b94e7f901` is exact-head green in push run `48788405456`, across all five required jobs. PF3.2 is accepted at `29c99d1d9ac859836c972ff9c5363fb0e1634f1d` by exact-head push run `48830169276` and pull-request run `48830182428`, both green across all five required jobs. PF3.3 is accepted at `d5714031d3fca85c7ba75f09aaccb18e852f264b` by exact-head push run `48900788908` and pull-request run `48900797619`, both green across all five required jobs. PF4.2 is accepted at `9f77c02f5992fab99be78b34261daf6edae8bc20` by exact-head push run `49689420380` and pull-request run `49689427750`, both green across all five required jobs. The coordinator closeout remains documentation/lock-only and has no schema adoption, database write, process-control, venue, credential or production-runtime effect.
**Canonical design:** `NT_V4_V3_MODERNISATION_PLAN.md` in this planning workspace  
**A1 governance and coverage remediation resumed.** Follow the [canonical roadmap](NT_V4_V3_MODERNISATION_PLAN.md#development-roadmap).
The January 1 approval starts with GAP-01.1 and read-only inventory A. Keep §20.23 exclusions.
On ordinary pushes and PRs require full platform history and run both governance files:
`PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_subaccount_baseline_v2_governance.py tests/v4/test_github_governance.py`.
Preserve the historical workflow/lock at `43769b2203286a7dd00a0370a486e575aaaf96f7`.
Compare current checkout commits and trees to reviewed pins, not just to each other.
Retain head and actual checkout SHA separately. Earlier receipts apply only to their named scope.
Operational decisions, publication, production transfer and branch retirement require separate authority.

**A1 · ordinary CI selection (92 inventory suites).** Run from the repository
root on a full-history checkout. The selection manifest is
`tests/v4/fixtures/ci_required_cases.json`. Changes to paths, IDs or
inputs require disposition, test-first review and updated governance
and development-lock pins. Do not regenerate inputs to clear a failure.
Compare case additions and removals against the GAP-01 registers.

```bash
(
  set -euo pipefail
  export PYTEST_ADDOPTS="" PYTEST_PLUGINS=""
  PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider tests/v4/test_ci_selection.py tests/v4/test_github_governance.py tests/test_subaccount_baseline_v2_governance.py
  DOCKER_HOST=unix:///dev/null PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B scripts/v4/check-ci-selection.py foundation
)
```

Use the **ordinary** workflow steps on a disposable Linux checkout.
Pin the event and actual checkout separately. Reproduce only in an
isolated environment with no live credentials, host sockets, database,
outbound connectivity or writable production paths. The synthetic
Python checks are tripwires, not an OS sandbox. Do not run these
against a deployed tree, the real fleet or a live updater.

| Step in `.github/workflows/ci.yml` | Required groups | Preconditions |
|---|---|---|
| Require foundation case inventory | foundation 333, commands 33 | Full history, offline Compose rendering only; companion sources relocated outside the platform; temporary updater paths, fake Python fetches and fake Docker commands only. |
| Require isolated case inventory | isolated 429 | Before service builds. Fresh child per file with restricted environment; synthetic service boundaries. The version check alone is not native import provenance. |
| Require migration case inventory | strategy 14, migration 76 | Verified checkout below. Strategy schemas in a separate guarded child. Synthetic catalog, Manager and sidecar checks only. No schema migration, refresh or listening socket. |

Set `GITHUB_WORKSPACE` to the disposable workspace containing that checkout.
The Bash block uses synthetic inputs with real reviewed runner code,
strategy modules and configuration files. It applies no database migration.

```bash
(
  set -euo pipefail
  export PYTEST_ADDOPTS="" PYTEST_PLUGINS=""
  root="${GITHUB_WORKSPACE:?}/_ci_migration/strategy"
  [[ -d "$root/.git" && -d "$root/strategies" ]]
  [[ "$(git -C "$root" rev-parse HEAD)" == bb498649f9ecee152c397d2d7f8a731496609905 ]]
  [[ "$(git -C "$root" rev-parse 'HEAD^{tree}')" == d852a6f088b948f7a81fe723c66f95c962cf7f85 ]]
  git -C "$root" diff --quiet
  git -C "$root" diff --cached --quiet
  untracked="$(git -C "$root" ls-files --others)"
  [[ -z "$untracked" ]]
  git ls-files --error-unmatch tests/migration/data/{BTC,ETH}USDT-PERP_5m.csv >/dev/null
  git diff --quiet HEAD -- tests/migration/data/{BTC,ETH}USDT-PERP_5m.csv
  [[ ! -e /run/secrets && ! -L /run/secrets ]]
  env -i PATH=/usr/bin:/bin PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 \
    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 NT_V3_NS_STRATEGIES_DIR="$root/strategies" \
    "$(command -v python3)" -B scripts/v4/check-ci-selection.py strategy
  PYTHONPATH="$root" NT_V3_NS_STRATEGIES_DIR="$root/strategies" \
    PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
    python3 -B scripts/v4/check-ci-selection.py migration
)
```

Require matching collection and passing IDs, no skips, no duplicate
execution or filter losses. Keep both exact-head event receipts and
the actual checkout SHA for each. These counts describe the selection,
not the full required suite or deployment evidence.

Run the commands and isolated groups exactly as written in the workflow. Review
the 36 child summaries individually and sum to 429. File 018 is the
second child. Require all four passes, actual Alembic and SQLAlchemy
imports, disposable revision metadata, no real DSN lookup or engine
or connection. The legacy messages being tested do not authorize
initialization, stamping, downgrade or migration. Require successful
exit and matching IDs for collection, setup, actual test calls, passing
reports and teardown in all groups. Reject phase exceptions and any
non-None test result. These cases are synchronous. The child-process
evidence uses private descriptors, separate from report events. Stop
on any missing prerequisite, changed hash, guard denial, timeout or
missing result. Never loosen the environment or substitute a green
job total for a missing node. Review revised ordinary selectors
against `SELECTOR_BASE` in `tests/v4/test_github_governance.py`
before moving that reference. The M2B job independently checks the
Migration governance command and its environment in
`tests/v4/m2b/test_ci_contract.py`. Review changes before updating
`GOVERNANCE_SHA256` and rerun that test file. The policy retains file 157 and
the two intentional double targets (source lock and PF2 native host).

Ordinary case reports (A1 / GAP-01.3). The local checker still runs
without reporting when both report variables are absent. A local run
does not satisfy the hosted evidence requirement. For the five hosted
groups use the three exact producer blocks in `.github/workflows/ci.yml`.
Pass only the group directory and JSON context through each scrubbed
environment. Keep the checkout, pytest base and owner-only report roots
separate. Require a fresh, empty, non-linked 0700 directory per group.
Do not use artifact paths, report values or runner output as commands.

After the tests, run `python3 -B scripts/v4/check-ci-selection.py --verify-reports GROUP`
with the group's unchanged context, root and
interpreter as in CI. This checks bytes; it does **not** execute tests.
Before uploading, require only these files (0600 at source) per
invocation: `GROUP-NNN.json`, `.txt`, `.xml` and `.receipt.json`.
Require ordered inventory IDs, no omitted or duplicate outcomes, a
redacted short summary and JUnit, and exact re-rendered bytes. A matching
self-reported digest alone is insufficient.

| Successful producer | Invocations | Files | Artifact suffix |
|---|---:|---:|---|
| Foundation, commands | 2 | 8 | test-foundation-commands |
| Isolated | 36 | 144 | accounting-contract-isolated |
| Strategy, migration | 2 | 8 | accounting-contract-strategy-migration |

For each event, check the three uploads under
`nt-v4-RUN_ID-ATTEMPT-` plus suffix, before the one-day retention
expires. Record artifact IDs and digests separately from file hashes.
Require event, job, attempt, ordinary route, runner OS, architecture,
image version, head, checkout, tree and parents. A push requires exact
head checkout. A PR requires the event merge checkout with the second
parent equal to the proposed head. Confirm tree equivalence separately.
Check Python and pytest versions, selected package version hashes
(SHA-256 of UTF-8 version strings; null means not found), input,
inventory, checker and output hashes. These fingerprints do not attest
the imported code. Never promote a failed, absent or partial diagnostic
batch, or an artifact from another event, to passing evidence.

**A1 · INT-017 supplemental checks.** Require the three IDs in
`tests/test_manager_metadata_seed.py` in child 12. Compare startup,
delegation and actual insert declarations separately. The focused
command in a disposable checkout is:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider --noconftest tests/test_manager_metadata_seed.py
```

Do not run the Manager, helper or SQL for this check. The ordinary
selector may load installed PostgreSQL drivers to block connections.
Require 885 cases across 40 invocations and 8/144/8 uploaded files.
This does not qualify startup, database behavior or the full 119 suite.

**A1 · Required import negatives (089, partial).** In a disposable
checkout without operator configuration, service sockets or network
access, require all 24 outcomes, not only the job total:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -c 'import sys
blocked=("psycopg2","psycopg")
for name in blocked:
 assert name not in sys.modules
 sys.modules[name]=None
import pytest
out=pytest.main(["-q","-p","no:cacheprovider","--tb=short",*sys.argv[1:]])
assert all(sys.modules[k] is None for k in blocked)
assert not any(k.startswith(("psycopg.","psycopg2.")) for k in sys.modules)
sys.exit(out)' \
  tests/v4/test_source_lock.py::test_required_yaml_import_failure_blocks_source_check \
  tests/v4/test_release_manifest.py::test_required_verifier_import_failure_blocks_signature_check \
  tests/v4/platform/test_onboarding.py::test_source_bound_required_import_failure \
  tests/v4/test_pf3_execution_events.py::test_native_identity_requires_uuid_provider \
  tests/test_identity_repair_manager_api.py::test_manager_driver_import_failure_preserves_unavailable_reason \
  tests/test_forbid_unknown_fields_coverage.py::test_config_yaml_requires_msgspec
```

Require source check exit 7, manifest check exit 2, no integrity
fallback, and denied onboarding without runtime or venue effects.
Reject unverifiable native IDs without coercion, require unavailable
errors from both Manager roles and verify configuration fields still
distinguish required from zero after restoring imports. Never supply
a real DSN. For the Manager driver-absence control block both psycopg
module roots before collection. The ordinary isolated selector may
import the installed drivers to deny connections.
Use synthetic inputs only. These outcomes do not waive the import
scanner or establish alert availability, signing or release authority.

**A1 / GAP-01.3 · local failure inspection.** Withhold failed batches
from the passing upload. Keep them in the original trusted private
directory only. Restore the producer's exact interpreter, checkout,
group, root and context, then use the reviewed checker:

```sh
python3 -B scripts/v4/check-ci-selection.py --inspect-failure GROUP
```

Require **exit 3 and** `CI selection: diagnostic only; batch did not pass`
on standard error to recognize a structurally consistent failed batch.
Every other result is unverified. Never map this status to success,
replace the original exit, rerun the test from the report or upload
failed evidence under a passing name. This command neither runs tests
nor writes reports. It checks the exact expected invocations before,
at and after the stopping point, binding the reviewed node IDs and
fixed reason classes. It rejects missing or foreign outcomes, ambiguous
redactions outside collection, malformed input, unsafe files, JSON
over 512 KiB per invocation and re-rendering drift. XML is compared as
bytes, not parsed. The same checkout and directory integrity assumptions
apply. This check cannot prove why the child failed, establish operator
trust or authorize sharing. Retention of hosted failures remains open.

**A1 / GAP-07 · seven restricted source references.** In a clean
checkout with the reviewed history, compare the four published
declarations with the following historical bytes:

```sh
git --no-replace-objects show ca4e853f4c8b42032a92e735373992148f6d5b4e:docs/NT_V4_V3_MODERNISATION_PLAN.md | sed -n '1537,1541p;1566,1569p;1651,1656p;1748,1752p' | sha256sum
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider tests/v4/test_plan_traceability.py -k 'gap07_rejects_reassigned_source_references or gap07_register_identity'
```

Expect SHA-256 `c79b86ae79175a8962a5bdaab3771105a986013e6ecfedc75aeff0402a45de4b`
(20 ordered UTF-8 lines with LF) and two passes. Preserve the original
labels and assignments. Do not update the expectation from candidate
text. Independent reconciliation to the restricted originals and a
signed evidence index remain mandatory; keep those inputs outside Git.

**A1 / GAP-01.3 · ordinary step decisions.** Before comparing PF2
outcomes, independently verify both events for this validation branch.
Use the trusted GitHub run and current attempt, not an ID extracted
from a log. Verify the head and actual checkout separately. Compare
the workflow bytes on head and PR merge; require identical reviewed
SHA-256 before supplying the digest. The checker is offline. It
allowlists the reporting, native counterpart, Accounting overlap and M2B
workflow revisions. It cannot establish which bytes ran or authenticate
the input.

Supply four compact JSON lines on stdin, one pair per event, push
first. Project only these arrays from the corresponding Actions API
responses, preserving integer IDs exactly. No logs or raw payloads.

1. `actions/runs/RUN`: `[.id,.event,.workflow_id,.path,.head_branch,.head_sha,.run_attempt,.repository.full_name,.head_repository.full_name,.status,.conclusion]`
2. `actions/runs/RUN/attempts/ATTEMPT/jobs`: `[.total_count,[.jobs[]|[.id,.run_id,.run_attempt,.head_sha,.name,.status,.conclusion,[.steps[]|[.number,.name,.status,.conclusion]]]]]`

```sh
python3 -I -B scripts/v4/ordinary_ci_steps.py HEAD_SHA WORKFLOW_SHA256 PUSH_RUN PUSH_ATTEMPT PR_RUN PR_ATTEMPT
```

Require exit zero. Preserve the emitted job IDs and ordered step
decisions separately from test results: 62 ordinary successes, 19
static and three M2A skips, plus 29 runner successes per event.
Reject partial reruns, mixed attempts and runner layout drift.
Review changed workflow steps or runner conventions independently
before changing expectations; never infer checkout from metadata.

**A1 / GAP-01.3 · offline upload reconciliation.** For the reviewed
Accounting-overlap or M2B receipt workflow, verify the inventory SHA-256 against both
checkouts. Use independently trusted UTC time while the artifacts are
available. Append two more compact JSON lines after the four above:
push then PR, each `[total_count,listed_count,reports,observations]`.

- Before filtering, require the full Actions artifact listing (all
  pages; no omissions or duplicates). Keep the two counts. Project
  **every** NT-V4 report for this run and attempt; investigate unexpected
  names separately. Do not silently discard a malformed name.
- Each API row in `reports` is `[id,name,workflow_run.id,workflow_run.head_sha,size_in_bytes,digest,expired,created_at,expires_at]`.
  Preserve the `sha256:` prefix, Boolean and UTC timestamps.
- Separately check the corresponding job and upload step boundaries,
  not a match anywhere in test output. In the table's producer order
  supply one `observations` row per successful upload:
  `[job_id,action_commit,artifact_name,file_count,artifact_id,zip_digest_hex]`.
  Use the pinned action commit and raw 64-digit lowercase digest from
  that step. Reject missing, ambiguous or conflicting evidence before
  projection. No archives, raw logs, paths or executable input.

```sh
python3 -I -B scripts/v4/ordinary_ci_steps.py HEAD_SHA WORKFLOW_SHA256 PUSH_RUN PUSH_ATTEMPT PR_RUN PR_ATTEMPT --uploads INVENTORY_SHA256 YYYY-MM-DDTHH:MM:SSZ
```

Require exit zero, three distinct reports per event and matched ID,
digest, count and job. Require availability at the observation time
and expiry 86,340–86,400 seconds after creation (never past 24h). Retain the output with its source projections.
This check relies on independently verified inputs. It does not prove
archive contents, uploaded bytes, job isolation or signed retention.

**A1 / GAP-01.3 · direct Migration projection.** Check both exact
checkouts and the reviewed workflow above. Use a fresh copy of the
four ordinary API lines (not the upload lines), then append two compact
JSON lines, push then PR. Verify the full job, runner step boundaries
and result stream independently. Do not project a filtered set of passes.

- Supply `[run,attempt,head_sha,job_id,22,started_at,completed_at,rows]`
  from Migration test suite → Run static-only migration tests. Use
  UTC whole seconds from the matching job's step, including its last
  second. Check the step identity independently of the timestamps.
- Each row is `[timestamp,nodeid,outcome,percent]` in original order.
  Preserve seven-digit fractional UTC seconds with a final Z and the
  integer progress value without the percent sign. Reject missing,
  truncated, conflicting or unparseable results before projection.
  Never pass raw logs to this checker.

```sh
python3 -I -B scripts/v4/ordinary_ci_steps.py HEAD_SHA WORKFLOW_SHA256 PUSH_RUN PUSH_ATTEMPT PR_RUN PR_ATTEMPT --migration
```

Require exit zero and both matched `migration` projections, each
138 passes in order, across 13 source files. LF-joined IDs plus final
LF have SHA-256 `ecef429e956db70750aba8b108293414890fba599b72009d0f9409cd436d8a02`.
Check runner format changes independently. This projection cannot
authenticate the inputs, prove the initial collection or supply JUnit.
Keep upload, direct result and step checks distinct.

**A1 / GAP-01.3 · M2B offline repeat.** In the reviewed
`m2b-fixture-contract` job use its clean, network-isolated environment
and pinned interpreter. Keep the inherited 25 GB free-space floor
and Linux directory-sync support. Require the full fixture run and
separate PF2 pair as before. The additional command is:

```sh
python3 -B scripts/v4/m2b_fixture_receipts.py run
```

On each ordinary event independently verify the workflow, checkout,
tree and parents and set `NTV4_PF2_JOB` as in the PF2 instructions
below. In the matching job and attempt's isolated execution step
require exactly one complete `NTV4_M2B ` line from this invocation.
Remove only the runner timestamp and supply the ASCII line including
its LF, then EOF, to the reviewed checker from the repository root:

```sh
python3 -B scripts/v4/m2b_fixture_receipts.py verify
```

Require exit zero and the 49-case result before counting any of these
repeats. Check the sorted full ID list in `CASES`: Python default
JSON array, ASCII, no newline, SHA-256
`bc27c562ad34e1c7ed481fe2a48cde16cd5b965b3332fac38bfed47ed3a019f3`.
The six durability cases include a real sync on a temporary directory,
rollback failures and failed parent syncs. Visible staging alone cannot
prove durability. Do not infer independent retention, safety of module
imports, or broad-suite coverage from the child evidence. Reject
missing, extra or conflicting records even on a successful job.

**A1 · acquisition fixtures.** In a disposable checkout, without
network, services, databases or operator directories, run:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider --noconftest tests/v4/m2b/test_acquisition.py
```

Require 47 passes, including both candidate representations, window
edges, distinct owners on one root, interrupted staging, verified retry
and revocation after the first call. Negative controls use only fixture
objects and temporary files. Streamed rejections use caller cleanup.
Do not infer external data acquisition, live recovery, actual disk
capacity or a reduction in the historical uncovered count.

**A1 · provider planning and catalog identity.** In the same isolation,
with the reviewed native dependency, select only these test IDs:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider --noconftest \
  tests/v4/m2b/test_binance_archive.py::test_plan_binds_policy_and_enumerates_every_archive_and_checksum_url \
  tests/v4/m2b/test_catalog.py::test_materializer_rejects_noncanonical_or_unsupported_duration \
  tests/v4/m2b/test_binance_archive.py::test_offline_plan_rejects_invalid_inputs \
  tests/v4/m2b/test_binance_archive.py::test_offline_plan_never_schedules_unresolved_streams \
  tests/v4/m2b/test_catalog.py::test_offline_catalog_checks_selector_and_native_identity \
  tests/v4/m2b/test_catalog.py::test_offline_catalog_duration_and_price_contract
```

Require 21 passes (two prior controls and 19 additions). Inspect the
negative controls for policy rejection before resolution, no archive
requests on unresolved siblings, selector order, duplicate instrument
IDs, wrong venue and invalid durations or prices. No acquisition,
catalog materialization, data qualification or database proof. Do not
expand this local selection to the full files without checking authority.

**A1 / GAP-01.4 · offline counterparts.** Run the following in a clean
disposable checkout with the reviewed test dependencies, network and
service sockets unavailable and no operator directories mounted:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_a1_no_v2_paths.py
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider tests/v4/test_ci_selection.py -k 'pf2_ or native_identity'
```

Require all 17 static and disposable slot cases. Check the ordinary
Migration verbose log for each slot ID passing once. No skipped
counterpart counts as a pass. Do not create, open, list or copy
operator credentials. Never use an installed service for this check.

On **each** ordinary event verify terminal success and the exact
workflow, run, attempt, job identities and producing steps. Require
one complete line beginning with `NTV4_PF2 ` from each of:

1. Migration test suite → Run V4 governance and fleet source-lock contracts.
2. m2b-fixture-contract → Run the complete fixture contract without network.

Strip only the runner timestamp. Supply those two ASCII lines, in
that order, with one LF each and EOF on standard input. Never interpret
logs as shell text. Use the independently reviewed observer with pytest
installed. Set `NTV4_PF2_JOB` from trusted run and Git metadata, never
from report contents. Fields separated by spaces: event, run ID, attempt,
head, event SHA, actual checkout, tree, then actual parent SHAs in order.
The push checkout must equal the head. Both PR jobs must use the event
merge with the expected base and the head as second parent. Compare
the tree and parents to Git independently before running:

```sh
python3 -B scripts/v4/pf2_native_receipts.py --verify-pair
```

Require exit zero, 17 exact lightweight skips paired to the same 17
native passes and one version 1.224.0 distribution. Record the package
file count and both digests with the job identities. The observer checks
loaded files against the installation's RECORD, including the reviewed
PyO3 aliases and Rust namespace layout. This is not independent proof
of wheel origin, a deployed runtime, or an independent protected gate.
If any line, job or match is missing, ambiguous or invalid, stop and
preserve the failure. Never infer success from a green job alone.

**A1 / GAP-01.2–.3, .7 · direct governance selection.** Require
`governance` only on the lightweight side of the pair. The reviewed
`count` is 6,909, including the 17 exceptions, and `ids_sha256` is
`b5d0bc5e054ade42659be8719d258e0de1035197f012139a5b93ccc12ebe9e9c`.
Sort the complete distinct node IDs lexically, encode each in UTF-8
with one LF and hash the concatenation. Independently collect the
44 files in the ordinary governance array in a disposable checkout.
Disable bytecode, pytest cache and plugin autoload. Do not accept
a change in generated parameter IDs on the strength of a count.
Review the differences against pinned sources and the target pytest
version before revising either value.

In the lightweight observer only, use `pytest_make_parametrize_id`
for automatic exact `str` and `bytes` values longer than 100
characters or bytes, respectively. Return the argument name, exact
type name and full lower-case SHA-256 joined by hyphens. Hash UTF-8
for text or the original bytes, with no added LF. Do not alter explicit
IDs. Bare pytest collection is not the observer's inventory.

To reproduce independently on the diagnostic parent with pytest
9.0.2, retain the selected items at collection finish. For each of
the eight single-argument cases above the limit, replace only the
outer parameter label, using the actual `callspec.params` key and
value. Three streams, two entries, one reply, one request and one
adapter body change. Compare all other 6,901 IDs exactly. With
argument name and zero-based `callspec.indices` index concatenated
instead, the sorted LF digest must reproduce the rejected hosted
inventory recorded in the plan, not the candidate format. Retain
all 17 native counterparts and require the full ordinary pair.
These labels identify cases, not runtime payloads. Keep independent
source and decorator checks; an explicit label can mimic a generated one.

Require 6,892 passes and exactly those 17 skips on each ordinary
event. Check the 15 import-denial IDs from the four V4 families
above; the six Manager driver cases and three msgspec cases are
separate. Do not add these totals to overlapping inventories.
Run the isolated observer and receipt regressions with:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider tests/v4/test_ci_selection.py -k pf2
```

**Inventory rejection only.** In the failed Migration step read
`NTV4_DRIFT counts`: collected, selected and distinct selected totals,
then seven 0/1 failure flags and the computed full digest. The flags
mean prior observer error, repeated validation, different multisets,
missing required PF2 cases, duplicates, count drift and digest drift,
in that order. `NTV4_DRIFT ids` gives the zero-based offset followed
by concatenated 12-hex prefixes of SHA-256 for individual sorted
distinct UTF-8 IDs **without** LF (128 per line, first 8,192 only).
Compare offsets and tags against independent local collection of the
same revision. These synthetic tags can collide and are not secret.
Never send operational values through this check. No raw IDs or
parameters in diagnostics. Require full-digest reproduction, review
and passing events before acceptance. Missing, conflicting or truncated
evidence leaves the mismatch unresolved.

**A1 / GAP-01.3 · Accounting overlap.** First verify ordinary steps as
above. For each event use only one successful Accounting job and attempt
on the exact head. Check job ID, event and actual checkout independently.
Push must check out the head. For a PR verify the tested merge parents
and tree. Use the independently observed event checkout SHA below.

Read only complete `NTV4_LANE ` frames after removing the runner timestamp.
Reject malformed, additional or out-of-step frames. Keep their original
order and one LF per frame. Require the following step boundaries:

| Step | Role | Passed / deselected in test_release_lane.py |
|---|---|---|
| Assert accounting source and schema reuse boundaries | reuse | 3 / 101 |
| Run the accounting release lane | phase1 | 97 / 7 then 3 / 101 |
| Run isolated accounting fixture regressions | isolated | 7 / 0 |
| Run the Phase 2 accounting release lane | phase2 | 3 / 101 |

Supply just those five lines on standard input to:

```sh
python3 -I -B scripts/v4/accounting_lane_receipts.py EVENT RUN_ID ATTEMPT EVENT_CHECKOUT_SHA
```

Each frame binds SHA-256 digests of four NUL-separated context fields
in argument order, the step role, the sorted passed IDs and the sorted
deselected IDs. Encode in UTF-8; terminate each ID with LF, retaining
duplicates. Require successful setup, call and teardown. Missing or
malformed diagnostic data is not a successful comparison. The hook does
not change pytest selection or exit status. Require exit zero separately
from the comparator, which checks reported outcomes but cannot authenticate
a log, step boundary or checkout. Use a trusted copy of the checker.

Count 104 distinct passes once. The reuse triple is part of the 97.
These reports do not resolve any database skips. For an offline check
using only syntax and inert child test bodies, run:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider --tb=short tests/v4/test_ci_selection.py -k accounting_report_pair
```

**A1 / GAP-01.7 · adjacent path checks.** Use full platform history:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider --tb=short tests/v4/test_github_governance.py -k adjacent_suite
```

The platform test compares path sets, not outcomes or content. The
Rust scope is files named `test.rs` or `tests.rs` or Rust files under
`test/` or `tests/` in the fork. Audit inline tests separately.
The browser scope is JS/TS test and spec filenames. Naming alone is
not a reason to execute an example, import a retired suite, remove
a control or waive an applicable check.

**Rust source inventory supplement.** For the same pinned source
as the A1 plan, compare the native subtree object first. On Linux,
count the output lines and hash the exact output (including final LF)
by appending `| wc -l` or `| sha256sum` to this read-only pipeline:

```sh
LC_ALL=C git --no-replace-objects grep -l -E '^[[:space:]]*#\[(test|rstest|tokio::test)\b' aa707f4019a4af75b138aefffbc8a84c6a313de7 -- 'nautilus_core/*.rs' | cut -d: -f2- | LC_ALL=C grep -Ev '/(tests?/.*|tests?)\.rs$' | LC_ALL=C sort -u
```

Expect 538 paths outside the existing 85, digest
`27eb7e3d39fa8ab5e49cf153051bd4c6e707983d3c37e8354c46454d20aa2dbe`.
These paths contain 6,125 `rstest` and 220 `tokio::test` markers,
including 73 immediately stacked pairs. They also contain 2,579
`case` and two `ignore` markers using the same prefix and word
boundary. These are lexical matches, not executable case counts.
Do not infer test outcomes or subtract ignored cases. Keep the
original named-path checks. Review drift before replacing any digest.

For each approved local companion object, verify commit and tree
against the role pins first. Use `git --no-replace-objects ls-tree -rz REV`
in that repository. Keep raw records with basename matching
`test_*.py` or `*_test.py` (including two suffix-only research/archive
candidates per role). Require regular blobs. Sort by full path bytes,
then SHA-256 the concatenated records, each encoded as Git mode,
space, `blob`, space, full object ID, TAB, path and NUL. No fetch.

| Strategy role | Commit | Paths | SHA-256 of records |
|---|---|---:|---|
| Legacy | `6459d02e87c91940a77d3e11556e36595e1b28d8` | 169 | `24e2b9345a711479846f97f94deb46cfaf992da2d7a46ea3a556a3af87831f99` |
| Fleet | `bb498649f9ecee152c397d2d7f8a731496609905` | 150 | `9baa5d63c18ff2efb1e753fa105c1158e9dec54521c18cef231136de497f8594` |
| Dependency | `69db9b679cea0276ddbf13fb6698cf4cd9ca93fa` | 151 | `cc2e638ed1a35ad0cf5eb30865399c83cdbce667d712d5a9cc3db0694218d7f5` |
| Validation | `058c7b49087f0b298b75127c1fba7e462153206e` | 152 | `aed934662a06c8d689d6ca2108a4baa61f5e08ca2c57bd6efb30d358abd9b6b8` |
| Comparison | `de68aaa86f624798980e9e42e5e6a6764b582ca2` | 169 | `c1f0a7c8f205d590cd4296b883c6c81a8d9d314f9bb117d2601b7f5e5b52ab98` |

There are 172 distinct path names, 150 common. Among the common names,
150 dependency blobs, 149 validation blobs and 126 legacy and comparison
blobs each match fleet. Validation changes `tests/test_order_sizing.py`
as recorded by the overlay. The two 169-file sets differ on the S99
composition and S11 deployed-delta tests. Do not substitute one role
for another. These observations describe locked trees, not passing cases.

**A1 / GAP-07 register check.** Use an ordinary full-history checkout:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider tests/v4/test_plan_traceability.py tests/v4/test_github_governance.py::test_platform_test_file_inventory_requires_disposition
```

Compare against the plan blob from
`git --no-replace-objects show ca4e853f4c8b42032a92e735373992148f6d5b4e:docs/NT_V4_V3_MODERNISATION_PLAN.md`.
Keep the original F01–F11 table separate from the old failure table.
For each of these five inputs hash the ordered UTF-8 lines, each ending
in one LF. Exclude headers, separators and blank lines:

1. The original 11 audit data rows.
2. The 168 file data rows.
3. The single 157 explanation row in the family table.
4. The 31 failure rows. First verify both current ID columns against
   the same ordinal. Replace just those columns by the historical
   failure column: `GAP-01/FAIL-01` and `ca4e853/GAP-01/F01` map
   to `F01` **only inside that historical failure table**. Keep the
   file ID, line and case including parameters unchanged.
5. The database file headings and data rows together, including
   the phase field. Require 223 distinct cases and 33 repeats.

Compare controls with the assigned phases even if a checkbox is marked.
The source check reads syntax only. It removes the parameter suffix
before matching a top-level function; a double colon inside a parameter
is not a class separator. Never reconstruct a missing receipt from
a name or count. For DB001–223 the separate identity check uses
pytest collection on temporary inert modules only:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider tests/v4/test_plan_traceability.py -k gap07_database
```

Require three passes. Compare all 223 names including 48 generated
IDs under the reviewed pytest version. The child uses `--collect-only`
and `--noconftest` with automatic plugins disabled. For parameterized
functions model only plain signatures and reviewed literal rows
(including the exact Decimal constant). For the other 175 functions
model names only, not signatures. Do not copy bodies, add real fixtures
or run database suites for this check. Neither this comparison nor the
definition guard proves actual collection or a database outcome.
Stop on ambiguity or drift. Preserve the original
registers and review changes against external evidence; do not update
a digest just to accept the working copy.

**A1 / GAP-01.9 · local skip identities.** Use the same GAP-07 command
on Linux. Compare the 22 skip-bearing source paths to regular tracked
blobs at the tested checkout. Require clean modes and matching raw bytes.
Review any line movement against the original register before changing
the mapping. The extractor reads pinned paths via directory descriptors
without following symlinks. It checks qualified syntax, not runtime
binding. For 126 and 159 include the unique module literal, and for
137 preserve inline parameter rows. The identity pin uses Python 3.12
`repr` of sorted tuples (file ID, historical line, qualified name,
static parameter inputs) in UTF-8. Hash changes require independent
review. Collection skips are tracked separately from the 256 ordinary
database skip occurrences; no repaired service, skip cause or passing
outcome follows from these checks.

**A1 / DEL-02.** On the same detached revision check the two workflow
files against the reviewed action pins and job permission declarations:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider --tb=short tests/v4/test_github_governance.py -k 'workflow_permission_boundaries or workflow_dependency_lock_exactly or release_workflow_is_least_privilege'
```

Inspect every job override separately from top-level permissions.
Do not execute a workflow to test a policy change. This is a source
check, not an audit of effective token rights or protected settings.

For Accounting, compare the CI-only strategy requirements at
`69db9b679cea0276ddbf13fb6698cf4cd9ca93fa` (file SHA-256
`fdc8d90aa038c4c79d55229b0efff4c346cdf634d1e036954d5016851abe3a6d`)
with `runner/requirements-ntcore-build.lock` and
`runner/requirements-runtime.lock` on the reviewed platform. Check
Manager inputs separately. At this revision the three locks have
29, 7 and 29 hashed package rows respectively.

| Package | CI-only | Required at guarded Accounting report |
|---|---|---|
| packaging | 26.4 | 26.3 |
| certifi | 2026.11.20 | 2026.10.23 |
| charset-normalizer | 3.5.3 | 3.5.2 |
| cryptography | 41.0.7 | 50.0.2 |
| msgspec | 0.20.0 | 0.22.0 |
| pyarrow | 23.0.1 | 22.0.0 |
| PyYAML | 6.0.1 | 6.0.3 |
| requests | 2.31.0 | 2.34.2 |

Packaging comes from the build pin; the other seven are runtime pins.
Run the source and disposable metadata controls:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider --tb=short tests/v4/test_ci_selection.py -k 'accounting_receipt_requires_final_versions or accounting_replacement_versions_match_reviewed_lock_inputs'
```

Require 17 passes. In each isolated, migration and strategy batch,
check the lowercase hex SHA-256 of the exact UTF-8 version strings
in `distributions` against the final column. For these eight packages
a missing or different version blocks the reporting parent. The
Migration **job** has separate inputs. Do not infer child import
provenance from the parent's installed-distribution metadata. Verify
all distinct dependency roles and actual installed files independently.

**A1 / R12 and R11.** Run the GAP-07 command above on a clean detached
candidate. Compare the execution-table edges with §§20.3–20.4 and
A5/A6 before accepting a changed table digest. The handoff graph
models prerequisites at the gate level; it does not schedule tasks,
test an installation or verify signatures. Require one operator
download, `NT-V4-<version>.tar.gz`, and independent bootstrap trust.
Match the frozen manifest digest through qualification, promotion,
stable verification, shadow and both directions of rehearsal.

Record three distinct, independently verified signer identities for
the RC, stable receipt and A6 transfer index. The rehearsal uses
`synthetic-candidate`, `synthetic-stable` and `synthetic-transfer`
only. None identifies or appoints a real signer. Custody and review
are separate from these assignments. Block actual qualification on
missing signers, missing approvals or a changed digest. Never infer
production authority from the rehearsal.

For file 001, run the full migration group on a disposable checkout.
Keep the existing BTC/ETH CSVs read-only. The checker verifies committed
bytes before fixture setup. The test regenerates in a temporary directory,
compares exact bytes and frames, and separately perturbs NumPy log and
exp by one representable step. If any comparison fails, stop. Preserve
the failing checkout, package identities and digests. Do not regenerate
in place, lower precision or discard a failed event after a green retry.

PF3.3 is implemented-verified as a static/non-live batch at
`d5714031d3fca85c7ba75f09aaccb18e852f264b`; exact-head push run `48900788908`
and pull-request run `48900797619` are terminal-success across all five
required jobs. It has no runtime effect.

This guide consolidates the intended user/developer/operator workflow. It contains no live credentials and does not authorize service, database, account or exchange actions. Commands marked **proposed** do not exist until their implementation task is approved and completed.

## PF9 read-only dashboard

The separate V4 entry point is `/static/v3/v4.html` on the manager's existing
static mount. It only reads `GET /api/v4/dashboard`. The normal V3 home page
and V3 command bus are independent. The static shell carries no account
information. Viewing the projection requires an authenticated subject and
an explicit `dashboard:read` scope. A trusted server adapter must supply
`app.state.v4_dashboard_reader(subject)`, filter by authorized account and
strategy **before** returning evidence, and return only safe display fields.
Its response must bind `subject`, `strategy_ids` and the PF7.1 `envelope`
to signed-journal evidence. The reader must authenticate that evidence.
The route checks its declared source, reader binding and strategy references,
and rejects arbitrary diagnostic messages. It does not verify signatures.
No live reader or scope issuance is installed by this change. Existing users
without scope see a denial. A missing reader returns unknown. Do not use
the synthetic test server to serve real data.

Check the source, epoch, journal watermark, UTC as-of and calculator version.
Fresh describes the age of the projection, not trading readiness. Polls follow
a 1.5-second start-to-start cadence with a 1.8-second request timeout.
At ten seconds the view suppresses old figures.
Missing evidence, errors and denied access are not zero balances. Never infer
flatness or restart safety from an empty table. Open a strategy by name for its
scoped observations and command receipts. Under Reconciliation, View reveals
the supplied check detail. An uncertain receipt requires reconciliation, not a
retry. Journal JSON exports the visible snapshot with its timestamp, method
and watermark. Treat the export as sensitive financial data. No control
here changes trading state.

For offline verification on a machine with cached dependencies and Chrome:

```bash
npm --prefix tests/ui ci --offline --ignore-scripts --no-audit --no-fund
tests/ui/node_modules/.bin/playwright test --config tests/ui/playwright.config.js v4_dashboard.spec.js --output tmp/pf9-results --trace on
```

This selected test uses synthetic PF7 receipts on loopback. Inspect
`tmp/screenshots/NTV4Dashboard/` and `tmp/pf9-results/` for screenshots
and traces. Compare the read-only states to §20.23 and the existing Obsidian
theme. CI retains the synthetic evidence as a revision-labelled artifact.
Release-topology browser qualification is separate. Roll back the dedicated
page, route, adapter, tests and corresponding CI and lock entries together.

## 1. Operating principles

These are the proposed V4 operating contract. Account exclusivity, S11 Spot, user-only treasury, REDUCING/HALTED gating and quiescent cutover are previously approved design inputs; the exact launch fleet/host and all implementation remain subject to the plan's section 18 decisions.

1. NautilusTrader is the sole execution engine and internal order/position authority.
2. One strategy/LiveNode has one exclusive account/subaccount and credential set.
3. The manager owns desired lifecycle and durable commands; it does not trade directly.
4. The signed observer and journal own financial evidence/calculation; the UI is projection only.
5. Missing/incomplete external evidence is unknown, never flat/zero/absent.
6. Reconciliation readiness does not resume a strategy. Only persisted desired state plus all risk/authority gates can do so.
7. V3 and V4 never have concurrent execution authority for the same account scope.

## 2. Session start and handoff

At every new session:

1. read repository `AGENTS.md`, `AGENT_MEMORY.md` and `SESSION_MEMORY.md`, then reconcile them with the canonical plan and current Git state;
2. run read-only `git status --short --branch`, `git log -5 --oneline --decorate`, remote-ref verification and `git worktree list`;
3. compare recorded platform/strategy/fleet-lock commits to current refs;
4. recover the exact approved task range and exclusions;
5. revalidate findings only in affected files changed since the recorded baseline;
6. stop if the worktree is not the approved isolated V4 worktree or unrelated changes overlap.

Update session memory at meaningful milestones with exact files, commands/results, blockers, branch/commit and next approval. Agent memory contains durable constraints/decisions and links, not the full report.

## 3. Environment classes

| Environment | Data/credentials | Permitted purpose | Trading authority |
|---|---|---|---|
| unit/source | mocks, temporary files/SQLite | fast contracts, calculations, static provenance | none; network denied |
| disposable integration | unique temporary Postgres/Redis/catalog | migrations, replay, crash/restart, API integration | none; no exchange credentials |
| simulation/backtest | historical/synthetic data | strategy signal/sizing/risk/accounting parity | none |
| Binance demo/paper | dedicated non-production account and keys | adapter/reconciliation/rate/operational qualification | separate explicit non-live task approval |
| production | unique live account/subaccount keys | approved release only | explicit per-account cutover authorization |

Never reuse production volumes, DSNs, secret files, account keys or host paths in the first three classes.

## 4. Source and build provenance

On 2026-12-23 the user designated `msaineelesh` as the NT-V4 release
reviewer **only if independent of both the release author and signer**.
Verify this separation for every release; if it fails, require another
designated independent reviewer. The user designated `neelesh` as the
offline signing custodian. Distribute the public verification key through
a separate trusted channel. A name does not establish independence or a
trusted fingerprint. An embedded key cannot authenticate itself. The
trusted key remains unprovisioned. Online installation comes
first. The offline bundle must be ready before the final cutover rehearsal.
These decisions do not authorize key access, signing, publication, GitHub
settings changes, deployment or production actions.

The development-only fleet lock (`config/v4/fleet.lock.yaml`) binds:

- platform remote/commit/tree;
- strategy remote/commit/tree;
- Nautilus upstream tag/commit and exact project patchset hash;
- Python/Rust/frontend lock hashes;
- migration head/schema compatibility range;
- image name/digest/SBOM/attestation;
- configuration/deployment revision hashes;
- strategy/account binding IDs without secrets.

The verifier must fail on a dirty/unexpected source, missing patch, mutable tag, untracked runtime code, config drift or migration mismatch. Build metadata is exposed read-only through the manager and included in release evidence.

Trust contract:

- parse YAML with duplicate-key/alias rejection and hash/sign RFC 8785 canonical JSON;
- verify normalized remote URL, commit and tree object, exact executable/config hashes and patchset—not merely a local branch/tag name;
- deny tracked/untracked dirt under runtime paths; an explicit development allow-list makes the manifest release-ineligible;
- verify OCI `sha256:` digest, SBOM predicate/digest and allow-listed attestation signer in release mode; `not_built` is development-only;
- lock updates require the designated deployer plus repository-required reviewer. Until protected-branch/signature/attestation identities are configured and proven, a lock is development evidence only;
- stable exits are `0` pass, `2` schema/canonicalization, `3` source/remote/dirt, `4` core patch, `5` config/migration, `6` image/SBOM/attestation, and `7` unavailable evidence/I/O; no secret values appear in output.

Distribution boundary:

- Git contains source, Docker/Compose, schema/migration, dependency locks, tests, installer code and non-secret examples—not wheels, image archives, databases, runtime data, caches, logs or secrets;
- GitHub Releases contain the exact compiled wheels, signed `release-manifest.json`, checksums, SPDX SBOMs, one operator archive and its mandatory online and indexed split offline payloads.
  Require both online and preloaded offline qualification on Ubuntu 24.04 AMD64 and ARM64
  with the same signed installer and precompiled wheels before release. Verify stable installation
  before shadow comparison. No target compilation is permitted.
- GHCR contains `nt-v4-*` runtime images; release/deployment uses `image@sha256:<digest>` only;
- the runner image bakes the exact patched wheel, platform SDK and locked strategy tree/configs. Production has no `${STRATEGIES_DIR}`, SDK or other product-source bind mount;
- one release manifest binds platform commit/tree, strategy commit/tree/files/variant, upstream+patchset, wheel, images, Compose/config/schema, installer, CI evidence and rollback predecessor.

Cross-repository build context is assembled only in the release job. Proposed `scripts/v4/assemble-release-context.py` verifies both full commits/trees, runs `git archive` against explicit reviewed runtime allow-lists, rejects dirt/untracked files/symlink escapes/path collisions/unexpected files, produces a sorted SHA-256 inventory, and stages only the declared strategy, `nui/sdk`, required `ops/instrument_provider` client and release Docker/deployment inputs below `$RUNNER_TEMP/ntv4-release-context/<source-hash>`. That context hash is recorded in the manifest and image labels. No working-tree copy, submodule, floating branch, host source mount or generated context is committed.

The proposed compiled-wheel identity is `1.224.0+ntv4.p<12-hex-patchset>` with the full patchset SHA-256 in the manifest. The V4 product uses SemVer tags `v4.0.0-alpha.N`, `v4.0.0-rc.N` and `v4.0.0`; Nautilus package version and NT V4 product version are intentionally separate.

## 5. Development workflow

For each approved task:

1. focused discovery against the current baseline and relevant candidate branches;
2. minimal implementation through existing seams;
3. focused tests, including negative/adversarial cases;
4. independent code/reuse/financial review;
5. verification in the target non-production environment;
6. docs, memory, changelog and handoff;
7. scoped commit/push only under the approved Git workflow.

Do not broaden test or refactor scope without a concrete regression risk. A pre-existing failure is recorded; a failure introduced by the task is fixed before dependent work. Placeholder code, syntax checks or an unconnected UI cannot complete a task.

For M2A Compose validation, the approved implementation must use a checked-in non-secret validation env file, fixed isolated project namespace, internal no-egress network and validation-only services/volumes. The resolved config and tests must reject runners/observers, exchange/key/secret mounts or values, production host paths, Docker socket, external/persistent volumes and any non-internal network. M2A may exercise existing V3 migrations only in isolated disposable storage; it creates no V4 DDL/Alembic revision.

Git branch lifecycle after the exact task is authorized:

1. fetch and verify remote `main` without switching any existing checkout;
2. create one isolated `/home/neelesh/Workspace/nt-v4-development/<task>` worktree on `codex/nt-v4-<task>` from the full verified base SHA;
3. record platform base/tree, strategy source/tree, branch owner, plan hash and disk state in `SESSION_MEMORY.md`;
4. agents work only in disjoint assigned files; the coordinator is the only Git writer;
5. stage exact paths, inspect cached diff/secrets, run focused checks and make signed/scoped commits with `V4-Task`, `Platform-Base`, `Strategy-Source`, and `Plan-SHA256` trailers;
6. before push, fetch/review remote-main drift and merge it without rebasing or rewriting; rerun affected tests/review;
7. push the explicit task ref, then accept only CI whose `headSha` equals the pushed full SHA;
8. create a draft PR only under separately approved PR authority; require current checks, independent review and resolved conversations; use a merge commit for the controlled migration line;
9. verify remote `main` after an approved merge; update the fleet lock/change ledger; delete only the merged task branch after the remote/main evidence is recorded.

When a change spans both repositories, synchronization is deliberately one-way and serial:

1. implement and merge the strategy change first through its own protected task branch/PR;
2. record the resulting strategy full commit, tree and selected runtime file hashes;
3. open a separate platform task branch that changes the fleet/release lock to exactly those values;
4. platform CI fetches that immutable strategy commit with a short-lived read-only GitHub App token, verifies its tree/file hashes, and never follows strategy `main`;
5. merge the platform PR only after the exact cross-repository contract passes; a later strategy `main` advance has no effect until another explicit lock-update PR;
6. release only from the protected platform commit containing that lock. A platform rollback selects a previously supported manifest/lock; it never rewrites either repository or silently floats the strategy revision.

If the platform-side contract must land before strategy implementation, use a disabled schema/fixture contract with no runtime selection, then follow the same strategy-first lock update. Do not create mutually dependent unmerged branches. V3 fixes land on `maintenance/v3` first when V3 is the operational owner, followed by a separately reviewed V4 port with `V3-Source-Commit: <full-sha>`; they are never copied through an untracked directory.

Never use `git add .`, `git add -A`, direct `main` pushes, broad `git push --tags`, amend/rebase/reset/filter on shared history, tag movement or any force push. `maintenance/v3` receives V3-only fixes after V4 reaches `main`; every applicable fix gets a separate traceable V4 forward-port PR.

For a new developer workstation, clone the platform repository, verify its fleet lock, then clone `Nautilus_Strategies` at the lock's full commit into a sibling read-only source directory and verify the recorded tree/file hashes. Do not use a floating strategy `main`, copy strategy files into the platform repo, or deploy from these checkouts. Production installs consume Release/GHCR artifacts only.

## 6. Strategy onboarding

The strategy package supplies a versioned declaration for exact executable class/path and config path/hash, strategy ID/variant, product/OMS, instrument or selector, subscriptions, warm-up, data health, helper dependencies, risk limits, native execution client, message-bus/Actor/lifecycle-command transport, state/cache persistence topology and permitted runtime changes.

Onboarding gate:

- schema/config validation;
- account/product/mode and immutable binding validation;
- instrument precision/limits/mapping validation;
- historical coverage/gap/integrity validation;
- native registration and subscription validation;
- golden signal/sizing/exit/protection tests;
- simulation and, later, separately approved demo/paper evidence;
- restart/reconciliation/operator-pause preservation;
- accounting event-to-metric tie and export parity.

S1 V1C was selected on 2026-12-02. S1 implementation remains blocked until the fleet lock binds its exact executable/config and it uses the modern durable command lifecycle without changing V1C's signals, sizing, leverage or exits.

## 7. Exchange onboarding

An exchange is added through a supported Nautilus adapter plus the common binding/evidence/accounting/recovery contracts. Qualification records credentials permissions, environment/account identity, products/instruments, OMS/position/margin modes, precision/order constraints, market/execution data, reconciliation/report coverage, pagination/history limits, rate limits and health semantics.

Custom integration is permitted only for a demonstrated native gap and must not bypass RiskEngine/ExecutionEngine or create a parallel position book. The approved launch design is Binance USDT-M Futures (`HEDGING`) for S1 V1C/S3/S4/S5/S6/S8 and dedicated S11 Binance Spot (`NETTING`), initially on one Compose host. Actual deployed equivalence still requires read-only attestation. Dynamic Futures margin/leverage must be proven through the native adapter or a narrowly scoped LiveNode-owned configuration client with signed readback; that client may never submit/modify/cancel orders.

Credentials:

- one unique runner trade/read key per account;
- separate read-only observer key where Binance/account limits permit;
- IP allow-list where supported;
- transfer/withdraw disabled;
- secret version reference stored, never secret material;
- rotation requires signed account/permission re-attestation.

## 8. Database and accounting operations

Alembic is the proposed forward migration authority for V4. Before applying a migration in any non-disposable environment:

1. record database identity, current revision, backup/checksum and application/source lock;
2. run preflight queries for constraints, unknown values, free space, locks and affected row counts;
3. rehearse on a restored copy;
4. validate permissions, fresh install and upgrade paths;
5. define downgrade refusal/compatibility and recovery;
6. apply only under the approved task/deployment window;
7. run journal/reconciliation/invariant checks and record evidence.

PF1.1's current authority is the static, machine-readable contract in `docs/superpowers/specs/2026-12-08-v4-pf1-schema-identity-contract.md`, implemented at `ea530bd3db4223d2374f287180ce8b9823a800cf` and accepted by exact-head-SHA run `48422330849`. It binds 57 init sources, Alembic 001–018, 597 source-declared identities, 149 ordered callable lifecycles and 749 declaration-context scalar records. It distinguishes absolute instants, durations and legacy non-authoritative floating time fields; it records target owner/ACL profiles without pretending they are measured catalog state. Its `allowed_adoption_states` list is empty. Therefore an operator must **not** use `scripts/init-db.sh`, `02c_alembic_baseline_stamp.sql`, `alembic stamp`, replay of all init SQL, or `alembic upgrade head` as a V4 adoption procedure. SQL 57/58 lack populated upgrade revisions, init/Alembic authority remains split, restored-copy object/owner/ACL/dependency equivalence is unproved and no database rehearsal has run.

The future adoption task must start from a read-only restored-copy preflight and produce an exact catalog/privilege/checksum receipt, one deterministic exclusive apply plan, fresh-versus-every-supported-predecessor equivalence, old/new reader compatibility, populated downgrade refusal, backup/restore evidence and financial reconciliation before any writer is admitted. Its rehearsal requires separate approval and disposable or restored-copy infrastructure; PF1.1 did not contact PostgreSQL, run Docker/Compose or execute a migration.

PF1.2 is the static execution-authority contract in
`docs/superpowers/specs/2026-12-08-v4-pf1-execution-authority-contract.md` with
offline adversarial cases in
`tests/v4/fixtures/execution_authority_cases.json`. It binds the exact account
and mode, credential version reference, strategy/config/source identity,
LiveNode/deployment identity, accounting epoch, desired-state owner and
monotonic fencing generation. Acquire/renew/revoke/expire/supersede are
expected-version CAS operations; the fence is persisted before any future
native dispatch and an uncertain result requires reconciliation before retry.
`source_commit` and `source_tree` are exact 40-character lower-case Git object
IDs resolved from `config/v4/fleet.lock.yaml`; only configuration and
deployment digests are SHA-256 values. Expiry is also a durable expected-version
CAS transition, never an implicit local timeout.
Database loss, stale or duplicate identity, V3 restart resurrection,
credential rotation drift, incomplete reconciliation, open protection and an
unqualified fallback all deny entries and leave the scope stopped or
`REDUCING` according to the contract. Cutover is ordered and fallback
preserves venue/journal deltas; V3 and V4 never share execution authority.
PF1.2 is implemented-verified as a static/design-only contract at
`1ad574244c85fd0a574d32e5f625b99ed17608c6`; focused tests pass `8/8`, the
scoped governance/document/source-lock regression passes `229/229`, and exact
head-SHA PR run `48466398700` completed `success` across all five required jobs.
No credential, database, lease, runtime, exchange, deployment or cutover action
has occurred. The independent push run `48466392358` for the same SHA also
completed `success` across all five required jobs.

The documentation/lock-only receipt closeout is pushed at
`8462488d4b6cc37ca0a0b51841bcca22f35ddf70`. Its exact-head PR run
`48474791999` and push run `48474785874` completed `success` across all five
required jobs. PF1.3 discovery proved the need for an exact amendment for
`.github/workflows/ci.yml`, `config/v4/fleet.lock.yaml` and `README.md`; the
user approved those three paths. PF1.3 is implemented-verified at
`4b38ca2f89248364b186a625144a1d297a98ddb7`: focused tests pass `8/8`, the
broader non-live regression passes `77`, source-lock passes `156`, and the
independent adversarial review approved the frozen bytes. Exact-head push run
`48490691371` and PR run `48490697635` completed `success` across all five
required jobs. The coordinator receipt commit
`80f3d4641ba237a0af4000d1b1802fe73a90d722` also has exact-head push run
`48502290036` and PR run `48502298297` completed `success` across all five
required jobs. The contract remains static design evidence only: it enables no
runtime, endpoint, database, credential, exchange, deployment or cutover
effect.

PF3.1 is implemented-verified as static/non-live evidence at
`4ca57a2149c9d22ad5ba67c3b5144867edd20e78`; exact-head push run `48777190720`
completed `success` across classification, fixture-contract, lint/Compose,
migration and accounting-release jobs. It binds native `event.id` identity,
canonical replay fingerprints, partial/final fills, position/protection state
and explicit external attribution through the existing `events` table. The
strategy bridge remains a projection/journal adapter and never submits venue
orders or becomes an execution authority. Database-level uniqueness,
fail-closed admission, recovery, restore, runtime deployment, release and
cutover remain later, separately authorized work; PF3.2 and PF3.3 are accepted
static evidence, while PF3.4+ remains unapproved. The
coordinator receipt is documentation/lock evidence only and does not change the
static/non-live boundary.

The separate PF1.1 push run `48433893354`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/48433893354`)
failed only while installing Playwright OS/font packages on a changed Ubuntu
runner image; the complete PR workflow for the same SHA passed. It is retained
as an external runner-only incident and was not hidden by a CI change.

Never edit journal/source facts. Corrections are append-only compensating/reclassification events with source lineage, requester, reason and methodology version. A reset closes/creates an epoch under a reviewed workflow; it does not delete history.

Daily checks include observer single-writer lock, signed identity/modes, source coverage/pagination, ingestion watermark progress, journal conflicts, wallet/equity reconciliation, unknown/suspense events, valuation freshness and backup status. The on-duty operator owns a signed daily evidence record retained with operational audit data; a risk/accounting owner reviews exceptions. Proposed—not yet accepted—targets are one record per 24 hours, critical delivery within 5 minutes and acknowledgement within 15 minutes. Until owners, delivery path and SLOs are approved/tested, production readiness remains blocked.

Readiness-failure actions are explicit: duplicate authority, identity/mode drift, missing protection or ambiguous exchange outcome denies entries and pages risk/operations (missing protection may require an authorized REDUCING plan); incomplete source/journal/transfer/valuation keeps settlement `UNSETTLED` and denies entries; backup/restore failure blocks deployment/cutover; alert-delivery failure blocks new activation. None of these automatically clears an operator pause or sends an exchange command.

## 9. Lifecycle and operator commands

All commands return a durable command ID and lifecycle state. Queued/HTTP success is not trading success.

- Pause blocks entries and persists across restart; it does not flatten.
- Resume requests a new authority evaluation and cannot clear disabled/risk/kill state.
- Stop/restart does not flatten or change desired state.
- Reduce/flatten is a separate explicit command in REDUCING.
- Risk-stop reset and resume are separate actions.
- Protective orders remain managed until flat or replaced by verified venue-native protection.

The UI and logs show requester, reason, target, identity, state transitions, dispatch/ack/uncertainty, final verification and actionable failure.

### 9.1 PF3.2 static/non-live lifecycle evidence

PF3.2 makes the command lifecycle explicit: `queued` → `claimed` →
`dispatched` → `uncertain`/`verified`/`failed`, with stale expected-version
claims denied and terminal replay denied. A queued, claimed or dispatched command
is not a successful trading outcome; `uncertain` remains stopped or `REDUCING`
until fresh evidence verifies it and is never a blind-retry signal.

The accepted pure seam evaluates the approved control semantics without opening a
database or controlling a process: offline Start is supervisor-owned; Stop
persists STOPPED intent and fences automatic restart without flattening or
deleting history; pause persistence failure is a failed command; Resume and
Restart require current gates and complete reconciliation; Reconcile returns
typed order/position/protection evidence and never mutates a venue. The current
`nui_commands` schema does not admit `dispatched`, `uncertain` or `verified`, so
this batch deliberately does not persist the new vocabulary. Persistence,
supervisor wiring and runtime activation require a later approved task. The
focused suite is `15 passed`; the complete approved local static gate is
`298 passed`, and exact-head push/PR CI is green at the implementation SHA
`29c99d1d9ac859836c972ff9c5363fb0e1634f1d`.
The focused tests load the pure seam from `commands.py` with stubbed FastAPI and
database modules so this static contract remains runnable in the dependency-light
governance lane; the stubs are test-only and do not alter runtime behavior.

### 9.2 PF3.3 static/non-live native state and restart evidence

PF3.3 binds restart/resume decisions to native NautilusTrader order, position
and protection evidence. The pure normalizer preserves native identifiers,
statuses, order phase and explicit protection-to-position identity; it does not
calculate quantities/PnL or create a parallel position book. The pure evaluator
is supervisor-owned and never persists state, starts a process, reads a
database, contacts a venue or mutates an order.

Every listed order phase is tested. Restart/resume is entry-ready only after a
fresh complete reconciliation with no uncertain native commands, the correct
native authority and active/attested protection explicitly correlated to every
open position. Incomplete or malformed evidence, unrelated/inactive protection,
wrong authority and direct manager dispatch fail closed. Persisted operator
stops remain `STOPPED` and fence restart; risk stops remain `REDUCING` while
protection is managed until flat or verifiably replaced.

The focused suite is `27 passed`; the final bounded static gate is `273 passed`,
the independent adversarial review approved the frozen snapshot, and exact-head
push/PR CI runs `48900788908`/`48900797619` are green across all five required
jobs. This batch has no database, credential, venue, Docker, deployment,
release or cutover effect.

### 9.3 PF4.2 static/non-live risk-stop and protection evidence

PF4.2 is approved only for the exact bounded static/non-live paths in
canonical-plan section 20.12. The pure command seam validates persistent
operator/risk/KILLED stop evidence, exact-Decimal entry limits, explicit
NautilusTrader authority, supervisor-owned restart/reset fencing and the
continued reduce/protection lane. The native reconciler seam qualifies every
open native leg only from complete, generation-matched protection evidence.

These helpers do not persist a latch, clear a stop, start or stop a runner,
submit/cancel/flatten an order, read credentials, contact a venue or write a
database. Missing or malformed evidence remains stopped/`REDUCING`; a boolean
summary cannot bypass the attested per-leg coverage result. PF4.2 remains
implemented-verified at `9f77c02f5992fab99be78b34261daf6edae8bc20`; focused
GREEN is `27 passed`, the final bounded local gate is `1390 passed`, and
exact-head push/PR runs `49689420380`/`49689427750` are terminal-success across
all five required jobs. The first candidate's dependency-light loader defect
and failed runs remain recorded in the coordinator evidence. The
documentation/lock-only receipt commit `0824becd53d6971567cbbbfc520ae3e6184779cf`
is accepted by exact-head push run `49700653834` and pull-request run
`49700662258`, both terminal-success across all five required jobs. PF5+,
database/DDL, credentials, venue, Docker, deployment, release and cutover
remain unapproved.

## 10. Reconciliation and recovery workflow

1. detect and persist discrepancy;
2. restrict exposure-increasing activity for the affected binding/instrument/account;
3. collect one complete, bracketed venue evidence generation;
4. distinguish observation, internal-record repair and exchange-changing proposal;
5. validate ownership, lifecycle, policy, risk, order constraints and protection;
6. persist authorized recovery intent before dispatch;
7. dispatch only through the owning LiveNode/native client;
8. record acknowledgement or uncertainty without assuming exchange/DB atomicity;
9. verify with a fresh complete generation and native cache/portfolio tie;
10. evaluate desired lifecycle without automatically resuming.

On timeout/crash, query the same client order/command identity before retry. Missing pages/history remain unknown. Never create/reverse/close exposure to match stale intent.

Every recovery transition is an expected-version CAS with actor, scoped owner lease, evidence generation and reason. Lease expiry permits reviewed handoff but never proves “not sent.” `Rejected`, `Failed`, `Expired`, `Escalated` and `Completed` are terminal; `NoOpVerified` requires a fresh complete generation proving the postcondition already holds. Settlement episodes independently move through `UNSETTLED` → `VERIFYING` → `SETTLED` or `BLOCKED`; time may escalate but never creates completeness. Entry requires current exact-generation `SETTLED` plus all lifecycle/risk/authority gates.

## 11. Observability and incident response

Minimum signals:

- process liveness, dependency readiness and trading readiness separately;
- current source/image/config/schema/binding revisions;
- exchange connectivity, account identity/modes and rate utilization;
- data subscription/warm-up/gap/freshness;
- native execution queues/cache/reconciliation completeness;
- desired/effective lifecycle and latches;
- observer lock/source coverage/journal/reconciliation/valuation freshness;
- command/recovery state and uncertain outcomes;
- database/Redis/storage/backup/restore and alert-delivery health.

Incident response preserves evidence first, fails closed, scopes impact and avoids broad restarts. A restart never clears desired state or ambiguity. Operator actions use command IDs and are audited.

## 12. Backup, restore and disaster recovery

Backups include PostgreSQL plus fleet/config/migration/source manifests and any native cache state required for correct restart. Restoration is tested in isolation:

- verify checksums and migration revision;
- rebuild financial projections from immutable facts;
- detect commands/orders that were uncertain at backup time;
- obtain fresh venue evidence before any retry;
- prove no stale process/credential can submit;
- preserve paused/disabled/risk/kill state;
- measure RPO/RTO against approved targets.

Restoring an old database does not undo venue executions. Reconcile and ingest all post-backup venue facts before readiness.

## Mandatory security phases before deployment

**DEC-2026-12-31-SECURITY.** Use the [canonical phase requirements](NT_V4_V3_MODERNISATION_PLAN.md#mandatory-security-phases-before-deployment)
as a blocking checklist. The decisions are approved; the runtime evidence
is outstanding. This section authorizes no deployment or operational test.

- [ ] **Phase 1 — Reconciliation.** Compare Manager and runtime results
  on the same evidence. Inspect the installed package: one read-only
  evaluator, no Manager cancellation or database code in the runner.
  Missing account coverage must deny entry.
- [ ] **Phase 2 — Database readiness.** Verify native PostgreSQL and Redis
  lifecycle and shutdown without custom PID 1 wrappers. Record native probe
  results separately from each consumer's authenticated capability check.
  A green probe with a denied writer or stale consumer must not clear
  readiness. Confirm migration succeeded by exit status, not probe status.
- [ ] **Phase 3 — Privileges.** Review the resolved network, mount, secret
  and role inventory. Verify public DB/cache access, excessive grants,
  unapproved actuator targets, session replay and self-approval are denied.
  Require an auditable human decision for sensitive production actions.
- [ ] **Phase 4 — AI isolation.** Check redacted diagnostics, safe display
  and direct, indirect and stored prompt-injection tests. Confirm an
  assistant cannot access secrets or operate production through any tool.
  Treat generated advice and all external text as data, never authorization.
- [ ] **Phase 5 — Qualification.** Verify trusted signatures, immutable
  digests, provenance, SBOMs, independent review and exact-head results.
  Attach failure, alert, restore, post-backup tie-out and rollback drill
  receipts. Check stop persistence, exclusive authority and recovery targets.

For each phase attach the UTC timestamp, environment, revision, artifact
identities, test results and reviewer to the candidate record. Revalidate
changed inputs. If proof is missing, inconsistent or stale, stop promotion,
preserve evidence and retain the qualified fallback. Do not restart trading.
The steps below require their own approvals even when every check passes.

## 13. Deployment, cutover and rollback

**Cutover hold.** Complete the [mandatory audit remediation checklist](NT_V4_V3_MODERNISATION_PLAN.md#audit-remediation-and-cutover-acceptance)
before requesting live authority. Attach the signed evidence index and
independent approvals. Missing evidence or an unverified fallback blocks
transfer. The software transaction below cannot change execution ownership.

Release evidence includes source/fleet lock, image digests/attestations, migration and restore evidence, focused test results, strategy parity, simulation/paper evidence, rate/load/recovery results, open-state inventory and approval identities.

### 13.1 RC build and stable promotion

1. Merge reviewed code to protected `main`; no release occurs from a task branch.
2. Create an annotated, signed prerelease tag `v4.X.Y.Z-rc.N` on the exact accepted commit. The V3 workflow must not match this tag.
3. The candidate workflow checks out both private repositories at the manifest full SHAs, verifies trees/file hashes, assembles the deny-by-default `git archive` release context, builds the three patched-core wheels on native architectures, validates clean offline installation, emits checksums/SBOMs/build-material records/a candidate manifest, builds every required `nt-v4-*` image from the same wheel bytes, and assembles an authenticated draft prerelease. Windows uses a CPython 3.12 platform-specific `--require-hashes` build lock and records hosted-runner/Python/Rust/MSVC inputs; a two-build comparison reports byte and normalized-content equality. Unless byte equality is actually proven, promotion relies on the same verified wheel bytes and does not claim a reproducible build.
4. Download those exact draft asset IDs/hashes into clean Ubuntu 24.04 x86_64 and arm64 environments with no source checkout/compiler. Prove fresh non-trading install, restart/reboot, backup/restore, supported upgrade and compatible rollback; emit final qualification evidence/manifest.
5. Reverify the complete draft, then publish the RC once as an immutable prerelease. Intermediate Actions artifacts retain for one day; the immutable prerelease assets and GHCR digests are the durable bytes.
6. After explicit release approval, create signed stable tag `v4.X.Y.Z` on the same commit. Stable promotion copies and re-verifies the exact compiled wheel/runtime payload bytes and OCI digests; it creates only a new stable manifest/metadata wrapper, whose expected hash change is declared. It never recompiles.
7. Publish stable once with GitHub release immutability enabled. A defect requires a new commit/tag/RC/patch release, never asset or tag replacement.

Proposed tag commands after all corresponding approvals/gates exist (example version only; never run from an unverified/dirty checkout):

```bash
git fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
ntv4_release_sha="$(git rev-parse refs/remotes/origin/main)"
test -z "$(git status --porcelain=v1)"
git merge-base --is-ancestor "$ntv4_release_sha" refs/remotes/origin/main
git tag -s v4.0.0-rc.1 "$ntv4_release_sha" -m 'NT V4 4.0.0 release candidate 1'
git push origin refs/tags/v4.0.0-rc.1:refs/tags/v4.0.0-rc.1

# Only after that exact RC is qualified and stable release is explicitly approved:
git tag -s v4.0.0 "$ntv4_release_sha" -m 'NT V4 4.0.0'
git push origin refs/tags/v4.0.0:refs/tags/v4.0.0
```

Before each push, independently prove the remote tag is absent and `ntv4_release_sha` is the reviewed protected-main commit. Never use `git push --tags`, move/reuse a tag, or create a stable tag on a different commit from its source RC.

### 13.2 PF10.1 offline integrity inspection

The synthetic-core RC profile is for detecting inconsistent packages before
release qualification. It cannot grant release eligibility. Supply the
expected SHA-256 of the canonical manifest from an independent channel.
Do not take a trust decision from a digest or verifier packaged inside
the candidate itself.

Use a trusted, separately reviewed source checkout and fleet lock for this
build-side check. Use Python 3.12, PyYAML, packaging, cryptography (CI pin
from the runtime lock), and `jsonschema==4.10.3` to inspect
a stationary, isolated, flat payload:

```bash
python3 -B scripts/v4/verify-release-manifest.py --integrity-only \
  --manifest release-manifest.json --payload payload \
  --expected-sha256 "$EXPECTED_MANIFEST_SHA256"
```

Exit 0 above means only byte integrity. The separate development option
`--signature-check-only` requires all of `--signature` (64 raw bytes),
`--trusted-public-key` (32 raw Ed25519 public bytes) and
`--trusted-key-sha256` (independently provisioned digest of those public
bytes). Verification covers the exact manifest, not its textual digest.
A signature match means only that the specified public key verifies those
bytes. The caller must establish trust independently: neither candidate
files nor an untrusted command line may supply that trust decision. This
test profile does not enroll a signer, prove reviewer independence or
approve a key type for release. No operational key has been provisioned.

Without an explicit inspection mode the CLI refuses release (exit 6),
even for consistent evidence. Invalid evidence returns 2. Never combine
integrity-only and signature arguments. Do not extract or execute payload
content on the strength of this result. Review these bindings:

- The canonical fleet digest, register file hash and audited patch delta
  are distinct. The delta supplies the wheel version suffix. Locked Rust
  and Python inputs, migration file identities, no adoption or downgrade,
  and a closed synthetic configuration with no venue access are required.
- For `platform.tar`, the source context assembler accepts a canonical
  JSON allow-list on stdin and an independent `--policy-sha256`. It reads
  only a local, clean `--repo` and emits a deterministic archive to stdout.
  Policy keys are `remote` (the canonical HTTPS URL plus `.git`), `commit`,
  `tree` and `files` (manifest `source.context_files`, path to SHA-256).
  The verifier checks the tar, generated exclusions and inventory in memory.
  A context match does not prove complete runtime imports or approval.
- Inspect wheel metadata, target tag, native headers and RECORD, plus image
  architecture indexes, SBOM subjects, builder and base-image declarations.
  No package import, ABI or load test, image inspection, registry lookup or
  builder authentication is implied. Runtime payload and installer hashes
  do not qualify their contents.
- Require `compose.pinned.yml` to equal the reviewed template with only the
  manifest image digests substituted. This is the pinned input. Capture
  the actual host's resolved Compose hash separately at qualification.

Signatures and independent qualification remain mandatory.

The separate `deploy/v4/compose.release.yml` template is for synthetic
qualification only. Its 15 services bind 11 required digest inputs to the
platform-owned repositories. It declares the eight PF6.4 writers, isolated
networks and a migration dependency. No image pulls, host sockets, live
clients or product source mounts are provided. A nonempty variable is not
proof of a valid digest. Never run this draft as an installer: image role
and probe executables are outstanding, as are the real account-independent
runtime, secret provisioning, backup and restore evidence. Retain the
previous accepted V3 fallback unchanged.

#### PF10.1 platform import check

The synthetic assembler and archive verifier compare explicit static
product imports with exact module paths in the context under `app/`.
They do not import the included code. When importing names from any
package, provide explicit child modules, even for a regular package
with re-exports in `__init__.py`. The check does not evaluate exports.
Source files must be UTF-8. Do not substitute
host modules, search paths, production strategies or implicit aliases.
A selected `nui/manager/v4_dashboard.py` importing `nui.sdk.api_contract`
does not resolve to `app/sdk/api_contract.py` merely because the filename
matches. Keep that layout blocked until the image's actual package layout
is declared, tested and reviewed. This pre-check cannot validate external
dependencies, imported attributes, dynamic loading or actual image startup.

#### PF10.1 reviewed preflight identity

The offline verifier checks the synthetic `installer` against
`scripts/v4/install.sh` in the separately trusted verifier checkout.
The manifest and its matching provenance are not by themselves evidence
that an installer was reviewed. Never execute the candidate copy, or
derive the verifier or its checkout from that payload. This check is
separate from public-key provisioning, detached signature verification
and any future approved installation workflow.

### 13.3 Fresh-machine installation layout

Primary proposed target is Ubuntu 24.04 LTS x86_64 with Docker Engine/Compose; arm64 is supported only after its clean-host gate. Support online installation first. The offline bundle is required before final cutover rehearsal. Neither installation path should need a source repository or Git/Python/Node/Rust/Cargo.

#### V4 host setup

**Planned production workflow.** Publish one independently trusted bootstrap
command that works on a fresh Ubuntu installation with administrator access,
systemd and working APT. Inspect the host and packages below without changes.
Use an independently trusted base-host verifier to authenticate the release,
target, complete payload and prerequisite sources in unprivileged staging.
Stop before privileged writes if verification is unavailable or fails.
Only then install missing dependencies from signed repositories, verify
Docker and Compose, install NT V4 and check health in the same invocation.
Preserve compatible installations and stop on conflicts. Use only prebuilt
images containing the exact wheels validated before GitHub release upload.
For offline use, resolve dependencies from the staged signed package source.

**Manual preparation for testing and troubleshooting**

These steps prepare a fresh Ubuntu 24.04 LTS x86_64 host with systemd and
sudo. They do not install NT V4 or authorize trading. The current synthetic
preflight only checks Docker clients. The planned deployment also needs a
running engine. Use a dedicated host. If Docker, Podman or containerd already
runs workloads, skip the repository setup and have the administrator check
compatibility before changing packages. Review the
[Docker Ubuntu guide](https://docs.docker.com/engine/install/ubuntu/)
for conflicting packages and firewall behavior before publishing ports.

**1. Check the host and install utilities.** Confirm Ubuntu 24.04 and amd64
before continuing. Use a case-sensitive filesystem. The online setup requires
HTTPS access to Ubuntu and Docker repositories. Stop on errors.

```bash
cat /etc/os-release
dpkg --print-architecture
df -B1 --output=target,avail /opt /var/lib /var/log /var/backups
sudo apt-get update
sudo apt-get install ca-certificates curl bash coreutils diffutils mawk jq openssl tar gzip
```

Allow the greater of 50,000,000,000 bytes and the manifest minimum on
each listed filesystem. Reserve additional space for images, data and backups.
Bash and GNU utilities provide shell, checksum and comparison tools. Awk and
jq read host and manifest fields. OpenSSL verifies Ed25519 signatures.
CA certificates and curl support HTTPS downloads. Tar and gzip unpack releases.

**2. Install Docker on a fresh online host.** Skip this step if an approved
Docker installation already passes the checks below. Use Docker's signed
Ubuntu repository. Buildx is included in Docker's standard package set.
NT V4 uses prebuilt images and requires no local build.

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt-get update
sudo apt-get install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
```

**3. Verify readiness before staging the release.** Run the client checks
as the intended operator. Use sudo for the daemon check only.

```bash
for tool in bash awk cmp sha256sum base64 df jq openssl curl tar gzip docker; do
  command -v "$tool" || echo "Missing $tool"
done
openssl list -signature-algorithms | grep -i ED25519
docker --version
docker compose version --short
systemctl is-active docker
sudo docker version
```

Resolve any missing command before proceeding. Expect an Ed25519 match,
a Compose version, an active service and both client and server versions.
For a missing Compose command, check `docker-compose-plugin`. If the server
is unavailable, inspect `sudo systemctl status docker`. Record package versions
and compare with the qualified release instructions before deployment.

**Disconnected hosts.** Provision the same utilities and Docker packages
with all dependencies from a trusted signed offline APT mirror or prepared
machine image matching Ubuntu and the CPU architecture. Skip online downloads.
Repeat the checks above. Stage the verified offline NT payload separately.
Do not assume that the application bundle supplies operating system packages.

#### V4 installation directories

Proposed paths:

- `/opt/nt-v4/releases/<tag>` immutable release files and `/opt/nt-v4/current` selected symlink;
- `/etc/nt-v4/config` non-secret validated configuration;
- `/etc/nt-v4/secrets` mode `0700`, secret files mode `0600`;
- `/var/lib/nt-v4` persistent DB/cache/catalog/install receipts;
- `/var/log/nt-v4` durable rotated logs;
- `/var/backups/nt-v4` local restore set plus encrypted off-host copy.

The installer verifies signature/checksum/schema/OS/arch/free space before mutation, authenticates read-only to the private Release/GHCR, pulls/imports only manifest digests, creates exact permissions, initializes/migrates a fresh DB, hashes resolved Compose, starts non-trading services, and writes a receipt. The manifest verification key/fingerprint must already be provisioned through an independent trusted channel; a key downloaded beside the bundle is not trusted. Download/package credentials are ephemeral and never written to release/config/log files. The installer never creates exchange credentials and leaves all strategies disabled. A successful install proves packaging, not trading readiness.

Milestone B builds the candidate. Freeze fleet bytes at G-STRATEGY and
obtain separate SC1.5 qualification before CO1.1 scope approval. Complete
A5 and C candidate checks before G-RELEASE. Promote unchanged bytes only
with explicit release approval. C signs stable verification. Require the matching C stable receipt,
CO1.1 and current V4-0.4 runtime attestation before CO1.2 read-only shadow.
Reject missing or mismatched release identity. A6 consumes that receipt and
CO1.2 evidence, then records CO1.3 rehearsals separately.
G-CUTOVER and explicit CO1.4 authorization must precede live action.

Cutover is per account after one global shared-account quiescence. Stop entries, reconcile/classify open state, disable V3 restart, revoke/rotate V3 credential, bind V4 credential, start V4 fail-closed, attest/reconcile, then explicitly authorize RUNNING.

Rollback captures and reconciles every post-cutover execution/financial event before transferring credentials back. V3 resumption is allowed only after a versioned compatible recovery/adoption path has passed rehearsal; otherwise remain controlled REDUCING/non-running for reviewed adoption. Never restore an old DB or old image alone. Exact triggers and per-account state are defined in the canonical plan.

### 13.4 PF10.2 preflight limitations

The preflight is an offline compatibility check for a stationary, previously
inspected synthetic candidate. It does not install or start anything.
Do not run a script supplied by the candidate. Use a reviewed copy
distributed separately from the bundle. Require a trusted, immutable input
directory, `/dev/shm` for private bounded snapshots, and independently authenticated release digest, tag, public key
and fingerprint. There is no credential discovery or key enrollment.

Only the primary Ubuntu 24.04 x86_64 profile is in scope. The check needs
Bash, GNU core utilities, GNU `cmp` (diffutils), awk, jq,
OpenSSL with Ed25519 verification,
and Docker and Compose client tools. It requires at least the greater of
the manifest minimum and 50,000,000,000 available bytes at the checked
locations. That floor is provisional; database, catalog and backup capacity
still require separate sizing. Client availability is not daemon health.

Reject missing, extra or altered payload files and any non-disabled
synthetic configuration. Require prior PF10.1 verification of archive and
wheel contents, source provenance, image metadata and deployment inputs.
Preflight cannot replace those checks, a separate trust decision, a clean
host drill, backup/restore qualification or compatibility rehearsal.
An existing deployment must not be overwritten. No upgrade, migration,
switch, rollback, download, extraction or activation is authorized here.

The staged-file interface is
`bash -p install.sh --preflight-only TAG MANIFEST MANIFEST_SHA256 SIGNATURE PUBLIC_KEY PUBLIC_KEY_SHA256 PAYLOAD_DIR`.
Use only public verification material in this call. Never enter a private
key or credential. A positive check prints `PREFLIGHT_ONLY installed=false
release_eligible=false`. Review and update the pinned migration map,
configuration, schema and Compose template hashes when the underlying
approved contract changes. Keep V3 unaffected.

#### PF10.2 online distribution trial

Separate the full PF10.1 artifact inspection from the staged target
preflight. A synthetic Linux amd64 trial uses the reviewed
`scripts/v4/assemble-online-bundle.py` on the verifier side. The full
build inventory stays there. The resulting online archive must not
include platform source, wheels, toolchains, credentials, images or
a second copy of any file. It is not an approved Release asset.

For a previously staged, immutable and independently verified test set,
the trusted preflight interface is
`bash -p /absolute/path/to/trusted/install.sh --online-preflight-only TAG MANIFEST_SHA256 TRUSTED_PUBLIC_KEY TRUSTED_PUBLIC_KEY_SHA256 STAGED_DIRECTORY`.
Use case-sensitive Linux filesystems for every input and ancestor,
including the outer archive. Case-folded directories are unsupported:
path lookup alone cannot establish the stored spelling. Do not continue
if that precondition is unknown. Use canonical absolute paths to the
trusted script, independently supplied
public key and staged directory. No symlinks, dot components, repeated or
trailing separators. Keep the trusted inputs physically separate from the
candidate. Require exactly 21 checksum rows. The staged public copy must
match the out-of-band key. It cannot establish trust, nor can a checksum
list authenticate a signature. The installer is compared as data. Do
not execute anything from the bundle.

Require the signed manifest to cover the full inspected inventory,
including files omitted from the target. The staged set carries just
the manifest, detached signature, public verification material,
checksums, preflight, reviewed templates and configuration, migration
compatibility, release notes and per-image SBOMs. A valid check confers
no permission to fetch, unpack, pull images, change state or install.
Real signing, distribution, safe staging and supported-host qualification
are still outstanding.

#### Check the outer archive before staging

For a stationary synthetic input, use the independently distributed
trusted script and the verifier's exact outer SHA-256:
`bash -p /absolute/trusted/install.sh --archive-identity-only TAG ARCHIVE_SHA256 ABSOLUTE_ARCHIVE_PATH`.
The archive must be a single-link regular file at its canonical path,
with the exact RC version and online Linux amd64 basename. Bound the
compressed bytes at 17 MiB; the separate 16 MiB content limit still
applies. Compare the compressed bytes before any decompression. A digest
from inside the archive, or one computed from the received bytes alone,
is not an independent pin.

`ARCHIVE_MATCH` reports identity only. It does not authenticate a signer,
validate the archive's contents, unpack it, check the host, or grant
installation authority. Require separate verified provenance, controlled
staging and the complete preflight. No download or extraction is part
of this check.

#### Offline part checks on the verification side

The offline trial requires an immutable synthetic-core RC and full
verifier-side payload, not a target installation. Supply separate pins
for the manifest and canonical `nt-v4-synthetic-offline/1` index to
`scripts/v4/verify-offline-bundle.py:verify_parts`. Keep the index outside
the stationary, absolute, link-free directory of opaque parts. Use one
component for each image, numbered from part01 without gaps. Every part
must be nonempty and **strictly smaller** than 1,900,000,000 bytes.
The component SHA-256 covers ordered concatenation. Bind both the image
index and Linux amd64 digest; do not infer one from the transport hash.

A match proves only byte identity against the supplied pins. It cannot
authenticate the pins or signer, inspect compressed contents, establish
OCI equivalence, load images or authorize installation. The online bundle
comes first. Actual offline packaging and host tests remain required
before the final cutover rehearsal.

§20.115 changes the offline verifier input and receipt. Pass
`metadata` keyed by (role, platform) with the exact detached child
and config bytes for all eleven roles on linux/amd64 and linux/arm64.
Old calls without this evidence now fail. After checking all transport
bytes, `verify_parts` compares the metadata to the same manifest and
returns the PF10.1 result under `image_binding`. No partial receipt.
This does not identify the compressed contents or authorize installation.

#### Planned single-command upgrade

The proposed production command is `sudo ntctl upgrade`. It is unavailable
in the synthetic trial. A supported upgrade must perform these steps without
a separate backup or rollback command.

Apply the canonical [audit acceptance criteria](NT_V4_V3_MODERNISATION_PLAN.md#audit-remediation-and-cutover-acceptance).
Under GAP-05 use one durable upgrade operation ID across all stages, retries,
reboots and rollback. Bind the backup watermark, replay cursor and final
outcome to that ID. Verify isolated restore with separately controlled
recovery keys and retain only redacted key references. Missing, invalid
or revoked keys require a fenced stop and an alert.

1. Lock the installation and record the attempt durably. Verify the approved
   target, signed images, supported schema transition, retained predecessor
   and space for both versions and a restore. Exit unchanged if already current.
2. Enforce §13.5 before taking a consistent encrypted backup. Preserve the
   database, journals, catalogs, strategy packages and checkpoints, account
   mappings, local settings, secret material and permissions. Store the backup
   outside both releases. Verify checksums and an isolated restore before
   migration. Abort on failure and retain the original installation.
3. Migrate a staged copy, keeping the old state intact. Check service health,
   all strategy identities and effective configurations. Reconcile later
   venue events and verify balances, positions, orders and protective stops
   before accepting the release. Keep trading disabled.
4. Only within the preauthorized, fenced V4 upgrade, on failure after
   changes begin, automatically return to the prior verified
   images, configuration and compatible data. Recover interrupted attempts
   from the durable record on restart. Preserve subsequent facts, replay
   missing events without duplicates and repeat the same checks. Preserve
   revocations, stop epochs and writer fences. Never automate a transfer
   back to V3 or a restoration of trading authority. If recovery
   cannot be verified, fence writers, retain both states and alert the operator.
5. Report the active version, backup ID, outcome and any required operator
   action. Return a failure status for a rolled-back upgrade. Require separate
   authorization to resume trading even after a successful upgrade.

### 13.5 Offline quiescence evidence

Before any separately authorized upgrade, restore or rollback, stop new
entries, preserve active protection and durable stops, reconcile unresolved
commands/orders, and fence every writer. Require independently authenticated
inventory captures covering the entire project, including one-shot services
and orphans. Do not provide raw Docker inspect output or environment data.

The non-mutating checker takes `--check-only`, purpose (`backup` or
`shutdown`), exact project, a fresh attempt ID (64 lowercase hex characters),
then three path/SHA-256 pairs: previously verified synthetic manifest,
approved baseline and post-stop observation. Supply independently obtained
pins. Each input must be one compact, sorted JSON object without trailing
whitespace. For the approved profile:

- Baseline: `project`, `manifest_sha256`, `services` keyed by exact service.
  Each row: full container `id`, configured `image` repository and digest,
  observed immutable `image_id` (sha256-prefixed), Boolean `writer`.
- Observation: same inventory plus `attempt`, `purpose`, `baseline_sha256`.
  Each row adds restart policy `restart`, `state`, `health` and `exit_code`.
  Every role must have restart disabled and exit code zero. For backup,
  PostgreSQL must be running and healthy; all other roles must be exited
  with no health claim. For shutdown every role, including PostgreSQL,
  must be exited with no health claim.

A match compares supplied facts only. It cannot establish the identity or
freshness of the capture, stop anything, authorize state changes or make
a prior schema compatible. The synthetic RC permits no upgrade or rollback.
If evidence is absent or contradictory, keep the system stopped; preserve
the database, snapshots, audit history and all later venue facts.

#### Post-backup fact comparison

In a separately provisioned verification image, use
`nui/sdk/restore_delta.py:compare_restore` with two pairs of raw bytes
and independently trusted SHA-256 values. This is an offline comparison
of supplied facts only. It cannot start services, restore a database,
approve fallback or grant entry authority.

Use compact sorted ASCII JSON objects (maximum 16 MiB each). The common
binding is `scope` (nonzero lowercase SHA-256 identifiers for attempt,
manifest, source, account, epoch, schema, backup, quiescence, active,
target and pre_restore_snapshot), `backup_ms`, `through_ms`, nonempty
`stops` by strategy identity (PAUSED or KILLED) and an explicitly empty
`uncertain_commands` list. Require independently verified stop evidence,
distinct isolated target identity and complete coverage before comparing.

The approved source supplies `before` and `delta`; the rebuilt target
supplies `rows`. Each inventory must explicitly include assets, cashflows,
fees, fills, funding, orders and wallets. For each group compare ordered
records (`id`, `sha256`, `at_ms`) in journal order. The ID is stable
within a group. The digest must cover the complete normalized source
fact and its posting effects. Capture the entire boundary millisecond
again: every prior fact at that timestamp must repeat unchanged; a
different ID at that time is a new fact and must be appended exactly once.
Do not shorten a capture to fit this profile. Treat a mismatch or absent
proof as a stop. An inventory match still requires independent signed
coverage, financial tie-out and operational recovery checks.

### 13.6 Offline synthetic monitoring

`nui/sdk/release_monitoring.py:assess_monitoring` takes a preverified
PF10.1 synthetic manifest, the §13.5 baseline and its independent SHA-256,
a redacted observation, a trusted evaluation time in epoch milliseconds,
and optionally a PF7.3 synthetic critical-alert record. Supply already
decoded, unambiguous evidence from a trusted collector. Invalid trust
inputs are errors, never positive observations. The function doesn't
collect, deliver, remediate or grant authority.

- Bind the observation to `baseline_sha256` and `at_ms`. Report each of
  the 15 service identities from §13.5 plus `observed_ms`, `log_ms`
  (log-pipeline check), `state`, `ready`, `exit_code`, `restart` and
  `restarts`. The migration must have exited successfully; all other
  services must be running and ready. No proxy is in this isolated graph.
  Do not import the V3 monitor or supply raw logs, inspect or secrets.
- Require empty `strategies`, `authority=DISABLED`, no `venue_access` or
  `auto_remediation`. Record `freshness_ms` per command, recovery,
  accounting and market_data; `backup_ms` for the last verified recovery
  point; `free_percent` for pgdata, backups, catalog and logs; and
  `rate_remaining_percent` for the tightest observed budget. Synthetic
  checks use less than 10 s for telemetry and at most 300 s for backup,
  at least 10% storage free and a non-exhausted rate budget. These are
  fixture limits, not production policy or evidence of an achieved RPO.
- Require the matching critical alert ID. Local synthetic delivery,
  acknowledgement and escalation evidence are separate from the fault.
  Even a verified alert does not clear the incident. Trading readiness
  and entry admission are always denied. Require independent monitoring
  of the monitor, actual delivery drills and real interruption evidence
  at qualification.

#### Consumer dependency observations

Require a `dependencies` map in every synthetic capture. Key each path
as `consumer:target`; its exact fields are `source_id`, `target_id`
(the pinned container IDs), `observed_ms` and Boolean `reachable`.
Measure reachability at the consumer, including the eight long-lived
service-health links and the eight writer-to-PostgreSQL paths. The
one-shot migration is checked separately for a successful exit. Do not
derive reachability from the target's own health check. Evidence must
be no later than capture and less than ten seconds old at evaluation.
A missing or interrupted path denies readiness even when both processes
are alive. This evaluator never opens a connection or qualifies a host.

#### Role-local readiness interface

**Scope amendment:** the current synthetic template predates
DEC-2026-12-31-SECURITY. Its PostgreSQL and Redis wrapper commands are
not deployment instructions. For those two services require native
`pg_isready` and `PING` plus independent consumer checks as specified in
[Phase 2](#mandatory-security-phases-before-deployment). The following
PID 1 protocol is retained for long-running NT-V4 application roles only.

For the Linux synthetic profile, `ntv4/runtime/health.py` supplies the
future `ntv4-health <role> --readiness` client and one-request responder.
PID 1 must own the private Unix sequenced-packet listener at
`/tmp/ntv4-health.sock` in that container, UID and GID 10001. The role
accepts and closes each connection, checks its own actual dependencies
with bounded time and returns an exact Boolean. A static true callback
is not valid readiness. The client fails closed on timeout, an unexpected
peer, mismatched role, malformed answer or stale challenge. This is not
a trading probe. Migration is gated only on a successful exit.

Only local socket-pair tests with simulated peers are authorized. No image
has installed this client or supplied a qualified role or dependency
check. Keep service readiness unavailable until those exist.

#### Synthetic alert exercise

Use `nui/sdk/synthetic_alerts.py:SyntheticRelay` only with trusted local
monitor output and a controlled clock. Each incident starts without
delivery evidence. Separate local primary and escalation consumers
retrieve their own notices. Only the matching primary delivery may be
acknowledged, once, by the deadline. Reassess the original capture using
the PF7.3 receipt and the same as-of time. A different fault, a stale
capture, a missing escalation or a late response cannot clear an incident.
This exercise holds no bot configuration and makes no transport calls.
It does not qualify real paging, operator identity or durable evidence.

## 14. UI verification

Any UI change/review uses the mandatory Playwright chain:

- clicks: screenshot immediately before and after;
- other actions: screenshot after;
- `tmp/screenshots/<flow-class>/<flow-name>/NNN_<label>.png`;
- pair after-shots with references and record drift;
- capture `NNN_error_<reason>.png` before surfacing a failure.

Required flows cover login/session expiry/roles, lifecycle controls, partial/uncertain failures, stale/unknown accounting, reconciliation/recovery evidence, exports and responsive/accessibility states.

## 15. Documentation and Git

Canonical navigation:

- README: entry point and current status;
- `docs/NT_V4_V3_MODERNISATION_PLAN.md`: audit, decisions, architecture, phases, evidence and migration;
- `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md`: this workflow/runbook;
- `AGENT_MEMORY.md`: concise durable constraints/decisions/links;
- `SESSION_MEMORY.md`: current approved range, exact work/evidence/blockers/next steps;
- `CHANGELOG.md`: verified milestone changes.

Archive or redirect contradictory CDC/release/accounting documents after preserving forensic history. Do not maintain competing “current” architectures.

Use isolated worktrees/branches after approval, preserve unrelated changes, and follow repository branch conventions. Commits are scoped to verified milestones; no force-push or unrelated/secrets commit. A push failure is reported, not disguised as completion.

Exact Git actions are always bounded by the approved task. The operator records the full base before creating the branch, fetches explicit refs rather than all tags, stages named paths, reviews `git diff --cached --check` and `git diff --cached`, commits with the required task/base/strategy/plan trailers, pushes `HEAD` to the same explicit branch name, and verifies the remote SHA. If `origin/main` advanced, the task branch merges the new verified remote commit (no rebase/history rewrite), reruns impacted checks and pushes the new SHA. The PR merge commit is then verified on remote `main`; task-branch deletion occurs only after that evidence is recorded. Rollback is a reviewed revert/fix PR and, for released code, a new version—never reset, force push, tag movement or asset replacement.

Production-eligible GitHub state requires, for both private repositories:

- private-branch/tag protection available under the account plan;
- PR-only protected `main`; protected `maintenance/v3`, `release/v4.*` and `v[34].*` refs as applicable;
- one named independent reviewer, stale-review dismissal, resolved conversations, current required checks, no force push/deletion, administrators included;
- default Actions token read-only, per-job permission elevation, allowlisted/locked full-SHA Actions, no untrusted publish path;
- strategy CI and CODEOWNERS before any V4 strategy edit;
- immutable Releases enabled and verified;
- a short-lived read-only GitHub App token for the platform release job to fetch the exact private strategy commit; no personal broad token or persisted checkout credential.

The release manifest, not a repository name or tag alone, is the integration boundary. A deployment is invalid if platform source, strategy source/variant, patched core, wheel, image, configuration, migration, installer or qualification evidence differs from the manifest.

## 16. Troubleshooting decision table

| Symptom | Safe first action | Do not do |
|---|---|---|
| Venue query incomplete/stale | restrict entries, collect complete evidence with overlap/pagination | infer missing order/position or auto-correct |
| Submission/cancel timeout | mark uncertain; query same stable identity | submit/cancel again with a new ID |
| Position mismatch | preserve protection, restrict affected scope, compare complete native/venue evidence | flatten to match stale strategy intent |
| Journal/wallet mismatch | keep `UNSETTLED`, retry source overlap, inspect unknown/corrections | manufacture settlement from elapsed time |
| DB unavailable | fail closed; preserve in-memory/native safety and command identity | bypass persistence for a new entry/recovery write |
| Restart after crash | restore desired state first, reconcile ambiguity, then evaluate authority | default to ACTIVE/RUNNING |
| UI metric unknown | inspect source/method/freshness/coverage | substitute a legacy estimate as authority |
| Duplicate process | revoke/stop stale authority, validate credential and DB fence | trust container name/health alone |

## 17. Storage and artifact retention

Current point-in-time facts observed on 2026-12-02: platform and strategy remotes are about 28.3 MiB and 7.1 MiB; the published `v0.A` three-wheel set is about 279.4 MB; repository-visible retained Actions artifacts total only 605,442 bytes in the platform repository and zero in the strategy repository; account-wide Actions/Packages usage was not visible with the available token; the development filesystem had 31,258,816,512 free bytes at the final read-only recheck and remained 91% used. That is enough for M2A under its gates, not for a safe local full Rust/multi-architecture release build.

Rules:

- native release compilation runs on clean native-architecture hosted runners; no QEMU Rust release build;
- intermediate wheel artifacts retain one day and only one unpromoted candidate exists at a time on the current Free quota;
- stable Release assets and every digest referenced by a supported fleet/rollback manifest are retained;
- GitHub Release files remain below 2 GiB; offline OCI payloads split at 1.9 billion bytes and use an indexed checksum manifest;
- candidate deletion requires a generated reference report and explicit retention authority; broad registry/Git/Docker/cache cleanup is forbidden;
- a separately approved local full-core build uses `/home/neelesh/Workspace/nt-v4-build-cache/<task-id>`, starts only with at least 60,000,000,000 free bytes and stops before 25,000,000,000;
- a fresh host proposes a 50,000,000,000-byte free-space install gate, warning at 30,000,000,000 and nonessential-write stop at 20,000,000,000, subject to measured database/catalog retention qualification.

The observed source sizes and current wheel assets fit GitHub's documented repository/Release-asset model, but account-wide Actions/Packages headroom is unknown and must be checked before each candidate build. The current Free plan is therefore adequate for source plus durable Release assets under this design, not proof of unlimited CI/package capacity. More importantly, the observed private repositories cannot enforce the required branch/tag protection, and private native artifact attestation is unavailable at this tier. For the current personal repositories, GitHub Pro is the minimum recommended protection tier; Team applies if moved to an organization, while native private artifact attestations currently require Enterprise Cloud. Capacity and governance are separate: production release remains blocked until protection and a verified manifest signer exist.

#### PF10.1 independent review evidence

The synthetic `check_review_binding` function compares an exact canonical
review to a separately supplied review digest, candidate digest, public-key
fingerprint and three positive principal IDs from one identity namespace.
The expected reviewer is `msaineelesh` and the offline custodian is
`neelesh`. An external identity authority must resolve aliases before this
comparison. Never infer the IDs from display names, the candidate, the
review itself or an existing fleet-lock reviewer assignment.

A conflict between the reviewer and the release author or signer requires
a newly designated independent reviewer. If the record, identity mapping
or trust pins are missing or uncertain, stop. The check does not verify
that the named people took any action, establish the currency of an
approval, or authenticate the key. It cannot authorize signing, publishing
or installation. Signature verification and current governance evidence
remain separate requirements.

#### PF10.1 ordinary CI evidence

Use `check_ci_binding` only on a normalized synthetic snapshot, never as
a GitHub client or release approval. The independent collector supplies
the exact manifest and receipt digests and current (run ID, attempt) for
each event. Inspect both run URLs, head SHAs and job/step results at
source. Reject incomplete pagination, ambiguity, stale attempts, duplicate
jobs or steps, a change in workflow or scope, and unexpected or missing
jobs **before** creating name-keyed maps. A digest is not authentication.

The synthetic profile has exactly one push then one pull-request run.
The manifest cites one of them. Both must match the source commit,
repository and ordinary CI workflow, with terminal success on all five
jobs and the selected 16 steps in their own jobs. This does not check
all steps, workflow bytes, current protection or later release jobs.
Never use it in place of exact-SHA verification, independent review,
host qualification or publication controls.

### PF2.1 strategy configuration snapshots

Supply a non-secret configuration tree with plain dictionaries, lists
or tuples and scalar strings, booleans, integers, finite decimals or
floats, or null. Use exact, nonempty field names with no surrounding
whitespace. The host stores read-only mappings and tuples and passes new
plain dictionaries and lists to each native configuration. Supply no
more than 64 levels or 100,000 expanded values, including containers
and repeated aliases. Do not use cyclic data.

Known credential fields are denied at every depth. This check cannot
identify arbitrary sensitive content under other names. Keep credentials
out of the strategy configuration entirely. This snapshot is not proof
of a signed file, deployed configuration, lease or execution authority.

### PF2.2 fixed-window evidence for synthetic checks

Supply a trusted request independently of the observed data. For multiple
streams pass `subscription_bindings` to `evaluate_data_readiness` as an
independently declared mapping of required subscription ID to stream ID.
Do not infer pairings from tuple order or observed subscriptions. Require
all streams to be covered. Check the decision and evidence identities
separately. Fixed-duration intervals start and end on the stream grid;
backfills and warm-up must be supported by the supplied observations.
A positive result does not enable execution, prove a genuine data source,
or authenticate a live subscription.

### Native execution journal field checks

For an OrderFilled record, compare the payload's `venue_trade_id` with
the pinned native event's `trade_id`. Event UUID, trade ID and venue fill
ID are different fields. Do not patch history or retry through a same-UUID
fingerprint conflict. Stop and reconcile the evidence. Inspect native
`is_reduce_only` and explicit safety tags; disagreement with a compatibility
field or supplied state is UNVERIFIED. Even MANAGED does not prove current
per-position coverage. Use §20.31's two offline suites; no DB is required.

#### Execution journal connection ownership

Require the pinned serialized psycopg2 bridge or a dedicated connection.
Do not pass an already active transaction. Keep the cursor lock until
commit or rollback. An uncertain commit, missing event or conflicting
identity requires investigation before any retry or admission. A repeated
fingerprint is insufficient if more than one matching row already exists.
No backfill, mutation of historical records or database operation is
authorized by the simulated tests.

#### Replay input checks

For v1 replay supply the complete canonical record, not the flattened
journal payload. The full unversioned fixture shape remains supported
for offline compatibility only. Require exact native event IDs and plain
string keys. Reject shadowed journal metadata, unknown versions and
incomplete inputs. Do not trim identities, invent absent values, rewrite
history or retry uncertain writes. Isolate mismatched evidence for
reconciliation. No adoption, database access or live replay is implied.

#### Replaying field values

Supply the serialized v1 text fields as captured. IDs are not native
objects at this boundary. Do not trim them, substitute empty values for
nulls, convert numbers to strings, normalize enum labels or supply
Boolean/inexact timestamps. Isolate conflicts and retain the original
receipts. No automatic repair or backfill.

### PF3.2 lifecycle receipts (§20.59, static only)

Queued is intent, not entry readiness or a verified process change.
Require positive persistence and supervisor evidence for process starts
and restarts; a restart policy name is not a proven stop fence.
Resume/Restart need current gates, generation and reconciliation. An
observation can include exposure and is never permission to trade.
Missing inventories or uncertainty require reconciliation, never blind
retry. Bind the full receipt to the command ID, claimant, version and
independently expected generation. Preserve KILLED, REDUCING, history and
protection. This is not a runtime adapter or an undeploy instruction.

### Synthetic restart and protection checks

Supply restart and resume with explicit supervisor ownership and both
stop flags. Persisted stops keep their fences even if other evidence is
missing. Never infer a flat account from an omitted inventory. Require
explicit lists of orders, open positions, protection and pending commands,
plus an integer pending count, a fresh generation and complete reconciliation.
A pending command or a missing protected leg blocks entry. Native status
and phase must be supplied, not inferred from financial projections.

### PF3.3 preservation decisions (§20.32.1)

Do not use preserved native state or queued intent as admission. Require
a separate current gate after restart. Resume from paused must not start
a process. Restart is for running/stopped, not offline Start or implicit
Resume. Preserve observed KILLED/REDUCING, protection and any operator
fence even if other flags disagree. Do not retry through a contradiction.

### PF4.2 stop evidence

Treat the static stop evaluator as an evidence check only. Use exact
Boolean authorization and ownership, positive plain decimal strings,
ASCII lifecycle tokens and the current non-mutating protection receipt.
A restart with a persisted KILLED latch remains fenced. Neither a reset
decision nor entry eligibility updates the latch, creates a lease or
dispatches a native action. Keep native reduce-only and protection
intent separate from entry. Confirm actual authority and freshness
independently; this evaluator cannot observe them.

### Terminal-protection inventory (§20.46.1)

Use only explicit lists of open positions and active protective orders
linked by exact position IDs. Retain history separately; do not filter
an ambiguous snapshot to make it pass. An unrelated active order or
inactive row invalidates this attestation. Flatness needs independent
proof. Keep managing protection until flat or verifiably replaced.
An opaque generation may identify reconciliation, but stop admission
still needs the exact, representable persisted generation.

### PF4.1 and PF5.3 static admission evidence (§§20.47–48, 50, 55, 69)

Use v3 for both the request and the proof. Reject older records; collect
the LiveNode and deployment IDs separately. Require the same complete
execution identity, including accounting epoch, in both authority records,
the independent financial evidence and the proof. Account evidence aged
30 seconds or more is stale. A newer lease cannot extend its validity.

Independently check the account product, mode and exact native instrument
against trusted metadata. Do not derive them from signal text. The USDT
perpetual example requires HEDGING, fill, fee and orderless funding.
Cash Spot requires NETTING, fill, fee, known zero used margin and no
funding. Never invent a missing fact. Check that the reported loss
matches the negative part of unrealized PnL, without deducting it again.

These are structural checks for synthetic filled orders. They do not
establish calculator provenance, signed source completeness, actual
authority, an initial empty account or partial-order handling. Keep
admission disabled. No decision from this check dispatches an order.

### Admission references (§20.69)

Recollect invalid evidence. A match across copies is insufficient if it
contains non-printable identifiers, null Git object references or all-zero
digest placeholders. Never trim, coerce or replace a reference to obtain
an admission result. A valid format is not proof of authenticity.

Reject reuse of a signal, intent or order event identity for the
position. A malformed request or non-mapping proof is invalid even if
admission is disabled. Never use this denial to infer latch state.

### PF5.2 as-of and marked equity (§§20.49–51)

Keep one as-of time. Reject future journal events and repeated native
position IDs, even when quantities match. Separate hedge legs need
different IDs. Treat future balances as unknown, and account evidence
aged 30 seconds or more as stale. A longer market-data window never
extends the account deadline. Retain independent PnL where known.

A capital transfer in an ordinary report cannot establish performance.
Withhold return and drawdown. Use the separate synthetic marked-equity
method only on a complete ordered inventory of independently classified
and valued USDT observations for one epoch. Require an ending mark,
the pre/post values of each external flow and all intervening peaks
and loss crossings. A nonpositive boundary stops the series; a later
deposit cannot reset it. Invalid evidence is not a capital-loss receipt.
Do not use either result to alter admission or persisted state.

### PF5.2 ordinary report precision

Use one immutable evidence cut for both API and export. Replay must
give the same exact money even with a modified process Decimal context.
See the PF5.2 contract for v1 ratio display precision. Reject an arithmetic
failure; never substitute zero, reuse a previous result as fresh, or
round source money to force a report. Quarantine discrepancies and
reconcile against original evidence. This does not prove journal coverage
or authorize trading. A zero margin still cannot establish leverage.

### PF5.2 comparison-only view

For a fully supplied strategy cut, compare the six canonical values
from calculate_admission_values. Keep the included report's calculator
version, projection millisecond, generation and watermark together.
A negative aggregate unrealized value contributes its signed text;
nonnegative contributes zero. Never add gains or debit the loss twice.
No view for missing inventory or incomplete reports, including ordinary
zero-margin cash Spot. Require independent account, instrument, source
coverage, timestamp, signature and root binding before any operational
use. A synthetic comparison is not proof or a trading decision.

### PF5.2 repeated decimal amounts (§20.74)

When auditing the pure calculator, replay the same inventory in both
orders. Equal amounts with different trailing zeros and otherwise
identical evidence count once. The report keeps the least fractional
scale present for that identity. A changed amount or source hash is a
conflict: stop and investigate the source. Do not trim evidence or edit
journal rows to force a comparison.
Reject mixed currency or attribution token types before comparing scale.

### PF5.2 missing evidence (§20.77)

Reject malformed calculation requests, mutable inventories and substitute
rows. When capital, valuation or required conversion is unavailable,
retain independent PnL components and show dependent metrics as unknown.
Collect the original typed evidence and rebuild the same cut. Never fill
a missing value from the displayed mark, a cached balance or zero. An
incomplete projection cannot establish an admission comparison.

### PF5.2 event replay (§20.78)

Review amount and percentage troughs independently. A subsequent gain
does not change an earlier percentage loss. Include the final marked
net result, not just the realized rows. A nonpositive replay balance
makes percentage results unavailable through the end of the replay.
Keep comparison disabled and investigate the underlying observations.
Do not infer a real breach, recovery or a new accounting epoch from this
view. Only a complete independently verified marked series can support
the §7.6 method.

### PF5.3 independent comparison (offline only)

Use the stricter calculator-bound check only with independently verified
input facts and a trusted binding for the account, epoch, journal root and
native base asset. Never copy those from the projection being checked.
For this bounded model require exactly one marked USDT position, with
one realized component per fill and matching commission and funding.
Require the entire cut as references for every comparison value.
Enforce PF4 first, compare the six exact strings and recheck the capital
and mark clocks at decision time. Structural fixture success alone does
not establish any amount. Unavailable inputs or discrepancies block.
Do not use the older structural result as a fallback. No live consumer,
trust provider, signed proof, record ingestion or release import closure
is established. Keep runtime entry disabled.

### Distinct position evidence (§20.69.1)

Do not recycle the event identity of a signal, intent or native order
as the evidence of position change. A matching calculator result cannot
repair that lineage. Keep structural checks and the stricter offline
calculator comparison separate; neither verifies venue signatures.

### PF4.1/PF5.3 launch profile (§20.82)

For a product evidence mismatch, compare the exact strategy identifier
and mode with PF1.2 as well as checking the instrument and account type.
Do not relabel a strategy, reuse another identity or infer eligibility
from this format check. Independently prove source, authorization,
exclusive ownership and the qualified manifest before any operation.

### PF6.1 §20.61 — interpreting reconciliation evidence

Check the requested streams against the account inventory before using
a result. A complete subset does not attest the account. Index coverage
does not establish freshness, context, replay consistency or a known
command state. A null gap total means unknown, not zero. Inspect the
truncation flag for a bounded sample. Retain conflicting payloads and
manual/external activity for investigation. No cancellation, correction
or execution follows from this report.

For manual and external rows, check supplied top-level account UID,
mode, reconciliation authority and observation generation (§20.88).
A conflict means the cut is unknown even if every page arrived. Keep
the history for investigation; do not move it to another account, drop
rows or infer attribution. Omitted context is not independent proof.

Malformed pagination for a requested stream cannot supply coverage or
watermarks. Still examine context and staleness, and retain valid record
observations and conflicts. An interrupted observation iterator invalidates
the cut without discarding the prefix already consumed. Neither case is
authority to act.

### PF6.2 §20.62 — recovery evidence

Treat denied or uncertain results as unsafe to resume. Reconcile first;
never redrive a dispatch because a durable row exists. A recorded
terminal failure that survives restart is still a failure. Reconcile-only
is always observational even with every named condition satisfied.

PF6.2 §20.62.1: explicit identities on recovery evidence must agree with
the episode. A mismatch blocks admission and restart safety; preserve the
original records for reconciliation. This does not require extra fields.

### PF6.3 §20.34 — approval freshness

Require known protection and a fresh complete reconciliation before
operator approval. Any new non-approval observation invalidates that
approval. Never convert an unknown or malformed control into a restart.

### PF6.3 §20.65 — replay identity and continuity

Supply a full v1 operation history from sequence 1. Do not renumber a
suffix to fill a gap. Exact duplicates are evidence of redelivery only.
Keep missing history or conflicting identity stopped; obtain the full
record and independent reconciliation. A replay result is not a grant.

### PF6.3 causal order (§§20.79 and 20.79.1)

Keep the replay stopped if persistence precedes intent, the command
phase moves backwards or the same operation records a second distinct
dispatch. Inspect the original history and reconcile every attempt.
Do not relabel a new attempt as a duplicate, infer suppression from
this evaluator, or retry on the strength of a later approval. An exact
event redelivery remains a single observation. A native fill alone does
not imply a new local dispatch.

PF6.3 §20.79.2: on conflicting or invalid venue acknowledgements,
remain stopped. Preserve each delivery and reconcile the discrepancies.
Never treat a later matching message as proof that the conflict cleared.

PF6.3 §20.79.3: if redelivered evidence is malformed or conflicts with
the original, retain both inputs for investigation. Do not infer approval
from which delivery arrived first.

PF6.3 §20.79.4: do not dismiss a delayed fill after a cancellation
acknowledgement, even with no local cancel request. Keep the fill and
protection evidence; reconcile the remaining goal before any further
decision. V1 replay alone cannot prove that recalculation.

PF6.3 §20.79.5: review both the event stream and reconciliation
observations for the same operation. A fill alongside cancellation
requires a fresh remaining-goal assessment outside this replay. Missing
individual messages, a later matching observation or operator approval
cannot establish the remaining goal. A canceled remainder alone is not
proof of a separate request or acknowledgement. Keep protection managed; do not auto-resume.

### PF6.4 §§20.66–20.66.3 — restore evidence

Reject duplicate or malformed receipt fields, even if one value looks
correct. Require the exact writer list and literal whole-line checks;
failed lookups cannot prove writers stopped. See the PF6.4 restore
contract for the receipt grammar. No restore is authorized.

PF6.4 §20.66.2: any target inventory row is a stop condition, not
proof of absence. Require exactly one schema revision token. Preserve
unexpected output for investigation; do not concatenate or trim it.
Static tests do not authorize running the wrapper.

PF6.4 §20.66.3: the offline wrapper design reserves a new mode-0700
`pre-restore/restore-<attempt>` directory under a trusted private backup
root before writer stop. Preserve pre-restore.sql.gz and source.sql.gz
together. Treat any failed attempt as consumed. Keep its evidence;
do not remove or reuse the directory. A new attempt requires new
bindings and separate authorization. This guard does not serialize
distinct attempts, authenticate a filesystem or qualify any restore.

PF7.1 §20.63.1: reject padded or nonprintable receipt identifiers,
keys and command verbs. Obtain the original identity from the producer;
never trim an ambiguous receipt to make it look valid.

PF7.1 §20.63.2: read status and reasons on exported PF5.2 rows
before treating a report as complete. A fresh observation and a KNOWN
metric can coexist with a STALE or INCOMPLETE report. Plain v1 rows
without these report fields do not establish PF5.2 completeness.

PF7.1 §§20.63, 20.63.3: export requires one validated observation.
Match timestamp, method and version, generation and journal watermark
across the projection and embedded report. Preserve decimals and unknowns.
Reject duplicate envelope fields even when identical; reject duplicates
at decoding as well, since a collapsed mapping cannot recover them.

PF7.1 §20.63.4: reject cyclic evidence. The SDK preserves the first
observed value of shared mappings and lists within one projection.
The producer must still provide a consistent upstream observation.

PF7.1 §20.63.5: supply plain strings and integer milliseconds. An SDK
producer must not rely on comparison overrides in scalar subclasses.
Treat rejected evidence as invalid; never coerce a receipt to verified.

PF7.2 §20.53.1: all-zero container and image identifiers are not
observations. Obtain a fresh, independent target record. Never substitute
a container name or infer permission from matching placeholders.

PF7.3 §20.54.2: incomplete inventory includes malformed names, even
on both sides. Unexpected probe dimensions also block entry. Check
the producer against v1; do not drop reported failures or rename records.

PF7.3 §20.54.3: supply one consistent health capture and independently
expected generations. Lease expiry is exclusive. A later read cannot
repair an expired observation; obtain a new complete snapshot. Reject
ambiguous fields rather than selecting the last value. No automatic
remediation or entry follows from a static receipt.

Keep inventory sequences stable when capturing evidence. Shared containers
refer to one observation, not independent readings. Health v1 rejects
cycles and nesting beyond the strategy lease record (five containers).

PF7.2/PF7.3 §20.64.1: obtain a fresh, consistent observation when
policy or alert records conflict. Never select a preferred occurrence,
reconstruct missing evidence or promote a mapping view into trusted
target data. One receipt is not proof of upstream atomicity or delivery.

PF7.2/PF7.3 §20.64.2: reject unexpected fields at the policy, session,
operation and health boundaries. Pass trusted targets and generations
separately. Do not strip extra fields and retry a rejected observation.

### PF2.2 readiness material (§20.87)

Never repeat a missing digest as 64 zeros on both sides of a readiness
comparison. The request and evidence each require nonzero catalog and
metadata references. An all-zero reference raises a validation error;
do not reuse a previous READY receipt. Different valid digests still
block with integrity_mismatch. Re-establish independent identity and
coverage before evaluating again. A nonzero value alone is not proof
of the files or permission to trade.

### Supervisor safety-state precedence (§20.67)

Use supervisor Start for OFFLINE, Resume for PAUSED and Restart for
STOPPED only. Preserve an independently known kill, risk stop, managed
reduction or operator stop even on invalid evidence, failed persistence
or missing ownership. A queued operator Stop can finish fencing, but a
denial never means that protection or termination has been verified.

### PF8.1 onboarding validation (§20.71)

Validate the complete v1 shape including the nested data, native,
risk and deployment fields. Deny contradictory or unknown declarations
even if the manifest digest matches. Use printable unpadded text and
canonical command IDs. Do not drop unfamiliar fields and retry as a
shortcut. Synthetic validation never admits entry, registers, deploys,
installs dependencies or establishes actual risk readiness.

### PF8.1 onboarding identity (§20.71.1)

Reject an all-zero commit, config hash or deployment digest even if the
manifest hash was recomputed. Preserve leading zeros on real references.
Use plain hex for the config and the sha256: prefix for deployment. A
syntactically valid identity does not qualify the executable or enable it.

### PF8.1 §20.90 — onboarding with a PF2.2 cut

Treat the original onboarding result as a structural check. For one
closed-minute synthetic stream, use the PF8.1 specification's data-bound
command comparison. Provide independently verified hashes for both PF2.2
input records. The request must name the exact onboarding manifest; a
decision fingerprint alone cannot distinguish resumed from initial data.
Recollect incomplete, stale or mismatched evidence. A denial or missing
dependency must not fall back to the Boolean checklist.

A packaged consumer needs both the supervisor onboarding module and
`ntv4.marketdata.readiness`, including the package initializer's imports.
Keep the release-context import check enabled. This is a static dependency,
not approval for data acquisition. No deployment or entry is enabled.

PF8.1 §20.90.2: provide one stable observation for validation and
PF2.2 replay. Reject ambiguous declarations or conflicting flags.
Recollect a full input set instead of rereading individual fields.
Do not use a structural result alone to establish data readiness.

### PF2.1 host identity (§20.76)

Reject all-zero Git commit and tree values and all-zero source, config
or deployment hashes. Do not strip leading zeros, fetch missing inputs
or generate substitute references. A valid shape cannot attest the files
or authorize the native host.

### PF2.1 exact references (§20.84)

Supply printable identifiers without padding and exact relative POSIX
file names. Empty components, dot components, backslashes and colons
are invalid in those paths. A module:Class import needs one class
token and a module with no empty components. Only plain instrument
lists and tuples are supported; the host keeps an ordered immutable
copy. Do not infer product, dependency coverage, source validity or
execution authority from a successful constructor.

### PF2.1 instrument scope (§20.94)

Use explicit native Binance IDs. Spot uses uppercase alphanumeric
symbols followed by .BINANCE; USDT perpetuals use an uppercase
alphanumeric base followed by USDT-PERP.BINANCE. Both providers must
select the same instruments. Never use that list as a reconciliation
filter. Correct spelling is not evidence that a product is listed.

Native success does not attest coverage of uncached instruments.
Require separate proof over the whole account, including unexpected
instruments, before enabling entries. Resolve missing coverage while
stopped or reducing with protection managed. Import tokens here are
structural references only, not Python import or executable validation.

### PF5.2 policy equity (§20.85)

Check entitlement and the hard maximum against independently verified
policy and checkpoint evidence for the same execution identity, epoch,
journal and projection time. An unavailable result means investigate
the evidence, not substitute a wallet balance or a previous limit.
Compare the capped entitlement and the loss-adjusted amount separately.
Do not subtract losses again, count gains as extra funding, or use
either amount to size or approve an order.

Supply finite Decimal amounts with absolute value below 10^20 USDT and
a stored exponent from -18 through 19. The limit includes trailing zeros:
a 19th fractional place is rejected even if zero. Investigate the source
representation. Never round or rewrite checkpoint evidence to fit.

### PF5.2 §20.91 — replaying the two synthetic ceilings

Use a trusted, fixed policy cut and independently pinned normalized
collateral and limit records. The caller must verify their provenance
and complete inventory. Do not substitute wallet balance, available
margin, the reporting leverage ratio, or a locally computed pin.
Only USDT collateral already inclusive of unrealized PnL is supported.
Every coverage condition must hold, including pending orders. Account
evidence is stale at 30 seconds relative to the calculation cut.

The two ceilings describe the maximum bounds for that historical cut.
They are not spendable headroom. There is no computation of existing or
prospective orders or authorization for an increase. Missing evidence
or arithmetic outside the exact profile means no result; a supplied
zero is a real bound. Retain both records, their pins and the underlying
calculator evidence for replay.

### PF5.2 §20.99 — historical synthetic gross comparison

Verify every original generation and the independent inventory pin.
Include the proposal exactly once by client identity alongside all
remaining increases. Check positive entry and mark prices and complete
linear USDT coverage. Do not net, credit reductions, substitute a
partial snapshot, or use an unavailable result. A comparison within
the ceiling is neither headroom nor permission to submit an order.

For opposing legs on one instrument, verify a single consistent mark
including the observation identity. Reject conflicting or malformed
asset evidence even if its inventory digest matches.

Use the same valuation consistency checks for policy equity alone or
when comparing ceilings. Reject mixed conversion records for the same
quote, invalid observation references and zero entry prices.

Compare conversion evidence across instruments and ASCII case variants
of the same quote currency. Never rewrite the source evidence.

### PF5.2 synthetic arithmetic — scope of evidence

PF5.2 §§20.85, 20.91 and 20.99: implemented-verified for the bounded
synthetic arithmetic on intact records at
`d80c386767bea2285e15d9081a0692a5b1979848`. Both
[pull_request 52657686571](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52657686571) (attempt 1)
and [push 52657679355](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52657679355) (attempt 1)
completed successfully at that exact head. Each passed all 16 selected
steps across five jobs: Classify baseline v2 CI route, Lint scripts +
compose, Migration test suite, m2b-fixture-contract and Accounting release
contract. Later review reproduced malformed records that could omit
economic fields from serialization. The original tests did not cover
that case. Require the separate §§20.105–105.1 correction before use.
No trading, deployment or release authority.

### PF5.2 §20.105 — malformed gross evidence

Reject any incomplete or extra record fields, even if the supplied pin
matches a serialized subset. Obtain the complete independently checked
input again. Do not strip attributes or regenerate a digest to make it
pass. The v1 byte format and ceilings are unchanged for valid records.

Treat a missing field in policy, capital or gross evidence as
unavailable (ValueError). Do not substitute a default or zero.

PF5.2 §§20.105–105.1: implemented-verified for bounded synthetic
record completeness at
`49166ed100be8096faf153c0d0de2135639b9559`. Both
[pull_request 52667377666](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52667377666) (attempt 1)
and [push 52667372358](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52667372358) (attempt 1)
passed at that exact head. Each passed all 16 selected steps across
five jobs: Classify baseline v2 CI route, Lint scripts + compose,
Migration test suite, m2b-fixture-contract and Accounting release
contract. Huygens approved the unchanged nine-file snapshot; all
5830 isolated regression tests passed. The correction checks the
fields serialized in the three gross evidence pins. It does not
authenticate the underlying records or authorize admission, deployment
or release. The caller must separately verify consistent values.

### PF4.1/PF5.3 §20.97 — intended host comparison

Supply the independently validated PF2.1 configuration for the intended
deployment, disabled and without a credential reference. Never derive it
from the claimed financial proof. Resolve identity and inventory failures
before repeating the comparison. Do not fall back to a structural check
on denial. Neither success nor a matching digest proves what is running.

Reject malformed or unreadable host settings, including nested mutable
containers. Treat a malformed typed request like invalid raw evidence.

Reject inconsistent views of one request record. Rebuild evidence from
the authenticated source, not from a failing comparison.

Direct lookups must agree with the request snapshot. Supplying a
defensive copy does not change an otherwise valid request outcome.

Include separately returned nested copies in the comparison. Agreement
of the outer record alone does not establish risk or fence consistency.

### PF5.3 §20.100 — checking a proposed increase

The structural flag and displayed leverage cannot establish capacity.
Independently authenticate the policy and all three pins, check the
proposal against the actual intent and replay the exact PF5.2 cut.
Inspect both gross_inventory and gross_exposure on a valid comparison.
Do not round at the boundary. Treat absent or stale evidence as a
denial. Empty inputs cannot prove flatness. No synthetic result is a
runtime permission or a substitute for native risk.

### PF5.3 §20.104 — proposed increase identity

Supply expected_proposal from the intended increase, not by selecting
a row from the inventory being checked. Preserve the declared precision
of both quantity and price. In the pinned native fixture, as_decimal()
alone drops trailing zeroes. Cross-check Decimal of the native text
against both its numeric value and its declared precision. Never infer a
conservative venue price, trading side or authorization from that check.
No dispatch follows from a comparison.

Reject malformed evidence even when a pin matches. The position and
valuation, collateral, limits, entitlement, each policy cut and every
pending record must retain their full declared fields. These checks
apply to the PF5.3 comparison, not a standalone authentication service.

Treat missing position or journal links as incomplete evidence even
if all six projected metrics are available. Obtain intact evidence;
do not infer a missing economic root from a matching amount.

For §20.104.3 require plain text links and keys. A stale mark,
stale capital or a projection mismatch still requires investigation
when record shape is also incomplete. Never coerce or case-fold links.

At the §20.104.4 admission boundary reject duplicate journal IDs even
if the standalone report can deduplicate them. Resolve the evidence;
do not coerce a watermark or a generation to match.

A matching report and pin are insufficient when the position and
valuation disagree or the observation precedes valuation (§20.104.5).
Reject the comparison, retain the evidence and request a coherent cut.

PF4.1/PF5.3 §§20.97, 20.100 and 20.104–104.5: implemented-verified
for the bounded synthetic host and proposal comparison at
`aa911ba2f0fc947943ce9ddf3e30f41cd7d42e57`. Both
[pull_request 52676371043](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52676371043) (attempt 1)
and [push 52676366749](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52676366749) (attempt 1)
passed at that exact head. Each passed all 16 selected steps across
five jobs: Classify baseline v2 CI route, Lint scripts + compose,
Migration test suite, m2b-fixture-contract and Accounting release
contract. Rawls approved all nine unchanged paths. The isolated suite
passed 6046 tests. Host, proposal and gross comparisons rely on the
caller for provenance and completeness. No runtime equivalence,
account qualification, order submission or release is established.

Intervening documentation only, preserved without operational effect:

- Host bootstrap and pre-upload wheel validation: `afebb6796b732665be4b3c4fb4ee90d98a9ae5e0`, [pull_request 52682188458](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52682188458) (attempt 1) and [push 52682183120](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52682183120) (attempt 1). Both passed all five jobs and 16 required steps at this exact head.

- Upgrade, verified backup and rollback: `0d63db9ff60ae0ebd2f3f791f0d33533190f16b1`, [pull_request 52682427457](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52682427457) (attempt 1) and [push 52682421099](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52682421099) (attempt 1). Both passed all five jobs and 16 required steps at this exact head.

### PF10.1 §20.83 — synthetic material identifiers

In the synthetic core manifest, an all-zero Git ID, file SHA-256 or OCI
digest denotes unavailable evidence. Reject it even when dependent files,
provenance and checksums agree. Leading zeroes alone are valid. Recollect
the exact identities from trusted inputs; do not substitute invented values.
Passing this check proves neither availability nor authenticity. Standalone
context and installer checks do not replace full manifest verification.

#### Synthetic candidate copy (§20.83.1)

Recheck the destination bytes with the original independently trusted
RC digest and manifest. A replacement manifest with matching checksums
can describe a different payload. Never accept its own checksum as the
original pin. This synthetic comparison does not validate new metadata
or stable promotion.

### PF10.1 §20.89 — compare synthetic platform metadata

Ordinary integrity verifies the image index. It cannot inspect the child
manifest or config from a digest alone. For the supplementary offline
comparison, call `check_image_binding` in the trusted copy of
`scripts/v4/verify-release-manifest.py` with the same manifest bytes,
stationary payload and independent `expected_sha256`. Provide `metadata`
separately as a dictionary keyed by (image role, Linux platform) with
(child manifest bytes, config bytes) tuples. Require all 11 roles on
both linux/amd64 and linux/arm64. Keep each document within 1 MiB.

The fixed canonical synthetic profile has no layers. Every index child
must match its descriptor. Each config must match the child and declare
the expected OS, architecture, user 10001, role, source revision, tree
and platform.tar digest. The returned config digests identify only the
compared bytes. Missing evidence or any mismatch means this comparison
failed; do not fall back to ordinary integrity. This is not a reader for
real image layouts, layer validation, authentication, proof of a running
container or permission to install. The CLI makes no supplemental claim.

### PF10.1 §20.95 — synthetic wheel minimum contents

A matching RECORD does not establish that the host modules were included.
Check exact nonempty paths for all target wheels. Reject an incomplete
candidate rather than editing the archive. These header-only synthetic
checks do not prove the complete import graph, ABI, executable behavior,
source equivalence, signing or qualification.

### PF10.1 §20.109 — compare the registered Python changes

For the synthetic three-wheel set, ordinary integrity requires nonempty
entries at all 15 modified Python paths from the pinned patch register.
It checks the scanned member digests against RECORD and against each
other across Linux x86_64, Linux aarch64 and Windows AMD64. Three
matching upstream copies would still agree.

For the additional Python comparison, first independently verify the
trusted source checkout, patch register and fleet lock. Keep that source
and the candidate stationary. Call `check_fork_python(raw, expected_sha256,
payload)` from the trusted verifier with the independent manifest pin.
Require `fork_python_checked` to be true. A mismatch or unavailable file
blocks this comparison; never substitute a successful structural check.
The synthetic fixture deliberately uses non-executable comments and
does not match actual source. The CLI does not perform this comparison.

This leaves compiled patch parity, full dependency coverage, binary
compatibility, image content, trust and the pre-upload gate outstanding.
Do not upload, install or trade on the strength of either result.

### PF10.1 §20.110 — offline runtime dependencies

Use `check_runtime_wheels(root, lock, expected_sha256, python_version=...)`
in the trusted manifest verifier on a separate, stationary dependency
directory. Supply exact runner lock bytes and the independently approved
lock digest from the verified materials, never the candidate's own hash.
Supply the exact 3.12 patch version from the pinned build target. Require
both `amd64/` and `arm64/`, each with exactly one wheel per locked package.
No core wheel, source archive, symlinks or unrelated files belong here.
This is the Bookworm runner profile only. One hash means a shared wheel,
two mean architecture-specific wheels. Unsupported lock formats, pins
or tags require separate review, not downloading a substitute.

Compare returned filenames, tags and SHA-256 values to the signed
inventory, runtime images and offline payload before promotion. Any
error or absent evidence blocks that step. This check reads pinned
archive identity headers, not package code. It does not resolve
transitive requirements, qualify native binaries, inspect installations,
authenticate the manifest, run an upload gate or authorize publishing.
The ordinary integrity CLI makes no dependency inventory claim.

PF10.1 §§20.83, 20.83.1, 20.89, 20.95, 20.109 and 20.110–110.2:
implemented-verified
for the bounded synthetic manifest and dependency comparison at
`8a6e654b73cc964a188c5e2e923440a2eed3a7f2`. Both
[pull_request 52691470448](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52691470448) (attempt 1)
and [push 52691465441](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52691465441) (attempt 1)
passed at that exact head. Each passed all 16 selected steps across
five jobs: Classify baseline v2 CI route, Lint scripts + compose,
Migration test suite, m2b-fixture-contract and Accounting release
contract. Nietzsche approved all nine unchanged paths. The isolated suite
passed 6394 tests. Local checks covered 560 manifest cases and 656
related cases. These comparisons do not qualify a host, compiled
modules, images, installation, upload, release or runtime.

### PF10.2 synthetic online archive pairing (§20.86)

On the trusted verifier system only, use `verify_received_online` in
`scripts/v4/assemble-online-bundle.py`. Supply the expected v-prefixed
RC tag, exact basename and compressed bytes, the independent outer
SHA-256, original manifest and its independent SHA-256, full stationary
staging tree, detached signature and independently provisioned public
verification material and fingerprint. Also provide the independent
§20.89 metadata for all eleven roles on both Linux architectures, keyed
by (role, platform) with the child and config bytes in that order.
Never take trust pins from the download. Do not send the build inventory to an installation target.

The verifier compares opaque bytes to the in-memory transport wrapper
from the fully checked inputs. It does not open the received archive.
Use the same Python and compression toolchain as the producer. If even
one byte differs, stop and investigate the candidate, pins and toolchain.
Do not replace the candidate, repin a received file or substitute another
artifact bearing the same version. A matching receipt binds the archive
and manifest digests. It does not prove extraction, staging origin, host
readiness or release eligibility. Retain the independent outer check
and staged-file preflight. No installation or download is authorized.

PF10.2 §20.93: in §13.5 reject a placeholder consisting entirely
of zeroes for the attempt or any configured image digest, even on both
sides. Recollect the evidence. Leading zeroes alone are valid. This
comparison never substitutes for full manifest verification or fencing.

PF10.2 §20.93.1: require the exact synthetic image inventory, UID and
both Linux targets before comparing observations. Reject placeholder
digests, reused runtime references and runtime/base overlap. Configured
index, platform and observed local image ID are distinct concepts.
Within the synthetic profile (§20.93.3), aliases of one configured
image must agree on its local image ID. Do not accept the same local
ID for different configured images, even if both observations agree.
A match cannot identify a running image, validate host state, authorize
a shutdown or establish that a backup can be restored.

PF10.2 §20.107: retain `image_binding` from the received-archive
receipt with its manifest pin. The online target is amd64, but omitting
arm64 evidence invalidates the common index. Stop on disagreement.
This nested result covers synthetic descriptor consistency only; it
does not attest a running host, authenticate a signer or verify layers.

### PF10.2 §20.102 — CLIENT denial

Both staged preflights require the Docker CLI version banner and
Compose short version, not just successful exit codes. For CLIENT,
check the operator's Docker CLI and Compose plugin separately using
the client checks in V4 host setup. Expect a Docker version banner
with a three-part version and a three-part Compose version (optional
v prefix). Check docker-ce-cli or docker-compose-plugin with the host
administrator if absent or unrecognized. Do not bypass the check.
A recognized client response does not establish a supported version,
a running engine, the operator's access or permission to install.

A binary NUL in either version response invalidates the check.
The preflight reports CLIENT without forwarding tool diagnostics;
use the separate operator checks to diagnose the failing prerequisite.

### PF10.2 §20.111 — unchanged upgrade contents

Use `compare_upgrade_restore` in the same trusted verification image
with independently pinned source and target documents. This is an
additional, closed profile. A `compare_restore` result alone is not an
upgrade comparison. Retain the same financial evidence, attempt, backup
and time bounds as §13.5. For every independently identified account
compare the following backup-generation inventories:

- Source: `original` before copying and `archived` from the sealed backup.
- Target: `recovered` from the isolated restored copy before later events
  are replayed. The financial `rows` must still include all subsequent
  facts through the independently established cutoff.

Require the same object at all three points. Use nonzero lowercase
SHA-256 references for `settings`, `catalogs`, `permissions` and
`protected_storage_receipt`. The last identifies independent custody
evidence. Never supply secrets or direct hashes of credentials. Include
`strategies` keyed by exactly the strategy IDs in `stops`. Each value
contains references for `package`, `version`, `parameters`,
`effective_config`, `checkpoint`, `state`, `account` and `permissions`.
Require distinct account bindings and include the compared account.

A match is limited to the supplied inventories. Independently establish
coverage, source authenticity, encryption and recoverability, review
every account and repeat financial and venue reconciliation. Any missing
or altered evidence blocks progression. This profile allows no intentional
settings or strategy changes. It cannot perform or authorize upgrade,
rollback, restore, service start or resumption of trading.

#### PF10.2 §20.111.1 — check all accounts together

Do not combine individual matches by counting receipts. Use
`compare_upgrade_fleet(pairs, expected_sha256=...)` with a nonempty
tuple of (source bytes, source pin, target bytes, target pin) tuples.
Use the same §20.111 document format for each account. Pass each
account exactly once. The order of accounts is immaterial; journal
order within each account is not.

Obtain the expected SHA-256 separately from trusted evidence covering
the whole cut. Hash one compact sorted ASCII JSON object without a
trailing newline, with exactly these fields:

- `scope`: the §13.5 scope without account, source and epoch. Require
  one attempt, manifest, schema, backup, quiescence, active, target
  and pre_restore_snapshot across the fleet.
- `backup_ms`, `through_ms` and `stops`: one common interval and
  complete preserved stop map.
- `inventory_sha256`: SHA-256 of the original §20.111 inventory in
  the same canonical encoding, including all strategy/account bindings.
- `accounts`: keyed by account digest, each with exactly `source` and
  `epoch` from that account's scope and `source_sha256` and
  `target_sha256` for its two pinned documents.

Never derive the expected reference from the candidate being checked.
A match neither authenticates the supplied pins nor proves the original
account or venue inventory was exhaustive. Preserve the independent
writer, reconciliation, custody and recovery gates. Keep entries denied.

PF10.2 §§20.86–86.1, 20.93–93.3, 20.102–102.1, 20.107–107.1 and 20.111–111.1:
implemented-verified
for the bounded offline archive, stop, client and preservation checks at
`357d479c4583c753b51c0510fb416a76b104fc72`. Both
[pull_request 52701634725](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52701634725) (attempt 1)
and [push 52701629199](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52701629199) (attempt 1)
passed at that exact head. Each passed all 16 selected steps across
five jobs: Classify baseline v2 CI route, Lint scripts + compose,
Migration test suite, m2b-fixture-contract and Accounting release
contract. Huygens approved all 14 unchanged paths. The isolated regression
passed 6677 tests. The shared worktree reproduced all 268 expected
failures and 16 controls before implementation, then passed all 284
selected checks. No installation, host, real backup, upgrade, rollback,
restore or runtime qualification is established.

### PF10.3 synthetic platform comparison (§20.92)

For platform-specific checks supply an independent Linux target and
the trusted in-memory result of §20.89 for the same pinned manifest.
Use assess_platform_monitoring with the pinned project inventory,
observations and decision clock. Check every service against its role's
config digest, including shared roles. Never infer the target from the
first container or use an index or child digest as the config ID.

An inconsistent inventory is invalid. Do not substitute ordinary
monitoring. Drift in a subsequent observation remains a monitoring
fault even with a delivery receipt. Neither check authenticates inputs
or inspects a host. Actual runtime equivalence is still unresolved.

The synthetic relay accepts one primary receipt and one escalation,
with acknowledgement due strictly after opening (§20.98). Repeated
deliveries or an impossible window are invalid evidence. Missing
deliveries and pending acknowledgement retain their distinct outcomes.
VERIFIED concerns only the supplied exercise. It neither resolves
findings nor demonstrates delivery outside the exercise.

### PF10.3 §20.108 — providing the local readiness callback

For the isolated synthetic profile, construct `make_role_probe` with
the role, independently verified manifest, baseline and baseline pin.
Supply a trusted millisecond clock and a bounded local observer. Use
the resulting callback only with the same role in the one-request
responder. Rebuild it on inventory change. Do not use the aggregate
health result or a static success as the role's own observation.

For each request the observer supplies exactly `role`, `source_id`,
`baseline_sha256`, `at_ms`, `ready` and `dependencies`. Include only
outgoing links from this role, in the consumer observation format above;
use an explicit empty map for roles without links. Require literal true
local readiness and reachability. Link times must be between request
observation start and capture, and capture no later than evaluation.
The callback rejects elapsed collection time of 500 ms or more. This
is a rejection limit, not a scheduler: the provider must bound its own
I/O and leave time for the reply. No host listener, process integration
or authenticated observation provider is supplied or qualified here.

### PF10.3 §20.112 — check the role mapping first

Reject the entire synthetic baseline if two distinct roles claim the
same local image ID. Apply this to aggregate monitoring and role-local
probes. Services that share a role must still agree on their image.
This catches an internal contradiction, not a unique but incorrect
image ID. Keep the independent platform comparison in §20.92.

PF10.3 §§20.92, 20.98, 20.108–108.1 and 20.112: implemented-verified
for offline synthetic monitoring only at
`d84b75430c705d7f20f96ee07266e6e51e8a27a9`. Both
[pull_request 52711932664](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52711932664) (attempt 1)
and [push 52711925185](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52711925185) (attempt 1)
passed at that exact head. Each passed all 16 selected steps across
five jobs: Classify baseline v2 CI route, Lint scripts + compose,
Migration test suite, m2b-fixture-contract and Accounting release
contract. Curie approved the eight frozen files. The isolated
regression passed 6935 tests. On the validation branch 258 expected
failures and 352 controls preceded 610 passing monitoring cases. All
nine comparison commands matched isolation. No host verification,
external alert delivery, entry, deployment or release is implied.

### PF6.1 §20.94.1 — synthetic account coverage

Check `account_coverage_complete` separately from pagination and
native success. Missing, partial or conflicting coverage means stop
and investigate. Do not filter an independent cut down to selected or
cached instruments. Verify the configured inventory, actual cache,
source independence, normalized record digests, freshness and attribution
separately. Preserve mismatches, manual and external activity. Remain
stopped or REDUCING under existing controls. A successful comparison
cannot activate trading or authorize cancellation.

PF3.1 §§20.31.5–6: implemented-verified for the static bridge check at
`47bab248e2be3d22ef2922c70567084418fdd9a7`. Both
[pull_request 52721059847](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52721059847) (attempt 1)
and [push 52721052089](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52721052089) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved the seven frozen paths. The isolated regression passed
6954 tests. On the validation branch the three stages reproduced 5, 4
and 10 failures, then 254 module tests passed, including 20 bridge
cases. All seven comparison commands matched isolation. No strategy
source change, execution, persistence or runtime attribution claim.

### PF3.2/PF8.1 §20.103 — Resume is supervisor-owned

For Resume, establish explicit supervisor ownership before requesting
a RUNNING intent. The manager and supervisor checks both require it,
as does the native restart check. Re-establish missing evidence rather
than converting Resume into Start or Restart. A queued intent neither
starts a process nor releases an entry block.

PF6.1 §§20.94.1–2: implemented-verified for synthetic account coverage at
`b107bad47ef7c4abad1dc4f5b5372f0dd7224596`. Both
[pull_request 52731989434](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52731989434) (attempt 1)
and [push 52731980044](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52731980044) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Rawls approved the nine frozen paths, including 3542 independent
comparisons. The isolated regression passed 7059 tests. The validation
branch reproduced 106 expected failures and 114 controls before 220
module tests passed. Seven comparison commands matched isolation.
No claim of live capture, source authentication or activation authority.

### PF3.3 §20.32.2 — pending protection

Do not queue Restart or Resume while a native protective order is still
PENDING. Another active stop or an empty position report does not resolve
it. Keep existing fences and protection management. Reconcile the native
outcome before reassessing the full cut. A REDUCING result here is not an
instruction to cancel, flatten or dispatch a process.

PF3.2/PF8.1 §20.103: implemented-verified for supervisor-owned Resume at
`d545697a638f1692755097661648974bd52bf7c7`. Both
[pull_request 52742938182](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52742938182) (attempt 1)
and [push 52742931898](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52742931898) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved the twelve frozen paths, including 75264 independent
comparisons. The isolated regression passed 7084 tests. The validation
branch reproduced seven expected failures and 249 controls before 256
module tests passed. Eight comparison commands matched isolation.
A queued Resume does not dispatch, establish persistence or grant entry.

### PF4.1/PF5.3 §20.113 — reconcile before comparing a proposal

For the single-position offline comparison provide PF6.1 pages and
the independent inventory at the proof cut, including the whole
selected instrument set and all five streams. Supply the observed
generation, retries and uncertainty/activity lists even when empty.
Use the PF5 financial admission contract's normalized IDs. Never use
a page flag as a substitute. On RECONCILIATION_INCOMPLETE retain the
evidence, resolve unknown activity and repeat the full comparison.
Do not retry an order, infer that protection is sufficient or start
a node from this result.

For §20.113.1 also supply the independently approved whole-record
`expected_source_identity_sha256` defined in the PF5 admission contract.
Use the same pin for source-bound onboarding. Never calculate the
expected pin from the submitted host or accept a receipt from an
untrusted caller as approval. A mismatch stops the comparison before
calculator replay. Authenticate actual bytes and deployment separately.

PF3.3 §20.32.2: implemented-verified for pending native protection at
`ddf32bc8fc7514e10c6e44270521cbf6bcfbc367`. Both
[pull_request 52753873118](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52753873118) (attempt 1)
and [push 52753865228](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52753865228) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Curie approved the nine frozen paths. The isolated regression passed
7106 tests. Of 20736 synthetic comparisons, 54 previously queued
decisions now block. The validation branch reproduced 12 failures and
266 controls before 278 module tests passed. Eight commands matched
isolation. No venue state, actual restart or protection was verified.

PF4.1/PF5.3 §§20.113–113.1: implemented-verified for the synthetic
account coverage and source identity comparison at
`7901ef576c73a0c11c02365354db6552b08d9ff6`. Both
[pull_request 52765309079](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52765309079) (attempt 1)
and [push 52765300722](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52765300722) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Rawls approved the nine frozen paths after test correction M1.
The isolated regression passed 7155 tests. The validation branch
reproduced seven failures and 380 controls before all 429 module
tests passed. Nine commands matched isolation. No evidence of real
account coverage, loaded source identity or operational authority.

### PF8.1 §20.116 — check executable and config together

For synthetic onboarding with supplied bytes use the source-bound
command comparison in the PF8.1 spec. Provide independent pins for
the native identity, request and observation. Reject any source mismatch;
do not retry with only flags or a data receipt. A match reports the
three additional hashes, not approval to register, deploy or trade.
Verify provenance, installation and runtime identity separately. If an indexed observation
is interrupted, discard it. Do not combine it with a subsequent read.

PF10.2 §§20.115–115.1: implemented-verified for the synthetic offline
transport and detached platform comparison at
`34db058323bdc7b88bd45b66000c6d7e992efbc6`. Both
[pull_request 52774848274](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52774848274) (attempt 1)
and [push 52774839436](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52774839436) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Curie approved the eight frozen paths. The isolated regression passed
7202 tests. The validation branch reproduced six missing-evidence
failures before all 93 module tests passed. Six commands matched
isolation. No image contents, installation, runtime or release authority
were established.

### PF10.3 §20.117 — responder and probe must name the same service

Pass the callback returned by `make_role_probe` directly to `respond`.
The responder calls it once with the validated service name. Use the
service, not its image alias: manager and supervisor are distinct.
A mismatched role gets DENY before observation. A callback that accepts
no arguments also fails closed; do not wrap it to ignore the service.

The underlying collector still takes no arguments. A standalone
`probe()` checks only its own bound role. Ship the responder and SDK
together. This comparison does not authenticate an arbitrary callback
or qualify a listener, container, dependency or host.

PF8.1 §§20.116–116.1: implemented-verified for comparing synthetic
source and configuration bytes with a pinned native identity at
`667483b2b8c540f1631f15449fb77ae380194dcf`. Both
[pull_request 52787537988](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52787537988) (attempt 1)
and [push 52787529565](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52787529565) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Rawls approved the nine frozen paths, including the indexed observation
correction. Isolated regression passed 7294 tests. Validation reproduced
40 failures and 262 controls before 354 onboarding tests passed. Nine
commands matched isolation. This does not attest installed source or
authorize registration, deployment, entry or execution.

#### PF10.1 separate manager projection context

For offline package checks only, add `"layout":"manager-projection-v1"`
to a separate canonical platform source policy. Require independent
policy SHA-256 and the same exact remote, clean commit, tree and file
hash checks as the runner. List exactly `nui/manager/v4_dashboard.py`
and `nui/sdk/api_contract.py`. The assembler preserves both paths under
`app/`. Check the archive with `verify_context` and that same trusted
policy. Never infer the profile or its pin from an archive.

Keep the runner policy unchanged (no layout field, SDK at `app/sdk`).
Do not substitute the manager pair for platform.tar. This checks only
the static projection dependency, not the router, authentication,
packaged runtime, running UI, manifest binding, build or installation.

PF10.3 §§20.117–117.1: implemented-verified offline for synthetic
responder and probe role comparison at
`cedcaa1124a2e2950da55c25de29bff69c8a69e7`. Both
[pull_request 52801161487](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52801161487) (attempt 1)
and [push 52801151278](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52801151278) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved ten frozen paths after the transfer-count correction.
Isolated regression passed 7323 tests. Validation reproduced 48 failures
and 640 controls before 688 passed. Eight commands matched isolation.
All 182 cross-role pairs denied without collecting evidence. Keep the
responder and SDK paired. No listener, live collection or host qualification.

### PF10.3 §20.120 — readiness socket ownership

Applies only to NT-V4 application roles under DEC-2026-12-31-SECURITY, not PostgreSQL, Redis or migration.

The synthetic Linux role host can call `serve_readiness(role, observe, stop)`
once in PID 1, UID/GID 10001. Supply the matching §20.117 role probe and
a threading.Event. The observer must be bounded and must check current
dependencies. The loop runs synchronously; the host owns scheduling, status
and shutdown. It does not run a role or install a command.

Only use the container's fresh, private /tmp. Never share the endpoint.
Binding errors propagate. Closing does not unlink a path: dispose of the
private tmpfs with the container, not by deleting an existing socket.
The Linux client must be a separate process with matching UID/GID.
A stop observed before or during collection denies readiness. Set the
event before teardown; allow for bounded in-flight IO and collection.
This cannot revoke a reply already issued. Migration remains exit-only.

Simulated listener tests exercise the loop over anonymous socket pairs.
They do not establish OS ownership, image installation or host readiness.

PF10.1 §20.118: implemented-verified offline for separate manager
projection packaging at
`28c1e1181a7385687feae593e755c3346a20b792`. Both
[pull_request 52814022338](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52814022338) (attempt 1)
and [push 52814012587](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52814012587) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved eight frozen paths. Isolated regression passed 7344
tests. Validation reproduced 10 failures and 11 controls before 21
focused, 73 context and 638 adjacent tests passed. All six commands
matched isolation. The separately pinned projection preserves nui.sdk;
it does not replace the runner archive or qualify manager startup,
release material binding or deployment.

PF11.1 §20.35.1: compare interruption receipts by their stable identity,
not by the evolving replay verdict. Keep all evidence, including gaps.
The synthetic fixture makes no durable storage or restart claim.

PF11.1 §20.35.2: an interrupted native synthetic fill remains uncertain
even after full inventory. A missing inventory additionally fails the
fresh-reconciliation condition. Treat any other episode failure as an
invalid scenario, not a valid recovery receipt. This profile demonstrates
neither persistent records nor a live lease.

### Synthetic core exercise (§§20.30–35.3, 20.39–43, 20.52, 20.54.1, 20.60–81, 20.96)

Run the §20.96 test command with strategy imports blocked. Only the
platform test actor runs. Require five closed ALPHAUSD minutes to match
the fixed synthetic catalog before aggregation; use the resulting bar
and quote in the native engine. Require one fill and 19 export rows.
A fresh envelope can still carry a stale or incomplete report. Check
status and reasons on every row. The hedge and interrupted restart
fixtures are separate synthetic scenarios: a cancelled IOC remainder
alone does not establish a local race, verified local alert evidence
does not clear a stop and no comparison authorizes restore.

Do not use this fixture as a live feed, financial authority, service
health check or release rehearsal. No clean-host evidence is produced.

For the fixed IOC fixture only (§20.96.1), initialization is at the
five-minute close with protection NONE. Contradictory metadata must
fail before attribution. Review the full isolated shell invocation
when changing the workflow. Do not generalize the simulated timings
to a venue or infer real protection from the fixture.

For the fixed synthetic spot IOC (§20.96.2), compare the whole native
OrderFilled payload before replay. The order has no protection tags or
position side. A later LONG position does not supply an order field.
Do not infer identity from equal PnL or apply these fixture-specific
constraints to other orders.

### PF11.1 §20.94.3 — fixed synthetic hedge script

The native cache and five observed streams are compared to a separate
fixed scenario, not a second copy of the capture. Inspect every changed
report or cache mismatch. Never regenerate expectations from an observed
run to clear a failure. A match cannot replace independent, fresh,
authenticated account evidence, attribution or runtime qualification.

### PF11.1 §20.101 — interpreting the synthetic hedge comparison

Only the fixed two-leg script is covered. The mark, entitlement,
normalized collateral and proposal are test assumptions. They are not
signed evidence or a mapping from venue free balance. The frozen record
digests detect drift, not authenticity. Do not extrapolate this replay
to order authorization, actual collateral sufficiency or PF5.3 support.

### PF11.1 §20.106 — initialized order comparison

The native fixture observes a synthetic unsubmitted BUY, never a live
order. The candidate comes from the order, not the pinned inventory.
Compare both original and current flags. Preserve native precision:
numerically equal Decimal values can carry different price or quantity
scale. A positive comparison here is not execution permission.

Do not infer native values from displayed decimals alone (§20.106.1).
Reject raw units not representable at the declared precision and
mismatched initialization options. No rounding to repair evidence.

For §20.106.2, do not accept lookalike numeric or identifier subtypes
in the fixed fixture. Compare native identifiers as well as their text.
An unchanged display alone cannot establish unchanged order identity.

PF10.3 §§20.120–120.1: implemented-verified offline for the role-owned
readiness listener at
`5498e2e92c03ef6040dade8a4a9bd2bd7426ceb8`. Both
[pull_request 52826215460](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52826215460) (attempt 1)
and [push 52826210025](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52826210025) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Curie approved eight frozen paths. Validation reproduced the 39
missing-listener failures before 39 focused, 727 combined and 2433
adjacent cases passed. All six validation checks matched isolation.
Isolated regression passed 7383 tests. Anonymous socket pairs and
simulated process identities do not qualify a real listener, service
startup, clean host, release or deployment.

### PF11.1 §20.114 — synthetic Spot account receipt

For the fixed ALPHAUSD.XEUR NETTING cases, page success alone cannot
verify reconciliation. Compare the pre-run account script with the
observed reports and cache. If they disagree, retain the uncertainty
and investigate before retrying any operation. The simulated terminal
IOC leaves an open, unprotected position. Even a verified reconciliation
receipt is not permission to restart, enter or redispatch.

PF11.1 §20.30 and related synthetic harness through §20.106.2:
implemented-verified offline for the fixed native test profiles at
`73e3b40e8f428352b76ffbeb580239fb491f2849`. Both
[pull_request 52835894267](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52835894267) (attempt 1)
and [push 52835887773](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52835887773) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved twelve frozen paths. Isolated regression passed 8033
tests. Each hosted fixture job passed separate 1247 and 761 test
selections. Spot reconciliation here is page-only and minute data
uses a placeholder. These checks do not establish account coverage,
installed strategy identity, G-CORE, release or deployment.

PF11.1 §20.119: the synthetic five-minute exercise checks the PF0.4
actor file and an embedded JSON constructor profile before aggregating
five closed one-minute bars. The config key is virtual, not an install
path. Source checkout, loaded code, keys, production strategy identity
and successful deployment are not attested by this comparison.

PF11.1 §§20.114–114.1 fixed Spot account reconciliation:
implemented-verified offline for the fixed native test profiles at
`ccd7af55e25a3e03338e0fa0901ca6bb6c4d24cd`. Both
[pull_request 52847346645](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52847346645) (attempt 1)
and [push 52847339665](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52847339665) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved nine frozen paths. Isolated regression passed 8075
tests. Each hosted fixture job passed separate 1247 and 803 test
selections. The four fixed Spot profiles compare native reports to an
independent script. This does not establish venue authentication,
installed strategy identity, G-CORE, release or deployment.
