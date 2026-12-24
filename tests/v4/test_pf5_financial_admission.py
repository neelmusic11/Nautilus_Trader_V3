"""PF5.3 static/non-live financial admission lineage contract tests."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest

from ntv4.risk_admission import (
    AdmissionRequest,
    AdmissionStatus,
    evaluate_account_bound_admission,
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
        "schema_version": "nt-v4-pf5-financial-admission/v3",
        "identity": identity,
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


def test_livenode_rejects_legacy_and_unbound_financial_proofs():
    proof = _proof()
    proof.pop("identity", None)
    for version in ("v1", "v2", "v3"):
        proof["schema_version"] = "nt-v4-pf5-financial-admission/" + version
        decision = evaluate_financial_admission(_request(), proof)
        assert decision.status is AdmissionStatus.DENY
        assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_product_binding_old_labels_cannot_authorize_complete_evidence(version):
    request, proof = _request(), _proof()
    assert evaluate_financial_admission(request, proof).entry_admitted
    for item, label in (
        (request, "nt-v4-pf4-account-admission/" + version),
        (proof, "nt-v4-pf5-financial-admission/" + version),
    ):
        current = item["schema_version"]
        item["schema_version"] = label
        decision = evaluate_financial_admission(request, proof)
        assert decision.status is AdmissionStatus.DENY
        assert not decision.entry_admitted and not decision.venue_dispatch
        item["schema_version"] = current


def test_livenode_replay_cannot_follow_reassigned_deployment():
    request, proof = _request(), _proof()
    assert evaluate_financial_admission(request, proof).entry_admitted
    for identity in (request["durable_identity"], request["presented_identity"],
                     request["financial_evidence"]["identity"]):
        identity["livenode_id"] = "SAME-DEPLOYMENT-OTHER-NODE"
    decision = evaluate_financial_admission(request, proof)
    assert decision.reason.value == "PF5_EVIDENCE_MISMATCH"
    assert not decision.entry_admitted and not decision.venue_dispatch


def test_livenode_proof_cannot_substitute_a_different_authority_field():
    original = _proof()
    for field, value in original["identity"].items():
        altered = deepcopy(original)
        if field == "account_mode":
            other = "NETTING" if value == "HEDGING" else "HEDGING"
        elif field in {"config_sha256", "source_commit", "source_tree", "deployment_digest"}:
            other = ("a" if value[0] != "a" else "b") * len(value)
        else:
            other = value + 1 if type(value) is int else "changed"
        altered["identity"][field] = other
        decision = evaluate_financial_admission(_request(), altered)
        assert decision.reason.value == "PF5_EVIDENCE_MISMATCH"
        assert decision.status is AdmissionStatus.DENY
        assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("upnl,haircut,margin,valid", [
    ("-15", "0", "1", False),
    ("4", "4", "0", False),
    ("4", "-1", "0", False),
    ("-5", "-10", "1", False),
    ("-5", "-4.9999999999999999999999999999999", "1", False),
    ("0", "0", "-0.00001", False),
    ("0", "-0.01", "0", False),
    ("0", "0", "0", True),
    ("4", "0", "0.0100", True),
    ("-5", "-5.00", "1", True),
])
def test_projection_consistency(upnl, haircut, margin, valid):
    proof = _proof()
    metrics = proof["projection"]["metrics"]
    metrics["unrealized_pnl"]["value"] = upnl
    metrics["negative_upnl"]["value"] = haircut
    metrics["margin_used"]["value"] = margin
    decision = evaluate_financial_admission(_request(), proof)
    assert decision.entry_admitted is valid
    assert not decision.venue_dispatch
    if not valid:
        assert decision.reason.value == "PF5_PROJECTION_NOT_TIED"


@pytest.mark.parametrize("value", ["1_0", "１", "1e2", "+2", ".2", "2.", "01", "-0", "0.00"])
def test_projection_consistency_requires_calculator_text(value):
    proof = _proof()
    proof["projection"]["metrics"]["net_pnl"]["value"] = value
    decision = evaluate_financial_admission(_request(), proof)
    assert not decision.entry_admitted and not decision.venue_dispatch
    assert decision.reason.value == "PF5_EVENT_CHAIN_INVALID"


@pytest.mark.parametrize("age_ns,fresh", [
    (-1, False), (0, True), (29_999_999_999, True),
    (30_000_000_000, False), (30_000_000_001, False),
])
def test_account_age_measured_at_admission(age_ns, fresh):
    request = _request()
    request["now_ns"] = request["financial_evidence"]["as_of_ns"] + age_ns
    for key in ("durable_lease", "presented_lease"):
        request[key]["expires_at_ns"] = request["now_ns"] + 1
    for result in (
        evaluate_account_bound_admission(request),
        evaluate_financial_admission(request, _proof()),
    ):
        assert not result.venue_dispatch
        assert result.entry_admitted is fresh
        if not fresh:
            assert result.reason.value == "PF5_EVIDENCE_STALE"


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


def _lineage_instrument(proof, instrument):
    for record in (
        proof["signal"], proof["intent"], proof["native_order"],
        *proof["economic_events"], proof["position"], proof["journal"], proof["projection"],
    ):
        record["instrument_id"] = instrument


def _account_mode(request, proof, mode):
    for identity in (
        request["durable_identity"], request["presented_identity"],
        request["financial_evidence"]["identity"], proof["identity"],
    ):
        identity["account_mode"] = mode


@pytest.mark.parametrize("mode,instrument", [
    ("NETTING", "BTCUSDT-PERP.BINANCE"),
    ("NETTING", "BTCUSDT.BINANCE"),
    ("HEDGING", "BTCUSDT.BINANCE"),
    ("HEDGING", "ETHUSDT-PERP.BINANCE"),
])
def test_product_binding_cannot_follow_relabelled_chain(mode, instrument):
    request, proof = _request(), _proof()
    _lineage_instrument(proof, instrument)
    _account_mode(request, proof, mode)
    decision = evaluate_financial_admission(request, proof)
    assert decision.status is AdmissionStatus.DENY
    assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("field", ["instrument_id", "account_type"])
@pytest.mark.parametrize("change", ["missing", "wrong_type", "blank", "padded"])
def test_product_binding_required_proof_context(field, change):
    request = _request()
    evidence = request["financial_evidence"]
    if change == "missing":
        del evidence[field]
    else:
        evidence[field] = {"wrong_type": 1, "blank": "", "padded": " " + evidence[field]}[change]
    for decision in (
        evaluate_account_bound_admission(request),
        evaluate_financial_admission(request, _proof()),
    ):
        assert decision.status is AdmissionStatus.DENY
        assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("product,mode,instrument", [
    ("SPOT", "HEDGING", "BTCUSDT.BINANCE"),
    ("SPOT", "NETTING", "BTCUSDT-PERP.BINANCE"),
    ("SPOT", "NETTING", "BTCUSDT.BINANCE\n"),
    ("SPOT", "NETTING", "BTCUSDT.BINANCE.OTHER"),
    ("SPOT", "NETTING", "BTCUSDT_260930.BINANCE"),
    ("USDT_FUTURES", "NETTING", "BTCUSDT-PERP.BINANCE"),
    ("USDT_FUTURES", "HEDGING", "BTCUSDT.BINANCE"),
    ("USDT_FUTURES", "HEDGING", "BTCUSD-PERP.BINANCE"),
    ("USDT_FUTURES", "HEDGING", "BTCUSDC-PERP.BINANCE"),
    ("USDT_FUTURES", "HEDGING", "USDT-PERP.BINANCE"),
    ("USDT_FUTURES", "HEDGING", "BTCUSDT-PERP.OTHER"),
    ("USDT_FUTURES", "HEDGING", "BTCUSDT-PERP.BINANCE\n"),
    ("USDT_FUTURES", "HEDGING", "btcUSDT-PERP.BINANCE"),
    ("USDT_FUTURES", "HEDGING", "ＢTCUSDT-PERP.BINANCE"),
    ("COIN_FUTURES", "HEDGING", "BTCUSD-PERP.BINANCE"),
    ("MARGIN", "NETTING", "BTCUSDT.BINANCE"),
])
def test_product_binding_rejects_incompatible_profiles(product, mode, instrument):
    request, proof = _spot_case() if product == "SPOT" else (_request(), _proof())
    _account_mode(request, proof, mode)
    _lineage_instrument(proof, instrument)
    request["financial_evidence"].update(account_type=product, instrument_id=instrument)
    for decision in (
        evaluate_account_bound_admission(request), evaluate_financial_admission(request, proof),
    ):
        assert not decision.entry_admitted and not decision.venue_dispatch
        expected = "INVALID_REQUEST" if instrument.endswith("\n") else "PF5_EVIDENCE_MISMATCH"
        assert decision.reason.value == expected


def _spot_case(*, funding=False, fee=True, fill=True):
    request, proof = _request(), _proof()
    instrument = "ETHUSDT.BINANCE"
    _account_mode(request, proof, "NETTING")
    _lineage_instrument(proof, instrument)
    request["financial_evidence"].update(account_type="SPOT", instrument_id=instrument)
    # Exercise the PF1.2 Spot identifier, never a real account or strategy.
    owner = dict(account_uid="synthetic-spot", strategy_id="S11")
    for identity in (
        request["durable_identity"], request["presented_identity"],
        request["financial_evidence"]["identity"], proof["identity"],
    ):
        identity.update(
            **owner, config_id="spot-config", credential_version="spot-fixture",
            deployment_id="spot-fixture", livenode_id="spot-node", desired_state_owner="spot-manager",
        )
    for lease in (request["durable_lease"], request["presented_lease"]):
        lease["owner_id"] = "spot-manager"
    for record in (
        proof["signal"], proof["intent"], proof["native_order"],
        *proof["economic_events"], proof["position"], proof["journal"], proof["projection"],
    ):
        record.update(owner)
    include = {"FILL": fill, "FEE": fee, "FUNDING": funding}
    events = [e for e in proof["economic_events"] if include[e["kind"]]]
    proof["economic_events"] = events
    facts = [e["journal_id"] for e in events]
    proof["journal"]["fact_ids"] = facts
    proof["position"]["journal_ids"] = facts.copy()
    proof["position"]["fill_ids"] = [e["event_id"] for e in events if e["kind"] == "FILL"]
    for metric in proof["projection"]["metrics"].values():
        metric["source_ids"] = facts.copy()
    return request, proof


@pytest.mark.parametrize("strategy", [
    "S1_V1C", "S3", "S4", "S5", "S6", "S8", "S11",
    "S2", "S7", "S1", "s11", "S11-extra", "SyntheticSpotActor", "unknown",
])
@pytest.mark.parametrize("spot", [False, True])
def test_launch_strategy_matches_pf12_even_when_every_copy_agrees(strategy, spot):
    from tests.v4.test_execution_authority import _contract

    request, proof = _spot_case() if spot else (_request(), _proof())
    for record in (
        request["durable_identity"], request["presented_identity"],
        request["financial_evidence"]["identity"], proof["identity"],
        proof["signal"], proof["intent"], proof["native_order"],
        *proof["economic_events"], proof["position"], proof["journal"], proof["projection"],
    ):
        record["strategy_id"] = strategy
    venue = "BINANCE_SPOT" if spot else "BINANCE_USDT_M"
    mode = request["durable_identity"]["account_mode"]
    allowed = any(
        binding["venue"] == venue and binding["account_mode"] == mode
        and strategy in binding["strategies"]
        for binding in _contract()["scope"]["launch_bindings"]
    )
    for decision in (
        evaluate_account_bound_admission(request),
        evaluate_financial_admission(request, proof),
    ):
        assert decision.entry_admitted is allowed
        assert decision.reason.value == (
            "ADMITTED_TO_NATIVE_RISK" if allowed else "PF5_EVIDENCE_MISMATCH"
        )
        assert not decision.venue_dispatch


def test_product_binding_spot_chain_replay_without_funding():
    request, proof = _spot_case()
    original = deepcopy(proof)
    decision = evaluate_financial_admission(request, proof)
    assert decision.status is AdmissionStatus.ALLOW
    assert decision.entry_admitted and not decision.venue_dispatch
    assert decision == evaluate_financial_admission(AdmissionRequest.from_dict(request), proof)
    assert proof == original
    assert decision.binding.financial_evidence["instrument_id"] == "ETHUSDT.BINANCE"


@pytest.mark.parametrize("changes", [{"funding": True}, {"fee": False}, {"fill": False}])
def test_product_binding_rejects_incompatible_spot_events(changes):
    request, proof = _spot_case(**changes)
    decision = evaluate_financial_admission(request, proof)
    assert decision.reason.value == "PF5_EVENT_CHAIN_INVALID"
    assert not decision.entry_admitted and not decision.venue_dispatch


def test_product_binding_rejects_cash_margin():
    request, proof = _spot_case()
    proof["projection"]["metrics"]["margin_used"]["value"] = "1"
    decision = evaluate_financial_admission(request, proof)
    assert decision.reason.value == "PF5_PROJECTION_NOT_TIED"
    assert not decision.entry_admitted and not decision.venue_dispatch


def test_product_binding_replay_fails_on_same_profile_different_instrument():
    request, proof = _spot_case()
    _lineage_instrument(proof, "BTCUSDT.BINANCE")
    decision = evaluate_financial_admission(request, proof)
    assert decision.reason.value == "PF5_EVIDENCE_MISMATCH"
    assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("earlier", [None, "ADMISSION_DISABLED", "STALE_LEASE"])
def test_product_binding_checks_futures_type_after_authority(earlier):
    request, proof = _request(), _proof()
    request["financial_evidence"]["account_type"] = "COIN_FUTURES"
    if earlier == "ADMISSION_DISABLED":
        request["seam_enabled"] = False
    if earlier == "STALE_LEASE":
        for lease in (request["durable_lease"], request["presented_lease"]):
            lease["expires_at_ns"] = request["now_ns"]
    for decision in (
        evaluate_account_bound_admission(request), evaluate_financial_admission(request, proof),
    ):
        assert decision.reason.value == (earlier or "PF5_EVIDENCE_MISMATCH")
        assert decision.status is AdmissionStatus.DENY
        assert not decision.entry_admitted and not decision.venue_dispatch


def _calculator_bound_case():
    from decimal import Decimal
    from nui.sdk.pnl_calculator import (
        CalculatorInput, CapitalSnapshot, JournalFact, PositionMark, ValuationEvidence,
    )

    request, proof = _request(), _proof()
    request["now_ns"] = 20_000_000
    for key in ("durable_lease", "presented_lease"):
        request[key]["expires_at_ns"] = 60_000_000_000
    for item in (request["financial_evidence"], proof, proof["projection"]):
        item["as_of_ns"] = 20_000_000
    for key, value in {
        "capital": "1000", "margin_used": "50", "realized_pnl": "3",
        "unrealized_pnl": "-2", "negative_upnl": "-2", "net_pnl": "0.85",
    }.items():
        proof["projection"]["metrics"][key]["value"] = value

    generation, strategy = "generation-1", "S1_V1C"
    facts = tuple(
        JournalFact("journal:" + kind + ":1", "native:" + kind + ":1", strategy,
                    component, Decimal(value), "USDT", 10, "hash-" + kind, generation)
        for kind, component, value in (
            ("fill", "TRADE_REALIZED_PNL", "3"), ("fee", "COMMISSION", "-0.1"),
            ("funding", "FUNDING", "-0.05"),
        )
    )
    mark = ValuationEvidence("BTC", "USDT", Decimal(99), 18, 19, "mark", "hash", generation)
    position = PositionMark("position:1", strategy, "BTCUSDT-PERP.BINANCE", "BTC",
                            "LONG", Decimal(2), Decimal(100), mark.price, "USDT", mark)
    capital = CapitalSnapshot(Decimal(1000), Decimal(1000), Decimal(50), 20, "balance",
                              "hash", generation)
    cut = CalculatorInput(20, "journal-watermark-1", generation, facts, (position,), capital)
    return request, proof, dict(base_asset="BTC", account_uid="binance-s1-v1c", accounting_epoch="epoch-2026-12-15-01",
                                journal_root_sha256="5" * 64, calculator_input=cut)


def test_calculator_bound_exact_cut_and_no_dispatch():
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.entry_admitted and not decision.venue_dispatch
    assert decision == evaluate_financial_admission(request, proof)
    request["seam_enabled"] = False
    context["calculator_input"] = None
    denied = evaluate_calculator_bound_admission(request, proof, **context)
    assert denied.reason.value == "ADMISSION_DISABLED" and not denied.venue_dispatch


@pytest.mark.parametrize("field", [
    "capital", "margin_used", "realized_pnl", "net_pnl", "coherent_loss",
    "account_uid", "accounting_epoch", "journal_root_sha256", "one_ns",
    "missing", "generation", "watermark", "position", "instrument", "extra_leg",
    "strategy", "missing_fact", "extra_fact", "duplicate", "root", "component",
    "stale_mark", "unknown_margin", "wrong_id", "omitted_source", "scale",
    "unrealized_pnl", "negative_upnl",
])
def test_calculator_bound_substitution(field):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    metrics = proof["projection"]["metrics"]
    cut = context["calculator_input"]
    first, *rest = cut.journal_facts
    position, = cut.positions
    if field in ("unrealized_pnl", "negative_upnl"):
        metrics[field]["value"] = "-2.0"
    elif field in metrics:
        metrics[field]["value"] = "999999.99"
    elif field == "coherent_loss":
        for key in ("unrealized_pnl", "negative_upnl"):
            metrics[key]["value"] = "-1"
        metrics["net_pnl"]["value"] = "1.85"
    elif field == "scale":
        metrics["capital"]["value"] = "1000.00"
    elif field == "omitted_source":
        metrics["net_pnl"]["source_ids"] = [first.identity]
    elif field in context:
        context[field] = "6" * 64
    elif field == "one_ns":
        for item in (request["financial_evidence"], proof, proof["projection"]):
            item["as_of_ns"] += 1
        request["now_ns"] += 1
    elif field == "missing":
        context["calculator_input"] = None
    else:
        changes = {
            "generation": dict(
                source_generation="new",
                journal_facts=tuple(replace(f, generation="new") for f in cut.journal_facts),
                positions=(replace(position, valuation=replace(position.valuation, generation="new")),),
                capital=replace(cut.capital, generation="new"),
            ),
            "watermark": dict(journal_watermark="old"),
            "position": dict(positions=(replace(position, identity="other"),)),
            "instrument": dict(positions=(replace(position, instrument_id="other"),)),
            "extra_leg": dict(positions=(position, replace(position, identity="extra", entry_price=position.mark_price))),
            "strategy": dict(positions=(replace(position, strategy_id="other"),)),
            "missing_fact": dict(journal_facts=tuple(rest)),
            "extra_fact": dict(journal_facts=(*rest, first, replace(first, identity="other"))),
            "duplicate": dict(journal_facts=(first, first, *rest)),
            "root": dict(journal_facts=(replace(first, economic_root="other"), *rest)),
            "component": dict(journal_facts=(replace(first, component="CORRECTION"), *rest)),
            "wrong_id": dict(journal_facts=(replace(first, identity="other"), *rest)),
            "stale_mark": dict(valuation_max_age_ms=1),
            "unknown_margin": dict(capital=replace(cut.capital, margin_used=None)),
        }[field]
        context["calculator_input"] = replace(cut, **changes)
    assert evaluate_financial_admission(request, proof).entry_admitted
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.status is AdmissionStatus.DENY
    unbound = {"missing", "strategy", "stale_mark", "unknown_margin"}
    expected = "PF5_CALCULATOR_UNBOUND" if field in unbound else "PF5_PROJECTION_NOT_TIED"
    assert decision.reason.value == expected
    assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("source,delta,admitted", [
    ("capital", -1, True), ("capital", 0, False), ("capital", 1, False),
    ("mark", -1, True), ("mark", 0, True), ("mark", 1, False),
])
def test_calculator_bound_age_at_decision(source, delta, admitted):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    if source == "capital":
        cut = replace(cut, capital=replace(cut.capital, as_of_ms=0))
        request["now_ns"] = 30_000_000_000 + delta
    else:
        cut = replace(cut, valuation_max_age_ms=10)
        request["now_ns"] = 28_000_000 + delta
    context["calculator_input"] = cut
    assert evaluate_financial_admission(request, proof).entry_admitted
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.entry_admitted is admitted and not result.venue_dispatch
    if not admitted:
        assert result.reason.value == "PF5_EVIDENCE_STALE"


@pytest.mark.parametrize("disabled", [True, False])
def test_calculator_bound_preserves_earlier_denial(disabled):
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    if disabled:
        request["seam_enabled"] = False
    else:
        request["now_ns"] = request["durable_lease"]["expires_at_ns"]
    proof["projection"]["metrics"]["capital"]["value"] = 1000.0
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == ("ADMISSION_DISABLED" if disabled else "STALE_LEASE")
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("substitution", ["base", "quote"])
def test_calculator_bound_mark_asset_substitution(substitution):
    from dataclasses import replace
    from decimal import Decimal
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    leg, = cut.positions
    if substitution == "base":
        leg = replace(leg, base_asset="ETH", valuation=replace(leg.valuation, asset="ETH"))
    else:
        leg = replace(leg, quote_currency="USD", valuation=replace(leg.valuation, quote_currency="USD"),
                      conversion=replace(leg.valuation, asset="USD", price=Decimal(1),
                                         source_identity="fx", payload_hash="hash-fx"))
    context["calculator_input"] = replace(cut, positions=(leg,))
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "PF5_PROJECTION_NOT_TIED"
    assert not result.entry_admitted and not result.venue_dispatch


def test_calculator_bound_component_swap_preserves_all_values():
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk.pnl_calculator import calculate_admission_values

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    fill, fee, funding = cut.journal_facts
    swapped = replace(cut, journal_facts=(
        fill, replace(fee, component=funding.component), replace(funding, component=fee.component),
    ))
    original = calculate_admission_values(cut, strategy_id=fill.strategy_id)
    assert calculate_admission_values(swapped, strategy_id=fill.strategy_id).values == original.values
    context["calculator_input"] = swapped
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "PF5_PROJECTION_NOT_TIED"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("field,value", [
    ("livenode_id", "node\x00x"), ("livenode_id", "node\nx"),
    ("credential_version", "v\u200bx"), ("deployment_id", "x\ud800y"),
    ("deployment_id", "x\x7fy"), ("config_id", "x\u202ey"),
    ("source_commit", "0" * 40), ("source_tree", "0" * 40),
    ("config_sha256", "0" * 64), ("deployment_digest", "0" * 64),
    ("signature_ref_sha256", "0" * 64), ("journal_root_sha256", "0" * 64),
])
def test_admission_reference_rejects_matching_invalid_copies(field, value):
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, cut = _calculator_bound_case()
    evidence = request["financial_evidence"]
    if field == "signature_ref_sha256":
        evidence[field] = proof["signature"]["ref_sha256"] = value
    elif field == "journal_root_sha256":
        cut[field] = value
        evidence[field] = proof["journal"]["root_sha256"] = proof["projection"][field] = value
    else:
        for identity in (
            request["durable_identity"], request["presented_identity"],
            evidence["identity"], proof["identity"],
        ):
            identity[field] = value
    for decision in (
        evaluate_account_bound_admission(request), evaluate_financial_admission(request, proof),
        evaluate_calculator_bound_admission(request, proof, **cut),
    ):
        assert decision.reason.value == "INVALID_REQUEST"
        assert decision.status is AdmissionStatus.DENY
        assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("step", ["signal", "intent", "native_order", "position"])
def test_admission_reference_requires_printable_lineage(step):
    request, proof = _request(), _proof()
    proof[step]["event_identity"] += "\x00hidden"
    decision = evaluate_financial_admission(request, proof)
    assert decision.status is AdmissionStatus.DENY
    assert decision.reason.value == "PF5_EVENT_CHAIN_INVALID"
    assert not decision.entry_admitted and not decision.venue_dispatch


def test_admission_reference_preserves_printable_text_and_leading_zeroes():
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, cut = _calculator_bound_case()
    for identity in (
        request["durable_identity"], request["presented_identity"],
        request["financial_evidence"]["identity"], proof["identity"],
    ):
        identity.update(livenode_id="node-β", source_commit="0" * 39 + "1", config_sha256="0" * 63 + "2")
    decision = evaluate_financial_admission(request, proof)
    assert decision == evaluate_calculator_bound_admission(request, proof, **cut)
    assert decision.status is AdmissionStatus.ALLOW and not decision.venue_dispatch
    assert decision.binding.identity["livenode_id"] == "node-β"
    assert decision.binding.identity["source_commit"] == "0" * 39 + "1"
    assert decision.binding.identity["config_sha256"] == "0" * 63 + "2"


@pytest.mark.parametrize("spot", [False, True])
@pytest.mark.parametrize("step", ["signal", "intent", "native_order"])
def test_admission_reference_requires_a_distinct_position_event(spot, step):
    request, proof = _spot_case() if spot else (_request(), _proof())
    assert evaluate_financial_admission(request, proof).status is AdmissionStatus.ALLOW
    proof["position"]["event_identity"] = proof[step]["event_identity"]
    decision = evaluate_financial_admission(request, proof)
    assert decision.status is AdmissionStatus.DENY
    assert decision.reason.value == "PF5_EVENT_CHAIN_INVALID"
    assert not decision.entry_admitted and not decision.venue_dispatch


def test_admission_reference_requires_mapping_before_authority():
    request = _request()
    request["seam_enabled"] = False
    for proof, reason in [(None, "INVALID_REQUEST"), ({}, "ADMISSION_DISABLED")]:
        decision = evaluate_financial_admission(request, proof)
        assert decision.status is AdmissionStatus.DENY
        assert decision.reason.value == reason
        assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("step", ["signal", "intent", "native_order"])
def test_admission_reference_denies_position_reuse_before_calculation(step, monkeypatch):
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk import pnl_calculator

    request, proof, context = _calculator_bound_case()
    assert evaluate_calculator_bound_admission(request, proof, **context).entry_admitted
    proof["position"]["event_identity"] = proof[step]["event_identity"]

    def unexpected(*args, **kwargs):
        pytest.fail("duplicate position event reached calculator")

    monkeypatch.setattr(pnl_calculator, "calculate_admission_values", unexpected)
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.status is AdmissionStatus.DENY
    assert decision.reason.value == "PF5_EVENT_CHAIN_INVALID"
    assert not decision.entry_admitted and not decision.venue_dispatch
