-- 43_events_unified.rollback.sql
-- Reverses 43_events_unified.sql (Plan 14 S3 additive half). Drops the unified
-- `events` table, its NOTIFY trigger, and the trigger function. Safe/idempotent.
--
-- This is the ADDITIVE-half rollback only: 43 creates `events` and touches none of
-- the 11 source tables, so this rollback likewise touches only `events`. The 11
-- sources are unaffected (they are dropped — with their own rollback — in the
-- cutover migration that lands at Re-Arm, not here).
--
-- CASCADE drops the AFTER INSERT trigger with the table; the function is dropped
-- explicitly. No data migration to reverse (events is empty until the cutover
-- repoints writers).

BEGIN;

DROP TRIGGER IF EXISTS trg_event_notify ON events;
DROP TABLE IF EXISTS events CASCADE;
DROP FUNCTION IF EXISTS notify_event();

COMMIT;
