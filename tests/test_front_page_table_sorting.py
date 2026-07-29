"""NUI front-page table sorting contract tests."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
EXT = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_ext.jsx"


def test_front_page_strategy_table_has_column_sort_controls() -> None:
    app = APP.read_text(encoding="utf-8")
    portfolio_block = app[app.index("function PortfolioPage") : app.index("function _isFuturesStrategy")]

    assert "useTableSort(\"code\", \"asc\")" in portfolio_block
    assert "strategyRows" in portfolio_block
    assert "SortHeader id=\"pnlToday\"" in portfolio_block
    assert "SortHeader id=\"openPositions\"" in portfolio_block
    assert "{strategyRows.map(s =>" in portfolio_block


def test_front_page_open_positions_table_has_column_sort_controls() -> None:
    ext = EXT.read_text(encoding="utf-8")
    positions_block = ext[ext.index("function PositionsReport") : ext.index("// ===== Account report")]

    assert "useTableSort(\"default\", \"asc\")" in positions_block
    assert "positionRows" in positions_block
    assert "SortHeader id=\"pnl\"" in positions_block
    assert "SortHeader id=\"notional\"" in positions_block
    assert "{positionRows.map((p,i)=>" in positions_block
