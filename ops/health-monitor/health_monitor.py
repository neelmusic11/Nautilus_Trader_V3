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
import re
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
    """Resolve PG DSN via canonical resolver (AUD-025). Returns '' on miss;
    callers guard with `if not POSTGRES_DSN: ...` and skip the freshness
    check (graceful-degrade preserved).

    Lazy-init pattern: the actual resolution happens the first time
    POSTGRES_DSN is accessed via _get_postgres_dsn() below — not at module
    import time. Per A2.T2 Round-2 Lens 6 §D: avoids the health-monitor
    container failing to import if a transient permission error occurs
    while reading the secret at startup."""
    from dsn import resolve_dsn_or_none
    return resolve_dsn_or_none("trading_ops") or ""


_POSTGRES_DSN_CACHE: str | None = None


def _get_postgres_dsn() -> str:
    """Cached lazy-init accessor for POSTGRES_DSN; resolves on first call."""
    global _POSTGRES_DSN_CACHE
    if _POSTGRES_DSN_CACHE is None:
        _POSTGRES_DSN_CACHE = _read_pg_dsn()
    return _POSTGRES_DSN_CACHE


# Maintained for back-compat: existing call sites at lines 257-260, 450-460,
# 628 reference `POSTGRES_DSN` as a module-level constant. This eager-eval
# is now safe because _read_pg_dsn() is wrapped by resolve_dsn_or_none
# which returns "" on any error (no exception escapes module import).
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

# Translator handler-failure alert (3.1.15+): the translator's per-batch
# log line is "[cdc] batch acked=N failed=M". The §0.3 gate criterion is
# failed=0 sustained. Soak (2026-05-03→04) caught two handler bugs that
# silently dropped messages without setting failed>0, but going forward
# any non-zero failed count means a translator handler bug — alert
# immediately so we don't lose canonical events.
_CDC_FAIL_COOLDOWN_SECS = int(os.environ.get("CDC_FAIL_COOLDOWN_SECS", "1800"))
_last_cdc_fail_alert_ts: float = 0.0
_last_cdc_fail_cursor: dict[str, int] = {"acked": 0, "failed": 0}

# Redis disk-growth alert (3.1.15+): NT-core's RedisMessageBusDatabase
# autotrim is configured per-strategy. AOF rewrite can transiently balloon
# disk during snapshotting; long-running translator outages would defeat
# the autotrim. Alert when used_memory_dataset crosses thresholds so
# disk-fill never silently degrades the cluster.
#
# 2026-05-31 thresholds (operator request after sidecar smoke gate):
#   WARN raised 512 MiB → 1.5 GiB (was constantly tripped — fleet steady
#     state runs ~945 MiB today, dominated by S4/S5 per-instrument streams).
#   CRIT raised 1 GiB → 1.8 GiB (200 MiB cushion below maxmemory=2 GiB so
#     we get a Telegram alert BEFORE the noeviction policy starts dropping
#     writes).
# To restore the old thresholds for a noisy testbed: set
#   REDIS_MEM_WARN_BYTES=536870912  REDIS_MEM_CRIT_BYTES=1073741824
_REDIS_MEM_WARN_BYTES = int(os.environ.get("REDIS_MEM_WARN_BYTES", str(1536 * 1024 * 1024)))  # 1.5 GiB
_REDIS_MEM_CRIT_BYTES = int(os.environ.get("REDIS_MEM_CRIT_BYTES", str(1843 * 1024 * 1024)))  # 1.8 GiB
_REDIS_MEM_COOLDOWN_SECS = int(os.environ.get("REDIS_MEM_COOLDOWN_SECS", "1800"))
_last_redis_mem_alert_ts: float = 0.0
_last_redis_mem_severity: str | None = None  # tracks WARN→CRIT transitions

_unhealthy_counts: dict[str, int] = {}
_alerted: dict[str, bool] = {}
_last_restart_count: dict[str, int] = {}
_last_stale_alert_ts: float = 0.0
_HEARTBEAT_FILE = Path("/tmp/health_monitor_alive")
_redis_client: redis.Redis | None = None

