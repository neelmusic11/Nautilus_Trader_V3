"""003 — T-P2-03 live_trades money columns: finish the float→NUMERIC(20,8) companions.

Q-P2b (operator 2026-07-04): MONEY-ONLY scope. live_trades holds 8 double-precision
money columns; init 19 added NUMERIC(20,8) companions for 5 (entry_price_num,
exit_price_num, qty_num, pnl_usdt_num, fee_usdt_num) under a "dual-write then switch"
plan that never completed — the SDK writer stayed float-only. Re-verified live
2026-07-04: of 196 rows, entry_price_num/qty_num NULL in 109, exit/pnl in ~74-75,
fee in 8; recent OPEN rows carry entry_price but NULL entry_price_num.

This migration:
  1. ADDs the 3 MISSING companions — stake_amount_num, current_price_num,
     upnl_usdt_num — as NUMERIC(20,8) (matching the existing 5).
  2. BACKFILLs all 8 companions from their float source where NULL (idempotent:
     WHERE <num> IS NULL AND <float> IS NOT NULL; the float→numeric(20,8) assignment
     cast rounds to the companion scale). Best-effort-from-float: the pre-existing
     rows' precise venue value is already gone — only the stored double remains.

The derived RATIOS (pnl_pct, fee_pct, hold_hours, entry_carry_mult) stay float per
Q-P2b (money-only) — display/analytics, never summed into a halt decision.

Writers (SDK pg_trade_writer + the bridge nui_bridge_actor, cross-repo) dual-write the
companions in lockstep in the same PR; readers switch to COALESCE(<num>,
<float>::numeric)-primary (self-guarding over un-backfilled rows). The kill-switch
daily-loss SUM(COALESCE(pnl_usdt_num, pnl_usdt::numeric)) is the real
financial-integrity win: exact NUMERIC halt-decision aggregation.

AUDIT CHANGE #1 — verified at source 2026-07-04 (feedback_verify_audit_findings_at_source):
the "carry NT Price/Quantity Decimals from the fill handler to the writer" ideal is an
SDK-API epic, NOT a writer-local change — nui/sdk/client.py:925 already floats
amount/stake_amount/entry_price before report_open_trade → log_trade_open, so the precise
Decimal survives only in each strategy's NT fill handler (cross-repo, every strategy).
Threading it down is out of Q-P2b scope; this migration + the dual-write deliver the
mission's CATEGORICAL "no float on money" at storage + aggregation. Epic tracked as a
follow-up.
"""
from __future__ import annotations

from alembic import op

revision = "003_live_trades_numeric"
down_revision = "002_drop_dead_tables"
branch_labels = None
depends_on = None

# The 8 money columns in Q-P2b scope (float source → NUMERIC(20,8) companion).
_MONEY_COLS = (
    "entry_price", "exit_price", "qty", "pnl_usdt", "fee_usdt",
    "stake_amount", "current_price", "upnl_usdt",
)
# init 19 already created the first 5 companions; these 3 are missing.
_NEW_COMPANIONS = ("stake_amount", "current_price", "upnl_usdt")


def upgrade() -> None:
    # Fail fast instead of stalling the fleet behind the ADD COLUMN's ACCESS
    # EXCLUSIVE lock if a live writer holds a conflicting lock — belt to the
    # writers-quiesced window's drain-check suspenders (R2 audit MED).
    op.execute("SET LOCAL lock_timeout = '3s'")
    for col in _NEW_COMPANIONS:
        op.execute(
            f"ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS {col}_num numeric(20,8);"
        )
    # Idempotent backfill from the float source (assignment cast rounds to scale 8).
    for col in _MONEY_COLS:
        op.execute(
            f"UPDATE live_trades SET {col}_num = {col}::numeric(20,8) "
            f"WHERE {col}_num IS NULL AND {col} IS NOT NULL;"
        )


def downgrade() -> None:
    # Drop only the columns this migration ADDED. Backfilled values on the 5
    # pre-existing companions are harmless companion data (not read as primary until
    # the writer/reader switch, which is code, not schema).
    for col in _NEW_COMPANIONS:
        op.execute(f"ALTER TABLE live_trades DROP COLUMN IF EXISTS {col}_num;")
