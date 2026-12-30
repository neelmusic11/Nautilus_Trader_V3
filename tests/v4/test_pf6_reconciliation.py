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
    coverage = contract["account_coverage"]
    assert coverage["result"] == "account_coverage_complete"
    assert coverage["when_absent"] is False
    assert coverage["streams"] == contract["input"]["required_streams"]
    assert coverage["activation_authority"] is False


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


def _cut():
    return next(c["input"] for c in _fixture()["cases"] if c["id"] == "duplicate_replay_is_deduped")


def _unknown(data):
    result = evaluate_reconciliation_completeness(**data)
    assert result["outcome"] == "unknown" and result["reasons"]
    assert result["complete"] is False and result["reconciliation_complete"] is False
    assert result["observe_only"] is True and result["venue_mutation"] is False
    assert result["cancel_enabled"] is False
    return result


@pytest.mark.parametrize("field,value", [
    ("stale_streams", ["order"]), ("stale_streams", None), ("stale_streams", "orders"),
    ("required_streams", [" orders"]), ("observe_only", "false"), ("observe_only", 1),
    ("manual_activity", None), ("external_activity", {}), ("uncertain_items", False),
    ("uncertain_items", None), ("dedupe_conflicts", None), ("dedupe_conflicts", {}),
    ("retry_counts", {"orders": True}), ("manual_activity", [{}]),
    ("external_activity", [{"identity": 3}]),
])
def test_exact_cut_requires_typed_inputs(field, value):
    _unknown({**_cut(), field: value})


@pytest.mark.parametrize("field", ["account_uid", "account_mode", "generation", "authority"])
def test_exact_cut_no_context_aliases(field):
    data = _cut()
    original = data.get(field, data["pages"][0][field])
    _unknown({**data, field: " " + original})
    data["pages"][0][field] = original + " "
    _unknown(data)
    data["pages"][0][field] = original
    for page in data["pages"]:
        page["records"][0][field] = original + " "
    result = _unknown(data)
    reason = "crossed_generation" if field == "generation" else "context_mismatch"
    assert reason in result["reasons"] and not result["dedupe_conflicts"]


@pytest.mark.parametrize("mode", ["SPOT", "hedging", "UNKNOWN", True])
def test_exact_cut_mode_must_be_native(mode):
    data = _cut()
    data["account_mode"] = mode
    for page in data["pages"]:
        page["account_mode"] = mode
    _unknown(data)


@pytest.mark.parametrize("field,value", [
    ("stream", "orders "), ("watermark", True), ("watermark", " token"),
    ("watermark", "a\x00b"), ("stale", 0), ("stale", None), ("page_index", False),
])
def test_exact_cut_invalid_page(field, value):
    data = _cut()
    data["pages"][0][field] = value
    _unknown(data)


@pytest.mark.parametrize("row", [
    {"identity": True}, {"identity": " alias"}, {"identity": "order\n"},
    {"identity": "other", "x": float("nan")}, {"identity": "other", "value": object()},
    {"identity": "other", "details": {1: 2}},
])
def test_exact_cut_invalid_records(row):
    data = _cut()
    data["pages"][0]["records"] = [row]
    _unknown(data)


def test_exact_cut_output_preserves_one_copy_and_index_order():
    data = _cut()
    first, last = data["pages"]
    data["pages"].reverse()
    result = evaluate_reconciliation_completeness(**data)
    assert result["outcome"] == "attested" and result["complete"] is True
    assert result["records_by_stream"]["orders"] == first["records"]
    assert result["streams"]["orders"]["watermarks"] == [first["watermark"], last["watermark"]]
    assert result["streams"]["orders"]["record_count"] == 2
    assert result["streams"]["orders"]["unique_record_count"] == 1
    assert result["deduplicated_identities"] == ["order-1"]


def test_exact_cut_conflict_does_not_erase_either_observation():
    data = _cut()
    data["pages"][1]["records"][0]["status"] = "CONFLICT"
    result = _unknown(data)
    assert result["dedupe_conflicts"] == ["order-1"]
    assert result["records_by_stream"]["orders"] == [p["records"][0] for p in data["pages"]]


