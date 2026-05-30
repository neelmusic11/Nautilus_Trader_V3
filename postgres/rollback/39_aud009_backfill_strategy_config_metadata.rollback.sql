-- 39_aud009_backfill_strategy_config_metadata.rollback.sql — undoes the
-- W1.T3 / AUD-009 metadata backfill seeded by 39_aud009_backfill_strategy_config_metadata.sql.
-- (Rollback added 2026-05-26; corrected 2026-05-28 — table name was
-- nui_metadata in the original draft, which is not a real table; key list
-- also diverged from the forward INSERT.  Both fixed below.)
--
-- Deletes the 6 canonical config_* metadata keys the forward migration
-- seeded for the 9 repaired strategies.  Keys + scope match the forward
-- INSERT exactly:
--   config_dry_run, config_initial_equity, config_max_long_trades,
--   config_max_short_trades, config_timeframe, config_venue.
--
-- config_account is NOT touched — it is owned by nui_bridge_actor.py:587
-- at every restart and was not seeded by this migration.
--
-- WARNING: after this rollback, the telegram-relay /strategies endpoint
-- will return rows with the 6 config_* keys missing for the 9 strategies
-- listed below.  The forward seed in strategies/shared/nui_pg_wiring.py
-- ::seed_strategy_config_metadata will re-populate them on the next
-- strategy restart (it runs from init_nui_and_pg + from the 4 custom-init
-- strategies).  Useful only if testing the legacy-vs-new read path before
-- the runner-side seed lands.
--
-- Run as nt_trading_ops (it has DELETE on metadata):
--   docker exec -i nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
--       --no-psqlrc -v ON_ERROR_STOP=1 \
--       < postgres/rollback/39_aud009_backfill_strategy_config_metadata.rollback.sql

DELETE FROM metadata
WHERE key IN (
    'config_dry_run',
    'config_initial_equity',
    'config_max_long_trades',
    'config_max_short_trades',
    'config_timeframe',
    'config_venue'
)
AND strategy_id IN (
    -- The 9 strategies repaired by the forward migration (AT-V11 excluded —
    -- it already had these keys via inline set_config()).
    'ns4dca_ctl_binance_nt',
    's1_vd_binance_nt',
    's1_vd_v12_bidir_binance_nt',
    's2_zvwap_binance_nt',
    's3_machete_v8b_binance_nt',
    's4_ralli_v1_binance_nt',
    's5_elliotv5ho_30m_binance_nt',
    's7_visiondonchand_binance_nt',
    's8_elliotv5ho_5m_binance_nt'
);
