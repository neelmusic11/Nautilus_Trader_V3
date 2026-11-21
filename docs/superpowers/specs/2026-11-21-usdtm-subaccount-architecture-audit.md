# NT-V3 Binance sub-account architecture audit

**Date:** 2026-11-21
**Audit base:** NT-V3 `999254fdf76b5f88262421252af369d4aedebc31`; Nautilus Strategies `1f40e1b779cff9789bec382081040adf329f483e`
**Scope:** read-only architecture and code audit. No image build, database migration, deployment, restart, order action, account mutation, or production-code change was performed.
**Decision boundary:** this document recommends a target architecture and records unresolved product choices. It does not authorize implementation or migration.

## Executive conclusion

NT-V3 already runs one NautilusTrader node and one container per strategy, but all
strategy runners obtain the same environment-wide Binance credentials. The system
therefore has physical process isolation without venue-account isolation. Most of
the custom accounting and safety complexity was added to recreate ownership,
capital limits, and PnL attribution inside that shared account.

The simplest robust real-money architecture is:

> one strategy → one immutable deployment → one NautilusTrader LiveNode → one
> Binance account/sub-account → one execution credential set → one accounting
> pool/epoch.

Under this invariant, Binance becomes the physical ownership and capital boundary.
NT-V3 should retain signed account evidence, append-only accounting, reconciliation,
desired-state lifecycle control, audit history, and hard risk limits. It should stop
creating new shared-account virtual-wallet, cross-strategy attribution, claim, and
allocation state for isolated-account epochs. Historical shared-account epochs must
remain immutable and readable.

This is a structural simplification, not a recommendation to remove accounting or
risk controls. A sub-account prevents one strategy from spending another strategy's
funds; it does not make exchange evidence instantaneous, eliminate restart recovery,
or replace an execution risk engine.

## 1. Original intent versus actual system

### 1.1 Original intent

The rolling-wallet design correctly identified that account-wide exchange PnL was
being stamped onto multiple strategies and proposed an account ledger plus internal
virtual wallets ([virtual-wallet design, lines 17-20](../specs/2026-10-25-binance-pnl-rolling-virtual-wallet-design.md),
with allocation, attribution, reserve, and fail-closed decisions at lines 36-58).
That was a reasonable response to a mandatory shared Binance account.

The later Task 4.7 design records two consequences of that model:

- observe-mode orders lacked durable `ENTRY_INTENT`, so account economics could not
  reliably be assigned to a strategy
  ([Task 4.7 design, lines 31-58](2026-11-20-task47-entry-intent-source-settlement-design.md));
- signed wallet state could update before the corresponding Binance income rows were
  published, producing transient reconciliation breaks
  ([Task 4.7 design, lines 60-77](2026-11-20-task47-entry-intent-source-settlement-design.md)).

### 1.2 Actual deployment

The current deployment already has one overlay and one runner per strategy
([`strategies.d/README.md:41-89`](../../../strategies.d/README.md)), and the runner
constructs exactly one `ImportableStrategyConfig` and one LiveNode
(`Nautilus_Strategies@1f40e1b:strategies/run.py:2494-2642`).
However, every overlay receives the same global secret names
([`strategies.d/README.md:72-76`](../../../strategies.d/README.md)), while the root
compose file defines one demo and one live credential pair
([`docker-compose.yml:88-103`](../../../docker-compose.yml)). The manager and both
accounting coordinators also consume global Binance credentials
([`docker-compose.yml:304-353`](../../../docker-compose.yml),
[`docker-compose.yml:388-480`](../../../docker-compose.yml)).

This creates the central mismatch:

| Boundary | Actual behavior |
|---|---|
| Process/container | isolated per strategy |
| NT node and strategy state | isolated per strategy |
| Binance wallet, margin, orders, positions, fees, funding | shared |
| Ownership and capital | reconstructed in PostgreSQL |
| Fleet lifecycle | partly per strategy, partly global/fan-out |

The shared-account workaround is visible in the runner itself: continuous venue
reconciliation is scoped or disabled to avoid interpreting another strategy's
holdings as its own (`Nautilus_Strategies@1f40e1b:strategies/run.py:687-718`),
and PostgreSQL `live_trades` claims are used to infer ownership
(`Nautilus_Strategies@1f40e1b:strategies/run.py:788-836`).

### 1.3 Runtime evidence

