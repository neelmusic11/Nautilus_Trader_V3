# Fixed-Capital Rolling Wallet Phase 4 Implementation Plan

> **Resumed 2026-11-09 for the Task 4.2 integration checkpoint.** The
> superseding resume plan is
> `2026-11-09-binance-accounting-phase4-resume.md` in the reviewed resume-plan
> worktree. Tasks 4.3–4.7 have not started, and no Phase 4 deployment or
> runtime activation has occurred.

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development
> (if subagents are available) or superpowers:executing-plans to implement this
> plan. Steps use checkbox (`- [ ]`) syntax for tracking. Complete sequential
> specification and quality review for every numbered task. Stop at every hard
> gate; local code completion never authorizes a signed read, reset, mode
> change, runner restart or deployment.

**Goal:** Preserve the completed strategy-PnL provenance repair, replace
percentage capital authority with operator-approved fixed USDT capital bases,
and enforce atomic reservations and exact ownership across all six active
entry paths. Realized-only compounding remains Phase 5 work.

**Architecture:** Binance remains account authority. Revision 015 repairs PnL
provenance. Additive revision 016 preserves revision 014 history while adding
fixed-amount allocation authority, versioned zero-sum HOUSE transfers, and the
only reservation/symbol-lease state. Existing journal, reset, claim, SDK,
manager, NUI, Telegram and runner seams are extended in place. Nautilus core
does not become an accounting ledger; its Binance adapter only enforces the
reservation/classification/lease evidence at the actual submit and signed
configuration-mutation boundaries.

**Tech Stack:** PostgreSQL/Alembic, Python/psycopg/FastAPI, NautilusTrader and
its compiled Binance adapter, React/Babel, Playwright, Docker Compose.

---

## Non-negotiable scope and YAGNI boundaries

- Never rewrite deployed revision 014. Revision 015 remains
  `015_fix_nui_pnl_misattribution`; all new Phase 4 schema is revision 016.
- Fixed amounts are operator-entered canonical USDT values. Never derive them
  from percentages, `initial_equity`, account NLV, positive uPnL or YAML.
- Preserve legacy revision-014 percentage rows as historical evidence. New
  active rows use `allocation_basis=FIXED_AMOUNT`, null `allocation_pct`, and
  the existing `opening_allocation` amount.
- Do not add a second ledger, allocation table, reservation client, claim
  registry, account endpoint, frontend store/poller/modal, signer or strategy
  wallet counter.
- Do not add bank integration, Binance withdrawal permission, an automatic
  withdrawal, a withdrawal-hold table, automatic post-deposit allocation, or a
  new performance-return engine. External withdrawals remain manual and are
  recognized from signed venue events through the existing cash-flow path.
- Absolute PnL never changes because capital moves. Any percentage-return view
  is unavailable after a capital flow unless a separately reviewed
  cash-flow-aware calculation already exists.
- `off` is an exact compatibility no-op. `observe` evaluates without durable
  reservation/claim/lease state or quantity changes. `enforce` blocks every
  new/increasing order unless the exact reservation and claim lifecycle
  succeeds. Proven exits and reductions remain available.
- Use Decimal/NUMERIC end to end. Do not introduce float capital authority.

## Runtime hard gate recorded 2026-10-30

Phase 4 enforcement and deployment remain ineligible while any of these facts
is true:

- pool `binance-futures-usdt` is `STALE` because income observation is
  unavailable;
- the epoch is `RECONSTRUCTING` with null baseline and allocation hash;
- there are no active fixed allocations;
- 1,518 economics remain `HOUSE/UNATTRIBUTED`, net
  `-37.147555080000000000`;
- the accounting coordinator is stopped and its signed watermark is stale;
- local open trades and broker protective orders remain;
- there is no completed Phase 3 shadow soak, ACTIVE reconciled epoch or exact
  rebuild parity;
- runtime worktrees are mixed-version and contain protected unrelated files.

Task 4.0 is complete in clean worktrees. Tasks 4.1 onward may be developed but
must remain default-off. Deployment is a separate operator gate after exact
runtime re-audit.

## Chunk 1: Baseline, provenance and mode contract

### Task 0: Re-establish the clean baseline and lane RED

**Files:**

- Modify only if evidence changes: `docs/superpowers/startup/binance-accounting-phase4/*`
- Preserve: runtime `_forensics`, `test-results`, ignored overlays and unrelated
  dirty files

- [ ] Record both clean worktree heads, branches and `git status --short`.
- [ ] Run `STRATEGIES_REPO=<clean-strategies-worktree> ./scripts/test-accounting-release.sh phase3`.
- [ ] Run the identity-repair and terminal-latch regression command from the
  Phase 3 handoff.
- [ ] Run `./scripts/test-accounting-release.sh phase4` and retain the expected
  initial unknown-phase RED.
- [ ] Commit only reviewed startup evidence if it is intentionally retained.

### Task 4.0: Preserve the completed PnL producer/projection prerequisite

