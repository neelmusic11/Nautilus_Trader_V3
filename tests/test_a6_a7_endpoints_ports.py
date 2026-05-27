"""
A6 — Public /api/v1/health endpoint (no auth).
A7 — Postgres host port + bind configurable via env.
"""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE = REPO_ROOT / "docker-compose.yml"
ENV_EXAMPLE = REPO_ROOT / ".env.example"
MANAGER_PY = REPO_ROOT / "nui" / "manager" / "manager.py"
# /api/v1/health moved to routers/system.py in A3.T1.4.  Source-grep tests
# now read the carved module so A6 still validates the auth-less + payload
# contract at the source of truth.
SYSTEM_PY = REPO_ROOT / "nui" / "manager" / "routers" / "system.py"


# ─────────── A6 ───────────

def test_a6_health_endpoint_defined():
    src = SYSTEM_PY.read_text()
    assert '@router.get("/health")' in src
    # Must NOT require auth (no Depends(require_auth))
    health_block = src.split('@router.get("/health")', 1)[1].split("\n@router", 1)[0]
    assert "Depends(require_auth)" not in health_block
    assert "Depends(" not in health_block, "/api/v1/health must be public — no Depends() at all"


def test_a6_health_returns_status_timestamp_version():
    src = SYSTEM_PY.read_text()
    health_block = src.split('@router.get("/health")', 1)[1].split("\n@router", 1)[0]
    assert '"status"' in health_block
    assert '"timestamp"' in health_block
    assert '"version"' in health_block


def test_a6_compose_healthcheck_uses_health_endpoint():
    text = COMPOSE.read_text()
    # Manager block specifically
    mgr = text.split("manager:\n", 1)[1].split("\n  health-monitor", 1)[0] if "\n  health-monitor" in text else text.split("manager:\n", 1)[1]
    assert "/api/v1/health" in mgr, "Docker HEALTHCHECK should hit /api/v1/health"


# ─────────── A7 ───────────

def test_a7_postgres_port_is_env_driven():
    text = COMPOSE.read_text()
    # Must reference both env vars with sane defaults
    assert "${NT_V3_POSTGRES_HOST_BIND:-127.0.0.1}" in text
    assert "${NT_V3_POSTGRES_PORT:-5433}" in text
    # Should not contain a bare hardcoded "127.0.0.1:5433:5432"
    assert '"127.0.0.1:5433:5432"' not in text


def test_a7_env_example_documents_postgres_port():
    text = ENV_EXAMPLE.read_text()
    assert "NT_V3_POSTGRES_HOST_BIND" in text
    assert "NT_V3_POSTGRES_PORT" in text


def test_a7_preflight_checks_postgres_port():
    s = (REPO_ROOT / "scripts" / "preflight.sh").read_text()
    assert "NT_V3_POSTGRES_PORT" in s
    assert 'check_port "$PORT_PG"' in s
