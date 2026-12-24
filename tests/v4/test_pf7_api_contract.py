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


@pytest.mark.parametrize("family,field", [
    ("command", "command_id"), ("command", "command"),
    ("command", "correlation_id"), ("command", "idempotency_key"),
    ("recovery", "episode_id"), ("recovery", "operation_id"),
    ("recovery", "correlation_id"), ("recovery", "idempotency_key"),
])
@pytest.mark.parametrize("value", [" padded", "padded ", "a\nb", "a\0b", "a\u200bb", "a\ud800b"])
def test_receipt_fields_reject_ambiguous_text(family, field, value):
    build = getattr(_contract_module(), f"build_{family}_receipt")
    for case in _fixture()[family + "_cases"]:
        with pytest.raises(ValueError, match=field):
            build(**{**case["input"], field: value})


@pytest.mark.parametrize("family", ["command", "recovery"])
def test_receipt_keys_preserve_printable_identity_without_accepting_padded_alias(family):
    build = getattr(_contract_module(), f"build_{family}_receipt")
    data = _fixture()[family + "_cases"][0]["input"]
    key = "Δ:Order A"
    assert build(**{**data, "idempotency_key": key})["idempotency_key"] == key
    with pytest.raises(ValueError, match="idempotency_key"):
        build(**{**data, "idempotency_key": " " + data["correlation_id"]})


@pytest.mark.parametrize(
    "family,left,right",
    [
        ("command", "command_id", "correlation_id"),
        ("command", "command_id", "idempotency_key"),
        ("command", "correlation_id", "idempotency_key"),
        ("recovery", "episode_id", "operation_id"),
        ("recovery", "episode_id", "correlation_id"),
        ("recovery", "episode_id", "idempotency_key"),
        ("recovery", "operation_id", "correlation_id"),
        ("recovery", "operation_id", "idempotency_key"),
        ("recovery", "correlation_id", "idempotency_key"),
    ],
)
def test_receipt_identity_conflicts_fail_closed(family, left, right):
    build = getattr(_contract_module(), f"build_{family}_receipt")
    for case in _fixture()[family + "_cases"]:
        data = case["input"]
        with pytest.raises(ValueError, match="receipt identity"):
            build(**{**data, left: data[right]})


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


def _single_cut():
    data = next(c["input"] for c in _fixture()["projection_cases"] if c["id"] == "fresh_projection")
    data["payload"].update(
        contract="V4-PF5.2",
        calculator={"id": data["method"], "version": data["method_version"]},
        as_of_ms=data["as_of_ms"],
        source={k: v for k, v in data["source"].items() if k != "kind"},
        reporting_currency="USDT",
        status="COMPLETE",
        reasons=[],
    )
    return data


@pytest.mark.parametrize("export", [False, True])
@pytest.mark.parametrize("path,bad", [
    ("as_of_ms", None),
    ("source.source_generation", True),
    ("source.journal_watermark", ""),
    ("source.kind", " signed_journal"),
    ("source.lineage", [{"table": " LIVE_TRADES "}]),
    ("source.lineage", {"live_trades": True}),
    ("payload.as_of_ms", 1_699_999_999_999),
    ("payload.as_of_ms", 1_700_000_000_000.0),
    ("payload.source.read_only", 1),
    ("payload.source.kind", "live_trades"),
    ("payload.source.kind", "other"),
    ("payload.source.journal_watermark", "other"),
    ("payload.source.source_generation", "other"),
    ("payload.source.lineage", ["live_trades"]),
    ("payload.calculator.id", "other"),
    ("payload.calculator.version", "other"),
    ("payload.reporting_currency", "BTC"),
    ("payload.metrics", {}),
    ("payload.metrics.__projection__", {"value": "1", "state": "KNOWN"}),
    ("payload.metrics.net_pnl.value", None),
    ("payload.metrics.net_pnl.value", 1.5),
    ("payload.metrics.net_pnl.value", True),
    ("payload.metrics.net_pnl.value", "1e3"),
    ("payload.metrics.net_pnl.value", "NaN"),
    ("payload.metrics.net_pnl.value", "١٠"),
    ("payload.metrics.net_pnl.value", "1\n"),
    ("payload.metrics.net_pnl.reason", "unknown"),
    ("payload.metrics.net_pnl.state", "other"),
])
def test_single_cut_rejects_mixed_or_invalid_projection(path, bad, export):
    api = _contract_module()
    data = _single_cut()
    if export:
        data = api.build_projection_envelope(**data)
    target = data
    *prefix, name = path.split(".")
    for key in prefix:
        target = target[key]
    target[name] = bad
    with pytest.raises(ValueError):
        if export:
            api.projection_to_export_rows(data)
        else:
            api.build_projection_envelope(**data)


