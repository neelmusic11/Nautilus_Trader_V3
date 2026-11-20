# Task 4.7 Entry-Intent and Source-Settlement Repair Design

**Status:** Approved architecture; independent-review corrections pending re-review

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

The common failure begins in the shared Strategies seam, but exact order/intent
identity also depends on six strategy-specific entry adapters:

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
repair. The six callers are not uniform, however: some read risk evidence before
creating the client order ID, and S4/S5 can evaluate one fixed-capital quantity
while observe mode submits the legacy quantity. The repair therefore includes
narrow caller changes so the evidence is always the order actually submitted.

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

### Selected: shared intent seam, six narrow adapters, and protected settlement

Record observational intent through one shared helper plus narrow changes in the
six entry adapters, and add a revision-019 database state machine that classifies
a new exact wallet mismatch as fail-closed `STALE` for at most 180 seconds.
Signed income must make the server-validated journal tie exactly; otherwise the
window expires to `BROKEN`.

This keeps strategy behavior uniform, survives coordinator restart, provides a
durable audit trail, and does not weaken enforcement.

### Rejected: six independent intent implementations and inferred windows

Each strategy could independently implement intent persistence after an observe
authority failure, and the coordinator could infer a pending interval from
recent `STALE` runs. This duplicates the payload and safety rules and makes the
first-seen deadline ambiguous after restart or overlapping mismatches. Narrow
caller adapters are still required to establish one order identity and the
actual submitted economics; the shared helper remains the sole persistence
implementation.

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

Make targeted, submission-neutral changes in exactly these six entry adapters:

- `strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py`;
- `strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py`;
- `strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py`;
- `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py`;
- `strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py`; and
- `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py`.

Each adapter creates one client order ID before any observe-only evidence read
that can fail and retains that ID through intent and submit. It computes the
quantity that will actually be submitted before calling the shared seam:
observe records the unchanged legacy submission quantity/notional, while
enforce records the exact authorized quantity/notional. Authority-derived
observe calculations remain diagnostics and may not replace the submitted
economics in the intent. Failure scopes are narrowed so neither a pre-seam nor
post-seam evidence error can create a replacement ID or a second order.

### 2. Revision-019 durable source-settlement state

Create `public.accounting_source_settlement_windows` with one open window per
pool and epoch. It is control evidence, not a second ledger. The protected row
contains:

- immutable identity: window ID, pool ID, epoch ID, first snapshot ID,
  first-seen time, and deadline;
- first evidence: expected wallet, observed wallet, difference, and income
  coverage watermark, signed unrealized PnL, expected margin, observed total
  margin, margin difference, signed snapshot payload hash, and server journal
  state token;
- latest evidence: snapshot ID, expected wallet, observed wallet, difference,
  income coverage watermark, the same margin/payload/token fields, and last-seen
  time; and
- lifecycle: `PENDING`, `RESOLVED`, or `EXPIRED`, resolution time, the
  reconciliation run that resolved or expired it, and a constrained terminal
  block reason for `EXPIRED` evidence.

A partial unique index permits at most one `PENDING` row for a pool/epoch.
Foreign keys bind every snapshot and reconciliation identity. Exact numeric and
time constraints reject malformed, non-finite, future, regressing, or
cross-epoch evidence. A source-lag `PENDING`/`RESOLVED` row must retain
`deadline_at = first_seen_at + interval '180 seconds'`; the only zero-duration
deadline is an already-closed `EXPIRED` row with the constrained immediate-
contradiction reason. Direct table DML is denied to runtime roles.

Revision 019 removes the generic runtime reconciliation capability and replaces
it with explicit Spot and Futures APIs. On upgrade it renames the existing
ten-argument function to
`public._record_account_reconciliation_run_019_legacy_inner(...)`, revokes
`EXECUTE` from `PUBLIC`, `accounting_ingest`, `accounting_coordinator`,
`accounting_manager`, and `strategy_user`, and exposes:

- `public.record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,
  numeric,timestamptz,text,text,boolean) RETURNS uuid`; this validates
  `pool_kind='SPOT'`, delegates to the private legacy inner function, and is the
  only reconciliation function granted to `accounting_ingest` for Spot; and
