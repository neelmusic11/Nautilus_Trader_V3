#!/usr/bin/env python3
"""Fleet startup throttle — acquire a Redis-based startup slot before NT-core boots.

Used as the runner image ENTRYPOINT. Wraps whatever CMD the strategy
overlay YAML provides. Serialises NT-core startup across the fleet so
that the Binance REST API IP rate-limit (6000 req/min, fleet-shared) is
not saturated by simultaneous mass-position-status reconciliation
calls from multiple strategies booting at once.

Trigger scenarios covered:
  * `make up` / `docker compose up -d` — fleet cold start
  * `make restart-fleet` — operator-initiated rolling restart
  * docker `restart: unless-stopped` after a crash-loop — multiple
    strategies crashing simultaneously now queue on the slot instead of
    hammering Binance in parallel

Mechanism:
  Redis `SET fleet:startup:slot <holder> NX EX <ttl>`. First caller wins
  the lock and proceeds to exec the CMD; subsequent callers poll until
  the lock expires (TTL=150s default), then race for the next slot.
  TTL is the heuristic Binance IP rate-limit recovery window observed
  during the 2026-05-23 Phase 2.5 rollout (see HANDOVER_2026_05_23.md).

  This module talks the Redis RESP protocol over a raw stdlib socket
  — the runner image deliberately ships zero non-NT-core Python
  dependencies, and redis-py is not installed (NT-core's RedisMessage
  BusDatabase is Rust-side). Keeping the throttle dependency-free
  means the runner Dockerfile build is unaffected and the throttle
  works on every architecture / build mode.

Fail-open semantics:
  This script must NEVER permanently block a strategy startup. Redis
  unreachable, socket error, RESP parse failure, or exceeding the max-
  wait timeout all log a warning + proceed to exec the CMD without
  throttling. The fleet keeps booting; the worst case is a return to
  the pre-fix behavior (parallel boot → rate-limit pressure).

Env knobs:
  FLEET_STARTUP_DISABLE             "1" → skip throttle entirely (debug)
  FLEET_STARTUP_THROTTLE_SECONDS    default 150 (lock TTL)
  FLEET_STARTUP_MAX_WAIT_SECS       default 1800 (fail-open ceiling)
  FLEET_STARTUP_REDIS_HOST          default "nt-v3-redis"
  FLEET_STARTUP_REDIS_PORT          default 6379
  FLEET_STARTUP_POLL_SECS           default 5
  FLEET_STARTUP_LOG_EVERY_SECS      default 30 (status log cadence)
  FLEET_STARTUP_SOCKET_TIMEOUT      default 5  (connect + send/recv)
"""
from __future__ import annotations

import os
import socket
import sys
import time

_LOCK_KEY = "fleet:startup:slot"


def _log(msg: str, *, err: bool = False) -> None:
    stream = sys.stderr if err else sys.stdout
    print(f"Fleet startup throttle: {msg}", file=stream, flush=True)


def _exec_cmd() -> None:
    """Replace this process with the CMD passed to the entrypoint."""
    if len(sys.argv) < 2:
        _log(
            "no strategy command was provided to start. This usually means "
            "the docker-compose CMD entry is missing or misconfigured. "
            "Container will exit with code 1.",
            err=True,
        )
        sys.exit(1)
    os.execvp(sys.argv[1], sys.argv[1:])


# ── Minimal RESP-2 client (stdlib socket only) ─────────────────────────────


class _RedisError(Exception):
    pass


def _encode(*args: str | int) -> bytes:
    """Encode an array of bulk strings per Redis RESP-2."""
    out = [f"*{len(args)}\r\n".encode()]
    for a in args:
        s = str(a).encode()
        out.append(f"${len(s)}\r\n".encode())
        out.append(s)
        out.append(b"\r\n")
    return b"".join(out)


def _read_reply(sock: socket.socket) -> object:
    """Read one RESP-2 reply. Supports +simple, -error, :int, $bulk, *array."""
    buf = b""
    while b"\r\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            raise _RedisError("connection closed")
        buf += chunk
    line, rest = buf.split(b"\r\n", 1)
    tag = chr(line[0])
    body = line[1:].decode("utf-8", errors="replace")

    if tag == "+":
        return body
    if tag == "-":
        raise _RedisError(body)
    if tag == ":":
        return int(body)
    if tag == "$":
        n = int(body)
        if n == -1:
            return None
        need = n + 2  # data + trailing \r\n
        while len(rest) < need:
            chunk = sock.recv(max(4096, need - len(rest)))
            if not chunk:
                raise _RedisError("connection closed during bulk read")
            rest += chunk
        return rest[:n].decode("utf-8", errors="replace")
    if tag == "*":
        # Array — not used by this script; left simple for future extension.
        raise _RedisError(f"array replies not supported here: {body!r}")
    raise _RedisError(f"unknown tag {tag!r}: {body!r}")


