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


def _independent_host():
    from ntv4.runtime.native_host import AccountMode, HostMode, NativeHostConfig, NativeSourceIdentity

    source = NativeSourceIdentity(
        strategy_id="S1_V1C", strategy_version="strategy-commit-1",
        strategy_path="synthetic/strategy.py", strategy_import_path="synthetic.strategy:Strategy",
        config_id="s1-v1c-config-1", config_path="synthetic/config.py",
        config_import_path="synthetic.config:Config", config_sha256="1" * 64,
        source_commit="2" * 40, source_tree="3" * 40, source_sha256="a" * 64,
    )
    return NativeHostConfig(
        identity=source, account_uid="binance-s1-v1c", account_mode=AccountMode.HEDGING,
        account_type="USDT_FUTURES", credential_version="cred-s1-v1c-2026-12-15",
        livenode_id="NTV4-S1-V1C-001", deployment_id="ntv4-s1-v1c-001",
        deployment_digest="4" * 64, accounting_epoch="epoch-2026-12-15-01",
        desired_state_owner="ntv4-manager-s1", fencing_generation=4,
        mode=HostMode.LIVE, instrument_ids=("BTCUSDT-PERP.BINANCE",),
    )


def _expected_proposal(price="942", observed_ms=19):
    from decimal import Decimal
    from nui.sdk.pnl_calculator import PendingIncrease

    # Independent of the pending inventory and its pins.
    return PendingIncrease(
        "new", None, "BTCUSDT-PERP.BINANCE", Decimal("1"), Decimal(price),
        True, observed_ms, "generation-1", "row:1",
    )


def _reconciliation_cut(*, working=False, as_of_ns=20_000_000):
    """Normalized PF6.1 inputs, separate from the request and calculator."""
    account = "binance-s1-v1c"
    instrument = "BTCUSDT-PERP.BINANCE"
    scope = dict(account_uid=account, account_mode="HEDGING", generation="generation-1")

    def row(identity, digit):
        return dict(identity=identity, instrument_id=instrument, report_sha256=digit * 64)

    reports = {
        "account": [dict(identity=account, report_sha256="a" * 64)],
        "orders": [row("order:1", "b")],
        "fills": [row("native:fill:1", "c")],
        "positions": [row("position:1", "d")],
        "protection": [],
    }
    if working:
        reports["orders"].append(row("working", "e"))
    pages = [
        dict(**scope, authority="nautilus_trader", stream=stream, records=deepcopy(rows),
             page_index=0, page_count=1, watermark=stream + ":1")
        for stream, rows in reports.items()
    ]
    return dict(
        pages=pages, observed_generation="generation-1", as_of_ns=as_of_ns,
        account_inventory=dict(**scope, source="independent_account", complete=True,
                               selected_instruments=[instrument], cached_instruments=[instrument],
                               reports=reports),
        retry_counts=dict.fromkeys(reports, 0), uncertain_items=[], stale_streams=[],
        dedupe_conflicts=[], manual_activity=[], external_activity=[],
    )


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
                                host_config=_independent_host(),
                                # Pinned independently of the host under test.
                                expected_source_identity_sha256=(
                                    "bae472d63e16daf06243839fa233cb98b341eae75605cc4fbaa34643b72de097"
                                ),
                                reconciliation=_reconciliation_cut(),
                                journal_root_sha256="5" * 64, calculator_input=cut,
                                expected_proposal=_expected_proposal(),
                                gross_evidence=_gross_evidence(request, cut))


def test_calculator_bound_exact_cut_and_no_dispatch():
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.entry_admitted and not decision.venue_dispatch
    from dataclasses import replace

    assert decision.binding.gross_exposure.within_ceiling
    structural = evaluate_financial_admission(request, proof)
    assert structural.binding.gross_exposure is None
    original = replace(decision.binding, gross_exposure=None, gross_inventory=None)
    assert replace(decision, binding=original) == structural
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
    context["gross_evidence"] = _gross_evidence(request, cut)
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
    from dataclasses import replace

    host = cut["host_config"]
    source = replace(host.identity, source_commit="0" * 39 + "1", config_sha256="0" * 63 + "2")
    cut["host_config"] = replace(host, livenode_id="node-β", identity=source)
    cut["expected_source_identity_sha256"] = "f00d7dc779409409e75298b7163546b189f3b1b4d144e4bc4912543bf0573933"
    cut["gross_evidence"] = _gross_evidence(request, cut["calculator_input"])
    decision = evaluate_financial_admission(request, proof)
    bound = evaluate_calculator_bound_admission(request, proof, **cut)
    assert bound.binding.gross_exposure.within_ceiling
    original = replace(bound.binding, gross_exposure=None, gross_inventory=None)
    assert replace(bound, binding=original) == decision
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


def test_calculator_bound_requires_independent_host():
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    context.pop("host_config", None)
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert not decision.entry_admitted and not decision.venue_dispatch
    assert decision.reason.value == "IDENTITY_MISMATCH"