**Completion record:** reviewed integration authority is Strategies
`6d27f97cd96031264db8f639232b73696dc17499` and NT-V3
`4fca13c48e84dd311e6f43211db026aeda33d8cf`. The superseded Strategies
`5660424` patch and NT-V3 `6bd5b5e`, `8bd011a`, and `fcfa125` patches are not
ported. Revision 015 permanently excludes legacy per-strategy core
contamination, compares correctly scoped account diagnostics, and keeps
unprovable strategy values unavailable rather than zero.

- [ ] Re-run the incident fixture before starting revision 016.
- [ ] Prove no Phase 4 patch reintroduces account-wide core totals as strategy
  capital or PnL.
- [ ] Preserve revision-015 upgrade, exact-014 downgrade and re-upgrade tests.
- [x] Preserve the reviewed browser fail-closed correction from the NUI/Task-8
  integration base as a regression boundary. Unknown, incomplete, stale,
  conflicting or failed values remain unavailable rather than zero. Do not
  create an intermediate UI release, endpoint, store, mode or duplicate
  screenshot lane.

### Task 4.1: Establish the immutable default-off Phase 4 lane

**Files:**

- Modify: `scripts/test-accounting-release.sh`
- Modify: `tests/accounting/test_release_lane.py`
- Modify: `nui/sdk/settings.py`
- Modify: `tests/test_sdk_settings.py`
- Modify: `docker-compose.yml`
- Modify after rendered-config inspection: the tracked S11 overlay and runner template,
  plus `strategies/run.py`
- Modify: existing Strategies capital-policy configuration tests

- [ ] Write RED tests for the absent Phase 4 manifest and invalid reservation
  mode.
- [ ] Add `CAPITAL_RESERVATION_MODE=off|observe|enforce`, default `off`, read
  exactly once through immutable Settings.
- [ ] Wire manager, coordinators, relay, the tracked S11 overlay and runner
  template through existing environment seams. Do not claim all six operator-managed overlays
  are propagated by this local tracked-files gate;
  inventory and mutate the other five only at the Task 4.7 deployment gate.
- [ ] Add reuse assertions forbidding a second ledger, account endpoint,
  NTStore, NTBus client, claim registry, SDK client or signer.
- [ ] Add a Phase 4 lane whose later artifacts begin as explicit checkpoints.
- [ ] Run:

  ```bash
  python3 -m pytest -q tests/test_sdk_settings.py tests/accounting/test_release_lane.py
  docker compose config
  STRATEGIES_REPO=/path/to/clean/Nautilus_Strategies \
    bash scripts/test-accounting-release.sh --check-planned phase4
  ```

- [ ] Prove every rendered service resolves `off` and invalid values fail
  before credentials, database connections or node construction.
- [ ] Commit `test(accounting): establish Phase 4 reservation lane`.
- [ ] Complete specification review, fixes, then quality review.

## Chunk 2: Revision 016 fixed capital, transfers and reservations

### Task 4.2: Add one additive fixed-capital and reservation contract

**Files:**

- Create: `alembic/versions/016_fixed_capital_reservations.py`
- Create: `tests/accounting/test_016_fixed_capital_reservations.py`
- Create: `tests/accounting/test_capital_transfers_atomic.py`
- Create: `tests/accounting/test_reservation_concurrency_pg.py`
- Modify: `scripts/role-separation-grants.sql`
- Modify: `tests/test_p1_05_role_separation_grants.py`
- Modify: only current-head assertions that intentionally target head

#### 4.2A — Fixed opening authority and audited transfer batches

- [ ] Write disposable-PostgreSQL RED tests for a missing fixed reset contract,
  fixed target preview/execute, stale replay, direct-DML denial, free-capital
  rejection, and exact downgrade.
- [ ] Add `allocation_basis` to the existing
  `strategy_capital_allocations`. Backfill existing rows as
  `PERCENTAGE_LEGACY`; permit new `FIXED_AMOUNT` rows with null
  `allocation_pct` and the existing immutable `opening_allocation`. Do not add
  `strategy_capital_accounts` or any parallel allocation table.
- [ ] Add one JSONB control payload to existing `account_reconciliation_runs`
  for capital-adjustment preview/execute. Do not create an allocation request
  table.
- [ ] Add monotonic `capital_adjustment_version` and
  `capital_adjustment_hash` fields to
  the existing epoch. Keep `allocation_config_hash` as the immutable opening
  configuration; only the protected transfer function may advance the
  adjustment fields, and every journal event binds the resulting version/hash.
- [ ] Replace revision-014 active-evidence constraints, validation trigger and
  readiness projection with basis-discriminated branches. Preserve percentage
  behavior exactly for `PERCENTAGE_LEGACY`; for `FIXED_AMOUNT`, require null
  percentage, exact opening journal evidence, ACTIVE/ELIGIBLE/config bindings,
  and journal-derived transfer/free-capital checks. Never weaken the legacy
  branch.
- [ ] Replace revision-014 `ck_strategy_allocation_frozen` with a
  basis-discriminated CHECK. Preserve the legacy non-negative contributed
  capital invariant, but allow a fixed row's net contributed capital to become
  negative after audited profit distributions when its journal-derived wallet
  and free-capital checks still pass. Restore the exact old CHECK on downgrade.
