from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "nui/manager/routers/reports.py"


def test_capital_summary_uses_shared_db_projection_function():
    src = REPORTS.read_text()
    block = src[src.index("def _capital_summary_sql") : src.index("def _adapt_capital_summary_row")]
    migration = (ROOT / "postgres/init/55_strategy_capital_pnl_summary.sql").read_text()

    assert "strategy_capital_pnl_summary" in block
    assert "SELECT *" in block
    assert "FROM strategy_capital_pnl_summary" in block
    assert "nt_core_portfolio_snapshots" not in block
    assert "latest_equity" in migration
    assert "equity_snapshots" in migration
    assert "COALESCE(e.open_pnl, t.live_trade_unrealized_pnl, 0)" in migration
    assert "open_mark_notional" in migration
    assert "verified_realized_pnl(" in migration
    assert "COALESCE(c.net_exposure, t.capital_deployed, 0)" not in block
    assert "capital_summary_db_function" in block
    assert "trade_date_override" in block
    assert "Asia/Dubai" in block


def test_capital_summary_checks_core_table_without_reading_legacy_date_override():
    src = REPORTS.read_text()
    handler = src[src.index("def get_capital_summary") : src.index('@router.get("/reports/portfolio-realized-pnl")')]

    assert "to_regclass('public.nt_core_portfolio_snapshots')" in handler
    assert "capital_summary_trade_date_override" not in handler
    assert "trade_date_override=None" in handler
    assert '"reporting_timezone": REPORTING_TIMEZONE' in handler


def test_capital_summary_trade_date_override_keeps_live_trades_deployed_and_trade_pnl():
    from nui.manager.routers.reports import _capital_summary_sql

    sql = _capital_summary_sql(use_core=True, trade_date_override="2026-07-28")

    assert "DATE '2026-07-28'" in sql
    assert "strategy_capital_pnl_summary" in sql
    assert "COALESCE(c.net_exposure, t.capital_deployed, 0) AS capital_deployed" not in sql


def test_capital_summary_sql_accepts_report_currency_without_hardcoded_pnl_path():
    from nui.manager.routers.reports import _capital_summary_sql

    sql = _capital_summary_sql(use_core=False, report_currency="USDC")

    assert "strategy_capital_pnl_summary('USDC'" in sql
    assert "'USDC'" in sql
    assert "verified_realized_pnl(" not in sql


def test_capital_summary_sql_surfaces_unknown_pnl_rows_without_row_zero_fill():
    from nui.manager.routers.reports import _capital_summary_sql

    sql = _capital_summary_sql(use_core=False)
    realized_fn = (ROOT / "postgres/init/54_verified_realized_pnl_function.sql").read_text()
    summary_fn = (ROOT / "postgres/init/55_strategy_capital_pnl_summary.sql").read_text()

    assert "strategy_capital_pnl_summary" in sql
    assert "unknown_pnl_rows" in summary_fn
    assert "COUNT(*) FILTER" in summary_fn
    assert "verified_realized_pnl(" in summary_fn
    assert "ELSE NULL" in realized_fn
    assert "THEN {_DERIVED_PNL_SQL} ELSE 0" not in sql


def test_capital_summary_row_uses_realized_only_deployable_capital():
    from nui.manager.routers.reports import _adapt_capital_summary_row

    item = _adapt_capital_summary_row(
        {
            "strategy_id": "s1",
            "strategy_name": "Strategy 1",
            "allocated_capital": 400,
            "open_reserved_entry_capital": 80,
            "open_mark_notional": 120,
            "realized_pnl": 50,
            "unrealized_pnl": 100,
            "pnl_7d": 7,
            "unknown_pnl_rows": 2,
            "accounting_source": "live_trades_fallback",
        }
    )

    assert item["verified_realized_pnl"] == 50
    assert item["realized_pnl"] == 50
    assert item["net_pnl"] == 150
    assert item["realized_capital"] == 450
    assert item["current_capital"] == 450
    assert item["capital_available"] == 370
    assert item["marked_equity"] == 550
    assert item["capital_deployed"] == 80
    assert item["open_mark_notional"] == 120
    assert item["unknown_pnl_rows"] == 2


def test_capital_summary_adapter_preserves_zero_open_reserved():
    from nui.manager.routers.reports import _adapt_capital_summary_row

    item = _adapt_capital_summary_row(
        {
            "strategy_id": "s1",
            "allocated_capital": 400,
            "open_reserved_entry_capital": 0,
            "capital_deployed": 99,
            "realized_pnl": 0,
            "unrealized_pnl": 0,
        }
    )

    assert item["open_reserved_entry_capital"] == 0
    assert item["capital_deployed"] == 0
    assert item["capital_available"] == 400
