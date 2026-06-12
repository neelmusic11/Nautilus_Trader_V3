-- 41_f005_query_indexes.rollback.sql
-- Rollback for 41_f005_query_indexes.sql (F-005 — redesign Milestone 3).
-- Idempotent: every DROP uses IF EXISTS so re-running is safe.
--
-- LIVE-APPLY runbook variant (populated DB, no wipe): build each index
-- out-of-band, OUTSIDE any transaction, so the candles / candles_5m write paths
-- are never locked, e.g.
--   CREATE INDEX CONCURRENTLY idx_candles_venue_tf_ts      ON candles      (venue, timeframe, ts DESC);
--   CREATE INDEX CONCURRENTLY idx_candles_5m_venue_ts      ON candles_5m   (venue, ts DESC);
--   CREATE INDEX CONCURRENTLY idx_funding_rates_sym_ts_desc ON funding_rates (symbol, ts DESC);
--   CREATE INDEX CONCURRENTLY idx_nui_commands_actionable  ON nui_commands (status, issued_at) WHERE status IN ('pending','processing');
-- To drop concurrently-built indexes on a live DB use DROP INDEX CONCURRENTLY
-- (also outside a transaction).

DROP INDEX IF EXISTS idx_candles_venue_tf_ts;
DROP INDEX IF EXISTS idx_candles_5m_venue_ts;
DROP INDEX IF EXISTS idx_funding_rates_sym_ts_desc;
DROP INDEX IF EXISTS idx_nui_commands_actionable;
