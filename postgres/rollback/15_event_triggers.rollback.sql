-- Rollback for 15_event_triggers.sql.
DROP TRIGGER IF EXISTS trg_risk_state_circuit_breaker  ON risk_state;
DROP TRIGGER IF EXISTS trg_risk_state_cb_recovered     ON risk_state;
DROP TRIGGER IF EXISTS trg_live_trades_exit            ON live_trades;
DROP TRIGGER IF EXISTS trg_live_trades_entry           ON live_trades;
DROP FUNCTION IF EXISTS notify_circuit_breaker_recovered() CASCADE;
DROP FUNCTION IF EXISTS notify_circuit_breaker()           CASCADE;
DROP FUNCTION IF EXISTS notify_trade_exit()                CASCADE;
DROP FUNCTION IF EXISTS notify_trade_entry()               CASCADE;
