# Phase 4 Task 4.4: Fixed-Capital Strategy Entry Integration Plan

> **Execution rule:** Work in the two existing integration worktrees. For every
> production change, first run an exact behavioral RED, implement only the
> smallest contract-closing change, run focused GREEN, then run the named
> regression boundary. Commit each independently reviewable unit. Runtime,
> signed Binance reads, schema application and deployment remain prohibited
> until Tasks 4.4-4.6 and the separate live gate are complete.

**Goal:** Wire the reviewed revision-016 and Task 4.3 SDK/core capabilities into
the real S3/S4/S5/S6/S8/S11 sizing, submission, fill, restart and risk-config
paths while preserving exact off-mode behavior, diagnostic-only observe mode,
protective exits, generic Nautilus semantics and one shared Binance signer.

**Authoritative starting heads:** NT-V3
`9ebb7896d43d3030b311fee93e442bd90b2fd230`; Strategies
`3a034436884db407f62af83e54dc001cbe8908cd`.

**Non-goals:** runtime reset or migration, allocation activation, deployment,
operator overlay edits, Phase 4 manager/NUI work, Phase 5 compounding, generic
Order/Portfolio/cache/event schema changes, a second database client, a second
Binance signer, inferred venue truth, or an invented Phase 6 objective.

## Frozen contract decisions

1. The one entry sequence is:

   ```text
   existing signal and legacy raw sizing
     -> fixed-capital basis substitution in demo/live non-off modes
     -> existing instrument quantity floor
     -> immutable ENTRY_INTENT commit
     -> observe evaluation OR enforce reservation commit
     -> enforce symbol-risk lease/read-or-mutate/readback
     -> claim activation + SUBMITTING commit
     -> register pending route metadata
     -> Strategy.submit_order(params={"accounting": exact envelope})
     -> SUBMITTED / DENIED / fill lifecycle
   ```

   No strategy may hand-build an authorization envelope. It is derived from
   one typed shared authorization object whose opaque fields come directly from
   the SDK/database result.

2. `fixed_capital_basis` is exactly `opening_allocation +
   approved_capital_transfers`. It replaces only the legacy live/demo equity
   authority fed into each existing sizing formula. It does not replace signal,
   slot, fraction, leverage, stop, instrument-step or minimum-notional logic.
   `realized_wallet` is reporting/admission evidence; positive realized PnL
   never enlarges the Phase 4 sizing basis. Revision-016 `max_deployable` remains
   the hard central ceiling and already assigns signed pool downside
   conservatively; positive uPnL never authorizes more capital.

3. Off mode returns before snapshot reads, Decimal conversion, intent writes,
   reservation calls, route registry changes, `params` creation or risk-config
   fencing. Existing order quantities, calls, state mutation and submit order
   remain exact. Observe commits one immutable intent, evaluates once, submits
   the original floored quantity, creates no reservation/claim/lease rows and
   never blocks the existing submission. Enforce is fail closed and submits
   only the database-approved Decimal order quantity.

4. The exact Task 4.3 envelope is carried unchanged under
   `SubmitOrder.params["accounting"]`. It includes classification, request and
   lifecycle IDs, approved order units, separately denominated reservation
   requirement, strategy/instance/symbol/position/native-side identity, claim,
   lease/fence, desired leverage/margin and `recovery_required=false`. Futures
   uses LONG/SHORT/BOTH as already declared by the strategy; Spot uses BOTH.
   Native BUY/SELL is authoritative revision-016/SDK output, never re-inferred
   from an opaque response.

5. A local compiled pre-route `OrderDenied` is known-unsubmitted only after its
   immutable `order_events` row is durable and has null venue-order identity.
   Add one narrow strategy-role function which locks the pool/epoch, claim,
   reservation and exact terminal evidence; proves SUBMITTING, matching
   strategy/instrument/client identity, no venue identity, no fill/submit/accept
   evidence, zero committed quantity and no conflicting later event; releases
   only that hold and releases the claim only when the existing all-linked
   projection proves it safe. It is replay-safe and returns the proving event
   ID. Do not grant generic `release_strategy_reservation`, final claim release
   or orphan recovery to `strategy_user`.