- `public.record_futures_account_reconciliation_with_settlement(uuid,text,text,
  bigint,numeric,timestamptz,timestamptz,boolean) RETURNS TABLE
  (reconciliation_run_id uuid,effective_status text,settlement_window_id uuid,
  first_seen_at timestamptz,deadline_at timestamptz,effective_expired boolean,
  block_reason text,entry_authorization_enabled boolean,expected_amount numeric,
  observed_amount numeric,difference numeric,expected_margin numeric,
  observed_margin numeric,margin_difference numeric,evidence_watermark text)`;
  its arguments are epoch,
  currency, asset, signed snapshot ID, caller projection assertion,
  snapshot-fresh time, exact income-covered-through assertion, and requested
  authorization. It is the only Futures reconciliation function granted to
  `accounting_ingest`.

The Futures function is `SECURITY DEFINER` with a fixed search path and the
existing pool/epoch advisory and row-lock order. Under that lock it:

1. locks and validates the exact revision-018 watermark row keyed by
   `(pool_id,epoch_id,'binance_fapi_v1_income')`, requiring its
   `cursor_event_time` to equal the caller assertion;
2. validates and locks the exact signed snapshot;
3. computes the authoritative expected wallet itself from the locked epoch
   baseline and current immutable journal/correction topology using an internal
   revision-019 helper unavailable to runtime roles;
4. requires the caller projection assertion to equal that server-computed
   value, so a direct caller cannot select a convenient expected wallet; and
5. reads `wallet_balance`, `total_unrealized_profit`, and
   `total_margin_balance` from that same locked snapshot, requires the signed
   account identity `total_margin_balance = wallet_balance +
   total_unrealized_profit`, and independently computes
   `expected_margin = expected_wallet + total_unrealized_profit`; and
6. derives status and authorization internally before performing one atomic
   decision:

1. **Exact wallet and margin tie:** append `HEALTHY`, resolve any open window,
   and permit entry authorization only when the existing ledger/epoch
   conditions also allow it.
2. **Coherent wallet-source lag:** only when the signed snapshot identity is
   internally exact and wallet difference equals margin difference, create or
   update a `PENDING` window. The first occurrence sets
   `deadline_at = first_seen_at + 180 seconds`, append `STALE`, and disable entry
   authorization.
3. **Repeated coherent mismatch before deadline:** update only latest evidence, append
   `STALE`, preserve the original deadline, and keep authorization disabled.
4. **Margin contradiction:** a wallet tie with nonzero margin difference, a
   violated signed account identity, or unequal wallet/margin deltas is
   immediate `BROKEN`. If a `PENDING` window exists, the same transaction writes
   its latest signed margin/snapshot/journal evidence, changes it to `EXPIRED`,
   sets terminal reason `signed margin evidence contradicts wallet state`, and
   links the new `BROKEN` run, leaving no open window. A first-cycle
   contradiction creates one already-closed `EXPIRED` audit row with
   first/resolution time and deadline all set to database now, the same
   reason/evidence, and the same linked `BROKEN` run. Contradiction never opens
   or extends `PENDING`.
5. **Evidence regression or deadline expiry:** mark the window `EXPIRED`, append
   `BROKEN`, and keep authorization disabled.

Every revision-019 reconciliation row uses a server-owned
`evidence_watermark`: the exact locked snapshot `raw_payload_hash`. The separate
server journal-state token is stored only in the settlement evidence. This
preserves the existing symbol-risk contract that requires reconciliation
watermark equality with its locked snapshot. Expiry materialization re-locks the
window's latest snapshot and reuses its exact `raw_payload_hash`, `fetched_at`,
authoritative amounts, and server-computed expected values; the inserted run is
`BROKEN` with authorization false and does not pretend to be newer venue
evidence.

Expected and observed amounts may change as independently signed evidence
arrives, but the source/snapshot watermarks must be monotonic and the original
deadline never moves. Only an exact tie resolves the window. A new mismatch
after resolution creates a new window. Journal append/reclassification writers
already share the pool/epoch advisory lock. Revision 019 also removes direct
runtime watermark mutation. It revokes `INSERT`, `UPDATE`, and `DELETE` on
`public.accounting_ingestion_watermarks` from `accounting_ingest` (retaining the
existing `SELECT`) and adds the fixed-search-path protected writer
`public.advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,
timestamptz,text) RETURNS TABLE (cursor_event_time timestamptz,
cursor_venue_identity text,overlap_boundary timestamptz,last_successful_fetch
timestamptz,coordinator_revision text)`. Its arguments are pool, epoch, source
endpoint, cursor time, overlap boundary, and coordinator revision; successful-
fetch time is server-owned `clock_timestamp()` captured after the advisory lock.
Only `accounting_ingest` gets `EXECUTE`.

