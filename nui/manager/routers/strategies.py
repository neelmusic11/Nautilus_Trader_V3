"""Strategies router — fifth router in the A3.T1 (AUD-002, LD-5) carve.

A3.T1.5a (this module): 28 read-only / analytics endpoints under
``/api/v1/strategies/*`` plus the cross-strategy aggregates
``/portfolio``, ``/comparison``, ``/logs``.

A3.T1.5b (follow-up): the mutating lifecycle + locks + commands +
risk/notifications endpoints (~12 endpoints — POST start/stop/pause/
resume/reload_config/reset_halt/risk/locks/commands + POST/GET
notifications/config + GET sysinfo + GET commands + GET notifications/feed).

A3.T1.6 (last): trade-mutating endpoints (forceexit, trades/* DELETE,
reconcile_closed, open-order DELETE, reload, modify_stop, reduce,
orders/resubmit, /reconcile, /recon/adopt) — held last because A3.T2
single-writer enforcement also refactors them.

Endpoints in this PR
--------------------

Listing + portfolio:
  GET /api/v1/strategies
  GET /api/v1/strategies/{sid}
  GET /api/v1/portfolio

Open positions (read-only):
  GET /api/v1/strategies/{sid}/status

Analytics (PG-backed via pg_trades):
  GET /api/v1/strategies/{sid}/profit
  GET /api/v1/strategies/{sid}/profit_all
  GET /api/v1/strategies/{sid}/stats
  GET /api/v1/strategies/{sid}/performance
  GET /api/v1/strategies/{sid}/entries
  GET /api/v1/strategies/{sid}/exits
  GET /api/v1/strategies/{sid}/mix_tags
  GET /api/v1/strategies/{sid}/daily
  GET /api/v1/strategies/{sid}/weekly
  GET /api/v1/strategies/{sid}/monthly
  GET /api/v1/strategies/{sid}/equity
  GET /api/v1/strategies/{sid}/count
  GET /api/v1/strategies/{sid}/balance
  GET /api/v1/comparison

Strategy info + health:
  GET /api/v1/strategies/{sid}/health
  GET /api/v1/strategies/{sid}/data_flow_health
  GET /api/v1/strategies/{sid}/metadata
  GET /api/v1/strategies/{sid}/metadata_schema
  GET /api/v1/strategies/{sid}/show_config

Logs:
  GET /api/v1/logs
  GET /api/v1/strategies/{sid}/logs

Phase-7 analytics:
  GET /api/v1/strategies/{sid}/regime_timeline
  (T-P2-07: pnl_decomposition + execution_quality removed — dead order_attempts/fills cluster)

Import topology (same pattern as routers/auth.py + admin.py + sse.py + system.py)
---------------------------------------------------------------------------------

Module load only imports stdlib + fastapi + ``nui.manager.auth``.  All
manager-side helpers (``_decorate_strategy_row``,
``_apply_unmanaged_status_for_stopped_strategies``,
``_filter_live_truth_open_trades``, ``_check_strategy_exists``,
``_derive_strategy_health``, ``_best_pair``, ``_worst_pair``,
``EQUITY_RANGE_MAP``, ``get_db``, ``pg_trades`` module reference,
``_pg_conn``, ``log``) accessed via inline ``from nui.manager import
manager as _mgr`` inside handler bodies for live attribute lookup.

``_require_authed`` for the ``Depends`` chain uses
``_require_authed_local`` wrapper (same as auth.py + admin.py) with
the proper ``Depends(security)`` + ``Cookie`` signature for FastAPI
introspection.  ``_check_strategy_exists`` is a separate Depends
wrapper that combines auth + strategy-existence check.
"""
from __future__ import annotations

import json as _json
import os
import re
import statistics
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Optional

import psycopg2.extras

from fastapi import APIRouter, Cookie, Depends, HTTPException, Path as FPath, Query
from fastapi.security import HTTPAuthorizationCredentials

from nui.manager.auth import (
    security,
    _SESSION_COOKIE,
)

router = APIRouter(prefix="/api/v1", tags=["strategies"])

_LOG_LEVELS = {"ALL", "INFO", "WARN", "WARNING", "ERROR", "DEBUG"}
_CORE_LOG_FILTER_KEYS = (
    "component",
    "command_id",
    "client_order_id",
    "venue_order_id",
    "position_id",
    "instrument_id",
    "level",
    "contains",
)

_CORE_LOG_REDACT_RE = re.compile(
    r"(?i)\b(signature|apikey|apiKey|X-MBX-APIKEY)=([^&\s\"']+)"
)


def _log_row(r) -> dict:
    """T-P2-05: nui_logs.ts is timestamptz post-migration 005 → datetime; launder to
    float epoch seconds so the v3 log panel's numeric ts handling (nt_data.js
    _normalizeLogRow) keeps working over the /logs JSON."""
    d = dict(r)
    ts = d.get("ts")
    if hasattr(ts, "timestamp"):
        d["ts"] = ts.timestamp()
    return d


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _safe_child(base: Path, *parts: str) -> Path:
    resolved_base = base.resolve()
    candidate = resolved_base.joinpath(*parts).resolve()
    if candidate != resolved_base and resolved_base not in candidate.parents:
        raise HTTPException(400, "Resolved log path escapes logs root")
    return candidate


