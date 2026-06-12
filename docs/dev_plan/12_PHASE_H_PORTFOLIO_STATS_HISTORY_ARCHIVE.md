# Phase H — portfolio_stats full-history cold-archive

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

- **Status:** DEFERRED (defined, not started). Created 2026-06-11 by operator decision when adopting F-001 Option 1.
- **Milestone:** none yet — post-M2; schedule after the M2/M3 DB-pressure work lands and the cold-archive (WS-1 Stage 4 v3) pipeline is confirmed healthy.
- **Depends on:** F-001 (live `portfolio_stats` is now upsert-latest) + the cold-archive pipeline (`scripts/cold-archive.sh`, CSV+zstd, `NT_V3_COLD_ARCHIVE_PATH`).
- **Blocks:** nothing.

## Why this phase exists

F-001 fixed the `portfolio_stats` disk-bomb by converting the bridge writers to **upsert-to-latest**: the live table now holds exactly one current row per `(strategy_id, stat_name, currency)`. That is what every live reader needs (all project to the latest value), and it makes the table bounded by distinct-stat cardinality instead of time.

The cost of Option 1 is that **historical stat values are no longer retained** — each upsert overwrites the previous value. The operator had deliberately set `portfolio_stats = persistent NEVER retention` on 2026-04-30 because they wanted the history; F-001 Option 1 reverses that to stop the 39-day disk exhaustion.

**Phase H restores history without re-creating the disk-bomb:** keep the live table tiny (upsert-latest, unchanged) AND tee the full stat stream off the hot path into the cold-archive, where it is cheap (CSV + zstd) and never threatens the operational database/disk.

This is **F-001 Option 3** ("upsert-latest live + separate history archive"), deferred here per the operator decision (2026-06-11): "Option 1 now and Option 3 deferred to Phase H."

## Scope (when scheduled)

1. **Producer:** at each `_calc_portfolio_stats` cycle (bridge actor), in addition to the upsert, append the full row set to a cold-archive sink — either directly to the cold-archive CSV writer or via a lightweight append-only `portfolio_stats_history` staging table that the existing cold-archive job drains + truncates (so the staging table is also bounded).
2. **Archive format:** reuse the WS-1 Stage 4 v3 cold-archive (CSV+zstd partitions under `NT_V3_COLD_ARCHIVE_PATH`), partitioned by date, so history is queryable offline (e.g. for a Sharpe time-series) without touching the hot DB.
3. **No hot-path regression:** the archive write must be off the critical path (best-effort, never blocks or fails the upsert / the strategy). Mirror the RC-004/RC-005 discipline (observability must never crash the writer).
4. **Tests:** producer writes both the upsert AND the archive row; archive is bounded (staging drained/truncated); hot-path upsert unaffected when the archive sink is unavailable.

## Definition of Done

A named runtime artifact (rule 1): a cold-archive partition containing the full per-cycle stat history for ≥1 day, PLUS proof the live `portfolio_stats` table stayed upsert-latest-bounded (row count flat) over the same window. Offline: the producer + bounded-staging code + tests; the archive-growth/queryability soak lands at Re-Arm.

## Kill criterion

If teeing history to the cold-archive cannot be done without adding write latency or a failure mode to the hot upsert path (the thing F-001 just made safe), STOP and escalate — do not reintroduce an unbounded or blocking write to satisfy history retention.

## Locked decisions

- **LD-H-1 (2026-06-11):** the LIVE `portfolio_stats` table stays upsert-latest (F-001 Option 1). Phase H adds history ONLY via the off-hot-path cold-archive — it does NOT revert the live table to insert-only.
