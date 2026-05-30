"""
NT-AUDIT-P2-002 extraction #6 — PostgreSQL connection manager and health probes.

Extracted from manager.py to reduce monolith size. Contains:
  - _PGConnManager class (thread-safe connection pool with SELECT 1 probe)
  - _init_pg_conn() factory function
  - _probe_pg() health probe for /api/v1/admin/health
  - _probe_sqlite() health probe
  - _fetch_realized_pnl_30d() PG query helper
"""
# A3.T3: import-tolerance-allowlist:manager-sibling-fallbacks — db + pool-watchdog sibling imports


import os
import logging
from contextlib import contextmanager
from pathlib import Path

try:
    import psycopg2
    import psycopg2.extras
    import psycopg2.pool
    _PSYCOPG2_AVAILABLE = True
except ImportError:  # OK: import-tolerance:optional-postgres-driver
    _PSYCOPG2_AVAILABLE = False

# A3.T3: post-PR-#22 package topology is canonical; bare fallback removed.
from .db import get_db, _compute_realized_pnl_from_fills  # type: ignore

log = logging.getLogger("nautilus_ui")


class _PGConnManager:
    """Thread-safe PostgreSQL connection manager using a threaded pool.

    INT-013B: pool sized for ~25 concurrent REST handlers + background threads
    (default 32, was 8). Every checkout sets a per-session statement_timeout
    and lock_timeout so a stuck query cannot hold a pool slot indefinitely.
    A watchdog thread monitors usage and emits diagnostics + auto-recreates
    the pool when saturation persists.
    """

    # INT-013B per-session safety net — applied on every checkout. Values are
    # intentionally tighter than the role-level defaults from INT-013A so the
    # manager enforces its own ceiling even if cluster config drifts.
    _SESSION_STATEMENT_TIMEOUT_MS = 60_000   # 60 s
    _SESSION_LOCK_TIMEOUT_MS      = 5_000    # 5 s

    def __init__(self, dsn: str, pool=None):
        self._dsn = dsn
        self._max = int(os.environ.get("NAUTILUS_UI_PG_POOL_MAX", "32"))
        self._min = max(1, min(self._max, int(os.environ.get("NAUTILUS_UI_PG_POOL_MIN", "2"))))
        self._pool = pool if pool is not None else psycopg2.pool.ThreadedConnectionPool(
            self._min,
            self._max,
            dsn,
        )
        # Watchdog state (read by /api/v1/admin/pool-stats and the SSE alert)
        self._high_water_streak = 0     # consecutive WARN-level checks
        self._critical_streak   = 0     # consecutive CRITICAL-level checks
        self._last_recreate_ts: float = 0.0

    @contextmanager
    def connection(self):
        pool = self._pool          # capture before any recreate() can fire (DP-18)
        conn = self._probe_or_reconnect(pool.getconn())
        try:
            if hasattr(conn, "autocommit"):
                conn.autocommit = False
            # INT-013B: enforce per-session timeouts on every checkout. If the
            # cluster-level role config (INT-013A) is missing, this still
            # caps blast radius. Wrapped in try/except so a transient set
            # failure can't kill the request.
            try:
                with conn.cursor() as _cur:
                    _cur.execute(
                        f"SET statement_timeout = {self._SESSION_STATEMENT_TIMEOUT_MS}; "
                        f"SET lock_timeout = {self._SESSION_LOCK_TIMEOUT_MS}"
                    )
                conn.rollback()  # close the implicit txn opened by SET
            except Exception as exc:
                log.debug(f"[pool] SET timeouts failed (non-fatal): {exc}")
            yield conn
        finally:
            if hasattr(conn, "rollback"):
                try:
                    conn.rollback()
                except Exception:
                    pass
            pool.putconn(conn)     # same pool object, guaranteed consistent

    def _probe_or_reconnect(self, conn):
        """
        Validate a checked-out pool connection with `SELECT 1`. If the probe
        fails (PG bounce, idle-timeout, dropped TCP), discard the dead conn
        with putconn(close=True) and fetch a fresh one from the pool.
        Mirrors nautilus_ui/manager/pg_trades.py:_get_conn() reconnect pattern.

        One retry only — if the second checkout's probe also fails the caller
        gets the bad connection and the underlying error surfaces normally.
        """
        try:
            cur = conn.cursor()
            try:
                cur.execute("SELECT 1")
            finally:
                try:
                    cur.close()
                except Exception:
                    pass
            # Clear the implicit transaction opened by SELECT 1 so that
            # callers can safely call conn.autocommit = ... or set_session().
            conn.rollback()
            return conn
        except Exception:
            try:
                self._pool.putconn(conn, close=True)
            except Exception:
                pass
            return self._pool.getconn()

    def close(self) -> None:
        self._pool.closeall()

    # ── INT-013B watchdog hooks ────────────────────────────────────────────
    def stats(self) -> dict:
        """Return current pool occupancy. Safe to call from any thread.
        ThreadedConnectionPool exposes _used (dict of in-use conns) and
        _pool (deque of idle conns); we use len() of each.
        """
        try:
            in_use = len(getattr(self._pool, "_used", {}) or {})
            idle   = len(getattr(self._pool, "_pool", []) or [])
        except Exception:
            in_use, idle = 0, 0
        return {
            "in_use":         in_use,
            "idle":           idle,
            "total":          in_use + idle,
            "max":            self._max,
            "min":            self._min,
            "saturation":     (in_use / self._max) if self._max else 0.0,
            "last_recreate_ts": self._last_recreate_ts,
        }

    def recreate(self, drain_timeout_s: float = 10.0) -> None:
        """Tear down and recreate the pool. Called by the watchdog when
        saturation exceeds the critical threshold for too long, on the
        assumption that an undetected leak is otherwise permanent.

        INT-013-FOLLOWUP-3 (C-5): drain-then-close. Pre-fix this called
        ``closeall()`` immediately, invalidating in-flight handlers' conns
        mid-query and causing a thundering herd of HTTP 500s precisely when
        the system was busiest. Now: re-read env (in case operator bumped
        NAUTILUS_UI_PG_POOL_MAX), construct a fresh pool, and only then
        close the old one — giving in-flight handlers up to drain_timeout_s
        to return their conns naturally.

        Operators tuning the pool: set NAUTILUS_UI_PG_POOL_MAX, then either
        wait for the next saturation-triggered recreate, or call this method
        directly via an admin endpoint.
        """
        import time as _t
        # INT-013-FOLLOWUP-3 + C-6: re-read env so a tunable bump takes
        # effect on the next recreate without a manager restart.
        new_max = int(os.environ.get("NAUTILUS_UI_PG_POOL_MAX", str(self._max)))
        new_min = max(1, min(new_max, int(os.environ.get("NAUTILUS_UI_PG_POOL_MIN", str(self._min)))))
        log.warning(
            "[pool-watchdog] saturation persisted >threshold — recreating pool "
            f"(min={new_min} max={new_max}, was min={self._min} max={self._max}); "
            f"draining up to {drain_timeout_s:.1f}s for in-flight handlers"
        )
        # Build the replacement BEFORE tearing down the old one, so
        # incoming handlers can be served by either pool.
        old_pool = self._pool
        new_pool = psycopg2.pool.ThreadedConnectionPool(new_min, new_max, self._dsn)
        self._pool = new_pool
        self._min = new_min
        self._max = new_max
        # Wait for the old pool's checkouts to drain (best-effort). We
        # don't have a per-pool wait primitive, so poll _used.
        deadline = _t.time() + drain_timeout_s
        while _t.time() < deadline:
            in_use = len(getattr(old_pool, "_used", {}) or {})
            if in_use == 0:
                break
            _t.sleep(0.5)
        try:
            old_pool.closeall()
        except Exception as exc:
            log.warning(f"[pool-watchdog] old-pool closeall failed (continuing): {exc}")
        self._last_recreate_ts = _t.time()
        self._high_water_streak = 0
        self._critical_streak = 0


