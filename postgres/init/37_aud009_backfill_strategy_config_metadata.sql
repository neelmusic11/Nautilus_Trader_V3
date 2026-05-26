-- 37_aud009_backfill_strategy_config_metadata.sql
--
-- W1.T3 / AUD-009 backfill (2026-05-22).
--
-- Seeds the 6 canonical config_* metadata keys for the 9 live strategies
-- that lacked them (only AT-V11 had them at baseline, via inline set_config()
-- in AdaptiveTrendV11_NT.py:4009). config_account is already present for
-- everyone, written by nui_bridge_actor.py:587 — not re-seeded here.
--
-- Forward-looking: the runner-side seed in
-- strategies/shared/nui_pg_wiring.py::seed_strategy_config_metadata is now
-- called from init_nui_and_pg AND from the 4 custom-init strategies
-- (S1V1C / S1V12 / S7 / S11) so every restart re-populates these keys.
-- This migration only repairs the historical state on the existing 9
-- strategy_ids.
--
-- Idempotent: ON CONFLICT (strategy_id, key) DO NOTHING preserves anything
-- the runner may have already written. Safe to re-run.
--
-- Values curated from each strategy's canonical YAML (extracted 2026-05-22).
-- dry_run reflects the YAML-declared value (NOT the operational STRATEGY_MODE
-- env override) — operators see what the YAML says, matching the legacy
-- _load_strategy_yaml semantics that this migration replaces.

-- Note: NO explicit BEGIN;/COMMIT; — under `psql -v ON_ERROR_STOP=1` an
-- explicit transaction would abort the whole INSERT batch on the FIRST
-- failing row, leaving the metadata table partially backfilled AND the
-- ledger row (see tail INSERT below) never landing. With autocommit each
-- INSERT is its own atomic statement; ON CONFLICT (strategy_id, key) DO
-- NOTHING handles re-applies idempotently. (A2.T3 Commit 0 fix.)

