# Binance-Authoritative PnL and Rolling Strategy Virtual Wallets

## Status

Design and implementation audit completed on 2026-10-25. The design incorporates the operator decisions made in the preceding conversation. It does not authorize code deployment, container restarts, Binance mutations, or an accounting reset.

The audit covered:

- the running NT-V3 deployment and its exact mounted worktrees/images;
- the NT-V3 manager, SDK, PostgreSQL schema, reporting, risk and Telegram paths;
- the mounted `Nautilus_Strategies` runner, bridge, strategy configuration, sizing and reconciliation paths;
- the vendored NautilusTrader Portfolio, Position and OrderFilled contracts;
- relevant implemented-but-not-deployed branches and live database objects.

## Outcome

The displayed realized and unrealized PnL are not reliable account-level values and are not safe inputs to live sizing. The defect is not simply stale data from before a restart. The active bridge reads account-wide Nautilus Portfolio aggregates, labels the result with each runner's strategy ID, and the manager then treats those rows as strategy-specific and sums them. A restart can change which duplicated snapshot is newest, but it cannot correct the accounting model.

The correction is a Binance-authoritative, epoch-scoped account ledger plus independent rolling strategy virtual wallets. Binance remains the authority for account headline PnL and wallet balances. Strategy wallets are an internal allocation and attribution layer whose totals, together with explicit HOUSE accounts, must reconcile to Binance before new risk may be opened.

The audit refreshed Binance and the database rather than relying on the earlier screen values. At **2026-10-25 16:21:33 UTC**, the signed Futures account read reported:

- wallet balance: **4946.112 USDT**;
- margin balance: **4944.237 USDT**;
- current unrealized PnL: **-1.875 USDT**;
- realized PnL from the approved cutoff through the latest returned income event: **-53.888 USDT**, composed of -56.553 REALIZED_PNL, +9.229 FUNDING_FEE and -6.564 COMMISSION across 879 events.

At essentially the same time, the manager's active latest-per-strategy core-snapshot aggregation totalled **-206.437 USDT realized** and **-17.948 USDT unrealized** across six runner rows whose timestamps ranged from 16:18:07 to 16:21:02 UTC. The earlier screen values of approximately -195.030/-36.280 had already changed, but the defect remained: the manager was combining independently timed, mislabelled shared-account projections rather than one current Binance account value.

Both current strategy-level sources identify **S5 ElliotV5HO 30m** as the largest loss contributor since the approved cutoff. The NT-core closed-position ledger reported S5 **-37.728 USDT**, S3 **-20.979 USDT**, and S8 **+4.642 USDT**. The `live_trades` journal agreed on S5 and S3 but reported S8 **+31.210 USDT**, demonstrating that even strategy-level sources do not yet form one reconciled book. S5 is therefore the supported answer for largest loss contributor, while every exact contribution remains provisional until fees, funding and unattributed exchange activity are reconstructed into the new epoch ledger.

## Approved Design Decisions

The following decisions are settled and must not be reopened during implementation unless new evidence proves the design impossible or unsafe.

1. Binance is authoritative for account-level wallet and PnL truth.
2. Futures headline realized PnL for an accounting epoch is the sum of Binance `REALIZED_PNL`, `FUNDING_FEE`, and `COMMISSION` income events in that epoch.
3. Futures headline unrealized PnL is Binance `totalUnrealizedProfit` from the current signed account snapshot.
4. Every explicit accounting reset reads the actual Binance wallet balance. No live or demo capital amount such as 5000, 400, or another fixed value may be used as the account baseline.
5. Spot and USDT-M Futures use separate pools, epochs, reserves and reconciliation states. A consolidated view may be shown only as a clearly labelled sum of the two pools.
6. The Futures reset baseline is the current `walletBalance` of the `USDT` row in Binance Futures `assets[]`, under verified Single-Asset Mode. The Spot deployable baseline is USDT free plus locked USDT; non-USDT assets remain visible in HOUSE/UNALLOCATED_ASSETS and are not strategy capital.
7. Each strategy has an independent rolling virtual wallet. Realized net PnL compounds immediately into that strategy's next sizing decision.
8. Positive unrealized PnL does not increase deployable capital. Negative unrealized PnL reduces risk headroom.
9. Fees belong directly to the strategy that owns the fill. Funding is attributed from signed LONG/SHORT leg exposure at the funding timestamp; missing ownership or an unprovable venue-versus-leg difference goes to HOUSE/UNATTRIBUTED.
10. Strategies cannot consume one another's wallet. Unallocated capital remains HOUSE/RESERVE.
11. Strategy allocations are percentages of the actual pool wallet captured at reset. Allocation totals may be less than or equal to 100%; a total above 100% blocks startup/reset.
12. A strategy wallet at or below zero blocks new or increasing exposure but remains visible and may still reduce or exit positions.
13. Mid-epoch allocation changes are explicit audited capital transfers. They never rewrite past PnL or the opening allocation.
14. Deposits, withdrawals and internal Binance transfers are capital movements assigned to HOUSE/RESERVE, not trading PnL, unless an explicit strategy capital transfer is recorded.
15. New and increasing orders require a central atomic capital reservation. Reductions and exits do not.
16. When accounting, balance, reconciliation or reservation state is unavailable or stale, new/increasing orders fail closed; reductions and exits remain available.
17. A normal process or container restart resumes the same accounting epoch. Only an explicit operator accounting reset creates a new epoch.
18. A normal new epoch requires the relevant pool to be flat with no pending orders. Reset is an audited operator action.
19. Binance Hedge Mode remains enabled for USDT-M Futures. Opposite LONG and SHORT legs for the same symbol remain supported and independently attributable.
20. Live/demo `initial_equity` must not be a capital source. It remains valid only for backtests and simulations. Live/demo configuration uses `capital_allocation_pct` and the current Binance-derived epoch baseline.
21. Accounting is computed with decimal arithmetic. Strategy postings are carried to three decimal places; sub-0.001 USDT residuals are posted to HOUSE/ROUNDING. A remaining reconciliation difference of 0.001 USDT or more is a break.
22. The risk day follows one configured deployment-local IANA timezone. Setup detects the server timezone and lets the operator confirm or override it. Timestamps are stored in UTC; local midnight determines the daily boundary with daylight-saving rules where applicable.
23. The current account era is reconstructed from the approved cutoff `2026-10-22 19:11:53 UTC`. It is marked reconstructed, and dynamic sizing remains disabled until the reconstruction ties exactly within the approved tolerance.

