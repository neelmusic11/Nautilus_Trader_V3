"""Linux-only synthetic role readiness, independent of trading admission.

The image's PID 1 role owns the listener in its private /tmp. Each accepted
connection serves one request. The role must supply a bounded, current
dependency check, not a heartbeat file or an unconditional success.
"""

from collections.abc import Callable
from contextlib import closing
import os
import re
import socket
import struct
import sys
from threading import Event

_ROLES = {
    "postgres", "redis", "manager", "supervisor", "recovery-worker",
    "instrument-provider", "binance-data-updater", "ingestion",
    "accounting-coordinator", "spot-accounting-coordinator", "strategy",
    "backup-scheduler", "telegram-relay", "health-monitor",
}
# Each of connect, send and recv is bounded within Compose's three seconds.
_TIMEOUT = 0.5
_LIMIT = 128
_ENDPOINT = "/tmp/ntv4-health.sock"


def respond(conn: socket.socket, role: str, observe: Callable[[str], bool]) -> None:
    """Pass the request's role to the probe once. The caller owns the connection."""
    if role not in _ROLES:
        return
    prefix = b"NTV4/1 " + role.encode("ascii")
    try:
        conn.settimeout(_TIMEOUT)
        request = conn.recv(_LIMIT)
        match = re.fullmatch(prefix + rb" readiness ([0-9a-f]{32})", request)
        if not match:
            return
        try:
            ready = observe(role) is True
        except Exception:
            ready = False
        conn.send(prefix + (b" READY " if ready else b" DENY ") + match[1])
    except OSError:
        return


def serve_readiness(role: str, observe: Callable[[str], bool], stop: Event) -> None:
    """Serve one PID 1 role until stopped. The caller owns bounded observations."""
    if (
        type(role) is not str or role not in _ROLES
        or not sys.platform.startswith("linux")
        or (os.getpid(), os.geteuid(), os.getegid()) != (1, 10001, 10001)
    ):
        raise ValueError("invalid readiness owner")
    if stop.is_set():
        return

    def current(requested: str) -> bool:
        return not stop.is_set() and observe(requested) is True and not stop.is_set()

    # The container owns a fresh private tmpfs. Never replace an existing path.
    with closing(socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)) as listener:
        listener.settimeout(_TIMEOUT)
        listener.bind(_ENDPOINT)
        listener.listen(1)
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
            except TimeoutError:
                continue
            with closing(conn):
                if stop.is_set():
                    return
                try:
                    peer = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                    pid, uid, gid = struct.unpack("3i", peer)
                except (OSError, struct.error):
                    continue
                if pid > 1 and (uid, gid) == (10001, 10001):
                    respond(conn, role, current)


def main(args: list[str]) -> int:
    """Compose health status: zero only on a fresh affirmative local reply."""
    if len(args) != 2 or args[1] != "--readiness" or args[0] not in _ROLES:
        return 1
    if not sys.platform.startswith("linux"):
        return 1
    prefix = b"NTV4/1 " + args[0].encode("ascii")
    try:
        with closing(socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)) as client:
            client.settimeout(_TIMEOUT)
            client.connect(_ENDPOINT)
            peer = client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
            if struct.unpack("3i", peer) != (1, 10001, 10001):
                return 1
            challenge = os.urandom(16).hex().encode("ascii")
            request = prefix + b" readiness " + challenge
            if client.send(request) != len(request):
                return 1
            return 0 if client.recv(_LIMIT) == prefix + b" READY " + challenge else 1
    except (OSError, struct.error):
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
