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
    assert '"pnl_currency"' in src
    assert '"pnl_verified"' in src


def test_trade_journal_preserves_unknown_realized_pnl_as_null() -> None:
    from nui.manager.routers.reports import _adapt_journal_row

    item = _adapt_journal_row(
        {
            "id": 1,
            "strategy_id": "s1",
            "strategy_name": "Strategy 1",
            "symbol": "ETH",
            "status": "closed",
            "realized_pnl": None,
            "unrealized_pnl": 0,
            "pnl_verified": False,
            "pnl_currency": "USDT",
        }
    )

    assert item["realized_pnl"] is None
    assert item["net_pnl"] is None
    assert item["pnl_verified"] is False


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
    portfolio_start = src.index("function PortfolioPnlChart", agg_start)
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
    assert "Allocated equity" in agg
    assert "Deployable capital" in agg
    assert "Reserved entry capital" in agg
    assert "open_mark_notional" in agg
    assert "Net PnL" in agg
    assert 'data-testid="portfolio-net-pnl-card"' in agg
    assert "7d rolling PnL" in agg
    assert "Verified realized PnL" in agg
    assert "Open unrealized PnL" in agg
    assert "unknown_pnl_rows" in agg
    assert "hasNum" in agg
    assert 'capNum("realized_pnl") ||' not in agg
    assert "allocated_capital" in agg
    assert "capital_available" in agg
    assert agg.count('className="kpi"') == 8
    assert "BTC regime" not in agg
    assert "regimeMain" not in agg
    assert "const allocEquity = NTStore.strategies.reduce((a,s)=>a + (s.equity || s.initEquity || 0), 0);" not in src


def test_capital_summary_treats_zero_current_price_as_missing() -> None:
    src = REPORTS.read_text(encoding="utf-8")
    block = src[src.index('def get_capital_summary') : src.index('@router.get("/reports/portfolio-realized-pnl")')]

    assert "NULLIF(COALESCE(current_price_num, current_price::numeric), 0)" in block
    assert "NULLIF(COALESCE(entry_price_num, entry_price::numeric), 0)" in block


def test_account_report_dedupes_shared_strategy_wallet_snapshots() -> None:
    src = NT_DATA.read_text(encoding="utf-8")
    start = src.index("function _transformAccount")
    end = src.index("function _transformSystemHealth")
    block = src[start:end]

    assert "Multiple futures strategies publish the same shared" in block
    assert "account_source || s.source || sid" in block
    assert "_updated_at" in block
    assert "accounts[key] = s" in block


def test_logs_reports_and_strategy_detail_include_trade_journal() -> None:
    src = APP.read_text(encoding="utf-8")

    assert "TradeJournalTable" in src
    assert 'tab==="journal"' in src
    assert "Trade journal" in src
    assert "defaultStrat" in src
    assert "Download CSV" in src