# A4.T6 (RX-6): supervisor wrapper in strategies/run.py emits structured
# log line `[supervisor] strategy=<alias> on_start_attempt=<n> within_60s=<m>`
# every time Strategy.on_start is invoked. m>=1 means the strategy is
# re-entering on_start inside a single container life — RX-6's hidden
# retry storm. Container also self-exits after m>=3 in the same window,
# but the log-line alert gets the operator pages BEFORE the exit so they
# can investigate the strategy code rather than the container state.
_SUPERVISOR_LINE_RE = re.compile(
    r"\[supervisor\] strategy=(?P<alias>\S+) on_start_attempt=(?P<n>\d+) within_60s=(?P<m>\d+)"
)
_INTERNAL_RESTART_COOLDOWN_SECS = int(
    os.environ.get("INTERNAL_RESTART_COOLDOWN_SECS", "3600")
)
_internal_restart_last_alert: dict[str, float] = {}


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
        # SCAN, not KEYS — KEYS is O(N) and blocks Redis' single-threaded
        # event loop for the duration. Under load that stalls every other
        # client (translator, strategy MessageBus publishers). SCAN
        # cursor-iterates and never blocks long enough to matter.
        streams = list(r.scan_iter(match=CDC_STREAM_PATTERN, count=100))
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
                     WHERE split_part(instrument_id, '.', 1) IN ('USDT','USDC','BUSD','FDUSD','TUSD')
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


def check_translator_handler_failures(client: docker.DockerClient) -> None:
    """Alert when the CDC translator reports handler failures in its
    per-batch log line.

    The translator emits ``[cdc] batch acked=N failed=M`` once per batch.
    Soak (2026-05-03→04) caught two silently-dropped message classes
    (``health:heartbeat`` non-msgpack payload, CryptoPerpetual handler
    routing miss) that did NOT bump failed>0; those required separate
    fixes (`450612f`). Going forward, any non-zero ``failed`` count
    represents a NEW handler bug that drops canonical events — alert
    immediately.

    Cursor-based: tracks the last seen acked/failed cumulative deltas.
    A growing failed counter trips the alert; matched-acked is healthy.
    """
    global _last_cdc_fail_alert_ts
    now_s = time.time()
    if now_s - _last_cdc_fail_alert_ts < _CDC_FAIL_COOLDOWN_SECS:
        return
    try:
        container = client.containers.get("nt-v3-cdc-translator")
    except docker.errors.NotFound:
        return
    except Exception as exc:
        log.warning("[cdc.fail] translator container lookup failed: %s", exc)
        return

    # Pull a slice of recent stdout (last ~5 min). The translator emits
    # multiple batch lines per second; tail bound prevents unbounded reads.
    try:
        logs = container.logs(since=int(now_s - 300), tail=2000).decode("utf-8", errors="replace")
    except Exception as exc:
        log.warning("[cdc.fail] translator log read failed: %s", exc)
        return

    total_failed = 0
    total_acked = 0
    for line in logs.splitlines():
        if "[cdc] batch acked=" not in line:
            continue
        try:
            # "... [cdc] batch acked=N failed=M"
            tail = line.split("[cdc] batch acked=", 1)[1]
            acked_str, _, rest = tail.partition(" failed=")
            failed_str = rest.strip().split()[0] if rest else "0"
            total_acked += int(acked_str)
            total_failed += int(failed_str)
        except (ValueError, IndexError):
            continue

    cursor_acked = _last_cdc_fail_cursor.get("acked", 0)
    cursor_failed = _last_cdc_fail_cursor.get("failed", 0)
    delta_failed = max(0, total_failed - cursor_failed)
    delta_acked = max(0, total_acked - cursor_acked)
    _last_cdc_fail_cursor["acked"] = total_acked
    _last_cdc_fail_cursor["failed"] = total_failed

    if delta_failed > 0:
        send_telegram(
            f"<b>CDC translator handler failures</b>\n"
            f"failed batches in last 5 min: <b>{delta_failed}</b>\n"
            f"alongside acked: {delta_acked}\n"
            f"This is a handler-routing or schema-mismatch bug — "
            f"canonical events are being dropped. Investigate now:\n"
            f"<code>docker logs --since 5m nt-v3-cdc-translator | "
            f"grep -B2 'failed=[1-9]'</code>",
            severity="HIGH",
        )
        _last_cdc_fail_alert_ts = now_s
    elif delta_acked > 0:
        log.info("[cdc.fail] healthy: acked=%d failed=0 over 5m", delta_acked)