def _start_pool_watchdog(pg_conn, broadcast_sse_fn=None) -> None:
    """INT-013B: background thread that monitors pool saturation.

    Thresholds:
      saturation > 0.7 for any tick → log WARN
      saturation > 0.9 for 3 consecutive ticks (90 s) → log ERROR + SSE pool_alert
      saturation > 0.95 for 5 consecutive ticks (150 s) → recreate pool

    Args:
        pg_conn: the _PGConnManager instance to monitor.
        broadcast_sse_fn: optional callable for SSE broadcast (manager.py
            wires this to _broadcast_sse). Called as fn(event_type, payload).
    """
    import threading
    import time

    if pg_conn is None:
        return

    def _loop():
        period_s = 30.0
        warn_thresh, crit_thresh, fatal_thresh = 0.7, 0.9, 0.95
        crit_streak_target  = 3   # 3 × 30 s = 90 s sustained
        fatal_streak_target = 5   # 5 × 30 s = 150 s sustained
        was_alerted = False
        while True:
            try:
                time.sleep(period_s)
                s = pg_conn.stats()
                sat = s["saturation"]
                if sat > fatal_thresh:
                    pg_conn._critical_streak += 1
                    pg_conn._high_water_streak += 1
                elif sat > crit_thresh:
                    pg_conn._high_water_streak += 1
                    pg_conn._critical_streak = 0
                else:
                    if pg_conn._high_water_streak > 0 or pg_conn._critical_streak > 0:
                        # Recovered — emit a recovery event (only if we'd alerted).
                        if was_alerted and broadcast_sse_fn:
                            try:
                                broadcast_sse_fn("pool_recovered", {
                                    "in_use": s["in_use"], "max": s["max"],
                                })
                            except Exception:
                                pass
                        was_alerted = False
                    pg_conn._high_water_streak = 0
                    pg_conn._critical_streak = 0
                    if sat > warn_thresh:
                        log.warning(f"[pool-watchdog] saturation {sat:.0%} ({s['in_use']}/{s['max']})")
                    continue

                # Above warn — log every tick at appropriate level
                if pg_conn._critical_streak >= fatal_streak_target:
                    pg_conn.recreate()
                    if broadcast_sse_fn:
                        try:
                            broadcast_sse_fn("pool_recreated", {"reason": "saturation > 95% sustained"})
                        except Exception:
                            pass
                    was_alerted = False
                    continue
                if pg_conn._high_water_streak >= crit_streak_target and not was_alerted:
                    log.error(
                        f"[pool-watchdog] CRITICAL — saturation {sat:.0%} for {pg_conn._high_water_streak} ticks "
                        f"({s['in_use']}/{s['max']}) — investigate before pool recreate"
                    )
                    if broadcast_sse_fn:
                        try:
                            broadcast_sse_fn("pool_alert", {
                                "in_use": s["in_use"], "max": s["max"],
                                "saturation": sat, "streak_ticks": pg_conn._high_water_streak,
                                "tick_period_s": int(period_s),
                            })
                        except Exception:
                            pass
                    was_alerted = True
                else:
                    log.warning(
                        f"[pool-watchdog] saturation {sat:.0%} streak={pg_conn._high_water_streak} "
                        f"({s['in_use']}/{s['max']})"
                    )
            except Exception as exc:
                log.debug(f"[pool-watchdog] tick error (continuing): {exc}")

    t = threading.Thread(target=_loop, daemon=True, name="pool-watchdog")
    t.start()
    log.info(f"[pool-watchdog] started — monitoring {pg_conn._max}-slot pool every 30 s")


