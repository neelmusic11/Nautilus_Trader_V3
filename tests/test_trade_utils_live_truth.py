from __future__ import annotations

from nui.manager import trade_utils


def test_filter_keeps_authoritative_open_row_when_mark_price_is_stale(monkeypatch):
    """Stale price telemetry must not hide an owned open trade from NUI.

    Production failure, 2026-07-16: PG had 22 ``live_trades.status='open'``
    rows, but all rows had ``last_price_ts`` older than the NUI staleness
    threshold. The filter dropped every row because live price fields existed,
    so the dashboard showed "No open positions" while the DB still had open
    strategy-owned rows.
    """
    monkeypatch.setattr(trade_utils, "_LIVE_TRADE_STALE_S", 1)
    row = {
        "id": 13,
        "strategy_id": "s3_machete_v8b_binance_nt",
        "symbol": "PENDLE",
        "direction": "long",
        "amount": 26.0,
        "entry_price": 1.5672,
        "last_price": 1.6057,
        "current_price": 1.6057,
        "unrealized_pnl": 1.001,
        "entry_time": "2026-07-15T09:45:00Z",
        "last_price_ts": "2000-01-01T00:00:00Z",
        "nt_position_id": "S3-MACHETE-PENDLEUSDT-PERP-1-LONG",
        "recon_status": "reconciled (cache)",
    }

    assert trade_utils._filter_live_truth_open_trades([row]) == [row]


def test_filter_still_drops_stale_unowned_rows(monkeypatch):
    """Rows with no ownership key are still hidden when stale."""
    monkeypatch.setattr(trade_utils, "_LIVE_TRADE_STALE_S", 1)
    row = {
        "id": 999,
        "strategy_id": "unknown",
        "symbol": "GHOST",
        "direction": "long",
        "amount": 1.0,
        "entry_price": 1.0,
        "last_price": 1.0,
        "entry_time": "2000-01-01T00:00:00Z",
        "last_price_ts": "2000-01-01T00:00:00Z",
        "nt_position_id": "",
    }

    assert trade_utils._filter_live_truth_open_trades([row]) == []
