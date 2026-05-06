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


class _IdempotentOpenCursor:
    def __init__(self):
        self.calls = []
        self.rowcount = 1
        self._fetches = iter([(777,), None])

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))

    def fetchone(self):
        return next(self._fetches)


class _IdempotentOpenConn:
    def __init__(self):
        self.closed = 0
        self.cursor_obj = _IdempotentOpenCursor()
        self.committed = False

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.committed = True

    def rollback(self):
        raise AssertionError("rollback should not be called")


def test_log_trade_open_reuses_existing_open_row_for_same_nt_position_id():
    writer = PgTradeWriter(strategy_id="at-v11-ho", venue="BINANCE")
    writer._conn = _IdempotentOpenConn()

    pg_id = writer.log_trade_open(
        symbol="BTC",
        direction="long",
        entry_price=100.0,
        qty=1.0,
        entry_time_ns=1_700_000_000_000_000_000,
        strategy_version="test",
        month_key="2026-05",
        theta=0.0,
        alpha=0.0,
        l_val=0.0,
        is_sharpe=0.0,
        weight=0.0,
        dry_run=False,
        nt_position_id="ATV11-BTC-1700000000123-LONG",
    )

    assert pg_id == 777
    assert writer._conn.committed is True
    assert len(writer._conn.cursor_obj.calls) == 2
    lock_sql, lock_params = writer._conn.cursor_obj.calls[0]
    select_sql, select_params = writer._conn.cursor_obj.calls[1]
    assert "pg_advisory_xact_lock" in lock_sql
    assert lock_params == ("at-v11-ho:ATV11-BTC-1700000000123-LONG",)
    assert "FROM live_trades" in select_sql
    assert "nt_position_id = %s" in select_sql
    assert select_params == ("at-v11-ho", "ATV11-BTC-1700000000123-LONG")