@pytest.mark.parametrize("field,value", [
    ("account_uid", "another"), ("credential_version", "older"),
    ("strategy_id", "S3"), ("strategy_version", "release-2"),
    ("config_id", "other"), ("config_sha256", "b" * 64),
    ("source_commit", "c" * 40), ("source_tree", "d" * 40),
    ("livenode_id", "node-2"), ("deployment_id", "deployment-2"),
    ("deployment_digest", "e" * 64), ("accounting_epoch", "epoch-2"),
    ("desired_state_owner", "manager-2"), ("fencing_generation", 5),
    ("product", "SPOT"), ("mode", "BACKTEST"), ("instrument_ids", ()),
    ("instrument_ids", ("ETHUSDT-PERP.BINANCE",)),
    ("instrument_ids", ("BTCUSDT-PERP.BINANCE", "BTCUSDT.BINANCE")),
    ("credential_ref", "secret://synthetic-unused"), ("host", {}), ("host", None),
])
def test_calculator_bound_host_mismatch(field, value, monkeypatch):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk import pnl_calculator

    request, proof, context = _calculator_bound_case()
    host = context["host_config"]
    if field == "host":
        host = value
    elif field == "product":
        host = replace(host, account_type=value, account_mode="NETTING")
    elif hasattr(host.identity, field):
        from dataclasses import asdict
        from hashlib import sha256

        host = replace(host, identity=replace(host.identity, **{field: value}))
        # Keep the source pin valid so only the durable identity can reject this change.
        encoded = json.dumps(asdict(host.identity), sort_keys=True, separators=(",", ":"))
        context["expected_source_identity_sha256"] = sha256(encoded.encode("ascii")).hexdigest()
    else:
        host = replace(host, **{field: value})
    context["host_config"] = host

    def unexpected(*args, **kwargs):
        pytest.fail("host mismatch must deny before calculator replay")

    monkeypatch.setattr(pnl_calculator, "calculate_admission_values", unexpected)
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "IDENTITY_MISMATCH"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("field,value", [
    ("native_risk_bypass", True), ("enable_live", True), ("enable_live", 0),
    ("account_mode", "HEDGING"), ("fencing_generation", 4.0),
    ("instrument_ids", ["BTCUSDT-PERP.BINANCE"]),
    ("instrument_ids", ("BTCUSDT-PERP.BINANCE",) * 2),
    ("identity", None), ("source_sha256", "0" * 64),
    ("account_uid", None), ("account_type", "SPOT"),
])
def test_calculator_bound_host_malformed(field, value):
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    host = context["host_config"]
    target = host.identity if field == "source_sha256" else host
    object.__setattr__(target, field, value)
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "IDENTITY_MISMATCH"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("typed", [False, True])
@pytest.mark.parametrize("case", ["dict", "list", "nested", "unreadable", "canonical"])
def test_host_snapshot_shape(typed, case, monkeypatch):
    from dataclasses import replace
    from types import MappingProxyType
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk import pnl_calculator

    class Unreadable(dict):
        def items(self):
            raise RuntimeError("unreadable")

    request, proof, context = _calculator_bound_case()
    host = context["host_config"]
    if typed:
        request = AdmissionRequest.from_dict(request)
    if case == "canonical":
        context["host_config"] = replace(host, strategy_config={"levels": [{"size": 1}]})
        result = evaluate_calculator_bound_admission(request, proof, **context)
        assert result.entry_admitted and not result.venue_dispatch
        return

    def unexpected(*args, **kwargs):
        pytest.fail("invalid host reached calculator replay")

    monkeypatch.setattr(pnl_calculator, "calculate_admission_values", unexpected)
    value = {
        "dict": {"levels": [1]},
        "list": MappingProxyType({"levels": [1]}),
        "nested": MappingProxyType({"levels": ({"size": 1},)}),
        "unreadable": MappingProxyType(Unreadable()),
    }[case]
    object.__setattr__(host, "strategy_config", value)
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "IDENTITY_MISMATCH"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("field", ["seam_enabled", "durable_identity", "presented_lease"])
def test_host_snapshot_revalidates_typed_request(field):
    from types import MappingProxyType
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    raw, proof, context = _calculator_bound_case()
    typed = AdmissionRequest.from_dict(raw)
    if field == "seam_enabled":
        value = 1
    else:
        key = "generation" if field == "presented_lease" else "fencing_generation"
        value = MappingProxyType(dict(raw[field], **{key: 4.0}))
    object.__setattr__(typed, field, value)
    raw[field] = value
    for request in (raw, typed):
        result = evaluate_calculator_bound_admission(request, proof, **context)
        assert result.reason.value == "INVALID_REQUEST"
        assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("typed", [False, True])
@pytest.mark.parametrize("case", ["omitted", "key", "values", "items"])
def test_host_config_inconsistent_mapping(typed, case):
    from types import MappingProxyType
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    class Inconsistent(dict):
        def values(self):
            if case == "values":
                raise KeyError("unreadable")
            return ()

        def items(self):
            if case == "key":
                raise KeyError("unreadable")
            return () if case == "items" else super().items()

    request, proof, context = _calculator_bound_case()
    if typed:
        request = AdmissionRequest.from_dict(request)
    host = context["host_config"]
    object.__setattr__(host, "strategy_config", MappingProxyType(Inconsistent(levels=[1])))
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.reason.value == "IDENTITY_MISMATCH"
    assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("field", ["native_risk", "financial_evidence", "durable_lease"])
def test_host_typed_unknown_fields(field):
    from types import MappingProxyType
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    class Hidden(dict):
        def __iter__(self):
            return (key for key in super().__iter__() if key != "extra")

    request, proof, context = _calculator_bound_case()
    typed = AdmissionRequest.from_dict(request)
    object.__setattr__(typed, field, MappingProxyType(Hidden(request[field], extra=True)))
    decision = evaluate_calculator_bound_admission(typed, proof, **context)
    assert decision.reason.value == "INVALID_REQUEST"
    assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("case", ["disabled", "bypass", "extra", "lookup", "numeric"])
def test_host_direct_mapping_mismatch(case):
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    class Contrary(dict):
        def __getitem__(self, key):
            if key == "seam_enabled":
                if case == "disabled":
                    return False
                if case == "numeric":
                    return 1
                if case == "lookup":
                    raise KeyError(key)
            if key == "bypass":
                return True
            return super().__getitem__(key)

        def keys(self):
            return [*super().keys(), "extra"] if case == "extra" else super().keys()

    request, proof, context = _calculator_bound_case()
    if case == "bypass":
        request["native_risk"] = Contrary(request["native_risk"])
    else:
        request = Contrary(request)
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.reason.value == "INVALID_REQUEST"
    assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("reason", [
    "ADMITTED_TO_NATIVE_RISK", "ADMISSION_DISABLED", "STALE_LEASE", "NATIVE_RISK_BYPASS_FORBIDDEN",
])
def test_host_direct_mapping_defensive_copy(reason):
    from collections.abc import Mapping
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    class Copies(Mapping):
        def __getitem__(self, key):
            return deepcopy(request[key])

        def __iter__(self):
            return iter(request)

        def __len__(self):
            return len(request)

    request, proof, context = _calculator_bound_case()
    if reason == "ADMISSION_DISABLED":
        request["seam_enabled"] = False
    elif reason == "STALE_LEASE":
        request["now_ns"] = request["durable_lease"]["expires_at_ns"]
    elif reason == "NATIVE_RISK_BYPASS_FORBIDDEN":
        request["native_risk"]["bypass"] = True
    decision = evaluate_calculator_bound_admission(Copies(), proof, **context)
    assert decision.reason.value == reason
    assert not decision.venue_dispatch


