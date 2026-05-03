"""Sanity tests for handler dispatch + payload shape."""
from __future__ import annotations

import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from handlers import dispatch  # noqa: E402


class _RecordingCursor:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def execute(self, sql: str, params=None):
        self.calls.append((sql.strip().split("\n")[0], params))


def test_dispatch_unknown_topic_does_not_raise():
    cur = _RecordingCursor()
    dispatch("foo.bar.baz", {}, cur)
    assert cur.calls == []


def test_position_opened_inserts_into_position():
    cur = _RecordingCursor()
    dispatch(
        "events.position.opened",
        {
            "position_id": "BTCUSDT-PERP.BINANCE-NS4DCA-OPEN1",
            "trader_id": "NS4DCA",
            "strategy_id": "ns4dca_ctl_binance_nt",
            "instrument_id": "BTCUSDT-PERP.BINANCE",
            "account_id": "BINANCE-FUTURES-master",
            "side": "LONG",
            "quantity": "0.001",
            "avg_px_open": "65000",
            "ts_event": 1234567890,
        },
        cur,
    )
    assert any('INSERT INTO "position"' in sql for sql, _ in cur.calls)


def test_order_filled_inserts_event_and_updates_order_and_inserts_trade():
    cur = _RecordingCursor()
    dispatch(
        "events.order.filled",
        {
            "client_order_id": "C1",
            "trade_id": "T1",
            "instrument_id": "BTCUSDT-PERP.BINANCE",
            "account_id": "BINANCE-FUTURES-master",
            "side": "BUY",
            "filled_qty": "0.001",
            "last_qty": "0.001",
            "last_px": "65000",
            "quantity": "0.001",
            "ts_event": 1234567890,
            "ts_init": 1234567880,
        },
        cur,
    )
    sqls = [sql for sql, _ in cur.calls]
    assert any('INSERT INTO "order_event"' in s for s in sqls), f"missing order_event insert in {sqls}"
    assert any('UPDATE "order"' in s for s in sqls), f"missing order update in {sqls}"
    assert any('INSERT INTO "trade"' in s for s in sqls), f"missing trade insert in {sqls}"


def test_account_state_upserts_account_and_logs_event():
    cur = _RecordingCursor()
    dispatch(
        "events.account.state",
        {
            "account_id": "BINANCE-SPOT-master",
            "account_type": "CASH",
            "base_currency": "USDT",
            "is_reported": True,
            "ts_event": 1234567890,
        },
        cur,
    )
    sqls = [sql for sql, _ in cur.calls]
    assert any('INSERT INTO "account_event"' in s for s in sqls)
    assert any('INSERT INTO "account"' in s for s in sqls)
