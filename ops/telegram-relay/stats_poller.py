"""
stats_poller.py — Periodic Docker stats poller for CPU + memory alerts.

Polls every *interval_s* seconds (default 300 = 5 min) for all containers
with label ``nautilus.monitor=true``.

Events fired:
  CONTAINER_CPU           — CPU% > 80 for 2 consecutive polls
  CONTAINER_CPU_RECOVERED — CPU was high, now < 70%
  CONTAINER_MEM           — memory% > 85%
  CONTAINER_MEM_RECOVERED — memory was alerted, now < 80%

Connects via Unix socket (direct) or TCP (via docker-socket-proxy) depending
on the DOCKER_HOST environment variable.
Never raises — all exceptions caught, logged as warnings, loop continues.
"""
from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)

_SOCK_PATH    = "/var/run/docker.sock"
_CPU_HIGH     = 80.0   # % — alert threshold
_CPU_RECOVER  = 70.0   # % — recovery hysteresis
_MEM_HIGH     = 85.0   # % — alert threshold
_MEM_RECOVER  = 80.0   # % — recovery hysteresis
_CPU_CONSEC   = 2      # consecutive high polls before alert


async def run_stats_poller(
    on_event:   Callable[[str, dict], Awaitable[None]],
    sock_path:  str   = _SOCK_PATH,
    interval_s: float = 300.0,
) -> None:
    """
    Async coroutine — polls Docker stats every *interval_s* seconds.
    Never returns unless cancelled.  Never raises.
    """
    _cpu_high_count: dict[str, int]  = {}   # container_id → consecutive high poll count
    _cpu_alerted:    dict[str, bool] = {}   # container_id → alert sent flag
    _mem_alerted:    dict[str, bool] = {}   # container_id → alert sent flag

    while True:
        try:
            import aiohttp
            from docker_listener import _docker_session_params

            base_url, session_kw = _docker_session_params(sock_path)
            async with aiohttp.ClientSession(**session_kw) as session:

                # List containers with nautilus.monitor=true
                try:
                    import json
                    params = {"filters": json.dumps({"label": ["nautilus.monitor=true"]})}
                    async with session.get(
                        f"{base_url}/containers/json", params=params
                    ) as resp:
                        containers = await resp.json()
                except Exception as exc:
                    log.error(f"[stats] Failed to list containers ({type(exc).__name__}): {exc}")
                    containers = []

                # Prune tracking dicts for containers no longer present
                current_cids = {(c.get("Id") or "")[:12] for c in containers}
                for _d in (_cpu_high_count, _cpu_alerted, _mem_alerted):
                    for _stale in [k for k in _d if k not in current_cids]:
                        del _d[_stale]

                for c in containers:
                    cid   = (c.get("Id") or "")[:12]
                    names = c.get("Names", [""])[0].lstrip("/")
                    attrs = c.get("Labels", {})
                    strategy_id = attrs.get("nautilus.strategy_id", names)

                    if not cid:
                        continue

                    # Fetch one-shot stats (stream=false → single snapshot)
                    try:
                        async with session.get(
                            f"{base_url}/containers/{cid}/stats",
                            params={"stream": "false"},
                            timeout=aiohttp.ClientTimeout(total=10),
                        ) as resp:
                            stats = await resp.json()
                    except Exception as exc:
                        log.warning(f"[stats] Failed to fetch stats for {names}: {exc}")
                        continue

                    # ── CPU % ────────────────────────────────────────────────
                    try:
                        cpu_pct = _compute_cpu_pct(stats)
                    except Exception as exc:
                        log.debug(f"[stats] CPU compute error for {names}: {exc}")
                        cpu_pct = None

                    if cpu_pct is not None:
                        await _handle_cpu(
                            on_event     = on_event,
                            cid          = cid,
                            container    = names,
                            strategy_id  = strategy_id,
                            cpu_pct      = cpu_pct,
                            cpu_high_count = _cpu_high_count,
                            cpu_alerted  = _cpu_alerted,
                        )

                    # ── Memory % ─────────────────────────────────────────────
                    try:
                        mem_mb, mem_limit_mb, mem_pct = _compute_mem(stats)
                    except Exception as exc:
                        log.debug(f"[stats] Memory compute error for {names}: {exc}")
                        mem_mb = mem_limit_mb = mem_pct = None

                    if mem_pct is not None:
                        await _handle_mem(
                            on_event     = on_event,
                            cid          = cid,
                            container    = names,
                            strategy_id  = strategy_id,
                            mem_mb       = mem_mb,
                            mem_limit    = mem_limit_mb,
                            mem_pct      = mem_pct,
                            mem_alerted  = _mem_alerted,
                        )

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning(f"[stats] Unexpected error in poll loop: {exc}")

        await asyncio.sleep(interval_s)


