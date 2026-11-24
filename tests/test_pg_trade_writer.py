import re

import pytest

from nui.sdk.pg_trade_writer import PgTradeWriter

# Match an UPDATE that assigns to the `qty` column directly, while permitting
# similarly-named columns like `filled_qty`. Looks for `SET ... qty =` with a
# word boundary before `qty` and any non-`;` chars in between.
QTY_SET_PATTERN = re.compile(r"\bSET\b[^;]*\bqty\b\s*=", re.IGNORECASE)


def _assert_exact_one_opening_identity(sql: str) -> None:
    normalized = " ".join(sql.lower().split())
    assert "with exact_target as" in normalized
    assert "nullif(btrim(opening_order_id), '') is not null" in normalized
    assert "having count(*) = 1" in normalized
    assert "where id = (select id from exact_target)" in normalized


class _FakeCursor:
    def __init__(self, log):
        self.log = log
        self.rowcount = 1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=()):
        self.log.append((sql, params))
        if "SELECT COUNT(*)" in sql:
            self.rowcount = 0
        else:
            self.rowcount = 1

    def fetchone(self):
        return (0,)


class _FakeConn:
    def __init__(self):
        self.closed = 0
        self.executed = []
        self.committed = False

    def cursor(self):
        return _FakeCursor(self.executed)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass


def test_update_open_upnl_does_not_mutate_qty():
    writer = PgTradeWriter(strategy_id="S11", venue="BINANCE")
    writer._conn = _FakeConn()

    writer.update_open_upnl(
        [
            {
                "nt_position_id": "API3USDT.BINANCE-S11-000",
                "current_price": 0.3498,
                "upnl_usdt": -12.5,
                "account_id": "BINANCE-SPOT-master",
                "declared_position_mode": "NETTING",
                "position_mode_source": "runner_config",
                "instrument_id": "API3USDT.BINANCE",
                "nt_strategy_id": "Newstrategy4dcaCTL_NTStrategy-N4",
            },
        ],
    )

    assert writer._conn.committed is True
    update_sqls = [
        sql for sql, _params in writer._conn.executed
        if "update live_trades" in sql.lower()
    ]
    assert update_sqls, "expected at least one UPDATE statement"
    for sql in update_sqls:
        assert not QTY_SET_PATTERN.search(sql), f"UPDATE must not assign qty: {sql}"
        for predicate in (
            "strategy_id = %s",
            "venue = %s",
            "account_id = %s",
            "declared_position_mode = %s",
            "position_mode_source = %s",
            "instrument_id = %s",
            "nt_strategy_id = %s",
            "nt_position_id = %s",
        ):
            assert predicate in sql


def test_update_open_upnl_rejects_legacy_incomplete_tuple():
    writer = PgTradeWriter(strategy_id="S11", venue="BINANCE")
    writer._conn = _FakeConn()

    writer.update_open_upnl(
        [("COLLIDING-PID", 0.3498, -12.5, "API3", "long")],
    )

    assert writer._conn.executed == []


class _IdempotentOpenCursor:
    def __init__(self):
        self.calls = []
        self.rowcount = 1
        self._fetches = iter([(777,), None])

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))

    def fetchone(self):
        return next(self._fetches)


class _IdempotentOpenConn:
    def __init__(self):
        self.closed = 0
        self.cursor_obj = _IdempotentOpenCursor()
        self.committed = False

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.committed = True

    def rollback(self):
        raise AssertionError("rollback should not be called")


def test_log_trade_open_incomplete_identity_does_not_adopt_by_bare_position_id():
    writer = PgTradeWriter(strategy_id="at-v11-ho", venue="BINANCE")
    writer._conn = _CaptureConn(fetches=[(777,)])

    pg_id = writer.log_trade_open(
        symbol="BTC",
        direction="long",
        entry_price=100.0,
        qty=1.0,
        entry_time_ns=1_700_000_000_000_000_000,
        strategy_version="test",
        month_key="2026-05",
        theta=0.0,
        alpha=0.0,
        l_val=0.0,
        is_sharpe=0.0,
        weight=0.0,
        dry_run=False,
        nt_position_id="ATV11-BTC-1700000000123-LONG",
    )

    assert pg_id == 777
    assert writer._conn.committed is True
    assert len(writer._conn.cursor_obj.calls) == 2
    lock_sql, lock_params = writer._conn.cursor_obj.calls[0]
    insert_sql, insert_params = writer._conn.cursor_obj.calls[1]
    assert "pg_advisory_xact_lock" in lock_sql
    assert lock_params == (
        "at-v11-ho:BINANCE:::ATV11-BTC-1700000000123-LONG",
    )
    assert "INSERT INTO live_trades" in insert_sql
    assert "ON CONFLICT DO NOTHING" in insert_sql
    assert "ATV11-BTC-1700000000123-LONG" in insert_params
    assert not any(
        "FROM live_trades" in sql and "nt_position_id = %s" in sql
        for sql, _params in writer._conn.cursor_obj.calls
    )


