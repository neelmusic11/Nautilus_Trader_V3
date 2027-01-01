"""Risk router — A3.T1.7+ chunk 4 carve (AUD-002, LD-5).

Owns the 5 ``/api/v1/risk*`` endpoints previously colocated in manager.py:

  GET /api/v1/risk-status
  GET /api/v1/risk/rejections
  GET /api/v1/risk/funding
  GET /api/v1/risk/rate-utilization
  GET /api/v1/risk/max-notionals

Per canonical plan §4.4.1 (manager.py ≤ 800 LoC target).

Late-binding pattern: all heavy lookups go through
``from nui.manager import manager as _mgr`` inside handler bodies so the
module loads without circular dependency on the (still loading) parent.
"""

from __future__ import annotations

import math
import time
from typing import Optional

import psycopg2.extras

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials

from nui.manager.auth import security, _SESSION_COOKIE

router = APIRouter(prefix="/api/v1", tags=["risk"])


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    from nui.manager import manager as _mgr
    return _mgr._require_authed(credentials=credentials, session_token=session_token)


# ─────────────────────────────────────────────────────────────────────────────
# AL-P2-ACCT-003: RiskEngine rate utilization display
# ─────────────────────────────────────────────────────────────────────────────

_RATE_STAT_NAMES = frozenset({
    "submit_rate_limit", "submit_rate_interval_secs", "submit_rate_recv_count",
    "submit_rate_sent_count", "submit_rate_qsize", "submit_rate_is_limiting",
    "modify_rate_limit", "modify_rate_interval_secs", "modify_rate_recv_count",
    "modify_rate_sent_count", "modify_rate_qsize", "modify_rate_is_limiting",
})
_RATE_INT_FIELDS = frozenset({"limit", "recv_count", "sent_count", "qsize"})
_RATE_METADATA_KEYS = frozenset({
    "config_risk_max_order_submit_safety_rate",
    "config_risk_safety_backlog_warning_threshold",
    "config_risk_safety_backlog_critical_threshold",
    "config_risk_safety_backlog_max_threshold",
    "config_risk_safety_backlog_block_non_safety_at_max",
})


def _coerce_rate_field(field: str, value: float):
    if field == "is_limiting":
        return bool(value)
    if field in _RATE_INT_FIELDS:
        return int(value)
    return value


def _coerce_rate_metadata(key: str, value):
    if value is None:
        return None
    if key == "config_risk_safety_backlog_block_non_safety_at_max":
        return str(value).strip().lower() in {"1", "true", "yes", "on"}
    if key.startswith("config_risk_safety_backlog_") and key.endswith("_threshold"):
        try:
            return int(value)
        except (TypeError, ValueError):
            return value
    return value


# AL-P2-RISK-003 — max-notionals
_MAX_NOTIONAL_PREFIX = "max_notional_"


def _drawdown_bases_from_row(row, *, server_time: float) -> dict:
    def finite_positive(value) -> float | None:
        try:
            result = float(value)
            return result if math.isfinite(result) and result > 0 else None
        except (TypeError, ValueError, OverflowError):
            return None

    current = finite_positive(row["equity"])
    peak = finite_positive(row["equity_peak"])
    lifetime_available = current is not None and peak is not None
    lifetime = {
        "basis": "lifetime_high_water",
        "available": lifetime_available,
        "drawdown": ((current - peak) / peak) if lifetime_available else None,
        "baseline_equity": peak,
        "state": "AVAILABLE" if lifetime_available else "UNAVAILABLE",
    }

    event_id = row["restart_event_id"]
    state = str(row["restart_state"] or "MISSING")
    restart_baseline = finite_positive(row["restart_baseline_equity"])
    restart_available = state == "ESTABLISHED" and current is not None and restart_baseline is not None
    established_ns = row["restart_established_ts_ns"]
    established_at = float(established_ns) / 1_000_000_000 if established_ns is not None else None
    if restart_available:
        display = f"{((current - restart_baseline) / restart_baseline):.2%}"
    elif state in {"PENDING", "ACTUATED"}:
        display = "Unavailable — awaiting first post-restart equity"
    elif state == "MISSING":
        display = "Unavailable — no trusted restart event"
    else:
        display = f"Unavailable — {state.lower()}"
    restart = {
        "basis": "container_restart",
        "available": restart_available,
        "drawdown": (
            (current - restart_baseline) / restart_baseline
            if restart_available else None
        ),
        "baseline_equity": restart_baseline if restart_available else None,
        "event_id": str(event_id) if event_id is not None else None,
        "state": state,
        "source": row["restart_source"],
        "established_at": established_at,
        "age_s": max(0, server_time - established_at) if established_at is not None else None,
        "display": display,
    }
    return {
        "lifetime_high_water": lifetime,
        "operator_approval": {
            "basis": "operator_approval",
            "available": False,
            "drawdown": None,
            "state": "UNAVAILABLE",
            "display": "Unavailable — no typed approval baseline",
        },
        "container_restart": restart,
    }


