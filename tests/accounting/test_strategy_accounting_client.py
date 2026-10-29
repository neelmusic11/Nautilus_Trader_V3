"""Phase-3 strategy-accounting SDK contracts."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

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
    }


def test_entry_intent_off_mode_is_an_exact_noop(monkeypatch):
    client = NautilusUIClient("S3", "S3")
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "off")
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
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: (_ for _ in ()).throw(AssertionError("off mode touched PostgreSQL")),
    )

    assert client.read_strategy_capital_snapshot(pool="binance_usdtm_futures") is None
