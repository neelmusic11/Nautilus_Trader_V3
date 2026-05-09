> **⚠️ ARCHIVED — frozen historical record. Do not act on this document.**
> Current canonical sources: [`docs/sys_docs/ARCHITECTURE.md`](../ARCHITECTURE.md) +
> [`CHANGELOG.md`](../../CHANGELOG.md). See
> [`docs/_archive/README.md`](README.md) for the archive index.

# Log-truth migration plan — final, complete

_Status (2026-05-01): pre-deploy. Final iteration. Addresses every drift and adversarial finding from the deep audit. No more option splits._

This is THE staged plan to migrate NT-V3 reconciliation onto the log-truth principle described in [`RECONCILIATION_ARCHITECTURE.md §13`](RECONCILIATION_ARCHITECTURE.md). It supersedes the same-day patch-02 attempt that introduced a regression on at-v11-ho.

**Scope**: 4 live strategies — `ns4dca-ctl` (S11), `s1-vd` (S1 V1), `s1-vd-v12-bidir` (S1 V1.2), `at-v11-ho` (S6 AT-V11). Plus the architectural rule for any future strategies. `strategy_league/` and `*_Futures.py` variants are explicitly out of scope.

**Mode**: demo. Position state can be cleaned operationally if needed.

**Hard rule**: every step has explicit verify-before-doing, do-this-thing, verify-after-doing, and rollback. Operator confirms each stage before proceeding.

---

## Cross-references

- Architecture: [`RECONCILIATION_ARCHITECTURE.md §13`](RECONCILIATION_ARCHITECTURE.md)
- CHANGELOG: [`CHANGELOG.md` `[3.1.10]`](../CHANGELOG.md)
- Vendored patch audit: [`nautilus_core/PATCHES.md`](../nautilus_core/PATCHES.md) (patch 02 marked PENDING REVERT)
- SDK contract: [`docs/SDK_INTEGRATION.md`](SDK_INTEGRATION.md) (central `close_position(trade_id)`)
- Production state at start: image `c138a73d1d65` (patch 02 active); at-v11-ho row 477 closed (DOGE on venue, no cache, no log)
- Rollback handles: `:pre-patch-02` = `e1c5c74fad96`; `:patch-02-superseded` (will be tagged in Stage 5 = current `:latest` SHA)

---

## What this plan addresses (audit findings traceability)

Every finding from the deep-audit + adversarial pass is mapped to a concrete stage:

| Finding | Description | Addressed in |
| --- | --- | --- |
| **D1** | Live-fleet bypass count was 2 (S1 V1, V1.2), not 4 | Stage 3a (correct count) |
| **D1b** | Additional bypass class — custom `submit_order(order, position_id=PositionId(<cache>))` exit paths in AT-V11 and ns4dca | Stage 3b |
| **D2** | Row 477 currently closed; needs explicit re-open before deploy | Stage 5 preflight (5a) |
| **D3** | 4 patch-02 tests will fail post-revert | Stage 1 (remove tests) |
| **D4** | Image-tag naming `:patch-02-superseded` | Stage 5 (operator-confirmable rename) |
| **A1** | Strategy `_open_positions` dict polluted from cache reads | Stage 3b filter at population sites |
| **A2** | Telemetry-only cache reads | Accepted; no real-money risk |
| **A3** | AT-V11 + ns4dca custom exit paths | Subsumed under Stage 3b |
| **A4** | Mid-migration window (Stage 5 → Stage 6) | Documented; demo-mode acceptable risk |
| **A5** | Race between code revert and image deploy | No risk (image binds source at build time) |
| **A6** | Future-strategy onboarding rule | Stage 7 follow-up doc |
| **A7** | Backtest requirement for Stage 3 | REMOVED — mechanism substitution, no signal change |
| **A8** | `VENDORED_FROM.md` patch-02 row | Stage 1 deletes it |
| **A9** | Venue-vs-PG diff for stranded positions | Stage 5a hard step |
| **A10** | Linter MD024 in CHANGELOG | Pre-existing, accepted |

---

## Stage 0 — Pre-flight verification

No code changes. Inventory + sanity checks before touching anything.

### Verify