@router.get("/risk-status")
def get_risk_status(_=Depends(_require_authed_local)):
    """Aggregate risk engine state across all strategies.

    Reads ``risk_trading_state`` metadata key published by circuit_breaker
    module on each state change. Returns per-strategy state + overall status.
    """
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute(
            "SELECT strategy_id, value, updated_at FROM metadata "
            "WHERE key='risk_trading_state'"
        ).fetchall()
        dd_rows = db.execute("""
            WITH latest_equity AS (
                SELECT DISTINCT ON (strategy_id)
                       id, strategy_id, equity, drawdown_pct
                  FROM equity_snapshots
                 ORDER BY strategy_id, ts_ns DESC, id DESC
            ), latest_restart AS (
                SELECT DISTINCT ON (strategy_id)
                       id, strategy_id, restart_source, state,
                       baseline_equity, first_snapshot_id
                  FROM strategy_restart_drawdown_events
                 ORDER BY strategy_id, requested_at DESC, id DESC
            )
            SELECT s.id AS strategy_id, s.equity_peak,
                   e.equity, e.drawdown_pct AS snapshot_reported_drawdown_pct,
                   r.id AS restart_event_id, r.restart_source,
                   r.state AS restart_state,
                   r.baseline_equity AS restart_baseline_equity,
                   established.ts_ns AS restart_established_ts_ns
              FROM strategies s
              LEFT JOIN latest_equity e ON e.strategy_id = s.id
              LEFT JOIN latest_restart r ON r.strategy_id = s.id
              LEFT JOIN equity_snapshots established ON established.id = r.first_snapshot_id
        """).fetchall()
    server_time = time.time()
    dd_map = {}
    for row in dd_rows:
        bases = _drawdown_bases_from_row(row, server_time=server_time)
        dd_map[row["strategy_id"]] = {
            "equity": row["equity"],
            "snapshot_reported_drawdown_pct": row["snapshot_reported_drawdown_pct"],
            "drawdown_pct": bases["lifetime_high_water"]["drawdown"],
            "drawdown_bases": bases,
        }
    strategies = []
    any_halted = False
    any_reducing = False
    for r in rows:
        state = r["value"] or "UNKNOWN"
        sid = r["strategy_id"]
        if state == "HALTED":
            any_halted = True
        elif state == "REDUCING":
            any_reducing = True
        entry = {
            "strategy_id": sid,
            "trading_state": state,
            # T-P2-05: metadata.updated_at is timestamptz post-005 → datetime; launder
            # to float epoch to preserve the pre-migration numeric JSON contract.
            "updated_at": r["updated_at"].timestamp() if hasattr(r["updated_at"], "timestamp") else r["updated_at"],
        }
        if sid in dd_map:
            entry["drawdown_pct"] = dd_map[sid]["drawdown_pct"]
            entry["equity"] = dd_map[sid]["equity"]
            entry["snapshot_reported_drawdown_pct"] = dd_map[sid]["snapshot_reported_drawdown_pct"]
            entry["drawdown_bases"] = dd_map[sid]["drawdown_bases"]
        strategies.append(entry)
    overall = "HALTED" if any_halted else ("REDUCING" if any_reducing else "ACTIVE")
    return {
        "overall_state": overall,
        "server_time": server_time,
        "strategies": strategies,
    }


