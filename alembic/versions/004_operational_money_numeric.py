"""004 — T-P2-04 operational money columns: in-place float→NUMERIC(20,8).

Q-P2b analog (operator 2026-07-10): MONEY-ONLY scope. Converts the double-precision
money columns on the operational tables to NUMERIC(20,8) IN PLACE (ALTER COLUMN TYPE),
extending the categorical "no float on money at storage" mandate that 003 delivered for
live_trades. Unlike 003 (which used dual-write _num companions because init 19 had half
built them), these tables get a clean in-place ALTER — no companions, no dual-write.

Scope (operator-confirmed 2026-07-10, re-verified live before authoring):
  risk_state.peak_equity                                (0 rows)
  strategies.initial_equity, strategies.equity_peak     (6 rows)
  equity_snapshots.equity, equity_snapshots.open_pnl    (~45k rows)

EXCLUDED (operator-confirmed 2026-07-10):
  - portfolio_stats.stat_value — polymorphic: holds money (PnL) AND Sharpe/Sortino
    ratios, Win Rate, integer adapter codes, and 6,417 NaN/Inf rows across 29 stat_names.
    It is NOT money and is never summed into a halt decision. Stays double precision.
  - quote_snapshots.* — ephemeral market-data reference (prices/sizes refreshed per tick),
    never summed into a halt. Skipped.
  - equity_snapshots.drawdown_pct — a ratio, not money.
  - strategies.peak_seeded_at / last_heartbeat / last_data_ts / registered_at — float
    epochs; they belong to T-P2-05 (timestamp integrity), not this ticket.

All in-scope columns were verified 0 NaN/Infinity live (2026-07-10), so the USING cast is
clean (NUMERIC accepts 'NaN' but rejects 'Infinity'; none present anyway) and no value
exceeds the NUMERIC(20,8) 12-integer-digit range (equity magnitudes ~1e4).

ATOMICITY (important): equity_snapshots.equity and strategies.equity_peak are converted in
this single migration transaction. The kill-switch drawdown daemon computes
(equity - peak) / peak; if only one of the two flipped to NUMERIC, that arithmetic would
raise Decimal - float. Keeping both in one migration guarantees they flip together. The
daemon's read boundary (ops/telegram-relay/queries.py — get_nui_capital_state /
get_nui_equity_with_peak / get_nui_equity) is float-laundered in lockstep in the same PR so
the daemon receives floats regardless of column type (drawdown is a ratio/threshold, not a
summed money value, so a float boundary is semantically correct here).

Writers need no dual-write: they bind Python floats and psycopg2 coerces float→numeric on
INSERT. The SDK equity_peak UPDATE (nui/sdk/client.py:1157) already CASTs to NUMERIC and
works either way. risk_state's writer moves to Decimal-at-boundary in the NS half of the PR.

DEPLOY ORDERING (LIVE, Q-P2a — same code+schema atomicity as 003's rollback rule): the relay
image carrying the float-laundered queries.py MUST be deployed BEFORE (or atomically with)
this ALTER, else the OLD daemon hits Decimal - float on its first post-migration cycle.
Rollback is symmetric: run downgrade only with the numeric-aware relay code reverted in the
same window.
"""
from __future__ import annotations

from alembic import op

revision = "004_operational_money_numeric"
down_revision = "003_live_trades_numeric"
branch_labels = None
depends_on = None

# (table, column) money columns in scope → NUMERIC(20,8) in place. Order groups the
# two atomicity-critical siblings (equity + equity_peak) into the same transaction.
_MONEY_COLS = (
    ("risk_state", "peak_equity"),
    ("strategies", "initial_equity"),
    ("strategies", "equity_peak"),
    ("equity_snapshots", "equity"),
    ("equity_snapshots", "open_pnl"),
)


def upgrade() -> None:
    # Fail fast rather than stall the fleet behind ALTER's ACCESS EXCLUSIVE lock if a
    # live writer holds a conflicting lock — belt to the writers-quiesced window's
    # drain-check suspenders (mirrors 003).
    op.execute("SET LOCAL lock_timeout = '3s'")
    for table, col in _MONEY_COLS:
        op.execute(
            f"ALTER TABLE {table} "
            f"ALTER COLUMN {col} TYPE numeric(20,8) USING {col}::numeric(20,8);"
        )


def downgrade() -> None:
    # Symmetric revert. Only safe with the numeric-aware relay code reverted in the same
    # window (else the daemon's float boundary is a no-op but the columns are already back
    # to double — harmless in that direction, but keep the pairing rule for clarity).
    op.execute("SET LOCAL lock_timeout = '3s'")
    for table, col in _MONEY_COLS:
        op.execute(
            f"ALTER TABLE {table} "
            f"ALTER COLUMN {col} TYPE double precision USING {col}::double precision;"
        )
