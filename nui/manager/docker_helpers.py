"""Docker-socket-proxy helpers — A3.T1.7+ helper extraction (post-chunk-5).

Provides the thin urllib wrappers around the docker-socket-proxy used by
routers/admin.py's container endpoints (start/stop/restart/list/exec).

Re-exported from manager.py for back-compat with routers that do
``_mgr._docker_request`` / ``_mgr._collect_container_stats`` late lookup.
"""

from __future__ import annotations

import concurrent.futures as _cf
import json
import logging
import os
import time
import urllib.error
import urllib.request

from fastapi import HTTPException

log = logging.getLogger(__name__)

_DOCKER_HOST_ENV = os.environ.get("DOCKER_HOST", "tcp://docker-socket-proxy:2375")
_DOCKER_HOST = _DOCKER_HOST_ENV.removeprefix("tcp://")


def _docker_request(
    method: str,
    path: str,
    timeout: int = 5,
    body: bytes | None = None,
    headers: dict | None = None,
) -> tuple[int, bytes]:
    """Thin wrapper around urllib for docker-socket-proxy calls.

    Item 51-C/c: body + headers params let /containers/exec and
    /exec/{id}/start post their JSON envelopes.
    """
    url = f"http://{_DOCKER_HOST}{path}"
    req = urllib.request.Request(url, method=method, data=body)
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"")
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"docker proxy unreachable: {e}")


# Cached compose-project name for the manager's own deployment.
# Resolved once on first call to list_containers().
_compose_project_cache: str | None = None
_compose_project_resolved: bool = False


def _resolve_compose_project(arr: list) -> str | None:
    """Return the compose project that owns this manager container so the
    Health page only lists containers from this NT-V3 deployment.

    Resolution order:
      1. NT_V3_COMPOSE_PROJECT env var (operator escape hatch)
      2. The manager's own entry in `arr`, matched by HOSTNAME → its
         `com.docker.compose.project` label
      3. None → caller falls back to unfiltered list
    """
    global _compose_project_cache, _compose_project_resolved
    if _compose_project_resolved:
        return _compose_project_cache
    _compose_project_resolved = True

    override = os.environ.get("NT_V3_COMPOSE_PROJECT", "").strip()
    if override:
        _compose_project_cache = override
        return override

    hostname = os.environ.get("HOSTNAME", "").strip()
    if hostname and arr:
        for c in arr:
            cid = c.get("Id") or ""
            names = c.get("Names") or []
            if cid.startswith(hostname) or any(
                n.lstrip("/") == hostname for n in names
            ):
                project = (c.get("Labels") or {}).get("com.docker.compose.project")
                if project:
                    _compose_project_cache = project
                    log.info(f"[admin] auto-detected compose project: {project}")
                    return project
                break
    return None


# INT-030: container stats cache (30 s TTL) + singleton executor.
_container_stats_cache: dict = {"ts": 0.0, "by_id": {}}
_CONTAINER_STATS_TTL_S = 30.0
_STATS_EXECUTOR = _cf.ThreadPoolExecutor(max_workers=8, thread_name_prefix="container-stats")


def _collect_container_stats(ids: list) -> dict:
    """Return {container_id: {cpu_pct, ram_mb}} for the given IDs.

    Uses /containers/{id}/stats?stream=false from the docker-socket-proxy.
    Bounded by a per-call timeout and an 8-worker pool. Result cached for
    30 s because the UI polls /admin/containers every 30 s anyway.
    """
    if not ids:
        return {}
    now = time.time()
    cache = _container_stats_cache
    if (now - cache["ts"]) < _CONTAINER_STATS_TTL_S and cache["by_id"]:
        return {cid: cache["by_id"].get(cid, {}) for cid in ids}

    def _one(cid: str) -> tuple:
        try:
            code, body = _docker_request(
                "GET", f"/containers/{cid}/stats?stream=false", timeout=4.0,
            )
            if code != 200 or not body:
                return cid, {}
            d = json.loads(body)
            cpu = d.get("cpu_stats") or {}
            pre = d.get("precpu_stats") or {}
            cpu_total = (cpu.get("cpu_usage") or {}).get("total_usage") or 0
            pre_cpu_total = (pre.get("cpu_usage") or {}).get("total_usage") or 0
            sys_cur = cpu.get("system_cpu_usage") or 0
            sys_pre = pre.get("system_cpu_usage") or 0
            online = cpu.get("online_cpus") or 1
            cpu_pct = None
            cpu_delta = cpu_total - pre_cpu_total
            sys_delta = sys_cur - sys_pre
            if cpu_delta > 0 and sys_delta > 0:
                cpu_pct = round((cpu_delta / sys_delta) * online * 100, 1)
            ram_bytes = (d.get("memory_stats") or {}).get("usage") or 0
            ram_mb = round(ram_bytes / (1024 * 1024), 1) if ram_bytes else None
            return cid, {"cpu_pct": cpu_pct, "ram_mb": ram_mb}
        except Exception as exc:
            log.debug(f"[container-stats] {cid[:12]} failed: {exc}")
            return cid, {}

    out = {cid: {} for cid in ids}
    futures = {_STATS_EXECUTOR.submit(_one, cid): cid for cid in ids}
    budget = 5.0
    try:
        done, not_done = _cf.wait(list(futures.keys()), timeout=budget,
                                  return_when=_cf.ALL_COMPLETED)
    except Exception as exc:
        log.debug(f"[container-stats] wait error: {exc}")
        done, not_done = set(), set(futures.keys())
    for fut in done:
        try:
            cid, stats = fut.result(timeout=0.1)
            out[cid] = stats
        except Exception as exc:
            log.debug(f"[container-stats] future failed: {exc}")
    for fut in not_done:
        try: fut.cancel()
        except Exception: pass
    _container_stats_cache["ts"]    = now
    _container_stats_cache["by_id"] = out
    return out
