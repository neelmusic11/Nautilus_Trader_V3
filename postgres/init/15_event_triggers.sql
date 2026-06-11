-- 15_event_triggers.sql
-- System-level event triggers: auto-generate strategy_events rows from data
-- table writes. Strategies write trade/risk data as they already do; triggers
-- fire notifications — zero notification code required in strategy source.
--
-- Run against the 'nautilus' database:
--   psql -U nautilus_user -d nautilus -f 15_event_triggers.sql
--
-- Depends on: 11_trading_ops_schema.sql (live_trades)
--             13_nui_consolidation.sql  (direction, pnl_pct, reason, hold_bars)
--             14_event_system.sql       (strategy_events + notify trigger)
--
-- Idempotent: all CREATE OR REPLACE FUNCTION + DROP/CREATE TRIGGER.

-- ─── TRADE_ENTRY: fires on INSERT into live_trades with status='open' ───────
--
-- Builds the same envelope format that PgEventPublisher.trade_entry() produced
-- so the relay's pg_subscriber + formatter handle it identically.
--
-- Fields available from live_trades: strategy_id, symbol, venue, direction,
-- entry_price, entry_tag, regime_state, entry_ts.
-- Fields NOT in live_trades (stop, weight): set to 0 — formatter handles
-- missing values gracefully (skips the stop line when stop=0).

CREATE OR REPLACE FUNCTION notify_trade_entry()
RETURNS TRIGGER AS $$
DECLARE
    _ts   DOUBLE PRECISION;
    _dir  TEXT;
    _data JSONB;
    _env  JSONB;
BEGIN
    -- Only fire for new open trades
    IF NEW.status <> 'open' THEN
        RETURN NEW;
    END IF;

    _ts  := EXTRACT(EPOCH FROM COALESCE(NEW.entry_ts, NOW()));
    _dir := COALESCE(
        NEW.direction,
        CASE WHEN NEW.pos_dir = 1 THEN 'long' ELSE 'short' END
    );

    _data := jsonb_build_object(
        'sym',       NEW.symbol,
        'direction', _dir,
        'price',     COALESCE(NEW.entry_price, 0),
        'stop',      0,
        'weight',    0,
        'regime',    COALESCE(NEW.regime_state, '?'),
        'entry_tag', COALESCE(NEW.entry_tag, '')
    );

    _env := jsonb_build_object(
        'strategy_id', NEW.strategy_id,
        'venue',       NEW.venue,
        'event',       'TRADE_ENTRY',
        'ts',          _ts,
        'data',        _data
    );

    INSERT INTO events (category, type, strategy_id, payload, ts)
    VALUES ('strategy', 'TRADE_ENTRY', NEW.strategy_id, _env, to_timestamp(_ts));

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_live_trades_entry ON live_trades;
CREATE TRIGGER trg_live_trades_entry
    AFTER INSERT ON live_trades
    FOR EACH ROW EXECUTE FUNCTION notify_trade_entry();


-- ─── TRADE_EXIT: fires on UPDATE when status transitions open → closed ──────
--
-- pnl_pct in live_trades is stored as a fraction (0.025 = +2.5%) by
-- PgTradeWriter — same scale the formatter expects ({pnl_pct:+.2%}).

CREATE OR REPLACE FUNCTION notify_trade_exit()
RETURNS TRIGGER AS $$
DECLARE
    _ts   DOUBLE PRECISION;
    _dir  TEXT;
    _data JSONB;
    _env  JSONB;
BEGIN
    -- Only fire on open → closed transition
    IF OLD.status <> 'open' OR NEW.status <> 'closed' THEN
        RETURN NEW;
    END IF;

    _ts  := EXTRACT(EPOCH FROM COALESCE(NEW.exit_ts, NOW()));
    _dir := COALESCE(
        NEW.direction,
        CASE WHEN NEW.pos_dir = 1 THEN 'long' ELSE 'short' END
    );

    _data := jsonb_build_object(
        'sym',         NEW.symbol,
        'direction',   _dir,
        'entry_price', COALESCE(NEW.entry_price, 0),
        'exit_price',  COALESCE(NEW.exit_price, 0),
        'pnl_pct',     COALESCE(NEW.pnl_pct, 0),
        'reason',      COALESCE(NEW.reason, ''),
        'hold_bars',   COALESCE(NEW.hold_bars, 0)
    );

    _env := jsonb_build_object(
        'strategy_id', NEW.strategy_id,
        'venue',       NEW.venue,
        'event',       'TRADE_EXIT',
        'ts',          _ts,
        'data',        _data
    );

    INSERT INTO events (category, type, strategy_id, payload, ts)
    VALUES ('strategy', 'TRADE_EXIT', NEW.strategy_id, _env, to_timestamp(_ts));

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_live_trades_exit ON live_trades;
CREATE TRIGGER trg_live_trades_exit
    AFTER UPDATE ON live_trades
    FOR EACH ROW EXECUTE FUNCTION notify_trade_exit();


