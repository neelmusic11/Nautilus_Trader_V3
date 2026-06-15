"""
pg_sync.py — PostgreSQL sync helper for data-updater scripts.

DB vNext (dev): PostgreSQL/Timescale is the canonical live-execution marketdata store.
This module provides a small, explicit API for writing marketdata into PG.

Usage:
    from pg_sync import PgMarketdataSync

    pg = PgMarketdataSync()
    pg.insert_candles(rows)       # rows = [(symbol, venue, tf, type, ts_ns, o, h, l, c, v), ...]
    pg.insert_funding_rates(rows) # rows = [(symbol, venue, ts_ns, rate), ...]
    pg.insert_market_caps(rows)   # rows = [(date, symbol, mcap, source), ...]
    pg.close()
"""
# A3.T3: import-tolerance-allowlist:ops-script-fallback

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Iterable, Sequence

log = logging.getLogger(__name__)

try:
    import psycopg2
    from psycopg2.extensions import connection as _Psycopg2Connection

    _PG_AVAILABLE = True
except ImportError:
    _PG_AVAILABLE = False


def _read_text_file(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _dsn_from_file_env(env_var: str) -> tuple[str, str] | None:
    path_str = os.environ.get(env_var, "").strip()
    if not path_str:
        return None
    path = Path(path_str)
    if not path.exists():
        raise RuntimeError(f"{env_var} points to missing file: {path}")
    dsn = _read_text_file(path)
    if not dsn:
        raise RuntimeError(f"{env_var} file is empty: {path}")
    return dsn, f"env:{env_var}"


def read_dsn() -> tuple[str, str]:
    """Resolve PG DSN via canonical resolver (AUD-025) for the marketdata kind.

    Shared entry point (B-002 NT003 one-source): the sibling data-updater
    scripts (scan_marketdata_gaps.py, initial_historical_backfill.py) call this
    instead of reading bare POSTGRES_* env, so the security policy below applies
    uniformly to every data-updater PG connection.

    Security policy preserved: dev-stack default requires Docker secrets (or
    *_DSN_FILE env pointing at a file) — direct *_DSN env vars are gated by
    ALLOW_PG_DSN_ENV=1. In production, secrets are always mounted so the
    gate never trips.

    Returns (dsn, source_label). The source label is "canonical:marketdata"
    when the resolver succeeds; structured per-tier attribution is not
    exposed by the resolver but is available in its error message on miss.
    """
    from dsn import resolve_dsn_or_none, DSNUnresolvedError, resolve_dsn

    # Security gate: strip direct env-DSN unless explicitly allowed (dev only).
    allow_env = os.environ.get("ALLOW_PG_DSN_ENV", "").strip() == "1"
    if not allow_env:
        _backup = {k: os.environ.pop(k, None) for k in
                   ("PG_MARKETDATA_DSN", "POSTGRES_DSN")}
        try:
            dsn = resolve_dsn_or_none("marketdata")
        finally:
            for k, v in _backup.items():
                if v is not None:
                    os.environ[k] = v
    else:
        dsn = resolve_dsn_or_none("marketdata")

    if dsn:
        return dsn, "canonical:marketdata"
    # Surface a useful error including what the resolver tried. When the env
    # gate is active, a dev who set a direct *_DSN env will have had it ignored
    # — point them at ALLOW_PG_DSN_ENV so the failure is self-explaining.
    hint = "" if allow_env else (
        " (note: direct PG_MARKETDATA_DSN/POSTGRES_DSN env vars are ignored "
        "unless ALLOW_PG_DSN_ENV=1 — dev only; production uses the pg_dsn secret)"
    )
    try:
        resolve_dsn("marketdata")  # will raise with the tried-list message
    except DSNUnresolvedError as exc:
        raise RuntimeError(f"PG DSN not configured: {exc}{hint}") from exc
    raise RuntimeError(
        f"PG DSN not configured (expected /run/secrets/pg_marketdata_dsn){hint}"
    )


class PgMarketdataSync:
    """
    PostgreSQL writer for DB vNext marketdata tables.

    Fail-closed by design:
      - Missing DSN or connection failure raises RuntimeError.
      - Insert errors raise after rollback.
    """

    def __init__(self):
        if not _PG_AVAILABLE:
            raise RuntimeError("psycopg2 is not installed (cannot write to PostgreSQL)")

        dsn, source = read_dsn()
        try:
            self._conn: _Psycopg2Connection = psycopg2.connect(dsn, connect_timeout=5)
            self._conn.autocommit = False
        except Exception as exc:
            raise RuntimeError(f"PG connection failed ({source}): {exc}") from exc

        log.info("[DBV3][PG] connected=yes dsn_source=%s", source)

    @property
    def connected(self) -> bool:
        return True

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass

    def insert_candles(self, rows: Sequence[tuple]) -> int:
        """Insert candle rows: (symbol, venue, timeframe, candle_type, ts_ns, o, h, l, c, v).
        Routes 5m rows into candles_5m, and all other rows into candles.
        Returns number of rows inserted (best-effort; may be 0 when rowcount is unavailable).
        """
        if not rows:
            return 0
        rows_5m: list[tuple] = []
        rows_other: list[tuple] = []
        for row in rows:
            timeframe = str(row[2])
            if timeframe == "5m":
                rows_5m.append(row)
            else:
                rows_other.append(row)

        inserted_total = 0

        try:
            with self._conn.cursor() as cur:
                if rows_other:
                    cur.executemany(
                        """
                        INSERT INTO candles (symbol, venue, timeframe, open, high, low, close, volume, ts)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, to_timestamp(%s / 1e9))
                        ON CONFLICT DO NOTHING
                        """,
                        [
                            (
                                r[0],
                                r[1],
                                r[2],
                                float(r[5]),
                                float(r[6]),
                                float(r[7]),
                                float(r[8]),
                                float(r[9]),
                                r[4],
                            )
                            for r in rows_other
                        ],
                    )
                    inserted_other = cur.rowcount if cur.rowcount >= 0 else 0
                    inserted_total += inserted_other
                    log.info(
                        "[DBV3][PG] candles inserted=%d attempted=%d",
                        inserted_other,
                        len(rows_other),
                    )

                if rows_5m:
                    cur.executemany(
                        """
                        INSERT INTO candles_5m (symbol, venue, open, high, low, close, volume, ts)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, to_timestamp(%s / 1e9))
                        ON CONFLICT DO NOTHING
                        """,
                        [
                            (
                                r[0],
                                r[1],
                                float(r[5]),
                                float(r[6]),
                                float(r[7]),
                                float(r[8]),
                                float(r[9]),
                                r[4],
                            )
                            for r in rows_5m
                        ],
                    )
                    inserted_5m = cur.rowcount if cur.rowcount >= 0 else 0
                    inserted_total += inserted_5m
                    log.info(
                        "[DBV3][PG] candles_5m inserted=%d attempted=%d",
                        inserted_5m,
                        len(rows_5m),
                    )
            self._conn.commit()
            return inserted_total
        except Exception as e:
            self._handle_error("candles/candles_5m", e)
            raise

    def insert_funding_rates(self, rows: Sequence[tuple]) -> int:
        """Insert funding rate rows: (symbol, venue, ts_ns, rate).
        Returns number of rows inserted."""
        if not rows:
            return 0
        try:
            with self._conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO funding_rates (symbol, venue, rate, ts)
                       VALUES (%s, %s, %s, to_timestamp(%s / 1e9))
                       ON CONFLICT DO NOTHING""",
                    [(r[0], r[1], float(r[3]), r[2]) for r in rows],
                )
                inserted = cur.rowcount if cur.rowcount >= 0 else 0
            self._conn.commit()
            log.info("[DBV3][PG] funding_rates inserted=%d attempted=%d", inserted, len(rows))
            return inserted
        except Exception as e:
            self._handle_error("funding_rates", e)
            raise

    def insert_market_caps(self, rows: Sequence[tuple]) -> int:
        """Insert market cap rows: (date, symbol, market_cap_usd, [cmc_rank,] source [, imported_at]).
        Handles both 4-col and 6-col formats."""
        if not rows:
            return 0
        try:
            with self._conn.cursor() as cur:
                # Normalize to (date, symbol, market_cap_usd, source)
                pg_rows = []
                for r in rows:
                    if len(r) >= 6:
                        # (date, symbol, mcap, cmc_rank, source, imported_at)
                        pg_rows.append((r[0], r[1], r[2], r[4]))
                    elif len(r) >= 5:
                        # (date, symbol, mcap, cmc_rank, source)
                        pg_rows.append((r[0], r[1], r[2], r[4]))
                    elif len(r) == 4:
                        # (date, symbol, mcap, source)
                        pg_rows.append(r)
                    else:
                        continue

                cur.executemany(
                    """INSERT INTO market_caps (date, symbol, market_cap_usd, source)
                       VALUES (%s, %s, %s, %s)
                       ON CONFLICT DO NOTHING""",
                    pg_rows,
                )
                inserted = cur.rowcount if cur.rowcount >= 0 else 0
            self._conn.commit()
            log.info("[DBV3][PG] market_caps inserted=%d attempted=%d", inserted, len(rows))
            return inserted
        except Exception as e:
            self._handle_error("market_caps", e)
            raise

    def upsert_instrument_listing_dates(self, rows: Sequence[tuple]) -> int:
        """N-08: upsert listing_date for instruments.

        rows: iterable of (symbol, venue, listing_date) tuples. Existing rows
        get listing_date updated (idempotent — onboardDate doesn't drift
        post-listing but we keep the upsert so any backfill correction wins).
        """
        if not rows:
            return 0
        try:
            with self._conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO instruments (symbol, venue, listing_date)
                       VALUES (%s, %s, %s)
                       ON CONFLICT (symbol, venue) DO UPDATE
                         SET listing_date = EXCLUDED.listing_date
                       """,
                    list(rows),
                )
                inserted = cur.rowcount if cur.rowcount >= 0 else 0
            self._conn.commit()
            log.info("[DBV3][PG] instruments.listing_date upserted=%d attempted=%d", inserted, len(rows))
            return inserted
        except Exception as e:
            self._handle_error("instruments.listing_date", e)
            raise

    def _handle_error(self, context: str, exc: Exception) -> None:
        """Rollback and log. Caller decides whether to raise."""
        try:
            self._conn.rollback()
        except Exception:
            pass
        log.error("[DBV3][PG] %s failed: %s", context, exc)
