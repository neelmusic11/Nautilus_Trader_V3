# NT-V3 per-strategy Binance account migration proposal

**Status:** architecture decisions confirmed and adversarially reviewed. This
proposal is retained as the architecture summary, but its execution sequencing is
superseded by the checklist in
[`2026-11-21-usdtm-subaccount-master-implementation-plan.md`](2026-11-21-usdtm-subaccount-master-implementation-plan.md).
**Source audit:** [`2026-11-21-usdtm-subaccount-architecture-audit.md`](../specs/2026-11-21-usdtm-subaccount-architecture-audit.md)
**Authority reconciliation:** restored from reviewed commit
`964fa955bed25995c0f820ac4dfae73fdf0ad632` and rebound to deployed GitHub `main`
`3af26a9536547dbe7df61ae0c9224a2eb4007546` on 2026-11-25. This summary does not
supersede the master plan or its reciprocal audit.
**Safety boundary:** no migration, account creation, transfer, key creation, image build, database change, deployment, restart, or order action is authorized by this document.

## Goal

Move NT-V3 from one shared Binance account with virtual per-strategy ownership to
one exclusive Binance account/sub-account per strategy, while:

- preserving working strategy behavior and history;
- retaining signed evidence, append-only accounting and fail-closed reconciliation;
- making add, upgrade, pause and remove operations per-strategy and repeatable;
- using public NautilusTrader capabilities instead of maintaining a core fork;
- removing shared-account mechanisms only after their replacement is proven;
- beginning each strategy at the approved $400 base, supporting bounded periodic
  compounding, retaining the Futures maximum-leverage-3x and S11 Spot boundaries.

## Non-goals

- No strategy logic, signal, sizing formula or market conversion.
- No conversion of S11 from Spot to Futures without a separate decision.
- No automated live-money provisioning in the first stage.
- No rewrite or deletion of historical shared-account records.
- No immediate adoption of a NautilusTrader release candidate.
- No new general orchestration framework, service mesh, event bus or policy engine.
- No claim that a fleet-wide stop or deployment is atomic.

## Target dependency map

```text
strategy manifest
  ├─ immutable image digest
  ├─ public NT runtime config
  ├─ credential reference ──► secret store
  ├─ expected signed account fingerprint
  ├─ pool / epoch
  ├─ capital / leverage / notional limits
  └─ desired lifecycle state
             │
             ▼
one strategy supervisor unit
  ├─ one LiveNode / one strategy
  ├─ one trade-only Binance key
  ├─ native NT risk + execution reconciliation
  └─ thin NT-V3 adapter / audit bridge
             │
             ▼
exclusive Binance account
  ├─ balances / positions / orders
  ├─ funding / fees / realized PnL
  └─ signed identity
             │
             ▼
per-account observer
  ├─ signed snapshots
  ├─ raw events + overlap cursor
  ├─ append-only journal
  ├─ wallet + margin reconciliation
  └─ SETTLED / UNSETTLED / BLOCKED authority
             │
             ▼
read-only consolidated manager and reporting
```

Initially reuse the current single-account coordinator image once per account. This
matches static secret mounts and isolates credentials and failures without a new
dynamic secret broker. A registry-driven multi-account coordinator is only a later
optimization if measured process cost justifies its concurrency and secret-loading
complexity. Prefer a distinct read-only key per account when Binance permits.

## Invariants

1. A versioned strategy/account/epoch binding is immutable. Partial uniqueness permits
   only one ACTIVE binding per strategy and account fingerprint; reset/migration
   tombstones the old row and creates a new binding.
2. A strategy trade key cannot transfer or withdraw. NT-V3 has no treasury execution
   key; the user performs treasury actions directly in Binance.
3. A runner remains `ATTESTING` and disconnected from entry execution until signed
   identity, desired state, native reconciliation and account authority are loaded.
4. Any identity, environment, position-mode, image, config or pool mismatch blocks
   new entries.
5. The venue account is the ownership boundary; database order/fill identity is
   audit and recovery evidence, not cross-strategy ownership authority.
