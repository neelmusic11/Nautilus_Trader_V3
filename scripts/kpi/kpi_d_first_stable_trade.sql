-- scripts/kpi/kpi_d_first_stable_trade.sql
--
-- KPI-D: median time-to-first-stable-trade per new-strategy add.
-- Baseline 2026-05-21: 4–7 days per `00_journey_today.md §6`; 0/3 recent cohorts
-- reach the 7-day fix-free window (so all baselines flag `is_stable_7d=false`).
-- Target post-A: ~3 days; post-B: ~1 day; post-B+: ~1 day (unchanged).
--
-- Run against the `trading_ops` database (where `live_trades` lives):
--   psql -U <user> -d trading_ops -f scripts/kpi/kpi_d_first_stable_trade.sql
--
-- Inputs: a staging temp table `kpi_d_adds` populated by the wrapper script.
-- Schema:
--   strategy_id   TEXT NOT NULL  — alias as written in live_trades.strategy_id
--   add_ts        TIMESTAMPTZ    — commit timestamp of the strategy's "add" commit
--   next_fix_ts   TIMESTAMPTZ    — earliest fix-commit ts touching that strategy
--                                  AFTER add_ts (NULL if no fix yet seen)
--
-- The wrapper populates this from `git log` over the last 30 days, then runs
-- this file. The query computes per-strategy + an overall median row.
--
-- ----------------------------------------------------------------------------
-- Stub creation: idempotent so the file is runnable standalone for smoke-tests.
-- A real wrapper does NOT need to insert here; it builds and populates the temp.

BEGIN;

CREATE TEMP TABLE IF NOT EXISTS kpi_d_adds (
    strategy_id   TEXT        NOT NULL,
    add_ts        TIMESTAMPTZ NOT NULL,
    next_fix_ts   TIMESTAMPTZ
);

-- If the wrapper did not seed kpi_d_adds, seed a sentinel row pulled from
-- live_trades itself so the query is non-empty (used by the smoke-run path).
INSERT INTO kpi_d_adds (strategy_id, add_ts, next_fix_ts)
SELECT
    strategy_id,
    DATE_TRUNC('day', MIN(created_ts)) AS add_ts,
    NULL::timestamptz                  AS next_fix_ts
FROM live_trades
GROUP BY strategy_id
ON CONFLICT DO NOTHING;

-- Per-strategy first-trade + stability flag.
WITH first_trade AS (
    SELECT
        a.strategy_id,
        a.add_ts,
        a.next_fix_ts,
        MIN(lt.entry_ts) FILTER (WHERE lt.entry_ts > a.add_ts) AS first_trade_ts
    FROM kpi_d_adds a
    LEFT JOIN live_trades lt
        ON  lt.strategy_id = a.strategy_id
        AND lt.entry_ts IS NOT NULL
    GROUP BY a.strategy_id, a.add_ts, a.next_fix_ts
),
scored AS (
    SELECT
        strategy_id,
        add_ts,
        first_trade_ts,
        next_fix_ts,
        CASE
            WHEN first_trade_ts IS NULL THEN NULL::numeric
            ELSE ROUND(EXTRACT(epoch FROM (first_trade_ts - add_ts)) / 86400.0, 2)
        END AS time_to_first_trade_days,
        CASE
            WHEN first_trade_ts IS NULL                          THEN FALSE
            WHEN next_fix_ts IS NULL                              THEN TRUE
            WHEN first_trade_ts + INTERVAL '7 days' <= next_fix_ts THEN TRUE
            ELSE FALSE
        END AS is_stable_7d
    FROM first_trade
)
SELECT
    strategy_id,
    add_ts,
    first_trade_ts,
    time_to_first_trade_days,
    is_stable_7d,
    next_fix_ts
FROM scored
ORDER BY strategy_id;

-- Aggregate: median time-to-first-trade across the cohort and the fraction
-- of strategies reaching the 7-day fix-free window. Returned as a second
-- result set so the wrapper can pipe it to the digest line.
WITH first_trade AS (
    SELECT
        a.strategy_id,
        a.add_ts,
        a.next_fix_ts,
        MIN(lt.entry_ts) FILTER (WHERE lt.entry_ts > a.add_ts) AS first_trade_ts
    FROM kpi_d_adds a
    LEFT JOIN live_trades lt
        ON  lt.strategy_id = a.strategy_id
        AND lt.entry_ts IS NOT NULL
    GROUP BY a.strategy_id, a.add_ts, a.next_fix_ts
),
scored AS (
    SELECT
        strategy_id,
        ROUND(EXTRACT(epoch FROM (first_trade_ts - add_ts)) / 86400.0, 2)
            AS time_to_first_trade_days,
        CASE
            WHEN first_trade_ts IS NULL                          THEN FALSE
            WHEN next_fix_ts IS NULL                              THEN TRUE
            WHEN first_trade_ts + INTERVAL '7 days' <= next_fix_ts THEN TRUE
            ELSE FALSE
        END AS is_stable_7d
    FROM first_trade
)
SELECT
    COUNT(*)                                                       AS n_strategies,
    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY time_to_first_trade_days)
                                                                   AS median_days,
    SUM(CASE WHEN is_stable_7d THEN 1 ELSE 0 END)                  AS n_stable_7d,
    ROUND(
        100.0 *
        SUM(CASE WHEN is_stable_7d THEN 1 ELSE 0 END)::numeric /
        NULLIF(COUNT(*), 0),
        1
    )                                                              AS pct_stable_7d
FROM scored
WHERE time_to_first_trade_days IS NOT NULL;

ROLLBACK;  -- never mutate; this file is read-only KPI computation