def _init_pg_conn():
    """
    Establish PostgreSQL connection for NautilusUI Phase 7 endpoints.
    Reads DSN from POSTGRES_DSN env var, or from the file path in POSTGRES_DSN_FILE
    (Docker secrets pattern). Fails gracefully — returns None on any error.
    """
    if not _PSYCOPG2_AVAILABLE:
        log.debug("[PG-NUI] psycopg2 not installed — Phase 7 PG endpoints disabled")
        return None

    dsn = os.environ.get("POSTGRES_DSN", "").strip()
    if not dsn:
        dsn_file = os.environ.get("POSTGRES_DSN_FILE", "").strip()
        if dsn_file:
            try:
                dsn = Path(dsn_file).read_text().strip()
            except Exception as exc:
                log.warning(f"[PG-NUI] Cannot read POSTGRES_DSN_FILE={dsn_file}: {exc}")

    if not dsn:
        log.info("[PG-NUI] No POSTGRES_DSN or POSTGRES_DSN_FILE — Phase 7 PG endpoints disabled")
        return None

    try:
        manager = _PGConnManager(dsn)
        log.info("[PG-NUI] PostgreSQL connection pool ready — Phase 7 endpoints active")
        return manager
    except Exception as exc:
        log.warning(f"[PG-NUI] PostgreSQL connection failed: {exc} — Phase 7 endpoints disabled")
        return None