6. The existing same-process NUI bridge remains the durable order-event writer.
   In enforce mode only, after it successfully persists a DENIED row, it looks
   up the client-order binding from a bounded process-local route registry and
   invokes the narrow SDK capability. A failed cleanup never guesses success:
   the reservation remains blocked for restart replay/recovery. Startup reads
   revision-016 bootstrap rows before execution reconciliation and retries the
   same proven-local-denial capability for eligible SUBMITTING rows.

7. Every OrderFilled slice consumes reservation requirement idempotently before
   the legacy final-slice return. Terminal cancel/expire/reject may reduce only
   a venue-proven remainder. A route attempt without final venue truth remains
   SUBMITTING/SUBMITTED/EXPIRED_BLOCKED and is never locally released.

8. `FuturesRiskClient` remains the sole foreground leverage/margin signer.
   Enforce mode first reads signed configuration. A match makes zero POSTs. A
   mismatch requires the revision-016 lease plus exact ordered mutation plan;
   immediately before each POST it calls the SDK validator for the exact lease,
   generation, owner, symbol, plan, step and immutable target. It reads back
   after mutation. Expiry, drift or partial mutation stops later POSTs and
   leaves recovery-required state. Startup/background/calibration paths,
   especially S6/S8, are read-only in enforce. Off/observe retain their reviewed
   legacy mutation behavior.

9. Protective/forced exits never require entry authorization and never enter
   the reservation pipeline. Their exact Task 4.3 Spot/Hedge/native inventory
   proofs and one-way venue `reduceOnly` handling remain the final boundary.
   Accounting failure must not suppress an exit.

10. S4/S5 entry bookkeeping is applied only after authorization or is restored
    on every refused path. Pending metadata is registered only after durable
    SUBMITTING and before submit. No denied entry leaves ghost strategy state.

## Task 4.4P — Proven local-denial release capability

**NT-V3 files**

- Modify `alembic/versions/016_fixed_capital_reservations.py`
- Modify `scripts/role-separation-grants.sql`
- Modify `nui/sdk/client.py`
- Modify `tests/accounting/test_016_fixed_capital_reservations.py`
- Modify `tests/accounting/test_reservation_concurrency_pg.py`
- Modify `tests/accounting/test_strategy_accounting_client.py`
- Modify `tests/test_p1_05_role_separation_grants.py`

**RED contracts**

- `strategy_user` cannot call generic release/finalize/recovery, but can call
  only `release_proven_unsubmitted_strategy_reservation(uuid)`.
- HELD, SUBMITTED, filled, committed, venue-identified, reconciliation-derived,
  mismatched, missing-DENIED and later-route evidence all reject with zero row
  mutation.
- Exact SUBMITTING plus a durable matching non-reconciliation DENIED event with
  null venue identity releases once; replay returns the same proof identity.
- Shared ACTIVE claims survive a denied reused reservation; an origin claim is
  released only if the existing locked all-linked projection is safe.
- Concurrent DENIED cleanup, submit/fill persistence, expiry and coordinator
  reconciliation serialize under the established pool/epoch lock order.
- The SDK is off/observe no-op, enforce-only, binds returned reservation and
  proof identities, commits once on success and rolls back every malformed or
  denied response.
- Upgrade/downgrade/re-upgrade, current revision-015 semantics, revision 014 and
  init migration 55 remain unchanged.

**Focused RED/GREEN**

```bash
python3 -m pytest -q tests/accounting/test_016_fixed_capital_reservations.py \
  tests/accounting/test_reservation_concurrency_pg.py \
  tests/test_p1_05_role_separation_grants.py \
  -k 'proven_unsubmitted or local_denial'
python3 -m pytest -q tests/accounting/test_strategy_accounting_client.py \
  -k 'proven_unsubmitted or local_denial'
```

**Regression gate**

