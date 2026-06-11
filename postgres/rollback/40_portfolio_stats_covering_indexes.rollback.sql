-- 40_portfolio_stats_covering_indexes.rollback.sql — undoes the F-001
-- portfolio_stats upsert-key + covering indexes added by
-- 40_portfolio_stats_covering_indexes.sql.
--
-- Drops the three indexes the forward migration created. The pre-existing
-- idx_portfolio_stats_strategy was NOT touched by the forward migration, so it
-- is left in place here too.
--
-- WARNING: after this rollback the uidx_portfolio_stats_key unique index is
-- gone, so the bridge writers' INSERT ... ON CONFLICT (...) would raise "no
-- unique or exclusion constraint matching the ON CONFLICT specification". A
-- full F-001 rollback therefore also reverts the writer change in
-- Nautilus_Strategies/strategies/shared/nui_bridge_actor.py
-- (_insert_portfolio_stat / _insert_portfolio_stats_batch back to plain
-- INSERT) — this SQL only undoes the schema half.
--
-- Idempotent (IF EXISTS) so it is safe to re-run.

BEGIN;

DROP INDEX IF EXISTS idx_portfolio_stats_ts_calc;
DROP INDEX IF EXISTS idx_portfolio_stats_distinct_on;
DROP INDEX IF EXISTS uidx_portfolio_stats_key;

COMMIT;
