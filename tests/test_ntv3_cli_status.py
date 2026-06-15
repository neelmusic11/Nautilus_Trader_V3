"""Behavioural tests for `ntv3 strategy status` (BP-001 read-only runtime state).

Drives the real CLI dispatcher (no subprocess) against a temp strategies.d/.
Docker is stubbed via the `_docker_states` seam so the tests never touch a real
daemon — and the read-only contract test proves the verb only ever *reads*.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from ntv3.cli import main
from ntv3.strategy import status_strategies


def _overlay(strategy_id: str, config: str, container: str) -> str:
    return textwrap.dedent(f"""\
        services:
          {container.replace('nt-v3-', '')}:
            image: nt-v3-nautilus-runner:latest
            container_name: {container}
            command: >
              python -m run --config {config}
            labels:
              nautilus.strategy_id: "{strategy_id}"
    """)


def _write_root(tmp_path: Path) -> Path:
    d = tmp_path / "strategies.d"
    d.mkdir()
    (d / "at-v11-ho.yml").write_text(
        _overlay("at_v11_ho_binance_nt",
                 "/app/strategies/S6/at_v11_ho_nt_config.yaml", "nt-v3-at-v11-ho"))
    (d / "s4-ralli-v1.yml").write_text(
        _overlay("s4_ralli_v1_binance_nt",
                 "/app/strategies/S4/strategy_config.yaml", "nt-v3-s4-ralli-v1"))
    return tmp_path


def _running_record(name: str, health: str = "healthy", restarts: int = 0) -> dict:
    return {
        "Name": f"/{name}",
        "RestartCount": restarts,
        "State": {
            "Status": "running",
            "StartedAt": "2026-06-15T00:00:00.000000000Z",
            "Health": {"Status": health},
        },
    }


def test_status_running_and_absent(tmp_path, capsys, monkeypatch):
    root = _write_root(tmp_path)
    # at-v11-ho is running+healthy; s4 has no container (absent).
    monkeypatch.setattr(
        status_strategies, "_docker_states",
        lambda names: {"nt-v3-at-v11-ho": _running_record("nt-v3-at-v11-ho")},
    )
    rc = main(["strategy", "status", "--root", str(root)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "at-v11-ho" in out and "running" in out and "healthy" in out
    assert "s4-ralli-v1" in out and "absent" in out


def test_status_single_alias_filter(tmp_path, capsys, monkeypatch):
    root = _write_root(tmp_path)
    monkeypatch.setattr(
        status_strategies, "_docker_states",
        lambda names: {n: _running_record(n) for n in names},
    )
    rc = main(["strategy", "status", "at-v11-ho", "--root", str(root)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "at-v11-ho" in out
    assert "s4-ralli-v1" not in out


def test_status_unknown_alias_is_user_error(tmp_path, capsys, monkeypatch):
    root = _write_root(tmp_path)
    monkeypatch.setattr(status_strategies, "_docker_states", lambda names: {})
    rc = main(["strategy", "status", "nope", "--root", str(root)])
    err = capsys.readouterr().err
    assert rc == 1
    assert "No deployed overlay named 'nope'" in err


def test_status_missing_dir_is_system_error(tmp_path, capsys):
    rc = main(["strategy", "status", "--root", str(tmp_path)])
    err = capsys.readouterr().err
    assert rc == 2
    assert "No strategies.d/" in err


def test_status_docker_unavailable_degrades(tmp_path, capsys, monkeypatch):
    root = _write_root(tmp_path)
    monkeypatch.setattr(
        status_strategies, "_docker_states",
        lambda names: status_strategies.DOCKER_UNAVAILABLE,
    )
    rc = main(["strategy", "status", "--root", str(root)])
    captured = capsys.readouterr()
    assert rc == 0  # degrades, does not crash
    assert "unknown" in captured.out
    assert "Docker is not available" in captured.err


def test_status_restart_count_surfaced(tmp_path, capsys, monkeypatch):
    root = _write_root(tmp_path)
    monkeypatch.setattr(
        status_strategies, "_docker_states",
        lambda names: {
            "nt-v3-at-v11-ho": _running_record("nt-v3-at-v11-ho", restarts=7),
        },
    )
    main(["strategy", "status", "at-v11-ho", "--root", str(root)])
    out = capsys.readouterr().out
    assert "7" in out


def test_status_is_read_only_no_mutation(tmp_path, monkeypatch):
    """BP-001 contract: the only subprocess allowed is a read-only inspect."""
    import subprocess
    calls = []

    def _spy(cmd, *a, **k):  # noqa: ANN001
        calls.append(cmd)
        class _R:
            stdout = "[]"
            stderr = ""
            returncode = 0
        return _R()

    monkeypatch.setattr(subprocess, "run", _spy)
    root = _write_root(tmp_path)
    assert main(["strategy", "status", "--root", str(root)]) == 0
    # Every subprocess invoked must be a `docker inspect` — never a mutating verb.
    for cmd in calls:
        assert cmd[:2] == ["docker", "inspect"], f"non-read-only subprocess: {cmd}"


def test_fmt_uptime_handles_zero_and_bad(monkeypatch):
    # Never-started zero timestamp and garbage both render as em dash.
    assert status_strategies._fmt_uptime("0001-01-01T00:00:00Z") == "—"
    assert status_strategies._fmt_uptime("not-a-date") == "—"
    assert status_strategies._fmt_uptime(None) == "—"


# ---- daemon-down + state-label regressions (audit A1, A7) -------------------

def test_docker_daemon_down_is_unavailable_not_absent(monkeypatch):
    """A1: stopped daemon (exit 1, '[]' stdout, connect error stderr) must map
    to DOCKER_UNAVAILABLE, NOT to 'all containers absent'."""
    import subprocess

    class _R:
        returncode = 1
        stdout = "[]"
        stderr = ("Cannot connect to the Docker daemon at "
                  "unix:///var/run/docker.sock. Is the docker daemon running?")

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _R())
    result = status_strategies._docker_states(["nt-v3-at-v11-ho"])
    assert result is status_strategies.DOCKER_UNAVAILABLE


def test_docker_missing_object_is_absent_not_unavailable(monkeypatch):
    """The OTHER exit-1 case — container simply doesn't exist — must NOT be
    treated as daemon-down; it's a real 'absent' state."""
    import subprocess

    class _R:
        returncode = 1
        stdout = "[]"
        stderr = "Error: No such object: nt-v3-at-v11-ho"

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _R())
    result = status_strategies._docker_states(["nt-v3-at-v11-ho"])
    assert result == {}  # absent, reportable — not the unavailable sentinel


