"""F-005 — missing covering indexes for the hot read paths (redesign M3).

`postgres/init/41_f005_query_indexes.sql` adds four indexes whose query shapes
no existing index can serve (PG Audit 01 PERF-002/004/006, revalidated against
live query shapes 2026-06-11):

  * candles      (venue, timeframe, ts DESC)   — venue+timeframe calibration range read
  * candles_5m   (venue, ts DESC)              — bound DISTINCT-symbol discovery to venue+ts window
  * funding_rates(symbol, ts DESC)             — PARTITION BY symbol ORDER BY ts DESC window
  * nui_commands (status, issued_at) PARTIAL   — status-only reaper/heartbeat

Structural tests pin the migration shape + the deliberate scope (exactly these
four; live_trades omitted because it holds ~85 rows). The behavioural tests run
against the live `nt-v3-postgres` container in SESSION-LOCAL temp tables (never
touching real tables) and prove, via EXPLAIN, that each index design is actually
applicable to its query shape.

Division of labour between the two test kinds (R1-F1 + R2 lesson):
  * The STRUCTURAL tests (test_*_index_is_*) parse the migration's ACTUAL DDL and
    string-assert the exact column list (e.g. == "venue, timeframe, ts DESC").
    These are the deterministic guard against a column-order regression
    (symbol-leading reversion, wrong direction, dropped column).
  * The BEHAVIOURAL tests build the index from that same parsed DDL and prove via
    EXPLAIN that the planner can actually USE it for the real query — venue/ts
    land as real Index Conds (not a heap Filter) and the query does not seq-scan.
    NOTE: they assert on `Index Cond:` text, not the index *name* (the name
    contains "venue", which would make a name-match tautological). They do NOT by
    themselves distinguish leading-column quality — a multi-column btree *bitmap*
    scan exposes any indexed equality column as an Index Cond regardless of
    position — so column order is pinned by the structural tests above, not here.

They skip only when the container is unreachable (paired with the structural
tests per feedback_skip_in_acceptance_gates_is_silent_failure). The end-to-end
"live query plans use the new indexes after the Re-Arm init replay" proof defers
to Re-Arm.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MIGRATION = REPO / "postgres" / "init" / "41_f005_query_indexes.sql"
ROLLBACK = REPO / "postgres" / "rollback" / "41_f005_query_indexes.rollback.sql"

_EXPECTED_INDEXES = {
    "idx_candles_venue_tf_ts",
    "idx_candles_5m_venue_ts",
    "idx_funding_rates_sym_ts_desc",
    "idx_nui_commands_actionable",
}


def _index_ddl(name: str) -> tuple[str, str]:
    """Parse `CREATE INDEX IF NOT EXISTS <name> ON <tbl> (<cols>)[ WHERE <pred>];`
    out of the migration and return (col_list, where_pred). The behavioural
    tests rebuild the index from THIS, so they track the migration's real column
    order/direction rather than a hardcoded copy (R1-F1)."""
    src = MIGRATION.read_text(encoding="utf-8")
    m = re.search(
        rf"CREATE INDEX IF NOT EXISTS {re.escape(name)}\s+ON\s+\w+\s*\((?P<cols>[^)]*)\)"
        rf"(?:\s+WHERE\s+(?P<where>[^;]+))?;",
        src,
    )
    assert m, f"could not parse DDL for {name} from {MIGRATION.name}"
    return m.group("cols").strip(), (m.group("where") or "").strip()


# -- always-on: migration shape + scope -------------------------------------

def test_migration_file_exists_and_is_transactional():
    src = MIGRATION.read_text(encoding="utf-8")
    assert "BEGIN;" in src and "COMMIT;" in src, "init migration must be transactional"
    assert "schema_migrations" in src, "must self-register a ledger row"
    assert "41_f005_query_indexes.sql" in src


def test_migration_creates_exactly_the_four_intended_indexes():
    src = MIGRATION.read_text(encoding="utf-8")
    creates = [ln for ln in src.splitlines() if ln.strip().upper().startswith("CREATE INDEX")]
    assert len(creates) == 4, f"expected exactly 4 CREATE INDEX, got {len(creates)}: {creates}"
    for name in _EXPECTED_INDEXES:
        assert f"CREATE INDEX IF NOT EXISTS {name}" in src, f"missing index {name}"


def test_migration_does_not_index_live_trades():
    # live_trades holds ~85 rows live; an index there is pure write-cost. This
    # guards the deliberate scope decision — a future edit adding one must also
    # revisit the rationale in the migration header (and this test).
    src = MIGRATION.read_text(encoding="utf-8")
    create_lines = [ln for ln in src.splitlines() if ln.strip().upper().startswith("CREATE INDEX")]
    assert not any("live_trades" in ln.lower() for ln in create_lines), (
        "F-005 deliberately does not index live_trades (85 rows)"
    )


def test_candles_index_is_venue_timeframe_ts_not_symbol_leading():
    cols, _ = _index_ddl("idx_candles_venue_tf_ts")
    assert cols == "venue, timeframe, ts DESC", cols


def test_candles_5m_index_is_venue_ts():
    # (venue, ts DESC): bounds the DISTINCT-symbol / MIN(ts)-per-symbol discovery
    # to venue + the selective 60-day ts window. NOT (venue, symbol, ts) — stock
    # Postgres has no loose/skip scan, so symbol-in-index gives no DISTINCT
    # advantage and only widens the index (EXPLAIN-verified: identical bitmap+hash
    # plan, narrower index cheaper).
    cols, _ = _index_ddl("idx_candles_5m_venue_ts")
    assert cols == "venue, ts DESC", cols


def test_nui_commands_index_is_partial_on_actionable_status():
    cols, where = _index_ddl("idx_nui_commands_actionable")
    assert cols == "status, issued_at", cols
    assert where == "status IN ('pending', 'processing')", where


def test_rollback_drops_every_index_idempotently():
    src = ROLLBACK.read_text(encoding="utf-8")
    for name in _EXPECTED_INDEXES:
        assert f"DROP INDEX IF EXISTS {name};" in src, f"rollback missing idempotent drop for {name}"


# -- behavioural: each index is applicable to its query shape ----------------

_PG = "nt-v3-postgres"


def _pg_available() -> bool:
    if shutil.which("docker") is None:
        return False
    r = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", _PG],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and r.stdout.strip() == "true"


def _explain(sql_blob: str) -> str:
    """Run a self-contained SQL blob (temp-table setup + index + EXPLAIN) in one
    psql session and return stdout. Temp tables are session-local, so setup and
    EXPLAIN MUST share a single invocation."""
    r = subprocess.run(
        ["docker", "exec", _PG, "psql", "-U", "nt_trading_ops", "-d", "nt_trading",
         "-t", "-A", "-v", "ON_ERROR_STOP=1", "-c", sql_blob],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"psql failed: {r.stderr}\n{r.stdout}"
    return r.stdout


def _index_cond_text(plan: str) -> str:
    """Concatenate only the `Index Cond:` lines — NOT the whole plan (which
    contains the index NAME, the tautology trap). Asserting on this proves the
    columns are real index conditions, not a residual heap Filter."""
    return " ".join(ln for ln in plan.splitlines() if "Index Cond" in ln)


def _build_index_sql(temp_tbl: str, name: str) -> str:
    cols, where = _index_ddl(name)
    where_sql = f" WHERE {where}" if where else ""
    return f"CREATE INDEX {name} ON {temp_tbl} ({cols}){where_sql};"


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_candles_venue_tf_index_serves_no_symbol_query():
    # Proves planner applicability: the no-symbol WHERE becomes real Index Conds
    # on venue+timeframe (not a heap Filter) and the query doesn't seq-scan. This
    # catches an index that's wrong-columned enough that the predicates can't be
    # index conditions at all. Column ORDER (symbol-leading reversion) is pinned
    # separately by test_candles_index_is_venue_timeframe_ts_not_symbol_leading.
    plan = _explain(
        "CREATE TEMP TABLE c (symbol text, venue text, timeframe text, ts timestamptz, "
        "open double precision); "
        "INSERT INTO c SELECT 'S'||(g%50), (ARRAY['BINANCE','BYBIT'])[1+g%2], "
        "(ARRAY['1h','5m','1d'])[1+g%3], now() - (g||' minutes')::interval, g "
        "FROM generate_series(1,20000) g; "
        + _build_index_sql("c", "idx_candles_venue_tf_ts") + " "
        "ANALYZE c; SET LOCAL enable_seqscan=off; "
        "EXPLAIN SELECT symbol, ts, open FROM c "
        "WHERE timeframe='1h' AND venue='BINANCE' "
        "AND ts >= now() - interval '7 days' AND ts <= now() "
        "ORDER BY symbol, venue, ts;"
    )
    cond = _index_cond_text(plan)
    assert "venue" in cond and "timeframe" in cond, (
        f"venue/timeframe are not Index Conds (symbol-leading regression?):\nplan:\n{plan}"
    )
    assert "Seq Scan" not in plan, f"fell back to seq scan:\n{plan}"


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_candles_5m_venue_ts_index_bounds_distinct_symbol_scan():
    # The real query: SELECT DISTINCT symbol WHERE venue AND ts>=cut. Proves the
    # planner uses BOTH venue and ts as Index Conds, bounding the scan to the
    # venue + 60-day window (HashAggregate to dedup is expected and correct —
    # stock Postgres has no skip scan). Column order is pinned by
    # test_candles_5m_index_is_venue_ts; this proves planner applicability.
    plan = _explain(
        "CREATE TEMP TABLE c5 (symbol text, venue text, ts timestamptz, "
        "close double precision); "
        "INSERT INTO c5 SELECT 'S'||(g%60), (ARRAY['BINANCE','BYBIT'])[1+g%2], "
        "now() - (g||' minutes')::interval, g FROM generate_series(1,20000) g; "
        + _build_index_sql("c5", "idx_candles_5m_venue_ts") + " "
        "ANALYZE c5; SET LOCAL enable_seqscan=off; "
        "EXPLAIN SELECT DISTINCT symbol FROM c5 "
        "WHERE venue='BINANCE' AND ts >= now() - interval '60 days' ORDER BY symbol;"
    )
    cond = _index_cond_text(plan)
    assert "venue" in cond and "ts" in cond, (
        f"venue/ts are not Index Conds (symbol-leading regression?):\nplan:\n{plan}"
    )
    assert "Seq Scan" not in plan, f"fell back to seq scan:\n{plan}"


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_funding_index_avoids_full_sort_for_window():
    # With (symbol, ts DESC) the PARTITION BY symbol ORDER BY ts DESC window can
    # use an index scan per partition instead of a full table sort.
    plan = _explain(
        "CREATE TEMP TABLE f (symbol text, ts timestamptz, rate double precision); "
        "INSERT INTO f SELECT 'S'||(g%40), now() - (g||' minutes')::interval, g*0.0001 "
        "FROM generate_series(1,20000) g; "
        + _build_index_sql("f", "idx_funding_rates_sym_ts_desc") + " "
        "ANALYZE f; SET LOCAL enable_seqscan=off; "
        "EXPLAIN SELECT symbol, ts, rate FROM ("
        "  SELECT symbol, ts, rate, ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY ts DESC) rn"
        "  FROM f) s WHERE rn <= 250 ORDER BY symbol, ts;"
    )
    assert "idx_funding_rates_sym_ts_desc" in plan, f"window index not used:\n{plan}"


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_nui_commands_partial_index_serves_status_only_query():
    plan = _explain(
        "CREATE TEMP TABLE nc (id bigserial, strategy_id text, status text, "
        "issued_at double precision, lease_expires_ts double precision); "
        "INSERT INTO nc (strategy_id, status, issued_at) "
        "SELECT 's'||(g%10), (ARRAY['done','done','done','pending','processing'])[1+g%5], g "
        "FROM generate_series(1,20000) g; "
        + _build_index_sql("nc", "idx_nui_commands_actionable") + " "
        "ANALYZE nc; SET LOCAL enable_seqscan=off; "
        "EXPLAIN SELECT min(issued_at) FROM nc WHERE status='pending';"
    )
    assert "idx_nui_commands_actionable" in plan, f"partial index not used:\n{plan}"
