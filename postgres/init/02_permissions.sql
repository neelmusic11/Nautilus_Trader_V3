-- 02_permissions.sql
-- Create strategy_user role and lock down audit_log to INSERT-only.
-- Run after 01_schema.sql (lexicographic order guarantees this).
--
-- Password is NOT set here. Set it after first start:
--   docker exec -it nautilus-postgres psql -U nautilus_user -d nautilus
--   \password strategy_user
--
-- Or via secret file (one-time):
--   docker exec nautilus-postgres bash -c \
--     "psql -U \$(cat /run/secrets/pg_user) -d nautilus \
--      -c \"ALTER ROLE strategy_user PASSWORD '\$(cat /run/secrets/pg_strategy_password)'\""
--
-- IMPORTANT: Never pass the password via -c inline in shell — it appears in
-- process list and shell history. Use \password or the secret-file approach.

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'strategy_user') THEN
        CREATE ROLE strategy_user LOGIN;  -- password set via ALTER ROLE, never in SQL file
    END IF;
END
$$;

GRANT CONNECT ON DATABASE nt_trading TO strategy_user;
GRANT USAGE ON SCHEMA public TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

-- Audit log: INSERT only — no UPDATE, no DELETE (append-only integrity)
REVOKE UPDATE, DELETE ON audit_log FROM strategy_user;

-- Capital pool log: also append-only (same integrity guarantee as audit_log)
-- Strategies may INSERT but never UPDATE or DELETE historical allocation records.
REVOKE UPDATE, DELETE ON capital_pool_log FROM strategy_user;

-- A/B test results: append-only — outcomes must not be edited after logging.
-- EKF states: UPDATE is permitted (checkpoint overwrites on each fill).
REVOKE DELETE ON ab_test_results FROM strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('02_permissions.sql', '7def3ea92a577e2b469fb4efe41a1fd7') ON CONFLICT DO NOTHING;
