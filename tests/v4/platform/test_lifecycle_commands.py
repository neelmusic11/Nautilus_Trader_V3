"""PF3.2 static/non-live durable lifecycle command contract tests."""

from __future__ import annotations

import json
import importlib.util
from pathlib import Path
import re
import sys
import types

import pytest

REPO = Path(__file__).resolve().parents[3]
COMMANDS_SOURCE = REPO / "nui/manager/commands.py"
FIXTURE = REPO / "tests/v4/fixtures/lifecycle_command_cases.json"
SPEC = REPO / "docs/superpowers/specs/2026-12-11-v4-pf3-lifecycle-command-contract.md"
CONTRACT_MARKER = "NT_V4_PF32_LIFECYCLE_COMMAND_CONTRACT_V1"
EXPECTED_CASE_IDS = {
    "command.queued_claimed_dispatched_verified",
    "command.dispatched_uncertain_is_not_success",
    "command.stale_cas_denied",
    "lifecycle.start.offline.supervisor_owned",
    "lifecycle.stop.restart_policy_fenced",
    "lifecycle.pause.persistence_failure",
    "lifecycle.resume.reconciliation_gate",
    "lifecycle.restart.reconcile_before_entries",
    "lifecycle.reconcile.typed_evidence",
}


def _load_static_commands():
    """Load the PF3.2 pure seam without requiring the runtime dependency graph."""
    module_name = "nui.manager._pf32_static_commands"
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


def _strict_json_loads(text: str):
    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(text, object_pairs_hook=reject_duplicate_keys)


def _fixture() -> dict:
    assert FIXTURE.is_file(), f"missing PF3.2 fixture: {FIXTURE}"
    payload = _strict_json_loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(payload) == {"schema_version", "task", "states", "cases"}
    assert payload["schema_version"] == "nt-v4-lifecycle-command-cases/v1"
    assert payload["task"] == "V4-PF3.2"
    assert payload["states"] == {
        "queued": ["claimed", "failed"],
        "claimed": ["dispatched", "failed"],
        "dispatched": ["uncertain", "verified", "failed"],
        "uncertain": ["verified", "failed"],
        "verified": [],
        "failed": [],
    }
    assert isinstance(payload["cases"], list)
    return payload


