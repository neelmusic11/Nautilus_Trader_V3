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
    assert "THEN NULL ELSE COALESCE(t.realized_pnl, 0) END AS realized_pnl" in sql
    assert "COALESCE(t.unrealized_pnl, 0) AS unrealized_pnl" in sql
    assert "COALESCE(t.capital_deployed, 0) AS capital_deployed" in sql
    assert "COALESCE(c.net_exposure, t.capital_deployed, 0) AS capital_deployed" not in sql
    assert "'live_trades_day:2026-07-28:Asia/Dubai' AS accounting_source" in sql


def test_capital_summary_exposes_usdt_only_coverage_and_degraded_reporting_guard():
    src = REPORTS.read_text()
    handler = src[src.index("def get_capital_summary") : src.index('@router.get("/reports/accounting-drift")')]
    sql = src[src.index("def _capital_summary_sql") : src.index('@router.get("/reports/capital-summary")')]

    assert "currency: str = Query(default=\"USDT\")" in handler
    assert "_require_usdt_currency(currency)" in handler
    assert '"currency": "USDT"' in handler
    assert '"conversion_applied": False' in handler
    assert '"coverage"' in handler
    assert '"closed_total"' in handler
    assert '"closed_verified"' in handler
    assert '"closed_unknown"' in handler
    assert '"status": "degraded"' in handler
    assert '"risk_capital_complete": False' in handler
    assert '"reporting_only_not_risk_capital"' in handler

    assert "closed_total_count" in sql
    assert "closed_verified_count" in sql
    assert "closed_unknown_count" in sql
    assert "unknown_pnl_rows" in sql
    assert "ELSE 0 END) AS realized_pnl" not in sql


def test_unknown_pnl_candidate_report_is_read_only_and_period_scoped():
    src = REPORTS.read_text()
    block = src[
        src.index("def get_unknown_pnl_candidates")
        : src.index('@router.get("/reports/portfolio-realized-pnl")')
    ]

    assert '@router.get("/reports/pnl-unknown-candidates")' in src
    assert "period: str = Query(default=\"all\")" in block
    assert "_UNKNOWN_PNL_PERIODS" in block
    assert "currency: str = Query(default=\"USDT\")" in block
    assert "_require_usdt_currency(currency)" in block
    assert 'f"({_DERIVED_PNL_SQL}) IS NULL"' in block
    assert "status IN ('closed','reconciled_closed')" in block
    for mutating in ("INSERT ", "UPDATE ", "DELETE ", "REPAIR", "FIX"):
        assert mutating not in block
