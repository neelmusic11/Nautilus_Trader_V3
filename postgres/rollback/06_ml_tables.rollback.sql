-- Rollback for 06_ml_tables.sql.
DROP TABLE IF EXISTS ab_test_results CASCADE;
DROP TABLE IF EXISTS ml_ekf_states   CASCADE;
