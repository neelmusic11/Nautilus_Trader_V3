from types import SimpleNamespace

import pytest
from nautilus_trader.model.enums import OrderSide

from nui.sdk.client import NautilusUIClient


class _Instrument:
    def __init__(self, instrument_id="LDOUSDT.BINANCE"):
        self.id = instrument_id

    def make_qty(self, value):
        return float(value)

    def make_price(self, value):
        return float(value)


class _Cache:
    def __init__(self, instrument_id="LDOUSDT.BINANCE"):
        self._instrument = _Instrument(instrument_id)

    def instruments(self):
        return [self._instrument]

    def instrument(self, instrument_id):
        if str(instrument_id) == str(self._instrument.id):
            return self._instrument
        return None


class _OrderFactory:
    def __init__(self):
        self.orders = []

    def market(self, **kwargs):
        order = SimpleNamespace(client_order_id="CID-OP-1", **kwargs)
        self.orders.append(order)
        return order


class _Actor:
    id = "S11"

    def __init__(self):
        self.cache = _Cache()
        self.order_factory = _OrderFactory()
        self.submitted = []
        self.events = []

    def submit_order(self, order, **kwargs):
        self.events.append("submit_order")
        self.submitted.append((order, kwargs))


def test_default_resubmit_order_records_operator_retry_as_managed_trade(monkeypatch):
    client = NautilusUIClient(
        strategy_id="S11",
        display_name="S11 ns4dca",
        version="3.1.2",
        venue="BINANCE",
        runtime_account_id="BINANCE-SPOT-master",
        runtime_declared_position_mode="NETTING",
        runtime_position_mode_source="runner_config",
        runtime_nt_strategy_id="S11",
    )
    actor = _Actor()
    client._actor = actor
    monkeypatch.setattr(client, "log", lambda *args, **kwargs: None)

    recorded = []

    def fake_report_open_trade(**kwargs):
        actor.events.append("report_open_trade")
        recorded.append(kwargs)
        return 42

    monkeypatch.setattr(client, "report_open_trade", fake_report_open_trade)

    client._default_resubmit_order({
        "symbol": "LDOUSDT",
        "side": "buy",
        "qty": 1500,
        "order_type": "market",
    })

    assert len(actor.submitted) == 1
    order, submit_kwargs = actor.submitted[0]
    assert order.order_side == OrderSide.BUY
    assert "position_id" in submit_kwargs
    assert str(submit_kwargs["position_id"]).startswith("LDOUSDT.BINANCE-S11-OPERATOR_RETRY-")
    assert str(submit_kwargs["position_id"]).endswith("-LONG")

    assert recorded == [{
        "symbol": "LDOUSDT",
        "direction": "long",
        "entry_price": 0.0,
        "entry_tag": "operator_retry",
        "amount": 1500.0,
        "nt_position_id": str(submit_kwargs["position_id"]),
        "reason": "operator_retry",
        "opening_order_id": "CID-OP-1",
        "account_id": "BINANCE-SPOT-master",
        "declared_position_mode": "NETTING",
        "position_mode_source": "runner_config",
        "instrument_id": "LDOUSDT.BINANCE",
        "nt_strategy_id": "S11",
    }]
    assert actor.events == ["report_open_trade", "submit_order"]


def test_report_open_trade_forwards_complete_identity_tuple(monkeypatch):
    client = NautilusUIClient(
        strategy_id="s8_elliotv5ho_5m_binance_nt",
        display_name="S8",
        version="1",
        venue="BINANCE",
    )
    captured = []
    client._pg_writer = SimpleNamespace(
        connected=True,
        log_trade_open=lambda **kwargs: captured.append(kwargs) or 42,
    )
    monkeypatch.setattr(client, "log", lambda *args, **kwargs: None)
    monkeypatch.setattr(client, "_queue_notification", lambda *args, **kwargs: None)

    trade_id = client.report_open_trade(
        symbol="ETHUSDT-PERP",
        direction="long",
        entry_price=2500.0,
        amount=1.25,
        nt_position_id="ElliotV5HO_NT-S8-ETH-LONG",
        opening_order_id="O-20261012-120000-NT-S8-1",
        account_id="BINANCE-001",
        declared_position_mode="HEDGING",
        position_mode_source="runner_config",
        instrument_id="ETHUSDT-PERP.BINANCE",
        nt_strategy_id="ElliotV5HO_NT-S8",
    )

    assert trade_id == 42
    assert captured[0]["account_id"] == "BINANCE-001"
    assert captured[0]["declared_position_mode"] == "HEDGING"
    assert captured[0]["position_mode_source"] == "runner_config"
    assert captured[0]["instrument_id"] == "ETHUSDT-PERP.BINANCE"
    assert captured[0]["nt_strategy_id"] == "ElliotV5HO_NT-S8"


