# Phase 4 Task 4.3: SDK and Compiled Binance Boundary Implementation Plan

> **Execution rule:** Use subagent-driven development one subtask at a time. For every production change: write and run the focused RED, implement the minimum change, run focused GREEN, then obtain sequential specification and quality/security review before continuing.

**Goal:** Extend the existing SDK with the revision-016 reservation lifecycle and fence every increasing-order and signed symbol-configuration boundary while preserving exact default-off and generic Nautilus compatibility.

**Authoritative base:** NT-V3 `c4b6250c5f0e901cd2a6e5869c0b688ac5591ad3`; Strategies `3a034436884db407f62af83e54dc001cbe8908cd`.

**Non-goals:** runtime deployment, signed reads, reset, allocation activation, observe/enforce activation, generic Order/Portfolio/cache/event schema changes, a second DB client, a second Binance signer, or Task 4.4 strategy-entry integration.

## Contract Decisions

1. Use the existing immutable `capital_reservation_mode` (`off|observe|enforce`) and existing `NautilusUIClient` connection.
2. Use canonical `SubmitOrder.params` keys under one reserved mapping, `accounting`, containing `classification`, `request_id`, `reservation_id`, `approved_order_quantity`, `approved_reservation_requirement`, `owner_strategy_id`, `owner_instance_id`, `symbol`, `position_side`, `claim_id`, `lease_id`, `lease_generation`, `desired_leverage`, `desired_margin_type`, and `recovery_required` as applicable. `approved_order_quantity` is always venue order units from immutable `ENTRY_INTENT.desired_quantity`; `approved_reservation_requirement` is the separately denominated held/committed requirement (`USDT` for Futures/Spot buy, native base for Spot sell). Values are strings/integers/booleans; quantities enter/leave domain code as `Decimal` and use canonical fixed-point strings only at the command boundary.
3. The real same-process Strategy -> SubmitOrder -> Binance adapter path already preserves `params`; record this as GREEN characterization. Do not change generic serialization/regeneration unless a runner-used path proves it necessary.
4. In `enforce`, ordinary order lists fail closed unless every increasing leg has an independently exact evidence envelope. Initial Task 4.3 implementation may deny ordinary/mixed lists; exits/safety remain available.
5. Core never infers Spot SELL semantics from side. Every live/demo order declares `ENTRY_INCREASE` or `EXIT_REDUCE`; missing/contradictory classification fails closed only for non-proven increasing orders.
6. The revision-016 reservation function remains the authority that requires an immutable durable `ENTRY_INTENT`; Task 4.3 does not invent a coupling to one particular Phase-3 display/shadow setting.
7. The core adapter performs no DB allocation/reservation work. At the final Binance boundary it validates evidence shape, submitted order units against `approved_order_quantity`, `owner_strategy_id` against the command strategy, symbol/classification and signed/cached symbol configuration supplied by the trusted same-process runner. Owner-instance identity/freshness, fencing generation and lifecycle state remain the protected SDK/function authority and are retested end-to-end in Task 4.4; caller-supplied params alone are never described as proof of current DB state.
8. The existing strategy-side `FuturesRiskClient` remains the only foreground symbol-mutation signer. Core automatic connect/query/first-touch mutations become read/confirm-only in enforce mode. Wiring the strategy signer and six real entry paths is Task 4.4 scope; Task 4.3 supplies its least-privilege validation API but does not edit Strategies.

## Prerequisite 4.3P — Close the revision-016 lease validation interface

The reviewed revision currently authorizes a lease and moves it from `HELD` to
`MUTATING`, but it has no strategy-role function capable of revalidating the
full opaque tuple immediately before each signed POST. Direct table access is
correctly revoked and `read_strategy_reservation_bootstrap` omits owner-instance
identity. Task 4.3 cannot meet the signed-boundary contract without closing
this interface first.

**Files:**

