"""Static contract for trusted, post-restart drawdown baselines."""
from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "postgres" / "init" / "57_restart_drawdown_baselines.sql"
ROLLBACK = ROOT / "postgres" / "rollback" / "57_restart_drawdown_baselines.rollback.sql"
TIMESTAMP_MIGRATION = ROOT / "alembic" / "versions" / "005_timestamp_convention.py"
TABLE = "strategy_restart_drawdown_events"


def _sql() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def test_restart_baseline_migration_owns_one_typed_event_table() -> None:
    sql = _sql()
    assert sql.count(f"CREATE TABLE IF NOT EXISTS public.{TABLE}") == 1
    for pattern in (
        r"\bid\s+UUID\s+PRIMARY KEY",
        r"\bstrategy_id\s+TEXT\s+NOT NULL",
        r"\bcontainer_id\s+TEXT\s+NOT NULL",
        r"\bexpected_client_addr\s+INET\s+NOT NULL",
        r"\brestart_source\s+TEXT\s+NOT NULL",
        r"\brequested_at\s+TIMESTAMPTZ\s+NOT NULL",
        r"\brestart_succeeded_at\s+TIMESTAMPTZ",
        r"\bregistered_at\s+TIMESTAMPTZ",
        r"\bregistration_marker\s+UUID",
        r"\bfirst_snapshot_id\s+BIGINT",
        r"\bbaseline_equity\s+NUMERIC\(20,\s*8\)",
        r"\bstate\s+TEXT\s+NOT NULL",
        r"\bversion\s+BIGINT\s+NOT NULL\s+DEFAULT 1",
    ):
        assert re.search(pattern, sql), pattern


def test_restart_baseline_migration_has_safety_invariants_and_active_uniqueness() -> None:
    sql = _sql()
    assert "REFERENCES public.strategies(id) ON DELETE RESTRICT" in sql
    assert "REFERENCES public.equity_snapshots(id) ON DELETE RESTRICT" in sql
    for state in ("PENDING", "ACTUATED", "ESTABLISHED", "FAILED", "EXPIRED"):
        assert f"'{state}'" in sql
    assert "CHECK (version > 0)" in sql
    assert "baseline_equity < 'Infinity'::numeric" in sql
    assert "state = 'ESTABLISHED'" in sql
    assert "restart_succeeded_at IS NOT NULL" in sql
    assert "registered_at IS NOT NULL" in sql
    assert "first_snapshot_id IS NOT NULL" in sql
    assert "WHERE state IN (''PENDING'', ''ACTUATED'')" in sql
    assert "CREATE UNIQUE INDEX IF NOT EXISTS" not in sql
    assert "CREATE UNIQUE INDEX idx_strategy_restart_drawdown_events_one_actionable" in sql
    assert "idx_strategy_restart_drawdown_events_one_actionable" in sql
    assert "pg_catalog.pg_get_indexdef" in sql
    assert "restart-drawdown-57:index:" in sql


def test_newest_event_queries_have_an_owned_non_partial_covering_index() -> None:
    sql = _sql()
    index_name = "idx_strategy_restart_drawdown_events_newest"
    assert sql.count("ORDER BY requested_at DESC, id DESC") == 2
    create_block = sql.split(
        f"'public.{index_name}'", maxsplit=2
    )[2].split("END IF;", maxsplit=1)[0]
    assert f"'CREATE INDEX {index_name} '" in create_block
    assert "'ON public.strategy_restart_drawdown_events '" in create_block
    assert "'(strategy_id, requested_at DESC, id DESC)'" in create_block
    assert "WHERE" not in create_block
    assert f"public.{index_name}" in sql
    assert "restart-drawdown-57:newest-index:" in sql
    assert "pg_catalog.pg_get_indexdef(newest_index_oid) IS DISTINCT FROM" in sql
    assert f"DROP INDEX public.{index_name};" in ROLLBACK.read_text(encoding="utf-8")


