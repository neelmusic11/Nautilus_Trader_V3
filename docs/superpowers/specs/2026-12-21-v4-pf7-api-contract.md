# NT V4 PF7.1 Versioned API and Receipt Contract

**Status:** implemented-verified bounded static/non-live contract evidence at
`0891ca84677dc1a7fce4d4f48eabdd458ea14c5d`.
This specification does not authorize database access or schema changes,
runtime route activation, command dispatch, recovery dispatch, credentials,
venue access, Docker/Compose, deployment, release, strategy qualification or
cutover.

## Purpose and authority

PF7.1 defines the authoritative wire contract for projections, exports and
command/recovery receipts. It consumes already-derived evidence from PF3–PF6;
it does not become a trading, order, position, accounting or recovery
authority. NautilusTrader remains the only execution, order, position,
portfolio and native-risk authority. PF5.1's append-only journal and PF5.2's
versioned exact-Decimal calculator remain financial authorities.

The static implementation is `nui/sdk/api_contract.py`. It is intentionally
stdlib-only and pure. Future API routers may adapt durable database rows to
these values, but this batch does not register routes or open a database.

## Projection envelope

`build_projection_envelope` accepts an already-calculated payload and emits a
stable envelope with:

```text
contract       = V4-PF7.1
schema_version = 1.0.0
resource       non-empty logical projection name
method         non-empty calculator/projection method identity
method_version non-empty method version
as_of_ms       non-negative integer or null when no observation exists
state          fresh | stale | unknown | error
source         read-only source identity and generation/watermark metadata
payload        present only for fresh evidence
reason         null for fresh evidence; required otherwise
```

Fresh payloads are copied, not calculated. Stale, unknown and error states
cannot expose a payload, and cannot omit their reason. The source must declare
`read_only=true`; `live_trades` is rejected as a financial authority. This
keeps the API/export boundary on the PF5.1 journal and PF5.2 calculator rather
than reintroducing a legacy side channel.

## Export parity

`projection_to_export_rows` derives rows from the exact envelope payload. It
does not recalculate metrics or read another source. Each row carries the
contract, resource, method, method version, as-of, state, metric value,
metric state, journal watermark, source generation and the complete read-only
source identity. A non-fresh envelope emits one `__projection__` row carrying
its explicit state and reason instead of returning an empty export that could
be mistaken for zero facts.

Export conversion revalidates the complete envelope before flattening. It
cannot accept an invalid state, a payload attached to stale/unknown/error
evidence, a missing reason, an unexportable fresh payload or a
non-read-only/live-trades source introduced after envelope construction.

The API and export therefore share one calculator/method identity, one source
generation and one as-of boundary. Decimal values remain strings supplied by
the PF5.2 serializer.

## Command receipts

`build_command_receipt` requires distinct `command_id`, `correlation_id` and
`idempotency_key` values plus a command verb, as-of timestamp and one of the
PF3 lifecycle states:

```text
queued | claimed | dispatched | uncertain | verified | failed
```

The typed outcome must agree with the lifecycle state. `UNCERTAIN` is never
reported as known and requires an actionable reason. Failed commands require a
reason; queued, claimed, dispatched and verified receipts cannot carry a
failure reason. A duplicate or identity collision fails closed rather than
being presented as a new command.

## Recovery receipts

`build_recovery_receipt` requires distinct episode, operation, correlation and
idempotency identities. It supports the typed outcomes:

```text
RECONCILE_ONLY | VERIFIED | UNCERTAIN | FAILED
```

Each outcome is bound to its verification state (`observed`, `verified`,
`unknown` or `failed`). `UNCERTAIN` must remain unknown and cannot be paired
with verified evidence. Failed and uncertain recovery receipts require a
reason. The receipt records evidence of an operation; it never dispatches or
claims that a venue mutation occurred.

## Static/non-live boundaries

The PF7.1 module has no FastAPI, database, network, subprocess, Docker,
credential or exchange dependency. It performs no accounting arithmetic and
does not import or read `live_trades`. It is safe to test with in-memory
fixtures only. Route registration, durable projection queries, authentication,
RBAC and observability integration belong to separately approved PF7.2/PF7.3
work.

## Acceptance and rollback

