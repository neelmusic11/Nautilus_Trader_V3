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
                        if opening_order_id:
                            cur.execute(
                                """
                                UPDATE live_trades
                                   SET opening_order_id = COALESCE(
                                           NULLIF(opening_order_id, ''),
                                           %s
                                       )
                                 WHERE strategy_id = %s
                                   AND nt_position_id = %s
                                   AND status = 'open'
                                   AND (
                                       opening_order_id IS NULL
                                       OR opening_order_id = ''
                                   )
                                """,
                                (
                                    opening_order_id,
                                    self._strategy_id,
                                    nt_position_id,
                                ),
                            )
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
                         opening_order_id,
                         entry_price_num, qty_num, stake_amount_num)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'open',
                            %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s)
                    ON CONFLICT (strategy_id, symbol, pos_dir)
                        WHERE status = 'open'
                    DO NOTHING
                    RETURNING id
                    """,
                    (
                        self._strategy_id, logical_symbol, self._venue,
                        side, pos_dir, entry_price, qty, entry_ts,
                        entry_time_ns,
                        nt_position_id,
                        direction, entry_tag, stake_amount, reason, fee_pct,
                        venue_order_id, trade_id, opening_order_id,
                        # T-P2-03: NUMERIC(20,8) companions — same values, PG
                        # assignment-casts float→numeric(20,8) on insert.
                        entry_price, qty, stake_amount,
                    ),
                )
                row = cur.fetchone()
                if row:
                    pg_id = row[0]
                else:
                    # Conflict fired — bridge (or a sibling fill on a
                    # weird race) inserted first. Re-query for the id AND
                    # nt_position_id of the row PG kept, then reconcile.
                    # Returning the row id blindly can hand the SDK caller
                    # someone else's pid, which then makes later
                    # log_trade_close UPDATE by SDK-pid match 0 rows. See
                    # test_log_trade_open_race_recovery_* for the contract:
                    #   - NULL pid + SDK has pid    → UPDATE pid to SDK's
                    #   - both NULL                 → return id (no pid yet)
                    #   - pid matches SDK's         → return id (no-op)
                    #   - SDK pid None, existing pid populated → return id
                    #     (legacy caller; row has a pid from another writer)
                    #   - pid populated and differs → RECONCILE_NEEDED;
                    #     return None so caller does not capture a
                    #     mismatched trade_row_id.
                    cur.execute(
                        """
                        SELECT id, nt_position_id
                        FROM live_trades
                        WHERE strategy_id = %s
                          AND symbol = %s
                          AND pos_dir = %s
                          AND status = 'open'
                        ORDER BY id DESC
                        LIMIT 1
                        """,
                        (self._strategy_id, logical_symbol, pos_dir),
                    )
                    existing = cur.fetchone()
                    if existing:
                        existing_id, existing_pid = existing[0], existing[1]
                        if existing_pid is None and nt_position_id:
                            # NULL pid + SDK has pid → backfill the row's
                            # pid before adopting it. Race-recovery UPDATE
                            # must also gate `status = 'open'` so a row
                            # that closed between SELECT and UPDATE is not
                            # silently pid-poisoned (then mismatching the
                            # close path later). Assign pg_id only AFTER
                            # the UPDATE succeeds — if it raises, the outer
                            # except rolls back and pg_id stays None so
                            # the caller does not capture an unreconciled
                            # row id. Additionally guard rowcount=0 so the
                            # SDK does not return a closed row's id (the
                            # row closed between SELECT and UPDATE — narrow
                            # race window but possible under hard-stop hits
                            # on tight spreads). See
                            # test_log_trade_open_race_recovery_rowcount_zero_returns_none.
                            cur.execute(
                                """
                                UPDATE live_trades
                                   SET nt_position_id = %s
                                 WHERE id = %s
                                   AND status = 'open'
                                """,
                                (nt_position_id, existing_id),
                            )
                            if cur.rowcount == 0:
                                log.warning(
                                    f"[PG] log_trade_open({symbol}): race "
                                    f"recovery UPDATE matched 0 rows — "
                                    f"existing row id={existing_id} likely "
                                    f"closed between SELECT and UPDATE. "
                                    f"Returning None so caller does not "
                                    f"capture a closed row's id"
                                )
                                pg_id = None
                            else:
                                pg_id = existing_id
                                log.info(
                                    f"[PG] log_trade_open({symbol}): race "
                                    f"recovered via ON CONFLICT — adopted "
                                    f"id={pg_id}, backfilled "
                                    f"nt_position_id={nt_position_id!r}"
                                )
                        elif existing_pid is None and nt_position_id is None:
                            # Both NULL — legacy non-pid caller, no prior
                            # writer recorded a pid yet. Safe to adopt.
                            pg_id = existing_id
                            log.info(
                                f"[PG] log_trade_open({symbol}): race "
                                f"recovered via ON CONFLICT — returning "
                                f"existing id={pg_id} (both pids NULL)"
                            )
                        elif existing_pid == nt_position_id:
                            # Pids match — idempotent retry or same-pid race.
                            pg_id = existing_id
                            log.info(
                                f"[PG] log_trade_open({symbol}): race "
                                f"recovered via ON CONFLICT — returning "
                                f"existing id={pg_id} "
                                f"(nt_position_id={existing_pid!r} matches)"
                            )
                        elif nt_position_id is None:
                            # SDK caller has no pid; existing row has one
                            # from another writer. Caller chain currently
                            # discards the return (see record_open in
                            # strategies/shared/trade_logging.py) so the
                            # mismatch is observable only via this log.
                            pg_id = existing_id
                            log.info(
                                f"[PG] log_trade_open({symbol}): race "
                                f"recovered via ON CONFLICT — returning "
                                f"existing id={pg_id}, existing row has "
                                f"nt_position_id={existing_pid!r}; SDK "
                                f"caller passed no pid (legacy path)"
                            )
                        else:
                            # Pids populated on both sides AND they differ.
                            # Refuse to hand the caller a mismatched id.
                            log.warning(
                                f"[PG] log_trade_open({symbol}): "
                                f"RECONCILE_NEEDED — ON CONFLICT winner "
                                f"id={existing_id} has "
                                f"nt_position_id={existing_pid!r}, SDK "
                                f"caller has nt_position_id="
                                f"{nt_position_id!r}; returning None so "
                                f"caller does not capture a mismatched "
                                f"trade_row_id"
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
                    # T-P2-03: NUMERIC(20,8) companions (exit_price_num, pnl_usdt_num)
                    exit_price, pnl_abs,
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
                        _close_vals + (self._strategy_id, logical_symbol, entry_ts),
                    )
                    rowcount = cur.rowcount or 0
                if rowcount == 0 and not nt_position_id:
                    cur.execute(
                        "SELECT COUNT(*) FROM live_trades WHERE strategy_id = %s AND symbol = %s AND status = 'open' AND nt_position_id IS NULL",
                        (self._strategy_id, logical_symbol),
                    )
                    row = cur.fetchone()
                    if row and int(row[0]) == 1:
                        cur.execute(
                            f"UPDATE live_trades SET {_CLOSE_SET} WHERE strategy_id = %s AND symbol = %s AND status = 'open' AND nt_position_id IS NULL",
                            _close_vals + (self._strategy_id, logical_symbol),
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
                    # P7-D-1: SDK-boundary symbol normalisation so the
                    # NULL-pid backfill SELECT/UPDATE matches the bare form
                    # stored at open. Use distinct name `logical_symbol`
                    # (per R1 F9) to avoid silently mutating loop-state
                    # should the primary UPDATE later grow a symbol clause.
                    logical_symbol = normalize_logical_symbol(symbol)
                    if not logical_symbol:
                        # Per R2-F4: warn loudly on first occurrence per
                        # broken-symbol value, then suppress for the rest
                        # of the writer's lifetime so we don't spam the
                        # heartbeat log. Operators see the row stop
                        # updating; this is their grep-target.
                        key = repr(symbol)
                        if key not in self._warned_empty_symbols:
                            self._warned_empty_symbols.add(key)
                            log.warning(
                                f"[PG] update_open_upnl: row with "
                                f"symbol={symbol!r} normalises to empty; "
                                f"dropping every heartbeat for this row "
                                f"until restart"
                            )
                        continue
                    # Normalize caller's side to PG's order-side convention.
                    s = (side or "").lower()
                    pg_side = "buy" if s in ("long", "buy") else "sell"
                    pos_dir = 1 if pg_side == "buy" else -1
                    cur.execute(
                        """
                        UPDATE live_trades
                           SET current_price     = %s,
                               upnl_usdt         = %s,
                               current_price_num = %s,
                               upnl_usdt_num     = %s,
                               last_price_ts     = %s
                         WHERE strategy_id    = %s
                           AND nt_position_id = %s
                           AND status         = 'open'
                        """,
                        # T-P2-03: current_price/upnl_usdt _num companions (float→numeric).
                        (current_price, upnl_usdt, current_price, upnl_usdt, now_ts,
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
                        (self._strategy_id, logical_symbol, pos_dir),
                    )
                    row = cur.fetchone()
                    if not row or int(row[0]) != 1:
                        continue
                    cur.execute(
                        """
                        UPDATE live_trades
                           SET nt_position_id    = %s,
                               current_price     = %s,
                               upnl_usdt         = %s,
                               current_price_num = %s,
                               upnl_usdt_num     = %s,
                               last_price_ts     = %s
                         WHERE strategy_id    = %s
                           AND symbol         = %s
                           AND pos_dir        = %s
                           AND status         = 'open'
                           AND nt_position_id IS NULL
                        """,
                        # T-P2-03: current_price/upnl_usdt _num companions.
                        (nt_pid, current_price, upnl_usdt, current_price, upnl_usdt, now_ts,
                         self._strategy_id, logical_symbol, pos_dir),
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
          - ``entry_price`` / ``entry_price_num`` follow the current cache aggregate
          - ``qty`` / ``qty_num`` follow the current cache aggregate
          - ``upnl_usdt`` / ``upnl_usdt_num`` are refreshed when caller provides a value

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
                    # P7-D-1: SDK-boundary normalisation. Was previously
                    # half-baked at `.upper().strip()` only — which kept
                    # the `-PERP`/`USDT` suffix and 1000-prefix intact, so
                    # the legacy NULL-pid fallback SELECT could not match
                    # bare-form rows written by log_trade_open.
                    sym = normalize_logical_symbol(symbol)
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
                             WHERE strategy_id    = %s
                               AND nt_position_id = %s
                               AND status         = 'open'
                            """,
                            (
                                norm_dir, pg_side, pos_dir,
                                ep, ep,
                                ep, ep,
                                q, q,
                                q, q,
                                upnl, upnl,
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
                            ep, ep,
                            q, q,
                            q, q,
                            upnl, upnl,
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