- Modify `alembic/versions/016_fixed_capital_reservations.py` (revision 016 is not deployed)
- Modify `tests/accounting/test_016_fixed_capital_reservations.py`
- Modify `tests/accounting/test_reservation_concurrency_pg.py`
- Modify `scripts/role-separation-grants.sql`
- Modify `tests/test_p1_05_role_separation_grants.py`

**RED contracts:**

- Replace the three-argument evaluator with an identity-complete no-write contract carrying the same pool, strategy, request, instrument, position-side, order-class and native side inputs as reservation. It loads the same immutable `ENTRY_INTENT`; the SDK never supplies an independently computed risk amount as decision authority.
- Factor one locked internal decision calculation used by both evaluate and reserve. It validates intent identity/config hash, derives Futures and Spot-buy safety-buffered requirements, proves Spot-sell native inventory/oversell, checks physical/strategy headroom and lease conflicts, and returns the two explicit quantity dimensions. Evaluate creates no reservation, claim or lease row; reserve alone materializes them.
- For Futures, Spot buy and Spot sell, identical identity inputs produce decision-parity fields (`eligible`, exact block reason, `approved_order_quantity`, `approved_reservation_requirement`, policy/epoch identity) in observe and enforce. REDs cover both approval and every material denial class, including concurrent headroom/lease conflict, while proving evaluation leaves zero Phase4 durable state.
- A strategy-role call validates exact lease ID, fencing generation, owner strategy, owner instance, symbol and one immutable ordered mutation plan under the canonical pool/epoch/lease lock order.
- The mutation plan records one or two canonical steps (`MARGIN_TYPE`, `LEVERAGE`) plus their exact desired values. The first step durably moves `HELD -> MUTATING`; a retry of the same step is idempotent; the second step is accepted only as the next step of the identical plan. Both `MARGIN_TYPE -> LEVERAGE` and `LEVERAGE -> MARGIN_TYPE` plans are tested.
- The protected function joins the linked reservation to its immutable `ENTRY_INTENT` and requires the plan's leverage and margin target values to equal `requested_leverage` and `margin_mode` exactly. A wrong-but-well-formed target leaves the lease `HELD` and authorizes zero POSTs.
- Wrong owner/symbol/generation/plan/value, a skipped/reordered step, released/recovery state, expiry and DB unavailability deny the POST. Expiry before either step durably moves the lease to `RECOVERY_REQUIRED`.
- Reservation/evaluation JSON uses two explicit Decimal fields: `approved_order_quantity` from immutable intent order units and `approved_reservation_requirement` from the reservation hold. REDs cover Futures, Spot buy and Spot sell and prohibit comparing submitted quantity to a USDT margin requirement.
- The function is fixed-search-path `SECURITY DEFINER`, revoked from `PUBLIC`, executable only by `strategy_user`/owner as required, and exposes no direct table DML.
- The legacy `commit_symbol_risk_configuration(uuid,bigint,text)` path is replaced by the strict full-tuple/plan/step contract or explicitly revoked/dropped from `strategy_user`. Static and disposable-PostgreSQL REDs prove the old signature cannot advance `HELD`/`MUTATING`, and source assertions prove the SDK has no call path to it.
- Downgrade still restores the exact current revision-015 contract; revisions 014 and init migration 55 remain byte-identical.

**Implementation:**

- Add one narrow `validate_symbol_risk_configuration_mutation(...)` function and the minimum lease columns needed to bind the immutable plan and last validated step, or equivalently extend the existing wrapper without weakening acquired identity.
- Replace the undeployed evaluator signature and refactor reserve/evaluate through one internal decision function; update migration/static grant signatures and preserve deterministic replay values with unambiguous order-unit and reservation-requirement names.
- Do not grant raw `acquire_symbol_risk_configuration_lease`, the legacy three-argument commit wrapper or generic transition functions. Keep recovery/release coordinator/manager-only.
- Update both the migration grants and the replayed runtime grant script; prove byte-equivalent least privilege in the static role-grant test and disposable PostgreSQL.
- Run the complete Task 4.2, revision lifecycle, role/grant and downgrade lanes; commit the GREEN prerequisite; then obtain sequential specification and quality/security approval before SDK work. Address review findings in separate follow-up commits and repeat both approvals.

