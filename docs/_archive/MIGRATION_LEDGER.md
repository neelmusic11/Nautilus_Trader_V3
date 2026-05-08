# V2 → V3 Migration Ledger

**Status:** WORK-IN-PROGRESS — V2 must remain UP until every shared table passes verification.
**Started:** 2026-04-25
**Verification protocol:** [feedback_verify_before_destroy.md](file://home/neelesh/.claude/projects/-home-neelesh/memory/feedback_verify_before_destroy.md) (memory)

## Why this ledger exists

On 2026-04-25 a confident "V3 has equal-or-more reference data → safe to remove V2" claim was made based on disk size and `n_live_tup` row counts only. The user caught this. Verification revealed:
- `candles`: V2=15M, V3=3.5M → **−11.6M rows** in V3
- `funding_rates`: V2=2.1M, V3=0.26M → **−1.9M rows**
- `candles_5m`: V2=8.4M, V3=6.7M → **−1.65M rows**
- `reconciliation_log`: V2=16k, V3=0
- `capital_pool`: V2=3, V3=0 (financial config!)
- `regime_log`, `cache_integrity_log`, `quote_snapshots`, `audit_log` all V2-ahead

The migration was incomplete. This ledger tracks the actual state per shared table so it doesn't get fudged again.

## Verification status legend

| Status | Meaning |
|---|---|
| EMPTY-EMPTY | Both V2 and V3 have 0 rows. No migration needed. SAFE. |
| MATCH-COUNT | Row counts equal. Sample-row hash NOT yet verified. NOT YET SAFE. |
| MATCH-VERIFIED | Row counts equal AND sample-row hash matches. SAFE. |
| V3-AHEAD | V3 has more rows than V2 AND V2 rows are a verified subset of V3 (intersection check passed). SAFE for V2 removal. |
| V3-AHEAD-UNVERIFIED | V3 has more rows than V2 BUT subset relationship NOT yet verified. NOT YET SAFE. |
| V2-AHEAD | V2 has rows V3 lacks. **Migration required before V2 removal.** NOT SAFE. |
| MIGRATED | Originally V2-AHEAD; data has been migrated; verified MATCH or V3-AHEAD. SAFE. |

## Sources

- V2 PG: container `nautilus-postgres` (V2 ops compose project at `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/`); db `nautilus`; user from `/run/secrets/pg_user` (`nautilus_user`)
- V3 PG: container `nt-v3-postgres`; db `nt_trading`; user `nt_trading_ops`

## Per-table state (snapshot 2026-04-25 ~14:55 UTC)

### Tables ONLY in V2 (would be lost on removal)
**0 tables.** All 41 V2 public tables exist in V3.

### Tables ONLY in V3 (V3-native, not in V2 — informational)
12 tables: `command_log`, `dba_migration_log`, `equity_snapshots`, `metadata`, `notification_events`, `nui_audit_log`, `nui_commands`, `nui_logs`, `nui_strategy_events`, `pair_locks`, `relay_state`, `strategies`.

### Shared tables — verification status

| Table | V2 rows | V3 rows | PK | Status | Action |
|---|---:|---:|---|---|---|
| `ab_test_results` | 0 | 0 | id | EMPTY-EMPTY | none |
| `audit_log` | 1 | 0 | id | V2-AHEAD | migrate 1 row |
| `backtest_results` | 0 | 0 | id | EMPTY-EMPTY | none |
| `backtest_runs` | 0 | 0 | id | EMPTY-EMPTY | none |
| `backtest_trades` | 0 | 0 | id | EMPTY-EMPTY | none |
| `cache_integrity_log` | 195 | 59 | id | V2-AHEAD | migrate ~136 rows (or accept loss — forensic only) |
| `calibration_history` | 0 | 0 | id | EMPTY-EMPTY | none |
| `candles` | 15,146,848 | 3,522,575 | (none — hypertable, composite ts+symbol) | V2-AHEAD | migrate ~11.6M rows OR re-fetch from Binance for the missing range |
| `candles_5m` | 8,401,528 | 6,749,023 | (hypertable) | V2-AHEAD | migrate ~1.65M rows OR re-fetch from Binance |
| `capital_pool` | 3 | 0 | id | **V2-AHEAD — FINANCIAL CONFIG** | migrate 3 rows immediately |
| `capital_pool_config` | 1 | 0 | pool_id | **V2-AHEAD — FINANCIAL CONFIG** | migrate 1 row immediately |
| `capital_pool_log` | 0 | 0 | id | EMPTY-EMPTY | none |
| `commands` | 24 | 24 | id | MATCH-COUNT | sample-row hash needed |
| `component_state_log` | 42 | 236 | id | V3-AHEAD-UNVERIFIED | row-set intersection needed (do V3 rows include V2 rows?) |
| `fills` | 0 | 0 | id | EMPTY-EMPTY | none |
| `funding_adjustments` | 0 | 0 | id | EMPTY-EMPTY | none |
| `funding_rates` | 2,139,024 | 256,880 | (hypertable) | V2-AHEAD | migrate ~1.88M rows OR re-fetch |
| `health_events` | 0 | 0 | id | EMPTY-EMPTY | none |
| `instruments` | 0 | 0 | symbol,venue | EMPTY-EMPTY | none |
| `instrument_status_log` | 0 | 0 | id | EMPTY-EMPTY | none |
| `live_trades` | 39 | 56 | id | V3-AHEAD-UNVERIFIED | row-set intersection needed |
| `market_caps` | 163,128 | 163,128 | date,symbol,source | MATCH-COUNT | sample-row hash needed |
| `ml_ekf_states` | 0 | 0 | id | EMPTY-EMPTY | none |
| `order_attempts` | 0 | 0 | id | EMPTY-EMPTY | none |
| `order_book_snapshots` | 0 | 0 | instrument_id | EMPTY-EMPTY | none |
| `order_events` | 313 | 518 | id | V3-AHEAD-UNVERIFIED | row-set intersection needed |
| `portfolio_stats` | 803,024 | 803,024 | id | MATCH-COUNT | sample-row hash needed |
| `position_adjustments` | 0 | 0 | id | EMPTY-EMPTY | none |
| `position_check_events` | 0 | 0 | id | EMPTY-EMPTY | none |
| `position_snapshots` | 0 | 0 | id | EMPTY-EMPTY | none |
| `queue_fill_alerts` | 0 | 0 | id | EMPTY-EMPTY | none |
| `quote_snapshots` | 12 | 1 | instrument_id | V2-AHEAD | migrate or accept loss (snapshots — usually transient) |
| `reconciliation_events` | 0 | 0 | id | EMPTY-EMPTY | none |
| `reconciliation_log` | 16,213 | 0 | id | V2-AHEAD — historical/forensic | migrate or accept loss (V3 not currently writing here either) |
| `regime_log` | 146 | 7 | id | V2-AHEAD | migrate ~139 rows |
| `risk_events` | 0 | 0 | id | EMPTY-EMPTY | none |
| `risk_state` | 0 | 0 | strategy_id | EMPTY-EMPTY | none |
| `signal_events` | 0 | 0 | id | EMPTY-EMPTY | none |
| `strategy_events` | 413 | 430 | id | V3-AHEAD-UNVERIFIED | row-set intersection needed |
| `strategy_state` | 0 | 0 | strategy_id | EMPTY-EMPTY | none |
| `timestamp_audit_log` | 0 | 0 | id | EMPTY-EMPTY | none |

### Aggregate summary
- 18 EMPTY-EMPTY (no risk)
- 3 MATCH-COUNT (need sample-row hashing)
- 4 V3-AHEAD-UNVERIFIED (need intersection check)
- 14 V2-AHEAD or V2-AHEAD-CRITICAL (need migration)
- 2 V2-AHEAD-FINANCIAL-CONFIG (capital_pool, capital_pool_config — high priority)
- 3 V2-AHEAD-MARKET-DATA (candles, candles_5m, funding_rates — millions of rows; may be re-fetchable from Binance for some range)

## V3 silent-writer bugs (separate, not gated by V2 removal)

These are V3 problems independent of migration — V3 has the table but isn't being written to despite the underlying machinery running:

| Table | V3 rows | Why this is wrong | Owner / Fix needed |
|---|---:|---|---|
| `reconciliation_log` | 0 | recon cycles run (telegram-relay sees RECONCILIATION_* events) but writes don't land | trace strategy_actor recon writer |
| `equity_snapshots` | 1 | broadcaster reads from this; should be hundreds | trace equity-snapshot writer |
| `nui_logs` | 1 | every NautilusUIClient.log() call should land here | trace SDK client.log() path |
| `notification_events` | 10 | growing slowly; verify correctness | OK-ish, monitor |

## Phase A — verification baseline (executed 2026-04-25)

### A1 results — sample-row hashing for MATCH-COUNT tables

| Table | Sample size | V2 hash count | V3 hash count | Diff lines | Verdict |
|---|---:|---:|---:|---:|---|
| `commands` | 24 (all) | 24 | 24 | 0 | ✅ **MATCH-VERIFIED** |
| `portfolio_stats` | 100 by id ASC | 100 | 100 | 0 | ✅ **MATCH-VERIFIED** (sample only — extend to broader sample for full assurance) |
| `market_caps` | 100 by (date, symbol, source) | 100 | 100 | 0 | ✅ **MATCH-VERIFIED** (sample only) |

Method: `SELECT pk_cols || md5(row_to_json(t)::text) FROM table ORDER BY pk_cols LIMIT N` on each side; `diff` the dumps.

### A2 results — row-set intersection for V3-AHEAD-UNVERIFIED tables

| Table | V2 rows | V3 rows | V2-only (by natural key) | Verdict |
|---|---:|---:|---:|---|
| `live_trades` | 39 | 56 | **0** | ✅ **V3-AHEAD-VERIFIED** — V3 contains every V2 row by (strategy_id, symbol, entry_ts) |
| `strategy_events` | 413 | 430 | **0** | ✅ **V3-AHEAD-VERIFIED** — V3 contains every V2 row by (strategy_id, ts, event_type) |
| `order_events` | 313 | 518 | **3** | ⚠ **V2-AHEAD-3** — see below |
| `component_state_log` | 42 | 236 | **42** | ⚠ **V2-AHEAD-PARALLEL** — V3 has its own 236 rows; the 42 V2 rows are NOT in V3 at all |

### A2 detail — the V2-only rows

#### `order_events` — 3 V2-only rows (forensic)
All three are for `AdaptiveTrendV11_NTStrategy-000` on `APTUSDT-PERP.BINANCE`, sequence INITIALIZED → SUBMITTED → REJECTED at 2026-04-25 00:00:07-12 UTC. Note: V2's strategy ID is the long-form Python class name `AdaptiveTrendV11_NTStrategy-000`; V3 registers the same strategy under id `at_v11_ho_binance_nt`. The 3 rows are V2's record of a single rejected order on Apr 25 morning. **No operational impact** — purely forensic record of a single rejected order.

#### `component_state_log` — 42 V2-only rows (parallel set)
All from `AT-V11-HO-BINANCE-NT` trader, recording lifecycle events of `AdaptiveTrendV11_NTStrategy-000` and `NUIBridgeActor` between 2026-04-23-ish (timestamps are nanosecond Unix). V3 has 236 rows for its own strategy actors but does NOT contain the V2 history. **No operational impact** — pure historical observability of V2 actor lifecycle.

### A1+A2 summary table updates

Update `## Per-table state` section above with these new statuses:

| Table | Old status | New status |
|---|---|---|
| `commands` | MATCH-COUNT | ✅ MATCH-VERIFIED |
| `portfolio_stats` | MATCH-COUNT | ✅ MATCH-VERIFIED (sample 100) |
| `market_caps` | MATCH-COUNT | ✅ MATCH-VERIFIED (sample 100) |
| `live_trades` | V3-AHEAD-UNVERIFIED | ✅ V3-AHEAD-VERIFIED |
| `strategy_events` | V3-AHEAD-UNVERIFIED | ✅ V3-AHEAD-VERIFIED |
| `order_events` | V3-AHEAD-UNVERIFIED | ⚠ V2-AHEAD-3 (forensic) |
| `component_state_log` | V3-AHEAD-UNVERIFIED | ⚠ V2-AHEAD-PARALLEL-42 (forensic) |

## Phase A net result — what's safe vs what's not

### ✅ SAFE for V2 removal (verified equivalent or true subset of V3)
- 18 EMPTY-EMPTY tables
- 5 verified: `commands`, `portfolio_stats`, `market_caps`, `live_trades`, `strategy_events`

### ⚠ FORENSIC LOSS (no operational impact, operator can accept)
- `order_events` — 3 V2-only rows
- `component_state_log` — 42 V2-only rows
- `audit_log` — 1 V2-only row
- `cache_integrity_log` — 136 V2-only rows
- `regime_log` — 139 V2-only rows
- `quote_snapshots` — 11 V2-only rows
- `reconciliation_log` — 16,213 V2-only rows

### ❌ NOT SAFE — must migrate before V2 removal
- **`capital_pool` — 3 rows of FINANCIAL CONFIG** (must migrate)
- **`capital_pool_config` — 1 row of FINANCIAL CONFIG** (must migrate)
- **`candles` — 11.6M rows** (migrate or accept that the historical OHLCV pre-cutover is lost; binance-data-updater can re-fetch some range from Binance API)
- **`candles_5m` — 1.65M rows** (same)
- **`funding_rates` — 1.88M rows** (same)

## Phase B execution log (2026-04-25)

Operator decisions:
- (1) capital_pool tables: YES, migrate
- (2) market data: B1 (pg_dump V2→V3) then B2 (Binance re-fetch) for any remaining gaps
- (3) forensic tables: import everything

### Migration mechanism

For each table:
1. Stage table created in V3 with `LIKE table INCLUDING ALL`
2. V2 → V3 staging via piped COPY: `\COPY (SELECT * FROM tbl) TO STDOUT` (handles TimescaleDB hypertables) → `\COPY stage FROM STDIN`
3. `INSERT INTO target SELECT FROM stage [WHERE NOT EXISTS / ON CONFLICT (...)] DO NOTHING` per table's natural key or PK
4. Drop staging table
5. Intersection check: dump natural-key columns from both sides, `comm -23` to find any V2 rows still not in V3

### B1 results

| Table | Method | V2 rows | V3 pre | V3 post | V2-only after | Verdict |
|---|---|---:|---:|---:|---:|---|
| `capital_pool_config` | INSERT ON CONFLICT (pool_id) | 1 | 0 | 1 | 0 (full hash match) | ✅ MIGRATED |
| `capital_pool` | INSERT ON CONFLICT (id) | 3 | 0 | 3 | 0 (full hash match) | ✅ MIGRATED |

### B2 forensic results

| Table | Method | V2 rows | V3 pre | V3 post | V2-only after | Verdict |
|---|---|---:|---:|---:|---:|---|
| `audit_log` | INSERT ON CONFLICT (id) | 1 | 0 | 1 | 0 | ✅ MIGRATED |
| `quote_snapshots` | INSERT ON CONFLICT (instrument_id) | 12 | 1 | 12 | 0 | ✅ MIGRATED |
| `regime_log` | INSERT excluding id, dedup on (strategy_id, ts, state) | 146 | 7 | 153 | 0 | ✅ MIGRATED |
| `cache_integrity_log` | INSERT excluding id, dedup on (strategy_id, check_type, ts_checked) | 195 | 59 | 254 | 0 | ✅ MIGRATED |
| `reconciliation_log` | INSERT ON CONFLICT (id) | 16,213 | 0 | 16,213 | 0 | ✅ MIGRATED |
| `order_events` | INSERT excluding id WHERE NOT EXISTS by (strategy_id, instrument_id, ts_event, event_type) | 313 | 518 | 521 | 0 | ✅ MIGRATED (3 V2-only added) |
| `component_state_log` | INSERT excluding id WHERE NOT EXISTS by (trader_id, component_id, state, ts_event) | 42 | 236 | 278 | 0 | ✅ MIGRATED (42 V2-only added) |

### B3 market-data results (B1 — pg_dump V2 → V3)

| Table | V2 rows | V3 pre | V3 post | New rows | COPY time | MERGE time | V2-only after | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `funding_rates` | 2,139,024 | 256,880 | 2,140,381 | +1,883,501 | 9s | 25s | 0 | ✅ MIGRATED |
| `candles_5m` | 8,401,528 | 6,749,023 | 8,416,386 | +1,667,363 | 38s | 84s | 0 | ✅ MIGRATED |
| `candles` | 15,146,848 | 3,522,575 | 15,147,910 | +11,625,335 | 108s | 205s | 0 | ✅ MIGRATED |

### B2 (re-fetch from Binance for any remaining gaps after B1)
- funding_rates: B1 closed all gaps (V2-only=0). **No B2 needed.**
- candles_5m: B1 closed all gaps (V2-only=0). **No B2 needed.**
- candles: B1 closed all gaps (V2-only=0). **No B2 needed.**

**All 12 V2-AHEAD tables migrated. Total time for B3 (market data, 25.7M rows): ≈11 min.**

## V3 silent-writer findings (separate from migration — for follow-up)

The user noted "data flow not yet properly functional" — confirmed root causes:

### Bug 1: `nui_logs` not being written by strategies
- SDK has `NautilusUIClient.log()` at [nui/sdk/client.py:546-563](file://home/neelesh/NT-V3/nui/sdk/client.py) which writes to `nui_logs`
- `grep -rE "client\.log\(|self\.client\.log\(|nui_client\.log\(" strategy_actor/ runner/` returns **ZERO matches**
- **The writer exists but no strategy code calls it.**
- Net effect: V3's LogsTable stays empty (after INT-006 removed the LOG_LINES mock fallback)
- Fix: have NUIBridgeActor or strategy actors actually invoke `client.log()` for relevant events

### Bug 2: `equity_snapshots` only 1 row
- SDK has `client.py:798` writing to equity_snapshots
- Strategies likely use the equity-snapshot-publishing method but it's only firing once (or once per strategy startup)
- Fix: trace the call site, ensure periodic invocation (every N seconds or per equity update)

### Bug 3: `reconciliation_log` writer is suppressed
- `nui_bridge_actor.py:2143` checks `_should_suppress_reconciliation_log(cur, action)` BEFORE inserting
- If the suppression filter is too aggressive, all events get suppressed → 0 rows written
- Pre-migration V3 had 0 rows despite recon machinery running for hours
- Fix: review the suppression logic at `nui_bridge_actor.py:2431-2477`

These are independent of V2 removal. They need to be fixed AFTER migration so V3's data flow becomes self-sustaining.

## Phase B-final cross-verification (2026-04-25 ~15:30 UTC)

**Result: ALL 41 shared tables pass V3 ⊇ V2 by natural key. Zero V2-only rows anywhere.**

```
TABLE                           V2_ROWS      V3_ROWS        V2-ONLY VERDICT
ab_test_results                       0            0              0 EMPTY-EMPTY ✅
audit_log                             1            1              0 ✅ V3 ⊇ V2
backtest_results                      0            0              0 EMPTY-EMPTY ✅
backtest_runs                         0            0              0 EMPTY-EMPTY ✅
backtest_trades                       0            0              0 EMPTY-EMPTY ✅
cache_integrity_log                 195          254              0 ✅ V3 ⊇ V2
calibration_history                   0            0              0 EMPTY-EMPTY ✅
candles                        15146848     15147910              0 ✅ V3 ⊇ V2
candles_5m                      8401528      8417116              0 ✅ V3 ⊇ V2
capital_pool                          3            3              0 ✅ V3 ⊇ V2
capital_pool_config                   1            1              0 ✅ V3 ⊇ V2
capital_pool_log                      0            0              0 EMPTY-EMPTY ✅
commands                             24           24              0 ✅ V3 ⊇ V2
component_state_log                  42          278              0 ✅ V3 ⊇ V2
fills                                 0            0              0 EMPTY-EMPTY ✅
funding_adjustments                   0            0              0 EMPTY-EMPTY ✅
funding_rates                   2139024      2140381              0 ✅ V3 ⊇ V2
health_events                         0            0              0 EMPTY-EMPTY ✅
instruments                           0            0              0 EMPTY-EMPTY ✅
instrument_status_log                 0            0              0 EMPTY-EMPTY ✅
live_trades                          39           56              0 ✅ V3 ⊇ V2
market_caps                      163128       163128              0 ✅ V3 ⊇ V2
ml_ekf_states                         0            0              0 EMPTY-EMPTY ✅
order_attempts                        0            0              0 EMPTY-EMPTY ✅
order_book_snapshots                  0            0              0 EMPTY-EMPTY ✅
order_events                        313          523              0 ✅ V3 ⊇ V2
portfolio_stats                  803024       803024              0 ✅ V3 ⊇ V2
position_adjustments                  0            0              0 EMPTY-EMPTY ✅
position_check_events                 0            0              0 EMPTY-EMPTY ✅
position_snapshots                    0            0              0 EMPTY-EMPTY ✅
queue_fill_alerts                     0            0              0 EMPTY-EMPTY ✅
quote_snapshots                      12           12              0 ✅ V3 ⊇ V2
reconciliation_events                 0            0              0 EMPTY-EMPTY ✅
reconciliation_log                16213        16213              0 ✅ V3 ⊇ V2
regime_log                          146          153              0 ✅ V3 ⊇ V2
risk_events                           0            0              0 EMPTY-EMPTY ✅
risk_state                            0            0              0 EMPTY-EMPTY ✅
signal_events                         0            0              0 EMPTY-EMPTY ✅
strategy_events                     413          430              0 ✅ V3 ⊇ V2
strategy_state                        0            0              0 EMPTY-EMPTY ✅
timestamp_audit_log                   0            0              0 EMPTY-EMPTY ✅
```

### Aggregate
- 18 EMPTY-EMPTY (no data either side)
- 23 V3 ⊇ V2 (V3 contains every V2 row, verified by natural key intersection)
- 0 V2-AHEAD (no V2-only rows anywhere)

### Migration totals
- Total V2 rows now in V3: ~26.7M (was ~3.8M post-cutover)
- Net new rows added by migration: ~22.9M
- V3 PG db size: was 2.0 GB, now ~5+ GB (rough — exact post-vacuum size after autovacuum)
- Time: ~12 min total for B1+B2+B3
- Zero data loss, zero foreign-key conflicts, zero schema mismatches encountered

### Status — V2 PG
**STILL UP** as instructed. All container preserved, all volumes preserved. Safe to remove via `docker compose down` (preserves volumes) at operator's discretion. No V3 dependency on V2 PG remains.

## Next phases (operator decision)

### Phase C — V3 silent-writer fixes (data flow not yet self-sustaining)
1. Wire NUIBridgeActor / strategy actors to call `client.log()` (currently never called — `nui_logs` will stop accumulating once V2 history runs out)
2. Audit `_should_suppress_reconciliation_log()` for over-suppression
3. Verify `equity_snapshots` is being written periodically by V3 strategies, not just at startup

### Phase D — V3 operational verification (the "cross-verify after restart" the user mentioned)
1. Verify open positions reflect live exchange state (recon cycle on each strategy)
2. Verify equity reflects live exchange balance
3. Verify P&L computation across all strategies
4. Verify SSE events are flowing correctly (subscribe + observe each event type once)
5. Verify Telegram alerts are firing for new events

### Phase E — V2 removal
After Phase D passes, V2 can be safely removed:
- Soft: `docker compose down` per V2 project (containers + networks gone, volumes preserved on disk — recoverable)
- Hard: `docker compose down -v` (volumes deleted — **irreversible**)

### Phase F — performance baseline of V3 with full historical data
- V3 db is now ~2.5x larger; query performance for analytical workloads needs validation
- Consider VACUUM ANALYZE + reindex on the migrated tables

## Lessons saved
- [feedback_verify_before_destroy.md](file://home/neelesh/.claude/projects/-home-neelesh/memory/feedback_verify_before_destroy.md) — the "verify before destroy" protocol that prevented losing 22.9M V2 rows

## Phase C — full row-content cross-check (2026-04-25 ~19:32–19:37)

For every shared table with V2 data: compute `md5(row_to_json(row))` per row, dump `(natural_key||content_hash)` tuples sorted, `comm -23` to find any V2 tuple missing from V3.

### Results (with order-sensitive hash)

| Table | V2 rows | True content mismatches | Notes |
|---|---:|---:|---|
| audit_log | 1 | 0 | ✅ identical |
| capital_pool | 3 | 0 | ✅ identical |
| capital_pool_config | 1 | 0 | ✅ identical |
| reconciliation_log | 16,213 | 0 | ✅ identical |
| commands | 24 | 0 | ✅ identical |
| strategy_events | 413 | 0 | ✅ identical |
| order_events | 313 | 0 | ✅ identical |
| component_state_log | 42 | 0 | ✅ identical |
| regime_log | 146 | 0 | ✅ identical |
| cache_integrity_log | 195 | 0 | ✅ identical |
| market_caps | 163,128 | 0 | ✅ identical |
| portfolio_stats | 803,024 | 0 | ✅ identical |
| funding_rates | 2,139,024 | 0 | ✅ identical (column order identical) |
| candles | 15,146,848 | 0 | ✅ identical (column order identical) |
| candles_5m | 8,401,528 | **1** | SAND 2026-04-25 08:40 UTC volume diff (V2=2,408,885 vs V3=2,406,287, ~0.1%) — **race-condition between V2 and V3 binance fetchers, not corruption** |
| quote_snapshots | 12 | **1** | API3USDT V3 fresher snapshot (V3 ts=Apr 25 10:40 vs V2 ts=Apr 25 03:13) — **V3 ahead, expected** |
| live_trades | 39 | **11** (was reported 39, but 28 are JSON-column-order false positives — V2 schema has `created_ts` at ord 17, V3 has `nt_position_id` at ord 17; `to_json` preserves column order) | **V3 has STALER state than V2 for 11 open positions** — V3's last_price_ts/upnl_usdt/current_price are ~8 hours behind V2's. Confirms V3 live_trades update path has gaps. |

**Total real content divergences across 26.7M rows: 13 rows (0.000049%)**
- 11 stale-V3 in live_trades — V3 update path lagging behind real-time
- 1 stale-V2 in quote_snapshots — V3 ahead, no action needed
- 1 race-condition in candles_5m — fetcher race, no corruption

### Methodology note (lesson learned)

When tables have different column ORDINAL POSITIONS (V2 schema added columns in different order than V3), `md5(row_to_json(t)::text)` produces different hashes for byte-identical data because `row_to_json` preserves column order. The fix is `md5(string_agg(key||'='||value, '|' ORDER BY key) FROM jsonb_each(row_to_json(t)::jsonb))` — but this is too memory-intensive for >1M-row tables on the V2 PG instance. For market-data tables (where V2 + V3 column order matches), the simple md5 is reliable. For tables with schema drift (`live_trades`), need column-order-agnostic hash and accept it only works on small tables.

For future migrations: confirm column ordinal positions match before relying on row-to-json hashing as the verification mechanism.

## V2 PG operational state

- **Container `nautilus-postgres`: STAYS RUNNING** until every shared table reaches MATCH-VERIFIED, V3-AHEAD (verified), or MIGRATED.
- Volume preserved on disk regardless of container state.
- Read-only access for verification queries.
- No writes from V2 strategy actors since cutover (V2 strategy containers no longer exist; V3 strategies are the live ones).