@pytest.mark.parametrize("field", ["as_of_ms", "source", "calculator"])
def test_single_cut_declared_calculator_cannot_lose_its_bindings(field):
    data = _single_cut()
    del data["payload"][field]
    with pytest.raises(ValueError):
        _contract_module().build_projection_envelope(**data)


@pytest.mark.parametrize("field", ["journal_watermark", "source_generation"])
def test_single_cut_fresh_even_without_embedded_calculator_requires_source(field):
    data = _single_cut()
    data["payload"] = {"metrics": data["payload"]["metrics"]}
    del data["source"][field]
    with pytest.raises(ValueError):
        _contract_module().build_projection_envelope(**data)


@pytest.mark.parametrize("state", ["STALE", "UNKNOWN"])
@pytest.mark.parametrize("bad", ["numeric", "no_reason", "no_value", "complete"])
def test_single_cut_unavailable_is_not_zero_or_complete(state, bad):
    data = _single_cut()
    payload = data["payload"]
    payload["status"] = "STALE" if state == "STALE" else "INCOMPLETE"
    metric = payload["metrics"]["net_pnl"]
    metric.update(state=state, value=None, reason="unavailable")
    if bad == "numeric":
        metric["value"] = "0"
    elif bad == "no_reason":
        del metric["reason"]
    elif bad == "no_value":
        del metric["value"]
    else:
        payload["status"] = "COMPLETE"
    with pytest.raises(ValueError):
        _contract_module().build_projection_envelope(**data)


@pytest.mark.parametrize("state", ["STALE", "UNKNOWN"])
def test_single_cut_preserves_decimal_text_and_missing_evidence(state):
    api = _contract_module()
    data = _single_cut()
    payload = data["payload"]
    payload["status"] = "STALE" if state == "STALE" else "INCOMPLETE"
    payload["metrics"]["gross_pnl"]["value"] = "-9007199254740993.00000100"
    payload["metrics"]["net_pnl"].update(state=state, value=None, reason="gap")
    envelope = api.build_projection_envelope(**data)
    payload["source"].clear()
    data["source"].clear()
    payload["metrics"].clear()
    gross, net = api.projection_to_export_rows(envelope)
    assert gross["value"] == "-9007199254740993.00000100"
    assert net["metric_state"] == state and net["value"] is None and net["reason"] == "gap"
    assert gross["source_generation"] == net["source_generation"] == "epoch:7"
    assert gross["journal_watermark"] == net["journal_watermark"] == "journal:42"


@pytest.mark.parametrize("field", [
    "contract", "schema_version", "resource", "method", "method_version",
    "as_of_ms", "state", "source", "payload", "reason",
])
@pytest.mark.parametrize("conflict", [False, True])
def test_single_cut_export_rejects_repeated_envelope_fields(field, conflict):
    from collections.abc import Mapping

    api = _contract_module()
    envelope = api.build_projection_envelope(**_single_cut())

    class PairView(Mapping):
        """Lookup exposes the first value, but the input pairs are ambiguous."""

        def __getitem__(self, key):
            return envelope[key]

        def __iter__(self):
            return iter([*envelope, field])

        def __len__(self):
            return len(envelope) + 1

        def items(self):
            return [*envelope.items(), (field, "conflict" if conflict else envelope[field])]

    with pytest.raises(ValueError, match="envelope"):
        api.projection_to_export_rows(PairView())