```bash
python3 -m pytest -q tests/accounting/test_016_fixed_capital_reservations.py \
  tests/accounting/test_capital_transfers_atomic.py \
  tests/accounting/test_reservation_concurrency_pg.py \
  tests/accounting/test_capital_adjustment_api.py \
  tests/test_p1_05_role_separation_grants.py
python3 -m pytest -q tests/accounting/test_011_accounting_observation.py \
  tests/accounting/test_012_accounting_journal.py \
  tests/accounting/test_013_accounting_transfer_event_type.py \
  tests/accounting/test_014_strategy_accounting.py \
  tests/accounting/test_015_nui_pnl_misattribution.py \
  tests/accounting/test_016_fixed_capital_reservations.py
```

Commit `feat(accounting): release proven local entry denials`, then complete
specification and quality/security review before Strategies code consumes it.

## Task 4.4A — Shared fixed-capital authorization pipeline

**Strategies files**

- Modify `strategies/shared/strategy_capital.py`
- Modify `strategies/shared/order_sizing.py`
- Create `tests/test_fixed_capital_authorization.py`
- Extend `tests/test_strategy_accounting_entry_paths.py`
- Extend `tests/test_order_sizing.py`
- Extend `tests/test_strategy_accounting_runner.py`

**RED contracts**

- The runtime configuration includes immutable reservation mode while retaining
  existing accounting-mode behavior.
- Exact SDK Decimal snapshot fields produce fixed basis, realized wallet,
  held/committed, physical headroom and max deployable without float conversion.
  Missing, stale, null or malformed authority is diagnostic in observe and
  blocking in enforce. Off never reads it.
- A Decimal-only sizing helper substitutes fixed basis into an existing
  multiplier, then floors through the existing instrument filters without ever
  rounding up. Legacy float helper behavior remains byte-for-behavior in off.
- One shared `prepare_fixed_capital_entry` records the immutable ENTRY_INTENT
  before evaluate/reserve, returns original quantity in observe, exact approved
  quantity in enforce, and refuses enforce if intent persistence failed.
- The typed result creates the exact Futures or Spot Task 4.3 envelope only
  after lease/readback and SUBMITTING activation. No caller can supply opaque
  reservation/claim/lease IDs.
- Route bindings are bounded by live nonterminal client-order IDs, reject
  cross-strategy replacement and clear on terminal/restart resolution without
  logging opaque IDs.

**Focused RED/GREEN**

```bash
python3 -m pytest -q tests/test_fixed_capital_authorization.py \
  tests/test_strategy_accounting_entry_paths.py tests/test_order_sizing.py \
  tests/test_strategy_accounting_runner.py tests/test_strategy_capital_config.py
```

Commit `feat(accounting): prepare fixed capital entries`, then complete
specification and quality/security review.

## Task 4.4B — Fenced foreground Futures configuration

**Strategies files**

- Modify `strategies/shared/futures_risk.py`
- Modify `tests/test_futures_risk.py`
- Extend S6/S8 risk-regime tests where the real call sites live

**RED contracts**

- Off/observe matching, mutation, retry, timeout and partial-recovery behavior is
  unchanged.
- Enforce background/startup/calibration calls issue signed GET only and zero
  leverage/margin POSTs.
- Enforce foreground match issues zero POSTs and returns exact signed evidence.
- One- and two-step mismatches call SDK validation immediately before each POST,
  in immutable plan order, then exact signed readback. Wrong tuple, value,
  generation, order, expiry or DB failure causes zero later POSTs.
- Expiry/loss between margin and leverage leaves partial mutation explicitly
  recovery-required; no automatic retry or compensating mutation occurs.
- Every Futures entry declares desired configuration. S3/S4/S5 may adopt the
  fresh signed observed value when policy has no explicit override; S6/S8 use
  their explicit targets. The resulting reservation intent and lease plan use
  the same values.

**Focused RED/GREEN**

```bash
python3 -m pytest -q tests/test_futures_risk.py \
  strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_integration.py \
  strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_leverage.py
```

Commit `feat(accounting): fence foreground symbol configuration`, then complete
specification and quality/security review.

## Task 4.4C — Restart, fill and durable local-denial lifecycle

### Task 4.4C prerequisite — exact netting/BOTH ownership