The focused contract suite is:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
python3 -m pytest -q -p no:cacheprovider \
tests/v4/test_pf7_api_contract.py
```

Acceptance also requires the existing PF3–PF6 static regression,
documentation/traceability, source-lock, conflict/secret-shaped and diff
checks, independent read-only review, scoped commit/push and exact-head CI.
The final focused suite is `25 passed`; the complete `tests/v4` regression is
`1607 passed`; documentation/traceability is `9 passed`; source-lock is
`156 passed`; and the exact-head push run `50935250172` and pull-request run
`50935257637` are terminal `success` at the SHA above with all five required
jobs green: `Classify baseline v2 CI route`, `m2b-fixture-contract`, `Lint
scripts + compose`, `Migration test suite` and `Accounting release contract`.
The earlier independent review findings were converted to RED coverage and
corrected; a fresh delegated post-correction review was unavailable because
agent-thread capacity was exhausted, so the coordinator's final audit is the
recorded closeout review rather than a second delegated approval.
The documentation/lock-only coordinator receipt is
`a73b826b97c0c7b5ef1989b220c77362e4776c3f`; its exact-head push run
`50944421726` and pull-request run `50944429675` are also terminal `success`
across all five required jobs.

Rollback is additive: stop consuming the PF7.1 envelope/receipts and retain
the existing readers and immutable evidence. Do not edit or delete PF5.1
journal facts, PF3 command facts or PF6 recovery evidence.

## §20.63 — snapshot and export invariants

A fresh observation has a timestamp, source generation and journal
watermark. Validate nested JSON evidence on a detached copy. Reject
legacy live_trades lineage at any depth. The ten v1 envelope fields
are exact; export revalidates them once and uses that validated result.
No secondary or unvalidated metadata overrides the source.

Fresh metrics are nonempty and exclude the __projection__ sentinel.
KNOWN carries fixed-point ASCII decimal text, without a reason; STALE
and UNKNOWN carry explicit null and a nonempty reason. Envelope
freshness describes the observation, not the availability of each
metric. Never replace gaps with zero or recompute accounting values.

The plain metrics-only v1 form remains supported. Embedded PF5.2
calculator evidence requires its contract, USDT reporting currency,
status, reasons, method/version, timestamp and read-only source.
Complete reports cannot carry reasons or unavailable metrics.
Timestamps, calculator identity and source generation/watermark must
match the outer observation. This checks consistency, not authenticity,
signature validity, completeness of upstream data or trading authority.

PF5.2 report fields (calculator, reporting_currency, status or reasons)
require the report bindings even if a caller omits the contract marker.
Reserve source_generation and journal_watermark for the source and
method/version for the envelope, not metric or direct payload fields.
Metric fields are state, value, optional reason, unit and definition.
Reject the exact legacy marker (including case/whitespace aliases)
as a key or string anywhere in source or payload JSON.

When present, as_of_ms, method and method_version on the outer or
embedded source must match the observation exactly. A timestamp is
an integer, never a float or Boolean. A non-fresh diagnostic with no
observation may carry matching explicit null timestamps. Omission of
these optional source fields remains valid.

### §20.63.1 — Exact receipt identifiers

For command and recovery receipts, supply nonempty, printable, unpadded
text for every ID, idempotency key and command verb. Reject control
characters, invisible formatting and invalid Unicode. Never trim an
identity or change its case. The existing distinctness checks still
apply. This is a structural check, not an authorization decision.

### §20.63.2 — Embedded PF5.2 report export

For an embedded PF5.2 report, each PF7.1 metric row additionally carries
the validated report's status and an independent copy of its reasons,
including an empty list. Do not infer either field from metric availability.
The observation state can be fresh while the report status is INCOMPLETE
or STALE. The metric's own metric_state and reason describe only that
metric. Plain metrics and non-fresh diagnostic rows keep their v1 shapes.

### §20.63.3 — Unique outer fields

Read the supplied envelope pairs once. Require distinct string keys
before comparing the exact ten-field schema, even for identical repeats.
Use only the captured values for revalidation and export. This detects
duplicates visible in the supplied pairs, not duplicates already lost
during decoding. Producers must reject duplicate JSON keys at ingress.

### §20.63.4 — Shared evidence

Capture source and payload recursively as their pairs are supplied,
before requesting the next pair. Within a single build or export, use
the first observation of each shared mapping or list. A repeated reference
to a completed observation is valid; an active reference is a cycle and
must fail. Never retain caller-owned mutable evidence in the result.
Revalidation may traverse the detached copy, not reread the producer.
This does not synchronize producers or prove the upstream cut is atomic.

### §20.63.5 — Wire scalars

Require exact built-in strings for text (including contract and schema
identity, states, reasons, outcome and verification fields) and exact
built-in integers for non-null millisecond timestamps. Reject subclasses
before comparison: the value serialized must be the value checked. Keep
existing nullability, reason text, boolean and uncertainty rules.
