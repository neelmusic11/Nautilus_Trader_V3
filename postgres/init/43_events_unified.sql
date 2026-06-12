-- 43_events_unified.sql
-- Plan 14 · S3 (DB schema rationalization) — the unified event/log table.
--
-- Collapses 11 narrow append-only event/log tables into ONE table `events`:
--   strategy_events, nui_strategy_events, component_state_log, regime_log,
--   cache_integrity_log, signal_events, reconciliation_events,
--   position_check_events, instrument_status_log, timestamp_audit_log,
--   health_events.
-- Design + verified inventory: docs/dev_plan/14b_DB_EVENTS_UNIFICATION_DESIGN.md §7.
--
-- THIS FILE IS THE ADDITIVE HALF (S3 step 1). It CREATES `events` only — it does
-- NOT drop the 11 old tables and does NOT repoint any writer/reader. Those are
-- the fleet-coupled cutover (S3 steps 3–6) that rebuilds the strategy/manager/
-- relay images and can only be validated when the fleet restarts → they land in
-- the Re-Arm cutover (§A3). Until then `events` coexists, empty, with the 11
-- source tables. Building it now means Re-Arm's fresh-initdb replay proves the
-- schema + NOTIFY contract before the cutover rides on top.
--
-- DESIGN NOTES (14b §7b/§7d, evidence-driven):
--  * PLAIN table, NOT range-partitioned. The 11 sources total ~1,900 slow-growing
--    rows (the high-volume logs nui_logs/notification_events are EXCLUDED from the
--    merge). Partitioning ~1,900 rows is over-engineering; a plain indexed table +
--    the F-006 prune is simpler and sufficient ("simple robust precise fast").
--  * NOTIFY contract preserved byte-for-byte. The telegram-relay LISTENs on
--    'nautilus_events'. Today 3 source tables notify it (strategy/signal/
--    reconciliation), each with its own envelope. The unifying rule: log_event()
--    stores the COMPLETE relay envelope in `payload` (the strategy_events
--    convention), and the trigger below simply forwards NEW.payload::text for the
--    notify-categories — same bytes the relay already parses. Per-category envelope
--    construction moves into the (testable) Python writer at cutover, not SQL.

BEGIN;

-- ─── The unified table ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS events (
    id              BIGSERIAL       PRIMARY KEY,
    ts              TIMESTAMPTZ     NOT NULL DEFAULT NOW(),  -- canonical event time
    category        TEXT            NOT NULL,                -- source bucket (see below)
    type            TEXT,                                    -- per-source event_type/event/check_type/action
    strategy_id     TEXT,                                    -- nullable
    instrument_id   TEXT,                                    -- nullable
    severity        TEXT,                                    -- info|warn|error (derived; nullable)
    payload         JSONB           NOT NULL DEFAULT '{}',   -- all remaining structured columns; for
                                                             --   notify-categories this is the FULL relay envelope
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW()   -- row insert time (retention predicate)
);

-- category vocabulary (one per merged source):
--   'strategy'         ← strategy_events            (trade/breaker telemetry; NOTIFY)
--   'nui_strategy'     ← nui_strategy_events        (register/stop/crash lifecycle)
--   'component_state'  ← component_state_log        (NT component state changes)
--   'regime'           ← regime_log                 (S6 regime transitions)
--   'cache_integrity'  ← cache_integrity_log        (boot cache checks)
--   'signal'           ← signal_events              (strategy signals; NOTIFY)
--   'reconciliation'   ← reconciliation_events      (corrective orders; NOTIFY)
--   'position_check'   ← position_check_events      (cached-vs-venue qty discrepancy)
--   'instrument_status'← instrument_status_log      (venue instrument trading/quoting)
--   'timestamp_audit'  ← timestamp_audit_log        (ts precision anomalies)
--   'health'           ← health_events              (reserved; no live writer today)

-- ─── Indexes (the query surface the 11 sources served; 14b §7f) ──────────────
-- Per-source "FROM <table> WHERE event_type=… ORDER BY ts" → (category, type, ts).
CREATE INDEX IF NOT EXISTS idx_events_category_type_ts
    ON events (category, type, ts DESC);
