import re

from nui.sdk.pg_trade_writer import PgTradeWriter

# Match an UPDATE that assigns to the `qty` column directly, while permitting
# similarly-named columns like `filled_qty`. Looks for `SET ... qty =` with a
# word boundary before `qty` and any non-`;` chars in between.
QTY_SET_PATTERN = re.compile(r"\bSET\b[^;]*\bqty\b\s*=", re.IGNORECASE)


class _FakeCursor:
    def __init__(self, log):
        self.log = log
        self.rowcount = 1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=()):
        self.log.append((sql, params))
        if "SELECT COUNT(*)" in sql:
            self.rowcount = 0
        else:
            self.rowcount = 1

    def fetchone(self):
        return (0,)


class _FakeConn:
    def __init__(self):
        self.closed = 0
        self.executed = []
        self.committed = False

    def cursor(self):
        return _FakeCursor(self.executed)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass


def test_update_open_upnl_does_not_mutate_qty():
    writer = PgTradeWriter(strategy_id="S11", venue="BINANCE")
    writer._conn = _FakeConn()

    writer.update_open_upnl(
        [
            (
                "API3USDT.BINANCE-S11-000",
                0.3498,
                -12.5,
                "API3",
                "long",
            ),
        ],
    )

    assert writer._conn.committed is True
    update_sqls = [
        sql for sql, _params in writer._conn.executed
        if sql.strip().lower().startswith("update")
    ]
    assert update_sqls, "expected at least one UPDATE statement"
    for sql in update_sqls:
        assert not QTY_SET_PATTERN.search(sql), f"UPDATE must not assign qty: {sql}"
