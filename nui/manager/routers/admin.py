"""Admin endpoints — second router in the A3.T1 (AUD-002, LD-5) carve.

27 endpoints, all under ``/api/v1/admin``:

  Diagnostics (read-only):
    GET  /health                  — aggregate subsystem health snapshot
    GET  /pool-stats              — PG pool saturation
    GET  /command_metrics         — command bus health
    GET  /upnl_stream_metrics     — uPnL flush rate, subscriber count
    GET  /container-logs          — last N log lines for a container
    GET  /session                 — current session info (TTLs, JTIs)
    GET  /nui_metadata            — full metadata table snapshot
    GET  /datafeeds               — datafeed health per strategy
    GET  /sse_clients             — connected SSE subscribers
    GET  /pg_subscribers          — PG LISTEN subscriber count
    GET  /system-stats            — CPU/mem snapshot
    GET  /db-stats                — table sizes + row counts
    GET  /containers              — list nautilus containers + status
    GET  /logs/archive            — bundle recent logs into a tar.gz
    GET  /orphans                 — list orphan-closed live_trades rows

  Mutations:
    POST /reconcile               — kick off a manual reconciliation
    POST /container/{name}/restart  — docker restart by name
    POST /container/{name}/stop     — docker stop by name
    POST /heartbeats/clear        — clear stale heartbeat alerts
    POST /manager/restart         — restart the manager container
    POST /pg/vacuum               — VACUUM ANALYZE selected tables
    POST /pg/backup               — pg_dump to /backups/
    POST /pg/migrate              — apply pending Alembic migrations
    POST /kill_switch/reset       — clear kill-switch flag for a strategy
    POST /nui_metadata/{key}      — upsert a metadata key
    POST /orphans/mark-closed     — flip rows to status=closed_orphan
    POST /orphans/purge           — DELETE rows where status=closed_orphan

Import topology (same pattern as routers/auth.py)
-------------------------------------------------

Module load only imports stdlib + fastapi + ``nui.manager.auth`` (which
has no manager.py dependency).  Everything else from ``nui.manager.manager``
(``_pg_conn``, ``_redis_revoke``, ``_sse_queues``, ``_sse_metrics``,
``_event_loop``, helpers) is accessed via late module-attribute lookup
``_mgr.X`` inside handler bodies — picks up lifespan-assigned values at
request time.

``_require_authed`` for the ``Depends`` chain uses ``_require_authed_local``
wrapper (same as auth.py) — has the proper ``Depends(security)`` +
``Cookie`` signature for FastAPI introspection and delegates to the
manager-side impl at request time.

manager.py imports this module via ``app.include_router(_admin_router)``
AT THE BOTTOM of its body so all manager symbols are defined before
this module loads.
"""
from __future__ import annotations

import io
import os
import re
import json
import time
from datetime import datetime, timezone  # T-P2-05: timestamptz (metadata.updated_at)
import struct
import tarfile
import subprocess
import shutil
import tempfile
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional, Annotated
from urllib.parse import urlparse, unquote

import psycopg2
import psycopg2.extras

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response, Path as FPath
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials

from nui.manager._http_errors import http_error, error_payload, sanitized

from nui.manager.auth import (
    security,
    _SESSION_COOKIE,
    _ACCESS_TOKEN_TTL,
    _REFRESH_TOKEN_TTL,
    require_csrf_token,
)

