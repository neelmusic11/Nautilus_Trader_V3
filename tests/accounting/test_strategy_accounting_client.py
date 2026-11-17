"""Phase-3 strategy-accounting SDK contracts."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import uuid

import pytest

from nui.sdk.client import NautilusUIClient


class _Result:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _Connection:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.calls: list[tuple[str, tuple]] = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, sql, params=()):
        self.calls.append((sql, tuple(params)))
        row = self.rows.pop(0) if self.rows else None
        return _Result(row)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class _MultiResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _BootstrapConnection(_Connection):
    def execute(self, sql, params=()):
        self.calls.append((sql, tuple(params)))
        rows = self.rows.pop(0) if self.rows else []
        return _MultiResult(rows)


def _exact_json(value) -> str:
    """Render psycopg-style JSON text without introducing binary floats."""
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        fields = (
            f"{json.dumps(str(key))}:{_exact_json(child)}"
            for key, child in value.items()
        )
        return "{" + ",".join(fields) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_exact_json(child) for child in value) + "]"
    return json.dumps(value, separators=(",", ":"))


def _jsonb_row(payload: dict) -> tuple[str]:
    return (_exact_json(payload),)


def _reservation_kwargs() -> dict:
    return {
        "pool": "binance_usdtm_futures",
        "request_id": "req-001",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "position_side": "LONG",
        "order_class": "ENTRY_INCREASE",
        "side": "BUY",
        "desired_quantity": Decimal("0.001234567890123456"),
        "expires_at": datetime(2026, 11, 9, 8, 5, tzinfo=timezone.utc),
        "authority_epoch_id": "00000000-0000-0000-0000-000000000001",
        "authority_allocation_version": 3,
        "authority_allocation_config_hash": "b" * 64,
        "authority_capital_adjustment_version": 2,
        "authority_capital_adjustment_hash": "c" * 64,
        "authority_frozen_allocated_budget": Decimal("100.000000000000000000"),
    }


def _eligible_decision(**overrides) -> dict:
    decision = {
        "eligible": True,
        "block_reason": None,
        "approved_order_quantity": Decimal("0.001234567890123456"),
        "approved_reservation_requirement": Decimal("4.234567890123456789"),
        "reservation_asset": "USDT",
        "native_side": "BUY",
        "capital_policy_hash": "a" * 64,
        "epoch_id": "00000000-0000-0000-0000-000000000001",
        "reservation_id": "00000000-0000-0000-0000-000000000002",
        "claim_id": "00000000-0000-0000-0000-000000000003",
        "state": "HELD",
        "authority_epoch_id": "00000000-0000-0000-0000-000000000001",
        "authority_allocation_version": 3,
        "authority_allocation_config_hash": "b" * 64,
        "authority_capital_adjustment_version": 2,
        "authority_capital_adjustment_hash": "c" * 64,
        "authority_frozen_allocated_budget": Decimal("100.000000000000000000"),
    }
    decision.update(overrides)
    return decision


def _bootstrap_row(**overrides) -> dict:
    row = {
        "claim_id": "claim-1",
        "reservation_id": "reservation-1",
        "pool_id": "00000000-0000-0000-0000-000000000010",
        "pool_key": "binance_usdtm_futures",
        "epoch_id": "epoch-1",
        "strategy_id": "S3",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "position_side": "LONG",
        "venue_position_id": None,
        "request_id": "req-1",
        "claim_lifecycle_state": "ACTIVE",
        "reservation_state": "SUBMITTED",
        "client_order_id": "client-1",
        "venue_order_id": "venue-1",
        "held_quantity": Decimal("3.250000000000000000"),
        "committed_quantity": Decimal("1.000000000000000000"),
        "lease_id": None,
        "lease_fencing_generation": None,
        "lease_state": None,
        "lease_expires_at": None,
    }
    row.update(overrides)
    return row


def _mutation_kwargs(**overrides) -> dict:
    kwargs = {
        "lease_id": "lease-1",
        "lease_generation": 2,
        "owner_instance_id": "runner-S3-1",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "mutation_plan": {
            "steps": [
                {"kind": "MARGIN_TYPE", "value": "ISOLATED"},
                {"kind": "LEVERAGE", "value": "3.000000000000000000"},
            ]
        },
        "step_index": 1,
    }
    kwargs.update(overrides)
    return kwargs


def _intent_kwargs() -> dict:
    return {
        "request_id": "req-001",
        "pool": "binance_usdtm_futures",
        "client_order_id": "O-001",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "side": "BUY",
        "position_side": "LONG",
        "desired_capital": Decimal("10.123456789012345678"),
        "desired_quantity": Decimal("0.001234567890123456"),
        "desired_notional": Decimal("12.345678901234567890"),
        "leverage": Decimal("3"),
        "margin_mode": "ISOLATED",
        "intent_config_hash": "config-sha256",
        "price_evidence": Decimal("10000.123456789012345678"),
        "price_evidence_source": "strategy_signal",
        "price_evidence_at": datetime(2026, 10, 28, tzinfo=timezone.utc),
        "trader_id": "TRADER-001",
        "order_type": "MARKET",
        "authority_epoch_id": "00000000-0000-0000-0000-000000000001",
        "authority_allocation_version": 3,
        "authority_allocation_config_hash": "b" * 64,
        "authority_capital_adjustment_version": 2,
        "authority_capital_adjustment_hash": "c" * 64,
        "authority_frozen_allocated_budget": Decimal("100.000000000000000000"),
    }


def test_entry_intent_off_mode_is_an_exact_noop(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "off")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "off")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("off mode touched PostgreSQL")),
    )

    assert client.record_strategy_entry_intent(**_intent_kwargs()) is False


def test_shadow_entry_intent_preserves_decimal_evidence_and_commits(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[(913,)])
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "shadow")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    assert client.record_strategy_entry_intent(**_intent_kwargs()) is True

    sql, params = connection.calls[0]
    assert "public.record_strategy_entry_intent" in sql
    assert params[0] == "binance_usdtm_futures"
    assert params[1] == "S3"
    assert params[2:4] == ("req-001", "O-001")
    assert params[8:12] == (
        Decimal("10.123456789012345678"),
        Decimal("0.001234567890123456"),
        Decimal("12.345678901234567890"),
        Decimal("3"),
    )
    assert params[-6:] == (
        "00000000-0000-0000-0000-000000000001",
        3,
        "b" * 64,
        2,
        "c" * 64,
        Decimal("100.000000000000000000"),
    )
    assert all(not isinstance(value, float) for value in params)
    assert connection.commits == 1
    assert connection.rollbacks == 0


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("desired_capital", Decimal("1.0000000000000000001")),
        ("desired_quantity", Decimal("0.0000000000000000001")),
        ("desired_notional", Decimal("1.0000000000000000001")),
        ("leverage", Decimal("1.0000000000000000001")),
        ("price_evidence", Decimal("1.0000000000000000001")),
        ("desired_capital", Decimal("100000000000000000000")),
    ),
)
def test_shadow_entry_intent_rejects_unrepresentable_numeric_evidence_on_retry(
    monkeypatch,
    field,
    value,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[(916,), (916,)])
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "shadow")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _intent_kwargs()
    kwargs[field] = value

    assert client.record_strategy_entry_intent(**kwargs) is False
    assert client.record_strategy_entry_intent(**kwargs) is False
    assert connection.calls == []
    assert connection.commits == 0


def test_shadow_entry_intent_normalizes_exact_trailing_zero_evidence(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[(917,)])
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "shadow")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _intent_kwargs()
    kwargs["desired_capital"] = Decimal("1.0000000000000000000")

    assert client.record_strategy_entry_intent(**kwargs) is True
    assert connection.calls[0][1][8] == Decimal("1")


@pytest.mark.parametrize("value", [Decimal("0E-20"), Decimal("-0E-40")])
def test_numeric_zero_with_any_finite_exponent_normalizes_safely(value):
    normalized = NautilusUIClient._normalize_decimal("value", value)

    assert normalized == Decimal("0")
    assert normalized.as_tuple().exponent >= -18
    assert normalized.is_signed() is False


@pytest.mark.parametrize(
    "value",
    [Decimal("0.0000000000000000001"), Decimal("100000000000000000000")],
)
def test_numeric_nonzero_still_rejects_unrepresentable_precision_or_width(value):
    with pytest.raises(ValueError, match=r"NUMERIC\(38,18\)"):
        NautilusUIClient._normalize_decimal("value", value)


def test_shadow_entry_intent_records_paired_unknown_leverage_evidence(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[(914,)])
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "shadow")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _intent_kwargs()
    kwargs["leverage"] = None
    kwargs["margin_mode"] = None

    assert client.record_strategy_entry_intent(**kwargs) is True
    assert connection.calls[0][1][11:13] == (None, None)
    assert connection.commits == 1


def test_shadow_entry_intent_rejects_half_known_leverage_without_blocking(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[(915,)])
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "shadow")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _intent_kwargs()
    kwargs["margin_mode"] = None

    assert client.record_strategy_entry_intent(**kwargs) is False
    assert connection.calls == []
    assert connection.commits == 0


def test_shadow_entry_intent_database_failure_is_nonblocking(monkeypatch, caplog):
    client = NautilusUIClient("S3", "S3")

    class _BrokenConnection(_Connection):
        def execute(self, sql, params=()):
            raise RuntimeError("database unavailable")

    connection = _BrokenConnection()
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "shadow")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    assert client.record_strategy_entry_intent(**_intent_kwargs()) is False
    assert connection.rollbacks == 1
    assert "shadow entry intent was not recorded" in caplog.text.lower()


def test_capital_snapshot_read_preserves_decimal_values(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    row = {
        "pool_key": "binance_usdtm_futures",
        "epoch_id": "epoch-001",
        "epoch_state": "RECONSTRUCTING",
        "pool_eligibility": "RECONSTRUCTING",
        "allocation_version": 1,
        "allocation_config_hash": "config-sha256",
        "activation_state": "SHADOW",
        "allocation_pct": None,
        "opening_allocation": Decimal("0E-18"),
        "approved_capital_transfers": Decimal("0E-18"),
        "frozen_allocated_budget": Decimal("0E-18"),
    }
    connection = _Connection(rows=[row])
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "shadow")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    snapshot = client.read_strategy_capital_snapshot(pool="binance_usdtm_futures")

    assert snapshot == row
    assert isinstance(snapshot["frozen_allocated_budget"], Decimal)
    assert "public.read_strategy_capital_snapshot" in connection.calls[0][0]
    assert connection.calls[0][1] == ("binance_usdtm_futures", "S3")
    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_capital_snapshot_empty_read_closes_transaction(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[None])
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "shadow")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    assert client.read_strategy_capital_snapshot(pool="binance_usdtm_futures") is None
    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_capital_snapshot_failure_rolls_back_before_nonblocking_none(monkeypatch):
    client = NautilusUIClient("S3", "S3")

    class _BrokenConnection(_Connection):
        def execute(self, sql, params=()):
            raise RuntimeError("transaction aborted")

    connection = _BrokenConnection()
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "shadow")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    assert client.read_strategy_capital_snapshot(pool="binance_usdtm_futures") is None
    assert connection.rollbacks == 1


def test_capital_snapshot_off_mode_does_not_read_postgres(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "off")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "off")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("off mode touched PostgreSQL")),
    )

    assert client.read_strategy_capital_snapshot(pool="binance_usdtm_futures") is None


def test_capital_snapshot_exposes_full_revision016_fields_for_reservation_enforce(
    monkeypatch,
):
    client = NautilusUIClient("S3", "S3")
    row = {
        "pool_key": "binance_usdtm_futures",
        "epoch_id": "epoch-001",
        "epoch_state": "ACTIVE",
        "pool_eligibility": "ELIGIBLE",
        "allocation_version": 2,
        "allocation_config_hash": "config-sha256",
        "activation_state": "ACTIVE",
        "allocation_pct": None,
        "opening_allocation": Decimal("100.000000000000000000"),
        "approved_capital_transfers": Decimal("5.000000000000000000"),
        "frozen_allocated_budget": Decimal("105.000000000000000000"),
        "allocation_basis": "FIXED_AMOUNT",
        "capital_adjustment_version": 3,
        "capital_adjustment_hash": "adjustment-sha256",
        "realized_wallet": Decimal("-0.500000000000000000"),
        "held_quantity": Decimal("4.250000000000000000"),
        "committed_quantity": Decimal("1.000000000000000000"),
        "physical_headroom": Decimal("90.000000000000000000"),
        "max_deployable": Decimal("89.250000000000000000"),
        "source_fresh_at": datetime(2026, 11, 9, 8, 0, tzinfo=timezone.utc),
        "block_reason": None,
    }
    connection = _Connection(rows=[row])
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "off")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    snapshot = client.read_strategy_capital_snapshot(pool="binance_usdtm_futures")

    assert snapshot == row
    for key in (
        "opening_allocation",
        "approved_capital_transfers",
        "frozen_allocated_budget",
        "realized_wallet",
        "held_quantity",
        "committed_quantity",
        "physical_headroom",
        "max_deployable",
    ):
        assert isinstance(snapshot[key], Decimal)
    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_capital_snapshot_rejects_float_capital_fields_and_closes_read(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(
        rows=[
            {
                "pool_key": "binance_usdtm_futures",
                "opening_allocation": 100.0,
            }
        ]
    )
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "off")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    assert client.read_strategy_capital_snapshot(pool="binance_usdtm_futures") is None
    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_capital_reservation_mode_reads_canonical_immutable_settings(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    monkeypatch.setattr(
        "nui.sdk.settings.get_settings",
        lambda: type("Settings", (), {"capital_reservation_mode": "enforce"})(),
    )

    assert client._capital_reservation_mode() == "enforce"


def test_capital_enforce_keeps_entry_intent_durable_when_phase3_display_is_off(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[(918,)])
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "off")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    assert client.record_strategy_entry_intent(**_intent_kwargs()) is True
    assert "public.record_strategy_entry_intent" in connection.calls[0][0]
    assert connection.commits == 1
    assert connection.rollbacks == 0


def test_prepare_reservation_off_returns_before_identity_or_decimal_access(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    desired_quantity = Decimal("1.230000000000000000")

    class _ExplodesOnString:
        def __str__(self):
            raise AssertionError("off mode accessed reservation identity")

    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "off")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("off mode touched PostgreSQL")),
    )
    kwargs = _reservation_kwargs()
    kwargs.update(
        pool=_ExplodesOnString(),
        request_id=_ExplodesOnString(),
        side=_ExplodesOnString(),
        desired_quantity=desired_quantity,
        expires_at=_ExplodesOnString(),
    )

    prepared = client.prepare_strategy_capital_reservation(**kwargs)

    assert prepared.mode == "off"
    assert prepared.submitted_quantity is desired_quantity
    assert prepared.observation is None
    assert prepared.authorization is None
    assert prepared.approved_reservation_requirement is None
    assert prepared.reservation_id is None
    assert prepared.claim_id is None
    assert prepared.native_side is None


def test_prepare_reservation_observe_evaluates_once_and_returns_original_quantity(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(_eligible_decision())])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "observe")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _reservation_kwargs()
    desired_quantity = kwargs["desired_quantity"]

    prepared = client.prepare_strategy_capital_reservation(**kwargs)

    assert prepared.mode == "observe"
    assert prepared.submitted_quantity is desired_quantity
    assert prepared.authorization is None
    assert prepared.approved_reservation_requirement is None
    assert prepared.reservation_id is None
    assert prepared.claim_id is None
    assert prepared.observation is not None
    assert prepared.observation["eligible"] is True
    assert prepared.observation["native_side"] == "BUY"
    assert prepared.native_side == "BUY"
    assert prepared.observation["approved_order_quantity"] == desired_quantity
    assert isinstance(prepared.observation["approved_order_quantity"], Decimal)
    assert prepared.observation["approved_reservation_requirement"] == Decimal(
        "4.234567890123456789"
    )
    assert all(not isinstance(value, float) for value in prepared.observation.values())
    assert len(connection.calls) == 1
    sql, params = connection.calls[0]
    assert "public.evaluate_strategy_capital_reservation" in sql
    assert "::text" in sql
    assert params == (
        "binance_usdtm_futures",
        "S3",
        "req-001",
        "BTCUSDT-PERP.BINANCE",
        "LONG",
        "ENTRY_INCREASE",
        "BUY",
    )
    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_prepare_reservation_observe_preserves_ineligible_diagnostic_without_authorizing(
    monkeypatch,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(
        rows=[
            _jsonb_row(
                _eligible_decision(
                    eligible=False,
                    block_reason="fixed capital headroom unproven",
                    reservation_id=None,
                    claim_id=None,
                    state=None,
                )
            )
        ]
    )
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "observe")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _reservation_kwargs()

    prepared = client.prepare_strategy_capital_reservation(**kwargs)

    assert prepared.submitted_quantity is kwargs["desired_quantity"]
    assert prepared.observation["eligible"] is False
    assert prepared.observation["block_reason"] == "fixed capital headroom unproven"
    assert prepared.observation["native_side"] == "BUY"
    assert prepared.native_side == "BUY"
    assert prepared.authorization is None
    assert connection.commits == 0
    assert connection.rollbacks == 1


@pytest.mark.parametrize(
    ("block_reason", "epoch_id"),
    [
        ("active epoch missing", None),
        (
            "immutable ENTRY_INTENT identity is missing or contradictory",
            "00000000-0000-0000-0000-000000000001",
        ),
    ],
)
def test_prepare_reservation_observe_preserves_early_ineligible_null_authority_fields(
    monkeypatch,
    block_reason,
    epoch_id,
):
    client = NautilusUIClient("S3", "S3")
    decision = _eligible_decision(
        eligible=False,
        block_reason=block_reason,
        approved_order_quantity=None,
        approved_reservation_requirement=None,
        capital_policy_hash=None,
        epoch_id=epoch_id,
        native_side=None,
        reservation_id=None,
        claim_id=None,
        state=None,
    )
    connection = _Connection(rows=[_jsonb_row(decision)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "observe")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    prepared = client.prepare_strategy_capital_reservation(**_reservation_kwargs())

    assert prepared.observation is not None
    assert prepared.observation["eligible"] is False
    assert prepared.observation["block_reason"] == block_reason
    assert prepared.observation["approved_order_quantity"] is None
    assert prepared.observation["approved_reservation_requirement"] is None
    assert prepared.observation["capital_policy_hash"] is None
    assert prepared.observation["epoch_id"] == epoch_id
    assert prepared.observation["native_side"] is None
    assert prepared.native_side is None
    assert connection.commits == 0
    assert connection.rollbacks == 1


@pytest.mark.parametrize(
    "decision",
    [
        {
            key: value
            for key, value in _eligible_decision().items()
            if key != "approved_reservation_requirement"
        },
        {key: value for key, value in _eligible_decision().items() if key != "native_side"},
        _eligible_decision(native_side=None),
        _eligible_decision(native_side="SELL"),
        _eligible_decision(native_side=" BUY"),
        _eligible_decision(
            eligible=False,
            block_reason="active epoch missing",
            native_side=None,
            reservation_id=None,
            claim_id=None,
            state=None,
        ),
        _eligible_decision(
            eligible=False,
            block_reason="immutable ENTRY_INTENT identity is missing or contradictory",
            native_side=None,
            epoch_id=None,
            reservation_id=None,
            claim_id=None,
            state=None,
        ),
        _eligible_decision(
            eligible=False,
            block_reason="immutable ENTRY_INTENT identity is missing or contradictory",
            native_side=None,
            reservation_id=None,
            claim_id=None,
            state=None,
        ),
        _eligible_decision(block_reason="unexpected denial"),
        _eligible_decision(approved_order_quantity=None),
        _eligible_decision(capital_policy_hash=None),
        _eligible_decision(epoch_id=None),
        _eligible_decision(capital_policy_hash=" " + ("a" * 64)),
        _eligible_decision(epoch_id=" 00000000-0000-0000-0000-000000000001"),
        _eligible_decision(
            eligible=False,
            block_reason=None,
            approved_order_quantity=None,
            approved_reservation_requirement=None,
            capital_policy_hash=None,
            epoch_id=None,
        ),
        _eligible_decision(
            eligible=False,
            block_reason="immutable intent is missing",
            approved_order_quantity="0.001234567890123456",
            approved_reservation_requirement=None,
            capital_policy_hash=None,
            epoch_id="00000000-0000-0000-0000-000000000001",
        ),
        _eligible_decision(
            eligible=False,
            block_reason="fixed capital headroom unproven",
            native_side="SELL",
            reservation_id=None,
            claim_id=None,
            state=None,
        ),
        _eligible_decision(
            eligible=False,
            block_reason="fixed capital headroom unproven",
            native_side="BUY ",
            reservation_id=None,
            claim_id=None,
            state=None,
        ),
    ],
)
def test_prepare_reservation_observe_malformed_comparison_shape_fails_diagnostic_safely(
    monkeypatch,
    caplog,
    decision,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(decision)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "observe")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _reservation_kwargs()

    prepared = client.prepare_strategy_capital_reservation(**kwargs)

    assert prepared.submitted_quantity is kwargs["desired_quantity"]
    assert prepared.observation is None
    assert prepared.authorization is None
    assert connection.commits == 0
    assert connection.rollbacks == 1
    assert "observe reservation evaluation unavailable" in caplog.text.lower()


def test_prepare_reservation_observe_database_failure_is_fail_open_and_rolls_back(
    monkeypatch,
    caplog,
):
    client = NautilusUIClient("S3", "S3")

    class _BrokenConnection(_Connection):
        def execute(self, sql, params=()):
            self.calls.append((sql, tuple(params)))
            raise RuntimeError("database unavailable")

    connection = _BrokenConnection()
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "observe")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _reservation_kwargs()

    prepared = client.prepare_strategy_capital_reservation(**kwargs)

    assert prepared.submitted_quantity is kwargs["desired_quantity"]
    assert prepared.observation is None
    assert prepared.authorization is None
    assert connection.commits == 0
    assert connection.rollbacks == 1
    assert "observe reservation evaluation unavailable" in caplog.text.lower()


def test_prepare_reservation_observe_rejects_cross_quantity_eligible_decision(
    monkeypatch,
    caplog,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(
        rows=[
            _jsonb_row(
                _eligible_decision(approved_order_quantity=Decimal("0.002000000000000000"))
            )
        ]
    )
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "observe")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _reservation_kwargs()

    prepared = client.prepare_strategy_capital_reservation(**kwargs)

    assert prepared.submitted_quantity is kwargs["desired_quantity"]
    assert prepared.observation is None
    assert connection.commits == 0
    assert connection.rollbacks == 1
    assert "observe reservation evaluation unavailable" in caplog.text.lower()


def test_prepare_reservation_enforce_returns_only_exact_durable_authorization(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(_eligible_decision())])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _reservation_kwargs()

    prepared = client.prepare_strategy_capital_reservation(**kwargs)

    assert prepared.mode == "enforce"
    assert prepared.submitted_quantity == kwargs["desired_quantity"]
    assert isinstance(prepared.submitted_quantity, Decimal)
    assert prepared.approved_reservation_requirement == Decimal("4.234567890123456789")
    assert prepared.reservation_id == "00000000-0000-0000-0000-000000000002"
    assert prepared.claim_id == "00000000-0000-0000-0000-000000000003"
    assert prepared.native_side == "BUY"
    assert prepared.observation is None
    assert prepared.authorization is not None
    assert prepared.authorization["state"] == "HELD"
    assert prepared.authorization["native_side"] == "BUY"
    sql, params = connection.calls[0]
    assert "public.reserve_strategy_capital" in sql
    assert params == (
        "binance_usdtm_futures",
        "S3",
        "req-001",
        "BTCUSDT-PERP.BINANCE",
        "LONG",
        "ENTRY_INCREASE",
        "BUY",
        kwargs["expires_at"],
    )
    assert connection.commits == 1
    assert connection.rollbacks == 0


def test_prepare_reservation_enforce_accepts_exact_held_replay_contract(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    replay = _eligible_decision(replayed=True)
    replay.pop("reservation_asset")
    connection = _Connection(rows=[_jsonb_row(replay)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    prepared = client.prepare_strategy_capital_reservation(**_reservation_kwargs())

    assert prepared.authorization["replayed"] is True
    assert prepared.authorization["state"] == "HELD"
    assert prepared.authorization["native_side"] == "BUY"
    assert prepared.native_side == "BUY"
    assert prepared.approved_reservation_requirement == Decimal("4.234567890123456789")
    assert connection.commits == 1
    assert connection.rollbacks == 0


@pytest.mark.parametrize(
    "decision",
    [
        _eligible_decision(eligible=False, block_reason="insufficient headroom"),
        _eligible_decision(approved_order_quantity=Decimal("0.002")),
        _eligible_decision(reservation_id=None),
        _eligible_decision(claim_id=None),
        _eligible_decision(approved_reservation_requirement=None),
        _eligible_decision(state="SUBMITTING"),
        _eligible_decision(reservation_id=" reservation-1"),
        _eligible_decision(claim_id="claim-1 "),
        _eligible_decision(epoch_id=" epoch-1"),
        _eligible_decision(epoch_id="00000000-0000-0000-0000-000000000099"),
        _eligible_decision(capital_policy_hash=("a" * 64) + " "),
        {key: value for key, value in _eligible_decision().items() if key != "native_side"},
        _eligible_decision(native_side=None),
        _eligible_decision(native_side="SELL"),
        _eligible_decision(native_side="BUY "),
        _eligible_decision(authority_allocation_version=4),
        _eligible_decision(
            authority_epoch_id="00000000-0000-0000-0000-000000000099",
        ),
        {
            key: value
            for key, value in _eligible_decision().items()
            if key != "authority_frozen_allocated_budget"
        },
        _eligible_decision(
            authority_capital_adjustment_version=0,
            authority_capital_adjustment_hash="c" * 64,
        ),
    ],
)
def test_prepare_reservation_enforce_rejects_denied_partial_or_malformed_decisions(
    monkeypatch,
    decision,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(decision)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError):
        client.prepare_strategy_capital_reservation(**_reservation_kwargs())

    assert connection.commits == 0
    assert connection.rollbacks == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"authority_frozen_allocated_budget": 100.0},
        {
            "authority_capital_adjustment_version": 0,
            "authority_capital_adjustment_hash": "c" * 64,
        },
        {"authority_capital_adjustment_hash": None},
    ],
)
def test_prepare_reservation_enforce_rejects_invalid_sizing_authority_before_database(
    monkeypatch,
    overrides,
):
    client = NautilusUIClient("S3", "S3")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(
            AssertionError("invalid sizing authority touched PostgreSQL")
        ),
    )
    kwargs = _reservation_kwargs()
    kwargs.update(overrides)

    with pytest.raises(RuntimeError, match="authority"):
        client.prepare_strategy_capital_reservation(**kwargs)


@pytest.mark.parametrize("mode", ["observe", "enforce"])
def test_prepare_reservation_normalizes_requested_native_side_before_comparison(
    monkeypatch,
    mode,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(_eligible_decision())])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: mode)
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = _reservation_kwargs()
    kwargs["side"] = " buy "

    prepared = client.prepare_strategy_capital_reservation(**kwargs)

    assert prepared.native_side == "BUY"
    assert connection.calls[0][1][6] == "BUY"


@pytest.mark.parametrize("mode", ["observe", "enforce"])
def test_prepare_reservation_rejects_invalid_requested_native_side_before_database(
    monkeypatch,
    mode,
):
    client = NautilusUIClient("S3", "S3")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: mode)
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("invalid side touched PostgreSQL")),
    )
    kwargs = _reservation_kwargs()
    kwargs["side"] = "CLOSE"

    if mode == "observe":
        prepared = client.prepare_strategy_capital_reservation(**kwargs)
        assert prepared.submitted_quantity is kwargs["desired_quantity"]
        assert prepared.observation is None
        assert prepared.native_side is None
    else:
        with pytest.raises(RuntimeError, match="native side"):
            client.prepare_strategy_capital_reservation(**kwargs)


def test_prepare_reservation_enforce_rejects_float_before_database_access(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("invalid Decimal touched PostgreSQL")),
    )
    kwargs = _reservation_kwargs()
    kwargs["desired_quantity"] = 0.001  # type: ignore[assignment]

    with pytest.raises(TypeError, match="desired_quantity must be Decimal"):
        client.prepare_strategy_capital_reservation(**kwargs)


def test_prepare_reservation_enforce_rejects_unrepresentable_replay_and_rolls_back(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    decision = _eligible_decision(
        approved_order_quantity=Decimal("0.0012345678901234567"),
    )
    connection = _Connection(rows=[_jsonb_row(decision)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError):
        client.prepare_strategy_capital_reservation(**_reservation_kwargs())

    assert connection.commits == 0
    assert connection.rollbacks == 1


@pytest.mark.parametrize("mode", ["off", "observe"])
def test_mutating_lifecycle_methods_are_exact_noops_outside_enforce(monkeypatch, mode):
    client = NautilusUIClient("S3", "S3")

    class _ExplodesOnString:
        def __str__(self):
            raise AssertionError(f"{mode} mode accessed lifecycle identity")

    identity = _ExplodesOnString()
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: mode)
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError(f"{mode} mode touched PostgreSQL")),
    )

    assert client.mark_strategy_reservation_submitting(identity, identity) is None
    assert client.mark_strategy_reservation_submitted(identity, identity, identity) is None
    assert client.begin_strategy_instrument_claim_release(identity) is None
    assert client.authorize_symbol_risk_configuration(
        reservation_id=identity,
        pool=identity,
        instrument_id=identity,
        owner_instance_id=identity,
        expires_at=identity,
    ) is None


@pytest.mark.parametrize(
    ("method_name", "args", "expected_function", "payload"),
    [
        (
            "activate_strategy_instrument_claim",
            ("reservation-1", "client-1"),
            "activate_strategy_instrument_claim",
            {
                "reservation_id": "reservation-1",
                "state": "SUBMITTING",
                "claim_id": "claim-1",
                "claim_state": "ACTIVE",
                "replayed": False,
            },
        ),
        (
            "mark_strategy_reservation_submitting",
            ("reservation-1", "client-1"),
            "mark_strategy_reservation_submitting",
            {
                "reservation_id": "reservation-1",
                "state": "SUBMITTING",
                "claim_id": "claim-1",
                "claim_state": "ACTIVE",
                "replayed": False,
            },
        ),
        (
            "mark_strategy_reservation_submitted",
            ("reservation-1", "client-1", "venue-1"),
            "mark_strategy_reservation_submitted",
            {"reservation_id": "reservation-1", "state": "SUBMITTED", "replayed": False},
        ),
        (
            "consume_strategy_reservation",
            (
                "reservation-1",
                "venue-1",
                "fill-1",
                Decimal("1.000000000000000000"),
                datetime(2026, 11, 9, 8, 6, tzinfo=timezone.utc),
            ),
            "consume_strategy_reservation",
            {
                "reservation_id": "reservation-1",
                "state": "PARTIALLY_FILLED",
                "held_quantity": Decimal("3.250000000000000000"),
                "committed_quantity": 1,
                "replayed": False,
            },
        ),
        (
            "amend_strategy_reservation",
            (
                "reservation-1",
                Decimal("3.250000000000000000"),
                Decimal("2.500000000000000000"),
                datetime(2026, 11, 9, 8, 7, tzinfo=timezone.utc),
            ),
            "amend_strategy_reservation",
            {
                "reservation_id": "reservation-1",
                "state": "PARTIALLY_FILLED",
                "held_quantity": Decimal("2.500000000000000000"),
                "committed_quantity": 1,
            },
        ),
        (
            "begin_strategy_instrument_claim_release",
            ("reservation-1",),
            "begin_strategy_instrument_claim_release",
            {"claim_id": "claim-1", "claim_state": "RELEASING", "replayed": False},
        ),
    ],
)
def test_mutating_lifecycle_methods_commit_exact_jsonb_result_once(
    monkeypatch,
    method_name,
    args,
    expected_function,
    payload,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(payload)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    result = getattr(client, method_name)(*args)

    assert result.get("reservation_id") == "reservation-1" or result.get("claim_id") == "claim-1"
    assert f"public.{expected_function}" in connection.calls[0][0]
    assert connection.commits == 1
    assert connection.rollbacks == 0
    for key in ("held_quantity", "committed_quantity"):
        if key in result:
            assert isinstance(result[key], Decimal)


@pytest.mark.parametrize(
    ("method_name", "args", "payload"),
    [
        (
            "activate_strategy_instrument_claim",
            ("reservation-1", "client-1"),
            {
                "reservation_id": "reservation-other",
                "state": "SUBMITTING",
                "claim_id": "claim-1",
                "claim_state": "ACTIVE",
                "replayed": False,
            },
        ),
        (
            "mark_strategy_reservation_submitting",
            ("reservation-1", "client-1"),
            {
                "reservation_id": "reservation-other",
                "state": "SUBMITTING",
                "claim_id": "claim-1",
                "claim_state": "ACTIVE",
                "replayed": False,
            },
        ),
        (
            "mark_strategy_reservation_submitted",
            ("reservation-1", "client-1", "venue-1"),
            {
                "reservation_id": "reservation-other",
                "state": "SUBMITTED",
                "replayed": False,
            },
        ),
        (
            "consume_strategy_reservation",
            (
                "reservation-1",
                "venue-1",
                "fill-1",
                Decimal("1.000000000000000000"),
                datetime(2026, 11, 9, 8, 6, tzinfo=timezone.utc),
            ),
            {
                "reservation_id": "reservation-other",
                "state": "PARTIALLY_FILLED",
                "held_quantity": Decimal("3.250000000000000000"),
                "committed_quantity": Decimal("1.000000000000000000"),
                "replayed": False,
            },
        ),
        (
            "amend_strategy_reservation",
            (
                "reservation-1",
                Decimal("3.250000000000000000"),
                Decimal("2.500000000000000000"),
                datetime(2026, 11, 9, 8, 7, tzinfo=timezone.utc),
            ),
            {
                "reservation_id": "reservation-other",
                "state": "PARTIALLY_FILLED",
                "held_quantity": Decimal("2.500000000000000000"),
                "committed_quantity": Decimal("1.000000000000000000"),
            },
        ),
    ],
)
def test_lifecycle_methods_reject_cross_reservation_response_and_roll_back(
    monkeypatch,
    method_name,
    args,
    payload,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(payload)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError):
        getattr(client, method_name)(*args)

    assert connection.commits == 0
    assert connection.rollbacks == 1


@pytest.mark.parametrize(
    ("method_name", "args", "payload"),
    [
        (
            "activate_strategy_instrument_claim",
            ("reservation-1", "client-1"),
            {
                "reservation_id": "reservation-1",
                "state": "SUBMITTING",
                "claim_id": 17,
                "claim_state": "ACTIVE",
                "replayed": "false",
            },
        ),
        (
            "mark_strategy_reservation_submitted",
            ("reservation-1", "client-1", "venue-1"),
            {
                "reservation_id": "reservation-1",
                "state": "SUBMITTED",
                "replayed": 1,
            },
        ),
        (
            "consume_strategy_reservation",
            (
                "reservation-1",
                "venue-1",
                "fill-1",
                Decimal("1.000000000000000000"),
                datetime(2026, 11, 9, 8, 6, tzinfo=timezone.utc),
            ),
            {
                "reservation_id": "reservation-1",
                "state": "PARTIALLY_FILLED",
                "held_quantity": Decimal("-1.000000000000000000"),
                "committed_quantity": Decimal("1.000000000000000000"),
                "replayed": False,
            },
        ),
        (
            "amend_strategy_reservation",
            (
                "reservation-1",
                Decimal("3.250000000000000000"),
                Decimal("2.500000000000000000"),
                datetime(2026, 11, 9, 8, 7, tzinfo=timezone.utc),
            ),
            {
                "reservation_id": "reservation-1",
                "state": "HELD",
                "held_quantity": Decimal("2.500000000000000000"),
                "committed_quantity": Decimal("1.000000000000000000"),
            },
        ),
        (
            "begin_strategy_instrument_claim_release",
            ("reservation-1",),
            {"claim_id": 17, "claim_state": "RELEASING", "replayed": "false"},
        ),
    ],
)
def test_lifecycle_methods_reject_malformed_typed_response_and_roll_back(
    monkeypatch,
    method_name,
    args,
    payload,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(payload)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError):
        getattr(client, method_name)(*args)

    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_lifecycle_jsonb_shape_error_rolls_back_without_commit(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[("[]",)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError, match="JSON object"):
        client.mark_strategy_reservation_submitting("reservation-1", "client-1")

    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_read_strategy_reservation_bootstrap_returns_named_rows_and_closes_read(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    row = _bootstrap_row()
    connection = _BootstrapConnection(rows=[(row,)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    rows = client.read_strategy_reservation_bootstrap(pool="binance_usdtm_futures")

    assert rows == (row,)
    assert connection.calls[0][1] == ("binance_usdtm_futures", "S3")
    assert connection.commits == 0
    assert connection.rollbacks == 1


@pytest.mark.parametrize(
    "row",
    [
        _bootstrap_row(pool_key="binance_spot_usdt"),
        _bootstrap_row(strategy_id="S8"),
        _bootstrap_row(claim_id=17),
        _bootstrap_row(claim_id=" claim-1"),
        _bootstrap_row(reservation_id="reservation-1 "),
        _bootstrap_row(pool_id=17),
        _bootstrap_row(epoch_id=" epoch-1"),
        _bootstrap_row(held_quantity=Decimal("-1.000000000000000000")),
        _bootstrap_row(
            lease_id="lease-1",
            lease_fencing_generation=True,
            lease_state="HELD",
            lease_expires_at=datetime(2026, 11, 9, 8, 8, tzinfo=timezone.utc),
        ),
        _bootstrap_row(
            lease_id=" lease-1",
            lease_fencing_generation=2,
            lease_state="HELD",
            lease_expires_at=datetime(2026, 11, 9, 8, 8, tzinfo=timezone.utc),
        ),
        _bootstrap_row(
            lease_id="lease-1",
            lease_fencing_generation=0,
            lease_state="HELD",
            lease_expires_at=datetime(2026, 11, 9, 8, 8, tzinfo=timezone.utc),
        ),
        _bootstrap_row(unexpected="field"),
        {
            key: value
            for key, value in _bootstrap_row().items()
            if key != "committed_quantity"
        },
        {
            key: value
            for key, value in _bootstrap_row().items()
            if key != "pool_id"
        },
    ],
)
def test_read_strategy_reservation_bootstrap_rejects_malformed_or_cross_identity_mapping(
    monkeypatch,
    row,
):
    client = NautilusUIClient("S3", "S3")
    connection = _BootstrapConnection(rows=[(row,)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError):
        client.read_strategy_reservation_bootstrap(pool="binance_usdtm_futures")

    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_read_strategy_reservation_bootstrap_rejects_truncated_tuple_and_rolls_back(
    monkeypatch,
):
    client = NautilusUIClient("S3", "S3")
    row = _bootstrap_row()
    truncated = tuple(row.values())[:-1]
    connection = _BootstrapConnection(rows=[(truncated,)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError):
        client.read_strategy_reservation_bootstrap(pool="binance_usdtm_futures")

    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_read_strategy_reservation_bootstrap_accepts_exact_tuple_with_lease(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    row = _bootstrap_row(
        lease_id="lease-1",
        lease_fencing_generation=2,
        lease_state="MUTATING",
        lease_expires_at=datetime(2026, 11, 9, 8, 8, tzinfo=timezone.utc),
    )
    connection = _BootstrapConnection(rows=[(tuple(row.values()),)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    rows = client.read_strategy_reservation_bootstrap(pool="binance_usdtm_futures")

    assert rows == (row,)
    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_read_strategy_reservation_bootstrap_accepts_psycopg_uuid_identity_types(
    monkeypatch,
):
    client = NautilusUIClient("S3", "S3")
    row = _bootstrap_row(
        claim_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        reservation_id=uuid.UUID("00000000-0000-0000-0000-000000000002"),
        pool_id=uuid.UUID("00000000-0000-0000-0000-000000000010"),
        epoch_id=uuid.UUID("00000000-0000-0000-0000-000000000003"),
        lease_id=uuid.UUID("00000000-0000-0000-0000-000000000004"),
        lease_fencing_generation=2,
        lease_state="HELD",
        lease_expires_at=datetime(2026, 11, 9, 8, 8, tzinfo=timezone.utc),
    )
    connection = _BootstrapConnection(rows=[(row,)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    rows = client.read_strategy_reservation_bootstrap(pool="binance_usdtm_futures")

    assert rows == (row,)
    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_read_strategy_reservation_bootstrap_failure_rolls_back_and_fails_closed(monkeypatch):
    client = NautilusUIClient("S3", "S3")

    class _BrokenConnection(_Connection):
        def execute(self, sql, params=()):
            self.calls.append((sql, tuple(params)))
            raise RuntimeError("database unavailable")

    connection = _BrokenConnection()
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError, match="database unavailable"):
        client.read_strategy_reservation_bootstrap(pool="binance_usdtm_futures")

    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_authorize_symbol_risk_configuration_uses_exact_owner_identity_and_commits(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    expires_at = datetime(2026, 11, 9, 8, 8, tzinfo=timezone.utc)
    connection = _Connection(
        rows=[
            _jsonb_row(
                {
                    "lease_id": "lease-1",
                    "fencing_generation": 2,
                    "state": "HELD",
                    "reservation_id": "reservation-1",
                    "replayed": False,
                }
            )
        ]
    )
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    result = client.authorize_symbol_risk_configuration(
        reservation_id="reservation-1",
        pool="binance_usdtm_futures",
        instrument_id="BTCUSDT-PERP.BINANCE",
        owner_instance_id="runner-S3-1",
        expires_at=expires_at,
    )

    assert result["lease_id"] == "lease-1"
    assert result["fencing_generation"] == 2
    assert connection.calls[0][1] == (
        "reservation-1",
        "binance_usdtm_futures",
        "BTCUSDT-PERP.BINANCE",
        "S3",
        "runner-S3-1",
        expires_at,
    )
    assert connection.commits == 1


@pytest.mark.parametrize(
    "payload",
    [
        {
            "lease_id": "lease-1",
            "fencing_generation": 2,
            "state": "HELD",
            "reservation_id": "reservation-other",
            "replayed": False,
        },
        {
            "lease_id": "",
            "fencing_generation": 2,
            "state": "HELD",
            "reservation_id": "reservation-1",
            "replayed": False,
        },
        {
            "lease_id": "lease-1",
            "fencing_generation": True,
            "state": "HELD",
            "reservation_id": "reservation-1",
            "replayed": False,
        },
        {
            "lease_id": "lease-1",
            "fencing_generation": 2,
            "state": "HELD",
            "reservation_id": "reservation-1",
            "replayed": "false",
        },
    ],
)
def test_authorize_symbol_risk_configuration_rejects_malformed_or_cross_identity_response(
    monkeypatch,
    payload,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(payload)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError):
        client.authorize_symbol_risk_configuration(
            reservation_id="reservation-1",
            pool="binance_usdtm_futures",
            instrument_id="BTCUSDT-PERP.BINANCE",
            owner_instance_id="runner-S3-1",
            expires_at=datetime(2026, 11, 9, 8, 8, tzinfo=timezone.utc),
        )

    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_validate_symbol_mutation_passes_full_fence_and_commits_denial(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    plan = {
        "steps": [
            {"kind": "MARGIN_TYPE", "value": "ISOLATED"},
            {"kind": "LEVERAGE", "value": "3.000000000000000000"},
        ]
    }
    connection = _Connection(
        rows=[
            _jsonb_row(
                {
                    "authorized": False,
                    "lease_id": "lease-1",
                    "fencing_generation": 2,
                    "state": "RECOVERY_REQUIRED",
                    "block_reason": "lease expired before signed mutation",
                }
            )
        ]
    )
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    result = client.validate_symbol_risk_configuration_mutation(
        lease_id="lease-1",
        lease_generation=2,
        owner_instance_id="runner-S3-1",
        instrument_id="BTCUSDT-PERP.BINANCE",
        mutation_plan=plan,
        step_index=1,
    )

    assert result["authorized"] is False
    assert result["state"] == "RECOVERY_REQUIRED"
    params = connection.calls[0][1]
    assert params[:5] == (
        "lease-1",
        2,
        "S3",
        "runner-S3-1",
        "BTCUSDT-PERP.BINANCE",
    )
    assert json.loads(params[5]) == plan
    assert params[6] == 1
    assert connection.commits == 1
    assert connection.rollbacks == 0


@pytest.mark.parametrize(
    "payload",
    [
        {
            "authorized": False,
            "lease_id": "lease-other",
            "fencing_generation": 2,
            "state": "RECOVERY_REQUIRED",
            "block_reason": "lease expired before signed mutation",
        },
        {
            "authorized": True,
            "lease_id": "lease-1",
            "fencing_generation": 2,
            "state": "MUTATING",
            "replayed": False,
            "mutation_kind": "MARGIN_TYPE",
        },
        {
            "authorized": True,
            "lease_id": "lease-1",
            "fencing_generation": 2,
            "state": "MUTATING",
            "last_validated_step": 2,
            "replayed": False,
            "mutation_kind": "MARGIN_TYPE",
        },
        {
            "authorized": True,
            "lease_id": "lease-1",
            "fencing_generation": 2,
            "state": "MUTATING",
            "last_validated_step": 1,
            "replayed": "false",
            "mutation_kind": "MARGIN_TYPE",
        },
        {
            "authorized": True,
            "lease_id": "lease-1",
            "fencing_generation": 2,
            "state": "MUTATING",
            "last_validated_step": 1,
            "replayed": False,
            "mutation_kind": "LEVERAGE",
        },
        {
            "authorized": False,
            "lease_id": "lease-1",
            "fencing_generation": 2,
            "state": "HELD",
            "block_reason": 17,
        },
    ],
)
def test_validate_symbol_mutation_rejects_malformed_or_cross_identity_response(
    monkeypatch,
    payload,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(payload)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError):
        client.validate_symbol_risk_configuration_mutation(**_mutation_kwargs())

    assert connection.commits == 0
    assert connection.rollbacks == 1


@pytest.mark.parametrize(
    "payload",
    [
        {
            "authorized": True,
            "lease_id": "lease-1",
            "fencing_generation": 2,
            "state": "MUTATING",
            "last_validated_step": 1,
            "replayed": False,
            "mutation_kind": "MARGIN_TYPE",
        },
        {
            "authorized": True,
            "lease_id": "lease-1",
            "fencing_generation": 2,
            "state": "MUTATING",
            "last_validated_step": 1,
            "replayed": True,
        },
    ],
)
def test_validate_symbol_mutation_accepts_exact_new_or_replayed_step(monkeypatch, payload):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(payload)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    result = client.validate_symbol_risk_configuration_mutation(**_mutation_kwargs())

    assert result == payload
    assert connection.commits == 1
    assert connection.rollbacks == 0


def test_complete_symbol_risk_configuration_binds_foreground_readback_and_commits(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    readback_at = datetime(2026, 11, 17, 8, 8, tzinfo=timezone.utc)
    payload = {
        "lease_id": "lease-1",
        "fencing_generation": 2,
        "reservation_id": "reservation-1",
        "state": "RELEASED",
        "confirmed_at": readback_at.isoformat(),
        "replayed": False,
    }
    connection = _Connection(rows=[_jsonb_row(payload)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    result = client.complete_symbol_risk_configuration(
        lease_id="lease-1",
        lease_generation=2,
        owner_instance_id="runner-S3-1",
        instrument_id="BTCUSDT-PERP.BINANCE",
        observed_leverage=Decimal("3"),
        observed_margin_mode="ISOLATED",
        signed_readback_at=readback_at,
    )

    assert result["state"] == "RELEASED"
    assert connection.calls[0][1] == (
        "lease-1", 2, "S3", "runner-S3-1", "BTCUSDT-PERP.BINANCE",
        Decimal("3"), "ISOLATED", readback_at,
    )
    assert connection.commits == 1


@pytest.mark.parametrize(
    "override",
    [
        {"lease_generation": True},
        {"lease_generation": 0},
        {"observed_leverage": 3.0},
        {"observed_leverage": Decimal("0")},
        {"observed_margin_mode": "cross"},
        {"signed_readback_at": datetime(2026, 11, 17, 8, 8)},
    ],
)
def test_complete_symbol_risk_configuration_rejects_invalid_evidence_before_database(
    monkeypatch, override,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection()
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    kwargs = {
        "lease_id": "lease-1",
        "lease_generation": 2,
        "owner_instance_id": "runner-S3-1",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "observed_leverage": Decimal("3"),
        "observed_margin_mode": "ISOLATED",
        "signed_readback_at": datetime(2026, 11, 17, 8, 8, tzinfo=timezone.utc),
    }
    kwargs.update(override)
    with pytest.raises((TypeError, ValueError)):
        client.complete_symbol_risk_configuration(**kwargs)
    assert connection.calls == []


def test_complete_symbol_risk_configuration_commits_recovery_required_state(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    readback_at = datetime(2026, 11, 17, 8, 8, tzinfo=timezone.utc)
    connection = _Connection(rows=[_jsonb_row({
        "lease_id": "lease-1",
        "fencing_generation": 2,
        "reservation_id": "reservation-1",
        "state": "RECOVERY_REQUIRED",
        "block_reason": "symbol mutation plan is incomplete",
        "replayed": False,
    })])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    result = client.complete_symbol_risk_configuration(
        lease_id="lease-1",
        lease_generation=2,
        owner_instance_id="runner-S3-1",
        instrument_id="BTCUSDT-PERP.BINANCE",
        observed_leverage=Decimal("3"),
        observed_margin_mode="ISOLATED",
        signed_readback_at=readback_at,
    )
    assert result["state"] == "RECOVERY_REQUIRED"
    assert connection.commits == 1 and connection.rollbacks == 0


def test_complete_symbol_risk_configuration_rolls_back_cross_identity_response(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    readback_at = datetime(2026, 11, 17, 8, 8, tzinfo=timezone.utc)
    connection = _Connection(rows=[_jsonb_row({
        "lease_id": "other-lease",
        "fencing_generation": 2,
        "reservation_id": "reservation-1",
        "state": "RELEASED",
        "confirmed_at": readback_at.isoformat(),
        "replayed": False,
    })])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)
    with pytest.raises(RuntimeError, match="cross-identity"):
        client.complete_symbol_risk_configuration(
            lease_id="lease-1",
            lease_generation=2,
            owner_instance_id="runner-S3-1",
            instrument_id="BTCUSDT-PERP.BINANCE",
            observed_leverage=Decimal("3"),
            observed_margin_mode="ISOLATED",
            signed_readback_at=readback_at,
        )
    assert connection.commits == 0 and connection.rollbacks == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"mutation_plan": None},
        {"mutation_plan": {"steps": []}},
        {
            "mutation_plan": {
                "steps": [
                    {"kind": "MARGIN_TYPE", "value": "ISOLATED"},
                    {"kind": "LEVERAGE", "value": "3.000000000000000000"},
                    {"kind": "MARGIN_TYPE", "value": "CROSS"},
                ]
            }
        },
        {
            "mutation_plan": {
                "steps": [{"kind": "MARGIN_TYPE", "value": "ISOLATED"}],
                "extra": True,
            }
        },
        {
            "mutation_plan": {
                "steps": ({"kind": "MARGIN_TYPE", "value": "ISOLATED"},)
            }
        },
        {
            "mutation_plan": {
                "steps": [{"kind": "MARGIN_TYPE", "value": "ISOLATED", "extra": "x"}]
            }
        },
        {"mutation_plan": {"steps": [{"kind": "margin_type", "value": "ISOLATED"}]}},
        {
            "mutation_plan": {
                "steps": [
                    {"kind": "MARGIN_TYPE", "value": "ISOLATED"},
                    {"kind": "MARGIN_TYPE", "value": "CROSS"},
                ]
            }
        },
        {"mutation_plan": {"steps": [{"kind": "MARGIN_TYPE", "value": "isolated"}]}},
        {"mutation_plan": {"steps": [{"kind": "MARGIN_TYPE", "value": "PORTFOLIO"}]}},
        {"mutation_plan": {"steps": [{"kind": "LEVERAGE", "value": "3"}]}},
        {
            "mutation_plan": {
                "steps": [
                    {
                        "kind": "LEVERAGE",
                        "value": "100000000000000000000.000000000000000000",
                    }
                ]
            }
        },
        {"mutation_plan": {"steps": [{"kind": "LEVERAGE", "value": {"raw": "3"}}]}},
        {"step_index": 0},
        {"step_index": 3},
        {"lease_generation": 0},
    ],
)
def test_validate_symbol_mutation_rejects_noncanonical_plan_before_database_access(
    monkeypatch,
    overrides,
):
    client = NautilusUIClient("S3", "S3")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("invalid plan touched PostgreSQL")),
    )

    with pytest.raises((TypeError, ValueError)):
        client.validate_symbol_risk_configuration_mutation(**_mutation_kwargs(**overrides))


def test_validate_symbol_mutation_rejects_deep_nested_value_without_recursion_or_database(
    monkeypatch,
):
    client = NautilusUIClient("S3", "S3")
    nested_value = "3.000000000000000000"
    for _ in range(1_500):
        nested_value = {"nested": nested_value}
    plan = {"steps": [{"kind": "LEVERAGE", "value": nested_value}]}
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("nested plan touched PostgreSQL")),
    )

    with pytest.raises((TypeError, ValueError)):
        client.validate_symbol_risk_configuration_mutation(
            **_mutation_kwargs(mutation_plan=plan)
        )


def test_validate_symbol_mutation_rejects_huge_malformed_steps_before_scanning_or_database(
    monkeypatch,
):
    class _HugeMalformedSteps(list):
        def __iter__(self):
            raise AssertionError("huge malformed steps were scanned")

    client = NautilusUIClient("S3", "S3")
    plan = {"steps": _HugeMalformedSteps([None] * 100_000)}
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("huge plan touched PostgreSQL")),
    )

    with pytest.raises((TypeError, ValueError)):
        client.validate_symbol_risk_configuration_mutation(
            **_mutation_kwargs(mutation_plan=plan)
        )


def test_validate_symbol_mutation_rejects_hostile_100k_key_plan_without_key_iteration(
    monkeypatch,
):
    client = NautilusUIClient("S3", "S3")
    plan = {f"hostile-{index}": None for index in range(100_000)}
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("hostile plan touched PostgreSQL")),
    )
    original_set = set

    def guarded_set(*args):
        if not args:
            return original_set()
        raise AssertionError("hostile top-level plan keys were copied")

    with monkeypatch.context() as context:
        context.setattr("builtins.set", guarded_set)
        try:
            client.validate_symbol_risk_configuration_mutation(
                **_mutation_kwargs(mutation_plan=plan)
            )
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError("hostile top-level plan was accepted")


def test_validate_symbol_mutation_rejects_hostile_100k_key_step_without_key_iteration(
    monkeypatch,
):
    client = NautilusUIClient("S3", "S3")
    hostile_step = {f"hostile-{index}": None for index in range(100_000)}
    plan = {"steps": [hostile_step]}
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("hostile step touched PostgreSQL")),
    )
    original_set = set

    def guarded_set(*args):
        if not args:
            return original_set()
        raise AssertionError("hostile step keys were copied")

    with monkeypatch.context() as context:
        context.setattr("builtins.set", guarded_set)
        try:
            client.validate_symbol_risk_configuration_mutation(
                **_mutation_kwargs(mutation_plan=plan)
            )
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError("hostile step was accepted")


def test_validate_symbol_mutation_rejects_float_plan_before_database_access(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("float plan touched PostgreSQL")),
    )

    with pytest.raises(TypeError, match="float"):
        client.validate_symbol_risk_configuration_mutation(
            lease_id="lease-1",
            lease_generation=2,
            owner_instance_id="runner-S3-1",
            instrument_id="BTCUSDT-PERP.BINANCE",
            mutation_plan={"steps": [{"kind": "LEVERAGE", "value": 3.0}]},
            step_index=1,
        )


def test_sdk_exposes_no_strategy_release_or_orphan_recovery_helpers():
    assert not hasattr(NautilusUIClient, "release_strategy_reservation")
    assert not hasattr(NautilusUIClient, "finalize_strategy_instrument_claim_release")
    assert not hasattr(NautilusUIClient, "recover_orphaned_capital_reservation")
    assert not hasattr(NautilusUIClient, "recover_symbol_risk_configuration")


@pytest.mark.parametrize("mode", ["off", "observe"])
def test_proven_unsubmitted_release_is_exact_noop_outside_enforce(monkeypatch, mode):
    client = NautilusUIClient("S3", "S3")
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: mode)
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("non-enforce touched PostgreSQL")),
    )

    assert (
        client.release_proven_unsubmitted_strategy_reservation(
            "00000000-0000-0000-0000-000000000002"
        )
        is None
    )


def test_proven_unsubmitted_release_binds_response_and_commits(monkeypatch):
    reservation_id = "00000000-0000-0000-0000-000000000002"
    payload = {
        "reservation_id": reservation_id,
        "state": "RELEASED",
        "claim_id": "00000000-0000-0000-0000-000000000003",
        "claim_state": "RELEASED",
        "proof_order_event_id": 91,
        "replayed": False,
    }
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(payload)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    result = client.release_proven_unsubmitted_strategy_reservation(reservation_id)

    assert result == payload
    assert "release_proven_unsubmitted_strategy_reservation" in connection.calls[0][0]
    assert connection.calls[0][1] == (reservation_id,)
    assert connection.commits == 1
    assert connection.rollbacks == 0


@pytest.mark.parametrize(
    "payload",
    [
        {
            "reservation_id": "wrong",
            "state": "RELEASED",
            "claim_id": "claim",
            "claim_state": "RELEASED",
            "proof_order_event_id": 91,
            "replayed": False,
        },
        {
            "reservation_id": "00000000-0000-0000-0000-000000000002",
            "state": "SUBMITTING",
            "claim_id": "claim",
            "claim_state": "ACTIVE",
            "proof_order_event_id": 91,
            "replayed": False,
        },
        {
            "reservation_id": "00000000-0000-0000-0000-000000000002",
            "state": "RELEASED",
            "claim_id": "claim",
            "claim_state": "RELEASED",
            "proof_order_event_id": 0,
            "replayed": False,
        },
    ],
)
def test_proven_unsubmitted_release_rejects_malformed_or_cross_identity_response(
    monkeypatch,
    payload,
):
    client = NautilusUIClient("S3", "S3")
    connection = _Connection(rows=[_jsonb_row(payload)])
    monkeypatch.setattr(client, "_capital_reservation_mode", lambda: "enforce")
    monkeypatch.setattr(client, "_conn", lambda: connection)

    with pytest.raises(RuntimeError):
        client.release_proven_unsubmitted_strategy_reservation(
            "00000000-0000-0000-0000-000000000002"
        )

    assert connection.commits == 0
    assert connection.rollbacks == 1