def test_log_trade_open_never_backfills_opening_order_identity_on_retry():
    """A coarse same-position retry must not mutate immutable identity."""
    writer = PgTradeWriter(strategy_id="s8_elliotv5ho_5m_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn(fetches=[(777,)])

    pg_id = writer.log_trade_open(
        nt_position_id="S8-ELLIOT-CHZUSDT-PERP-1-LONG",
        opening_order_id="O-20260715-094500-NT-S8-3",
        **_open_kwargs(symbol="CHZUSDT-PERP"),
    )

    assert pg_id == 777
    identity_updates = [
        (sql, params) for sql, params in writer._conn.cursor_obj.calls
        if "UPDATE live_trades" in sql
        and "opening_order_id" in sql
    ]
    assert identity_updates == []
    assert writer._conn.rolled_back is False


# ─────────────────────────────────────────────────────────────────────────
# P7-D-1 SDK-boundary symbol normalisation tests.
#
# Bug class: pre-fix log_trade_open / log_trade_close / update_open_upnl /
# ensure_open_row_completeness wrote / matched on whatever string the caller
# passed for `symbol`. Strategies passing venue-form (`BUSDT-PERP`,
# `1000PEPEUSDT`) created paired duplicate live_trades rows alongside the
# bridge's bare-form INSERTs (`B`, `PEPE`). See fleet-audit-sweep handover
# §3.0 + §3.1 P7-D row + project_telegram_killswitch_incident_2026_06_04.md
# §11.4 P6 forensic record.
#
# These tests assert the SDK normalises every public-method `symbol`
# parameter to the bare logical form, regardless of caller-supplied form.
# Behavioural (drive the public method, capture SQL+params), NOT AST-only.
# ─────────────────────────────────────────────────────────────────────────


class _CaptureCursor:
    """Capture-everything stub. Default mode: INSERT RETURNING returns
    (123,) directly — the happy path. Sub-tests that need to exercise the
    race-recovery branch (ON CONFLICT DO NOTHING) override `_fetches`."""

    def __init__(self, fetches=None):
        self.calls = []
        self.rowcount = 1
        # Happy-path default: log_trade_open with no nt_position_id skips
        # the advisory-lock SELECT entirely; first fetch is the INSERT
        # RETURNING which yields the new row id.
        if fetches is None:
            fetches = [(123,)]
        self._fetches = iter(fetches)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))

    def fetchone(self):
        try:
            return next(self._fetches)
        except StopIteration:
            return None


class _CaptureConn:
    def __init__(self, fetches=None):
        self.closed = 0
        self.cursor_obj = _CaptureCursor(fetches=fetches)
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.committed = True

    def rollback(self):
        # F7 audit fix: do NOT raise here. Pre-fix this raised AssertionError
        # which the SDK's outer `try/except: pass` silently swallowed,
        # masking exceptions in race-recovery paths. Now we just record.
        self.rolled_back = True


def _open_kwargs(symbol):
    return dict(
        symbol=symbol,
        direction="long",
        entry_price=100.0,
        qty=1.0,
        entry_time_ns=1_700_000_000_000_000_000,
        strategy_version="test",
        month_key="2026-05",
        theta=0.0,
        alpha=0.0,
        l_val=0.0,
        is_sharpe=0.0,
        weight=0.0,
        dry_run=False,
    )


def _insert_params_from_calls(calls):
    """Return the params of the first INSERT INTO live_trades call."""
    for sql, params in calls:
        if "INSERT INTO live_trades" in sql:
            return params
    raise AssertionError(
        "no INSERT INTO live_trades captured; calls were:\n  "
        + "\n  ".join(sql[:80] for sql, _ in calls)
    )


