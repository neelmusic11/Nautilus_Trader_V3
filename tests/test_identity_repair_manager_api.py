from __future__ import annotations

import asyncio
import builtins
import json
from pathlib import Path
import runpy

import pytest
from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
from starlette.requests import Request

from nui.manager.identity_repair import CreateIdentityRepairCommandRequest
from nui.manager.identity_repair import IdentityRepairConflict
from nui.manager.identity_repair import IdentityRepairManagerTransport
from nui.manager.identity_repair import IdentityRepairNotFound
from nui.manager.identity_repair import IdentityRepairUnavailable
from nui.manager.routers import identity_repairs as router_module


@pytest.mark.parametrize("module,unavailable,role", [
    ("identity_repair", "IdentityRepairUnavailable", "identity-repair"),
    ("accounting_admin", "AccountingUnavailable", "accounting"),
])
@pytest.mark.parametrize("error,missing", [
    (ModuleNotFoundError, "psycopg2"),
    (ModuleNotFoundError, "synthetic_driver_dependency"),
    (ImportError, "synthetic_driver_dependency"),
])
def test_manager_driver_import_failure_preserves_unavailable_reason(
    monkeypatch, module, unavailable, role, error, missing
):
    # Exercise the two role-specific boundaries without resolving a DSN.
    source = Path(__file__).resolve().parents[1] / "nui" / "manager" / f"{module}.py"
    original = builtins.__import__
    attempts = []

    def without_driver(name, *args, **kwargs):
        if name == "psycopg2":
            attempts.append(name)
            raise error("synthetic import failure", name=missing)
        return original(name, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setenv("ACCOUNTING_SPOT_MARKETS", "")
        patch.setenv("ACCOUNTING_DEMO_RESET_ALLOW_UNCOVERED_SPOT", "false")
        patch.setattr(builtins, "__import__", without_driver)
        api = runpy.run_path(str(source))
        assert attempts == ["psycopg2"]
        assert api["psycopg2"] is None
        with pytest.raises(api[unavailable]) as failure:
            api["_default_connector"](object())
        assert str(failure.value) == f"{role} database driver is unavailable"
    assert attempts == ["psycopg2"]


class _Cursor:
    def __init__(self, result):
        self.result = result
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return (self.result,)


class _Connection:
    def __init__(self, result, *, autocommit=False):
        self.autocommit = autocommit
        self.cursor_obj = _Cursor(result)
        self.commits = 0
        self.rollbacks = 0
        self.closes = 0

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closes += 1


def _transport_with(result):
    conn = _Connection(result)
    calls = []

    def connect(dsn, **kwargs):
        calls.append((dsn, kwargs))
        return conn

    transport = IdentityRepairManagerTransport(
        dsn_loader=lambda: "postgresql://identity_repair_manager@db/nt_trading",
        connector=connect,
    )
    return transport, conn, calls


def _asgi_request(app, method, path, *, headers=None, json_body=None):
    body = b"" if json_body is None else json.dumps(json_body).encode("utf-8")
    raw_headers = [(key.lower().encode(), value.encode()) for key, value in (headers or {}).items()]
    if json_body is not None:
        raw_headers.append((b"content-type", b"application/json"))
    raw_headers.append((b"content-length", str(len(body)).encode()))
    sent_request = False
    messages = []

    async def receive():
        nonlocal sent_request
        if not sent_request:
            sent_request = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": raw_headers,
        "client": ("test", 123),
        "server": ("test", 80),
        "root_path": "",
    }
    asyncio.run(app(scope, receive, send))
    start = next(message for message in messages if message["type"] == "http.response.start")
    response_body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    return start["status"], json.loads(response_body or b"null")


