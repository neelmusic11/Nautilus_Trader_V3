# SESSION_MEMORY

## Handoff status

- Timestamp: `2026-12-09T08:12:44+04:00` (`Asia/Dubai`).
- Active task: approved `V4-PF0.3`, document/authority/source-lock/full-M2B closeout. The exact three-path amendment and the spec-review public-path repair are locally verified; sequential re-review, commit/push and exact-SHA CI remain. `V4-PF0.2` is committed and pushed at `c8bf2eabc1acfb01709700a038a59e880f84caec`; its local checks are green but exact-SHA CI is not green. `V4-PF0.1` is implemented-verified in the committed plan/memory baseline.
- Worktree: `/home/neelesh/.config/superpowers/worktrees/NT-V3/nt-v4-m2b1-validation`.
- Branch/HEAD: `codex/nt-v4-m2b1-validation@c8bf2eabc1acfb01709700a038a59e880f84caec`.
- Upstream: `origin/codex/nt-v4-m2b1-validation@c8bf2eabc1acfb01709700a038a59e880f84caec`; relation `0/0`.
- Remote main: `31176d2b5eba2296f90227227a68d0dce847a92f`; current HEAD is 24 commits ahead. `origin/maintenance/v3@e16afce` and HEAD diverge `11/24`.
- Owned files for the approved batch are exactly the section-20.6 table plus common coordinator closeout files. No broad staging, cleanup, rebase, amend, force-push or PR merge is permitted.

## Current authority and provenance

- Root requirements are the submitted `/home/neelesh/Downloads/NT_V4_Codex_Master_Prompt(1).txt`, SHA-256 `62fe66fc74eaa99ff0c90b5a3e5950f673a671176eb66660f352f0e44908cb81`, recovered byte-identically from the 2026-12-02 session. The older `95d7…` prompt candidate has no located submission evidence.
- The original choice A authorized architecture only. Closed design decisions are S1 V1C/narrow launch topology, the accounting/target methodology and entry-only pause plus explicit pause-and-cancel/non-flattening lifecycle behavior.
- M2A `V4-2A.1`–`V4-2A.6` was later authorized by prompt SHA-256 `21fcbff1d6c5d350543c60d9701c9aa2b5f60cc9474317ece2bac7004a225135`, implemented, merged to `main@31176d2` and exact-SHA CI-green.
- M2A.7 is implemented and CI-green at `maintenance/v3@e16afce` but absent from current main/M2B. The user said “proceed to next task”; the assistant mapped that to `V4-2A.7`, so the contextual-not-literal authorization wording is preserved.
- M2B C1/modular/offline work was approved in bounded steps. Remote `d4a238c` is an unmerged, CI-green offline candidate. Local `c05ba85` contains the later approved storage implementation but has no exact-SHA remote CI. Draft PR #156 is not merge authority.
- The approved Dec-6 amendment separates `development_complete`, `external_qualification_complete` and `release_eligible`. Task 13 P1Y evidence remains mandatory for external qualification/release; the optional six-month pilot cannot substitute without a policy amendment.
- The user's subsequent `approved` message authorizes exactly `V4-PF0.2`, `V4-PF0.3`, `V4-PF0.4`, `V4-PF1.1`, `V4-PF1.2` and `V4-PF1.3`, including their exact paths, isolated checks, scoped commits/push and exact-SHA CI. It does not authorize GitHub-setting mutation, PR merge, M2B.2, PF2+, SC1/CO1, image/release/deployment work, Docker startup, database operations, credentials, exchange access or production mutation.
- The user's later `approved.` message adds exactly `scripts/v4-m2b-validate.py`, `tests/v4/m2b/test_cli.py` and `tests/v4/m2b/test_ci_contract.py` to PF0.3. This is limited to admitting and negatively testing the exact CI-only/runtime-ineligible source record plus replacing three stale CI-workflow assertions; it does not authorize a workflow, verifier, runtime or release change.

## Implemented versus proposed

