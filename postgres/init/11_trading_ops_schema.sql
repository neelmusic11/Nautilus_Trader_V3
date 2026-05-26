-- 11_trading_ops_schema.sql
-- DBA C3/C4: trading_ops database — all transactional strategy state.
-- Consolidates: per-strategy trades/*.sqlite + current nautilus DB tables.
--
-- Run against the 'trading_ops' database:
--   psql -U nautilus_user -d trading_ops -f 11_trading_ops_schema.sql
--
-- Idempotent: all CREATE TABLE/INDEX use IF NOT EXISTS.

-- ─── live_trades ─────────────────────────────────────────────────────────────
-- Mirrors SQLite live_trades schema. strategy_id added as partition key.
CREATE TABLE IF NOT EXISTS live_trades (
    id              BIGSERIAL       PRIMARY KEY,
    strategy_id     TEXT            NOT NULL,
    symbol          TEXT            NOT NULL,
    venue           TEXT            NOT NULL DEFAULT 'BINANCE',
    side            TEXT            NOT NULL,  -- 'buy' | 'sell'
    pos_dir         INT             NOT NULL,  -- +1 long / -1 short
    entry_price     DOUBLE PRECISION,
    exit_price      DOUBLE PRECISION,
    qty             DOUBLE PRECISION,
    entry_ts        TIMESTAMPTZ,
    exit_ts         TIMESTAMPTZ,
    pnl_usdt        DOUBLE PRECISION,
    fee_usdt        DOUBLE PRECISION,
    status          TEXT            NOT NULL DEFAULT 'open',  -- 'open' | 'closed' | 'closed_orphan'
    entry_carry_mult DOUBLE PRECISION,
    regime_state    TEXT,
    -- C9.7: strategy-minted NT PositionId, e.g. "ATV11-BTC-42-LONG".
    -- Enables exact ID-based matching between PG rows and NT cache on
    -- startup reconciliation (pg_healer). NULL on legacy pre-C9.7 rows;
    -- those drain via normal close events and never trigger orphan-heal.
    nt_position_id  TEXT,
    created_ts      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_live_trades_strategy_status
    ON live_trades (strategy_id, status)
    WHERE status = 'open';
CREATE INDEX IF NOT EXISTS idx_live_trades_symbol
    ON live_trades (strategy_id, symbol);
CREATE INDEX IF NOT EXISTS idx_live_trades_nt_position_id
    ON live_trades (nt_position_id)
    WHERE nt_position_id IS NOT NULL;

-- ─── order_attempts ──────────────────────────────────────────────────────────
-- Mirrors SQLite order_attempts. Includes pg_order_id for dual-write dedup.
CREATE TABLE IF NOT EXISTS order_attempts (
    id                BIGSERIAL       PRIMARY KEY,
    strategy_id       TEXT            NOT NULL,
    symbol            TEXT            NOT NULL,
    venue             TEXT            NOT NULL DEFAULT 'BINANCE',
    side              TEXT            NOT NULL,
    state             TEXT            NOT NULL,
    -- PLACING, PLACED, PARTIALLY_FILLED, FILLED, FAILED, CANCELLED, UNVERIFIED
    exchange_order_id TEXT,
    pg_order_id       TEXT,           -- written at insert; prevents dual-write dupes
    signal_ts         TIMESTAMPTZ,
    order_ts          TIMESTAMPTZ,
    fill_ts           TIMESTAMPTZ,
    signal_price      DOUBLE PRECISION,
    order_price       DOUBLE PRECISION,
    fill_price        DOUBLE PRECISION,
    fill_qty          DOUBLE PRECISION,
    exchange_fee      DOUBLE PRECISION,
    estimated_fee     DOUBLE PRECISION,
    retry_count       INT             NOT NULL DEFAULT 0,
    error_msg         TEXT,
    created_ts        TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_oa_strategy_state
    ON order_attempts (strategy_id, state)
    WHERE state IN ('PLACING', 'PLACED');
-- Column-existence guard (A2.T3 Commit 5 fix): pg_order_id was dropped
-- from live prod at some point (drift between init file and live schema).
-- Fresh-volume bootstraps still get the column from the CREATE TABLE
-- above + this index; existing-volume re-applies skip the index without
-- aborting under `psql -v ON_ERROR_STOP=1`.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'order_attempts'
          AND column_name = 'pg_order_id'
    ) THEN
        EXECUTE 'CREATE UNIQUE INDEX IF NOT EXISTS uidx_oa_pg_order_id '
             || 'ON order_attempts (pg_order_id) '
             || 'WHERE pg_order_id IS NOT NULL';
    ELSE
        RAISE NOTICE '[11_trading_ops_schema] pg_order_id column missing on order_attempts — skipping uidx_oa_pg_order_id (schema drift, see A2.T3 Commit 5 fix note)';
    END IF;
END
$$;

-- ─── position_snapshots ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS position_snapshots (
    id              BIGSERIAL       PRIMARY KEY,
    strategy_id     TEXT            NOT NULL,
    symbol          TEXT            NOT NULL,
    pos_dir         INT             NOT NULL,
    entry_price     DOUBLE PRECISION,
    qty             DOUBLE PRECISION,
    reserved_usdt   DOUBLE PRECISION,  -- allocation at entry (for correct release)
    snapshot_ts     TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_pos_snap_strategy
    ON position_snapshots (strategy_id, snapshot_ts DESC);

-- ─── strategy_state ───────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS strategy_state (
    strategy_id     TEXT            PRIMARY KEY,
    state_json      JSONB           NOT NULL,
    circuit_breaker TEXT            NOT NULL DEFAULT 'closed',
    regime          TEXT,
    updated_ts      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- ─── commands (moved from nautilus DB) ───────────────────────────────────────
CREATE TABLE IF NOT EXISTS commands (
    id               BIGSERIAL       PRIMARY KEY,
    strategy_id      TEXT            NOT NULL,
    action           TEXT            NOT NULL,
    payload          JSONB,
    state            TEXT            NOT NULL DEFAULT 'PENDING',
    -- PENDING, PROCESSING, DONE, FAILED
    lease_expires_ts TIMESTAMPTZ,
    created_ts       TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    processed_ts     TIMESTAMPTZ,
    result_msg       TEXT
);
CREATE INDEX IF NOT EXISTS idx_commands_pending
    ON commands (strategy_id, state)
    WHERE state = 'PENDING';

-- ─── audit_log (moved from nautilus DB) ──────────────────────────────────────
CREATE TABLE IF NOT EXISTS audit_log (
    id          BIGSERIAL   PRIMARY KEY,
    ts          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    actor       TEXT        NOT NULL,
    action      TEXT        NOT NULL,
    resource    TEXT,
    detail      JSONB,
    severity    TEXT        NOT NULL DEFAULT 'INFO'
    -- INFO | WARN | ERROR | CRITICAL
);
CREATE INDEX IF NOT EXISTS idx_audit_ts      ON audit_log (ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_actor   ON audit_log (actor, ts DESC);

-- ─── health_events ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS health_events (
    id              BIGSERIAL   PRIMARY KEY,
    ts              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    strategy_id     TEXT,
    event_type      TEXT        NOT NULL,  -- 'stale_data' | 'heartbeat_miss' | 'cb_open'
    detail          JSONB,
    resolved_ts     TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_health_ts ON health_events (ts DESC);

-- ─── fills ────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS fills (
    id              BIGSERIAL       PRIMARY KEY,
    strategy_id     TEXT            NOT NULL,
    order_attempt_id BIGINT         REFERENCES order_attempts(id),
    symbol          TEXT            NOT NULL,
    side            TEXT            NOT NULL,
    fill_price      DOUBLE PRECISION,
    fill_qty        DOUBLE PRECISION,
    fee_usdt        DOUBLE PRECISION,
    fill_ts         TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_fills_strategy ON fills (strategy_id, fill_ts DESC);

-- ─── calibration_history ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS calibration_history (
    id              BIGSERIAL   PRIMARY KEY,
    strategy_id     TEXT        NOT NULL,
    calibrated_ts   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    n_symbols       INT,
    regime          TEXT,
    carry_mult      DOUBLE PRECISION,
    detail          JSONB
);

-- ─── ml_ekf_states ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ml_ekf_states (
    strategy_id     TEXT    NOT NULL,
    symbol          TEXT    NOT NULL,
    ekf_state_json  JSONB   NOT NULL,
    n_updates       INT     NOT NULL DEFAULT 0,
    updated_ts      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (strategy_id, symbol)
);

-- ─── ab_test_results ─────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ab_test_results (
    arm         TEXT             NOT NULL,
    seed        BIGINT           NOT NULL,
    pnl         DOUBLE PRECISION,
    size_mult   DOUBLE PRECISION,
    recorded_ts TIMESTAMPTZ      NOT NULL DEFAULT NOW(),
    UNIQUE (seed)
);

-- NOTE: regime_log belongs to the *nautilus* DB (see 01_schema.sql line ~171).
-- _maybe_log_regime_change() uses _pg_conn which connects to nautilus, not trading_ops.

-- ─── Permissions ─────────────────────────────────────────────────────────────
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'trading_ops_writer') THEN
        CREATE ROLE trading_ops_writer;
    END IF;
END $$;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO trading_ops_writer;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO trading_ops_writer;

-- strategy_user: same INSERT/UPDATE access as trading_ops_writer for order_attempts etc.
-- SEQUENCE grant is required for BIGSERIAL id column INSERT (RETURNING id pattern).
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'strategy_user') THEN
        CREATE ROLE strategy_user LOGIN;
    END IF;
END $$;
-- Legacy DB-name drift (A2.T3 Commit 5 fix): the original file targeted a
-- separate `trading_ops` database that was consolidated into `nt_trading`
-- at some point. The CURRENT_DATABASE() reference makes the GRANT work
-- against whichever DB init-db.sh is invoking (nt_trading in prod), and
-- skips loudly if the legacy database name is genuinely required (rare).
DO $$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO strategy_user',
        current_database()
    );
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE '[11_trading_ops_schema] GRANT CONNECT ON DATABASE skipped: %', SQLERRM;
END
$$;
GRANT USAGE ON SCHEMA public TO strategy_user;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;
-- audit_log: append-only for strategy_user too
REVOKE UPDATE, DELETE ON audit_log FROM strategy_user;

-- audit_log: strategies may only INSERT (never UPDATE or DELETE)
REVOKE UPDATE ON audit_log FROM trading_ops_writer;

INSERT INTO schema_migrations(filename, checksum) VALUES ('11_trading_ops_schema.sql', '374e4998fc0170688f93120a548de024') ON CONFLICT DO NOTHING;
