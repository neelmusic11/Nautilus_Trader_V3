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
        operator_stop=False,
        risk_stop=False,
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

    _assert_denied(result)
    for key, expected in case["expected"].items():
        assert result[key] == expected


@pytest.fixture(params=["restart", "resume"])
def decide(request):
    def evaluate(state, **overrides):
        flags = {"operator_stop": False, "risk_stop": False, "supervisor_owned": True}
        flags.update(overrides)
        return _evaluate_native_restart()(
            request.param,
            observed_state="paused" if request.param == "resume" else "stopped",
            desired_state="RUNNING",
            native_state=state,
            **flags,
        )

    return evaluate


@pytest.fixture
def evidence():
    return _build_native_state()(order_phase="filled", **_fixture()["preservation_case"]["native_input"])


def test_explicit_empty_inventories_are_valid(decide):
    state = _build_native_state()(
        order_phase="filled", native_orders=[], native_positions=[], native_protection=[],
        pending_commands=[], reconciliation_complete=True, generation="recon-flat",
    )
    result = decide(state)
    assert result["outcome"] == "queued" and result["native_state_preserved"] is True
    assert result["entry_ready"] is False


def _assert_denied(result):
    assert result["outcome"] in {"failed", "blocked"}
    assert result["entry_ready"] is False
    assert "dispatch" not in result and not result.get("native_state_preserved")


@pytest.mark.parametrize("action", ["restart", "resume"])
@pytest.mark.parametrize("observed", [
    "offline", "stopped", "running", "paused", "killed", "reducing", "KILLED", "REDUCING",
])
def test_native_observation_matrix(action, observed, evidence):
    result = _evaluate_native_restart()(
        action, observed_state=observed, desired_state="RUNNING", native_state=evidence,
        operator_stop=False, risk_stop=False, supervisor_owned=True,
    )
    if observed.lower() in {"killed", "reducing"}:
        assert result["reason"] == "safety_stop_active"
        assert result["desired_state"] == observed.upper()
        assert result["protection"] == "managed_until_flat_or_replaced"
        assert result["venue_mutation"] is False
        _assert_denied(result)
    elif (action, observed) in {("resume", "paused"), ("restart", "stopped"), ("restart", "running")}:
        assert result["outcome"] == "queued"
        assert result["entry_ready"] is False and result["reconcile_before_entries"] is True
        assert result["native_state_preserved"] is True
        if action == "resume":
            assert "dispatch" not in result
        else:
            assert result["dispatch"] == "restart_after_native_state_reconciliation"
    else:
        _assert_denied(result)


@pytest.mark.parametrize("missing", [
    ("positions", "protection"), ("pending_commands", "uncertain_commands"),
    ("orders",), ("positions",), ("protection",), ("pending_commands",), ("uncertain_commands",),
])
def test_inventories_and_count_must_be_explicit(decide, evidence, missing):
    for key in missing:
        del evidence[key]
    _assert_denied(decide(evidence))


@pytest.mark.parametrize("key,bad", [
    ("orders", {}), ("positions", False), ("protection", ""), ("pending_commands", None),
    ("orders", 0), ("positions", ()), ("pending_commands", [None]),
    ("generation", 1), ("generation", ["recon"]), ("generation", "a\x00b"),
    ("uncertain_commands", False),
    ("uncertain_commands", 0.0), ("complete", 1), ("reconciliation_complete", 1),
])
def test_wrong_evidence_shapes_fail_closed(decide, evidence, key, bad):
    evidence[key] = bad
    _assert_denied(decide(evidence))


@pytest.mark.parametrize("status", ["PENDING", "UNCERTAIN", "DISPATCHED", "QUEUED", "CLAIMED"])
def test_pending_rows_cannot_be_hidden_by_zero_count(decide, status):
    inputs = _fixture()["preservation_case"]["native_input"]
    inputs["pending_commands"] = [{"native_id": "c", "status": status}]
    state = _build_native_state()(order_phase="filled", **inputs)
    assert state["uncertain_commands"] == 1
    result = decide(state)
    _assert_denied(result)
    assert result["reason"] == "uncertain_native_command"
    state["uncertain_commands"] = 0
    _assert_denied(decide(state))


@pytest.mark.parametrize("key", ["orders", "positions", "protection", "pending_commands"])
def test_duplicate_native_identity_denied(decide, evidence, key):
    if key == "pending_commands":
        evidence[key] = [{"native_id": "c", "status": "PENDING"}]
    evidence[key].append(evidence[key][0].copy())
    result = decide(evidence)
    _assert_denied(result)
    if key == "pending_commands":
        assert result["reason"] == "invalid_native_state_evidence"


