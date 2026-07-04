# Layer 2 — Open-position reconciliation against venue truth

Status: DESIGN (Option A approved in principle 2026-07-04; implementation pending 2×2).
Owner: reconciliation / bridge. Related: Layer 1 (`cache_verified` stamp, PRs NS#73 / NTV3#116),
P7-J dynamic-universe external_order_claims, Phase G sub-account isolation (G-LD-1).

---

## 1. Problem

On the shared Binance futures account, a strategy's OPEN positions are frequently invisible to the
bridge's strategy-filtered cache view, so reconciliation cannot positively verify them against venue
truth. They sit in "orphan-awaiting-close" limbo, protected only by the durable orphan-close
venue-flat gate. Root cause chain (confirmed live on S8, 2026-07-04):

1. **Two PositionId formats.** Strategy mints `S8-ELLIOT-WLDUSDT-PERP-1-LONG`
   (`strategies/shared/position_id.py::build_hedging_position_id`). NT-core reconciliation, having no
   originating local order after a restart, synthesizes `WLDUSDT-PERP.BINANCE-LONG` from
   (symbol, side) — Binance provides no position id (`nui/sdk/venue_binance.py` parses only
   `positionAmt`/direction).
2. **Ownership set to `EXTERNAL`.** A venue position with no matching order claim is tagged
   `StrategyId("EXTERNAL")` (NT-core `execution_engine.py`), because
   `get_external_order_claim(<symbol>)` returns None. It returns None because the strategy runs a
   **dynamic universe** (`universe: []`, symbols discovered at runtime) and the runner's static
   `external_order_claims` cannot enumerate them — the unfixed **P7-J** problem.
3. **Bridge filter misses them.** `cache.positions_open(strategy_id=<S8>)` returns empty (positions
   are `EXTERNAL`, not S8) → `_project_cache_to_pg` "admit-set empty" → the rows fall through to the
   orphan-close path instead of being verified.

Layer 1's `cache_verified` stamp never fires for these (`verified=0` observed live) because they
never enter the clean-match branch.

## 2. The hard constraint — commingled account (READ THIS FIRST)

**Binance nets positions per (symbol, side) at the ACCOUNT level, with no id and no owner.** If S8
and S4 both hold BCH LONG, Binance shows ONE position `BCHUSDT LONG <sum>`. Per-strategy
attribution is **destroyed at the venue** and cannot be recovered from `positionRisk`.

Consequences that shape the design:
- **Attribution is a LEDGER property, not a venue property.** The strategy prefix
  (`S8-ELLIOT-…` on PositionIds; the strategy tag on `clientOrderId`) survives OUTBOUND only. It
  cannot be read back from venue positions. So per-strategy ownership must come from PG
  `live_trades` (built from tagged fills) — never inferred from the venue position view.
- **A single strategy's bridge cannot see the full aggregate.** S8's `NUIBridgeActor` sees S8's PG
  rows + S8's cache + the venue's account-level aggregate. It does NOT see S4's PG rows. So it
  cannot compute `Σ(all strategies' BCH-LONG) == venue BCH-LONG` on its own.
- Therefore, on a shared account, **exact per-strategy venue reconciliation is impossible.** The
  honest ceiling is *venue-presence* verification (below). The exact fix is Phase G (§5).

## 3. Option A — per-strategy venue-presence verification (bridge-only, low risk)

Goal: stop treating venue-backed open rows as orphans, and give them a positive
verified-against-venue signal, WITHOUT overwriting prefixes and WITHOUT needing cross-strategy data.

Logic, inside the bridge reconciliation cycle, BEFORE the orphan-close pass:
- For each PG-open row owned by this strategy that is absent from the strategy-filtered cache
  (i.e. would fall to orphan-close), consult the **native venue position report** for its
  `(symbol, side)`:
  - If the venue reports a position for `(symbol, side)` whose |qty| ≥ this row's qty →
    the row is **venue-present**. Stamp `recon_status='venue_present'` (or `confirmed`) +
    `recon_ts`, and **exclude it from the orphan-close pass this cycle**. Preserve its
    `nt_position_id` (the S8-prefixed id) — do NOT overwrite with the synthesized venue id.
  - If the venue reports FLAT for `(symbol, side)` → genuine orphan → the existing durable
    orphan-close (venue-flat gated) handles it unchanged.
- Never CLOSE based on this path (positive-only). Closes remain governed by the venue-flat gate,
  so the change cannot orphan a live position.

Why `|qty| ≥ row qty` (not `==`): with multiple strategies sharing `(symbol, side)`, the venue
aggregate is ≥ any single strategy's share. `≥` proves "the venue holds at least what this row
claims" — a sound *not-a-ghost* signal. It does NOT prove the row's qty is exactly right when the
symbol is shared; that requires the aggregate view (Phase G / §6 optional).

Blast radius: bridge only (`nui_bridge_actor.py` reconciliation cycle), ~150–200 LoC. No NT-core
changes. No schema change (`recon_status` is free-form; UI maps the new value like Layer 1).

Safety properties:
- Positive-only (never closes) → cannot orphan a live position.
- Preserves prefixes → no cross-strategy id collision.
- Consumes the native venue report already fetched each cycle → no extra Binance load.
- New `recon_status` value must be kept OUT of the kill-switch NULL-pnl denylist (same invariant
  Layer 1 pinned).

New failure mode to guard in the 2×2: a swallowed `-1003`/stale venue report could make a row look
venue-present when the venue is actually flat → we must only trust a FRESH report (reuse the
existing per-instrument freshness gate the durable orphan-close already uses), never a stale one.
This is the exact `feedback_nt_core_recon_swallows_venue_errors` hazard.

## 4. What Option A does and does NOT deliver

Delivers: open rows that are genuinely backed by a venue position get a positive
`venue_present` stamp (no more permanent "pending"), and stop cycling through orphan-close limbo.

Does NOT deliver (shared-account ceiling): exact per-strategy quantity reconciliation when several
strategies share a `(symbol, side)`. That is structurally impossible without per-strategy venue
separation → Phase G.

## 5. Phase G — the structural fix (FUTURE CONSIDERATION)

**Give each strategy its own Binance sub-account** (Phase G subaccount isolation, G-LD-1 — already
on the roadmap: node-per-account + WS-primary recon). Effect:

| | Shared account (today) | Sub-account per strategy (Phase G) |
|---|---|---|
| Venue position view | aggregate `(symbol, side)`, no owner | per-strategy, separated |
| Attribution source | PG ledger (prefixed fills) | the venue itself |
| Recon model | venue-presence (§3); exact needs aggregate | clean 1:1 per position |
| Same-coin collision across strategies | real; handled by prefix + presence | impossible (different accounts) |

Under Phase G, the position-id mismatch and the `EXTERNAL` tagging both largely dissolve: a
sub-account holds only one strategy's positions, so `positionRisk` maps 1:1, the synthesized venue
id is unambiguous, and `cache.positions_open(strategy_id=…)` no longer needs the aggregate. Option A
becomes a simple 1:1 confirm (or is unnecessary).

**Recommendation:** ship Option A now as the safe interim (removes the fragility on the shared
account); treat Phase G sub-accounts as the durable fix that makes exact per-strategy venue truth
possible. Also fold the P7-J dynamic `external_order_claims` fix into the Phase G / Phase D track —
it is the NT-core half (correct StrategyId at reconciliation) and is only fully solvable alongside
ownership becoming a real venue property.

## 6. Optional stronger interim (NOT in Option A scope) — aggregate reconciliation

If exact per-strategy verification on the shared account is later wanted before Phase G: compute
`Σ(all strategies' open qty)` per `(symbol, side)` from PG (a global view the MANAGER has, or a
cross-strategy PG query) and compare to the venue aggregate; on match, stamp all contributing rows
verified; on mismatch, alert. This needs a global view a single strategy bridge lacks, so it lives
in the manager, not the per-strategy bridge — larger scope, deferred.

## 7. Implementation plan (Option A)

1. Bridge: add the venue-presence branch before orphan-close; freshness-gated; positive-only;
   preserve nt_position_id; new `recon_status='venue_present'`.
2. UI: map `venue_present` → plain-English label (e.g. "verified (venue)").
3. Kill-switch: pin `venue_present` OUT of the NULL-pnl denylist (regression test).
4. Tests: behavioral (mock venue report present/flat/stale) + DB-backed precedence, mirroring the
   Layer 1 pattern.
5. Full 2×2 (2 code review + 2 adversarial), operator checkpoint, then deploy on the live branches
   + sequential fleet-restart, DoD = live query showing `venue_present` on real backed rows.
