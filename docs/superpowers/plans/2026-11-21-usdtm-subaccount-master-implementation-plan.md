# NT-V3 Per-Strategy Binance Sub-Account Master Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace shared-account virtual ownership with one exclusive Binance account
per strategy while preserving history, strategy behavior, signed accounting, bounded
compounding, emergency exits, and an upgradeable public NautilusTrader boundary.

**Architecture:** One immutable strategy deployment owns one LiveNode and one signed
venue account binding. The current pool/epoch/snapshot/event/journal spine remains;
one observer container per account derives only `SETTLED`, `UNSETTLED`, or `BLOCKED`.
The manager is the sole lifecycle writer, the existing `ntv3 strategy` CLI remains
the operator interface, and a thin SDK adapter contains all NautilusTrader coupling.

**Tech Stack:** Python 3.12, PostgreSQL 16/Alembic, Docker Compose, NautilusTrader,
Binance USDT-M Futures and Spot APIs, FastAPI, pytest, Ruff, Bash release gates.

---

## 1. Authority, scope, and stop conditions

This is the only executable implementation plan for the migration. It integrates:

- the approved [architecture audit](../specs/2026-11-21-usdtm-subaccount-architecture-audit.md);
- the retained [migration proposal](2026-11-21-usdtm-subaccount-migration-proposal.md);
- the Task 4.7 source-settlement lessons in
  [the repair design](../specs/2026-11-20-task47-entry-intent-source-settlement-design.md)
  and [offline repair plan](2026-11-20-task47-entry-intent-source-settlement-repair.md);
- the existing add/deploy/pause/restart CLI rather than a new orchestrator;
- the current pinned Strategies behavior at
  `Nautilus_Strategies@1f40e1b779cff9789bec382081040adf329f483e`;
- the current audited NT-V3 documentation baseline
  `ce4ea5edb6febfdcb7e55a8eb08138b61ee1f0fc`;
- the official NautilusTrader capability audit pinned to upstream
  `056f31ebd43d84df9a3afde2e58ef2167759d061`.

This plan does **not** authorize account creation, key creation, funding, migration,
image publication, restart, mode change, order action, or live deployment. Task 11
(demo canary), Task 13 (shared-account cutover), and Task 16 (core upgrade) each
require a fresh explicit user authorization after their offline exit gate passes. If
implementation discovers that one account cannot be
exclusively owned by one strategy, exact hedge-leg reduction cannot be proved, or
Binance sub-account entitlement is unavailable, stop and return to design review.

Never edit immutable migrations `014`, `015`, `016`, or `019`. New behavior starts
in new revisions. Never use `latest` as release evidence. Never mix an account-model
cutover with a NautilusTrader version upgrade.

## 2. Verified current-state map

| Boundary | Current implementation | Consequence for this plan |
|---|---|---|
| Strategy add/deploy | `ntv3/strategy/deploy.py:1-29,123-280` generates one Compose overlay; `ntv3/strategy/validate.py:1-28,107-156` reuses shared checks | Extend these commands; do not add another deployment CLI |
| Inventory | `ntv3/strategy/_overlays.py:104-170` assumes the first/only service in each overlay is the strategy | Teach it to select the service carrying `nautilus.strategy_id` when an observer service is added |
| Runtime topology | `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example:29-115` uses one shared runner image and mutable read-only source/SDK mounts | Preserve for the first demo proof; replace product-code bind mounts with immutable strategy artifacts before real money |
| Static secrets | `docker-compose.yml:48-103,388-490` mounts one accounting key pair into one Futures and one Spot coordinator | Generate one static runner/observer secret pair per strategy unit; do not build a dynamic secret broker |
| Futures observation | `ops/accounting-coordinator/main.py:588-735` snapshots wallet, queries income through `now`, advances coverage, rebuilds, then reconciles | A query end is not completeness. New model stays `UNSETTLED` until signed snapshot and durable journal tie |
| Source authority | `alembic/versions/019_accounting_source_settlement.py:17-43` protects watermark/reconciliation writes and overlays a timed settlement state | Preserve 019 for shared epochs; model-v2 uses a simpler derived three-state projection without renewable timeout windows |
| Venue evidence | `nui/sdk/venue_binance.py:523-554,866-1048` reads identity/account/orders/positions sequentially | Build a fenced attestation generation; no single sequential read is called atomic |
| Accounting spine | `alembic/versions/011_accounting_observation.py:55-221` defines pools, epochs, signed snapshots, raw events, and cursors; `012_accounting_journal.py` adds the journal/reconciliation | Reuse these objects and add versioned bindings; do not replace the ledger |
| Virtual ownership | `alembic/versions/014_extend_strategy_accounting.py:624-648,955-1278,1523-1738` and `016_fixed_capital_reservations.py:2075-2328` add intents, allocations, reservations, and leases | Keep intent evidence and legacy readers; stop new virtual-owner/allocation writes only for model-v2 epochs after parity |
| Entry evidence | `Nautilus_Strategies:strategies/shared/strategy_capital.py:1072-1305` persists `ENTRY_INTENT` and blocks live/enforce on failure | Preserve behavior exactly; it is audit/admission evidence, not ownership authority |
| Lifecycle | `nui/manager/routers/strategies_2.py:206-335` can write HALTED directly and later asks the operator to halt after flatten | Replace with durable REDUCING and one fenced attestation-to-HALTED CAS |
| Runner recovery | `nui/sdk/client.py:2205-2216,2447-2648,4971-5030` restores a pause flag, while the core starts ACTIVE | Load desired lifecycle before callbacks and force ATTESTING/REDUCING on missing evidence |
| Relay control | `ops/telegram-relay/kill_switch_daemon.py:410-432,660-673` writes pause/cooldown state; `auto_remediation.py:136-196` directly restarts containers | Route requests through manager; relay becomes notification/client only |
| Core safety | `nautilus_core/nautilus_trader/risk/engine.pyx:1250-1292` denies all HALTED submits and uses net-direction REDUCING checks; `:477-486` checks reduce-only only when `position_id` exists | Add exact account/PositionId/positionSide/no-flip checks in the adapter; do not trust aggregate net direction for hedge legs |
| Native reconciliation | `nautilus_core/nautilus_trader/live/execution_client.py:451-528` can complete with partial report types; completion is not proof of success | Attestation requires an explicit successful generation and coverage, not merely `reconciliation_active=false` |
| Release gate | `scripts/test-accounting-release.sh:1378-1434,1852-1912` and `tests/accounting/test_release_lane.py:982-1119` protect all build-capable Task 4.7 paths | Extend the shared prebuild gate; no isolated build bypass |

