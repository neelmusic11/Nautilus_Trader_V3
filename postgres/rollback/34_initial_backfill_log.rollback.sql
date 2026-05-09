-- Rollback for 34_initial_backfill_log.sql.
-- Drops the operational-bootstrap sentinel table.
-- After rollback, the next data-updater startup would re-detect the
-- deployment as fresh (no completed sentinel) and could trigger another
-- initial historical backfill — but the empty-tables gate inside the
-- worker would still prevent overwrites if marketdata is already populated.

DROP TABLE IF EXISTS initial_backfill_log;