def _init_pg_conn_from_env(
    *,
    dsn_env: str,
    dsn_file_env: str,
    label: str,
):
    """
    Like _init_pg_conn(), but parameterized env var names so the manager can
    maintain multiple independent PG pools (e.g. trading DB vs marketdata DB).
    """
    if not _PSYCOPG2_AVAILABLE:
        log.debug(f"{label} psycopg2 not installed — PG endpoints disabled")
        return None

    dsn = os.environ.get(dsn_env, "").strip()
    if not dsn:
        dsn_file = os.environ.get(dsn_file_env, "").strip()
        if dsn_file:
            try:
                dsn = Path(dsn_file).read_text().strip()
            except Exception as exc:
                log.warning(f"{label} Cannot read {dsn_file_env}={dsn_file}: {exc}")

    if not dsn:
        log.info(f"{label} No {dsn_env} or {dsn_file_env} — pool disabled")
        return None

    try:
        manager = _PGConnManager(dsn)
        log.info(f"{label} PostgreSQL connection pool ready")
        return manager
    except Exception as exc:
        log.warning(f"{label} PostgreSQL connection failed: {exc} — pool disabled")
        return None


def _probe_sqlite() -> dict:
    """SELECT 1 against the NUI SQLite DB. Fast, local, always-on."""
    try:
        with get_db() as db:
            db.execute("SELECT 1").fetchone()
        return {"ok": True, "reason": None, "configured": True}
    except Exception as exc:
        return {
            "ok": False,
            "reason": f"{type(exc).__name__}: {exc}",
            "configured": True,
        }


