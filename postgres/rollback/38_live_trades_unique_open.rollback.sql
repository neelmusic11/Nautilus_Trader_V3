-- Rollback for 38_live_trades_unique_open.sql.
--
-- Drops the SLBT §6.1 NEW-1 unique partial index that closes the
-- TOCTOU race between PgTradeWriter.log_trade_open (pg_trade_writer.py
-- :198-249) and NUIBridgeActor._project_cache_to_pg (nui_bridge_actor.py
-- :3060-3091). After rollback, both writers fall back to their pre-36
-- behavior — duplicate `status='open'` rows for the same
-- (strategy_id, symbol, pos_dir) are possible until the bridge's
-- `_prepare_reconciliation_rows` (nui_bridge_actor.py:2130-2185) closes
-- them on its next cycle.
--
-- Note: the cross-repo strategy_actor/shared/nui_bridge_actor.py:3080
-- INSERT will still use ON CONFLICT syntax. Without this index, the
-- ON CONFLICT clause becomes a no-op (PG raises an error at execution
-- time because no matching unique constraint exists). To safely revert
-- BOTH sides, revert the bridge edit first, then run this rollback.
--
-- Idempotent: DROP INDEX IF EXISTS.
--
-- We do NOT reverse the duplicate-cleanup UPDATE step from the forward
-- migration — those rows were closed as `reconciled_duplicate`, which
-- is the correct terminal state per the bridge's canonical dedup
-- pattern (nui_bridge_actor.py:2157-2185). Re-opening them would
-- re-create the duplicate scenario the index was meant to prevent.

DO $$
BEGIN
    IF to_regclass('live_trades') IS NOT NULL THEN
        DROP INDEX IF EXISTS uniq_live_trades_open;
    END IF;
END $$;
