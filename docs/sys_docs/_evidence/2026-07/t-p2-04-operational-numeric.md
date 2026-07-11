# T-P2-04 — operational money columns float→NUMERIC(20,8) — live evidence

Ticket: T-P2-04 (operational float sweep, money-only). Migration `004_operational_money_numeric`.
Scope confirmed by operator 2026-07-10 (money-only; exclude portfolio_stats.stat_value + quote_snapshots).

## BEFORE (live, 2026-07-10, alembic_version=003_live_trades_numeric)

Target columns — all `double precision` pre-migration:

| table | column | data_type | rows |
|---|---|---|---|
| risk_state | peak_equity | double precision | 0 |
| strategies | initial_equity | double precision | 6 |
| strategies | equity_peak | double precision | 6 |
| equity_snapshots | equity | double precision | 44,936 |
| equity_snapshots | open_pnl | double precision | 44,936 |

NaN/Infinity audit on the in-scope columns (NUMERIC accepts 'NaN' but rejects 'Infinity'):
- strategies.initial_equity / equity_peak: 0 non-finite
- equity_snapshots.equity / open_pnl: 0 non-finite
- risk_state.peak_equity: 0 rows

EXCLUDED (operator-confirmed, NOT converted):
- portfolio_stats.stat_value — polymorphic (money PnL + Sharpe/Sortino/Win-Rate ratios +
  integer adapter codes) with **6,417 NaN/Inf rows** across 29 distinct stat_names; never
  summed into a halt. Stays double precision.
- quote_snapshots.* (93 rows) — ephemeral market-data reference; never summed into a halt.
- equity_snapshots.drawdown_pct (ratio); strategies.*_at/heartbeat/data_ts (float epochs → T-P2-05).

## DRY-RUN (non-destructive, BEGIN…ROLLBACK, lock_timeout='3s', 2026-07-10)

All 5 in-place `ALTER COLUMN … TYPE numeric(20,8) USING …::numeric(20,8)` executed inside a
transaction, then ROLLBACK. Timings:

| statement | time |
|---|---|
| ALTER risk_state.peak_equity | 16.0 ms |
| ALTER strategies.initial_equity | 5.8 ms |
| ALTER strategies.equity_peak | 5.6 ms |
| ALTER equity_snapshots.equity (45k rewrite) | 98.0 ms |
| ALTER equity_snapshots.open_pnl (45k rewrite) | 94.2 ms |
| **total** | **~220 ms** |

In-txn verification: all 5 columns reported `numeric` precision 20 scale 8. Value fidelity
spot-check (exact, no drift): `s8_elliotv5ho_5m…` equity `395.70984112`, `at_v11_ho…`
`402.00009316`, `s4_ralli_v1…` `1000.00000000`. ROLLBACK confirmed — columns restored to
`double precision` (nothing persisted). The 45k-row rewrite is well under the 3s lock_timeout.

## LIVE APPLY — PENDING (operator-gated, Q-P2a maintenance window)

Deploy ordering (code+schema atomic, mirrors 003):
1. Rebuild + deploy BOTH numeric-aware images **before** the ALTER:
   - **relay** — float-laundered `queries.py` (get_nui_capital_state / get_nui_equity_with_peak
     / get_nui_equity); else the OLD kill-switch daemon hits `Decimal - float` on its first
     post-migration cycle (R1 MEDIUM-3).
   - **manager** — the SSE broadcaster launder (`background.py`) + `sse_state.py` Decimal
     `default=` (R1 HIGH C1); else `equity_update` SSE broadcasts crash on `Decimal` and drop
     every dashboard client's stream. The manager image also carries migration 004 for the
     boot-gate `assert_alembic_at_head`.
2. Stop the 6 runners + relay; drain-check `pg_stat_activity` clean.
3. **C2 pre-ALTER NaN/Inf rescan (data-error guard):** the "0 NaN/Inf verified at authoring"
   scan is point-in-time; equity_snapshots is written continuously. Immediately before the
   ALTER, re-run:
   `SELECT count(*) FROM equity_snapshots WHERE equity='NaN' OR equity='Infinity' OR
    equity='-Infinity' OR open_pnl='NaN' OR open_pnl='Infinity' OR open_pnl='-Infinity';`
   plus the strategies/risk_state equivalents — must be 0, else the `USING …::numeric` cast
   aborts the migration (lock_timeout won't help; it's a data error). The SDK
   `report_equity` finite-guard (client.py) prevents NEW Inf rows once the fleet runs the
   004-aware SDK, but rescan closes the pre-cutover window.
4. Forensic BEFORE `\d` capture appended here.
5. `alembic upgrade head` (003→004); confirm `alembic_version=004_operational_money_numeric`.
6. Restart manager (boot-gate PASS) → restart the 6 runners (SDK equity writer is a
   per-container bind-mount copy) + relay.
7. VERIFY: all 5 columns `numeric(20,8)`; new equity_snapshots rows write NUMERIC; kill-switch
   drawdown cycle runs with no Decimal/type error in relay logs; **manager SSE `equity_update`
   broadcasts with no Decimal TypeError in manager logs; dashboard equity panels + live SSE
   stream stay up**. Append AFTER `\d` capture + FIX_LOG the live apply.

Rollback is symmetric: `alembic downgrade` only with the numeric-aware relay code reverted in
the same window.
