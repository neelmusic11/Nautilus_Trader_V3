from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
APP = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
EXT = ROOT / "nui" / "manager" / "static" / "v3" / "components" / "v3_ext.jsx"


def test_transform_positions_preserves_unknown_ltp_and_pnl_as_null():
    src = DATA.read_text()

    assert "ltp:   ltp || 0" not in src
    assert "pnl:   pnl || 0" not in src
    assert "_apply(d.instrument_id, _num(d.mark_price) || 0)" not in src
    assert "ltp:   ltp," in src
    assert "pnl:   pnl," in src


def test_open_position_tables_render_unknown_pnl_instead_of_signed_zero():
    app = APP.read_text()
    ext = EXT.read_text()

    assert "p.pnl == null" in app
    assert "p.ltp == null" in app
    assert "p.pnl == null" in ext
    assert "p.ltp == null" in ext
    assert "p.pnl * v/100" not in app
    assert "const pnlKnown = p.pnl != null && Number.isFinite(p.pnl);" in app
    assert "Realised PnL unknown until mark returns" in app


def test_portfolio_pnl_surfaces_unknown_realized_rows():
    data = DATA.read_text()
    app = APP.read_text()

    assert "unknown_pnl_rows" in data
    assert "verified: false" in data
    assert "Unknown PnL rows" in app
    assert "excluded from verified totals" in app


def test_portfolio_first_page_has_dedicated_net_pnl_card():
    app = APP.read_text()

    assert 'data-testid="portfolio-net-pnl-card"' in app
    assert "Net PnL" in app
    assert "Portfolio net PnL = verified realized PnL plus open unrealized PnL" in app
    assert 'const unreal = capValue("unrealized_pnl") !== null ? capNum("unrealized_pnl") : NTStore.strategies.reduce((a,s)=>a+(Number(s.pnlUnrealised)||0),0);' in app
    assert 'const netPnl = capValue("net_pnl") !== null ? capNum("net_pnl") : (real + unreal);' in app
    assert "const liveUnreal =" not in app


def test_strategy_pages_have_strategy_wise_net_pnl_card():
    data = DATA.read_text()
    app = APP.read_text()

    assert "s.pnlNet" in data
    assert "s.pnlNetVerified" in data
    assert "s.unknownPnlRows" in data
    assert "s.pnlUnrealised = unrealized;" in data
    assert "data-testid=\"strategy-net-pnl-card\"" in app
    assert "Strategy net PnL" in app
    assert "const strategyNetPnl = Number.isFinite(strategyNetFromSummary) ? strategyNetFromSummary : (strategyRealizedPnl + strategyOpenPnl);" in app
    assert "verified realized {$fmt.signedUsd(strategyRealizedPnl)} · open {$fmt.signedUsd(strategyOpenPnl)}" in app


def test_capital_summary_apply_publishes_react_refresh():
    data = DATA.read_text()

    start = data.index("function _applyCapitalSummary")
    end = data.index("function _transformSystemHealth", start)
    block = data[start:end]
    assert "window.NTStore.capitalSummary" in block
    assert "_mergeCapitalSummaryIntoStrategies();" in block
    assert "if (window._ntForceUpdate) window._ntForceUpdate();" in block


def test_trade_journal_renders_unverified_realized_pnl_as_unknown():
    app = APP.read_text()

    assert "realKnown" in app
    assert "UNKNOWN" in app
    assert "Number(t.realized_pnl) || 0" not in app