6. Positive unrealized PnL is not deployable capital.
7. Transfers are capital movements, not trading PnL.
8. A successful Binance query is not proof that all source rows have been published.
9. Historical shared-account epochs are closed and retained, never rewritten.
10. One lifecycle writer owns desired state. Telegram, UI and automation call it.
11. Every emergency first enters durable `REDUCING`: block increases, cancel
    exposure-increasing regular/algo orders, reconcile partial fills, and allow only
    exact reduce-only exits. `HALTED` requires one fenced fresh attestation proving
    zero positions, zero regular/algo orders, successful native reconciliation, no
    pending command work, and zero position/open-order margin liability. There is no
    venue-protection exception; current NT HALTED cannot submit or modify a close.
12. Every destructive lifecycle action is idempotent, audited and recoverable.
13. Futures accounts use isolated single-asset USDT margin. Multi-Assets/Portfolio
    Margin is rejected; default USDC is neither collateral nor deployable capital
    unless the user explicitly approves a USDC market.
14. Each binding/epoch has a user-approved compounding policy: enabled flag, interval,
    UTC anchor, initial capital, hard maximum compounded capital, leverage maximum
    (never above 3x), hard gross maximum, version and hash. The strategy cannot edit
    it, and no fleet default is inferred. Let `C_raw` be signed append-only capital
    state, `C=max(0,min(hard capital maximum,C_raw))` the deployable ceiling, `U`
    signed unrealized PnL, and
    `E=max(0,C+min(U,0))`. Let `G` equal absolute marked open-position notional plus
    conservatively priced pending exposure-increasing order notional across all
    symbols/sides. Require `G <= min(hard gross maximum, leverage maximum×E)`; valid
    reduce-only exits do not increase `G`.
15. Native NT margin reservation and per-order notional checks do not replace the
    aggregate dynamic-capital policy. Retain one minimal atomic per-account budget
    and gross-exposure gate.
16. Positive signed realized economics become deployable only at the first durable
    `SETTLED` tie at or after the configured interval, bounded by the hard maxima.
    Settled negative economics reduce the ceiling immediately; positive unrealized
    PnL never raises it and negative unrealized PnL is an immediate admission haircut.
17. Every settled event batch advances an exact journal checkpoint. Signed negatives
    decrement `C_raw` immediately, including below zero as a carried deficit; signed
    positives accumulate as pending. An eligible interval applies pending once to
    `C_raw`, first recovering any deficit, then up to the hard capital maximum. It
    clears max-clamped excess as retained nondeployable equity and records a boundary
    even when empty/no-op. The next increase is at least one full interval after the
    prior positive revision's effective time; restart cannot replay it.
18. `ENTRY_INTENT` remains synchronous before a new entry: persistence failure blocks
    live/enforce, logs without changing shadow/observe submission, and never blocks
    cancel, protective, emergency, or retirement exits. No migration outbox is added.
19. Every user treasury movement is predeclared and performed only after
    REDUCING→flat/orderless attested HALTED. NT-V3 records expected asset/direction/
    amount/expiry, verifies withdrawable cash, observes the user's Binance action,
    then requires classified `SETTLED` evidence before reactivation.

## Phase 0 — decisions and capability proof

**Purpose:** remove product ambiguity before code is written.

Confirmed decisions:

- one strategy/LiveNode exclusively owns each account; no manual or second-bot orders;
- S11 remains Spot on its own dedicated account;
- the user performs treasury transfers directly in Binance; NT-V3 has no treasury
  execution credential;
- every emergency follows REDUCING → fenced flat/orderless attestation → HALTED;
- capital compounds automatically only under an explicit bounded per-strategy policy;
- the NT core upgrade is last, after public-adapter parity and a stable demo canary;
- current synchronous `ENTRY_INTENT` behavior is preserved with exits exempt;
- the legacy account uses one globally quiescent cutover, then sequential activation.

Read-only documentary proof:

- verify documented/account-console entitlement for sub-accounts, USDT-M Futures,
  restricted keys and universal transfers without exercising mutations;
- document KYC, rate-limit, key-count and demo/testnet limitations;
- identify the signed account UID/fingerprint available through the actual adapter;
- enumerate current strategies' position mode, symbols, open-order behavior and
  state-recovery requirements;
- freeze a source-to-target accounting field map.