def test_snapshot_finalizer_is_atomic_and_preserves_lifetime_peak() -> None:
    sql = _sql()
    assert "CREATE OR REPLACE FUNCTION public.finalize_restart_drawdown_baseline_from_snapshot()" in sql
    assert "FOR UPDATE" in sql, "parent strategy lock must precede actionable-event selection"
    assert "PERFORM 1\n      FROM public.strategies" in sql
    assert "NEW.equity <= 0" in sql
    assert "NEW.equity::numeric >= 'Infinity'::numeric" in sql
    assert "pg_catalog.statement_timestamp()" in sql
    assert "snapshot_statement_at <= restart_event.registered_at" in sql
    assert "snapshot_statement_at <= restart_event.restart_succeeded_at" not in sql
    assert "NEW.ts_ns" not in sql
    assert "registration_marker IS NULL" in sql
    assert "pg_catalog.inet_client_addr()" in sql
    assert "expected_client_addr" in sql
    assert "nt-v3-nautilus-net" in sql
    assert "strategy-net" in sql
    assert "state = 'ESTABLISHED'" in sql
    assert "first_snapshot_id = NEW.id" in sql
    assert "baseline_equity = NEW.equity::numeric" in sql
    assert "CREATE TRIGGER trg_finalize_restart_drawdown_baseline" in sql
    assert "equity_peak" not in sql


def test_registration_handoff_is_captured_from_the_replacement_runtime() -> None:
    sql = _sql()
    assert (
        "CREATE OR REPLACE FUNCTION "
        "public.capture_restart_registration_from_strategy()"
    ) in sql
    assert "SECURITY DEFINER" in sql
    assert "registration_statement_at TIMESTAMPTZ := pg_catalog.statement_timestamp()" in sql
    assert "registration_client_addr INET := pg_catalog.inet_client_addr()" in sql
    assert "registration_client_addr IS NULL" in sql
    assert "registration_client_addr IS DISTINCT FROM restart_event.expected_client_addr" in sql
    assert "restart_event.state <> 'ACTUATED'" in sql
    assert "restart_event.registered_at IS NOT NULL" in sql
    assert "registration_statement_at <= restart_event.restart_succeeded_at" in sql
    assert "registration_statement_at >= restart_event.expires_at" in sql
    assert "registered_at = registration_statement_at" in sql
    assert "registration_marker = pg_catalog.gen_random_uuid()" in sql
    assert "version = version + 1" in sql
    assert "CREATE TRIGGER trg_capture_restart_registration" in sql
    assert "AFTER INSERT OR UPDATE OF registered_at ON public.strategies" in sql
    assert "AFTER INSERT OR UPDATE ON public.strategies" not in sql
    assert "NEW.registered_at IS NOT DISTINCT FROM OLD.registered_at" in sql
    assert "FOR EACH ROW EXECUTE FUNCTION public.capture_restart_registration_from_strategy()" in sql


def test_timestamp_migration_temporarily_removes_and_restores_registration_trigger() -> None:
    migration = TIMESTAMP_MIGRATION.read_text(encoding="utf-8")
    assert migration.count("op.execute(_DROP_RESTART_REGISTRATION_TRIGGER)") == 2
    assert migration.count("op.execute(_RECREATE_RESTART_REGISTRATION_TRIGGER)") == 2
    for function_name in (
        "def upgrade() -> None:",
        "def downgrade() -> None:",
    ):
        body = migration.split(function_name, maxsplit=1)[1].split("\ndef ", maxsplit=1)[0]
        drop_at = body.index("op.execute(_DROP_RESTART_REGISTRATION_TRIGGER)")
        alter_at = body.index('"ALTER TABLE strategies "')
        recreate_at = body.index("op.execute(_RECREATE_RESTART_REGISTRATION_TRIGGER)")
        assert drop_at < alter_at < recreate_at
    assert "AFTER INSERT OR UPDATE OF registered_at ON public.strategies" in migration
    assert "restart-drawdown-57:registration-trigger:" in migration