@pytest.mark.parametrize("parent,field,alias", [
    ("risk", "bypass", True), ("risk", "bypass", 0),
    ("financial", "fencing_generation", 4.0), ("typed", "fencing_generation", 4.0),
])
@pytest.mark.parametrize("consistent", [False, True])
def test_host_nested_alternate_views(parent, field, alias, consistent):
    from types import MappingProxyType
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    record = "native_risk" if parent == "risk" else "identity"

    class Child(dict):
        contrary = False

        def __getitem__(self, key):
            if self.contrary and key == field and parent != "typed":
                return alias
            return super().__getitem__(key)

        def values(self):
            for key, value in super().items():
                yield alias if self.contrary and key == field else value

    class Outer(dict):
        def __getitem__(self, key):
            value = super().__getitem__(key)
            if key != record:
                return value
            child = Child(value)
            child.contrary = not consistent and parent != "typed"
            return MappingProxyType(child) if parent == "typed" else child

        def items(self):
            for key, value in super().items():
                if parent == "typed" and key == record:
                    child = Child(value)
                    child.contrary = not consistent
                    value = MappingProxyType(child)
                yield key, value

    raw, proof, context = _calculator_bound_case()
    if parent == "risk":
        request = Outer(raw)
        request[record] = Child(raw[record])
    elif parent == "financial":
        request = raw
        source = raw["financial_evidence"]
        source[record] = Child(source[record])
        request["financial_evidence"] = Outer(source)
    else:
        request = AdmissionRequest.from_dict(raw)
        evidence = Outer(request.financial_evidence)
        object.__setattr__(request, "financial_evidence", MappingProxyType(evidence))
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.reason.value == ("ADMITTED_TO_NATIVE_RISK" if consistent else "INVALID_REQUEST")
    assert decision.entry_admitted is consistent and not decision.venue_dispatch


def test_gross_evidence_required_even_when_structural_flag_is_true():
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    context.pop("gross_evidence", None)
    assert request["financial_evidence"]["pending_open_gross_proven"] is True
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert not result.entry_admitted and not result.venue_dispatch
    assert result.reason.value == "PF5_CAPITAL_EVIDENCE_INCOMPLETE"


def _gross_evidence(request, calculator, price="942", *, instrument="BTCUSDT-PERP.BINANCE"):
    """Synthetic upstream evidence with a distinct client ID for the proposed increase."""
    from dataclasses import replace
    from decimal import Decimal
    from hashlib import sha256
    from nui.sdk import pnl_calculator as pnl
    from tests.v4.test_pf5_pnl_calculator import _ceiling_case, _ceiling_pin

    identity = request["durable_identity"]
    binding = dict(identity=identity, account_type="USDT_FUTURES", instrument_id="BTCUSDT-PERP.BINANCE")
    raw = json.dumps(binding, sort_keys=True, separators=(",", ":")).encode("ascii")
    baseline = _ceiling_case(calculator)
    policy = replace(
        baseline["expected"], strategy_id=identity["strategy_id"], account_uid=identity["account_uid"],
        accounting_epoch=identity["accounting_epoch"], journal_root_sha256="5" * 64,
        execution_identity_sha256=sha256(raw).hexdigest(),
    )
    funds = replace(baseline["collateral"], cut=policy)
    limits = replace(baseline["limits"], checkpoint=replace(baseline["limits"].checkpoint, cut=policy))
    rows = (pnl.PendingIncrease(
        "new", None, instrument, Decimal(1), Decimal(price), True, 19, policy.source_generation, "row:1",
    ),)
    inventory = pnl.GrossInventory(policy, calculator.positions, calculator.valuation_max_age_ms, rows, "new", True)
    return dict(
        expected=policy, collateral=funds, limits=limits, pending=rows,
        proposed_client_id="new", inventory_complete=True,
        expected_collateral_sha256=_ceiling_pin("collateral", funds),
        expected_limits_sha256=_ceiling_pin("gross-limits", limits),
        expected_exposure_sha256=_ceiling_pin("gross-exposure", inventory),
    )


@pytest.mark.parametrize("price,within", [
    ("941.999999999999999999", True), ("942", True), ("942.000000000000000001", False),
])
def test_gross_ceiling_is_mandatory_at_comparison(price, within):
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk.pnl_calculator import calculate_gross_exposure

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    context["gross_evidence"] = evidence = _gross_evidence(request, cut, price)
    context["expected_proposal"] = _expected_proposal(price)
    replay = calculate_gross_exposure(cut, **evidence)
    assert replay.within_ceiling is within
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.entry_admitted is within and not result.venue_dispatch
    assert result.binding.gross_exposure == replay
    assert result.binding.gross_inventory.positions == cut.positions
    assert result.binding.gross_inventory.pending == evidence["pending"]
    assert result.binding.gross_inventory.proposed_client_id == evidence["proposed_client_id"]
    assert result.binding.gross_inventory.cut == evidence["expected"]
    assert result.binding.gross_inventory.valuation_max_age_ms == cut.valuation_max_age_ms
    assert result.binding.gross_inventory.complete is True
    if not within:
        assert result.reason.value == "PF5_GROSS_LIMIT_EXCEEDED"


