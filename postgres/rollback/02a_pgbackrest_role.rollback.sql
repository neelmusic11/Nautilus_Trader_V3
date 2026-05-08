-- Rollback for 02a_pgbackrest_role.sql.
-- Drops the `postgres` PG role created/repaired by the forward migration.
-- After rollback, pgBackRest stanza-create and backup operations will fail
-- with `FATAL: role "postgres" does not exist` until the role is recreated
-- (e.g. by re-running 02a_pgbackrest_role.sql).
--
-- Idempotent: safe to apply against a cluster where the role is already
-- absent. Uses DROP ROLE IF EXISTS so a partial init that didn't reach 02a
-- doesn't fail this rollback either.

DROP ROLE IF EXISTS postgres;
