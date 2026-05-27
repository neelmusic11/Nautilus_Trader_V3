"""INT-013A/B/C regression — PostgreSQL self-healing layers.

Source-only checks (no running cluster needed). Cluster-side verification
is performed manually via scripts/apply_pg_cluster_config.sh and
docs/_artifacts/pg-pool-leak-2026-05-09.csv snapshots.

Coverage:
  INT-013A — postgres/init/00_cluster_config.sql exists and contains the
             correct ALTER SYSTEM + per-role timeouts.
  INT-013B — pg_endpoints._PGConnManager raises pool default to 32, sets
             per-checkout statement_timeout/lock_timeout, and the
             _start_pool_watchdog helper exists with the right thresholds.
  INT-013C — manager.py pg_backup uses pg_try_advisory_lock + advisory_unlock,
             passes --lock-wait-timeout=120000, and bumps wall-clock to 1800s.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
INIT_SQL    = REPO / "postgres" / "init" / "00_cluster_config.sql"
APPLY_SH    = REPO / "scripts" / "apply_pg_cluster_config.sh"
PG_ENDPOINTS = REPO / "nui" / "manager" / "pg_endpoints.py"
MANAGER_PY   = REPO / "nui" / "manager" / "manager.py"
ADMIN_PY     = REPO / "nui" / "manager" / "routers" / "admin.py"


# ── INT-013A ────────────────────────────────────────────────────────────── #

def test_013a_init_sql_exists_and_runs_first():
    assert INIT_SQL.exists(), "00_cluster_config.sql must exist (runs first via lex order)"


def test_013a_idle_in_txn_timeout_5min():
    sql = INIT_SQL.read_text()
    assert "idle_in_transaction_session_timeout" in sql
    assert re.search(r"idle_in_transaction_session_timeout\s*=\s*'5min'", sql), (
        "cluster idle_in_transaction_session_timeout must be 5min"
    )


def test_013a_log_lock_waits_on():
    assert "log_lock_waits = on" in INIT_SQL.read_text()


def test_013a_per_role_timeouts():
    sql = INIT_SQL.read_text()
    # Manager role: 60s/5s
    assert re.search(r"nt_trading_ops.*statement_timeout\s*=\s*'60s'", sql, re.S)
    assert re.search(r"nt_trading_ops.*lock_timeout\s*=\s*'5s'", sql, re.S)
    # Strategy role: 120s statement, 60s idle-in-txn
    assert re.search(r"strategy_user.*statement_timeout\s*=\s*''120s''", sql, re.S)
    assert re.search(r"strategy_user.*idle_in_transaction_session_timeout\s*=\s*''60s''", sql, re.S)
    # Backup role: 30min statement, 120s lock-wait
    assert re.search(r"backup_user.*statement_timeout\s*=\s*'30min'", sql, re.S)
    assert re.search(r"backup_user.*lock_timeout\s*=\s*'120s'", sql, re.S)


def test_013a_apply_script_executable():
    assert APPLY_SH.exists()
    assert APPLY_SH.stat().st_mode & 0o111, "apply_pg_cluster_config.sh must be executable"


# ── INT-013B ────────────────────────────────────────────────────────────── #

def test_013b_pool_default_size_32():
    body = PG_ENDPOINTS.read_text()
    assert re.search(r'NAUTILUS_UI_PG_POOL_MAX["\s,]+["\']32["\']', body), (
        "pool default must be 32 (was 8) — sized for ~25 concurrent REST handlers"
    )


def test_013b_per_checkout_statement_timeout():
    body = PG_ENDPOINTS.read_text()
    assert "_SESSION_STATEMENT_TIMEOUT_MS" in body
    assert "60_000" in body or "60000" in body, "60s statement_timeout"
    assert "_SESSION_LOCK_TIMEOUT_MS" in body
    assert "5_000" in body or "5000" in body, "5s lock_timeout"
    # The values must actually be applied via SET in `connection()`.
    m = re.search(r"def\s+connection\(self\):.+?SET\s+statement_timeout\s*=", body, re.S)
    assert m, "connection() must SET statement_timeout on every checkout"


def test_013b_pool_watchdog_helper_exists():
    body = PG_ENDPOINTS.read_text()
    assert "def _start_pool_watchdog(" in body, "watchdog helper must exist"
    # Threshold values
    assert "0.7" in body and "0.9" in body and "0.95" in body, (
        "watchdog must have 0.7 / 0.9 / 0.95 thresholds"
    )
    # SSE alert names
    assert "pool_alert" in body
    assert "pool_recovered" in body
    assert "pool_recreated" in body


def test_013b_pool_recreate_path_present():
    body = PG_ENDPOINTS.read_text()
    assert re.search(r"def\s+recreate\(self", body), (
        "_PGConnManager.recreate() required so watchdog can rebuild a leaked pool"
    )


def test_013b_manager_starts_watchdog():
    body = MANAGER_PY.read_text()
    assert "_start_pool_watchdog" in body, (
        "manager.py must import + call _start_pool_watchdog after lifespan startup"
    )
    # Imported from pg_endpoints
    assert re.search(r"from \.?pg_endpoints import.*_start_pool_watchdog", body, re.S)


def test_013b_pool_stats_endpoint_present():
    # /api/v1/admin/pool-stats moved to routers/admin.py in A3.T1.2a.
    body = ADMIN_PY.read_text()
    assert '/pool-stats' in body, "operator-facing pool stats endpoint required"
    assert "admin_pool_stats" in body or "pool_stats" in body


# ── INT-013C ────────────────────────────────────────────────────────────── #
# pg_backup handler moved to nui/manager/routers/admin.py in A3.T1.2b.  All
# INT-013C source-greps now target ADMIN_PY rather than MANAGER_PY.

def test_013c_pg_dump_advisory_lock():
    body = ADMIN_PY.read_text()
    assert "pg_try_advisory_lock" in body, "INT-013C requires advisory-lock skip-if-running"
    assert "pg_advisory_unlock" in body, "advisory lock must be released in finally"


def test_013c_pg_dump_lock_wait_timeout():
    body = ADMIN_PY.read_text()
    assert "--lock-wait-timeout=120000" in body, (
        "INT-013C: pg_dump must use --lock-wait-timeout=120000 to fail fast under contention"
    )


def test_013c_pg_dump_wall_clock_30min():
    body = ADMIN_PY.read_text()
    # The new timeout is 1800 (30 min), up from 600 (10 min).
    # Match the specific call: communicate(timeout=1800)
    assert re.search(r"communicate\s*\(\s*timeout\s*=\s*1800\s*\)", body), (
        "INT-013C: pg_dump wall-clock timeout must be 1800s (30 min)"
    )


def test_013c_pg_dump_skip_returns_409():
    body = ADMIN_PY.read_text()
    # The skip-if-running path must return 409 Conflict so callers can treat
    # it as "another backup is already running" rather than a real failure.
    assert re.search(r"HTTPException\s*\(\s*409", body), (
        "INT-013C: skip-if-running must surface as HTTP 409"
    )
    assert "pg_backup_skipped" in body, "audit event for skipped backup required"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
