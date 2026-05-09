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

## 03 · Native-report adoption flow in `LiveExecutionEngine`

### Status

**Active in production** (introduced 2026-04-29 in commit `9301bb8`
"Canonicalize NT core release-wheel pipeline"). **Documented retroactively
2026-05-01** as part of the WS-2.1 audit, after this code was identified as
the actual mechanism that allowed cross-strategy phantom adoption in the
2026-05-01 incident. The patch is retained because (a) reverting it would
break legitimate post-restart own-position recovery (the AT-V11 regression
that motivated reverting patch 02) and (b) the log-truth principle (bridge
L3 + central SDK L4) is the correct mitigation, not removing the helper.

### Files

- `nautilus_trader/live/execution_engine.py` — adds the helper
  `_query_position_status_report_for_instrument` (~46 lines) plus
  native-report adoption branches inside `_process_cached_position_discrepancies`
  and `_process_venue_reported_positions` (~22 lines each). +94 lines total
  vs pristine `v1.224.0`.

### Origin

- Commit `9301bb8` (2026-04-29). Bundled into a broader release-wheel
  pipeline change; the execution_engine modifications were not surfaced as
  a discrete patch in the original commit message. WS-2.1 audit identified
  them, this entry documents them.

### Pristine upstream behaviour

In pristine `v1.224.0`, `_process_cached_position_discrepancies` and
`_process_venue_reported_positions` go straight from "discrepancy detected"
to "missing-fill replay" via `_query_and_find_missing_fills`. There is no
intermediate step that re-queries the venue for a fresh PositionStatusReport
and adopts it directly into cache. The result is that cache/venue divergence
is repaired only via order/fill history walks — which fails when the venue
holds a position with no matching order trail in NT's window (e.g. a
position opened on another container against the same shared account, or a
position opened before NT was even started).

### What the patch does

When `_check_position_discrepancy` reports a difference between cache and
venue for an instrument:

1. Call `_query_position_status_report_for_instrument(instrument_id, clients)`
   to fetch a fresh `PositionStatusReport` (best-effort across all
   registered clients).
2. If a report comes back: log a `Yellow` warning
   ("Attempting native position repair / native cache adoption ..."), call
   `self.reconcile_execution_report(native_report)` to adopt the position
   into cache, then re-check `_check_position_discrepancy`.
3. If the discrepancy resolves, pop the retry counter and `continue`. If it
   persists, fall through to the legacy missing-fill replay with
   `venue_report` set to the native report (better-quality input for the
   replay path).

The two branches are nearly identical (one in each of the two
`_process_…_discrepancies` functions); the helper deduplicates the actual
client-fanout-and-collect logic.

### Why the patch exists

Two operational needs:

1. **Post-restart own-position recovery.** If `save_state` doesn't capture a
   recently-opened position, NT cache is empty after restart. Without this
   patch, the venue position would only be discovered via order-history
   replay — which often fails because the order is older than NT's replay
   window or the broker has GC'd the order detail. Native-report adoption
   directly trusts the venue's current snapshot and reconstructs cache from
   it. This is what makes AT-V11 self-heal after a restart in the
   post-log-truth architecture.
2. **General drift remediation.** Tiny qty rounding differences, exchange
   timestamp drift, partial event delivery — all benefit from a fresh
   authoritative venue snapshot rather than an order-history walk.

### Side effect: cross-strategy phantom adoption (2026-05-01 incident)

When multiple strategy containers share one venue account, this patch is
the path by which a position opened by container A gets adopted into
container B's cache. The 2026-05-01 DOGE-PERP scenario:

1. AT_V11 opens DOGE-PERP on the shared futures account.
2. ~30s later, S1_VD's periodic `_check_positions_consistency` fires.
3. `_process_venue_reported_positions` sees venue has DOGE-PERP, cache
   doesn't → discrepancy.
4. Calls `_query_position_status_report_for_instrument` → gets the venue
   report → calls `self.reconcile_execution_report(native_report)` →
   adopts DOGE-PERP into S1_VD's cache with NETTING-default
   `nt_position_id` `DOGEUSDT-PERP.BINANCE-LONG`.

The leak is real, but reverting this patch would also break (1) above. The
correct architectural response is to filter at the bridge (L3) and at the
central close API (L4), not to gate the venue-rediscovery path. See
[`docs/RECONCILIATION_ARCHITECTURE.md §13`](../docs/_archive/RECONCILIATION_ARCHITECTURE.md).

