"""PG-backed reader for the NUI trades projection (C9).

The NUI dashboard + telegram-relay historically read trade state from
``nautilus_ui.sqlite.trades``, which is written by strategies via
``NautilusUIClient.report_open_trade`` / ``report_closed_trade``. After the
C5/C7 cutover PostgreSQL ``live_trades`` became authoritative, but the SQLite
projection kept drifting (stale ``reconciled_stale`` wipes on restart, etc.).

This module provides read-only accessors against PG ``live_trades`` that return
rows in the exact shape the existing SQLite handlers produce, so the manager
can swap ``SELECT ... FROM trades ...`` → ``pg_trades.fetch_*`` with no
downstream changes.

DSN resolution (first match wins):
  1. /run/secrets/trading_ops_dsn   (strategy containers)
  2. /run/secrets/pg_strategy_dsn   (strategy containers, alt role)
  3. /run/secrets/pg_dsn            (manager container)
  4. env TRADING_OPS_DSN / POSTGRES_DSN
"""
# A3.T3: import-tolerance-allowlist:manager-sibling-fallbacks — db sibling import

from __future__ import annotations

import logging
import os
import threading
from datetime import timezone
from pathlib import Path
from typing import Any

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
    """Thin wrapper around the canonical resolver (AUD-025).
    Returns None on miss to preserve graceful-degrade semantics."""
    try:
        from nui.manager.dsn import resolve_dsn_or_none  # package topology (AUD-025)
    except ImportError:
        from dsn import resolve_dsn_or_none  # bare-script topology fallback
    return resolve_dsn_or_none("trading_ops")


def _get_conn():
    """Return a live PG connection, reconnecting on failure. Thread-safe."""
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
            log.warning(f"[pg_trades] connect failed: {exc}")
            _conn = None
            return None


def available() -> bool:
    """True when a PG connection can be obtained right now."""
    return _get_conn() is not None


# ── Row shape adapter ────────────────────────────────────────────────────────

_PG_COLS = (
    "id, strategy_id, symbol, venue, side, pos_dir, "
    "entry_price, exit_price, qty, entry_ts, exit_ts, "
    "entry_ts_ns, exit_ts_ns, "
    "pnl_usdt, pnl_usdt_num, pnl_currency, fee_usdt, fee_usdt_num, status, entry_carry_mult, regime_state, "
    "current_price, current_price_num, upnl_usdt, upnl_usdt_num, last_price_ts, nt_position_id, "
    "pnl_pct, hold_bars, hold_hours, reason, entry_tag, "
    "stake_amount, fee_pct, direction, recon_status, recon_ts, "
    "entry_price_num, exit_price_num, qty_num, "
    "opening_order_id, closing_order_id"
)


def _iso(ts) -> str | None:
    """Serialize a PG timestamp as ISO 8601 with explicit UTC marker.

    PG ``TIMESTAMPTZ`` columns come back as timezone-aware ``datetime``s.
    Stripping the tz (the prior ``strftime("%Y-%m-%dT%H:%M:%S")`` form) makes
    JS ``Date.parse`` interpret the value as the browser's LOCAL time —
    which silently shifts every timestamp by the operator's UTC offset
    (e.g. UTC+4 → every ts looks 4h stale on the dashboard). Always emit
    a ``Z`` suffix or ``+00:00`` so the consumer parses UTC unambiguously.
    """
    if ts is None:
        return None
    try:
        if getattr(ts, "tzinfo", None) is not None:
            return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return ts.strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return str(ts)


def _as_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _is_usdt_pnl_currency(value) -> bool:
    return str(value or "USDT").strip().upper() == "USDT"


def _derived_closed_pnl(
    *,
    direction: str,
    entry_price,
    exit_price,
    qty,
    fee_usdt=0.0,
) -> float | None:
    entry = _as_float(entry_price)
    exit_ = _as_float(exit_price)
    amount = _as_float(qty)
    fee = _as_float(fee_usdt) or 0.0
    if entry is None or exit_ is None or amount is None:
        return None
    if entry <= 0.0 or exit_ <= 0.0 or amount <= 0.0:
        return None
    gross = (exit_ - entry) * amount
    if str(direction or "").lower() == "short":
        gross = -gross
    return gross - fee