@pytest.mark.parametrize("source", ["pages", "manual_activity", "external_activity"])
def test_exact_cut_snapshots_nested_evidence(source):
    data = _cut()
    row = {"identity": "different", "details": {"ids": ["native"]}}
    if source == "pages":
        data["pages"][0]["records"].insert(0, row)
    else:
        data[source] = [row]
    result = evaluate_reconciliation_completeness(**data)
    assert result["complete"] is True
    row["details"]["ids"].clear()
    items = result["records_by_stream"]["orders"] if source == "pages" else result[source]
    assert items[0]["details"]["ids"] == ["native"]


def test_exact_cut_missing_pages_are_bounded(monkeypatch):
    from nui.manager import order_reconciler

    def bounded(*args):
        indexes = range(*args)
        assert len(indexes) <= 128
        return indexes

    monkeypatch.setattr(order_reconciler, "range", bounded, raising=False)
    data = _cut()
    for page in data["pages"]:
        page["page_count"] = 1_000_000
    result = _unknown(data)
    assert result["missing_page_count"] == 999_998
    assert result["missing_pages_truncated"] is True
    assert len(result["missing_pages"]) == 128
    assert result["missing_pages"][-1] == {"stream": "orders", "page_index": 129}


@pytest.mark.parametrize("fault", [
    "watermark", "generation", "account_uid", "uncertain", "conflict", "retry", "count", "missing",
])
def test_exact_cut_partial_stream_cannot_attest(fault):
    data = _cut()
    if fault == "uncertain":
        data["uncertain_items"] = ["order-1"]
    elif fault == "conflict":
        data["pages"][0]["records"][0]["status"] = "CONFLICT"
    elif fault == "retry":
        data["retry_counts"] = {}
    elif fault == "count":
        data["pages"][0]["page_count"] = 3
    elif fault == "missing":
        data["pages"] = []
    else:
        data["pages"][0][fault] = "" if fault == "watermark" else "wrong"
    result = _unknown(data)
    assert result["streams"]["orders"]["complete"] is False
    if fault in {"count", "missing"}:
        assert result["missing_page_count"] is None


@pytest.mark.parametrize("source", ["pages", "manual_activity", "external_activity"])
def test_exact_cut_generator_snapshot_precedes_next_item(source):
    data = _cut()
    pages = data["pages"]
    row = {"identity": "same", "details": {"status": "OPEN"}}

    def observations():
        yield dict(pages[0], records=[row]) if source == "pages" else row
        row["details"]["status"] = "CANCELED"
        yield dict(pages[1], records=[row]) if source == "pages" else row

    data[source] = observations()
    if source == "pages":
        result = _unknown(data)
        assert result["dedupe_conflicts"] == ["same"]
        rows = result["records_by_stream"]["orders"]
    else:
        rows = evaluate_reconciliation_completeness(**data)[source]
    assert [r["details"]["status"] for r in rows] == ["OPEN", "CANCELED"]


@pytest.mark.parametrize("only_invalid", [False, True])
def test_interrupted_cut_keeps_malformed_page_evidence(only_invalid):
    data = _cut()
    page = data["pages"][0]
    row = {"identity": "same", "status": "OPEN"}
    bad = dict(page, page_index=2, stale=True, generation="other",
               watermark="bad", records=[dict(row, status="CANCELED")])
    data["pages"] = [bad] if only_invalid else [dict(p, records=[row]) for p in data["pages"]] + [bad]
    result = _unknown(data)
    assert {"pagination_incomplete", "stale_evidence", "crossed_generation"} <= set(result["reasons"])
    stream = result["streams"]["orders"]
    assert stream["unique_record_count"] == 1 and not stream["pagination_complete"]
    assert "bad" not in stream["watermarks"]
    assert result["records_by_stream"]["orders"] == ([] if only_invalid else [row]) + bad["records"]
    assert result["dedupe_conflicts"] == ([] if only_invalid else ["same"])


@pytest.mark.parametrize("source", ["pages", "manual_activity", "external_activity"])
@pytest.mark.parametrize("failure", [ValueError, TimeoutError, RuntimeError])
def test_interrupted_cut_retains_observed_prefix(source, failure):
    data = _cut()
    pages = data["pages"]
    row = {"identity": "seen"}

    def cursor():
        yield dict(pages[0], records=[row]) if source == "pages" else row
        raise failure("observation interrupted")

    result = _unknown({**data, source: cursor()})
    records = result["records_by_stream"]["orders"] if source == "pages" else result[source]
    assert records == [row]


