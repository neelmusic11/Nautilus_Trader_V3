-- Rollback for 51_order_events_tags.sql.
-- Drops the tags column. WARNING: this discards the safety-tag classification
-- signal for the Failed Entries panel; a denied MARKET reduce-only protective
-- close reverts to rendering as a normal entry (the I-4 H1 gap). The bridge
-- writer's column-existence guard means it keeps writing rows (without tags)
-- after this rollback — no order_events persistence outage.
ALTER TABLE IF EXISTS order_events DROP COLUMN IF EXISTS tags;