def _probe_pg(pg_conn) -> dict:
    """
    SELECT 1 against the PG pool via _PGConnManager.connection(). The
    context manager already runs _probe_or_reconnect() (NT-AUDIT-P1-001),
    so a successful context entry implies the pool is serving live conns.

    Also reports live_trades freshness via max(last_price_ts) (open rows).
    Falls back to max(entry_ts) if last_price_ts is absent.

    NOTE: When there are **no open trades**, MAX(...) is NULL. We treat that
    as "no writer freshness signal" (writer_age_s=None) rather than reporting
    a multi-decade age from epoch, which would create false stale alerts.
    """
    if pg_conn is None:
        return {
            "ok": True,
            "reason": "POSTGRES_DSN not set",
            "configured": False,
        }
    try:
        with pg_conn.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                      CASE
                        WHEN COUNT(*) = 0 THEN NULL
                        ELSE EXTRACT(EPOCH FROM (
                          NOW() - GREATEST(
                            COALESCE(MAX(last_price_ts), TIMESTAMP 'epoch'),
                            COALESCE(MAX(entry_ts), TIMESTAMP 'epoch')
                          )
                        ))
                      END AS writer_age_s
                    FROM live_trades
                    WHERE status='open'
                    """
                )
                row = cur.fetchone()
        writer_age_s = None
        if row and row[0] is not None:
            try:
                writer_age_s = float(row[0])
            except (TypeError, ValueError):
                writer_age_s = None
        return {
            "ok": True,
            "reason": None,
            "configured": True,
            "writer_age_s": writer_age_s,
        }
    except Exception as exc:
        return {
            "ok": False,
            "reason": f"{type(exc).__name__}: {exc}",
            "configured": True,
        }


def _fetch_realized_pnl_30d(pg_conn, strategy_id: str) -> float:
    """Fetch 30-day realized PnL with long/short support.

    Primary source remains the fills table when populated. Some live spot
    reconciliation exits currently close ``live_trades`` rows without paired
    fill rows; for those, fall back to closed ``live_trades`` entry/exit math
    so the UI does not show realized PnL as zero after a confirmed venue exit.
    """
    with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            SELECT id, symbol, side, fill_price, fill_qty, fill_ts
            FROM fills
            WHERE strategy_id = %s
              AND fill_ts > NOW() - INTERVAL '30 days'
            ORDER BY symbol, fill_ts, id
            """,
            (strategy_id,),
        )
        fills_pnl = _compute_realized_pnl_from_fills(cur.fetchall())
        if abs(fills_pnl) > 1e-12:
            return fills_pnl
        cur.execute(
            """
            SELECT COALESCE(SUM(
                CASE
                  WHEN pnl_usdt IS NOT NULL THEN pnl_usdt
                  WHEN exit_price IS NOT NULL
                   AND entry_price IS NOT NULL
                   AND qty IS NOT NULL
                   AND entry_price > 0
                   AND exit_price > 0
                   AND qty > 0
                  THEN (
                    (exit_price - entry_price) * qty *
                    CASE
                      WHEN lower(COALESCE(direction, CASE WHEN pos_dir < 0 THEN 'short' ELSE 'long' END)) = 'short'
                      THEN -1 ELSE 1
                    END
                  ) - COALESCE(fee_usdt, 0)
                  ELSE 0
                END
            ), 0) AS realized_pnl
            FROM live_trades
            WHERE strategy_id = %s
              AND status = 'closed'
              AND exit_ts > NOW() - INTERVAL '30 days'
            """,
            (strategy_id,),
        )
        row = cur.fetchone()
        return float(row["realized_pnl"] or 0.0) if row else 0.0


def _fetch_realized_pnl_today(pg_conn, strategy_id: str) -> float:
    """Fetch UTC-day realized PnL from closed live_trades rows.

    The dashboard "PnL today" needs the same fallback behavior as 30-day PnL:
    if strategy fill rows are absent, derive realized PnL from closed
    ``live_trades`` entry/exit/qty fields instead of showing zero.
    """
    with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            """
            SELECT COALESCE(SUM(
                CASE
                  WHEN pnl_usdt IS NOT NULL THEN pnl_usdt
                  WHEN exit_price IS NOT NULL
                   AND entry_price IS NOT NULL
                   AND qty IS NOT NULL
                   AND entry_price > 0
                   AND exit_price > 0
                   AND qty > 0
                  THEN (
                    (exit_price - entry_price) * qty *
                    CASE
                      WHEN lower(COALESCE(direction, CASE WHEN pos_dir < 0 THEN 'short' ELSE 'long' END)) = 'short'
                      THEN -1 ELSE 1
                    END
                  ) - COALESCE(fee_usdt, 0)
                  ELSE 0
                END
            ), 0) AS realized_pnl
            FROM live_trades
            WHERE strategy_id = %s
              AND status = 'closed'
              AND exit_ts >= date_trunc('day', NOW() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
            """,
            (strategy_id,),
        )
        row = cur.fetchone()
        return float(row["realized_pnl"] or 0.0) if row else 0.0
