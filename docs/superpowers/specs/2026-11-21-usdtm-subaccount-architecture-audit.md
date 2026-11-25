# NT-V3 Binance sub-account architecture audit

**Date:** 2026-11-21
**Adversarial correction revision:** 2026-11-22
**Audit base:** NT-V3 `999254fdf76b5f88262421252af369d4aedebc31`; Nautilus Strategies `1f40e1b779cff9789bec382081040adf329f483e`
**Architecture-authority reconciliation:** 2026-11-25; restored from reviewed
authority commit `964fa955bed25995c0f820ac4dfae73fdf0ad632` and rebound to deployed
GitHub `main` `3af26a9536547dbe7df61ae0c9224a2eb4007546` (tree
`eb0387ac84b78b47710312c60dbd5a2a4be037ce`) without importing runtime history.
**Scope:** read-only architecture and code audit. No image build, database migration, deployment, restart, order action, account mutation, or production-code change was performed.
**Decision boundary:** the target decisions in section 10 were confirmed by the user
on 2026-11-21. A second code-level adversarial review of the consolidated plan and
the exact proposed upstream core was completed on 2026-11-22. The user approved the
corrected authority, settlement, capital, lifecycle, and release design, including a
temporary v1.224 exact-leg REDUCING backport and canary-calibrated source-finality
horizon. This document still does not authorize implementation, migration,
provisioning, funding, deployment, or live trading.
**Executable plan:**
[`2026-11-21-usdtm-subaccount-master-implementation-plan.md`](../plans/2026-11-21-usdtm-subaccount-master-implementation-plan.md)
is the single consolidated checklist; the earlier proposal is retained as a summary.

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

### Second-adversarial-review correction ledger

The consolidated plan at NT-V3 `902fc592227a5844fd1790db8d51c69c278e17a7`
was not implementation-ready. The following corrections are authoritative and
replace any conflicting earlier wording in this document or the retained proposal:

1. The runtime/bootstrap safety boundary precedes lifecycle and emergency work.
   Native REDUCING must be installed before connection, state publication, strategy
   callbacks, or any submission-capable path; every RiskEngine reset reapplies it.
2. The currently pinned v1.224 core and proposed upstream core have different
   REDUCING behavior. v1.224 uses unsafe aggregate-net direction for Hedge legs;
   upstream `056f31ebd43d84df9a3afde2e58ef2167759d061` validates an exact single
   position. The approved bridge is a narrow, temporary v1.224 exact-leg backport,
   never an adapter bypass or temporary ACTIVE state.
3. Physical exclusivity is a database invariant across strategy, pool, epoch,
   environment, account kind, and signed fingerprint. Duplicated manifest strings
   are not identity proof.
4. Settlement and execution attestations are immutable evidence revisions with exact
   generations, composite evidence references, and hashes. Boolean reconciliation or
   a pending-command count cannot authorize lifecycle promotion.
5. Binance exposes no authoritative income-publication-complete watermark. Positive
   compounding starts disabled; a demo canary measures publication lag and a separate
   approval selects a versioned finality horizon. Negative economics apply when
   durably observed.
6. Capital corrections reverse the original event's recorded disposition. They are
   not ordinary signed events after a clamp. Contributions, reductions, and profit
   sweeps are explicit treasury revisions bounded by signed usable collateral.
7. Model-v2 virtual-write retirement is installed and database-gated before any
   model-v2 canary or cutover activation.
8. Lifecycle recovery is reconcile-to-goal. Unchanged evidence never creates a new
   repair episode, lifecycle transition, order, or incident; ambiguous submissions
   retain one deterministic identity until conclusively reconciled.