def _redis_call(sock: socket.socket, *args: str | int) -> object:
    sock.sendall(_encode(*args))
    return _read_reply(sock)


# ── Throttle entry point ────────────────────────────────────────────────────


def main() -> None:
    if os.environ.get("FLEET_STARTUP_DISABLE", "0") == "1":
        _log(
            "throttle disabled by environment variable "
            "(FLEET_STARTUP_DISABLE=1). Starting strategy immediately."
        )
        _exec_cmd()
        return  # unreachable

    host = os.environ.get("FLEET_STARTUP_REDIS_HOST", "nt-v3-redis")
    port = int(os.environ.get("FLEET_STARTUP_REDIS_PORT", "6379"))
    ttl = int(os.environ.get("FLEET_STARTUP_THROTTLE_SECONDS", "150"))
    max_wait = int(os.environ.get("FLEET_STARTUP_MAX_WAIT_SECS", "1800"))
    poll = int(os.environ.get("FLEET_STARTUP_POLL_SECS", "5"))
    log_every = int(os.environ.get("FLEET_STARTUP_LOG_EVERY_SECS", "30"))
    sock_to = float(os.environ.get("FLEET_STARTUP_SOCKET_TIMEOUT", "5"))
    my_id = f"{socket.gethostname()}-{os.getpid()}-{int(time.time())}"

    def _open_sock() -> socket.socket | None:
        try:
            s = socket.create_connection((host, port), timeout=sock_to)
            s.settimeout(sock_to)
            # Verify reachability with a PING before relying on it.
            reply = _redis_call(s, "PING")
            if reply != "PONG":
                _log(
                    "Redis returned an unexpected reply to PING — cannot use "
                    f"the throttle. Reply was: {reply!r}",
                    err=True,
                )
                s.close()
                return None
            return s
        except Exception as exc:  # noqa: BLE001
            _log(
                f"Redis is unreachable at {host}:{port}. The throttle needs "
                "Redis to coordinate fleet startup. Underlying error: "
                f"{exc!r}",
                err=True,
            )
            return None

    s = _open_sock()
    if s is None:
        _log(
            "starting strategy without the throttle (Redis unreachable). "
            "The fleet may briefly exceed Binance's shared rate limit if "
            "multiple strategies restart at the same time.",
            err=True,
        )
        _exec_cmd()
        return

    start = time.time()
    last_log = 0.0
    acquired = False
    try:
        while True:
            try:
                reply = _redis_call(s, "SET", _LOCK_KEY, my_id, "NX", "EX", ttl)
            except Exception as exc:  # noqa: BLE001
                _log(
                    "Redis lock acquisition failed — starting strategy "
                    f"without the throttle. Underlying error: {exc!r}",
                    err=True,
                )
                break
            if reply == "OK":
                _log(
                    f"slot acquired. Strategy will now start. The slot is "
                    f"held for {ttl}s so any other strategy starting at the "
                    f"same time waits its turn. (holder id: {my_id})"
                )
                acquired = True
                break
            elapsed = time.time() - start
            if elapsed > max_wait:
                _log(
                    f"waited {max_wait}s for a slot without success — "
                    "starting strategy without the throttle so it does not "
                    "stay blocked forever.",
                    err=True,
                )
                break
            now = time.time()
            if now - last_log >= log_every:
                try:
                    holder = _redis_call(s, "GET", _LOCK_KEY) or "<expired>"
                    holder_ttl = _redis_call(s, "TTL", _LOCK_KEY)
                except Exception:  # noqa: BLE001
                    holder = "<unknown>"
                    holder_ttl = "?"
                _log(
                    f"waiting for an open slot — another strategy is "
                    f"starting first. Elapsed: {int(elapsed)}s. Current "
                    f"holder: {holder}. Slot frees in: {holder_ttl}s."
                )
                last_log = now
            time.sleep(poll)
    finally:
        try:
            s.close()
        except Exception:  # noqa: BLE001
            pass

    if not acquired:
        # We're proceeding without the lock — log it loudly so soak monitors
        # can correlate any subsequent Binance -1003 burst with our gap.
        _log(
            "WARNING — strategy is starting without holding a fleet "
            "startup slot. If multiple strategies start in parallel they "
            "may briefly exceed Binance's shared rate limit. Investigate "
            "the prior log lines to understand why the throttle was "
            "skipped.",
            err=True,
        )

    _exec_cmd()


if __name__ == "__main__":
    main()
