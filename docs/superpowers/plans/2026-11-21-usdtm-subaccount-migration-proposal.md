# NT-V3 per-strategy Binance account migration proposal

**Status:** architecture proposal only; implementation is blocked on the user decisions in the accompanying audit.
**Source audit:** [`2026-11-21-usdtm-subaccount-architecture-audit.md`](../specs/2026-11-21-usdtm-subaccount-architecture-audit.md)
**Safety boundary:** no migration, account creation, transfer, key creation, image build, database change, deployment, restart, or order action is authorized by this document.

## Goal

Move NT-V3 from one shared Binance account with virtual per-strategy ownership to
one exclusive Binance account/sub-account per strategy, while:

- preserving working strategy behavior and history;
- retaining signed evidence, append-only accounting and fail-closed reconciliation;
- making add, upgrade, pause and remove operations per-strategy and repeatable;
- using public NautilusTrader capabilities instead of maintaining a core fork;
- removing shared-account mechanisms only after their replacement is proven;
- keeping the $400 allocation, Futures 3x/$1,200 gross ceiling, and S11 Spot boundary.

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
2. A strategy trade key cannot transfer or withdraw; a treasury key cannot trade.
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
11. `REDUCING` blocks entries while allowing valid reduce-only exits. `HALTED` is
    terminal only when flat/orderless or verified venue-native protection exists;
    current NT HALTED cannot submit strategy-managed closes.
12. Every destructive lifecycle action is idempotent, audited and recoverable.
13. Futures accounts use isolated single-asset USDT margin. Multi-Assets/Portfolio
    Margin is rejected; default USDC is neither collateral nor deployable capital
    unless the user explicitly approves a USDC market.
14. Let `A=min($400, approved net contributed capital)`,
    `R=cumulative realized trade PnL + funding - fees`,
    `U=signed unrealized PnL`, and `E=max(0,min(A,A+R+min(U,0)))`.
    Let `G` equal absolute marked open-position notional plus conservatively priced
    pending exposure-increasing order notional across all symbols/sides. Require
    `G <= min($1,200,3×E)`; valid reduce-only exits do not increase `G`.
15. Native NT margin reservation and per-order notional checks do not replace the
    aggregate fixed-capital policy. Retain one minimal atomic per-account budget and
    gross-exposure gate unless an approved sweep makes physical balance the cap.

## Phase 0 — decisions and capability proof

**Purpose:** remove product ambiguity before code is written.

Required decisions:

- strict no-manual/no-second-bot exclusivity for each bound account;
- S11 remains dedicated Spot or is separately redesigned;
- manual treasury versus conditional automation only after Binance proves a
  transfer-capable, non-trading credential;
- ordinary halt versus automatic emergency flatten policy;
- retain-but-cap versus periodic sweep of profits;
- core-upgrade target and minimum stable-release requirement;
- pre-trade intent policy: durable local/native outbox with asynchronous central
  replication (recommended) versus synchronous PostgreSQL fail-closed evidence.
- one planned globally quiescent legacy-account cutover (recommended) versus a much
  more complex, separately reviewed residual collateral/margin proof.

Read-only documentary proof:

- verify documented/account-console entitlement for sub-accounts, USDT-M Futures,
  restricted keys and universal transfers without exercising mutations;
- document KYC, rate-limit, key-count and demo/testnet limitations;
- identify the signed account UID/fingerprint available through the actual adapter;
- enumerate current strategies' position mode, symbols, open-order behavior and
  state-recovery requirements;
- freeze a source-to-target accounting field map.

**Exit gate:** decisions and documentary entitlement are approved. Actual key
restrictions, Futures enablement and transfer behavior remain unproven until the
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
  exits-only exposure and `HALTED` only when flat/orderless or venue-protected;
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
4. For live, transfer exactly $400. If the demo product supplies an unavoidable
   default balance, attest an eligible-capital budget of exactly $400 and exclude all
   remaining balances/collateral; stop if isolation cannot be represented safely.
5. Verify signed identity, zero open orders, flat positions and expected leverage.
6. Bind one strategy while `HALTED`.
7. Start its immutable image and complete native NT reconciliation before strategy
   activation.
8. Observe snapshots, funding, fees, realized PnL, restarts and account authority.
9. Activate with the reviewed dynamic 3x/$1,200 exposure cap only after the flat
   boundary is clean.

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
  and disconnected, then alert for a reviewed recovery path if exposure is not
  protected at the venue;
- implement per-strategy add/start/pause/reduce/retire as idempotent operations;
- expose fleet stop as audited fan-out with per-strategy results;
- use native NT cancel/close/reconcile operations through one adapter;
- keep protective exits during ordinary entry blocks.

