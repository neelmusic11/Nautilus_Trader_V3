"""
queries.py — Synchronous data-access helpers for the telegram-relay bot.

V3 native: PostgreSQL only — every database query targets V3's `nt_trading`
schema directly via psycopg2. There is no SQLite anywhere; the V2 per-strategy
SQLite trade files and the V2 NUI SQLite database have been replaced by
unified PG tables (`live_trades`, `strategies`, `equity_snapshots`, `metadata`,
`pair_locks`, `candles`, `funding_rates`).

All functions are blocking and must be called via asyncio run_in_executor.
They never raise — errors are logged and empty/None values returned.

Data sources:
  Docker API   — container status, CPU, memory, logs, image info
                 (via DOCKER_HOST=tcp://docker-socket-proxy:2375 in V3)
  PostgreSQL   — every state read; DSN from POSTGRES_DSN_FILE (default)
                 or POSTGRES_DSN env, with PG_NUI_DSN_FILE / PG_MARKETDATA_DSN_FILE
                 honored for backwards compatibility with operator configs.
"""
# A3.T3: import-tolerance-allowlist:ops-container-fallback — local-import shim

from __future__ import annotations

import ast
import datetime
import http.client
import ipaddress
import json
import logging
import math
import os
import re
import socket
import time
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator

import psycopg2
import psycopg2.extras

from nui.sdk.risk_calendar import risk_day_for_instant  # noqa: F401 - Phase 5 cutover

log = logging.getLogger(__name__)

# ── Paths / config ───────────────────────────────────────────────────────────

DOCKER_SOCK = "/var/run/docker.sock"
DOCKER_HOST = os.environ.get("DOCKER_HOST", "")  # tcp://docker-socket-proxy:2375
# CONFIG_DIR removed 2026-05-22 (AUD-009 / W1.T3) — telegram-relay no longer
# reparses strategy YAMLs; /strategy_config reads from PG `metadata` only.

# Trade queries delegate to pg_live_trades (V3 native PG implementation).
try:
    from . import pg_live_trades  # type: ignore
except ImportError:
    try:
        import pg_live_trades  # type: ignore
    except ImportError:
        pg_live_trades = None  # type: ignore


def _trades_available() -> bool:
    return pg_live_trades is not None and pg_live_trades.available()


_SAFE_STRATEGY_ID_RE  = re.compile(r"^[A-Za-z0-9_-]+$")
_SAFE_CONTAINER_ID_RE = re.compile(r"^[a-f0-9]{12,64}$")


def _normalize_strategy_id(strategy_id: str) -> str:
    sid = str(strategy_id or "").strip()
    if not sid or "\x00" in sid or not _SAFE_STRATEGY_ID_RE.fullmatch(sid):
        return ""
    return sid


def _normalize_container_id(cid: str) -> str:
    value = str(cid or "").strip().lower()
    if not value or "\x00" in value or not _SAFE_CONTAINER_ID_RE.fullmatch(value):
        return ""
    return value


# ── PG connection helper ─────────────────────────────────────────────────────

def _resolve_pg_dsn() -> str:
    """Read PG DSN via canonical resolver (AUD-025). Returns '' if not configured;
    the _pg ctx mgr raises RuntimeError on empty so behavior is preserved."""
    from dsn import resolve_dsn_or_none
    return resolve_dsn_or_none("trading_ops") or ""


def _resolve_pg_marketdata_dsn() -> str:
    """Marketdata DSN via canonical resolver (AUD-025). Under V3 single-DB
    topology this resolves to the same DSN as trading_ops; the kind parameter
    is forward-compatible for a future marketdata-DB split."""
    from dsn import resolve_dsn_or_none
    return resolve_dsn_or_none("marketdata") or _resolve_pg_dsn()


@contextmanager
def _pg(connect_timeout: int = 5, statement_timeout_ms: int = 10_000) -> Iterator[psycopg2.extensions.connection]:
    """Short-lived PG connection with a server-side statement timeout.
    Auto-commits on clean exit, rolls back on exception, always closes."""
    dsn = _resolve_pg_dsn()
    if not dsn:
        raise RuntimeError("POSTGRES_DSN not configured")
    conn = psycopg2.connect(
        dsn,
        connect_timeout=connect_timeout,
        options=f"-c statement_timeout={int(statement_timeout_ms)}",
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _dict_cursor(conn: psycopg2.extensions.connection):
    return conn.cursor(cursor_factory=psycopg2.extras.DictCursor)


@contextmanager
def trusted_pg_transaction(
    connect_timeout: int = 5,
    statement_timeout_ms: int = 10_000,
) -> Iterator[psycopg2.extensions.connection]:
    """Public transaction boundary for cross-module trusted ops workflows."""
    with _pg(connect_timeout, statement_timeout_ms) as conn:
        yield conn


_ACCOUNT_FRESH_AFTER_S = 30.0


def _decimal_string(value) -> str | None:
    if value is None:
        return None
    try:
        return format(Decimal(value), ".18f")
    except (InvalidOperation, TypeError, ValueError):
        return None


def _utc_iso(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=datetime.timezone.utc)
        return value.astimezone(datetime.timezone.utc).isoformat()
    return str(value)


def _build_accounting_account_model(
    row,
    *,
    now: datetime.datetime | None = None,
    accounting_mode: str,
) -> dict:
    """Relay-local mirror of the manager model; image topology forbids import."""
    data = dict(row or {})
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)
    fetched_at = data.get("fetched_at")
    age_s = None
    if isinstance(fetched_at, datetime.datetime):
        fetched = fetched_at
        if fetched.tzinfo is None:
            fetched = fetched.replace(tzinfo=datetime.timezone.utc)
        age_s = max(
            0.0,
            (now - fetched.astimezone(datetime.timezone.utc)).total_seconds(),
        )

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
    now: datetime.datetime | None = None,
    accounting_mode: str,
) -> dict:
    cur.execute(
        """
        SELECT
            pool.id::text AS pool_id, pool.pool_key, pool.pool_kind,
            pool.venue, pool.asset, pool.account_mode AS pool_account_mode,
            pool.eligibility_state, pool.ineligibility_reason,
            epoch.id::text AS epoch_id, epoch.state AS epoch_state,
            epoch.cutoff_at, epoch.is_reconstructed,
            epoch.reconstruction_method,
            snapshot.id AS snapshot_id, snapshot.source_endpoint,
            snapshot.source_event_time, snapshot.fetched_at,
            snapshot.account_mode AS snapshot_account_mode,
            snapshot.asset AS snapshot_asset,
            snapshot.position_mode, snapshot.freshness_state,
            snapshot.wallet_balance, snapshot.total_margin_balance,
            snapshot.available_balance, snapshot.total_unrealized_profit,
            income.realized_pnl
        FROM public.accounting_pools AS pool
        LEFT JOIN LATERAL (
            SELECT epoch.* FROM public.accounting_epochs AS epoch
             WHERE epoch.pool_id = pool.id AND epoch.state <> 'CLOSED'
             ORDER BY epoch.created_at DESC LIMIT 1
        ) AS epoch ON TRUE
        LEFT JOIN LATERAL (
            SELECT snapshot.* FROM public.venue_account_snapshots AS snapshot
             WHERE snapshot.pool_id = pool.id
               AND snapshot.epoch_id IS NOT DISTINCT FROM epoch.id
             ORDER BY snapshot.fetched_at DESC, snapshot.id DESC LIMIT 1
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
        ORDER BY pool.updated_at DESC LIMIT 1
        """,
        ("REALIZED_PNL", "FUNDING_FEE", "COMMISSION"),
    )
    return _build_accounting_account_model(
        cur.fetchone(), now=now, accounting_mode=accounting_mode
    )


