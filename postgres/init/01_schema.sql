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

-- ─── Capital Pool (Phase 10) ──────────────────────────────────────────────────
-- Shared allocation state between S6 and S7 strategies.
CREATE TABLE IF NOT EXISTS capital_pool (
    id             BIGSERIAL PRIMARY KEY,
    pool_id        TEXT NOT NULL DEFAULT 'main',
    strategy_id    TEXT NOT NULL,
    allocated_usdt DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    max_usdt       DOUBLE PRECISION NOT NULL,
    priority       INT NOT NULL,
    -- lower = higher priority (S6=1, S7=2)
    updated_ts     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (pool_id, strategy_id)
);

-- Pool-level parameters (total capital, circuit breaker threshold)
CREATE TABLE IF NOT EXISTS capital_pool_config (
    pool_id       TEXT PRIMARY KEY DEFAULT 'main',
    total_usdt    DOUBLE PRECISION NOT NULL,
    cb_threshold  DOUBLE PRECISION NOT NULL DEFAULT 9500.0,
    -- Block new S7 entries when pool_total < cb_threshold
    updated_ts    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Append-only allocation activity log
-- UPDATE and DELETE are revoked from strategy_user in 02_permissions.sql
CREATE TABLE IF NOT EXISTS capital_pool_log (
    id               BIGSERIAL PRIMARY KEY,
    pool_id          TEXT NOT NULL DEFAULT 'main',
    ts               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    event            TEXT NOT NULL,
    -- ALLOCATED, RELEASED, REBALANCED, CB_TRIGGERED, CB_CLEARED
    strategy_id      TEXT,
    delta_usdt       DOUBLE PRECISION,
    pool_total_after DOUBLE PRECISION,
    details          JSONB
);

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

-- ─── Calibration History ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS calibration_history (
    id            BIGSERIAL PRIMARY KEY,
    strategy_id   TEXT NOT NULL,
    calibrated_ts TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    bar_ts        TIMESTAMPTZ,
    params        JSONB NOT NULL,
    metrics       JSONB,
    -- e.g. {"sharpe": 0.931, "mdd": -0.159, "n_trades": 420}
    status        TEXT NOT NULL DEFAULT 'active'
    -- active, superseded, failed
);
CREATE INDEX IF NOT EXISTS idx_calibration_latest
    ON calibration_history (strategy_id, calibrated_ts DESC);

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

-- ─── ML: EKF W_out State Checkpoints (Phase 11) ───────────────────────────────
-- Per-asset, per-strategy EKF output weights. Written after every fill.
-- n_updates column mirrors the value inside ekf_state_json for fast queries
-- (avoids deserializing the full JSONB blob when counting updates).
CREATE TABLE IF NOT EXISTS ml_ekf_states (
    id              BIGSERIAL PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    ekf_state_json  JSONB NOT NULL,
    n_updates       INT NOT NULL DEFAULT 0,
    updated_ts      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (strategy_id, symbol)
);
CREATE INDEX IF NOT EXISTS idx_ml_ekf_strategy
    ON ml_ekf_states (strategy_id);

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

INSERT INTO schema_migrations(filename, checksum) VALUES ('01_schema.sql', 'cf3086bec1639808f82dc27ef4d7aac6') ON CONFLICT DO NOTHING;
