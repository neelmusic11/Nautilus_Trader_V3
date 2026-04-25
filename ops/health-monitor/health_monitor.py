"""
health_monitor.py — V3 platform watchdog. Reports container failures and stale
PG market data via Telegram.

V3 architecture (vs V2):
  - Container API access goes through docker-socket-proxy (Strict mode:
    CONTAINERS=1, INFO=1, EVENTS=1; NO POST, EXEC, restarts). This container
    has zero direct Docker socket access. DOCKER_HOST=tcp://docker-socket-proxy:2375
    is read by docker-py automatically.
  - PG queries go through psycopg2 directly (no `docker exec` into postgres).
    DSN read from POSTGRES_DSN_FILE secret.
  - Strategy auto-discovery via `nautilus.monitor=true` label — operators
    don't edit env when adding strategy plugins.
  - SQLite mount dropped (V3 has no SQLite).

Loop: every CHECK_INTERVAL_SECS (default 30s).
Freshness check runs every 10 minutes (20 × 30s loops).
"""
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import docker
import psycopg2
import requests

log = logging.getLogger("health_monitor")


def _read_secret(env_var: str) -> str:
    """env var holds either the secret-file path or the value directly."""
    raw = os.environ.get(env_var, "")
    if not raw:
        return ""
    p = Path(raw)
    if p.exists():
        return p.read_text().strip()
    return raw


TELEGRAM_TOKEN = _read_secret("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT  = _read_secret("TELEGRAM_CHAT_ID")
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL_SECS", "30"))

# Platform containers from env. Strategies are auto-discovered via label.
_PLATFORM_DEFAULT = "nt-v3-postgres,nt-v3-manager,nt-v3-binance-data-updater"
PLATFORM_CONTAINERS = [
    n.strip() for n in os.getenv("HEALTH_MONITOR_CONTAINERS", _PLATFORM_DEFAULT).split(",")
    if n.strip()
]
STRATEGY_LABEL = os.getenv("HEALTH_MONITOR_STRATEGY_LABEL", "nautilus.monitor=true")

POSTGRES_CONTAINER = os.getenv("POSTGRES_CONTAINER_NAME", "nt-v3-postgres")


def _read_pg_dsn() -> str:
    """Read PG DSN from POSTGRES_DSN_FILE secret. Required for freshness check."""
    file_path = os.environ.get("POSTGRES_DSN_FILE", "")
    if not file_path:
        return ""
    try:
        return Path(file_path).read_text().strip()
    except Exception as exc:
        log.warning("Cannot read POSTGRES_DSN_FILE %s: %s", file_path, exc)
        return ""


POSTGRES_DSN = _read_pg_dsn()

UNHEALTHY_THRESHOLD = 2  # consecutive unhealthy checks before alerting
_STALE_ALERT_COOLDOWN_SECS = 3600  # 1h between successive stale-data alerts

_unhealthy_counts: dict[str, int] = {}
_alerted: dict[str, bool] = {}
_last_restart_count: dict[str, int] = {}
_last_stale_alert_ts: float = 0.0
_HEARTBEAT_FILE = Path("/tmp/health_monitor_alive")


def send_telegram(message: str, severity: str = "INFO") -> None:
    prefix = {
        "CRITICAL": "🚨 CRITICAL",
        "HIGH":     "⚠️ HIGH",
        "MEDIUM":   "📋 MEDIUM",
        "INFO":     "ℹ️ INFO",
    }.get(severity, severity)
    full = f"{prefix} [{datetime.now(timezone.utc).strftime('%H:%M UTC')}]\n{message}"

    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        log.warning("Telegram not configured — alert skipped: %s", full[:80])
        return

    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT, "text": full, "parse_mode": "HTML"},
            timeout=10,
        )
        resp.raise_for_status()
    except Exception as e:
        log.error("Telegram send failed: %s", e)


