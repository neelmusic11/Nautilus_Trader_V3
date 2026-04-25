"""
B2 — Health monitor port. Watches platform + auto-discovered strategy
containers, reports container state and PG data freshness via Telegram.
"""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HM_DIR = REPO_ROOT / "ops" / "health-monitor"
COMPOSE = REPO_ROOT / "docker-compose.yml"


def test_health_monitor_dir_self_contained():
    assert HM_DIR.is_dir()
    assert (HM_DIR / "health_monitor.py").exists()
    assert (HM_DIR / "Dockerfile").exists()


def test_health_monitor_uses_v3_pg_defaults():
    """Defaults must match V3 schema, not V2's nautilus / nautilus_user."""
    src = (HM_DIR / "health_monitor.py").read_text()
    assert 'POSTGRES_DB_NAME",        "nt_trading"' in src or '"nt_trading"' in src
    assert '"nt_trading_ops"' in src
    assert '"nt-v3-postgres"' in src
    # V2 defaults must be gone
    assert '"nautilus_user"' not in src
    # The bare default db name "nautilus" must not appear as a fallback
    assert '"nautilus"' not in src.split("def ")[0]  # only check module-level


def test_health_monitor_supports_label_discovery():
    """Strategies are auto-discovered via label; operators don't edit env per
    new strategy plugin."""
    src = (HM_DIR / "health_monitor.py").read_text()
    assert "discover_monitored" in src
    assert 'STRATEGY_LABEL' in src
    assert 'nautilus.monitor=true' in src


def test_health_monitor_reads_telegram_secret_safely():
    """Empty Telegram config must NOT crash — it's an optional integration."""
    src = (HM_DIR / "health_monitor.py").read_text()
    assert "if not TELEGRAM_TOKEN or not TELEGRAM_CHAT" in src
    assert 'log.warning("Telegram not configured' in src


def test_compose_health_monitor_service_present():
    text = COMPOSE.read_text()
    assert "  health-monitor:" in text, "health-monitor service missing"
    assert "image: nt-v3-health-monitor:latest" in text
    # Build context relative
    assert "context: ./ops/health-monitor" in text


def test_compose_health_monitor_uses_env_driven_docker_gid():
    """group_add must read the host's docker GID from env, not hardcode 984."""
    text = COMPOSE.read_text()
    assert '"${DOCKER_GID:-984}"' in text or "${DOCKER_GID:-984}" in text


def test_compose_health_monitor_socket_is_readonly():
    """The Docker socket mount must be :ro — no write/exec/create surface."""
    text = COMPOSE.read_text()
    assert "/var/run/docker.sock:/var/run/docker.sock:ro" in text


def test_env_example_documents_docker_gid():
    text = (REPO_ROOT / ".env.example").read_text()
    assert "DOCKER_GID" in text


def test_start_script_auto_detects_docker_gid():
    s = (REPO_ROOT / "scripts" / "start.sh").read_text()
    assert "getent group docker" in s
    assert "DOCKER_GID" in s