def test_default_resubmit_order_refuses_unmanaged_retry_when_pg_write_fails(monkeypatch):
    client = NautilusUIClient(
        strategy_id="S11",
        display_name="S11 ns4dca",
        runtime_account_id="BINANCE-SPOT-master",
        runtime_declared_position_mode="NETTING",
        runtime_position_mode_source="runner_config",
        runtime_nt_strategy_id="S11",
    )
    actor = _Actor()
    client._actor = actor
    monkeypatch.setattr(client, "log", lambda *args, **kwargs: None)
    monkeypatch.setattr(client, "report_open_trade", lambda **kwargs: 0)

    with pytest.raises(RuntimeError, match="refusing to submit an unmanaged retry"):
        client._default_resubmit_order({
            "symbol": "LDOUSDT",
            "side": "buy",
            "qty": 1500,
            "order_type": "market",
        })

    assert actor.submitted == []


def test_default_resubmit_order_refuses_missing_runtime_identity_context(monkeypatch):
    client = NautilusUIClient(strategy_id="S11", display_name="S11 ns4dca")
    actor = _Actor()
    client._actor = actor
    monkeypatch.setattr(client, "log", lambda *args, **kwargs: None)
    recorded = []
    monkeypatch.setattr(
        client,
        "report_open_trade",
        lambda **kwargs: recorded.append(kwargs) or 42,
    )

    with pytest.raises(RuntimeError, match="complete runtime identity context"):
        client._default_resubmit_order({
            "symbol": "LDOUSDT",
            "side": "buy",
            "qty": 1500,
            "order_type": "market",
        })

    assert recorded == []
    assert actor.submitted == []


def test_default_resubmit_order_refuses_noncanonical_mode_source(monkeypatch):
    client = NautilusUIClient(
        strategy_id="S11",
        display_name="S11 ns4dca",
        runtime_account_id="BINANCE-SPOT-master",
        runtime_declared_position_mode="NETTING",
        runtime_position_mode_source="verified",
        runtime_nt_strategy_id="S11",
    )
    actor = _Actor()
    client._actor = actor
    monkeypatch.setattr(client, "log", lambda *args, **kwargs: None)
    recorded = []
    monkeypatch.setattr(
        client,
        "report_open_trade",
        lambda **kwargs: recorded.append(kwargs) or 42,
    )

    with pytest.raises(RuntimeError, match="complete runtime identity context"):
        client._default_resubmit_order({
            "symbol": "LDOUSDT",
            "side": "buy",
            "qty": 1500,
            "order_type": "market",
        })

    assert recorded == []
    assert actor.submitted == []


class _LookupCursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _LookupConn:
    def __init__(self, row):
        self._row = row

    def execute(self, sql, params=()):
        assert "FROM live_trades" in sql
        self.sql = sql
        self.params = params
        return _LookupCursor(self._row)


def test_lookup_pg_open_trade_resolves_futures_instrument_with_hyphen(monkeypatch):
    client = NautilusUIClient(strategy_id="S6", display_name="S6")
    client._actor = SimpleNamespace(cache=_Cache("BTCUSDT-PERP.BINANCE"))
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: _LookupConn({
            "id": 7,
            "symbol": "BTCUSDT",
            "venue": "BINANCE",
            "qty": 0.2,
            "pos_dir": 1,
            "nt_position_id": "BTCUSDT-PERP.BINANCE-S6-OPERATOR_RETRY-abc-LONG",
        }),
    )

    row = client._lookup_pg_open_trade("BTCUSDT-PERP.BINANCE-S6-OPERATOR_RETRY-abc-LONG")

    assert row is not None
    assert row["instrument_id"] == "BTCUSDT-PERP.BINANCE"


def test_lookup_pg_open_trade_resolves_custom_trade_key_via_symbol_cache(monkeypatch):
    client = NautilusUIClient(strategy_id="S6", display_name="S6")
    client._actor = SimpleNamespace(cache=_Cache("BNBUSDT-PERP.BINANCE"))
    monkeypatch.setattr(
        client,
        "_conn",
        lambda: _LookupConn({
            "id": 400,
            "symbol": "BNB",
            "venue": "BINANCE",
            "qty": 0.48,
            "pos_dir": 1,
            "nt_position_id": "ATV11-BNB-1-LONG",
        }),
    )

    row = client._lookup_pg_open_trade("ATV11-BNB-1-LONG")

    assert row is not None
    assert row["instrument_id"] == "BNBUSDT-PERP.BINANCE"


