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
    assert "NOT IN ('recon_adopt', 'force_exit', 'rebind_position_identity')" in body, (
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


# ── 3f backstop: no-consumer sweep for LEASE-FREE processing force_exit ──────
# (behavioral coverage in NT-V3 tests/test_command_projection_pg.py::test_3f_*)

def test_reaper_no_consumer_sweep_present():
    src = COMMANDS.read_text(encoding="utf-8")
    assert "def _sweep_no_consumer(" in src, (
        "the 3f processing-age backstop must exist (force_exit is claimed "
        "lease-free, so the lease sweeps never touch it)"
    )
    # Targets exactly the lease-free processing signature the bridge leaves behind.
    assert "lease_expires_ts IS NULL" in src
    assert "PROCESSING_NO_CONSUMER_SECS" in src
    # Terminal outcome + operator-facing stage.
    assert "manual_action_required" in src
    assert "'no_consumer'" in src or "\"no_consumer\"" in src
    # Runs in its OWN transaction so a missing init-49 column can't abort the
    # lease/stale sweeps (a failed statement aborts the whole PG tx).
    assert "_sweep_no_consumer(db2" in src


def test_no_consumer_threshold_exceeds_inflight_close_window():
    # Must exceed a legit in-flight close→fill→PositionClosed→projection cycle so
    # a normal force_exit is never false-flagged (and >> the 120s reaper interval).
    src = COMMANDS.read_text(encoding="utf-8")
    assert "PROCESSING_NO_CONSUMER_SECS = 300" in src


def test_every_generic_reaper_path_excludes_identity_repair_commands():
    """Repair commands are capability records owned only by their executor."""
    reaper = _func_body(COMMANDS, "def _run_command_reaper(")
    no_consumer = _func_body(COMMANDS, "def _sweep_no_consumer(")
    exclusion = "lower(command) <> 'rebind_position_identity'"

    # Two expired-processing selectors, two corresponding UPDATEs, and the
    # stale-pending selector/update must all be unable to select the repair verb.
    assert reaper.count(exclusion) >= 6
    # The independent lease-free/no-consumer transaction must also exclude it
    # in both discovery and the guarded per-row UPDATE.
    assert no_consumer.count(exclusion) >= 2


def test_generic_sdk_and_manager_share_identity_repair_ownership_boundary():
    sdk = _func_body(CLIENT, "def check_commands(")
    reaper = _func_body(COMMANDS, "def _run_command_reaper(")

    assert (
        "lower(command) NOT IN "
        "('recon_adopt', 'force_exit', 'rebind_position_identity')"
        in sdk
    )
    assert "lower(command) <> 'rebind_position_identity'" in reaper


# ── F2: the close order MUST carry the cmd:<id> tag (load-bearing correlation) ──
# A full behavioural test needs nautilus_trader + a mocked order_factory/instrument
# (impractical in this suite); this structural gate locks the single load-bearing
# line so a regression that drops/changes the tag fails CI. If that tag is lost,
# every force_exit becomes uncorrelatable and rots to manual_action_required.

def test_close_order_builder_tags_cmd_id():
    body = _func_body(CLIENT, "def _submit_close_via_pg(")
    assert '_close_tags.append(f"cmd:{command_id}")' in body
    assert 'order_kwargs["tags"] = _close_tags' in body, (
        "the close order builder must tag the order cmd:<command_id> — the "
        "load-bearing correlation link for the CommandProjection"
    )
    # Conditional on command_id so an autonomous (untagged) close carries no tag.
    assert "if command_id is not None:" in body
