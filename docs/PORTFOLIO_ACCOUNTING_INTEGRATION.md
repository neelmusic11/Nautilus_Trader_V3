# NT Core Portfolio Accounting Integration

## Source Of Truth

NautilusTrader core is the runtime accounting authority for open positions,
unrealized PnL, exposure, account state, and live portfolio state. NUI stores
durable Postgres projections of that core state for dashboards, reconciliation,
and restart diagnostics.

## Projection Tables

- `nt_core_position_snapshots`: latest observed core open-position state.
- `nt_core_closed_position_ledger`: append-only closed-position lifecycle rows.
- `nt_core_portfolio_snapshots`: aggregate realized/unrealized/total PnL and exposure.
- `nt_core_account_snapshots`: account-level wallet, balance, and margin snapshots.

## Capital Model

Allocated capital is config capital and must not be wallet- or PnL-adjusted.
Current capital is allocated capital plus net PnL. Available capital is current
capital minus deployed capital. Wallet, margin, and exchange balances are
account-level values and must be deduped by `(venue, account_id, currency)`.

## Restart Carryover

Rollout 1 keeps SDK pre-session realized-PnL carryover on `live_trades`, because
the core closed-position ledger has no historical backfill until it has run live.
The SDK carryover helper is intentionally conservative:

- prefer explicit `pnl_usdt_num`
- fallback to explicit `pnl_usdt`
- derive only normal `status='closed'` rows with complete close evidence
- do not derive from `reconciled_closed`
- never count `closed_orphan`
- probe schema before using migrated numeric columns

After `nt_core_closed_position_ledger` has parity with `live_trades` across
multiple restarts, SDK carryover can switch to the core closed ledger as primary
with conservative `live_trades` fallback.

## Reconciliation

On restart, Nautilus core reconciles Binance venue state into the cache. The
bridge then projects cache/core state to PG. PG remains a downstream projection:
when core and broker truth conflict with stale PG rows, PG is corrected and
the drift is logged.

The accounting drift endpoint compares:

- latest core portfolio projection
- core closed-position ledger
- `live_trades` journal PnL

Over-threshold drift writes `ACCOUNTING_DRIFT` rows to `reconciliation_log`.

## Operational Guardrails

- Leave `reconciliation_lookback_mins` unset for maximum venue history unless
  an operator intentionally sets `NTV3_RECONCILIATION_LOOKBACK_MINS`.
- Do not sum shared-account wallet/margin rows per strategy.
- Do not let `EXTERNAL` positions enter strategy accounting projections.
- Keep `live_trades` as the trade journal and fallback until drift reports show
  stable parity.
