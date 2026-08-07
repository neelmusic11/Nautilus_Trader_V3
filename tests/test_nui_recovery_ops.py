from __future__ import annotations

import json
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_recovery_action_registry_is_allowlisted():
    from nui.manager.recovery_ops import ACTIONS

    assert "fleet_quiet_restart" in ACTIONS
    assert "fleet_restart_reconcile" in ACTIONS
    assert "strategy_clean_restart" in ACTIONS
    assert "strategy_direct_restart" in ACTIONS
    assert "redis_startup_slot_clear" in ACTIONS
    assert "data_updater_startup_catchup" in ACTIONS
    assert "shell" not in ACTIONS
    assert "exec" not in ACTIONS


def test_clear_stale_slot_refuses_active_slot(monkeypatch):
    from nui.manager import recovery_ops

    class FakeRedis:
        def exists(self, key):
            assert key == "fleet:startup:slot"
            return 1

        def ttl(self, key):
            assert key == "fleet:startup:slot"
            return 120

        def delete(self, key):
            raise AssertionError("must not delete active startup slot")

    monkeypatch.setattr(recovery_ops, "_redis_db0", lambda: FakeRedis())

    result = recovery_ops.clear_stale_startup_slot()

    assert result == {
        "key": "fleet:startup:slot",
        "exists": True,
        "ttl": 120,
        "stale": False,
        "deleted": 0,
    }


def test_clear_stale_slot_deletes_only_fixed_key(monkeypatch):
    from nui.manager import recovery_ops

    calls = []

    class FakeRedis:
        def exists(self, key):
            calls.append(("exists", key))
            return 1

        def ttl(self, key):
            calls.append(("ttl", key))
            return -1

        def delete(self, key):
            calls.append(("delete", key))
            return 1

    monkeypatch.setattr(recovery_ops, "_redis_db0", lambda: FakeRedis())

    result = recovery_ops.clear_stale_startup_slot()

    assert result["deleted"] == 1
    assert calls == [
        ("exists", "fleet:startup:slot"),
        ("ttl", "fleet:startup:slot"),
        ("delete", "fleet:startup:slot"),
    ]


def test_startup_slot_status_does_not_return_raw_value(monkeypatch):
    from nui.manager import recovery_ops

    class FakeRedis:
        def exists(self, key):
            return 1

        def ttl(self, key):
            return 55

        def get(self, key):
            raise AssertionError("status must not read or return raw slot value")

    monkeypatch.setattr(recovery_ops, "_redis_db0", lambda: FakeRedis())

    result = recovery_ops.startup_slot_status()

    assert result == {
        "key": "fleet:startup:slot",
        "exists": True,
        "ttl": 55,
        "stale": False,
    }


def test_strategy_action_rejects_non_strategy_container(monkeypatch):
    from nui.manager import recovery_ops

    monkeypatch.setattr(
        recovery_ops,
        "discover_strategy_containers",
        lambda: ["nt-v3-s3-machete-v8b"],
    )

    with pytest.raises(ValueError, match="not a strategy container"):
        recovery_ops.validate_strategy_container("nt-v3-manager")


@pytest.mark.parametrize(
    "bad",
    ["../x", "nt-v3-good/../../bad", "nt-v3-good%2fbad", "nt v3 bad", "x" * 129],
)
def test_container_validation_rejects_pathlike_names(monkeypatch, bad):
    from nui.manager import recovery_ops

    monkeypatch.setattr(
        recovery_ops,
        "discover_strategy_containers",
        lambda: ["nt-v3-s3-machete-v8b"],
    )

    with pytest.raises(ValueError):
        recovery_ops.validate_strategy_container(bad)


def test_discover_strategy_containers_requires_monitor_label(monkeypatch):
    from nui.manager import recovery_ops
    from nui.manager import manager as _mgr

    containers = [
        {
            "Names": ["/nt-v3-s3-machete-v8b"],
            "Labels": {"nautilus.monitor": "true"},
        },
        {
            "Names": ["/nt-v3-postgres"],
            "Labels": {"nautilus.monitor": "true"},
        },
        {
            "Names": ["/nt-v3-not-a-strategy"],
            "Labels": {},
        },
    ]

    monkeypatch.setattr(
        _mgr,
        "_docker_request",
        lambda method, path, timeout=5, **kwargs: (200, json.dumps(containers).encode()),
    )

    assert recovery_ops.discover_strategy_containers() == ["nt-v3-s3-machete-v8b"]