## What Exists Today

### Runtime provenance

The running manager image reports revision `f16dc3d` from the NT-V3 worktree `codex/universal-reconciliation-identity-repair-integration`. Strategy containers bind-mount the `Nautilus_Strategies` worktree `codex/universal-reconciliation-identity-repair-routing-integration`. The edit checkouts at `/home/neelesh/NT-V3` and `/home/neelesh/Nautilus_Strategies` are not, by themselves, proof of deployed behavior.

### Capability audit

| Capability | Current status | Audit conclusion |
|---|---|---|
| Signed Binance Futures wallet/uPnL read | Implemented in `nui/sdk/venue_binance.py` using `/fapi/v2/account` | Reuse as account snapshot input; it currently converts Decimal values to float at the API boundary and is telemetry only. |
| Signed Binance Spot wallet read | Implemented using `/api/v3/account` plus public pricing | Reuse raw USDT balances; do not treat marked non-USDT holdings as deployable strategy cash. |
| Futures income history | Not implemented in the helper | Add `/fapi/v1/income` ingestion with overlapping idempotent backfill. |
| Nautilus Hedge Mode | Implemented and active for S3/S4/S5/S6/S8 | Retain. LONG and SHORT legs are distinct; `use_reduce_only=False` is expected for Binance Hedge Mode. |
| Nautilus fill identity | Implemented | `OrderFilled` provides trade ID, position ID and commission and is suitable for initial ownership association. |
| Core per-strategy open-position filtering | Implemented | Useful for local risk/position management, but it does not make Portfolio aggregate PnL strategy-scoped. |
| Core Portfolio aggregate PnL | Implemented at venue/account scope | `realized_pnls()` and `unrealized_pnls()` call the cache with `strategy_id=None`; do not publish these values as strategy PnL. |
| Core portfolio/account snapshot tables | Implemented and populated | Preserve as diagnostic engine projections, not account headline or capital authority. Latest account rows were not usable wallet truth and some contained zero balances. |
| Strategy closed-position ledger | Implemented and populated | Useful attribution evidence, but it does not include a reset epoch and is not complete exchange cash accounting. |
| `verified_realized_pnl(...)` SQL function | Installed live | Useful journal validation. It derives trade PnL; it is not Binance income truth and has no reset epoch. |
| `strategy_capital_pnl_summary(...)` SQL function | Installed live but not consumed by the active manager/relay | It still uses fixed `strategies.initial_equity`, all matching `live_trades`, and a hardcoded `Asia/Dubai` day. It is not the rolling wallet design. |
| Separate PnL-integrity release branch | Implemented but not in the active runner/manager lineage | It improves journal verification and defines a realized-only helper, but the runner helper is not called by strategies and still begins from fixed `initial_equity`. Do not mistake branch presence for deployment. |
| Funding table | Schema and uniqueness guard exist | Live row count was zero. Nautilus futures funding events do not currently populate it. |
| Strategy restart drawdown baseline | Schema/code installed | This records the first valid equity snapshot after a guarded restart for kill-switch drawdown. It is not a Binance wallet baseline, PnL reset, accounting epoch or strategy wallet. Live event row count was zero at audit time. |
| Terminal kill latch | Implemented and active | Preserve as a safety control; unrelated to account epochs and capital ownership. |
| Daily loss boundary | Implemented in several paths | Runner services use UTC; reporting includes hardcoded Asia/Dubai cases. There is no single persisted deployment IANA timezone. |
| Risk-state persistence | Code/table exist | Fleet configuration leaves it disabled and the live table was empty in the earlier inspection. It does not supply accounting persistence. |
| Central reservation | Absent | Existing order-size and risk caps are local/static and cannot prevent multiple containers from allocating the same account cash concurrently. |
| Accounting epoch/reset | Absent | Normal restarts can resume journal history, but no object defines which Binance account era belongs to the displayed PnL. |
| Rolling strategy wallet | Absent | Strategies use fixed initial equity, current account NLV, today's realized journal PnL, or volatile local tallies depending on strategy. There is no common durable contract. |
| Account-to-ledger reconciliation gate | Partial | Position/order reconciliation and a warning-level accounting drift report exist. They do not tie Binance wallet/income to strategy plus HOUSE and do not block entries at 0.001 USDT. |
| Old capital pool schema | Removed | `capital_pool_log` was unused and deliberately dropped. Do not resurrect it as the new accounting system. |

### Proven root cause of the displayed PnL defect

The active strategy bridge calls account-wide Portfolio methods and then inserts the result with the local runner's strategy ID:

- mounted `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`, `_publish_core_portfolio_snapshot`;
- vendored `nautilus_core/nautilus_trader/portfolio/portfolio.pyx`, where both aggregate methods use `strategy_id=None`;
- active `nui/manager/routers/reports.py`, where the latest core row is selected per strategy and totals are summed.

The resulting chain is:

```mermaid
flowchart LR
    B["Shared Binance account"] --> N["Nautilus Portfolio account aggregate"]
    N --> R3["S3 runner stamps S3"]
    N --> R5["S5 runner stamps S5"]
    N --> R8["S8 runner stamps S8"]
    R3 --> DB["nt_core_portfolio_snapshots"]
    R5 --> DB
    R8 --> DB
    DB --> SUM["Manager selects latest per strategy and sums"]
    SUM --> BAD["Duplicated headline PnL"]
```

This also explains why the number can look old or jump after restart: each runner publishes at a different time, so the dashboard combines different account-wide snapshots. The database contained no pre-reset rows for the inspected period; the main fault was duplicated and mislabelled current/shared values, not merely old rows surviving a restart.