_DERIVED_PNL_SQL = """
CASE
  WHEN upper(COALESCE(pnl_currency, 'USDT')) = 'USDT'
   AND pnl_usdt_num IS NOT NULL THEN pnl_usdt_num
  WHEN upper(COALESCE(pnl_currency, 'USDT')) = 'USDT'
   AND pnl_usdt IS NOT NULL THEN pnl_usdt::numeric
  WHEN upper(COALESCE(pnl_currency, 'USDT')) = 'USDT'
   AND COALESCE(exit_price_num, exit_price::numeric) IS NOT NULL
   AND COALESCE(entry_price_num, entry_price::numeric) IS NOT NULL
   AND COALESCE(qty_num, qty::numeric) IS NOT NULL
   AND COALESCE(entry_price_num, entry_price::numeric) > 0
   AND COALESCE(exit_price_num, exit_price::numeric) > 0
   AND COALESCE(qty_num, qty::numeric) > 0
  THEN (
    (COALESCE(exit_price_num, exit_price::numeric) - COALESCE(entry_price_num, entry_price::numeric)) *
    COALESCE(qty_num, qty::numeric) *
    CASE
      WHEN lower(COALESCE(direction, CASE WHEN pos_dir < 0 THEN 'short' ELSE 'long' END)) = 'short'
      THEN -1 ELSE 1
    END
  ) - COALESCE(fee_usdt_num, fee_usdt::numeric, 0)
  ELSE NULL
END
"""


_DERIVED_PNL_PCT_SQL = """
CASE
  WHEN upper(COALESCE(pnl_currency, 'USDT')) = 'USDT'
   AND pnl_pct IS NOT NULL THEN pnl_pct
  WHEN upper(COALESCE(pnl_currency, 'USDT')) = 'USDT'
   AND COALESCE(exit_price_num, exit_price::numeric) IS NOT NULL
   AND COALESCE(entry_price_num, entry_price::numeric) IS NOT NULL
   AND COALESCE(entry_price_num, entry_price::numeric) > 0
   AND COALESCE(exit_price_num, exit_price::numeric) > 0
  THEN (
    ((COALESCE(exit_price_num, exit_price::numeric) - COALESCE(entry_price_num, entry_price::numeric)) /
      COALESCE(entry_price_num, entry_price::numeric)) *
    CASE
      WHEN lower(COALESCE(direction, CASE WHEN pos_dir < 0 THEN 'short' ELSE 'long' END)) = 'short'
      THEN -1 ELSE 1
    END
  )
  ELSE NULL
END
"""


