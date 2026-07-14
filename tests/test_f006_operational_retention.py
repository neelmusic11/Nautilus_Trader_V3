"""F-006 — retention for unbounded operational/log tables (redesign M3 + Plan 14 S3).

`postgres/init/42_operational_log_retention.sql` installs `prune_operational_logs()`
— the authoritative prune logic for the operational/log tables that had NO
retention (PG Audit RS-005/006/007/008): equity_snapshots, notification_events,
TERMINAL nui_commands, and — since Plan 14 S3 (gate E1) — the unified `events`
table per CATEGORY (strategy 7d, nui_strategy 30d, component_state 30d), which
absorbed the former strategy_events / nui_strategy_events / component_state_log
tables. Categories that had no retention before the merge (regime, cache_integrity,
signal, reconciliation, position_check, instrument_status, timestamp_audit, health)
remain UNPRUNED, exactly as before. nui_audit_log is deliberately excluded
(immutable/hash-chained, REVOKE ALL from the ops role). Scheduling is wired in
postgres/scheduler/crontab.

Structural tests pin the function shape, the scope (which tables/categories;
nui_audit_log excluded; nui_commands terminal-only; epoch-double vs timestamptz
predicates), the rollback, the ledger/count, and the cron wiring. The behavioural
test runs the REAL function (parsed from the migration) against SHADOW tables in a
throwaway schema inside an UNCOMMITTED transaction, with search_path set to ONLY
that schema — so a forgotten shadow errors ("relation does not exist") instead of
ever touching the real, frozen operational tables, and the final ROLLBACK leaves
zero trace. It proves only age-eligible rows are pruned, an UNPRUNED `events`
category (regime) is left intact, and active nui_commands (pending/processing) are
preserved. Skips only when the container is unreachable (paired with the structural
tests). The live nightly-prune runtime proof defers to Re-Arm.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MIGRATION = REPO / "postgres" / "init" / "42_operational_log_retention.sql"
ROLLBACK = REPO / "postgres" / "rollback" / "42_operational_log_retention.rollback.sql"
CRONTAB = REPO / "postgres" / "scheduler" / "crontab"


def _function_ddl() -> str:
    """Extract the CREATE OR REPLACE FUNCTION ... $fn$; block from the migration
    so the behavioural test runs the REAL function body, not a copy."""
    src = MIGRATION.read_text(encoding="utf-8")
    m = re.search(r"CREATE OR REPLACE FUNCTION prune_operational_logs.*?\$fn\$;", src, re.DOTALL)
    assert m, "could not extract prune_operational_logs DDL from migration"
    return m.group(0)


# -- always-on: shape + scope -----------------------------------------------

def test_migration_transactional_and_ledgered():
    src = MIGRATION.read_text(encoding="utf-8")
    assert "BEGIN;" in src and "COMMIT;" in src
    assert "schema_migrations" in src and "42_operational_log_retention.sql" in src


def test_function_excludes_nui_audit_log():
    # nui_audit_log is immutable/hash-chained + REVOKE ALL from the ops role.
    # It must NEVER appear in a DELETE here.
    ddl = _function_ddl()
    assert "nui_audit_log" not in ddl, "F-006 must NOT prune the immutable audit log"


def test_nui_commands_prune_is_terminal_only():
    # pending/processing are in-flight operator commands — never pruned.
    ddl = _function_ddl()
    m = re.search(r"DELETE FROM nui_commands.*?;", ddl, re.DOTALL)
    assert m, "no nui_commands DELETE found"
    stmt = m.group(0)
    assert "status IN ('done', 'failed')" in stmt, stmt
    assert "pending" not in stmt and "processing" not in stmt, (
        "nui_commands prune must not reference pending/processing as deletable"
    )


def test_epoch_double_tables_use_extract_epoch():
    # equity_snapshots/notification_events/nui_commands store epoch doubles;
    # comparing them to a timestamptz cutoff would be a type error / silently
    # wrong. They must compare via extract(epoch FROM ...).
    ddl = _function_ddl()
    for tbl in ("equity_snapshots", "notification_events", "nui_commands"):
        m = re.search(rf"DELETE FROM {tbl}.*?;", ddl, re.DOTALL)
        assert m and "extract(epoch" in m.group(0).lower(), f"{tbl} not using epoch predicate"


def test_events_category_prune_is_per_category_and_timestamptz():
    # Plan 14 S3: the former strategy_events / nui_strategy_events /
    # component_state_log are now categories in the unified `events` table.
    # events.created_at is timestamptz → the predicate must be timestamptz
    # (created_at < now() - make_interval), NOT extract(epoch). And each DELETE
    # must be scoped to exactly one category so the never-retained categories
    # (regime/signal/…) are not swept.
    ddl = _function_ddl()
    events_deletes = re.findall(r"DELETE FROM events.*?;", ddl, re.DOTALL)
    assert len(events_deletes) == 3, f"expected 3 per-category events DELETEs, got {len(events_deletes)}"
    seen_categories = set()
    for stmt in events_deletes:
        cat = re.search(r"category\s*=\s*'(\w+)'", stmt)
        assert cat, f"events DELETE not scoped to a category: {stmt}"
        seen_categories.add(cat.group(1))
        assert "extract(epoch" not in stmt.lower(), (
            f"events.created_at is timestamptz — must not use extract(epoch): {stmt}"
        )
        assert "make_interval" in stmt, f"events DELETE missing make_interval predicate: {stmt}"
    assert seen_categories == {"strategy", "nui_strategy", "component_state"}, seen_categories


def test_rollback_drops_function_idempotently():
    src = ROLLBACK.read_text(encoding="utf-8")
    assert "DROP FUNCTION IF EXISTS prune_operational_logs(" in src


def test_cron_wires_the_prune_job():
    # U-OPS-oplog-vacuum: the prune + VACUUM reclaim now live in the
    # operational-log-trim.sh wrapper (VACUUM cannot run inside the plpgsql
    # function), so the crontab wires the SCRIPT under the job name and the
    # SCRIPT owns the prune call + the reclaim.
    src = CRONTAB.read_text(encoding="utf-8")
    # Assert an ACTIVE (non-comment) cron line that routes through
    # scheduler-run.sh (flock + priv-drop + per-job log) → the wrapper script.
    # Matching bare strings would also hit the comment block, so the job could
    # be deleted/commented and the test still pass (false confidence).
    active = [
        ln for ln in src.splitlines()
        if ln.strip() and not ln.lstrip().startswith("#")
        and "/opt/scheduler-run.sh operational-log-trim" in ln
        and "operational-log-trim.sh" in ln
    ]
    assert len(active) == 1, (
        "expected exactly one ACTIVE cron line routing scheduler-run.sh "
        f"operational-log-trim → operational-log-trim.sh; found {len(active)}"
    )

    script = (REPO / "scripts" / "operational-log-trim.sh").read_text(encoding="utf-8")
    assert "prune_operational_logs()" in script, "wrapper must call the prune function"
    assert "VACUUM (PARALLEL 0, ANALYZE)" in script, (
        "wrapper must reclaim the pruned tables with an explicit serial VACUUM"
    )


# -- behavioural: real function prunes only eligible rows, keeps active ------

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
def test_prune_deletes_only_eligible_and_keeps_active():
    fn = _function_ddl()
    # Everything runs inside ONE uncommitted transaction in a throwaway schema,
    # with search_path = that schema ONLY (public excluded → any unshadowed
    # table errors instead of hitting the real frozen table). Final ROLLBACK
    # leaves no trace. The `events` shadow carries the minimal columns the
    # function touches (category, created_at timestamptz).
    blob = f"""