def get_accounting_account_summary(**_legacy) -> dict:
    """Return the same Binance account read model used by the manager UI."""
    mode = str(os.environ.get("ACCOUNTING_MODE", "off")).strip().lower()
    if mode not in {"off", "observe", "display"}:
        mode = "off"
    try:
        with _pg() as conn:
            with _dict_cursor(conn) as cur:
                return _read_accounting_account_model(cur, accounting_mode=mode)
    except Exception as exc:
        log.warning("[queries] accounting account summary read failed: %s", exc)
        return _build_accounting_account_model(None, accounting_mode=mode)


# ── Strategy name resolution (cached) ────────────────────────────────────────

class StrategyNameResolver:
    """Cached lookup: strategy_id → display_name + mode, refreshed every TTL seconds."""

    def __init__(self, ttl: float = 300.0):
        self._cache: dict[str, str] = {}      # id → display_name
        self._mode_cache: dict[str, str] = {} # id → mode
        self._last_refresh: float = 0.0
        self._ttl = ttl

    def _maybe_refresh(self) -> None:
        if time.time() - self._last_refresh < self._ttl:
            return
        self._cache.clear()
        self._mode_cache.clear()
        try:
            with _pg() as conn:
                with _dict_cursor(conn) as cur:
                    cur.execute("SELECT id, display_name, mode FROM strategies")
                    for r in cur.fetchall():
                        sid = r["id"]
                        self._cache[sid] = r["display_name"] or sid
                        self._mode_cache[sid] = (r["mode"] or "dry").upper()
            self._last_refresh = time.time()
        except Exception as exc:
            log.debug(f"[resolver] strategies read failed: {exc}")

    def resolve(self, strategy_id: str) -> str:
        self._maybe_refresh()
        return self._cache.get(strategy_id, strategy_id)

    def mode(self, strategy_id: str) -> str:
        self._maybe_refresh()
        return self._mode_cache.get(strategy_id, "?")

    def find_by_alias(self, alias: str) -> str | None:
        self._maybe_refresh()
        a = alias.lower().strip()
        if a in self._cache:
            return a
        for sid, name in self._cache.items():
            if a in name.lower() or a in sid.lower() or a == sid.lower().split("_")[0]:
                return sid
        return None

    def all_strategies(self) -> list[dict]:
        self._maybe_refresh()
        return [
            {"id": sid, "display_name": name, "mode": self._mode_cache.get(sid, "?")}
            for sid, name in self._cache.items()
        ]


_RESOLVER: StrategyNameResolver | None = None


def _get_resolver() -> StrategyNameResolver:
    global _RESOLVER
    if _RESOLVER is None:
        _RESOLVER = StrategyNameResolver()
    return _RESOLVER


def resolve_name(strategy_id: str) -> str:
    return _get_resolver().resolve(strategy_id)


def resolve_mode(strategy_id: str) -> str:
    return _get_resolver().mode(strategy_id)


def resolve_container(container_name: str, strategy_id: str) -> str:
    return _get_resolver().resolve(strategy_id) if strategy_id else container_name


def find_strategy_by_alias(alias: str) -> str | None:
    return _get_resolver().find_by_alias(alias)


def get_all_strategies() -> list[dict]:
    return _get_resolver().all_strategies()


# ── Single-strategy summary ──────────────────────────────────────────────────

def get_strategy_summary(strategy_id: str) -> dict | None:
    """Consolidated query: equity, positions, PnL today, heartbeat age, mode, regime."""
    sid = _normalize_strategy_id(strategy_id)
    if not sid:
        return None

    now = time.time()
    state: dict | None = None
    try:
        with _pg() as conn:
            with _dict_cursor(conn) as cur:
                cur.execute(
                    """
                    SELECT
                        s.id,
                        s.display_name,
                        s.status,
                        s.mode,
                        s.last_heartbeat,
                        s.last_data_ts,
                        (
                            SELECT equity FROM equity_snapshots
                            WHERE strategy_id = s.id
                            ORDER BY id DESC LIMIT 1
                        ) AS equity,
                        (
                            SELECT value FROM metadata
                            WHERE strategy_id = s.id AND key = 'regime'
                            LIMIT 1
                        ) AS regime
                    FROM strategies s
                    WHERE s.id = %s
                    """,
                    (sid,),
                )
                row = cur.fetchone()
                state = dict(row) if row else None
                if state:
                    # T-P2-05: last_heartbeat / last_data_ts are timestamptz
                    # post-migration 005 → datetime; the `now - x` age math below
                    # is float epoch. Launder at the read boundary.
                    for _k in ("last_heartbeat", "last_data_ts"):
                        _v = state.get(_k)
                        if _v is not None and hasattr(_v, "timestamp"):
                            state[_k] = _v.timestamp()
    except Exception as exc:
        log.debug(f"[queries] strategy_summary state error for {sid}: {exc}")
        return None

    if not state:
        return None

    positions: list[dict] = []
    recent: list[dict] = []
    pnl_today = 0.0
    if _trades_available():
        try:
            positions = pg_live_trades.get_open_positions_for(sid)
            pnl_today = pg_live_trades.get_pnl_today_for(sid)
            unrealized_pnl = pg_live_trades.get_unrealized_pnl_open_for(sid)
            recent    = pg_live_trades.get_recent_closed_for(sid, 3)
        except Exception as exc:
            log.warning(f"[queries] PG trade read failed for {sid}: {exc}")
            unrealized_pnl = 0.0
    else:
        unrealized_pnl = 0.0

    return {
        "id":            sid,
        "display_name":  state["display_name"],
        "mode":          state["mode"],
        "status":        state["status"],
        "hb_age_s":      round(now - (state["last_heartbeat"] or 0)),
        "data_age_h":    round((now - (state["last_data_ts"] or 0)) / 3600.0, 1),
        "equity":        round(state["equity"] or 0.0, 2),
        "positions":     positions,
        "n_positions":   len(positions),
        "pnl_today":     pnl_today,
        "unrealized_pnl": unrealized_pnl,
        "regime":        state["regime"] or "?",
        "recent_trades": recent,
    }


# ── Multi-strategy state (status / equity / mode) ────────────────────────────

def get_strategy_states(**_legacy) -> list[dict]:
    """Return per-strategy state for /status."""
    out: list[dict] = []
    try:
        with _pg() as conn:
            with _dict_cursor(conn) as cur:
                cur.execute(
                    """
                    SELECT id, display_name, status, mode,
                           last_heartbeat, last_data_ts, data_interval_s
                    FROM strategies
                    """
                )
                now = time.time()
                for r in cur.fetchall():
                    # T-P2-05: last_heartbeat / last_data_ts are timestamptz
                    # post-migration 005 → datetime; launder to float epoch for age math.
                    _hb = r["last_heartbeat"]
                    _dt = r["last_data_ts"]
                    _hb = _hb.timestamp() if hasattr(_hb, "timestamp") else (_hb or 0)
                    _dt = _dt.timestamp() if hasattr(_dt, "timestamp") else (_dt or 0)
                    hb_age   = now - _hb
                    data_age = now - _dt
                    out.append({
                        "id":           r["id"],
                        "display_name": r["display_name"] or r["id"],
                        "status":       r["status"] or "unknown",
                        "mode":         r["mode"] or "?",
                        "hb_age_s":     round(hb_age),
                        "data_age_h":   round(data_age / 3600.0, 1),
                    })
    except Exception as exc:
        log.debug(f"[queries] strategy_states error: {exc}")
    return out


def get_nui_equity(**_legacy) -> dict[str, float]:
    """Most-recent equity per strategy."""
    out: dict[str, float] = {}
    try:
        with _pg() as conn:
            with _dict_cursor(conn) as cur:
                cur.execute(
                    """
                    SELECT DISTINCT ON (strategy_id) strategy_id, equity
                    FROM equity_snapshots
                    ORDER BY strategy_id, id DESC
                    """
                )
                for r in cur.fetchall():
                    # T-P2-04: equity is NUMERIC(20,8) post-migration 004 → psycopg2
                    # returns Decimal. Launder to float at this read boundary so the
                    # dict[str, float] contract holds and downstream ratio/threshold
                    # arithmetic never hits Decimal - float.
                    eq = r["equity"]
                    out[r["strategy_id"]] = round(float(eq), 2) if eq is not None else 0.0
    except Exception as exc:
        log.debug(f"[queries] nui_equity error: {exc}")
    return out


