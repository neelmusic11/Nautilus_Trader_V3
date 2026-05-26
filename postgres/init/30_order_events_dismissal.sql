-- 30_order_events_dismissal.sql
-- Item 40: server-side durable dismissal for Failed Entries.
--
-- Operator's complaint: Skip on the Failed Entries panel only writes to
-- the operator's localStorage, so every browser sees a different "queue"
-- and the dismissal vanishes on reload. Plus there's no way to bulk-clear
-- a stale group of rejections after the underlying issue is fixed.
--
-- This migration adds a dismissed_at column. The /reports/failed-entries
-- endpoint filters it out, and a new /reports/failed-entries/dismiss
-- endpoint marks rows (by id or by (strategy, symbol) for the deduped
-- "dismiss whole group" path) as dismissed.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS.

ALTER TABLE order_events
    ADD COLUMN IF NOT EXISTS dismissed_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_order_events_undismissed_rejections
    ON order_events (ts_event DESC)
    WHERE dismissed_at IS NULL
      AND event_type IN ('REJECTED','DENIED','CANCEL_REJECTED','MODIFY_REJECTED');

INSERT INTO schema_migrations(filename, checksum) VALUES ('30_order_events_dismissal.sql', 'b2c9dc3fb0860e378a02c6a18347e203') ON CONFLICT DO NOTHING;
