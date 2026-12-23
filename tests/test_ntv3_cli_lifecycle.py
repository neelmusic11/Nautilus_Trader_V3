"""Behavioural tests for the BP-002 mutating lifecycle verbs.

`restart` / `pause` / `resume` / `force-exit` are the CLI's first HTTP
integration. These tests drive the real dispatcher (no subprocess) against a
temp strategies.d/, monkeypatching ONLY the network seam
`_manager_client._transport` so every other layer — URL/auth/CSRF construction,
alias→sid/container resolution, error→exit-code mapping, the force-exit
confirmation gate — runs for real.
"""
from __future__ import annotations

import json
import textwrap
import urllib.error
from pathlib import Path

import pytest

from ntv3.cli import build_parser, main
from ntv3.strategy import _manager_client


# ── fixtures ────────────────────────────────────────────────────────────────

def _overlay(strategy_id: str, container: str) -> str:
    return textwrap.dedent(f"""\
        services:
          {container.replace('nt-v3-', '')}:
            image: nt-v3-nautilus-runner:latest
            container_name: {container}
            command: >
              python -m run --config /app/strategies/x/config.yaml
            labels:
              nautilus.strategy_id: "{strategy_id}"
    """)


def _write_root(tmp_path: Path, *, with_label: bool = True) -> Path:
    d = tmp_path / "strategies.d"
    d.mkdir()
    (d / "at-v11-ho.yml").write_text(_overlay("at_v11_ho_binance_nt", "nt-v3-at-v11-ho"))
    if not with_label:
        # an overlay with a container but NO nautilus.strategy_id label
        (d / "nolabel.yml").write_text(textwrap.dedent("""\
            services:
              nolabel:
                container_name: nt-v3-nolabel
                command: python -m run
        """))
    return tmp_path


# A realistic force-exit success body: the manager wraps enqueue_durable_command
# under "command" with a command_id (see nui/manager/routers/trades.py).
_FE_OK = b'{"result":"queued","action":"CLOSE_ALL","command":{"command_id":42,"deduped":false}}'


class _Capture:
    """Captures the urllib Request and returns a canned response (or raises)."""

    def __init__(self, status: int = 200, body: bytes = b'{"result":"ok"}', raise_exc=None):
        self.req = None
        self.status = status
        self.body = body
        self.raise_exc = raise_exc
        self.called = False

    def __call__(self, req, timeout):
        self.called = True
        self.req = req
        if self.raise_exc is not None:
            raise self.raise_exc
        return self.status, self.body


def _install(monkeypatch, cap: _Capture, *, token="tok123"):
    monkeypatch.setattr(_manager_client, "_transport", cap)
    if token is None:
        monkeypatch.delenv("NTV3_TOKEN", raising=False)
    else:
        monkeypatch.setenv("NTV3_TOKEN", token)
    # The CLI now has no implicit localhost fallback. Keep this offline test
    # explicit about its synthetic manager target.
    monkeypatch.delenv("NTV4_SIGNED_INSTALL_CONFIG", raising=False)
    monkeypatch.setenv("NTV3_MANAGER_URL", "http://localhost:8000")


def _hdrs(req) -> dict:
    return {k.lower(): v for k, v in req.header_items()}


def _body(req) -> dict:
    return json.loads((req.data or b"{}").decode())


# ── happy-path routing ────────────────────────────────────────────────────────

def test_pause_routes_to_strategy_sid(tmp_path, capsys, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap)
    rc = main(["strategy", "pause", "at-v11-ho", "--root", str(_write_root(tmp_path))])
    assert rc == 0
    assert cap.req.full_url == "http://localhost:8000/api/v1/strategies/at_v11_ho_binance_nt/pause"
    assert cap.req.method == "POST"
    assert _body(cap.req) == {}
    assert "Paused new entries" in capsys.readouterr().out


def test_resume_routes_to_strategy_sid(tmp_path, capsys, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap)
    rc = main(["strategy", "resume", "at-v11-ho", "--root", str(_write_root(tmp_path))])
    assert rc == 0
    assert cap.req.full_url.endswith("/api/v1/strategies/at_v11_ho_binance_nt/resume")
    assert "Resumed new entries" in capsys.readouterr().out


def test_restart_routes_to_container_admin_endpoint(tmp_path, capsys, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap)
    rc = main(["strategy", "restart", "at-v11-ho", "--root", str(_write_root(tmp_path))])
    assert rc == 0
    assert cap.req.full_url.endswith("/api/v1/admin/container/nt-v3-at-v11-ho/restart")
    assert "Restarted 'at-v11-ho'" in capsys.readouterr().out


