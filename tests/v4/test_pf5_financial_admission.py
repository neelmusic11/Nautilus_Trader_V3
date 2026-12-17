"""PF5.3 static/non-live financial admission lineage contract tests."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from ntv4.risk_admission import (
    AdmissionRequest,
    AdmissionStatus,
    evaluate_financial_admission,
)


REPO = Path(__file__).resolve().parents[2]
RISK_FIXTURE = REPO / "tests/v4/fixtures/risk_admission_cases.json"
FINANCIAL_FIXTURE = REPO / "tests/v4/fixtures/financial_admission_cases.json"


def _fixture() -> dict:
    payload = json.loads(FINANCIAL_FIXTURE.read_text(encoding="utf-8"))
    assert set(payload) == {"schema_version", "task", "status", "contract", "cases"}
    assert payload["schema_version"] == "nt-v4-pf5-financial-admission-cases/v1"
    assert payload["task"] == "V4-PF5.3"
    assert payload["status"] == "offline_adversarial_fixture_only"
    assert payload["contract"] == {
        "runtime_effect": False,
        "venue_dispatch": False,
        "required_economic_kinds": ["FILL", "FEE", "FUNDING"],
        "signed_context_fields": ["source_generation", "journal_watermark"],
        "lineage_context_fields": ["account_uid", "strategy_id", "instrument_id"],
        "calculator": {
            "id": "nt-v4-pnl",
            "release_version": "1.0.0",
            "admission_binding_version": "nt-v4-pnl/v1",
        },
    }
    assert {case["id"] for case in payload["cases"]} >= {
        "complete_chain_all_metrics_known",
        "replay_same_epoch_is_identical",
        "wrong_account_denied",
        "wrong_epoch_denied",
        "missing_fee_denied",
        "missing_funding_denied",
        "order_not_filled_denied",
        "position_missing_fill_denied",
        "journal_root_mismatch_denied",
        "projection_watermark_mismatch_denied",
        "projection_unknown_capital_denied",
        "projection_unknown_negative_upnl_denied",
        "metric_unknown_source_denied",
        "signature_mismatch_denied",
        "calculator_mismatch_denied",
        "source_generation_mismatch_denied",
        "conflicting_duplicate_event_id_denied",
        "paused_denied",
        "reducing_denied",
        "stopped_denied",
        "database_loss_denied",
        "incomplete_reconciliation_denied",
        "uncertain_command_denied",
        "event_instrument_mismatch_denied",
        "position_instrument_mismatch_denied",
        "source_generation_not_signed_denied",
        "watermark_not_signed_denied",
        "invalid_decimal_denied",
        "signed_context_missing_denied",
    }
    return payload


def _request() -> dict:
    raw = json.loads(RISK_FIXTURE.read_text(encoding="utf-8"))
    request = deepcopy(raw["base_request"])
    request["seam_enabled"] = True
    request["financial_evidence"]["source_generation"] = "generation-1"
    request["financial_evidence"]["journal_watermark"] = "journal-watermark-1"
    return request


def _proof() -> dict:
    identity = _request()["durable_identity"]
    account_uid = identity["account_uid"]
    strategy_id = identity["strategy_id"]
    instrument_id = "BTCUSDT-PERP.BINANCE"
    journal_ids = [
        "journal:fill:1",
        "journal:fee:1",
        "journal:funding:1",
    ]
    return {
        "schema_version": "nt-v4-pf5-financial-admission/v1",
        "accounting_epoch": identity["accounting_epoch"],
        "as_of_ns": 1_000,
        "source_generation": "generation-1",
        "signature": {
            "ref_sha256": "6" * 64,
            "key_version": "pf5-key-v1",
            "verified": True,
        },
        "signal": {
            "signal_id": "signal:1",
            "strategy_id": strategy_id,
            "account_uid": account_uid,
            "instrument_id": instrument_id,
            "event_identity": "event:signal:1",
        },
        "intent": {
            "intent_id": "intent:1",
            "signal_id": "signal:1",
            "strategy_id": strategy_id,
            "account_uid": account_uid,
            "instrument_id": instrument_id,
            "event_identity": "event:intent:1",
        },
        "native_order": {
            "order_id": "order:1",
            "intent_id": "intent:1",
            "strategy_id": strategy_id,
            "account_uid": account_uid,
            "instrument_id": instrument_id,
            "event_identity": "event:order:1",
            "status": "FILLED",
        },
        "economic_events": [
            {
                "event_id": "fill:1",
                "kind": "FILL",
                "native_event_id": "native:fill:1",
                "order_id": "order:1",
                "strategy_id": strategy_id,
                "account_uid": account_uid,
                "instrument_id": instrument_id,
                "journal_id": journal_ids[0],
            },
            {
                "event_id": "fee:1",
                "kind": "FEE",
                "native_event_id": "native:fee:1",
                "order_id": "order:1",
                "strategy_id": strategy_id,
                "account_uid": account_uid,
                "instrument_id": instrument_id,
                "journal_id": journal_ids[1],
            },
            {
                "event_id": "funding:1",
                "kind": "FUNDING",
                "native_event_id": "native:funding:1",
                "order_id": None,
                "strategy_id": strategy_id,
                "account_uid": account_uid,
                "instrument_id": instrument_id,
                "journal_id": journal_ids[2],
            },
        ],
        "position": {
            "position_id": "position:1",
            "strategy_id": strategy_id,
            "account_uid": account_uid,
            "instrument_id": instrument_id,
            "event_identity": "event:position:1",
            "fill_ids": ["fill:1"],
            "journal_ids": journal_ids,
        },
        "journal": {
            "account_uid": account_uid,
            "strategy_id": strategy_id,
            "instrument_id": instrument_id,
            "fact_ids": journal_ids,
            "root_sha256": "5" * 64,
            "watermark": "journal-watermark-1",
            "source_generation": "generation-1",
        },
        "projection": {
            "account_uid": account_uid,
            "strategy_id": strategy_id,
            "instrument_id": instrument_id,
            "status": "COMPLETE",
            "calculator_id": "nt-v4-pnl",
            "calculator_version": "1.0.0",
            "admission_binding_version": "nt-v4-pnl/v1",
            "as_of_ns": 1_000,
            "journal_watermark": "journal-watermark-1",
            "source_generation": "generation-1",
            "journal_root_sha256": "5" * 64,
            "metrics": {
                name: {"state": "KNOWN", "value": "0", "source_ids": journal_ids}
                for name in (
                    "capital",
                    "margin_used",
                    "realized_pnl",
                    "unrealized_pnl",
                    "net_pnl",
                    "negative_upnl",
                )
            },
        },
    }


def _pointer_parent(document: object, path: str) -> tuple[object, str]:
    tokens = path.removeprefix("/").split("/") if path.startswith("/") else []
    if not tokens or any(token == "" for token in tokens):
        raise ValueError(f"invalid fixture JSON pointer: {path}")
    current = document
    for token in tokens[:-1]:
        token = token.replace("~1", "/").replace("~0", "~")
        current = current[int(token)] if isinstance(current, list) else current[token]
    final = tokens[-1].replace("~1", "/").replace("~0", "~")
    return current, final


def _apply_fixture_operation(request: dict, proof: dict, operation: dict) -> None:
    target = request if operation["target"] == "request" else proof
    parent, key = _pointer_parent(target, operation["path"])
    if operation["op"] == "replace":
        if isinstance(parent, list):
            parent[int(key)] = deepcopy(operation["value"])
        else:
            parent[key] = deepcopy(operation["value"])
        return
    if operation["op"] == "remove":
        if isinstance(parent, list):
            del parent[int(key)]
        else:
            del parent[key]
        return
    raise ValueError(f"unsupported fixture operation: {operation['op']}")


def _decision_for_case(case: dict):
    request = _request()
    proof = _proof()
    for operation in case["operations"]:
        _apply_fixture_operation(request, proof, operation)
    return evaluate_financial_admission(AdmissionRequest.from_dict(request), proof)


def test_complete_signal_to_projection_chain_is_admitted() -> None:
    decision = evaluate_financial_admission(
        AdmissionRequest.from_dict(_request()),
        _proof(),
    )

    assert decision.status is AdmissionStatus.ALLOW
    assert decision.entry_admitted is True
    assert decision.venue_dispatch is False
    assert decision.binding is not None


def test_pf53_fixture_is_machine_readable_and_fail_closed() -> None:
    payload = _fixture()
    assert len(payload["cases"]) >= 29
    for case in payload["cases"]:
        decision = _decision_for_case(case)
        assert decision.status.value == case["expected"]["status"], case["id"]
        assert decision.reason.value == case["expected"]["reason"], case["id"]
        assert decision.venue_dispatch is False
        if case["expected"]["status"] == "ALLOW":
            assert decision.entry_admitted is True
            assert decision.binding is not None
        else:
            assert decision.entry_admitted is False


def test_same_epoch_replay_is_idempotent_and_does_not_dispatch() -> None:
    case = next(
        item for item in _fixture()["cases"] if item["id"] == "replay_same_epoch_is_identical"
    )
    first = _decision_for_case(case)
    second = _decision_for_case(case)
    assert first == second
    assert first.status is AdmissionStatus.ALLOW
    assert first.venue_dispatch is False
