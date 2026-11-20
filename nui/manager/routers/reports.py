"""Reports router — A3.T1.7+ carve (AUD-002, LD-5 follow-up).

Owns the 7 ``/api/v1/reports/*`` endpoints previously colocated in
``manager.py`` lines 1845-2415:

  GET  /api/v1/reports/orders
  GET  /api/v1/reports/order-events
  GET  /api/v1/reports/fills
  GET  /api/v1/reports/positions
  GET  /api/v1/reports/account
  GET  /api/v1/reports/failed-entries
  POST /api/v1/reports/failed-entries/dismiss

Per canonical plan §4.4.1 (manager.py ≤ 800 LoC target).

Import topology (same pattern as routers/auth.py + admin.py + sse.py +
system.py + strategies.py + strategies_2.py + trades.py):

Module load only imports stdlib + fastapi + ``nui.manager.auth`` +
``psycopg2.extras``. All manager-side helpers (`_pg_conn`,
`_pg_accounting_conn`, `log`,
`get_db`, `_normalize_operator_retry_symbol`, `_write_audit_log`,
`require_csrf_token`) accessed via inline ``from nui.manager import
manager as _mgr`` inside handler bodies for live attribute lookup.

``_require_authed`` for the ``Depends`` chain uses
``_require_authed_local`` wrapper (same as auth.py + admin.py) with the
proper ``Depends(security)`` + ``Cookie`` signature for FastAPI
introspection.
"""

from __future__ import annotations

import csv
import io
import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional

import psycopg2.extras

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials

from nui.manager._http_errors import http_error

from nui.manager.auth import security, _SESSION_COOKIE

router = APIRouter(prefix="/api/v1", tags=["reports"])
_PORTFOLIO_PNL_RANGE_CUTOFFS = {
    "1W": lambda now: now - timedelta(days=7),
    "1M": lambda now: now - timedelta(days=30),
    "3M": lambda now: now - timedelta(days=90),
    "YTD": lambda now: datetime(now.year, 1, 1, tzinfo=timezone.utc),
    "All": lambda now: None,
}
_PORTFOLIO_PNL_PERIODS = {
    "day": "day",
    "week": "week",
    "month": "month",
}
_UNKNOWN_PNL_PERIODS = {
    "day": "1 day",
    "week": "7 days",
    "month": "30 days",
    "all": None,
}
_OPEN_ORDER_RECONCILE_ACTIONS = (
    "OPEN_ORDER_RECONCILE_SUMMARY",
    "OPEN_ORDER_PROTECTED_OPEN_POSITION",
    "OPEN_ORDER_OWNED_ORPHAN_CONDITIONAL",
    "OPEN_ORDER_FOREIGN_STRATEGY_ORDER",
    "OPEN_ORDER_UNKNOWN_OWNER",
    "OPEN_ORDER_ENTRY_OR_WORKING_ORDER",
    "OPEN_ORDER_BROKER_ABSENT_CACHE_OPEN",
)


# I-4 H1: the canonical protective-order signal is the NT order tag "safety",
# stamped by the Nautilus_Strategies discriminator on every hard_floor stop,
# reduce-only close, and SDK force_exit/close/reduce order. order_events.tags
# carries it (postgres/init/51_order_events_tags.sql). That column is apply-gated,
# so the reader probes for it once and degrades to the order_type='STOP*' proxy
# on the pre-migration schema — the Failed Entries panel must never 500 just
# because the column has not been applied yet (coordinated deploy, CLAUDE.md §5
# rule 10: migration → fleet restart → manager rebuild).
_SAFETY_ORDER_TAG = "safety"


def _require_usdt_currency(currency: str | None) -> str:
    if not isinstance(currency, str) and hasattr(currency, "default"):
        currency = getattr(currency, "default")
    requested = str(currency or "USDT").strip().upper()
    if requested != "USDT":
        raise HTTPException(
            status_code=422,
            detail="reporting endpoints are USDT-only; currency conversion is not applied",
        )
    return "USDT"


