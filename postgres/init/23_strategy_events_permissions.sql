-- 23_strategy_events_permissions.sql
-- Ensure strategy_user can execute trigger-driven writes into strategy_events.
-- This closes privilege gaps introduced when tables were created after
-- 02_permissions.sql ran in older environments.

GRANT USAGE ON SCHEMA public TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

-- Keep privileges forward-compatible for tables/sequences created later.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
GRANT SELECT, INSERT, UPDATE ON TABLES TO strategy_user;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
GRANT USAGE, SELECT ON SEQUENCES TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('23_strategy_events_permissions.sql', '36ded8f02ff88cf13600b78536841acd') ON CONFLICT DO NOTHING;
