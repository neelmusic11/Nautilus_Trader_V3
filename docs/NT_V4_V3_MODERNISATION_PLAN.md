# NT V4 — V3 Modernisation and Controlled Migration

**Status:** architecture/migration design approved 2026-12-02; Git/package extension proposed 2026-12-02; discovery/design only; no implementation authority  
**Audit date:** 2026-12-02 (Asia/Dubai)  
**Coordinating owner:** lead agent `/root`  
**Canonical platform baseline:** `Nautilus_Trader_V3` remote `main@b73eb8a54ec4bf3be64b240f77292366b5d72886`  
**Canonical strategy baseline:** `Nautilus_Strategies` remote `main@dabda68f268b997dcb3030ca798c12eb4735370b`  
**CI-pinned strategy candidate:** `6459d02e87c91940a77d3e11556e36595e1b28d8` (74 unmerged commits ahead of strategy `main`)  
**NautilusTrader base:** upstream `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb`

This document is the single V4 audit, requirements, architecture, accounting, implementation, and migration plan. It distinguishes committed implementation, ongoing candidate work, approved design, and new proposals. It does not authorize feature development, schema changes, deployment, provisioning, migration, exchange actions, or live trading.

Path shorthand used below:

- `[P]` = `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/source-origin-main-b73eb8a`
- `[S]` = `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/source-strategies-main-dabda68`
- `[SC]` = `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/source-strategies-ci-6459d02`
- `[U]` = `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/upstream-nautilus-v1.224.0`

Line references are to those immutable snapshots. Proposed paths are marked **proposed**.

## 1. Outcome and recommendation

V4 should be an incremental, evidence-gated evolution of the existing platform, not a greenfield trading engine. The smallest suitable target is:

> one strategy → one immutable deployment → one NautilusTrader LiveNode → one exclusive Binance account/subaccount → one credential set → one accounting pool/epoch.

NautilusTrader remains the only execution engine, order state machine, position book, portfolio, and pre-trade risk pipeline. V4 adds a narrow account authority/admission boundary, append-only financial evidence and journal, durable lifecycle/recovery commands, read-only projections, and operational controls around that kernel.

The recommended source structure is an isolated V4 branch/worktree in the existing platform repository plus the existing separate strategy repository, bound by a checked fleet lock. This preserves history and current conventions while avoiding a premature monorepo merge. A new repository would lose useful lineage and complicate V3-fix flow; a monorepo conversion would create a large unrelated migration before financial and recovery invariants are proven.

For deployment, “integrated on GitHub” means one immutable product identity across Git, GitHub Releases and GHCR—not committing binaries into Git. Source/build/install definitions remain reviewable in the two repositories; compiled patched-core wheels and install bundles are immutable Release assets; runtime images are GHCR digests; one signed release manifest binds their exact hashes to source, strategy, configuration and schema. A new machine installs that bundle without cloning source or compiling Rust.

The first implementation milestone should establish reproducible, non-live provenance and development foundations only. It must not change strategy behavior, exchange authority, production configuration, or production data. Section 17 defines the exact approval range.

## 2. Verified baseline and audit scope

### 2.1 Repository identities

| Repository/evidence | Remote, ref and commit | Tree/snapshot identifier | Audit treatment |
|---|---|---|---|
| Platform canonical | `https://github.com/neelmusic11/Nautilus_Trader_V3.git`, remote `main@b73eb8a54ec4bf3be64b240f77292366b5d72886` | tree `e3fba877c83ca3158aafb6c7f1339ca89b372816`; clean detached `[P]` | Canonical committed V3 audit baseline. Remote SHA verified with read-only `git ls-remote` on 2026-12-02. |
| Platform active checkout | `/home/neelesh/NT-V3`, `codex/windows-release-wheels@a644a941ce54fad426e00a8b276bd77d132f8811` | tree `54b30eb7d802070db011f3355977a8880b5865df`; tracked diff SHA-1 `b589fcba9ad206f806495bc3f674befb20ff635e` | Older, dirty working evidence only. Audit does not overwrite it or treat it as current implementation. It was five commits ahead of its old base, with 40 tracked documentation deletions and 10 untracked audit/wiki files. |
| Strategy canonical | `https://github.com/neelmusic11/Nautilus_Strategies.git`, remote `main@dabda68f268b997dcb3030ca798c12eb4735370b` | tree `9ca210fad5f876f314a84600bb3aed5dab64a85e`; clean detached `[S]` | Canonical committed strategy baseline. |
| Strategy active checkout | `/home/neelesh/Nautilus_Strategies`, `codex/nui-single-journal-pnl-capital@e625afeaa520a45c15fdb5c3c49e05eebd10537f` | clean; three documentation commits beyond main | Working evidence, not canonical V4 input. |
| Strategy CI pin | commit `6459d02e87c91940a77d3e11556e36595e1b28d8` on `codex/baseline-v2-s99-remediation` | tree `2ce59d12ecb54960e3cfef664e4eaab9933386b0`; clean detached `[SC]` | Ongoing candidate. It is 74 commits ahead of strategy main, not a released/canonical strategy baseline. |
| Nautilus upstream | official tag `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb` | tree `1f7e1a83399beb74206eaede1d1baaf1d7874e98`; clean clone `[U]` | Exact pristine comparison base for the vendored fork. |

The audit baseline covers canonical committed code and separately records material active-checkout and unmerged-branch evidence. It also includes a redacted, read-only point-in-time observation of the local deployment host `neelesh-mini` at `2026-12-02T12:37:20+04:00`:

- Docker Compose project `nt-v3` had 18 running containers. Six strategy runners (`S3`, `S4`, `S5`, `S6/AT-V11-HO`, `S8`, `S11/NS4DCA`) were healthy and used restart policy `unless-stopped`; no S1 runner was present.
- Every strategy runner had `STRATEGY_MODE=demo`, command flag `--demo`, and mounted only `binance_demo_api_key.secret` / `binance_demo_api_secret.secret`. Both accounting coordinators had `ACCOUNTING_BINANCE_MODE=demo`, `ACCOUNTING_MODE=observe`, and `ACCOUNTING_LEDGER_MODE=shadow`. The mounted runner source defines `--demo` as Binance Demo Trading and `--live` as real-money production. Therefore no live-money NT V3 runner was found on this host; the stack can submit only demo-account orders.
- The running stack is not sourced from `/home/neelesh/NT-V3`. Compose points to `/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration`, branch `codex/universal-reconciliation-identity-repair-integration@741efbecf7e71e9b50724aaacacbb310389762f4`, with tracked diff object `80509f9b84bb4bad2774fb97bd8809cb1b38eb2f` and status-list SHA-256 `fca97229284a592a5d3692c65f63050811dc6c753f58fa99a2e1addb097b410b`; the runtime-related tracked diff object is `cbf9a3f98eb2b2e731c7af8c3a63d1b18540a9a7`.
- Runner image `nt-v3-accounting-task46-runner:4c4a7fdca9b7` resolved to `sha256:9984fea007ce011e6b8f02be1b28174a963f290bd8fb4bf5f62fdcc246dd7e12` with OCI revision label `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6`. The manager image resolved to `sha256:360404747852de02de6434c8f76d0a20a55e7d811583d0d5cdcf5a78f184221a` with the same revision label.
- Runners bind-mount platform SDK code from `codex/binance-accounting-phase4-integration@5791941518cf433e310d261738799688806c3291` (`nui/sdk` tree `556d4789ea196647d14ab686faec45cc31332bb7`, no tracked SDK diff) and strategy code from `codex/binance-accounting-phase4-integration@0aa85dae7a3764c57eda2b80b9249b105c8dabec` (`strategies` tree `5576aab64975b80fa1d68072de5477fbff638387`, clean for the mounted path). This mixed image/bind-mount topology is not a single reproducible deployed commit.

This observation answers whether the local V3 stack is live-money trading, but it is not a complete production attestation. Database migration heads, redacted account/subaccount identities, resolved-configuration hashes, current venue connectivity, and any separate remote production host remain unverified and are still required before rehearsal or cutover.

### 2.2 Concurrent development

The platform repository had 24 pre-existing worktrees plus the audit worktree. Material lines include accounting phases 1–4, accounting integration, reconciliation identity repair, subaccount architecture/baseline, Task 4.7 source settlement, and Task 0 governance. The strategy repository had 16 pre-existing working worktrees plus two audit worktrees, including accounting, identity repair, S8 regime leverage, and portfolio integration.

Important classification:

- `codex/task-0-development-governance@f5a8a320...` is seven local commits beyond platform main and changes governance documents/scripts/tests, not product runtime.
- `codex/task47-entry-intent-settlement@999254fd...` is divergent and includes candidate Alembic revision 019. It is not directly merge-ready.
- `[SC]@6459d02...` adds fixed-capital entry enforcement, reservation recovery, identity provenance, and S8 regime work. It does not add the modern command-lifecycle subscriber to S1.
- No unmerged branch is silently considered implemented, approved, or deployed. Before any implementation task, the affected paths must be revalidated against remote main and relevant candidate branches.

### 2.3 Versions and reproducibility

| Item | Verified evidence | Finding |
|---|---|---|
| Platform version | `[P]/VERSION:1` | `3.1.17`; README and future-release notes contain stale `3.1.16`/`3.1.18` references. |
| NautilusTrader | `[P]/nautilus_core/VENDORED_FROM.md:7-16`; `[P]/nautilus_core/pyproject.toml:3` | `1.224.0`, upstream commit `076fe374...`. |
| Python | `[P]/nautilus_core/pyproject.toml:25` | `>=3.12,<3.15`. |
| Runtime numeric/data pins | `[P]/runner/requirements-runtime.lock:13-17` | `numpy==1.26.4`, `pandas==2.3.3`, `pyarrow==22.0.0`, hash pinned. |
| Rust | `[P]/nautilus_core/rust-toolchain.toml:2`; `Cargo.toml:44-46` | Rust `1.93.1`; workspace crate version `0.54.0`. |
| Locks | `Cargo.lock`, two `uv.lock` files, frontend `package-lock.json`, runner hash lock | Present, but no single fleet-level source/image/config lock. |
| Installed local package | local Python reports `nautilus_trader==1.224.0` | Key files match pristine upstream, not the V3 fork; it cannot validate patched-core behavior. The project `myenv` lacks NautilusTrader. |

The platform CI pinning an unmerged strategy commit while deployment overlays accept an arbitrary `${STRATEGIES_DIR}` is a release provenance defect. V4 needs one machine-checked fleet manifest binding platform commit, strategy commit, Nautilus upstream commit plus patchset hash, image digests, migration head, and configuration hashes.

### 2.4 Vendored Nautilus fork delta

The exact pristine comparison found 25 modified production/toolchain paths, materially more than the two active patches claimed by `[P]/nautilus_core/VENDORED_FROM.md:19-28`. Categories are:

- Binance Spot wallet-balance → `PositionStatusReport` synthesis;
- Futures margin/leverage signed readback and readiness;
- symbol mapping and reconciliation-health metadata;
- exact-side external order claims;
- `PositionReadinessRequest`/`PositionReadinessEnvelope` and completeness handling;
- native report/cache adoption during reconciliation;
- fixed-capital submission fences and reduction-group locks;
- a risk-engine safety order lane;
- PostgreSQL cache retry/logging changes;
- trader external-claim registration;
- Rust toolchain pinning.

Evidence includes `[P]/nautilus_core/nautilus_trader/live/execution_engine.py:51-74,169-232,3803-3919`, `live/execution_client.py:426-596`, `adapters/binance/execution.py:154-231,970-1711`, `adapters/binance/futures/execution.py:296-840`, `risk/engine.pyx:162-170`, and corresponding Rust crates/tests. A generated exact patch register and pristine-parity gate are prerequisites; `VENDORED_FROM.md` is not currently an adequate manifest.

No full-core upgrade belongs in the first milestone. Keep v1.224 behavior pinned while the patch register and parity tests are established; evaluate v1.231 separately, and treat NautilusTrader 2.x release candidates as non-production until a stable release and explicit compatibility/canary gate exist.

### 2.5 Checks performed and observed results

All checks were read-only or used disposable pytest state. A later read-only inspection queried local Docker metadata, process/cgroup ownership, non-secret mode values, image labels, Compose source paths and loopback manager health routes; it did not modify or restart a service. No credential contents, database rows, runtime logs, browser, exchange endpoint, account, order, or production storage were accessed.

| Check | Result | Interpretation |
|---|---|---|
| Platform accounting/rounding/restart/attribution/schema source suites plus build/release provenance | `130 passed, 1 failed` in `50.26s` | The failure is pre-existing contract drift: `[P]/tests/test_build_provenance.py:62-66` looks for numeric pins inside `runner/Dockerfile`, while the current hash-pinned values are in `runner/requirements-runtime.lock:13-17`. It is not evidence of an unpinned runtime. |
| CI-pinned strategy accounting/fixed-capital suites | `175 passed` in `2.19s` | Verifies selected mocked/disposable SQLite behavior at `[SC]`, not live wiring, venue semantics, or strategy-main behavior. |
| Git/remote/tree/worktree/dependency inspection | completed | Establishes source provenance only. |
| Exact vendored-vs-upstream comparison | completed against `[U]` | Establishes modified paths, not behavioral correctness. |
| Local runtime mode/provenance observation | `nt-v3` had 18 running containers; all six runners were healthy `demo`/`--demo` with demo credential-file mounts; image/source identities recorded above | Establishes that this host is running Binance Demo Trading, not live money. It does not prove exchange connectivity, account contents, schema head or behavior correctness. |

Untested paths include patched Nautilus core tests, actual PostgreSQL migrations and privileges, fresh install and upgrade from a real schema, restore, full resolved-Compose hashing/build reproduction, Redis persistence, actual Binance Demo connectivity/account state, real Binance pagination/rate limits, strategy/bridge command consumption, disconnection/restart, UI rendering, Playwright flows and alerts.

### 2.6 GitHub, packaging and fresh-install baseline

Read-only GitHub/API inspection on 2026-12-02 established the following point-in-time baseline. This is repository-specific evidence, not an implemented V4 release design:

- `neelmusic11/Nautilus_Trader_V3` is private, approximately 29,021 KiB remotely, defaults to unprotected `main@b73eb8a...`, allows merge/squash/rebase, retains merged branches, allows all Actions, has repository-default workflow permission `write`, and does not require full-SHA action pins. It has active `.github/workflows/ci.yml` and `.github/workflows/release.yml`.
- `neelmusic11/Nautilus_Strategies` is private, approximately 7,277 KiB remotely, defaults to unprotected `main@dabda68...`, has no workflow, and is mounted into V3 runners from an arbitrary host `${STRATEGIES_DIR}` (`[P]/strategies.d/README.md:12-39`; `ns4dca-ctl.yml:24-28`). It is therefore not a self-qualifying deployable artifact.
- Private-repository branch protection/ruleset API calls returned the verified current-plan limitation. Both repositories report `protected: false`. Production release eligibility is blocked until private-branch/tag protection is available and configured.
- Platform collaborators observed are `neelmusic11` (admin), `adwaitkelkar` (write) and `msaineelesh` (write); the strategy repository has only `neelmusic11`. Therefore the strategy repository cannot currently satisfy an independent-review gate. No collaborator is assigned reviewer responsibility by this audit; one must be explicitly designated and granted the least required access before `V4-2A.7`.
- The V3 release workflow already builds CPython 3.12 patched Nautilus wheels for Linux amd64/arm64 and Windows amd64, attaches checksums, and builds multi-architecture GHCR images (`[P]/.github/workflows/release.yml:1-326`; `runner/Dockerfile.ntcore-wheel:1-82`; `runner/Dockerfile:1-176`). The published `v0.A` release contains three `nautilus_trader-1.224.0` wheels totaling 279,448,312 bytes plus `SHA256SUMS.txt`; this contradicts the stale claim that no real artifacts had been published in `[P]/docs/sys_docs/DISTRIBUTION_MODEL.md:140-149`.
- The Linux wheels are `cp312` / `manylinux_2_36`; observed release sizes are 118,585,647 bytes (x86_64) and 110,466,535 bytes (aarch64). The Windows amd64 wheel is 50,396,130 bytes. Checksums exist, but the release does not bind platform, strategy, patchset, configuration, schema and image digests in one manifest.
- Linux build dependencies are hash-locked, but the Windows job is not reproducible enough for V4: it runs on mutable `windows-latest`, upgrades `pip setuptools wheel` without version/hash locks, and installs only direct numeric pins without hashes (`[P]/.github/workflows/release.yml:134-179`). V4 must add a Windows CPython 3.12 hash lock and build-material record, pin every Action by full commit, record the hosted-runner image/tool versions, and prove a clean `--no-index` install. A second-build comparison records whether bytes are deterministic; until bit identity is demonstrated, the release guarantee is **build once and promote the same verified bytes**, not a false reproducible-build claim.
- Existing installers verify the wheel checksum and avoid a Rust compile (`[P]/scripts/install-from-release.sh:1-233`; `install-wheel-from-release.ps1:1-130`), but Linux installation still requires a source checkout, stages a wheel into `runner/wheelhouse`, accepts latest/mutable release resolution, and starts through V3 scripts. The production Compose override uses tags rather than OCI digests and does not eliminate strategy/SDK source bind mounts (`[P]/docker-compose.prod.yml:1-51`).
- Release trust gaps are concrete: broad `v*` triggering; mutable major Action references; no workflow dependency lock; no `persist-credentials: false`; no explicit artifact retention; `overwrite_files: true`; repository release immutability disabled; mutable `stable`/`develop` image channels; repository-wide write-default Actions token; incomplete image matrix parity; and provenance failure deliberately downgraded to a warning. GitHub-native artifact attestations are unavailable for private repositories on the observed plan, so the documentation's unconditional attestation claims are not true for this repository.
- The host had 31,258,816,512 available bytes on the shared filesystem at the final 2026-12-02 read-only recheck, still 91% used. A local full Rust/multi-architecture image build is not safe within that headroom. V4 release compilation should run on isolated hosted runners; local development keeps the M2A hard-space gates and performs no full native build.
- Repository-visible Actions storage was small at inspection time: platform retained 25 artifacts totaling 605,442 bytes, strategy retained none, and both reported no Actions cache entries. Account-wide Actions/Packages billing usage could not be queried with the current token scopes, so the available 500 MB Free allowance cannot be claimed unused beyond those repository-visible objects.