# Direct imports from sibling extracted modules (no circular dep on manager.py).
from nui.manager.pg_endpoints import _probe_sqlite, _probe_pg
from nui.manager.upnl_stream import (
    _UPNL_STREAM_ENABLED,
    _UPNL_FLUSH_HZ,
    _UPNL_PG_CHANNEL,
    _upnl_buffer,
    _upnl_buffer_lock,
    _upnl_metrics,
    _probe_pg_upnl,
    _probe_event_stream,
)
from nui.manager.commands import (
    _query_command_status_breakdown,
    _reaper_metrics_lock,
    _reaper_metrics,
)
from nui.manager.build_info import collect_build_info
from nui.manager import recovery_ops

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def _probe_accounting(pg_pool) -> dict:
    """Report fresh named accounting evidence without reading the event bus."""
    from nui.sdk.settings import get_settings

    mode = get_settings().accounting_mode
    if mode == "off":
        return {"ok": True, "configured": False, "mode": mode, "state": "OFF"}
    if pg_pool is None:
        return {"ok": False, "configured": True, "mode": mode, "state": "UNKNOWN"}
    try:
        with pg_pool.connection() as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT pool.id::text AS pool_id,
                           epoch.id::text AS epoch_id,
                           pool.eligibility_state,
                           epoch.state AS epoch_state,
                           snapshot.fetched_at AS snapshot_fetched_at,
                           watermark.cursor_event_time AS income_covered_through
                      FROM public.accounting_pools AS pool
                      LEFT JOIN LATERAL (
                          SELECT candidate.id, candidate.state
                            FROM public.accounting_epochs AS candidate
                           WHERE candidate.pool_id=pool.id
                             AND candidate.state <> 'CLOSED'
                           ORDER BY candidate.created_at DESC
                           LIMIT 1
                      ) AS epoch ON TRUE
                      LEFT JOIN LATERAL (
                          SELECT evidence.fetched_at
                            FROM public.venue_account_snapshots AS evidence
                           WHERE evidence.pool_id=pool.id
                             AND evidence.epoch_id=epoch.id
                           ORDER BY evidence.fetched_at DESC, evidence.id DESC
                           LIMIT 1
                      ) AS snapshot ON TRUE
                      LEFT JOIN public.accounting_ingestion_watermarks AS watermark
                        ON watermark.pool_id=pool.id
                       AND watermark.source_endpoint='binance_fapi_v1_income'
                     WHERE pool.pool_kind='FUTURES' AND pool.asset='USDT'
                     ORDER BY pool.updated_at DESC
                     LIMIT 1
                    """
                )
                row = cur.fetchone()
        if not row:
            return {"ok": False, "configured": True, "mode": mode, "state": "UNKNOWN"}
        snapshot_at = row.get("snapshot_fetched_at")
        covered_through = row.get("income_covered_through")
        if snapshot_at is None or covered_through is None:
            return {
                "ok": False,
                "configured": True,
                "mode": mode,
                "state": "UNKNOWN",
                "pool_id": row.get("pool_id"),
                "epoch_id": row.get("epoch_id"),
            }
        now = time.time()
        age_s = max(
            max(0.0, now - _dt_epoch_seconds(snapshot_at)),
            max(0.0, now - _dt_epoch_seconds(covered_through)),
        )
        pool_state = str(row.get("eligibility_state") or "UNKNOWN").upper()
        epoch_state = str(row.get("epoch_state") or "UNKNOWN").upper()
        if pool_state in {"INELIGIBLE", "STALE"}:
            state, ok = pool_state, False
        elif age_s > 30.0:
            state, ok = "STALE", False
        elif pool_state == "RECONSTRUCTING" and epoch_state == "RECONSTRUCTING":
            state, ok = "RECONSTRUCTING", True
        elif pool_state == "ELIGIBLE" and epoch_state == "ACTIVE":
            state, ok = "RUNNING", True
        else:
            state, ok = "UNKNOWN", False
        return {
            "ok": ok,
            "configured": True,
            "mode": mode,
            "state": state,
            "age_s": age_s,
            "pool_id": row.get("pool_id"),
            "epoch_id": row.get("epoch_id"),
        }
    except Exception as exc:
        return {
            "ok": False,
            "configured": True,
            "mode": mode,
            "state": "UNKNOWN",
            "reason": type(exc).__name__,
        }


def _dt_epoch_seconds(value) -> float:
    """Return epoch seconds for PG timestamp values or numeric epoch fallbacks."""
    if hasattr(value, "timestamp"):
        return float(value.timestamp())
    return float(value)


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    """Late-bound wrapper around ``nui.manager.manager._require_authed``.

    Same pattern as ``routers/auth.py:_require_authed_local`` — gives
    FastAPI the introspectable ``Depends(security)`` + ``Cookie`` signature
    at handler-definition time, while deferring the real impl lookup
    (which needs lifespan-assigned ``_redis_revoke``) to request time.
    """
    from nui.manager.manager import _require_authed as _impl
    return _impl(credentials=credentials, session_token=session_token)


# ─────────────────────────────────────────────────────────────────────────────
# Batch 1 — Diagnostics (read-only): health, pool-stats, command_metrics,
# upnl_stream_metrics, container-logs
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/health")
def admin_health(_=Depends(_require_authed_local)):
    """
    Aggregate subsystem health snapshot. Consumed by:
      * UI: polls every 10s to render the degraded-mode banner
      * Telegram /status: appends a degraded marker if ok=False

    Returns ``ok=False`` when ANY configured subsystem is unhealthy.
    Subsystems marked ``configured=False`` do not count toward overall
    status — they are intentionally disabled.
    """
    from nui.manager import manager as _mgr
    subsystems = {
        "sqlite": _probe_sqlite(),
        "pg":     _probe_pg(_mgr._pg_conn),
        "pg_upnl": _probe_pg_upnl(),
        "accounting": _probe_accounting(_mgr._pg_accounting_conn),
    }
    overall_ok = all(
        s["ok"] for s in subsystems.values() if s.get("configured", True)
    )
    return {
        "ts": time.time(),
        "ok": overall_ok,
        "subsystems": subsystems,
    }


@router.get("/build_info")
def admin_build_info(_=Depends(_require_authed_local)):
    """Return image build provenance baked into this manager container."""
    return collect_build_info()


# INT-013B — PG pool diagnostics

@router.get("/pool-stats")
def admin_pool_stats(_=Depends(_require_authed_local)):
    """Pool saturation snapshot. Consumed by Health page (INT-013F panel) and
    integration tests asserting the watchdog behaves under load."""
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        return {"configured": False, "in_use": 0, "idle": 0, "max": 0, "saturation": 0.0}
    s = _mgr._pg_conn.stats()
    return {**s, "configured": True}


# NT-AUDIT-P2-001 — control-plane metrics
#
# Surfaces the health of the command bus and the SSE fanout. Used to drive
# alerts when:
#   * the reaper hasn't run in much longer than its 300s interval
#   * the oldest pending command is older than the dispatch SLA
#   * a strategy has crashed mid-execution (oldest_processing > lease)
#   * SSE subscribers are getting evicted because consumers can't keep up
#
# Counters are in-memory and reset on manager restart. Alerts should be
# expressed as rates over a window, not absolute values.

@router.get("/command_metrics")
def admin_command_metrics(_=Depends(_require_authed_local)):
    """Control-plane health snapshot.

    Fields:
      ts                          server epoch
      commands.counts             {pending, processing, done, failed}
      commands.oldest_pending_age_s     None if no pending rows
      commands.oldest_processing_age_s  None if no in-flight rows
      reaper.runs_total           successful sweeps since startup
      reaper.runs_failed          sweeps that raised
      reaper.reset_total          processing→pending rows reset cumulatively
      reaper.failed_total         processing→failed rows marked cumulatively
      reaper.last_run_ts          epoch of last sweep start (0 == never)
      reaper.last_error           repr of last sweep exception (or None)
      sse.broadcasts_total        broadcast envelopes accepted by event loop
      sse.queue_drops_total       per-subscriber put_nowait failures
      sse.subscribers_dropped_total   subscriber queues evicted (full)
      sse.subscribers_active      live subscriber count at snapshot time
    """
    from nui.manager import manager as _mgr
    cmd_breakdown = _query_command_status_breakdown()
    with _reaper_metrics_lock:
        reaper_snap = dict(_reaper_metrics)
    with _mgr._sse_lock:
        sse_snap = dict(_mgr._sse_metrics)
        sse_snap["subscribers_active"] = len(_mgr._sse_queues)
    return {
        "ts":       time.time(),
        "commands": cmd_breakdown,
        "reaper":   reaper_snap,
        "sse":      sse_snap,
    }


@router.get("/upnl_stream_metrics")
def upnl_stream_metrics(_=Depends(_require_authed_local)):
    """Live health of the C9.9 uPnL PG→SSE pipeline."""
    with _upnl_buffer_lock:
        buf_depth = len(_upnl_buffer)
        buf_keys = sorted(_upnl_buffer.keys())
    return {
        "enabled": _UPNL_STREAM_ENABLED,
        "flush_hz": _UPNL_FLUSH_HZ,
        "pg_channel": _UPNL_PG_CHANNEL,
        "buffer_depth": buf_depth,
        "buffer_strategies": buf_keys,
        "upnl_metrics": dict(_upnl_metrics),
        "event_stream_metrics": _probe_event_stream(),
    }


@router.get("/container-logs")
def get_container_logs(
    container: str,
    lines: int = 100,
    stderr: bool = True,
    _=Depends(_require_authed_local),
):
    """Fetch recent log lines from a container via docker-socket-proxy."""
    if not re.fullmatch(r"[a-zA-Z0-9_.\-]+", container):
        raise HTTPException(status_code=400, detail="invalid container name")

    docker_host = os.environ.get("DOCKER_HOST", "tcp://docker-socket-proxy:2375")
    host = docker_host.removeprefix("tcp://")
    tail = min(max(1, lines), 500)
    url = (
        f"http://{host}/containers/{container}/logs"
        f"?stdout=1&stderr={'1' if stderr else '0'}&tail={tail}&timestamps=1"
    )

    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise HTTPException(status_code=404, detail=f"container '{container}' not found")
        raise http_error(502, f"docker proxy error (upstream HTTP {exc.code})", exc)
    except Exception as exc:
        raise http_error(502, "docker proxy unreachable", exc)

    # Docker multiplexed stream: 8-byte header per frame.
    # Byte 0: stream type (1=stdout, 2=stderr); bytes 4-7: frame payload size (big-endian uint32).
    log_lines: list[dict] = []
    offset = 0
    while offset + 8 <= len(raw):
        stream_type = raw[offset]
        frame_size = struct.unpack_from(">I", raw, offset + 4)[0]
        offset += 8
        if offset + frame_size > len(raw):
            break
        frame = raw[offset: offset + frame_size].decode("utf-8", errors="replace").rstrip("\n")
        offset += frame_size
        if frame:
            log_lines.append({
                "stream": "stderr" if stream_type == 2 else "stdout",
                "line": frame,
            })

    return {"container": container, "lines": log_lines, "count": len(log_lines)}


# ─────────────────────────────────────────────────────────────────────────────
# Batch 2 — Reconcile + container management:
# reconcile, containers (list), container/{name}/restart, container/{name}/stop,
# heartbeats/clear, manager/restart
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/reconcile")
def admin_reconcile(_=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Run a reconciliation cycle across every registered strategy.

    Enqueues a ``reconcile_now`` command for each strategy. The strategy SDK's
    reconcile handler fetches current exchange positions via its adapter and
    diffs against PG ``live_trades``, writing any drift to ``reconciliation_log``.
    """
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute("SELECT id FROM strategies").fetchall()
    enqueued = []
    for r in rows:
        sid = r["id"]
        try:
            _mgr._queue_command(sid, "reconcile_now", {})
            enqueued.append(sid)
        except Exception as e:
            _mgr.log.warning(f"[reconcile] queue failed for {sid}: {e}")
    return {"enqueued": enqueued, "count": len(enqueued)}


