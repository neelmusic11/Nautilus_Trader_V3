from fastapi import HTTPException
import pytest

from nui.manager import manager
from nui.manager.routers import trades


def test_reduce_position_resolves_integer_trade_row_to_managed_payload(monkeypatch):
    captured = {}

    monkeypatch.setattr(
        manager.pg_trades,
        "fetch_trade",
        lambda sid, trade_id: {
            "id": trade_id,
            "symbol": "BNB",
            "status": "open",
            "nt_position_id": "ATV11-BNB-1-LONG",
        },
    )

    def fake_queue_command(sid, action, payload):
        captured["sid"] = sid
        captured["action"] = action
        captured["payload"] = payload
        return {"ok": True}

    monkeypatch.setattr(trades, "_queue_command", fake_queue_command)

    result = trades.reduce_position(
        "at_v11_ho_binance_nt",
        "400",
        {"reduce_pct": 25.0},
        None,
        None,
    )

    assert result == {"ok": True}
    assert captured == {
        "sid": "at_v11_ho_binance_nt",
        "action": "reduce_position",
        "payload": {
            "trade_id": "400",
            "trade_row_id": 400,
            "symbol": "BNB",
            "reduce_pct": 25.0,
        },
    }


def test_reduce_position_rejects_unmanaged_integer_trade_row(monkeypatch):
    monkeypatch.setattr(
        manager.pg_trades,
        "fetch_trade",
        lambda sid, trade_id: {
            "id": trade_id,
            "symbol": "BNB",
            "status": "open",
            "nt_position_id": "",
        },
    )

    with pytest.raises(HTTPException) as excinfo:
        trades.reduce_position(
            "at_v11_ho_binance_nt",
            "400",
            {"reduce_pct": 25.0},
            None,
            None,
        )

    assert excinfo.value.status_code == 409


def test_operator_retry_symbol_normalizer_handles_nt_futures_instrument_ids():
    assert manager._normalize_operator_retry_symbol("BTCUSDT-PERP.BINANCE") == "BTC"
    assert manager._normalize_operator_retry_symbol("1000PEPEUSDT-PERP.BINANCE") == "PEPE"
    assert manager._normalize_operator_retry_symbol("DOGE") == "DOGE"


def test_resubmit_order_queues_normalized_symbol(monkeypatch):
    captured = {}

    def fake_queue_command(sid, action, payload):
        captured["sid"] = sid
        captured["action"] = action
        captured["payload"] = payload
        return {"ok": True}

    monkeypatch.setattr(trades, "_queue_command", fake_queue_command)

    result = trades.resubmit_order(
        "at-v11-ho-binance-demo",
        {
            "symbol": "1000PEPEUSDT-PERP.BINANCE",
            "side": "buy",
            "qty": 12.5,
            "order_type": "market",
        },
        None,
        None,
    )

    assert result == {"ok": True}
    assert captured == {
        "sid": "at-v11-ho-binance-demo",
        "action": "resubmit_order",
        "payload": {
            "symbol": "PEPE",
            "side": "buy",
            "qty": 12.5,
            "order_type": "market",
        },
    }