GitHub Releases are suitable for the immutable wheel/manifests/install bundles: GitHub documents up to 1,000 assets per release, each below 2 GiB, with no aggregate release-size or bandwidth quota. Intermediate Actions artifacts are different: the observed Free allowance is 500 MB shared with Packages and default retention is 90 days, so one current three-wheel set already consumes about 53% of that allowance if retained as workflow artifacts. V4 must use short-lived candidate artifacts and permanent immutable Release assets; it must not commit wheels, image archives, databases, secrets or runtime data to Git or Git LFS.

## 3. Observed behavior, approved intent, and defects

### 3.1 Observed V3 behavior

- On `neelesh-mini`, the active `nt-v3` stack is a six-runner Binance Demo Trading deployment, not live money. All runner modes, commands and credential-file selections agree on `demo`; S1 is not running. The root `/home/neelesh/NT-V3` checkout is not the source of this running stack.
- One runner/LiveNode exists per strategy deployment, but root Compose supplies shared global Binance credentials (`[P]/strategies.d/README.md:41-89`, `[P]/docker-compose.yml:88-103`). Process isolation is not account isolation.
- Strategies submit through NautilusTrader. S11 demonstrates subscription → signal → market order → `Strategy.submit_order` at `[S]/strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py:690-769,1196-1211`; native RiskEngine/ExecutionEngine/client then own the order path.
- Futures strategies use `HEDGING`; S11 Spot uses `NETTING` (`[S]/strategies/S3/.../strategy_config.yaml:12`, S1/S4/S5/S6/S8 configs, and `[S]/strategies/S11/.../ns4dca_ctl_nt_config.yaml:15`).
- Canonical strategy sources present are S1, S3, S4, S5, S6, S8, and S11. S7 is archived/absent. S2 is referenced in historical/config documentation but no active S2 implementation is present in the inspected main snapshot.
- S3/S4/S5/S8 use the newer wrapper seam through `nui_pg_wiring.register_force_exit_callback` (`[S]/strategies/shared/nui_pg_wiring.py:445-485`). S6 and S11 install `install_command_lifecycle` directly (`[S]/strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py:4195-4200`; `[S]/strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py:2071-2076`). Both are current lifecycle integration forms and require parity coverage. S1 retains the obsolete direct daemon callback (`VisionDonchianV1C_NT.py:2652`, V1.2 `:2533`).
- Current strategy sizing uses strategy-specific `initial_equity`, `max_open_trades`, leverage, and quantity quantization. The `[SC]` enforce path is opt-in; `off` preserves baseline sizing.
- Pause ingress is durable and audited, but observed semantics are entry blocking rather than flattening: UI → authenticated/CSRF API → `nui_commands` → SDK/bridge consumer (`[P]/nui/manager/routers/strategies_2.py:150-186`, `commands.py:198-297`, `[P]/nui/sdk/client.py:3188-3233`).
- Canonical main contains signed venue accounting, append-only evidence/journal, and reconciliation. It defaults off/shadow in Compose (`[P]/docker-compose.yml:341-344,408-411,464-467`).
- The trade-journal UI still derives figures from `live_trades`; it is not the authoritative accounting journal (`[P]/nui/manager/routers/reports.py:559-608`). Accounting summary endpoints fail closed and label legacy estimates (`reports.py:1059-1190,1384-1495`).

### 3.2 Previously approved intended behavior

The user-approved decisions in `[P]/docs/superpowers/specs/2026-11-21-usdtm-subaccount-architecture-audit.md:923-960` are design inputs:

1. one exclusive strategy/LiveNode per account; no manual/second-bot trading;
2. S11 remains Spot on a dedicated account;
3. treasury is user-executed in Binance; trading credentials cannot transfer/withdraw;
4. emergency transitions enter durable `REDUCING`; only fenced flat/orderless evidence permits `HALTED`;
5. approved initial capital is $400, Futures leverage no more than 3x and initial gross no more than $1,200; positive compounding begins disabled and requires a later source-finality policy approval;
6. isolate accounts and reduce adapter complexity before a full core upgrade;
7. synchronous `ENTRY_INTENT`: enforce blocks entry on persistence failure, observe logs/continues, exits bypass it;
8. one globally quiescent shared-account cutover followed by sequential isolated-account activation;
9. immutable exact-generation evidence, not booleans/HTTP/container state, authorizes promotion;
10. one manager-owned reactivation CAS; recovery cannot automatically re-enable;
11. model-v2 virtual-write retirement precedes model-v2 activation;
12. one active observer per pool; duplicate writers, rate exhaustion, mode drift, unknown external orders, and destructive downgrade are release blockers.

### 3.3 Prioritized findings

| Priority | Finding | Consequence | V4 action |
|---|---|---|---|
| P0 | Local demo image/source/mode/restart evidence is verified, but the deployment mixes an image revision with bind-mounted dirty/candidate worktrees and lacks verified schema/account/full resolved-config identity | Repository design still cannot be claimed to describe a reproducible production release. | Replace mixed provenance with a fleet lock; obtain schema/account/config attestation before any migration rehearsal or cutover; block live release until supplied. |
| P0 | Shared credentials defeat venue-account ownership isolation | Cross-strategy positions/accounting/recovery become ambiguous. | Implement approved one-account-per-strategy topology; no concurrent V3/V4 authority. |
| P0 | Core patch manifest understates actual fork | Upgrades can silently drop safety/recovery semantics. | Exact patch register, source hashes, parity suites, removal/forward-port decision for every patch. |
| P0 | CI binds platform to an unmerged strategy future while deployment path is unpinned | Tests and deployments can represent different products. | Fleet lock and immutable image/config provenance. |
| P0 | S1 lacks the fleet command-lifecycle path, including at `[SC]` | Operator force-exit outcome/attribution differs by strategy. | Block S1 V4 release until behavior-preserving lifecycle migration and tests pass. |
| P1 | S1 names two materially different variants, and dynamic Futures margin/leverage currently uses a direct signed helper | A commit-only binding cannot prove S1 behavior; an unconstrained helper could become a second venue authority. | Bind exact class/config/hash and variant-specific parity; migrate dynamic configuration into the native adapter or retain only the bounded non-order LiveNode exception in section 6.5. |
| P0 | Schema delivery is split between Alembic and fresh-install-only `postgres/init` | Upgrade state can differ from a fresh database; SQL 57/58 presence is not rollout proof. | One forward migration authority for V4; inventory/stamp existing schemas and test upgrade + fresh install + downgrade refusal. |
| P1 | Accounting is substantive but runtime enforcement is not proven on canonical strategy main | A correct ledger may not gate order entry. | Integrate only through a verified single admission seam; keep execution in Nautilus. |
| P1 | Venue publication completion is unknowable | Query-end cursors can produce false completeness. | Preserve `UNSETTLED`; require complete page/gap evidence; time raises severity but never manufactures completeness. |
| P1 | UI still has legacy projections and command success can precede trading outcome | Operators may act on estimates or queued intent. | Server-side authoritative projections, explicit freshness/unknown states, command lifecycle receipts. |
| P1 | One admin principal, browser-visible JWTs, TLS-dependent Secure cookie, broad manager operations credential | Excessive blast radius for financial controls. | RBAC, HttpOnly-only session, TLS hard requirement, least-privilege roles, recovery/cutover approval policy. |
| P1 | Production override claims image-only but omits several locally built services | Tagged deploy is not reproducible. | Publish or explicitly vendor every runtime artifact; digest pin the resolved topology. |
| P1 | Playwright specs are installed but not executed in CI | UI control and stale/error semantics lack automated browser proof. | Add CI invocation and mandatory screenshot verification in Phase 6. |
| P2 | README/Compose say CDC translator was removed, while architecture/runbooks describe it as permanent | Operators can follow invalid replay/recovery instructions. | Remove/archive stale translator operations; use Redis only where a verified consumer/native cache requires it. |
| P2 | Data/catalog helpers exist but complete dependency declarations/backfill/integrity orchestration are uneven | Strategy onboarding remains manual and drift-prone. | Explicit per-strategy dependency manifests using existing conventions; no speculative inference engine. |
| P2 | No measured Python bottleneck justifies additional Rust | Premature native work increases fork/FFI cost. | No new Rust; profile later and require benchmark/correctness evidence. |

## 4. Unified requirement/component matrix

Status vocabulary is exactly: **verified within stated checks**, **present but unverified**, **incomplete**, **candidate obsolete**, or **not found in inspected scope**.

| ID / capability | Baseline evidence (paths, symbols, lines) | Status, checks, and claim conflicts | Recommendation / dependencies / regression risk |
|---|---|---|---|
| ENG-01 Native execution kernel | `[P]/nautilus_core/nautilus_trader/live/config.py:76-221` `LiveExecEngineConfig`; `live/execution_engine.py:418-438,929-1034`; `[S]/strategies/run.py:2087-2300,2621-2732` | **Present but unverified.** Exact fork delta inspected; patched engine tests not run. `VENDORED_FROM` two-patch claim conflicts with 25 modified production/toolchain paths. | **Adapt/reuse.** Keep NT as sole engine/position book; patch register/parity before upgrade. Risks: reconciliation adoption, Hedge exact-leg behavior, wheel mismatch. |
| STR-01 Strategy fleet/behavior | `[S]/strategies/S1,S3,S4,S5,S6,S8,S11`; config OMS lines; S11 order path `:690-769,1196-1211`; S1 V1C/V1.2 configs and callbacks `:2652/:2533` | **Present but unverified.** Static deep trace. `[SC]` selected accounting tests 175 passed; canonical-main fleet tests not run. S1 V1C is long-only while V1.2 adds bear-regime shorts; S7 is historical; S2 not found as active source. | **Reuse/adapt** signal, sizing, quantization, pending context, exits, gates, save/load. Bind exact executable/config, migrate one at a time with variant-specific golden tests. S1 variant choice/lifecycle are release-blocking. |
| STR-02 Lifecycle commands | `[P]/nui/manager/routers/strategies_2.py:150-186,501-541`; `commands.py:198-297`; `[S]/strategies/shared/nui_pg_wiring.py:445-485`; S6 direct install `:4195-4200`; S11 direct install `:2071-2076`; `command_lifecycle.py:295-340` | **Incomplete.** Durable ingress and two modern integration forms are present; deployed consumer not verified and S1 differs. | **Adapt.** Preserve/test wrapper and direct-install forms while converging semantics; one desired-state writer. Risks: queued command misreported as completed, duplicate claimant, pause/stop behavior change. |
| DATA-01 Universe/subscriptions/warm-up | `[S]/strategies/run.py:443-478,757-914,1656-1708,2087-2133`; S11 `:219-282,690-769,1880+`; `shared/catalog_utils.py:43-310` | **Present but unverified.** Strategies have explicit/config conventions and preload paths. Catalog error handling is best-effort and comments/docs are not runtime proof. | **Reuse/adapt.** Add explicit dependency declarations and validation, backfill/gap monitoring, retention. Preserve strategy-specific live-PG vs simulation/local warm-up behavior. |
| EXCH-01 Binance connectivity | `[P]/nautilus_core/nautilus_trader/adapters/binance/config.py:202-244`; futures/spot execution; `[P]/nui/sdk/venue_binance.py:182-227,523-557,1844-1861`; `[S]/strategies/shared/futures_risk.py:87-220` | **Present but unverified.** Official v1.224 supports Spot, USDT-M, Coin-M; no margin trading and no bracket/OCO. Strategies also use a direct signed margin/leverage helper; equivalent dynamic native behavior is unproven. Runtime credentials/modes/rate limits inaccessible. | **Reuse native adapter.** Proposed scope: USDT-M Futures + S11 Spot. Prove/migrate dynamic configuration into native adapter or use only the bounded non-order exception in section 6.5. Risks: Hedge exact-leg reduction, pagination, mode drift. |
| EXEC-01 Submission ownership | Strategy `submit_order`; native Strategy→RiskEngine→ExecutionEngine→client; `[SC]/strategies/shared/strategy_capital.py:967-1535` candidate | **Incomplete.** Canonical main submits natively; candidate adds enforce-mode fence for six strategies but not S1. Selected candidate tests passed, live wiring unverified. | **Adapt.** One thin admission adapter immediately before native submission; no exchange calls from manager/accounting. Preserve signals/sizing. |
| POS-01 Order/position state | Native cache/portfolio/reconciliation; `[P]/nautilus_core/.../live/reconciliation.py:137-576`; `execution_engine.py:3174-3295,3335-3946` | **Present but unverified.** Code has synthetic internal reconciliation events and project completeness extensions. | **Reuse.** NT exclusively mutates internal order/position state from reports/events. Do not build a parallel position book. Risk: incomplete reports treated as absence. |
| RISK-01 Risk/capital controls | Native risk plus `[P]/nautilus_core/.../risk/engine.pyx:162-170`; migrations 014/016; `[SC]` capital policy and entry paths | **Incomplete.** Existing native/project controls exist; canonical runtime callers for reservation operations were not found. Candidate enforce path exists. | **Adapt/simplify** for exclusive accounts: native risk + minimal account-owned budget/gross admission hold. Retain legacy model-v1 history, stop new cross-strategy virtual ownership. |
| ACCT-01 Venue evidence | `[P]/ops/accounting-coordinator/main.py:428-724`; `repository.py:873-1172`; Alembic 011/017/018 | **Verified within stated checks** for selected source/unit/schema tests; actual venue/database unverified. Append-only identity/watermark logic present. | **Reuse/adapt.** One observer per account/pool; complete-page metadata, overlap, signed identity, exact timestamps. Risks: delayed income, duplicate/reordered pages, rate limits. |
| ACCT-02 Journal/financial calculations | `[P]/ops/accounting-coordinator/ledger.py:192-516,822-962`; `attribution.py:158-245`; Alembic 012/014/016/018 | **Verified within stated checks** for selected unit/schema tests; no live financial tie-out. Full cycle is idempotent multi-transaction, not atomic. | **Reuse/adapt.** Canonical append-only journal, correction lineage, deterministic projections; section 7 closes methodology gaps. Avoid duplicate fee/funding recognition. |
| ATTR-01 Strategy/trade attribution | `[P]/ops/accounting-coordinator/attribution.py:92-245`; Alembic 014 entry/fill/funding functions; `[SC]` identity work | **Incomplete.** Rich shared-account reclassification exists; exclusive-account target removes need for cross-strategy ownership inference. Identity repair capability-gated. | **Simplify.** Binding is account owner; order/fill IDs provide audit attribution. Manual/unmatched activity is `UNATTRIBUTED`, never inferred from aggregate positions. Preserve old epochs. |
| RECON-01 Native reconciliation/readiness | Native startup/continuous reconciliation and fork readiness envelopes; official v1.224 docs; project completeness metadata | **Present but unverified.** Exact fork code inspected; no disconnect/restart tests. | **Reuse/adapt.** Typed completeness evidence, missing=unknown, startup failure blocks running. Internal repair only; exchange-changing recovery is separate. |
| REC-01 Controlled recovery | `[P]/nui/manager/recovery_ops.py`, `order_reconciler.py`; manager recovery routes; strategy bridge; candidate Task 4.7 revision 019 | **Incomplete.** Multiple mechanisms exist; no single durable state machine proves ownership through crash/ambiguous outcomes. Revision 019 is divergent and time-based completeness is unsound. | **Replace overlapping authority with** section 9 state machine, while reusing native query/reconciliation and durable command/audit patterns. |
| DB-01 Database/schema/migrations | Alembic `011`–`018`; `postgres/init/00`–`58`; `[P]/nui/manager/db.py:237+`; Compose init mount `:215-217` | **Incomplete.** Selected schema-source tests passed. Applied production schema inaccessible; SQL 57/58 are fresh-install-only. | **Adapt.** Alembic becomes V4 forward authority; immutable legacy tables remain readable. Test fresh, upgrade, failure, backup/restore, downgrade refusal. |
| API-01 Manager/control API | `[P]/nui/manager/routers/*`; durable commands, accounting, identity repair, reports | **Present but unverified.** Static trace shows auth/CSRF/audit; no runtime API tests in this audit beyond selected source suites. | **Adapt.** Control and projection only; no direct venue mutation/accounting calculation. Add roles, idempotency receipts, consistent state/freshness/error contracts. |
| UI-01 Dashboard/operational UX | `[P]/nui/manager/static/v3`; `reports.py:1059-1813`; UI specs under `tests/ui` | **Incomplete.** Truthful stale/unknown labels exist; Playwright not invoked by CI (`[P]/.github/workflows/ci.yml:732-760`). No browser verification performed. | **Adapt**, not rewrite initially. Replace UI-side/legacy financial derivations with versioned API projections. Phase 6 requires Playwright per-step screenshots. |
| INF-01 Containers/release | `[P]/docker-compose.yml`; `.dev.yml`; `.prod.yml:19-51`; release workflow `:214-245` | **Incomplete.** Production override/image matrix mismatch; no Compose/build checks run. | **Adapt.** Initial single-host Compose is approved; use immutable digests, profiles, readiness and no bind-mounted product code. Add every runtime artifact to the release graph. |
| REL-01 Wheel/image/install distribution | `[P]/.github/workflows/release.yml:1-326`; `runner/Dockerfile.ntcore-wheel:1-82`; `runner/Dockerfile:1-176`; `scripts/install-from-release.sh:1-233`; `tests/test_l_release_pipeline.py:1-270` | **Present but unverified.** Three `v0.A` wheels are published and checksummed, but the workflow/build/install path has never been qualified as one clean-machine V4 product. It rebuilds/publishes under broad V3-era tags, has no integrated release manifest/SBOM, accepts mutable channels, and cannot prove strategy/config/schema parity. Historical distribution claims disagree with current assets/workflow. | **Adapt/reuse.** Keep the patched-core wheel builders and GHCR pattern; add build-once RC promotion, custom wheel build identity, a signed release manifest, digest-only release Compose, baked strategy/SDK source, online/offline bundles, and clean-host/upgrade/rollback qualification. Never store binaries in Git history. |
| GIT-01 GitHub governance and two-repository synchronization | read-only API evidence in section 2.6; `[P]/.github/workflows/ci.yml:1-760`; platform/strategy remotes and trees in section 2.1 | **Incomplete.** Both private `main` branches are unprotected; platform Actions default to write/all actions/no SHA requirement; strategy has no CI; releases are mutable; current plan cannot enforce private rulesets. | **Adapt.** Same platform repo plus separate strategy repo remains approved. Protect `main`, V3 maintenance and release tags; require reviewed PR/current checks; pin Actions; default token read; use one release manifest and a short-lived read-only cross-repository credential. Risks: an unreviewed commit/action/tag can otherwise become deployable. |
| OBS-01 Health/alerts/backups | health monitor, structured component state, pgBackRest/scheduler, `/healthz` | **Present but unverified.** `/healthz` is only recent manager PG poll; instrument provider omitted from monitor list. Restore/alerts untested. | **Adapt.** Separate liveness/readiness/trading-readiness/accounting freshness. Add restore drill and alert delivery evidence. |
| SEC-01 Security/access | `[P]/nui/manager/routers/auth.py:80-195`; `auth.py:169-202`; Compose secrets/roles/proxies | **Incomplete.** One `admin` subject, tokens returned to JS, Secure cookie conditional, broad ops role. | **Replace authz model**, retain CSRF/rate limits/secrets files. Roles and consequential-action policy in section 12. |
| DOC-01 Docs/tests/continuity | README, extensive docs/runbooks/tests; no canonical memory files | **Incomplete.** CDC and release docs contradict code; no `AGENT_MEMORY.md`/`SESSION_MEMORY.md` in either canonical repo. | **Consolidate.** README + this plan + one operations guide + two memory files + changelog. Archive stale docs with redirects. |
| RUST-01 Selective Rust | existing vendored Rust/Cython core; no profile evidence | **Not found in inspected scope** for a new V4 bottleneck. | **Defer.** Reuse existing native engine. New Rust requires profile, Python alternative, FFI contract, differential tests, and benchmark. |