### Forward-port plan

If upstream adds an analogous native-report adoption helper, retire this
patch in lockstep. Otherwise carry it indefinitely — it is structurally
necessary for NT-V3's recovery semantics.

### Test coverage

Indirect: `tests/test_shared_reconciliation_regressions.py` covers the
end-to-end log-truth filter behaviour that wraps this patch. The patch
itself is exercised by NT-core's own test suite (post-canonicalize wheel
path).

### Audit trail

- 2026-04-29: introduced as part of `9301bb8` release-wheel canonicalization.
- 2026-05-01: identified as cross-strategy leak vector; retained per
  log-truth architecture decision; documented retroactively in this entry.
- 2026-05-01: additional minimal change to
  `_query_position_status_report_for_instrument` — scope returned report
  by the originating client's `account_id`. Prevents another account's
  `PositionStatusReport` from leaking into this client's reconciliation
  path on multi-account NT setups (only `instrument_id` was checked
  before).
- 2026-05-01 (CodeRabbit batch 5 follow-up): account-scoping deepened to
  document the `(InstrumentId, AccountId)` invariant end-to-end.
  Verification of the caller chain
  (`_check_positions_consistency` → `_process_cached_position_discrepancies`
  / `_process_venue_reported_positions` → `_check_position_discrepancy`)
  found that downstream maps (`positions_by_instrument`,
  `venue_positions`, `_position_recon_retries`,
  `_position_local_activity_ns`) and helper signatures are still keyed
  by `instrument_id` alone. Today each live container runs a single
  execution client (one `account_id`), so the collision case is
  theoretical and a structural re-key would touch ~6 functions plus
  retry-tracking state at lines 1845/2562+ (scenario (c) territory in
  the audit prompt). Applied: a docstring on
  `_check_positions_consistency` + comment on
  `_query_position_status_report_for_instrument` recording the
  invariant, plus a `TODO(NT-V3 §03)` flagging the widen-the-key work
  for the day a single engine hosts clients on different accounts. No
  behavioural change in this entry.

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
- commit `66768a4` (2026-05-01) — stablecoin base-currency filter at the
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

**Root-cause fix shipped (2026-05-01, commit `66768a4`).** Stablecoin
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

Commit `66768a4` (`fix(spot-adapter): filter stablecoin base
currencies at root (WS-3 P1 prep α)`) extends the patch by filtering
stablecoin base currencies at the adapter level, before they ever
become candidate instruments or wallet entries:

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
- ~~WS-3 Phase 5+ delivers a balance-delta-based reconciler that does not
  depend on `PositionStatusReport`s for spot.~~ **No longer on roadmap
  (2026-05-03)**: the original WS-3 Phase 5 was "stop bridge live_trades
  writes" under the abandoned CachePostgresAdapter plan. Under the
  Option E end-state (bridge stays permanently), the bridge keeps
  filtering stablecoins via `_STABLECOIN_LOGICAL_SYMBOLS`; this patch's
  adapter-side filter remains permanent belt-and-suspenders defence.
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
      `strategy_actor/shared/nui_bridge_actor.py` (NT-V3 internal path;
      the equivalent file in the sibling `Nautilus_Strategies` repo is
      `strategies/shared/nui_bridge_actor.py` and must match) includes
      every quote/cash asset the user trades against (currently: USDC,
      USDT, USDTUSD, BUSD, FDUSD, DAI, TUSD).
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


---

## 04 · CachePostgresAdapter init retry + structured drop log (APPLIED)

### Status

**APPLIED 2026-05-02.** Two HIGH-severity bugs (B-4, B-5) in NT-core's CachePostgresAdapter Rust source surfaced by audit-2026-05-02 while preparing WS-3 Phase 1. Compile-verified through the full toolchain: `cargo check -p nautilus-infrastructure` clean in 14.56 s; `cargo build -p nautilus-pyo3 --release --features postgres` clean in 17 min 55 s, exit 0. Runtime smoke deferred to actual Phase 1 canary deploy (runbook §"Phase 1 deploy checklist" T+0 boot verification = real-world stop-PG-then-start-strategy smoke; rollback per runbook §"Rollback procedure" if any acceptance criterion fails). Deeper retry-with-backoff (Tier 3 in the audit) is deferred to Phase 4 prep — see "Why we're not patching B-4 root cause now" in `docs/WS3_PHASE1_RUNBOOK.md` §"Known bugs catalog".