@router.get("/containers")
def list_containers(_=Depends(_require_authed_local)):
    """List docker containers with status, image, uptime, CPU, mem (when available).

    Filtered to the manager's own compose project — i.e. this NT-V3
    deployment's containers — so a sibling NT-V3 stack on the same host
    (testing alongside production) doesn't bleed into this dashboard.
    Set `NT_V3_COMPOSE_PROJECT=` (empty) in the manager env to disable the
    filter and see every container on the host's Docker daemon.

    INT-030: per-container CPU/RAM via Docker /containers/{id}/stats.
    Stats are gathered with bounded concurrency (16 parallel calls, 4 s
    timeout each — measured ~1 s per call against tecnativa proxy under
    moderate load) so a slow stats response can't stall the endpoint.
    Result cached in module-level _container_stats_cache for 30 s — UI
    polls every 30 s, no point re-collecting on every call.
    """
    from nui.manager import manager as _mgr
    try:
        code, body = _mgr._docker_request("GET", "/containers/json?all=1")
    except HTTPException:
        return {"containers": [], "unavailable": True, "reason": "docker-socket-proxy not configured"}
    if code != 200:
        return {"containers": [], "unavailable": True, "reason": f"docker proxy returned {code}"}
    try:
        arr = json.loads(body or "[]")
    except Exception as e:
        raise http_error(502, "docker proxy response parse error", e)
    project = _mgr._resolve_compose_project(arr)

    # INT-030: collect stats only for running containers
    running_ids = []
    filtered = []
    now = time.time()
    for c in arr:
        if project:
            c_proj = (c.get("Labels") or {}).get("com.docker.compose.project")
            if c_proj != project:
                continue
        filtered.append(c)
        if c.get("State") == "running":
            cid = (c.get("Id") or "")
            if cid:
                running_ids.append(cid)

    stats_by_id = _mgr._collect_container_stats(running_ids)

    out = []
    for c in filtered:
        names = c.get("Names") or []
        name = (names[0] if names else "").lstrip("/")
        created = c.get("Created") or 0
        uptime_s = max(0, int(now - created)) if created else 0
        cid = c.get("Id") or ""
        st = stats_by_id.get(cid, {})
        out.append({
            "name":     name,
            "image":    c.get("Image") or "",
            "status":   c.get("State") or "",       # running / exited / paused
            "health":   (c.get("Status") or "").lower(),
            "uptime_s": uptime_s,
            "id":       cid[:12],
            "cpu_pct":  st.get("cpu_pct"),     # None when not collected (stopped, timed out)
            "ram_mb":   st.get("ram_mb"),
        })
    return {
        "containers": out,
        "count": len(out),
        "docker_host": _mgr._DOCKER_HOST,
        "compose_project": project,
    }


@router.get("/recovery/actions")
def recovery_actions(_=Depends(_require_authed_local)):
    """List fixed manual-recovery actions available to NUI operators."""
    recovery_ops.require_recovery_admin(_)
    return {"actions": recovery_ops.list_actions()}


@router.get("/recovery/targets")
def recovery_targets(_=Depends(_require_authed_local)):
    """List backend-validated strategy containers eligible for recovery actions."""
    recovery_ops.require_recovery_admin(_)
    try:
        return {"targets": recovery_ops.list_targets()}
    except Exception as exc:
        raise http_error(502, "recovery target discovery failed", exc)


@router.get("/recovery/ops/{op_id}")
def recovery_op_status(op_id: Annotated[str, FPath(pattern=r"^[a-f0-9\\-]{1,64}$")],
                       _=Depends(_require_authed_local)):
    """Return sanitized status/logs for a recovery operation."""
    recovery_ops.require_recovery_admin(_)
    try:
        return recovery_ops.get_operation(op_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="recovery operation not found")


@router.post("/recovery/actions/{action_id}")
async def recovery_run_action(action_id: Annotated[str, FPath(pattern=r"^[a-z0-9_]{1,64}$")],
                              request: Request,
                              _=Depends(_require_authed_local),
                              _csrf=Depends(require_csrf_token)):
    """Start an allowlisted manual recovery operation."""
    recovery_ops.require_recovery_admin(_)
    content_type = request.headers.get("content-type", "")
    try:
        payload = await request.json() if content_type.startswith("application/json") else {}
        op = recovery_ops.start_operation(action_id, payload, actor=_.get("sub", "web_ui"))
    except recovery_ops.RecoveryBusy as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": "recovery operation already running", "op_id": exc.current_op_id},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise http_error(502, "recovery operation failed to start", exc)
    return op


@router.post("/container/{name}/restart")
def restart_container(name: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_.\\-]{1,128}$")], _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Restart a container by exact ID after terminal-latch authorization."""
    from nui.manager import manager as _mgr
    if not re.fullmatch(r"[a-zA-Z0-9_.\-]+", name):
        raise HTTPException(400, "invalid container name")
    try:
        result = recovery_ops.restart_container_guarded(name, timeout=10)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    _mgr._audit_v3("restart_container", target=name, actor=_.get("sub", "web_ui"))
    return {"result": "restarted", **result}


