"""PF4.2 static/non-live risk-stop and terminal-protection contract tests."""

from __future__ import annotations

from copy import deepcopy
import importlib
import inspect
import json
from pathlib import Path
import sys
import types
from typing import Any

import pytest


REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests/v4/fixtures/risk_stop_protection_cases.json"
SCHEMA_VERSION = "nt-v4-pf4-risk-stop-protection/v1"

EXPECTED_CASE_IDS = {
    "active_entry_under_limit",
    "oversize_entry_denied_before_native",
    "operator_stop_blocks_entry",
    "operator_stop_allows_reduce_only_exit",
    "risk_stop_blocks_entry",
    "risk_stop_requires_protection_evidence",
    "killed_latch_survives_restart",
    "killed_reset_requires_authorization",
    "authorized_reset_is_only_a_pure_approval",
    "missing_persistent_stop_state_fails_closed",
    "malformed_persistent_stop_state_fails_closed",
    "native_risk_unready_blocks_entry",
    "invalid_order_size_fails_closed",
    "restart_requires_supervisor",
}


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise AssertionError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _fixture() -> dict[str, Any]:
    raw = json.loads(
        FIXTURE.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys
    )
    assert set(raw) == {
        "schema_version",
        "task",
        "status",
        "base_request",
        "cases",
        "protection_cases",
    }
    assert raw["schema_version"] == SCHEMA_VERSION
    assert raw["task"] == "V4-PF4.2"
    assert raw["status"] == "offline_adversarial_fixture_only"
    assert isinstance(raw["base_request"], dict)
    assert isinstance(raw["cases"], list)
    assert isinstance(raw["protection_cases"], list)
    return raw


def _merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def _load_static_commands() -> Any:
    """Load the pure PF4.2 seam without the runtime dependency graph."""
    module_name = "nui.manager._pf42_static_commands"
    fastapi_stub = types.ModuleType("fastapi")

    class HTTPException(Exception):
        def __init__(self, status_code: int | None = None, detail: Any = None):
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
        spec = importlib.util.spec_from_file_location(
            module_name, REPO / "nui/manager/commands.py"
        )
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


def _commands() -> Any:
    return _load_static_commands()


def _reconciler() -> Any:
    return importlib.import_module("nui.manager.order_reconciler")


def test_machine_readable_fixture_covers_pf42_failure_surface() -> None:
    raw = _fixture()
    cases = raw["cases"]
    ids = [case["id"] for case in cases]
    assert len(ids) == len(set(ids))
    assert set(ids) == EXPECTED_CASE_IDS
    for case in cases:
        assert set(case) == {"id", "request_patch", "expected"}
        assert isinstance(case["request_patch"], dict)
        assert isinstance(case["expected"], dict)

    protection_ids = [case["id"] for case in raw["protection_cases"]]
    assert len(protection_ids) == len(set(protection_ids))
    assert set(protection_ids) == {
        "all_native_legs_protected",
        "one_native_leg_unprotected",
        "unrelated_protection_does_not_qualify",
        "incomplete_reconciliation_fails_closed",
        "wrong_protection_authority_fails_closed",
    }


@pytest.mark.parametrize(
    "case",
    _fixture()["cases"],
    ids=lambda case: case["id"],
)
def test_risk_stop_cases_are_fail_closed_and_non_live(case: dict[str, Any]) -> None:
    request = _merge(_fixture()["base_request"], case["request_patch"])
    result = _commands().evaluate_risk_stop_control(**request)

    for key, expected in case["expected"].items():
        assert result[key] == expected
    assert result["native_dispatch"] is False
    assert result["venue_mutation"] is False
    if result["outcome"] not in {
        "admitted_to_native_risk",
        "allowed",
        "reset_authorized",
    }:
        assert result["entry_admitted"] is False


@pytest.mark.parametrize(
    "case",
    _fixture()["protection_cases"],
    ids=lambda case: case["id"],
)
def test_terminal_protection_requires_complete_native_coverage(
    case: dict[str, Any],
) -> None:
    result = _reconciler().evaluate_native_protection_coverage(**case["inputs"])

    for key, expected in case["expected"].items():
        assert result[key] == expected
    assert result["authority"] == "nautilus_trader"
    assert result["protection_authority"] == "nautilus_trader"
    assert result["venue_mutation"] is False
    if result["outcome"] != "attested":
        assert result["all_legs_qualified"] is False


