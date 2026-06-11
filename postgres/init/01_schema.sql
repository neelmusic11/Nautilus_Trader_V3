-- 01_schema.sql
-- Run once at first start via docker-entrypoint-initdb.d. Idempotent.
-- All tables owned by the POSTGRES_USER (nautilus_user).

-- ─── Commands (durable NautilusUI → StrategyRuntime) ─────────────────────────
CREATE TABLE IF NOT EXISTS commands (
    id               BIGSERIAL PRIMARY KEY,
    strategy_id      TEXT NOT NULL,
    action           TEXT NOT NULL,
    -- PAUSE_ENTRIES, RESUME_ENTRIES, CLOSE_POSITION, CLOSE_ALL,
    -- TRIGGER_CALIBRATION, RESET_CIRCUIT_BREAKER
    payload          JSONB,
    state            TEXT NOT NULL DEFAULT 'PENDING',
    -- PENDING, PROCESSING, DONE, FAILED
    lease_expires_ts TIMESTAMPTZ,
    -- Set when state → PROCESSING. Manager reaper requeues PROCESSING rows
    -- where lease_expires_ts < NOW() (strategy crashed mid-command).
    created_ts       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processed_ts     TIMESTAMPTZ,
    result_msg       TEXT
);
CREATE INDEX IF NOT EXISTS idx_commands_pending
    ON commands (strategy_id, state)
    WHERE state = 'PENDING';