@pytest.mark.parametrize("fault", [
    "missing_pin", "additional", "instrument", "partial", "wrong_owner",
    "other_account", "old_fence", "collateral_pin", "limits_pin", "exposure_pin",
    "assigned_proposal", "historical_order", "foreign_working", "different_root",
])
def test_gross_rejects_incomplete_or_substituted_evidence(fault):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk import pnl_calculator as pnl
    from tests.v4.test_pf5_pnl_calculator import _ceiling_pin

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    evidence = context["gross_evidence"]
    if fault == "missing_pin":
        del evidence["expected_exposure_sha256"]
    elif fault == "additional":
        evidence["caller_admitted"] = True
    elif fault == "instrument":
        context["gross_evidence"] = _gross_evidence(request, cut, "100", instrument="ETHUSDT-PERP.BINANCE")
        context["expected_proposal"] = replace(_expected_proposal("100"), instrument_id="ETHUSDT-PERP.BINANCE")
    elif fault == "partial":
        evidence["inventory_complete"] = False
    elif fault in ("wrong_owner", "other_account", "old_fence"):
        other = deepcopy(request)
        key, value = {
            "wrong_owner": ("desired_state_owner", "other"), "other_account": ("account_uid", "other"),
            "old_fence": ("fencing_generation", 3),
        }[fault]
        other["durable_identity"][key] = value
        context["gross_evidence"] = _gross_evidence(other, cut)
    elif fault.endswith("_pin"):
        evidence["expected_" + fault[:-4] + "_sha256"] = "e" * 64
    else:
        proposal, = evidence["pending"]
        pending = (replace(proposal, price_usdt=proposal.price_usdt / 3),)
        context["expected_proposal"] = _expected_proposal("314")
        if fault == "different_root":
            new = replace(evidence["expected"], journal_root_sha256="8" * 64)
            evidence["expected"] = new
            funds = replace(evidence["collateral"], cut=new)
            limits = replace(evidence["limits"], checkpoint=replace(evidence["limits"].checkpoint, cut=new))
            evidence.update(
                collateral=funds, limits=limits, expected_collateral_sha256=_ceiling_pin("collateral", funds),
                expected_limits_sha256=_ceiling_pin("gross-limits", limits),
            )
        elif fault == "assigned_proposal":
            pending = (replace(proposal, native_id="issued"),)
        else:
            working = replace(pending[0], client_id="working", native_id=proof["native_order"]["order_id"])
            if fault == "foreign_working":
                working = replace(working, native_id="other", instrument_id="ETHUSDT-PERP.BINANCE")
            pending += (working,)
        inventory = pnl.GrossInventory(
            evidence["expected"], cut.positions, cut.valuation_max_age_ms, pending, "new", True,
        )
        evidence.update(pending=pending, expected_exposure_sha256=_ceiling_pin("gross-exposure", inventory))
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    if fault in {"instrument", "different_root", "historical_order", "foreign_working",
                 "wrong_owner", "other_account", "old_fence"}:
        assert decision.reason.value == "PF5_PROJECTION_NOT_TIED"
    else:
        assert decision.reason.value == "PF5_CAPITAL_EVIDENCE_INCOMPLETE"
    assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("source", ["mark", "collateral", "pending", "working"])
@pytest.mark.parametrize("cut_ms,now_ms", [(30_049, 30_049), (30_049, 30_050), (30_050, 30_050), (30_051, 30_051)])
def test_gross_expiry_at_or_after_cut(source, cut_ms, now_ms):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk import pnl_calculator as pnl
    from tests.v4.test_pf5_pnl_calculator import _ceiling_pin

    request, proof, context = _calculator_bound_case()
    request["now_ns"] = now_ms * 1_000_000
    for item in (request["financial_evidence"], proof, proof["projection"]):
        item["as_of_ns"] = cut_ms * 1_000_000

    def observed(key):
        return 50 if source == key else cut_ms

    original = context["calculator_input"]
    position = original.positions[0]
    mark = replace(position.valuation, valuation_time_ms=observed("mark"), observed_time_ms=cut_ms)
    context["calculator_input"] = cut = replace(
        original, as_of_ms=cut_ms, capital=replace(original.capital, as_of_ms=cut_ms),
        positions=(replace(position, valuation=mark),), valuation_max_age_ms=60_000,
    )
    context["gross_evidence"] = evidence = _gross_evidence(request, cut, price="471")
    context["expected_proposal"] = _expected_proposal("471", observed("pending"))
    context["reconciliation"] = _reconciliation_cut(working=True, as_of_ns=cut_ms * 1_000_000)
    funds = replace(evidence["collateral"], observed_ms=observed("collateral"))
    row = evidence["pending"][0]
    rows = (
        replace(row, observed_ms=observed("pending")),
        replace(row, observed_ms=observed("working"), client_id="other", native_id="working", source_ref="row:2"),
    )
    inventory = pnl.GrossInventory(evidence["expected"], cut.positions, cut.valuation_max_age_ms, rows, "new", True)
    evidence.update(
        collateral=funds, expected_collateral_sha256=_ceiling_pin("collateral", funds),
        pending=rows, expected_exposure_sha256=_ceiling_pin("gross-exposure", inventory),
    )
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.entry_admitted is (now_ms < 30_050) and not result.venue_dispatch
    if now_ms >= 30_050:
        assert result.reason.value == "PF5_EVIDENCE_STALE"


@pytest.mark.parametrize("source", ["collateral", "pending", "mark"])
@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_gross_observations_expire_at_decision_ns(source, delta):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk import pnl_calculator as pnl
    from tests.v4.test_pf5_pnl_calculator import _ceiling_pin

    request, proof, context = _calculator_bound_case()
    cut = replace(context["calculator_input"], valuation_max_age_ms=60_000)
    context["calculator_input"] = cut
    context["gross_evidence"] = evidence = _gross_evidence(request, cut)
    observation = 18 if source == "mark" else 1
    context["expected_proposal"] = _expected_proposal(observed_ms=1 if source == "pending" else 19)
    if source == "collateral":
        funds = replace(evidence["collateral"], observed_ms=observation)
        evidence.update(collateral=funds, expected_collateral_sha256=_ceiling_pin("collateral", funds))
    elif source == "pending":
        rows = (replace(evidence["pending"][0], observed_ms=observation),)
        inventory = pnl.GrossInventory(
            evidence["expected"], cut.positions, cut.valuation_max_age_ms, rows, "new", True,
        )
        evidence.update(pending=rows, expected_exposure_sha256=_ceiling_pin("gross-exposure", inventory))
    request["now_ns"] = (observation + 30_000) * 1_000_000 + delta
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.entry_admitted is (delta < 0) and not result.venue_dispatch
    if delta >= 0:
        assert result.reason.value == "PF5_EVIDENCE_STALE"


