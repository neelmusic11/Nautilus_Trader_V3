-- Rollback for 28_telegram_relay_tables.sql.
DROP INDEX IF EXISTS idx_command_log_state;
DROP INDEX IF EXISTS idx_command_log_strategy;
DROP TABLE IF EXISTS relay_state CASCADE;
DROP TABLE IF EXISTS command_log CASCADE;
