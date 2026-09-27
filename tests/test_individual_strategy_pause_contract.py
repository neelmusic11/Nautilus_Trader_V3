"""Regression tests for NT-V3 pause/resume command scope.

The contract is:

* pause/resume is universal for every runnable strategy;
* ordinary pause/resume commands require an explicit strategy target;
* `/pause_all`, `/resume_all`, and `/kill_all` are allowed only as explicit
  confirmed user commands;
* automated safety paths must not use generic user-command fan-out helpers.
"""
from __future__ import annotations

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
RELAY = REPO_ROOT / "ops" / "telegram-relay"


def _src(rel: str) -> str:
    return (REPO_ROOT / rel).read_text()


def test_user_systemwide_commands_remain_explicit_telegram_commands() -> None:
    src = _src("ops/telegram-relay/bot_handler.py")

    assert 'cmd == "/pause_all"' in src
    assert 'cmd == "/resume_all"' in src
    assert 'cmd == "/kill_all"' in src
    assert "key_prefix=\"pause_all\"" in src
    assert "key_prefix=\"resume_all\"" in src
    assert "key_prefix=\"kill_all\"" in src


def test_stop_entries_requires_strategy_target_not_implicit_all() -> None:
    src = _src("ops/telegram-relay/bot_handler.py")
    block = src.split('if cmd in ("/stop_entries", "/stopentry"):', 1)[1].split(
        'if cmd == "/resume":', 1
    )[0]

    assert 'args[0].lower() if args else "all"' not in block
    assert "Usage: /stop_entries <name>" in block
    assert 'args[0].lower() in ("all", "*", "system", "systemwide")' in block


def test_resume_requires_strategy_target_not_fleet_fanout() -> None:
    src = _src("ops/telegram-relay/bot_handler.py")
    route_block = src.split('if cmd == "/resume":', 1)[1].split(
        'if cmd in ("/mute", "/mute_warn", "/mute_info"):', 1
    )[0]
    impl_block = src.split("async def _do_resume", 1)[1].split(
        "\n    async def ", 1
    )[0]

    assert "Usage: /resume <name>" in route_block
    assert 'args[0].lower() in ("all", "*", "system", "systemwide")' in route_block
    assert "write_command_all_strategies" not in impl_block


def test_automated_pause_guard_only_uses_per_strategy_command_writer() -> None:
    src = _src("ops/telegram-relay/kill_switch_daemon.py")

    assert "write_command_all_strategies" not in src
    assert "write_kill_latched_pause(\n        breach.strategy_id" in src
    assert "No systemwide pause/force-exit commands were enqueued" in src
    assert "auto_pause_loss_guard_consec_watermark_trade_id" in src
    assert "auto_pause_loss_guard_daily_watermark_trade_id" in src


def test_all_runnable_overlays_are_pause_capable_by_contract() -> None:
    overlay_dir = REPO_ROOT / "strategies.d"
    runnable = [
        p for p in overlay_dir.glob("*.yml")
        if not any(suffix in p.name for suffix in (".shelved", ".disabled", ".example"))
    ]
    assert runnable, "expected at least one runnable strategy overlay"

    sdk = _src("nui/sdk/client.py")
    assert 'self.set_metadata("cap_pause_entries", "true")' in sdk


def test_relay_paused_status_reads_universal_pause_metadata() -> None:
    src = _src("ops/telegram-relay/bot_handler.py")
    block = src.split("def _is_paused", 1)[1].split("\ndef ", 1)[0]

    assert "key IN ('paused', 'entries_paused')" in block
    assert "CASE WHEN key='paused' THEN 0 ELSE 1 END" in block
    assert 'value in ("1", "true", "yes", "on")' in block


def test_nui_systemwide_disarm_requires_confirmation() -> None:
    src = _src("nui/manager/static/v3/components/v3_app.jsx")
    dist = _src("nui/manager/static/v3/dist/v3_app.js")

    assert "NTBus.resetKillSwitch(); }}>Disarm" not in src
    assert "NTBus.resetKillSwitch();} }, \"Disarm\")" not in dist
    assert "onDisarm={handleDisarm}" in src
    assert 'title:"Reset kill switch"' in src
    assert 'confirmWord:"RESUME ALL"' in src
    assert 'onClick={onDisarm}>Disarm' in src
    assert "if (killArmed) { setKillArmed(false); return; }" not in src


def test_kill_switch_threshold_alert_escapes_resume_placeholder() -> None:
    src = _src("ops/telegram-relay/formatter.py")

    assert "/resume &lt;name&gt;" in src
    assert "/resume <name>" not in src
