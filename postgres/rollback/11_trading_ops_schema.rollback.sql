-- Rollback for 11_trading_ops_schema.sql.
-- WARNING: destroys all live_trades / fills / strategy state.
DROP TABLE IF EXISTS health_events       CASCADE;
DROP TABLE IF EXISTS strategy_state      CASCADE;
DROP TABLE IF EXISTS live_trades         CASCADE;
DROP TABLE IF EXISTS position_snapshots  CASCADE;
DROP TABLE IF EXISTS fills               CASCADE;
DROP TABLE IF EXISTS order_attempts      CASCADE;
DROP TABLE IF EXISTS commands            CASCADE;
DROP TABLE IF EXISTS audit_log           CASCADE;
DROP TABLE IF EXISTS calibration_history CASCADE;
DROP TABLE IF EXISTS ml_ekf_states       CASCADE;
DROP TABLE IF EXISTS ab_test_results     CASCADE;