### Root causes this plan must remove, not patch around

1. **False completeness:** wallet truth can precede income publication. Repeated
   timers and renewable settlement windows do not make the query complete.
2. **Duplicate ownership:** a shared account forces HOUSE attribution, allocation,
   claims, funding splits, and reclassification. Exclusive bindings remove the need.
3. **Duplicate lifecycle writers:** manager, relay, runner metadata, native risk, and
   Docker restarts can disagree. One durable writer and one attestation resolve it.
4. **Unsigned risk authority:** stale strategy-registry equity can fire drawdown.
   Only signed account series may authorize account loss controls.
5. **Upgrade-hostile coupling:** private core changes and factory monkeypatches make
   every core upgrade a redesign. One public adapter plus a frozen compatibility
   suite isolates the dependency.

## 3. Target dependency and ownership map

```text
strategy-manifests/<strategy>.yaml (deployment intent; no secret values)
       │
       ├──► ntv3 strategy validate/deploy/upgrade/remove
       │          │
       │          └──► strategies.d/<strategy>.yml
       │                    ├── strategy runner (trade-only key)
       │                    └── account observer (read-only key)
       │
       └──► PostgreSQL immutable deployment/binding revision
                      │
manager lifecycle API ├── desired-state revision (sole writer)
                      ├── fenced execution attestation
                      ├── account/epoch/journal settlement
                      └── capital-policy revision

runner: public NT adapter → one LiveNode → one Binance account
observer: signed venue evidence → raw events → journal → SETTLED/UNSETTLED/BLOCKED
manager/reporting: PostgreSQL read only; no fleet trading key
relay: manager API client + notifications only
```

The manifest is the immutable deployment request. It contains only the bootstrap
state `ATTESTING`; current desired lifecycle state lives only in append-only database
revisions. The overlay is generated output, not a second editable registry.

## 4. File map locked before implementation

### Create

- `strategy-manifests/schema.json` — strict manifest schema; no secret values.
- `strategy-manifests/README.md` — operator contract and examples with fake refs.
- `alembic/versions/020_isolated_strategy_accounts.py` — model-v2 binding,
  deployment, lifecycle, attestation, and ACL objects.
- `alembic/versions/021_account_capital_policy.py` — bounded compounding revisions,
  pending economics, treasury windows, and atomic admission function.
- `alembic/versions/022_account_model_v2_dispatch.py` — model-version-dispatched
  readers and prohibition of new virtual-owner writes for model-v2 epochs.
- `nui/sdk/nt_runtime.py` — the only NT-specific runtime adapter used by strategies.
- `nui/manager/lifecycle.py` — desired-state transitions and attestation CAS.
- `ops/accounting-coordinator/settlement.py` — pure model-v2 three-state decision.
- `ops/accounting-coordinator/capital_policy.py` — pure signed compounding transition.
- `ops/accounting-coordinator/drawdown.py` — pure signed account drawdown projection.
- `tests/accounting/test_020_isolated_strategy_accounts.py`.
- `tests/accounting/test_021_account_capital_policy.py`.
- `tests/accounting/test_022_account_model_v2_dispatch.py`.
- `tests/test_strategy_manifest_contract.py`.
- `tests/test_strategy_lifecycle_attestation.py`.
- `tests/test_nt_runtime_adapter.py`.
- `tests/migration/test_isolated_account_compatibility.py`.
- `docs/superpowers/startup/usdtm-subaccount-migration/implementation-ledger.md`.
- `docs/superpowers/startup/usdtm-subaccount-migration/manual-demo-canary.md`.
- `docs/superpowers/startup/usdtm-subaccount-migration/manual-treasury-window.md`.

### Modify, without broad rewrites

- `ntv3/strategy/deploy.py`, `validate.py`, `_overlays.py`, `_lifecycle.py`.
- `ntv3/strategy/new.py`, `pause_strategies.py`, `resume_strategies.py`,
  `restart_strategies.py`, `forceexit_strategies.py`; add thin `upgrade.py` and
  `remove.py` verbs only when their manager APIs exist.
- `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example`.
- `nui/manager/routers/strategies_2.py`, `routers/strategies.py`, `routers/reports.py`,
  `recovery_ops.py`, `manager.py`.
- `nui/sdk/client.py`, `venue_binance.py`, `accounting_types.py`.
- `ops/accounting-coordinator/main.py`, `repository.py`, `ledger.py`.
- `ops/telegram-relay/bot_handler.py`, `kill_switch_daemon.py`,
  `auto_remediation.py`.
- `scripts/test-accounting-release.sh`, `tests/accounting/test_release_lane.py`.
- The exact active entry adapters in the Strategies repository only after adapter
  contract tests exist: S3, S4, S5, S6, S8, S11, and S1 if it remains deployed.

