"""Portfolio realized PnL graph contract tests."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import re
from pathlib import Path
import types

import pytest
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "nui" / "manager" / "routers" / "reports.py"
NT_DATA = ROOT / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
APP = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"


class _FakeLog:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def error(self, message: str) -> None:
        self.errors.append(str(message))


class _FakeCursor:
    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows
        self.sql = ""
        self.params = None

    def execute(self, sql, params=None) -> None:
        self.sql = str(sql)
        self.params = list(params or [])

    def fetchall(self):
        return self.rows

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _FakeConn:
    def __init__(self, rows: list[dict]) -> None:
        self.cursor_obj = _FakeCursor(rows)

    def cursor(self, *_, **__):
        return self.cursor_obj

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _FakePool:
    def __init__(self, rows: list[dict]) -> None:
        self.conn = _FakeConn(rows)

    def connection(self):
        return self.conn


def test_reports_exposes_realized_only_portfolio_pnl_endpoint() -> None:
    src = REPORTS.read_text(encoding="utf-8")
    block = src[
        src.index("def get_portfolio_realized_pnl")
        : src.index('@router.get("/reports/trade-journal")')
    ]

    assert '@router.get("/reports/portfolio-realized-pnl")' in src
    assert "_PORTFOLIO_PNL_RANGE_CUTOFFS" in src
    assert "_PORTFOLIO_PNL_PERIODS" in src
    assert "status IN ('closed','reconciled_closed')" in block
    assert "status <> 'open'" not in block
    assert "cumulative_pnl" in block
    assert "realized_only" in block


def test_portfolio_pnl_query_does_not_concatenate_untrusted_params() -> None:
    src = REPORTS.read_text(encoding="utf-8")
    block = src[
        src.index("def get_portfolio_realized_pnl")
        : src.index('@router.get("/reports/trade-journal")')
    ]

    assert 'range: str = Query(default="All")' in block
    assert 'period: str = Query(default="day")' in block
    assert "range_key not in _PORTFOLIO_PNL_RANGE_CUTOFFS" in block
    assert "period_key not in _PORTFOLIO_PNL_PERIODS" in block
    assert "DATE_TRUNC('{period_sql}'" in block
    assert "%s" in block


def test_frontend_fetches_and_routes_portfolio_realized_pnl() -> None:
    data = NT_DATA.read_text(encoding="utf-8")
    app = APP.read_text(encoding="utf-8")

    assert "portfolioPnl:" in data
    assert "/api/v1/reports/portfolio-realized-pnl" in data
    assert "fetchPortfolioPnl" in data

    assert "function TopbarPortfolioPnl" in app
    assert "setRoute(\"portfolio-pnl\")" in app
    assert "function PortfolioPnlPage" in app
    assert "Portfolio realized PnL" in app
    assert re.search(r'root==="portfolio-pnl".*<PortfolioPnlPage', app, re.DOTALL)


def test_portfolio_realized_pnl_endpoint_returns_cumulative_rows(monkeypatch) -> None:
    from nui.manager import routers
    from nui.manager.routers import reports
    import nui.manager as manager_pkg

    rows = [
        {"ts": 1_700_000_000.0, "bucket": date(2026, 1, 1), "pnl": Decimal("10.50"), "trade_count": 2},
        {"ts": 1_700_086_400.0, "bucket": date(2026, 1, 2), "pnl": Decimal("-3.25"), "trade_count": 1},
    ]
    fake_pool = _FakePool(rows)
    fake_manager = types.SimpleNamespace(_pg_conn=fake_pool, log=_FakeLog())
    monkeypatch.setattr(manager_pkg, "manager", fake_manager, raising=False)
    monkeypatch.setattr(routers, "manager", fake_manager, raising=False)

    result = reports.get_portfolio_realized_pnl(range="All", period="day", _={"sub": "test"})

    assert result["realized_only"] is True
    assert result["summary"]["total_realized_pnl"] == pytest.approx(7.25)
    assert [p["cumulative_pnl"] for p in result["points"]] == [10.5, 7.25]
    assert "status IN ('closed','reconciled_closed')" in fake_pool.conn.cursor_obj.sql
    assert fake_pool.conn.cursor_obj.params == []


def test_portfolio_realized_pnl_endpoint_rejects_unlisted_query_values(monkeypatch) -> None:
    from nui.manager.routers import reports
    import nui.manager as manager_pkg

    fake_manager = types.SimpleNamespace(_pg_conn=_FakePool([]), log=_FakeLog())
    monkeypatch.setattr(manager_pkg, "manager", fake_manager, raising=False)

    with pytest.raises(HTTPException) as bad_range:
        reports.get_portfolio_realized_pnl(range="2Y", period="day", _={"sub": "test"})
    assert bad_range.value.status_code == 422

    with pytest.raises(HTTPException) as bad_period:
        reports.get_portfolio_realized_pnl(range="All", period="hour", _={"sub": "test"})
    assert bad_period.value.status_code == 422


def test_portfolio_realized_pnl_is_explicit_usdt_only_and_preserves_unknown(monkeypatch) -> None:
    from nui.manager import routers
    from nui.manager.routers import reports
    import nui.manager as manager_pkg

    rows = [
        {"ts": 1_700_000_000.0, "bucket": date(2026, 1, 1), "pnl": None, "trade_count": 1},
        {"ts": 1_700_086_400.0, "bucket": date(2026, 1, 2), "pnl": Decimal("4.25"), "trade_count": 1},
    ]
    fake_pool = _FakePool(rows)
    fake_manager = types.SimpleNamespace(_pg_conn=fake_pool, log=_FakeLog())
    monkeypatch.setattr(manager_pkg, "manager", fake_manager, raising=False)
    monkeypatch.setattr(routers, "manager", fake_manager, raising=False)

    with pytest.raises(HTTPException) as bad_currency:
        reports.get_portfolio_realized_pnl(
            range="All", period="day", currency="USD", _={"sub": "test"}
        )
    assert bad_currency.value.status_code == 422

    result = reports.get_portfolio_realized_pnl(
        range="All", period="day", currency="USDT", _={"sub": "test"}
    )

    assert result["currency"] == "USDT"
    assert result["conversion_applied"] is False
    assert result["points"][0]["pnl"] is None
    assert result["points"][0]["cumulative_pnl"] is None
    assert result["points"][0]["pnl_unknown"] is True
    assert result["summary"]["unknown_buckets"] == 1
