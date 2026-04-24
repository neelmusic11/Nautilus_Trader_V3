"""
NT-AUDIT-P2-002 extraction #3 — SQLite database access layer.

Extracted from manager.py to reduce monolith size. Contains:
  - DB_PATH configuration
  - get_db() context manager
  - init_db() schema initialization
  - Schema migration helpers
  - Row formatting and strategy health derivation
  - Realized PnL computation (FIFO fill matching)
"""

import os
import time
import json
import sqlite3
import logging
import statistics
from contextlib import contextmanager
from pathlib import Path
from typing import Optional
from collections import defaultdict, deque

from fastapi import HTTPException, Depends

log = logging.getLogger("nautilus_ui")

DB_PATH = os.environ.get("NAUTILUS_UI_DB", str(Path(__file__).parent.parent / "db" / "nautilus_ui.sqlite"))


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
    finally:
        conn.close()


def init_db():
    schema_file = Path(__file__).parent / "db" / "init_db.sql"
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with get_db() as db:
        db.executescript(schema_file.read_text())
        _ensure_strategy_schema(db)
        _ensure_commands_schema(db)
        _ensure_timestamp_columns(db)
    log.info(f"DB initialized at {DB_PATH}")


def _ensure_strategy_schema(db: sqlite3.Connection) -> None:
    cols = {row["name"] for row in db.execute("PRAGMA table_info(strategies)").fetchall()}
    if "last_data_ts" not in cols:
        db.execute("ALTER TABLE strategies ADD COLUMN last_data_ts REAL")
    if "data_interval_s" not in cols:
        db.execute("ALTER TABLE strategies ADD COLUMN data_interval_s INTEGER DEFAULT 1800")
    db.commit()


def _ensure_commands_schema(db: sqlite3.Connection) -> None:
    cols = {row["name"] for row in db.execute("PRAGMA table_info(commands)").fetchall()}
    if "lease_id" not in cols:
        db.execute("ALTER TABLE commands ADD COLUMN lease_id TEXT")
    db.commit()


def _ensure_timestamp_columns(db: sqlite3.Connection) -> None:
    """RR-W2-005: Add BIGINT nanosecond columns alongside legacy REAL/TEXT timestamps.

    W2-004 note: SQLite trades table is a legacy fallback. PG live_trades is
    the canonical trade store. These migrations keep the fallback path working
    for environments without PG.
    """
    trades_cols = {row["name"] for row in db.execute("PRAGMA table_info(trades)").fetchall()}
    if "nt_position_id" not in trades_cols:
        db.execute("ALTER TABLE trades ADD COLUMN nt_position_id TEXT")
    if "entry_time_ns" not in trades_cols:
        db.execute("ALTER TABLE trades ADD COLUMN entry_time_ns INTEGER")
    if "exit_time_ns" not in trades_cols:
        db.execute("ALTER TABLE trades ADD COLUMN exit_time_ns INTEGER")

    eq_cols = {row["name"] for row in db.execute("PRAGMA table_info(equity_snapshots)").fetchall()}
    if "ts_ns" not in eq_cols:
        db.execute("ALTER TABLE equity_snapshots ADD COLUMN ts_ns INTEGER")
    db.commit()


def _row_get(row: dict | sqlite3.Row, key: str, default=None):
    if isinstance(row, dict):
        return row.get(key, default)
    try:
        return row[key]
    except Exception:
        return default


