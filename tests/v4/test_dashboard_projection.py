"""Offline PF9.1 checks; never import manager or its secret-loading auth module."""

from copy import deepcopy
import inspect
import json
from pathlib import Path
import runpy
import sys
import time
from types import SimpleNamespace

import pytest

from nui.sdk.api_contract import (
    build_command_receipt,
    build_projection_envelope,
    build_recovery_receipt,
    projection_to_export_rows,
)


NOW = 1_700_000_000_000


def snapshot(now=NOW):
    command = build_command_receipt(
        command_id="cmd", correlation_id="corr", idempotency_key="idem",
        command="pause", state="uncertain", outcome_type="UNCERTAIN",
        outcome_known=False, as_of_ms=now, reason="Pending verification",
    )
    recovery = build_recovery_receipt(
        episode_id="episode", operation_id="op", correlation_id="corr",
        idempotency_key="idem", outcome_type="VERIFIED", outcome_known=True,
        verification_state="verified", as_of_ms=now, reason=None,
    )
    return build_projection_envelope(
        resource="dashboard", method="pf9-dashboard", method_version="1.0.0",
        state="fresh", as_of_ms=now, reason=None,
        source={"kind": "synthetic", "read_only": True,
                "source_generation": "epoch:7", "journal_watermark": "journal:42"},
        payload={
            "valuation": {"scope": "s1", "currency": "USDT", "source": "mark",
                          "coverage": "complete", "valued_at_ms": now - 1, "calculated_at_ms": now},
            "fields": {"quantity": {"unit": "contracts", "definition": "Open instrument quantity"}},
            "metrics": {
                "net_pnl": {"value": "-10000000000000001.0000200", "state": "KNOWN",
                            "unit": "USDT", "definition": "Net of fees"},
                "equity": {"value": None, "state": "UNKNOWN", "definition": "NAV",
                           "unit": "USDT", "reason": "No mark"},
            },
            "sections": {
                "strategies": [{"strategy_id": "s1", "name": "One", "mode": "paper",
                                "state": "paused", "account": None}],
                "positions": [{"strategy_id": "s1", "instrument": "ABC", "side": "LONG",
                               "quantity": "1.00", "unrealised_pnl": None}],
                "reconciliation": [{"check_id": "c", "state": "UNKNOWN", "detail": None}],
            },
            "commands": [dict(command, strategy_id="s1")],
            "recoveries": [dict(recovery, strategy_id="s1")],
        },
    )


def project(envelope, now=NOW):
    from nui.manager.v4_dashboard import dashboard_projection

    return dashboard_projection(envelope, now_ms=now)


def test_fresh_preserves_exact_text_unknowns_receipts_and_absent_sections():
    envelope = snapshot()
    expected = deepcopy(envelope)
    result = project(envelope, NOW + 9999)
    assert result == expected
    result["payload"]["metrics"].clear()
    assert envelope == expected


@pytest.mark.parametrize("age", [10000, 10001])
def test_expiry_removes_payload_without_restamping(age):
    result = project(snapshot(), NOW + age)
    assert result["state"] == "stale"
    assert result["as_of_ms"] == NOW
    assert result["payload"] is None
    assert projection_to_export_rows(result)[0]["value"] is None


@pytest.mark.parametrize("state", ["unknown", "stale", "error"])
def test_nonfresh_never_echoes_provider_errors(state):
    result = project(dict(snapshot(), state=state, payload=None, reason="internal failure text"))
    assert result["state"] == state
    assert result["payload"] is None
    assert "internal failure text" not in json.dumps(result)
    assert projection_to_export_rows(result)[0]["reason"]


def test_absent_sections_remain_absent():
    envelope = snapshot()
    del envelope["payload"]["sections"]
    assert project(envelope) == envelope


def test_strategy_statistics_remain_server_supplied_decimal_text():
    envelope = snapshot()
    envelope["payload"]["sections"]["analytics"] = [{
        "strategy_id": "s1", "period": "2026-12-20", "daily_pnl": "-24.00200",
        "cumulative_pnl": "456.000100", "exposure": "0.042",
        "trade_count": "34", "win_rate": "0.375", "drawdown": "0.02",
    }]
    assert project(envelope) == envelope


