# SESSION_MEMORY

## Current state

- Timestamp: `2026-12-02T17:45:57+04:00` (`Asia/Dubai`).
- Current task: `V4-2A.1` through `V4-2A.6` implemented and reviewed. The code-bearing commits are pushed and exact-SHA CI is successful; the final evidence-only handoff commit, its push, and its exact-SHA CI remain.
- Gate: `hard-gate`; project `migration`; risk `critical`; repository state `inspect-first`.
- Branch owner / sole Git writer: coordinating agent `/root`.
- Worktree: `/home/neelesh/Workspace/nt-v4-development/nt-v4-foundation`.
- Branch: `codex/nt-v4-foundation`; upstream is `origin/codex/nt-v4-foundation` after the verified first push.
- Current code-bearing HEAD: `d598b9dc85a522d2bdfc997e0dd0ec63d97f1d04`; platform base: `b73eb8a54ec4bf3be64b240f77292366b5d72886`.
- Platform base tree: `e3fba877c83ca3158aafb6c7f1339ca89b372816`.
- Strategy source/tree: `dabda68f268b997dcb3030ca798c12eb4735370b` / `9ca210fad5f876f314a84600bb3aed5dab64a85e`.
- Nautilus upstream: `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb`.
- Last synchronized platform main: `b73eb8a54ec4bf3be64b240f77292366b5d72886`; pre-commit and both pre-push fetch/ancestry checks reconfirmed it unchanged.
- Remote target branch: absent at startup and immediately before the first push; first created at `4ecebdeea2afacfe5fb8401a1641f4fba65ab6dd`, then normally fast-forwarded to `d598b9dc85a522d2bdfc997e0dd0ec63d97f1d04`. Each post-push `ls-remote` exactly matched local `HEAD`.

## Authority reconciliation

- Authorization: `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/NEXT_SESSION_M2A_DEVELOPMENT_PROMPT.md`, SHA-256 `21fcbff1d6c5d350543c60d9701c9aa2b5f60cc9474317ece2bac7004a225135`; read completely before action.
- Architecture/migration design is approved and this prompt authorizes exactly `V4-2A.1` through `V4-2A.6`.
- `V4-2A.7`, every `V4-2B`/`V4-2C` task, and every later phase remain unauthorized.
- PR, merge, tag, release, image/package publication, repository-setting changes, deployment, production/exchange/credential actions, V4 DDL, and strategy-repository edits are not authorized and have not been performed.
- Planning evidence remained immutable.

## Canonical planning and startup evidence

- Plan: `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/NT_V4_V3_MODERNISATION_PLAN.md`; SHA-256 `af71207ae647c598447723f9329092dd16350ba19d934cd4949dd92c08098c35`.
- Operations guide: `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md`; SHA-256 `f2373c7c7d504b8578332ffeaf02781b7b220816ac87473c8a741bdbc60ccf59`.
- Platform remote/default: `https://github.com/neelmusic11/Nautilus_Trader_V3.git`, private, `main@b73eb8a54ec4bf3be64b240f77292366b5d72886` at startup.
- Strategy remote/default: `https://github.com/neelmusic11/Nautilus_Strategies.git`, private, `main@dabda68f268b997dcb3030ca798c12eb4735370b` at startup.
- Both `main` branches reported `protected: false`; protection/ruleset APIs returned plan-limit HTTP 403. Platform Actions were enabled with `allowed_actions: all`, default workflow permission `write`, and no required SHA pinning. Strategy Actions were enabled with default `read`, no workflow, and no required SHA pinning.
- Protected `/home/neelesh/NT-V3` remained on `codex/windows-release-wheels@a644a941ce54fad426e00a8b276bd77d132f8811`, tree `54b30eb7d802070db011f3355977a8880b5865df`, with its recorded 40 tracked deletions, 10 untracked entries, and tracked diff ID `b589fcba9ad206f806495bc3f674befb20ff635e` unchanged.
- Protected strategy checkout remained clean on `codex/nui-single-journal-pnl-capital@e625afeaa520a45c15fdb5c3c49e05eebd10537f`.

## Disk, tools, and resources

