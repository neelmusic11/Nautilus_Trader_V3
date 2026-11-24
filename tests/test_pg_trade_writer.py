import re

from nui.sdk.pg_trade_writer import PgTradeWriter

# Match an UPDATE that assigns to the `qty` column directly, while permitting
# similarly-named columns like `filled_qty`. Looks for `SET ... qty =` with a
# word boundary before `qty` and any non-`;` chars in between.
QTY_SET_PATTERN = re.compile(r"\bSET\b[^;]*\bqty\b\s*=", re.IGNORECASE)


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
            (
                "API3USDT.BINANCE-S11-000",
                0.3498,
                -12.5,
                "API3",
                "long",
            ),
        ],
    )

    assert writer._conn.committed is True
    update_sqls = [
        sql for sql, _params in writer._conn.executed
        if sql.strip().lower().startswith("update")
    ]
    assert update_sqls, "expected at least one UPDATE statement"
    for sql in update_sqls:
        assert not QTY_SET_PATTERN.search(sql), f"UPDATE must not assign qty: {sql}"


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


def test_log_trade_open_reuses_existing_open_row_for_same_nt_position_id():
    writer = PgTradeWriter(strategy_id="at-v11-ho", venue="BINANCE")
    writer._conn = _IdempotentOpenConn()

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
    select_sql, select_params = writer._conn.cursor_obj.calls[1]
    assert "pg_advisory_xact_lock" in lock_sql
    assert lock_params == ("at-v11-ho:ATV11-BTC-1700000000123-LONG",)
    assert "FROM live_trades" in select_sql
    assert "nt_position_id = %s" in select_sql
    assert select_params == ("at-v11-ho", "ATV11-BTC-1700000000123-LONG")


def test_log_trade_open_backfills_opening_order_id_on_same_position_retry():
    """Multi-fill retry: same nt_position_id row must retain opening coid.

    S8 CHZ/XVG showed the failure mode in production: the row had aggregate
    price/qty from later fill/position updates but an empty opening_order_id.
    When log_trade_open finds an existing open row by nt_position_id and the
    caller carries an opening_order_id, it must backfill that field before
    returning the row id.
    """
    writer = PgTradeWriter(strategy_id="s8_elliotv5ho_5m_binance_nt", venue="BINANCE")
    writer._conn = _CaptureConn(fetches=[(777,)])

    pg_id = writer.log_trade_open(
        nt_position_id="S8-ELLIOT-CHZUSDT-PERP-1-LONG",
        opening_order_id="O-20260715-094500-NT-S8-3",
        **_open_kwargs(symbol="CHZUSDT-PERP"),
    )

    assert pg_id == 777
    backfill_updates = [
        (sql, params) for sql, params in writer._conn.cursor_obj.calls
        if "UPDATE live_trades" in sql
        and "opening_order_id" in sql
    ]
    assert backfill_updates, (
        "existing same-position row must backfill opening_order_id before "
        "returning the id"
    )
    backfill_sql, backfill_params = backfill_updates[0]
    assert "opening_order_id IS NULL" in backfill_sql
    assert "status = 'open'" in backfill_sql
    assert backfill_params == (
        "O-20260715-094500-NT-S8-3",
        "s8_elliotv5ho_5m_binance_nt",
        "S8-ELLIOT-CHZUSDT-PERP-1-LONG",
    )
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
        f"no INSERT INTO live_trades captured; calls were:\n  "
        + "\n  ".join(sql[:80] for sql, _ in calls)
    )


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


