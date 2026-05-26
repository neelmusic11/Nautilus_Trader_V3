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

import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

try:
    import psycopg2
    _PSYCOPG2_AVAILABLE = True
except ImportError:
    _PSYCOPG2_AVAILABLE = False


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


def _ns_to_timestamptz(ts_ns: int) -> datetime:
    """Convert unix nanoseconds to UTC-aware datetime."""
    return datetime.fromtimestamp(ts_ns / 1e9, tz=timezone.utc)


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

        side = "buy" if direction == "long" else "sell"
        pos_dir = 1 if direction == "long" else -1
        entry_ts = _ns_to_timestamptz(entry_time_ns)

        # Compute stake_amount if not provided
        if stake_amount is None and qty and entry_price:
            stake_amount = float(qty) * float(entry_price)

        pg_id = None
        try:
            with self._conn.cursor() as cur:
                if nt_position_id:
                    lock_key = f"{self._strategy_id}:{nt_position_id}"
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (lock_key,))
                    cur.execute(
                        """
                        SELECT id
                        FROM live_trades
                        WHERE strategy_id = %s
                          AND nt_position_id = %s
                          AND status = 'open'
                        ORDER BY id DESC
                        LIMIT 1
                        """,
                        (self._strategy_id, nt_position_id),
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
                # (postgres/init/36_live_trades_unique_open.sql) raises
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
                         opening_order_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'open',
                            %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (strategy_id, symbol, pos_dir)
                        WHERE status = 'open'
                    DO NOTHING
                    RETURNING id
                    """,
                    (
                        self._strategy_id, symbol, self._venue,
                        side, pos_dir, entry_price, qty, entry_ts,
                        entry_time_ns,
                        nt_position_id,
                        direction, entry_tag, stake_amount, reason, fee_pct,
                        venue_order_id, trade_id, opening_order_id,
                    ),
                )
                row = cur.fetchone()
                if row:
                    pg_id = row[0]
                else:
                    # Conflict fired — bridge (or a sibling fill on a
                    # weird race) inserted first. Re-query for the id
                    # of the row PG kept, so the strategy still gets a
                    # usable trade_row_id.
                    cur.execute(
                        """
                        SELECT id
                        FROM live_trades
                        WHERE strategy_id = %s
                          AND symbol = %s
                          AND pos_dir = %s
                          AND status = 'open'
                        ORDER BY id DESC
                        LIMIT 1
                        """,
                        (self._strategy_id, symbol, pos_dir),
                    )
                    existing = cur.fetchone()
                    if existing:
                        pg_id = existing[0]
                        log.info(
                            f"[PG] log_trade_open({symbol}): race recovered "
                            f"via ON CONFLICT — returning existing id={pg_id} "
                            f"(bridge or sibling fill inserted first)"
                        )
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
    ) -> None:
        """UPDATE the open live_trades row -> closed.

        Matching strategy:
          1. If ``nt_position_id`` supplied, try ID-match first
             (unambiguous -- a strategy never reuses a PositionId).
          2. If ID-match affects 0 rows (pre-migration NULL row), fall
             back to the legacy ``(strategy_id, symbol, entry_ts)`` match
             so those rows still drain on natural close.
          3. If no ID supplied, go straight to legacy match.
        """
        if not self.connected:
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
                rowcount = 0
                _close_vals = (
                    exit_price, exit_ts, exit_time_ns, pnl_pct, pnl_abs,
                    hold_bars, hold_hours, exit_reason,
                    venue_order_id_close, trade_id_close, closing_order_id,
                )
                if nt_position_id:
                    cur.execute(
                        f"UPDATE live_trades SET {_CLOSE_SET} WHERE strategy_id = %s AND nt_position_id = %s AND status = 'open'",
                        _close_vals + (self._strategy_id, nt_position_id),
                    )
                    rowcount = cur.rowcount or 0
                if rowcount == 0:
                    cur.execute(
                        f"UPDATE live_trades SET {_CLOSE_SET} WHERE strategy_id = %s AND symbol = %s AND entry_ts = %s AND status = 'open'",
                        _close_vals + (self._strategy_id, symbol, entry_ts),
                    )
                    rowcount = cur.rowcount or 0
                if rowcount == 0 and not nt_position_id:
                    cur.execute(
                        "SELECT COUNT(*) FROM live_trades WHERE strategy_id = %s AND symbol = %s AND status = 'open' AND nt_position_id IS NULL",
                        (self._strategy_id, symbol),
                    )
                    row = cur.fetchone()
                    if row and int(row[0]) == 1:
                        cur.execute(
                            f"UPDATE live_trades SET {_CLOSE_SET} WHERE strategy_id = %s AND symbol = %s AND status = 'open' AND nt_position_id IS NULL",
                            _close_vals + (self._strategy_id, symbol),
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
        updates: list[tuple[str, float, float, str, str]],
    ) -> None:
        """Batch-update open live_trades rows with current price + uPnL.

        ``updates`` is a list of tuples:
            (nt_position_id, current_price, upnl_usdt, symbol, side)

        Primary match: (strategy_id, nt_position_id). Fallback: if the primary
        affects 0 rows AND there is exactly one NULL-pid open row for
        (strategy_id, symbol, side), backfill that row's nt_position_id and
        update it. This drains pre-C9.7 rows on first heartbeat after restart
        without spoofing duplicates.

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
                for nt_pid, current_price, upnl_usdt, symbol, side in updates:
                    if not nt_pid:
                        continue
                    # Normalize caller's side to PG's order-side convention.
                    s = (side or "").lower()
                    pg_side = "buy" if s in ("long", "buy") else "sell"
                    pos_dir = 1 if pg_side == "buy" else -1
                    cur.execute(
                        """
                        UPDATE live_trades
                           SET current_price = %s,
                               upnl_usdt     = %s,
                               last_price_ts = %s
                         WHERE strategy_id    = %s
                           AND nt_position_id = %s
                           AND status         = 'open'
                        """,
                        (current_price, upnl_usdt, now_ts,
                         self._strategy_id, nt_pid),
                    )
                    if cur.rowcount > 0:
                        continue
                    # Legacy NULL-pid backfill: only when there's exactly one
                    # candidate row so we never spoof the wrong duplicate.
                    cur.execute(
                        """
                        SELECT COUNT(*) FROM live_trades
                         WHERE strategy_id    = %s
                           AND symbol         = %s
                           AND pos_dir        = %s
                           AND status         = 'open'
                           AND nt_position_id IS NULL
                        """,
                        (self._strategy_id, symbol, pos_dir),
                    )
                    row = cur.fetchone()
                    if not row or int(row[0]) != 1:
                        continue
                    cur.execute(
                        """
                        UPDATE live_trades
                           SET nt_position_id = %s,
                               current_price  = %s,
                               upnl_usdt      = %s,
                               last_price_ts  = %s
                         WHERE strategy_id    = %s
                           AND symbol         = %s
                           AND pos_dir        = %s
                           AND status         = 'open'
                           AND nt_position_id IS NULL
                        """,
                        (nt_pid, current_price, upnl_usdt, now_ts,
                         self._strategy_id, symbol, pos_dir),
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
        rows: list[tuple[str, str, str, float, float, float | None]],
    ) -> None:
        """Backfill critical open-row fields for live position truth.

        Row tuple shape:
            (nt_position_id, symbol, direction, entry_price, qty, upnl_usdt)

        Guarantees on matched rows:
          - ``direction`` / ``side`` / ``pos_dir`` are normalized
          - ``entry_price`` is filled when missing/zero
          - ``qty`` is filled when missing
          - ``upnl_usdt`` is set when caller provides a value and DB is NULL

        Matching strategy:
          1) by ``(strategy_id, nt_position_id, status='open')``
          2) fallback (legacy NULL-pid rows): exactly one open row for
             ``(strategy_id, symbol, pos_dir, nt_position_id IS NULL)``
        """
        if not self.connected or not rows:
            return
        now_ts = datetime.now(timezone.utc)
        try:
            with self._conn.cursor() as cur:
                for nt_pid, symbol, direction, entry_price, qty, upnl_usdt in rows:
                    sym = str(symbol or "").upper().strip()
                    if not sym:
                        continue
                    d = str(direction or "").lower().strip()
                    if d in ("buy", "long"):
                        norm_dir = "long"
                        pg_side = "buy"
                        pos_dir = 1
                    elif d in ("sell", "short"):
                        norm_dir = "short"
                        pg_side = "sell"
                        pos_dir = -1
                    else:
                        continue
                    try:
                        ep = float(entry_price)
                    except Exception:
                        ep = 0.0
                    try:
                        q = abs(float(qty))
                    except Exception:
                        q = 0.0
                    upnl = None
                    if upnl_usdt is not None:
                        try:
                            upnl = float(upnl_usdt)
                        except Exception:
                            upnl = None

                    if nt_pid:
                        cur.execute(
                            """
                            UPDATE live_trades
                               SET direction = COALESCE(NULLIF(direction, ''), %s),
                                   side      = COALESCE(NULLIF(side, ''), %s),
                                   pos_dir   = COALESCE(pos_dir, %s),
                                   entry_price = CASE
                                       WHEN COALESCE(entry_price, 0) <= 0 AND %s > 0
                                       THEN %s ELSE entry_price END,
                                   qty = CASE
                                       WHEN COALESCE(qty, 0) <= 0 AND %s > 0
                                       THEN %s ELSE qty END,
                                   upnl_usdt = CASE
                                       WHEN upnl_usdt IS NULL AND %s IS NOT NULL
                                       THEN %s ELSE upnl_usdt END,
                                   last_price_ts = %s
                             WHERE strategy_id    = %s
                               AND nt_position_id = %s
                               AND status         = 'open'
                            """,
                            (
                                norm_dir, pg_side, pos_dir,
                                ep, ep,
                                q, q,
                                upnl, upnl,
                                now_ts,
                                self._strategy_id, nt_pid,
                            ),
                        )
                        if cur.rowcount > 0:
                            continue

                    cur.execute(
                        """
                        SELECT COUNT(*) FROM live_trades
                         WHERE strategy_id    = %s
                           AND symbol         = %s
                           AND pos_dir        = %s
                           AND status         = 'open'
                           AND nt_position_id IS NULL
                        """,
                        (self._strategy_id, sym, pos_dir),
                    )
                    row = cur.fetchone()
                    if not row or int(row[0]) != 1:
                        continue
                    cur.execute(
                        """
                        UPDATE live_trades
                           SET nt_position_id = %s,
                               direction = COALESCE(NULLIF(direction, ''), %s),
                               side      = COALESCE(NULLIF(side, ''), %s),
                               pos_dir   = COALESCE(pos_dir, %s),
                               entry_price = CASE
                                   WHEN COALESCE(entry_price, 0) <= 0 AND %s > 0
                                   THEN %s ELSE entry_price END,
                               qty = CASE
                                   WHEN COALESCE(qty, 0) <= 0 AND %s > 0
                                   THEN %s ELSE qty END,
                               upnl_usdt = CASE
                                   WHEN upnl_usdt IS NULL AND %s IS NOT NULL
                                   THEN %s ELSE upnl_usdt END,
                               last_price_ts = %s
                         WHERE strategy_id    = %s
                           AND symbol         = %s
                           AND pos_dir        = %s
                           AND status         = 'open'
                           AND nt_position_id IS NULL
                        """,
                        (
                            nt_pid or None,
                            norm_dir, pg_side, pos_dir,
                            ep, ep,
                            q, q,
                            upnl, upnl,
                            now_ts,
                            self._strategy_id, sym, pos_dir,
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
    ) -> None:
        """INSERT a row into order_events. Silent no-op if not connected.

        NUIBridgeActor handles PG persistence for order events via MessageBus;
        this method is provided for strategies that want direct PG writes from
        within the OrderLifecycleMixin without going through the actor pipeline
        (e.g. dry-run mode, integration tests, or actor-less deployments).
        """
        if not self.connected:
            return
        try:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO order_events (
                        event_type, trader_id, strategy_id, instrument_id,
                        client_order_id, venue_order_id, account_id,
                        side, order_type, quantity, price, trigger_price, reason,
                        last_qty, last_px, cum_qty, avg_px, commission,
                        liquidity_side, reconciliation, ts_event, ts_init
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s
                    )
                    """,
                    (
                        event_type, trader_id, self._strategy_id, instrument_id,
                        client_order_id, venue_order_id, account_id,
                        side, order_type, quantity, price, trigger_price, reason,
                        last_qty, last_px, cum_qty, avg_px, commission,
                        liquidity_side, reconciliation, ts_event_ns, ts_init_ns,
                    ),
                )
            self._conn.commit()
        except Exception as exc:
            log.warning(
                "[PG] log_order_event(%s, %s): %s | strategy_id=%s"
                " error_code=ORDER_EVENT_INSERT_FAIL severity=WARNING",
                event_type, client_order_id, exc, self._strategy_id,
            )
            try:
                self._conn.rollback()
            except Exception:
                pass

    # ── regime_log ────────────────────────────────────────────────────────────

    def log_regime(
        self,
        regime_state: str,
        long_mult: float,
        short_mult: float,
    ) -> None:
        """INSERT a regime transition row into regime_log."""
        if not self.connected:
            return

        try:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO regime_log
                        (strategy_id, state, long_mult, short_mult)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (self._strategy_id, regime_state, long_mult, short_mult),
                )
            self._conn.commit()
        except Exception as exc:
            log.warning(f"[PG] log_regime({regime_state}): {exc}")
            try:
                self._conn.rollback()
            except Exception:
                pass