@pytest.mark.parametrize("reason", ["ADMISSION_DISABLED", "STALE_LEASE", "NATIVE_RISK_BYPASS_FORBIDDEN"])
def test_gross_comparison_preserves_earlier_denials(reason, monkeypatch):
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk import pnl_calculator as pnl

    request, proof, context = _calculator_bound_case()
    if reason == "ADMISSION_DISABLED":
        request["seam_enabled"] = False
    elif reason == "STALE_LEASE":
        request["now_ns"] = request["durable_lease"]["expires_at_ns"]
    else:
        request["native_risk"]["bypass"] = True

    def unexpected(*args, **kwargs):
        pytest.fail("reached gross calculation despite an earlier denial")

    monkeypatch.setattr(pnl, "calculate_gross_exposure", unexpected)
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == reason and not result.entry_admitted and not result.venue_dispatch


def test_expected_proposal_cannot_be_inferred_from_gross_inventory():
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    context.pop("expected_proposal", None)
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert not decision.entry_admitted and not decision.venue_dispatch
    assert decision.reason.value == "PF5_CAPITAL_EVIDENCE_INCOMPLETE"


@pytest.mark.parametrize("field,value", [
    ("client_id", "another"), ("native_id", "already-issued"),
    ("instrument_id", "ETHUSDT-PERP.BINANCE"), ("remaining", "1.000000000000000001"),
    ("price_usdt", "943"), ("price_usdt", "942.000000000000000001"),
    ("conservative", False), ("observed_ms", 18), ("generation", "generation-2"),
    ("source_ref", "other-row"),
])
def test_expected_proposal_is_independent_of_repinned_inventory(field, value):
    from dataclasses import replace
    from decimal import Decimal
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    if field in {"price_usdt", "remaining"}:
        value = Decimal(value)
    context["expected_proposal"] = replace(_expected_proposal(), **{field: value})
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "PF5_PROJECTION_NOT_TIED"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("field,value", [
    ("remaining", 1), ("remaining", True), ("price_usdt", 942.0),
    ("conservative", 1), ("observed_ms", 19.0), ("client_id", None),
])
def test_expected_proposal_requires_exact_types(field, value):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    context["expected_proposal"] = replace(_expected_proposal(), **{field: value})
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert not result.entry_admitted and not result.venue_dispatch


def test_expected_proposal_cannot_be_replaced_by_another_pending_row():
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk.pnl_calculator import GrossInventory
    from tests.v4.test_pf5_pnl_calculator import _ceiling_pin

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    evidence = context["gross_evidence"] = _gross_evidence(request, cut, price="470")
    row, = evidence["pending"]
    other = replace(row, client_id="other", source_ref="row:2")
    context["expected_proposal"] = _expected_proposal("470")
    for rows in ((row, other), (other, row), (other, row, row)):
        for chosen in ("new", "other"):
            inventory = GrossInventory(
                evidence["expected"], cut.positions, cut.valuation_max_age_ms, rows, chosen, True,
            )
            evidence.update(
                pending=rows, proposed_client_id=chosen,
                expected_exposure_sha256=_ceiling_pin("gross-exposure", inventory),
            )
            result = evaluate_calculator_bound_admission(request, proof, **context)
            assert result.entry_admitted is (chosen == "new")
            assert not result.venue_dispatch
            if chosen != "new":
                assert result.reason.value == "PF5_PROJECTION_NOT_TIED"