- Shared filesystem: `/dev/nvme0n1p6`; available before worktree `31074070528` bytes, after worktree `30893592576`, before disposable validation `30327226368`, after teardown `30108606464`, at the first ledger refresh `30595346432`, at the pre-commit refresh `30357286912`, and after the successful code-bearing CI run `30536667136`.
- Required creation gate `25000000000`, disk-heavy stop `<20000000000`, and nonessential-write stop `<15000000000` all remained satisfied.
- Startup Docker baseline: 56 images / 21.52 GB (16.77 GB reported reclaimable but protected), 18/18 active containers, four local volumes / 153.1 MB, zero build cache.
- Host tools: Git `2.43.0`, Python `3.12.3`, Docker `29.9.1`, Compose `5.6.0`, uv `0.10.10`, Node `25.6.1`, npm `11.9.0`, Rust/Cargo `1.94.0`; repository Rust pin `1.93.1`.
- No Rust/native build, dependency installation, wheel compilation, image build/pull/tag/removal, or broad cleanup was performed.
- M2A created one disposable PostgreSQL container `d22b673cd9478f58e37e721e4b79f055c04e4a3352e61ab7c5835a7a0bd29c02`, internal network `ntv4-m2a-validation_validation-internal`, volume `ntv4-m2a-validation_schema-data`, and an automatically removed one-shot upgrade container. Exact-project teardown removed them; subsequent Compose/network/volume checks proved them absent.
- One ignored task-generated `nui/manager/__pycache__/build_info.cpython-312.pyc` was individually verified, removed, and its now-empty directory removed after the strengthened runtime-dirt gate detected it.
- Exact task-created pytest bytecode and Ruff cache files were listed and individually removed before the push gate; the final code-bearing local gate found no `.pytest_cache`, `.ruff_cache`, or `__pycache__` directory within the checked depth.

## Agent and review results

- `baseline_revalidator` (read-only): no remote/source drift; target absent; protected dirty checkout must not be used as the base.
- `reuse_and_space_auditor` (read-only): identified reusable CI/provenance/Compose/migration patterns, disk gates, the broad-lane hazard, and the coarse 62-record pristine/fork delta.
- `compose_and_ci_worker`: TDD delivered validation Compose, provenance correction, and exact foundation-branch/same-repository CI routing. RED evidence included 5 initial failures, then 6 route/model failures; final owned suite is 16 passing.
- `source_lock_and_patch_register_worker`: TDD delivered the lock/verifier and exact patch inventory, then closed the final checked-artifact CI finding. Final source/patch suite is 79 passing; real development check and 133-file patch audit pass; release check fails closed with expected exit 6.
- Preliminary task `m2a_adversarial_review` found and drove closure of P1/P2 defects: unbound 57-file PostgreSQL init input, open and path-only platform overlays, ignored runtime artifacts, missing hypothetical eligible-manifest support, absent migration-compatibility claim, misclassified patch/upstream identity mismatches, and over-broad CI suppression.
- Orchestration deviation: the preliminary task name omitted the mandated `-er` suffix, and the source worker briefly reactivated its nested reviewer while the preliminary reviewer was live, exceeding the two-subagent cap. The nested reviewer was interrupted immediately, its result is not final evidence, and no third agent was allowed to mutate Git/Docker/memory.
- Fresh non-overlapping task `m2a_adversarial_reviewer` independently found one P2 checked-artifact CI gap. The accepted TDD remediation makes CI parse and validate the real canonical fleet lock and bind every repository-local material plus the exact register header, rows, counts, and delta without private checkouts. Its narrow re-review reported `No findings` and `READY`, independently reproducing 95 M2A tests, 115 combined tests, the real development/release-denial checks, the 133-file audit, static Compose rendering, Ruff, and `git diff --check`.
- Exact-SHA CI run `46893511425` exposed one environment-dependent test defect: the forbidden-capability scan matched `runner` in GitHub's generated `/home/runner/...` bind source. The coordinator reproduced it RED, changed only the Compose safety test plus its lock hash, and obtained 17 focused / 116 combined passes. The same reviewer independently returned `No findings` and `READY`, confirming bind sources alone are scrubbed while service/profile/image/command/environment/target and structural safety checks remain enforced.
- No worker or reviewer agent committed, pushed, fetched Git state, accessed secrets, contacted an exchange, or operated production services/data. Only the coordinating agent performed the authorized pre-commit `origin/main` fetch recorded above.

## Exact implementation inventory

- `.github/workflows/ci.yml`
- `AGENT_MEMORY.md`
- `CHANGELOG.md`
- `README.md`
- `SESSION_MEMORY.md`
- `config/v4/fleet.lock.yaml`
- `deploy/v4/compose.dev.yml`
- `deploy/v4/env/validation.env` (ignored by the inherited `env/` rule; must be force-staged by exact path)
- `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md`
- `docs/NT_V4_V3_MODERNISATION_PLAN.md`
- `nautilus_core/PATCH_REGISTER.md`
- `scripts/audit-nautilus-patches.py`
- `scripts/verify-v4-source-lock.py`
- `tests/test_build_provenance.py`
- `tests/v4/test_compose_safety.py`
- `tests/v4/test_nautilus_patch_audit.py`
- `tests/v4/test_source_lock.py`

No strategy, execution, risk, accounting, production Compose, release workflow, V4 DDL, or Nautilus behavior file was changed.

## Verification evidence

