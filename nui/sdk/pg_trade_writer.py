"""
pg_trade_writer.py — Fire-and-forget PostgreSQL trade writer for strategy state.

W2-004: Renamed from pg_dual_write.py → pg_trade_writer.py.
PgDualWriter → PgTradeWriter. Extended with NUI-only columns (direction,
reason, entry_tag, stake_amount, fee_pct, hold_bars, hold_hours, pnl_pct)
so PG live_trades becomes the single canonical trade store.

DSN resolution order:
  1. Docker secret /run/secrets/trading_ops_dsn
  2. Docker secret /run/secrets/pg_strategy_dsn
  3. Env var TRADING_OPS_DSN
  4. Env var POSTGRES_DSN

Tables written:
  live_trades   — one row per open position; updated on close.
  regime_log    — one row per regime transition (S6 only).

A3.T2.0a: writer-allowlist:sdk-strategy-bridge — every live_trades write
in this module is the SDK-side writer that strategies invoke via the
PgTradeWriter helper.  Pending migration to a nui_commands producer in
A3.T2.1 (gated by 24h soak + LD-29 fill-latency p95 ±1σ).  Until then,
this module is the legitimate non-bridge writer for the strategy-side
trade lifecycle.  See tests/test_single_writer_live_trades.py.
"""
# A3.T3: import-tolerance-allowlist:multi-topology-sdk — `.dsn`/`nui.sdk.dsn`/`dsn` three-form fallback per feedback_sdk_relative_import_topology.md


from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

log = logging.getLogger(__name__)

try:
    import psycopg2
    _PSYCOPG2_AVAILABLE = True
except ImportError:
    _PSYCOPG2_AVAILABLE = False

try:
    from .execution_events import ExecutionEvent, write_execution_event
except ImportError:  # bare SDK import topology used by strategy containers
    from execution_events import ExecutionEvent, write_execution_event


def record_execution_event(connection, event: ExecutionEvent) -> str:
    """Write through the single PF3.1 native execution-event journal seam."""
    return write_execution_event(connection, event)


def _read_dsn() -> Optional[str]:
    """Thin wrapper around the canonical resolver (AUD-025).
    Returns None on miss to preserve the fire-and-forget caller pattern.

    Three-form fallback: relative works when loaded as `sdk.pg_trade_writer`
    or `nui.sdk.pg_trade_writer`; the top-level form `from dsn import ...`
    is needed when ns4dca-style strategies do
    `sys.path.insert(0, "/app/sdk"); from pg_trade_writer import ...`
    (`__package__=''`, breaks the relative import). Regression introduced
    2026-05-25 by A2.T2 commit 64566e3.
    """
    try:
        from .dsn import resolve_dsn_or_none
    except ImportError:
        try:
            from nui.sdk.dsn import resolve_dsn_or_none
        except ImportError:
            from dsn import resolve_dsn_or_none
    return resolve_dsn_or_none("trading_ops")


# P7-D-1 symbol normalisation at SDK boundary. Same three-form fallback as
# _read_dsn so ns4dca-style sys.path-inserted imports still resolve. The
# canonical impl lives in NS at strategies.shared.symbol_normalization;
# venue_binance.py:30-61 holds an SDK-side fallback that produces the same
# bare-form output for the current Binance ticker set (1000-prefix map +
# USDT/-PERP suffix strip). The two implementations are NOT structurally
# identical — see F5 in the 2026-06-05 R1 audit — so a new leveraged-ticker
# prefix in NS must be mirrored here when it lands.
try:
    from .venue_binance import normalize_logical_symbol
except ImportError:
    try:
        from nui.sdk.venue_binance import normalize_logical_symbol
    except ImportError:
        from venue_binance import normalize_logical_symbol


def _ns_to_timestamptz(ts_ns: int) -> datetime:
    """Convert unix nanoseconds to UTC-aware datetime."""
    return datetime.fromtimestamp(ts_ns / 1e9, tz=timezone.utc)


