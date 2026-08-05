"""I-4 H1 — badge protective/exit orders as SAFETY in the Failed Entries panel.

The canonical signal is the NT order tag "safety" (stamped by the
Nautilus_Strategies discriminator on every hard_floor stop, reduce-only close,
and SDK force_exit/close/reduce order), threaded into order_events.tags by
migration 51. These behavioural tests cover the NT-V3 side:

  1. reports._classify_is_safety — the read-side classification, including the
     denied MARKET reduce-only close that the order_type='STOP*' proxy missed.
  2. reports.get_failed_entries — the schema-tolerant SELECT: tags column when
     present, NULL::text[] fallback on the pre-migration schema (never 500).
  3. pg_trade_writer.log_order_event — the direct/actor-less writer only
     references the tags column when tags are provided (pre-migration-safe).
"""
from __future__ import annotations

import re

import pytest

from nui.manager.routers import risk
from nui.manager.routers import reports
from nui.sdk.pg_trade_writer import PgTradeWriter


# ── 1. classification (pure) ────────────────────────────────────────────────

def test_classify_market_reduce_only_close_by_tag_is_safety():
    # The I-4 H1 gap: a denied MARKET reduce-only protective close. order_type
    # alone ('MARKET') looks like an entry; the "safety" tag is the ground truth.
    assert reports._classify_is_safety("MARKET", ["safety"]) is True


def test_classify_stop_without_tag_still_safety_via_fallback():
    # Pre-migration rows (tags NULL) must still badge hard_floor stops.
    assert reports._classify_is_safety("STOP_MARKET", None) is True


def test_classify_plain_market_entry_is_not_safety():
    # A real entry — MARKET, no safety tag — must remain a failed entry.
    assert reports._classify_is_safety("MARKET", None) is False
    assert reports._classify_is_safety("MARKET", ["cmd:abc123"]) is False


def test_classify_tag_wins_over_lowercase_order_type():
    assert reports._classify_is_safety("limit", ["hard_floor", "safety"]) is True


def test_classify_edge_cases():
    # Empty list → no tag → STOP* fallback only.
    assert reports._classify_is_safety("MARKET", []) is False
    assert reports._classify_is_safety("STOP_MARKET", []) is True
    # Case-insensitive: a casing drift in the discriminator must not down-classify.
    assert reports._classify_is_safety("MARKET", ["SAFETY"]) is True
    assert reports._classify_is_safety("MARKET", ["Safety"]) is True
    # Exact element membership, NOT substring: "safety_net" is a different tag.
    assert reports._classify_is_safety("MARKET", ["safety_net"]) is False
    assert reports._classify_is_safety("MARKET", ["presafety"]) is False


def test_safety_tag_literal_matches_cross_repo_contract():
    # I-4 H1 audit F8: the "safety" literal is duplicated in NS (hard_floor_stop.py
    # SAFETY_ORDER_TAG) and here. NS pins its side in
    # strategies/tests/test_phase_i_discriminator.py; this pins the NT-V3 side so a
    # one-sided casing/spelling drift fails CI in whichever repo drifted.
    assert reports._SAFETY_ORDER_TAG == "safety"


# ── 2. schema-tolerant SELECT ───────────────────────────────────────────────

class _Result:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _FakePgError(Exception):
    def __init__(self, msg, pgcode=None):
        super().__init__(msg)
        self.pgcode = pgcode


class _FakeDB:
    """Records every SQL string; answers the column probe + the two SELECTs."""

    def __init__(self, has_tags_col: bool, event_rows: list[dict]):
        self.has_tags_col = has_tags_col
        self.event_rows = event_rows
        self.queries: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.queries.append(sql)
        if "information_schema.columns" in sql:
            return _Result([{"c": 1}] if self.has_tags_col else [])
        if "FROM order_events" in sql:
            return _Result(self.event_rows)
        if "FROM metadata" in sql:
            return _Result([])  # empty actor→sid map
        return _Result([])


class _RiskCursor:
    def __init__(self, pool):
        self.pool = pool
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.pool.queries.append(sql)
        if "information_schema.columns" in sql:
            self.rows = [{"c": 1}] if self.pool.has_tags_col else []
        elif "FROM metadata" in sql:
            self.rows = []
        elif "FROM order_events" in sql:
            self.rows = self.pool.event_rows
        else:
            self.rows = []

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)


