"""PF8.1 static/non-live supervisor lifecycle contract tests."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "nui/sdk/supervisor_onboarding_contract.py"
FIXTURE = REPO / "tests/v4/fixtures/pf8_supervisor_onboarding_cases.json"


def _fixture() -> dict:
    assert FIXTURE.is_file(), f"missing PF8.1 fixture: {FIXTURE}"
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _contract_module():
    assert SOURCE.is_file(), f"missing PF8.1 evaluator: {SOURCE}"
    spec = importlib.util.spec_from_file_location("pf81_supervisor", SOURCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pf81_lifecycle_module_exposes_fail_closed_contract() -> None:
    module = _contract_module()
    assert module.PF81_STATES == (
        "OFFLINE",
        "RUNNING",
        "PAUSED",
        "STOPPED",
        "REDUCING",
        "KILLED",
    )
    assert callable(module.evaluate_supervisor_lifecycle)


def test_pf81_lifecycle_fixture_has_unique_complete_case_ids() -> None:
    cases = _fixture()["lifecycle_cases"]
    ids = [case["id"] for case in cases]
    assert len(ids) == len(set(ids))
    assert len(ids) >= 10
    assert all(set(case) == {"id", "action", "inputs", "expected"} for case in cases)


@pytest.mark.parametrize(
    "case_index", range(14), ids=lambda index: f"fixture-case-{index}"
)
def test_pf81_lifecycle_fixture_cases_are_evaluated_fail_closed(case_index: int) -> None:
    payload = _fixture()
    case = payload["lifecycle_cases"][case_index]
    module = _contract_module()
    result = module.evaluate_supervisor_lifecycle(case["action"], **case["inputs"])
    for key, expected in case["expected"].items():
        assert result[key] == expected
    assert result["venue_mutation"] is False


def test_pf81_unknown_lifecycle_action_is_denied_without_mutation() -> None:
    module = _contract_module()
    result = module.evaluate_supervisor_lifecycle(
        "unknown", observed_state="RUNNING", command_id="cmd-unknown"
    )
    assert result == {
        "contract": "V4-PF8.1",
        "outcome": "DENY",
        "reason": "UNKNOWN_ACTION",
        "entry_admission": "DENY",
        "venue_mutation": False,
    }