@pytest.mark.parametrize("changed", ["proposal", "working"])
def test_expected_proposal_cannot_hide_pending_fields_from_the_pin(changed):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk.pnl_calculator import GrossInventory
    from tests.v4.test_pf5_pnl_calculator import _ceiling_pin

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    evidence = context["gross_evidence"] = _gross_evidence(request, cut, price="470")
    context["expected_proposal"] = _expected_proposal("470")
    row, = evidence["pending"]
    working = replace(row, client_id="other", native_id="active", source_ref="row:2")
    target = row if changed == "proposal" else working
    object.__setattr__(target, "__dataclass_fields__", {})
    rows = (row, working)
    inventory = GrossInventory(evidence["expected"], cut.positions, cut.valuation_max_age_ms, rows, "new", True)
    evidence.update(pending=rows, expected_exposure_sha256=_ceiling_pin("gross-exposure", inventory))
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "PF5_CAPITAL_EVIDENCE_INCOMPLETE"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("first", [False, True])
def test_expected_proposal_precision_must_match_every_replay(first):
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk.pnl_calculator import GrossInventory
    from tests.v4.test_pf5_pnl_calculator import _ceiling_pin

    request, proof, context = _calculator_bound_case()
    cut, evidence = context["calculator_input"], context["gross_evidence"]
    row, = evidence["pending"]
    other = _expected_proposal("942.00")
    assert row == other
    rows = (row, other) if first else (other, row)
    inventory = GrossInventory(evidence["expected"], cut.positions, cut.valuation_max_age_ms, rows, "new", True)
    evidence.update(pending=rows, expected_exposure_sha256=_ceiling_pin("gross-exposure", inventory))
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "PF5_PROJECTION_NOT_TIED"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("target", [
    "position", "valuation", "inventory_cut", "funds", "funds_cut",
    "limits", "checkpoint", "checkpoint_cut",
])
def test_gross_pin_requires_all_declared_fields(target):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk.pnl_calculator import GrossInventory
    from tests.v4.test_pf5_pnl_calculator import _ceiling_pin

    request, proof, context = _calculator_bound_case()
    cut, evidence = context["calculator_input"], context["gross_evidence"]
    policy = evidence["expected"]
    funds = replace(evidence["collateral"], cut=replace(policy))
    checkpoint = replace(evidence["limits"].checkpoint, cut=replace(policy))
    limits = replace(evidence["limits"], checkpoint=checkpoint)
    position, = cut.positions
    record = {
        "position": position, "valuation": position.valuation, "inventory_cut": policy,
        "funds": funds, "funds_cut": funds.cut, "limits": limits,
        "checkpoint": checkpoint, "checkpoint_cut": checkpoint.cut,
    }[target]
    object.__setattr__(record, "__dataclass_fields__", {})
    inventory = GrossInventory(
        policy, cut.positions, cut.valuation_max_age_ms, evidence["pending"], "new", True,
    )
    evidence.update(
        collateral=funds, limits=limits,
        expected_collateral_sha256=_ceiling_pin("collateral", funds),
        expected_limits_sha256=_ceiling_pin("gross-limits", limits),
        expected_exposure_sha256=_ceiling_pin("gross-exposure", inventory),
    )
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "PF5_CAPITAL_EVIDENCE_INCOMPLETE"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("index,field", [
    (None, "instrument_id"), (None, "base_asset"),
    (0, "economic_root"), (1, "economic_root"), (2, "economic_root"),
])
def test_missing_tie_field_after_complete_report_denies(index, field):
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk.pnl_calculator import calculate_admission_values

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    record = cut.positions[0] if index is None else cut.journal_facts[index]
    object.__delattr__(record, field)
    # These identities are required for the tie, not for the six report values.
    view = calculate_admission_values(cut, strategy_id=proof["identity"]["strategy_id"])
    assert view.projection.status == "COMPLETE"
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.status is AdmissionStatus.DENY
    assert decision.reason.value == "PF5_CAPITAL_EVIDENCE_INCOMPLETE"
    assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("index,field", [
    (None, "instrument_id"), (None, "base_asset"),
    (0, "economic_root"), (1, "economic_root"), (2, "economic_root"),
])
@pytest.mark.parametrize("fault", ["alias", "unreadable"])
def test_tie_requires_plain_text(index, field, fault):
    from collections import UserString
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    class Folded(str):
        def __eq__(self, other):
            return self.casefold() == str(other).casefold()

        def __ne__(self, other):
            return not self == other

        __hash__ = str.__hash__

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    record = cut.positions[0] if index is None else cut.journal_facts[index]
    original = getattr(record, field)
    if fault == "unreadable":
        value = UserString(original)
        del value.data
        object.__setattr__(record, field, value)
    elif index is None:
        object.__setattr__(record, field, Folded(original.swapcase()))
    else:
        facts = list(cut.journal_facts)
        facts[index] = replace(record, economic_root=Folded(original.upper()))
        context["calculator_input"] = replace(cut, journal_facts=tuple(facts))
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.status is AdmissionStatus.DENY
    assert result.reason.value == "PF5_CAPITAL_EVIDENCE_INCOMPLETE"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("source", ["mark", "capital", "claim"])
@pytest.mark.parametrize("target", ["position", "fact"])
@pytest.mark.parametrize("fault", ["extra", "hidden", "missing"])
def test_tie_preserves_report_denial(source, target, fault):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    if source == "capital":
        cut = replace(cut, capital=replace(cut.capital, as_of_ms=0))
        request["now_ns"] = 30_000_000_000
    elif source == "mark":
        cut = replace(cut, valuation_max_age_ms=10)
        request["now_ns"] = 28_000_001
    else:
        proof["projection"]["metrics"]["capital"]["value"] = "1001"
    context["calculator_input"] = cut
    context["gross_evidence"] = _gross_evidence(request, cut)
    before = evaluate_calculator_bound_admission(request, proof, **context)
    assert before.reason.value == ("PF5_PROJECTION_NOT_TIED" if source == "claim" else "PF5_EVIDENCE_STALE")
    row = cut.positions[0] if target == "position" else cut.journal_facts[0]
    if fault == "missing":
        object.__delattr__(row, "instrument_id" if target == "position" else "economic_root")
    else:
        object.__setattr__(row, "extra" if fault == "extra" else "__dataclass_fields__", {})
    after = evaluate_calculator_bound_admission(request, proof, **context)
    assert after == before
    assert not after.entry_admitted and not after.venue_dispatch