def test_log_trade_open_race_recovery_adopts_null_pid_row():
    """F2 audit: when ON CONFLICT fires AND the winning row has NULL
    nt_position_id, the SDK must UPDATE the row's pid to the SDK caller's
    pid and return the row's id. This is the bridge-inserted-first case
    (bridge inserts with NULL pid; SDK should adopt the row).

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

    assert pg_id == 456, f"recovered id must be returned; got {pg_id!r}"
    # R2-F8: must reach commit; rollback must not fire on the happy
    # recovery path. If rollback fires, the backfill UPDATE was undone
    # and the returned pg_id has stale state.
    assert writer._conn.rolled_back is False, (
        "race-recovery + backfill must commit; rollback indicates the "
        "UPDATE raised and the backfill was undone"
    )
    # F2 contract: backfill UPDATE must have fired to set the bridge row's
    # nt_position_id to the SDK caller's value so subsequent log_trade_close
    # by SDK-pid matches. R2-F5: WHERE must gate `status = 'open'` to
    # avoid pid-poisoning a row that closed between SELECT and UPDATE.
    backfill_updates = [
        (sql, params) for sql, params in writer._conn.cursor_obj.calls
        if "UPDATE live_trades" in sql
        and "SET nt_position_id = %s" in sql
    ]
    assert backfill_updates, (
        "F2 contract: expected a pid-backfill UPDATE on NULL-pid recovery; "
        f"saw calls: {[sql[:60] for sql, _ in writer._conn.cursor_obj.calls]}"
    )
    backfill_sql, backfill_params = backfill_updates[0]
    assert "status = 'open'" in backfill_sql, (
        f"R2-F5 contract: backfill UPDATE must gate status='open'; "
        f"got SQL: {backfill_sql}"
    )
    assert backfill_params == ("S4-B-1-LONG", 456), (
        f"backfill UPDATE params must be (sdk_pid, row_id); "
        f"got {backfill_params!r}"
    )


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


def test_log_trade_open_race_recovery_legacy_caller_with_bridge_pid():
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

    # B4 contract: caller gets the existing row's id, NOT None.
    assert pg_id == 789, (
        f"B4 branch (SDK pid None, existing pid populated) must adopt "
        f"existing id; got {pg_id!r}"
    )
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


def test_log_trade_open_race_recovery_rowcount_zero_returns_none():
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
    # Backfill UPDATE was attempted (the SQL captured) but matched 0 rows.
    backfill_updates = [
        sql for sql, _ in writer._conn.cursor_obj.calls
        if "UPDATE live_trades" in sql
        and "SET nt_position_id = %s" in sql
    ]
    assert len(backfill_updates) == 1, (
        f"backfill UPDATE should be attempted exactly once; got: "
        f"{backfill_updates}"
    )
    # No rollback (clean log-and-return path, not exception path).
    assert writer._conn.rolled_back is False


def test_log_trade_open_race_recovery_update_raises_pg_id_stays_none():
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
    # Outer except path must have rolled back.
    assert writer._conn.rolled_back is True, (
        "exception in backfill UPDATE must trigger rollback"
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


def test_log_trade_close_normalises_null_pid_fallback_symbol():
    """F8 audit: log_trade_close's NULL-pid fallback at line 374 path also
    must compare against the bare form. Drive: nt_position_id omitted →
    skip pid-match; (symbol, entry_ts) UPDATE rowcount=0 → fires SELECT
    COUNT(*) — must use normalised symbol — → SELECT returns 1 → UPDATE
    on bare form."""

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

    select_count = [
        params for sql, params in writer._conn.cursor_obj.calls
        if "SELECT COUNT(*)" in sql
    ]
    assert select_count, "expected NULL-pid fallback SELECT COUNT(*)"
    # SELECT tuple: (strategy_id, symbol)
    assert select_count[0][1] == "MAGMA", (
        f"NULL-pid fallback SELECT must use normalised symbol; "
        f"got {select_count[0]!r}"
    )

    null_pid_updates = [
        params for sql, params in writer._conn.cursor_obj.calls
        if "UPDATE live_trades" in sql
        and "nt_position_id IS NULL" in sql
    ]
    assert null_pid_updates, "expected NULL-pid UPDATE on count=1 path"
    assert "MAGMA" in null_pid_updates[0], (
        f"NULL-pid UPDATE must use bare-form symbol; "
        f"got {null_pid_updates[0]!r}"
    )
    assert "MAGMAUSDT-PERP" not in null_pid_updates[0]


def test_log_trade_close_normalises_symbol_for_legacy_match():
    """log_trade_close's (strategy_id, symbol, entry_ts) fallback path
    must compare against the bare form so closes match the bare row that
    log_trade_open wrote."""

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

    # No nt_position_id was passed, so the first UPDATE captured is the
    # (strategy_id, symbol, entry_ts) match path. params tail is
    # (strategy_id, symbol, entry_ts).
    update_calls = [
        (sql, params) for sql, params in writer._conn.cursor_obj.log
        if "UPDATE live_trades" in sql
    ]
    assert update_calls, "expected at least one UPDATE live_trades"
    _, params = update_calls[0]
    # symbol is the second-to-last param in the legacy (strategy_id, symbol,
    # entry_ts) tuple.
    assert "MAGMA" in params, (
        f"venue-form MAGMAUSDT-PERP must normalise to 'MAGMA' in UPDATE "
        f"params; got {params!r}"
    )
    assert "MAGMAUSDT-PERP" not in params, (
        f"venue-form must NOT appear in UPDATE params; got {params!r}"
    )


def test_update_open_upnl_normalises_symbol_for_null_pid_backfill():
    """update_open_upnl's NULL-pid fallback SELECT/UPDATE must compare
    against the bare form so the legacy backfill matches the bare row
    log_trade_open wrote.

    Drive: primary UPDATE returns rowcount=0 (no pid match) → triggers the
    legacy NULL-pid SELECT COUNT(*) — which uses the normalised symbol."""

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
        [("S4-BASUSDT-PERP-1-LONG", 0.5, -1.2, "BASUSDT-PERP", "long")],
    )

    # Expect: (1) UPDATE by nt_pid — rowcount=0 (set above); (2) SELECT
    # COUNT(*) — uses normalised symbol; (3) UPDATE backfill — uses
    # normalised symbol.
    select_calls = [
        params for sql, params in writer._conn.cursor_obj.calls
        if "SELECT COUNT(*)" in sql
    ]
    assert select_calls, "expected SELECT COUNT(*) on NULL-pid fallback"
    # SELECT tuple: (strategy_id, symbol, pos_dir)
    assert select_calls[0][1] == "BAS", (
        f"venue-form BASUSDT-PERP must normalise to 'BAS' in SELECT params; "
        f"got {select_calls[0]!r}"
    )


def test_ensure_open_row_completeness_normalises_symbol():
    """ensure_open_row_completeness was already half-normalising via
    .upper().strip() — that left the `-PERP` suffix and 1000-prefix
    intact, so the NULL-pid backfill could not match bare rows. Now uses
    the canonical normaliser."""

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
        [("S4-1000PEPE-1-LONG", "1000PEPEUSDT", "long", 0.0001, 100.0, None)],
    )

    select_calls = [
        params for sql, params in writer._conn.cursor_obj.calls
        if "SELECT COUNT(*)" in sql
    ]
    assert select_calls, "expected NULL-pid fallback SELECT"
    # SELECT tuple: (strategy_id, sym, pos_dir)
    assert select_calls[0][1] == "PEPE", (
        f"1000PEPEUSDT must normalise to 'PEPE'; got {select_calls[0]!r}"
    )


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
        [(
            "S5-E5HO30-1000XECUSDT-PERP-2-LONG",
            "1000XECUSDT-PERP",
            "long",
            0.007623436573483474,
            10628.0,
            -2.37461404,
        )],
    )

    sql, params = writer._conn.cursor_obj.calls[0]
    sql_l = sql.lower()
    assert "coalesce(entry_price, 0) <= 0" not in sql_l
    assert "coalesce(qty, 0) <= 0" not in sql_l
    assert "upnl_usdt is null" not in sql_l
    assert "entry_price_num" in sql_l
    assert "qty_num" in sql_l
    assert "upnl_usdt_num" in sql_l
    assert params[3:15] == (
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