class _RiskConnection:
    def __init__(self, pool):
        self.pool = pool

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self, *args, **kwargs):
        return _RiskCursor(self.pool)


class _RiskPool:
    def __init__(self, *, has_tags_col: bool, event_rows: list[dict]):
        self.has_tags_col = has_tags_col
        self.event_rows = event_rows
        self.queries: list[str] = []

    def connection(self):
        return _RiskConnection(self)


@pytest.fixture(autouse=True)
def _reset_column_cache():
    # The has-tags cache is module-global; reset around every test so ordering
    # cannot leak a True result into a pre-migration-schema assertion.
    reports._order_events_has_tags_col = False
    yield
    reports._order_events_has_tags_col = False


def _patch_manager(monkeypatch, fake_db):
    import nui.manager.manager as mgr
    monkeypatch.setattr(mgr, "get_db", lambda: fake_db, raising=False)
    monkeypatch.setattr(
        mgr, "_normalize_operator_retry_symbol", lambda s: s, raising=False
    )


def test_failed_entries_selects_tags_when_column_present(monkeypatch):
    row = {
        "id": 1, "event_type": "DENIED", "strategy_id": "S8", "instrument_id": "SAHARAUSDT.BINANCE",
        "client_order_id": "O-1", "side": "SELL", "order_type": "MARKET",
        "quantity": 1.0, "avg_px": 0.0, "reason": "throttle", "ts_event": 1_000_000,
        "tags": ["safety"],
    }
    fake = _FakeDB(has_tags_col=True, event_rows=[row])
    _patch_manager(monkeypatch, fake)

    out = reports.get_failed_entries(limit=50, offset=0, hours=24)

    select = next(q for q in fake.queries if "FROM order_events" in q)
    assert re.search(r"ts_event,\s*tags\b", select), select
    assert "NULL::text[]" not in select
    assert out["entries"][0]["is_safety"] is True  # MARKET reduce-only close badged


def test_risk_rejections_selects_tags_and_classifies_safety(monkeypatch):
    import types
    import nui.manager.manager as mgr

    row = {
        "event_type": "DENIED", "strategy_id": "S8", "instrument_id": "SAHARAUSDT.BINANCE",
        "client_order_id": "O-1", "side": "SELL", "order_type": "MARKET",
        "reason": "throttle", "ts_event": 1_000_000, "created_at": None,
        "tags": ["safety"],
    }
    fake = _RiskPool(has_tags_col=True, event_rows=[row])
    monkeypatch.setattr(mgr, "_pg_conn", fake, raising=False)
    monkeypatch.setattr(mgr, "log", types.SimpleNamespace(error=lambda *a, **k: None), raising=False)

    out = risk.get_risk_rejections(strategy=None, limit=50, offset=0, _={})

    select = next(q for q in fake.queries if "FROM order_events" in q)
    assert re.search(r"created_at,\s*tags\b", select), select
    assert out["rejections"][0]["tags"] == ["safety"]
    assert out["rejections"][0]["is_safety"] is True


def test_risk_rejections_degrades_without_tags_column(monkeypatch):
    import types
    import nui.manager.manager as mgr

    row = {
        "event_type": "DENIED", "strategy_id": "S8", "instrument_id": "X.BINANCE",
        "client_order_id": "O-2", "side": "SELL", "order_type": "MARKET",
        "reason": "throttle", "ts_event": 2_000_000, "created_at": None,
        "tags": None,
    }
    fake = _RiskPool(has_tags_col=False, event_rows=[row])
    monkeypatch.setattr(mgr, "_pg_conn", fake, raising=False)
    monkeypatch.setattr(mgr, "log", types.SimpleNamespace(error=lambda *a, **k: None), raising=False)

    out = risk.get_risk_rejections(strategy=None, limit=50, offset=0, _={})

    select = next(q for q in fake.queries if "FROM order_events" in q)
    assert "NULL::text[] AS tags" in select, select
    assert out["rejections"][0]["tags"] is None
    assert out["rejections"][0]["is_safety"] is False


