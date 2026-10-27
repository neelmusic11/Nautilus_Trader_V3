"""Diagnostics router — A3.T1.7+ chunk 5 carve (AUD-002, LD-5).

Owns 8 read-only diagnostic endpoints previously colocated in manager.py:

  GET /api/v1/account-state
  GET /api/v1/adapter-config
  GET /api/v1/component-state
  GET /api/v1/component-health
  GET /api/v1/quotes
  GET /api/v1/regime
  GET /api/v1/instrument-status
  GET /api/v1/stats

Per canonical plan §4.4.1 (manager.py ≤ 800 LoC target).

Late-binding pattern: all heavy lookups go through
``from nui.manager import manager as _mgr`` inside handler bodies.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional

import psycopg2.extras

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials

from nui.manager.auth import security, _SESSION_COOKIE

router = APIRouter(prefix="/api/v1", tags=["diagnostics"])

_LEGACY_ACCOUNT_LABEL = "legacy journal estimate — not account authority"
_ACCOUNT_FRESH_AFTER_S = 30.0


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    from nui.manager import manager as _mgr
    return _mgr._require_authed(credentials=credentials, session_token=session_token)


def _iso_string(value) -> Optional[str]:
    """Best-effort ISO8601 stringification for tz-aware datetimes."""
    if value is None:
        return None
    try:
        return value.isoformat()
    except Exception:
        return str(value)


def _market_root(value: str) -> str:
    s = str(value or "").strip().upper()
    if "." in s:
        s = s.split(".", 1)[0]
    if "-" in s:
        s = s.split("-", 1)[0]
    if s.endswith("USDT"):
        s = s[:-4]
    return s


def _quote_px(row: dict) -> float:
    try:
        bid = float(row.get("bid_price") if row.get("bid_price") is not None else row.get("bid"))
        ask = float(row.get("ask_price") if row.get("ask_price") is not None else row.get("ask"))
        if bid > 0 and ask > 0:
            return (bid + ask) / 2.0
    except Exception:
        pass
    try:
        return float(row.get("last_price") or row.get("close") or 0.0)
    except Exception:
        return 0.0


def _row_age_s(ts_value) -> Optional[float]:
    if ts_value is None:
        return None
    try:
        return max(0.0, time.time() - ts_value.timestamp())
    except Exception:
        return None


def _float_or_none(value) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def _decimal_string(value) -> Optional[str]:
    if value is None:
        return None
    try:
        return format(Decimal(value), ".18f")
    except (InvalidOperation, TypeError, ValueError):
        return None


def _utc_iso(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def _build_accounting_account_model(
    row,
    *,
    now: Optional[datetime] = None,
    accounting_mode: str,
) -> dict:
    """Build the Phase-1 Binance-authoritative account read model.

    Authoritative monetary values stay decimal strings at the API boundary.
    The manager and relay keep equivalent builders because the relay image does
    not contain the ``nui`` package; parity is locked by accounting tests.
    """
    data = dict(row or {})
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    fetched_at = data.get("fetched_at")
    age_s = None
    if isinstance(fetched_at, datetime):
        fetched = fetched_at
        if fetched.tzinfo is None:
            fetched = fetched.replace(tzinfo=timezone.utc)
        age_s = max(0.0, (now - fetched.astimezone(timezone.utc)).total_seconds())

    stored_state = str(data.get("freshness_state") or "MISSING").upper()
    pool_mode = str(data.get("pool_account_mode") or "").upper()
    snapshot_mode = str(data.get("snapshot_account_mode") or "").upper()
    pool_kind = str(data.get("pool_kind") or "").upper()
    pool_asset = str(data.get("asset") or "").upper()
    snapshot_asset = str(data.get("snapshot_asset") or "").upper()
    pool_state = str(data.get("eligibility_state") or "").upper()
    epoch_state = str(data.get("epoch_state") or "").upper()
    has_pool = data.get("pool_id") is not None
    has_epoch = data.get("epoch_id") is not None
    has_snapshot = data.get("snapshot_id") is not None
    required_amounts_present = all(
        data.get(field) is not None
        for field in (
            "wallet_balance",
            "total_margin_balance",
            "total_unrealized_profit",
            "available_balance",
        )
    )
    invalid_evidence = (
        pool_state == "INELIGIBLE"
        or pool_kind != "FUTURES"
        or pool_asset != "USDT"
        or pool_mode != "SINGLE_ASSET"
        or (
            has_snapshot
            and (
                stored_state == "INVALID_MODE"
                or snapshot_asset != "USDT"
                or snapshot_mode != "SINGLE_ASSET"
            )
        )
    )
    stale_evidence = pool_state == "STALE" or (
        has_snapshot
        and (
            stored_state == "STALE"
            or (
                stored_state == "FRESH"
                and (age_s is None or age_s > _ACCOUNT_FRESH_AFTER_S)
            )
        )
    )

    if not has_pool:
        status = "missing"
    elif invalid_evidence:
        status = "invalid_mode"
    elif stale_evidence:
        status = "stale"
    elif not has_epoch:
        status = "reconstructing"
    elif not has_snapshot or stored_state == "MISSING" or not required_amounts_present:
        status = "missing"
    elif (
        pool_state == "RECONSTRUCTING"
        or epoch_state in {"PREPARING", "RECONSTRUCTING"}
        or stored_state == "RECONSTRUCTING"
    ):
        status = "reconstructing"
    elif (
        epoch_state == "BLOCKED"
        or stored_state != "FRESH"
        or age_s is None
        or age_s > _ACCOUNT_FRESH_AFTER_S
        or pool_state != "ELIGIBLE"
        or epoch_state != "ACTIVE"
    ):
        status = "stale"
    else:
        status = "fresh"

    return {
        "pool": ({
            "id": str(data.get("pool_id")),
            "key": data.get("pool_key"),
            "kind": data.get("pool_kind"),
            "venue": data.get("venue"),
            "asset": data.get("asset"),
            "eligibility_state": data.get("eligibility_state"),
            "ineligibility_reason": data.get("ineligibility_reason"),
        } if data.get("pool_id") is not None else None),
        "source": "binance_futures_signed_account",
        "epoch": ({
            "id": str(data.get("epoch_id")),
            "state": data.get("epoch_state"),
            "cutoff_at": _utc_iso(data.get("cutoff_at")),
            "is_reconstructed": bool(data.get("is_reconstructed")),
            "reconstruction_method": data.get("reconstruction_method"),
        } if data.get("epoch_id") is not None else None),
        "status": status,
        "freshness": {
            "state": status,
            "age_s": age_s,
            "fresh_after_s": _ACCOUNT_FRESH_AFTER_S,
        },
        "wallet_balance": _decimal_string(data.get("wallet_balance")),
        "margin_balance": _decimal_string(data.get("total_margin_balance")),
        "available_balance": _decimal_string(data.get("available_balance")),
        "realized_pnl": (
            _decimal_string(data.get("realized_pnl")) if status == "fresh" else None
        ),
        "unrealized_pnl": _decimal_string(data.get("total_unrealized_profit")),
        "source_event_time": _utc_iso(data.get("source_event_time")),
        "fetched_at": _utc_iso(fetched_at),
        "reconstruction": {
            "state": data.get("epoch_state") or (
                "RECONSTRUCTING" if status == "reconstructing" else None
            ),
            "is_reconstructed": bool(data.get("is_reconstructed")),
            "method": data.get("reconstruction_method"),
        },
        "accounting_mode": accounting_mode,
        "display_authoritative": accounting_mode == "display" and status == "fresh",
    }


def _read_accounting_account_model(
    cur,
    *,
    now: Optional[datetime] = None,
    accounting_mode: str,
) -> dict:
    """Read the latest Futures pool/epoch/snapshot plus signed epoch income."""
    cur.execute(
        """
        SELECT
            pool.id::text AS pool_id,
            pool.pool_key,
            pool.pool_kind,
            pool.venue,
            pool.asset,
            pool.account_mode AS pool_account_mode,
            pool.eligibility_state,
            pool.ineligibility_reason,
            epoch.id::text AS epoch_id,
            epoch.state AS epoch_state,
            epoch.cutoff_at,
            epoch.is_reconstructed,
            epoch.reconstruction_method,
            snapshot.id AS snapshot_id,
            snapshot.source_endpoint,
            snapshot.source_event_time,
            snapshot.fetched_at,
            snapshot.account_mode AS snapshot_account_mode,
            snapshot.asset AS snapshot_asset,
            snapshot.position_mode,
            snapshot.freshness_state,
            snapshot.wallet_balance,
            snapshot.total_margin_balance,
            snapshot.available_balance,
            snapshot.total_unrealized_profit,
            income.realized_pnl
        FROM public.accounting_pools AS pool
        LEFT JOIN LATERAL (
            SELECT epoch.*
              FROM public.accounting_epochs AS epoch
             WHERE epoch.pool_id = pool.id AND epoch.state <> 'CLOSED'
             ORDER BY epoch.created_at DESC
             LIMIT 1
        ) AS epoch ON TRUE
        LEFT JOIN LATERAL (
            SELECT snapshot.*
              FROM public.venue_account_snapshots AS snapshot
             WHERE snapshot.pool_id = pool.id
               AND snapshot.epoch_id IS NOT DISTINCT FROM epoch.id
             ORDER BY snapshot.fetched_at DESC, snapshot.id DESC
             LIMIT 1
        ) AS snapshot ON TRUE
        LEFT JOIN LATERAL (
            SELECT COALESCE(SUM(event.amount), 0) AS realized_pnl
              FROM public.venue_account_events AS event
             WHERE event.pool_id = pool.id
               AND event.epoch_id = epoch.id
               AND epoch.state = 'ACTIVE'
               AND event.event_time >= epoch.cutoff_at
               AND event.asset = pool.asset
               AND event.event_type IN (%s, %s, %s)
        ) AS income ON TRUE
        WHERE pool.pool_kind = 'FUTURES' AND pool.asset = 'USDT'
        ORDER BY pool.updated_at DESC
        LIMIT 1
        """,
        ("REALIZED_PNL", "FUNDING_FEE", "COMMISSION"),
    )
    return _build_accounting_account_model(
        cur.fetchone(), now=now, accounting_mode=accounting_mode
    )


def _core_account_state_rows() -> list[dict]:
    from nui.manager import manager as _mgr

    if _mgr._pg_conn is None:
        return []
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute("SELECT to_regclass('public.nt_core_account_snapshots') AS core_table")
                probe = cur.fetchone() or {}
                if not probe.get("core_table"):
                    return []
                cur.execute(
                    """
                    SELECT DISTINCT ON (venue, account_id, currency)
                        strategy_id,
                        account_id,
                        venue,
                        account_type,
                        currency,
                        balance_total,
                        balance_free,
                        balance_locked,
                        margin_init,
                        margin_maint,
                        equity,
                        source,
                        ts_event,
                        created_at
                    FROM nt_core_account_snapshots
                    ORDER BY venue, account_id, currency, created_at DESC
                    """
                )
                return [dict(row) for row in cur.fetchall()]
    except Exception as exc:
        _mgr.log.warning(f"[ACCOUNT_STATE] core account snapshot query failed: {exc}")
        return []


def _core_account_row_has_balance_evidence(row: dict) -> bool:
    for key in ("balance_total", "balance_free", "balance_locked", "margin_init", "margin_maint", "equity"):
        value = _float_or_none(row.get(key))
        if value is not None and abs(value) > 0:
            return True
    return False


def _binance_24h_ticker(root: str, timeout_s: float) -> Optional[dict]:
    symbol = f"{root}USDT"
    url = "https://api.binance.com/api/v3/ticker/24hr?" + urllib.parse.urlencode({"symbol": symbol})
    try:
        with urllib.request.urlopen(url, timeout=max(0.5, timeout_s)) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None

    try:
        px = float(payload.get("lastPrice") or 0.0)
    except Exception:
        px = 0.0
    if px <= 0:
        return None
    try:
        d_pct = float(payload.get("priceChangePercent") or 0.0)
    except Exception:
        d_pct = 0.0
    close_time = payload.get("closeTime")
    as_of_ms = int(close_time) if isinstance(close_time, int) or str(close_time or "").isdigit() else int(time.time() * 1000)
    age_s = max(0.0, (time.time() * 1000 - as_of_ms) / 1000.0)
    return {
        "sym": root,
        "px": px,
        "dPct": d_pct,
        "source": "binance_rest",
        "asOf": as_of_ms,
        "ageS": age_s,
        "stale": age_s > 120,
    }


def _legacy_account_state() -> dict:
    """Return the pre-accounting diagnostic projection for compatibility."""
    from nui.manager import manager as _mgr
    core_rows = [
        row for row in _core_account_state_rows()
        if _core_account_row_has_balance_evidence(row)
    ]
    if core_rows:
        result: dict = {}
        for row in core_rows:
            key = f"{row.get('venue') or 'venue'}:{row.get('account_id')}:{row.get('currency') or 'USDT'}"
            result[key] = {
                "strategy_id": row.get("strategy_id"),
                "account_id": row.get("account_id"),
                "venue": row.get("venue"),
                "account_type": row.get("account_type"),
                "currency": row.get("currency"),
                "balance_total": _float_or_none(row.get("balance_total")),
                "balance_free": _float_or_none(row.get("balance_free")),
                "balance_locked": _float_or_none(row.get("balance_locked")),
                "margin_init": _float_or_none(row.get("margin_init")),
                "margin_maint": _float_or_none(row.get("margin_maint")),
                "equity": _float_or_none(row.get("equity")),
                "_updated_at": row.get("created_at").timestamp() if hasattr(row.get("created_at"), "timestamp") else row.get("created_at"),
                "source": "nt_core_account_state",
            }
        return {"strategies": result, "source": "nt_core_account_state"}

    with _mgr.get_db() as db:
        rows = db.execute(
            "SELECT strategy_id, key, value, updated_at FROM metadata "
            "WHERE key LIKE 'account_%'"
        ).fetchall()
    result: dict = {}
    for r in rows:
        sid = r["strategy_id"]
        if sid not in result:
            result[sid] = {}
        key = r["key"].replace("account_", "", 1)
        try:
            result[sid][key] = json.loads(r["value"])
        except (json.JSONDecodeError, TypeError):
            result[sid][key] = r["value"]
        # T-P2-05: metadata.updated_at is timestamptz post-005 → datetime; launder to
        # float epoch to preserve the pre-migration numeric JSON contract.
        _ua = r["updated_at"]
        result[sid]["_updated_at"] = _ua.timestamp() if hasattr(_ua, "timestamp") else _ua
        result[sid]["source"] = "metadata_fallback"
    return {"strategies": result, "source": "metadata_fallback"}


@router.get("/account-state")
def get_account_state(_=Depends(_require_authed_local)):
    """Return Binance account truth plus explicitly demoted legacy diagnostics.

    Compatibility remains delegated to ``_legacy_account_state``: it calls
    ``_core_account_state_rows`` and ``_core_account_row_has_balance_evidence(row)``
    before the metadata query ``WHERE key LIKE 'account_%'``. Its labelled
    sources remain ``"source": "nt_core_account_state"`` and
    ``"source": "metadata_fallback"`` inside the diagnostic section.
    """
    from nui.manager import manager as _mgr
    from nui.sdk.settings import get_settings

    mode = get_settings().accounting_mode
    if _mgr._pg_accounting_conn is None:
        accounting = _build_accounting_account_model(
            None, accounting_mode=mode
        )
    else:
        try:
            with _mgr._pg_accounting_conn.connection() as pg_conn:
                with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    accounting = _read_accounting_account_model(
                        cur, accounting_mode=mode
                    )
        except Exception as exc:
            _mgr.log.warning(f"[ACCOUNT_STATE] accounting read failed: {exc}")
            accounting = _build_accounting_account_model(
                None, accounting_mode=mode
            )

    try:
        legacy = _legacy_account_state()
    except Exception as exc:
        _mgr.log.warning(f"[ACCOUNT_STATE] legacy diagnostic read failed: {exc}")
        legacy = {"strategies": {}, "source": "legacy_diagnostic_unavailable"}
    legacy_diagnostics = {
        "label": _LEGACY_ACCOUNT_LABEL,
        "authority": "diagnostic_only",
        "source": legacy.get("source"),
        "strategies": legacy.get("strategies", {}),
    }
    # Keep ``strategies`` at top level for existing diagnostic consumers while
    # adding the canonical authoritative fields to the existing endpoint.
    return {
        **accounting,
        "strategies": legacy_diagnostics["strategies"],
        "legacy_diagnostics": legacy_diagnostics,
    }


@router.get("/adapter-config")
def get_adapter_config(
    strategy: Optional[str] = Query(default=None),
    _=Depends(_require_authed_local),
):
    """Return adapter configuration published by strategies (AL-P3-ADPT-001).

    Reads adapter_* stat rows from portfolio_stats and decodes numeric codes
    to human-readable account_type / oms_type strings.
    """
    from nui.manager import manager as _mgr
    try:
        sql = (
            "SELECT DISTINCT ON (strategy_id, stat_name) "
            "strategy_id, stat_name, stat_value, created_at "
            "FROM portfolio_stats WHERE stat_name LIKE 'adapter_%'"
        )
        params: tuple = ()
        if strategy:
            sql += " AND strategy_id = ?"
            params = (strategy,)
        sql += " ORDER BY strategy_id, stat_name, created_at DESC"
        with _mgr.get_db() as db:
            rows = db.execute(sql, params).fetchall()
        raw_by_sid: dict = {}
        for r in rows:
            sid = r["strategy_id"]
            if sid not in raw_by_sid:
                raw_by_sid[sid] = {}
            val = r["stat_value"]
            fval = float(val) if val is not None else 0.0
            raw_by_sid[sid][r["stat_name"]] = 0.0 if fval != fval else fval
        result = {
            sid: {
                "account_type": _mgr._ADPT_ACCT_CODES.get(raw.get("adapter_account_type_code"), "unknown"),
                "oms_type":     _mgr._ADPT_OMS_CODES.get(raw.get("adapter_oms_type_code"), "unknown"),
                "rate_per_sec": raw.get("adapter_rate_per_sec", 0.0),
            }
            for sid, raw in raw_by_sid.items()
        }
        return {"strategies": result}
    except Exception as exc:
        _mgr.log.error(f"[ADPT] adapter-config query failed: {exc}")
        raise HTTPException(status_code=500, detail="Adapter config query failed")


@router.get("/component-state")
def get_component_state(
    component_id: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    _=Depends(_require_authed_local),
):
    """Return component state transitions from PG (AL-P2-ARCH-002)."""
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # Plan 14 S3: component_state_log → events(category='component_state').
                # Reconstruct the original column shape from type + payload (14b §8).
                sql = (
                    "SELECT id, "
                    "payload->>'trader_id'       AS trader_id, "
                    "payload->>'component_id'    AS component_id, "
                    "payload->>'component_type'  AS component_type, "
                    "type                         AS state, "
                    "(payload->>'ts_event')::bigint AS ts_event, "
                    "(payload->>'ts_init')::bigint  AS ts_init, "
                    "created_at "
                    "FROM events WHERE category = 'component_state'"
                )
                params: list = []
                if component_id:
                    sql += " AND payload->>'component_id' = %s"
                    params.append(component_id)
                if state:
                    sql += " AND type = %s"
                    params.append(state.upper())
                sql += " ORDER BY created_at DESC LIMIT %s"
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"transitions": [dict(r) for r in rows]}
    except Exception as exc:
        _mgr.log.error(f"[COMPONENT] state query failed: {exc}")
        raise HTTPException(status_code=500, detail="Component state query failed")


@router.get("/component-health")
def get_component_health(_=Depends(_require_authed_local)):
    """Return latest state per component (AL-P2-ARCH-002)."""
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # Plan 14 S3: component_state_log → events(category='component_state').
                # The B2 partial index ((payload->>'component_id'), created_at DESC)
                # WHERE category='component_state' serves this DISTINCT ON.
                cur.execute("""
                    SELECT DISTINCT ON (payload->>'component_id')
                        payload->>'component_id'   AS component_id,
                        payload->>'component_type' AS component_type,
                        type                        AS state,
                        payload->>'trader_id'      AS trader_id,
                        (payload->>'ts_event')::bigint AS ts_event,
                        created_at
                    FROM events
                    WHERE category = 'component_state'
                    ORDER BY payload->>'component_id', created_at DESC
                """)
                rows = cur.fetchall()

        _severity_map = {
            "PRE_INITIALIZED": "grey", "READY": "blue", "STARTING": "blue",
            "RUNNING": "green", "STOPPING": "blue", "STOPPED": "grey",
            "RESUMING": "blue", "RESETTING": "blue", "DISPOSING": "grey",
            "DISPOSED": "grey", "DEGRADING": "yellow", "DEGRADED": "yellow",
            "FAULTING": "red", "FAULTED": "red",
            "STALE": "yellow", "UNKNOWN": "red",
        }
        result = []
        for r in rows:
            d = dict(r)
            if d.get("component_id") == "accounting-coordinator":
                age_s = _row_age_s(d.get("created_at"))
                d["age_s"] = age_s
                if age_s is None or age_s > 30.0:
                    d["state"] = "STALE"
            d["severity"] = _severity_map.get(d["state"], "grey")
            result.append(d)
        from nui.sdk.settings import get_settings
        if get_settings().accounting_mode != "off" and not any(
            row.get("component_id") == "accounting-coordinator" for row in result
        ):
            result.append({
                "component_id": "accounting-coordinator",
                "component_type": "ACCOUNTING_COORDINATOR",
                "state": "UNKNOWN",
                "trader_id": "nt-v3",
                "ts_event": None,
                "created_at": None,
                "age_s": None,
                "severity": "red",
            })
        return {"components": result}
    except Exception as exc:
        _mgr.log.error(f"[COMPONENT] health query failed: {exc}")
        raise HTTPException(status_code=500, detail="Component health query failed")


@router.get("/quotes")
def get_quotes(
    instrument_id: Optional[str] = Query(default=None),
    _=Depends(_require_authed_local),
):
    """Return latest quote snapshots (AL-P2-DATA-001/007)."""
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                if instrument_id:
                    cur.execute(
                        "SELECT * FROM quote_snapshots WHERE instrument_id = %s",
                        (instrument_id,),
                    )
                else:
                    cur.execute("SELECT * FROM quote_snapshots ORDER BY updated_at DESC")
                rows = cur.fetchall()
        return {"quotes": [dict(r) for r in rows]}
    except Exception as exc:
        _mgr.log.error(f"[QUOTES] query failed: {exc}")
        raise HTTPException(status_code=500, detail="Quotes query failed")


@router.get("/market-ticker")
def get_market_ticker(
    symbols: str = Query(default="BTC,ETH,SOL"),
    _=Depends(_require_authed_local),
):
    """Return the operator billboard ticker with explicit freshness metadata.

    The generic /quotes endpoint is strategy-quote driven and can legitimately
    omit BTC/ETH/SOL when no active strategy is receiving those exact quote
    instruments. The top NUI ticker needs a deterministic market-data source,
    so it prefers Binance public 24h ticker data and falls back to the freshest
    local quote/candle row with a visible source + age.
    """
    from nui.manager import manager as _mgr

    roots = []
    for raw in symbols.split(","):
        root = _market_root(raw)
        if root and root not in roots:
            roots.append(root)
    roots = roots[:12] or ["BTC", "ETH", "SOL"]

    timeout_s = float(os.environ.get("NAUTILUS_UI_MARKET_TICKER_TIMEOUT_S") or "2.5")
    rows_by_root: dict[str, dict] = {}
    for root in roots:
        live = _binance_24h_ticker(root, timeout_s)
        if live:
            rows_by_root[root] = live

    missing = [root for root in roots if root not in rows_by_root]
    pg = _mgr._pg_marketdata_conn or _mgr._pg_conn
    if missing and pg is not None:
        try:
            with pg.connection() as pg_conn:
                with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    for root in missing:
                        local_candidates: list[dict] = []
                        quote_ids = [
                            f"{root}USDT.BINANCE",
                            f"{root}USDT-PERP.BINANCE",
                        ]
                        cur.execute(
                            "SELECT instrument_id, bid_price, ask_price, updated_at "
                            "FROM quote_snapshots WHERE instrument_id = ANY(%s) "
                            "ORDER BY updated_at DESC LIMIT 1",
                            (quote_ids,),
                        )
                        q = cur.fetchone()
                        if q:
                            q = dict(q)
                            age_s = _row_age_s(q.get("updated_at"))
                            local_candidates.append({
                                "sym": root,
                                "px": _quote_px(q),
                                "dPct": 0.0,
                                "source": "quote_snapshots",
                                "asOf": int(q["updated_at"].timestamp() * 1000) if q.get("updated_at") else 0,
                                "ageS": age_s,
                                "stale": age_s is None or age_s > 120,
                            })

                        candle_symbols = [root, f"{root}USDT"]
                        cur.execute(
                            "SELECT symbol, close, ts FROM candles_5m "
                            "WHERE symbol = ANY(%s) AND venue = 'BINANCE' "
                            "ORDER BY ts DESC LIMIT 1",
                            (candle_symbols,),
                        )
                        c = cur.fetchone()
                        if c:
                            c = dict(c)
                            d_pct = 0.0
                            cur.execute(
                                "SELECT close FROM candles_5m "
                                "WHERE symbol = %s AND venue = 'BINANCE' "
                                "AND ts <= %s::timestamptz - interval '24 hours' "
                                "ORDER BY ts DESC LIMIT 1",
                                (c["symbol"], c["ts"]),
                            )
                            prev = cur.fetchone()
                            try:
                                prev_close = float(prev["close"]) if prev and prev.get("close") is not None else 0.0
                                cur_close = float(c["close"])
                                if prev_close > 0:
                                    d_pct = ((cur_close - prev_close) / prev_close) * 100.0
                            except Exception:
                                d_pct = 0.0
                            age_s = _row_age_s(c.get("ts"))
                            local_candidates.append({
                                "sym": root,
                                "px": float(c["close"] or 0.0),
                                "dPct": d_pct,
                                "source": "candles_5m",
                                "asOf": int(c["ts"].timestamp() * 1000) if c.get("ts") else 0,
                                "ageS": age_s,
                                "stale": age_s is None or age_s > 900,
                            })

                        local_candidates = [r for r in local_candidates if float(r.get("px") or 0.0) > 0]
                        if local_candidates:
                            rows_by_root[root] = sorted(local_candidates, key=lambda r: r.get("asOf") or 0, reverse=True)[0]
        except Exception as exc:
            _mgr.log.warning(f"[MARKET_TICKER] local fallback query failed: {exc}")

    tickers = []
    for root in roots:
        tickers.append(rows_by_root.get(root) or {
            "sym": root,
            "px": 0.0,
            "dPct": 0.0,
            "source": "missing",
            "asOf": 0,
            "ageS": None,
            "stale": True,
        })
    return {"tickers": tickers}


@router.get("/regime")
def get_btc_regime(_=Depends(_require_authed_local)):
    """
    BTC regime snapshot for the Portfolio BTC regime panel (NUI V2).

    Source of truth: PG market data tables (candles / candles_5m).
    Intentionally defensive — if required tables/data are missing it
    returns an "unknown" regime rather than raising, so the UI can keep
    rendering other live data.
    """
    from nui.manager import manager as _mgr
    pg = _mgr._pg_marketdata_conn or _mgr._pg_conn
    if pg is None:
        return {
            "state": "—",
            "stateLabel": "PG not configured",
            "btcPrice": 0.0,
            "btcSma200": 0.0,
            "atrRank": 0.0,
            "volThreshold": 0.0,
            "longMult": 0.0,
            "shortMult": 0.0,
            "asOf": int(time.time() * 1000),
            "history": [],
        }

    btc_symbol = (os.environ.get("NAUTILUS_UI_BTC_SYMBOL") or "BTCUSDT").strip().upper()
    btc_symbol_candidates = [btc_symbol]
    if btc_symbol.endswith("USDT") and len(btc_symbol) > 4:
        btc_symbol_candidates.append(btc_symbol[:-4])
    elif btc_symbol == "BTC":
        btc_symbol_candidates.append("BTCUSDT")
    btc_symbol_candidates = list(dict.fromkeys(btc_symbol_candidates))
    venue = (os.environ.get("NAUTILUS_UI_BTC_VENUE") or "BINANCE").strip().upper()

    btc_price = 0.0
    sma200 = 0.0
    as_of_ms = int(time.time() * 1000)

    try:
        with pg.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                for symbol in btc_symbol_candidates:
                    cur.execute(
                        "SELECT ts, close FROM candles_5m WHERE symbol=%s AND venue=%s ORDER BY ts DESC LIMIT 1",
                        (symbol, venue),
                    )
                    row = cur.fetchone()
                    if row and row[1] is not None:
                        btc_price = float(row[1])
                        if row[0] is not None:
                            as_of_ms = int(row[0].timestamp() * 1000)
                        break

                if btc_price <= 0:
                    for symbol in btc_symbol_candidates:
                        cur.execute(
                            "SELECT ts, close FROM candles WHERE symbol=%s AND venue=%s AND timeframe='1d' ORDER BY ts DESC LIMIT 1",
                            (symbol, venue),
                        )
                        row = cur.fetchone()
                        if row and row[1] is not None:
                            btc_price = float(row[1])
                            if row[0] is not None:
                                as_of_ms = int(row[0].timestamp() * 1000)
                            break

                for symbol in btc_symbol_candidates:
                    cur.execute(
                        "SELECT close FROM candles WHERE symbol=%s AND venue=%s AND timeframe='1d' ORDER BY ts DESC LIMIT 200",
                        (symbol, venue),
                    )
                    closes = [float(r[0]) for r in cur.fetchall() if r and r[0] is not None]
                    if len(closes) >= 200:
                        sma200 = sum(closes[:200]) / 200.0
                        break
    except Exception as exc:
        _mgr.log.warning(f"[REGIME] BTC regime query failed (symbols={btc_symbol_candidates}, venue={venue}): {exc}")

    state_labels = {
        "A": "State A (Bull + Stable)",
        "B": "State B (Bull + Vol)",
        "C": "State C (Bear + Stable)",
        "D": "State D (Bear + Vol)",
    }
    state = "—"
    label = "Loading…"
    long_mult = 0.0
    short_mult = 0.0
    history: list = []
    try:
        with _mgr.get_db() as db:
            latest = db.execute(
                "SELECT type AS state, (payload->>'long_mult')::float AS long_mult, "
                "(payload->>'short_mult')::float AS short_mult, ts "
                "FROM events WHERE category = 'regime' "  # Plan 14 S3: was regime_log
                "ORDER BY ts DESC LIMIT 1"
            ).fetchone()
            if latest:
                state = str(latest["state"] or "—")
                long_mult = float(latest["long_mult"] or 0.0)
                short_mult = float(latest["short_mult"] or 0.0)
                label = state_labels.get(state, f"State {state}")
            cycle_rows = db.execute(
                "SELECT type AS state, (payload->>'long_mult')::float AS long_mult, "
                "(payload->>'short_mult')::float AS short_mult, ts "
                "FROM events WHERE category = 'regime' "  # Plan 14 S3: was regime_log
                "ORDER BY ts DESC LIMIT 12"
            ).fetchall()
            history = [
                {
                    "state": str(r["state"] or "—"),
                    "long":  float(r["long_mult"] or 0.0),
                    "short": float(r["short_mult"] or 0.0),
                    "t":     _iso_string(r["ts"]) if r.get("ts") is not None else None,
                }
                for r in reversed(cycle_rows)
            ]
    except Exception as exc:
        _mgr.log.warning(f"[REGIME] regime_log read failed: {exc}")

    if state == "—" and btc_price > 0 and sma200 > 0:
        if btc_price >= sma200:
            state = "A"
            label = state_labels["A"]
        else:
            state = "D"
            label = state_labels["D"]

    atr_rank = 0.0
    vol_threshold = 0.6
    try:
        with pg.connection() as pg_conn:
            with pg_conn.cursor() as cur:
                for symbol in btc_symbol_candidates:
                    cur.execute(
                        "SELECT high, low, close FROM candles WHERE symbol=%s AND venue=%s "
                        "AND timeframe='1d' ORDER BY ts DESC LIMIT 115",
                        (symbol, venue),
                    )
                    rows = cur.fetchall()
                    if len(rows) < 30:
                        continue
                    closes = [float(r[2]) for r in rows if r and r[2] is not None]
                    highs = [float(r[0]) for r in rows if r and r[0] is not None]
                    lows = [float(r[1]) for r in rows if r and r[1] is not None]
                    if len(closes) < 30 or len(highs) != len(closes) or len(lows) != len(closes):
                        continue
                    trs = []
                    for i in range(len(closes) - 1):
                        h, l, prev_c = highs[i], lows[i], closes[i + 1]
                        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
                    if len(trs) < 14:
                        continue
                    atr_series = []
                    atr = sum(trs[:14]) / 14.0
                    atr_series.append(atr)
                    for tr in trs[14:114]:
                        atr = (atr * 13 + tr) / 14.0
                        atr_series.append(atr)
                    if not atr_series:
                        continue
                    current_atr = atr_series[0]
                    sorted_window = sorted(atr_series)
                    pos = sum(1 for v in sorted_window if v < current_atr)
                    atr_rank = pos / float(len(sorted_window))
                    break
    except Exception as exc:
        _mgr.log.warning(f"[REGIME] ATR rank computation failed: {exc}")

    return {
        "state": state,
        "stateLabel": label,
        "btcPrice": btc_price,
        "btcSma200": sma200,
        "atrRank": atr_rank,
        "volThreshold": vol_threshold,
        "longMult": long_mult,
        "shortMult": short_mult,
        "asOf": as_of_ms,
        "history": history,
    }


@router.get("/instrument-status")
def get_instrument_status(
    instrument_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    _=Depends(_require_authed_local),
):
    """Return instrument status events (AL-P2-DATA-004)."""
    from nui.manager import manager as _mgr
    if _mgr._pg_conn is None:
        raise HTTPException(status_code=503, detail="PostgreSQL not configured")
    try:
        with _mgr._pg_conn.connection() as pg_conn:
            with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # Plan 14 S3: instrument_status_log → events(category='instrument_status').
                sql = (
                    "SELECT id, instrument_id, type AS action, "
                    "payload->>'reason'         AS reason, "
                    "payload->>'trading_event'  AS trading_event, "
                    "(payload->>'is_trading')::boolean AS is_trading, "
                    "(payload->>'is_quoting')::boolean AS is_quoting, "
                    "(payload->>'ts_event')::bigint    AS ts_event, "
                    "created_at "
                    "FROM events WHERE category = 'instrument_status'"
                )
                params: list = []
                if instrument_id:
                    sql += " AND instrument_id = %s"
                    params.append(instrument_id)
                sql += " ORDER BY created_at DESC LIMIT %s"
                params.append(limit)
                cur.execute(sql, params)
                rows = cur.fetchall()
        return {"events": [dict(r) for r in rows]}
    except Exception as exc:
        _mgr.log.error(f"[INSTRUMENT] status query failed: {exc}")
        raise HTTPException(status_code=500, detail="Instrument status query failed")


@router.get("/stats")
def get_portfolio_stats(
    strategy: Optional[str] = Query(default=None),
    _=Depends(_require_authed_local),
):
    """Return latest portfolio statistics per strategy (AL-P2-STAT-001/002)."""
    from nui.manager import manager as _mgr
    try:
        sql = (
            "SELECT DISTINCT ON (strategy_id, stat_name, currency) "
            "strategy_id, stat_name, stat_value, currency, ts_calculated, created_at "
            "FROM portfolio_stats"
        )
        params: tuple = ()
        if strategy:
            sql += " WHERE strategy_id = ?"
            params = (strategy,)
        sql += " ORDER BY strategy_id, stat_name, currency, created_at DESC"
        with _mgr.get_db() as db:
            rows = db.execute(sql, params).fetchall()

        result: dict = {}
        for r in rows:
            sid = r["strategy_id"]
            if sid not in result:
                result[sid] = {"returns_stats": {}, "pnl_stats": {}}
            val = r["stat_value"]
            fval = float(val) if val is not None else None
            stat = {"value": None if (fval is not None and fval != fval) else fval, "calculated_at": str(r["created_at"])}
            if r["currency"]:
                key = f"{r['stat_name']}_{r['currency']}"
                result[sid]["pnl_stats"][key] = stat
            else:
                result[sid]["returns_stats"][r["stat_name"]] = stat

        return {"strategies": result}
    except Exception as exc:
        _mgr.log.error(f"[STATS] query failed: {exc}")
        raise HTTPException(status_code=500, detail="Portfolio stats query failed")
