-- Rollback for 52_drop_trade_notify_triggers.sql.
-- Recreates the two live_trades trade-notification functions + triggers
-- verbatim from 15_event_triggers.sql (restoring the pre-51 dual-emit state).
-- Does NOT touch the risk_state circuit-breaker triggers (never dropped by 51).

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

DELETE FROM schema_migrations WHERE filename = '52_drop_trade_notify_triggers.sql';