- [ ] Canonicalize complete adjustment vectors as sorted ASCII strategy IDs and
  exact three-decimal non-negative target realized-wallet strings:

  ```json
  {
    "capital_version": 7,
    "targets": [
      {"strategy_id": "S3", "target_realized_wallet": "1500.000"},
      {"strategy_id": "S4", "target_realized_wallet": "1000.000"}
    ]
  }
  ```

- [ ] Reject non-object rows before key enumeration; reject aliases, floats,
  booleans, duplicate IDs, noncanonical ordering/scale, negative values,
  oversized arrays and hash mismatch with SQLSTATE `23514` and zero financial
  control/success/journal residue. Retain rejected privileged attempts in the
  existing protected failure control/audit path.
- [ ] Let the fixed reset vector establish the epoch roster. Every later vector
  must contain exactly the current fixed allocation rows for that pool/epoch;
  reject missing, extra or cross-pool IDs. Prove the expected six-strategy
  deployment roster separately in the Phase 4 release lane rather than adding
  another runtime registry.
- [ ] Add a fixed-allocation reset wrapper that calls the existing Phase 2
  activation primitive, then writes exact `OPENING_ALLOCATION` postings and
  fixed allocation snapshots atomically. Revoke reset-role execution of the
  legacy percentage wrapper; preserve it for history and exact downgrade.
- [ ] Implement protected preview/execute functions in the existing reset/admin
  capability boundary. The existing authenticated route derives actor from the
  session and accepts only targets plus a required reason. Preview binds pool,
  epoch, expected adjustment version/hash, required next version, exact
  journal/reconciliation watermark, complete target vector, hash, actor,
  reason and expiry. Execute consumes it by CAS, rechecks freshness, and
  computes deltas from:

  ```text
  net_contributed_capital = opening_allocation + net CAPITAL_TRANSFER postings
  current_realized_wallet = net_contributed_capital + trading_contribution
  delta = target_realized_wallet - current_realized_wallet
  ```

- [ ] Execute one zero-amount `CAPITAL_TRANSFER` journal event for the whole
  batch. Every strategy delta is offset by HOUSE/RESERVE, so the postings sum
  to zero and the batch is all-or-nothing.
- [ ] Require `expected_version=N` and `next_version=N+1`. Use deterministic
  identity `capital-adjustment:<epoch>:<next_version>:<hash>`; an exact
  previously committed identity returns its immutable original result even
  after later versions commit, an unknown older identity is stale,
  same-version/different-hash conflicts, and changed watermarks reject.
- [ ] For positive deltas, prove HOUSE remains non-negative and preserves its
  configured reserve. For negative deltas, require the reduction to fit within
  strategy free capital after negative uPnL, held/committed reservations and
  safety buffer. Never cancel an order or close a position to make it fit.
- [ ] Keep opening amounts immutable. Projections derive the new basis from
  journal postings. Update existing `approved_capital_transfers` only as a
  compatibility cache to the exact journal sum in the same transaction, and
  make rebuild tests fail on cache/journal disagreement. Permit a negative
  fixed-row net contribution only when the resulting realized wallet/free
  capital remains valid; preserve revision-014 nonnegative rules for legacy
  percentage rows.
- [ ] Give every function owner `accounting_owner`, fixed
  `pg_catalog,public,pg_temp` search path, PUBLIC/direct-DML revokes, and only
  named manager/runner EXECUTE grants. Request bodies cannot provide actor,
  postings, journal IDs, success state or resulting versions.
- [ ] Treat signed `DEPOSIT`, `WITHDRAWAL` and `POOL_TRANSFER` as existing HOUSE
  cash movements only. Prove deposit does not allocate automatically and
  strategy→HOUSE transfer does not fabricate a venue withdrawal.

#### 4.2B — Reservation and symbol-risk lease state

- [ ] Add only `capital_reservations` and
  `symbol_risk_configuration_leases` as new tables. Extend the existing claim
  registry with a reservation FK; never replace or re-key it.
- [ ] Implement one internal eligibility calculation shared by
  `evaluate_strategy_capital_reservation(...)` and
  `reserve_strategy_capital(...)`.
- [ ] Use one canonical transaction/lock order for adjustments and reservation
  create/release: pool/epoch advisory lock, epoch adjustment metadata, fixed
  roster rows, symbol lease, claims, orders/reservations, then projection
  inputs. Recheck CAS and free capital only after all locks are held.
- [ ] Extend that same pool/epoch transaction advisory lock to every protected
  economic journal writer used by the coordinator: venue-event append,
  attribution/reclassification, compensation/correction, deposit, withdrawal
  and pool-transfer paths. Add race tests proving none can commit between a
  capital adjustment's final watermark check and its transfer event. Retain
  narrower event-identity locks after the pool/epoch lock.
- [ ] Calculate from ACTIVE epoch, fixed allocation/journal projection, fresh
  venue balance, healthy entry-authorizing reconciliation, existing
  reservations/claims and Spot lots.
