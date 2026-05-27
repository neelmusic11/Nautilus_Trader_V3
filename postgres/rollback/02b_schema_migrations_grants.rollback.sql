-- 02b_schema_migrations_grants.rollback.sql — undoes 02b_schema_migrations_grants.sql.
-- (AUD-021 + AUD-023 closure, A2.T3 Commit 1/5; rollback added 2026-05-26.)
--
-- Revokes the GRANT SELECT/INSERT on schema_migrations issued by the
-- forward migration.  Role-existence guarded so a rollback against a
-- cluster where the roles were already torn down does not error.
--
-- Run BEFORE 00a rollback (the table still needs to exist for REVOKE).
--
-- Run as postgres superuser:
--   docker exec -i nt-v3-postgres psql -U postgres -d nt_trading \
--       --no-psqlrc -v ON_ERROR_STOP=1 \
--       < postgres/rollback/02b_schema_migrations_grants.rollback.sql

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nt_trading_ops') THEN
        REVOKE INSERT, SELECT ON schema_migrations FROM nt_trading_ops;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'strategy_user') THEN
        REVOKE SELECT ON schema_migrations FROM strategy_user;
    END IF;
EXCEPTION
    WHEN undefined_table THEN
        RAISE NOTICE '[02b_schema_migrations_grants.rollback] schema_migrations table missing — nothing to revoke';
END
$$;