Container restart remains infrastructure recovery only. It must not reset a trading
halt, clear a failure watermark, or imply successful pause/flatten.

**Exit gate:** permission failure cannot be recorded as a successful pause; retries
are not suppressed until the desired state is durably achieved; stale strategy
equity cannot trigger account drawdown because drawdown reads signed account series.

## Phase 4 — native NT parity and adapter reduction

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
- every S3/S4/S5/S6/S8/S11 entry path and S1 if retained.

Keep current pending-capital reservations during this proof. Keep legacy ownership
claims only for still-active shared-account epochs; do not create claims in an
exclusive canary. When the pinned official core proves cumulative pending-margin
parity, replace the cross-strategy reservation model with one minimal atomic
per-account budget/gross-exposure gate. Do not remove that aggregate gate merely
because native `max_notional_per_order` and venue free-balance checks pass; retained
profit and multiple pending orders can otherwise exceed the fixed-capital policy.

Version approach:

1. prove account isolation on the unchanged current core/image digest;
2. prove the thin public adapter on that same core in a separate change;
3. run the same contract against official v2 in CI/demo;
4. wait for a stable final v2 release;
5. run a separate flat-account core-version canary;
6. remove the core fork only after parity and rollback proof.

**Exit gate:** strategy runner contains no private-core patch dependency; upgrade is
a pinned wheel/image and compatibility test, not a manual patch-forward operation.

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
  → start HALTED and reconcile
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

**Exit gate per strategy:** signed binding, $400 capital, ≤3x leverage, ≤$1,200 gross,
native recovery, funding/fee/realized accounting, drawdown, halt, reduce and retire
flows pass without shared-account attribution.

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

## Phase 7 — provisioning automation, only if justified

Automate only after manual operations are stable and the Binance product entitlement
is documented. The smallest acceptable automation is an idempotent operator workflow
that:

- creates/locates a named sub-account;
- enables the approved product;
- creates/rotates a least-privilege key and writes it directly to the secret store;
- records only the secret reference and signed account fingerprint;
- transfers an explicitly approved amount through a separate treasury credential
  only after the account tier proves non-trading permission isolation;
- verifies the postcondition and emits an audit record;
- never logs secrets or returns them through the manager API.

If Binance does not provide the required API to this account tier, retain a manual
provisioning checklist. Manual provisioning is safer than screen automation or a
partially privileged workaround.

## Add, upgrade and remove workflows

### Add

```text
validate manifest → provision/fund account → store key reference → attest identity
→ deploy digest ATTESTING → native reconcile → confirm flat/orderless HALTED
→ accounting SETTLED → explicit activate
```

No fleet image rebuild is required. The shared runner image is content-addressed;
the manifest chooses the strategy artifact/config. If strategies cannot yet be
packaged independently, preserve one shared base image plus immutable strategy
package versions rather than live source bind mounts.

### Upgrade

```text
pause entries → classify exits as venue-native or strategy-managed → keep an
exits-only node running when required → graceful stop only when protection survives
→ replace immutable digest
→ native reconcile in ATTESTING/REDUCING as protection requires → verify
accounting/account identity → resume the previous desired state
```

Only the selected strategy is restarted. Secret rotation similarly affects only its
account and runner.

### Remove

```text
set RETIRING/REDUCING → block entries → execute reviewed exit policy → independent
observer confirms flat and orderless → HALTED → revoke trade key → sweep remaining
balance → close epoch → stop/remove unit → tombstone binding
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
| positive profit retained | equity; deployability governed by fixed-capital decision |

Realized equity is signed wallet balance. Marked equity is signed wallet plus signed
unrealized PnL (and must tie the venue total-margin evidence). Cash-flow-adjusted
drawdown uses marked equity, excludes deposits/withdrawals/transfers, includes fees
and funding, and records timezone, session boundary, baseline and reset reason.
Realized-only equity is diagnostic. Account drawdown authority must never use runner
heartbeat equity or an unsigned strategy registry snapshot. S11 drawdown remains
fail-closed until complete Spot inventory, opening cost basis and transfer valuation
are established.

## Verification strategy

The later detailed implementation plan must use TDD and separate commits. Minimum
test boundaries:

- static binding/secret/ACL contracts;
- disposable PostgreSQL upgrade/downgrade and concurrency tests;
- signed account fingerprint and environment mismatch;
- income publication lag and overlap replay;
- funding, commission, realized PnL and transfer classification;
- native NT risk/reconciliation parity;
- restart with open, partial, rejected and external orders;
- persistent HALT and retry after permission/network failure;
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

Review and answer the eight design decisions in the audit. After approval, write a
separate detailed implementation plan with exact files, migrations, tests, commit
boundaries, demo gates and rollback packets. Do not begin feature development from
this proposal alone.