@router.post("/container/{name}/stop")
def stop_container_by_name(name: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_.\\-]{1,128}$")],
                            _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Stop a docker container by name."""
    from nui.manager import manager as _mgr
    if not re.fullmatch(r"[a-zA-Z0-9_.\-]+", name):
        raise HTTPException(400, "invalid container name")
    code, body = _mgr._docker_request("POST", f"/containers/{name}/stop?t=10", timeout=30)
    if code not in (204, 304):
        _mgr.log.error("docker stop failed for %s: HTTP %s — %s",
                       name, code, body[:200].decode("utf-8", "replace"))
        raise HTTPException(502, f"docker stop failed (HTTP {code})")
    _mgr._audit_v3("stop_container", target=name, actor=_.get("sub", "web_ui"))
    return {"result": "stopped", "container": name}


@router.post("/heartbeats/clear")
def clear_stale_heartbeats(_=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Mark strategies with stale heartbeats as offline (sets last_heartbeat=NULL).

    A heartbeat is "stale" when older than 2× the strategy's poll_interval_s.
    Strategies re-announce on next heartbeat and state returns to online.
    """
    from nui.manager import manager as _mgr
    cutoff_mult = 2.0
    now = time.time()
    cleared = []
    with _mgr.get_db() as db:
        rows = db.execute("SELECT id, poll_interval_s, last_heartbeat FROM strategies").fetchall()
        for r in rows:
            hb = r["last_heartbeat"]
            # T-P2-05: last_heartbeat is timestamptz post-migration 005 → datetime;
            # launder to float epoch for the float staleness math below.
            hb = hb.timestamp() if hasattr(hb, "timestamp") else (float(hb) if hb is not None else None)
            poll = r["poll_interval_s"] or 1800
            if hb and (now - hb) > (cutoff_mult * poll):
                db.execute(
                    "UPDATE strategies SET last_heartbeat=NULL, status='offline' WHERE id=?",
                    (r["id"],)
                )
                cleared.append(r["id"])
        db.commit()
    _mgr._audit_v3("clear_stale_heartbeats", target=",".join(cleared) or "none", actor=_.get("sub", "web_ui"))
    return {"cleared": cleared, "count": len(cleared)}


