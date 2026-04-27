"""
B4 — docker-socket-proxy in Strict mode.

Strict mode = read-only API surface. Lifecycle ops go through the PG `commands`
queue. The privileged docker.sock mount is isolated to this single container.
"""
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE = REPO_ROOT / "docker-compose.yml"


def _services_section() -> str:
    text = COMPOSE.read_text()
    return text.split("\nservices:", 1)[1].split("\nvolumes:", 1)[0]


def test_proxy_service_present():
    assert "docker-socket-proxy:" in _services_section()


def test_proxy_uses_pinned_tecnativa_image():
    """Pinned tag — no `:latest` (reproducibility)."""
    text = _services_section()
    assert re.search(r"image:\s*tecnativa/docker-socket-proxy:[\w.-]+", text), (
        "docker-socket-proxy must use a pinned tecnativa image tag"
    )
    assert "tecnativa/docker-socket-proxy:latest" not in text


def test_proxy_lifecycle_mode_env_flags():
    """Operator chose lifecycle mode (item 51-C/b, 2026-04-26): allow
    POST + start/stop/restart so the dashboard's Health-page lifecycle
    buttons work, but keep EXEC + BUILD + COMMIT + IMAGES + NETWORKS +
    VOLUMES off so the proxy can't be used to attach mounts, pull
    images, or open a shell inside containers.

    Original Strict mode (POST=0) was tightened too far — operators
    couldn't restart a wedged strategy from the UI, defeating the
    dashboard's purpose. The non-negotiable invariant is EXEC=0:
    no shell access via the proxy, ever.
    """
    text = _services_section()
    must_be_one = (
        "CONTAINERS: 1",       # /containers/* read
        "INFO:       1",       # /info, /version
        "EVENTS:     1",       # /events stream
        "POST:       1",       # restart/start/stop
        "ALLOW_RESTARTS: 1",
        "ALLOW_START:    1",
        "ALLOW_STOP:     1",
    )
    must_be_zero = (
        "EXEC:       0",       # NON-NEGOTIABLE — no shell exec via proxy
        "BUILD:      0",
        "COMMIT:     0",
        "NETWORKS:   0",
        "VOLUMES:    0",
        "IMAGES:     0",
        "SWARM:      0",
    )
    for ok in must_be_one:
        assert ok in text, f"docker-socket-proxy must have `{ok}` set"
    for off in must_be_zero:
        assert off in text, f"docker-socket-proxy must have `{off}` set"


def test_proxy_socket_mount_is_readonly():
    text = _services_section()
    assert "/var/run/docker.sock:/var/run/docker.sock:ro" in text


def test_health_monitor_no_longer_mounts_docker_sock():
    """The proxy is the SOLE holder of the docker.sock privileged mount."""
    text = _services_section()
    # Find the health-monitor service block specifically and assert it has no socket mount
    hm_start = text.index("health-monitor:")
    hm_block = text[hm_start:hm_start + 4000]   # generous window
    next_service = re.search(r"\n  [a-z][a-z0-9_-]*:\n", hm_block[len("health-monitor:"):])
    if next_service:
        hm_block = hm_block[: len("health-monitor:") + next_service.start()]
    assert "/var/run/docker.sock" not in hm_block, (
        "health-monitor must reach Docker via docker-socket-proxy, not a direct socket mount"
    )


def test_health_monitor_uses_docker_host_env():
    """DOCKER_HOST=tcp://docker-socket-proxy:2375 routes docker-py through proxy."""
    text = _services_section()
    assert 'DOCKER_HOST:           "tcp://docker-socket-proxy:2375"' in text \
        or 'DOCKER_HOST: tcp://docker-socket-proxy:2375' in text


def test_health_monitor_depends_on_proxy_health():
    text = _services_section()
    hm_start = text.index("health-monitor:")
    hm_block = text[hm_start:hm_start + 4000]
    assert "docker-socket-proxy:\n        condition: service_healthy" in hm_block


def test_health_monitor_uses_psycopg2_no_exec():
    """The freshness check must run via psycopg2 — not by exec'ing into postgres
    (which the proxy blocks in Strict mode)."""
    src = (REPO_ROOT / "ops" / "health-monitor" / "health_monitor.py").read_text()
    assert "import psycopg2" in src
    assert "psycopg2.connect" in src
    assert "exec_run" not in src, "health-monitor must not use docker exec_run (Strict mode blocks EXEC)"


def test_health_monitor_dockerfile_has_psycopg2():
    df = (REPO_ROOT / "ops" / "health-monitor" / "Dockerfile").read_text()
    assert "psycopg2" in df
