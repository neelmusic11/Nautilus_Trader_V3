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

# recon_status values the NS bridge (strategies/shared/nui_bridge_actor.py) writes
# for reconciliation-cleanup closes that are NOT realized fills. These set
# ``status='closed'`` but the cleanup path does not compute ``pnl_usdt``:
#   * ``cross_strategy_orphan`` — a position with a NETTING-default (non-strategy-
#     prefixed) PositionId, treated as belonging to no strategy on the shared
#     venue account. (bridge: ``cross_strategy_orphan`` close)
#   * ``cache_says_closed`` — this strategy's own row whose NT cache counterpart
#     went flat with no captured closing fill. (bridge: ``cache_says_closed``)
#   * ``cross_strategy_duplicate_owner`` — the shared account has a newer sibling
#     strategy row for the same symbol/direction, so the stale owner row is closed
#     without realized P&L.
#   * ``venue_absent_closed`` — signed broker/venue truth says the position is
#     absent, so the bridge closes the row as bookkeeping without a fill event.
#
# When such a row has NULL ``pnl_usdt`` it carries no P&L signal, yet the
# breakers were counting it as a "real close with missing P&L data": that
# inflated the NULL-pnl denominator and tripped the >50%-NULL data-quality skip,
# leaving the strategy's GENUINE closes un-evaluated. 2026-06-21 S8 incident: 11
# of 20 closed rows were NULL-pnl ``cross_strategy_orphan`` → BOTH the daily-loss
# and consec-loss breakers skipped S8 every cycle (only the −15% drawdown breaker
# remained). [Root cause of the mislabel was an NS bug — S8's own positions were
# wrongly tagged ``cross_strategy_orphan`` because ``S8-ELLIOT-`` was missing from
# the bridge's STRATEGY_PREFIX_TOKENS; fixed separately in Nautilus_Strategies.
# This guard is the consumer-side defence-in-depth.]
#
# NULL-CONDITIONAL by design: a cleanup row is excluded ONLY when its
# ``pnl_usdt`` is NULL. If a row with one of these statuses ever carries a REAL
# ``pnl_usdt`` (e.g. a realized close that a later recon cycle relabelled — the
# live S8 ``-0.22`` row), it is KEPT and COUNTED. Excluding on status alone would
# drop a real loss from the breakers — the dangerous direction for a safety
# mechanism. Normal fill closes (``recon_status IS NULL``) and the authoritative
# ``event_closed`` writeback carry ``pnl_usdt`` and are never matched. Bridge
# closes that set ``status='reconciled_closed'`` (ghost / duplicate /
# ownership_pruned) are already excluded by the queries' ``status='closed'``
# filter. Tight denylist: a missed cleanup status only degrades to the existing
# fail-safe (skip + operator WARN). If the bridge adds another ``status='closed'``
# non-fill writer, extend this set (cross-repo coupling: the writers are
# enumerated in nui_bridge_actor's reconciliation block).
_NON_PNL_RECON_CLOSE_STATUSES: tuple[str, ...] = (
    "cross_strategy_orphan",
    "cache_says_closed",
    "cross_strategy_duplicate_owner",
    "venue_absent_closed",
)

# Trusted-literal SQL fragment (constants above are hard-coded, never user input)
# excluding ONLY the NULL-pnl reconciliation-cleanup closes from a ``live_trades``
# scan. NOT(status-in-set AND pnl IS NULL) keeps: normal fill closes (NULL
# recon_status), event_closed (real pnl), AND any cleanup-status row that does
# carry a real pnl (never hide a real loss).
_EXCLUDE_NON_PNL_RECON_SQL: str = (
    "NOT (COALESCE(recon_status, '') IN ("
    + ", ".join("'" + _s + "'" for _s in _NON_PNL_RECON_CLOSE_STATUSES)
    + ") AND pnl_usdt IS NULL)"
)

