"""A4.T6 — health-monitor RX-6 supervisor scan regression suite.

Gates that ops/health-monitor/health_monitor.py's new check function:

1. Parses the supervisor log line format produced by
   Nautilus_Strategies/strategies/run.py with the exact regex.
2. Ignores lines that don't match (random container output must not alert).
3. Picks the MAX within_60s across multiple log lines for a single alias.
4. Returns multiple aliases when several strategies share a container output
   stream (unusual but possible if logs are aggregated).
5. The module exposes the cooldown constant + state dict so the main-loop
   wiring can suppress repeats.
6. The cadence wiring + check function reference exist in main().

Negative-path verified by reverting:
  - the regex within_60s token (gate 1 fires)
  - the `if m > prev:` max-tracking (gate 3 fires)
  - the `_INTERNAL_RESTART_COOLDOWN_SECS` constant (gate 5 fires)
  - the `check_strategy_internal_restarts(client)` main-loop call (gate 6 fires)
"""

from __future__ import annotations

import importlib.util
import re
import sys
import types
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
HM_PATH = REPO_ROOT / "ops" / "health-monitor" / "health_monitor.py"


def _load_health_monitor():
    """Load health_monitor.py with the heavy deps stubbed so we can unit-test
    the pure-Python helpers without docker / psycopg2 / redis / requests."""
    if "docker" not in sys.modules:
        docker_stub = types.ModuleType("docker")
        docker_stub.DockerClient = type("DockerClient", (), {})
        docker_stub.from_env = lambda: None
        errors_stub = types.ModuleType("docker.errors")
        errors_stub.NotFound = type("NotFound", (Exception,), {})
        docker_stub.errors = errors_stub
        sys.modules["docker"] = docker_stub
        sys.modules["docker.errors"] = errors_stub
    for name in ("psycopg2", "redis", "requests"):
        if name not in sys.modules:
            sys.modules[name] = types.ModuleType(name)
    # redis needs a Redis attribute for type hint resolution
    sys.modules["redis"].Redis = type("Redis", (), {})

    spec = importlib.util.spec_from_file_location(
        "nt_v3_health_monitor_a4t6", HM_PATH
    )
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def hm():
    return _load_health_monitor()


# -- Gate 1: regex parses canonical supervisor line --------------------------

def test_scan_parses_canonical_supervisor_line(hm):
    text = (
        "2026-05-30 13:05:21.123 INFO [supervisor] strategy=s6_at_v11_ho_binance_nt "
        "on_start_attempt=2 within_60s=2"
    )
    result = hm._scan_supervisor_lines_for_max_within_60s(text)
    assert result == {"s6_at_v11_ho_binance_nt": 2}


# -- Gate 2: random lines do not match ---------------------------------------

def test_scan_ignores_unrelated_log_lines(hm):
    text = "\n".join(
        [
            "2026-05-30 13:05:21.123 INFO [nautilus_runner] booting",
            "2026-05-30 13:05:22.000 INFO [supervisor] some unrelated text",
            "2026-05-30 13:05:23.000 WARN [bridge] connection lost",
            "[supervisor] strategy=ok on_start_attempt=1 within_60s=1",
        ]
    )
    result = hm._scan_supervisor_lines_for_max_within_60s(text)
    assert result == {"ok": 1}


# -- Gate 3: max within_60s wins for same alias ------------------------------

def test_scan_tracks_max_within_60s_per_alias(hm):
    text = "\n".join(
        [
            "[supervisor] strategy=s1 on_start_attempt=1 within_60s=1",
            "[supervisor] strategy=s1 on_start_attempt=2 within_60s=2",
            "[supervisor] strategy=s1 on_start_attempt=3 within_60s=3",
        ]
    )
    result = hm._scan_supervisor_lines_for_max_within_60s(text)
    assert result == {"s1": 3}


# -- Gate 4: multiple aliases tracked independently --------------------------

def test_scan_tracks_multiple_aliases_independently(hm):
    text = "\n".join(
        [
            "[supervisor] strategy=s1 on_start_attempt=1 within_60s=1",
            "[supervisor] strategy=s6 on_start_attempt=2 within_60s=2",
            "[supervisor] strategy=s1 on_start_attempt=2 within_60s=2",
        ]
    )
    result = hm._scan_supervisor_lines_for_max_within_60s(text)
    assert result == {"s1": 2, "s6": 2}


# -- Gate 5: module-level cooldown constant + state dict exist ---------------

def test_module_exposes_cooldown_and_state(hm):
    assert hasattr(hm, "_INTERNAL_RESTART_COOLDOWN_SECS"), (
        "cooldown constant must be module-level so override + tests can reach it"
    )
    assert isinstance(hm._INTERNAL_RESTART_COOLDOWN_SECS, int)
    assert hm._INTERNAL_RESTART_COOLDOWN_SECS > 0
    assert hasattr(hm, "_internal_restart_last_alert")
    assert isinstance(hm._internal_restart_last_alert, dict)


# -- Gate 6: main loop wiring -----------------------------------------------

def test_main_loop_invokes_supervisor_scan():
    src = HM_PATH.read_text()
    # Cadence counter introduced
    assert "internal_restart_counter" in src, "main loop must increment a counter"
    assert "INTERNAL_RESTART_EVERY" in src, "main loop must define a cadence"
    # Function call wired -- enforce an uncommented call site (catches
    # accidental comment-out via search-replace; bare-string assert would
    # match a commented-out form).
    call_re = re.compile(
        r"^(?!\s*#).*check_strategy_internal_restarts\(client\)", re.MULTILINE
    )
    assert call_re.search(src), (
        "main loop must invoke check_strategy_internal_restarts(client) "
        "in a non-commented line"
    )
    # Boot-immediate wiring
    assert "boot_immediate or internal_restart_counter" in src, (
        "scan must run boot-immediate like other 5-min checks"
    )


# -- Gate 7: regex is anchored to the supervisor prefix ----------------------

def test_regex_requires_supervisor_prefix(hm):
    # A maliciously-crafted log line that uses the same key=value tokens
    # without the [supervisor] prefix must NOT match.
    text = "strategy=s1 on_start_attempt=99 within_60s=99"
    result = hm._scan_supervisor_lines_for_max_within_60s(text)
    assert result == {}


# -- Gate 8: severity escalates at m>=3 (the self-exit boundary) ------------

def test_severity_boundary_matches_supervisor_self_exit_threshold():
    src = HM_PATH.read_text()
    # The supervisor self-exits at m>=3. The alert severity should ladder
    # from HIGH (m=1 or 2 — operator can still investigate live container)
    # to CRITICAL (m>=3 — container is about to self-exit).
    assert 'severity = "CRITICAL" if max_m >= 3 else "HIGH"' in src
