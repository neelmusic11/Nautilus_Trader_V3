"""Allowlisted NUI manual recovery operations.

This module intentionally does not provide a generic shell or Docker exec
surface. Browser input selects a fixed action id and, for strategy actions, an
optional container name that is revalidated against Docker labels server-side.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Any
from urllib.parse import quote
import json
import ipaddress
import os
import re
import threading
import time
import uuid

from fastapi import HTTPException


STARTUP_SLOT_KEY = "fleet:startup:slot"
RECOVERY_LEASE_KEY = "nui:recovery:mutating_lease"
RECOVERY_LEASE_TTL_S = 1800

MAX_OPS = 100
MAX_LOG_LINES = 200
TERMINAL_OP_TTL_S = 86400

_CONTAINER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")

PLATFORM_CONTAINERS = {
    "nt-v3-postgres",
    "nt-v3-manager",
    "nt-v3-health-monitor",
    "nt-v3-binance-data-updater",
    "nt-v3-docker-socket-proxy",
    "nt-v3-redis",
    "nt-v3-backup-scheduler",
    "nt-v3-telegram-relay",
    "nt-v3-backup-socket-proxy",
    "nt-v3-instrument-provider",
}

_SENSITIVE_LOG_KEYS = {
    "Env",
    "Mounts",
    "HostConfig",
    "NetworkSettings",
    "Networks",
    "IPAddress",
    "Config",
}


@dataclass(frozen=True)
class RecoveryAction:
    id: str
    label: str
    severity: str
    mutates: bool
    requires_container: bool = False
    description: str = ""


ACTIONS: dict[str, RecoveryAction] = {
    "pg_freshness": RecoveryAction(
        "pg_freshness",
        "PG freshness",
        "low",
        False,
        description="Check PG marketdata freshness for candles and funding.",
    ),
    "redis_startup_slot_status": RecoveryAction(
        "redis_startup_slot_status",
        "Check Redis startup slot",
        "low",
        False,
        description="Inspect fleet startup throttle slot without returning raw value.",
    ),
    "redis_startup_slot_clear": RecoveryAction(
        "redis_startup_slot_clear",
        "Clear stale Redis startup slot",
        "med",
        True,
        description="Delete fleet startup throttle slot only when it is stale.",
    ),
    "data_updater_startup_catchup": RecoveryAction(
        "data_updater_startup_catchup",
        "Restart updater: startup catch-up",
        "med",
        True,
        description="Restart the updater to trigger startup catch-up for 6h, 1d, and funding.",
    ),
    "strategy_clean_restart": RecoveryAction(
        "strategy_clean_restart",
        "Clean restart strategy",
        "high",
        True,
        requires_container=True,
        description="Clear stale startup slot, restart one strategy, and wait for health.",
    ),
    "strategy_direct_restart": RecoveryAction(
        "strategy_direct_restart",
        "Direct restart strategy",
        "high",
        True,
        requires_container=True,
        description="Restart one validated strategy container and wait for health.",
    ),
    "fleet_quiet_restart": RecoveryAction(
        "fleet_quiet_restart",
        "Quiet fleet restart",
        "high",
        True,
        description="Restart validated strategy containers sequentially.",
    ),
    "fleet_restart_reconcile": RecoveryAction(
        "fleet_restart_reconcile",
        "Restart + reconcile all",
        "high",
        True,
        description="Quiet fleet restart, then enqueue reconciliation for every strategy.",
    ),
}


class RecoveryBusy(RuntimeError):
    def __init__(self, current_op_id: str | None):
        super().__init__("recovery operation already running")
        self.current_op_id = current_op_id


@dataclass
class RecoveryOperation:
    op_id: str
    action_id: str
    actor: str
    mutates: bool
    status: str = "queued"
    created_ts: float = field(default_factory=time.time)
    updated_ts: float = field(default_factory=time.time)
    finished_ts: float | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    logs: deque = field(default_factory=lambda: deque(maxlen=MAX_LOG_LINES))

    def add_log(self, entry: Any) -> None:
        self.logs.append(_sanitize_log_entry(entry))
        self.updated_ts = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "op_id": self.op_id,
            "action_id": self.action_id,
            "status": self.status,
            "mutates": self.mutates,
            "created_ts": self.created_ts,
            "updated_ts": self.updated_ts,
            "finished_ts": self.finished_ts,
            "result": self.result or {},
            "error": self.error,
            "logs": list(self.logs),
        }


_ops: dict[str, RecoveryOperation] = {}
_ops_lock = threading.Lock()


def _sanitize_log_entry(entry: Any) -> dict[str, Any]:
    if isinstance(entry, str):
        return {"ts": time.time(), "message": entry[:1000]}
    if not isinstance(entry, dict):
        return {"ts": time.time(), "message": str(entry)[:1000]}
    out: dict[str, Any] = {"ts": time.time()}
    for key, value in entry.items():
        if key in _SENSITIVE_LOG_KEYS:
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            out[key] = value if not isinstance(value, str) else value[:1000]
        elif key in {"message", "status", "container", "action", "http_status"}:
            out[key] = str(value)[:1000]
    return out


def _cleanup_ops() -> None:
    now = time.time()
    with _ops_lock:
        expired = [
            op_id
            for op_id, op in _ops.items()
            if op.finished_ts is not None and now - op.finished_ts > TERMINAL_OP_TTL_S
        ]
        for op_id in expired:
            _ops.pop(op_id, None)
        if len(_ops) > MAX_OPS:
            for op_id, _op in sorted(_ops.items(), key=lambda item: item[1].created_ts)[: len(_ops) - MAX_OPS]:
                _ops.pop(op_id, None)


def require_recovery_admin(payload: dict) -> None:
    allowed = {
        s.strip()
        for s in os.environ.get("NUI_RECOVERY_ADMINS", "admin").split(",")
        if s.strip()
    }
    if payload.get("sub") not in allowed:
        raise HTTPException(status_code=403, detail="Recovery admin permission required")


def list_actions() -> list[dict[str, Any]]:
    return [
        {
            "id": a.id,
            "label": a.label,
            "severity": a.severity,
            "mutates": a.mutates,
            "requires_container": a.requires_container,
            "description": a.description,
        }
        for a in ACTIONS.values()
    ]


def _redis_db0():
    from nui.manager import manager as _mgr

    if not _mgr._REDIS_AVAILABLE:
        raise RuntimeError("redis client library unavailable")
    return _mgr._redis_lib.Redis(
        host=os.environ.get("REDIS_HOST", "nt-v3-redis"),
        port=int(os.environ.get("REDIS_PORT", 6379)),
        db=0,
        socket_connect_timeout=2,
        socket_timeout=2,
        decode_responses=True,
    )


def startup_slot_status() -> dict[str, Any]:
    r = _redis_db0()
    exists = bool(r.exists(STARTUP_SLOT_KEY))
    ttl = int(r.ttl(STARTUP_SLOT_KEY)) if exists else -2
    stale = exists and ttl <= 0
    return {"key": STARTUP_SLOT_KEY, "exists": exists, "ttl": ttl, "stale": stale}


def clear_stale_startup_slot() -> dict[str, Any]:
    status = startup_slot_status()
    if not status["exists"] or not status["stale"]:
        return {**status, "deleted": 0}
    deleted = int(_redis_db0().delete(STARTUP_SLOT_KEY))
    return {**status, "deleted": deleted}


def acquire_mutating_lease(op_id: str) -> None:
    r = _redis_db0()
    acquired = bool(r.set(RECOVERY_LEASE_KEY, op_id, nx=True, ex=RECOVERY_LEASE_TTL_S))
    if not acquired:
        current = r.get(RECOVERY_LEASE_KEY)
        raise RecoveryBusy(str(current) if current else None)


def renew_mutating_lease(op_id: str) -> None:
    r = _redis_db0()
    if r.get(RECOVERY_LEASE_KEY) == op_id:
        r.expire(RECOVERY_LEASE_KEY, RECOVERY_LEASE_TTL_S)


def release_mutating_lease(op_id: str) -> None:
    try:
        r = _redis_db0()
        if r.get(RECOVERY_LEASE_KEY) == op_id:
            r.delete(RECOVERY_LEASE_KEY)
    except Exception:
        pass


def _decode_docker_body(body: bytes | str | None) -> str:
    if body is None:
        return ""
    if isinstance(body, bytes):
        return body.decode("utf-8", errors="replace")
    return str(body)


def _docker_json(method: str, path: str, timeout: int = 10) -> Any:
    from nui.manager import manager as _mgr

    code, body = _mgr._docker_request(method, path, timeout=timeout)
    if code < 200 or code >= 300:
        raise RuntimeError(f"docker proxy returned HTTP {code}")
    text = _decode_docker_body(body)
    return json.loads(text or "null")


def _container_path(name: str, suffix: str) -> str:
    return "/containers/" + quote(name, safe="") + suffix


def _container_name(container: dict[str, Any]) -> str:
    names = container.get("Names") or []
    if not names:
        return ""
    return str(names[0]).lstrip("/")


def discover_strategy_containers() -> list[str]:
    from nui.manager import manager as _mgr

    code, body = _mgr._docker_request("GET", "/containers/json?all=1", timeout=10)
    if code != 200:
        raise RuntimeError(f"docker proxy returned HTTP {code}")
    arr = json.loads(_decode_docker_body(body) or "[]")
    names: list[str] = []
    for container in arr:
        labels = container.get("Labels") or {}
        name = _container_name(container)
        if labels.get("nautilus.monitor") != "true":
            continue
        if not name.startswith("nt-v3-"):
            continue
        if name in PLATFORM_CONTAINERS:
            continue
        if not _CONTAINER_RE.fullmatch(name):
            continue
        names.append(name)
    return sorted(set(names))


def validate_strategy_container(name: str) -> str:
    if not _CONTAINER_RE.fullmatch(str(name or "")):
        raise ValueError("invalid container name")
    if name not in discover_strategy_containers():
        raise ValueError(f"{name} is not a strategy container")
    return name


def list_targets() -> list[dict[str, Any]]:
    targets = []
    for name in discover_strategy_containers():
        row = {"name": name}
        try:
            state = inspect_container(name).get("State") or {}
            row["state"] = "running" if state.get("Running") else "stopped"
            row["health"] = (state.get("Health") or {}).get("Status") or "missing_healthcheck"
        except Exception as exc:
            row["state"] = "unknown"
            row["health"] = "unknown"
            row["detail"] = str(exc)[:200]
        targets.append(row)
    return targets


def inspect_container(name: str) -> dict[str, Any]:
    return _docker_json("GET", _container_path(name, "/json"), timeout=10)


def _postgres_client_addr(inspected: dict[str, Any]) -> str:
    networks = ((inspected.get("NetworkSettings") or {}).get("Networks") or {})
    network = networks.get("nt-v3-nautilus-net")
    raw = str(network.get("IPAddress") or "").strip() if isinstance(network, dict) else ""
    try:
        return str(ipaddress.ip_address(raw)) if raw else ""
    except ValueError:
        return ""


def _create_pending_restart_event(
    strategy_id: str,
    container_id: str,
    expected_client_addr: str,
) -> str:
    """Commit PENDING evidence before any operator Docker actuation."""
    from nui.manager import manager as _mgr

    event_id = str(uuid.uuid4())
    correlation_id = str(uuid.uuid4())
    with _mgr.get_db() as db:
        db.execute(
            """
            INSERT INTO strategy_restart_drawdown_events (
                id, strategy_id, container_id, expected_client_addr,
                restart_source, correlation_id, expires_at, state
            ) VALUES (?, ?, ?, ?::inet, 'operator', ?,
                      statement_timestamp() + (15 * INTERVAL '1 minute'), 'PENDING')
            RETURNING id
            """,
            (event_id, strategy_id, container_id, expected_client_addr, correlation_id),
        )
    return event_id


def _terminal_restart_block_reason(db: Any, strategy_id: str, action: str, *, lock: bool) -> str:
    strategy_sql = (
        "SELECT id FROM strategies WHERE id=? FOR UPDATE"
        if lock else "SELECT id FROM strategies WHERE id=?"
    )
    latch_sql = (
        "SELECT state, version FROM strategy_terminal_kill_latch WHERE strategy_id=? FOR UPDATE"
        if lock else "SELECT state, version FROM strategy_terminal_kill_latch WHERE strategy_id=?"
    )
    if db.execute(strategy_sql, (strategy_id,)).fetchone() is None:
        return f"strategy lookup failed; {action} blocked"
    latch = db.execute(latch_sql, (strategy_id,)).fetchone()
    if latch is None:
        return ""
    state = str(latch["state"] if hasattr(latch, "keys") else latch[0]).strip()
    version = latch["version"] if hasattr(latch, "keys") else latch[1]
    if state != "NOT_KILLED" or not isinstance(version, int) or isinstance(version, bool) or version <= 0:
        return f"terminal KILLED/UNKNOWN state; {action} blocked"
    return ""


def _container_action_guarded(name: str, action: str, timeout: int = 30) -> dict[str, Any]:
    """Act on one exact container, blocking strategy latch bypasses.

    Operator recovery is allowed for non-strategy infrastructure containers,
    but a label-backed strategy is authorized only inside a transaction which
    locks the same parent row used by the terminal-kill writer.  Docker is
    addressed by the inspected immutable ID, never the mutable request name.
    """
    from nui.manager import manager as _mgr

    if action not in {"restart", "start"} or not _CONTAINER_RE.fullmatch(str(name or "")):
        raise ValueError("invalid container name")
    inspected = inspect_container(name)
    actual_name = str(inspected.get("Name") or "").lstrip("/")
    container_id = str(inspected.get("Id") or "").strip()
    labels = (inspected.get("Config") or {}).get("Labels") or {}
    strategy_id = str(labels.get("nautilus.strategy_id") or "").strip()
    if actual_name != name or not container_id:
        raise RuntimeError(f"container mapping changed; {action} blocked")
    if strategy_id:
        try:
            with _mgr.get_db() as db:
                precheck_reason = _terminal_restart_block_reason(db, strategy_id, action, lock=False)
        except Exception as exc:
            raise RuntimeError(f"terminal state unavailable; {action} blocked") from exc
        if precheck_reason:
            raise RuntimeError(precheck_reason)
    expected_client_addr = _postgres_client_addr(inspected) if strategy_id else ""
    if strategy_id and not expected_client_addr:
        raise RuntimeError(f"exact PostgreSQL network address unavailable; {action} blocked")

    def _post() -> tuple[int, bytes]:
        suffix = f"/{action}" if action == "start" else f"/restart?t={timeout}"
        return _mgr._docker_request(
            "POST", _container_path(container_id, suffix), timeout=45,
        )

    event_id = ""
    baseline_state = ""
    docker_error = ""
    if strategy_id:
        event_id = _create_pending_restart_event(strategy_id, container_id, expected_client_addr)
        # Keep this transaction open through the POST. A concurrent terminal
        # kill writer locks the same strategies row before updating its latch.
        try:
            with _mgr.get_db() as db:
                blocked_reason = _terminal_restart_block_reason(db, strategy_id, action, lock=True)
                # Re-inspect the immutable target while the parent/latch lock is
                # held.  Both the strategy label and the exact PostgreSQL source
                # address must still match the durable event.
                if not blocked_reason:
                    current = inspect_container(container_id)
                    current_labels = (current.get("Config") or {}).get("Labels") or {}
                    if str(current.get("Id") or "").strip() != container_id:
                        blocked_reason = f"container mapping changed; {action} blocked"
                    elif str(current_labels.get("nautilus.strategy_id") or "").strip() != strategy_id:
                        blocked_reason = f"container strategy mapping changed; {action} blocked"
                    elif _postgres_client_addr(current) != expected_client_addr:
                        blocked_reason = f"container PostgreSQL network mapping changed; {action} blocked"
                if blocked_reason:
                    code, body = 0, b""
                    docker_error = blocked_reason
                else:
                    try:
                        code, body = _post()
                    except Exception as exc:
                        code, body = 0, b""
                        docker_error = str(exc)[:1000]
                if code in (204, 304):
                    updated = db.execute(
                        """
                        UPDATE strategy_restart_drawdown_events
                           SET state = 'ACTUATED',
                               restart_succeeded_at = statement_timestamp(),
                               failure_reason = NULL,
                               version = version + 1
                         WHERE id = ? AND state = 'PENDING'
                        RETURNING id
                        """,
                        (event_id,),
                    ).fetchone()
                    if updated is None:
                        raise RuntimeError("restart event transition to ACTUATED was refused")
                    baseline_state = "ACTUATED"
                else:
                    reason = docker_error or f"docker {action} failed HTTP {code}"
                    updated = db.execute(
                        """
                        UPDATE strategy_restart_drawdown_events
                           SET state = 'FAILED', failure_reason = ?, version = version + 1
                         WHERE id = ? AND state = 'PENDING'
                        RETURNING id
                        """,
                        (reason[:1000], event_id),
                    ).fetchone()
                    if updated is None:
                        raise RuntimeError("restart event transition to FAILED was refused")
                    baseline_state = "FAILED"
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"terminal state unavailable; {action} blocked") from exc
    else:
        # A container without the strategy label is infrastructure and has no
        # per-strategy latch. It remains operator-restartable by exact ID.
        code, body = _post()
    if code not in (204, 304):
        # Inspect after ambiguous errors so an operator does not retry blindly.
        state = {}
        try:
            state = inspect_container(name).get("State") or {}
        except Exception:
            pass
        detail = docker_error or f"docker {action} failed HTTP {code}"
        raise RuntimeError(f"{detail}; state={state.get('Status') or 'unknown'}")
    result = {"container": name, "http_status": code}
    if event_id:
        result.update({"restart_event_id": event_id, "baseline_state": baseline_state})
    return result


def restart_container_guarded(name: str, timeout: int = 30) -> dict[str, Any]:
    """Restart one exact container, blocking strategy latches fail-closed."""
    return _container_action_guarded(name, "restart", timeout)


def docker_restart(name: str) -> dict[str, Any]:
    """Backward-compatible name; all callers now receive guarded semantics."""
    return restart_container_guarded(name)


def docker_start(name: str) -> dict[str, Any]:
    """Backward-compatible exact, terminal-latch-guarded start."""
    return _container_action_guarded(name, "start")


def wait_container_healthy(name: str, timeout_s: int = 900) -> dict[str, Any]:
    deadline = time.time() + max(0, timeout_s)
    while True:
        state = (inspect_container(name).get("State") or {})
        if state.get("Running") is False:
            return {"container": name, "status": "exited"}
        health = state.get("Health")
        if not health:
            return {"container": name, "status": "missing_healthcheck"}
        status = str(health.get("Status") or "unknown")
        if status == "healthy":
            return {"container": name, "status": "healthy"}
        if status == "unhealthy":
            return {"container": name, "status": "unhealthy"}
        if time.time() >= deadline:
            if status == "starting":
                return {"container": name, "status": "starting_timeout"}
            return {"container": name, "status": status}
        time.sleep(5)


def pg_freshness() -> dict[str, Any]:
    from nui.manager import manager as _mgr

    pg = _mgr._pg_marketdata_conn or _mgr._pg_conn
    if pg is None:
        return {"configured": False, "checks": []}
    checks: list[dict[str, Any]] = []
    with pg.connection() as conn:
        with conn.cursor() as cur:
            candle_checks = [
                ("candles_5m", "5m", "SELECT COUNT(*), MAX(ts) FROM candles_5m WHERE venue=%s", ("BINANCE",)),
                ("candles", "1h", "SELECT COUNT(*), MAX(ts) FROM candles WHERE venue=%s AND timeframe=%s", ("BINANCE", "1h")),
                ("candles", "6h", "SELECT COUNT(*), MAX(ts) FROM candles WHERE venue=%s AND timeframe=%s", ("BINANCE", "6h")),
                ("candles", "1d", "SELECT COUNT(*), MAX(ts) FROM candles WHERE venue=%s AND timeframe=%s", ("BINANCE", "1d")),
            ]
            for table, timeframe, sql, params in candle_checks:
                try:
                    cur.execute(sql, params)
                    count, max_ts = cur.fetchone()
                    checks.append({"table": table, "timeframe": timeframe, "count": int(count or 0), "max_ts": str(max_ts) if max_ts else None})
                except Exception as exc:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    checks.append({"table": table, "timeframe": timeframe, "error": str(exc)[:200]})
            try:
                cur.execute("SELECT COUNT(*), MAX(ts) FROM funding_rates WHERE venue=%s", ("BINANCE",))
                count, max_ts = cur.fetchone()
                checks.append({"table": "funding_rates", "count": int(count or 0), "max_ts": str(max_ts) if max_ts else None})
            except Exception as exc:
                try:
                    conn.rollback()
                except Exception:
                    pass
                checks.append({"table": "funding_rates", "error": str(exc)[:200]})
    return {"configured": True, "checks": checks}


def _payload_container(payload: dict[str, Any] | None) -> str:
    payload = validate_payload(payload)
    container = payload.get("container")
    if not container:
        raise ValueError("container is required")
    return validate_strategy_container(container)


def validate_payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    unknown = set(payload) - {"container"}
    if unknown:
        raise ValueError("unknown recovery payload field")
    return dict(payload)


def run_strategy_clean_restart(name: str, log: Callable[[Any], None] | None = None) -> dict[str, Any]:
    log = log or (lambda _entry: None)
    name = validate_strategy_container(name)
    slot = clear_stale_startup_slot()
    log({"message": "startup slot checked", "deleted": slot.get("deleted"), "stale": slot.get("stale")})
    restart = docker_restart(name)
    log({"message": "container restart requested", "container": name, "http_status": restart.get("http_status")})
    health = wait_container_healthy(name)
    log({"message": "container health resolved", "container": name, "status": health.get("status")})
    return {"container": name, "slot": slot, "restart": restart, "health": health}


def run_strategy_direct_restart(name: str, log: Callable[[Any], None] | None = None) -> dict[str, Any]:
    log = log or (lambda _entry: None)
    name = validate_strategy_container(name)
    restart = docker_restart(name)
    log({"message": "container restart requested", "container": name, "http_status": restart.get("http_status")})
    health = wait_container_healthy(name)
    log({"message": "container health resolved", "container": name, "status": health.get("status")})
    return {"container": name, "restart": restart, "health": health}


def run_fleet_quiet_restart(reconcile: bool = False, log: Callable[[Any], None] | None = None) -> dict[str, Any]:
    log = log or (lambda _entry: None)
    targets = discover_strategy_containers()
    results = []
    failures = []
    for name in targets:
        try:
            results.append(run_strategy_clean_restart(name, log=log))
        except Exception as exc:
            failures.append({"container": name, "error": str(exc)[:300]})
            log({"message": "strategy restart failed", "container": name, "status": "failed"})
    reconcile_errors = []
    if reconcile:
        from nui.manager import manager as _mgr

        with _mgr.get_db() as db:
            rows = db.execute("SELECT id FROM strategies").fetchall()
        for row in rows:
            sid = row["id"]
            try:
                _mgr._queue_command(sid, "reconcile_now", {})
                log({"message": "reconcile queued", "strategy": sid})
            except Exception as exc:
                reconcile_errors.append({"strategy": sid, "error": str(exc)[:300]})
    status = "completed" if not failures and not reconcile_errors else "partial_failed"
    return {"status": status, "targets": targets, "results": results, "failures": failures, "reconcile_errors": reconcile_errors}


def restart_updater_startup_catchup(log: Callable[[Any], None] | None = None) -> dict[str, Any]:
    log = log or (lambda _entry: None)
    name = "nt-v3-binance-data-updater"
    restart = docker_restart(name)
    log({"message": "updater restart requested", "container": name, "http_status": restart.get("http_status")})
    health = wait_container_healthy(name, timeout_s=900)
    freshness = pg_freshness()
    return {"container": name, "restart": restart, "health": health, "pg_freshness": freshness}


def run_action(action_id: str, payload: dict[str, Any] | None, log: Callable[[Any], None]) -> dict[str, Any]:
    validate_payload(payload)
    if action_id == "pg_freshness":
        return pg_freshness()
    if action_id == "redis_startup_slot_status":
        return startup_slot_status()
    if action_id == "redis_startup_slot_clear":
        return clear_stale_startup_slot()
    if action_id == "data_updater_startup_catchup":
        return restart_updater_startup_catchup(log=log)
    if action_id == "strategy_clean_restart":
        return run_strategy_clean_restart(_payload_container(payload), log=log)
    if action_id == "strategy_direct_restart":
        return run_strategy_direct_restart(_payload_container(payload), log=log)
    if action_id == "fleet_quiet_restart":
        return run_fleet_quiet_restart(reconcile=False, log=log)
    if action_id == "fleet_restart_reconcile":
        return run_fleet_quiet_restart(reconcile=True, log=log)
    raise ValueError("unknown recovery action")


def start_operation(action_id: str, payload: dict[str, Any] | None, actor: str) -> dict[str, Any]:
    _cleanup_ops()
    action = ACTIONS.get(action_id)
    if action is None:
        raise ValueError("unknown recovery action")
    payload = validate_payload(payload)
    if action.requires_container:
        _payload_container(payload)
    op_id = str(uuid.uuid4())
    if action.mutates:
        acquire_mutating_lease(op_id)
    op = RecoveryOperation(op_id=op_id, action_id=action_id, actor=actor, mutates=action.mutates)
    with _ops_lock:
        _ops[op_id] = op

    def _worker() -> None:
        stop_renew = threading.Event()
        if action.mutates:
            def _renew_loop() -> None:
                while not stop_renew.wait(60):
                    try:
                        renew_mutating_lease(op_id)
                    except Exception as exc:
                        op.add_log({"message": "lease renewal failed", "status": "warn", "error": str(exc)[:200]})

            threading.Thread(target=_renew_loop, name=f"recovery-lease-{op_id[:8]}", daemon=True).start()
        op.status = "running"
        op.updated_ts = time.time()
        try:
            result = run_action(action_id, payload, op.add_log)
            op.result = result
            op.status = result.get("status") if result.get("status") == "partial_failed" else "completed"
        except Exception as exc:
            op.error = str(exc)
            op.status = "failed"
            op.add_log({"message": "operation failed", "status": "failed"})
        finally:
            op.finished_ts = time.time()
            op.updated_ts = op.finished_ts
            if action.mutates:
                stop_renew.set()
                release_mutating_lease(op_id)

    thread = threading.Thread(target=_worker, name=f"recovery-{action_id}", daemon=True)
    thread.start()
    return op.to_dict()


def get_operation(op_id: str) -> dict[str, Any]:
    _cleanup_ops()
    if not re.fullmatch(r"[a-f0-9-]{1,64}", op_id):
        raise KeyError("operation not found")
    with _ops_lock:
        op = _ops.get(op_id)
    if op is None:
        raise KeyError("operation not found")
    return op.to_dict()