def test_status_daemon_down_full_cli(tmp_path, capsys, monkeypatch):
    root = _write_root(tmp_path)
    monkeypatch.setattr(
        status_strategies, "_docker_states",
        lambda names: status_strategies.DOCKER_UNAVAILABLE,
    )
    rc = main(["strategy", "status", "--root", str(root)])
    captured = capsys.readouterr()
    assert rc == 0
    assert "Docker is not available" in captured.err
    assert "absent" not in captured.out  # the A1 misreport must not appear


def test_status_timeout_distinct_message(tmp_path, capsys, monkeypatch):
    root = _write_root(tmp_path)
    monkeypatch.setattr(
        status_strategies, "_docker_states",
        lambda names: status_strategies.DOCKER_TIMEOUT,
    )
    rc = main(["strategy", "status", "--root", str(root)])
    captured = capsys.readouterr()
    assert rc == 0
    assert "did not respond within 15 seconds" in captured.err


def test_status_restarting_shows_health():
    """A7: a crash-looping (restarting) container must still surface health."""
    rec = {
        "Name": "/nt-v3-x",
        "RestartCount": 12,
        "State": {"Status": "restarting", "Health": {"Status": "unhealthy"}},
    }
    rt = status_strategies._row_runtime(rec)
    assert rt["state"] == "restarting"
    assert rt["health"] == "unhealthy"  # not blanked
    assert rt["restarts"] == "12"


def test_status_paused_shows_health():
    """A7: a paused container is live-ish — health must surface, not blank."""
    rec = {
        "Name": "/nt-v3-x",
        "RestartCount": 0,
        "State": {"Status": "paused", "Health": {"Status": "healthy"}},
    }
    rt = status_strategies._row_runtime(rec)
    assert rt["state"] == "paused"
    assert rt["health"] == "healthy"


def test_status_exited_blanks_stale_health():
    rec = {
        "Name": "/nt-v3-x",
        "RestartCount": 0,
        "State": {"Status": "exited", "Health": {"Status": "unhealthy"}},
    }
    rt = status_strategies._row_runtime(rec)
    assert rt["state"] == "exited"
    assert rt["health"] == "—"  # stale health hidden for cleanly-stopped


def test_status_unexpected_error_is_guarded(tmp_path, capsys, monkeypatch):
    """SF-4: an unanticipated error becomes a plain system error, not a
    traceback."""
    root = _write_root(tmp_path)

    def _boom(*a, **k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(status_strategies, "_docker_states", _boom)
    rc = main(["strategy", "status", "--root", str(root)])
    err = capsys.readouterr().err
    assert rc == 2
    assert "unexpected error occurred" in err
    assert "RuntimeError" in err


def test_docker_argv_uses_terminator(monkeypatch):
    """L-7: a `-`-leading container name must reach docker as a name (after
    `--`), never be parsed as a flag."""
    import subprocess
    seen = {}

    class _R:
        returncode = 0
        stdout = "[]"
        stderr = ""

    def _spy(cmd, *a, **k):  # noqa: ANN001
        seen["cmd"] = cmd
        return _R()

    monkeypatch.setattr(subprocess, "run", _spy)
    status_strategies._docker_states(["--format=evil", "nt-v3-x"])
    assert "--" in seen["cmd"]
    assert seen["cmd"].index("--") < seen["cmd"].index("--format=evil")