def test_risk_stop_and_native_protection_seams_compose_without_dispatch() -> None:
    raw = _fixture()
    base = raw["base_request"]
    coverage = _reconciler().evaluate_native_protection_coverage(
        native_positions=[{"native_id": "position-1", "status": "OPEN"}],
        native_protection=[
            {
                "native_id": "stop-1",
                "status": "ACTIVE",
                "position_native_id": "position-1",
            }
        ],
        reconciliation_complete=True,
        generation=base["stop_snapshot"]["generation"],
    )
    result = _commands().evaluate_risk_stop_control(
        action="protection",
        observed_state="reducing",
        desired_state="REDUCING",
        stop_snapshot={**base["stop_snapshot"], "state": "REDUCING", "risk_stop": True},
        native_risk_ready=False,
        protection_evidence=coverage,
    )

    assert result["outcome"] == "allowed"
    assert result["protection_admitted"] is True
    assert result["entry_admitted"] is False
    assert result["native_dispatch"] is False
    assert result["venue_mutation"] is False


def test_entry_requires_explicit_native_authority_evidence() -> None:
    request = _merge(_fixture()["base_request"], {})
    request["native_authority"] = "parallel_engine"
    result = _commands().evaluate_risk_stop_control(**request)

    assert result["outcome"] == "blocked"
    assert result["reason"] == "native_authority_required"
    assert result["entry_admitted"] is False
    assert result["native_dispatch"] is False


def test_protection_summary_flags_without_attested_leg_ids_fail_closed() -> None:
    base = _fixture()["base_request"]
    result = _commands().evaluate_risk_stop_control(
        action="protection",
        observed_state="reducing",
        desired_state="REDUCING",
        stop_snapshot={**base["stop_snapshot"], "state": "REDUCING", "risk_stop": True},
        protection_evidence={
            "authority": "nautilus_trader",
            "protection_authority": "nautilus_trader",
            "complete": True,
            "all_legs_qualified": True,
            "generation": str(base["stop_snapshot"]["generation"]),
        },
    )

    assert result["outcome"] == "blocked"
    assert result["reason"] == "protection_not_attested"
    assert result["protection_admitted"] is False


def test_protection_admission_requires_all_qualified_leg_ids() -> None:
    base = _fixture()["base_request"]
    coverage = _reconciler().evaluate_native_protection_coverage(
        native_positions=[{"native_id": "position-1", "status": "OPEN"}],
        native_protection=[
            {
                "native_id": "stop-1",
                "status": "ACTIVE",
                "position_native_id": "position-1",
            }
        ],
        reconciliation_complete=True,
        generation=base["stop_snapshot"]["generation"],
    )
    coverage["qualified_position_ids"] = []
    result = _commands().evaluate_risk_stop_control(
        action="protection",
        observed_state="reducing",
        desired_state="REDUCING",
        stop_snapshot={**base["stop_snapshot"], "state": "REDUCING", "risk_stop": True},
        protection_evidence=coverage,
    )

    assert result["outcome"] == "blocked"
    assert result["reason"] == "protection_not_attested"
    assert result["protection_admitted"] is False


@pytest.mark.parametrize("value", ["false", "true", 1, [True], {"ok": True}, None])
@pytest.mark.parametrize("field", ["reset_authorized", "supervisor_owned"])
def test_stop_evidence_requires_explicit_reset_authority(field, value):
    request = _fixture()["base_request"]
    request.update(action="reset", observed_state="killed", desired_state="KILLED",
                   reset_authorized=True)
    request["stop_snapshot"].update(state="KILLED", terminal_latch=True, risk_stop=True)
    request[field] = value
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["outcome"] == "blocked"
    assert result["desired_state"] == "KILLED"
    assert not result.get("latch_cleared") and not result["venue_mutation"]


@pytest.mark.parametrize("field", ["observed_state", "desired_state"])
@pytest.mark.parametrize("state", ["KILLED", "PAUSED", "REDUCING", "STOPPED", "OFFLINE"])
def test_stop_evidence_active_snapshot_cannot_override_stops(field, state):
    request = _fixture()["base_request"]
    request[field] = state
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["outcome"] == "blocked"
    assert result["entry_admitted"] is False
    assert not result["venue_mutation"]