def test_lookup_pg_open_trade_resolves_integer_trade_row_id(monkeypatch):
    client = NautilusUIClient(strategy_id="S6", display_name="S6")
    lookup_conn = _LookupConn({
        "id": 400,
        "symbol": "BNB",
        "venue": "BINANCE",
        "qty": 0.48,
        "pos_dir": 1,
        "nt_position_id": "ATV11-BNB-1-LONG",
    })
    client._actor = SimpleNamespace(cache=_Cache("BNBUSDT-PERP.BINANCE"))
    monkeypatch.setattr(client, "_conn", lambda: lookup_conn)

    row = client._lookup_pg_open_trade("400")

    assert row is not None
    assert row["trade_id"] == 400
    assert row["instrument_id"] == "BNBUSDT-PERP.BINANCE"
    assert "id = ?" in lookup_conn.sql
    assert lookup_conn.params == (client.strategy_id, 400)


def test_pg_routed_reduce_submits_with_managed_position_id(monkeypatch):
    client = NautilusUIClient(strategy_id="S11", display_name="S11 ns4dca")
    actor = _Actor()
    client._actor = actor
    monkeypatch.setattr(client, "log", lambda *args, **kwargs: None)

    client._submit_close_via_pg(
        {
            "trade_id": 42,
            "symbol": "API3",
            "venue": "BINANCE",
            "qty": 3250.64,
            "pos_dir": 1,
            "instrument_id": "LDOUSDT.BINANCE",
            "nt_position_id": "LDOUSDT.BINANCE-S11-OPERATOR_RETRY-abc-LONG",
        },
        fraction=0.75,
        reduce_only=True,
    )

    assert len(actor.submitted) == 1
    order, submit_kwargs = actor.submitted[0]
    assert order.order_side == OrderSide.SELL
    assert order.quantity == pytest.approx(2437.98)
    assert order.tags == ["safety"]
    assert str(submit_kwargs["position_id"]) == "LDOUSDT.BINANCE-S11-OPERATOR_RETRY-abc-LONG"
    assert not hasattr(order, "reduce_only")


def test_close_position_accepts_trade_row_id_and_uses_managed_position_id(monkeypatch):
    client = NautilusUIClient(strategy_id="S6", display_name="S6")
    actor = _Actor()
    actor.cache = _Cache("BNBUSDT-PERP.BINANCE")
    client._actor = actor
    monkeypatch.setattr(client, "log", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        client,
        "_lookup_pg_open_trade",
        lambda trade_ref: {
            "trade_id": 400,
            "symbol": "BNB",
            "venue": "BINANCE",
            "qty": 0.48,
            "pos_dir": 1,
            "instrument_id": "BNBUSDT-PERP.BINANCE",
            "nt_position_id": "ATV11-BNB-1-LONG",
        } if str(trade_ref) == "400" else None,
    )

    ok = client.close_position("400")

    assert ok is True
    assert len(actor.submitted) == 1
    order, _ = actor.submitted[0]
    assert order.order_side == OrderSide.SELL


def test_vendor_core_build_hides_reduce_capability(monkeypatch):
    monkeypatch.setenv("NTV3_NT_CORE_BUILD_MODE", "vendor")
    client = NautilusUIClient(strategy_id="S11", display_name="S11 ns4dca")
    actor = _Actor()

    advertised = {}
    monkeypatch.setattr(client, "set_metadata", lambda key, value: advertised.__setitem__(key, value))

    client.set_actor_ref(actor)

    assert "reduce_position" not in client._cmd_callbacks
    assert advertised["cap_force_exit_all"] == "true"
    assert advertised["cap_resubmit_order"] == "true"
    assert advertised["cap_reduce_position"] == "false"


def test_vendor_core_build_refuses_reduce_position(monkeypatch):
    monkeypatch.setenv("NTV3_NT_CORE_BUILD_MODE", "vendor")
    client = NautilusUIClient(strategy_id="S11", display_name="S11 ns4dca")
    client._actor = _Actor()
    monkeypatch.setattr(client, "_lookup_pg_open_trade", lambda trade_ref: {
        "trade_id": 42,
        "symbol": "API3",
        "venue": "BINANCE",
        "qty": 3250.64,
        "pos_dir": 1,
        "instrument_id": "API3USDT.BINANCE",
        "nt_position_id": "API3USDT.BINANCE-S11-OPERATOR_RETRY-abc-LONG",
    })

    with pytest.raises(RuntimeError, match="requires a trusted NT core build"):
        client.reduce_position("42", 0.25)


def test_release_wheel_build_exposes_reduce_capability(monkeypatch):
    monkeypatch.setenv("NTV3_NT_CORE_BUILD_MODE", "release-wheel")
    client = NautilusUIClient(strategy_id="S11", display_name="S11 ns4dca")
    actor = _Actor()

    advertised = {}
    monkeypatch.setattr(client, "set_metadata", lambda key, value: advertised.__setitem__(key, value))

    client.set_actor_ref(actor)

    assert client._cmd_callbacks["reduce_position"] == client._default_reduce_position
    assert advertised["cap_reduce_position"] == "true"