@pytest.mark.parametrize("key,field,bad", [
    ("orders", "native_id", 7), ("orders", "native_id", " order-1"),
    ("orders", "status", None), ("orders", "status", "INVALID"),
    ("orders", "phase", "bogus"), ("orders", "phase", None),
    ("positions", "native_id", []), ("positions", "status", " "),
    ("positions", "status", "UNKNOWN"), ("positions", "status", True),
    ("positions", "status", "CLOSED"),
    ("protection", "position_native_id", 1), ("protection", "native_id", {}),
    ("protection", "status", []), ("protection", "status", "ACT\u0131VE"),
    ("protection", "position_native_id", None),
    ("pending_commands", "status", "UNKNOWN"), ("pending_commands", "native_id", False),
])
def test_reject_malformed_rows_at_both_boundaries(decide, evidence, key, field, bad):
    inputs = _fixture()["preservation_case"]["native_input"]
    source = "native_" + key if key != "pending_commands" else key
    if key == "pending_commands":
        evidence[key] = [{"native_id": "c", "status": "PENDING"}]
    row = evidence[key][0]
    if bad is None:
        del row[field]
    else:
        row[field] = bad
    result = decide(evidence)
    _assert_denied(result)
    if key == "pending_commands":
        assert result["reason"] == "invalid_native_state_evidence"
    inputs[source] = evidence[key]
    with pytest.raises(ValueError):
        _build_native_state()(order_phase="filled", **inputs)


@pytest.mark.parametrize("key,bad", [
    ("native_orders", None), ("native_positions", {}), ("native_protection", ""),
    ("pending_commands", False), ("pending_commands", 0), ("generation", 42),
    ("generation", "a\x00b"),
])
def test_builder_must_not_normalize_missing_proof_to_empty(key, bad):
    inputs = _fixture()["preservation_case"]["native_input"]
    inputs[key] = bad
    with pytest.raises(ValueError):
        _build_native_state()(order_phase="filled", **inputs)


@pytest.mark.parametrize("key,value", [
    ("operator_stop", 0), ("risk_stop", None), ("operator_stop", ""),
    ("risk_stop", []), ("supervisor_owned", "false"), ("supervisor_owned", 1),
])
def test_restart_requires_exact_boolean_controls(decide, evidence, key, value):
    _assert_denied(decide(evidence, **{key: value}))


@pytest.mark.parametrize("action", ["restart", "resume"])
@pytest.mark.parametrize("missing", ["operator_stop", "risk_stop", "supervisor_owned"])
def test_restart_requires_explicit_controls(action, evidence, missing):
    controls = {"operator_stop": False, "risk_stop": False, "supervisor_owned": True}
    del controls[missing]
    result = _evaluate_native_restart()(
        action, observed_state="paused" if action == "resume" else "stopped",
        desired_state="RUNNING", native_state=evidence, **controls,
    )
    _assert_denied(result)


@pytest.mark.parametrize("action", ["restart", "resume"])
@pytest.mark.parametrize("field", ["action", "observed_state", "desired_state"])
@pytest.mark.parametrize("defect", ["unicode", "control", "coercible"])
def test_lifecycle_requires_ascii_tokens_before_normalization(evidence, action, field, defect):
    args = {"action": action, "observed_state": "paused" if action == "resume" else "stopped",
            "desired_state": "RUNNING"}
    token = args[field]

    class Coercible:
        def __str__(self):
            return token

    if defect == "unicode":
        args[field] = "RUNN\u0131NG" if field == "desired_state" else "\u00a0" + token
    elif defect == "control":
        args[field] = token + "\n"
    else:
        args[field] = Coercible()
    result = _evaluate_native_restart()(
        **args, native_state=evidence, operator_stop=False, risk_stop=False, supervisor_owned=True,
    )
    assert result["entry_ready"] is False
    assert result["outcome"] == "failed"


@pytest.mark.parametrize("action", ["restart", "resume"])
@pytest.mark.parametrize("operator,risk", [(True, False), (False, True), (True, True)])
@pytest.mark.parametrize("defect", ["none", "snapshot", "desired", "observed", "supervisor"])
def test_persisted_stops_survive_other_restart_failures(evidence, action, operator, risk, defect):
    stopped_state = "STOPPED" if operator else "REDUCING"
    result = _evaluate_native_restart()(
        action,
        native_state=None if defect == "snapshot" else evidence,
        desired_state=stopped_state if defect == "desired" else "RUNNING",
        observed_state=None if defect == "observed" else "paused",
        supervisor_owned=defect != "supervisor",
        operator_stop=operator,
        risk_stop=risk,
    )
    assert result["outcome"] == "blocked"
    assert result["entry_ready"] is False
    assert result["venue_mutation"] is False
    assert result["desired_state"] == stopped_state
    if operator:
        assert result.get("restart_fenced") is True
    if risk:
        assert result.get("protection") == "managed_until_flat_or_replaced"


