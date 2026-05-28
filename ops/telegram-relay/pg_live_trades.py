"""PG-backed reader for telegram-relay (C9.3).

Telegram-relay historically read strategy positions / PnL from
``/app/trades/{sid}_trades.sqlite``. After C5/C7 the authoritative store
is PG ``live_trades``; the per-strategy SQLite files are a dual-write that
drifts. This module returns rows in the shape the existing queries.py
handlers produce so call-sites can swap SQLite reads for PG with no
downstream changes.

PG ``live_trades`` lacks a few columns the legacy SQLite schema had:
  bars_held, current_stop, weight, peak_price, last_bar_ts, exit_reason,
  entry_time_ns, exit_time_ns.
Those are returned as 0 / "" / derived-from-timestamptz to keep the
formatter happy.

DSN resolution (first match wins):
  1. /run/secrets/trading_ops_dsn
  2. /run/secrets/pg_strategy_dsn
  3. /run/secrets/pg_marketdata_dsn   (telegram-relay's canonical mount)
  4. env TRADING_OPS_DSN / POSTGRES_DSN
"""
# A3.T3: import-tolerance-allowlist:ops-container-fallback — local-import shim

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path

try:
    import psycopg2
    import psycopg2.extras
    _PSYCOPG2_AVAILABLE = True
except ImportError:
    _PSYCOPG2_AVAILABLE = False

log = logging.getLogger(__name__)

_conn_lock = threading.Lock()
_conn = None


def _read_dsn() -> str | None:
    """Resolve PG DSN. Order:

      1. *_DSN_FILE env vars (V3 native pattern — env points at the secret file
         actually mounted by docker-compose). This is how the V3 relay wires up:
         compose mounts `pg_dsn` secret at /run/secrets/pg_dsn and exports
         TRADING_OPS_DSN_FILE=/run/secrets/pg_dsn. We read the file's content,
         not the path.
      2. Legacy V2 fixed paths (/run/secrets/trading_ops_dsn etc.) — kept so
         deployments that mount secrets under those exact names still work.
      3. *_DSN env vars (direct DSN value, dev/test).
    """
    # 1. *_DSN_FILE env → file path → DSN content
    for env_file_var in (
        "TRADING_OPS_DSN_FILE",
        "PG_STRATEGY_DSN_FILE",
        "POSTGRES_DSN_FILE",
        "PG_MARKETDATA_DSN_FILE",
    ):
        path_str = os.environ.get(env_file_var, "").strip()
        if not path_str:
            continue
        try:
            text = Path(path_str).read_text().strip()
            if text:
                return text
        except (OSError, PermissionError):
            continue

    # 2. Legacy fixed secret-mount paths
    for secret_path in (
        "/run/secrets/trading_ops_dsn",
        "/run/secrets/pg_strategy_dsn",
        "/run/secrets/pg_marketdata_dsn",
        "/run/secrets/pg_dsn",
    ):
        try:
            text = Path(secret_path).read_text().strip()
            if text:
                return text
        except (OSError, PermissionError):
            continue

    # 3. Direct DSN env (dev only)
    for env_var in ("TRADING_OPS_DSN", "POSTGRES_DSN"):
        val = os.environ.get(env_var, "").strip()
        if val:
            return val

    return None


def _get_conn():
    global _conn
    if not _PSYCOPG2_AVAILABLE:
        return None
    with _conn_lock:
        if _conn is not None and not _conn.closed:
            try:
                _conn.cursor().execute("SELECT 1")
                return _conn
            except Exception:
                try:
                    _conn.close()
                except Exception:
                    pass
                _conn = None
        dsn = _read_dsn()
        if not dsn:
            return None
        try:
            _conn = psycopg2.connect(
                dsn,
                connect_timeout=3,
                options="-c statement_timeout=10000",
            )
            _conn.autocommit = True
            return _conn
        except Exception as exc:
            log.warning(f"[pg_live_trades] connect failed: {exc}")
            _conn = None
            return None


def available() -> bool:
    return _get_conn() is not None


def _query(sql: str, params: tuple = ()) -> list[dict]:
    conn = _get_conn()
    if conn is None:
        return []
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]
    except Exception as exc:
        log.warning(f"[pg_live_trades] query failed: {exc}")
        return []


def _ts_to_ns(ts) -> int:
    if ts is None:
        return 0
    try:
        return int(ts.timestamp() * 1e9)
    except Exception:
        return 0


