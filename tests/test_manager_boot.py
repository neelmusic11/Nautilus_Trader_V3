"""
test_manager_boot.py — smoke tests for manager startup and REST API.

Requires the stack to be running:
    ./scripts/start.sh

Run:
    pytest tests/test_manager_boot.py -v
    # Or with custom URL:
    NT_V3_URL=http://myhost:8095 NT_V3_PASSWORD=mypass pytest tests/test_manager_boot.py
"""

import os
import sys
import json

import pytest
import requests

BASE_URL = os.environ.get("NT_V3_URL", "http://localhost:8095")
PASSWORD = os.environ.get("NT_V3_PASSWORD", "")

if not PASSWORD:
    # Try to read from secrets file
    secret_path = os.path.join(os.path.dirname(__file__), "..", "secrets",
                               "nautilus_ui_password.secret")
    if os.path.exists(secret_path):
        with open(secret_path) as f:
            PASSWORD = f.read().strip()


# ── Live-server reachability gate ────────────────────────────────────────────
# These smoke tests hit a real running manager over HTTP. When the stack
# isn't up they previously left 8 failures + 11 errors in the pytest
# baseline (requests.ConnectionError on every endpoint). Skip the whole
# module at import time when the manager isn't reachable so the baseline
# stays clean. When the manager IS up, every test still runs.
def _manager_reachable() -> bool:
    try:
        r = requests.get(f"{BASE_URL}/api/v1/ping", timeout=1.0)
        return r.status_code == 200
    except Exception:
        return False


if not _manager_reachable():
    pytest.skip(
        f"NT-V3 manager at {BASE_URL} not reachable — skipping live smoke "
        "tests. Bring the stack up with ./scripts/start.sh to run them.",
        allow_module_level=True,
    )


@pytest.fixture(scope="module")
def token():
    """Obtain a valid JWT access token."""
    if not PASSWORD:
        pytest.skip("NT_V3_PASSWORD not set and secrets/nautilus_ui_password.secret not found")
    resp = requests.post(
        f"{BASE_URL}/api/v1/token/login",
        json={"password": PASSWORD},
        timeout=10,
    )
    assert resp.status_code == 200, f"Login failed: {resp.text}"
    return resp.json()["access_token"]


@pytest.fixture(scope="module")
def auth(token):
    return {"Authorization": f"Bearer {token}"}


# ── Public endpoints ──────────────────────────────────────────────────────────

class TestPublicEndpoints:
    def test_ping(self):
        resp = requests.get(f"{BASE_URL}/api/v1/ping", timeout=5)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert "version" in body

    def test_login_wrong_password(self):
        resp = requests.post(
            f"{BASE_URL}/api/v1/token/login",
            json={"password": "definitely_wrong_password_xyz"},
            timeout=5,
        )
        assert resp.status_code == 403

    def test_login_success(self):
        if not PASSWORD:
            pytest.skip("password not available")
        resp = requests.post(
            f"{BASE_URL}/api/v1/token/login",
            json={"password": PASSWORD},
            timeout=5,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "access_token" in body
        assert "refresh_token" in body
        assert body["token_type"] == "bearer"

    def test_unauthenticated_returns_401(self):
        resp = requests.get(f"{BASE_URL}/api/v1/strategies", timeout=5)
        assert resp.status_code == 401


# ── Authenticated endpoints ───────────────────────────────────────────────────

class TestAuthenticatedEndpoints:
    def test_version(self, auth):
        resp = requests.get(f"{BASE_URL}/api/v1/version", headers=auth, timeout=5)
        assert resp.status_code == 200
        body = resp.json()
        assert "manager_version" in body

    def test_strategies_list(self, auth):
        resp = requests.get(f"{BASE_URL}/api/v1/strategies", headers=auth, timeout=10)
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_portfolio(self, auth):
        resp = requests.get(f"{BASE_URL}/api/v1/portfolio", headers=auth, timeout=10)
        assert resp.status_code in (200, 503)  # 503 if postgres not connected

    def test_health(self, auth):
        resp = requests.get(f"{BASE_URL}/api/v1/admin/health", headers=auth, timeout=10)
        assert resp.status_code == 200
        body = resp.json()
        assert "manager" in body
        assert body["manager"] == "healthy"

    def test_system_stats(self, auth):
        resp = requests.get(f"{BASE_URL}/api/v1/admin/system-stats", headers=auth, timeout=10)
        assert resp.status_code == 200
        body = resp.json()
        assert "cpu_pct" in body
        assert "mem_pct" in body
        assert "disk_free_gb" in body

    def test_sse_clients(self, auth):
        resp = requests.get(f"{BASE_URL}/api/v1/admin/sse_clients", headers=auth, timeout=5)
        assert resp.status_code == 200

    def test_containers(self, auth):
        resp = requests.get(f"{BASE_URL}/api/v1/admin/containers", headers=auth, timeout=10)
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_orphans(self, auth):
        resp = requests.get(f"{BASE_URL}/api/v1/admin/orphans", headers=auth, timeout=10)
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_orphan_purge_requires_confirm(self, auth):
        resp = requests.post(
            f"{BASE_URL}/api/v1/admin/orphans/purge",
            headers=auth,
            json={"trade_id": "nonexistent_trade"},  # missing confirm=True
            timeout=5,
        )
        assert resp.status_code == 422  # validation error

    def test_orphan_purge_nonexistent(self, auth):
        resp = requests.post(
            f"{BASE_URL}/api/v1/admin/orphans/purge",
            headers=auth,
            json={"trade_id": "nonexistent_trade", "confirm": True},
            timeout=5,
        )
        assert resp.status_code in (404, 200)  # 404 if not found, 200 if no-op

    def test_comparison(self, auth):
        resp = requests.get(f"{BASE_URL}/api/v1/comparison", headers=auth, timeout=10)
        assert resp.status_code == 200

    def test_token_refresh(self, auth, token):
        # Get a refresh token first
        if not PASSWORD:
            pytest.skip("password not available")
        login_resp = requests.post(
            f"{BASE_URL}/api/v1/token/login",
            json={"password": PASSWORD},
            timeout=5,
        )
        refresh_token = login_resp.json()["refresh_token"]
        # Use it
        resp = requests.post(
            f"{BASE_URL}/api/v1/token/refresh",
            json={"refresh_token": refresh_token},
            timeout=5,
        )
        assert resp.status_code == 200
        assert "access_token" in resp.json()


# ── Static assets ─────────────────────────────────────────────────────────────

class TestStaticAssets:
    def test_root_serves_html(self):
        resp = requests.get(BASE_URL, timeout=5, allow_redirects=True)
        assert resp.status_code == 200
        assert "text/html" in resp.headers.get("content-type", "")

    def test_app_js_served(self):
        resp = requests.get(f"{BASE_URL}/static/v3/dist/v3_app.js", timeout=10)
        assert resp.status_code == 200
        assert "javascript" in resp.headers.get("content-type", "").lower()

    def test_ext_js_served(self):
        resp = requests.get(f"{BASE_URL}/static/v3/dist/v3_ext.js", timeout=10)
        assert resp.status_code == 200

    def test_fonts_served(self):
        for font in ["InterTight-Variable.woff2", "JetBrainsMono-Variable.woff2"]:
            resp = requests.get(f"{BASE_URL}/static/fonts/{font}", timeout=10)
            assert resp.status_code == 200, f"Font not found: {font}"