### Preserve byte-for-byte

- `alembic/versions/014_extend_strategy_accounting.py`.
- `alembic/versions/015_fix_nui_pnl_misattribution.py`.
- `alembic/versions/016_fixed_capital_reservations.py`.
- Closed historical evidence and shared-account epochs.

### Complexity-reduction ledger

| Action | Components |
|---|---|
| Keep | pool/epoch, signed identity/snapshots, raw venue events, journal/corrections, overlap ingestion, reconciliation, order/fill IDs, native NT cache/portfolio/reconciliation, exact intent evidence, historical readers |
| Reduce to one authority | lifecycle writes in manager; accounting authority in the per-account observer; NT coupling in `nui/sdk/nt_runtime.py` |
| Stop writing for model-v2 | virtual allocation vectors, HOUSE/RESERVE ownership splits, cross-strategy claims/reclassification, funding allocation, virtual wallets, cross-strategy leases/bootstrap claims |
| Retire after parity | relay lifecycle/Docker writers, mutable production source mounts, operational `latest` tags, global manager Binance key, PG-to-execution recovery bridge, private core/provider patches |
| Explicitly do not add | orchestrator, event bus, workflow engine, dynamic secret broker, multi-account coordinator, treasury executor, migration outbox, second strategy registry |

## 5. Mandatory protocol for every task

Each task below must complete these lanes in order. A checked implementation box is
invalid unless the matching evidence exists.

- [ ] **Discovery:** record exact HEAD/tree, relevant definitions, current callers,
  ACLs, downgrade dependencies, and dirty/untracked state in the implementation ledger.
- [ ] **RED:** add a focused failing test that proves the intended boundary and run
  it with `-x`; retain exact output and exit status.
- [ ] **Minimal implementation:** change only named files; do not add convenience
  abstractions or compatibility branches not demanded by a RED.
- [ ] **GREEN:** rerun the focused test, affected module, and prescribed regression
  lane under `set -o pipefail` when piped.
- [ ] **Adversarial:** test stale, missing, duplicated, reordered, concurrent,
  permission-denied, timeout, restart, and replay behavior appropriate to the task.
- [ ] **Audit:** run Ruff/compile/Bash checks, `git diff --check`, secret scan, exact
  file-scope check, immutable migration hashes, and a fresh spec then quality review.
- [ ] **Documentation:** append task ID, commit, behavior, files, tests, invariants,
  rollback, evidence hashes, and reviewer verdict to the implementation ledger.
- [ ] **Commit:** one reviewed task per commit; no amend after evidence review.
- [ ] **Handover:** state what is safe, what remains disabled, exact next prerequisite,
  and whether any external/user action is required.

Use this ledger row format:

```markdown
| Task | Commit/tree | Behavior changed | Files | RED/GREEN/regression |
| Invariants/ACL | Rollback | Evidence SHA256 | Spec review | Quality review |
```

If a task changes UI output, use the repository Playwright auto-screenshot protocol:
capture after every action, before+after every click, an error frame on failure, a
gap-free inventory, PNG hashes, and visual review of decisive frames.

## Chunk 1: Offline foundations

### Task 0: Freeze baselines and create the implementation ledger

**Files:**
- Create: `docs/superpowers/startup/usdtm-subaccount-migration/implementation-ledger.md`
- Modify: none outside documentation

- [ ] Create clean NT-V3 and Strategies implementation worktrees from the exact
  reviewed heads; reject any intervening product drift until it is separately audited.
- [ ] Record NT-V3 HEAD/tree, Strategies HEAD/tree, current NT wheel/version, image
  digests, migration head, 014/015/016 hashes, and every deployed account model.
- [ ] Record the four Task 4.7 runtime defects as historical evidence, not as target
  architecture requirements: missing deployed intent evidence, source-lag races,
  relay pause privilege failure, and stale S11 equity authority.
- [ ] Prove no production/runtime action occurred.
- [ ] Commit: `docs(subaccounts): start isolated-account implementation ledger`.

**Exit:** reproducible clean baselines and an empty product diff.

### Task 1: Lock the declarative manifest contract

**Files:**
- Create: `strategy-manifests/schema.json`
- Create: `strategy-manifests/README.md`
- Create: `tests/test_strategy_manifest_contract.py`
- Modify: `ntv3/strategy/validate.py`

The initial strict contract is:

```yaml
schema_version: 1
strategy_id: s4_ralli_v1
environment: demo
account_kind: FUTURES
account_fingerprint: "sha256:<expected-signed-identity>"
pool_key: s4_ralli_v1_demo_usdtm
bootstrap_state: ATTESTING
runner_image: "registry/nt-v3-runner@sha256:<digest>"
strategy_artifact: "registry/s4-ralli@sha256:<digest>"
execution_secret_ref: binance_demo_s4_trade
observer_secret_ref: binance_demo_s4_read
position_mode: HEDGE
margin_mode: ISOLATED
collateral_asset: USDT
capital_policy:
  enabled: false
  interval_seconds: 86400
  utc_anchor: "00:00:00Z"
  initial_capital: "400"
  hard_capital_maximum: "400"
  leverage_maximum: "3"
  hard_gross_maximum: "1200"
```

- [ ] RED: reject unknown keys, secret values, mutable tags, non-USDT collateral,
  leverage above 3, missing hard maxima, inferred compounding defaults, and any
  bootstrap state other than `ATTESTING`.
- [ ] Implement validation by extending the existing command; do not add a registry
  service or write PostgreSQL from `validate`.