def _resolve_core_log_dir(
    sid: str,
    *,
    logs_root: Path | None = None,
    overlays_dir: Path | None = None,
) -> Path:
    """Resolve the per-strategy Nautilus JSONL log directory.

    Active overlays mount ``./logs/<overlay-name>:/app/logs:rw`` while strategy
    IDs are often longer canonical IDs. Resolve the mapping from
    ``strategies.d/*.yml`` labels when available, then fall back to safe strategy
    ID based names.
    """
    logs_root = logs_root or Path(os.environ.get("NTV3_CORE_LOG_ROOT", _repo_root() / "logs"))
    overlays_dir = overlays_dir or Path(os.environ.get("NTV3_STRATEGY_OVERLAYS_DIR", _repo_root() / "strategies.d"))

    sid_text = str(sid).strip()
    if not re.match(r"^[A-Za-z0-9_-]{1,64}$", sid_text):
        raise HTTPException(400, "Invalid strategy id")

    if overlays_dir.is_dir():
        for overlay in sorted(overlays_dir.glob("*.yml")):
            text = overlay.read_text(errors="replace")
            label_match = re.search(
                r"nautilus\.strategy_id:\s*[\"']?([A-Za-z0-9_-]{1,64})[\"']?",
                text,
            )
            if not label_match or label_match.group(1) != sid_text:
                continue
            volume_match = re.search(
                r"\./logs/([^:\s]+):/app/logs(?::[a-z]+)?",
                text,
            )
            if volume_match:
                return _safe_child(logs_root, volume_match.group(1), "nautilus")

    fallback_names = [sid_text, sid_text.replace("_", "-")]
    for name in fallback_names:
        candidate = _safe_child(logs_root, name, "nautilus")
        if candidate.exists():
            return candidate
    return _safe_child(logs_root, sid_text, "nautilus")


def _row_matches_filters(row: dict, raw_line: str, filters: dict[str, str]) -> bool:
    searchable = raw_line if raw_line else _json.dumps(row, sort_keys=True, default=str)
    searchable_lower = searchable.lower()
    for key, expected in filters.items():
        if not expected:
            continue
        expected_text = str(expected)
        if key == "contains":
            if expected_text.lower() not in searchable_lower:
                return False
            continue
        value = row.get(key)
        if value is not None:
            if str(value).lower() == expected_text.lower():
                continue
            return False
        needle = f"{key}={expected_text}".lower()
        if needle not in searchable_lower:
            return False
    return True


def _redact_core_log_value(value):
    if isinstance(value, str):
        return _CORE_LOG_REDACT_RE.sub(lambda m: f"{m.group(1)}=<redacted>", value)
    if isinstance(value, list):
        return [_redact_core_log_value(v) for v in value]
    if isinstance(value, dict):
        return {k: _redact_core_log_value(v) for k, v in value.items()}
    return value


def _redact_core_log_row(row: dict) -> dict:
    return {key: _redact_core_log_value(value) for key, value in row.items()}


