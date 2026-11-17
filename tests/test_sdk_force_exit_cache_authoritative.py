"""Behavioural gates for the UNIVERSAL cache-authoritative force_exit fix
(2026-06-21).

Root cause: NT-core's cache is in-memory (no ``cache.database``), so on a
restart positions are REBUILT from venue PositionStatusReports and re-adopted
under the VENUE PositionId (``BCHUSDT-PERP.BINANCE-LONG``);
``external_order_claims`` re-tags ``strategy_id`` but NOT ``position_id``. But
``live_trades.nt_position_id`` keeps the original open-time strategy-namespace id
(``S8-ELLIOT-BCHUSDT-PERP-1-LONG``). A reduce-only close that trusts the stored
id is then DENIED ("would increase position") because the cache has no position
under that id. Right after ANY restart, EVERY open futures position is broken.

The fix makes force_exit cache-authoritative: resolve the OPEN cache position for
this strategy whose instrument + side match the close and submit / target THAT
id. FUTURES only; SPOT keeps the stored id (NT mis-models spot side); fall back
to the stored id whenever the cache can't unambiguously resolve a match.

These tests drive the real ``NautilusUIClient`` methods against light fakes for
the NT actor/cache (the real enums/identifiers are used).
"""
from __future__ import annotations

import threading

from nautilus_trader.model.enums import OrderSide, PositionSide

import nui.sdk.client as client_mod
from nui.sdk.client import NautilusUIClient


# ── fakes ────────────────────────────────────────────────────────────────────
class _FakePosId:
    def __init__(self, value):
        self.value = value

    def __str__(self):
        return self.value


class _FakePos:
    def __init__(self, pid, instrument_id, side):
        self.id = _FakePosId(pid)
        self.instrument_id = instrument_id
        self.side = side


class _FakeInstrument:
    def __init__(self, iid):
        self.id = iid

    def make_price(self, p):  # only used by the limit branch
        return p


class _FakeCache:
    def __init__(self, positions=None, instruments=None):
        self._positions = list(positions or [])
        self._instruments = list(instruments or [])

    def positions_open(self, strategy_id=None):
        return list(self._positions)

    def instruments(self):
        return list(self._instruments)

    def instrument(self, iid):
        for i in self._instruments:
            if str(i.id) == str(iid):
                return i
        return None


class _FakeOrderFactory:
    def market(self, **kwargs):
        return {"kind": "market", **kwargs}

    def limit(self, **kwargs):
        return {"kind": "limit", **kwargs}


class _FakeActor:
    def __init__(self, cache, sid="S8-ELLIOT"):
        self.cache = cache
        self.id = sid
        self.order_factory = _FakeOrderFactory()
        self.submitted = []

    def submit_order(self, order, position_id=None, params=None):
        self.submitted.append((order, position_id, params))


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _FakeConn:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, sql, params=()):
        return _FakeResult(self._rows)

    def commit(self):
        pass


def _client(positions, *, instruments=None, sid="S8-ELLIOT", rows=None):
    c = NautilusUIClient.__new__(NautilusUIClient)
    c.strategy_id = "S8"
    c._lock = threading.Lock()
    c.log = lambda *a, **k: None
    c._actor = _FakeActor(_FakeCache(positions, instruments), sid=sid)
    if rows is not None:
        conn = _FakeConn(rows)
        c._conn = lambda: conn
    return c


PERP = "BCHUSDT-PERP.BINANCE"
STORED_LONG = "S8-ELLIOT-BCHUSDT-PERP-1-LONG"
VENUE_LONG = "BCHUSDT-PERP.BINANCE-LONG"


# ── _resolve_live_cache_position_id ──────────────────────────────────────────
def test_helper_futures_readopted_returns_cache_id():
    """The core fix: stored (open-time) id ≠ cache id → return the live cache id."""
    pos = _FakePos(VENUE_LONG, PERP, PositionSide.LONG)
    c = _client([pos])
    assert c._resolve_live_cache_position_id(PERP, OrderSide.SELL, STORED_LONG) == VENUE_LONG


def test_helper_spot_always_keeps_stored_id():
    """Spot keeps the stored id even when a matching cache position exists — NT
    mis-models spot side, so the cache id must NOT be trusted on spot."""
    spot = "BTCUSDT.BINANCE"
    pos = _FakePos("BTCUSDT.BINANCE-LONG", spot, PositionSide.LONG)
    c = _client([pos])
    assert c._resolve_live_cache_position_id(spot, OrderSide.SELL, "S11-DCA-1") == "S11-DCA-1"


def test_helper_in_session_stored_present_returns_stored():
    """In-session open: the stored id IS still a live cache position → use it
    as-is (no behaviour change on the working path)."""
    pos = _FakePos(STORED_LONG, PERP, PositionSide.LONG)
    c = _client([pos])
    assert c._resolve_live_cache_position_id(PERP, OrderSide.SELL, STORED_LONG) == STORED_LONG


def test_helper_no_cache_match_falls_back_to_stored():
    """Cache has no matching open position yet (not reconciled) → stored id."""
    c = _client([])
    assert c._resolve_live_cache_position_id(PERP, OrderSide.SELL, STORED_LONG) == STORED_LONG


