# NT-V3 Per-Strategy Binance Sub-Account Master Implementation Plan

**Adversarial correction revision:** 2026-11-22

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
- the independently approved second-audit correction at NT-V3 `00e1a2a`;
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
image publication, restart, mode change, order action, or live deployment. Task 13
(demo canary), Task 14 (positive-finality policy), Task 16 (shared-account cutover),
and Task 18 (core upgrade) each
require a fresh explicit user authorization after their offline exit gate passes. If
implementation discovers that one account cannot be
exclusively owned by one strategy, exact hedge-leg reduction cannot be proved, or
Binance sub-account entitlement is unavailable, stop and return to design review.

Never edit immutable migrations `014`, `015`, `016`, or `019`. Revision 016
reservation/claim/lease writers remain model-v1 only; model-v2 receives a new
account-owned admission hold. New behavior starts in new revisions. Never use
`latest` as release evidence. Never mix an account-model cutover with a
NautilusTrader version upgrade.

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
| Virtual ownership | `alembic/versions/014_extend_strategy_accounting.py:624-648,955-1278,1523-1738` and `016_fixed_capital_reservations.py:2075-2328` add intents, allocations, reservations, and leases | Keep intent evidence and model-v1 readers; database-disable every virtual-owner/016 writer for model-v2 before activation |
| Entry evidence | `Nautilus_Strategies:strategies/shared/strategy_capital.py:1072-1305` persists `ENTRY_INTENT` and blocks live/enforce on failure | Preserve behavior exactly; it is audit/admission evidence, not ownership authority |
| Lifecycle | `nui/manager/routers/strategies_2.py:206-335` can write HALTED directly and later asks the operator to halt after flatten | Replace with durable REDUCING and one fenced attestation-to-HALTED CAS |
| Runner recovery | `nui/sdk/client.py:2205-2216,2447-2648,4971-5030` restores a pause flag, while the core starts ACTIVE | Load desired lifecycle before callbacks and force ATTESTING/REDUCING on missing evidence |
| Relay control | `ops/telegram-relay/kill_switch_daemon.py:410-432,660-673` writes pause/cooldown state; `auto_remediation.py:136-196` directly restarts containers | Route requests through manager; relay becomes notification/client only |
| Core safety | `nautilus_core/nautilus_trader/risk/engine.pyx:1250-1292` denies all HALTED submits and uses net-direction REDUCING checks; `:477-486` checks reduce-only only when `position_id` exists | Backport the exact-leg predicate into RiskEngine and keep account/PositionId/positionSide/no-flip plus outstanding-leaves checks in the adapter; never bypass native risk |
| Native reconciliation | `nautilus_core/nautilus_trader/live/execution_client.py:451-528` can complete with partial report types; completion is not proof of success | Attestation requires an explicit successful generation and coverage, not merely `reconciliation_active=false` |
| Legacy reservation coupling | revision 016 requires `strategy_instrument_claims` and symbol leases for every reservation | Dispatch revision 016 writers to model-v1 only; add claim-free account-owned holds for model-v2 |
| Core version delta | v1.224 REDUCING uses aggregate net direction; upstream `056f31e` validates an exact single PositionId but still defaults/resets ACTIVE and can continue after incomplete reconciliation warnings | Backport only the exact-leg predicate before lifecycle work; retain independent bootstrap and typed-attestation gates |
| Release gate | `scripts/test-accounting-release.sh:1378-1434,1852-1912` and `tests/accounting/test_release_lane.py:982-1119` protect all build-capable Task 4.7 paths | Extend the shared prebuild gate; no isolated build bypass |

### Frozen source-level cross-platform check

These comparisons are pinned implementation baselines, not marketing feature claims.
They validate selected patterns but do not substitute for NT-V3's signed settlement or
durable lifecycle proof.