- [ ] Persist native `held_quantity` and `committed_quantity`, separately
  timestamped USDT risk valuation, Binance-reflection evidence and exact
  client/venue/fill identities. Futures and Spot buys reserve USDT; Spot sells
  lock proven native inventory.
- [ ] Use reservation states `HELD`, `SUBMITTING`, `SUBMITTED`,
  `PARTIALLY_FILLED`, `FILLED`, `RELEASE_PENDING`, `RELEASED`, and
  `EXPIRED_BLOCKED`. Unknown submission outcomes retain their full hold and
  linked claim/lease recovery block.
- [ ] Use symbol-lease states `HELD`, `MUTATING`, `RECOVERY_REQUIRED`, and
  `RELEASED` with monotonically increasing fencing generations.
- [ ] Implement the protected lifecycle functions already named in the
  authoritative design; runners receive EXECUTE only, manager receives read
  and proven-orphan recovery only, and all roles are denied direct DML.
- [ ] Extend `read_strategy_capital_snapshot` in place with fixed capital
  basis, realized wallet, held/committed amounts, physical headroom,
  max-deployable, freshness and exact block reason.
- [ ] Fault-test every lifecycle boundary, concurrent oversubscription,
  same-side claim conflict, opposite-side coexistence, Spot oversell, partial
  fill transfer, amend, unknown submit, fencing expiry and restart replay.
- [ ] Prove populated downgrade refusal when fixed rows, adjustment metadata,
  reservations or leases exist. With no Phase 4 state, restore the exact
  revision-015/revision-014 constraints, triggers, functions and grants, then
  re-upgrade.
- [ ] Run:

  ```bash
  python3 -m pytest -q tests/accounting/test_016_fixed_capital_reservations.py
  python3 -m pytest -q tests/accounting/test_capital_transfers_atomic.py
  python3 -m pytest -q tests/accounting/test_reservation_concurrency_pg.py
  python3 -m pytest -q tests/test_p1_05_role_separation_grants.py
  ```

- [ ] Commit `feat(accounting): add fixed capital reservations`.
- [ ] Complete specification review, fixes, then quality/security review before
  any client or strategy integration.

## Chunk 3: Existing client and Nautilus boundary

### Task 4.3: Extend the SDK and fence the compiled submit boundary

**Files:**

- Modify: `nui/sdk/client.py`
- Modify: existing SDK tests and reservation-client tests
- Modify: `nautilus_core/nautilus_trader/adapters/binance/config.py`
- Modify: `nautilus_core/nautilus_trader/adapters/binance/futures/execution.py`
- Modify: focused Binance execution/configuration tests
- Build: exact release wheel and runner image

- [ ] Write RED contract tests against the current compiled wheel before core
  edits. Record whether `SubmitOrder.params` already preserves reservation,
  order-classification and lease evidence through the real Binance adapter.
- [ ] Add typed Decimal fixed-capital snapshot and reservation lifecycle methods
  to the existing SDK client. Add no allocation or reservation client class.
- [ ] Make `off` return before conversion, metadata or DB access. Make
  `observe` call evaluation only and return the original quantity. Make
  `enforce` require the exact approved quantity and lifecycle IDs.
- [ ] Normalize numeric values to PostgreSQL precision before replay comparison
  and close every read/error transaction on the shared connection.
- [ ] Keep fixed allocations, capital transfers, deposits and withdrawals
  entirely outside Nautilus core.
- [ ] Add the reservation mode to existing `BinanceExecClientConfig`. At the
  actual compiled submit boundary, fail closed for unclassified or
  contradictory `ENTRY_INCREASE` evidence in enforce mode; preserve proven
  `EXIT_REDUCE` and safety orders.
- [ ] At every signed margin/leverage POST boundary, require the current opaque
  lease ID, fencing generation, owner and symbol. Connect/reconnect/background
  refresh remains read/confirm-only in enforce mode.
- [ ] Do not change generic Nautilus order, portfolio, cache, position or event
  semantics. Adapter changes must remain backward-compatible in off mode.
- [ ] Build the exact wheel and release-wheel runner image; prove compiled
  module origin and run importlib execution/reconciliation suites.
- [ ] Commit `feat(accounting): fence reservation submit lifecycle`.
- [ ] Complete specification and quality review.

## Chunk 4: Six strategy paths with fixed-capital enforcement

### Task 4.4: Integrate the existing sizing and entry seams

**Files:**

- Modify: `strategies/shared/strategy_capital.py`
- Modify: `strategies/shared/futures_risk.py`
- Modify: `strategies/shared/order_sizing.py`
- Modify only as required: existing fill/restart/position metadata helpers
- Modify: real S3/S4/S5/S6/S8/S11 entry seams listed in the Phase 3 handoff
- Modify: `strategies/run.py`
- Create/extend: six-path fixed-capital/reservation/restart tests

- [ ] Write behavioral REDs against each real entry method, not AST-only or
  canned helper tests.
