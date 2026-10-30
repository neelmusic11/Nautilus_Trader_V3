"""Manager API contract for fixed-capital adjustments."""
from __future__ import annotations

from uuid import uuid4

import pytest

from fastapi.routing import APIRoute

from nui.manager.routers import accounting
from nui.manager.accounting_admin import AccountingAdminService, _hash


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
