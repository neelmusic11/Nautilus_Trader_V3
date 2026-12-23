"""PF5.1 static/non-live financial-journal contract tests."""

from __future__ import annotations

import importlib.util
import inspect
import json
from dataclasses import replace
from decimal import MAX_EMAX, ROUND_FLOOR, Decimal, Inexact, Overflow, localcontext
from pathlib import Path
import re
import sys

import pytest


REPO = Path(__file__).resolve().parents[2]
LEDGER_PATH = REPO / "ops" / "accounting-coordinator" / "ledger.py"
FIXTURE = REPO / "tests" / "v4" / "fixtures" / "financial_journal_cases.json"
SPEC = (
    REPO
    / "docs"
    / "superpowers"
    / "specs"
    / "2026-12-16-v4-pf5-financial-journal-contract.md"
)
SCHEMA_VERSION = "nt-v4-financial-journal-cases/v1"
METHOD_VERSION = "nt-v4-economic-root-method/v1"


def _strict_json_loads(text: str):
    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(text, object_pairs_hook=reject_duplicate_keys)


def _load_ledger():
    module_name = "pf51_ledger"
    spec = importlib.util.spec_from_file_location(module_name, LEDGER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _fixture():
    payload = _strict_json_loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(payload) == {
        "schema_version",
        "task",
        "status",
        "method_version",
        "root_cases",
        "dedupe_cases",
        "lineage_cases",
        "transfer_cases",
        "invalid_cases",
    }
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["task"] == "V4-PF5.1"
    assert payload["status"] == "offline_adversarial_fixture_only"
    assert payload["method_version"] == METHOD_VERSION
    return payload


def _contract():
    text = SPEC.read_text(encoding="utf-8")
    marker = re.compile(
        r"<!-- NT_V4_PF51_FINANCIAL_JOURNAL_CONTRACT_V1_BEGIN -->\s*"
        r"```json\s*(.*?)\s*```\s*"
        r"<!-- NT_V4_PF51_FINANCIAL_JOURNAL_CONTRACT_V1_END -->",
        re.DOTALL,
    )
    matches = marker.findall(text)
    assert len(matches) == 1
    return _strict_json_loads(matches[0])


def test_known_zero_is_distinct_from_unknown_and_unknown_does_not_sum_as_zero():
    ledger = _load_ledger()

    known_zero = ledger.ExactAmount.known(Decimal("0"))
    unknown = ledger.ExactAmount.unknown()

    assert known_zero.is_known is True
    assert known_zero.value == Decimal("0")
    assert unknown.is_known is False
    assert unknown.value is None
    assert ledger.sum_exact_amounts((known_zero,)) == known_zero
    assert ledger.sum_exact_amounts((unknown,)).is_known is False


def test_pf51_fixture_is_complete_and_duplicate_key_safe():
    raw = _fixture()
    expected_root_ids = {
        "futures_realized",
        "futures_fee",
        "futures_funding",
        "futures_rebate",
        "spot_trade",
        "deposit",
        "withdrawal",
        "paired_transfer",
        "manual_unmatched",
        "known_zero",
        "unknown_valuation",
    }
    assert {case["id"] for case in raw["root_cases"]} == expected_root_ids
    assert {case["id"] for case in raw["dedupe_cases"]} == {
        "overlap_replay_noop",
        "changed_payload_conflict",
        "different_endpoint_is_distinct",
        "same_venue_identity_new_epoch_is_distinct",
    }
    assert {case["id"] for case in raw["lineage_cases"]} == {
        "exact_compensation",
        "zero_net_reclassification",
        "missing_lineage_is_invalid",
        "cyclic_compensation_is_invalid",
    }
    assert {case["id"] for case in raw["transfer_cases"]} == {
        "paired_transfer_is_balanced",
        "unpaired_transfer_is_invalid",
    }
    assert {case["id"] for case in raw["invalid_cases"]} == {
        "manual_unmatched_cannot_settle_or_own",
        "futures_realized_event_type_mismatch",
        "invalid_source_payload_hash",
    }
    with pytest.raises(ValueError, match="duplicate JSON key"):
        _strict_json_loads('{"x": 1, "x": 2}')


def test_pf51_spec_binds_authority_identity_unknown_and_lineage_contract():
    assert SPEC.is_file()
    contract = _contract()
    assert contract["schema_version"] == "nt-v4-financial-journal-contract/v1"
    assert contract["status"] == "implementation_candidate_non_live"
    assert contract["authority"] == {
        "financial_root": "one canonical root per economic fact class",
        "persistence": "existing protected accounting functions",
        "runtime_effect": False,
        "venue_dispatch": False,
    }
    assert contract["identity"]["composite_fields"] == [
        "pool_id",
        "epoch_id",
        "source_endpoint",
        "venue_identity",
    ]
    assert contract["identity"]["fallback"] == {
        "method_version": "nt-v4-venue-identity/v1",
        "source_fields": [
            "source_endpoint",
            "event_type",
            "currency",
            "asset",
            "amount",
            "effective_time_ms",
            "source_payload_hash",
            "postings",
        ],
        "collision": "conflict_blocks_automation",
    }
    assert contract["amount"] == {
        "type": "Decimal",
        "known_zero_distinct_from_unknown": True,
        "unknown_aggregation": "unknown",
        "empty_aggregation": "unknown",
    }
    assert contract["event_types"] == {
        "FUTURES_REALIZED": ["TRADE_REALIZED_PNL"],
        "FUTURES_FEE": ["COMMISSION"],
        "FUTURES_FUNDING": ["FUNDING"],
        "FUTURES_REBATE": ["REBATE"],
        "SPOT_TRADE": ["SPOT_TRADE"],
        "DEPOSIT": ["DEPOSIT"],
        "WITHDRAWAL": ["WITHDRAWAL"],
        "TRANSFER": ["POOL_TRANSFER"],
        "MANUAL_UNMATCHED": ["UNATTRIBUTED"],
        "CORRECTION": ["CORRECTION"],
        "RECLASSIFICATION": [
            "TRADE_REALIZED_PNL",
            "COMMISSION",
            "FUNDING",
            "REBATE",
            "SPOT_TRADE",
            "DEPOSIT",
            "WITHDRAWAL",
            "POOL_TRANSFER",
        ],
    }
    assert contract["transfer"] == {
        "group_field": "transfer_group_id",
        "legs": 2,
        "must_balance": True,
        "unknown_amount": "reject",
    }
    assert contract["manual_unmatched"] == {
        "settlement_states": ["UNSETTLED", "SUSPENSE"],
        "attribution_states": ["UNATTRIBUTED", "UNKNOWN"],
    }
    assert contract["replay"] == {
        "same_identity_and_content": "no_op",
        "same_identity_changed_content": "conflict_unsettled",
        "different_epoch_or_endpoint": "distinct_root",
    }
    assert contract["lineage"] == {
        "correction": "append_compensation_exact_inverse",
        "reclassification": "append_zero_net_with_parent",
        "history": "never_edit_in_place",
    }
    assert set(contract["root_methods"]) == {
        "signed_futures_income",
        "signed_spot_trade",
        "signed_cash_movement",
        "paired_transfer",
        "venue_root_suspense",
        "append_compensation",
        "append_reclassification",
    }


def test_root_cases_bind_canonical_method_version_and_recognition_state():
    ledger = _load_ledger()
    for case in _fixture()["root_cases"]:
        root = ledger.EconomicRoot.from_mapping(case["root"])
        expected = case["expected"]
        assert root.method == expected["method"]
        assert root.method_version == METHOD_VERSION
        assert root.fact_class == expected["fact_class"]
        assert root.settlement_state == expected["settlement_state"]
        assert root.attribution_state == expected["attribution_state"]
        assert root.amount.is_known is expected["amount_known"]
        if expected["amount_known"]:
            assert root.amount.value == Decimal(expected["amount"])
        else:
            assert root.amount.value is None


def test_composite_identity_dedupes_replay_but_rejects_changed_economics():
    ledger = _load_ledger()
    for case in _fixture()["dedupe_cases"]:
        roots = tuple(ledger.EconomicRoot.from_mapping(item) for item in case["roots"])
        if case["expected"]["outcome"] == "conflict":
            with pytest.raises(ledger.IdentityConflict, match="economic root"):
                ledger.dedupe_economic_roots(roots)
            continue
        result = ledger.dedupe_economic_roots(roots)
        assert len(result) == case["expected"]["count"]
        if len(result) == 1:
            assert result[0].request_id == case["expected"]["retained_request_id"]


def test_exact_amount_aggregation_is_unknown_if_any_root_is_unknown():
    ledger = _load_ledger()
    assert ledger.sum_exact_amounts(()).is_known is False
    roots = [
        ledger.EconomicRoot.from_mapping(case["root"])
        for case in _fixture()["root_cases"]
        if case["id"] in {"futures_realized", "known_zero", "unknown_valuation"}
    ]
    assert ledger.sum_exact_amounts(root.amount for root in roots).is_known is False
    known = [root.amount for root in roots if root.amount.is_known]
    assert ledger.sum_exact_amounts(known).value == Decimal("12.5")


def test_transfer_groups_are_balanced_pairs():
    ledger = _load_ledger()
    root_cases = {case["id"]: case["root"] for case in _fixture()["root_cases"]}
    for case in _fixture()["transfer_cases"]:
        base = root_cases[case["base_root_case"]]
        roots = [ledger.EconomicRoot.from_mapping(base)]
        counterpart = case.get("counterpart")
        if counterpart is not None:
            roots.append(ledger.EconomicRoot.from_mapping({**base, **counterpart}))
        if case["expected"]["outcome"] == "invalid":
            with pytest.raises(ValueError, match="transfer"):
                ledger.validate_economic_root_lineage(roots)
            continue
        validated = ledger.validate_economic_root_lineage(roots)
        assert validated == tuple(root.root_id for root in roots)


def test_invalid_fixture_cases_fail_closed():
    ledger = _load_ledger()
    root_cases = {case["id"]: case["root"] for case in _fixture()["root_cases"]}
    for case in _fixture()["invalid_cases"]:
        root = {
            **root_cases[case["base_root_case"]],
            **case["mutations"],
        }
        if case["stage"] == "construct":
            with pytest.raises(ValueError):
                ledger.EconomicRoot.from_mapping(root)
            continue
        raise AssertionError(f"unsupported invalid case stage: {case['stage']}")


def test_correction_and_reclassification_lineage_is_append_only_and_exact():
    ledger = _load_ledger()
    for case in _fixture()["lineage_cases"]:
        roots = tuple(ledger.EconomicRoot.from_mapping(item) for item in case["roots"])
        if case["expected"]["outcome"] == "invalid":
            with pytest.raises(ValueError, match="lineage"):
                ledger.validate_economic_root_lineage(roots)
            continue
        validated = ledger.validate_economic_root_lineage(roots)
        assert validated == tuple(root.root_id for root in roots)


def test_lineage_inverse_preserves_currency_and_asset():
    ledger = _load_ledger()
    case = next(
        case
        for case in _fixture()["lineage_cases"]
        if case["id"] == "exact_compensation"
    )
    roots = list(case["roots"])
    roots[1] = {**roots[1], "asset": "BTC"}
    parsed = tuple(ledger.EconomicRoot.from_mapping(root) for root in roots)
    with pytest.raises(ValueError, match="currency or asset"):
        ledger.validate_economic_root_lineage(parsed)


def test_journal_event_binding_retains_source_identity_and_exact_amount():
    ledger = _load_ledger()
    event = ledger.JournalEvent(
        idempotency_key="venue:income:1",
        event_type="FUNDING",
        currency="USDT",
        asset="USDT",
        amount=Decimal("0"),
        event_time_ms=1_700_000_000_000,
        source_identity="income:1",
        source_payload_hash="a" * 64,
        postings=(
            ledger.Posting(
                "HOUSE",
                ledger.HOUSE_UNATTRIBUTED,
                "FUNDING",
                Decimal("0"),
                "USDT",
                "USDT",
            ),
        ),
    )
    root = ledger.EconomicRoot.from_journal_event(
        event,
        pool_id="pool-futures",
        epoch_id="epoch-1",
        source_endpoint="binance_futures:income",
        fact_class="FUTURES_FUNDING",
        method="signed_futures_income",
        method_version=METHOD_VERSION,
        ingested_at_ms=1_700_000_000_100,
        raw_payload_ref="raw://income:1",
        request_id="request-1",
        page_identity="page-1",
    )
    assert root.identity == (
        "pool-futures",
        "epoch-1",
        "binance_futures:income",
        "income:1",
    )
    assert root.amount.is_known is True
    assert root.amount.value == Decimal("0")
    assert root.source_payload_hash == "a" * 64


def test_missing_venue_identity_uses_versioned_deterministic_fallback():
    ledger = _load_ledger()
    event = ledger.JournalEvent(
        idempotency_key="local:derived:1",
        event_type="FUNDING",
        currency="USDT",
        asset="USDT",
        amount=Decimal("1.25"),
        event_time_ms=1_700_000_000_000,
        source_identity=None,
        source_payload_hash="b" * 64,
        postings=(
            ledger.Posting(
                "HOUSE",
                ledger.HOUSE_UNATTRIBUTED,
                "FUNDING",
                Decimal("1.25"),
                "USDT",
                "USDT",
            ),
        ),
    )
    root = ledger.EconomicRoot.from_journal_event(
        event,
        pool_id="pool-futures",
        epoch_id="epoch-1",
        source_endpoint="binance_futures:income",
        fact_class="FUTURES_FUNDING",
        method="signed_futures_income",
        method_version=METHOD_VERSION,
        ingested_at_ms=1_700_000_000_100,
        raw_payload_ref="raw://derived:1",
        request_id="request-derived",
        page_identity="page-derived",
    )
    assert root.venue_identity.startswith("nt-v4-venue-identity/v1:")
    assert root.venue_identity_method == "nt-v4-venue-identity/v1"


def test_invalid_float_or_settled_unknown_value_fails_closed():
    ledger = _load_ledger()
    with pytest.raises((TypeError, ValueError), match="Decimal"):
        ledger.ExactAmount.known(0.0)
    unknown = next(
        case["root"]
        for case in _fixture()["root_cases"]
        if case["id"] == "unknown_valuation"
    )
    invalid = {**unknown, "settlement_state": "SETTLED"}
    with pytest.raises(ValueError, match="unknown"):
        ledger.EconomicRoot.from_mapping(invalid)


def test_pf51_pure_seam_uses_no_external_transport_or_database_imports():
    source = inspect.getsource(_load_ledger())
    assert "psycopg2" not in source
    assert "requests" not in source
    assert "socket" not in source


def test_existing_coordinator_and_repository_remain_the_only_write_boundary():
    main_source = (REPO / "ops" / "accounting-coordinator" / "main.py").read_text(
        encoding="utf-8"
    )
    repository_source = (
        REPO / "ops" / "accounting-coordinator" / "repository.py"
    ).read_text(encoding="utf-8")
    assert "repository.append_journal_event" in main_source
    assert "append_accounting_journal_event" in repository_source
    assert "append_strategy_attribution_event" in repository_source
    assert "create_order" not in main_source
    assert "submit_order" not in main_source


@pytest.mark.parametrize("precision", [4, 28, 60])
@pytest.mark.parametrize("trap", [False, True])
@pytest.mark.parametrize("values,expected", [
    (("1234567890123456789012345678.91", "-1234567890123456789012345678.90"), "0.01"),
    (("99999999999999999999.999999999999999999", "1E-18"), "1E20"),
    (("1E120", "1E-120", "-1E120"), "1E-120"),
    (("9999",) * 101, "1009899"),
    (("1E-40", "-1E-40"), "0"),
])
def test_exact_context_independent_sum(precision, trap, values, expected):
    ledger = _load_ledger()
    amounts = [ledger.ExactAmount.known(Decimal(v)) for v in values]
    with localcontext() as ctx:
        ctx.prec = precision
        ctx.traps[Inexact] = trap
        ctx.clear_flags()
        for sequence in (amounts, reversed(amounts)):
            assert ledger.sum_exact_amounts(iter(sequence)).value == Decimal(expected)
        assert ctx.prec == precision and ctx.traps[Inexact] is trap
        assert not any(ctx.flags.values())


@pytest.mark.parametrize("kind", ["transfer", "correction"])
@pytest.mark.parametrize("rounded", [False, True])
@pytest.mark.parametrize("trap", [False, True])
def test_exact_context_independent_inverse(kind, rounded, trap):
    ledger = _load_ledger()
    data = _fixture()
    if kind == "transfer":
        case = next(c for c in data["transfer_cases"] if c["id"] == "paired_transfer_is_balanced")
        base = next(c["root"] for c in data["root_cases"] if c["id"] == case["base_root_case"])
        roots = [base, {**base, **case["counterpart"]}]
    else:
        roots = next(c["roots"] for c in data["lineage_cases"] if c["id"] == "exact_compensation")
    first, second = map(ledger.EconomicRoot.from_mapping, roots)
    known = ledger.ExactAmount.known
    first = replace(first, amount=known(Decimal("-1234567890123456789012345678.91")))
    inverse = "1234567890123456789012345679" if rounded else "1234567890123456789012345678.91"
    second = replace(second, amount=known(Decimal(inverse)))
    with localcontext() as ctx:
        ctx.prec = 28
        ctx.traps[Inexact] = trap
        ctx.clear_flags()
        if rounded:
            with pytest.raises(ValueError, match="not balanced|not an exact inverse"):
                ledger.validate_economic_root_lineage([first, second])
        else:
            assert ledger.validate_economic_root_lineage([first, second]) == (
                first.root_id, second.root_id,
            )
        assert not any(ctx.flags.values())


def test_exact_context_zero_exponent_does_not_set_precision():
    ledger = _load_ledger()
    known = ledger.ExactAmount.known
    zero = known(Decimal((0, (0,), MAX_EMAX)))
    cent = known(Decimal("0.01"))
    assert ledger.sum_exact_amounts([zero, cent]) == cent
    assert ledger.sum_exact_amounts([zero]).canonical_value() == "0"
    assert ledger.sum_exact_amounts([zero, ledger.ExactAmount.unknown()]).value is None


def test_exact_context_respects_existing_flags_and_tight_limits():
    ledger = _load_ledger()
    known = ledger.ExactAmount.known
    amounts = [known(Decimal(v)) for v in ("1E120", "0.001", "-1E120")]
    with localcontext() as ctx:
        ctx.prec, ctx.Emin, ctx.Emax, ctx.rounding = 2, -2, 2, ROUND_FLOOR
        ctx.traps[Overflow] = True
        ctx.clear_flags()
        ctx.flags[Inexact] = True
        flags, traps = dict(ctx.flags), dict(ctx.traps)
        assert ledger.sum_exact_amounts(amounts).value == Decimal("0.001")
        assert dict(ctx.flags) == flags and dict(ctx.traps) == traps
        assert (ctx.prec, ctx.Emin, ctx.Emax, ctx.rounding) == (2, -2, 2, ROUND_FLOOR)
