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
