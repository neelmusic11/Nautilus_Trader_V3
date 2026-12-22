"""PF7.1 versioned API, export and receipt contract tests.

These tests exercise only pure, dependency-light serialization and validation.
They must not open a database, contact a venue, calculate accounting values,
or activate a manager route.
"""

from __future__ import annotations

import ast
from copy import deepcopy
import json
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests" / "v4" / "fixtures" / "pf7_api_contract_cases.json"
MODULE = REPO / "nui" / "sdk" / "api_contract.py"


def _contract_module():
    """Load the pure PF7.1 module after asserting it exists."""
    assert MODULE.is_file(), f"missing PF7.1 implementation: {MODULE}"
    import importlib.util

    spec = importlib.util.spec_from_file_location("ntv4_pf7_api_contract", MODULE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture() -> dict:
    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    payload = json.loads(
        FIXTURE.read_text(encoding="utf-8"),
        object_pairs_hook=reject_duplicate_keys,
    )
    assert payload["schema_version"] == "nt-v4-pf7-api-cases/v1"
    assert payload["task"] == "V4-PF7.1"
    assert payload["status"] == "offline_fixture_only"
    return payload


def test_fixture_covers_projection_states_and_receipt_families():
    payload = _fixture()

    assert {case["id"] for case in payload["projection_cases"]} >= {
        "fresh_projection",
        "stale_projection",
        "unknown_projection",
        "error_projection",
    }
    assert {case["id"] for case in payload["command_cases"]} >= {
        "queued_command",
        "claimed_command",
        "dispatched_command",
        "verified_command",
        "uncertain_command",
        "failed_command",
    }
    assert {case["id"] for case in payload["recovery_cases"]} >= {
        "reconcile_only",
        "verified_recovery",
        "uncertain_recovery",
        "failed_recovery",
    }


def test_projection_envelope_preserves_as_of_method_version_state_and_source():
    contract = _contract_module()
    case = next(
        item
        for item in _fixture()["projection_cases"]
        if item["id"] == "fresh_projection"
    )

    envelope = contract.build_projection_envelope(**case["input"])

    assert envelope == case["expected"]
    assert envelope["as_of_ms"] == 1_700_000_000_000
    assert envelope["method"] == "nt-v4-pnl"
    assert envelope["method_version"] == "1.0.0"
    assert envelope["state"] == "fresh"
    assert envelope["source"]["read_only"] is True
    assert envelope["source"]["kind"] == "pf5.1_journal_projection"


@pytest.mark.parametrize(
    "case_id", ["stale_projection", "unknown_projection", "error_projection"]
)
def test_nonfresh_projection_states_remain_explicit(case_id):
    contract = _contract_module()
    case = next(
        item for item in _fixture()["projection_cases"] if item["id"] == case_id
    )

    envelope = contract.build_projection_envelope(**case["input"])

    assert envelope == case["expected"]
    assert envelope["state"] in {"stale", "unknown", "error"}
    assert envelope["reason"]


def test_projection_export_is_derived_from_the_same_payload_without_recalculation():
    contract = _contract_module()
    case = next(
        item
        for item in _fixture()["projection_cases"]
        if item["id"] == "fresh_projection"
    )
    envelope = contract.build_projection_envelope(**case["input"])

    rows = contract.projection_to_export_rows(envelope)

    assert rows == case["expected_export_rows"]
    assert [row["value"] for row in rows] == ["1.25", "0.75"]
    assert all(row["method_version"] == envelope["method_version"] for row in rows)
    assert all(row["source_generation"] == "epoch:7" for row in rows)
    assert all(row["journal_watermark"] == "journal:42" for row in rows)
    assert all(row["source"] == envelope["source"] for row in rows)
    assert all(row["source"]["kind"] == "pf5.1_journal_projection" for row in rows)
    assert all(row["source"]["read_only"] is True for row in rows)


@pytest.mark.parametrize(
    "mutation",
    [
        "invalid_state",
        "stale_payload",
        "fresh_without_payload",
        "error_without_reason",
        "live_source",
    ],
)
def test_projection_export_revalidates_the_complete_envelope(mutation):
    contract = _contract_module()
    case = next(
        item
        for item in _fixture()["projection_cases"]
        if item["id"] == "fresh_projection"
    )
    envelope = contract.build_projection_envelope(**case["input"])
    bad = deepcopy(envelope)

    if mutation == "invalid_state":
        bad["state"] = "bogus"
    elif mutation == "stale_payload":
        bad["state"] = "stale"
    elif mutation == "fresh_without_payload":
        bad["payload"] = None
    elif mutation == "error_without_reason":
        bad["state"] = "error"
        bad["payload"] = None
        bad["reason"] = None
    else:
        bad["source"] = {"kind": "live_trades", "read_only": False}

    with pytest.raises(ValueError):
        contract.projection_to_export_rows(bad)


def test_projection_builder_rejects_a_fresh_payload_without_metrics():
    contract = _contract_module()
    case = next(
        item
        for item in _fixture()["projection_cases"]
        if item["id"] == "fresh_projection"
    )
    bad = deepcopy(case["input"])
    bad["payload"] = {}

    with pytest.raises(ValueError, match="payload.metrics"):
        contract.build_projection_envelope(**bad)


@pytest.mark.parametrize(
    "case_id", ["stale_projection", "unknown_projection", "error_projection"]
)
def test_nonfresh_projection_export_retains_state_and_reason(case_id):
    contract = _contract_module()
    case = next(
        item for item in _fixture()["projection_cases"] if item["id"] == case_id
    )
    envelope = contract.build_projection_envelope(**case["input"])

    rows = contract.projection_to_export_rows(envelope)

    assert rows == [
        {
            "contract": "V4-PF7.1",
            "resource": "pnl",
            "method": "nt-v4-pnl",
            "method_version": "1.0.0",
            "as_of_ms": envelope["as_of_ms"],
            "state": case["input"]["state"],
            "metric": "__projection__",
            "value": None,
            "metric_state": case["input"]["state"].upper(),
            "source_generation": None,
            "journal_watermark": None,
            "source": envelope["source"],
            "reason": case["input"]["reason"],
        }
    ]


def test_projection_rejects_live_trades_as_an_authority_source():
    contract = _contract_module()
    case = next(
        item
        for item in _fixture()["projection_cases"]
        if item["id"] == "fresh_projection"
    )
    bad = dict(case["input"])
    bad["source"] = {"kind": "live_trades", "read_only": True}

    with pytest.raises(ValueError, match="live_trades"):
        contract.build_projection_envelope(**bad)


@pytest.mark.parametrize(
    ("case_id", "expected_state"),
    [
        ("queued_command", "queued"),
        ("claimed_command", "claimed"),
        ("dispatched_command", "dispatched"),
        ("verified_command", "verified"),
        ("uncertain_command", "uncertain"),
        ("failed_command", "failed"),
    ],
)
def test_command_receipts_bind_idempotency_correlation_and_truthful_outcome(
    case_id, expected_state
):
    contract = _contract_module()
    case = next(item for item in _fixture()["command_cases"] if item["id"] == case_id)

    receipt = contract.build_command_receipt(**case["input"])

    assert receipt == case["expected"]
    assert receipt["state"] == expected_state
    assert receipt["command_id"]
    assert receipt["correlation_id"]
    assert receipt["idempotency_key"]
    assert receipt["outcome"]["known"] is (expected_state not in {"uncertain"})


def test_recovery_receipts_preserve_uncertainty_and_verification_identity():
    contract = _contract_module()
    for case in _fixture()["recovery_cases"]:
        receipt = contract.build_recovery_receipt(**case["input"])
        assert receipt == case["expected"]
        assert receipt["episode_id"]
        assert receipt["operation_id"]
        assert receipt["correlation_id"]
        assert receipt["idempotency_key"]
        if receipt["outcome"]["type"] == "UNCERTAIN":
            assert receipt["outcome"]["known"] is False
            assert receipt["verification"]["state"] != "verified"


def test_receipt_identity_conflicts_fail_closed():
    contract = _contract_module()
    command = next(
        item for item in _fixture()["command_cases"] if item["id"] == "verified_command"
    )
    bad = dict(command["input"])
    bad["correlation_id"] = bad["idempotency_key"]

    with pytest.raises(ValueError, match="receipt identity"):
        contract.build_command_receipt(**bad)


def test_pf7_module_is_pure_and_has_no_transport_or_accounting_authority():
    assert MODULE.is_file(), f"missing PF7.1 implementation: {MODULE}"
    source = MODULE.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(MODULE))

    assert "psycopg" not in source
    assert "fastapi" not in source
    assert "requests" not in source
    assert "socket" not in source
    assert "subprocess" not in source
    assert "live_trades" in source  # the contract explicitly rejects this side channel
    assert not any(
        isinstance(node, (ast.Import, ast.ImportFrom))
        and any(
            alias.name.split(".")[0] in {"psycopg", "fastapi", "requests"}
            for alias in node.names
        )
        for node in ast.walk(tree)
    )
