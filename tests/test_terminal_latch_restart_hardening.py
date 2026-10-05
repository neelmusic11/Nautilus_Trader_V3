"""Regression tests for operator restart latch and exact-target hardening."""
from __future__ import annotations

import importlib
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
RELAY_DIR = ROOT / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))


def test_exact_restart_locks_strategy_and_blocks_killed_before_docker_post(monkeypatch):
    import queries

    calls = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql, params=()):
            calls.append(("sql", sql, params))

        def fetchone(self):
            sql = calls[-1][1]
            if "FROM strategies" in sql:
                return ("strategy_1",)
            if "strategy_terminal_kill_latch" in sql:
                return ("KILLED", 7)
            raise AssertionError(sql)

    class Conn:
        def cursor(self, **_kwargs):
            return Cursor()

    @contextmanager
    def fake_pg():
        yield Conn()

    monkeypatch.setattr(queries, "_pg", fake_pg)
    monkeypatch.setattr(queries, "_docker_post", lambda path: (_ for _ in ()).throw(AssertionError(path)))

    ok, detail = queries.restart_container_exact("a" * 12, "strategy_1")

    assert ok is False
    assert "killed" in detail.lower()
    assert "FOR UPDATE" in calls[0][1]


def test_exact_restart_holds_latch_lock_through_exact_docker_post(monkeypatch):
    import queries

    lock_held = False
    calls = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql, params=()):
            nonlocal lock_held
            calls.append(sql)
            if "FROM strategies" in sql and "FOR UPDATE" in sql:
                lock_held = True

        def fetchone(self):
            sql = calls[-1]
            if "FROM strategies" in sql:
                return ("strategy_1",)
            if "strategy_terminal_kill_latch" in sql:
                return ("NOT_KILLED", 3)
            raise AssertionError(sql)

    class Conn:
        def cursor(self, **_kwargs):
            return Cursor()

    @contextmanager
    def fake_pg():
        yield Conn()
        # The transaction may release the lock only after Docker actuation.
        assert lock_held

    monkeypatch.setattr(queries, "_pg", fake_pg)
    monkeypatch.setattr(queries, "_docker_get", lambda _path: {
        "Config": {"Labels": {"nautilus.strategy_id": "strategy_1"}},
    })
    monkeypatch.setattr(queries, "_docker_post", lambda path: (
        (True, "ok") if lock_held and path.endswith("/restart?t=30") else (_ for _ in ()).throw(AssertionError(path))
    ))

    assert queries.restart_container_exact("a" * 12, "strategy_1") == (True, "ok")
    assert any("strategy_terminal_kill_latch" in sql and "FOR UPDATE" in sql for sql in calls)


def test_bot_restart_paths_use_exact_guarded_strategy_actions():
    source = (RELAY_DIR / "bot_handler.py").read_text(encoding="utf-8")
    # A mutable alias must never be passed to a post-confirmation restart/start.
    assert "_q.restart_container, target" not in source
    assert "_q.start_container, container_name" not in source
    assert source.count("_q.restart_strategy_with_baseline") >= 2
    assert "_q.container_action_exact" in source


def test_manager_restart_routes_through_guarded_exact_recovery_operation():
    admin = (ROOT / "nui" / "manager" / "routers" / "admin.py").read_text(encoding="utf-8")
    recovery = (ROOT / "nui" / "manager" / "recovery_ops.py").read_text(encoding="utf-8")
    assert "recovery_ops.restart_container_guarded(name" in admin
    assert "SELECT id FROM strategies WHERE id=? FOR UPDATE" in recovery
    assert "strategy_terminal_kill_latch" in recovery
    assert "labels.get(\"nautilus.strategy_id\")" in recovery
    assert "_container_path(container_id, suffix)" in recovery
    assert "return _container_action_guarded(name, \"start\")" in recovery