@pytest.mark.parametrize("field", ["requested_quantity", "maximum_quantity"])
@pytest.mark.parametrize("value", [1.0, 1, "1e0", " 1", "1_0e-1", "+1", "１"])
def test_stop_evidence_exact_quantity_strings_only(field, value):
    request = _fixture()["base_request"]
    request[field] = value
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["reason"] == "invalid_order_size"
    assert result["entry_admitted"] is False


@pytest.mark.parametrize("bad", [1, True, ["id"], " id ", {"id": "id"}])
def test_stop_evidence_requires_exact_identity(bad):
    request = _fixture()["base_request"]
    request["stop_snapshot"]["evidence_id"] = bad
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["reason"] == "invalid_persisted_stop_state"
    assert result["entry_admitted"] is False


@pytest.mark.parametrize("field,bad", [
    ("supervisor_owned", "false"), ("supervisor_owned", 1),
    ("observed_state", "killed"), ("observed_state", "paused"),
    ("observed_state", "reducing"), ("desired_state", "KILLED"),
    ("desired_state", "STOPPED"),
])
def test_stop_evidence_restart_requires_consistent_clearance(field, bad):
    request = _fixture()["base_request"]
    request.update(action="restart", observed_state="offline")
    assert _commands().evaluate_risk_stop_control(**request)["outcome"] == "allowed"
    request[field] = bad
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["outcome"] == "blocked"
    assert not result["native_dispatch"] and not result["entry_admitted"]


@pytest.mark.parametrize("change", [
    "duplicate", "space", "empty", "generation", "stale", "mutation", "reason", "authority",
    "hidden",
])
def test_stop_evidence_protection_is_bound_to_distinct_legs(change):
    request = _fixture()["base_request"]
    request.update(action="protection", observed_state="killed", desired_state="KILLED")
    request["stop_snapshot"].update(state="KILLED", terminal_latch=True, risk_stop=True)
    evidence = _reconciler().evaluate_native_protection_coverage(
        native_positions=[{"native_id": "leg", "status": "OPEN"}],
        native_protection=[{
            "native_id": "stop", "status": "ACTIVE", "position_native_id": "leg",
        }],
        reconciliation_complete=True, generation="12",
    )
    request["protection_evidence"] = evidence
    assert _commands().evaluate_risk_stop_control(**request)["protection_admitted"]
    if change == "duplicate":
        evidence["qualified_position_ids"].append("leg")
    elif change == "generation":
        evidence["generation"] = 12
    elif change == "stale":
        evidence["generation"] = "11"
    elif change == "reason":
        evidence["reason"] = "reconciliation_incomplete"
    elif change == "authority":
        request["native_authority"] = "parallel_engine"
    elif change == "mutation":
        evidence["venue_mutation"] = True
    else:
        for field in ("required_position_ids", "qualified_position_ids"):
            evidence[field] = {"space": [" "], "hidden": ["le\x00g"], "empty": []}[change]
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["outcome"] == "blocked"
    assert result["desired_state"] == "KILLED"
    assert result["protection_admitted"] is False


@pytest.mark.parametrize("action,field", [
    ("entry", "native_risk_ready"), ("restart", "supervisor_owned"),
    ("reset", "supervisor_owned"), ("reset", "reset_authorized"),
])
def test_stop_evidence_missing_clearance_is_not_permission(action, field):
    request = _fixture()["base_request"]
    request.update(action=action, reset_authorized=True)
    if action == "reset":
        request.update(observed_state="killed", desired_state="KILLED")
        request["stop_snapshot"].update(state="KILLED", terminal_latch=True, risk_stop=True)
    elif action == "restart":
        request["observed_state"] = "offline"
    del request[field]
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["outcome"] == "blocked"
    assert result["native_dispatch"] is False


def test_stop_evidence_preserves_precision_and_reduce_only():
    request = _fixture()["base_request"]
    request.update(requested_quantity="1.00000000000000000001", maximum_quantity="1")
    assert _commands().evaluate_risk_stop_control(**request)["reason"] == "order_size_exceeds_limit"
    request.update(action="reduce_only", observed_state="killed", desired_state="KILLED")
    request["stop_snapshot"].update(state="KILLED", terminal_latch=True, risk_stop=True)
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["desired_state"] == "KILLED" and result["reduce_only_admitted"]
    assert not result["entry_admitted"] and not result["venue_mutation"]