@router.post("/manager/restart")
def restart_manager(_=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Request a manager process restart.

    Exits with code 0 after a 1s delay. The container's restart policy
    (``unless-stopped``) brings it back up. Caller gets an immediate 202.
    """
    import threading
    from nui.manager import manager as _mgr
    _mgr._audit_v3("restart_manager", result="pending", actor=_.get("sub", "web_ui"))
    def _exit_later():
        time.sleep(1.2)
        _mgr.log.warning("[admin] manager restart requested — exiting")
        os._exit(0)
    threading.Thread(target=_exit_later, daemon=True).start()
    return Response(status_code=202, content='{"status":"restart_queued"}',
                    media_type="application/json")


# ─────────────────────────────────────────────────────────────────────────────
# Batch 3 — Logs archive + PG admin (vacuum/backup/migrate) + kill_switch reset
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/logs/archive")
def archive_logs(
    hours: int = Query(24, ge=1, le=168),
    _=Depends(_require_authed_local),
):
    """Stream a tar.gz of recent container logs for every strategy + manager."""
    from nui.manager import manager as _mgr
    # since-window is intentionally not passed to docker because the tail-based
    # endpoint already bounds output (matches pre-carve behaviour: ``hours`` is
    # the API contract, output is bounded to tail=5000 per container).
    code, raw = _mgr._docker_request("GET", "/containers/json?all=0")
    if code != 200:
        raise HTTPException(502, f"docker proxy returned {code}")
    containers = json.loads(raw or "[]")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for c in containers:
            name = (c.get("Names") or [""])[0].lstrip("/")
            if not name:
                continue
            try:
                url = f"/containers/{name}/logs?stdout=1&stderr=1&timestamps=1&tail=5000"
                _, logs = _mgr._docker_request("GET", url, timeout=30)
                # Strip multiplex framing
                decoded = []
                off = 0
                while off + 8 <= len(logs):
                    sz = struct.unpack_from(">I", logs, off + 4)[0]
                    off += 8
                    if off + sz > len(logs):
                        break
                    decoded.append(logs[off:off+sz].decode("utf-8", errors="replace"))
                    off += sz
                data = ("".join(decoded)).encode("utf-8")
                info = tarfile.TarInfo(name=f"{name}.log")
                info.size = len(data)
                info.mtime = int(time.time())
                tar.addfile(info, io.BytesIO(data))
            except Exception as e:
                _mgr.log.warning(f"[logs-archive] {name}: {e}")
                continue
    buf.seek(0)
    return StreamingResponse(
        buf, media_type="application/gzip",
        headers={"Content-Disposition": f'attachment; filename="nautilus_logs_{int(time.time())}.tar.gz"'}
    )


@router.post("/pg/vacuum")
def pg_vacuum(_=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Run VACUUM ANALYZE on hot tables (live_trades, order_events).

    Autocommit required for VACUUM. Runs synchronously — typically completes
    in a few seconds for normal-sized tables.
    """
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(503, "PostgreSQL not configured")
    tables = ["live_trades", "order_events"]  # T-P2-07: `fills` dropped (dead cluster)
    ran = []
    errs = []
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            pg_conn.set_isolation_level(0)  # AUTOCOMMIT
            with pg_conn.cursor() as cur:
                for t in tables:
                    try:
                        # PARALLEL 0 avoids parallel index-vacuum workers,
                        # which mmap a ~64 MB DSM segment in the container's
                        # 64 MB /dev/shm and fail with "could not resize
                        # shared memory segment ... No space left on device"
                        # on large multi-index tables. Same fix as
                        # scripts/hot-tier-trim.sh; robust regardless of shm_size.
                        cur.execute(f"VACUUM (PARALLEL 0, ANALYZE) {t}")
                        ran.append(t)
                    except Exception as e:
                        errs.append({"table": t, "error": sanitized("vacuum failed", e)})
    except Exception as e:
        raise http_error(500, "vacuum failed", e)
    _mgr._audit_v3("pg_vacuum", target=",".join(ran),
                   result="success" if not errs else "partial",
                   actor=_.get("sub", "web_ui"))
    return {"vacuumed": ran, "errors": errs}


@router.post("/pg/backup")
def pg_backup(_=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Write a pg_dump snapshot to /backups/.

    Item 51-C/c (2026-04-26): manager image now ships pg_dump
    (postgresql-client added to Dockerfile). /backups is a host bind-
    mount so the dump persists across manager restarts and can be
    fetched off-host. Resolves DSN from secret file when env override
    is absent — the Docker secrets layout was the reason the original
    endpoint always 503'd.
    """
    from nui.manager import manager as _mgr

    def _resolve_dsn() -> str:
        for env_key in ("POSTGRES_DSN", "TRADING_OPS_DSN"):
            v = (os.environ.get(env_key) or "").strip()
            if v:
                return v
        for env_key in ("POSTGRES_DSN_FILE", "TRADING_OPS_DSN_FILE"):
            p = (os.environ.get(env_key) or "").strip()
            if p:
                try:
                    return open(p).read().strip()
                except OSError:
                    continue
        return ""

    dsn = _resolve_dsn()
    if not dsn:
        raise HTTPException(503, "no POSTGRES_DSN configured")
    backup_dir = os.environ.get("NAUTILUS_BACKUP_DIR", "/backups")
    try:
        os.makedirs(backup_dir, exist_ok=True)
    except OSError as e:
        raise http_error(500, "cannot create backup directory", e)
    ts = int(time.time())
    fname = f"nautilus_pg_{ts}.dump"
    path = os.path.join(backup_dir, fname)
    # Parse DSN so we can pass the password via the subprocess env (PGPASSWORD)
    # instead of as an argv element. argv is visible to anyone with read access
    # to /proc/<pid>/cmdline; env of a child is only readable by root/owner —
    # tighter blast radius.
    try:
        u = urlparse(dsn)
    except ValueError as e:
        raise http_error(500, "invalid database DSN", e)
    if u.scheme not in ("postgres", "postgresql"):
        raise HTTPException(500, f"unsupported DSN scheme: {u.scheme!r}")
    pg_host = u.hostname or ""
    pg_port = str(u.port or 5432)
    pg_user = unquote(u.username or "")
    pg_password = unquote(u.password or "")
    pg_db = (u.path or "/").lstrip("/")
    if not (pg_host and pg_user and pg_db):
        raise HTTPException(500, "DSN missing host/user/database")
    pg_env = {**os.environ}
    if pg_password:
        pg_env["PGPASSWORD"] = pg_password
    # INT-013C + INT-013-FOLLOWUP-2 (C-1 from review): hold the advisory lock
    # on a DEDICATED psycopg2 connection — NOT a pooled checkout. Pre-fix the
    # 32-slot pool was pinned for up to 30 min during a backup, AND the
    # per-checkout SET statement_timeout=60s would fire on the eventual
    # pg_advisory_unlock and leak the lock (rollback does NOT release session
    # advisory locks). Dedicated conn means the dump cannot starve the pool
    # nor leak locks back into it.
    BACKUP_ADVISORY_KEY = 8096_8096

    # Resolve DSN — same path the pool uses, but we connect fresh so we can
    # override session settings without touching pool conns.
    from nui.manager.db import get_db_dsn
    try:
        _backup_dsn = get_db_dsn()
    except Exception as exc:
        raise http_error(500, "backup DSN resolution failed", exc)

    _backup_conn = None
    try:
        try:
            _backup_conn = psycopg2.connect(_backup_dsn, connect_timeout=5)
            _backup_conn.autocommit = True   # advisory lock held for the session
        except Exception as exc:
            raise http_error(503, "backup database connection failed", exc)

        # Disable the per-role 60 s statement_timeout for THIS session only.
        # Long lock_timeout is fine; the actual pg_dump runs as a subprocess
        # over its own DB conn, so the session timeout here would only ever
        # affect the unlock call.
        with _backup_conn.cursor() as _lc:
            _lc.execute("SET statement_timeout = 0; SET lock_timeout = 0")
            _lc.execute("SELECT pg_try_advisory_lock(%s)", (BACKUP_ADVISORY_KEY,))
            got_lock = bool(_lc.fetchone()[0])
        if not got_lock:
            _mgr._audit_v3("pg_backup_skipped", target=fname, detail="another backup in progress", actor=_.get("sub", "web_ui"))
            raise HTTPException(409, "another pg_dump is in progress; skipping")

        try:
            cmd = [
                "pg_dump",
                "--host", pg_host,
                "--port", pg_port,
                "--username", pg_user,
                "--dbname", pg_db,
                "--format=custom",
                "--compress=6",
                "--no-password",
                # INT-013C: fail fast if locks aren't available within 120s
                # instead of queueing forever behind operator DDL.
                "--lock-wait-timeout=120000",
            ]
            with open(path, "wb") as fh:
                p = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.PIPE, env=pg_env)
                # INT-013C: 30 min hard wall-clock kill (was 600 s; raised
                # to accommodate larger DBs while still bounded).
                # ROOT-CAUSE FIX (port of commit a77f9d8 from PR #5 manager.py):
                # do NOT use `_` for the tuple unpack — that shadows the `_`
                # function-level auth Depends payload. After this line the
                # later `_audit_v3(..., actor=_.get("sub", "web_ui"))` would
                # crash with AttributeError: 'NoneType' has no attribute 'get'
                # (stdout was redirected to a file, so the unpack-`_` was None).
                # Use `_stdout` instead.
                _stdout, err = p.communicate(timeout=1800)
                if p.returncode != 0:
                    raise RuntimeError(err.decode("utf-8", errors="replace")[:500])
        finally:
            # Best-effort unlock; even if it fails, closing the connection
            # below will release the session-scoped advisory lock.
            try:
                with _backup_conn.cursor() as _lc2:
                    _lc2.execute("SELECT pg_advisory_unlock(%s)", (BACKUP_ADVISORY_KEY,))
            except Exception as exc:
                _mgr.log.warning(f"[pg_backup] advisory_unlock failed (closing conn anyway): {exc}")
    except HTTPException:
        raise
    except FileNotFoundError:
        raise HTTPException(500, "pg_dump not found in PATH (install postgresql-client in image)")
    except Exception as e:
        try: os.remove(path)
        except OSError: pass
        raise http_error(500, "backup failed", e)
    finally:
        # INT-013-FOLLOWUP-2 (C-1): always close the dedicated backup conn so
        # the session-scoped advisory lock is released even on exception.
        if _backup_conn is not None:
            try: _backup_conn.close()
            except Exception: pass
    size = os.path.getsize(path)
    _mgr._audit_v3("pg_backup", target=fname, detail=f"{size} bytes", actor=_.get("sub", "web_ui"))
    return {"filename": fname, "path": path, "size": size}


@router.post("/pg/migrate")
def pg_migrate(_=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Re-apply PG init SQL files idempotently.

    Reads the init SQL files from /app/db/pg_init/ and executes them in order.
    All SQL uses ``CREATE ... IF NOT EXISTS`` so it is safe to re-run.
    """
    from nui.manager import manager as _mgr
    applied = []
    errs = []
    if _mgr._pg_conn is None:
        return {"applied": [], "errors": [{"file": "pg_conn", "error": "PG pool not initialised"}]}
    pg_init_dir = Path("/app/db/pg_init")
    if pg_init_dir.exists():
        for f in sorted(pg_init_dir.glob("*.sql")):
            try:
                with _mgr._pg_conn.connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute(f.read_text())  # full file — PG parses dollar-quoting natively
                    conn.commit()
                applied.append(f"pg:{f.name}")
            except Exception as e:
                errs.append({"file": f"pg:{f.name}", "error": sanitized("apply failed", e)})
    else:
        errs.append({"file": "pg_init_dir", "error": f"{pg_init_dir} not found"})
    _mgr._audit_v3("pg_migrate", target=",".join(applied),
                   result="success" if not errs else "partial",
                   actor=_.get("sub", "web_ui"))
    return {"applied": applied, "errors": errs}


@router.post("/kill_switch/reset")
def reset_kill_switch_flag(_=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Explicitly clear terminal kill latches and reset risk state to ACTIVE."""
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute("SELECT id FROM strategies").fetchall()
        # The terminal latch is independent of heartbeat status and may only be
        # cleared by this explicit, authenticated reset action. The expected
        # KILLED-state predicate prevents an arbitrary overwrite of malformed
        # state should a schema/producer drift occur.
        db.execute(
            """
            UPDATE strategy_terminal_kill_latch
               SET state='NOT_KILLED',
                   reason='explicit manager kill-switch reset',
                   source='manager_kill_switch_reset',
                   latched_at=now(),
                   version=version + 1
             WHERE state='KILLED'
            """
        )
        db.commit()
    enqueued = []
    for r in rows:
        sid = r["id"]
        try:
            _mgr._queue_command(sid, "set_risk_state", {"state": "ACTIVE"})
            enqueued.append(sid)
        except Exception as e:
            _mgr.log.warning(f"[kill-reset] {sid}: {e}")
    _mgr._audit_v3("reset_kill_switch", target=",".join(enqueued), actor=_.get("sub", "web_ui"))
    return {"reset": enqueued, "count": len(enqueued)}


# ─────────────────────────────────────────────────────────────────────────────
# Batch 4 — Dashboard-backing endpoints:
# session, nui_metadata (GET/POST), datafeeds, sse_clients, pg_subscribers
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/session")
def admin_session(_=Depends(_require_authed_local)):
    """Return the current authenticated session info — used by V3 SessionChip.

    Role is hardcoded to 'operator' (single-user system). Timeout comes from
    JWT TTL constants. Because we authenticate via an HttpOnly cookie, the UI
    calls this instead of trying to parse the JWT client-side.
    """
    return {
        "user":              "operator",
        "role":              "operator",
        "login_at_ms":       int(time.time() * 1000),   # session re-verified now
        "last_activity_ms":  int(time.time() * 1000),
        "access_ttl_s":      _ACCESS_TOKEN_TTL,
        "refresh_ttl_s":     _REFRESH_TOKEN_TTL,
        "csrf_ok":           True,
        "mfa_ok":            False,
    }


@router.get("/nui_metadata")
def admin_nui_metadata(_=Depends(_require_authed_local)):
    """System-wide nui_metadata table — merges metadata rows whose strategy_id
    is ``__system__`` (global settings) into one list. Also surfaces high-value
    keys that the V3 MetadataTab displays.
    """
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute(
            "SELECT strategy_id, key, value, updated_at FROM metadata "
            "WHERE strategy_id='__system__' "
            "OR key IN ('schema_version','kill_switch','market_direction','maintenance_mode',"
            "          'telegram_enabled','last_manual_recon','portfolio_stats_interval_s',"
            "          'regime_classify_interval_h') "
            "ORDER BY updated_at DESC"
        ).fetchall()
    editable_keys = {"kill_switch", "market_direction", "maintenance_mode",
                     "telegram_enabled", "portfolio_stats_interval_s",
                     "regime_classify_interval_h"}
    out = []
    for r in rows:
        # T-P2-05: metadata.updated_at is timestamptz post-migration 005 → datetime;
        # launder to float epoch seconds for the epoch-ms JSON contract.
        _ua = r["updated_at"]
        _ua = _ua.timestamp() if hasattr(_ua, "timestamp") else (_ua or 0)
        out.append({
            "k":        r["key"],
            "v":        r["value"],
            "scope":    "system" if r["strategy_id"] == "__system__" else r["strategy_id"],
            "updated":  int((_ua or 0) * 1000),
            "editable": r["key"] in editable_keys,
        })
    return {"metadata": out, "count": len(out)}


@router.post("/nui_metadata/{key}")
def set_nui_metadata(key: str, body: dict,
                     _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Update or insert a system-wide metadata key."""
    from nui.manager import manager as _mgr
    value = body.get("value")
    if value is None:
        raise HTTPException(400, "value is required")
    value = str(value)
    with _mgr.get_db() as db:
        db.execute(
            "INSERT INTO metadata (strategy_id, key, value, updated_at) "
            "VALUES ('__system__', ?, ?, ?) "
            "ON CONFLICT(strategy_id, key) DO UPDATE "
            "SET value=excluded.value, updated_at=excluded.updated_at",
            (key, value, datetime.now(timezone.utc)),  # T-P2-05: timestamptz (metadata.updated_at)
        )
        db.commit()
    _mgr._audit_v3("set_nui_metadata", target=key, detail=value[:100], actor=_.get("sub", "web_ui"))
    return {"key": key, "value": value}


@router.get("/datafeeds")
def admin_datafeeds(_=Depends(_require_authed_local)):
    """Report freshness of core market-data feeds.

    Uses the PG market-data pool if configured; otherwise returns best-effort
    metadata from strategy ``last_data_ts`` fields.
    """
    from nui.manager import manager as _mgr
    feeds: list[dict] = []
    now = time.time()

    # Per-strategy data freshness from last_data_ts on the strategies table.
    with _mgr.get_db() as db:
        rows = db.execute(
            "SELECT id, last_data_ts, data_interval_s FROM strategies"
        ).fetchall()
    for r in rows:
        last = r["last_data_ts"]
        # T-P2-05: last_data_ts is timestamptz post-migration 005 → datetime;
        # launder to float epoch for the age math + the *1000 ms conversion below.
        last = last.timestamp() if hasattr(last, "timestamp") else (float(last) if last is not None else None)
        if last:
            age_s = max(0, now - last)
            expected = r["data_interval_s"] or 1800
            status = "fresh" if age_s < expected * 2 else "stale"
            feeds.append({
                "feed":      f"{r['id']} · market data",
                "lastFetchMs": int(last * 1000),
                "interval":  f"{expected}s",
                "rows":      0,
                "status":    status,
                "ageS":      int(age_s),
            })

    # PG market-data candle counts (if pool available)
    if _mgr._pg_marketdata_conn is not None:
        try:
            with _mgr._pg_marketdata_conn.connection() as pg_conn:
                with pg_conn.cursor() as cur:
                    try:
                        cur.execute("SELECT COUNT(*), MAX(ts) FROM candles")
                        count, latest = cur.fetchone()
                        latest_ts = _dt_epoch_seconds(latest) if latest else None
                        age_s = (now - latest_ts) if latest_ts is not None else None
                        feeds.append({
                            "feed":        "PG candles (OHLCV)",
                            "lastFetchMs": int(latest_ts * 1000) if latest_ts is not None else 0,
                            "interval":    "varies",
                            "rows":        int(count or 0),
                            "status":      "fresh" if (age_s is not None and age_s < 21600) else "stale",
                            "ageS":        int(age_s or 0),
                        })
                    except Exception as exc:
                        try:
                            pg_conn.rollback()
                        except Exception:
                            pass
                        _mgr.log.debug(f"[datafeeds] candles probe failed: {exc}")
                        feeds.append({
                            "feed":        "PG candles (OHLCV)",
                            "lastFetchMs": 0,
                            "interval":    "varies",
                            "rows":        0,
                            "status":      "error",
                            "ageS":        0,
                            "error":       str(exc)[:200],
                        })
                    try:
                        cur.execute("SELECT COUNT(*), MAX(ts) FROM funding_rates")
                        count, latest = cur.fetchone()
                        latest_ts = _dt_epoch_seconds(latest) if latest else None
                        age_s = (now - latest_ts) if latest_ts is not None else None
                        # 8h cadence — alert if older than 10h (one missed cycle).
                        feeds.append({
                            "feed":        "PG funding_rates",
                            "lastFetchMs": int(latest_ts * 1000) if latest_ts is not None else 0,
                            "interval":    "8h",
                            "rows":        int(count or 0),
                            "status":      "fresh" if (age_s is not None and age_s < 36000) else "stale",
                            "ageS":        int(age_s or 0),
                        })
                    except Exception as exc:
                        try:
                            pg_conn.rollback()
                        except Exception:
                            pass
                        _mgr.log.debug(f"[datafeeds] funding_rates probe failed: {exc}")
                        feeds.append({
                            "feed":        "PG funding_rates",
                            "lastFetchMs": 0,
                            "interval":    "8h",
                            "rows":        0,
                            "status":      "error",
                            "ageS":        0,
                            "error":       str(exc)[:200],
                        })
        except Exception as exc:
            _mgr.log.debug(f"[datafeeds] PG error: {exc}")

    return {"feeds": feeds, "count": len(feeds), "checked_at_ms": int(now * 1000)}


@router.get("/sse_clients")
def admin_sse_clients(_=Depends(_require_authed_local)):
    """Return live SSE subscriber list + per-topic event counters.

    Uses the module-level registry we maintain in the SSE broadcaster.
    """
    from nui.manager import manager as _mgr
    clients = []
    topics = []
    try:
        # These globals are populated by the broadcaster; fall back to empty
        reg = getattr(_mgr.app.state, "_sse_registry", None) or {"clients": [], "topics": {}}
        for c in reg.get("clients", []):
            clients.append({
                "id":            c.get("id") or "unknown",
                "ip":            c.get("ip") or "",
                "ua":            c.get("ua") or "",
                "connected_at":  int((c.get("connected_at") or 0) * 1000),
                "sent":          int(c.get("sent") or 0),
            })
        raw_topics = reg.get("topics", {})
        topic_iter = raw_topics.values() if isinstance(raw_topics, dict) else raw_topics
        for t in topic_iter:
            topics.append({
                "topic":      t.get("topic") or "",
                "evt_per_s":  float(t.get("evt_per_s") or 0),
                "last_evt":   int((t.get("last_evt") or 0) * 1000),
                "clients":    int(t.get("clients") or 0),
            })
    except Exception as exc:
        _mgr.log.debug(f"[sse_clients] registry unavailable: {exc}")
    return {"clients": clients, "topics": topics,
            "count": len(clients), "topic_count": len(topics)}


@router.get("/pg_subscribers")
def admin_pg_subs(_=Depends(_require_authed_local)):
    """Report PG writer threads + rows/min for the data pipeline panel.

    Computes from recent rows in live_trades / order_events over the
    last 60 seconds. Cheap aggregate — acceptable for a 10s-poll dashboard.
    """
    from nui.manager import manager as _mgr
    out = []
    now = time.time()
    if _mgr._pg_conn is None:
        return {"subscribers": out, "count": 0, "_reason": "pg_not_configured"}
    tables = [
        ("live_trades_writer",  "live_trades",  "last_price_ts"),
        ("order_events_writer", "order_events", "created_at"),
        # T-P2-07: fills_writer probe removed — the `fills` table was dropped (dead
        # cluster; it never had a writer, so this probe was always idle).
    ]
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                for name, tbl, ts_col in tables:
                    try:
                        cur.execute(
                            f"SELECT COUNT(*), MAX({ts_col}) "
                            f"FROM {tbl} WHERE {ts_col} > NOW() - INTERVAL '60 seconds'"
                        )
                        count, latest = cur.fetchone()
                        last_write_s = int(now - latest.timestamp()) if latest else 9999
                        out.append({
                            "name":         name,
                            "state":        "running" if count and count > 0 else "idle",
                            "last_write_s": last_write_s,
                            "rows_per_min": int(count or 0),
                        })
                    except Exception as e:
                        try:
                            pg_conn.rollback()
                        except Exception:
                            pass
                        _mgr.log.debug(f"[pg_subs] {tbl}: {e}")
                        out.append({"name": name, "state": "error",
                                    "last_write_s": 9999, "rows_per_min": 0,
                                    "error": str(e)[:200]})
    except Exception as exc:
        _mgr.log.debug(f"[pg_subs] connection error: {exc}")
    return {"subscribers": out, "count": len(out)}


# ─────────────────────────────────────────────────────────────────────────────
# Batch 5 — System + DB stats + OrphanPanel
# (system-stats, db-stats, orphans GET/mark-closed/purge)
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/system-stats")
def admin_system_stats(_=Depends(_require_authed_local)):
    """Host-level resource snapshot: cpu, ram, disk, load, uptime."""
    try:
        import psutil
        vm   = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        load = psutil.getloadavg()
        boot = psutil.boot_time()
        return {
            "ts":          time.time(),
            "cpu_pct":     psutil.cpu_percent(interval=0.1),
            "ram_pct":     vm.percent,
            "ram_used_mb": round(vm.used / 1e6),
            "ram_total_mb":round(vm.total / 1e6),
            "disk_pct":    disk.percent,
            "disk_used_gb":round(disk.used / 1e9, 1),
            "disk_total_gb":round(disk.total / 1e9, 1),
            "load_1m":     round(load[0], 2),
            "load_5m":     round(load[1], 2),
            "uptime_s":    int(time.time() - boot),
        }
    except ImportError:  # OK: import-tolerance:optional-dep — psutil is optional in stripped-down container builds
        return {"ts": time.time(), "_note": "psutil not installed"}
    except Exception as exc:
        return {"ts": time.time(), **error_payload("system metrics unavailable", exc)}


@router.get("/db-stats")
def admin_db_stats(_=Depends(_require_authed_local)):
    """PG connection count, live_trades totals, schema version."""
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        return {"ts": time.time(), "_reason": "pg_not_configured"}
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                # Connection count from pg_stat_activity
                cur.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                )
                conn_count = cur.fetchone()[0] or 0

                # Max connections from pg_settings
                cur.execute("SELECT setting::int FROM pg_settings WHERE name='max_connections'")
                max_conn = cur.fetchone()[0] or 100

                # live_trades open/closed
                cur.execute(
                    "SELECT "
                    "  COUNT(*) FILTER (WHERE status IN ('open','active')) AS open_count,"
                    "  COUNT(*) FILTER (WHERE status NOT IN ('open','active') AND status IS NOT NULL) AS closed_count"
                    " FROM live_trades"
                )
                row = cur.fetchone()
                open_count   = row[0] or 0
                closed_count = row[1] or 0

        # Schema version from SQLite nui_metadata (faster than PG for this)
        schema_ver = "—"
        with _mgr.get_db() as db:
            r = db.execute(
                "SELECT value FROM metadata WHERE strategy_id='__system__' AND key='schema_version'"
            ).fetchone()
            if r:
                schema_ver = r["value"]

        return {
            "ts":           time.time(),
            "conn_count":   conn_count,
            "max_conn":     max_conn,
            "open_trades":  open_count,
            "closed_trades":closed_count,
            "schema_version": schema_ver,
        }
    except Exception as exc:
        return {"ts": time.time(), **error_payload("database stats unavailable", exc, log=_mgr.log)}


# ─────────────────────────────────────────────────────────────────────────────
# P3-4: OrphanPanel — list / mark-closed / purge orphan live_trades rows
# ─────────────────────────────────────────────────────────────────────────────
# Three classes of orphan surfaced to operators:
#   1. status='closed_orphan'         — already auto-closed by pg_healer
#   2. status='open' AND nt_position_id IS NULL — legacy pre-migration rows
#   3. status='open' older than stale_hours with no recent activity — suspects
# Operators can mark-closed (soft, reversible via DB) or purge (DELETE; guarded).

@router.get("/orphans")
def list_orphans(
    stale_hours: int = Query(default=24, ge=1, le=720),
    limit: int = Query(default=500, ge=1, le=5000),
    _=Depends(_require_authed_local),
):
    """Return orphan candidate rows. See module docstring for classifications."""
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT id, strategy_id, nt_position_id, symbol, pos_dir,
                           status, entry_ts, exit_ts, entry_price, qty
                    FROM live_trades
                    WHERE status = 'closed_orphan'
                       OR (status = 'open' AND nt_position_id IS NULL)
                       OR (status = 'open' AND entry_ts IS NOT NULL
                           AND entry_ts < now() - (%s || ' hours')::interval)
                    ORDER BY COALESCE(exit_ts, entry_ts) DESC NULLS LAST
                    LIMIT %s
                    """,
                    (str(stale_hours), limit),
                )
                rows = cur.fetchall()
        out = []
        for r in rows:
            kind = ("closed_orphan"  if r["status"] == "closed_orphan"
                    else "legacy_null" if r["nt_position_id"] is None
                    else "stale_open")
            out.append({**dict(r), "orphan_kind": kind})
        return {"ts": time.time(), "orphans": out, "count": len(out)}
    except Exception as exc:
        _mgr.log.error(f"[orphans] list failed: {exc}")
        raise HTTPException(status_code=500, detail="Orphan list query failed")


@router.post("/orphans/mark-closed")
def mark_orphans_closed(body: dict,
                        _=Depends(_require_authed_local),
                        _csrf=Depends(require_csrf_token)):
    """Set status='closed_orphan' + exit_ts=now() on the given open rows."""
    from nui.manager import manager as _mgr
    ids = body.get("ids") or []
    if not isinstance(ids, list) or not ids:
        raise HTTPException(400, "ids (non-empty list) required")
    try:
        ids = [int(i) for i in ids]
    except (TypeError, ValueError):
        raise HTTPException(422, "ids must all be integers")
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                # OK: writer:operator-orphan-cleanup — operator-driven repair
                # of rows the bridge cannot resolve via its normal cache→PG
                # projection cycle.  Two-step workflow (mark-closed then purge)
                # provides reversibility before A3.T2.3 migrates this to a
                # nui_commands producer that the bridge consumes.
                cur.execute(
                    "UPDATE live_trades SET status='closed_orphan', exit_ts=now() "
                    "WHERE id = ANY(%s) AND status='open'",
                    (ids,),
                )
                updated = cur.rowcount or 0
        _mgr._audit_v3("orphan_mark_closed", f"ids={ids}", "success", f"updated={updated}", actor=_.get("sub", "web_ui"))
        return {"ts": time.time(), "updated": updated}
    except Exception as exc:
        _mgr.log.error(f"[orphans] mark-closed failed: {exc}")
        raise HTTPException(status_code=500, detail="Mark-closed failed")


@router.post("/orphans/purge")
def purge_orphans(body: dict,
                  _=Depends(_require_authed_local),
                  _csrf=Depends(require_csrf_token)):
    """Hard DELETE of closed_orphan rows. Requires {confirm: true} + ids list.

    Safety: refuses to delete rows still in status='open'. Operators must
    mark-closed first (two-step workflow prevents accidental data loss).
    """
    from nui.manager import manager as _mgr
    ids     = body.get("ids") or []
    confirm = bool(body.get("confirm"))
    if not isinstance(ids, list) or not ids:
        raise HTTPException(400, "ids (non-empty list) required")
    if not confirm:
        raise HTTPException(400, "confirm: true required to purge")
    try:
        ids = [int(i) for i in ids]
    except (TypeError, ValueError):
        raise HTTPException(422, "ids must all be integers")
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                # OK: writer:operator-orphan-cleanup — hard-delete after the
                # two-step mark-closed gate.  Guarded by status='closed_orphan'
                # (refuses open rows) + confirm: true body flag.  A3.T2.3
                # migrates this to a nui_commands producer.
                cur.execute(
                    "DELETE FROM live_trades "
                    "WHERE id = ANY(%s) AND status = 'closed_orphan'",
                    (ids,),
                )
                deleted = cur.rowcount or 0
        _mgr._audit_v3("orphan_purge", f"ids={ids}", "success", f"deleted={deleted}", actor=_.get("sub", "web_ui"))
        return {"ts": time.time(), "deleted": deleted}
    except Exception as exc:
        _mgr.log.error(f"[orphans] purge failed: {exc}")
        raise HTTPException(status_code=500, detail="Purge failed")