- [ ] GREEN: `pytest -q -p no:cacheprovider tests/test_strategy_manifest_contract.py -x`.
- [ ] Regression: existing strategy CLI/authoring tests.
- [ ] Commit: `feat(strategy): define isolated account manifest contract`.

**Exit:** one schema represents deployment intent without credentials or mutable
runtime state.

### Task 2: Add versioned binding, deployment, and lifecycle schema

**Files:**
- Create: `alembic/versions/020_isolated_strategy_accounts.py`
- Create: `tests/accounting/test_020_isolated_strategy_accounts.py`
- Modify: `tests/accounting/test_release_lane.py`

Required relational contract:

```sql
strategy_account_bindings(
  id uuid primary key,
  strategy_id text not null,
  pool_id uuid not null,
  epoch_id uuid not null,
  environment text not null,
  account_fingerprint text not null,
  account_model_version smallint not null check (account_model_version = 2),
  state text not null check (state in ('ACTIVE','TOMBSTONED')),
  created_at timestamptz not null,
  tombstoned_at timestamptz
)
-- partial unique(strategy_id) and partial unique(account_fingerprint,environment)
-- where state='ACTIVE'

strategy_deployment_revisions(
  binding_id uuid, revision bigint, manifest_hash text, runner_image_digest text,
  strategy_artifact_digest text, config_hash text, execution_secret_ref text,
  observer_secret_ref text, nt_core_version text, actor text, reason text,
  created_at timestamptz, primary key(binding_id,revision)
)

strategy_lifecycle_revisions(
  binding_id uuid, generation bigint, desired_state text,
  previous_generation bigint, actor text, reason text, created_at timestamptz,
  primary key(binding_id,generation)
)

strategy_execution_attestations(
  binding_id uuid, generation bigint, signed_snapshot_id bigint,
  reconciliation_run_id uuid, identity_hash text, positions_count integer,
  regular_orders_count integer, algo_orders_count integer,
  pending_commands_count integer, position_margin numeric, open_order_margin numeric,
  execution_watermark text, successful_reconciliation boolean,
  observed_at timestamptz, created_at timestamptz
)
```

- [ ] RED static contracts for exact columns, partial uniqueness, append-only triggers,
  fixed search paths, ownership, PUBLIC revokes, role grants, and downgrade restoration.
- [ ] RED disposable-PG behavior: two ACTIVE bindings for one strategy/account fail;
  tombstone then new epoch succeeds; revision mutation/deletion fails; replay is exact.
- [ ] Implement SECURITY DEFINER writers with advisory-first binding/epoch locking and
  expected-generation CAS. Runtime roles get no direct table DML.
- [ ] Add upgrade/downgrade definition, ACL, dependency, and current-head tests.
- [ ] GREEN focused and all affected migration tests.
- [ ] Add 020 and its test hashes to the release manifest; do not build.
- [ ] Commit: `feat(accounting): add isolated strategy account bindings`.

**Exit:** isolated identity and lifecycle can be represented without rebinding or
mutating any active shared-account epoch.

### Task 3: Generate one runner-plus-observer strategy unit

**Files:**
- Modify: `ntv3/strategy/deploy.py`, `validate.py`, `_overlays.py`, `new.py`
- Modify: `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example`
- Modify: `tests/test_strategy_manifest_contract.py`
- Add focused CLI tests beside existing `tests/test_*strategy*` tests

- [ ] RED: inventory must select the service carrying `nautilus.strategy_id`, not
  the first service; duplicate strategy labels or missing observer fail.
- [ ] RED: generated runner mounts only its trade-key ref; observer mounts only its
  read-key ref; neither receives a treasury/withdrawal credential.
- [ ] RED: overlay uses image/artifact digests, account/pool identifiers, read-only
  filesystems, and no live product-code bind mount in production mode.
- [ ] Extend `_render_overlay` to generate exactly two services from the manifest:
  runner and the existing accounting-coordinator image configured for one pool.
- [ ] Preserve prepare-only default; remove/forbid `--force` for live manifests rather
  than allowing validation bypass. A later explicit manager action starts the unit.
- [ ] GREEN CLI and overlay tests; run `docker compose config` only against fake secret
  references and never start services.
- [ ] Commit: `feat(strategy): render isolated runner observer units`.

**Exit:** adding an account requires no fleet image change, shared secret, or new
service type.

### Task 4: Implement model-v2 observer settlement without renewable windows

**Files:**
- Create: `ops/accounting-coordinator/settlement.py`
- Modify: `ops/accounting-coordinator/main.py`, `repository.py`, `reconciliation.py`
- Modify: `nui/sdk/accounting_types.py`, `venue_binance.py`
- Extend: `tests/accounting/test_observation_coordinator.py`
- Extend: `tests/accounting/test_019_accounting_source_settlement.py` only with
  compatibility tests; do not edit migration 019

Pure decision contract:

```python
def isolated_account_state(*, identity_ok, mode_ok, source_fresh,
                           journal_complete, wallet_ties, margin_ties,
                           unknown_economics) -> str:
    if not identity_ok or not mode_ok or not source_fresh or unknown_economics:
        return "BLOCKED"
    if not journal_complete or not wallet_ties or not margin_ties:
        return "UNSETTLED"
    return "SETTLED"
```

`journal_complete` means all required pages succeeded, the durable source cursor is
monotonic, no pending/unvalued event remains, and the signed wallet/margin equations
tie. It never means merely that a query reached its requested end time.

- [ ] RED publication-lag sequence: wallet changes before income; state remains
  UNSETTLED, never opens/reopens a timed window, then becomes SETTLED after the exact
  durable event arrives.
- [ ] RED contradiction, stale/missing source, identity/mode mismatch, unknown income,
  cursor regression, restart, duplicate overlap, and correction replay.
