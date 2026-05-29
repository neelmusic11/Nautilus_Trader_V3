-- 37_aud009_backfill_strategy_config_metadata.sql
--
-- W1.T3 / AUD-009 backfill (2026-05-22).
--
-- Seeds the 6 canonical config_* metadata keys for the 9 live strategies
-- that lacked them (only AT-V11 had them at baseline, via inline set_config()
-- in AdaptiveTrendV11_NT.py:4009). config_account is already present for
-- everyone, written by nui_bridge_actor.py:587 — not re-seeded here.
--
-- Forward-looking: the runner-side seed
-- `strategies/shared/nui_pg_wiring.py::seed_strategy_config_metadata`
-- will re-populate these keys on every strategy restart — once the NS
-- branch that introduces it (currently `feature/slbt-port`, as of
-- 2026-05-28) lands on NS `main`. Until that merge, this init file is
-- the ONLY source that populates the 6 config_* keys for the 9 live
-- strategies; any 10th strategy added in the interim must carry its
-- own seed code or get a follow-up Alembic migration. See finding #14
-- in NT-V3 docs/PR_STACK_REVIEW_2026_05_28.md for the audit trail
-- (A3.T5-β.1).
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

-- A3.T5-β.1 finding (PR_STACK_REVIEW_2026_05_28.md P2 #27): this file is
-- one multi-VALUES INSERT … ON CONFLICT DO NOTHING — not multiple INSERTs.
-- Per-row ON CONFLICT handling works correctly on the multi-VALUES form
-- (PG processes each row's conflict independently). The "autocommit"
-- framing in the historical note below referred to inter-statement
-- semantics; for a single multi-VALUES INSERT it's a single atomic
-- statement regardless of BEGIN/COMMIT framing.
--
-- Historical note (A2.T3 Commit 0 framing): NO explicit BEGIN;/COMMIT;
-- — under `psql -v ON_ERROR_STOP=1` an explicit transaction would abort
-- on the FIRST failing row, leaving the ledger row (see tail INSERT
-- below) never landing. The autocommit framing covers that, even
-- though the actual INSERT statement here is a single batched form.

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
