"""Manager API contract for fixed-capital adjustments."""
from __future__ import annotations

from uuid import uuid4

import pytest

from fastapi import HTTPException
from fastapi.routing import APIRoute

from nui.manager import accounting_admin
from nui.manager.routers import accounting
from nui.manager.accounting_admin import AccountingAdminService, AccountingUnavailable, _hash


def test_capital_adjustment_routes_use_existing_auth_and_csrf_boundary():
    routes = {
        (route.path, tuple(sorted(route.methods or []))): route
        for route in accounting.router.routes if isinstance(route, APIRoute)
    }
    preview = routes[(
        "/api/v1/accounting/pools/{pool_id}/capital-adjustments/preview", ("POST",)
    )]
    execute = routes[(
        "/api/v1/accounting/pools/{pool_id}/capital-adjustments/execute", ("POST",)
    )]
    for route in (preview, execute):
        dependencies = {dependency.call for dependency in route.dependant.dependencies}
        assert accounting._require_authed_local in dependencies
        assert accounting.require_csrf_token in dependencies


def test_request_accepts_only_targets_reason_and_bound_execution_evidence():
    body = accounting.CapitalAdjustmentPreviewBody.model_validate({
        "reason": "rebalance fixed capital",
        "targets": [{"strategy_id": "S3", "target_realized_wallet": "1000.000"}],
    })
    assert set(body.model_dump()) == {"reason", "targets"}
    execute = accounting.CapitalAdjustmentExecuteBody.model_validate({
        "preview_id": str(uuid4()), "preview_token": "opaque",
        "reason": "rebalance fixed capital",
        "targets": [{"strategy_id": "S3", "target_realized_wallet": "1000.000"}],
    })
    assert "actor" not in execute.model_dump()
    assert "postings" not in execute.model_dump()
    assert "journal_id" not in execute.model_dump()
    with pytest.raises(ValueError):
        accounting.CapitalAdjustmentResponse.model_validate({
            "preview_id": str(uuid4()), "unexpected": "authority leak",
        })
    with pytest.raises(ValueError):
        accounting.CapitalAdjustmentResponse.model_validate({
            "preview_id": str(uuid4()),
            "economics": [{
                "strategy_id": "S3", "opening_allocation": "100.000",
                "net_transfers": "0.000", "net_contributed_capital": "100.000",
                "trading_contribution": "0.000", "current_realized_wallet": "100.000",
                "requested_target": "100.000", "computed_delta": "0.000",
                "strategy_free_capital": None, "resulting_house": "50.000",
                "free_capital_check": True, "unexpected": "authority leak",
            }],
        })


def test_execute_response_strips_internal_preview_watermarks():
    class Transport:
        def execute_capital_adjustment(self, **kwargs):
            return {
                "preview_id": kwargs["preview_id"],
                "capital_version": 2,
                "capital_hash": "a" * 64,
                "targets": kwargs["targets"],
                "operator_identity": kwargs["operator_identity"],
                "reason": kwargs["reason"],
                "journal_event_id": str(uuid4()),
                "replayed": False,
                "journal_watermark": "internal",
                "reconciliation_watermark": "internal",
                "evidence_watermark": "internal",
            }

    service = AccountingAdminService(transport=Transport())
    result = service.execute_capital_adjustment(
        pool_id=str(uuid4()), actor="operator-a", reason="rebalance",
        preview_id=uuid4(), preview_token="opaque",
        targets=[{"strategy_id": "S3", "target_realized_wallet": "100.000"}],
    )
    assert "journal_watermark" not in result
    assert "reconciliation_watermark" not in result
    assert "evidence_watermark" not in result


def test_protected_orphan_recovery_route_owns_actor_and_pool_scope():
    routes = {
        (route.path, tuple(sorted(route.methods or []))): route
        for route in accounting.router.routes if isinstance(route, APIRoute)
    }
    recovery = routes[(
        "/api/v1/accounting/pools/{pool_id}/reservations/{reservation_id}/recover",
        ("POST",),
    )]
    assert recovery.response_model is accounting.ReservationRecoveryResponse
    with pytest.raises(ValueError):
        accounting.ReservationRecoveryBody.model_validate({
            "reason": "terminal venue evidence confirmed", "actor": "spoofed",
        })


@pytest.mark.parametrize("mode", ["off", "observe", "invalid"])
def test_orphan_recovery_service_rejects_non_enforce_mode_before_transport(
    monkeypatch, mode,
):
    class Transport:
        def __init__(self):
            self.calls = []

        def recover_orphaned_reservation(self, **kwargs):
            self.calls.append(kwargs)
            raise AssertionError("transport must not be called")

    transport = Transport()
    monkeypatch.setattr(
        accounting_admin,
        "get_settings",
        lambda: type("Settings", (), {"capital_reservation_mode": mode})(),
    )
    service = AccountingAdminService(transport=transport)

    with pytest.raises(AccountingUnavailable, match="enforce mode"):
        service.recover_orphaned_reservation(
            pool_id=str(uuid4()), reservation_id=uuid4(), actor="admin",
            reason="terminal venue evidence confirmed",
        )

    assert transport.calls == []


def test_orphan_recovery_route_rejects_observe_mode_before_transport(monkeypatch):
    class Transport:
        def __init__(self):
            self.calls = []

        def recover_orphaned_reservation(self, **kwargs):
            self.calls.append(kwargs)
            raise AssertionError("transport must not be called")

    transport = Transport()
    monkeypatch.setattr(
        accounting_admin,
        "get_settings",
        lambda: type("Settings", (), {"capital_reservation_mode": "observe"})(),
    )
    accounting.set_accounting_service_for_tests(AccountingAdminService(transport=transport))
    try:
        with pytest.raises(HTTPException) as failure:
            accounting.recover_orphaned_reservation(
                pool_id=uuid4(), reservation_id=uuid4(),
                body=accounting.ReservationRecoveryBody(
                    reason="terminal venue evidence confirmed",
                ),
                _auth={"sub": "admin"}, _csrf=None,
            )
        assert failure.value.status_code == 503
        assert transport.calls == []
    finally:
        accounting.set_accounting_service_for_tests(None)


def test_execute_failure_is_recorded_through_protected_transport():
    class Transport:
        def __init__(self):
            self.failed = []

        def execute_capital_adjustment(self, **kwargs):
            raise RuntimeError("injected execute failure")

        def fail_capital_adjustment(self, **kwargs):
            self.failed.append(kwargs)
            return True

    transport = Transport()
    service = AccountingAdminService(transport=transport)
    pool_id = str(uuid4())
    preview_id = uuid4()
    with pytest.raises(RuntimeError, match="injected"):
        service.execute_capital_adjustment(
            pool_id=pool_id, actor="operator-a", reason="rebalance",
            preview_id=preview_id, preview_token="opaque",
            targets=[{
                "strategy_id": "S3", "target_realized_wallet": "100.000",
            }],
        )
    assert transport.failed == [{
        "pool_id": pool_id,
        "preview_id": str(preview_id),
        "operator_identity": "operator-a",
        "preview_token_hash": _hash("opaque"),
        "detail": "capital adjustment transaction rolled back: RuntimeError",
    }]