- [ ] RED two observers for the same pool; advisory lock yields one exact journal and
  state result without duplicate events.
- [ ] Add explicit source-event identity and coverage evidence; never treat query end
  or `last_successful_fetch` alone as completeness.
- [ ] Dispatch by `account_model_version`: shared epochs continue through 019;
  isolated epochs use the three-state projection.
- [ ] GREEN focused coordinator, journal, income, cashflow, and restart tests.
- [ ] Commit: `feat(accounting): derive isolated account settlement`.

**Exit:** the recurring source-lag loop becomes a stable entry block, not repeated
BROKEN/recovery cycles.

## Chunk 2: Capital, lifecycle, and NT boundary

### Task 5: Add bounded per-account compounding and admission

**Files:**
- Create: `alembic/versions/021_account_capital_policy.py`
- Create: `ops/accounting-coordinator/capital_policy.py`
- Create: `tests/accounting/test_021_account_capital_policy.py`
- Modify: `ops/accounting-coordinator/main.py`, `repository.py`
- Modify: `nui/sdk/client.py` (current intent/snapshot/reservation client at
  `:499-640,1077-1209`)

Exact transition contract:

```python
negative = sum(x for x in newly_settled_signed_economics if x < 0)
positive = sum(x for x in newly_settled_signed_economics if x > 0)
C_raw = previous.C_raw + negative
pending_positive = previous.pending_positive + positive
if compounding_enabled and interval_due and settlement == "SETTLED":
    C_raw = min(hard_capital_maximum, C_raw + pending_positive)
    pending_positive = 0  # max-clamped excess remains nondeployable
C = max(0, min(hard_capital_maximum, C_raw))
E = max(0, C + min(unrealized_pnl, 0))
G = abs_marked_open_notional + pending_increasing_notional
admit = settlement == "SETTLED" and G_after <= min(hard_gross_maximum,
                                                     leverage_maximum * E)
```

`C_raw` remains signed. A loss below zero is a carried deficit; later positive
economics recover that deficit before deployable `C` can become positive again.

- [ ] RED policy missing/disabled/defaults, hard caps, leverage <=3, signed commission
  and funding, loss beyond zero, deficit recovery, corrections, unknown/non-USDT fee,
  positive/negative unrealized treatment, max-clamped profit, empty/no-op checkpoints,
  restart/replay, and delayed interval cadence.
- [ ] RED aggregate open+pending gross across symbols and hedge legs; reduce-only exits
  are exempt only when exact no-cross/no-flip proof exists.
- [ ] Define the first due time from the configured UTC anchor; after a delayed
  SETTLED application, calculate the next positive eligibility from that effective
  application time so catch-up cannot produce back-to-back increases.
- [ ] RED ceiling revision versus intent/order reservation in both commit orders under
  the same binding/epoch advisory lock and revision fence.
- [ ] Store immutable policy/revision/checkpoint rows. Do not call existing capital
  adjustment functions or create HOUSE/STRATEGY transfer postings.
- [ ] On a downward cap crossing, enter REDUCING, cancel pending increasing orders,
  keep their holds until cancellation/fill truth, grandfather open positions, and
  allow only exact exits.
- [ ] GREEN focused, reservation-concurrency, accounting, and release tests.
- [ ] Commit: `feat(risk): add bounded isolated account capital policy`.

**Exit:** compounding is bounded, replay-safe, and independent of virtual allocation.

### Task 6: Make manager the sole lifecycle writer

**Files:**
- Create: `nui/manager/lifecycle.py`
- Create: `tests/test_strategy_lifecycle_attestation.py`
- Modify: `nui/manager/routers/strategies_2.py`, `recovery_ops.py`, `manager.py`
- Modify: `nui/sdk/client.py`

Allowed transition spine:

```text
PROVISIONED → ATTESTING → HALTED ↔ RUNNING
RUNNING/HALTED/ATTESTING → REDUCING → ATTESTING → HALTED or RETIRED
```

- [ ] RED direct `RUNNING→HALTED` with exposure/orders/pending commands.
- [ ] RED startup with missing DB/control evidence: native state is forced to
  REDUCING before strategy callbacks; ACTIVE is never transiently observable.
- [ ] RED attestation with any nonzero position/order/algo-order/pending-command/
  margin field, failed reconciliation, stale identity, or newer execution watermark.
- [ ] Implement one expected-generation CAS writer. HALTED promotion consumes one
  fresh attestation with zero positions, zero regular/algo orders, zero pending work,
  zero margin liabilities, exact identity, and successful reconciliation.
- [ ] Separate desired state from observed container/heartbeat status. Container
  restart never changes desired state.
- [ ] Preserve entry pause semantics during transition, but stop treating the metadata
  pause bit as native risk authority.
- [ ] GREEN lifecycle, manager, recovery, restart, and permission-failure tests.
- [ ] Commit: `feat(lifecycle): centralize strategy desired state`.

**Exit:** only manager can change desired lifecycle; restart cannot fail open.

### Task 7: Consolidate emergency reduction and remove relay writers

**Files:**
- Modify: `ops/telegram-relay/bot_handler.py`, `kill_switch_daemon.py`,
  `auto_remediation.py`
- Modify: `nui/manager/routers/strategies_2.py`, `nui/sdk/client.py`
- Modify: corresponding kill-switch, pause, recovery, and auto-remediation tests

- [ ] RED S5/S8 permission-denied pause: no success watermark/cooldown is written;
  manager returns failed and retry remains eligible.
- [ ] RED emergency with working entry orders, partial fill, ambiguous cancel, algo
  order, hedge-mode net-flat gross exposure, and network loss after ACK.
