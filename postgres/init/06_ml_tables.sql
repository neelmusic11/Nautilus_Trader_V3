-- ops/postgresql/init/06_ml_tables.sql
--
-- Phase 11 (ML Live / EKF) tables — idempotent, run after 01_schema.sql.
--
-- NOTE: These tables were originally created in 01_schema.sql (public schema).
-- This file exists as the canonical Phase 11 reference and applies IF the tables
-- are not yet present (e.g., fresh DB installs that do not run 01_schema.sql in full).
-- Both files use IF NOT EXISTS so the order is immaterial.
--
-- Table: ml_ekf_states
--   One row per (strategy_id, symbol). Updated in-place after every fill via
--   LiveEKFAdapter._checkpoint_state(). n_updates mirrors the counter inside
--   ekf_state_json for fast queries without JSONB deserialization.
--
-- Table: ab_test_results
--   One row per closed trade. arm = 'P1_baseline' | 'P5_ml'.
--   seed = trade_id (reproducible: same trade always gets same arm).
--   UNIQUE constraint on seed enforces one-row-per-trade at the DB level.

-- [Plan 14 S4, 2026-06-11] ml_ekf_states DROPPED as dead (0 rows, 0 code
-- consumers; dropped live in S2/alembic 002; also removed from 01_schema.sql +
-- 11_trading_ops_schema.sql). ab_test_results below is NOT dead and is kept.

CREATE TABLE IF NOT EXISTS ab_test_results (
    id          BIGSERIAL PRIMARY KEY,
    test_id     TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    symbol      TEXT NOT NULL,
    arm         TEXT NOT NULL,         -- 'P1_baseline' or 'P5_ml'
    seed        BIGINT UNIQUE,         -- trade_id used as RNG seed (one row per trade)
    entry_ts    TIMESTAMPTZ,
    exit_ts     TIMESTAMPTZ,
    pnl         DOUBLE PRECISION,
    size_mult   DOUBLE PRECISION,      -- EKF multiplier applied (1.0 for P1_baseline)
    created_ts  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ab_test_test_arm
    ON ab_test_results (test_id, arm, strategy_id);

INSERT INTO schema_migrations(filename, checksum) VALUES ('06_ml_tables.sql', 'd41a7fec0015d657c8cdce7449e64648') ON CONFLICT DO NOTHING;