Before any row mutation the writer validates all of the following and raises on
failure, leaving no insert/update residue:

- the pool and non-closed epoch exist and have the exact pool/epoch association;
- `FUTURES` accepts only `binance_fapi_v1_income`; `SPOT` accepts only the
  existing `binance_spot:trades:<canonical-symbol>`,
  `binance_spot:deposits`, `binance_spot:withdrawals`, and
  `binance_spot:transfers:MAIN_UMFUTURE` or
  `binance_spot:transfers:UMFUTURE_MAIN` domains, with the trade symbol present
  in the epoch's signed registry;
- cursor and overlap times are non-null, finite, and obey
  `epoch.cutoff_at <= overlap_boundary <= cursor_event_time <= server_now + 1s`;
- coordinator revision is trimmed, nonblank, and no longer than 128 characters;
  and
- against an existing row, cursor time and overlap boundary are each
  non-regressing. A stale call is rejected rather than silently retained with
  `GREATEST`.

After validation it acquires the pool/epoch advisory lock **before** selecting or
upserting the watermark row, revalidates the locked row/current epoch, and writes
`last_successful_fetch=server_now`. Cursor identity preserves existing semantics:
for Futures it is the greatest durable `binance_fapi_v1_income` event by
`(event_time,venue_identity)` whose `event_time <= cursor_event_time`, falling
back to the existing identity when the covered window contains no event; for
every Spot endpoint it remains SQL `NULL` on insert and update. No Spot event
identity is inferred across endpoint/time boundaries.

All Futures and Spot repository watermark writes, including
`persist_income_batch(...)`, `persist_spot_batch(...)`, and
`advance_spot_watermarks(...)`, call this writer instead of direct `ON CONFLICT`
DML. A row trigger may remain defense-in-depth for owner-only/manual mutations,
but no runtime lock-order claim depends on it. Reconciliation and watermark
writers therefore both order advisory lock before watermark row lock, so no
journal, reclassification, or watermark writer can commit between the server
recomputation and transition. Downgrade drops the writer and restores the exact
pre-019 `accounting_ingest` table grants after the revision-019 callers are
rolled back. Differential tests require the SQL expected-wallet helper and the
Python canonical projection to agree for baseline, income, correction, and
reclassification cases.

The remaining named APIs are exact:

- `public.materialize_futures_source_settlement_expiry(uuid,uuid) RETURNS TABLE
  (reconciliation_run_id uuid,effective_status text,settlement_window_id uuid,
  deadline_at timestamptz,block_reason text)` is granted only to
  `accounting_ingest`; and
- `public._effective_futures_source_settlement_state_019(uuid,uuid) RETURNS
  TABLE (effective_status text,settlement_window_id uuid,first_seen_at
  timestamptz,deadline_at timestamptz,effective_expired boolean,block_reason
  text)` is private to `accounting_owner`.

The effective helper has an explicit no-window precedence contract:

1. an open `PENDING` row is `STALE` before its deadline and effective `EXPIRED`
   at/after the deadline;
2. with no open row, the latest reconciliation run controls: `HEALTHY` remains
   healthy, `BROKEN` remains broken, and an unexpected orphan `STALE` remains
   fail-closed;
3. an initial exact tie therefore returns `HEALTHY` even though no settlement
   window has ever existed;
4. with neither a window nor reconciliation run, it returns
   `RECONSTRUCTING`, authorization false, and `reconciliation evidence missing`;
   and
5. closed `RESOLVED`/`EXPIRED` history remains audit evidence but does not
   override a later protected reconciliation run.

Revision 019 replaces exactly three existing reader definitions so they expose
the effective status/reason while retaining their current signatures, owners,
and ACLs:

- `public.read_accounting_pool_reconciliation(uuid) RETURNS jsonb`;
- `public.read_capital_reservation_health(uuid) RETURNS jsonb`; and
- `public.read_strategy_capital_snapshot(text,text) RETURNS TABLE(...)` with the
  exact existing 21-column return type.