# ── CPU helpers ───────────────────────────────────────────────────────────────

def _compute_cpu_pct(stats: dict) -> float:
    """
    Compute CPU% from a Docker stats snapshot.
    Formula: (cpu_delta / system_delta) * num_cpus * 100
    """
    cpu_stats    = stats.get("cpu_stats", {})
    precpu_stats = stats.get("precpu_stats", {})

    cpu_usage  = cpu_stats.get("cpu_usage", {})
    pcpu_usage = precpu_stats.get("cpu_usage", {})

    cpu_delta    = cpu_usage.get("total_usage", 0) - pcpu_usage.get("total_usage", 0)
    system_delta = (
        cpu_stats.get("system_cpu_usage", 0)
        - precpu_stats.get("system_cpu_usage", 0)
    )
    num_cpus = cpu_stats.get("online_cpus") or len(cpu_usage.get("percpu_usage", [1]))

    if system_delta <= 0 or num_cpus <= 0:
        return 0.0
    return (cpu_delta / system_delta) * num_cpus * 100.0


async def _handle_cpu(
    on_event:      Callable[[str, dict], Awaitable[None]],
    cid:           str,
    container:     str,
    strategy_id:   str,
    cpu_pct:       float,
    cpu_high_count: dict[str, int],
    cpu_alerted:   dict[str, bool],
) -> None:
    """Evaluate CPU alert / recovery logic for one container."""
    was_alerted = cpu_alerted.get(cid, False)

    if cpu_pct > _CPU_HIGH:
        cpu_high_count[cid] = cpu_high_count.get(cid, 0) + 1
        if cpu_high_count[cid] >= _CPU_CONSEC and not was_alerted:
            cpu_alerted[cid] = True
            cpu_high_count[cid] = 0
            await on_event("CONTAINER_CPU", {
                "container":   container,
                "strategy_id": strategy_id,
                "cpu_pct":     round(cpu_pct, 1),
            })
    elif cpu_pct < _CPU_RECOVER:
        cpu_high_count[cid] = 0
        if was_alerted:
            cpu_alerted[cid] = False
            await on_event("CONTAINER_CPU_RECOVERED", {
                "container":   container,
                "strategy_id": strategy_id,
                "cpu_pct":     round(cpu_pct, 1),
            })
    else:
        # Between _CPU_RECOVER and _CPU_HIGH: hysteresis zone — no state change
        pass


# ── Memory helpers ────────────────────────────────────────────────────────────

def _compute_mem(stats: dict) -> tuple[float, float, float]:
    """
    Compute memory usage stats from a Docker stats snapshot.
    Returns (mem_mb, mem_limit_mb, mem_pct).
    """
    mem_stats  = stats.get("memory_stats", {})
    mem_usage  = float(mem_stats.get("usage", 0))
    mem_limit  = float(mem_stats.get("limit", 0))
    # Docker stats includes file cache in usage — subtract cache if available
    cache      = float(mem_stats.get("stats", {}).get("cache", 0))
    mem_actual = max(mem_usage - cache, 0.0)
    mem_pct    = (mem_actual / mem_limit * 100.0) if mem_limit > 0 else 0.0
    return mem_actual / (1024 * 1024), mem_limit / (1024 * 1024), mem_pct


async def _handle_mem(
    on_event:    Callable[[str, dict], Awaitable[None]],
    cid:         str,
    container:   str,
    strategy_id: str,
    mem_mb:      float,
    mem_limit:   float,
    mem_pct:     float,
    mem_alerted: dict[str, bool],
) -> None:
    """Evaluate memory alert / recovery logic for one container."""
    was_alerted = mem_alerted.get(cid, False)

    if mem_pct > _MEM_HIGH and not was_alerted:
        mem_alerted[cid] = True
        await on_event("CONTAINER_MEM", {
            "container":   container,
            "strategy_id": strategy_id,
            "mem_mb":      round(mem_mb, 1),
            "mem_limit_mb": round(mem_limit, 1),
            "mem_pct":     round(mem_pct, 1),
        })

    elif mem_pct < _MEM_RECOVER and was_alerted:
        mem_alerted[cid] = False
        await on_event("CONTAINER_MEM_RECOVERED", {
            "container":   container,
            "strategy_id": strategy_id,
            "mem_mb":      round(mem_mb, 1),
            "mem_limit_mb": round(mem_limit, 1),
            "mem_pct":     round(mem_pct, 1),
        })
