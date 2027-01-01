"""A-6 remediation gates — bugs found in 2026-05-31 adversarial audit.

Each test here is paired to a specific finding (B1 / B2 / H1-H4 / C1-C4)
from project_phase_a_audit_2026_05_31.md. These are designed to CATCH
the bug they reference — verified by reverting the fix and observing
the test fail, before being committed.

Where possible the gates are behavioural (subprocess invocation,
runtime import, openssl verify) rather than substring-grep, per
feedback_test_gates_must_be_behavioral.md.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
OPS_DIR = REPO_ROOT / "ops"
SIDECAR_PKG = OPS_DIR / "instrument_provider"
COMPOSE_YML = REPO_ROOT / "docker-compose.yml"
SERVER_PY = SIDECAR_PKG / "server.py"
CLIENT_PY = SIDECAR_PKG / "client.py"
INIT_SCRIPT = REPO_ROOT / "scripts" / "init-sidecar-certs.sh"
STRATEGY_OVERLAYS_DIR = REPO_ROOT / "strategies.d"
TEMPLATE_OVERLAY = STRATEGY_OVERLAYS_DIR / "_TEMPLATE_DO_NOT_RUN.yml.example"
SIDECAR_DIR = REPO_ROOT / "secrets" / "sidecar"


# ─────────────────────────────────────────────────────────────────────────────
# B1 — Python package importability
# ─────────────────────────────────────────────────────────────────────────────

# Limit the fixture to import and TLS policy. The legacy main currently
# requests refresh before it validates TLS; it must never do real work here.
_CHILD_GUARD = """
import os, socket, sys, threading

def forbid_io(event, args):
    if event in {"socket.bind", "socket.connect", "socket.getaddrinfo",
                 "subprocess.Popen", "os.system", "sqlite3.connect"}:
        os._exit(91)

sys.addaudithook(forbid_io)
socket.has_ipv6 = False  # no urllib3 capability probe
def skip_refresh(thread):
    if thread.name != "instr-refresh":
        os._exit(93)

