from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIAGNOSTICS = ROOT / "nui/manager/routers/diagnostics.py"


def test_account_state_prefers_core_account_snapshots_with_dedupe():
    src = DIAGNOSTICS.read_text()
    assert "def _core_account_state_rows" in src
    block = src[src.index("def _core_account_state_rows") : src.index('@router.get("/account-state")')]

    assert "to_regclass('public.nt_core_account_snapshots')" in block
    assert "DISTINCT ON (venue, account_id, currency)" in block
    assert "nt_core_account_snapshots" in block
    assert "ORDER BY venue, account_id, currency, created_at DESC" in block


def test_account_state_preserves_metadata_fallback():
    src = DIAGNOSTICS.read_text()
    handler = src[src.index("def get_account_state") : src.index('@router.get("/adapter-config")')]

    assert "_core_account_state_rows" in handler
    assert "_core_account_row_has_balance_evidence(row)" in handler
    assert "WHERE key LIKE 'account_%'" in handler
    assert '"source": "nt_core_account_state"' in handler
    assert '"source": "metadata_fallback"' in handler


def test_account_state_ignores_empty_core_account_rows():
    src = DIAGNOSTICS.read_text()
    helper = src[src.index("def _core_account_row_has_balance_evidence") : src.index("def _binance_24h_ticker")]

    assert "balance_total" in helper
    assert "balance_free" in helper
    assert "equity" in helper
    assert "abs(value) > 0" in helper
