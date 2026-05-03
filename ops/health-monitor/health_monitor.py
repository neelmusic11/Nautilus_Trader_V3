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
import redis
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

# WS-3 Option E (2026-05-03) — CDC translator + stablecoin canary monitoring.
REDIS_HOST_HM = os.environ.get("REDIS_HOST", "nt-v3-redis")
REDIS_PORT_HM = int(os.environ.get("REDIS_PORT", "6379"))
CDC_GROUP_NAME = os.environ.get("CDC_GROUP_NAME", "cdc-translator")
CDC_STREAM_PATTERN = os.environ.get(
    "CDC_STREAM_PATTERN", "trader-*:nautilus_msgbus"
)

# Translator-lag alert: trip when consumer-group lag > N entries sustained
# for AGE seconds. Cooldown stops repeats from spamming the channel.
_CDC_LAG_THRESHOLD = int(os.environ.get("CDC_LAG_THRESHOLD", "100"))
_CDC_LAG_AGE_SECS = int(os.environ.get("CDC_LAG_AGE_SECS", "300"))   # 5 min sustained
_CDC_LAG_COOLDOWN_SECS = int(os.environ.get("CDC_LAG_COOLDOWN_SECS", "900"))  # 15 min between repeats
_cdc_lag_first_seen: dict[str, float] = {}
_cdc_lag_last_alert: dict[str, float] = {}

# Stablecoin canary: daily check that canonical "position" never holds
# stablecoin instruments (regression signal — always 0 in production).
_STABLECOIN_COOLDOWN_SECS = int(os.environ.get("STABLECOIN_COOLDOWN_SECS", "86400"))
_last_stablecoin_alert_ts: float = 0.0

_unhealthy_counts: dict[str, int] = {}
_alerted: dict[str, bool] = {}
_last_restart_count: dict[str, int] = {}
_last_stale_alert_ts: float = 0.0
_HEARTBEAT_FILE = Path("/tmp/health_monitor_alive")
_redis_client: redis.Redis | None = None


def _get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(
            host=REDIS_HOST_HM,
            port=REDIS_PORT_HM,
            decode_responses=True,
            socket_timeout=5,
            socket_keepalive=True,
        )
    return _redis_client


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


def _xinfo_groups_to_dicts(raw) -> list[dict]:
    """Normalize XINFO GROUPS output to a list[dict].

    Some redis-py paths return a list of dicts; raw execute_command returns
    a flat list-of-list. Handle both for resilience across redis-py versions.
    """
    out: list[dict] = []
    for item in raw or []:
        if isinstance(item, dict):
            out.append(item)
        elif isinstance(item, (list, tuple)):
            d = {}
            for i in range(0, len(item), 2):
                if i + 1 < len(item):
                    d[item[i]] = item[i + 1]
            out.append(d)
    return out


def check_translator_lag() -> None:
    """Alert when the CDC translator falls behind a strategy stream.

    Uses Redis consumer-group lag (unread entries) — a true "translator
    can't keep up" signal. The translator's per-batch ack=N failed=0 line
    is the steady-state baseline; lag growing means messages are arriving
    faster than they can be processed.

    Trip condition: lag > threshold sustained for >= AGE_SECS, with
    COOLDOWN_SECS between repeat alerts on the same stream.
    """
    try:
        r = _get_redis()
        streams = r.execute_command("KEYS", CDC_STREAM_PATTERN)
    except Exception as exc:
        log.warning("[cdc.lag] redis discover failed: %s", exc)
        return

    now_s = time.time()
    seen_streams: set[str] = set()
    snapshot: list[str] = []  # for one-line steady-state info log

    for stream in streams or []:
        seen_streams.add(stream)
        try:
            raw = r.execute_command("XINFO", "GROUPS", stream)
            groups = _xinfo_groups_to_dicts(raw)
        except Exception as exc:
            log.warning("[cdc.lag] XINFO GROUPS failed for %s: %s", stream, exc)
            continue

        cdc = next((g for g in groups if g.get("name") == CDC_GROUP_NAME), None)
        if cdc is None:
            # Translator hasn't joined this stream yet (new strategy boot).
            continue
        try:
            lag = int(cdc.get("lag") or 0)
        except (TypeError, ValueError):
            continue

        snapshot.append(f"{stream}={lag}")

        if lag <= _CDC_LAG_THRESHOLD:
            _cdc_lag_first_seen.pop(stream, None)
            continue

        first_seen = _cdc_lag_first_seen.get(stream)
        if first_seen is None:
            _cdc_lag_first_seen[stream] = now_s
            log.info("[cdc.lag] stream=%s lag=%d (above threshold; arming sustain timer)",
                     stream, lag)
            continue

        sustained_s = now_s - first_seen
        if sustained_s < _CDC_LAG_AGE_SECS:
            continue

        last_alert = _cdc_lag_last_alert.get(stream, 0.0)
        if now_s - last_alert < _CDC_LAG_COOLDOWN_SECS:
            continue

        send_telegram(
            f"<b>CDC translator lag</b> on <code>{stream}</code>\n"
            f"unread entries: <b>{lag}</b> (threshold: {_CDC_LAG_THRESHOLD})\n"
            f"sustained: {int(sustained_s)}s (alert age: {_CDC_LAG_AGE_SECS}s)\n"
            f"Investigate: <code>docker logs --tail 50 nt-v3-cdc-translator</code>\n"
            f"Recover:     <code>docker compose restart cdc-translator</code>",
            severity="HIGH",
        )
        _cdc_lag_last_alert[stream] = now_s

    # Drop sustain-timer state for streams that disappeared (strategy stopped).
    for stale in list(_cdc_lag_first_seen.keys()):
        if stale not in seen_streams:
            _cdc_lag_first_seen.pop(stale, None)

    if snapshot:
        log.info("[cdc.lag] streams=%d lag=[%s]", len(snapshot), ", ".join(snapshot))