9. Observer concurrency, account request weight, credential permissions, per-symbol
   leverage/margin mode, lock order, and downgrade refusal are release-gated system
   properties rather than runbook assumptions.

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
  ([Task 4.7 design, lines 31-58](https://github.com/neelmusic11/Nautilus_Trader_V3/blob/b2c79e457745ed876de48bdaf146c36ae6a3bb19/docs/superpowers/specs/2026-11-20-task47-entry-intent-source-settlement-design.md#L31-L58));
- signed wallet state could update before the corresponding Binance income rows were
  published, producing transient reconciliation breaks
  ([Task 4.7 design, lines 60-77](https://github.com/neelmusic11/Nautilus_Trader_V3/blob/b2c79e457745ed876de48bdaf146c36ae6a3bb19/docs/superpowers/specs/2026-11-20-task47-entry-intent-source-settlement-design.md#L60-L77)).

These Task 4.7 links are immutable forensic evidence from the preserved source
baseline. They are not files on current `main` and do not authorize importing its
unmerged migration or runtime implementation.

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
([shadow rollout:26-35](https://github.com/neelmusic11/Nautilus_Trader_V3/blob/b2c79e457745ed876de48bdaf146c36ae6a3bb19/docs/sys_docs/_forensics/accounting/phase4/2026-11-20-task47-shadow-observe-rollout.md#L26-L35)).
It also records the two deployed blockers: missing observe-mode intent evidence and
wallet/income source races
([offline repair handoff:74-83](https://github.com/neelmusic11/Nautilus_Trader_V3/blob/b2c79e457745ed876de48bdaf146c36ae6a3bb19/docs/sys_docs/_forensics/accounting/phase4/2026-11-20-task47-offline-repair-verification.md#L74-L83)).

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

The deployed Futures coordinator cycle on `3af26a9` is:

```text
Binance account observation + signed account identity
        ↓
validate pool/epoch eligibility and persist signed snapshot
        ↓
query income/trades through wall-clock now
        ↓
persist source events and query-end ingestion cursor
        ↓
rebuild/reclassify journal
        ↓
expected wallet + unrealized PnL comparison
        ↓
persist reconciliation result (no settlement writer on current main)
        ↓
legacy pool eligibility → reservation/lease reconciliation → component state
```

Source locations:

- account observation, signed identity, and pool acquisition: [`ops/accounting-coordinator/main.py:439-474`](../../../ops/accounting-coordinator/main.py);
- epoch selection and account-evidence eligibility: [`main.py:475-538`](../../../ops/accounting-coordinator/main.py);
- signed snapshot, income query, and ingestion-cursor persistence: [`main.py:540-574`](../../../ops/accounting-coordinator/main.py);
- journal append, attribution, and deterministic rebuild: [`main.py:595-643`](../../../ops/accounting-coordinator/main.py);
- reconciliation computation and persistence, with no settlement write: [`main.py:665-688`](../../../ops/accounting-coordinator/main.py);
- legacy lease/reservation reconciliation, daily baseline, and pool/component publication: [`main.py:689-747`](../../../ops/accounting-coordinator/main.py);
- deployed reconciliation equation and tolerance: [`reconciliation.py:16-81`](../../../ops/accounting-coordinator/reconciliation.py);
- protected snapshot persistence: [`repository.py:873-923`](../../../ops/accounting-coordinator/repository.py);
- protected journal append: [`repository.py:739-823`](../../../ops/accounting-coordinator/repository.py);
- income-event and query-end cursor persistence: [`repository.py:1060-1172`](../../../ops/accounting-coordinator/repository.py);
- journal read and reconciliation persistence: [`repository.py:1915-2013`](../../../ops/accounting-coordinator/repository.py);
- pool and component-state publication: [`repository.py:2015-2085`](../../../ops/accounting-coordinator/repository.py).

The deployed coordinator therefore proves reconciliation against the durable journal,
but it does not implement the proposed model-v2 settlement episode/revision authority.
Any query-end cursor remains ingestion progress, not venue publication completeness.

The database implements pools, epochs, snapshots, source events and watermarks in
revision 011; journal and reconciliation in 012; virtual allocations, intent and
reclassification in 014; reservations and symbol leases in 016; and epoch-owned
ingestion progress in 017/018. Canonical deployed `main` ends at 018. The unmerged
historical source-settlement revision 019 is reserved forensic evidence and is not a
current schema dependency. These migrations plus the coordinator accounting modules
contain substantial overlapping authority. The size is not itself a defect; the defect
is that several layers represent the same decision differently.

### 2.3 Requested path-by-path evidence

| Path | Current implementation | Audit conclusion |
|---|---|---|
| Entry submission | S1 constructs a `MarketOrder` directly (`Nautilus_Strategies@1f40e1b:strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py:1623-1691`); the reviewed S3/S4/S5/S6/S8/S11 paths call `prepare_fixed_capital_entry` and then native submit (for example `strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py:1638+`). | One public-NT entry adapter is desirable, but route/signal/sizing changes are out of scope. Prove all adapters before deleting the old seam. |
| Signed account identity | [`nui/sdk/venue_binance.py:523-554`](../../../nui/sdk/venue_binance.py) builds the Futures observation; Futures and Spot signed observations are handled at [`venue_binance.py:866-1048`](../../../nui/sdk/venue_binance.py). | Reuse this capability to attest immutable account/environment binding before entries. |
| Order ownership | Intent, client-order, venue-order, trade and fill IDs are joined through coordinator repository/attribution paths. | Keep them for audit, dedupe and recovery; stop using them to allocate ownership across exclusive accounts. |
| Funding, fees and realized PnL | Futures income is persisted and journaled before reconciliation in [`main.py:540-688`](../../../ops/accounting-coordinator/main.py); exact fill/funding attribution starts at [`attribution.py:158-242`](../../../ops/accounting-coordinator/attribution.py). | Keep raw events and account journal; delete cross-strategy split/reclassification only for isolated epochs. |
| Spot capital movements | Spot deposits, withdrawals, and universal/internal transfers are fetched and persisted at [`main.py:975-1067`](../../../ops/accounting-coordinator/main.py) and classified in [`ledger.py:184-205`](../../../ops/accounting-coordinator/ledger.py), [`ledger.py:349-380`](../../../ops/accounting-coordinator/ledger.py). | Preserve exact event identities; treat transfers as capital flows and prevent double counting with Futures income. |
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

The unmerged historical revision 019 attempted a 180-second `PENDING`/`STALE`
settlement window. That forensic design is safer than an immediate fail-open, but it
does not create a completeness guarantee and is not present on canonical `main`. A
newer signed snapshot or cursor can be obtained without a new income row, and the
historical design permitted a later mismatch to open another window
([Task 4.7 design:282-285](https://github.com/neelmusic11/Nautilus_Trader_V3/blob/b2c79e457745ed876de48bdaf146c36ae6a3bb19/docs/superpowers/specs/2026-11-20-task47-entry-intent-source-settlement-design.md#L282-L285)).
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
policy explicitly constrains it; the target compounding design retains this gate.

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
pool_id and epoch_id (immutable composite accounting domain)
signed account fingerprint / UID + environment (derived from the bound pool)
account type: USDT-M Futures or Spot (must match the pool)
expected account, position, and collateral modes
declared instrument universe and per-symbol leverage/margin policy hash
account-model version
status: ACTIVE or TOMBSTONED
```

An ACTIVE binding is unique by strategy, pool, epoch, and physical account identity.
`(epoch_id,pool_id)` is a composite foreign key to the accounting domain. The signed
fingerprint, environment, account kind, asset, and modes are not independently
trusted manifest fields; protected writers derive or compare them to the referenced
pool and signed evidence. A second strategy cannot bind the same pool or epoch under
a different fingerprint string.

Keep rotations and operations outside that immutable row. Append-only deployment
revisions hold image/config/artifact digests. Append-only credential revisions hold
only an immutable secret-version reference, expected permission mask, signed account
identity, and verification evidence—never secret material. Desired lifecycle, limits,
execution attestation, and settlement are separate append-only generations. Reset or
migration creates a new binding only after the old epoch is closed and binding is
tombstoned; it never mutates historical account or epoch identity. A downgrade must
refuse when authoritative model-v2 rows exist instead of deleting them.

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

Observer ownership is explicit. Exactly one ACTIVE observer may write a pool; an
optional deployment declared as STANDBY is passive and unhealthy if it writes. An
unexpected lock loser is not reported healthy. Per-account polling uses jitter,
bounded backoff, observed rate-limit headers, and a fleet request-weight budget. The
offline gate must prove worst-case steady state and restart-burst capacity before a
canary can start.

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

The authority is durable: one append-only settlement episode identifies binding,
pool, epoch, first observed contradiction/publication lag, and coverage-policy
version. Each evidence revision references the exact signed snapshot, reconciliation
run, journal checkpoint, endpoint/page coverage, source-as-of interval, and evidence
hash. Sequential venue reads are bracketed into one fenced evidence generation; a
mode, identity, order, position, or server-time change across the bracket invalidates
the generation rather than producing a synthetic atomic snapshot.

Source availability, snapshot freshness, ordinary publication lag, integrity
contradiction, and episode age are separate inputs. Publication lag remains stable
`UNSETTLED`; persistent contradiction or the configured maximum episode age escalates
once to `BLOCKED`. Recovery is an explicit reviewed revision. Retries with identical
evidence do not renew a timer, create another episode, or emit another incident.

Positive-profit finality is deliberately staged. Automatic positive compounding is
disabled for the first canary. The canary records observed publication delays and
coverage failures; a later user approval selects a versioned horizon and safety
margin. Until then, positive economics remain pending even when wallet equations tie.
Negative economics reduce authority as soon as they are durably observed. The system
does not claim exact source completeness where the venue exposes no such signal.

After approval, every positive source event records its venue economic-effective
time, first durable observation time, coverage-policy version, and evidence generation.
For an authoritative generation, define a trusted venue-time bracket and a maturity
cutoff equal to its closing server time minus the approved publication horizon,
safety margin, and maximum accepted clock skew. A positive event may leave
`pending_positive` only when its effective time is at or before that cutoff, it has
also remained durably observed through the policy's minimum stability dwell, every
required source page/gap check for the generation succeeded, and the account is
`SETTLED`. Missing/invalid source time never matures automatically. The capital
revision stores the exact cutoff and policy version it consumed.

A horizon-policy change re-evaluates every still-pending positive event under the
current approved policy; it never retroactively undeploys an applied event or silently
grandfathers a weaker horizon. Shortening the horizon requires the same explicit user
approval as enabling it. Late arrival, reordered pages, boundary equality, clock
skew, restart, replay, and policy-version changes are mandatory tests. `SETTLED` or a
compounding interval alone can never authorize an upward revision.

### 5.3 Risk and order handling

The physical controls are:

- begin each Futures epoch with an explicitly approved $400 capital base;
- configure and verify isolated single-asset USDT margin, expected position mode,
  and maximum leverage 3x for every enabled symbol;
- enforce gross exposure as absolute open positions plus pending
  exposure-increasing orders across all symbols and hedge sides, using conservative
  prices and excluding valid reduce-only exits;
- cap that exposure using the exact dynamic equation below;
- do not make positive unrealized PnL deployable;
- reject Multi-Assets/Portfolio Margin and exclude the default 5,000 USDC from
  collateral, deployable capital and consolidated totals unless the user explicitly
  selects and reviews a USDC market;
- no manual or second-bot trading on a bound account;
- preserve protective exits when new entries are blocked.

Compounding is one bounded scalar risk-ceiling policy per immutable
strategy/account/epoch binding, not a virtual wallet. The user controls whether it is
enabled and, per strategy, its interval, UTC anchor, maximum compounded capital,
maximum leverage (never above 3x), and hard gross-exposure maximum. No strategy may
self-increase these values. There is no inferred fleet default: every binding records
an explicit enabled/disabled choice. When enabled, revisions occur automatically;
enabling without all limits is invalid.

Positive economics become deployable only at the first durable `SETTLED` account
tie at or after the nominal interval boundary. The revision stores both nominal and
effective times. Missed intervals collapse into one catch-up revision, and the next
positive increase is not eligible until one full configured interval after the prior
positive revision's effective time; delayed settlement can never cause back-to-back
catch-up increases. A timer or successful query alone never proves source
completeness.

The transition is exact. `C_raw` is signed internal capital entitlement and
`C=max(0,min(hard_capital_maximum,C_raw))` is the policy ceiling before the signed
collateral constraint. Newly observed negative economics reduce `C_raw` immediately;
ordinary positive economics enter `pending_positive`. At an eligible, approved
finality interval, positive economics first recover a carried deficit, then increase
deployable capital to the hard maximum, and finally enter a retained but explicitly
nondeployable clamped bucket.

Every source event stores its ordered disposition components: immediate capital
delta, pending positive, deficit recovery, deployed positive, and clamped
nondeployable positive. A correction references that source lineage and reverses the
original components in reverse application order. Thus a correction first removes
still-pending or max-clamped profit before it can reduce deployed capital; a
correction of a previously applied loss restores that exact loss without waiting for
a compounding interval. Partial corrections consume a deterministic prefix of the
recorded reverse disposition. An unrelated equal loss remains an ordinary loss. This
prevents a max-clamped `+100` followed by its exact `-100` correction from incorrectly
reducing an unchanged $400 policy to $300.

Each event batch and each eligible interval—applied, empty, pending, or max-clamped—
advances an immutable journal/boundary checkpoint, so restart and replay cannot count
an event twice. The ledger stores finite fixed-precision amounts and exact correction
lineage; it never reconstructs disposition from the current aggregate balance.
Commission and funding use their economically effective signed amounts; unknown
currency, missing valuation, suspense, or an unresolved correction blocks an upward
revision.

The dynamic cap counts pending orders once:

```text
C_raw = signed append-only compounded-capital state
C = max(0, min(user hard capital maximum, C_raw))
U = signed unrealized PnL
E = max(0, C + min(U, 0))
G = sum(abs(marked open-position notional))
    + sum(conservatively priced pending exposure-increasing order notional)

require G <= min(user hard gross maximum, user leverage maximum × E)
```

The initial canary policy starts with `$400` capital and `$1,200` gross. Compounding can raise
both only within the explicit per-strategy hard maxima; retaining a permanent
`$1,200` hard maximum makes capital above `$400` non-deployable by design. Positive
unrealized PnL never raises `E`; negative unrealized PnL is an immediate haircut.
Valid reduce-only exits do not increase `G`. Native margin and available-balance
checks remain additional constraints. Admission also uses a signed usable-collateral
ceiling after existing margin, reservations, noneligible assets, and unknown treasury
movement. The implementation must prove that negative unrealized PnL is not counted
twice between `E` and the venue collateral projection. Policy entitlement can never
authorize more risk than the signed account can support.

Manual treasury movements are separate from compounding and use one predeclared
treasury window: enter `REDUCING`, cancel increases, reconcile flat/orderless, promote
to attested `HALTED`, record the expected asset/direction/amount/expiry, and attest
withdrawable cash before the user acts directly in Binance. After the transfer, the
observer must match and classify it, reconcile `SETTLED`, and create any approved
capital contribution/reduction revision before reactivation. A profit sweep is not
PnL and may leave the ceiling unchanged only when the pre- and post-transfer signed
cash/margin proofs support it. Unknown or unannounced movement blocks entries. Default
demo balances remain excluded baseline. A reset closes the old epoch and starts a new
policy/checkpoint stream; capital, PnL, and high-water marks do not silently carry over.

Every ceiling revision is append-only, idempotent, scoped to binding and epoch, and
fenced by policy version/hash plus the exact journal checkpoint. Order intent and
pending exposure admission share that revision fence under the existing pool/epoch
serialization primitive. Do not reuse the shared-account capital-adjustment function:
its STRATEGY/HOUSE transfer postings and allocation-cache rewrites would misclassify
earned PnL and recreate the virtual-wallet model. Reuse only its proven locking,
version/hash, watermark, and replay patterns. A downward revision cancels unfilled
exposure-increasing orders and retains their holds until cancellation or fill is
proven. Existing positions are not forcibly liquidated solely because the ceiling
fell; they remain entry-blocked/`REDUCING` with exact reduce-only exits available.
Compounding revisions never reset drawdown or loss state.

Pending gross exposure is an identity-deduplicated projection, not a sum of unrelated
counts. It covers HELD/SUBMITTING/SUBMITTED reservations, RiskEngine and ExecEngine
queues, both throttlers, execution-client tasks, cache inflight and pending-cancel
orders, emulated/bracket children, exec-algorithm spawns, ambiguous submissions,
venue regular/algo orders, and partial remainders. Stable client order identity plus
reservation/venue identity prevents double counting. Holds remain until fill,
cancellation, rejection, expiry, or reconciliation evidence conclusively releases
them. A mark-price move above the cap blocks increases and cancels pending increases;
it does not fabricate a policy revision.

Model-v2 does not reuse revision 016 reservations. Those rows require a legacy
strategy ownership claim and cross-strategy lease, so every revision 016 reservation,
claim, and lease writer is dispatched to model-v1 only and database-rejects a
model-v2 epoch. Before model-v2 activation, migration 021 supplies a smaller
account-owned admission hold keyed by binding, epoch, immutable request ID, and stable
client order ID. It has no allocation, HOUSE owner, ownership claim, or symbol lease.
Its monotonic states cover HELD, SUBMITTING, SUBMITTED, UNKNOWN_SUBMISSION, and
RELEASED, with append-only transition evidence. Holds participate in the pending
gross projection and remain until conclusive fill, cancellation, rejection, expiry,
or reconciliation evidence releases them.

Use one thin entry adapter around public NautilusTrader APIs. `ENTRY_INTENT` remains
append-only synchronous pre-entry evidence and a live/enforce admission prerequisite,
keyed by the stable client order ID. It is not the ownership authority or a substitute for native
order idempotency or reconciliation. In live/enforce mode, failure to persist the
exact ID, quantity, notional, and authority evidence blocks the new entry. In
shadow/observe mode, failure is logged and the observed submission remains unchanged.
Cancels, protective exits, emergency reductions, and retirement exits never depend
on `ENTRY_INTENT`. Restart never routes an unmatched intent automatically; native
order reconciliation and the stable client order ID remain authoritative. This
preserves current behavior
(`Nautilus_Strategies@1f40e1b:strategies/shared/strategy_capital.py:1072-1189,1281-1305`)
without adding an outbox or a second event system.

Legacy ownership claims remain only while a shared-account epoch is active; an
exclusive account does not need them. Revision 016 allocation, claim, reservation,
and lease machinery remains only for active model-v1/shared-account epochs and is
retained for their history. Model-v2 uses only the account-owned admission hold above.
Even after native RiskEngine parity, NT-V3 retains this small per-account gate to
atomically measure open plus pending gross exposure against the dynamic fixed cap.
This gate remains part of the target even when physical balance or treasury policy is
more restrictive.

### 5.4 Lifecycle and auto-remediation

One service owns desired-state transitions. The manager is the user-facing API; a
narrow supervisor may own Docker/container privileges. Telegram calls the manager
and never writes the registry or database directly.

```text
pre-binding bootstrap goal (not lifecycle)
    → ACTIVE binding at ATTESTING → HALTED ↔ RUNNING → REDUCING
    → ATTESTING → HALTED/RETIRED
      account guard: SETTLED / UNSETTLED / BLOCKED
```

The bootstrap goal and unbound pool authorize no trading or accounting and are never a
`PROVISIONED` binding state. The first binding lifecycle revision is `ATTESTING` only
after signed observer proof and atomic ACTIVE binding creation. Startup begins
`ATTESTING` with entry generation disabled; the execution client may
connect only for identity, reconciliation, cancellation, and exact exits until durable
desired state, signed identity, native reconciliation and account authority are
loaded. Every emergency, kill, drawdown breach, and retirement begins with one
durable `REDUCING` transition. It blocks entries and increases, cancels
exposure-increasing regular/algo orders, retains valid reduce-only protection while
flattening, and reconciles partial fills. `HALTED` is permitted only after a single
fenced attestation generation proves fresh signed account identity, zero positions,
zero regular/algo orders, successful native reconciliation, no pending submit/cancel/
close work, and zero position/open-order margin liability. Enqueue or HTTP success is
not proof. Delayed fee/funding journal rows may leave accounting `UNSETTLED`, but do
not prevent `HALTED` once execution is conclusively flat; they do prevent reactivation,
sweep, and epoch close until settled.

The runtime safety boundary is installed before this state machine is used. On the
pinned v1.224 core, RiskEngine starts ACTIVE and its native REDUCING check uses
aggregate net direction, which is unsafe for simultaneous Hedge legs. Before
lifecycle or emergency work, implement a narrow temporary backport of the pinned
upstream exact-position predicate. It admits only a logical reduce-only single order
whose command/order instrument and account match, whose cached order resolves to the
exact open PositionId, whose side opposes that leg, and whose quantity cannot cross
or flip it. Order lists remain denied. Binance Hedge payloads send the exact
`positionSide` and omit the venue wire `reduceOnly` field while preserving logical
reduce-only intent. The adapter never bypasses RiskEngine and never toggles ACTIVE.

Immediately after RiskEngine construction—and before connection, state publication,
reconciliation callbacks, actors, or strategies—the runner applies native REDUCING.
Every engine reset reapplies the durable desired state before submissions can resume.
The temporary patch is recorded with a source hash and parity suite, then removed
when the official upstream core supplies the equivalent behavior.

Native NT HALTED denies new submissions, including strategy-managed reduce-only
closes. There is therefore no venue-protection exception to the flat/orderless HALTED
predicate. If control state is unavailable, startup must apply native `REDUCING`/
`ATTESTING` before strategy callbacks or submission and may remain connected only for
reconciliation and exact exits; it must never inherit NT's default ACTIVE state.
Container restart policy handles process crashes but never changes desired state.
Kill-switch and drawdown actions are durable transitions, not best-effort writes with
cooldown masking.

The current fork's REDUCING checks aggregate net direction and can be unsafe for
hedge-mode legs. The temporary backport plus adapter must prove account, PositionId,
positionSide, opposite side, quantity, outstanding-exit leaves, and no-cross/no-flip
semantics before a Hedge-mode migration. The proof is serialized by
`(account,instrument,positionSide)` so two retries cannot independently close and
reverse the same leg.

Execution reconciliation produces a typed coverage attestation, not a success
boolean. It covers both Hedge legs, balances and liabilities, local risk/execution
queues, standard and safety throttlers, client tasks, cache inflight/cancel state,
emulator and exec-algorithm work, restored/lost and ambiguous submissions, and venue
regular/algo orders. Each category records completeness, as-of interval, count/hash,
and report health; `PARTIAL`, missing, timeout, `None`, or a crossed evidence
generation blocks promotion.

`HALTED` consumes one exact immutable execution attestation. `RUNNING` consumes one
atomic expected-generation CAS over the current binding, deployment, credential,
lifecycle, execution-attestation, settlement, capital-policy, and drawdown revisions.
It also requires no unknown treasury movement and an explicit terminal-latch reset.
No CLI, relay, runner, or container restart path may bypass this predicate.

Migration 021 persists each successful activation in an append-only
`strategy_running_authority_revisions` row containing composite foreign keys to the
exact lifecycle, deployment, execution and observer credential, execution-attestation,
settlement, capital-policy, drawdown, and treasury revisions. The protected function
appends that row and the RUNNING lifecycle generation atomically. Every admission hold
persists the selected running-authority revision and the same constituent FK tuple;
neither a boolean, aggregate generation, nor tuple hash without constituent FKs is
sufficient. Superseding any constituent invalidates the tuple and every new increase.

The base model-v2 migration creates an append-only `account_drawdown_revisions`
provider relation keyed by binding and revision and foreign-keyed to the exact
binding/pool/epoch and accepted settlement-revision domain. It begins empty. Capital
admission and lifecycle code are installed deny-only against that seam: an absent,
UNAVAILABLE, stale, or BREACHED revision denies entry and RUNNING. The later signed
drawdown task supplies the sole protected writer and integration proof. This ordering
allows the manager-only desired-lifecycle writer and native fail-close foundation to be
established before capital admission without inventing a permissive placeholder or a
circular dependency on the later drawdown implementation.

RUNNING is not a lifetime authorization token. Every exposure-increasing submit,
order list, modify/replace, emulator or bracket child, execution-algorithm spawn, and
recovered retry must consume a current model-v2 admission hold plus the exact current
authority-generation tuple. A protected database operation creates or advances the
hold only while those generations still satisfy the global activation predicate. In
the runner, one serialized runtime gate applies authority invalidations and performs
the final generation/hold check immediately before enqueueing the command into
RiskEngine; restored work is never automatically resubmitted around that gate.

If settlement becomes UNSETTLED/BLOCKED, signed collateral or capital falls below
authority, drawdown becomes unavailable/breached, treasury becomes unknown, identity
or modes drift, execution coverage becomes incomplete, or any consumed generation is
superseded, the runner fail-closes its effective native state to REDUCING under that
same gate and requests the manager's durable REDUCING transition. This local
fail-close is enforcement, not a second lifecycle writer: it cannot write desired
state or restore ACTIVE. Already admitted/inflight increasing commands retain their
holds and are cancelled or conclusively reconciled. Recovery requires a new
manager-owned RUNNING CAS and a newly consumed generation; no successful poll,
container restart, price recovery, or evidence refresh silently reactivates entries.

Emergency/add/upgrade/remove are durable reconcile-to-goal workflows using the
existing lifecycle revisions and command table, not a new workflow engine. On every
restart, REDUCING plus non-flat evidence resumes the same goal and deterministic
command/order identities. Terminal command exhaustion leaves REDUCING plus one
incident; it never marks the goal complete. Identical evidence causes bounded
backoff only—no new lifecycle revision, incident, order, settlement window, or
BROKEN/repaired loop. An ambiguous ACK becomes `UNKNOWN_SUBMISSION` and is queried by
the same client order ID before any retry.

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

Drawdown references the same settled cashflow cohort as capital authority. A wallet
movement without classified transfer/economic evidence makes drawdown unavailable,
blocks entries, and cannot itself fire a loss breach. Drawdown breach is a durable
manager-owned REDUCING goal and never automatically resets after price recovery.

All protected writers follow one documented advisory/row lock order: physical
account/pool, epoch, binding, lifecycle, capital-policy, then reservation/order
identity. Tests deliberately interleave these operations in both call orders. A
timeout or deadlock retry reuses the same request identity and never weakens the
activation predicate.

## 6. Keep, simplify, and retire

| Disposition | Components |
|---|---|
| **Keep** | one process/container/node per strategy; pool/epoch; signed identity and snapshots; raw venue events; append-only journal/corrections; overlap ingestion; baseline/close; wallet+margin reconciliation; native NT cache/portfolio/risk/reconciliation; client/order/fill identity; desired-state latch; audit trail; per-account drawdown; historical readers |
| **Simplify** | accounting authority to `SETTLED/UNSETTLED/BLOCKED`; lifecycle separately to `ATTESTING/RUNNING/REDUCING/HALTED/RETIRED`; one lifecycle writer; one entry adapter; manager to DB-only monitoring; immutable image/config/credential binding; fleet commands to audited fan-out |
| **Stop writing for isolated-account epochs** | percentage/fixed virtual allocations; HOUSE/RESERVE as a virtual owner; cross-strategy ownership claims; HOUSE-to-strategy reclassification; funding allocation across strategies; virtual-wallet shadows; cross-strategy symbol leases and bootstrap claims; duplicated component/display reason state |
| **Retire after parity proof** | cross-strategy reservation/claim authority (retain one minimal per-account dynamic budget/exposure gate); PG-to-execution recovery bridge; private core patches; sidecar monkeypatches; relay restart/kill writer; manager global Binance key; mutable bind-mounted product code; operational `latest` tags |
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

Treasury remains a direct user action in the Binance account. NT-V3 may observe,
classify, and require explicit acknowledgement of the resulting transfer, but it does
not create, approve, or execute treasury transfers. A strategy trade key must never
be allowed to withdraw or perform treasury transfers.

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
| Emergency actions | HALTED can strand exits; REDUCING can increase a hedge leg if identity is ambiguous | durable REDUCING first; cancel increases; exact reduce-only account/PositionId/side proof; fenced flat/orderless attestation before HALTED |
| Consolidation | pool sums can hide stale/missing accounts | per-account rows, oldest as-of, stale counts, no averaged ratios |
| Observer fleet | per-account polling multiplies IP/key request weight and restart bursts | jitter/backoff, rate-header telemetry, worst-case fleet budget, canary exit gate |
| Credentials | a secret reference can rotate to a different key or permission set | immutable secret-version reference plus signed identity and permission attestation |
| NT upgrade | temporary v1.224 exact-leg backport and other private patches can drift | exact upstream-semantic parity, patch manifest, pinned official stable, explicit patch removal, separate demo canary |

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

## 10. Confirmed architecture decisions

1. **Strict account exclusivity:** one bound strategy/LiveNode per account, with no
   manual trading and no second bot.
2. **S11 product:** preserve S11 as Spot on a dedicated Spot account; do not silently
   convert it to Futures.
3. **Treasury:** the user performs every treasury transfer directly in Binance.
   NT-V3 observes and classifies it but has no treasury execution credential.
4. **Emergency lifecycle:** every emergency enters `REDUCING`; only the sole lifecycle
   authority may promote a fenced, freshly attested flat/orderless account to
   `HALTED`.
5. **Capital:** start from the approved $400 base and support bounded per-strategy
   compounding at a user-configured fixed interval only after source-finality policy
   approval. The first canary runs with automatic positive compounding disabled and
   measures publication lag. Losses and negative unrealized PnL reduce admission
   conservatively. Corrections reverse original event disposition. Hard capital,
   signed collateral, gross, and leverage maxima are mandatory.
6. **Core upgrade:** isolate accounts and reduce adapters first on the current pinned
   core. Before lifecycle/emergency work, add the approved narrow v1.224 exact-leg
   REDUCING backport with upstream-semantic parity tests. Upgrade the full core last,
   after stable official NT and separate parity/demo proof, and remove the backport.
7. **Pre-trade intent:** preserve current synchronous semantics—live/enforce blocks a
   new entry if exact `ENTRY_INTENT` persistence fails; shadow/observe logs and
   continues; every exit path bypasses it. Add no new outbox during migration.
8. **Legacy cutover:** use one planned globally quiescent shared-account cutover,
   then activate isolated accounts sequentially. Do not implement residual shared-
   collateral extraction logic.
9. **Evidence authority:** execution and accounting promotions consume immutable,
   exact-generation attestations; booleans, counts, query-end cursors, enqueue success,
   HTTP success, and container state are never sufficient authority.
10. **Reactivation:** RUNNING is one manager-owned CAS over current identity,
    deployment, credential, execution, settlement, capital, drawdown, and treasury
    evidence. No component automatically re-enables after recovery.
11. **Write ordering:** model-v2 virtual-write retirement and database activation
    gate precede the canary and every model-v2 epoch activation.
12. **Operational ownership:** one ACTIVE observer writes each pool; duplicate writers,
    request-weight exhaustion, per-symbol mode drift, unknown external orders, and
    destructive downgrade are hard release blockers.

The two adversarial reviews add mandatory evidence and ordering gates rather than new
services: exact Hedge-leg reduce-only proof, one flat/orderless attestation generation,
durable settlement episodes, correction-aware bounded capital, complete pending
exposure, monotonic recovery goals, and model-v2 write retirement before activation.
The architecture is decision-complete for the implementation-plan rewrite. This
audit still authorizes no feature development, migration, provisioning, or live action.