Key evidence anchors from the audited revisions are:

| Evidence | Location |
|---|---|
| Active bridge stamps account-wide Portfolio maps with the runner strategy ID | mounted `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:4899-4945` |
| Core aggregate PnL explicitly loads positions with `strategy_id=None` | `nautilus_core/nautilus_trader/portfolio/portfolio.pyx:866-923` |
| Active manager prefers latest core PnL per strategy and then totals rows | deployed-revision `nui/manager/routers/reports.py:104-160` and capital-summary endpoint |
| Signed Futures account helper exposes wallet, available balance and `totalUnrealizedProfit` | `nui/sdk/venue_binance.py:749-815` |
| Strategy day boundary is explicitly UTC | mounted `Nautilus_Strategies/strategies/shared/daily_kill.py:36-61` |
| Live strategy YAMLs still allocate fixed `initial_equity: 400.0` | S3/S4/S5/S6/S8/S11 deployed strategy configuration files |
| Restart baseline is tied to a first `equity_snapshots` row, not Binance wallet | `postgres/init/57_restart_drawdown_baselines.sql` |
| Portfolio projection schema has no epoch or reservation identity | `postgres/init/53_nt_core_portfolio_projection.sql` |

### Strategy attribution limitation already in the bridge

Binance Hedge Mode separates LONG and SHORT, but Binance still aggregates all same-side quantity for an account and symbol into one broker leg. The active bridge therefore treats the newest `(symbol, direction)` journal row as the owner and closes an older strategy row with `cross_strategy_duplicate_owner`. It assigns venue uPnL only when one strategy row's quantity and entry price exactly match the full venue aggregate.

This behavior is safe against double-counting but cannot represent two strategies simultaneously owning portions of the same symbol and same side. The first implementation of the new capital system will retain one exclusive strategy owner per `(pool, symbol, position_side)` while allowing the opposite side to have a different owner. This makes realized compounding and Binance reconciliation exact. Shared same-side virtual lots are a possible later extension, but they cannot provide component-by-component Binance realized/uPnL parity because Binance realizes against the account-side aggregate basis.

## Architecture Options Considered

### Option A — Patch the dashboard only

Read Binance account summary directly for the two headline cards and keep current strategy journal/sizing logic.

This quickly removes the visible duplication but leaves old-history carryover, missing funding, fixed strategy capital, restart resets, and multi-container over-allocation. It is suitable only as an emergency containment patch.

### Option B — Let every strategy maintain its own wallet

Each runner would ingest its fills and calculate its own capital.

This improves local attribution but creates multiple writers for shared Binance cash, races between entry decisions, duplicated funding/cash-flow ingestion, inconsistent restarts, and no atomic protection against consuming the same reserve. It is rejected.

### Option C — Central account ledger with strategy subaccounts

A single accounting coordinator ingests Binance truth into an epoch-scoped ledger. PostgreSQL provides atomic reservation operations. Runners read only their own projected wallet and reserve capital before entry.

This is the selected design because it separates account truth, strategy attribution and capital authorization while maintaining one conservation equation.

## Selected Architecture

### Components

1. **Accounting coordinator** — one active writer per Binance account pool. It polls signed Binance REST with overlap, consumes user-stream/fill events where available, deduplicates events, maintains watermarks, attributes economics and performs reconciliation. A PostgreSQL advisory lock prevents split-brain writers.
2. **Append-only accounting journal** — stores raw venue event identity separately from immutable postings. Corrections are compensating entries, never updates to historical amounts.
3. **Strategy wallet projection** — a rebuildable projection of opening allocation, transfers, realized trading PnL, fees, funding, current downside uPnL, deployed capital, active reservations and available capital.
4. **Transactional reservation API** — PostgreSQL functions acquire row locks and atomically create, consume, adjust or release reservations. Runners cannot authorize an entry from an in-memory balance alone.
5. **Runner capital client** — obtains the strategy snapshot, requests a reservation using the order-intent ID, and passes the approved budget into existing strategy-specific quantity logic. Exit/reduce paths bypass entry reservations.
6. **NUI/Telegram read model** — displays Binance account headline, strategy virtual wallets and reconciliation state as separate concepts.

```mermaid
flowchart TB
    BIN["Binance signed REST + user data"] --> COORD["Accounting coordinator"]
    COORD --> RAW["Idempotent venue events"]
    RAW --> POST["Append-only journal postings"]
    POST --> ACCT["Pool/account projection"]
    POST --> STRAT["Strategy + HOUSE wallet projections"]
    ACCT --> RECON["0.001 USDT reconciliation gate"]
    STRAT --> RECON
    RECON -->|healthy| RES["Atomic capital reservations"]
    RECON -->|stale or broken| BLOCK["Block new/increasing exposure"]
    RUN["Strategy runner"] --> RES
    RES -->|approved budget| RUN
    RUN -->|order/fill identity| COORD
    ACCT --> UI["NUI / Telegram"]
    STRAT --> UI
    RECON --> UI
```

### Source-of-truth hierarchy

| Question | Authority |
|---|---|
| Current Futures wallet, margin and uPnL | Signed Binance Futures account response |
| Futures realized PnL since reset | Epoch-filtered Binance income events for REALIZED_PNL + FUNDING_FEE + COMMISSION |
| Current Spot USDT cash | Signed Binance Spot balance |
| Spot realized trading PnL | Epoch-scoped attributed fills and cost-basis ledger, reconciled to Spot USDT cash flows |
| Which strategy owns a fill | Submitted order intent/client order ID, venue order ID, trade ID and position side |
| Strategy realized wallet | Immutable attributed journal postings in the active epoch |
| Available entry capital | Transactional strategy projection minus commitments, reservations and downside uPnL |
| Engine diagnostics | Nautilus core snapshots and closed-position ledger |

Core snapshots remain valuable diagnostics. They must no longer override Binance account headline fields or be summed as if they were independent strategy accounts.

