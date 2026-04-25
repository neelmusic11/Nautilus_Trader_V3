-- Rollback for 23_strategy_events_permissions.sql.
-- Re-revokes any grants applied (idempotent against missing role).
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'strategy_user') THEN
    REVOKE ALL ON ALL TABLES    IN SCHEMA public FROM strategy_user;
    REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM strategy_user;
    REVOKE USAGE ON SCHEMA public                FROM strategy_user;
  END IF;
END $$;