@pytest.mark.parametrize("field", ["source", "payload"])
def test_snapshot_graph_detaches_values_before_next_pair(field):
    api = _contract_module()

    class MutatingEnvelope(dict):
        def items(self):
            for key, value in super().items():
                yield key, value
                if key == "source":
                    value["read_only"] = True
                if key == "payload":
                    value["reasons"].clear()
                    value["status"] = "COMPLETE"

    envelope = MutatingEnvelope(api.build_projection_envelope(**_single_cut()))
    if field == "source":
        envelope["source"]["read_only"] = False
        with pytest.raises(ValueError, match="read_only"):
            api.projection_to_export_rows(envelope)
    else:
        envelope["payload"].update(status="STALE", reasons=["expired"])
        rows = api.projection_to_export_rows(envelope)
        assert [(r["status"], r["reasons"]) for r in rows] == [("STALE", ["expired"])] * 2


@pytest.mark.parametrize("export", [False, True])
@pytest.mark.parametrize("alias", ["source", "metric", "report"])
def test_snapshot_graph_observes_each_mapping_once(alias, export):
    api = _contract_module()

    class Evidence(dict):
        reads = 0

        def items(self):
            self.reads += 1
            if self.reads > 1:
                self.update(override="second observation")
            return super().items()

    data = _single_cut()
    if export:
        data = api.build_projection_envelope(**data)
    payload = data["payload"]
    if alias == "source":
        shared = Evidence(data["source"])
        data["source"] = payload["source"] = shared
    elif alias == "metric":
        shared = Evidence(state="KNOWN", value="1.00")
        payload["metrics"] = {"first": shared, "second": shared}
    else:
        shared = Evidence(payload)
        data["source"]["context"] = data["payload"] = shared
    envelope = data if export else api.build_projection_envelope(**data)
    rows = api.projection_to_export_rows(envelope)
    assert len(rows) == 2 and shared.reads == 1
    if alias == "metric":
        assert [r["value"] for r in rows] == ["1.00", "1.00"]


@pytest.mark.parametrize("field", ["source", "payload"])
@pytest.mark.parametrize("link", ["self", "nested", "list"])
def test_snapshot_graph_rejects_envelope_back_reference_before_reread(field, link):
    api = _contract_module()
    valid = api.build_projection_envelope(**_single_cut())

    class CyclicEnvelope(dict):
        reads = 0

        def items(self):
            self.reads += 1
            if self.reads > 1:
                return valid[field].items()
            return super().items()

    envelope = CyclicEnvelope(valid)
    if link == "self":
        envelope[field] = envelope
    else:
        envelope[field] = {**valid[field], "context": [envelope] if link == "list" else envelope}
    with pytest.raises(ValueError, match="cyclic"):
        api.projection_to_export_rows(envelope)
    assert envelope.reads == 1


def test_single_cut_export_does_not_reread_validated_metadata():
    api = _contract_module()

    class ChangingEnvelope(dict):
        reads = 0

        def __getitem__(self, key):
            if key == "method":
                self.reads += 1
                if self.reads > 1:
                    return "changed"
            return super().__getitem__(key)

    envelope = ChangingEnvelope(api.build_projection_envelope(**_single_cut()))
    rows = api.projection_to_export_rows(envelope)
    assert [r["method"] for r in rows] == ["nt-v4-pnl", "nt-v4-pnl"]


