"""Regression contract for NUI PnL graph truth/state.

The graph data is served by a thin JS layer, so these source-level tests pin
the API/UI contract that previously drifted:

* backend period rows use day/week/month keys, not date;
* weekly/monthly charts use backend buckets, not client-side daily chunks;
* equity range selection is sent to the backend;
* the equity curve is labelled as realized history with live MTM state separate;
* realized PnL buckets use NUMERIC-primary PnL over closed/reconciled rows.
"""
from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
NT_DATA = ROOT / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
APP = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
EXT = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_ext.jsx"
PG_TRADES = ROOT / "nui" / "manager" / "pg_trades.py"
REPORTS = ROOT / "nui" / "manager" / "routers" / "reports.py"


def _function_block(src: str, name: str) -> str:
    marker = f"function {name}" if f"function {name}" in src else f"def {name}"
    start = src.index(marker)
    next_fn = re.search(r"\n\s*(?:function|def)\s+\w+\(", src[start + 1 :])
    end = start + 1 + next_fn.start() if next_fn else len(src)
    return src[start:end]


def test_pnl_period_rows_use_backend_bucket_keys_without_now_fallback():
    src = NT_DATA.read_text()
    assert "function _periodTimestamp" in src
    helper = _function_block(src, "_periodTimestamp")
    for key in ("row.day", "row.week", "row.month", "row.date"):
        assert key in helper, f"period timestamp helper must understand {key}"

    loader = src[src.index('["daily","weekly","monthly"].forEach') : src.index("// ── Metadata schema")]
    assert "_periodTimestamp(x, period)" in loader
    assert "Date.now()" not in loader, "PnL bars must not fall back to current wall-clock time"
    assert "trade_count" in loader, "period graph rows should carry backend trade_count state"


def test_performance_tab_uses_backend_weekly_monthly_buckets():
    src = EXT.read_text()
    block = _function_block(src, "PerformanceTab")
    assert "NTStore.pnlPeriods[s.id]" in block
    assert "NTStore.pnlWeekly[s.id]" in block
    assert "NTStore.pnlMonthly[s.id]" in block
    assert re.search(r'period\s*===\s*"weekly".*return\s+weekly', block, re.DOTALL)
    assert re.search(r'period\s*===\s*"monthly".*return\s+monthly', block, re.DOTALL)
    assert "bucket.push" not in block
    assert "period===\"weekly\" ? 7 : 30" not in block


def test_equity_fetch_sends_backend_range_and_ui_labels_realized_vs_live_mtm():
    data = NT_DATA.read_text()
    start = data.index("fetchEquity: function")
    fetch_equity = data[start : data.index("// Item 46/48", start)]
    assert "range=" in fetch_equity
    assert "encodeURIComponent(range" in fetch_equity

    app = APP.read_text()
    assert "Realized equity curve" in app
    assert "live marked equity" in app
    assert "liveUpl" in app


def test_portfolio_sparkline_uses_same_realized_equity_history_as_strategy_chart():
    data = NT_DATA.read_text()
    app = APP.read_text()

    spark_loader = data[
        data.index("// ── Equity sparkline")
        : data.index("// ── PnL periods", data.index("// ── Equity sparkline"))
    ]
    assert "range=All" in spark_loader
    assert "equity?limit=120" not in spark_loader

    portfolio = app[app.index("function PortfolioPage") : app.index("function StrategyPage")]
    assert "curve.slice(-30)" not in portfolio
    assert re.search(r"<Spark\s+values=\{curve\}\s+w=\{90\}\s+h=\{22\}", portfolio)


def test_realized_period_queries_use_numeric_primary_closed_states():
    src = PG_TRADES.read_text()
    derived = src[src.index("_DERIVED_PNL_SQL") : src.index("_DERIVED_PNL_PCT_SQL")]
    assert "pnl_currency" in derived
    assert "upper(COALESCE(pnl_currency, 'USDT')) = 'USDT'" in derived
    assert "pnl_usdt_num" in derived
    assert derived.index("pnl_usdt_num") < derived.index("pnl_usdt::numeric")

    for name in ("daily_pnl", "weekly_pnl", "monthly_pnl"):
        block = _function_block(src, name)
        assert "status IN ('closed','reconciled_closed')" in block
        assert "unknown_count" in block
        assert "COUNT(*) FILTER" in block