## Data Model

Names may be adjusted to repository conventions, but the responsibilities and uniqueness rules are required.

### `accounting_pools`

One row for Spot USDT and one for USDT-M Futures per Binance account/mode. Stores the stable pool identifier, venue/account fingerprint, mode, currency and current health state. Phase 1 requires Binance Futures Single-Asset Mode; Multi-Assets Mode blocks reset/startup because it needs a different multi-collateral ledger.

### `accounting_epochs`

Stores:

- epoch UUID and pool ID;
- state: `PREPARING`, `RECONSTRUCTING`, `ACTIVE`, `BLOCKED`, `CLOSED`;
- immutable `is_reconstructed` flag and reconstruction method;
- reset/reconstruction cutoff in UTC;
- actual Binance baseline wallet amount;
- signed account snapshot reference/hash;
- persisted IANA risk timezone;
- allocation configuration hash;
- actor, reason and timestamps;
- reconstruction method and tie-out evidence.

There is at most one non-closed epoch per pool. A normal restart never creates a row.

### `venue_account_events`

Stores the raw normalized economic event with full venue precision, source endpoint, exchange identifiers, event/effective timestamps, ingestion timestamp and payload hash. Unique keys are source-specific; examples include `(pool, symbol, trade_id)` for trades and the Binance transaction identity for income. Polling always overlaps the last watermark, relying on these keys for idempotency.

### `accounting_journal_events` and `accounting_postings`

An event is the immutable explanation; postings allocate its amount among a strategy or HOUSE account and an economic component:

- `OPENING_ALLOCATION`
- `CAPITAL_TRANSFER`
- `TRADE_REALIZED_PNL`
- `COMMISSION`
- `FUNDING`
- `DEPOSIT`
- `WITHDRAWAL`
- `POOL_TRANSFER`
- `ROUNDING`
- `UNATTRIBUTED`
- `CORRECTION`

All strategy postings are truncated toward zero to 0.001 USDT. The exact residual is posted to HOUSE/ROUNDING so the event remains conserved. Raw venue values retain full precision.

### `strategy_capital_accounts`

One strategy subaccount per epoch plus explicit HOUSE subaccounts:

- `HOUSE/RESERVE`
- `HOUSE/UNATTRIBUTED`
- `HOUSE/ROUNDING`
- `HOUSE/UNALLOCATED_ASSETS`
- `HOUSE/RECONCILIATION`

Each row records the opening percentage, opening amount and lifecycle state. Balances are projections from postings, not manually overwritten counters.

### `strategy_position_claims`

Claims `(pool, symbol, position_side)` for one strategy while exposure or an entry order exists. It also records order-intent, client-order, venue-order, trade and NT position identifiers. LONG and SHORT are separate claims. Phase 1 rejects a new same-side claim by a different strategy and allows reductions/exits by the existing owner.

This replaces the current after-the-fact “newest owner wins” accounting behavior with a before-entry invariant.

### `strategy_inventory_lots`

Spot purchases create strategy-owned inventory lots with base quantity, USDT cost basis, attributed fees, order/trade identity and remaining quantity. Pre-epoch non-USDT holdings are never adopted into a strategy lot automatically; they remain HOUSE/UNALLOCATED_ASSETS. Spot sales consume only the owning strategy's lots under one deterministic weighted-average cost-basis policy. The projection supplies open committed capital and marked uPnL while the Binance balance reconciliation independently proves every base-asset quantity.

### `capital_reservations`

Stores reservation UUID, epoch, strategy, order-intent ID, `reservation_asset`, native `held_quantity`, native `committed_quantity`, separately timestamped USDT risk valuations, state, timestamps, whether Binance already reflects the collateral/inventory lock, and linked venue order/fill IDs. States are `HELD`, `SUBMITTED`, `PARTIALLY_FILLED`, `FILLED`, `RELEASE_PENDING`, `RELEASED`, `EXPIRED_BLOCKED`.

Futures and Spot-buy reservations are denominated in USDT. A Spot sell locks the owned base asset (for example BTC) in native quantity so two exit orders cannot sell the same inventory. The USDT valuation of a base-asset lock is used only for risk/display and never replaces the native-quantity conservation check.

A timeout never releases capital merely because time elapsed. The coordinator first proves that no live venue order or fill can still consume it. This prevents a runner crash or delayed fill from funding the same capital twice.

The two monetary buckets are mutually exclusive for each unit of capital:

| Transition | Held quantity | Committed quantity | Admission effect |
|---|---:|---:|---|
| Reservation approved, order not submitted | Full approved requirement | 0 | Subtract once from strategy and physical pool headroom. |
| Order submitted, no fill | Full approved requirement | 0 | Still subtracted once; mark whether Binance open-order margin now reflects it. |
| Partial fill | Requirement for unfilled remainder | Requirement for filled position | Move capital atomically between buckets; never count both for the same quantity. |
| Full fill | 0 | Actual position requirement plus retained buffer | Position remains committed until reduction/exit is venue-confirmed. |
| Cancel/reject with no fill | 0 only after terminal venue proof | 0 | Release after overlapping fill backfill. |
| Quantity increase/amend | Acquire additional held amount before venue amend | Existing filled commitment | Reject amend if either strategy or pool ceiling fails. |
| Quantity decrease/amend | Retain until venue confirms lower open quantity | Existing filled commitment | Release only the proven reduction. |
| Partial/full exit | Any separate exit order is safety-exempt | Reduce only after fill/position proof | Exit never needs new entry capital. |
| Leverage/margin change | Recalculate requirement atomically | Updated requirement | Any increase requires headroom; uncertainty blocks new risk. |

For USDT-denominated reservations, `held_quantity + committed_quantity` is the one capital-occupancy value used by the strategy projection. Pending orders, active reservations and open positions are views of these buckets, not additional amounts to subtract. For base-asset Spot sells, the same sum is checked against the strategy's remaining native inventory; it is not subtracted from USDT cash a second time.

### `account_reconciliation_runs`