@pytest.mark.parametrize("defect", [
    "second_leg", "missing_inventory", "invalid_status", "unobserved_leg", "flat_with_active_stop",
])
def test_unprotected_leg_remains_reducing(decide, evidence, defect):
    if defect == "second_leg":
        evidence["positions"].append({"native_id": "leg-2", "status": "OPEN"})
    elif defect == "unobserved_leg":
        evidence["protection"].append({
            **evidence["protection"][0], "native_id": "stop-2", "position_native_id": "unobserved",
        })
    elif defect == "flat_with_active_stop":
        evidence["positions"] = []
    elif defect == "missing_inventory":
        del evidence["protection"]
    else:
        del evidence["protection"][0]["status"]
    result = decide(evidence)
    _assert_denied(result)
    assert result["desired_state"] == "REDUCING"
    assert result["reason"] == "protection_not_attested"


@pytest.mark.parametrize("layout", ["flat", "same_leg", "other_leg"])
@pytest.mark.parametrize("pending_first", [True, False])
def test_pending_protection_prevents_preservation(decide, evidence, layout, pending_first):
    if layout == "flat":
        evidence.update(orders=[], positions=[], protection=[])
    stops = evidence["protection"]
    stops.insert(0 if pending_first else len(stops), {
        "native_id": "stop-pending",
        "position_native_id": "leg-2" if layout == "other_leg" else "position-1",
        "status": "pending" if pending_first else "PENDING",
    })
    result = decide(evidence)
    _assert_denied(result)
    assert result["outcome"] == "blocked"
    assert result["reason"] == "protection_not_attested"
    assert result["desired_state"] == "REDUCING"
    assert result["venue_mutation"] is False


@pytest.mark.parametrize("status", ["ACCEPTED", "CANCELED"])
def test_resolved_pending_protection_preserves_active_replacement(decide, evidence, status):
    evidence["protection"].append({
        "native_id": "stop-2", "position_native_id": "position-1", "status": status,
    })
    result = decide(evidence)
    assert result["outcome"] == "queued" and result["entry_ready"] is False
    assert result["preserved_native_ids"]["protection"] == ["stop-1", "stop-2"]


@pytest.mark.parametrize(("count", "reason"), [
    (1, "uncertain_native_command"),
    (0, "invalid_uncertain_command_evidence"),
    (True, "invalid_uncertain_command_evidence"),
])
def test_pending_protection_does_not_mask_unsettled_commands(decide, evidence, count, reason):
    evidence["protection"][0]["status"] = "PENDING"
    evidence["pending_commands"] = [{"native_id": "cmd-1", "status": "UNCERTAIN"}]
    evidence["uncertain_commands"] = count
    result = decide(evidence)
    _assert_denied(result)
    assert result["outcome"] == "failed" and result["reason"] == reason
    assert result["desired_state"] == "STOPPED_OR_REDUCING"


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


@pytest.mark.parametrize("phase", ["ac\u212anowledged", "filled\x1f", "filled\n", " filled"])
@pytest.mark.parametrize("row_phase", [False, True])
def test_reject_non_token_order_phase_before_normalization(decide, evidence, phase, row_phase):
    inputs = _fixture()["preservation_case"]["native_input"]
    inputs["order_phase"] = "filled"
    if row_phase:
        inputs["native_orders"][0]["phase"] = phase
        evidence["orders"][0]["phase"] = phase
    else:
        inputs["order_phase"] = phase
        evidence["order_phase"] = phase
    _assert_denied(decide(evidence))
    with pytest.raises(ValueError, match="unknown_order_phase"):
        _build_native_state()(**inputs)


@pytest.mark.parametrize("action", ["restart", "resume"])
@pytest.mark.parametrize("observed", ["killed", "reducing"])
@pytest.mark.parametrize("operator,risk", [(False, False), (True, False), (False, True), (True, True)])
def test_native_observation_latch_survives_conflicting_controls(action, observed, operator, risk):
    result = _evaluate_native_restart()(
        action, observed_state=observed, desired_state="RUNNING", native_state=None,
        operator_stop=operator, risk_stop=risk, supervisor_owned=False,
    )
    _assert_denied(result)
    assert result["desired_state"] == observed.upper()
    assert result["protection"] == "managed_until_flat_or_replaced"
    assert result["venue_mutation"] is False
    if operator:
        assert result["restart_fenced"] is True
