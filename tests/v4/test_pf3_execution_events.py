"""PF3.1 tests for the durable native execution-event journal seam."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest


REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests/v4/fixtures/execution_event_cases.json"
SPEC = (
    REPO
    / "docs/superpowers/specs/2026-12-11-v4-pf3-execution-event-journal-contract.md"
)
CONTRACT_MARKER = "NT_V4_PF31_EXECUTION_EVENT_JOURNAL_CONTRACT_V1"

try:
    from nui.sdk import execution_events
except (ImportError, ModuleNotFoundError):
    execution_events = None


requires_execution_events = pytest.mark.skipif(
    execution_events is None,
    reason="PF3.1 execution-event seam is not implemented yet",
)

EXPECTED_CASE_IDS = {
    "owned_order_submitted",
    "owned_partial_fill",
    "owned_final_fill",
    "position_opened",
    "position_changed",
    "position_closed",
    "protected_order_denied",
    "external_manual_activity_unattributed",
    "missing_owner_stays_unknown",
}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _fixture() -> dict[str, Any]:
    payload = _strict_json_loads(FIXTURE.read_text(encoding="utf-8"))
    _require(isinstance(payload, dict), "fixture root must be an object")
    _require(
        set(payload) == {"schema_version", "task", "journal", "cases"},
        "fixture root has an unexpected schema",
    )
    _require(
        payload["schema_version"] == "nt-v4-execution-event-cases/v1",
        "fixture schema version drifted",
    )
    _require(payload["task"] == "V4-PF3.1", "fixture task drifted")
    _require(isinstance(payload["journal"], dict), "journal must be an object")
    cases = payload["cases"]
    _require(isinstance(cases, list), "cases must be an array")
    _require(all(isinstance(case, dict) for case in cases), "cases must be objects")
    record_fields = {
        "native_event_id",
        "event_type",
        "aggregate_type",
        "strategy_id",
        "attribution_state",
        "account_id",
        "instrument_id",
        "client_order_id",
        "venue_order_id",
        "position_id",
        "position_side",
        "protection_state",
        "ts_event_ns",
        "ts_init_ns",
        "reconciliation",
        "payload",
    }
    for case in cases:
        _require(
            set(case) == {"id", "record", "expected"},
            f"{case.get('id')} case shape drifted",
        )
        _require(
            set(case["record"]) == record_fields,
            f"{case.get('id')} record shape drifted",
        )
        _require(isinstance(case["expected"], dict), "expected must be an object")
    return payload


def _cases() -> list[dict[str, Any]]:
    return _fixture()["cases"]


def _contract() -> dict[str, Any]:
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {CONTRACT_MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {CONTRACT_MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    _require(len(matches) == 1, "PF3.1 contract JSON block is missing or duplicated")
    return _strict_json_loads(matches[0])


def _strict_json_loads(text: str) -> Any:
    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(text, object_pairs_hook=reject_duplicate_keys)


def test_pf31_fixture_exists_and_is_complete() -> None:
    payload = _fixture()
    ids = [case.get("id") for case in payload["cases"]]
    _require(len(ids) == len(set(ids)), "fixture case IDs must be unique")
    _require(set(ids) == EXPECTED_CASE_IDS, "fixture case IDs are incomplete")
    _require(
        payload["journal"]
        == {
            "category": "execution",
            "table": "events",
            "financial_journal_is_distinct": True,
            "identity_source": "native_event_id",
            "fingerprint_algorithm": "sha256-canonical-json-v1",
        },
        "journal binding drifted",
    )


def test_pf31_contract_binds_one_non_financial_execution_journal() -> None:
    _require(SPEC.is_file(), "missing PF3.1 execution-event contract")
    contract = _contract()
    _require(
        contract["schema_version"] == "nt-v4-execution-event-journal-contract/v1",
        "contract schema version drifted",
    )
    _require(
        contract["status"] == "implementation_candidate_non_live",
        "contract status drifted",
    )
    _require(contract["authority"]["journal_table"] == "events", "wrong journal table")
    _require(
        contract["authority"]["journal_category"] == "execution",
        "wrong journal category",
    )
    _require(
        contract["authority"]["financial_journal_is_distinct"] is True,
        "financial journal merged",
    )
    _require(
        contract["identity"]["native_event_id_field"] == "event.id",
        "native identity was replaced",
    )
    _require(
        contract["attribution"]["states"]
        == ["OWNED", "EXTERNAL_UNATTRIBUTED", "UNKNOWN"],
        "attribution vocabulary drifted",
    )
    _require(
        contract["payload"]
        == {
            "immutable_after_construction": True,
            "nested_containers_immutable": True,
            "unsupported_values": "rejected",
            "mapping_keys": "strings_only",
        },
        "payload immutability contract drifted",
    )
    _require(
        contract["provider_binding"]
        == {
            "import_order": ["sdk", "nui.sdk", "nautilus_ui.sdk"],
            "schema_version": "nt-v4-execution-event/v1",
            "journal_category": "execution",
            "marker_validation": True,
        },
        "provider binding contract drifted",
    )


def test_execution_event_module_exists() -> None:
    _require(
        execution_events is not None, "PF3.1 execution-event seam is not implemented"
    )


def test_machine_readable_loaders_reject_duplicate_json_keys() -> None:
    with pytest.raises(ValueError, match="duplicate JSON key"):
        _strict_json_loads('{"duplicate": 1, "duplicate": 2}')


@requires_execution_events
def test_execution_event_payload_is_immutable_and_typed() -> None:
    record = execution_events.ExecutionEvent.from_mapping(_cases()[0]["record"])
    with pytest.raises(TypeError):
        record.payload["side"] = "SELL"
    nested = execution_events.ExecutionEvent.from_mapping(
        {**_cases()[0]["record"], "payload": {"nested": {"values": [1]}}}
    )
    with pytest.raises(TypeError):
        nested.payload["nested"]["values"] += (2,)
    with pytest.raises(TypeError):
        execution_events.ExecutionEvent.from_mapping(
            {**_cases()[0]["record"], "payload": {"unsupported": object()}}
        )


@requires_execution_events
def test_partial_fill_is_an_order_event_type() -> None:
    _require(
        "ORDER_PARTIALLY_FILLED" in execution_events.ORDER_EVENT_TYPES,
        "partial fills must remain in the order-event vocabulary",
    )


@requires_execution_events
def test_order_filled_without_native_order_state_fails_closed() -> None:
    NativeOrderFilled = type("OrderFilled", (), {})
    event = NativeOrderFilled()
    with pytest.raises(ValueError, match="order state"):
        execution_events.event_type_for_native(event)


@requires_execution_events
def test_execution_event_rejects_cross_aggregate_event_type() -> None:
    with pytest.raises(ValueError, match="aggregate_type"):
        execution_events.ExecutionEvent.from_mapping(
            {**_cases()[0]["record"], "event_type": "POSITION_CLOSED"}
        )


def _strategy_bridge_source() -> str:
    candidates = (
        REPO
        / "_v4_provenance/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py",
        Path.home() / "Nautilus_Strategies/strategies/shared/nui_bridge_actor.py",
    )
    for path in candidates:
        if path.is_file():
            return path.read_text(encoding="utf-8")
    pytest.skip("PF3.1 strategy bridge checkout is unavailable")


def test_strategy_bridge_journals_foreign_events_before_projection_suppression() -> (
    None
):
    source = _strategy_bridge_source()
    _require(
        'for prefix in ("sdk", "nui.sdk", "nautilus_ui.sdk")' in source,
        "PF3.1 must prefer the canonical strategy SDK layout",
    )
    _require(
        "SCHEMA_VERSION" in source and "JOURNAL_CATEGORY" in source,
        "PF3.1 bridge must validate the canonical SDK marker",
    )

    order_block = source.split("def _on_order_event", 1)[1].split(
        "def _on_position_event", 1
    )[0]
    order_guard = order_block.index("_skip_foreign_tagged_event(")
    _require(
        order_block.rfind("_persist_execution_event(", 0, order_guard) > -1,
        "foreign-tagged order events must be journaled before suppression",
    )

    position_block = source.split("def _on_position_event", 1)[1]
    position_guard = position_block.index("_skip_foreign_tagged_event(")
    before_guard = position_block[:position_guard]
    _require(
        before_guard.rfind("_persist_execution_event(") > before_guard.rfind("return"),
        "foreign-tagged position events must be journaled before suppression",
    )


@requires_execution_events
def test_fixture_records_normalize_without_silent_attribution() -> None:
    for case in _cases():
        record = execution_events.ExecutionEvent.from_mapping(case["record"])
        expected = case["expected"]
        for field, value in expected.items():
            _require(
                getattr(record, field) == value,
                f"{case['id']} field {field} mismatch",
            )
        if record.attribution_state != execution_events.ATTRIBUTION_OWNED:
            _require(
                record.strategy_id is None,
                f"{case['id']} attributed an unowned event",
            )


@requires_execution_events
def test_native_event_identity_and_partial_fill_state_are_native() -> None:
    NativeOrderFilled = type("OrderFilled", (), {})

    def native_event(**fields):
        event = NativeOrderFilled()
        for key, value in fields.items():
            setattr(event, key, value)
        return event

    base = dict(
        id="native-event-1",
        strategy_id="NativeStrategy-000",
        instrument_id="BTCUSDT-PERP.BINANCE",
        client_order_id="S3-NT-ENTRY-001",
        account_id="BINANCE-FUTURES-S3",
        ts_event=10,
        ts_init=11,
    )
    partial = execution_events.from_native_event(
        native_event(**base),
        strategy_id="S3",
        order=SimpleNamespace(is_closed=False, leaves_qty="0.1", tags=[]),
    )
    filled = execution_events.from_native_event(
        native_event(**{**base, "id": "native-event-2"}),
        strategy_id="S3",
        order=SimpleNamespace(is_closed=True, leaves_qty="0", tags=[]),
    )
    _require(partial.native_event_id == "native-event-1", "native ID was replaced")
    _require(
        partial.event_type == "ORDER_PARTIALLY_FILLED", "partial fill was collapsed"
    )
    _require(filled.event_type == "ORDER_FILLED", "final fill was not terminal")
    _require(
        partial.fingerprint != filled.fingerprint, "distinct events share a fingerprint"
    )


@requires_execution_events
def test_external_event_is_recorded_without_strategy_ownership() -> None:
    NativeOrderFilled = type("OrderFilled", (), {})
    event = NativeOrderFilled()
    event.id = "external-event-1"
    event.strategy_id = SimpleNamespace(is_external=lambda: True)
    event.instrument_id = "ETHUSDT-PERP.BINANCE"
    event.client_order_id = "COID-MANUAL-1"
    event.ts_event = 20
    event.ts_init = 21
    record = execution_events.from_native_event(
        event,
        strategy_id="S3",
        order=SimpleNamespace(is_closed=True, leaves_qty="0", tags=[]),
        external=True,
        reconciliation=True,
    )
    _require(record.strategy_id is None, "external event received strategy ownership")
    _require(
        record.attribution_state == execution_events.ATTRIBUTION_EXTERNAL,
        "external event was not explicitly unattributed",
    )
    _require(record.reconciliation is True, "external reconciliation marker was lost")


@requires_execution_events
def test_same_native_id_is_idempotent_but_conflicting_payload_is_rejected() -> None:
    class FakeCursor:
        def __init__(self, connection):
            self.connection = connection
            self.row = None

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, sql, params=()):
            if "FROM events" in sql:
                category, native_event_id = params
                self.row = next(
                    (
                        (index, item["payload"]["fingerprint"])
                        for index, item in enumerate(self.connection.rows, start=1)
                        if item["category"] == category
                        and item["payload"]["native_event_id"] == native_event_id
                    ),
                    None,
                )
            elif "INSERT INTO events" in sql:
                category, event_type, strategy_id, instrument_id, payload = params
                self.connection.rows.append(
                    {
                        "category": category,
                        "event_type": event_type,
                        "strategy_id": strategy_id,
                        "instrument_id": instrument_id,
                        "payload": json.loads(payload),
                    }
                )

        def fetchone(self):
            return self.row

    class FakeConnection:
        closed = False

        def __init__(self):
            self.rows = []
            self.commits = 0
            self.rollbacks = 0

        def cursor(self):
            return FakeCursor(self)

        def commit(self):
            self.commits += 1

        def rollback(self):
            self.rollbacks += 1

    record = execution_events.ExecutionEvent.from_mapping(_cases()[0]["record"])
    connection = FakeConnection()
    _require(
        execution_events.write_execution_event(connection, record) == "inserted",
        "first event was not inserted",
    )
    _require(
        execution_events.write_execution_event(connection, record) == "duplicate",
        "replayed event was not idempotent",
    )
    conflicting = execution_events.ExecutionEvent.from_mapping(
        {**_cases()[0]["record"], "payload": {"order_type": "LIMIT", "side": "BUY"}}
    )
    with pytest.raises(execution_events.ExecutionEventConflict):
        execution_events.write_execution_event(connection, conflicting)
    _require(len(connection.rows) == 1, "conflict created a second journal row")


@requires_execution_events
def test_order_event_writer_is_distinct_from_financial_journal() -> None:
    source = (REPO / "nui/sdk/pg_trade_writer.py").read_text(encoding="utf-8")
    _require("write_execution_event" in source, "canonical writer seam is not exposed")
    _require("events" in source, "execution writer is not bound to events")
    _require(
        "accounting_journal_events" not in source,
        "execution writer reached into the financial journal",
    )