@router.get("/risk/rejections")
def get_risk_rejections(
    strategy: Optional[str] = Query(default=None),
    limit:  int = Query(default=50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _=Depends(_require_authed_local),
):
    """Return recent order denials and rejections from PG order_events.

    AL-P2-RISK-001: Rejection history for risk dashboard.
    """
    from nui.manager import manager as _mgr
    from nui.manager.routers.reports import _classify_is_safety

    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    "SELECT strategy_id, value FROM metadata WHERE key='nt_strategy_id'"
                )
                actor_to_sid = {str(r["value"]): str(r["strategy_id"]) for r in cur.fetchall()}
                cur.execute(
                    "SELECT 1 AS c FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'order_events' AND column_name = 'tags' LIMIT 1"
                )
                tags_col = "tags" if cur.fetchone() else "NULL::text[] AS tags"
                sql = """
                    SELECT event_type, strategy_id, instrument_id,
                           client_order_id, reason, side, order_type,
                           ts_event, created_at, {tags_col}
                    FROM order_events
                    WHERE event_type IN ('REJECTED', 'DENIED', 'CANCEL_REJECTED', 'MODIFY_REJECTED')
                """.format(tags_col=tags_col)
                params: list = []
                if strategy:
                    sid_to_actor = {v: k for k, v in actor_to_sid.items()}
                    pg_value = sid_to_actor.get(strategy, strategy)
                    sql += " AND strategy_id = %s"
                    params.append(pg_value)
                sql += " ORDER BY ts_event DESC LIMIT %s OFFSET %s"
                params.extend([limit, offset])
                cur.execute(sql, params)
                rows = cur.fetchall()
        out = []
        for r in rows:
            row = dict(r)
            actor = row.get("strategy_id")
            row["strategy_id"] = actor_to_sid.get(str(actor), actor)
            row["is_safety"] = _classify_is_safety(row.get("order_type"), row.get("tags"))
            out.append(row)
        return {"rejections": out}
    except Exception as exc:
        _mgr.log.error(f"[RISK] rejection query failed: {exc}")
        raise HTTPException(status_code=500, detail="Rejection query failed")


@router.get("/risk/funding")
def get_funding_summary(
    strategy: Optional[str] = Query(default=None),
    days: int = Query(default=30, ge=1, le=365),
    _=Depends(_require_authed_local),
):
    """Return funding adjustment summary from PG funding_adjustments.

    AL-P1-POSADJ-001: Funding payment history for PnL decomposition.
    """
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cutoff_ns = int((time.time() - days * 86400) * 1e9)
                sql = """
                    SELECT strategy_id, instrument_id, position_id,
                           adjustment_type, pnl_change, ts_event, created_at
                    FROM funding_adjustments
                    WHERE ts_event >= %s
                """
                params: list = [cutoff_ns]
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                sql += " ORDER BY ts_event DESC LIMIT 500"
                cur.execute(sql, params)
                rows = cur.fetchall()

                total_sql = """
                    SELECT strategy_id,
                           SUM(CASE WHEN adjustment_type = 2 THEN pnl_change ELSE 0 END) AS total_funding,
                           SUM(CASE WHEN adjustment_type = 1 THEN pnl_change ELSE 0 END) AS total_commission,
                           COUNT(*) AS event_count
                    FROM funding_adjustments
                    WHERE ts_event >= %s
                """
                total_params: list = [cutoff_ns]
                if strategy:
                    total_sql += " AND strategy_id = %s"
                    total_params.append(strategy)
                total_sql += " GROUP BY strategy_id"
                cur.execute(total_sql, total_params)
                totals = cur.fetchall()

        return {
            "adjustments": [dict(r) for r in rows],
            "totals": [dict(r) for r in totals],
            "days": days,
        }
    except Exception as exc:
        _mgr.log.error(f"[RISK] funding query failed: {exc}")
        raise HTTPException(status_code=500, detail="Funding query failed")