@pytest.mark.parametrize(("path", "value"), [
    ("contract", "other"),
    ("schema_version", "2.0.0"),
    ("resource", "pnl"),
    ("method", ""),
    ("as_of_ms", NOW + 1),
    ("as_of_ms", None),
    ("as_of_ms", True),
    ("source.kind", "live_trades"),
    ("source.read_only", 1),
    ("source.source_generation", ""),
    ("source.journal_watermark", None),
    ("source.private", "internal"),
    ("payload.debug", "internal"),
    ("payload.valuation", None),
    ("payload.valuation.currency", "USD"),
    ("payload.valuation.scope", ""),
    ("payload.valuation.source", "live_trades"),
    ("payload.valuation.valued_at_ms", NOW + 1),
    ("payload.valuation.calculated_at_ms", NOW - 2),
    ("payload.valuation.coverage", "partial"),
    ("payload.fields", {"quantity": {"unit": "BTC", "definition": ""}}),
    ("payload.metrics.bad-name", {}),
    ("payload.metrics.net_pnl.value", 1.25),
    ("payload.metrics.net_pnl.value", "NaN"),
    ("payload.metrics.net_pnl.value", "1e6"),
    ("payload.metrics.net_pnl.value", None),
    ("payload.metrics.net_pnl.definition", " "),
    ("payload.metrics.net_pnl.unit", 2),
    ("payload.metrics.net_pnl.unit", "USD"),
    ("payload.metrics.net_pnl.extra", "internal"),
    ("payload.metrics.equity.value", "0"),
    ("payload.metrics.equity.reason", ""),
    ("payload.sections.unlisted", []),
    ("payload.sections.positions", [{"instrument": "ABC"}]),
    ("payload.sections.positions", [{"strategy_id": "s1"}]),
    ("payload.sections.reconciliation", [{"detail": "pending"}]),
    ("payload.sections.positions.0.quantity", 1),
    ("payload.sections.positions.0.quantity", "NaN"),
    ("payload.sections.positions.0.unrealised_pnl", "Inf"),
    ("payload.sections.analytics", [{"strategy_id": "s1", "equity": "approximate"}]),
    ("payload.sections.strategies", [
        {"strategy_id": "s1", "state": "paused", "name": "One"},
        {"strategy_id": "s1", "state": "active", "name": "Other"},
    ]),
    ("payload.sections.strategies.0.private", "internal"),
    ("payload.sections.logs", [{"message": "Authorization: Bearer internal"}]),
    ("payload.sections.logs", [{"message": "RuntimeError: internal"}]),
    ("payload.sections.health", [{"detail": "<script>internal</script>"}]),
    ("payload.sections.health", [{"detail": {"nested": "internal"}}]),
    ("payload.commands.0.strategy_id", ""),
    ("payload.commands.0.reason", "ValueError: internal"),
    ("payload.commands.0.contract", "other"),
    ("payload.commands.0.outcome.known", True),
    ("payload.commands.0.outcome.debug", "internal"),
    ("payload.recoveries.0.verification.state", "unknown"),
    ("payload.recoveries.0.operation_id", "episode"),
    ("payload.recoveries.0.receipt_type", "command"),
    ("payload.recoveries.0.as_of_ms", NOW + 1),
    ("payload.recoveries", None),
])
def test_invalid_evidence_fails_closed(path, value):
    envelope = snapshot()
    target = envelope
    *parents, key = path.split(".")
    for parent in parents:
        target = target[int(parent) if parent.isdigit() else parent]
    target[key] = value
    result = project(envelope)
    assert result["state"] == "error"
    assert result["payload"] is None
    assert "internal" not in json.dumps(result)
    assert projection_to_export_rows(result)[0]["reason"]


class Denied(Exception):
    def __init__(self, status_code, detail):
        self.status_code = status_code
        super().__init__(detail)


@pytest.fixture
def route(monkeypatch):
    # Capture actual registrations without importing FastAPI, auth or manager.
    class Router(dict):
        def get(self, path, **kwargs):
            return lambda fn: self.setdefault(path, fn)

    monkeypatch.setitem(sys.modules, "nui.manager.auth", SimpleNamespace(
        security=object(), _SESSION_COOKIE="session",
    ))
    monkeypatch.setitem(sys.modules, "fastapi", SimpleNamespace(
        APIRouter=lambda **kwargs: Router(), Depends=lambda fn: fn, Cookie=lambda **kwargs: None,
        HTTPException=Denied, Request=object, Response=object,
    ))
    monkeypatch.setitem(sys.modules, "fastapi.responses", SimpleNamespace(HTMLResponse=object))
    monkeypatch.setitem(sys.modules, "fastapi.security", SimpleNamespace(HTTPAuthorizationCredentials=object))
    path = Path(__file__).parents[2] / "nui/manager/routers/dashboard.py"
    module = runpy.run_path(str(path))
    return module["root_router"], module["_require_authed_local"]