### Files

- `nautilus_core/crates/infrastructure/src/sql/cache.rs` — modify `process_commands` init (line 119) and `drain_buffer` error path (line ~1019)
  Total LOC delta: ~35 lines (Tier 1 ~12 LOC + Tier 2 ~20 LOC + 2 helper fns).

### Rationale (audit-verified bugs being fixed)

**B-5 — `process_commands` panic on init (HIGH)**

Original at `cache.rs:119`:
```rust
let pool = connect_pg(pg_connect_options).await.unwrap();
```

If postgres isn't ready when the strategy boots (race against `docker compose depends_on: condition: service_healthy`), the worker tokio task panics. The `tx` mpsc channel in `PostgresCacheDatabase` remains alive, accepting messages forever, but no consumer drains them. Strategy keeps running but every cache→PG write disappears into the void. **Silent data drift with no error signal.**

**B-4 — `drain_buffer` log-and-drop on errors (HIGH observability deficit)**

Original at `cache.rs:1019` (sole error handler in the entire 30-arm match block):
```rust
if let Err(e) = result {
    log::error!("Error on query: {e:?}");
}
```

Every database error — connection lost, FK violation, schema mismatch, anything — logs vaguely and drops the message. No retry, no re-queue, no structured error code. **The bridge actor's F-13 reconnect doesn't apply here**; this is an entirely different code path.

For Phase 1-3 dual-write, the bridge keeps `live_trades` correct from cache, so this is drift not data loss — but it's invisible until Q1 parity check sees the divergence at the next 6-hour sample. We want a louder signal so the operator knows immediately.

### What the patch does

**Tier 1 — replace init `.unwrap()` with bounded retry**

```rust
// PATCH 04: bounded retry on init connect (5 × 2s = 10s ceiling).
let pool = match {
    let mut attempts = 0;
    loop {
        match connect_pg(pg_connect_options.clone()).await {
            Ok(p) => break Ok(p),
            Err(e) if attempts < 5 => {
                log::warn!(
                    "process_commands init connect failed (attempt {}/5): {e:?}; retrying in 2s",
                    attempts + 1
                );
                tokio::time::sleep(Duration::from_secs(2)).await;
                attempts += 1;
            }
            Err(e) => break Err(e),
        }
    }
} {
    Ok(p) => p,
    Err(e) => {
        log::error!(
            "FATAL CACHEPG_INIT_FAILED after 5 retries: {e:?}; channel will be unconsumed"
        );
        return; // exit task cleanly; senders see SendError on next .send()
    }
};
```

**Tier 2 — structured drop-log line + cmd-type label**

Add two helpers above `drain_buffer`:
```rust
fn cmd_type_str(cmd: &DatabaseQuery) -> &'static str {
    match cmd {
        DatabaseQuery::Close => "Close",
        DatabaseQuery::Add(_, _) => "Add",
        DatabaseQuery::AddCurrency(_) => "AddCurrency",
        DatabaseQuery::AddInstrument(_) => "AddInstrument",
        DatabaseQuery::AddOrder(_, _, _) => "AddOrder",
        DatabaseQuery::AddOrderSnapshot(_) => "AddOrderSnapshot",
        DatabaseQuery::AddPositionSnapshot(_) => "AddPositionSnapshot",
        DatabaseQuery::AddAccount(_, _) => "AddAccount",
        DatabaseQuery::AddSignal(_) => "AddSignal",
        DatabaseQuery::AddCustom(_) => "AddCustom",
        DatabaseQuery::AddQuote(_) => "AddQuote",
        DatabaseQuery::AddTrade(_) => "AddTrade",
        DatabaseQuery::AddBar(_) => "AddBar",
        DatabaseQuery::UpdateOrder(_) => "UpdateOrder",
    }
}

fn sqlx_pgcode(e: &anyhow::Error) -> Option<String> {
    e.downcast_ref::<sqlx::Error>().and_then(|sql_err| {
        if let sqlx::Error::Database(db_err) = sql_err {
            db_err.code().map(|c| c.to_string())
        } else {
            None
        }
    })
}
```

