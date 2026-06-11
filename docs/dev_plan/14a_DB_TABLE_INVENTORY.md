# Plan 14 · S1 — Per-table inventory + verdicts (evidence, 2026-06-11)

> Read-only inventory of all 87 live tables. Owner = whether the table is created
> by our `postgres/init/` (ntv3) or by the NautilusTrader engine at runtime
> (nautilus). Verdict is a PROPOSAL — no table is dropped/merged without operator
> sign-off + a same-PR rollback + a final "0 refs / 0 rows / not in any view or
> trigger" re-proof at execution time (rule 4 + rule 9).

Verdict legend: **KEEP** · **DROP** (dead) · **MERGE→events** (event/log sprawl) ·
**CONSOLIDATE** (fold into a sibling) · **NAMESPACE** (move to `nautilus.*`).

## A. NautilusTrader engine-owned (30) — we don't define these; NAMESPACE them

Move all to a dedicated `nautilus.*` schema (engine `PostgresCacheDatabase` config)
so ownership is structural and the name collisions with our tables vanish.

- **With data (10):** `order_event`(14003), `account_event`(12910), `instrument`(4393), `currency`(1059), `trade`(756), `order`(201), `position`(87), `trader`(7), `strategy`(5), `account`(2).
- **DeFi/DEX, all 0 rows (14):** `block`, `block_default`, `chain`, `dex`, `pool`, `pool_collect_event`, `pool_flash_event`, `pool_liquidity_event`, `pool_position`, `pool_snapshot`, `pool_swap_event`, `pool_tick`, `token`, `token_default`. → if the engine can be told to skip its DeFi schema, these never get created.
- **Dormant cache, 0 rows (6):** `bar`, `quote`, `signal`, `custom`, `client`, `general`.

## B. NT-V3-owned with data (29) — mostly KEEP

| Table | Rows | Verdict |
|---|---|---|
| `candles`, `candles_5m`, `funding_rates`, `market_caps` | 3.77M / 12.2M / 533k / 182k | KEEP (market data; F-005 indexed) |
| `portfolio_stats` | 7.81M | KEEP but **F-001 upsert** kills the 1.6 GB bomb |
| `equity_snapshots` | 175k | KEEP (F-006 retention 90d) |
| `nui_logs` | 10720 | KEEP separate (high-volume raw app log) — evaluate retention |
| `nui_audit_log` | 1164 | **KEEP SEPARATE — never merge** (immutable, hash-chained, REVOKE ALL) |
| `live_trades` | 85 | KEEP (our trade ledger; investigate view-over-engine later) |
| `order_events` | 3034 | KEEP (ours, ≠ nautilus `order_event`) — rename to disambiguate |
| `strategies`, `metadata`, `quote_snapshots`, `capital_pool`, `relay_state` | 10 / 321 / 77 / 3 / 1 | KEEP |
| `nui_commands` | 133 | KEEP (active command queue) |
| `schema_migrations`, `alembic_version`, `dba_migration_log`, `initial_backfill_log` | 38* / 1 / 9 / 1 | KEEP (ledgers) |
| `strategy_events`, `nui_strategy_events`, `notification_events`, `component_state_log`, `cache_integrity_log`, `regime_log`, `command_log` | 492 / 272 / 2606 / 468 / 645 / 18 / 140 | **MERGE→events** |
| `cold_archive_log` | 169 | KEEP (archive bookkeeping) or MERGE→events |
| `capital_pool_config` | 1 | **CONSOLIDATE** into `capital_pool` |

\* `schema_migrations` becomes 38 after the S0 truthful fix.

## C. NT-V3-owned, empty (28) — DROP dead / MERGE events / KEEP runtime

**DROP — confirmed dead (0 rows AND 0 real py-refs):**
`backtest_runs`, `backtest_results`, `backtest_trades`, `calibration_history`,
`capital_pool_log`, `ml_ekf_states`, `position_adjustments`, `risk_events` (8).
> ✅ **DONE 2026-06-11.** All 8 dropped LIVE in S2 (alembic `002`) AND removed from
> the init build in S4 (`a998b58`) — S2 alone left them `CREATE`'d in init, which
> would resurrect them on a fresh Re-Arm initdb. `capital_pool` + `capital_pool_config`
> (below, originally CONSOLIDATE) were also found dead and dropped in S4 → **10 total
> purged from init**; fresh build verified 48 our-tables. `ml_ekf_states` was defined
> 3× and `calibration_history` 2× (redundant col-conflicting defs) — all removed.

**DROP candidates — pending one more ref/view check:**
`commands` (vestigial vs `nui_commands`), `audit_log` + `timestamp_audit_log`
(vestigial vs `nui_audit_log`), `ab_test_results`, `order_book_snapshots`.

**MERGE→events** (empty event tables, fold into the unified `events`):
`signal_events`, `reconciliation_events`, `position_check_events`,
`health_events`, `instrument_status_log`.

**KEEP — empty only because the fleet is down (have code refs; populate at runtime):**
`reconciliation_log`, `order_attempts`, `position_snapshots`, `funding_adjustments`,
`fills`, `pair_locks`, `risk_state`, `strategy_state`, `instruments`
(ours, ≠ nautilus `instrument` — rename to disambiguate), `queue_fill_alerts`.

## D. Net effect (proposed)

| | now | after |
|---|---|---|
| total tables (in `public`) | 87 | ~32 in `public` + nautilus's own schema |
| NT-V3 in `public` | 57 | ~32 (drop ~13, merge ~20→1 `events`, consolidate ~2) |
| nautilus in `public` | 30 | 0 (moved to `nautilus.*`; DeFi possibly skipped) |
| empty tables | ~50 | ~10 (runtime-populated only) |

**Result: simple** (≈15 event tables → 1; ~13 dead gone), **precise** (one owner per
schema; collisions resolved), **robust** (clean ledger, immutable audit untouched,
retention everywhere), **fast** (disk-bomb gone, hot paths indexed, lighter catalog).

## E. Open items before execution (S2+)
1. Final ref/view/trigger re-proof per DROP table at PR time.
2. Confirm the nautilus `PostgresCacheDatabase` schema-target + DeFi-skip config knobs.
3. `events` schema design + write-site rewrite map + backfill + read cut-over + parity tests.
4. Operator sign-off on the DROP list and the MERGE set.
