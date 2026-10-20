# Universal Reconciliation Identity Repair — Design

## Purpose

Provide a fleet-wide, evidence-driven way to resolve a class of live-position
reconciliation failures where a current Nautilus cache position has a different
`nt_position_id` from its already-journalled, strategy-owned `live_trades` row.

The system must repair only unambiguous, currently proven ownership mappings.
Everything else must remain unchanged, visible to the operator, and individually
actionable. S8 is a regression fixture, not special-case product logic.

## Non-goals

- Do not identify ownership from symbol, direction, timing, prefix, or quantity
  alone.
- Do not submit, cancel, reduce, close, adopt, or purge a position.
- Do not silently modify an ambiguous or stale candidate.
- Do not make the browser's transient alert list the system of record.

## Current State

The bridge currently emits `CACHE_POSITION_UNOWNED` and
`NATIVE_POSITION_PROJECTION_UNMATCHED` whenever it cannot find an exact open
`live_trades.nt_position_id` match. The relay has no cooldown for
`RECONCILIATION_ALERT`, so an unchanged mismatch is delivered on every cycle.

The front-end's current reconciliation action queue is derived from recent
browser-held alerts (`NTData._reconAlerts`). It can help orient an operator but
is neither durable nor sufficient for a position-identity repair workflow.

## Architecture

### Durable candidate ledger

Add a PostgreSQL-backed identity-repair ledger. One row represents one active
cache position within its immutable trading scope. Its stable candidate key is:

`manager_strategy_id + venue + account_id + position_mode + cache_position_id`

The proposed journal trade ID and expected revision are versioned fields, not
key fields. A later observation refreshes the same active candidate and retains
occurrence history instead of creating a parallel item. Only a *material* proof
or decision change increments `candidate_version`, which is the compare-and-swap
value used by a repair command. Each receipt independently advances
`observation_sequence` and `last_seen_at`.

The stable key is unique only for non-terminal candidates. A later mismatch in
the same scope after terminal resolution creates a new immutable candidate
instance linked to its predecessor; it never overwrites historical evidence or
inherits that predecessor's notification suppression.

The record stores only the evidence and state necessary to assess and execute a
repair:

- cache/native position ID, venue, account, position mode, instrument, direction,
  quantity, entry price, opening client-order ID, and observed timestamp;
- journal row ID, current journal position ID, corresponding immutable order
  provenance, quantity, entry price, database row revision, and evidence snapshot
  hash used at detection;
- evidence checks, automated decision, reason codes, first/last seen,
  occurrence count, and lifecycle state;
- repair actor, repair timestamp, before/after snapshots, verification outcome,
  and failure reason when applicable.

The bridge submits a complete evidence observation whenever exact identity
reconciliation fails; the dedicated identity-repair persistence API upserts the
record. The
unique stable key makes repeated scheduled cycles refresh a single candidate
instead of creating a stream of new work items. Each observation records the
full cache/venue/journal proof set and deterministic evidence hash. The hash
uses canonicalized identities and numeric values, and excludes observation
timestamps, occurrence counters, and other receipt metadata. Evidence is
admissible only when sourced from the authoritative native execution report for
that exact venue/account/mode and younger than a configured maximum age.

### Eligibility and automatic repair

A candidate may be automatically repaired only when all of the following are
true at detection *and again inside the commit transaction*:

1. Exactly one open journal row belongs to the affected strategy, venue,
   account, and position mode.
2. Exactly one current native/cache position matches the proposed cache ID in
   that same venue, account, and position mode.
3. Instrument and direction match exactly after canonical normalization.
4. Both sides carry the same immutable opening client-order or venue-order
   provenance; the owner strategy marker is also valid for that strategy.
5. Quantity and entry price agree exactly for this release boundary. A future
   non-zero tolerance requires an explicit, conservative policy persisted and
   enforced by the database across observation, eligibility, intent, and apply.
6. Native venue/cache evidence is fresh and no sibling strategy owns a
   conflicting candidate in the same venue/account/mode scope.
7. Neither the locked journal row nor the freshly re-read native/cache/venue
   evidence differs from the candidate revision and evidence hash.

The automatic operation is an atomic rebind of only the existing open journal
row's `nt_position_id` to the proven current native ID. It locks the candidate
and journal row, re-reads native/cache/venue truth immediately before commit,
then compares the complete evidence hash rather than relying on a database lock
for in-memory cache state. It records immutable before/after audit data and
enters `pending_verification`; only a fresh successful reconciliation moves it
to `auto_repaired`. Verification failure moves it to `verification_failed` and
emits an operator-visible alert.

### Ambiguous and operator-resolved repair

If any automatic condition fails, the candidate state is `needs_decision`.
No identity data is mutated. The candidate stays open until it expires through
positive resolution, is explicitly repaired by an operator, or is superseded
by a different current state.

The following are hard blockers for both automatic and manual repair: unknown
or stale native truth; non-unique cache or journal identity; missing or
conflicting immutable opening-order provenance; strategy, venue, account, or
position-mode disagreement; and a changed candidate revision/evidence hash.
An operator may approve only a candidate with one proven owner and fresh,
scope-correct evidence where automation was blocked solely because automatic
enqueue is disabled. Quantity or entry-price disagreement is a hard blocker
until a separately reviewed database-enforced tolerance policy exists. Manual
confirmation never overrides an ownership, freshness, quantity, or price
blocker.

The operator repair action takes the ledger ID and displayed candidate version,
not free-form symbols or IDs. The bridge reloads the current cache, venue
evidence, journal row, and ownership proof, then submits the exact proof receipt
to the dedicated database command function. It rejects any stale, missing,
duplicate, or changed candidate. The database function—not the bridge or
manager—owns the row locks, compare-and-swap mutation, lifecycle transition,
and immutable audit insert. The same atomic rebind and post-commit verification
apply; the audit actor is recorded as the authenticated operator rather than
`system`.