_DERIVED_REALIZED_PNL_SQL = """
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


def _read_dsn() -> str | None:
    """Resolve PG DSN via canonical resolver (AUD-025). Returns None on miss
    so the caller can skip the live-trades stream gracefully.

    The canonical resolver checks Docker secrets first (V3 pattern), then
    *_FILE env pointers (V3 native + dev), then direct *_DSN env vars
    (dev/test). The legacy V2 fixed paths (/run/secrets/trading_ops_dsn,
    /run/secrets/pg_strategy_dsn) are included in the trading_ops chain
    for back-compat with operator setups migrated from V2."""
    from dsn import resolve_dsn_or_none
    return resolve_dsn_or_none("trading_ops")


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


def _open_upnl(row: dict) -> float | None:
    raw = row.get("upnl_usdt_num")
    if raw is None:
        raw = row.get("upnl_usdt")
    if raw is None:
        raw = row.get("unrealized_pnl")
    if raw is None:
        return None
    try:
        return float(raw)
    except Exception:
        return None


def get_open_positions_all() -> list[dict]:
    """All open positions across strategies, in queries.get_open_positions() shape."""
    rows = _query(
        "SELECT strategy_id, symbol, pos_dir, side, entry_price, current_price, "
        "       entry_ts, qty, upnl_usdt, upnl_usdt_num "
        "FROM live_trades WHERE status='open' ORDER BY strategy_id, entry_ts"
    )
    out = []
    now_ns = time.time() * 1e9
    for r in rows:
        entry_ns = _ts_to_ns(r.get("entry_ts"))
        held_h = (now_ns - entry_ns) / 1e9 / 3600.0 if entry_ns else 0.0
        upnl = _open_upnl(r)
        out.append({
            "strategy_id":  r.get("strategy_id"),
            "symbol":       r.get("symbol"),
            "direction":    _direction(r),
            "entry_price":  float(r.get("entry_price") or 0.0),
            "current_price": float(r.get("current_price") or 0.0),
            "unrealized_pnl": upnl,
            "upnl_usdt":    upnl,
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
        "SELECT symbol, pos_dir, side, entry_price, current_price, entry_ts, "
        "       qty, upnl_usdt, upnl_usdt_num "
        "FROM live_trades WHERE strategy_id=%s AND status='open' ORDER BY entry_ts",
        (strategy_id,),
    )
    out = []
    now_ns = time.time() * 1e9
    for r in rows:
        entry_ns = _ts_to_ns(r.get("entry_ts"))
        held_h = (now_ns - entry_ns) / 1e9 / 3600.0 if entry_ns else 0.0
        upnl = _open_upnl(r)
        out.append({
            "strategy_id":  strategy_id,
            "symbol":       r.get("symbol"),
            "direction":    _direction(r),
            "entry_price":  float(r.get("entry_price") or 0.0),
            "current_price": float(r.get("current_price") or 0.0),
            "unrealized_pnl": upnl,
            "upnl_usdt":    upnl,
            "entry_dt":     _ns_to_utc(entry_ns),
            "bars_held":    0,
            "held_h":       round(held_h, 1),
            "current_stop": 0.0,
            "weight":       0.0,
        })
    return out


def get_unrealized_pnl_open_all() -> dict[str, float]:
    """Unrealized open-position PnL per strategy in absolute USDT.

    This is the Telegram counterpart to NUI's open-position display:
    NUI reads ``live_trades.upnl_usdt`` and projects it into open-row
    ``pnl_abs``. Keep this helper on the same PG source so live status messages
    do not confuse closed realized PnL with current open uPnL.
    """
    rows = _query(
        "SELECT strategy_id, "
        "       COALESCE(SUM(COALESCE(upnl_usdt_num, upnl_usdt::numeric)), 0.0) "
        "       AS unrealized_pnl "
        "FROM live_trades WHERE status='open' GROUP BY strategy_id"
    )
    out: dict[str, float] = {}
    for r in rows:
        sid = r.get("strategy_id")
        if not sid:
            continue
        out[sid] = float(r.get("unrealized_pnl") or 0.0)
    return out


def get_unrealized_pnl_open_for(strategy_id: str) -> float:
    """Single-strategy open uPnL in absolute USDT."""
    rows = _query(
        "SELECT COALESCE(SUM(COALESCE(upnl_usdt_num, upnl_usdt::numeric)), 0.0) "
        "       AS unrealized_pnl "
        "FROM live_trades WHERE strategy_id=%s AND status='open'",
        (strategy_id,),
    )
    if not rows:
        return 0.0
    return float(rows[0].get("unrealized_pnl") or 0.0)


def get_pnl_today_all() -> dict[str, float]:
    """Realized PnL today per strategy, returned as a FRACTION of stake.

    PG stores ``pnl_usdt`` (absolute USDT). Per-trade fractional return is
    ``pnl_usdt / (entry_price * qty)``. Returns are summed across the
    strategy's closed trades for the current UTC day.

    Unit contract: ALL callers in this codebase compare against
    ``DAILY_LOSS_THRESHOLD`` (a fractional value like ``-0.05`` meaning -5%)
    and format with ``:.2%`` / ``:.1%`` (which multiplies by 100 for
    display). This function therefore MUST return fractions, not
    percent-points. Multiplying by 100 here used to produce percent-points
    and silently tripped the kill-switch on every small loss (every -5bp
    closed trade compared "less than -0.05" and fired); see
    ``project_telegram_killswitch_incident_2026_06_04.md``.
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
        frac = (pnl_abs / stake) if stake > 0 else 0.0
        result[sid] = round(result.get(sid, 0.0) + frac, 6)
    return result


