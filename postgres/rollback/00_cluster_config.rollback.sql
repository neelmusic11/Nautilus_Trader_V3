-- 00_cluster_config.rollback.sql — DP-41 · INT-AUDIT-039
--
-- Undoes the cluster GUC settings applied by postgres/init/00_cluster_config.sql.
--
-- Resets ALTER SYSTEM parameters to PostgreSQL built-in defaults.
-- A PG reload is required; a restart is NOT required (all are reload-safe GUCs).
--
-- Per-role RESET removes session-level overrides set in 00_cluster_config.sql.
-- backup_user role is left in place (other grants may depend on it); its
-- settings are reset to defaults.
--
-- NOTE (Plan 13): 00_cluster_config.sql also bootstraps the schema_migrations
-- ledger (idempotent CREATE TABLE IF NOT EXISTS, for byte-collation safety on
-- the musl base image). This rollback intentionally does NOT drop that table —
-- it is canonically owned by 00a_schema_migrations.sql and dropping it here
-- would destroy the ledger for every other migration. Forward/rollback
-- asymmetry is deliberate.
--
-- Run as postgres superuser:
--   docker exec -i nt-v3-postgres psql -U postgres -d postgres \
--       --no-psqlrc -v ON_ERROR_STOP=1 \
--       < postgres/rollback/00_cluster_config.rollback.sql

-- ─── Cluster-wide GUCs ────────────────────────────────────────────────────
ALTER SYSTEM RESET idle_in_transaction_session_timeout;
ALTER SYSTEM RESET log_lock_waits;
ALTER SYSTEM RESET deadlock_timeout;
ALTER SYSTEM RESET log_min_duration_statement;
SELECT pg_reload_conf();

-- ─── Per-role overrides ───────────────────────────────────────────────────
ALTER ROLE nt_trading_ops RESET statement_timeout;
ALTER ROLE nt_trading_ops RESET lock_timeout;

DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'strategy_user') THEN
    EXECUTE 'ALTER ROLE strategy_user RESET statement_timeout';
    EXECUTE 'ALTER ROLE strategy_user RESET idle_in_transaction_session_timeout';
    EXECUTE 'ALTER ROLE strategy_user RESET lock_timeout';
  END IF;
END
$$;

DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'backup_user') THEN
    EXECUTE 'ALTER ROLE backup_user RESET statement_timeout';
    EXECUTE 'ALTER ROLE backup_user RESET lock_timeout';
    -- Role is intentionally NOT dropped — other grants may depend on it.
    -- To fully remove: REVOKE pg_read_all_data FROM backup_user; DROP ROLE backup_user;
  END IF;
END
$$;

-- Verification:
-- SELECT name, setting, source FROM pg_settings
--   WHERE name IN ('idle_in_transaction_session_timeout','log_lock_waits',
--                  'deadlock_timeout','log_min_duration_statement');
-- SELECT rolname, rolconfig FROM pg_roles
--   WHERE rolname IN ('nt_trading_ops','strategy_user','backup_user');