- [ ] Replace live/demo percentage or fixed-equity authority with:

  ```text
  fixed_capital_basis
    = fixed opening allocation
    + net audited capital transfers

  realized_wallet
    = fixed_capital_basis
    + realized trade PnL
    + funding
    + signed commissions
    + explicit corrections

  downside_adjusted
    = realized_wallet + min(current_unrealized_pnl, 0)
  ```

- [ ] Feed `fixed_capital_basis` into each strategy's existing sizing formula
  and use `max_deployable` as the hard reservation ceiling. The realized wallet
  is reporting/reconciliation evidence in Phase 4; realized gains do not enlarge
  the sizing basis. Do not replace signals, slot logic, risk fractions,
  leverage rules or instrument quantity flooring.
- [ ] Preserve positive uPnL as display-only; negative uPnL reduces headroom.
- [ ] Preserve `initial_equity` only for explicit backtest/simulation paths.
- [ ] In `off`, preserve current calls and quantities exactly. In `observe`,
  prove one evaluation, original quantity and no durable reservation state. In
  `enforce`, submit only the centrally approved Decimal quantity.
- [ ] Bind reservation, client order, exact native side and claim before submit.
  Keep Futures LONG/SHORT and Spot BOTH semantics from Phase 3.
- [ ] Acquire worst-case hold and fenced lease before any foreground
  margin/leverage mutation. Make S6/S8 background/startup paths read-only in
  enforce mode.
- [ ] Move S4/S5 pre-submit state mutation after authorization or restore it on
  every refusal. Preserve forced/protective exits during accounting failure.
- [ ] Consume partial fills idempotently before early return. Release only
  venue-proven unfilled remainder; uncertainty stays blocked.
- [ ] On restart register every non-terminal exact claim in the existing core
  registry before execution reconciliation.
- [ ] Run the affected six-path suite and the exact 84-test safety command.
- [ ] Commit `feat(accounting): authorize fixed capital at six entry paths`.
- [ ] Complete specification and quality review.

## Chunk 5: Existing manager, NUI and Telegram surfaces

### Task 4.5: Add fixed-capital operations without a new control plane

**Files:**

- Modify: undeployed `alembic/versions/016_fixed_capital_reservations.py`
- Modify: `scripts/role-separation-grants.sql`
- Extend: revision-016, PostgreSQL concurrency and role-grant tests under
  `tests/accounting/` and `tests/test_p1_05_role_separation_grants.py`
- Modify: `nui/sdk/settings.py`
- Extend: `tests/test_sdk_settings.py`
- Modify: `nui/manager/accounting_admin.py`
- Modify: `nui/manager/routers/accounting.py`
- Modify: existing `nui/manager/routers/reports.py` capital-summary response
- Create/modify: fixed-capital and reservation API tests under `tests/accounting/`
- Modify: `nui/manager/static/v3/data/nt_data.js`
- Modify: `nui/manager/static/v3/components/v3_app.jsx`, including the existing
  Portfolio `AggKpi` and `ConfirmDialog`
- Modify: `nui/manager/static/v3/components/v3_ext.jsx`, which owns the existing
  accounting/reconciliation panel; create no second panel or modal
- Modify: checked-in Babel `dist/v3_app.js` and `dist/v3_ext.js`
- Extend: `tests/test_frontend_build.py`
- Extend: `tests/test_capital_summary_core_projection.py`
- Modify: `tests/ui/manager_db_fixture_server.py`
- Create/extend: Phase 4 manager and existing strategy-wallet Playwright
  specifications
- Modify: existing Telegram wallet/reservation query in
  `ops/telegram-relay/queries.py`, wallet formatter in
  `ops/telegram-relay/bot_handler.py`, and their tests
- Modify: `scripts/test-accounting-release.sh` and
  `tests/accounting/test_release_lane.py` only to manifest Task 4.5 inputs

**Reviewed Task 4.5 amendment (2026-11-18):**

- [x] Add one manager-readable `SECURITY DEFINER`
  `read_capital_reservation_health(pool_id)` seam in undeployed revision 016,
  with a fixed search path and a bounded projection: active pool/epoch,
  per-strategy fixed-capital economics, freshness/block reason and reservation
  health/proven-orphan candidates. Grant only `EXECUTE` to
  `accounting_manager` and `relay_rw`; do not grant broad table `SELECT`.
- [x] Bind the protected recovery call to pool, reservation, server-derived
  actor and required reason. Re-prove terminal/no-fill orphan state under locks
  and append `nui_audit_log` atomically in the same database function. Grant
  recovery only to `accounting_manager`.
- [x] Add immutable setting
  `strategy_accounting_display_max_age_seconds` from
  `STRATEGY_ACCOUNTING_DISPLAY_MAX_AGE_SECONDS`, default `30`, constrained to
  integer `1..30`. Carry it with `projection_as_of` on the existing capital
  summary; add no endpoint, store or poller.
- [x] Carry the existing immutable `capital_reservation_mode` on that same
  capital-summary contract as `reservation_mode=off|observe|enforce`. Keep it
  distinct from strategy display authority: off/observe do not block an
  otherwise fresh operator capital preview, while proven-orphan recovery is
  available only in enforce mode with fresh bounded health and an exact
  server-proven candidate.