def test_failed_entries_degrades_when_column_absent(monkeypatch):
    # Pre-migration schema: the panel must still serve (no 500) and fall back to
    # the STOP* proxy. A MARKET denial without the column is NOT safety.
    row = {
        "id": 2, "event_type": "DENIED", "strategy_id": "S8", "instrument_id": "X.BINANCE",
        "client_order_id": "O-2", "side": "SELL", "order_type": "MARKET",
        "quantity": 1.0, "avg_px": 0.0, "reason": "throttle", "ts_event": 2_000_000,
        "tags": None,
    }
    fake = _FakeDB(has_tags_col=False, event_rows=[row])
    _patch_manager(monkeypatch, fake)

    out = reports.get_failed_entries(limit=50, offset=0, hours=24)

    select = next(q for q in fake.queries if "FROM order_events" in q)
    assert "NULL::text[] AS tags" in select, select
    assert out["entries"][0]["is_safety"] is False


class _SelfHealDB:
    """Column probe says present, but the tags-variant SELECT raises (column
    dropped under us). The reader must reset the flag, roll back, and retry on
    the NULL::text[] fallback rather than 500."""

    def __init__(self, event_rows):
        self.event_rows = event_rows
        self.queries: list[str] = []
        self.rolled_back = 0
        self._aborted = False  # models psycopg2's aborted-transaction state

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def rollback(self):
        self.rolled_back += 1
        self._aborted = False  # only rollback clears the aborted state

    def execute(self, sql, params=()):
        # R2-2: once the tags SELECT aborts the txn, EVERY later statement raises
        # until rollback() — so this test fails if the code skips the rollback
        # before its fallback retry (the rollback is load-bearing, not decorative).
        if self._aborted:
            raise RuntimeError(
                "current transaction is aborted, commands ignored until end of "
                "transaction block"
            )
        self.queries.append(sql)
        if "information_schema.columns" in sql:
            return _Result([{"c": 1}])  # probe: column "present"
        if "FROM order_events" in sql:
            if "NULL::text[] AS tags" in sql:
                return _Result(self.event_rows)  # fallback path succeeds
            self._aborted = True
            raise RuntimeError('column "tags" does not exist')  # tags variant fails
        if "FROM metadata" in sql:
            return _Result([])
        return _Result([])


def test_failed_entries_self_heals_when_tags_column_dropped(monkeypatch):
    row = {
        "id": 3, "event_type": "DENIED", "strategy_id": "S8", "instrument_id": "X.BINANCE",
        "client_order_id": "O-3", "side": "SELL", "order_type": "STOP_MARKET",
        "quantity": 1.0, "avg_px": 0.0, "reason": "x", "ts_event": 3_000_000, "tags": None,
    }
    reports._order_events_has_tags_col = True  # stale-positive after a rollback
    fake = _SelfHealDB(event_rows=[row])
    _patch_manager(monkeypatch, fake)

    out = reports.get_failed_entries(limit=50, offset=0, hours=24)

    # It retried on the fallback fragment, rolled back the aborted txn, reset the
    # cache, and returned rows (no 500).
    assert fake.rolled_back >= 1
    assert reports._order_events_has_tags_col is False
    assert any("NULL::text[] AS tags" in q for q in fake.queries)
    assert out["entries"][0]["is_safety"] is True  # STOP* fallback still classifies


def test_probe_rolls_back_on_error(monkeypatch):
    class _BoomProbe:
        def __init__(self):
            self.rolled_back = 0

        def rollback(self):
            self.rolled_back += 1

        def execute(self, sql, params=()):
            raise RuntimeError("statement timeout")

    db = _BoomProbe()
    assert reports._order_events_tags_available(db) is False
    assert db.rolled_back == 1  # aborted txn recovered so the caller's SELECT is clean


def test_failed_entries_column_probe_caches_positive(monkeypatch):
    fake = _FakeDB(has_tags_col=True, event_rows=[])
    _patch_manager(monkeypatch, fake)
    assert reports._order_events_tags_available(fake) is True
    assert reports._order_events_has_tags_col is True
    # Once cached True, no re-probe is issued.
    fake.queries.clear()
    assert reports._order_events_tags_available(fake) is True
    assert not any("information_schema" in q for q in fake.queries)


# ── 3. direct writer (pg_trade_writer.log_order_event) ──────────────────────

class _WCursor:
    def __init__(self, log):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.log.append((sql, params))