The existing core ownership registry originally had exact LONG/SHORT claims and
an instrument-wide wildcard, but no exact netting/BOTH identity.  Before the
Strategies bootstrap is committed, extend that registry narrowly so a canonical
`{instrument}-BOTH` claim is exact, is resolved only for reports whose native
position identity is absent, and conflicts with wildcard or Hedge-side claims.
This must not change generic order/event models or turn Spot/netting ownership
into an instrument wildcard.  Add compiled-core RED/GREEN coverage for exact
BOTH registration, reconciliation, conflicts and unregister, then make the
runner register every bootstrap row including BOTH.

**NT-V3 prerequisite files**

- Modify `nautilus_core/nautilus_trader/execution/engine.pyx`
- Modify `nautilus_core/nautilus_trader/live/execution_engine.py`
- Extend `nautilus_core/tests/unit_tests/execution/test_engine.py`
- Extend `nautilus_core/tests/unit_tests/live/test_execution_engine.py`

Complete separate specification and quality/security review of this prerequisite
before accepting the Strategies Task 4.4C commit.

**Strategies files**

- Modify `strategies/shared/strategy_capital.py`
- Modify `strategies/shared/nui_bridge_actor.py`
- Modify `strategies/shared/fill_handlers.py`
- Modify only if needed `strategies/shared/services/position_metadata_service.py`
- Modify `strategies/run.py`
- Create `tests/test_capital_reservation_lifecycle.py`
- Extend `tests/test_phase3_fill_funding_evidence.py`
- Extend `strategies/shared/tests/test_fill_handlers.py`
- Extend `tests/test_strategy_accounting_runner.py`

**RED contracts**

- Startup reads bootstrap exactly once per configured pool before execution
  reconciliation and registers every PROVISIONAL/ACTIVE/RELEASING/
  RECOVERY_REQUIRED claim in the existing core ownership registry without
  broadening side or wildcard identity.
- Bootstrap rejects duplicate/cross-strategy/cross-pool/malformed rows and
  leaves execution unavailable in enforce.
- After a durable local DENIED row, the bridge invokes the exact registered
  cleanup once; failure leaves blocked evidence; restart replays the protected
  capability. Venue-identified rejection never uses local-denial cleanup.
- Claim activation/SUBMITTING commits before pending registration and submit.
  A sync compiled denial retains known-unsubmitted cleanup semantics; an adapter
  or transport failure after route remains recovery-blocked.
- Each partial fill calls `consume_strategy_reservation` before the existing
  final-slice gate, using exact venue order/fill identity and a Decimal
  requirement derived from the reservation ratio without float. Replay is
  idempotent. Final fill does not double-consume.
- Cancel/expire/reject reduces only the exact signed/proven remainder; no proof
  leaves the hold blocked. Protective exits are unaffected.

**Focused RED/GREEN**

```bash
python3 -m pytest -q tests/test_capital_reservation_lifecycle.py \
  tests/test_phase3_fill_funding_evidence.py \
  strategies/shared/tests/test_fill_handlers.py \
  tests/test_strategy_accounting_runner.py
```

Commit `feat(accounting): persist reservation order lifecycle`, then complete
specification and quality/security review.

### Task 4.4C completion evidence — 2026-11-11

Status: **complete and review-clean; not deployed**.

- NT-V3 prerequisite and lifecycle support end at
  `5a6f84196d162824b3c7a24615ae9d7d71c70473`.  The independently reviewed
  commits add exact netting/BOTH ownership, protected lifecycle evidence,
  late-route rejection, a full-history lifecycle identity index, and the
  authoritative `pool_id` bootstrap contract required by durable replay.
- Strategies lifecycle integration ends at
  `aaf62cf060da1d971c9bc2bbeefe9388416e3c5a`.  The independently reviewed
  commits preserve exact Decimal fill evidence, serialize protected
  insert/enrichment/consumption, replay exact reconciliation evidence after
  restart, reject malformed or ambiguous bootstrap state, and bind all ready
  pools for one strategy to the same SDK client authority.
