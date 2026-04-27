-- Rollback for 30_order_events_dismissal.sql.
-- Drops the partial index over undismissed rejections then the column it
-- predicates on. WARNING: dropping `dismissed_at` discards any operator
-- dismissals applied through /reports/failed-entries/dismiss.
DROP INDEX IF EXISTS idx_order_events_undismissed_rejections;
ALTER TABLE IF EXISTS order_events DROP COLUMN IF EXISTS dismissed_at;
