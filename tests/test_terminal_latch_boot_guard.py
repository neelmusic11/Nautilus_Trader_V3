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
        "strategy_terminal_kill_latch" in sql and "FOR UPDATE" in sql
        for sql in conn.sql
    )


def test_boot_latch_lookup_treats_malformed_version_as_pause() -> None:
    client = NautilusUIClient(strategy_id="strategy_1", display_name="S1")

    assert client._terminal_latch_requires_pause(_BootConn(("NOT_KILLED", 0))) is True


def test_terminal_latch_existing_table_rejects_cascade_fk_lookalike() -> None:
    sql = (ROOT / "postgres" / "init" / "56_terminal_kill_latch.sql").read_text(encoding="utf-8")

    assert "c.confdeltype = 'r'" in sql
    assert "confdeltype = 'c'" not in sql


def test_strategy_boot_has_latch_select_but_no_latch_mutation_grants() -> None:
    sql = (ROOT / "postgres" / "init" / "56_terminal_kill_latch.sql").read_text(encoding="utf-8")

    revoke = "REVOKE ALL ON strategy_terminal_kill_latch FROM strategy_user;"
    grant = "GRANT SELECT ON strategy_terminal_kill_latch TO strategy_user;"
    assert revoke in sql
    assert grant in sql
    assert sql.index(revoke) < sql.index(grant)
    for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
        assert f"GRANT {privilege} ON strategy_terminal_kill_latch TO strategy_user;" not in sql
