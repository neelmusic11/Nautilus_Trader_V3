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