def _pg_row_to_sqlite_shape(r: dict) -> dict:
    """Convert a PG live_trades row to the dict shape the UI contract expects.

    W2-004: Now reads native columns (direction, pnl_pct, hold_bars, hold_hours,
    reason, entry_tag, stake_amount, fee_pct) when available; falls back to
    derivation from legacy columns for pre-migration rows.

    UI contract columns:
        id, strategy_id, symbol, direction, entry_price, exit_price,
        entry_time, exit_time, pnl_pct, pnl_abs, hold_bars, hold_hours,
        status, reason, entry_tag, stake_amount, amount, fee_pct
    """
    # W2-004: Use native direction column if available, else derive from pos_dir/side
    direction = r.get("direction")
    if not direction:
        pos_dir = r.get("pos_dir")
        if pos_dir is None:
            side = (r.get("side") or "").lower()
            direction = "short" if side in ("sell", "short") else "long"
        else:
            direction = "long" if int(pos_dir) >= 1 else "short"
    direction = str(direction).strip().lower()
    if direction == "buy":
        direction = "long"
    elif direction == "sell":
        direction = "short"

    # T-P2-03: prefer the NUMERIC(20,8) companion; fall back to the float column
    # (self-guarding over rows not yet backfilled/dual-written). Coerce to float AT
    # selection: a Decimal companion on one column + a float fallback on a sibling
    # would otherwise collide downstream (stake_amount = qty * entry_price) →
    # TypeError out of fetch_*_trades (R1 audit HIGH). The JSON boundary casts to
    # float anyway, so no precision is lost that display would have kept.
    entry_price = _as_float(r.get("entry_price_num"))
    if entry_price is None:
        entry_price = _as_float(r.get("entry_price"))
    entry_price = entry_price or 0.0
    exit_price = _as_float(r.get("exit_price_num"))
    if exit_price is None:
        exit_price = _as_float(r.get("exit_price"))
    qty = _as_float(r.get("qty_num"))
    if qty is None:
        qty = _as_float(r.get("qty"))
    qty = qty or 0.0
    pnl_currency_is_usdt = _is_usdt_pnl_currency(r.get("pnl_currency"))
    pnl_abs = _as_float(r.get("pnl_usdt_num")) if pnl_currency_is_usdt else None
    if pnl_currency_is_usdt and pnl_abs is None:
        pnl_abs = _as_float(r.get("pnl_usdt"))
    fee_usdt = _as_float(r.get("fee_usdt_num"))
    if fee_usdt is None:
        fee_usdt = _as_float(r.get("fee_usdt"))
    fee_usdt = fee_usdt or 0.0
    status = (r.get("status") or "").lower()
    upnl = _as_float(r.get("upnl_usdt_num"))
    if upnl is None:
        upnl = _as_float(r.get("upnl_usdt"))
    current_price = _as_float(r.get("current_price_num"))
    if current_price is None:
        current_price = _as_float(r.get("current_price"))

    # W2-004: Use native stake_amount if available, else derive
    stake_amount = r.get("stake_amount")
    if stake_amount is None and qty and entry_price:
        stake_amount = qty * entry_price

    # W2-004: Use native pnl_pct if available, else derive from prices
    pnl_pct = r.get("pnl_pct")
    if not pnl_currency_is_usdt:
        pnl_pct = None
    elif pnl_pct is None:
        if exit_price is not None and entry_price:
            raw = (float(exit_price) - float(entry_price)) / float(entry_price)
            if direction == "short":
                raw = -raw
            pnl_pct = raw
        elif status == "open" and current_price is not None and entry_price:
            raw = (float(current_price) - float(entry_price)) / float(entry_price)
            if direction == "short":
                raw = -raw
            pnl_pct = raw

    # For open rows, project live uPnL into pnl_abs so the UI sees non-zero running PnL.
    if status == "open" and upnl is not None:
        pnl_abs = float(upnl)
    elif pnl_currency_is_usdt and pnl_abs is None:
        pnl_abs = _derived_closed_pnl(
            direction=direction,
            entry_price=entry_price,
            exit_price=exit_price,
            qty=qty,
            fee_usdt=fee_usdt,
        )

    # W2-004: Use native fee_pct if available, else derive
    fee_pct = r.get("fee_pct")
    if fee_pct is None and stake_amount and stake_amount > 0 and fee_usdt:
        fee_pct = float(fee_usdt) / float(stake_amount) * 100.0

    # W2-004: Use native hold_hours if available, else derive from timestamps
    hold_hours = r.get("hold_hours")
    if hold_hours is None:
        entry_ts = r.get("entry_ts")
        exit_ts = r.get("exit_ts")
        if entry_ts is not None and exit_ts is not None:
            try:
                hold_hours = (exit_ts - entry_ts).total_seconds() / 3600.0
            except Exception:
                hold_hours = None

    return {
        "id": r.get("id"),
        "strategy_id": r.get("strategy_id"),
        "symbol": r.get("symbol"),
        "direction": direction,
        "entry_price": float(entry_price) if entry_price is not None else None,
        "exit_price": float(exit_price) if exit_price is not None else None,
        "entry_time": _iso(r.get("entry_ts")),
        "exit_time": _iso(r.get("exit_ts")),
        "pnl_pct": pnl_pct,
        "pnl_abs": float(pnl_abs) if pnl_abs is not None else None,
        "hold_bars": r.get("hold_bars"),
        "hold_hours": hold_hours,
        "status": r.get("status"),
        "reason": r.get("reason"),
        "entry_tag": r.get("entry_tag"),
        "stake_amount": float(stake_amount) if stake_amount is not None else None,
        "amount": float(qty) if qty is not None else None,
        "fee_pct": fee_pct,
        "nt_position_id": r.get("nt_position_id"),
        # Operator-facing labels for the two positive open-row stamps:
        #   cache_verified → matched NT-cache truth this cycle (cache-level)
        #   venue_present  → observed HELD on the venue this window (venue-level,
        #                    stronger; the Layer 2 stamp for EXTERNAL-tagged rows that
        #                    are real on the venue but invisible to the strategy cache)
        # NULL still means genuinely-unreconciled → "pending"; all other statuses pass
        # through unchanged. Display-layer only — raw DB value is not modified.
        "recon_status": {
            "cache_verified": "reconciled (cache)",
            "venue_present": "verified (venue)",
        }.get(r.get("recon_status"), r.get("recon_status") or "pending"),
        "recon_ts": _iso(r.get("recon_ts")),
        "current_price": float(current_price) if current_price is not None else None,
        "last_price_ts": _iso(r.get("last_price_ts")),
        # Aliases for SSE merge + UI rendering compatibility
        "last_price": float(current_price) if current_price is not None else None,
        "unrealized_pnl": float(upnl) if status == "open" and upnl is not None else None,
        "instrument_id": r.get("symbol"),  # SSE upnl_tick matches on instrument_id
        "open_rate": float(entry_price) if entry_price else None,  # UI rendering alias
    }


def _query(sql: str, params: tuple = ()) -> list[dict]:
    conn = _get_conn()
    if conn is None:
        return []
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]
    except Exception as exc:
        log.warning(f"[pg_trades] query failed: {exc}")
        return []


# ── Public API ───────────────────────────────────────────────────────────────

