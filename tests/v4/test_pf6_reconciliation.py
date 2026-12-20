"""PF6.1 static/non-live reconciliation contract tests."""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path

import pytest

from nui.manager.order_reconciler import evaluate_reconciliation_completeness


REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests" / "v4" / "fixtures" / "reconciliation_cases.json"
SPEC = (
    REPO
    / "docs"
    / "superpowers"
    / "specs"
    / "2026-12-17-v4-pf6-reconciliation-contract.md"
)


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
    payload = _strict_json_loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(payload) == {"schema_version", "task", "status", "cases"}
    assert payload["schema_version"] == "nt-v4-reconciliation-cases/v1"
    assert payload["task"] == "V4-PF6.1"
    assert payload["status"] == "offline_fixture_only"
    return payload


def test_complete_paginated_reconciliation_is_attested_observe_only():
    result = evaluate_reconciliation_completeness(
        account_uid="BINANCE-FUTURES-S3",
        account_mode="HEDGING",
        generation="gen-001",
        pages=[
            {
                "stream": "orders",
                "page_index": 0,
                "page_count": 1,
                "generation": "gen-001",
                "watermark": "orders:10",
                "account_uid": "BINANCE-FUTURES-S3",
                "account_mode": "HEDGING",
                "authority": "nautilus_trader",
                "records": [{"identity": "order-1", "status": "OPEN"}],
            },
        ],
        required_streams=("orders",),
        retry_counts={"orders": 0},
    )

    assert result["outcome"] == "attested"
    assert result["observe_only"] is True
    assert result["venue_mutation"] is False


def test_pf61_fixture_cases_fail_closed_and_preserve_evidence():
    payload = _fixture()
    expected_ids = {
        "complete_attested",
        "pagination_gap",
        "crossed_generation",
        "stale_and_missing_watermark",
        "missing_stream_and_context",
        "duplicate_replay_is_deduped",
        "duplicate_conflict_is_unknown",
        "retry_and_activity_visible",
        "uncertain_item_blocks",
        "observe_only_is_mandatory",
        "wrong_authority",
        "observed_generation_is_stale",
        "retry_evidence_missing",
    }
    cases = {case["id"]: case for case in payload["cases"]}
    assert set(cases) == expected_ids

    for case in payload["cases"]:
        result = evaluate_reconciliation_completeness(**case["input"])
        expected = case["expected"]
        assert result["outcome"] == expected["outcome"], case["id"]
        assert result["complete"] is expected["complete"], case["id"]
        for reason in expected.get("reasons", []):
            assert reason in result["reasons"], (case["id"], result)
        for key, value in expected.get("equals", {}).items():
            assert result[key] == value, (case["id"], key, result)


def test_pf61_contract_spec_is_machine_readable_and_static():
    text = SPEC.read_text(encoding="utf-8")
    marker = (
        "<!-- NT_V4_PF61_RECONCILIATION_CONTRACT_V1_BEGIN -->"
        r"\s*```json\s*(.*?)\s*```\s*"
        "<!-- NT_V4_PF61_RECONCILIATION_CONTRACT_V1_END -->"
    )
    import re

    matches = re.findall(marker, text, re.DOTALL)
    assert len(matches) == 1
    contract = _strict_json_loads(matches[0])
    assert contract["schema_version"] == "nt-v4-pf6-reconciliation-contract/v1"
    assert contract["task"] == "V4-PF6.1"
    assert contract["runtime_effect"] is False
    assert contract["venue_mutation"] is False
    assert contract["unknown_on"]


def test_pf61_evaluator_has_no_io_or_dispatch_calls():
    tree = ast.parse(inspect.getsource(evaluate_reconciliation_completeness))
    calls = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert not calls.intersection(
        {"open", "connect", "execute", "dispatch", "cancel", "subprocess"}
    )


def test_pf61_rejects_an_unsupported_stream_scope():
    result = evaluate_reconciliation_completeness(
        account_uid="BINANCE-FUTURES-S3",
        account_mode="HEDGING",
        generation="gen-001",
        required_streams=("ledger",),
        retry_counts={"ledger": 0},
        pages=[
            {
                "stream": "ledger",
                "page_index": 0,
                "page_count": 1,
                "generation": "gen-001",
                "watermark": "ledger:1",
                "account_uid": "BINANCE-FUTURES-S3",
                "account_mode": "HEDGING",
                "authority": "nautilus_trader",
                "records": [],
            }
        ],
    )

    assert result["outcome"] == "unknown"
    assert "required_streams_scope_invalid" in result["reasons"]


@pytest.mark.parametrize("malformed", ["{\"x\": 1, \"x\": 2}"])
def test_pf61_fixture_loader_rejects_duplicate_json_keys(malformed):
    with pytest.raises(ValueError, match="duplicate JSON key"):
        _strict_json_loads(malformed)
