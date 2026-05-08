"""Sanity tests for handler dispatch with real-shape NT-core v1.224.0 payloads.

The payloads below were captured from a live `nt-v3-ns4dca-ctl` Redis stream
on 2026-05-03. They reflect actual on-the-wire event structure.
"""
from __future__ import annotations

import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from handlers import dispatch  # noqa: E402
from translator import is_skip_topic  # noqa: E402


# ─── translator topic skip ──────────────────────────────────────────────────

def test_is_skip_topic_skips_health_heartbeat():
    # NT-core publishes a plain ISO-8601 string on this topic when
    # nt.message_bus.heartbeat_interval_secs > 0 (s1-vd / s1-vd-v12-bidir).
    # Decoding as msgpack would raise; we drain without decode.
    assert is_skip_topic("health:heartbeat") is True


def test_is_skip_topic_passes_domain_events():
    assert is_skip_topic("events.order.Newstrategy4dcaCTL_NTStrategy-000") is False
    assert is_skip_topic("events.position.X") is False
    assert is_skip_topic("events.fills.AAVEUSDT.BINANCE") is False
    assert is_skip_topic("data.instrument.BINANCE.ETHBTC") is False
    assert is_skip_topic("events.system.DataEngine") is False


def test_is_skip_topic_skips_any_health_subtopic():
    # Defensive: any future health:* sub-topic gets the same treatment.
    assert is_skip_topic("health:liveness") is True
    assert is_skip_topic("health:") is True


class _RecordingCursor:
    """Test stub that records execute() calls and exposes a configurable
    rowcount so handlers that branch on `cur.rowcount` (e.g. position_events
    upsert-on-miss) work correctly under test.

    Default rowcount is 1 (happy path: UPDATE matched a row). Override per
    test via `cur.rowcount = 0` after construction to exercise the
    synthesize-then-retry fallback path.
    """

    def __init__(self):
        self.calls: list[tuple[str, object]] = []
        self.rowcount: int = 1

    def execute(self, sql: str, params=None):
        # capture the leading SQL keyword + first quoted table for assertion clarity
        self.calls.append((sql.strip().split("\n")[0], params))


# ─── dispatch sanity ────────────────────────────────────────────────────────

def test_dispatch_skips_unknown_payload_type():
    cur = _RecordingCursor()
    dispatch("foo.bar.baz", {"type": "TotallyMadeUpEvent"}, cur)
    assert cur.calls == []


def test_dispatch_skips_skip_types():
    cur = _RecordingCursor()
    dispatch("data.quotes.BINANCE.BTCUSDT", {"type": "QuoteTick"}, cur)
    dispatch("events.system.DataEngine", {"type": "ComponentStateChanged"}, cur)
    assert cur.calls == []


def test_dispatch_handles_non_dict_payload():
    cur = _RecordingCursor()
    dispatch("data.foo", b"raw bytes", cur)
    assert cur.calls == []


# ─── instrument handler ─────────────────────────────────────────────────────