INSERT INTO metadata (strategy_id, key, value, updated_at) VALUES
  -- S1V1C (Vision Donchian V1C, long-only futures, 1h)
  ('s1_vd_binance_nt',             'config_dry_run',          'False',  EXTRACT(EPOCH FROM NOW())),
  ('s1_vd_binance_nt',             'config_initial_equity',   '400.0',  EXTRACT(EPOCH FROM NOW())),
  ('s1_vd_binance_nt',             'config_max_long_trades',  '10',     EXTRACT(EPOCH FROM NOW())),
  ('s1_vd_binance_nt',             'config_max_short_trades', '0',      EXTRACT(EPOCH FROM NOW())),
  ('s1_vd_binance_nt',             'config_timeframe',        '1h',     EXTRACT(EPOCH FROM NOW())),
  ('s1_vd_binance_nt',             'config_venue',            'BINANCE',EXTRACT(EPOCH FROM NOW())),

  -- S1V12 (Vision Donchian V1.2, bidirectional futures, 1h)
  ('s1_vd_v12_bidir_binance_nt',   'config_dry_run',          'False',  EXTRACT(EPOCH FROM NOW())),
  ('s1_vd_v12_bidir_binance_nt',   'config_initial_equity',   '400.0',  EXTRACT(EPOCH FROM NOW())),
  ('s1_vd_v12_bidir_binance_nt',   'config_max_long_trades',  '10',     EXTRACT(EPOCH FROM NOW())),
  ('s1_vd_v12_bidir_binance_nt',   'config_max_short_trades', '5',      EXTRACT(EPOCH FROM NOW())),
  ('s1_vd_v12_bidir_binance_nt',   'config_timeframe',        '1h',     EXTRACT(EPOCH FROM NOW())),
  ('s1_vd_v12_bidir_binance_nt',   'config_venue',            'BINANCE',EXTRACT(EPOCH FROM NOW())),

  -- S2 (SL-06 ZvwapStrategy, long-only futures, 5m)
  ('s2_zvwap_binance_nt',          'config_dry_run',          'False',  EXTRACT(EPOCH FROM NOW())),
  ('s2_zvwap_binance_nt',          'config_initial_equity',   '400.0',  EXTRACT(EPOCH FROM NOW())),
  ('s2_zvwap_binance_nt',          'config_max_long_trades',  '10',     EXTRACT(EPOCH FROM NOW())),
  ('s2_zvwap_binance_nt',          'config_max_short_trades', '0',      EXTRACT(EPOCH FROM NOW())),
  ('s2_zvwap_binance_nt',          'config_timeframe',        '5m',     EXTRACT(EPOCH FROM NOW())),
  ('s2_zvwap_binance_nt',          'config_venue',            'BINANCE',EXTRACT(EPOCH FROM NOW())),

  -- S3 (SL-04 MacheteV8b, long-only futures, 5m)
  ('s3_machete_v8b_binance_nt',    'config_dry_run',          'False',  EXTRACT(EPOCH FROM NOW())),
  ('s3_machete_v8b_binance_nt',    'config_initial_equity',   '400.0',  EXTRACT(EPOCH FROM NOW())),
  ('s3_machete_v8b_binance_nt',    'config_max_long_trades',  '10',     EXTRACT(EPOCH FROM NOW())),
  ('s3_machete_v8b_binance_nt',    'config_max_short_trades', '0',      EXTRACT(EPOCH FROM NOW())),
  ('s3_machete_v8b_binance_nt',    'config_timeframe',        '5m',     EXTRACT(EPOCH FROM NOW())),
  ('s3_machete_v8b_binance_nt',    'config_venue',            'BINANCE',EXTRACT(EPOCH FROM NOW())),

  -- S4 (SL-08 RalliV1, long-only futures, 5m) — YAML dry_run=true (Gate 3 pending)
  ('s4_ralli_v1_binance_nt',       'config_dry_run',          'True',   EXTRACT(EPOCH FROM NOW())),
  ('s4_ralli_v1_binance_nt',       'config_initial_equity',   '1000.0', EXTRACT(EPOCH FROM NOW())),
  ('s4_ralli_v1_binance_nt',       'config_max_long_trades',  '10',     EXTRACT(EPOCH FROM NOW())),
  ('s4_ralli_v1_binance_nt',       'config_max_short_trades', '0',      EXTRACT(EPOCH FROM NOW())),
  ('s4_ralli_v1_binance_nt',       'config_timeframe',        '5m',     EXTRACT(EPOCH FROM NOW())),
  ('s4_ralli_v1_binance_nt',       'config_venue',            'BINANCE',EXTRACT(EPOCH FROM NOW())),

  -- S5 (SL-11 ElliotV5HO_30m, long-only futures, 30m) — YAML dry_run=true (Gate 3 pending)
  ('s5_elliotv5ho_30m_binance_nt', 'config_dry_run',          'True',   EXTRACT(EPOCH FROM NOW())),
  ('s5_elliotv5ho_30m_binance_nt', 'config_initial_equity',   '1000.0', EXTRACT(EPOCH FROM NOW())),
  ('s5_elliotv5ho_30m_binance_nt', 'config_max_long_trades',  '10',     EXTRACT(EPOCH FROM NOW())),
  ('s5_elliotv5ho_30m_binance_nt', 'config_max_short_trades', '0',      EXTRACT(EPOCH FROM NOW())),
  ('s5_elliotv5ho_30m_binance_nt', 'config_timeframe',        '30m',    EXTRACT(EPOCH FROM NOW())),
  ('s5_elliotv5ho_30m_binance_nt', 'config_venue',            'BINANCE',EXTRACT(EPOCH FROM NOW())),

  -- S7 (Vision Donchian Chand, bidirectional futures, 1h)
  ('s7_visiondonchand_binance_nt', 'config_dry_run',          'False',  EXTRACT(EPOCH FROM NOW())),
  ('s7_visiondonchand_binance_nt', 'config_initial_equity',   '400.0',  EXTRACT(EPOCH FROM NOW())),
  ('s7_visiondonchand_binance_nt', 'config_max_long_trades',  '10',     EXTRACT(EPOCH FROM NOW())),
  ('s7_visiondonchand_binance_nt', 'config_max_short_trades', '5',      EXTRACT(EPOCH FROM NOW())),
  ('s7_visiondonchand_binance_nt', 'config_timeframe',        '1h',     EXTRACT(EPOCH FROM NOW())),
  ('s7_visiondonchand_binance_nt', 'config_venue',            'BINANCE',EXTRACT(EPOCH FROM NOW())),

  -- S8 (SL-16 ElliotV5HO_5m, long-only futures, 5m)
  ('s8_elliotv5ho_5m_binance_nt',  'config_dry_run',          'False',  EXTRACT(EPOCH FROM NOW())),
  ('s8_elliotv5ho_5m_binance_nt',  'config_initial_equity',   '400.0',  EXTRACT(EPOCH FROM NOW())),
  ('s8_elliotv5ho_5m_binance_nt',  'config_max_long_trades',  '10',     EXTRACT(EPOCH FROM NOW())),
  ('s8_elliotv5ho_5m_binance_nt',  'config_max_short_trades', '0',      EXTRACT(EPOCH FROM NOW())),
  ('s8_elliotv5ho_5m_binance_nt',  'config_timeframe',        '5m',     EXTRACT(EPOCH FROM NOW())),
  ('s8_elliotv5ho_5m_binance_nt',  'config_venue',            'BINANCE',EXTRACT(EPOCH FROM NOW())),

  -- S11 (ns4dca CTL, long-only SPOT, 5m)
  ('ns4dca_ctl_binance_nt',        'config_dry_run',          'False',  EXTRACT(EPOCH FROM NOW())),
  ('ns4dca_ctl_binance_nt',        'config_initial_equity',   '400.0',  EXTRACT(EPOCH FROM NOW())),
  ('ns4dca_ctl_binance_nt',        'config_max_long_trades',  '15',     EXTRACT(EPOCH FROM NOW())),
  ('ns4dca_ctl_binance_nt',        'config_max_short_trades', '0',      EXTRACT(EPOCH FROM NOW())),
  ('ns4dca_ctl_binance_nt',        'config_timeframe',        '5m',     EXTRACT(EPOCH FROM NOW())),
  ('ns4dca_ctl_binance_nt',        'config_venue',            'BINANCE',EXTRACT(EPOCH FROM NOW()))
ON CONFLICT (strategy_id, key) DO NOTHING;

INSERT INTO schema_migrations(filename, checksum) VALUES ('37_aud009_backfill_strategy_config_metadata.sql', '4bdfa261844928bee7946fe71105ff0a') ON CONFLICT DO NOTHING;
