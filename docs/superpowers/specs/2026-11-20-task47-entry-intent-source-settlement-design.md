# Task 4.7 Entry-Intent and Source-Settlement Repair Design

**Status:** Approved architecture; written specification pending independent review

**Date:** 2026-11-20

**NT development head:** `4071c1b4c214b02ac28016713f69655063b1251d`

**Strategies development head:** `0aa85dae7a3764c57eda2b80b9249b105c8dabec`

**Deployed observation head:** `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6`

## Purpose

Repair two defects found during the Binance demo Task 4.7 `shadow` / `observe`
rollout without changing whether or how much a strategy trades:

1. an `observe` entry does not persist immutable `ENTRY_INTENT` when fixed-capital
   enforcement authority is unavailable; and
2. the Futures coordinator can compare a newly changed signed wallet with a
   journal whose corresponding signed Binance income row is not visible yet,
   temporarily classifying source publication lag as `BROKEN`.

The repair is forward-only. It does not synthesize missing historical intent,
reassign existing `HOUSE/UNATTRIBUTED` economics, infer funding from a balance
change, or alter the current demo runtime while the existing observation
continues.

## Evidence and root causes

### Missing observational intent

The deployed observation has durable fills but no entry intents after the reset.
At the 2026-11-20 06:00 UTC check, `order_events` contained 21 `FILLED` rows and
zero `ENTRY_INTENT` rows for the active reset interval. Consequently signed
commission, realized PnL, and funding events remained correctly but
undesirably posted to `HOUSE/UNATTRIBUTED`.

The failure is in the shared Strategies seam, not in six independent strategy
implementations:

- each active strategy calls `prepare_fixed_capital_entry(...)` when
  `CAPITAL_RESERVATION_MODE` is `observe` or `enforce`;
- `prepare_fixed_capital_entry(...)` calls `read_fixed_capital_authority(...)`
  before recording intent;
- shadow reconciliation deliberately exposes no entry-authorizing authority;
  and
- the `authority is None` observe branch returns the original quantity before
  `record_strategy_entry_intent(...)` is called.

`record_shadow_entry_intent(...)` already proves that authority-free immutable
intent is supported, but the six strategies call that function only on the
reservation-`off` path. Revision 016 and `NautilusUIClient` already accept a
fully absent authority tuple; no database relaxation is required for this
repair.

### Source-publication race

The Futures coordinator persists the signed account snapshot, queries
`/fapi/v1/income`, advances the overlapping income watermark, rebuilds the
journal, and immediately reconciles the snapshot. Binance demo can publish the
wallet effect before the corresponding income row is returned.

This produced two independently observed sequences:

- 23 transient `BROKEN` runs during delayed initial funding ingestion, followed
  by exact recovery at `2026-11-20T00:02:07.782788Z`; and
- four transient `BROKEN` runs for a `-0.00197894` funding fee at 04:00 UTC plus
  one transient `BROKEN` run for a `-0.020022` REDUSDT commission at 04:45 UTC,
  followed by exact recovery at `2026-11-20T04:45:08.336899Z`.

No money was lost. After signed income became visible, expected and observed
wallets tied exactly. The defect is classification and gate stability: a bounded
upstream publication delay is recorded as an immediate ledger break.

## Non-negotiable boundaries

- `off` remains an exact no-op.
- `observe` may append evidence but never resize, reserve, claim, block, or
  change an order submission.
- `enforce` remains fail-closed and requires fresh exact authority before any
  reservation or order route is authorized.
- Exact `Decimal` values and the submitted client order ID remain the only
  acceptable intent identity/economics.
- Signed Binance account and income evidence remain canonical. Balance changes
  never create inferred commission, realized PnL, funding, or transfer events.
- Any source-settlement wait disables entry authorization and authoritative
  display.
- The settlement deadline is fixed at 180 seconds from the first unresolved
  signed mismatch. Repeated observations cannot extend it.
- Existing `HOUSE/UNATTRIBUTED` history is not rewritten. Attribution begins
  only for entries whose immutable intent is recorded after a reviewed repair
  deployment.
- The six fixed allocations remain exactly 400 USDT. Futures remains bounded by
  3x / 1200 USDT gross per strategy; S11 remains unleveraged Spot. The default
  5000 USDC remains HOUSE unless the user explicitly selects a USDC market.
- This specification authorizes offline development and verification only. It
  does not authorize migration, image replacement, restart, mode change,
  order action, or enforcement.

## Considered approaches

### Selected: shared intent seam plus durable protected settlement window

Record observational intent through one shared helper, and add a revision-019
database state machine that classifies a new exact wallet mismatch as
fail-closed `STALE` for at most 180 seconds. Signed income must make the journal
tie exactly; otherwise the window expires to `BROKEN`.

This keeps strategy behavior uniform, survives coordinator restart, provides a
durable audit trail, and does not weaken enforcement.