def test_realized_period_graph_loader_preserves_unknown_bucket_counts():
    src = NT_DATA.read_text()
    loader = src[src.index('["daily","weekly","monthly"].forEach') : src.index("// ── Metadata schema")]

    assert "unknown_count" in loader
    assert "coverage_degraded" in loader
    assert "coverage_known" in loader
    assert "coverage_total" in loader
    assert "_firstNum(x.pnl_abs, x.profit_abs, 0)" not in loader
    assert "pnl_unknown" in loader
    assert "v: pnlUnknown ? null : pnlValue" in loader


def test_portfolio_realized_chart_does_not_render_unknown_buckets_as_zero():
    src = APP.read_text()
    chart = _function_block(src, "PortfolioPnlChart")

    assert "Number(p.cumulative_pnl) || 0" not in chart
    assert "Number(p.pnl) || 0" not in chart
    assert "p.pnl_unknown" in chart
    assert "Unknown bucket" in chart
    assert "strokeDasharray" in chart
    assert "var(--warn)" in chart


def test_all_portfolio_consumers_treat_degraded_coverage_as_unknown():
    """A bucket with known + unknown trades is incomplete, not a known subtotal."""
    app = APP.read_text()
    data = NT_DATA.read_text()
    reports = REPORTS.read_text()

    topbar = _function_block(app, "TopbarPortfolioPnl")
    assert "coverage_degraded" in topbar
    assert "Unknown / incomplete" in topbar

    chart = _function_block(app, "PortfolioPnlChart")
    assert "p.coverage_degraded" in chart

    loader = data[data.index('["daily","weekly","monthly"].forEach') : data.index("// ── Metadata schema")]
    assert "var pnlUnknown = unknownCount > 0;" in loader

    portfolio = reports[reports.index("def get_portfolio_realized_pnl") : reports.index('@router.get("/reports/trade-journal")')]
    assert "unknown_count > 0" in portfolio
    assert "unknown_buckets += 1" in portfolio


def test_portfolio_realized_report_tracks_per_bucket_unknown_counts():
    src = REPORTS.read_text()
    block = src[src.index('def get_portfolio_realized_pnl') : src.index('@router.get("/reports/trade-journal")')]

    assert "COUNT(_DERIVED_PNL_SQL)" not in block
    assert "known_count" in block
    assert "unknown_count" in block
    assert "COUNT(*) FILTER" in block
    assert '"coverage"' in block
    assert '"degraded"' in block


def test_unknown_pnl_candidates_classify_non_usdt_currency_explicitly():
    src = REPORTS.read_text()
    block = src[src.index('def get_unknown_pnl_candidates') : src.index('@router.get("/reports/portfolio-realized-pnl")')]

    assert "lt.pnl_currency" in block
    assert "non_usdt_pnl_currency" in block
    assert "upper(lt.pnl_currency)" in block


def test_closed_row_adapter_treats_non_usdt_pnl_currency_as_unknown():
    import importlib.util

    spec = importlib.util.spec_from_file_location("pg_trades_under_test", PG_TRADES)
    assert spec and spec.loader
    pg_trades = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pg_trades)

    base = {
        "id": 1,
        "strategy_id": "s",
        "symbol": "BTCUSDT",
        "side": "buy",
        "pos_dir": 1,
        "entry_price": 100.0,
        "exit_price": 110.0,
        "qty": 1.0,
        "entry_ts": None,
        "exit_ts": None,
        "status": "closed",
        "direction": "long",
        "pnl_usdt": 10.0,
        "pnl_usdt_num": None,
        "pnl_currency": "USDT",
    }

    assert pg_trades._pg_row_to_sqlite_shape(base)["pnl_abs"] == 10.0

    eur = dict(base, pnl_currency="EUR")
    assert pg_trades._pg_row_to_sqlite_shape(eur)["pnl_abs"] is None


def test_fallback_pnl_pct_uses_fractional_units_like_native_rows():
    src = PG_TRADES.read_text()
    start = src.index("_DERIVED_PNL_PCT_SQL")
    derived_pct = src[start : src.index("\n\n\ndef _pg_row_to_sqlite_shape", start)]
    assert ") * 100.0" not in derived_pct

    adapter = _function_block(src, "_pg_row_to_sqlite_shape")
    assert "pnl_pct = raw * 100.0" not in adapter
    assert "pnl_pct = raw" in adapter