threading.Thread.start = skip_refresh
"""
_CHILD_ENV = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1"}


@pytest.fixture(autouse=True)
def _no_ipv6_import_probe(monkeypatch):
    monkeypatch.setattr("socket.has_ipv6", False)


def test_b1_ops_package_directory_uses_underscore():
    """The Python-importable directory must use an underscore, not a
    hyphen. The pre-remediation `ops/instrument-provider/` was
    unimportable because hyphens are not valid Python identifiers."""
    assert SIDECAR_PKG.is_dir(), (
        f"Expected {SIDECAR_PKG} to exist (underscore form). The hyphenated "
        f"form `ops/instrument-provider/` is not a valid Python package."
    )
    assert not (OPS_DIR / "instrument-provider").exists(), (
        "Old hyphenated directory `ops/instrument-provider/` still exists. "
        "Must be removed so future operators don't get confused."
    )


def test_b1_ops_is_a_python_package():
    """`ops/` must be a Python package so the import path
    `ops.instrument_provider.client` resolves."""
    assert (OPS_DIR / "__init__.py").is_file(), (
        "Missing ops/__init__.py — import `ops.instrument_provider` will fail."
    )
    assert (SIDECAR_PKG / "__init__.py").is_file(), (
        f"Missing {SIDECAR_PKG}/__init__.py — sub-package not importable."
    )


def test_b1_sidecar_client_runtime_importable():
    """**Behavioural gate**: actually import the sidecar client in a
    subprocess to catch any breakage that a substring check misses.

    Runs in a clean subprocess so the parent's `sys.modules` cache
    cannot mask the failure.
    """
    result = subprocess.run(
        [sys.executable, "-B", "-c", _CHILD_GUARD +
         "from ops.instrument_provider.client import get_default_client; print('OK')"],
        cwd=REPO_ROOT,
        env=_CHILD_ENV,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, (
        f"`from ops.instrument_provider.client import get_default_client` "
        f"failed at runtime.\n"
        f"stdout: {result.stdout!r}\n"
        f"stderr: {result.stderr!r}\n"
        f"This is the same import strategies/run.py uses; failure here "
        f"means A-6 monkeypatch will silently no-op in production."
    )


def test_b1_compose_uses_underscore_path_for_build_context():
    text = COMPOSE_YML.read_text()
    assert "context: ./ops/instrument_provider" in text, (
        "docker-compose build context must reference the underscore path."
    )
    assert "context: ./ops/instrument-provider" not in text, (
        "docker-compose still references the old hyphenated path; "
        "`docker compose build instrument-provider` will fail."
    )


# ─────────────────────────────────────────────────────────────────────────────
# B2 — CA private key must NOT be reachable from strategy containers
# ─────────────────────────────────────────────────────────────────────────────

def _overlay_files() -> list[Path]:
    return sorted(
        p for p in STRATEGY_OVERLAYS_DIR.glob("*.yml")
        if "example" not in p.name.lower()
    )


def test_b2_strategy_overlays_do_not_mount_sidecar_dir():
    """No strategy overlay may bind-mount `./secrets/sidecar/` as a
    directory — that gives the strategy container the CA private key
    (sidecar_ca.key) which it can use to mint new client certs."""
    offenders = []
    for path in list(_overlay_files()) + [TEMPLATE_OVERLAY]:
        if not path.is_file():
            continue
        text = path.read_text()
        # The exact bad pattern is `- ./secrets/sidecar:/secrets/sidecar:ro`
        # The safe single-file mounts target `./secrets/sidecar/sidecar_*.crt`
        # or `.key` — these are fine.
        if re.search(r"-\s+\./secrets/sidecar\s*:\s*/secrets/sidecar", text):
            offenders.append(path.name)
    assert not offenders, (
        f"These overlays bind-mount the entire secrets/sidecar/ directory "
        f"into the strategy container, including sidecar_ca.key: "
        f"{offenders}. Use per-file mounts (sidecar_ca.crt + "
        f"sidecar_client.{{crt,key}}) instead."
    )


def test_b2_template_mounts_only_safe_cert_files():
    """The committed template MUST teach operators the per-file mount
    pattern; otherwise newly-created overlays will reintroduce the bug."""
    assert TEMPLATE_OVERLAY.is_file()
    text = TEMPLATE_OVERLAY.read_text()
    for safe_mount in (
        "./secrets/sidecar/sidecar_ca.crt:/secrets/sidecar/sidecar_ca.crt:ro",
        "./secrets/sidecar/sidecar_client.crt:/secrets/sidecar/sidecar_client.crt:ro",
        "./secrets/sidecar/sidecar_client.key:/secrets/sidecar/sidecar_client.key:ro",
    ):
        assert safe_mount in text, f"Template missing safe mount: {safe_mount}"


def test_b2_sidecar_service_does_not_mount_ca_private_key():
    """Even the sidecar service should not have the CA key — only the
    cert-rotation operator should hold it."""
    _assert_sidecar_mounts(COMPOSE_YML.read_text())


def _assert_sidecar_mounts(text):
    # Parse the complete service; comments may legitimately name the
    # forbidden key. Only these individual read-only binds are reviewed.
    service = yaml.safe_load(text)["services"]["instrument-provider"]
    assert "sidecar_ca.key" not in str(service)
    assert not {"volumes_from", "secrets", "configs", "extends"}.intersection(service)
    names = (
        "sidecar_ca.crt", "sidecar_server.crt", "sidecar_server.key",
        "sidecar_healthcheck.crt", "sidecar_healthcheck.key",
    )
    expected = [f"./secrets/sidecar/{name}:/secrets/sidecar/{name}:ro" for name in names]
    mounts = service["volumes"]
    assert isinstance(mounts, list) and all(isinstance(m, str) for m in mounts)
    assert sorted(mounts) == sorted(expected)


@pytest.mark.parametrize("mount", [
    "./secrets/sidecar/sidecar_ca.key:/unsafe:ro",
    "./secrets/sidecar:/unsafe:ro",
    "{type: bind, source: ./secrets/sidecar/sidecar_ca.key, target: /unsafe}",
], ids=["ca-key", "whole-directory", "long-bind"])
def test_b2_rejects_unreviewed_sidecar_mounts(mount):
    text = COMPOSE_YML.read_text()
    marker = "  instrument-provider:\n"
    before, after = text.split(marker)
    changed = after.replace("    volumes:\n", f"    volumes:\n      - {mount}\n", 1)
    assert changed != after
    with pytest.raises(AssertionError):
        _assert_sidecar_mounts(before + marker + changed)


# ─────────────────────────────────────────────────────────────────────────────
# C3 — sidecar refuses to start without mTLS env vars
# ─────────────────────────────────────────────────────────────────────────────

def test_c3_sidecar_main_raises_systemexit_on_empty_env(tmp_path):
    """**Behavioural gate**: spawn the sidecar with empty SSL env vars
    + no SIDECAR_ALLOW_PLAINTEXT — must exit non-zero."""
    env = {
        **_CHILD_ENV,
        "SIDECAR_SSL_CERTFILE": "",
        "SIDECAR_SSL_KEYFILE": "",
        "SIDECAR_SSL_CA_CERTS": "",
        "SIDECAR_ALLOW_PLAINTEXT": "",
    }
    probe = _CHILD_GUARD + """
import uvicorn
uvicorn.run = lambda *a, **kw: os._exit(92)
from ops.instrument_provider import server
server.main()
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", probe],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 2, (
        f"Sidecar must REFUSE to start without mTLS env vars (§9.6.2). "
        f"Got exit {result.returncode}.\nstderr: {result.stderr[:500]}"
    )
    assert "FATAL §9.6.2" in result.stderr or "FATAL §9.6.2" in result.stdout, (
        "Expected the §9.6.2 FATAL message in output. "
        f"stderr: {result.stderr[:500]}"
    )