def test_read_model_uses_only_versioned_database_function_and_rolls_back():
    payload = {
        "contract_version": 1,
        "total": 0,
        "auto_enqueue_enabled": False,
        "repairs": [],
    }
    transport, conn, calls = _transport_with(payload)

    assert transport.list_repairs(limit=25, offset=10) == payload

    assert calls == [
        (
            "postgresql://identity_repair_manager@db/nt_trading",
            {
                "connect_timeout": 2,
                "application_name": "ntv3-identity-repair-manager",
            },
        )
    ]
    statements = conn.cursor_obj.executed
    assert statements[0] == (
        "SET LOCAL statement_timeout = '3s'; SET LOCAL lock_timeout = '1s'",
        None,
    )
    assert "read_reconciliation_identity_repair_model" in statements[1][0]
    assert statements[1][1] == (None, 25, 10)
    assert all("reconciliation_identity_repairs" not in sql for sql, _ in statements)
    assert conn.commits == 0
    assert conn.rollbacks == 1
    assert conn.closes == 1


@pytest.mark.parametrize("detail", [False, True])
@pytest.mark.parametrize(
    "repair",
    [
        {"candidate_version": 1, "command_eligible": True},
        {"repair_id": True, "candidate_version": 1, "command_eligible": True},
        {"repair_id": "1", "candidate_version": 1, "command_eligible": True},
        {"repair_id": 0, "candidate_version": 1, "command_eligible": True},
        {"repair_id": -1, "candidate_version": 1, "command_eligible": True},
        {"repair_id": 1, "command_eligible": True},
        {"repair_id": 1, "candidate_version": False, "command_eligible": True},
        {"repair_id": 1, "candidate_version": "1", "command_eligible": True},
        {"repair_id": 1, "candidate_version": 0, "command_eligible": True},
        {"repair_id": 1, "candidate_version": -1, "command_eligible": True},
        {"repair_id": 1, "candidate_version": 1, "command_eligible": "false"},
    ],
)
def test_read_model_rejects_malformed_repair_identity_or_eligibility(repair, detail):
    payload = {
        "contract_version": 1,
        "auto_enqueue_enabled": False,
    }
    if detail:
        payload.update(repair=repair, observations=[], audit=[], command=None)
    else:
        payload.update(total=1, repairs=[repair])
    transport, conn, _ = _transport_with(payload)
    with pytest.raises(IdentityRepairUnavailable, match="malformed"):
        if detail:
            transport.get_repair(repair_id=1)
        else:
            transport.list_repairs(limit=25, offset=0)
    assert conn.rollbacks == 1
    assert conn.closes == 1


def test_detail_read_model_rejects_valid_but_different_repair_id():
    payload = {
        "contract_version": 1,
        "auto_enqueue_enabled": False,
        "repair": {"repair_id": 12, "candidate_version": 1, "command_eligible": True},
        "observations": [],
        "audit": [],
        "command": None,
    }
    transport, conn, _ = _transport_with(payload)

    with pytest.raises(IdentityRepairUnavailable, match="malformed"):
        transport.get_repair(repair_id=11)

    assert conn.rollbacks == 1
    assert conn.closes == 1


def test_detail_api_fails_closed_when_transport_returns_different_repair_id():
    payload = {
        "contract_version": 1,
        "auto_enqueue_enabled": False,
        "repair": {"repair_id": 12, "candidate_version": 1, "command_eligible": True},
        "observations": [],
        "audit": [],
        "command": None,
    }
    transport, conn, _ = _transport_with(payload)
    router_module.set_identity_repair_transport_for_tests(transport)
    try:
        with pytest.raises(HTTPException) as exc:
            router_module.get_identity_repair(11, _auth={"sub": "admin"})
    finally:
        router_module.set_identity_repair_transport_for_tests(None)

    assert exc.value.status_code == 503
    assert exc.value.detail == "Identity-repair capability is unavailable"
    assert conn.rollbacks == 1
    assert conn.closes == 1


