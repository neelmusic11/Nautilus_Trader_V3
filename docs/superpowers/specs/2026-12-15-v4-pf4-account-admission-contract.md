# V4-PF4.1 Account-Bound Admission Contract

Status: static/non-live implementation candidate; no runtime authority

Task: `V4-PF4.1`

Requirements: `RISK-01`, `EXEC-01`, `FND-002`, `FND-008`

## Purpose and boundary

This contract defines the smallest account-bound entry-admission seam between
future strategy intent and NautilusTrader's native submission path. It is
evidence for the PF4.1 design only. The implementation in
`ntv4/risk_admission.py` is pure, disabled by default, and does not create a
lease, write a database, read credentials, contact a venue, submit an order,
calculate gross exposure or calculate PnL.

NautilusTrader remains the only execution, order, position, portfolio and
native-risk authority. An `ALLOW` result means only that a future caller may
continue to the native risk/submission authority; this seam never dispatches
to a venue itself. No current V4 runtime caller enables the seam.

Financial enablement remains a PF5.3 gate. The PF4.1 seam consumes explicit
PF5 evidence flags for complete signed-evidence/journal/calculator proof; it
does not derive or authoritatively calculate pending/open gross or negative
unrealized PnL.

## Exact identity binding

Admission compares every field in the durable and presented identity, with no
partial-match or fallback policy:

- account UID and account mode (`HEDGING` or `NETTING`);
- credential version, without secret material;
- strategy ID and version;
- configuration ID and SHA-256;
- source commit and source tree;
- LiveNode/deployment ID and deployment digest;
- accounting epoch;
- desired-state owner; and
- positive fencing generation.

Any mismatch returns `IDENTITY_MISMATCH` and cannot admit an entry.

## Execution lease and fencing evidence

The seam consumes the PF1.2 lease snapshot. The durable and presented lease
must have the same owner, generation, version, state and expiry; the lease
must be `ACTIVE`, unexpired at the supplied monotonic observation time, and
owned by the durable desired-state owner. The expected lease version must
equal the durable version. A stale generation, owner, version, expired/revoked
lease or CAS mismatch returns `STALE_LEASE`.

The evaluator never acquires, renews, revokes, expires or supersedes a lease.
Those are durable authority-store operations reserved for the PF1.2 runtime
implementation. If the authority store is unavailable, the seam returns
`AUTHORITY_STORE_UNAVAILABLE` and denies entries.

## Native risk and lifecycle prerequisites

Entry admission requires all of the following evidence:

1. the seam is explicitly enabled (the default is false);
2. the authority store is available;
3. exact identity and current lease checks pass;
4. desired state is `RUNNING`;
5. native reconciliation is complete;
6. there are zero uncertain commands;
7. native risk authority is `nautilus_trader` and reports ready; and
8. native risk bypass is false.

`STOPPED`, `PAUSED`, `REDUCING`, `KILLED`, incomplete reconciliation,
uncertain commands, unavailable authority state, and unready/native-bypass
risk all deny new entries. Exits/protection are not dispatched by this seam
and remain governed by the native lifecycle/risk lanes.

## PF5 evidence gate

The seam consumes a complete, immutable PF5 evidence snapshot. The snapshot is
bound to the complete durable identity and repeats the accounting epoch; it
also carries:

- an observation timestamp, which must not be in the future and must be no
  older than the fixed 30-second static freshness bound;
- a journal-root SHA-256 reference;
- a signature reference, key-version reference and explicit verified-signature
  flag; and
- the exact versioned calculator identifier `nt-v4-pnl/v1`.

The identity, epoch, freshness, journal reference, signature verification and
calculator version are checked before the three financial predicates. The seam
admits only when the consumed PF5 evidence says all three conditions are proven:

- complete financial evidence is current for the exact identity and epoch;
- pending/open gross admission proof is complete; and
- negative-uPnL admission proof is complete.

Identity/epoch mismatch returns `PF5_EVIDENCE_MISMATCH`; stale or future
evidence returns `PF5_EVIDENCE_STALE`; an unverified signature returns
`PF5_SIGNATURE_UNVERIFIED`; an unexpected calculator version returns
`PF5_CALCULATOR_UNBOUND`; missing financial predicates return
`PF5_EVIDENCE_REQUIRED`. No balance, gross, PnL, margin or leverage arithmetic
is implemented here.

## Construction, immutability and decision binding

`AdmissionRequest` validates both `from_dict` input and direct dataclass
construction. All nested identity, lease, native-risk and PF5 evidence maps
are recursively frozen before evaluation, so a caller cannot mutate expiry,
identity or proof fields after validation. Structural mapping errors are
converted to `INVALID_REQUEST` by the evaluator and never become an ALLOW.

Every non-parse-error decision carries an immutable binding containing the
durable identity, durable lease and PF5 evidence snapshot used for that
decision. An ALLOW without that binding is invalid by construction, and the
binding has no venue-dispatch capability.

## Failure and rollback

Every denial is fail-closed with a typed reason and `venue_dispatch=false`.
The direct venue-dispatch request is always denied with
`DIRECT_VENUE_DISPATCH_FORBIDDEN`.

Rollback is limited to disabling this candidate seam and preserving native
risk, immutable execution evidence, exits and protection. No lease, database,
credential, account or venue state exists to roll back in this static batch.

## Fixture evidence

`tests/v4/fixtures/risk_admission_cases.json` covers default-disabled behavior,
the hypothetical exact-proof admission, every identity field, stale owner/
generation/version/expiry, authority-store loss, native-risk readiness and
bypass, reconciliation and uncertainty, stopped/paused/reducing/killed states,
PF5 identity/epoch/freshness/signature/calculator and predicate gaps, direct
venue side-channel denial, malformed nested input, immutable snapshots and
decision binding.

The fixture is adversarial design evidence only. It does not authorize PF5,
runtime activation, database/DDL, credentials, venue access, Docker,
deployment, release, strategy qualification or cutover.
