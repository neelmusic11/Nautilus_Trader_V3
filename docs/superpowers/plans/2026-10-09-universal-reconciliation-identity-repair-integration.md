# Universal Reconciliation Identity Repair Integration Plan

> **For agentic workers:** REQUIRED: use `superpowers:subagent-driven-development` when permitted and available, otherwise `superpowers:executing-plans`. Execute only in the named isolated worktrees; do not merge or deploy from these branches. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish a core-owned, non-mutating position-readiness boundary and a uniformly propagated identity contract that can later support evidence-backed journal identity repair without permitting bridge-owned reconciliation, direct journal mutation, or automatic repair.

**Architecture:** Each semantic identifier has exactly one authority and is propagated without downstream re-derivation. Nautilus core owns readiness acquisition, single-flight, generations, position mode, native reports, and terminal envelopes. The Strategies bridge owns only event-driven request routing and fail-closed evidence validation; legacy orphan-close remains a separate bare-position-report lane. Repair persistence, migration application, automatic enqueue, deployment, and release remain out of scope until their later gates pass.

**Tech Stack:** Git worktrees; Python/pytest; Cython Nautilus core; Nautilus MessageBus; PostgreSQL migration static checks; GitHub pull-request CI.

## Locked safety boundary

- Canonical roots `/home/neelesh/NT-V3` and `/home/neelesh/Nautilus_Strategies` remain read-only.
- NT-V3 implementation worktree: `/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration`.
- Strategies implementation worktree: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration`.
- No deployment, production-data mutation, live repair, container rebuild/restart, schema application, automatic repair, or merge to `main`.
- Any operator-authorized live shutdown is limited to sequentially stopping strategy runners after forensic capture. Platform infrastructure remains running and nothing is restarted in this plan.
- Task 0 remains read-only and in-memory. Writer and migration implementation cannot begin until Task 0 and its reviews are clean.

## Canonical identity contract

| Identifier | Authority | Allowed use |
|---|---|---|
| `manager_strategy_id` | strategy YAML/manifest | NUI, journal, commands, notifications |
| `order_id_tag` | resolved once by the runner | core ClientOrderId namespace and bridge trigger/firewall hint |
| `nt_strategy_id` | actual instantiated `Strategy.id` | core cache, events, and exact topics |
| `execution_client_id` | actual registered execution client | readiness routing only; never ownership |
| `account_id` | adapter/core event or report | exact account scope; never inferred from client or venue |
| `instrument_id` | core `InstrumentId` | exact instrument scope; never symbol-only matching |
| `opening_client_order_id` | first fill/core position | immutable provenance retained in pending/evidence context |
| `cache_position_id` | core `Position.id` | cache-side identity |
| `reported_position_id` | adapter `PositionStatusReport.venue_position_id` | adapter-reported comparison target with explicit semantics |
| readiness request ID and generations | core readiness request/envelope | ephemeral correlation, replay, and freshness audit metadata only |

Uniformity means one authority per semantic identifier, not one overloaded universal ID. Parsed order tags are routing hints only and can never establish repair ownership.

---

### Task 1: Integrate without altering deployed state

**Files:**
- Modify only files selected by the rebase conflict set.
- Add: `docs/superpowers/plans/2026-10-09-universal-reconciliation-identity-repair-integration.md`

- [x] Rebase the dedicated integration branch onto the fetched `origin/main`.
- [x] Resolve only conflicts necessary to retain current-main changes and the Task 0 readiness boundary.
- [x] Inspect the resulting diff for unintended deployment, compose, migration, or direct identity-mutation changes.

### Task 2: Verify the core-owned readiness boundary

**Files:**
- Test: `nautilus_core/tests/unit_tests/live/test_execution_client.py`
- Test: `nautilus_core/tests/unit_tests/live/test_execution_engine.py`
- Test: `nautilus_core/tests/unit_tests/live/test_position_readiness_envelope.py`
- Test: `nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py`

- [x] Build the branch-local core runtime and run the Task 0 focused readiness tests.
- [x] Run the schema/init static checks affected by the feature’s migration-count changes.
- [x] Record failures as integration blockers; do not weaken tests or alter deployment configuration to force a pass.

### Task 3: Publish for review and audit status

**Files:**
- Modify: this plan’s checklist status only after command evidence is available.

- [x] Commit only the rebased feature and integration plan after verification evidence is captured.
- [x] Push the integration branch to GitHub and open a draft pull request targeting `main`.
- [ ] Report branch/PR status, exact test results, merge conflicts resolved, and remaining no-go deployment gates.

### Task 4: Capture live evidence and stop only strategy execution

**Files:**
- Create: `docs/sys_docs/_forensics/2026-10-11/identity-repair-pre-shutdown/README.md`
- Create: evidence files under the same directory from read-only runtime inspection.

- [x] Record UTC/local timestamps, current commits, active strategy containers, image IDs, container inspection, health, restart counts, mounted configuration, and recent shutdown-relevant logs.
- [x] Record read-only cache/position and journal observations needed to investigate the current reconciliation alert storm without changing data.
- [x] Verify the exact active strategy-runner set immediately before shutdown.
- [x] Stop the five observed strategy services sequentially: `s5-elliot-v5ho-30m`, `at-v11-ho`, `s8-elliotv5ho-5m`, `s4-ralli-v1`, and `ns4dca-ctl`.
- [x] Verify those strategy containers are stopped and their strategy processes are absent.
- [x] Verify platform services remain running: PostgreSQL, Redis, manager, backups, data updater, instrument provider, health monitor, Telegram relay, and socket proxies.
- [x] Do not restart, recreate, rebuild, remove, or deploy any container.

### Task 5: Make the Task 0 identity trigger reachable

**Files:**
- Modify: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/strategies/shared/nui_bridge_actor.py`
- Test: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/tests/test_nui_bridge_identity_readiness_routing.py`
- Test: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/tests/test_nui_bridge_isolation.py`

- [x] RED: publish an `EXTERNAL` position event through a real MessageBus topic and prove the current bridge does not receive it.
- [x] GREEN: subscribe and unsubscribe explicitly to `events.position.EXTERNAL` while retaining the exact local strategy position topic.
- [x] RED/GREEN: define a dedicated, typed identity-mismatch classifier. Do not route generic reconciliation events into readiness.
- [x] RED/GREEN: an eligible identity mismatch emits exactly one `GeneratePositionReadiness` and zero `GeneratePositionStatusReports`.
- [x] RED/GREEN: orphan-close emits exactly one legacy `GeneratePositionStatusReports` and zero readiness commands.
- [x] Verify there is no polling, no dual request, no readiness fallthrough into orphan-close, no reconciliation-helper call, and no PG/cache mutation.

### Task 6: Propagate and verify canonical runtime identity

**Files:**
- Modify: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/strategies/run.py`
- Modify: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/strategies/shared/nui_bridge_actor.py`
- Test: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/tests/test_runner_nt_core_build_mode.py`
- Test: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/tests/test_nui_bridge_identity_readiness_routing.py`

- [x] RED: prove an explicit valid `order_id_tag` override is lost by the bridge’s independent derivation.
- [x] GREEN: resolve the effective tag once in the runner and pass the same `order_id_tag` to both strategy and bridge configuration.
- [x] Remove duplicate bridge tag maps/derivation from all identity-firewall and readiness paths.
- [x] RED/GREEN: validate standard core ClientOrderId grammar from the right without hardcoding a TraderId tag such as `NT`.
- [x] Require `use_uuid_client_order_ids=false`, `use_hyphens_in_client_order_ids=true`, and a numeric standard counter for Task 0 eligibility; fail closed for custom/unknown forms.
- [x] Treat a parsed tag only as a trigger/firewall hint, never as identity ownership proof.
- [x] RED/GREEN: after `node.build()` and before `node.run()`, require exactly one actual runtime StrategyId matching the expected ID.
- [x] RED/GREEN: require exactly one actual registered execution ClientId matching the configured readiness route.
- [x] Keep future multi-client support behind an explicit one-to-one account-to-client mapping; never infer it from venue, topic, account prefix, symbol, or direction.

### Task 7: Correct bounded readiness correlation and evidence validation

**Files:**
- Modify: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/strategies/shared/nui_bridge_actor.py`
- Test: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/tests/test_nui_bridge_identity_readiness_routing.py`

- [x] RED/GREEN: reserve pending capacity before dispatch; when full, send nothing and never evict an in-flight request.
- [x] Retain manager StrategyId, verified NT StrategyId, canonical order tag, full opening ClientOrderId, client/account/instrument IDs, cache target ID, venue, request time, and deadline in immutable pending context.
- [x] RED/GREEN: accept a healthy raw-native hedge envelope containing sibling LONG/SHORT reports only when exactly one report matches the target reported position ID.
- [x] Key accepted evidence by `(manager_strategy_id, venue, account_id, verified_position_mode, cache_position_id)`; exclude routing ClientId, request ID, and generations from semantic identity.
- [x] Apply the per-identity generation partial order: reject either lower component; treat an equal pair for the same identity as a duplicate; accept component-wise non-decreasing pairs with at least one increase; allow an equal pair for distinct identities sharing a core flight.
- [x] Validate `mode_timestamp <= report_observation_timestamp <= completion_timestamp <= receive_time`, caller deadline, and configured freshness. A late-joining caller may validly observe a mode sample that predates its request.
- [x] Retain request ID, generations, timestamps, outcome, health, provenance, and verified mode as receipt metadata for later audit.
- [x] Reject absent, late, stale, degraded, unsupported, mismatched, cross-account, cross-instrument, derived, synthetic, FLAT, and `COMPLETE_EMPTY` evidence.
- [x] Keep accepted evidence bounded, immutable, read-only, and in memory. Do not write PG, change cache ownership, or enqueue repair.
- [x] Initially consider only Binance Futures `HEDGING` potentially actionable. Treat Binance `ONE_WAY` and all other adapters as unsupported until they provide tested fresh-mode, report-timestamp, and stable reported-position-ID semantics.

