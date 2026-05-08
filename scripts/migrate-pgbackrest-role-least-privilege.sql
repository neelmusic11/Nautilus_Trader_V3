-- migrate-pgbackrest-role-least-privilege.sql
-- One-shot manual migration to downgrade an existing live `postgres` PG role
-- from SUPERUSER to the least-privilege model installed by
-- postgres/init/02a_pgbackrest_role.sql for fresh clusters.
--
-- WHEN TO RUN: After validating the privilege reduction with a full DR-drill
-- backup + restore cycle on a side cluster. This script is NOT applied
-- automatically by container init — init scripts only execute on fresh
-- clusters (empty PGDATA), so existing live clusters keep whatever the
-- legacy `02a_pgbackrest_role.sql` (pre-3.1.17) created (SUPERUSER).
--
-- HOW TO RUN (against the live cluster):
--   docker compose exec -T postgres \
--     psql -U postgres -d postgres -v ON_ERROR_STOP=1 \
--       -f /tmp/migrate-pgbackrest-role-least-privilege.sql
--
-- ROLLBACK (if pgBackRest breaks):
--   ALTER ROLE postgres WITH SUPERUSER;
--
-- All grants below are idempotent — safe to re-run.

\echo '== migrate-pgbackrest-role-least-privilege =='

-- 1. Drop SUPERUSER while keeping LOGIN + REPLICATION.
ALTER ROLE postgres WITH NOSUPERUSER LOGIN REPLICATION;

-- 2. Membership in pg_monitor for pg_stat_* views.
GRANT pg_monitor TO postgres;

-- 3. EXECUTE on backup-control functions (PG 15+ spelling, with PG 13/14 fallback).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_proc WHERE proname = 'pg_backup_start') THEN
        EXECUTE 'GRANT EXECUTE ON FUNCTION pg_backup_start(text, boolean) TO postgres';
        EXECUTE 'GRANT EXECUTE ON FUNCTION pg_backup_stop(boolean) TO postgres';
    ELSIF EXISTS (SELECT 1 FROM pg_proc WHERE proname = 'pg_start_backup') THEN
        EXECUTE 'GRANT EXECUTE ON FUNCTION pg_start_backup(text, boolean, boolean) TO postgres';
        EXECUTE 'GRANT EXECUTE ON FUNCTION pg_stop_backup(boolean, boolean) TO postgres';
    END IF;
END
$$;

GRANT EXECUTE ON FUNCTION pg_switch_wal() TO postgres;
GRANT EXECUTE ON FUNCTION pg_create_restore_point(text) TO postgres;
GRANT EXECUTE ON FUNCTION pg_ls_dir(text) TO postgres;
GRANT EXECUTE ON FUNCTION pg_stat_file(text) TO postgres;
GRANT EXECUTE ON FUNCTION pg_read_file(text, bigint, bigint) TO postgres;
GRANT EXECUTE ON FUNCTION pg_read_binary_file(text, bigint, bigint) TO postgres;

\echo '== verify =='
SELECT rolname, rolsuper, rolreplication, rolcanlogin
  FROM pg_roles
 WHERE rolname = 'postgres';

\echo 'Now run: docker compose exec backup-scheduler pgbackrest --stanza=nt_trading check'