- [x] Extend the actual Telegram formatter in `bot_handler.py` rather than the
  unrelated generic formatter module. Keep wallet/reservation query access on
  the bounded function contract.
- [x] Keep deployed revision 014 and frozen init migration 55 byte-identical.
  Revision 016 remains undeployed, so this bounded correction belongs only in
  revision 016 and its grants/tests.

- [x] Extend the existing accounting router/service with strict
  `extra='forbid'` preview/execute models. Reuse local auth, CSRF and
  recovery-admin allowlist.
- [x] Present complete one-time absolute target-realized-wallet vectors. Show
  immutable opening, net contributed capital, trading contribution, current
  realized wallet, requested target, computed delta, resulting HOUSE,
  free-capital check, version/hash, server-derived actor and required reason.
- [x] Execute only a matching unexpired preview. Do not expose raw delta writes,
  direct ledger DML, automated deposit allocation, Binance withdrawal or bank
  controls.
- [x] Display deposit/withdrawal events as HOUSE cash movements. Explain that a
  strategy reduction prepares HOUSE capital; the actual external withdrawal is
  manual and appears only after signed venue ingestion.
- [x] Reuse NTStore, NTBus client, existing accounting panel and ConfirmDialog.
  Add no second store, poller or modal.
- [x] Capture a RED UI test where `/reports/capital-summary` returns null
  realized/uPnL with unknown provenance while per-runner strategy rows contain
  the incident-shaped duplicated negative PnL. The Portfolio cards must not
  render those runner totals.
- [x] Make the existing NUI PnL cards fail closed. Initialize unknown monetary
  fields as `null`, not zero; after the capital-summary request completes,
  render `—` plus the existing unavailable/diagnostic reason for null,
  incomplete, stale or failed data. Never fall back to
  `pnlRealisedToday`, `pnlUnrealised`, `aggPnl7d`, YAML equity, open-position
  arithmetic or any runner-row sum. Apply this to allocated, available,
  deployed, realized, unrealized, net and rolling-PnL cards; keep a valid
  authoritative zero distinguishable from unavailable.
- [x] On capital-summary fetch failure, clear numeric authority and mark the
  existing store unavailable/stale and render `—` plus the reason. Do not
  retain a numeric value in the cards after authority is lost.
- [x] Gate every strategy-money card on the existing server-owned contract:
  `STRATEGY_ACCOUNTING_MODE=display`, `strategy_accounting.authoritative=true`,
  `display_ready=true`, an ACTIVE reconciled epoch, matching pool/epoch scope
  and complete coverage. Exercise the full `off|shadow|display` cross-product.
  Off/shadow may expose labelled diagnostics in drill-down only; they never
  authorize Portfolio money cards.
- [x] Make capital-summary updates monotonic under the existing fetch cycle.
  Use a latest-request generation and a bounded timeout so an older success
  cannot overwrite a newer failure/unavailable result. Bind display lifetime
  to `projection_as_of` and `display_max_age_seconds` added to the existing
  capital-summary response from existing reconciliation/source freshness
  evidence and immutable settings. If the source timestamp is absent, or the
  response ages past its threshold, render unavailable without waiting for
  another successful fetch. Add no endpoint or second poller.
- [x] Preserve revision-015 `legacy_diagnostics` only as labelled evidence.
  Coverage-incomplete realized PnL, unpriced open uPnL, malformed diagnostic
  identity and cross-source disagreement remain unavailable rather than zero.
- [x] Display fixed opening, net transfers, net contributed capital, trading contribution,
  realized wallet, downside uPnL, held/committed and max-deployable separately.
- [x] Keep account truth separate from strategy capital truth. Do not display a
  return percentage after capital flows unless an existing cash-flow-aware
  result is authoritative. Only a fresh `display_authoritative=true` signed
  account model may render Account wallet, margin and uPnL.
- [x] Expose reservation health and one protected proven-orphan recovery action;
  the DB function must prove orphan state and write the audit atomically.
- [x] Rebuild Babel output, prove source/dist parity, and run revision-015,
  frontend, wallet/API, profit and Telegram contract tests. Record the reviewed
  SHA-256 of both directly served `data/nt_data.js` and compiled
  `dist/v3_app.js`; both contain authority-critical parts of the fix.
- [x] Run mandatory Playwright screenshot chains for fixed allocation increase,
  strategy→HOUSE reduction, stale preview, insufficient HOUSE, insufficient
  strategy free capital, off, observe, enforce unavailable, held, committed and
  recovery-blocked states. In the same chain cover incident-shaped duplicated
  runner PnL, unknown realized coverage, unpriced exposure, fetch failure,
  timeout, never-resolving response, older-success-after-newer-failure,
  client-side aging, stale account truth, the full mode/readiness cross-product,
  valid zero and valid authoritative display. Capture before/after every click,
  after every other action, and error frames on failure; compare final frames
  to existing Portfolio and Account references.