def _read_file_window(path: Path, max_bytes: int) -> str:
    size = path.stat().st_size
    with path.open("rb") as fh:
        if size <= max_bytes:
            return fh.read(max_bytes).decode("utf-8", errors="replace")

        head_budget = max(1, max_bytes // 2)
        tail_budget = max(1, max_bytes - head_budget)

        head = fh.read(head_budget)
        if b"\n" in head:
            head = head.rsplit(b"\n", 1)[0] + b"\n"

        fh.seek(max(0, size - tail_budget))
        fh.readline()
        tail = fh.read(tail_budget)
        return (head + b"\n" + tail).decode("utf-8", errors="replace")


def _read_core_json_logs(
    log_dir: Path,
    *,
    limit: int,
    max_bytes: int,
    filters: dict[str, str],
) -> list[dict]:
    if not log_dir.is_dir():
        return []

    files = [
        p for p in log_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".json", ".jsonl"}
    ]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    rows: list[dict] = []
    total_budget = max(1, int(max_bytes))
    file_count = min(len(files), max(1, min(10, total_budget // 512)))
    if file_count <= 0:
        return []
    per_file_budget = max(1, total_budget // file_count)
    for path in files[:file_count]:
        if len(rows) >= limit:
            break
        chunk_limit = min(per_file_budget, max(1, path.stat().st_size))
        for raw_line in reversed(_read_file_window(path, chunk_limit).splitlines()):
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                parsed = _json.loads(raw_line)
                row = parsed if isinstance(parsed, dict) else {"message": parsed}
            except Exception:
                row = {"raw": raw_line, "message": raw_line}
            if not _row_matches_filters(row, raw_line, filters):
                continue
            row = dict(row)
            row["_file"] = path.name
            rows.append(_redact_core_log_row(row))
            if len(rows) >= limit:
                break
    return list(reversed(rows))

EQUITY_RANGE_MAP = {
    "1D": ("hour",  "NOW() - INTERVAL '1 day'"),
    "1W": ("day",   "NOW() - INTERVAL '7 days'"),
    "1M": ("day",   "NOW() - INTERVAL '30 days'"),
    "3M": ("week",  "NOW() - INTERVAL '90 days'"),
    "1Y": ("month", "NOW() - INTERVAL '365 days'"),
}


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    """Late-bound wrapper around ``nui.manager.manager._require_authed``.

    Identical pattern to routers/auth.py + admin.py.  FastAPI gets the
    introspectable ``Depends(security) + Cookie`` signature at handler-
    definition time; the real impl (with Redis JTI revocation check that
    needs lifespan-assigned ``_redis_revoke``) is resolved at request
    time via lazy import.
    """
    from nui.manager.manager import _require_authed as _impl
    return _impl(credentials=credentials, session_token=session_token)


def _check_strategy_exists_local(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    _auth: dict = Depends(_require_authed_local),
) -> str:
    """Late-bound wrapper around ``manager._check_strategy_exists``.

    Same rationale as ``_require_authed_local``: keep the Depends
    signature introspectable at definition time, defer impl to request
    time.  Returns the validated ``sid`` so handlers can use it.
    """
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        row = db.execute("SELECT 1 FROM strategies WHERE id=?", (sid,)).fetchone()
    if not row:
        raise HTTPException(404, "Strategy not found")
    return sid


# ─────────────────────────────────────────────────────────────────────────────
# Listing + portfolio
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/strategies")
def list_strategies(_=Depends(_require_authed_local)):
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute("SELECT * FROM strategies ORDER BY registered_at").fetchall()
    now = time.time()
    return [_mgr._decorate_strategy_row(r, now=now) for r in rows]


@router.get("/strategies/{sid}")
def get_strategy(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed_local)):
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        row = db.execute("SELECT * FROM strategies WHERE id=?", (sid,)).fetchone()
    if not row:
        raise HTTPException(404, "Strategy not found")
    return _mgr._decorate_strategy_row(row)


@router.get("/portfolio")
def get_portfolio(_=Depends(_require_authed_local)):
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        now = time.time()
        strategies  = [_mgr._decorate_strategy_row(r, now=now) for r in db.execute("SELECT * FROM strategies").fetchall()]
        # W2-004: All trade reads from PG live_trades (authoritative).
        open_trades = _mgr.pg_trades.fetch_open_trades()
        open_trades = _mgr._apply_unmanaged_status_for_stopped_strategies(open_trades, strategies)
        open_trades = _mgr._filter_live_truth_open_trades(open_trades)
        # NUI-03: single batched query instead of N+1 per-strategy queries
        # FIX-02: restrict to registered strategies only — prevents ghost equity
        #         from deregistered strategy IDs surfacing in portfolio totals
        equity = {}
        _eq_rows = db.execute("""
            SELECT e.strategy_id, e.equity, e.open_pnl, e.drawdown_pct
            FROM equity_snapshots e
            INNER JOIN (
                SELECT strategy_id, MAX(id) AS max_id
                FROM equity_snapshots
                WHERE strategy_id IN (SELECT id FROM strategies)
                GROUP BY strategy_id
            ) L ON e.id = L.max_id
        """).fetchall()
        for _er in _eq_rows:
            equity[_er["strategy_id"]] = dict(_er)
        for s in strategies:
            if s["id"] not in equity:
                equity[s["id"]] = {"equity": 0, "open_pnl": 0, "drawdown_pct": None}

    # UI truth: compute open PnL from authoritative open trade rows. This avoids
    # "0 open PnL" when equity_snapshots haven't been updated yet.
    open_pnl_by_strategy: dict[str, float] = {}
    for t in open_trades:
        sid = str(t.get("strategy_id") or "")
        if not sid:
            continue
        upnl = t.get("unrealized_pnl")
        try:
            upnl_f = float(upnl) if upnl is not None else 0.0
        except (TypeError, ValueError):
            upnl_f = 0.0
        open_pnl_by_strategy[sid] = open_pnl_by_strategy.get(sid, 0.0) + upnl_f

    for sid, snap in equity.items():
        snap["open_pnl"] = open_pnl_by_strategy.get(sid, 0.0)

    total_eq       = sum(v["equity"] or 0 for v in equity.values())
    total_open_pnl = sum(open_pnl_by_strategy.values())
    return {
        "strategies":     strategies,
        "open_trades":    open_trades,
        "equity":         equity,
        "total_equity":   total_eq,
        "total_open_pnl": total_open_pnl,
        "open_count":     len(open_trades),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Open positions (read-only)
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/strategies/{sid}/status")
def get_open_trades(sid: str = Depends(_check_strategy_exists_local)):
    """All open positions for a strategy. Equivalent to Freqtrade GET /status"""
    from nui.manager import manager as _mgr
    # W2-004: All trade reads from PG live_trades.
    rows = _mgr.pg_trades.fetch_open_trades(sid)
    rows = _mgr._apply_unmanaged_status_for_stopped_strategies(rows)
    return _mgr._filter_live_truth_open_trades(rows)


# ─────────────────────────────────────────────────────────────────────────────
# Analytics (PG-backed via pg_trades)
# ─────────────────────────────────────────────────────────────────────────────

_STRATEGY_ACCOUNTING_POOL_KEYS = (
    "binance_usdtm_futures",
    "binance_spot",
)

def _read_strategy_wallet_for_profit(sid: str) -> dict | None:
    """Read the existing projection; off mode leaves legacy analytics untouched."""
    from nui.manager import manager as _mgr
    from nui.manager.routers.reports import _build_strategy_accounting_payload
    from nui.sdk.settings import get_settings

    mode = str(getattr(get_settings(), "strategy_accounting_mode", "off")).lower()
    if mode == "off":
        return None
    unavailable = {
        "strategy_id": sid,
        "status": "unavailable",
        "availability_status": "unavailable",
        "availability_reason": "strategy accounting projection is unavailable",
        "authority": "shadow_only",
        "authority_label": "strategy allocation truth unavailable",
    }
    if _mgr._pg_accounting_conn is None:
        return unavailable
    try:
        with _mgr._pg_accounting_conn.connection() as connection:
            with connection.cursor(
                cursor_factory=psycopg2.extras.RealDictCursor
            ) as cursor:
                matches = []
                for pool_key in _STRATEGY_ACCOUNTING_POOL_KEYS:
                    cursor.execute(
                        "SELECT * FROM public.strategy_capital_pnl_summary(%s,%s,%s,true)",
                        ("USDT", None, pool_key),
                    )
                    payload = _build_strategy_accounting_payload(
                        [dict(row) for row in cursor.fetchall()],
                        strategy_accounting_mode=mode,
                    )
                    matches.extend(
                        row for row in payload["strategies"]
                        if row.get("strategy_id") == sid
                    )
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            return {
                **unavailable,
                "availability_reason": "strategy is present in multiple accounting pools",
            }
        return unavailable
    except Exception as exc:
        _mgr.log.warning("[STRATEGIES] strategy wallet read failed for %s: %s", sid, exc)
        return unavailable


def _with_strategy_wallet_profit(sid: str, legacy: dict) -> dict:
    wallet = _read_strategy_wallet_for_profit(sid)
    if wallet is None:
        return legacy
    diagnostics = {**legacy, "strategy_wallet": wallet}
    if wallet.get("authority") != "strategy_allocation_truth":
        return diagnostics
    return {
        **diagnostics,
        "total_profit_abs": wallet.get("loss_contribution"),
        "realized_pnl": wallet.get("loss_contribution"),
        "current_capital": wallet.get("realized_wallet"),
        "accounting_source": wallet.get("accounting_source"),
    }


def _with_strategy_wallet_profit_all(sid: str, legacy: dict) -> dict:
    """Attach the wallet and replace only the aggregate when it is authoritative.

    Direction splits remain legacy trade analytics because the epoch wallet does
    not yet provide a provable long/short decomposition.
    """
    wallet = _read_strategy_wallet_for_profit(sid)
    if wallet is None:
        return legacy
    diagnostics = {**legacy, "strategy_wallet": wallet}
    if wallet.get("authority") != "strategy_allocation_truth":
        return diagnostics
    aggregate = dict(legacy.get("all") or {})
    aggregate.update({
        "profit_abs": wallet.get("loss_contribution"),
        "accounting_source": wallet.get("accounting_source"),
    })
    return {**diagnostics, "all": aggregate}

@router.get("/strategies/{sid}/profit")
def get_profit(sid: str = Depends(_check_strategy_exists_local)):
    from nui.manager import manager as _mgr
    # W2-004: All trade reads from PG live_trades.
    closed = _mgr.pg_trades.fetch_closed_pnl_series(sid)
    open_cnt = _mgr.pg_trades.open_trade_count(sid)

    if not closed:
        return _with_strategy_wallet_profit(sid, {
            "trade_count": 0, "closed_count": 0, "open_count": open_cnt,
            "profit_today": 0.0, "profit_today_realized": 0.0,
            "profit_7d": 0.0, "profit_mtd": 0.0,
        })

    pnls    = [r["pnl_pct"] for r in closed if r["pnl_pct"] is not None]
    pnl_abs = [r["pnl_abs"] for r in closed if r["pnl_abs"] is not None]
    wins    = [p for p in pnls if p > 0]
    holds   = [r["hold_bars"] for r in closed if r["hold_bars"]]

    # Max drawdown from cumulative equity
    cumsum, peak, max_dd = 0.0, 0.0, 0.0
    for p in (r["pnl_abs"] or 0 for r in closed):
        cumsum += p
        peak    = max(peak, cumsum)
        max_dd  = min(max_dd, cumsum - peak)

    avg_pnl = sum(pnls) / len(pnls) if pnls else 0

    # NUI-01: annualized Sharpe from monthly returns * sqrt(12)
    _monthly_map: dict = defaultdict(list)
    for _t in closed:
        _mk = (_t["exit_time"] or "")[:7]
        if _mk and _t["pnl_pct"] is not None:
            _monthly_map[_mk].append(_t["pnl_pct"])
    _monthly_rets = [sum(v) for v in _monthly_map.values()]
    if len(_monthly_rets) >= 2:
        _m_mean = statistics.mean(_monthly_rets)
        _m_std  = statistics.stdev(_monthly_rets)
        sharpe  = (_m_mean / _m_std * (12 ** 0.5)) if _m_std > 0 else 0.0
    else:
        sharpe = 0.0

    # PERIOD-PNL 2026-04-26: bucket pnl_abs by exit time so the dashboard's
    # PnL today / 7d / MTD tiles populate. Frontend already reads these
    # field names — they were just missing from the response.
    today_start_utc = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    seven_d_ago     = (datetime.utcnow() - timedelta(days=7)).isoformat()
    mtd_start_utc   = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
    profit_today = sum((r["pnl_abs"] or 0) for r in closed if (r.get("exit_time") or "") >= today_start_utc)
    profit_7d    = sum((r["pnl_abs"] or 0) for r in closed if (r.get("exit_time") or "") >= seven_d_ago)
    profit_mtd   = sum((r["pnl_abs"] or 0) for r in closed if (r.get("exit_time") or "") >= mtd_start_utc)

    # Calmar ratio = annualised return / |max drawdown|
    _ann_ret = statistics.mean(_monthly_rets) * 12 if _monthly_rets else 0.0
    calmar   = round(_ann_ret / abs(max_dd), 3) if max_dd < 0 else 0.0

    return _with_strategy_wallet_profit(sid, {
        "trade_count":      len(pnls),
        "closed_count":     len(pnls),
        "open_count":       open_cnt,
        "win_count":        len(wins),
        "loss_count":       len(pnls) - len(wins),
        "win_rate":         len(wins) / len(pnls) if pnls else 0,
        "avg_profit_pct":   avg_pnl,
        "total_profit_abs": sum(pnl_abs) if pnl_abs else 0,
        "max_profit_pct":   max(pnls) if pnls else 0,
        "max_loss_pct":     min(pnls) if pnls else 0,
        "max_drawdown_abs": max_dd,
        "max_drawdown":     round(max_dd, 2),   # alias read by frontend
        "avg_hold_bars":    sum(holds) / len(holds) if holds else 0,
        "sharpe":           round(sharpe, 3),
        "calmar":           calmar,
        "best_pair":        _mgr._best_pair(closed),
        "worst_pair":       _mgr._worst_pair(closed),
        # Frontend strategies-table aliases (drive PnL today / 7d / MTD tiles).
        "profit_today":           round(profit_today, 4),
        "profit_today_realized":  round(profit_today, 4),
        "profit_7d":              round(profit_7d, 4),
        "profit_mtd":             round(profit_mtd, 4),
    })


@router.get("/strategies/{sid}/profit_all")
def get_profit_all(sid: str = Depends(_check_strategy_exists_local)):
    """Profit split by direction (long vs short). W2-004: PG-backed."""
    from nui.manager import manager as _mgr
    result = _mgr.pg_trades.profit_by_direction(sid)
    return _with_strategy_wallet_profit_all(sid, result)


@router.get("/strategies/{sid}/stats")
def get_stats(sid: str = Depends(_check_strategy_exists_local)):
    """Exit reason breakdown. W2-004: PG-backed."""
    from nui.manager import manager as _mgr
    return {"exit_reasons": _mgr.pg_trades.exit_reason_stats(sid)}


@router.get("/strategies/{sid}/performance")
def get_performance(sid: str = Depends(_check_strategy_exists_local)):
    """Per-pair performance. W2-004: PG-backed unconditionally."""
    from nui.manager import manager as _mgr
    return _mgr.pg_trades.perf_by_symbol(sid)


@router.get("/strategies/{sid}/entries")
def get_entries(
    pair: Optional[str] = None,
    sid: str = Depends(_check_strategy_exists_local),
):
    """Entry tag performance. W2-004: PG-backed unconditionally."""
    from nui.manager import manager as _mgr
    return _mgr.pg_trades.perf_by_entry_tag(sid, pair)


@router.get("/strategies/{sid}/exits")
def get_exits(
    pair: Optional[str] = None,
    sid: str = Depends(_check_strategy_exists_local),
):
    """Exit reason performance. W2-004: PG-backed unconditionally."""
    from nui.manager import manager as _mgr
    return _mgr.pg_trades.perf_by_exit_reason(sid, pair)


@router.get("/strategies/{sid}/mix_tags")
def get_mix_tags(
    pair: Optional[str] = None,
    sid: str = Depends(_check_strategy_exists_local),
):
    """Entry x exit combo stats. W2-004: PG-backed unconditionally."""
    from nui.manager import manager as _mgr
    return _mgr.pg_trades.perf_by_mix_tags(sid, pair)


@router.get("/strategies/{sid}/daily")
def get_daily(
    timescale: int = Query(7, ge=1),
    sid: str = Depends(_check_strategy_exists_local),
):
    """W2-004: Daily PnL from PG (replaces SQLite strftime group-by)."""
    from nui.manager import manager as _mgr
    cutoff = time.time() - timescale * 86400
    return {"data": _mgr.pg_trades.daily_pnl(sid, cutoff), "timescale": timescale}


@router.get("/strategies/{sid}/weekly")
def get_weekly(
    timescale: int = Query(4, ge=1),
    sid: str = Depends(_check_strategy_exists_local),
):
    """W2-004: Weekly PnL from PG."""
    from nui.manager import manager as _mgr
    cutoff = time.time() - timescale * 7 * 86400
    return {"data": _mgr.pg_trades.weekly_pnl(sid, cutoff), "timescale": timescale}


@router.get("/strategies/{sid}/monthly")
def get_monthly(
    timescale: int = Query(3, ge=1),
    sid: str = Depends(_check_strategy_exists_local),
):
    """W2-004: Monthly PnL from PG."""
    from nui.manager import manager as _mgr
    cutoff = time.time() - timescale * 30 * 86400
    return {"data": _mgr.pg_trades.monthly_pnl(sid, cutoff), "timescale": timescale}


@router.get("/strategies/{sid}/equity")
def get_equity(
    range: Optional[str] = Query(None),
    limit: int = Query(500, ge=1, le=10000),
    sid: str = Depends(_check_strategy_exists_local),
):
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        # Fallback to SQLite raw path when PG unavailable
        with _mgr.get_db() as db:
            rows = db.execute(
                # T-P2-05: equity_snapshots.ts (float-epoch) dropped by migration 005;
                # derive the endpoint's seconds-epoch contract from ts_ns (BIGINT ns).
                "SELECT ts_ns / 1000000000.0 AS ts, equity FROM equity_snapshots "
                "WHERE strategy_id=? ORDER BY ts_ns DESC LIMIT ?",
                (sid, limit)
            ).fetchall()
        return {"snapshots": list(reversed([{"ts": r["ts"], "equity": r["equity"]} for r in rows]))}

    if range in EQUITY_RANGE_MAP:
        trunc, cutoff = EQUITY_RANGE_MAP[range]
        # Whitelist trunc to prevent SQL injection if EQUITY_RANGE_MAP is ever extended.
        if trunc not in {"hour", "day", "week", "month"}:
            raise HTTPException(500, "Invalid trunc value in EQUITY_RANGE_MAP")
        # T-P2-05: equity_snapshots.ts dropped by migration 005 — derive the
        # float-epoch instant from ts_ns (BIGINT ns) via ts_ns / 1e9.
        sql = f"""
            SELECT
              EXTRACT(EPOCH FROM
                DATE_TRUNC('{trunc}', TO_TIMESTAMP(ts_ns / 1000000000.0) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
              ) AS ts,
              AVG(equity) AS equity
            FROM equity_snapshots
            WHERE strategy_id = %s
              AND TO_TIMESTAMP(ts_ns / 1000000000.0) AT TIME ZONE 'UTC' > {cutoff}
            GROUP BY DATE_TRUNC('{trunc}', TO_TIMESTAMP(ts_ns / 1000000000.0) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
            ORDER BY 1 ASC
        """
        with _mgr._pg_conn.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (sid,))
                rows = cur.fetchall()
        return {"snapshots": [{"ts": float(r[0]), "equity": float(r[1])} for r in rows if r[0] is not None]}
    elif range == "All":
        # T-P2-05: ts dropped by migration 005 — derive instant from ts_ns / 1e9.
        sql = """
            SELECT
              EXTRACT(EPOCH FROM
                DATE_TRUNC('day', TO_TIMESTAMP(ts_ns / 1000000000.0) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
              ) AS ts,
              AVG(equity) AS equity
            FROM equity_snapshots
            WHERE strategy_id = %s
            GROUP BY DATE_TRUNC('day', TO_TIMESTAMP(ts_ns / 1000000000.0) AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
            ORDER BY 1 ASC
        """
        with _mgr._pg_conn.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (sid,))
                rows = cur.fetchall()
        return {"snapshots": [{"ts": float(r[0]), "equity": float(r[1])} for r in rows if r[0] is not None]}
    else:
        # Raw path (no range) — used by fetchAllData for sparklines
        with _mgr._pg_conn.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    # T-P2-05: ts dropped by migration 005 — seconds-epoch from ts_ns.
                    "SELECT ts_ns / 1000000000.0 AS ts, equity FROM equity_snapshots "
                    "WHERE strategy_id = %s ORDER BY ts_ns DESC LIMIT %s",
                    (sid, limit),
                )
                rows = cur.fetchall()
        return {"snapshots": list(reversed([{"ts": float(r[0]), "equity": float(r[1])} for r in rows]))}


@router.get("/strategies/{sid}/count")
def get_count(sid: str = Depends(_check_strategy_exists_local)):
    """Open trade count vs configured max. W2-004: PG-backed open count."""
    from nui.manager import manager as _mgr
    current = _mgr.pg_trades.open_trade_count(sid)
    with _mgr.get_db() as db:
        max_long  = db.execute(
            "SELECT value FROM metadata WHERE strategy_id=? AND key='config_max_long'", (sid,)
        ).fetchone()
        max_short = db.execute(
            "SELECT value FROM metadata WHERE strategy_id=? AND key='config_max_short'", (sid,)
        ).fetchone()
    ml = int(max_long["value"]) if max_long else None
    ms = int(max_short["value"]) if max_short else None
    return {
        "current":   current,
        "max_long":  ml,
        "max_short": ms,
        "max_total": (ml or 0) + (ms or 0) if (ml or ms) else None,
    }


@router.get("/strategies/{sid}/balance")
def get_balance(sid: str = Depends(_check_strategy_exists_local)):
    """Strategy equity. Equivalent to Freqtrade GET /balance"""
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        snap = db.execute(
            # T-P2-05: ts dropped by migration 005 — seconds-epoch last_updated from ts_ns.
            "SELECT equity, open_pnl, drawdown_pct, open_positions, ts_ns / 1000000000.0 AS ts "
            "FROM equity_snapshots WHERE strategy_id=? ORDER BY ts_ns DESC LIMIT 1",
            (sid,)
        ).fetchone()
        s = db.execute("SELECT status, mode FROM strategies WHERE id=?", (sid,)).fetchone()
    if not snap:
        return {"equity": 0, "open_pnl": 0, "mode": "dry", "note": "no equity data yet"}
    return {
        "equity":         snap["equity"],
        "open_pnl":       snap["open_pnl"] or 0,
        "total":          (snap["equity"] or 0) + (snap["open_pnl"] or 0),
        "drawdown_pct":   snap["drawdown_pct"],
        "open_positions": snap["open_positions"],
        "mode":           s["mode"] if s else "dry",
        "last_updated":   snap["ts"],
    }


@router.get("/comparison")
def get_comparison(_=Depends(_require_authed_local)):
    """Cross-strategy performance comparison. W2-004: PG-backed trade reads."""
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        strategies = [dict(r) for r in db.execute("SELECT * FROM strategies").fetchall()]
        result = []
        sids = [s["id"] for s in strategies]
        pg_summary = _mgr.pg_trades.summary_stats(sids)
        for s in strategies:
            sid  = s["id"]
            summary = pg_summary.get(sid, {})
            pnls = summary.get("pnl_pcts", [])
            wins = summary.get("wins", 0)
            avg_pnl = (sum(pnls) / len(pnls)) if pnls else 0.0
            snap = db.execute(
                # T-P2-05: ts dropped by migration 005 — order by ts_ns (BIGINT ns).
                "SELECT equity, drawdown_pct FROM equity_snapshots "
                "WHERE strategy_id=? ORDER BY ts_ns DESC LIMIT 1", (sid,)
            ).fetchone()

            # NUI-01: annualized Sharpe from monthly returns * sqrt(12)
            closed = _mgr.pg_trades.fetch_closed_pnl_series(sid)
            _cmp_monthly: dict = defaultdict(list)
            for _r in closed:
                _mk = (_r["exit_time"] or "")[:7]
                if _mk and _r["pnl_pct"] is not None:
                    _cmp_monthly[_mk].append(_r["pnl_pct"])
            _cmp_rets = [sum(v) for v in _cmp_monthly.values()]
            if len(_cmp_rets) >= 2:
                _cm_mean = statistics.mean(_cmp_rets)
                _cm_std  = statistics.stdev(_cmp_rets)
                sharpe   = (_cm_mean / _cm_std * (12 ** 0.5)) if _cm_std > 0 else 0.0
            else:
                sharpe = 0.0

            result.append({
                "strategy_id":  sid,
                "display_name": s["display_name"],
                "status":       s["status"],
                "mode":         s["mode"],
                "trade_count":  len(pnls),
                "win_rate":     wins / len(pnls) if pnls else 0,
                "avg_pnl":      avg_pnl,
                "sharpe":       round(sharpe, 3),
                "equity":       snap["equity"] if snap else None,
                "drawdown_pct": snap["drawdown_pct"] if snap else None,
            })
    return sorted(result, key=lambda x: x["sharpe"] or 0, reverse=True)


# ─────────────────────────────────────────────────────────────────────────────
# Strategy info + health
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/strategies/{sid}/health")
def get_health(sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")], _=Depends(_require_authed_local)):
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        row = db.execute(
            "SELECT status, last_heartbeat, poll_interval_s, last_data_ts, data_interval_s, registered_at "
            "FROM strategies WHERE id=?",
            (sid,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Strategy not found")
    return _mgr._derive_strategy_health(row)


@router.get("/strategies/{sid}/data_flow_health")
def get_data_flow_health(
    fresh_window_secs: int = Query(60, ge=5, le=3600),
    sid: str = Depends(_check_strategy_exists_local),
):
    """Per-strategy mark/trade-tick freshness summary derived from
    live_trades.last_price_ts. Used by the NUI 'Data flow health' tile to
    tell the operator whether the bridge actor's price-persist pipeline is
    actually delivering for every open position.
    """
    from nui.manager import manager as _mgr
    return _mgr.pg_trades.data_flow_health(sid, fresh_window_secs=fresh_window_secs)


@router.get("/strategies/{sid}/metadata")
def get_metadata(sid: str = Depends(_check_strategy_exists_local)):
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute(
            "SELECT key, value, updated_at FROM metadata WHERE strategy_id=?", (sid,)
        ).fetchall()
    # T-P2-05: metadata.updated_at is timestamptz post-migration 005 → datetime;
    # launder to float epoch to preserve the pre-migration numeric JSON contract.
    return {
        r["key"]: {
            "value": r["value"],
            "updated_at": r["updated_at"].timestamp() if hasattr(r["updated_at"], "timestamp") else r["updated_at"],
        }
        for r in rows
    }


@router.get("/strategies/{sid}/metadata_schema")
def get_metadata_schema(sid: str = Depends(_check_strategy_exists_local)):
    """
    Return UI rendering hints for this strategy's metadata keys.
    Stored by NautilusUIClient.declare_metadata_schema() at startup.
    Used by the dashboard for schema-driven metadata rendering (V11.3).
    Returns {} if schema has not been declared.
    """
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        row = db.execute(
            "SELECT value FROM metadata WHERE strategy_id=? AND key='_schema'",
            (sid,),
        ).fetchone()
    if not row:
        return {}
    try:
        return _json.loads(row["value"])
    except Exception:
        return {}


@router.get("/strategies/{sid}/show_config")
def show_config(sid: str = Depends(_check_strategy_exists_local)):
    """Running config. Equivalent to Freqtrade GET /show_config"""
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute(
            "SELECT key, value FROM metadata WHERE strategy_id=? AND key LIKE 'config_%'", (sid,)
        ).fetchall()
    return {r["key"].replace("config_", "", 1): r["value"] for r in rows}


# ─────────────────────────────────────────────────────────────────────────────
# Logs
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/logs")
def get_logs_combined(
    limit:  int = Query(200, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    level: Optional[str] = Query(None),
    _=Depends(_require_authed_local),
):
    """Item 46/48: aggregate log feed for the Live logs panel.

    The panel previously relied entirely on SSE pushes which arrive only
    AFTER mount, so navigating into the page from cold or refreshing
    showed an empty buffer until the next strategy heartbeat. Returning
    the most recent N rows here lets the frontend seed the buffer at
    mount time so historical context is preserved across navigation.
    """
    from nui.manager import manager as _mgr
    if level is not None and level.upper() not in _LOG_LEVELS:
        raise HTTPException(422, f"Invalid level '{level}'. Valid: {sorted(_LOG_LEVELS)}")
    sql    = "SELECT id, strategy_id, ts, level, message FROM nui_logs"
    params: list = []
    if level and level.upper() not in ("ALL", ""):
        sql += " WHERE level=?"
        params.append(level.upper())
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with _mgr.get_db() as db:
        rows = db.execute(sql, params).fetchall()
    return {"logs": [_log_row(r) for r in rows], "log_count": len(rows)}


@router.get("/strategies/{sid}/logs")
def get_logs(
    limit:  int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    level: Optional[str] = Query(None),
    sid: str = Depends(_check_strategy_exists_local),
):
    from nui.manager import manager as _mgr
    if level is not None and level.upper() not in _LOG_LEVELS:
        raise HTTPException(422, f"Invalid level '{level}'. Valid: {sorted(_LOG_LEVELS)}")
    sql    = "SELECT ts, level, message FROM nui_logs WHERE strategy_id=?"
    params: list = [sid]
    if level and level.upper() not in ("ALL", ""):
        sql += " AND level=?"
        params.append(level.upper())
    sql += " ORDER BY ts DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with _mgr.get_db() as db:
        rows = db.execute(sql, params).fetchall()
    return {"logs": list(reversed([_log_row(r) for r in rows])), "log_count": len(rows)}


@router.get("/strategies/{sid}/core_logs")
def get_core_logs(
    limit: int = Query(200, ge=1, le=1000),
    max_bytes: int = Query(1048576, ge=4096, le=5242880),
    component: Optional[str] = Query(None),
    command_id: Optional[str] = Query(None),
    client_order_id: Optional[str] = Query(None),
    venue_order_id: Optional[str] = Query(None),
    position_id: Optional[str] = Query(None),
    instrument_id: Optional[str] = Query(None),
    level: Optional[str] = Query(None),
    contains: Optional[str] = Query(None),
    sid: str = Depends(_check_strategy_exists_local),
):
    filters = {
        key: value for key, value in {
            "component": component,
            "command_id": command_id,
            "client_order_id": client_order_id,
            "venue_order_id": venue_order_id,
            "position_id": position_id,
            "instrument_id": instrument_id,
            "level": level,
            "contains": contains,
        }.items()
        if value
    }
    unknown_filters = sorted(set(filters) - set(_CORE_LOG_FILTER_KEYS))
    if unknown_filters:
        raise HTTPException(422, f"Invalid core log filters: {unknown_filters}")

    log_dir = _resolve_core_log_dir(sid)
    rows = _read_core_json_logs(
        log_dir,
        limit=limit,
        max_bytes=max_bytes,
        filters=filters,
    )
    return {
        "logs": rows,
        "log_count": len(rows),
        "log_dir": str(log_dir),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Phase-7 PostgreSQL-backed analytics
# ─────────────────────────────────────────────────────────────────────────────

# T-P2-07 (Q-P2d): GET /strategies/{sid}/pnl_decomposition was DELETED. It JOINed
# the dead `fills` → `order_attempts` cluster (both 0 rows, no writer — dropped by
# alembic 010), had NO frontend consumer and no test. Its module
# nui/manager/pnl_decomposition.py was deleted with it.


@router.get("/strategies/{sid}/regime_timeline")
def get_regime_timeline_route(
    sid: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    days: int = Query(90, ge=1, le=730),
    _=Depends(_require_authed_local),
):
    """
    Regime state history for the last `days` days.
    Returns list of {ts, state, long_mult, short_mult}.
    """
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        from regime_timeline import get_regime_timeline
    except ImportError:  # OK: import-tolerance:optional-analytics-module — regime_timeline is a Phase-7 add-on; absent in older deployments
        raise HTTPException(status_code=503, detail="regime_timeline module not available")

    try:
        with _mgr._pg_conn.connection() as pg_conn:
            rows = get_regime_timeline(pg_conn, sid, days)
            return {"strategy_id": sid, "days": days, "rows": rows}
    except Exception as exc:
        _mgr.log.error(f"[REGIME] get_regime_timeline failed for {sid}: {exc}")
        raise HTTPException(status_code=500, detail="Regime timeline query failed")


# T-P2-07 (Q-P2i): GET /strategies/{sid}/execution_quality was DELETED. It read the
# `execution_quality` VIEW over the dead `order_attempts` table (0 rows, no writer —
# view + table dropped by alembic 010). The KPI had never had data and the UI panel
# already degraded to "—" (INT-012). A redefine over `order_events` was rejected
# (it lacks signal_price/estimated_fee → cannot reproduce the slippage-vs-signal /
# fee-error KPIs). The UI panel + NTStore.execQuality fetch were removed together.