def get_pnl_today_for(strategy_id: str) -> float:
    """Same fractional-return contract as ``get_pnl_today_all`` — single strategy."""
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
        total += (pnl_abs / stake) if stake > 0 else 0.0
    return round(total, 6)


def get_realized_pnl_today_usdt_all() -> dict[str, tuple[float, int, int]]:
    """Per-strategy REALIZED ``pnl_usdt`` for the current UTC day + data-quality
    counts, for the CORRECTED daily-loss kill-switch metric.

    Returns ``{strategy_id: (total_pnl_usdt, n_non_null, n_total)}``:
      * ``total_pnl_usdt`` — SUM of non-NULL ``pnl_usdt`` over today's closed
        trades (absolute USDT). The daemon divides this by the strategy's
        ``initial_equity`` to get a true portfolio-loss fraction.
      * ``n_non_null`` / ``n_total`` — non-NULL vs total closed rows today, so
        the daemon can apply the SAME >50%-NULL data-quality skip the
        consec-loss check uses (NULL ``pnl_usdt`` rows are reconciliation /
        cache-projection artifacts that don't represent real P&L).

    Why this exists (2026-06-21 incident): the legacy daily-loss metric
    (``get_pnl_today_all``) summed PER-TRADE fractional returns
    ``Σ(pnl_usdt / (entry_price*qty))``, which is path-dependent on trade COUNT
    and stake sizing — not a portfolio loss. After a restart, many small / recon
    closes summed to a spurious ``-5.61%`` (real loss ``-0.05%``) and false-fired
    the −5% breaker every cooldown. ``get_pnl_today_all`` is retained unchanged
    for the bot's PnL DISPLAY callers; only the kill-switch DECISION uses this
    corrected helper. ``SUM`` ignores NULLs in PG, so ``total_pnl_usdt`` already
    excludes recon-artifact rows; ``COUNT(pnl_usdt)`` counts only non-NULL.
    """
    rows = _query(
        "SELECT strategy_id, "
        "COUNT(*) AS n_total, "
        f"COUNT({_DERIVED_REALIZED_PNL_SQL}) AS n_non_null, "
        # T-P2-03: aggregate the NUMERIC(20,8) companion so the kill-switch
        # daily-loss decision sum is exact; COALESCE(pnl_usdt_num, pnl_usdt::numeric)
        # self-guards rows the writer/backfill hasn't populated yet. Cast to float
        # only at the decision boundary below (float(total_pnl_usdt)).
        f"COALESCE(SUM({_DERIVED_REALIZED_PNL_SQL}), 0.0) AS total_pnl_usdt "
        "FROM live_trades "
        "WHERE status='closed' "
        "AND exit_ts >= date_trunc('day', now() at time zone 'utc') "
        # Exclude NULL-pnl reconciliation-cleanup closes (cross_strategy_orphan /
        # cache_says_closed with no pnl) so they don't inflate the NULL-pnl
        # denominator and trip the daemon's >50%-NULL daily-loss skip (2026-06-21
        # S8 incident). A cleanup-status row that DOES carry a real pnl is kept
        # and summed. See _NON_PNL_RECON_CLOSE_STATUSES.
        "AND (" + _EXCLUDE_NON_PNL_RECON_SQL + f" OR ({_DERIVED_REALIZED_PNL_SQL}) IS NOT NULL) "
        "GROUP BY strategy_id"
    )
    out: dict[str, tuple[float, int, int]] = {}
    for r in rows:
        sid = r.get("strategy_id")
        if not sid:
            continue
        out[sid] = (
            float(r.get("total_pnl_usdt") or 0.0),
            int(r.get("n_non_null") or 0),
            int(r.get("n_total") or 0),
        )
    return out