### Task 8: Verify Task 0 and complete the mandatory reviews

**Files:**
- Modify only tests and production files named in Tasks 5–7.

- [x] Run each behavioral test once RED before its corresponding production change and record the expected failure.
- [x] Run the focused Strategies routing/isolation/runner suites against the branch-local compiled core.
- [x] Run the four mandated core readiness suites with `-o addopts=''` only if the stale ordering-plugin options require it; record the harness limitation.
- [x] Run compatibility import/tests against the currently deployed wheel. The accepted Task-0 module skip is permitted only when paired with a real old-wheel import smoke test and branch-core behavioral coverage.
- [x] Run relevant shared reconciliation and orphan-close regression suites, fatal Python static checks, and `git diff --check`; preserve the four unrelated pre-existing shared-suite failures as an explicit baseline.
- [x] Complete Round 1 code review and independent adversarial audit; surface every finding to the operator before applying fixes.
- [x] Apply only operator-approved fixes.
- [x] Complete Round 2 code review and independent adversarial audit; repeat the human checkpoint for any new finding.
- [x] Do not commit or push until two clean review/audit rounds are recorded. Do not merge.

## Final adversarial correction sequence — execute strictly in order

The 2026-10-12 adversarial audit supersedes acceptance of the initial Tasks 5–7
implementation. Their checked items remain historical RED/GREEN evidence only; Phase 1
is not complete until Tasks 9–13 below pass. No later task may start before the prior
task is green.

### Task 9: Harden the core readiness-v1 contract

**Files:**
- Modify: `nautilus_core/nautilus_trader/execution/reports.py`
- Modify: `nautilus_core/nautilus_trader/execution/messages.pyx`
- Modify: `nautilus_core/nautilus_trader/adapters/binance/futures/execution.py`
- Test: `nautilus_core/tests/unit_tests/live/test_position_readiness_envelope.py`
- Test: `nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py`

- [x] RED/GREEN: require an exact non-empty built-in `str` request ID, a positive non-Boolean integer request generation, and an exact integer contract version equal to `1`.
- [x] RED/GREEN: make `is_native_identity_proof` require `COMPLETE`, `HEALTHY`, verified mode metadata, aligned non-empty raw reports/provenance, exact `NATIVE` provenance, exact `LONG`/`SHORT` sides, strictly positive quantities, non-null unique reported position IDs, and exact request account/instrument scope.
- [x] Keep proof restrictions in the proof predicate, not general `PositionStatusReport` or envelope construction, so `COMPLETE_EMPTY`, explicit FLAT, and unsupported-mode legacy reports remain representable but non-actionable.
- [x] RED/GREEN: for the fresh Binance Futures mode query, set `mode_source_generation` from the core-owned request generation so client reconstruction cannot reset the consumer watermark.
- [x] Document bounded terminal tombstones as duplicate-suppression QoS only; unique request UUIDs, exact pending correlation, and generations remain the safety boundary.
- [x] Run the four mandated Task 0 core suites before proceeding to Task 10.

Task 9 verification (2026-10-12): the expanded tests first failed on 12 contract/proof cases; after narrowing the Binance generation assertion and compiled-command version case, the decisive RED was 2 failures. The branch-local debug build then succeeded, both package and isolated bare-extension imports resolved from this worktree, the focused readiness/Binance suite passed `173 passed`, and the four-file Task 0 gate passed `235 passed`. Focused Ruff, Python byte compilation, and `git diff --check` passed. Pytest used `-o addopts=''` solely because the isolated environment lacks the provider for the stale `--new-first --failed-first` ordering options.

### Task 10: Resolve readiness capability and runtime identity explicitly

**Files:**
- Modify: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/strategies/run.py`
- Test: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/tests/test_runner_nt_core_build_mode.py`

- [x] RED/GREEN: replace overloaded empty ClientId state with an immutable readiness decision containing `enabled`, optional exact `client_id`, contract version, and disabled reason.
- [x] Enable Phase 1 readiness only for a configured NUI actor, available readiness-v1 core, exactly one deterministic execution client, eligible standard ClientOrderIds, and a code-approved Binance Futures adapter capability.
- [x] Disable readiness without blocking node startup for dry-run, no NUI, old core, zero/multiple clients, Binance Spot, Bybit/unknown adapters, custom/UUID order IDs, or ambiguous routing.
- [x] Always validate exactly one actual runtime StrategyId and exact expected equality after `node.build()`.
- [x] Validate execution ClientId only when readiness is enabled; an empty/disabled route must not assert zero registered clients.
- [x] Remove the arbitrary-Bybit readiness assertion. Bybit remains disabled until its adapter passes the capability matrix.
- [x] Treat Task 0 order-ID format as readiness eligibility, not a global startup restriction.
- [x] Reject unsupported/ambiguous client-key normalization rather than claiming a route that NodeBuilder cannot construct.

Task 10 verification (2026-10-12): the expanded runner tests first failed `21 failed, 48 passed`. The structured decision and runtime validation then passed `70 passed` against both the deployed `1.224.0` wheel and the branch-local Task 0 core. The deployed wheel selected the explicit `core_v1_unavailable` disabled path; the branch-local runtime enabled only the exact Binance Futures capability. Focused Ruff, Python byte compilation, and `git diff --check` passed.

### Task 11: Make bridge lifecycle, classification, and dispatch fail closed

**Files:**
- Modify: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/strategies/shared/nui_bridge_actor.py`
- Test: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/tests/test_nui_bridge_identity_readiness_routing.py`
- Test: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/tests/test_nui_bridge_isolation.py`

- [x] RED/GREEN: subscribe to the exact readiness response topic before any position trigger topic; on stop unsubscribe triggers first, then responses, then clear pending only.
- [x] RED/GREEN: classify only an exact `PositionOpened` with exact native identifier types, external strategy ownership, complete canonical identity, matching propagated order tag, exact configured client, and non-conflicting cache client evidence.
- [x] Reject `PositionChanged`, `PositionAdjusted`, `PositionClosed`, subclasses, duck objects, malformed IDs, and unsupported capability without dispatch.
- [x] Before capacity checks, sample one nonnegative receive clock and reclaim only pending entries where `now > deadline`; preserve equality at the deadline.
- [x] Suppress duplicate in-flight canonical mismatches, reject request-ID collisions without overwriting, reserve pending before send, and remove only the local reservation if send raises.
- [x] If accepted evidence is already full for a new identity, reject before dispatch; never send a request whose safe receipt cannot be retained.
- [x] Preserve strict lane separation: exactly one readiness command, zero legacy position-status commands, no polling/retry timer, and no reconciliation/PG/cache/Telegram side effect.

Task 11 verification (2026-10-12): the focused lifecycle/classification/dispatch RED produced `10 failed, 16 passed, 63 deselected`. After the fail-closed changes, the complete routing plus isolation suites passed `95 passed`. The tests cover response-first subscription, trigger-first shutdown, pending-only clear, exact event/identifier classification, malformed and cache-conflict rejection, duplicate in-flight suppression, strict deadline reclamation, UUID collision preservation, local-reservation cleanup, accepted-state preflight capacity, and orphan/readiness lane separation. Focused Ruff (with only the file's preserved import-order exception), Python byte compilation, and `git diff --check` passed.

### Task 12: Make terminal consumption total and evidence storage atomic

**Files:**
- Modify: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/strategies/shared/nui_bridge_actor.py`
- Test: `/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration/tests/test_nui_bridge_identity_readiness_routing.py`

- [x] RED/GREEN: guarantee the MessageBus handler never raises, so one malformed subscriber input cannot interrupt later subscribers or prevent core terminal tombstoning.
- [x] Before consuming pending, require exact envelope/request classes, exact non-empty string request ID, exact integer v1 contracts, exact typed and equal client/account/instrument scope, and the same pending object.
- [x] Retain pending on uncorrelated type/version/scope failures. After exact correlation, pop once and make every later semantic failure terminal and consuming.
- [x] Validate positive non-Boolean generations, outcome/health/mode, exact tuple shapes, all-native provenance, timestamp/deadline/freshness ordering, exact raw report types/scope, positive quantities, unique reported IDs, unique Binance hedge sides, and exactly one target match.
- [x] Store the single sampled `received_at_ns` in the immutable evidence receipt.
- [x] Replace parallel evidence/generation dictionaries with one atomic `evidence_key -> immutable receipt` registry.
- [x] At capacity, allow a component-wise generation advance for an existing identity but reject a new identity with state byte-for-byte unchanged. Never evict accepted watermarks.
- [x] Emit a visible warning/metric when accepted-state capacity causes fail-closed denial.

Task 12 verification (2026-10-12): the adversarial terminal/evidence expansion first produced `29 failed, 84 passed`. The completed handler and atomic registry then passed `113 passed` across routing and isolation. Coverage includes unhashable and subclass request IDs, exact contract/type/scope correlation with valid-follow-up acceptance, synchronous MessageBus subscriber-chain survival, post-correlation terminal consumption, exact tuple/report types, timestamp ordering, zero target/sibling rejection, duplicate reported-ID and hedge-side rejection, component-wise generation advances, stale replay denial, receive-time retention, full-state new-identity denial without eviction, and a visible capacity warning. Focused Ruff, Python byte compilation, and `git diff --check` passed.

