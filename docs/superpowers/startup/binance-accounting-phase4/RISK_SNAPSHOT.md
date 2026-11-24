# Risk Snapshot

## Classification

- Level: `critical`
- Reason: this change controls shared demo collateral, compiles into the live execution engine, advances durable reservation state and can reach signed Binance symbol-configuration mutations.

## Primary Risks

- Entry safety: an unclassified or contradictory increasing order could bypass an atomic reservation.
- Exit availability: a reservation/accounting failure must never block a proven reduction, protective stop, forced exit or reconciliation cleanup.
- Durable lifecycle: denial before route, unknown submission, partial fill, cancel, restart and replay must conserve held/committed capital and exact claim identity.
- Signed mutation: every leverage or margin POST must be immediately fenced by the current opaque lease ID, generation, owner and symbol; partial mutation must enter recovery.
- Core compatibility: default-off behavior, generic Nautilus order/event/cache/portfolio semantics and exact submitted quantities must remain unchanged.
- Schema/security: revision 016 grants remain least privilege and revision 014/current 015 contracts remain immutable.
- Deployment: the running fleet comes from a different worktree/image lineage and accounting is stale/reconstructing.

## Required Controls

- TDD for every production change, including a recorded RED before implementation.
- Decimal-only fixed-capital APIs; no float conversion or implicit normalization outside PostgreSQL precision.
- Existing SDK connection/client only; existing FuturesRiskClient signer only; no second registry, signer, client, endpoint or ledger.
- Off returns before validation/conversion/metadata/database access. Observe evaluates exactly once and persists no reservation/claim/lease state. Enforce requires exact approved quantity and lifecycle evidence.
- Compiled Binance adapter verifies same-process `SubmitOrder.params`; unused generic serialization is not changed without proof it is active.
- Connect, reconnect and background refresh are read/confirm-only in enforce mode.
- Sequential specification review, then quality/security review, for every task checkpoint.
- Exact wheel/image build, installed-module-origin proof and compiled importlib execution/reconciliation regression.

## Known Runtime Blocks

- Exact pool choice and exact per-strategy USDT targets are missing.
- The accounting coordinator is stopped and unhealthy.
- Futures pool is `STALE`; epoch is `RECONSTRUCTING`; reconciliation run count is zero.
- Current evidence is not flat/orderless.
- Healthy shadow evidence is less than 24 hours and ended degraded, although historical funding rows exist.
- pgBackRest/PITR is unhealthy; a fresh custom-format pre-migration dump is still mandatory.
- Approved maintenance window, enforce-canary exposure, enforce duration and deterministic rollback trigger are not yet defined.

## Stop Conditions

- Any increasing order can route in enforce mode without exact request/reservation/classification/configuration evidence.
- Any safety/reduce/exit order depends on accounting availability or triggers a symbol-configuration mutation.
- Any signed margin/leverage POST is reachable in enforce mode without immediate DB-fenced lease validation.
- Any off-mode submitted quantity, route, payload or durable state differs from the reviewed base.
- Any mismatch among source head, wheel, image, migration, config hash or served UI asset.
- Any runtime mutation while the selected pool is not freshly signed, flat/orderless where required, ACTIVE, reconciled and within the reviewed rollout contract.