def get_restart_drawdown_states(**_legacy) -> dict[str, dict[str, Any]]:
    """Return the newest typed restart event for every strategy.

    Selection intentionally includes terminal FAILED/EXPIRED events. Filtering
    to actionable/established rows first would allow an older baseline to
    masquerade as the latest restart evidence.
    """
    out: dict[str, dict[str, Any]] = {}
    valid_states = {"PENDING", "ACTUATED", "ESTABLISHED", "FAILED", "EXPIRED"}
    try:
        with _pg() as conn:
            with _dict_cursor(conn) as cur:
                cur.execute(
                    """
                    WITH latest AS (
                        SELECT DISTINCT ON (strategy_id)
                               id, strategy_id, restart_source, state,
                               requested_at, restart_succeeded_at, registered_at,
                               first_snapshot_id, baseline_equity, failure_reason,
                               expires_at
                          FROM strategy_restart_drawdown_events
                         ORDER BY strategy_id, requested_at DESC, id DESC
                    )
                    SELECT l.*, es.ts_ns AS established_ts_ns
                      FROM latest l
                      LEFT JOIN equity_snapshots es ON es.id = l.first_snapshot_id
                    """
                )
                for row in cur.fetchall():
                    sid = str(row["strategy_id"] or "").strip()
                    if not sid:
                        continue
                    raw_state = str(row["state"] or "").strip()
                    raw_baseline = row["baseline_equity"]
                    baseline: float | None = None
                    if raw_baseline is not None:
                        try:
                            candidate = float(raw_baseline)
                            if math.isfinite(candidate) and candidate > 0:
                                baseline = candidate
                        except (TypeError, ValueError, OverflowError):
                            pass

                    def _epoch(value: Any) -> float | None:
                        if value is None:
                            return None
                        if hasattr(value, "timestamp"):
                            return float(value.timestamp())
                        try:
                            result = float(value)
                            return result if math.isfinite(result) else None
                        except (TypeError, ValueError, OverflowError):
                            return None

                    established_ns = row["established_ts_ns"]
                    out[sid] = {
                        "event_id": str(row["id"]),
                        "state": raw_state if raw_state in valid_states else "MALFORMED",
                        "source": str(row["restart_source"] or ""),
                        "baseline_equity": baseline,
                        "requested_at": _epoch(row["requested_at"]),
                        "restart_succeeded_at": _epoch(row["restart_succeeded_at"]),
                        "registered_at": _epoch(row["registered_at"]),
                        "established_at": (
                            float(established_ns) / 1_000_000_000
                            if established_ns is not None else None
                        ),
                        "expires_at": _epoch(row["expires_at"]),
                        "failure_reason": str(row["failure_reason"] or "") or None,
                    }
    except Exception as exc:
        log.warning("[queries] restart baseline state read failed: %s", exc)
    return out


def get_operator_drawdown_evidence(**_legacy) -> dict[str, dict[str, Any]]:
    """Server-calculated, explicitly labelled drawdown bases for presentation."""
    from kill_switch_daemon import build_drawdown_evidence

    capital = get_nui_capital_state()
    restart = get_restart_drawdown_states()
    return {
        sid: build_drawdown_evidence(sid, state, restart.get(sid))
        for sid, state in capital.items()
    }


def get_strategy_mode(strategy_id: str, **_legacy) -> str:
    sid = _normalize_strategy_id(strategy_id)
    if not sid:
        return ""
    try:
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT mode FROM strategies WHERE id = %s", (sid,))
                row = cur.fetchone()
                return str(row[0]) if row and row[0] else ""
    except Exception:
        return ""


def get_nui_equity_with_peak(**_legacy) -> dict[str, tuple[float, float | None]]:
    """Return (current_equity, equity_peak) per strategy."""
    out: dict[str, tuple[float, float | None]] = {}
    try:
        with _pg() as conn:
            with _dict_cursor(conn) as cur:
                cur.execute(
                    """
                    SELECT s.id, s.equity_peak,
                           (SELECT equity FROM equity_snapshots
                            WHERE strategy_id = s.id
                            ORDER BY id DESC LIMIT 1) AS equity
                    FROM strategies s
                    """
                )
                for r in cur.fetchall():
                    # T-P2-04: equity + equity_peak are NUMERIC(20,8) post-migration 004
                    # → Decimal from psycopg2. Launder both to float here so the
                    # kill-switch drawdown daemon (the consumer) never mixes Decimal with
                    # the float thresholds it compares against.
                    eq = r["equity"]
                    pk = r["equity_peak"]
                    out[r["id"]] = (
                        round(float(eq), 2) if eq is not None else 0.0,
                        float(pk) if pk is not None else None,
                    )
    except Exception as exc:
        log.debug(f"[queries] nui_equity_with_peak error: {exc}")
    return out


def get_nui_capital_state(**_legacy) -> dict[str, dict]:
    """Full capital-state per strategy for drawdown + drift checks."""
    out: dict[str, dict] = {}
    try:
        with _pg() as conn:
            with _dict_cursor(conn) as cur:
                cur.execute(
                    """
                    SELECT
                      s.id,
                      s.equity_peak,
                      s.initial_equity,
                      s.peak_seeded_at,
                      (SELECT equity FROM equity_snapshots
                       WHERE strategy_id = s.id
                       ORDER BY id DESC LIMIT 1) AS equity
                    FROM strategies s
                    """
                )
                for r in cur.fetchall():
                    # T-P2-04: equity / equity_peak / initial_equity are NUMERIC(20,8)
                    # post-migration 004 → Decimal from psycopg2. Launder all three to
                    # float at this boundary. The kill-switch drawdown daemon
                    # (kill_switch_daemon.py:493-568) computes (equity - peak)/peak,
                    # (equity - initial)/initial, peak/initial against float thresholds —
                    # a raw Decimal here would raise Decimal - float on the first cycle
                    # after the column flips. Drawdown is a ratio/threshold, not a summed
                    # money value, so a float boundary is the correct (and existing) design.
                    eq = r["equity"]
                    pk = r["equity_peak"]
                    ie = r["initial_equity"]
                    # T-P2-05: peak_seeded_at is timestamptz post-migration 005 →
                    # psycopg2 returns a tz-aware datetime. The kill-switch drawdown
                    # daemon (kill_switch_daemon.py:529 grace window) does float epoch
                    # math `now - float(seeded_at)` with now=time.time(); a raw datetime
                    # would raise TypeError OUTSIDE its try/except and crash the DD cycle
                    # fleet-wide. Launder to float epoch SECONDS here at the boundary —
                    # the same pattern used for the money columns above.
                    sa = r["peak_seeded_at"]
                    out[r["id"]] = {
                        "equity":         round(float(eq), 2) if eq is not None else 0.0,
                        "peak":           float(pk) if pk is not None else None,
                        "initial_equity": float(ie) if ie is not None else None,
                        # hasattr guard (mirror the sibling readers) so this SAFETY-path
                        # launder tolerates BOTH the pre-ALTER float and post-ALTER
                        # datetime — the code-first deploy window / a schema downgrade
                        # must not AttributeError here and blank the kill-switch read.
                        "peak_seeded_at": sa.timestamp() if hasattr(sa, "timestamp") else sa,
                    }
    except Exception as exc:
        log.debug(f"[queries] nui_capital_state error: {exc}")
    return out


# ── Pair locks + capabilities ────────────────────────────────────────────────

