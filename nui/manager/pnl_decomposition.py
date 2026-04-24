"""
nautilus_ui/manager/pnl_decomposition.py

Computes PnL attribution from PostgreSQL fills table.
Called by manager.py route GET /api/v1/strategies/{sid}/pnl_decomposition
"""
from __future__ import annotations

import psycopg2.extras
from dataclasses import dataclass, asdict
from datetime import datetime


@dataclass
class PnLComponents:
    strategy_id:          str
    period_start:         str          # ISO-8601 string
    period_end:           str          # ISO-8601 string
    total_pnl:            float
    fee_drag:             float        # always <= 0
    slippage_cost:        float        # negative = paid slippage
    funding_drag:         float        # always 0 until Phase 9
    funding_drag_partial: bool         # True = "N/A — pending Phase 9"
    alpha_pnl:            float        # total_pnl − fee_drag − slippage_cost − funding_drag
    n_trades:             int
    avg_hold_bars:        float


def compute_pnl_decomposition(
    pg_conn,
    strategy_id: str,
    start: datetime,
    end: datetime,
) -> PnLComponents:
    """
    Queries fills table to compute PnL attribution.

    FIFO pairing: entry #n matched to exit #n for the same symbol (by fill_ts
    order).  This is correct for non-pyramiding strategies that hold at most
    one position per symbol at a time.

    NOTE: funding_drag is always 0 here — funding payment data is captured at
    the ClickHouse microstructure layer (Phase 9).  The `funding_drag_partial`
    flag must be surfaced in the UI as "N/A — pending Phase 9".
    """
    _empty = PnLComponents(
        strategy_id=strategy_id,
        period_start=start.isoformat(),
        period_end=end.isoformat(),
        total_pnl=0.0,
        fee_drag=0.0,
        slippage_cost=0.0,
        funding_drag=0.0,
        funding_drag_partial=True,
        alpha_pnl=0.0,
        n_trades=0,
        avg_hold_bars=0.0,
    )

    with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            -- FIFO pairing: match entry fill #n with exit fill #n per symbol.
            -- Correct for non-pyramiding strategies.  Do NOT join on symbol alone
            -- (cartesian product when a symbol is traded multiple times).
            WITH ranked_entries AS (
                SELECT
                    f.id,
                    f.symbol,
                    f.fill_price,
                    f.fill_qty,
                    f.exchange_fee,
                    f.fill_ts,
                    oa.signal_price,
                    oa.estimated_fee,
                    ROW_NUMBER() OVER (PARTITION BY f.symbol ORDER BY f.fill_ts) AS rn
                FROM fills f
                JOIN order_attempts oa ON oa.id = f.order_attempt_id
                WHERE f.strategy_id = %(sid)s
                  AND f.side        = 'buy'
                  AND f.fill_ts BETWEEN %(start)s AND %(end)s
            ),
            ranked_exits AS (
                SELECT
                    f.id,
                    f.symbol,
                    f.fill_price,
                    f.fill_qty,
                    f.exchange_fee,
                    f.fill_ts,
                    oa.signal_price,
                    ROW_NUMBER() OVER (PARTITION BY f.symbol ORDER BY f.fill_ts) AS rn
                FROM fills f
                JOIN order_attempts oa ON oa.id = f.order_attempt_id
                WHERE f.strategy_id = %(sid)s
                  AND f.side        = 'sell'
                  AND f.fill_ts BETWEEN %(start)s AND %(end)s
            )
            SELECT
                SUM(e.exchange_fee + ex.exchange_fee)                   AS total_fees,
                SUM((e.fill_price  - e.signal_price)  * e.fill_qty)    AS entry_slippage,
                SUM((ex.signal_price - ex.fill_price) * ex.fill_qty)   AS exit_slippage,
                SUM((ex.fill_price - e.fill_price)    * e.fill_qty)    AS gross_pnl,
                COUNT(*)                                                AS n_trades
            FROM ranked_entries e
            JOIN ranked_exits ex
              ON ex.symbol = e.symbol AND ex.rn = e.rn
            """,
            {"sid": strategy_id, "start": start, "end": end},
        )

        row = cur.fetchone()

    if not row or not row["n_trades"]:
        return _empty

    total_fees    = float(row["total_fees"]       or 0.0)
    entry_slip    = float(row["entry_slippage"]   or 0.0)
    exit_slip     = float(row["exit_slippage"]    or 0.0)
    gross_pnl     = float(row["gross_pnl"]        or 0.0)
    slippage_cost = entry_slip + exit_slip
    total_pnl     = gross_pnl - total_fees + slippage_cost

    return PnLComponents(
        strategy_id=strategy_id,
        period_start=start.isoformat(),
        period_end=end.isoformat(),
        total_pnl=total_pnl,
        fee_drag=-abs(total_fees),
        slippage_cost=slippage_cost,
        funding_drag=0.0,           # Not available until Phase 9 (ClickHouse)
        funding_drag_partial=True,  # UI: display as "N/A — pending Phase 9"
        alpha_pnl=total_pnl + abs(total_fees) - slippage_cost,
        n_trades=int(row["n_trades"]),
        avg_hold_bars=0.0,          # TODO Phase 9: compute from entry/exit timestamps
    )


def pnl_components_to_dict(p: PnLComponents) -> dict:
    """Serialise PnLComponents to a JSON-safe dict."""
    return asdict(p)
