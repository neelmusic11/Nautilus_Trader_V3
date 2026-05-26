-- 29_nui_audit_log_notify.sql
-- Telegram visibility for operator commands.
--
-- Item 47-A in CUTOVER_PORT_LOG.md. Operator-issued commands (force_exit,
-- modify_stop, pause/resume, reconcile_now, etc.) are routed via PG
-- nui_commands and audited in nui_audit_log. Telegram-relay listens on the
-- nautilus_events channel which is only NOTIFY'd by strategy_events,
-- live_trades, risk_state, reconciliation_log, signal_events. Result:
-- nothing the operator does is ever telegrammed back. They have no
-- confirmation that a command succeeded — or critically, when one fails
-- (the modify_stop "no handler registered" case the operator hit).
--
-- This trigger emits to the same nautilus_events channel telegram-relay
-- already listens to, using a synthesized OPERATOR_COMMAND envelope. Only
-- terminal cmd_executed:* rows fire (one per command, success or failure)
-- — cmd_received and the initial web_ui audit row are silenced to avoid
-- 3x telegram spam per command.

CREATE OR REPLACE FUNCTION notify_nui_audit_log()
RETURNS TRIGGER AS $$
DECLARE
    _envelope TEXT;
BEGIN
    IF NEW.action NOT LIKE 'cmd_executed:%' THEN
        RETURN NEW;
    END IF;
    _envelope := json_build_object(
        'strategy_id', NEW.strategy_id,
        'event',       'OPERATOR_COMMAND',
        'ts',          NEW.ts,
        'data', json_build_object(
            'action',     regexp_replace(NEW.action, '^cmd_executed:', ''),
            'result',     NEW.result,
            'detail',     NEW.detail,
            'source',     NEW.source,
            'actor',      NEW.actor,
            'command_id', NEW.command_id
        )
    )::text;
    IF length(_envelope) <= 7900 THEN
        PERFORM pg_notify('nautilus_events', _envelope);
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_nui_audit_log_notify ON nui_audit_log;
CREATE TRIGGER trg_nui_audit_log_notify
    AFTER INSERT ON nui_audit_log
    FOR EACH ROW EXECUTE FUNCTION notify_nui_audit_log();

INSERT INTO schema_migrations(filename, checksum) VALUES ('29_nui_audit_log_notify.sql', 'cd62cc2d978d4af75bf2dcf93a307555') ON CONFLICT DO NOTHING;