### Task 13: Verify compatibility and repeat independent reviews

- [x] Run the four core Task 0 suites with the branch-local compiled runtime and record the stale-addopts harness limitation.
- [x] Run the focused Strategies routing, isolation, runner, firewall, external-event, and orphan-close suites against branch core.
- [x] Run deployed-wheel `1.224.0` compatibility import/tests; Task 0-only skips remain acceptable only with true old-wheel import coverage.
- [x] Run the broad shared reconciliation suite and confirm only the four recorded unrelated baseline failures remain.
- [x] Run focused static checks, byte compilation, and `git diff --check` in both worktrees.
- [x] Complete a fresh spec-compliance review, code-quality review, and adversarial audit; surface all findings before applying any further change.
- [x] Repeat until two clean review/audit rounds are recorded.
- [x] Do not commit, push, merge, restart, deploy, migrate, mutate production data, or enable repair in this sequence.

Task 13 verification (2026-10-12): after review-driven RED -> GREEN regressions for exact core report-field types, a total non-throwing native-proof predicate, and runner/bridge public-contract capability parity, the branch-local four-file core gate passed `244 passed`; the focused Strategies branch-core gate passed `208 passed`; and deployed-wheel `1.224.0` compatibility passed `100 passed, 1 skipped`. The broad shared-reconciliation/orphan gate retained exactly the four recorded unrelated baseline failures (`4 failed, 81 passed`). Focused Ruff, Python byte compilation, and `git diff --check` passed in both worktrees. Core pytest continued to use `-o addopts=''` only to remove the stale unavailable `--new-first --failed-first` ordering options. No commit, push, merge, restart, deployment, migration, production-data mutation, or repair enablement occurred.

Task 13 review disposition (2026-10-12): after every surfaced finding was corrected through a recorded RED -> GREEN cycle, two consecutive independent read-only review rounds returned CLEAN across Tasks 9–12 and the ownership amendment. The final reviews rechecked total/non-throwing core proof semantics, exact public contracts and native types, core-owned generation/mode provenance, complete runner capability gating, disabled-route startup behavior, exact bridge correlation-before-consumption, pending/evidence capacity, non-evicting per-identity watermarks, lifecycle ordering, adapter neutrality, and strict separation from legacy orphan-close/reconciliation/PG/cache lanes. Task 13 is complete locally. The work remains uncommitted and unpushed; PR #146 remains draft and no live-system or database action occurred.

### Deferred multi-broker contract

- [ ] Future routing uses an exact typed `AccountId -> ClientId` map with no wildcard, default, prefix, venue, symbol, side, or direction inference.
- [ ] Every mapped client must be registered and its adapter capability must be approved in code; YAML cannot declare an unsupported adapter capable.
- [ ] Bybit requires a native readiness override, exact account/client validation, fresh verified mode, stable reported-position-ID semantics, raw provenance, report timestamps, empty-result behavior, restart tests, and an integration suite equivalent to Binance Futures.
- [ ] Multiple independent accounts on the same venue require a reviewed core routing extension or one genuinely multi-account adapter; a mapping alone is insufficient under the current one-client-per-venue engine routing rule.

## Deferred phases and hard gates

### Phase 2: Fleet and adapter compatibility

- [x] Verify every runnable strategy’s actual post-build identity tuple and fleet-wide order-tag uniqueness for each simultaneously runnable environment/venue/account scope.
- [x] Keep S1 custom-ID strategies hard-blocked until a separate reviewed migration adopts core IDs or a restart-durable custom-ID contract.
- [x] Add an adapter capability matrix covering verified mode, reported-position-ID semantics/version, report timestamps, empty results, restart behavior, and account-to-client uniqueness.
- [x] Do not describe the feature as universal or repair-eligible beyond adapters that pass the matrix.

Phase 2A fleet checkpoint (2026-10-12): the read-only fleet admission suite derives the runnable set from the canonical NT-V3 `strategies.d/*.yml` launch overlays and passed `16 passed`. It requires a unique, nonempty one-to-one tuple of manager StrategyId, predicted NT StrategyId, and order tag; it also pins an explicit readiness-capability decision for every active overlay. For each of the six overlays, the gate built a throwaway node with dummy testnet credentials, invoked the production runner's post-build identity validator, inspected the actual StrategyId and registered ClientId, and immediately disposed the node. Every actual tuple matched the table below. `node.run()` was never called, no client connected, and no live container, database, or production data was touched.

| Active overlay | Manager StrategyId | Predicted NT StrategyId | Tag | Account/client | Readiness v1 |
|---|---|---|---|---|---|
| `at-v11-ho.yml` | `at_v11_ho_binance_nt` | `AdaptiveTrendV11_NTStrategy-AT` | `AT` | futures / `BINANCE` | enabled by code capability |
| `ns4dca-ctl.yml` | `ns4dca_ctl_binance_nt` | `Newstrategy4dcaCTL_NTStrategy-N4` | `N4` | spot / `BINANCE` | blocked: unsupported adapter capability |
| `s3-machete-v8b.yml` | `s3_machete_v8b_binance_nt` | `MacheteV8b_NT-S3` | `S3` | futures / `BINANCE` | enabled by code capability |
| `s4-ralli-v1.yml` | `s4_ralli_v1_binance_nt` | `RalliV1_NTStrategy-S4` | `S4` | futures / `BINANCE` | enabled by code capability |
| `s5-elliot-v5ho-30m.yml` | `s5_elliotv5ho_30m_binance_nt` | `ElliotV5HO_30m_NTStrategy-S5` | `S5` | futures / `BINANCE` | enabled by code capability |
| `s8-elliotv5ho-5m.yml` | `s8_elliotv5ho_5m_binance_nt` | `ElliotV5HO_NT-S8` | `S8` | futures / `BINANCE` | enabled by code capability |

Phase 2B capability matrix checkpoint (2026-10-12): this is an admission matrix, not a declaration of repair eligibility. The matrix remains open until real restart and account-isolation evidence is recorded.

The Binance Futures adapter integration contract now proves that a fresh HEDGING readiness request preserves simultaneous LONG and SHORT reports as distinct all-native evidence, with exact adapter-derived IDs `<InstrumentId>-LONG` and `<InstrumentId>-SHORT`, positive quantities, request-owned mode generation, and a true core native-proof predicate. The focused adapter slice passed `3 passed`; the four-file core gate then passed `245 passed`, with Ruff, Python byte compilation, and `git diff --check` clean. This records the current identity semantics without mislabeling the adapter-derived ID as a broker-issued opaque position ID.

| Adapter/account shape | Verified mode and generation | Reported-position identity | Raw timestamps / empty result | Account-to-client route | Current disposition |
|---|---|---|---|---|---|
| Binance USDT Futures, one account/client | public hedge-mode query; mode generation equals the core request generation | adapter-reported `PositionId` convention, currently synthesized from instrument + side and validated as exact non-flat native identity | native report timestamps; zero raw reports only as `COMPLETE_EMPTY` | exact configured and registered `BINANCE` ClientId | Phase 1 evidence enabled; automatic repair still off; restart/real-account gate open |
| Binance Spot | not an approved hedging identity mode | no approved long/short reported-position identity contract | not qualified | exact client exists but capability is rejected | hard-blocked |
| Binance dual / multi-client | mixed modes, no single route | ambiguous across clients/accounts | not qualified | deliberately rejected as ambiguous | hard-blocked without blocking node startup |
| Bybit or any future adapter | not implemented or audited | semantics/version not established | not established | no code-approved client capability | hard-blocked; requires adapter override and Binance-equivalent integration/restart suite |
| S1 custom ClientOrderId formats | core identity tag is not preserved by the current custom-ID contract | readiness cannot safely bind the opening order to the local identity | not applicable | route otherwise available | hard-blocked by both configured format and the code-owned audited-strategy allowlist; misleading format flags cannot enable it |

### Phase 3: Journal and unapplied migration design

- [x] Before any migration application, distinguish `manager_strategy_id`, `nt_strategy_id`, `cache_position_id`, and `reported_position_id` in schema/API naming.
- [x] Make the journal revision identity-only; telemetry updates must not advance it.
- [x] Populate account, declared mode plus source, canonical InstrumentId, NT StrategyId, cache PositionId, and immutable opening ClientOrderId on the initial journal insert; only fresh core readiness may verify the mode later.
- [x] Inventory and correct every `nt_position_id` and opening-order mutation so ordinary writers never backfill identity; the later repair writer is the only path allowed to use exact-scope revision CAS.
- [x] Correct open-row uniqueness for manager strategy, venue, account, mode, and position scope.
- [x] Hard-block incomplete legacy rows instead of coercing sentinel values.
- [ ] Complete the real PostgreSQL role, lock, restart, outbox, migration, and rollback matrix. The authorized disposable role/lock/apply/replay/reconnect/rollback slice is complete; restart and outbox recovery remain open. Never apply the migration to a live database in this plan.

Phase 3A pre-edit audit (2026-10-12): migration 58 remains unapplied. The current draft is not compatible with the finalized identity contract and must not be rehearsed or released yet.

