"""
shared/signing.py - Binance REST HMAC-SHA256 request signing.

Pure helper module: no I/O, no state, no logging. Provides the three
primitives every signed Binance REST call needs:

    now_timestamp_ms()     - wall-clock ms, used as ``timestamp`` param
    sign_query(params, s)  - canonical query string with ``signature=...``
    binance_headers(k)     - ``X-MBX-APIKEY`` header dict

Extracted from ``futures_risk.py`` so every future Binance REST helper
(futures account info, symbol filters, margin-type, etc.) inherits
identical signing behaviour. Re-implementing HMAC signing per call site
is a silent-bug surface: one stray parameter ordering difference breaks
auth in ways that are painful to trace in live trading.

Contract matches Binance's documented SIGNED request scheme:
https://binance-docs.github.io/apidocs/futures/en/#signed-trade-and-user_data-endpoints

- Canonical form: ``urlencode(params)`` then HMAC-SHA256 with the API
  secret as key, hexdigest appended as ``&signature=<hex>``.
- ``timestamp`` and ``recvWindow`` are auto-populated if not already
  provided. Caller may override either by passing them explicitly.
- Recv window default is ``_DEFAULT_RECV_WINDOW_MS`` (10000 ms as of
  2026-05-04; doubled from the historical Binance default of 5000ms
  after a production -1021 incident — see the constant's comment
  below). The maximum accepted by Binance is 60000 ms.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from urllib.parse import quote, urlencode

__all__ = ["now_timestamp_ms", "sign_query", "binance_headers"]

_DEFAULT_RECV_WINDOW_MS = 10000  # Doubled 2026-05-04 from 5000ms after observing
                                  # production -1021 (timestamp outside recvWindow) at
                                  # 04:45 UTC under transient API gateway latency. 10s
                                  # is still well below Binance's 60s upper limit and
                                  # gives headroom for normal demo+prod tail latency
                                  # without compromising replay-attack mitigation.


def now_timestamp_ms() -> int:
    """Return current wall-clock time in milliseconds since epoch."""
    return int(time.time() * 1000)


def _make_signer(api_secret: str):
    """
    Return ``(mode, sign_fn)`` where sign_fn accepts query-string bytes.

    ``mode`` values:
      - ``"hmac"`` for classic Binance HMAC-SHA256 secrets.
      - ``"ed25519"`` or ``"rsa"`` for PEM private keys (base64 signature).
    """
    if "-----BEGIN" in api_secret:
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        private_key = load_pem_private_key(api_secret.encode("utf-8"), password=None)
        key_cls = type(private_key).__name__
        if "Ed25519" in key_cls:
            return ("ed25519", lambda payload: base64.b64encode(private_key.sign(payload)).decode())
        if "RSA" in key_cls:
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import padding

            return (
                "rsa",
                lambda payload: base64.b64encode(
                    private_key.sign(payload, padding.PKCS1v15(), hashes.SHA256()),
                ).decode(),
            )
        raise ValueError(f"sign_query: unsupported PEM key type {key_cls}")

    return (
        "hmac",
        lambda payload: hmac.new(api_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest(),
    )


def sign_query(params: dict, api_secret: str) -> str:
    """Return canonical query string with ``signature=<hex>`` appended.

    The caller passes a plain ``dict`` of request parameters (without
    ``signature``). The helper:

    1. Copies ``params`` (never mutates the caller's dict).
    2. Populates ``timestamp`` with current ms if absent.
    3. Populates ``recvWindow`` with ``_DEFAULT_RECV_WINDOW_MS`` (10000 ms;
       see module docstring) if absent.
    4. URL-encodes the dict via ``urllib.parse.urlencode`` (insertion
       order preserved on Python 3.7+; Binance does not require
       alphabetical ordering, only that the signature is computed over
       the exact bytes that get sent).
    5. Computes HMAC-SHA256 hexdigest over the encoded query using
       ``api_secret`` (UTF-8) as the key.
    6. Returns ``"{qs}&signature={hex}"`` ready to be attached to a URL
       or sent as a POST body.
    """
    if not api_secret:
        raise ValueError("sign_query: api_secret is empty")

    signed_params = dict(params)
    signed_params.setdefault("recvWindow", _DEFAULT_RECV_WINDOW_MS)
    signed_params.setdefault("timestamp", now_timestamp_ms())

    qs = urlencode(signed_params, doseq=True)
    mode, signer = _make_signer(api_secret)
    sig = signer(qs.encode("utf-8"))
    if mode == "hmac":
        return f"{qs}&signature={sig}"
    return f"{qs}&signature={quote(sig, safe='')}"


def binance_headers(api_key: str) -> dict:
    """Return the standard Binance REST auth header dict."""
    if not api_key:
        raise ValueError("binance_headers: api_key is empty")
    return {"X-MBX-APIKEY": api_key}
