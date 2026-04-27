-- Rollback for 29_nui_audit_log_notify.sql.
-- Drops the trigger that emits OPERATOR_COMMAND envelopes on the
-- nautilus_events channel, then drops the supporting function.
DROP TRIGGER IF EXISTS trg_nui_audit_log_notify ON nui_audit_log;
DROP FUNCTION IF EXISTS notify_nui_audit_log() CASCADE;