def fetch_open_trades(strategy_id: str | None = None) -> list[dict]:
    """Open trades — all strategies (strategy_id=None) or one.

    Items 38 + 53: enriches each row with the per-leg stop_price and atr
    that strategies publish to metadata (`{SYM}_{dir}_sl` / `_atr`) plus
    derived notional_usd and slice_pct so the dashboard's Open Positions
    table can render the SL · dist / ATR(14) / Capital blocked columns
    without falling back to "—".
    """
    if strategy_id is None:
        sql = f"SELECT {_PG_COLS} FROM live_trades WHERE status='open' ORDER BY entry_ts"
        rows = _query(sql)
    else:
        sql = f"SELECT {_PG_COLS} FROM live_trades WHERE strategy_id=%s AND status='open' ORDER BY entry_ts"
        rows = _query(sql, (strategy_id,))
    shaped = [_pg_row_to_sqlite_shape(r) for r in rows]
    if not shaped:
        return shaped

    sids = {row["strategy_id"] for row in shaped if row.get("strategy_id")}
    sids_list = list(sids)
    overlay: dict = {}
    initial_equity_by_sid: dict = {}
    if sids_list:
        placeholders = ",".join(["%s"] * len(sids_list))
        meta_rows = _query(
            f"SELECT strategy_id, key, value FROM metadata "
            f"WHERE strategy_id IN ({placeholders}) "
            f"AND (key LIKE '%%_sl' OR key LIKE '%%_atr')",
            tuple(sids_list),
        )
        for r in meta_rows:
            key = str(r.get("key") or "").strip()
            if "_" not in key:
                continue
            # key form: "{SYMBOL}_{long|short}_{sl|atr}"
            parts = key.rsplit("_", 2)
            if len(parts) != 3:
                continue
            sym, direction, kind = parts
            if direction not in ("long", "short") or kind not in ("sl", "atr"):
                continue
            try:
                val = float(r.get("value") or 0.0)
            except (TypeError, ValueError):
                continue
            overlay.setdefault(r["strategy_id"], {}).setdefault((sym.upper(), direction), {})[kind] = val
        eq_rows = _query(
            f"SELECT id, initial_equity FROM strategies WHERE id IN ({placeholders})",
            tuple(sids_list),
        )
        for r in eq_rows:
            try:
                initial_equity_by_sid[r["id"]] = float(r.get("initial_equity") or 0.0)
            except (TypeError, ValueError):
                pass

    for row in shaped:
        sid = row.get("strategy_id")
        sym = (row.get("symbol") or "").upper().split(".")[0]
        # Live spot symbols sometimes carry the BASE only (e.g. "AUDIO"); the
        # metadata keys use the BASE without the USDT/quote suffix. Strategies
        # using PERP IDs (BNBUSDT-PERP.BINANCE) end up with sym like "BNBUSDT-PERP"
        # — strip "USDT" / "USDT-PERP" to match the strategy's metadata convention.
        sym_norm = sym
        for suffix in ("USDT-PERP", "USDT", "USD-PERP", "USD"):
            if sym_norm.endswith(suffix) and sym_norm != suffix:
                sym_norm = sym_norm[: -len(suffix)]
                break
        direction = row.get("direction") or "long"
        keymap = (overlay.get(sid) or {})
        leg = keymap.get((sym, direction)) or keymap.get((sym_norm, direction)) or {}
        stop_val = leg.get("sl")
        atr_val = leg.get("atr")
        if stop_val is not None:
            row["stop_price"] = stop_val
        if atr_val is not None:
            row["atr"] = atr_val
        # Capital blocked: live notional from current_price × qty (falls back
        # to entry_price). slice_pct uses initial_equity as the denominator
        # so the operator can see how much of the YAML-allocated slice each
        # leg is locking up.
        ref_price = row.get("current_price") or row.get("entry_price") or 0.0
        qty = row.get("amount") or 0.0
        try:
            notional = abs(float(qty) * float(ref_price))
        except (TypeError, ValueError):
            notional = 0.0
        row["notional_usd"] = notional
        slice_eq = initial_equity_by_sid.get(sid) or 0.0
        row["slice_pct"] = (notional / slice_eq * 100.0) if slice_eq > 0 else None

    return shaped


def fetch_trades(
    strategy_id: str,
    status: str = "closed",
    limit: int = 500,
    offset: int = 0,
    symbol: str | None = None,
    direction: str | None = None,
) -> tuple[list[dict], int]:
    """Paged strategy trade history. Returns (rows, total_count)."""
    where = ["strategy_id=%s"]
    params: list[Any] = [strategy_id]
    if status != "all":
        where.append("status=%s")
        params.append(status)
    if symbol:
        where.append("symbol ILIKE %s")
        params.append(f"%{symbol}%")
    if direction:
        where.append("pos_dir=%s")
        params.append(1 if direction == "long" else -1)
    where_sql = " AND ".join(where)

    rows = _query(
        f"SELECT {_PG_COLS} FROM live_trades WHERE {where_sql} "
        f"ORDER BY entry_ts DESC LIMIT %s OFFSET %s",
        tuple(params + [limit, offset]),
    )
    count_rows = _query(
        f"SELECT COUNT(*) AS n FROM live_trades WHERE {where_sql}",
        tuple(params),
    )
    total = int(count_rows[0]["n"]) if count_rows else 0
    return [_pg_row_to_sqlite_shape(r) for r in rows], total


