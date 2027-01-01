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


def _pair():
    case = _cases()[0]
    request, evidence = case["request"], case["evidence"]
    request["subscription_ids"].append("sub.other")
    request["streams"].append(dict(request["streams"][0], stream_id="other"))
    evidence["streams"].append(dict(evidence["streams"][0], stream_id="other"))
    evidence["subscriptions"].append(
        {"subscription_id": "sub.other", "stream_id": "other", "active": True}
    )
    return case


def _bound(case, bindings):
    api = _symbols()
    return api.evaluate_data_readiness(
        api.DataReadinessRequest.from_dict(case["request"]),
        api.DataReadinessEvidence.from_dict(case["evidence"]),
        subscription_bindings=bindings,
    )


@pytest.mark.parametrize("uncovered", [True, False])
def test_multistream_requires_independent_bindings(uncovered):
    case = _pair()
    if uncovered:
        rows = case["evidence"]["subscriptions"]
        rows[1]["stream_id"] = rows[0]["stream_id"]
    assert "subscription_mismatch" in _receipt(case).reasons


def test_subscription_binding_is_exact_unordered_and_part_of_decision():
    case = _pair()
    first, second = case["evidence"]["subscriptions"]
    a, b = case["request"]["subscription_ids"]
    stream = case["request"]["streams"][0]["stream_id"]
    bindings = {a: stream, b: "other"}
    original = _bound(case, bindings)
    assert original.activation_allowed
    case["evidence"]["subscriptions"].reverse()
    assert _bound(case, {b: "other", a: stream}).decision_fingerprint == original.decision_fingerprint
    first["stream_id"], second["stream_id"] = "other", stream
    assert "subscription_mismatch" in _bound(case, bindings).reasons
    mapped = _bound(case, {a: "other", b: stream})
    assert mapped.activation_allowed and mapped.decision_fingerprint != original.decision_fingerprint
    first["stream_id"] = stream
    assert not _bound(case, {a: stream, b: stream}).activation_allowed


def test_window_alignment_checks_both_endpoints():
    request = _cases()[0]["request"]
    for field in ("window_start_ns", "window_end_exclusive_ns", "retention_end_ns"):
        request[field] += 1
    with pytest.raises(ValueError, match="align"):
        _symbols().DataReadinessRequest.from_dict(request)


@pytest.mark.parametrize("opening", [1, 4_000_000_000])
def test_matching_backfill_lists_must_refer_to_actual_window_opens(opening):
    case = _cases()[0]
    row = case["evidence"]["streams"][0]
    row["backfill_requested_open_ns"] = row["backfill_completed_open_ns"] = [opening]
    assert "backfill_incomplete" in _receipt(case).reasons


def test_resume_must_use_a_stream_boundary():
    case = next(c for c in _cases() if c["id"] == "ready.restart_after_interruption")
    row = case["evidence"]["streams"][0]
    row["cursor_previous_next_open_ns"] = row["resumed_from_open_ns"] = 1
    assert "restart_unproven" in _receipt(case).reasons


def test_claimed_warmup_cannot_exceed_observations():
    case = _cases()[0]
    case["request"]["streams"][0]["warmup_observations"] = 5
    case["evidence"]["streams"][0]["warmup_observations"] = 5
    assert "warmup_insufficient" in _receipt(case).reasons


def test_sparse_evidence_does_not_expand_the_expected_window(monkeypatch):
    api = _symbols()
    case = _cases()[0]
    request = case["request"]
    request["retention_end_ns"] = request["window_end_exclusive_ns"] = 10**15

    class GuardedRange:
        def __init__(self, *args):
            self.values = range(*args)

        def __contains__(self, item):
            return item in self.values

        def __len__(self):
            return len(self.values)

        def __iter__(self):
            pytest.fail("expanded a missing history instead of comparing coverage")

    monkeypatch.setattr(api, "range", GuardedRange, raising=False)
    assert "coverage_incomplete" in _receipt(case).reasons


@pytest.mark.parametrize("previous,resumed", [
    (1, 1), (1_000_000_000, 2_000_000_000), (None, 4_000_000_001),
    (1_000_000_000, 1_000_000_000), (1, None),
])
def test_complete_cannot_mask_unproven_checkpoint(previous, resumed):
    case = _cases()[0]
    row = case["evidence"]["streams"][0]
    row["cursor_previous_next_open_ns"] = previous
    row["resumed_from_open_ns"] = resumed
    assert "restart_unproven" in _receipt(case).reasons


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


@pytest.mark.parametrize("digest", ["catalog_sha256", "metadata_sha256"])
@pytest.mark.parametrize("side", ["request", "evidence"])
@pytest.mark.parametrize("boundary", ["parse", "construct", "evaluate"])
def test_nonzero_digest_required_for_material(digest, side, boundary):
    from dataclasses import replace

    api = _symbols()
    case = _cases()[0]
    request = api.DataReadinessRequest.from_dict(case["request"])
    evidence = api.DataReadinessEvidence.from_dict(case["evidence"])
    field = "expected_" + digest if side == "request" else digest
    target = request if side == "request" else evidence
    with pytest.raises(ValueError, match=field):
        if boundary == "parse":
            type(target).from_dict({**case[side], field: "0" * 64})
        elif boundary == "construct":
            replace(target, **{field: "0" * 64})
        else:
            object.__setattr__(target, field, "0" * 64)
            api.evaluate_data_readiness(request, evidence)


@pytest.mark.parametrize("digest", ["catalog_sha256", "metadata_sha256"])
@pytest.mark.parametrize("case_id", ["ready.complete", "ready.restart_after_interruption"])
def test_nonzero_digest_matching_zeros_cannot_establish_readiness(digest, case_id):
    case = next(item for item in _cases() if item["id"] == case_id)
    case["request"]["expected_" + digest] = case["evidence"][digest] = "0" * 64
    with pytest.raises(ValueError, match=digest):
        _receipt(case)


@pytest.mark.parametrize("digest", ["catalog_sha256", "metadata_sha256"])
def test_nonzero_digest_leading_zeros_preserve_decisions(digest):
    api = _symbols()
    case = _cases()[0]
    case["request"]["expected_" + digest] = case["evidence"][digest] = "0" * 63 + "1"
    assert _receipt(case).status is api.ReadinessStatus.READY
    case["evidence"][digest] = "0" * 63 + "2"
    denied = _receipt(case)
    assert not denied.activation_allowed and denied.reasons == ("integrity_mismatch",)
