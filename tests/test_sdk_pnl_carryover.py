from __future__ import annotations

import sqlite3


def _conn(columns: str) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(f"CREATE TABLE live_trades ({columns})")
    return conn


def test_carryover_prefers_numeric_pnl_over_legacy_float():
    from nui.sdk.pnl_carryover import load_pre_session_realized_pnl

    conn = _conn(
        "strategy_id TEXT, status TEXT, pnl_usdt REAL, pnl_usdt_num NUMERIC, "
        "entry_price_num NUMERIC, exit_price_num NUMERIC, qty_num NUMERIC, "
        "fee_usdt_num NUMERIC, direction TEXT, pos_dir INT"
    )
    conn.execute(
        "INSERT INTO live_trades VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("S3", "closed", 999.0, 12.34, 100, 110, 2, 0, "long", 1),
    )

    carryover = load_pre_session_realized_pnl(conn, "S3")

    assert carryover.pnl == 12.34
    assert carryover.source == "live_trades_numeric"
    assert carryover.rows_counted == 1
    assert carryover.rows_skipped == 0


def test_carryover_falls_back_to_legacy_pnl_when_numeric_columns_absent():
    from nui.sdk.pnl_carryover import load_pre_session_realized_pnl

    conn = _conn("strategy_id TEXT, status TEXT, pnl_usdt REAL")
    conn.execute("INSERT INTO live_trades VALUES (?, ?, ?)", ("S3", "closed", -5.5))

    carryover = load_pre_session_realized_pnl(conn, "S3")

    assert carryover.pnl == -5.5
    assert carryover.source == "live_trades_legacy"
    assert carryover.schema_mode == "legacy"


def test_carryover_derives_only_normal_closed_rows_with_complete_close_evidence():
    from nui.sdk.pnl_carryover import load_pre_session_realized_pnl

    conn = _conn(
        "strategy_id TEXT, status TEXT, pnl_usdt REAL, pnl_usdt_num NUMERIC, "
        "entry_price_num NUMERIC, exit_price_num NUMERIC, qty_num NUMERIC, "
        "fee_usdt_num NUMERIC, direction TEXT, pos_dir INT"
    )
    conn.executemany(
        "INSERT INTO live_trades VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("S3", "closed", None, None, 100, 110, 2, 1, "long", 1),
            ("S3", "closed", None, None, 100, 90, 3, 0.5, "short", -1),
            ("S3", "closed", None, None, 100, None, 3, 0, "long", 1),
        ],
    )

    carryover = load_pre_session_realized_pnl(conn, "S3")

    assert carryover.pnl == 48.5
    assert carryover.source == "live_trades_derived_closed"
    assert carryover.rows_counted == 2
    assert carryover.rows_skipped == 1


def test_carryover_counts_reconciled_closed_only_with_explicit_pnl():
    from nui.sdk.pnl_carryover import load_pre_session_realized_pnl

    conn = _conn(
        "strategy_id TEXT, status TEXT, pnl_usdt REAL, pnl_usdt_num NUMERIC, "
        "entry_price_num NUMERIC, exit_price_num NUMERIC, qty_num NUMERIC, "
        "fee_usdt_num NUMERIC, direction TEXT, pos_dir INT, recon_status TEXT"
    )
    conn.executemany(
        "INSERT INTO live_trades VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("S3", "reconciled_closed", None, 7.25, 100, 110, 1, 0, "long", 1, "real_close"),
            ("S3", "reconciled_closed", None, None, 100, 120, 1, 0, "long", 1, "reconciled_duplicate"),
            ("S3", "closed_orphan", None, 1000, 100, 120, 1, 0, "long", 1, "closed_orphan"),
        ],
    )

    carryover = load_pre_session_realized_pnl(conn, "S3")

    assert carryover.pnl == 7.25
    assert carryover.rows_counted == 1
    assert carryover.rows_skipped == 1


def test_carryover_is_recomputed_not_mutated_across_restarts():
    from nui.sdk.pnl_carryover import load_pre_session_realized_pnl

    conn = _conn("strategy_id TEXT, status TEXT, pnl_usdt REAL")
    conn.executemany(
        "INSERT INTO live_trades VALUES (?, ?, ?)",
        [("S3", "closed", 4.0), ("S3", "closed", 6.0)],
    )

    first = load_pre_session_realized_pnl(conn, "S3")
    second = load_pre_session_realized_pnl(conn, "S3")

    assert first.pnl == 10.0
    assert second.pnl == 10.0
    assert first == second
