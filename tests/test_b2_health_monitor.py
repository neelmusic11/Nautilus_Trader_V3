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


def test_health_monitor_uses_v3_pg_via_dsn_file():
    """V3 reads a full DSN from POSTGRES_DSN_FILE — no separate db/user/container
    fallbacks (which would leak V2 defaults). Refactored under B4 to use
    psycopg2 directly instead of `docker exec` into postgres."""
    src = (HM_DIR / "health_monitor.py").read_text()
    assert "POSTGRES_DSN_FILE" in src
    assert "psycopg2.connect" in src
    # V2 defaults must be gone — no per-component PG env vars (db/user separated)
    assert 'POSTGRES_USER_NAME' not in src
    assert 'POSTGRES_DB_NAME' not in src
    # No V2 db/user names anywhere in module-level code
    module_level = src.split("def ")[0]
    assert '"nautilus"' not in module_level
    assert '"nautilus_user"' not in src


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


def test_compose_health_monitor_uses_proxy_not_socket():
    """B4 refactor — health-monitor reaches Docker via tcp proxy, not socket."""
    text = COMPOSE.read_text()
    # The only socket mount in the compose belongs to docker-socket-proxy
    socket_mount_count = text.count("/var/run/docker.sock:/var/run/docker.sock:ro")
    assert socket_mount_count == 1, (
        f"expected exactly 1 docker.sock mount (proxy only), got {socket_mount_count}"
    )