def test_manager_guard_blocks_killed_strategy_but_keeps_exact_infra_restart(monkeypatch):
    from nui.manager import recovery_ops
    from nui.manager import manager as mgr

    docker_calls = []
    monkeypatch.setattr(mgr, "_docker_request", lambda method, path, timeout=0: docker_calls.append((method, path, timeout)) or (204, b""))

    class Cursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class DB:
        def execute(self, sql, _params=()):
            if "FROM strategies" in sql:
                return Cursor(("strategy_1",))
            return Cursor({"state": "KILLED", "version": 2})

    @contextmanager
    def fake_db():
        yield DB()

    monkeypatch.setattr(mgr, "get_db", fake_db)
    monkeypatch.setattr(recovery_ops, "inspect_container", lambda _name: {
        "Name": "/strategy-container", "Id": "a" * 64,
        "Config": {"Labels": {"nautilus.strategy_id": "strategy_1"}},
        "NetworkSettings": {"Networks": {"nt-v3-nautilus-net": {"IPAddress": "172.30.0.17"}}},
    })
    with pytest.raises(RuntimeError, match="KILLED"):
        recovery_ops.restart_container_guarded("strategy-container")
    assert docker_calls == []

    monkeypatch.setattr(recovery_ops, "inspect_container", lambda _name: {
        "Name": "/nt-v3-binance-data-updater", "Id": "b" * 64,
        "Config": {"Labels": {}},
    })
    assert recovery_ops.restart_container_guarded("nt-v3-binance-data-updater") == {
        "container": "nt-v3-binance-data-updater", "http_status": 204,
    }
    assert docker_calls == [("POST", "/containers/" + "b" * 64 + "/restart?t=30", 45)]


def test_manager_docker_start_is_exact_and_latch_guarded(monkeypatch):
    from nui.manager import recovery_ops
    from nui.manager import manager as mgr

    docker_calls = []
    monkeypatch.setattr(mgr, "_docker_request", lambda method, path, timeout=0: docker_calls.append((method, path, timeout)) or (204, b""))

    class Cursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class DB:
        def execute(self, sql, _params=()):
            return Cursor(("strategy_1",) if "FROM strategies" in sql else {"state": "KILLED", "version": 2})

    @contextmanager
    def fake_db():
        yield DB()

    monkeypatch.setattr(mgr, "get_db", fake_db)
    monkeypatch.setattr(recovery_ops, "inspect_container", lambda _name: {
        "Name": "/strategy-container", "Id": "a" * 64,
        "Config": {"Labels": {"nautilus.strategy_id": "strategy_1"}},
        "NetworkSettings": {"Networks": {"nt-v3-nautilus-net": {"IPAddress": "172.30.0.17"}}},
    })
    with pytest.raises(RuntimeError, match="KILLED"):
        recovery_ops.docker_start("strategy-container")
    assert docker_calls == []

    monkeypatch.setattr(recovery_ops, "inspect_container", lambda _name: {
        "Name": "/nt-v3-binance-data-updater", "Id": "b" * 64,
        "Config": {"Labels": {}},
    })
    assert recovery_ops.docker_start("nt-v3-binance-data-updater") == {
        "container": "nt-v3-binance-data-updater", "http_status": 204,
    }
    assert docker_calls == [("POST", "/containers/" + "b" * 64 + "/start", 45)]


def test_manager_start_and_resume_refuse_killed_latch_before_queueing(monkeypatch):
    from fastapi import HTTPException
    from nui.manager import manager as mgr
    from nui.manager.routers import strategies_2

    queued = []

    class Cursor:
        def fetchone(self):
            return {"state": "KILLED", "version": 4}

    class DB:
        def execute(self, _sql, _params=()):
            return Cursor()

    @contextmanager
    def fake_db():
        yield DB()

    monkeypatch.setattr(mgr, "get_db", fake_db)
    monkeypatch.setattr(strategies_2, "_queue_command", lambda *args: queued.append(args))
    monkeypatch.setattr(strategies_2, "_strategy_capability_enabled", lambda *_args: True)

    for endpoint in (strategies_2.start_strategy, strategies_2.resume_strategy):
        with pytest.raises(HTTPException, match="KILLED") as exc:
            endpoint("strategy_1", {})
        assert exc.value.status_code == 409
    assert queued == []


def test_terminal_latch_migration_verifies_lookalike_shape_not_only_rows():
    sql = (ROOT / "postgres" / "init" / "56_terminal_kill_latch.sql").read_text(encoding="utf-8")
    assert "information_schema.columns" in sql
    assert "pg_constraint" in sql
    assert "contype = 'p'" in sql
    assert "contype = 'f'" in sql
    assert "contype = 'c'" in sql
    assert "version > 0" in sql
    # A second arbitrary CHECK containing the literal "version > 0" cannot
    # stand in for the invariant: the canonical constraint definition matches
    # exactly, rather than merely substring-matching arbitrary check text.
    version_guard = "AND pg_get_constraintdef(c.oid) = 'CHECK ((version > 0))'"
    assert version_guard in sql
    assert sql.count("pg_get_constraintdef(c.oid) LIKE") >= 2
    assert "data_type" in sql and "is_nullable" in sql
    assert "unexpected shape" in sql