All mutating reservation/lease authority functions, including
`_strategy_reservation_eligibility(text,text,numeric)`, keep their existing
definitions: they already require the latest run to be entry-authorizing
`HEALTHY`, so the initial `STALE` run denies authority immediately and a
physically unmaterialized overdue window remains fail-closed. The legacy bypass
is revoked, so no later `HEALTHY` can appear without resolving through the
protected Futures function. `read_accounting_manager_health()` also retains its
revision-018 definition and reports the already fail-closed pool eligibility;
the detailed effective reason comes from the three named projections.

Revision 019 owns the new table, private expected-wallet helper, private legacy
inner function name, Spot wrapper, Futures state-machine function, effective
state reader, expiry materializer, protected watermark writer/grants, and the
three named reader replacements. Revisions 014, 015, and 016 remain byte- and object-hash
immutable. The migration embeds frozen copies of each reader's exact pre-019
function definition, owner, and ACL. Downgrade refuses while settlement evidence
exists; otherwise it first restores those three definitions/owners/ACLs and
removes their dependency on the effective-state helper, then drops the
revision-019 APIs/table/helpers/writer, renames the private legacy inner function
back to `record_account_reconciliation_run(...)`, restores the exact pre-019
`accounting_ingest` grant, and leaves Spot/Futures behavior at the pre-upgrade
contract.

### 3. Coordinator integration

The repository splits its public methods into
`record_spot_reconciliation(...) -> uuid` and
`record_futures_reconciliation_with_settlement(...) -> FuturesSettlementResult`;
the latter includes the reconciliation-run ID required by
`record_daily_baseline(...)`. The generic `record_reconciliation(...)` method is
removed so Futures cannot accidentally call the Spot/legacy path.

`ObservationCoordinator.run_once()` retains its normal account/income overlap
fetch. It passes the exact signed snapshot, current caller projection assertion,
and exact persisted income coverage time to the Futures function. The database
re-reads the locked revision-018 watermark and journal, then returns the run ID,
effective status, window identity, first-seen time, deadline, authoritative
amounts, and authorization decision. Spot uses the Spot-only wrapper and its
current behavior remains unchanged.

The coordinator then publishes and marks the pool consistently. Futures
authoritative display is allowed only when the effective settlement status is
`HEALTHY` **and** existing attribution readiness is authoritative:

- `HEALTHY` plus attribution-ready -> existing eligible/display behavior;
- pending `STALE` -> pool state `STALE`, reason
  `income settlement pending`, no authoritative strategy display or entry
  authorization; and
- effective `EXPIRED`/`BROKEN` -> existing ledger reconciliation difference or
  `source settlement deadline expired`, no authoritative display or entry
  authorization.

When settlement is healthy but attribution is incomplete, the existing
attribution block reason remains authoritative. Settlement pending/expired has
precedence, and the component-state projection plus capital-summary/manager
consumers must render strategy money as unavailable rather than falling back.

The normal five-second cadence performs the next overlapping income read. There
is no second poller, background retry worker, inferred event, or synchronous
sleep. Restart resumes the same database window and deadline.

Database time owns effective expiry. The effective-state reader returns
`EXPIRED` whenever a stored `PENDING` row has `clock_timestamp() >= deadline_at`,
even if no writer has materialized the transition. The three named health/API
projections and coordinator display use this effective state. Existing mutating
authority functions remain fail-closed on the latest `STALE` reconciliation, so
they deny use without acquiring a dependency on the revision-019 helper. At the
start of every Futures cycle, after resolving the pool/epoch but before any
external account or income request, the coordinator calls the protected expiry
materializer. It expires an overdue existing window, appends the corresponding
`BROKEN` run from the window's last locked evidence, and marks the pool
ineligible without creating a new window. This path runs even when the
subsequent account or income read is unavailable. After total
coordinator/database inactivity the stored row may physically remain `PENDING`,
but its effective DB-clock state is `EXPIRED`; effective-aware readers report
expiry, every authority path remains denied by `STALE`, and the next coordinator
cycle materializes it before external I/O.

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

1. A strategy creates one client order ID and computes the quantity/notional it
   will actually submit before any observe-only evidence call that can fail.
2. The shared seam normalizes that actual client order ID and exact Decimal
   fields.
