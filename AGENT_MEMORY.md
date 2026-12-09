# AGENT_MEMORY

## Current authority

- The user's first `approved` message authorizes exactly `V4-PF0.2`, `V4-PF0.3`, `V4-PF0.4`, `V4-PF1.1`, `V4-PF1.2` and `V4-PF1.3`, their section-20.6 owned paths, isolated verification, scoped commits/push and exact-SHA CI. A subsequent `approved.` message adds exactly `scripts/v4-m2b-validate.py`, `tests/v4/m2b/test_cli.py` and `tests/v4/m2b/test_ci_contract.py` to PF0.3; the latest `approved` adds only `config/v4/fleet.lock.yaml` to PF0.4 so its three fixture files can be hash-bound. PF0.2 and PF0.3 are implemented-verified at pushed `8b70e0f993e2297d245a40ec8a041cd3d0577a2d` with green exact-SHA run `48229861275`; PF0.4 is implemented-verified at pushed `c76b8ee9931450574050b82043e22896a9a0a8de` with green exact-SHA run `48288606377`.
- The approval does not authorize GitHub-setting mutation, PR merge, image work, Compose startup, database migration/restore, secrets/credentials, exchange/demo/paper/live access, production mutation, M2B.2, `PF2+`, `SC1.*`, `CO1.*`, release, deployment or cutover. A needed path/action outside section 20.6 stops for amendment.
- `V4-PF0.1` remains implemented-verified; the current coordinator receipt closeout records the accepted `c76b8ee` implementation without changing application/runtime behavior. The coordinator owns the common plan/memory/operations/changelog closeout files; task agents own only their exact section-20.6 paths. Do not broadly stage, clean, reset, rebase, amend or force-push.

## Current source state

- Worktree: `/home/neelesh/.config/superpowers/worktrees/NT-V3/nt-v4-m2b1-validation`.
- Accepted implementation baseline: `codex/nt-v4-m2b1-validation@c76b8ee9931450574050b82043e22896a9a0a8de`; its feature-upstream relation was `0/0` at acceptance. Use Git itself for any newer receipt-only coordinator HEAD.
- Current remote main at acceptance: `31176d2b5eba2296f90227227a68d0dce847a92f`; `c76b8ee` is 26 commits ahead. `origin/maintenance/v3@e16afce` and `c76b8ee` diverge `11/26`.
- M2A `V4-2A.1`–`2A.6` is implemented/merged/exact-SHA CI-green. M2A.7 is implemented/CI-green on `maintenance/v3` but absent from current main/M2B; its authorization was contextual rather than a literal task-ID instruction.
- M2B.1 remote `d4a238c` is a CI-green, unmerged offline candidate. `c05ba85` added the approved storage amendment; `c8bf2ea` selectively integrated PF0.2; `8b70e0f` closed PF0.3; `c76b8ee` added and verified PF0.4. This verifies only the bounded PF0.2–PF0.4 source foundation, not M2B development completion, release or deployment. M2B.2 and all later runtime/release/deployment work remain unapproved.

## Stable architecture and scope

- Reuse NautilusTrader `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb` as the sole execution engine, order/position/portfolio authority and native risk pipeline. Do not invent replacement engines, order books, position services or market-data services.
- Target ownership remains one exact strategy deployment/LiveNode/exclusive account/credential set/accounting epoch. Signed venue evidence plus the append-only journal are financial authority; UI/API are projections only.
- Platform completion precedes individual strategy ports. Generic onboarding/lifecycle infrastructure is core work; individual porting, strategy-specific behavior changes, alpha/performance optimization and unmeasured Rust work are deferred.
- The original approved full fleet remains the default production release scope. A reduced fleet requires an explicit scope amendment. Every included strategy must pass its exact compatibility gate, and V3/V4 may never share execution authority for one account.
- S1 V1C and the narrow Binance Spot/USDT-M topology are closed design decisions. Entry-only pause, explicit pause-and-cancel, non-flattening stop/restart and separate REDUCING/flatten actions are also closed. Remove/undeploy semantics still require approval.

## Verified boundaries and open evidence