@router.get("/risk/rate-utilization")
def get_rate_utilization(
    strategy: Optional[str] = Query(default=None),
    _=Depends(_require_authed_local),
):
    """Return RiskEngine order-rate throttler utilization per strategy.

    AL-P2-ACCT-003: Reads latest submit/modify rate stats written by
    NUIBridgeActor into portfolio_stats.
    """
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = """
                    SELECT DISTINCT ON (strategy_id, stat_name)
                        strategy_id, stat_name, stat_value, ts_calculated
                    FROM portfolio_stats
                    WHERE stat_name = ANY(%s)
                """
                params: list = [list(_RATE_STAT_NAMES)]
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                sql += " ORDER BY strategy_id, stat_name, ts_calculated DESC"
                cur.execute(sql, params)
                rows = cur.fetchall()

                meta_sql = """
                    SELECT strategy_id, key, value, updated_at
                    FROM metadata
                    WHERE key = ANY(%s)
                """
                meta_params: list = [list(_RATE_METADATA_KEYS)]
                if strategy:
                    meta_sql += " AND strategy_id = %s"
                    meta_params.append(strategy)
                cur.execute(meta_sql, meta_params)
                meta_rows = cur.fetchall()

        result: dict = {}
        for r in rows:
            sid = r["strategy_id"]
            if sid not in result:
                result[sid] = {"submit": {}, "modify": {}, "ts_calculated": r["ts_calculated"]}
            name: str = r["stat_name"]
            for prefix, bucket in (("submit_rate_", "submit"), ("modify_rate_", "modify")):
                if name.startswith(prefix):
                    field = name[len(prefix):]
                    result[sid][bucket][field] = _coerce_rate_field(field, r["stat_value"])
                    break
            if r["ts_calculated"] > result[sid]["ts_calculated"]:
                result[sid]["ts_calculated"] = r["ts_calculated"]

        for r in meta_rows:
            sid = r["strategy_id"]
            if sid not in result:
                result[sid] = {"submit": {}, "modify": {}, "ts_calculated": r.get("updated_at")}
            key = r["key"]
            value = _coerce_rate_metadata(key, r.get("value"))
            if key == "config_risk_max_order_submit_safety_rate":
                result[sid]["max_order_submit_safety_rate"] = value
            elif key == "config_risk_safety_backlog_warning_threshold":
                result[sid].setdefault("safety_backlog", {})["warning_threshold"] = value
            elif key == "config_risk_safety_backlog_critical_threshold":
                result[sid].setdefault("safety_backlog", {})["critical_threshold"] = value
            elif key == "config_risk_safety_backlog_max_threshold":
                result[sid].setdefault("safety_backlog", {})["max_threshold"] = value
            elif key == "config_risk_safety_backlog_block_non_safety_at_max":
                result[sid].setdefault("safety_backlog", {})["block_non_safety_at_max"] = value

        utilization = [
            {"strategy_id": sid, **payload}
            for sid, payload in sorted(result.items())
        ]
        return {"strategies": result, "utilization": utilization, "count": len(result)}
    except Exception as exc:
        _mgr.log.error(f"[RISK] rate utilization query failed: {exc}")
        raise HTTPException(status_code=500, detail="Rate utilization query failed")


@router.get("/risk/max-notionals")
def get_max_notionals(
    strategy: Optional[str] = Query(default=None),
    _=Depends(_require_authed_local),
):
    """Return per-instrument max_notional_per_order limits from RiskEngine.

    AL-P2-RISK-003: Reads latest max_notional_{instrument_id} entries written
    by NUIBridgeActor into portfolio_stats.
    """
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = """
                    SELECT DISTINCT ON (strategy_id, stat_name)
                        strategy_id, stat_name, stat_value, ts_calculated
                    FROM portfolio_stats
                    WHERE stat_name LIKE %s
                """
                params: list = [f"{_MAX_NOTIONAL_PREFIX}%"]
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                sql += " ORDER BY strategy_id, stat_name, ts_calculated DESC"
                cur.execute(sql, params)
                rows = cur.fetchall()

        result: dict = {}
        for r in rows:
            sid = r["strategy_id"]
            if sid not in result:
                result[sid] = {"instruments": {}, "ts_calculated": r["ts_calculated"]}
            iid = r["stat_name"][len(_MAX_NOTIONAL_PREFIX):]
            result[sid]["instruments"][iid] = r["stat_value"]
            if r["ts_calculated"] > result[sid]["ts_calculated"]:
                result[sid]["ts_calculated"] = r["ts_calculated"]

        return {"strategies": result, "count": len(result)}
    except Exception as exc:
        _mgr.log.error(f"[RISK] max notionals query failed: {exc}")
        raise HTTPException(status_code=500, detail="Max notionals query failed")