3. In observe, it appends immutable `ENTRY_INTENT` with optional authority and
   the unchanged legacy submission economics.
4. If fresh authority exists, observe may evaluate the reservation contract for
   diagnostics but must neither record nor return a different submission.
5. The strategy submits the same ID, quantity, and notional through its existing
   route; evidence failure cannot create a replacement ID.
6. Later exact fills, commissions, realized PnL, and funding can correlate to
   that immutable intent and append zero-net reclassification postings.

### Reconciliation path

1. The coordinator materializes DB-clock expiry for an existing overdue window
   before external I/O.
2. It persists a fresh signed account snapshot.
3. It fetches and persists the normal overlapping signed income window and exact
   revision-018 watermark.
4. It rebuilds its projection as a caller assertion.
5. The Futures database function acquires the pool/epoch lock, re-reads the exact
   watermark and journal, computes the authoritative expected wallet/margin,
   validates the caller assertion and signed wallet/unrealized/margin identity,
   and advances reconciliation/settlement atomically.
6. The coordinator exposes `HEALTHY`, pending `STALE`, or effective
   `EXPIRED`/`BROKEN`; it never manufactures the absent economic event.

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
- Settlement-window transitions, server-side expected-wallet calculation,
  exact watermark validation, and reconciliation insertion share one
  transaction and lock order, preventing journal/watermark writers or two
  coordinators from racing the decision.
- Source coverage or snapshot time regression expires the window to `BROKEN`.
- The coordinator materializes overdue settlement before account/income I/O and
  continues to fail closed when either source is unavailable. Unavailability
  does not open or extend a settlement window.
- Spot opening-cost-basis behavior is unchanged and remains ineligible.

## Verification design

### Strategies RED/GREEN tests

- Observe with no authority records exactly one authority-free intent and no
  reservation, claim, or lease; recorded client order ID, quantity, and notional
  equal the actual submitted order.
- Observe with blocked/stale/malformed authority records the same authority-free
  intent where entry identity/economics remain valid.
- Observe intent persistence failure performs no reservation and does not block
  or resize submission.
- Observe with fresh authority retains the existing authority-bound intent and
  evaluation behavior.
- Enforce with missing/invalid authority remains denied before reservation or
  submit.
- The six strategy entry-path regression matrix proves the actual submitted
  client order ID, quantity, and notional equal the recorded intent across
  failures before the shared seam, inside intent persistence, and after the seam;
  no case creates a replacement ID or duplicate order.

### NT RED/GREEN tests

- First exact wallet mismatch creates one pending window and records `STALE`.
- Repeated cycles cannot extend the deadline.
- Signed income arriving before the deadline produces an exact tie, resolves the
  window, and records `HEALTHY`.
- No income by 180 seconds expires the window and records `BROKEN`.
- Coordinator restart resumes the same first-seen time and deadline.
- Account outage, income outage, no-new-snapshot cycles, full coordinator stop,
  and restart after deadline all expose effective `EXPIRED`, deny every
  authority/display reader, and materialize one `BROKEN` transition without
  opening a new window.
- Regressing/cross-epoch snapshot or income coverage is rejected and cannot
  authorize entry.
- A forged caller expected amount is rejected against the server-computed
  wallet; the exact income assertion must equal the locked revision-018
  `(pool,epoch,'binance_fapi_v1_income')` watermark.
- A wallet tie with contradictory signed total margin, a violated
  `margin = wallet + unrealized` identity, or inconsistent wallet/margin deltas
  is immediately `BROKEN`. A coherent equal-delta lag becomes `PENDING`, and
  aligned signed income resolves both wallet and margin to exact zero.
- A coherent mismatch followed before deadline by contradictory signed margin
  atomically changes the existing window from `PENDING` to `EXPIRED`, links the
  `BROKEN` run, leaves no open window, and makes all three projections plus the
  consumer/API return the exact contradiction reason. First-cycle contradiction
  produces the same closed audit evidence without a transient pending state.
- Journal append, attribution reclassification, and income-watermark updates are
  tested against reconciliation in both lock orders: the later operation waits,
  then the decision uses the newest committed durable state.
- Existing-row watermark `UPDATE` is barrier-tested against reconciliation in
  both commit orders with no deadlock; direct runtime `INSERT`/`UPDATE`/`DELETE`
  is rejected, and both Futures and Spot repository paths preserve their
  previous monotonic watermark results through the protected writer.