- [x] Prove the disproven incident total is absent without replacing it with a
  guessed historical total or claiming the account is healthy without a fresh
  signed observation.
- [x] Commit `feat(accounting): manage fixed strategy capital`.
- [x] Complete specification and quality review.

## Chunk 6: Verification and deployment gates

### Task 4.6: Complete local verification and stop before runtime mutation

**Status (2026-11-18):** Offline verification is complete and review-ready at
NT-V3 head `6eb28f132373e1d9c852b7c3396bf427b121a3f1` and Strategies head
`ce0fbe1493e8d48c902c8fb8a63047376f696900`. The sole final Phase 4
artifact run and the exact-image Phase 3 reuse run both passed. Durable raw
logs, invalid-attempt chronology and cleanup proof are retained under
`docs/sys_docs/_forensics/accounting/phase4/task46-local-verification/`.
Task 4.7 and every runtime mutation remain stopped. Fresh sequential
specification and quality/security reviews are clean; the scoped
verification-only documentation commit closes Task 4.6.

- [x] Run and retain exact output:

  ```bash
  ./scripts/test-accounting-release.sh phase4
  python3 -m pytest -q tests/accounting -k 'capital or reservation or claim or attribution or wallet or external_activity'
  python3 -m pytest -q tests/accounting
  npm --prefix nui/manager/static/v3 run build
  python3 -m pytest -q tests/test_frontend_build.py \
    tests/test_capital_summary_core_projection.py tests/test_sdk_settings.py
  ```

- [x] Run full Phase 1–3 reset/reconciliation/calendar regressions, the exact
  identity/terminal command, disposable-PG upgrade/grant/concurrency/downgrade,
  exact compiled wheel/image suites, all six strategy paths and all mandatory
  Playwright flows.
- [x] Re-run the NUI incident fixture and its Playwright flows. Prove null,
  unknown, stale and fetch-failure states never fall back to per-runner PnL or
  zero, while an authoritative zero remains visibly distinct from unavailable.
- [x] Property-test journal conservation, target-vector replay, transfers mixed
  with deposits/withdrawals, and rebuild equivalence.
- [x] Prove a capital transfer changes capital basis and HOUSE but not absolute
  strategy PnL, account PnL or historical event ownership.
- [x] Prove core compatibility: off-mode compiled behavior, order model/event
  serialization and existing exits are unchanged; allocation logic never calls
  core Portfolio authority.
- [x] Run `git diff --check`, scoped status and reuse/do-not-create audits in
  both repositories.
- [x] Obtain final cross-repository specification and quality/security review.
- [x] Commit one scoped verification/documentation update only after both are
  ready.

### Task 4.7: Deploy only after the operator/runtime gate passes

**Reviewed preparation amendment (2026-11-19):** Current venue state is a
disposable Binance demo account and does not block offline Task 4.7
development. The operator will perform the external demo reset after the
preparation checkpoint. S3/S4/S5/S6/S8/S11 receive exact fixed targets of
`400 USDT` each; the five Futures strategies are capped at `3x` (`1200 USDT`
gross each), while S11 is Spot and remains unleveraged at `400 USDT`; signed
residual is HOUSE. Historical docs and the Strategies tree confirm S6 is
AdaptiveTrend V11 HO / `at_v11_ho_binance_nt` / `at-v11-ho.yml`.

Task 4.6 did not build an accounting-coordinator image. Before any runtime
mutation, Task 4.7 must add and verify one isolated exact-head coordinator
artifact, generate and render the five ignored overlay patches without
applying them, retain the dirty runtime worktree untouched, and stop for the
operator reset. The detailed preparation plan is
`docs/superpowers/plans/2026-11-19-binance-accounting-task47-demo-reset-deployment.md`.

**Standing demo authorization (2026-11-19):** The operator has pre-approved
all reviewed remaining Phase 4 and Phase 5 steps for the Binance demo account.
The exact scope, capital limits, USDC exclusion, stop conditions and explicit
non-demo/live exclusions are recorded in
`docs/superpowers/plans/2026-11-19-binance-accounting-phase4-phase5-standing-authorization.md`.
Do not repeat an approval prompt for an already reviewed action; do stop for a
failed gate, missing external input or new business decision.

- [x] Record the Task 4.7 demo-reset scope, S6 identity, fixed targets, S11
  exception and stop boundary.
- [x] Complete the offline Task 4.7 preparation plan and reviews at NT product/artifact head `3dd581e77744ffc8981763faecd5946f269d3d1a` and Strategies `ce0fbe1493e8d48c902c8fb8a63047376f696900`.
- [x] Obtain explicit operator confirmation that the external Binance demo
  reset is complete before any signed read, database mutation, overlay change,
  service recreation or mode transition.
- [x] Retain a fresh signed read-only reset proof: `5000 USDT` Futures,
  `5000 USDT` Spot, zero positions/orders, and default `5000 USDC` classified
  as `HOUSE/UNALLOCATED_ASSETS` with no strategy-capital effect.
- [x] Correct observed Binance demo flat-position response shapes through TDD,
  then pass full accounting (`1011`) at final NT head `0d8fa973a320`.