def discover_monitored(client: docker.DockerClient) -> list[str]:
    """Platform list (env) + every container with the strategy monitor label."""
    monitored: list[str] = list(PLATFORM_CONTAINERS)
    try:
        labeled = client.containers.list(all=True, filters={"label": STRATEGY_LABEL})
        for c in labeled:
            if c.name not in monitored:
                monitored.append(c.name)
    except Exception as exc:
        log.warning("Label discovery failed (continuing with platform list): %s", exc)
    return monitored


def check_containers(client: docker.DockerClient) -> None:
    for name in discover_monitored(client):
        try:
            container = client.containers.get(name)
            status = container.status
            health = (
                container.attrs.get("State", {})
                .get("Health", {})
                .get("Status", "none")
            )
            restart_count = container.attrs.get("RestartCount", 0)

            # Restart detection
            prev = _last_restart_count.get(name, -1)
            delta = restart_count - prev
            if prev >= 0 and delta > 0:
                started_at = container.attrs.get("State", {}).get("StartedAt", "unknown")
                severity = "CRITICAL" if delta >= 3 else "HIGH"
                send_telegram(
                    f"<b>{name}</b> restarted (+{delta}, total={restart_count}).\n"
                    f"Started at: {started_at}\n"
                    f"Check: <code>docker logs --tail 30 {name}</code>",
                    severity=severity,
                )
            _last_restart_count[name] = restart_count

            # Not running
            if status != "running":
                _unhealthy_counts[name] = _unhealthy_counts.get(name, 0) + 1
                if _unhealthy_counts[name] >= UNHEALTHY_THRESHOLD and not _alerted.get(name):
                    send_telegram(
                        f"<b>{name}</b> is <b>{status}</b> (not running).\n"
                        f"Consecutive failures: {_unhealthy_counts[name]}",
                        severity="CRITICAL",
                    )
                    _alerted[name] = True
                continue

            # Unhealthy
            if health == "unhealthy":
                _unhealthy_counts[name] = _unhealthy_counts.get(name, 0) + 1
                if _unhealthy_counts[name] >= UNHEALTHY_THRESHOLD and not _alerted.get(name):
                    send_telegram(
                        f"<b>{name}</b> healthcheck UNHEALTHY × {_unhealthy_counts[name]}.\n"
                        f"Check: <code>docker logs --tail 30 {name}</code>",
                        severity="CRITICAL",
                    )
                    _alerted[name] = True
                continue

            # Healthy — clear counters, send recovery message if previously alerted
            if _alerted.get(name):
                send_telegram(f"✅ <b>{name}</b> recovered (now healthy).", severity="INFO")
            _unhealthy_counts[name] = 0
            _alerted[name] = False

        except docker.errors.NotFound:
            _unhealthy_counts[name] = _unhealthy_counts.get(name, 0) + 1
            if _unhealthy_counts[name] >= UNHEALTHY_THRESHOLD and not _alerted.get(name):
                send_telegram(
                    f"<b>{name}</b> NOT FOUND (container missing entirely).\n"
                    f"Run: <code>./scripts/start.sh</code>",
                    severity="CRITICAL",
                )
                _alerted[name] = True

        except Exception as e:
            log.error("Error checking %s: %s", name, e)