The reviewed demo rollout confirms the intended limits—$400 per strategy, 3x and
$1,200 gross maximum for Futures, and S11 as unleveraged Spot
([shadow rollout:26-35](../../sys_docs/_forensics/accounting/phase4/2026-11-20-task47-shadow-observe-rollout.md)).
It also records the two deployed blockers: missing observe-mode intent evidence and
wallet/income source races
([offline repair handoff:74-83](../../sys_docs/_forensics/accounting/phase4/2026-11-20-task47-offline-repair-verification.md)).

Subsequent read-only observation has repeatedly reproduced the source-ordering race,
plus independent lifecycle defects: kill-switch pause permission failure and stale
strategy-equity evidence. Those are not evidence that more attribution state is
needed; they show that account truth, lifecycle authority, and monitoring have too
many independent writers and representations.

## 2. Complete current execution and accounting flow

### 2.1 Strategy execution

1. An overlay starts a shared runner image and bind-mounts the strategy, SDK, and
   operational code (`strategies.d/README.md:41-89`).
2. `strategies/run.py` loads one YAML configuration, constructs Binance data and
   execution clients, creates one strategy instance, and builds one LiveNode
   (`strategies/run.py:2494-2642`, `2708-2712`, `2767-2784`).
3. Strategy adapters perform custom fixed-capital authority and intent work before
   submitting an order through NautilusTrader.
4. Native NautilusTrader owns the in-process order state, execution cache,
   portfolio, and risk pipeline; custom PostgreSQL state supplies additional
   authorization, claims, reservations, and display evidence.

### 2.2 Accounting and reconciliation

The coordinator cycle is:

```text
signed Binance account snapshot
        ↓
persist snapshot and identity
        ↓
query income/trades through wall-clock now
        ↓
persist source events and query-end watermark
        ↓
rebuild/reclassify journal
        ↓
expected wallet + unrealized PnL comparison
        ↓
reconciliation/settlement state
        ↓
pool eligibility → reservation/lease authority → display/API state
```

Source locations:

- account and identity acquisition: [`ops/accounting-coordinator/main.py:487-584`](../../../ops/accounting-coordinator/main.py);
- snapshot and income persistence: [`main.py:588-622`](../../../ops/accounting-coordinator/main.py);
- journal rebuild/reclassification: [`main.py:645-692`](../../../ops/accounting-coordinator/main.py);
- reconciliation and settlement: [`main.py:713-735`](../../../ops/accounting-coordinator/main.py);
- reservation/lease and pool/display publication: [`main.py:737-806`](../../../ops/accounting-coordinator/main.py);
- deployed reconciliation equation and tolerance: [`reconciliation.py:16-81`](../../../ops/accounting-coordinator/reconciliation.py);
- protected watermark and event persistence: [`repository.py:1088-1188`](../../../ops/accounting-coordinator/repository.py);
- journal and settlement persistence: [`repository.py:1907-2080`](../../../ops/accounting-coordinator/repository.py);
- parallel pool/component publication: [`repository.py:2082-2152`](../../../ops/accounting-coordinator/repository.py).

The database implements pools, epochs, snapshots, source events and watermarks in
revision 011; journal and reconciliation in 012; virtual allocations, intent and
reclassification in 014; reservations and symbol leases in 016; and source
settlement windows in 019. These migrations plus the coordinator accounting modules
contain more than 20,000 lines. The size is not itself a defect; the defect is that
several layers represent the same decision differently.

### 2.3 Requested path-by-path evidence

