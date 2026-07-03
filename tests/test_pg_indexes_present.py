"""A2.T3 / LD-17 / AUD-023 — boot-time PG index freshness gate.

Asserts every expected index from the curated EXPECTED_INDEXES set exists
in the live PG database. Catches regressions where an Alembic migration
fails to apply (or an init file's CREATE INDEX silently no-ops because
an earlier statement raised under `ON_ERROR_STOP=1`).

The expected list is captured from live PG (`SELECT indexname FROM
pg_indexes WHERE schemaname='public'`) at A2.T3 closure.

**Skip-clean until LD-33 testcontainers**: if POSTGRES_DSN / TRADING_OPS_DSN
isn't resolvable from the test environment, the test pytest.skip()s rather
than failing. CI without LD-33 reports SKIPPED (zero coverage); once LD-33
lands, the testcontainers fixture provides a guaranteed PG and this skip
disappears.

**Maintenance policy (per Round-1 Lens-2 C5)**: post-baseline migrations
that add indexes MUST update EXPECTED_INDEXES in the SAME PR. The test
parameterizes over EXPECTED_INDEXES so a missed update produces a clear
failure message naming the missing index.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

# Captured from live PG via:
#   docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -t -A -c \
#     "SELECT indexname FROM pg_indexes WHERE schemaname='public' ORDER BY indexname"
# at A2.T3 closure (2026-05-26). Trimmed to PK / uniqueness / strategically-
# critical secondary indexes — not an exhaustive 176-row capture; only the
# ones whose absence would be a P0 incident.
EXPECTED_INDEXES = {
    "live_trades_pkey",
    "uniq_live_trades_open",                  # 38_live_trades_unique_open.sql
    "idx_live_trades_strategy_status",        # 11_trading_ops_schema.sql
    "idx_live_trades_symbol",                 # 11_trading_ops_schema.sql
    "idx_live_trades_nt_position_id",         # 11_trading_ops_schema.sql
    "idx_live_trades_recon_status",           # 22_reconciliation_log.sql
    "idx_live_trades_entry_ts_ns",            # 26_entry_exit_ts_ns.sql
    "idx_live_trades_opening_order",          # 25_opening_closing_order_ids.sql
    "candles_pkey",
    "candles_5m_pkey",
    "funding_rates_pkey",
    "strategy_events_pkey",
    "reconciliation_events_pkey",
    "signal_events_pkey",
    "order_events_pkey",
    "nui_audit_log_pkey",
    "idx_audit_amendments",                   # 35_audit_log_immutability.sql
    "metadata_pkey",
    "schema_migrations_pkey",                 # 00a_schema_migrations.sql (A2.T3)
    "alembic_version_pkc",                    # 02c_alembic_baseline_stamp.sql (A2.T3)
    "uniq_funding_adj_position_ts_type",      # 44_funding_adjustments_unique.sql (T-P2-02a)
}


def _resolve_dsn_from_env() -> str | None:
    """Best-effort DSN resolution from env. Skip-clean if nothing resolvable.

    Mirrors test_telegram_strategy_config_nonsparse.py:_ensure_postgres_dsn
    style — tries env vars in priority order. Doesn't import from the
    canonical resolver because the test should not require the sdk shim
    to be on sys.path.
    """
    for env_var in ("TRADING_OPS_DSN", "POSTGRES_DSN"):
        val = (os.environ.get(env_var) or "").strip()
        if val:
            return val
    for env_file_var in ("TRADING_OPS_DSN_FILE", "POSTGRES_DSN_FILE"):
        path = (os.environ.get(env_file_var) or "").strip()
        if path:
            try:
                val = Path(path).read_text().strip()
                if val:
                    return val
            except OSError:
                continue
    return None


@pytest.fixture(scope="module")
def live_pg_dsn():
    dsn = _resolve_dsn_from_env()
    if not dsn:
        pytest.skip(
            "PG DSN not resolvable from test env (TRADING_OPS_DSN / "
            "POSTGRES_DSN unset). This test runs against live PG and "
            "skip-cleans until LD-33 testcontainers fixture ships.",
        )
    return dsn


@pytest.fixture(scope="module")
def live_pg_indexes(live_pg_dsn):
    """Returns the set of index names in the `public` schema of live PG."""
    psycopg2 = pytest.importorskip(
        "psycopg2",
        reason="psycopg2 not installed in test venv (skip-clean).",
    )
    try:
        with psycopg2.connect(live_pg_dsn, connect_timeout=10) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = 'public'"
                )
                return {row[0] for row in cur.fetchall()}
    except Exception as exc:
        pytest.skip(f"Cannot reach live PG: {exc!r}")


@pytest.mark.parametrize("index_name", sorted(EXPECTED_INDEXES))
def test_expected_index_exists(index_name: str, live_pg_indexes: set[str]) -> None:
    """Each EXPECTED_INDEXES entry must be present in live PG."""
    assert index_name in live_pg_indexes, (
        f"Expected index {index_name!r} missing from live PG public schema. "
        f"Either a migration failed to apply or someone dropped it manually. "
        f"If the index was intentionally removed, remove from EXPECTED_INDEXES "
        f"in this file in the SAME PR."
    )