def test_helper_ambiguous_same_side_falls_back_to_stored():
    """Two same-side open positions on the instrument and the stored id is among
    NEITHER → cannot disambiguate → stored id (preserve existing fail-mode)."""
    p1 = _FakePos(VENUE_LONG, PERP, PositionSide.LONG)
    p2 = _FakePos("S8-ELLIOT-BCHUSDT-PERP-2-LONG", PERP, PositionSide.LONG)
    c = _client([p1, p2])
    assert c._resolve_live_cache_position_id(PERP, OrderSide.SELL, "STALE-X") == "STALE-X"


def test_helper_short_side_matches_short_position():
    eth = "ETHUSDT-PERP.BINANCE"
    pos = _FakePos("ETHUSDT-PERP.BINANCE-SHORT", eth, PositionSide.SHORT)
    c = _client([pos])
    assert c._resolve_live_cache_position_id(eth, OrderSide.BUY, "S6-AT-ETH-1-SHORT") \
        == "ETHUSDT-PERP.BINANCE-SHORT"


def test_helper_ignores_opposite_side_position():
    """Closing a SHORT (BUY) when only a LONG exists → no match → stored id (must
    NOT close the wrong-side sibling in a hedging book)."""
    long_pos = _FakePos(VENUE_LONG, PERP, PositionSide.LONG)
    c = _client([long_pos])
    assert c._resolve_live_cache_position_id(PERP, OrderSide.BUY, "STORED-SHORT") == "STORED-SHORT"


def test_helper_no_actor_returns_stored():
    c = NautilusUIClient.__new__(NautilusUIClient)
    c._actor = None
    assert c._resolve_live_cache_position_id(PERP, OrderSide.SELL, STORED_LONG) == STORED_LONG


# ── resolve_force_exit_targets → cache ids (projection / 3G-D cancel alignment) ─
def test_resolve_single_target_returns_cache_id(monkeypatch):
    pos = _FakePos(VENUE_LONG, PERP, PositionSide.LONG)
    c = _client([pos])
    monkeypatch.setattr(c, "_lookup_pg_open_trade", lambda t, **kw: {
        "nt_position_id": STORED_LONG, "instrument_id": PERP, "pos_dir": 1,
    })
    assert c.resolve_force_exit_targets({"tradeid": 3}) == [VENUE_LONG]


def test_resolve_all_targets_return_cache_ids():
    pos = _FakePos(VENUE_LONG, PERP, PositionSide.LONG)
    inst = _FakeInstrument(PERP)
    c = _client([pos], instruments=[inst], rows=[
        {"nt_position_id": STORED_LONG, "symbol": "BCHUSDT", "pos_dir": 1},
    ])
    assert c.resolve_force_exit_targets({"tradeid": "all"}) == [VENUE_LONG]


def test_resolve_single_spot_keeps_stored_id(monkeypatch):
    spot = "BTCUSDT.BINANCE"
    pos = _FakePos("BTCUSDT.BINANCE-LONG", spot, PositionSide.LONG)
    c = _client([pos])
    monkeypatch.setattr(c, "_lookup_pg_open_trade", lambda t, **kw: {
        "nt_position_id": "S11-DCA-BTC-1", "instrument_id": spot, "pos_dir": 1,
    })
    assert c.resolve_force_exit_targets({"tradeid": 7}) == ["S11-DCA-BTC-1"]


# ── _submit_close_via_pg submits under the resolved id ───────────────────────
def test_submit_close_uses_cache_id_for_futures(monkeypatch):
    monkeypatch.setattr(client_mod, "quantize_qty_to_step", lambda *a, **k: 5.0)
    pos = _FakePos(VENUE_LONG, PERP, PositionSide.LONG)
    inst = _FakeInstrument(PERP)
    c = _client([pos], instruments=[inst])
    pg_row = {
        "nt_position_id": STORED_LONG, "instrument_id": PERP, "symbol": "BCHUSDT",
        "qty": 5.0, "pos_dir": 1, "entry_price": 100.0,
    }
    c._submit_close_via_pg(pg_row, fraction=1.0, reduce_only=True,
                           order_type="market", command_id=3)
    assert len(c._actor.submitted) == 1
    _order, position_id, params = c._actor.submitted[0]
    assert str(position_id) == VENUE_LONG  # closed under the LIVE cache id
    assert _order["tags"] == ["safety", "cmd:3"]
    assert params == {"accounting": {"classification": "EXIT_REDUCE"}}


def test_submit_close_keeps_stored_id_for_spot(monkeypatch):
    monkeypatch.setattr(client_mod, "quantize_qty_to_step", lambda *a, **k: 5.0)
    spot = "BTCUSDT.BINANCE"
    pos = _FakePos("BTCUSDT.BINANCE-LONG", spot, PositionSide.LONG)
    inst = _FakeInstrument(spot)
    c = _client([pos], instruments=[inst])
    pg_row = {
        "nt_position_id": "S11-DCA-BTC-1", "instrument_id": spot, "symbol": "BTCUSDT",
        "qty": 5.0, "pos_dir": 1, "entry_price": 100.0,
    }
    c._submit_close_via_pg(pg_row, fraction=1.0, reduce_only=True,
                           order_type="market", command_id=4)
    _order, position_id, params = c._actor.submitted[0]
    assert str(position_id) == "S11-DCA-BTC-1"  # spot keeps the stored id
    assert _order["tags"] == ["safety", "cmd:4"]
    assert params == {"accounting": {"classification": "EXIT_REDUCE"}}
