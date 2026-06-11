-- 42_operational_log_retention.rollback.sql
-- Rollback for 42_operational_log_retention.sql (F-006 — redesign Milestone 3).
-- Idempotent: DROP ... IF EXISTS. Dropping the function does not affect any
-- already-pruned rows (retention is destructive by design); it only removes the
-- prune mechanism. Also remove the cron line in postgres/scheduler/crontab when
-- rolling back.

DROP FUNCTION IF EXISTS prune_operational_logs(int, int, int, int, int, int);
