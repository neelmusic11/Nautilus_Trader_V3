"""NUI capital model and trade journal regression gates.

The dashboard must keep allocated capital immutable and show PnL beside it.
Trade history must be backed by live_trades through authenticated reports
endpoints, with a server-side CSV export for all/per-strategy journals.
"""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "nui" / "manager" / "routers" / "reports.py"
NT_DATA = ROOT / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
APP = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"


def test_reports_exposes_capital_summary_and_trade_journal_csv() -> None:
    src = REPORTS.read_text(encoding="utf-8")

    assert '@router.get("/reports/capital-summary")' in src
    assert '@router.get("/reports/trade-journal")' in src
    assert '@router.get("/reports/trade-journal.csv")' in src
    assert "live_trades" in src
    assert "Content-Disposition" in src
    assert "text/csv" in src


def test_frontend_fetches_capital_summary_and_journal_from_backend() -> None:
    src = NT_DATA.read_text(encoding="utf-8")

    assert "capitalSummary:" in src
    assert "tradeJournal:" in src
    assert "/api/v1/reports/capital-summary" in src
    assert "/api/v1/reports/trade-journal" in src
    assert "/api/v1/reports/trade-journal.csv" in src
    assert "downloadTradeJournalCsv" in src


def test_dashboard_capital_table_keeps_allocated_capital_constant() -> None:
    src = APP.read_text(encoding="utf-8")

    assert "CapitalSummaryTable" in src
    assert "Allocated capital" in src
    assert "Capital available" in src
    assert "Capital deployed" in src
    assert "7d rolling PnL" in src
    assert "Realized PnL" in src
    assert "Unrealized PnL" in src
    assert "allocated_capital" in src
    assert "capital_available" in src
    assert "const allocEquity = NTStore.strategies.reduce((a,s)=>a + (s.equity || s.initEquity || 0), 0);" not in src


def test_logs_reports_and_strategy_detail_include_trade_journal() -> None:
    src = APP.read_text(encoding="utf-8")

    assert "TradeJournalTable" in src
    assert 'tab==="journal"' in src
    assert "Trade journal" in src
    assert "defaultStrat" in src
    assert "Download CSV" in src