Refactor the `for cmd in buffer.drain(..)` loop to capture `cmd_type` BEFORE the move-consuming match:
```rust
for cmd in buffer.drain(..) {
    let cmd_type = cmd_type_str(&cmd);
    let result: anyhow::Result<()> = match cmd {
        // ... existing 30+ match arms unchanged ...
    };

    if let Err(e) = result {
        log::error!(
            "CACHEPG_DROP_QUERY type={} pgcode={:?} msg={:?}",
            cmd_type, sqlx_pgcode(&e), e
        );
    }
}
```

The `CACHEPG_DROP_QUERY` token is intended to be greppable by `nt-v3-telegram-relay`'s log scraper; any occurrence triggers a Telegram alert.

### What the patch does NOT do (deferred)

- **No retry-with-backoff inside drain_buffer** (Tier 3). ~~Deferred to Phase 4 prep where bridge cuts reads to NT-core canonical and drift becomes user-visible.~~ **2026-05-03 — irrelevant**: under Option E (`WS3_OPTION_E_PLAN.md` §0), Phase 4 (read-consumer migration) is cancelled; CDC translator owns the canonical-schema write path entirely, not `CachePostgresAdapter`. This whole patch (Tiers 1+2+3) is **APPLIED but UNUSED** under Option E — kept in the tree only as a reference if `CachePostgresAdapter` is ever revisited. Tier 3 retry-with-backoff is no longer scheduled; if `cache=postgres` is reactivated in the future (Option E Phase 6 was also cancelled), revisit then.
- **No fix for B-1/B-2/B-3** (inverted `if config:` + `connect()` no-args). LOW severity; defaults work; deferred until cache config tuning is needed (likely Phase 2+).

### Forward-port plan when NT-core is upgraded

When `nautilus_core/` is bumped beyond `v1.224.0`:
1. `git diff v1.224.0:nautilus_core/crates/infrastructure/src/sql/cache.rs nautilus_core/crates/infrastructure/src/sql/cache.rs` — confirm hunks at `process_commands` line ~119 and `drain_buffer` line ~1019 still apply.
2. If upstream has fixed B-5 (init retry) — drop our Tier 1.
3. If upstream has added structured logging / classification — adapt our Tier 2 to match upstream's pattern.
4. If upstream has added retry-with-backoff (Tier 3 equivalent) — drop our patch entirely.
5. If conflicts: re-apply manually; lint via `scripts/validate-storage-predicates.sh` post-rebuild.

### Verification (pre-promote-to-APPLIED)

- [ ] `cargo build --workspace --release` passes
- [ ] Unit test (if present) for `process_commands` init retry (likely needs new test under `crates/infrastructure/tests/`)
- [ ] Smoke test: stop nt-v3-postgres → start ns4dca-ctl → confirm log shows 5 retry attempts NOT panic; start postgres → confirm worker recovers
- [ ] Smoke test: kill PG mid-write → confirm `CACHEPG_DROP_QUERY` line appears in strategy log; confirm Telegram alert fires
- [ ] Update `scripts/validate-storage-predicates.sh` if any new patch-04-related strings need to lint-check (probably no)
- [ ] Bump status from PROPOSED to APPLIED in this section after smoke tests pass


---

## 05 · Kernel dispatch for `cache.database.type == "postgres"` (OBSOLETE — REVERTED)

### Status

