-- Rollback for 21_sprint7_schema.sql.
DROP TRIGGER IF EXISTS trg_signal_event         ON signal_events;
DROP TRIGGER IF EXISTS trg_reconciliation_event ON reconciliation_events;
DROP FUNCTION IF EXISTS notify_signal_event()         CASCADE;
DROP FUNCTION IF EXISTS notify_reconciliation_event() CASCADE;
DROP TABLE IF EXISTS timestamp_audit_log     CASCADE;
DROP TABLE IF EXISTS signal_events           CASCADE;
DROP TABLE IF EXISTS risk_events             CASCADE;
DROP TABLE IF EXISTS reconciliation_events   CASCADE;
DROP TABLE IF EXISTS queue_fill_alerts       CASCADE;
DROP TABLE IF EXISTS position_check_events   CASCADE;
DROP TABLE IF EXISTS position_adjustments    CASCADE;
DROP TABLE IF EXISTS order_book_snapshots    CASCADE;
DROP TABLE IF EXISTS cache_integrity_log     CASCADE;
DROP TABLE IF EXISTS backtest_trades         CASCADE;
DROP TABLE IF EXISTS backtest_runs           CASCADE;
DROP TABLE IF EXISTS backtest_results        CASCADE;
