"""A4.T2 / A-6 — instrument-provider sidecar mTLS acceptance gates.

Verifies the §9.6.2 cert chain + server/client mTLS plumbing without
requiring a live docker stack. The full acceptance criterion (≤24/24h
/exchangeInfo) is gated by the BinanceInstrumentProvider subclass
follow-up (see docs/A6_SIDECAR_INTEGRATION_2026_05_31.md §3).

What this suite covers
======================

1. **Cert chain generated.** scripts/init-sidecar-certs.sh produced a
   CA + server + client cert chain under ./secrets/sidecar/ with the
   expected file modes.

2. **Sidecar server module references mTLS env vars.** server.py main()
   reads SIDECAR_SSL_CERTFILE / KEYFILE / CA_CERTS and configures uvicorn
   with ssl_cert_reqs=ssl.CERT_REQUIRED when all three are set.

3. **Client module references mTLS env vars.** client.py
   get_default_client() reads SIDECAR_CLIENT_CERT/KEY + SIDECAR_CA_BUNDLE.

4. **docker-compose entry is uncommented + mounts certs.** The
   instrument-provider service is registered (no longer scaffold) and
   mounts ./secrets/sidecar:ro.

5. **All 10 strategy overlays mount the client cert chain.** Each
   strategies.d/*.yml has the sidecar client env vars + ./secrets/sidecar
   volume mount, so a strategy container with this config will speak
   mTLS to the sidecar.

6. **Cert validity.** Server cert SAN matches the docker service name;
   client cert is signed by the CA so the sidecar accepts it.
"""
from __future__ import annotations

import re
import stat
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SIDECAR_DIR = REPO_ROOT / "secrets" / "sidecar"
COMPOSE_YML = REPO_ROOT / "docker-compose.yml"
SERVER_PY = REPO_ROOT / "ops" / "instrument_provider" / "server.py"
CLIENT_PY = REPO_ROOT / "ops" / "instrument_provider" / "client.py"
STRATEGY_OVERLAYS_DIR = REPO_ROOT / "strategies.d"

_CERTS_PRESENT = SIDECAR_DIR.is_dir() and any(SIDECAR_DIR.glob("*.crt"))


def _skip_if_no_certs():
    if not _CERTS_PRESENT:
        pytest.skip(
            "secrets/sidecar/ not yet generated — run "
            "scripts/init-sidecar-certs.sh first."
        )


# ─────────────────────────────────────────────────────────────────────────────
# 1. Cert chain
# ─────────────────────────────────────────────────────────────────────────────

def test_cert_chain_files_exist():
    _skip_if_no_certs()
    expected = (
        "sidecar_ca.crt",
        "sidecar_ca.key",
        "sidecar_server.crt",
        "sidecar_server.key",
        "sidecar_client.crt",
        "sidecar_client.key",
    )
    for name in expected:
        f = SIDECAR_DIR / name
        assert f.is_file(), f"Expected {f} — run scripts/init-sidecar-certs.sh"


def test_cert_chain_file_modes():
    _skip_if_no_certs()
    # Keys must be 0600; certs may be 0644.
    for name in ("sidecar_ca.key", "sidecar_server.key", "sidecar_client.key"):
        f = SIDECAR_DIR / name
        mode = f.stat().st_mode & 0o777
        assert mode == 0o600, f"{f} mode is {oct(mode)}; expected 0o600"


def test_server_cert_san_includes_docker_service_name():
    _skip_if_no_certs()
    server_crt = SIDECAR_DIR / "sidecar_server.crt"
    out = subprocess.run(
        ["openssl", "x509", "-in", str(server_crt), "-noout", "-text"],
        capture_output=True, text=True, check=True,
    ).stdout
    assert "DNS:nt-v3-instrument-provider" in out, (
        "Server cert SAN missing the docker service DNS name. Strategy "
        "containers will fail TLS hostname verification."
    )


def test_client_cert_signed_by_ca():
    _skip_if_no_certs()
    ca_crt = SIDECAR_DIR / "sidecar_ca.crt"
    client_crt = SIDECAR_DIR / "sidecar_client.crt"
    result = subprocess.run(
        ["openssl", "verify", "-CAfile", str(ca_crt), str(client_crt)],
        capture_output=True, text=True,
    )
    assert "OK" in result.stdout, (
        f"Client cert verify failed: stdout={result.stdout!r} "
        f"stderr={result.stderr!r}. Sidecar would reject this client."
    )


# ─────────────────────────────────────────────────────────────────────────────
# 2. Server module references mTLS config
# ─────────────────────────────────────────────────────────────────────────────

def test_server_main_reads_ssl_env_vars():
    text = SERVER_PY.read_text()
    for var in ("SIDECAR_SSL_CERTFILE", "SIDECAR_SSL_KEYFILE", "SIDECAR_SSL_CA_CERTS"):
        assert var in text, f"server.py main() missing env var {var}"


