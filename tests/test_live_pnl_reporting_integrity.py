"""Regression contract for live P&L reporting integrity.

These tests intentionally exercise the operator-reporting boundary only.  They
must never make historical P&L or a legacy metadata override part of a normal
live statement.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import types


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "nui/manager/routers/reports.py"
QUERIES = ROOT / "ops/telegram-relay/queries.py"
BOT = ROOT / "ops/telegram-relay/bot_handler.py"
NT_DATA = ROOT / "nui/manager/static/v3/data/nt_data.js"


class _Cursor:
    def __init__(self):
        self.sql: list[str] = []

    def execute(self, sql, _params=None):
        self.sql.append(str(sql))

    def fetchone(self):
        if "to_regclass" in self.sql[-1]:
            return {"core_table": "nt_core_portfolio_snapshots"}
        if "capital_summary_trade_date_override" in self.sql[-1]:
            return {"value": "2026-07-28"}
        return None

    def fetchall(self):
        return [
            {
                "strategy_id": "s1",
                "strategy_name": "S1",
                "allocated_capital": 100.0,
                "realized_pnl": 12.0,
                "unrealized_pnl": 3.0,
                "pnl_7d": 2.0,
            }
        ]

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _Conn:
    def __init__(self, cursor):
        self.cursor_obj = cursor

    def cursor(self, *_args, **_kwargs):
        return self.cursor_obj

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _Pool:
    def __init__(self, cursor):
        self.cursor = cursor

    def connection(self):
        return _Conn(self.cursor)


class _Log:
    def error(self, _message):
        pass


def test_ordinary_nui_capital_summary_ignores_stale_trade_date_override(monkeypatch):
    """A stale forensic setting must not select a historical live statement."""
    from nui.manager import manager as manager_pkg
    from nui.manager import routers
    from nui.manager.routers import reports

    cursor = _Cursor()
    fake_manager = types.SimpleNamespace(_pg_conn=_Pool(cursor), log=_Log())
    monkeypatch.setattr(manager_pkg, "_pg_conn", fake_manager._pg_conn, raising=False)
    monkeypatch.setattr(manager_pkg, "log", fake_manager.log, raising=False)
    monkeypatch.setattr(routers, "manager", fake_manager, raising=False)

    result = reports.get_capital_summary(_={"sub": "test"})

    assert not any("capital_summary_trade_date_override" in sql for sql in cursor.sql)
    statement_sql = cursor.sql[-1]
    assert "strategy_capital_pnl_summary('USDT', NULL)" in statement_sql
    assert result["summary"]["realized_pnl"] == 12.0
    assert result["reporting_timezone"] == "Asia/Dubai"
    assert result["realized_period"] == "all_time"


def test_telegram_ordinary_range_statements_have_one_verified_pnl_helper():
    """`/pnl` and `/pnl N` must share one Dubai-local verified-P&L primitive."""
    source = QUERIES.read_text(encoding="utf-8")
    handler = BOT.read_text(encoding="utf-8")

    assert "def get_verified_pnl_statement(" in source
    helper = source[source.index("def get_verified_pnl_statement("):]
    assert "verified_realized_pnl()" in helper
    assert 'REPORTING_TIMEZONE = "Asia/Dubai"' in source
    assert "capital_summary_trade_date_override" not in helper

    command = handler[handler.index("async def _cmd_pnl"):handler.index("async def _cmd_logs")]
    assert "get_verified_pnl_statement" in command
    assert "get_capital_pnl_statement" not in command
    assert "get_pnl_statement(days)" not in command


def test_telegram_period_message_labels_realized_and_current_open_pnl_separately():
    source = BOT.read_text(encoding="utf-8")
    formatter = source[source.index("def _build_pnl_statement_message"):source.index("def _pnl_statement_row")]

    assert "Realized P&L" in formatter
    assert "Current open P&L" in formatter
    assert "Asia/Dubai" in formatter
    assert "Net PnL" not in formatter


def test_nui_pnl_report_refresh_is_coalesced_versioned_and_reconciliation_aware():
    source = NT_DATA.read_text(encoding="utf-8")

    assert "function _schedulePnlReportRefresh(" in source
    assert "function _runPnlReportRefresh(" in source
    assert "_pnlReportDirty" in source
    assert "_pnlReportInFlight" in source
    assert "_pnlReportSequence" in source
    assert "_pnlReportAppliedSequence" in source
    assert "if (_pnlReportTimer || _pnlReportInFlight) return;" in source
    assert "if (_pnlReportDirty.capital) _schedulePnlReportRefresh(_pnlReportDirty.graph);" in source
    assert "sequence < _pnlReportAppliedSequence.capital" in source
    assert "sequence < _pnlReportAppliedSequence.graph" in source
    assert '_schedulePnlReportRefresh(true)' in source
    assert "reconciliation_status" in source
    assert "venue_absent_pending_pnl_count" in source


def test_graph_uses_dubai_local_calendar_boundaries():
    source = REPORTS.read_text(encoding="utf-8")
    graph = source[source.index("def get_portfolio_realized_pnl"):source.index('@router.get("/reports/trade-journal")')]

    assert 'REPORTING_TIMEZONE = "Asia/Dubai"' in source
    assert "exit_ts AT TIME ZONE '{REPORTING_TIMEZONE}'" in graph
    assert "bucket_ts_expr" in graph
    assert "reporting_timezone" in graph


def test_telegram_dubai_day_boundary_uses_local_calendar_days():
    relay_dir = ROOT / "ops/telegram-relay"
    if str(relay_dir) not in sys.path:
        sys.path.insert(0, str(relay_dir))
    import queries

    # 20:30 UTC is 00:30 on the next Dubai reporting day (UTC+4).
    now = datetime(2026, 10, 6, 20, 30, tzinfo=timezone.utc)
    start, end, label = queries._dubai_reporting_range(1, now=now)

    assert start.isoformat() == "2026-10-07T00:00:00+04:00"
    assert end.isoformat() == "2026-10-08T00:00:00+04:00"
    assert label == "Today (Asia/Dubai)"
