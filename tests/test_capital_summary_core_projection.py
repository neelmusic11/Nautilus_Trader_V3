from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "nui/manager/routers/reports.py"


def test_capital_summary_uses_live_trades_deployed_with_nt_core_pnl_projection():
    src = REPORTS.read_text()
    block = src[src.index("def _capital_summary_sql") : src.index('@router.get("/reports/capital-summary")')]

    assert "nt_core_portfolio_snapshots" in block
    assert "latest_core" in block
    assert "DISTINCT ON (strategy_id, currency)" in block
    assert "COALESCE(c.realized_pnl, t.realized_pnl, 0)" in block
    assert "COALESCE(c.unrealized_pnl, t.unrealized_pnl, 0)" in block
    assert "COALESCE(t.capital_deployed, 0)" in block
    assert "COALESCE(c.net_exposure, t.capital_deployed, 0)" not in block
    assert "nt_core_portfolio" in block
    assert "live_trades_fallback" in block
    assert "trade_date_override" in block
    assert "live_trades_day:" in block
    assert "Asia/Dubai" in block


def test_capital_summary_checks_core_table_before_querying_it():
    src = REPORTS.read_text()
    handler = src[src.index("def get_capital_summary") : src.index('@router.get("/reports/portfolio-realized-pnl")')]

    assert "to_regclass('public.nt_core_portfolio_snapshots')" in handler
    assert "_read_capital_summary_trade_date_override(cur)" in handler
    assert "trade_date_override=trade_date_override" in handler


def test_capital_summary_trade_date_override_keeps_live_trades_deployed_and_trade_pnl():
    from nui.manager.routers.reports import _capital_summary_sql

    sql = _capital_summary_sql(use_core=True, trade_date_override="2026-07-28")

    assert "DATE '2026-07-28'" in sql
    assert "AT TIME ZONE 'Asia/Dubai'" in sql
    assert "COALESCE(t.realized_pnl, 0) AS realized_pnl" in sql
    assert "COALESCE(t.unrealized_pnl, 0) AS unrealized_pnl" in sql
    assert "COALESCE(t.capital_deployed, 0) AS capital_deployed" in sql
    assert "COALESCE(c.net_exposure, t.capital_deployed, 0) AS capital_deployed" not in sql
    assert "'live_trades_day:2026-07-28:Asia/Dubai' AS accounting_source" in sql
