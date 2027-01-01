"""Readiness over private socket pairs only. Never connect to a host."""

from pathlib import Path
import socket
import struct
from threading import Thread
from unittest.mock import Mock

import pytest
import yaml

from ntv4.runtime import health


TEMPLATE = Path(__file__).resolve().parents[2] / "deploy/v4/compose.release.yml"
SERVICES = yaml.safe_load(TEMPLATE.read_bytes())["services"]


@pytest.fixture
def pair(monkeypatch):
    client, server = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with client, server:
        # A pair is already connected. Simulate the image's private PID namespace.
        wrapped = Mock(wraps=client)
        wrapped.connect = Mock()
        wrapped.getsockopt.return_value = struct.pack("3i", 1, 10001, 10001)
        factory = Mock(return_value=wrapped)
        monkeypatch.setattr(health.socket, "socket", factory)
        yield wrapped, server, factory


@pytest.mark.parametrize("name", SERVICES)
def test_compose_probe_only_reads_local_role(name, pair, capsys):
    client, server, factory = pair
    executable, *args = SERVICES[name]["healthcheck"]["test"][1:]
    assert executable == "/opt/nt-v4/bin/ntv4-health"
    if name == "migrate":
        assert health.main(args) == 1
        factory.assert_not_called()
        return
    observe = Mock(return_value=True)
    worker = Thread(target=health.respond, args=(server, name, observe))
    worker.start()
    try:
        assert health.main(args) == 0
    finally:
        worker.join(timeout=2)
    assert not worker.is_alive()
    factory.assert_called_once_with(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    client.connect.assert_called_once_with("/tmp/ntv4-health.sock")
    client.getsockopt.assert_called_once_with(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
    assert 0 < client.settimeout.call_args.args[0] < 1
    client.close.assert_called_once()
    observe.assert_called_once_with(name)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("args", [
    [], ["manager"], ["manager", "--trading"], ["manager", "--readiness", "--force"],
    ["Manager", "--readiness"], ["docker-socket-proxy", "--readiness"],
    ["/tmp/other", "--readiness"], ["manager\n", "--readiness"],
])
def test_no_arbitrary_endpoint_or_trading_mode(pair, args):
    assert health.main(args) == 1
    pair[2].assert_not_called()


@pytest.mark.parametrize("identity", [(2, 10001, 10001), (1, 0, 0), (1, 10001, 0), (1, 0, 10001)])
def test_deny_unexpected_peer(pair, identity):
    client, _, _ = pair
    client.getsockopt.return_value = struct.pack("3i", *identity)
    assert health.main(["manager", "--readiness"]) == 1
    client.send.assert_not_called()
    client.close.assert_called_once()


@pytest.mark.parametrize("value", [False, 1, "true", None, RuntimeError("sensitive")])
def test_no_optimistic_status(pair, value, capsys):
    _, server, _ = pair
    observe = Mock(side_effect=[value])
    worker = Thread(target=health.respond, args=(server, "redis", observe))
    worker.start()
    try:
        assert health.main(["redis", "--readiness"]) == 1
    finally:
        worker.join(timeout=2)
    observe.assert_called_once_with("redis")
    assert not worker.is_alive()
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("reply", [
    b"READY", b"", b"NTV4/1 manager READY", b"NTV4/1 supervisor READY",
    b"NTV4/1 manager READY" + b"x" * 256,
    b"NTV4/1 manager READY " + b"a" * 32,
])
def test_incomplete_wrong_or_replayed_reply(pair, reply):
    client, server, _ = pair
    server.send(reply)
    assert health.main(["manager", "--readiness"]) == 1
    client.close.assert_called_once()


@pytest.mark.parametrize("op", ["connect", "getsockopt", "send", "recv"])
def test_transport_failure_is_quiet(pair, op, capsys):
    client, _, _ = pair
    getattr(client, op).side_effect = TimeoutError("sensitive")
    assert health.main(["postgres", "--readiness"]) == 1
    client.close.assert_called_once()
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("request_bytes", [
    b"NTV4/1 manager readiness", b"NTV4/1 supervisor readiness " + b"a" * 32,
    b"NTV4/1 manager trading " + b"a" * 32,
    b"NTV4/1 manager readiness " + b"a" * 256,
])
def test_role_rejects_wrong_request(pair, request_bytes):
    client, server, _ = pair
    observe = Mock(return_value=True)
    client.send(request_bytes)
    health.respond(server, "manager", observe)
    observe.assert_not_called()


def test_non_listening_role_times_out(pair):
    assert health.main(["manager", "--readiness"]) == 1


@pytest.mark.parametrize("second", [
    b"NTV4/1 manager READY " + b"01" * 16,
    b"NTV4/1 supervisor READY " + b"02" * 16,
])
def test_reply_must_match_current_challenge_and_role(monkeypatch, second):
    clients = [Mock(), Mock()]
    for client in clients:
        client.getsockopt.return_value = struct.pack("3i", 1, 10001, 10001)
        client.send.side_effect = len
        client.recv.return_value = b"NTV4/1 manager READY " + b"01" * 16
    clients[1].recv.return_value = second
    monkeypatch.setattr(health.socket, "socket", Mock(side_effect=clients))
    challenge = Mock(side_effect=[bytes([1]) * 16, bytes([2]) * 16])
    monkeypatch.setattr(health.os, "urandom", challenge)
    assert health.main(["manager", "--readiness"]) == 0
    assert health.main(["manager", "--readiness"]) == 1
    assert clients[0].send.call_args != clients[1].send.call_args


def test_responder_denies_unbound_callback_without_retry(pair):
    client, server, _ = pair
    calls = []

    def unbound():
        calls.append(True)
        return True

    nonce = b"b" * 32
    client.settimeout(1)
    client.send(b"NTV4/1 manager readiness " + nonce)
    health.respond(server, "manager", unbound)
    assert client.recv(128) == b"NTV4/1 manager DENY " + nonce
    assert not calls


@pytest.fixture
def owner(monkeypatch):
    """Substitute the process and listening socket, never bind a host path."""
    from threading import Event

    process = Mock(spec=["getpid", "geteuid", "getegid"])
    process.getpid.return_value = 1
    process.geteuid.return_value = process.getegid.return_value = 10001
    factory = Mock()
    sockets = Mock(wraps=socket)
    sockets.socket = factory
    sockets.AF_UNIX, sockets.SOCK_SEQPACKET = socket.AF_UNIX, socket.SOCK_SEQPACKET
    sockets.SOL_SOCKET, sockets.SO_PEERCRED = socket.SOL_SOCKET, socket.SO_PEERCRED
    monkeypatch.setattr(health, "os", process)
    monkeypatch.setattr(health, "socket", sockets)
    return process, factory, Event()


def _serve(role, observe, stop):
    serve = getattr(health, "serve_readiness", None)
    assert callable(serve), "missing role-owned readiness listener"
    serve(role, observe, stop)


@pytest.mark.parametrize("role", sorted(set(SERVICES) - {"migrate"}))
def test_pid1_serves_fresh_requests_and_closes(owner, role):
    _, factory, stop = owner
    listener = factory.return_value
    observe = Mock(side_effect=[True, False])
    first, one = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    second, two = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with first, one, second, two:
        prefix = b"NTV4/1 " + role.encode("ascii")
        pending = [one, two]
        for client, nonce in [(first, b"1"), (second, b"2")]:
            client.settimeout(1)
            client.send(prefix + b" readiness " + nonce * 32)

        def accept():
            if listener.accept.call_count == 1:
                raise TimeoutError
            if not pending:
                stop.set()
                raise TimeoutError
            server = pending.pop(0)
            conn = Mock(wraps=server)

            def receive(size):
                timeout = server.gettimeout()
                assert timeout is not None and 0 < timeout <= 0.5
                return server.recv(size)

            conn.recv.side_effect = receive
            conn.getsockopt.return_value = struct.pack("3i", 42, 10001, 10001)
            return conn, None

        listener.accept.side_effect = accept
        _serve(role, observe, stop)
        assert first.recv(128) == prefix + b" READY " + b"1" * 32
        assert second.recv(128) == prefix + b" DENY " + b"2" * 32
        assert one.fileno() == two.fileno() == -1
    assert [call.args for call in observe.call_args_list] == [(role,), (role,)]
    factory.assert_called_once_with(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    listener.bind.assert_called_once_with("/tmp/ntv4-health.sock")
    listener.listen.assert_called_once()
    assert 0 < listener.settimeout.call_args.args[0] <= 0.5
    listener.close.assert_called_once()


@pytest.mark.parametrize("fault", ["getpid", "child", "geteuid", "getegid", "migrate", "unknown"])
def test_pid1_rejects_wrong_owner_or_role_before_bind(owner, fault):
    process, factory, stop = owner
    role = "manager"
    factory.side_effect = AssertionError("unexpected socket creation")
    if fault == "child":
        process.getpid.return_value = 42
    elif fault.startswith("get"):
        getattr(process, fault).return_value = 0
    else:
        role = fault
    with pytest.raises(ValueError):
        _serve(role, Mock(), stop)
    factory.assert_not_called()


@pytest.mark.parametrize("fault", [
    "stopped", "after_accept", "during_observe", "peer_pid", "peer_uid", "peer_gid",
    "peer_zero", "peer_short", "peer_error", "malformed", "unavailable", "broken", "truthy", "during_read",
])
def test_pid1_denies_interrupted_or_untrusted_probes(owner, fault):
    _, factory, stop = owner
    listener = factory.return_value
    if fault == "stopped":
        stop.set()
        _serve("manager", Mock(), stop)
        factory.assert_not_called()
        return

    client, server = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with client, server:
        client.settimeout(1)
        nonce = b"a" * 32
        request = b"NTV4/1 manager readiness " + nonce
        client.send(b"bad" if fault == "malformed" else request)
        conn = Mock(wraps=server)
        peer = {"peer_pid": (1, 10001, 10001), "peer_zero": (0, 10001, 10001),
                "peer_uid": (42, 0, 10001),
                "peer_gid": (42, 10001, 0)}.get(fault, (42, 10001, 10001))
        conn.getsockopt.return_value = struct.pack("3i", *peer)
        if fault == "peer_short":
            conn.getsockopt.return_value = b""
        elif fault == "peer_error":
            conn.getsockopt.side_effect = OSError

        def accept():
            if listener.accept.call_count > 1:
                stop.set()
                raise TimeoutError
            if fault == "after_accept":
                stop.set()
            return conn, None

        listener.accept.side_effect = accept
        if fault == "during_read":
            def read(size):
                stop.set()
                return server.recv(size)
            conn.recv.side_effect = read

        def check(name):
            if fault == "during_observe":
                stop.set()
            if fault == "broken":
                raise RuntimeError
            return 1 if fault == "truthy" else fault != "unavailable"

        observe = Mock(side_effect=check)
        _serve("manager", observe, stop)
        conn.close.assert_called_once()
        listener.close.assert_called_once()
        if fault != "after_accept":
            conn.getsockopt.assert_called_once_with(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        if fault == "during_read":
            observe.assert_not_called()
            assert client.recv(128) == b"NTV4/1 manager DENY " + nonce
        elif fault in {"during_observe", "unavailable", "broken", "truthy"}:
            observe.assert_called_once_with("manager")
            assert client.recv(128) == b"NTV4/1 manager DENY " + nonce
        else:
            observe.assert_not_called()
            conn.send.assert_not_called()


@pytest.mark.parametrize("op", ["settimeout", "bind", "listen", "accept"])
def test_pid1_closes_and_propagates_listener_failures(owner, op):
    _, factory, stop = owner
    listener = factory.return_value
    observe = Mock()
    failure = OSError("listener failure")
    getattr(listener, op).side_effect = failure
    with pytest.raises(OSError) as caught:
        _serve("strategy", observe, stop)
    assert caught.value is failure
    listener.close.assert_called_once()
    observe.assert_not_called()
    if op != "accept":
        listener.accept.assert_not_called()


def test_pid1_requires_linux(owner, monkeypatch):
    _, factory, stop = owner
    monkeypatch.setattr(health, "sys", Mock(platform="darwin"))
    with pytest.raises(ValueError):
        _serve("strategy", Mock(), stop)
    factory.assert_not_called()