def test_server_main_sets_ssl_cert_reqs_required():
    text = SERVER_PY.read_text()
    assert "ssl.CERT_REQUIRED" in text, (
        "server.py must request a client cert (mTLS). §9.6.2: "
        "'sidecar verifies caller identity against a pinned CA bundle'."
    )
    assert "ssl_ca_certs=ssl_ca_certs" in text, (
        "server.py must pass ssl_ca_certs to uvicorn so the pinned CA "
        "is used to verify the client cert."
    )


# ─────────────────────────────────────────────────────────────────────────────
# 3. Client module references mTLS config
# ─────────────────────────────────────────────────────────────────────────────

def test_client_module_reads_mtls_env_vars():
    text = CLIENT_PY.read_text()
    for var in ("SIDECAR_CLIENT_CERT", "SIDECAR_CLIENT_KEY", "SIDECAR_CA_BUNDLE"):
        assert var in text, f"client.py missing env var {var}"
    assert 'kwargs["cert"]' in text, (
        "client.py must pass `cert=(client_cert, client_key)` to requests."
    )
    assert 'kwargs["verify"]' in text, (
        "client.py must pass `verify=ca_bundle` so the server cert is "
        "checked against the pinned CA (not the system trust store)."
    )


# ─────────────────────────────────────────────────────────────────────────────
# 4. docker-compose entry
# ─────────────────────────────────────────────────────────────────────────────

def test_compose_instrument_provider_service_uncommented():
    text = COMPOSE_YML.read_text()
    # Service definition (not commented) must exist
    assert re.search(r"^\s+instrument-provider:\s*$", text, re.MULTILINE), (
        "docker-compose.yml has no live `instrument-provider:` service. "
        "Was it left commented out?"
    )


def test_compose_mounts_sidecar_certs():
    """The sidecar service must read its server cert + CA + server key.
    Post-B2 audit fix, these are mounted as individual files (NOT the
    full directory — see test_a6_audit_remediation.py::test_b2_*)."""
    text = COMPOSE_YML.read_text()
    for f in ("sidecar_ca.crt", "sidecar_server.crt", "sidecar_server.key"):
        assert f"./secrets/sidecar/{f}:/secrets/sidecar/{f}:ro" in text, (
            f"docker-compose.yml must single-file-mount {f} into the "
            f"instrument-provider container."
        )


def test_compose_passes_ssl_env_to_sidecar():
    text = COMPOSE_YML.read_text()
    for var in ("SIDECAR_SSL_CERTFILE", "SIDECAR_SSL_KEYFILE", "SIDECAR_SSL_CA_CERTS"):
        assert var in text, f"compose missing {var} for sidecar"


# ─────────────────────────────────────────────────────────────────────────────
# 5. Strategy overlays
# ─────────────────────────────────────────────────────────────────────────────

def _overlay_files() -> list[Path]:
    return sorted(
        p for p in STRATEGY_OVERLAYS_DIR.glob("*.yml")
        if "example" not in p.name.lower()
    )


def _skip_if_no_overlays():
    """Overlays in strategies.d/ are operator-specific (gitignored), so a
    clean clone has none. Skip rather than vacuously pass."""
    if not _overlay_files():
        pytest.skip(
            "No strategy overlays in strategies.d/ — operator hasn't "
            "deployed any yet. Mount the sidecar cert chain when copying "
            "from strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example."
        )


def test_all_strategy_overlays_mount_sidecar_certs():
    _skip_if_no_overlays()
    offenders = []
    for path in _overlay_files():
        text = path.read_text()
        if "/secrets/sidecar" not in text:
            offenders.append(path.name)
    assert not offenders, (
        f"These strategy overlays don't mount the sidecar cert chain: "
        f"{offenders}. Re-run the migration that adds "
        f"./secrets/sidecar:/secrets/sidecar:ro to each volume block."
    )


def test_all_strategy_overlays_set_client_env_vars():
    _skip_if_no_overlays()
    offenders = []
    for path in _overlay_files():
        text = path.read_text()
        missing = [
            v for v in (
                "INSTRUMENT_PROVIDER_URL",
                "SIDECAR_CLIENT_CERT",
                "SIDECAR_CLIENT_KEY",
                "SIDECAR_CA_BUNDLE",
            )
            if v not in text
        ]
        if missing:
            offenders.append((path.name, missing))
    assert not offenders, (
        f"Strategy overlays missing sidecar client env vars: {offenders}"
    )


def test_template_overlay_has_sidecar_config():
    """The shipped operator template MUST include the sidecar mTLS
    config so new strategies pick it up by default."""
    template = STRATEGY_OVERLAYS_DIR / "_TEMPLATE_DO_NOT_RUN.yml.example"
    assert template.is_file(), f"Missing template overlay at {template}"
    text = template.read_text()
    for var in (
        "/secrets/sidecar",
        "INSTRUMENT_PROVIDER_URL",
        "SIDECAR_CLIENT_CERT",
        "SIDECAR_CLIENT_KEY",
        "SIDECAR_CA_BUNDLE",
    ):
        assert var in text, (
            f"strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example missing {var!r}. "
            f"New operator strategies won't speak mTLS to the sidecar."
        )
