-- Rollback for 27_manager_tables.sql.
-- Drops the 9 manager / NUI tables added at the V3 schema increment.
-- WARNING: destroys strategy registry, equity history, command queue.
DROP TABLE IF EXISTS notification_events     CASCADE;
DROP TABLE IF EXISTS pair_locks              CASCADE;
DROP TABLE IF EXISTS metadata                CASCADE;
DROP TABLE IF EXISTS nui_strategy_events     CASCADE;
DROP TABLE IF EXISTS nui_logs                CASCADE;
DROP TABLE IF EXISTS nui_commands            CASCADE;
DROP TABLE IF EXISTS nui_audit_log           CASCADE;
DROP TABLE IF EXISTS equity_snapshots        CASCADE;
DROP TABLE IF EXISTS strategies              CASCADE;