# ── auth + CSRF construction ──────────────────────────────────────────────────

def test_bearer_auth_and_csrf_double_submit(tmp_path, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap, token="my-jwt")
    main(["strategy", "pause", "at-v11-ho", "--root", str(_write_root(tmp_path))])
    h = _hdrs(cap.req)
    assert h["authorization"] == "Bearer my-jwt"
    assert h["content-type"] == "application/json"
    # double-submit: the X-CSRF-Token header must equal the nautilus_csrf cookie.
    csrf_header = h["x-csrf-token"]
    cookie = h["cookie"]
    assert cookie == f"nautilus_csrf={csrf_header}"
    assert len(csrf_header) >= 16


def test_flags_override_env_for_url_and_token(tmp_path, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap, token="env-token")
    monkeypatch.setenv("NTV3_MANAGER_URL", "http://env-host:9999")
    main([
        "strategy", "pause", "at-v11-ho", "--root", str(_write_root(tmp_path)),
        "--manager-url", "http://flag-host:8000/", "--token", "flag-token",
    ])
    h = _hdrs(cap.req)
    assert cap.req.full_url.startswith("http://flag-host:8000/")  # trailing slash stripped
    assert "env-host" not in cap.req.full_url  # flag wins over env
    assert h["authorization"] == "Bearer flag-token"


# ── error handling ────────────────────────────────────────────────────────────

def test_missing_token_errors_without_sending(tmp_path, capsys, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap, token=None)
    rc = main(["strategy", "pause", "at-v11-ho", "--root", str(_write_root(tmp_path))])
    assert rc == 1
    assert cap.called is False
    assert "No manager token" in capsys.readouterr().err


def test_bad_alias_errors_without_sending(tmp_path, capsys, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap)
    rc = main(["strategy", "pause", "ghost", "--root", str(_write_root(tmp_path))])
    assert rc == 1
    assert cap.called is False
    assert "No deployed overlay named 'ghost'" in capsys.readouterr().err


def test_overlay_without_strategy_id_label_is_untargetable(tmp_path, capsys, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap)
    rc = main(["strategy", "pause", "nolabel", "--root", str(_write_root(tmp_path, with_label=False))])
    assert rc == 1
    assert cap.called is False
    assert "no nautilus.strategy_id label" in capsys.readouterr().err


def test_http_401_maps_to_exit_1_with_token_hint(tmp_path, capsys, monkeypatch):
    err = urllib.error.HTTPError("u", 401, "Unauthorized", {}, fp=_BytesFp(b'{"detail":"bad token"}'))
    cap = _Capture(raise_exc=err)
    _install(monkeypatch, cap)
    rc = main(["strategy", "pause", "at-v11-ho", "--root", str(_write_root(tmp_path))])
    assert rc == 1
    assert "unauthorized" in capsys.readouterr().err.lower()


def test_http_409_capability_detail_surfaced(tmp_path, capsys, monkeypatch):
    err = urllib.error.HTTPError("u", 409, "Conflict", {},
                                 fp=_BytesFp(b'{"detail":"cap_pause_entries not enabled"}'))
    cap = _Capture(raise_exc=err)
    _install(monkeypatch, cap)
    rc = main(["strategy", "pause", "at-v11-ho", "--root", str(_write_root(tmp_path))])
    assert rc == 1
    assert "cap_pause_entries not enabled" in capsys.readouterr().err


def test_http_500_maps_to_exit_2(tmp_path, capsys, monkeypatch):
    err = urllib.error.HTTPError("u", 500, "ISE", {}, fp=_BytesFp(b'{"detail":"boom"}'))
    cap = _Capture(raise_exc=err)
    _install(monkeypatch, cap)
    rc = main(["strategy", "restart", "at-v11-ho", "--root", str(_write_root(tmp_path))])
    assert rc == 2


def test_manager_unreachable_maps_to_exit_2(tmp_path, capsys, monkeypatch):
    cap = _Capture(raise_exc=urllib.error.URLError("Connection refused"))
    _install(monkeypatch, cap)
    rc = main(["strategy", "pause", "at-v11-ho", "--root", str(_write_root(tmp_path))])
    assert rc == 2
    assert "Could not reach the manager" in capsys.readouterr().err


# ── force-exit confirmation gate (live money) ─────────────────────────────────

class _Stdin:
    def __init__(self, tty: bool):
        self._tty = tty

    def isatty(self):
        return self._tty