-- Per-strategy timelines (regime_timeline, component/strategy queries).
CREATE INDEX IF NOT EXISTS idx_events_strategy_ts
    ON events (strategy_id, ts DESC);
-- Retention prune predicate (F-006-style age sweep).
CREATE INDEX IF NOT EXISTS idx_events_created_at
    ON events (created_at);
-- Gate B2 (14b §7h): the /component-health reader does DISTINCT ON (component_id)
-- ORDER BY component_id, created_at DESC over category='component_state'. component_id
-- lives in payload after the merge, so serve it with a partial expression index.
CREATE INDEX IF NOT EXISTS idx_events_component_id
    ON events ((payload->>'component_id'), created_at DESC)
    WHERE category = 'component_state';

-- ─── Unified NOTIFY trigger (preserves the 'nautilus_events' relay contract) ──
-- Mirrors notify_strategy_event() (14_event_system.sql): forward the full envelope
-- stored in payload, with the PG NOTIFY ~8000-byte guard (INSERT always succeeds;
-- NOTIFY is best-effort, falling back to a minimal locator envelope when oversized).
-- Only the categories that notify today fire; everything else is a silent log row.
CREATE OR REPLACE FUNCTION notify_event() RETURNS TRIGGER AS $$
DECLARE
    _payload TEXT;
BEGIN
    IF NEW.category IN ('strategy', 'signal', 'reconciliation') THEN
        _payload := NEW.payload::text;
        IF length(_payload) <= 7900 THEN
            PERFORM pg_notify('nautilus_events', _payload);
        ELSE
            -- Truncation fallback. Key it 'event' (NOT 'type') so the relay's
            -- envelope.get("event") read (pg_subscriber.py) still resolves —
            -- preserving the notify_strategy_event() contract byte-for-byte — and
            -- add 'category' so a consumer can recover the full row by category.
            -- The 'event' value must match the discriminator the FULL-payload path
            -- carries, NOT NEW.type: for signal/reconciliation the full envelope's
            -- discriminator is the constant 'SIGNAL_EVENT'/'RECONCILIATION_EVENT'
            -- (NEW.type there is signal_type/event_type, e.g. 'ENTRY'/'CORRECTIVE_ORDER').
            -- For strategy the discriminator IS NEW.type (= the envelope's "event").
            PERFORM pg_notify('nautilus_events', json_build_object(
                'id', NEW.id,
                'event', CASE NEW.category
                             WHEN 'signal'         THEN 'SIGNAL_EVENT'
                             WHEN 'reconciliation' THEN 'RECONCILIATION_EVENT'
                             ELSE NEW.type
                         END,
                'category', NEW.category,
                'strategy_id', NEW.strategy_id,
                'ts', extract(epoch FROM NEW.ts),
                'truncated', true
            )::text);
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- PG 14+ CREATE OR REPLACE TRIGGER: idempotent and survives a function
-- return-type change without the DROP+CREATE race (matches the 14_event_system.sql
-- rationale for trg_strategy_event_notify under ON_ERROR_STOP=1).
CREATE OR REPLACE TRIGGER trg_event_notify
    AFTER INSERT ON events
    FOR EACH ROW EXECUTE FUNCTION notify_event();

-- ─── Permissions ─────────────────────────────────────────────────────────────
-- strategy_user is the in-container app role (same grant shape as the 11 sources).
-- Append-only by convention; no REVOKE UPDATE here to match the source tables'
-- existing INSERT/UPDATE grants (the cutover keeps semantics identical).
GRANT SELECT, INSERT, UPDATE ON events TO strategy_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO strategy_user;

COMMENT ON TABLE events IS
    'Plan 14 S3: unified append-only event/log table collapsing 11 narrow sources. '
    'category = source bucket; payload = source-specific fields (full relay envelope '
    'for notify-categories). NOTIFY ''nautilus_events'' preserved via notify_event(). '
    'Retention: F-006 prune_operational_logs extended to events at cutover.';

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('43_events_unified.sql', '4a8dd822ea8a8b5f791d84f961f3473c') ON CONFLICT DO NOTHING;
