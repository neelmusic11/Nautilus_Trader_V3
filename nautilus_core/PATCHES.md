# Out-of-tree patches against vendored NautilusTrader

This file documents every modification in `nautilus_core/` versus pristine
upstream `v1.224.0` (commit `076fe374f769ab65654aa5d472f8970ae47607eb`).

**Policy.** We prefer to operate on vendor-pristine NT-core. Out-of-tree
patches are tolerated only when (a) upstream lacks a capability NT-V3
strategies require for live trading and (b) the cost of an architecture
change to avoid the patch is materially higher than the cost of carrying
it. Each patch must list its rationale, the production impact (positive
and negative) and a forward-port plan when NT-core is upgraded.

---

## 02 · `filter_position_reports` honored end-to-end — **REVERT PENDING (2026-05-01)**

> **Status: PENDING REVERT.** This patch was shipped on 2026-05-01 (commit `5d252e0`)
> and deployed to all 4 strategy containers. It successfully closed the cross-strategy
> cache pollution leak for `s1-vd`, `s1-vd-v12-bidir`, and `ns4dca-ctl`, BUT introduced
> a regression on `at-v11-ho`: AT_V11's legitimate DOGE-PERP position (`live_trades`
> row 477, qty=842, `nt_position_id='ATV11-DOGE-1-LONG'`) was wrongly closed because
> NT-core's `_check_positions_consistency` gate prevented rediscovery of the position
> from the venue after a container restart when `save_state` had not captured the
> recently-opened position. The bridge then projected the empty cache to PG, marking
> the row `cache_says_closed`.
>
> **Decision (operator, 2026-05-01)**: revert patch 02; replace with a log-truth
> bridge filter and the existing central SDK `close_position(trade_id)` API as the
> dual gate. Architectural detail: [`docs/RECONCILIATION_ARCHITECTURE.md §13`](../docs/RECONCILIATION_ARCHITECTURE.md).
> Migration plan: [`docs/LOG_TRUTH_MIGRATION_PLAN.md`](../docs/LOG_TRUTH_MIGRATION_PLAN.md).
>
> The historical audit below is preserved for the post-mortem record. After the revert
> ships, this entry will be deleted from PATCHES.md and the surviving learning will
> be retained in CHANGELOG `[3.1.10]` and the architecture doc.

### Files

- `nautilus_trader/live/execution_engine.py` (Python) — pure additive guards,
  no behavior change when `filter_position_reports=False` (default)

### Origin

- `<this commit>` (2026-05-01) — adds the patch after a production incident.

### Pristine upstream behaviour

In v1.224.0, `LiveExecutionEngine.filter_position_reports` was honored only
in `_reconcile_execution_mass_status` (line 2012). The flag was bypassed by
two other reconciliation entry points that adopt venue PositionStatusReports
into cache:

1. `_check_positions_consistency` → `_process_venue_reported_positions` →
   `self.reconcile_execution_report(native_report)` (line 1214) — the
   periodic position check that detects "venue has a position you don't"
   discrepancies and auto-adopts venue reports.
2. `reconcile_execution_report` directly (line 1919) — single-report
   adoption, callable from any source, never checked the flag.

### What the patch does

Adds `filter_position_reports` checks at two sites:

1. `_check_positions_consistency` (line 874): early return when the flag is
   `True`. The periodic check is disabled entirely under this opt-in
   configuration. The bridge layer's `_project_cache_to_pg` is responsible
   for detecting drift between cache and PG in this mode.
2. `reconcile_execution_report` (line 1919): defense-in-depth — when the
   report is a `PositionStatusReport` and the flag is `True`, return
   immediately without adopting. This guards any caller (current and
   future) from bypassing the flag.

Both gates default to `filter_position_reports=False`, so behaviour for
operators who do not opt in is identical to upstream.

### Why the patch exists

Production incident on 2026-05-01 06:01 UTC: NT-V3 has 4 strategy
containers (`ns4dca-ctl`, `s1-vd`, `s1-vd-v12-bidir`, `at-v11-ho`) sharing
one Binance account. AT_V11 opened a real DOGE-PERP position with
strategy-namespaced PositionId `ATV11-DOGE-1-LONG`. Within ~60 seconds:

