from __future__ import annotations

import json

import pytest

from nui.sdk import venue_binance


class _Response:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps({"ok": True}).encode()


def _clear_accounting_binance_env(monkeypatch):
    for name in (
        "ACCOUNTING_BINANCE_MODE", "STRATEGY_MODE", "BINANCE_MODE",
        "BINANCE_FAPI_BASE_URL", "BINANCE_SPOT_BASE_URL", "BINANCE_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)


def test_accounting_binance_runtime_defaults_to_demo_pair(monkeypatch):
    _clear_accounting_binance_env(monkeypatch)

    resolved = venue_binance.resolve_accounting_binance_runtime()

    assert resolved.mode == "demo"
    assert resolved.futures_base_url == venue_binance.DEMO_BASE_URL
    assert resolved.spot_base_url == venue_binance.DEMO_SPOT_BASE_URL


def test_non_accounting_live_callers_retain_canonical_defaults(monkeypatch):
    _clear_accounting_binance_env(monkeypatch)
    monkeypatch.setenv("STRATEGY_MODE", "live")

    resolved = venue_binance.resolve_accounting_binance_runtime()

    assert resolved.mode == "live"
    assert resolved.futures_base_url == venue_binance.LIVE_BASE_URL
    assert resolved.spot_base_url == venue_binance.LIVE_SPOT_BASE_URL


def test_accounting_binance_runtime_rejects_inconsistent_modes(monkeypatch):
    _clear_accounting_binance_env(monkeypatch)
    monkeypatch.setenv("ACCOUNTING_BINANCE_MODE", "live")
    monkeypatch.setenv("STRATEGY_MODE", "demo")
    monkeypatch.setenv("BINANCE_FAPI_BASE_URL", venue_binance.LIVE_BASE_URL)
    monkeypatch.setenv("BINANCE_SPOT_BASE_URL", venue_binance.LIVE_SPOT_BASE_URL)

    with pytest.raises(RuntimeError, match="mode.*inconsistent"):
        venue_binance.resolve_accounting_binance_runtime()


@pytest.mark.parametrize(
    ("futures_url", "spot_url"),
    [
        (None, venue_binance.LIVE_SPOT_BASE_URL),
        (venue_binance.LIVE_BASE_URL, None),
        (venue_binance.DEMO_BASE_URL, venue_binance.LIVE_SPOT_BASE_URL),
        (venue_binance.LIVE_BASE_URL, venue_binance.DEMO_SPOT_BASE_URL),
    ],
)
def test_accounting_binance_live_runtime_requires_explicit_live_pair(
    monkeypatch, futures_url, spot_url,
):
    _clear_accounting_binance_env(monkeypatch)
    monkeypatch.setenv("ACCOUNTING_BINANCE_MODE", "live")
    monkeypatch.setenv("STRATEGY_MODE", "live")
    if futures_url is not None:
        monkeypatch.setenv("BINANCE_FAPI_BASE_URL", futures_url)
    if spot_url is not None:
        monkeypatch.setenv("BINANCE_SPOT_BASE_URL", spot_url)

    with pytest.raises(RuntimeError, match="live.*URLs|URL.*live"):
        venue_binance.resolve_accounting_binance_runtime()


def test_futures_accounting_identity_lookup_uses_resolved_spot_url(monkeypatch):
    _clear_accounting_binance_env(monkeypatch)
    monkeypatch.setenv("ACCOUNTING_BINANCE_MODE", "live")
    monkeypatch.setenv("STRATEGY_MODE", "live")
    monkeypatch.setenv("BINANCE_FAPI_BASE_URL", venue_binance.LIVE_BASE_URL)
    monkeypatch.setenv("BINANCE_SPOT_BASE_URL", venue_binance.LIVE_SPOT_BASE_URL)
    captured = []

    def fake_source(base_url, api_key, sign, path, params, timeout):
        captured.append({"base_url": base_url, "path": path})
        if path == "/api/v3/openOrders":
            return []
        return {
            "uid": 123456789,
            "updateTime": 1,
            "balances": [{"asset": "USDT", "free": "1", "locked": "0"}],
        }

    monkeypatch.setattr(venue_binance, "_source_signed_get", fake_source)

    result = venue_binance.fetch_accounting_spot_account_observation(
        api_key="key", api_secret="secret",
    )

    assert result is not None
    assert captured == [
        {
            "base_url": venue_binance.LIVE_SPOT_BASE_URL,
            "path": "/api/v3/account",
        },
        {
            "base_url": venue_binance.LIVE_SPOT_BASE_URL,
            "path": "/api/v3/openOrders",
        },
    ]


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