def check_stablecoin_canary() -> None:
    """Alert if canonical 'position' table holds any stablecoin instruments.

    The reconciliation pipeline filters stablecoin balances from positions
    everywhere — appearance in canonical "position" is a regression signal
    (typically: a new stablecoin symbol slipped through the filter).

    Daily check, 24h cooldown between repeat alerts. Healthy = silent.
    """
    global _last_stablecoin_alert_ts
    now_s = time.time()
    if now_s - _last_stablecoin_alert_ts < _STABLECOIN_COOLDOWN_SECS:
        return

    if not POSTGRES_DSN:
        return

    try:
        with psycopg2.connect(POSTGRES_DSN, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT instrument_id
                      FROM "position"
                     WHERE instrument_id ~* '(USDT|USDC|BUSD|FDUSD|TUSD)$'
                       AND closing_order_id IS NULL
                """)
                rows = cur.fetchall()
    except Exception as exc:
        log.warning("[stablecoin] PG query failed: %s", exc)
        return

    if not rows:
        log.info("[stablecoin] canary clean — 0 stablecoin rows in canonical position")
        _last_stablecoin_alert_ts = now_s  # mark as checked-clean to avoid re-running for 24h
        return

    sample = ", ".join(r[0] for r in rows[:10])
    extra = f" (+{len(rows) - 10} more)" if len(rows) > 10 else ""
    send_telegram(
        f"<b>Stablecoin canary BREACHED</b>\n"
        f"canonical \"position\" has <b>{len(rows)}</b> stablecoin row(s):\n"
        f"<code>{sample}{extra}</code>\n"
        f"Reconciliation filter has regressed. Check WS-3 Option E "
        f"translator handlers / bridge actor stablecoin filter.",
        severity="CRITICAL",
    )
    _last_stablecoin_alert_ts = now_s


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
    # Trigger the new checks on the very next iteration (~30s after boot)
    # so deployment issues surface immediately instead of waiting for the
    # full cadence. After the first run the cooldowns / counters take over.
    cdc_lag_counter = 9
    stablecoin_counter = 2879
    while True:
        check_containers(client)

        freshness_counter += 1
        if freshness_counter >= 20:  # every 10 min (20 × 30s)
            check_data_freshness(client)
            freshness_counter = 0

        # WS-3 Option E translator-lag check — every 5 min (10 × 30s).
        cdc_lag_counter += 1
        if cdc_lag_counter >= 10:
            check_translator_lag()
            cdc_lag_counter = 0

        # Stablecoin canary — daily (2880 × 30s = 24h). The function's
        # internal cooldown handles the actual day-cadence; the counter
        # avoids running the PG query too often.
        stablecoin_counter += 1
        if stablecoin_counter >= 2880:
            check_stablecoin_canary()
            stablecoin_counter = 0

        try:
            _HEARTBEAT_FILE.write_text(str(time.time()))
        except Exception as exc:
            log.warning("Heartbeat file write failed: %s", exc)

        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