- Plan/guide copies exactly match their approved SHA-256 values; README links and non-live boundary checks pass. Their approved Markdown hard-break spaces caused the raw staged whitespace check to report only those canonical lines, so byte equality and the two approved hashes were used as the exception proof; every other staged path and the clean committed tree passed `git diff --check`.
- Fleet lock is canonical and development-only. It binds the exact M2A overlay (16 path/hash records plus the sole self-lock exception), platform/strategy identities, S1 V1C files/classes/config, 57 PostgreSQL-init files, existing-V3 `001_baseline` to `018_epoch_owned_progress` compatibility, migration/lock/config hashes, Nautilus delta, and hypothetical eligible image/trust semantics. The real check reports `release_eligible=false` and `images=not_built`.
- CI-portable checked-artifact verification opens the real fleet lock with duplicate-safe parsing, schema and canonicalization checks, verifies 105 repository-local hash records and exact inventories, and binds the real patch register by whole-file hash, fixed authority headers, 133 sorted row identities/modes/hashes, counts, and canonical delta. Resealed row/header tampering fails closed; full local external-source verification remains separate and intact.
- Patch audit reports 34 modified + 6 fork-only + 93 upstream-only/pruned = 133, delta SHA-256 `636d709426c5ac4ea13ff05e58ab046f22f297c290f5add0b5760469516890e1`.
- Static Compose safety and render pass. Resolved model contains only digest-pinned local PostgreSQL and one-shot Alembic services, no exposed port/secret/socket/external network/execution capability.
- Disposable existing-V3 validation initialized all 57 frozen SQL files at `001_baseline` and upgraded the current repository Alembic graph to `018_epoch_owned_progress`; all resources were removed.
- `tests/test_l_release_pipeline.py`: 20 passed.
- Broad accounting run under deliberately unavailable Docker-image/blank-DSN/blank-exchange safety variables: 828 passed, 4 failed, 200 skipped, 1 warning. All four failures required absent `STRATEGIES_REPO`/`STRATEGIES_COMMIT`; rerunning those four against audited clean strategy snapshot `6459d02e87c91940a77d3e11556e36595e1b28d8` produced 4 passed. Container-dependent accounting paths remain recorded as skipped, not passed.
- Latest task-owner suites: source/patch 79 passed; Compose/provenance 17 passed. The final code-bearing coordinator run combined source-lock, patch-audit, Compose-safety, provenance, and release-pipeline tests: 116 passed in 19.92 seconds. Its real source check passed with canonical digest `445d5ced39598bc86e30c0e64cc910a44f8e6a50d21337cda751e4494ae7624b`; later evidence-ledger binding changes necessarily produce a new non-self-referential digest reported in the external handoff. The release check returned expected 6, patch audit passed, Compose rendered only the two approved immutable images, Ruff passed, and `git diff --check` was clean.

## Commits, push, CI, blockers, and next gate

- Code-bearing commits, oldest first:
  - `c50ee1bb1118a2124053b8cb7d1b2ddf64555afa` — `docs(v4): establish M2A foundation records [V4-2A.2]`
  - `43b8db709eb9152e15d056135ae35703179429f2` — `build(v4): register exact Nautilus patch delta [V4-2A.4]`
  - `8fe5024778b460bd2833047a579090843b6eb8c3` — `ci(v4): add isolated M2A validation lane [V4-2A.5]`
  - `4ecebdeea2afacfe5fb8401a1641f4fba65ab6dd` — `build(v4): enforce deterministic source lock [V4-2A.3]`
  - `d598b9dc85a522d2bdfc997e0dd0ec63d97f1d04` — `fix(v4): make Compose safety path-independent [V4-2A.5]`
- First push created the authorized branch at `4ecebdeea2afacfe5fb8401a1641f4fba65ab6dd`; the corrective push normally fast-forwarded it to `d598b9dc85a522d2bdfc997e0dd0ec63d97f1d04`. No force push or history rewrite occurred.
- Exact-SHA run `46893511425` (`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/46893511425`) failed only `Migration test suite` at `4ecebdee...` because `/home/runner` triggered the path-dependent false positive; `Classify baseline v2 CI route`, `Lint scripts + compose`, and `Accounting release contract` succeeded. The failure was diagnosed from its log and was not blindly rerun.
- Exact-SHA run `46894744611` (`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/46894744611`) succeeded at code-bearing HEAD `d598b9dc85a522d2bdfc997e0dd0ec63d97f1d04`. Required job conclusions: `Classify baseline v2 CI route=success`, `Lint scripts + compose=success`, `Migration test suite=success`, `Accounting release contract=success`.
- This ledger records the verified code-bearing SHA/run. The following evidence-only commit cannot contain its own future SHA or run ID without recursion; its exact remote SHA and required-job run will be verified and reported in the external final handoff.
- Pull request, merge, release, tag, deployment, and repository-setting status: not authorized / not performed.
- Current blocker: none. Only the scoped evidence-ledger commit, pre-push drift check, explicit fast-forward push, and successful required jobs on that final exact SHA remain.
- Untested/deferred: container-dependent broad accounting cases; Rust/Nautilus build; release workflow; live/exchange/credential connectivity; account bindings; production schema/data fitness; separate live host; protected refs; signer/SBOM/attestation roots; strategy CI. These remain outside M2A or deliberately safety-skipped.
- Next approval gate after verified M2A push/CI: separate authority for any PR/merge, `V4-2A.7`, `V4-2B`, `V4-2C`, release, deployment, or production/exchange action.