def test_log_trade_open_inserts_the_complete_identity_tuple_initially():
    writer = PgTradeWriter(strategy_id="s8_elliotv5ho_5m_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn(fetches=[None, (123,)])

    writer.log_trade_open(
        nt_position_id="ElliotV5HO_NT-S8-ETH-LONG",
        opening_order_id="O-20261012-120000-NT-S8-1",
        account_id="BINANCE-001",
        declared_position_mode="HEDGING",
        position_mode_source="runner_config",
        instrument_id="ETHUSDT-PERP.BINANCE",
        nt_strategy_id="ElliotV5HO_NT-S8",
        **_open_kwargs(symbol="ETHUSDT-PERP"),
    )

    insert_sql, insert_params = next(
        (sql, params)
        for sql, params in writer._conn.cursor_obj.calls
        if "INSERT INTO live_trades" in sql
    )
    for column in (
        "account_id",
        "declared_position_mode",
        "position_mode_source",
        "instrument_id",
        "nt_strategy_id",
        "nt_position_id",
        "opening_order_id",
    ):
        assert column in insert_sql
    for value in (
        "BINANCE-001",
        "HEDGING",
        "runner_config",
        "ETHUSDT-PERP.BINANCE",
        "ElliotV5HO_NT-S8",
        "ElliotV5HO_NT-S8-ETH-LONG",
        "O-20261012-120000-NT-S8-1",
    ):
        assert value in insert_params


def test_log_trade_open_complete_conflict_requeries_exact_identity_scope():
    writer = PgTradeWriter(strategy_id="s8_elliotv5ho_5m_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn(fetches=[None, None, (456,)])

    pg_id = writer.log_trade_open(
        nt_position_id="ElliotV5HO_NT-S8-ETH-LONG",
        opening_order_id="O-20261012-120000-NT-S8-1",
        account_id="BINANCE-001",
        declared_position_mode="HEDGING",
        position_mode_source="runner_config",
        instrument_id="ETHUSDT-PERP.BINANCE",
        nt_strategy_id="ElliotV5HO_NT-S8",
        **_open_kwargs(symbol="ETHUSDT-PERP"),
    )

    assert pg_id == 456
    insert_sql = next(
        sql for sql, _params in writer._conn.cursor_obj.calls
        if "INSERT INTO live_trades" in sql
    )
    assert "ON CONFLICT DO NOTHING" in insert_sql
    assert "ON CONFLICT (strategy_id, symbol, pos_dir)" not in insert_sql
    exact_sql, exact_params = writer._conn.cursor_obj.calls[-1]
    for predicate in (
        "venue = %s",
        "account_id = %s",
        "declared_position_mode = %s",
        "position_mode_source = %s",
        "nt_position_id = %s",
        "opening_order_id = %s",
        "instrument_id = %s",
        "nt_strategy_id = %s",
    ):
        assert predicate in exact_sql
    assert exact_params == (
        "s8_elliotv5ho_5m_binance_nt",
        "BINANCE",
        "BINANCE-001",
        "HEDGING",
        "runner_config",
        "ElliotV5HO_NT-S8-ETH-LONG",
        "O-20261012-120000-NT-S8-1",
        "ETHUSDT-PERP.BINANCE",
        "ElliotV5HO_NT-S8",
    )


@pytest.mark.parametrize("mode", ("", "UNKNOWN", "hedging"))
def test_log_trade_open_quarantines_unapproved_declared_modes(mode):
    writer = PgTradeWriter(strategy_id="s8_elliotv5ho_5m_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn(fetches=[None, None, (456, None)])

    writer.log_trade_open(
        nt_position_id="ElliotV5HO_NT-S8-ETH-LONG",
        opening_order_id="O-20261012-120000-NT-S8-1",
        account_id="BINANCE-001",
        declared_position_mode=mode,
        position_mode_source="runner_config",
        instrument_id="ETHUSDT-PERP.BINANCE",
        nt_strategy_id="ElliotV5HO_NT-S8",
        **_open_kwargs(symbol="ETHUSDT-PERP"),
    )

    first_lookup_sql = writer._conn.cursor_obj.calls[1][0]
    assert "declared_position_mode = %s" not in first_lookup_sql
    conflict_lookup_sql = writer._conn.cursor_obj.calls[-1][0]
    assert "account_id IS NOT DISTINCT FROM %s" in conflict_lookup_sql


def test_log_trade_open_normalises_venue_form_symbol_to_bare_form():
    """Venue-form `BUSDT-PERP` must be written as bare `B` to live_trades.

    Happy-path: INSERT RETURNING yields a real id; no race-recovery SELECT
    fires. Per F7 audit, the prior version of this test inadvertently
    exercised the race-recovery branch by feeding None as the first fetch.
    """
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn()  # default fetches=[(123,)]

    pg_id = writer.log_trade_open(**_open_kwargs(symbol="BUSDT-PERP"))

    params = _insert_params_from_calls(writer._conn.cursor_obj.calls)
    # INSERT param tuple shape: (strategy_id, symbol, venue, side, pos_dir,
    #   entry_price, qty, entry_ts, entry_ts_ns, nt_position_id, direction,
    #   entry_tag, stake_amount, reason, fee_pct, venue_order_id, trade_id,
    #   opening_order_id)
    assert params[1] == "B", (
        f"venue-form BUSDT-PERP must normalise to bare 'B'; got {params[1]!r}"
    )
    # Happy-path: INSERT RETURNING returned id; race-recovery did not fire.
    assert pg_id == 123
    assert writer._conn.rolled_back is False
    select_calls = [
        sql for sql, _ in writer._conn.cursor_obj.calls
        if sql.strip().upper().startswith("SELECT")
    ]
    assert select_calls == [], (
        f"happy-path must not fire a recovery SELECT; got: {select_calls}"
    )


def test_log_trade_open_normalises_bare_form_symbol_idempotently():
    """Bare-form `B` must remain `B` — normalisation is idempotent."""
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn()

    writer.log_trade_open(**_open_kwargs(symbol="B"))

    params = _insert_params_from_calls(writer._conn.cursor_obj.calls)
    assert params[1] == "B"
    assert writer._conn.rolled_back is False  # R3-4


def test_log_trade_open_normalises_1000_prefix_venue_symbol():
    """1000-prefix venue ticker `1000PEPEUSDT` collapses to logical `PEPE`.

    Coverage of the leveraged-ticker class: Binance lists `1000PEPEUSDT` to
    keep tick size sane; strategies trade in `PEPE` logical units. live_trades
    must reflect the logical name."""
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn()

    writer.log_trade_open(**_open_kwargs(symbol="1000PEPEUSDT"))

    params = _insert_params_from_calls(writer._conn.cursor_obj.calls)
    assert params[1] == "PEPE"
    assert writer._conn.rolled_back is False  # R3-4


def test_log_trade_open_normalises_1m_prefix_venue_symbol():
    """F14 audit: 1M-prefix leveraged ticker `1MBABYDOGEUSDT` collapses to
    logical `BABYDOGE`. Locks the SDK-fallback behaviour for the next time
    Binance lists a 1M-prefix ticker."""
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn()

    writer.log_trade_open(**_open_kwargs(symbol="1MBABYDOGEUSDT"))

    params = _insert_params_from_calls(writer._conn.cursor_obj.calls)
    assert params[1] == "BABYDOGE", (
        f"1MBABYDOGEUSDT must normalise to 'BABYDOGE'; got {params[1]!r}"
    )
    assert writer._conn.rolled_back is False  # R3-4


def test_log_trade_open_normalises_dotted_instrument_id_form():
    """F13 audit: NT instrument_id often takes the form `B.BINANCE-PERP`
    when a venue suffix is concatenated. The canonical normaliser splits
    on `.` first, then `-`, then strips `USDT`. Lock the contract for the
    full venue-suffixed form."""
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn()

    writer.log_trade_open(**_open_kwargs(symbol="B.BINANCE-PERP"))

    params = _insert_params_from_calls(writer._conn.cursor_obj.calls)
    assert params[1] == "B", (
        f"dotted instrument_id `B.BINANCE-PERP` must normalise to 'B'; "
        f"got {params[1]!r}"
    )
    assert writer._conn.rolled_back is False  # R3-4


def test_log_trade_open_race_recovery_rejects_null_pid_row():
    """A legacy conflict cannot authorize a cache-position-id backfill.

    Fetch sequence — each fetchone() consumes one item, regardless of
    how many `cur.execute()` calls happened in between (the advisory_lock
    execute does NOT fetch). The three consumers, in order, are:
      consumer 1 — existing-pid SELECT.fetchone() → None (no prior row
                   matches caller's pid).
      consumer 2 — INSERT RETURNING.fetchone() → None (conflict fired;
                   row was inserted by bridge with same
                   (strategy_id, symbol, pos_dir)).
      consumer 3 — race-recovery SELECT.fetchone() → (456, None)
                   (bridge-row id + NULL pid).
    """
    fetches = [None, None, (456, None)]
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn(fetches=fetches)

    pg_id = writer.log_trade_open(
        nt_position_id="S4-B-1-LONG",
        **_open_kwargs(symbol="BUSDT-PERP"),
    )

    assert pg_id is None
    assert writer._conn.rolled_back is False, (
        "identity mismatch is a clean fail-closed outcome"
    )
    backfill_updates = [
        (sql, params) for sql, params in writer._conn.cursor_obj.calls
        if "UPDATE live_trades" in sql
        and "SET nt_position_id = %s" in sql
    ]
    assert backfill_updates == []


def test_log_trade_open_race_recovery_returns_null_when_pid_mismatch():
    """F2 audit: when ON CONFLICT fires AND the winning row has a DIFFERENT
    populated pid, the SDK refuses to hand the caller a mismatched id —
    returns None and logs RECONCILE_NEEDED. This is the most dangerous
    pre-fix scenario: returning the wrong row id, then either (a)
    fill_handlers.log_trade_close (by SDK-pid) matches 0 rows and the row
    never drains, or (b) the legacy (symbol, entry_ts) close fallback
    matches the WRONG row and closes someone else's trade.

    Fetch sequence — three fetchone() consumers (advisory_lock does not
    fetch):
      consumer 1 — existing-pid SELECT.fetchone() → None
      consumer 2 — INSERT RETURNING.fetchone() → None (conflict)
      consumer 3 — race-recovery SELECT.fetchone() → (789, "OTHER-PID-XYZ")
                   (mismatch)
    """
    fetches = [None, None, (789, "OTHER-PID-XYZ")]
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn(fetches=fetches)

    pg_id = writer.log_trade_open(
        nt_position_id="S4-B-1-LONG",
        **_open_kwargs(symbol="BUSDT-PERP"),
    )

    assert pg_id is None, (
        f"F2 contract: pid mismatch must return None to avoid handing "
        f"caller a mismatched trade_row_id; got {pg_id!r}"
    )
    # R2-F8: mismatch path is a clean log-and-return; no exception was
    # raised, so rollback must not fire.
    assert writer._conn.rolled_back is False, (
        "RECONCILE_NEEDED path must not roll back; rollback indicates "
        "an unhandled exception in the recovery branch"
    )
    # No pid-backfill UPDATE should fire on mismatch.
    backfill_updates = [
        sql for sql, _ in writer._conn.cursor_obj.calls
        if "UPDATE live_trades" in sql
        and "SET nt_position_id = %s" in sql
    ]
    assert backfill_updates == [], (
        f"F2 contract: no backfill UPDATE on pid mismatch; "
        f"got: {backfill_updates}"
    )


class _ProgrammableCursor:
    """Cursor whose execute() can be programmed to raise on a specific
    SQL substring OR to return a specific rowcount for a specific SQL
    substring. Used by R3-1 / R3-5 tests."""

    def __init__(self, fetches=None, rowcounts=None, raises=None):
        self.calls = []
        # rowcounts: list of (sql_substring, rowcount); first-match wins.
        self._rowcounts_map = rowcounts or []
        # raises: list of (sql_substring, exc); first-match raises.
        self._raises_map = raises or []
        if fetches is None:
            fetches = []
        self._fetches = iter(fetches)
        self.rowcount = 1  # default for unmatched statements

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        for needle, exc in self._raises_map:
            if needle in sql:
                raise exc
        for needle, rc in self._rowcounts_map:
            if needle in sql:
                self.rowcount = rc
                return
        self.rowcount = 1  # reset for the next statement

    def fetchone(self):
        try:
            return next(self._fetches)
        except StopIteration:
            return None


class _ProgrammableConn:
    def __init__(self, fetches=None, rowcounts=None, raises=None):
        self.closed = 0
        self.cursor_obj = _ProgrammableCursor(
            fetches=fetches, rowcounts=rowcounts, raises=raises,
        )
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def test_log_trade_open_race_recovery_legacy_caller_rejects_bridge_pid():
    """R3-3 test-gap fix: covers the R2-F2 B4 branch — SDK caller passes
    no nt_position_id, existing row has a populated pid (e.g. bridge or
    another writer set it). SDK adopts the row id; logs the legacy-path
    info; no backfill UPDATE fires."""
    # Fetches (no advisory lock since no nt_position_id):
    #   consumer 1 — INSERT RETURNING → None (conflict)
    #   consumer 2 — race-recovery SELECT → (789, "BRIDGE-PID")
    fetches = [None, (789, "BRIDGE-PID")]
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn(fetches=fetches)

    pg_id = writer.log_trade_open(**_open_kwargs(symbol="BUSDT-PERP"))

    assert pg_id is None
    # No backfill UPDATE — the row already has a pid.
    backfill_updates = [
        sql for sql, _ in writer._conn.cursor_obj.calls
        if "UPDATE live_trades" in sql
        and "SET nt_position_id = %s" in sql
    ]
    assert backfill_updates == [], (
        f"B4 contract: no backfill UPDATE; got: {backfill_updates}"
    )
    assert writer._conn.rolled_back is False


def test_log_trade_open_race_recovery_never_attempts_identity_update():
    """R3-1 contract: if the race-recovery backfill UPDATE matches 0
    rows (the row closed between SELECT and UPDATE), the SDK must NOT
    return the (now-closed) row's id — that would hand the caller a
    `trade_row_id` pointing at a closed row, breaking subsequent close
    matching."""
    # SDK passes nt_position_id; row exists with NULL pid; backfill UPDATE
    # matches 0 rows (status='open' filter excludes the now-closed row).
    fetches = [None, None, (456, None)]
    rowcounts = [("SET nt_position_id", 0)]
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _ProgrammableConn(fetches=fetches, rowcounts=rowcounts)

    pg_id = writer.log_trade_open(
        nt_position_id="S4-B-1-LONG",
        **_open_kwargs(symbol="BUSDT-PERP"),
    )

    assert pg_id is None, (
        f"R3-1 contract: rowcount=0 backfill must return None to avoid "
        f"handing caller a closed row's id; got {pg_id!r}"
    )
    backfill_updates = [
        sql for sql, _ in writer._conn.cursor_obj.calls
        if "UPDATE live_trades" in sql
        and "SET nt_position_id = %s" in sql
    ]
    assert backfill_updates == []
    # No rollback (clean log-and-return path, not exception path).
    assert writer._conn.rolled_back is False


def test_log_trade_open_race_recovery_has_no_identity_update_failure_path():
    """R3-5 mutant-resistant test for R2-F1 contract: if the backfill
    UPDATE itself raises (e.g. deadlock, statement_timeout), pg_id must
    NOT be set to existing_id. This locks the post-R2-F1 fix's ordering
    so a future refactor that puts `pg_id = existing_id` BEFORE
    `cur.execute(UPDATE)` would fail this test."""
    fetches = [None, None, (456, None)]
    raises = [("SET nt_position_id", RuntimeError("simulated deadlock"))]
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _ProgrammableConn(fetches=fetches, raises=raises)

    pg_id = writer.log_trade_open(
        nt_position_id="S4-B-1-LONG",
        **_open_kwargs(symbol="BUSDT-PERP"),
    )

    assert pg_id is None, (
        f"R2-F1 contract: UPDATE raise must leave pg_id None; got {pg_id!r}"
    )
    assert writer._conn.rolled_back is False
    assert not any(
        "SET nt_position_id" in sql
        for sql, _params in writer._conn.cursor_obj.calls
    )


def test_log_trade_open_empty_symbol_rejected_after_normalisation():
    """F6 audit: empty/whitespace/dot-only symbol normalises to '' — must
    NOT INSERT a sentinel row. Catches the case where a None-ish caller
    arg slips past Python's type hints."""
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn()

    pg_id = writer.log_trade_open(**_open_kwargs(symbol="."))

    assert pg_id is None, (
        f"empty-after-normalisation symbol must return None; got {pg_id!r}"
    )
    inserts = [
        sql for sql, _ in writer._conn.cursor_obj.calls
        if "INSERT INTO live_trades" in sql
    ]
    assert inserts == [], (
        f"empty symbol must not INSERT; captured: {inserts}"
    )


def test_log_trade_close_never_uses_null_pid_fallback():
    """An identity-incomplete legacy row remains quarantined on close."""

    class _NullPidCursor:
        def __init__(self):
            self.calls = []
            self._rowcounts = iter([0, None, 1])
            self.rowcount = 0
            self._fetches = iter([(1,)])

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, sql, params=()):
            self.calls.append((sql, params))
            try:
                rc = next(self._rowcounts)
                if rc is not None:
                    self.rowcount = rc
            except StopIteration:
                pass

        def fetchone(self):
            try:
                return next(self._fetches)
            except StopIteration:
                return None

    class _NullPidConn:
        def __init__(self):
            self.closed = 0
            self.cursor_obj = _NullPidCursor()
            self.committed = False

        def cursor(self):
            return self.cursor_obj

        def commit(self):
            self.committed = True

        def rollback(self):
            pass

    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _NullPidConn()

    writer.log_trade_close(
        symbol="MAGMAUSDT-PERP",
        entry_time_ns=1_700_000_000_000_000_000,
        exit_price=110.0,
        exit_time_ns=1_700_000_900_000_000_000,
        exit_reason="take_profit",
        pnl_pct=0.10,
        # NO nt_position_id — exercises both legacy paths.
    )

    assert writer._conn.cursor_obj.calls == []


def test_log_trade_close_refuses_incomplete_legacy_scope():
    """A close without the immutable broker tuple must not mutate a row."""

    class _CloseCursor(_FakeCursor):
        def __init__(self):
            super().__init__(log=[])

        def execute(self, sql, params=()):
            self.log.append((sql, params))
            # First UPDATE (nt_position_id match) — pre-set rowcount=0 so the
            # symbol-based fallback UPDATE fires. Since we pass no
            # nt_position_id, that path is skipped entirely. Default rowcount
            # behaviour (1 for UPDATEs) means the (symbol, entry_ts) UPDATE
            # captures + then rowcount=1 stops the NULL-pid fallback.

    class _CloseConn:
        def __init__(self):
            self.closed = 0
            self.cursor_obj = _CloseCursor()
            self.committed = False

        def cursor(self):
            return self.cursor_obj

        def commit(self):
            self.committed = True

        def rollback(self):
            pass

    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _CloseConn()

    writer.log_trade_close(
        symbol="MAGMAUSDT-PERP",
        entry_time_ns=1_700_000_000_000_000_000,
        exit_price=110.0,
        exit_time_ns=1_700_000_900_000_000_000,
        exit_reason="take_profit",
        pnl_pct=0.10,
    )

    update_calls = [
        (sql, params) for sql, params in writer._conn.cursor_obj.log
        if "UPDATE live_trades" in sql
    ]
    assert update_calls == []


def test_log_trade_close_uses_only_the_complete_immutable_route_tuple():
    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _FakeConn()

    writer.log_trade_close(
        symbol="MAGMAUSDT-PERP",
        entry_time_ns=1_700_000_000_000_000_000,
        exit_price=110.0,
        exit_time_ns=1_700_000_900_000_000_000,
        exit_reason="take_profit",
        pnl_pct=0.10,
        nt_position_id="position-1",
        account_id="BINANCE-001",
        declared_position_mode="HEDGING",
        position_mode_source="runner_config",
        instrument_id="MAGMAUSDT-PERP.BINANCE",
        nt_strategy_id="RalliV1_NTStrategy-S4",
    )

    calls = [
        (sql, params) for sql, params in writer._conn.executed
        if "UPDATE live_trades" in sql
    ]
    assert len(calls) == 1
    sql, params = calls[0]
    _assert_exact_one_opening_identity(sql)
    for predicate in (
        "strategy_id = %s", "venue = %s", "account_id = %s",
        "declared_position_mode = %s", "position_mode_source = %s",
        "instrument_id = %s", "nt_strategy_id = %s", "nt_position_id = %s",
    ):
        assert predicate in sql
    assert params[:8] == (
        "s4_ralli_v1_binance_nt", "BINANCE", "BINANCE-001", "HEDGING",
        "runner_config", "MAGMAUSDT-PERP.BINANCE", "RalliV1_NTStrategy-S4",
        "position-1",
    )


def test_update_open_upnl_never_backfills_identity_after_pid_miss():
    """Telemetry updates cannot claim an incomplete row's identity."""

    class _UpnlCursor:
        def __init__(self):
            self.calls = []
            self.rowcount = 0  # force fallback path
            self._fetches = iter([(1,)])  # COUNT(*) = 1

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, sql, params=()):
            self.calls.append((sql, params))

        def fetchone(self):
            try:
                return next(self._fetches)
            except StopIteration:
                return None

    class _UpnlConn:
        def __init__(self):
            self.closed = 0
            self.cursor_obj = _UpnlCursor()
            self.committed = False

        def cursor(self):
            return self.cursor_obj

        def commit(self):
            self.committed = True

        def rollback(self):
            pass

    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _UpnlConn()

    writer.update_open_upnl(
        [{
            "nt_position_id": "S4-BASUSDT-PERP-1-LONG",
            "current_price": 0.5,
            "upnl_usdt": -1.2,
            "account_id": "BINANCE-FUTURES-master",
            "declared_position_mode": "HEDGING",
            "position_mode_source": "runner_config",
            "instrument_id": "BASUSDT-PERP.BINANCE",
            "nt_strategy_id": "RalliV1_NTStrategy-S4",
        }],
    )

    assert len(writer._conn.cursor_obj.calls) == 1
    sql, params = writer._conn.cursor_obj.calls[0]
    _assert_exact_one_opening_identity(sql)
    assert "nt_position_id = %s" in sql
    assert "SET nt_position_id" not in sql
    assert params[:8] == (
        "s4_ralli_v1_binance_nt",
        "BINANCE",
        "BINANCE-FUTURES-master",
        "HEDGING",
        "runner_config",
        "BASUSDT-PERP.BINANCE",
        "RalliV1_NTStrategy-S4",
        "S4-BASUSDT-PERP-1-LONG",
    )


def test_ensure_open_row_completeness_never_backfills_identity_after_pid_miss():
    """Aggregate cache refresh cannot turn a NULL pid row into an owner."""

    class _EnsureCursor:
        def __init__(self):
            self.calls = []
            self.rowcount = 0  # force NULL-pid fallback
            self._fetches = iter([(1,)])

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, sql, params=()):
            self.calls.append((sql, params))

        def fetchone(self):
            try:
                return next(self._fetches)
            except StopIteration:
                return None

    class _EnsureConn:
        def __init__(self):
            self.closed = 0
            self.cursor_obj = _EnsureCursor()
            self.committed = False

        def cursor(self):
            return self.cursor_obj

        def commit(self):
            self.committed = True

        def rollback(self):
            pass

    writer = PgTradeWriter(strategy_id="s4_ralli_v1_binance_nt", venue="BINANCE")
    writer._conn = _EnsureConn()

    writer.ensure_open_row_completeness(
        [{
            "nt_position_id": "S4-1000PEPE-1-LONG",
            "entry_price": 0.0001,
            "qty": 100.0,
            "upnl_usdt": None,
            "account_id": "BINANCE-FUTURES-master",
            "declared_position_mode": "HEDGING",
            "position_mode_source": "runner_config",
            "instrument_id": "1000PEPEUSDT-PERP.BINANCE",
            "nt_strategy_id": "RalliV1_NTStrategy-S4",
        }],
    )

    assert len(writer._conn.cursor_obj.calls) == 1
    sql, params = writer._conn.cursor_obj.calls[0]
    assert "nt_position_id = %s" in sql
    assert "SET nt_position_id" not in sql
    assert params[:8] == (
        "s4_ralli_v1_binance_nt",
        "BINANCE",
        "BINANCE-FUTURES-master",
        "HEDGING",
        "runner_config",
        "1000PEPEUSDT-PERP.BINANCE",
        "RalliV1_NTStrategy-S4",
        "S4-1000PEPE-1-LONG",
    )


