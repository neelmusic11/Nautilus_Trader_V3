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