BEGIN;
CREATE SCHEMA f006_test;
SET LOCAL search_path TO f006_test;

CREATE TABLE equity_snapshots (id bigserial, ts double precision);
CREATE TABLE notification_events (id bigserial, created_at double precision, status text);
CREATE TABLE events (id bigserial, category text, created_at timestamptz);
CREATE TABLE nui_commands (id bigserial, status text, issued_at double precision, completed_at double precision);

{fn}

-- equity (90d): 3 old + 2 recent -> keep 2
INSERT INTO equity_snapshots (ts) SELECT extract(epoch FROM now() - interval '200 days') FROM generate_series(1,3);
INSERT INTO equity_snapshots (ts) SELECT extract(epoch FROM now() - interval '10 days') FROM generate_series(1,2);
-- notification (90d): 3 old + 2 recent -> keep 2
INSERT INTO notification_events (created_at) SELECT extract(epoch FROM now() - interval '200 days') FROM generate_series(1,3);
INSERT INTO notification_events (created_at) SELECT extract(epoch FROM now() - interval '10 days') FROM generate_series(1,2);
-- events:strategy (7d): 3 old @30d + 2 recent @2d -> keep 2
INSERT INTO events (category, created_at) SELECT 'strategy', now() - interval '30 days' FROM generate_series(1,3);
INSERT INTO events (category, created_at) SELECT 'strategy', now() - interval '2 days' FROM generate_series(1,2);
-- events:nui_strategy (30d): 3 old @200d + 2 recent @5d -> keep 2
INSERT INTO events (category, created_at) SELECT 'nui_strategy', now() - interval '200 days' FROM generate_series(1,3);
INSERT INTO events (category, created_at) SELECT 'nui_strategy', now() - interval '5 days' FROM generate_series(1,2);
-- events:component_state (30d): 3 old @200d + 2 recent @5d -> keep 2
INSERT INTO events (category, created_at) SELECT 'component_state', now() - interval '200 days' FROM generate_series(1,3);
INSERT INTO events (category, created_at) SELECT 'component_state', now() - interval '5 days' FROM generate_series(1,2);
-- events:regime (UNPRUNED category): 3 ancient rows -> ALL kept (proves per-category scoping)
INSERT INTO events (category, created_at) SELECT 'regime', now() - interval '400 days' FROM generate_series(1,3);
-- nui_commands (30d): old done x2 + old failed x1 -> DELETE; old pending x2 +
-- old processing x1 -> KEEP (active); recent done x1 -> KEEP -> keep 4 (3 active + 1 recent)
INSERT INTO nui_commands (status, completed_at) SELECT 'done', extract(epoch FROM now() - interval '200 days') FROM generate_series(1,2);
INSERT INTO nui_commands (status, completed_at) SELECT 'failed', extract(epoch FROM now() - interval '200 days');
INSERT INTO nui_commands (status, issued_at) SELECT 'pending', extract(epoch FROM now() - interval '200 days') FROM generate_series(1,2);
INSERT INTO nui_commands (status, issued_at) SELECT 'processing', extract(epoch FROM now() - interval '200 days');
INSERT INTO nui_commands (status, completed_at) SELECT 'done', extract(epoch FROM now() - interval '5 days');

