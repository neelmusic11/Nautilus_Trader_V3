"""NUI front-page table sorting contract tests."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
EXT = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_ext.jsx"
DIST_EXT = ROOT / "nui" / "manager" / "static" / "v3" / "dist" / "v3_ext.js"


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


def test_front_page_open_positions_hides_only_known_sub_dollar_notionals_by_default() -> None:
    ext = EXT.read_text(encoding="utf-8")
    positions_block = ext[ext.index("function PositionsReport") : ext.index("// ===== Account report")]

    assert "const [hideDust,setHideDust] = useState(true);" in positions_block
    assert "Hide < $1" in positions_block
    assert "shouldHideDustPosition(p, hideDust)" in positions_block
    assert "),[strat,q,hideDust,NTStore.positions]);" in positions_block

    program = r"""
const source = process.argv[1];
const match = source.match(/function shouldHideDustPosition\(p, hideDust\)\s*\{[^}]*\}/);
if (!match) throw new Error("source helper not found");
const shouldHideDustPosition = Function(`${match[0]}; return shouldHideDustPosition;`)();
const cases = [
  [{notional: 0}, true],
  [{}, true],
  [{notional: NaN}, true],
  [{notional: Infinity}, true],
  [{notional: -1}, true],
  [{notional: 0.999}, true],
  [{notional: 1}, true],
  [{notional: 0.999}, false],
];
process.stdout.write(JSON.stringify(cases.map(([p, hideDust]) => shouldHideDustPosition(p, hideDust))));
"""
    result = subprocess.run(
        ["node", "-e", program, ext],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(result.stdout) == [False, False, False, False, False, True, False, False]
    dist = DIST_EXT.read_text(encoding="utf-8")
    assert "function shouldHideDustPosition" in dist
    assert "return hideDust && Number.isFinite(p.notional) && p.notional > 0 && p.notional < 1;" in dist
