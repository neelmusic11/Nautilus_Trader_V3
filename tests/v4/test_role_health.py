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
