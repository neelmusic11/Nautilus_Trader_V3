"""F-001 — portfolio_stats upsert-to-latest (disk-bomb fix).

portfolio_stats was insert-only with a "persistent NEVER retention" override
→ unbounded growth (~517 rows/min, ~39 days to disk exhaustion; PG Audit 01
RS-001). All three readers project to the latest row per
(strategy_id, stat_name, currency) only. Fix (operator decision 2026-06-11,
Option 1): a unique key + the bridge writers upsert ON CONFLICT, so the table
holds one current row per stat. Migration:
`postgres/init/40_portfolio_stats_covering_indexes.sql`.

Structural tests are always-on (prove the migration shape + ledger). The
behavioural test runs the actual upsert against a SESSION-LOCAL TEMP TABLE in
the running postgres container — it never touches the live portfolio_stats —
and skips only when the container is unreachable (paired with the always-on
tests per feedback_skip_in_acceptance_gates_is_silent_failure). The live
6.5M-row dedup + bounded-growth soak defer to Re-Arm.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MIGRATION = REPO / "postgres" / "init" / "40_portfolio_stats_covering_indexes.sql"


# -- always-on: migration structure --------------------------------------

def test_migration_defines_the_upsert_unique_key():
    sql = MIGRATION.read_text(encoding="utf-8")
    # The expression unique key is what makes ON CONFLICT dedupe NULL-currency
    # rows (a plain NULL is distinct in a unique index).
    assert "CREATE UNIQUE INDEX" in sql
    assert "uidx_portfolio_stats_key" in sql
    assert "(strategy_id, stat_name, COALESCE(currency, ''))" in sql


def test_migration_adds_both_reader_covering_indexes():
    sql = MIGRATION.read_text(encoding="utf-8")
    assert "idx_portfolio_stats_distinct_on" in sql
    assert "created_at DESC" in sql           # diagnostics reader shape
    assert "idx_portfolio_stats_ts_calc" in sql
    assert "ts_calculated DESC" in sql        # risk reader shape


def test_migration_self_registers_in_the_ledger():
    sql = MIGRATION.read_text(encoding="utf-8")
    tail = sql.strip().splitlines()[-1]
    assert tail.startswith("INSERT INTO schema_migrations(filename, checksum)")
    assert "40_portfolio_stats_covering_indexes.sql" in tail
    assert "'PENDING'" not in tail, "run scripts/sync_schema_migrations_checksums.sh"


# -- behavioural: the upsert collapses duplicates to the latest row -------

_PG_CONTAINER = "nt-v3-postgres"


def _pg_available() -> bool:
    if shutil.which("docker") is None:
        return False
    r = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", _PG_CONTAINER],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and r.stdout.strip() == "true"


# A self-contained temp-table reproduction: same columns as portfolio_stats,
# the F-001 unique key, then 4 upserts over 2 distinct keys (one with a NULL
# currency). A correct upsert collapses to 2 rows holding the LATEST values;
# a plain insert would leave 4. ROLLBACK + TEMP table = zero live-data risk.
_UPSERT = (
    "ON CONFLICT (strategy_id, stat_name, COALESCE(currency, '')) "
    "DO UPDATE SET stat_value = EXCLUDED.stat_value, "
    "ts_calculated = EXCLUDED.ts_calculated, created_at = now()"
)
_BEHAVIOUR_SQL = f"""
BEGIN;
CREATE TEMP TABLE ps_test (
    id BIGSERIAL PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    stat_name TEXT NOT NULL,
    stat_value DOUBLE PRECISION,
    currency TEXT,
    ts_calculated BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
) ON COMMIT DROP;
CREATE UNIQUE INDEX ON ps_test (strategy_id, stat_name, COALESCE(currency, ''));
INSERT INTO ps_test (strategy_id, stat_name, stat_value, currency, ts_calculated)
    VALUES ('s4','sharpe',1.0,'USDT',100) {_UPSERT};
INSERT INTO ps_test (strategy_id, stat_name, stat_value, currency, ts_calculated)
    VALUES ('s4','sharpe',2.0,'USDT',200) {_UPSERT};
INSERT INTO ps_test (strategy_id, stat_name, stat_value, currency, ts_calculated)
    VALUES ('s4','ret',0.5,NULL,300) {_UPSERT};
INSERT INTO ps_test (strategy_id, stat_name, stat_value, currency, ts_calculated)
    VALUES ('s4','ret',0.7,NULL,400) {_UPSERT};
SELECT 'ROWS=' || count(*) FROM ps_test;
SELECT 'LATEST=' || stat_name || ':' || stat_value FROM ps_test ORDER BY stat_name;
ROLLBACK;
"""


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_upsert_collapses_duplicates_to_latest_against_real_postgres():
    r = subprocess.run(
        ["docker", "exec", _PG_CONTAINER, "psql", "-U", "nt_trading_ops",
         "-d", "nt_trading", "-t", "-A", "-v", "ON_ERROR_STOP=1",
         "-c", _BEHAVIOUR_SQL],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"upsert behaviour SQL failed: {r.stderr}"
    out = r.stdout
    # 4 upserts over 2 distinct keys -> exactly 2 rows (not 4): the disk-bomb fix.
    assert "ROWS=2" in out, f"expected 2 rows after upsert, got: {out!r}"
    # ...holding the LATEST value for each key (ON CONFLICT DO UPDATE worked).
    assert "LATEST=ret:0.7" in out, out
    assert "LATEST=sharpe:2" in out, out