def fetch_trade(strategy_id: str, trade_id: int) -> dict | None:
    rows = _query(
        f"SELECT {_PG_COLS} FROM live_trades WHERE strategy_id=%s AND id=%s",
        (strategy_id, trade_id),
    )
    return _pg_row_to_sqlite_shape(rows[0]) if rows else None


def fetch_trade_by_nt_position_id(strategy_id: str, nt_position_id: str) -> dict | None:
    """Look up a single live_trades row by NT position id string.

    Used by manager.reduce_position / force_exit when callers pass an NT-side
    PositionId (e.g. "ATV11-DOGE-1-LONG") rather than the integer PK.
    Returns the same column projection as fetch_trade.

    3G-A H1: ``nt_position_id`` is NOT unique per strategy — the partial unique
    index only covers ``status='open'``, and init-38 de-duplication leaves older
    ``reconciled_closed`` rows that KEEP their original ``nt_position_id``. So a
    plain ``rows[0]`` could return a CLOSED duplicate while an OPEN row exists,
    making a force_exit resolve the wrong PK and silently no-op on a live
    position. Prefer the OPEN row, then the newest id — matching the SDK writer's
    ``ORDER BY id DESC LIMIT 1`` disambiguation (pg_trade_writer).
    """
    rows = _query(
        f"SELECT {_PG_COLS} FROM live_trades "
        "WHERE strategy_id=%s AND nt_position_id=%s "
        "ORDER BY (status='open') DESC, id DESC LIMIT 1",
        (strategy_id, nt_position_id),
    )
    return _pg_row_to_sqlite_shape(rows[0]) if rows else None


def fetch_trades_since(last_id: int) -> list[dict]:
    """For SSE: rows newer than ``last_id`` across all strategies."""
    rows = _query(
        f"SELECT {_PG_COLS} FROM live_trades WHERE id > %s ORDER BY id",
        (last_id,),
    )
    return [_pg_row_to_sqlite_shape(r) for r in rows]


def max_trade_id() -> int:
    rows = _query("SELECT COALESCE(MAX(id), 0) AS m FROM live_trades")
    return int(rows[0]["m"]) if rows else 0


def counts(strategy_id: str) -> dict[str, int]:
    """Open and closed counts for a strategy."""
    rows = _query(
        "SELECT status, COUNT(*) AS n FROM live_trades "
        "WHERE strategy_id=%s GROUP BY status",
        (strategy_id,),
    )
    out = {"open": 0, "closed": 0}
    for r in rows:
        s = (r.get("status") or "").lower()
        if s.startswith("open"):
            out["open"] += int(r["n"])
        else:
            out["closed"] += int(r["n"])
    return out


def fetch_closed_pnl_series(strategy_id: str) -> list[dict]:
    """Closed trades' pnl metrics for performance endpoints.

    STATUS-WIDEN 2026-04-26: include 'reconciled_closed' alongside 'closed'.
    The V2 migration left ~42 rows in `reconciled_closed` state — without
    them the /profit endpoint missed all pre-cutover trades, so the dashboard
    7d / MTD PnL tiles silently undercounted.
    """
    rows = _query(
        f"SELECT {_PG_COLS} FROM live_trades "
        "WHERE strategy_id=%s AND status IN ('closed','reconciled_closed') "
        "ORDER BY entry_ts",
        (strategy_id,),
    )
    return [_pg_row_to_sqlite_shape(r) for r in rows]


# ── Aggregations for /performance, /entries, /exits, /mix_tags ───────────────
#
# PG `live_trades` carries absolute PnL (pnl_usdt) and entry/exit prices; the
# pct figure is derived by the row-shape adapter. We aggregate over that
# derived pct so the UI sees the same numbers as the per-trade rows it renders.

def _is_winner(r: dict) -> bool:
    p = r.get("pnl_pct")
    if p is None:
        p = r.get("pnl_abs")
    return p is not None and p > 0


def _safe_avg(vals: list[float]) -> float:
    clean = [v for v in vals if v is not None]
    if not clean:
        return 0.0
    return sum(clean) / len(clean)


def _safe_sum(vals: list[float]) -> float:
    return sum(v for v in vals if v is not None) or 0.0


