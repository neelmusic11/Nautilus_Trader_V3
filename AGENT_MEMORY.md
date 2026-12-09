# AGENT_MEMORY

## Current authority

- The user's first `approved` message authorizes exactly `V4-PF0.2`, `V4-PF0.3`, `V4-PF0.4`, `V4-PF1.1`, `V4-PF1.2` and `V4-PF1.3`, their section-20.6 owned paths, isolated verification, scoped commits/push and exact-SHA CI. A subsequent `approved.` message authorizes adding exactly `scripts/v4-m2b-validate.py`, `tests/v4/m2b/test_cli.py` and `tests/v4/m2b/test_ci_contract.py` to PF0.3, solely for the fail-closed CI-only source compatibility repair and its tests. `V4-PF0.2` was committed and pushed at `c8bf2eabc1acfb01709700a038a59e880f84caec`; its local scoped checks are green, but exact-SHA run `48159497245` is not green. `V4-PF0.3` is an uncommitted, locally verified implementation candidate awaiting sequential re-review, commit/push and exact-SHA CI.
- The approval does not authorize GitHub-setting mutation, PR merge, image work, Compose startup, database migration/restore, secrets/credentials, exchange/demo/paper/live access, production mutation, M2B.2, `PF2+`, `SC1.*`, `CO1.*`, release, deployment or cutover. A needed path/action outside section 20.6 stops for amendment.
- `V4-PF0.1` is implemented-verified and committed in the `c8bf2ea` baseline; the present blocker/status reconciliation is an uncommitted coordinator update. The coordinator owns the common plan/memory/operations/changelog closeout files; task agents own only their exact section-20.6 paths. Do not broadly stage, clean, reset, rebase, amend or force-push.

## Current source state

- Worktree: `/home/neelesh/.config/superpowers/worktrees/NT-V3/nt-v4-m2b1-validation`.
- Branch/HEAD: `codex/nt-v4-m2b1-validation@c8bf2eabc1acfb01709700a038a59e880f84caec`.
- Upstream: `origin/codex/nt-v4-m2b1-validation@c8bf2eabc1acfb01709700a038a59e880f84caec`; local relation `0/0`.
- Current remote main: `31176d2b5eba2296f90227227a68d0dce847a92f`; current candidate is 24 commits ahead. `origin/maintenance/v3@e16afce` and current HEAD diverge `11/24`.
- M2A `V4-2A.1`–`2A.6` is implemented/merged/exact-SHA CI-green. M2A.7 is implemented/CI-green on `maintenance/v3` but absent from current main/M2B; its authorization was contextual rather than a literal task-ID instruction.
- M2B.1 remote `d4a238c` is a CI-green, unmerged offline candidate. `c05ba85` added the approved storage amendment; `c8bf2ea` selectively integrates the approved PF0.2 governance/source-lock work. Neither current exact-SHA CI nor any evidence supports release/deployment. M2B.2 and all later runtime/release/deployment work remain unapproved.

## Stable architecture and scope

- Reuse NautilusTrader `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb` as the sole execution engine, order/position/portfolio authority and native risk pipeline. Do not invent replacement engines, order books, position services or market-data services.
- Target ownership remains one exact strategy deployment/LiveNode/exclusive account/credential set/accounting epoch. Signed venue evidence plus the append-only journal are financial authority; UI/API are projections only.
- Platform completion precedes individual strategy ports. Generic onboarding/lifecycle infrastructure is core work; individual porting, strategy-specific behavior changes, alpha/performance optimization and unmeasured Rust work are deferred.
- The original approved full fleet remains the default production release scope. A reduced fleet requires an explicit scope amendment. Every included strategy must pass its exact compatibility gate, and V3/V4 may never share execution authority for one account.
- S1 V1C and the narrow Binance Spot/USDT-M topology are closed design decisions. Entry-only pause, explicit pause-and-cancel, non-flattening stop/restart and separate REDUCING/flatten actions are also closed. Remove/undeploy semantics still require approval.

## Verified boundaries and open evidence

- `ntv4.validation` is an offline Backtest/validation facility, not a production runtime. S11 offline evidence does not prove LiveNode or fleet compatibility.
- The accessible local Docker context had zero containers, zero images, no Compose projects and no relevant listeners on 2026-12-08. No current deployed revision, service health, browser flow, auth behavior or command consumption is verified; an unconfigured remote host is neither proved nor disproved.
- Focused storage/streaming tests passed `134 passed`. The PF0.3 working candidate links the two 2026-12-07 storage authorities, replaces stale approval headers without expanding authority, and adds exact plan traceability; its focused owned-path checks pass. These changes are uncommitted and do not waive full-M2B or exact-SHA CI gates.
- The `V4-PF0.2` local candidate preserves runtime strategy `dabda68`, separates a non-runtime CI dependency at `69db9b`, selectively integrates M2A.7 governance, and adds semantic checks for the read-only current settings exports. The scoped suite passed `247 passed`; Ruff, `git diff --check`, the structural plan gate and overlay hash audit passed. A clean detached four-root verifier simulation returned `DEVELOPMENT_CHECK_OK`, `release_eligible=false`, and `images=not_built`; its non-self-referential canonical digest belongs in the external verification receipt rather than a fleet-locked memory file.
- The shared worktree verifier still exits `3` because pre-existing ignored bytecode exists under runtime paths. This was not deleted; clean detached verification proves the checked candidate without laundering shared artifacts. Exact-SHA run `48159497245` targets `c8bf2ea` and completed `failure`: classification, lint and Accounting release contract passed; Migration failed the two known README references; `m2b-fixture-contract` failed the compatibility/stale-contract slice now owned by PF0.3. The run is not acceptance evidence, so `V4-PF0.2` remains implemented-candidate.
- PF0.3's approved compatibility repair updated only the three stale CI-contract assertions and validates the exact `sources.ci_dependencies.strategy_test_requirements` record as CI-only, runtime-ineligible and distinct from runtime strategy sources. Independent review found and closed common-loader dispatch, symmetric path-containment, runtime-inventory, repository-remote and mapping-edge gaps. Current validator/CLI/traceability hashes are `cd85cbef…`/`06dc3ed…`/`80e1ef4e…`; the final focused review suite passes `112/112`, Ruff/format/diff/conflict checks pass and code quality is approved. The last complete M2B/source-lock seals passed `1058/1058` and `166/166` before final quality hardening; the Git-write gate requires a fresh external sealing receipt on final docs/code/lock bytes. Exact canonical digests stay outside these fleet-overlay inputs. The unchanged source-lock verifier remains a non-blocking PF0.2 parity/availability residual: it can accept a fleet the stricter runtime loader refuses, but cannot reach stage dispatch. No workflow, verifier, runtime or broader path is authorized.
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
- Commit gate: retain a green external seal for the final fleet/docs/code bytes; then create and push the exact PF0.3 commit and require green exact-SHA CI. Do not start PF0.4 or later work before PF0.3 acceptance.