- [ ] `git -C /home/neelesh/NT-V3 status -s` shows only the doc updates from this batch (architecture, CHANGELOG, plan, PATCHES.md, VENDORED_FROM.md)
- [ ] `git -C /home/neelesh/Nautilus_Strategies status -s` is clean
- [ ] `docker images nt-v3-nautilus-runner` lists `:latest` `c138a73d1d65`, `:pre-patch-02` `e1c5c74fad96`, `:patch-02` `c138a73d1d65`
- [ ] All 4 strategy containers running on `c138a73d1d65`
- [ ] `SELECT id, status, recon_status FROM live_trades WHERE id IN (476, 477, 478, 479);` returns the expected snapshot (478/479 closed cross_strategy_orphan; 477 closed cache_says_closed; 476 closed cache_says_closed)
- [ ] Re-grep bypass sites to confirm Stage 3a/3b targets:

  ```bash
  grep -nE "self\.close_position\(" \
    /home/neelesh/Nautilus_Strategies/strategies/S1/S1_VisionDonchian_Binance/{VisionDonchianV1C_NT,VisionDonchianV1_2_NT}.py \
    /home/neelesh/Nautilus_Strategies/strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py \
    /home/neelesh/Nautilus_Strategies/strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py
  ```

  Expected:
  - `VisionDonchianV1C_NT.py:1639:            self.close_position(nt_position)`
  - `VisionDonchianV1_2_NT.py:1636:            self.close_position(nt_position)`
  - (none in ns4dca / AT-V11 — confirmed via central API only)

- [ ] Re-grep custom-exit `submit_order` patterns to confirm Stage 3b targets:

  ```bash
  grep -nE "submit_order\(.*position_id=PositionId" \
    /home/neelesh/Nautilus_Strategies/strategies/S1/S1_VisionDonchian_Binance/{VisionDonchianV1C_NT,VisionDonchianV1_2_NT}.py \
    /home/neelesh/Nautilus_Strategies/strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py \
    /home/neelesh/Nautilus_Strategies/strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py
  ```

  Expected sites where the `position_id` is derived from a cache `Position`:
  - `AdaptiveTrendV11_NT.py:3312` (`exit_pid` derived from cache)
  - `Newstrategy4dcaCTL_NT.py:1209` (`managed_position_id` — verify in Stage 0 if cache-derived)

### Done when

Operator confirms inventory matches.

---

## Stage 1 — Revert NT-core patch 02

### Scope

Remove the two `filter_position_reports` guards added by `5d252e0` in `nautilus_core/nautilus_trader/live/execution_engine.py`. Restore upstream `v1.224.0` behavior.

### Do

- [ ] Edit `nautilus_core/nautilus_trader/live/execution_engine.py`:
  - Remove the `filter_position_reports` early-return block from `_check_positions_consistency`
  - Remove the `isinstance(report, PositionStatusReport) and self.filter_position_reports` branch from `reconcile_execution_report`
- [ ] Edit `nautilus_core/tests/unit_tests/live/test_execution_recon.py`:
  - Remove fixture `live_exec_engine_filter_on`
  - Remove tests `test_reconcile_execution_report_skips_position_when_filter_enabled`, `test_reconcile_execution_report_processes_position_when_filter_disabled`, `test_check_positions_consistency_skipped_when_filter_enabled`, `test_check_positions_consistency_runs_when_filter_disabled`
- [ ] Edit `nautilus_core/PATCHES.md`: DELETE the entire `## 02 · …` section. Patch 02 leaves no trace except the CHANGELOG history.
- [ ] Edit `nautilus_core/VENDORED_FROM.md`: DELETE the patch-02 row from the modifications table; keep patch 01.

### Verify

- [ ] `diff /home/neelesh/.local/lib/python3.12/site-packages/nautilus_trader/live/execution_engine.py /home/neelesh/NT-V3/nautilus_core/nautilus_trader/live/execution_engine.py` — should produce no output (vendored copy now byte-identical to pristine v1.224.0 for this file)
- [ ] Patch 01 (spot adapter stablecoin filter) is still present
- [ ] `git -C /home/neelesh/NT-V3 diff` of execution_engine.py shows ONLY removals from the patch-02 region