def get_pair_locks(**_legacy) -> list[dict]:
    """Active pair locks."""
    out: list[dict] = []
    try:
        with _pg() as conn:
            with _dict_cursor(conn) as cur:
                cur.execute(
                    """
                    SELECT strategy_id, pair, reason, side, locked_until, created_at
                    FROM pair_locks
                    WHERE is_active=1
                    ORDER BY created_at DESC
                    """
                )
                for r in cur.fetchall():
                    out.append({
                        "strategy_id":  r["strategy_id"],
                        "pair":         r["pair"],
                        "reason":       r["reason"],
                        "side":         r["side"],
                        "locked_until": r["locked_until"],
                        "created_at":   r["created_at"],
                    })
    except Exception as exc:
        log.debug(f"[queries] pair_locks error: {exc}")
    return out


def strategy_capability_enabled(strategy_id: str, cap_key: str, **_legacy) -> bool:
    """True only when metadata.value is one of {'1','true','yes','on','enabled'}.
    Missing key == unsupported (fail closed)."""
    sid = _normalize_strategy_id(strategy_id)
    key = str(cap_key or "").strip()
    if not sid or not key:
        return False
    try:
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT value FROM metadata WHERE strategy_id=%s AND key=%s",
                    (sid, key),
                )
                row = cur.fetchone()
                if not row or row[0] is None:
                    return False
                val = str(row[0]).strip().lower()
                return val in ("1", "true", "yes", "on", "enabled")
    except Exception as exc:
        log.debug(f"[queries] capability lookup failed: sid={sid} key={key}: {exc}")
        return False


# ── Strategy runtime config (from metadata) ──────────────────────────────────

_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


def _parse_metadata_value(value: Any) -> Any:
    if value is None or not isinstance(value, str):
        return value
    text = value.strip()
    if not text:
        return ""
    lowered = text.lower()
    if lowered == "true":  return True
    if lowered == "false": return False
    if lowered in {"none", "null"}: return None
    if re.fullmatch(r"[+-]?\d+", text):
        try: return int(text)
        except Exception: pass
    if _NUM_RE.fullmatch(text):
        try: return float(text)
        except Exception: pass
    if text and text[0] in "[{(" and text[-1] in "]})":
        for parser in (json.loads, ast.literal_eval):
            try: return parser(text)
            except Exception: continue
    return text


def get_strategy_runtime_config(strategy_id: str, **_legacy) -> dict:
    """Flat config from metadata where key starts with 'config_'."""
    sid = _normalize_strategy_id(strategy_id)
    if not sid:
        return {}
    try:
        with _pg() as conn:
            with _dict_cursor(conn) as cur:
                cur.execute(
                    "SELECT key, value FROM metadata WHERE strategy_id=%s AND key LIKE 'config_%%'",
                    (sid,),
                )
                rows = cur.fetchall()
    except Exception as exc:
        log.debug(f"[queries] runtime config read error for {sid}: {exc}")
        return {}
    return {
        r["key"].replace("config_", "", 1): _parse_metadata_value(r["value"])
        for r in rows
    }


def get_strategy_config(strategy_id: str, **_legacy) -> dict:
    """Return the strategy's runtime config from PG `metadata` (keys with the
    `config_` prefix, stripped). Returns {} if the strategy is unknown or has
    no `config_*` rows yet.

    AUD-009 / W1.T3 (2026-05-22): the prior YAML reparse fallback
    (``_load_strategy_yaml`` + ``_flatten_strategy_yaml_config``) was dropped
    because the telegram-relay container does NOT bind-mount CONFIG_DIR and
    the path always returned {}. The runner now seeds the 6 canonical
    config_* keys via ``strategies.shared.nui_pg_wiring.seed_strategy_config_metadata``
    at every strategy boot, and a one-shot backfill migration
    (`postgres/init/37_aud009_*.sql`) populated existing strategies.
    """
    sid = _normalize_strategy_id(strategy_id)
    if not sid:
        return {}
    return get_strategy_runtime_config(sid)


# ── Trade queries (delegate to pg_live_trades) ───────────────────────────────

def get_open_positions(**_legacy) -> list[dict]:
    if _trades_available():
        try:
            return pg_live_trades.get_open_positions_all()
        except Exception as exc:
            log.warning(f"[queries] PG open_positions failed: {exc}")
    return []


def get_pnl_today(**_legacy) -> dict[str, float]:
    if _trades_available():
        try:
            return pg_live_trades.get_pnl_today_all()
        except Exception as exc:
            log.warning(f"[queries] PG pnl_today failed: {exc}")
    return {}


def get_unrealized_pnl_open(**_legacy) -> dict[str, float]:
    if _trades_available():
        try:
            return pg_live_trades.get_unrealized_pnl_open_all()
        except Exception as exc:
            log.warning(f"[queries] PG unrealized_pnl_open failed: {exc}")
    return {}


def get_realized_pnl_today_usdt(**_legacy) -> dict[str, tuple[float, int, int]]:
    """Corrected daily-loss source for the kill-switch DECISION: per-strategy
    ``(total_pnl_usdt, n_non_null, n_total)`` for today's closed trades. See
    ``pg_live_trades.get_realized_pnl_today_usdt_all`` — replaces the path-
    dependent per-trade-fraction metric (which false-fired the −5% breaker on
    recon artifacts, 2026-06-21). The bot's display callers keep ``get_pnl_today``."""
    if _trades_available():
        try:
            return pg_live_trades.get_realized_pnl_today_usdt_all()
        except Exception as exc:
            log.warning(f"[queries] PG realized_pnl_today failed: {exc}")
    return {}


