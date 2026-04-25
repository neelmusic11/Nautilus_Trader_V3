-- Rollback for 14_event_system.sql.
DROP TRIGGER IF EXISTS trg_strategy_event_notify ON strategy_events;
DROP FUNCTION IF EXISTS prune_strategy_events()  CASCADE;
DROP FUNCTION IF EXISTS notify_strategy_event()  CASCADE;
DROP TABLE IF EXISTS strategy_events  CASCADE;
DROP TABLE IF EXISTS risk_state       CASCADE;
