-- AL-P1-SCHEMA-001: Create order_events table for full order lifecycle audit trail
-- Stores all NT OrderEvent types (17 classes): INITIALIZED, SUBMITTED, ACCEPTED,
-- REJECTED, DENIED, FILLED, PARTIALLY_FILLED, CANCELED, EXPIRED, TRIGGERED,
-- PENDING_UPDATE, PENDING_CANCEL, MODIFIED, MODIFY_REJECTED, CANCEL_REJECTED,
-- RELEASED, EMULATED.
-- Safe to run on existing databases (IF NOT EXISTS).

CREATE TABLE IF NOT EXISTS order_events (
    id              BIGSERIAL PRIMARY KEY,
    event_type      TEXT NOT NULL,         -- INITIALIZED, SUBMITTED, FILLED, etc.
    trader_id       TEXT NOT NULL,         -- NT TraderId
    strategy_id     TEXT NOT NULL,         -- strategy that owns this order
    instrument_id   TEXT NOT NULL,         -- e.g. BTCUSDT-PERP.BINANCE
    client_order_id TEXT NOT NULL,         -- NT-assigned client order ID
    venue_order_id  TEXT,                  -- exchange-assigned order ID (NULL until ACCEPTED)
    account_id      TEXT,                  -- NT AccountId
    side            TEXT,                  -- BUY / SELL
    order_type      TEXT,                  -- MARKET, LIMIT, STOP_MARKET, etc.
    quantity        NUMERIC,              -- order quantity in base units
    price           NUMERIC,              -- limit price (NULL for market orders)
    trigger_price   NUMERIC,              -- stop/trigger price (NULL for non-stop orders)
    reason          TEXT,                  -- rejection/denial/cancel reason text
    last_qty        NUMERIC,              -- fill quantity (FILLED events)
    last_px         NUMERIC,              -- fill price (FILLED events)
    cum_qty         NUMERIC,              -- cumulative filled quantity
    avg_px          NUMERIC,              -- volume-weighted average fill price
    commission      NUMERIC,              -- fill commission amount
    liquidity_side  TEXT,                  -- MAKER / TAKER (FILLED events)
    reconciliation  BOOLEAN DEFAULT FALSE, -- true if event came from reconciliation
    ts_event        BIGINT NOT NULL,      -- event timestamp (unix nanoseconds)
    ts_init         BIGINT NOT NULL,      -- init timestamp (unix nanoseconds)
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- Primary query: all events for a strategy, ordered by time
CREATE INDEX IF NOT EXISTS idx_order_events_strategy
    ON order_events (strategy_id, ts_event);

-- Instrument-level queries (per-symbol event history)
CREATE INDEX IF NOT EXISTS idx_order_events_instrument
    ON order_events (instrument_id, ts_event);

-- Order-level queries (full lifecycle of a single order)
CREATE INDEX IF NOT EXISTS idx_order_events_client_order
    ON order_events (client_order_id);

-- Fast lookup of rejection/denial events for monitoring dashboards
CREATE INDEX IF NOT EXISTS idx_order_events_rejections
    ON order_events (event_type)
    WHERE event_type IN ('REJECTED', 'DENIED', 'CANCEL_REJECTED', 'MODIFY_REJECTED');

-- NUIBridgeActor writes order lifecycle rows from strategy containers.
GRANT SELECT, INSERT, UPDATE ON order_events TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

INSERT INTO schema_migrations(filename, checksum) VALUES ('17_order_events.sql', 'c9d9f0d6d8df0d625efb3787498437d6') ON CONFLICT DO NOTHING;