- `s1-vd` and `s1-vd-v12-bidir` containers' periodic
  `_check_positions_consistency` fired
- Each container queried venue and received DOGE-PERP qty=842
- `_process_venue_reported_positions` saw cache had no DOGE-PERP →
  "discrepancy"
- Each container called `self.reconcile_execution_report(native_report)`
  which (bypassing `filter_position_reports`) adopted the position into
  cache with the NETTING-default PositionId `DOGEUSDT-PERP.BINANCE-LONG`
- Bridges projected those phantom positions to PG `live_trades` (rows 478,
  479)

Risk: if either S1_VD strategy's exit logic had fired for DOGE before
deploy, it would have submitted SELL against AT_V11's real venue position.

All four strategy YAMLs had `filter_position_reports: true`. The flag was
expected to prevent exactly this scenario but did not, because of the
two-site bypass documented above.

### Side benefit (canary noise removal)

The same gate also disables `_process_cached_position_discrepancies`, which
was emitting recurring `Order overfill rejected` and
`Cannot generate inferred fill ... rounded to zero` ERROR-level log lines
on `ns4dca-ctl` post-WS-3 prep canary. Those errors arose from venue/cache
qty rounding-display drift (e.g. cache 2.95698300 vs venue 2.956 for AAVE).
With the gate, NT-core stops trying to "repair" tiny precision differences
via inferred-fill generation. The bridge's `_project_cache_to_pg` continues
to detect real PG/cache divergence cleanly without the inferred-fill noise.

### Test coverage

In `nautilus_core/tests/unit_tests/live/test_execution_recon.py`:

- `test_reconcile_execution_report_skips_position_when_filter_enabled`
- `test_reconcile_execution_report_processes_position_when_filter_disabled`
- `test_check_positions_consistency_skipped_when_filter_enabled`
- `test_check_positions_consistency_runs_when_filter_disabled`

### Forward-port plan

If upstream merges similar guards in a future NT-core release, this patch
becomes redundant and should be dropped in lockstep with the upgrade.

---

## 01 · SPOT wallet → PositionStatusReport synthesis

### Files

- `nautilus_trader/adapters/binance/spot/execution.py`
  (pristine 262 lines → patched 414 lines, +152)
- `crates/adapters/binance/src/spot/execution.rs`
  (pristine 983 lines → patched 1190 lines, +207)

### Origin

- `9301bb8` (2026-04-29) — patch added (commit message says "Canonicalize
  NT core release-wheel pipeline" but the same commit silently bundled the
  feature add; the commit message is misleading).
- `15fa704` (2026-04-30 06:53) — quote-priority deterministic resolver
  replacing the original "skip ambiguous" logic.
- `<this commit>` (2026-05-01) — stablecoin base-currency filter at the
  adapter level, closing the root cause of the 2026-04-30 stablecoin
  pollution. See "Stablecoin filter (2026-05-01)" below.

### Pristine upstream behaviour

```python
# pristine v1.224.0
async def _get_binance_position_status_reports(self, symbol=None):
    # Never cash positions
    return []
async def _get_binance_active_position_symbols(self, symbol=None):
    # Never cash positions
    return set()
```

```rust
// pristine v1.224.0
async fn generate_position_status_reports(&self, _cmd) -> anyhow::Result<Vec<PositionStatusReport>> {
    // Spot trading doesn't have positions in the traditional sense
    // Returns empty for spot, could be extended for margin positions
    Ok(Vec::new())
}
```

Upstream's design: a SPOT wallet balance is **cash** (currency), not a
**position** (instrument exposure). `ExecutionEngine.reconcile_state()`
therefore reconciles only `AccountState.balances`, not
`PositionStatusReport`s, for spot accounts.

### What the patch does

For each base currency in `account.balances` with a non-zero total:

