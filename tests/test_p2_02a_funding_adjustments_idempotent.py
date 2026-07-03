"""T-P2-02a — funding_adjustments writer is idempotent on the natural key.

v2-hardening Phase 2. The bridge writes one row per PositionAdjusted
(FUNDING / commission) event. A bridge reconnect or event replay re-emitting the
same event at the same natural identity (position_id, ts_event, adjustment_type)
must NOT double-count funding PnL. The writer's `ON CONFLICT DO NOTHING`
(NS strategies/shared/nui_bridge_actor.py:_insert_funding_adjustment) is the
coupled half of the live UNIQUE index `uniq_funding_adj_position_ts_type`
(migration 44_funding_adjustments_unique.sql).

Structural tests are always-on (the migration ships the unique index + registers
in the ledger). The behavioural test runs a replay against the REAL
`funding_adjustments` table and the REAL live index -- inside BEGIN ... ROLLBACK
with a sentinel position_id, so it never persists a row -- and thus genuinely
proves the LIVE index dedupes a replay (a revert of migration 44 / a dropped
index makes it fail). It skips only when the container is unreachable (paired
with the always-on structural tests per
feedback_skip_in_acceptance_gates_is_silent_failure).

The writer's SQL *clause* (that the INSERT carries ON CONFLICT DO NOTHING, not a
plain INSERT or DO UPDATE) is guarded source-side in
NS tests/test_p2_02a_funding_writer_on_conflict.py, mirroring the F-001 split.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MIGRATION = REPO / "postgres" / "init" / "44_funding_adjustments_unique.sql"


# -- always-on: migration structure --------------------------------------

def test_migration_defines_the_natural_key_unique_index():
    sql = MIGRATION.read_text(encoding="utf-8")
    assert "CREATE UNIQUE INDEX" in sql
    assert "uniq_funding_adj_position_ts_type" in sql
    # the natural event identity -- a replay of the same event collides here.
    assert "position_id" in sql and "ts_event" in sql and "adjustment_type" in sql


def test_migration_self_registers_in_the_ledger():
    sql = MIGRATION.read_text(encoding="utf-8")
    tail = sql.strip().splitlines()[-1]
    assert tail.startswith("INSERT INTO schema_migrations(filename, checksum)")
    assert "44_funding_adjustments_unique.sql" in tail
    assert "'PENDING'" not in tail, "run scripts/sync_schema_migrations_checksums.sh"


# -- behavioural: the LIVE index collapses a replay to one row ------------

_PG_CONTAINER = "nt-v3-postgres"


def _pg_available() -> bool:
    if shutil.which("docker") is None:
        return False
    r = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", _PG_CONTAINER],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and r.stdout.strip() == "true"


# Run a replay against the REAL funding_adjustments table + REAL live index,
# under a sentinel position_id that cannot collide with NT-emitted PositionIds,
# 3 inserts over 2 distinct natural keys:
#   1) K=(sentinel, ts=100, type=1) pnl=1.50               -> inserted
#   2) K again, pnl=999.00 (a replay with a different value) -> deduped by index
#   3) (sentinel, ts=100, type=2)  -- distinct type          -> inserted
# Correct (live index present): the type-1 key has exactly 1 row keeping the
# FIRST value (1.50, not 999.00); position holds 2 rows summing 1.75. If the
# index were reverted/dropped, ON CONFLICT DO NOTHING has no arbiter -> the
# replay is a plain insert -> type-1 has 2 rows, sum 1000.75: every assertion
# below flips. Assertions are scale-independent booleans so NUMERIC(20,8)
# rendering can't make them accidentally true. BEGIN...ROLLBACK = zero live
# writes; the table is empty pre-re-arm and has no triggers/FKs.
_SENTINEL = "__T_P2_02A_REPLAY_SENTINEL__"
_COLS = ("position_id, strategy_id, instrument_id, "
         "adjustment_type, pnl_change, ts_event, ts_init")
_BEHAVIOUR_SQL = f"""
BEGIN;
INSERT INTO funding_adjustments ({_COLS})
    VALUES ('{_SENTINEL}','__test__','__test__',1,1.50,100,100) ON CONFLICT DO NOTHING;
INSERT INTO funding_adjustments ({_COLS})
    VALUES ('{_SENTINEL}','__test__','__test__',1,999.00,100,100) ON CONFLICT DO NOTHING;
INSERT INTO funding_adjustments ({_COLS})
    VALUES ('{_SENTINEL}','__test__','__test__',2,0.25,100,100) ON CONFLICT DO NOTHING;
SELECT 'TYPE1_ROWS=' || count(*)
    FROM funding_adjustments WHERE position_id='{_SENTINEL}' AND ts_event=100 AND adjustment_type=1;
SELECT 'KEEPS_FIRST=' || (min(pnl_change)=1.50 AND max(pnl_change)=1.50)::text
    FROM funding_adjustments WHERE position_id='{_SENTINEL}' AND ts_event=100 AND adjustment_type=1;
SELECT 'POS_ROWS=' || count(*)
    FROM funding_adjustments WHERE position_id='{_SENTINEL}' AND ts_event=100;
SELECT 'SUM_OK=' || (sum(pnl_change)=1.75)::text
    FROM funding_adjustments WHERE position_id='{_SENTINEL}' AND ts_event=100;
ROLLBACK;
"""


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_funding_replay_collapses_to_one_row_against_real_postgres():
    r = subprocess.run(
        ["docker", "exec", _PG_CONTAINER, "psql", "-U", "nt_trading_ops",
         "-d", "nt_trading", "-t", "-A", "-v", "ON_ERROR_STOP=1",
         "-c", _BEHAVIOUR_SQL],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"funding idempotency SQL failed: {r.stderr}"
    # exact-token match (each `-t -A` result is a whitespace-free KEY=VALUE token),
    # so `TYPE1_ROWS=1` cannot be satisfied by a stray `TYPE1_ROWS=10` (audit R2-01).
    tokens = r.stdout.split()
    # the replay of the type-1 key is deduped by the LIVE index -> exactly 1 row.
    assert "TYPE1_ROWS=1" in tokens, f"live index must dedupe the replay, got: {r.stdout!r}"
    # DO NOTHING keeps the FIRST value (1.50), not the replayed 999.00.
    assert "KEEPS_FIRST=true" in tokens, f"first-write value must win, got: {r.stdout!r}"
    # distinct adjustment_type coexists -> the position holds 2 rows, not 3.
    assert "POS_ROWS=2" in tokens, f"distinct type must coexist (2 rows), got: {r.stdout!r}"
    # the double-count the fix prevents: sum stays 1.75, never 1000.75.
    assert "SUM_OK=true" in tokens, f"funding PnL must not double-count, got: {r.stdout!r}"