def test_forceexit_non_tty_without_yes_refuses(tmp_path, capsys, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap)
    monkeypatch.setattr("sys.stdin", _Stdin(tty=False))
    rc = main(["strategy", "force-exit", "at-v11-ho", "--all", "--root", str(_write_root(tmp_path))])
    assert rc == 1
    assert cap.called is False
    assert "without confirmation" in capsys.readouterr().err


def test_forceexit_yes_bypasses_and_posts_close_all(tmp_path, capsys, monkeypatch):
    cap = _Capture(body=_FE_OK)
    _install(monkeypatch, cap)
    monkeypatch.setattr("sys.stdin", _Stdin(tty=False))  # --yes works even non-interactively
    rc = main(["strategy", "force-exit", "at-v11-ho", "--all", "--yes", "--root", str(_write_root(tmp_path))])
    assert rc == 0
    assert cap.req.full_url.endswith("/api/v1/strategies/at_v11_ho_binance_nt/forceexit")
    assert _body(cap.req) == {"tradeid": "all"}
    assert "ENQUEUED" in capsys.readouterr().out


def test_forceexit_close_all_requires_close_all_token(tmp_path, capsys, monkeypatch):
    # F1: typing the alias must NOT confirm a close-all — the scope token is
    # CLOSE-ALL, so a scope-blind alias retype is rejected and nothing is sent.
    cap = _Capture(body=_FE_OK)
    _install(monkeypatch, cap)
    monkeypatch.setattr("sys.stdin", _Stdin(tty=True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "at-v11-ho")
    rc = main(["strategy", "force-exit", "at-v11-ho", "--all", "--root", str(_write_root(tmp_path))])
    assert rc == 1 and cap.called is False
    assert "did not match" in capsys.readouterr().err


def test_forceexit_close_all_token_match_posts(tmp_path, monkeypatch):
    cap = _Capture(body=_FE_OK)
    _install(monkeypatch, cap)
    monkeypatch.setattr("sys.stdin", _Stdin(tty=True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "CLOSE-ALL")
    rc = main(["strategy", "force-exit", "at-v11-ho", "--all", "--root", str(_write_root(tmp_path))])
    assert rc == 0 and cap.called is True


def test_forceexit_single_trade_confirms_with_alias(tmp_path, monkeypatch):
    cap = _Capture(body=_FE_OK)
    _install(monkeypatch, cap)
    monkeypatch.setattr("sys.stdin", _Stdin(tty=True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "at-v11-ho")
    rc = main(["strategy", "force-exit", "at-v11-ho", "--tradeid", "7", "--root", str(_write_root(tmp_path))])
    assert rc == 0 and cap.called is True


def test_forceexit_tradeid_all_is_rejected(tmp_path, capsys, monkeypatch):
    # F1 CRITICAL: --tradeid all must NOT become a CLOSE_ALL. It is rejected at
    # the CLI before any network call.
    cap = _Capture(body=_FE_OK)
    _install(monkeypatch, cap)
    rc = main(["strategy", "force-exit", "at-v11-ho", "--tradeid", "all", "--yes",
               "--root", str(_write_root(tmp_path))])
    assert rc == 1 and cap.called is False
    assert "positive integer" in capsys.readouterr().err


def test_forceexit_tradeid_non_int_rejected(tmp_path, capsys, monkeypatch):
    cap = _Capture(body=_FE_OK)
    _install(monkeypatch, cap)
    rc = main(["strategy", "force-exit", "at-v11-ho", "--tradeid", "0", "--yes",
               "--root", str(_write_root(tmp_path))])
    assert rc == 1 and cap.called is False


def test_forceexit_typed_confirmation_mismatch_aborts(tmp_path, capsys, monkeypatch):
    cap = _Capture(body=_FE_OK)
    _install(monkeypatch, cap)
    monkeypatch.setattr("sys.stdin", _Stdin(tty=True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "wrong")
    rc = main(["strategy", "force-exit", "at-v11-ho", "--tradeid", "5", "--root", str(_write_root(tmp_path))])
    assert rc == 1
    assert cap.called is False
    assert "did not match" in capsys.readouterr().err


def test_forceexit_deduped_response_renders_note(tmp_path, capsys, monkeypatch):
    # The manager returns deduped=true when the command matched an in-flight one
    # within the 5s idempotency window; the operator must see it wasn't re-sent.
    cap = _Capture(body=b'{"command":{"command_id":7,"deduped":true}}')
    _install(monkeypatch, cap)
    rc = main(["strategy", "force-exit", "at-v11-ho", "--all", "--yes", "--root", str(_write_root(tmp_path))])
    out = capsys.readouterr().out
    assert rc == 0
    assert "not re-sent" in out and "command 7" in out


def test_forceexit_tradeid_body_with_symbol(tmp_path, monkeypatch):
    cap = _Capture(body=_FE_OK)
    _install(monkeypatch, cap)
    main(["strategy", "force-exit", "at-v11-ho", "--tradeid", "42", "--symbol", "btcusdt",
          "--yes", "--root", str(_write_root(tmp_path))])
    assert _body(cap.req) == {"tradeid": "42", "symbol": "BTCUSDT"}


def test_forceexit_200_without_command_id_is_failure(tmp_path, capsys, monkeypatch):
    # F5: a 2xx body that does not confirm a queued command_id must NOT read as
    # success on the live-money verb.
    cap = _Capture(body=b'{"result":"weird","command":{}}')
    _install(monkeypatch, cap)
    rc = main(["strategy", "force-exit", "at-v11-ho", "--all", "--yes", "--root", str(_write_root(tmp_path))])
    assert rc == 2
    assert "no command id" in capsys.readouterr().err


def test_forceexit_scope_is_mutually_exclusive_and_required(tmp_path, monkeypatch):
    _install(monkeypatch, _Capture())
    root = str(_write_root(tmp_path))
    # neither --all nor --tradeid → argparse error (exit 2)
    with pytest.raises(SystemExit):
        main(["strategy", "force-exit", "at-v11-ho", "--root", root])
    # both → argparse error
    with pytest.raises(SystemExit):
        main(["strategy", "force-exit", "at-v11-ho", "--all", "--tradeid", "1", "--root", root])


# ── F2: client-side sid/container validation; F6: timeout; CR7: no container ──

def test_malformed_strategy_id_label_rejected_locally(tmp_path, capsys, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap)
    d = tmp_path / "strategies.d"
    d.mkdir()
    (d / "bad.yml").write_text(_overlay("has a space", "nt-v3-bad"))
    rc = main(["strategy", "pause", "bad", "--root", str(tmp_path)])
    assert rc == 1 and cap.called is False
    assert "malformed nautilus.strategy_id" in capsys.readouterr().err


def test_malformed_container_name_rejected_locally(tmp_path, capsys, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap)
    d = tmp_path / "strategies.d"
    d.mkdir()
    (d / "badc.yml").write_text(_overlay("ok_sid", "nt-v3-bad/escape"))
    rc = main(["strategy", "restart", "badc", "--root", str(tmp_path)])
    assert rc == 1 and cap.called is False
    assert "malformed container_name" in capsys.readouterr().err


def test_restart_without_container_is_untargetable(tmp_path, capsys, monkeypatch):
    cap = _Capture()
    _install(monkeypatch, cap)
    d = tmp_path / "strategies.d"
    d.mkdir()
    (d / "noc.yml").write_text(textwrap.dedent("""\
        services:
          noc:
            command: python -m run
            labels:
              nautilus.strategy_id: "noc_sid"
    """))
    rc = main(["strategy", "restart", "noc", "--root", str(tmp_path)])
    assert rc == 1 and cap.called is False
    assert "no container_name" in capsys.readouterr().err


def test_read_timeout_maps_to_exit_2(tmp_path, capsys, monkeypatch):
    # F6: a bare TimeoutError (urllib read timeout) maps to a system error.
    cap = _Capture(raise_exc=TimeoutError("timed out"))
    _install(monkeypatch, cap)
    rc = main(["strategy", "pause", "at-v11-ho", "--root", str(_write_root(tmp_path))])
    assert rc == 2
    assert "did not respond" in capsys.readouterr().err


# ── registration ──────────────────────────────────────────────────────────────

def test_all_nine_verbs_registered():
    # B+-1: the full strategy lifecycle surface (3 from B + 6 from B+).
    parser = build_parser()
    strat = next(
        a.choices["strategy"] for a in parser._actions
        if hasattr(a, "choices") and a.choices and "strategy" in a.choices
    )
    verbs = next(a.choices for a in strat._actions if hasattr(a, "choices") and a.choices)
    for v in ("new", "validate", "deploy", "restart", "pause", "resume", "logs", "force-exit", "status"):
        assert v in verbs, f"missing verb {v}"


# ── small helper: a file-like for HTTPError bodies ────────────────────────────

class _BytesFp:
    def __init__(self, data: bytes):
        self._data = data

    def read(self):
        return self._data

    def close(self):
        pass
