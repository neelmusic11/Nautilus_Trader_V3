-- 42_operational_log_retention.sql
-- F-006 (redesign Milestone 3): retention for the operational/log tables that
-- have NO retention and grow unbounded (PG Audit 01 RS-005/006/007/008,
-- SCH-012). These are distinct from the market-data / trade tables that
-- scripts/hot-tier-trim.sh already trims behind the cold-archive
-- verify-before-destroy gate — operational logs are NOT cold-archived to
-- Parquet, so they get a direct age/terminal-state prune, not an archive gate.
--
-- This file installs the authoritative prune LOGIC as a SQL function
-- (prune_operational_logs) — the same pattern as the pre-existing, never-called
-- prune_strategy_events (RS-005). Scheduling is wired in
-- postgres/scheduler/crontab (busybox crond has no pg_cron — pg_cron is not
-- installable on this image, verified 2026-06-11). The function is the testable
-- unit; the cron call is the runtime trigger (lands at Re-Arm).
--
-- TIMESTAMP TYPES (verified vs live schema 2026-06-11) — these tables do NOT
-- use timestamptz uniformly; getting the predicate type wrong silently prunes
-- nothing or everything:
--   equity_snapshots.ts      double precision (epoch seconds)
--   notification_events.created_at  double precision (epoch seconds)
--   strategy_events.created_at      timestamptz
--   nui_strategy_events.ts   double precision (epoch seconds)
--   component_state_log.created_at  timestamptz
--   nui_commands.issued_at / completed_at  double precision (epoch seconds)
--
-- DELIBERATELY EXCLUDED:
--   * nui_audit_log — RS-008 lists it, but 35_audit_log_immutability.sql does
--     REVOKE ALL ON nui_audit_log FROM nt_trading_ops and it is a hash-chained
--     append-only audit log (aaa_compute_audit_hash BEFORE INSERT). The ops role
--     CANNOT delete from it by design, and pruning a hash chain breaks integrity
--     verification. Retention of the audit log is a separate, deliberate
--     compliance decision (superuser + chain re-anchor) — NOT routine sweep.
--   * portfolio_stats — bounded to one row per stat by F-001 upsert; no time
--     retention needed (full history → Phase H cold-archive).
--   * live_trades / candles / funding_rates / order_events / reconciliation_log
--     and NT-core tables — already trimmed by hot-tier-trim.sh (archive-gated).
--
-- ACTIVE-ROW SAFETY: nui_commands prunes ONLY terminal rows (status IN
-- ('done','failed')); pending/processing (in-flight operator commands) are NEVER
-- deleted. All other tables here are pure event/snapshot logs with no "active"
-- concept. The function NEVER touches open trades or active commands.
--
-- Windows are conservative defaults and fully parameterised (operator-tunable
-- per call / per cron line). Runs in the init transaction on a fresh DB at
-- Re-Arm (CREATE FUNCTION is transaction-safe); rollback drops the function.

BEGIN;

CREATE OR REPLACE FUNCTION prune_operational_logs(
    p_equity_days              int DEFAULT 90,
    p_notification_days        int DEFAULT 90,
    p_strategy_events_days     int DEFAULT 7,
    p_nui_strategy_events_days int DEFAULT 30,
    p_component_state_days     int DEFAULT 30,
    p_nui_commands_days        int DEFAULT 30
)
RETURNS TABLE(tbl text, deleted bigint)
LANGUAGE plpgsql
AS $fn$
DECLARE
    _n bigint;
BEGIN
    -- epoch-double tables: compare against extract(epoch FROM cutoff)
    DELETE FROM equity_snapshots
     WHERE ts < extract(epoch FROM now() - make_interval(days => p_equity_days));
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'equity_snapshots'; deleted := _n; RETURN NEXT;

    DELETE FROM notification_events
     WHERE created_at < extract(epoch FROM now() - make_interval(days => p_notification_days));
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'notification_events'; deleted := _n; RETURN NEXT;

    -- Plan 14 S3 (gate E1): the unified `events` table absorbed strategy_events,
    -- nui_strategy_events, component_state_log (and 8 other former log tables). Prune
    -- per CATEGORY at the windows the old tables used; events.created_at is timestamptz
    -- (idx_events_created_at supports the predicate). Categories that had NO retention
    -- before the merge (regime/cache_integrity/signal/reconciliation/position_check/
    -- instrument_status/timestamp_audit/health) remain unpruned, as before.
    DELETE FROM events
     WHERE category = 'strategy'
       AND created_at < now() - make_interval(days => p_strategy_events_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:strategy'; deleted := _n; RETURN NEXT;

    DELETE FROM events
     WHERE category = 'nui_strategy'
       AND created_at < now() - make_interval(days => p_nui_strategy_events_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:nui_strategy'; deleted := _n; RETURN NEXT;

    DELETE FROM events
     WHERE category = 'component_state'
       AND created_at < now() - make_interval(days => p_component_state_days);
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'events:component_state'; deleted := _n; RETURN NEXT;

    -- nui_commands: TERMINAL rows ONLY — pending/processing are in-flight
    -- operator commands and must never be pruned. Use completed_at when set,
    -- else issued_at (a terminal row should have completed_at, but be safe).
    DELETE FROM nui_commands
     WHERE status IN ('done', 'failed')
       AND COALESCE(completed_at, issued_at)
           < extract(epoch FROM now() - make_interval(days => p_nui_commands_days));
    GET DIAGNOSTICS _n = ROW_COUNT; tbl := 'nui_commands'; deleted := _n; RETURN NEXT;

    RETURN;
END;
$fn$;

COMMENT ON FUNCTION prune_operational_logs(int, int, int, int, int, int) IS
    'F-006: prune unbounded operational/log tables by age (terminal rows only for '
    'nui_commands). Excludes nui_audit_log (immutable/hash-chained). Returns '
    'per-table deleted counts. Scheduled nightly via postgres/scheduler/crontab.';

-- Retire the dead, never-called prune_strategy_events(int) (RS-005) — it pruned
-- strategy_events but had zero callers and no cron line. prune_operational_logs
-- above now owns strategy_events retention, so the old function is superseded
-- (anti-drift rule 4: no v2-alongside-v1). Its forward definition lives in
-- 14_event_system.sql; we retire it here rather than rewrite that migration.
-- Idempotent; not restored on rollback (it was dead code).
DROP FUNCTION IF EXISTS prune_strategy_events(integer);

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('42_operational_log_retention.sql', '91aa80b88326261083c2c8e6f3511fff') ON CONFLICT DO NOTHING;