class _WConn:
    def __init__(self):
        self.log = []
        self.committed = False
        self.closed = 0  # PgTradeWriter.connected checks `not self._conn.closed`

    def cursor(self):
        return _WCursor(self.log)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass


def _writer():
    w = PgTradeWriter(strategy_id="S8", venue="BINANCE")
    w._conn = _WConn()
    return w


def test_log_order_event_omits_tags_column_when_none():
    w = _writer()
    w.log_order_event(
        event_type="DENIED", client_order_id="O-1", instrument_id="X.BINANCE",
        ts_event_ns=1, ts_init_ns=1, order_type="MARKET",
    )
    sql, params = w._conn.log[-1]
    assert "tags" not in sql
    # 22-column historical INSERT.
    assert len(params) == 22


def test_log_order_event_writes_tags_when_provided():
    w = _writer()
    w.log_order_event(
        event_type="DENIED", client_order_id="O-1", instrument_id="X.BINANCE",
        ts_event_ns=1, ts_init_ns=1, order_type="MARKET", tags=["safety"],
    )
    sql, params = w._conn.log[-1]
    assert re.search(r"ts_init,\s*tags\b", sql), sql
    assert params[-1] == ["safety"]
    assert len(params) == 23


def test_log_order_event_empty_tags_writes_null_like_bridge():
    # Audit F2: empty list must be treated as absent (→ no tags column / NULL),
    # matching the bridge's `list(order.tags) if order.tags else None` coercion.
    w = _writer()
    w.log_order_event(
        event_type="DENIED", client_order_id="O-1", instrument_id="X.BINANCE",
        ts_event_ns=1, ts_init_ns=1, order_type="MARKET", tags=[],
    )
    sql, params = w._conn.log[-1]
    assert "tags" not in sql
    assert len(params) == 22


def test_log_order_event_retries_without_tags_only_on_undefined_column_42703():
    # Audit F3: if the tags INSERT fails because the column is not applied
    # (SQLSTATE 42703), retry WITHOUT tags so the order-event row is never
    # dropped.
    class _FailTagsConn(_WConn):
        def __init__(self):
            super().__init__()
            self._aborted = False

        def rollback(self):
            self._aborted = False  # load-bearing: clears the aborted-txn state

        def cursor(self):
            outer = self

            class _C:
                def __enter__(self_):
                    return self_

                def __exit__(self_, *a):
                    return False

                def execute(self_, sql, params=()):
                    # R2-2: after the tags INSERT aborts the txn, the no-tags retry
                    # only succeeds if the code rolled back first — so this proves
                    # the rollback-before-retry is required, not incidental.
                    if outer._aborted:
                        raise RuntimeError("current transaction is aborted")
                    outer.log.append((sql, params))
                    if "tags" in sql:
                        outer._aborted = True
                        raise _FakePgError('column "tags" does not exist', pgcode="42703")

            return _C()

    w = PgTradeWriter(strategy_id="S8", venue="BINANCE")
    w._conn = _FailTagsConn()
    w.log_order_event(
        event_type="DENIED", client_order_id="O-1", instrument_id="X.BINANCE",
        ts_event_ns=1, ts_init_ns=1, order_type="MARKET", tags=["safety"],
    )
    # First attempt used tags (failed), second attempt omitted tags (persisted).
    assert any("tags" in sql for sql, _ in w._conn.log)
    last_sql, last_params = w._conn.log[-1]
    assert "tags" not in last_sql
    assert len(last_params) == 22
    assert w._conn.committed is True


def test_log_order_event_does_not_retry_without_tags_on_transient_error():
    class _TransientConn(_WConn):
        def cursor(self):
            outer = self

            class _C:
                def __enter__(self_):
                    return self_

                def __exit__(self_, *a):
                    return False

                def execute(self_, sql, params=()):
                    outer.log.append((sql, params))
                    raise _FakePgError("deadlock", pgcode="40P01")

            return _C()

    w = PgTradeWriter(strategy_id="S8", venue="BINANCE")
    w._conn = _TransientConn()
    w.log_order_event(
        event_type="DENIED", client_order_id="O-1", instrument_id="X.BINANCE",
        ts_event_ns=1, ts_init_ns=1, order_type="MARKET", tags=["safety"],
    )

    assert len(w._conn.log) == 1
    assert "tags" in w._conn.log[0][0]