@pytest.mark.parametrize("target", ["journal_id", "component", "position_id"])
def test_tie_rejects_non_plain_report_keys_before_hashing(target):
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    class UnreadableKey(str):
        def __hash__(self):
            raise RuntimeError("non-plain key reached calculator")

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    row = cut.positions[0] if target == "position_id" else cut.journal_facts[0]
    key = "component" if target == "component" else "identity"
    object.__setattr__(row, key, UnreadableKey(getattr(row, key)))
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "PF5_CALCULATOR_UNBOUND"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("target", ["watermark", "source", "fact", "capital", "mark", "unreadable"])
def test_report_identity_requires_plain_text_before_replay(target):
    from collections import UserString
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    class Opaque(str):
        def __ne__(self, other):
            raise RuntimeError("unexpected identity comparison")

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    record, key = {
        "source": (cut, "source_generation"), "watermark": (cut, "journal_watermark"),
        "fact": (cut.journal_facts[0], "generation"), "capital": (cut.capital, "generation"),
        "mark": (cut.positions[0].valuation, "generation"), "unreadable": (cut, "journal_watermark"),
    }[target]
    value = Opaque(getattr(record, key))
    if target == "unreadable":
        value = UserString(value)
        del value.data
    object.__setattr__(record, key, value)
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "PF5_CALCULATOR_UNBOUND"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("index", range(3))
@pytest.mark.parametrize("reverse", [False, True])
def test_report_identity_rejects_duplicate_before_unsafe_comparison(index, reverse):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    class Opaque(str):
        def __eq__(self, other):
            raise RuntimeError("unexpected root comparison")

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    fact = cut.journal_facts[index]
    for root in (fact.economic_root, Opaque(fact.economic_root)):
        copy = replace(fact, economic_root=root)
        rows = (copy, *cut.journal_facts) if reverse else (*cut.journal_facts, copy)
        context["calculator_input"] = replace(cut, journal_facts=rows)
        result = evaluate_calculator_bound_admission(request, proof, **context)
        assert result.reason.value == "PF5_PROJECTION_NOT_TIED"
        assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("target,field,value", [
    ("mark", "price", "100"), ("mark", "price", "0"),
    ("mark", "asset", "ETH"), ("mark", "quote_currency", "EUR"),
    ("position", "side", "UNKNOWN"), ("mark", "observed_time_ms", 17),
    ("mark", "observed_time_ms", -1), ("mark", "valuation_time_ms", -1),
    ("capital", "as_of_ms", -1), ("capital", "payload_hash", ""),
    ("capital", "source_identity", ""), ("fill", "source_payload_hash", ""),
    ("fill", "event_time_ms", -1), ("fee", "event_time_ms", -1), ("funding", "event_time_ms", -1),
])
def test_report_invariants_rechecked_with_independent_pins(target, field, value):
    from decimal import Decimal
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk.pnl_calculator import calculate_admission_values

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    position, = cut.positions
    fill, fee, funding = cut.journal_facts
    row = {
        "mark": position.valuation, "position": position, "capital": cut.capital,
        "fill": fill, "fee": fee, "funding": funding,
    }[target]
    original = calculate_admission_values(cut, strategy_id=position.strategy_id)
    assert evaluate_calculator_bound_admission(request, proof, **context).entry_admitted
    if field == "side":
        # The report takes the short branch for non-LONG; preserve the loss of 2.
        object.__setattr__(row, "entry_price", Decimal(98))
    object.__setattr__(row, field, Decimal(value) if field == "price" else value)
    assert calculate_admission_values(cut, strategy_id=position.strategy_id).values == original.values
    context["gross_evidence"] = _gross_evidence(request, cut)
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.status is AdmissionStatus.DENY
    assert result.reason.value == "PF5_CAPITAL_EVIDENCE_INCOMPLETE"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("price,within", [(99, True), (100, False)])
def test_report_invariants_zero_times_and_coherent_marks(price, within):
    from dataclasses import replace
    from decimal import Decimal
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    cut = context["calculator_input"]
    position, = cut.positions
    mark = replace(position.valuation, price=Decimal(price), valuation_time_ms=0, observed_time_ms=0)
    leg = replace(position, entry_price=Decimal(price + 1), mark_price=mark.price, valuation=mark)
    cut = replace(cut, positions=(leg,), capital=replace(cut.capital, as_of_ms=0),
                  journal_facts=tuple(replace(f, event_time_ms=0) for f in cut.journal_facts))
    context.update(calculator_input=cut, gross_evidence=_gross_evidence(request, cut))
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.entry_admitted is within and not result.venue_dispatch
    assert result.binding.gross_exposure.gross_after == 942 + 2 * price
    assert result.binding.gross_exposure.ceilings.gross_ceiling == 1140

def test_account_cut_page_flag_alone_cannot_admit():
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    assert request["reconciliation_complete"] is True
    context.pop("reconciliation", None)
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.reason.value == "RECONCILIATION_INCOMPLETE"
    assert not decision.entry_admitted and not decision.venue_dispatch

@pytest.mark.parametrize("fault", [
    "uncached", "outside_orders", "outside_fills", "outside_positions", "outside_protection",
    "missing_position", "partial", "no_inventory", "receipt", "empty", "retry", "manual",
    "external", "conflict", "stale", "uncertain", "observed", "unknown", "clock", "clock_type",
])
def test_account_cut_incomplete_denies_even_with_positive_page_flag(fault):
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    cut = context["reconciliation"]
    inventory = cut["account_inventory"]
    if fault.startswith("outside_"):
        stream = fault.removeprefix("outside_")
        inventory["reports"][stream].append(dict(
            identity="missing", instrument_id="ETHUSDT-PERP.BINANCE", report_sha256="e" * 64,
        ))
    elif fault == "uncached":
        inventory["cached_instruments"].clear()
    elif fault == "partial":
        cut["pages"][0]["partial"] = True
    elif fault == "missing_position":
        cut["pages"][3]["records"].clear()
    elif fault == "no_inventory":
        del cut["account_inventory"]
    elif fault == "receipt":
        context["reconciliation"] = {"account_coverage_complete": True}
    elif fault == "empty":
        cut["pages"] = []
    elif fault == "retry":
        del cut["retry_counts"]["fills"]
    elif fault in ("external", "manual"):
        cut[fault + "_activity"].append({"identity": "unattributed"})
    elif fault == "conflict":
        cut["dedupe_conflicts"].append("order:1")
    elif fault == "stale":
        cut["stale_streams"].append("orders")
    elif fault == "uncertain":
        cut["uncertain_items"].append("in-flight")
    elif fault == "observed":
        cut["observed_generation"] = "generation-2"
    elif fault == "unknown":
        cut["required_streams"] = ["account"]
    else:
        cut["as_of_ns"] = 20_000_001 if fault == "clock" else 20_000_000.0
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.reason.value == "RECONCILIATION_INCOMPLETE"
    assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("fault", [
    "selection", "other_uid", "other_mode", "other_generation",
    "position", "order", "fill", "unseen_leg", "unpriced_order", "other_instrument",
])
def test_account_cut_consistent_reports_must_match_financial_scope(fault):
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.manager.order_reconciler import evaluate_reconciliation_completeness

    request, proof, context = _calculator_bound_case()
    cut = context["reconciliation"]
    inventory = cut["account_inventory"]
    reports = inventory["reports"]
    if fault in ("selection", "other_instrument"):
        for key in ("selected_instruments", "cached_instruments"):
            inventory[key].append("ETHUSDT-PERP.BINANCE")
        if fault == "other_instrument":
            from dataclasses import replace
            host = context["host_config"]
            context["host_config"] = replace(host, instrument_ids=tuple(inventory["selected_instruments"]))
            reports["positions"][0]["instrument_id"] = "ETHUSDT-PERP.BINANCE"
    elif fault == "other_uid":
        inventory["account_uid"] = reports["account"][0]["identity"] = "another"
    elif fault == "other_mode":
        inventory["account_mode"] = "NETTING"
    elif fault == "other_generation":
        inventory["generation"] = cut["observed_generation"] = "generation-2"
    elif fault in ("unseen_leg", "unpriced_order"):
        rows = reports["positions" if fault == "unseen_leg" else "orders"]
        rows.append(dict(rows[0], identity="extra"))
    else:
        reports[fault + "s"][0]["identity"] = "other"

    scope = {key: inventory[key] for key in ("account_uid", "account_mode", "generation")}
    for page in cut["pages"]:
        page.update(scope, records=deepcopy(reports[page["stream"]]))
    complete = evaluate_reconciliation_completeness(
        **scope, **{k: v for k, v in cut.items() if k != "as_of_ns"},
    )
    assert complete["account_coverage_complete"]
    decision = evaluate_calculator_bound_admission(request, proof, **context)
    assert decision.reason.value == "RECONCILIATION_INCOMPLETE"
    assert not decision.entry_admitted and not decision.venue_dispatch


