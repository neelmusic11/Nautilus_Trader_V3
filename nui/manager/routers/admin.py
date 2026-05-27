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

import os
import re
import json
import time
import struct
import subprocess
import shutil
import tempfile
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional, Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response, Path as FPath
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials

from nui.manager.auth import (
    security,
    _SESSION_COOKIE,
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

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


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
    }
    overall_ok = all(
        s["ok"] for s in subsystems.values() if s.get("configured", True)
    )
    return {
        "ts": time.time(),
        "ok": overall_ok,
        "subsystems": subsystems,
    }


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
        raise HTTPException(status_code=502, detail=f"docker proxy error: {exc.code}")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"docker proxy unreachable: {exc}")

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
        raise HTTPException(status_code=502, detail=f"docker parse error: {e}")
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


@router.post("/container/{name}/restart")
def restart_container(name: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_.\\-]{1,128}$")], _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Restart a docker container by name."""
    from nui.manager import manager as _mgr
    if not re.fullmatch(r"[a-zA-Z0-9_.\-]+", name):
        raise HTTPException(400, "invalid container name")
    code, body = _mgr._docker_request("POST", f"/containers/{name}/restart?t=10", timeout=30)
    if code not in (204, 304):
        raise HTTPException(502, f"docker restart failed: {code} {body[:200].decode('utf-8','replace')}")
    _mgr._audit_v3("restart_container", target=name, actor=_.get("sub", "web_ui"))
    return {"result": "restarted", "container": name}


@router.post("/container/{name}/stop")
def stop_container_by_name(name: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_.\\-]{1,128}$")],
                            _=Depends(_require_authed_local), _csrf=Depends(require_csrf_token)):
    """Stop a docker container by name."""
    from nui.manager import manager as _mgr
    if not re.fullmatch(r"[a-zA-Z0-9_.\-]+", name):
        raise HTTPException(400, "invalid container name")
    code, body = _mgr._docker_request("POST", f"/containers/{name}/stop?t=10", timeout=30)
    if code not in (204, 304):
        raise HTTPException(502, f"docker stop failed: {code} {body[:200].decode('utf-8','replace')}")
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
            poll = r["poll_interval_s"] or 1800
            if hb and (now - float(hb)) > (cutoff_mult * poll):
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