1. Group every loaded `CurrencyPair` instrument by base currency code.
2. Sort candidates by:
   - active flag (cached open positions/orders sort first), then
   - `_SPOT_REPORT_QUOTE_PRIORITY` (USDT=0, USDC=1, BUSD=2, FDUSD=3,
     TUSD=4, USDP=5, USD=6, BTC=20, ETH=21, BNB=22, rest=100), then
   - instrument id ascending as final tiebreak.
3. Pick the top candidate, build a `PositionStatusReport(LONG, qty)`
   where `qty = wallet.free + wallet.locked`.
4. Emit one report per non-zero base currency.

The Rust mirror is structurally identical (functions named
`spot_report_quote_priority`, `wallet_balances_by_currency`,
`candidate_spot_report_instruments`, `build_spot_position_report`).

### Why the patch exists

NT-V3 strategies (`AdaptiveTrend`, `S1 VisionDonchian`, `S11 ns4dca`) hold
spot positions on Binance. Without venue position truth, the
reconciliation pipeline has no source of ground truth and cannot detect
drift between strategy state and exchange state.

Three options were available:

1. **Synthesize spot positions from wallet** (this patch). Smallest delta;
   tightest fit with NT-core's existing reconciliation pipeline.
2. **Treat spot as `AccountState.balances` only** and derive positions
   from balance-deltas + order-fill events in the bridge. Larger refactor;
   would have left WS-2's `_project_cache_to_pg` design without venue
   anchoring.
3. **Get the feature into upstream**. Slow; depends on upstream review.

(1) was chosen for production speed. (2) is recorded in
`docs/RECONCILIATION_ARCHITECTURE.md §13` as a possible future direction.
(3) is the long-term forward-port plan (see below).

---

## Production breakage chain caused by this patch

The patch was deployed via `9301bb8` on **2026-04-29** evening. It was
the proximate cause of two distinct production incidents on **2026-04-30**.

### Incident 1 — Stablecoin pollution (USDC, USDTUSD adopted as positions)

**Symptom.** `live_trades` table on `ns4dca_ctl_binance_nt` showed
position rows for `USDC` (qty=5000) and `USDTUSD` (qty=3338). Strategy
attempted to manage these as if they were tradable positions.

**Root cause.** `_candidate_spot_report_instruments` iterates every loaded
`CurrencyPair`. For base currency `USDC`, the loop emits a candidate group
`{USDC: [USDC/USDT, USDC/BUSD, ...]}` and selects `USDC/USDT` (highest
quote priority). The user's wallet always carries USDC for trading, so
`wallet_by_currency["USDC"] > 0` always. The patch emits
`PositionStatusReport(USDC/USDT, qty=5000, LONG)` every reconciliation
cycle — i.e. it treats the user's USDC float as a "position" in the
USDC/USDT pair. Same for USDTUSD.

**Why upstream avoided this.** Upstream returns `[]` precisely because
"is `USDC` a position or cash?" cannot be answered from the wallet alone.
The patch made an implicit choice ("any non-zero base = a position") that
is wrong for stablecoins.

**Mitigation that shipped.** WS-2 Stage 3 (`6087659`) added a stablecoin
guard at two sites in the bridge:

1. `_capture_native_position_report` — drops reports whose base currency
   is in `_STABLECOIN_LOGICAL_SYMBOLS = {USDC, USDT, USDTUSD, BUSD, FDUSD,
   DAI, TUSD}` before they enter the bridge's local
   `_native_position_reports` dict.
2. `_project_cache_to_pg` — re-checks the same set when projecting NT
   Cache → PG `live_trades` (defense in depth, because NT-core's Cache
   populates from PositionStatusReport events independently of the bridge
   handler — see WS-2 hotfix `b75b6cc`).

**Root-cause fix shipped (2026-05-01, this commit).** Stablecoin
base-currency filter added at the adapter level — see "Stablecoin filter
(2026-05-01)" below. The bridge guards now serve as belt-and-suspenders
rather than load-bearing.

### Incident 2 — Dust-asset re-latch loops (ZRO, AAVE, STRK, AXL, BLUR ×7)

**Symptom.** Eight symbols on `ns4dca_ctl_binance_nt` cycled `adopt →
flag → close → re-adopt` seven times each in `live_trades` between
2026-04-30 12:13 UTC and the WS-2 deploy at 21:42 UTC.

