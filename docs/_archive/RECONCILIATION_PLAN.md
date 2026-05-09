> **⚠️ ARCHIVED — frozen historical record. Do not act on this document.**
> Current canonical sources: [`docs/sys_docs/ARCHITECTURE.md`](../ARCHITECTURE.md) +
> [`CHANGELOG.md`](../../CHANGELOG.md). See
> [`docs/_archive/README.md`](README.md) for the archive index.

# Reconciliation Refactor — Implementation Plan

_Architecture: see [RECONCILIATION_ARCHITECTURE.md](RECONCILIATION_ARCHITECTURE.md)_
_Started: 2026-04-30_
_Workstream: WS-2 (parallel to WS-1 Storage Tiering, succeeded by WS-3 — see [BUILD_PROCESS.md](BUILD_PROCESS.md))_
_Branch: dedicated branch off `master` (NOT `Test` — `Test` is reserved for WS-1)_

> **Status (2026-05-01): WS-2 SHIPPED, INTERIM plan.** This plan implements WS-2
> to stop the 2026-04-30 re-latch + stablecoin-adoption bug. All 6 stages
> committed and deployed; CHANGELOG `[3.1.8]`. The architecture it landed
> (Cache→PG projection via `_project_cache_to_pg`) is INTERIM — succeeded by
> WS-3 (NT-core canonical PG persistence) which removes the projection layer
> entirely. Stage 3b's `_project_cache_to_pg` becomes the parallel-write
> verifier in WS-3 Phase 2 and is deleted in WS-3 Phase 5.
>
> **2026-05-01 follow-up:** A separate cross-strategy cache pollution issue was
> discovered on the same day (the AT_V11 → S1_VD DOGE-PERP leak) and is being
> addressed under a separate plan: see
> [LOG_TRUTH_MIGRATION_PLAN.md](LOG_TRUTH_MIGRATION_PLAN.md) and CHANGELOG
> `[3.1.10]`. That work supersedes a same-day patch attempt (NT-core patch 02 in
> commit `5d252e0`) which introduced a regression on at-v11-ho and is pending
> revert. The log-truth principle described in
> [RECONCILIATION_ARCHITECTURE.md §13](RECONCILIATION_ARCHITECTURE.md) is the
> permanent answer to that issue — orthogonal to and compatible with the WS-2
> design here, and continues to hold under WS-3.
>
> See [RECONCILIATION_ARCHITECTURE.md §12](RECONCILIATION_ARCHITECTURE.md) for the
> WS-3 end-state, [§13](RECONCILIATION_ARCHITECTURE.md) for log-truth, and
> [BUILD_PROCESS.md](BUILD_PROCESS.md) for full sequencing.

Each stage is one focused commit. Mark items as done by replacing `[ ]` with `[x]`.
Per project rule "verify before destroy": every destructive step must follow a verification step.
Per "Always choose the long-term robust fix": no quick patches; the goal is the NT-core-native target state.

**Hard sync points**:

- ~~WS-2 Stage 5 (drop dead PG tables) must land **before** WS-1 Stage 2 (hot-tier retention)~~ — **gate REMOVED 2026-05-01.** WS-2 Stage 5 was re-scoped: post-soak verification revealed all four candidate tables (`nautilus_position_state`, `position_history`, `executions`, `nt_orders`) are still live, so the drops were deferred to WS-3 Phase 6. WS-1 Stage 2 retention is now defined directly against the live table set (including the still-live tables that were originally on the drop list); see [BUILD_PROCESS.md](BUILD_PROCESS.md) Stage 5 row.
- WS-2 Stage 6 (final commits) must land **before** WS-3 Phase 1 (enable `CachePostgresDatabase`) — WS-3 builds on Cache-as-truth model from WS-2.

---

## Stage 0 — Diagnose and fix demo Binance HTTP 400

The reconciler has been blind since 2026-04-30 12:13 UTC because `BinanceExecutionClient` (or the SDK telemetry helper `venue_binance.py`) is hitting HTTP 400 on demo. Until this is fixed, NT Cache is stale, and any reconciliation decisions based on it are wrong. This stage unblinds the system before any code change to the reconciler.

