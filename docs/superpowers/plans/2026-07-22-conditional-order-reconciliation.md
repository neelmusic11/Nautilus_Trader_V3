# Conditional Order Reconciliation Plan

> **For:** NT-V3 / Nautilus shared Binance account restart reconciliation
> **Created:** 2026-07-22
> **Status:** Draft for operator review before implementation

## Problem

After container restarts, Nautilus logs show many accepted residual conditional orders, including:

- `Portfolio: Initialized 81 open orders` in S3/S4/S8.
- `Residual StopMarketOrder(... status=ACCEPTED ... position_id=None ...)`.
- AT startup warnings from Binance: `Position side cannot be changed if there exists open orders`.

The existing reconciliation stack mainly handles positions:

- NT core initializes/reconciles open orders into its in-memory portfolio.
- `NUIBridgeActor` projects NT cache positions into `live_trades`.
- Signed Binance position snapshots update/close broker-absent PG position rows.
- `external_order_claims` is seeded from PG position ownership and explicit strategy claims.

There is no account-wide, broker-truth conditional-order reconciler that persists, classifies, adopts, and cancels stale conditional orders after restart.

## Current Evidence

- Running containers are in `STRATEGY_MODE=demo` and mount `/home/neelesh/NT-V3/secrets/binance_demo_api_{key,secret}.secret`.
- Read-only signed REST checks on `https://demo-fapi.binance.com` and `https://testnet.binancefuture.com` returned `open_orders_count=0` at `2026-07-22T19:07:27Z`.
- The same period has strategy logs reporting `Initialized 81 open orders`.
- Current PG `live_trades` has 3 open rows:
  - `ns4dca_ctl_binance_nt`: `RIF` long, spot.
  - `s5_elliotv5ho_30m_binance_nt`: `XEC` long, futures.
  - `s5_elliotv5ho_30m_binance_nt`: `XTZ` long, futures.
- Recent `order_events` has accepted stop/safety orders, but no durable broker open-order table or broker-order lifecycle state.

Interpretation: NT is seeing/replaying orders as open during reconciliation, but NT-V3 does not have a separate account-level authority that can prove whether each conditional order is still broker-open, owner-linked, stale, foreign, or safe to cancel.

## Design Decision

Implement reconciliation at the NT-V3 broker-account layer, not independently inside every strategy container.

Reason: the futures account is shared. If each strategy independently reconciles all conditional orders, one container can cancel a sibling strategy's protective stop. A single broker-level reconciler can fetch once, compare against all PG strategy state, and make one deterministic classification per order.

## Implementation Tasks

### 1. Add Broker Open-Order Fetching

- Add a narrow helper in `nui/sdk/venue_binance.py`:
  - `fetch_open_orders(...)`
  - `cancel_open_order(...)`
  - futures endpoint: `/fapi/v1/openOrders`
  - spot endpoint: `/api/v3/openOrders`
  - normalize fields: account type, symbol, side, type, status, quantity, price, stop price, reduce-only, close-position, client order id, venue order id, update time.
- Keep existing `fetch_recent_order_activity` as historical fill support; do not overload it as the authoritative open-order API.

### 2. Add Account-Wide Classification

- Add a pure module, likely `nui/manager/services/order_reconciler.py`.
- Inputs:
  - broker open orders from Binance.
  - PG `live_trades` open/recently closed rows.
  - PG `order_events` by `client_order_id` / `venue_order_id`.
  - `strategy_instrument_claims`.
- Classification outcomes:
  - `PROTECTED_OPEN_POSITION`: conditional order matches an active broker/PG position and must stay.
  - `OWNED_ORPHAN_CONDITIONAL`: deterministic owner exists, but no active position exists; cancel candidate.
  - `FOREIGN_STRATEGY_ORDER`: belongs to another active strategy; never cancel from current strategy context.
  - `UNKNOWN_OWNER`: cannot prove owner from client id, order events, or claim table; manual review only.
  - `ENTRY_OR_WORKING_ORDER`: non-protective entry/working order; manual review unless explicitly tied to an active command.
  - `BROKER_ABSENT_CACHE_OPEN`: NT/cache says open but broker snapshot does not; mark stale in report, do not cancel.

Ownership rules:

- Prefer `clientOrderId` strategy tag such as `NT-S3`, `NT-S5`, `NT-S8`, `NT-AT`.
- Fall back to `order_events.strategy_id` by `client_order_id` or `venue_order_id`.
- Fall back to `live_trades.opening_order_id` / `closing_order_id`.
- Treat missing or conflicting ownership as `UNKNOWN_OWNER`.

### 3. Persist and Expose Evidence

- Add a small table or reuse/extend `reconciliation_log` with action types for open orders.
- Store:
  - venue order id, client order id, symbol, order type, side, stop price, quantity.
  - classified owner strategy id.
  - classification and reason.
  - proposed action: `keep`, `cancel_candidate`, `manual_review`, `stale_cache`.
  - broker snapshot timestamp.
