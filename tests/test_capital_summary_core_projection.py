from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "nui/manager/routers/reports.py"


def test_capital_summary_prefers_nt_core_projection_with_live_trades_fallback():
    src = REPORTS.read_text()
    block = src[src.index("def _capital_summary_sql") : src.index('@router.get("/reports/capital-summary")')]

    assert "nt_core_portfolio_snapshots" in block
    assert "latest_core" in block
    assert "DISTINCT ON (strategy_id, currency)" in block
    assert "COALESCE(c.realized_pnl, t.realized_pnl, 0)" in block
    assert "COALESCE(c.unrealized_pnl, t.unrealized_pnl, 0)" in block
    assert "COALESCE(c.net_exposure, t.capital_deployed, 0)" in block
    assert "nt_core_portfolio" in block
    assert "live_trades_fallback" in block


def test_capital_summary_checks_core_table_before_querying_it():
    src = REPORTS.read_text()
    handler = src[src.index("def get_capital_summary") : src.index('@router.get("/reports/portfolio-realized-pnl")')]

    assert "to_regclass('public.nt_core_portfolio_snapshots')" in handler
    assert "_capital_summary_sql(use_core=use_core)" in handler