Stores every comparison, source freshness, expected and observed amounts, difference, status, evidence watermarks and whether entry authorization is enabled. Existing `reconciliation_log` may link to this record, but a dedicated typed run is preferable to embedding money values only in JSON.

## Accounting Rules

### Account headline

For Futures epoch `E`:

```text
realized_pnl(E)
  = sum(REALIZED_PNL income)
  + sum(FUNDING_FEE income)
  + sum(COMMISSION income)

unrealized_pnl(now)
  = Binance totalUnrealizedProfit
```

Commission values are normally negative and are not subtracted a second time. Other Binance income types are ingested and classified explicitly; they may affect wallet reconciliation but do not silently enter the approved realized-PnL headline.

Expected Futures wallet:

```text
baseline_wallet
+ epoch realized_pnl
+ non-PnL deposits/withdrawals/transfers/adjustments
= expected current wallet
```

Expected margin balance is expected wallet plus current Binance unrealized PnL.

The baseline source is specifically the `walletBalance` field of the `USDT` object in the signed Futures account `assets[]` array. The existing helper's aggregate `totalWalletBalance` is not accepted as the epoch baseline because in Multi-Assets Mode it may include converted value from other collateral assets. Phase 1 verifies Single-Asset Mode and refuses activation otherwise.

For Spot, the account headline realized value is computed from epoch fills with a deterministic weighted-average strategy cost basis and direct fees. USDT cash movement is reconciled separately so deposits and transfers never become trading profit.

Spot reconciliation is asset-aware rather than a wallet-only equation:

- expected USDT cash equals opening USDT plus the quote-currency legs of all buys/sells, USDT-denominated fees and non-PnL USDT cash movements;
- expected quantity for every non-USDT asset equals opening HOUSE quantity plus strategy buys, sells, base-asset fees and non-PnL asset movements;
- strategy inventory lots explain post-epoch trading inventory; unmatched quantity remains HOUSE/UNALLOCATED_ASSETS or HOUSE/UNATTRIBUTED;
- marked inventory value and uPnL are display/risk projections and do not masquerade as USDT cash.

### Strategy rolling wallet

For strategy `S`:

```text
realized_wallet(S)
  = opening_allocation(S)
  + audited capital transfers(S)
  + attributed trade realized PnL(S)
  + attributed funding(S)
  + attributed commissions(S)
  + explicit corrections(S)
```

Commissions are signed postings; no additional subtraction is applied after they enter the formula.

```text
downside_adjusted_capital(S)
  = realized_wallet(S) + min(current_unrealized_pnl(S), 0)

deployable_capital(S)
  = max(
      0,
      downside_adjusted_capital(S)
      - sum(USDT reservation.held_quantity + reservation.committed_quantity)
      - configured_safety_buffer(S)
    )
```

Positive uPnL is shown in marked equity but is excluded from deployable capital. A negative wallet or exhausted headroom blocks new exposure and never hides or clamps the displayed loss.

Every reservation must also pass a pool-wide physical-collateral ceiling in the same transaction:

```text
physical_headroom(pool)
  = fresh Binance available collateral
  - protected HOUSE/RESERVE minimum
  - approved holds not yet reflected by Binance
  - uncertain/delayed-fill commitments
  - configured pool safety buffer
```

The admitted amount is bounded by both strategy deployable capital and physical pool headroom. Submitted orders or positions already reflected in Binance available collateral are not subtracted twice. A negative HOUSE balance, physical collateral shortfall, stale Binance snapshot, or uncertainty about whether venue collateral reflects a commitment blocks the whole pool for new/increasing exposure.

### Dynamic compounding and strategy sizing

The coordinator does not replace a strategy's signal or sizing model. It supplies two authoritative inputs:

- `realized_wallet`: the compounding basis;
- `max_deployable`: the hard upper bound available for reservation.

Each strategy calculates its desired entry capital from its existing sizing policy using `realized_wallet`, then reserves that amount. Slot-based strategies may calculate `deployable / remaining_slots`; percentage-risk strategies may calculate a configured fraction of realized wallet. The reservation response is the final authority. A rejected or smaller-than-requested reservation does not permit the runner to submit its original order.

For Futures, the reserved/committed USDT quantity is required margin plus configured fee/slippage safety buffer, not gross notional. The order intent carries desired quantity/notional, leverage and margin mode so the coordinator can validate the required capital consistently with Binance. For Spot, a buy reserves quote cash plus fees; a sell atomically locks proven strategy-owned base quantity and records a contemporaneous USDT valuation separately.

Realized events become available immediately after durable ingestion and reconciliation. They affect the next reservation without requiring a container restart or daily roll.

### Attribution

- **Trade realized PnL:** assign through order-intent/client-order/venue-order/trade/position identity to the exclusive strategy leg owner.
- **Commission:** assign to the fill owner, including conversion of a non-USDT commission asset at the contemporaneous venue price. Missing conversion evidence goes to HOUSE/UNATTRIBUTED and blocks exact activation.
- **Funding:** snapshot signed LONG/SHORT quantity and mark at the funding instant. For each leg, calculate its expected signed funding from the venue rate and signed exposure (a positive rate debits LONG and credits SHORT). If Binance supplies leg-level evidence, use it directly. If Binance supplies only a symbol-level net event, post the provable signed leg amounts and reconcile their sum to that event. A sub-0.001 difference goes to HOUSE/ROUNDING; an unprovable difference of 0.001 or more goes to HOUSE/UNATTRIBUTED and blocks new exposure until resolved. Never split a signed net funding amount by unsigned absolute exposure.
- **External/manual orders:** ingest them, assign them to HOUSE/UNATTRIBUTED, and block new exposure for the affected pool until an operator claims or accepts them. Never guess ownership from symbol and time alone.
- **Deposits/withdrawals:** HOUSE/RESERVE capital movement.
- **Spot/Futures internal transfer:** paired HOUSE postings, one per pool. It is not PnL and does not alter strategy wallets unless followed by an explicit capital transfer.

## Reset, Restart and Reconstruction

### Explicit reset