@pytest.mark.parametrize("fault", [
    "bad_status", "missing_status", "inconsistent_complete", "other_contract",
    "missing_contract", "outer_blank", "missing_calculator_id", "missing_generation",
    "embedded_kind", "wrong_currency", "outer_journal", "outer_generation",
])
def test_single_cut_pf52_declared_provenance_cannot_be_downgraded(fault):
    data = _single_cut()
    payload = data["payload"]
    if fault == "bad_status":
        payload["status"] = "VERIFIED"
    elif fault == "missing_status":
        del payload["status"]
    elif fault == "inconsistent_complete":
        payload["reasons"].append("not tied out")
    elif fault == "other_contract":
        payload["contract"] = "V4-PF5.1"
    elif fault == "missing_contract":
        del payload["contract"]
    elif fault == "outer_blank":
        data["source"]["journal_watermark"] = payload["source"]["journal_watermark"] = " "
    elif fault == "missing_calculator_id":
        del payload["calculator"]["id"]
    elif fault == "missing_generation":
        del payload["source"]["source_generation"]
    elif fault == "embedded_kind":
        payload["source"]["kind"] = "signed_journal"
    elif fault == "wrong_currency":
        payload["reporting_currency"] = "EUR"
    elif fault == "outer_journal":
        data["journal_watermark"] = "other"
    else:
        data["source_generation"] = "other"
    with pytest.raises(ValueError):
        _contract_module().projection_to_export_rows(
            dict(data, contract="V4-PF7.1", schema_version="1.0.0")
        )


@pytest.mark.parametrize("bad", ["cycle", "key", "nan", "tuple"])
def test_single_cut_non_wire_evidence_fails_closed(bad):
    data = _single_cut()
    source = data["source"]
    source["lineage"] = {
        "cycle": source, "key": {0: "x"}, "nan": float("nan"), "tuple": ("live_trades",)
    }[bad]
    with pytest.raises(ValueError):
        _contract_module().build_projection_envelope(**data)


@pytest.mark.parametrize("scope", ["calculator", "metric", "payload", "extra"])
@pytest.mark.parametrize("export", [False, True])
def test_single_cut_rejects_contradictory_lineage_anywhere(scope, export):
    data = _single_cut()
    api = _contract_module()
    if export:
        data = api.build_projection_envelope(**data)
    payload = data["payload"]
    if scope == "calculator":
        payload["calculator"]["lineage"] = ["live_trades"]
    elif scope == "metric":
        payload["metrics"]["net_pnl"]["source"] = {"kind": "live_trades"}
    elif scope == "payload":
        payload["lineage"] = [{" LIVE_TRADES ": True}]
    else:
        payload["metadata"] = [{"authority": "Live_Trades"}]
    with pytest.raises(ValueError):
        if export:
            api.projection_to_export_rows(data)
        else:
            api.build_projection_envelope(**data)


@pytest.mark.parametrize("key", ["status", "reasons", "reporting_currency", "all"])
def test_single_cut_rejects_orphaned_report_metadata(key):
    data = _single_cut()
    payload = data["payload"]
    payload.update(reporting_currency="BTC", reasons=["not complete"])
    data["payload"] = {
        name: value for name, value in payload.items()
        if name in ("metrics", key) or (key == "all" and name not in ("calculator", "contract"))
    }
    with pytest.raises(ValueError):
        _contract_module().build_projection_envelope(**data)


@pytest.mark.parametrize("location", ["metric", "payload"])
@pytest.mark.parametrize("key,value", [
    ("source_generation", "other"),
    ("journal_watermark", "other"),
    ("method", "other"),
    ("method_version", "0.0.0"),
])
def test_single_cut_cannot_hide_second_provenance_in_export(location, key, value):
    data = _single_cut()
    api = _contract_module()
    envelope = api.build_projection_envelope(**data)
    target = envelope["payload"]
    if location == "metric":
        target = target["metrics"]["net_pnl"]
    target[key] = value
    with pytest.raises(ValueError):
        api.projection_to_export_rows(envelope)