def _period_row(bucket_key: str, r: dict) -> dict:
    trade_count = int(r.get("trade_count") or 0)
    known_count = int(r.get("known_count") or 0)
    unknown_count = int(r.get("unknown_count") or 0)
    return {
        bucket_key: str(r[bucket_key]),
        "profit_abs": float(r.get("profit_abs") or 0),
        "profit_pct": float(r.get("profit_pct") or 0),
        "trade_count": trade_count,
        "known_count": known_count,
        "unknown_count": unknown_count,
        "coverage": {
            "known": known_count,
            "unknown": unknown_count,
            "total": trade_count,
            "degraded": unknown_count > 0,
        },
    }


def perf_by_symbol(strategy_id: str) -> list[dict]:
    """Return [{symbol, count, total_pnl, avg_pnl, wins}, ...] sorted by total_pnl desc."""
    rows = fetch_closed_pnl_series(strategy_id)
    buckets: dict[str, list[dict]] = {}
    for r in rows:
        sym = r.get("symbol") or ""
        buckets.setdefault(sym, []).append(r)
    out = []
    for sym, group in buckets.items():
        pcts = [g.get("pnl_pct") for g in group]
        out.append({
            "symbol":    sym,
            "count":     len(group),
            "total_pnl": _safe_sum(pcts),
            "avg_pnl":   _safe_avg(pcts),
            "wins":      sum(1 for g in group if _is_winner(g)),
        })
    out.sort(key=lambda d: d["total_pnl"], reverse=True)
    return out


def perf_by_entry_tag(strategy_id: str, pair: str | None = None) -> list[dict]:
    rows = [r for r in fetch_closed_pnl_series(strategy_id)
            if pair is None or r.get("symbol") == pair]
    buckets: dict[str, list[dict]] = {}
    for r in rows:
        buckets.setdefault(r.get("entry_tag") or "", []).append(r)
    out = []
    for tag, group in buckets.items():
        pcts = [g.get("pnl_pct") for g in group]
        out.append({
            "entry_tag": tag,
            "count":     len(group),
            "avg_pnl":   _safe_avg(pcts),
            "wins":      sum(1 for g in group if _is_winner(g)),
        })
    out.sort(key=lambda d: d["count"], reverse=True)
    return out


def perf_by_exit_reason(strategy_id: str, pair: str | None = None) -> list[dict]:
    rows = [r for r in fetch_closed_pnl_series(strategy_id)
            if pair is None or r.get("symbol") == pair]
    buckets: dict[str, list[dict]] = {}
    for r in rows:
        buckets.setdefault(r.get("reason") or "", []).append(r)
    out = []
    for reason, group in buckets.items():
        pcts = [g.get("pnl_pct") for g in group]
        out.append({
            "reason":  reason,
            "count":   len(group),
            "avg_pnl": _safe_avg(pcts),
            "wins":    sum(1 for g in group if _is_winner(g)),
        })
    out.sort(key=lambda d: d["count"], reverse=True)
    return out


def perf_by_mix_tags(strategy_id: str, pair: str | None = None) -> list[dict]:
    rows = [r for r in fetch_closed_pnl_series(strategy_id)
            if pair is None or r.get("symbol") == pair]
    buckets: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        key = (r.get("entry_tag") or "", r.get("reason") or "")
        buckets.setdefault(key, []).append(r)
    out = []
    for (tag, reason), group in buckets.items():
        pcts = [g.get("pnl_pct") for g in group]
        out.append({
            "entry_tag": tag,
            "reason":    reason,
            "count":     len(group),
            "avg_pnl":   _safe_avg(pcts),
            "wins":      sum(1 for g in group if _is_winner(g)),
        })
    out.sort(key=lambda d: d["count"], reverse=True)
    return out


# ── W2-004: Additional analytics for manager endpoints ────────────────────────

def profit_stats(strategy_id: str) -> dict:
    """Closed trade stats: win rate, avg pnl, total, counts.

    Replaces the SQLite inline query in /profit endpoint.
    """
    rows = fetch_closed_pnl_series(strategy_id)
    if not rows:
        return {
            "trade_count": 0, "open_count": 0,
            "profit_closed_pct": 0.0, "profit_abs": 0.0,
            "avg_pnl_pct": 0.0, "best": 0.0, "worst": 0.0,
            "win_rate": 0.0,
        }
    pcts = [r.get("pnl_pct") for r in rows if r.get("pnl_pct") is not None]
    abs_vals = [r.get("pnl_abs") for r in rows if r.get("pnl_abs") is not None]
    wins = sum(1 for p in pcts if p and p > 0)
    open_rows = fetch_open_trades(strategy_id)
    return {
        "trade_count": len(rows),
        "open_count": len(open_rows),
        "profit_closed_pct": _safe_sum(pcts),
        "profit_abs": _safe_sum(abs_vals),
        "avg_pnl_pct": _safe_avg(pcts),
        "best": max(pcts) if pcts else 0.0,
        "worst": min(pcts) if pcts else 0.0,
        "win_rate": wins / len(pcts) if pcts else 0.0,
    }


