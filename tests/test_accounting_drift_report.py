from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "nui/manager/routers/reports.py"


def test_accounting_drift_endpoint_compares_core_ledger_and_live_trades():
    src = REPORTS.read_text()

    assert '@router.get("/reports/accounting-drift")' in src
    block = src[src.index("def get_accounting_drift") : src.index("# ─────────────────────────────────────────────────────────────────────────────", src.index("def get_accounting_drift"))]
    assert "nt_core_portfolio_snapshots" in block
    assert "nt_core_closed_position_ledger" in block
    assert "live_trades" in block
    assert "ACCOUNTING_DRIFT_WARN_USDT" in block
    assert "ACCOUNTING_DRIFT" in block
    assert "reconciliation_log" in block


def test_accounting_drift_uses_derived_live_trade_pnl_contract():
    src = REPORTS.read_text()
    block = src[src.index("def _accounting_drift_sql") : src.index('@router.get("/reports/accounting-drift")')]

    assert "_DERIVED_PNL_SQL" in block
    assert "closed_ledger_realized_pnl" in block
    assert "latest_core" in block
    assert "live_trade_pnl" in block
