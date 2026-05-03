"""
Stub upserts for FK reference tables.

Several canonical NT-core tables (`position`, `trade`, `order`, `order_event`,
`account_event`) declare FKs to reference tables (`instrument`, `trader`,
`account`, `currency`). The translator may see a position event before its
strategy has emitted the corresponding instrument metadata (e.g., on a
mid-stream startup). To avoid FK-violation crashes, every handler upserts
its FK targets via the helpers here BEFORE inserting the main row.

All upserts are `ON CONFLICT (id) DO NOTHING` — idempotent, never overwrites
real reference data populated elsewhere.
"""
from __future__ import annotations


def upsert_trader_stub(cur, trader_id: str | None) -> None:
    if not trader_id:
        return
    cur.execute(
        'INSERT INTO "trader" (id) VALUES (%s) ON CONFLICT (id) DO NOTHING',
        (trader_id,),
    )


def upsert_account_stub(cur, account_id: str | None) -> None:
    if not account_id:
        return
    cur.execute(
        'INSERT INTO "account" (id) VALUES (%s) ON CONFLICT (id) DO NOTHING',
        (account_id,),
    )


def upsert_currency_stub(cur, currency_id: str | None) -> None:
    """Stub a currency row when we encounter one in passing.

    Real currency metadata (precision, iso4217, name, type) populates via
    NT-core's CurrencyPair handler when it processes `data.instrument.*`
    events; for currencies that show up via account balances or positions
    we just need *something* in the FK target to satisfy the constraint.
    """
    if not currency_id:
        return
    cur.execute(
        'INSERT INTO "currency" (id) VALUES (%s) ON CONFLICT (id) DO NOTHING',
        (currency_id,),
    )


def upsert_strategy_stub(cur, strategy_id: str | None) -> None:
    if not strategy_id:
        return
    cur.execute(
        'INSERT INTO "strategy" (id) VALUES (%s) ON CONFLICT (id) DO NOTHING',
        (strategy_id,),
    )
