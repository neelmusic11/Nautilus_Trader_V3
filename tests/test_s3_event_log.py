"""Plan 14 S3 — tests for the unified-events write helper (nui/sdk/event_log.py).

The bulk is PURE (offline, no DB): build_event_insert() is the frozen write
contract the cutover depends on. A psycopg2-guarded behavioural test round-trips a
real row through an `events`-shaped table (skips when psycopg2/PG unavailable).
"""

from __future__ import annotations

import json

import pytest

from nui.sdk.event_log import build_event_insert, log_event


# ─────────────────────────── pure: build_event_insert ───────────────────────────

def _placeholder_count(sql: str) -> int:
    # count bind sites: every '%s' (incl. the '%s::jsonb' for payload)
    return sql.count("%s")


def test_category_is_required():
    for bad in ("", None, 123, [], {}):
        with pytest.raises(ValueError):
            build_event_insert(bad)  # type: ignore[arg-type]


def test_minimal_insert_targets_events_with_defaults():
    sql, params = build_event_insert("strategy")
    assert sql.startswith("INSERT INTO events (")
    # columns: category, type, strategy_id, instrument_id, severity, payload
    assert params == ("strategy", None, None, None, None, "{}")
    assert "%s::jsonb" in sql                      # payload is cast to jsonb
    cols = [c.strip() for c in sql.split("(", 1)[1].split(")", 1)[0].split(",")]
    assert "ts" not in cols                        # ts omitted → DB DEFAULT NOW()


def test_placeholder_and_param_counts_always_align():
    # invariant across every field combination
    combos = [
        dict(),
        dict(type="TRADE_ENTRY"),
        dict(strategy_id="s4"),
        dict(instrument_id="BTCUSDT"),
        dict(severity="warn"),
        dict(payload={"a": 1}),
        dict(ts="2026-06-11T00:00:00Z"),
        dict(type="X", strategy_id="s", instrument_id="i", severity="error",
             payload={"k": "v"}, ts="2026-06-11T00:00:00Z"),
    ]
    for kw in combos:
        sql, params = build_event_insert("cat", **kw)  # type: ignore[arg-type]
        assert _placeholder_count(sql) == len(params), kw
        # column list length must equal param length too
        col_blob = sql.split("(", 1)[1].split(")", 1)[0]
        assert len(col_blob.split(",")) == len(params), kw


def test_ts_present_inserts_ts_column_after_category():
    sql, params = build_event_insert("regime", ts="2026-06-11T12:00:00Z")
    cols = [c.strip() for c in sql.split("(", 1)[1].split(")", 1)[0].split(",")]
    assert cols[0] == "category" and cols[1] == "ts"
    assert params[0] == "regime" and params[1] == "2026-06-11T12:00:00Z"


def test_ts_accepts_datetime_passthrough():
    # the preferred form (per the helper contract) — passed through for psycopg2 to adapt
    import datetime as _dt
    when = _dt.datetime(2026, 6, 11, 12, 0, tzinfo=_dt.timezone.utc)
    sql, params = build_event_insert("regime", ts=when)
    cols = [c.strip() for c in sql.split("(", 1)[1].split(")", 1)[0].split(",")]
    assert cols[1] == "ts"
    assert params[1] is when                       # not stringified — psycopg2 adapts it
    assert _placeholder_count(sql) == len(params)


def test_payload_is_json_serialized_deterministically():
    sql, params = build_event_insert("signal", payload={"b": 2, "a": 1})
    # sort_keys → deterministic, compact
    assert params[-1] == '{"a":1,"b":2}'
    assert json.loads(params[-1]) == {"a": 1, "b": 2}


def test_payload_none_becomes_empty_object():
    _, params = build_event_insert("health", payload=None)
    assert params[-1] == "{}"


def test_payload_with_non_json_types_does_not_raise():
    import datetime as _dt
    from decimal import Decimal
    sql, params = build_event_insert(
        "strategy",
        payload={"when": _dt.datetime(2026, 6, 11), "qty": Decimal("1.5")},
    )
    # default=str keeps it serializable
    decoded = json.loads(params[-1])
    assert decoded["qty"] == "1.5"
    assert "2026-06-11" in decoded["when"]


