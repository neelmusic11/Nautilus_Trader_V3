from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "postgres/init/53_nt_core_portfolio_projection.sql"
ROLLBACK = ROOT / "postgres/rollback/53_nt_core_portfolio_projection.rollback.sql"


def test_projection_migration_contains_core_tables():
    sql = MIGRATION.read_text()
    assert "CREATE TABLE IF NOT EXISTS nt_core_position_snapshots" in sql
    assert "CREATE TABLE IF NOT EXISTS nt_core_closed_position_ledger" in sql
    assert "CREATE TABLE IF NOT EXISTS nt_core_portfolio_snapshots" in sql
    assert "CREATE TABLE IF NOT EXISTS nt_core_account_snapshots" in sql
    assert "UNIQUE (strategy_id, nt_position_id, ts_event, source)" in sql
    assert "strategy_id" in sql
    assert "account_id" in sql
    assert "instrument_id" in sql
    assert "currency" in sql


def test_projection_migration_grants_strategy_writer_access():
    sql = MIGRATION.read_text()
    for table in (
        "nt_core_position_snapshots",
        "nt_core_closed_position_ledger",
        "nt_core_portfolio_snapshots",
        "nt_core_account_snapshots",
    ):
        assert f"GRANT SELECT, INSERT, UPDATE ON {table} TO strategy_user;" in sql


def test_projection_rollback_is_idempotent_and_mentions_forward_migration():
    sql = ROLLBACK.read_text()
    assert "53_nt_core_portfolio_projection.sql" in "\n".join(sql.splitlines()[:5])
    for table in (
        "nt_core_account_snapshots",
        "nt_core_portfolio_snapshots",
        "nt_core_closed_position_ledger",
        "nt_core_position_snapshots",
    ):
        assert f"DROP TABLE IF EXISTS {table} CASCADE;" in sql