def test_restart_baseline_mutations_are_trusted_only_and_ledgered() -> None:
    sql = _sql()
    assert f"REVOKE ALL ON TABLE public.{TABLE} FROM strategy_user" in sql
    assert f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{TABLE} TO nt_trading_ops" in sql
    assert "REVOKE ALL ON FUNCTION public.finalize_restart_drawdown_baseline_from_snapshot() FROM PUBLIC" in sql
    assert "REVOKE ALL ON FUNCTION public.capture_restart_registration_from_strategy() FROM PUBLIC" in sql
    assert (
        "INSERT INTO public.schema_migrations(filename, checksum) VALUES "
        "('57_restart_drawdown_baselines.sql'"
    ) in sql
    assert ROLLBACK.exists()


def test_forward_migration_refuses_unowned_lookalikes_before_replacing_objects() -> None:
    sql = _sql()
    assert "pre-existing migration-57 object without ledger ownership marker" not in sql
    assert "FROM public.schema_migrations" in sql
    assert "pg_catalog.to_regclass(" in sql
    assert "'public.strategy_restart_drawdown_events'" in sql
    assert "pg_catalog.to_regprocedure(" in sql
    assert "pg_catalog.pg_trigger" in sql
    assert "pg_catalog.obj_description" in sql
    assert "pg_catalog.pg_get_functiondef" in sql
    assert "pg_catalog.pg_get_triggerdef" in sql
    assert "restart-drawdown-57:function:" in sql
    assert "restart-drawdown-57:trigger:" in sql
    assert "restart-drawdown-57:table:" in sql
    assert "table_oid::TEXT" in sql
    assert "function_oid::TEXT" in sql
    assert "trigger_oid::TEXT" in sql
    assert "migration-57 object provenance mismatch" in sql
    assert "migration-57 index provenance mismatch" in sql
    assert "has_ledger_marker OR objects_present" in sql
    assert "IS DISTINCT FROM expected_marker" in sql
    assert "IS DISTINCT FROM (" in sql
    assert not re.search(r"obj_description\([^)]*\)\s*<>", sql, re.S)


def test_rollback_requires_explicit_record_deletion_consent_and_migration_ownership() -> None:
    rollback = ROLLBACK.read_text(encoding="utf-8")
    assert re.search(
        r"pg_catalog\.current_setting\(\s*'nt_v3\.allow_restart_drawdown_record_deletion', true\s*\)",
        rollback,
    )
    assert "SET LOCAL nt_v3.allow_restart_drawdown_record_deletion = 'on'" in rollback
    assert "FROM public.strategy_restart_drawdown_events" in rollback
    assert "rollback refused: restart drawdown event records exist" in rollback
    assert "FROM public.schema_migrations" in rollback
    assert "rollback refused: migration 57 ownership marker is absent" not in rollback
    assert "pg_catalog.obj_description" in rollback
    assert "pg_catalog.pg_get_functiondef" in rollback
    assert "pg_catalog.pg_get_triggerdef" in rollback
    assert "table_oid::TEXT" in rollback
    assert "function_oid::TEXT" in rollback
    assert "trigger_oid::TEXT" in rollback
    assert "rollback refused: migration-57 object provenance mismatch" in rollback
    assert "rollback refused: migration-57 index provenance mismatch" in rollback
    assert "IS DISTINCT FROM expected_marker" in rollback
    assert "IS DISTINCT FROM (" in rollback
    assert not re.search(r"obj_description\([^)]*\)\s*<>", rollback, re.S)
    assert "DROP TABLE public.strategy_restart_drawdown_events;" in rollback
    assert "DROP TABLE IF EXISTS public.strategy_restart_drawdown_events;" not in rollback
    assert "DROP TRIGGER IF EXISTS trg_capture_restart_registration ON public.strategies;" in rollback
    assert "DROP FUNCTION IF EXISTS public.capture_restart_registration_from_strategy();" in rollback