- [ ] Reproduce the 400 with a direct probe from inside `nt-v3-ns4dca-ctl`:
  - [ ] `python3 -c "...signed GET /api/v3/account on demo-api.binance.com..."`
  - [ ] Confirm response body: expect `{"code":-1022,"msg":"Signature for this request is not valid."}` or similar
- [ ] Identify the failing call site:
  - [ ] `/app/sdk/venue_binance.py` `fetch_account_summary()` — UI telemetry path
  - [ ] OR `BinanceSpotExecutionClient` / `BinanceFuturesExecutionClient` adapter inside NT
  - [ ] Use `docker logs --since 30m nt-v3-ns4dca-ctl 2>&1 | grep -i "400\|signature\|account"` to confirm which path
- [ ] Diagnose root cause (one of):
  - [ ] Wrong base URL (e.g. `demo-api.binance.com` vs the actual demo endpoint Binance currently serves)
  - [ ] Wrong signing scheme for demo (HMAC payload differs vs live)
  - [ ] API key revoked / rotated / mismatched between secret file and Binance demo dashboard
  - [ ] Rate limit / IP block since the 12:00 UTC reboot
- [ ] Apply minimal fix at the venue-client layer (NT-core-native preferred; SDK fallback only if NT adapter is correct and `venue_binance.py` is the offender)
- [ ] Restart only `nt-v3-ns4dca-ctl` to test
- [ ] Verify: tail logs for >5 min, confirm no `account summary fetch failed` or `400 Bad Request` warnings
- [ ] Verify NT Cache is refreshing: trigger reconciliation manually and watch for `RECONCILIATION_STATUS` NOTIFY events
- [ ] Apply same fix to other 3 strategy containers if shared code path
- [ ] Commit: `fix(venue): unblock demo Binance account summary fetch (HTTP 400 root cause)`

**Acceptance**: zero `account summary fetch failed` warnings in any strategy container for ≥10 minutes; `_native_position_reports_ts_ns` advances on every 60 s reconciliation timer; `VENUE_POSITIONS_SNAPSHOT` PG NOTIFY publishes `available=true` per cycle.

---

## Stage 1 — Capture fresh venue truth and classify wrongly-adopted rows

With the reconciler unblinded, capture the actual demo Binance state and reconcile it against the wrongly-adopted rows in PG `live_trades`. This is read-only — no destructive action.

- [ ] Wait ≥5 reconciliation cycles after Stage 0 fix to ensure NT Cache is fully populated
- [ ] Snapshot live venue truth via psql listener on `VENUE_POSITIONS_SNAPSHOT`:
  - [ ] Capture one full snapshot per strategy (4 strategies)
  - [ ] Persist to `/tmp/venue_truth_snapshot_<ts>.json`
- [ ] Cross-reference snapshot with current PG state:
  - [ ] For every (strategy_id, symbol, direction) in PG `live_trades` where `status='open'`:
    - [ ] Is it present in venue snapshot? Y/N
    - [ ] If Y: does qty match within tolerance? Y/N
    - [ ] If N: does NT Cache have the position via `cache.positions_open(strategy_id)`? (Need to query inside the container.)
- [ ] Build classification table per strategy with columns: `id, strategy, symbol, pg_qty, venue_qty, cache_has_it, order_events_buy_evidence, order_events_sell_evidence, verdict`
- [ ] Verdict categories:
  - [ ] `KEEP` — Cache has it AND venue has it AND qty matches
  - [ ] `STALE_CLOSE` — Cache says flat AND venue says flat → PG row should be closed
  - [ ] `STALE_QTY` — Cache has it but qty differs from PG → PG row needs UPDATE
  - [ ] `STABLECOIN` — symbol is USDC / USDT / USDTUSD / BUSD / FDUSD / DAI / TUSD → drop (not a position)
  - [ ] `RELATCH_ARTIFACT` — Cache says flat AND venue says flat AND multiple `reconciled_closed` history rows for same symbol → re-latch loop, drop
  - [ ] `EXTERNAL_HOLDING` — venue has it AND Cache does not own it AND no NT-side BUY evidence in `order_events` → manual buy, do not adopt
- [ ] Save the classification table to `/tmp/recon_classification_<ts>.csv` for the audit trail
- [ ] Present table to operator for review (no auto-action)
- [ ] Commit: `docs(recon): classification audit of wrongly-adopted live_trades rows`

