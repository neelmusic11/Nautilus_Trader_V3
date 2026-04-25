-- Rollback for 01_schema.sql.
-- Drops the core trading-ops tables. WARNING: destroys all trading state.
-- Use only when reverting a fresh deploy; never on a populated production DB
-- without first running ./scripts/backup.sh.

ALTER TABLE IF EXISTS position_snapshots DROP COLUMN IF EXISTS reserved_usdt;
DROP TABLE IF EXISTS regime_log              CASCADE;
DROP TABLE IF EXISTS position_snapshots      CASCADE;
DROP TABLE IF EXISTS order_attempts          CASCADE;
DROP TABLE IF EXISTS ml_ekf_states           CASCADE;
DROP TABLE IF EXISTS fills                   CASCADE;
DROP TABLE IF EXISTS commands                CASCADE;
DROP TABLE IF EXISTS capital_pool_log        CASCADE;
DROP TABLE IF EXISTS capital_pool_config     CASCADE;
DROP TABLE IF EXISTS capital_pool            CASCADE;
DROP TABLE IF EXISTS calibration_history     CASCADE;
DROP TABLE IF EXISTS audit_log               CASCADE;
DROP TABLE IF EXISTS ab_test_results         CASCADE;