### Rollback

`git -C /home/neelesh/NT-V3 checkout HEAD -- nautilus_core/`

---

## Stage 2 — Bridge log-truth filter

### Scope

Replace the NETTING-default skip in `strategies/shared/nui_bridge_actor.py:_project_cache_to_pg` (added in commit `9b03c6d`) with the more general log-truth filter:

```text
For each cache position, INCLUDE iff:
  (a) nt_position_id has a strategy prefix (e.g. 'ATV11-…', 'Newstrategy4dcaCTL_NTStrategy-000-…')
       OR
  (b) (logical, direction) key is present in pg_open_keys for THIS strategy

Otherwise: SKIP (foreign — log a structured warning)
```

The orphan-cleanup pass keeps the existing `cross_strategy_orphan` recon_status for NETTING-default IDs.

### Do

- [ ] Edit `_project_cache_to_pg` in `nui_bridge_actor.py`:
  - Build `pg_open_keys: set[tuple[str, str]]` from `pg_open` (using `_norm` for symbol normalization)
  - Replace the NETTING-default skip block with the rule (a)-or-(b) check
  - Keep the orphan-cleanup pass intact (logic from commit `9b03c6d`)
- [ ] Edit `tests/test_shared_reconciliation_regressions.py`:
  - Replace `test_project_cache_to_pg_skips_foreign_netting_default_position` → assert log-truth-driven skip
  - Replace `test_project_cache_to_pg_closes_existing_phantom_with_cross_strategy_orphan` → assert orphan-close still fires correctly
  - Keep `test_project_cache_to_pg_does_not_misclassify_legitimate_positions`
  - Add `test_project_cache_to_pg_includes_netting_default_when_log_has_entry` (rule b allow-path; covers AT_V11 fresh-boot)
  - Add `test_project_cache_to_pg_skips_netting_default_when_log_lacks_entry` (rule b deny-path; covers cross-strategy phantom)

### Verify

- [ ] `python3 -m pytest tests/test_shared_reconciliation_regressions.py -q` returns all-green (40+ tests after additions)
- [ ] Existing 40 tests still pass
- [ ] Test fixtures cover all four scenarios:
  - Strategy-prefix id (rule a) → INCLUDE
  - NETTING-default id + log match (rule b) → INCLUDE
  - NETTING-default id + no log match → SKIP
  - Strategy-prefix id even when log doesn't have it (just-opened, log catching up) → INCLUDE

### Rollback

`git -C /home/neelesh/Nautilus_Strategies checkout HEAD -- strategies/shared/nui_bridge_actor.py tests/`

---

## Stage 3 — Strategy migrations

### Scope

**3a — Migrate `Strategy.close_position(cache_position)` bypass to central API** (2 sites, S1 V1 and V1.2)

**3b — Filter cache reads at the strategy `_open_positions` population sites** (4 strategies, 1 site each — exact line numbers verified in Stage 0)

### Why no backtest

Stage 3 is **pure mechanism substitution** — no change to signal/exit logic, no change to entry conditions, no change to risk management. Both old and new paths submit a `MarketOrder` in the opposite direction at the full position quantity. The only behavior difference: the new path rejects the close if the position isn't in PG `live_trades` (this is the entire point — protecting against acting on phantoms). For legitimate own-position closes, behavior is identical.

### Do — Stage 3a (close_position bypass)

For each of the 2 sites:

- [ ] **`VisionDonchianV1C_NT.py:1639`**

  Replace:

  ```python
  # Option A: NT-native close. Internally sets reduce_only=True and
  # links position_id so HEDGING OMS closes the LONG, not opens a SHORT.
  self.close_position(nt_position)
  ```

  With:

  ```python
  # Log-truth: route through central SDK so the close is rejected if
  # nt_position is a phantom not in our live_trades log. See
  # docs/RECONCILIATION_ARCHITECTURE.md §13.
  ok = self._nui_client.close_position(str(nt_position.id))
  if not ok:
      log.error(
          f"[S1] close rejected by log-truth gate: pos_id={nt_position.id} "
          f"sym={sym}; position is not in our live_trades — likely cross-"
          f"strategy phantom. NO order submitted."
      )
      return False
  ```