def _read_capital_summary_trade_date_override(cur) -> str | None:
    cur.execute(
        """
        SELECT value
        FROM metadata
        WHERE strategy_id = '__system__'
          AND key = 'capital_summary_trade_date_override'
        LIMIT 1
        """
    )
    row = cur.fetchone() or {}
    raw = str(row.get("value") or "").strip().strip('"')
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def _exact_decimal(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return None


def _exact_money(value) -> str | None:
    decimal_value = _exact_decimal(value)
    return None if decimal_value is None else format(decimal_value, ".18f")


_FUTURES_SETTLEMENT_BLOCK_REASONS = frozenset({
    "reconciliation evidence missing",
    "source settlement evidence pending",
    "source settlement deadline expired",
    "signed margin evidence contradicts wallet state",
    "source settlement evidence regressed",
})

_RESERVATION_HEALTH_MONEY_FIELDS = (
    "opening_allocation",
    "net_transfers",
    "net_contributed_capital",
    "trading_contribution",
    "realized_wallet",
    "downside_unrealized_pnl",
    "held",
    "committed",
    "max_deployable",
)


def _public_reservations(reservations, *, authoritative: bool):
    if authoritative or not isinstance(reservations, list):
        return reservations
    public_reservations = []
    for reservation in reservations:
        if not isinstance(reservation, dict):
            public_reservations.append(reservation)
            continue
        public_reservation = dict(reservation)
        public_reservation["held"] = None
        public_reservation["committed"] = None
        public_reservations.append(public_reservation)
    return public_reservations


def _public_reservation_health(
    reservation_health: dict | None, *, authoritative: bool,
) -> dict | None:
    """Copy bounded control evidence while masking unavailable money."""
    if not isinstance(reservation_health, dict) or authoritative:
        return reservation_health
    public_health = dict(reservation_health)
    strategies = reservation_health.get("strategies")
    if isinstance(strategies, list):
        public_strategies = []
        for strategy in strategies:
            if not isinstance(strategy, dict):
                public_strategies.append(strategy)
                continue
            public_strategy = dict(strategy)
            for field in _RESERVATION_HEALTH_MONEY_FIELDS:
                public_strategy[field] = None
            public_strategy["reservations"] = _public_reservations(
                strategy.get("reservations"),
                authoritative=False,
            )
            public_strategies.append(public_strategy)
        public_health["strategies"] = public_strategies
    return public_health


def _build_strategy_accounting_payload(
    rows: list[dict], *, strategy_accounting_mode: str,
    capital_reservation_mode: str = "off",
    display_max_age_seconds: int = 30,
    reservation_health: dict | None = None,
    now: datetime | None = None,
) -> dict:
    """Adapt the protected projection without converting authority to float."""
    mode = str(strategy_accounting_mode or "off").strip().lower()
    reservation_mode = str(capital_reservation_mode or "off").strip().lower()
    if reservation_mode not in {"off", "observe", "enforce"}:
        reservation_mode = "off"
    strategy_rows = [dict(row) for row in rows if row.get("row_kind") == "STRATEGY"]
    metadata = next(
        (dict(row) for row in rows if row.get("row_kind") == "POOL_STATUS"),
        strategy_rows[0] if strategy_rows else {},
    )
    coverage_status = metadata.get("coverage_status")
    coverage_ready = coverage_status not in {
        None, "UNREALIZED_AND_DEPLOYED_UNAVAILABLE"
    }
    projection_as_of = metadata.get("projection_as_of")
    projection_time = None
    if isinstance(projection_as_of, datetime):
        projection_time = projection_as_of
    elif isinstance(projection_as_of, str):
        try:
            projection_time = datetime.fromisoformat(
                projection_as_of.replace("Z", "+00:00")
            )
        except ValueError:
            projection_time = None
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    if projection_time is not None and projection_time.tzinfo is None:
        projection_time = projection_time.replace(tzinfo=timezone.utc)
    projection_age = (
        (current_time - projection_time.astimezone(timezone.utc)).total_seconds()
        if projection_time is not None else None
    )
    projection_fresh = (
        projection_age is not None
        and -1 <= projection_age <= display_max_age_seconds
    )
    health_block_reason = (
        reservation_health.get("block_reason")
        if isinstance(reservation_health, dict)
        else None
    )
    settlement_block_reason = (
        health_block_reason
        if isinstance(health_block_reason, str)
        and health_block_reason in _FUTURES_SETTLEMENT_BLOCK_REASONS
        else None
    )
    database_ready = (
        bool(metadata.get("projection_display_ready"))
        and coverage_ready
        and projection_fresh
        and settlement_block_reason is None
    )
    reason = metadata.get("projection_unavailable_reason")
    if not coverage_ready:
        reason = "unrealized and deployed capital sources are not authoritative"
    elif projection_time is None:
        reason = "strategy accounting projection timestamp is unavailable"
    elif not projection_fresh:
        reason = "strategy accounting projection is stale"
    if settlement_block_reason is not None:
        reason = settlement_block_reason
    if mode == "off":
        status = "off"
        reason = "strategy accounting mode is off"
    elif mode == "shadow":
        status = "shadow"
        reason = "strategy accounting shadow mode"
    elif mode == "display" and database_ready:
        status = "available"
        reason = None
    else:
        status = "unavailable"
        reason = reason or "strategy accounting projection is unavailable"
    authoritative = mode == "display" and database_ready
    money_fields = (
        "allocation_pct", "opening_allocation", "capital_transfers",
        "frozen_allocated_budget", "trade_realized_pnl", "fee_pnl",
        "funding_pnl", "correction_pnl", "realized_wallet",
        "unattributed_balance", "rounding_balance", "loss_contribution",
    )
    compatibility_money = (
        "allocated_capital", "capital_deployed", "capital_available",
        "realized_pnl", "known_realized_pnl", "unrealized_pnl", "net_pnl",
        "pnl_7d", "current_capital", "marked_equity",
    )
    strategies = []
    health_by_strategy = {
        str(item.get("strategy_id")): item
        for item in (reservation_health or {}).get("strategies", [])
        if isinstance(item, dict) and item.get("strategy_id")
    }
    for row in strategy_rows:
        item = {
            "strategy_id": row.get("strategy_id"),
            "strategy_name": row.get("strategy_name") or row.get("strategy_id"),
            "pool_key": row.get("pool_key"),
            "pool_kind": row.get("pool_kind"),
            "epoch_id": str(row.get("epoch_id")) if row.get("epoch_id") else None,
            "epoch_state": row.get("epoch_state"),
            "pool_eligibility": row.get("pool_eligibility"),
            "allocation_version": row.get("allocation_version"),
            "allocation_config_hash": row.get("allocation_config_hash"),
            "allocation_state": row.get("allocation_state"),
            "loss_contribution_rank": row.get("loss_contribution_rank"),
            "coverage_status": row.get("coverage_status"),
            "availability_status": "available" if authoritative else "unavailable",
            "availability_reason": None if authoritative else reason,
            "accounting_source": row.get("accounting_source"),
            "currency": "USDT",
            "conversion_applied": False,
            "authority": "strategy_allocation_truth" if authoritative else "shadow_only",
            "authority_label": (
                "epoch journal strategy allocation truth"
                if authoritative else "shadow strategy allocation projection"
            ),
            "coverage": {"closed_total": 0, "closed_verified": 0, "closed_unknown": 0},
            "status": status,
            "risk_capital_complete": False,
            "risk_capital_contract": "reporting_only_not_risk_capital",
        }
        for field in money_fields:
            item[field] = _exact_money(row.get(field)) if authoritative else None
        item.update({
            "allocated_capital": item["frozen_allocated_budget"],
            "capital_deployed": None,
            "capital_available": None,
            "realized_pnl": item["loss_contribution"],
            "known_realized_pnl": item["loss_contribution"],
            "unrealized_pnl": None,
            "net_pnl": None,
            "pnl_7d": None,
            "current_capital": item["realized_wallet"],
            "marked_equity": None,
        })
        health = health_by_strategy.get(str(item["strategy_id"]))
        item.update({
            "net_transfers": (
                health.get("net_transfers") if health and authoritative else None
            ),
            "net_contributed_capital": (
                health.get("net_contributed_capital")
                if health and authoritative else None
            ),
            "trading_contribution": (
                health.get("trading_contribution") if health and authoritative else None
            ),
            "downside_unrealized_pnl": (
                health.get("downside_unrealized_pnl")
                if health and authoritative else None
            ),
            "held_capital": health.get("held") if health and authoritative else None,
            "committed_capital": (
                health.get("committed") if health and authoritative else None
            ),
            "max_deployable": (
                health.get("max_deployable") if health and authoritative else None
            ),
            "reservation_health": (
                _public_reservations(
                    health.get("reservations"),
                    authoritative=authoritative,
                )
                if health else None
            ),
        })
        strategies.append(item)

    total_fields = (
        "allocated_capital", "opening_allocation", "capital_transfers",
        "frozen_allocated_budget", "trade_realized_pnl", "fee_pnl", "funding_pnl",
        "correction_pnl", "realized_wallet", "loss_contribution",
    )
    totals: dict[str, object] = {}
    for field in total_fields:
        values = [_exact_decimal(item.get(field)) for item in strategies]
        totals[field] = (
            _exact_money(sum((value for value in values if value is not None), Decimal(0)))
            if authoritative else None
        )
    for field in compatibility_money:
        totals.setdefault(field, None)
    totals.update({
        "pool_key": metadata.get("pool_key"),
        "epoch_id": str(metadata.get("epoch_id")) if metadata.get("epoch_id") else None,
        "currency": "USDT", "conversion_applied": False,
        "coverage_status": metadata.get("coverage_status"),
        "status": status, "risk_capital_complete": False,
        "risk_capital_contract": "reporting_only_not_risk_capital",
        "authority": "strategy_allocation_truth" if authoritative else "shadow_only",
    })
    strategy_accounting = {
        "mode": mode, "reservation_mode": reservation_mode,
        "status": status, "reason": reason,
        "display_ready": authoritative, "authoritative": authoritative,
        "pool": ({
            "key": metadata.get("pool_key"), "kind": metadata.get("pool_kind"),
            "eligibility_state": metadata.get("pool_eligibility"),
        } if metadata.get("pool_key") else None),
        "epoch": ({
            "id": str(metadata.get("epoch_id")), "state": metadata.get("epoch_state"),
        } if metadata.get("epoch_id") else None),
        "coverage_status": metadata.get("coverage_status"),
        "unattributed_balance": (
            _exact_money(metadata.get("unattributed_balance"))
            if authoritative else None
        ),
        "rounding_balance": (
            _exact_money(metadata.get("rounding_balance"))
            if authoritative else None
        ),
        "projection_as_of": (
            projection_time.astimezone(timezone.utc).isoformat()
            if projection_time is not None else None
        ),
        "display_max_age_seconds": display_max_age_seconds,
        "reservation_health": _public_reservation_health(
            reservation_health,
            authoritative=authoritative,
        ),
    }
    return {"strategy_accounting": strategy_accounting, "summary": totals, "strategies": strategies}


def _accounting_drift_sql(*, use_core: bool, use_ledger: bool) -> str:
    from nui.manager.pg_trades import _DERIVED_PNL_SQL

    core_cte = """
                    latest_core AS (
                        SELECT
                            NULL::text AS strategy_id,
                            NULL::numeric AS realized_pnl,
                            NULL::numeric AS unrealized_pnl,
                            NULL::numeric AS total_pnl,
                            NULL::numeric AS net_exposure,
                            NULL::timestamptz AS created_at
                        WHERE FALSE
                    ),
    """
    if use_core:
        core_cte = """
                    latest_core AS (
                        SELECT DISTINCT ON (strategy_id, currency)
                            strategy_id,
                            realized_pnl,
                            unrealized_pnl,
                            total_pnl,
                            net_exposure,
                            created_at
                        FROM nt_core_portfolio_snapshots
                        WHERE currency = 'USDT'
                        ORDER BY strategy_id, currency, created_at DESC
                    ),
        """

    ledger_cte = """
                    closed_ledger AS (
                        SELECT
                            NULL::text AS strategy_id,
                            NULL::numeric AS closed_ledger_realized_pnl
                        WHERE FALSE
                    ),
    """
    if use_ledger:
        ledger_cte = """
                    closed_ledger AS (
                        SELECT
                            strategy_id,
                            SUM(realized_pnl) AS closed_ledger_realized_pnl
                        FROM nt_core_closed_position_ledger
                        WHERE pnl_currency = 'USDT'
                        GROUP BY strategy_id
                    ),
        """

    return f"""
                    WITH
                    {core_cte}
                    {ledger_cte}
                    live_trade_pnl AS (
                        SELECT
                            strategy_id,
                            SUM(CASE WHEN status = 'open'
                                THEN COALESCE(upnl_usdt_num, upnl_usdt::numeric, 0)
                                ELSE 0 END) AS live_unrealized_pnl,
                            SUM(CASE WHEN status <> 'open'
                                THEN {_DERIVED_PNL_SQL}
                                ELSE 0 END) AS live_realized_pnl
                        FROM live_trades
                        GROUP BY strategy_id
                    )
                    SELECT
                        s.id AS strategy_id,
                        s.display_name AS strategy_name,
                        c.realized_pnl AS core_realized_pnl,
                        c.unrealized_pnl AS core_unrealized_pnl,
                        c.total_pnl AS core_total_pnl,
                        c.net_exposure AS core_net_exposure,
                        c.created_at AS core_created_at,
                        l.closed_ledger_realized_pnl AS closed_ledger_realized_pnl,
                        t.live_realized_pnl,
                        t.live_unrealized_pnl,
                        ABS(
                            COALESCE(c.realized_pnl, l.closed_ledger_realized_pnl, 0)
                            - COALESCE(t.live_realized_pnl, 0)
                        ) AS absolute_realized_drift,
                        c.strategy_id IS NULL AS missing_core_projection,
                        l.strategy_id IS NULL AS missing_closed_ledger
                    FROM strategies s
                    LEFT JOIN latest_core c ON c.strategy_id = s.id
                    LEFT JOIN closed_ledger l ON l.strategy_id = s.id
                    LEFT JOIN live_trade_pnl t ON t.strategy_id = s.id
                    ORDER BY s.display_name
                    """
_order_events_has_tags_col: bool = False


def _classify_is_safety(order_type, tags) -> bool:
    """Whether a Failed-Entries row is a protective/exit (SAFETY) order rather
    than a failed entry.

    I-4 H1: the ground truth is the canonical "safety" order tag, stamped by the
    Nautilus_Strategies discriminator on every hard_floor stop, reduce-only
    close, and SDK force_exit/close/reduce order. This catches the denied MARKET
    reduce-only protective close (the SAHARA case) that the order_type='STOP*'
    proxy alone missed. The STOP* proxy is retained as a fallback so rows written
    before the tag rollout (tags NULL/absent) still badge hard_floor stops.

    The tag match is case-insensitive so a casing drift in the discriminator
    (which emits lowercase ``"safety"`` today, hard_floor_stop.py:48) cannot
    silently down-classify a protective order back to a retryable entry.
    """
    if tags and any(str(t).lower() == _SAFETY_ORDER_TAG for t in tags):
        return True
    return str(order_type or "").upper().startswith("STOP")


def _order_events_tags_available(db) -> bool:
    """True once ``order_events.tags`` exists in the live schema.

    Cached-positive: probes cheaply while the column is absent (pre-migration)
    and freezes ``True`` once it appears (the caller self-heals a later drop —
    e.g. an operator rollback while the manager stays up — by resetting this flag
    on a SELECT failure). A negative result is re-probed each call so the reader
    self-heals the first request after the migration applies (no manager restart).

    Schema-qualified to ``current_schema()`` so an ``order_events.tags`` in some
    other schema on the same DB cannot false-positive the reader against the
    real (public) table.
    """
    global _order_events_has_tags_col
    if _order_events_has_tags_col:
        return True
    try:
        row = db.execute(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_schema = current_schema() "
            "AND table_name = 'order_events' AND column_name = 'tags' LIMIT 1"
        ).fetchone()
    except Exception:
        # The probe aborted the (non-autocommit) transaction; roll it back so the
        # caller's subsequent SELECT runs cleanly on the pre-migration fallback
        # path. The panel must never 500 because the probe hiccuped. Degrade to
        # "column absent".
        try:
            db.rollback()
        except Exception:
            pass
        return False
    if row:
        _order_events_has_tags_col = True
    return _order_events_has_tags_col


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


def _require_csrf_token_local(request: Request) -> None:
    """Late-bound CSRF Depends wrapper — same pattern as _require_authed_local."""
    from nui.manager.manager import require_csrf_token
    return require_csrf_token(request)


def _jsonable(value):
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    try:
        return float(value)
    except (TypeError, ValueError):
        return value


def _num(value) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _journal_num_or_none(value) -> float | None:
    from math import isfinite

    if value is None or isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return numeric if isfinite(numeric) else None


def _journal_where(strategy: Optional[str], status: str, symbol: Optional[str]) -> tuple[str, list]:
    status = (status or "all").lower()
    if status not in {"all", "open", "closed"}:
        raise HTTPException(status_code=422, detail="status must be one of: all, open, closed")
    where = ["1=1"]
    params: list = []
    if strategy:
        where.append("lt.strategy_id = %s")
        params.append(strategy)
    if symbol:
        where.append("upper(lt.symbol) LIKE upper(%s)")
        params.append(f"%{symbol.strip()}%")
    if status == "open":
        where.append("lt.status = 'open'")
    elif status == "closed":
        where.append("lt.status <> 'open'")
    return " AND ".join(where), params


def _adapt_journal_row(row: dict) -> dict:
    qty = _num(row.get("qty"))
    current = _num(row.get("current_price")) or _num(row.get("entry_price"))
    status = str(row.get("status") or "").lower()
    deployed = abs(qty * current) if status == "open" else 0.0
    realized = _journal_num_or_none(row.get("realized_pnl")) if status != "open" else 0.0
    unrealized = _journal_num_or_none(row.get("unrealized_pnl")) if status == "open" else 0.0
    net_pnl = None if realized is None or unrealized is None else realized + unrealized
    return {
        "id": row.get("id"),
        "strategy_id": row.get("strategy_id"),
        "strategy_name": row.get("strategy_name") or row.get("strategy_id"),
        "symbol": row.get("symbol"),
        "venue": row.get("venue"),
        "side": row.get("side"),
        "direction": row.get("direction"),
        "status": status,
        "entry_time": _jsonable(row.get("entry_ts")),
        "exit_time": _jsonable(row.get("exit_ts")),
        "entry_price": _jsonable(row.get("entry_price")),
        "exit_price": _jsonable(row.get("exit_price")),
        "current_price": _jsonable(row.get("current_price")),
        "qty": _jsonable(row.get("qty")),
        "stake_amount": _jsonable(row.get("stake_amount")),
        "capital_deployed": deployed,
        "realized_pnl": realized,
        "unrealized_pnl": unrealized,
        "net_pnl": net_pnl,
        "pnl_pct": _jsonable(row.get("pnl_pct")),
        "fee_usdt": _jsonable(row.get("fee_usdt")),
        "reason": row.get("reason"),
        "entry_tag": row.get("entry_tag"),
        "nt_position_id": row.get("nt_position_id"),
        "opening_order_id": row.get("opening_order_id"),
        "closing_order_id": row.get("closing_order_id"),
        "recon_status": row.get("recon_status"),
    }


_JOURNAL_COLUMNS = [
    "id", "strategy_id", "strategy_name", "symbol", "venue", "side", "direction",
    "status", "entry_time", "exit_time", "entry_price", "exit_price",
    "current_price", "qty", "stake_amount", "capital_deployed",
    "realized_pnl", "unrealized_pnl", "net_pnl", "pnl_pct", "fee_usdt",
    "reason", "entry_tag", "nt_position_id", "opening_order_id",
    "closing_order_id", "recon_status",
]


def _fetch_trade_journal(
    *,
    strategy: Optional[str],
    status: str,
    symbol: Optional[str],
    limit: int,
    offset: int,
) -> tuple[list[dict], int]:
    from nui.manager import manager as _mgr
    from nui.manager.pg_trades import _DERIVED_PNL_PCT_SQL, _DERIVED_PNL_SQL

    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    where, params = _journal_where(strategy, status, symbol)
    sql = f"""
        SELECT
            lt.id, lt.strategy_id, COALESCE(s.display_name, lt.strategy_id) AS strategy_name,
            lt.symbol, lt.venue, lt.side,
            COALESCE(lt.direction, CASE WHEN lt.pos_dir < 0 THEN 'short' ELSE 'long' END) AS direction,
            lt.status, lt.entry_ts, lt.exit_ts,
            COALESCE(lt.entry_price_num, lt.entry_price::numeric) AS entry_price,
            COALESCE(lt.exit_price_num, lt.exit_price::numeric) AS exit_price,
            COALESCE(lt.current_price_num, lt.current_price::numeric) AS current_price,
            COALESCE(lt.qty_num, lt.qty::numeric) AS qty,
            COALESCE(lt.stake_amount_num, lt.stake_amount::numeric) AS stake_amount,
            CASE WHEN lt.status = 'open'
                THEN COALESCE(lt.upnl_usdt_num, lt.upnl_usdt::numeric)
                ELSE 0
            END AS unrealized_pnl,
            CASE WHEN lt.status <> 'open' THEN {_DERIVED_PNL_SQL} ELSE 0 END AS realized_pnl,
            {_DERIVED_PNL_PCT_SQL} AS pnl_pct,
            COALESCE(lt.fee_usdt_num, lt.fee_usdt::numeric) AS fee_usdt,
            lt.reason, lt.entry_tag, lt.nt_position_id,
            lt.opening_order_id, lt.closing_order_id, lt.recon_status
        FROM live_trades lt
        LEFT JOIN strategies s ON s.id = lt.strategy_id
        WHERE {where}
        ORDER BY COALESCE(lt.exit_ts, lt.entry_ts, lt.created_ts) DESC NULLS LAST, lt.id DESC
        LIMIT %s OFFSET %s
    """
    count_sql = f"SELECT COUNT(*) AS n FROM live_trades lt WHERE {where}"
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(count_sql, params)
                total = int((cur.fetchone() or {}).get("n") or 0)
                cur.execute(sql, params + [limit, offset])
                rows = [_adapt_journal_row(dict(r)) for r in cur.fetchall()]
        return rows, total
    except Exception as exc:
        _mgr.log.error(f"[REPORTS] trade journal query failed: {exc}")
        raise HTTPException(status_code=500, detail="Trade journal query failed")


# ─────────────────────────────────────────────────────────────────────────────
# Reports — Orders / Order-events / Fills / Positions / Account
# ─────────────────────────────────────────────────────────────────────────────

def _build_legacy_capital_payload(rows: list[dict]) -> dict:
    from math import isfinite

    total_fields = (
        "allocated_capital", "capital_deployed", "open_reserved_entry_capital",
        "open_mark_notional", "capital_available", "realized_pnl",
        "known_realized_pnl", "unrealized_pnl", "net_pnl", "pnl_7d",
        "current_capital", "marked_equity",
    )
    money_sources = {
        "allocated_capital": "allocated_capital",
        "capital_deployed": "capital_deployed",
        "open_reserved_entry_capital": "open_reserved_entry_capital",
        "open_mark_notional": "open_mark_notional",
        "capital_available": "capital_available",
        "realized_pnl": "realized_pnl",
        "known_realized_pnl": "trade_realized_pnl",
        "unrealized_pnl": "unrealized_pnl",
        "net_pnl": "net_pnl",
        "pnl_7d": "pnl_7d",
        "current_capital": "current_capital",
        "marked_equity": "marked_equity",
    }

    def strict_decimal(value) -> Decimal | None:
        if value is None or isinstance(value, bool):
            return None
        try:
            if isinstance(value, Decimal):
                result = value
            elif isinstance(value, int):
                result = Decimal(value)
            elif isinstance(value, float):
                if not isfinite(value):
                    return None
                result = Decimal(str(value))
            elif isinstance(value, str) and value.strip():
                result = Decimal(value.strip())
            else:
                return None
        except (InvalidOperation, TypeError, ValueError):
            return None
        return result if result.is_finite() else None

    def strict_num(value) -> tuple[float | None, Decimal | None]:
        decimal_value = strict_decimal(value)
        if decimal_value is None:
            return None, None
        try:
            numeric_value = float(decimal_value)
        except (OverflowError, ValueError):
            return None, None
        if not isfinite(numeric_value):
            return None, None
        if numeric_value == 0.0 and decimal_value != 0:
            return None, None
        return numeric_value, decimal_value

    def strict_count(value) -> tuple[int | None, bool]:
        if value is None:
            return None, False
        decimal_value = strict_decimal(value)
        if (
            decimal_value is None
            or decimal_value < 0
            or decimal_value != decimal_value.to_integral_value()
        ):
            return None, True
        return int(decimal_value), False

    def complete_count_sum(field: str) -> int | None:
        values = [item["coverage"][field] for item in strategies]
        if not values or any(value is None for value in values):
            return None
        return sum(values)

    def strict_bool(value) -> bool | None:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized == "true":
                return True
            if normalized == "false":
                return False
        return None

    def complete_sum(field: str):
        values = aggregate_values[field]
        if not values or any(value is None for value in values):
            return None
        numeric_value, _ = strict_num(sum(values, Decimal(0)))
        return numeric_value

    def count_values(field: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in strategies:
            value = item["consistency"].get(field)
            if value is not None:
                counts[str(value)] = counts.get(str(value), 0) + 1
        return dict(sorted(counts.items()))

    strategies = []
    aggregate_values: dict[str, list[Decimal | None]] = {
        field: [] for field in total_fields
    }
    for row in rows:
        closed_total, closed_total_invalid = strict_count(row.get("closed_total_count"))
        closed_verified, closed_verified_invalid = strict_count(
            row.get("closed_verified_count")
        )
        closed_unknown_raw = row.get("closed_unknown_count")
        if closed_unknown_raw is None:
            closed_unknown_raw = row.get("unknown_pnl_rows")
        closed_unknown, closed_unknown_invalid = strict_count(closed_unknown_raw)
        pnl_7d_unknown, pnl_7d_unknown_invalid = strict_count(
            row.get("pnl_7d_unknown_count")
        )
        closed_counts_inconsistent = (
            closed_total is not None
            and closed_verified is not None
            and closed_unknown is not None
            and closed_total != closed_verified + closed_unknown
        )
        invalid_count = any((
            closed_total_invalid,
            closed_verified_invalid,
            closed_unknown_invalid,
            pnl_7d_unknown_invalid,
        ))
        coverage_status = row.get("coverage_status")
        parsed_money: dict[str, float | None] = {}
        parsed_decimals: dict[str, Decimal | None] = {}
        invalid_money_fields = []
        for output_field, source_field in money_sources.items():
            raw_value = row.get(source_field)
            numeric_value, decimal_value = strict_num(raw_value)
            parsed_money[output_field] = numeric_value
            parsed_decimals[output_field] = decimal_value
            if raw_value is not None and numeric_value is None:
                invalid_money_fields.append(output_field)
        if (
            (pnl_7d_unknown is not None and pnl_7d_unknown > 0)
            or pnl_7d_unknown_invalid
        ):
            parsed_money["pnl_7d"] = None
            parsed_decimals["pnl_7d"] = None
        known_realized_missing = (
            closed_verified is not None
            and closed_verified > 0
            and parsed_money["known_realized_pnl"] is None
        )
        closed_economics_available = (
            closed_total is not None
            and closed_verified is not None
            and closed_unknown is not None
            and not closed_counts_inconsistent
            and closed_unknown == 0
            and not known_realized_missing
        )
        if not closed_economics_available:
            for field in (
                "realized_pnl", "net_pnl", "current_capital",
                "marked_equity", "capital_available",
            ):
                parsed_money[field] = None
                parsed_decimals[field] = None

        diagnostic_values = {}
        invalid_diagnostics = []
        for output_field, source_field in (
            ("core_realized_pnl", "diagnostic_core_realized_pnl"),
            ("core_unrealized_pnl", "diagnostic_core_unrealized_pnl"),
            ("core_net_exposure", "diagnostic_core_net_exposure"),
        ):
            raw_value = row.get(source_field)
            numeric_value, _ = strict_num(raw_value)
            diagnostic_values[output_field] = numeric_value
            if raw_value is not None and numeric_value is None:
                invalid_diagnostics.append(output_field)
        attribution_conflict = strict_bool(row.get("attribution_conflict"))
        consistency = {
            **diagnostic_values,
            "core_source": row.get("diagnostic_core_source"),
            "core_scope_status": row.get("core_scope_status"),
            "core_consistency_status": row.get("core_consistency_status"),
            "attribution_conflict": attribution_conflict,
        }
        item = {
            "strategy_id": row.get("strategy_id"),
            "strategy_name": row.get("strategy_name") or row.get("strategy_id"),
            **parsed_money,
            "accounting_source": row.get("accounting_source") or "live_trades_fallback",
            "currency": "USDT", "conversion_applied": False,
            "coverage": {"closed_total": closed_total, "closed_verified": closed_verified,
                         "closed_unknown": closed_unknown,
                         "pnl_7d_unknown": pnl_7d_unknown},
            "coverage_status": coverage_status,
            "consistency": consistency,
            "risk_capital_complete": False,
            "risk_capital_contract": "reporting_only_not_risk_capital",
            "authority": "diagnostic_only",
            "authority_label": "legacy journal estimate — not account authority",
        }
        incomplete_fields = (
            "allocated_capital", "capital_deployed", "open_reserved_entry_capital",
            "open_mark_notional", "realized_pnl", "unrealized_pnl", "net_pnl",
            "pnl_7d", "current_capital", "marked_equity", "capital_available",
        )
        missing_fields = [field for field in incomplete_fields if item[field] is None]
        coverage_complete = coverage_status == "COMPLETE"
        missing_coverage_counts = [
            field
            for field, value in (
                ("closed_total_count", closed_total),
                ("closed_verified_count", closed_verified),
                ("closed_unknown_count", closed_unknown),
                ("pnl_7d_unknown_count", pnl_7d_unknown),
            )
            if value is None
        ]
        unknown_coverage = []
        if closed_unknown is not None and closed_unknown > 0:
            unknown_coverage.append(f"closed_unknown_count={closed_unknown}")
        if pnl_7d_unknown is not None and pnl_7d_unknown > 0:
            unknown_coverage.append(f"pnl_7d_unknown_count={pnl_7d_unknown}")
        coverage_evidence_incomplete = bool(
            missing_coverage_counts
            or invalid_count
            or unknown_coverage
            or closed_counts_inconsistent
            or known_realized_missing
        )
        invalid_projection = bool(
            invalid_money_fields or invalid_diagnostics or invalid_count
        )
        raw_reason = row.get("projection_unavailable_reason")
        reason = str(raw_reason).strip() if raw_reason is not None else ""
        item["status"] = "ok" if (
            coverage_complete
            and attribution_conflict is False
            and not invalid_projection
            and not coverage_evidence_incomplete
            and not missing_fields
            and not reason
        ) else "unavailable"
        if not reason and coverage_status != "COMPLETE":
            reason = (
                "strategy coverage status is missing"
                if coverage_status in (None, "")
                else f"strategy coverage is incomplete: {coverage_status}"
            )
        if not reason and attribution_conflict is True:
            reason = "strategy attribution conflict is present"
        if not reason and attribution_conflict is None:
            reason = "strategy attribution conflict status is unavailable"
        if not reason and missing_coverage_counts:
            reason = "strategy coverage counts are unavailable: " + ", ".join(
                sorted(missing_coverage_counts)
            )
        if not reason and unknown_coverage:
            reason = (
                "strategy coverage marked COMPLETE but unknown coverage remains: "
                + ", ".join(unknown_coverage)
            )
        if not reason and closed_counts_inconsistent:
            reason = (
                "closed coverage counts are inconsistent: "
                f"closed_total_count={closed_total}, "
                f"closed_verified_count={closed_verified}, "
                f"closed_unknown_count={closed_unknown}"
            )
        if not reason and known_realized_missing:
            reason = (
                "closed coverage reports verified rows but known_realized_pnl "
                "is unavailable"
            )
        if not reason and invalid_projection:
            invalid_fields = sorted(
                invalid_money_fields + invalid_diagnostics
                + (["coverage counts"] if invalid_count else [])
            )
            reason = "strategy projection contains invalid values: " + ", ".join(
                invalid_fields
            )
        if not reason and missing_fields:
            reason = "strategy projection is incomplete: " + ", ".join(missing_fields)
        item["projection_unavailable_reason"] = reason or None
        if item["status"] == "unavailable":
            # Completeness-dependent economics must never survive an unavailable
            # projection merely because the database row also supplied numbers.
            # Keep independently reportable allocation/deployment and the known
            # realized subtotal, but fail closed for derived PnL/capital fields.
            for field in (
                "realized_pnl", "unrealized_pnl", "net_pnl", "pnl_7d",
                "current_capital", "marked_equity", "capital_available",
            ):
                item[field] = None
                parsed_money[field] = None
                parsed_decimals[field] = None
        strategies.append(item)
        for field in total_fields:
            aggregate_values[field].append(parsed_decimals[field])

    totals = {field: complete_sum(field) for field in total_fields}
    closed_total = complete_count_sum("closed_total")
    closed_verified = complete_count_sum("closed_verified")
    closed_unknown = complete_count_sum("closed_unknown")
    pnl_7d_unknown = complete_count_sum("pnl_7d_unknown")
    conflict_count = sum(
        item["consistency"]["attribution_conflict"] is True
        or item["coverage_status"] == "ATTRIBUTION_CONFLICT"
        for item in strategies
    )
    has_attribution_conflict = conflict_count > 0
    if has_attribution_conflict:
        summary_coverage_status = "ATTRIBUTION_CONFLICT"
    elif strategies and all(item["status"] == "ok" for item in strategies):
        summary_coverage_status = "COMPLETE"
    else:
        summary_coverage_status = "INCOMPLETE"
    conflict_reasons = sorted({
        item["projection_unavailable_reason"]
        for item in strategies
        if item["projection_unavailable_reason"] and (
            item["coverage_status"] == "ATTRIBUTION_CONFLICT"
            or item["consistency"]["attribution_conflict"] is True
        )
    })
    other_reasons = sorted({
        item["projection_unavailable_reason"]
        for item in strategies
        if item["projection_unavailable_reason"]
        and item["projection_unavailable_reason"] not in conflict_reasons
    })
    unavailable_reasons = conflict_reasons + other_reasons
    aggregate_failed_fields = sorted(
        field
        for field in total_fields
        if aggregate_values[field]
        and all(value is not None for value in aggregate_values[field])
        and totals[field] is None
    )
    if aggregate_failed_fields:
        unavailable_reasons.append(
            "strategy aggregate exceeds JSON numeric range: "
            + ", ".join(aggregate_failed_fields)
        )
    if not strategies:
        unavailable_reasons = [
            "strategy coverage is unavailable: no strategy rows were returned"
        ]
    conflict_values = [
        item["consistency"]["attribution_conflict"] for item in strategies
    ]
    summary_conflict = (
        True
        if has_attribution_conflict
        else None if not conflict_values or any(value is None for value in conflict_values)
        else False
    )
    aggregate_failed = bool(aggregate_failed_fields)
    summary_unavailable = (
        not strategies
        or any(item["status"] == "unavailable" for item in strategies)
        or aggregate_failed
    )
    if summary_unavailable and summary_coverage_status == "COMPLETE":
        summary_coverage_status = "INCOMPLETE"
    totals.update({
        "currency": "USDT", "conversion_applied": False,
        "coverage": {"closed_total": closed_total, "closed_verified": closed_verified,
                     "closed_unknown": closed_unknown,
                     "pnl_7d_unknown": pnl_7d_unknown},
        "coverage_status": summary_coverage_status,
        "projection_unavailable_reason": (
            "; ".join(unavailable_reasons) if unavailable_reasons else None
        ),
        "consistency": {
            "attribution_conflict": summary_conflict,
            "attribution_conflict_count": conflict_count,
            "core_source_counts": count_values("core_source"),
            "core_scope_status_counts": count_values("core_scope_status"),
            "core_consistency_status_counts": count_values("core_consistency_status"),
        },
        "status": "unavailable" if summary_unavailable else "ok",
        "risk_capital_complete": False,
        "risk_capital_contract": "reporting_only_not_risk_capital",
        "authority": "diagnostic_only",
        "authority_label": "legacy journal estimate — not account authority",
    })
    return {"summary": totals, "strategies": strategies}

@router.get("/reports/capital-summary")
def get_capital_summary(
    currency: str = Query(default="USDT"),
    pool: str | None = Query(default=None, pattern=r"^[A-Za-z0-9_.:-]+$"),
    _=Depends(_require_authed_local),
):
    """Existing capital summary, backed by the canonical wallet projection."""
    from nui.manager import manager as _mgr
    from nui.manager.routers.diagnostics import (
        _build_accounting_account_model,
        _read_accounting_account_model,
    )
    from nui.sdk.settings import get_settings

    _require_usdt_currency(currency)
    settings = get_settings()
    strategy_mode = str(getattr(settings, "strategy_accounting_mode", "off"))
    reservation_mode = str(getattr(settings, "capital_reservation_mode", "off"))
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        # Legacy diagnostics intentionally remain on the manager's established
        # connection.  The Phase-3 wallet projection uses only the scoped
        # accounting-manager pool; account and allocation truth never share a
        # query or silently inherit one another's authority.
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                trade_date_override = _read_capital_summary_trade_date_override(cur)
                cur.execute(
                    "SELECT * FROM public.strategy_capital_pnl_summary(%s,%s,%s,false)",
                    ("USDT", trade_date_override, pool),
                )
                legacy_rows = [dict(row) for row in cur.fetchall()]
        strategy_rows = []
        reservation_health_by_pool: dict[str, dict] = {}
        if strategy_mode != "off" and _mgr._pg_accounting_conn is not None:
            with _mgr._pg_accounting_conn.connection() as accounting_conn:
                with accounting_conn.cursor(
                    cursor_factory=psycopg2.extras.RealDictCursor
                ) as cur:
                    cur.execute(
                        "SELECT * FROM public.strategy_capital_pnl_summary(%s,%s,%s,true)",
                        ("USDT", None, pool),
                    )
                    strategy_rows = [dict(row) for row in cur.fetchall()]
                    cur.execute("SELECT * FROM public.read_accounting_manager_health()")
                    pool_health_rows = [dict(row) for row in cur.fetchall()]
                    for pool_health in pool_health_rows:
                        pool_id = pool_health.get("pool_id")
                        if not pool_id:
                            continue
                        cur.execute(
                            "SELECT public.read_capital_reservation_health(%s::uuid)",
                            (pool_id,),
                        )
                        health_row = cur.fetchone()
                        health = (
                            dict(health_row)["read_capital_reservation_health"]
                            if health_row else None
                        )
                        if isinstance(health, dict) and health.get("pool_key"):
                            reservation_health_by_pool[str(health["pool_key"])] = health
        if pool is not None and strategy_mode != "off" and not strategy_rows:
            raise HTTPException(status_code=422, detail="Unknown accounting pool")
        legacy = _build_legacy_capital_payload(legacy_rows)
        accounting_mode = settings.accounting_mode
        account_headline = _build_accounting_account_model(
            None, accounting_mode=accounting_mode
        )
        if _mgr._pg_accounting_conn is not None:
            try:
                with _mgr._pg_accounting_conn.connection() as accounting_conn:
                    with accounting_conn.cursor(
                        cursor_factory=psycopg2.extras.RealDictCursor
                    ) as cur:
                        account_headline = _read_accounting_account_model(
                            cur, accounting_mode=accounting_mode
                        )
            except Exception as exc:
                _mgr.log.warning(
                    f"[REPORTS] accounting headline read failed: {exc}"
                )
        if strategy_mode == "off":
            current = {
                "strategy_accounting": {
                    "mode": "off", "reservation_mode": reservation_mode,
                    "status": "off", "reason": None,
                    "display_ready": False, "authoritative": False,
                    "pool": None, "epoch": None, "coverage_status": None,
                    "unattributed_balance": None, "rounding_balance": None,
                },
                **legacy,
            }
        else:
            metadata = next(
                (row for row in strategy_rows if row.get("row_kind") == "POOL_STATUS"),
                strategy_rows[0] if strategy_rows else {},
            )
            selected_health = reservation_health_by_pool.get(
                str(metadata.get("pool_key") or "")
            )
            projection_as_of = (
                selected_health.get("source_fresh_at")
                if selected_health else None
            )
            if isinstance(projection_as_of, datetime):
                projection_as_of = projection_as_of.isoformat()
            for row in strategy_rows:
                row["projection_as_of"] = projection_as_of
            current = _build_strategy_accounting_payload(
                strategy_rows,
                strategy_accounting_mode=strategy_mode,
                capital_reservation_mode=reservation_mode,
                display_max_age_seconds=(
                    getattr(
                        settings,
                        "strategy_accounting_display_max_age_seconds",
                        30,
                    )
                ),
                reservation_health=selected_health,
            )
        return {
            "currency": "USDT",
            "conversion_applied": False,
            "account_headline": account_headline,
            **current,
            "legacy_diagnostics": {
                "label": "legacy journal estimate — not account authority",
                "authority": "diagnostic_only",
                **legacy,
            },
        }
    except HTTPException:
        raise
    except Exception as exc:
        _mgr.log.error(f"[REPORTS] capital summary query failed: {exc}")
        raise HTTPException(status_code=500, detail="Capital summary failed")


@router.get("/reports/accounting-drift")
def get_accounting_drift(
    _=Depends(_require_authed_local),
):
    """Compare NT-core accounting projection against the live_trades journal."""
    from nui.manager import manager as _mgr

    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    warn_threshold = _num(os.environ.get("ACCOUNTING_DRIFT_WARN_USDT", "1.0"))
    cycle_id = f"accounting-drift-{uuid.uuid4()}"
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        to_regclass('public.nt_core_portfolio_snapshots') AS core_table,
                        to_regclass('public.nt_core_closed_position_ledger') AS ledger_table
                    """
                )
                probe = cur.fetchone() or {}
                use_core = bool(probe.get("core_table"))
                use_ledger = bool(probe.get("ledger_table"))
                cur.execute(_accounting_drift_sql(use_core=use_core, use_ledger=use_ledger))
                rows = [dict(row) for row in cur.fetchall()]

                results = []
                for row in rows:
                    drift = _num(row.get("absolute_realized_drift"))
                    over_threshold = drift > warn_threshold
                    item = {
                        "strategy_id": row.get("strategy_id"),
                        "strategy_name": row.get("strategy_name") or row.get("strategy_id"),
                        "core_realized_pnl": _num(row.get("core_realized_pnl")),
                        "core_unrealized_pnl": _num(row.get("core_unrealized_pnl")),
                        "core_total_pnl": _num(row.get("core_total_pnl")),
                        "core_net_exposure": _num(row.get("core_net_exposure")),
                        "closed_ledger_realized_pnl": _num(row.get("closed_ledger_realized_pnl")),
                        "live_trades_realized_pnl": _num(row.get("live_realized_pnl")),
                        "live_trades_unrealized_pnl": _num(row.get("live_unrealized_pnl")),
                        "absolute_realized_drift": drift,
                        "missing_core_projection": bool(row.get("missing_core_projection")),
                        "missing_closed_ledger": bool(row.get("missing_closed_ledger")),
                        "core_created_at": _jsonable(row.get("core_created_at")),
                        "threshold_usdt": warn_threshold,
                        "over_threshold": over_threshold,
                    }
                    results.append(item)
                    if not over_threshold:
                        continue
                    cur.execute(
                        """
                        INSERT INTO reconciliation_log (
                            strategy_id, cycle_id, symbol, direction, action_type, severity,
                            binance_state, pg_state, nt_state, expected_update, resolved, reason
                        )
                        VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s)
                        """,
                        (
                            str(item["strategy_id"]),
                            cycle_id,
                            "ACCOUNTING",
                            "n/a",
                            "ACCOUNTING_DRIFT",
                            "WARN",
                            json.dumps({}),
                            json.dumps({
                                "live_trades_realized_pnl": item["live_trades_realized_pnl"],
                                "live_trades_unrealized_pnl": item["live_trades_unrealized_pnl"],
                            }, sort_keys=True),
                            json.dumps({
                                "core_realized_pnl": item["core_realized_pnl"],
                                "core_unrealized_pnl": item["core_unrealized_pnl"],
                                "closed_ledger_realized_pnl": item["closed_ledger_realized_pnl"],
                                "missing_core_projection": item["missing_core_projection"],
                                "missing_closed_ledger": item["missing_closed_ledger"],
                            }, sort_keys=True),
                            json.dumps({"threshold_usdt": warn_threshold}, sort_keys=True),
                            False,
                            f"Accounting drift exceeds {warn_threshold:.2f} USDT",
                        ),
                    )
        return {
            "threshold_usdt": warn_threshold,
            "cycle_id": cycle_id,
            "strategies": results,
        }
    except Exception as exc:
        _mgr.log.error(f"[REPORTS] accounting drift query failed: {exc}")
        raise HTTPException(status_code=500, detail="Accounting drift query failed")


@router.get("/reports/pnl-unknown-candidates")
def get_unknown_pnl_candidates(
    period: str = Query(default="all"),
    strategy: Optional[str] = Query(default=None),
    limit: int = Query(default=500, ge=1, le=5000),
    currency: str = Query(default="USDT"),
    _=Depends(_require_authed_local),
):
    """Read-only list of closed rows whose PnL cannot be verified/derived.

    This report intentionally does not repair data. It gives operators a
    per-strategy/per-period candidate set to inspect before any separate,
    explicit remediation plan.
    """
    from nui.manager import manager as _mgr
    from nui.manager.pg_trades import _DERIVED_PNL_SQL

    _require_usdt_currency(currency)
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    period_key = str(period or "all").strip().lower()
    if period_key not in _UNKNOWN_PNL_PERIODS:
        raise HTTPException(status_code=422, detail="period must be one of: day, week, month, all")

    where = [
        "lt.status IN ('closed','reconciled_closed')",
        f"({_DERIVED_PNL_SQL}) IS NULL",
    ]
    params: list = []
    period_interval = _UNKNOWN_PNL_PERIODS[period_key]
    if period_interval is not None:
        where.append("COALESCE(lt.exit_ts, lt.created_ts, lt.entry_ts) >= NOW() - %s::interval")
        params.append(period_interval)
    if strategy:
        where.append("lt.strategy_id = %s")
        params.append(strategy)

    sql = f"""
        SELECT
            lt.id,
            lt.strategy_id,
            COALESCE(s.display_name, lt.strategy_id) AS strategy_name,
            lt.symbol,
            lt.status,
            lt.recon_status,
            lt.entry_ts,
            lt.exit_ts,
            lt.entry_price,
            lt.exit_price,
            lt.qty,
            lt.pnl_usdt,
            lt.pnl_usdt_num,
            lt.pnl_currency,
            CASE
                WHEN COALESCE(upper(lt.pnl_currency), 'USDT') <> 'USDT' THEN 'non_usdt_pnl_currency'
                WHEN lt.pnl_usdt_num IS NULL AND lt.pnl_usdt IS NULL THEN 'missing_pnl_usdt'
                WHEN COALESCE(lt.entry_price_num, lt.entry_price::numeric) IS NULL THEN 'missing_entry_price'
                WHEN COALESCE(lt.exit_price_num, lt.exit_price::numeric) IS NULL THEN 'missing_exit_price'
                WHEN COALESCE(lt.qty_num, lt.qty::numeric) IS NULL THEN 'missing_qty'
                ELSE 'unverified'
            END AS unknown_reason
        FROM live_trades lt
        LEFT JOIN strategies s ON s.id = lt.strategy_id
        WHERE {" AND ".join(where)}
        ORDER BY COALESCE(lt.exit_ts, lt.created_ts, lt.entry_ts) DESC NULLS LAST, lt.id DESC
        LIMIT %s
    """
    params.append(limit)

    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(sql, params)
                rows = [dict(r) for r in cur.fetchall()]
        for row in rows:
            for key in ("entry_ts", "exit_ts"):
                row[key] = _jsonable(row.get(key))
        return {
            "period": period_key,
            "strategy": strategy,
            "currency": "USDT",
            "conversion_applied": False,
            "read_only": True,
            "candidates": rows,
            "count": len(rows),
        }
    except Exception as exc:
        _mgr.log.error(f"[REPORTS] unknown PnL candidate query failed: {exc}")
        raise HTTPException(status_code=500, detail="Unknown PnL candidate query failed")


@router.get("/reports/portfolio-realized-pnl")
def get_portfolio_realized_pnl(
    range: str = Query(default="All"),
    period: str = Query(default="day"),
    currency: str = Query(default="USDT"),
    _=Depends(_require_authed_local),
):
    """Portfolio-level realized PnL buckets for the top-bar graph.

    Only closed/reconciled rows are included. Open trade mark-to-market PnL is
    intentionally excluded so the graph is accounting-realized history.
    """
    from nui.manager import manager as _mgr
    from nui.manager.pg_trades import _DERIVED_PNL_SQL

    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")

    _require_usdt_currency(currency)
    raw_range = str(range or "All").strip()
    range_key = "All" if raw_range.lower() == "all" else raw_range.upper()
    period_key = str(period or "day").strip().lower()
    if range_key not in _PORTFOLIO_PNL_RANGE_CUTOFFS:
        raise HTTPException(status_code=422, detail="range must be one of: 1W, 1M, 3M, YTD, All")
    if period_key not in _PORTFOLIO_PNL_PERIODS:
        raise HTTPException(status_code=422, detail="period must be one of: day, week, month")

    now = datetime.now(timezone.utc)
    cutoff = _PORTFOLIO_PNL_RANGE_CUTOFFS[range_key](now)
    period_sql = _PORTFOLIO_PNL_PERIODS[period_key]
    where = ["status IN ('closed','reconciled_closed')", "exit_ts IS NOT NULL"]
    params: list = []
    if cutoff is not None:
        where.append("exit_ts >= %s")
        params.append(cutoff)
    where_sql = " AND ".join(where)

    bucket_expr = f"DATE_TRUNC('{period_sql}', exit_ts AT TIME ZONE 'UTC')"
    sql = f"""
        SELECT
            EXTRACT(EPOCH FROM {bucket_expr} AT TIME ZONE 'UTC') AS ts,
            {bucket_expr}::date AS bucket,
            SUM({_DERIVED_PNL_SQL}) AS pnl,
            COUNT({_DERIVED_PNL_SQL}) AS known_count,
            COUNT(*) FILTER (WHERE ({_DERIVED_PNL_SQL}) IS NULL) AS unknown_count,
            COUNT(*) AS trade_count
        FROM live_trades
        WHERE {where_sql}
        GROUP BY {bucket_expr}
        ORDER BY 1 ASC
    """
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(sql, params)
                rows = [dict(r) for r in cur.fetchall()]
    except Exception as exc:
        _mgr.log.error(f"[REPORTS] portfolio realized PnL query failed: {exc}")
        raise HTTPException(status_code=500, detail="Portfolio realized PnL query failed")

    points = []
    cumulative = 0.0
    unknown_buckets = 0
    for row in rows:
        known_count = int(row.get("known_count") or 0)
        unknown_count = int(row.get("unknown_count") or 0)
        trade_count = int(row.get("trade_count") or 0)
        pnl_raw = row.get("pnl")
        # A mixed bucket has a known subtotal, but it is not an honest aggregate:
        # presenting it as a complete realized-PnL point would conceal the closed
        # rows whose PnL is unavailable. Keep the whole bucket unknown until the
        # missing rows are repaired through an explicitly approved workflow.
        pnl_unknown = unknown_count > 0 or (
            known_count == 0 and pnl_raw is None and trade_count > 0
        )
        coverage_degraded = unknown_count > 0
        if pnl_unknown:
            pnl = None
            point_cumulative = None
            unknown_buckets += 1
        else:
            pnl = _num(pnl_raw)
            cumulative += pnl
            point_cumulative = cumulative
        points.append({
            "ts": _jsonable(row.get("ts")),
            "bucket": _jsonable(row.get("bucket")),
            "pnl": pnl,
            "cumulative_pnl": point_cumulative,
            "pnl_unknown": pnl_unknown,
            "trade_count": trade_count,
            "known_count": known_count,
            "unknown_count": unknown_count,
            "coverage": {
                "known": known_count,
                "unknown": unknown_count,
                "total": trade_count,
                "degraded": coverage_degraded,
            },
        })

    return {
        "range": range_key,
        "period": period_key,
        "realized_only": True,
        "currency": "USDT",
        "conversion_applied": False,
        "points": points,
        "summary": {
            "total_realized_pnl": cumulative,
            "buckets": len(points),
            "unknown_buckets": unknown_buckets,
            "first_ts": points[0]["ts"] if points else None,
            "last_ts": points[-1]["ts"] if points else None,
        },
    }


@router.get("/reports/trade-journal")
def get_trade_journal(
    strategy: Optional[str] = Query(default=None),
    status: str = Query(default="all"),
    symbol: Optional[str] = Query(default=None),
    limit: int = Query(default=1000, ge=1, le=10000),
    offset: int = Query(default=0, ge=0),
    _=Depends(_require_authed_local),
):
    rows, total = _fetch_trade_journal(
        strategy=strategy, status=status, symbol=symbol, limit=limit, offset=offset
    )
    return {"journal": rows, "total": total, "limit": limit, "offset": offset}


@router.get("/reports/trade-journal.csv")
def download_trade_journal_csv(
    strategy: Optional[str] = Query(default=None),
    status: str = Query(default="all"),
    symbol: Optional[str] = Query(default=None),
    limit: int = Query(default=50000, ge=1, le=50000),
    offset: int = Query(default=0, ge=0),
    _=Depends(_require_authed_local),
):
    rows, _total = _fetch_trade_journal(
        strategy=strategy, status=status, symbol=symbol, limit=limit, offset=offset
    )
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=_JOURNAL_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({col: row.get(col, "") for col in _JOURNAL_COLUMNS})
    suffix = strategy or "all"
    headers = {"Content-Disposition": f'attachment; filename="trade_journal_{suffix}.csv"'}
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)

@router.get("/reports/orders")
def get_orders_report(
    strategy: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=5000),
    _=Depends(_require_authed_local),
):
    """Order report from PG order_events (AL-P2-RPT-001).

    Equivalent to ReportProvider.generate_orders_report() but from PG.
    """
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # DISTINCT ON (client_order_id) requires ORDER BY client_order_id
                # first, which makes a naive LIMIT N return the alphabetically-
                # first N orders rather than the most-recent ones. Wrap in an
                # outer ORDER BY ts_event DESC so the LIMIT clips to recency.
                inner_sql = """
                    SELECT DISTINCT ON (client_order_id)
                        client_order_id, venue_order_id, strategy_id,
                        instrument_id, side, order_type, quantity, price,
                        trigger_price, event_type AS last_event,
                        ts_event, created_at
                    FROM order_events
                """
                params: list = []
                if strategy:
                    inner_sql += " WHERE strategy_id = %s"
                    params.append(strategy)
                inner_sql += " ORDER BY client_order_id, ts_event DESC"
                sql = (
                    f"SELECT * FROM ({inner_sql}) latest "
                    f"ORDER BY ts_event DESC LIMIT %s"
                )
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"orders": [dict(r) for r in rows]}
    except Exception as exc:
        _mgr.log.error(f"[REPORTS] orders query failed: {exc}")
        raise HTTPException(status_code=500, detail="Orders report failed")


@router.get("/reports/order-events")
def get_order_events_report(
    strategy: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=2000),
    event_types: Optional[str] = Query(default=None),
    _=Depends(_require_authed_local),
):
    """Full order event stream from PG order_events (AL-P1-OEVT-001).

    Unlike /reports/orders (DISTINCT ON client_order_id), this returns every
    event row for full lifecycle visibility: INITIALIZED → SUBMITTED → ACCEPTED
    → FILLED (or REJECTED/DENIED). Used by the dashboard Order Events tab.
    ``event_types`` is an optional comma-separated filter, e.g. ``REJECTED,DENIED``.
    """
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = """
                    SELECT event_type, strategy_id, instrument_id,
                           client_order_id, venue_order_id, side, order_type,
                           quantity, last_qty, cum_qty, avg_px, reason,
                           ts_event, created_at
                    FROM order_events
                    WHERE 1=1
                """
                params: list = []
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                if event_types:
                    types_list = [t.strip().upper() for t in event_types.split(",") if t.strip()]
                    if types_list:
                        sql += " AND event_type = ANY(%s)"
                        params.append(types_list)
                sql += " ORDER BY ts_event DESC LIMIT %s"
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"events": [dict(r) for r in rows], "count": len(rows)}
    except Exception as exc:
        _mgr.log.error(f"[REPORTS] order-events query failed: {exc}")
        raise HTTPException(status_code=500, detail="Order events query failed")


@router.get("/reports/open-order-reconciliation")
def get_open_order_reconciliation_report(
    cycle_id: Optional[str] = Query(default=None),
    limit: int = Query(default=500, ge=1, le=5000),
    _=Depends(_require_authed_local),
):
    """Latest broker open-order reconciliation evidence from reconciliation_log."""
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                selected_cycle = cycle_id
                if not selected_cycle:
                    cur.execute(
                        """
                        SELECT cycle_id
                        FROM reconciliation_log
                        WHERE action_type = 'OPEN_ORDER_RECONCILE_SUMMARY'
                        ORDER BY created_at DESC
                        LIMIT 1
                        """
                    )
                    row = cur.fetchone()
                    selected_cycle = row["cycle_id"] if row else None
                if not selected_cycle:
                    return {"cycle_id": None, "summary": None, "orders": []}
                cur.execute(
                    """
                    SELECT strategy_id, cycle_id, symbol, direction, action_type,
                           severity, binance_state, pg_state, nt_state,
                           expected_update, resolved, reason, created_at
                    FROM reconciliation_log
                    WHERE cycle_id = %s
                      AND action_type = ANY(%s)
                    ORDER BY
                      CASE WHEN action_type = 'OPEN_ORDER_RECONCILE_SUMMARY' THEN 0 ELSE 1 END,
                      created_at DESC, id DESC
                    LIMIT %s
                    """,
                    (selected_cycle, list(_OPEN_ORDER_RECONCILE_ACTIONS), limit),
                )
                rows = [dict(r) for r in cur.fetchall()]
        summary = None
        report_health = None
        orders = []
        for row in rows:
            if row.get("created_at") is not None and hasattr(row["created_at"], "isoformat"):
                row["created_at"] = row["created_at"].isoformat()
            if row.get("action_type") == "OPEN_ORDER_RECONCILE_SUMMARY":
                summary = row.get("binance_state")
                nt_state = row.get("nt_state") if isinstance(row.get("nt_state"), dict) else {}
                report_health = nt_state.get("report_health") if isinstance(nt_state, dict) else None
                if report_health and isinstance(summary, dict):
                    summary = {**summary, "report_health": report_health}
            else:
                orders.append(row)
        return {
            "cycle_id": selected_cycle,
            "summary": summary,
            "report_health": report_health,
            "orders": orders,
            "count": len(orders),
        }
    except Exception as exc:
        _mgr.log.error(f"[REPORTS] open-order reconciliation query failed: {exc}")
        raise HTTPException(status_code=500, detail="Open-order reconciliation report failed")


@router.get("/reports/fills")
def get_fills_report(
    strategy: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=5000),
    _=Depends(_require_authed_local),
):
    """Fill report from PG order_events (AL-P2-RPT-001).

    Equivalent to ReportProvider.generate_fills_report() from PG data.
    """
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql = """
                    SELECT client_order_id, venue_order_id, strategy_id,
                           instrument_id, side, last_qty, last_px,
                           cum_qty, avg_px, commission, liquidity_side,
                           reconciliation, ts_event, created_at
                    FROM order_events
                    WHERE event_type = 'FILLED'
                """
                params: list = []
                if strategy:
                    sql += " AND strategy_id = %s"
                    params.append(strategy)
                sql += " ORDER BY ts_event DESC LIMIT %s"
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"fills": [dict(r) for r in rows]}
    except Exception as exc:
        _mgr.log.error(f"[REPORTS] fills query failed: {exc}")
        raise HTTPException(status_code=500, detail="Fills report failed")


def _build_positions_sql(
    strategy: Optional[str], status: Optional[str], limit: int
) -> tuple[str, list]:
    """Build the live_trades positions query (extracted for regression test).

    F-004b: order by ``entry_ts`` (the position-open timestamp). live_trades
    has only entry_ts/exit_ts/created_ts; the prior ordering referenced a
    non-existent column, which raised at query time and made GET
    /reports/positions always return 500. ``NULLS LAST`` keeps any row with a
    null entry_ts (shouldn't occur for open positions) off the top.
    """
    sql = "SELECT * FROM live_trades WHERE 1=1"
    params: list = []
    if strategy:
        sql += " AND strategy_id = %s"
        params.append(strategy)
    if status:
        sql += " AND status = %s"
        params.append(status.lower())
    # id DESC tiebreaker → total, stable ordering for equal entry_ts (matches
    # the fleet convention in nui/sdk/pg_healer.py).
    sql += " ORDER BY entry_ts DESC NULLS LAST, id DESC LIMIT %s"
    params.append(limit)
    return sql, params


def _get_positions_report_impl(
    strategy: Optional[str], status: Optional[str], limit: int
) -> dict:
    """Return live_trades positions for both canonical and compat routes."""
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                sql, params = _build_positions_sql(strategy, status, limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"positions": [dict(r) for r in rows]}
    except Exception as exc:
        _mgr.log.error(f"[REPORTS] positions query failed: {exc}")
        raise HTTPException(status_code=500, detail="Positions report failed")


@router.get("/reports/positions")
def get_positions_report(
    strategy: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=5000),
    _=Depends(_require_authed_local),
):
    """Position report from PG live_trades (AL-P2-RPT-001).

    Equivalent to ReportProvider.generate_positions_report() from PG data.
    """
    return _get_positions_report_impl(strategy, status, limit)


@router.get("/positions")
def get_positions_report_compat(
    strategy: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=5000),
    _=Depends(_require_authed_local),
):
    """Compatibility alias for legacy callers of GET /api/v1/positions.

    The canonical route is /api/v1/reports/positions; this alias delegates to
    the same implementation so UI bundles and operator scripts cannot drift.
    """
    return _get_positions_report_impl(strategy, status, limit)


@router.get("/reports/account")
def get_account_report(_=Depends(_require_authed_local)):
    """Account report — latest balances per strategy (AL-P2-RPT-001)."""
    from nui.manager import manager as _mgr
    with _mgr.get_db() as db:
        rows = db.execute(
            "SELECT strategy_id, key, value, updated_at FROM metadata "
            "WHERE key LIKE 'account_%' ORDER BY updated_at DESC"
        ).fetchall()
    result: dict = {}
    for r in rows:
        sid = r["strategy_id"]
        if sid not in result:
            result[sid] = {}
        result[sid][r["key"]] = r["value"]
    return {"accounts": result}


# ─────────────────────────────────────────────────────────────────────────────
# Reports — Failed entries (REJECTED/DENIED order events for the UI table)
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/reports/failed-entries")
def get_failed_entries(
    limit:  int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    hours: int = Query(24, ge=1, le=168),
    _=Depends(_require_authed_local),
):
    """Recent order rejections/denials for the Portfolio Failed Entries table.

    Sourced from PG ``order_events`` where event_type IN (REJECTED, DENIED).
    Shape aligns with the MOCK.failedEntries format the V3 UI expects.
    """
    global _order_events_has_tags_col
    from nui.manager import manager as _mgr
    since_ns = int((datetime.now(timezone.utc) - timedelta(hours=hours)).timestamp() * 1e9)

    # I-4 H1: select the order tags when the (apply-gated) column exists, else
    # NULL::text[] so the panel keeps serving on the pre-migration schema. The
    # {tags_col} fragment is a fixed literal (not user input), chosen by the probe.
    def _select_sql(tags_col: str) -> str:
        return f"""
            SELECT id, event_type, strategy_id, instrument_id, client_order_id,
                   side, order_type, quantity, avg_px, reason, ts_event, {tags_col}
            FROM order_events
            WHERE event_type IN ('REJECTED','DENIED','CANCEL_REJECTED','MODIFY_REJECTED')
              AND ts_event >= ?
              AND dismissed_at IS NULL
            ORDER BY ts_event DESC
            LIMIT ? OFFSET ?
        """

    try:
        with _mgr.get_db() as db:
            # Item 40: dismissed_at column added by 30_order_events_dismissal.sql.
            # Operator-cleared rows drop out of the panel here, server-side, so
            # the queue stays clean across browser reloads + multiple operators.
            used_tags = _order_events_tags_available(db)
            try:
                rows = db.execute(
                    _select_sql("tags" if used_tags else "NULL::text[] AS tags"),
                    (since_ns, limit, offset),
                ).fetchall()
            except Exception:
                # I-4 H1 self-heal: the tags column vanished under us (e.g. an
                # operator ran 51_order_events_tags.rollback.sql while the manager
                # stayed up), so the cached-positive flag is now stale. Reset it,
                # roll back the aborted txn, and retry once on the pre-migration
                # fallback so the panel keeps serving instead of 500-ing until a
                # manager restart. If we were NOT using the tags column, the error
                # is unrelated — re-raise.
                if not used_tags:
                    raise
                _order_events_has_tags_col = False
                try:
                    db.rollback()
                except Exception:
                    pass
                rows = db.execute(
                    _select_sql("NULL::text[] AS tags"),
                    (since_ns, limit, offset),
                ).fetchall()
            # Item 29: order_events.strategy_id stores the NT actor name
            # (e.g. "Newstrategy4dcaCTL_NTStrategy-000"), but operator action
            # endpoints (RETRY/MODIFY → /orders/resubmit) are keyed by the
            # manager sid (e.g. "ns4dca_ctl_binance_nt"). The bridge actor
            # writes the mapping to metadata.nt_strategy_id on first capture.
            map_rows = db.execute(
                "SELECT strategy_id, value FROM metadata WHERE key=?",
                ("nt_strategy_id",),
            ).fetchall()
            actor_to_sid = {str(r.get("value")): str(r.get("strategy_id")) for r in map_rows}
    except Exception as e:
        raise http_error(500, "failed-entries query failed", e, log=_mgr.log)
    entries = []
    for r in rows:
        nt_actor = r.get("strategy_id")
        manager_sid = actor_to_sid.get(str(nt_actor), nt_actor)
        entries.append({
            "id":         r.get("client_order_id") or f"evt-{int(time.time()*1e6)}",
            # Item 40: row id needed by the dismiss endpoint so the
            # operator can clear individual rows or the whole panel.
            "row_id":     r.get("id"),
            "strat":      manager_sid,
            "sym":        _mgr._normalize_operator_retry_symbol(r.get("instrument_id")),
            "side":   str(r.get("side") or "").lower(),
            "qty":    float(r.get("quantity") or 0),
            "px":     float(r.get("avg_px") or 0),
            "t":      int(r.get("ts_event") or 0) // 1_000_000,
            "err":    r.get("reason") or r.get("event_type") or "REJECTED",
            "hint":   "",
            "leg":    1,
            "event_type": r.get("event_type"),
            "order_type": r.get("order_type"),
            # I-4 / I-4 H1: a denied protective order (hard_floor stop, reduce-only
            # close, force_exit) is a SAFETY order, NOT a failed ENTRY — it must
            # surface as a "position may be unprotected" alert, not a Retry/Modify-
            # able entry. Classified by the canonical "safety" tag with a STOP*
            # fallback (see _classify_is_safety).
            "is_safety": _classify_is_safety(r.get("order_type"), r.get("tags")),
        })
    return {"entries": entries, "count": len(entries)}


@router.post("/reports/failed-entries/dismiss")
def dismiss_failed_entries(
    body: dict,
    _=Depends(_require_authed_local),
    _csrf=Depends(_require_csrf_token_local),
):
    """Item 40: dismiss one or more rows from the Failed Entries panel.

    Operator-clearable, server-side, durable across browser reloads and
    visible to every operator (not localStorage-private). Two payload
    shapes accepted:

      {"row_ids": [123, 456, ...]}        # exact rows
      {"strategy": "ns4...", "symbol": "AXSUSDT.BINANCE"}   # whole group
      {"all": true}                       # bulk-clear every visible
                                          # rejection in the last 24h

    "Dismissal" sets order_events.dismissed_at = now(); the row stays in
    the audit log forever, just stops appearing in the panel. There is
    no undo from the UI; an operator who wants to resurface a row can
    UPDATE order_events SET dismissed_at = NULL directly.
    """
    from nui.manager import manager as _mgr
    row_ids = body.get("row_ids") or []
    strategy = (body.get("strategy") or body.get("strategy_id") or "").strip()
    symbol   = (body.get("symbol") or "").strip()
    clear_all = bool(body.get("all"))

    if not (row_ids or (strategy and symbol) or clear_all):
        raise HTTPException(400, "Provide row_ids, (strategy, symbol), or all=true")

    # Translate manager sid → NT actor name for the WHERE clause (order_events
    # stores the NT runtime StrategyId — same direction as item 51-B).
    sid_to_actor: dict = {}
    with _mgr.get_db() as db:
        if strategy:
            map_rows = db.execute(
                "SELECT strategy_id, value FROM metadata WHERE key=?",
                ("nt_strategy_id",),
            ).fetchall()
            sid_to_actor = {str(r["strategy_id"]): str(r["value"]) for r in map_rows}
            actor = sid_to_actor.get(strategy, strategy)

        if row_ids:
            placeholders = ",".join(["?"] * len(row_ids))
            db.execute(
                f"UPDATE order_events SET dismissed_at = now() "
                f"WHERE id IN ({placeholders}) AND dismissed_at IS NULL",
                list(row_ids),
            )
        elif strategy and symbol:
            db.execute(
                "UPDATE order_events SET dismissed_at = now() "
                "WHERE strategy_id = ? AND instrument_id = ? AND dismissed_at IS NULL "
                "AND event_type IN ('REJECTED','DENIED','CANCEL_REJECTED','MODIFY_REJECTED')",
                (actor, symbol),
            )
        elif clear_all:
            since_ns = int((datetime.now(timezone.utc) - timedelta(hours=24)).timestamp() * 1e9)
            db.execute(
                "UPDATE order_events SET dismissed_at = now() "
                "WHERE event_type IN ('REJECTED','DENIED','CANCEL_REJECTED','MODIFY_REJECTED') "
                "AND ts_event >= ? AND dismissed_at IS NULL",
                (since_ns,),
            )
        db.commit()
    return {"status": "ok"}
