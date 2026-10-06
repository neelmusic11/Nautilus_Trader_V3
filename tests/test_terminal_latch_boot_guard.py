"""Regression contracts for terminal latch enforcement during strategy boot."""
from __future__ import annotations

from pathlib import Path

from nui.sdk.client import NautilusUIClient


ROOT = Path(__file__).resolve().parents[1]


class _Cursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _BootConn:
    def __init__(self, latch_row):
        self.latch_row = latch_row
        self.sql: list[str] = []

    def execute(self, sql, _params=()):
        self.sql.append(sql)
        if "strategy_terminal_kill_latch" in sql:
            return _Cursor(self.latch_row)
        return _Cursor(None)


def test_boot_race_after_docker_restart_fails_closed_when_kill_commits() -> None:
    """A kill that commits after Docker's POST but before SDK boot keeps entries paused."""
    client = NautilusUIClient(strategy_id="strategy_1", display_name="S1")
    conn = _BootConn(("KILLED", 2))

    assert client._terminal_latch_requires_pause(conn, lock=True) is True
    assert any(
        "read_strategy_terminal_kill_latch_for_boot" in sql
        for sql in conn.sql
    )


def test_boot_latch_lookup_treats_malformed_version_as_pause() -> None:
    client = NautilusUIClient(strategy_id="strategy_1", display_name="S1")

    assert client._terminal_latch_requires_pause(_BootConn(("NOT_KILLED", 0))) is True


def test_terminal_latch_existing_table_rejects_cascade_fk_lookalike() -> None:
    sql = (ROOT / "postgres" / "init" / "56_terminal_kill_latch.sql").read_text(encoding="utf-8")

    assert "c.confdeltype = 'r'" in sql
    assert "confdeltype = 'c'" not in sql


def test_boot_latch_reader_is_secure_definer_and_strategy_user_is_execute_only() -> None:
    sql = (ROOT / "postgres" / "init" / "56_terminal_kill_latch.sql").read_text(encoding="utf-8")
    sdk = (ROOT / "nui" / "sdk" / "client.py").read_text(encoding="utf-8")

    function = "public.read_strategy_terminal_kill_latch_for_boot(TEXT)"
    assert "SECURITY DEFINER" in sql
    assert "SET search_path = pg_catalog, pg_temp" in sql
    assert "SET search_path = pg_catalog, public" not in sql
    assert "PERFORM 1\n      FROM public.strategies" in sql
    assert "FROM public.strategy_terminal_kill_latch" in sql
    assert "FOR UPDATE" in sql
    assert f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC;" in sql
    assert f"GRANT EXECUTE ON FUNCTION {function} TO strategy_user;" in sql
    assert "GRANT SELECT ON strategy_terminal_kill_latch TO strategy_user;" not in sql
    assert "read_strategy_terminal_kill_latch_for_boot(?)" in sdk

    table_revoke = "REVOKE ALL ON strategy_terminal_kill_latch FROM strategy_user;"
    assert table_revoke in sql
    for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
        assert f"GRANT {privilege} ON strategy_terminal_kill_latch TO strategy_user;" not in sql
