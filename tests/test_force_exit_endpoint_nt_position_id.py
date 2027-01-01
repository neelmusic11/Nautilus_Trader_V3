"""Phase 15 3G-A: the /forceexit endpoint must accept a non-integer tradeid (the
dashboard's nt_position_id string, sent when the live_trades PK isn't on the
position object) — resolving it to the integer PK so the lifecycle resolver gets
a numeric ref — instead of 422'ing. An unresolvable reference is a clear 404.

Drives the endpoint function directly with manager.pg_trades + the durable-
command enqueue stubbed.
"""
from __future__ import annotations

from contextlib import nullcontext
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from nui.manager import manager
from nui.manager.routers import trades


@pytest.fixture
def captured(monkeypatch):
    calls: dict = {}

    def fake_enqueue(*, sid, action, payload, actor_sub, pg_conn):
        calls["sid"] = sid
        calls["action"] = action
        calls["payload"] = payload
        return {"command_id": 99}

    monkeypatch.setattr(trades, "enqueue_durable_command", fake_enqueue)
    monkeypatch.setattr(manager, "_pg_conn", None, raising=False)
    return calls


def _call(body):
    return trades.force_exit(sid="s8_elliotv5ho_5m_binance_nt", body=body,
                             _={"sub": "test"}, _csrf=None)


def test_non_int_tradeid_resolves_nt_position_id_to_pk(captured, monkeypatch):
    """The live 3G-A payload: {tradeid: '<nt_position_id>'} with no symbol.
    Must resolve to the PK + symbol and enqueue CLOSE_POSITION with a NUMERIC
    tradeid (not the string the resolver would reject)."""
    npid = "S8-ELLIOT-MEUSDT-PERP-1-LONG"
    monkeypatch.setattr(manager.pg_trades, "fetch_trade", lambda sid, tid: None)
    monkeypatch.setattr(
        manager.pg_trades, "fetch_trade_by_nt_position_id",
        lambda sid, ref: {"id": 11, "symbol": "ME", "nt_position_id": ref}
        if ref == npid else None,
    )

    _call({"tradeid": npid, "ordertype": "market"})

    assert captured["action"] == "CLOSE_POSITION"
    p = captured["payload"]
    assert p["tradeid"] == 11          # the PK, NUMERIC — not the nt_position_id string
    assert p["trade_row_id"] == 11
    assert p["symbol"] == "ME"


def test_unresolvable_non_int_tradeid_is_404_no_enqueue(captured, monkeypatch):
    audit = MagicMock()
    connection = MagicMock()
    monkeypatch.setattr(manager, "get_db", lambda: nullcontext(connection))
    monkeypatch.setattr(trades, "_write_audit_log", audit)
    monkeypatch.setattr(manager.pg_trades, "fetch_trade", lambda sid, tid: None)
    monkeypatch.setattr(manager.pg_trades, "fetch_trade_by_nt_position_id",
                        lambda sid, ref: None)

    with pytest.raises(HTTPException) as ei:
        _call({"tradeid": "NOPE-DOES-NOT-EXIST-1-LONG", "ordertype": "market"})
    assert ei.value.status_code == 404
    assert captured == {}, "must NOT enqueue an unresolvable close"
    audit.assert_called_once()
    assert audit.call_args.args[0] is connection
    assert audit.call_args.args[5] == "force_exit"
    assert audit.call_args.kwargs["result"] == "failed"
    connection.commit.assert_called_once_with()


def test_integer_pk_forwards_numeric_tradeid(captured, monkeypatch):
    monkeypatch.setattr(
        manager.pg_trades, "fetch_trade",
        lambda sid, tid: {"id": 7, "symbol": "BTCUSDT", "nt_position_id": "S8-BTC-1-LONG"},
    )

    _call({"tradeid": 7, "ordertype": "market"})

    p = captured["payload"]
    assert p["tradeid"] == 7
    assert p["trade_row_id"] == 7
    assert p["symbol"] == "BTCUSDT"


def test_close_all_unaffected(captured):
    _call({"tradeid": "all", "ordertype": "market"})
    assert captured["action"] == "CLOSE_ALL"


def test_fetch_by_nt_position_id_prefers_open_row(monkeypatch):
    """3G-A H1: nt_position_id is NOT unique (init-38 dedup keeps it on closed
    duplicates). The resolution SQL must prefer the OPEN row (then newest id), so
    a force_exit never resolves a closed duplicate's PK while an open row exists
    and silently no-ops on a live position."""
    from nui.manager import pg_trades

    captured_sql: dict = {}

    def fake_query(sql, params=()):
        captured_sql["sql"] = sql
        captured_sql["params"] = params
        return []

    monkeypatch.setattr(pg_trades, "_query", fake_query)
    pg_trades.fetch_trade_by_nt_position_id("s8", "S8-ELLIOT-MEUSDT-PERP-1-LONG")

    sql = " ".join(captured_sql["sql"].split())
    assert "ORDER BY (status='open') DESC, id DESC LIMIT 1" in sql
    assert captured_sql["params"] == ("s8", "S8-ELLIOT-MEUSDT-PERP-1-LONG")


def test_non_int_tradeid_with_explicit_symbol_still_resolves_pk(captured, monkeypatch):
    """Even when the dashboard now also sends the symbol (3G-A frontend), the
    endpoint still forwards the resolved PK (numeric), not the string."""
    npid = "S8-ELLIOT-MEUSDT-PERP-1-LONG"
    monkeypatch.setattr(manager.pg_trades, "fetch_trade", lambda sid, tid: None)
    monkeypatch.setattr(
        manager.pg_trades, "fetch_trade_by_nt_position_id",
        lambda sid, ref: {"id": 11, "symbol": "ME", "nt_position_id": ref},
    )

    _call({"tradeid": npid, "symbol": "ME", "ordertype": "market"})

    assert captured["payload"]["tradeid"] == 11
