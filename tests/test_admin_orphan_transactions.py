from __future__ import annotations

from contextlib import contextmanager
import importlib
import sys

import pytest


class _Cursor:
    def __init__(self, *, rowcount: int) -> None:
        self.rowcount = rowcount
        self.executions: list[tuple[str, tuple[object, ...]]] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        return None

    def execute(self, sql: str, params: tuple[object, ...]) -> None:
        self.executions.append((sql, params))


class _Connection:
    def __init__(self, *, rowcount: int) -> None:
        self.cursor_instance = _Cursor(rowcount=rowcount)
        self.commit_calls = 0

    def cursor(self) -> _Cursor:
        return self.cursor_instance

    def commit(self) -> None:
        self.commit_calls += 1


class _Pool:
    def __init__(self, connection: _Connection) -> None:
        self.connection_instance = connection

    @contextmanager
    def connection(self):
        yield self.connection_instance


@pytest.mark.parametrize(
    ("handler_name", "body", "expected_count"),
    [
        ("mark_orphans_closed", {"ids": [11, 12]}, 2),
        ("purge_orphans", {"ids": [11, 12], "confirm": True}, 2),
    ],
)
def test_orphan_mutations_commit_before_success_audit(
    monkeypatch: pytest.MonkeyPatch,
    handler_name: str,
    body: dict[str, object],
    expected_count: int,
) -> None:
    manager = importlib.import_module("nui.manager.manager")
    admin = importlib.import_module("nui.manager.routers.admin")
    handler = getattr(admin, handler_name)
    connection = _Connection(rowcount=expected_count)
    monkeypatch.setattr(manager, "_pg_conn", _Pool(connection))

    audit_commit_counts: list[int] = []
    monkeypatch.setattr(
        manager,
        "_audit_v3",
        lambda *args, **kwargs: audit_commit_counts.append(connection.commit_calls),
    )

    result = handler(body, _={"sub": "test-operator"}, _csrf=None)

    assert connection.commit_calls == 1
    assert audit_commit_counts == [1]
    assert result.get("updated", result.get("deleted")) == expected_count

    # Some older source-contract tests deliberately install a fake manager
    # module before importing the router. Do not leave this test's real module
    # cached and make their result depend on test collection order.
    routers_package = sys.modules.get("nui.manager.routers")
    if routers_package is not None and getattr(routers_package, "admin", None) is admin:
        delattr(routers_package, "admin")
    manager_package = sys.modules.get("nui.manager")
    if manager_package is not None and getattr(manager_package, "manager", None) is manager:
        delattr(manager_package, "manager")
    sys.modules.pop("nui.manager.routers.admin", None)
    sys.modules.pop("nui.manager.manager", None)