- Implemented/verified foundation: M2A `2A.1`–`2A.6` for development-only provenance, patch inventory, validation Compose/CI and handoff. This is not a production graph or core-platform completion.
- Implemented and pushed candidate at `c8bf2ea`: the reviewed M2A.7 governance/source-lock subset and historical evidence are selectively integrated with retained M2B semantics. Runtime strategy remains `dabda68`; CI-only requirements use `69db9b` with `runtime_eligible: false`; current settings were exported read-only and compared semantically. Exact-SHA run `48159497245` is not green, so this is not implemented-verified.
- Uncommitted PF0.3 candidate: README links and stable authority headers for both Dec-7 documents, exact mapping-edge traceability, updated current CI-contract assertions and an exact CI-only/runtime-ineligible source boundary shared by common manifest and storage loading. Independent spec review passes. Independent code-quality review found and closed public dispatch, runtime path inventory/containment, repository host/path canonicalization and mapping-edge gaps; current focused CLI/traceability review passes `112/112`. A final external seal on the repinned current bytes is the commit gate; commit/push and exact-SHA CI remain.
- Implemented candidate only: M2B.1 offline catalog/acquisition/simulation/validation work. `ntv4.validation` uses native `BacktestEngine`/`ParquetDataCatalog` but has no production import/wiring.
- Proposed/unapproved: all platform runtime PF2–PF11, external qualification SC1.0, individual compatibility/ports SC1.1–SC1.3, conditional optimization SC1.4, demo/paper SC1.5, release-fleet/cutover CO1, release/deployment and live action.
- No deployed V4 runtime, V4 NUI, V4 production Compose graph or V4 release exists in the inspected evidence.

## Reconciled architecture decisions

- Reuse NautilusTrader `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb` as the only execution/order/position/portfolio/native-risk authority. Build no parallel engine, book, position service, risk engine or speculative data service.
- Use one immutable deployment/LiveNode/exclusive account/credential set/accounting epoch per strategy. The manager/API/NUI issue durable commands and project facts; they never submit orders or calculate authoritative accounting.
- Financial authority is complete signed venue evidence plus an append-only exact-Decimal journal. Nautilus cache is operational state; strategy events supply intent/attribution; API/UI/export share one versioned calculator/projection.
- Finish generic engine/adapters, data, orders/positions, risk, accounting/PnL/journal, reconciliation/recovery/restore, schema/DB, API/CLI/NUI, supervisor/onboarding, release Compose/install, monitoring/security and operational controls before individual strategy ports.
- Generic onboarding is core (`PF8.1`) and must prove manifest/config/dependency/data/risk/native registration plus disabled synthetic deployment. `SC1.3` only validates/extensions against real strategies or a separately approved extra venue.
- Core completion can precede ports, but the original approved full fleet remains the default production release scope. A reduced fleet requires a scope amendment; every included strategy must pass its exact gate. Unported strategies remain V3-only with no shared authority.
- Simulation/isolated fixtures are insufficient for venue qualification. `SC1.5` separately owns a future Binance Demo/Paper run on the exact RC and requires its own explicit non-production authorization before `G-RELEASE`; it may not access live mode.

## Audit findings retained in the plan

- The accessible local Docker context at `2026-12-08T06:27:46+04:00` had zero containers, images, Compose projects or inspected listeners; manager curl failed. No deployed revision, service health, command consumption, auth behavior or browser flow is verified. An unconfigured remote host is neither proved nor disproved.
- Current V3 controls are incomplete: Start is queued to a poller that exists only after runner registration; Stop is cooperative and not a durable stopped state under restart policy; `reconcile_now` is acknowledgement-only; pause/resume persistence warnings can become success; recovery operation records are process memory.
- Consequential security is incomplete: all password logins become `admin`; recovery is a subject allowlist; JS receives tokens; direct container stop accepts a mutable proxy-visible name outside the exact-ID recovery guard.
- Restore/upgrade/shutdown are unsafe as V4 operations: restore omits accounting writers and venue-delta tie-out; shutdown does not quiesce/reconcile; upgrade loses source provenance and has an ineffective rollback path; readiness waits only for manager.
- Deployment/release defects include `strategy-net` versus `nt-v3-strategy-net`, four local builds retained in the production render, mutable tags, structurally wrong dev build context, incomplete healthchecks/monitor coverage and no V4 release graph.
- Current NUI is the V3 static application. It overstates lifecycle/reconcile semantics, contains an unwired reconciliation View action and converts some exact Decimals to JavaScript Number. Browser verification could not run because no endpoint existed; no screenshots were created.
- Positive reusable evidence remains: PostgreSQL commands are durably enqueued/claimed with CAS; force-exit has a real bridge/subscriber/projection path; native TradingNode/risk/order/position machinery and the exact accounting journal are substantive and should be adapted rather than replaced.

