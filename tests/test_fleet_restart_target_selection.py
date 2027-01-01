"""Behavioural coverage for fleet-restart target selection.

The tests replace Docker with a PATH-local stub.  They must never require a
Docker daemon because this script is a production operator control.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "fleet-restart.sh"


def _run_fleet_restart(
    tmp_path: Path,
    *args: str,
    ps_output: str = "",
    states: str = "",
    state_sequences: str = "",
):
    """Run the real shell script against a deterministic Docker command stub."""
    if "--rate-aware" in args:
        raise ValueError("--rate-aware requires external probes outside target selection")
    bin_dir = tmp_path / "bin"
    if os.pathsep in str(bin_dir):
        raise ValueError("temporary bin must be a single PATH entry")
    bin_dir.mkdir()
    for name in ("awk", "bash", "dirname", "grep", "sleep", "sort", "tr", "wc"):
        (bin_dir / name).symlink_to(Path("/usr/bin") / name)
    calls = tmp_path / "docker.calls"
    docker = bin_dir / "docker"
    docker.write_text(
        """#!/usr/bin/bash
set -eu
printf '%s\\n' "$*" >> "$DOCKER_CALL_LOG"

if [[ "$1" == "ps" ]]; then
  printf '%s' "${DOCKER_PS_OUTPUT:-}"
  exit 0
fi