def get_pnl_statement(days: int = 1, **_legacy) -> dict[str, dict]:
    """Operator-facing strategy PnL statement in absolute USDT.

    Unlike ``get_pnl_today`` this is not a summed fractional-return display.
    It is the Telegram/NUI money statement boundary: verified realized USDT,
    currently known open uPnL, known net, and data-quality counts.
    """
    strategy_mode = str(os.environ.get("STRATEGY_ACCOUNTING_MODE", "off")).strip().lower()
    if strategy_mode in {"shadow", "display"}:
        try:
            requested_pool = _legacy.get("pool")
            pool_keys = (
                (requested_pool,)
                if requested_pool
                else ("binance_usdtm_futures", "binance_spot")
            )
            statement: dict[str, dict] = {}
            with _pg() as conn:
                with _dict_cursor(conn) as cur:
                    cur.execute("SELECT * FROM public.read_accounting_manager_health()")
                    health_by_pool: dict[str, dict] = {}
                    for manager_health in [dict(row) for row in cur.fetchall()]:
                        if not manager_health.get("pool_id"):
                            continue
                        cur.execute(
                            "SELECT public.read_capital_reservation_health(%s::uuid)",
                            (manager_health["pool_id"],),
                        )
                        result = cur.fetchone()
                        health = (
                            dict(result).get("read_capital_reservation_health")
                            if result else None
                        )
                        if isinstance(health, dict) and health.get("pool_key"):
                            health_by_pool[str(health["pool_key"])] = health
                    for pool_key in pool_keys:
                        cur.execute(
                            "SELECT * FROM public.strategy_capital_pnl_summary(%s,%s,%s,true)",
                            ("USDT", None, pool_key),
                        )
                        rows = [dict(row) for row in cur.fetchall()]
                        metadata = next(
                            (row for row in rows if row.get("row_kind") == "POOL_STATUS"),
                            {},
                        )
                        reservation_health = health_by_pool.get(str(pool_key))
                        projection_as_of = (
                            reservation_health.get("source_fresh_at")
                            if reservation_health else None
                        )
                        raw_max_age = os.environ.get(
                            "STRATEGY_ACCOUNTING_DISPLAY_MAX_AGE_SECONDS", "30"
                        )
                        max_age = (
                            int(raw_max_age)
                            if re.fullmatch(r"(?:[1-9]|[12][0-9]|30)", raw_max_age)
                            else None
                        )
                        try:
                            projected_at = datetime.datetime.fromisoformat(
                                str(projection_as_of).replace("Z", "+00:00")
                            )
                            if projected_at.tzinfo is None:
                                projected_at = projected_at.replace(
                                    tzinfo=datetime.timezone.utc
                                )
                            projection_age = (
                                datetime.datetime.now(datetime.timezone.utc)-projected_at
                            ).total_seconds()
                        except (TypeError, ValueError):
                            projection_age = None
                        projection_fresh = (
                            max_age is not None and projection_age is not None
                            and -1 <= projection_age <= max_age
                        )
                        coverage_status = metadata.get("coverage_status")
                        coverage_ready = coverage_status not in {
                            None, "UNREALIZED_AND_DEPLOYED_UNAVAILABLE"
                        }
                        database_ready = (
                            bool(metadata.get("projection_display_ready"))
                            and coverage_ready and projection_fresh
                        )
                        unavailable_reason = metadata.get(
                            "projection_unavailable_reason"
                        )
                        if not coverage_ready:
                            unavailable_reason = (
                                "unrealized and deployed capital sources are not authoritative"
                            )
                        elif projection_as_of is None:
                            unavailable_reason = (
                                "strategy accounting projection timestamp is unavailable"
                            )
                        elif not projection_fresh:
                            unavailable_reason = "strategy accounting projection is stale"
                        projection_status = (
                            "shadow" if strategy_mode == "shadow" else
                            "available" if database_ready else "unavailable"
                        )
                        for row in rows:
                            if row.get("row_kind") != "STRATEGY" or not row.get("strategy_id"):
                                continue
                            sid = str(row["strategy_id"])
                            strategy_health = next((
                                item for item in (reservation_health or {}).get(
                                    "strategies", []
                                )
                                if str(item.get("strategy_id")) == sid
                            ), None)
                            wallet_row = {
                                "strategy_id": sid,
                                "realized_pnl": _decimal_string(row.get("loss_contribution")),
                                "realized_pnl_usdt": _decimal_string(row.get("loss_contribution")),
                                "open_unrealized_pnl": None,
                                "open_upnl_usdt": None,
                                "known_net_pnl": None,
                                "known_net_pnl_usdt": None,
                                "coverage_status": row.get("coverage_status"),
                                "loss_contribution_rank": row.get("loss_contribution_rank"),
                                "epoch_id": str(row.get("epoch_id")) if row.get("epoch_id") else None,
                                "pool_key": row.get("pool_key"),
                                "trade_realized_pnl": _decimal_string(row.get("trade_realized_pnl")),
                                "fee_pnl": _decimal_string(row.get("fee_pnl")),
                                "funding_pnl": _decimal_string(row.get("funding_pnl")),
                                "correction_pnl": _decimal_string(row.get("correction_pnl")),
                                "currency": "USDT",
                                "conversion_applied": False,
                                "strategy_accounting_status": projection_status,
                                "strategy_accounting_authoritative": (
                                    strategy_mode == "display" and database_ready
                                ),
                                "strategy_accounting_reason": unavailable_reason,
                                "projection_as_of": projection_as_of,
                                "display_max_age_seconds": max_age,
                                "reservation_health": strategy_health,
                            }
                            if sid in statement:
                                previous = statement.pop(sid)
                                previous_pool = previous.get("pool_key") or "unknown_pool"
                                statement[f"{previous_pool}:{sid}"] = previous
                                statement[f"{pool_key}:{sid}"] = wallet_row
                            else:
                                statement[sid] = wallet_row
            return statement
        except Exception as exc:
            log.warning("[queries] strategy wallet statement failed: %s", exc)
            return {}
    if _trades_available():
        try:
            return pg_live_trades.get_pnl_statement_all(days=int(days or 1))
        except Exception as exc:
            log.warning(f"[queries] PG pnl_statement failed: {exc}")
    return {}


def get_strategy_pnl_statement_row(
    statement: dict[str, dict], strategy_id: str
) -> dict:
    """Select one pool-scoped row or return an explicit ambiguity diagnostic."""
    sid = str(strategy_id or "")
    direct = statement.get(sid)
    if direct:
        return direct
    matches = [
        row for row in statement.values()
        if str(row.get("strategy_id") or "") == sid
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        return {
            "strategy_id": sid,
            "strategy_accounting_status": "unavailable",
            "strategy_accounting_authoritative": False,
            "strategy_accounting_ambiguous": True,
            "strategy_accounting_reason": "strategy is present in multiple accounting pools",
            "accounting_pool_keys": sorted({
                str(row.get("pool_key")) for row in matches if row.get("pool_key")
            }),
        }
    return {}


def get_pnl_ndays(n: int, **_legacy) -> dict[str, dict[str, float]]:
    if _trades_available():
        try:
            return pg_live_trades.get_pnl_ndays_all(n)
        except Exception as exc:
            log.warning(f"[queries] PG pnl_ndays failed: {exc}")
    return {}


def get_closed_trades(limit: int = 50, **_legacy) -> list[dict]:
    if _trades_available():
        try:
            return pg_live_trades.get_closed_trades_all(limit)
        except Exception as exc:
            log.warning(f"[queries] PG closed_trades failed: {exc}")
    return []


def get_performance_by_symbol(**_legacy) -> list[dict]:
    if _trades_available():
        try:
            return pg_live_trades.get_performance_by_symbol_all()
        except Exception as exc:
            log.warning(f"[queries] PG performance failed: {exc}")
    return []


def get_exit_reason_stats(**_legacy) -> dict[str, int]:
    if _trades_available():
        try:
            return pg_live_trades.get_exit_reason_stats_all()
        except Exception as exc:
            log.warning(f"[queries] PG exit_reasons failed: {exc}")
    return {}


def find_consec_loss_breaches(n_required: int, **_legacy) -> tuple[
    list[tuple[str, list[float]]],
    list[tuple[str, int, int]],
]:
    """V3 PG-native: evaluate the consec-losses kill-switch trigger. Returns
    ``(breaches, data_quality_warnings)``:

    - ``breaches`` is a list of ``(strategy_id, recent_pnls)`` for each
      strategy whose last ``n_required`` closed trades were all losses.
    - ``data_quality_warnings`` is a list of ``(strategy_id, n_non_null,
      n_total)`` for each strategy where more than 50 percent of the
      last ``n_required`` closed rows had NULL ``pnl_usdt`` — those
      strategies are not evaluated for a breach (data is too sparse to
      make a reliable call) and the caller is expected to surface the
      warning to the operator.

    Replaces the dead V2 SQLite-era per-strategy code path that has been
    silently AttributeError-swallowed by the daemon since the V3 PG
    migration. See NT-V3 #45 for the forensic record."""
    if _trades_available():
        try:
            return pg_live_trades.find_consec_loss_breaches(int(n_required))
        except Exception as exc:
            log.warning(f"[queries] PG consec_loss_breaches failed: {exc}")
    return [], []


# ── Marketdata freshness ─────────────────────────────────────────────────────

def get_data_freshness(**_legacy) -> dict:
    """1h-candle + funding age + DB size from PG marketdata."""
    dsn = _resolve_pg_marketdata_dsn()
    if not dsn:
        return {"error": "PG DSN not configured", "candles_age_h": 999, "funding_age_h": 999}

    try:
        conn = psycopg2.connect(dsn, connect_timeout=5, options="-c statement_timeout=10000")
    except Exception as exc:
        log.debug(f"[queries] marketdata connect failed: {exc}")
        return {"error": f"PG connect failed: {exc}", "candles_age_h": 999, "funding_age_h": 999}

    candles_age_h = 999.0
    funding_age_h = 999.0
    db_size_mb    = 0.0
    try:
        now_s = time.time()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT EXTRACT(EPOCH FROM MAX(ts)) FROM candles "
                "WHERE venue='BINANCE' AND timeframe='1h'"
            )
            row = cur.fetchone()
            if row and row[0] is not None:
                candles_age_h = round((now_s - float(row[0])) / 3600.0, 1)
            try:
                cur.execute("SELECT EXTRACT(EPOCH FROM MAX(ts)) FROM funding_rates")
                row = cur.fetchone()
                if row and row[0] is not None:
                    funding_age_h = round((now_s - float(row[0])) / 3600.0, 1)
            except Exception:
                pass
            try:
                cur.execute("SELECT pg_database_size(current_database())")
                row = cur.fetchone()
                if row and row[0] is not None:
                    db_size_mb = round(float(row[0]) / (1024 * 1024), 1)
            except Exception:
                pass
        return {
            "candles_age_h": candles_age_h,
            "funding_age_h": funding_age_h,
            "db_size_mb":    db_size_mb,
            "candles_ok":    candles_age_h < 26.0,
            "funding_ok":    funding_age_h < 25.0,
        }
    except Exception as exc:
        log.debug(f"[queries] data_freshness error: {exc}")
        return {"error": str(exc), "candles_age_h": 999, "funding_age_h": 999}
    finally:
        try:
            conn.close()
        except Exception:
            pass