- [ ] Route Telegram/automation to manager API. Remove relay direct strategy-table,
  command-table, lifecycle, Docker restart, and kill writes; retain notification.
- [ ] Emergency sequence: durable REDUCING → fence entries → cancel increasing regular
  and algo orders → reconcile partial fills → submit exact reduce-only exits → retain
  valid protection → attest → cancel residual protection after flat → HALTED CAS.
- [ ] Fleet kill is an audited fan-out with per-strategy results, never “atomic”.
- [ ] Do not mark complete from enqueue or HTTP success; require signed postcondition.
- [ ] GREEN relay/manager/SDK emergency suites and restart regression.
- [ ] Commit: `fix(lifecycle): make emergency reduction manager-owned`.

**Exit:** the observed relay privilege/cooldown defect is removed at its ownership
root, not repaired with another grant.

### Task 8: Introduce the public NautilusTrader runtime adapter

**Files:**
- Create: `nui/sdk/nt_runtime.py`, `tests/test_nt_runtime_adapter.py`
- Modify: `Nautilus_Strategies/strategies/run.py`
- Modify: `Nautilus_Strategies/strategies/shared/strategy_capital.py`
- Modify only active entry paths after REDs: S3/S4/S5/S6/S8/S11 and S1 if retained
- Audit/remove later: `strategies/shared/sidecar_instrument_provider.py` private hooks

Minimum public surface:

```python
class NTRuntimeAdapter(Protocol):
    def apply_desired_state(self, state, generation) -> None: ...
    def reconcile(self) -> ReconciliationResult: ...
    def submit_entry(self, intent, order) -> None: ...
    def submit_exact_exit(self, account_id, position_id, position_side, order) -> None: ...
    def cancel_increasing_orders(self) -> CancelResult: ...
    def execution_attestation(self) -> ExecutionAttestation: ...
```

- [ ] RED bans private imports, `node.kernel` mutation, cached-factory monkeypatches,
  and direct core state writes outside the adapter.
- [ ] RED parity for multiple pre-reflection entries, lists/brackets, partial/reject/
  cancel races, restart/external orders, save/load, unavailable DB/control, and all
  current entry adapters.
- [ ] RED hedge-mode exit requires account, PositionId, positionSide, reduce_only, and
  `would_reduce_only`; absent identity blocks rather than using aggregate net direction.
- [ ] Preserve synchronous ENTRY_INTENT live/enforce behavior and observe fallback;
  all exits bypass intent persistence.
- [ ] Integrate adapter on the current pinned core first. Do not upgrade or edit core.
- [ ] GREEN NT adapter tests, all affected strategy suites, and compatibility matrix.
- [ ] Commit NT-V3 and Strategies separately with exact cross-repo hashes in ledger.

**Exit:** all core coupling is behind one versioned public contract on the existing
core/image.

### Task 9: Replace unsigned drawdown authority with signed account series

**Files:**
- Create: `ops/accounting-coordinator/drawdown.py`
- Modify: `ops/telegram-relay/kill_switch_daemon.py`
- Modify: `nui/manager/routers/strategies.py`, `routers/reports.py`
- Modify: `ops/accounting-coordinator/ledger.py`, `repository.py`
- Extend: drawdown, accounting API, and S11 regression tests

- [ ] RED stale runner equity (the observed S11 298.97 versus live ~405 case) cannot
  trigger account drawdown.
- [ ] Compute cash-flow-adjusted marked equity from signed wallet + signed unrealized;
  exclude contributions/reductions/sweeps; include signed fees/funding/trade PnL.
- [ ] Store timezone, session boundary, baseline, reset reason, snapshot/run IDs, and
  source as-of. Realized-only equity remains diagnostic.
- [ ] Spot/S11 remains unavailable until inventory, opening cost basis, and transfer
  valuation are complete; unavailable never falls back to registry equity.
- [ ] Make the observer persist the signed drawdown projection and manager consume it
  for lifecycle decisions. Relay only reports the result; it does not calculate or
  actuate drawdown.
- [ ] GREEN Futures and Spot drawdown tests, reports/API tests, and decisive UI frames
  if output changes.
- [ ] Commit: `fix(risk): derive drawdown from signed account equity`.

**Exit:** account safety cannot be driven by stale heartbeat/registry rows.

## Chunk 3: Canary, cutover, simplification, and core upgrade

### Task 10: Build offline release gates and a manual canary packet

**Files:**
- Modify: `scripts/test-accounting-release.sh`
- Modify: `tests/accounting/test_release_lane.py`
- Create: `docs/superpowers/startup/usdtm-subaccount-migration/manual-demo-canary.md`
- Create: `docs/superpowers/startup/usdtm-subaccount-migration/manual-treasury-window.md`

- [ ] Add a shared prebuild gate invoked by every build-capable action. It runs 020/
  021, manifest, lifecycle, observer, capital, adapter, Strategies, and compatibility
  tests before the first build.
- [ ] Bind exact NT-V3/Strategies heads, trees, source hashes, immutable migrations,
  manifest hashes, image materials, and wheel digest.
- [ ] Prove standalone runner/observer builds cannot bypass semantic tests.
- [ ] Write a manual Binance checklist without secrets: entitlement, account UID,
  USDT-M/Spot product, single-asset mode, position mode, isolated margin, key
  permissions, IP restrictions, flat/orderless proof, initial $400 policy, and rollback.
- [ ] Treasury runbook requires REDUCING → cancel increases → flat/orderless attested
  HALTED → predeclared asset/direction/amount/expiry → user action in Binance → observed
  classification → SETTLED before activation.
