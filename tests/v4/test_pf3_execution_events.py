"""PF3.1 tests for the durable native execution-event journal seam."""

from __future__ import annotations

import ast
import json
import os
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


def test_strategy_bridge_uses_relocated_root(tmp_path, monkeypatch):
    root = tmp_path / "fleet-strategies"
    source = root / "strategies/shared/nui_bridge_actor.py"
    source.parent.mkdir(parents=True)
    source.write_text("relocated bridge", encoding="utf-8")
    monkeypatch.setenv("NTV4_FLEET_STRATEGY_REPO", str(root))
    assert _strategy_bridge_source() == "relocated bridge"


@pytest.mark.parametrize("location", ["", "relative", "missing"])
def test_strategy_bridge_invalid_explicit_root_never_falls_back(tmp_path, monkeypatch, location):
    fallback = tmp_path / "_v4_provenance/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py"
    fallback.parent.mkdir(parents=True)
    fallback.write_text("wrong bridge", encoding="utf-8")
    monkeypatch.setitem(globals(), "REPO", tmp_path)
    root = str(tmp_path / "missing") if location == "missing" else location
    monkeypatch.setenv("NTV4_FLEET_STRATEGY_REPO", root)
    with pytest.raises(ValueError, match="NTV4_FLEET_STRATEGY_REPO"):
        _strategy_bridge_source()


def test_strategy_bridge_cannot_redirect_to_a_different_checkout(tmp_path, monkeypatch):
    root = tmp_path / "fleet-strategies"
    local = tmp_path / "_v4_provenance/Nautilus_Strategies/strategies"
    source = local / "shared/nui_bridge_actor.py"
    source.parent.mkdir(parents=True)
    source.write_text("local bridge", encoding="utf-8")
    monkeypatch.setitem(globals(), "REPO", tmp_path)
    monkeypatch.delenv("NTV4_FLEET_STRATEGY_REPO", raising=False)
    assert _strategy_bridge_source() == "local bridge"

    root.mkdir()
    (root / "strategies").symlink_to(local, target_is_directory=True)
    monkeypatch.setenv("NTV4_FLEET_STRATEGY_REPO", str(root))
    with pytest.raises(ValueError, match="NTV4_FLEET_STRATEGY_REPO"):
        _strategy_bridge_source()


