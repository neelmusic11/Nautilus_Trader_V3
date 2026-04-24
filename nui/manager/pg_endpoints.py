"""
NT-AUDIT-P2-002 extraction #6 — PostgreSQL connection manager and health probes.

Extracted from manager.py to reduce monolith size. Contains:
  - _PGConnManager class (thread-safe connection pool with SELECT 1 probe)
  - _init_pg_conn() factory function
  - _probe_pg() health probe for /api/v1/admin/health
  - _probe_sqlite() health probe
  - _fetch_realized_pnl_30d() PG query helper
"""

import os
import logging
from contextlib import contextmanager
from pathlib import Path

try:
    import psycopg2
    import psycopg2.extras
    import psycopg2.pool
    _PSYCOPG2_AVAILABLE = True
except ImportError:
    _PSYCOPG2_AVAILABLE = False

try:
    from .db import get_db, _compute_realized_pnl_from_fills  # type: ignore
except ImportError:
    from db import get_db, _compute_realized_pnl_from_fills  # type: ignore

log = logging.getLogger("nautilus_ui")


class _PGConnManager:
    """Thread-safe PostgreSQL connection manager using a threaded pool."""

    def __init__(self, dsn: str, pool=None):
        self._dsn = dsn
        self._pool = pool if pool is not None else psycopg2.pool.ThreadedConnectionPool(
            1,
            int(os.environ.get("NAUTILUS_UI_PG_POOL_MAX", "8")),
            dsn,
        )

    @contextmanager
    def connection(self):
        conn = self._probe_or_reconnect(self._pool.getconn())
        try:
            if hasattr(conn, "autocommit"):
                conn.autocommit = False
            yield conn
        finally:
            if hasattr(conn, "rollback"):
                try:
                    conn.rollback()
                except Exception:
                    pass
            self._pool.putconn(conn)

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
