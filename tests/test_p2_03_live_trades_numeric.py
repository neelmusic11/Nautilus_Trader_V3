"""T-P2-03 — live_trades money columns dual-write NUMERIC companions + NUMERIC-primary reads.

Q-P2b (operator 2026-07-04): MONEY-ONLY. The 8 money columns (entry_price, exit_price,
qty, pnl_usdt, fee_usdt, stake_amount, current_price, upnl_usdt) get NUMERIC(20,8)
companions; the SDK writer must dual-write the companions it owns, the reader must prefer
the companion, and the kill-switch daily-loss SUM must aggregate in NUMERIC.

These are behavioural SQL-emission tests (fake connection captures the exact SQL+params the
writer runs) + a query-construction test for the kill-switch aggregation + a pure-function
test for the reader shape — mirroring tests/test_pg_trade_writer.py and
tests/test_kill_switch_pnl_units.py. They go RED against origin/main and GREEN once the
dual-write / read-switch land. Migration 003_live_trades_numeric adds the 3 missing
companions + backfills; its live effect is proven by the dry-run in the FIX_LOG.

fee_usdt is NOT written by the SDK writer (the _CLOSE_SET clause omits it — it is the
bridge's column); its companion is covered by the bridge dual-write + the backfill, not here.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


# ── fake connection: capture the SQL + params the writer emits ─────────────────
class _RecordingCursor:
    def __init__(self, log: list) -> None:
        self.log = log
        self.rowcount = 1

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.log.append((sql, params))

    def fetchone(self):
        return (777,)


class _RecordingConn:
    def __init__(self) -> None:
        self.closed = 0
        self.executed: list = []
        self.committed = False

    def cursor(self):
        return _RecordingCursor(self.executed)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass


def _writer():
    from nui.sdk.pg_trade_writer import PgTradeWriter
    w = PgTradeWriter(strategy_id="S11", venue="BINANCE")
    w._conn = _RecordingConn()
    return w


def _stmts(writer, verb: str) -> list[tuple[str, tuple]]:
    return [
        (s, p)
        for s, p in writer._conn.executed
        if s.strip().lower().startswith(verb)
        or (verb == "update" and "update live_trades" in s.lower())
    ]


# ── 1. open INSERT dual-writes entry/qty/stake companions ──────────────────────
def test_open_insert_writes_numeric_companions():
    w = _writer()
    w.log_trade_open(
        symbol="BTC", direction="long", entry_price=100.0, qty=2.0,
        entry_time_ns=1_700_000_000_000_000_000, strategy_version="v1",
        month_key="2026-07", theta=0.0, alpha=0.0, l_val=0.0,
        is_sharpe=0.0, weight=0.0, dry_run=True, stake_amount=200.0,
    )  # nt_position_id omitted → straight to the INSERT path
    inserts = [s for s, _ in _stmts(w, "insert") if "live_trades" in s.lower()]
    assert inserts, "log_trade_open must emit an INSERT INTO live_trades"
    sql = inserts[0]
    for col in ("entry_price_num", "qty_num", "stake_amount_num"):
        assert re.search(rf"\b{col}\b", sql), f"open INSERT must dual-write {col}: {sql}"


# ── 2. close UPDATE dual-writes exit_price/pnl companions ───────────────────────
def test_close_update_writes_numeric_companions():
    w = _writer()
    w.log_trade_close(
        symbol="BTC", entry_time_ns=1_700_000_000_000_000_000,
        exit_price=110.0, exit_time_ns=1_700_000_100_000_000_000,
        exit_reason="stop", pnl_pct=10.0, pnl_abs=20.0, hold_bars=5, hold_hours=1.0,
        nt_position_id="BTC-1",
        account_id="BINANCE-FUTURES-master",
        declared_position_mode="HEDGING",
        position_mode_source="runner_config",
        instrument_id="BTCUSDT-PERP.BINANCE",
        nt_strategy_id="TEST-STRATEGY-T1",
    )
    updates = [s for s, _ in _stmts(w, "update") if "live_trades" in s.lower()]
    assert updates, "log_trade_close must emit an UPDATE live_trades"
    sql = updates[0]
    for col in ("exit_price_num", "pnl_usdt_num"):
        assert re.search(rf"\b{col}\b\s*=", sql), f"_CLOSE_SET must dual-write {col}: {sql}"


# ── 3. update_open_upnl dual-writes current_price/upnl companions ───────────────
def test_upnl_update_writes_numeric_companions():
    w = _writer()
    w.update_open_upnl([{
        "nt_position_id": "BTC-1",
        "current_price": 105.0,
        "upnl_usdt": 10.0,
        "account_id": "BINANCE-FUTURES-master",
        "declared_position_mode": "HEDGING",
        "position_mode_source": "runner_config",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "nt_strategy_id": "TEST-STRATEGY-T1",
    }])
    updates = [s for s, _ in _stmts(w, "update") if "live_trades" in s.lower()]
    assert updates, "update_open_upnl must emit an UPDATE live_trades"
    joined = "\n".join(updates)
    for col in ("current_price_num", "upnl_usdt_num"):
        assert re.search(rf"\b{col}\b\s*=", joined), f"upnl UPDATE must dual-write {col}: {joined}"


# ── 4. reader prefers the NUMERIC companion over the float column ───────────────
def test_reader_prefers_numeric_companion():
    pytest.importorskip("psycopg2")
    from decimal import Decimal
    from nui.manager.pg_trades import _pg_row_to_sqlite_shape
    row = {
        "id": 1, "strategy_id": "S11", "symbol": "BTC", "direction": "long",
        "status": "open", "pos_dir": 1,
        "entry_price": 999.0, "entry_price_num": Decimal("123.45000000"),
        "qty": 999.0, "qty_num": Decimal("2.00000000"),
        "exit_price": None,
        "pnl_usdt": 999.0, "pnl_usdt_num": Decimal("12.34000000"),
        "fee_usdt": 999.0, "fee_usdt_num": Decimal("0.12000000"),
        "current_price": 999.0, "current_price_num": Decimal("124.56000000"),
        "upnl_usdt": 999.0, "upnl_usdt_num": Decimal("2.22000000"),
        "stake_amount": None,
    }
    shaped = _pg_row_to_sqlite_shape(row)
    assert abs(shaped["entry_price"] - 123.45) < 1e-9, (
        f"reader must prefer entry_price_num (123.45) over the float (999.0); got "
        f"{shaped['entry_price']}"
    )
    assert abs(shaped["amount"] - 2.0) < 1e-9, "reader must prefer qty_num over the float qty"
    assert abs(shaped["current_price"] - 124.56) < 1e-9, "reader must prefer current_price_num"
    assert abs(shaped["unrealized_pnl"] - 2.22) < 1e-9, "reader must prefer upnl_usdt_num"
    assert abs(shaped["pnl_abs"] - 2.22) < 1e-9, "open pnl_abs must use numeric uPnL truth"


# ── 5. kill-switch daily-loss aggregation is NUMERIC-primary ───────────────────
def test_killswitch_aggregation_uses_numeric_companion():
    pytest.importorskip("psycopg2")
    relay = ROOT / "ops" / "telegram-relay"
    if str(relay) not in sys.path:
        sys.path.insert(0, str(relay))
    import pg_live_trades
    from unittest.mock import patch

    with patch.object(pg_live_trades, "_query", return_value=[]) as q:
        pg_live_trades.get_realized_pnl_today_usdt_all()  # the kill-switch DECISION helper
    assert q.call_args is not None, "get_realized_pnl_today_usdt_all must run a query"
    sql = q.call_args[0][0]
    assert "pnl_usdt_num" in sql and "coalesce" in sql.lower(), (
        "kill-switch daily-loss SUM must aggregate COALESCE(pnl_usdt_num, pnl_usdt::numeric), "
        f"not bare SUM(pnl_usdt): {sql}"
    )


# ── 6. migration 003_live_trades_numeric: idempotent + adds the 3 companions ────
def test_migration_backfill_idempotent_and_adds_companions():
    mig = (ROOT / "alembic" / "versions" / "003_live_trades_numeric.py").read_text()
    # 3 missing companions added idempotently (loop over _NEW_COMPANIONS).
    assert '_NEW_COMPANIONS = ("stake_amount", "current_price", "upnl_usdt")' in mig
    assert "ADD COLUMN IF NOT EXISTS {col}_num numeric(20,8)" in mig
    # backfill loops over _MONEY_COLS with a NULL-guarded template (idempotent re-run).
    assert "WHERE {col}_num IS NULL AND {col} IS NOT NULL" in mig, "backfill must be NULL-guarded"
    for col in ("entry_price", "exit_price", "qty", "pnl_usdt", "fee_usdt",
                "stake_amount", "current_price", "upnl_usdt"):
        assert f'"{col}"' in mig, f"{col} must be in the backfill set (_MONEY_COLS)"


# ── 7. param-arity guard: every %s must have exactly one bound param ────────────
def test_writer_emits_matching_param_arity():
    """psycopg2 raises 'not enough/all arguments' on a %s-vs-params mismatch; the
    fake cursor can't catch that, so assert arity explicitly across the open INSERT,
    the _CLOSE_SET UPDATE, and the update_open_upnl UPDATE (the statements the
    NUMERIC-companion edits grew)."""
    calls: list[tuple[str, tuple]] = []

    w = _writer()
    w.log_trade_open(
        symbol="BTC", direction="long", entry_price=100.0, qty=2.0,
        entry_time_ns=1_700_000_000_000_000_000, strategy_version="v1",
        month_key="2026-07", theta=0.0, alpha=0.0, l_val=0.0,
        is_sharpe=0.0, weight=0.0, dry_run=True, stake_amount=200.0,
    )
    calls += w._conn.executed

    w = _writer()
    w.log_trade_close(
        symbol="BTC", entry_time_ns=1_700_000_000_000_000_000,
        exit_price=110.0, exit_time_ns=1_700_000_100_000_000_000,
        exit_reason="stop", pnl_pct=10.0, pnl_abs=20.0, hold_bars=5, hold_hours=1.0,
    )
    calls += w._conn.executed

    w = _writer()
    w.update_open_upnl([{
        "nt_position_id": "BTC-1",
        "current_price": 105.0,
        "upnl_usdt": 10.0,
        "account_id": "BINANCE-FUTURES-master",
        "declared_position_mode": "HEDGING",
        "position_mode_source": "runner_config",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "nt_strategy_id": "TEST-STRATEGY-T1",
    }])
    calls += w._conn.executed

    assert calls, "expected the writer to emit at least one parameterized statement"
    for sql, params in calls:
        assert sql.count("%s") == len(params), (
            f"param-arity mismatch: {sql.count('%s')} placeholders vs "
            f"{len(params)} params\nSQL: {sql}\nparams: {params}"
        )


# ── 8. R1 audit HIGH regression: no Decimal*float TypeError on partial dual-write ──
def test_reader_no_decimal_float_mix_on_partial_dual_write():
    """A partial-dual-write row (one money column's _num companion Decimal, its
    sibling's companion NULL → float fallback) must NOT raise Decimal*float in
    stake_amount = qty * entry_price. Pre-fix this raised out of fetch_*_trades and
    blanked the dashboard's open/closed lists. Covers BOTH mix directions."""
    pytest.importorskip("psycopg2")
    from decimal import Decimal
    from nui.manager.pg_trades import _pg_row_to_sqlite_shape

    # qty_num Decimal, entry_price_num NULL → entry_price float
    r1 = {
        "id": 2, "strategy_id": "S11", "symbol": "ETH", "direction": "long",
        "status": "open", "pos_dir": 1,
        "qty": None, "qty_num": Decimal("3.00000000"),
        "entry_price": 2000.0, "entry_price_num": None,
        "exit_price": None, "pnl_usdt": None, "fee_usdt": None,
        "current_price": None, "upnl_usdt": None, "stake_amount": None,
    }
    s1 = _pg_row_to_sqlite_shape(r1)  # must not raise
    assert abs(s1["stake_amount"] - 6000.0) < 1e-6  # 3 * 2000, in float

    # mirror: entry_price_num Decimal, qty_num NULL → qty float
    r2 = dict(r1, qty=4.0, qty_num=None, entry_price=None, entry_price_num=Decimal("2500.0"))
    s2 = _pg_row_to_sqlite_shape(r2)  # must not raise
    assert abs(s2["stake_amount"] - 10000.0) < 1e-6  # 4 * 2500