def _scan_supervisor_lines_for_max_within_60s(
    log_text: str,
) -> dict[str, int]:
    """Parse strategy container stdout for A4.T6 supervisor log lines and
    return a mapping `alias -> max within_60s seen`.

    Only lines emitted by the supervisor wrapper match — see
    Nautilus_Strategies/strategies/run.py::wrap_strategy_on_start_with_supervisor.
    Returns an empty dict if no matches found.
    """
    max_by_alias: dict[str, int] = {}
    for line in log_text.splitlines():
        match = _SUPERVISOR_LINE_RE.search(line)
        if match is None:
            continue
        alias = match.group("alias")
        try:
            m = int(match.group("m"))
        except ValueError:
            continue
        prev = max_by_alias.get(alias, 0)
        if m > prev:
            max_by_alias[alias] = m
    return max_by_alias


def check_strategy_internal_restarts(client: docker.DockerClient) -> None:
    """A4.T6 (RX-6): scan each strategy container's recent stdout for the
    supervisor wrapper's structured log line and alert when any non-zero
    within_60s counter is seen.

    NautilusTrader's TradingNode can re-invoke ``Strategy.on_start`` inside
    a single container life on recoverable framework errors. The supervisor
    wrapper in ``strategies/run.py`` makes those re-entries visible: each
    call emits ``[supervisor] strategy=<alias> on_start_attempt=<n>
    within_60s=<m>`` to stdout, and the wrapper itself ``os._exit(2)``s
    after the 3rd attempt in a 60s window. This check runs BEFORE the
    self-exit so an operator can investigate the strategy code while the
    container is still alive at attempt #1 or #2.

    Cadence: every ~5 min via main loop counter. Per-strategy cooldown
    suppresses repeats inside the same window.
    """
    now_s = time.time()
    try:
        containers = client.containers.list(
            all=False, filters={"label": STRATEGY_LABEL}
        )
    except Exception as exc:
        log.warning("[supervisor.scan] label discovery failed: %s", exc)
        return

    for container in containers:
        name = container.name
        try:
            logs = container.logs(
                since=int(now_s - 300), tail=2000
            ).decode("utf-8", errors="replace")
        except Exception as exc:
            log.warning(
                "[supervisor.scan] log read failed for %s: %s", name, exc
            )
            continue

        max_by_alias = _scan_supervisor_lines_for_max_within_60s(logs)
        for alias, max_m in max_by_alias.items():
            if max_m < 1:
                continue
            last_alert = _internal_restart_last_alert.get(alias, 0.0)
            if now_s - last_alert < _INTERNAL_RESTART_COOLDOWN_SECS:
                continue
            severity = "CRITICAL" if max_m >= 3 else "HIGH"
            send_telegram(
                f"<b>RX-6 internal restart storm — strategy={alias}</b>\n"
                f"container: <b>{name}</b>\n"
                f"on_start re-entries in 60s window: <b>{max_m}</b> "
                f"(threshold: 1 alert, 3 self-exit)\n"
                f"This is a hidden retry storm inside NautilusTrader's "
                f"TradingNode — docker RestartCount stays at 0 while the "
                f"strategy code repeatedly fails its boot path.\n"
                f"Investigate now: <code>docker logs --since 5m {name} | "
                f"grep '\\[supervisor\\]'</code>",
                severity=severity,
            )
            _internal_restart_last_alert[alias] = now_s
            log.info(
                "[supervisor.scan] alerted: alias=%s container=%s within_60s=%d",
                alias,
                name,
                max_m,
            )