- [x] Build final exact-head runner/manager/relay/coordinator artifacts once and
  prove canonical Phase3 exact-runner reuse without a rebuild.
- [x] Complete fresh specification and quality/security review, then commit the
  post-reset evidence before authorizing any deployment mutation.

#### Observe gate

- [ ] Re-audit live source, images, schema, modes, open positions/orders,
  coordinator freshness and protected files.
- [ ] Inventory, review and render the five operator-managed overlays
  `at-v11-ho.yml`, `s3-machete-v8b.yml`, `s4-ralli-v1.yml`,
  `s5-elliot-v5ho-30m.yml` and `s8-elliotv5ho-5m.yml`. Add the reviewed
  `CAPITAL_RESERVATION_MODE` seam in place, prove each resolves the intended
  mode with preflight, and retain the tracked S11 evidence separately. Do not
  create tracked duplicate copies of these ignored deployment overlays.
- [ ] Require operator-entered fixed targets for S3/S4/S5/S6/S8 and S11 whose
  exact pool sums do not exceed signed baselines, leaving the remainder HOUSE.
- [ ] Require flat/orderless signed reset, ACTIVE epoch, exact conservation and
  rebuild parity, at least 24 hours plus one funding event of healthy Phase 3
  shadow evidence, and no material unattributed activity or same-side conflict.
- [ ] Back up PostgreSQL and record source/image/config provenance.
- [ ] Apply revision 015 then 016 through the reviewed manager image. Deploy
  the final checked-in manager/NUI assets from Task 4.5 in the same controlled
  release, then verify grants, functions, zero unexpected Phase 4 rows, exact
  migration head and the NUI incident containment before observe canaries.
- [ ] Record the reviewed SHA-256 for both `data/nt_data.js` and
  `dist/v3_app.js` plus the manager image digest. After recreation, parse the
  dashboard's actual cache-busted URL for each asset, fetch both, and prove the
  served bytes/hashes match. Exercise manager/schema/asset combinations at
  heads 014, 015 and 016 in disposable tests: unsupported or mixed combinations
  fail unavailable and never fall back to runner arithmetic.
- [ ] Rollback may restore schema/application behavior only with the patched
  NUI asset retained. Never roll back to a bundle containing the fallback; if
  compatible patched assets cannot be served, take the Portfolio cards
  unavailable while preserving the independently sourced Account panel.
- [ ] Deploy `CAPITAL_RESERVATION_MODE=observe`. Prove one evaluation per
  increasing entry, zero durable reservation/claim/lease rows and unchanged
  submitted quantity.

#### Enforce canaries

- [ ] Start with S3 while other strategies are paused through their normal
  operator mechanism; never close exposure to manufacture eligibility.
- [ ] Exercise concurrent reservations/rejections, cancellation, submit
  uncertainty, partial fills and forced coordinator/runner/PostgreSQL restarts.
- [ ] Restart from every claim lifecycle state and prove registration precedes
  reconciliation; same-side/wildcard conflicts fail closed and opposite sides
  coexist.
- [ ] Prove exits remain operational with coordinator stopped.
- [ ] Exercise S6/S8 lease/reservation races, stale generations, expiry before
  and between signed POSTs, partial mutation and signed-readback recovery; prove
  background paths issue zero automatic configuration POSTs.
- [ ] Prove matching configuration avoids mutation and mismatching explicit
  targets require the fenced foreground lease across every Futures strategy.
- [ ] Canary strategies one at a time; canary S11 separately and prove native
  inventory cannot be oversold.
- [ ] Exercise NUI capital increase and strategy→HOUSE reduction only with
  approved non-live test amounts first. Prove PnL unchanged, journal zero-sum,
  version increment and exact rebuild. Do not perform a Binance withdrawal as
  a test.
- [ ] Record exact DB rows, journals, rebuild parity, runner/core events,
  submitted quantities, readbacks, screenshots and rollback evidence.
- [ ] Roll the fleet back to `observe`, prove evidence is preserved and new
  observe decisions have zero persistent side effects, then re-enable only in
  the same canary order.
- [ ] Do not claim Phase 4 complete until all six paths enforce, the full soak
  passes, and evidence paths are in the handoff.

## Handoff after Phase 4

### Phase 5

Create a dedicated handoff referencing exact Phase 4 commits, revision 016,
fixed-opening and capital-adjustment versions, epoch/rebuild evidence, observe/enforce soak, canary
results and remaining operator actions. Phase 5 remains default-disabled and
activates realized-only compounding one strategy at a time before the
persisted local-IANA daily-risk migration, long-horizon reporting, and fleet
cutover work. Development and Binance-demo rollout of the reviewed Phase 5
design are standing-pre-approved as recorded in the 2026-11-19 authorization;
all compounding flags remain default-disabled until their individual gates
pass. Production/non-demo rollout still requires separate authorization.

### Phase 6

The authoritative Binance accounting roadmap still has no approved Phase 6
objective. Do not invent one. Record the operator-supplied objective, authority
model, schema lineage, modes and release gates in a new design before planning.
