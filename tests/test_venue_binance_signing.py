from __future__ import annotations

import json

from nui.sdk import venue_binance


class _Response:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps({"ok": True}).encode()


def test_signed_get_url_encodes_base64_signature_reserved_chars(monkeypatch):
    captured = {}

    def fake_urlopen(req, timeout):
        captured["url"] = req.full_url
        captured["timeout"] = timeout
        return _Response()

    monkeypatch.setattr(venue_binance, "urlopen", fake_urlopen)

    result = venue_binance._signed_get(
        "https://demo-fapi.binance.com",
        "api-key",
        lambda _data: "ab/c+d=",
        "/fapi/v1/income",
        {"startTime": 1},
        timeout=3.0,
    )

    assert result == {"ok": True}
    assert captured["timeout"] == 3.0
    assert "signature=ab%2Fc%2Bd%3D" in captured["url"]


def test_cancel_open_order_uses_signed_delete_with_order_identity(monkeypatch):
    captured = {}

    def fake_signed_delete(base_url, api_key, sign, path, params, timeout):
        captured.update(
            {
                "base_url": base_url,
                "api_key": api_key,
                "path": path,
                "params": params,
                "timeout": timeout,
                "signature": sign(b"payload"),
            }
        )
        return {"status": "CANCELED"}

    monkeypatch.setattr(venue_binance, "_signed_delete", fake_signed_delete)

    result = venue_binance.cancel_open_order(
        base_url="https://demo-fapi.binance.com",
        api_key="api-key",
        api_secret="secret",
        symbol="XECUSDT",
        order_id="123",
        account_type="futures",
        timeout=2.0,
    )

    assert result == {"status": "CANCELED"}
    assert captured["base_url"] == "https://demo-fapi.binance.com"
    assert captured["api_key"] == "api-key"
    assert captured["path"] == "/fapi/v1/order"
    assert captured["params"] == {"symbol": "XECUSDT", "orderId": "123"}
    assert captured["timeout"] == 2.0
    assert captured["signature"]


def test_fetch_open_orders_includes_futures_algo_orders(monkeypatch):
    calls = []

    def fake_signed_get(base_url, api_key, sign, path, params, timeout):
        calls.append(path)
        if path == "/fapi/v1/openOrders":
            return []
        if path == "/fapi/v1/openAlgoOrders":
            return [
                {
                    "symbol": "AAVEUSDT",
                    "algoId": 9001,
                    "clientAlgoId": "O-20260722-010000-NT-S3-9",
                    "orderType": "STOP_MARKET",
                    "triggerPrice": "85.75",
                    "reduceOnly": True,
                }
            ]
        raise AssertionError(path)

    monkeypatch.setattr(venue_binance, "_signed_get", fake_signed_get)

    result = venue_binance.fetch_open_orders(
        base_url="https://demo-fapi.binance.com",
        api_key="api-key",
        api_secret="secret",
        account_type="futures",
    )

    assert calls == ["/fapi/v1/openOrders", "/fapi/v1/openAlgoOrders"]
    assert result == [
        {
            "symbol": "AAVEUSDT",
            "algoId": 9001,
            "clientAlgoId": "O-20260722-010000-NT-S3-9",
            "orderType": "STOP_MARKET",
            "triggerPrice": "85.75",
            "reduceOnly": True,
            "account_type": "futures",
            "is_algo_order": True,
            "clientOrderId": "O-20260722-010000-NT-S3-9",
            "orderId": 9001,
            "stopPrice": "85.75",
        }
    ]


def test_cancel_open_order_uses_algo_delete_for_algo_order(monkeypatch):
    captured = {}

    def fake_signed_delete(base_url, api_key, sign, path, params, timeout):
        captured.update({"path": path, "params": params})
        return {"algoId": 9001, "status": "CANCELED"}

    monkeypatch.setattr(venue_binance, "_signed_delete", fake_signed_delete)

    result = venue_binance.cancel_open_order(
        base_url="https://demo-fapi.binance.com",
        api_key="api-key",
        api_secret="secret",
        symbol="AAVEUSDT",
        order_id="9001",
        orig_client_order_id="O-20260722-010000-NT-S3-9",
        account_type="futures",
        is_algo_order=True,
    )

    assert result == {"algoId": 9001, "status": "CANCELED"}
    assert captured["path"] == "/fapi/v1/algoOrder"
    assert captured["params"] == {"symbol": "AAVEUSDT", "algoId": "9001"}