@pytest.mark.parametrize("action,field,value", [
    ("entry", "desired_state", "RUNNıNG"),
    ("restart", "desired_state", "RUNNıNG"),
    ("reset", "desired_state", "KıLLED"),
    ("reset", "observed_state", "KILLED"),
    ("reset", "desired_state", "RUNNING"),
    ("reset", "observed_state", "running"),
])
def test_stop_evidence_requires_consistent_ascii_states(action, field, value):
    request = _fixture()["base_request"]
    request.update(action=action, supervisor_owned=True, reset_authorized=True)
    if action == "reset":
        request.update(observed_state="killed", desired_state="KILLED")
        request["stop_snapshot"].update(state="KILLED", terminal_latch=True, risk_stop=True)
    elif action == "restart":
        request["observed_state"] = "offline"
    request[field] = value
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["outcome"] == "blocked"
    assert not result["entry_admitted"] and not result.get("latch_cleared")


@pytest.mark.parametrize("owner", [False, None, 1, "false"])
def test_stop_evidence_terminal_fence_precedes_supervisor(owner):
    request = _fixture()["base_request"]
    request.update(action="restart", observed_state="killed", supervisor_owned=owner)
    request["stop_snapshot"].update(state="KILLED", terminal_latch=True, risk_stop=True)
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["outcome"] == "blocked" and result["desired_state"] == "KILLED"
    assert result["restart_fenced"] is True


@pytest.mark.parametrize("authority", ["parallel_engine", "", None])
def test_stop_evidence_reduce_only_requires_native_authority(authority):
    request = _fixture()["base_request"]
    request.update(action="reduce_only", native_authority=authority)
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["outcome"] == "blocked"
    assert not result["reduce_only_admitted"] and not result["native_dispatch"]


@pytest.mark.parametrize("patch", [
    {"action": "reset"}, {"action": "unknown"}, {"action": "protection"},
    {"observed_state": []}, {"desired_state": {}}, {"desired_state": "RUNNıNG"},
    {"action": "exit", "desired_state": "unknown"},
    {"action": "reduce_only", "observed_state": "killed"},
])
def test_stop_evidence_no_reactivation_from_malformed_or_conflicting_control(patch):
    request = _fixture()["base_request"]
    request.update(patch)
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["desired_state"] in {"STOPPED_OR_REDUCING", "KILLED", "REDUCING"}
    assert not result["entry_admitted"] and not result["venue_mutation"]
    if patch.get("observed_state") == "killed":
        assert result["desired_state"] == "KILLED"
        assert result["reduce_only_admitted"] is True
    else:
        assert result["outcome"] == "blocked"


@pytest.mark.parametrize("field,value,admitted", [
    ("native_risk_ready", "false", False),
    ("native_risk_ready", 1, False),
    ("requested_quantity", "0.000", False),
    ("maximum_quantity", "0", False),
    ("requested_quantity", "2.00000000000000000000", True),
])
def test_stop_evidence_native_readiness_and_size_boundary(field, value, admitted):
    request = _fixture()["base_request"]
    request[field] = value
    result = _commands().evaluate_risk_stop_control(**request)
    assert result["entry_admitted"] is admitted
    assert not result["native_dispatch"] and not result["venue_mutation"]


def test_focused_pf42_suite_requires_python_assertions() -> None:
    if not __debug__:
        pytest.fail("PF4.2 safety assertions must not be disabled with -O")


def test_existing_strategy_routes_keep_the_terminal_latch_boundary() -> None:
    source = (REPO / "nui/manager/routers/strategies_2.py").read_text(encoding="utf-8")
    assert "def _require_terminal_latch_reset" in source
    assert source.count("_require_terminal_latch_reset(sid)") >= 2
    assert "require_terminal_latch_reset=True" in source
    assert "terminal KILLED/UNKNOWN state" in source


def test_pure_pf42_helpers_have_no_dispatch_or_persistence_side_channel() -> None:
    commands = _commands()
    reconciler = _reconciler()
    command_source = inspect.getsource(commands.evaluate_risk_stop_control)
    protection_source = inspect.getsource(
        reconciler.evaluate_native_protection_coverage
    )
    forbidden = {
        "get_db",
        "enqueue_command",
        "enqueue_durable_command",
        "submit_order",
        "requests",
        "socket",
    }
    assert forbidden.isdisjoint(command_source)
    assert forbidden.isdisjoint(protection_source)


