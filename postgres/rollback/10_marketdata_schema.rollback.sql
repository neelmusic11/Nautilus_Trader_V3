-- Rollback for 10_marketdata_schema.sql.
-- WARNING: destroys all candle / funding / instrument / market-cap data.
-- Run ./scripts/backup.sh first.
DROP TABLE IF EXISTS market_caps    CASCADE;
DROP TABLE IF EXISTS funding_rates  CASCADE;
DROP TABLE IF EXISTS candles_5m     CASCADE;
DROP TABLE IF EXISTS candles        CASCADE;
DROP TABLE IF EXISTS instruments    CASCADE;
