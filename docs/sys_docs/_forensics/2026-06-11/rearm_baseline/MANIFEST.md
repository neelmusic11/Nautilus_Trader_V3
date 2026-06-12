# Re-Arm Baseline — pre-destructive-wipe state snapshot (2026-06-11)

> Captured under LD-RD-1 FULL BLACKOUT, fleet down (all 9 strategies `Exited 0`),
> platform services up. This is the **"before" baseline** for the §A3 Re-Arm
> milestone: Re-Arm performs a **destructive PG volume wipe + fresh `initdb`
> replay + demo-account reset + sequential restarts**. Everything below is
> what Re-Arm destroys/rebuilds, so it is the comparison anchor for the
> post-Re-Arm "after" snapshot. Capture is **read-only** (rule 9).

## How this was captured
All via `docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading` (peer
auth, read-only `SELECT`s). Files in this directory:
- `01_schema_migrations_ledger.txt` — full live ledger (the trust anchor)
- `02_init_vs_ledger.txt` — disk init files vs live ledger drift
- `03_db_size_and_counts.txt` — DB size + per-table row counts
- `04_data_coverage.txt` — candles/candles_5m coverage (re-backfill target)
- `05_portfolio_stats_dupe_ratio.txt` — F-001 disk-bomb before/after metric
- `06_positions_live_trades.txt` — open positions + trades (account-reset scope)

## Headline metrics (the post-Re-Arm comparison points)

| Metric | Pre-Re-Arm baseline | Expected post-Re-Arm | Proves |
|---|---|---|---|
| **DB size** | **6,690 MB** | much smaller pre-backfill, bounded after | F-006 retention + F-001 upsert |
| **schema_migrations rows** | **37** (drifted) | exactly the disk init-file count, clean | RC-002 ledger trust |
| **portfolio_stats rows** | **7,813,988** | **≈ 8,200** (the distinct-key count) | F-001 upsert-to-latest kills the ~39d disk-bomb |
| portfolio_stats distinct keys | 8,200 | 8,200 (one row each) | upsert collapses dupes |
| candles | 3,751,394 (BINANCE 1h/5m/6h/1d, 2025-12-01→2026-06-11) | re-backfilled to ≥ same coverage | backfill completeness |
| candles_5m | 12,200,916 (461 symbols, 2025-12-01→2026-06-11) | re-backfilled | backfill completeness |
| live_trades | 85 (80 reconciled_closed, 5 open) | 0 after wipe, fresh after restart | account reset |
| open positions (live_trades) | 5 — ns4dca_ctl ×4, s4_ralli_v1 ×1 | reset on venue (demo acct reset) | §A3 account reset |
| position rows | 87 | 0 after wipe | account reset |

## Ledger drift this baseline documents (why Re-Arm MUST wipe, not re-apply)

Live ledger (37 rows, initialized 2026-05-26) ends at:
- `36_live_trades_unique_open` ← **stale pre-`b0c414d` name**
- `37_aud009_backfill_strategy_config_metadata` ← **stale pre-`b0c414d` name**

Disk init dir (41 files) instead carries `36_nui_commands_status_check.sql` +
`38..42` and the renamed migrations. `ON CONFLICT DO NOTHING` keys on
`filename`, so a `scripts/init-db.sh` **re-apply** over the existing volume
would re-run the renamed migrations under their new names and orphan the old
rows — a duplicated/untrustworthy ledger the disk-only drift gate can never
catch. Therefore §A3 Re-Arm = **destructive volume wipe + fresh `initdb`** on
an EMPTY DB (RC-002 adversarial finding, 2026-06-11).

## Runtime-test evidence captured alongside this baseline

The nautilus/msgspec/pydantic-gated tests that were deferred to Re-Arm *only*
because the offline `myenv` lacked nautilus were executed inside the strategy
image (`nt-v3-nautilus-runner:latest`, nautilus 1.224.0 + msgspec 0.21.1) — a
**non-destructive** proof that does not require the wipe:
- migration parity suite (`tests/migration/`): **28 passed** — proves
  `ParityRunner` → `BacktestEngine` → `assert_ld22_equality` → artifact emitter
  (the B-004 runtime half) works end-to-end against the synthetic catalog.
- ntv3 CLI + B-002 + B-003 + settings (`tests/test_ntv3_cli_*`,
  `test_b002_*`, `test_b003_*`, `test_sdk_settings`): **91 passed** — proves
  the CLI gen-template/validate/deploy paths + Settings load-bearing (B-002)
  under real msgspec/pydantic.
See `runtime_test_evidence.txt` for the exact commands + results.

## What is NOT in this baseline (and why)

**Per-strategy golden-parity traces** are NOT captured here. The parity harness
reads `gate_trace`/`entry_trace`/`exit_trace` lists that only the per-strategy
migration instruments (the demo strategy has them; the live fleet strategies do
not yet). Producing a real per-strategy golden baseline is **M5 work** and is
gated on (i) the per-strategy trace instrumentation and (ii) the operator
LD-RD-2 preserve-vs-fix decision. It cannot be fabricated from the current
un-instrumented fleet code.