def check_redis_disk_growth() -> None:
    """Alert when Redis dataset memory crosses warn/crit thresholds.

    NT-core's RedisMessageBusDatabase autotrim retains 60 min of stream
    history. Under steady-state at ~10 events/sec aggregate, dataset size
    is well under 100 MiB. Growth above that signals one of:
      - autotrim disabled or misconfigured
      - translator stopped consuming (XADD without XACK accumulates
        pending entries indefinitely)
      - AOF rewrite stuck mid-rewrite (transient bloat)
      - new high-volume publisher added without retention tuning

    Defaults: 512 MiB WARN, 1 GiB CRIT. Cooldown stops repeated alerts.
    Tracks WARN→CRIT severity transitions so an escalation re-alerts even
    inside the cooldown.
    """
    global _last_redis_mem_alert_ts, _last_redis_mem_severity
    now_s = time.time()
    try:
        r = _get_redis()
        info = r.info(section="memory")
    except Exception as exc:
        log.warning("[redis.mem] info failed: %s", exc)
        return

    used = int(info.get("used_memory_dataset") or info.get("used_memory") or 0)
    severity: str | None = None
    if used >= _REDIS_MEM_CRIT_BYTES:
        severity = "CRIT"
    elif used >= _REDIS_MEM_WARN_BYTES:
        severity = "WARN"

    if severity is None:
        # Healthy. Reset transition tracking so the next breach is fresh.
        _last_redis_mem_severity = None
        log.info("[redis.mem] %d bytes (%.1f MiB) — within bounds",
                 used, used / (1024 * 1024))
        return

    is_escalation = (severity == "CRIT" and _last_redis_mem_severity == "WARN")
    if (now_s - _last_redis_mem_alert_ts < _REDIS_MEM_COOLDOWN_SECS
            and not is_escalation):
        return

    threshold = _REDIS_MEM_CRIT_BYTES if severity == "CRIT" else _REDIS_MEM_WARN_BYTES
    send_telegram(
        f"<b>Redis dataset memory {severity}</b>\n"
        f"used_memory_dataset: <b>{used / (1024 * 1024):.1f} MiB</b>\n"
        f"threshold: {threshold / (1024 * 1024):.0f} MiB\n"
        f"Investigate:\n"
        f"<code>docker exec nt-v3-redis redis-cli INFO memory</code>\n"
        f"<code>docker exec nt-v3-redis redis-cli XINFO STREAM "
        f"trader-NS4DCA-CTL-BINANCE-NT:nautilus_msgbus FULL | head -30</code>\n"
        f"Likely cause: translator-lag (XADD without XACK), autotrim "
        f"disabled, or new high-volume publisher.",
        severity="HIGH" if severity == "CRIT" else "WARN",
    )
    _last_redis_mem_alert_ts = now_s
    _last_redis_mem_severity = severity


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

    # Counter cadences (each tick = CHECK_INTERVAL seconds, default 30s).
    FRESHNESS_EVERY = 20    # 10 min
    CDC_LAG_EVERY = 10      # 5 min
    CDC_FAIL_EVERY = 10     # 5 min
    REDIS_MEM_EVERY = 10    # 5 min
    INTERNAL_RESTART_EVERY = 10  # 5 min (A4.T6 RX-6 supervisor scan)
    STABLECOIN_EVERY = 2880  # 24h (function has its own cooldown)

    freshness_counter = 0
    # Boot-immediate: first iteration runs the 5-min checks so deployment
    # issues surface ~30s after boot instead of after the full cadence.
    # We toggle this flag off after the first loop iteration; after that
    # the regular counters take over.
    boot_immediate = True
    cdc_lag_counter = 0
    stablecoin_counter = 0
    cdc_fail_counter = 0
    redis_mem_counter = 0
    internal_restart_counter = 0

    while True:
        check_containers(client)

        freshness_counter += 1
        if freshness_counter >= FRESHNESS_EVERY:
            check_data_freshness(client)
            freshness_counter = 0

        cdc_lag_counter += 1
        if boot_immediate or cdc_lag_counter >= CDC_LAG_EVERY:
            check_translator_lag()
            cdc_lag_counter = 0

        cdc_fail_counter += 1
        if boot_immediate or cdc_fail_counter >= CDC_FAIL_EVERY:
            # Reads the translator's recent stdout for non-zero failed= counts.
            check_translator_handler_failures(client)
            cdc_fail_counter = 0

        redis_mem_counter += 1
        if boot_immediate or redis_mem_counter >= REDIS_MEM_EVERY:
            check_redis_disk_growth()
            redis_mem_counter = 0

        # A4.T6 (RX-6): scan strategy stdout for supervisor-wrapper lines
        # signalling hidden on_start re-entries inside a single container
        # life. Pairs with strategies/run.py supervisor wrapper.
        internal_restart_counter += 1
        if boot_immediate or internal_restart_counter >= INTERNAL_RESTART_EVERY:
            check_strategy_internal_restarts(client)
            internal_restart_counter = 0

        # Stablecoin canary — daily. The function's internal cooldown handles
        # the actual day-cadence; this counter avoids re-running the PG query
        # more than once per day. We do NOT include this in the boot-immediate
        # set because it hits PG, and a manual rerun is cheap if needed.
        stablecoin_counter += 1
        if stablecoin_counter >= STABLECOIN_EVERY:
            check_stablecoin_canary()
            stablecoin_counter = 0

        boot_immediate = False

        try:
            _HEARTBEAT_FILE.write_text(str(time.time()))
        except Exception as exc:
            log.warning("Heartbeat file write failed: %s", exc)

        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