- Its `live_trades.identity_revision` trigger advances on every row update, so mark-price, uPnL, reconciliation timestamps, close telemetry, and other non-identity writes invalidate a repair preview. The revision must be derived only from exact identity-field changes and must ignore direct revision assignments.
- Candidate columns named `strategy_id`, `native_position_id`, and `journal_nt_position_id` conflate manager ownership, adapter-reported identity, and the core/cache PositionId. They must become explicit `manager_strategy_id`, `reported_position_id`, and `journal_cache_position_id`, with immutable `nt_strategy_id` and opening ClientOrderId provenance retained separately.
- `live_trades` has legacy `strategy_id`, `nt_position_id`, and `opening_order_id` names but no explicit NT StrategyId or canonical InstrumentId. Migration 58 must provide an additive compatibility path; it must not create unsynchronized duplicate writable identity columns.
- `idx_live_trades_identity_scope_open` is non-unique, while the older `uniq_live_trades_open(strategy_id, symbol, pos_dir)` cannot represent venue/account/mode scope. Replacement requires all conflict targets and writers to be updated before the migration can be applied.
- Incomplete legacy scope is currently represented with `__unknown__` sentinel values. Final design must store absence honestly and hard-block the row/candidate; sentinel coercion must not become repair identity.

Production writer inventory requiring compatibility review before migration application:

| Repository | Writer/mutator | Identity risk |
|---|---|---|
| NT-V3 | `nui/sdk/pg_trade_writer.py` | initial insert, opening-order backfill, conflict recovery, two NULL-PositionId backfills, close/telemetry writes keyed by legacy scope |
| NT-V3 | `nui/sdk/client.py` | supplies manager ID, cache PositionId, and opening ClientOrderId to the writer but not account/mode/canonical InstrumentId/NT StrategyId |
| NT-V3 | `nui/sdk/pg_healer.py` | status close by row IDs; telemetry-only and must not advance identity revision |
| NT-V3 | `nui/manager/routers/admin.py`, `nui/manager/routers/trades.py` | manual status/exit updates; must not advance identity revision |
| Strategies | `strategies/shared/nui_bridge_actor.py` | initial cache-projection insert, opening-order backfill, qty/mark/reconciliation/status updates, and legacy PositionId backfills across multiple branches |
| Strategies | `strategies/shared/command_projection.py`, `entry_finalize.py`, `fill_handlers.py`, `position_recovery.py` | row lookup/projection paths that must use exact journal row and full scope when identity is involved |
| Strategies | S1 and S6 strategy-local persistence paths | custom/legacy ID writers; remain hard-blocked until migrated to the canonical contract |

Phase 3 implementation order is therefore fixed: first correct the unapplied schema and static contract tests; next make every initial insert carry the full identity tuple; then remove or exact-scope/CAS-gate identity backfills; finally run throwaway PostgreSQL role/lock/restart/migration/rollback tests. No writer or migration may be used live during this work.

Phase 3 authority amendment (2026-10-12): a normal fill knows the runner-declared OMS mode but does not own venue-mode verification. The journal therefore stores `declared_position_mode` and `position_mode_source` at initial insert; it must never label that value verified. A later repair command must obtain fresh core readiness, compare the verified mode with the declared value, and hard-block absent or conflicting declarations. This avoids both false provenance and a new readiness request on every ordinary fill.

Phase 3A writer checkpoint (2026-10-12): the unapplied migration now advances `identity_revision` only when identity fields change and replaces the legacy open-row uniqueness rule with complete identity scope plus a NULL-preserving incomplete-row quarantine. The SDK, shared `record_open`, both entry-finalize paths, runner, and cache projector now carry the same initial tuple: manager StrategyId, NT StrategyId, venue, AccountId, declared OMS mode with `runner_config` provenance, canonical InstrumentId, cache PositionId, and immutable opening ClientOrderId. Normal fill and cache projection do not claim that the declared mode is verified; readiness remains the sole verification authority.

The SDK and bridge no longer backfill `nt_position_id` or `opening_order_id` from coarse symbol/direction, telemetry, cache aggregation, retry, or legacy reconciliation matches. Inserts use target-free `ON CONFLICT DO NOTHING`; complete conflicts are adopted only after an exact full-identity re-query, while legacy/incomplete conflicts cannot mutate identity and remain repair-ineligible. Focused verification at this checkpoint: NT-V3 writer/schema/SDK tests `48 passed`; Strategies shared writer/finalize tests `59 passed`; bridge isolation `7 passed`; and the selected projection/reconciliation suite retained exactly the four documented unrelated baseline failures with `69 passed`. Migration 58 remains unapplied, its checksum intentionally awaits the final SQL edit, and real PostgreSQL/container validation has not run because live/container mutation is forbidden in this session.

Phase 3A completion checkpoint (2026-10-13): the production-writer inventory was repeated after the initial checkpoint. Both S1 live `PositionOpened` writers now journal the same event-owned account, instrument, NT StrategyId, opening ClientOrderId, declared runner mode/source, and cache PositionId tuple. This does not admit S1 to readiness: its custom ClientOrderId format remains explicitly hard-blocked by the Phase 2 capability gate. S6's live duplicate SDK report now forwards the complete tuple, and restart recovery no longer reinserts an already-open journal row. S11's live path already uses the shared finalizer; its dry-run-only helper remains repair-ineligible. Read-only projection/recovery modules do not assign identity, and close/telemetry paths retain their non-identity scope.

All ordinary SDK and bridge identity backfills are removed. Complete initial inserts and conflict re-reads use the full identity tuple; incomplete legacy rows stay NULL-preserving and hard-blocked. The unapplied migration uses explicit `manager_strategy_id`, `nt_strategy_id`, `cache_position_id`, and `reported_position_id` names, complete-scope open uniqueness, an incomplete-row quarantine index, identity-only revisions, append-only evidence/audit ledgers, and a security-definer scope-lock guard without direct role grants. The checksum was synchronized at this Phase 3A checkpoint; all later Phase 3B SQL edits deliberately make it stale until the SQL slice is final and revalidated.

Fresh Phase 3A verification: NT-V3 schema/writer/SDK gate `50 passed`; Strategies writer/finalizer/isolation and S1/S6 identity gates `70 passed`; S1/S6 Python compilation and focused Ruff passed with only the files' documented pre-existing style codes excluded. The broad shared-reconciliation/orphan gate remained at exactly its four known unrelated fixture-drift failures with `82 passed`. `git diff --check` passed in both worktrees. Migration 58 remains unapplied, and real PostgreSQL/container migration, role, lock, restart, outbox, and rollback rehearsals remain an explicit blocker because this session forbids container and production-system mutation.

### Phase 4: Repair writer and rollout

- [x] Add a versioned, `SECURITY DEFINER` database command function as the sole journal identity mutation owner; bridge and manager code must never issue a direct `nt_position_id` update.
- [x] Make the function lock scope guard, candidate, command, then journal in a fixed order and validate complete immutable scope, actionable lifecycle, candidate version, evidence hash, journal row ID, expected current identity, proposed proven identity, and identity-only journal revision before a one-column CAS.
- [ ] Have the bridge act only as proof orchestrator: obtain fresh readiness evidence inside the command path, re-read cache ownership, rebuild the canonical evidence hash, and submit the exact proof receipt to the function. It must not call reconciliation/orphan helpers or persist from an uncorrelated envelope.
- [ ] Atomically record before/after values, command/actor/readiness receipt metadata, transition to `pending_verification`, and require a separate fresh post-commit verification before a terminal repaired state.
- [ ] Keep the manager command surface to repair ID plus expected candidate version; reject free-form PositionIds and preserve one idempotency key per candidate/version.
- [ ] Keep automatic enqueue default-off until the full compatibility matrix, real PostgreSQL tests, read-only live-stack validation, migration/rollback rehearsal, UI/API evidence, static checks, reviewed rollout/rollback plan, and explicit operator approval all pass.

Phase 4 ownership amendment (2026-10-13): this supersedes the older bridge-owned direct-mutation wording in the original design and handoff. The bridge owns evidence acquisition and verification orchestration only. The manager owns authenticated intent and read APIs only. The database command function is the sole writer of `live_trades.nt_position_id` for this feature. This keeps the mutation transaction beside the candidate/journal locks and makes broker expansion independent of SQL ownership: each adapter must first satisfy the Phase 2 readiness capability contract, while the same database CAS contract remains unchanged.

Phase 4 sequential implementation lock (2026-10-17): a fresh pre-edit inventory found that the migration defines the candidate, observation, audit, intent, claim, and apply data structures, but no production path can yet create or refresh a candidate. The only current candidate inserts are test fixtures. Command orchestration must therefore not start by polling or claiming commands; it first needs a durable, least-privilege observation boundary. Work proceeds in this order:

1. **Task 14 — candidate observation boundary.** Add a versioned `SECURITY DEFINER` observation function and a pure SDK request/canonicalization module. The function, not bridge SQL, owns scope locking, exact open-journal-row selection, stable-key upsert, material-version advancement, immutable first receipt, append-only observation, hard-block classification, and deterministic evidence hash/fingerprint verification. Grant only function execution to the existing non-mutation strategy role; do not grant candidate-table writes. The function must never enqueue a command, mutate `live_trades.nt_position_id`, or send an alert.
2. **Task 15 — passive bridge persistence.** From a newly accepted, exact Task-0 native envelope, re-read the exact cache owner and exactly one complete journal row, build the canonical observation, and call only the Task-14 persistence API. Keep this distinct from passive readiness storage, orphan-close, reconciliation, and Telegram paths. Only positive raw-native evidence with an unchanged exact cache/opening-order owner and an unambiguous exact journal scope may reach the API. Missing, stale, ambiguous, synthetic, derived, cross-account, side-conflicting, or changed-owner evidence performs no write and emits bounded diagnostics. Once that safe scope is established, the Task-14 database function—not the bridge—owns hard-block classification for material journal/economic/identity conflicts.
3. **Task 16 — executor transport capability.** Add a dedicated, capability-gated repair-executor connection boundary using the Core SDK mounted as `sdk.identity_repair_executor`. It must use a separately supplied executor-role DSN, `autocommit=False`, one bounded transaction, deterministic close/rollback, and no fallback to the bridge's hot `strategy_user` or autocommit LISTEN/write connections. Absence of the SDK, migration, secret, or role disables repair execution without affecting strategy startup or passive observation.
4. **Task 17 — command claim and fresh proof orchestration.** Add a separate `rebind_position_identity` poller which calls only `claim_reconciliation_identity_repair_command`; it must not reuse the generic command claimer or issue generic command-table updates. Claim first, then create a command-scoped readiness request keyed by command ID, lease ID, repair ID, candidate version, and request ID. Passive evidence is never proof for this path. Stop/restart/lost-terminal recovery relies on lease expiry and exact durable replay, not optimistic completion.
5. **Task 18 — commit and post-commit verification.** After exact terminal correlation, re-read candidate, exact cache ownership, and exact journal revision; rebuild the same stable evidence hash; submit the fresh receipt through `IdentityRepairApplyRequest`; and accept only the SDK-validated `pending_verification` result. A separate fresh readiness/reconciliation verification transaction owns the later terminal repaired or `verification_failed` transition. No apply response may be presented as repaired.
6. **Task 19 — manager/API/UI and release evidence.** The manager accepts only repair ID plus expected candidate version and uses the intent-role command function. Automatic enqueue remains absent/default-off. Complete authenticated API, CSRF, read-model, UI, screenshots, role/permission, restart/outbox, read-only live-stack, migration/rollback, and operator-runbook gates before any release decision.

Each task requires its own RED -> GREEN evidence and resets the two-consecutive-clean compact review gate. Review agents must use bounded file-scoped prompts and lower-token models. No Task 15+ production wiring begins until Task 14's canonicalization and database ownership are independently clean. No phase authorizes deployment, migration application, container restart/rebuild, live repair, automatic enqueue, commit, push, or merge.

Task 17 ownership amendment (2026-10-18): the bridge may discover only an eligible `nui_commands.id` through its existing fresh read-only strategy-role connection. It must never read `reconciliation_identity_repairs` directly; migration 58 deliberately revokes that table from `strategy_user`. The one existing executor-only `claim_reconciliation_identity_repair_command(BIGINT, TEXT, DOUBLE PRECISION)` function remains the sole claim API—no overload, second queue abstraction, broad table grant, generic claimer, or notification dependency is permitted. In the same transaction as the exact-ID lease transition, the security-definer function validates the command-to-candidate ID/version/manager link and complete command-eligible candidate state, then returns only immutable routing and correlation identity: command/lease, repair ID/version, manager and NT StrategyIds, venue, readiness ClientId, AccountId, verified candidate mode, canonical InstrumentId, cache PositionId, opening ClientOrderId, and authenticated actor/principal. These fields authorize only one fresh Core readiness request; they are not venue proof and must exclude prices, quantities, report provenance, readiness generations, or stored evidence as fresh authority.

Task 17 must therefore delete the provisional direct candidate/post-claim read helpers. The bridge claims the discovered command ID through the dedicated executor-role transport, constructs a separate command-scoped pending record from the SDK-validated claim result, and sends only public `GeneratePositionReadiness`. Core remains the sole owner of monotonic request generation, client/account/instrument routing, adapter queries, verified position mode, raw-native provenance, single-flight, and the terminal envelope. Exact terminal correlation consumes the command pending once and stores proof outside passive Task-0/Task-15 evidence. Task 18 alone may re-read the candidate, cache owner, and journal revision and invoke the database-owned CAS. This amendment is broker-neutral; another adapter such as Bybit must first implement and pass the same Core readiness capability contract, while SQL and bridge ownership remain unchanged.

Task 14 local implementation checkpoint (2026-10-17): the unapplied migration now exposes `record_reconciliation_identity_repair_observation(JSONB)` as the sole candidate/observation persistence boundary, with `strategy_user` receiving function execution only and no direct candidate-ledger write capability. The paired pure SDK request canonicalizes the complete raw-native identity and journal proof, independently bounds `BIGINT` and `NUMERIC(30,12)` values, and uses UTF-8 byte-length-framed SHA-256 domains shared exactly with SQL. Receipt timing/generation metadata is excluded from material identity; unchanged material advances recurrence counters only, while changed proof advances `candidate_version`. SQL independently rejects unknown or malformed fields, preserves provenance array order with ordinality, performs controlled numeric-shape/storage-bound validation before casts, locks scope then candidate then exact journal row, re-samples freshness after locks, classifies incomplete/conflicting evidence fail-closed, appends an immutable observation, and never enqueues a command, mutates `live_trades`, or emits an alert.

The Task 14 RED -> GREEN record includes regressions for deterministic multi-report/Unicode hashing, numeric validation before casts, PostgreSQL storage bounds, canonical receipt tuple binding, fixed lock/freshness order, and execute-only database ownership. The current non-database gate passes `165 passed, 1 deselected`; the deselection is the documented unrelated force-exit literal-source assertion, not a behavioral failure. Focused Ruff, Python byte compilation, `git diff --check`, and migration checksum verification pass; migration 58 is synchronized at `f7c2146920c34d4e52ed41290497fe5b`. Disposable-PostgreSQL tests for role execution, recurrence/material versioning, malformed numeric SQLSTATE `22023`, zero residue, and absence of command enqueue are authored and collect successfully but have not been executed in this checkpoint because container/database execution remains outside the current authorization boundary. Compact Review Round 1 is clean after correction and re-review. Fresh lower-token Round 2 spec and adversarial-quality reviews are also clean; the spec reviewer explicitly rechecked the repository's normalized self-referential checksum convention. Task 14 therefore clears the local static/review prerequisite for Task 15 only. It does not clear the real-PostgreSQL, deployment, migration, restart/outbox, live-stack, automatic-repair, or operator-release gates.

Task 15 local implementation checkpoint (2026-10-18): newly accepted Task-0 evidence is stored first and remains accepted regardless of any observation failure. The actor thread revalidates the exact typed cache Position, opening ClientOrderId owner, configured NT StrategyId/tag/client/account/instrument, positive economics, and cache/native side equality, then freezes those values into an immutable observation seed. A bounded single-flight daemon worker performs only the remaining database work. It reads at most two exact open journal rows using a fresh read-only connection, rejects missing/ambiguous/incomplete/source/side scope, builds the Task-14 canonical request, and invokes only `record_identity_repair_observation` on a separate fresh non-autocommit strategy-role connection. Both connections use one-second connect and two-second statement bounds; neither the bridge hot connection nor any reconciliation, orphan-close, command, cache-mutation, journal-identity-update, enqueue, or Telegram path is used. Stop marks the worker closed to new work and drains its lifecycle lock before component teardown, so no passive observation can commit after `on_stop` returns.

Task 15 TDD began with `5 failed, 108 deselected` for the absent evidence fields, persistence seam, and exact journal contract. The current branch-local readiness/isolation/runner/firewall/orphan gate passes `230 passed`; focused Ruff, Python byte compilation, and `git diff --check` pass. Review corrections added exact cache/native/journal side equality, acceptance-proof exception containment, actor-thread cache snapshotting, fresh read-only journal transport, bounded single-flight execution, synchronized diagnostics, and shutdown draining. Two consecutive compact lower-token spec and adversarial-quality review rounds are now clean on the final code. No PostgreSQL, container, migration, live-stack, repair, enqueue, deployment, commit, push, or merge action was performed. Task 15 clears the local static/review prerequisite for Task 16 only; every real-database and release gate remains open.

Task 16 local implementation checkpoint (2026-10-18): a standalone, currently uncalled `IdentityRepairExecutorTransport` now accepts only an explicitly supplied executor-role DSN and the exact Core SDK mounted at `sdk.identity_repair_executor`. Construction is passive and opens no database connection. PostgreSQL URL DSNs require a valid nonempty host and authority; keyword DSNs use an explicit libpq-key allowlist and reject unknown, duplicate, blank, malformed, or unterminated fields. Execution accepts only the exact Core `IdentityRepairApplyRequest`, creates one fresh connection with fixed connect, statement, and lock timeouts, forces `autocommit=False`, invokes the Core SDK once, and deterministically attempts rollback and close. The Core SDK remains the sole owner of function invocation, result validation, commit, and error rollback. Missing or incompatible SDK, malformed/absent secret, connection failure, missing migration function, or missing executor permission disables only this optional capability; there is no environment lookup, alternate SDK fallback, hot strategy-role/LISTEN connection reuse, runner/bridge wiring, command claim, enqueue, or repair orchestration.

Task 16 TDD and correction cycles expanded the focused Strategies gate to `47 passed`; the paired Core executor SDK gate passes `43 passed`. Focused Ruff, Python byte compilation, and `git diff --check` pass. Two consecutive fresh compact lower-token code/spec and adversarial review rounds are clean after exact-SDK, strict keyword-DSN, and strict URI-authority corrections. No PostgreSQL, container, migration, live-stack, repair, enqueue, deployment, commit, push, or merge action was performed. Task 16 clears the local static/review prerequisite for Task 17 only; it does not enable repair execution or clear any real-database or release gate.

