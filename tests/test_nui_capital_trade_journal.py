"""NUI capital model and trade journal regression gates.

The dashboard must keep allocated capital immutable and show PnL beside it.
Trade history must be backed by live_trades through authenticated reports
endpoints, with a server-side CSV export for all/per-strategy journals.
"""

import csv
import io
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "nui" / "manager" / "routers" / "reports.py"
NT_DATA = ROOT / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
APP = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
MIGRATION = ROOT / "alembic" / "versions" / "015_fix_nui_pnl_misattribution.py"


def test_reports_exposes_capital_summary_and_trade_journal_csv() -> None:
    src = REPORTS.read_text(encoding="utf-8")

    assert '@router.get("/reports/capital-summary")' in src
    assert '@router.get("/reports/trade-journal")' in src
    assert '@router.get("/reports/trade-journal.csv")' in src
    assert "live_trades" in src
    assert "Content-Disposition" in src
    assert "text/csv" in src


def test_trade_journal_preserves_applicable_unknown_and_known_zero(monkeypatch) -> None:
    from nui.manager.routers import reports

    closed_unknown = reports._adapt_journal_row({
        "id": 1,
        "status": "closed",
        "symbol": "UNKNOWN-CLOSED",
        "realized_pnl": None,
        "unrealized_pnl": Decimal("999"),
    })
    open_unpriced = reports._adapt_journal_row({
        "id": 2,
        "status": "open",
        "symbol": "UNPRICED-OPEN",
        "realized_pnl": Decimal("999"),
        "unrealized_pnl": None,
    })
    closed_zero = reports._adapt_journal_row({
        "id": 3,
        "status": "closed",
        "symbol": "KNOWN-ZERO",
        "realized_pnl": Decimal("0"),
        "unrealized_pnl": None,
    })

    assert closed_unknown["realized_pnl"] is None
    assert closed_unknown["unrealized_pnl"] == 0.0
    assert closed_unknown["net_pnl"] is None
    assert open_unpriced["realized_pnl"] == 0.0
    assert open_unpriced["unrealized_pnl"] is None
    assert open_unpriced["net_pnl"] is None
    assert closed_zero["realized_pnl"] == 0.0
    assert closed_zero["unrealized_pnl"] == 0.0
    assert closed_zero["net_pnl"] == 0.0
    for invalid in (Decimal("NaN"), Decimal("Infinity"), "not-a-number", True):
        invalid_closed = reports._adapt_journal_row({
            "status": "closed", "realized_pnl": invalid,
        })
        assert invalid_closed["realized_pnl"] is None
        assert invalid_closed["net_pnl"] is None

    rows = [closed_unknown, open_unpriced, closed_zero]
    monkeypatch.setattr(reports, "_fetch_trade_journal", lambda **_kwargs: (rows, 3))
    payload = reports.get_trade_journal(
        strategy=None, status="all", symbol=None, limit=1000, offset=0, _={},
    )
    assert payload["journal"][0]["realized_pnl"] is None
    assert payload["journal"][0]["net_pnl"] is None
    assert payload["journal"][1]["unrealized_pnl"] is None
    assert payload["journal"][1]["net_pnl"] is None
    assert payload["journal"][2]["realized_pnl"] == 0.0
    assert payload["journal"][2]["net_pnl"] == 0.0

    response = reports.download_trade_journal_csv(
        strategy=None, status="all", symbol=None, limit=50000, offset=0, _={},
    )
    exported = list(csv.DictReader(io.StringIO(response.body.decode("utf-8"))))
    assert exported[0]["realized_pnl"] == ""
    assert exported[0]["net_pnl"] == ""
    assert exported[1]["unrealized_pnl"] == ""
    assert exported[1]["net_pnl"] == ""
    assert float(exported[2]["realized_pnl"]) == 0.0
    assert float(exported[2]["net_pnl"]) == 0.0


def test_trade_journal_sql_keeps_unpriced_open_pnl_unknown() -> None:
    src = REPORTS.read_text(encoding="utf-8")
    query = src[src.index("def _fetch_trade_journal"):src.index("# Reports — Orders")]

    assert "COALESCE(lt.upnl_usdt_num, lt.upnl_usdt::numeric, 0)" not in query
    assert "COALESCE(lt.upnl_usdt_num, lt.upnl_usdt::numeric)" in query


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
    assert "function CapitalSummaryTable" not in src
    assert "const cap = NTStore.capitalSummary || {};" in agg
    assert agg.count('className={"kpi-strip"') == 1
    assert agg.count('<table className="row-tbl">') == 1
    assert "Strategy virtual wallets · loss contribution" in agg
    assert '<th className="r">Loss rank</th>' in agg
    assert "MarketTickerBillboard" in agg
    assert "BTC" in ticker
    assert "ETH" in ticker
    assert "SOL" in ticker
    assert "ageLabel" in ticker
    assert "stale" in ticker
    assert "source" in ticker
    assert "Allocated equity" in agg
    assert "Allocated free" in agg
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


def test_capital_summary_treats_zero_current_price_as_missing() -> None:
    reports = REPORTS.read_text(encoding="utf-8")
    handler = reports[
        reports.index("def get_capital_summary")
        : reports.index('@router.get("/reports/accounting-drift")')
    ]
    migration = MIGRATION.read_text(encoding="utf-8")
    upgrade_sql = migration.split('_REVISION_015_FUNCTION = r"""', 1)[1].split(
        '"""\n\n\n_REVISION_014_FUNCTION', 1
    )[0]
    compact_upgrade = "".join(upgrade_sql.lower().split())
    zero_price_guard = (
        "nullif(coalesce(lt.current_price_num,lt.current_price::numeric),0)"
    )

    assert handler.count("strategy_capital_pnl_summary") == 2
    assert "strategy_capital_pnl_summary(%s,%s,%s,false)" in handler
    assert "strategy_capital_pnl_summary(%s,%s,%s,true)" in handler
    assert "live_trades" not in handler
    assert zero_price_guard in compact_upgrade
    assert compact_upgrade.count(zero_price_guard) >= 4
    assert f"{zero_price_guard}isnotnull" in compact_upgrade
    assert f"{zero_price_guard}isnull" in compact_upgrade
    assert "asopen_unpriced_count" in compact_upgrade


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
