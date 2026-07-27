# Ticket: NUI capital model and durable trade journal

Date: 2026-07-27
Area: NUI manager, Portfolio, Logs & Reports
Status: Fixed

## Problem

The Portfolio KPI strip displayed allocated capital using strategy equity:

```javascript
s.equity || s.initEquity
```

That allowed realized/open PnL to change the allocation number. The design
intent is different:

- allocated capital is constant from strategy config allocation
- capital available changes after PnL and active deployment
- capital deployed is active open notional
- realized/unrealized PnL and 7d rolling PnL are displayed beside capital

The Logs & Reports page also relied on limited log/fill views. Operators could
not reliably inspect or download complete trade entries/exits per strategy or
fleetwide.

## Root cause

The dashboard mixed allocation and equity concepts in the frontend. Trade
history was displayed through live log buffers and fill reports instead of a
durable `live_trades` journal view.

## Fix

Backend:

- Added `GET /api/v1/reports/capital-summary`.
- Added `GET /api/v1/reports/trade-journal`.
- Added `GET /api/v1/reports/trade-journal.csv`.
- Capital summary reads immutable `strategies.initial_equity`.
- Deployed capital, realized PnL, unrealized PnL, and 7d rolling PnL are derived
  from authoritative PostgreSQL `live_trades`.
- CSV export uses the same filters as the visible journal.
- Increased aggregate live-log seed cap to 5000 rows.

Frontend:

- Added `NTStore.capitalSummary` and `NTStore.tradeJournal`.
- Added authenticated journal fetch and CSV download methods to `NTBus`.
- Integrated capital/PnL values into the original Portfolio KPI strip, using
  the existing tile format instead of a separate table above the bar.
- Added a top billboard ticker row for BTC, ETH, and SOL live quotes.
- Removed BTC regime from the capital/PnL KPI strip; the existing separate BTC
  regime panel remains the regime surface.
- Fixed the Portfolio KPI strip to one seven-column row for the required capital
  and PnL values.
- Corrected the KPI strip to use constant allocated capital.
- Added a Trade journal tab under Logs & Reports.
- Added per-strategy Trade journal view under each strategy's Logs tab.

## Validation

Regression test added:

```bash
pytest -q tests/test_nui_capital_trade_journal.py
```

Result: passing.

Additional checks before deploy:

- Python compile for reports/strategies routers
- frontend bundle rebuild from `nui/manager/static/v3`
- targeted frontend-build/static tests

## Deployment note

Deploy requires rebuilding the static bundle and restarting the NUI manager so
the new router code and compiled React bundle are active.
