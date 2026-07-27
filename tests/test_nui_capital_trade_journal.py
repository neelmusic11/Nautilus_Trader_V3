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


def test_diagnostics_exposes_dedicated_market_ticker() -> None:
    diagnostics = ROOT / "nui" / "manager" / "routers" / "diagnostics.py"
    src = diagnostics.read_text(encoding="utf-8")

    assert '@router.get("/market-ticker")' in src
    assert "binance_rest" in src
    assert "quote_snapshots" in src
    assert "candles_5m" in src
    assert '"stale"' in src


def test_frontend_fetches_capital_summary_and_journal_from_backend() -> None:
    src = NT_DATA.read_text(encoding="utf-8")

    assert "capitalSummary:" in src
    assert "tradeJournal:" in src
    assert "/api/v1/reports/capital-summary" in src
    assert "/api/v1/reports/trade-journal" in src
    assert "/api/v1/reports/trade-journal.csv" in src
    assert "/api/v1/market-ticker?symbols=BTC,ETH,SOL" in src
    assert "refreshMarketTicker" in src
    assert "setInterval(fetchMarketTicker, 5000)" in src
    assert "downloadTradeJournalCsv" in src


def test_dashboard_integrates_capital_pnl_into_original_kpi_strip() -> None:
    src = APP.read_text(encoding="utf-8")
    ticker_start = src.index("function MarketTickerBillboard")
    agg_start = src.index("function AggKpi")
    portfolio_start = src.index("// ===== Portfolio page =====")
    ticker = src[ticker_start:agg_start]
    agg = src[agg_start:portfolio_start]

    assert "CapitalSummaryTable" not in src
    assert "<table" not in agg
    assert "MarketTickerBillboard" in agg
    assert "BTC" in ticker
    assert "ETH" in ticker
    assert "SOL" in ticker
    assert "ageLabel" in ticker
    assert "stale" in ticker
    assert "source" in ticker
    assert "Allocated capital" in agg
    assert "Capital available" in agg
    assert "Capital deployed" in agg
    assert "7d rolling PnL" in agg
    assert "Realized PnL" in agg
    assert "Unrealized PnL" in agg
    assert "allocated_capital" in agg
    assert "capital_available" in agg
    assert agg.count('className="kpi"') == 7
    assert "BTC regime" not in agg
    assert "regimeMain" not in agg
    assert "const allocEquity = NTStore.strategies.reduce((a,s)=>a + (s.equity || s.initEquity || 0), 0);" not in src


def test_logs_reports_and_strategy_detail_include_trade_journal() -> None:
    src = APP.read_text(encoding="utf-8")

    assert "TradeJournalTable" in src
    assert 'tab==="journal"' in src
    assert "Trade journal" in src
    assert "defaultStrat" in src
    assert "Download CSV" in src