def test_crypto_perpetual_routes_to_instrument_handler():
    # Phase 2.3 regression: at-v11-ho futures surfaced that NT-core publishes
    # Binance USD-M perpetuals as `CryptoPerpetual` (not `Crypto`), so the
    # translator silently dropped them and subsequent Position events
    # FK-violated against the empty instrument table for futures pairs.
    cur = _RecordingCursor()
    dispatch(
        "data.instrument.BINANCE.BNBUSDT-PERP",
        {
            "type": "CryptoPerpetual",
            "id": "BNBUSDT-PERP.BINANCE",
            "raw_symbol": "BNBUSDT",
            "base_currency": "BNB",
            "quote_currency": "USDT",
            "settlement_currency": "USDT",
            "is_inverse": False,
            "price_precision": 3,
            "price_increment": "0.010",
            "size_precision": 2,
            "size_increment": "0.01",
            "multiplier": "1",
            "lot_size": "1",
            "max_quantity": "10000.00",
            "min_quantity": "0.01",
            "max_notional": None,
            "min_notional": "5.00000000 USDT",
            "max_price": "100000.000",
            "min_price": "6.600",
            "margin_init": "1",
            "margin_maint": "1",
            "maker_fee": "0.000200",
            "taker_fee": "0.000500",
            "ts_event": 1777453269216999936,
            "ts_init": 1777806133088255611,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    assert any('INSERT INTO "instrument"' in s for s in sqls), (
        f"CryptoPerpetual dispatch failed; calls={sqls}"
    )
    assert any('INSERT INTO "currency"' in s for s in sqls)


def test_currency_pair_upserts_currency_stubs_and_instrument():
    cur = _RecordingCursor()
    dispatch(
        "data.instrument.BINANCE.ETHBTC",
        {
            "type": "CurrencyPair",
            "id": "ETHBTC.BINANCE",
            "raw_symbol": "ETHBTC",
            "base_currency": "ETH",
            "quote_currency": "BTC",
            "price_precision": 8,
            "price_increment": "0.00001000",
            "size_precision": 8,
            "size_increment": "0.00010000",
            "margin_init": 0,
            "margin_maint": 0,
            "ts_event": 1777772372187000064,
            "ts_init": 1777772378000086121,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    assert any('INSERT INTO "currency"' in s for s in sqls), f"no currency stub in {sqls}"
    assert any('INSERT INTO "instrument"' in s for s in sqls), f"no instrument insert in {sqls}"


# ─── order handler ──────────────────────────────────────────────────────────

def test_order_accepted_inserts_order_event_and_upserts_order():
    cur = _RecordingCursor()
    dispatch(
        "events.order.Newstrategy4dcaCTL_NTStrategy-000",
        {
            "type": "OrderAccepted",
            "trader_id": "NS4DCA-CTL-BINANCE-NT",
            "strategy_id": "Newstrategy4dcaCTL_NTStrategy-000",
            "instrument_id": "AAVEUSDT.BINANCE",
            "client_order_id": "e210694c-798e-4d81-bb75-e008f2c090ca",
            "venue_order_id": "473728430",
            "account_id": "BINANCE-SPOT-master",
            "event_id": "81b82464-4cf6-46b5-8b8d-005fff1ee3d6",
            "ts_event": 1776932945803000064,
            "ts_init": 1777772381731741946,
            "reconciliation": True,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    assert any('INSERT INTO "order_event"' in s for s in sqls)
    assert any('INSERT INTO "order"' in s for s in sqls)
    assert any('INSERT INTO "trader"' in s for s in sqls)
    assert any('INSERT INTO "account"' in s for s in sqls)
    assert any('INSERT INTO "strategy"' in s for s in sqls)


def test_order_filled_writes_event_order_update_and_trade():
    cur = _RecordingCursor()
    dispatch(
        "events.fills.AAVEUSDT.BINANCE",
        {
            "type": "OrderFilled",
            "trader_id": "NS4DCA-CTL-BINANCE-NT",
            "strategy_id": "Newstrategy4dcaCTL_NTStrategy-000",
            "instrument_id": "AAVEUSDT.BINANCE",
            "client_order_id": "e210694c-798e-4d81-bb75-e008f2c090ca",
            "venue_order_id": "473728430",
            "account_id": "BINANCE-SPOT-master",
            "trade_id": "27977256",
            "position_id": "AAVEUSDT.BINANCE-Newstrategy4dcaCTL_NTStrategy-000",
            "order_side": "BUY",
            "order_type": "MARKET",
            "last_qty": "2.95700000",
            "last_px": "91.55000000",
            "currency": "USDT",
            "commission": "0.00295700 AAVE",
            "liquidity_side": "TAKER",
            "event_id": "7d4d7da4-1e1a-4e5c-92dd-daa297fe4b3f",
            "ts_event": 1776932945803000064,
            "ts_init": 1777772381733418004,
            "reconciliation": True,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    assert any('INSERT INTO "order_event"' in s for s in sqls)
    assert any('INSERT INTO "order"' in s for s in sqls)
    assert any('INSERT INTO "trade"' in s for s in sqls)


def test_order_canceled_updates_status():
    cur = _RecordingCursor()
    dispatch(
        "events.order.X",
        {
            "type": "OrderCanceled",
            "strategy_id": "X",
            "client_order_id": "C1",
            "event_id": "evt-1",
            "ts_event": 1, "ts_init": 1,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    assert any('INSERT INTO "order_event"' in s for s in sqls)
    # _on_terminal is upsert-on-miss: INSERT ... ON CONFLICT (id) DO UPDATE
    # rather than a bare UPDATE, so that a terminal event arriving before
    # OrderInitialized doesn't silently drop. Match either form so the test
    # survives future refactors of the same idempotency intent.
    assert any('INSERT INTO "order"' in s or 'UPDATE "order"' in s for s in sqls)


# ─── position handler ───────────────────────────────────────────────────────

def test_position_opened_inserts_with_all_required_fields():
    cur = _RecordingCursor()
    dispatch(
        "events.position.Newstrategy4dcaCTL_NTStrategy-000",
        {
            "type": "PositionOpened",
            "trader_id": "NS4DCA-CTL-BINANCE-NT",
            "strategy_id": "Newstrategy4dcaCTL_NTStrategy-000",
            "instrument_id": "AAVEUSDT.BINANCE",
            "position_id": "AAVEUSDT.BINANCE-Newstrategy4dcaCTL_NTStrategy-000",
            "account_id": "BINANCE-SPOT-master",
            "opening_order_id": "e210694c-798e-4d81-bb75-e008f2c090ca",
            "entry": "BUY",
            "side": "LONG",
            "signed_qty": 2.954043,
            "quantity": "2.95404300",
            "peak_qty": "2.95404300",
            "currency": "USDT",
            "avg_px_open": 91.55,
            "realized_pnl": "0.00000000 USDT",
            "duration_ns": "0",
            "event_id": "eeeee16b-a2af-4301-8748-cbf8d1735a70",
            "ts_event": 1776932945803000064,
            "ts_init": 1777772381733506365,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    assert any('INSERT INTO "position"' in s for s in sqls), f"no position insert in {sqls}"
    # FKs upserted
    assert any('INSERT INTO "trader"' in s for s in sqls)
    assert any('INSERT INTO "strategy"' in s for s in sqls)
    assert any('INSERT INTO "account"' in s for s in sqls)
    assert any('INSERT INTO "currency"' in s for s in sqls)


def test_position_changed_updates_existing_row():
    cur = _RecordingCursor()
    dispatch(
        "events.position.X",
        {
            "type": "PositionChanged",
            "trader_id": "T",
            "strategy_id": "X",
            "position_id": "P1",
            "account_id": "A",
            "signed_qty": 3.05,
            "quantity": "3.05",
            "peak_qty": "3.05",
            "avg_px_open": 91.93,
            "avg_px_close": 0.0,
            "realized_pnl": "0",
            "unrealized_pnl": "34.7",
            "ts_event": 1, "ts_init": 1,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    assert any('UPDATE "position"' in s for s in sqls)


def test_position_closed_sets_ts_closed_and_realized():
    cur = _RecordingCursor()
    dispatch(
        "events.position.X",
        {
            "type": "PositionClosed",
            "trader_id": "T",
            "strategy_id": "X",
            "position_id": "P1",
            "account_id": "A",
            "closing_order_id": "C99",
            "avg_px_close": 95.0,
            "realized_pnl": "+10 USDT",
            "duration_ns": "1000",
            "ts_event": 2, "ts_init": 2,
            "ts_closed": 2,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    assert any('UPDATE "position"' in s for s in sqls)


def test_position_changed_synthesizes_base_row_on_rowcount_zero():
    """Out-of-order delivery: PositionChanged arrives before PositionOpened.

    The first UPDATE matches 0 rows → handler synthesizes a base row via
    _on_opened (INSERT) and retries the UPDATE so the change isn't lost.
    """
    cur = _RecordingCursor()
    cur.rowcount = 0  # simulate "no row yet"
    dispatch(
        "events.position.X",
        {
            "type": "PositionChanged",
            "trader_id": "T",
            "strategy_id": "X",
            "instrument_id": "AAVEUSDT.BINANCE",
            "position_id": "P1",
            "account_id": "A",
            "entry": "BUY",
            "side": "LONG",
            "signed_qty": 3.05,
            "quantity": "3.05",
            "peak_qty": "3.05",
            "currency": "USDT",
            "avg_px_open": 91.93,
            "avg_px_close": 0.0,
            "realized_pnl": "0",
            "unrealized_pnl": "34.7",
            "ts_event": 1, "ts_init": 1,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    update_sqls = [s for s in sqls if 'UPDATE "position"' in s]
    insert_sqls = [s for s in sqls if 'INSERT INTO "position"' in s]
    # Initial UPDATE → synth INSERT → retry UPDATE: at least 2 UPDATEs and 1 INSERT.
    assert len(update_sqls) >= 2, f"expected synth-then-retry, got UPDATEs={update_sqls}"
    assert len(insert_sqls) >= 1, f"expected synth INSERT, got INSERTs={insert_sqls}"


def test_position_closed_synthesizes_base_row_on_rowcount_zero():
    """Out-of-order delivery: PositionClosed arrives before PositionOpened.

    Mirror of the PositionChanged synth path — see _on_closed in
    handlers/position_events.py.
    """
    cur = _RecordingCursor()
    cur.rowcount = 0
    dispatch(
        "events.position.X",
        {
            "type": "PositionClosed",
            "trader_id": "T",
            "strategy_id": "X",
            "instrument_id": "AAVEUSDT.BINANCE",
            "position_id": "P1",
            "account_id": "A",
            "entry": "BUY",
            "side": "LONG",
            "signed_qty": 0.0,
            "quantity": "0",
            "currency": "USDT",
            "avg_px_open": 91.55,
            "closing_order_id": "C99",
            "avg_px_close": 95.0,
            "realized_pnl": "+10 USDT",
            "duration_ns": "1000",
            "ts_event": 2, "ts_init": 2,
            "ts_closed": 2,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    update_sqls = [s for s in sqls if 'UPDATE "position"' in s]
    insert_sqls = [s for s in sqls if 'INSERT INTO "position"' in s]
    assert len(update_sqls) >= 2, f"expected synth-then-retry, got UPDATEs={update_sqls}"
    assert len(insert_sqls) >= 1, f"expected synth INSERT, got INSERTs={insert_sqls}"


# ─── account handler ────────────────────────────────────────────────────────

def test_account_state_writes_event_and_upserts_account():
    cur = _RecordingCursor()
    dispatch(
        "events.account.BINANCE-SPOT-master",
        {
            "type": "AccountState",
            "account_id": "BINANCE-SPOT-master",
            "account_type": "CASH",
            "base_currency": None,
            "balances": [
                {"type": "AccountBalance", "total": "0.00000000",
                 "locked": "0.00000000", "free": "0.00000000", "currency": "BTC"},
            ],
            "margins": [],
            "reported": True,
            "info": {},
            "event_id": "7c998806-a535-4049-81c1-4a79746e9179",
            "ts_event": 1777652711823000064,
            "ts_init": 1777772378641285655,
        },
        cur,
    )
    sqls = [s for s, _ in cur.calls]
    assert any('INSERT INTO "account_event"' in s for s in sqls)
    assert any('INSERT INTO "account"' in s for s in sqls)