- [ ] **`VisionDonchianV1_2_NT.py:1636`** — same migration

- [ ] One-commit-per-site so each is independently revertible.

### Do — Stage 3b (cache-read filter at population sites)

The cache-read sites that feed strategy state and could propagate phantoms into exit-decision paths are:

- `VisionDonchianV1C_NT.py:2130` (and the equivalent at `:1620`)
- `VisionDonchianV1_2_NT.py:2031` (and equivalent)
- `AdaptiveTrendV11_NT.py` — find the population site that feeds `_resolve_position_id_from_cache` (used at line 3306)
- `Newstrategy4dcaCTL_NT.py` — find the population site that feeds `managed_position_id` (used at line 1197)

For each, add a log-truth filter at the iteration:

```python
# Build log-truth set of (sym, dir) we own per live_trades.
# Skip cache positions that aren't in our log — they are foreign
# (cross-strategy phantoms or external dust). See architecture §13.
log_keys = self._fetch_log_truth_keys()  # new helper, per strategy or via shared mixin
for position in self.cache.positions_open(strategy_id=getattr(self, "id", None)):
    sym_dir = self._sym_dir_from_position(position)
    if sym_dir not in log_keys and not self._has_strategy_prefix(position.id):
        log.warning(f"[STRAT] Skipping foreign cache position: {position.id} ({sym_dir})")
        continue
    # ... existing logic ...
```

Helper functions go in `strategies/shared/log_truth.py` (NEW FILE):

- `fetch_log_truth_keys(strategy_id_or_actor) -> set[tuple[str, str]]` — queries `live_trades` for open rows, normalizes symbol+direction
- `is_strategy_owned_position(position, strategy_prefixes: set[str]) -> bool` — returns True if `nt_position_id` carries any of the caller-supplied ownership-marker tokens. **The set is passed by the caller (per-strategy), not consulted as a module global**: a fleet-wide global would let any strategy claim ownership of any prefixed position and defeat cross-strategy phantom rejection.
- A module-level `STRATEGY_PREFIX_TOKENS` constant MAY exist as a *default value* for the parameter (convenience for the common 4-strategy fleet), but every strategy call site must be free to pass its own narrower set. The helper signature is `is_strategy_owned_position(position, prefix_tokens: Iterable[str] = STRATEGY_PREFIX_TOKENS) -> bool`. Strategies wanting strict isolation pass only their own prefix(es).

### Verify — Stage 3

- [ ] Per-site grep confirms migrations:

  ```bash
  grep -nE "self\.close_position\(" /home/neelesh/Nautilus_Strategies/strategies/S1/S1_VisionDonchian_Binance/*.py
  ```

  Expected output: zero (the 2 sites have been migrated; no other matches in scope)

- [ ] `python3 -m pytest tests/` (Strategies repo) all-green
- [ ] New unit tests for `log_truth.py` helpers cover:
  - `fetch_log_truth_keys` returns the right set for a stub strategy with 3 open positions
  - `is_strategy_owned_position` correctly identifies strategy-prefix vs NETTING-default
- [ ] Strategy-level integration test: with cache containing a phantom position not in PG log, the population loop skips it; legitimate position is included

### Rollback

`git -C /home/neelesh/Nautilus_Strategies revert <stage-3a-commit-N>` per site, or `<stage-3b-commit>` for the population-filter changes.

---

## Stage 4 — Build runner image

### Do

- [ ] `docker build --build-arg NT_CORE_BUILD_MODE=local -t nt-v3-nautilus-runner:log-truth -f /home/neelesh/NT-V3/runner/Dockerfile /home/neelesh/NT-V3` (~10-15 min)

### Verify

- [ ] Sanity probe: `docker run --rm --entrypoint python3 nt-v3-nautilus-runner:log-truth -c "from nautilus_trader.live.execution_engine import LiveExecutionEngine; import inspect; src = inspect.getsource(LiveExecutionEngine._check_positions_consistency); assert 'filter_position_reports' not in src.split('def ')[1], 'patch-02 still in image'; print('patch-02 absent: OK')"`
- [ ] Same probe for `reconcile_execution_report`
- [ ] Patch 01 still present probe: `python3 -c "from nautilus_trader.adapters.binance.spot.execution import _STABLECOIN_BASE_CURRENCIES; print(sorted(_STABLECOIN_BASE_CURRENCIES))"` returns the 8 stablecoins