## Current checks and known failures

- `V4-PF0.1`: embedded `VC-PLAN-NOW` and the three-file `git diff --check` pass; an independent final documentation review returned READY.
- `V4-PF0.2`: the final scoped suite passed `247 passed in 100.37s`; the coordinator replay passed `247 passed in 101.58s`; the independent build-provenance extension made the final scoped total `254/254`. Ruff, `git diff --check`, conflict-marker, YAML/workflow-shape and overlay-hash checks pass. The exact eight historical/current accounting-classifier failures were repaired without changing the immutable historical marker semantics.
- A clean detached CI-equivalent platform/validation/comparison simulation, with the clean frozen strategy and pristine Nautilus sources, returned `DEVELOPMENT_CHECK_OK`, `release_eligible=false`, and `images=not_built`. Its non-self-referential canonical digest belongs in the external verification receipt rather than a fleet-locked memory file. The shared worktree still reports `runtime_dirt` solely from inventoried ignored bytecode under runtime paths; no user/concurrent artifact was deleted.
- Current GitHub evidence was collected through read-only API calls only. Tests now compare repository identities, active exact rulesets, release environment reviewers/self-review/tag scope, immutable-release policy, selected SHA-pinned actions, default workflow permissions and reviewer access. No settings mutation occurred.
- The V3 release workflow is now globally serialized and release assets explicitly set `overwrite_files: false`. Its pre-existing non-atomic wheel/image publication graph remains a recorded, out-of-`PF0.2` release-engineering risk; it is not release-ready evidence.
- Focused storage/streaming suite at `c05ba85`: `134 passed`.
- Exact-SHA run `48159497245` targets pushed `c8bf2eabc1acfb01709700a038a59e880f84caec` and completed `failure`. Classification, lint and Accounting release contract succeeded; Migration failed the two known README references; `m2b-fixture-contract` failed the compatibility/stale-contract slice now owned by PF0.3. This run is not a green acceptance receipt.
- PF0.3's first repaired snapshot passed focused `257`, complete M2B `1057` and clean detached verification, but independent spec review correctly found that `_validate_ci_only_dependency` was called only from the storage-profile helper: `load_bound_manifest` and a real injected `qualify` service accepted `runtime_eligible=true`.
- Public/common-path tests first reproduced two dispatch failures; the shared source validator now runs immediately during common fleet loading and is reused by storage loading. Subsequent adversarial review additionally proved and fixed empty/duplicate/unsorted runtime inventories, containment in both directions, ambiguous repository host/path spellings and membership-only traceability. Current validator/CLI/traceability hashes are `cd85cbef…`/`06dc3ed…`/`80e1ef4e…`; final focused review passes `112/112`, and Ruff/format/diff/conflict checks pass. The latest complete pre-hardening seals passed M2B `1058/1058` and source-lock/traceability/planning-authority/README `166/166`. Final exact counts and the clean-detached canonical digest are retained in the post-freeze external sealing receipt, not these self-referential fleet-overlay inputs.
- The intentionally unchanged source-lock verifier is weaker than the runtime loader for some malformed inventories/remotes. This is a recorded non-blocking PF0.2 parity/availability residual: it can produce verifier/runtime refusal mismatch, but the strict common loader runs before every stage dispatch and prevents execution. No PF0.3 verifier scope expansion occurred.
- The required paths `scripts/v4-m2b-validate.py`, `tests/v4/m2b/test_cli.py` and `tests/v4/m2b/test_ci_contract.py` remain the only approved compatibility-repair additions. No workflow, verifier, application runtime or broader source change was made.
- Static V3 and V4 validation Compose rendering and seven script syntax checks passed during the audit. This proves configuration/syntax only, not builds or running behavior.
- The plan’s current structural registry owns exact sets for 23 canonical requirements, FND-001–024, all 41 legacy tasks, all PF/SC/CO definitions, seven gates, six first-batch IDs and table shape. The durable `tests/v4/test_plan_traceability.py` is implemented in the uncommitted PF0.3 candidate and passed its focused checks.