Task 17 local implementation checkpoint (2026-10-18): the existing executor-only `claim_reconciliation_identity_repair_command(BIGINT, TEXT, DOUBLE PRECISION)` function remains the single claim boundary. It atomically leases one exact command, caps the lease at five minutes, validates the linked candidate ID/version/manager and complete command-eligible scope, and returns only immutable routing/correlation identity. Its exact frozen SDK result rejects missing, extra, malformed, mismatched, expired, or non-finite values before commit. The bridge discovers only one eligible `nui_commands.id` on a fresh read-only strategy-role connection, claims it through the dedicated executor-role transport, validates the returned manager/NT-strategy/client/account/venue/mode/instrument/cache-position/opening-order route, and issues exactly one public Core `GeneratePositionReadiness`. Direct repair-ledger reads, the provisional post-claim SELECT, broad table grants, claim-next selection, generic command mutation, passive-evidence reuse, and broker-specific repair rules are absent. Core remains the sole owner of venue queries, monotonic generations, verified mode, raw-native provenance, single-flight, and the terminal envelope. The command terminal is correlated and consumed in a registry separate from passive Task-0/Task-15 evidence; lost terminals and restarts rely only on the bounded durable lease.

Task 17 TDD and correction cycles pass `184` focused Core SDK/schema/checksum tests, the four-file branch-local Task-0 suite at `245 passed`, and the Strategies command/readiness/transport/isolation/runner gate at `298 passed`. Focused Ruff, Python byte compilation, `git diff --check`, and the canonical checksum script pass; migration 58 is synchronized at `313237d148d892f52c88eedfb7743a4c`. Two consecutive fresh lower-token spec/ownership and adversarial review rounds are clean after adding the database-side five-minute lease bound. No PostgreSQL execution, container action, migration application, live-stack action, journal rebind, repair apply/CAS, command completion, automatic enqueue, deployment, commit, push, or merge occurred. Task 17 clears only the local static/review prerequisite for Task 18; it does not establish deployment or release readiness, and Task 18 has not started.

Phase 3B adversarial audit checkpoint (2026-10-13): the first database-owned CAS draft and its uncalled SDK executor reached `37 passed` in focused static/unit tests, but independent reviews correctly returned **NOT CLEAN**. No bridge handler or enqueue surface was added. The following remediation order is locked before integration:

1. Enforce sole-function ownership in PostgreSQL, not only by source convention: protect `nt_position_id` with a database guard, remove inherited/default broad rights from repair tables, and separate repair-owned objects from manager/strategy table ownership. A manager bootstrap/superuser role is not an admissible steady-state executor.
2. Align complete-row uniqueness and SDK completeness with the entire tuple: manager StrategyId, NT StrategyId, venue, AccountId, declared `HEDGING`/`NETTING` mode plus source, canonical InstrumentId, cache PositionId, and opening ClientOrderId. Every missing/empty field is quarantine scope.
3. Repair command atomicity: exact unexpired lease, bridge-exclusive claim, durable command completion, exact idempotent replay after commit/response loss, rollback refusal for active repair commands, and one append-audit record per lifecycle transition.
4. Separate fresh request receipt metadata from the stable candidate hash. The command path must validate exact client/account/instrument/mode/outcome/health/native provenance/report identity/generations/timestamp chain and freshness; hard-block decisions cannot be overridden by a manual command.
5. Establish a single lock order beginning with the stable scope guard, followed by candidate, command, and journal. No trigger may acquire the guard late after another lock.
6. Correct remaining pipeline gaps before claiming uniformity: reserve `rebind_position_identity` from the generic SDK claimer; refuse operator retry without explicit runtime identity context; remove the S6 dry-run duplicate write; and replace bridge cache projection's symbol/direction and hardcoded-Binance key with exact venue/account/mode/instrument/cache identity.
7. Add real throwaway-PostgreSQL success, permission, concurrency, expiry, replay, rollback, restart, and recovery tests in a separately authorized environment. Static/mocked success is not release evidence.

The migration checksum is intentionally stale while these changes are in progress and must be synchronized only after the final SQL edit. Automatic enqueue, schema application, live repair, container operations, and deployment remain disabled.

Phase 3B remediation checkpoint (2026-10-14): items 1–6 above have been implemented in the isolated worktrees but remain uncommitted, unapplied, and not release-approved.

- Migration 58 now creates separate `NOLOGIN NOINHERIT` owner/executor roles, protects `live_trades.nt_position_id` with an owner-only database trigger, revokes repair-object/default broad rights, transfers repair-object ownership, and grants the executor only the versioned `SECURITY DEFINER` command function. The bootstrap `nt_trading_ops` superuser remains explicitly inadmissible as a steady-state executor; deployment wiring to a non-superuser executor is still an open gate.
- The command function validates the complete fresh receipt independently of the stable candidate hash, rejects hard blocks, requires an exact unexpired lease and command/candidate linkage, obtains the scope guard before candidate/command/journal row locks, performs a one-column revision CAS, appends claimed/committed audit events, completes the durable command in the same transaction, and returns the prior committed result for an exact replay after response loss. Rollback now refuses active identity-rebind commands.
- The SDK executor defensively reconstructs and validates the receipt, then verifies exact old identity and exact `revision + 1` in the returned result. The generic SDK claimer reserves `rebind_position_identity` for the future proof orchestrator. Operator retry refuses before journaling or order submission unless account, declared mode/source, canonical instrument and exact runtime NT StrategyId are all supplied.
- The Strategies runtime passes the sole exact account and the runner-owned mode/source/NT StrategyId into the SDK. Cache projection INSERT/sync decisions now use manager StrategyId, venue, account, mode, canonical instrument and cache PositionId; venue is adapter-derived rather than Binance-literal. Locally tagged opening orders are routing hints only and cannot prove position ownership. Incomplete or conflicting journal scope is quarantined without INSERT, sync, rebind, or close.
- Cross-strategy duplicate-owner closure was also removed from symbol/direction scope. A destructive peer-owner decision now requires exact venue, account, mode, instrument and position identity. Symbol/direction remains only for non-destructive legacy grouping and close suppression. The reconciliation dedupe partition uses the same exact broker scope.
- Command enqueue, bridge orchestration, post-commit fresh verification, terminal repaired lifecycle, API/UI exposure, and every automatic path remain absent or disabled. The database function and SDK executor are not called by live code.

Phase 3B static/unit evidence (2026-10-14): after the final replay/audit/full-tuple corrections, the combined Core identity/schema/writer/operator-reservation gate passed `101 passed`; migration checksum/drift gates passed `62 passed`; Strategies exact-projection tests passed `37 passed`; and the combined PG wiring/readiness/isolation/runner gate passed `113 passed, 1 skipped`. The branch-local four-file Task 0 gate passed `245 passed` with both compiled extensions resolving inside this worktree and `-o addopts=''` used only for the stale unavailable ordering options. The broad shared-reconciliation file retained exactly its four documented unrelated baseline failures with `73 passed`. One unrelated pre-existing force-exit structural test still expects an obsolete literal tag-construction statement while production builds the same `cmd:<id>` tag through `_close_tags`; the targeted command-reservation assertion passes. Focused Strategies Ruff passed. Core Ruff reports only three lines already present at `HEAD` (two unused imports in `pg_trade_writer.py` and one unnecessary test f-string); they were not changed as part of this feature.

Validation-boundary incident (2026-10-14): an overly broad local pytest selection accidentally included `tests/test_reconciliation_identity_repair_pg.py`. Its fixtures created ephemeral throwaway PostgreSQL containers and applied migration 58 only inside those disposable databases, contrary to this session's no-container/no-schema-application instruction. The fixtures removed the throwaway containers; a subsequent read-only container inventory showed only the pre-existing live services, and no production database, data, service or container was changed or restarted. That unauthorized run is not accepted as release evidence and will not be repeated. Its two failures were legacy test assumptions about direct lifecycle insertion and late lock acquisition; their specifications were updated but not rerun. All remaining real PostgreSQL, permission, lock, restart, migration and rollback rehearsals require a separately authorized environment.

Authorized disposable-PostgreSQL checkpoint (2026-10-15): the operator explicitly authorized the isolated review/rehearsal slice. Seven fresh-initdb tests passed in `34.26s` using uniquely named, labeled containers with anonymous volumes removed after each test. The tests prove fresh migration initialization; recurrence/version invariants; scope-lock serialization; role-enforced semantic-identity and command ownership; ordinary telemetry permission; successful one-column CAS; exact `revision + 1`; one durable commit audit; DOUBLE PRECISION epoch command completion; exact crash/response-loss replay; stale-lease denial without mutation; concurrent apply convergence to one commit plus one replay; replay after a new database connection; and fail-closed legacy rollback collision followed by successful rollback after the collision is resolved. No production database, production container, canonical checkout, or live data was touched, and no container was restarted.

The authorized RED/GREEN rehearsal found and corrected two database defects before accepting evidence: PostgreSQL does not provide `isfinite(double precision)`, so lease validation now uses an explicit positive finite bound; and the initial apply response omitted two fields present in replay, so both initial and replay responses now use the same durable audit-snapshot shape. The real-PG module was rerun in full after both corrections. Static follow-up passed `112` focused Core/SDK/schema tests and `61` migration checksum tests. Migration 58 is frozen at checksum `5bb811aae5afa67ee4ea929068c8062f`; checksum recheck and `git diff --check` pass.

Strategies follow-up passed `301` focused readiness/writer/routing tests plus the read-only canonical fleet gate at `16 passed`; the broad reconciliation/orphan run retained exactly its four documented unrelated baseline failures with `87 passed`. The branch-local four-file Task 0 gate remains green at `245 passed`, using `-o addopts=''` only for the stale unavailable ordering options. Python byte compilation passed in both worktrees. Focused lint retains only documented pre-existing findings outside the added lines.

