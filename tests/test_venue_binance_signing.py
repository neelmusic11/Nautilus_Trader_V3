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