@pytest.mark.parametrize("export", [False, True])
@pytest.mark.parametrize("embedded", [False, True])
@pytest.mark.parametrize("field,invalid", [
    ("as_of_ms", 1_699_999_999_999), ("as_of_ms", 1_700_000_000_000.0),
    ("as_of_ms", None), ("as_of_ms", True), ("as_of_ms", "1700000000000"),
    ("method", "other"), ("method_version", "other"),
])
def test_single_cut_source_cannot_contradict_observation(embedded, export, field, invalid):
    data = _single_cut()
    api = _contract_module()
    if export:
        data = api.build_projection_envelope(**data)
    target = data["payload"] if embedded else data
    target["source"][field] = invalid
    with pytest.raises(ValueError):
        if export:
            api.projection_to_export_rows(data)
        else:
            api.build_projection_envelope(**data)


def test_single_cut_preserves_consistent_explicit_source_time_and_method():
    data = _single_cut()
    api = _contract_module()
    for target in (data, data["payload"]):
        for key in ("as_of_ms", "method", "method_version"):
            target["source"][key] = data[key]
    rows = api.projection_to_export_rows(api.build_projection_envelope(**data))
    for row in rows:
        for key in ("as_of_ms", "method", "method_version"):
            assert row["source"][key] == row[key] == data[key]


@pytest.mark.parametrize("state", ["stale", "unknown", "error"])
@pytest.mark.parametrize("export", [False, True])
@pytest.mark.parametrize("field,value", [
    ("as_of_ms", 1), ("as_of_ms", True), ("as_of_ms", 1.0),
    ("method", "other"), ("method_version", "other"),
])
def test_single_cut_nonfresh_source_cannot_contradict_diagnostic(state, export, field, value):
    api = _contract_module()
    data = next(c["input"] for c in _fixture()["projection_cases"] if c["input"]["state"] == state)
    if export:
        data = api.build_projection_envelope(**data)
    data["source"][field] = value
    with pytest.raises(ValueError):
        if export:
            api.projection_to_export_rows(data)
        else:
            api.build_projection_envelope(**data)


@pytest.mark.parametrize("state", ["stale", "unknown", "error"])
@pytest.mark.parametrize("at", [None, 0, 123])
def test_single_cut_nonfresh_source_can_preserve_explicit_diagnostic(state, at):
    api = _contract_module()
    data = next(c["input"] for c in _fixture()["projection_cases"] if c["input"]["state"] == state)
    data["as_of_ms"] = at
    for key in ("as_of_ms", "method", "method_version"):
        data["source"][key] = data[key]
    row, = api.projection_to_export_rows(api.build_projection_envelope(**data))
    assert row["value"] is None and row["state"] == state
    assert row["as_of_ms"] == row["source"]["as_of_ms"] == at
    assert row["reason"] == data["reason"]


@pytest.mark.parametrize("status,reasons,metric_state", [
    ("COMPLETE", [], "KNOWN"),
    ("INCOMPLETE", ["pending tie-out"], "KNOWN"),
    ("STALE", ["stale observation"], "KNOWN"),
    ("INCOMPLETE", [], "UNKNOWN"),
    ("INCOMPLETE", ["missing attribution", "unvalued fee"], "UNKNOWN"),
    ("STALE", ["valuation is stale"], "STALE"),
])
def test_embedded_report_export_keeps_report_and_metric_states_distinct(
    status, reasons, metric_state,
):
    api = _contract_module()
    data = _single_cut()
    payload = data["payload"]
    payload.update(status=status, reasons=list(reasons))
    if metric_state != "KNOWN":
        payload["metrics"]["net_pnl"].update(state=metric_state, value=None, reason="metric gap")
    envelope = api.build_projection_envelope(**data)
    rows = api.projection_to_export_rows(envelope)
    gross, net = rows
    for row in rows:
        assert row["state"] == "fresh"
        assert row["status"] == status
        assert row["reasons"] == reasons
    assert gross["metric_state"] == "KNOWN" and gross["reason"] is None
    assert net["metric_state"] == metric_state
    if metric_state != "KNOWN":
        assert net["value"] is None and net["reason"] == "metric gap"
    gross["reasons"].append("modified after export")
    assert net["reasons"] == envelope["payload"]["reasons"] == reasons