- The final canonical Strategies Task 4.4C lane passed 218 tests.  The final
  combined NT revision-016/concurrency/role/SDK boundary passed 270 tests,
  including disposable
  PostgreSQL role and downgrade/re-upgrade coverage.  Frozen revision 014 and
  init migration 55 Git blob hashes remain
  `b0435d02eaaa342c4d9f142be551a86600712fab` and
  `6189002137c9a714b94a6194fdb2e3f0919f03b3` respectively.
- Sequential final specification and quality/security reviews were CLEAN at
  those exact heads.  No runtime database, signed Binance read, container,
  allocation, mode, order, deployment, or live schema action was performed.

Task 4.4D is complete at NT-V3
`c424da3ed3f47896ed6df55ba5c8ff940cc1c359` and Strategies
`ce0fbe1493e8d48c902c8fb8a63047376f696900`.  The next authorized development
checkpoint is Task 4.4E.  Do not begin release integration from a dirty or
different head; reconfirm both exact heads, protected runtime dirt,
images/modes, and the final Task 4.4D lanes first.  The final read-only runtime
audit also observed the externally restarted S8 container described below;
Task 4.4E must adopt or resolve that runtime baseline before any release work.

## Task 4.4D — Six real entry seams

**Strategies files**

- Modify `strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py`
- Modify `strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py`
- Modify `strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py`
- Modify `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py`
- Modify `strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py`
- Modify `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py`
- Extend `tests/test_strategy_accounting_entry_paths.py`
- Extend the existing S4/S5 pending-state and S6/S8/S11 regression tests

**RED contracts for every real method**

- Off executes the historical call/order/state sequence and exact submitted
  quantity with zero accounting I/O.
- Observe writes one intent, evaluates once, uses the original floored quantity,
  carries no enforce envelope and creates no durable Phase 4 row.
- Enforce sizes from exact fixed basis, applies the existing floor, submits only
  approved order units, carries the exact SDK/lease envelope and preserves
  intent -> reserve -> config -> SUBMITTING -> pending -> submit ordering.
- Reservation refusal, stale snapshot, lease failure, config mismatch and
  compiled denial submit no venue entry. S4/S5 restore all pre-submit state.
- Native side, position side, symbol, strategy, client ID and desired config are
  exact for Futures LONG/SHORT/BOTH and Spot BOTH. S11 cannot oversell native
  inventory.
- Every forced/protective exit remains operational with accounting unavailable.

**Focused RED/GREEN**

```bash
python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py \
  strategies/S4/S4_RalliV1_Binance/tests/test_pending_state_registration.py \
  strategies/S5/S5_ElliotV5HO_30m_Binance/tests/test_pending_state_registration.py \
  tests/test_s6_live_stop_regressions.py tests/test_s11_order_cancel_coverage.py \
  strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_integration.py
```

Run the exact reviewed six-path/default-off safety boundary from the Task 4.3
release lane. Commit `feat(accounting): authorize fixed capital at six entry
paths`, then complete specification and quality/security review.

### Task 4.4D completion evidence — 2026-11-17

- Strategies entry integration is committed through
  `ce0fbe1493e8d48c902c8fb8a63047376f696900`.  The chain includes the isolated
  baseline-fixture repair, runner authority binding, all six real entry seams,
  coherent authority reuse, real-path denial/exit coverage, fenced lease
  completion, account-specific envelope/readback propagation, explicit S11
  `EXIT_REDUCE` classification, and exact epoch/version authority binding.
- NT-V3 support is committed through
  `c424da3ed3f47896ed6df55ba5c8ff940cc1c359`.  Revision 016 and the SDK now
  complete exact strategy-owned Futures leases before activation, reject
  same-epoch and cross-epoch authority drift without residue, and re-resolve
  the ACTIVE epoch after the advisory lock.  The final Binance boundary uses
  account-specific Spot/Futures evidence and integer timestamp ordering.
- Final fresh verification passed: disposable-PostgreSQL concurrency `79`,
  revision-016/downgrade/capital-adjustment/role `59`, targeted cross-epoch
  `36`, Strategies combined `515`, six-runner Task 4.4D `185`, and the
  current-source compiled Spot/Futures adapter lane `274 passed, 1 skipped`.
  Parent closeout reran the exact reviewed Task 4.4D lane (`133 passed`), the
  canonical Task 4.4C lane (`226 passed`), and focused final NT authority tests
  (`3 passed`).