-- ─── Order Lifecycle (state machine) ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS order_attempts (
    id                BIGSERIAL PRIMARY KEY,
    strategy_id       TEXT NOT NULL,
    symbol            TEXT NOT NULL,
    side              TEXT NOT NULL,          -- buy, sell
    state             TEXT NOT NULL,
    -- PLACING, PLACED, PARTIALLY_FILLED, FILLED, FAILED, CANCELLED, UNVERIFIED
    exchange_order_id TEXT,
    signal_ts         TIMESTAMPTZ,
    order_ts          TIMESTAMPTZ,
    fill_ts           TIMESTAMPTZ,
    signal_price      DOUBLE PRECISION,
    order_price       DOUBLE PRECISION,
    fill_price        DOUBLE PRECISION,
    fill_qty          DOUBLE PRECISION,
    exchange_fee      DOUBLE PRECISION,
    estimated_fee     DOUBLE PRECISION,
    retry_count       INT NOT NULL DEFAULT 0,
    error_msg         TEXT,
    created_ts        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_order_attempts_strategy_state
    ON order_attempts (strategy_id, state)
    WHERE state IN ('PLACING', 'PLACED');
CREATE INDEX IF NOT EXISTS idx_order_attempts_filled
    ON order_attempts (strategy_id, fill_ts DESC)
    WHERE state = 'FILLED';

-- ─── Live Positions ───────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS position_snapshots (
    id            BIGSERIAL PRIMARY KEY,
    strategy_id   TEXT NOT NULL,
    symbol        TEXT NOT NULL,
    direction     TEXT NOT NULL,    -- long, short
    entry_price   DOUBLE PRECISION NOT NULL,
    entry_ts      TIMESTAMPTZ NOT NULL,
    qty           DOUBLE PRECISION,
    current_stop  DOUBLE PRECISION,
    reserved_usdt DOUBLE PRECISION DEFAULT 0.0,
    -- Amount passed to request_allocation() at entry. release_allocation() uses
    -- this value on exit — NOT exit notional, which differs on losing trades.
    snapshot_ts   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (strategy_id, symbol)   -- upsert on conflict
);
-- Phase 10: add reserved_usdt to any existing tables (idempotent)
ALTER TABLE position_snapshots ADD COLUMN IF NOT EXISTS reserved_usdt DOUBLE PRECISION DEFAULT 0.0;

-- ─── Capital Pool (Phase 10) — REMOVED ───────────────────────────────────────
-- [Plan 14 S4, 2026-06-11] capital_pool / capital_pool_config / capital_pool_log
-- DROPPED as dead: all empty (0 rows) with ZERO application consumers — the
-- cross-strategy allocator described here (S6 priority 1 / S7 priority 2 /
-- cb_threshold) was designed (DYNAMIC_CAPITAL_POOL.md) but never wired into any
-- strategy. capital_pool_log was already dropped live in S2 (alembic 002); the
-- other two are operator-approved drops. Removed from the schema build so a fresh
-- Re-Arm initdb does not recreate them. The 03_capital_pool_seed.sql seed file is
-- removed with them. See 14a §1c.

-- ─── Fills (denormalized for fast P&L queries) ────────────────────────────────
CREATE TABLE IF NOT EXISTS fills (
    id               BIGSERIAL PRIMARY KEY,
    strategy_id      TEXT NOT NULL,
    order_attempt_id BIGINT REFERENCES order_attempts(id),
    symbol           TEXT NOT NULL,
    side             TEXT NOT NULL,
    fill_price       DOUBLE PRECISION NOT NULL,
    fill_qty         DOUBLE PRECISION NOT NULL,
    exchange_fee     DOUBLE PRECISION NOT NULL DEFAULT 0,
    fill_ts          TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fills_strategy_ts
    ON fills (strategy_id, fill_ts DESC);

-- ─── Execution Quality View ───────────────────────────────────────────────────
CREATE OR REPLACE VIEW execution_quality AS
SELECT
    strategy_id,
    symbol,
    DATE_TRUNC('day', fill_ts)                                          AS fill_date,
    AVG((fill_price - signal_price) / signal_price * 10000)             AS avg_slippage_bp,
    STDDEV((fill_price - signal_price) / signal_price * 10000)          AS std_slippage_bp,
    AVG(EXTRACT(EPOCH FROM (fill_ts - order_ts)) * 1000)                AS avg_latency_ms,
    AVG((exchange_fee - estimated_fee) / NULLIF(fill_price * fill_qty, 0) * 10000)
                                                                        AS avg_fee_error_bp,
    COUNT(*)                                                            AS n_fills
FROM order_attempts
WHERE state = 'FILLED'
GROUP BY strategy_id, symbol, DATE_TRUNC('day', fill_ts);

-- ─── Audit Log (append-only — mutations revoked in 02_permissions.sql) ────────
CREATE TABLE IF NOT EXISTS audit_log (
    id       BIGSERIAL PRIMARY KEY,
    ts       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    actor    TEXT NOT NULL,
    -- 'strategy:at_v11_ho_binance', 'operator', 'ci', 'health_monitor'
    action   TEXT NOT NULL,
    -- ORDER_PLACED, ORDER_FILLED, CONFIG_CHANGED, CONTAINER_RESTART,
    -- CIRCUIT_BREAKER_SET, COMMAND_PROCESSED
    resource TEXT NOT NULL,
    details  JSONB
);

-- ─── Calibration History — REMOVED ───────────────────────────────────────────
-- [Plan 14 S4, 2026-06-11] calibration_history DROPPED as dead (0 rows, 0 code
-- consumers; dropped live in S2/alembic 002). Was also redundantly defined in
-- 11_trading_ops_schema.sql — both removed. See 14a.

-- ─── Regime Transitions ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS regime_log (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    ts              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    state           TEXT NOT NULL,         -- A, B, C, D
    long_mult       DOUBLE PRECISION,
    short_mult      DOUBLE PRECISION,
    trigger_reason  TEXT                   -- 'btc_crossed_sma200', 'atr_rank_changed', etc.
);
CREATE INDEX IF NOT EXISTS idx_regime_log_strategy_ts
    ON regime_log (strategy_id, ts DESC);

-- ─── ML: EKF W_out State Checkpoints (Phase 11) — REMOVED ────────────────────
-- [Plan 14 S4, 2026-06-11] ml_ekf_states DROPPED as dead (0 rows, 0 code
-- consumers; dropped live in S2/alembic 002). Was redundantly defined in THREE
-- files (here, 11_trading_ops_schema.sql, 06_ml_tables.sql) — all removed.
-- ab_test_results (below / 06_ml_tables.sql) is NOT dead and is kept.

-- ─── ML: A/B Test Results (Phase 11) ─────────────────────────────────────────
-- One row per closed trade. arm = 'P1_baseline' | 'P5_ml'.
-- seed = trade_id used as RNG seed — each seed must appear exactly once
-- (verified by: SELECT seed, COUNT(*) FROM ab_test_results GROUP BY seed HAVING COUNT(*) > 1).
CREATE TABLE IF NOT EXISTS ab_test_results (
    id          BIGSERIAL PRIMARY KEY,
    test_id     TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    symbol      TEXT NOT NULL,
    arm         TEXT NOT NULL,         -- 'P1_baseline' or 'P5_ml'
    seed        BIGINT,                -- trade_id used as RNG seed (reproducibility)
    entry_ts    TIMESTAMPTZ,
    exit_ts     TIMESTAMPTZ,
    pnl         DOUBLE PRECISION,
    size_mult   DOUBLE PRECISION,      -- EKF size multiplier applied (1.0 for P1)
    created_ts  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ab_test_test_arm
    ON ab_test_results (test_id, arm, strategy_id);

INSERT INTO schema_migrations(filename, checksum) VALUES ('01_schema.sql', 'e00a9a330dbe5ecaeae8514ae32d96db') ON CONFLICT DO NOTHING;