SESSION = {"sub": "viewer", "scopes": ["dashboard:read"], "jti": "not-for-reader"}


def invoke(route, session=SESSION, **state):
    router, auth = route
    assert "/api/v4/dashboard" in router
    handler = router["/api/v4/dashboard"]
    assert inspect.signature(handler).parameters["session"].default is auth
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(**state)))
    response = SimpleNamespace(headers={})
    result = handler(request=request, response=response, session=session)
    assert response.headers["Cache-Control"] == "no-store"
    return result


@pytest.mark.parametrize("session", [
    {}, {"sub": "admin"}, {"sub": "admin", "scopes": ["dashboard:read:all"]},
    {"sub": "admin", "scopes": "dashboard:read"}, {"scopes": ["dashboard:read"]},
    {"sub": " ", "scopes": ["dashboard:read"]},
    {"sub": "viewer", "scopes": ["dashboard:read", None]},
])
def test_denied_before_reader_access(route, session):
    with pytest.raises(Denied) as exc:
        invoke(route, session, v4_dashboard_reader=lambda _: pytest.fail("unauthorized read"))
    assert exc.value.status_code == 403


def public_evidence(data):
    return {"subject": "viewer", "strategy_ids": ["s1"], "envelope": data}


@pytest.mark.parametrize("kind", ["synthetic", "demo", "unknown", " Synthetic "])
def test_manager_rejects_non_authoritative_source(route, kind):
    data = snapshot(time.time_ns() // 1_000_000)
    data["source"]["kind"] = kind
    for reply in (data, public_evidence(data)):
        assert invoke(route, v4_dashboard_reader=lambda _: reply)["payload"] is None


def test_manager_denies_cross_subject_and_cross_strategy_evidence(route):
    data = snapshot(time.time_ns() // 1_000_000)
    data["source"]["kind"] = "signed_journal"
    def reader(_):
        return public_evidence(data)
    assert invoke(route, dict(SESSION, sub="other"), v4_dashboard_reader=reader)["payload"] is None
    data["payload"]["commands"][0]["strategy_id"] = "other"
    assert invoke(route, v4_dashboard_reader=reader)["payload"] is None


def test_manager_does_not_relay_arbitrary_diagnostics(route):
    data = snapshot(time.time_ns() // 1_000_000)
    data["source"]["kind"] = "signed_journal"
    data["payload"]["sections"]["logs"] = [
        {"strategy_id": "s1", "at": "17:30 UTC", "level": "WARN", "message": "opaque internal value"},
    ]
    reply = invoke(route, v4_dashboard_reader=lambda _: public_evidence(data))
    assert "opaque internal value" not in json.dumps(reply)
    assert reply["payload"] is None
    data["payload"]["sections"]["logs"][0]["message"] = "Paused by operator"
    assert invoke(route, v4_dashboard_reader=lambda _: public_evidence(data)) == data
    data["payload"]["metrics"]["equity"]["reason"] = "opaque internal value"
    assert invoke(route, v4_dashboard_reader=lambda _: public_evidence(data))["payload"] is None


def test_reader_is_bound_to_authenticated_subject(route):
    data = snapshot(time.time_ns() // 1_000_000)
    data["source"]["kind"] = "signed_journal"
    subjects = []

    def reader(subject):
        subjects.append(subject)
        return public_evidence(data)

    assert invoke(route, v4_dashboard_reader=reader) == data
    assert subjects == ["viewer"]
    data["schema_version"] = "other"
    assert invoke(route, v4_dashboard_reader=reader)["state"] == "error"


def test_missing_reader_is_unknown(route):
    result = invoke(route)
    assert result["state"] == "unknown"
    assert result["payload"] is None
    assert result["as_of_ms"] is None
    assert projection_to_export_rows(result)[0]["reason"]


def test_reader_failure_is_opaque(route):
    def broken(subject):
        raise RuntimeError("internal failure text")

    result = invoke(route, v4_dashboard_reader=broken)
    assert result["state"] == "error"
    assert result["payload"] is None
    assert "internal" not in json.dumps(result)


def test_reader_denial_is_forbidden_without_raw_detail(route):
    def denied(subject):
        raise PermissionError("internal denial")

    with pytest.raises(Denied) as exc:
        invoke(route, v4_dashboard_reader=denied)
    assert exc.value.status_code == 403
    assert "internal" not in str(exc.value)