def _contract() -> dict:
    assert SPEC.is_file(), f"missing PF3.2 contract: {SPEC}"
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {CONTRACT_MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {CONTRACT_MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, "PF3.2 contract JSON block is missing or duplicated"
    return _strict_json_loads(matches[0])


def _transition():
    transition = getattr(commands, "transition_lifecycle", None)
    assert callable(transition), (
        "PF3.2 must expose a pure lifecycle transition helper before any "
        "database/runtime wiring is attempted"
    )
    return transition


def _evaluate():
    evaluate = getattr(commands, "evaluate_lifecycle_control", None)
    assert callable(evaluate), (
        "PF3.2 must expose a pure lifecycle control evaluator before any "
        "database/runtime wiring is attempted"
    )
    return evaluate


def test_pf32_lifecycle_vocabulary_and_transition_graph_are_fail_closed() -> None:
    states = getattr(commands, "PF32_LIFECYCLE_STATES", ())
    assert tuple(states) == (
        "queued",
        "claimed",
        "dispatched",
        "uncertain",
        "verified",
        "failed",
    )
    assert set(getattr(commands, "PF32_TERMINAL_LIFECYCLE_STATES", ())) == {
        "verified",
        "failed",
    }
    transitions = getattr(commands, "PF32_ALLOWED_LIFECYCLE_TRANSITIONS", {})
    assert transitions == {
        "queued": {"claimed", "failed"},
        "claimed": {"dispatched", "failed"},
        "dispatched": {"uncertain", "verified", "failed"},
        "uncertain": {"verified", "failed"},
        "verified": set(),
        "failed": set(),
    }
    assert set(getattr(commands, "PF32_OBSERVED_STATES", ())) == {
        "offline",
        "running",
        "paused",
        "stopped",
        "reducing",
        "killed",
    }


def test_pf32_fixture_is_complete_and_case_ids_are_unique() -> None:
    payload = _fixture()
    ids = [case.get("id") for case in payload["cases"]]
    assert len(ids) == len(set(ids))
    assert set(ids) == EXPECTED_CASE_IDS
    assert all(
        set(case) == {"id", "action", "inputs", "expected"} for case in payload["cases"]
    )


def test_pf32_contract_is_static_and_effect_free() -> None:
    contract = _contract()
    assert contract["schema_version"] == "nt-v4-lifecycle-command-contract/v1"
    assert contract["status"] == "implementation_candidate_non_live"
    assert contract["state_model"] == {
        "queued": ["claimed", "failed"],
        "claimed": ["dispatched", "failed"],
        "dispatched": ["uncertain", "verified", "failed"],
        "uncertain": ["verified", "failed"],
        "verified": [],
        "failed": [],
    }
    assert contract["safety_boundary"] == {
        "database_ddl": False,
        "database_writes": False,
        "process_control": False,
        "venue_mutation": False,
        "credential_access": False,
        "deployment": False,
    }
    assert contract["observed_states"] == [
        "offline",
        "running",
        "paused",
        "stopped",
        "reducing",
        "killed",
    ]
    assert contract["cas"] == {
        "claim": "expected_version_compare_and_set",
        "claimant": "one claimant owns every post-claim transition",
        "stale_claim": "denied",
        "terminal_replay": "denied",
        "uncertain": "not_success_and_not_blind_retry",
    }
    assert contract["verification"] == {
        "verified_requires": [
            "reconciliation evidence",
            "complete=true",
            "uncertain_commands=0",
            "fresh generation",
        ]
    }


def test_compare_and_set_allows_one_claimant_and_denies_stale_claim() -> None:
    transition = _transition()
    row = {"command_id": "cmd-1", "lifecycle_state": "queued", "version": 4}

    claimed = transition(
        row,
        "claimed",
        expected_version=4,
        claimant="supervisor-a",
    )

    assert claimed == {
        "command_id": "cmd-1",
        "lifecycle_state": "claimed",
        "version": 5,
        "claimant": "supervisor-a",
    }
    assert row == {
        "command_id": "cmd-1",
        "lifecycle_state": "queued",
        "version": 4,
    }

    with pytest.raises(commands.LifecycleCASConflict):
        transition(
            claimed,
            "claimed",
            expected_version=4,
            claimant="supervisor-b",
        )


def test_claimant_owns_all_following_transitions_and_verification_needs_evidence() -> (
    None
):
    transition = _transition()
    row = {"command_id": "cmd-owner", "lifecycle_state": "queued", "version": 0}
    claimed = transition(row, "claimed", expected_version=0, claimant="worker-a")

    with pytest.raises(commands.LifecycleClaimantConflict):
        transition(
            claimed,
            "dispatched",
            expected_version=1,
            claimant="worker-b",
        )

    dispatched = transition(
        claimed,
        "dispatched",
        expected_version=1,
        claimant="worker-a",
    )
    uncertain = transition(
        dispatched,
        "uncertain",
        expected_version=2,
        claimant="worker-a",
    )
    with pytest.raises(ValueError, match="verification evidence"):
        transition(
            uncertain,
            "verified",
            expected_version=3,
            claimant="worker-a",
        )

    verified = transition(
        uncertain,
        "verified",
        expected_version=3,
        claimant="worker-a",
        verification_evidence={
            "evidence_type": "reconciliation",
            "complete": True,
            "uncertain_commands": 0,
            "generation": "g-1",
        },
    )
    assert verified["lifecycle_state"] == "verified"
    assert verified["claimant"] == "worker-a"


def test_invalid_transition_and_terminal_replay_are_denied() -> None:
    transition = _transition()
    row = {"command_id": "cmd-2", "lifecycle_state": "queued", "version": 0}

    with pytest.raises(commands.InvalidLifecycleTransition):
        transition(row, "verified", expected_version=0, claimant="worker")

    verified = transition(row, "claimed", expected_version=0, claimant="worker")
    verified = transition(verified, "dispatched", expected_version=1, claimant="worker")
    verified = transition(
        verified,
        "verified",
        expected_version=2,
        claimant="worker",
        verification_evidence={
            "evidence_type": "reconciliation",
            "complete": True,
            "uncertain_commands": 0,
            "generation": "g-1",
        },
    )
    with pytest.raises(commands.InvalidLifecycleTransition):
        transition(verified, "claimed", expected_version=3, claimant="worker-2")


def test_pause_persistence_failure_is_a_failed_command_not_an_ack() -> None:
    evaluate = _evaluate()
    result = evaluate(
        "pause",
        observed_state="running",
        persistence_succeeded=False,
    )

    assert result["outcome"] == "failed"
    assert result["acknowledged"] is False
    assert result["desired_state"] == "PAUSED"
    assert result["entry_admission"] == "blocked"
    assert result["reason"] == "desired_state_persistence_failed"


def test_reconcile_returns_typed_evidence_without_venue_mutation() -> None:
    evaluate = _evaluate()
    result = evaluate(
        "reconcile",
        observed_state="paused",
        reconciliation_complete=True,
        uncertain_commands=0,
        open_orders=("order-1",),
        open_positions=("position-1",),
        protection=("stop-1",),
    )

    assert result == {
        "outcome": "verified",
        "evidence_type": "reconciliation",
        "complete": True,
        "uncertain_commands": 0,
        "open_orders": ["order-1"],
        "open_positions": ["position-1"],
        "protection": ["stop-1"],
        "entry_ready": True,
        "venue_mutation": False,
    }


def test_machine_readable_cases_execute_against_the_pure_model() -> None:
    transition = _transition()
    evaluate = _evaluate()

    for case in _fixture()["cases"]:
        case_id = case["id"]
        inputs = case["inputs"]
        expected = case["expected"]

        if case["action"] == "transition":
            path = inputs["path"]
            row = {
                "command_id": case_id,
                "lifecycle_state": path[0],
                "version": 0,
            }
            for version, target in enumerate(path[1:]):
                claimant = inputs.get("claimant")
                evidence = None
                if target == "verified":
                    evidence = {
                        "evidence_type": "reconciliation",
                        "complete": True,
                        "uncertain_commands": 0,
                        "generation": "g-1",
                    }
                row = transition(
                    row,
                    target,
                    expected_version=version,
                    claimant=claimant,
                    verification_evidence=evidence,
                )
            assert row["lifecycle_state"] == expected["terminal"]
            if expected["terminal"] == "uncertain":
                reconciliation = evaluate(
                    "reconcile",
                    observed_state="paused",
                    reconciliation_complete=True,
                    uncertain_commands=1,
                )
                assert reconciliation["outcome"] == "uncertain"
                assert expected["success"] is False
                assert expected["blind_retry"] is False
        elif case["action"] == "compare_and_set":
            with pytest.raises(commands.LifecycleCASConflict):
                transition(
                    {
                        "command_id": case_id,
                        "lifecycle_state": inputs["lifecycle_state"],
                        "version": inputs["version"],
                    },
                    "claimed",
                    expected_version=inputs["expected_version"],
                    claimant=inputs["claimant"],
                )
            assert expected == {
                "outcome": "failed",
                "reason": "stale_lifecycle_version",
            }
        else:
            result = evaluate(case["action"], **inputs)
            for key, value in expected.items():
                assert result[key] == value, f"{case_id}: {key}"
