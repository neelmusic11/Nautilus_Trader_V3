"""PF2.2 tests for the offline, strategy-neutral data-readiness seam."""

from __future__ import annotations

import ast
import importlib
import inspect
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest


REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests/v4/fixtures/data_readiness_cases.json"

try:
    readiness = importlib.import_module("ntv4.marketdata.readiness")
except ModuleNotFoundError:
    readiness = None


requires_readiness = pytest.mark.skipif(
    readiness is None,
    reason="PF2.2 readiness seam is not implemented yet",
)

EXPECTED_CASE_IDS = {
    "ready.complete",
    "ready.restart_after_interruption",
    "blocked.identity_drift",
    "blocked.missing_dependency",
    "blocked.inactive_subscription",
    "blocked.insufficient_warmup",
    "blocked.non_final_boundary",
    "blocked.cursor_regression",
    "blocked.cursor_incomplete",
    "blocked.cursor_generation_mismatch",
    "blocked.integrity_mismatch",
    "blocked.coverage_gap",
    "blocked.coverage_order_invalid",
    "blocked.incomplete_backfill",
    "blocked.unavailable",
    "blocked.stale",
    "blocked.retention",
    "blocked.storage",
    "blocked.storage_unavailable",
    "blocked.stream_manifest_mismatch",
    "blocked.subscription_mismatch",
    "blocked.interrupted_acquisition",
    "blocked.restart_unproven",
}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        _require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _cases() -> list[dict[str, Any]]:
    raw = json.loads(
        FIXTURE.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys
    )
    _require(isinstance(raw, dict), "fixture root must be an object")
    _require(
        set(raw) == {"base_request", "base_evidence", "cases"},
        "fixture root has an unexpected schema",
    )
    base_request = raw.get("base_request")
    base_evidence = raw.get("base_evidence")
    cases = raw.get("cases")
    _require(isinstance(base_request, dict), "base_request must be an object")
    _require(isinstance(base_evidence, dict), "base_evidence must be an object")
    _require(isinstance(cases, list), "cases must be an array")
    _require(
        all(isinstance(case, dict) for case in cases),
        "cases must contain objects",
    )

    def apply_patch(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
        merged = deepcopy(base)
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = apply_patch(merged[key], value)
            else:
                merged[key] = deepcopy(value)
        return merged

    normalized: list[dict[str, Any]] = []
    for case in cases:
        _require(
            set(case) == {"id", "request_patch", "evidence_patch", "expected"},
            "case has an unexpected schema",
        )
        normalized.append(
            {
                "id": case["id"],
                "request": apply_patch(base_request, case["request_patch"]),
                "evidence": apply_patch(base_evidence, case["evidence_patch"]),
                "expected": case["expected"],
            }
        )
    return normalized


def _symbols():
    _require(readiness is not None, "PF2.2 readiness seam is not implemented")
    return readiness


def _receipt(case: dict[str, Any]):
    symbols = _symbols()
    return symbols.evaluate_data_readiness(
        symbols.DataReadinessRequest.from_dict(case["request"]),
        symbols.DataReadinessEvidence.from_dict(case["evidence"]),
    )


def test_readiness_module_exists() -> None:
    _require(readiness is not None, "PF2.2 readiness seam is not implemented")


@requires_readiness
def test_machine_readable_fixture_covers_the_pf22_failure_surface() -> None:
    cases = _cases()
    ids = [case.get("id") for case in cases]

    _require(len(ids) == len(set(ids)), "fixture case IDs must be unique")
    _require(set(ids) == EXPECTED_CASE_IDS, "fixture case IDs are incomplete")
    for case in cases:
        _require(
            set(case) == {"id", "request", "evidence", "expected"},
            "normalized case has an unexpected schema",
        )
        _require(
            set(case["expected"]) == {"status", "activation_allowed", "reasons"},
            "case expected value has an unexpected schema",
        )


@requires_readiness
@pytest.mark.parametrize(
    "case",
    _cases() if FIXTURE.is_file() else [],
    ids=lambda case: case["id"],
)
def test_fixture_cases_fail_closed_or_admit_only_complete_data(
    case: dict[str, Any],
) -> None:
    receipt = _receipt(case)
    expected = case["expected"]

    _require(
        receipt.status.value == expected["status"],
        f"{case['id']} status mismatch",
    )
    _require(
        receipt.activation_allowed is expected["activation_allowed"],
        f"{case['id']} activation decision mismatch",
    )
    _require(
        list(receipt.reasons) == expected["reasons"],
        f"{case['id']} reason mismatch",
    )
    if receipt.status.value != "READY":
        _require(receipt.activation_allowed is False, f"{case['id']} fail-open")


@requires_readiness
def test_restart_after_interruption_has_the_same_decision_as_a_complete_run() -> None:
    cases = {case["id"]: case for case in _cases()}

    complete = _receipt(cases["ready.complete"])
    resumed = _receipt(cases["ready.restart_after_interruption"])

    _require(resumed.status.value == "READY", "resumed run was not ready")
    _require(resumed.activation_allowed is True, "resumed run was not admitted")
    _require(
        resumed.decision_fingerprint == complete.decision_fingerprint,
        "restart changed the readiness decision",
    )
    _require(
        resumed.evidence_sha256 != complete.evidence_sha256,
        "restart evidence was not distinct",
    )


@requires_readiness
def test_readiness_evaluator_is_offline_and_non_mutating() -> None:
    source = inspect.getsource(readiness)
    tree = ast.parse(source)
    imported_modules = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
    }
    imported_modules.update(
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    )
    _require(
        imported_modules.isdisjoint(
            {"requests", "httpx", "urllib", "ccxt", "socket", "subprocess"}
        ),
        "readiness module imports an external transport",
    )
    call_names = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    _require(
        call_names.isdisjoint({"submit_order", "create_order"}),
        "readiness module calls an order authority",
    )


@requires_readiness
def test_readiness_evaluator_performs_no_external_io(monkeypatch) -> None:
    import builtins
    import socket
    import subprocess

    case = _cases()[0]
    request = _symbols().DataReadinessRequest.from_dict(case["request"])
    evidence = _symbols().DataReadinessEvidence.from_dict(case["evidence"])

    def fail(*args, **kwargs):
        raise AssertionError("PF2.2 readiness evaluator attempted external I/O")

    monkeypatch.setattr(builtins, "open", fail)
    monkeypatch.setattr(socket, "socket", fail)
    monkeypatch.setattr(subprocess, "Popen", fail)
    receipt = _symbols().evaluate_data_readiness(request, evidence)
    _require(receipt.activation_allowed is True, "offline fixture was not admitted")


@requires_readiness
def test_request_and_evidence_parsers_reject_unknown_fields() -> None:
    symbols = _symbols()
    case = _cases()[0]

    request = dict(case["request"])
    request["unexpected"] = True
    with pytest.raises(ValueError, match="unknown fields"):
        symbols.DataReadinessRequest.from_dict(request)

    evidence = dict(case["evidence"])
    evidence["unexpected"] = True
    with pytest.raises(ValueError, match="unknown fields"):
        symbols.DataReadinessEvidence.from_dict(evidence)


@requires_readiness
def test_ci_selects_pf22_in_the_non_live_governance_lane() -> None:
    workflow = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")

    _require(
        'data_readiness_test="tests/v4/test_pf2_data_readiness.py"' in workflow,
        "PF2.2 test is not selected in CI",
    )
    _require(
        'governance_contracts+=("$data_readiness_test")' in workflow,
        "PF2.2 test is not appended to the governance lane",
    )