- Direct protected-writer tests reject NULL/infinite/future/before-cutoff times,
  overlap-after-cursor, blank/oversized revision, cursor/overlap regression,
  cross-pool epoch, and pool-kind/endpoint mismatch with byte-for-byte unchanged
  watermark state. Futures identity is bounded to the latest durable income row
  at/before the cursor; Spot identity remains NULL for every approved endpoint.
- Concurrent coordinators cannot create duplicate windows or race a
  resolve/expire transition.
- Sanitized funding and commission publication-delay sequences reproduce the
  observed incidents without any inferred economics.
- Role/catalog tests prove runtime roles have only the named function capability
  and no direct settlement-table DML: direct legacy/private Futures invocation
  is rejected, while the Spot wrapper preserves existing behavior and returns
  the reconciliation-run ID.
- Reconciliation and expiry rows store the locked snapshot `raw_payload_hash` as
  `evidence_watermark`; a disposable-PostgreSQL test acquires a symbol-risk lease
  after healthy settlement and proves expiry materialization remains fail-closed
  without violating the reconciliation shape.
- Cold-start exact tie with no settlement row returns effective `HEALTHY` and
  preserves all existing authority/read projections; no-window/no-run returns
  `RECONSTRUCTING`. Resolved and expired history precedence is tested.
- Upgrade/downgrade tests compare `pg_get_functiondef`, owner, ACL, and dependency
  parity for all three replaced readers before upgrade and after downgrade.
- Coordinator publish and consumer/API tests prove settlement pending or broken
  overrides attribution readiness, disables authoritative display, supplies the
  exact block reason, and renders money unavailable without fallback.
- Revision-019 upgrade/downgrade and immutable revision-014/015/016 hashes are
  verified.

### Full offline boundary

Run the affected Strategies unit and six-path suites, coordinator/repository and
disposable-PostgreSQL suites, the full accounting suite, Task 4.7 release
contracts/manifests, Ruff, syntax/pycompile, diff checks, and exact cross-repo
head checks. Build only after a final reviewed clean source head. No deployment
or mode change is part of this implementation cycle.

Because the repair changes Portfolio/Account-visible authority, the canonical
Playwright lane follows the mandatory auto-screenshot protocol in
`tests/ui/accounting_strategy_wallets_manager.spec.js`. From a clean Task4.7
screenshot root it retains gap-free before/after click chains under:

- `tmp/screenshots/AccountingStrategyWallets/task47_pending_settlement_masks_money/`;
- `tmp/screenshots/AccountingStrategyWallets/task47_expired_settlement_masks_money/`;
- `tmp/screenshots/AccountingStrategyWallets/task47_broken_margin_masks_money/`;
  and
- `tmp/screenshots/AccountingStrategyWallets/task47_healthy_attribution_incomplete_masks_money/`.

Each flow clicks Portfolio and Account with a frame immediately before and after
each click, asserts the exact settlement/attribution reason, and proves every
dependent strategy-money value is an em dash with no legacy/runner/YAML fallback.
Any Playwright failure captures the next gap-free
`NNN_error_<sanitized_reason>.png` before surfacing. Verification records the
flow/PNG inventory, zero unexpected error frames (or explicitly named expected
error frames), and visual inspection hashes for the decisive Portfolio and
Account frames.

## Acceptance criteria

1. A new observe-mode entry always attempts one immutable intent before submit,
   even with no enforcement authority, and the recorded ID/quantity/notional are
   exactly the submitted order while order behavior remains unchanged.
2. New provable fill/fee/realized/funding economics reclassify from the existing
   pool event only when exact intent/venue identity supports ownership.
3. A new signed-wallet mismatch is immediately fail-closed as `STALE`, not
   `HEALTHY`; authority remains denied and effective-aware display/API readers
   report expiry no later than 180 seconds by database time, including during
   source outage or restart.
4. Exact later signed income resolves the same durable window to `HEALTHY` with
   zero difference; missing or contradictory evidence becomes `BROKEN`.
5. No historical event is invented or rewritten.
6. Existing capital, leverage, Spot, USDC/HOUSE, and enforcement boundaries are
   unchanged.
7. Runtime remains on the currently reviewed images and modes until a separate
   reviewed deployment decision.