def _complete_detail_repair():
    return {
        "repair_id": 11,
        "candidate_version": 1,
        "command_eligible": True,
        "manager_strategy_id": "s6-at-v11",
        "nt_strategy_id": "S6-AT-V11-001",
        "venue": "BINANCE",
        "account_id": "BINANCE-FUTURES",
        "position_mode": "HEDGING",
        "journal_position_mode_source": "runner_config",
        "readiness_client_id": "BINANCE",
        "instrument_id": "ETHUSDT-PERP.BINANCE",
        "journal_cache_position_id": "S6-ETHUSDT-LEGACY-001",
        "cache_position_id": "BINANCE-ETHUSDT-LONG",
        "reported_position_id": "BINANCE-ETHUSDT-LONG",
        "opening_client_order_id": "S6-AT-V11-001-20261019-0007",
        "direction": "LONG",
    }


def test_detail_read_model_accepts_complete_consistent_immutable_scope():
    repair = _complete_detail_repair()
    payload = {
        "contract_version": 1,
        "auto_enqueue_enabled": False,
        "repair": repair,
        "observations": [],
        "audit": [],
        "command": None,
    }
    transport, conn, _ = _transport_with(payload)

    assert transport.get_repair(repair_id=11) == payload
    assert conn.rollbacks == 1
    assert conn.closes == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("nt_strategy_id", None),
        ("journal_position_mode_source", True),
        ("journal_position_mode_source", " "),
        ("journal_position_mode_source", "cache_inference"),
        ("journal_cache_position_id", None),
        ("cache_position_id", None),
        ("reported_position_id", None),
        ("position_mode", "UNKNOWN"),
        ("direction", "FLAT"),
    ],
)
def test_detail_read_model_rejects_incomplete_or_malformed_immutable_scope(field, value):
    repair = _complete_detail_repair()
    if value is None:
        repair.pop(field)
    else:
        repair[field] = value
    payload = {
        "contract_version": 1,
        "auto_enqueue_enabled": False,
        "repair": repair,
        "observations": [],
        "audit": [],
        "command": None,
    }
    transport, conn, _ = _transport_with(payload)

    with pytest.raises(IdentityRepairUnavailable, match="malformed"):
        transport.get_repair(repair_id=11)

    assert conn.rollbacks == 1
    assert conn.closes == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"journal_cache_position_id": "BINANCE-ETHUSDT-LONG"},
        {"reported_position_id": "BINANCE-ETHUSDT-SHORT"},
    ],
)
def test_detail_read_model_rejects_inconsistent_position_identity(overrides):
    repair = {**_complete_detail_repair(), **overrides}
    payload = {
        "contract_version": 1,
        "auto_enqueue_enabled": False,
        "repair": repair,
        "observations": [],
        "audit": [],
        "command": None,
    }
    transport, conn, _ = _transport_with(payload)

    with pytest.raises(IdentityRepairUnavailable, match="malformed"):
        transport.get_repair(repair_id=11)

    assert conn.rollbacks == 1
    assert conn.closes == 1