## Platform-first gates

1. `G-SOURCE`: PF0 accepted at one exact SHA with governance/source lock/docs/tests and exact-SHA CI.
2. `G-CONTRACT`: PF1 schema/adoption, execution ownership, lifecycle/remove, restore, RBAC/actuator and monitoring contracts approved before effects.
3. `G-CORE`: PF0–PF11 pass on one signed immutable clean-host platform with a platform-owned synthetic strategy, including NUI/browser, restore, alerts, adversarial/load/freshness/RPO/RTO and rollback proof.
4. `G-EXTERNAL`: separately authorized Task 13 P1Y approved-source evidence passes.
5. `G-STRATEGY`: each exact strategy/version/config/account binding passes compatibility, lifecycle, risk, accounting, recovery and ownership checks.
6. `G-RELEASE`: exact fleet additionally passes separately authorized demo/paper evidence, provenance/security, clean-host install/upgrade/rollback, restore/tie-out, fleet-specific headroom and alert delivery.
7. `G-CUTOVER`: current runtime attestation, shadow/rehearsal, exclusive ownership, complete financial reconciliation, qualified V3 fallback and tested delta-preserving rollback all pass. Live `V4-CO1.4` still requires separate production authorization.

## Exact next approval batch

Dependency order:

1. `V4-PF0.2` — selectively integrate/review the exact M2A.7 governance/source-lock subset and re-attest settings read-only; no settings mutation.
2. `V4-PF0.3` — close README/storage-authority/source-lock/full-M2B/exact-CI evidence gaps; no Task 13 or pilot.
3. `V4-PF0.4` — add a test-only platform synthetic native order actor independent of S11.
4. `V4-PF1.1` — design schema/object/adoption/rollback contracts and static fixtures; no DDL.
5. `V4-PF1.2` — design execution lease/fencing/cutover/fallback contracts and fixtures; no credentials/runtime.
6. `V4-PF1.3` — design lifecycle/remove, restore, durable recovery, RBAC/actuator and health/alert contracts/negative fixtures; no endpoint/control enablement.

The exhaustive editable-path list is section 20.6 of the canonical plan. New paths or actions require an approval amendment. Explicit exclusions include GitHub-setting mutation, merge, image build/pull/push, Compose `up`, DB migration/restore, secrets/credentials, exchange/demo/paper/live access, production mutation, mutating NUI controls, Task 13/pilot, M2B.2, PF2+, SC1 and CO1.

## Exact continuation

1. Retain a green external seal for the final repinned docs/code/lock bytes.
2. Create one scoped PF0.3 commit, push it and require every mandatory job to succeed against that exact `headSha` before starting PF0.4.
3. Keep PF0.3 at implemented-candidate until the exact-SHA CI receipt is terminal green.
4. Stop before PF0.4/PF1 until PF0.3 is accepted, and stop before `PF2+`, external qualification, strategy migration, release, deployment or runtime work.

## Actions not performed

- PF0.2 was staged narrowly, committed as `c8bf2ea` and pushed to `origin/codex/nt-v4-m2b1-validation`; read-only exact-SHA CI was started. PF0.3 changes exist only in its approved working-tree paths. No out-of-scope PF0.3 edit, application/schema/runtime behavior change, GitHub-setting mutation, package/image build, Docker startup/teardown, database operation, secret read, exchange call, browser flow, deployment, production action, merge/tag/release or cleanup of user artifacts was performed.