**Exit gate:** the confirmed decisions and documentary entitlement are recorded.
Actual key restrictions, Futures enablement and transfer behavior remain unproven until the
separately approved Phase 2 manual mutation canary. If documentary entitlement is
absent, stop and choose between separate top-level accounts or retaining the shared
account; do not hide the limitation behind another virtual abstraction.

## Phase 1 — control and evidence foundations

**Purpose:** create isolated configuration and observation without changing order
routing.

Introduce only:

- immutable strategy/account identity binding and model version for future isolated
  epochs, without rebinding the active shared account;
- append-only deployment revisions for image/config and independent execution-key
  and read-only observer-key references;
- one declarative strategy manifest with image digest and limits;
- durable desired lifecycle state beginning in `ATTESTING`, with `REDUCING` for
  exits-only exposure and `HALTED` only after fenced flat/orderless attestation;
- per-account signed observer and `SETTLED/UNSETTLED/BLOCKED` projection;
- DB-only fleet reporting with per-account rows and explicit as-of/stale counts.

Continue using the current shared account for execution during this phase. Do not
make the new observer authoritative. Compare its calculations against existing
accounting offline.

**Do not add:** a second registry, a new event bus, another workflow engine, or an
account-provisioning microservice. Extend the smallest existing control boundary
only after the detailed plan identifies its owner and downgrade behavior.

**Exit gate:** identity mismatch, stale evidence, transfer exclusion, funding/fee
ingestion, restart, and read-only consolidation all pass in disposable and demo
tests. No global key is required by the manager or relay in the target configuration.

## Phase 2 — one flat demo canary

**Purpose:** prove the physical boundary before simplifying accounting.

Operator procedure:

1. Manually create or allocate one demo sub-account.
2. Enable only isolated single-asset USDT-M Futures and the required position mode;
   reject Multi-Assets/Portfolio Margin and unattested symbol leverage.
3. Create one read/trade key for the runner with no transfer or withdrawal
   permission, plus a distinct read-only observer key when Binance permits.
4. For live, the user transfers the approved $400 starting capital directly in
   Binance. If the demo product supplies an unavoidable
   default balance, attest an eligible-capital budget of exactly $400 and exclude all
   remaining balances/collateral; stop if isolation cannot be represented safely.
5. Verify signed identity, zero open orders, flat positions and expected leverage.
6. Bind one strategy while execution-flat `HALTED` is independently attested.
7. Start its immutable image and complete native NT reconciliation before strategy
   activation.
8. Observe snapshots, funding, fees, realized PnL, restarts and account authority.
9. Activate with an initial $400/3x/$1,200 policy and explicit future compounding
   maxima only after the flat boundary is clean.

The existing shared-account accounting remains available as a comparator but cannot
authorize the canary. No other writer or manual order is allowed on the account.

**Exit gate:** the canary uses the exact current core/image behavior first—no core
upgrade in the topology experiment. Account identity never changes; all
orders/positions belong to the single node; native restart reconciliation is exact;
wallet/margin/journal tie after
source publication; no new cross-strategy allocation or claim is required.

## Phase 3 — lifecycle and safety consolidation

**Purpose:** eliminate competing writers before fleet migration.

- make manager/control API the sole desired-state writer;
- route Telegram commands through that API;
- remove relay database/Docker restart and kill-switch writes;
- make restart recover durable state; on missing control evidence remain ATTESTING
  and force native REDUCING before callbacks/submission; remain connected only for
  reconciliation and exact exits, never default ACTIVE;
- implement per-strategy add/start/pause/reduce/retire as idempotent operations;
- expose fleet stop as audited fan-out with per-strategy results;
- use native NT cancel/close/reconcile operations through one adapter;
- keep protective exits during ordinary entry blocks.
- replace every direct HALTED writer and operator follow-up halt with one manager CAS
  that consumes a single fresh flat/orderless attestation generation;
- fence submissions, drain/terminally classify submit/cancel/close commands, cancel
  exposure-increasing orders, reconcile partial fills, and cancel residual protection
  only after flat;
- require explicit `reduce_only`, exact account, `PositionId`, `positionSide`, and
  no-cross/no-flip proof in hedge mode; block migration if the pinned core/adapter
  cannot prove it.

