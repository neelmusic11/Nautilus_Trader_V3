"""Terminal kill-state lookup must distinguish safe, unsafe, and unknown."""
from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


def _daemon():
    sys.modules.pop("kill_switch_daemon", None)
    return importlib.import_module("kill_switch_daemon")


def _install_db(monkeypatch, *, row=None, connect_error: Exception | None = None):
    class Cursor:
        def execute(self, sql, params):
            self.sql, self.params = sql, params

        def fetchone(self):
            return row

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class Connection:
        def cursor(self):
            return Cursor()

        def close(self):
            pass

    psycopg2 = types.ModuleType("psycopg2")
    psycopg2.connect = (
        (lambda *args, **kwargs: (_ for _ in ()).throw(connect_error))
        if connect_error else (lambda *args, **kwargs: Connection())
    )
    dsn = types.ModuleType("dsn")
    dsn.resolve_dsn_or_none = lambda kind: "postgresql://test"
    monkeypatch.setitem(sys.modules, "psycopg2", psycopg2)
    monkeypatch.setitem(sys.modules, "dsn", dsn)


def test_terminal_kill_state_recognizes_killed_and_not_killed(monkeypatch):
    daemon = _daemon()
    _install_db(monkeypatch, row=("KILLED", 1))
    assert daemon.get_terminal_killed_state("strategy_1") is daemon.TerminalKilledState.KILLED

    _install_db(monkeypatch, row=("NOT_KILLED", 2))
    assert daemon.get_terminal_killed_state("strategy_1") is daemon.TerminalKilledState.NOT_KILLED


def test_terminal_kill_state_fails_closed_for_blank_id_db_and_malformed_rows(monkeypatch):
    daemon = _daemon()
    assert daemon.get_terminal_killed_state("   ") is daemon.TerminalKilledState.UNKNOWN

    _install_db(monkeypatch, connect_error=RuntimeError("database unavailable"))
    assert daemon.get_terminal_killed_state("strategy_1") is daemon.TerminalKilledState.UNKNOWN

    _install_db(monkeypatch, row={"wrong": "shape"})
    assert daemon.get_terminal_killed_state("strategy_1") is daemon.TerminalKilledState.UNKNOWN


def test_terminal_kill_state_fails_closed_when_dependencies_cannot_import(monkeypatch):
    daemon = _daemon()
    monkeypatch.setitem(sys.modules, "psycopg2", None)
    monkeypatch.setitem(sys.modules, "dsn", None)
    assert daemon.get_terminal_killed_state("strategy_1") is daemon.TerminalKilledState.UNKNOWN
