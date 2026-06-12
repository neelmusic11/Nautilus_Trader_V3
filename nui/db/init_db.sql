-- SUPERSEDED / LEGACY (Plan 14 S3, 2026-06-12). This is the old SQLite manager
-- bootstrap (note the SQLite PRAGMAs). The live database is PostgreSQL, built
-- exclusively from postgres/init/*.sql; this file is NOT referenced by any
-- Dockerfile, compose service, or code path. It still CREATEs tables that the
-- Postgres cutover dropped/consolidated into the unified `events` table
-- (strategy_events, etc.) — do NOT use it to reason about the live schema.
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- ── Strategies registry ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS strategies (
    id               TEXT PRIMARY KEY,
    display_name     TEXT NOT NULL,
    version          TEXT,
    status           TEXT DEFAULT 'offline',
    -- status values: online | offline | paused | error | restarting
    mode             TEXT DEFAULT 'dry',
    -- mode values: dry | live
    venue            TEXT,                 -- exchange name: BINANCE | BYBIT | OKX | …
    initial_equity   REAL,                 -- config-declared starting capital (truth source).
                                           -- Set by SDK register() from the strategy config;
                                           -- kill switch + reconciliation logic key off this value.
    equity_peak      REAL,                 -- high-water mark for drawdown.
                                           -- NULL = unseeded (first boot or post-reconcile reset).
                                           -- Reset to NULL by register() when initial_equity changes.
    peak_seeded_at   REAL,                 -- unix ts of the report_equity() call that seeded
                                           -- the current equity_peak. Kill switch uses this to
                                           -- grant a grace window after a reset.
    last_heartbeat   REAL,                 -- unix timestamp
    last_data_ts     REAL,                 -- most recent market-data timestamp observed by runtime
    registered_at    REAL,
    poll_interval_s  INTEGER DEFAULT 1800, -- expected heartbeat interval in seconds
    data_interval_s  INTEGER DEFAULT 1800  -- expected market-data cadence in seconds
);

-- ── Trades ──────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS trades (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id    TEXT NOT NULL,
    symbol         TEXT NOT NULL,
    direction      TEXT NOT NULL,          -- long | short
    entry_price    REAL,
    exit_price     REAL,
    entry_time     TEXT,
    exit_time      TEXT,
    entry_time_ns  INTEGER,                -- RR-W2-005: BIGINT nanos (NT UnixNanos), NULL for legacy rows
    exit_time_ns   INTEGER,                -- RR-W2-005: BIGINT nanos, NULL while open
    pnl_pct        REAL,
    pnl_abs        REAL,                   -- absolute P&L in quote currency
    hold_bars      INTEGER,
    hold_hours     REAL,
    status         TEXT DEFAULT 'open',    -- open | closed
    reason         TEXT DEFAULT 'stop',    -- stop | force_exit | force_exit_all | partial | month_end | timeout
    entry_tag      TEXT,                   -- signal label
    stake_amount   REAL,                   -- capital deployed
    amount         REAL,                   -- units (contracts/coins)
    fee_pct        REAL DEFAULT 0.001,     -- round-trip fee used in P&L calc
    nt_position_id TEXT,                   -- RR-W2-001: NT PositionId for cache correlation
    FOREIGN KEY (strategy_id) REFERENCES strategies(id)
);

-- ── Logs ────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id TEXT NOT NULL,
    ts          REAL NOT NULL,
    level       TEXT NOT NULL,             -- INFO | WARN | ERROR | DEBUG
    message     TEXT NOT NULL
);

-- ── Equity snapshots ─────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS equity_snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id     TEXT NOT NULL,
    ts              REAL NOT NULL,
    ts_ns           INTEGER,               -- RR-W2-005: BIGINT nanos, NULL for legacy rows
    equity          REAL NOT NULL,
    open_pnl        REAL DEFAULT 0,        -- unrealised P&L
    drawdown_pct    REAL,                  -- from peak equity
    open_positions  INTEGER DEFAULT 0
);

-- ── Metadata (arbitrary key-value per strategy) ──────────────────────────────
CREATE TABLE IF NOT EXISTS metadata (
    strategy_id TEXT NOT NULL,
    key         TEXT NOT NULL,
    value       TEXT,
    updated_at  REAL,
    PRIMARY KEY (strategy_id, key)
);

-- ── Commands (UI → strategy bus) ─────────────────────────────────────────────
-- Lifecycle: PENDING → PROCESSING → DONE (or FAILED)
--
--   PENDING     command issued by UI, not yet seen by strategy
--   PROCESSING  strategy has picked up command, execution in flight
--               lease_expires_ts set to now+120s; reaper resets to PENDING if expired
--   DONE        strategy confirmed successful execution
--   FAILED      strategy reported failure or reaper gave up after max_retries
--
-- The PROCESSING state makes in-flight commands visible in the UI command
-- history and allows a reaper to detect and recover stuck commands.
CREATE TABLE IF NOT EXISTS commands (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id      TEXT NOT NULL,
    command          TEXT NOT NULL,
    -- commands: pause | resume | stop | reload_config | reset_halt | force_exit | partial_exit | cancel_order | add_lock | delete_lock | reload_trade
    payload          TEXT,                 -- JSON string, command-specific params
    issued_at        REAL NOT NULL,
    acked_at         REAL,                 -- set when strategy picks up (PENDING → PROCESSING)
    completed_at     REAL,                 -- set when strategy reports DONE or FAILED
    status           TEXT DEFAULT 'pending', -- pending | processing | done | failed
    lease_expires_ts REAL,                 -- epoch; reaper resets PROCESSING → PENDING if now > lease_expires_ts
    lease_id         TEXT,                 -- monotonic per-claim lease (uuid4 hex16); reaper clears to NULL on bump,
                                           -- complete_command(WHERE lease_id=?) refuses to clobber a reaped row (G3 / F7.4)
    retry_count      INTEGER DEFAULT 0,    -- incremented on each reaper reset
    error_detail     TEXT                  -- populated on FAILED status
);

CREATE INDEX IF NOT EXISTS idx_commands_strategy_status
    ON commands (strategy_id, status);

-- Reaper query (run every 5 minutes):
-- UPDATE commands SET status='pending', retry_count=retry_count+1
-- WHERE status='processing' AND lease_expires_ts < unixepoch()
--   AND retry_count < 3;

-- ── Pair locks (manual lock from UI) ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS pair_locks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id  TEXT NOT NULL,
    pair         TEXT NOT NULL,
    locked_until TEXT NOT NULL,            -- ISO datetime
    reason       TEXT,
    side         TEXT DEFAULT 'both',      -- long | short | both
    created_at   REAL NOT NULL,
    is_active    INTEGER DEFAULT 1         -- 1 = active, 0 = expired/deleted
);

-- ── Notification events (strategy → manager → Telegram/webhook) ──────────────
CREATE TABLE IF NOT EXISTS notification_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id TEXT NOT NULL,
    event_type  TEXT NOT NULL,
    -- types: trade_open | trade_close | trade_forced | regime_change |
    --        strategy_down | strategy_up | error | command_ack
    payload     TEXT NOT NULL,             -- JSON
    created_at  REAL NOT NULL DEFAULT (unixepoch()),
    sent_at     REAL,
    status      TEXT DEFAULT 'pending'     -- pending | sent | failed
);

-- ── Strategy events (audit log: restarts, config reloads, crashes) ────────────
CREATE TABLE IF NOT EXISTS strategy_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id TEXT NOT NULL,
    event       TEXT NOT NULL,             -- started | stopped | crashed | config_reloaded | paused | resumed
    detail      TEXT,                      -- optional JSON or free text
    ts          REAL NOT NULL DEFAULT (unixepoch())
);

-- ── Audit log (unified command + action trail) ──────────────────────────────
-- Every command received (Telegram, WebUI, system, strategy) and action taken
-- is logged here for full traceability.
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL NOT NULL DEFAULT (unixepoch()),
    source      TEXT NOT NULL,             -- telegram | web_ui | system | strategy
    actor       TEXT,                      -- chat_id, IP, "system", strategy_id
    strategy_id TEXT,                      -- NULL for system-wide actions
    action      TEXT NOT NULL,             -- command name or action type
    payload     TEXT,                      -- JSON — request parameters
    result      TEXT DEFAULT 'pending',    -- pending | success | failed | denied
    detail      TEXT,                      -- outcome detail, error message
    command_id  INTEGER                    -- FK to commands.id if command-driven
);

CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_strategy ON audit_log(strategy_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_source ON audit_log(source, ts DESC);

-- ── Indexes ───────────────────────────────────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_trades_strategy_status  ON trades(strategy_id, status);
CREATE INDEX IF NOT EXISTS idx_trades_symbol           ON trades(strategy_id, symbol);
CREATE INDEX IF NOT EXISTS idx_trades_entry_time       ON trades(strategy_id, entry_time DESC);
CREATE INDEX IF NOT EXISTS idx_logs_strategy_ts        ON logs(strategy_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_equity_strategy_ts      ON equity_snapshots(strategy_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_commands_pending        ON commands(strategy_id, status);
CREATE INDEX IF NOT EXISTS idx_notif_pending           ON notification_events(status, created_at);
CREATE INDEX IF NOT EXISTS idx_locks_active            ON pair_locks(strategy_id, is_active);
CREATE INDEX IF NOT EXISTS idx_events_strategy_ts      ON strategy_events(strategy_id, ts DESC);