# ── Subsystem health (relay-side) ────────────────────────────────────────────

def get_subsystem_health(**_legacy) -> dict:
    """Probe the subsystems the relay reaches directly: PG (trading-ops + marketdata).
    Never raises; each probe captures its own failure as ok=False with a reason."""
    subs: dict[str, dict] = {}

    # Primary PG (trading-ops + nui)
    primary_dsn = _resolve_pg_dsn()
    if not primary_dsn:
        subs["pg"] = {"ok": False, "reason": "POSTGRES_DSN not configured", "configured": True}
    else:
        try:
            conn = psycopg2.connect(primary_dsn, connect_timeout=3, options="-c statement_timeout=5000")
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
            finally:
                conn.close()
            subs["pg"] = {"ok": True, "reason": None, "configured": True}
        except Exception as exc:
            subs["pg"] = {"ok": False, "reason": f"{type(exc).__name__}: {exc}", "configured": True}

    # Marketdata PG (often the same DSN in V3, sometimes separate)
    md_dsn = _resolve_pg_marketdata_dsn()
    if not md_dsn or md_dsn == primary_dsn:
        subs["pg_marketdata"] = {"ok": True, "reason": None, "configured": False}
    else:
        try:
            conn = psycopg2.connect(md_dsn, connect_timeout=3, options="-c statement_timeout=5000")
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
            finally:
                conn.close()
            subs["pg_marketdata"] = {"ok": True, "reason": None, "configured": True}
        except Exception as exc:
            subs["pg_marketdata"] = {"ok": False, "reason": f"{type(exc).__name__}: {exc}", "configured": True}

    overall_ok = all(s["ok"] for s in subs.values() if s.get("configured", True))
    return {"ok": overall_ok, "subsystems": subs}


# ── Docker HTTP client (unchanged from V2 — works against socket OR proxy) ──

class _UnixConn(http.client.HTTPConnection):
    def __init__(self, sock_path: str) -> None:
        super().__init__("localhost")
        self._sock_path = sock_path

    def connect(self) -> None:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(10)
        s.connect(self._sock_path)
        self.sock = s


def _docker_conn(sock: str = DOCKER_SOCK) -> http.client.HTTPConnection:
    host = DOCKER_HOST
    if host.startswith("tcp://"):
        addr = host[6:]
        return http.client.HTTPConnection(addr, timeout=30)
    return _UnixConn(sock)


def _docker_get(path: str, sock: str = DOCKER_SOCK) -> Any | None:
    try:
        conn = _docker_conn(sock)
        conn.request("GET", path, headers={"Host": "localhost"})
        resp = conn.getresponse()
        if resp.status != 200:
            return None
        data = resp.read()
        return json.loads(data)
    except Exception as exc:
        log.debug(f"[queries] Docker GET {path} failed: {exc}")
        return None
    finally:
        try:
            conn.close()  # type: ignore[possibly-undefined]
        except Exception:
            pass


def _docker_get_text(path: str, sock: str = DOCKER_SOCK) -> str:
    try:
        conn = _docker_conn(sock)
        conn.request("GET", path, headers={"Host": "localhost"})
        resp = conn.getresponse()
        if resp.status != 200:
            return ""
        return resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        log.debug(f"[queries] Docker GET text {path} failed: {exc}")
        return ""
    finally:
        try:
            conn.close()  # type: ignore[possibly-undefined]
        except Exception:
            pass


def _docker_post(path: str) -> tuple[bool, str]:
    """POST {path}. Returns (success, detail). Strict-mode proxy will 403 most POSTs."""
    try:
        conn = _docker_conn()
        conn.request("POST", path, headers={"Host": "localhost"})
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", errors="replace")
        conn.close()
        if resp.status < 300:
            return True, "ok"
        return False, f"HTTP {resp.status}: {body[:200]}"
    except Exception as exc:
        log.warning(f"[queries] Docker POST {path} failed: {exc}")
        return False, str(exc)


# ── Container queries ────────────────────────────────────────────────────────

def list_monitored_containers(sock: str = DOCKER_SOCK) -> list[dict]:
    import urllib.parse as _urlparse
    params = _urlparse.quote(json.dumps({"label": ["nautilus.monitor=true"]}))
    containers = _docker_get(f"/containers/json?all=1&filters={params}", sock) or []
    out: list[dict] = []
    for c in containers:
        cid    = c.get("Id") or ""
        name   = (c.get("Names") or ["?"])[0].lstrip("/")
        state  = c.get("State", "unknown")
        labels = c.get("Labels") or {}
        strategy_label = str(labels.get("nautilus.strategy_id") or "").strip()
        sid    = strategy_label or name
        image  = c.get("Image", "?")

        info        = _docker_get(f"/containers/{cid}/json", sock) or {}
        st_info     = info.get("State", {})
        health      = st_info.get("Health", {}).get("Status", "unknown")
        started_str = st_info.get("StartedAt", "")
        uptime_h    = _parse_started_uptime(started_str)
        restart_ct  = info.get("RestartCount", 0)

        stats       = _docker_get(f"/containers/{cid}/stats?stream=false", sock) or {}
        cpu_pct     = _compute_cpu_pct(stats)
        mem_mb, mem_limit_mb, mem_pct = _compute_mem(stats)

        out.append({
            "id":            cid,
            "name":          name,
            "status":        state,
            "health":        health,
            "uptime_h":      uptime_h,
            "restart_count": restart_ct,
            "strategy_id":   sid,
            # A display fallback must not turn infrastructure containers into
            # strategies for terminal-latch decisions.
            "is_strategy":   bool(strategy_label),
            "postgres_client_addr": _postgres_client_addr(info),
            "image":         image,
            "cpu_pct":       round(cpu_pct, 1),
            "mem_mb":        round(mem_mb, 1),
            "mem_limit_mb":  round(mem_limit_mb, 1),
            "mem_pct":       round(mem_pct, 1),
        })
    return out


def _parse_started_uptime(started_str: str) -> float:
    if not started_str:
        return 0.0
    try:
        s = started_str.split(".", maxsplit=1)[0].rstrip("Z")
        dt = datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.UTC)
        return (datetime.datetime.now(datetime.UTC) - dt).total_seconds() / 3600.0
    except Exception:
        return 0.0