- Fresh sequential specification and quality/security reviews were CLEAN at
  those code heads.  The Strategies worktree was clean; NT-V3 retained only
  the previously recorded untracked forensic/test-result artifacts.  All
  disposable test containers were removed.
- Immutable Git blob hashes remain rev014
  `b0435d02eaaa342c4d9f142be551a86600712fab`, rev015
  `55e67a3b1e922aabbbf3a40d936082865d82e029`, init55
  `6189002137c9a714b94a6194fdb2e3f0919f03b3`, and init55a
  `8e450f4eec5c9b5f23a11cc5b4324676629c7a03`.
- No live database, signed Binance read, container restart, allocation, mode,
  order, deployment, or Task 4.4E action occurred.  Runtime worktrees and their
  unrelated dirty state were preserved.
- The final read-only runtime audit found one operational drift event not
  caused by this task: `nt-v3-s8-elliotv5ho-5m` had advanced from restart count
  171 to 172 and started at `2026-11-17T08:17:41.912292405Z`, while retaining
  image `sha256:3fdcf7ab80359cb51f319524646c696017ccf022e482b33bed355416e8446925`.
  Logs immediately before the restart ended with a healthy regime heartbeat;
  the new process passed `DECISION=ALLOW_START`, restored its restart-capacity
  state, and was healthy at closeout.  No fatal/exception/stale-data block was
  present in the retained interval and Docker no longer retained the initiating
  event, so the trigger remains unexplained external operational drift.  No
  container action was taken.  This is a hard gate for Task 4.4E startup, not a
  Task 4.4D code or review failure.

## Task 4.4E — Cross-repository release integration

**NT-V3 files**

- Modify `scripts/test-accounting-release.sh`
- Modify `tests/accounting/test_release_lane.py`
- Add one concise Task 4.4 evidence file under
  `docs/sys_docs/_forensics/accounting/phase4/`

**Release requirements**

1. Advance the Phase 4 manifest deliberately for every changed NT-V3 and
   Strategies source. Reject dirty tracked/index inputs and unexpected build
   material before any labelled wheel/image build.
2. Run Task 4.4P migration/grant/concurrency and SDK lanes once, then the real
   Strategies shared/fill/risk/six-path lanes.
3. Build exactly one release wheel and image from the final clean source, record
   SHA-256/digest/labels, and run from `/tmp` with importlib. Prove Binance
   modules resolve from installed site-packages and compiled messages resolve to
   `.so`.
4. Run the full Phase 4, Task 8 identity, Phase 3, immutable migration, release
   manifest and cross-repository default-off boundaries. Preserve all existing
   forensic artifacts.
5. Obtain final sequential cross-repository specification review and then
   quality/security review. Fix findings in separate TDD commits and repeat both
   reviews.

**Canonical commands**

```bash
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration \
  bash scripts/test-accounting-release.sh phase4
python3 -m pytest -q tests/accounting \
  -k 'capital or reservation or claim or attribution or wallet or external_activity'
python3 -m pytest -q tests/accounting
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration \
  bash scripts/test-accounting-release.sh phase3
python3 -m ruff check alembic/versions/016_fixed_capital_reservations.py \
  nui/sdk/client.py tests/accounting
git diff --check
```

Commit `test(accounting): collect task44 release proof`. Do not deploy.

## Runtime gate after Task 4.4

Task 4.4 completion does not authorize a signed read, reset, migration, image
replacement, mode activation or order. Tasks 4.5 and 4.6 must still complete.
Task 4.7 additionally requires exact selected pool(s), exact S3/S4/S5/S6/S8/S11
fixed targets, signed flat/orderless evidence, conserved ACTIVE epoch, healthy
reconciliation, a fresh verified backup, 24 hours plus one funding event of
healthy shadow evidence, an approved maintenance window, and explicit S3 canary
exposure/rollback values. The current roadmap has no Phase 6 objective; Phase 6
cannot be planned or deployed until the operator supplies an objective,
authority model, schema lineage, modes and release gates for a new reviewed
design.