An operator reset performs this sequence under a pool lock:

1. Block new reservations.
2. Verify signed Binance connectivity and account identity.
3. For Futures, verify zero venue positions of any ownership and zero venue open orders. External/manual exposure also blocks reset. For Spot, verify zero open orders and zero strategy-owned inventory; every residual pre-existing asset quantity is the narrow dust/treasury exception and is captured in the opening HOUSE/UNALLOCATED_ASSETS inventory.
4. Verify Futures Single-Asset Mode, read the exact USDT `assets[].walletBalance` (or Spot USDT free plus locked), and store the source snapshot/hash.
5. Validate allocation percentages total at most 100%.
6. Persist the deployment IANA timezone and configuration hash.
7. Create the epoch and opening strategy/HOUSE allocations atomically.
8. Re-read Binance, reconcile, and activate only if the difference is below 0.001 USDT.
9. Record actor, reason and evidence in the audit log.

There is no reset button that merely deletes rows or writes zero PnL.

### Normal restart

1. Acquire the coordinator leader lock.
2. Load the existing active epoch and journal watermarks.
3. Backfill Binance trades/income with an overlap window.
4. Reconcile open orders, positions, wallet and current uPnL.
5. Rebuild projections from the journal and compare them to stored projections.
6. Enable reservations only when source freshness and all tie-outs are healthy.

The current `strategy_restart_drawdown_events` feature remains a separate kill-switch safety baseline. It must not create or reset an accounting epoch.

### Approved current-era reconstruction

For cutoff `2026-10-22 19:11:53 UTC`:

1. Create both pool epochs in `RECONSTRUCTING` state.
2. Capture current signed wallet/account snapshots.
3. Backfill Futures income, Spot/Futures fills, commissions, funding and cash movements from the cutoff using overlapping windows.
4. Reconstruct opening wallet from current wallet minus all known post-cutoff economics/cash flows.
5. Rebuild open cost basis and ownership from client-order, venue-order, trade, NT-position and existing journal evidence.
6. Assign anything that cannot be proven to HOUSE/UNATTRIBUTED rather than a strategy.
7. Compare reconstructed wallet and total economic PnL to Binance.
8. Keep all new/increasing orders disabled until the difference is below 0.001 USDT and every material event is classified.
9. Move the epoch to `ACTIVE` with immutable `is_reconstructed=true` and its reconstruction method/evidence; never represent it as a native clean reset.

## Timezone and Daily Risk

Add one deployment setting, `risk_timezone`, containing a valid IANA name such as `Asia/Dubai`.

- Initial setup reads the server's IANA timezone where possible and asks the operator to confirm or override it.
- The confirmed value is persisted; changing `/etc/localtime` later does not silently change the trading day.
- A server/config mismatch raises an operator warning.
- All event timestamps remain UTC.
- The risk-day interval is calculated as `[local midnight, next local midnight)` and converted to UTC, so 23/25-hour daylight-saving days are handled correctly.
- Daily-loss calculations in runner, manager, Telegram and reports must call the same shared boundary contract.
- Daily trading PnL is the change in net economic PnL (realized, fees, funding and current uPnL) from the local-midnight baseline, excluding allocations, deposits, withdrawals and capital transfers. This daily risk formula does not change the separate rule that positive uPnL cannot fund a new entry.
- The coordinator persists the local-midnight baseline and can reconstruct it from epoch events/snapshots after restart; it never reseeds the day at process-start time.
- The current UTC-only helpers and hardcoded `Asia/Dubai` SQL are removed from decision paths.

## Configuration Contract

Illustrative live/demo configuration:

```yaml
capital:
  pool: binance_usdtm_futures
  allocation_pct: null  # required operator input; no fixed currency amount
  compounding: realized_only
  safety_buffer_pct: 0.00
  sizing_basis: realized_wallet

risk_calendar:
  timezone: Asia/Dubai  # persisted deployment setting; normally referenced, not repeated
```

The exact percentages are deliberately not invented in this document. Validation rules are:

- live/demo requires `capital.pool` and `capital.allocation_pct`;
- live/demo rejects `initial_equity` as a capital source;
- backtest/simulation may continue to require a fixed `initial_equity`;
- percentages are non-negative and pool totals cannot exceed 100%;
- the allocation amount is calculated only as `epoch.baseline_wallet * allocation_pct`;
- changing a percentage mid-epoch creates a proposed capital transfer and requires an audited operator action;
- an absent or unhealthy capital snapshot blocks entries.

Existing `max_notional_per_order`, leverage, max-open-trades and strategy risk limits remain independent upper bounds. They cannot increase a reservation beyond the strategy wallet.

## API and Display Contract

The dashboard must separate three layers.

### Binance Account

- pool and account mode;
- current wallet;
- realized since epoch reset;
- current unrealized;
- margin/available balance;
- epoch ID, baseline time, source age and reconstruction flag.

### Strategy Virtual Wallets

- opening allocation and allocation percentage;
- realized trading PnL, fees and funding as separate columns;
- realized wallet;
- current uPnL;
- marked equity;
- committed, reserved and deployable capital;
- state/reason when entry is blocked.

### Reconciliation

- expected versus Binance wallet;
- total economic-PnL tie-out;
- unattributed and rounding balances;
- last successful source watermarks;
- status: `HEALTHY`, `STALE`, `BROKEN`, `RECONSTRUCTING`;
- explicit indication whether new exposure is enabled.

The UI must never add `nt_core_portfolio_snapshots` across runners for an account headline. Unknown values render as unknown, not zero. Monetary display uses three decimals while audit drill-down retains raw precision.

The PnL contribution ranking uses epoch-scoped strategy net realized PnL:

```text
trade realized PnL + funding + commission
```

The ranking also displays gross trade PnL, fees and funding so the largest loss can be explained rather than merely named.

## Failure and Safety Behavior