def _compute_cpu_pct(stats: dict) -> float:
    try:
        cpu_stats    = stats.get("cpu_stats", {})
        precpu_stats = stats.get("precpu_stats", {})
        cpu_usage    = cpu_stats.get("cpu_usage", {})
        pcpu_usage   = precpu_stats.get("cpu_usage", {})
        cpu_delta    = cpu_usage.get("total_usage", 0) - pcpu_usage.get("total_usage", 0)
        sys_delta    = cpu_stats.get("system_cpu_usage", 0) - precpu_stats.get("system_cpu_usage", 0)
        ncpus        = cpu_stats.get("online_cpus") or len(cpu_usage.get("percpu_usage", [1]))
        if sys_delta <= 0 or ncpus <= 0:
            return 0.0
        return (cpu_delta / sys_delta) * ncpus * 100.0
    except Exception:
        return 0.0


def _compute_mem(stats: dict) -> tuple[float, float, float]:
    try:
        mem_stats  = stats.get("memory_stats", {})
        mem_usage  = float(mem_stats.get("usage", 0))
        mem_limit  = float(mem_stats.get("limit", 0))
        cache      = float(mem_stats.get("stats", {}).get("cache", 0))
        mem_actual = max(mem_usage - cache, 0.0)
        mem_pct    = (mem_actual / mem_limit * 100.0) if mem_limit > 0 else 0.0
        return mem_actual / (1024 * 1024), mem_limit / (1024 * 1024), mem_pct
    except Exception:
        return 0.0, 0.0, 0.0


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def get_container_logs(cid: str, n: int = 20, sock: str = DOCKER_SOCK) -> str:
    safe_cid = _normalize_container_id(cid)
    if not safe_cid:
        return ""
    n = min(max(n, 1), 200)
    raw = _docker_get_text(f"/containers/{safe_cid}/logs?stdout=1&stderr=1&tail={n}", sock)
    lines: list[str] = []
    for line in raw.splitlines():
        cleaned = line.lstrip("\x00\x01\x02\x03\x04\x05\x06\x07\x08\t")
        cleaned = _ANSI_RE.sub("", cleaned)
        if cleaned.strip():
            lines.append(cleaned)
    return "\n".join(lines[-n:])


def get_container_image(cid: str, sock: str = DOCKER_SOCK) -> dict:
    safe_cid = _normalize_container_id(cid)
    if not safe_cid:
        return {}
    info = _docker_get(f"/containers/{safe_cid}/json", sock) or {}
    cfg  = info.get("Config", {})
    image    = cfg.get("Image", "?")
    image_id = info.get("Image") or ""
    digest   = image_id[7:19] if image_id.startswith("sha256:") else (image_id[:12] or "?")
    labels   = cfg.get("Labels") or {}
    return {"image": image, "digest": digest, "version": labels.get("nautilus.version", "?")}


# ── Container resolution + lifecycle ────────────────────────────────────────

_SAFE_CONTAINER_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def _postgres_client_addr(info: dict[str, Any]) -> str:
    """Return the exact container IP PostgreSQL sees on nt-v3-nautilus-net."""
    networks = ((info.get("NetworkSettings") or {}).get("Networks") or {})
    network = networks.get("nt-v3-nautilus-net")
    if not isinstance(network, dict):
        return ""
    raw = str(network.get("IPAddress") or "").strip()
    try:
        return str(ipaddress.ip_address(raw)) if raw else ""
    except ValueError:
        return ""


def _resolve_container_id(name_or_alias: str) -> str | None:
    alias = name_or_alias.strip().lower()
    if not alias or not _SAFE_CONTAINER_NAME_RE.fullmatch(alias):
        return None
    containers = list_monitored_containers()
    if not containers:
        return None
    for c in containers:
        if c["name"].lower() == alias:
            return c["id"]
    for c in containers:
        sid = c.get("strategy_id", "").lower()
        if alias in sid or sid.startswith(alias):
            return c["id"]
    for c in containers:
        if alias in c["name"].lower():
            return c["id"]
    return None


def resolve_container_name(name_or_alias: str) -> str | None:
    info = resolve_container_info(name_or_alias)
    return info["name"] if info else None


def resolve_container_info(name_or_alias: str) -> dict | None:
    alias = name_or_alias.strip().lower()
    if not alias or not _SAFE_CONTAINER_NAME_RE.fullmatch(alias):
        return None
    containers = list_monitored_containers()
    if not containers:
        return None
    for c in containers:
        if c["name"].lower() == alias:
            return {**c, "match_kind": "name"}
    for c in containers:
        sid = c.get("strategy_id", "").lower()
        if alias == sid:
            return {**c, "match_kind": "strategy_id"}
    for c in containers:
        sid = c.get("strategy_id", "").lower()
        if alias in sid or sid.startswith(alias):
            return {**c, "match_kind": "fuzzy_strategy"}
    for c in containers:
        if alias in c["name"].lower():
            return {**c, "match_kind": "fuzzy_name"}
    return None


def restart_container(name_or_alias: str, timeout: int = 30) -> tuple[bool, str]:
    cid = _resolve_container_id(name_or_alias)
    if not cid:
        return False, f"Container not found: {name_or_alias}"
    ok, detail = _docker_post(f"/containers/{cid}/restart?t={timeout}")
    if ok:
        log.info(f"[queries] Restarted container {name_or_alias} (id={cid})")
    else:
        log.warning(f"[queries] Restart failed for {name_or_alias}: {detail}")
    return ok, detail


def restart_container_exact(
    container_id: str,
    expected_strategy_id: str,
    timeout: int = 30,
    *,
    connection: Any | None = None,
    expected_client_addr: str | None = None,
) -> tuple[bool, str]:
    """Restart one already-resolved container only if its identity still matches.

    Auto-remediation must not resolve an operator alias twice: a changed container
    list between lookup and restart could otherwise redirect the action. The
    Docker ID is the actuation target; its current strategy label is revalidated
    immediately before the POST.
    """
    cid = _normalize_container_id(container_id)
    strategy_id = _normalize_strategy_id(expected_strategy_id)
    if not cid or not strategy_id:
        return False, "Invalid exact container or strategy identity"
    return _strategy_container_action_exact(
        cid,
        strategy_id,
        "restart",
        timeout=timeout,
        connection=connection,
        expected_client_addr=expected_client_addr,
    )


def start_container_exact(
    container_id: str,
    expected_strategy_id: str,
    *,
    connection: Any | None = None,
    expected_client_addr: str | None = None,
) -> tuple[bool, str]:
    """Start an exact strategy container only while its latch permits it."""
    cid = _normalize_container_id(container_id)
    strategy_id = _normalize_strategy_id(expected_strategy_id)
    if not cid or not strategy_id:
        return False, "Invalid exact container or strategy identity"
    return _strategy_container_action_exact(
        cid,
        strategy_id,
        "start",
        connection=connection,
        expected_client_addr=expected_client_addr,
    )


def restart_strategy_with_baseline(
    container_id: str,
    strategy_id: str,
    expected_client_addr: str,
    source: str = "operator",
    action: str = "restart",
) -> tuple[bool, str, str]:
    """Actuate a trusted strategy restart/start and persist its typed evidence.

    PENDING commits before Docker is called.  The strategy row/latch lock is
    then held across the exact Docker POST and the ACTUATED/FAILED transition,
    preventing replacement registration from observing an unsafe PENDING gap.
    """
    import restart_baselines

    cid = _normalize_container_id(container_id)
    sid = _normalize_strategy_id(strategy_id)
    addr = str(expected_client_addr or "").strip()
    if not cid or not sid or not addr or action not in {"restart", "start"}:
        return False, "Invalid exact strategy restart identity", ""

    allowed, reason = _precheck_strategy_restart(sid)
    if not allowed:
        return False, reason, ""

    pending = restart_baselines.create_pending_restart(
        strategy_id=sid,
        container_id=cid,
        expected_client_addr=addr,
        source=source,
    )
    with trusted_pg_transaction() as conn:
        exact_action = restart_container_exact if action == "restart" else start_container_exact
        ok, detail = exact_action(
            cid,
            sid,
            connection=conn,
            expected_client_addr=addr,
        )
        if ok:
            restart_baselines.mark_actuated(conn, pending.id)
        else:
            restart_baselines.mark_failed(conn, pending.id, detail)
    return bool(ok), str(detail), str(pending.id)


