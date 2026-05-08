-- 02a_pgbackrest_role.sql
-- Create the `postgres` PG role that pgBackRest connects as.
--
-- pgBackRest config (postgres/pgbackrest.conf) sets `pg1-user=postgres` and
-- relies on local peer-auth: pg_hba.conf maps the OS user `postgres`
-- (UID 70 inside the postgres image, present by default) to the PG role of
-- the same name. The role needs LOGIN, SUPERUSER (file-level reads on
-- pg_wal/PGDATA), and REPLICATION (start/stop backup, walsender).
--
-- TODO(security): PG 13+ supports a non-superuser pgBackRest role via
-- GRANT EXECUTE on pg_backup_start/_stop, pg_switch_wal, pg_read_binary_file,
-- plus pg_monitor + REPLICATION. Reducing here requires regenerating the
-- stanza and validating a full backup/restore cycle, so keep SUPERUSER for
-- [3.1.16] and tackle the privilege reduction in a dedicated PR after a DR
-- drill confirms the smaller grant set works end-to-end.
--
-- The official postgres docker image only auto-creates the role specified by
-- $POSTGRES_USER (we use `nt_trading_ops`). It does NOT also create a
-- `postgres` role — so we create it idempotently here. Without this, every
-- `pgbackrest backup` invocation fails with:
--   FATAL: role "postgres" does not exist
--
-- Incident reference: OPS-PGBACKREST-001 (2026-05-02 → 2026-05-08).
-- The role had been created out-of-band on 2026-05-01 to support the
-- cf89cc2 config switch from `pg1-user=nt_trading_ops` to
-- `pg1-user=postgres`, but was lost in a subsequent recovery. This file
-- locks the role into versioned init so a future cluster rebuild restores
-- pgBackRest correctly without manual intervention.

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'postgres') THEN
        CREATE ROLE postgres WITH LOGIN SUPERUSER REPLICATION;
    ELSE
        -- Role exists but may lack required attributes (e.g. after a restore
        -- or manual role creation without full privileges). Enforce them.
        ALTER ROLE postgres WITH LOGIN SUPERUSER REPLICATION;
    END IF;
END
$$;
