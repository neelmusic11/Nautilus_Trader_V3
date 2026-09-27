-- 56_terminal_kill_latch.sql rollback
-- Destructive by definition: only use during an approved rollback window after
-- recording active KILLED latches for the operator.

BEGIN;
DROP TABLE IF EXISTS strategy_terminal_kill_latch;
DELETE FROM schema_migrations WHERE filename = '56_terminal_kill_latch.sql';
COMMIT;