if [[ "$1" == "inspect" ]]; then
  name="$2"
  format="$*"
  state="$(printf '%s\\n' "${DOCKER_STATES:-}" | awk -F= -v name="$name" '$1 == name { print $2; exit }')"
  if [[ "$format" == *'{{.State.Running}}'* ]]; then
    sequence="$(printf '%s\\n' "${DOCKER_STATE_SEQUENCES:-}" | awk -F= -v name="$name" '$1 == name { print $2; exit }')"
    if [[ -n "$sequence" ]]; then
      inspect_count="$(grep -F "inspect $name --format {{.State.Running}}" "$DOCKER_CALL_LOG" | wc -l | tr -d '[:space:]')"
      IFS=',' read -r -a sequence_states <<< "$sequence"
      sequence_index=$((inspect_count - 1))
      if [[ "$sequence_index" -ge "${#sequence_states[@]}" ]]; then
        sequence_index=$((${#sequence_states[@]} - 1))
      fi
      state="${sequence_states[$sequence_index]}"
    fi
    printf '%s\\n' "${state:-false}"
  elif [[ "$format" == *'{{.State.Health.Status}}'* ]]; then
    printf '%s\\n' healthy
  elif [[ "$format" == *'com.docker.compose.service'* ]]; then
    printf '%s\\n' strategy
  fi
  exit 0
fi

if [[ "$1" == "restart" || "$1" == "exec" || "$1" == "compose" ]]; then
  exit 0
fi

echo "unexpected docker invocation: $*" >&2
exit 99
""",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    # --recreate scans for overlays relative to BASH_SOURCE, not the cwd.
    script = tmp_path / "scripts" / SCRIPT.name
    script.parent.mkdir()
    script.write_bytes(SCRIPT.read_bytes())
    env = {
        "PATH": str(bin_dir),
        "DOCKER_HOST": "unix:///dev/null",
        "DOCKER_CALL_LOG": str(calls),
        "DOCKER_PS_OUTPUT": ps_output,
        "DOCKER_STATES": states,
        "DOCKER_STATE_SEQUENCES": state_sequences,
        "FLEET_RESTART_GAP_SECS": "0",
        "FLEET_RESTART_FIRST_SETTLE": "0",
        "FLEET_RESTART_HEALTH_TIMEOUT": "1",
    }
    result = subprocess.run(
        [str(bin_dir / "bash"), str(script), *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    return result, calls.read_text(encoding="utf-8") if calls.exists() else ""


def test_fleet_fixture_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/untrusted")
    monkeypatch.setenv("BASH_ENV", "/untrusted/profile")
    monkeypatch.setenv("DOCKER_HOST", "unix:///untrusted")
    monkeypatch.setenv("FLEET_RESTART_RATE_MAX_WAIT", "999")
    with patch.object(subprocess, "run") as run:
        _run_fleet_restart(tmp_path)

    options = run.call_args.kwargs
    bin_dir = tmp_path / "bin"
    assert options["env"] == {
        "PATH": str(bin_dir),
        "DOCKER_HOST": "unix:///dev/null",
        "DOCKER_CALL_LOG": str(tmp_path / "docker.calls"),
        "DOCKER_PS_OUTPUT": "",
        "DOCKER_STATES": "",
        "DOCKER_STATE_SEQUENCES": "",
        "FLEET_RESTART_GAP_SECS": "0",
        "FLEET_RESTART_FIRST_SETTLE": "0",
        "FLEET_RESTART_HEALTH_TIMEOUT": "1",
    }
    tools = {"awk", "bash", "dirname", "grep", "sleep", "sort", "tr", "wc"}
    assert {p.name for p in bin_dir.iterdir()} == tools | {"docker"}
    for name in tools:
        assert (bin_dir / name).readlink() == Path("/usr/bin") / name
    assert not (bin_dir / "docker").is_symlink()
    assert Path(options["cwd"]) == tmp_path
    # --recreate discovers overlays relative to the script, regardless of cwd.
    script = tmp_path / "scripts" / SCRIPT.name
    assert str(script) in run.call_args.args[0]
    assert script.read_bytes() == SCRIPT.read_bytes()


def test_fleet_fixture_isolation_rejects_path_separator(tmp_path):
    unsafe = tmp_path / "unsafe:bin"
    unsafe.mkdir()
    with patch.object(subprocess, "run") as run, pytest.raises(ValueError, match="PATH"):
        _run_fleet_restart(unsafe)
    run.assert_not_called()


def test_fleet_fixture_isolation_rejects_rate_probes(tmp_path):
    with patch.object(subprocess, "run") as run, pytest.raises(ValueError, match="--rate-aware"):
        _run_fleet_restart(tmp_path, "--rate-aware")
    run.assert_not_called()


def test_default_discovery_uses_running_only_docker_ps_and_restarts_running_strategy(tmp_path):
    result, calls = _run_fleet_restart(
        tmp_path,
        ps_output="nt-v3-running-strategy\n",
        states="nt-v3-running-strategy=true",
    )

    assert result.returncode == 0, result.stderr
    assert "ps --filter label=nautilus.monitor=true --format {{.Names}}" in calls
    assert "ps -a" not in calls
    assert "restart nt-v3-running-strategy" in calls


def test_default_discovery_skips_container_that_stops_before_actuation(tmp_path):
    result, calls = _run_fleet_restart(
        tmp_path,
        ps_output="nt-v3-raced-to-stopped\n",
        states="nt-v3-raced-to-stopped=false",
    )

    assert result.returncode == 0, result.stderr
    assert "restart nt-v3-raced-to-stopped" not in calls


def test_default_discovery_skips_later_target_that_stops_during_restart_gap(tmp_path):
    result, calls = _run_fleet_restart(
        tmp_path,
        ps_output="nt-v3-first-strategy\nnt-v3-later-strategy\n",
        states="nt-v3-first-strategy=true",
        state_sequences="nt-v3-later-strategy=true,false",
    )

    assert result.returncode == 0, result.stderr
    assert calls.count("inspect nt-v3-later-strategy --format {{.State.Running}}") == 2
    assert "restart nt-v3-first-strategy" in calls
    assert "restart nt-v3-later-strategy" not in calls


def test_explicit_stopped_target_is_refused_without_start_confirmation(tmp_path):
    result, calls = _run_fleet_restart(
        tmp_path,
        "nt-v3-stopped-strategy",
        states="nt-v3-stopped-strategy=false",
    )

    assert result.returncode != 0
    assert "stopped" in result.stderr.lower()
    assert "restart nt-v3-stopped-strategy" not in calls


def test_all_explicit_targets_are_inspected_before_stopped_target_is_refused(tmp_path):
    result, calls = _run_fleet_restart(
        tmp_path,
        "nt-v3-running-strategy",
        "nt-v3-stopped-strategy",
        states="nt-v3-running-strategy=true\nnt-v3-stopped-strategy=false",
    )

    assert result.returncode != 0
    assert "inspect nt-v3-running-strategy --format {{.State.Running}}" in calls
    assert "inspect nt-v3-stopped-strategy --format {{.State.Running}}" in calls
    assert "restart nt-v3-running-strategy" not in calls


def test_include_stopped_without_confirmation_fails_before_any_docker_call(tmp_path):
    result, calls = _run_fleet_restart(tmp_path, "--include-stopped")

    assert result.returncode != 0
    assert "confirm" in result.stderr.lower()
    assert calls == ""


def test_confirmed_stopped_target_is_listed_before_it_is_restarted(tmp_path):
    target = "nt-v3-stopped-strategy"
    result, calls = _run_fleet_restart(
        tmp_path,
        "--include-stopped",
        "--confirm-start-stopped",
        target,
        states=f"{target}=false",
    )

    assert result.returncode == 0, result.stderr
    assert target in result.stdout
    assert "restart " + target in calls


def test_confirmed_discovery_includes_stopped_labeled_strategy(tmp_path):
    target = "nt-v3-stopped-strategy"
    result, calls = _run_fleet_restart(
        tmp_path,
        "--include-stopped",
        "--confirm-start-stopped",
        ps_output=target + "\n",
        states=f"{target}=false",
    )

    assert result.returncode == 0, result.stderr
    assert "ps -a --filter label=nautilus.monitor=true" in calls
    assert "restart " + target in calls


def test_recreate_refuses_stopped_explicit_target_without_both_flags(tmp_path):
    result, calls = _run_fleet_restart(
        tmp_path,
        "--recreate",
        "nt-v3-stopped-strategy",
        states="nt-v3-stopped-strategy=false",
    )

    assert result.returncode != 0
    assert "compose" not in calls


def test_recreate_starts_stopped_explicit_target_only_after_both_flags(tmp_path):
    target = "nt-v3-stopped-strategy"
    result, calls = _run_fleet_restart(
        tmp_path,
        "--recreate",
        "--include-stopped",
        "--confirm-start-stopped",
        target,
        states=f"{target}=false",
    )

    assert result.returncode == 0, result.stderr
    assert target in result.stdout
    assert "compose " in calls


def test_recreate_refuses_target_that_stops_after_initial_inspection(tmp_path):
    target = "nt-v3-raced-to-stopped"
    result, calls = _run_fleet_restart(
        tmp_path,
        "--recreate",
        target,
        state_sequences=f"{target}=true,false",
    )

    assert result.returncode != 0
    assert calls.count(f"inspect {target} --format {{{{.State.Running}}}}") == 2
    assert "compose " not in calls
