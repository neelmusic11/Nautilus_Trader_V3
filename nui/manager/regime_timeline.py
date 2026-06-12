"""
nautilus_ui/manager/regime_timeline.py

Serves regime state history from the regime_log PostgreSQL table.
Called by manager.py route GET /api/v1/strategies/{sid}/regime_timeline
"""
from __future__ import annotations


def get_regime_timeline(pg_conn, strategy_id: str, days: int = 90) -> list[dict]:
    """
    Returns chronological list of {ts, state, long_mult, short_mult} dicts
    for the most recent `days` days.

    Interval parameter note: `interval '1 day' * %s` is used so the numeric
    placeholder is resolved by psycopg2 OUTSIDE the quoted SQL string.
    INTERVAL '%s days' is WRONG — psycopg2 does not expand %s inside literals.
    """
    with pg_conn.cursor() as cur:
        # Plan 14 S3: regime_log → events(category='regime'). Column ORDER preserved
        # (callers below read r[0..3] positionally): ts, state(=type), long_mult, short_mult.
        cur.execute(
            """
            SELECT ts, type,
                   (payload->>'long_mult')::float,
                   (payload->>'short_mult')::float
            FROM events
            WHERE category = 'regime'
              AND strategy_id = %s
              AND ts > NOW() - interval '1 day' * %s
            ORDER BY ts
            """,
            (strategy_id, days),
        )
        rows = cur.fetchall()

    return [
        {
            "ts":         r[0].isoformat(),
            "state":      r[1],
            "long_mult":  r[2],
            "short_mult": r[3],
        }
        for r in rows
    ]