@pytest.mark.parametrize("stamp,now,denial", [
    (0, 0, None),
    (False, 0, "RECONCILIATION_INCOMPLETE"),
    (False, 30_000_000_000, "PF5_EVIDENCE_STALE"),
])
def test_account_cut_zero_requires_integer_timestamp(stamp, now, denial):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from nui.sdk.pnl_calculator import GrossInventory
    from tests.v4.test_pf5_pnl_calculator import _ceiling_pin

    request, proof, context = _calculator_bound_case()
    request["now_ns"] = now
    for item in (request["financial_evidence"], proof, proof["projection"]):
        item["as_of_ns"] = 0
    original = context["calculator_input"]
    position, = original.positions
    mark = replace(position.valuation, valuation_time_ms=0, observed_time_ms=0)
    cut = replace(original, as_of_ms=0, capital=replace(original.capital, as_of_ms=0),
                  positions=(replace(position, valuation=mark),),
                  journal_facts=tuple(replace(f, event_time_ms=0) for f in original.journal_facts))
    evidence = _gross_evidence(request, cut)
    funds = replace(evidence["collateral"], observed_ms=0)
    rows = (replace(evidence["pending"][0], observed_ms=0),)
    inventory = GrossInventory(evidence["expected"], cut.positions, cut.valuation_max_age_ms, rows, "new", True)
    evidence.update(
        collateral=funds, expected_collateral_sha256=_ceiling_pin("collateral", funds),
        pending=rows, expected_exposure_sha256=_ceiling_pin("gross-exposure", inventory),
    )
    context.update(calculator_input=cut, gross_evidence=evidence, expected_proposal=_expected_proposal(observed_ms=0))
    context["reconciliation"]["as_of_ns"] = stamp
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.entry_admitted is (denial is None) and not result.venue_dispatch
    if denial:
        assert result.reason.value == denial


@pytest.mark.parametrize("field,value", [
    ("absent_pin", None),
    ("source_sha256", "f" * 64),
    ("strategy_path", "synthetic/other.py"),
    ("config_path", "synthetic/other_config.py"),
    ("strategy_import_path", "synthetic.strategy:Other"),
    ("config_import_path", "synthetic.config:Other"),
])
def test_source_identity_pin_covers_executable_and_imports(field, value):
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    if field == "absent_pin":
        context.pop("expected_source_identity_sha256", None)
    else:
        host = context["host_config"]
        context["host_config"] = replace(host, identity=replace(host.identity, **{field: value}))
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "IDENTITY_MISMATCH"
    assert not result.entry_admitted and not result.venue_dispatch


@pytest.mark.parametrize("pin", [None, True, b"x" * 64, "0" * 64, "a" * 64, "upper", "alias"])
def test_source_identity_pin_is_exact_and_after_earlier_denials(pin):
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    class Equal(str):
        def __eq__(self, other):
            return True

        def __ne__(self, other):
            return False

    request, proof, context = _calculator_bound_case()
    if pin == "upper":
        pin = context["expected_source_identity_sha256"].upper()
    elif pin == "alias":
        pin = Equal("wrong")
    context["expected_source_identity_sha256"] = pin
    invalid = evaluate_calculator_bound_admission(request, proof, **context)
    assert invalid.reason.value == "IDENTITY_MISMATCH"
    assert not invalid.entry_admitted and not invalid.venue_dispatch
    request["seam_enabled"] = False
    earlier = evaluate_calculator_bound_admission(request, proof, **context)
    assert earlier.reason.value == "ADMISSION_DISABLED"
    assert not earlier.entry_admitted and not earlier.venue_dispatch


def test_source_identity_pin_preserves_non_ascii_source_spelling():
    from dataclasses import replace
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    host = context["host_config"]
    source = replace(host.identity, strategy_path="synthetic/δ.py")
    context["host_config"] = replace(host, identity=source)
    context["expected_source_identity_sha256"] = "f4a0f95c45f0745d88439c9969ea437083e29353f41be84972fa7f81c793cf58"
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.entry_admitted and not result.venue_dispatch


def test_source_identity_pin_cannot_merge_config_and_executable():
    from dataclasses import asdict, replace
    from hashlib import sha256
    from ntv4.risk_admission import evaluate_calculator_bound_admission

    request, proof, context = _calculator_bound_case()
    host = context["host_config"]
    source = replace(host.identity, strategy_path=host.identity.config_path)
    context["host_config"] = replace(host, identity=source)
    raw = json.dumps(asdict(source), sort_keys=True, separators=(",", ":")).encode("ascii")
    context["expected_source_identity_sha256"] = sha256(raw).hexdigest()
    result = evaluate_calculator_bound_admission(request, proof, **context)
    assert result.reason.value == "IDENTITY_MISMATCH"
    assert not result.entry_admitted and not result.venue_dispatch
