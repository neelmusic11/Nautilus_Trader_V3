-- 41_f005_query_indexes.sql
-- F-005 (redesign Milestone 3): cover the hot read paths that currently fall
-- back to sequential scans / disk-spill sorts because no existing index leads
-- on the columns they actually filter and order by.
--
-- Source: PG Audit 01 (2026-06-07) PERF-002/004/006, revalidated against live
-- query shapes 2026-06-11. Each index below is tied to a concrete query whose
-- WHERE/ORDER BY no current index can serve, on a table large enough for the
-- scan to matter:
--
--   * candles (3.77M rows) — load_candles_for_calibration / load_candles_s1
--     (pg_marketdata.py) filter `venue + timeframe (+ ts range)` with NO symbol,
--     so uidx_candles_sym_ts (symbol, venue, timeframe, ts DESC) can't lead.
--   * candles_5m (12.18M rows, ~211 days history) — load_candles_s1_spot /
--     load_first_bar_per_symbol_s1_spot (pg_marketdata.py) run
--     `SELECT DISTINCT symbol WHERE venue=.. AND ts>=now()-60d` and
--     `MIN(ts) GROUP BY symbol WHERE venue=..`. (venue, ts DESC) bounds the scan
--     to the venue + the selective 60-day ts window (~28% of the table) instead
--     of a full 12M-row seq scan; the existing uidx_candles_5m_sym_ts
--     (symbol, venue, ts) leads on symbol and can't filter venue without scanning
--     every symbol. NOTE: these are DISTINCT/GROUP-BY-symbol shapes, and stock
--     PostgreSQL has NO loose/skip index scan — it bitmap-scans the matched rows
--     and HashAggregates regardless of whether `symbol` is in the index (verified
--     by EXPLAIN: (venue, symbol, ts) and (venue, ts) produce the SAME bitmap+hash
--     plan, and the narrower (venue, ts) is cheaper). A wider (venue, symbol, ts)
--     could in principle go index-only-scan + Unique on the real populated table,
--     but the planner did not choose it on test data; re-measure at Re-Arm against
--     the real 12M rows before widening — do not widen speculatively.
--   * funding_rates (533K rows) — load_funding_rates runs
--     ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY ts DESC); the existing
--     (symbol, ts ASC) / (symbol, venue, ts DESC) indexes don't give the planner
--     a sort-avoiding path (EXPLAIN confirmed full sort → disk spill; a dedicated
--     (symbol, ts DESC) index is cheaper: cost 81,588 vs 113,948 forced). The
--     existing (symbol, ts ASC) index is INTENTIONALLY KEPT alongside this one:
--     they serve opposite orderings — the new DESC index serves the inner window
--     (per-symbol newest-first), the ASC index serves the function's OUTER
--     `ORDER BY symbol, ts` (ascending) sort-free. Neither is redundant.
--   * nui_commands — the reaper / heartbeat status-only queries
--     (MIN(issued_at) WHERE status='pending', WHERE status='processing' AND
--     lease_expires_ts<?, GROUP BY status) can't use idx_nui_commands_strategy_status
--     (strategy_id, status) because they carry no strategy_id. The PARTIAL index
--     below covers only actionable rows, so it stays a handful of entries
--     regardless of total table growth (F-006 owns the retention/DELETE gap).
--     Note: the reaper's lease_expires_ts predicate lands as a residual heap
--     Filter (not an Index Cond) — that's fine because the partial predicate
--     keeps the candidate set to the few in-flight rows, so the filter is cheap.
--
-- DELIBERATELY NOT ADDED:
--   * live_trades — the table holds 85 rows live. A seq scan + sort there is
--     sub-microsecond; an index would be pure write-cost with no read benefit.
--     The audit's idx_lt_* recommendations are correctly-shaped but unjustified
--     at this cardinality. Revisit only if live_trades grows orders of magnitude.
--   * equity_snapshots PERF-003 — its fix is a query REWRITE
--     (CROSS JOIN LATERAL using the existing idx_equity_strategy_ts), not a new
--     index. Tracked separately (manager-router code change + behavioural test).
--
-- CONCURRENTLY note (same rationale as 40_portfolio_stats_covering_indexes.sql):
-- this file runs inside the init transaction on a FRESH database (Re-Arm wipes
-- PG per §A3 then replays init before any backfill), so the indexes build
-- instantly on empty tables and CONCURRENTLY is neither needed nor permitted in
-- a transaction. If these indexes are ever applied to a LIVE, populated DB
-- WITHOUT a wipe, do NOT run this file as-is — build each one out-of-band with
-- `CREATE INDEX CONCURRENTLY` (outside any transaction) so the candles /
-- candles_5m write paths are never locked, then let the tail ledger row register
-- it. The live-apply runbook variant is recorded in the rollback file header.

BEGIN;

-- candles: venue + timeframe (+ ts range) with no symbol filter.
CREATE INDEX IF NOT EXISTS idx_candles_venue_tf_ts
    ON candles (venue, timeframe, ts DESC);

-- candles_5m: bound the DISTINCT-symbol / MIN(ts)-per-symbol discovery scans to
-- venue + the 60-day ts window (no loose/skip scan in stock PG — see header).
CREATE INDEX IF NOT EXISTS idx_candles_5m_venue_ts
    ON candles_5m (venue, ts DESC);

-- funding_rates: sort-avoiding path for PARTITION BY symbol ORDER BY ts DESC.
CREATE INDEX IF NOT EXISTS idx_funding_rates_sym_ts_desc
    ON funding_rates (symbol, ts DESC);

-- nui_commands: status-only reaper/heartbeat queries. Partial → stays tiny.
CREATE INDEX IF NOT EXISTS idx_nui_commands_actionable
    ON nui_commands (status, issued_at)
    WHERE status IN ('pending', 'processing');

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('41_f005_query_indexes.sql', '74551c514a4c9b8a88c959b175e3de57') ON CONFLICT DO NOTHING;
