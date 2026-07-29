from nui.manager import manager


def test_paused_strategy_preserves_trade_reconciliation_status():
    rows = [
        {
            "id": 46,
            "strategy_id": "s3_machete_v8b_binance_nt",
            "status": "open",
            "recon_status": "cache_verified",
        }
    ]
    strategies = [{"id": "s3_machete_v8b_binance_nt", "status": "paused"}]

    result = manager._apply_unmanaged_status_for_stopped_strategies(rows, strategies)

    assert result[0]["recon_status"] == "cache_verified"
    assert "recon_reason" not in result[0]


def test_stopped_strategy_open_trade_is_marked_unmanaged():
    rows = [
        {
            "id": 46,
            "strategy_id": "s3_machete_v8b_binance_nt",
            "status": "open",
            "recon_status": "cache_verified",
        }
    ]
    strategies = [{"id": "s3_machete_v8b_binance_nt", "status": "stopped"}]

    result = manager._apply_unmanaged_status_for_stopped_strategies(rows, strategies)

    assert result[0]["recon_status"] == "unmanaged"
    assert result[0]["recon_reason"] == "strategy_stopped"
