"""F-008 SCH-010 — funding_adjustments idempotency on the FULL event identity.

init/44_funding_adjustments_unique.sql adds a UNIQUE index on
(position_id, ts_event, adjustment_type, event_id). event_id (the NT
PositionAdjusted UUID) is the stable disambiguator: a bridge replay re-delivers
the SAME event_id (dedups), while two DISTINCT same-nanosecond COMMISSION fills
for one position carry DIFFERENT event_ids (both kept — no silent funding-PnL
loss). The 3-column key (pre-2026-06-19) silently dropped the second fill.

Structural tests pin the key shape + the event_id column add + rollback.
The behavioural test runs the REAL unique index against a TEMP table inside an
uncommitted transaction (zero risk to live data; auto-dropped at session end)
and proves: replay (same event_id) collapses to one row; a distinct event_id at
the same (position_id, ts_event, adjustment_type) is kept; a different
adjustment_type at the same ts is kept. Skips only when the container is down.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MIGRATION = REPO / "postgres" / "init" / "44_funding_adjustments_unique.sql"
ROLLBACK = REPO / "postgres" / "rollback" / "44_funding_adjustments_unique.rollback.sql"


# ── structural ───────────────────────────────────────────────────────────────
def test_migration_key_includes_event_id():
    src = MIGRATION.read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS event_id TEXT" in src
    assert "ALTER COLUMN event_id SET NOT NULL" in src
    assert (
        "ON funding_adjustments (position_id, ts_event, adjustment_type, event_id)"
        in src
    ), "unique index must key on the full event identity incl. event_id"
    assert "uniq_funding_adj_position_ts_type_event" in src


def test_rollback_drops_the_index():
    src = ROLLBACK.read_text(encoding="utf-8")
    assert "DROP INDEX IF EXISTS uniq_funding_adj_position_ts_type_event" in src


# ── behavioural (real postgres, TEMP table) ──────────────────────────────────
_PG = "nt-v3-postgres"


def _pg_available() -> bool:
    if shutil.which("docker") is None:
        return False
    r = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", _PG],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and r.stdout.strip() == "true"


def _run_sql(blob: str) -> str:
    r = subprocess.run(
        ["docker", "exec", "-i", _PG, "psql", "-U", "nt_trading_ops", "-d", "nt_trading",
         "-tA", "-v", "ON_ERROR_STOP=1"],
        input=blob, capture_output=True, text=True,
    )
    assert r.returncode == 0, f"psql failed: {r.stderr}\n{r.stdout}"
    return r.stdout


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_event_id_dedups_replay_but_keeps_distinct_fills():
    # TEMP table mirroring funding_adjustments' key columns + the REAL unique
    # index. Everything in ONE uncommitted txn → rolled back, zero live impact.
    blob = """
BEGIN;
CREATE TEMP TABLE fa_test (
    id            BIGSERIAL PRIMARY KEY,
    position_id   TEXT NOT NULL,
    ts_event      BIGINT NOT NULL,
    adjustment_type SMALLINT NOT NULL,
    event_id      TEXT NOT NULL,
    pnl_change    DOUBLE PRECISION NOT NULL
) ON COMMIT DROP;
CREATE UNIQUE INDEX uniq_fa_test ON fa_test (position_id, ts_event, adjustment_type, event_id);

-- fill 1 (commission), event e1
INSERT INTO fa_test (position_id, ts_event, adjustment_type, event_id, pnl_change)
VALUES ('P-1', 1000, 1, 'e1', -0.10)
ON CONFLICT (position_id, ts_event, adjustment_type, event_id) DO NOTHING;
-- REPLAY of e1 (same event_id, even with a different amount) → discarded
INSERT INTO fa_test (position_id, ts_event, adjustment_type, event_id, pnl_change)
VALUES ('P-1', 1000, 1, 'e1', -0.99)
ON CONFLICT (position_id, ts_event, adjustment_type, event_id) DO NOTHING;
-- DISTINCT second commission fill at the SAME nanosecond ts → different event_id → KEPT
INSERT INTO fa_test (position_id, ts_event, adjustment_type, event_id, pnl_change)
VALUES ('P-1', 1000, 1, 'e2', -0.20)
ON CONFLICT (position_id, ts_event, adjustment_type, event_id) DO NOTHING;
-- funding at the same ts (different adjustment_type) → KEPT
INSERT INTO fa_test (position_id, ts_event, adjustment_type, event_id, pnl_change)
VALUES ('P-1', 1000, 2, 'e3', 0.05)
ON CONFLICT (position_id, ts_event, adjustment_type, event_id) DO NOTHING;

-- Label result rows with sentinels so psql command tags (BEGIN/INSERT/…) don't
-- confuse parsing.
SELECT 'TOTAL=' || count(*) FROM fa_test;                                       -- expect 3
SELECT 'COMM_TS=' || count(*) FROM fa_test WHERE adjustment_type=1 AND ts_event=1000;  -- expect 2
SELECT 'E1PNL=' || pnl_change FROM fa_test WHERE event_id='e1';                 -- expect -0.1
ROLLBACK;
"""
    out = _run_sql(blob)

    def val(label: str) -> str:
        for ln in out.splitlines():
            if ln.startswith(label):
                return ln[len(label):].strip()
        raise AssertionError(f"{label} not in output:\n{out}")

    assert val("TOTAL=") == "3", "replay must dedup; two distinct fills + funding kept"
    assert val("COMM_TS=") == "2", "two distinct same-ns commission fills must both survive"
    assert val("E1PNL=") in ("-0.1", "-0.10"), "DO NOTHING keeps the first value"