def test_exact_cut_duplicate_scope_is_denied_without_doubling_gap():
    data = _cut()
    data["required_streams"] = ["orders", "orders"]
    data["pages"].pop()
    result = _unknown(data)
    assert "required_streams_duplicate" in result["reasons"]
    assert result["missing_pages"] == [{"stream": "orders", "page_index": 1}]
    assert result["missing_page_count"] == 1


@pytest.mark.parametrize("scope", [{"orders"}, frozenset({"orders"})])
def test_exact_cut_supported_subset(scope):
    result = evaluate_reconciliation_completeness(**{**_cut(), "required_streams": scope})
    assert result["complete"] and result["required_streams"] == ["orders"]


def test_exact_cut_bad_index_cannot_hide_disagreeing_count():
    data = _cut()
    data["pages"][0]["page_count"] = 1
    data["pages"][1]["page_index"] = -1
    result = _unknown(data)
    assert result["streams"]["orders"]["pagination_complete"] is False
    assert result["missing_page_count"] is None


def test_exact_cut_valid_stream_denied_alongside_incomplete_stream():
    data = _cut()
    data["required_streams"] = {"positions", "orders"}
    data["retry_counts"]["positions"] = 0
    data["pages"].append(dict(data["pages"][0], stream="positions", records=[]))
    result = _unknown(data)
    assert result["required_streams"] == ["orders", "positions"]
    assert result["streams"]["orders"]["pagination_complete"] is True
    assert result["streams"]["positions"]["pagination_complete"] is False
    assert not any(summary["complete"] for summary in result["streams"].values())


@pytest.mark.parametrize("bad_index", [2, 3, 1_000_000])
@pytest.mark.parametrize("retain_second", [True, False])
def test_exact_cut_out_of_range_page_is_malformed(bad_index, retain_second):
    data = _cut()
    if not retain_second:
        data["pages"].pop()
    data["pages"].append(dict(data["pages"][0], page_index=bad_index))
    result = _unknown(data)
    assert "pagination_incomplete" in result["reasons"]
    assert result["streams"]["orders"]["pagination_complete"] is False
    assert result["missing_page_count"] is None


@pytest.mark.parametrize("source", ["manual_activity", "external_activity"])
@pytest.mark.parametrize("field", ["account_uid", "account_mode", "authority", "generation"])
@pytest.mark.parametrize("drift", ["other", "padded", "null", "boolean"])
def test_activity_context_contradiction_preserves_evidence(source, field, drift):
    data = _cut()
    expected = data["pages"][0][field]
    wrong = {"other": "other", "padded": " " + expected, "null": None, "boolean": True}
    observations = [
        {"identity": "before", "status": "OPEN"},
        {"identity": "changed", field: wrong[drift], "details": {"sequence": [1]}},
    ]
    result = _unknown({**data, source: observations})

    reason = "crossed_generation" if field == "generation" else "context_mismatch"
    assert result["reasons"] == [reason]
    assert result[source] == observations
    observations[1]["details"]["sequence"].append(2)
    assert result[source][1]["details"]["sequence"] == [1]
    for stream in result["streams"].values():
        assert stream["pagination_complete"] is True
        assert stream["complete"] is False


@pytest.mark.parametrize("source", ["manual_activity", "external_activity"])
def test_activity_context_is_optional_and_only_top_level(source):
    data = _cut()
    context = {key: data["pages"][0][key] for key in (
        "account_uid", "account_mode", "authority", "generation",
    )}
    observations = [
        {"identity": "same", "details": {"authority": "operator", "generation": "prior"}},
        {"identity": "same", "status": "CANCELED", **context},
    ]
    result = evaluate_reconciliation_completeness(**data, **{source: observations})
    assert result["complete"] is True and result["outcome"] == "attested"
    assert result[source] == observations


def _account_coverage_cut():
    uid = "BINANCE-FUTURES-S3"
    market = "BTCUSDT-PERP.BINANCE"
    context = dict(account_uid=uid, account_mode="HEDGING", generation="cut-01")
    reports = {
        "account": [{"identity": uid, "report_sha256": "a" * 64}],
        "orders": [{"identity": "o1", "instrument_id": market, "report_sha256": "b" * 64}],
        "fills": [{"identity": "f1", "instrument_id": market, "report_sha256": "c" * 64}],
        "positions": [{"identity": "p1", "instrument_id": market, "report_sha256": "d" * 64}],
        "protection": [],
    }
    pages = [
        dict(**context, authority="nautilus_trader", stream=stream, page_index=0,
             page_count=1, watermark=stream + ":1", records=[dict(r) for r in rows])
        for stream, rows in reports.items()
    ]
    return dict(
        **context, pages=pages, retry_counts=dict.fromkeys(reports, 0),
        account_inventory=dict(
            **context, source="independent_account", complete=True,
            selected_instruments=[market], cached_instruments=[market], reports=reports,
        ),
    )