def test_full_envelope_field_mapping():
    sql, params = build_event_insert(
        "reconciliation",
        type="RECONCILIATION_EVENT",
        strategy_id="s4_ralli_v1",
        instrument_id="HUSDT",
        severity="warn",
        payload={"side": "SHORT", "qty": 3},
    )
    assert params[0] == "reconciliation"
    assert params[1] == "RECONCILIATION_EVENT"
    assert params[2] == "s4_ralli_v1"
    assert params[3] == "HUSDT"
    assert params[4] == "warn"
    assert json.loads(params[5]) == {"qty": 3, "side": "SHORT"}


# ─────────────────────────── pure: log_event fail-soft ───────────────────────────

class _FakeCursor:
    def __init__(self, recorder, raise_on_execute=False):
        self._rec = recorder
        self._raise = raise_on_execute

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params):
        self._rec["execute"] = (sql, params)
        if self._raise:
            raise RuntimeError("boom")


class _FakeConn:
    def __init__(self, raise_on_execute=False):
        self.rec: dict = {}
        self._raise = raise_on_execute
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return _FakeCursor(self.rec, self._raise)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def test_log_event_none_conn_is_false():
    assert log_event(None, "strategy") is False


def test_log_event_success_executes_and_commits():
    conn = _FakeConn()
    ok = log_event(conn, "strategy", type="TRADE_ENTRY", payload={"x": 1})
    assert ok is True
    assert conn.committed is True and conn.rolled_back is False
    sql, params = conn.rec["execute"]
    assert sql.startswith("INSERT INTO events (")
    assert params[0] == "strategy" and params[1] == "TRADE_ENTRY"


def test_log_event_failure_is_fail_soft_and_rolls_back():
    conn = _FakeConn(raise_on_execute=True)
    ok = log_event(conn, "strategy", payload={"x": 1})
    assert ok is False                       # never raises into caller
    assert conn.committed is False and conn.rolled_back is True


def test_log_event_commit_false_does_not_commit_or_rollback_on_error():
    conn = _FakeConn(raise_on_execute=True)
    ok = log_event(conn, "strategy", commit=False)
    assert ok is False
    assert conn.committed is False and conn.rolled_back is False  # caller owns the txn


# ─────────────────────── behavioural: real events-shaped table ───────────────────

def _psycopg2_and_pg():
    try:
        import psycopg2  # noqa: F401
    except Exception:
        return None
    import os
    dsn = os.environ.get("TRADING_OPS_DSN") or os.environ.get("POSTGRES_DSN")
    return dsn


@pytest.mark.skipif(_psycopg2_and_pg() is None,
                    reason="psycopg2 + a PG DSN (TRADING_OPS_DSN/POSTGRES_DSN) required")
def test_log_event_roundtrip_against_events_shaped_table():
    import psycopg2
    dsn = _psycopg2_and_pg()
    conn = psycopg2.connect(dsn)
    try:
        # throwaway TEMP table with the 43_events_unified.sql column shape; dropped on
        # connection close — never touches the real `events` table.
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TEMP TABLE events (
                    id BIGSERIAL PRIMARY KEY,
                    ts TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    category TEXT NOT NULL,
                    type TEXT,
                    strategy_id TEXT,
                    instrument_id TEXT,
                    severity TEXT,
                    payload JSONB NOT NULL DEFAULT '{}',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                ) ON COMMIT DROP
                """
            )
            # commit=False so we stay inside this txn (TEMP ON COMMIT DROP)
            assert log_event(conn, "strategy", type="TRADE_ENTRY",
                             strategy_id="s4", payload={"a": 1}, commit=False) is True
            assert log_event(conn, "regime", strategy_id="s6",
                             payload={"state": "B"}, commit=False) is True
            cur.execute("SELECT category, type, strategy_id, payload->>'a' "
                        "FROM events ORDER BY id")
            rows = cur.fetchall()
        assert rows[0][:3] == ("strategy", "TRADE_ENTRY", "s4")
        assert rows[0][3] == "1"
        assert rows[1][:3] == ("regime", None, "s6")
        conn.rollback()
    finally:
        conn.close()