- Add an NUI report endpoint/panel for "Broker Open Orders Reconciliation".

### 4. Safe Cancellation Workflow

- Default mode: observe-only.
  - `ORDER_RECONCILE_CANCEL_ENABLED=false`.
  - First deployment must only classify and report the 81/0 discrepancy.
- Cancellation mode:
  - Enable only after operator review.
  - Cancel only `OWNED_ORPHAN_CONDITIONAL`.
  - Require all of these conditions:
    - order is conditional/protective (`STOP_MARKET`, `STOP`, `TAKE_PROFIT`, `TRAILING_STOP_MARKET`, or equivalent).
    - owner is deterministic.
    - no matching active `live_trades` row for `(strategy_id, symbol, direction)`.
    - no broker position for the order's protected side.
    - no active sibling owner for the same symbol/direction.
  - Unknown/foreign orders remain untouched and visible for manual action.

### 5. Startup and Periodic Wiring

- Run from `nt-v3-manager` or `nt-v3-health-monitor`, not strategy containers.
- On manager/monitor startup:
  - fetch broker open orders.
  - classify and write report.
  - if cancellation enabled, cancel safe owned orphans.
- Periodic interval:
  - every 60 seconds in observe-only mode, configurable.
  - rate-limit cancellation and use idempotency by `(account_type, venue_order_id, client_order_id)`.

### 6. Strategy-Side Cleanup

- Ensure every protective/conditional order carries:
  - deterministic `clientOrderId` strategy tag.
  - `order_events.tags` including `safety` / `protective`.
  - `live_trades.opening_order_id` or `closing_order_id` where applicable.
- Do not broaden `external_order_claims` from dynamic universes; ownership must remain PG/claim-table based.

### 7. Tests

Unit tests:

- Owned protective order with active position is kept.
- Owned protective order without active position becomes cancel candidate.
- Foreign strategy protective order is never cancelled.
- Unknown client order id becomes manual review.
- Conflicting owner evidence becomes manual review.
- Broker-absent cache order is logged as stale cache, not cancelled.
- Existing entry/working order is not treated as orphan protection.

Integration tests:

- Fake Binance client returns mixed open orders; reconciler writes expected report rows.
- Cancellation disabled: no cancel API call.
- Cancellation enabled: only deterministic owned stale conditional orders are cancelled.
- Restart simulation: repeated run is idempotent and does not cancel twice.

2x2 validation:

- `cancel_enabled=false` x `broker_orders_present=true`: report only, zero cancels.
- `cancel_enabled=false` x `broker_orders_present=false`: report broker-flat/cache-stale, zero cancels.
- `cancel_enabled=true` x `owned_orphans_present=true`: cancel only owned stale conditionals.
- `cancel_enabled=true` x `foreign_or_unknown_present=true`: keep/manual-review only, zero foreign cancels.

### 8. Deployment Plan

1. Implement helper, classifier, report persistence, and tests.
2. Run local/unit/integration tests.
3. Deploy with `ORDER_RECONCILE_CANCEL_ENABLED=false`.
4. Rebuild/restart manager/monitor only.
5. Capture live evidence:
   - broker open-order count.
   - NT initialized open-order count from logs.
   - NUI reconciliation report.
   - PG `live_trades` open rows.
6. Review classifications with operator before enabling cancellation.
7. Enable cancellation only if the report shows deterministic owned stale conditionals.
8. Re-run reconciliation.
9. Verify:
   - Binance open-order count decreases only by approved stale conditionals.
   - active XEC/XTZ/RIF protection is preserved where applicable.
   - NUI report shows resolved rows.
   - no strategy enters restart loop.
   - `order_events` and `reconciliation_log` show consistent lifecycle evidence.
10. Update architecture and user guide docs after successful live validation.

## Documentation Updates After Deployment

- `docs/sys_docs/ARCHITECTURE.md`
  - Add "Broker Open-Order Reconciliation" under reconciliation architecture.
  - Document manager/monitor ownership and safety invariants.
- `docs/USER_GUIDE.md`
  - Add operator workflow for reviewing open-order reconciliation, enabling cancellation, and manual-review cases.
- Strategy docs in `Nautilus_Strategies/strategies/STRATEGY_ARCHITECTURE.md`
  - Document required protective order tags and ownership fields.

## Operator Checkpoints

- Confirm whether the 81 order count is from Binance UI, NUI, or NT logs.
- Confirm whether we should deploy observe-only first. Recommended: yes.
- Review the first classification report before enabling automatic cancellation.
- Approve cancellation only for deterministic owned stale conditionals.

## Non-Goals

- Do not match Binance fee drift in this patch.
- Do not change PnL math.
- Do not cancel unknown or sibling-owned orders automatically.
- Do not move reconciliation into each strategy container.
