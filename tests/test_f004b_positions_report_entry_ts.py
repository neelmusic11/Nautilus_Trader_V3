"""F-004b — /reports/positions ORDER BY column regression gate.

`nui/manager/routers/reports.py` built the positions query with
`ORDER BY opened_at DESC`, but live_trades has NO `opened_at` column
(only entry_ts/exit_ts/created_ts), so the query raised
`column "opened_at" does not exist` and GET /api/v1/reports/positions
always returned HTTP 500.

The SQL construction was extracted to `_build_positions_sql()` so the
column choice is testable without a live DB (always-on). A second test
runs the built SQL against the REAL live_trades schema via the running
postgres container to prove it executes (behavioural; skips when the
container isn't reachable — paired with the always-on builder tests per
feedback_skip_in_acceptance_gates_is_silent_failure).
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
REPORTS_PY = REPO / "nui" / "manager" / "routers" / "reports.py"


def _load_builder():
    # redis is imported lazily by manager helpers; stub so import is light.
    sys.modules.setdefault("redis", types.ModuleType("redis"))
    from nui.manager.routers.reports import _build_positions_sql

    return _build_positions_sql


# -- always-on: column choice + filters ----------------------------------

def test_positions_sql_orders_by_entry_ts_not_opened_at():
    build = _load_builder()
    sql, params = build(None, None, 200)
    assert "ORDER BY entry_ts DESC NULLS LAST, id DESC" in sql
    assert "opened_at" not in sql, "regression: live_trades has no opened_at column"
    assert params == [200]


def test_positions_sql_applies_strategy_and_status_filters():
    build = _load_builder()
    sql, params = build("s4_ralli_v1_binance_nt", "OPEN", 10)
    assert "strategy_id = %s" in sql
    assert "status = %s" in sql
    # entry_ts ordering survives with filters; status is lowercased.
    assert "ORDER BY entry_ts DESC NULLS LAST, id DESC" in sql
    assert params == ["s4_ralli_v1_binance_nt", "open", 10]


def test_reports_source_has_no_opened_at_reference():
    # Catch any re-introduction anywhere in the router file.
    assert "opened_at" not in REPORTS_PY.read_text(encoding="utf-8")


# -- behavioural: built SQL must execute against the REAL schema ----------

_PG_CONTAINER = "nt-v3-postgres"


def _pg_available() -> bool:
    if shutil.which("docker") is None:
        return False
    r = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", _PG_CONTAINER],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and r.stdout.strip() == "true"


@pytest.mark.skipif(not _pg_available(), reason="postgres container not reachable")
def test_positions_query_executes_against_live_schema():
    """The exact built SQL must run without a column error on live_trades.

    Proves the F-004b fix at the schema level: the old `opened_at` ordering
    raised and produced the 500; `entry_ts` executes. Uses EXPLAIN so it
    validates columns/plan without depending on row contents.
    """
    build = _load_builder()
    sql, _ = build(None, None, 1)
    # Substitute the %s LIMIT placeholder for a raw EXPLAIN (no params over psql).
    explain_sql = "EXPLAIN " + sql.replace("LIMIT %s", "LIMIT 1")
    r = subprocess.run(
        ["docker", "exec", _PG_CONTAINER, "psql", "-U", "nt_trading_ops",
         "-d", "nt_trading", "-v", "ON_ERROR_STOP=1", "-c", explain_sql],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"positions query failed on live schema: {r.stderr}"
    assert "does not exist" not in (r.stderr + r.stdout)

    # And prove the old column genuinely fails (guards the regression intent).
    bad = subprocess.run(
        ["docker", "exec", _PG_CONTAINER, "psql", "-U", "nt_trading_ops",
         "-d", "nt_trading", "-v", "ON_ERROR_STOP=1", "-c",
         "EXPLAIN SELECT * FROM live_trades ORDER BY opened_at DESC LIMIT 1"],
        capture_output=True, text=True,
    )
    assert bad.returncode != 0 and "opened_at" in bad.stderr