def _ns_to_utc(ns: int) -> str:
    if not ns:
        return ""
    try:
        import datetime
        return datetime.datetime.fromtimestamp(ns / 1e9, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def _direction(row: dict) -> str:
    pos_dir = row.get("pos_dir")
    if pos_dir is not None:
        return "long" if int(pos_dir) >= 1 else "short"
    side = (row.get("side") or "").lower()
    return "short" if side in ("sell", "short") else "long"


def get_open_positions_all() -> list[dict]:
    """All open positions across strategies, in queries.get_open_positions() shape."""
    rows = _query(
        "SELECT strategy_id, symbol, pos_dir, side, entry_price, entry_ts, qty "
        "FROM live_trades WHERE status='open' ORDER BY strategy_id, entry_ts"
    )
    out = []
    now_ns = time.time() * 1e9
    for r in rows:
        entry_ns = _ts_to_ns(r.get("entry_ts"))
        held_h = (now_ns - entry_ns) / 1e9 / 3600.0 if entry_ns else 0.0
        out.append({
            "strategy_id":  r.get("strategy_id"),
            "symbol":       r.get("symbol"),
            "direction":    _direction(r),
            "entry_price":  float(r.get("entry_price") or 0.0),
            "entry_dt":     _ns_to_utc(entry_ns),
            "bars_held":    0,
            "held_h":       round(held_h, 1),
            "current_stop": 0.0,
            "weight":       0.0,
        })
    return out


def get_open_positions_for(strategy_id: str) -> list[dict]:
    """Open positions for one strategy, in get_strategy_summary positions shape."""
    rows = _query(
        "SELECT symbol, pos_dir, side, entry_price, entry_ts, qty "
        "FROM live_trades WHERE strategy_id=%s AND status='open' ORDER BY entry_ts",
        (strategy_id,),
    )
    out = []
    now_ns = time.time() * 1e9
    for r in rows:
        entry_ns = _ts_to_ns(r.get("entry_ts"))
        held_h = (now_ns - entry_ns) / 1e9 / 3600.0 if entry_ns else 0.0
        out.append({
            "strategy_id":  strategy_id,
            "symbol":       r.get("symbol"),
            "direction":    _direction(r),
            "entry_price":  float(r.get("entry_price") or 0.0),
            "entry_dt":     _ns_to_utc(entry_ns),
            "bars_held":    0,
            "held_h":       round(held_h, 1),
            "current_stop": 0.0,
            "weight":       0.0,
        })
    return out


def get_pnl_today_all() -> dict[str, float]:
    """Realized PnL today per strategy.

    PG stores pnl_usdt (absolute). Legacy SQLite stored pnl_pct. We derive a
    percent approximation ``pnl_usdt / (entry_price * qty) * 100`` per row and
    sum, falling back to 0 when stake is missing.
    """
    rows = _query(
        "SELECT strategy_id, entry_price, qty, pnl_usdt "
        "FROM live_trades WHERE status='closed' AND exit_ts >= date_trunc('day', now() at time zone 'utc')"
    )
    result: dict[str, float] = {}
    for r in rows:
        sid = r.get("strategy_id")
        stake = float(r.get("entry_price") or 0.0) * float(r.get("qty") or 0.0)
        pnl_abs = float(r.get("pnl_usdt") or 0.0)
        pct = (pnl_abs / stake * 100.0) if stake > 0 else 0.0
        result[sid] = round(result.get(sid, 0.0) + pct, 4)
    return result


def get_pnl_today_for(strategy_id: str) -> float:
    rows = _query(
        "SELECT entry_price, qty, pnl_usdt FROM live_trades "
        "WHERE strategy_id=%s AND status='closed' "
        "AND exit_ts >= date_trunc('day', now() at time zone 'utc')",
        (strategy_id,),
    )
    total = 0.0
    for r in rows:
        stake = float(r.get("entry_price") or 0.0) * float(r.get("qty") or 0.0)
        pnl_abs = float(r.get("pnl_usdt") or 0.0)
        total += (pnl_abs / stake * 100.0) if stake > 0 else 0.0
    return round(total, 4)


def get_recent_closed_for(strategy_id: str, limit: int = 3) -> list[dict]:
    """Most-recent closed trades for one strategy."""
    rows = _query(
        "SELECT symbol, pos_dir, side, entry_price, exit_price, qty, pnl_usdt, exit_ts "
        "FROM live_trades WHERE strategy_id=%s AND status='closed' "
        "ORDER BY exit_ts DESC LIMIT %s",
        (strategy_id, limit),
    )
    out = []
    for r in rows:
        entry_price = float(r.get("entry_price") or 0.0)
        exit_price = float(r.get("exit_price") or 0.0)
        qty = float(r.get("qty") or 0.0)
        pnl_abs = float(r.get("pnl_usdt") or 0.0)
        stake = entry_price * qty
        pnl_pct = (pnl_abs / stake * 100.0) if stake > 0 else 0.0
        out.append({
            "strategy_id": strategy_id,
            "symbol":      r.get("symbol"),
            "direction":   _direction(r),
            "entry_price": entry_price,
            "exit_price":  exit_price,
            "pnl_pct":     round(pnl_pct, 4),
            "exit_reason": "",
            "bars_held":   0,
            "exit_dt":     _ns_to_utc(_ts_to_ns(r.get("exit_ts"))),
        })
    return out


def get_pnl_ndays_all(n: int) -> dict[str, dict[str, float]]:
    """Realized PnL per strategy per day for last N days."""
    rows = _query(
        "SELECT strategy_id, entry_price, qty, pnl_usdt, exit_ts "
        "FROM live_trades WHERE status='closed' "
        "AND exit_ts >= now() - (%s || ' days')::interval "
        "ORDER BY exit_ts",
        (str(n),),
    )
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        sid = r.get("strategy_id")
        exit_ts = r.get("exit_ts")
        if exit_ts is None:
            continue
        try:
            day = exit_ts.strftime("%Y-%m-%d")
        except Exception:
            continue
        stake = float(r.get("entry_price") or 0.0) * float(r.get("qty") or 0.0)
        pnl_abs = float(r.get("pnl_usdt") or 0.0)
        pct = (pnl_abs / stake * 100.0) if stake > 0 else 0.0
        day_map = out.setdefault(sid, {})
        day_map[day] = round(day_map.get(day, 0.0) + pct, 4)
    return out


def get_closed_trades_all(limit: int = 50) -> list[dict]:
    """Last `limit` closed trades across all strategies, newest first."""
    rows = _query(
        "SELECT strategy_id, symbol, pos_dir, side, entry_price, exit_price, "
        "       qty, pnl_usdt, exit_ts "
        "FROM live_trades WHERE status='closed' "
        "ORDER BY exit_ts DESC LIMIT %s",
        (int(limit),),
    )
    out: list[dict] = []
    for r in rows:
        entry_price = float(r.get("entry_price") or 0.0)
        exit_price  = float(r.get("exit_price") or 0.0)
        qty         = float(r.get("qty") or 0.0)
        pnl_abs     = float(r.get("pnl_usdt") or 0.0)
        stake       = entry_price * qty
        pnl_pct     = (pnl_abs / stake * 100.0) if stake > 0 else 0.0
        out.append({
            "strategy_id": r.get("strategy_id"),
            "symbol":      r.get("symbol"),
            "direction":   _direction(r),
            "entry_price": entry_price,
            "exit_price":  exit_price,
            "pnl_pct":     round(pnl_pct, 4),
            "exit_reason": "",
            "bars_held":   0,
            "exit_dt":     _ns_to_utc(_ts_to_ns(r.get("exit_ts"))),
        })
    return out


def get_performance_by_symbol_all() -> list[dict]:
    """Per-(strategy, symbol) PnL stats across all closed trades, sorted by total PnL desc."""
    rows = _query(
        "SELECT strategy_id, symbol, entry_price, qty, pnl_usdt "
        "FROM live_trades WHERE status='closed'"
    )
    sym_stats: dict[tuple, list[float]] = {}
    for r in rows:
        sid    = r.get("strategy_id") or "?"
        symbol = r.get("symbol") or "?"
        stake  = float(r.get("entry_price") or 0.0) * float(r.get("qty") or 0.0)
        pnl_abs = float(r.get("pnl_usdt") or 0.0)
        pct = (pnl_abs / stake * 100.0) if stake > 0 else 0.0
        sym_stats.setdefault((sid, symbol), []).append(pct)
    out: list[dict] = []
    for (sid, sym), pnls in sym_stats.items():
        wins = sum(1 for p in pnls if p > 0)
        out.append({
            "strategy_id": sid,
            "symbol":      sym,
            "trades":      len(pnls),
            "win_rate":    wins / len(pnls) if pnls else 0.0,
            "total_pnl":   round(sum(pnls), 4),
            "avg_pnl":     round(sum(pnls) / len(pnls) if pnls else 0.0, 4),
            "best":        round(max(pnls) if pnls else 0.0, 4),
            "worst":       round(min(pnls) if pnls else 0.0, 4),
        })
    out.sort(key=lambda x: x["total_pnl"], reverse=True)
    return out


def get_exit_reason_stats_all() -> dict[str, int]:
    """V3 live_trades has no exit_reason column. Returns an empty mapping;
    callers fall back to 'unknown' or skip the breakdown. Future migration
    can add live_trades.exit_reason TEXT and this becomes a real GROUP BY."""
    return {}
