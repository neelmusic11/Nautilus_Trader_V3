"""PF3.2/PF3.3 static/non-live restart and desired-state contract tests."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import types

import pytest


REPO = Path(__file__).resolve().parents[3]
COMMANDS_SOURCE = REPO / "nui/manager/commands.py"
RECONCILER_SOURCE = REPO / "nui/manager/order_reconciler.py"
FIXTURE = REPO / "tests/v4/fixtures/native_state_restart_cases.json"


def _load_static_commands():
    """Load the PF3.2 pure seam without requiring the runtime dependency graph."""
    module_name = "nui.manager._pf32_static_commands_restart"
    fastapi_stub = types.ModuleType("fastapi")

    class HTTPException(Exception):
        def __init__(self, status_code=None, detail=None):
            self.status_code = status_code
            self.detail = detail
            super().__init__(detail)

    fastapi_stub.HTTPException = HTTPException
    db_stub = types.ModuleType("nui.manager.db")
    db_stub.get_db = lambda: None
    previous = {
        key: sys.modules.get(key) for key in ("fastapi", "nui.manager.db", module_name)
    }
    sys.modules["fastapi"] = fastapi_stub
    sys.modules["nui.manager.db"] = db_stub
    try:
        spec = importlib.util.spec_from_file_location(module_name, COMMANDS_SOURCE)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        for key, value in previous.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value


commands = _load_static_commands()


def _load_static_reconciler():
    """Load the PF3.3 pure seam without invoking reconciliation I/O."""
    module_name = "nui.manager._pf33_static_order_reconciler_restart"
    previous = sys.modules.get(module_name)
    try:
        spec = importlib.util.spec_from_file_location(module_name, RECONCILER_SOURCE)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        if previous is None:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = previous


reconciler = _load_static_reconciler()


def _evaluate():
    evaluate = getattr(commands, "evaluate_lifecycle_control", None)
    assert callable(evaluate), "PF3.2 lifecycle evaluator is not implemented"
    return evaluate


def _build_native_state():
    build = getattr(reconciler, "build_native_state_evidence", None)
    assert callable(build), "PF3.3 native state evidence builder is not implemented"
    return build


def _evaluate_native_restart():
    evaluate = getattr(commands, "evaluate_native_restart_control", None)
    assert callable(evaluate), "PF3.3 native restart evaluator is not implemented"
    return evaluate


def _fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_start_from_offline_is_supervisor_owned() -> None:
    result = _evaluate()(
        "start",
        observed_state="offline",
        supervisor_owned=True,
        persistence_succeeded=True,
    )

    assert result == {
        "outcome": "queued",
        "desired_state": "RUNNING",
        "dispatch_owner": "supervisor",
        "dispatch": "start_offline_runner",
        "entry_ready": False,
    }


def test_start_from_offline_is_denied_to_a_manager_direct_dispatcher() -> None:
    result = _evaluate()(
        "start",
        observed_state="offline",
        supervisor_owned=False,
    )

    assert result["outcome"] == "failed"
    assert result["reason"] == "supervisor_required"
    assert result["entry_ready"] is False


def test_durable_stop_fences_restart_without_flattening_or_history_deletion() -> None:
    result = _evaluate()(
        "stop",
        observed_state="running",
        restart_policy="unless-stopped",
        restart_fenced=True,
        persistence_succeeded=True,
    )

    assert result == {
        "outcome": "queued",
        "desired_state": "STOPPED",
        "restart_fenced": True,
        "auto_restart_allowed": False,
        "flatten": False,
        "history_deleted": False,
    }


def test_resume_and_restart_require_fresh_complete_reconciliation() -> None:
    evaluate = _evaluate()
    resume = evaluate(
        "resume",
        observed_state="paused",
        reconciliation_complete=False,
        gates_current=True,
    )
    restart = evaluate(
        "restart",
        observed_state="stopped",
        reconciliation_complete=True,
        gates_current=False,
        uncertain_commands=1,
    )

    assert resume["outcome"] == "failed"
    assert resume["reason"] == "reconciliation_incomplete"
    assert resume["entry_ready"] is False
    assert restart["outcome"] == "failed"
    assert restart["reason"] == "fresh_gates_required"
    assert restart["entry_ready"] is False


def test_unknown_observation_is_not_treated_as_stopped() -> None:
    result = _evaluate()("start", observed_state="unrecognized", supervisor_owned=True)

    assert result == {
        "outcome": "failed",
        "reason": "invalid_observed_state",
        "entry_ready": False,
    }


def test_restart_reconciles_before_entry_readiness() -> None:
    result = _evaluate()(
        "restart",
        observed_state="stopped",
        reconciliation_complete=True,
        gates_current=True,
        uncertain_commands=0,
        persistence_succeeded=True,
        supervisor_owned=True,
        generation="g-1", expected_generation="g-1",
    )

    assert result == {
        "outcome": "queued",
        "desired_state": "RUNNING",
        "dispatch": "restart_after_reconciliation",
        "entry_ready": False,
        "reconcile_before_entries": True,
    }


def test_native_state_evidence_preserves_native_identity_and_has_no_parallel_position_book() -> (
    None
):
    build = _build_native_state()
    evidence = build(
        order_phase="partially_filled",
        native_orders=[
            {
                "native_id": "order-17",
                "status": "PARTIALLY_FILLED",
                "phase": "partially_filled",
                "quantity": "2.5",
            }
        ],
        native_positions=[
            {
                "native_id": "position-3",
                "status": "OPEN",
                "quantity": "2.0",
            }
        ],
        native_protection=[
            {
                "native_id": "stop-8",
                "status": "ACTIVE",
                "position_native_id": "position-3",
                "quantity": "2.0",
            }
        ],
        pending_commands=[],
        reconciliation_complete=True,
        generation="recon-17",
    )

    assert evidence["authority"] == "nautilus_trader"
    assert evidence["position_authority"] == "nautilus_trader"
    assert evidence["protection_authority"] == "nautilus_trader"
    assert evidence["order_phase"] == "partially_filled"
    assert evidence["generation"] == "recon-17"
    assert evidence["orders"] == [
        {
            "native_id": "order-17",
            "status": "PARTIALLY_FILLED",
            "phase": "partially_filled",
        }
    ]
    assert evidence["positions"] == [{"native_id": "position-3", "status": "OPEN"}]
    assert evidence["protection"] == [
        {
            "native_id": "stop-8",
            "status": "ACTIVE",
            "position_native_id": "position-3",
        }
    ]
    assert "quantity" not in evidence
    assert all(
        "quantity" not in row
        for row in evidence["orders"] + evidence["positions"] + evidence["protection"]
    )
    assert evidence["complete"] is True


@pytest.mark.parametrize(
    "phase",
    _fixture()["native_order_phases"],
    ids=lambda phase: f"phase-{phase}",
)
def test_restart_preserves_native_state_at_every_order_phase(phase: str) -> None:
    case = _fixture()["preservation_case"]
    build = _build_native_state()
    evaluate = _evaluate_native_restart()
    native_input = dict(case["native_input"])
    native_input["native_orders"] = [
        {**native_input["native_orders"][0], "phase": phase}
    ]
    evidence = build(order_phase=phase, **native_input)
    result = evaluate(
        "restart",
        observed_state=case["observed_state"],
        desired_state=case["desired_state"],
        native_state=evidence,
        supervisor_owned=True,
    )

    for key, expected in case["expected"].items():
        assert result[key] == expected
    assert result["preserved_native_ids"] == {
        "orders": ["order-1"],
        "positions": ["position-1"],
        "protection": ["stop-1"],
    }


@pytest.mark.parametrize(
    "case", _fixture()["failure_cases"], ids=lambda case: case["id"]
)
def test_restart_state_failure_cases_fail_closed(case: dict) -> None:
    build = _build_native_state()
    evaluate = _evaluate_native_restart()
    inputs = case["inputs"]
    evidence = build(
        order_phase=inputs.get("order_phase", "filled"),
        **inputs["native_input"],
    )
    for key, value in inputs.get("native_state_override", {}).items():
        evidence[key] = value
    result = evaluate(
        inputs["action"],
        observed_state=inputs["observed_state"],
        desired_state=inputs["desired_state"],
        native_state=evidence,
        operator_stop=inputs.get("operator_stop", False),
        risk_stop=inputs.get("risk_stop", False),
        supervisor_owned=inputs.get("supervisor_owned", True),
    )

    for key, expected in case["expected"].items():
        assert result[key] == expected


def test_native_state_builder_rejects_unknown_phase_and_missing_generation() -> None:
    build = _build_native_state()
    base = _fixture()["preservation_case"]["native_input"]
    with pytest.raises(ValueError, match="unknown_order_phase"):
        build(order_phase="not-a-native-phase", **base)
    with pytest.raises(ValueError, match="generation"):
        build(order_phase="filled", **{**base, "generation": ""})
    with pytest.raises(ValueError, match="unknown_order_phase"):
        build(
            order_phase="filled",
            **{
                **base,
                "native_orders": [
                    {**base["native_orders"][0], "phase": "not-a-native-phase"}
                ],
            },
        )
