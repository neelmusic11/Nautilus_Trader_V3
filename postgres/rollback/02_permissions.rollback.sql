-- Rollback for 02_permissions.sql.
-- Revokes the strategy_user grants. Idempotent; safe to run if role doesn't exist.

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'strategy_user') THEN
    REVOKE ALL ON ALL TABLES    IN SCHEMA public FROM strategy_user;
    REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM strategy_user;
    REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM strategy_user;
    REVOKE ALL ON SCHEMA public                  FROM strategy_user;
    REVOKE ALL ON DATABASE nt_trading            FROM strategy_user;
  END IF;
END $$;