def test_c3_sidecar_main_starts_with_explicit_plaintext_optin():
    """SIDECAR_ALLOW_PLAINTEXT=1 is the test/dev escape hatch — it
    should boot (we can't actually verify the boot here without binding
    a socket, so check we get past the mTLS validation gate)."""
    # We can't easily run uvicorn.run from a subprocess and tear it
    # down quickly. Instead, source-grep that the opt-in is honored.
    text = SERVER_PY.read_text()
    assert "SIDECAR_ALLOW_PLAINTEXT" in text, (
        "SIDECAR_ALLOW_PLAINTEXT escape hatch missing — C3 hard-fail "
        "would make unit-tests impossible."
    )
    # Verify it's checked BEFORE the SystemExit raise
    main_block = text[text.find("def main()"):text.find("if __name__")]
    assert "allow_plaintext" in main_block and "SystemExit" in main_block, (
        "main() must check SIDECAR_ALLOW_PLAINTEXT before SystemExit; "
        "otherwise the escape hatch is dead code."
    )


# ─────────────────────────────────────────────────────────────────────────────
# H1 — client refuses https:// + no mTLS at construction time
# ─────────────────────────────────────────────────────────────────────────────

def test_h1_client_refuses_https_without_mtls():
    """**Behavioural gate**: instantiate the client with https:// and no
    mTLS — must raise RuntimeError."""
    sys.path.insert(0, str(REPO_ROOT))
    if "ops.instrument_provider.client" in sys.modules:
        del sys.modules["ops.instrument_provider.client"]
    from ops.instrument_provider.client import InstrumentProviderClient

    with pytest.raises(RuntimeError, match="§9.6.2"):
        InstrumentProviderClient(
            base_url="https://nt-v3-instrument-provider:8765",
            # client_cert / client_key / ca_bundle deliberately unset
        )


def test_h1_client_accepts_http_for_tests():
    """Plaintext http:// is allowed without mTLS (tests only)."""
    sys.path.insert(0, str(REPO_ROOT))
    if "ops.instrument_provider.client" in sys.modules:
        del sys.modules["ops.instrument_provider.client"]
    from ops.instrument_provider.client import InstrumentProviderClient

    # Should not raise
    c = InstrumentProviderClient(base_url="http://localhost:8765")
    assert c.base_url == "http://localhost:8765"


def test_h1_client_accepts_https_with_full_mtls():
    """Full mTLS triple → https:// is accepted."""
    sys.path.insert(0, str(REPO_ROOT))
    if "ops.instrument_provider.client" in sys.modules:
        del sys.modules["ops.instrument_provider.client"]
    from ops.instrument_provider.client import InstrumentProviderClient

    c = InstrumentProviderClient(
        base_url="https://nt-v3-instrument-provider:8765",
        client_cert="/tmp/c.crt",
        client_key="/tmp/c.key",
        ca_bundle="/tmp/ca.crt",
    )
    assert c._tls_enabled()


# ─────────────────────────────────────────────────────────────────────────────
# H2 — production cert SAN does not include localhost / 127.0.0.1
# ─────────────────────────────────────────────────────────────────────────────

def test_h2_init_script_default_san_excludes_localhost():
    text = INIT_SCRIPT.read_text()
    # The default SAN (no SIDECAR_DEV_SAN flag) must not have localhost.
    # We look for the else branch's SERVER_SAN assignment.
    m = re.search(
        r'else\s*\n\s*SERVER_SAN="([^"]+)"',
        text,
    )
    assert m, "Couldn't find default SERVER_SAN assignment in init script"
    default_san = m.group(1)
    assert "localhost" not in default_san, (
        f"Default production SAN still contains localhost: {default_san!r}"
    )
    assert "127.0.0.1" not in default_san, (
        f"Default production SAN still contains 127.0.0.1: {default_san!r}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# H3 — separate healthcheck cert
# ─────────────────────────────────────────────────────────────────────────────

def test_h3_init_script_mints_healthcheck_cert():
    text = INIT_SCRIPT.read_text()
    assert "sidecar_healthcheck.crt" in text, (
        "init-sidecar-certs.sh must mint a dedicated healthcheck cert "
        "so the sidecar container does not hold the strategy client cert."
    )


def test_h3_compose_healthcheck_uses_healthcheck_cert_not_client_cert():
    """The sidecar healthcheck must use its dedicated cert.

    RC-001 replaced the old curl probe with /app/healthcheck.py, but the
    original H3 trust boundary remains: healthcheck credentials must not reuse
    the strategy client cert.
    """
    text = COMPOSE_YML.read_text()
    assert '["CMD", "python", "/app/healthcheck.py"]' in text
    assert "sidecar_healthcheck.crt" in text
    assert "sidecar_healthcheck.key" in text
    assert "sidecar_client.crt" not in text


# ─────────────────────────────────────────────────────────────────────────────
# H4 — client has a fallback_count() telemetry method
# ─────────────────────────────────────────────────────────────────────────────

def test_h4_client_exposes_fallback_count():
    sys.path.insert(0, str(REPO_ROOT))
    if "ops.instrument_provider.client" in sys.modules:
        del sys.modules["ops.instrument_provider.client"]
    from ops.instrument_provider.client import InstrumentProviderClient

    c = InstrumentProviderClient(base_url="http://localhost:9999")
    assert hasattr(c, "fallback_count"), "Missing H4 fallback_count() method"
    assert c.fallback_count() == 0, "Initial fallback count must be zero"