Container restart remains infrastructure recovery only. It must not reset a trading
halt, clear a failure watermark, or imply successful pause/flatten.

**Exit gate:** permission failure cannot be recorded as a successful pause; enqueue
or HTTP acknowledgement cannot be recorded as flat/HALTED; retries
are not suppressed until the desired state is durably achieved; stale strategy
equity cannot trigger account drawdown because drawdown reads signed account series.

## Phase 4 — public adapter reduction on the current pinned core

**Purpose:** make future NautilusTrader upgrades routine.

Build a small, versioned `ntv3_runtime` adapter using public NT configuration,
factories, strategy commands, cache, portfolio, RiskEngine and reconciliation APIs.
It may translate a manifest into NT config and emit read-only audit events. It must
not import private internals, mutate `node.kernel`, monkeypatch cached factories, or
carry general accounting authority.

Parity matrix:

- multiple signals before venue reflection;
- order lists and bracket/contingent orders;
- long/short hedging and reduce-only exits;
- margin and notional accumulation;
- cancel/reject/partial-fill/restart races;
- external order/position recovery under the exclusive-account invariant;
- strategy `on_save`/`on_load` state;
- unavailable database/control plane;
- exact emergency hedge-leg reduction, including net-flat gross hedge exposure;
- stale/sequential venue observations and reconciliation failure-versus-completion;
- synchronous intent failure in enforce/observe and exit independence;
- every S3/S4/S5/S6/S8/S11 entry path and S1 if retained.

Keep current pending-capital reservations during this proof. Keep legacy ownership
claims only for still-active shared-account epochs; do not create claims in an
exclusive canary. When the pinned official core proves cumulative pending-margin
parity, replace the cross-strategy reservation model with one minimal atomic
per-account dynamic budget/gross-exposure gate. Do not remove that aggregate gate
merely because native `max_notional_per_order` and venue free-balance checks pass;
compounded profit and multiple pending orders can otherwise exceed policy.

Current-core preparation:

1. prove account isolation on the unchanged current core/image digest;
2. prove the thin public adapter on that same core in a separate change;

**Exit gate:** the strategy runner uses one versioned public adapter boundary on the
current pinned core, with the complete compatibility contract ready to replay. Do
not upgrade the core or remove the fork in this phase.

## Phase 5 — globally quiescent cutover, sequential activation

The shared account is a cross-collateral boundary. “Flat for one strategy” is not
enough to safely remove its $400 while other strategies retain positions, orders or
ambiguous symbol ownership. The default migration therefore begins with one global
legacy-account quiescence gate:

```text
block all legacy entries → preserve/execute reviewed exits → reconcile the entire
shared account flat and orderless → close every legacy allocation epoch → attest
wallet/collateral → transfer approved capital to isolated accounts
```

Only after that gate, activate isolated strategies one at a time:

```text
provision/fund/attest new account
  → open new account-owned epoch and baseline
  → start ATTESTING/REDUCING, reconcile, independently attest flat/orderless HALTED
  → activate canary
  → observe before next strategy
```

Never copy a virtual wallet balance into the new account as trading history. The
physical transfer is contributed capital in the new epoch. The old epoch remains a
closed historical record. Strategy state required by the algorithm is migrated
through its existing versioned NT save/load contract, not reconstructed from PnL.

Suggested sequence:

- begin with a flat, low-activity Futures strategy;
- migrate remaining Futures strategies individually;
- handle S11 separately as Spot after its opening-cost-basis and stale-equity issues
  are resolved;
- leave no mixed ownership in a supposedly exclusive account.

**Exit gate per strategy:** signed binding, initial $400 policy, bounded compounding,
≤3x configured leverage, configured hard gross maximum, native recovery,
funding/fee/realized accounting, drawdown, halt, reduce and retire flows pass without
shared-account attribution.

## Phase 6 — stop new virtual-accounting writes

For account-model version 2 epochs only, stop creating:

- strategy allocation vectors and allocation revisions;
- HOUSE/RESERVE/ROUNDING owner splits;
- cross-strategy claims and ownership arbitration;
- HOUSE-to-strategy economic reclassifications;
- funding allocation across strategies;
- virtual strategy wallet shadows;
- cross-strategy symbol leases and bootstrap claims.