def _strategy_bridge_source() -> str:
    bridge = Path("strategies/shared/nui_bridge_actor.py")
    configured = os.environ.get("NTV4_FLEET_STRATEGY_REPO")
    if configured is not None:
        # CI relocates the pinned checkout before running governance tests.
        # A missing bridge there must not select a different checkout.
        root = Path(configured)
        source = root / bridge
        if not root.is_absolute() or not source.is_file() or source.resolve() != root.resolve() / bridge:
            raise ValueError("invalid NTV4_FLEET_STRATEGY_REPO bridge path")
        return source.read_text(encoding="utf-8")

    candidates = (
        REPO / "_v4_provenance/Nautilus_Strategies" / bridge,
        Path.home() / "Nautilus_Strategies" / bridge,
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

    _assert_foreign_journaling(source)


@pytest.mark.parametrize("handler", ["order", "position"])
@pytest.mark.parametrize("flag", ["False", "1"])
def test_strategy_bridge_rejects_non_external_foreign_write(handler, flag):
    source = _strategy_bridge_source()
    tree, write, _ = _foreign_path_for_mutation(source, handler)
    call = write.body[0].value
    keyword, = (kw for kw in call.keywords if kw.arg == "external")
    keyword.value = ast.Constant(False if flag == "False" else 1)
    with pytest.raises(AssertionError, match=f"foreign-tagged {handler}"):
        _assert_foreign_journaling(ast.unparse(tree))


@pytest.mark.parametrize("handler", ["order", "position"])
@pytest.mark.parametrize("fault", [
    "wrong_journal_id", "wrong_suppression_id", "disable_journal", "disable_suppression", "no_return",
])
def test_strategy_bridge_requires_matching_foreign_guards(handler, fault):
    tree, write, branch = _foreign_path_for_mutation(_strategy_bridge_source(), handler)
    if fault == "no_return":
        branch.body[-1] = ast.Pass()
    elif fault.startswith("disable"):
        stmt = write if fault == "disable_journal" else branch
        terms = stmt.test.values if isinstance(stmt.test, ast.BoolOp) else [stmt.test]
        stmt.test = ast.BoolOp(op=ast.And(), values=[ast.Constant(False), *terms])
    else:
        if fault == "wrong_journal_id":
            guard = write.test if handler == "order" else write.test.values[-1]
            guard.args[1] = ast.Constant(None)
        else:
            guard = branch.test if handler == "order" else branch.test.values[-1]
            guard.keywords[0].value = ast.Constant(None)
    with pytest.raises(AssertionError, match=f"foreign-tagged {handler}"):
        _assert_foreign_journaling(ast.unparse(tree))


def _foreign_path_for_mutation(source, handler):
    tree = ast.parse(source)
    method, = (n for n in ast.walk(tree)
               if isinstance(n, ast.FunctionDef) and n.name == f"_on_{handler}_event")
    branch, = (s for s in method.body if isinstance(s, ast.If)
               and "_skip_foreign_tagged_event(" in ast.unparse(s.test))
    return tree, method.body[method.body.index(branch) - 1], branch


def _assert_foreign_journaling(source: str) -> None:
    # Inspect the pinned actor without importing it. The earlier external
    # position echo is a different branch and cannot satisfy this check.
    actor, = (node for node in ast.parse(source).body
              if isinstance(node, ast.ClassDef) and node.name == "NUIBridgeActor")

    for kind in ("order", "position"):
        handler, = (node for node in actor.body
                    if isinstance(node, ast.FunctionDef) and node.name == f"_on_{kind}_event")
        message = f"foreign-tagged {kind} events must be journaled as external before suppression"
        prefix = "" if kind == "order" else "opening_order_id is not None and "
        client = "getattr(event, 'client_order_id', None)" if kind == "order" else "opening_order_id"
        foreign = f"{prefix}NUIBridgeActor._is_foreign_tagged_client_order(self, {client})"
        skip = (f"{prefix}NUIBridgeActor._skip_foreign_tagged_event("
                f"self, client_order_id={client}, source=type(event).__name__)")
        stops = [i for i, stmt in enumerate(handler.body)
                 if isinstance(stmt, ast.If) and "_skip_foreign_tagged_event(" in ast.unparse(stmt.test)]
        assert len(stops) == 1 and stops[0] > 0, message
        stop = stops[0]
        branch, suppression = handler.body[stop - 1:stop + 1]
        assert isinstance(branch, ast.If) and ast.unparse(branch.test) == foreign, message
        assert ast.unparse(suppression.test) == skip, message
        assert isinstance(suppression.body[-1], ast.Return) and suppression.body[-1].value is None, message
        write = branch.body[0]
        assert isinstance(write, ast.Expr) and isinstance(write.value, ast.Call), message
        call = write.value
        assert ast.unparse(call.func) == "NUIBridgeActor._persist_execution_event", message
        assert [ast.unparse(arg) for arg in call.args] == ["self", "event"], message
        assert any(
            kw.arg == "external" and isinstance(kw.value, ast.Constant) and kw.value.value is True
            for kw in call.keywords
        ), message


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
            self.connection.status = 2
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
                self.rowcount = 1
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
            row, self.row = self.row, None
            return row

    class FakeConnection:
        closed = False
        autocommit = False

        status = 0

        def get_transaction_status(self):
            return self.status

        def __init__(self):
            self.rows = []
            self.commits = 0
            self.rollbacks = 0

        def cursor(self):
            return FakeCursor(self)

        def commit(self):
            self.status = 0
            self.commits += 1

        def rollback(self):
            self.status = 0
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


@requires_execution_events
def test_trade_aliases_must_agree_without_rewriting_journal_identity() -> None:
    event = type("OrderFilled", (), {})()
    event.id = "journal-1"
    event.instrument_id = "ALPHAUSD.XEUR"
    event.ts_event = event.ts_init = 1
    event.venue_trade_id = "trade-1"
    event.venue_fill_id = "fill-1"
    order = SimpleNamespace(is_closed=True, leaves_qty="0")

    def record():
        return execution_events.from_native_event(event, strategy_id="S3", order=order)

    legacy = record()
    event.trade_id = "trade-1"
    _require(record().fingerprint == legacy.fingerprint, "alias changed the event")
    del event.venue_trade_id
    native = record()
    _require(native.payload["venue_fill_id"] == "fill-1", "fill ID overwritten")
    _require(native.fingerprint == legacy.fingerprint, "native trade ID lost")
    event.venue_trade_id = "trade-2"
    with pytest.raises(ValueError, match="trade_id"):
        record()
    del event.venue_trade_id
    event.trade_id = " "
    with pytest.raises(ValueError, match="trade_id"):
        record()


@requires_execution_events
@pytest.mark.parametrize(
    "fields, expected",
    [
        ({"reduce_only": True}, "MANAGED"),
        ({"is_reduce_only": True, "reduce_only": True}, "MANAGED"),
        ({"is_reduce_only": False, "reduce_only": True}, "UNVERIFIED"),
        ({"is_reduce_only": True, "reduce_only": False}, "UNVERIFIED"),
        ({"reduce_only": "false"}, "UNVERIFIED"),
        ({"is_reduce_only": 1}, "UNVERIFIED"),
        ({"is_reduce_only": None}, "UNVERIFIED"),
        ({"is_reduce_only": False, "tags": ["hard_floor"]}, "MANAGED"),
    ],
)
def test_native_reduce_only_requires_consistent_booleans(fields, expected) -> None:
    state = execution_events.protection_state_from_order(SimpleNamespace(**fields))
    _require(state == expected, "ambiguous protection classification")


@requires_execution_events
@pytest.mark.parametrize("claimed", ["MANAGED", "NONE"])
@pytest.mark.parametrize("evidence", [
    None,
    SimpleNamespace(is_reduce_only=False, reduce_only=True, tags=["safety"]),
    SimpleNamespace(is_reduce_only=True, reduce_only=False),
    SimpleNamespace(reduce_only="false", tags=["hard_floor"]),
])
def test_explicit_protection_cannot_mask_unverified_evidence(evidence, claimed):
    event = type("OrderSubmitted", (), {})()
    event.id = "journal-override"
    event.instrument_id = "ALPHAUSD.XEUR"
    event.ts_event = event.ts_init = 1

    def record(order):
        return execution_events.from_native_event(
            event, strategy_id="S3", order=order, protection_state=claimed,
        )

    matching = record(SimpleNamespace(is_reduce_only=claimed == "MANAGED"))
    _require(matching.protection_state == claimed, "matching flag lost")
    uncertain = record(evidence)
    _require(uncertain.protection_state == "UNVERIFIED", "override masked uncertainty")
    _require(matching.fingerprint != uncertain.fingerprint, "replay conflict concealed")


@requires_execution_events
def test_explicit_protection_disagreement_is_unverified():
    event = type("OrderSubmitted", (), {})()
    event.id = "journal-mismatch"
    event.instrument_id = "ALPHAUSD.XEUR"
    event.ts_event = event.ts_init = 1
    args = dict(strategy_id="S3", order=SimpleNamespace(is_reduce_only=False))
    changed = execution_events.from_native_event(event, protection_state="MANAGED", **args)
    _require(changed.protection_state == "UNVERIFIED", "conflicting claim accepted")
    with pytest.raises(ValueError, match="protection"):
        execution_events.from_native_event(event, protection_state="unknown", **args)


class _JournalConnection:
    """Model the bridge's cursor lock and transaction lifetime, not a DB."""

    closed = False

    def __init__(self, auto, rows=(), *, status=0, fail=None):
        self.autocommit = auto
        self.status = status
        self.rows = list(rows)
        self.fail = fail
        self.trace = []
        self.inside = False
        self.rowcount = 1
        self.lost_at = None
        self.broken_rollback = False
        self.commit_tag = "COMMIT"

    def cursor(self):
        return self

    def __enter__(self):
        self.inside = True
        return self

    def __exit__(self, *_):
        self.inside = False

    def get_transaction_status(self):
        assert self.inside
        return self.status

    def execute(self, sql, params=()):
        statement = " ".join(sql.split())
        if "pg_advisory_xact_lock" in sql:
            statement = "lock"
        elif "FROM events" in sql:
            statement = "lookup"
            if "LIMIT 1" in sql:
                self.rows = self.rows[:1]
        elif "INSERT INTO events" in sql:
            statement = "insert"
        self._step(statement)

    def _step(self, name):
        self.trace.append((name, self.inside))
        if self.fail == name or (self.broken_rollback and name.lower() == "rollback"):
            raise OSError(name)
        self.status = 0 if name.lower() in ("commit", "rollback") else 2
        self.statusmessage = self.commit_tag if name == "COMMIT" else name
        if self.lost_at == name:
            self.status = 3 if self.status == 0 else 0

    def close(self):
        assert self.inside
        self.closed = True

    def fetchone(self):
        if self.lost_at == "fetch":
            self.status = 0
        return self.rows.pop(0) if self.rows else None

    def commit(self):
        self._step("commit")

    def rollback(self):
        self._step("rollback")


def _journal_record():
    return execution_events.ExecutionEvent.from_mapping(_cases()[0]["record"])


@pytest.mark.parametrize("auto", [True, False])
@pytest.mark.parametrize("duplicate", [True, False])
@requires_execution_events
def test_journal_owns_transaction_within_one_locked_cursor(auto, duplicate):
    event = _journal_record()
    rows = [{"fingerprint": event.fingerprint}] if duplicate else []
    connection = _JournalConnection(auto, rows)
    outcome = execution_events.write_execution_event(connection, event)
    assert outcome == ("duplicate" if duplicate else "inserted")
    steps = ["BEGIN" if auto else "SET TRANSACTION"]
    steps[0] += " ISOLATION LEVEL READ COMMITTED"
    steps.extend(["lock", "lookup"])
    if not duplicate:
        steps.append("insert")
    steps.append("COMMIT" if auto else "commit")
    assert connection.trace == [(step, True) for step in steps]
    assert connection.autocommit is auto


@pytest.mark.parametrize("auto", [True, False])
@pytest.mark.parametrize("status", [1, 2, 3, 4, None, False, "0"])
@requires_execution_events
def test_journal_never_takes_over_an_existing_or_unknown_transaction(auto, status):
    connection = _JournalConnection(auto, status=status)
    with pytest.raises(execution_events.ExecutionEventUnavailable):
        execution_events.write_execution_event(connection, _journal_record())
    assert not connection.trace


@pytest.mark.parametrize("auto", [None, 1, 0, "false"])
@requires_execution_events
def test_journal_requires_explicit_transaction_mode(auto):
    connection = _JournalConnection(auto)
    with pytest.raises(execution_events.ExecutionEventUnavailable):
        execution_events.write_execution_event(connection, _journal_record())
    assert not connection.trace


@pytest.mark.parametrize("auto", [True, False])
@pytest.mark.parametrize("same", [True, False])
@requires_execution_events
def test_journal_extra_preexisting_rows_are_not_idempotent(auto, same):
    event = _journal_record()
    rows = [(1, event.fingerprint), (2, event.fingerprint if same else "wrong")]
    connection = _JournalConnection(auto, rows)
    with pytest.raises(execution_events.ExecutionEventConflict):
        execution_events.write_execution_event(connection, event)
    assert connection.trace[-1] == ("ROLLBACK" if auto else "rollback", True)
    assert all(name not in ("insert", "COMMIT", "commit") for name, _ in connection.trace)


@pytest.mark.parametrize("auto", [True, False])
@pytest.mark.parametrize("failure", ["lock", "lookup", "insert", "commit"])
@requires_execution_events
def test_journal_error_aborts_under_lock_without_retry(auto, failure):
    failed = "COMMIT" if auto and failure == "commit" else failure
    connection = _JournalConnection(auto, fail=failed)
    with pytest.raises(OSError, match=failed):
        execution_events.write_execution_event(connection, _journal_record())
    assert connection.trace[-1] == ("ROLLBACK" if auto else "rollback", True)
    assert all(inside for _, inside in connection.trace)
    assert connection.trace.count((failed, True)) == 1
    assert connection.autocommit is auto


@pytest.mark.parametrize("field", ["trade_id", "venue_trade_id", "venue_fill_id"])
@pytest.mark.parametrize("value", [True, False, 1, 0.5, [], {}, b"trade", " ", " trade", "id\n"])
@requires_execution_events
def test_trade_reference_is_not_stringified_from_unsupported_evidence(field, value):
    event = type("OrderFilled", (), {})()
    event.id, event.instrument_id = "journal-1", "ALPHAUSD.XEUR"
    event.ts_event = event.ts_init = 1
    setattr(event, field, value)
    order = SimpleNamespace(is_closed=True, leaves_qty="0")
    with pytest.raises(ValueError, match=field):
        execution_events.from_native_event(event, strategy_id="S3", order=order)


@pytest.mark.parametrize("auto", [True, False])
@pytest.mark.parametrize("count", [-1, 0, 2, True, None])
@requires_execution_events
def test_journal_requires_exactly_one_persisted_row(auto, count):
    connection = _JournalConnection(auto)
    connection.rowcount = count
    with pytest.raises(execution_events.ExecutionEventUnavailable):
        execution_events.write_execution_event(connection, _journal_record())
    assert connection.trace[-1] == ("ROLLBACK" if auto else "rollback", True)


@pytest.mark.parametrize("auto", [True, False])
@pytest.mark.parametrize("lost", ["begin", "lock", "lookup", "insert", "commit"])
@requires_execution_events
def test_journal_transaction_loss_never_acknowledged(auto, lost):
    event = _journal_record()
    rows = [(1, event.fingerprint)] if lost == "lookup" else []
    connection = _JournalConnection(auto, rows)
    if lost == "begin":
        lost = ("BEGIN" if auto else "SET TRANSACTION") + " ISOLATION LEVEL READ COMMITTED"
    if auto and lost == "commit":
        lost = "COMMIT"
    connection.lost_at = lost
    with pytest.raises(execution_events.ExecutionEventUnavailable):
        execution_events.write_execution_event(connection, event)
    assert connection.trace[-1][0].lower() == "rollback"
    assert connection.trace[-2] == (lost, True)


@requires_execution_events
def test_journal_aborted_commit_tag_is_not_success():
    connection = _JournalConnection(True)
    connection.commit_tag = "ROLLBACK"
    with pytest.raises(execution_events.ExecutionEventUnavailable):
        execution_events.write_execution_event(connection, _journal_record())


@pytest.mark.parametrize("auto", [True, False])
@pytest.mark.parametrize("broken", [True, False])
@requires_execution_events
def test_journal_discard_unconfirmed_rollback_under_lock(auto, broken):
    connection = _JournalConnection(auto, [(1, "conflict")])
    connection.broken_rollback = broken
    if not broken:
        connection.lost_at = "ROLLBACK" if auto else "rollback"
    with pytest.raises(execution_events.ExecutionEventConflict):
        execution_events.write_execution_event(connection, _journal_record())
    assert connection.closed


@pytest.mark.parametrize("auto", [True, False])
@pytest.mark.parametrize("duplicate", [True, False])
@requires_execution_events
def test_journal_requires_continuous_transaction_across_fetch(auto, duplicate):
    event = _journal_record()
    connection = _JournalConnection(auto, [(1, event.fingerprint)] if duplicate else [])
    connection.lost_at = "fetch"
    with pytest.raises(execution_events.ExecutionEventUnavailable):
        execution_events.write_execution_event(connection, event)
    assert [name for name, _ in connection.trace][2:] == [
        "lookup", "ROLLBACK" if auto else "rollback"
    ]


@pytest.mark.parametrize("identity", [
    False, 12, b"event-0001", ["event-0001"], SimpleNamespace(name="event-0001"),
    " event-0001", "event-0001 ", "event\x000001", "event\n0001",
    type("UUID4", (), {"__str__": lambda self: "event-0001"})(),
])
@requires_execution_events
def test_replay_envelope_exact_identity(identity):
    from dataclasses import replace

    with pytest.raises((TypeError, ValueError), match="native_event_id"):
        replace(_journal_record(), native_event_id=identity)
    with pytest.raises((TypeError, ValueError), match="native_event_id"):
        execution_events.ExecutionEvent.from_mapping(
            {**_cases()[0]["record"], "native_event_id": identity}
        )


@pytest.mark.parametrize("identity", [
    False, 12, " padded", "id\x00x", SimpleNamespace(name="x"),
    type("UUID4", (), {"__str__": lambda self: "event-0001"})(),
])
@requires_execution_events
def test_replay_envelope_native_identity_before_conversion(identity):
    event = type("OrderFilled", (), {})()
    event.id = identity
    event.ts_event = event.ts_init = 1
    order = SimpleNamespace(is_closed=True, leaves_qty="0")
    with pytest.raises((TypeError, ValueError), match="native_event_id"):
        execution_events.from_native_event(event, strategy_id="S3", order=order)


@pytest.mark.parametrize("key", [
    "schema_version", "native_event_id", "fingerprint", "account_id", "strategy_id",
    "aggregate_type", "attribution_state", "position_id", "ts_event_ns", "event_type",
])
@requires_execution_events
def test_replay_envelope_top_level_reservations(key):
    from dataclasses import replace

    record = _journal_record()
    with pytest.raises(ValueError, match="reserved"):
        replace(record, payload={key: "shadow"})
    nested = replace(record, payload={"details": {key: "opaque"}})
    assert nested.journal_payload()["details"][key] == "opaque"


@pytest.mark.parametrize("change", [
    {"schema_version": "nt-v4-execution-event/v2"}, {"schema_version": None},
    {"unrecognized": True}, {"fingerprint": "unverified"},
])
@requires_execution_events
def test_replay_envelope_rejects_unsupported_mapping(change):
    record = _journal_record()
    with pytest.raises(ValueError):
        execution_events.ExecutionEvent.from_mapping({**record.canonical_record(), **change})


@pytest.mark.parametrize("omitted", ["position_id", "account_id", "payload"])
@requires_execution_events
def test_replay_envelope_requires_explicit_nullable_fields(omitted):
    raw = dict(_cases()[0]["record"])
    del raw[omitted]
    with pytest.raises(ValueError):
        execution_events.ExecutionEvent.from_mapping(raw)


@requires_execution_events
def test_replay_envelope_preserves_v1_and_full_unversioned_fixtures():
    for case in _cases():
        original = execution_events.ExecutionEvent.from_mapping(case["record"])
        replay = execution_events.ExecutionEvent.from_mapping(original.canonical_record())
        assert original.canonical_record() == replay.canonical_record()
        assert original.journal_payload() == replay.journal_payload()


@pytest.mark.parametrize("level", ["record", "payload", "nested"])
@requires_execution_events
def test_replay_envelope_plain_mapping_keys(level):
    class Label(str):
        pass

    record = dict(_cases()[0]["record"])
    if level == "record":
        record[Label("native_event_id")] = record.pop("native_event_id")
    elif level == "payload":
        record["payload"] = {Label("detail"): 1}
    else:
        record["payload"] = {"detail": [{Label("other"): 1}]}
    with pytest.raises(TypeError, match="keys"):
        execution_events.ExecutionEvent.from_mapping(record)


@pytest.mark.parametrize("error,missing", [
    (ModuleNotFoundError, "nautilus_trader"),
    (ModuleNotFoundError, "synthetic_dependency"),
    (ImportError, "synthetic_dependency"),
], ids=["missing-root", "missing-transitive", "broken-import"])
def test_native_identity_requires_uuid_provider(monkeypatch, error, missing):
    import builtins

    assert execution_events is not None
    original = builtins.__import__
    failure = error("synthetic import failure", name=missing)

    def unavailable(name, *args, **kwargs):
        if name == "nautilus_trader.core.uuid":
            raise failure
        return original(name, *args, **kwargs)

    event = type("OrderFilled", (), {})()
    event.ts_event = event.ts_init = 1
    order = SimpleNamespace(is_closed=True, leaves_qty="0")
    with monkeypatch.context() as patch:
        patch.setattr(builtins, "__import__", unavailable)
        event.id = "event-1"
        plain = execution_events.from_native_event(event, strategy_id="S3", order=order)
        assert plain.native_event_id == "event-1"
        event.id = type("UUID4", (), {"__str__": lambda self: "event-1"})()
        with pytest.raises(ValueError, match="^unverifiable native_event_id$") as caught:
            execution_events.from_native_event(event, strategy_id="S3", order=order)
    assert caught.value.__cause__ is failure


@requires_execution_events
def test_replay_envelope_without_native_dependency(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "nautilus_trader.core.uuid", None)
    event = type("OrderFilled", (), {})()
    event.ts_event = event.ts_init = 1
    order = SimpleNamespace(is_closed=True, leaves_qty="0")
    event.id = "event-1"
    assert execution_events.from_native_event(
        event, strategy_id="S3", order=order,
    ).native_event_id == "event-1"
    event.id = type("UUID4", (), {"__str__": lambda self: "event-1"})()
    with pytest.raises(ValueError, match="native_event_id"):
        execution_events.from_native_event(event, strategy_id="S3", order=order)


@pytest.mark.parametrize("field", [
    "strategy_id", "account_id", "instrument_id", "client_order_id",
    "venue_order_id", "position_id", "position_side", "event_type",
    "aggregate_type", "protection_state", "attribution_state",
])
@pytest.mark.parametrize("defect", ["prefix", "control", "boolean", "blank", "empty", "subclass"])
def test_replay_exact_fields_no_text_coercion(field, defect):
    class Label(str):
        pass

    record = next(case["record"] for case in _cases() if case["record"][field])
    value = record[field]
    bad = {"prefix": " " + value, "control": value + "\x00", "boolean": True,
           "blank": " ", "empty": "", "subclass": Label(value)}[defect]
    for raw in (record, execution_events.ExecutionEvent.from_mapping(record).canonical_record()):
        with pytest.raises((ValueError, TypeError)):
            execution_events.ExecutionEvent.from_mapping({**raw, field: bad})


@pytest.mark.parametrize("field", [
    "event_type", "aggregate_type", "attribution_state", "protection_state",
    "ts_event_ns", "ts_init_ns",
])
def test_replay_exact_fields_no_case_or_integer_alias(field):
    class Stamp(int):
        pass

    record = _cases()[0]["record"]
    value = record[field]
    defects = (Stamp(value), -1, True) if type(value) is int else (value.lower(),)
    for raw in (record, execution_events.ExecutionEvent.from_mapping(record).canonical_record()):
        for bad in defects:
            with pytest.raises((TypeError, ValueError)):
                execution_events.ExecutionEvent.from_mapping({**raw, field: bad})