def test_strategy_clean_restart_clears_stale_slot_before_restart(monkeypatch):
    from nui.manager import recovery_ops

    events = []
    monkeypatch.setattr(recovery_ops, "validate_strategy_container", lambda name: name)
    monkeypatch.setattr(
        recovery_ops,
        "clear_stale_startup_slot",
        lambda: events.append("clear-stale-slot") or {"deleted": 1, "stale": True},
    )
    monkeypatch.setattr(
        recovery_ops,
        "docker_restart",
        lambda name: events.append(("restart", name)) or {"container": name},
    )
    monkeypatch.setattr(
        recovery_ops,
        "wait_container_healthy",
        lambda name, timeout_s=900: events.append(("wait", name)) or {"status": "healthy"},
    )

    recovery_ops.run_strategy_clean_restart("nt-v3-s3-machete-v8b")

    assert events == [
        "clear-stale-slot",
        ("restart", "nt-v3-s3-machete-v8b"),
        ("wait", "nt-v3-s3-machete-v8b"),
    ]


def test_mutating_operation_busy_when_redis_lease_exists(monkeypatch):
    from nui.manager import recovery_ops

    class FakeRedis:
        def set(self, key, value, nx=False, ex=None):
            assert key == "nui:recovery:mutating_lease"
            assert nx is True
            assert ex == 1800
            return False

        def get(self, key):
            assert key == "nui:recovery:mutating_lease"
            return "existing-op"

    monkeypatch.setattr(recovery_ops, "_redis_db0", lambda: FakeRedis())

    with pytest.raises(recovery_ops.RecoveryBusy) as exc:
        recovery_ops.acquire_mutating_lease("new-op")

    assert exc.value.current_op_id == "existing-op"


def test_pg_freshness_uses_marketdata_schema_tables_and_uppercase_venue(monkeypatch):
    from nui.manager import recovery_ops
    from nui.manager import manager as _mgr

    executed = []

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, sql, params=None):
            executed.append((sql, params))

        def fetchone(self):
            return (7, None)

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def cursor(self):
            return FakeCursor()

        def rollback(self):
            raise AssertionError("happy path should not rollback")

    class FakePool:
        def connection(self):
            return FakeConnection()

    monkeypatch.setattr(_mgr, "_pg_marketdata_conn", FakePool())
    monkeypatch.setattr(_mgr, "_pg_conn", None)

    result = recovery_ops.pg_freshness()

    assert result["configured"] is True
    assert result["checks"][0]["table"] == "candles_5m"
    assert result["checks"][0]["timeframe"] == "5m"
    assert any("FROM candles_5m" in sql and params == ("BINANCE",) for sql, params in executed)
    assert any("FROM candles " in sql and params == ("BINANCE", "6h") for sql, params in executed)
    assert any("FROM funding_rates" in sql and params == ("BINANCE",) for sql, params in executed)


def test_operation_log_sanitizes_raw_docker_details():
    from nui.manager import recovery_ops

    op = recovery_ops.RecoveryOperation(
        op_id="op",
        action_id="pg_freshness",
        actor="admin",
        mutates=False,
    )

    op.add_log(
        {
            "message": "failed",
            "Env": ["SECRET=x"],
            "Mounts": ["/host:/container"],
            "HostConfig": {"Binds": ["/var/run/docker.sock"]},
            "Networks": {"internal": {"IPAddress": "172.1.1.2"}},
        }
    )

    text = json.dumps(op.to_dict())
    assert "SECRET" not in text
    assert "Mounts" not in text
    assert "HostConfig" not in text
    assert "IPAddress" not in text


def test_wait_container_healthy_reports_missing_healthcheck(monkeypatch):
    from nui.manager import recovery_ops

    monkeypatch.setattr(
        recovery_ops,
        "inspect_container",
        lambda name: {"State": {"Running": True}},
    )

    result = recovery_ops.wait_container_healthy("nt-v3-s3-machete-v8b", timeout_s=0)

    assert result["status"] == "missing_healthcheck"


def test_admin_recovery_routes_require_csrf_and_recovery_auth():
    body = (REPO_ROOT / "nui" / "manager" / "routers" / "admin.py").read_text()
    block = body[body.index('@router.post("/recovery/actions/{action_id}")') :]

    assert "require_csrf_token" in block[:1200]
    assert "require_recovery_admin" in block[:1200]