def _to_float(value) -> float:
    try:
        return float(value or 0.0)
    except Exception:
        return 0.0


def _to_int(value) -> int:
    try:
        return int(value or 0)
    except Exception:
        return 0


def _empty_pnl_statement_row() -> dict[str, float | int]:
    return {
        "realized_pnl": 0.0,
        "realized_pnl_usdt": 0.0,
        "open_unrealized_pnl": 0.0,
        "open_upnl_usdt": 0.0,
        "known_net_pnl": 0.0,
        "known_net_pnl_usdt": 0.0,
        "closed_verified_count": 0,
        "closed_unknown_count": 0,
        "closed_total_count": 0,
        "open_count": 0,
        "open_priced_count": 0,
        "open_unpriced_count": 0,
        "currency": "USDT",
        "conversion_applied": False,
        "closed_pnl_coverage": {"verified": 0, "unknown": 0, "total": 0},
    }


def get_pnl_statement_all(days: int = 1) -> dict[str, dict[str, float | int]]:
    """Operator-facing PnL statement per strategy in absolute USDT.

    This is the Telegram/NUI display counterpart to the kill-switch decision
    helper above. It intentionally reports money values, not summed per-trade
    fractional returns, and it keeps data-quality counts beside the numbers so
    unknown PnL cannot be mistaken for zero.

    ``realized_pnl_usdt`` sums verified non-NULL closed PnL over the requested
    UTC window. ``open_upnl_usdt`` sums currently known open uPnL. ``known_net``
    is only the known subtotal; callers must surface the unknown counts when
    they are non-zero.
    """
    days_i = max(1, int(days or 1))
    if days_i <= 1:
        period_predicate = "exit_ts >= date_trunc('day', now() at time zone 'utc')"
        params: tuple = ()
    else:
        period_predicate = "exit_ts >= now() - (%s || ' days')::interval"
        params = (str(days_i),)

    realized_rows = _query(
        "SELECT strategy_id, "
        "COUNT(*) AS closed_total_count, "
        f"COUNT({_DERIVED_REALIZED_PNL_SQL}) AS closed_verified_count, "
        f"COUNT(*) FILTER (WHERE ({_DERIVED_REALIZED_PNL_SQL}) IS NULL) "
        "  AS closed_unknown_count, "
        f"COALESCE(SUM({_DERIVED_REALIZED_PNL_SQL}), 0.0) "
        "  AS realized_pnl_usdt "
        "FROM live_trades "
        "WHERE status IN ('closed','reconciled_closed') "
        "AND " + period_predicate + " "
        "GROUP BY strategy_id",
        params,
    )
    open_rows = _query(
        "SELECT strategy_id, "
        "COUNT(*) AS open_count, "
        "COUNT(*) FILTER ("
        "  WHERE current_price IS NOT NULL "
        "  AND COALESCE(upnl_usdt_num, upnl_usdt::numeric) IS NOT NULL"
        ") AS open_priced_count, "
        "COUNT(*) FILTER ("
        "  WHERE current_price IS NULL "
        "  OR COALESCE(upnl_usdt_num, upnl_usdt::numeric) IS NULL"
        ") AS open_unpriced_count, "
        "COALESCE(SUM(COALESCE(upnl_usdt_num, upnl_usdt::numeric)), 0.0) "
        "  AS open_upnl_usdt "
        "FROM live_trades "
        "WHERE status='open' "
        "GROUP BY strategy_id",
    )

    out: dict[str, dict[str, float | int]] = {}
    for r in realized_rows:
        sid = r.get("strategy_id")
        if not sid:
            continue
        row = out.setdefault(sid, _empty_pnl_statement_row())
        row["realized_pnl"] = _to_float(r.get("realized_pnl_usdt"))
        # Legacy boundary alias: keep until all Telegram callers read neutral
        # names plus explicit row["currency"].
        row["realized_pnl_usdt"] = row["realized_pnl"]
        row["closed_verified_count"] = _to_int(r.get("closed_verified_count"))
        row["closed_unknown_count"] = _to_int(r.get("closed_unknown_count"))
        row["closed_total_count"] = _to_int(r.get("closed_total_count"))

    for r in open_rows:
        sid = r.get("strategy_id")
        if not sid:
            continue
        row = out.setdefault(sid, _empty_pnl_statement_row())
        row["open_unrealized_pnl"] = _to_float(r.get("open_upnl_usdt"))
        # Legacy boundary alias: keep until all Telegram callers read neutral
        # names plus explicit row["currency"].
        row["open_upnl_usdt"] = row["open_unrealized_pnl"]
        row["open_count"] = _to_int(r.get("open_count"))
        row["open_priced_count"] = _to_int(r.get("open_priced_count"))
        row["open_unpriced_count"] = _to_int(r.get("open_unpriced_count"))

    for row in out.values():
        row["currency"] = "USDT"
        row["conversion_applied"] = False
        row["closed_pnl_coverage"] = {
            "verified": _to_int(row.get("closed_verified_count")),
            "unknown": _to_int(row.get("closed_unknown_count")),
            "total": _to_int(row.get("closed_total_count")),
        }
        row["known_net_pnl"] = round(
            _to_float(row.get("realized_pnl")) + _to_float(row.get("open_unrealized_pnl")),
            8,
        )
        # Legacy boundary alias: keep until all Telegram callers read neutral
        # names plus explicit row["currency"].
        row["known_net_pnl_usdt"] = row["known_net_pnl"]
    return out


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
        # Fractional return — bot_handler formats with ``:+.2%``.
        pnl_pct = (pnl_abs / stake) if stake > 0 else 0.0
        out.append({
            "strategy_id": strategy_id,
            "symbol":      r.get("symbol"),
            "direction":   _direction(r),
            "entry_price": entry_price,
            "exit_price":  exit_price,
            "pnl_pct":     round(pnl_pct, 6),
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
        # Fractional return — bot_handler aggregates these across days
        # and formats with ``:+.2%`` / ``:+.1%``.
        frac = (pnl_abs / stake) if stake > 0 else 0.0
        day_map = out.setdefault(sid, {})
        day_map[day] = round(day_map.get(day, 0.0) + frac, 6)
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
        # Fractional return — bot_handler formats with ``:+.2%``.
        pnl_pct     = (pnl_abs / stake) if stake > 0 else 0.0
        out.append({
            "strategy_id": r.get("strategy_id"),
            "symbol":      r.get("symbol"),
            "direction":   _direction(r),
            "entry_price": entry_price,
            "exit_price":  exit_price,
            "pnl_pct":     round(pnl_pct, 6),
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
        # Fractional return — see contract on get_pnl_today_all docstring.
        frac = (pnl_abs / stake) if stake > 0 else 0.0
        sym_stats.setdefault((sid, symbol), []).append(frac)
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


def find_consec_loss_breaches(n_required: int) -> tuple[
    list[tuple[str, list[float]]],
    list[tuple[str, int, int]],
]:
    """Evaluate the consecutive-losses kill-switch trigger against V3
    PG-native ``live_trades``. Returns a tuple ``(breaches, data_quality_warnings)``:

    - **breaches** — list of ``(strategy_id, recent_pnls_newest_first)``
      tuples for each strategy whose last ``n_required`` closed trades
      were all losses. ``recent_pnls`` includes only the non-NULL pnls
      that the helper evaluated.

    - **data_quality_warnings** — list of ``(strategy_id, n_non_null,
      n_total)`` tuples for each strategy where more than 50 percent of
      the last ``n_required`` closed rows had NULL ``pnl_usdt``. These
      strategies are NOT evaluated for a breach (the data is too sparse
      to make a reliable call) and the caller is expected to log a
      WARNING per strategy so the operator sees the kill-switch is
      partially blind to them.

    V3 PG-native (closes NT-V3 #45). The dead V2 SQLite-era code path
    has been silently AttributeError-swallowed by the daemon since the
    PG migration. See NT-V3 #45 for the forensic record.

    Implementation notes:

    - The PG query ranks closed rows newest-first per strategy
      (``ROW_NUMBER OVER PARTITION BY strategy_id ORDER BY exit_ts DESC,
      id DESC``), keeps the first ``n_required``, then aggregates with
      ``BOOL_AND(pnl_usdt < 0)`` over the non-NULL rows.

    - Production data shows many V3 strategies write closed rows with
      ``pnl_usdt = NULL`` (reconciliation closes, cache-projection rows,
      etc.). Operator-chosen semantic (R1 audit RT-F1 + checkpoint):
      if the last ``n_required`` rows are more than 50 percent NULL,
      the helper emits a data-quality warning and does NOT evaluate
      the breach — silent skip is the wrong default for a safety
      mechanism. Strategies whose recent close history is mostly real
      P&L are evaluated normally.

    - ``BOOL_AND`` over an all-NULL column returns NULL (PG aggregate
      semantic). The Python branch requires ``all_non_null_negative is
      True`` AND ``n_non_null >= 1`` to fire a breach.

    - ``pnl_usdt = 0`` (strict breakeven) is NOT a loss — the
      comparison is ``< 0``.

    - Returns ``([], [])`` when ``n_required <= 0``.
    """
    if int(n_required) <= 0:
        return [], []
    n = int(n_required)
    rows = _query(
        f"""
        WITH ranked AS (
            SELECT
                strategy_id,
                {_DERIVED_REALIZED_PNL_SQL} AS pnl_usdt,
                ROW_NUMBER() OVER (
                    PARTITION BY strategy_id
                    ORDER BY exit_ts DESC, id DESC
                ) AS rn
            FROM live_trades
            WHERE status   = 'closed'
              AND exit_ts  IS NOT NULL
              -- Exclude NULL-pnl reconciliation-cleanup closes
              -- (cross_strategy_orphan / cache_says_closed with no pnl): they
              -- must not enter the ranked window — otherwise a freshly-recon'd
              -- orphan (exit_ts=now) ranks ahead of real closes AND inflates the
              -- NULL denominator, tripping the mostly-NULL consec-loss skip. A
              -- cleanup-status row WITH a real pnl is kept and ranked. See
              -- _NON_PNL_RECON_CLOSE_STATUSES.
              AND ({_EXCLUDE_NON_PNL_RECON_SQL} OR ({_DERIVED_REALIZED_PNL_SQL}) IS NOT NULL)
        )
        SELECT
            strategy_id,
            COUNT(*)        AS n_total,
            COUNT(pnl_usdt) AS n_non_null,
            ARRAY_AGG(pnl_usdt ORDER BY rn) AS recent_pnls,
            BOOL_AND(pnl_usdt < 0)          AS all_non_null_negative
        FROM ranked
        WHERE rn <= %s
        GROUP BY strategy_id
        HAVING COUNT(*) >= %s
        ORDER BY strategy_id
        """,
        (n, n),
    )
    breaches: list[tuple[str, list[float]]] = []
    warnings: list[tuple[str, int, int]] = []
    for r in rows:
        sid = r.get("strategy_id")
        if not sid:
            continue
        n_total = int(r.get("n_total") or 0)
        n_non_null = int(r.get("n_non_null") or 0)
        if n_total <= 0:
            continue
        null_ratio = (n_total - n_non_null) / n_total
        if null_ratio > 0.5:
            warnings.append((sid, n_non_null, n_total))
            continue
        all_non_null_negative = r.get("all_non_null_negative")
        if all_non_null_negative is True and n_non_null >= 1:
            recent = r.get("recent_pnls") or []
            non_null_pnls = [float(p) for p in recent if p is not None]
            breaches.append((sid, non_null_pnls))
    return breaches, warnings
