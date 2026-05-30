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
    psycopg2 directly instead of `docker exec` into postgres.

    Post AUD-025 (2026-05-25): the DSN read delegates to the canonical
    resolver in ops/health-monitor/dsn.py (byte-identical to nui/sdk/dsn.py,
    enforced by tests/test_dsn_resolver_drift.py). Validation split:
      (a) health_monitor.py imports the canonical resolver
      (b) ops/health-monitor/dsn.py declares POSTGRES_DSN_FILE in the
          trading_ops chain.
    """
    src = (HM_DIR / "health_monitor.py").read_text()
    assert "from dsn import resolve_dsn_or_none" in src, \
        "health_monitor must use canonical resolver"
    dsn_src = (HM_DIR / "dsn.py").read_text()
    assert "POSTGRES_DSN_FILE" in dsn_src, \
        "canonical resolver must declare POSTGRES_DSN_FILE"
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
    """B4 refactor — health-monitor reaches Docker via tcp proxy, not socket.

    The only socket mounts in the compose belong to docker-socket-proxy
    (B4) and the WS-1 Stage 3 v2.6 backup-socket-proxy (dedicated EXEC=1
    proxy on the internal backup-net). All non-proxy services reach Docker
    via tcp DOCKER_HOST against one of these proxies.
    """
    text = COMPOSE.read_text()
    socket_mount_count = text.count("/var/run/docker.sock:/var/run/docker.sock:ro")
    # Allow 1 (B4 only — pre-WS-1 Stage 3) or 2 (B4 + backup-socket-proxy).
    # Anything else is a regression: a non-proxy service grew a direct mount.
    assert socket_mount_count in (1, 2), (
        f"expected 1 (B4 proxy only) or 2 (B4 + WS-1 backup-socket-proxy) "
        f"docker.sock mounts, got {socket_mount_count}"
    )
    # Belt-and-braces: verify the ONLY services with the mount are proxies.
    import re
    # Find each docker.sock mount and the service block it belongs to
    sock_owners = set()
    for match in re.finditer(r"^  ([a-z][a-z0-9_-]*):\s*$", text, flags=re.M):
        service_name = match.group(1)
        # Walk forward in the file until next service or EOF, check for sock mount
        end = text.find("\n  ", match.end())
        if end == -1:
            end = len(text)
        block = text[match.end():end]
        if "/var/run/docker.sock:/var/run/docker.sock:ro" in block:
            sock_owners.add(service_name)
    PROXY_SERVICES = {"docker-socket-proxy", "backup-socket-proxy"}
    non_proxy_owners = sock_owners - PROXY_SERVICES
    assert not non_proxy_owners, (
        f"non-proxy services have direct docker.sock mount (B4 regression): "
        f"{non_proxy_owners}"
    )
