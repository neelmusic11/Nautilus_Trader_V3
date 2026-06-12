-- Rollback for 02a_pgbackrest_role.sql.
-- Drops the `postgres` PG role created/repaired by the forward migration,
-- including the EXECUTE grants and pg_monitor membership.
--
-- After rollback, pgBackRest stanza-create and backup operations will fail
-- with `FATAL: role "postgres" does not exist` until the role is recreated
-- (e.g. by re-running 02a_pgbackrest_role.sql).
--
-- Idempotent: safe to apply against a cluster where the role is already
-- absent. DROP ROLE IF EXISTS handles a partial init that never created the role.
--
-- ⚠ NON-DESTRUCTIVE TO USER DATA — but only because of the REASSIGN below.
-- The `postgres` role OWNS `nui_audit_log` (+ `nui_audit_log_id_seq`) in the
-- nt_trading DB: init 35_audit_log_immutability.sql does
-- `ALTER TABLE nui_audit_log OWNER TO postgres` so nt_trading_ops cannot grant
-- itself write access (the immutable-ledger design). A bare
-- `DROP OWNED BY postgres CASCADE` in nt_trading would therefore DROP the audit
-- ledger and cascade to `v_audit_log` — silent data loss. We REASSIGN OWNED
-- first (ownership moves to the bootstrap superuser nt_trading_ops, the objects
-- survive), then DROP OWNED only revokes the remaining ACL grants. Re-applying
-- init 35 restores the postgres-owner immutability posture.
-- (CRITICAL fix, adversarial review 2026-06-12.)
--
-- NB: the forward migration grants the backup-control functions in BOTH the
-- nt_trading DB and the `postgres` DB (pgBackRest connects to pg1-database=postgres).
-- REASSIGN/DROP OWNED are PER-DATABASE, so we run them in both — otherwise
-- DROP ROLE fails with "role cannot be dropped because some objects depend on it".

-- Clear the role's privileges in the `postgres` DB first (it owns no objects
-- there — only ACL grants — but REASSIGN is a harmless no-op if that ever changes).
\connect postgres
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'postgres') THEN
        EXECUTE 'REASSIGN OWNED BY postgres TO nt_trading_ops';
        EXECUTE 'DROP OWNED BY postgres CASCADE';
    END IF;
END
$$;

-- Back to nt_trading: hand any postgres-owned objects (nui_audit_log!) back to
-- nt_trading_ops, revoke pg_monitor, drop remaining grants, then drop the role.
\connect nt_trading
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'postgres') THEN
        EXECUTE 'REASSIGN OWNED BY postgres TO nt_trading_ops';
        EXECUTE 'REVOKE pg_monitor FROM postgres';
        EXECUTE 'DROP OWNED BY postgres CASCADE';
    END IF;
END
$$;

DROP ROLE IF EXISTS postgres;