def check_data_freshness(_client: docker.DockerClient) -> None:
    """Alert on stale PG marketdata. 1h cooldown between successive alerts.

    Uses psycopg2 directly (no `docker exec`) — required because the proxy
    runs in Strict mode without EXEC permission.
    """
    global _last_stale_alert_ts
    now_s = time.time()
    if now_s - _last_stale_alert_ts < _STALE_ALERT_COOLDOWN_SECS:
        return

    if not POSTGRES_DSN:
        log.warning("POSTGRES_DSN not configured — skipping freshness check")
        return

    def _epoch(conn, sql: str) -> float | None:
        with conn.cursor() as cur:
            cur.execute(sql)
            row = cur.fetchone()
        if not row or row[0] is None:
            return None
        try:
            return float(row[0])
        except (TypeError, ValueError):
            return None

    try:
        with psycopg2.connect(POSTGRES_DSN, connect_timeout=5) as conn:
            max_6h = _epoch(conn, "SELECT EXTRACT(EPOCH FROM MAX(ts)) FROM candles WHERE venue='BINANCE' AND timeframe='6h'")
            max_1h = _epoch(conn, "SELECT EXTRACT(EPOCH FROM MAX(ts)) FROM candles WHERE venue='BINANCE' AND timeframe='1h'")
            max_5m = _epoch(conn, "SELECT EXTRACT(EPOCH FROM MAX(ts)) FROM candles_5m WHERE venue='BINANCE'")
    except Exception as exc:
        log.error("Freshness check failed (PG): %s", exc)
        send_telegram(
            f"PG freshness query failed: {exc}\n"
            f"Check: <code>docker logs --tail 60 {POSTGRES_CONTAINER}</code>",
            severity="CRITICAL",
        )
        _last_stale_alert_ts = now_s
        return

    now = datetime.now(timezone.utc)
    issues: list[str] = []

    def _fmt(epoch):
        return "none" if epoch is None else datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # 6h: boundary-based
    if max_6h is None:
        issues.append("6h candles missing")
    else:
        max_6h_ts = datetime.fromtimestamp(max_6h, tz=timezone.utc)
        tf_s = 6 * 3600
        current_open = datetime.fromtimestamp(int(now.timestamp() // tf_s) * tf_s, tz=timezone.utc)
        grace_deadline = current_open + timedelta(hours=2)
        required_open = (current_open - timedelta(hours=12)) if now < grace_deadline else (current_open - timedelta(hours=6))
        if max_6h_ts < required_open:
            issues.append(
                "6h stale (max_ts=%s required_open>=%s)" % (
                    _fmt(max_6h),
                    required_open.strftime("%Y-%m-%d %H:%M UTC"),
                )
            )

    # 1h / 5m: max-age policy
    max_age = timedelta(hours=4)
    if max_1h is None:
        issues.append("1h candles missing")
    else:
        age_1h = now - datetime.fromtimestamp(max_1h, tz=timezone.utc)
        if age_1h > max_age:
            issues.append(f"1h stale (max_ts={_fmt(max_1h)} age={str(age_1h).split('.')[0]})")

    if max_5m is None:
        issues.append("5m candles missing")
    else:
        age_5m = now - datetime.fromtimestamp(max_5m, tz=timezone.utc)
        if age_5m > max_age:
            issues.append(f"5m stale (max_ts={_fmt(max_5m)} age={str(age_5m).split('.')[0]})")

    log.info("PG freshness | 6h=%s | 1h=%s | 5m=%s", _fmt(max_6h), _fmt(max_1h), _fmt(max_5m))

    if not issues:
        return

    severity = "CRITICAL" if any(s.startswith("6h") for s in issues) else "HIGH"
    send_telegram("PG marketdata stale/unhealthy\n" + "\n".join(f"- {i}" for i in issues), severity=severity)
    _last_stale_alert_ts = now_s


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log.info("Health monitor started (V3)")
    log.info("Platform list: %s", PLATFORM_CONTAINERS)
    log.info("Strategy auto-discovery label: %s", STRATEGY_LABEL)
    log.info("Docker API: %s", os.getenv("DOCKER_HOST", "unix:///var/run/docker.sock"))
    log.info("PG: %s", "configured (psycopg2)" if POSTGRES_DSN else "NOT configured — freshness check disabled")

    # docker.from_env() honors DOCKER_HOST; falls back to socket if unset.
    client = docker.from_env()
    initial = discover_monitored(client)
    send_telegram(
        f"✅ V3 health-monitor started — watching {len(initial)} container(s): "
        f"{', '.join(initial)}",
        severity="INFO",
    )

    freshness_counter = 0
    while True:
        check_containers(client)

        freshness_counter += 1
        if freshness_counter >= 20:  # every 10 min (20 × 30s)
            check_data_freshness(client)
            freshness_counter = 0

        try:
            _HEARTBEAT_FILE.write_text(str(time.time()))
        except Exception as exc:
            log.warning("Heartbeat file write failed: %s", exc)

        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