**REVERTED 2026-05-02 (same day as APPLIED).** The patch worked exactly as designed — `CachePostgresAdapter: READY` appeared in the strategy log on canary boot smoke at 19:09 UTC — but the immediate next call (`Cache.cache_instruments()` → `adapter.load_instruments()`) hit a deeper architectural gap: pristine v1.224.0 `CachePostgresAdapter` overrides only 15 of 41 abstract methods on `CacheDatabaseFacade`. Strategy entered restart-loop. Forensic audit confirmed upstream v1.225.0 and v1.226.0 ship a byte-identical adapter (no fix on upstream's roadmap visible to us).

**Architectural pivot 2026-05-02**: switched to Option E — use NT-core's complete, kernel-wired `RedisMessageBusDatabase` (`type: redis`) as a publish channel and consume events out-of-process via a CDC translator service. See [`docs/WS3_OPTION_E_PLAN.md`](../docs/WS3_OPTION_E_PLAN.md). Patch 05 is no longer needed — kernel doesn't need to dispatch `cache.database.type: postgres` if we're not using the postgres cache backing at all. The kernel.py hunk has been reverted; this section is preserved for historical context and as a reference if Patch 06 (complete CachePostgresAdapter ourselves) is ever revisited.

**Original APPLIED 2026-05-02 (now reverted)**: Single-line dispatch branch. Compile-check clean; syntax-only change to a Python file (no Rust rebuild required — the kernel is pure Python). Was required for the original WS-3 Phase 1 canary deploy: pristine `v1.224.0` `kernel.py` only accepts `type: "redis"` and raises `ValueError` for anything else, even though `CachePostgresAdapter` ships in the same codebase. Audit-2026-05-02 (4 rounds) and CodeRabbit review (5 rounds on PR #2) didn't catch this gap because both audits focused on `cache/adapter.py` and the Rust-side `cache.rs` / `pg.rs` — the kernel's boot-time dispatch was outside the lens.

### Files

- `nautilus_core/nautilus_trader/system/kernel.py` — add `elif config.cache.database.type == "postgres":` branch after the existing `redis` branch (~10 LOC including the import + comment).

### Rationale

Pre-Patch-05 `kernel.py` (around line 320):

```python
elif config.cache.database.type == "redis":
    cache_db = CacheDatabaseAdapter(...)
else:
    raise ValueError(f"Unrecognized ... was '{config.cache.database.type}'. "
                     "The only database type currently supported is 'redis'...")
```

`CachePostgresAdapter` is defined at `nautilus_trader/cache/adapter.py:58` but the only callers in pristine NT-core are its own integration test file. Nothing in the kernel boot path constructs it, so any strategy YAML that says `cache.database.type: postgres` crashes at `_NautilusKernel.__init__` with the ValueError above before any trade-engine code runs.

Patches 01–04 do not address this:
- **01** synthesises `PositionStatusReport` from spot wallet (reconciliation path, not boot path).
- **03** rewires `LiveExecutionEngine` native-report adoption (execution path).
- **04** fixes `process_commands` init retry + `drain_buffer` observability (these run only AFTER `CachePostgresAdapter` is instantiated — patch 05 is the prerequisite that makes patch 04's Rust-side defenses reachable).

### What the patch does

Adds a `postgres` branch to the cache-database dispatch:

```python
elif config.cache.database.type == "postgres":
    # NT-V3 PATCH 05 (WS-3 Phase 1): wire CachePostgresAdapter into the
    # kernel boot dispatch. The adapter calls
    # `PostgresCacheDatabase.connect()` which reads the
    # POSTGRES_{HOST,PORT,USERNAME,PASSWORD,DATABASE} env vars at
    # connection time (see
    # `crates/infrastructure/src/sql/pg.rs:148-170`).
    from nautilus_trader.cache.adapter import CachePostgresAdapter

    cache_db = CachePostgresAdapter(config=config.cache)
```

Plus a small update to the trailing `else: raise ValueError(...)` to mention both supported types in the error message.

### Why this is safe

- **Boot-only code path** — runs once per container start. No effect on hot-path execution.
- **Opt-in by YAML** — only strategies whose `cache.database.type` is set to `postgres` use it. The other 3 strategy containers in this fleet (`s1-vd`, `s1-vd-v12-bidir`, `at-v11-ho`) have no `cache.database` block and fall into the `cache_db = None` branch, exactly as before.
- **Reversible by config** — to roll back, remove the YAML stanza and restart the container. No state-migration concerns.
- **Reversible by patch** — `git revert` of the kernel hunk + image rebuild restores the pre-patch behaviour. No side effects on already-written canonical PG tables (those rows just become unmaintained until either the patch comes back or another writer steps in).

### Production impact

- **Positive**: unblocks WS-3 Phase 1 canary on `nt-v3-ns4dca-ctl` and the entire WS-3 phase plan that follows.
- **Negative**: `CachePostgresAdapter` carries the deferred B-1/B-2/B-3 LOW-severity bugs documented in patch 04. None of them affect Phase 1 because we use the default `CacheConfig` and rely on env vars for connection.

### Forward-port plan when NT-core is upgraded

When `nautilus_core/` is bumped beyond `v1.224.0`:

1. `git diff v1.224.0:nautilus_core/nautilus_trader/system/kernel.py nautilus_core/nautilus_trader/system/kernel.py` — check whether upstream has added a `postgres` dispatch branch.
2. If upstream branch is present and equivalent — drop our patch entirely.
3. If upstream branch differs — adapt our hunk to match upstream's pattern; `CachePostgresAdapter(config=config.cache)` constructor signature is unlikely to change (it's been stable since the class was added).
4. If upstream rejected the postgres dispatch concept entirely — file it as known-divergence in the next-version PATCHES.md and keep ours.

### Verification

- [x] `python3 -m py_compile nautilus_core/nautilus_trader/system/kernel.py` — clean
- [x] Boot smoke 2026-05-02 19:09 UTC: kernel branch fires, `CachePostgresAdapter: READY` line in strategy log, no ValueError. **Patch 05 itself is verified working.**
- [ ] Row-count smoke: BLOCKED by the gap below. `Cache.cache_instruments()` calls `load_instruments` (plural) on the adapter, which is unimplemented in pristine v1.224.0 — strategy restart-loops with `NotImplementedError: method 'load_instruments' must be implemented in the subclass`.
- [x] Rollback drill 2026-05-02 19:10 UTC: removed `cache.database` block from `ns4dca_ctl_nt_config.yaml`, force-recreated canary, strategy booted cleanly with `has_cache_backing=False`. 7 open `live_trades` positions for ns4dca-ctl preserved. No data loss.

### Forward-blocker for Phase 1 deploy: Patch 06+ scope (HISTORICAL — superseded 2026-05-02 by Option E)

> **Status update 2026-05-03**: This subsection is preserved for historical context. Patch 06 is **not on the roadmap**. The original CachePostgresAdapter approach was abandoned after the 2026-05-02 boot smoke; Option E (Redis MessageBus + out-of-process CDC translator) is the active and now-shipped (Phase 5 fleet-wide rollout in `[3.1.14]`) end-state. See [`docs/WS3_OPTION_E_PLAN.md`](../docs/WS3_OPTION_E_PLAN.md) §0. Patch 06 will only be revisited if Option E hits a fundamental blocker (none observed across Phases 1-5 fleet rollout).


Patch 05 wires the kernel correctly. The runner-side change (`Nautilus_Strategies/strategies/run.py` `_build_cache_config()`) reads the YAML stanza correctly. NT-core's `CachePostgresAdapter` constructor + Rust-side `PostgresCacheDatabase.connect()` work. The gap is in the Python-side adapter's method coverage.

`nautilus_trader/cache/adapter.py:CachePostgresAdapter` extends `CacheDatabaseFacade` but only implements:

- `dispose()`, `flush()`, `load()`
- `load_currency(code)`, `load_instrument(instrument_id)`  ← **singular**
- (`add_*` / `update_*` / `delete_*` likely missing too — not yet inspected)

The parent `CacheDatabaseFacade` declares many more `load_*` methods that boot calls during `Cache.cache_*()`:

- `load_instruments()` ← **plural; this is what crashed the canary**
- `load_orders()`, `load_positions()`, `load_synthetics()`
- `load_actor()`, `load_strategy()`, `load_account()`

…and the symmetric write methods (`add_order`, `update_position`, `delete_account`, etc.) — none of which were exercised by the boot since boot stopped at the first plural-`load`.

**Patch 06 scope (estimate)**: implement the missing methods on `CachePostgresAdapter`, each delegating to a corresponding Rust-side `PostgresCacheDatabase.load_*()` / `add_*()` / etc. call. If the Rust side already has these exposed via pyo3: Patch 06 is purely Python (~50 LOC, ~1 day). If the Rust side is also missing the implementations: Patch 06 expands into the Rust crate (`crates/infrastructure/src/sql/cache.rs` + binding via `pyo3`), cargo rebuild required, several days of work.

**Recommendation before scoping Patch 06**: targeted audit of `nautilus_pyo3.PostgresCacheDatabase` to enumerate which `load_*` / `add_*` / `update_*` / `delete_*` methods are present on the Rust side. The Python adapter is then either a thin wrapper (best case) or needs Rust-side build-out (worst case).

**Phase 1 status**: deploy gated on Patch 06. Schema is applied, Patch 05 is in main, runner reads YAML correctly, kernel dispatch works — these are all permanent gains. The YAML stanza in `ns4dca_ctl_nt_config.yaml` is commented out with a forward-marker until Patch 06 lands.