**Acceptance**: classification table covers every open `live_trades` row across all 4 strategies; each row has a verdict and supporting evidence column; operator has reviewed and signed off on the deletion list.

---

## Stage 2 — Hard-delete wrongly-adopted rows

Destructive. Gated on Stage 3 fix being staged (so re-adoption can't happen) AND operator sign-off on the Stage 1 classification.

- [ ] **Verification gate**: Stage 3 code change must be present in the source repo (not yet deployed) so that the next container rebuild prevents re-adoption
- [ ] **Verification gate**: Stage 1 classification table approved by operator
- [ ] Stop all 4 strategy containers (prevents the running buggy reconciler from re-adopting during the deletion):
  - [ ] `docker stop nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho`
- [ ] Take a snapshot of current `live_trades` for audit:
  - [ ] `pg_dump -t live_trades > /tmp/live_trades_pre_cleanup_<ts>.sql`
- [ ] Hard-delete by id list (no soft-mark; per operator decision):
  - [ ] `DELETE FROM live_trades WHERE id IN (...);`
  - [ ] `COMMIT;`
- [ ] Verify deletion count matches classification table
- [ ] Verify zero open rows remain for the dropped symbols
- [ ] Do NOT restart containers yet — Stage 3 code must be deployed first
- [ ] Commit: `chore(recon): hard-delete wrongly-adopted live_trades rows (audit trail in pre_cleanup dump)`

**Acceptance**: Stage 1 verdict-list ids are gone from `live_trades`; pre-cleanup dump preserved; containers still stopped (start happens in Stage 4 after Stage 3 deploy).

---

## Stage 3 — Replace custom reconciler with NT Cache projection + stablecoin guard

The core NT-core-native refactor. Replaces `position_reconciler.py` OR-chain auto-adopt with NT Cache delegation. Adds stablecoin guard at the bridge boundary.

### 3a. Stablecoin guard

- [ ] Edit `strategies/shared/nui_bridge_actor.py` `_capture_native_position_report()`:
  - [ ] Drop reports where `instrument_id.symbol.value` ∈ `{USDC, USDT, USDTUSD, BUSD, FDUSD, DAI, TUSD}`
  - [ ] Match by prefix (e.g. `USDCUSDT` should also be filtered)
- [ ] Add unit test in `tests/test_shared_reconciliation_regressions.py` for the guard

### 3b. NT Cache projection (replaces custom reconciler)

- [ ] Edit `strategies/shared/nui_bridge_actor.py` `_run_reconciliation_cycle()`:
  - [ ] Trigger NT-native `GenerateExecutionMassStatus` (already happening — keep)
  - [ ] After NT settles (≥1 s grace OR explicit confirmation from `_native_position_reports_ts_ns` advance):
    - [ ] `cache_open = list(self.cache.positions_open(strategy_id=self.id))`
    - [ ] `pg_open = SELECT * FROM live_trades WHERE strategy_id=? AND status='open'`
    - [ ] For each `cache_position` not in `pg_open` → `INSERT live_trades` (Cache says we own it; this is the legitimate "missed insert" path)
    - [ ] For each `pg_open` row not represented in `cache_open` → `UPDATE live_trades SET status='closed', recon_status='cache_says_closed'`
    - [ ] For each (symbol, direction) in both → confirm qty match within tolerance, `UPDATE` if drift
- [ ] Delete the entire `MISSED_INSERTED` / `managed_keyset` / OR-chain auto-adopt logic from `strategies/shared/position_reconciler.py`
- [ ] Keep `position_reconciler.py` as a pure-helper module if any callers remain; otherwise remove the import and delete the file
- [ ] Bridge event handlers (`on_position_opened` / `on_position_changed` / `on_position_closed`) remain unchanged — they already do the right thing (write-through projection from Cache events)

### 3c. Deprecate `venue_binance.py:fetch_account_summary` — DEFERRED to WS-3 Phase 4

**Status: deferred (2026-05-01).** Originally scoped to project account state from NT Cache via `events.account.state` into an extended `equity_snapshots` schema. With WS-3 confirmed, account state will land in `nautilus_accounts` (NT-core owned, single writer) — see [BUILD_PROCESS.md](BUILD_PROCESS.md) WS-3 Phase 1. Adding account columns to `equity_snapshots` now is rework: they would be retired in WS-3 Phase 4–5 when manager queries pivot to `nautilus_accounts`.

What stays in WS-2:

- [x] Stage 0 json.dumps fix already silences the production HTTP 400 warning (commit `167ae70` / `cec9329`)
- [x] `fetch_account_summary` keeps working (with the fix) until WS-3 Phase 4 retires it
- [x] Bridge's existing `_on_account_event` handler keeps emitting `ACCOUNT_STATE` PG NOTIFY for live SSE (already works, no change)

What lands in WS-3:

- WS-3 Phase 1: enable `CachePostgresDatabase` → `nautilus_accounts` table populated by NT-core
- WS-3 Phase 4: manager pivots account-summary endpoint from `fetch_account_summary` → `SELECT … FROM nautilus_accounts`
- WS-3 Phase 5: delete `fetch_account_summary` from `venue_binance.py`

This deferral is consistent with "no overcomplications, precise straight work" — we don't add a column we'll soon delete.

### 3d. Bridge startup sweep

- [ ] Add `Bridge.on_start()` one-shot sweep:
  - [ ] After NT TradingNode boot completes, before normal timer fires
  - [ ] Read `cache.positions_open(strategy_id=self.id)`
  - [ ] Project to PG (same logic as 3b but flagged as `recon_status='startup_sync'` for audit)
  - [ ] This handles the "container restarted" recovery scenario without waiting for the first 60 s tick

### 3e. Tests

- [ ] Update `tests/test_shared_reconciliation_regressions.py`:
  - [ ] Test 1: stablecoin guard drops USDC / USDT / USDTUSD reports
  - [ ] Test 2: Cache-has-position + PG-empty → INSERT
  - [ ] Test 3: PG-has-position + Cache-empty → UPDATE status='closed'
  - [ ] Test 4: re-latch prevention — `status='reconciled_closed'` row + venue position with no new BUY evidence → do NOT re-INSERT (this is the regression test for the original bug)
  - [ ] Test 5: stablecoin balance on demo never enters `live_trades` even after multiple recon cycles
- [ ] Run full test suite

### 3f. Commit

- [ ] Commit (Nautilus_Strategies repo): `refactor(recon): NT-core-native reconciliation via Cache projection; remove custom OR-chain auto-adopt; add stablecoin guard`

**Acceptance**: tests pass; `position_reconciler.py` MISSED_INSERTED logic absent; stablecoin guard in place; Bridge startup sweep present; manual code review by operator.

---

## Stage 4 — Rsync, rebuild, deploy, verify

Apply the Stage 3 code to the deployed containers and verify clean reconciliation behaviour in production.

- [ ] Rsync `Nautilus_Strategies/strategies/shared/` → deployment repo `user_data/strategies/shared/` (edit-then-rsync convention: edit in `Nautilus_Strategies` first, never edit `user_data/strategies/` directly).
- [ ] Rebuild affected containers and verify health BEFORE git push (avoid pushing untested rebuilds):
  - [ ] `docker compose -f user_data/docker/deployments/ns4dca_ctl_binance_nt.docker-compose.yml build`
  - [ ] (repeat for s1-vd, s1-vd-v12-bidir, at-v11-ho)
- [ ] Start one container first (`nt-v3-ns4dca-ctl`) and watch:
  - [ ] No errors during boot
  - [ ] Bridge startup sweep ran (`recon_status='startup_sync'` rows in `live_trades` if any)
  - [ ] First reconciliation cycle (60 s after start) completes cleanly
  - [ ] No MISSED_INSERTED actions in `reconciliation_log` (the bug is gone)
  - [ ] No stablecoin rows appear in `live_trades`
- [ ] Verify against demo wallet truth:
  - [ ] `cache.positions_open()` matches Binance demo wallet within tolerance
  - [ ] `live_trades` matches `cache.positions_open()` within tolerance
  - [ ] If user reported holdings (ZRO, AAVE, STRK, AXL, BLUR, AUDIO, API3) are now correctly represented or correctly absent
- [ ] Soak test ≥1 hour — confirm no spurious adopt/close cycles
- [ ] Roll out to remaining 3 containers
- [ ] Verify all 4 containers healthy; reconciliation stable; no re-latch
- [ ] Commit (deployment repo): `chore(deploy): roll out NT-core-native reconciliation to all 4 strategies`

**Acceptance**: 1 hour of clean operation across all 4 containers; zero MISSED_INSERTED actions; live_trades agrees with Cache agrees with venue.

---

## Stage 5 — Drop dead PG tables  (RE-SCOPED 2026-05-01: NOT EXECUTED IN WS-2)

Originally scoped to drop `fills` / `position_snapshots` / `position_check_events` / `reconciliation_events` to unblock WS-1 Stage 2 retention design.

**Verification on 2026-05-01 revealed all four tables are LIVE, not dead**. Per the "verify before destroy" rule, the drops are aborted in WS-2 and deferred to WS-3 / followup as appropriate.

### Verification results (2026-05-01 02:50 UTC)

| Table | Rows | Live writers | Live readers | Verdict |
| --- | --- | --- | --- | --- |
| `fills` | 0 | none | `nui/manager/pnl_decomposition.py:77,93`, `nui/manager/pg_endpoints.py:246` | **DO NOT DROP** — manager queries it; dropping would crash UI endpoints |
| `position_snapshots` | 0 | none | `strategies/run.py:1497` (table-existence check), `nui/manager/manager.py:2292` (referenced in comment) | **DO NOT DROP** — startup verification + manager expects it to exist |
| `reconciliation_events` | 0 | `strategies/shared/nui_bridge_actor.py:_insert_reconciliation_event` (line 4860) called from `_on_reconciliation_event` (line 1900) which subscribes to NT msgbus `events.reconciliation.*` | none | **DO NOT DROP** — bridge writes when NT-core fires corrective-order events. Empty today only because NT hasn't emitted these events in this deployment. |
| `position_check_events` | 0 | `strategies/shared/nui_bridge_actor.py:_insert_position_check_event` (line 4882) called from `_on_position_check_discrepancy` (line 3540) | none | **DO NOT DROP** — bridge writes when exec engine's periodic position check finds cache↔venue mismatch. Empty today, code path live. |

### Why these were originally classified as "dead"

The earlier classification at start of WS-2 was based on:

- Zero rows ever observed (true)
- The FAQ-style memory note stating "fills table is empty across every strategy" (true)
- A grep-search at the time that missed several reader sites (process error)

The deeper grep at Stage 5 verification surfaced live read/write paths that would have been broken by the drop. This is exactly what "verify before destroy" is designed to catch.

### Implications for WS-1 Stage 2 (hot-tier retention)

WS-1 Stage 2 is **no longer gated by Stage 5**. The retention design simply notes these four tables are zero-row event-audit logs and applies a no-op retention rule (or excludes them from time-based trimming entirely since they have no `ts` column to trim against in some cases). See [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md) Stage 2.

### Followup — when these tables actually get cleaned up

**Under WS-3** the bridge becomes minimal (writes only `live_trades_metadata` + `order_events` UI extras). At that point:

- `reconciliation_events` and `position_check_events` writers go away with the rest of the OR-chain bridge code → tables become truly dead → can be dropped in WS-3 Phase 6 cleanup
- `fills` is read by manager `pnl_decomposition` for fill-attribution P&L. Under WS-3 this query pivots to `nautilus_trades` (NT-core canonical fills) JOINed with `live_trades_metadata`. Once the manager code is migrated, `fills` becomes truly unread → drop in WS-3 Phase 6
- `position_snapshots` is referenced in `strategies/run.py:1497` startup table-existence check (DBV3 safety report). When `nautilus_positions` is canonical, drop the existence check and the table together in WS-3 Phase 6

### Acceptance for WS-2 Stage 5

- [x] Stage 5 verification confirmed 4 tables are not safe to drop in WS-2
- [x] Re-scope documented (this section)
- [x] WS-1 Stage 2 retention plan updated to handle these as zero-row audit tables (no-op)
- [x] WS-3 Phase 6 cleanup scope confirmed in [BUILD_PROCESS.md](BUILD_PROCESS.md) — drops happen there

**No DROP migration shipped in WS-2.** The original sync gate (WS-2 Stage 5 → WS-1 Stage 2) is now a no-op coordination point: WS-1 Stage 2 can proceed independently because retention rules for empty tables are trivial.

---

## Stage 6 — Final commits and repo sync — ✅ DONE 2026-05-01

- [x] `Nautilus_Strategies` repo has WS-2 commits on `feature/week1-audit-fixes`: `cec9329`, `6087659`, `b75b6cc`. Push to remote at operator's discretion.
- [x] NT-V3 repo has WS-2 commits on `Test`: `7699d38`, `167ae70`, `3ad60c3`, `298443c`, `b7d67b4`, plus this Stage 6 wrap commit. Push to remote at operator's discretion.
- [x] Updated [SDK_INTEGRATION.md](SDK_INTEGRATION.md) "Central position-management API" section with WS-2 (3.1.8) note explaining `live_trades` is now a write-through projection (no API change for SDK callers; WS-3 will VIEW-back it without changing column semantics)
- [x] [ARCHITECTURE.md](ARCHITECTURE.md) §4 Persistence Model already updated with truth-source classification at commit `7699d38` (note: `fills` / `position_snapshots` / `position_check_events` / `reconciliation_events` are NOT dropped under WS-2 per Stage 5 re-scope; they remain in the schema as dormant audit tables until WS-3 Phase 6)
- [x] `CHANGELOG.md` `[3.1.8]` entry shipped at commit `b7d67b4`
- [x] Final wrap commit: `docs(recon): WS-2 reconciliation refactor complete`

**Acceptance**: ✅ Both repos hold all WS-2 commits. Docs reflect production state. CHANGELOG `[3.1.8]` present. Production verified 5h+ soak: 4/4 strategies healthy, zero MISSED_INSERTED, zero stablecoins. WS-2 declared complete; WS-3 Phase 1 unblocked.

---

## Rollback plan

Each stage is independently revertible:

- **Stage 0 (HTTP 400 fix)**: revert the venue-client config change. Reconciler returns to blind state. No data loss.
- **Stage 1 (classification)**: read-only, nothing to roll back.
- **Stage 2 (hard delete)**: restore from `pg_dump` snapshot taken at start of stage. Re-run Stage 1 if needed.
- **Stage 3 (refactor)**: `git revert` the commit; the OR-chain auto-adopt returns. Old bug returns with it. Use only if a critical regression is found.
- **Stage 4 (deploy)**: revert deployment commit, rebuild and restart containers with the old code. Production buggy-but-stable state is recovered.
- **Stage 5 (drop tables)**: **N/A — no DROP migration shipped in WS-2.** Stage 5 was re-scoped after verification revealed all four candidate tables are still live; the drops were deferred to WS-3 Phase 6. There is therefore nothing to roll back at the WS-2 layer; if WS-3 Phase 6 later ships the drops, see that runbook for its own rollback path.
- **Stage 6**: revert doc commits.

---

## Open questions

- [ ] **Strategy ID mapping**: NT internal name (`Newstrategy4dcaCTL_NTStrategy-000`) vs logical (`ns4dca_ctl_binance_nt`). The bridge already has `self._strategy_id` as the logical ID. Confirm during Stage 3 that `cache.positions_open(strategy_id=self.id)` uses the right one (`self.id` is the NT-internal `StrategyId`, so this should already match what NT Cache stores).
- [ ] **Reconciliation cooldown after restart**: NT's `reconcile_state()` may take several seconds to settle on first call after boot. Bridge startup sweep needs a wait. Default: 5 s, configurable via `recon_startup_sweep_grace_secs`.
- [ ] **What if NT Cache disagrees with venue on a startup**: NT's own reconcile_state() handles this. We don't need a fallback — if NT can't reconcile, the strategy will halt and alert (correct behaviour).

---

## Cross-references

- Architecture: [RECONCILIATION_ARCHITECTURE.md](RECONCILIATION_ARCHITECTURE.md)
- Build sequencing: [BUILD_PROCESS.md](BUILD_PROCESS.md)
- Storage layer (parallel WS-1): [STORAGE_TIERING.md](STORAGE_TIERING.md), [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md)
- NT-core mandate: the NT-core-native architecture mandate (V2 dev repo, internal audit doc)
- SDK position-close API (already NT-native): [SDK_INTEGRATION.md](SDK_INTEGRATION.md)
