"""Trade-row utility helpers — A3.T1.7+ helper extraction (post-chunk-5).

Pure functions used by the manager + carved routers to normalise +
deduplicate live trade rows from PG before they render on the
dashboard. No side effects; safe to call from any thread.

Re-exported from manager.py for back-compat with routers using
``_mgr._filter_live_truth_open_trades`` / ``_mgr._best_pair`` /
``_mgr._worst_pair`` late binding.
"""

from __future__ import annotations

import os
from collections import defaultdict
from datetime import datetime, timezone

# Default live-trade staleness window (sec). Same env var as manager.py.
_LIVE_TRADE_STALE_S = int(os.environ.get("NAUTILUS_UI_LIVE_TRADE_STALE_S", "21600") or "21600")


def _parse_trade_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _normalize_trade_direction(value: str | None) -> str:
    raw = str(value or "").strip().lower()
    if raw in ("buy", "long"):
        return "long"
    if raw in ("sell", "short"):
        return "short"
    return raw


def _trade_qty(trade: dict) -> float:
    try:
        return abs(float(trade.get("amount") or 0.0))
    except Exception:
        return 0.0


def _filter_live_truth_open_trades(open_trades: list[dict]) -> list[dict]:
    """Reduce stale/duplicate open rows for dashboard live-truth rendering.

    - Drops rows stale beyond ``_LIVE_TRADE_STALE_S`` only when live price
      telemetry exists. (Spot/cash external holdings may have no per-position
      mark stream; keep those rows.)
    - Deduplicates to a single freshest row per (strategy_id, symbol, direction).
    """
    if not open_trades:
        return open_trades

    now_dt = datetime.now(timezone.utc)
    filtered: list[dict] = []

    for trade in open_trades:
        qty = _trade_qty(trade)
        if qty <= 1e-9:
            continue

        last_px_dt = _parse_trade_ts(trade.get("last_price_ts"))
        entry_dt = _parse_trade_ts(trade.get("entry_time"))
        recon_dt = _parse_trade_ts(trade.get("recon_ts"))
        ref_dt = last_px_dt or entry_dt
        if ref_dt is None:
            continue
        has_live_price = (
            last_px_dt is not None
            or trade.get("last_price") is not None
            or trade.get("current_price") is not None
            or trade.get("unrealized_pnl") is not None
        )
        age_s = (now_dt - ref_dt).total_seconds()
        has_nt_position = bool(str(trade.get("nt_position_id") or "").strip())
        if age_s > _LIVE_TRADE_STALE_S and (has_live_price or not has_nt_position):
            continue
        trade["_live_age_s"] = max(0.0, age_s)
        trade["_recon_ts"] = recon_dt.timestamp() if recon_dt is not None else -1.0
        trade["_has_nt_position_id"] = 1 if has_nt_position else 0
        trade["_has_live_price"] = 1 if has_live_price else 0
        trade["_qty"] = qty
        try:
            trade["_has_entry_price"] = 1 if float(trade.get("entry_price") or 0.0) > 0.0 else 0
        except Exception:
            trade["_has_entry_price"] = 0
        trade["_has_upnl"] = 1 if trade.get("unrealized_pnl") is not None else 0
        filtered.append(trade)

    def _rank(t: dict) -> tuple:
        return (
            t.get("_has_entry_price", 0),
            t.get("_has_upnl", 0),
            t.get("_recon_ts", -1.0),
            t.get("_has_nt_position_id", 0),
            t.get("_has_live_price", 0),
            t.get("_qty", 0.0),
            -t.get("_live_age_s", 1e18),
        )

    best: dict[tuple[str, str, str], tuple[dict, tuple]] = {}
    for trade in filtered:
        key = (
            str(trade.get("strategy_id") or ""),
            str(trade.get("symbol") or ""),
            _normalize_trade_direction(trade.get("direction")),
        )
        rank = _rank(trade)
        prev = best.get(key)
        if prev is None or rank > prev[1]:
            best[key] = (trade, rank)

    _scratch = ("_live_age_s", "_recon_ts", "_has_nt_position_id", "_has_live_price",
                 "_qty", "_has_entry_price", "_has_upnl")
    out = []
    for trade, _ in best.values():
        trade["direction"] = _normalize_trade_direction(trade.get("direction"))
        for k in _scratch:
            trade.pop(k, None)
        out.append(trade)
    return out


def _best_pair(rows):
    totals: dict[str, float] = defaultdict(float)
    for r in rows:
        if r["pnl_pct"]:
            totals[r["symbol"]] += r["pnl_pct"]
    return max(totals, key=totals.get) if totals else None


def _worst_pair(rows):
    totals: dict[str, float] = defaultdict(float)
    for r in rows:
        if r["pnl_pct"]:
            totals[r["symbol"]] += r["pnl_pct"]
    return min(totals, key=totals.get) if totals else None