def profit_by_direction(strategy_id: str) -> dict:
    """PnL split by direction (long vs short).

    Replaces the SQLite inline query in /profit/direction endpoint.
    """
    rows = fetch_closed_pnl_series(strategy_id)

    def _dir_stats(direction: str | None = None):
        filtered = rows if direction is None else [
            r for r in rows if r.get("direction") == direction
        ]
        pcts = [r.get("pnl_pct") for r in filtered if r.get("pnl_pct") is not None]
        abs_vals = [r.get("pnl_abs") for r in filtered if r.get("pnl_abs") is not None]
        wins = sum(1 for p in pcts if p and p > 0)
        return {
            "trade_count": len(filtered),
            "profit_pct": _safe_sum(pcts),
            "profit_abs": _safe_sum(abs_vals),
            "avg_pnl_pct": _safe_avg(pcts),
            "win_rate": wins / len(pcts) if pcts else 0.0,
        }

    return {
        "all": _dir_stats(),
        "long": _dir_stats("long"),
        "short": _dir_stats("short"),
    }


def exit_reason_stats(strategy_id: str) -> list[dict]:
    """Group by exit reason with count, avg_pnl, wins.

    Replaces the SQLite inline query in /profit/exit_reasons endpoint.
    """
    rows = fetch_closed_pnl_series(strategy_id)
    buckets: dict[str, list[dict]] = {}
    for r in rows:
        reason = r.get("reason") or "unknown"
        buckets.setdefault(reason, []).append(r)
    out = []
    for reason, group in buckets.items():
        pcts = [g.get("pnl_pct") for g in group if g.get("pnl_pct") is not None]
        out.append({
            "reason": reason,
            "cnt": len(group),
            "avg_pnl": _safe_avg(pcts),
            "wins": sum(1 for p in pcts if p and p > 0),
        })
    out.sort(key=lambda d: d["cnt"], reverse=True)
    return out


def daily_pnl(strategy_id: str, since_ts: float) -> list[dict]:
    """Daily PnL grouped by exit date.

    Replaces the SQLite strftime/DATE group-by in /profit/daily.
    """
    rows = _query(
        "SELECT date_trunc('day', exit_ts)::date AS day, "
        f"COALESCE(SUM({_DERIVED_PNL_SQL}), 0) AS profit_abs, "
        f"COALESCE(SUM({_DERIVED_PNL_PCT_SQL}), 0) AS profit_pct, "
        f"COUNT({_DERIVED_PNL_SQL}) AS known_count, "
        f"COUNT(*) FILTER (WHERE ({_DERIVED_PNL_SQL}) IS NULL) AS unknown_count, "
        "COUNT(*) AS trade_count "
        "FROM live_trades "
        "WHERE strategy_id=%s AND status IN ('closed','reconciled_closed') "
        "AND exit_ts > to_timestamp(%s) "
        "GROUP BY day ORDER BY day DESC",
        (strategy_id, since_ts),
    )
    return [_period_row("day", r) for r in rows]


def weekly_pnl(strategy_id: str, since_ts: float) -> list[dict]:
    """Weekly PnL grouped by ISO week.

    Replaces the SQLite strftime('%Y-W%W') group-by in /profit/weekly.
    """
    rows = _query(
        "SELECT to_char(exit_ts, 'IYYY-\"W\"IW') AS week, "
        f"COALESCE(SUM({_DERIVED_PNL_SQL}), 0) AS profit_abs, "
        f"COUNT({_DERIVED_PNL_SQL}) AS known_count, "
        f"COUNT(*) FILTER (WHERE ({_DERIVED_PNL_SQL}) IS NULL) AS unknown_count, "
        "COUNT(*) AS trade_count "
        "FROM live_trades "
        "WHERE strategy_id=%s AND status IN ('closed','reconciled_closed') "
        "AND exit_ts > to_timestamp(%s) "
        "GROUP BY week ORDER BY week DESC",
        (strategy_id, since_ts),
    )
    return [_period_row("week", r) for r in rows]


def monthly_pnl(strategy_id: str, since_ts: float) -> list[dict]:
    """Monthly PnL grouped by YYYY-MM.

    Replaces the SQLite strftime('%Y-%m') group-by in /profit/monthly.
    """
    rows = _query(
        "SELECT to_char(exit_ts, 'YYYY-MM') AS month, "
        f"COALESCE(SUM({_DERIVED_PNL_SQL}), 0) AS profit_abs, "
        f"COUNT({_DERIVED_PNL_SQL}) AS known_count, "
        f"COUNT(*) FILTER (WHERE ({_DERIVED_PNL_SQL}) IS NULL) AS unknown_count, "
        "COUNT(*) AS trade_count "
        "FROM live_trades "
        "WHERE strategy_id=%s AND status IN ('closed','reconciled_closed') "
        "AND exit_ts > to_timestamp(%s) "
        "GROUP BY month ORDER BY month DESC",
        (strategy_id, since_ts),
    )
    return [_period_row("month", r) for r in rows]


