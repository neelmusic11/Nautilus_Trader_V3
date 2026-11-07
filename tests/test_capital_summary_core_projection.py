from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "nui/manager/routers/reports.py"
REVISION_014 = ROOT / "alembic/versions/014_extend_strategy_accounting.py"
MIGRATION = ROOT / "alembic/versions/015_fix_nui_pnl_misattribution.py"


def test_capital_summary_reuses_the_single_database_projection():
    src = REPORTS.read_text()
    handler = src[
        src.index("def get_capital_summary"):
        src.index('@router.get("/reports/accounting-drift")')
    ]

    assert "def _capital_summary_sql" not in src
    assert handler.count("strategy_capital_pnl_summary") == 2
    assert ",false)" in handler
    assert ",true)" in handler


def test_capital_summary_keeps_legacy_and_strategy_authority_pools_separate():
    src = REPORTS.read_text()
    handler = src[
        src.index("def get_capital_summary"):
        src.index('@router.get("/reports/accounting-drift")')
    ]

    assert "_read_capital_summary_trade_date_override(cur)" in handler
    assert "with _mgr._pg_conn.connection()" in handler
    assert "with _mgr._pg_accounting_conn.connection()" in handler
    assert "account and allocation truth never share" in handler


def test_capital_summary_trade_date_override_remains_strategy_owned_and_fail_closed():
    assert MIGRATION.exists()
    migration = MIGRATION.read_text()
    upgrade_sql = migration.split('_REVISION_015_FUNCTION = r"""', 1)[1].split(
        '"""\n\n\n_REVISION_014_FUNCTION', 1
    )[0]

    assert "p_trade_date_override" in upgrade_sql
    assert "AT TIME ZONE 'Asia/Dubai'" in upgrade_sql
    assert "live_trades_strategy_owned" in upgrade_sql
    assert "diagnostic_core_realized_pnl" in upgrade_sql
    assert "diagnostic_core_unrealized_pnl" in upgrade_sql
    assert "diagnostic_core_net_exposure" in upgrade_sql
    assert "COALESCE(core.realized_pnl,t.realized_pnl,0)" not in upgrade_sql
    assert "COALESCE(core.unrealized_pnl,t.unrealized_pnl,0)" not in upgrade_sql
    assert "attribution_conflict" in upgrade_sql


def test_capital_summary_exposes_usdt_only_coverage_and_degraded_reporting_guard():
    src = REPORTS.read_text()
    handler = src[src.index("def get_capital_summary") : src.index('@router.get("/reports/accounting-drift")')]

    assert "currency: str = Query(default=\"USDT\")" in handler
    assert "_require_usdt_currency(currency)" in handler
    assert '"currency": "USDT"' in src
    assert '"conversion_applied": False' in src
    assert '"coverage"' in src
    assert '"closed_total"' in src
    assert '"closed_verified"' in src
    assert '"closed_unknown"' in src
    assert '"status": "degraded"' in src
    assert '"risk_capital_complete": False' in src
    assert '"reporting_only_not_risk_capital"' in src
    migration = MIGRATION.read_text()
    assert "INCOMPLETE" in migration
    assert "ATTRIBUTION_CONFLICT" in migration
    assert "pnl_7d_unknown_count" in migration


def test_legacy_projection_does_not_consume_account_truth_surfaces():
    migration = MIGRATION.read_text()
    upgrade = migration.split('_REVISION_015_FUNCTION = r"""', 1)[1].split(
        '"""\n\n\n_REVISION_014_FUNCTION', 1
    )[0]

    for forbidden in (
        "venue_account_snapshots",
        "venue_account_events",
        "read_accounting_manager_account_model",
        "account_reconciliation_runs",
    ):
        assert forbidden not in upgrade


def test_revision_014_is_left_as_the_immutable_downgrade_contract():
    source = REVISION_014.read_text()
    assert 'revision = "014_extend_strategy_accounting"' in source
    assert "COALESCE(core.realized_pnl,t.realized_pnl,0)" in source
    assert "nt_core_portfolio_pnl_live_trades_deployed" in source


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