| Platform/source baseline | Transferable proof | Boundary retained in this plan |
|---|---|---|
| Freqtrade [`a025e7f`](https://github.com/freqtrade/freqtrade/tree/a025e7fb3b3acf0e90fd86a9f597aea5b528e1b7) | Leveraged bots are documented as account-exclusive; multi-instance operation separates config/database/ports; startup defaults stopped and refreshes known orders ([leverage](https://github.com/freqtrade/freqtrade/blob/a025e7fb3b3acf0e90fd86a9f597aea5b528e1b7/docs/leverage.md#L3-L5), [advanced setup](https://github.com/freqtrade/freqtrade/blob/a025e7fb3b3acf0e90fd86a9f597aea5b528e1b7/docs/advanced-setup.md#L7-L57), [startup](https://github.com/freqtrade/freqtrade/blob/a025e7fb3b3acf0e90fd86a9f597aea5b528e1b7/freqtrade/freqtradebot.py#L163-L200)) | Keep one account/process/database authority per strategy, but enumerate venue-wide unknown work; Freqtrade's DB-known refresh and Hedge-mode rejection are not sufficient reconciliation or exit proofs. |
| Hummingbot [`3351ada`](https://github.com/hummingbot/hummingbot/tree/3351adad0a09f6a57a202219d3e52fe794672421) | Binance Hedge closes use the exact `positionSide` and omit wire `reduceOnly`; ambiguous 503 ACK stays tracked as unknown; proposed orders reserve collateral as a batch ([wire mapping](https://github.com/hummingbot/hummingbot/blob/3351adad0a09f6a57a202219d3e52fe794672421/hummingbot/connector/derivative/binance_perpetual/binance_perpetual_derivative.py#L231-L284), [order tracker](https://github.com/hummingbot/hummingbot/blob/3351adad0a09f6a57a202219d3e52fe794672421/hummingbot/connector/client_order_tracker.py#L221-L301), [budget checker](https://github.com/hummingbot/hummingbot/blob/3351adad0a09f6a57a202219d3e52fe794672421/hummingbot/connector/budget_checker.py#L38-L105)) | Preserve logical local reduce-only, deterministic UNKNOWN_SUBMISSION reconciliation, and batch/pending holds; do not copy startup-before-restore or shutdown/cancel-as-flatness behavior. |
| LEAN [`32a302a`](https://github.com/QuantConnect/Lean/tree/32a302a9a0fde64c0435798c0c4cb2c2309873ed) | Brokerage cash, all positions, and open orders load before runtime; projected exposure includes open-order remainder; reduction is ordered before increases ([startup import](https://github.com/QuantConnect/Lean/blob/32a302a9a0fde64c0435798c0c4cb2c2309873ed/Engine/Setup/BrokerageSetupHandler.cs#L314-L331), [pending exposure](https://github.com/QuantConnect/Lean/blob/32a302a9a0fde64c0435798c0c4cb2c2309873ed/Engine/TransactionHandlers/BrokerageTransactionHandler.cs#L838-L854)) | Reconcile before callbacks and count pending once, but reject unknown external work instead of adopting it; do not copy generic net liquidation or self-resetting drawdown ([drawdown reset](https://github.com/QuantConnect/Lean/blob/32a302a9a0fde64c0435798c0c4cb2c2309873ed/Algorithm.Framework/Risk/MaximumDrawdownPercentPortfolio.cs#L52-L84)). |

No inspected platform proves venue publication completeness, correction-aware capital,
or a signed flat/orderless attestation. Tasks 5–10 therefore remain NT-V3-specific
hard gates rather than claims of external-platform parity.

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

runner: current authority tuple + model-v2 hold → serialized public NT adapter
        → native RiskEngine → one LiveNode → one Binance account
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
  deployment, credential, observer ownership, lifecycle/recovery goal, execution
  attestation, settlement episode/revision, and ACL objects.
- `alembic/versions/021_account_capital_policy.py` — bounded compounding revisions,
  event dispositions, treasury revisions, claim-free account admission holds, and
  atomic admission functions.
- `alembic/versions/022_account_model_v2_dispatch.py` — model-version-dispatched
  readers and prohibition of new virtual-owner writes for model-v2 epochs.
- `nui/sdk/nt_runtime.py` — the only NT-specific runtime adapter used by strategies.
- `nui/manager/lifecycle.py` — desired-state transitions and attestation CAS.
- `ops/accounting-coordinator/evidence_generation.py` — fenced sequential venue-read
  generations and coverage hashes.
- `ops/accounting-coordinator/settlement.py` — pure model-v2 three-state decision.
- `ops/accounting-coordinator/capital_policy.py` — pure signed compounding transition.
- `ops/accounting-coordinator/drawdown.py` — pure signed account drawdown projection.
- `ops/accounting-coordinator/spot_authority.py` — signed Spot inventory, opening-cost-
  basis, and transfer-valuation authority.
- `tests/accounting/test_020_isolated_strategy_accounts.py`.
- `tests/accounting/test_021_account_capital_policy.py`.
- `tests/accounting/test_022_account_model_v2_dispatch.py`.
- `tests/accounting/test_evidence_generation.py`.
- `tests/accounting/test_settlement_projection.py`.
- `tests/accounting/test_spot_authority.py`.
- `tests/test_strategy_manifest_contract.py`.
- `tests/test_strategy_add_goal.py`.
- `tests/test_strategy_lifecycle_attestation.py`.
- `tests/test_nt_runtime_adapter.py`.
- `tests/test_core_reducing_backport_contract.py`.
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
- `nautilus_core/nautilus_trader/risk/engine.pyx`,
  `nautilus_core/tests/unit_tests/risk/test_engine.py`, and
  `nautilus_core/PATCHES.md` only for the temporary exact-leg REDUCING backport.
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
| Keep | pool/epoch, signed identity/snapshots, raw venue events, journal/corrections, overlap ingestion, reconciliation, order/fill IDs, native NT cache/portfolio/reconciliation, exact intent evidence, historical readers; revision 016 only for model-v1 |
| Reduce to one authority | lifecycle writes in manager; accounting authority in the per-account observer; NT coupling in `nui/sdk/nt_runtime.py` |
| Stop writing for model-v2 before activation | virtual allocation vectors, HOUSE/RESERVE ownership splits, revision 016 reservations, cross-strategy claims/reclassification, funding allocation, virtual wallets, cross-strategy leases/bootstrap claims |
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
account_mode: SINGLE_ASSET
account_fingerprint: "sha256:<expected-signed-identity>"
pool_key: s4_ralli_v1_demo_usdtm
bootstrap_state: ATTESTING
runner_image: "registry/nt-v3-runner@sha256:<digest>"
strategy_artifact: "registry/s4-ralli@sha256:<digest>"
execution_secret_version_ref: binance_demo_s4_trade_v1
observer_secret_version_ref: binance_demo_s4_read_v1
position_mode: HEDGE
margin_mode: ISOLATED
collateral_asset: USDT
instruments:
  BTCUSDT:
    margin_mode: ISOLATED
    leverage_maximum: "3"
capital_policy:
  enabled: false
  interval_seconds: 86400
  utc_anchor: "00:00:00Z"
  initial_capital: "400"
  hard_capital_maximum: "400"
  leverage_maximum: "3"
  hard_gross_maximum: "1200"
```

The schema is discriminated by `account_kind`. The example above is the Futures
variant. S11 keeps all common identity/digest/secret/bootstrap fields but replaces the
Futures-only portion with this Spot variant:

```yaml
account_kind: SPOT
account_mode: CASH
quote_asset: USDT
instruments:
  BTCUSDT:
    base_asset: BTC
    quote_asset: USDT
spot_authority:
  inventory_assets: [BTC, USDT]
  opening_cost_basis_policy: SIGNED_EPOCH_OPEN
  transfer_valuation_policy_version: spot-usdt-v1
capital_policy:
  enabled: false
  initial_capital: "400"
  hard_capital_maximum: "400"
  hard_inventory_notional_maximum: "400"
```

Spot omits `position_mode`, `margin_mode`, collateral/leverage fields, and Futures
gross-leverage policy. Futures omits `spot_authority`, inventory/cost-basis fields, and
Spot notional policy.

- [ ] RED common: reject unknown keys, secret values, mutable tags, an empty/undeclared
  instrument universe, inconsistent instrument-policy hashes, missing hard maxima,
  inferred compounding defaults, and any bootstrap state other than `ATTESTING`.
- [ ] RED Futures variant: require FUTURES/SINGLE_ASSET/USDT, HEDGE, per-symbol ISOLATED
  margin, per-symbol and policy leverage no greater than 3, and hard gross maximum;
  reject every Spot-only field.
- [ ] RED Spot variant: require SPOT/CASH, declared quote/inventory assets, signed epoch-
  opening cost-basis policy, transfer-valuation policy version, and hard inventory-
  notional maximum; reject position/margin/collateral/leverage/Futures-gross fields.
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
  account_model_version smallint not null check (account_model_version = 2),
  environment text not null, account_kind text not null,
  expected_account_mode text not null, collateral_asset text, quote_asset text,
  expected_position_mode text, expected_margin_mode text,
  expected_instrument_policy_hash text not null, spot_authority_policy_hash text,
  state text not null check (state in ('ACTIVE','TOMBSTONED')),
  created_at timestamptz not null,
  tombstoned_at timestamptz
)
-- composite FK(epoch_id,pool_id) -> accounting_epochs(id,pool_id)
-- partial unique(strategy_id), unique(pool_id), and unique(epoch_id)
-- where state='ACTIVE'; signed physical identity is derived from accounting_pools and
-- exact identity/modes/flatness/orderlessness must be verified before insertion
-- product CHECK: FUTURES requires SINGLE_ASSET/USDT/HEDGE/ISOLATED and null Spot
-- authority; SPOT requires CASH/quote asset/Spot authority and null Futures fields

strategy_bootstrap_goals(
  goal_id uuid primary key, strategy_id text not null, operation_identity text not null,
  pool_id uuid not null, expected_identity_hash text not null, manifest_hash text not null,
  created_at timestamptz not null,
  unique(strategy_id,operation_identity), unique(pool_id)
)

strategy_bootstrap_goal_revisions(
  goal_id uuid, revision bigint, status text, observer_lease_identity text,
  signed_snapshot_id bigint, bootstrap_attestation_id uuid, evidence_hash text,
  actor text, reason text, created_at timestamptz,
  primary key(goal_id,revision)
)

strategy_bootstrap_attestations(
  id uuid primary key, goal_id uuid not null, pool_id uuid not null,
  observer_secret_version_ref text not null, signed_snapshot_id bigint not null,
  identity_hash text not null, account_kind text not null, account_mode text not null,
  collateral_asset text, quote_asset text, position_mode text, collateral_mode text,
  instrument_policy_hash text not null, spot_authority_policy_hash text,
  coverage_version smallint not null, coverage jsonb not null,
  observed_from timestamptz not null, observed_through timestamptz not null,
  evidence_hash text not null, unique(goal_id,evidence_hash)
)

strategy_deployment_revisions(
  binding_id uuid, revision bigint, manifest_hash text, runner_image_digest text,
  strategy_artifact_digest text, config_hash text, nt_core_version text,
  patch_manifest_hash text,
  instrument_policy_hash text, actor text, reason text,
  created_at timestamptz, primary key(binding_id,revision)
)

strategy_credential_revisions(
  binding_id uuid, revision bigint, purpose text, pool_id uuid,
  secret_version_ref text,
  expected_permission_hash text, signed_snapshot_id bigint, identity_hash text,
  verified_at timestamptz, created_at timestamptz,
  primary key(binding_id,revision)
)

strategy_lifecycle_revisions(
  binding_id uuid, generation bigint, desired_state text,
  previous_generation bigint, deployment_revision bigint,
  execution_credential_revision bigint, observer_credential_revision bigint not null,
  terminal_latch boolean, actor text, reason text,
  created_at timestamptz,
  primary key(binding_id,generation)
)

strategy_recovery_goals(
  goal_id uuid primary key, binding_id uuid not null, operation_identity text not null,
  goal_kind text not null, created_at timestamptz not null,
  unique(binding_id,operation_identity)
)

strategy_recovery_goal_revisions(
  goal_id uuid, revision bigint, lifecycle_generation bigint,
  status text, evidence_hash text,
  actor text, reason text, created_at timestamptz,
  primary key(goal_id,revision)
)

strategy_observer_assignment_revisions(
  binding_id uuid, revision bigint, deployment_revision bigint, role text,
  instance_id text, state text, evidence_hash text, created_at timestamptz,
  primary key(binding_id,revision)
)

strategy_execution_attestations(
  id uuid primary key, binding_id uuid, attestation_generation bigint,
  lifecycle_generation bigint, deployment_revision bigint,
  execution_credential_revision bigint, observer_credential_revision bigint,
  signed_snapshot_id bigint,
  reconciliation_run_id uuid, pool_id uuid, epoch_id uuid,
  currency text, asset text, identity_hash text, mode_hash text,
  coverage_version smallint, coverage jsonb, evidence_hash text,
  observed_from timestamptz, observed_through timestamptz, created_at timestamptz,
  unique(binding_id,attestation_generation)
)

strategy_settlement_episodes(
  id uuid primary key, binding_id uuid, pool_id uuid, epoch_id uuid,
  episode_kind text, first_observed_at timestamptz, coverage_policy_version bigint,
  created_at timestamptz
)

strategy_settlement_revisions(
  episode_id uuid, revision bigint, binding_id uuid, pool_id uuid, epoch_id uuid,
  currency text, asset text, state text, signed_snapshot_id bigint,
  reconciliation_run_id uuid, journal_checkpoint text, coverage jsonb,
  source_from timestamptz, source_through timestamptz, evidence_hash text,
  actor text, reason text, created_at timestamptz,
  primary key(episode_id,revision)
)
```

- [ ] **Step 1 — RED schema text:** assert every column, composite FK, unique index,
  state check, finite numeric check, fixed `search_path`, owner, revoke, and grant.
- [ ] **Step 2 — run RED:**
  `pytest -q -p no:cacheprovider tests/accounting/test_020_isolated_strategy_accounts.py -x`;
  retain the first expected missing-revision failure.
- [ ] **Step 3 — RED behavior:** in disposable PostgreSQL, reject duplicate ACTIVE
  strategy/pool/epoch ownership, ACTIVE binding without a matching signed bootstrap
  attestation, cross-pool epoch references,
  mode/instrument-policy drift, FUTURES/SPOT cross-product or nullability violations,
  contradictory attestation generations, ambiguous or
  mismatched purpose-specific credential revisions, a second stable identity row for
  one recovery goal, mismatched snapshot/reconciliation domains, direct DML,
  mutation/deletion, and non-finite evidence numerics.
- [ ] **Step 4 — implement 020:** use protected SECURITY DEFINER writers and the global
  lock order `pool → epoch → binding → lifecycle → capital → hold/order`.
- [ ] **Step 4a — non-authoritative bootstrap:** bootstrap goal/attestation rows reserve
  workflow identity but authorize no trading or accounting. Their protected writer
  accepts a signed snapshot plus typed identity/mode/flat/orderless coverage for an
  unbound pool; one transaction later consumes it to create the ACTIVE binding.
- [ ] **Step 4b — typed evidence validation:** protected writers validate the complete
  versioned coverage JSON shape and reject unknown/missing categories; JSON is storage,
  not an excuse for application-only integrity.
- [ ] **Step 5 — evidence FKs:** bootstrap, credential, and attestation rows carry
  `pool_id` and
  reference `venue_account_snapshots(id,pool_id)`; settlement rows carry
  `pool_id,epoch_id,currency,asset` and reference the complete reconciliation domain
  `(id,pool_id,epoch_id,currency,asset)`. Credential revisions are globally monotonic
  per binding under `primary key(binding_id,revision)`; lifecycle and attestations FK
  the exact execution and observer revision numbers and protected writers verify each
  referenced row's purpose. Never select “latest favorable” evidence.
- [ ] **Step 6 — observer ownership:** add append-only ACTIVE/STANDBY assignment
  revisions and a protected heartbeat/lease projection; an unexpected lock loser is
  unhealthy and cannot write evidence.
- [ ] **Step 7 — downgrade:** permit downgrade only when every relation introduced by
  020 is empty, explicitly including bootstrap goals/revisions/attestations and any
  unbound-pool workflow record. A failed pre-binding bootstrap is retained evidence and
  therefore blocks downgrade. Otherwise raise deterministically without deleting rows.
- [ ] **Step 8 — GREEN:** rerun focused migration tests, then current 011/012/016/019
  suites and release-lane manifest checks.
- [ ] **Step 9 — review/commit:** record exact schema/ACL hashes and commit
  `feat(accounting): add isolated account authority schema`.
- [ ] Commit: `feat(accounting): add isolated strategy account bindings`.

**Exit:** physical exclusivity and every lifecycle/accounting authorization evidence
generation are durable, noncontradictory, and append-only without rebinding or
mutating an active shared-account epoch.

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
- [ ] RED: credentials are immutable secret-version references, expected permissions
  are hashed, exactly one observer is ACTIVE, and any standby is explicitly STANDBY.
- [ ] RED: overlay uses image/artifact digests, account/pool identifiers, read-only
  filesystems, and no live product-code bind mount in production mode.
- [ ] RED: Futures instruments carry per-symbol leverage/margin policy; Spot instruments
  carry base/quote inventory, signed opening-cost-basis, transfer-valuation, and hard
  inventory-notional authority. Cross-product fields fail validation. Initial automatic
  positive compounding is disabled for the first canary.
- [ ] Extend `_render_overlay` to generate exactly two services from the manifest:
  runner and the existing accounting-coordinator image configured for one pool.
- [ ] Preserve prepare-only default; remove/forbid `--force` for live manifests rather
  than allowing validation bypass. A later explicit manager action starts the unit.
- [ ] GREEN CLI and overlay tests; run `docker compose config` only against fake secret
  references and never start services.
- [ ] Commit: `feat(strategy): render isolated runner observer units`.

**Exit:** adding an account requires no fleet image change, shared secret, or new
service type.

### Task 4: Install the runtime fence and temporary exact-leg REDUCING backport

**Files:**
- Create: `nui/sdk/nt_runtime.py`
- Create: `tests/test_nt_runtime_adapter.py`
- Create: `tests/test_core_reducing_backport_contract.py`
- Modify: `nautilus_core/nautilus_trader/risk/engine.pyx`
- Modify: `nautilus_core/tests/unit_tests/risk/test_engine.py`
- Modify: `nautilus_core/PATCHES.md`
- Modify in the pinned Strategies repository: `strategies/run.py`,
  `strategies/shared/strategy_capital.py`, and active S1/S3/S4/S5/S6/S8/S11 entry paths

Temporary v1.224 native predicate for a single order in REDUCING:

```text
logical is_reduce_only is true
command/order instrument and account agree
order resolves to one cached, open PositionId
order side opposes that exact leg
quantity <= remaining exact-leg quantity
no list, aggregate-net fallback, or temporary ACTIVE state
```

The adapter adds the serialized `(account,instrument,positionSide)` proof for exact
wire `positionSide`, outstanding exact-exit leaves, no-cross/no-flip, and deterministic
client order identity. Do not broaden the native patch beyond the frozen upstream
single-position semantics.

- [ ] **Step 1 — freeze reference:** record the exact v1.224 function hashes and the
  upstream `056f31e` exact-leg source/hash in the implementation ledger.
- [ ] **Step 2 — RED core matrix:** add LONG-only, SHORT-only, simultaneous LONG+SHORT,
  wrong account/instrument/PositionId, same-side, oversize, missing position, and
  order-list cases.
- [ ] **Step 3 — run RED:** run the focused vendored risk test and retain the expected
  aggregate-net failures for simultaneous Hedge legs.
- [ ] **Step 4 — minimal backport:** change only the REDUCING single-order predicate;
  do not upgrade the core, expose a bypass, or broaden permitted order lists.
- [ ] **Step 5 — adapter/wire matrix RED:** assert duplicate outstanding exit leaves
  cannot cross/flip a leg; Hedge close LONG is SELL+LONG, close SHORT is BUY+SHORT,
  logical reduce-only remains true, Binance wire `reduceOnly` is omitted, and one-way
  close retains the supported wire behavior.
- [ ] **Step 6 — bootstrap fence RED:** fail if RiskEngine ACTIVE is published or any
  submission-capable actor/strategy callback runs before local REDUCING is installed.
- [ ] **Step 7 — reset RED:** invoke every supported reset/reconnect/rebuild path and
  prove the durable effective state is reapplied before another submission.
- [ ] **Step 8 — adapter contract:** implement public receipts rather than enqueue
  success: `apply_effective_state`, `reconcile`, `submit_entry`,
  `submit_exact_exit`, `cancel_increasing_orders`, and
  `execution_attestation`; asynchronous work returns an operation ID/receipt.
- [ ] **Step 9 — serialized runtime gate contract:** serialize authority invalidations
  and the final authority-receipt check immediately before RiskEngine enqueue. Unit-
  test submit, list, modify/replace, emulator/bracket child, exec-algo spawn, and
  restored retry paths with injected receipts; keep model-v2 entry disabled until
  Tasks 6–8 install and consume real holds and authority generations.
- [ ] **Step 10 — migrate active paths:** preserve synchronous ENTRY_INTENT semantics;
  every exit bypasses intent persistence but never bypasses RiskEngine.
- [ ] **Step 11 — GREEN/regression:** run vendored risk, Binance Futures, adapter, all
  affected Strategies, save/load, restart, unavailable-control, and static private-
  import/node-kernel-mutation bans. Then build the vendored core wheel with
  `make -C nautilus_core build-wheel`, install that exact wheel into a disposable
  environment with the source tree absent from import resolution, assert the imported
  RiskEngine extension path/hash belongs to the wheel, and rerun the exact-leg contract
  there. A source-tree `.pyx` test alone is not release evidence.
- [ ] **Step 12 — manifest/commit:** record the temporary patch hash and removal
  condition in `PATCHES.md`; commit NT-V3 and Strategies separately and cross-record
  both hashes.

**Exit:** the current pinned runtime is fail-closed before callbacks and can reduce an
exact Hedge leg without aggregate-net ambiguity, without bypassing RiskEngine, and
without depending on the later full core upgrade. Model-v2 entry remains disabled.

## Chunk 2: Settlement, capital, dispatch, lifecycle, and recovery

### Task 5: Implement fenced evidence generations and durable model-v2 settlement

**Files:**
- Create: `ops/accounting-coordinator/evidence_generation.py`
- Create: `ops/accounting-coordinator/settlement.py`
- Modify: `ops/accounting-coordinator/main.py`, `repository.py`, `reconciliation.py`
- Modify: `nui/sdk/accounting_types.py`, `venue_binance.py`
- Create: `tests/accounting/test_evidence_generation.py`
- Create: `tests/accounting/test_settlement_projection.py`
- Extend: `tests/accounting/test_observation_coordinator.py`
- Extend: `tests/accounting/test_019_accounting_source_settlement.py` with
  compatibility-only tests; never edit migration 019

Decision inputs are distinct; do not collapse them into `source_fresh`:

```text
identity/mode/credential integrity
signed snapshot freshness and trusted venue-time bracket
endpoint/page/gap coverage and cursor monotonicity
wallet/margin equations and unknown economics
publication-lag episode identity and age
explicit BLOCKED recovery revision
```

- [ ] **Step 1 — RED generation bracket:** identity, modes, server time, orders, algo
  orders, both Hedge legs, account balances, liabilities, and source pages must belong
  to one stable bracket; a crossed/changing read invalidates the generation.
- [ ] **Step 2 — RED partial coverage:** failed, PARTIAL, missing, timeout, empty where
  coverage is required, `None`, page gap, cursor regression, or report-window
  truncation cannot produce SETTLED or a complete execution attestation.
- [ ] **Step 3 — RED stable episode:** identical publication lag across retries and
  restart retains one episode/evidence hash and emits no new incident/window.
- [ ] **Step 4 — RED escalation/recovery:** ordinary lag is UNSETTLED; integrity,
  identity, configuration, or maximum-age breach escalates once to BLOCKED; only an
  explicit reviewed recovery revision can reopen it.
- [ ] **Step 5 — implement evidence generation:** persist source-from/through,
  endpoint/page coverage, trusted venue-time bracket, snapshot/reconciliation/journal
  references, and a canonical evidence hash.
- [ ] **Step 6 — implement protected episode/revision writers:** replay identical
  evidence as a no-op and reject stale or cross-domain evidence.
- [ ] **Step 7 — duplicate observer:** ACTIVE owns the advisory lock; declared STANDBY
  remains passive; an unexpected follower is unhealthy and writes no evidence.
- [ ] **Step 8 — rate controls:** add jitter/backoff and rate-limit telemetry without
  changing the current cadence until the fleet-budget gate approves it.
- [ ] **Step 9 — dispatch:** shared epochs retain revision 019 behavior; isolated
  epochs use durable settlement episodes. Query end and `last_successful_fetch` are
  never completeness evidence.
- [ ] **Step 10 — GREEN:** run coordinator, journal, income/cashflow, restart,
  duplicate-observer, rate-limit, and 019 compatibility suites.
- [ ] **Step 11 — commit:** `feat(accounting): persist isolated settlement evidence`.

**Exit:** source lag is one stable entry block with exact evidence, not a renewable
BROKEN/repaired loop or an assertion of unavailable venue completeness.

### Task 6: Add correction-aware capital authority and model-v2 admission holds

**Files:**
- Create: `alembic/versions/021_account_capital_policy.py`
- Create: `ops/accounting-coordinator/capital_policy.py`
- Create: `tests/accounting/test_021_account_capital_policy.py`
- Modify: `ops/accounting-coordinator/main.py`, `repository.py`
- Modify: `nui/sdk/client.py`

Required model-v2 relations:

```text
account_capital_policies and immutable policy revisions
account_capital_event_dispositions with exact correction lineage
account_treasury_revisions for contribution/reduction/sweep/unknown movement
account_admission_holds keyed by binding+epoch+request_id+client_order_id
account_admission_hold_transitions with monotonic evidence
account_spot_authority_revisions with signed inventory/cost-basis/transfer lineage
```

Revision 016 reservation/claim/lease rows and writers are never used by model-v2.
Hold states are `HELD → SUBMITTING → SUBMITTED|UNKNOWN_SUBMISSION → RELEASED`;
release requires conclusive fill/cancel/reject/expiry/reconciliation evidence.

- [ ] **Step 1 — RED schema/ACL:** exact keys, composite FKs, replay uniqueness,
  finite fixed-precision numerics, append-only triggers, protected writers, fixed
  search paths, PUBLIC revokes, discriminated Futures/Spot authority checks, and
  destructive-downgrade refusal.
- [ ] **Step 2 — RED disposition arithmetic:** cover immediate loss, pending profit,
  deficit recovery, deployed profit, max-clamped nondeployable profit, full/partial
  correction, correction of loss, and unrelated equal loss.
- [ ] **Step 3 — prove counterexample:** initial 400/hard max 400, clamped +100, exact
  -100 correction must remain 400; unrelated -100 must become 300.
- [ ] **Step 4 — RED treasury:** contribution, principal reduction, profit sweep,
  unknown/unannounced transfer, transfer-before-source row, and post-transfer signed
  usable-collateral ceiling.
- [ ] **Step 5 — maturity contract:** automatic positive compounding defaults disabled.
  After later approval, persist venue effective time, first observation, policy
  version, horizon, safety margin, clock-skew bound, stability dwell, trusted server-
  time bracket, and maturity cutoff. SETTLED/interval alone never releases profit.
- [ ] **Step 6 — RED maturity boundaries:** equality, one unit before/after, late
  arrival, reordered pages, missing timestamp, clock skew, replay, restart, horizon
  lengthening/shortening, and version change.
- [ ] **Step 7 — RED interval cadence:** apply positive economics only at the first
  qualifying durable SETTLED tie at or after the nominal UTC boundary; persist nominal
  and effective times, collapse missed intervals into one catch-up revision, and deny
  another positive increase until one full configured interval after the previous
  positive revision's effective time.
- [ ] **Step 8 — RED immutable checkpoints:** every source-event batch and every
  eligible interval—applied, empty, still-pending, or max-clamped—advances one immutable
  journal/boundary checkpoint. Restart/replay of the same checkpoint is a no-op and
  cannot reconstruct a correction disposition from current aggregate balances.
- [ ] **Step 8a — policy transition:** a protected horizon-policy change re-evaluates
  every still-pending positive event under the new current approved version. It never
  grandfathers a weaker/older horizon, retroactively undeploys an already applied
  event, or changes a recorded historical disposition; shortening still requires
  explicit user approval. Test mixed pending/applied cohorts across restart and replay.
- [ ] **Step 9 — pending gross projection:** deduplicate holds, Risk/Exec queues,
  both throttlers, client tasks, cache inflight/cancel, emulator/bracket children,
  exec-algo spawns, ambiguous submissions, venue regular/algo orders, and partial
  remainders by stable order/hold/venue identity.
- [ ] **Step 10 — admission transaction:** under the global lock order, atomically
  verify current binding/lifecycle/evidence/settlement/capital/drawdown generations,
  signed usable collateral, `G_after`, and create/replay one model-v2 hold.
- [ ] **Step 11 — collateral arithmetic:** prove negative unrealized PnL is applied once,
  unavailable/unknown collateral blocks, and policy entitlement cannot exceed signed
  usable collateral after existing margin and holds.
- [ ] **Step 12 — cap crossing:** fail-close to REDUCING, cancel pending increases,
  keep holds until truth, grandfather existing exposure, and allow exact exits only.
- [ ] **Step 13 — GREEN/regression:** run focused capital/hold/concurrency suites plus
  unchanged model-v1 revision 016 tests.
- [ ] **Step 14 — commit:** `feat(risk): add isolated capital authority and holds`.

**Exit:** capital, corrections, treasury, collateral, and all pending increasing
exposure are replay-safe and independent of virtual owners, claims, or symbol leases.

### Task 7: Retire legacy virtual writes before model-v2 activation

**Files:**
- Create: `alembic/versions/022_account_model_v2_dispatch.py`
- Create: `tests/accounting/test_022_account_model_v2_dispatch.py`
- Modify: `ops/accounting-coordinator/main.py`, `repository.py`, `ledger.py`
- Modify: `nui/sdk/client.py`
- Modify: `tests/accounting/test_release_lane.py`

- [ ] **Step 1 — RED legacy writer matrix:** enumerate allocation vectors/revisions,
  HOUSE/RESERVE splits, ownership claims, reclassification, funding allocation,
  virtual wallets, revision 016 reservations, symbol leases, and bootstrap claims.
- [ ] **Step 2 — RED database rejection:** every legacy writer succeeds unchanged for
  model-v1 and deterministically rejects model-v2 before inserting any row.
- [ ] **Step 3 — RED model-v2 dispatch:** model-v2 uses raw evidence, journal,
  settlement revisions, capital dispositions, treasury revisions, and account holds
  only; it creates zero legacy virtual-owner records.
- [ ] **Step 4 — activation gate:** protected model-v2 epoch/binding activation fails
  unless migration 022's dispatch revision and required policy versions are installed.
- [ ] **Step 5 — golden history:** model-v1 reports, readers, reconciliation,
  reservations, and closed historical epochs remain byte-for-byte compatible.
- [ ] **Step 6 — downgrade:** permit the 020/021/022 chain to downgrade only when all
  relations introduced by those migrations are empty, including non-authoritative
  bootstrap history, capital/policy/hold/Spot authority rows, goals, evidence, and any
  dispatch marker. Otherwise refuse deterministically; never delete retained evidence
  or restore legacy writes over model-v2 data.
- [ ] **Step 7 — GREEN:** run 014/015/016/019 compatibility, new dispatch, accounting,
  release-lane, and golden-report suites.
- [ ] **Step 8 — commit:** `feat(accounting): dispatch isolated account writes`.

**Exit:** a model-v2 canary cannot activate while any legacy virtual ownership,
claim, reservation, reclassification, or lease writer remains reachable.

### Task 8: Make manager the sole lifecycle writer and enforce continuous authority

**Files:**
- Create: `nui/manager/lifecycle.py`
- Create: `tests/test_strategy_lifecycle_attestation.py`
- Modify: `nui/manager/routers/strategies_2.py`, `recovery_ops.py`, `manager.py`
- Modify: `nui/sdk/client.py`, `nui/sdk/nt_runtime.py`
- Modify: Strategies `strategies/run.py`

Allowed durable transitions:

```text
PROVISIONED → ATTESTING → HALTED ↔ RUNNING
RUNNING/HALTED/ATTESTING → REDUCING → ATTESTING → HALTED or RETIRED
```

- [ ] **Step 1 — RED HALTED attestation:** reject nonzero/missing/partial/stale position,
  regular/algo order, queue/task/throttler/cache/emulator/exec-algo/ambiguous-work,
  liability, identity, mode, or reconciliation coverage.
- [ ] **Step 2 — RED RUNNING CAS:** require current binding, deployment, credential,
  lifecycle, execution-attestation, settlement, capital, drawdown, and treasury
  generations plus explicit terminal-latch reset in one protected operation.
- [ ] **Step 3 — implement manager writer:** one expected-generation CAS; no router,
  relay, runner, heartbeat, or container state may directly promote desired lifecycle.
- [ ] **Step 4 — desired versus effective:** manager owns desired state; runner may only
  fail-close effective native state to REDUCING and request the durable transition.
- [ ] **Step 5 — RED continuous invalidation:** after RUNNING, invalidate settlement,
  collateral/capital, drawdown, treasury, identity/modes, execution coverage, or any
  consumed generation; the runtime gate must reject every new increase immediately.
- [ ] **Step 6 — cover all increasing paths:** submit, order list, modify/replace,
  emulator/bracket child, exec-algo spawn, restored retry, and strategy-managed path
  require a current model-v2 hold and exact authority-generation tuple.
- [ ] **Step 7 — inflight response:** retain holds, cancel pending increases, reconcile
  ambiguous/inflight work, and remain REDUCING. No poll, restart, or price recovery
  can restore ACTIVE; require a new RUNNING CAS/generation.
- [ ] **Step 8 — state publication/reset:** startup and all reset/reconnect paths apply
  effective REDUCING before publication/callbacks when current authority is absent.
- [ ] **Step 9 — GREEN:** run lifecycle, runtime-adapter, manager, restart,
  permission-failure, continuous-invalidation, and every active Strategies entry-path
  suite.
- [ ] **Step 10 — commit:** cross-record NT-V3/Strategies commits and use
  `feat(lifecycle): centralize continuous strategy authority`.

**Exit:** manager is the sole desired-state writer, while the runner continuously
fail-closes every exposure-increasing path without becoming a second lifecycle
authority or silently restoring ACTIVE.

### Task 9: Consolidate emergency reduction into a durable reconcile-to-goal path

**Files:**
- Modify: `ops/telegram-relay/bot_handler.py`, `kill_switch_daemon.py`,
  `auto_remediation.py`
- Modify: `nui/manager/lifecycle.py`, `routers/strategies_2.py`, `manager.py`
- Modify: `nui/manager/commands.py`, `nui/sdk/client.py`, `nui/sdk/nt_runtime.py`
- Modify: corresponding kill-switch, pause, recovery, and command tests

- [ ] **Step 1 — RED goal persistence:** an emergency writes one REDUCING lifecycle
  generation and one deterministic operation/goal identity before issuing commands.
- [ ] **Step 2 — RED crash matrix:** crash after lifecycle CAS, cancel enqueue, lost
  cancel ACK, partial fill, exact-exit enqueue, unknown exit ACK, flat observation,
  residual protection cancel, and HALTED CAS; restart resumes the same goal.
- [ ] **Step 3 — RED adversarial venue state:** working entries, algo orders, emulator
  children, net-flat gross Hedge exposure, external unknown order, oversize exit,
  rate limit, timeout, and network loss after ACK.
- [ ] **Step 4 — remove relay writers:** Telegram/automation calls manager API only;
  remove direct strategy/command/lifecycle/Docker/kill writes and retain notifications.
- [ ] **Step 5 — sequence:** durable REDUCING → local fence → cancel increasing regular/
  algo/internal work → reconcile partial/ambiguous work → exact serialized leg exits →
  retain valid protection → complete attestation → cancel residual protection after
  flat → HALTED CAS.
- [ ] **Step 6 — command semantics:** enqueue/HTTP success is not completion.
  `UNKNOWN_SUBMISSION` queries the same client ID; max retry exhaustion leaves the
  goal REDUCING with one incident and no duplicate order/incident.
- [ ] **Step 7 — no-loop proof:** identical evidence causes bounded backoff only and
  creates no new lifecycle revision, order, settlement episode, or incident.
- [ ] **Step 8 — fleet kill:** audited per-strategy fan-out with independent results;
  never claim atomicity.
- [ ] **Step 9 — GREEN/commit:** run relay/manager/commands/SDK/emergency/restart suites
  and commit `fix(lifecycle): reconcile emergency reduction to durable goals`.

**Exit:** every emergency is restart-resumable and postcondition-driven, with no
relay authority, blind retry, terminal false success, or circular repair loop.

## Chunk 3: Drawdown, release, canary, cutover, and core upgrade

### Task 10: Replace unsigned drawdown authority with the settled signed account cohort

**Files:**
- Create: `ops/accounting-coordinator/drawdown.py`
- Create: `ops/accounting-coordinator/spot_authority.py`
- Create: `tests/accounting/test_spot_authority.py`
- Modify: `ops/accounting-coordinator/ledger.py`, `repository.py`, `main.py`
- Modify: `nui/manager/routers/strategies.py`, `routers/reports.py`, `lifecycle.py`
- Modify: `ops/telegram-relay/kill_switch_daemon.py`
- Extend: drawdown, accounting API, transfer-lag, and S11 regression tests

- [ ] **Step 1 — RED stale authority:** registry/heartbeat/runner equity can never
  calculate or trigger account drawdown.
- [ ] **Step 2 — RED settled cohort:** transfer-before-source-row, unknown movement,
  stale/missing snapshot, unsettled cashflow, and mismatched reconciliation make
  drawdown UNAVAILABLE and block entries; they do not fire a false loss breach.
- [ ] **Step 3 — implement projection:** signed wallet plus signed unrealized, with
  classified contributions/reductions/sweeps excluded and signed fees/funding/trade
  PnL included. Store exact settlement revision, snapshot/run IDs, as-of, timezone,
  session boundary, baseline, and reset reason.
- [ ] **Step 4 — RED lifecycle:** breach creates/reuses one manager-owned REDUCING goal;
  equity/price recovery cannot reset it. Reactivation requires a new RUNNING CAS.
- [ ] **Step 5 — RED Spot authority:** reject missing/extra inventory assets, unmatched
  quote/base balances, unknown deposits/withdrawals, stale or partial trade history,
  missing opening lots, ambiguous transfer price/time, and valuation-policy drift.
- [ ] **Step 6 — persist Spot authority:** append an immutable revision containing the
  exact signed snapshot/reconciliation/settlement IDs, per-asset opening quantity and
  cost basis, source trade/fill lineage, classified transfer IDs and valuation, quote
  asset, policy version, as-of interval, and coverage hash. S11 remains UNAVAILABLE
  until every declared asset ties; never fall back to registry equity.
- [ ] **Step 7 — reporting:** observer persists, manager consumes, relay reports only.
  Fleet views show per-account state, oldest as-of, and unavailable/stale counts; no
  summed/averaged ratios.
- [ ] **Step 8 — GREEN/commit:** run Futures/Spot/drawdown/transfer/API/report tests and
  required UI screenshot verification; commit
  `fix(risk): derive drawdown from settled account evidence`.

**Exit:** drawdown uses the same classified cashflow cohort as capital, cannot be
driven by stale registry data, and cannot auto-reenable after recovery.

### Task 11: Implement the durable isolated-account Add goal

**Files:**
- Create: `tests/test_strategy_add_goal.py`
- Modify: `ntv3/strategy/deploy.py`, `_lifecycle.py`, `_manager_client.py`
- Modify: `nui/manager/lifecycle.py`, goal/strategy routes, and focused API tests

- [ ] **Step 1 — RED operation identity:** persist one non-authoritative bootstrap goal
  containing the validated manifest hash, expected fingerprint, immutable secret/
  digest refs, and one operation identity before generating or starting anything;
  duplicate invocation resumes the same goal.
- [ ] **Step 2 — ordered bootstrap:** create an unbound account pool reserved by that
  goal and start only a one-shot, read-only bootstrap observer under an exclusive goal
  lease. Do not create an epoch, binding, deployment, credential authority, ACTIVE
  observer assignment, or runner yet.
- [ ] **Step 3 — signed pre-binding attestation:** persist typed signed proof from the
  read-only bootstrap observer of exact physical identity, environment/product,
  observer-key permissions, flat/orderless/liability-free state, complete coverage,
  and lease ownership. Futures additionally proves SINGLE_ASSET/USDT/HEDGE and each
  declared symbol's ISOLATED margin/leverage. Spot proves CASH mode, complete declared
  inventory, quote asset, and current signed inputs for the selected opening-cost-basis
  and transfer-valuation policies. It never receives or claims to verify the execution
  key. Any mismatch ends the bootstrap nontrading.
- [ ] **Step 4 — atomic binding creation:** only after Task 7 dispatch is installed,
  consume the current bootstrap attestation in one protected transaction to open the
  empty model-v2 epoch and create the ACTIVE binding, deployment revision, verified
  observer credential revision, lifecycle ATTESTING revision with no execution-
  credential authority yet, and ACTIVE observer assignment. The signed identity is
  never rebound.
- [ ] **Step 5 — isolated execution-key verification:** replace the one-shot lease with
  the assigned per-account observer and regenerate fresh evidence. Start the runner
  hard-REDUCING with strategy/actor callbacks and every submission path disabled; its
  adapter verifies only identity and execution-key permissions, appends the verified
  execution credential revision, then reconciles. It never exposes the execution key
  to the observer or treats verification as entry authority.
- [ ] **Step 6 — activation predicate:** complete typed execution attestation and flat
  HALTED CAS. If approved capital is not yet present, persist one safe
  `WAITING_FOR_TREASURY` goal revision; after a separately authorized, observed and
  settled contribution, require capital/collateral, drawdown, treasury, and explicit
  RUNNING CAS. A generated container or successful start is not goal completion.
- [ ] **Step 7 — RED crash/failure matrix:** restart before/after every durable write,
  bootstrap lease/read, binding transaction, assigned observer start, and runner start;
  cover wrong identity, mode/permission drift, rotated secret ref, duplicate observer,
  stale generation, partial unit generation, and transfer while no observer owns the
  accounting domain.
- [ ] **Step 8 — failed bootstrap:** remain nontrading; stop generated processes and
  retain the failed bootstrap goal/evidence. Before binding, mark the unbound pool
  unusable; after binding, close an unused epoch when safe and tombstone the binding
  through reviewed durable transitions. Never delete evidence or reuse the account for
  another strategy.
- [ ] **Step 9 — GREEN/commit:** run Add goal, manifest, deployment, lifecycle,
  observer, restart, and rollback tests; commit
  `feat(strategy): add durable isolated account goal`.

**Exit:** the canary can be created without an identity/binding/observer chicken-and-
egg gap, and no runner becomes entry-capable before signed physical authority exists.

### Task 12: Build the complete offline release gate and manual packets

**Files:**
- Modify: `scripts/test-accounting-release.sh`
- Modify: `tests/accounting/test_release_lane.py`
- Create: `docs/superpowers/startup/usdtm-subaccount-migration/manual-demo-canary.md`
- Create: `docs/superpowers/startup/usdtm-subaccount-migration/manual-treasury-window.md`
- Create: `docs/superpowers/startup/usdtm-subaccount-migration/finality-horizon-review.md`

- [ ] **Step 1 — shared prebuild gate:** every build-capable runner/observer action
  invokes the same 020/021/022, core patch, adapter, Strategies, settlement, capital,
  hold, lifecycle, durable Add goal, emergency, drawdown, and compatibility test graph
  before build, including the isolated compiled-wheel exact-leg contract.
- [ ] **Step 2 — immutable materials:** bind NT-V3/Strategies heads and trees, core and
  patch hashes, migration and immutable 014/015/016/019 hashes, manifest/config/
  artifact/image/wheel materials, secret-version refs, and policy versions.
- [ ] **Step 2a — release wheel lineage:** through the same runner release build path,
  reject a nonempty/stale wheelhouse, build/copy exactly one reviewed core wheel, record
  its hash, run the exact-leg contract against that installed wheel with source fallback
  disabled, build the final runner image, then assert inside the image that the imported
  RiskEngine extension path and hash derive from that wheel. Any source-tree import,
  extra wheel candidate, or hash mismatch blocks build/canary.
- [ ] **Step 3 — static bypass tests:** fail direct private-core imports, runner
  `node.kernel` mutation outside the adapter, mutable tags, product-code mounts,
  model-v2 legacy writers, direct lifecycle writers, and build paths that skip tests.
- [ ] **Step 4 — concurrency/fault gate:** run lock-order interleavings, admission
  races, restart at every durable workflow boundary, unknown ACK, PARTIAL/missing
  coverage, evidence-generation crossing, and no-loop assertions.
- [ ] **Step 5 — fleet rate budget:** calculate endpoint weight by account/key/UID/IP
  scope for steady state and simultaneous restart, then simulate jitter/backoff and
  prove configured headroom using observed headers. Unknown scope blocks canary.
- [ ] **Step 6 — manual canary packet:** no secrets; include entitlement, signed stable
  identity, product/account modes, permission mask, IP restriction, ACTIVE observer
  ownership, flat/orderless/quiescent attestation, $400 policy, rollback, and stop
  conditions. Include collateral/position/per-symbol leverage and isolated margin for
  Futures, or inventory/opening-cost-basis/transfer-valuation proof for Spot.
- [ ] **Step 7 — treasury packet:** REDUCING → cancel/reconcile → attested HALTED →
  predeclared asset/direction/amount/expiry → user Binance action → classified
  treasury revision → settled cohort → explicit RUNNING CAS.
- [ ] **Step 8 — finality packet:** automatic positive compounding disabled; define
  evidence collected for effective-time/first-seen lag, clock skew, gaps, stability
  dwell, late arrivals, coverage failures, and policy approval after canary.
- [ ] **Step 9 — run/review:** execute the full offline gate, secret scan, artifact
  inventory, disposable-PG cleanup, spec review, and quality review. Stop before build.
- [ ] **Step 10 — commit:** `test(release): gate isolated account architecture`.

**Exit:** all offline authority, compatibility, concurrency, failure, and capacity
evidence is independently reviewed with no external action or build bypass.

### Task 13: Run one separately authorized flat demo canary

**External gate:** stop and request explicit user authorization. The user manually
creates/enables the demo sub-account and keys. Funding occurs only after the assigned
observer owns the accounting domain. Never display secret values.

- [ ] **Step 1 — preflight:** exact reviewed heads/trees and digests, clean worktrees,
  no target tags/containers, complete rollback packet, entitlement and rate budget.
- [ ] **Step 2 — build:** build exactly reviewed content-addressed artifacts after the
  shared prebuild gate using Task 12's clean wheelhouse/release path; record the tested
  core-wheel and in-image extension hashes/paths plus all labels/materials. Reuse an
  unchanged image only by exact digest; stale wheelhouse or source fallback stops.
- [ ] **Step 3 — user boundary:** user provides immutable trade/read secret-version
  refs; NT-V3 performs no treasury action and the account remains unfunded/nontrading.
- [ ] **Step 4 — execute Add goal:** record the durable goal ID and observe the Task 11
  order from bootstrap goal/unbound pool/pre-binding attestation through empty epoch,
  ACTIVE binding, verified purpose-specific credentials, assigned observer, and locally
  REDUCING runner. No manual row insertion or ad hoc container start is permitted.
- [ ] **Step 5 — identity/permissions:** independently attest account fingerprint,
  environment/product/asset/modes, key permission masks, IP restriction, and one ACTIVE
  observer. Futures requires declared-symbol leverage/isolated margin and Hedge mode;
  Spot requires CASH plus complete inventory/cost-basis/transfer-valuation authority
  and rejects every Futures-only field.
- [ ] **Step 6 — execution precondition:** prove flat positions, zero regular/algo/
  emulator/pending work, zero liabilities, complete typed reconciliation, and current
  credential/deployment evidence. Start local REDUCING; promote to HALTED by CAS only.
- [ ] **Step 7 — bootstrap treasury:** while attested HALTED, record the expected
  USDT/$400 contribution window; the user transfers directly in Binance, and the
  already-assigned observer matches, classifies, journals, and reconciles it SETTLED.
  Unknown amount/asset/direction/timing blocks the goal; NT-V3 never transfers.
- [ ] **Step 8 — activation:** require model-v2 dispatch installed, current SETTLED
  revision, $400 capital/collateral, drawdown AVAILABLE, zero unknown treasury, and
  one explicit RUNNING CAS. Positive compounding remains disabled.
- [ ] **Step 9 — exercise:** intent/hold/entry/fill/commission/funding, partial/reject/
  cancel, simultaneous Hedge legs, mark-price cap crossing, restart/reset, evidence
  invalidation while RUNNING, unknown ACK, emergency, treasury classification, and
  signed drawdown without changing strategy signals/sizing.
- [ ] **Step 10 — finality observation:** retain effective time, first durable seen,
  page/gap/coverage, trusted server-time bracket, clock skew, settlement transitions,
  late/corrected economics, and candidate stability-dwell distributions; do not enable
  compounding.
- [ ] **Step 11 — stop rules:** any identity/permission/mode, legacy-write, accounting,
  coverage, hold, order, Hedge-exit, lifecycle, rate-budget, or no-loop discrepancy
  leaves the canary REDUCING/HALTED and blocks further activation.
- [ ] **Step 12 — evidence/cleanup:** retain raw logs, signed extracts, image/container
  inventory, lifecycle/goal/attestation IDs, incident/no-op counts, and cleanup proof.
- [ ] **Step 13 — independent review:** commit evidence only after review; never infer
  fleet authorization from canary success.

**Exit:** one isolated demo strategy proves the physical and continuous authority
boundaries on the patched pinned core, with positive compounding still disabled.

### Task 14: Review and separately approve the positive-finality policy

**External gate:** this task cannot enable positive compounding without explicit user
approval of the canary evidence and residual completeness assumption.

- [ ] **Step 1 — freeze evidence:** bind canary duration, account/product, observer
  revision, source endpoints, event sample, coverage failures, corrections, and all
  effective-time-to-first-seen observations.
- [ ] **Step 2 — adversarial statistics:** report maxima and distributions without
  claiming venue completeness; isolate clock skew, late/reordered pages, restarts,
  rate limits, gaps, and net-zero delayed positive/negative cohorts.
- [ ] **Step 3 — propose policy:** specify version, publication horizon, safety margin,
  maximum clock skew, minimum stability dwell, required endpoint/page/gap coverage,
  effective-time rule, review expiry, and rollback/disable condition.
- [ ] **Step 4 — negative/correction rule:** losses and corrections retain immediate
  conservative lineage treatment independent of positive maturity.
- [ ] **Step 5 — RED policy tests:** boundary equality, before/after cutoff, late old
  event, missing timestamp, policy lengthen/shorten, version change, replay, restart,
  and no SETTLED/interval-only release.
- [ ] **Step 6 — user decision:** approve, revise, or keep automatic positive
  compounding disabled. Silence/default is disabled.
- [ ] **Step 7 — apply approved policy offline first:** write immutable policy revision,
  re-evaluate all still-pending positives under that revision, leave applied events and
  historical dispositions unchanged, rerun full capital/settlement/release gates, and
  require another explicit activation CAS. Never grandfather a weaker prior policy.

**Exit:** positive compounding is either still disabled or governed by one explicit,
versioned, empirically supported bounded assumption—never by query-end or SETTLED alone.

### Task 15: Implement durable upgrade, treasury-window, and remove workflows

**Files:**
- Add: `ntv3/strategy/upgrade.py`, `ntv3/strategy/remove.py`
- Modify: `ntv3/strategy/deploy.py`, `_lifecycle.py`, `_manager_client.py`
- Modify: manager lifecycle/goal routes and focused CLI/API tests

- [ ] **Step 1 — Upgrade goal:** REDUCING → cancel/reconcile → preserve reviewed exits →
  flat when required → replace exact digests/credential revisions → ATTESTING → fresh
  attestation/settlement → explicit return to prior desired state.
- [ ] **Step 2 — Treasury goal:** predeclared flat window → user action → signed
  classification → contribution/reduction/sweep revision → collateral proof → explicit
  reactivation. NT-V3 never executes the transfer.
- [ ] **Step 3 — Remove goal:** persist remove-goal status `REMOVE_REQUESTED`, then the
  manager writes desired REDUCING. Reuse Task 9's exact protection-preserving reduction:
  cancel increases, reconcile ambiguity, execute exact-leg exits, and retain verified
  venue-native or strategy-managed protection until flat. The independent observer
  proves flat HALTED → revoke the trade key while retaining the read-only observer key
  → user sweep in a declared window → observer classifies and settles the sweep → close
  epoch → stop runner and observer → revoke the observer key → manager records terminal
  lifecycle RETIRED → tombstone binding. History is never deleted.
- [ ] **Step 4 — replay identity:** every goal and command step uses the same immutable
  operation ID plus expected binding/lifecycle/deployment/credential revisions.
- [ ] **Step 5 — RED interruption matrix:** crash before/after each durable write and
  external command, duplicate invocation, stale generation, missing/rotated secret,
  wrong digest, unclassified transfer, observer loss, unknown ACK, and failed cleanup.
- [ ] **Step 6 — terminal failure:** remain in the safe durable state with one incident;
  never auto-resume the previous RUNNING state or mark the goal complete.
- [ ] **Step 7 — GREEN/commit:** CLI/API/lifecycle/goal tests and offline simulated
  end-to-end workflows; commit `feat(strategy): reconcile isolated lifecycle goals`.

**Exit:** strategy count, artifacts, credentials, and treasury windows change through
restart-safe durable goals without fleet rebuild, history deletion, or hidden reactivation.

### Task 16: Perform the globally quiescent shared-account cutover

**External gate:** stop and request a separate user-approved maintenance window.

- [ ] **Step 1 — freeze packet:** bind reviewed heads/digests/policies, per-strategy
  target accounts, treasury amounts, rate budget, rollback states, and stop authority.
- [ ] **Step 2 — legacy REDUCING:** block all shared-account entries while preserving
  reviewed exits; cancel and resolve every local, regular, algo, emulator, and
  ambiguous order across the entire shared account.
- [ ] **Step 3 — global attestation:** reconcile the whole shared account flat,
  orderless, quiescent, and liability-free. One-strategy flatness is insufficient.
- [ ] **Step 4 — pre-open target accounting domains:** use the reviewed Add goals to
  create and attest each empty model-v2 epoch/binding/unit through HALTED/
  `WAITING_FOR_TREASURY`, with migration 022 dispatch active, no virtual history, and
  one assigned target observer. Keep every legacy source epoch open and SETTLED.
- [ ] **Step 5 — bilateral transfer windows:** require current signed snapshots,
  complete reconciliation/journal coverage, and accounting SETTLED on the shared source
  and every empty target. Predeclare exact source, target, asset, amount, direction,
  expiry, and expected source/target disposition under one transfer operation identity.
- [ ] **Step 6 — user treasury:** the user transfers approved capital directly in
  Binance while both source and target accounting domains remain open. Both independent
  observers must capture, match, classify, journal, and reconcile the same transfer;
  NT-V3 never transfers and no target runner becomes entry-capable.
- [ ] **Step 7 — bilateral settlement and legacy close:** require the post-transfer
  source and target cohorts both SETTLED with matching evidence and no unknown
  transfer/economics. Only then close each legacy allocation epoch and retain final
  snapshots, journal/reconciliation, capital, claims/holds/leases, reports, and exact
  transfer/settlement evidence. Flatness alone is insufficient for close or sweep.
- [ ] **Step 8 — sequential model-v2 activation:** never copy virtual wallets as PnL;
  require current identity/permissions/modes,
  execution attestation, settlement, capital/collateral, drawdown, treasury, and
  RUNNING CAS per strategy, with independent observation and rollback.
- [ ] **Step 9 — S11 stop:** migrate S11 only after Spot inventory, opening cost basis,
  transfer valuation, and drawdown authority are complete.
- [ ] **Step 10 — stop conditions:** any mixed ownership, external/manual work,
  identity/mode drift, legacy model-v2 write, unexplained transfer/order, incomplete
  coverage, rate-budget breach, or lifecycle generation mismatch stops the window.
- [ ] **Step 11 — evidence:** retain per-unit activation/rollback results and global
  proof that no shared execution authority remains.

**Exit:** every activated account has one physical owner, current continuous
authority, and no inherited virtual balance or mixed shared-account work.

### Task 17: Optional non-treasury provisioning assistance

Begin only if manual provisioning is stable and the account tier exposes documented
APIs. Otherwise retain the manual runbook and mark this task not applicable.

- [ ] **Step 1 — documentary gate:** prove exact entitled APIs, account identifier,
  permission semantics, key limits, UID/IP rate scope, and demo/live differences.
- [ ] **Step 2 — RED idempotency:** locate/create, product enablement, restricted key
  creation, immutable secret-version write, permission/fingerprint verification,
  replay, rate limit, timeout, and partial failure.
- [ ] **Step 3 — security:** never return/log keys; never grant transfer/withdrawal;
  never provide manager/relay/global fleet trading credentials.
- [ ] **Step 4 — scope:** no browser automation, dynamic secret broker, provisioning
  microservice, or automatic treasury. NT-V3 may open/wait on a treasury window only.
- [ ] **Step 5 — commit separately:** keep optional provisioning outside trading,
  accounting, lifecycle, and cutover commits.

**Exit:** assistance is demonstrably smaller and safer than the manual workflow, or
the task is explicitly rejected without blocking the architecture.

### Task 18: Upgrade to official NautilusTrader last and remove the temporary patch

**External gate:** all isolated-account migrations, continuous authority, canary,
workflow, and model-v2 write retirement evidence must be stable and independently
reviewed first. Require a final stable release; no real-money RC.

- [ ] **Step 1 — freeze rollback:** current adapter traces, vendored core and temporary
  patch hash, image/wheel/artifact digests, flat account attestation, and rollback image.
- [ ] **Step 2 — exact target audit:** refreeze official source/wheel commit; verify
  RiskEngine default/reset behavior, exact-leg REDUCING, Hedge wire mapping,
  reconciliation completeness semantics, pending task domains, and public APIs.
- [ ] **Step 3 — parity matrix:** run account routing, all increasing-path holds,
  lists/modifies/emulator/exec-algo, pending margin/gross, simultaneous Hedge exits,
  ambiguous ACK, typed coverage, state save/load/reset, and unavailable dependencies.
- [ ] **Step 4 — patch removal RED/GREEN:** prove tests fail if neither upstream exact-
  leg behavior nor the temporary patch exists; remove the v1.224 backport and show the
  same contract passes solely through official behavior.
- [ ] **Step 5 — content-addressed build:** one reviewed wheel/base image and one flat
  demo unit; never combine with account migration, treasury, or strategy change.
- [ ] **Step 6 — canary/rollback:** upgrade one flat strategy, repeat startup/reset/
  reconcile/exact-exit/authority-invalidation tests, then prove rollback through the
  unchanged adapter contract.
- [ ] **Step 7 — retire private hooks:** remove vendored/private factory/provider
  patches only after each replacement has independent parity evidence.
- [ ] **Step 8 — patch manifest:** update `nautilus_core/PATCHES.md` to exact remaining
  active patches or delete fork documentation when the fork is gone.

**Exit:** the temporary safety patch is removed, official core behavior owns the exact
predicate, and the core remains a pinned replaceable dependency behind the adapter.

## 6. Final regression and acceptance matrix

Before any real-money activation, all rows must have retained evidence:

| Invariant | Required proof |
|---|---|
| Exclusive ownership | composite epoch/pool FK; one ACTIVE strategy, pool, epoch, and signed physical account; no external/manual work |
| Identity/credentials | environment, UID/fingerprint, account kind, product-specific asset/mode/policy fields, immutable secret versions and permission hashes exact |
| Product variants | Futures is SINGLE_ASSET/USDT/HEDGE/ISOLATED with capped leverage; Spot is CASH with complete signed inventory/opening-cost-basis/transfer-valuation authority; cross-product fields rejected |
| Evidence generation | stable trusted venue-time bracket; complete typed endpoint/page/local/venue coverage; no PARTIAL/missing/`None` acceptance |
| Accounting | raw event replay, exact snapshot/reconciliation/journal references, signed wallet and margin tie, unknown events block |
| Publication lag | one durable UNSETTLED episode; one-way BLOCKED escalation/reviewed recovery; no renewable-window/BROKEN loop |
| Positive finality | disabled until separately approved; exact horizon/version/safety/skew/dwell/cutoff proof; SETTLED alone cannot release profit |
| Capital | signed deficit, correction disposition, treasury revisions, collateral ceiling, hard caps, no double-counted negative unrealized |
| Holds/gross | claim-free model-v2 hold and complete identity-deduplicated open+pending projection; revision 016 rejected for model-v2 |
| Entry authority | exact intent/hold/current generations at the final runtime gate for submit/list/modify/child/spawn/retry; live/enforce failure blocks |
| Continuous guard | any post-activation authority invalidation fail-closes effective REDUCING; only a new manager RUNNING CAS restores entry authority |
| Command identity | deterministic deployment-scoped client IDs persist before I/O; ambiguous ACK remains UNKNOWN_SUBMISSION and queries before retry |
| Emergency | durable REDUCING goal first; increasing work cancelled; partial/ambiguous work reconciled; identical evidence produces no duplicate action/incident |
| HALTED | fresh fenced zero position/order/local-work/liability attestation with complete reconciliation coverage |
| Hedge mode | temporary native exact-leg predicate plus exact account/PositionId/positionSide/opposite-side/quantity/outstanding-leaves/no-cross/no-flip proof |
| Restart/reset | effective REDUCING before publication/callbacks; desired state unchanged; unknown state never ACTIVE |
| Drawdown | same settled cashflow cohort as capital; unknown transfer makes UNAVAILABLE; no registry fallback or automatic reset |
| Treasury | user-only Binance action; predeclared flat window; classified revision, collateral proof, explicit reactivation |
| Observer fleet | exactly one ACTIVE writer; unexpected follower unhealthy; steady/restart request-weight budget with telemetry/jitter/backoff |
| Model dispatch | migration 022 installed before activation; zero model-v2 allocation/HOUSE/claim/revision-016/lease/reclassification writes |
| Strategy lifecycle | add/upgrade/remove replay-idempotent and per-unit |
| Historical reports | model-v1 golden outputs unchanged |
| Deployment | immutable digests; clean single-wheel lineage through final image; no source fallback, stale wheelhouse, product bind mount, or `latest` release proof |
| NT upgrade | upstream exact-leg/public-adapter parity, actual in-image extension/hash proof, temporary backport removal proof, rollback on final stable release |

## 7. Commands required at every final offline checkpoint

Run from a persistent shell with `set -Eeuo pipefail`; change directories explicitly.
Exact node lists grow as tasks add tests, but may never omit these boundaries:

```bash
cd "$NT_WORKTREE"
pytest -q -p no:cacheprovider \
  tests/accounting/test_020_isolated_strategy_accounts.py \
  tests/accounting/test_021_account_capital_policy.py \
  tests/accounting/test_022_account_model_v2_dispatch.py \
  tests/accounting/test_evidence_generation.py \
  tests/accounting/test_observation_coordinator.py \
  tests/accounting/test_settlement_projection.py \
  tests/accounting/test_spot_authority.py \
  tests/test_core_reducing_backport_contract.py \
  tests/test_strategy_add_goal.py \
  tests/test_strategy_manifest_contract.py \
  tests/test_strategy_lifecycle_attestation.py \
  tests/test_nt_runtime_adapter.py \
  tests/migration/test_isolated_account_compatibility.py -x
pytest -q -p no:cacheprovider tests/accounting -x
pytest -q -p no:cacheprovider tests/accounting/test_release_lane.py -x
pytest -q -p no:cacheprovider \
  nautilus_core/tests/unit_tests/risk/test_engine.py \
  nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py -x
ruff check <all changed Python files>
python -m py_compile <all changed Python files>
bash -n scripts/test-accounting-release.sh
bash scripts/test-accounting-release.sh --check-planned phase4
bash scripts/test-accounting-release.sh --verify-build-inputs phase4
bash scripts/test-accounting-release.sh --verify-core-wheel phase4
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
- database upgrade proof and the exact downgrade boundary: downgrade succeeds only
  when every 020/021/022-owned relation is empty—including failed bootstrap goals,
  revisions, attestations, unbound-pool workflow records, policies, holds, evidence,
  and dispatch markers—then deterministically refuses without deleting history;
- schema-forward-compatible application rollback after model-v2 activation, with no
  destructive database downgrade or attempt to reinterpret model-v2 as model-v1;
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
- every increasing submit/list/modify/child/spawn/retry consumes a current model-v2
  hold and exact authority-generation tuple at the final serialized runtime gate;
- post-activation authority invalidation fail-closes effective REDUCING, and only a
  new manager RUNNING CAS can restore entry authority;
- positive compounding is either disabled or uses the separately approved, versioned
  venue-finality policy and deterministic maturity cutoff; drawdown uses the same
  signed settled-cashflow cohort;
- model-v2 epochs create no revision-016 reservation/claim/lease or shared virtual-
  owner records, and protected dispatch prevents those writers from running;
- legacy reports remain reproducible;
- the final stable official NT release passes the adapter matrix and rollback canary,
  and the temporary v1.224 exact-leg REDUCING patch is removed;
- exactly one ACTIVE observer owns a fleet-budgeted, measured request schedule;
- no product-code bind mounts, operational `latest` tags, shared trading keys, relay
  lifecycle writes, or private core hooks remain in the real-money path.

Do not begin the next task until the current task's two reviews are clean and its
handover explicitly identifies the next safe prerequisite.