| Path | Current implementation | Audit conclusion |
|---|---|---|
| Entry submission | S1 constructs a `MarketOrder` directly (`Nautilus_Strategies@1f40e1b:strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py:1623-1691`); the reviewed S3/S4/S5/S6/S8/S11 paths call `prepare_fixed_capital_entry` and then native submit (for example `strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py:1638+`). | One public-NT entry adapter is desirable, but route/signal/sizing changes are out of scope. Prove all adapters before deleting the old seam. |
| Signed account identity | [`nui/sdk/venue_binance.py:523-554`](../../../nui/sdk/venue_binance.py) builds the Futures observation; Futures and Spot signed observations are handled at [`venue_binance.py:866-1048`](../../../nui/sdk/venue_binance.py). | Reuse this capability to attest immutable account/environment binding before entries. |
| Order ownership | Intent, client-order, venue-order, trade and fill IDs are joined through coordinator repository/attribution paths. | Keep them for audit, dedupe and recovery; stop using them to allocate ownership across exclusive accounts. |
| Funding, fees and realized PnL | Futures income is collected before reconciliation in [`main.py:588-735`](../../../ops/accounting-coordinator/main.py); attribution and funding split begin at [`attribution.py:158-250`](../../../ops/accounting-coordinator/attribution.py). | Keep raw events and account journal; delete cross-strategy split/reclassification only for isolated epochs. |
| Spot capital movements | Spot deposits, withdrawals and universal/internal transfers are ingested at [`main.py:1047-1100`](../../../ops/accounting-coordinator/main.py) and classified in [`ledger.py:188-195`](../../../ops/accounting-coordinator/ledger.py), [`ledger.py:354-372`](../../../ops/accounting-coordinator/ledger.py). | Preserve exact event identities; treat transfers as capital flows and prevent double counting with Futures income. |
| Kill switch | Telegram independently evaluates and attempts pauses in [`ops/telegram-relay/kill_switch_daemon.py:390-458`](../../../ops/telegram-relay/kill_switch_daemon.py), including its own failure/cooldown handling. Manager exposes a separate fleet fan-out at [`nui/manager/routers/strategies_2.py:218-317`](../../../nui/manager/routers/strategies_2.py). | One durable desired-state writer must replace competing actions; cooldown must not suppress an unachieved pause. |
| Auto-remediation | Relay owns health/memory/stale-data restart behavior in [`ops/telegram-relay/auto_remediation.py`](../../../ops/telegram-relay/auto_remediation.py), while manager recovery has another guarded restart path. | Container policy handles crashes; deliberate restart goes through one lifecycle owner after latch/state validation. |
| Restart recovery | Native NT startup reconciliation and custom bridge/database recovery both operate. The runner also restores strategy-specific state. | Native NT owns venue order/position recovery; preserve strategy save/load; retire bridge execution authority only after parity. |
| Drawdown | Relay/registry paths can consume stale strategy equity; signed account snapshots are separately persisted. | Use the signed cash-flow-adjusted account series only; never a runner heartbeat or mutable registry row. |

### 2.4 Root cause of the recurring reconciliation loop

The coordinator treats a successful request through time `T` as if Binance has
published all source rows through `T`. Binance can update wallet/margin first and
publish funding, commission, or realized-PnL income later. The coordinator therefore
observes a valid new wallet before its expected-wallet journal contains the matching
income row.

Revision 019 adds a 180-second `PENDING`/`STALE` settlement window. This is safer
than an immediate fail-open, but it does not create a completeness guarantee. A
newer signed snapshot or cursor can be obtained without a new income row, and the
design permits a later mismatch to open another window
([Task 4.7 design:282-285](2026-11-20-task47-entry-intent-source-settlement-design.md)).
The result is a circular development loop:

1. transient source lag appears as accounting corruption;
2. another state, timeout, watermark, or reason is added;
3. readers and UI need the new state translated;
4. concurrency and downgrade paths expand;
5. the underlying source still has no publication-complete signal.

The correct simplification is not to trust the mismatch. It is to call the query
boundary `last_query_through`, keep the account `UNSETTLED`, retry with overlap, and
authorize entries only after signed wallet/margin and the durable journal tie. Time
should increase alert severity, not manufacture source completeness or start another
authority state machine.

## 3. Complexity and conflicting mechanisms

### 3.1 Duplicate ownership models

The same economic event can be represented as raw venue evidence, journal postings,
`ENTRY_INTENT`, fill attribution, HOUSE ownership, reclassification, virtual-wallet
allocation, reservation, symbol lease, and display projection. The attribution code
contains explicit HOUSE-to-strategy reclassification and funding allocation
([`ops/accounting-coordinator/attribution.py:92-155`](../../../ops/accounting-coordinator/attribution.py),
[`attribution.py:158-202`](../../../ops/accounting-coordinator/attribution.py)).

When an account is exclusively owned by one strategy, the strategy owner is known
from the signed account binding. Client-order and fill identities remain valuable
for audit and idempotency, but they no longer need to prove cross-strategy ownership.

### 3.2 Duplicate safety authority

Current entry safety is distributed across strategy code, the SDK, database
reservations, claims, symbol leases, pool eligibility, settlement state, and native
NautilusTrader risk checks. Lifecycle safety is distributed across manager endpoints,
Telegram relay daemons, Docker restart policies, registry state, and per-runner state.