def test_ensure_open_row_completeness_rejects_legacy_incomplete_tuple():
    writer = PgTradeWriter(strategy_id="S4", venue="BINANCE")
    writer._conn = _FakeConn()

    writer.ensure_open_row_completeness(
        [("COLLIDING-PID", "BTC", "long", 100.0, 1.0, None)],
    )

    assert writer._conn.executed == []


def test_ensure_open_row_completeness_refreshes_aggregate_truth_fields():
    """The cache completeness helper is used after live reconciliation; it must
    refresh aggregate qty/entry/uPnL, not only fill blank columns."""

    class _EnsureCursor:
        def __init__(self):
            self.calls = []
            self.rowcount = 1

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, sql, params=()):
            self.calls.append((sql, params))

    class _EnsureConn:
        def __init__(self):
            self.closed = 0
            self.cursor_obj = _EnsureCursor()
            self.committed = False

        def cursor(self):
            return self.cursor_obj

        def commit(self):
            self.committed = True

        def rollback(self):
            pass

    writer = PgTradeWriter(strategy_id="s5_elliot_v5ho_30m_binance_nt", venue="BINANCE")
    writer._conn = _EnsureConn()

    writer.ensure_open_row_completeness(
        [{
            "nt_position_id": "S5-E5HO30-1000XECUSDT-PERP-2-LONG",
            "entry_price": 0.007623436573483474,
            "qty": 10628.0,
            "upnl_usdt": -2.37461404,
            "account_id": "BINANCE-FUTURES-master",
            "declared_position_mode": "HEDGING",
            "position_mode_source": "runner_config",
            "instrument_id": "1000XECUSDT-PERP.BINANCE",
            "nt_strategy_id": "ElliotV5HO_30m_NTStrategy-S5",
        }],
    )

    sql, params = writer._conn.cursor_obj.calls[0]
    _assert_exact_one_opening_identity(sql)
    sql_l = sql.lower()
    assert "coalesce(entry_price, 0) <= 0" not in sql_l
    assert "coalesce(qty, 0) <= 0" not in sql_l
    assert "upnl_usdt is null" not in sql_l
    assert "entry_price_num" in sql_l
    assert "qty_num" in sql_l
    assert "upnl_usdt_num" in sql_l
    assert "set direction" not in sql_l
    assert "side      =" not in sql_l
    assert "pos_dir   =" not in sql_l
    assert params[10:22] == (
        0.007623436573483474,
        0.007623436573483474,
        0.007623436573483474,
        0.007623436573483474,
        10628.0,
        10628.0,
        10628.0,
        10628.0,
        -2.37461404,
        -2.37461404,
        -2.37461404,
        -2.37461404,
    )
