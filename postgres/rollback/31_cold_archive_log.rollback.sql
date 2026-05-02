-- Rollback for 31_cold_archive_log.sql.
--
-- Removes the WS-1 Stage 4 v3 audit table that tracks (table, monthly
-- partition) tuples cold-archived to the CSV+zstd tier. Idempotent — safe
-- to re-run. Drops the index first then the table; CASCADE not required
-- because nothing references this table by FK.
--
-- Run via: docker exec -i nt-v3-postgres psql -U nt_trading_ops -d nt_trading
--          < postgres/rollback/31_cold_archive_log.rollback.sql
--
-- After rollback, the cold-archive.sh writer's R-1 first-run guard +
-- audit-table-absent CREATE-IF-NOT-EXISTS recovery (audit-3 F-RECOV-4)
-- will re-create the table on next archive run.

DROP INDEX IF EXISTS idx_cold_archive_log_archived_at;
DROP TABLE IF EXISTS cold_archive_log CASCADE;