- `ntv4.validation` is an offline Backtest/validation facility, not a production runtime. S11 offline evidence does not prove LiveNode or fleet compatibility.
- The accessible local Docker context had zero containers, zero images, no Compose projects and no relevant listeners on 2026-12-08. No current deployed revision, service health, browser flow, auth behavior or command consumption is verified; an unconfigured remote host is neither proved nor disproved.
- Focused storage/streaming tests passed `134 passed`. PF0.3 links the two 2026-12-07 storage authorities, replaces stale approval headers without expanding authority, adds exact plan traceability and enforces the CI-only source boundary before dispatch. It is committed and exact-SHA CI-green at `8b70e0f`.
- The `V4-PF0.2` local candidate preserves runtime strategy `dabda68`, separates a non-runtime CI dependency at `69db9b`, selectively integrates M2A.7 governance, and adds semantic checks for the read-only current settings exports. The scoped suite passed `247 passed`; Ruff, `git diff --check`, the structural plan gate and overlay hash audit passed. A clean detached four-root verifier simulation returned `DEVELOPMENT_CHECK_OK`, `release_eligible=false`, and `images=not_built`; its non-self-referential canonical digest belongs in the external verification receipt rather than a fleet-locked memory file.
- The shared worktree verifier can still report `runtime_dirt` from pre-existing ignored bytecode under runtime paths. This was not deleted; clean detached verification proves accepted candidates without laundering shared artifacts. Failed precursor run `48159497245` is historical only. Exact-SHA run `48229861275` targets `8b70e0f` and all five jobs succeeded, so PF0.2 and PF0.3 are implemented-verified.
- PF0.3's approved compatibility repair updated only the three stale CI-contract assertions and validates the exact `sources.ci_dependencies.strategy_test_requirements` record as CI-only, runtime-ineligible and distinct from runtime strategy sources. Independent review closed common-loader dispatch, symmetric path-containment, runtime-inventory, repository-remote and mapping-edge gaps. The final local seals passed complete M2B `1083/1083` and authority/source-lock `169/169`, followed by green exact-SHA CI. The unchanged source-lock verifier remains a non-blocking PF0.2 parity/availability residual: it can accept a fleet the stricter runtime loader refuses, but cannot reach stage dispatch.
- PF0.4 adds no production/runtime code. Six focused tests exercise a real `BacktestEngine`: submit-before-settlement, MARKET/BUY/IOC full and partial fills with exact fees/native balance settlement, missing-market rejection, non-bypassed cash-risk denial, fresh engines and disposal. Static plus clean-subprocess checks reject adapter, S11 and strategy-repository dependencies; `tests/v4/platform/__init__.py` remains absent. Two adversarial reviewers approved test hash `3514260f…`; the repinned complete M2B + source-lock + fixture suite passes `1245/1245`, five-root clean-detached verification returns `DEVELOPMENT_CHECK_OK`, `release_eligible=false`, and `images=not_built`, and exact-SHA run `48288606377` is green at `c76b8ee` across all five required jobs. PF0.4 is implemented-verified, but proves offline native backtest behavior only.
- The existing V3 release workflow still permits partial publication if a later image/attestation leg fails. Global release serialization and `overwrite_files: false` are fixed in `PF0.2`; the build-once/draft/qualify/promote redesign remains the separately approved future release-engineering work in plan section 12.6. Do not claim release readiness.
- Current NUI/deployment code is V3/static evidence only. Start cannot start an offline runner, stop is not a durable stopped state, `reconcile_now` is acknowledgement-only, pause persistence warnings can report success, recovery operation state is process-local, and direct container stop/auth boundaries are unsafe.
- Release eligibility remains blocked on source/governance integration, exact schema/adoption contracts, complete platform implementation, Task 13 P1Y external qualification, strategy compatibility, separately approved demo/paper evidence, immutable release qualification, backup/restore and financial tie-out, exclusive authority, qualified V3 fallback and tested delta-preserving rollback.

## Gates and next work

- `G-SOURCE`: accept PF0 on one exact SHA with locks/governance/docs/tests and exact-SHA CI.
- `G-CONTRACT`: approve schema, ownership, lifecycle/remove, restore, RBAC and monitoring contracts before effects.
- `G-CORE`: PF0–PF11 pass end to end on one signed immutable isolated platform using the platform-owned synthetic strategy.
- `G-EXTERNAL`: separately authorized M2B Task 13 P1Y evidence passes. The six-month pilot is optional and non-substituting unless policy is amended.
- `G-STRATEGY`: every exact strategy/version/config/account binding passes parity, lifecycle, data, risk, accounting, recovery and ownership checks.
- `G-RELEASE`: exact fleet also passes separately authorized demo/paper qualification, clean-host release, restore/tie-out, fleet load/rate/freshness/RPO/RTO and alert evidence.
- `G-CUTOVER`: current runtime attestation, qualified V3 fallback, exclusive authority-transfer rehearsal and tested delta-preserving rollback pass; live `V4-CO1.4` still needs separate authorization.

## Safety and coordination

- Snapshot HEAD/upstream/divergence, all worktrees and tracked/untracked/ignored state before every task. Treat concurrent/dirty work as owned by others; never clean, reset, rebase, amend, force-push or broadly stage.
- Use exact owned paths, focused discovery, minimal implementation, tests, independent adversarial review, isolated verification, documentation and handover. Stop if a needed path/action is outside approval.
- Accept CI only when `headSha` equals the pushed full SHA and every required job succeeds. V3 remains the operational fallback until final cutover and observation are explicitly accepted.
- PF0 is accepted through PF0.4 at exact implementation SHA `c76b8ee`; `G-SOURCE` is satisfied for the bounded offline source foundation. The next approved task is `V4-PF1.1`, limited to schema/object/adoption/rollback design and static fixtures with no DDL, database access or runtime effect.