**Root cause chain.**

1. The patch emits a `PositionStatusReport` every cycle for every
   non-zero base currency, including dust amounts that the user holds
   passively (residual ZRO, AAVE, STRK from manual buys; some held
   pre-NT-V3).
2. The legacy custom reconciler `strategies/shared/position_reconciler.py`
   treated these venue reports as "managed assets" via its sticky
   `managed_set = pg_open ∪ nt_open ∪ recent_closures` OR-chain.
3. The strategy then tried to close the synthetic position (it doesn't
   match strategy entry rules) — generating a close fill on the venue.
4. Next cycle, wallet balance for that asset is still non-zero (wasn't
   fully closed because the strategy didn't actually own it; user's
   pre-NT-V3 holdings remained). Patch emits a fresh
   `PositionStatusReport` again.
5. Reconciler re-adopts, strategy re-tries to close, loop repeats.
6. Bug compounded by `15fa704`: before that commit, multi-quote
   ambiguity caused some bases (e.g. ADA in `ADAUSDT` vs `ADABTC`) to be
   skipped. Post-`15fa704`, every non-zero base produced a report —
   widening the blast radius of the dust-asset trap.

**Mitigation that shipped.**

- WS-2 Stage 3 replaced the custom OR-chain reconciler with NT-core
  Cache → PG projection (`_project_cache_to_pg`). The bridge no longer
  auto-adopts venue reports as "managed". Strategies only manage what
  they themselves opened.
- HTTP 400 fix `167ae70` (`json.dumps(..., separators=(",", ":"))`)
  unstuck the demo Binance ticker fetch that had been failing since
  2026-04-30 12:13 UTC, restoring fresh wallet truth to the reconciler.

**Residual tech debt.** The patch still emits reports for every non-zero
non-stablecoin base currency, including dust. Cache pollution for
unmanaged dust assets (e.g. residual ZRO/AAVE the user holds passively)
is harmless today (bridge ignores them, strategy logic ignores them) and
will surface in `nautilus_positions` once WS-3 Phase 1 ships — but they
are real positions on the venue, so this is arguably correct semantics.
Stablecoin pollution, the actively harmful case, is now closed at the
root.

---

## Stablecoin filter (2026-05-01)

`<commit-pending>` extends the patch by filtering stablecoin base
currencies at the adapter level, before they ever become candidate
instruments or wallet entries:

```python
# nautilus_trader/adapters/binance/spot/execution.py
_STABLECOIN_BASE_CURRENCIES: frozenset[str] = frozenset({
    "USDC", "USDT", "BUSD", "FDUSD", "DAI", "TUSD", "USDP", "USD",
})
```

```rust
// crates/adapters/binance/src/spot/execution.rs
fn is_stablecoin_base_currency(code: &str) -> bool {
    matches!(
        code,
        "USDC" | "USDT" | "BUSD" | "FDUSD" | "DAI" | "TUSD" | "USDP" | "USD"
    )
}
```

The filter is applied at two sites in each language (defense in depth):

1. `_wallet_balances_by_currency` (Py) / `wallet_balances_by_currency`
   (Rs) — stablecoin assets never enter the wallet dict.
2. `_candidate_spot_report_instruments` (Py) /
   `candidate_spot_report_instruments` (Rs) — stablecoin base currencies
   never become candidate trading instruments.

Either site alone would fix the bug; together they ensure the filter
holds even if one is bypassed by a future refactor.

### Why this set differs slightly from the bridge's

The bridge's `_STABLECOIN_LOGICAL_SYMBOLS` includes `USDTUSD` (a Binance
pair-name quirk for USDT/USD) but not `USDP`/`USD`. The adapter filter
operates on **base-currency codes** (Binance asset codes), so:

- `USDTUSD` is not an asset code — Binance reports the USDT/USD pair
  with asset="USDT" or asset="USD"; both are in our set.
- `USDP` (Pax Dollar) and `USD` (USD itself) are explicit asset codes
  Binance can report; we include both.

