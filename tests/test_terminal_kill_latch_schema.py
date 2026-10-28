"""Schema contract for the durable terminal kill latch."""
from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "postgres" / "init" / "56_terminal_kill_latch.sql"
ROLLBACK = ROOT / "postgres" / "rollback" / "56_terminal_kill_latch.rollback.sql"


def test_terminal_kill_latch_migration_is_explicit_guarded_and_ledgered():
    sql = MIGRATION.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS strategy_terminal_kill_latch" in sql
    for column in ("strategy_id", "state", "reason", "source", "latched_at", "version"):
        assert column in sql
    assert "REFERENCES strategies(id)" in sql
    assert "'KILLED'" in sql and "'NOT_KILLED'" in sql
    assert "RAISE EXCEPTION" in sql, "existing unexpected latch state must abort the upgrade"
    assert "REVOKE ALL ON strategy_terminal_kill_latch FROM strategy_user" in sql
    assert "56_terminal_kill_latch.sql" in sql
    assert ROLLBACK.exists()


def test_init_count_is_updated_for_the_new_latched_schema_file():
    count_gate = (ROOT / "tests" / "test_init_file_count.py").read_text(encoding="utf-8")
    # 56 introduced the latch; 57 is the verified current init set after the
    # subsequent restart-drawdown and reconciliation-identity additions.
    assert "EXPECTED_COUNT = 57" in count_gate
