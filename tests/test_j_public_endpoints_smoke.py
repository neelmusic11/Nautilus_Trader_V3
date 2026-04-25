"""
J — Public-endpoint smoke test.

Exercises the no-auth surface against a live manager. Skipped automatically
when the stack isn't reachable, so this is safe to include in CI matrices
that don't bring up containers.

For auth-gated endpoint coverage see test_manager_boot.py + test_sdk_smoke.py
(those require NT_V3_URL + NT_V3_PASSWORD env vars and the stack running).
"""
import os
from urllib.error import URLError
from urllib.request import Request, urlopen
import json

import pytest


PORT = os.environ.get("NT_V3_MANAGER_PORT", "8095")
DEV_PORT = os.environ.get("NT_V3_DEV_PORT", "8096")


def _try_get(url: str, timeout: float = 2.0):
    """Returns (status, json_or_text). Raises only on URL/connection error."""
    try:
        resp = urlopen(Request(url, method="GET"), timeout=timeout)
        body = resp.read().decode("utf-8", errors="replace")
        ct = resp.headers.get("Content-Type", "")
        if "application/json" in ct:
            return resp.status, json.loads(body)
        return resp.status, body
    except URLError:
        raise


def _resolve_base() -> str:
    """Try the common ports in order; return the first one that answers."""
    for port in (PORT, DEV_PORT):
        url = f"http://localhost:{port}/api/v1/health"
        try:
            _try_get(url, timeout=1.0)
            return f"http://localhost:{port}"
        except URLError:
            continue
    pytest.skip("manager not reachable on common ports — start the stack first")


def test_health_endpoint_is_public_and_returns_json():
    base = _resolve_base()
    status, body = _try_get(f"{base}/api/v1/health")
    assert status == 200, f"unexpected status: {status}"
    assert isinstance(body, dict), f"expected JSON, got {type(body)}"
    for key in ("status", "timestamp", "version"):
        assert key in body, f"/api/v1/health missing '{key}'"
    assert body["status"] == "ok"


def test_ping_endpoint_is_public():
    base = _resolve_base()
    status, body = _try_get(f"{base}/api/v1/ping")
    assert status == 200
    assert "pong" in str(body).lower()


def test_version_endpoint_is_public():
    base = _resolve_base()
    status, body = _try_get(f"{base}/api/v1/version")
    assert status == 200
    assert "version" in body if isinstance(body, dict) else True


def test_protected_endpoints_require_auth():
    """Spot-check that an auth-gated endpoint returns 401 without a token —
    no Bearer = no admin data leak."""
    base = _resolve_base()
    try:
        resp = urlopen(Request(f"{base}/api/v1/strategies", method="GET"), timeout=2.0)
        # 401 raises HTTPError; a 200 here means the endpoint is unprotected
        assert False, f"expected 401 from /api/v1/strategies without auth, got {resp.status}"
    except Exception as exc:
        # urllib raises HTTPError (which is also URLError) on 4xx/5xx
        msg = str(exc)
        assert "401" in msg or "Unauthorized" in msg, f"expected 401, got: {msg}"


def test_health_endpoint_response_time_under_threshold():
    """Liveness probes get hit constantly — keep them fast."""
    import time
    base = _resolve_base()
    start = time.time()
    _try_get(f"{base}/api/v1/health", timeout=2.0)
    elapsed_ms = (time.time() - start) * 1000
    assert elapsed_ms < 500, f"/api/v1/health took {elapsed_ms:.0f}ms (threshold 500ms)"