**Focused verification:**

```bash
python3 -m pytest -q tests/accounting/test_016_fixed_capital_reservations.py
python3 -m pytest -q tests/accounting/test_016_fixed_capital_reservations.py tests/accounting/test_capital_transfers_atomic.py tests/accounting/test_reservation_concurrency_pg.py tests/accounting/test_capital_adjustment_api.py tests/test_p1_05_role_separation_grants.py
python3 -m pytest -q tests/accounting/test_observation_coordinator.py::test_repository_sweeps_expired_symbol_leases_only_through_protected_function tests/accounting/test_observation_coordinator.py::test_shadow_ledger_cycle_is_reachable_replay_safe_and_records_snapshot_reconciliation tests/accounting/test_observation_coordinator.py::test_spot_symbol_sweep_is_bounded_round_robin_and_covers_non_usdt_quotes
python3 -m pytest -q tests/accounting/test_011_accounting_observation.py tests/accounting/test_012_accounting_journal.py tests/accounting/test_013_accounting_transfer_event_type.py tests/accounting/test_014_strategy_accounting.py tests/accounting/test_015_nui_pnl_misattribution.py tests/accounting/test_016_fixed_capital_reservations.py
python3 -m ruff check alembic/versions/016_fixed_capital_reservations.py tests/accounting/test_016_fixed_capital_reservations.py tests/accounting/test_reservation_concurrency_pg.py tests/test_p1_05_role_separation_grants.py
git diff --check
```

## Subtask 4.3A — Existing SDK reservation lifecycle

**Files:**

- Modify `nui/sdk/client.py`
- Modify `tests/accounting/test_strategy_accounting_client.py`

**RED contracts:**

- Off mode returns before Decimal conversion, envelope validation, metadata access, lock acquisition or DB access.
- Observe evaluates once with exact Decimal quantity, returns original quantity, creates no durable reservation/claim/lease state and rolls back/ends the read transaction on success and failure.
- Enforce uses the revision-016 reserve function, rejects ineligible/partial/malformed decisions, and returns exact `approved_order_quantity` plus the separately typed `approved_reservation_requirement` and opaque lifecycle IDs.
- Mutating lifecycle calls commit once on success, roll back on every error, unwrap one JSONB result consistently and never expose direct release/orphan functions to a strategy role.
- Replay quantities are normalized exactly to PostgreSQL `NUMERIC(38,18)` before comparison; no float is accepted.
- Lease authorization and the new immediate-pre-POST validation use the exact protected revision-016 functions and explicit transactions.

**Implementation:**

- Add `_capital_reservation_mode()` and one private JSONB function helper to `NautilusUIClient`.
- Extend `read_strategy_capital_snapshot()` to the full revision-016 fixed-capital fields without changing off behavior.
- Add typed evaluate, reserve, claim activation/mark-SUBMITTING, mark-SUBMITTED, consume/amend, bootstrap/begin-release, lease authorization and lease-validation methods matching the existing strategy-role grants. Do not add manager orphan recovery, coordinator-only final release or direct table access.
- Use existing connection locks, explicit commit/rollback and the current retry boundary; close every implicit read/error transaction.

**Focused verification:**

```bash
python3 -m pytest -q tests/accounting/test_strategy_accounting_client.py
python3 -m ruff check nui/sdk/client.py tests/accounting/test_strategy_accounting_client.py
git diff --check
```

After focused GREEN and self-review, commit `feat(accounting): add reservation lifecycle client`; then obtain specification approval followed by quality/security approval. Review fixes use separate commits and repeat both approvals.

## Subtask 4.3B — Binance config and final submit fence

**Files:**

- Modify `nautilus_core/nautilus_trader/adapters/binance/config.py`
- Modify `nautilus_core/nautilus_trader/adapters/binance/futures/execution.py`
- Modify `nautilus_core/nautilus_trader/adapters/binance/execution.py` only if the common list route must be denied at the final adapter boundary
- Modify focused tests under `nautilus_core/tests/integration_tests/adapters/binance/`