Candidate lifecycle is durable and explicit:

`detected` → `queued_auto` or `needs_decision` → `repairing` →
`pending_verification` → `auto_repaired` / `operator_repaired` /
`verification_failed`.

`superseded`, `resolved_without_rebind`, and `rejected_hard_blocker` are
terminal non-mutation states. Startup recovery resumes or times out a repairing
command through its lease; a scheduled verifier retries
`pending_verification` without presenting it as resolved.

## UI Placement

Use a hybrid placement model.

### Front page

The front page exposes attention and navigation only:

- `Needs identity repair: N` — high-priority count, deep-links to Health →
  Reconciliation → Identity repair queue.
- `Auto-repaired today: N` — informational count, deep-links to the completed
  view/audit history.

No automatic or manual repair button appears directly on the front page. This
avoids executing a sensitive position-identity operation in a high-density
overview screen and guarantees the operator sees the evidence first.

### Health → Reconciliation

Add an **Identity repair queue** with two tabular views.

`Needs decision` shows strategy, symbol/direction, current cache ID, current
journal ID, proof summary, blocking reason, first/last seen, occurrences, and
an **Inspect & repair** action.

`Auto-repaired / history` shows result, proof summary, actor, timestamps,
verification outcome, and an audit detail action.

Inspecting an item opens a confirmation panel containing the proposed old → new
identity mapping, evidence from cache/journal/venue provenance, expected
revision, and the exact reason automation was blocked. An operator must provide
the established strong confirmation for a live-state mutation before the repair
command can be issued.

## APIs and Command Path

- Read endpoints return paginated active and historical repair records from the
  durable ledger, optionally filtered by strategy and state.
- A manual repair endpoint accepts only a repair ID plus expected revision;
  standard local authentication and CSRF protections apply.
- Both automatic and manual repair use the same dedicated canonical command
  (for example, `rebind_position_identity`) and the same command-claim path.
  Automatic enqueue follows candidate persistence; manual enqueue follows the
  manager's before-action audit record.
- `NUIBridgeActor` is the proof orchestrator only. It consumes readiness
  envelopes, repeats cache/native ownership checks, and submits an exact proof
  receipt; it never issues `UPDATE live_trades ... nt_position_id`.
- A single versioned `SECURITY DEFINER` database command function is the sole
  journal identity mutation owner. It locks candidate then journal row in a
  fixed order, verifies complete immutable scope, lifecycle, candidate version,
  evidence hash, journal row ID, current identity, and `identity_revision`,
  performs the one-column compare-and-swap, inserts immutable before/after
  audit data, and moves the candidate to `pending_verification` atomically.
- The manager may enqueue only a repair ID plus expected candidate version. It
  cannot supply a free-form old/new PositionId and cannot update journal
  identity directly. Automatic enqueue remains disabled.
- A command idempotency key of `candidate_id + candidate_version` allows only
  one actionable command. Repeated delivery after completion returns the same
  durable result without a second mutation.

## Alerts

The candidate ledger, not an individual scheduled-cycle alert, controls
notification state. Existing raw `CACHE_POSITION_UNOWNED` and
`NATIVE_POSITION_PROJECTION_UNMATCHED` emitters must route through the ledger
and must not reach Telegram directly for an unchanged fingerprint.

- Alert on first unresolved candidate, evidence change, state escalation, manual
  repair failure, or post-repair verification failure.
- Send a resolution message on verified automatic or manual repair.
- Suppress unchanged unresolved repeats for a configured interval while retaining
  full occurrence counts and `last_seen_at` in the ledger.
- Do not suppress a distinct fingerprint or a new candidate after resolution.

## Safety, Audit, and Recovery

- Journal identity rebinding is transactional and row-lock protected.
- Feature code outside the dedicated database command function must not assign
  `live_trades.nt_position_id`; static inventory tests enforce this boundary.
- Compare-and-swap revision checks prevent preview/commit races.
- Before/after snapshots and proof inputs are immutable audit data.
- Every candidate state transition is append-audited.
- No automated repair occurs during unavailable/stale venue truth, duplicate
  ownership, or a queue/command claim failure.
- A repair does not delete data. If a completed repair must be investigated,
  audit data and the resulting verified reconciliation record provide the
  recovery trail; an inverse rebind requires a new proof-backed operator action,
  never a generic undo.
- Before implementation, inventory every reader/writer of `live_trades.nt_position_id`
  (close/reduce routing, cache reconciliation, PG healing, projections, reports,
  and historical matching). The implementation may proceed only after each
  consumer is classified as compatible with a rebind or receives a targeted
  change and regression test.

## Verification Strategy

- Unit tests for fingerprint stability, strict eligibility, and rejection of
  every missing/ambiguous proof condition.
- Database tests for upsert idempotency, lock/revision races, atomic rebind,
  history retention, command claim semantics, and crash/restart recovery in
  `repairing` and `pending_verification` states.
- Bridge tests for auto-repair, unresolved queue creation, manual revalidation,
  and verification failure.
- Manager API tests for authentication, CSRF, pagination, expected revision,
  and audit writes.
- UI tests for front-page counts/deep links, Health table filters, evidence
  panel, confirmation gate, and resolution rendering.
- Regression fixtures for the S8-style generic-cache-ID versus
  strategy-owned-journal-ID mismatch plus at least one non-S8 strategy fixture.
- A compatibility matrix and targeted regression tests for every discovered
  `nt_position_id` consumer before the rebind writer is enabled.
- A pre-deployment dry run against a read-only candidate report; no live repair
  is enabled until the operator reviews the candidate output.
