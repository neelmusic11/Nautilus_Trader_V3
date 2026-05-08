-- 02a_pgbackrest_role.sql
-- Create the `postgres` PG role that pgBackRest connects as, using the
-- least-privilege model documented at
-- https://pgbackrest.org/user-guide.html#quickstart/configure-stanza
--
-- pgBackRest config (postgres/pgbackrest.conf) sets `pg1-user=postgres` and
-- relies on local peer-auth: pg_hba.conf maps the OS user `postgres`
-- (UID 70 inside the postgres image, present by default) to the PG role of
-- the same name.
--
-- Privilege model (PG 15+):
--   • LOGIN         — required to authenticate.
--   • REPLICATION   — required to connect to the WAL stream (walsender).
--   • pg_monitor    — read pg_stat_* / pg_replication_slots / pg_stat_replication.
--   • EXECUTE on    — pg_backup_start, pg_backup_stop, pg_switch_wal,
--                     pg_create_restore_point, pg_ls_dir, pg_stat_file,
--                     pg_read_file, pg_read_binary_file.
--
-- We deliberately do NOT grant SUPERUSER. Prior to [3.1.17] this role was
-- SUPERUSER + REPLICATION; reduced to least-privilege to limit blast radius
-- if the backup-scheduler container is compromised. The pgbackrest binary
-- still reads PGDATA files via the OS-level `postgres` user, not via the
-- PG protocol, so file-level reads are unaffected by this reduction.
--
-- The official postgres docker image only auto-creates the role specified by
-- $POSTGRES_USER (we use `nt_trading_ops`). It does NOT also create a
-- `postgres` role — so we create it idempotently here. Without this, every
-- `pgbackrest backup` invocation fails with:
--   FATAL: role "postgres" does not exist
--
-- Init scripts only run on fresh cluster bootstrap (empty PGDATA). For an
-- existing live cluster that still has the legacy SUPERUSER `postgres`
-- role, run scripts/migrate-pgbackrest-role-least-privilege.sql by hand
-- after validating the new privilege set with a full DR-drill cycle.
--
-- Incident reference: OPS-PGBACKREST-001 (2026-05-02 → 2026-05-08).

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'postgres') THEN
        CREATE ROLE postgres WITH LOGIN REPLICATION;
    ELSE
        -- Fresh cluster only: enforce the minimum required attributes.
        -- We do not strip SUPERUSER here — that path is gated to the manual
        -- migration script, which the operator runs after a DR-drill smoke
        -- proves the smaller grant set works end-to-end.
        ALTER ROLE postgres WITH LOGIN REPLICATION;
    END IF;
END
$$;

-- Membership in the pg_monitor predefined role (read pg_stat_* views).
GRANT pg_monitor TO postgres;

-- EXECUTE grants on the backup-control functions. PG 15+ uses the
-- pg_backup_start/stop spelling; pg 13–14 used pg_start_backup/pg_stop_backup.
-- pgBackRest 2.50+ supports both. We grant whichever exists.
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