### Rejected: patch all six strategies and reuse existing reconciliation rows

Each strategy could call `record_shadow_entry_intent(...)` after an observe
authority failure, and the coordinator could infer a pending interval from
recent `STALE` runs. This duplicates safety logic across strategies and makes
the first-seen deadline ambiguous after restart or overlapping mismatches.

### Rejected: authorize shadow, retry synchronously, or infer income

Making shadow reconciliation entry-authorizing conflates observation with
enforcement. Blocking the coordinator in an aggressive retry loop delays fresh
snapshots and risks rate-limit cascades. Inferring the missing event from the
wallet difference creates unsupported financial history. None is acceptable.

## Architecture

### 1. Shared observational `ENTRY_INTENT`

Add one private helper in
`Nautilus_Strategies/strategies/shared/strategy_capital.py` that normalizes and
persists the existing intent payload. Its input includes the exact request and
client-order identity, instrument, side, position side, desired capital,
quantity, notional, leverage/margin evidence, policy hash, price evidence, and
an optional `FixedCapitalAuthority`.

Both public entry paths use this helper:

- `record_shadow_entry_intent(...)` continues to compare legacy and frozen
  capital, then records an authority-free intent; and
- `prepare_fixed_capital_entry(...)` validates exact entry identity before
  authority handling. In `observe`, it records intent even when authority is
  absent or blocked. When authority is present it records the same intent with
  authority evidence and continues the existing observation-only reservation
  evaluation. In `enforce`, missing or invalid authority still denies the route.

An observe write failure is diagnostic. It returns the original quantity,
performs no reservation write, and does not prevent the strategy's existing
submission. The helper contains its own failure and cannot cause a strategy to
generate a replacement client order ID after evidence was written.

No strategy-specific production file should require a behavioral patch. The
existing six paths remain callers of the shared seam, and their regression tests
prove that the submitted client order ID is the recorded ID.

### 2. Revision-019 durable source-settlement state

Create `public.accounting_source_settlement_windows` with one open window per
pool and epoch. It is control evidence, not a second ledger. The protected row
contains:

- immutable identity: window ID, pool ID, epoch ID, first snapshot ID,
  first-seen time, and deadline;
- first evidence: expected wallet, observed wallet, difference, and income
  coverage watermark;
- latest evidence: snapshot ID, expected wallet, observed wallet, difference,
  income coverage watermark, and last-seen time; and
- lifecycle: `PENDING`, `RESOLVED`, or `EXPIRED`, resolution time, and the
  reconciliation run that resolved or expired it.

A partial unique index permits at most one `PENDING` row for a pool/epoch.
Foreign keys bind every snapshot and reconciliation identity. Exact numeric and
time constraints reject malformed, non-finite, future, regressing, or
cross-epoch evidence. Direct table DML is denied to runtime roles.

Add one `SECURITY DEFINER` reconciliation function with a fixed search path and
the existing pool/epoch advisory and row-lock order. It validates the same exact
snapshot evidence as `record_account_reconciliation_run(...)`, then performs one
atomic decision:

1. **Exact tie:** append `HEALTHY`, resolve any open window, and permit entry
   authorization only when the existing ledger/epoch conditions also allow it.
2. **First mismatch:** create a `PENDING` window with
   `deadline_at = first_seen_at + 180 seconds`, append `STALE`, and disable entry
   authorization.
3. **Repeated mismatch before deadline:** update only latest evidence, append
   `STALE`, preserve the original deadline, and keep authorization disabled.
4. **Evidence regression or deadline expiry:** mark the window `EXPIRED`, append
   `BROKEN`, and keep authorization disabled.

Expected and observed amounts may change as independently signed evidence
arrives, but the source/snapshot watermarks must be monotonic and the original
deadline never moves. Only an exact tie resolves the window. A new mismatch
after resolution creates a new window.

Revision 019 owns this new table/function only. Revisions 014, 015, and 016
remain byte- and object-hash immutable. Downgrade refuses while settlement
evidence exists rather than silently deleting audit state.

### 3. Coordinator integration

`ObservationCoordinator.run_once()` retains its current ordering and overlap
fetch. It passes the persisted income coverage watermark and the exact signed
snapshot to the new protected reconciliation function. The database returns the
effective status, window identity, first-seen time, and deadline.

The coordinator then publishes and marks the pool consistently:

- `HEALTHY` -> existing eligible behavior;
- pending `STALE` -> pool state `STALE`, reason
  `income settlement pending`, no authoritative strategy display or entry
  authorization; and
- `BROKEN` -> existing ledger reconciliation difference behavior.

The normal five-second cadence performs the next overlapping income read. There
is no second poller, background retry worker, inferred event, or synchronous
sleep. Restart resumes the same database window and deadline.

### 4. Observation-gate semantics

A `PENDING` window that resolves exactly within 180 seconds is recorded as
bounded source lag. It does not by itself count as ledger corruption, but it is
visible in evidence and keeps trading authority disabled while open.

