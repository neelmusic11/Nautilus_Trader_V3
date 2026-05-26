-- 02b_schema_migrations_grants.sql — grants for the schema_migrations ledger.
-- (AUD-021 + AUD-023 closure, A2.T3 Commit 1/5).
--
-- Runs AFTER 02_permissions.sql (where strategy_user is created via DO block)
-- and AFTER 02a_pgbackrest_role.sql (postgres role). nt_trading_ops is the
-- bootstrap role created by the postgres docker image entrypoint via the
-- POSTGRES_USER env var, so it always exists by the time any /init/*.sql
-- runs. We still gate every GRANT with a role-existence check so a future
-- deploy that changes role naming doesn't abort the init script under
-- `psql -v ON_ERROR_STOP=1` (Round-1 audit Lens-1 design-level finding).

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nt_trading_ops') THEN
        GRANT SELECT, INSERT ON schema_migrations TO nt_trading_ops;
    ELSE
        RAISE NOTICE '[02b_schema_migrations_grants] nt_trading_ops role missing — skipping GRANT';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'strategy_user') THEN
        GRANT SELECT ON schema_migrations TO strategy_user;
    ELSE
        RAISE NOTICE '[02b_schema_migrations_grants] strategy_user role missing — skipping GRANT';
    END IF;
END
$$;

INSERT INTO schema_migrations(filename, checksum) VALUES ('02b_schema_migrations_grants.sql', '33635eeed33fb83b8217cb241f0f52b6') ON CONFLICT DO NOTHING;
