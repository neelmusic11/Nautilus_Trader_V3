from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_sdk_register_uses_shared_schema_aware_pnl_carryover_helper():
    src = (ROOT / "nui/sdk/client.py").read_text()
    register_block = src[src.index("# Item 45: snapshot pre-session realized PnL") : src.index("# Publish an initial exchange-truth account snapshot")]

    assert "load_pre_session_realized_pnl" in register_block
    assert "SUM(pnl_usdt)" not in register_block
    assert "_pre_session_realized_pnl = carryover.pnl" in register_block
    assert "accounting_carryover_source" in register_block
    assert 'self._strategy_accounting_mode() == "off"' in register_block
    assert "disabled for STRATEGY_ACCOUNTING_MODE" in register_block