-- ─── CIRCUIT_BREAKER: fires when risk_state.halted transitions to TRUE ──────
--
-- The drawdown_pct and equity values are not stored in risk_state (only the
-- boolean halted flag and peak_equity). The formatter handles missing fields
-- gracefully — it shows strategy name + "ENTRIES HALTED". The kill-switch
-- daemon and relay enrich with live equity from the dashboard DB.

CREATE OR REPLACE FUNCTION notify_circuit_breaker()
RETURNS TRIGGER AS $$
DECLARE
    _ts   DOUBLE PRECISION;
    _data JSONB;
    _env  JSONB;
BEGIN
    -- Only fire when halted transitions from false/null → true
    IF NEW.halted IS NOT TRUE THEN
        RETURN NEW;
    END IF;
    IF OLD.halted IS TRUE THEN
        RETURN NEW;
    END IF;

    _ts := EXTRACT(EPOCH FROM NOW());

    _data := jsonb_build_object(
        'drawdown_pct', 0,
        'equity',       COALESCE(NEW.peak_equity, 0)
    );

    _env := jsonb_build_object(
        'strategy_id', NEW.strategy_id,
        'event',       'CIRCUIT_BREAKER',
        'ts',          _ts,
        'data',        _data
    );

    INSERT INTO events (category, type, strategy_id, payload, ts)
    VALUES ('strategy', 'CIRCUIT_BREAKER', NEW.strategy_id, _env, to_timestamp(_ts));

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_risk_state_circuit_breaker ON risk_state;
CREATE TRIGGER trg_risk_state_circuit_breaker
    AFTER INSERT OR UPDATE ON risk_state
    FOR EACH ROW EXECUTE FUNCTION notify_circuit_breaker();


-- ─── CIRCUIT_BREAKER_RECOVERED: fires when halted transitions TRUE → FALSE ──
--
-- Signals that a strategy has been manually or automatically un-halted.
-- The formatter shows "ENTRIES RESUMED" with peak equity for context.

CREATE OR REPLACE FUNCTION notify_circuit_breaker_recovered()
RETURNS TRIGGER AS $$
DECLARE
    _ts   DOUBLE PRECISION;
    _data JSONB;
    _env  JSONB;
BEGIN
    -- Only fire when halted transitions from true → false
    IF OLD.halted IS NOT TRUE THEN
        RETURN NEW;
    END IF;
    IF NEW.halted IS NOT FALSE THEN
        RETURN NEW;
    END IF;

    _ts := EXTRACT(EPOCH FROM NOW());

    _data := jsonb_build_object(
        'equity', COALESCE(NEW.peak_equity, 0)
    );

    _env := jsonb_build_object(
        'strategy_id', NEW.strategy_id,
        'event',       'CIRCUIT_BREAKER_RECOVERED',
        'ts',          _ts,
        'data',        _data
    );

    INSERT INTO events (category, type, strategy_id, payload, ts)
    VALUES ('strategy', 'CIRCUIT_BREAKER_RECOVERED', NEW.strategy_id, _env, to_timestamp(_ts));

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_risk_state_cb_recovered ON risk_state;
CREATE TRIGGER trg_risk_state_cb_recovered
    AFTER UPDATE ON risk_state
    FOR EACH ROW EXECUTE FUNCTION notify_circuit_breaker_recovered();

INSERT INTO schema_migrations(filename, checksum) VALUES ('15_event_triggers.sql', '4304f35527ee2734c4bdf23f1398b414') ON CONFLICT DO NOTHING;
