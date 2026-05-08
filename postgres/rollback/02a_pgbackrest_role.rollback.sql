-- Rollback for 02a_pgbackrest_role.sql.
-- Drops the `postgres` PG role created/repaired by the forward migration,
-- including the EXECUTE grants and pg_monitor membership.
--
-- After rollback, pgBackRest stanza-create and backup operations will fail
-- with `FATAL: role "postgres" does not exist` until the role is recreated
-- (e.g. by re-running 02a_pgbackrest_role.sql).
--
-- Idempotent: safe to apply against a cluster where the role is already
-- absent. DROP OWNED BY drops grants without erroring even if the role
-- already had no grants. DROP ROLE IF EXISTS handles a partial init that
-- never created the role.

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'postgres') THEN
        EXECUTE 'REVOKE pg_monitor FROM postgres';
        EXECUTE 'DROP OWNED BY postgres CASCADE';
    END IF;
END
$$;

DROP ROLE IF EXISTS postgres;
