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
    migration = (ROOT / "postgres/init/54_verified_realized_pnl_function.sql").read_text()
    derived = src[src.index("def realized_pnl_amount_sql") : src.index("_DERIVED_PNL_PCT_SQL")]
    assert "pnl_usdt_num" in derived
    assert "verified_realized_pnl(" in derived
    assert migration.index("pnl_usdt_num") < migration.index("pnl_usdt::numeric")
    assert "ELSE NULL" in migration

    for name in ("daily_pnl", "weekly_pnl", "monthly_pnl"):
        block = _function_block(src, name)
        assert "status IN ('closed','reconciled_closed')" in block


def test_realized_period_queries_return_unknown_pnl_rows():
    src = PG_TRADES.read_text()

    for name in ("daily_pnl", "weekly_pnl", "monthly_pnl"):
        block = _function_block(src, name)
        assert "unknown_pnl_rows" in block
        assert "COUNT(*) FILTER" in block
        assert "_DERIVED_PNL_SQL" in block


def test_fallback_pnl_pct_uses_fractional_units_like_native_rows():
    src = PG_TRADES.read_text()
    start = src.index("_DERIVED_PNL_PCT_SQL")
    derived_pct = src[start : src.index("\n\n\ndef _pg_row_to_sqlite_shape", start)]
    assert ") * 100.0" not in derived_pct

    adapter = _function_block(src, "_pg_row_to_sqlite_shape")
    assert "pnl_pct = raw * 100.0" not in adapter
    assert "pnl_pct = raw" in adapter