def test_embedded_report_export_does_not_infer_status_for_plain_projection():
    api = _contract_module()
    data = _single_cut()
    data["payload"] = {"metrics": data["payload"]["metrics"]}
    rows = api.projection_to_export_rows(api.build_projection_envelope(**data))
    assert rows and all("status" not in row and "reasons" not in row for row in rows)


class _MisleadingText(str):
    def __ne__(self, other):
        return False


class _StaleAsFresh(_MisleadingText):
    def __eq__(self, other):
        return other == "fresh"

    def __hash__(self):
        return hash("fresh")


class _MisleadingTime(int):
    def __ne__(self, other):
        return False


@pytest.mark.parametrize("export", [False, True])
@pytest.mark.parametrize("field,value", [
    ("state", _StaleAsFresh("stale")),
    ("as_of_ms", _MisleadingTime(1_699_999_999_999)),
    ("reason", _MisleadingText("late observation")),
])
def test_exact_scalar_projection_requires_plain_wire_values(field, value, export):
    api = _contract_module()
    data = _single_cut()
    if field == "reason":
        data.update(state="stale", payload=None, reason=str(value))
    if export:
        data = api.build_projection_envelope(**data)
    data[field] = value
    with pytest.raises(ValueError):
        if export:
            api.projection_to_export_rows(data)
        else:
            api.build_projection_envelope(**data)


@pytest.mark.parametrize("field", ["contract", "schema_version"])
def test_exact_scalar_export_requires_plain_identity(field):
    api = _contract_module()
    envelope = api.build_projection_envelope(**_single_cut())
    envelope[field] = _MisleadingText("wrong")
    with pytest.raises(ValueError):
        api.projection_to_export_rows(envelope)


@pytest.mark.parametrize("family,field,value", [
    ("command", "outcome_type", _MisleadingText("VERIFIED")),
    ("command", "state", _MisleadingText("uncertain")),
    ("recovery", "verification_state", _MisleadingText("verified")),
    ("recovery", "outcome_type", _MisleadingText("UNCERTAIN")),
    *[(family, "as_of_ms", _MisleadingTime(1)) for family in ("command", "recovery")],
    *[(family, "reason", _MisleadingText("uncertain")) for family in ("command", "recovery")],
])
def test_exact_scalar_receipts_cannot_override_comparison(family, field, value):
    api = _contract_module()
    case = next(
        c for c in _fixture()[family + "_cases"] if not c["input"]["outcome_known"]
    )
    build = getattr(api, f"build_{family}_receipt")
    assert build(**case["input"]) == case["expected"]
    with pytest.raises(ValueError):
        build(**{**case["input"], field: value})


@pytest.mark.parametrize("export", [False, True])
@pytest.mark.parametrize("location", ["source", "payload", "status"])
def test_exact_scalar_nested_type_must_not_use_equality(location, export):
    class PretendsInteger(type):
        __hash__ = type.__hash__

        def __eq__(cls, other):
            return other is int

    class DisguisedText(str, metaclass=PretendsInteger):
        __hash__ = str.__hash__

        def __eq__(self, other):
            return other == "COMPLETE"

    api = _contract_module()
    data = _single_cut()
    if export:
        data = api.build_projection_envelope(**data)
    if location == "status":
        data["payload"]["status"] = DisguisedText("INVALID")
    else:
        data[location]["lineage"] = [DisguisedText("live_trades")]
    with pytest.raises(ValueError, match="JSON data"):
        if export:
            api.projection_to_export_rows(data)
        else:
            api.build_projection_envelope(**data)