def _precheck_strategy_restart(strategy_id: str) -> tuple[bool, str]:
    """Fail closed on terminal state before creating durable restart evidence."""
    try:
        with trusted_pg_transaction() as conn:
            with _dict_cursor(conn) as cur:
                cur.execute("SELECT id FROM strategies WHERE id=%s", (strategy_id,))
                if cur.fetchone() is None:
                    return False, "Strategy lookup failed; restart blocked"
                cur.execute(
                    "SELECT state, version FROM strategy_terminal_kill_latch WHERE strategy_id=%s",
                    (strategy_id,),
                )
                latch = cur.fetchone()
        if latch is None:
            return True, "ok"
        state = str(latch[0] if not isinstance(latch, dict) else latch.get("state") or "").strip()
        version = latch[1] if not isinstance(latch, dict) else latch.get("version")
        if state == "NOT_KILLED" and isinstance(version, int) and not isinstance(version, bool) and version > 0:
            return True, "ok"
        return False, "Terminal KILLED/UNKNOWN state; restart blocked"
    except Exception as exc:
        log.warning("[queries] terminal precheck failed for strategy=%s: %s", strategy_id, exc)
        return False, "Terminal state unavailable; restart blocked"


def _strategy_container_action_exact(
    container_id: str,
    strategy_id: str,
    action: str,
    *,
    timeout: int = 30,
    connection: Any | None = None,
    expected_client_addr: str | None = None,
) -> tuple[bool, str]:
    """Serialize terminal-latch authorization with an exact Docker action.

    The strategy row lock also protects the no-latch case.  The kill writer
    takes this same lock before inserting/updating its latch, so a kill cannot
    commit between the NOT_KILLED read and the Docker POST.
    """
    cid = _normalize_container_id(container_id)
    strategy_id = _normalize_strategy_id(strategy_id)
    if not cid or not strategy_id or action not in {"restart", "start"}:
        return False, "Invalid exact container or strategy identity"

    def _act(conn: Any) -> tuple[bool, str]:
        with _dict_cursor(conn) as cur:
            cur.execute("SELECT id FROM strategies WHERE id=%s FOR UPDATE", (strategy_id,))
            if cur.fetchone() is None:
                return False, "Strategy lookup failed; restart blocked"
            cur.execute(
                "SELECT state, version FROM strategy_terminal_kill_latch "
                "WHERE strategy_id=%s FOR UPDATE",
                (strategy_id,),
            )
            latch = cur.fetchone()
            if latch is not None:
                state = str(latch[0] if not isinstance(latch, dict) else latch.get("state") or "").strip()
                version = latch[1] if not isinstance(latch, dict) else latch.get("version")
                if state != "NOT_KILLED" or not isinstance(version, int) or isinstance(version, bool) or version <= 0:
                    return False, "Terminal KILLED/UNKNOWN state; restart blocked"
            info = _docker_get(f"/containers/{cid}/json")
            if not isinstance(info, dict):
                return False, "Container identity lookup failed"
            labels = (info.get("Config") or {}).get("Labels") or {}
            actual_strategy_id = str(labels.get("nautilus.strategy_id") or "").strip()
            if actual_strategy_id != strategy_id:
                return False, "Container strategy mapping changed; restart blocked"
            actual_client_addr = _postgres_client_addr(info)
            if expected_client_addr is not None and actual_client_addr != expected_client_addr:
                return False, "Container PostgreSQL network mapping changed; restart blocked"
            suffix = f"/{action}" if action == "start" else f"/restart?t={timeout}"
            return _docker_post(f"/containers/{cid}{suffix}")

    try:
        if connection is not None:
            ok, detail = _act(connection)
        else:
            with _pg() as conn:
                ok, detail = _act(conn)
    except Exception as exc:
        log.warning("[queries] terminal latch guard failed for strategy=%s: %s", strategy_id, exc)
        return False, "Terminal state unavailable; restart blocked"
    if ok:
        log.info("[queries] %sed exact container id=%s strategy=%s", action.capitalize(), cid, strategy_id)
    else:
        log.warning("[queries] Exact %s failed for id=%s strategy=%s: %s", action, cid, strategy_id, detail)
    return ok, detail


def container_action_exact(container_id: str, expected_name: str, action: str, timeout: int = 30) -> tuple[bool, str]:
    """Act on a non-strategy container by immutable ID after name revalidation."""
    cid = _normalize_container_id(container_id)
    name = str(expected_name or "").strip()
    if not cid or not name or action not in {"restart", "stop", "start"}:
        return False, "Invalid exact container identity"
    info = _docker_get(f"/containers/{cid}/json")
    actual_name = str((info or {}).get("Name") or "").lstrip("/")
    if actual_name != name:
        return False, "Container mapping changed; action blocked"
    suffix = f"/{action}" if action != "restart" else f"/restart?t={timeout}"
    return _docker_post(f"/containers/{cid}{suffix}")


def stop_container(name_or_alias: str, timeout: int = 30) -> tuple[bool, str]:
    cid = _resolve_container_id(name_or_alias)
    if not cid:
        return False, f"Container not found: {name_or_alias}"
    ok, detail = _docker_post(f"/containers/{cid}/stop?t={timeout}")
    if ok:
        log.info(f"[queries] Stopped container {name_or_alias} (id={cid})")
    else:
        log.warning(f"[queries] Stop failed for {name_or_alias}: {detail}")
    return ok, detail


def start_container(name_or_alias: str) -> tuple[bool, str]:
    cid = _resolve_container_id(name_or_alias)
    if not cid:
        return False, f"Container not found: {name_or_alias}"
    ok, detail = _docker_post(f"/containers/{cid}/start")
    if ok:
        log.info(f"[queries] Started container {name_or_alias} (id={cid})")
    else:
        log.warning(f"[queries] Start failed for {name_or_alias}: {detail}")
    return ok, detail


def get_container_state(container_id: str) -> str:
    info = _docker_get(f"/containers/{container_id}/json")
    if not info:
        return "unknown"
    return info.get("State", {}).get("Status", "unknown")


# ── System diagnostic ────────────────────────────────────────────────────────

def get_system_diagnostic() -> dict:
    containers = list_monitored_containers()
    diag: dict[str, Any] = {"containers": [], "warnings": []}
    for c in containers:
        info = {
            "name":          c["name"],
            "strategy_id":   c.get("strategy_id", ""),
            "status":        c.get("status", "unknown"),
            "health":        c.get("health", "unknown"),
            "restart_count": c.get("restart_count", 0),
            "uptime_h":      c.get("uptime_h", 0.0),
            "cpu_pct":       c.get("cpu_pct", 0.0),
            "mem_pct":       c.get("mem_pct", 0.0),
            "mem_mb":        c.get("mem_mb", 0.0),
        }
        if info["restart_count"] >= 3:
            diag["warnings"].append(f"{c['name']}: restart loop ({info['restart_count']} restarts)")
        if info["health"] == "unhealthy":
            diag["warnings"].append(f"{c['name']}: unhealthy")
        if info["cpu_pct"] > 90:
            diag["warnings"].append(f"{c['name']}: high CPU ({info['cpu_pct']:.1f}%)")
        if info["mem_pct"] > 90:
            diag["warnings"].append(f"{c['name']}: high memory ({info['mem_pct']:.1f}%)")
        diag["containers"].append(info)
    return diag


# ── Time helpers (kept for callers that import them) ─────────────────────────

def _today_start_ns() -> int:
    now = datetime.datetime.now(datetime.UTC)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return int(midnight.timestamp() * 1e9)


def _ns_to_utc(ns: int | None) -> str:
    if not ns:
        return ""
    try:
        return datetime.datetime.fromtimestamp(ns / 1e9, tz=datetime.UTC).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""