## 5. Requirements resolution

### 5.1 Resolved by verified code or approved documentation

- **Modes:** simulation/backtest and live/dry-run conventions exist. V4 development begins simulation/disposable-local, then Binance demo/paper only after a separate non-production gate. Live requires explicit cutover authority.
- **Venue/products:** current code is Binance-centric. Previously approved design input requires isolated accounts and preserves S11 as Spot on a dedicated account. The exact V4 launch fleet and hosting topology remain subject to question 2. Margin trading is unsupported by the pinned adapter and out of scope; Coin-M and other exchanges are proposed deferrals.
- **Account/OMS:** previously approved design input is one strategy per physical account. Every inspected active Futures configuration and the runner require Hedge/`HEDGING`; S11 Spot uses `NETTING`. Proposed launch bindings require isolated single-asset USDT margin, ≤3x, exact LONG/SHORT leg-safe `PositionId` behavior and exact-leg reductions; no Portfolio/Multi-Assets margin.
- **Concurrency/shared instruments:** strategies may trade the same instrument only in separate accounts. No shared-account strategy ownership for new epochs.
- **Sizing/risk:** preserve strategy signals, quantity quantization, sizing, leverage/regime behavior and protective logic. Add only the approved account-level budget/gross fence; behavior changes require explicit approval.
- **Accounting authority:** venue-signed evidence and append-only journal are financial authority; NT cache is operational state; strategy records intent/attribution; UI is projection only.
- **Treasury:** user only; no withdrawal/transfer permissions.
- **Deployment:** the approved target ownership model is one immutable node/container per strategy/account, one logical observer lane per account and a centralized DB-only manager on one initial Compose host. Release packaging bakes all product source into digest-pinned images; it does not change trading ownership.
- **Recovery:** native reconciliation repairs internal state from complete reports. Any exchange-changing action is a distinct durable, policy-validated command owned by the LiveNode.
- **Migration:** the previously approved design requires one globally quiescent V3 shared-account cutover followed by sequential isolated-account activation. The proposed safety invariant is that V3 and V4 never hold authority for the same account scope.
- **2026-12-02 scope decision:** the user selected **S1 V1C** and accepted the recommended narrow launch design: S1/S3/S4/S5/S6/S8 on Binance USDT-M Futures/`HEDGING`, S11 on dedicated Binance Spot/`NETTING`, one exclusive account/LiveNode each, initially one Compose host; S2/S7/Coin-M/margin/other exchanges deferred. The statement that this matches the current deployed method is user-supplied intent, not yet runtime-attested fact.
- **2026-12-02 accounting/targets decision:** the user approved the section 7 canonical roots, deduplication, transfers, bounded capital/admission, USDT reporting, Spot basis/fees, drawdown and precision methodology plus the valuation, retention, freshness, load and RPO/RTO targets below. Thresholds remain versioned and may change only from measured evidence and a recorded decision.
- **2026-12-02 lifecycle decision:** the user approved entry-only pause by default, explicit pause-and-cancel, non-flattening stop/restart, separate authorized REDUCING/flatten actions, preserved protection and persistent operator/risk stops.

### 5.2 Approved provisional operating targets

- Initial V4 hosting is one Linux host with Docker Compose; multi-host HA is deferred until measured availability/scale requires it.
- Active migration fleet is S1 V1C, S3, S4, S5, S6, S8 and S11; S7 remains retired and S2 is out of scope because active source was not found.
- Reporting currency is USDT, not a silently renamed USD metric. Spot inventory uses weighted-average cost for V4 v1; FIFO requires a later tax/reporting decision.
- Durable valuation snapshots occur every 60 seconds plus material events; transient UI marks may refresh more frequently without persistence.
- Retention target: raw financial/source/journal/audit facts for the life of the system; 1-minute valuation snapshots 7 days, 15-minute snapshots 1 year, daily snapshots indefinitely. Legal/storage evidence may require a recorded revision.
- Service targets: manager/control API p95 ≤500 ms excluding long-running commands; UI event freshness ≤2 s when healthy and explicit stale at 10 s; signed account evidence stale at 30 s; RPO ≤5 minutes; restore/RTO ≤30 minutes. These are approved design targets, not demonstrated SLOs.
- Load qualification target: the launch fleet plus 100% headroom in subscriptions and configured open/pending-order capacity, a 3× measured normal event-rate burst for 15 minutes and simultaneous all-node restart/reconciliation, with no lost/duplicated durable fact or command and at least 30% CPU/memory headroom. Absolute event-rate/account-request-weight values still depend on runtime inventory/canary evidence.

### 5.3 Essential unresolved decisions

The five questions and recommended answers are in section 18. Work can proceed provisionally in unaffected areas, but live migration/cutover remains blocked by missing deployed-runtime evidence. Release implementation is additionally blocked on: a named independent reviewer; a GitHub plan/control path that protects private branches/tags; an approved manifest-signing/key-custody mechanism; and whether the optional offline bundle is a launch requirement or a later deliverable. The recommended defaults are one current write collaborator formally designated as reviewer, private-repository protection before any merge, a separately verified signed manifest until native private attestations are available, and online bundle required/offline bundle implemented before final cutover rehearsal but not before M2A.

## 6. Proposed architecture

### 6.1 Source/workspace decision

| Option | Benefit | Cost/risk | Decision |
|---|---|---|---|
| New V4 repository/copy | clean visual separation | loses/blurs history, duplicates CI/docs, complicates V3 fixes and forensic comparison | Reject initially. |
| Merge platform and strategy repos | one atomic commit graph | large unrelated migration; changes deployment and permissions before correctness proof | Defer. |
| Isolated V4 branch/worktree in platform + separate strategy repo bound by lock | preserves history/conventions; supports small diffs and controlled backports | requires an explicit two-repo compatibility manifest | **Recommended.** |

After approval, create new isolated worktrees from then-current verified remote main; do not reuse or switch existing worktrees. Use a `codex/` branch name consistent with repository conventions. Revalidate only paths changed since the audit baseline.

### 6.2 Logical topology

```mermaid
flowchart LR
    OP["Operator / UI"] --> API["Manager API\ncontrol + projections"]
    API --> CMD["PostgreSQL\ndurable commands + audit"]
    CMD --> NODE["Strategy LiveNode\nsole execution owner"]
    NODE --> RE["Nautilus RiskEngine"]
    RE --> EE["Nautilus ExecutionEngine"]
    EE --> BX["Exclusive Binance account"]
    BX --> OBS["Per-account signed observer"]
    OBS --> EVID["Immutable source evidence"]
    EVID --> JRN["Journal + reconciliation + valuations"]
    JRN --> PROJ["Versioned read projections"]
    PROJ --> API
    MD["Data updater / catalog"] --> NODE
    REDIS["Native NT cache persistence\nwhere verified"] <--> NODE
    MON["Health / alerts / backups"] --> API
    MON --> CMD
    MON --> JRN
```

These are logical modules, not mandatory services. Subject to topology approval in question 2, proposed initial Compose units are: Postgres, Redis only for verified native cache persistence, manager, data updater/catalog, health/alerting, backup scheduler, one LiveNode per strategy, and one current coordinator image per account. No distributed coordinator is proposed.

### 6.3 Authority and responsibility matrix

| Domain | Authoritative owner | Durable record | Consumers | Forbidden behavior |
|---|---|---|---|---|
| Exchange observations | signed per-account observer; venue remains external reality | raw immutable snapshot/event with request/page coverage and source IDs | accounting, reconciliation, health | strategy/UI rewriting source facts; missing page treated as zero/absence |
| Engine operational state | owning Nautilus LiveNode/cache/portfolio | native execution events/cache persistence plus attestation snapshot | strategy, projections, recovery | manager/accounting mutating NT positions/orders |
| Strategy intent/attribution | strategy instance plus immutable deployment binding | stable client order ID, strategy/deployment/binding IDs, intent and command IDs | NT engine, journal, audit | ownership inferred solely from aggregate exchange positions |
| Financial accounting | journal functions from immutable source facts | append-only events/postings/corrections and method version | API, exports, drawdown/risk | UI calculation or duplicate fee/funding ingestion |
| Configuration/deployment | versioned manifest approved by deployer | immutable revision, content hash, source/image digests | runner, manager, audit | mutable bind-mounted product code in release |
| Desired lifecycle | manager control domain | append-only desired-state generation and command | LiveNode/supervisor/UI | Telegram/runner/container restart independently restoring RUNNING |
| UI projections | projection builder/API | rebuildable materialized/view records with source/method/freshness metadata | UI/export | projection becoming write authority |

Exactly one owner applies each consequential mutation:

- **Order submission/modify/cancel/close:** the owning LiveNode, through native Nautilus APIs, RiskEngine, ExecutionEngine, and its bound execution client.
- **Internal position mutation:** NautilusTrader only, from execution events/reports/reconciliation.
- **Exchange-changing recovery:** the owning LiveNode only, after a durable recovery command is authorized. Manager and accounting never call Binance to change orders/positions.
- **Financial journal mutation:** protected accounting functions from persisted evidence; never an exchange action.
- **Desired-state transition:** manager control domain; local components may fail-close to REDUCING but may not re-enable themselves.

### 6.4 Principal interfaces

| Interface | Contract | Identity/timestamps | Failure/retry |
|---|---|---|---|
| `DeploymentBinding` (**proposed schema**) | immutable strategy ↔ exact executable class/path and config path/hash ↔ account/pool/epoch/product/modes/deployment/credential-reference binding | UUIDv7 `binding_id`; stable `strategy_id`; source tree, strategy path/class, config path/hash and selected variant; `created_at` UTC timestamptz | mismatch is hard block; rotations create revisions, never mutate history. S1 must explicitly select V1C or V1.2; a commit alone is insufficient. |
| `RunningAuthorityRevision` (**proposed schema**) | exact CAS over binding, desired lifecycle, credential, execution attestation, settlement, capital, drawdown, treasury | monotonic generation + UUID; source revisions as real FKs; decision time and evidence as-of interval | stale generation denies entry; only manager may create; never auto-renew |
| `AdmissionHold` (**proposed schema**) | account-owned budget reservation for one exposure-increasing request; never an order-status or position record | stable request ID + `client_order_id`; binding/epoch; HELD→DISPATCH_PENDING→VENUE_OUTCOME_UNKNOWN/OBSERVED→RELEASED | native order events/reports alone determine submitted/open/filled/canceled state; the hold only reserves/releases budget, retains the same ID through ambiguity and reconciles before release/retry |
| `RecoveryCommand` (**proposed schema**) | observation, intended effect, policy/risk validation, requester/approver, result/postcondition | UUIDv7 command; causal discrepancy/evidence generation; request/dispatch/ack/verify UTC timestamps and venue ns/ms where available | bounded exponential retry only for safe reads; exchange writes retry only after ambiguity resolution |
| `VenueEvidenceGeneration` (**proposed schema**) | bracketed account/order/fill/position snapshot with pagination/completeness per endpoint | generation UUID; venue/server time bracket; local monotonic duration; request/page IDs and hashes | partial/timeout/mode drift = incomplete/unknown; corrective action blocked |
| `MetricProjection` (**proposed API**) | value plus definition/method version, currency, valuation source/time, source coverage and state | RFC3339 UTC API timestamps; exact decimal strings; source `ts_event` retained | stale/unknown/error explicit; never substitute last good without stale label |

Database values use `NUMERIC(38,18)`/Python `Decimal` for financial calculations. API quantities/money are decimal strings. UUIDs are durable identities; venue IDs are stored in their native string/integer form and never regenerated. Timestamps retain venue event time, venue transaction time where available, ingestion time, journal-effective time, calculation time, and valuation time. No local-naive datetime is accepted.

### 6.5 Native reuse boundary

Keep native:

- Strategy/Actor lifecycle hooks and message bus;
- order factory, submit/modify/cancel/close APIs;
- RiskEngine and risk state;
- ExecutionEngine, client routing and order state;
- portfolio/cache and OMS NETTING/HEDGING semantics;
- startup/continuous reconciliation and execution reports;
- strategy save/load;
- supported Binance data/execution adapters.

Project-owned gaps:

- immutable deployment/account binding and execution exclusivity;
- account budget/gross admission policy not provided by the pinned native engine;
- venue evidence completeness and financial journal;
- strategy attribution/audit and lifecycle command identity;
- controlled exchange-changing recovery policy;
- projections, access control, deployment/release evidence.

Do not build a project order state machine, exchange client bypass, parallel portfolio, or aggregate-position ownership inference.

One narrow venue-configuration decision remains for Futures margin type/leverage. Canonical strategies use a signed REST helper (`[S]/strategies/shared/futures_risk.py:87-90,149-220`), including S6 regime changes (`AdaptiveTrendV11_NT.py:2670-2691`), while the forked native adapter has startup/config support (`[P]/nautilus_core/nautilus_trader/adapters/binance/futures/execution.py:247-315`). Before strategy integration, prove whether the native adapter covers dynamic regime behavior. Prefer migrating it into the native adapter. If it cannot, the only permitted exception is a tightly scoped LiveNode-owned configuration client for margin/leverage with durable intent, signed readback, rate limits and exact account/instrument scope; it may never place, modify or cancel orders or become a second execution client.

### 6.6 Exchange capability matrix

| Product/mode | Pinned native capability | Project requirement | Decision/gaps |
|---|---|---|---|
| Binance USDT-M Futures, Hedge/HEDGING | Native adapter supports Futures, position mode, leverage and margin type. In Hedge mode venue `reduceOnly` is not used as in one-way mode. | S1/S3/S4/S5/S6/S8; isolated single-asset USDT, ≤3x; exact LONG/SHORT leg identity | Reuse adapter. Retain/verify exact-leg REDUCING safety, signed mode/config readback, pagination/rate budget. |
| Binance Spot, NETTING | Native Spot adapter; V3 adds wallet→position reports | S11 long-only Spot account | Reuse with explicit inventory/accounting semantics. Determine whether fork synthesis remains required after isolation and complete balance handling. |
| Binance Coin-M | Adapter support exists | No verified active requirement | Defer; do not configure by default. |
| Binance margin trading | Not supported by pinned integration | No approved requirement | Out of scope. |
| Bracket/OCO | Not supported natively in pinned Binance integration | Strategies have project-managed protective behavior | Preserve strategy-managed protection and classify it during stop/retirement; do not invent venue-native support. |
| Additional native exchange | Framework supports multiple adapters | No verified V4 launch requirement | Add by one configuration/binding/capability contract and the same qualification suite, never a second execution framework. |