def _exact_accounting_decimal(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError("fill accounting evidence must use finite Decimal values")
    return value


def record_order_fill_evidence(
    connection,
    *,
    order_event_id: int,
    pool_key: str,
    strategy_id: str,
    client_order_id: str,
    instrument_id: str,
    venue_order_id: str,
    venue_trade_id: str,
    venue_fill_id: str | None,
    venue_event_id: str | None,
    position_id: str | None,
    venue_position_id: str | None,
    position_side: str,
    commission_amount: Decimal | None,
    commission_asset: str | None,
    commission_currency: str | None,
    fee_price: Decimal | None = None,
    fee_price_source: str | None = None,
    fee_price_at: datetime | None = None,
) -> bool:
    """Best-effort exact enrichment of one existing native fill row.

    The bridge passes its existing connection; this helper never creates a
    second writer or connection.  PostgreSQL owns immutable replay validation
    through ``record_strategy_fill_evidence``.  Failure is deliberately
    evidence-only/fail-open in Phase 3 shadow mode: rollback, log and return
    ``False`` without affecting execution.
    """
    try:
        commission_amount = _exact_accounting_decimal(commission_amount)
        fee_price = _exact_accounting_decimal(fee_price)
        if (
            connection is None
            or getattr(connection, "closed", False)
            or isinstance(order_event_id, bool)
            or not isinstance(order_event_id, int)
            or order_event_id <= 0
        ):
            return False
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT public.record_strategy_fill_evidence(
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                    %s,%s,%s,%s,%s,%s
                )
                """,
                (
                    order_event_id, pool_key, strategy_id, client_order_id,
                    instrument_id, venue_order_id, venue_trade_id,
                    venue_fill_id, venue_event_id, position_id,
                    venue_position_id, position_side, commission_amount,
                    commission_asset, commission_currency, fee_price,
                    fee_price_source, fee_price_at,
                ),
            )
            row = cur.fetchone()
            if row is None or int(row[0]) != order_event_id:
                raise RuntimeError("protected fill evidence returned an unexpected row")
        connection.commit()
        return True
    except Exception as exc:
        try:
            if connection is not None:
                connection.rollback()
        except Exception:
            pass
        log.warning(
            "[PG] record_order_fill_evidence(%s): %s | strategy_id=%s "
            "error_code=ORDER_FILL_EVIDENCE_FAIL severity=WARNING",
            order_event_id, exc, strategy_id,
        )
        return False


def record_strategy_funding_evidence(
    connection,
    *,
    position_id: str,
    strategy_id: str,
    instrument_id: str,
    position_side: str,
    signed_quantity: Decimal,
    funding_timestamp_ns: int,
    observed_at_ns: int,
    expected_leg_count: int,
    margin_type: str,
    evidence_source: str,
) -> bool:
    """Append one exact Binance ``FUNDING_FEE`` position leg."""
    try:
        quantity = _exact_accounting_decimal(signed_quantity)
        integer_values = (
            funding_timestamp_ns, observed_at_ns, expected_leg_count,
        )
        if (
            connection is None
            or getattr(connection, "closed", False)
            or quantity is None
            or any(isinstance(value, bool) or not isinstance(value, int)
                   for value in integer_values)
        ):
            return False
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT public.record_strategy_funding_evidence(
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                )
                """,
                (
                    position_id, strategy_id, instrument_id, position_side,
                    quantity,
                    funding_timestamp_ns, observed_at_ns, expected_leg_count,
                    margin_type, evidence_source,
                ),
            )
            row = cur.fetchone()
            if row is None or isinstance(row[0], bool) or int(row[0]) <= 0:
                raise RuntimeError(
                    "protected funding evidence returned an unexpected row"
                )
        connection.commit()
        return True
    except Exception as exc:
        try:
            if connection is not None:
                connection.rollback()
        except Exception:
            pass
        log.warning(
            "[PG] record_strategy_funding_evidence(%s,%s): %s | "
            "strategy_id=%s error_code=STRATEGY_FUNDING_EVIDENCE_FAIL "
            "severity=WARNING",
            position_id, funding_timestamp_ns, exc, strategy_id,
        )
        return False


def record_strategy_funding_adjustment(
    connection,
    *,
    position_id: str,
    strategy_id: str,
    instrument_id: str,
    pnl_change: Decimal,
    cumulative_pnl: Decimal | None,
    funding_timestamp_ns: int,
    observed_at_ns: int,
) -> bool:
    """Race-safely corroborate exact funding evidence with native PnL."""
    try:
        pnl = _exact_accounting_decimal(pnl_change)
        cumulative = _exact_accounting_decimal(cumulative_pnl)
        integer_values = (funding_timestamp_ns, observed_at_ns)
        if (
            connection is None
            or getattr(connection, "closed", False)
            or pnl is None
            or any(isinstance(value, bool) or not isinstance(value, int)
                   for value in integer_values)
        ):
            return False
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT public.record_strategy_funding_adjustment(
                    %s,%s,%s,%s,%s,%s,%s
                )
                """,
                (
                    position_id, strategy_id, instrument_id, pnl, cumulative,
                    funding_timestamp_ns, observed_at_ns,
                ),
            )
            row = cur.fetchone()
            if row is None or isinstance(row[0], bool) or int(row[0]) <= 0:
                raise RuntimeError(
                    "protected funding adjustment returned an unexpected row"
                )
        connection.commit()
        return True
    except Exception as exc:
        try:
            if connection is not None:
                connection.rollback()
        except Exception:
            pass
        log.warning(
            "[PG] record_strategy_funding_adjustment(%s,%s): %s | "
            "strategy_id=%s error_code=STRATEGY_FUNDING_ADJUSTMENT_FAIL "
            "severity=WARNING",
            position_id, funding_timestamp_ns, exc, strategy_id,
        )
        return False


# SET clause for log_trade_close — shared across the three UPDATE match paths
# (nt_position_id-first, entry_ts fallback, NULL-pid single-row fallback).
_CLOSE_SET = """
        exit_price           = %s,
        exit_ts              = %s,
        exit_ts_ns           = %s,
        pnl_pct              = %s,
        pnl_usdt             = %s,
        hold_bars            = %s,
        hold_hours           = %s,
        reason               = %s,
        venue_order_id_close = %s,
        trade_id_close       = %s,
        closing_order_id     = %s,
        exit_price_num       = %s,
        pnl_usdt_num         = %s,
        status               = 'closed'