- [ ] Run the full offline gate and both sequential reviews. Stop before build.
- [ ] Commit: `test(release): gate isolated account artifacts`.

**Exit:** offline evidence is complete and no external action has occurred.

### Task 11: Run one separately authorized flat demo canary

**External gate:** stop and request explicit user authorization. The user manually
creates/enables/funds the demo sub-account and keys. Never display secret values.

- [ ] Capture preflight: exact heads/trees, clean worktrees, no target tags/containers,
  zero build cache requirement if prescribed, account entitlement, and rollback packet.
- [ ] Build exactly one reviewed runner artifact and reuse the existing coordinator
  image unless its source changed; record digests/labels/materials.
- [ ] User provides trade/read key refs and performs any Binance transfer/reset.
- [ ] Independently attest identity, environment, flat positions, zero regular/algo
  orders, isolated single-asset mode, position mode, leverage, and eligible $400.
- [ ] Start ATTESTING/REDUCING; native reconcile; promote to HALTED only by CAS; require
  accounting SETTLED; then explicitly activate.
- [ ] Exercise intent, entry, fill, commission, funding, partial/reject/cancel, restart,
  emergency reduction, bounded capital, and signed drawdown without changing strategy
  signals/sizing.
- [ ] Observe for the separately approved duration. Any identity, accounting, order,
  hedge-exit, or lifecycle discrepancy stops the canary and leaves it REDUCING/HALTED.
- [ ] Retain raw logs, signed DB extracts, image inventory, and cleanup proof.
- [ ] Commit evidence only after independent review.

**Exit:** one isolated demo strategy proves the physical boundary on the unchanged
core. This does not authorize fleet migration.

### Task 12: Implement idempotent add, upgrade, treasury-window, and remove workflows

**Files:**
- Add: `ntv3/strategy/upgrade.py`, `ntv3/strategy/remove.py`
- Modify: `ntv3/strategy/deploy.py`, `_lifecycle.py`, `_manager_client.py`
- Modify: manager lifecycle routes and focused CLI/API tests

- [ ] Add: validate manifest → write immutable revision → generate unit → ATTESTING →
  reconcile → flat HALTED → SETTLED → explicit activate.
- [ ] Upgrade: REDUCING → cancel increases → preserve exits → flat when required →
  digest replacement → ATTESTING/reconcile → prior desired state.
- [ ] Remove: RETIRING/REDUCING → cancel/exit/reconcile → flat HALTED → revoke key →
  user sweep → SETTLED/close epoch → remove unit → tombstone binding.
- [ ] Make every step replay-idempotent with expected binding/generation/revision.
- [ ] RED interruption after each step, duplicate invocation, stale generation, missing
  secret ref, wrong digest, unclassified transfer, and observer unavailable.
- [ ] No workflow deletes history or automatically executes treasury.
- [ ] GREEN CLI/API/lifecycle tests and one offline simulated end-to-end workflow.
- [ ] Commit: `feat(strategy): add isolated lifecycle workflows`.

**Exit:** strategy count can change without fleet rebuild/restart or shared-account
mutation.

### Task 13: Perform the globally quiescent shared-account cutover

**External gate:** stop and request a separate user-approved maintenance window.

- [ ] Block all legacy entries while preserving reviewed exits.
- [ ] Cancel/resolve every regular/algo order and reconcile the entire shared account
  flat/orderless; one-strategy flatness is insufficient.
- [ ] Close every legacy allocation epoch and retain signed final reports.
- [ ] User manually transfers approved capital to isolated accounts through declared
  treasury windows.
- [ ] Open model-v2 account-owned epochs; never copy virtual wallets as PnL history.
- [ ] Activate one strategy at a time with independent observation and rollback.
- [ ] Migrate S11 only after Spot inventory/cost-basis authority is complete.
- [ ] Stop on any mixed ownership, account identity drift, or unexplained order.

**Exit:** no supposedly exclusive account contains a second owner or inherited virtual
history.

### Task 14: Stop virtual-account writes for model-v2 epochs

**Files:**
- Create: `alembic/versions/022_account_model_v2_dispatch.py`
- Create: `tests/accounting/test_022_account_model_v2_dispatch.py`
- Modify: coordinator attribution/funding paths and model-dispatched report readers

- [ ] RED model-v2 epochs must create zero allocation vectors/revisions, HOUSE splits,
  cross-strategy claims, reclassifications, funding allocations, virtual wallets,
  symbol leases, or bootstrap claims.
- [ ] RED model-v1 golden fixtures remain byte-identical and fully queryable.
- [ ] Preserve raw evidence, journal/corrections, order/fill identity, baselines,
  transfers, reconciliation, capital risk, and closed history.
- [ ] Dispatch readers/writers by immutable account model version; never infer from
  date, strategy ID, or table emptiness.
- [ ] Do not drop legacy tables or rewrite old migrations.
- [ ] GREEN all accounting/report/UI/release lanes and golden historical reports.
- [ ] Commit: `refactor(accounting): retire virtual writes for isolated accounts`.

**Exit:** new accounts use the simpler ownership model while old reports remain exact.

### Task 15: Optional non-treasury provisioning assistance

Begin only if manual provisioning is stable and the account tier exposes documented
APIs. Otherwise retain the manual runbook and mark this task not applicable.

- [ ] RED idempotent locate/create, product enablement, restricted key creation,
  secret-store write, fingerprint verification, replay, rate limit, and partial failure.
- [ ] Never return/log keys and never grant transfer/withdrawal permission.
- [ ] Do not add browser automation or a provisioning microservice.
- [ ] NT-V3 may open/wait on a treasury window but never performs the transfer.
- [ ] Commit separately from trading/accounting behavior.