Any `EXPIRED`/`BROKEN` window, non-monotonic evidence, unexplained order or
position, or unresolved `HOUSE/UNATTRIBUTED` ownership remains a gate failure.
The current deployed observation is diagnostic only because the two defects are
present. After a reviewed repair deployment, the 24-hour-plus-funding acceptance
interval restarts from fresh evidence; the current interval cannot authorize an
enforce canary.

## Data flow

### Entry path

1. A strategy computes its existing order and exact evidence.
2. The shared seam normalizes the actual client order ID and exact Decimal
   fields.
3. In observe, it appends immutable `ENTRY_INTENT` with optional authority.
4. If fresh authority exists, observe may evaluate the existing reservation
   contract but must return the original quantity.
5. The strategy submits its original order through its unchanged path.
6. Later exact fills, commissions, realized PnL, and funding can correlate to
   that immutable intent and append zero-net reclassification postings.

### Reconciliation path

1. The coordinator persists a fresh signed account snapshot.
2. It fetches and persists the normal overlapping signed income window.
3. It rebuilds the journal from durable signed events.
4. The protected database function compares expected and observed wallet state
   and advances the settlement state machine atomically.
5. The coordinator exposes `HEALTHY`, pending `STALE`, or `BROKEN`; it never
   manufactures the absent economic event.

## Error handling and safety properties

- Missing/malformed observe intent evidence logs a diagnostic and preserves the
  original order path; no partial reservation is allowed.
- Missing/malformed enforce evidence denies the route before submit.
- Intent replay with the same identity must be byte/economically identical;
  conflicting replay remains rejected by the existing database contract.
- A pending mismatch is fail-closed from its first cycle. `STALE` does not mean
  usable capital.
- Database time owns the 180-second deadline. App restarts and clock drift
  cannot extend it.
- Settlement-window transitions and reconciliation insertion share one
  transaction and lock order, preventing two coordinators from opening or
  resolving competing windows.
- Source coverage or snapshot time regression expires the window to `BROKEN`.
- The coordinator continues to fail closed when account or income observation
  is unavailable; source unavailability is not a settlement window.
- Spot opening-cost-basis behavior is unchanged and remains ineligible.

## Verification design

### Strategies RED/GREEN tests

- Observe with no authority records exactly one authority-free intent and no
  reservation, claim, or lease; submitted quantity and client order ID are
  unchanged.
- Observe with blocked/stale/malformed authority records the same authority-free
  intent where entry identity/economics remain valid.
- Observe intent persistence failure performs no reservation and does not block
  or resize submission.
- Observe with fresh authority retains the existing authority-bound intent and
  evaluation behavior.
- Enforce with missing/invalid authority remains denied before reservation or
  submit.
- The six strategy entry-path regression matrix proves the actual submitted
  client order ID equals the recorded intent ID.

### NT RED/GREEN tests

- First exact wallet mismatch creates one pending window and records `STALE`.
- Repeated cycles cannot extend the deadline.
- Signed income arriving before the deadline produces an exact tie, resolves the
  window, and records `HEALTHY`.
- No income by 180 seconds expires the window and records `BROKEN`.
- Coordinator restart resumes the same first-seen time and deadline.
- Regressing/cross-epoch snapshot or income coverage is rejected and cannot
  authorize entry.
- Concurrent coordinators cannot create duplicate windows or race a
  resolve/expire transition.
- Sanitized funding and commission publication-delay sequences reproduce the
  observed incidents without any inferred economics.
- Role/catalog tests prove runtime roles have only the named function capability
  and no direct settlement-table DML.
- Revision-019 upgrade/downgrade and immutable revision-014/015/016 hashes are
  verified.

### Full offline boundary

Run the affected Strategies unit and six-path suites, coordinator/repository and
disposable-PostgreSQL suites, the full accounting suite, Task 4.7 release
contracts/manifests, Ruff, syntax/pycompile, diff checks, and exact cross-repo
head checks. Build only after a final reviewed clean source head. No deployment
or mode change is part of this implementation cycle.

## Acceptance criteria

1. A new observe-mode entry always attempts one immutable intent before submit,
   even with no enforcement authority, while order behavior remains unchanged.
2. New provable fill/fee/realized/funding economics reclassify from the existing
   pool event only when exact intent/venue identity supports ownership.
3. A new signed-wallet mismatch is immediately fail-closed as `STALE`, not
   `HEALTHY`, and cannot remain pending longer than 180 seconds.
4. Exact later signed income resolves the same durable window to `HEALTHY` with
   zero difference; missing or contradictory evidence becomes `BROKEN`.
5. No historical event is invented or rewritten.
6. Existing capital, leverage, Spot, USDC/HOUSE, and enforcement boundaries are
   unchanged.
7. Runtime remains on the currently reviewed images and modes until a separate
   reviewed deployment decision.