**RED characterization and contracts:**

- Prove the real same-process path preserves the exact evidence mapping into the Binance adapter.
- Config defaults exactly to `off`; only `off|observe|enforce` are accepted and frozen round-trip preserves the value.
- Off is byte/field/quantity/route compatible with the reviewed base.
- Observe forwards the unchanged quantity and retains existing mutation behavior; Task 4.4 owns the exactly-once evaluation/diagnostic call.
- Enforce denies unclassified, contradictory, recovery-required, wrong-`owner_strategy_id`, wrong-symbol, wrong-side, missing-ID and submitted-order-unit mismatch increasing orders before any Binance order POST. It never compares venue units to `approved_reservation_requirement`. Stale generation/owner-instance/lifecycle is denied by the protected database validation/activation functions, not inferred from self-asserted params.
- The adapter accepts a structurally exact `ENTRY_INCREASE` envelope and forwards the unchanged order only when signed/cached symbol configuration matches. Task 4.3 fixture tests do not claim DB provenance; Task 4.4 must prove that the exact fresh SDK result is propagated unchanged and that no hand-built substitute is used.
- `EXIT_REDUCE`, reduce-only exits and safety-tagged Hedge exits forward without reservation/lease evidence and issue zero configuration POSTs.
- Ordinary/mixed SubmitOrderList cannot bypass the fence. An all-exit/safety list remains available only when every leg is independently proven risk-reducing by existing order fields and the existing RiskEngine safety lane; an `accounting` classification or `safety` tag alone is insufficient.
- In enforce, connect/QueryAccount/background refresh remains signed-read/confirm-only; first-touch mismatch denies rather than mutating/fail-opening.

**Implementation:**

- Add typed reservation mode to `BinanceExecClientConfig`, default `off`.
- Add a narrow evidence parser/validator at the Binance adapter boundary; do not write reservation state or alter generic order/event/cache/portfolio semantics.
- Maintain signed symbol configuration cache from authoritative reads. Never treat missing/stale cache as matching in enforce.
- Preserve legacy automatic leverage/margin behavior exactly in off/observe. Suppress those POSTs in enforce and deny increasing entry on mismatch.
- For Hedge safety orders with `reduce_only=False`, require the existing canonical safety-lane tag plus cached native open-position side/quantity proof; test that a spoofed tag, params classification or wrong native side cannot obtain the bypass.

**Focused verification:**

```bash
python3 -m pytest -q nautilus_core/tests/integration_tests/adapters/binance/test_config_validation.py
python3 -m pytest -q nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py
python3 -m pytest -q nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py
python3 -m ruff check nautilus_core/nautilus_trader/adapters/binance/config.py nautilus_core/nautilus_trader/adapters/binance/futures/execution.py nautilus_core/tests/integration_tests/adapters/binance
git diff --check
```

After focused GREEN and self-review, commit `feat(binance): fence reserved entry submissions`; then obtain specification approval followed by quality/security approval. Review fixes use separate commits and repeat both approvals.

## Subtask 4.3C — Exact wheel/image and integration proof

**Files:**

- Modify `scripts/test-accounting-release.sh`
- Modify `tests/accounting/test_release_lane.py`
- Create the Task 4.3 release evidence under `docs/sys_docs/_forensics/accounting/phase4/`

1. Before any core edit, add only the characterization test, build the reviewed base wheel/image, and run that node from `/tmp` against installed site-packages:

```bash
./scripts/build-nautilus-wheel.sh
docker build --build-arg NT_CORE_BUILD_MODE=release-wheel --build-arg NTV3_BUILD_COMMIT=c4b6250c5f0e901cd2a6e5869c0b688ac5591ad3 --build-arg NTV3_BUILD_SOURCE=accounting-phase4-task43-base --tag nt-v3-accounting-task43-base:c4b6250 --file runner/Dockerfile .
docker run --rm --user 0 --volume "$PWD/nautilus_core/tests:/opt/ntv3-venv/lib/python3.12/site-packages/tests:ro" --workdir /tmp --entrypoint /bin/sh nt-v3-accounting-task43-base:c4b6250 -c 'python -m pip install --quiet "pytest>=7.4.4,<8.0.0" pytest-asyncio==0.23.8 pytest-timeout "pytest-mock>=3.15.1,<4.0.0" "aiohttp>=3.13.3,<4.0.0" "pytest-aiohttp>=1.1.0,<2.0.0" && python - <<"PY"
import nautilus_trader.adapters.binance.config as c
import nautilus_trader.adapters.binance.futures.execution as e
import nautilus_trader.execution.messages as m
assert "/site-packages/" in c.__file__ and "/site-packages/" in e.__file__
assert m.__file__.endswith(".so") and "/work/" not in m.__file__
print(c.__file__, e.__file__, m.__file__, sep="\n")
PY
exec python -m pytest -q -p no:cacheprovider --import-mode=importlib /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_execution_futures.py -k reservation_params_reach_futures_submit_boundary'
```

2. Extend the Phase 4 release lane to include the focused config/submit tests and installed-wheel origin checks.
3. Run the exact complete boundaries after implementation:

```bash
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration bash scripts/test-accounting-release.sh phase4
python3 -m pytest -q tests/accounting/test_binance_account_source.py tests/accounting/test_binance_income_source.py tests/accounting/test_observation_coordinator.py
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/binance-accounting-phase4-integration bash scripts/test-accounting-release.sh phase3
```

The pre-Task4.3 baselines are Phase4 settings 111, reuse 1, Task4.2 68 and Strategies 69; Task8 228; Phase3 settings 21, schema 63, SDK 24, attribution 39, wallet 134, reset 49, UI 55/1 skipped, Playwright 16, compiled core 356 and Strategies 106. New tests increase only the applicable Task4.3 counts; every unchanged lane must retain its baseline.

4. Build exactly one final release wheel with `./scripts/build-nautilus-wheel.sh` and record SHA-256.
5. Build the release-wheel runner image from `runner/Dockerfile`; record immutable image digest.
6. Run pytest from `/tmp` with `--import-mode=importlib`; prove Binance config/execution imports resolve from installed site-packages and `nautilus_trader.execution.messages` resolves to the compiled extension.
7. Run compiled execution/reconciliation suites and default-off six-runner compatibility.
8. Obtain final sequential Task 4.3 specification approval, then quality/security approval.
9. Commit release evidence. Do not deploy.

Task 4.4 must then wire the existing Strategies `FuturesRiskClient` to the new
lease validator, make its background/startup/calibration paths read-only in
enforce mode, and close the local compiled `Strategy.submit_order` denial
case. A duplicate/market-exit denial before routing is a known-unsubmitted
terminal outcome, not an unknown venue submission. Task 4.4 must add or reuse a
reviewed least-privilege function/writer that consumes a durable local
`OrderDenied` event with null venue-order identity, verifies that no route was
attempted, and atomically releases the reservation/claim; the manager-only
orphan recovery function is not an automatic runner path. Adapter/order-POST
failure after routing retains
`SUBMITTING`/recovery state. No runtime deployment is permitted between Tasks
4.3 and 4.4.

## Runtime Gate After Task 4.3

Even a fully GREEN Task 4.3 does not authorize migration or deployment. Before Task 4.7 runtime operations:

- confirm exact pool selection and exact per-strategy targets with 10% HOUSE remainder;
- complete Tasks 4.4-4.7 and all sequential reviews;
- prove fresh backup/restore evidence and approve a maintenance window;
- obtain fresh signed flat/orderless evidence before reset;
- activate a conserved ACTIVE epoch and restore healthy reconciliation;
- produce at least 24 hours plus one funding event of healthy shadow evidence, unless a separate reviewed design explicitly changes that settled gate;
- define the S3 canary exposure, duration and deterministic rollback trigger.
