"""Canonical fix 2026-06-16 — force_exit routing + C1 stale-pending backstop.

Forensics: docs/sys_docs/_forensics/2026-06-16/
FINDING_force_exit_bridge_silent_noop_drift.md

force_exit is BRIDGE-EXCLUSIVE: the in-process NUIBridgeActor claims and executes
it (resolving the strategy from the NT cache, on the node loop). The SDK command
poller — a foreign daemon thread, the wrong place to submit orders and a single
point of failure — must NOT claim force_exit. And the manager command reaper must
fail rows stuck 'pending' (no consumer ever claimed) so a force_exit can never
silently rot when the strategy/poller is down.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "nui" / "sdk" / "client.py"
COMMANDS = ROOT / "nui" / "manager" / "commands.py"


def _func_body(path: Path, sig: str) -> str:
    src = path.read_text(encoding="utf-8")
    i = src.index(sig)
    nxt = src.find("\n    def ", i + len(sig))
    return src[i: nxt if nxt != -1 else len(src)]


# ── SDK must EXCLUDE force_exit from its claim (bridge is sole claimer) ──────

def test_sdk_check_commands_excludes_force_exit():
    body = _func_body(CLIENT, "def check_commands(")
    assert "NOT IN ('recon_adopt', 'force_exit')" in body, (
        "SDK check_commands must exclude force_exit so the bridge is the sole "
        "claimer (the SDK daemon thread is the wrong place to submit exits)"
    )
    # Still an atomic claim.
    assert "RETURNING" in body and (
        "status = 'pending'" in body or "status='pending'" in body
    )


# ── C1 backstop: reaper fails rows stuck 'pending' (no consumer) ────────────

def test_reaper_fails_stale_pending_rows():
    body = _func_body(COMMANDS, "def _run_command_reaper(")
    assert "STALE_PENDING_SECS" in body, "reaper must define a stale-pending threshold"
    assert "no_consumer_claimed_timeout" in body, (
        "stale pending rows must be failed with a clear reason"
    )
    # The sweep targets pending rows, not just processing.
    assert "status='pending'" in body or "status = 'pending'" in body
    # Threshold must be comfortably larger than the bridge 30s safety poll.
    assert "STALE_PENDING_SECS = 180" in body


def test_stale_pending_threshold_exceeds_bridge_poll_interval():
    # Guards against false-failing an in-flight row: threshold must exceed the
    # 30s bridge safety poll AND the 120s reaper interval headroom.
    body = _func_body(COMMANDS, "def _run_command_reaper(")
    assert "STALE_PENDING_SECS = 180" in body
    assert "INTERVAL    = 120" in body or "INTERVAL = 120" in body