Retain:

- raw source evidence, journal, correction and reconciliation;
- account/order/fill identities;
- baseline, transfers and epoch close;
- per-account risk and drawdown evidence;
- all legacy tables/readers for historical epochs.

Prefer conditional read compatibility by account-model version over dropping old
schema. Do not rewrite immutable migrations. New schema changes require independent
upgrade/downgrade and ACL review.

Before disabling writes, retain model-version-dispatched readers and golden legacy
report fixtures (or immutable signed report exports). Historical tables alone do not
prove report compatibility.

**Exit gate:** new isolated epochs produce no virtual-owner rows, while golden old
reports remain reproducible byte-for-byte from closed historical data.

## Phase 7 — optional provisioning assistance, treasury remains manual

Assist provisioning only after manual operations are stable and Binance entitlement
is documented. Treasury funding/sweeping remains a direct user action in Binance.
The smallest acceptable non-treasury workflow is idempotent and:

- creates/locates a named sub-account;
- enables the approved product;
- creates/rotates a least-privilege key and writes it directly to the secret store;
- records only the secret reference and signed account fingerprint;
- opens the predeclared flat/HALTED treasury window, then waits for, observes, and
  classifies the user's transfer without initiating it;
- verifies postconditions and emits an audit record;
- never logs secrets or returns them through the manager API.

If Binance does not provide the required API to this account tier, retain a manual
provisioning checklist. Manual provisioning is safer than screen automation or a
partially privileged workaround.

## Phase 8 — official NautilusTrader upgrade, last

Begin only after isolated-account migration, lifecycle consolidation, and model-v2
write retirement are stable and reviewed. Do not combine this version change with an
account, strategy, accounting, or orchestration redesign.

1. Replay the frozen Phase 4 compatibility contract against official v2 in CI/demo.
2. Wait for an approved stable final release; do not put real money on an RC.
3. Build one pinned immutable wheel/image and run a separate flat-account demo canary.
4. Prove upgrade and rollback with open, partial, rejected, hedged, reduce-only,
   restart, unavailable-database, and unavailable-control-plane cases.
5. Remove the core fork only after public-adapter parity and rollback proof.

**Exit gate:** the core version is a pinned wheel/image choice behind the unchanged
public adapter and compatibility suite, not a manual patch-forward operation.

## Add, upgrade and remove workflows

### Add

```text
validate manifest → manually provision/fund account → store key reference → attest identity
→ deploy digest ATTESTING/REDUCING → native reconcile → fenced flat/orderless HALTED
→ accounting SETTLED → explicit activate
```

No fleet image rebuild is required. The shared runner image is content-addressed;
the manifest chooses the strategy artifact/config. If strategies cannot yet be
packaged independently, preserve one shared base image plus immutable strategy
package versions rather than live source bind mounts.

### Upgrade

```text
enter REDUCING → cancel increases → retain exact reduce-only protection → keep an
exits-only node running when required → reconcile and gracefully stop only when flat
→ replace immutable digest
→ native reconcile in ATTESTING/REDUCING as protection requires → verify
accounting/account identity → resume the previous desired state
```

Only the selected strategy is restarted. Secret rotation similarly affects only its
account and runner.

### Remove

```text
set RETIRING/REDUCING → block increases and cancel pending entries → execute reviewed
exit policy → fenced independent attestation confirms flat/orderless/reconciled →
HALTED → revoke trade key → user sweeps remaining balance in Binance → settle and
close epoch → stop/remove unit → tombstone binding
```

Removal never deletes accounting, orders, fills, logs or strategy state history.

## Accounting rules for isolated accounts

| Event | Treatment |
|---|---|
| initial/master transfer in | contributed capital |
| transfer out / final sweep | withdrawn capital |
| realized trade PnL | trading result |
| commission | trading expense |
| Futures funding | funding result |
| unrealized PnL | marked equity only; not deployable |
| unknown Binance income type | account suspense, not HOUSE ownership |
| positive profit retained | equity; deployability governed by the bounded interval compounding policy |