| Failure | New/increasing exposure | Reductions/exits | Required response |
|---|---|---|---|
| Binance snapshot stale/unavailable | Block | Allow | Retry and alert. |
| Income/fill cursor behind | Block | Allow | Backfill with overlap. |
| Reconciliation difference >= 0.001 USDT | Block pool | Allow | Classify/correct with compensating entry. |
| Coordinator leader unavailable | Block | Allow | Elect one writer; never run two. |
| PostgreSQL unavailable | Block | Allow using existing safety lane | Recover journal before re-enabling. |
| Strategy wallet <= 0 | Block strategy | Allow | Keep negative balance visible. |
| Same-side claim owned by another strategy | Block entry | Existing owner may manage/exit | Surface owner conflict. |
| Unknown external order/fill | Block affected pool | Allow | HOUSE/UNATTRIBUTED until resolved. |
| Physical collateral below protected ceiling | Block pool | Allow | Reconcile venue collateral, HOUSE reserve and uncertain commitments. |
| Futures Multi-Assets Mode detected | Block startup/reset | Allow existing reductions/exits | Phase 1 requires Single-Asset Mode. |
| Allocation total > 100% | Block startup/reset | Existing exits only | Correct config. |
| Reservation state uncertain after crash | Block/reconcile | Allow | Query venue before release. |
| Sub-0.001 allocation residue | Allow if otherwise healthy | Allow | Post to HOUSE/ROUNDING. |

## Implementation Boundaries

### Reuse

- Binance credential loading/signing and current account endpoints;
- existing order/fill/position identifiers;
- Hedge Mode configuration and reduce/exit safety lane;
- PostgreSQL NUMERIC types and audit log patterns;
- external-order claim/reconciliation evidence;
- SSE/NUI reporting infrastructure;
- terminal kill latch and restart drawdown baseline as separate safety controls.

### Replace or demote

- `nt_core_portfolio_snapshots` as dashboard account/strategy headline;
- fixed `initial_equity` as live/demo allocation or sizing capital;
- unbounded carryover across all historical `live_trades`;
- per-runner volatile realized tallies as durable wallet state;
- UTC-only or hardcoded-Dubai daily boundary logic;
- warning-only accounting drift for entry authorization;
- after-the-fact cross-strategy “newest owner wins” closures.

### Do not modify first

The vendored Nautilus core does not need an initial invasive change. Its fill/position events remain useful, while Binance REST supplies missing account income and wallet authority. A later core extension may expose strategy-filtered Portfolio aggregation, but it still would not replace funding, transfers, reset epochs or atomic cross-runner reservations.

## Delivery Sequence

1. **Containment:** mark current strategy/core PnL totals non-authoritative; switch the account headline to direct Binance snapshot fields with freshness and source labels. Do not use current headline values for sizing.
2. **Schema and journal:** add epochs, events, postings, subaccounts, claims, reservations and reconciliation runs with Decimal-only domain code.
3. **Coordinator:** implement signed Binance account/income/trade/cash-flow ingestion, idempotent watermarks, leader lock and projection rebuild.
4. **Reset/restart:** implement explicit reset preconditions and same-epoch restart recovery.
5. **Attribution:** connect runner order-intent/fill identities, direct fees, exposure-time funding and external activity handling.
6. **Reservation gate:** add atomic reserve/consume/release APIs and integrate every new/increasing strategy order path before changing sizing.
7. **Config migration:** add allocation percentages and deployment timezone; remove `initial_equity` from live/demo capital decisions while retaining it for tests/backtests.
8. **Strategy compounding:** feed realized wallet and deployable amount into each strategy's existing sizing formula, one strategy at a time.
9. **Reporting:** replace NUI and Telegram capital/PnL reads with the new read model; keep core projections in diagnostics.
10. **Reconstruction:** build the approved cutoff epoch, keep it blocked, review unattributed events and activate only after exact tie-out.
11. **Rollout:** demo canary, forced crash/restart tests, concurrency tests, then separately authorized live deployment/reset.

No fleet-wide strategy sizing change should be deployed before the reservation gate and reconciliation block are active.

## Verification and Acceptance Criteria

### Accounting

- Property tests prove every venue event is conserved across strategy and HOUSE postings.
- Duplicate or out-of-order REST/user-stream events do not change balances.
- Futures expected wallet and Binance wallet differ by less than 0.001 USDT.
- Strategy plus HOUSE total economic PnL ties Binance realized plus unrealized within the same tolerance.
- Fees and funding appear exactly once.
- No event before the epoch cutoff contributes to current PnL.
- Rebuilding projections from the append-only journal yields byte-equivalent monetary values.

### Capital safety

- Concurrent reservations cannot exceed one strategy's deployable balance or the fresh pool-wide physical-collateral ceiling while preserving HOUSE/RESERVE.
- Partial fills consume only the filled amount and retain/release the correct remainder.
- Reservation transitions prove no capital unit is counted simultaneously as held, pending and position-committed.
- A delayed fill after runner failure cannot use capital already reallocated.
- Positive uPnL never raises entry capacity; negative uPnL lowers it.
- A loss changes the next entry's sizing basis immediately after durable reconciliation.
- A strategy cannot consume another strategy's allocation.
- Same-side cross-strategy claims are rejected before submission; opposite Hedge Mode legs remain allowed.

### Lifecycle

- Process/container restart preserves epoch and wallet values.
- Only explicit reset creates an epoch.
- Reset refuses non-flat exposure, open orders, invalid allocation totals or unavailable Binance truth.
- The reconstructed current epoch cannot authorize sizing until tie-out succeeds.
- Deposit, withdrawal and inter-pool transfer tests affect HOUSE capital but not PnL.

### Calendar and precision

- Tests cover local midnight, UTC conversion and daylight-saving transitions for multiple IANA zones.
- Every runner/manager/Telegram daily-loss path returns the same interval.
- Three-decimal truncation and signed residual posting conserve positive and negative events.
- Exactly 0.001 USDT of unexplained difference blocks; smaller residue is HOUSE/ROUNDING.

### UI and operations