The two sets are kept conceptually identical: the adapter set is
defined in terms of upstream-facing asset codes; the bridge set is
defined in terms of post-normalized logical symbols.

### Test coverage

`test_generate_position_status_reports_excludes_stablecoin_base_currencies`
in `nautilus_core/tests/integration_tests/adapters/binance/test_execution_spot.py`
verifies that with USDC=5000 and ETH=0.50 in the wallet, only the ETH
report is emitted.

---

## Current operating state (2026-05-01)

- All 4 live strategy containers are healthy (5+ hour soak post-WS-2
  deploy at 2026-04-30 21:42 UTC, restartcount=0, zero
  `MISSED_INSERTED` in `reconciliation_log`).
- Zero stablecoin rows in any strategy's `live_trades`.
- Zero dust-asset re-latch cycles in `live_trades`.
- After this commit's deploy: NT Cache no longer contains synthetic
  stablecoin positions. Cache may still contain synthetic positions for
  non-stablecoin dust (e.g. residual ZRO holdings) — these are real
  venue positions and arguably correct, just unmanaged.

The patch is a load-bearing component. Removing it without an
architectural alternative would break SPOT reconciliation across the
fleet.

---

## Forward-port plan

When NT-core is upgraded past `v1.224.0` (e.g. via
`scripts/upgrade-nautilus-core.sh`), this patch must be reapplied with
care:

1. **Diff against the new upstream.** Run
   `diff -u <new-pristine>/nautilus_trader/adapters/binance/spot/execution.py
   nautilus_core/nautilus_trader/adapters/binance/spot/execution.py`
   to confirm the patch hunks still apply.
2. **Re-apply by hand if upstream changed `_get_binance_position_status_reports`
   semantics.** Notably, if upstream merges any spot-position handling
   themselves, our patch may become redundant or conflicting.
3. **Re-run** `nautilus_core/tests/unit_tests/live/test_execution_recon.py`
   (touched by our chore commit `2f7e8b8` to harden the reconciliation
   assertions) plus the existing
   `test_generate_position_status_reports_prefers_usdt_pair_for_ambiguous_spot_wallet_balance`.
4. **Verify on canary** before fleet rollout: deploy to a single
   strategy container, watch `reconciliation_log` for `MISSED_INSERTED`
   rows over a 2-hour soak.

### When to retire this patch

Retire the patch when **any** of the following becomes true:

- Upstream merges configurable spot wallet → position synthesis
  (track <https://github.com/nautechsystems/nautilus_trader/issues>
  searches for "spot position reports").
- WS-3 Phase 5+ delivers a balance-delta-based reconciler that does not
  depend on `PositionStatusReport`s for spot.
- A clean separation of "tradable assets" from "wallet base currencies"
  in NT-core upstream removes the need for `_STABLECOIN_LOGICAL_SYMBOLS`
  guards.

Until then, every NT-core upgrade must reapply this patch.

---

## Audit checklist for next reviewer

Before declaring this patch "fine":

- [ ] Run `git diff v1.224.0:nautilus_core/nautilus_trader/adapters/binance/spot/execution.py
      nautilus_core/nautilus_trader/adapters/binance/spot/execution.py` — diff should match
      this document's hunks.
- [ ] Confirm `_STABLECOIN_LOGICAL_SYMBOLS` in
      `strategies/shared/nui_bridge_actor.py` includes every quote/cash
      asset the user trades against (currently: USDC, USDT, USDTUSD,
      BUSD, FDUSD, DAI, TUSD).
- [ ] Confirm `live_trades` has zero rows where
      `logical_symbol IN _STABLECOIN_LOGICAL_SYMBOLS`.
- [ ] Confirm `cache.positions_open()` (read via Manager UI or
      `position-reconciliation` debug endpoint) does NOT contain any
      synthetic positions that strategies are mistakenly managing —
      verifies the bridge guard is working.
- [ ] In WS-3 Phase 1, before promoting `CachePostgresDatabase` to
      production, verify `nautilus_positions` does NOT contain rows
      for stablecoins (or that the projection layer at `live_trades`
      VIEW filters them).