def test_command_transport_passes_only_two_ids_and_server_actor_then_commits():
    transport, conn, _ = _transport_with(73)
    request = CreateIdentityRepairCommandRequest(repair_id=11, expected_candidate_version=4)

    assert transport.create_command(request, actor="admin") == {
        "command_id": 73,
        "repair_id": 11,
        "candidate_version": 4,
        "status": "queued",
    }

    command_sql, params = conn.cursor_obj.executed[1]
    assert "create_reconciliation_identity_repair_command" in command_sql
    assert params == (11, 4, "admin")
    assert conn.commits == 1
    assert conn.rollbacks == 0
    assert conn.closes == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"repair_id": True, "expected_candidate_version": 1},
        {"repair_id": 0, "expected_candidate_version": 1},
        {"repair_id": 1, "expected_candidate_version": False},
        {"repair_id": 1, "expected_candidate_version": -1},
    ],
)
def test_command_transport_rejects_non_exact_positive_ids_before_connect(kwargs):
    called = False

    def connect(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("must not connect")

    transport = IdentityRepairManagerTransport(
        dsn_loader=lambda: "postgresql://identity_repair_manager@db/nt_trading",
        connector=connect,
    )
    with pytest.raises((TypeError, ValueError)):
        transport.create_command(CreateIdentityRepairCommandRequest(**kwargs), actor="admin")
    assert called is False


def test_missing_capability_secret_fails_closed_without_connecting():
    transport = IdentityRepairManagerTransport(
        dsn_loader=lambda: "",
        connector=lambda *_a, **_k: pytest.fail("must not connect"),
    )
    with pytest.raises(IdentityRepairUnavailable):
        transport.list_repairs(limit=20, offset=0)


class _APIFake:
    def __init__(self):
        self.created = []

    def list_repairs(self, *, limit, offset):
        return {
            "contract_version": 1,
            "total": 1,
            "auto_enqueue_enabled": False,
            "repairs": [{"repair_id": 9, "candidate_version": 2}],
            "limit": limit,
            "offset": offset,
        }

    def get_repair(self, *, repair_id):
        if repair_id == 404:
            raise IdentityRepairNotFound("repair not found")
        return {
            "contract_version": 1,
            "auto_enqueue_enabled": False,
            "repair": {"repair_id": repair_id, "candidate_version": 2},
            "observations": [],
            "audit": [],
            "command": None,
        }

    def create_command(self, request, *, actor):
        self.created.append((request, actor))
        if request.repair_id == 409:
            raise IdentityRepairConflict("candidate changed; refresh and review again")
        return {
            "command_id": 88,
            "repair_id": request.repair_id,
            "candidate_version": request.expected_candidate_version,
            "status": "queued",
        }


@pytest.fixture
def api():
    fake = _APIFake()
    router_module.set_identity_repair_transport_for_tests(fake)
    try:
        yield fake
    finally:
        router_module.set_identity_repair_transport_for_tests(None)


def test_authenticated_read_model_is_bounded(api):
    response = router_module.list_identity_repairs(limit=25, offset=10, _auth={"sub": "admin"})
    assert response["limit"] == 25
    assert response["offset"] == 10

    list_route = next(r for r in router_module.router.routes if r.path == "/api/v1/identity-repairs")
    limit = next(p for p in list_route.dependant.query_params if p.name == "limit")
    assert any(getattr(item, "ge", None) == 1 for item in limit.field_info.metadata)
    assert any(getattr(item, "le", None) == 200 for item in limit.field_info.metadata)


def test_detail_maps_absent_candidate_to_404(api):
    assert router_module.get_identity_repair(9, _auth={"sub": "admin"})["repair"]["repair_id"] == 9
    with pytest.raises(HTTPException) as exc:
        router_module.get_identity_repair(404, _auth={"sub": "admin"})
    assert exc.value.status_code == 404
    assert exc.value.detail == "Identity-repair candidate not found"


def test_manual_intent_requires_csrf_and_accepts_exactly_two_fields(api):
    fake = api
    scope = {
        "type": "http",
        "headers": [],
        "method": "POST",
        "path": "/api/v1/identity-repairs/commands",
        "query_string": b"",
        "server": ("test", 80),
        "client": ("test", 123),
        "scheme": "http",
    }
    with pytest.raises(HTTPException) as exc:
        router_module.require_csrf_token(Request(scope))
    assert exc.value.status_code == 403

    body = router_module.IdentityRepairCommandBody(
        repair_id=9,
        expected_candidate_version=2,
    )
    response = router_module.create_identity_repair_command(
        body,
        _auth={"sub": "admin"},
        _csrf=None,
    )
    assert response == {
        "command_id": 88,
        "repair_id": 9,
        "candidate_version": 2,
        "status": "queued",
    }
    request, actor = fake.created[-1]
    assert request == CreateIdentityRepairCommandRequest(
        repair_id=9,
        expected_candidate_version=2,
    )
    assert actor == "admin"

    with pytest.raises(ValidationError):
        router_module.IdentityRepairCommandBody(
            repair_id=9,
            expected_candidate_version=2,
            proposed_position_id="P-evil",
        )
    assert len(fake.created) == 1

    command_route = next(
        r for r in router_module.router.routes if r.path == "/api/v1/identity-repairs/commands"
    )
    dependencies = {dep.call for dep in command_route.dependant.dependencies}
    assert router_module._require_authed_local in dependencies
    assert router_module.require_csrf_token in dependencies


def test_stale_or_ineligible_intent_returns_stable_conflict(api):
    body = router_module.IdentityRepairCommandBody(
        repair_id=409,
        expected_candidate_version=2,
    )
    with pytest.raises(HTTPException) as exc:
        router_module.create_identity_repair_command(
            body,
            _auth={"sub": "admin"},
            _csrf=None,
        )
    assert exc.value.status_code == 409
    assert exc.value.detail == "Candidate changed or is no longer eligible; refresh and review again"


def test_http_stack_enforces_auth_csrf_exact_body_and_server_actor(api, monkeypatch):
    from nui.manager import auth as auth_module
    from nui.manager import manager as manager_module

    monkeypatch.setattr(manager_module, "_require_authed", auth_module.require_auth)
    app = FastAPI()
    app.include_router(router_module.router)
    token = auth_module.create_token({"sub": "operator-http-test"})
    auth_headers = {"Authorization": f"Bearer {token}"}

    assert _asgi_request(app, "GET", "/api/v1/identity-repairs")[0] == 401
    assert _asgi_request(
        app,
        "POST",
        "/api/v1/identity-repairs/commands",
        json_body={"repair_id": 9, "expected_candidate_version": 2},
    )[0] == 401
    assert _asgi_request(
        app,
        "GET",
        "/api/v1/identity-repairs",
        headers=auth_headers,
    )[0] == 200

    assert _asgi_request(
        app,
        "POST",
        "/api/v1/identity-repairs/commands",
        headers=auth_headers,
        json_body={"repair_id": 9, "expected_candidate_version": 2},
    )[0] == 403
    cookie_headers = {**auth_headers, "Cookie": "nautilus_csrf=cookie-token"}
    assert _asgi_request(
        app,
        "POST",
        "/api/v1/identity-repairs/commands",
        headers={**cookie_headers, "X-CSRF-Token": "different-token"},
        json_body={"repair_id": 9, "expected_candidate_version": 2},
    )[0] == 403

    valid_headers = {**cookie_headers, "X-CSRF-Token": "cookie-token"}
    status, _ = _asgi_request(
        app,
        "POST",
        "/api/v1/identity-repairs/commands",
        headers=valid_headers,
        json_body={"repair_id": 9, "expected_candidate_version": 2},
    )
    assert status == 200
    request, actor = api.created[-1]
    assert request == CreateIdentityRepairCommandRequest(
        repair_id=9,
        expected_candidate_version=2,
    )
    assert actor == "operator-http-test"

    for forbidden in (
        {"actor": "attacker"},
        {"proposed_position_id": "P-evil"},
    ):
        status, _ = _asgi_request(
            app,
            "POST",
            "/api/v1/identity-repairs/commands",
            headers=valid_headers,
            json_body={
                "repair_id": 9,
                "expected_candidate_version": 2,
                **forbidden,
            },
        )
        assert status == 422
    assert len(api.created) == 1


def test_router_source_has_no_generic_command_or_direct_dml():
    source = router_module.__file__
    text = open(source, encoding="utf-8").read()
    assert "enqueue_durable_command" not in text
    assert "_queue_command" not in text
    assert "UPDATE reconciliation_identity_repairs" not in text
    assert "INSERT INTO nui_commands" not in text
    assert "UPDATE live_trades" not in text
