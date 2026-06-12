-- 40_portfolio_stats_covering_indexes.sql
-- F-001 (redesign Milestone 2): bound the portfolio_stats disk-bomb.
--
-- portfolio_stats was insert-only (no ON CONFLICT) with a deliberate
-- "persistent — NEVER retention" override (2026-04-30), so it grew unbounded:
-- ~517 rows/min, ~39 days to disk exhaustion (PG Audit 01 RS-001). All three
-- readers (diagnostics GET /stats, risk /rate-utilization, /max-notionals)
-- project to the LATEST row per (strategy_id, stat_name, currency) only — no
-- reader consumes history.
--
-- Fix (operator decision 2026-06-11 — Option 1 "upsert-to-latest"): the bridge
-- writers (_insert_portfolio_stat / _insert_portfolio_stats_batch) convert to
-- INSERT ... ON CONFLICT DO UPDATE against the unique key below, so the table
-- holds exactly one current row per stat — bounded by distinct-stat
-- cardinality, not time. Full-history retention is deferred to Phase H (tee the
-- stat stream to the cold-archive, off the hot path).
--
-- Applies to a FRESH database: Re-Arm wipes PG per §A3, so the new UNIQUE index
-- builds cleanly on an empty table and the writers upsert from row 1. The
-- one-time dedup/truncate of the existing 6.5M live rows is a Re-Arm operation
-- (a live unique-index build would fail on the current duplicates). Indexes are
-- plain (not CONCURRENTLY) because init runs in a transaction on an empty table.

BEGIN;

-- Upsert key. COALESCE(currency,'') because a plain NULL is distinct in a
-- unique index, so NULL-currency rows (the returns-stats) would still
-- accumulate without the expression.
CREATE UNIQUE INDEX IF NOT EXISTS uidx_portfolio_stats_key
    ON portfolio_stats (strategy_id, stat_name, COALESCE(currency, ''));

-- Covering indexes for the two reader DISTINCT ON ... ORDER BY query shapes
-- (diagnostics orders by created_at DESC; risk orders by ts_calculated DESC).
CREATE INDEX IF NOT EXISTS idx_portfolio_stats_distinct_on
    ON portfolio_stats (strategy_id, stat_name, currency, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_portfolio_stats_ts_calc
    ON portfolio_stats (strategy_id, stat_name, ts_calculated DESC);

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('40_portfolio_stats_covering_indexes.sql', '16354a3cb0ebea6f11b63760357fdb6d') ON CONFLICT DO NOTHING;