@pytest.mark.parametrize("defect", [
    "extra", "closed", "missing_position", "confusable", "numeric", "whitespace", "inactive",
    "empty", "non_list", "control", "padded", "boolean", "float", "object", "duplicate",
])
def test_coverage_origin_rejects_malformed_current_evidence(defect):
    request = _fixture()["base_request"]
    request.update(action="protection", observed_state="killed", desired_state="KILLED")
    request["stop_snapshot"].update(state="KILLED", terminal_latch=True, risk_stop=True)
    position = {"native_id": "leg", "status": "OPEN"}
    stop = {"native_id": "stop", "status": "ACTIVE", "position_native_id": "leg"}
    positions, stops = [position], [stop]
    generation = request["stop_snapshot"]["generation"]
    if defect == "extra":
        stops.append(dict(stop, native_id="stop2", position_native_id="other"))
    elif defect == "closed":
        position["status"] = "CLOSED"
    elif defect == "missing_position":
        positions = []
    elif defect == "confusable":
        stop["status"] = "ACT\u0131VE"
    elif defect == "numeric":
        position["native_id"], stop["position_native_id"] = 2, "2"
    elif defect == "whitespace":
        stop["native_id"] = " stop"
    elif defect == "inactive":
        stops.append(dict(stop, native_id="stop2", status="INACTIVE"))
    elif defect == "empty":
        positions, stops = [], []
    elif defect == "non_list":
        positions = tuple(positions)
    elif defect == "control":
        position["native_id"] = stop["position_native_id"] = "le\x00g"
    elif defect == "duplicate":
        stops.append(stop.copy())
    else:
        generation = {"padded": " 12", "boolean": True, "float": 12.0, "object": [12]}[defect]

    receipt = _reconciler().evaluate_native_protection_coverage(
        native_positions=positions, native_protection=stops,
        generation=generation, reconciliation_complete=True,
    )
    assert receipt["outcome"] == "blocked"
    assert not receipt["complete"] and not receipt["all_legs_qualified"]
    assert not receipt["venue_mutation"]
    result = _commands().evaluate_risk_stop_control(**request, protection_evidence=receipt)
    assert result["desired_state"] == "KILLED" and not result["protection_admitted"]
    assert not result["entry_admitted"] and not result["native_dispatch"]


@pytest.mark.parametrize("generation", [12, "12", "recon-1", "a" * 64])
def test_coverage_origin_allows_multiple_active_orders_for_one_leg(generation):
    receipt = _reconciler().evaluate_native_protection_coverage(
        native_positions=[{"native_id": "leg", "status": "OPEN"}],
        native_protection=[
            {"native_id": status, "status": status, "position_native_id": "leg"}
            for status in ("WORKING", "ACTIVE")
        ],
        generation=generation, reconciliation_complete=True,
    )
    assert receipt["outcome"] == "attested" and receipt["generation"] == str(generation)
    assert receipt["qualified_position_ids"] == ["leg"] and not receipt["venue_mutation"]


@pytest.mark.parametrize("generation", [0, -1, 10**5000], ids=["zero", "negative", "oversize"])
def test_coverage_origin_integer_generation_must_be_renderable_and_positive(generation):
    inputs = _fixture()["protection_cases"][0]["inputs"]
    result = _reconciler().evaluate_native_protection_coverage(**dict(inputs, generation=generation))
    if generation <= 0 or sys.get_int_max_str_digits() in range(1, 5001):
        assert result["outcome"] == "blocked"
        assert not result["all_legs_qualified"]
    else:
        assert result["outcome"] == "attested" and result["generation"] == str(generation)


@pytest.mark.parametrize("oversize", [False, True])
def test_coverage_origin_mismatched_generation_keeps_latch(oversize):
    request = _fixture()["base_request"]
    request.update(action="protection", observed_state="killed", desired_state="KILLED")
    request["stop_snapshot"].update(state="KILLED", terminal_latch=True, risk_stop=True)
    if oversize:
        request["stop_snapshot"]["generation"] = 10**5000
    inputs = _fixture()["protection_cases"][0]["inputs"]
    receipt = _reconciler().evaluate_native_protection_coverage(**dict(inputs, generation="recon-1"))
    assert receipt["outcome"] == "attested"
    result = _commands().evaluate_risk_stop_control(**request, protection_evidence=receipt)
    assert result["outcome"] == "blocked" and result["desired_state"] == "KILLED"
    assert not result["protection_admitted"] and not result["entry_admitted"]
    assert not result["native_dispatch"] and not result["venue_mutation"]