def test_account_coverage_is_stronger_than_attested_pages():
    cut = _account_coverage_cut()
    inventory = cut.pop("account_inventory")
    pages = evaluate_reconciliation_completeness(**cut)
    assert pages["complete"] is True
    assert pages["account_coverage_complete"] is False
    result = evaluate_reconciliation_completeness(**cut, account_inventory=inventory)
    assert result["account_coverage_complete"] is True
    assert result["complete"] is True and result["observe_only"] is True
    assert result["venue_mutation"] is False and result["cancel_enabled"] is False


@pytest.mark.parametrize("stream", ["orders", "fills", "positions", "protection"])
@pytest.mark.parametrize("native_saw_report", [False, True])
def test_account_coverage_outside_selection_is_never_cleared(stream, native_saw_report):
    cut = _account_coverage_cut()
    inventory = cut["account_inventory"]
    other = "ETHUSDT-PERP.BINANCE"
    inventory["cached_instruments"].append(other)
    row = dict(identity="unselected", instrument_id=other, report_sha256="e" * 64)
    inventory["reports"][stream].append(row)
    page = next(item for item in cut["pages"] if item["stream"] == stream)
    if native_saw_report:
        page["records"].append(dict(row))
    result = _unknown(cut)
    assert result["account_coverage_complete"] is False
    assert result["records_by_stream"][stream] == page["records"]
    assert result["streams"][stream]["pagination_complete"] is True


@pytest.mark.parametrize("missing", ["orders", "fills", "positions", "cache"])
def test_account_coverage_missing_despite_complete_native_pagination(missing):
    cut = _account_coverage_cut()
    if missing == "cache":
        cut["account_inventory"]["cached_instruments"].clear()
    else:
        next(p for p in cut["pages"] if p["stream"] == missing)["records"].clear()
    assert _unknown(cut)["account_coverage_complete"] is False


@pytest.mark.parametrize(("field", "value"), [
    ("source", "nautilus_trader"), ("generation", "cut-02"),
    ("account_uid", "other"), ("account_mode", "NETTING"),
    ("complete", False), ("complete", 1), ("complete", None), ("stale", True),
    ("selected_instruments", []), ("selected_instruments", "BTCUSDT-PERP.BINANCE"),
    ("selected_instruments", ["BTCUSDT-PERP.BINANCE", "ETHUSDT-PERP.BINANCE"]),
    ("cached_instruments", ["BTCUSDT-PERP.BINANCE"] * 2),
    ("cached_instruments", ["BTCUSDT-PERP.BINANCE", 1]),
    ("reports", {}), ("reports", None), ("reports", [False]),
])
def test_account_coverage_missing_or_crossed_proof(field, value):
    cut = _account_coverage_cut()
    cut["account_inventory"][field] = value
    assert "account_coverage_unproven" in _unknown(cut)["reasons"]


@pytest.mark.parametrize("stream", ["orders", "positions", "fills"])
@pytest.mark.parametrize("side", ["native", "independent"])
@pytest.mark.parametrize("field", ["identity", "report_sha256", "instrument_id"])
def test_account_coverage_requires_exact_report_match(stream, side, field):
    cut = _account_coverage_cut()
    inventory = cut["account_inventory"]
    other = "ETHUSDT-PERP.BINANCE"
    inventory["selected_instruments"].append(other)
    inventory["cached_instruments"].append(other)
    records = inventory["reports"][stream]
    if side == "native":
        records = next(page["records"] for page in cut["pages"] if page["stream"] == stream)
    records[0][field] = dict(identity="other", report_sha256="f" * 64, instrument_id=other)[field]
    assert _unknown(cut)["account_coverage_complete"] is False


