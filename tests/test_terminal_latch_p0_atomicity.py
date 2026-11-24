"""P0 regression contracts for terminal-latch reactivation paths."""
from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_manager_reactivation_queue_holds_parent_and_latch_locks() -> None:
    source = (ROOT / "nui" / "manager" / "commands.py").read_text(encoding="utf-8")

    assert "require_terminal_latch_reset: bool = False" in source
    assert "SELECT id FROM strategies WHERE id=? FOR UPDATE" in source
    assert (
        "SELECT state, version FROM strategy_terminal_kill_latch "
        "WHERE strategy_id=? FOR UPDATE"
    ) in source
    assert "terminal KILLED/UNKNOWN state; reactivation blocked" in source


def test_manager_generic_reactivation_actions_use_atomic_latch_guard() -> None:
    router = (ROOT / "nui" / "manager" / "routers" / "strategies_2.py").read_text(encoding="utf-8")

    assert "_REACTIVATION_DURABLE_ACTIONS" in router
    assert "require_terminal_latch_reset=action in _REACTIVATION_DURABLE_ACTIONS" in router
    assert "require_terminal_latch_reset=True" in router


def test_telegram_resume_queues_under_the_same_terminal_latch_lock() -> None:
    writer = (ROOT / "ops" / "telegram-relay" / "commands_writer.py").read_text(encoding="utf-8")
    bot = (ROOT / "ops" / "telegram-relay" / "bot_handler.py").read_text(encoding="utf-8")

    assert "def write_reactivation_command(" in writer
    assert "SELECT id FROM strategies WHERE id=%s FOR UPDATE" in writer
    assert "WHERE strategy_id=%s FOR UPDATE" in writer
    assert "_cw.write_reactivation_command(sid, \"resume\", {})" in bot


def test_reactivation_writers_seed_missing_not_killed_latch_under_lock() -> None:
    manager = (ROOT / "nui" / "manager" / "commands.py").read_text(
        encoding="utf-8"
    )
    relay = (ROOT / "ops" / "telegram-relay" / "commands_writer.py").read_text(
        encoding="utf-8"
    )

    for source in (manager, relay):
        guarded = source.split("if require_terminal_latch_reset:", 1)[1]
        assert "if latch is None:" in guarded
        assert "INSERT INTO strategy_terminal_kill_latch" in guarded
        assert "'NOT_KILLED'" in guarded
        assert "reactivation_baseline" in guarded


def test_graceful_strategy_restart_never_queues_an_unguarded_stop() -> None:
    bot = (ROOT / "ops" / "telegram-relay" / "bot_handler.py").read_text(encoding="utf-8")

    assert "_cw.write_command, strategy_id, \"stop\"" not in bot
    assert "_q.restart_strategy_with_baseline" in bot


def test_terminal_latch_state_constraint_is_exact_not_substring_matched() -> None:
    sql = (ROOT / "postgres" / "init" / "56_terminal_kill_latch.sql").read_text(encoding="utf-8")

    assert "pg_get_constraintdef(c.oid) IN (" in sql
    assert "LIKE '%KILLED%'" not in sql
    assert "LIKE '%NOT_KILLED%'" not in sql
    assert "CHECK ((state = ANY (ARRAY[''KILLED''::text, ''NOT_KILLED''::text])))" in sql