def _fmt_ts(ts: float | None) -> str | None:
    if not ts:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _derive_strategy_health(row: dict | sqlite3.Row, now: float | None = None) -> dict:
    now = time.time() if now is None else float(now)

    raw_status = (_row_get(row, "status", "offline") or "offline").lower()
    last_hb = _row_get(row, "last_heartbeat")
    last_data_ts = _row_get(row, "last_data_ts")
    registered_at = _row_get(row, "registered_at")
    poll_interval_s = int(_row_get(row, "poll_interval_s", 1800) or 1800)
    data_interval_s = int(_row_get(row, "data_interval_s", poll_interval_s) or poll_interval_s)

    hb_age = round(now - last_hb) if last_hb else None
    data_age = round(now - last_data_ts) if last_data_ts else None
    hb_stale = bool(last_hb) and hb_age > int(poll_interval_s * 2.5)
    data_stale = bool(last_data_ts) and data_age > int(data_interval_s * 2.5)

    display_status = raw_status
    status_reason = ""
    action_hint = ""

    if raw_status == "paused":
        display_status = "paused"
        status_reason = "Strategy paused by operator"
        action_hint = "Resume the strategy from the dashboard when ready."
    elif raw_status in {"error", "restarting"}:
        display_status = raw_status
        status_reason = "Strategy reported an execution problem"
        action_hint = "Inspect recent logs before restarting or resuming."
    elif hb_stale:
        display_status = "offline"
        status_reason = "Runtime heartbeat stale"
        action_hint = "Inspect runtime logs and restart the strategy if the heartbeat does not recover."
    elif raw_status == "offline":
        display_status = "offline"
        status_reason = "Strategy stopped"
        action_hint = "Start the strategy runtime to bring it online."
    elif not last_data_ts:
        startup_grace = bool(registered_at) and (now - registered_at) <= int(data_interval_s * 2.5)
        if startup_grace:
            display_status = "starting"
            status_reason = "Waiting for first market data"
            action_hint = "Wait for the first data event or inspect subscriptions if this persists."
        else:
            display_status = "degraded"
            status_reason = "Runtime alive, no market data received yet"
            action_hint = "Inspect exchange connectivity and recent strategy logs."
    elif data_stale:
        display_status = "degraded"
        status_reason = "Runtime alive, market data stale"
        action_hint = "Inspect data subscriptions, venue connectivity, and recent logs."
    else:
        display_status = "online"
        status_reason = "Heartbeat healthy"
        action_hint = "No action needed."

    return {
        "raw_status": raw_status,
        "display_status": display_status,
        "status": display_status,
        "status_reason": status_reason,
        "action_hint": action_hint,
        "last_heartbeat": last_hb,
        "last_heartbeat_human": _fmt_ts(last_hb),
        "last_data_ts": last_data_ts,
        "last_data_human": _fmt_ts(last_data_ts),
        "seconds_since_hb": hb_age,
        "seconds_since_data": data_age,
        "heartbeat_stale": hb_stale,
        "data_stale": data_stale,
        "poll_interval_s": poll_interval_s,
        "data_interval_s": data_interval_s,
    }


def _decorate_strategy_row(row: dict | sqlite3.Row, now: float | None = None) -> dict:
    out = dict(row)
    health = _derive_strategy_health(row, now=now)
    out.update({
        "health_state": health["display_status"],
        "status_reason": health["status_reason"],
        "action_hint": health["action_hint"],
    })
    return out


def _compute_realized_pnl_from_fills(fill_rows) -> float:
    """
    Compute realized PnL from FIFO-matched fills for both long and short trades.

    The manager overview only needs a coarse 30-day realized PnL number. We do
    the FIFO matching in Python so the sign handling is explicit for:
    - long:  buy entry -> sell exit => (exit - entry) * qty
    - short: sell entry -> buy exit  => (entry - exit) * qty
    """
    realized_pnl = 0.0
    open_lots = defaultdict(deque)

    for row in fill_rows:
        symbol = row["symbol"]
        side = str(row["side"]).lower()
        if side not in {"buy", "sell"}:
            continue

        price = float(row["fill_price"] or 0.0)
        qty_remaining = float(row["fill_qty"] or 0.0)
        if qty_remaining <= 0:
            continue

        lots = open_lots[symbol]
        while qty_remaining > 0 and lots and lots[0]["side"] != side:
            entry = lots[0]
            entry_price = float(entry["price"])
            matched_qty = min(float(entry["qty"]), qty_remaining)

            if entry["side"] == "buy":
                realized_pnl += (price - entry_price) * matched_qty
            else:
                realized_pnl += (entry_price - price) * matched_qty

            qty_remaining -= matched_qty
            entry["qty"] = float(entry["qty"]) - matched_qty
            if entry["qty"] <= 1e-12:
                lots.popleft()

        if qty_remaining > 0:
            lots.append({"side": side, "price": price, "qty": qty_remaining})

    return realized_pnl