Round-2 exact-scope remediation checkpoint (2026-10-16): the subsequent cross-repository audit correctly blocked the bridge command orchestrator. Existing reconciliation, telemetry, close projection, and SDK retry paths still contained broker-incomplete predicates which could collapse two accounts or adapters onto one symbol/direction or bare PositionId. The current isolated diffs now apply the following stricter boundary:

- Position-event journal updates and command projection require one exact manager/NT-StrategyId/venue/account/declared-mode/instrument/cache-PositionId route. Missing or ambiguous scope is a no-op/quarantine, never a fallback to symbol/direction or bare PositionId.
- Native report, present, and flat state is keyed by venue, account, declared mode, canonical instrument, and side where applicable. A flat report from one account cannot erase or close another account's state. Cached native replay retains the exact cache PositionId.
- REST mark-price/uPnL persistence and the shared SDK's open-uPnL/completeness writers accept only mapping-shaped full identity scope. Legacy tuples and incomplete routes are ignored, and exact-target CTEs require exactly one row before telemetry mutation.
- S6 and S11 now pass the same runtime account, declared mode/source, canonical instrument, NT StrategyId, and cache PositionId tuple used by the shared writer. These changes do not make either strategy repair-eligible; Task-0 capability and evidence gates remain authoritative.
- No bridge orchestrator, automatic enqueue, terminal repaired transition, direct bridge rebind, or new reconciliation/orphan coupling has been introduced. Task 0 remains passive and in-memory.

Fresh verification after those corrections: the authorized disposable PostgreSQL module passed `11 passed` in `53.81s`, with uniquely named/labeled containers and anonymous volumes removed; no disposable container remained and the production PostgreSQL container was neither changed nor restarted. Core identity/schema/writer/executor static tests passed `130 passed`; migration checksum/drift tests passed `68 passed`; the four-file branch-local Task-0 suite passed `245 passed`; and the focused cross-repository Strategies suite passed `413 passed`. The read-only canonical fleet gate passed `16 passed` when explicitly pointed at `/home/neelesh/NT-V3`; the feature worktree's intentionally reduced `strategies.d` is not a full-fleet fixture and is not used to weaken that gate. Python byte compilation, focused Ruff, `git diff --check`, and checksum recheck passed at that checkpoint. Migration 58's then-current checksum was `26da1bf4bb1d25eae26a92ded6cd8913`; the later Round-1 remediation below supersedes it.

Independent Review Round 1 disposition (2026-10-16): **NOT CLEAN**. The next implementation phase remains blocked. Three read-only audits found the following remediation set, ordered by authority and destructive risk:

1. Make manager lifecycle disposition atomic with the unique repair command: lock scope, candidate, then command; reject or atomically terminate an active pending/processing command so a disposition cannot leave a reclaimable but permanently unapplicable command. Prove sequential and concurrent create-versus-transition behavior in disposable PostgreSQL.
2. Require the exact `runner_config` declared-mode source before operator retry can journal or submit, and remove the SDK's incomplete-row early adoption by manager/venue/bare PositionId.
3. Make PositionClosed writeback an exact-one complete-identity operation, binding opening ClientOrderId when the event/cache can supply it. Incomplete/quarantined rows and multiple opening identities must remain untouched.
4. Admit both the local row and any peer-owner row to destructive duplicate-owner closure only when the full immutable identity tuple is complete, including exact NT StrategyId, `runner_config` provenance, and opening ClientOrderId.
5. Replace bridge projection conflict recovery with `DO NOTHING` followed by an exact full-tuple re-read and unambiguous adoption, or explicitly defer convergence without claiming `race_recovered`. The chosen behavior must be tested and documented consistently.
6. Scope native mass-status replacement and freshness by explicit client/venue/account/mode route. One account's mass response must not erase another account. Dual/multi-client nodes without an authoritative account/client/mode map must disable this native telemetry lane rather than publish an ambiguous empty/flat view.
7. Native quantity/entry/reconciliation/mark/uPnL updates must bind the cache owner's exact NT StrategyId and immutable opening ClientOrderId with `position_mode_source='runner_config'`; otherwise they are telemetry no-ops.
8. Widen the passive readiness evidence/watermark identity to include client, NT StrategyId, instrument, and opening ClientOrderId so future adapters cannot share capacity or generation history through a reused PositionId.

All eight items require focused RED -> GREEN evidence and a complete gate rerun. No orchestrator, automatic enqueue, live repair, migration application, deployment, commit, push, or merge may begin from this NOT CLEAN review.

Independent Review Round 1 remediation checkpoint (2026-10-16): all eight findings above have focused regression coverage and local corrections, but still require fresh independent approval.

- Lifecycle disposition now shares scope → candidate → command locking with command creation and rejects an active pending/processing repair command. Sequential and concurrent create-versus-disposition tests passed in disposable PostgreSQL.
- Operator retry requires exact `runner_config` provenance before journaling/submission. Incomplete SDK opens no longer perform the manager/venue/bare-PositionId pre-adoption shortcut and instead use the quarantine insert/conflict path.
- PositionClosed uses a complete exact-target CTE with `HAVING count(*) = 1`; it binds opening ClientOrderId when available and otherwise updates only one complete row. Duplicate-owner closure admits only complete local and peer identities with `runner_config` provenance and the same opening order.
- Cache projection conflict recovery now performs an exact nine-field re-read after `ON CONFLICT DO NOTHING`, then synchronizes non-identity quantity telemetry only for the single proven winner and records `cache_race_recovered`.
- Native mass snapshots replace only their explicit client/venue/account/mode scope and record per-scope freshness. An ambiguous/absent runtime mode disables that capture non-destructively. Published native rows retain client, venue, account, mode, instrument, and cache PositionId route fields.
- Native report and mark/uPnL updates require the resolved cache owner's exact NT StrategyId and opening ClientOrderId plus `position_mode_source='runner_config'`. Missing owner identity is a no-op.
- Passive readiness evidence/watermark keys now include client, manager and NT StrategyIds, venue, account, mode, instrument, opening ClientOrderId, and cache PositionId.

Post-remediation verification: the complete authorized disposable PostgreSQL module passed `13 passed` in `63.56s`; combined Core identity/schema/writer/executor and checksum/drift tests passed `200 passed`; the four-file branch-local Task-0 suite passed `245 passed`; and the focused Strategies/readiness/reconciliation suite plus the read-only canonical fleet gate passed `438 passed`. Python byte compilation, focused Ruff, migration checksum recheck, and `git diff --check` passed in both worktrees. Migration 58 is synchronized at `9dc3e94a9ad84043e8b4249c4621d6d1`. No disposable container remained; canonical roots were clean; production PostgreSQL remained healthy and untouched; stopped strategies were not started.

Fresh post-remediation Review Round 1 disposition (2026-10-16): **NOT CLEAN**. Multi-target force-exit projection proved each sibling flat only after filtering `live_trades` to terminal rows. If an adapter-scoped PositionId had one terminal exact-scope row and another open row in a different account/instrument scope, the open collision disappeared before `GROUP BY`, and the terminal row could falsely authorize command completion. The correction groups all rows for the manager/PositionId first and separately counts complete exact-scope terminal rows. A sibling is proven flat only when the total row count and qualifying terminal count are both exactly one; complete proof also requires exact NT StrategyId, venue, account, declared mode, `runner_config` provenance, canonical instrument presence, and immutable opening ClientOrderId presence. A focused RED reproduced the false completion for counts `(2 total, 1 terminal)`; the corrected command-projection file passed `69 passed`. The full selected Strategies/readiness/reconciliation/writer suite plus the canonical fleet gate then passed `500 passed` with one pre-existing event-loop deprecation warning. The branch-local four-file Task-0 suite passed `245 passed`; Python byte compilation, focused Ruff, both worktree diff checks, and the migration checksum check passed. Canonical roots remained clean, no labeled disposable PostgreSQL container remained, and the production PostgreSQL container remained healthy and untouched. Two consecutive fresh clean reviews are still required before any next phase.

The next fresh cross-repository audit remained **NOT CLEAN** despite approving the sibling proof. It found four further boundary defects: SDK close/uPnL/completeness mutations lacked opening-order discrimination and exact-one selection; the six-field duplicate-owner registry was queried with a five-field key on the cache-present path; native mass state was cleared before every child was proven to belong to the envelope route and before capture completed; and the legacy mass-status request fell back to a venue-derived ClientId while overlapping execution-report wildcards delivered instrument reports twice. It also found that the current force-exit target admitted opening-identity-incomplete terminal rows.

Those findings now have focused RED → GREEN remediation. All three SDK mutators select one complete open row through an exact-target CTE, require nonempty opening provenance, bind an optional supplied opening ClientOrderId, and no-op on ambiguity. The SDK close API carries that identifier when available, and S11 cache telemetry supplies the Position-owned opening identifier. A disposable PostgreSQL regression creates two rows differing only by opening ClientOrderId and proves zero mutations without the discriminator followed by exactly one-row close/uPnL/completeness mutation with it. Position-event command completion now requires and binds the event-owned opening ClientOrderId. Cache-present duplicate-owner protection uses the same six-field key as the peer registry and distinguishes equal from different opening identities. Native mass capture validates exact envelope/report types, account, venue, mapping key and instrument before mutation, stages all state, and restores the prior snapshot and freshness clocks on any child failure. Venue-derived client fallback is removed: no explicit client route disables that legacy native lane non-destructively. The redundant nested execution-report subscription was removed because core's wildcard spans dots.