- NUI headline matches a fresh signed Binance response and never sums runner snapshots.
- Strategy ranking is epoch-scoped and decomposes trade PnL, fees and funding.
- Unknown/stale values never render as zero or healthy.
- UI verification follows the repository's Playwright before/after screenshot protocol during implementation.
- Alerts identify pool, epoch, source age, difference and whether entry is blocked without exposing credentials or signed request material.

## Audit-Derived Questions for the Operator

Only two inputs remain that the repository and Binance state cannot determine safely:

1. **Allocation percentages:** what percentage of the actual Futures wallet should go to S3, S4, S5, S6 and S8, and what percentage must remain HOUSE/RESERVE? Separately, what percentage of Spot USDT should go to S11 versus HOUSE/RESERVE?
2. **Same-side overlap:** this design safely blocks two strategies from simultaneously owning the same Futures symbol and the same LONG/SHORT side, while still allowing opposite sides. Confirm whether that phase-1 restriction is acceptable. Supporting shared same-side ownership would require a later virtual-lot model whose total economic PnL reconciles, but whose realized/unrealized timing cannot exactly match Binance's aggregate-side accounting.

All other design choices are resolved above. The implementation plan should be written only after these two inputs are confirmed.

---

## Phase 3 Implementation Addendum — 2026-10-29

The Phase 3 implementation is code-complete at the review checkpoint. The original audit and design decisions above remain authoritative; this addendum records what was built and the deliberately limited active-runtime boundary.

### Implemented scope

- `STRATEGY_ACCOUNTING_MODE=off|shadow|display` is centrally validated and defaults to `off`.
- Revision `014_extend_strategy_accounting`, based on `013_accounting_transfer_type`, adds versioned allocation and Spot lot state, exact immutable order/fill evidence, zero-net attribution links, and side-granular claim history while preserving wildcard compatibility.
- The existing core claim registry and trader facade now understand exact native LONG/SHORT position keys before falling back to the legacy instrument wildcard.
- All six active strategy entry paths record typed shadow intents after existing readiness/leverage checks and before pending-entry registration/submission. Shadow comparison does not change eligibility or submitted quantity and fails open to existing behavior.
- Exact fill identity, direct commission, Spot lot economics, and signed-leg funding evidence reclassify the existing pool event from `HOUSE/UNATTRIBUTED` through append-only, zero-net postings. They do not create a second pool-economic event.
- The existing `strategy_capital_pnl_summary(...)`, capital-summary and strategy-profit APIs, NUI store/components, and Telegram surfaces publish one epoch/pool-scoped projection. Account truth remains separate from strategy allocation truth.
- Future reset preview/execute contracts bind versioned allocations and create strategy plus HOUSE openings atomically. No reset was executed in this work.
- Legacy all-history `pnl_carryover` remains only in explicit off/legacy/backtest behavior; every non-off accounting comparison excludes it.

The implementation did not add a reservation system, change a submitted quantity, acquire authoritative claims in shadow, mutate Binance, activate strategy display, or enable Phase 4 behavior.

### Migration numbering deviation

The plan originally named Phase 3 revision 013. Production revision 013 was already deployed as `013_accounting_transfer_type` with `down_revision = "012_accounting_journal"`. Phase 3 therefore uses `014_extend_strategy_accounting` with `down_revision = "013_accounting_transfer_type"`. The NUI accounting bug fix uses `015_fix_nui_pnl_misattribution` without rewriting deployed revision 014, so the future Phase 4 reservation revision is revision 016. This is a numbering-only adjustment; revisions 013 and 014 were not rewritten or renumbered.

### Source and verification checkpoint

NT-V3 was implemented from `9d123768111c7e866d8ceaece5cafc9eb0d3b51a` through `8888e595589339f49f5d7435b31ef87e0a489e59`. Strategies was implemented from the operator-selected `b3a17e754454557e6ffde727eb707569f4c59927` through `7de4d936a85420d04078cd6f6c29b3fb52da3048`.

The final complete local lane at NT-V3 `2cdab790` and Strategies `7de4d936` passed 734 tests with one expected skip, including 356 compiled-core tests in the release-wheel runner image, 96 six-strategy tests, 40 revision/grant tests, 39 attribution tests, 39 reset tests, 71 wallet/API tests, and seven Playwright wallet flows. The final NT-V3 commit `8888e595` only corrected coordinator image packaging. Full command, artifact, task, screenshot, and commit evidence is in [the Phase 3 execution record](../plans/2026-10-25-binance-pnl-rolling-wallet-phased-implementation.md#10-phase-3-implementation-and-limited-runtime-rollout-record--2026-10-29).

### Limited active-runtime boundary

The source branches were pushed and an explicitly authorized limited rollout updated the active demo database, manager, and Telegram relay. The database is at head 014; manager and relay are healthy; manager smoke passed 8/8. The pool/epoch remains `RECONSTRUCTING` with no baseline, and all Phase 3 allocation, inventory-lot, entry-intent, and reclassification counts remain zero.

The Phase 3 coordinator image was staged but not activated, and strategy runners were not recreated because doing so would cross the signed-read/order-lifecycle boundary. Existing S8 remains unhealthy. Runtime modes remain `ACCOUNTING_MODE=observe`, `ACCOUNTING_LEDGER_MODE=shadow`, `STRATEGY_ACCOUNTING_MODE=off`, and Binance environment `demo`. Therefore this is not a claim of full coordinator/runner deployment, shadow soak, authoritative wallet display, Phase 3 release approval, or readiness for Phase 4.

### Gates still outside implementation authority

The following remain operator-only:

- approve per-pool allocations totaling at most 100%, leaving the remainder in `HOUSE/RESERVE`;
- authorize coordinator/runner restart and signed read-only comparison/backfill;
- collect at least 24 hours plus one funding event of shadow evidence;
- perform a separately authorized flat/orderless signed reset and reach an `ACTIVE`, reconciled epoch;
- prove exact pool conservation/rebuild parity and clear ownership collisions plus material `HOUSE/UNATTRIBUTED` balances;
- separately authorize Phase 4 reservation/enforcement work and deployment.