def open_trade_count(strategy_id: str) -> int:
    """Count of open trades for a strategy."""
    rows = _query(
        "SELECT COUNT(*) AS n FROM live_trades "
        "WHERE strategy_id=%s AND status='open'",
        (strategy_id,),
    )
    return int(rows[0]["n"]) if rows else 0


def data_flow_health(strategy_id: str, fresh_window_secs: int = 60) -> dict:
    """Per-strategy data flow health derived from live_trades.last_price_ts.

    Surfaces whether the bridge actor is actually receiving and persisting
    mark/trade ticks for every open position. A healthy strategy has
    fresh_count == open_count and max_stale_secs <= fresh_window_secs.

    Stale positions (last_price_ts > fresh_window_secs old, or NULL) almost
    always indicate one of:
      - bridge actor never subscribed to the symbol's data stream
        (e.g. cache empty + symbol absent from open live_trades at seed time)
      - upstream Binance demo endpoint silent
      - nt_position_id mismatch causing the UPDATE to no-op (legacy bug,
        fixed 2026-04-25)
    """
    rows = _query(
        """
        SELECT
            COUNT(*)::int AS open_count,
            COUNT(*) FILTER (WHERE last_price_ts > NOW() - (%s || ' seconds')::interval)::int AS fresh_count,
            COUNT(*) FILTER (WHERE last_price_ts IS NULL)::int AS null_ts_count,
            EXTRACT(EPOCH FROM (NOW() - MIN(last_price_ts)))::int AS max_stale_secs,
            COUNT(DISTINCT symbol)::int AS open_symbols
        FROM live_trades
        WHERE strategy_id = %s AND status = 'open'
        """,
        (str(fresh_window_secs), strategy_id),
    )
    base = dict(rows[0]) if rows else {
        "open_count": 0, "fresh_count": 0, "null_ts_count": 0,
        "max_stale_secs": None, "open_symbols": 0,
    }
    base["stale_count"] = (base["open_count"] or 0) - (base["fresh_count"] or 0)
    base["fresh_window_secs"] = fresh_window_secs

    # Per-symbol breakdown (which symbols are stale and how stale)
    sym_rows = _query(
        """
        SELECT
            symbol,
            COUNT(*)::int AS legs,
            EXTRACT(EPOCH FROM (NOW() - MIN(last_price_ts)))::int AS stale_secs,
            COUNT(*) FILTER (WHERE last_price_ts IS NULL)::int AS null_legs
        FROM live_trades
        WHERE strategy_id = %s AND status = 'open' AND symbol IS NOT NULL
        GROUP BY symbol
        ORDER BY symbol
        """,
        (strategy_id,),
    )
    base["symbols"] = [
        {
            "symbol": r["symbol"],
            "legs": int(r["legs"]),
            "stale_secs": int(r["stale_secs"]) if r.get("stale_secs") is not None else None,
            "null_legs": int(r["null_legs"]),
            "fresh": (r.get("stale_secs") is not None and int(r["stale_secs"]) <= fresh_window_secs and int(r["null_legs"]) == 0),
        }
        for r in sym_rows
    ]
    base["fresh_symbols"] = sum(1 for s in base["symbols"] if s["fresh"])
    base["stale_symbols_list"] = [s["symbol"] for s in base["symbols"] if not s["fresh"]]
    return base


def summary_stats(strategy_ids: list[str]) -> dict[str, dict]:
    """Per-strategy summary for the /summary endpoint.

    Returns {strategy_id: {trade_count, pnl_pcts, ...}} for each id.
    """
    out: dict[str, dict] = {}
    for sid in strategy_ids:
        rows = fetch_closed_pnl_series(sid)
        pcts = [r.get("pnl_pct") for r in rows if r.get("pnl_pct") is not None]
        abs_vals = [r.get("pnl_abs") for r in rows if r.get("pnl_abs") is not None]
        bars = [r.get("hold_bars") for r in rows if r.get("hold_bars") is not None]
        exit_times = [r.get("exit_time") for r in rows if r.get("exit_time")]
        wins = sum(1 for p in pcts if p and p > 0)
        out[sid] = {
            "trade_count": len(rows),
            "pnl_pcts": pcts,
            "pnl_abs_vals": abs_vals,
            "hold_bars": bars,
            "wins": wins,
            "latest_exit": max(exit_times) if exit_times else None,
        }
    return out