SELECT 'PRUNE ' || tbl || ' ' || deleted FROM prune_operational_logs();

SELECT 'KEPT equity_snapshots ' || count(*) FROM equity_snapshots;
SELECT 'KEPT notification_events ' || count(*) FROM notification_events;
SELECT 'KEPT events:strategy ' || count(*) FROM events WHERE category = 'strategy';
SELECT 'KEPT events:nui_strategy ' || count(*) FROM events WHERE category = 'nui_strategy';
SELECT 'KEPT events:component_state ' || count(*) FROM events WHERE category = 'component_state';
SELECT 'KEPT events:regime ' || count(*) FROM events WHERE category = 'regime';
SELECT 'KEPT nui_commands ' || count(*) || ' active ' || count(*) FILTER (WHERE status IN ('pending','processing')) FROM nui_commands;
ROLLBACK;
"""
    out = _run_sql(blob)

    # deleted counts reported by the function
    assert "PRUNE equity_snapshots 3" in out, out
    assert "PRUNE notification_events 3" in out, out
    assert "PRUNE events:strategy 3" in out, out
    assert "PRUNE events:nui_strategy 3" in out, out
    assert "PRUNE events:component_state 3" in out, out
    assert "PRUNE nui_commands 3" in out, out  # 2 done + 1 failed, NOT the 3 active

    # surviving rows
    assert "KEPT equity_snapshots 2" in out, out
    assert "KEPT notification_events 2" in out, out
    assert "KEPT events:strategy 2" in out, out
    assert "KEPT events:nui_strategy 2" in out, out
    assert "KEPT events:component_state 2" in out, out
    # the unpruned 'regime' category is left fully intact despite being ancient
    assert "KEPT events:regime 3" in out, out
    # 4 kept = 3 active (2 pending + 1 processing, all OLD but preserved) + 1 recent done
    assert "KEPT nui_commands 4 active 3" in out, out