Fresh post-correction evidence: the complete authorized disposable PostgreSQL module passed `14 passed in 68.54s`; selected Core static/schema/writer/executor checks passed `137 passed` with only the documented unrelated literal-tag structural assertion deselected; the selected Strategies/readiness/reconciliation/writer suite plus canonical fleet gate passed `506 passed` with one pre-existing event-loop deprecation warning; and the branch-local Task-0 suite passed `245 passed`. Python byte compilation, focused Ruff, migration checksum check and both worktree diff checks passed. No labeled disposable container remained and production PostgreSQL was only observed healthy. This evidence reopens—rather than satisfies—the two-consecutive-clean-independent-review gate.

Latest Round-1 remediation checkpoint (2026-10-17): the next adversarial pass remained **NOT CLEAN** and identified three final transaction/identity-boundary defects. The database apply function sampled receipt freshness and command-lease time before potentially blocking scope/candidate/command/journal locks; the SDK executor permitted an autocommit connection which could commit a malformed result before client-side validation; and bridge PositionChanged, PositionClosed, mark-price, quote-tick and trade-tick journal telemetry did not uniformly require the immutable opening ClientOrderId. The mark-price exact-row miss could also fall back to a coarse instrument-wide update.

Those defects now have focused RED -> GREEN corrections. The database function resamples both clocks only after all four locks are held and immediately before the first mutation; exact durable replay still returns before the age gate. A real lock-contention regression holds the exact scope lock until both a one-second receipt and lease expire, then proves apply rejects without changing the journal or candidate. The SDK executor rejects any connection whose `autocommit` is not exactly `False` before opening a cursor. Bridge telemetry and PositionClosed writeback require the complete manager/NT-StrategyId/venue/account/mode/source/instrument/cache-PositionId/opening-ClientOrderId tuple and select exactly one complete open row. Missing opening identity is quarantined. Mark-price exact misses never fall through to an instrument update; quote/trade ticks project journal telemetry only from complete cache-owned position identities.

Fresh evidence after these corrections: the complete authorized disposable PostgreSQL module passed `15 passed in 74.55s`, including the new lock-wait expiry case; the focused Core/SDK/schema slice passed `139 passed` with the single documented unrelated force-exit source-text assertion excluded from feature evidence; the affected Strategies suite passed `293 passed, 1 skipped`; and the branch-local compiled four-file Task-0 gate passed `245 passed`. Migration 58 is synchronized at checksum `81ec7baf1de10c6b2102580144b12902`. The labeled disposable containers and anonymous volumes were removed, and production PostgreSQL was only observed healthy. A reviewer also inadvertently selected a separate localhost disposable-DB test during read-only audit; its failed result is explicitly excluded from evidence, the port is closed, and no production service or data was changed. Two consecutive fresh clean review rounds are still required.

The ensuing Round-1 cross-repository review was **NOT CLEAN** because completeness still admitted any nonempty `position_mode_source`, while all authoritative runtime wiring defines only exact `runner_config` provenance as repair-eligible. The correction now requires `runner_config` in the complete open-row index, treats every other value as incomplete/quarantine, requires the same exact value in candidate scope completeness and the sole apply/CAS path, and prevents bridge projection/deduplication from treating inferred provenance as complete. A focused RED reproduced all three weak predicates. The negative disposable-PostgreSQL case proves `cache_inference` cannot create a complete candidate, and the full authorized database module then passed `16 passed in 79.24s`. Static schema/executor checks passed `79 passed`; the bridge provenance regression passed; checksum and diff checks passed. Migration 58 is now synchronized at checksum `bd3ac3ab500f1d7db3f4697f7b32c7c8`. The review sequence restarts from Round 1; prior clean opinions do not count across this correction.

Compact Review Round 1 then found two additional fail-closed hardening opportunities. Readiness admission now requires both standard core-ID format settings and membership in a code-owned audited strategy allowlist; this prevents S1's custom ID implementation from becoming eligible if its configuration flags are accidentally changed. Legacy orphan solicitation remains a bare `GeneratePositionStatusReports` lane, but its cooldown/solicitation marker is now keyed by exact venue/account/mode/instrument route. A response from another account cannot consume the marker or trigger the solicited reconciliation cycle, and incomplete/non-`runner_config` rows do not issue an account-ambiguous request. Focused RED -> GREEN checks passed, followed by all changed Strategies tests at `401 passed` with one existing event-loop deprecation warning and focused Ruff/diff checks clean.

Migration 58 is an unreleased, unapplied feature migration; no supported database contains an earlier migration-58 table shape. Therefore this branch intentionally does not implement an in-place upgrade from superseded local drafts. The rollout/migration rehearsal must first assert both that the migration ledger has no `58_reconciliation_identity_repair.sql` row and that no prerelease reconciliation-identity-repair relations exist; any unexpected object or ledger state is a fail-closed operator blocker, not an `IF NOT EXISTS` upgrade path.

Sequential continuation gate: the database-owned apply boundary and exact-scope compatibility remediation are locally complete, but this is not release readiness. The next step is two consecutive fresh independent clean review/audit rounds over the complete Core and Strategies diffs. The bridge command orchestrator remains blocked until those reviews are clean. Automatic enqueue remains absent/default-off. Restart/outbox recovery, non-superuser deployment wiring, read-only live-stack validation, UI/API evidence, full migration/rollback rehearsal, reviewed rollout/rollback, and explicit operator approval remain open. Do not deploy, apply migration 58 to a live database, start the stopped strategies, run a live repair, enable automatic repair, commit/push this local checkpoint, or merge.

Compact independent review gate (2026-10-17): after the final provenance, audited-strategy, exact orphan-route, and incomplete-route suppression changes, two consecutive fresh compact review rounds returned CLEAN across the Core database/executor boundary, Strategies bridge/runner boundary, and cross-repository contract. Round 1 used three file-scoped reviewers and Round 2 used three fresh low-token reviewers with adversarial prompts. The final changed-file Strategies gate passed `401 passed`; the branch-local Task-0 gate passed `245 passed`; the full disposable PostgreSQL module passed `16 passed`; focused Core static checks passed; Ruff, byte compilation, migration checksum, and both diff checks passed. This clears only the local code-review prerequisite for Phase 4 orchestration work. It does not clear any deployment, migration, restart/outbox, live-stack, UI/API, automatic-enqueue, or operator-release gate.

## Integration evidence

- Rebased against `origin/main` at `82c903c` without modifying `main`, running containers, Compose files, or the original feature worktree.
- Preserved current-main migrations `56_terminal_kill_latch.sql` and `57_restart_drawdown_baselines.sql`; the feature migration is renumbered to `58_reconciliation_identity_repair.sql` with matching rollback and test references.
- Static schema and real throwaway-PostgreSQL verification passed: `82 passed` in `10.87s`.
- Python syntax validation passed for the changed Python files; Cython parsed `messages.pyx` successfully (with pre-existing deprecation warnings from `model.pxd`).
- A branch-local runtime was built from `nautilus_core/` with `make VERBOSE=true build-debug`; smoke imports for `nautilus_trader.core.data` and `nautilus_trader.core.nautilus_pyo3` resolved inside this worktree. Generated ignored build artifacts were preserved.
- The final focused Task 0 suite passed: `221 passed` across execution client, execution engine, readiness-envelope, and Binance Futures integration coverage.
- The isolated core pytest environment lacks the provider for the repository's stale `--new-first --failed-first` addopts. Focused validation therefore used `-o addopts=''`, removing only those ordering options without suppressing assertions or changing test selection.
- Independent audit found and the branch corrected three readiness defects through recorded RED -> GREEN cycles: generation reset after bounded eviction, actionable native proof without verified mode metadata, and a canceled-before-first-step flight poisoning its key. Independent spec-compliance and code-quality re-reviews approved the corrected boundary.

## Historical Task 0 audit disposition (superseded)

- Task 0 core contract is retained; the bridge must not recreate core loading, venue query, reconciliation, or single-flight behavior.
- The Phase 1 implementation contains useful historical RED/GREEN work but is not accepted. The 2026-10-12 adversarial audit found incomplete core proof semantics, unsafe consumer watermark eviction, terminal-event misclassification, pre-correlation consumption, handler exception leakage, lifecycle ordering gaps, duplicate pending admission, incorrect multi-client startup blocking, and missing adapter-capability gating.
- Fresh verification on 2026-10-11 produced `164 passed` for the focused Strategies branch-core suite, `221 passed` for the four mandated core suites, and `86 passed, 1 skipped` against the deployed `1.224.0` wheel. The relevant broad Strategies regression run returned the preserved baseline of `4 failed, 81 passed`; the four failures predate and are outside this identity-readiness change.
- Tasks 9–13 are the finalized operator-approved correction sequence and must execute strictly in order. Phase 1 remains uncommitted and unpushed pending their completion and two clean independent review/audit rounds. Writer, migration, deployment, restart, and automatic-repair work remain blocked.

## Active audit disposition

- Task 0 core readiness, Phase 1 bridge routing, and the unapplied Phase 3 schema/SDK compatibility work are implemented only in the isolated uncommitted worktrees.
- Automatic enqueue and a bridge repair-command orchestrator remain absent. Migration 58 remains unapplied everywhere in the supported environment.
- The two-consecutive-clean compact review gate is satisfied for the pre-orchestrator checkpoint. Any Phase 4 implementation resets the review gate for that new diff.
- Even after those reviews, restart/outbox recovery, migration/rollback rehearsal, read-only live-stack validation, UI/API evidence, reviewed rollout/rollback, and explicit operator approval remain mandatory. No deployment-readiness claim is permitted in this session.
