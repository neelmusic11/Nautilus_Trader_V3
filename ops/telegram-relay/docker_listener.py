"""
docker_listener.py — Subscribe to Docker daemon events for ONLINE/OFFLINE/UNHEALTHY.

Connects to Docker via Unix socket (direct) or TCP (via docker-socket-proxy).
When DOCKER_HOST is set to ``tcp://...``, uses TCP; otherwise falls back to
the Unix socket at *sock_path*.

Filters to containers with label ``nautilus.monitor=true``.

Catches lifecycle events that strategy-level code cannot:
  - SIGKILL (no atexit)
  - OOM kill (container dies before Python exits)
  - Container removed / recreated by docker restart policy

Events produced:
  ONLINE    — Docker "start" event for a monitored container
  OFFLINE   — Docker "die" event (any exit, any code)
  UNHEALTHY — Docker "health_status" event where status != "healthy"
  RESTART   — RestartCount increased (polled separately)

Requirements: aiohttp
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)

_SOCK_PATH = "/var/run/docker.sock"
_RECONNECT_DELAY = 5.0

# Container poll interval for restart detection (seconds)
_POLL_INTERVAL = 300.0


def _docker_session_params(sock_path: str) -> tuple[str, dict]:
    """
    Return (base_url, connector_kwargs) based on DOCKER_HOST env var.
    If DOCKER_HOST=tcp://host:port → TCPConnector + full URL prefix.
    Otherwise → UnixConnector + http://localhost prefix.
    """
    docker_host = os.environ.get("DOCKER_HOST", "")
    if docker_host.startswith("tcp://"):
        # TCP proxy: http://host:port
        base_url = docker_host.replace("tcp://", "http://")
        return base_url, {}  # default TCPConnector
    # Unix socket
    import aiohttp
    return "http://localhost", {"connector": aiohttp.UnixConnector(path=sock_path)}


async def run_docker_listener(
    on_event: Callable[[str, dict], Awaitable[None]],
    sock_path: str = _SOCK_PATH,
) -> None:
    """
    Stream Docker daemon events and call on_event for monitored containers.
    Reconnects automatically on socket disconnect. Never returns unless cancelled.
    """
    while True:
        try:
            import aiohttp

            base_url, session_kw = _docker_session_params(sock_path)
            timeout = aiohttp.ClientTimeout(total=None)  # never timeout on long-lived stream
            async with aiohttp.ClientSession(timeout=timeout, **session_kw) as session:
                log.info("[docker] Connecting to Docker events stream (%s)...", base_url)
                params = {"filters": json.dumps({"type": ["container"]})}
                async with session.get(
                    f"{base_url}/events", params=params
                ) as resp:
                    log.info("[docker] Streaming Docker events...")
                    async for raw_line in resp.content:
                        line = raw_line.strip()
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        await _dispatch_docker_event(event, on_event)

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Include exception type — str(exc) is often empty for TimeoutError
            log.warning(
                f"[docker] Event stream error ({type(exc).__name__}: {exc or 'no message'}) "
                f"— retrying in {_RECONNECT_DELAY}s"
            )
            await asyncio.sleep(_RECONNECT_DELAY)


async def _dispatch_docker_event(
    event: dict,
    on_event: Callable[[str, dict], Awaitable[None]],
) -> None:
    """Parse one Docker event and fire on_event if it matches a monitored container."""
    if event.get("Type") != "container":
        return

    attrs   = event.get("Actor", {}).get("Attributes", {})
    monitor = attrs.get("nautilus.monitor", "false").lower()
    if monitor != "true":
        return

    strategy_id = attrs.get("nautilus.strategy_id", "unknown")
    container   = attrs.get("name", "unknown")
    venue       = attrs.get("nautilus.venue", "?").upper()
    status      = event.get("status", "")

    if status == "start":
        await on_event("ONLINE", {
            "strategy_id": strategy_id,
            "container":   container,
            "venue":       venue,
        })

    elif status == "die":
        exit_code = attrs.get("exitCode", "?")
        await on_event("OFFLINE", {
            "strategy_id": strategy_id,
            "container":   container,
            "venue":       venue,
            "reason":      f"container died (exit {exit_code})",
            "exit_code":   exit_code,
        })

    elif status.startswith("health_status"):
        health = status.split(": ", 1)[-1]
        if health == "healthy":
            await on_event("UNHEALTHY_RECOVERED", {
                "strategy_id": strategy_id,
                "container":   container,
            })
        else:
            await on_event("UNHEALTHY", {
                "strategy_id":   strategy_id,
                "container":     container,
                "health_status": health,
            })


async def run_restart_poller(
    on_event:  Callable[[str, dict], Awaitable[None]],
    sock_path: str = _SOCK_PATH,
    interval:  float = _POLL_INTERVAL,
) -> None:
    """
    Poll container inspect every `interval` seconds to detect RestartCount increases.
    Fires RESTART event when any monitored container's restart count goes up.
    """
    known_restarts: dict[str, int] = {}

    while True:
        try:
            import aiohttp

            base_url, session_kw = _docker_session_params(sock_path)
            async with aiohttp.ClientSession(**session_kw) as session:
                # List containers with nautilus.monitor label
                params = {"filters": json.dumps({"label": ["nautilus.monitor=true"]})}
                async with session.get(
                    f"{base_url}/containers/json", params=params
                ) as resp:
                    containers = await resp.json()

                for c in containers:
                    cid   = c.get("Id", "")[:12]
                    names = c.get("Names", [""])[0].lstrip("/")
                    if not cid:
                        continue

                    # Inspect for RestartCount
                    async with session.get(
                        f"{base_url}/containers/{cid}/json"
                    ) as resp:
                        info = await resp.json()

                    restart_count = info.get("RestartCount", 0)
                    strategy_id   = (
                        info.get("Config", {})
                            .get("Labels", {})
                            .get("nautilus.strategy_id", names)
                    )

                    prev = known_restarts.get(cid, restart_count)  # init without alert
                    if cid not in known_restarts:
                        known_restarts[cid] = restart_count
                        if restart_count > 0:
                            log.info(f"[docker] {names}: initial RestartCount={restart_count}")
                    elif restart_count > prev:
                        known_restarts[cid] = restart_count
                        await on_event("RESTART", {
                            "container":     names,
                            "strategy_id":   strategy_id,
                            "restart_count": restart_count,
                        })

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning(f"[docker] Restart poller error ({type(exc).__name__}): {exc}")

        await asyncio.sleep(interval)