@pytest.mark.parametrize(("stream", "field", "value"), [
    ("account", "identity", "other"), ("account", "report_sha256", "g" * 64),
    ("orders", "report_sha256", "a" * 63), ("positions", "report_sha256", None),
    ("fills", "report_sha256", "A" * 64), ("fills", "instrument_id", ""),
    ("orders", "extra", "unexpected"),
])
def test_account_coverage_matching_malformed_reports_are_not_proof(stream, field, value):
    cut = _account_coverage_cut()
    row = cut["account_inventory"]["reports"][stream][0]
    row[field] = value
    next(p for p in cut["pages"] if p["stream"] == stream)["records"] = [dict(row)]
    assert _unknown(cut)["account_coverage_complete"] is False


def test_account_coverage_is_unordered_with_only_exact_native_replays():
    cut = _account_coverage_cut()
    reports = cut["account_inventory"]["reports"]["orders"]
    reports.append(dict(reports[0], identity="o2"))
    native = next(p["records"] for p in cut["pages"] if p["stream"] == "orders")
    native[:] = [dict(reports[1]), dict(reports[0]), dict(reports[0])]
    result = evaluate_reconciliation_completeness(**cut)
    assert result["account_coverage_complete"] is True
    assert result["deduplicated_identities"] == ["o1"]
    reports[1] = dict(reports[0])
    assert _unknown(cut)["account_coverage_complete"] is False


@pytest.mark.parametrize("fault", ["empty_account", "subset", "stale", "pending", "page_gap"])
def test_account_coverage_requires_a_complete_cut(fault):
    cut = _account_coverage_cut()
    if fault == "empty_account":
        cut["account_inventory"]["reports"]["account"].clear()
        cut["pages"][0]["records"].clear()
    elif fault == "subset":
        cut["pages"].pop()
        cut["retry_counts"].pop("protection")
        cut["required_streams"] = list(cut["retry_counts"])
    elif fault == "stale":
        cut["stale_streams"] = ["account"]
    elif fault == "pending":
        cut["uncertain_items"] = ["pending"]
    else:
        cut["pages"][0]["page_count"] = 2
    assert _unknown(cut)["account_coverage_complete"] is False


def test_account_coverage_freezes_independent_cut_before_advancing_native_cursor():
    cut = _account_coverage_cut()
    pages = cut["pages"]
    inventory = cut["account_inventory"]
    inventory["reports"]["fills"].clear()

    def cursor():
        inventory["reports"]["fills"] = pages[2]["records"]
        yield from pages

    cut["pages"] = cursor()
    assert _unknown(cut)["account_coverage_complete"] is False


@pytest.mark.parametrize("index", range(5))
@pytest.mark.parametrize(("field", "value"), [
    ("partial", True), ("complete", False), ("skipped", True),
    ("partial", 0), ("complete", 1), ("skipped", None), ("truncated", True),
])
def test_account_coverage_requires_whole_pages(index, field, value):
    cut = _account_coverage_cut()
    page = cut["pages"][index]
    if page["stream"] != "account":
        page["records"].clear()
        cut["account_inventory"]["reports"][page["stream"]].clear()
    page[field] = value
    legacy = evaluate_reconciliation_completeness(**{**cut, "account_inventory": None})
    assert legacy["complete"] and not legacy["account_coverage_complete"]
    assert not _unknown(cut)["account_coverage_complete"]


def test_account_coverage_accepts_explicit_complete_pages():
    cut = _account_coverage_cut()
    for page in cut["pages"]:
        page.update(partial=False, complete=True, skipped=False, stale=False)
    assert evaluate_reconciliation_completeness(**cut)["account_coverage_complete"] is True


@pytest.mark.parametrize("stream", ["orders", "fills", "positions", "protection"])
@pytest.mark.parametrize("replay_first", [False, True])
def test_account_coverage_checks_each_unicode_replay(stream, replay_first):
    cut = _account_coverage_cut()
    authority = cut["account_inventory"]
    instrument = "\U00020000.BINANCE"
    invalid = "\ud840\udc00.BINANCE"
    assert invalid != instrument and json.dumps(invalid) == json.dumps(instrument)
    authority["selected_instruments"].append(instrument)
    authority["cached_instruments"].append(instrument)
    row = dict(identity="extra", instrument_id=instrument, report_sha256="f" * 64)
    authority["reports"][stream].append(row)
    native = next(p["records"] for p in cut["pages"] if p["stream"] == stream)
    native.extend([dict(row), dict(row)])
    assert evaluate_reconciliation_completeness(**cut)["account_coverage_complete"] is True
    native[-2 if replay_first else -1]["instrument_id"] = invalid
    assert _unknown(cut)["account_coverage_complete"] is False