### Rollback

(image-only stage — no rollback needed; if image is bad, just don't promote it)

---

## Stage 5 — Operational preflight + at-v11-ho first deploy

### 5a — Stranded-position diff

Find ALL positions that exist on the venue but are not in PG `live_trades` for this strategy. AT-V11's row 477 is one we know; there may be others.

### Do — Stage 5a

- [ ] Operator queries Binance Futures account for current positions (UI or `binance.client.futures_account()` call):

  ```bash
  # Operator-driven; capture the output to /tmp/venue_futures_positions.json
  ```

- [ ] Compare against PG-open futures positions:

  ```sql
  SELECT id, strategy_id, symbol, qty, nt_position_id
  FROM live_trades
  WHERE strategy_id IN ('s1_vd_binance_nt', 's1_vd_v12_bidir_binance_nt', 'at_v11_ho_binance_nt')
    AND status = 'open'
  ORDER BY strategy_id, symbol;
  ```

- [ ] For each venue-open + PG-closed-or-missing position: re-open the row in PG with `recon_status='manual_recovery_pre_log_truth_deploy'`, `last_price_ts=now()`, qty matching venue.

  ```sql
  -- Example for row 477; repeat per stranded position
  UPDATE live_trades
  SET status = 'open',
      exit_ts = NULL,
      qty = <venue_qty>,
      last_price_ts = now(),
      recon_status = 'manual_recovery_pre_log_truth_deploy',
      reason = 'restored before log-truth deploy 2026-05-01 [3.1.10]; venue qty intact'
  WHERE id = <row_id>;
  ```

- [ ] If venue has positions with NO PG row at all (foreign to all strategies), classify them: which strategy SHOULD own them? Insert as `recon_status='manual_recovery_pre_log_truth_deploy'`. Or, since we're in demo mode and operator can clean: close on venue and skip.

### Verify — Stage 5a

- [ ] All venue-open positions for the 3 futures strategies have a corresponding PG-open row with matching qty
- [ ] Spot strategy ns4dca-ctl: cross-check its 7 open positions against Binance SPOT wallet
- [ ] Document the stranded-position list in this PR/ticket for audit

### 5b — Tag preservation + at-v11-ho recreate

### Do — Stage 5b

- [ ] `docker tag c138a73d1d65 nt-v3-nautilus-runner:patch-02-superseded` (preserve current `:latest` SHA under a clean rollback name)
- [ ] `docker tag nt-v3-nautilus-runner:log-truth nt-v3-nautilus-runner:latest` (promote)
- [ ] `docker compose --project-directory /home/neelesh/NT-V3 -f docker-compose.yml -f strategies.d/<all 4>.yml up -d --no-deps at-v11-ho`

### Verify — Stage 5b

- [ ] `docker inspect nt-v3-at-v11-ho --format '{{.Image}} {{.State.Health.Status}}'` shows new SHA + `healthy` within 90s
- [ ] Within 60s of healthy: NT-core's `_check_positions_consistency` runs (no longer gated), discovers DOGE-PERP from venue, adopts into cache
- [ ] Within 90s of healthy: bridge's first projection cycle runs
- [ ] Row 477 still `status='open'`, `qty` matches venue, `recon_status` updated to `cache_qty_synced`
- [ ] No NEW phantom rows for at-v11-ho (cross-strategy guard via log-truth working)
- [ ] `docker logs nt-v3-at-v11-ho --since 5m | grep -iE 'foreign cache position|cross_strategy_orphan'` shows 0 entries (no phantoms entering at-v11's cache from other strategies)
- [ ] Acceptable noise: `docker logs --since 5m | grep -iE "Position discrepancy|Order overfill|Cannot generate inferred fill"` may show entries for legit positions — this is canary noise from `_process_cached_position_discrepancies` which is now ungated; not a real-money risk

### Rollback (if at-v11-ho fails to restore DOGE)

- [ ] `docker tag nt-v3-nautilus-runner:patch-02-superseded nt-v3-nautilus-runner:latest`
- [ ] `docker compose ... up -d --no-deps at-v11-ho`
- [ ] Investigate before proceeding to Stage 6

---

## Stage 6 — Roll fleet

Recreate the remaining 3 strategies on `:latest` (now `:log-truth`).

### Do

- [ ] `docker compose ... up -d --no-deps s1-vd` — wait for healthy
- [ ] Verify s1-vd: positions intact, no NEW phantom rows
- [ ] `docker compose ... up -d --no-deps s1-vd-v12-bidir` — same checks
- [ ] `docker compose ... up -d --no-deps ns4dca-ctl` — same checks

### Verify

- [ ] All 4 containers on the new SHA, healthy, restart_count=0
- [ ] Fleet phantom scan returns zero:

  ```sql
  SELECT id, strategy_id, symbol, recon_status, nt_position_id
  FROM live_trades
  WHERE recon_status = 'cache_projected'
    AND status = 'open'
    AND nt_position_id ~ '-(LONG|SHORT)$'
    AND nt_position_id !~ '^(ATV11-|S1V1-|S1V12-|NS4DCA-|Newstrategy|Vision|Adaptive)';
  ```

  Expected: 0 rows

- [ ] All open positions for each strategy match Binance venue truth (operator cross-check via UI)
- [ ] AT-V11 row 477 stable with `cache_qty_synced` for at least 15 min after Stage 6 completes

### Rollback per-container

`docker tag nt-v3-nautilus-runner:patch-02-superseded nt-v3-nautilus-runner:latest && docker compose ... up -d --no-deps <strategy-name>` — per-container surgical rollback.

---

## Stage 7 — Soak and finalize

### Soak

- 24h continuous operation under log-truth (or shorter for demo if operator deems sufficient)
- Zero phantom rows in `live_trades`
- All open positions reflect venue truth
- `reconciliation_log` shows expected projection activity, no MISSED_INSERTED

### Do

- [x] CHANGELOG `[3.1.10]` finalized: "(planned, not yet shipped)" → "(shipped, see deploy timeline)"; production-state section updated; full deploy timeline + image inventory + test inventory added
- [x] **EXTERNAL row prune removal + cache-empty cold-start guard** — second-pass audit identified `_prune_unmanaged_external_pg_rows` as buggy (symbol-in-recent_reconciled_closures heuristic unrelated to actual venue/cache state, caused row-id churn at every restart). Function removed, replaced by bridge orphan-cleanup pass with new `_has_observed_populated_cache` cold-start guard. 8 new regression tests cover the audited failure modes — they live in the strategies repo at `Nautilus_Strategies/tests/test_shared_reconciliation_regressions.py` (search for `cache_empty_guard`, `cold_start_guard`, `no_prune_unmanaged_external_pg_rows`, `observed_populated`, `external_row_churn`, `runtime_close_still_works_after_prune_removal`, `stale_external_after_strategy_off_period`). Live verified on ns4dca recreate: zero row-id churn (rows 438, 475, 490-494 preserved). Documented in [`RECONCILIATION_ARCHITECTURE.md §13`](RECONCILIATION_ARCHITECTURE.md) "EXTERNAL row prune removal" subsection.
- [ ] `git -C /home/neelesh/NT-V3 push origin Test`
- [ ] `git -C /home/neelesh/Nautilus_Strategies push origin feature/week1-audit-fixes`
- [ ] Edit `MEMORY.md` index: log-truth shipped status
- [ ] After 30 days clean operation: drop `:patch-02-superseded` Docker tag locally
- [ ] Add a **future-strategy onboarding rule** to `docs/INTEGRATION_CHECKLIST.md`: any new strategy must (1) call `_nui_client.close_position(trade_id)` for ALL closes, (2) wrap `cache.positions_open` reads with `log_truth.is_strategy_owned_position` filter at population sites, (3) NOT add separate prune logic for EXTERNAL rows — bridge orphan-cleanup pass is the canonical reconciler
- [ ] (Separate change) Fix `strategies/shared/signing.py:sign_query` to detect Ed25519 PEM secrets — pre-existing infrastructure issue surfaced during Stage 5b soak; currently silent because venue state matches desired state. ~10 LOC.

### Done when

- All four containers running on log-truth image ✅
- Fleet phantom scan: zero ✅
- Stranded-position list (from Stage 5a) all reconciled with venue truth ✅ (none needed; venue was empty)
- CHANGELOG `[3.1.10]` finalized ✅
- EXTERNAL row prune removal + cache-empty guard shipped ✅
- Memory updated (pending)
- Both repos pushed (pending)

---

## Mid-migration window — documented acceptable risk

Between Stage 5b complete (at-v11-ho on log-truth) and Stage 6 complete (others migrated):

- at-v11-ho on log-truth: NT-core auto-adoption open; if any cross-strategy futures phantom appears in cache, log-truth filter blocks projection; central API blocks venue-trade. Safe.
- s1-vd, s1-vd-v12-bidir on patch-02: NT-core gate active; cross-strategy adoption blocked at L2. Safe.
- ns4dca-ctl on patch-02: SPOT account is separate; not affected by futures cross-pollution. Safe.

This window is acceptable because **futures strategies (s1-vd, s1-vd-v12-bidir) currently hold no real positions** (only the cleaned-up phantoms 478/479). So even if at-v11-ho's positions appeared in the others' caches via the not-yet-migrated path, it would only happen if those containers cycle their reconciliation — which they will continue to do on patch-02 — and the bridge defense from `9b03c6d` (still active in their image) would catch it.

---

## Open questions / future work (out of scope for [3.1.10])

1. **Strategy-developer onboarding rule** — formal coding guideline for new strategies. Add to `docs/INTEGRATION_CHECKLIST.md` after Stage 7. Consider a pre-commit lint that fails on `Strategy.close_position(<cache_pos>)` patterns in `strategies/`.
2. **`_process_cached_position_discrepancies` noise** — pre-patch-02 behavior returns: log lines like `Order overfill rejected ... potential_overfill=0.00001700` and `Cannot generate inferred fill ... rounded to zero`. Operational noise, not real-money risk. If it proves operationally annoying, a future targeted patch could gate ONLY this specific path (not the venue-rediscovery path). Out of scope for [3.1.10].
3. **NT-core upstream-PR for log-truth** — long-term, propose a configurable log-aware reconciliation hook to upstream. Out of scope.
4. **Audit log retention** — `reconciliation_log` may grow large with the ungated discrepancy detection. WS-1 storage tiering will handle it; ensure retention rules cover this table.

---

## Glossary

- **Log truth** — the set of `(symbol, direction)` tuples in `live_trades` for `strategy_id=this`, `status='open'` at a given moment. `nt_position_id` mappings supplement.
- **NETTING-default `nt_position_id`** — the form `<INSTRUMENT_ID>-LONG` or `<INSTRUMENT_ID>-SHORT` (no strategy prefix). NT-core mints these when adopting a venue position with no matching order history. Most cross-strategy phantoms have this form.
- **Strategy-prefix `nt_position_id`** — e.g. `ATV11-DOGE-1-LONG`, `Newstrategy4dcaCTL_NTStrategy-000-AAVEUSDT.BINANCE-LONG`. Indicates a position THIS strategy opened.
- **Cross-strategy phantom** — a venue PositionStatusReport for an instrument owned by another strategy on the same shared account, adopted into THIS strategy's cache by NT-core's `_check_positions_consistency`.
- **Bypass site** — a strategy code path that submits venue orders without consulting log truth. Two classes: (1) `Strategy.close_position(cache_position)` (2 sites), (2) `submit_order(order, position_id=PositionId(<cache-derived>))` (1+ sites per strategy).
- **`recon_status='cross_strategy_orphan'`** — bridge marker for a PG row closed because it matched the NETTING-default pattern AND had no cache backing.
- **Mechanism substitution (vs signal change)** — the strategy's exit DECISION logic is unchanged; only the SUBMISSION path goes through a different (log-truth-aware) gate. No behavior change for legitimate positions. No backtest required.