"""


class PgTradeWriter:
    """
    Fire-and-forget PostgreSQL trade writer.

    All methods catch every exception and log a warning rather than raising.
    The strategy is never blocked or crashed by PG failures.
    """

    def __init__(self, strategy_id: str, venue: str) -> None:
        self._strategy_id = strategy_id
        self._venue = venue.upper()
        self._conn = None
        # P7-D-1 R2-F4: dedup for one-shot WARNINGs on empty-after-
        # normalise symbol inputs to update_open_upnl's hot path. Without
        # dedup, every heartbeat would re-warn for the same broken row.
        self._warned_empty_symbols: set[str] = set()

    # ── Connection ────────────────────────────────────────────────────────────

    def connect(self) -> None:
        """Open PG connection. Silent no-op if psycopg2 is missing or DSN is absent."""
        if not _PSYCOPG2_AVAILABLE:
            return

        dsn = _read_dsn()
        if not dsn:
            return

        try:
            self._conn = psycopg2.connect(
                dsn,
                connect_timeout=3,
                options="-c statement_timeout=10000",
            )
            self._conn.autocommit = False
            log.debug(f"[PG] Connected: strategy={self._strategy_id} venue={self._venue}")
        except Exception as exc:
            log.warning(f"[PG] connect() failed: {exc}")
            self._conn = None

    @property
    def connected(self) -> bool:
        return self._conn is not None and not self._conn.closed

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    # ── live_trades ───────────────────────────────────────────────────────────

    def log_trade_open(
        self,
        symbol: str,
        direction: str,            # "long" | "short"
        entry_price: float,
        qty: float,                # REQUIRED — position size in base units
        entry_time_ns: int,        # unix nanoseconds
        strategy_version: str,
        month_key: str,            # "YYYY-MM" context label
        theta: float,
        alpha: float,
        l_val: float,
        is_sharpe: float,
        weight: float,
        dry_run: bool,
        stop_at_entry: Optional[float] = None,
        nt_position_id: Optional[str] = None,
        # W2-004: NUI-only columns
        entry_tag: Optional[str] = None,
        stake_amount: Optional[float] = None,
        reason: Optional[str] = None,
        fee_pct: Optional[float] = None,
        # AL-P1-DATA-004: Exchange-assigned IDs for cross-reference
        venue_order_id: Optional[str] = None,
        trade_id: Optional[str] = None,
        # AL-P3-SCHEMA-001: NT ClientOrderId that opened the position
        opening_order_id: Optional[str] = None,
        # Identity-repair scope. Legacy callers may omit these fields; such
        # rows remain visible but are hard-blocked from repair eligibility.
        account_id: Optional[str] = None,
        declared_position_mode: Optional[str] = None,
        position_mode_source: Optional[str] = None,
        instrument_id: Optional[str] = None,
        nt_strategy_id: Optional[str] = None,
    ) -> Optional[int]:
        """INSERT a new open row into live_trades. Returns PG row id or None.

        ``qty`` is mandatory — it drives pg_healer orphan reconciliation
        and UI position sizing. Live callers should pass
        ``float(event.last_qty)``; dry-run callers should compute
        ``size_usdt / entry_price``. Passing None or <=0 raises — this
        is a contract boundary, not a soft default.

        ``nt_position_id`` is the strategy-minted NT PositionId string
        (e.g. ``"ATV11-BTC-42-LONG"``). When supplied it unlocks
        ID-based orphan reconciliation in ``pg_healer`` (C9.7). NULL is
        permitted for backwards compatibility with legacy strategies.

        ``venue_order_id`` / ``trade_id`` are exchange-assigned IDs from
        OrderFilled events. Enable cross-reference with Binance trade
        history API for reconciliation and tax reporting.
        """
        if qty is None or float(qty) <= 0.0:
            raise ValueError(
                f"log_trade_open({symbol}): qty must be a positive float, "
                f"got {qty!r}. Pass event.last_qty (live) or "
                f"size_usdt/entry_price (dry-run)."
            )
        if not self.connected:
            return None

        # P7-D-1: normalise at SDK boundary so callers may pass either
        # venue-form (`BUSDT-PERP`) or bare-form (`B`). live_trades stores
        # the bare logical form; the bridge already normalises on its side.
        # The caller's `symbol` parameter is left intact (it's the logged
        # value in `f"log_trade_open({symbol}): ..."` strings); the bare
        # form is held in `logical_symbol` and used for SQL.
        logical_symbol = normalize_logical_symbol(symbol)
        if not logical_symbol:
            log.warning(
                f"[PG] log_trade_open({symbol!r}): empty after "
                f"normalisation; refusing to INSERT a sentinel row"
            )
            return None

        side = "buy" if direction == "long" else "sell"
        pos_dir = 1 if direction == "long" else -1
        entry_ts = _ns_to_timestamptz(entry_time_ns)

        # Compute stake_amount if not provided
        if stake_amount is None and qty and entry_price:
            stake_amount = float(qty) * float(entry_price)

        pg_id = None
        complete_identity = (
            declared_position_mode in {"HEDGING", "NETTING"}
            and position_mode_source == "runner_config"
            and all(
            type(value) is str and bool(value.strip())
            for value in (
                nt_position_id,
                opening_order_id,
                account_id,
                declared_position_mode,
                position_mode_source,
                instrument_id,
                nt_strategy_id,
            )
            )
        )
        try:
            with self._conn.cursor() as cur:
                if nt_position_id:
                    lock_scope = (
                        (
                            self._strategy_id,
                            self._venue,
                            account_id,
                            declared_position_mode,
                            position_mode_source,
                            instrument_id,
                            nt_strategy_id,
                            opening_order_id,
                            nt_position_id,
                        )
                        if complete_identity
                        else (
                            self._strategy_id,
                            self._venue,
                            account_id,
                            declared_position_mode,
                            nt_position_id,
                        )
                    )
                    lock_key = ":".join(
                        str(value or "")
                        for value in lock_scope
                    )
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (lock_key,))
                    if complete_identity:
                        cur.execute(
                            """
                            SELECT id
                              FROM live_trades
                             WHERE strategy_id = %s
                               AND venue = %s
                               AND account_id = %s
                               AND declared_position_mode = %s
                               AND position_mode_source = %s
                               AND nt_position_id = %s
                               AND opening_order_id = %s
                               AND instrument_id = %s
                               AND nt_strategy_id = %s
                               AND status = 'open'
                             ORDER BY id DESC
                             LIMIT 1
                            """,
                            (
                                self._strategy_id,
                                self._venue,
                                account_id,
                                declared_position_mode,
                                position_mode_source,
                                nt_position_id,
                                opening_order_id,
                                instrument_id,
                                nt_strategy_id,
                            ),
                        )
                        row = cur.fetchone()
                        if row:
                            self._conn.commit()
                            return row[0]

                # SLBT §6.1 Phase 2.5: ON CONFLICT DO NOTHING + re-query
                # gracefully handles the race against NUIBridgeActor.
                # _project_cache_to_pg (Nautilus_Strategies/strategies/
                # shared/nui_bridge_actor.py — the canonical bridge after
                # the 2026-05-24 A2.T1 orphan-tree deletion), which can
                # INSERT a row from
                # the cache projection BEFORE this advisory-locked
                # writer fires (the bridge does not take the same
                # advisory lock). Without ON CONFLICT, the unique partial
                # index uniq_live_trades_open
                # (postgres/init/38_live_trades_unique_open.sql) raises
                # IntegrityError, which the outer except below catches
                # only as a warning + returns pg_id=None — leaving the
                # strategy without its trade_row_id. With DO NOTHING the
                # INSERT is a no-op on conflict; we then re-query the
                # winning row's id by (strategy_id, symbol, pos_dir,
                # status='open') so the strategy always gets a usable id.
                cur.execute(
                    """
                    INSERT INTO live_trades
                        (strategy_id, symbol, venue, side, pos_dir,
                         entry_price, qty, entry_ts, entry_ts_ns, status,
                         nt_position_id, direction, entry_tag, stake_amount,
                         reason, fee_pct, venue_order_id, trade_id,
                         opening_order_id, account_id, declared_position_mode,
                         position_mode_source,
                         instrument_id, nt_strategy_id,
                         entry_price_num, qty_num, stake_amount_num)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'open',
                            %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    RETURNING id
                    """,
                    (
                        self._strategy_id, logical_symbol, self._venue,
                        side, pos_dir, entry_price, qty, entry_ts,
                        entry_time_ns,
                        nt_position_id,
                        direction, entry_tag, stake_amount, reason, fee_pct,
                        venue_order_id, trade_id, opening_order_id,
                        account_id, declared_position_mode, position_mode_source,
                        instrument_id, nt_strategy_id,
                        # T-P2-03: NUMERIC(20,8) companions — same values, PG
                        # assignment-casts float→numeric(20,8) on insert.
                        entry_price, qty, stake_amount,
                    ),
                )
                row = cur.fetchone()
                if row:
                    pg_id = row[0]
                else:
                    # A conflict never authorizes an identity mutation. Re-read
                    # the winner using the exact complete identity, or the
                    # explicit legacy quarantine scope when identity is absent.
                    if complete_identity:
                        cur.execute(
                            """
                            SELECT id
                              FROM live_trades
                             WHERE strategy_id = %s
                               AND venue = %s
                               AND account_id = %s
                               AND declared_position_mode = %s
                               AND position_mode_source = %s
                               AND nt_position_id = %s
                               AND opening_order_id = %s
                               AND instrument_id = %s
                               AND nt_strategy_id = %s
                               AND status = 'open'
                             ORDER BY id DESC
                             LIMIT 1
                            """,
                            (
                                self._strategy_id,
                                self._venue,
                                account_id,
                                declared_position_mode,
                                position_mode_source,
                                nt_position_id,
                                opening_order_id,
                                instrument_id,
                                nt_strategy_id,
                            ),
                        )
                    else:
                        cur.execute(
                            """
                            SELECT id, nt_position_id
                              FROM live_trades
                             WHERE strategy_id = %s
                               AND venue = %s
                               AND account_id IS NOT DISTINCT FROM %s
                               AND declared_position_mode IS NOT DISTINCT FROM %s
                               AND symbol = %s
                               AND pos_dir = %s
                               AND status = 'open'
                             ORDER BY id DESC
                             LIMIT 1
                            """,
                            (
                                self._strategy_id,
                                self._venue,
                                account_id,
                                declared_position_mode,
                                logical_symbol,
                                pos_dir,
                            ),
                        )
                    existing = cur.fetchone()
                    if existing:
                        existing_id = existing[0]
                        existing_pid = nt_position_id if complete_identity else existing[1]
                        if complete_identity or existing_pid == nt_position_id:
                            pg_id = existing_id
                        else:
                            log.warning(
                                f"[PG] log_trade_open({symbol}): "
                                f"RECONCILE_NEEDED — legacy conflict winner "
                                f"id={existing_id} has "
                                f"nt_position_id={existing_pid!r}, SDK "
                                f"caller has nt_position_id="
                                f"{nt_position_id!r}; immutable identity was not changed"
                            )
                            pg_id = None
            self._conn.commit()
        except Exception as exc:
            log.warning(f"[PG] log_trade_open({symbol}): {exc}")
            try:
                self._conn.rollback()
            except Exception:
                pass
        return pg_id

    def log_trade_close(
        self,
        symbol: str,
        entry_time_ns: int,        # used to identify the row (legacy match)
        exit_price: float,
        exit_time_ns: int,
        exit_reason: str,
        pnl_pct: float,
        nt_position_id: Optional[str] = None,
        # W2-004: NUI-only columns
        pnl_abs: Optional[float] = None,
        hold_bars: Optional[int] = None,
        hold_hours: Optional[float] = None,
        # AL-P1-DATA-004: Exchange-assigned IDs for closing fill
        venue_order_id_close: Optional[str] = None,
        trade_id_close: Optional[str] = None,
        # AL-P3-SCHEMA-001: NT ClientOrderId that closed the position
        closing_order_id: Optional[str] = None,
        # Exact immutable route. A close without every field is quarantined;
        # symbol/time fallbacks are never identity authority.
        account_id: Optional[str] = None,
        declared_position_mode: Optional[str] = None,
        position_mode_source: Optional[str] = None,
        instrument_id: Optional[str] = None,
        nt_strategy_id: Optional[str] = None,
        opening_order_id: Optional[str] = None,
    ) -> None:
        """UPDATE the open live_trades row -> closed.

        The target must match the complete immutable runtime route. PositionIds
        are adapter-scoped and may repeat across accounts or venues, while
        symbol/time matches are not identity. Incomplete legacy rows therefore
        remain open/quarantined for exact event projection or reviewed repair.
        """
        if not self.connected:
            return

        # P7-D-1: same SDK-boundary normalisation as log_trade_open so
        # close-by-(symbol, entry_ts) and close-by-(symbol, NULL-pid)
        # fallbacks match the bare form stored at open. The caller's
        # `symbol` parameter is preserved for log strings.
        logical_symbol = normalize_logical_symbol(symbol)
        if not logical_symbol:
            log.warning(
                f"[PG] log_trade_close({symbol!r}): empty after "
                f"normalisation; refusing to UPDATE without a match key"
            )
            return

        account_id = str(account_id or "").strip()
        declared_position_mode = str(declared_position_mode or "").strip().upper()
        position_mode_source = str(position_mode_source or "").strip()
        instrument_id = str(instrument_id or "").strip()
        nt_strategy_id = str(nt_strategy_id or "").strip()
        nt_position_id = str(nt_position_id or "").strip()
        opening_order_id = str(opening_order_id or "").strip() or None
        if (
            not nt_position_id
            or not account_id
            or declared_position_mode not in {"HEDGING", "NETTING"}
            or position_mode_source != "runner_config"
            or not instrument_id
            or not nt_strategy_id
        ):
            log.warning(
                "[PG] log_trade_close(%s): incomplete immutable route; "
                "refusing symbol/time/PositionId-only close",
                symbol,
            )
            return

        entry_ts = _ns_to_timestamptz(entry_time_ns)
        exit_ts  = _ns_to_timestamptz(exit_time_ns)

        # Compute hold_hours if not provided
        if hold_hours is None:
            try:
                hold_hours = (exit_ts - entry_ts).total_seconds() / 3600.0
            except Exception:
                pass

        try:
            with self._conn.cursor() as cur:
                _close_vals = (
                    exit_price, exit_ts, exit_time_ns, pnl_pct, pnl_abs,
                    hold_bars, hold_hours, exit_reason,
                    venue_order_id_close, trade_id_close, closing_order_id,
                    # T-P2-03: NUMERIC(20,8) companions (exit_price_num, pnl_usdt_num)
                    exit_price, pnl_abs,
                )
                cur.execute(
                    f"""WITH exact_target AS (
                            SELECT min(id) AS id
                            FROM live_trades
                            WHERE strategy_id = %s
                              AND venue = %s
                              AND account_id = %s
                              AND declared_position_mode = %s
                              AND position_mode_source = %s
                              AND instrument_id = %s
                              AND nt_strategy_id = %s
                              AND nt_position_id = %s
                              AND NULLIF(BTRIM(opening_order_id), '') IS NOT NULL
                              AND (%s IS NULL OR opening_order_id = %s)
                              AND status = 'open'
                            HAVING count(*) = 1
                        )
                        UPDATE live_trades SET {_CLOSE_SET}
                        WHERE id = (SELECT id FROM exact_target)""",
                    (
                        self._strategy_id, self._venue, account_id,
                        declared_position_mode, position_mode_source,
                        instrument_id, nt_strategy_id, nt_position_id,
                        opening_order_id, opening_order_id,
                    ) + _close_vals,
                )
            self._conn.commit()
        except Exception as exc:
            log.warning(f"[PG] log_trade_close({symbol}): {exc}")
            try:
                self._conn.rollback()
            except Exception:
                pass

    # ── open-row mark-to-market refresh (C9.6) ────────────────────────────────

    def update_open_upnl(
        self,
        updates: list[Mapping[str, object]],
    ) -> None:
        """Batch-update open live_trades rows with current price + uPnL.

        Every update must carry the complete immutable runtime route. Legacy
        tuples and incomplete mappings are rejected; telemetry is never
        authority to select a same-PositionId row in another account/broker.

        Quantity is intentionally not updated here. `live_trades.qty` is
        venue/reconciliation owned; mark-to-market refresh only updates price
        and uPnL fields.

        Partial failures are logged but do not raise.
        """
        if not self.connected or not updates:
            return
        now_ts = datetime.now(timezone.utc)
        try:
            with self._conn.cursor() as cur:
                for update in updates:
                    if not isinstance(update, Mapping):
                        continue
                    nt_pid = str(update.get("nt_position_id") or "").strip()
                    account_id = str(update.get("account_id") or "").strip()
                    position_mode = str(
                        update.get("declared_position_mode") or "",
                    ).strip().upper()
                    position_mode_source = str(
                        update.get("position_mode_source") or "",
                    ).strip()
                    instrument_id = str(update.get("instrument_id") or "").strip()
                    nt_strategy_id = str(update.get("nt_strategy_id") or "").strip()
                    opening_order_id = str(
                        update.get("opening_order_id") or "",
                    ).strip() or None
                    if (
                        not nt_pid
                        or not account_id
                        or position_mode not in {"HEDGING", "NETTING"}
                        or position_mode_source != "runner_config"
                        or not instrument_id
                        or not nt_strategy_id
                    ):
                        continue
                    current_price = update.get("current_price")
                    upnl_usdt = update.get("upnl_usdt")
                    cur.execute(
                        """
                        WITH exact_target AS (
                            SELECT min(id) AS id
                            FROM live_trades
                            WHERE strategy_id = %s
                              AND venue = %s
                              AND account_id = %s
                              AND declared_position_mode = %s
                              AND position_mode_source = %s
                              AND instrument_id = %s
                              AND nt_strategy_id = %s
                              AND nt_position_id = %s
                              AND NULLIF(BTRIM(opening_order_id), '') IS NOT NULL
                              AND (%s IS NULL OR opening_order_id = %s)
                              AND status = 'open'
                            HAVING count(*) = 1
                        )
                        UPDATE live_trades
                           SET current_price     = %s,
                               upnl_usdt         = %s,
                               current_price_num = %s,
                               upnl_usdt_num     = %s,
                               last_price_ts     = %s
                         WHERE id = (SELECT id FROM exact_target)
                        """,
                        # T-P2-03: current_price/upnl_usdt _num companions (float→numeric).
                        (
                            self._strategy_id,
                            self._venue,
                            account_id,
                            position_mode,
                            position_mode_source,
                            instrument_id,
                            nt_strategy_id,
                            nt_pid,
                            opening_order_id,
                            opening_order_id,
                            current_price,
                            upnl_usdt,
                            current_price,
                            upnl_usdt,
                            now_ts,
                        ),
                    )
            self._conn.commit()
        except Exception as exc:
            log.warning(f"[PG] update_open_upnl: {exc}")
            try:
                self._conn.rollback()
            except Exception:
                pass

    def ensure_open_row_completeness(
        self,
        rows: list[Mapping[str, object]],
    ) -> None:
        """Backfill critical open-row fields for live position truth.

        Guarantees on matched rows:
          - immutable identity fields are never rewritten
          - ``entry_price`` / ``entry_price_num`` follow the current cache aggregate
          - ``qty`` / ``qty_num`` follow the current cache aggregate
          - ``upnl_usdt`` / ``upnl_usdt_num`` are refreshed when caller provides a value

        Matching requires the complete immutable route. Cache aggregation is
        not identity authority and therefore never selects a legacy tuple,
        incomplete row, or same-PositionId row in another broker account.
        """
        if not self.connected or not rows:
            return
        now_ts = datetime.now(timezone.utc)
        try:
            with self._conn.cursor() as cur:
                for row in rows:
                    if not isinstance(row, Mapping):
                        continue
                    nt_pid = str(row.get("nt_position_id") or "").strip()
                    account_id = str(row.get("account_id") or "").strip()
                    position_mode = str(
                        row.get("declared_position_mode") or "",
                    ).strip().upper()
                    position_mode_source = str(
                        row.get("position_mode_source") or "",
                    ).strip()
                    instrument_id = str(row.get("instrument_id") or "").strip()
                    nt_strategy_id = str(row.get("nt_strategy_id") or "").strip()
                    opening_order_id = str(
                        row.get("opening_order_id") or "",
                    ).strip() or None
                    if (
                        not nt_pid
                        or not account_id
                        or position_mode not in {"HEDGING", "NETTING"}
                        or position_mode_source != "runner_config"
                        or not instrument_id
                        or not nt_strategy_id
                    ):
                        continue
                    try:
                        ep = float(row.get("entry_price") or 0.0)
                    except Exception:
                        ep = 0.0
                    try:
                        q = abs(float(row.get("qty") or 0.0))
                    except Exception:
                        q = 0.0
                    upnl = None
                    if row.get("upnl_usdt") is not None:
                        try:
                            upnl = float(row.get("upnl_usdt"))
                        except Exception:
                            upnl = None

                    cur.execute(
                        """
                        WITH exact_target AS (
                            SELECT min(id) AS id
                            FROM live_trades
                            WHERE strategy_id = %s
                              AND venue = %s
                              AND account_id = %s
                              AND declared_position_mode = %s
                              AND position_mode_source = %s
                              AND instrument_id = %s
                              AND nt_strategy_id = %s
                              AND nt_position_id = %s
                              AND NULLIF(BTRIM(opening_order_id), '') IS NOT NULL
                              AND (%s IS NULL OR opening_order_id = %s)
                              AND status = 'open'
                            HAVING count(*) = 1
                        )
                        UPDATE live_trades
                           SET entry_price = CASE
                                   WHEN %s > 0 THEN %s ELSE entry_price END,
                               entry_price_num = CASE
                                   WHEN %s > 0 THEN %s ELSE entry_price_num END,
                               qty = CASE
                                   WHEN %s > 0 THEN %s ELSE qty END,
                               qty_num = CASE
                                   WHEN %s > 0 THEN %s ELSE qty_num END,
                               upnl_usdt = CASE
                                   WHEN %s IS NOT NULL THEN %s ELSE upnl_usdt END,
                               upnl_usdt_num = CASE
                                   WHEN %s IS NOT NULL THEN %s ELSE upnl_usdt_num END,
                               last_price_ts = %s
                         WHERE id = (SELECT id FROM exact_target)
                        """,
                        (
                            self._strategy_id,
                            self._venue,
                            account_id,
                            position_mode,
                            position_mode_source,
                            instrument_id,
                            nt_strategy_id,
                            nt_pid,
                            opening_order_id,
                            opening_order_id,
                            ep, ep,
                            ep, ep,
                            q, q,
                            q, q,
                            upnl, upnl,
                            upnl, upnl,
                            now_ts,
                        ),
                    )
            self._conn.commit()
        except Exception as exc:
            log.warning(f"[PG] ensure_open_row_completeness: {exc}")
            try:
                self._conn.rollback()
            except Exception:
                pass

    # ── order_events ─────────────────────────────────────────────────────────

    def log_order_event(
        self,
        event_type: str,
        client_order_id: str,
        instrument_id: str,
        ts_event_ns: int,
        ts_init_ns: int,
        trader_id: Optional[str] = None,
        venue_order_id: Optional[str] = None,
        account_id: Optional[str] = None,
        side: Optional[str] = None,
        order_type: Optional[str] = None,
        quantity: Optional[float] = None,
        price: Optional[float] = None,
        trigger_price: Optional[float] = None,
        reason: Optional[str] = None,
        last_qty: Optional[float] = None,
        last_px: Optional[float] = None,
        cum_qty: Optional[float] = None,
        avg_px: Optional[float] = None,
        commission: Optional[float] = None,
        liquidity_side: Optional[str] = None,
        reconciliation: bool = False,
        tags: Optional[list] = None,
    ) -> None:
        """INSERT a row into order_events. Silent no-op if not connected.

        NUIBridgeActor handles PG persistence for order events via MessageBus;
        this method is provided for strategies that want direct PG writes from
        within the OrderLifecycleMixin without going through the actor pipeline
        (e.g. dry-run mode, integration tests, or actor-less deployments).

        I-4 H1: ``tags`` is the NT order's tag list (e.g. ``["safety",
        "hard_floor"]``); when non-empty it is written to ``order_events.tags``
        so the Failed Entries panel can badge protective/exit orders. An empty
        list is treated as absent (→ NULL), matching the bridge writer's
        ``order.tags``-coercion so the two writers store identical values for the
        same input. The tags column is referenced only when tags are present, so
        the common ``tags`` unset call keeps working on the pre-migration schema;
        and if the tags INSERT fails (e.g. the column is not applied yet) the
        write is retried WITHOUT tags so the order-event row is never dropped.
        """
        if not self.connected:
            return

        base_params = (
            event_type, trader_id, self._strategy_id, instrument_id,
            client_order_id, venue_order_id, account_id,
            side, order_type, quantity, price, trigger_price, reason,
            last_qty, last_px, cum_qty, avg_px, commission,
            liquidity_side, reconciliation, ts_event_ns, ts_init_ns,
        )
        want_tags = bool(tags)  # empty list / None → historical no-tags INSERT

        def _do_insert(with_tags: bool) -> None:
            cols_tail = ", tags" if with_tags else ""
            vals_tail = ", %s" if with_tags else ""
            params = base_params + (list(tags),) if with_tags else base_params
            with self._conn.cursor() as cur:
                cur.execute(
                    f"""
                    INSERT INTO order_events (
                        event_type, trader_id, strategy_id, instrument_id,
                        client_order_id, venue_order_id, account_id,
                        side, order_type, quantity, price, trigger_price, reason,
                        last_qty, last_px, cum_qty, avg_px, commission,
                        liquidity_side, reconciliation, ts_event, ts_init{cols_tail}
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s{vals_tail}
                    )
                    """,
                    params,
                )
            self._conn.commit()

        try:
            _do_insert(want_tags)
        except Exception as exc:
            try:
                self._conn.rollback()
            except Exception:
                pass
            # I-4 H1: never drop the row only when the apply-gated tags column is
            # genuinely absent. Do not strip tags and retry on transient errors:
            # that can duplicate rows or hide write-path failures.
            if want_tags and getattr(exc, "pgcode", None) == "42703":
                try:
                    _do_insert(False)
                    return
                except Exception as exc2:
                    exc = exc2
                    try:
                        self._conn.rollback()
                    except Exception:
                        pass
            log.warning(
                "[PG] log_order_event(%s, %s): %s | strategy_id=%s"
                " error_code=ORDER_EVENT_INSERT_FAIL severity=WARNING",
                event_type, client_order_id, exc, self._strategy_id,
            )

    def record_order_fill_evidence(self, **evidence) -> bool:
        """Use this writer's existing connection for protected fill evidence."""
        if not self.connected:
            return False
        return record_order_fill_evidence(
            self._conn, strategy_id=self._strategy_id, **evidence
        )

    # ── regime_log ────────────────────────────────────────────────────────────

    def log_regime(
        self,
        regime_state: str,
        long_mult: float,
        short_mult: float,
    ) -> None:
        """INSERT a regime transition into events(category='regime').

        Plan 14 S3: regime_state→type, long_mult/short_mult→payload (14b §8).
        events.ts is omitted → DEFAULT now(), matching the old regime_log.ts
        (TIMESTAMPTZ NOT NULL DEFAULT now()) the regime readers order/return by.
        """
        if not self.connected:
            return

        try:
            with self._conn.cursor() as cur:
                # Plan 14 S3: regime_log → events(category='regime'); state→type,
                # long_mult/short_mult into payload (14b §8).
                cur.execute(
                    """
                    INSERT INTO events (category, type, strategy_id, payload)
                    VALUES ('regime', %s, %s, %s::jsonb)
                    """,
                    (regime_state, self._strategy_id,
                     json.dumps({"long_mult": long_mult, "short_mult": short_mult})),
                )
            self._conn.commit()
        except Exception as exc:
            log.warning(f"[PG] log_regime({regime_state}): {exc}")
            try:
                self._conn.rollback()
            except Exception:
                pass
