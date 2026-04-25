-- Rollback for 20_sprint6_component_state_and_quotes.sql.
DROP TABLE IF EXISTS quote_snapshots       CASCADE;
DROP TABLE IF EXISTS portfolio_stats       CASCADE;
DROP TABLE IF EXISTS instrument_status_log CASCADE;
DROP TABLE IF EXISTS component_state_log   CASCADE;