**Exit:** assistance is smaller and safer than the manual workflow, or it is rejected.

### Task 16: Upgrade to official NautilusTrader last

**External gate:** all isolated-account migrations, lifecycle consolidation, and
model-v2 write retirement must be stable and reviewed first. Require a final stable
release; no real-money RC.

- [ ] Freeze current adapter compatibility traces and rollback image.
- [ ] Run the complete adapter matrix against the pinned official wheel in CI/demo.
- [ ] Prove account routing, pending-margin accounting, order lists, hedge exits,
  reconciliation coverage, state save/load, and unavailable dependencies.
- [ ] Build one content-addressed wheel/base image and one flat demo canary.
- [ ] Upgrade one flat strategy unit; never combine with account migration.
- [ ] Roll back using the unchanged adapter contract.
- [ ] Remove the vendored core and private factory/provider patches only after parity.
- [ ] Update `nautilus_core/PATCHES.md`/vendor documentation to an exact active-patch
  manifest or delete the fork documentation when the fork is removed.

**Exit:** core version is a replaceable pinned dependency behind public interfaces,
not a platform-wide source merge.

## 6. Final regression and acceptance matrix

Before any real-money activation, all rows must have retained evidence:

| Invariant | Required proof |
|---|---|
| Exclusive ownership | signed binding; one ACTIVE strategy/account; no external/manual orders |
| Identity | environment, UID/fingerprint, account kind, asset, modes and epoch exact |
| Accounting | raw event replay, signed wallet and margin tie, unknown events block |
| Publication lag | stable UNSETTLED then SETTLED; no renewable-window/BROKEN loop |
| Capital | signed deficit, interval cadence, hard caps, aggregate open+pending gross |
| Entry | exact intent ID/quantity/notional; live/enforce failure blocks; exits exempt |
| Emergency | REDUCING first, increasing orders cancelled, partial fills reconciled |
| HALTED | fresh fenced zero position/order/pending/margin attestation |
| Hedge mode | exact account/PositionId/positionSide/no-cross/no-flip |
| Restart | desired state restored before callbacks; unknown state never ACTIVE |
| Drawdown | signed cash-flow-adjusted marked equity; no registry fallback |
| Treasury | user-only Binance action; predeclared flat window; classified settlement |
| Strategy lifecycle | add/upgrade/remove replay-idempotent and per-unit |
| Historical reports | model-v1 golden outputs unchanged |
| Deployment | immutable digests; no product bind mount or `latest` release proof |
| NT upgrade | public adapter parity and rollback on final stable release |

## 7. Commands required at every final offline checkpoint

Run from a persistent shell with `set -Eeuo pipefail`; change directories explicitly.
Exact node lists grow as tasks add tests, but may never omit these boundaries:

```bash
cd "$NT_WORKTREE"
pytest -q -p no:cacheprovider \
  tests/accounting/test_020_isolated_strategy_accounts.py \
  tests/accounting/test_021_account_capital_policy.py \
  tests/accounting/test_022_account_model_v2_dispatch.py \
  tests/accounting/test_observation_coordinator.py \
  tests/test_strategy_manifest_contract.py \
  tests/test_strategy_lifecycle_attestation.py \
  tests/test_nt_runtime_adapter.py \
  tests/migration/test_isolated_account_compatibility.py -x
pytest -q -p no:cacheprovider tests/accounting -x
pytest -q -p no:cacheprovider tests/accounting/test_release_lane.py -x
ruff check <all changed Python files>
python -m py_compile <all changed Python files>
bash -n scripts/test-accounting-release.sh
bash scripts/test-accounting-release.sh --check-planned phase4
bash scripts/test-accounting-release.sh --verify-build-inputs phase4
git diff --check
git status --short

cd "$STRATEGIES_WORKTREE"
pytest -q -p no:cacheprovider <all affected strategy/shared/adapter suites> -x
ruff check --select E9,F63,F7,F82 <all changed strategy Python files>
python -m py_compile <all changed strategy Python files>
git diff --check
git status --short
```

Disposable PostgreSQL tests must assert zero residual containers. UI changes require
the screenshot protocol. Build lanes run only after their task's explicit checkpoint.
Runtime/demo/live steps never run merely because offline tests passed.

## 8. Rollback packets

Every deployable task must retain:

- exact previous and new image/wheel/artifact digests;
- manifest/deployment/lifecycle generations;
- database upgrade and safe downgrade proof;
- account/epoch state and signed snapshot/reconciliation IDs;
- active orders/positions/protection classification;
- secret references and revocation status without secret values;
- rollback commands that return to the previous reviewed desired state;
- proof rollback does not merge isolated accounts or rewrite history.

Before isolated epoch activation, rollback may return to the reviewed shared-account
deployment only while its legacy epoch remains open and globally consistent. After an
isolated epoch opens, rollback halts/reconciles/closes that isolated epoch; it never
merges balances or history back into the shared account.

## 9. Completion definition

The program is complete only when:

- every retained strategy has one exclusive signed account binding and immutable unit;
- add/upgrade/remove affects only the selected strategy;
- lifecycle and accounting have one authority each;
- source lag produces UNSETTLED rather than recurring false incidents;
- bounded compounding and drawdown use signed account evidence;
- model-v2 epochs create no shared virtual-owner records;
- legacy reports remain reproducible;
- the final stable official NT release passes the adapter matrix and rollback canary;
- no product-code bind mounts, operational `latest` tags, shared trading keys, relay
  lifecycle writes, or private core hooks remain in the real-money path.

Do not begin the next task until the current task's two reviews are clean and its
handover explicitly identifies the next safe prerequisite.