`ENTRY_INTENT` is synchronous pre-entry evidence and a live/enforce admission
prerequisite, not ownership authority. Live/enforce requires its exact
stable client-order ID and economics to persist; shadow/observe logs failure without
changing submission. No cancel or exit waits on PostgreSQL intent persistence, and
an unmatched intent is never auto-submitted after restart.

Compounding uses signed, economically effective USDT trade PnL, commission, funding,
and corrections. It does not rewrite those events as contributed capital. A positive
revision occurs only when reconciliation is `SETTLED` at or after the nominal due
time; scheduled and effective times are both retained, missed periods collapse to one
revision, and the next positive increase is at least one full interval after the prior
effective increase. For each exact journal batch, signed negatives decrement the
active ceiling immediately and signed positives accumulate pending. The eligible
interval adds pending once to signed `C_raw`, first recovering any carried deficit,
then caps deployable `C` at the hard capital maximum. It clears max-clamped excess as
retained nondeployable equity and advances a boundary even when empty or no-op.
Corrections are consumed by their effective sign. Unknown/non-USDT/unvalued economics
block increases.

Before any capital reduction or profit sweep, enter REDUCING, cancel increases,
attest flat/orderless HALTED and withdrawable cash, and record expected asset,
direction, amount and expiry. After the user's direct Binance action, the observer
must match/classify it and restore `SETTLED` before reactivation. A separately
approved capital revision follows a contribution/reduction; a profit sweep leaves
the ceiling unchanged only if residual cash/margin still supports it.
Default demo balances are excluded baseline. Every revision is append-only,
binding/epoch-scoped, version/hash/checkpoint fenced, and replay-idempotent. It never
resets performance HWM or loss state.

Realized equity is signed wallet balance. Marked equity is signed wallet plus signed
unrealized PnL (and must tie the venue total-margin evidence). Cash-flow-adjusted
drawdown uses marked equity, excludes deposits/withdrawals/transfers, includes fees
and funding, and records timezone, session boundary, baseline and reset reason.
Realized-only equity is diagnostic. Account drawdown authority must never use runner
heartbeat equity or an unsigned strategy registry snapshot. S11 drawdown remains
fail-closed until complete Spot inventory, opening cost basis and transfer valuation
are established.

## Verification strategy

The controlling master implementation plan linked above requires TDD and separate
commits. Minimum
test boundaries:

- static binding/secret/ACL contracts;
- disposable PostgreSQL upgrade/downgrade and concurrency tests;
- signed account fingerprint and environment mismatch;
- income publication lag and overlap replay;
- funding, commission, realized PnL and transfer classification;
- interval-due versus effective-settlement compounding, signed fee/funding signs,
  unknown valuation, corrections, hard caps, replay, reset, and no-op checkpoints;
- ceiling-revision versus intent/reservation concurrency and pending-order cancel/fill;
- native NT risk/reconciliation parity;
- restart with open, partial, rejected and external orders;
- REDUCING persistence, exact hedge-leg reduction, partial fills, stale observation,
  failed reconciliation, fenced flat/orderless HALTED promotion, and restart after
  permission/network/control-plane failure;
- add/upgrade/remove idempotency;
- S11 Spot-specific inventory and cost-basis behavior;
- read-only fleet aggregation and stale account display;
- immutable image/config/credential provenance;
- demo canary with no live-money authorization.

Any test that needs live venue cadence is a separate demo observation gate. Offline
tests cannot prove Binance publication timing.

## Rollback principles

- Until a strategy closes its legacy epoch, rollback means return to the reviewed
  shared-account deployment with no partial history mutation.
- After a new isolated epoch opens, rollback does not merge accounts. Halt the new
  account, reconcile/close its epoch, sweep funds and reopen only through a reviewed
  migration decision.
- Never reuse an account binding for another strategy as a shortcut.
- Pin image digests and retain the immediately previous digest/config/state schema.
- Database rollback restores function/ACL compatibility but never deletes signed
  evidence already captured.

## Required next step

Use the master implementation plan linked above. Its authority-reconciliation PR must
merge first, and even that merge is insufficient: PLAN-T00 requires separate explicit
post-merge authorization from an exact refreshed `main`. Do not begin feature
development, account mutation, migration, or deployment from this architecture summary
alone.