This produces observed contradictions:

- reconciliation status, settlement-window status, effective status, pool status,
  component status, API display state, and UI reason allow-lists can disagree;
- pool eligibility is both an input to and an output of reconciliation;
- relay kill-switch state can record failure/cooldown even though the requested
  database pause never occurred;
- a runner can start active before a later control-state restoration pauses it.

### 3.3 Global lifecycle operations

The platform discovers overlays automatically, but `scripts/start.sh` rebuilds a
shared `latest` image and starts the discovered fleet
([`scripts/start.sh:31-82`](../../../scripts/start.sh)). Emergency restart stops and
starts the fleet rather than one immutable strategy unit
([`scripts/emergency-restart.sh:55-98`](../../../scripts/emergency-restart.sh)).
The manager's kill endpoint is a sequential fan-out, not an atomic fleet operation
([`nui/manager/routers/strategies_2.py:218-317`](../../../nui/manager/routers/strategies_2.py)).

### 3.4 Upgrade-hostile core integration

The vendored NautilusTrader patch ledger records active work alongside historical,
reverted, proposed and unused work for reconciliation, account-report adoption,
Spot wallet synthesis, stablecoin handling, and cache behavior
([`nautilus_core/PATCHES.md:45-116`](../../../nautilus_core/PATCHES.md),
[`PATCHES.md:177-328`](../../../nautilus_core/PATCHES.md),
[`PATCHES.md:411-450`](../../../nautilus_core/PATCHES.md)). The patch inventory is
not a reliable active-patch manifest when compared with the two active patches
summarized in [`nautilus_core/VENDORED_FROM.md:19-28`](../../../nautilus_core/VENDORED_FROM.md).
The upgrade script replaces the fork with `rsync --delete` and rebuilds a manager
artifact rather than proving the strategy runner against the new core
([`scripts/upgrade-nautilus-core.sh:57-105`](../../../scripts/upgrade-nautilus-core.sh)).

The Strategies repository also patches cached client factories and private provider
internals (`Nautilus_Strategies@1f40e1b:strategies/shared/sidecar_instrument_provider.py:34-37`,
`:448-454`).
These integrations increase upgrade cost and should not be part of the target.

## 4. NautilusTrader capability audit

Official NautilusTrader is designed around one `LiveNode` per process. Its public
configuration supports multiple clients, but multiple clients do not create
end-to-end strategy/account isolation. For this system, one node/process/account is
the smaller and safer topology.

Capabilities that NT-V3 should reuse instead of duplicating:

- native order, cancel, cancel-all, close and close-all strategy commands;
- native cache, portfolio and execution reconciliation;
- native strategy save/load hooks for algorithm-specific state;
- native risk states and pre-trade validation;
- native account routing with an explicit account/client binding;
- native pending-order balance and initial-margin reservation in current v2 code.

This audit pinned official upstream commit
`056f31ebd43d84df9a3afde2e58ef2167759d061`: one-node/process behavior is documented
at `nautilus_trader@056f31e:docs/getting_started/index.md:55-56`; the public risk and
account-selection contract at `docs/concepts/execution/index.md:186-237`; per-order
notional validation at `crates/risk/src/engine/mod.rs:1465+`; and cumulative initial
margin/pending balance checks at `crates/risk/src/engine/mod.rs:2641-2767` with
coverage around `crates/risk/tests/risk_engine.rs:7903+` and `:13598+`.

The official v2 risk engine cumulatively accounts for initial margin and pending
orders rather than checking only the current venue balance. It exposes a per-order
notional limit, not NT-V3's aggregate fixed-capital/gross-exposure policy. Native
parity can replace cross-strategy reservation machinery, but it cannot by itself
enforce the $400 deployable budget or aggregate $1,200 ceiling when profit remains
in the account. A minimal per-account budget/exposure gate remains unless a reviewed
sweep policy makes the physical balance itself the complete cap.

Upgrade position:

- current NT-V3 vendor: v1.224;
- latest stable 1.x line: v1.231;
- current v2 line at audit time: v2.0.0rc9 pre-release.

Do not put real money directly onto an RC migration. First replace private patches
with a thin public adapter and establish parity tests against the official wheel.
Then canary the final stable v2 release when available.

Official references:

- [Live trading concepts](https://nautilustrader.io/docs/latest/concepts/live/)
- [Live trading configuration](https://nautilustrader.io/docs/latest/how_to/configure_live_trading/)
- [Execution and native RiskEngine](https://nautilustrader.io/docs/latest/concepts/execution/)
- [Execution reconciliation](https://nautilustrader.io/docs/latest/concepts/execution/reconciliation/)
- [Official releases](https://github.com/nautechsystems/nautilus_trader/releases)

## 5. Target architecture

```text
                         read-only fleet view
                    ┌────────────────────────┐
                    │ Manager / monitoring DB │
                    └────────────▲───────────┘
                                 │
      ┌──────────────────────────┼──────────────────────────┐
      │                          │                          │
┌─────┴─────────┐         ┌──────┴────────┐         ┌──────┴────────┐
│ Strategy A     │         │ Strategy B     │         │ Strategy S11  │
│ one LiveNode   │         │ one LiveNode   │         │ one LiveNode  │
│ one trade key  │         │ one trade key  │         │ one Spot key  │
└─────┬─────────┘         └──────┬────────┘         └──────┬────────┘
      │                          │                          │
┌─────▼─────────┐         ┌──────▼────────┐         ┌──────▼────────┐
│ Futures acct A │         │ Futures acct B │         │ Spot account  │
│ $400, ≤3x      │         │ $400, ≤3x      │         │ $400, no lev. │
└─────┬─────────┘         └──────┬────────┘         └──────┬────────┘
      │                          │                          │
┌─────▼─────────┐         ┌──────▼────────┐         ┌──────▼────────┐
│ signed observer│         │ signed observer│         │ signed observer│
│ journal/recon  │         │ journal/recon  │         │ journal/recon  │
└────────────────┘         └────────────────┘         └────────────────┘
```

### 5.1 Immutable binding and mutable deployment state

Create one authoritative immutable identity binding, not another mutable copy of
strategy state:

```text
binding_id (immutable primary key)
strategy_id (stable identity; one ACTIVE binding by partial uniqueness)
account fingerprint / UID + environment (one ACTIVE binding by partial uniqueness)
pool_id and epoch_id (immutable for this binding)
account type: USDT-M Futures or Spot
expected position mode
account-model version
status: ACTIVE or TOMBSTONED
```

Keep rotations and operations outside that immutable row: append-only deployment
revisions hold the image/config and credential references; a small current-state row
holds mutable desired lifecycle state and limits. A deployment revision points back
to the binding and epoch. Reset or migration creates a new binding row after the old
row is closed/tombstoned; it never mutates historical account or epoch identity.

At startup the runner must authenticate, obtain signed account identity, and compare
it to this binding before enabling entries. A mismatch is a hard stop. The manager
and Telegram relay do not receive strategy trade keys.

“Per-account observer” is a logical accounting lane. Two deployments are possible:
(A) reuse the current single-account coordinator image once per account, or (B) add
one registry-driven process with independently bounded account lanes. Option A is
the initial recommendation: it preserves the current code and static secret-mount
model, isolates credentials/failures, and supports add/remove without a new dynamic
secret broker. Option B is only a later optimization if measured process cost
justifies its new concurrency and secret-loading complexity. In either case, prefer
a separate read-only key where Binance permits and grant no transfer/withdraw
authority.

### 5.2 Accounting

Preserve the proven spine:

- pool and epoch;
- signed snapshots and identity;
- raw income/trade/transfer evidence with venue identities and overlap ingestion;
- append-only journal and corrections;
- baseline and epoch close;
- wallet and margin reconciliation;
- explicit unknown economic type for unclassified Binance income;
- signed per-account performance and drawdown series.

Replace the settlement state machine with one account authority:

| State | Meaning | Entry behavior |
|---|---|---|
| `SETTLED` | signed wallet/margin and durable journal tie | eligible subject to native risk and desired state |
| `UNSETTLED` | fresh signed state is ahead of available source rows | block new entries, retry overlap, preserve exits |
| `BLOCKED` | identity, integrity, age, configuration, or persistent accounting contradiction | block entries and require review |

No query endpoint can prove that Binance has finished publishing rows. Therefore
`last_query_through` is a cursor, not a completeness watermark. Repeated mismatches
remain one unsettled episode anchored to the account evidence; they do not create
serial authorization windows. Fresh wallet and margin may be displayed as signed
account truth, while journal-derived PnL and deployable capital remain unavailable.

### 5.3 Risk and order handling

The physical controls are:

- fund each Futures account with $400;
- configure and verify isolated single-asset USDT margin, expected position mode,
  and maximum leverage 3x for every enabled symbol;
- enforce gross exposure as absolute open positions plus pending
  exposure-increasing orders across all symbols and hedge sides, using conservative
  prices and excluding valid reduce-only exits;
- cap that exposure using the exact equation below;
- do not make positive unrealized PnL deployable;
- reject Multi-Assets/Portfolio Margin and exclude the default 5,000 USDC from
  collateral, deployable capital and consolidated totals unless the user explicitly
  selects and reviews a USDC market;
- no manual or second-bot trading on a bound account;
- preserve protective exits when new entries are blocked.

The fixed-cap equation counts pending orders once:

```text
A = min($400, approved net contributed capital)
R = cumulative realized trade PnL + funding - fees since epoch start
U = signed unrealized PnL
E = max(0, min(A, A + R + min(U, 0)))
G = sum(abs(marked open-position notional))
    + sum(conservatively priced pending exposure-increasing order notional)

require G <= min($1,200, 3 × E)
```

Transfers affect `A`, not `R`; positive unrealized PnL and retained realized profit
do not increase `E`; valid reduce-only exits do not increase `G`. Native margin and
available-balance checks remain additional constraints. The journal must still tie
signed wallet and margin independently of this risk-budget equation.

Use one thin entry adapter around public NautilusTrader APIs. `ENTRY_INTENT` can
remain an append-only audit record keyed by client order ID, but it is no longer the
ownership authority. Client-order, venue-order, trade and fill identities remain
necessary for dedupe, recovery and audit.

The failure policy remains a user decision. The recommended minimum is to durably
queue exact client-order ID and economics locally/native before submit and replicate
asynchronously, so a central PostgreSQL outage is not a second execution authority.
If compliance requires synchronous central evidence, database unavailability must
explicitly block the entry rather than silently degrading to best effort.

Legacy ownership claims remain only while a shared-account epoch is active; an
exclusive account does not need them. Cross-strategy reservation machinery remains
until a pinned official core and every order path prove equivalent cumulative
pending-order and margin behavior. After parity, native RiskEngine may own venue
balance/margin reservation, but NT-V3 must retain a small per-account gate that
atomically measures open plus pending gross exposure against the dynamic fixed cap.
It can be removed only if an approved sweep policy makes the physical account
balance itself enforce the same limit.

### 5.4 Lifecycle and auto-remediation

One service owns desired-state transitions. The manager is the user-facing API; a
narrow supervisor may own Docker/container privileges. Telegram calls the manager
and never writes the registry or database directly.

```text
PROVISIONED → ATTESTING → HALTED ↔ RUNNING → REDUCING → HALTED/RETIRED
                          account guard: SETTLED / UNSETTLED / BLOCKED
```

Startup begins `ATTESTING`, disconnected from strategy execution, until durable
desired state, signed identity, native reconciliation and account authority are
loaded. `REDUCING` is the entry-blocked state when reduce-only exits must remain
available. `HALTED` is terminal only when the account is flat/orderless or verified
venue-native protection exists; native NT HALTED denies new submissions, including
strategy-managed reduce-only closes. If control state is unavailable with
unprotected exposure, do not start the entry strategy: alert and enter a separately
reviewed recovery path. Container restart policy handles process crashes but never
changes desired state. Kill-switch and drawdown actions are durable transitions,
not best-effort writes with cooldown masking.

Fleet kill is an audited fan-out of per-strategy transitions; it is never described
as atomic. Strategy removal is: block entries, keep/execute reviewed exit policy,
reconcile flat and orderless, revoke key, sweep funds, close epoch, stop container,
and tombstone the binding. Before stopping a node, classify every protective exit as
venue-native or strategy-managed. A strategy-managed exit requires an exits-only
running node until it is replaced by verified venue-native reduce-only protection.
An independent observer—not the retiring runner—must confirm flat and orderless
before key revocation or sweeping. History is never deleted.

### 5.5 Consolidated monitoring

The manager reads PostgreSQL only. It does not query or cancel directly through a
global Binance key. Show one row per signed account. Fleet totals may sum additive
USDT balances/PnL only when currency and as-of rules are explicit. Fleet health is
the worst state plus counts; it is never a synthetic global `HEALTHY` value.

Do not sum or average drawdown percentages, leverage ratios, or margin ratios. Display
the oldest as-of time and stale/missing account count. Current single-row selection
and unsigned equity aggregation need replacement
([`alembic/versions/012_accounting_journal.py:1618-1667`](../../../alembic/versions/012_accounting_journal.py),
[`nui/manager/routers/strategies.py:350-380`](../../../nui/manager/routers/strategies.py)).

Live drawdown uses cash-flow-adjusted marked equity: signed wallet plus signed
unrealized PnL, with deposits, withdrawals and transfers excluded and fees/funding
included. Store the timezone, session boundary, baseline and baseline-reset reason.
Realized-only wallet equity remains a diagnostic, not the live-loss authority. Spot
drawdown remains unavailable until complete inventory, opening cost basis and
transfer valuation are established.

## 6. Keep, simplify, and retire

| Disposition | Components |
|---|---|
| **Keep** | one process/container/node per strategy; pool/epoch; signed identity and snapshots; raw venue events; append-only journal/corrections; overlap ingestion; baseline/close; wallet+margin reconciliation; native NT cache/portfolio/risk/reconciliation; client/order/fill identity; desired-state latch; audit trail; per-account drawdown; historical readers |
| **Simplify** | accounting authority to `SETTLED/UNSETTLED/BLOCKED`; lifecycle separately to `ATTESTING/RUNNING/REDUCING/HALTED/RETIRED`; one lifecycle writer; one entry adapter; manager to DB-only monitoring; immutable image/config/credential binding; fleet commands to audited fan-out |
| **Stop writing for isolated-account epochs** | percentage/fixed virtual allocations; HOUSE/RESERVE as a virtual owner; cross-strategy ownership claims; HOUSE-to-strategy reclassification; funding allocation across strategies; virtual-wallet shadows; cross-strategy symbol leases and bootstrap claims; duplicated component/display reason state |
| **Retire after parity proof** | cross-strategy reservation/claim authority (retain one minimal per-account aggregate budget/exposure gate unless profits are swept); PG-to-execution recovery bridge; private core patches; sidecar monkeypatches; relay restart/kill writer; manager global Binance key; mutable bind-mounted product code; operational `latest` tags |
| **Retain for history only** | old shared-account tables, migrations, audit rows, and reports for closed legacy epochs |

`HOUSE` should cease to mean “an unknown strategy owner” for new exclusive accounts.
An unclassified Binance income type should remain as accounting suspense until its
economic classification is known.

## 7. Binance provisioning and key model

Binance documents programmatic sub-account creation, Futures enablement, API-key
creation, permissions, IP restrictions and universal transfer through its
Exchange Link/broker APIs. Availability is account-program dependent and cannot be
assumed for the current retail/demo master account.

Official references:

- [Binance API catalog](https://developers.binance.com/en/docs/catalog)
- [Exchange Link account APIs](https://developers.binance.com/en/docs/catalog/vip-and-institutional-exchange-link/api/rest-api/account)
- [API-key restrictions](https://developers.binance.com/en/docs/catalog/core-trading-wallet/api/rest-api/account)
- [Sub-account KYC restrictions](https://developers.binance.com/en/docs/products/kyc-saas/Faq)

Recommended initial mechanism:

1. Create and approve each sub-account manually in Binance until entitlement and
   API behavior are proven.
2. Enable only the required product (USDT-M Futures, or Spot for S11).
3. Create a unique trade/read key for the runner with withdrawal and transfer
   disabled and an IP allow-list where supported. Create an independently rotatable
   read-only accounting key if the account tier and key limits permit.
4. Store secrets in the existing secret store under strategy/account-specific
   references; store only references and the expected signed fingerprint in
   PostgreSQL. Rotation or revocation of either key must not silently rotate the
   other.
5. The live target is a physical $400 transfer from the master account under an
   audited operator action. If demo sub-accounts start with an unavoidable default
   balance, enforce exactly $400 as eligible capital and exclude the remainder; stop
   if the demo product cannot represent isolated collateral safely.
6. Verify signed account identity, position mode, leverage, flat positions and zero
   open orders before binding.
7. Automate provisioning only after the current master account's product entitlement,
   demo support, KYC constraints, and key-permission behavior are confirmed.

If automated rebalancing is later approved, first prove that this Binance account
tier can create a credential with the required transfer permission and no trading
permission. Only then use a separate treasury service/credential. “Transfer-only”
is a desired least-privilege property, not an assumed Binance guarantee. A strategy
trade key must never be allowed to withdraw or perform treasury transfers.

## 8. Compatibility and regression assessment

| Area | Compatibility risk | Required proof |
|---|---|---|
| Binance account model | sub-account/product entitlement may be unavailable, especially demo | documentary entitlement check, then separately approved manual canary |
| S11 | currently Spot long-only, not Futures | preserve a dedicated Spot account unless explicitly redesigned |
| Position mode | current Futures strategies may use hedging semantics | attest mode per account; block mismatch |
| Restart recovery | native recon restores venue orders/positions, not every algorithm indicator | preserve NT `on_save`/`on_load`; reconcile before start |
| Pending-order capital | native margin reservation lacks NT-V3's aggregate fixed-cap policy | official RiskEngine parity plus retained minimal per-account aggregate budget/exposure gate |
| Historical accounting | old epochs used virtual ownership | close, freeze and retain; never rewrite history into sub-accounts |
| Drawdown | transfers can look like PnL | exclude deposits/withdrawals/transfers from performance/HWM |
| Funding/fees | publication can lag wallet | overlap ingestion and `UNSETTLED`; no false completeness |
| Emergency actions | automatic flatten can increase loss | explicit policy; preserve protective exits by default |
| Consolidation | pool sums can hide stale/missing accounts | per-account rows, oldest as-of, stale counts, no averaged ratios |
| NT upgrade | private patches and RC behavior | public-adapter parity; pinned official stable; demo canary |

## 9. Industry comparison

The target follows established hosting patterns rather than inventing a new
orchestrator:

- Freqtrade recommends separate bot processes with separate configuration,
  databases, API ports and Telegram instances; shared configuration is modular but
  runtime state is isolated
  ([Freqtrade advanced setup](https://www.freqtrade.io/en/stable/advanced-setup/)).
- LEAN treats external account interference as unsafe: terminate, adjust the account,
  then redeploy; multiple live deployments use separate gateway instances/ports
  ([LEAN algorithm control](https://www.lean.io/docs/v2/lean-cli/live-trading/algorithm-control),
  [LEAN multi-deployment example](https://www.lean.io/docs/v2/lean-cli/live-trading/brokerages/interactive-brokers)).
- NautilusTrader supports client routing and rich in-process lifecycle/risk, but one
  LiveNode per process remains the robust isolation unit.

The common principle is an independently restartable execution unit with isolated
state and account authority, plus centralized read-only monitoring.

## 10. Fundamental decisions required before implementation

1. **Strict account exclusivity.** Recommended: a bound account may be used by one
   strategy/LiveNode only, with no manual trading and no second bot.
2. **S11 product.** Recommended: preserve S11 as Spot on a dedicated Spot account;
   do not silently convert it to Futures.
3. **Treasury policy.** Recommended: begin with read-only consolidated monitoring and
   manually approved transfers. Add a separate treasury service only if Binance
   proves a transfer-capable, non-trading credential for this account tier.
4. **Emergency policy.** Recommended: ordinary risk breach blocks new entries and
   entry orders while preserving protective exits. Market flatten is a separate,
   explicit break-glass policy.
5. **Fixed-capital behavior.** Recommended: physically fund $400 and cap Futures at
   $1,200 gross. Decide whether profits remain in the account but are non-deployable,
   or are periodically swept; do not recreate a general virtual-wallet system.
6. **Core-upgrade timing.** Recommended: first move to a thin public adapter and prove
   v1 parity; develop/test against official v2 separately; move real money only on a
   stable final release after demo parity.
7. **Pre-trade intent durability.** Recommended: require the client-order ID and
   exact economics to be durably queued before submission, preferably through native
   persisted order events or a minimal local outbox, then replicate asynchronously
   to PostgreSQL. Account ownership no longer depends on `ENTRY_INTENT`, so a central
   PostgreSQL outage need not become a second execution authority. Confirm whether
   compliance instead requires synchronous central persistence and fail-closed entry.
8. **Legacy cutover outage.** Recommended: approve one planned globally quiescent
   shared-account cutover—block all legacy entries, flatten/reconcile the entire
   cross-collateral account, and close its epochs before extracting capital. The
   only alternative is a separately reviewed residual collateral/margin proof for
   every remaining strategy, which is materially more complex and not recommended.

No architectural implementation should start until these decisions are confirmed
and the phased proposal is converted into a detailed, testable implementation plan.
