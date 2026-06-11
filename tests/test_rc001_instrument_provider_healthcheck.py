"""RC-001 — instrument-provider healthcheck probe acceptance gates.

Behavioural tests for ops/instrument_provider/healthcheck.py — the mTLS
``GET /health`` probe that replaced the broken ``curl`` healthcheck (curl
is absent from the python:3.12-slim image, which left the container
permanently *unhealthy* while /health returned 200) and the stale
plaintext Dockerfile probe (the server mandates mTLS per §9.6.2).

These tests drive ``probe()`` / ``main()`` with a mocked transport (no
live server) — they assert the *behaviour* (exit code = Docker health
signal, fail-closed on a misconfigured https URL), not just structure —
plus config-drift guards that both the Dockerfile and compose healthcheck
invoke the probe rather than curl.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
HEALTHCHECK_PY = REPO_ROOT / "ops" / "instrument_provider" / "healthcheck.py"
DOCKERFILE = REPO_ROOT / "ops" / "instrument_provider" / "Dockerfile"
COMPOSE_YML = REPO_ROOT / "docker-compose.yml"
INIT_CERTS_SH = REPO_ROOT / "scripts" / "init-sidecar-certs.sh"


def _load_module():
    # Test isolation: a sibling suite (test_a3_t1_7_reports_router_carve.py)
    # replaces sys.modules["requests"] with an empty stub and never restores
    # it, so healthcheck.py's `import requests` would bind that stub when
    # tests run together. Force the real package before loading the module.
    import sys

    req = sys.modules.get("requests")
    if req is None or not hasattr(req, "get"):
        sys.modules.pop("requests", None)
        importlib.import_module("requests")
    spec = importlib.util.spec_from_file_location("ip_healthcheck", HEALTHCHECK_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Resp:
    def __init__(self, status_code: int):
        self.status_code = status_code


@pytest.fixture()
def hc(monkeypatch):
    mod = _load_module()
    # Default env to the production mTLS shape so the cert/key/CA guard is
    # satisfied; individual tests override as needed.
    monkeypatch.setenv("SIDECAR_HEALTHCHECK_URL", "https://instrument-provider:8765/health")
    monkeypatch.setenv("SIDECAR_HEALTHCHECK_CERT", "/secrets/sidecar/sidecar_healthcheck.crt")
    monkeypatch.setenv("SIDECAR_HEALTHCHECK_KEY", "/secrets/sidecar/sidecar_healthcheck.key")
    monkeypatch.setenv("SIDECAR_SSL_CA_CERTS", "/secrets/sidecar/sidecar_ca.crt")
    return mod


def test_probe_ok_on_200(hc, monkeypatch):
    captured = {}

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return _Resp(200)

    monkeypatch.setattr(hc.requests, "get", fake_get)
    ok, detail = hc.probe()
    assert ok is True, detail
    assert hc.main() == 0
    # mTLS was actually configured: client cert pair + CA verify, never verify=False.
    assert captured["kwargs"]["cert"] == (
        "/secrets/sidecar/sidecar_healthcheck.crt",
        "/secrets/sidecar/sidecar_healthcheck.key",
    )
    assert captured["kwargs"]["verify"] == "/secrets/sidecar/sidecar_ca.crt"


def test_probe_ok_on_starting_state_200(hc, monkeypatch):
    # /health returns 200 with status="starting" before the cache warms;
    # the probe must treat any 2xx as healthy (liveness, not warm gating).
    monkeypatch.setattr(hc.requests, "get", lambda url, **k: _Resp(200))
    assert hc.probe()[0] is True


def test_probe_unhealthy_on_503(hc, monkeypatch):
    monkeypatch.setattr(hc.requests, "get", lambda url, **k: _Resp(503))
    ok, detail = hc.probe()
    assert ok is False
    assert "503" in detail
    assert hc.main() == 1


def test_probe_unhealthy_on_connection_error(hc, monkeypatch):
    def boom(url, **kwargs):
        raise hc.requests.exceptions.ConnectionError("refused")

    monkeypatch.setattr(hc.requests, "get", boom)
    ok, detail = hc.probe()
    assert ok is False
    assert "failed" in detail
    assert hc.main() == 1


def test_https_without_certs_fails_closed(hc, monkeypatch):
    # An https URL with missing cert material must NOT silently fall back to
    # verify=False (would accept any CA-signed server cert — MITM). Fail loud.
    monkeypatch.setenv("SIDECAR_HEALTHCHECK_CERT", "")
    called = {"n": 0}

    def fake_get(url, **kwargs):
        called["n"] += 1
        return _Resp(200)

    monkeypatch.setattr(hc.requests, "get", fake_get)
    ok, detail = hc.probe()
    assert ok is False
    assert called["n"] == 0, "must not issue a request without the cert/CA triple"
    assert "not all set" in detail


def test_plaintext_url_allowed_without_certs(hc, monkeypatch):
    # Local/unit mode: http:// needs no certs and must not attach cert/verify.
    monkeypatch.setenv("SIDECAR_HEALTHCHECK_URL", "http://localhost:8765/health")
    captured = {}

    def fake_get(url, **kwargs):
        captured.update(kwargs)
        return _Resp(200)

    monkeypatch.setattr(hc.requests, "get", fake_get)
    assert hc.probe()[0] is True
    assert "cert" not in captured
    assert "verify" not in captured


def test_dockerfile_uses_probe_not_curl():
    text = DOCKERFILE.read_text()
    assert "/app/healthcheck.py" in text, "Dockerfile HEALTHCHECK must invoke healthcheck.py"
    assert "COPY healthcheck.py" in text, "Dockerfile must COPY healthcheck.py into the image"
    # The stale plaintext urllib probe must be gone.
    assert "urllib.request.urlopen('http://localhost:8765" not in text


def test_compose_healthcheck_uses_probe_not_curl():
    text = COMPOSE_YML.read_text()
    # The instrument-provider healthcheck must call the probe, not curl.
    assert '["CMD", "python", "/app/healthcheck.py"]' in text
    # Guard: no curl-based sidecar healthcheck lingering.
    assert "curl --silent --fail --cacert /secrets/sidecar" not in text


def _production_server_san_names() -> set[str]:
    """DNS names in the *production* (non-SIDECAR_DEV_SAN) server SAN."""
    names: set[str] = set()
    for line in INIT_CERTS_SH.read_text().splitlines():
        s = line.strip()
        if s.startswith("SERVER_SAN=") and "localhost" not in s:
            # SERVER_SAN="DNS:nt-v3-instrument-provider,DNS:instrument-provider"
            for tok in s.split('"')[1].split(","):
                tok = tok.strip()
                if tok.startswith("DNS:"):
                    names.add(tok[len("DNS:"):])
    return names


def _host_of(url: str) -> str:
    from urllib.parse import urlparse

    return urlparse(url).hostname or ""


def test_probe_default_url_host_is_a_production_san(hc, monkeypatch):
    # RC-001 C1 regression guard: an mTLS probe must target a hostname the
    # PRODUCTION server cert actually carries. localhost is dev-only (H2),
    # so a localhost default would flap unhealthy once certs are minted for
    # production. Catch that here, without a live TLS socket.
    san = _production_server_san_names()
    assert san, "could not parse production SERVER_SAN from init-sidecar-certs.sh"
    monkeypatch.delenv("SIDECAR_HEALTHCHECK_URL", raising=False)
    captured = {}
    monkeypatch.setattr(hc.requests, "get", lambda url, **k: captured.update(url=url) or _Resp(200))
    hc.probe()
    assert _host_of(captured["url"]) in san, (
        f"probe default host {_host_of(captured['url'])!r} not in production SAN {san}"
    )


def test_compose_healthcheck_url_host_is_a_production_san():
    # The shipped compose SIDECAR_HEALTHCHECK_URL must also be SAN-valid.
    san = _production_server_san_names()
    import re

    m = re.search(r"SIDECAR_HEALTHCHECK_URL:\s*\"([^\"]+)\"", COMPOSE_YML.read_text())
    assert m, "compose must pin SIDECAR_HEALTHCHECK_URL for the sidecar"
    assert _host_of(m.group(1)) in san, (
        f"compose healthcheck host {_host_of(m.group(1))!r} not in production SAN {san}"
    )