Official pinned references: [execution](https://github.com/nautechsystems/nautilus_trader/blob/v1.224.0/docs/concepts/execution.md), [live trading](https://github.com/nautechsystems/nautilus_trader/blob/v1.224.0/docs/concepts/live.md), [Binance integration](https://github.com/nautechsystems/nautilus_trader/blob/v1.224.0/docs/integrations/binance.md), and [cache](https://github.com/nautechsystems/nautilus_trader/blob/v1.224.0/docs/concepts/cache.md). Current official reconciliation documentation explicitly models incomplete reports as unknown: [reconciliation](https://nautilustrader.io/docs/latest/concepts/execution/reconciliation/).

## 7. Accounting specification

### 7.1 Accounting domains and definitions

The authoritative accounting hierarchy is account/pool → immutable epoch → strategy binding → position/trade/order. Under exclusive accounts, the binding supplies account-level strategy attribution, while order/fill identities provide trade-level attribution. Legacy shared-account epochs remain immutable under their historical method.

Definitions in reporting currency USDT:

- **Gross realized PnL:** price/settlement profit before fees, rebates and funding.
- **Net realized PnL:** gross realized + signed fees/rebates + signed funding. A fee is negative; a rebate positive. Each venue economic event is recognized exactly once.
- **Unrealized PnL:** marked value less current basis/liability using a named valuation source and timestamp; never used without freshness/coverage.
- **Total PnL:** net realized + unrealized for the same scope/as-of and methodology version.
- **External cash flow:** deposits, withdrawals, universal/internal transfers and approved capital movements. It changes equity but not performance.
- **Allocated/approved capital:** policy entitlement for the binding. It is not wallet balance, equity, margin, leverage, or notional.
- **Margin:** venue collateral committed/required under the product rules.
- **Leverage:** gross notional / the complete `E_admit` admission-capital ceiling defined in section 7.2.1; not wallet growth or a multiplier stored as PnL.
- **Gross notional exposure:** sum absolute marked open position notional plus conservatively priced pending exposure-increasing notional, identity-deduplicated.
- **Cost basis:** weighted-average quote cost for initial Spot V4, including directly attributable fees valued in USDT.

### 7.2 Canonical financial roots, identity and recognition

V4 must configure exactly one canonical economic root for each fact class. A fill can be execution/attribution evidence without being a second economic root.

| Economic fact | Canonical financial root | Supporting/non-root evidence | Recognition |
|---|---|---|---|
| Futures realized PnL | signed Binance Futures income row of type `REALIZED_PNL` | trade/fill/order links attribute the root but do not re-book it | signed amount at venue effective time, once |
| Futures commission/rebate | signed Binance Futures income row of the applicable commission type | fill fee fields may cross-check/attribute only | signed amount, once; no fill-derived duplicate |
| Futures funding | signed Binance Futures income row of type `FUNDING_FEE` | funding schedule/rate is explanatory only | signed amount, once |
| Spot buy/sell and fee/rebate | unique Binance Spot trade root containing execution plus fee asset/amount | order/update events explain lifecycle only | update weighted-average inventory per fill; recognize the attached fee/rebate once |
| Deposit/withdrawal | unique venue cash-movement root | balance changes are reconciliation evidence | signed external flow, never trading PnL |
| Cross-product/account transfer | paired movement roots joined by a durable transfer group | endpoint copies and balance changes are evidence | classify under the transfer contract below; never recognize both copies as independent fleet flow |
| Unrealized PnL | no journal root: complete inventory/position plus named valuation | mark/mid/index observations | calculated versioned projection/snapshot only |
| Manual/unmatched activity | its venue root without exact strategy/order lineage | complete account evidence | `UNATTRIBUTED`/suspense; entry blocked until reviewed, never inferred from aggregate position |

The immutable source identity is the composite `(pool_id, epoch_id, source_endpoint, venue_identity)`. `venue_identity` is the venue-issued immutable ID; where an endpoint supplies no such ID, a versioned deterministic identity from documented immutable response fields is used and collisions block automation. The normalized raw payload hash, raw payload reference, request/page identity, ingestion time and venue effective time are retained. An exact key/hash replay is a no-op. The same key with a different normalized payload is a conflict that keeps settlement `UNSETTLED`; it is never an update-in-place. Corrections create a new root with explicit original-root lineage and deterministic reversal/reclassification disposition.

Overlap and ordering examples are acceptance contracts:

- the same income row returned on adjacent pages or repeated overlap queries creates one root;
- the same composite identity with a changed amount or asset is a blocking source conflict;
- a later-ingested event with an earlier effective time is retained in ingestion chronology and projected deterministically by the versioned effective-time rule;
- a Futures fill plus its linked income row produces one economic amount from the income root, while the fill supplies order/strategy attribution;
- a retry after partial batch journaling appends only missing roots; balanced postings within each root remain atomic.

Never infer order/fill ownership solely from aggregate exchange positions. Never recognize a fee/funding event once through the venue journal and again through fill-derived arithmetic. Corrections append compensating/reclassification events referencing the original root; history is not edited.

Transfer classification is scope-dependent and explicit:

| Transfer class | Required identity/sides | Performance treatment |
|---|---|---|
| User deposit/withdrawal | one venue root plus address/transaction/status evidence where available | signed external flow for the account and fleet |
| Spot↔Futures or product transfer within one accounting pool | debit and credit roots share `transfer_group_id`, asset, amount and bounded time; both sides must be complete | zero consolidated-pool flow; retain both account/product postings |
| Transfer between two V4 accounts/pools under one fleet | two roots share a reviewed group identity | external flow at each account/pool; zero only in a fleet-consolidated projection after both sides match |
| Treasury movement to/from outside the V4 fleet | one classified root and approved treasury window | signed external flow |
| Missing, duplicate or unmatched side | suspense with evidence references | performance/drawdown unavailable for affected scope; no time-based auto-match |

Valuation/conversion follows a versioned hierarchy: exact venue transaction conversion if supplied; otherwise a same-venue direct asset/USDT mark or midpoint at the economic event timestamp; otherwise an approved triangulation with every leg/source/time recorded. No current price is substituted for a historical conversion without an explicit estimated methodology flag. Missing or stale conversion leaves the amount in native currency and the USDT aggregate unknown.

Spot weighted-average basis applies per fill and asset:

- a quote-asset acquisition fee increases quote basis; a quote-asset disposal fee reduces net proceeds;
- a base-asset fee on acquisition reduces net units received while quote cost remains basis; a base-asset fee on disposal increases total inventory units released and the corresponding basis release;
- a third-asset fee/rebate is converted at the event timestamp and capitalized for an acquisition or deducted/added for a disposal exactly once;
- rebates reverse the corresponding treatment; partial fills update basis independently and deterministically;
- missing conversion, insufficient inventory or ambiguous fee asset leaves the affected USDT basis/PnL unknown in suspense rather than using zero/current price.

For example, buying 1 base unit for 100 USDT with a 0.01-base fee yields 0.99 units with 100 USDT basis (101.010101… per net unit). A separate third-asset buy fee worth 1 USDT would make basis 101; if that historical conversion is unavailable, basis and dependent PnL remain unknown.

The projection hierarchy is:

- **account:** signed wallet/equity, external flows, net/gross realized, unrealized, total performance, margin and exposure;
- **strategy:** the exclusive binding's exact orders/fills/fees/funding and cash-flow policy; manual/unattributed activity shown separately;
- **position:** instrument/side/position ID, opened/closed quantities, weighted basis/average prices, marked exposure, realized/unrealized and allocated fees/funding;
- **trade/fill:** exact client/venue order and trade IDs, quantity/price, gross realization, fee/rebate and source event;
- **order:** intent/admission/submit/update/cancel/fill lifecycle and leaves quantity, not a PnL source by itself.

Account, API, export and dashboard values are built from these same versioned projections; no consumer implements its own formula.

### 7.2.1 Admission-capital and exposure policy

Admission consumes one immutable evidence generation and one exact policy revision/hash. Let `C_raw` be the signed append-only capital-entitlement state beginning at the frozen approved base (`400 USDT` for the first canary). Newly final negative economics reduce it immediately. Positive economics enter `pending_positive` while automatic positive compounding is disabled; marked equity, wallet growth or a deposit cannot silently raise entitlement. Corrections reverse the recorded original disposition. Only a separately approved finality/compounding revision may move eligible positive amounts from pending into deployable capital.

```text
C_policy = max(0, min(hard_capital_maximum, C_raw))
U = signed unrealized PnL from the same complete valuation generation
E_policy = max(0, C_policy + min(U, 0))

E_collateral = normalized signed usable-collateral ceiling after liabilities,
               existing margin, holds/reservations, ineligible assets and suspense
E_admit = min(E_policy, E_collateral)

G = sum(abs(marked open-position notional))
    + sum(conservatively priced pending exposure-increasing notional),
      deduplicated by native/client order identity

require G_after <= min(hard_gross_maximum, leverage_maximum * E_admit)
```

The collateral mapping declares whether each venue field already contains unrealized PnL; `U` is applied exactly once, never both inside `E_collateral` and as a second haircut. Unknown treasury movement, missing asset conversion, stale collateral, source conflict or incomplete pending-order coverage makes `E_collateral` unknown and denies exposure increases. Valid exits/reductions do not increase `G` but still pass native RiskEngine/order constraints. Every decision stores binding, policy/config revision and hash, capital checkpoint, source/evidence/valuation generations, open and pending identities, prices, quantities, rounding metadata and resulting ceilings so the exact decision can be reproduced.

### 7.3 Reconciliation identities

For Futures over a complete interval:

```text
net_realized = gross_realized + commissions_and_rebates + funding
expected_wallet_t = opening_wallet + net_realized + external_cash_flows
equity_t = wallet_t + unrealized_t
delta_equity = net_realized + delta_unrealized + external_cash_flows
performance_change = delta_equity - external_cash_flows
```

For Spot:

```text
remaining_basis = prior_basis + buy_cost + capitalized_buy_fees - basis_released_on_sells
gross_realized_sell = sell_proceeds - basis_released
net_realized = gross_realized_sell - sell_fees + rebates
unrealized = marked_remaining_inventory - remaining_basis
equity = quote_cash + sum(marked_inventory) + other valued assets - liabilities
```

Every equation carries scope, as-of interval, price source, source coverage, method version, and currency. Incomplete inventory, pagination, price, or conversion makes the affected result unknown.

### 7.4 Worked examples

**Futures account.** Opening wallet is 400 USDT. During the interval, gross realized PnL is +10, commission is −1, funding is −0.5, a user deposit is +100, and unrealized PnL rises by +2.

```text
net realized performance = 10 - 1 - 0.5 = 8.5
expected wallet          = 400 + 8.5 + 100 = 508.5
ending equity            = 508.5 + 2 = 510.5
equity change            = 110.5
performance change       = 110.5 - 100 = 10.5
```

The deposit is visible in equity/capital-flow reporting but never as PnL.

**Spot inventory.** Buy 2 units at 10 USDT and pay a 1 USDT fee: basis is 21, or 10.5/unit. Sell 1 unit at 15 and pay 0.2 USDT fee.

```text
gross realized = 15 - 10.5 = 4.5
net realized   = 4.5 - 0.2 = 4.3
remaining basis = 10.5
mark remaining unit at 12 => unrealized = 1.5
total performance = 4.3 + 1.5 = 5.8
```

### 7.5 Precision and tolerances

| Value/comparison | Representation and rounding | Precision source | Tolerance / as-of rule |
|---|---|---|---|
| Source identity, payload hash, command/order/trade IDs, posting conservation | exact bytes/normalized canonical form; no numeric rounding | endpoint/schema and identity-method version | zero; a conflict blocks |
| Stored money/quantity/rate | venue decimal string parsed to Decimal; `NUMERIC(38,18)` where representable; no binary float | raw source plus schema revision | zero at ingest; unrepresentable value blocks rather than truncates |
| Order price/quantity | native Nautilus instrument/order factory and side/order-type rules; no generic UI rounding | exact instrument-definition revision/hash and venue filters | native validation; tick/step rounding direction is explicit and test-covered |
| Journal calculation | full Decimal intermediate precision; round only at contract boundary using versioned `ROUND_HALF_EVEN` unless venue rule requires another named mode | accounting-method version | postings balance exactly in each native asset before reporting conversion |
| Native-asset balance/position comparison | compare base, quote and third assets separately before conversion | venue-reported asset quantum/contract size from same generation | per-asset rule, never a generic percentage; unknown quantum blocks |
| USDT reconciliation/report conversion | event/as-of conversion hierarchy in section 7.2 | conversion source, legs, timestamps and method version | current `0.001 USDT` is a **provisional compatibility threshold**, not an accepted universal tolerance; final bound is max(source quantum, proven conversion-rounding bound) |
| Quantity report comparison | exact unless the native report contract documents an increment allowance | instrument quantity increment and report semantics | at most one increment only for that named contract |

Every comparison uses the same account scope, evidence generation and valuation as-of bracket. A fresh value is not compared to a stale value without labeling the result unavailable. UI formatting never changes stored/calculated values. Missing or incomplete evidence has no tolerance and blocks dependent correction, settlement or promotion.

### 7.6 Drawdown and performance

Use marked equity and split the return chain at every classified external-flow boundary. For boundary `i`, `E_i^-` is marked equity immediately before the flow, signed `F_i` is positive for a deposit and negative for a withdrawal, and `E_i^+ = E_i^- + F_i` is equity immediately after. The next subperiod begins at `E_i^+`:

```text
r_i = E_i^- / E_(i-1)^+ - 1
performance_index_i = performance_index_(i-1) * (1 + r_i)
high_water_index_i = max(high_water_index_(i-1), performance_index_i)
drawdown_pct_i = performance_index_i / high_water_index_i - 1

adjusted_equity_i = epoch_reference_equity * performance_index_i
high_water_adjusted_equity_i = epoch_reference_equity * high_water_index_i
drawdown_amount_i = adjusted_equity_i - high_water_adjusted_equity_i
```

`epoch_reference_equity` is the first positive, complete marked-equity anchor and is immutable for that methodology epoch. If a subperiod begins at zero/negative equity, or equity crosses zero, percentage return/drawdown is unavailable after recording a 100% capital-loss breach; a reviewed new positive epoch is required rather than manufacturing recovery through a deposit. Fees and funding are performance. User deposits/withdrawals are external flows. A matched transfer within the reported consolidated scope is zero; it is external to each constituent account until both sides match. Unclassified/unmatched flow makes the affected chain unavailable and blocks entries—it does not itself create a loss breach. Strategy daily-kill baselines remain separate risk controls.

Worked boundaries:

- `400 → 380`, then deposit `+100` to `480`, then `480 → 456`: returns are `−5%` and `−5%`; index `0.9025`, drawdown `−9.75%`, adjusted-equity drawdown `−39 USDT` from a 400 reference.
- `400 → 440`, withdraw `40` to `400`, then `400 → 360`: returns are `+10%` then `−10%`; index `0.99`, high-water `1.10`, current drawdown `−10%` from the high-water (while cumulative return is `−1%`).
- `10 → 0/negative`: record the capital-loss breach and make later percentage drawdown unavailable. A later deposit is a flow, not performance recovery, until a reviewed new epoch begins.

### 7.7 Snapshots, retention, reconstruction and exports

- Persist all immutable source facts, journal events/postings/corrections, commands, lifecycle/recovery/audit facts and methodology versions indefinitely or for the legally approved system life.
- Do not persist every intermediate uPnL calculation. Proposed valuation snapshots: 60 seconds plus fills, funding, cash movement, lifecycle transition and reconciliation events; roll up according to the provisional retention in section 5.2.
- One ingest transaction writes a source batch plus its watermark/conflict hashes. Journal appends are independently idempotent. A coordinator cycle may crash between phases; replay must rebuild the same projection without double recognition.
- Database migrations are forward, transactional where PostgreSQL permits, privilege-tested, and rehearsed from both a fresh database and a copy of the prior schema. Destructive/downgrade paths require separate authority and must refuse if authoritative V4 rows would be lost.
- Backups include database, configuration/fleet lock, migration metadata, and required native cache state. Restore tests prove financial reconstruction, command ambiguity handling, and execution-authority fencing before any trading readiness.
- Provide versioned CSV/JSON/Parquet exports for account, strategy, position, trade, order, execution, source event, journal and audit scopes. Export fields include source IDs, method version, currency, timestamps and coverage; exports do not recalculate independently.

### 7.8 Financial journal and operational audit inventory

Not every operational event is a double-entry posting, but every consequential fact is immutable and replayable.

| Event class | Durable record and transaction boundary | Deduplication/replay |
|---|---|---|
| Strategy registration/config/deployment/lifecycle | deployment/lifecycle revision plus audit row atomically | request/revision ID and content hash |
| Order intent/admission/submission/update/cancel | command/intent/hold transition atomically before dispatch where required; native execution event after observation | command ID, client order ID, native event ID/sequence and venue order ID |
| Execution/partial fill | raw execution fact plus its source identity; financial event/postings in one protected journal transaction | venue trade/execution ID scoped to account/instrument; exact replay payload conflict |
| Position opened/changed/closed | native event fact and rebuildable projection | native event ID plus PositionId; never a second mutable position authority |
| Fee/rebate/funding/cash movement | raw venue source plus one balanced journal root/postings transaction | venue source ID/type/account/epoch; correction lineage |
| Reconciliation/evidence generation | immutable endpoint/page coverage, comparison and result | generation/run ID and evidence hash; identical evidence is no-op |
| Recovery/manual intervention | authorized command and audit persisted before any exchange mutation; ack/uncertain/verify append as observed | stable recovery command/request/client order IDs across retry/restart |
| Accounting correction/reclassification | compensating/reclassification root plus postings atomically | original root + correction request ID; originals immutable |
| Configuration/security/access change | immutable config/role/credential-reference revision and actor audit | request ID, prior/new hashes; no secret material |

There is deliberately no atomic transaction spanning PostgreSQL and Binance. Crash consistency comes from persisting intent before consequential dispatch, stable external identities, monotonic local transitions, and post-crash reconciliation before retry.

### 7.9 Crash/replay contract

| Crash boundary | Durable fact after restart | Required recovery; prohibited shortcut |
|---|---|---|
| Venue snapshot fetched before source batch commits | no durable batch authority | refetch with overlap; do not advance watermark from memory |
| Source batch commits before journal roots | immutable roots/watermark exist | journal missing roots idempotently from source; do not refetch-and-double-book |
| Root `N` of batch `M` journals before crash | each completed root/postings transaction is atomic; remaining roots absent | replay the batch and append only absent identities |
| Reconciliation passes before authority revision commits | evidence exists but no new running authority | remain entry-blocked; re-evaluate against fresh/current generation |
| Admission hold reaches dispatch-pending before venue call | budget is reserved; send outcome may be provably not-started or uncertain depending on durable dispatch marker | if not provably unsent, query the same client order ID; never create a new order identity |
| Venue dispatch occurs before ACK is recorded | durable intent/hold, uncertain venue outcome | query orders/fills by stable identity; no blind retry |
| Venue ACK arrives before local observed/submitted record | venue may have accepted order | ingest/reconcile native report/event; the hold does not invent order status |
| Recovery authorization commits before dispatch | durable command, no verified venue effect | owner reacquires by CAS/lease and proves send state; expiry never implies not-sent |
| Recovery dispatch occurs before ACK/transition commits | command outcome uncertain | same command/client identity and fresh evidence; no opposite/duplicate action |

### 7.10 Schema adoption and migration inventory

Before any V4 DDL is proposed, `V4-1.2` must inventory every database object and delivery mechanism: Alembic revisions 011–018, all `postgres/init` objects including SQL 57/58, candidate revision 019, protected functions/triggers/views/indexes/sequences/extensions, ownership/privileges and application expectations. The inventory records object checksum, creating source, dependency/order, current canonical owner, target Alembic revision and retain/adopt/replace disposition.

The adoption plan then defines: read-only database preflight and identity; restored-copy rehearsal; baseline/stamp rules; deterministic apply order and locks; privilege tests; fresh-install and every supported prior-head upgrade; expected target head/checksums; application compatibility window; backup/restore proof; and downgrade/destructive refusal when authoritative rows would be lost. A source file or successful fresh install is not evidence that a production schema received it.

## 8. Strategy lifecycle and controls

### 8.1 Lifecycle commands

| Command | Proposed exact effect | Pending/protective/open positions | Durable outcome |
|---|---|---|---|
| register/deploy | validate immutable config, binding, dependencies, data, risk, adapter and source lock; create no exposure | none; fails closed | validated revision or actionable failure |
| enable | allow a later start; does not start process or trade | unchanged | desired enabled flag revision |
| disable | prohibit new start/entry and future automatic activation | preserves positions/protection; cancellation only via explicit policy | desired disabled revision |
| start | start process in ATTESTING/REDUCING, reconcile, then request RUNNING CAS | no entry until authority complete | command receipt + attestation + final state |
| pause entries | block new exposure-increasing orders | default preserves pending entries and all exits/protection for V3 compatibility; optional cancel-pending variant requires approval | durable operator pause; restart/recovery cannot clear it |
| resume | request RUNNING; does not bypass reconciliation, risk stop or disabled state | no change until CAS succeeds | success only on new authority revision |
| stop | graceful process stop after durable non-running state | **never flatten by implication**; strategy-managed protective orders require exits-only node or verified replacement | desired stopped state + supervisor receipt |
| restart | stop/start process without changing desired state | no implicit cancel/flatten/resume | same desired-state generation retained |
| reduce/flatten | explicit consequential recovery/emergency goal | cancels increases, preserves valid protection, submits exact reductions | REDUCING until verified flat/orderless or escalated |
| reset risk stop | explicit authorized transition after cause/evidence checks | does not itself resume | new risk revision; separate resume required |

The pending-entry behavior of pause is an unresolved policy choice. The recommendation is a compatibility-preserving `pause_entries(cancel_pending=false)` plus an explicit `pause_and_cancel_entries` command, not a silent semantic change.

### 8.2 Health/dependencies/runtime changes

Each strategy declares the exact executable class/path and config path/hash, configuration schema/version, instruments/universe selector, bar/quote/mark/funding subscriptions, warm-up window, helper services, OMS/account mode, risk limits, native execution client, message-bus/Actor/lifecycle-command transport and persistence/cache topology. Registration validates these declarations against actual adapter/data availability. Runtime changes are allow-listed and versioned; signal/sizing/risk parameters that change behavior require a new deployment revision and replay/simulation evidence. Credentials, account identity, OMS mode, position mode, margin type, settlement currency and strategy code are never hot-edited. S1 onboarding must choose and test V1C or V1.2 explicitly; “S1” alone is not a deployable binding.

Strategy-specific positions/orders/executions/history/performance are projected from exact binding/order/fill identities. Manual/unattributed activity is visible as a discrepancy and cannot be reassigned by editing history; an authorized compensating/reclassification event records who, why, evidence, and before/after.

## 9. Reconciliation and controlled recovery

### 9.1 State machine

```mermaid
stateDiagram-v2
    [*] --> Detected
    Detected --> Restricted
    Restricted --> EvidenceCollecting
    EvidenceCollecting --> Escalated: incomplete / ambiguous
    EvidenceCollecting --> Proposed: complete evidence
    Proposed --> NoOpVerified: desired postcondition already true
    Proposed --> Validated: policy + risk + ownership pass
    Proposed --> Rejected: policy / risk / authorization denies
    Validated --> Authorized: approved command persisted
    Validated --> EvidenceCollecting: evidence stale / generation changed
    Authorized --> Expired: dispatch deadline passes
    Authorized --> Dispatched: owning LiveNode only
    Dispatched --> Acknowledged
    Dispatched --> Failed: definitive venue rejection
    Dispatched --> Uncertain: timeout / crash / ambiguous ACK
    Uncertain --> EvidenceCollecting: same command identity
    Acknowledged --> Verified
    Acknowledged --> Failed: definitive failed postcondition
    Verified --> EvidenceCollecting: verification becomes stale before lifecycle CAS
    Verified --> LifecycleEvaluated
    LifecycleEvaluated --> Completed: desired state and all gates permit
    LifecycleEvaluated --> Restricted: remain paused / disabled / risk-stopped
    NoOpVerified --> LifecycleEvaluated
    Completed --> [*]
    Rejected --> [*]
    Failed --> [*]
    Expired --> [*]
    Escalated --> [*]
```

### 9.2 Discrepancy classes and action boundary

- Missing/unexpected orders; missing/duplicate/out-of-order executions; partial fills; cancel/fill races.
- Position quantity/side/mode mismatch; stale or absent reports; manual/external activity.
- Incomplete journal or attribution; duplicate source identity; source/wallet publication lag.
- Disconnect/restart; crash between durable intent and dispatch, dispatch and ACK, or ACK and journal/update.

Observation and internal repair are not exchange mutation. Native reconciliation may synthesize internal events only from complete authoritative reports. A missing item in an incomplete query remains unknown. Creating/canceling/closing at the venue requires a persisted `RecoveryCommand`, complete evidence, explicit policy, risk/order validation, requester/approver identity where required, and the owning LiveNode.

### 9.3 Evidence completeness

A venue generation records account scope, product/modes, requested instruments, open standard/algo orders, order history window, fill/trade history, both Hedge legs, balances/margin/liabilities, endpoint pages, server-time bracket, query failures, rate-limit headers, and hashes/counts. Pagination must terminate successfully for every required endpoint. A crossed account/mode/time generation, stale snapshot, timeout, partial page, or unsupported query is `INCOMPLETE`, never empty.

Observation windows are derived from the oldest nonterminal command/order/position plus a safety overlap and venue retention limits. If required history predates the available window, automated correction is blocked and escalated. A successful reconciliation establishes readiness only; it does not change desired lifecycle.

### 9.4 Idempotency, ambiguity and postconditions

- One durable command ID and stable client order ID survive retries/restarts.
- Every state transition is an expected-version CAS storing actor/owner, prior/new state, evidence generation, reason and timestamps. A single scoped owner lease coordinates dispatch; expiry permits reviewed handoff but never proves an action was not sent. Handoff retains command/client identities and evidence lineage.
- Read retries are bounded exponential backoff with jitter and request-weight budgets.
- Exchange writes are not blindly retried after timeout. The same identity is queried against venue orders/fills first; unresolved outcome remains `UNKNOWN_SUBMISSION`/`UNCERTAIN`.
- Partial fills retain the hold/recovery goal for leaves quantity. Cancel/fill races accept venue fill truth and re-evaluate remaining goal; they never reverse exposure to match stale intent.
- Duplicate/out-of-order events are source-ID/idempotency constrained and projected by event/venue time rules without editing roots.
- Postcondition verification uses a fresh complete generation and native cache/portfolio tie. Acknowledgement or HTTP 2xx is not success.
- Operator pauses, disabled state, terminal kill latch and risk stops survive recovery/restart. Only their explicit authorized transitions clear them.
- Ambiguous discrepancies escalate. V4 never opens, reverses, or closes exposure merely to make the venue match stale strategy intent.

`NoOpVerified` means a fresh complete generation proves the requested postcondition already holds; it is distinct from rejection/failure. `Rejected`, `Failed`, `Expired`, `Escalated` and `Completed` are terminal revisions. A new attempt uses a new command linked to the prior command; it does not rewrite or resurrect it.

### 9.5 Durable settlement episodes

Settlement is a versioned authority state, not a transient boolean. Every affected account/pool/epoch scope has an immutable `settlement_episode_id` and monotonic revisions:

- `UNSETTLED`: default after a new source watermark, discrepancy, conflict, incomplete page, unknown transfer or stale evidence; exposure increases are denied;
- `VERIFYING`: one active observer/coordinator lease is evaluating a named complete evidence generation and journal boundary;
- `SETTLED`: all versioned identities and tolerances pass for the exact source watermark/evidence/valuation generations with no newer blocking fact;
- `BLOCKED`: automation cannot settle because of conflict, unavailable history, unsupported coverage, repeated failure or escalation deadline; reviewed new evidence opens a new `UNSETTLED` revision.

Each transition is CAS-protected and records scope, expected/prior revision, owner/lease ID and expiry, source watermark, evidence/valuation generation IDs, method/config hashes, comparisons, unknowns, reason and actor. Lease expiry changes ownership eligibility only; it never advances settlement. Time/age may raise severity or move `UNSETTLED` to `BLOCKED`, but never manufactures completeness or `SETTLED`. Entry admission requires the current exact generation to be `SETTLED`, within its approved freshness window, with no newer source fact and all independent lifecycle/risk/authority gates passing.

## 10. Data and strategy onboarding

Reuse V3 selectors, indicators, calculators, filters, risk controls, market-data updater, PostgreSQL warm-up paths and Nautilus catalog helpers where verified. Do not infer dependencies from arbitrary strategy bytecode/source.

The onboarding contract is:

1. validate the exact strategy variant/class/path, versioned configuration path/hash and immutable source tree;
2. resolve explicit declared instruments/universe selector and product/account mode;
3. validate native instrument definitions, precision/limits and mappings;
4. provision declared live subscriptions and historical warm-up ranges;
5. detect missing/duplicate/out-of-order bars, gaps, stale data and unsupported history;
6. backfill with resumable cursors/checksums and interruption recovery;
7. validate helper/risk/native execution, message-bus/Actor, lifecycle-command and persistence/cache dependencies and registration;
8. run signal/sizing/exit golden tests plus simulation/paper qualification;
9. activate only after binding, data, risk, reconciliation and lifecycle gates pass.

Data retention is product/timeframe/strategy dependent and versioned. Availability monitors distinguish source unavailable, stale, incomplete and corrupt. A strategy that needs unavailable warm-up blocks entry rather than silently starting cold.

## 11. Dashboard and operational UX

The existing React/FastAPI application is adapted first. Pages and server-side projections cover:

- overview: account equity, net realized/unrealized/total PnL, external flows, exposure, active strategies, health/reconciliation/alerts;
- strategy list/management and individual strategy details;
- positions, pending orders, order history and executions/partial fills;
- reconciliation/recovery queue with evidence completeness and command lifecycle;
- analytics: equity/PnL history, daily/cumulative return, strategy comparison, cash-flow-adjusted drawdown, exposure and trade statistics;
- journal/source events/corrections and exports;
- exchanges/accounts/modes/rate limits/credentials-reference health;
- data subscriptions, warm-up, gaps/backfill and freshness;
- system/deployment/configuration/build/schema/backup state.

Every metric includes definition/methodology version, scope, currency, valuation source/time, calculation time, source coverage and freshness. UI states are explicit: loading, fresh, stale, unknown/incomplete, error and unavailable. Controls show queued, claimed, dispatched, uncertain, verified or failed—not fabricated immediate success. Accounting is never calculated in JavaScript.

Any Phase 6 UI implementation/review must follow the repository Playwright screenshot protocol: screenshots after all actions and before/after clicks, error frame on failure, stored under `tmp/screenshots/<flow-class>/<flow-name>/NNN_<label>.png`, with reference drift recorded.

## 12. Infrastructure, security and operations

### 12.1 Foundation

- Single-host Docker Compose initially, with immutable digest-pinned images and explicit profiles for disposable development, simulation, demo/paper and live.
- No live credentials in development/simulation. Network/exchange access is deny-by-default for unit/simulation tests.
- Versioned configuration schema and fleet lock; secrets are mounted references, never source/env reports/log values.
- Postgres persistent storage, native cache persistence only where verified, readiness dependencies, restart policy that cannot change desired state, structured JSON logs and trace/correlation IDs.
- Liveness, service readiness and trading readiness are distinct. A healthy HTTP process is not evidence that trading is authorized.
- pgBackRest or proven equivalent with encrypted/off-host copy, checksummed restore drill and documented RPO/RTO evidence.

### 12.2 Security model

This is the **proposed V4 target**, not current V3 behavior. The verified V3 baseline has one `admin` JWT subject, returns tokens to JavaScript, makes Secure cookies configuration-dependent and grants a broad manager operations credential (`[P]/nui/manager/routers/auth.py:80-141`; `[P]/nui/manager/auth.py:169-172`).

Proposed roles:

- `viewer`: read projections/exports;
- `operator`: pause/resume/start/stop within assigned scope;
- `risk_admin`: risk reset, reduce/flatten and recovery approval;
- `deployer`: deployment/config/image revisions;
- `accounting_admin`: reviewed corrections/reset/epoch operations;
- `security_admin`: users/roles/credential references.

Live cutover, credential rotation, destructive migration, accounting reset and ambiguous exchange-changing recovery require a consequential-action policy; two-person approval is recommended where two trusted principals exist, otherwise explicit re-authentication plus immutable reason/evidence. Trading keys are account-specific, IP-restricted where available, and have no transfer/withdraw permission. Manager, UI, accounting and Telegram do not hold trade keys.

Browser auth uses Secure, HttpOnly, SameSite cookies behind mandatory TLS; access/refresh tokens are not returned to or stored by JavaScript. CSRF, rate limiting, session revocation, short lifetimes and audit remain. Database roles are component-specific and non-superuser; protected accounting/recovery functions use minimal SECURITY DEFINER privileges with fixed search paths.

### 12.3 Fleet-lock trust contract

The proposed human-edited YAML is parsed with duplicate-key/alias rejection and serialized to RFC 8785 canonical JSON before SHA-256 hashing/signing. It pins normalized remote URL, commit and tree—not a mutable branch name—plus exact strategy executable/config hashes, core patchset, lockfiles, migration head/compatibility, config hashes and OCI digest/SBOM/attestation identities. Verification checks the actual object/tree and remote URL; it does not equate a local ref name with provenance.

Runtime paths allow no local tracked/untracked dirt by default. Any development-only exception is an explicit path/hash allow-list and makes the result ineligible for release. Image verification uses immutable `sha256:` digests and an allow-listed attestation signer/predicate; a development image may be explicitly `not_built`, but then release mode fails. Lock update authority belongs to the designated deployer plus the repository-required reviewer; until those identities and protected-branch/signature trust roots are configured and verified, the lock is development evidence only and cannot authorize release.

The proposed verifier has stable exit classes: `0` pass; `2` schema/canonicalization; `3` source/remote/dirt; `4` core patch; `5` config/migration; `6` image/SBOM/attestation; `7` unavailable I/O/evidence. It never prints secret values. M2A tests each class with fixtures and tampering; Phase 7 additionally proves the real signer/protected-branch and OCI trust roots.

### 12.4 GitHub source topology, branches and drift control

The already-approved source topology remains the smallest safe choice:

| Option | Result | Decision |
|---|---|---|
| Existing platform repo + separate strategy repo + immutable release manifest | Preserves both histories and current deployment conventions; requires a controlled cross-private-repository read during release build | **Recommended and approved architecture** |
| New V4 repository | Cleaner name, but loses/duplicates lineage, complicates V3 forward ports and creates another authority surface | Rejected unless a later material-scope decision changes it |
| Monorepo or committed/submodule strategy copy | One checkout, but an unrelated repository migration/private-auth burden and a new opportunity for copied-source drift | Rejected for V4 foundation |

`neelmusic11/Nautilus_Trader_V3` remains the platform integration repository. It is not renamed during development or before cutover because V3 must remain an operational reference/fallback and existing automation/links would move. `neelmusic11/Nautilus_Strategies` remains the strategy authority. A V4 release consumes neither repository by mutable branch: the release manifest binds both full commits and trees plus selected strategy executable/config hashes.

Proposed branch/ref model, requiring separate GitHub-administration approval before enforcement:

- `main`: current accepted integration line; it becomes the V4 release source only after the reviewed V4 merge. No direct pushes.
- `codex/nt-v4-<task>`: one bounded V4 task branch/worktree, including the approved proposed first branch `codex/nt-v4-foundation`. One coordinating Git writer; no branch rewriting or force push.
- `maintenance/v3`: created from the last accepted V3 commit immediately before the first V4 integration changes `main`; only V3 fixes and V3 release preparation enter it.
- `fix/v3-<issue>` and `fix/v4-<issue>`: short-lived fix branches against the corresponding protected base.
- `release/v4.<major>.<minor>`: optional, short-lived stabilization branch only when an RC needs more than one reviewed fix; it is never a long-lived development fork.
- immutable annotated release tags: `v3.<minor>.<patch>` for V3 maintenance and SemVer `v4.0.0-alpha.N`, `v4.0.0-rc.N`, `v4.0.0` for V4. No tag is moved, reused or force-pushed.

Before the first production-eligible merge, both repositories require private-repository protection/rulesets: PR-only updates, one independent approval, stale-approval dismissal, resolved conversations, current required checks, no force push/deletion, and administrator inclusion. Protect `main`, `maintenance/v3`, `release/v4.*` and `v[34].*` tags. Enable immutable GitHub Releases. Platform CODEOWNERS must cover engine/risk/execution, accounting/migrations, workflows/deployment and manager/API/UI; strategy CODEOWNERS must cover shared helpers, each strategy and release bindings. The exact independent reviewer is not evidenced by repository permissions and must be named before enabling the one-review rule.

Actions security is part of the release boundary, not optional polish:

- repository default `GITHUB_TOKEN` permission becomes `read`; each job declares the minimum write permission it needs;
- all external Actions/reusable workflows use a reviewed workflow dependency lockfile or full 40-character commit SHA; repository policy enforces it;
- checkout uses `persist-credentials: false`; untrusted PR jobs receive no release/cross-repository secret;
- no `pull_request_target` path builds or publishes code;
- release jobs run only from protected refs, use concurrency keyed by release tag, and use a protected `release` environment/reviewer;
- the strategy private checkout uses a short-lived read-only GitHub App installation token restricted to `Nautilus_Strategies:contents=read`. A fine-grained read-only PAT is a temporary fallback only, must be environment-scoped/rotated, and never persists in Git config or artifacts;
- immutable release/tag settings and rulesets are exported to non-secret audit evidence after every change.

V3-to-V4 fix flow is exact: fix the operational owner first; record the V3 commit, requirement/risk IDs and behavior impact; open a separate V4 forward-port PR with trailer `V3-Source-Commit: <full-sha>`; reimplement rather than cherry-pick when architecture differs; run affected V4 parity/financial/recovery tests; and mark `ported`, `not-applicable` or `deferred-with-owner` in the change ledger. A V3 fix never enters V4 merely because the files look similar.

### 12.5 What Git stores and what a release stores

Git stores all reproducible inputs and no opaque deployment payloads:

- application, strategy and vendored-core source; Dockerfiles/Compose; migrations; schemas; lockfiles; patch register; tests; installer/upgrade/rollback code; SBOM-generation configuration; documentation and non-secret configuration examples;
- `.gitignore` continues to exclude `runner/wheelhouse`, `dist`, OCI archives, databases, secrets, logs, caches and generated release bundles;
- wheels, image archives and release tarballs are never committed directly and Git LFS is not introduced.

One generated, canonical `release-manifest.json` is the product identity. Its schema and verifier are source-controlled at proposed paths `schemas/v4/release-manifest.schema.json` and `scripts/v4/verify-release-manifest.py`; each concrete manifest is attached to its GitHub Release. It binds at minimum:

- manifest schema/methodology version, V4 SemVer, channel and creation timestamp;
- platform remote, full commit/tree and source archive hash;
- strategy remote, full commit/tree, selected variant/class/path/config and exact file hashes;
- upstream Nautilus tag/commit, project patch-register hash, Cargo/Python/toolchain/build-material hashes and custom wheel version/hash/tags;
- every OCI repository, architecture manifest and content digest; base-image digests; runtime UID; SBOM name/hash and provenance/signature identity;
- exact Compose/config schema/deployment-bundle hashes, migration head and supported upgrade/downgrade-refusal range;
- required host OS/architecture, installer version/hash, minimum disk preflight, external secret/config inputs and their schemas (never their values);
- CI workflow commit, run IDs/URLs and qualification evidence; source RC for stable promotion; release approver/signature identity; and supported predecessor/rollback release IDs.

The existing patched Nautilus wheel builder is reused, but custom bytes need an unambiguous package identity. The proposed PEP 440 version is `1.224.0+ntv4.p<12-hex-patchset>` while the manifest carries the full patchset SHA-256. This avoids different custom wheels sharing the same `nautilus_trader==1.224.0` metadata/cache identity. Changing the build-time package version requires a separately approved packaging task and tests; it does not change engine behavior.

V4 release assets use deterministic names:

- `nautilus_trader-<custom-version>-cp312-cp312-manylinux_2_36_x86_64.whl`;
- `nautilus_trader-<custom-version>-cp312-cp312-manylinux_2_36_aarch64.whl`;
- `nautilus_trader-<custom-version>-cp312-cp312-win_amd64.whl` (developer/validation artifact, not a production host package);
- `nt-v4-<version>-online-linux-{amd64|arm64}.tar.gz` containing installer, digest-pinned Compose/config examples, manifest, checksums, signature/public verification material and SBOMs;
- optional `nt-v4-<version>-offline-linux-<arch>-<component>-partNN.tar.zst` OCI archives, each below 1,900,000,000 bytes, plus an index/checksum manifest;
- `release-manifest.json`, `release-manifest.sig`, `SHA256SUMS`, `*.spdx.json`, release notes and migration/compatibility report.

GHCR holds new `nt-v4-*` images separately from V3. The minimal runtime set reuses current logical services, but every release-required service must be present in the image matrix. A single immutable `nt-v4-runner` image contains the compiled Nautilus wheel, exact platform SDK and exact locked strategy tree/configs; strategy containers select the declared entry point but do not bind-mount product source. Environment-specific non-secret bindings remain hashed deployment config; secrets remain external file/secret references. Release Compose uses only `image@sha256:<digest>`, never `latest`, `stable`, `develop`, a branch tag or a host source path.

The cross-repository image input is deterministic and deny-by-default. Proposed `scripts/v4/assemble-release-context.py` creates no committed copy or submodule. In an isolated hosted job it:

1. checks out the platform at the protected release commit under `$RUNNER_TEMP/ntv4-src/platform` and the strategy repository at the manifest full commit under `$RUNNER_TEMP/ntv4-src/strategy`, with credentials disabled after fetch;
2. verifies remote URL, `HEAD`, `HEAD^{tree}`, clean status and manifest-selected strategy/config hashes before copying anything;
3. uses `git archive <full-sha> -- <allow-listed-paths>` so untracked files, `.git`, local configuration and secrets cannot enter the context;
4. includes only the reviewed platform runtime allow-list (`runner` release Docker inputs, `nui/sdk`, required `ops/instrument_provider` runtime client, digest-pinned deployment inputs and generated manifest) and the reviewed strategy runtime allow-list (`strategies/run.py`, `strategies/shared`, the selected strategy directory/config and only declared Python support modules). Tests, research, archives and unrelated strategies are excluded unless a reviewed manifest declaration requires them;
5. rejects symlinks escaping the context, path traversal, device files, duplicate/case-colliding paths, unexpected executable bits, missing declared imports and every file not in the allow-list; normalizes archive timestamps/ownership/modes where the format permits; and writes a sorted SHA-256 inventory;
6. assembles `$RUNNER_TEMP/ntv4-release-context/<manifest-source-hash>/` with fixed destinations `/app/strategies`, `/app/sdk` and `/app/ops`, then records the context inventory/hash in the manifest and OCI labels; and
7. builds with a deny-by-default generated `.dockerignore`, tests that one added/tampered/missing file fails, and removes only that job-owned temporary context after upload/qualification.

The exact allow-list is generated from the declared release component set and reviewed as data in the manifest; it is not an open glob over either repository. This closes the current V3 drift path in which `${STRATEGIES_DIR}`, `./nui/sdk` and `./ops` are host bind mounts (`[P]/strategies.d/ns4dca-ctl.yml:24-34`; `[S]/strategies/run.py:45-47,103-108`). Import-closure checking is a safety test, not speculative dependency inference: an undeclared runtime import blocks the image until the explicit allow-list is corrected and reviewed.

### 12.6 Build once, qualify, promote without rebuilding

The current broad V3 `release.yml` must be split/refactored only in a separately approved release-engineering task. The proposed workflow graph is:

1. **PR/push CI** (`ci.yml` plus proposed V4 contract jobs): read-only, no package/release permission; validates source lock, patch register, schemas, Compose, focused suites and strategy commit/file hashes. It never publishes.
2. **V4 prerelease build** (proposed `.github/workflows/v4-release-candidate.yml`): only a protected signed `v4.*-alpha.N` or `v4.*-rc.N` tag can select the exact platform commit. It obtains the locked strategy commit with the read-only cross-repo token; verifies both trees/hashes; assembles the deny-by-default context above; builds native Linux wheels on native amd64/arm64 runners and the Windows validation wheel; validates wheel metadata/tags, `auditwheel show`, package contents, clean `--no-index` installation/import/native smoke, selected patched-core parity and recorded build materials; generates SPDX SBOMs/checksums/a candidate manifest; then builds all multi-arch images from those exact wheel bytes and assembles an authenticated **draft** prerelease.
3. **Prerelease qualification**: downloads the draft candidate bytes by exact asset IDs/hashes into clean Ubuntu 24.04 x86_64 and arm64 environments with no repository checkout, compiler, Rust, Python or Node toolchain; proves fresh non-trading initialization, reboot/restart, backup/restore, supported upgrade and rollback rehearsal; then emits the final manifest/qualification evidence. No exchange credentials or account action is permitted by this gate. Only after this passes may the draft be published and become immutable.
4. **Stable promotion** (proposed `.github/workflows/v4-release-promote.yml`): a signed `v4.X.Y.Z` tag must point to the same platform commit as a specifically named qualified RC. The workflow copies/verifies the exact compiled wheel and runtime payload bytes, promotes the same OCI manifest digests, and emits a stable manifest/metadata wrapper referencing the source RC. The stable online bundle is expected to have a new hash because its release metadata/tag changes, but its installer/Compose/application payload inputs must match the RC hashes. It performs no compilation and cannot replace files.
5. **Immutable publication**: the release remains draft while assets and qualification evidence are assembled, is reverified complete, then is published once. GitHub release immutability prevents later asset replacement/tag movement. Failure before publication leaves a failed draft/evidence record and requires a new tag/RC; failure after publication requires a new RC/stable patch version. Published bytes are never edited.

The V3 release path is narrowed to V3 tags/manual maintenance so a V4 tag cannot invoke it. `overwrite_files: true` is removed. Intermediate Actions wheel artifacts use `retention-days: 1`, one release candidate runs at a time, and release assets become the durable copy. Convenience image tags may exist for humans, but installers/Compose/rollback always use manifest digests. Any missing wheel, SBOM, signature, image digest, strategy/source match, clean-host gate or workflow conclusion blocks publication.

GitHub-native private-repository artifact attestation is not available on the observed plan. Until Enterprise Cloud or another approved signer exists, release eligibility requires immutable protected source/tag/release controls plus a separately verified release-manifest signature. The signer mechanism/public-key custody is an unresolved security administration decision; warnings or unsigned manifests are not production proof.

The verification key is a trust root, not just another release asset. Its exact fingerprint must be approved and provisioned out-of-band on the deployment host (and pinned in protected source/installer policy) before the first install. A key downloaded only beside the bundle cannot authenticate that bundle. Rotation requires a transition signed by the old key or a separately approved break-glass ceremony; the installer rejects an unknown key even when GitHub download/checksum succeeds.

### 12.7 Fresh-machine installation, upgrade and rollback layout

Based on the approved current one-host Docker/Compose method, the proposed primary production installation target is Ubuntu 24.04 LTS x86_64 with Docker Engine and the Compose plugin. Linux arm64 is supported only after the same clean-host gate passes. Native Windows deployment is not proposed; its wheel remains a developer/compatibility artifact.

A target machine downloads one online bundle from an exact private GitHub Release or receives the optional offline bundle. It does not clone either source repository and needs no compiler, Rust, Python, Node, npm or Git. Proposed Linux layout:

- immutable releases: `/opt/nt-v4/releases/<v4-tag>/`;
- atomic selected-release symlink: `/opt/nt-v4/current`;
- non-secret validated deployment config: `/etc/nt-v4/config/` (root-owned, group-readable only where required);
- secrets: `/etc/nt-v4/secrets/` directory mode `0700`, files `0600`, never copied into a release directory/backup log;
- persistent database/cache/catalog state: `/var/lib/nt-v4/` with component subdirectories and documented ownership;
- durable audit/application logs: `/var/log/nt-v4/` with rotation/retention;
- backups: `/var/backups/nt-v4/` plus the required encrypted/off-host copy.

A new **development** machine is deliberately different: clone the platform repository, read/verify its fleet lock, clone the strategy repository at the exact locked full commit into a sibling read-only source directory, verify both trees/file hashes, and use the development Compose/profile. It may compile locally only under the space/toolchain gates. A development checkout is never promoted by copying its files to a deployment host; release artifacts always come through the reviewed CI/manifest path.

The proposed `scripts/v4/install.sh` performs: OS/architecture/Docker/Compose/free-space/auth preflight; exact-tag download using an ephemeral read-only GitHub credential; verification against the pre-provisioned trust-key fingerprint plus signature/checksum/schema before extraction; manifest compatibility validation; GHCR authentication using a read-only package token without persisting it in release/config/log files; digest-only pulls or offline OCI imports; config/schema validation; directory/permission creation; fresh database initialization/migration; resolved-Compose hash verification; non-trading service start; health/source/schema/backup checks; and a receipt under `/var/lib/nt-v4/install-receipts/`. It never writes or enables exchange credentials and leaves every strategy `DISABLED`/non-authorized until a separate onboarding/activation decision.

Upgrade stages a new immutable release beside the old one, backs up and rehearses the exact database migration, pulls/verifies digests, stops new entries under the approved lifecycle procedure, switches `/opt/nt-v4/current` atomically, applies only the approved forward migration and verifies before activation. Rollback switches code/config/images only when schema compatibility permits, preserves the current database and ingests/reconciles every post-change execution/financial event. It never restores an old database as a substitute for reconciliation. Unsupported schema rollback remains fail-closed and uses the explicit recovery/adoption path in section 16.

### 12.8 Storage, retention and build-space policy

Source repositories remain small enough for GitHub Free, but production governance is not: the observed plan cannot protect private branches/tags and native artifact attestations remain unavailable. For the current personal private repositories, **GitHub Pro is the minimum recommended governance upgrade**; if ownership moves to an organization, use Team or higher. GitHub-native attestations for private repositories require Enterprise Cloud under current GitHub documentation, so Pro/Team still needs the approved independent manifest signer. Make the plan/ownership choice before `V4-2A.7`, not during a release.

Storage rules:

- current source is approximately 28.3 MiB (platform) + 7.1 MiB (strategy); keep generated binaries out of history;
- permanent wheels/bundles live in immutable GitHub Releases; images live in GHCR by digest; GitHub currently documents Container Registry storage/bandwidth as free but this policy must be rechecked at every release-planning review;
- Actions artifacts/logs use the repository minimum practical retention; wheel handoff artifacts explicitly use one day. Never retain two unpromoted three-wheel candidates concurrently on the current 500 MB Free allowance;
- keep every stable release and every digest referenced by a supported deployment/rollback manifest. Candidate images/assets may be deleted only after a generated reference report proves no fleet, release or rollback manifest refers to them and a separately authorized retention policy permits deletion;
- GitHub Release assets must remain below 2 GiB each; offline archives are split at 1.9 billion bytes and verified against an index. No single oversized “everything” tarball is assumed.

Local development/compilation rules are measurable proposals, not accepted performance targets:

- the final observed 31,258,816,512-byte free space permits M2A source work under its existing thresholds but **does not permit a full local patched-core/multi-arch release build**;
- release-native compilation occurs on clean GitHub-hosted native-architecture runners; QEMU Rust compilation is not an accepted release path;
- any separately approved local full-core build uses only `/home/neelesh/Workspace/nt-v4-build-cache/<task-id>`, requires at least 60,000,000,000 available bytes before starting, records a peak estimate, and stops if projected/free space would fall below 25,000,000,000 bytes;
- never run broad Docker/Git/Cargo/cache prune. Only task-owned paths/resources with recorded identities may be removed;
- a fresh deployment host preflight proposes at least 50,000,000,000 free bytes before image import/pull and alerts/stops nonessential writes at 30,000,000,000/20,000,000,000 bytes respectively, plus separately sized database/catalog retention. These thresholds require load/retention evidence before production acceptance.

## 13. Selective Rust decision

No additional Rust is justified by current evidence. The existing Nautilus core already supplies native performance-critical execution, risk, model and adapter paths. V4 first removes duplicated Python authority and measures data/CPU/latency. A future Rust proposal must include a reproducible profile, target percentile/throughput, simpler Python/SQL alternative, stable FFI/schema boundary, differential correctness tests, failure semantics and before/after benchmarks. “Fewer services and less fork code” is currently the higher-value optimization.

## 14. V3 → V4 migration map

| V3 component | V4 disposition | Migration rule |
|---|---|---|
| Vendored Nautilus v1.224 fork | adapt then shrink/upgrade | exact patch register and parity; keep only verified gaps; evaluate v1.231 then stable 2.x separately |
| Strategy implementations/helpers | reuse behavior | golden signal/sizing/exit tests; explicit dependency manifest; one-at-a-time migration; S1 lifecycle gap first |
| One runner per strategy | reuse | bind immutable account/credential/deployment; use one digest-pinned runner image with exact SDK/strategy source baked in; start fail-closed |
| Arbitrary host `${STRATEGIES_DIR}` / SDK source mounts | replace for release | strategy repo remains source authority, but CI checks out the locked commit and bakes it into the runner; no release-time product-code bind mount |
| Shared Binance credentials/account | replace | unique account/subaccount and trade/read key per strategy; S11 dedicated Spot |
| Cross-strategy virtual wallet/claims/leases | history-only for old epochs | no new model-v2 writes; minimal account-owned admission hold only |
| Signed accounting coordinator | reuse/adapt | one active lane/account; complete coverage metadata; retain immutable evidence/journal |
| `live_trades` projections | candidate obsolete as authority | retain compatibility/history during migration; replace UI/accounting consumers with journal/engine projections |
| Native reconciliation + custom bridge repair | reuse native, retire duplicate authority after parity | typed completeness; bridge may observe/project, not mutate exchange/parallel book |
| `nui_commands` and audit | adapt | one command identity/state model; exact claimant/owner; durable recovery commands |
| FastAPI/React manager | adapt | DB-only control/projections, RBAC, no direct exchange/accounting math |
| Redis MessageBus streams/CDC translator docs | retire unconsumed stream design; reuse native cache only if verified | remove stale translator runbooks after retention/forensic decision |
| PostgreSQL init SQL + Alembic split | consolidate forward changes under Alembic | inventory applied schema, baseline stamp, fresh+upgrade+restore tests, downgrade refusal |
| Docker/Compose/release workflow | adapt | retain wheel/GHCR foundations; split V3/V4 tag scopes; build one RC, qualify, promote identical bytes/digests; no mutable product bind mounts/latest tags |
| GitHub repositories/settings | adapt | same platform + strategy repositories; protected PR/tag/release path, short-lived read-only cross-repo build credential, immutable Releases and integrated manifest |
| Source-clone installer | replace for production, retain developer path | clean host consumes signed online/offline release bundle and digest-pinned images; no source checkout/compiler on deployment host |
| Health/Telegram auto-remediation | simplify | manager-owned desired state; Telegram is client/notification; supervisor has narrow container authority |

Ongoing V3 fixes reach V4 through a change ledger: source commit, affected requirement IDs, behavior/financial impact, V4 applicability, chosen cherry-pick/reimplementation/defer decision, tests and reviewer. Rebase/cherry-pick only in isolated worktrees. At each milestone, compare remote V3 main and approved candidate branches to the baseline, then reinspect only changed affected areas.

## 15. Phased implementation checklist

Every task follows focused discovery → minimal implementation → relevant tests → adversarial/code/reuse review → target-environment verification → documentation/handoff. Status is `complete` only for discovery artifacts; all implementation is `proposed` pending approval.

| ID | Objective and verified locations | Dependencies / intended change | Acceptance and validation | Interfaces/data / rollback | Status |
|---|---|---|---|---|---|
| V4-0.1 | Fingerprint platform, strategies, engine, dependencies and worktrees | none; planning artifacts only | remote/tree/worktree/dependency commands recorded; no checkout changed | no runtime data; delete planning workspace to roll back | Complete (this audit) |
| V4-0.2 | Component/reuse/critical-path audit across `[P]`, `[S]`, `[SC]`, `[U]` | 0.1 | matrix, coverage, contradictions and test evidence present | no interfaces changed | Complete (this audit) |
| V4-0.3 | Requirements/risk/decision register | 0.2; approved subaccount audit | approved vs assumed vs unresolved separated | user review of section 18 | no interfaces changed | Complete, awaiting decisions |
| V4-0.4 | Attest actual production runtime | operator read-only evidence: image digests, build labels, resolved config hashes, migration head, account/binding inventory, active processes/restart policies | evidence matches a source/fleet manifest; secrets redacted | read-only; no rollback | Partially complete: local demo process/image/source/mode/restart evidence captured; schema, accounts, connectivity and full resolved config remain open |
| V4-1.1 | Approve authority, module and accounting contracts | 0.3; sections 6–9 | explicit user decision recorded here and in session memory | contracts only | Proposed approval gate |
| V4-1.2 | Finalize schema/identifier/migration design | 1.1; `[P]/alembic/versions/011-018`, every `postgres/init` object including SQL 57/58, candidate 019 | object/checksum/owner/privilege/source inventory; restored-copy preflight, adoption/stamp/apply order, ERD/DDL, locks, fresh+supported-upgrade checks, target head and downgrade/destructive refusal approved | proposed V4 schema; no non-disposable DB action | Proposed |
| V4-1.3 | Finalize migration/cutover/rollback plan | 0.4, 1.1 | tabletop covers open orders/positions/protection/inflight events and post-cutover rollback delta | deployment/account scope | Proposed |
| V4-2A.1 | Create isolated V4 worktree/branch from revalidated main | 1.1 approval | exact base recorded; existing dirty/concurrent work untouched | Git only; remove isolated worktree/branch if abandoned | Proposed first milestone |
| V4-2A.2 | Canonical docs/memory/change ledger | 2A.1; current docs | README links one plan/ops guide; AGENT/SESSION memory and changelog distinguish design/implementation | docs only; revert scoped commit | Proposed first milestone |
| V4-2A.3 | Fleet source/image/config lock and verifier | 2A.1; build/release files, two repos; section 12.3 trust contract | canonicalization and stable exit classes tested; tampered remote/commit/tree/dirt/strategy variant/patch/config/image/attestation/migration pin fails; eligible manifest passes without secrets | **proposed** `config/v4/fleet.lock.yaml`, verifier/API build info; development-only until signer/protected-branch trust is configured; revert files | Proposed first milestone |
| V4-2A.4 | Exact Nautilus patch register/parity inventory | 2A.1; `[P]/nautilus_core`, `[U]` | generated delta equals checked register; every patch has owner/tests/forward-port decision | core source unchanged; docs/tests only | Proposed first milestone |
| V4-2A.5 | Reproducible non-live Compose/CI foundation | 2A.3; Compose/release/locks | explicit validation env; isolated project/volumes; internal no-egress network; no runner/observer/trade credentials/secret mounts; disposable validation of **existing V3** fresh-install/upgrade only; selected suites; stale pin test fixed | **proposed** `deploy/v4/compose.dev.yml`, CI; no new V4 DDL/Alembic revision; tear down only validated disposable resources, revert | Proposed first milestone |
| V4-2A.6 | Foundation adversarial/reuse review and handoff | 2A.2–2A.5 | independent review findings closed/deferred with owner; exact commands/results; no live capability | docs/test artifacts; revert milestone | Proposed first milestone |
| V4-2A.7 | Establish GitHub trust/governance prerequisites | 2A.6; separate admin approval; private-protection-capable plan | exported before/after settings; protected `main`/V3 maintenance/release refs; immutable releases; Actions read default/allowlist/full-SHA lock; strategy CI; CODEOWNERS/reviewer proven; an intentional blocked test and authorized bypass drill pass | GitHub settings, `.github/CODEOWNERS`, workflow/dependency policy; disable only the faulty rule from recorded export if rollback is needed; never unprotect to bypass a failing check | Proposed, explicitly **outside M2A authorization** |
| V4-2B.1 | Integrate S11 in simulation/non-live environment | 2A, approved accounting conventions; S11 paths above | golden subscriptions/signals/sizing/orders/fills/position/accounting metrics; no network/live credentials | native APIs and proposed dependency manifest; revert adapter/config |
| V4-2B.2 | Prove native cache/restart and data readiness for S11 | 2B.1 | crash/restart, stale/missing warm-up, duplicate/out-of-order events; desired pause preserved | disposable Redis/PG/catalog; wipe disposable state only |
| V4-2C.1 | Versioned release manifest and V3/V4 Git/tag/workflow split | 2A.3–2A.7; `[P]/.github/workflows/release.yml`, release tests/docs | schema rejects mutable/missing source, strategy, patch, image, schema, installer, signer and qualification fields; V4 tags cannot invoke V3 publishing; stable promotion requires named qualified RC on same commit | **proposed** manifest schema/verifier/release workflows; revert workflow/schema commits before any tag; no published release rollback by mutation | Proposed release foundation |
| V4-2C.2 | Reproducible patched-core wheel matrix | 2A.4, 2C.1; current wheel Dockerfile/locks/three v0.A wheels | Linux amd64/arm64 + Windows amd64 metadata is custom-versioned; hashes/SBOM/build materials generated; Linux tags/auditwheel valid; Windows CPython/tooling dependencies use a platform-specific `--require-hashes` lock and clean `--no-index` verification; second-build comparison records byte/normalized-content result without claiming bit reproducibility unless proven | wheel build only; no engine behavior/dependency upgrade; discard candidate bytes on failure and issue new RC after fix | Proposed release foundation |
| V4-2C.3 | Immutable full runtime images with exact strategy/SDK | 2B.2, 2C.2; runner/strategy overlay/Compose paths | locked private platform/strategy commits, trees and selected file hashes verified; deny-by-default `git archive` context inventory built from explicit allow-lists; wheel bytes and strategy/SDK/required ops client baked; all runtime services built for required arch; tampered/extra/missing context tests fail; no product-code host mounts or compiler in runtime; SBOM/digest/labels tie to manifest | **proposed** `nt-v4-*` GHCR images and digest-only release Compose; delete only task-owned context/unreferenced failed candidates after evidence | Proposed release foundation |
| V4-2C.4 | Online installer and optional split offline bundle | 1.2, 2C.3; existing installers/release tests | clean supported host with no source/toolchain verifies signature/checksums, installs exact digests, initializes fresh DB, remains non-trading/disabled; offline imports without network; permissions/receipts correct; each asset <1.9 GB | proposed `/opt`, `/etc`, `/var/lib`, `/var/log`, `/var/backups` layout and scripts; uninstall removes release code only, never state/secrets without explicit destructive approval | Proposed release foundation |
| V4-2C.5 | Clean-system upgrade/rollback and RC→stable promotion rehearsal | 2C.4, supported prior release, backup/restore | same compiled wheel/runtime bytes and OCI digests promoted without rebuild; stable metadata wrapper differences are declared/hashed; fresh/reboot/restore/upgrade/compatible rollback pass on x86_64 and arm64; post-upgrade facts preserved; immutable release cannot be overwritten; exact receipts retained | qualification environments/disposable data only; failed candidate remains prerelease, new version required | Proposed release foundation |
| V4-3.1 | Canonical journal/projection contracts | 2B, 1.2; ledger/migrations/reports | worked examples and differential projection/export tests; exact fee/funding once | accounting schema/API v1; forward compensating migration |
| V4-3.2 | Exclusive-account binding and minimal admission hold | 3.1; approved subaccount model; candidate 016 patterns | concurrent pending/open gross cap, negative uPnL haircut, exact IDs, crash states; no virtual-owner writes | schema + thin pre-submit gate; disable new gate/retain rows, never delete history |
| V4-3.3 | Lifecycle/command ownership | 3.2; manager/strategy command seams | semantics table tests, durable receipts, restart persistence, one claimant/owner | API/command schema/runner gate; desired state remains fail-closed on rollback |
| V4-3.4 | End-to-end event→metric proof | 3.1–3.3 | signal→intent→native order→partial fills→fees/funding→position→journal→API/export/UI fixture; invariants tie | full non-live flow; revert code, retain evidence |
| V4-4.1 | Typed venue completeness/evidence generation | 3.4; native readiness/fork code | pagination/partial failure/stale/crossed-generation tests; missing never equals flat | evidence schema/adapter read paths; feature flag off |
| V4-4.2 | Controlled recovery command and settlement state machines | 4.1; durable commands | CAS/lease/handoff, explicit terminal/no-op states, durable `UNSETTLED` episodes, pre-dispatch intent, policy/risk validation, bounded retries, postconditions | recovery/settlement schema/API/LiveNode; disable action dispatch, preserve records |
| V4-4.3 | Adversarial crash/ambiguity qualification | 4.2 | crash before/after dispatch/persistence, timeout, duplicate, out-of-order, cancel/fill race, DB failure, manual activity | disposable venue simulator/DB; no live actions |
| V4-4.4 | Restart/disconnect readiness gate | 4.3 | operator/risk stops persist; successful recon alone does not resume; exact execution authority after restart | lifecycle/health | fail closed and roll back binary only after evidence capture |
| V4-5.1 | Migrate S3/S4/S5/S6/S8 sequentially | 3–4; strategy golden tests | per-strategy signal/sizing/risk/exit parity and non-live recovery/accounting | strategy/dependency configs; roll back one deployment revision |
| V4-5.2 | Migrate one explicitly bound S1 variant lifecycle without behavior drift | 3–4; S1 V1C/V1.2 callback and config evidence; approved variant binding | exact executable/config hash, modern command path, exact order attribution, force-exit outcomes; variant-specific long/short, signal, sizing, leverage and exit parity | S1/shared lifecycle; unselected variant remains out of scope; selected S1 remains release-blocked if rollback |
| V4-5.3 | Data maintenance/onboarding automation | 2B, 5.1 | gap/backfill/interruption/retention/dependency validation and one new-strategy dry run | data/catalog/config; disable automation, retain data |
| V4-5.4 | Additional exchange pattern (only if required) | approved product requirement | native adapter capability matrix, simulation/paper qualification, no second framework | adapter config/binding; remove unactivated binding |
| V4-6.1 | Authoritative API projections/exports | 3–5 | same validated calculator/source across API/export; freshness/unknown/error contracts | versioned API; keep prior version during transition |
| V4-6.2 | Complete dashboard pages/analytics | 6.1 | no placeholder/live fabrication; definitions/timestamps; responsive/accessibility checks | React routes/components; feature flag/prior UI |
| V4-6.3 | RBAC and consequential controls | 6.1; security policy | role/CSRF/session/reauth/approval/audit tests; no JS tokens | auth/schema/API; break-glass rollback documented and audited |
| V4-6.4 | Browser workflow qualification | 6.2–6.3 | Playwright tests run in CI; screenshot protocol for every control/stale/error/recovery flow | test artifacts only | Proposed |
| V4-7.1 | Release qualification | all prior, including 2A.7/2C | full focused suites, security, clean-source-free online/offline install, exact manifest/signature/SBOM/wheel/image digests, backup/restore, upgrade/rollback, load/rate budget, RPO/RTO, simulation/paper evidence; no product bind mount/mutable tag; pre-existing blockers resolved | immutable release manifest/digests/install receipts | no release if any gate fails; fix through a new RC, never replace assets |
| V4-7.2 | Isolated migration rehearsal/shadow compare | 7.1, 0.4 | code/config/schema/history rehearsal; read-only V3/V4 accounting and behavior comparisons | isolated copies/read-only venue data | discard rehearsal environment |
| V4-7.3 | Cutover/rollback rehearsal | 7.2 | exclusive authority proof, open order/position/protection/inflight plan, credential rotation/revocation and restart-policy proof | credentials/processes/schema | rehearse delta-preserving rollback |
| V4-7.4 | Live cutover | explicit separate authorization after 7.3 | all release criteria and signed operator checklist; sequential account activation | production | no authority in this plan |

Validation commands in implementation documents must be copied from existing repository scripts where available. Any new command is labeled **proposed** until implemented. Passing syntax or source-presence checks alone never complete a task.

### 15.1 Git/package task file and validation checklist

All paths in this subsection are **proposed** unless they already appear under `[P]`. None is authorized by the current architecture approval or the M2A next-session prompt.

| Task | Existing reuse / proposed owned files | Required validation | Rollback boundary |
|---|---|---|---|
| `V4-2A.7` | reuse `.github/workflows/ci.yml`; proposed `.github/CODEOWNERS`, workflow dependency lock and strategy `.github/workflows/ci.yml`; GitHub settings/rulesets/immutable-release API | export repository/settings/rules before and after; prove direct push/force/delete/unsigned-or-unreviewed tag is denied in a disposable ref; prove required checks and one independent review are enforced; run normal authorized merge dry run | restore only the exact exported setting shown faulty; retain protection elsewhere; no source/data/runtime change |
| `V4-2C.1` | `[P]/.github/workflows/release.yml`, `tests/test_l_release_pipeline.py`, docs; proposed `schemas/v4/release-manifest.schema.json`, `scripts/v4/verify-release-manifest.py`, `tests/v4/test_release_manifest.py`, `.github/workflows/v4-release-candidate.yml`, `v4-release-promote.yml` | **proposed:** `python3 scripts/v4/verify-release-manifest.py --schema ... --manifest <fixture>`; negative fixtures for mutable refs, tree/hash mismatch, missing signer/SBOM/schema/qualification; workflow parse/permissions/event tests; exact V3/V4 tag routing | revert before tag publication; published immutable tags/releases are superseded, never edited/deleted as rollback |
| `V4-2C.2` | `[P]/runner/Dockerfile.ntcore-wheel`, `runner/requirements-ntcore-build.lock`, `runner/release-build-materials.env`, `nautilus_core/pyproject.toml`, wheel/release tests; proposed `runner/requirements-ntcore-build-windows.lock`, Windows material recorder | **proposed:** build each native-arch wheel; `python -m zipfile -t`; `python -m twine check`; Linux `auditwheel show`; verify custom metadata/full patch hash; on Windows install locked CPython build tooling with `pip --require-hashes`, record runner-image/Python/Rust/MSVC/package materials, then fresh venv `pip install --no-index --no-deps`; import/version/native smoke; patched-core focused tests; compare two independent wheel hashes and normalized contents, reporting non-identity rather than hiding it | failed candidate artifacts never promoted; source/locks unchanged unless separately reviewed; issue a new RC, do not overwrite |
| `V4-2C.3` | `[P]/runner/Dockerfile`, strategy overlays, `.dockerignore`, `docker-compose.prod.yml`; proposed `scripts/v4/assemble-release-context.py`, `deploy/v4/release-context.allowlist.json`, `deploy/v4/compose.release.yml`, `tests/v4/test_release_context.py`, `tests/v4/test_release_images.py` | verify exact platform/strategy commits/trees and selected hashes; create context only with `git archive` allow-lists; canonical inventory/hash equals manifest; added/tampered/missing/case-colliding/escaping file tests fail; inspect each architecture digest/SBOM/labels/non-root/runtime files; prove no `.git`, secrets, compilers, wheelhouse residue, product source bind mount, mutable image/tag or unlisted service; run locked S11 simulation smoke from image; compare resolved Compose with manifest | retain prior digest/Compose release; never retag old digest as new; remove only the exact task-owned temporary context and proved unreferenced failed candidate |
| `V4-2C.4` | `[P]/installer/*`, `scripts/install-from-release.sh`, installer/release tests; proposed `scripts/v4/{install,upgrade,rollback,package-offline}.sh`, `deploy/v4/env/release.env.example`, `tests/v4/test_installer.py` | disposable clean Ubuntu VM/container-host test with no repo/compiler; absent/unapproved trust root or wrong signature/hash/arch/disk/config fails before mutation; online and offline exact-digest install; credentials absent from files/logs; file ownership/mode, resolved Compose, receipt, disabled strategies, backup/restore | installation rollback changes `/opt/nt-v4/current` only when compatible; preserves `/etc`, `/var/lib`, `/var/log`, backups and post-change facts |
| `V4-2C.5` | proposed clean-host workflow/tests and release evidence templates | fresh install, reboot, dependency interruption, DB failure, backup/restore, prior-version upgrade, rollback compatibility refusal and offline install; compare every promoted asset/image digest to RC; verify immutable release rejects replacement | failed RC remains a failed/prerelease record; fix on new commit/tag/RC; stable publication is blocked |

Exact Git actions for these tasks follow section 12.4 and the operations guide: work on a unique isolated `codex/nt-v4-<task>` branch from freshly verified protected `main`; merge current remote base without rewriting; stage exact paths; sign/commit with task/source trailers; push the explicit ref; require CI for the exact SHA; create a draft PR; review/merge only after separate authority; delete only the merged remote task branch; create release tags only from a clean protected accepted commit after release approval. No agent, developer or workflow uses `git add .`, `git add -A`, broad tag pushes, force push, tag replacement or direct `main` updates.

### 15.2 Mandatory adversarial acceptance matrix

| Case | Required invariant/postcondition | Earliest gate |
|---|---|---|
| Duplicate/replayed source or native event | one economic/order effect; exact duplicate is no-op, payload conflict blocks | V4-3.4 |
| Fill plus linked Futures income row | income is the sole economic root; fill supplies attribution only; fee/realization booked once | V4-3.1/V4-3.4 |
| Out-of-order order/fill/funding events | deterministic projection without editing source chronology; incomplete dependency stays pending/unknown | V4-3.4 |
| Partial fill and leaves quantity | position, admission hold, fees and recovery goal reflect only filled quantity; leaves retained until terminal proof | V4-3.4/V4-4.3 |
| Ambiguous submit/cancel timeout | same identity queried; no blind retry or opposite exposure | V4-4.3 |
| Disconnect/reconnect/restart | desired lifecycle/risk/operator stops persist; reconciliation precedes readiness; no automatic resume | V4-4.4 |
| Crash before dispatch / after dispatch before local ACK | pre-dispatch record distinguishes safe-not-sent from uncertain; uncertain reconciled before action | V4-4.3 |
| Database failure | new entries/recovery writes fail closed; exits/protection follow explicitly proven native safety path | V4-3.3/V4-4.3 |
| Positive profit/deposit while compounding disabled | wallet/marked equity cannot raise `C_raw`; positive economics stay pending and deposit is external flow | V4-3.2 |
| Negative uPnL and collateral fields containing uPnL | haircut is immediate and counted exactly once; admission uses the lower complete ceiling | V4-3.2 |
| Matched/unmatched transfers | paired internal transfer nets only at matching consolidated scope; unmatched side remains suspense/unknown | V4-3.1 |
| Manual/external activity | visible as manual/unattributed discrepancy; never assigned from aggregate position alone | V4-4.1 |
| Stale/incomplete venue data or failed page | unknown/incomplete; no absence-based correction or lifecycle promotion | V4-4.1 |
| Cancel/fill race or delayed duplicate update | venue fill truth wins; remaining goal recalculated; no flip/reversal | V4-4.3 |
| Operator pause, disabled state, kill/risk stop during recovery | each survives restart/reconciliation and clears only through its own authorized transition | V4-4.4 |
| Settlement lease expires or episode ages | ownership may hand off/severity rises; state never becomes `SETTLED` without exact complete evidence | V4-4.2 |
| Duplicate V3/V4 process/restart policy | only one credential holder can submit; stale process cannot regain authority | V4-7.3 |
| Backup/restore with post-backup fills | post-backup venue delta is ingested/reconciled; no old-DB rollback loss | V4-7.1/V4-7.3 |
| Strategy behavior regression | approved signal, sizing, quantization, risk, exit/protection outputs remain within exact/golden rules | V4-2B/V4-5 |

## 16. Migration, execution exclusivity and rollback

### 16.1 Rehearsal and shadowing

- Preserve V3 source/images/config/schema backups as operational reference and fallback.
- Rehearse with copies/snapshots and redacted/non-live credentials. Run read-only shadow accounting/metric comparisons; shadow V4 cannot submit/cancel/modify.
- Classify every open order, position and protective order by account/strategy/owner and whether protection is venue-native or strategy-managed.
- Reconcile historical events and accounting before activation. Do not rewrite old shared-account epochs as isolated ownership.

### 16.2 Exclusive authority

For each account scope, the simplest sufficient fence is unique credential ownership plus process control:

1. persist desired V3 quiescence and stop new entries;
2. reconcile/cancel/close or transfer open state only under the approved per-scope plan;
3. stop/remove V3 service and disable its restart policy;
4. revoke/rotate its trade credential or permission and verify a signed identity/permission probe;
5. bind the new credential version to V4; start V4 ATTESTING/REDUCING;
6. prove complete native reconciliation, accounting authority and desired-state CAS before RUNNING.

A database lease/fence prevents duplicate V4 nodes, but it is not sufficient against a retired V3 process. Credential revocation/rotation plus restart-policy removal is the hard venue-authority fence. If question 2 approves the proposed single-host/per-account topology, no distributed coordination service is required.

### 16.3 Rollback

Rollback triggers include identity/mode mismatch, incomplete reconciliation, accounting invariant break, unknown/duplicate execution, missing protection, source/image/config mismatch, unacceptable error/latency/rate load, restore failure, or inability to prove exclusive authority.

Rollback is a controlled authority transfer, not `git revert` or old-database restore:

1. V4 enters REDUCING/non-running; capture all post-cutover commands, orders, fills, fees, funding, cash flows and configuration revisions.
2. Obtain complete fresh venue evidence and reconcile V4 journal/cache.
3. Stop V4 and revoke/rotate its trade authority.
4. If and only if a versioned V3-compatible recovery/adoption path has been designed and qualified in rehearsal, migrate/replay the post-cutover delta and independently tie it to venue evidence. Otherwise enter a controlled REDUCING/hold state and perform explicit reviewed adoption; never discard the delta by restoring an old database or promise automatic V3 resumption.
5. Rebind a new credential to the approved V3 fallback only after that compatibility/adoption gate passes; start fail-closed, reconcile, then explicitly authorize entries. If it cannot pass, remain non-running/REDUCING under the separately approved incident plan.

Schema changes must be backward-compatible through the rollback window or have a tested forward-only compatibility adapter. Historical V4 facts remain immutable even if V3 cannot display every field.

## 17. First implementation milestone for approval

### Milestone M2A — Reproducible non-live V4 foundation

**Requested task range:** `V4-2A.1` through `V4-2A.6` only.  
**Explicit exclusions:** `V4-2A.7`, every `V4-2C.*` packaging/release task and all later implementation; no strategy behavior change; no production or persistent account/schema migration; no new V4 DDL/Alembic revision; no production config/service/data; no credentials; no exchange connection; no live/paper orders; no Nautilus version upgrade; no release-workflow change or native wheel/image build/publish; no tag/GitHub Release/GHCR action; no GitHub-setting change; no V3 branch switch; no commit/push outside the approved isolated workflow. Disposable validation of the **existing V3** migration/init paths against isolated temporary storage is allowed within `V4-2A.5` only.

**Proposed Git target:** a new platform worktree on `codex/nt-v4-foundation` from the then-current revalidated remote `main`. M2A makes no strategy-repository edits; the strategy commit is read-only and locked in the manifest. Any different development branch/push destination must be named in the approval.

Proposed files in the isolated V4 platform worktree:

- `README.md` — link canonical V4 docs and status.
- `docs/NT_V4_V3_MODERNISATION_PLAN.md` — reviewed copy of this plan.
- `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` — reviewed copy of the companion guide.
- `AGENT_MEMORY.md`, `SESSION_MEMORY.md`, `CHANGELOG.md` — durable continuity and milestone record.
- `config/v4/fleet.lock.yaml` (**proposed**) — platform, strategies, Nautilus upstream/patchset, migration, image and config pins.
- `scripts/verify-v4-source-lock.py` (**proposed**) and `tests/v4/test_source_lock.py` (**proposed**).
- `nautilus_core/PATCH_REGISTER.md` (**proposed**) and `scripts/audit-nautilus-patches.py` (**proposed**); no core behavior edits.
- `deploy/v4/compose.dev.yml` and `deploy/v4/env/validation.env` (**proposed**) with non-secret literal validation values; disposable/non-live only.
- `tests/v4/test_compose_safety.py` (**proposed**) — reject runner/observer/exchange services, Binance/key/secret mounts or values, Docker socket/production host paths, non-internal networks and persistent/external volumes in the validation profile.
- `.github/workflows/ci.yml` and `tests/test_build_provenance.py` — narrow CI/provenance corrections, including the stale pin-location assertion.

Acceptance:

1. work starts from a newly verified remote main in isolated worktrees and records both repo bases;
2. source lock follows section 12.3, detects platform/strategy variant/core/patch/config/migration/image drift with stable failures and emits no secrets; real release eligibility remains blocked until signer/protected-branch and OCI trust roots are configured;
3. exact pristine-vs-fork patch inventory is reproducible and each patch has tests/owner/forward-port disposition;
4. validation Compose uses an explicit non-secret env file, fixed isolated project namespace, validation-only profile, isolated temporary volumes and an `internal: true` network; it contains no runner/observer/exchange-capable service, trade/read credential mount, production path, Docker socket or egress route;
5. disposable **existing-V3-only** schema fresh-install/upgrade checks and selected accounting/provenance suites pass; no V4 DDL/revision is created or applied and pre-existing failures are recorded separately;
6. independent adversarial/reuse review finds no competing execution/position/accounting authority;
7. README, plan, operations guide, memory and changelog record exact commands/results and next approval gate.

Proposed validation commands (these paths do not exist yet; run only after approved M2A implementation, and adjust only where focused discovery proves a repository convention):

```bash
# AFTER APPROVED V4-2A IMPLEMENTATION ONLY; NOT VALID IN THE CURRENT V3 TREE.
git status --short --branch
python3 scripts/verify-v4-source-lock.py --check
python3 scripts/audit-nautilus-patches.py --check
docker compose --project-name ntv4-m2a-validation --env-file deploy/v4/env/validation.env -f deploy/v4/compose.dev.yml --profile validation config --quiet
python3 -m pytest -q tests/v4/test_source_lock.py tests/v4/test_compose_safety.py tests/test_build_provenance.py tests/test_l_release_pipeline.py
python3 -m pytest -q tests/accounting
```

Any disposable Postgres startup/restore test must first record a unique project/volume label, resolved Compose safety check and target identity; it uses only the internal validation network and no project/production storage. The exact create/inspect/test/down commands and resolved resources are recorded before execution, and teardown names only those validated resources. Rollback is removal/reversion of isolated milestone files/commits and disposal of those resources. No production rollback is involved.

Approval status: the architecture/migration approach was approved on 2026-12-02 as **choice A (architecture only)**. Implementation authority for `V4-2A.1`–`V4-2A.6` was explicitly not granted. Starting M2A still requires a later explicit authorization naming that task range, including creation of isolated V4 branches/worktrees, edits/tests in those worktrees, disposable local containers/data, scoped commits and push to the designated development branches.

## 18. Review questions and approval gate

Please answer these together; each recommendation permits useful work without inventing production facts.

1. **Production identity/access.** What exact platform/strategy image digests, resolved configuration revision, database migration head, active accounts/processes and restart policies currently constitute production?  
   **Status:** partially resolved by read-only local inspection on 2026-12-02. No live-money V3 runner was found on `neelesh-mini`; the active six-runner stack is explicitly Binance Demo Trading. Image/source/mode/process/restart evidence is recorded in section 2.1. A separate live host, database migration head, account bindings, venue connectivity and full resolved-config identity remain unverified.  
   **Recommendation:** retain remote main as the code-audit baseline, but require a redacted read-only runtime attestation before rehearsal/cutover.  
   **Tradeoff/dependency:** initial non-live M2A can proceed without it; migration mapping, compatibility and cutover cannot be final.

2. **Launch scope/topology and S1 variant.** Confirm V4 launch is Binance USDT-M Futures for S1/S3/S4/S5/S6/S8, all bound `HEDGING`, plus dedicated Binance Spot/`NETTING` for S11, one exclusive account/LiveNode each, initially on one Compose host; choose the actual S1 executable/config as V1C or V1.2 before S1 implementation; defer S2/S7/Coin-M/margin/other exchanges.  
   **Status:** approved 2026-12-02 with **S1 V1C**. Current deployment equivalence remains subject to question 1 evidence.  
   **Recommendation:** approve this narrow scope and name the currently intended S1 variant (the fleet lock will bind exact path/config hash).  
   **Tradeoff/dependency:** V1.2 adds bear-regime shorting and different gates/capacity/leverage, so treating “S1” as one behavior would make parity unverifiable. Multi-host/additional venues change locking, secrets, rate budgets and qualification.

3. **Accounting/targets.** Approve the canonical financial roots/composite dedup key, transfer pairing, bounded capital/admission formula with positive compounding disabled, USDT reporting, signed fee/funding treatment, weighted-average Spot basis/fee rules, segmented marked-equity drawdown, precision matrix and provisional 0.001 USDT compatibility threshold, 60-second durable valuations, proposed retention, and provisional freshness/load/RPO/RTO targets in sections 5 and 7.  
   **Status:** approved 2026-12-02.  
   **Recommendation:** approve as V4 v1 methodology, with thresholds/versioned retention adjusted only from measured venue/operations evidence.  
   **Tradeoff/dependency:** FIFO/tax-lot requirements or stricter retention materially alter schemas, projections and historical reconstruction.

4. **Lifecycle semantics.** Approve entry-only pause by default, explicit pause-and-cancel variant, non-flattening stop/restart, and separate authorized REDUCING/flatten actions while preserving protective orders and persistent operator/risk stops.  
   **Status:** approved 2026-12-02.  
   **Recommendation:** approve; it preserves observed V3 behavior and makes consequential exposure changes explicit.  
   **Tradeoff/dependency:** changing pause/stop to cancel or flatten changes strategy behavior and requires per-strategy regression/recovery design.

5. **Architecture and implementation authority.** The incremental two-repository/locked-manifest architecture is approved. A later decision may authorize exactly `V4-2A.1`–`V4-2A.6` under section 17; GitHub governance (`V4-2A.7`) and packaging/release (`V4-2C.1`–`V4-2C.5`) require their own later approval after M2A evidence.  
   **Status:** user selected **A** on 2026-12-02: architecture/migration design approved only; `V4-2A.1`–`V4-2A.6` not authorized.  
   **Recommendation:** approve M2A only through the prepared next-session prompt; review its evidence, then approve GitHub trust controls and release foundation as separate ranges.  
   **Tradeoff/dependency:** this creates a reliable non-live foundation without granting any trading, migration, GitHub administration, artifact publication or production authority.

Authorization meaning is explicit:

| Response/decision | What it authorizes | What it does not authorize |
|---|---|---|
| Answer to question 1 | supplying/reading redacted runtime evidence | any runtime mutation, rehearsal or cutover |
| Approval of question 2 | launch-scope/topology/S1 design decision | strategy integration, account provisioning or deployment |
| Approval of question 3 | accounting/target methodology decision | schema change, data migration or metric implementation |
| Approval of question 4 | lifecycle contract decision | sending lifecycle/recovery/exchange commands |
| “Architecture approved” without task IDs | design acceptance only | implementation |
| 2026-12-02 choice **A** | incremental two-repository/locked-manifest architecture and migration design accepted | all implementation, including `V4-2A.1`–`V4-2A.6` |
| Explicit authorization of `V4-2A.1`–`V4-2A.6` | only the isolated, non-live M2A edits/tests/containers/commits/push described in section 17 | `V4-2A.7`, `V4-2B+`, `V4-2C.*`, release/settings/package actions, production/persistent schema, credentials, exchange/demo/paper/live actions, rehearsal or cutover |
| Approval of this Git/package plan | design acceptance only | `V4-2A.7`, `V4-2C.*`, GitHub settings, strategy CI edits, wheel/image build, tag, release, package publication or install |
| Explicit authorization of `V4-2A.7` | only the named GitHub governance/settings/workflow trust controls after exported preflight | any product release or deployment |
| Explicit authorization of `V4-2C.1`–`V4-2C.5` | release manifest, wheel/image/bundle implementation and clean non-trading qualification | live credentials, account activation, production migration/cutover or `V4-7.4` |

## 19. Audit coverage and limitations

Deeply inspected: repository/source provenance; platform/strategy/engine dependencies; exact fork delta; engine/strategy/order path; active strategy inventory; data/warm-up conventions; Binance adapter integration; order/position/risk/reconciliation; accounting schema/coordinator/journal/attribution; manager API/UI source; Compose/release/health/security/docs/tests; current wheel Dockerfiles/locks/installers; published `v0.A` release-wheel metadata; GitHub repository/Actions/protection/immutability settings; strategy packaging absence/bind mounts; host disk/Docker footprint; and relevant unmerged candidate lines. A redacted read-only local runtime observation covered containers, mode flags, credential-file selection (names only), image/source identities, restart policies and non-container process ownership.

Deliberately inaccessible/uninspected: credential/token contents; account-wide GitHub billing/storage usage beyond repository-visible data; GHCR package inventory/digests; candidate signer/key custody; database rows/privileges/applied migrations; account/subaccount identities and balances; actual exchange connectivity, orders and entitlements; any separate remote production host; full resolved config; full historical data quality/volume; backup media/restore; network/TLS/reverse proxy; runtime logs/alerts; browser-rendered UI; full test suites; a fresh patched-core wheel/image build; clean-host install/upgrade/rollback; deployment scale/load; legal retention/tax policy.

An unsuccessful source search is recorded as “not found in inspected scope,” never proof of absence. Code and historical documents are not proof of correctness or deployment. Proposed paths/interfaces/targets are explicitly labeled. Before implementation, changed affected paths since this baseline must be reinspected; the entire audit need not be repeated.
