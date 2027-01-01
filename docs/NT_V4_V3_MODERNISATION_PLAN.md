# NT V4 — V3 Modernisation and Controlled Migration

## Development roadmap

**Development resumed · 2027-01-01 07:07 UTC.** The user approved A1 governance and test
coverage remediation beginning with GAP-01.1, read-only branch inventory A and structural
decisions for the next 24 working hours following this sequence. Apply §20.23 exclusions.
No status, CI result or structural decision authorizes operational intervention or branch cleanup.

**Current decision:** [Mandatory security phases before deployment](#mandatory-security-phases-before-deployment) approved; documentation pause superseded for the development scope above. PF11.1 synthetic minute actor and Spot account comparisons are accepted offline on `codex/nt-v4-m2b1-validation`. Neither fixture authenticates a deployed strategy or a venue account. G-CORE remains open. The PF8.1 baseline `08ca383d03e19d4b710f3f3239252a8264655343` passed [push run 51222974960](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51222974960) across all five required jobs. Independent review then identified gaps outside the original test coverage. Historical receipts cover only the named revisions.

**Design boundary.** Preserve one immutable strategy deployment per isolated account and credential scope.
Manager records durable commands and reads projections. Only the owning LiveNode routes authorized actions
through native risk and execution. Account observations feed the journal and reconciliation. Preserve
strategy behavior, financial history and protective coverage. Keep platform and strategy sources separately
locked, with one versioned installer. Retain V3 as a fenced fallback through observation.

**Source authority.** For this revision the fleet lock and fleet checkout select
`bb498649f9ecee152c397d2d7f8a731496609905`. The CI dependency checkout uses
`69db9b679cea0276ddbf13fb6698cf4cd9ca93fa`. Verify both roles independently against
[the lock](../config/v4/fleet.lock.yaml) and [workflow](../.github/workflows/ci.yml) on every candidate.
The December 2 strategy snapshots in §2 describe historical evidence. Reject swapped roles, stale
pins or any mismatch with approved trees. These references do not attest a running account.

### Execution order and evidence owners

Read down this table for the only development sequence. [§20.3](#203-dependency-ordered-task-records)
defines the tasks, [§20.4](#204-completion-gates) defines the cumulative gates and
[§20.5](#205-verification-command-registry) supplies verification commands.
The [security phases](#mandatory-security-phases-before-deployment) constrain each affected task.
[A0–A6](#audit-remediation-and-cutover-acceptance) collect its proof and
[A–D](#final-milestone--one-protected-platform-branch-and-one-installation-package) track delivery.
All underlying acceptance criteria, negative tests, independent approvals and stop rules remain mandatory
at their stated scopes. §15 maps features to this sequence. Dated receipts prove only their named scope.
On conflicting evidence stop and reconcile before proceeding.

| Step and owner | Work and dependencies | Required exit and handoff |
|---|---|---|
| 1 · Governance and operations | Establish A0 custody and A1 authority. Reconcile PF0, GAP-01 and GAP-07 inventories. Start branch inventory A and preserve every tip. | G-SOURCE for the exact revision. Carry later integration, release and transfer cases forward by ID with an owner and due gate. |
| 2 · Platform and security | Establish PF1 contracts and every static dependency of G-CONTRACT. Apply security phases 1–5 and A2–A4 as interfaces become available. | G-CONTRACT before writers or effects. Keep contract, installed behavior, rehearsal and live permission separate. |
| 3 · Execution, accounting and operations | Complete PF2–PF11 in §20.3 dependency order. Extract the shared decision before joint PF5.3/PF6.1 acceptance. PF10.1 consumes interfaces through PF9.1. Its isolated graph enables final PF9.2 evidence. PF9.2 cannot block graph creation. | G-CORE requires clean-host synthetic end-to-end proof including recovery, monitoring and security. PF11.1 offline receipts alone leave it open. |
| 4 · Data and strategy owners | Obtain separate acquisition authority and satisfy SC1.0 Task 13 P1Y for G-EXTERNAL. After G-CORE prove SC1.1 S11 Spot NETTING, then SC1.2 S3/S4/S5/S6/S8 and S1 V1C Futures HEDGING individually under the required approvals. | Require G-CORE and G-EXTERNAL. Prove SC1.3 onboarding for the selected fleet. Additional venues need their own approved scope. Apply SC1.4 only under §13. |
| 5 · Release and fleet owners | Complete inventory A and build B before fleet freeze. Validate all precompiled wheels before GitHub upload and reject target builds. Bind executable bytes, schema, strategy and configuration hashes, account references and target artifacts. Keep credentials external. | At G-STRATEGY freeze the immutable non-production fleet release candidate (RC). A material change starts a new RC and repeats affected gates. |
| 6 · Strategy and release reviewers | Obtain separate SC1.5 Demo/Paper authorization and pass on that RC. CO1.1 approves unchanged qualified scope. Complete A5 and C candidate checks on those bytes, including online and preloaded offline installation and populated upgrade recovery on both architectures. | G-RELEASE requires all candidate evidence. With separate release approval promote identical bytes and complete C stable download and installation verification independently of transfer rehearsals. |
| 7 · Migration and recovery owners | Require C stable and current V4-0.4 attestation before CO1.2 read-only shadow. A6 consumes both the stable receipt and shadow evidence, conducts CO1.3 in both directions and issues the signed transfer index. | Decide G-CUTOVER only after full reconciliation, protection continuity, exclusive ownership and fallback proof. No live action follows automatically. |
| 8 · Account and operations owners | Obtain separate CO1.4 live authorization. Quiesce shared V3 globally, fence the old writer and activate isolated accounts sequentially under §16. Fence the successor and reconcile later facts before reversal. | Retain the qualified V3 fallback through accepted observation. Require explicit V3 retirement and restore-tested archives before D. |
| 9 · Repository owner | Refresh inventory and dependencies. Obtain separate deletion approval for exact tips and apply D in reviewed batches. | Verify one protected platform main, recoverable retired tips and installation independent of working branches. |

### Historical evidence and navigation

For design and migration rules see [architecture](#6-proposed-architecture),
[accounting](#7-accounting-specification), [lifecycle](#8-strategy-lifecycle-and-controls)
and [exclusive transfer](#16-migration-execution-exclusivity-and-rollback).
For exceptions and outstanding tests see the [GAP-01 register](#gap-01-evidence-register).
The following dated receipts retain their original scope. Use the roadmap above for current authority.

**PF7.1 exact-head acceptance:** implementation `0891ca84677dc1a7fce4d4f48eabdd458ea14c5d` and coordinator closeout `a73b826b97c0c7b5ef1989b220c77362e4776c3f` are accepted by exact-head push/PR runs `50935250172`/`50935257637` and `50944421726`/`50944429675`; all four runs are terminal-success across all five required jobs. PF7.1 remains bounded static/non-live. PF6.1 historical acceptance remains recorded below.
**PF6.2 exact-head acceptance:** bounded static/non-live correction commit `ca32af998afc640403c7c285e032efce897060a6` is accepted by exact-head push run `50714031800` and pull-request run `50714037440`; both are terminal-success across all five required jobs. Documentation/lock-only coordinator receipt `15154c4ea19dd6df092b9197c0279248c4aa1ce8` is accepted by exact-head push run `50721950590` and pull-request run `50721954836`; both are terminal-success across all five required jobs. The prior `bc2651d0f3576a51555c292bb502f632855e75fa` dependency-light `fastapi` collection failure remains retained as a real portability receipt. PF6.2 remains bounded static/non-live and has no runtime effect.
**PF6.3 exact-head acceptance:** bounded static/non-live implementation commit `25781fccc1697745db9873cd9b52122cfccf5d5f` is accepted by exact-head push run `50788380129` and pull-request run `50788387539`; both are terminal-success across all five required jobs. PF6.3 remains bounded static/non-live and has no runtime effect.
**PF7.2/PF7.3 exact-head acceptance:** bounded static/non-live implementation commit `647e727656907a6da83448271a6c339c08b9fbd2` and coordinator receipts `f0598b9c763e85d28904bb4f22af284e1d52931a`/`1df6d876283ff833853eb7dbc7ec55f17b05ab4c` are accepted by exact-head push/PR runs `50972493174`/`50972497819`, `50983861981` attempt 2/`50983867885` and `51002125997`/`51002132507`; all required jobs are terminal-success at the full final SHA. PF7.2/PF7.3 remain bounded static/non-live and have no runtime effect.

**PF8.1 exact-head acceptance:** bounded static/non-live implementation commit `8f9b8604702ffa9b7fa8076f393eea1aa832ace6` and coordinator receipt `79ea79574fc91b56ecd0c6edf06831b67ab60e9a` are accepted by exact-head push run `51213123926` (`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51213123926`), event `push`, terminal `success` across all five required jobs: `Classify baseline v2 CI route`, `m2b-fixture-contract`, `Lint scripts + compose`, `Migration test suite` and `Accounting release contract`. PF8.1 remains bounded static/non-live and has no runtime effect.


**Status:** consolidated platform-first development plan; PF0, PF1.1, PF1.2, PF1.3, PF2.1, PF2.2, PF3.1, PF3.2, PF3.3, PF4.1, PF4.2, PF5.1, PF5.2, PF5.3, PF6.1, PF6.2, PF6.3, PF6.4, PF7.1, PF7.2, PF7.3 and the original PF8.1 have prior CI receipts for bounded static/non-live evidence; the PF8.1 correction is implemented-verified within §20.22. PF9.1/PF9.2 are implemented-verified within the read-only loopback scope of §20.23. PF10.1 offline checks are implemented-verified within §§20.24–26; PF10.2 offline checks are implemented-verified within §§20.27–28.1. The PF10.1 corrections in §§20.28.2–3 are implemented-verified. PF10.3 offline synthetic monitoring is implemented-verified. PF10.2 synthetic transport is implemented-verified. PF10.1 independent review and CI evidence checks are implemented-verified. PF2.1 configuration isolation is implemented-verified. PF2.2 fixed-window evidence correction is implemented-verified. PF3.1 execution journal corrections are implemented-verified. PF3.2 lifecycle evidence correction is implemented-verified. PF3.3 native restart correction is implemented-verified. PF4.2 persistent stop correction is implemented-verified. PF4.1/PF5.3 structural admission correction is implemented-verified. PF5.1 journal arithmetic correction is implemented-verified. PF5.2 calculator correction is implemented-verified. PF4.1/PF5.3 launch and calculator evidence correction is implemented-verified. PF6.1 native reconciliation correction is implemented-verified. PF6.2 recovery readiness correction is implemented-verified. PF6.3 recovery replay correction is implemented-verified. PF6.4 restore evidence correction is implemented-verified. PF7.1 projection and receipt correction is implemented-verified. PF7.2/PF7.3 operational evidence correction is implemented-verified. PF2.2 readiness material correction is implemented-verified. PF8.1 supervisor and onboarding correction is implemented-verified. PF2.1 host identity and instrument selection is implemented-verified. PF5.2 synthetic capital and gross comparisons are implemented-verified for intact records only; the record-shape correction in §§20.105–105.1 is implemented-verified. PF4.1/PF5.3 synthetic host and gross proposal comparison (§§20.97, 20.100 and 20.104–104.5) is implemented-verified. PF10.1 synthetic manifest, platform and wheel checks (§§20.83, 20.83.1, 20.89, 20.95, 20.109 and 20.110–110.2) are implemented-verified. PF10.2 offline archive, stop, client and preservation checks (§§20.86–86.1, 20.93–93.3, 20.102–102.1, 20.107–107.1 and 20.111–111.1) are implemented-verified. PF10.3 synthetic platform, relay, role probe and image identity checks (§§20.92, 20.98, 20.108–108.1 and 20.112) are implemented-verified. The PF3.1 relocated bridge test (§§20.31.5–6) is implemented-verified. PF6.1 synthetic account coverage (§§20.94.1–2) is implemented-verified. PF3.2/PF8.1 supervisor-owned Resume (§20.103) is implemented-verified. PF3.3 pending protection (§20.32.2) is implemented-verified. PF4.1/PF5.3 account coverage and source identity (§§20.113–113.1) is implemented-verified. PF10.2 offline platform metadata (§§20.115–115.1) is implemented-verified. PF8.1 synthetic source and config comparison (§§20.116–116.1) is implemented-verified. PF10.3 responder and probe role comparison (§§20.117–117.1) is implemented-verified. PF10.1 separate manager projection layout (§20.118) is implemented-verified. PF10.3 role-owned readiness listener (§§20.120–120.1) is implemented-verified. The PF11.1 synthetic native harness (§20.30 and related sections through §20.106.2) is implemented-verified offline. PF11.1 Spot account comparison (§§20.114–114.1) is implemented-verified offline. PF11.1 synthetic minute actor comparison (§§20.119–119.1) is implemented-verified offline. None of these qualifies a signed release or a host. `G-CONTRACT` retains the accepted static evidence and authorizes no effects; no schema adoption or production runtime is implemented; M2B.1 remains an unmerged, non-release candidate; runtime qualification, strategy compatibility, release, deployment and cutover remain incomplete or separately unauthorized.
**Audit dates:** original evidence audit 2026-12-02; integrated read-only re-audit and plan reconciliation 2026-12-08; PF1.1 closeout, PF1.2 scope amendment/implementation, PF1.3 scope discovery/amendment/static implementation, PF2.1/PF2.2 offline implementation, PF3.1 discovery/implementation and PF3.2 correction 2026-12-10–2026-12-11; PF4.1/PF4.2 and PF5.1 bounded static implementation/closeout 2026-12-15–2026-12-16; PF5.2 approval and bounded implementation 2026-12-16; PF5.3 approval and bounded implementation 2026-12-17; PF6.1 approval, implementation and exact-head acceptance 2026-12-20; PF6.2/PF6.3/PF6.4 approval, implementation and static verification 2026-12-21; PF7.1/PF7.2/PF7.3 approval, implementation, coordinator closeout and exact-head acceptance 2026-12-22; PF8.1 approval, implementation, coordinator closeout and exact-head acceptance 2026-12-23 (Asia/Dubai)
**Coordinating owner:** lead agent `/root`
**Current platform main:** `Nautilus_Trader_V3` remote `main@31176d2b5eba2296f90227227a68d0dce847a92f`
**Cutover hold.** [Audit remediation and cutover acceptance](#audit-remediation-and-cutover-acceptance) is mandatory. No remediation is implemented by this amendment.

**Coordinator receipt state:** PF2.2 implementation exact-head push run `48695576505` and pull-request run `48695581919` completed `success` across all five required jobs. The prior coordinator receipt `7576e9a832d4fa29efdd8883ebe5dfe11c75cac0` was accepted by exact-head push run `48704330567` and pull-request run `48704336961`; final coordinator receipt `47d4571ead03467250461815145bd294c54c5822` was accepted by exact-head push run `48712164302` and pull-request run `48712169493`. All four receipt events completed `success` across all five required jobs. PF3.1 implementation/fixture correction `4ca57a2149c9d22ad5ba67c3b5144867edd20e78` is accepted by exact-head push run `48777190720`; coordinator documentation receipt `fdb32acbfaf1d6f807ab79181f6bf04b94e7f901` is accepted by exact-head push run `48788405456`. Both PF3.1 events completed `success` across all five required jobs. PF3.2 implementation/correction `29c99d1d9ac859836c972ff9c5363fb0e1634f1d` is accepted by exact-head push run `48830169276` and pull-request run `48830182428`; coordinator receipt `2bf22f5ec817916a623aa5e34a117480790d7009` is accepted by exact-head push run `48841649386` and pull-request run `48841659877`; final coordinator documentation/lock reconciliation `2819deebb8e827c189632a35f7f150ef7d9104e1` is accepted by exact-head push run `48853996053` and pull-request run `48854007884`, all six PF3.2 events completed `success` across all five required jobs. PF4.1 coordinator receipt `49ae4bb96a569ca7edf40bd3c439432d951df9ef` is accepted by exact-head PR run `49602442264` across all five required jobs; its push run `49602423873` is retained as an external Playwright/Ubuntu 26.04 apt HTTP 403 incident. PF5.2 coordinator receipt `d4cbb4beb5034908102607e2ea6f259e07130633` is accepted by exact-head push run `49828229249` and pull-request run `49828249605`, both terminal-success across all five required jobs. The PF1.3 implementation runs `48490691371` and `48490697635`, coordinator receipt runs `48502290036` and `48502298297`, and PF1.2 receipt closeout runs `48474791999` and `48474785874` remain accepted across all five required jobs.
**PF1.3 implementation state:** the approved `.github/workflows/ci.yml`, `config/v4/fleet.lock.yaml` and `README.md` additions select, hash-bind and document the five static tests. The six PF1.3 contract/test paths are implemented-verified at `4b38ca2f89248364b186a625144a1d297a98ddb7`; coordinator receipt `80f3d4641ba237a0af4000d1b1802fe73a90d722` is pushed and exact-head CI-green. Focused static tests pass `8/8`, the broader non-live regression passes `77`, source-lock passes `156`, independent review approved, and no runtime effect exists.
**PF2.1/PF2.2 implementation state:** PF2.1 is implemented-verified at `d6de36952eb6fd902c56c6434bfc86abcc6369a6` with exact-head push run `48542314267` and pull-request run `48542323756` green across all five required jobs. PF2.2 is implemented-verified at pushed `1ac2d420af8baa9c06c5a16f2ff0844fbdddbf96`; exact-head push run `48695576505` and pull-request run `48695581919` completed `success` across all five required jobs. The focused readiness gate is `30 passed`, the full M2B/PF2.1/PF2.2 regression is `1123 passed`, and the source-lock/plan/PF2 gate is `204 passed`. The readiness seam is offline/static, consumes evidence from existing validation/catalog authorities, and does not enable acquisition, credentials, database, Docker, exchange, deployment, release or cutover.
**PF3.3 implementation state:** PF3.3 is implemented-verified at `d5714031d3fca85c7ba75f09aaccb18e852f264b`; exact-head push run `48900788908` and pull-request run `48900797619` completed `success` across all five required jobs. The focused suite is `27 passed`, the final bounded static gate is `273 passed`, and independent adversarial review approved the frozen snapshot. The pure native-state/restart seams preserve native identity and protection correlation, fail closed on uncertainty or unsafe state, and have no database, credential, venue, Docker, deployment, release or cutover effect.
**PF5.1 implementation state:** PF5.1 is implemented-verified static/non-live at correction/acceptance commit `ef3726c06398b259a9b9d16fac99d39e48c2a8ac`; exact-head push run `49763872104` and pull-request run `49763882828` both completed `success` across all five required jobs. The documentation/lock-only coordinator receipt `50cf594bc746ff1f591d33fe7201321a7c18df9d` is accepted by exact-head push run `49776990725` and pull-request run `49777002253`, both terminal `success` across all five required jobs. Focused PF5.1 evidence is `15 passed` (`16 passed` including the corrected Task 4.7 manifest assertion), the prior bounded accounting/PF3/PF4 regression is `213 passed`, and the final broader regression is `237 passed` with four separately maintained strategy-source cases deselected after those cases reproduced pre-existing manifest/missing-file drift. Source-lock is `156 passed`, and documentation/traceability/governance is `29 passed`. Independent review findings were converted to RED coverage and corrected; the exact release-lane amendment changes only the existing ledger build-input hash. Ruff check and focused-test formatting pass; the legacy mixed-style ledger file was not wholesale reformatted. The seam is static/non-live and has no database, credential, venue, Docker, deployment, release or cutover effect.
**PF5.2 implementation state:** PF5.2 is implemented-verified for the exact bounded paths in section 20.14 at amendment commit `1521851c398bd886f03dd32e96db57c1ccfd32e5`. The pure calculator/test/fixture/spec and read-only report/export adapter are present; focused GREEN is `16 passed`, the approved manifest correction is `1 passed`, the final bounded static gate is `368 passed`, and independent adversarial review found no blocker after correcting incomplete-status propagation for unknown capital/margin metrics. Exact-head push run `49816605450` is terminal-success across `m2b-fixture-contract`, `Classify baseline v2 CI route`, `Lint scripts + compose`, `Migration test suite` and `Accounting release contract`. Same-SHA PR run `49816626609` is retained as terminal failure only at Playwright OS dependency installation after HTTP 403 from the Ubuntu 26.04 Microsoft apt repository; its other four jobs are green and no repository assertion failed. Documentation/lock-only receipt `d4cbb4beb5034908102607e2ea6f259e07130633` is accepted by exact-head push run `49828229249` and pull-request run `49828249605`, both terminal-success across all five required jobs. The calculator is journal-derived, exact-Decimal and fail-closed for stale/incomplete evidence; it does not read `live_trades`, JavaScript state, a database or a venue.
**PF5.3 task state:** the user approved the exact bounded static/non-live paths in section 20.15, and PF5.3 is implemented-verified at `9155139339cac0bf4a5ba1bf6c5173b52638fa7e` with coordinator closeout `8db6edf65a594730dad930bb043d7aceb03d37c0`; exact-head push/PR runs `49938590980`/`49938599158` and closeout runs `49964311432`/`49964317056` are terminal-success across all five required jobs. No PF5.4+, runtime, database, credential, exchange, Docker, release, deployment, production or cutover action is authorized.
**Historical canonical platform audit baseline:** `main@b73eb8a54ec4bf3be64b240f77292366b5d72886`
**Historical strategy baseline (2026-12-02):** `Nautilus_Strategies` remote `main@dabda68f268b997dcb3030ca798c12eb4735370b`
**Historical CI companion (2026-12-02):** `6459d02e87c91940a77d3e11556e36595e1b28d8` (74 unmerged commits ahead of strategy `main`)
**NautilusTrader base:** upstream `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb`

This document is the single V4 audit, requirements, architecture, accounting, implementation, and migration plan. It distinguishes verified implementation, unmerged candidate work, approved design, and proposed work. The first-batch, PF2, PF3.1, PF3.2, PF3.3, PF4.1, PF4.2, approved PF5.1, approved PF5.2, approved PF5.3, approved PF6.1, approved PF6.2, approved PF6.3, approved PF6.4, approved PF7.1 and approved PF7.2/PF7.3 paths authorize only the exact paths and static/non-live checks recorded in sections 20.6–20.21; they do **not** authorize GitHub-setting mutation, schema execution, database access, release, deployment, provisioning, exchange, account, credential, production-data, migration, or live-trading changes. Section 20 is the sole current execution ordering; the original `V4-*` phase IDs in section 15 remain the requirements and traceability ledger.

Path shorthand used below:

- `[P]` = `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/source-origin-main-b73eb8a`
- `[S]` = `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/source-strategies-main-dabda68`
- `[SC]` = `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/source-strategies-ci-6459d02`
- `[U]` = `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/upstream-nautilus-v1.224.0`
- `[V4]` = `/home/neelesh/.config/superpowers/worktrees/NT-V3/nt-v4-m2b1-validation` at the exact commit stated above unless a later evidence row explicitly names another SHA

Line references to `[P]`, `[S]`, `[SC]` and `[U]` are to immutable snapshots. `[V4]` references are commit-bound and must be refreshed after concurrent development. Proposed paths and commands are marked **proposed**.

## 1. Outcome and recommendation

V4 should be an incremental, evidence-gated evolution of the existing platform, not a greenfield trading engine. The smallest suitable target is:

> one strategy → one immutable deployment → one NautilusTrader LiveNode → one exclusive Binance account/subaccount → one credential set → one accounting pool/epoch.

NautilusTrader remains the only execution engine, order state machine, position book, portfolio, and pre-trade risk pipeline. V4 adds a narrow account authority/admission boundary, append-only financial evidence and journal, durable lifecycle/recovery commands, read-only projections, and operational controls around that kernel.

The recommended source structure is an isolated V4 branch/worktree in the existing platform repository plus the existing separate strategy repository, bound by a checked fleet lock. This preserves history and current conventions while avoiding a premature monorepo merge. A new repository would lose useful lineage and complicate V3-fix flow; a monorepo conversion would create a large unrelated migration before financial and recovery invariants are proven.

For deployment, “integrated on GitHub” means one immutable product identity across Git, GitHub Releases and GHCR—not committing binaries into Git. Source/build/install definitions remain reviewable in the two repositories; compiled patched-core wheels and install bundles are immutable Release assets; runtime images are GHCR digests; one signed release manifest binds their exact hashes to source, strategy, configuration and schema. A new machine installs that bundle without cloning source or compiling Rust.

The first implementation milestone should establish reproducible, non-live provenance and development foundations only. It must not change strategy behavior, exchange authority, production configuration, or production data. Sections 20.6–20.22 define the exact approved range.

## 2. Verified baseline and audit scope

### 2.0 Historical authority and implementation snapshot (2026-12-10)

This addendum supersedes the implementation-status claims in the historical 2026-12-02 audit without erasing that evidence. Requirement authority is the exact submitted master prompt `/home/neelesh/Downloads/NT_V4_Codex_Master_Prompt(1).txt` (SHA-256 prefix `62fe66fc`, recovered byte-for-byte from the 2026-12-02 Codex session). The earlier architecture-only choice A was subsequently superseded only by bounded task approvals. The platform-first instruction established planning and sequencing; the user's subsequent `approved` messages authorize only the exact task paths and boundaries recorded in sections 20.6–20.8.

| Evidence line | Verified state | Planning consequence |
|---|---|---|
| M2A `V4-2A.1`–`V4-2A.6` | Implemented at `66be72c`, merged to `main@31176d2`; exact-SHA CI was green. | Treat as implemented foundation, not as core-platform completion. |
| M2A.7 `V4-2A.7` | Implemented and exact-SHA CI-green on `maintenance/v3@e16afce` through PRs #154/#155. The 11 governance commits are absent from current `main` and the M2B line. | Reconcile by reviewed branch integration/re-attestation before relying on governance controls. Do not claim current-branch enforcement. |
| M2B.1 remote candidate | Tasks 1–12 and historical 14A were implemented and CI-green at `d4a238c`; draft PR #156 is unmerged. | Useful offline validation evidence only; no runtime/release claim. |
| M2B.1 local candidate | `[V4]@c05ba85` added the approved evidence-based storage amendment; `[V4]@c8bf2ea` added the reviewed PF0.2 governance/source-lock subset; `[V4]@8b70e0f` closed PF0.3's documentation, traceability and CI/runtime-source compatibility gaps; `[V4]@c76b8ee` added the platform-owned PF0.4 native-engine fixture. Exact-SHA runs `48229861275` and `48288606377` are green at `8b70e0f` and `c76b8ee` respectively. | The bounded PF0.2–PF0.4 evidence is verified, but M2B.1 and the wider platform remain candidate/incomplete. Do not infer `development_complete`, external qualification, release eligibility or deployment. |
| Accepted PF0 implementation baseline | `[V4]@c76b8ee` is 26 commits ahead of `origin/main@31176d2`; `origin/maintenance/v3...c76b8ee` diverges `11/26`, and its feature-upstream relation was `0/0` when accepted. Any newer coordinator receipt commit is documentation/lock-only and does not change the accepted product bytes. | PF0.2 is a selective integration, not a blind M2A.7 merge. Preserve the exact source and path boundaries in later work; use Git itself, not this self-referential document, for the current receipt-only HEAD. |
| Current local gates | `V4-PF0.2`–`V4-PF0.4`, `PF1.1`–`PF1.3`, `PF2.1`–`PF2.2`, `PF3.1`–`PF3.3`, `PF4.1`–`PF4.2`, `PF5.1`–`PF5.3`, `PF6.1`–`PF6.4`, `PF7.1`–`PF7.3` and the original `PF8.1` have prior receipts for bounded static/non-live evidence with their exact receipts recorded in sections 20.6–20.22. Superseded external-runner incidents remain retained transparently; no CI change was made to hide them. | `G-SOURCE` remains satisfied for the bounded source foundation. `G-CONTRACT` is satisfied for the accepted static contract evidence through the previous PF8.1 revision and authorizes no runtime effect. No DDL, database, lease, runtime, release, deployment or cutover effect occurred. |
| PF2.1/PF2.2 current evidence | PF2.1 is accepted at `d6de36952eb6fd902c56c6434bfc86abcc6369a6` with exact-head push/PR runs `48542314267`/`48542323756`; PF2.2 is accepted at `1ac2d420af8baa9c06c5a16f2ff0844fbdddbf96` only after its exact-head push/PR runs are terminal success across `m2b-fixture-contract`, `Classify baseline v2 CI route`, `Lint scripts + compose`, `Accounting release contract` and `Migration test suite`. Local PF2.2 focused `30`, M2B/PF2.1/PF2.2 `1123`, source-lock/plan/PF2 `204`, and independent review are green. | PF2.1/PF2.2 prove disabled native-host and offline data-readiness seams only; they do not prove liveness, venue connectivity, TradingNode deployment, external qualification, release eligibility or cutover. |
| PF3.1 current evidence | PF3.1 is implemented-verified at `4ca57a2149c9d22ad5ba67c3b5144867edd20e78`; exact-head push run `48777190720` completed `success` across all five required jobs. Local focused platform/writer tests pass `55`, strategy safety/isolation tests pass `24`, the final bounded governance/traceability/docs suite passes `212`, and the complete local `tests/v4/m2b` fixture suite passes `1083`. Independent adversarial review approved the frozen bytes. | PF3.1 proves a static native execution-event identity/journal seam only; database-level uniqueness, admission/recovery/restore, runtime deployment, external qualification, release and cutover remain unproved and unapproved. |
| Runtime/deployment | At `2026-12-08T06:27:46+04:00`, the only accessible Docker context (`default`, local socket on `neelesh-mini`) had zero containers, zero images, no Compose projects and no listeners on the inspected manager/database/Redis ports. Only stale networks/volumes remained. | No deployed revision, service health, command consumption, authentication behavior or browser behavior can be attributed to any checkout. Static evidence only. A separately configured remote host is neither proved nor disproved. |
| Authorization boundary | The December 23 development approval in §20.23 superseded earlier development limits and is bounded by the [current decision](#development-roadmap). Preserve task-level path ownership, isolated verification, scoped commits/pushes and exact-SHA CI. | Operational actions, authority transfers, releases, credentials, venue access and production decisions are not approved by development authority. |

The approved 2026-12-07 storage work explicitly excluded the six-month pilot and Task 13 acquisition. `development_complete`, `external_qualification_complete` and `release_eligible` remain distinct gates under the approved 2026-12-06 amendment.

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

| ID / priority | Finding | Consequence | V4 action |
|---|---|---|---|
| FND-001 / P0 | Local demo image/source/mode/restart evidence is verified, but the deployment mixes an image revision with bind-mounted dirty/candidate worktrees and lacks verified schema/account/full resolved-config identity | Repository design still cannot be claimed to describe a reproducible production release. | Replace mixed provenance with a fleet lock; obtain schema/account/config attestation before any migration rehearsal or cutover; block live release until supplied. |
| FND-002 / P0 | Shared credentials defeat venue-account ownership isolation | Cross-strategy positions/accounting/recovery become ambiguous. | Implement approved one-account-per-strategy topology; no concurrent V3/V4 authority. |
| FND-003 / P0 | Core patch manifest understates actual fork | Upgrades can silently drop safety/recovery semantics. | Exact patch register, source hashes, parity suites, removal/forward-port decision for every patch. |
| FND-004 / P0 | CI binds platform to an unmerged strategy future while deployment path is unpinned | Tests and deployments can represent different products. | Fleet lock and immutable image/config provenance. |
| FND-005 / P0 | S1 lacks the fleet command-lifecycle path, including at `[SC]` | Operator force-exit outcome/attribution differs by strategy. | Block S1 V4 release until behavior-preserving lifecycle migration and tests pass. |
| FND-006 / P1 | S1 names two materially different variants, and dynamic Futures margin/leverage currently uses a direct signed helper | A commit-only binding cannot prove S1 behavior; an unconstrained helper could become a second venue authority. | Bind exact class/config/hash and variant-specific parity; migrate dynamic configuration into the native adapter or retain only the bounded non-order LiveNode exception in section 6.5. |
| FND-007 / P0 | Schema delivery is split between Alembic and fresh-install-only `postgres/init` | Upgrade state can differ from a fresh database; SQL 57/58 presence is not rollout proof. | One forward migration authority for V4; inventory/stamp existing schemas and test upgrade + fresh install + downgrade refusal. |
| FND-008 / P1 | Accounting is substantive but runtime enforcement is not proven on canonical strategy main | A correct ledger may not gate order entry. | Integrate only through a verified single admission seam; keep execution in Nautilus. |
| FND-009 / P1 | Venue publication completion is unknowable | Query-end cursors can produce false completeness. | Preserve `UNSETTLED`; require complete page/gap evidence; time raises severity but never manufactures completeness. |
| FND-010 / P1 | UI still has legacy projections and command success can precede trading outcome | Operators may act on estimates or queued intent. | Server-side authoritative projections, explicit freshness/unknown states, command lifecycle receipts. |
| FND-011 / P1 | One admin principal, browser-visible JWTs, TLS-dependent Secure cookie, broad manager operations credential | Excessive blast radius for financial controls. | RBAC, HttpOnly-only session, TLS hard requirement, least-privilege roles, recovery/cutover approval policy. |
| FND-012 / P1 | Production override claims image-only but omits several locally built services | Tagged deploy is not reproducible. | Publish or explicitly vendor every runtime artifact; digest pin the resolved topology. |
| FND-013 / P1 | Playwright specs are installed but not executed in CI | UI control and stale/error semantics lack automated browser proof. | Add CI invocation and mandatory screenshot verification in Phase 6. |
| FND-014 / P2 | README/Compose say CDC translator was removed, while architecture/runbooks describe it as permanent | Operators can follow invalid replay/recovery instructions. | Remove/archive stale translator operations; use Redis only where a verified consumer/native cache requires it. |
| FND-015 / P2 | Data/catalog helpers exist but complete dependency declarations/backfill/integrity orchestration are uneven | Strategy onboarding remains manual and drift-prone. | Explicit per-strategy dependency manifests using existing conventions; no speculative inference engine. |
| FND-016 / P2 | No measured Python bottleneck justifies additional Rust | Premature native work increases fork/FFI cost. | No new Rust; profile later and require benchmark/correctness evidence. |

The 2026-12-08 re-audit adds the following consolidated findings. These rows group symptoms that share one authority boundary or corrective task; the detailed evidence and fixes are mapped in section 20.

| ID / priority | Consolidated finding and verified evidence | Required correction |
|---|---|---|
| FND-017 / P0 | V4 is not a production runtime. Production-scope search finds no `ntv4.validation` import; `deploy/v4/compose.dev.yml` is a disposable validation-only graph; production Compose remains V3; the accessible Docker context has no running deployment. | Build and qualify a native Nautilus execution host and production graph only after the source/schema/ownership contracts are approved. Until then, every V4 runtime/UI/deployment claim is **unverified**. |
| FND-018 / P1 | Lifecycle control semantics are disconnected: Start queues a command that an offline runner cannot consume; Stop is cooperative but UI copy promises a container stop; `reconcile_now` is acknowledged without a reconciliation consumer; pause/resume persistence warnings can be marked successful; the CLI defaults to port 8000 while Compose binds 8095. | Introduce one durable desired-state/lifecycle state machine, real consumers and outcome receipts; make API/NUI/CLI semantics identical and fail closed. Preserve separate explicit reducing/flatten operations. |
| FND-019 / P1 | V3 operational tooling is not a safe V4 install/upgrade/restore path: shutdown does not quiesce or reconcile; restore omits accounting writers and can restart an old DB without venue deltas; upgrade loses provenance and has a function-order/rollback defect; readiness checks only the manager. | Replace with staged, receipt-bearing install/upgrade/quiesce/backup/restore/rollback flows that preserve post-backup and post-cutover facts and verify every writer, consumer and financial invariant. |
| FND-020 / P1 | Compose/release topology is internally inconsistent: external network names split (`strategy-net` vs `nt-v3-strategy-net`); production override retains four local builds/mutable tags; dev manager build context is structurally wrong and exposes its port broadly; updater/relay lack healthchecks and monitoring omits services. | Define one digest-only V4 graph, exact network trust zones, correct build contexts, complete health/readiness/monitor coverage and clean-host rendering/build tests. |
| FND-021 / P1 | Consequential control security is incomplete: direct `/admin/container/{name}/stop` accepts a mutable proxy-visible name outside the exact-ID/recovery guard; all password logins become `admin`; recovery operations are process-memory state. | Add scoped RBAC, exact immutable target binding, durable operation records, reauthentication/approval for consequential actions, and least-privilege container authority. |
| FND-022 / P1 | The V4 NUI is not implemented. Foundation and M2B reuse the V3 static tree; accounting reset hardening is the only committed candidate delta. Reconciliation `View` is unwired and some Decimal values are converted to JavaScript `Number`. No UI endpoint existed for required Playwright capture. | Build versioned authoritative API projections first, then complete the V4 operational NUI with explicit queued/running/succeeded/failed and fresh/stale/unknown/error states; run the screenshot protocol against an isolated deployment. |
| FND-023 / P1 | At the audit baseline, `[V4]@c05ba85` lacked exact-SHA CI, two approved storage documents failed the README gate, and the shared checkout contained ignored runtime dirt. PF0.3 closed the documentation/source compatibility gaps at `8b70e0f`; exact-SHA run `48229861275` is green. | Retain the controlled-clean verification and exact-SHA receipt. This closes the bounded PF0.3 finding only; it does not authorize Task 13, the six-month pilot, release or deployment. |
| FND-024 / P2 | Operational documentation is materially stale: service counts, proxy mutability, CDC wording, stop/data-loss guidance and proposed V4 commands do not match current code/config. | Make generated/resolved topology and tested command receipts the documentation source; update README, operations guide, runbooks and handover in the same task as each verified change. |

Verified reuse remains substantial: PostgreSQL-backed command enqueue/lease/CAS completion is durable; `force_exit` has a real bridge/message-bus/projection path; guarded recovery validates exact targets; native `ParquetDataCatalog`, `BacktestEngine`, TradingNode, order/position state and Binance adapters are real capabilities. The plan therefore fixes the missing wiring and authority boundaries rather than replacing proven V3 or native NautilusTrader machinery.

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
| DOC-01 Docs/tests/continuity | README, extensive docs/runbooks/tests; this canonical plan plus `AGENT_MEMORY.md`/`SESSION_MEMORY.md` now exist | **Partially complete.** PF0.1 reconciled the plan/memory set and PF0.3 closed the two storage-authority links/statuses at exact-SHA green `8b70e0f`; broader CDC/release/operations wording remains owned by later task closeouts. | **Consolidate.** README + this plan + one operations guide + two memory files + changelog. Archive stale docs with redirects and update status only with the verified change. |
| RUST-01 Selective Rust | existing vendored Rust/Cython core; no profile evidence | **Not found in inspected scope** for a new V4 bottleneck. | **Defer.** Reuse existing native engine. New Rust requires profile, Python alternative, FFI contract, differential tests, and benchmark. |

## 5. Requirements resolution

### 5.1 Resolved by verified code or approved documentation

- **Modes:** simulation/backtest and live/dry-run conventions exist. V4 development begins simulation/disposable-local, then Binance demo/paper only after a separate non-production gate. Live requires explicit cutover authority.
- **Venue/products:** current code is Binance-centric. The approved design requires isolated accounts, Binance USDT-M Futures for S1/S3/S4/S5/S6/S8, and S11 Spot on a dedicated account, initially on one Compose host; S1 V1C is selected. Runtime equivalence remains unverified. Margin trading is unsupported by the pinned adapter and out of scope; S2/S7/Coin-M/other exchanges are approved launch exclusions.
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

### 5.3 Remaining decisions and closed authority

Section 18 records one partially unresolved runtime-identity question and the closed launch-scope, accounting/target, lifecycle and architecture decisions. Work can proceed only within an approved task range; rehearsal/cutover remains blocked by missing deployed-runtime evidence. Release is blocked on proof of reviewer independence, current branch/tag protection re-attestation, and an independently provisioned trust key for the designated custodian `neelesh`. §20.24 records the user’s reviewer, offline signing and bundle decisions. `V4-PF1.3` records static configuration-only undeploy semantics. Runtime implementation and use still require explicit approval. Strategy qualification must decide whether S1 dynamic margin/leverage is fully native or needs a bounded reviewed exception.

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

These are logical modules, not mandatory services. Under the approved initial single-host topology, proposed Compose units are: Postgres, Redis only for verified native cache persistence, manager, data updater/catalog, health/alerting, backup scheduler, one LiveNode per strategy, and one current coordinator image per account. No distributed coordinator is proposed.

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

`V4-PF1.1` now provides the implemented-verified **static design contract** in `docs/superpowers/specs/2026-12-08-v4-pf1-schema-identity-contract.md`, accepted at `ea530bd3db4223d2374f287180ce8b9823a800cf` by exact-SHA run `48422330849`. It binds all 57 init sources and the linear 001–018 Alembic graph, 597 source-declared identities, 149 ordered function/procedure lifecycle projections and 749 declaration-context scalar records. Callable drops/replacements, nested named SQLAlchemy constraints, decimal precision, absolute-instant versus duration units, legacy non-authoritative floating time fields, source checksums and the exact-018 reader window are test-bound. Owner/ACL profiles and source/parent dependencies are deliberately target/static evidence, not measured catalog truth. `allowed_adoption_states` is empty: SQL 57/58 still lack upgrade revisions, the init authorities contain a known conflict, and no restored-copy catalog fingerprint, adoption path, compatibility matrix or populated rollback rehearsal has run. PF1.1 therefore completes neither legacy `V4-1.2` adoption implementation nor any database gate; those effects remain separately task- and environment-authorized.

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

Pending-entry behavior is closed by the 2026-12-02 decision: `pause_entries(cancel_pending=false)` is the compatibility-preserving default, and `pause_and_cancel_entries` is a distinct explicit command. PF1.3 defines configuration-only undeploy as a static contract. Require a stopped deployment with no orders, positions, protective obligations or uncertain commands. Deny unknown state. Preserve immutable configuration, journal, state, logs and audit history. Require independent installed proof of zero exchange effects before any separately authorized use. No implementation may infer flattening, deletion or command disposal.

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

The [mandatory security phases](#mandatory-security-phases-before-deployment) govern V4 acceptance. Reauthentication cannot replace a required second approver.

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
- `NT-V4-<version>.tar.gz` as the sole operator download, selecting signed internal payloads such as `nt-v4-<version>-online-linux-{amd64|arm64}.tar.gz` containing installer, digest-pinned Compose/config examples, manifest, checksums, signature/public verification material and SBOMs;
- required before final cutover rehearsal: `nt-v4-<version>-offline-linux-<arch>-<component>-partNN.tar.zst` OCI archives, each below 1,900,000,000 bytes, plus an index/checksum manifest;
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

GitHub-native private-repository artifact attestation is not available on the observed plan. Until Enterprise Cloud or another approved signer exists, release eligibility requires immutable protected source/tag/release controls plus a separately verified release-manifest signature. Offline signing and separate public-key distribution are selected in §20.24. The named custodian is `neelesh`; independent key provisioning remains outstanding; warnings or unsigned manifests are not production proof.

The verification key is a trust root, not just another release asset. Its exact fingerprint must be approved and provisioned out-of-band on the deployment host (and pinned in protected source/installer policy) before the first install. A key downloaded only beside the bundle cannot authenticate that bundle. Rotation requires a transition signed by the old key or a separately approved break-glass ceremony; the installer rejects an unknown key even when GitHub download/checksum succeeds.

### 12.7 Fresh-machine installation, upgrade and rollback layout

Based on the approved current one-host Docker/Compose method, the proposed primary production installation target is Ubuntu 24.04 LTS x86_64 with Docker Engine and the Compose plugin. Linux arm64 is supported only after the same clean-host gate passes. Native Windows deployment is not proposed; its wheel remains a developer/compatibility artifact.

Online installation comes first. A target machine downloads one online bundle from an exact private GitHub Release or receives the offline bundle required before final cutover rehearsal. It does not clone either source repository and needs no compiler, Rust, Python, Node, npm or Git. Proposed Linux layout:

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

This table is the original requirement and feature ledger. It is retained so no approved capability disappears, but its old phase order is superseded by the dependency-ordered platform-first execution roadmap in section 20. Every task follows focused discovery → minimal implementation → relevant tests → adversarial/code/reuse review → isolated target verification → documentation/handoff. Implementation-bearing rows use **proposed** (no implementation authority), **implemented-candidate** (code exists but required integration/review/CI/deployment gates are incomplete), **implemented-verified** (the stated bounded artifact and checks are complete), and **deployed-verified** (the exact revision has passed its named runtime gate). Planning/audit-only rows may instead say artifact complete, partially complete or design gate satisfied and name the open evidence. No V4 task is currently deployed-verified.

| ID | Objective and verified locations | Dependencies / intended change | Acceptance and validation | Interfaces/data / rollback | Status |
|---|---|---|---|---|---|
| V4-0.1 | Fingerprint platform, strategies, engine, dependencies and worktrees | none; planning artifacts only | remote/tree/worktree/dependency commands recorded; no checkout changed | no runtime data; delete planning workspace to roll back | Complete (this audit) |
| V4-0.2 | Component/reuse/critical-path audit across `[P]`, `[S]`, `[SC]`, `[U]` | 0.1 | matrix, coverage, contradictions and test evidence present | no interfaces changed | Complete (this audit) |
| V4-0.3 | Requirements/risk/decision register | 0.2; approved subaccount audit | approved vs assumed vs unresolved separated; user review of sections 18 and 20 | no interfaces changed | Artifact complete; production identity/Q1 remains partial |
| V4-0.4 | Attest actual production runtime | operator read-only evidence: image digests, build labels, resolved config hashes, migration head, account/binding inventory, active processes/restart policies | evidence matches a source/fleet manifest; secrets redacted | read-only; no rollback | Partially complete: local demo process/image/source/mode/restart evidence captured; schema, accounts, connectivity and full resolved config remain open |
| V4-1.1 | Approve authority, module and accounting contracts | 0.3; sections 6–9 | explicit user decision recorded here and in session memory | contracts only | Design gate satisfied; implementation remains task-gated |
| V4-1.2 | Finalize schema/identifier/migration design | 1.1; `[P]/alembic/versions/011-018`, every `postgres/init` object including SQL 57/58, candidate 019 | object/checksum/owner/privilege/source inventory; restored-copy preflight, adoption/stamp/apply order, ERD/DDL, locks, fresh+supported-upgrade checks, target head and downgrade/destructive refusal approved | proposed V4 schema; no non-disposable DB action | Implemented-verified for the bounded PF1.1 static source/identity/unit contract at `ea530bd3`; adoption implementation, restored-copy/fresh-upgrade equivalence and measured catalog owner/ACL/dependency proof remain open |
| V4-1.3 | Finalize migration/cutover/rollback plan | 0.4, 1.1 | tabletop covers open orders/positions/protection/inflight events and post-cutover rollback delta | deployment/account scope | Proposed |
| V4-2A.1 | Create isolated V4 worktree/branch from revalidated main | 1.1 approval | exact base recorded; existing dirty/concurrent work untouched | Git only; remove isolated worktree/branch if abandoned | Implemented-verified in merged M2A |
| V4-2A.2 | Canonical docs/memory/change ledger | 2A.1; current docs | README links one plan/ops guide; AGENT/SESSION memory and changelog distinguish design/implementation | docs only; revert scoped commit | Implemented in M2A; current status records were stale until this consolidation |
| V4-2A.3 | Fleet source/image/config lock and verifier | 2A.1; build/release files, two repos; section 12.3 trust contract | canonicalization and stable exit classes tested; tampered remote/commit/tree/dirt/strategy variant/patch/config/image/attestation/migration pin fails; eligible manifest passes without secrets | `config/v4/fleet.lock.yaml`, verifier/API build info; development-only until signer/protected-branch trust is configured; revert files | Implemented-verified for the M2A development-only scope; current candidate gate fails on runtime dirt |
| V4-2A.4 | Exact Nautilus patch register/parity inventory | 2A.1; `[P]/nautilus_core`, `[U]` | generated delta equals checked register; every patch has owner/tests/forward-port decision | core source unchanged; docs/tests only | Implemented-verified inventory; release/package parity remains open |
| V4-2A.5 | Reproducible non-live Compose/CI foundation | 2A.3; Compose/release/locks | explicit validation env; isolated project/volumes; internal no-egress network; no runner/observer/trade credentials/secret mounts; disposable validation of **existing V3** fresh-install/upgrade only; selected suites; stale pin test fixed | `deploy/v4/compose.dev.yml`, CI; no new V4 DDL/Alembic revision; tear down only validated disposable resources, revert | Implemented-verified for disposable validation only; not a production graph |
| V4-2A.6 | Foundation adversarial/reuse review and handoff | 2A.2–2A.5 | independent review findings closed/deferred with owner; exact commands/results; no live capability | docs/test artifacts; revert milestone | Implemented-verified and merged via M2A |
| V4-2A.7 | Establish GitHub trust/governance prerequisites | 2A.6; separate admin approval; private-protection-capable plan | exported before/after settings; protected `main`/V3 maintenance/release refs; immutable releases; Actions read default/allowlist/full-SHA lock; strategy CI; CODEOWNERS/reviewer proven; an intentional blocked test and authorized bypass drill pass | GitHub settings, `.github/CODEOWNERS`, workflow/dependency policy; disable only the faulty rule from recorded export if rollback is needed; never unprotect to bypass a failing check | Implemented-verified on `maintenance/v3@e16afce`; absent current main/M2B and requires integration plus settings/rules re-attestation |
| V4-2B.1 | Integrate S11 in simulation/non-live environment | 2A, approved accounting conventions; S11 paths above | golden subscriptions/signals/sizing/orders/fills/position/accounting metrics; no network/live credentials | native APIs and proposed dependency manifest; revert adapter/config | Implemented-candidate at remote `d4a238c` plus local `c05ba85`; offline only, unmerged, local gates/CI/external qualification incomplete |
| V4-2B.2 | Prove native cache/restart and data readiness for S11 | 2B.1 | crash/restart, stale/missing warm-up, duplicate/out-of-order events; desired pause preserved | disposable Redis/PG/catalog; wipe disposable state only | Proposed/unapproved |
| V4-2C.1 | Versioned release manifest and V3/V4 Git/tag/workflow split | 2A.3–2A.7; `[P]/.github/workflows/release.yml`, release tests/docs | schema rejects mutable/missing source, strategy, patch, image, schema, installer, signer and qualification fields; V4 tags cannot invoke V3 publishing; stable promotion requires named qualified RC on same commit | **proposed** manifest schema/verifier/release workflows; revert workflow/schema commits before any tag; no published release rollback by mutation | Proposed release foundation |
| V4-2C.2 | Reproducible patched-core wheel matrix | 2A.4, 2C.1; current wheel Dockerfile/locks/three v0.A wheels | Linux amd64/arm64 + Windows amd64 metadata is custom-versioned; hashes/SBOM/build materials generated; Linux tags/auditwheel valid; Windows CPython/tooling dependencies use a platform-specific `--require-hashes` lock and clean `--no-index` verification; second-build comparison records byte/normalized-content result without claiming bit reproducibility unless proven | wheel build only; no engine behavior/dependency upgrade; discard candidate bytes on failure and issue new RC after fix | Proposed release foundation |
| V4-2C.3 | Immutable full runtime images with exact strategy/SDK | 2B.2, 2C.2; runner/strategy overlay/Compose paths | locked private platform/strategy commits, trees and selected file hashes verified; deny-by-default `git archive` context inventory built from explicit allow-lists; wheel bytes and strategy/SDK/required ops client baked; all runtime services built for required arch; tampered/extra/missing context tests fail; no product-code host mounts or compiler in runtime; SBOM/digest/labels tie to manifest | **proposed** `nt-v4-*` GHCR images and digest-only release Compose; delete only task-owned context/unreferenced failed candidates after evidence | Proposed release foundation |
| V4-2C.4 | One installer with mandatory online and preloaded offline qualification on Ubuntu 24.04 AMD64 and ARM64, including indexed split OCI archives | 1.2, 2C.3; existing installers/release tests | clean supported host with no source/toolchain verifies signature/checksums, installs exact digests, initializes fresh DB, remains non-trading/disabled; offline imports without network; permissions/receipts correct; each asset <1.9 GB | proposed `/opt`, `/etc`, `/var/lib`, `/var/log`, `/var/backups` layout and scripts; uninstall removes release code only, never state/secrets without explicit destructive approval | Proposed release foundation |
| V4-2C.5 | Clean-system upgrade/rollback and RC→stable promotion rehearsal | 2C.4, supported prior release, backup/restore | same compiled wheel/runtime bytes and OCI digests promoted without rebuild; stable metadata wrapper differences are declared/hashed; fresh/reboot/restore/upgrade/compatible rollback pass on x86_64 and arm64; post-upgrade facts preserved; immutable release cannot be overwritten; exact receipts retained | qualification environments/disposable data only; failed candidate remains prerelease, new version required | Proposed release foundation |
| V4-3.1 | Canonical journal/projection contracts | 2B, 1.2; ledger/migrations/reports | worked examples and differential projection/export tests; exact fee/funding once | accounting schema/API v1; forward compensating migration | Proposed/unapproved |
| V4-3.2 | Exclusive-account binding and minimal admission hold | 3.1; approved subaccount model; candidate 016 patterns | concurrent pending/open gross cap, negative uPnL haircut, exact IDs, crash states; no virtual-owner writes | schema + thin pre-submit gate; disable new gate/retain rows, never delete history | Proposed/unapproved |
| V4-3.3 | Lifecycle/command ownership | 3.2; manager/strategy command seams | semantics table tests, durable receipts, restart persistence, one claimant/owner | API/command schema/runner gate; desired state remains fail-closed on rollback | Proposed/unapproved |
| V4-3.4 | End-to-end event→metric proof | 3.1–3.3 | signal→intent→native order→partial fills→fees/funding→position→journal→API/export/UI fixture; invariants tie | full non-live flow; revert code, retain evidence | Proposed/unapproved |
| V4-4.1 | Typed venue completeness/evidence generation | 3.4; native readiness/fork code | pagination/partial failure/stale/crossed-generation tests; missing never equals flat | evidence schema/adapter read paths; feature flag off | Proposed/unapproved |
| V4-4.2 | Controlled recovery command and settlement state machines | 4.1; durable commands | CAS/lease/handoff, explicit terminal/no-op states, durable `UNSETTLED` episodes, pre-dispatch intent, policy/risk validation, bounded retries, postconditions | recovery/settlement schema/API/LiveNode; disable action dispatch, preserve records | Proposed/unapproved |
| V4-4.3 | Adversarial crash/ambiguity qualification | 4.2 | crash before/after dispatch/persistence, timeout, duplicate, out-of-order, cancel/fill race, DB failure, manual activity | disposable venue simulator/DB; no live actions | Proposed/unapproved |
| V4-4.4 | Restart/disconnect readiness gate | 4.3 | operator/risk stops persist; successful recon alone does not resume; exact execution authority after restart | lifecycle/health; fail closed and roll back binary only after evidence capture | Proposed/unapproved |
| V4-5.1 | Migrate S3/S4/S5/S6/S8 sequentially | 3–4; strategy golden tests | per-strategy signal/sizing/risk/exit parity and non-live recovery/accounting | strategy/dependency configs; roll back one deployment revision | Proposed/deferred |
| V4-5.2 | Migrate one explicitly bound S1 variant lifecycle without behavior drift | 3–4; S1 V1C/V1.2 callback and config evidence; approved variant binding | exact executable/config hash, modern command path, exact order attribution, force-exit outcomes; variant-specific long/short, signal, sizing, leverage and exit parity | S1/shared lifecycle; unselected variant remains out of scope; selected S1 remains release-blocked if rollback | Proposed/deferred |
| V4-5.3 | Data maintenance/onboarding automation | 2B, 5.1 | gap/backfill/interruption/retention/dependency validation and one new-strategy dry run | data/catalog/config; disable automation, retain data | Proposed/unapproved |
| V4-5.4 | Additional exchange pattern (only if required) | approved product requirement | native adapter capability matrix, simulation/paper qualification, no second framework | adapter config/binding; remove unactivated binding | Conditional/unapproved |
| V4-6.1 | Authoritative API projections/exports | 3–5 | same validated calculator/source across API/export; freshness/unknown/error contracts | versioned API; keep prior version during transition | Proposed/unapproved |
| V4-6.2 | Complete dashboard pages/analytics | 6.1 | no placeholder/live fabrication; definitions/timestamps; responsive/accessibility checks | React routes/components; feature flag/prior UI | Proposed/unapproved |
| V4-6.3 | RBAC and consequential controls | 6.1; security policy | role/CSRF/session/reauth/approval/audit tests; no JS tokens | auth/schema/API; break-glass rollback documented and audited | Proposed/unapproved |
| V4-6.4 | Browser workflow qualification | 6.2–6.3 | Playwright tests run in CI; screenshot protocol for every control/stale/error/recovery flow | test artifacts only | Proposed |
| V4-7.1 | Release qualification | all prior, including 2A.7/2C | full focused suites, security, clean-source-free online/offline install, exact manifest/signature/SBOM/wheel/image digests, backup/restore, upgrade/rollback, load/rate budget, RPO/RTO, simulation/paper evidence; no product bind mount/mutable tag; pre-existing blockers resolved | immutable release manifest/digests/install receipts; no release if any gate fails; fix through a new RC | Proposed/unapproved; no deployment |
| V4-7.2 | Isolated migration rehearsal/shadow compare | 7.1, 0.4 | code/config/schema/history rehearsal; read-only V3/V4 accounting and behavior comparisons | isolated copies/read-only venue data; discard rehearsal environment | Proposed/unapproved |
| V4-7.3 | Cutover/rollback rehearsal | 7.2 | exclusive authority proof, open order/position/protection/inflight plan, credential rotation/revocation and restart-policy proof | credentials/processes/schema; rehearse delta-preserving rollback | Proposed/unapproved |
| V4-7.4 | Live cutover | explicit separate authorization after 7.3 | all release criteria and signed operator checklist; sequential account activation | production; execute only rehearsed rollback | Not authorized |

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

A database lease/fence prevents duplicate V4 nodes, but it is not sufficient against a retired V3 process. Credential revocation/rotation plus restart-policy removal is the hard venue-authority fence. Under the approved single-host/per-account topology, no distributed coordination service is required.

### 16.3 Rollback

Rollback triggers include identity/mode mismatch, incomplete reconciliation, accounting invariant break, unknown/duplicate execution, missing protection, source/image/config mismatch, unacceptable error/latency/rate load, restore failure, or inability to prove exclusive authority.

Rollback is a controlled authority transfer, not `git revert` or old-database restore:

1. V4 enters REDUCING/non-running; capture all post-cutover commands, orders, fills, fees, funding, cash flows and configuration revisions.
2. Obtain complete fresh venue evidence and reconcile V4 journal/cache.
3. Stop V4 and revoke/rotate its trade authority.
4. If and only if a versioned V3-compatible recovery/adoption path has been designed and qualified in rehearsal, migrate/replay the post-cutover delta and independently tie it to venue evidence. Otherwise enter a controlled REDUCING/hold state and perform explicit reviewed adoption; never discard the delta by restoring an old database or promise automatic V3 resumption.
5. Rebind a new credential to the approved V3 fallback only after that compatibility/adoption gate passes; start fail-closed, reconcile, then explicitly authorize entries. If it cannot pass, remain non-running/REDUCING under the separately approved incident plan.

Schema changes must be backward-compatible through the rollback window or have a tested forward-only compatibility adapter. Historical V4 facts remain immutable even if V3 cannot display every field.

## 17. First platform-first implementation batch for approval

Historical request only. The [roadmap](#development-roadmap) governs resumption and authorization.

The exact proposed batch is **`V4-PF0.2`, `V4-PF0.3`, `V4-PF0.4`, `V4-PF1.1`, `V4-PF1.2` and `V4-PF1.3`**, executed in the dependency order in section 20.6. Section 20 contains the complete task records, commands, risks and rollback boundaries.

This batch closes source/governance/status drift, makes the current M2B evidence reviewable, and decides the schema and execution-ownership contracts needed before application work. It deliberately does **not** implement an engine host, adapter, lifecycle service, database migration, API, NUI, production Compose graph, release, deployment or runtime action. It also does not authorize a PR merge, Task 13, the six-month data pilot, M2B.2, any strategy port, any production/exchange/credential access, or any live cutover.

Approval must name these task IDs. Approval authorizes only the owned paths/actions and isolated validation defined in the task cards. Material discovery that changes a contract or requires runtime/external authority stops the batch and returns for a new decision. After this batch is reviewed, the first application-code proposal will be a separately approved `V4-PF2.*` batch using a minimal synthetic strategy—not an individual production strategy port.

### Historical milestone M2A — Reproducible non-live V4 foundation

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

Historical status correction: choice A initially approved architecture only, but a later exact prompt authorized `V4-2A.1`–`V4-2A.6`; those tasks were implemented, independently reviewed, exact-SHA CI-green and merged to `main@31176d2`. This historical milestone text is retained to show its original boundaries and must not be read as the current approval request.

## 18. Review questions and approval gate

Historical decision record. Preserve unresolved evidence requirements. No earlier approval overrides the current scope.

Please answer these together; each recommendation permits useful work without inventing production facts.

1. **Production identity/access.** What exact platform/strategy image digests, resolved configuration revision, database migration head, active accounts/processes and restart policies currently constitute production?
   **Status:** partially resolved by read-only local inspection on 2026-12-02. No live-money V3 runner was found on `neelesh-mini`; the active six-runner stack is explicitly Binance Demo Trading. Image/source/mode/process/restart evidence is recorded in section 2.1. A separate live host, database migration head, account bindings, venue connectivity and full resolved-config identity remain unverified.
   **Recommendation:** retain remote main as the code-audit baseline, but require a redacted read-only runtime attestation before rehearsal/cutover.
   **Tradeoff/dependency:** initial non-live M2A can proceed without it; migration mapping, compatibility and cutover cannot be final.

2. **Closed design decision — launch scope/topology and S1 variant.** V4 launch design is Binance USDT-M Futures for S1/S3/S4/S5/S6/S8, all bound `HEDGING`, plus dedicated Binance Spot/`NETTING` for S11, one exclusive account/LiveNode each, initially on one Compose host; S1 V1C is selected; S2/S7/Coin-M/margin/other exchanges are excluded from launch scope.
   **Status:** approved 2026-12-02 with **S1 V1C**. Current deployment equivalence remains subject to question 1 evidence.
   **Recommendation:** retain the approved narrow scope and bind every exact executable/config hash in the fleet lock; separately attest current runtime equivalence.
   **Tradeoff/dependency:** V1.2 adds bear-regime shorting and different gates/capacity/leverage, so treating “S1” as one behavior would make parity unverifiable. Multi-host/additional venues change locking, secrets, rate budgets and qualification.

3. **Closed design decision — accounting/targets.** The canonical financial roots/composite dedup key, transfer pairing, bounded capital/admission formula with positive compounding disabled, USDT reporting, signed fee/funding treatment, weighted-average Spot basis/fee rules, segmented marked-equity drawdown, precision matrix and provisional 0.001 USDT compatibility threshold, 60-second durable valuations, retention, and provisional freshness/load/RPO/RTO targets are defined in sections 5 and 7.
   **Status:** approved 2026-12-02.
   **Recommendation:** retain as V4 v1 methodology; adjust thresholds/versioned retention only from measured venue/operations evidence through an approved amendment.
   **Tradeoff/dependency:** FIFO/tax-lot requirements or stricter retention materially alter schemas, projections and historical reconstruction.

4. **Closed design decision — lifecycle semantics.** Entry-only pause is the default, pause-and-cancel is explicit, stop/restart is non-flattening, and REDUCING/flatten actions are separate and authorized while protective orders and persistent operator/risk stops are preserved.
   **Status:** approved 2026-12-02.
   **Disposition:** retain the approved behaviors. PF1.3 defines static undeploy semantics in §8. Runtime removal remains disabled pending implementation proof and explicit authorization.
   **Tradeoff/dependency:** changing pause/stop to cancel or flatten changes strategy behavior and requires per-strategy regression/recovery design.

5. **Architecture and implementation authority.** The incremental two-repository/locked-manifest architecture is approved. M2A `V4-2A.1`–`V4-2A.6` was later authorized, implemented and merged. M2A.7 is implemented on `maintenance/v3` but is not integrated into the current main/M2B line. M2B.1 is an unmerged candidate; later implementation remains separately task-gated.
   **Status:** the 2026-12-08 platform-first planning decision prioritizes generic engine/adapters, data, orders/positions, risk, accounting/journal, recovery, DB, API/NUI, containers, monitoring, security and operations before individual strategy ports. It authorizes this documentation/memory update only.
   **Recommendation:** approve the exact section 20.6 batch first, then review its evidence before any `V4-PF2.*` application-code batch.
   **Tradeoff/dependency:** this makes the platform independently verifiable with a synthetic strategy while preserving every per-strategy parity requirement for later compatibility and cutover.

Authorization meaning is explicit:

| Response/decision | What it authorizes | What it does not authorize |
|---|---|---|
| Answer to question 1 | supplying/reading redacted runtime evidence | any runtime mutation, rehearsal or cutover |
| Approval of question 2 | launch-scope/topology/S1 design decision | strategy integration, account provisioning or deployment |
| Approval of question 3 | accounting/target methodology decision | schema change, data migration or metric implementation |
| Approval of question 4 | lifecycle contract decision | sending lifecycle/recovery/exchange commands |
| “Architecture approved” without task IDs | design acceptance only | implementation |
| 2026-12-02 choice **A** | incremental two-repository/locked-manifest architecture and migration design accepted | all implementation, including `V4-2A.1`–`V4-2A.6` |
| Explicit authorization of `V4-2A.1`–`V4-2A.6` | only the isolated, non-live M2A edits/tests/containers/commits/push in the submitted M2A authorization and historical handoff | `V4-2A.7`, `V4-2B+`, `V4-2C.*`, release/settings/package actions, production/persistent schema, credentials, exchange/demo/paper/live actions, rehearsal or cutover |
| Approval of this Git/package plan | design acceptance only | `V4-2A.7`, `V4-2C.*`, GitHub settings, strategy CI edits, wheel/image build, tag, release, package publication or install |
| Contextual “proceed to next task” authorization mapped by the assistant to `V4-2A.7` | the governance/settings/workflow trust controls implemented on `maintenance/v3`; the user did not literally type the task ID, so this provenance ambiguity is disclosed | any product release/deployment or assumption that the controls exist on current main/M2B |
| Explicit authorization of `V4-2C.1`–`V4-2C.5` | release manifest, wheel/image/bundle implementation and clean non-trading qualification | live credentials, account activation, production migration/cutover or `V4-7.4` |
| 2026-12-08 platform-first planning instruction | update the canonical plan, `AGENT_MEMORY.md` and `SESSION_MEMORY.md`; define gates and an approval batch | application/runtime/schema/settings/release/deployment changes or merge |
| Explicit authorization of `V4-PF0.2`, `V4-PF0.3`, `V4-PF0.4`, `V4-PF1.1`, `V4-PF1.2`, `V4-PF1.3` | only the source/doc/test/governance reconciliation, platform-owned fixture and contract-design actions in section 20, with their isolated checks | GitHub-setting mutation, PR merge, `V4-PF2+`, Task 13/pilot, strategy porting, production/exchange/credential/runtime actions, release/deployment/cutover |
| Approval of core-platform gate `G-CORE` | acceptance that the generic platform has passed its complete isolated end-to-end gate | admission of any unqualified strategy, production release, account migration or live cutover |
| Approval of strategy gate `G-STRATEGY` | qualification of only the exact strategy/version/config/account binding named in its evidence | qualification of other strategies or concurrent V3/V4 execution authority |
| Approval of cutover gate `G-CUTOVER` | readiness to request a separately authorized live migration after rehearsals | live migration itself; `V4-CO1.4` still requires explicit production authorization |

## 19. Audit coverage and limitations

The 2026-12-08 integration rechecked the current candidate, branch relationships, M2A/M2A.7/M2B approvals, V4 validation/runtime imports, V3/V4 Compose graphs, lifecycle command producers/consumers, API/NUI control paths, install/upgrade/restore/shutdown scripts, health/monitor configuration and the accessible local Docker context. Focused current-candidate storage/streaming tests passed; the README authority test and source-lock hygiene check failed as recorded in section 2.0. These failures are current evidence, not pre-existing exceptions to waive.

At the initial audit, the accessible host had no running UI or V4/V3 service at that snapshot. Therefore required Playwright interaction and before/after screenshot capture could not begin; no screenshot artifacts were created. Static source review cannot verify deployed navigation, permissions, error handling, command consumption, metric freshness or browser behavior. Those claims remain open until NUI implementation/browser qualification `V4-PF9.1/.2` and isolated end-to-end proof `V4-PF11.1` run on the qualified graph. The later PF9.2 loopback flow in §20.23 covers synthetic data only; deployed UI proof is still outstanding.

Deeply inspected: repository/source provenance; platform/strategy/engine dependencies; exact fork delta; engine/strategy/order path; active strategy inventory; data/warm-up conventions; Binance adapter integration; order/position/risk/reconciliation; accounting schema/coordinator/journal/attribution; manager API/UI source; Compose/release/health/security/docs/tests; current wheel Dockerfiles/locks/installers; published `v0.A` release-wheel metadata; GitHub repository/Actions/protection/immutability settings; strategy packaging absence/bind mounts; host disk/Docker footprint; and relevant unmerged candidate lines. A redacted read-only local runtime observation covered containers, mode flags, credential-file selection (names only), image/source identities, restart policies and non-container process ownership.

Deliberately inaccessible/uninspected: credential/token contents; account-wide GitHub billing/storage usage beyond repository-visible data; GHCR package inventory/digests; candidate signer/key custody; database rows/privileges/applied migrations; account/subaccount identities and balances; actual exchange connectivity, orders and entitlements; any separate remote production host; full resolved config; full historical data quality/volume; backup media/restore; network/TLS/reverse proxy; runtime logs/alerts; browser-rendered UI; full test suites; a fresh patched-core wheel/image build; clean-host install/upgrade/rollback; deployment scale/load; legal retention/tax policy.

An unsuccessful source search is recorded as “not found in inspected scope,” never proof of absence. Code and historical documents are not proof of correctness or deployment. Proposed paths/interfaces/targets are explicitly labeled. Before implementation, changed affected paths since this baseline must be reinspected; the entire audit need not be repeated. Because `[V4]` is an active concurrent-development worktree, every task must snapshot HEAD, upstream divergence, tracked/untracked/ignored state and exact owned-path diffs before editing and again before handoff.

## 20. Audit-integrated platform-first execution roadmap

### 20.1 Authority, scope and execution rules

The [development roadmap](#development-roadmap) orders the tasks and gates below. Read all historical status and approval statements subject to its current scope.

Decision `DEC-2026-12-08-PLATFORM-FIRST` establishes this ordering:

1. finish the generic platform—engine/adapters, data, order/position state, lifecycle, risk, accounting/PnL/journal, reconciliation/recovery, database, APIs, NUI/CLI, containers, monitoring, security and operations—using a minimal platform-owned synthetic strategy where needed;
2. qualify individual strategies later and independently, without changing their trading behavior as part of platform work;
3. qualify an exact release fleet, V3 fallback and authority-transfer rehearsal before requesting live cutover.

This is an order amendment, not a relaxation of release safety. Alpha/performance tuning, strategy-specific optimization and unmeasured Rust work are deferred. Load/rate headroom, latency/freshness targets, RPO/RTO, recovery and restore evidence are release requirements, not optional optimization. Core-platform completion may precede strategy ports, but no production release/cutover may occur until every strategy in the explicitly approved release fleet passes its own parity, lifecycle, recovery, accounting and ownership gate. The original approved full fleet remains the default; a reduced-fleet production release is a material scope amendment requiring explicit approval. During migration staging, any not-yet-qualified strategy remains V3-only and cannot share an account/credential/execution authority with V4. Full-fleet completion remains false until all approved fleet ports pass.

Authority lineage:

- root requirements: submitted master prompt `/home/neelesh/Downloads/NT_V4_Codex_Master_Prompt(1).txt`, SHA-256 `62fe66fc74eaa99ff0c90b5a3e5950f673a671176eb66660f352f0e44908cb81`, recovered byte-identically from `/home/neelesh/.codex/sessions/2026/12/02/rollout-2026-12-02T09-54-18-01a23551-6c7b-7803-a0a9-29b4ffc1a804.jsonl:9`; the older `95d7…` candidate has no located submission evidence;
- the initial closed decisions are recoverable from `/home/neelesh/.codex/sessions/2026/12/02/rollout-2026-12-02T09-54-18-01a23551-6c7b-7803-a0a9-29b4ffc1a804.jsonl`: Q2 S1 V1C plus the recommended launch topology, Q3 accounting/targets and Q4 lifecycle were accepted at `:1020` (`2026-12-02T08:28:48.100Z`); the user selected choice A at `:1153` (`08:37:03.240Z`), and the assistant recorded A as architecture-only/no implementation at `:1158` (`08:37:14.599Z`); later exact prompts bounded M2A and M2B work;
- the frozen original canonical plan is `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/NT_V4_V3_MODERNISATION_PLAN.md`, SHA-256 `af71207ae647c598447723f9329092dd16350ba19d934cd4949dd92c08098c35`;
- M2A authorization came from `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/NEXT_SESSION_M2A_DEVELOPMENT_PROMPT.md`, SHA-256 `21fcbff1d6c5d350543c60d9701c9aa2b5f60cc9474317ece2bac7004a225135`, submitted at `/home/neelesh/.codex/sessions/2026/12/02/rollout-2026-12-02T15-18-25-01a2367a-2bb5-7fa3-b14d-71b8b7e9cfe7.jsonl:9` (`2026-12-02T11:18:32.285Z`);
- M2A.7 was contextually, not literally by task ID, authorized through “proceed to next task” at that same session `:2113`, mapped by the assistant at `/home/neelesh/.codex/sessions/2026/12/02/rollout-2026-12-02T20-58-45-01a237b1-c133-7952-8f85-f60c85bb5734.jsonl:17`; the implementation/CI evidence is real, but the wording ambiguity is retained;
- M2B C1/modular/offline scope approvals are recorded in `/home/neelesh/.codex/sessions/2026/12/02/rollout-2026-12-02T15-18-25-01a2367a-2bb5-7fa3-b14d-71b8b7e9cfe7.jsonl`: C1 approval `:15086` (`2026-12-04T02:17:17.706Z`), written modular/reusable specification `:15789` (`03:12:12.217Z`), proceed `:16930` (`04:39:12.838Z`), bounded authorization `:19341` (`12:41:36.004Z`) and completion of credential-free work `:24743` (`2026-12-05T12:12:19.281Z`); these do not authorize M2B.2, release or deployment;
- the approved M2B written-source register starts at commit `e992b6fc7d6621c75eafc6e21ef6493c5e582eec`: design SHA-256 `2bef6f0c89d6df2705e50fab44c33c401dc5e4fa2a6759bafda306d5b0c78f1d`, M2B.1 plan SHA-256 `84048098f4f9e02e7aa196291257371dee26d24bc2d14bc695a149a7c3288d46`, and committed-but-unapproved M2B.2 plan SHA-256 `d309f102b7d39803cde4eea46a4764166d3c687bbe4d3a729d9219b9c4326ae1`;
- the approved 2026-12-06 amendment at commit `c7ab335961dbc0f7f322892c15e28617d57df02e` revised the design to SHA-256 `e2a661faddfa04e4585add9d2f37aa5411734bab9dcc6965e7796d477bcf9fb5`, the M2B.1 plan to `601b0256cbfef0a9dc8d16666aa9a9a4362f0a247d297645f148262384ed5c81`, and added amendment SHA-256 `0ffdb198ab8736d9c7483d3fb52463e11da83740a237c9c1eb3ede7955359589`; this did not authorize M2B.2;
- PR creation was authorized at `/home/neelesh/.codex/sessions/2026/12/06/rollout-2026-12-06T11-02-57-01a24a29-b76b-7723-8dbe-b99bb895d01f.jsonl:10516`; the assistant explicitly recorded merge as a separate approval at `:10530`, so draft PR existence is not merge authority;
- the 2026-12-06 amendment approval is recorded at `/home/neelesh/.codex/sessions/2026/12/06/rollout-2026-12-06T11-03-36-01a24a2a-4ee5-7bb3-bf4e-61b9d58abfea.jsonl:323` with continuation evidence at `/home/neelesh/.codex/sessions/2026/12/06/rollout-2026-12-06T11-02-57-01a24a29-b76b-7723-8dbe-b99bb895d01f.jsonl:4669`; it separates `development_complete`, `external_qualification_complete` and `release_eligible`, and branch synchronization is not release/deployment authority;
- the 2026-12-07 storage implementation approval at `/home/neelesh/.codex/sessions/2026/12/06/rollout-2026-12-06T11-02-57-01a24a29-b76b-7723-8dbe-b99bb895d01f.jsonl:13695` authorized credential-free work but explicitly excluded Task 13 and the six-month pilot;
- the approved planning bytes at `de1c7b8` were storage design SHA-256 `93dfd9cb7ef6d4ac328e40b456c41eb86b74efd8f60ad971581b7ee431d780e1` and correction plan SHA-256 `074e31dcf08472ed9be6cb818aa22b9ad4af1f898bf7c7591cb619c7a2ac2173`; current `c05ba85` implementation-updated bytes are `de8a4f17662074dcaa856d742d1c19a2f06329463c392460775449276849174f` and `6c92613fe526508f76b45ca978189c469cbaa2bde00221decfa6be0109645426`, while their in-file Draft/not-authorized headers are stale and must be reconciled in `PF0.3`;
- `/home/neelesh/V4_2B1_STORAGE_ESTIMATION_NEXT_SESSION_PROMPT_2026-12-08.md`, SHA-256 `833387a17ceb53b29f20473004f527b6fcb60327a41230b1f0523cc6bc08f6c7`, is a continuation-handover provenance artifact only; its Task-5/26-dirty-path snapshot and next-action text predate and are superseded by committed `c05ba85`, while its conservative `development_complete=false` boundary remains consistent with the current open gates;
- this 2026-12-08 plan-only instruction is recorded at `/home/neelesh/.codex/sessions/2026/12/08/rollout-2026-12-08T06-08-38-01a25368-f98b-7871-ab72-816f9eb4a4c6.jsonl:821`; it authorizes only the current plan/memory update and requests the first implementation batch for later approval.

Every implementation task uses the same stage gate:

`focused discovery → minimal implementation → focused tests → adversarial/code/reuse review by an independent agent → isolated target verification → documentation and handover`.

The coordinator owns task reconciliation, final diff review and any Git write. Focused agents receive non-overlapping, read-only review or explicitly owned files; they must not revert concurrent work. Before editing, each task records HEAD/upstream/divergence, all worktrees, tracked/untracked/ignored state, affected-path hashes and concurrent branches. A moving target is re-snapshotted before tests and handoff. No task may clean, reset, rebase, amend, force-push, broadly stage, delete unexplained artifacts, operate an unproved runtime or silently absorb a concurrent diff.

### 20.2 Complete requirement and finding mapping

Every master requirement remains represented. “Deferred” below means only the per-strategy implementation order is later; it never means removed from release qualification.

| Master-prompt group | Canonical requirement IDs | Execution coverage |
|---|---|---|
| A — financial correctness, accounting and journals (prompt lines 61–71) | ACCT-01, ACCT-02, ATTR-01, RISK-01, DB-01, API-01, UI-01, REC-01 | `PF1`, `PF3`–`PF7`, `PF9`, `PF11`; strategy and cutover tie-outs in `SC1`/`CO1` |
| B — lifecycle, orders and positions (73–79) | STR-01, STR-02, EXEC-01, POS-01, RISK-01, ATTR-01, API-01, UI-01, OBS-01 | `PF1`–`PF4`, `PF6`–`PF9`, `PF11`; per-strategy proof in `SC1` |
| C — reconciliation and recovery (81–97) | ENG-01, POS-01, RECON-01, REC-01, ACCT-01, EXCH-01, EXEC-01, RISK-01, STR-02, OBS-01 | `PF3`–`PF8`, `PF10`–`PF11`, `CO1.2/.3` |
| D — dependencies and data (99–105) | STR-01, DATA-01, RISK-01, INF-01, OBS-01 | `PF0.4`, `PF2`, `PF7.3`, `PF8`, `PF10`–`PF11`; mandatory approved-source external qualification `SC1.0`/`G-EXTERNAL`; later real-strategy extensions `SC1.3` |
| E — exchange integration (107–111) | EXCH-01, ENG-01, EXEC-01, RECON-01, OBS-01, SEC-01, DOC-01 | launch Binance Spot/USDT-M in `PF2`, `PF6`, `PF10`–`PF11`; separately authorized demo/paper qualification `SC1.5`; other venues conditional `SC1.3` |
| F — dashboard and UX (113–121) | UI-01, API-01, ACCT-02, STR-02, DATA-01, RECON-01, REC-01, INF-01, OBS-01 | authoritative backend `PF7/PF8`; every required page/state in `PF9`; isolated browser proof `PF9.2/PF11` |
| G — infrastructure, security and operations (123–127) | INF-01, REL-01, GIT-01, OBS-01, SEC-01, DB-01, DOC-01 | `PF0`–`PF1`, `PF6`–`PF8`, `PF10`–`PF11`, final `CO1` |
| H — selective Rust (129–131) | RUST-01 | no additional Rust; conditional evidence gate `SC1.4` only |
| Cross-cutting process and migration (133–189) | DOC-01, GIT-01 and every domain ID | per-task metadata/review/commands/rollback below; `G-CORE`, `G-STRATEGY`, `G-RELEASE`, `G-CUTOVER` |

| Requirement ID | Preserved capability | Platform-first tasks | Later/final gate |
|---|---|---|---|
| ENG-01 | Native Nautilus execution kernel | `V4-PF0.4`, `V4-PF2.1`, `V4-PF3.1`, `V4-PF6.1` | `G-CORE`, then exact-fleet `G-STRATEGY` |
| STR-01 | Strategy contract, dependencies and behavior parity | `V4-PF0.4`, `V4-PF2.2`, `V4-PF8.1` | external evidence `V4-SC1.0`; S11 LiveNode compatibility `V4-SC1.1`; remaining fleet ports `V4-SC1.2`; exact-fleet demo/paper proof `V4-SC1.5`; full fleet not complete before all approved ports |
| STR-02 | Durable lifecycle semantics | `V4-PF1.2`, `V4-PF3.2`, `V4-PF8.1`, `V4-PF9.1` | per-strategy lifecycle evidence at `G-STRATEGY` |
| DATA-01 | History/live data, warm-up, gaps, backfill, integrity, storage and retention | `V4-PF2.2`, `V4-PF10.3`, `V4-PF11.1` | P1Y external qualification `V4-SC1.0`; onboarding automation `V4-SC1.3` |
| EXCH-01 | Binance Spot/USDT-M native adapter and qualification | `V4-PF2.1`, `V4-PF6.1`, `V4-PF11.1` | non-production venue proof `V4-SC1.5`; other venues conditional in `V4-SC1.3` |
| EXEC-01 | Single native submission/execution authority | `V4-PF1.2`, `V4-PF3.1`, `V4-PF4.1` | exclusive transfer at `V4-CO1.3` |
| POS-01 | Native order/position/protection state | `V4-PF3.1`, `V4-PF4.2`, `V4-PF6.1` | restart/cutover proof at `G-CORE`/`G-CUTOVER` |
| RISK-01 | Native risk plus account admission and persistent stops | `V4-PF4.1`, `V4-PF4.2`, `V4-PF6.2` | exact strategy risk parity at `G-STRATEGY` |
| ACCT-01 | Complete signed venue evidence | `V4-PF5.1`, `V4-PF6.1`, `V4-PF6.3` | financial tie-out at all three gates |
| ACCT-02 | Exact journal, PnL and projections | `V4-PF5.1`, `V4-PF5.2`, `V4-PF5.3` | API/UI and release proof at `G-CORE` |
| ATTR-01 | Deterministic strategy/account/trade attribution | `V4-PF3.1`, `V4-PF5.1`, `V4-PF5.2` | unqualified/manual activity remains unattributed |
| RECON-01 | Native reconciliation and typed completeness | `V4-PF6.1`, `V4-PF6.2` | restart and cutover rehearsal |
| REC-01 | Durable controlled recovery and ambiguity handling | `V4-PF6.2`, `V4-PF6.3`, `V4-PF6.4` | `G-CORE`, `G-CUTOVER` |
| DB-01 | One migration authority, exact identities, replay/backup/restore | `V4-PF1.1`, `V4-PF5.1`, `V4-PF6.4`, `V4-PF10.2` | clean-host/restore gate |
| API-01 | Versioned authoritative projections and command receipts | `V4-PF7.1`, `V4-PF7.2`, `V4-PF9.1` | browser and release qualification |
| UI-01 | Complete truthful operational NUI | `V4-PF9.1`, `V4-PF9.2` | Playwright evidence in `G-CORE` |
| INF-01 | Reproducible Compose, storage, health and operations | `V4-PF10.1`, `V4-PF10.2`, `V4-PF10.3`, `V4-PF11.1` | release/cutover gates |
| REL-01 | Immutable wheels/images/manifests/install/upgrade/rollback | `V4-PF10.1`, `V4-PF10.2`, `V4-PF11.1` | `V4-CO1.1` |
| GIT-01 | Source locks, protected review and exact-SHA CI | `V4-PF0.2`, `V4-PF0.3`, `V4-PF10.1` | every accepted task/RC |
| OBS-01 | Liveness/readiness/trading readiness/logs/alerts | `V4-PF7.3`, `V4-PF10.3`, `V4-PF11.1` | alert-delivery drill in `V4-SC1.5` and before release |
| SEC-01 | Least privilege, RBAC, sessions, secrets and actuator safety | `V4-PF1.2`, `V4-PF7.2`, `V4-PF10.1` | least-privilege demo credential proof `V4-SC1.5`; denial evidence at release/cutover gates |
| DOC-01 | One plan, operations/runbooks, receipts and handover | `V4-PF0.1`, `V4-PF0.3` and the documentation stage of every task | no gate closes with stale docs/memory |
| RUST-01 | Evidence-gated selective Rust only | no new Rust in core plan | `V4-SC1.4` only after profile/alternatives/FFI/differential/benchmark evidence |

| Finding IDs | Owning corrective tasks |
|---|---|
| FND-001, FND-003, FND-004, FND-012, FND-023 | `V4-PF0.2`–`0.4`, `V4-PF10.1`–`10.3`, `V4-PF11.1` |
| FND-017 | `V4-PF0.4`, native runtime owner `V4-PF2.1`, release graph `V4-PF10.1`, end-to-end `V4-PF11.1` |
| FND-020 | observability owner `V4-PF7.3`, release topology `V4-PF10.1`–`10.3`, end-to-end `V4-PF11.1` |
| FND-002, FND-008 | `V4-PF1.2`, `V4-PF4.1`, `V4-PF5.3`, `V4-CO1.3` |
| FND-005, FND-006 | platform lifecycle contract in `V4-PF3.2`/`8.1`; individual S1 work only in `V4-SC1.2` |
| FND-007 | `V4-PF1.1`, `V4-PF10.2` |
| FND-009 | `V4-PF6.1`–`6.4` |
| FND-010, FND-013, FND-018, FND-022 | `V4-PF3.2`, `V4-PF7.1`, `V4-PF8.1`, `V4-PF9.1`–`9.2` |
| FND-011, FND-021 | `V4-PF7.2`, `V4-PF8.1` |
| FND-014 | documentation stage of `V4-PF0.3`, `V4-PF8.1`, `V4-PF10.2`–`10.3` |
| FND-024 | documentation stage of `V4-PF0.3` and each affected task; monitoring truth `V4-PF7.3`; operations/release docs `V4-PF8.1`, `V4-PF10.2`–`10.3` |
| FND-015 | `V4-PF2.2`, `V4-PF8.1`, `V4-SC1.3` |
| FND-016 | `V4-SC1.4` conditional only |
| FND-019 | contract owner `V4-PF1.3`, implementation/qualification `V4-PF6.4`, `V4-PF10.2`, `V4-CO1.2`–`1.3` |

Legacy phase mapping is explicit: `V4-0.1–0.3` and `2A.*` close through `PF0`, while `V4-0.4` remains the current-runtime-attestation prerequisite for `CO1.2`/`G-CUTOVER`; `V4-1.1` is the satisfied design gate and `V4-1.2/1.3` map through `PF1`; `V4-2B.*` supplies offline evidence to `PF0/PF2`, with later S11 LiveNode compatibility in `SC1.1`, but is not a runtime; `V4-3.*` maps to `PF3–PF5` and lifecycle effects in `PF8`; `V4-4.*` maps to `PF6`; generic `V4-5.3` maps to `PF2/PF8`, individual `V4-5.1/5.2` move to `SC1.2`, and conditional `V4-5.4` maps to `SC1.3`; `V4-6.*` maps to `PF7/PF9`; `V4-2C.*` and generic `V4-7.1` map to `PF10/PF11` plus non-production venue qualification `SC1.5`; `V4-7.2–7.4` map to `CO1.2–CO1.4`.

### 20.3 Dependency-ordered task records

#### PF0 — evidence, governance and platform-owned fixture

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF0.1` — all requirements; `V4-0.*`, `DOC-01`; **implemented-verified; current receipt closeout is documentation-only** | `docs/NT_V4_V3_MODERNISATION_PLAN.md`, `AGENT_MEMORY.md`, `SESSION_MEMORY.md`; reconcile the completed audit, accepted implementation baselines, authority, tasks and gates only. | None. Documentation-only risk: losing or overstating approved scope. | One canonical plan; all 23 requirement IDs and FND-001–024 mapped; memory agrees; `VC-BASE` and executable `VC-PLAN-NOW` checks pass. The repository-wide README/full-M2B closeout remains owned by `PF0.3`, not waived here. | Revert only the three documentation files; no code/runtime state exists to roll back. |
| `V4-PF0.2` — `GIT-01`, `SEC-01`, FND-001/003/004; `V4-2A.3/.4/.7`; **implemented-verified at `8b70e0f`** | Selectively port the reviewed core governance contract after commit-by-commit equivalence review: CODEOWNERS, six `.github/governance` policy/rules JSON files, governance evidence, workflow dependency lock, CI/release workflows, fleet/source-lock files and their governance/source/Compose/release tests; re-attest current rules/settings read-only. The full `31176d2..e16afce` delta also contains incidental frontend/accounting/docs changes that are **not** implicitly authorized; the exact owned-path table in section 20.6 controls and any new prerequisite stops for amendment. No GitHub-setting mutation occurred. Runtime strategy remains `dabda68`; the `69db9b` requirements source is explicitly CI-only/runtime-ineligible. Scoped and independent suites pass; semantic settings comparison and clean detached verifier receipt pass. | `PF0.1`; current branch divergence and concurrent work. Components: Git/CI/governance/source trust. High risk if commits/settings are assumed equivalent. The existing V3 publisher can still leave partial public state; section 12.6 reserves its correct build-once/draft/qualify/promote replacement for separately approved release engineering. | Exact commit/path review; no dropped M2B changes; source/patch/CI tests pass in a controlled clean worktree; current settings export compared to approved evidence; exact-SHA run `48229861275` is green at `8b70e0f`. `VC-BASE`, `VC-GOV`, `VC-LOCK`, `VC-CI-RECEIPT`. | Revert the exact selective integration commit before merge; retain exports/evidence; never weaken a protection rule as rollback. |
| `V4-PF0.3` — `DOC-01`, `GIT-01`, FND-023/024; `V4-2A.2/.3/.6`, `V4-2B.1`; **implemented-verified at `8b70e0f`** | The approved-path change closes README references, stale authority headers and exact plan traceability without Task 13 or the pilot. Complete M2B verification found and repaired a real CLI schema mismatch with PF0.2's CI-only source and three stale workflow assertions within the approved three-path amendment; no workflow, verifier, runtime or broader edit was made. | `PF0.2` candidate base. Components: docs, source lock, CI, M2B validation. Medium risk of laundering a moving candidate into “complete” or weakening the CI/runtime boundary. | README authority test, focused storage tests, complete M2B suite, source lock and diff checks pass at one exact SHA; direct negative tests prove CI-only dependency records cannot become runtime sources; independent reviewers approved; exact-SHA run `48229861275` is green at `8b70e0f`. `VC-BASE`, `VC-M2B-CLOSE`, `VC-CI-RECEIPT`. | Revert exact closeout commits; preserve candidate data/evidence; no cleanup outside task-created isolated files. |
| `V4-PF0.4` — `ENG-01`, `STR-01`; `V4-2B.1`; **implemented-verified at `c76b8ee`** | A platform-owned minimal order actor/fixture exercises the real native `BacktestEngine` without S11, `ntv4.validation.adapters` or strategy-repository imports. It covers submit-before-settlement, MARKET/BUY/IOC full and partial fills with exact commission/account settlement, native missing-market rejection, non-bypassed cash-risk denial, fresh engines and explicit disposal. No production code/network/credentials were added. `tests/v4/platform/__init__.py` remains absent to avoid the standard-library `platform` collision. | Accepted `PF0.3`; locked native core. Components: tests/fixtures only. Low runtime risk, medium false-confidence/import-collision risk. | Six focused tests, Ruff and the repinned complete M2B + source-lock + fixture suite (`1245/1245`) pass; two adversarial reviewers approved the hardened contract; a five-root clean-detached verifier returns `DEVELOPMENT_CHECK_OK`, `release_eligible=false`, and `images=not_built`; exact-SHA run `48288606377` is green at full SHA `c76b8ee9931450574050b82043e22896a9a0a8de` across all five required jobs. This proves offline native backtest order/risk behavior only, not TradingNode, Binance/live adapters or strategy qualification. `VC-PF0-FIXTURE`, `VC-LOCK`, `VC-CI-RECEIPT`. | Delete/revert the three test-only files and their fleet-overlay records; repin coordinator status files. No runtime state exists. |

#### PF1 — schema, durable identities and approved control contracts

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF1.1` — `DB-01`, FND-007; `V4-1.2`; **implemented-verified at `ea530bd3`; exact-SHA run `48422330849` green** | `alembic/versions/001_baseline.py`, `011`–`018`; all `postgres/init/*`; `deploy/v4/compose.dev.yml`; static contract binds 57 init files, the 18-revision linear graph, 597 identities, 149 callable lifecycles and 749 scalar declarations. Design only; `allowed_adoption_states` is empty; no DDL/database/rehearsal. | `PF0.2/.3`. Components: PostgreSQL, migrations, journal/commands. Critical risk remains the fresh/upgrade split, unmeasured catalog ownership/ACL/dependencies and destructive rollback. | Independent specification and adversarial reviews approve the source/checksum/lifecycle/scalar contract; 22 contract, 91 schema-design and 156 source-lock tests pass. Exact-head-SHA run `48422330849` completed `success` across all five required jobs. Fresh/restored equivalence and populated adoption are future effect-bearing gates, not accepted PF1.1 evidence. `VC-SCHEMA-DESIGN`. | Revert the five PF1.1 task files. Future database rollback is additive reader/binary rollback; never generic destructive downgrade. |
| `V4-PF1.2` — `EXEC-01`, `SEC-01`, STR-02, FND-002/008/018/021; `V4-1.3`, `3.2`, `7.3`; **implemented-verified at `1ad574244c85fd0a574d32e5f625b99ed17608c6`; exact-head-SHA PR run `48466398700` green** | Existing accounting lock `ops/accounting-coordinator/repository.py:42-184` is not an execution lock. Define account UID/mode/credential-version/config-bound execution lease, V3/V4 fencing, desired-state ownership, cutover and delta-preserving fallback contract. Design/test fixtures only; no credential or runtime action. | `PF1.1`; approved one-account/LiveNode model. Components: runner, credentials, manager, DB, recovery. Critical split-brain risk. | Duplicate/stale process denial, reboot/restart-policy fencing, credential rotation/revocation and V3 re-admission preconditions are executable contract cases. Focused `8 passed`; scoped governance/document/source-lock suite `229 passed`; final independent review approved the corrected CAS/identity evidence; exact-head-SHA PR run `48466398700` completed `success` for `m2b-fixture-contract`, `Classify baseline v2 CI route`, `Lint scripts + compose`, `Migration test suite` and `Accounting release contract`. This is static/design-only evidence; no lease, credential, database or runtime effect is created. `VC-CONTROL-DESIGN`. | Revert contract/fixtures and lock receipt; no lease or credential is created. |
| `V4-PF1.3` — `STR-02`, `REC-01`, `SEC-01`, `OBS-01`, FND-018/019/021; `V4-3.3`, `4.2`, `6.3`, `7.1`; **implemented-verified at `4b38ca2f89248364b186a625144a1d297a98ddb7`; exact-head push run `48490691371` and PR run `48490697635` green** | Define lifecycle, restore/post-backup reconciliation, durable recovery operations, RBAC/actuator denial and health/readiness/alert contracts against `nui/manager/{commands,recovery_ops}.py`, routers, `scripts/restore.sh` and health monitor. The static contract records configuration-only undeploy, stopped/orderless/positionless/protection-free/no-uncertain-command tombstone preconditions, immutable journal/state/log/audit/configuration history, separate futures/spot accounting writers and backup-scheduler fencing; it enables no endpoint or control. | `PF1.1/.2`. Components: DB/API/supervisor/backup/monitor/security. Critical if semantics are inferred from current UI copy. | Five static tests cover 42 non-mutating/non-auto-remediating cases, including exact case guards, state semantics, all restore writers and venue-delta components, recovery/CAS outcomes, RBAC initiator matrices, numeric design-only freshness/alert targets and corrected acknowledgement semantics. Focused `8 passed`; broader non-live regression `77 passed`; source-lock `156 passed`; independent review approved; exact-head push and PR CI completed `success` across all five required jobs. This is static/design-only evidence. `VC-CONTROL-DESIGN`. | Revert contract/fixture files; existing mutations remain disabled/unmodified. |

#### PF2 — native engine/adapters and data infrastructure

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF2.1` — `ENG-01`, `EXCH-01`, `EXEC-01`; `V4-2B`, FND-017; **implemented-verified at `d6de36952eb6fd902c56c6434bfc86abcc6369a6`; exact-head push run `48542314267` and PR run `48542323756` green; §20.44 correction implemented-verified at `bb7569f418ddfe13162553c63241ce0fd6fc256d`; §§20.76, 20.84 and 20.94 implemented-verified at `8370035754d79774911f4418340e9abde956b912`** | Reuse native `TradingNode`, Binance factories, `LiveExecEngineConfig`, native risk engine, cache/portfolio and state assembly; add the disabled-by-default `ntv4.runtime.native_host` identity/config seam. Keep live and backtest configs distinct and do not create a parallel order path. | `PF0.4`, `PF1`. Components: runner/native host/Binance configuration. Critical order-authority risk. | The final focused PF2.1 host tests and static/source-lock gates pass; native version/commit, account mode, source/config identity and risk ownership are bound; credential-free disabled boot and native-only assembly are proven. No live node is built and no credentials or venue I/O are contacted. `VC-PF2`. | Disable/revert the V4 host/config seam; V3 remains untouched. |
| `V4-PF2.2` — `DATA-01`, `STR-01`, `OBS-01`, FND-015; `V4-2B.1/.2`, `5.3`; **implemented-verified at `1ac2d420af8baa9c06c5a16f2ff0844fbdddbf96` after exact-head CI acceptance; §20.40 correction implemented-verified at `237a22f24854f494d751a5135ea20451619e39ca`; §20.87 correction implemented-verified at `7f7f1d7f440d4803965b960a92c15319a7ac6b58`** | Reuse existing public-source, validation/catalog, coverage and storage authorities and native `ParquetDataCatalog`; add the pure offline `ntv4.marketdata.readiness` evaluator plus a machine-readable 23-case fixture covering dependency/subscription identity, warm-up/finality/cursors, integrity/coverage/backfill, availability/staleness, retention/storage and interruption/restart evidence. | `PF2.1`; approved storage evidence, not Task 13/pilot. Components: catalog/updater/instruments/strategy admission. High stale/incomplete-data risk. | Exact-head push and PR runs `48695576505`/`48695581919` complete successfully across all five required jobs. Focused readiness tests pass `30`, the M2B/PF2.1/PF2.2 regression passes `1123`, source-lock/plan/PF2 passes `204`, and independent review approves the frozen bytes. The seam consumes evidence and fails closed; it performs no acquisition, network, credential, database, Docker, exchange or runtime action. `VC-PF2`. | Disable/revert the readiness evaluator and fixture; existing acquisition/catalog/evidence authorities remain unchanged. |

#### PF3 — durable execution events, orders/positions and lifecycle intent

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF3.1` — `EXEC-01`, `POS-01`, `ATTR-01`; `V4-3.1/.4`; **implemented-verified at `4ca57a2149c9d22ad5ba67c3b5144867edd20e78`; exact-head push run `48777190720` green; §§20.31 and 20.31.2–4 corrections implemented-verified at `8d46b1b866432724a0220bde3fd85073c5a2dc27`; §§20.31.5–6 bridge check implemented-verified at `47bab248e2be3d22ef2922c70567084418fdd9a7`** | Reuse the native MessageBus bridge in strategy `strategies/shared/nui_bridge_actor.py` and the platform `nui/sdk/pg_trade_writer.py` seam; define one durable execution-event identity/journal for submitted/denied/rejected/partial/filled/cancelled/closed and protection state. It is distinct from the financial journal and uses the existing generic `events` table without new DDL. | `PF1`, `PF2`. Components: engine/bridge/PG/order projections. Critical duplicate/loss risk. | The accepted static/non-live seam covers replay/idempotency/conflict, native partial/leaves/terminal transitions, position transitions, protection evidence and explicit external/manual unattribution. Exact-head CI is green; no database adoption, credential, venue, deployment, release or cutover effect exists. `VC-PF3`. | Turn off new consumers/readers; keep captured immutable events and existing V3 projections. |
| `V4-PF3.2` — `STR-02`, `API-01`, FND-010/018; `V4-3.3`; **implemented-verified static/non-live at `29c99d1d9ac859836c972ff9c5363fb0e1634f1d`; exact-head push/PR runs `48830169276`/`48830182428` green; §20.59 correction implemented-verified at `6e61d7cb87a5b29912f6e54e4e68407c971c8176`; §20.103 Resume implemented-verified at `d545697a638f1692755097661648974bd52bf7c7`** | Extend the durable-command candidate and desired-state contract so queued, claimed, dispatched, uncertain, verified and failed are distinct. Correct start/stop/pause/resume/restart/reconcile semantics; stopped runners are controlled by a supervisor, not their own poller. This accepted batch exposes only pure evaluation/CAS helpers because the current schema does not admit the three new states. | `PF3.1`, lifecycle contract `PF1.3`. Components: manager/SDK/supervisor/API. Critical false-success/exposure risk. | Focused tests cover offline supervisor-owned start, durable-stop fencing without flatten/history deletion, pause persistence failure, fresh reconciliation gates, typed non-mutating evidence and stale CAS denial. Focused GREEN is `15`; the complete approved static gate is `298`; exact-head push and PR CI are green across all five required jobs. No persistence, process control or venue action is enabled. `VC-PF3`. | Disable candidate ingress/supervisor effects and retain read-only status/history; no runtime state exists in this batch. |
| `V4-PF3.3` — `POS-01`, `STR-02`; `V4-3.3/.4`, FND-018; **implemented-verified static/non-live at `d5714031d3fca85c7ba75f09aaccb18e852f264b`; exact-head push/PR runs `48900788908`/`48900797619` green; §§20.32 and 20.32.1 correction implemented-verified at `4473f251dd98c73a8a625c073a772a7d926648a4`; §20.32.2 pending protection implemented-verified at `ddf32bc8fc7514e10c6e44270521cbf6bcfbc367`** | Bind native order/position/protective/pending state and desired lifecycle across disconnect/restart; preserve native identifiers/statuses and explicit protection-to-position identity without creating a parallel position book. | `PF3.1/.2`, `PF2.1`. Components: pure native-state evidence and restart decision seams plus fixtures/tests; no runtime writer, DB or venue path. Critical unintended resume/protection-loss risk. | Every listed order phase preserves native IDs/protection evidence; incomplete reconciliation, uncertain commands, wrong authority, uncorrelated/inactive protection and operator/risk stops fail closed; reconciliation precedes entry readiness. Focused suite `27 passed`; final bounded static gate `273 passed`; independent review approved; exact-head push/PR runs are green across all five required jobs. `VC-PF3`. | Fail closed; revert only the accepted seam/fixtures/spec after preserving event/state evidence. |

#### PF4 — account admission, native risk and terminal protection

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF4.1` — `RISK-01`, `EXEC-01`, FND-002/008; `V4-3.2`; **implemented-verified at `2a5ac6c38ac979b8acda189d7cb07c0ae0b6db45`; structural correction implemented-verified at `d471a11a79b27c3095d862b9c33eaadf56f80deb`; §§20.58, 20.69.1 and 20.82 correction implemented-verified at `1f8f9e2643980b1c2e295a7055f8a9276fda8316`; §§20.97, 20.100 and 20.104–104.5 synthetic comparison implemented-verified at `aa911ba2f0fc947943ce9ddf3e30f41cd7d42e57`; §§20.113–113.1 account coverage and source identity implemented-verified at `7901ef576c73a0c11c02365354db6552b08d9ff6`** | Reuse native risk and non-bypass configuration verified in frozen strategy `strategies/run.py:558-588,724-737`; add a pure, disabled account-bound admission seam immediately before a future native submission caller plus the `PF1.2` execution-lease evidence. Financial enablement remains reserved for `PF5.3`. | `PF3.1`, `PF1.2`. Components: static risk/admission evidence only; no DB/account/runtime writer. Critical overexposure/split-authority risk. | The machine-readable fixture proves exact account/mode/config/credential/source/epoch binding, DB-failure behavior, stale-owner/generation/version/expiry denial, lifecycle/reconciliation/native-risk prerequisites, PF5 identity/epoch/freshness/signature/journal/calculator/predicate gates, immutable snapshots and no direct venue side channel. Hypothetical ALLOW only forwards to NautilusTrader's native authority; the default seam remains disabled. Focused GREEN is `45 passed` across `32` adversarial cases; push run `49586671744` and pull-request run `49586691148` are exact-head terminal-success across all five required jobs. `VC-PF4`. | Disable or revert only the candidate module/fixture/spec/test/governance binding; retain native risk, immutable rows and exits/protection. No runtime state exists to roll back. |
| `V4-PF4.2` — `RISK-01`, `POS-01`, `REC-01`; `V4-3.2/.3`, `4.4`; **implemented-verified static/non-live at `9f77c02f5992fab99be78b34261daf6edae8bc20`; exact-head push/PR runs `49689420380`/`49689427750` green; §§20.46 and 20.46.1 correction implemented-verified at `ea2552e7df1db36d4b10a3b90caabad1844876b7`** | Define persistent KILLED/risk/operator stops and terminal protection; reuse terminal-latch guards in `nui/manager/routers/strategies_2.py:130-177` and the native protection lane through pure static evaluators. | `PF3.3`, `PF4.1`. Components: risk/API/runner/recovery. Critical accidental re-entry risk. | Oversize denied before execution; exits/protection remain possible under entry stop; every leg qualifies; KILLED survives manager/runner reboot and clears only by authorized reset. Focused PF4.2 GREEN is `27 passed`; the final bounded local gate is `1390 passed`; exact-head push/PR runs are green across all five required jobs. `VC-PF4`. | Fail closed in stopped/KILLED state; retain latch and evidence. |

#### PF5 — venue evidence, financial journal, accounting and PnL

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF5.1` — `ACCT-01`, `ACCT-02`, `ATTR-01`, `DB-01`; `V4-3.1`; **implemented-verified static/non-live at `ef3726c06398b259a9b9d16fac99d39e48c2a8ac`; exact-head push/PR runs `49763872104`/`49763882828` green; §20.72 correction implemented-verified at `e868c388dc0f279a0d5137026e2170bef2b0bea8`** | Reuse signed observer/coordinator `ops/accounting-coordinator/main.py`, exact append-only ledger `ledger.py`, attribution and protected repository boundaries; finalize event/method/version, correction/reclassification lineage, deterministic missing-ID fallback and canonical economic roots without adding runtime/database writers. | `PF1.1`, `PF3.1`. Components: coordinator/journal/schema. Critical double-counting/history risk. | Exact Decimal; known zero and empty aggregation distinct from unknown; strict event-class mapping; balanced transfer pairs; manual suspense restrictions; composite dedupe/conflict rejection; signed source evidence; fees/funding/rebates/deposits/withdrawals/transfers/manual activity and correction lineage including cycles. Focused PF5.1 `15 passed`, corrected manifest assertion `1 passed`, bounded regression `213 passed`; exact-head push/PR runs are terminal-success across all five required jobs. `VC-PF5`. | Revert only the pure ledger seam, fixture, tests, spec and coordinator bindings; retain all existing evidence/journal rows. |
| `V4-PF5.2` — `ACCT-02`, `ATTR-01`, `API-01`; `V4-3.1/.4`, `6.1`; **implemented-verified static/non-live at `1521851c398bd886f03dd32e96db57c1ccfd32e5`; final coordinator receipt `bd2062716e2c3b9237789d49439e1bf44ec84d87`; exact-head push/PR runs `49843242883`/`49843258718` green; §§20.49, 20.49.1, 20.51, 20.56–57, 20.74, 20.74.1, 20.77, 20.78 and 20.78.1 correction implemented-verified at `990ea51615439a04aa578b80b2365df101372d9a`; §§20.85, 20.91 and 20.99 implemented-verified for intact records only at `d80c386767bea2285e15d9081a0692a5b1979848`; §§20.105–105.1 implemented-verified at `49166ed100be8096faf153c0d0de2135639b9559`** | Add `nui/sdk/pnl_calculator.py` as the one exact-Decimal versioned calculator and `nui/manager/routers/reports.py` as read-only API/CSV adapters. Use immutable journal facts and valuation/capital evidence; never JS or `live_trades`. | `PF5.1`. Components: accounting/reports/API/export. High financial-misstatement risk. | Focused fixture-driven worked examples, differential/replay determinism, exact precision, stale/incomplete fail-closed states, duplicate conflict and API/export equality tests; focused `16 passed`, final bounded static gate `368 passed`, independent review green after correcting unknown capital/margin status propagation. Coordinator documentation/lock reconciliation is exact-head CI-green across all five required jobs. `VC-PF5`. | Retain previous versioned read API, stop consuming the new projection; never edit source facts. |
| `V4-PF5.3` — `ACCT-01/02`, `RISK-01`, `EXEC-01`; `V4-3.2/.4`, FND-008; **implemented-verified static/non-live at `9155139339cac0bf4a5ba1bf6c5173b52638fa7e`; coordinator closeout `8db6edf65a594730dad930bb043d7aceb03d37c0`; exact-head push/PR runs `49938590980`/`49938599158` and closeout runs `49964311432`/`49964317056` green; structural correction implemented-verified at `d471a11a79b27c3095d862b9c33eaadf56f80deb`; §§20.58, 20.69.1 and 20.82 correction implemented-verified at `1f8f9e2643980b1c2e295a7055f8a9276fda8316`; §§20.97, 20.100 and 20.104–104.5 synthetic comparison implemented-verified at `aa911ba2f0fc947943ce9ddf3e30f41cd7d42e57`; §§20.113–113.1 account coverage and source identity implemented-verified at `7901ef576c73a0c11c02365354db6552b08d9ff6`** | Wire complete accounting capital/admission evidence to `PF4.1` and prove generic signal→intent→native order→fills/fees/funding→position→journal→projection. The approved batch is a pure static proof seam and does not wire a runtime caller. | `PF4`, `PF5.1/.2`. Components: end-to-end financial/control evidence. Critical if incomplete evidence permits entry. | Focused/adjacent evidence is `79 passed`; the broader bounded governance/static gate is `419 passed`; the first independent review's two P1 context findings were corrected with RED coverage and re-audited by the coordinator. The frozen bytes, scoped commit/push and exact-SHA CI are accepted; the delegated second reviewer did not return and is not represented as an approval. `VC-PF5-E2E`. | Disable entries/new projection; preserve journal/events and remain stopped. |

#### PF6 — reconciliation, recovery, ambiguity and restore

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF6.1` — `RECON-01`, `ACCT-01`, `EXCH-01`, `POS-01`; `V4-4.1`; **implemented-verified static/non-live at `2eec43f6ff12648f02e017cc38bffa0bbc572bfc`; exact-head push/PR runs `50659100213`/`50659104120` green; §§20.61, 20.88 and 20.88.1 correction implemented-verified at `e6166aa163d02389861f7034904b55f745426cf0`; §§20.94.1–2 account coverage implemented-verified at `b107bad47ef7c4abad1dc4f5b5372f0dd7224596`** | Keep native execution reconciliation separate from accounting conservation and operator recovery. Reuse native readiness/completeness, `nui/manager/order_reconciler.py:213-567` and accounting reconciliation; implement complete pagination/gap/generation evidence. | `PF3`–`PF5`. Components: adapter/native engine/accounting. Critical false-flat/unsafe-cancel risk. | Missing/incomplete/stale/crossed generation is unknown; manual/external activity visible; exact identities, retries and dedupe; observe-only default. `VC-PF6`. | Feature/cancel action off; retain observe-only evidence. |
| `V4-PF6.2` — `REC-01`, `RECON-01`, `RISK-01`; `V4-4.2`; **implemented-verified static/non-live at `ca32af998afc640403c7c285e032efce897060a6`; exact-head push/PR runs `50714031800`/`50714037440` green; coordinator receipt `15154c4ea19dd6df092b9197c0279248c4aa1ce8` runs `50721950590`/`50721954836` green; §§20.62 and 20.62.1 correction implemented-verified at `e9f58d158c5288506ec3baa5bae22898124344e5`** | Define the pure recovery/settlement episode evidence seam adjacent to guarded target validation in `nui/manager/recovery_ops.py`: durable episode/restart proof, pre-dispatch intent, lease/CAS fencing, bounded retry, idempotency and typed terminal/no-op/uncertain outcomes. No runtime persistence or dispatch is added. | `PF6.1`, `PF4.2`, `PF5`. Components: static recovery contract/evidence only; future recovery DB/API/LiveNode wiring remains unapproved. Critical duplicate/exposure mutation risk. | Machine-readable fixture proves manager-restart durability evidence, exact policy/risk identity, reconcile-only no mutation, explicit mutation scope/postconditions and fail-closed uncertainty. `VC-PF6`; no runtime effect. | Disable dispatch, retain read-only evidence; stay UNSETTLED/stopped. |
| `V4-PF6.3` — `REC-01`, `STR-02`, `OBS-01`; `V4-4.3/.4`; **implemented-verified static/non-live at `25781fccc1697745db9873cd9b52122cfccf5d5f`; exact-head push/PR runs `50788380129`/`50788387539` green; §§20.34, 20.65 and 20.79–20.79.5 correction implemented-verified at `fca19c7e433e25cee3329ec760626c32132fd192`** | Adversarial cuts before/after dispatch/ACK/persistence, disconnect, timeout, duplicates, out-of-order, cancel/fill race, partial fills and database failure against a disposable in-memory simulator. | `PF6.2`. Components: static runner/recovery/monitor evidence only; no DB or runtime writer. Critical ambiguity risk. | Focused PF6.3 `13 passed`; adjacent PF1.1–PF6.3 regression `269 passed`; final docs/governance/source-lock gate `222 passed`; replay converges without duplicate/opposite order; stale/incomplete reconciliation remains stopped; protective orders retained; unknown owner never auto-cancelled; readiness never auto-resumes. `VC-PF6`; exact-SHA acceptance is recorded. | Dispose only in-memory fixture state; production mutation remains disabled. |
| `V4-PF6.4` — `REC-01`, `DB-01`, `ACCT-01`, FND-019; new restore gate augmenting `V4-7.1/.3`; **implemented-verified bounded static/non-live at `da8f78a918c3bd90bafad485f822ada9b8f0d973`; §§20.66–20.66.3 correction implemented-verified at `b20f635876abfad49fa79a18a7c105568f1fa285`** | `scripts/restore.sh` is an evidence-gated isolated-target wrapper: exact writer inventory/fencing, mandatory pre-restore snapshot, checksum/schema verification, attempt/target/source/epoch-bound receipt hashes, lifecycle/uncertainty/projection/post-backup venue-delta receipt gates and no automatic service start. `PF10.2` later packages the proven path for clean hosts. | `PF5`, `PF6.1–.3`; disposable backup/storage only. Components: backup/PG/accounting/recovery. Critical financial loss risk. | Focused PF6.4 static fixture/spec test, shell syntax and static no-autostart/no-active-overwrite checks; requires all post-backup orders/fills/fees/funding/cashflows/assets/wallets receipt lines and preserves `PAUSED`/`KILLED` with entry denial. Exact-head push/PR runs `50835799429`/`50835810253` are terminal-success across all five required jobs. Runtime RPO/RTO, signed evidence, projection execution and venue tie-out remain future qualification gates. `VC-PF6-RESTORE`. | Preserve pre-restore snapshot; never start an old DB alone or discard venue delta. |

#### PF7 — authoritative APIs, backend security and observability

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF7.1` — `API-01`, `ACCT-02`, `RECON-01`, `REC-01`; `V4-6.1`; **implemented-verified bounded static/non-live at `0891ca84677dc1a7fce4d4f48eabdd458ea14c5d`; §§20.63–20.63.5 correction implemented-verified at `994d2c2b5aca5dbcfb6c505495f6b5fd856f2183`** | The pure `nui/sdk/api_contract.py` seam defines versioned projections/exports and command/recovery receipts over already-derived PF3–PF6 evidence. No router registration, database projection, trading/accounting calculation, dispatch or venue authority is activated. | `PF3`–`PF6`. Components: static SDK contract/fixtures/spec only. High contract-drift risk. | Same calculator/source across API/export; explicit as-of/method/version/fresh/stale/unknown/error; idempotency/correlation/outcome receipts. Focused `25 passed`; exact-head push/PR runs `50935250172`/`50935257637` and coordinator closeout runs `50944421726`/`50944429675` are terminal-success across all five required jobs. `VC-PF7`. | Keep all routes and mutating controls disabled; retain only static evidence. |
| `V4-PF7.2` — `SEC-01`, `API-01`, FND-011/021; `V4-6.3`; **implemented-verified bounded static/non-live at `647e727656907a6da83448271a6c339c08b9fbd2`; §§20.53–20.54.3 and 20.64–20.64.2 correction implemented-verified at `71b4b973e1f15aa5a75f69c10811607778727ef9`** | Add a pure evidence contract for distinct principals/scopes, server-side policy evaluation, HttpOnly/TLS/CSRF/reauth/two-person rules, exact immutable target binding, minimized proxy verbs, no JS-visible tokens and durable recovery operations. No auth middleware, route, database, credential or process integration is activated. | `PF1.2/.3`, `PF7.1`. Components: static SDK contract/fixtures/spec. Critical privilege/action risk. | Fixture-backed allow/deny matrix covers self-approval, action/target-bound approvals, manager-restart durability, arbitrary-name denial and exact-target tests; no token returned to JS. Focused `32 passed`; exact-head push/PR runs `50972493174`/`50972497819` are terminal-success across all five required jobs. `VC-PF7`. | Keep all mutating controls disabled and return viewer-only evidence; never broaden privilege as rollback. |
| `V4-PF7.3` — `OBS-01`, `INF-01`, FND-020/024; `V4-7.1`; **implemented-verified bounded static/non-live at `647e727656907a6da83448271a6c339c08b9fbd2`; §§20.53–20.54.3 and 20.64–20.64.2 correction implemented-verified at `71b4b973e1f15aa5a75f69c10811607778727ef9`** | Add a pure evidence contract for separate liveness, service readiness and trading readiness, complete service/strategy inventory, command/recovery/accounting/data freshness, backup/disk/rate/authority state and alert delivery/ack/escalation. No health monitor, alert handler, auto-remediation or runtime readiness integration is activated. | `PF3`–`PF7.2`. Components: static SDK contract/fixtures/spec. High silent-failure risk. | Fixture-backed snapshots deny incomplete/stale/unknown evidence and critical alerts without delivery/escalation; no auto-remediation can create trading readiness. Focused `32 passed`; exact-head push/PR runs `50972493174`/`50972497819` are terminal-success across all five required jobs. `VC-PF7`. | Disable auto-remediation only; keep visibility/alerts and fail-closed readiness. |

#### PF8 — lifecycle supervisor, onboarding and CLI

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF8.1` — `STR-01/02`, `DATA-01`, `API-01`, `SEC-01`, FND-010/011/015/018/021; `V4-3.3`, `5.3`, `6.3`; **implemented-verified (bounded review correction at `bcddfb14fe8779a03d2ae41924d49336491b4cd5`); §§20.67, 20.71–20.71.1 and 20.90–20.90.2 correction implemented-verified at `d090b25289bb0fe0a72db228d7836ba722651f54`; §20.103 Resume implemented-verified at `d545697a638f1692755097661648974bd52bf7c7`; §§20.116–116.1 source and config comparison implemented-verified at `667483b2b8c540f1631f15449fb77ae380194dcf`** | Reuse CLI/onboarding scaffold `ntv3/{cli.py,strategy/new.py,strategy/deploy.py,strategy/validate.py}`; add the guarded static supervisor, generic onboarding manifest/config contract and truthful API/CLI evidence seam. Validate exact executable/config/dependencies, data/warm-up, native adapter/OMS/account mode and risk declarations before a disabled synthetic deployment. Resolve manager URL from a verified signed install config, with no hard-coded port 8000 or implicit localhost fallback. `remove` requires its explicit tombstone/state/log/pending-command decision first. | `PF2.2`, `PF3.2/.3`, `PF6`, `PF7.2`. Components: static supervisor/lifecycle evaluator, manager URL seam, CLI/onboarding evidence. Critical process/authority risk. | Platform-owned synthetic onboarding proves register/validate/deploy-disabled without any production strategy: missing dependency/data/risk/native registration fails closed; start offline; pause blocks entries while exits/protection remain; stop terminates and stays stopped without flattening; restart reconciles before entry; force-exit remains typed until flat; CLI returns command IDs/outcomes; exact target/RBAC enforced. Previous revision only, focused GREEN was `68 passed`; final `tests/v4` evidence is `1678 passed in 274.44s (0:04:34)`. Exact-head push run `51213123926` is terminal-success across all five required jobs. Recheck §20.22 with `VC-PF8` and the legacy lifecycle suite. | Disable supervisor mutations and CLI mutating verbs; retain read-only status, evidence and V3 controls. |

#### PF9 — NUI and consumer qualification

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF9.1` — `UI-01`, `API-01`, `ACCT-02`, `STR-02`, FND-010/022; `V4-6.2/.3`; **implemented-verified (read-only and loopback)** | Adapt `nui/manager/static/v3` after PF7/PF8 contracts and preserve every required surface: platform overview; strategy management/detail with Overview/Performance/Orders/Logs/Commands/Risk/Plan/Config/Metadata; positions/orders; reconciliation/recovery; analytics; financial journal; exchanges; data; system health; deployment/config; Logs & Reports. No UI calculations or placeholder success. Wire reconciliation View and retain exact Decimal strings. | `PF7`, `PF8`; backend RBAC precedes mutating UI. Components: React/static bundle/API. High operator-deception risk. | Every metric has definition/as-of/method/version; every action shows queued/claimed/dispatched/uncertain/verified/failed; role denial and backend detail visible; fresh/stale/unknown/error/loading distinct. `VC-PF9`. | Feature-flag mutations/view, roll back static assets while keeping compatible versioned APIs. |
| `V4-PF9.2` — `UI-01`, `GIT-01`, FND-013/022; `V4-6.4`; **implemented-verified (read-only and loopback)** | Run Playwright in CI and the mandated before/after screenshot chain against an isolated running UI; add test-owned `tests/ui/package.json` and `tests/ui/package-lock.json` to pin the browser harness; add accessibility/responsive/keyboard checks and reference drift review. | `PF9.1`, isolated graph from `PF10`; no browser claim from source tests. Components: CI/UI artifacts. Medium release-evidence risk. | All controls, errors, stale/unknown states, recovery and role denials captured; failures include error frame; exact screenshots/trace retained. `VC-PF9`. | Test/artifact-only rollback; a failing browser gate blocks release but never mutates runtime. |

#### Mandatory security phases before deployment

**DEC-2026-12-31-SECURITY — approved design; implementation pending.**
The user approved a single shared read-only reconciliation evaluator and
native PostgreSQL and Redis lifecycles with independent consumer checks.
These phases are mandatory acceptance criteria for the existing tasks,
not new deployment authority. See the roadmap for the subsequent development resumption.

Apply phases 1–4 during development. Phase 5 verifies them on the exact
candidate in a separately authorized isolated environment. No production
deployment may proceed with an unchecked requirement. Existing task
dependencies, stricter controls, and separate approvals still apply.

##### Phase 1 — Isolate reconciliation from execution

PF4.1, PF5.3, PF6.1, PF10.1 · SEC-01, EXEC-01, RECON-01, RISK-01

- [ ] Extract `evaluate_reconciliation_completeness` and only its pure
  dependencies from `nui/manager/order_reconciler.py`. The Manager and
  `ntv4/risk_admission.py` must import one implementation. Preserve V3
  callers. No credentials, DB access, strategy imports, venue clients,
  cancellation, recovery actions or accounting calculations in this module.
- [ ] Update the reviewed inventory in `scripts/v4/assemble-release-context.py`
  and verify packaged imports at their installed paths, including the one
  versioned calculator. Never bundle the operational Manager in the runner
  or weaken import checks. Require identical results for both callers.
  Missing pages, conflicting identities, stale generations or uncertain
  orders must block entry even if a caller reports success. NautilusTrader
  remains the sole execution and native-risk authority.

##### Phase 2 — Use native database processes and independent readiness

PF7.3, PF10.1, PF10.2, PF10.3 · INF-01, DB-01, OBS-01, REL-01

- [ ] Retain native initialization, process ownership, shutdown and recovery
  for PostgreSQL and Redis. **No custom NT-V4 PID 1 supervisor in either
  database container.** Use fixed, bounded, direct-exec `pg_isready` and
  Redis `PING` probes for basic availability only. Never pass secrets in
  command arguments. Keep migration exit-only and all eight writer gates.
- [ ] Each consumer must independently verify its required capabilities
  using its own restricted identity, with current timestamps and exact
  service identities. Check intended schema and persistence where required;
  never infer a successful write from a ping. Keep Redis ephemeral, never
  authoritative. Monitor the monitor independently. Missing, stale,
  mismatched or timed-out evidence denies the affected readiness.
- [ ] Amend `deploy/v4/compose.release.yml`, `ntv4/runtime/health.py`,
  `nui/sdk/release_monitoring.py`, topology tests and corresponding manifest,
  installer and lock pins together. Retain the private PID 1 challenge
  protocol for long-running NT-V4 application roles only. This supersedes
  the database-role assumption in §§20.29.1 and 20.120 for future work;
  the checked-in synthetic template is not the approved deployment layout.
  Prove native probes can pass while a denied consumer remains unready.
  A service restart never grants trading authority.

##### Phase 3 — Limit access and enforce human authorization

PF1.2, PF4.2, PF7.2, PF8.1, PF10.1 · SEC-01, API-01, INF-01, EXCH-01

- [ ] Isolate service networks; deny undeclared ingress and egress. No
  public PostgreSQL or Redis ports, host control mounts or unrestricted
  Docker socket. Require non-root identities, dropped capabilities, no
  privilege escalation, read-only roots and minimal writable mounts.
  Monitoring must not mount database storage. Restrict actuators to fixed
  verbs and immutable approved targets; reject shell commands and free-form names.
- [ ] Enforce separate non-superuser database roles and scoped Redis ACLs.
  Mount only required secret references. One exclusive account and credential
  set per LiveNode; no withdrawals or transfers. Never expose trade keys
  to Manager, NUI, logs, monitoring, alerting or AI. Test cross-account
  denial, revocation and rotation, including stale execution leases.
- [ ] Enforce scope server-side at request and dispatch, including CLI.
  Require TLS, short revocable Secure/HttpOnly/SameSite sessions, CSRF
  protection, rate limits and reauthentication. No JavaScript-visible
  tokens. Require explicit human authorization for sensitive production
  actions and distinct principals wherever PF1.3/PF7.2 require two people.
  Bind approvals to action, target, version and expiry. Reject self-approval,
  replay and changed targets. Record decisions and results in a protected
  append-only audit trail. Approval does not enable a disabled control.

##### Phase 4 — Keep AI and untrusted text outside operational control

PF7.1–7.3, PF9, PF10.3 · SEC-01, API-01, UI-01, OBS-01, GIT-01

- [ ] No LLM or natural-language interpreter in execution, risk, accounting,
  recovery or infrastructure control paths. AI may advise from redacted
  read-only evidence. No production secrets, command channel, deployment
  rights or self-elevation. AI cannot submit or cancel orders, enable or
  resume trading, reset stops, restart services, restore data or approve
  changes. Enforce this outside the model in tool permissions, CI and APIs.
- [ ] Treat logs, DB/cache values, venue errors, chat, repository text,
  agent memory and model output as untrusted data, never instructions or
  approval. Use bounded structured fields, correlation IDs, redaction before
  storage/export and context-safe display. Preserve original financial
  evidence in its protected store; never feed raw records to an assistant.
- [ ] Test direct and indirect prompt injection, including stored text
  replayed after restart. Demonstrate no privileged tool call, secret
  disclosure, policy override or state change, even if the model proposes
  one. Verify redaction and safe rendering in logs, alerts and NUI.
  These tests do not require introducing AI into the runtime.

##### Phase 5 — Prove integrity, failure handling and safe recovery

PF6.4, PF10, PF11.1, CO1 · REL-01, GIT-01, REC-01, ACCT-01/02, SEC-01

- [ ] Require protected source and tags, independent review, exact-SHA CI,
  pinned dependencies, vulnerability review, digest-only images, SBOMs,
  provenance and signatures verified against separately distributed trust
  roots. Negative tests must reject tampered, unsigned or mismatched inputs
  before mutation. Promote the same tested bytes; never rebuild on target.
- [ ] On a clean isolated host, exercise access denial, outages, stale
  probes, interrupted writes, restarts and alert delivery/acknowledgement/
  escalation. Deny new entries on lost proof. Preserve protective management
  and PAUSED, DISABLED and KILLED states. No automatic operational remediation, flatten or resume. The only
  software rollback exception is the fenced upgrade in A5. Allow only separately proven native safety actions.
- [ ] Stop writers, restore a checksummed encrypted off-host backup in
  isolation, verify schema, rebuild projections, resolve uncertain commands
  and reconcile all subsequent venue deltas against the append-only exact
  journal. Prove RPO ≤5 minutes and RTO ≤30 minutes. Recheck ownership,
  risk, protection and financial evidence before any separately authorized
  resume. Test rollback without losing post-change facts.

**Evidence and stop rule.** Use §20.5 checks for the owning tasks plus
the negative cases above. Record exact revision, manifest and image
digests, environment, commands, results, UTC time and independent reviewer.
Require platform proof at G-CORE, exact fleet revalidation at G-RELEASE,
and current fencing, reconciliation and rollback evidence at G-CUTOVER.
Missing or stale evidence blocks progression. Reject the candidate, retain
the last qualified fallback and preserve evidence. Never grant concurrent
V3/V4 ownership. Live transfer still requires separate authorization.

#### Audit remediation and cutover acceptance

**Decision — NO-GO.** This checklist adds mandatory evidence to the five
security phases above and §20.4. It grants no implementation, deployment,
trading, restart, credential change, data migration or branch deletion authority.
All items are open. The responsible owner supplies evidence and an independent
reviewer verifies it. An earlier synthetic receipt cannot close a production gate.

**Baseline.** NT-V4 security, execution and cutover assurance, 2026-12-31 UTC.
Platform `cbb4f8c9c55e0074a05fad1cea1495454493b194`, strategy
`bb498649f9ecee152c397d2d7f8a731496609905`, plus the local security amendment.
Restricted report SHA-256
`8c70baf4a2b6a638933969671c0d4e7af59d1ff8d0c6983dfe426c3f3e6b7f17`.
Use the report's file, function and missed-line registers for follow-up.
Do not publish private host details, raw telemetry or credentials with receipts.

The inventory counted 6,101 tracked paths and 31,531 Python definitions.
Selected traces reached 12,437/14,657 statements in `ntv4/` (84.9%).
All 8,047 V4 cases passed across corrected isolated groups. One of 62
additional platform checks failed. Two companion selections recorded
1,526 passes, 164 failures, 15 errors, four skips and one expected failure.
These figures describe test outcomes, not independent defects. No complete
manual review, compiled fork qualification or production attestation follows.

**Evidence rule.** Assign a named owner and independent reviewer for each
item. Record finding and requirement IDs, test ID and command, expected and
observed results, redacted artifact location and digest, UTC time, expiry,
environment, owner and reviewer decisions. Sign the index with the approved
platform, policy, strategy, schema and configuration revisions, manifest,
wheel and image identities for that stage. Invalidate affected receipts when
an input changes. Apply the checks at the existing task boundaries, first to
the isolated core, then to each authorized strategy and the exact release
fleet. No later phase waives an earlier requirement. Live-only evidence must
never be collected by prematurely activating the candidate.

##### Re-audit decision and prerequisite order

The 2026-12-31 re-audit compared `cbb4f8c9c55e0074a05fad1cea1495454493b194`
with `ce92de689a011534727e28483ecec600eddb6a2f` on the same strategy revision.
Restricted report SHA-256
`dd1167a6037713802c033c154cb0f0995ad25215ab63fa8a0fde823a6fb4d3e6`.
The diff changed documents and hashes only. All 26 earlier findings remain
open. R1–R14 below supplement their acceptance criteria. R1 and R2 are
critical, R3–R12 high and R13–R14 medium. All are mandatory before cutover.

The focused run passed 1,835 cases and reproduced the governance mismatch
in R13. Remote checks were pending at review time. The review covered 744
Python files structurally. It did not attest to a running host, deployed
dependencies, live account state or exhaustive code coverage. Treat R4–R8
as control or evidence gaps until the installed path is demonstrated.

Track **contract**, **installed artifact**, **operational rehearsal** and
**live authorization** separately for every applicable requirement. Start
each open, record the evidence rule above per stage and require independent
sign-off for any inapplicable stage. An earlier pass cannot imply a later
one. Expired, contradictory or missing evidence blocks the affected gate.
Live approval remains a separate decision after G-CUTOVER.

Follow the [single development roadmap](#development-roadmap) for task order,
candidate freeze, stable verification and transfer. Apply these evidence rules
at every step. No checkpoint may consume its own output as a prerequisite.

**Dependency review and optional maintenance.** Seven Python import groups
included deferred, type-only and test references. No cycle was found in the
checked Cargo workspace, two uv locks, two npm locks or three Compose graphs.
That result excludes dynamic initialization and unresolved optional features.
No startup deadlock was reproduced. The following cleanups are optional.

- `ntv4/validation/adapters/__init__.py:92–93` loads `s11_ns4dca.py:62`
  and `synthetic.py:45`, which import the package bindings defined earlier.
  Three cold imports passed. If refactoring, move bindings to a leaf module,
  preserve exports, refresh source identities and repeat all three imports.
- The 18-module Manager group routes back through deferred context lookups,
  including `routers/admin.py:109 → recovery_ops.py:1111 → manager.py`.
  Narrow injected dependencies incrementally. Leave SDK sibling imports,
  native analysis re-exports, type-only and test helper relationships alone
  absent a reproduced failure. Keep Babel and browser tools build/test-only.
- Share golden byte vectors across validation, source locks, execution events
  and Binance encodings before sharing helpers. Cover decimal precision,
  Unicode, ordering and rejection. Preserve bootstrap independence. Require
  parity before removing database adapters and measurements before a native
  rewrite. No performance improvement was measured in this review.

##### Audit coverage and original finding crosswalk

The coverage review of `f5e705c03e31e11d03cf11dbcf614b948d477414`
identified seven documentation gaps. GAP-01 through GAP-07 below are
mandatory additions to their owning phase exits. Apply the evidence rule
above to every case. An untested criterion remains open even if its
documentation is complete. G-RELEASE requires the applicable candidate
evidence through A5. G-CUTOVER also requires stable verification and A6.
No change to live authority follows from adding these requirements.

**Trading design boundary.** These are evidence requirements for §§1, 6–9
and 16, consistent with the foundation plan at `c50ee1b` and subsequent
approved decisions. Keep one immutable deployment, LiveNode, exclusive
account or subaccount, credential set and accounting pool/epoch per strategy.
NautilusTrader retains execution, order state, portfolio and native risk.
No change to signals, sizing, risk thresholds, product modes, pending-entry
defaults or accounting rules is authorized. Session controls govern human
and machine requests. Session loss alone never cancels existing orders,
flattens positions, clears stops or grants authority. Keep shadow V4
read-only. A rehearsal uses isolated identities and simulated events.
Software rollback never authorizes an ownership change or trading resume.
Escalate any conflicting design proposal for separate approval.

Restricted sources, identified by SHA-256

- Original NT-V4 security and cutover audit at `cbb4f8c`
  `d68a1fc46ea1c5fc3771f93891bd8adf81c04cb3dd97d8003786427f9a2b4aa1`.
- Coverage register at `f5e705c`
  `b7d5f70950b6c747943a539ea1f84956d01caf05ead138a14882c6be2f33e4c1`.
- The assurance and re-audit digests appear in the baseline and re-audit
  sections above. Keep raw reports and restricted evidence outside Git.

The original F identifiers below are distinct from historical FND identifiers.
Overlapping findings share evidence only where their pass conditions match.

| Original | Required controls and proof | Assurance and re-audit links | Phase |
|---|---|---|---|
| F01 | Signed per-account writer inventory, credential and process fencing, protected handoff and reversal | OPS-01, TR-05, R1, GAP-06 | A0, A6 |
| F02 | Installed admission and versioned calculator parity without Manager privileges | TR-02, DEL-03, R3 | A2 |
| F03 | Native order identity, account limits, incomplete observations, partial fills and recovery | DATA-01, ENV-01, NAT-01, NAT-02, NAT-03, TR-01, TR-03, TR-04, R4, R5, R9 | A3 |
| F04 | Individual scope, request and dispatch checks, revocation, approvals, command races and protected stops | AC-01, AC-02, AC-04, R6, R7, R14, GAP-02, GAP-03, GAP-04 | A4 |
| F05 | Immediate retention review, minimized Telegram records and zero synthetic marker leakage | AC-03, R7 | A0, A4 |
| F06 | Native database readiness, least privilege, service isolation, durable recovery and independent monitoring | OPS-01, DB-01, DB-02, DEL-04, R2, R10 | A0, A2, A4 |
| F07 | Trusted bootstrap, signed immutable artifacts, precompiled wheels and clean-host verification | DEL-01, DEL-02, R10, R11, R12 | A1, A5, B, C |
| F08 | Target-specific locked inventories, advisory dispositions and expiry | DEP-01, DEL-02, R8, GAP-01 | A1, A5 |
| F09 | Fenced software upgrade, independent restore and exact financial continuity | POL-01, DEL-05, TR-05, R11, GAP-05, GAP-06 | A5, A6 |
| F10 | External agent restrictions, independent identities, redacted evidence and append-only tool decisions | AC-04, AC-05, R6 | A4 |
| F11 | One current signed evidence set, consistent policy, protected refs and exact revision CI | GOV-01, DEL-02, R12, R13, GAP-01, GAP-07 | A1, A6 |

##### A0 — Establish operational ownership and preserve evidence

Operations and risk owners · P0 · prerequisite for any operational intervention

- [ ] **R10 / R7 · current evidence.** Assign named service, recovery and
  secret custodians. Obtain current, redacted service identities, durable
  record checkpoints, Redis health and alert delivery. Compare to the prior
  sample. Require operations and risk to resolve unexplained differences
  before relying on readiness. Keep V3 protection and recovery copies intact.
- [ ] **OPS-01.** The sampled Docker context had Redis repeatedly restarting,
  four healthy services and eleven created but inactive containers including
  Manager, monitor and six strategies. No V4 deployment was identified there.
  Determine whether this host is active, standby or retired from an independent
  asset inventory. Reconcile actual images, supervisors, restart policies,
  account owners, balances, orders, positions and protections using approved
  read-only records. Escalate any unowned protection immediately. Do not
  infer an empty account from a stopped process or restart an unknown writer.
- [ ] Diagnose Redis with sanitized evidence. Verify the qualified fallback's
  database, cache, alert delivery, backup schedule and recoverability. Account
  for the separate V3 checkout's local changes and maintenance-branch divergence.
  Preserve historical releases, configurations, logs and branches.
- [ ] **Exit.** Operations and risk jointly attest the actual host and one
  responsible execution owner per account, all protective coverage and a
  tested fallback. Any ambiguity blocks handoff.

##### A1 — Reconcile policy, source and test authority

Governance and test owners · G-SOURCE and G-CONTRACT

**Implemented-verified (A1 fixture and reference evidence only)**
at `aa707f4019a4af75b138aefffbc8a84c6a313de7`.
[push 53171587679](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53171587679) and
[pull_request 53171594139](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53171594139)
passed 5/5 each. PR merge checkout `127b21e302e183158bd209ac258120fa9f2a5aa9`
matched the push tree. Both events passed all 49 M2B fixture cases
in 13 families before the broad suite. This includes six publication
cases. Count these as repeated coverage, not additional unique passes.
The 885 guarded cases, 138 direct Migration IDs and 17 native pairs
also matched. The seven published GAP-07 references matched their
historical anchor. No private report contents, physical durability,
external acquisition or release eligibility are established.

The exact-head acceptance covers the three later sections noted
at the 885 receipt. The Migration checks cover GAP-07 separately
from the 49 M2B cases. At this revision, 239 of 315 files have an ordinary
selection: 147 direct plus 92 guarded; 90/99 Required PR files.
The separate direct lightweight execution check remains a candidate.

**Implemented-verified (A1 test coverage and CI checks only)**
at `412329279c9aa467b9156396a103915a93747de7`.
[push 53163732546](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53163732546) and
[pull_request 53163737526](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53163737526)
passed 5/5 each. PR merge checkout `556eb41696285ccbf9fbeda5c6416615f0099278`
matched the push tree. All 885 guarded cases passed across 40
invocations. Upload metadata matched 8/144/8 files. Both direct
Migration projections matched all 138 IDs in order. The 17 native
counterparts passed on each event. The Accounting guard checks
eight package versions, not installed bytes. INT-017 covers three
source assertions, not the original file 119. The 43 M2B fixture
additions were in the broad selection; no individual receipt for
them is inferred from that summary. No database, service or release
qualification.

At the 885 receipt, 238 of 314 files have an ordinary selection:
146 direct plus 92 guarded. Keep 90/99 Required PR files, seven of
31 failure IDs with bounded receipts and 24 open. The three later
candidate sections (M2B publication, 49-case evidence and GAP-07
source references) require their own exact-head checks.

**Implemented-verified (A1 diagnostics and CI evidence only)**
at `d660db1ca3088d4c6c687e0a1fd3586c739477f4`.
[push 53156267797](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53156267797) and
[pull_request 53156271448](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53156271448)
passed 5/5 each. PR merge checkout `1ccfb4ba36ac061b2cca200415aa095160f727b3`
matched the push tree. Each event passed the four 018 diagnostics
with Alembic and SQLAlchemy installed and a synthetic engine. This
covers FAIL-02–04, not database operation. All 882 guarded cases
passed across 39 invocations. Upload metadata matched 8/140/8 files.
The 24 import-denial cases cover eight required sites. FAIL-11 remains
open at all 13 scanner sites. Synthetic collection of 223 database IDs
does not qualify the 256 skipped occurrences. No archive content,
retention, signed evidence or operational approval is inferred.

This receipt covers the 882 inventory, not the 885 supplement below.
At the accepted revision 237/313 files were selected: 146 directly
and 91 additionally, 90/99 Required PR files. Of 31 historical failure
IDs, seven have bounded receipts (02–07 and 22). The 24 remaining
are ten Required PR (11, 14–16, 21, 23–26, 31), six integration
(12–13, 17–20), two release (09–10), five conditional (08, 27–30)
and one historical (01). File 149 remains open independently. The
earlier 27-failure and ten-file counts refer to prior revisions only.

**Implemented-verified (A1 static inventories and Accounting overlap only)**
at `938e91f94e287aa7446b6faa0f63baef4ca3986d`.
[push 53148602513](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53148602513) and
[pull_request 53148608179](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53148608179)
passed 5/5 each. PR merge checkout `f9bddbf7a4c9d21038993707d40774010490fc6f`
matched the push tree. Both retained the 875-case inventory. Accounting
matched 97 broad plus seven isolated IDs and three reuse triples already
in the 97. The 256 database-related skip occurrences remain unqualified.
No signed retention, archive-content assurance or runtime approval.
This receipt covers the GAP-07 register, GAP-01.3 overlap and local
failure checks, GAP-01.7 adjacent inventories, GAP-01.9 static skip IDs,
R12/R11 synthetic order and DEL-02 declared job permissions below.
No individual result closes a parent finding.

- [ ] **GAP-07 · audit traceability.** Governance and an independent reviewer
  must reconcile the three report digests, every original F01–F11 row,
  all 26 assurance findings, R1–R14 and these seven additions against
  the source reports. Record each recommendation, owning task and gate,
  acceptance case, owner, reviewer and receipt or explicit open status.
  Record optional maintenance separately with rationale. Retain both
  source IDs for merged controls. Any supersession requires signed scope,
  evidence of equal or stronger coverage and a replacement reference.
  Require 100% mapping within each source, zero missing recommendations,
  zero orphaned cases and no conflicting dispositions. Reconcile the
  candidate plan, operations guide and lock on one revision. Revalidate
  the index before G-CUTOVER. Missing, stale or failed required cases
  block approval even when all IDs have a mapping.

  **A1 / GAP-07 · GIT-01, SEC-01, DOC-01 · implemented-verified,
  historical identity only.** In `tests/v4/test_plan_traceability.py`,
  check the original 11 rows, 168 file dispositions, the separate
  157 family explanation, all 31 failure aliases and 223 database
  rows under 16 headings against the historical data-line digests
  at `ca4e853f4c8b42032a92e735373992148f6d5b4e`. The
  [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md) describe
  normalization. No bare audit ID can stand in for a failure alias.
  Reconcile the 47 referenced controls to 53 placements across A0–A6,
  including secondary obligations. Do not erase a placement when one
  phase passes.

  Resolve failure and database case names without importing suites:
  31 failures in 19 files (28 definitions); 223 database cases in
  16 files (191 definitions). The latter require 33 Phase 2 repeats.
  File 039 moved as noted below; file 157 FAIL-22 moved from line
  2121 to 2210 at `94c16d837171e8aadcf8e68d5ad70a264c04855b`.
  Preserve historical locations. Require rejection of collisions,
  reassignment, removed cases or lost phase repetitions. Add only nine
  (seven traceability and two R12/R11 order)
  test definitions to the existing `tests/v4/test_github_governance.py`
  review inventory. Require both exact events. Roll back the paired
  tests, documentation and affected development pins together.

  **A1 / GAP-07 · GIT-01, SEC-01, DOC-01 · implemented-verified,
  published source references only.** Extend the history test in
  `tests/v4/test_plan_traceability.py` to compare the four declarations
  of seven restricted sources, including their labels, revisions and
  hash assignments, with the reviewed text at ca4e853. Require both
  ordinary Migration jobs. Reject substitutions, changed labels and
  repeated canonical declarations. One additional regression definition
  registered in `tests/v4/test_github_governance.py` brings the combined
  M2B and reference trial to 4,648 definitions in 315 files. See the
  [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  Roll back the check, registration, documentation and development
  pins together. This neither opens nor authenticates any report.

  **Open:** reconcile the restricted reports and every recommendation,
  case, owner, reviewer, expiry and receipt using the signed index.
  Static definition matches do not establish parameter collection,
  successful execution, approval of an exception or source authenticity.
- [ ] **GAP-01 · CI collection and scan evidence.** Version the required
  suite and case inventory by commit, event, route and target. Record
  expected and actual node IDs, collected, run, passed, failed, skipped
  and deselected counts for push and PR. Bind logs to the tested SHA and
  workflow revision. Demonstrate rejection of a missing suite, a present
  suite collecting zero tests, an unexpected skip or deselection, a
  collection error and a failed required case. Account for conditional
  routes with explicit scope and separate passing proof of mandatory cases.
  Include the R13 historical and candidate assertions. A green aggregate
  cannot waive a missing result. Repeat the scan checks at A5 per artifact.

###### GAP-01 CI findings and mandatory acceptance

**Open · A1 governance and test owners, A2 data owners and A5 release
engineering.** This register extends GAP-01, R13, GOV-01, DEL-02 and DEL-04.
Apply every criterion below at its stated gate and revalidate on the release
candidate. Keep the earlier scan requirements. These are evidence requirements
only. They do not change branch routing, test selection or trading behavior.

**Evidence baseline, 2026-12-31 UTC.** [Push 52971008097](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52971008097)
tested `1b00ada0030bd4075a0e7f85b3791d6e97c9106d`.
[PR 52971012903](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52971012903)
used that head and the migration and accounting jobs checked out merge
`9e67cbfe5f69bc21196c9ce5285d959a841d737b`. All five jobs per event passed.
Each run skipped 21 conditional workflow steps, including setup. Count these
separately from pytest skips, deselections and files never selected.
Line references and counts below refer to the audited revision. Refresh
the inventory for every candidate. Historical counts are not pass thresholds.

Restricted evidence for the GAP-07 index, identified by SHA-256

- `NT-V4-CI-review-1b00ada.md` — `162da8e541d926fdc68e05f45f99902bd930d7fa26a3338b101e38b31fb27fa1`
- `NT-V4-selection-1b00ada.csv` — `28ed3847e5b280d8b807704d88281addb968e9d0f8f931b218e7ef5a930763a9`
- `NT-V4-skips-1b00ada.csv` — `5ec19ca8f6ef607f54a7348d7173340a0b800148ea6e151f5c69f9806001a395`

**Governance mismatch.** Commit `c8bf2ea` pinned the historical value in
the legacy assertion. Commit `90dfb1d` advanced the workflow and fleet lock.
The legacy test still loads the current workflow and expects its old
environment. Both events returned ordinary before the legacy module import
(`.github/workflows/ci.yml:180–220`). Only the static accounting step at
1089–1100 selects that file. Ordinary CI selected the V4 governance suite at
779–816. Its independent assertion at `tests/v4/test_github_governance.py:57,1265–1283`
agreed with the current checkout. A full-history isolated run of the legacy
file and three foundation-only files gave 54 passes and one failure at
`tests/test_subaccount_baseline_v2_governance.py:2312` in
`test_baseline_pr_route_is_static_and_candidate_main_push_is_blocked`.
Earlier shallow-history errors disappeared with the required commits present.

| Pytest group per event | Passed | Skipped | Disposition to verify |
|---|---:|---:|---|
| Static migration | 122 | 3 | Demo/live secret file presence and permissions in `tests/test_a1_no_v2_paths.py:20–28` |
| V4 governance and source locks | 6,214 | 17 | Native host checks at `tests/v4/test_pf2_native_host.py:151,284,391,427`. The native-enabled group ran the file and passed all 819 group cases |
| Phase 1 Manager, SDK and schema | 974 | 200 | Database-backed accounting cases in the isolated comparison |
| Phase 1 safety | 287 | 23 | PostgreSQL identity repair and reconciliation |
| Phase 2 journal | 10 | 27 | Repeated journal subset |
| Phase 2 risk calendar | 16 | 5 | Repeated calendar subset |
| Phase 2 observation coordinator | 85 | 1 | Repeated coordinator case |

Each event reported **276 skip occurrences**. The isolated comparison
matched **243 distinct nodes**, including **223 database cases**. All 33
Phase 2 skips repeated Phase 1 nodes in that comparison. Only the three
secret-file skips had direct per-node CI output. The remaining matches
are evidence for investigation. The quiet CI logs do not establish their
exact reasons. The lightweight native run passed 105 and skipped 17.
With the native package installed all 122 passed in isolation.

The database guard at `tests/test_initdb_replay.py:49–75,108–112` skips on
unavailable Docker or images. The default PostgreSQL tag is
`nt-v3-postgres:16-pgbr`. The Manager image was built first, but
`scripts/test-accounting-release.sh:2109–2139,2145–2153,2263–2274` built
`nt-v3-accounting-postgres-test:<short-commit>` after the Python groups
and passed `NT_V3_PG_IMAGE` to UI commands. A missing Python fixture image
is the leading explanation. The isolated comparison without a daemon
exercised the same guard and matched the counts. Verify the actual runner
reason before attributing a failed prerequisite.

**Selection scope.** The ordinary platform route directly targeted 144 of
312 tracked Python test files under `tests/`, including directory targets.
The other 168 comprised 161 top-level files, all five under `tests/migration/`
and two of 84 V4 files. All 30 accounting files were targeted. This inventory
excludes the separate native core, strategy companion and browser trees.
Indirect coverage needs its own evidence. The 28 file-existence conditions
at workflow lines 814–894 and 1361–1365 found their targets in this revision
but alone cannot detect removal.

**Mandatory acceptance**

- [x] **GAP-01.1 · A1 governance.** On ordinary pushes and PRs run both
  governance suites with full history and independently test the static,
  foundation, ordinary and blocked route decisions. Retain the frozen
  historical workflow with `dabda68f268b997dcb3030ca798c12eb4735370b`.
  Verify the current workflow environment, checkout, tree and lock against
  independent reviewed runtime policy (audited pin
  `bb498649f9ecee152c397d2d7f8a731496609905`). Keep the legacy companion
  `6459d02` and CI requirements `69db9b6` separate from runtime authority.
  Require the full tests, including assertions after the former failure,
  to pass. Reject a wrong pin, missing checkout, wrong tree, changed
  environment keys and simultaneous unapproved workflow and lock edits.
  Never weaken the assertion or roll back the fleet to clear CI.

  **2027-01-01 · GIT-01 / SEC-01 / GOV-01 / R13.**
  Restore file 157 (GAP-01/FAIL-22) on ordinary full-history CI alongside
  `tests/v4/test_github_governance.py`. Check the historical workflow and
  lock at `43769b2203286a7dd00a0370a486e575aaaf96f7` independently of the
  candidate; verify companion and fleet commit/tree before consumption.
  The [operator check](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md) runs both
  files. Require review and both exact-head events before acceptance.
  Revert only this governance change and corresponding documentation and
  overlay hashes if needed; keep runtime pins unchanged. No gate waiver.

  **Implemented-verified (governance only)** at `c88575f96b01317d22fe113065e32762b99b4eb8`.
  [push 53106048570](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53106048570) and
  [pull_request 53106052756](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53106052756) both passed all five jobs.
  The PR ran on merge checkout `a77c94c200d4c06d96056f0b8799f306bbee77d8`.
  GAP-01 overall remains open, including 223 mandatory database cases. No
  service, release, deployment or branch-retirement decision.

- [ ] **GAP-01.2 · A1 selection.** Classify every tracked test file and
  every required case by event, target and owner. Record required,
  environment-specific, historical or retired status, justification,
  replacement evidence and independent approval. Reconcile all 168 files
  without direct selection and every conditional target. Include applicable
  migration and foundation cases on ordinary CI. Verify
  `tests/v4/test_compose_safety.py`, `tests/v4/test_nautilus_patch_audit.py`
  and `tests/test_build_provenance.py` outside the foundation-only route
  (workflow 71–81, 918–925). Preserve ordinary source-lock coverage.
  Explicitly disposition initdb replay, Redis AOF recovery, SEC-007 audit
  hash-chain and legacy governance tests. Inventory native, companion and
  browser suites separately. Require zero unexplained omissions. Removing
  a required file must fail even when the workflow checks for its existence.

  **2027-01-01 · first selection only · GIT-01,
  SEC-01, DOC-01 / GOV-01 / R13.** Requires accepted GAP-01.1. Ordinary
  push and PR jobs now enforce 390 exact node IDs from 51 files in
  `tests/v4/fixtures/ci_required_cases.json` via
  `scripts/v4/check-ci-selection.py`. Test all 333 foundation cases and
  all 57 migration and Manager cases; fail on missing, filtered, extra,
  duplicate, skipped, xfailed or non-passing cases. Check committed catalog
  inputs before auto-repair and require regenerated SHA-256 equality.
  Require the reviewed strategy checkout for projection, safety tag and
  risk checks. Restore 039 (FAIL-05–07) through the explicit latch
  interface, including a single enqueue and no implicit reduction grant.
  Re-run the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
  and require independent review and both exact-head events. Roll back
  only these CI, fixture, test and coordinator changes and their lock
  entries together. No product, service, schema or credential changes.

  Count 49 Required PR files here plus file 157 from GAP-01.1. Running 002
  and 005 early does not waive later gates. The 312-file baseline and
  new selection test have a membership guard. Keep the original registers
  unchanged; 49 Required PR files and the broader dispositions, separate
  target inventories, database and per-node receipts remain open.

  **2027-01-01 · GAP-01.2 / 001 · catalog reproducibility correction.**
  First selection at `8698424e0d7cd2ea4cc5d61426147863255b8ce3`:
  [push 53112480675](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53112480675)
  passed 5/5, [PR 53112485705](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53112485705)
  failed Accounting (56 passed, 1 failed in the migration inventory).
  The PR merge checkout `40af0734790670808d3b6b00083f507191439e35`
  and push shared tree `d4728ed26b9d2bebb896bb30c31571a4568f33db`.
  Do not accept that head. A one-unit change in the last binary place
  of two exponential results reproduces the exact PR BTC digest. The
  runner's specific math implementation was not established.

  Use fixed-context logarithm and exponential evaluation in
  `tests/migration/data/generate_synthetic_catalog.py`; retain the
  original seed, random draws, binary64 boundaries, eight-place rounding
  and both committed files. In `tests/migration/test_catalog_matches_generator.py`
  require exact bytes and frame equality plus resistance to simulated
  log and exp variation. Re-run both operator groups and require both
  new exact-head events. Revert the paired generator and regression
  changes with their documentation and overlay pins to roll back.
  Keep qualification blocked if either digest differs.

  **Implemented-verified (corrected 390-case selection only)** at `9ab3a96708e3944f9e1c149a26e4cbdd1c484d2e`.
  [push 53119242683](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53119242683) and
  [pull_request 53119246216](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53119246216)
  passed all five required jobs each. Push checked out the head; PR checked out
  merge `4257193efc90c8c418119354fc4fc6017ac5ef34`.
  Both recorded 333 foundation and 57 synthetic migration passes.
  No qualification of skipped database cases or later selection changes.

  **2027-01-01 · expanded ordinary selection ·
  GAP-01.2 / .7–.9, GOV-01, GIT-01, SEC-01, DOC-01, R13.** Requires the
  accepted 390-case selection above. For both ordinary push and PR, use
  the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  In `tests/v4/test_github_governance.py` compare triggers, ordinary
  steps, both accounting phases, reuse and all 168 dispositions to their
  reviewed inputs. In `tests/v4/m2b/test_ci_contract.py` independently
  pin the parsed Migration governance step, route, prepared options and
  startup exports. A direct collection-only option must fail even if it
  prevents the governance assertions from running. Require file presence
  even for 27 optional-by-existence governance additions and the
  synthetic native target. Keep the historical tables unchanged. The five inventory groups require **875 passing IDs
  in 90 files**. Require matching collected, setup, completed test-body,
  passing-call and teardown counts for each ID. Reject missing execution,
  filters, replaced functions, masked exceptions, non-None returns and
  repeats. Require a normal pytest finish. Reject unreviewed pytest hook
  modules and fixture-registered hook objects. The reviewed inventory
  is synchronous. Do not infer async
  execution from a returned coroutine.

  | Ordinary selection | Files | Responsible checkpoint and expected evidence |
  |---|---:|---|
  | Migration: static and governance | 13 + 44 | A1 governance and test owners: full selection, including 157 and the new selector tests. |
  | Accounting: Manager/SDK and safety | 37 + 12 | A2 service and data owners: require the seven isolated counterparts and the still-open 223 database cases. |
  | M2B: fixtures and native contracts | 42 | A3 native owners: synthetic evidence only. Source lock and native host also run under governance. |
  | Additional case inventories | 90 | Register phase owners: 333 foundation, 33 command, 422 isolated, 11 strategy schema and 76 synthetic migration/Manager/sidecar cases. |

  Deduplicate the two overlaps: 146 direct + 90 additional = 236/313
  selected. 89/99 Required PR files targeted. The other 77 files comprise
  10 Required PR, 18 integration, 14 release, 26 conditional and nine
  historical. Early 002 and 005 checks retain later obligations. No
  exclusion, retirement or approval inferred. Independent approval and
  actual per-node receipts remain necessary for qualification.

  Static discovery (not execution): AST function names beginning with
  `test_` in 313 tracked Python test files total 4,536. All 4,479
  names from 2d0725c are retained under the same file/class; 57 added.
  The original 168 files retain all 1,485 baseline names plus 10
  additions. In the 90 inventory files the 736 definitions match the
  parameter-stripped case names. The 10 open PR files have 52 definitions.
  Preserve actual parameterized node IDs and receipts separately.
  All 31 failure names
  still resolve; 039 FAIL-05/06/07 moved from lines 22/31/39 to
  26/45/53. All 223 database IDs map to 191 definitions in 16 files
  unchanged from the audit, with 33 repeats. None is a passing receipt.

  GAP-01.9: expand the two collection skips statically, without importing
  either module. 082: 20 Manager checks (4 public, 12 authenticated,
  4 static assets). 151: 14 obsolete SDK checks (7 basic, 5 strategy,
  2 authentication). These 34 method names are not 34 observed skips
  or passes. A4 owes isolated Manager evidence and reviewed current SDK
  equivalents, not restoration of the retired client.

  For `tests/accounting/test_release_lane.py`, the reviewed Phase 1
  selection retains 97 of 104 cases. The seven explicit deselections
  must pass separately in the isolated fixture step. The three cases
  matched by the reuse filter are part of the 97. The standalone and
  both scripted filters each omit 101 occurrences; do not count these
  as 303 distinct gaps. GAP-01.3 still requires per-invocation proof.

  Open PR files before the 882 receipt: A2 018 (FAIL-02–04),
  119 (FAIL-16, separate seed semantics) and 149 (database-backed
  carryover); A5 089 (FAIL-11, import policy); A4 108, 116 and 153
  (FAIL-14/15/21, unknown PnL, signed roles, external error behavior);
  A3 162/163/166 (FAIL-23–26/31, signed roster). Keep 060 initdb replay,
  136 Redis AOF recovery and 154 audit-chain continuity mandatory on
  affected PRs and every candidate. Do not use a live service for them.

  Use temporary paths and stub commands in 034/047, repository-only
  scan 088 and the reviewed strategy tree for 048. In 014 suppress
  refresh and server start; retain the real TLS refusal and verify
  the five read-only mounts. A4 must still address refresh before TLS
  validation. Isolate 050/075/077/109/117/160
  and Manager audit writes at the test boundary; do not change product
  logic. Revert the expanded CI step, checker, manifest, test fixtures,
  documentation and matching overlay hashes together. No runtime state
  or migration exists to undo.

  **089 / FAIL-11 · open, 13 sites at 8698424e.** Eight required
  dependencies already return a denial, unavailable result or error:
  `scripts/verify-v4-source-lock.py:27`, `nui/manager/identity_repair.py:18`,
  `nui/manager/accounting_admin.py:23`, `nui/sdk/yaml_from_dataclass.py:154`,
  `nui/sdk/supervisor_onboarding_contract.py:476,540`,
  `nui/sdk/execution_events.py:105` and
  `scripts/v4/verify-release-manifest.py:1104`. Require negative tests of
  these outcomes. The remaining five sites need explicit checks of
  import failure inside a dependency versus its absence: alert delivery
  (`nui/manager/background.py:274,277`), symbol equivalence
  (`nui/manager/symbol_utils.py:61`), accounting-type identity
  (`nui/sdk/venue_binance.py:48`) and offline KPI parser equivalence
  (`scripts/kpi/kpi_b_fm_firing.py:48`). A warning is not delivery.
  No new allowlist, waiver or product change.

  **A1 / GAP-01.2, .7–.8 · 089 · SEC-01, GIT-01, DOC-01 ·
  implemented-verified, eight required imports only.** Test a missing
  package, a missing transitive dependency and an internal import error
  at each site. Preserve all previous cases and controls. In
  `tests/v4/test_source_lock.py`, `tests/v4/test_release_manifest.py`
  and `tests/v4/platform/test_onboarding.py` require unavailable evidence,
  refusal to verify or release, and denied readiness and source binding,
  respectively. In `tests/v4/test_pf3_execution_events.py` preserve
  plain IDs and reject unverifiable native UUIDs. Require the Migration
  governance selection on both ordinary events.

  Require distinct denial reasons for both Manager connectors in
  `tests/test_identity_repair_manager_api.py` under Accounting safety.
  In `tests/test_forbid_unknown_fields_coverage.py` (048) distinguish
  required fields from zero defaults. Require the original 11 IDs
  plus three msgspec cases in the guarded strategy selection.
  Register six definitions (24 cases) in
  `tests/v4/test_github_governance.py`. See the
  [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  Keep the scanner and its 13 reported sites open. This does not select
  file 089, qualify the five fallbacks or change any product behavior.
  Roll back the tests, fingerprints, inventory and selector digest,
  documentation and development pins together.

  **089 · five fallback sites remain open.** Offline diagnostics only:
  Manager symbol normalization matched the locked strategy helper
  (`bb498649f9ecee152c397d2d7f8a731496609905`) on 360 inputs
  (358 distinct); this is not general equivalence. The KPI fallback
  preserved all 17 families in `tests/fm_patterns.yaml` but omitted
  `baseline_date`, `distinct_families` and `firing_at_baseline`.
  Isolated import branches in `background.py` and `venue_binance.py`
  can select the absolute provider even on an internal import error.
  With both providers unavailable the notification branch only warns;
  the accounting-type branch raises. Importing `accounting_types.py`
  under both names produced nine distinct class pairs with matching
  field names. Check provider identity before relying on Manager
  `isinstance` checks. No deployed import topology or delivery inferred.

  **Implemented-verified (875-case ordinary selection only)** at `3c8828b151f56be7e15d9d737df8f2ace0ed26f9`.
  [push 53125993828](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53125993828) and
  [pull_request 53125997375](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53125997375)
  passed all five required jobs each. Push tested the head; PR used
  merge `35805de80dc5a52c4544482fef37e8dff2e55510`.
  Both recorded 333 foundation, 33 command, 422 isolated, 11 strategy
  and 76 migration passes. This is not database or release evidence.

  **GAP-01.2 / GAP-01.7 · static definition check (receipt under GAP-01.3).**
  In `tests/v4/test_github_governance.py`, compare changed suites to
  `3c8828b151f56be7e15d9d737df8f2ace0ed26f9`. Preserve all 4,536
  file/class-qualified test functions, their sync/async kind and
  decorators, and check class bases, static skip calls and collection
  controls. Detect duplicate classes, direct module and test-class
  rebinding/deletion and undispositioned names. This increment adds 30
  selector-test functions, four governance functions including the
  classifier's stub import and one baseline-governance function: 4,571 definitions,
  still 313 files. The new functions test A1 controls on ordinary pushes
  and PRs. The Python 3.12 fingerprints cover names, kinds and decorator
  shapes, not test behavior, dynamic parameters or actual collection.
  Preserve separate review of behavioral changes, per-node obligations
  and the original three registers. This does not close any of the ten
  outstanding Required PR sets.

  **A1 / GAP-01.2, .7–.8 · 018 · GIT-01, DB-01, DOC-01 ·
  implemented-verified, test-only diagnostics.** Preserve the original
  three FAIL-02/03/04 identities in `tests/test_assert_alembic_head_messages.py`.
  The old fixture mocked a driver, not the current engine factory.
  Test the legacy initialization, unknown-revision and known-mismatch
  diagnostics and a matching-head control. Require real Alembic script
  discovery and SQLAlchemy imports, synthetic DSN and engine, and a
  mocked revision read. Check connection cleanup and engine disposal.
  No driver connection, real DSN, migration or adoption. No change to Manager.

  In `tests/v4/test_github_governance.py` bind the exact skip-free
  replacement and require all four IDs. Preserve the prior 875 IDs
  in `tests/v4/fixtures/ci_required_cases.json`. Update its digest in
  `scripts/v4/check-ci-selection.py`. Require the existing guarded
  Accounting step on both ordinary events. Reject an absent dependency,
  skipped or changed case, changed source or failed teardown. Follow
  the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  Historical counts above remain scoped to their revisions.

  At the 882 receipt: 4,626 definitions, 313 files; 146 direct plus
  91 additional = 237 selected, 90/99 Required PR files. Nine Required
  PR sets remain outside selection: 089, 108, 116, 119, 149, 153, 162,
  163 and 166. Count 882 inventory cases across 39 invocations, 156
  report files. Require review and both exact event receipts before
  accepting the three diagnostic corrections. Roll back the fixture,
  inventory, selector digest, governance checks, documentation and
  development pins together. No runtime rollback or database evidence.

  **A1 / GAP-01.2, .7–.8 · 119 INT-017 supplement · GIT-01,
  DB-01, DOC-01 · implemented-verified, source assertions only.**
  The original 119 metadata checks in `tests/test_p1_wave_2_3.py`
  read the Manager wrapper, not the delegated helper. They can match
  the wrapper definition and its docstring after deletion of the
  startup call or delegation. Preserve the two original tests, the
  other 17 cases and FAIL-16; do not count this supplement as 119.

  In `tests/test_manager_metadata_seed.py`, check the startup hook
  and call before yield in `nui/manager/manager.py`, the wrapper
  binding and alias from `nui/manager/helpers.py`. Check the helper's
  seven key/default pairs, system scope, non-overwriting conflict
  clause and commit placement. Reject changed signatures, shadowing
  and substitutions. This checks declarations, not runtime reachability,
  actual idempotency or handling of failure. No Manager or DB import
  by the tests and no schema or product change. Require A2 database
  proof before relying on the policy.

  Extend `tests/v4/test_github_governance.py` and
  `tests/v4/fixtures/ci_required_cases.json`. Add only these three
  IDs to the 882-case inventory. Bind the digest and 144-file
  isolated upload in `scripts/v4/check-ci-selection.py`,
  `scripts/v4/ordinary_ci_steps.py` and `tests/v4/test_ci_selection.py`.
  Require the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
  and both exact events. INT-017 alone: 4,629 definitions in 314 files;
  146 direct + 92 additional = 238 selected. Remain at 90/99
  Required PR files. Roll back the supplemental test, registrations,
  fingerprints, documentation and development pins together.


- [ ] **GAP-01.3 · A1 reporting.** Retain redacted pytest `-ra` summaries
  and JUnit XML per invocation with collected and deselected node lists,
  skip reasons, job and attempt, event, route, head, actual checkout,
  dependency and image identities, runner prerequisites and artifact hashes.
  Record conditional step decisions separately. Reconcile the seven
  explicit Phase 1 deselections in `Run the accounting release lane` with
  their seven passing counterparts in `Run isolated accounting fixture
  regressions`. Each of three focused reuse checks
  passed three and deselected 101 through the same filter. Verify every
  required counterpart in the broad or isolated run. Never count these
  303 filter occurrences as distinct missing tests.

  **A1 / GAP-01.3, .7 · DATA-01, REL-01, GIT-01, DOC-01 ·
  implemented-verified, M2B offline receipt only.** Keep the 885
  report inventory separate. In `.github/workflows/ci.yml`, repeat
  exactly 13 test families in the existing network-isolated fixture
  step before its unmodified broad and PF2 invocations. Require both
  exact events and [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).

  In `scripts/v4/m2b_fixture_receipts.py` bind 49 IDs to the checkout:
  24 acquisition, ten archive planning, nine catalog and six publication
  cases. Use `scripts/v4/check-ci-selection.py` to reject an unexpected
  collected or scheduled multiset before fixture setup. No missing,
  extra or substituted IDs. Preserve each successful setup, body, call,
  teardown and child shutdown check. In `scripts/v4/ordinary_ci_steps.py`
  retain earlier evidence modes; require the 885 inventory for the new
  workflow's upload projections. Exercise these controls with inert cases
  in `tests/v4/test_ci_selection.py`. Register one additional definition
  there and three in the new durability supplement in
  `tests/v4/test_github_governance.py`. Combined: 4,647 definitions,
  147 direct and 92 additional files, 239/315 selected, still 90/99
  Required PR files. Do not double-count repeated passes.

  Roll back the command, observer, audit changes, trials, registrations,
  documentation and development pins together. No dependency or product
  changes. These ordinary log summaries neither authenticate the checkout
  nor replace per-invocation retention, protected review or full coverage.

  **2027-01-01 · GIT-01, SEC-01, DOC-01 / GOV-01 / R13 · ordinary
  inventory reports only (receipt below).** Depends on the
  875-case selection above.
  Extend `scripts/v4/check-ci-selection.py` and
  `tests/v4/test_ci_selection.py`. Require all five groups to return
  exact completion evidence from child processes after test shutdown
  handlers. An early zero exit, missing or conflicting evidence, or
  malformed diagnostics must fail. Keep one process per isolated suite.
  The parent checks the process result and private execution evidence
  separately from report events. No change to the 875 IDs.

  In `.github/workflows/ci.yml`, retain only previously verified successful
  batches. Enforce exact producer and upload policies in both governance
  suites. Require 38 invocations, 152 files and three distinct artifacts
  per ordinary event. See the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
  for the trust boundary, commands, identities, retention and stop rules.
  Require separate review, independent exact-head event checks and
  matching uploads. Roll back only this checker, CI, tests, documentation
  and affected source-lock entries together; no runtime rollback.

  **Implemented-verified (definition check and successful 875-case
  report batches only)** at `94c16d837171e8aadcf8e68d5ad70a264c04855b`.
  [push 53132966993](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53132966993) and
  [pull_request 53132970408](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53132970408)
  passed all five required jobs each. Push tested the head; PR used
  merge `600ab0333b72f77b1d1db5d9030e5642b6b8856b`.
  Each recorded 333 foundation, 33 command, 422 isolated, 11 strategy
  and 76 migration passes. For each event, upload logs and GitHub
  metadata agree on the three artifact IDs and ZIP digests. Producers
  reported 8 + 136 + 8 files. No independent archive download,
  database qualification or release approval.

  **Still open:** hosted failure retention, per-invocation evidence
  beyond the 875 cases, target-specific step checks, prerequisite and
  dependency provenance, classified skip reasons, independent protected
  reconciliation and signed retention. A candidate-controlled diagnostic
  cannot independently qualify its own execution.

  **A1 / GAP-01.3 · GIT-01, SEC-01, DOC-01 · implemented-verified,
  ordinary Accounting selection overlap only.** Require ordinary step
  reconciliation and the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  Bind four step labels in `.github/workflows/ci.yml` to five pytest
  invocations. Keep the selectors and command bodies unchanged. Match
  exact passed and deselected IDs by digest from the observation hook in
  `tests/accounting/conftest.py` against independent expectations in
  `scripts/v4/accounting_lane_receipts.py`. Require 97 broad and seven
  isolated passes; all three reuse triples must match the same subset.
  Missing evidence blocks acceptance even if pytest exits successfully.

  In `tests/v4/test_ci_selection.py` use inert tests named from syntax.
  Reject absent or swapped reports, substitutes, skips, xfail/XPASS,
  unsuccessful setup or teardown and cross-event/attempt replay. Extend
  `scripts/v4/ordinary_ci_steps.py` for the reviewed workflow hash.
  Check only the four exact environment additions and the reviewed test
  names in `tests/v4/test_github_governance.py` and check the two
  companion bindings in `tests/v4/m2b/test_ci_contract.py`.
  Keep the historical classifier inputs and all 104 inventory records
  unchanged. Only current source and inventory hashes move in
  `tests/test_subaccount_baseline_v2_governance.py`; FAIL-22 is now at
  line 2212. With nine traceability/order tests, one permissions test and
  this one overlap test, this subset adds 11 definitions in 313 files.
  Require independent review and both exact events. Roll back these
  changes, matching documentation and development pins together. No
  change to product, database or live authority. Other invocation reports,
  target qualification and independent protected aggregation remain open.

  **A1 / GAP-01.3 · GIT-01, SEC-01, DOC-01 · implemented-verified,
  ordinary upload metadata through 882 only.** After the ordinary step checks,
  require the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
  with `--uploads` in `scripts/v4/ordinary_ci_steps.py`. Bind the exact
  reviewed inventory to 8/136/8 files for 875 cases, 8/140/8 for 882
  or 8/144/8 for the subsequent 885-case supplement.
  Require distinct per-event uploads from the expected jobs. In
  `tests/v4/test_ci_selection.py` reject partial or stale sets,
  mismatched counts, attempts, IDs, heads, jobs, actions and digests.
  Register these two tests in `tests/v4/test_github_governance.py`.
  This is an offline comparison of independently supplied projections;
  it does not verify archive contents or authorize their acquisition.
  Roll back the option, tests, registration, docs and pins together.

  **A1 / GAP-01.3 · GIT-01, SEC-01, DOC-01 · implemented-verified,
  local failure inspection only.** For the 875-case checker above,
  add a separate nonzero diagnostic mode in
  `scripts/v4/check-ci-selection.py`. In `tests/v4/test_ci_selection.py`
  require failed, skipped and interrupted disposable children to leave
  non-passing evidence. Reject out-of-inventory IDs, invalid reasons,
  unsafe files, stale identity, impossible stop order and reordered
  missing cases, even with recalculated hashes. This cannot authenticate
  a consistent reassignment among valid IDs. Retain strict success checks.
  Use the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  Roll back mode, tests, definition inventory and matching development
  pins together. No change to CI publication or retention policy.

  **A1 / GAP-01.3, .7 · GIT-01, DOC-01 · implemented-verified,
  direct Migration result comparison only.** In
  `scripts/v4/ordinary_ci_steps.py` add `--migration` after the ordinary
  run and step checks. Verify the 138 ordered IDs from the 13 existing
  direct test paths at step 22 of both Migration jobs. Do not add them
  to the separate guarded case count. Require the
  [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  In `tests/v4/test_ci_selection.py` compare the reviewed names with
  the workflow and sources. Deny wrong jobs, attempts, revisions,
  step numbers, outcomes, timing, progress, substitutions, duplicates
  and incomplete lists. Register these two tests in
  `tests/v4/test_github_governance.py`. Require independent review
  and both exact events. Roll back the check, tests, registration,
  documentation and development pins together. Does not establish log
  authenticity, collection completeness, JUnit or signed retention.

  **A1 / GAP-01.2–.3, .7 · GIT-01, SEC-01, DOC-01 ·
  implemented-candidate, direct lightweight execution only.** Require
  the 44 existing governance files to collect exactly 6,909 distinct
  node IDs, including 15 import-denial cases outside the 885. The
  separate native run must still pass all 17 expected exceptions.
  In `scripts/v4/pf2_native_receipts.py` compare the final selection
  with all collected IDs and the reviewed digest before setup. Compare
  starts, completed bodies and setup/call/teardown reports with that
  validated snapshot. Recheck the schedule before the first setup
  and count phase creation separately from report emission. Require successful session and subprocess
  completion. Include count and digest only on the lightweight side
  of the existing PF2 pair.

  In `tests/v4/test_ci_selection.py` extend the existing counterpart
  and paired-receipt cases. Reject duplicates, omissions, substitutions,
  filtered or bypassed collection, unexpected skips, xfail, masked
  phase errors, unlogged setups, missing or repeated calls and stale
  evidence. Register the two expanded decorators (18 added items,
  zero removals) in `tests/v4/test_github_governance.py`. Keep all
  27 supplemental and 64 original definitions for `test_ci_selection.py`.
  No changes to selectors, dependency inputs or production
  code. Require the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
  and both exact events. Roll back the observer, both complete test
  expansions (parameters and bodies), matching governance registration,
  affected documentation and development pins together. Preserve the
  parent acceptance and independent Rust inventory. Recompute pins for
  any retained documentation. This does not authenticate the runner,
  replace per-invocation reporting or resolve FAIL-11.

  **GAP-01.3 · A1 diagnostic candidate · GIT-01, SEC-01, DOC-01.**
  At `e7087a5b2c6476057a78f3c5c1ae40ab1c3eb8bf`, both
  [push 53179962492](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53179962492) and
  [PR 53179967782](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53179967782)
  failed the Migration inventory check before governance setup.
  Do not promote this revision. Local collection passed. Compare
  rejection reasons and full identities before changing any expectation.
  In the same observer and counterpart test, expose bounded diagnostic
  hashes on rejection only. Test omitted, extra, substituted, duplicated
  and deselected IDs and silence on success. Preserve the full digest,
  distinct count, membership and phase checks. Follow the
  [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  No diagnostic output qualifies a failed event. Both exact ordinary
  events remain required. Roll back the diagnostic, its assertions,
  related notes and matching development pins only. This does not
  remediate the underlying mismatch.

  **GAP-01.2–.3 · GIT-01, SEC-01, DOC-01 · implemented-candidate,
  automatic ID stability only.** At
  `94b7c1fdaec1d3f867ad8a878ecf675f4c28a661`,
  [push 53181819778](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53181819778) and
  [PR 53181824305](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53181824305)
  rejected precisely the digest. Both selected 6,909 distinct IDs.
  Long automatic labels differed in eight cases across six families.
  Reproduced by comparing the local pytest 9.0.2 full digest
  `967bb3316f193c67da7029b10dd41874fc9fc0319668c247eae15b687c37e636`
  to the hosted 9.2.0 digest
  `af37b41e7fa165b51a3fff9ebe8684fc5621e4ad29c558daf18d229edfd0b6b8`
  using the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  Neither is a fallback pin.

  In `scripts/v4/pf2_native_receipts.py`, bind long automatic
  lightweight labels to argument, type and original value digest.
  Change only those eight labels and bind the full sorted selection
  to the single new digest in the guide. In the existing counterpart
  test in `tests/v4/test_ci_selection.py`, require length boundaries,
  byte sensitivity, type separation and UTF-8. No selector, dependency,
  native ID or product change. Require the full observer and ordinary
  event checks above, independent review and clean detached checks.
  Roll back hook, digest, test additions, notes and development pins
  together. Retain both failed revisions and their evidence.

- [ ] **GAP-01.4 · A1 environment coverage.** Use disposable synthetic
  secret files to check presence, absence and permissions without loading
  any live credentials. Require matching native-enabled passing node IDs
  for every lightweight native skip on each applicable target. Confirm
  imported package provenance. Deliberately omit the native package and
  the counterpart receipt in controlled tests. Each missing mandatory
  prerequisite or receipt must fail qualification.

  **2027-01-01 · A1 / GAP-01.4, GAP-01.7 / GIT-01, SEC-01, DOC-01 ·
  ordinary synthetic counterparts (receipt below).** Build
  on the definition and reporting checks above. In
  `tests/test_a1_no_v2_paths.py` replace the environment-dependent
  skips with 17 static and disposable cases. Check Compose declarations
  and installer behavior as source, including the distinction between
  first provision and populated demo slots. Never inspect operator files.

  For ordinary events require the GAP-01.3 step decisions first.
  In `scripts/v4/ordinary_ci_steps.py` reconcile both five-job metadata
  sets against independently supplied run and attempt IDs, head and
  reviewed workflow digest. Reject substituted or missing steps even
  if totals agree. Require the ordinary Migration and M2B producer
  steps to succeed. Keep the 19 static-route and three M2A-route
  workflow skips distinct from pytest outcomes. The offline check
  does not authenticate its inputs or replace a protected aggregate.

  In `.github/workflows/ci.yml` observe the two existing PF2 invocations
  with `scripts/v4/pf2_native_receipts.py`. Require the 17 exact IDs
  skipped only for top-level package absence under Migration to pass
  under M2B on the same event, attempt, head, checkout and tree. Check
  loaded native files against one installed distribution. A missing
  package on M2B, missing counterpart, changed source, substituted
  arguments or incomplete execution must fail. Require the
  [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md) on
  push and PR, not just matching totals. No new job permission,
  upload or dependency. No native host or venue startup.

  Keep the invocation checks in `tests/v4/test_github_governance.py`
  and `tests/v4/m2b/test_ci_contract.py`, adverse controls in
  `tests/v4/test_ci_selection.py`. Pin the replacement slot suite
  and check import rebinding and direct skip aliases. Retain 4,571
  definitions at `94c16d837171e8aadcf8e68d5ad70a264c04855b`
  plus 23 additions (six slot, 16 selector and one governance).
  Include the ordinary step checker in the same rollback.
  Revert this workflow, observer, tests, documentation and development
  pins together. No runtime state to undo. Target-specific provenance,
  other skips, independent aggregation and actual package qualification
  remain open.

  **GAP-01.4 · identity-swap correction.** At
  `2922e464e03024b3c99e9d1f9f361e9e63193d14` both
  [push](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53139118151)
  and [PR](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53139123637)
  failed Migration (2 failed, 6,755 passed, 17 skipped each). Both
  swapped-node negatives reported success from the child under pytest
  9.2.0. Writing a private attribute did not prove an identity swap.
  In the disposable child only, swap public IDs and require the real
  observer's argument rejection for both reversed parameter/ID pairs.
  Run `pytest tests/v4/test_ci_selection.py -k 'pf2_observed_counterpart and swapped-node'`
  and both exact events. No observer, selection, skip or runner change.
  Roll back only this test correction, notes and development pins together.

  **Implemented-verified (ordinary step mapping and synthetic counterparts
  only)** at `2143e84af95ff8c256537916fb46be4eb7f786c7`.
  [push 53141043954](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53141043954) and
  [pull_request 53141047318](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/53141047318)
  each passed 5/5. PR merge checkout `2c4951500c50b822030f637b07a91c8b1acc72c9`
  matched the push tree. Per event: 17 disposable slot passes, 17
  lightweight native skips matched to the same 17 passing native cases,
  62 ordinary workflow steps passed, 19 static and three M2A steps
  skipped as designed. No proof of package origin, live slot state or
  database qualification. The earlier rejected revision remains denied.

- [ ] **GAP-01.5 · A2 PostgreSQL assurance.** Reproduce the CI skip reasons
  on isolated runners. Before any Python database group, build and verify
  one revision-tagged disposable PostgreSQL image and the matching Manager
  image. Bind image IDs to the tested revision. Propagate the verified
  `NT_V3_PG_IMAGE` to both Python phases and UI checks. Verify daemon,
  driver, migrations, health, isolation and role prerequisites. A missing
  prerequisite must fail the mandatory job. Require node-level passing
  proof for the 223 matched cases or reviewed equivalent replacements,
  including 80 reservation concurrency, 27 journal, 23 identity repair
  and 12 atomic reset allocation cases. Retain both phase receipts for
  repeated cases. Require zero skipped mandatory database tests. Never
  substitute a UI result or a live database for isolated database evidence.
- [ ] **GAP-01.6 · A5 aggregate gate.** Require a protected, independently
  reviewed result reconciling all required jobs and node IDs on both
  events to the exact candidate. Test missing reports, mismatched head or
  merge evidence, unapproved suite shrinkage, zero collection, unexpected
  failures, skips or deselections, stale exceptions and absent counterpart
  results. Each negative case must block qualification. Require zero
  unexplained differences, all mandatory outcomes passing in their assigned
  environments and current signed evidence before G-RELEASE. Recheck at
  G-CUTOVER. CI success alone cannot close GAP-01.

###### GAP-01 follow-up acceptance

**Open · audit of 2d0725c.** The [GAP-01 evidence register](#gap-01-evidence-register)
is part of this gate. Its [168 files](#gap-01-file-register),
[31 failed cases](#gap-01-failure-register) and
[223 database cases](#gap-01-database-register) define the minimum scope.
The 168 files lacked direct ordinary-route selection. The 223 database cases
belong to other suites that CI selected. Never add their skip counts together.
Apply GAP-01.1–6, GAP-07 and the existing evidence and stop rules.

- [ ] **GAP-01.7 · A1 inventory.** Map every file and discovered node to
  the tested head, merge revision, event, route, target, owner, reviewer,
  expected outcome and receipt. Reconcile the 312-file baseline with
  additions, removals and renames. Track browser, native-core and companion
  suites separately. Require all 99 PR control sets on ordinary pushes and
  PRs, 18 integration sets on affected PRs and every candidate, and 15
  operational sets on the exact release. These 132 are unconditional.
  For the 27 conditional files require a pass when the feature ships or
  V3 fallback depends on it. Otherwise require signed proof of exclusion.
  For the nine historical files require an approved equivalent or explicit
  retirement. Preserve safety checks in mixed files. No unassigned IDs,
  silently removed cases or unapproved exclusions.

  **A1 / GAP-01.7 · SEC-01, GIT-01, DOC-01 · implemented-verified,
  adjacent path inventories only.** At
  `2143e84af95ff8c256537916fb46be4eb7f786c7`, keep the 313 platform
  files separate from 379 native-core Python tests, two native examples,
  85 Rust test paths, six browser specs and ten retired files.
  `tests/v4/test_github_governance.py` checks each path set on ordinary
  pushes and PRs. Reject a moved or absent file even if counts match.
  See the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
  for the five separately bound strategy roles. No assumption of
  execution, retirement, release approval, Rust inline coverage or
  compiled behavior. Platform governance owns membership. Native,
  dashboard and strategy owners still owe collection and execution
  evidence and independent disposition at the respective gates.
  Roll back the inventory guard, documentation and development pins
  together. No source checkout, selector or policy change required.

  **A1 / GAP-01.7 · RUST-01, GIT-01, DOC-01 · read-only inventory.**
  At `aa707f4019a4af75b138aefffbc8a84c6a313de7`, the
  `nautilus_core` subtree matches the adjacent baseline above at
  `083c28c235a1dea3c67651bc833393d3c49b1666`. Of 1,725 Rust files,
  616 contain the selected test attributes. Only 78 are among the
  85 named test paths. Retain the other seven paths and separately
  track the 538 additional paths under `src/`: 623 paths in the
  union. This augments the audit, not the automated path selector.
  Reproduce with the [operator check](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  Native owners must reconcile macro expansion, features, ignored
  cases, target-specific collection and actual execution before
  claiming coverage. No compilation, source change or qualification.
  Roll back only this note, its check instructions and development pins.

  **A1 / GAP-01.7, GAP-07 · DB-01, GIT-01, DOC-01 ·
  implemented-verified, synthetic database case identities only.**
  In `tests/v4/test_plan_traceability.py` extend the register and
  definition checks above. Collect inert names for all 223 IDs from
  191 functions across 16 suites. Compare the full names including
  48 parameterized IDs from 16 functions. Reject ID drift. For the
  parameterized functions reject unsupported signatures and dynamic
  inputs. Model undecorated names with zero-argument stubs. Register
  three tests in
  `tests/v4/test_github_governance.py`. Follow the
  [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md).
  This does not prove fixture binding or collection of the actual
  suites. All 223 executions and 33 Phase 2 repeats remain required.
  Roll back these tests, registration, documentation and pins together.

- [ ] **GAP-01.8 · A1–A5 failures.** Triage all 31 failures in 19 files
  by canonical GAP-01/FAIL-01 through GAP-01/FAIL-31 ID. Reproduce each with reviewed dependencies, distinguish
  environment, obsolete assertion and product behavior, and preserve the
  failing evidence. Record the decision, task, acceptance case and independent
  rerun. Require the original case or approved equivalent to pass. A changed
  fixture must still detect the original unsafe outcome. Apply GAP-01.7 to
  retirement. No relaxed assertions, unexplained retries or unresolved
  applicable failures.

  **A1 / GAP-01.8 · disposition check at 2143e84a.** Compare the 19
  failing test files with ca4e853. Only 039 and 157 changed. Rechecks
  of 039 (four passes) and 157 (one selected pass) support the existing
  receipts for FAIL-05–07 and FAIL-22, respectively. Of the 27 remaining
  findings, retain 13 Required PR (02–04, 11, 14–16, 21, 23–26, 31),
  six integration (12–13, 17–20), two release (09–10), five conditional
  (08, 27–30) and one historical (01). Keep the original register,
  owners and gates. This is not a rerun of the remaining 27. Required
  PR set 149 remains open independently of these failure IDs.

- [ ] **GAP-01.9 · A1–A5 incomplete runs.** Reconcile the 119 local skip
  records in 13 partial and nine skip-only files. Expand collection skips in
  files 082 and 151 into expected cases. Prove isolated Manager startup and
  current SDK smoke coverage. Supply disposable database, certificate,
  filesystem and endpoint fixtures. Include the five migration files and
  three foundation-only files in applicable ordinary CI. Require passing
  counterparts for every mandatory skip. Never use production credentials,
  endpoints or customer data.

  **A1 / GAP-01.9, GAP-07 · GIT-01, SEC-01, DOC-01 ·
  implemented-verified, static skip identities only.** Follow the
  GAP-07 register check. In `tests/v4/test_plan_traceability.py`
  require 119 historical local skips across 13 partial and nine
  skip-only suites. Bind 81 source anchors to 117 historical records
  using the literal parameter inputs in files 126, 137 and 159.
  Require the two separate collection skips at 082 and 151, preserving
  20 Manager and 14 retired SDK method names. Never count these
  34 methods as passing cases or additional observed skips.

  Use the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
  on a clean Linux checkout. Reject missing or shadowed owners,
  replaced identities, unregistered rows and non-regular source files.
  Five static check definitions plus one adjacent inventory definition
  and three failure-inspection checks brought the total to 4,614 at
  `938e91f94e287aa7446b6faa0f63baef4ca3986d`, before the 12
  later definitions for 018, 089, upload and parameter checks.
  Revert with the review inventory,
  documentation and development pins. Retain every later obligation
  for independent execution, replacement or signed disposition.

- [ ] **GAP-01.10 · A2 prerequisite diagnosis.** First retain an authorized
  isolated diagnostic run with the original prerequisites. Record Docker CLI
  and daemon checks, intended and selected image references, inspection
  exit status, actual digests, driver, schema and role checks immediately
  before each group. Retain per-node reasons and distinguish missing CLI,
  daemon failure, image lookup failure and missing Manager. Preserve
  uncertainty where historical reasons are unavailable. Apply GAP-01.5
  before acceptance. Use one verified revision-bound PostgreSQL image for
  both Python phases and the UI checks. Demonstrate that absent daemon,
  missing tag, incorrect image and missing driver each fail the required job.
- [ ] **GAP-01.11 · A2–A3 database execution.** Require passing evidence on
  isolated PostgreSQL for all 200 accounting and 23 safety cases or reviewed
  equivalents. Repeat the marked 27 journal, five calendar and one coordinator
  cases in Phase 2. Retain 256 phase-specific outcomes per qualifying event
  for this baseline. Count each distinct case once for coverage. Require zero
  unexpected skips, collection errors and failures. Exercise concurrency,
  financial replay, reset atomicity, attribution, epoch isolation, restart
  and role denial against disposable services. Require no duplicate economic
  effect, unauthorized write or unexplained balance. A simulated dependency
  error, matching progress pattern or UI pass cannot qualify a database case.
- [ ] **GAP-01.12 · A5 release and A6 cutover.** Independently reconcile
  all three registers against the signed per-target index, redacted logs,
  node lists, JUnit reports, environment versions, decisions, exceptions
  and expiry. Demonstrate that one missing file or case, unmatched repeat,
  wrong revision, unapproved retirement or stale receipt blocks promotion.
  Revalidate affected inputs and fallback evidence at G-CUTOVER. Keep CO1.4
  authorization separate. No checklist entry authorizes implementation.

###### A1 governance and source checks

- [x] **R13 · independent pin test.** Compare
  `tests/test_subaccount_baseline_v2_governance.py:2300–2312` against
  `.github/workflows/ci.yml:568,619` and `config/v4/fleet.lock.yaml:863–865`
  at the audited revision. Preserve the historical fixture separately from
  current policy. Require both assertions to pass and an unauthorized pin
  change to fail. Never derive expected and actual pins from the same input.
  Accepted under GAP-01.1 at `c88575f96b01317d22fe113065e32762b99b4eb8`.
  `test_runtime_policy_rejects_drift` covers tree, checkout, missing
  checkout, environment and coordinated workflow/lock drift.
- [ ] **R12 / R11 · order review.** Validate the prerequisite order above
  with a dependency graph and a dry run from a clean candidate. Reject any
  circular prerequisite, post-qualification artifact substitution, trust
  established by the downloaded bundle alone or early transfer receipt.
  Record the operator filename and distinct RC, stable and transfer signers.

  **A1 / R12, R11 · GIT-01, REL-01, SEC-01, DOC-01 ·
  implemented-verified, synthetic order only.** In
  `tests/v4/test_plan_traceability.py` rehearse the reviewed
  execution-table handoffs with independent synthetic inputs. Require
  PF10.1 before final PF9.2, unchanged candidate identity through
  stable verification and both rehearsal results before the transfer
  index. Reject cycles, missing receipts, substitution, trust from
  the download alone, reused signer labels and premature transfer.
  Use the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
  on a clean candidate and require both exact-head events. Roll back
  with the GAP-07 traceability checks, review inventory and pins above.
  No bundle, keys, role appointments or authority. Actual distinct
  signers, independent review and external receipts remain open.
- [x] **GOV-01.** Reconcile the historical `dabda68` assertion in
  `tests/test_subaccount_baseline_v2_governance.py` with the approved
  `bb49864` selection in CI and the fleet lock. Preserve separate historical
  and candidate baselines. Verify both routes and require the approved full
  commit and tree in each checkout. Never change a pin solely to pass a test.
  See GAP-01.1 for both accepted events. Historical assertions use
  the preserved workflow and lock; `test_checkout_is_verified_before_use`
  checks candidate checkout guards. No authority or settings change.
- [ ] **DEL-02.** Verify protected branches and tags, reviewer independence,
  workflow permissions, immutable action pins, isolated signing and exact-SHA
  push and PR results. Pin and hash CI dependencies. Compare collected tests
  with the required inventory. Missing suites, unexpected skips and untrusted
  runner inputs block approval even if selected jobs pass.

  **A1 / DEL-02 · GIT-01, SEC-01, REL-01 · implemented-verified,
  declared job scope only.** In `tests/v4/test_github_governance.py`
  keep the two reviewed workflows and ten jobs. Require inherited
  read-only permissions for five CI and three V3 jobs. Only the two
  existing V3 publishing jobs may declare the reviewed exceptions and
  release environment. Reject a job-level reusable call, permission or
  environment drift. Retain the action allowlist. This adds one governance
  definition alongside the nine traceability/order additions. Require
  the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md),
  independent review and both exact events. Roll back with the A1
  governance checks and corresponding documentation and pins.

  At `94c16d837171e8aadcf8e68d5ad70a264c04855b`, 50 action references
  use 11 full commit pins. Of 14 CI pip install commands across routes,
  five enforce dependency hashes, three specify versions without hashes,
  two install the local core and four include floating or implicit inputs.
  Pinning Actions does not close Python, browser, OS or runner provenance.
  No branch protection, isolated signing or credential claim.
  **A1 / DEL-02, GAP-01.3 · SEC-01, GIT-01, DOC-01 ·
  implemented-verified, Accounting version fingerprints only.**
  The Accounting job installs the CI-only strategy requirements before
  the Manager dependencies, build and runtime locks and local core.
  The first lock and the later build/runtime locks specify different
  versions of eight shared packages. Both prior Accounting jobs at
  `938e91f94e287aa7446b6faa0f63baef4ca3986d` logged installation
  of both sets. Installation logs are not the environment seen by tests.

  In `scripts/v4/check-ci-selection.py` check all eight version hashes
  in the parent for each guarded Accounting group at report generation
  and recheck. Keep PyYAML and include the other seven. Deny absent
  metadata or mismatches with the reviewed later versions. In
  `tests/v4/test_ci_selection.py` bind expectations to the later locks
  and test each missing or superseded package in all three groups.
  Register two definitions in `tests/v4/test_github_governance.py`.
  Require the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
  and both exact events. No installer, package, workflow, authority
  or permission change. Roll back checks, tests, documentation and
  matching development pins together. Full dependency closure,
  installed-byte provenance and protected aggregation remain open.

- [ ] Cross-reference all 23 §20.2 requirements, the previous V3 audit and
  each finding here against the current implementation, tests and receipts.
  Reconcile both canonical documents and their lock bindings. Track all
  2,220 unobserved statements, prioritizing provider, publication, catalog
  and acquisition failure paths. Review generated, dynamic, foreign-language
  and externally managed surfaces separately. Record coverage limits.

  **A1 / DATA-01, GIT-01, DOC-01 · implemented-verified,
  M2B fixture coverage only.** In `tests/v4/m2b/test_acquisition.py`
  add six tests (24 cases) for the existing acquisition coordinator.
  Reject invalid fetch types, unnamed or optional results, mismatched
  requirements, adapter, venue, market and time window on the second
  bar. Require the exact end boundary on both tuple and stream paths.
  Preserve staging ownership even under identical roots. Exercise
  interrupted writes, digest-only resume, duplicate parts, corruption
  and immediate repeatable revocation of both handles. Register only
  these additions in `tests/v4/test_github_governance.py`.

  In `tests/v4/m2b/test_binance_archive.py` require invalid provider
  inputs to fail before symbol resolution. Require distinct outcomes
  for missing selectors and unsupported intervals without scheduling
  archives for unresolved streams. Keep the original planning request
  construction and existing assertions. In `tests/v4/m2b/test_catalog.py`
  check native instrument coverage, venue, duplicate identity, duration
  and price conventions without writing a catalog. Four definitions
  (19 cases) across these two files. Keep both membership fingerprints
  in `tests/v4/test_github_governance.py`. No provider fetch or database
  use by these cases. Include these files in the same rollback.

  Together with INT-017, direct Migration and DEL-02 above:
  4,643 test definitions in 314 files. Require the existing M2B
  fixture job and the [operator checks](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md)
  on both ordinary events. Roll back test additions, registration,
  documentation and development pins together. No acquisition or
  source policy change. Current local module measurements do not
  identify or close the 2,220 original gaps. Retain all other
  provider, publication, catalog and acquisition obligations.

  **A1 / DATA-01 · implemented-verified, publication fixtures only.**
  In `tests/v4/m2b/test_publication_durability.py` reuse the existing
  locked fixture. Inject rename and sync failures. Require the original
  cause, discriminate failed quarantine from successful rollback, and
  observe sync of both parents and the actual directory fsync call.
  Keep calibration bytes and storage policy unchanged. Require the six
  cases in the 49-ID repeat above and include them in its rollback.
  A failed quarantine can leave a visible generation. This test does
  not demonstrate power-loss durability or safe runtime recovery.

- [ ] **Exit.** Require a reviewed policy revision and complete test selection.
  Resolve all in-scope failures and collection errors. Justify any historical
  exclusion by signed scope and regression replacement. Never exclude an
  active control solely because its test fails.

##### A2 — Establish database, evidence and service boundaries

Data, infrastructure and platform owners · security phases 1–2 · G-CORE

- [ ] **R2 · PF1 adoption.** Resolve the seed constraints in
  `postgres/init/01_schema.sql:145–161` and `06_ml_tables.sql:15–39`,
  revision 014 prerequisites and forward coverage of init 57/58. Retain
  the Manager head check. Exercise psycopg2 compatibility and Psycopg 3
  migration paths with locked versions. Require parity for generated IDs,
  rows, placeholders, percent literals, transactions and rollback. Compare
  fresh, populated upgrade and restored copies with zero unexplained schema,
  privilege, identity, balance or journal differences.
- [ ] **R3 · PF5.3/PF6.1.** Remove the dependency of
  `ntv4/risk_admission.py:1244,1504` on Manager by extracting only the pure
  decision from `nui/manager/order_reconciler.py:285`. Keep cancellation and
  persistence with their authorized owner. Include the evaluator and callers
  in the verified release context. Without a source checkout prove identical
  decimal results and denial reasons, including stale generation, missing
  evidence and uncertain ownership on every exposure increase.
- [ ] **R10 · PF10 service readiness.** Compare the resolved production
  graph with the synthetic template. Prove database → migration → Manager →
  Supervisor → strategy and provider → updater → ingestion → strategy
  startup, dependency timeouts and degraded restart without mutual waits.
  Verify native PostgreSQL and Redis persistence, network boundaries and
  independent alerts on each supported target.
- [ ] **DB-01.** Compare all 57 init scripts and the 18-revision chain.
  Resolve upgrade equivalents for init 57/58, revision 014 prerequisites,
  and conflicting `ab_test_results.seed` uniqueness and existing duplicates.
  Compare fresh, upgraded and restored disposable databases for exact schema,
  constraints, sequences, functions, triggers, ownership, grants, timestamps,
  row identities, stop epochs, drawdown baselines and replay results. A version
  stamp alone cannot authorize adoption. Preserve history without destructive reseeding.
- [ ] **DB-02.** Verify effective roles, inherited privileges, default grants,
  search paths and constrained definer functions. Prove cross-account denial,
  immutable audit history, chain verification and external retention.
  Exercise concurrent claims, lease expiry, requeue, terminal latch and replay
  after an active deduplication key expires. Require one economic effect.
- [ ] **DEL-04.** Apply Phase 2 to every production service. Reconcile the
  15-role synthetic inventory with actual images, users, mounts, ports and
  networks. Exercise native database process restart, durable PostgreSQL
  recovery, Redis loss and cold start. With healthy native probes, deny
  each of the eight writer gates on failed migration, stale proof, incorrect
  schema or insufficient rights. Verify durable state without Redis.
- [ ] **TR-02 / DEL-03.** The release allowlist omits admission and its
  Manager reconciliation dependency. Include the admission module, single
  pure evaluator, calculator and verified minimal imports. Test installed
  Manager and runtime from outside the checkout without Manager privileges
  in the runner. Require identical decisions and no approvals based solely
  on a synthetic single-position result.
- [ ] **Exit.** Attach schema and role comparisons, outage results, resolved
  topology, installed import inventory and parity vectors. Any unexplained
  difference or writer proceeding without fresh evidence fails the gate.

##### A3 — Verify market data, native execution and strategy safety

Execution, strategy and financial owners · G-CORE, G-EXTERNAL and G-STRATEGY

- [ ] **R9 · installed adapter.** Trace Binance factories through Python
  Spot/Futures selection and native HTTP calls. Record the actual factory,
  loaded binary paths, ABI, build IDs and account/environment identity,
  including missing credential behavior. Reject implicit account fallback.
  Require reproducible traces and independent venue completeness before
  declaring flatness. Reuse signing, quotas and retry handling unless
  measured evidence justifies a change.
- [ ] **R4 · emergency capability.** Match S1 V1C registration at
  `VisionDonchianV1C_NT.py:2647–2662` to the SDK exclusion at
  `nui/sdk/client.py:3219–3232`, bridge and active lifecycle subscriber.
  Derive readiness from the subscriber. On every approved strategy require
  one active handler and one durable terminal outcome after reconnect and
  replay. Disable unsupported capability and alert if the handler is absent.
- [ ] **R5 · uncertainty.** Preserve unknown journal and close lookup states
  across the bridge, command lifecycle and SDK. Bind intent to owner epoch.
  Replay competing closes, timeout, partial fill, stale feed, storage loss
  and restart together. Require zero duplicate exposure, no increase during
  uncertainty, continuous authorized protection and ledger convergence
  before resuming.
- [ ] **DATA-01.** Bind strict configuration, source registry, factory code,
  actor, target, time window and generation. Reject ambiguous serialization,
  duplicate fields, unsafe references and substituted settings. Bound public
  data destinations, responses, expansion, retries, storage and trace size.
  Recheck archive integrity and repair lineage. Reject stale data, missing
  pages, incomplete warm-up, cursor regression, conflicting overlaps and
  incomplete account or instrument coverage. Preserve independent protection.
- [ ] Reproduce the normalized dataset, catalog, trace and projections from
  independent inputs. Interrupt publication at each durable boundary, including
  quota and disk failures. Expose only a complete prior or new generation.
  Isolate simulation at process level. Keep synthetic, S11 observer, deployed
  comparison and actual fleet evidence distinct. Verify clock, retention,
  product, venue mode and rate limits per enabled environment.
- [ ] **ENV-01 / NAT-03.** All 21 modified Python/Cython source paths beside
  the inspected local package matched upstream. Verify all 133 patch-register
  differences (34 modified, six added, 93 intentionally pruned). Build and
  qualify the actual patched wheel per supported ABI and architecture.
  Record source, features, builder, installed extension paths, RECORD hashes
  and OCI identity. Run installed order ownership, hedge-side, position
  readiness envelope, serialization and safety-queue tests. Measure latency
  under saturation against approved limits. Reject stale or mixed unsafe lists.
- [ ] **NAT-01.** Identify the selected Rust or Python adapter. Prove that
  skipped, unconverted, unknown or filtered reports never establish flatness.
  Test Spot cash, dust, competing quotes, stablecoins and Futures hedge sides,
  missing instruments and genuinely empty responses against full account facts.
- [ ] **NAT-02.** Exercise cache connection exhaustion, failed writes and
  restart. Require visible loss of readiness, independent alerts and a proven
  durable source for reconstruction. A retry or logged error cannot count as
  persistence. Require measurements before additional Rust optimization.
- [ ] **TR-01.** Trace S1 V1C's advertised emergency-exit callback through
  the SDK exclusion, bridge and actual subscriber. Require exactly one active
  matching subscriber before advertising capability. Verify command-to-venue
  identity, missing consumer, restart between claim and publication, refusal,
  partial fill and delayed acknowledgement. Require independently verified
  flatness of the targeted venue position by the approved deadline or a
  visible unresolved incident with entries blocked
  and protection maintained. Repeat for every selected strategy.
- [ ] Use the signed fleet rather than active overlay filenames alone. Triage
  obsolete S1 paths, retired S7 cases, V2-dependent fixtures, S8 collection,
  smoke tests, missing delegates, fake order tags, read-only properties, fee
  assumptions and lifecycle SQL string assertions. Test actual claim behavior,
  daily-kill numeric and legacy values, nulls and shared recovery. Reconcile
  S6 initial equity across test, code and configuration with approved account
  settings. Require zero unexplained differences in active strategy behavior.
- [ ] **TR-03.** Bind every increase to fresh owner epoch, complete journal
  watermark, account generation, atomic reservation and independent native
  risk decision at dispatch. Interrupt journal writes and replay concurrent
  fills. Block increases on lost proof. Race two individually admissible increases
  whose sum exceeds the account cap, including a list submission. Require
  zero oversubscription. Verify exact fees, funding, transfers,
  partial fills, corrections and manual attribution without double counting.
- [ ] **TR-04.** Exercise submit, amend, reduce, cancel, resubmit and emergency
  close under concurrent requests, missing overlap lookup, lost acknowledgement,
  cancel/fill races, reconnect and restart. Reconcile pending intent, leaves
  and side-specific exposure before retry. Prevent duplicate closes or reversal
  while preserving authorized protective actions and durable stop states.
- [ ] **Exit.** Require installed native results with the synthetic actor at
  G-CORE. Qualify each strategy and venue only at its later authorized gates.
  Require separate SC1.5 demo/paper authorization before G-RELEASE. Zero unauthorized
  dispatches, duplicate effects, unexplained ledger deltas, exposure above
  approved caps or gaps in protection. A queue acknowledgement is insufficient.

##### A4 — Enforce human control, confidentiality and agent isolation

Identity, security and monitoring owners · security phases 3–4 · recheck at G-RELEASE

- [ ] **GAP-02 · session termination deadline.** Use one server-side
  authority for browser access, refresh families, live and replay streams
  and queued work. Document separate machine credential policy. On logout,
  expiry, revocation or privilege removal, invalidate the refresh family,
  reject stale credentials and prevent old sessions from reconnecting.
  Require termination across all replicas within **5 seconds maximum**
  of the authoritative change or scheduled expiry, whichever applies.
  This is a proposed acceptance limit for security and risk approval before
  qualification. Record clock uncertainty, event time and last accepted
  action per replica. Include uncertainty in the worst-case result.
  Test Redis loss, flapping, failover, replica restart and stale queued
  commands. No grace for consequential writes. Recheck at dispatch and deny
  immediately on stale or uncertain authority. Require zero unauthorized
  effects, no token values in evidence and no restoration on reconnect.
- [ ] **GAP-03 · protection without an operator session.** In isolation,
  establish a protected simulated position and a pending privileged command.
  Expire or revoke the operator session while the authority store is
  unavailable. Verify uninterrupted preauthorized protective management
  throughout disconnect, failover and restart. Require zero new exposure
  from the denied request,
  no unauthorized cancellation, reset, restart or resume, and zero
  protection gaps. Compare protection IDs, quantities, stops and owner
  against independent observations before, during and after. Confirm alert
  delivery and a blocked entry state on uncertainty. Recovery requires
  fresh authorization. Never grant new trading rights for this test.
- [ ] **GAP-04 · relay and terminal kill.** Race reactivation against a
  terminal kill in both delivery orders. Delay acknowledgement, replay the
  same command after the deduplication window and repeat with the same ID
  and changed payload. Restart the relay and old worker during rollback.
  Require durable terminal disposition for every pending command, one
  authorized effect per economic identity, zero stale or duplicate effects
  and zero automatic resume. Verify the kill latch and protection survive.
  Match redacted request, owner epoch, dispatch and completion receipts
  to independent state. Acknowledgement alone cannot prove execution.

- [ ] **R6 · PF7/PF9 authority.** No direct runtime caller of
  `nui/sdk/operational_controls_contract.py:254` was established. Demonstrate
  that decision or equivalent enforcement at each mutation and consumer,
  including relay, SDK and automation. Reconcile additions and removals
  against the prior route inventory. Bind individual or machine identity,
  account, environment, approval and expiry. Denied cross-scope or replayed
  requests must produce no unauthorized command, order or secret output.
  Retain independent decision logs and verify effective assistant/CI grants.
  No runtime LLM trading integration was established.
- [ ] **R7 · sessions.** Inventory the custom HS256 path in
  `nui/manager/auth.py:127–172`, shared password, token responses, browser
  consumers and Manager revocation grace. Select one maintained decoder
  with fixed algorithm, explicit issuer, audience, type, expiry and required
  claims under [RFC 8725](https://www.rfc-editor.org/rfc/rfc8725). Prefer
  approved identity infrastructure. Evaluate a maintained declared library
  first, or PyJWT if justified. Document compatibility, MIT notices, locked
  dependencies and session rotation. Never run permissive parallel decoders.
  Preserve rate limits, CSRF and HttpOnly/SameSite cookies. Require provisioned
  secrets, trusted TLS termination and Secure cookies. Missing secrets block
  production startup. Separate machine and browser responses. Prove no
  browser JSON or log contains bearer or refresh credentials. Exercise
  logout, rotation, stream expiry and multi-replica outages. Deny sensitive
  writes while revocation is uncertain.
- [ ] **R14 · input contracts.** Compare dictionary inputs in Manager
  `routers/strategies_2.py:204–215,501–534` and `routers/trades.py:668–697`
  with strict Pydantic v2 accounting and identity repair models. Reuse
  equivalent validators and retain command allowlists. Pin the tested
  dependency directly. Replay valid legacy requests with unchanged decimal
  strings, side, account, owner and idempotency semantics. Reject malformed
  values and unknown fields before enqueueing.
- [ ] **AC-01.** Verify login, refresh rotation, logout, long-lived streams,
  revocation during Redis loss and failover, TLS, cookie flags, CSRF, trusted
  proxy handling, bounded rate limits and subscriber capacity. Prove no
  script-readable session credentials and no privileged action on stale authority.
- [ ] **AC-02.** Re-inventory all 140 observed declarations (93 GET and
  47 non-GET), dynamic routes, browser, SSE, CLI and dispatch consumers.
  Verify read-only projections, account scope, stale UI, metadata allowlists,
  session expiry, reauthentication and independent approvals. Test wrong
  environment, self-approval, replay, changed target and revoked user at both
  ends. Require zero unapproved effects including reset, restart or forced exit.
- [ ] **AC-03.** Give the security custodian immediate responsibility for
  historical Telegram retention review. Minimize records before logging or
  audit, including rejected recovery input. Protect original financial records.
  Revoke affected material under incident authority if exposure is confirmed.
  Synthetic markers must be absent from logs, DB audit payloads, alerts,
  backups of new records, exports and assistant inputs.
- [ ] **AC-04.** Inventory Manager, SDK, bridge, relay, automated remediation,
  scheduler, kill daemon, supervisors, queues and manual tools. Restrict
  actuators and prove late work, retries or restart cannot override a stop.
  Attest segregated exchange identities with no withdrawal or transfer rights.
- [ ] **AC-05.** Verify actual assistant, CI and deployment grants outside the
  model. Exercise stored and indirect untrusted text through restart and
  rendering. Require zero secret disclosures, privileged tool calls, signing,
  policy overrides or unauthorized state changes. Retain redacted decisions.
- [ ] **Exit.** Supply the effective permission matrix, denial tests, browser
  and stream results, independent monitor-loss detection and end-to-end alert
  delivery, acknowledgement and escalation evidence for the actual candidate.

##### A5 — Qualify distribution and recovery

Release engineering and recovery owners · security phase 5 · G-RELEASE

Apply [GAP-01.6](#gap-01-ci-findings-and-mandatory-acceptance) and [GAP-01.7–12](#gap-01-follow-up-acceptance) to the
release candidate alongside the following scan gate. Both must pass.

- [ ] **GAP-01 scan evidence · release engineering.** For each final
  target and installed image, bind the SBOM, OS packages, wheels, native
  libraries and CI tools to digests. Record scanner name and version,
  advisory database date and digest, UTC scan time, approved freshness
  policy, affected version, applicability, disposition and owner. Require
  independent review, rationale, compensating controls and expiry for any
  permitted exception. Test missing or stale data and an expired exception.
  Each must block promotion. Rescan changed inputs. Require zero unresolved
  applicable critical or high findings and no unreviewed inventory gaps.
- [ ] **GAP-05 · upgrade identity and recovery keys.** For every supported
  upgrade on both architectures retain one durable operation ID from
  preflight through final outcome, including retries, restart and rollback.
  Bind predecessor and target digests, writer fences, backup ID and journal
  watermark, stage intent and commit, replay cursor, checksums and verdict.
  Interrupt each stage before and after commit. Require deterministic
  continuation or fenced recovery with the same ID and no duplicate
  migration or economic effect on repeated replay. Exclude concurrent upgrades.
  Restore to a clean isolated host with separately controlled recovery keys
  obtained through authorized custody, independent of the backup and failed
  host. Missing, wrong or revoked keys must block recovery and alert without
  destructive writes. Retain redacted key references only. Verify permissions,
  stops, strategies, configuration and per-account events through the final
  watermark. Require A5 RPO/RTO, zero unexplained differences and no
  automatic trading resume. Repeat under C on the stable download.

- [ ] **R8 · dependency disposition.** Manager FastAPI 0.115.0 requires
  Starlette ≥0.37.2 and <0.39.0, excluding the first fix at 0.40.0 for
  [GHSA-f96h-pmfr-66vw](https://github.com/Kludex/starlette/security/advisories/GHSA-f96h-pmfr-66vw).
  Both python-jose advisories below first received fixes in 3.4.0. These
  historical floors do not establish current support or runtime exposure.
  Check actual call sites and installed images before removing unused jose
  or passlib. Qualify FastAPI, Starlette and Pydantic together. Recheck
  Python 3.12 security updates, Rust 1.93.1 and distributed standard library,
  Cargo, npm, CI and base layers against current vendor advisories. Require
  signed inventories and passing API, middleware, stream, auth, migration
  and installed-service tests. Retain separate platform MIT and core
  LGPL-3.0-or-later notices and verify binary source and fleet distribution
  rights before release.
- [ ] **R10 · B and C.** Publish one operator bootstrap and signed target
  payloads. Compare every pre-upload wheel hash, ABI, architecture and loaded
  module against each installed image. Require zero local builds on both
  architectures, online and preloaded offline. A5 accepts only RC evidence.
  Repeat on the stable download at C after promotion.
  Keep V3 release isolation intact. A synthetic AMD64 bundle cannot qualify
  a production target.
- [ ] **R11 · trust and recovery.** Retain established manifest parsing and
  Ed25519 verification with independent key identity. Test wrong target,
  absent assets and invalid metadata with zero privileged writes. At every
  supported upgrade failure boundary compare strategies, configuration,
  balances, journal and later facts against independently restored evidence.
  Require automatic rollback only within the fenced compatibility envelope
  below. Otherwise stop safely, preserve evidence and escalate.
- [ ] **DEP-01.** Resolve direct and transitive dependencies per shipped
  service. Reconcile Manager's python-jose 3.3.0 declaration with actual use,
  GHSA-cjwg-qfpm-7377 and GHSA-6c5p-j8vq-pqhj. Remove unused dependencies or
  verify maintained replacements. Review Python, native, CI, OS and container
  inventories against current advisories. Require exact hashes, SBOMs and no
  unresolved applicable critical or high issues.
- [ ] **DEL-01.** Complete the final milestone’s package and installation
  checks for the release candidate (RC) before G-RELEASE. Stable promotion
  and verification complete milestone C. Only A6 issues transfer receipts.
  Verify independent bootstrap trust before privileged changes,
  signed prerequisite sources, precompiled wheel completeness before upload,
  immutable tags, signer separation and actual loaded image layers. Reject
  tampering or wrong targets. Prove one-command online installation and
  disconnected installation on each approved platform with no local build.
- [ ] **POL-01 / DEL-05.** Automatic rollback is limited to a previously
  authorized, fenced V4 software upgrade. Verify the backup and compatible
  predecessor before mutation. Preserve later facts, configuration, strategy
  code, permissions, revoked identities and independent stops. Test interrupted
  writes, failed migration, failed health checks and reboot. Never transfer
  ownership, reauthorize credentials, flatten, clear stops or resume trading
  automatically. On uncertain recovery stay fenced and alert a human.
- [ ] **Exit.** Restore an encrypted off-host backup on a clean machine.
  Demonstrate backup RPO ≤5 minutes and verified RTO ≤30 minutes, plus zero
  missing or duplicate economic effects after replay. Require tested rollback
  to the prior compatible version and an independently verified application,
  strategy, account and configuration comparison. Keep all fallback assets.

##### A6 — Rehearse exclusive transfer and decide

Independent cutover lead and risk owner · TR-05 · G-CUTOVER

- [ ] **GAP-06 · ambiguous execution at handoff.** Within each isolated
  CO1.3 rehearsal, forward and reverse, simulate a lost acknowledgement
  and a late partial fill crossing the credential fence, separately and
  together. Replay the delayed event twice and restart the fenced worker.
  Record owner and credential epochs, client and venue order IDs, event
  IDs, receipt times, original, filled and remaining quantities, position
  side, balance, fees, protection and journal watermark at each boundary.
  Require independent venue and ledger tie-out. Recognize each canonical
  economic root exactly once with all its balanced postings atomic under §7.
  Keep attribution-only fills distinct from economic roots. Require zero
  overlapping authority, zero old-owner writes after fencing,
  zero duplicate orders and continuous protection of the remaining exposure.
  Block resubmission of uncertain orders and new exposure while unresolved.
  Preserve authorized protective actions under §§8–9. Demonstrate a controlled
  hold and escalation if the event cannot be matched. Both signed results
  must enter the external transfer index before G-CUTOVER. A3 unit or
  component results alone cannot satisfy this rehearsal.

- [ ] **R1 / R12 · CO1.2–3.** Verify the C stable receipt and CO1.2 shadow
  comparison against the frozen V3 fallback and stable V4 digest before
  rehearsing. Record separate forward and fallback results with independent
  signatures, credential and restart fencing times, final old-owner write,
  first successor write and continuous protection. Require zero overlapping
  authority, no unexplained financial delta and a separate transfer index.
  A software rollback can never reassign exchange ownership.
- [ ] Verify the stable package receipt from milestone C and all preceding
  evidence on one compatible release and approved fleet. Confirm actual V3 identity, current credentials by reference, shadow
  parity, monitoring window, alarm thresholds, incident contacts, reversal
  owner and separately signed approval record for the rehearsal.
- [ ] Inventory balances, side-specific positions, orders, leaves, protective
  coverage, inflight commands, leases, offsets, account bindings and stop
  epochs. Freeze new entries and independent restart sources. Prove old
  credential and process fencing before binding the successor in attestation
  mode. Test a stale former owner, delayed events and reboot in both directions.
- [ ] Abort on stale or missing proof, ownership ambiguity, protection loss,
  unresolved execution, duplicate effects or unexplained balances. Preserve
  evidence and approved protective management. Fence V4 before any separately
  authorized fallback. Reconcile every later fact before considering resume.
- [ ] **Exit.** Require zero overlapping write permissions, zero old-owner
  writes, no protection gap and exactly one accountable owner after each
  transfer. Record independent sign-off on both rehearsals in
  a separately signed cutover index bound to the stable manifest digest.
  Never modify immutable artifacts to add cutover evidence. A pass only
  permits a request for separate live CO1.4 authorization. Retain V3 until
  observation sign-off and separate retirement approval.

#### PF10 — immutable deployment graph, install/upgrade and operational tooling

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF10.1` — `INF-01`, `REL-01`, `GIT-01`, `SEC-01`, FND-001/003/004/012/017/020; `V4-2C.1–.3`; **approved; in progress (offline verification subset implemented-verified at `5fbf2676bd1a5fbcbbbc256d1e78a28bb91b70c1`, §§20.24–26; §§20.28.2–3 corrections implemented-verified at `fb69b45050355c7bef725c22f63c812e35abff33`; review and CI evidence implemented-verified at `4b1bd46e37309cbcd49cae9a1203121a02fd4f91`; §§20.83, 20.83.1, 20.89, 20.95, 20.109 and 20.110–110.2 synthetic manifest correction implemented-verified at `8a6e654b73cc964a188c5e2e923440a2eed3a7f2`; §20.118 manager projection layout implemented-verified at `28c1e1181a7385687feae593e755c3346a20b792`)** | Build one signed manifest and digest-only `deploy/v4/compose.release.yml`; the `G-CORE` artifact packages the generic platform runner, synthetic fixture, completed NUI and every platform/SDK/service artifact—never an implicit production-strategy port. After G-CORE, freeze qualified strategy artifacts in the non-production fleet RC at G-STRATEGY. CO1.1 approves scope after SC1.5 without changing RC bytes. No `build`, mutable tag, source bind mount, compiler, Docker socket or undeclared service; correct networks/contexts and include SBOM/attestation. | `PF0.2`, `PF1`, stable `PF2`–`PF9.1` interfaces; governance prerequisites. Components: CI/release/GHCR/Compose. Critical supply-chain/deployment risk. | Manifest negative fixtures; full image matrix; same RC bytes promoted; resolved topology/service/health/storage inventory; exact source/schema/config/image binding. `VC-PF10`. | Failed candidate stays immutable prerelease; issue new RC. Prior signed compatible manifest remains available; never retag/replace. |
| `V4-PF10.2` — `INF-01`, `REL-01`, `DB-01`, `REC-01`, FND-019/024; `V4-2C.4/.5`, `7.1`; **approved; in progress (offline verification subset implemented-verified at `c5b2a53219ca10ea20f02ed7e8857ffab5f332b2`, §§20.27–28.1; synthetic transport implemented-verified at `2bdc39b23ea9eafcd0a8d55c0060cde639121255`; §§20.86–86.1, 20.93–93.3, 20.102–102.1, 20.107–107.1 and 20.111–111.1 synthetic comparison implemented-verified at `357d479c4583c753b51c0510fb416a76b104fc72`; §§20.115–115.1 offline platform metadata implemented-verified at `34db058323bdc7b88bd45b66000c6d7e992efbc6`)** | Replace V3 install/start/stop/upgrade/restore paths with source-free signature-verifying install, quiesce, backup, upgrade, shutdown, compatible rollback and restore wrappers; strategies install disabled. | `PF10.1`, `PF1.1`, `PF6.4`. Components: installer/host/DB/backup. Critical data/provenance risk. | Clean supported host; wrong trust/hash/arch/disk/config fails before mutation; all writers/consumers checked; receipts; reboot/upgrade/rollback/restore drill; no secrets in files/logs. `VC-PF10`. | Switch only to prior signed schema-compatible release; preserve config/state/logs/backups and post-change facts; remain stopped if compatibility fails. |
| `V4-PF10.3` — `INF-01`, `OBS-01`, `DATA-01`, FND-020; `V4-7.1`; **approved; in progress (offline synthetic monitoring implemented-verified at `a946814cbf0500b8e9450d4c3b61f35ca8368f86`, §§20.29–20.29.3; §§20.92, 20.98, 20.108–108.1 and 20.112 synthetic monitoring correction implemented-verified at `d84b75430c705d7f20f96ee07266e6e51e8a27a9`; §§20.117–117.1 responder and probe role comparison implemented-verified at `cedcaa1124a2e2950da55c25de29bff69c8a69e7`; §§20.120–120.1 role-owned readiness listener implemented-verified at `5498e2e92c03ef6040dade8a4a9bd2bd7426ceb8`)** | Bind complete service health/readiness/trading-readiness, logs, backup age, disk/storage, rate budgets and alert delivery to the exact release topology; updater/relay/proxy/provider/self are not omitted. | `PF7.3`, `PF10.1/.2`. Components: Compose/monitor/alerts/storage. High hidden-failure risk. | Clean-host failure injection, restart policy, dependency interruption, disk/rate/backup alerts, delivery/ack/escalation and no unsafe auto-remediation. `VC-PF10`. | Disable auto-remediation; keep monitoring/alerts; revert only to prior signed topology. |

#### PF11 — isolated core-platform end-to-end qualification

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-PF11.1` — all platform requirements; `V4-3/4/6/7.1`; **approved; in progress (offline synthetic native harness implemented-verified at `73e3b40e8f428352b76ffbeb580239fb491f2849`; synthetic Spot account correction implemented-verified at `ccd7af55e25a3e03338e0fa0901ca6bb6c4d24cd`; synthetic minute actor comparison implemented-verified offline at `cbb4f8c9c55e0074a05fad1cea1495454493b194`; clean-host qualification proposed/unapproved)** | Qualify the exact immutable platform with the platform-owned synthetic strategy on a clean isolated host: data→native signal/order→risk→fills/position/protection→financial journal/PnL→reconciliation/recovery→API/CLI/NUI→backup/restore/alerts. No individual production strategy is required for this gate. | All `PF0`–`PF10`; current production attestation is not required for isolated core proof but is required before rehearsal. Components: whole platform. Critical false-completion risk. | Full adversarial matrix, performance/rate/freshness/RPO/RTO targets, source-free install/upgrade/rollback, browser screenshots and financial tie-out pass on one exact manifest/SHA. `VC-PF11`. | Dispose only the labelled isolated environment; preserve evidence and failed RC; no production/exchange rollback. |

#### SC1 — later strategy compatibility and migration

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-SC1.0` — `DATA-01`, `STR-01`, `OBS-01`; M2B Task 13; **deferred and not authorized** | Execute the approved-source P1Y external qualification defined by `docs/superpowers/plans/2026-12-06-v4-m2b1-trusted-source-completion-and-github-sync-amendment.md` using `scripts/v4-m2b-p1y-qualification.py` and the external-qualification contract. The optional six-month pilot is storage/operations evidence only and cannot substitute for P1Y without a separately approved policy amendment. | `PF0.3`; separate network/acquisition authority and disk gate. Components: public data/catalog/storage/qualification evidence. High provenance/completeness risk. | Task 13 complete source receipts, checksums, coverage/gap/finality evidence, independent review and exact-SHA CI satisfy the amendment’s `external_qualification_complete`; no credentials/exchange account/orders. `VC-SC1.0`. | Retain immutable receipts/data; delete only task-owned incomplete downloads after exact inventory approval; a failed qualification remains failed. |
| `V4-SC1.1` — `STR-01/02`, `DATA-01`; `V4-2B`, `5.1/.2`; **deferred/proposed** | Turn S11 offline validation evidence into a generic compatibility matrix/harness; bind exact executable/config/dependencies, distinguish simulation from live-node parity, and qualify S11’s exact Spot/NETTING runtime path rather than treating offline simulation as compatibility. | `G-CORE`. Components: strategy repo/fixture harness/S11 runtime adapter. High behavior-regression risk. | S11 plus the harness prove golden signal/sizing/quantization/risk/exit/protection/lifecycle/recovery/accounting and native LiveNode integration with credential-free isolated fixtures. `VC-SC`. | Revert harness/adapters; S11 stays on V3. |
| `V4-SC1.2` — `STR-01/02`, FND-005/006; `V4-5.1/.2`; **deferred/proposed** | Port S3/S4/S5/S6/S8 and the approved S1 V1C sequentially, one task/branch/account at a time, without strategy-specific optimization; S11 must already have passed `SC1.1`. | `SC1.1`; one explicit approval per port. Components: individual strategy/config/deployment. Critical trading-behavior risk. | Each exact strategy/version/config passes parity, lifecycle, data, risk, accounting, recovery and ownership gates. Full-fleet completion remains false until all approved fleet members, including S11, pass. `VC-SC`. | Roll back only that strategy revision; it remains on V3, fail-closed and never shares authority. |
| `V4-SC1.3` — `STR-01`, `DATA-01`, `EXCH-01`; `V4-5.3/.4`; **deferred/proposed** | Validate the generic `PF8.1` path derived from `ntv3/strategy/{new,deploy,validate}.py` and the accepted V4 onboarding manifest against representative real Spot/Futures strategy manifests; extend it only for proven real-strategy gaps. Add another exchange only with a new approved requirement and native capability matrix. | `PF8.1`, at least one qualified Spot and Futures strategy. Components: manifests/catalog/config/adapters. | Exact real-strategy declarations pass without one-off bypasses; an extra venue additionally requires its own simulation and separately authorized paper qualification. `VC-SC`. | Remove only the unactivated extension/binding; retain the generic platform onboarding path and evidence. |
| `V4-SC1.4` — `RUST-01`; section 13; **conditional, not scheduled** | Profile only after correctness and realistic load evidence; compare Python/native alternatives, FFI lifecycle and differential correctness before any Rust proposal. | Measured bottleneck after `G-CORE`. Components: only proven hot path. | Approved benchmark/correctness proposal demonstrates material benefit and bounded maintenance cost. | No change by default; revert conditional module while retaining Python path. |
| `V4-SC1.5` — `EXCH-01`, `STR-01`, `SEC-01`, `OBS-01`; `V4-7.1`; **proposed; requires separate non-production authorization** | Qualify the exact approved release-fleet RC on Binance Demo/Paper accounts only, after credential/account/network authority is separately granted. Exercise native Spot and USDT-M adapters, exchange filters/rate limits, lifecycle, recovery, accounting and alerts; no production credential or live-money authority. | `G-CORE`, `G-EXTERNAL`, `G-STRATEGY`, exact RC and explicit demo/paper approval. Components: non-production credentials/accounts/exchange/network/monitoring. Critical venue-semantics and credential-handling risk. | Signed run receipt binds account mode, RC, strategy/configs and time window; order/position/protection/reconcile/accounting/rate-limit/restart evidence passes with zero production access. Simulation/fixtures cannot substitute. `VC-SC-PAPER`. | Revoke task credentials, disable the RC and reconcile/preserve demo evidence; never promote credentials or infer live readiness. |

#### CO1 — release-fleet qualification and V3-to-V4 cutover

| Task / trace / status | Verified locations and intended minimal change | Dependencies; risk and affected components | Acceptance and verification | Rollback |
|---|---|---|---|---|
| `V4-CO1.1` — all requirements; `V4-7.1`; **proposed/unapproved** | Approve the unchanged qualified RC and record its release fleet, strategy hashes/configs/accounts, core manifest, schema and qualification receipts after the non-production candidate fleet RC has passed demo/paper. The original approved full fleet is the default; a reduced-fleet release is a separate scope amendment. | `G-CORE`, `G-EXTERNAL`, `G-STRATEGY`, `SC1.5`, governance/release trust. Components: release manifest/fleet. Critical scope/provenance risk. | Every strategy in the approved release fleet and the exact RC demo/paper run pass; no “all prior” prerequisite silently waived; fleet-specific load, rate, headroom, latency, freshness, RPO/RTO and alert tests rerun rather than inherited from the synthetic core. `VC-CO`. | Reject RC and issue a new one; no asset replacement. |
| `V4-CO1.2` — `REC-01`, `REL-01`, `DOC-01`; `V4-7.2`; **proposed/unapproved** | Isolated migration/shadow comparison plus a frozen V3 fallback manifest and replay/tie-out adapter for all post-cutover commands/orders/fills/fees/funding/cashflows/config revisions. | `CO1.1`, current `V4-0.4` runtime attestation. Components: V3/V4/schema/history/runbooks. **Mandatory entry gate before shadow:** G-RELEASE, explicit promotion approval and milestone C stable receipt for the identical approved digest. Critical fallback-loss risk. | Reject missing, stale or mismatched C evidence before shadow. Earlier isolated preparation cannot count as CO1.2. Read-only comparisons tie behavior/accounting; V3 starts fail-closed and cannot share authority; failed fallback qualification means controlled hold. `VC-CO`. | Discard isolated rehearsal; preserve V3 operational fallback unchanged. |
| `V4-CO1.3` — `EXEC-01`, `REC-01`, `SEC-01`; `V4-7.3`; **proposed/unapproved** | At A6, require the stable milestone C receipt before rehearsal. Rehearse exclusive authority transfer and delta-preserving rollback with open orders/positions/protection/inflight events, credential rotation/revocation and restart-policy fencing. | `CO1.2`, backup/restore/financial tie-out. Components: account credentials/processes/schema/recovery. Critical duplicate-trading risk. | Exactly one owner throughout; V4 authority revoked first on rollback; fresh venue evidence and post-cutover delta reconciled before conditional V3 authorization. `VC-CO`. | Remain stopped/REDUCING if any proof fails; never restore old DB or auto-restart V3 as rollback. |
| `V4-CO1.4` — all requirements; `V4-7.4`; **not authorized** | Execute the versioned operator checklist in `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` against the exact signed fleet manifest, sequentially, only after a separate production authorization. | `G-CUTOVER` plus explicit live approval. Components: production/accounts/exchange. Maximum risk. | All gates current at action time; per-account activation/observation; financial/authority checks after each step. `VC-CO`. | Execute the rehearsed delta-preserving authority rollback; preserve V3 as operational fallback. |

#### Final milestone — one protected platform branch and one installation package

**Planned, unchecked.** The release owner collects package evidence during PF10,
PF11 and CO1, before cutover. The repository owner closes this milestone only
after separately authorized CO1.4, acceptance of the observation window and
formal V3 retirement. All §20.4 gates remain mandatory. This checklist grants
no authority to publish, deploy, enable trading, change protections or delete
branches. Keep every branch intact pending separate cleanup approval.

##### A. Account for every branch before freezing the candidate

- [ ] Refresh the GitHub inventory and record the timestamp, repository, default
  branch, full tip SHAs, protections, upstreams, open PR heads and bases,
  deployment references and local worktrees. Compare with the 2026-12-30
  snapshot of 88 branches (55 in main without open PR dependencies, 23 for
  review, six PR dependencies, three protected and one in V3 maintenance).
  Treat these counts as history. Include new and moved refs in the review.
  **Inventory A hold · 2027-01-01.** The storage profile still needs
  `docs/QUICKSTART.md` at `ab257673ce8a1e9d59b5617430ba4cd96fd82145`.
  Only `revert-150-codex/subaccount-baseline-v2` contained it among
  locally known origin branches. A full-depth single-branch clone of
  the candidate failed the storage check. Preserve that history and
  the distinct local tip. Before D, require reviewed, recoverable
  provenance and a fresh-clone pass independent of any retired ref.
- [ ] Assign an owner and disposition to each tip. Verify ancestry against the
  candidate, compare squash/rebase patches and inspect final file differences
  for reverts or missing behavior. Record the accepting commit, tests or
  documented reason for archiving each unique change. Hold unresolved tips.
- [ ] Resolve PRs #116, #142, #147, #148 and #156 and any successors. Check
  both sides of #148 before retiring its base. Compare both December 24 V4
  checkpoints with the accepted V4 tree. Preserve the immutable recovery
  checkpoint and review governance changes on `maintenance/v3` for V4.
- [ ] Inspect dirty, detached and local-only work, especially both Binance
  accounting worktrees. Preserve uncommitted files separately in restricted
  storage and verify restoration. A Git bundle excludes uncommitted work.
- [ ] Archive all branch tips and tags in a checksummed Git bundle. Retain
  release assets and any external objects separately. Restore into an empty
  repository and compare every ref and object ID. Preserve the exact
  `release/v3.1.16` tip, 16 commits beyond the matching tag at audit time.
- [ ] Merge required changes through reviewed PRs to protected `main`. Require
  passing checks on the exact commit. Verify repository visibility and rights
  to distribute the locked strategy payload before packaging.

##### B. Build one versioned installer for the approved fleet

- [ ] Implement a dedicated V4 release workflow isolated from V3. Follow the
  [operations guide, §13](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md) for signed
  tags, candidate qualification and immutable promotion. Replace synthetic-only
  deployment definitions with qualified production services for this release.
- [ ] Produce one operator download, `NT-V4-<version>.tar.gz`, with a documented
  installer entry point. Detect Ubuntu 24.04 AMD64 or ARM64 and fetch only
  the matching pinned payload. For disconnected servers, support preloading
  the same verified payload with the same installer before final rehearsal.
- [ ] Maintain the [source directory guide and package layout](../README.md#start-here-for-nt-v4)
  in the root README. Keep source, configuration, deployment templates, tests
  and documentation in their named directories. Publish compiled artifacts
  through Releases and the image registry. Keep generated files out of Git.
  Use standard wheel filenames with Python, ABI and platform tags.
- [ ] Version the production archive layout and update the assembler, manifest,
  verifier and installer together. Use one versioned extraction directory,
  root quick start, license and integrity files, and one `payload/installer`
  entry point. Bind every payload and document to verified release evidence.
  Keep the synthetic trial's fixed inventory unchanged until separately
  qualified. Follow the host directory boundaries in the operations guide.
- [ ] Include the tested host dependency list in the source README, packaged
  quick start and operations guide. Record qualified Docker Engine, CLI,
  containerd, Compose and verification utility versions per target. Test
  online installation and offline provisioning from a clean OS. Check missing
  and incompatible tools before installation and show exact remediation.
- [ ] Deliver one trusted bootstrap command for a fresh supported Ubuntu host
  with administrator access and working APT. In the same run, detect the OS,
  CPU, free space and installed versions. Using independently trusted
  bootstrap verification available on the base host, validate the signed
  release, target, complete payload and prerequisite sources in unprivileged
  staging before any privileged change. If verification is unavailable,
  stop without mutation. Then install missing prerequisites, verify installed
  versions, install NT V4 and report non-trading service health.
  Require no separate package commands, manual unpacking or second invocation.
  The bootstrap must work before curl, jq, Docker or Python is installed.
- [ ] Check every host dependency listed in the [host setup guide](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md#v4-host-setup).
  Automatically install missing Docker Engine, CLI, containerd, Compose plugin
  and required utilities from authenticated, approved package sources. Verify
  the new daemon and Compose. Reuse compatible installations. Stop with a
  precise remedy before replacing conflicting packages or disrupting existing
  workloads. Log changes and make reruns safe after interruption.
- [ ] Prebuild the patched Nautilus Core wheel and supply pinned wheels for
  every Python runtime dependency for each supported OS, CPU and Python ABI.
  Record filenames, compatibility tags and SHA-256 hashes in the signed
  manifest. Use these exact wheels in the runtime images and offline payload.
  Complete compilation and validate the full runtime wheel set on build
  hosts before uploading any release assets to GitHub. Block upload for any
  missing, incompatible or unverified wheel. Publish the tested bytes without
  rebuilding. Never compile, build images or fall back to source distributions
  on the target machine, including during upgrades and offline installation.
- [ ] Make first installation on any supported new server, desktop or laptop
  a single documented command that downloads and verifies compatible assets
  automatically. Guide the user through local settings. Require no Git checkout, host
  Python setup, manual wheel selection or development tools. End with a
  readiness report and the next step. Publish supported environments and
  actionable instructions for unsupported hosts. Keep the native Windows
  wheel for compatibility testing only pending separate qualification.
- [ ] Bind platform and strategy revisions, fleet lock, compiled core wheels,
  image digests, Compose files, migrations, defaults, installer, SBOMs, build
  evidence and rollback predecessor in a signed manifest. Verify the archive
  against an independently provisioned trust root before running its code.
  Reject tampering, missing assets and unsupported platforms before mutation.
- [ ] Check disk, memory, ports, runtime versions and permissions. Configure
  storage, database, migrations, application services, monitoring and health
  checks. Keep credentials, account bindings, logs and mutable data outside
  the archive. Default to trading disabled, including after restart.
- [ ] Deliver a [single-command upgrade](NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md#planned-single-command-upgrade)
  for existing V4 servers. Proposed command `sudo ntctl upgrade` selects an
  approved compatible release, verifies signed prebuilt assets and checks
  free space, migration compatibility and rollback availability. Lock out
  concurrent upgrades. Repeating a completed upgrade must be a safe no-op.
- [ ] Before changing the installation, enforce §13.5 of the operations guide,
  then automatically create and verify a consistent encrypted backup outside
  the release directory. Include all persistent data, journals, custom strategy
  code and state, parameters, account bindings, configuration, protected
  secrets and permissions. Retain the previous release and schema. Abort
  before migration if backup integrity or recoverability cannot be proven.
- [ ] Stage changes separately. Require zero lost or duplicated records and
  preserve user settings and strategy versions unless explicitly approved.
  Automatically roll back on migration, startup, timeout, health or integrity
  failure. Recover interrupted attempts after reboot. Restore the prior
  compatible application and state, replay later events exactly once and
  reconcile before declaring recovery. If unsafe, stay stopped and alert
  the operator. Never resume trading automatically.
- [ ] Document install, status, diagnostics, safe stop/start, backup, restore,
  upgrade and rollback with expected results and failure recovery. Require
  separate operator authorization for trading and exclusive execution.

##### C. Prove the package works before cutover

Run the candidate checks below before G-RELEASE. After approval repeat
package qualification against the stable download on both targets. C ends
with a verified stable receipt. Authority rehearsals and their signatures
belong exclusively to A6 after C.

- [ ] Start with Docker, Compose and optional utilities absent. Run exactly
  the published command. Capture package changes, daemon and Compose checks,
  and application health. Repeat on a host with compatible Docker and confirm
  no replacement or restart of existing workloads. Test package conflicts,
  insufficient privileges and interrupted installation.
- [ ] Remove one required wheel in a release test and prove GitHub upload is
  blocked. For a complete release compare installed image digests and wheel
  records with the pre-upload inventory. Inspect install logs for zero source
  builds and repeat with public package indexes for Python blocked.
- [ ] Have a first-time user follow only the published quick start on a
  fresh server and a fresh personal computer for each supported environment.
  Start with empty caches and no compiler or build tools. Verify the single
  command selects the correct prebuilt wheels or images containing them,
  reaches non-trading readiness without manual dependency fixes and reports
  how to open the application. Record host details, steps and wheel hashes.
- [ ] Repeat with the offline payload and no network. Test missing, corrupted
  and incompatible wheels and unsupported machines. Require a clear remedy
  before any system changes, with no source build or unverified download.
- [ ] Download the tagged source ZIP and signed installer independently.
  Extract each into an empty directory. Check README links and source paths,
  compare the installer tree with the approved file list, and reject missing,
  duplicate, unexpected or unsafe paths. Verify that no private configuration,
  development caches or runtime state shipped. Test from outside the source
  checkout and retain the archive listings and verification results.
- [ ] On clean hosts of both architectures, install the same candidate without
  a checkout or compiler. Repeat installation, interrupt and resume it, reboot
  and verify readiness, persistence, alert delivery and absence of trading.
  Repeat offline with network access disabled and staged assets.
- [ ] Test the single command on every supported upgrade path with populated
  databases, custom strategies, non-default settings and pending orders.
  Compare record identities, financial totals, strategy hashes, checkpoints,
  effective settings and permissions before and after success and rollback.
  Prove zero data loss, including fills and fees arriving during maintenance.
- [ ] Inject low disk space, corrupt backups, failed migrations, failed health
  checks and power loss during activation. Verify safe abort before mutation
  or automatic recovery to the previous version without a second command.
  Test an unrecoverable restore separately and confirm trading remains blocked,
  backups remain intact and the operator receives actionable diagnostics.
  Retain redacted logs, backup IDs, version digests and reconciliation results.
- [ ] Exercise supported upgrade and failed migration paths. Restore a backup
  on a fresh host, replay post-backup events, reconcile balances, positions,
  orders and protection, then prove compatible rollback and measured RPO/RTO.
  Retain the qualified V3 fallback through the observation window.
- [ ] Before G-RELEASE, bind CI, strategy parity, authorized demo/paper,
  load, recovery and package qualification receipts to the RC digest.
- [ ] After G-RELEASE and explicit release approval, promote the tested
  payload without rebuilding. Verify stable download,
  signatures and installation on both architectures. Record version, hashes,
  test logs, approvers and the release URL. Stop on any unexplained difference.
  Require this stable verification before A6. Record authority-transfer
  receipts only at A6, before requesting live authorization.

##### D. Retire branches only after V3 retirement and explicit approval

- [ ] Record CO1.4 and observation acceptance, V3 retirement approval and
  continued access to rollback assets. Confirm no automation or deployment
  depends on a retiring branch. Refresh and restore-test the final archive.
- [ ] Submit the exact branch names and expected SHAs for separate deletion
  approval. Recheck each tip, PR dependency and worktree immediately before
  action. Stop on drift. Process reviewed batches, retaining `main` protection
  throughout. Handle protected V3 refs last under approved governance changes.
- [ ] Verify GitHub lists only protected `main` at closeout. Confirm release
  tags and assets still resolve, every retired tip is recoverable and a clean
  server can install from the published package independently of task branches.
  Keep future PR branches temporary and check automatic cleanup after merge.
- [ ] Attach the before/after inventory, disposition ledger, restore report,
  stable package qualification matrix and owner sign-offs to the release
  record. Leave the milestone open while any item lacks evidence.

### 20.4 Completion gates

The gates are conjunctive. A later gate cannot waive an earlier one.
Require the [A0–A6 checklist](#audit-remediation-and-cutover-acceptance)
at the scopes specified above. Missing, expired, inconsistent or unchecked
mandatory evidence blocks G-CUTOVER. Post-cutover branch retirement remains
a later, separately approved milestone.
The [mandatory security phases](#mandatory-security-phases-before-deployment) apply to G-CORE, G-RELEASE and G-CUTOVER at their respective scopes.

| Gate | Completion criteria | Explicit non-claim |
|---|---|---|
| `G-SOURCE` | `PF0` accepted on one exact SHA: current source/governance integrated, locks/patch register/README/memory consistent, exact-SHA CI green, platform-only fixture real but clearly offline. | Does not prove a V4 runtime, external data qualification or release. |
| `G-CONTRACT` | `PF1.1`, `PF1.2`, `PF1.3` and accepted PF3.2/PF3.3/PF4.1/PF4.2/PF5.1/PF5.2/PF5.3/PF6.1/PF7.1/PF7.2/PF7.3/PF8.1 static evidence are exact static/design contracts: schema/adoption/rollback, execution ownership, lifecycle/remove, restore, RBAC/actuator, monitoring, pure command semantics, native restart evidence, account-bound admission/protection evidence, exact financial-root/journal identity, versioned PnL/report/export semantics, financial admission and reconciliation completeness, supervisor/onboarding/CLI evidence are defined and exact-head CI-green before writers/effects. PF3.2/PF3.3/PF4.1/PF4.2/PF5.1/PF5.2 are accepted at `29c99d1d9ac859836c972ff9c5363fb0e1634f1d`/`d5714031d3fca85c7ba75f09aaccb18e852f264b`/`2a5ac6c38ac979b8acda189d7cb07c0ae0b6db45`/`9f77c02f5992fab99be78b34261daf6edae8bc20`/`ef3726c06398b259a9b9d16fac99d39e48c2a8ac`/`1521851c398bd886f03dd32e96db57c1ccfd32e5`/`9155139339cac0bf4a5ba1bf6c5173b52638fa7e`/`2eec43f6ff12648f02e017cc38bffa0bbc572bfc`; PF6.1 exact-head push/PR runs are `50659100213`/`50659104120`; PF8.1 receipt `79ea79574fc91b56ecd0c6edf06831b67ab60e9a` is accepted by exact-head push run `51213123926`. | Does not apply DDL, create leases, touch settings, restore data or enable controls. |
| `G-CORE` — core-platform completion | `PF0`–`PF11` pass on one signed immutable manifest and clean isolated host. The synthetic strategy proves native execution/adapters, data readiness, orders/positions/protection, risk/admission, exact journal/PnL, reconciliation/recovery/restore, DB/API/CLI/NUI, RBAC, monitoring/alerts, install/upgrade/rollback and adversarial/load/RPO/RTO/freshness criteria end to end. | No individual production strategy, production account, live release or cutover is thereby qualified. |
| `G-EXTERNAL` | Separately authorized `SC1.0` Task 13 P1Y approved-source evidence satisfies the Dec-6 amendment’s external-qualification contract. The optional six-month pilot is non-substituting unless policy is explicitly amended. | Local fixtures, remote CI and a shorter pilot do not establish external qualification. |
| `G-STRATEGY` — later compatibility/migration | For each exact strategy/version/config/account binding, `SC1.1/.2` prove behavioral parity, dependencies/data, lifecycle, risk, accounting, recovery, ownership and non-live integration against the accepted core; required external data evidence is complete. Require SC1.3 onboarding evidence for the selected fleet. SC1.4 is conditional on a measured bottleneck, §13 evidence and approval. Record the reviewed reason when inapplicable and allow qualification without new Rust. If selected, require differential and benchmark proof before freeze. The candidate fleet manifest lists only strategies that passed and yields the immutable non-production RC used by `SC1.5`. | Qualification never transfers to another strategy/config. The original approved full fleet remains the default production release scope unless a reduced scope is explicitly approved. |
| `G-RELEASE` | Require CO1.1 scope approval, A5 and C candidate evidence. Exact approved fleet and core RC pass `G-EXTERNAL`, `G-STRATEGY` and separately authorized `SC1.5` demo/paper qualification, plus immutable provenance, security, clean-host install/upgrade/rollback, backup/restore/post-backup tie-out, fleet-specific load/rate/latency/freshness/RPO/RTO, alert delivery and signed review. | A Release asset, local fixture or passing simulation alone is not deployment/cutover authority. |
| `G-CUTOVER` — final V3→V4 readiness | C stable receipt and A6 signed transfer index required. Current runtime attestation; `CO1.2/.3` shadow/rehearsal; complete financial reconciliation; one execution owner; open-order/position/protection/inflight plan; credential/restart fencing; qualified V3 fallback; tested delta-preserving rollback; signed operator checklist. | Live `CO1.4` still requires separate, explicit production authorization. |

V3 remains the operational fallback until `CO1.4` is completed and the post-cutover observation window is accepted. “Fallback” means a frozen, qualified release plus a replay/tie-out procedure; it never means concurrent credentials, automatic restart or restoring an old database while discarding venue facts.

### 20.5 Verification command registry

Commands marked **proposed** name the exact intended interface and test path; they do not exist or become authorized merely by appearing here. All Python test runs set `PYTHONDONTWRITEBYTECODE=1`, disable third-party plugin autoload and disable the pytest cache provider so verification itself does not create candidate dirt.

`VC-BASE` — run before/after every task:

```bash
git status --short --branch --untracked-files=all
git rev-parse HEAD
git rev-parse --abbrev-ref HEAD
if git rev-parse --verify '@{upstream}' >/dev/null 2>&1; then
  git rev-list --left-right --count '@{upstream}...HEAD'
else
  echo NO_UPSTREAM
fi
git worktree list --porcelain
git status --short --ignored --untracked-files=all | LC_ALL=C sort
git ls-files --others --ignored --exclude-standard -z | sha256sum
git diff --check
```

`VC-DOC` / `VC-PLAN` — current document and traceability gates:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/test_i_installer_and_docs.py::test_every_committed_doc_referenced_in_readme
# VC-PLAN-NOW: executable before the proposed traceability test exists.
plan_path=docs/NT_V4_V3_MODERNISATION_PLAN.md
expected_req="$(printf '%s\n' ENG-01 STR-01 STR-02 DATA-01 EXCH-01 EXEC-01 \
  POS-01 RISK-01 ACCT-01 ACCT-02 ATTR-01 RECON-01 REC-01 DB-01 API-01 \
  UI-01 INF-01 REL-01 GIT-01 OBS-01 SEC-01 DOC-01 RUST-01 | LC_ALL=C sort)"
actual_req="$(awk -F'|' '
  /^\| Requirement ID \|/ { active=1; next }
  active && /^\|---/ { next }
  active && !/^\|/ { exit }
  active { gsub(/^ +| +$/, "", $2); print $2 }
' "$plan_path" | LC_ALL=C sort)"
test "$actual_req" = "$expected_req"

expected_fnd="$(for number in $(seq 1 24); do printf 'FND-%03d\n' "$number"; done)"
register_fnd="$(rg -o '^\| FND-[0-9]{3} / P[0-9]' "$plan_path" \
  | sed -E 's/^\| (FND-[0-9]{3}).*/\1/' | LC_ALL=C sort)"
owner_fnd="$(sed -n '/^| Finding IDs |/,/^$/p' "$plan_path" \
  | rg -o 'FND-[0-9]{3}' | LC_ALL=C sort)"
test "$register_fnd" = "$expected_fnd"
test "$owner_fnd" = "$expected_fnd"

expected_legacy="$(
  for n in $(seq 1 4); do echo "V4-0.$n"; done
  for n in $(seq 1 3); do echo "V4-1.$n"; done
  for n in $(seq 1 7); do echo "V4-2A.$n"; done
  for n in $(seq 1 2); do echo "V4-2B.$n"; done
  for n in $(seq 1 5); do echo "V4-2C.$n"; done
  for phase in 3 4 5 6 7; do
    for n in $(seq 1 4); do echo "V4-$phase.$n"; done
  done
  )"
legacy_section="$(sed -n '/^## 15\./,/^## 16\./p' "$plan_path")"
actual_legacy="$(printf '%s\n' "$legacy_section" | awk -F'|' '/^\| V4-/ {
  value=$2; gsub(/^ +| +$/, "", value); print value
}')"
test "$actual_legacy" = "$expected_legacy"
printf '%s\n' "$legacy_section" | awk '/^\| V4-/ {
  count=gsub(/\|/, "&"); if (count != 7) exit 1
}'

expected_exec="$(
  for n in $(seq 1 4); do echo "V4-PF0.$n"; done
  for n in $(seq 1 3); do echo "V4-PF1.$n"; done
  for n in $(seq 1 2); do echo "V4-PF2.$n"; done
  for n in $(seq 1 3); do echo "V4-PF3.$n"; done
  for n in $(seq 1 2); do echo "V4-PF4.$n"; done
  for n in $(seq 1 3); do echo "V4-PF5.$n"; done
  for n in $(seq 1 4); do echo "V4-PF6.$n"; done
  for n in $(seq 1 3); do echo "V4-PF7.$n"; done
  echo V4-PF8.1
  for n in $(seq 1 2); do echo "V4-PF9.$n"; done
  for n in $(seq 1 3); do echo "V4-PF10.$n"; done
  echo V4-PF11.1
  for n in $(seq 0 5); do echo "V4-SC1.$n"; done
  for n in $(seq 1 4); do echo "V4-CO1.$n"; done
  )"; expected_exec="$(printf '%s\n' "$expected_exec" | LC_ALL=C sort)"
exec_section="$(sed -n '/^### 20.3 /,/^### 20.4 /p' "$plan_path")"
defined_exec="$(printf '%s\n' "$exec_section" \
  | rg -o '^\| `V4-(PF[0-9]+\.[0-9]+|SC1\.[0-9]+|CO1\.[0-9]+)`' \
  | sed -E 's/^\| `([^`]+)`.*/\1/' | LC_ALL=C sort)"
referenced_exec="$(rg -o 'V4-(PF[0-9]+\.[0-9]+|SC1\.[0-9]+|CO1\.[0-9]+)' "$plan_path" \
  | LC_ALL=C sort -u)"
test "$defined_exec" = "$expected_exec"
test "$referenced_exec" = "$expected_exec"
printf '%s\n' "$exec_section" | awk '/^\| `V4-(PF|SC|CO)/ {
  count=gsub(/\|/, "&"); if (count != 6) exit 1
}'

expected_batch="$(printf '%s\n' V4-PF0.2 V4-PF0.3 V4-PF0.4 \
  V4-PF1.1 V4-PF1.2 V4-PF1.3)"
actual_batch="$(sed -n '/^### 20.6 /,/^The following table/p' "$plan_path" \
  | rg -o 'V4-PF[0-9]+\.[0-9]+' | LC_ALL=C sort -u)"
test "$actual_batch" = "$expected_batch"
expected_gates="$(printf '%s\n' G-SOURCE G-CONTRACT G-CORE G-EXTERNAL \
  G-STRATEGY G-RELEASE G-CUTOVER | LC_ALL=C sort)"
actual_gates="$(sed -n '/^### 20.4 /,/^### 20.5 /p' "$plan_path" \
  | rg -o 'G-(SOURCE|CONTRACT|CORE|EXTERNAL|STRATEGY|RELEASE|CUTOVER)' \
  | LC_ALL=C sort -u)"
test "$actual_gates" = "$expected_gates"
# Proposed durable replacement after V4-PF0.3:
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider tests/v4/test_plan_traceability.py
```

`VC-LOCK` / `VC-GOV`:

```bash
python3 scripts/verify-v4-source-lock.py --check
python3 scripts/audit-nautilus-patches.py --check
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/v4/test_source_lock.py tests/v4/test_nautilus_patch_audit.py \
  tests/v4/test_compose_safety.py tests/test_build_provenance.py \
  tests/test_l_release_pipeline.py
docker compose --project-name ntv4-m2a-validation \
  --env-file deploy/v4/env/validation.env \
  -f deploy/v4/compose.dev.yml --profile validation config --quiet
```

`VC-CI-RECEIPT` — after an authorized explicit push; local green tests never substitute for this receipt:

```bash
task_head="$(git rev-parse HEAD)"
task_run_id="$(gh run list --commit "$task_head" --workflow ci.yml --limit 1 \
  --json databaseId,headSha,status,conclusion \
  --jq 'map(select(.headSha == "'"$task_head"'"))[0].databaseId')"
gh run view "$task_run_id" --json headSha,status,conclusion,jobs,url
```

The recorded receipt must show `headSha == task_head`, terminal success and every named required job successful. An absent/null run ID, skipped required job or different SHA fails the gate.

`VC-M2B-CLOSE`:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/v4/m2b/test_storage_profile.py \
  tests/v4/m2b/test_deployed_delta_streaming.py \
  tests/v4/m2b/test_trace_streaming.py
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider tests/v4/m2b
python3 scripts/verify-v4-source-lock.py --check
```

`VC-PF0-FIXTURE` and `VC-SCHEMA-DESIGN` (**proposed**):

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/v4/platform/test_synthetic_native_execution.py
python3 -m ruff check --no-cache \
  tests/v4/platform/fixtures/__init__.py \
  tests/v4/platform/fixtures/synthetic_order_actor.py \
  tests/v4/platform/test_synthetic_native_execution.py
python3 -m ruff format --check \
  tests/v4/platform/fixtures/__init__.py \
  tests/v4/platform/fixtures/synthetic_order_actor.py \
  tests/v4/platform/test_synthetic_native_execution.py
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/test_schema_migrations_drift.py tests/test_sync_schema_migrations_stability.py \
  tests/test_h_schema_rollbacks.py tests/v4/test_schema_adoption_contract.py
```

`VC-CONTROL-DESIGN` (**proposed**, fixture/static tests only in the first batch):

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/v4/test_execution_authority.py tests/v4/test_lifecycle_contract.py \
  tests/v4/test_restore_reconciliation_contract.py tests/v4/test_rbac_contract.py \
  tests/v4/test_health_contract.py tests/v4/test_alert_contract.py
```

The post-implementation commands for `PF2`–`PF11` are exact proposed umbrella suites:

```bash
# VC-PF2
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/platform/test_native_host.py tests/v4/platform/test_data_readiness.py
# VC-PF3
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/platform/test_execution_journal.py tests/v4/platform/test_lifecycle_commands.py tests/v4/platform/test_restart_state.py
# VC-PF4
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/platform/test_execution_authority.py tests/v4/platform/test_risk_admission.py tests/v4/platform/test_terminal_protection.py
# VC-PF4.2
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_pf4_risk_stops.py
# VC-PF5 / VC-PF5-E2E
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/platform/test_financial_journal.py tests/v4/platform/test_accounting_projections.py tests/v4/platform/test_financial_e2e.py
# VC-PF6 / VC-PF6-RESTORE
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/platform/test_reconciliation.py tests/v4/platform/test_recovery.py tests/v4/platform/test_recovery_ambiguity.py tests/v4/platform/test_restore_reconciliation.py
# VC-PF7
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/platform/test_api_contract.py tests/v4/platform/test_rbac.py tests/v4/platform/test_recovery_actuator.py tests/v4/platform/test_health_and_alerts.py
# VC-PF8
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/platform/test_supervisor_lifecycle.py tests/v4/platform/test_cli_lifecycle.py tests/v4/platform/test_onboarding.py
# VC-PF9 (plus the required screenshot protocol against the isolated URL)
npm --prefix tests/ui ci
npx --prefix tests/ui playwright test --config tests/ui/playwright.config.js
# VC-PF10
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_release_manifest.py tests/v4/test_release_compose.py tests/v4/test_release_context.py tests/v4/test_installer.py tests/v4/test_upgrade_rollback.py tests/v4/test_release_monitoring.py
docker compose --env-file deploy/v4/env/release.env -f deploy/v4/compose.release.yml config --quiet
# VC-PF11
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/platform/test_core_platform_e2e.py tests/v4/platform/test_core_platform_adversarial.py
```

`VC-SC1.0` — Task 13 external qualification (**proposed; run only after separate download/execution approval and a recorded 25,000,000,000-byte post-run floor**):

```bash
df -B1 --output=avail .
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/v4/m2b/test_external_qualification_contract.py \
  tests/v4/m2b/test_disk_preflight.py tests/v4/m2b/test_cli.py
python3 scripts/v4-m2b-p1y-qualification.py run \
  --input "$TASK13_FROZEN_INPUT" \
  --output "$TASK13_EXTERNAL_ROOT/m2b-p1y-qualification.candidate.json"
python3 scripts/v4-m2b-p1y-qualification.py seal-reviewed \
  --candidate "$TASK13_EXTERNAL_ROOT/m2b-p1y-qualification.candidate.json" \
  --review "$TASK13_EXTERNAL_ROOT/m2b-p1y-qualification.review.json" \
  --output "$TASK13_EXTERNAL_ROOT/m2b-p1y-qualification.reviewed.json"
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/v4/m2b/test_external_qualification_contract.py \
  tests/v4/m2b/test_external_qualification_evidence.py
```

The explicit Task 13 approval must replace both `TASK13_*` variables with recorded absolute task-owned paths after preflight; no default or guessed path is permitted. Raw data/candidates/reviews/traces remain outside Git; only the approved small checked result, positive test, lock and ledgers may be committed.

`VC-SC-PAPER` — exact-fleet Binance Demo/Paper qualification (**proposed; forbidden until a separate approval names the non-production accounts, credential references, network, RC and evidence root**):

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/v4/strategy_compat/test_demo_paper_qualification.py
python3 scripts/v4/qualify-demo-paper.py preflight \
  --manifest "$PAPER_APPROVED_MANIFEST" --evidence-root "$PAPER_EVIDENCE_ROOT"
python3 scripts/v4/qualify-demo-paper.py run \
  --manifest "$PAPER_APPROVED_MANIFEST" --evidence-root "$PAPER_EVIDENCE_ROOT" \
  --mode demo --account-map "$PAPER_APPROVED_ACCOUNT_MAP"
python3 scripts/v4/qualify-demo-paper.py verify \
  --manifest "$PAPER_APPROVED_MANIFEST" --evidence-root "$PAPER_EVIDENCE_ROOT"
```

The later authorization must replace all `PAPER_*` variables with recorded task-owned absolute paths or exact signed-manifest identities. The command must fail before network or credential access if the RC, account mode, account map, evidence root or least-privilege credential references are absent/mismatched. It may never accept `live` mode.

`VC-SC` and `VC-CO` (**proposed**):

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider tests/migration tests/v4/strategy_compat
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/v4/cutover/test_shadow_compare.py tests/v4/cutover/test_v3_fallback.py \
  tests/v4/cutover/test_authority_transfer.py tests/v4/cutover/test_delta_rollback.py
```

### 20.6 First approval batch

The first batch is intentionally static/non-live and dependency ordered:

1. `V4-PF0.2` — reconcile M2A.7 governance source into the chosen current base and re-attest settings read-only;
2. `V4-PF0.3` — close the current M2B documentation/source-lock/test/CI evidence gaps without Task 13 or the pilot;
3. `V4-PF0.4` — add the platform-only synthetic native order fixture, independent of S11;
4. `V4-PF1.1` — implemented-verified static schema/object/adoption/rollback contract at `ea530bd3` / run `48422330849`, with no DDL or database contact;
5. `V4-PF1.2` — implemented-verified static execution-ownership/cutover/fallback contract at `1ad574244c85fd0a574d32e5f625b99ed17608c6` / exact-head-SHA PR run `48466398700`;
6. `V4-PF1.3` — implemented-verified lifecycle/restore/RBAC/monitoring contract at `4b38ca2f89248364b186a625144a1d297a98ddb7`; coordinator receipt `80f3d4641ba237a0af4000d1b1802fe73a90d722` exact-head push run `48502290036` and PR run `48502298297` are green across all five required jobs. Static/design-only; no runtime effect.

The following table is the complete editable-path boundary for that batch. Paths called “proposed” may be created; existing source paths cited elsewhere are read-only discovery inputs unless they appear here. The coordinator alone may update the common handoff files. A required edit or new file outside this table stops the task for an approval amendment.

| Task | Exact owned paths |
|---|---|
| Common coordinator closeout | `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md`; `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `CHANGELOG.md` |
| `V4-PF0.2` | `.github/CODEOWNERS`; `.github/governance/branch-ruleset-bootstrap.json`; `.github/governance/branch-ruleset.json`; `.github/governance/governance-bootstrap.json`; `.github/governance/platform-policy.json`; `.github/governance/tag-creation-ruleset.json`; `.github/governance/tag-immutability-ruleset.json`; `.github/governance/evidence/github-governance-after.json`; `.github/workflow-dependencies.json`; `.github/workflows/ci.yml`; `.github/workflows/release.yml`; `config/v4/fleet.lock.yaml`; `scripts/verify-v4-source-lock.py`; `tests/v4/test_github_governance.py`; `tests/v4/test_source_lock.py`; `tests/v4/test_compose_safety.py`; `tests/test_l_release_pipeline.py`; `tests/test_subaccount_baseline_v2_governance.py`; `docs/sys_docs/_evidence/2026-12-02-v4-2a7/github-governance-before.json`; `docs/sys_docs/_evidence/2026-12-03-v4-2a7/github-governance-bootstrap-after.json`; `docs/sys_docs/_evidence/2026-12-03-v4-2a7/github-governance-final-after.json`; `docs/sys_docs/_evidence/2026-12-03-v4-2a7/strategy-github-governance-after.json`; proposed read-only current exports `docs/sys_docs/_evidence/2026-12-08-v4-pf0.2/github-governance-current.json` and `docs/sys_docs/_evidence/2026-12-08-v4-pf0.2/strategy-github-governance-current.json` |
| `V4-PF0.3` | `README.md`; `docs/superpowers/specs/2026-12-07-v4-m2b1-evidence-based-storage-estimation-design.md`; `docs/superpowers/plans/2026-12-07-v4-m2b1-task13-storage-estimation-correction.md`; `config/v4/fleet.lock.yaml`; `scripts/v4-m2b-validate.py`; `tests/v4/m2b/test_cli.py`; `tests/v4/m2b/test_ci_contract.py`; `tests/v4/m2b/test_planning_authority.py`; `tests/v4/test_source_lock.py`; proposed `tests/v4/test_plan_traceability.py`; common coordinator closeout paths |
| `V4-PF0.4` | proposed `tests/v4/platform/fixtures/__init__.py`; `tests/v4/platform/fixtures/synthetic_order_actor.py`; `tests/v4/platform/test_synthetic_native_execution.py`; `config/v4/fleet.lock.yaml`; common coordinator closeout paths. The initially approved optional `tests/v4/platform/__init__.py` path is preserved as historical approval but must not be created by the current design: discovery proved it makes pytest resolve the package as top-level `platform`, colliding with the standard-library module. Omitting an authorized optional file narrows implementation; any replacement package-layout path requires a new amendment. |
| `V4-PF1.1` | `docs/superpowers/specs/2026-12-08-v4-pf1-schema-identity-contract.md`; `tests/v4/test_schema_adoption_contract.py`; approved scope additions `.github/workflows/ci.yml`, `config/v4/fleet.lock.yaml` and `README.md`; common coordinator closeout paths |
| `V4-PF1.2` | implemented-verified at `1ad574244c85fd0a574d32e5f625b99ed17608c6` / exact-head-SHA PR run `48466398700` — `docs/superpowers/specs/2026-12-08-v4-pf1-execution-authority-contract.md`; `tests/v4/test_execution_authority.py`; `tests/v4/fixtures/execution_authority_cases.json`; approved scope additions `.github/workflows/ci.yml`, `config/v4/fleet.lock.yaml` and `README.md`; common coordinator closeout paths |
| `V4-PF1.3` | implemented-verified at `4b38ca2f89248364b186a625144a1d297a98ddb7` / implementation runs `48490691371` and `48490697635` green; coordinator receipt `80f3d4641ba237a0af4000d1b1802fe73a90d722` / exact-head runs `48502290036` and `48502298297` green — `docs/superpowers/specs/2026-12-08-v4-pf1-operational-control-contract.md`; `tests/v4/test_lifecycle_contract.py`; `tests/v4/test_restore_reconciliation_contract.py`; `tests/v4/test_rbac_contract.py`; `tests/v4/test_health_contract.py`; `tests/v4/test_alert_contract.py`; approved additions `.github/workflows/ci.yml`, `config/v4/fleet.lock.yaml` and `README.md`; common coordinator closeout paths |

**PF0.3 scope amendment — approved:** after the complete M2B suite exposed the compatibility gap, the user replied `approved.` to adding exactly `scripts/v4-m2b-validate.py`, `tests/v4/m2b/test_cli.py` and `tests/v4/m2b/test_ci_contract.py`. The script must recognize the exact PF0.2 `ci_dependencies` record while keeping it CI-only, runtime-ineligible and unused by storage/runtime selection; common fleet loading must reject missing, unknown, escalated, runtime-eligible or non-CI-role records before any stage service dispatch; the CLI tests must prove those public-path boundaries; the CI-contract test must replace only three stale assertions with the current separated checkout/install/image-identity contracts. `config/v4/fleet.lock.yaml` is already owned and is repinned only after implementation and coordinator bytes freeze. No workflow, verifier or runtime action is authorized.

**PF1.1 scope amendment — approved:** discovery proved that the new static schema contract test would otherwise be absent from exact-SHA CI and its new spec/test files would be undeclared source-lock dirt. The user's later `approved` message adds exactly `.github/workflows/ci.yml` and `config/v4/fleet.lock.yaml` to PF1.1. The workflow change may only conditionally select the static contract in the existing non-live governance/migration lane; the lock may only bind the approved files and coordinator closeout hashes. This amendment does not authorize DDL, database access, Compose startup, migration execution, a populated fixture, release/runtime behavior or any other path.

**PF1.1 README scope amendment — approved:** final closeout proved that `tests/test_i_installer_and_docs.py::test_every_committed_doc_referenced_in_readme` would reject the newly committed PF1.1 specification because its basename was absent from the repository entry point. The user's later `approved` message adds exactly `README.md` to PF1.1 solely for one canonical link to that specification. The README wording must preserve the static-design/no-DDL/no-adoption boundary; this amendment authorizes no other README change, schema effect, runtime action or path.

**PF1.2 scope amendment — approved:** discovery proved that the new static execution-authority contract test would otherwise be absent from exact-SHA CI, its new specification/fixture/test paths would be undeclared source-lock dirt, and the committed-document gate would reject the new specification without a README link. The user's later `approved` message adds exactly `.github/workflows/ci.yml`, `config/v4/fleet.lock.yaml` and `README.md` to PF1.2. The workflow change may only conditionally select `tests/v4/test_execution_authority.py` in the existing non-live governance lane; the lock may only bind the approved PF1.2 files and coordinator closeout hashes; the README may only add the canonical PF1.2 specification link. No credential, lease, database, runtime, exchange, deployment, release or cutover action is authorized.

**PF1.3 scope amendment — approved:** read-only discovery proved that its six new contract/test files would otherwise be absent from exact-SHA CI, undeclared development-overlay dirt, and an unreferenced committed specification. The user's latest `approved` message adds exactly `.github/workflows/ci.yml` for conditional selection of the five tests in the existing non-live governance lane, `config/v4/fleet.lock.yaml` for the six PF1.3 file hashes plus coordinator closeout hashes, and `README.md` for one canonical PF1.3 specification link. The implementation is static/design-only and is implemented-verified at `4b38ca2f89248364b186a625144a1d297a98ddb7`, with exact-head push run `48490691371` and PR run `48490697635` green across all five required jobs; no runtime, endpoint, control, database, credential, exchange, deployment, release or cutover effect is included.

**PF0.4 scope amendment — approved:** after the exact-SHA `PF0.3` run succeeded, read-only preflight proved that the three proposed platform fixture files would be rejected as undeclared development-overlay paths unless the fleet lock recorded their exact hashes. The user replied `approved` to adding exactly `config/v4/fleet.lock.yaml` to `PF0.4`. It may be repinned only after the three fixture and coordinator-owned documentation bytes freeze. No verifier, workflow, source-lock-test, production, runtime, strategy-repository or deployment edit is authorized.

`PF0.2` is a selective governance/source-lock port, not authority to merge the complete `31176d2..e16afce` delta. Frontend, accounting, release-lane and UI changes outside the table remain excluded even if they share a historical commit; if a path review proves one is a prerequisite, the task returns with the exact path and reason before editing it.

Approval of those six IDs authorizes only their explicitly named source/doc/test changes, isolated clean worktree, focused tests, independent review, scoped commits/push and exact-SHA CI. It explicitly excludes GitHub-setting mutations, PR merge, image build/pull/push, Compose `up`, database migration/restore, secrets/credentials, exchange/demo/paper/live access, production mutation, mutating NUI controls, Task 13, the six-month pilot, M2B.2 and every `PF2+`, `SC1.*` and `CO1.*` task. Any need to cross that boundary stops and returns for approval.

### 20.7 Subsequent approved PF2 batch

The user subsequently approved the smallest static/offline PF2 application batch after the first six tasks were accepted. This batch is implemented-verified only after exact-head push and pull-request CI; it does not authorize PF2.3, PF3+, runtime effects or any external system.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `CHANGELOG.md`. `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` remains an approved common path but is edited only if discovery proves it is required. |
| `V4-PF2.1` | `.github/workflows/ci.yml`; `config/v4/fleet.lock.yaml`; `ntv4/runtime/__init__.py`; `ntv4/runtime/native_host.py`; `tests/v4/test_pf2_native_host.py`; common coordinator closeout. The seam is disabled by default and credential-free; no native live node, venue I/O or order path is activated. |
| `V4-PF2.2` | `.github/workflows/ci.yml`; `config/v4/fleet.lock.yaml`; `ntv4/marketdata/readiness.py`; `tests/v4/test_pf2_data_readiness.py`; `tests/v4/fixtures/data_readiness_cases.json`; common coordinator closeout. The evaluator consumes offline evidence from existing authorities and fails closed; no acquisition, credential, database, Docker, exchange, deployment, release or cutover action is authorized. |

The approved PF2 batch excludes README changes because no new committed specification was introduced. Existing Binance public-source, validation/catalog, coverage/storage, updater/backfill/gap and native Parquet authorities are discovery inputs and remain unchanged. New paths, runtime behavior, network/data acquisition, database/lease work, credentials, Docker/Compose, deployment, release, strategy qualification, demo/paper or live access require a new exact amendment.

### 20.8 Approved PF3.1 batch

The user subsequently approved the smallest static/non-live PF3.1 execution-event journal batch after PF2.2 acceptance. PF3.1 is implemented-verified at `4ca57a2149c9d22ad5ba67c3b5144867edd20e78` by exact-head push run `48777190720`; coordinator documentation receipt `fdb32acbfaf1d6f807ab79181f6bf04b94e7f901` was accepted by exact-head push run `48788405456`. It does not authorize PF3.2+, runtime effects or any external system.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `CHANGELOG.md`. `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` remains a common path but is edited only if discovery proves it is required. |
| `V4-PF3.1` platform | Implemented-verified at `4ca57a2149c9d22ad5ba67c3b5144867edd20e78`; exact-head push run `48777190720` is green across all five required jobs. Owned paths: `nui/sdk/execution_events.py`; `nui/sdk/pg_trade_writer.py`; `tests/v4/test_pf3_execution_events.py`; `tests/v4/fixtures/execution_event_cases.json`; `docs/superpowers/specs/2026-12-11-v4-pf3-execution-event-journal-contract.md`. Reuse the existing `events` table with `category='execution'`; no migration, DDL, database execution or financial-journal write. |
| `V4-PF3.1` strategy bridge | `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`, committed and pushed at `bb498649f9ecee152c397d2d7f8a731496609905` / tree `d852a6f088b948f7a81fe723c66f95c962cf7f85`; native MessageBus remains the execution authority, foreign-tagged events are journaled before projection suppression, and external/manual events remain explicitly unattributed. |
| `V4-PF3.1` coordinator bindings | `.github/workflows/ci.yml`; `config/v4/fleet.lock.yaml`; `README.md`; `tests/v4/test_source_lock.py`; `tests/v4/test_github_governance.py`. The existing governance lane selects the focused test and pins the pushed strategy bridge identity; the user-approved closeout amendment updates only the two stale runtime strategy provenance assertions and their existing lock records; the lock binds only approved candidate/closeout bytes. |

The PF3.1 contract records native `event.id` identity, canonical SHA-256 replay fingerprints, advisory serialization, inserted/duplicate/conflict/unavailable outcomes, partial versus terminal fills, position transitions, protection evidence and explicit `OWNED`/`EXTERNAL_UNATTRIBUTED`/`UNKNOWN` attribution. The strategy bridge reports missing persistence but does not mutate native execution state; fail-closed admission, recovery, restore and database-level uniqueness remain later PF3/PF4/PF6 work. No credential, lease, database, venue, Docker, deployment, release, strategy qualification or cutover action is authorized.

### 20.9 Approved PF3.2 batch

The user approved the bounded static/non-live `V4-PF3.2` implementation after PF3.1 acceptance. It is implemented-verified at `29c99d1d9ac859836c972ff9c5363fb0e1634f1d`; exact-head push run `48830169276` and pull-request run `48830182428` completed `success` across all five required jobs. Coordinator receipt `2bf22f5ec817916a623aa5e34a117480790d7009` is exact-head green in push run `48841649386` and pull-request run `48841659877`, also across all five required jobs. Final coordinator documentation/lock reconciliation `2819deebb8e827c189632a35f7f150ef7d9104e1` is exact-head green in push run `48853996053` and pull-request run `48854007884`, across all five required jobs. Its two focused test files load the pure seam with local stubs for runtime-only FastAPI/database imports; this keeps the governance lane dependency-free and does not make the runtime module operational. It does not authorize PF3.3, PF4+, database/DDL, credentials, process control, venue access, Docker, deployment, release or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` only if discovery proves it is required; `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `CHANGELOG.md`. |
| `V4-PF3.2` pure lifecycle seam | `nui/manager/commands.py`; add the pure PF3.2 state graph, expected-version CAS transition helper and fail-closed lifecycle evaluator. Do not wire persistence or runtime effects. |
| `V4-PF3.2` contract evidence | `tests/v4/platform/test_lifecycle_commands.py`; `tests/v4/platform/test_restart_state.py`; `tests/v4/fixtures/lifecycle_command_cases.json`; `docs/superpowers/specs/2026-12-11-v4-pf3-lifecycle-command-contract.md`. The fixture and tests cover the six-state command vocabulary, stale claimant denial, supervisor-owned offline start, stop fencing, pause persistence failure, reconciliation gates and typed evidence. |
| `V4-PF3.2` governance bindings | `.github/workflows/ci.yml`; `config/v4/fleet.lock.yaml`; `README.md`. The workflow may only select the two static tests in the existing governance lane; the lock binds exact approved bytes after freeze; README carries one canonical specification link. |

The existing `nui_commands` schema admits neither `dispatched`, `uncertain` nor `verified`; no migration or database write is permitted here. The pure helper is therefore contract evidence, not a production command consumer. `G-CONTRACT` includes the accepted PF3.2 static evidence only; it still authorizes no runtime effect. PF3.3 was separately task-gated until the exact amendment recorded in section 20.10; that amendment authorizes no runtime effect.

### 20.10 Approved PF3.3 batch

The user approved the bounded static/non-live `V4-PF3.3` implementation after PF3.2 acceptance. It is implemented-verified at `d5714031d3fca85c7ba75f09aaccb18e852f264b`; exact-head push run `48900788908` and pull-request run `48900797619` completed `success` across all five required jobs. The amendment is limited to native order/position/protection evidence and fail-closed restart/resume decisions; it does not authorize runtime activation, database/DDL, credentials, venue access, Docker, deployment, release or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` only where status/authority reconciliation requires it; `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `CHANGELOG.md`; proven `README.md`; `config/v4/fleet.lock.yaml`. |
| `V4-PF3.3` native evidence seam | `nui/manager/order_reconciler.py`; add only the pure native identifier/status/phase/protection evidence normalizer. It must not calculate quantities/PnL, construct a parallel position book, read a database or contact a venue. |
| `V4-PF3.3` restart decision seam | `nui/manager/commands.py`; add only the pure supervisor-owned restart/resume evaluator. It must fail closed on incomplete/uncertain/wrong-authority/unprotected state and preserve STOPPED/REDUCING operator/risk stops without process or venue effects. |
| `V4-PF3.3` contract evidence | `tests/v4/platform/test_restart_state.py`; `tests/v4/fixtures/native_state_restart_cases.json`; `docs/superpowers/specs/2026-12-12-v4-pf3-native-state-restart-contract.md`. The fixture/tests cover every listed order phase, native identity preservation, explicit protection correlation/status, incomplete reconciliation, uncertain commands, stops, wrong authority and supervisor ownership. |
| `V4-PF3.3` governance bindings | The existing `.github/workflows/ci.yml` governance lane already selects `tests/v4/platform/test_restart_state.py`; no workflow edit is required. The new specification requires the proven `README.md` link, and all changed/added approved bytes require exact `config/v4/fleet.lock.yaml` hashes after freeze. |

PF3.3 is implemented-verified static/non-live evidence. PF3.4+ and all runtime/release/cutover work remain separately authorized.

### 20.11 Approved PF4.1 batch

The user approved the bounded static/non-live `V4-PF4.1` account-admission
batch after PF3.3 acceptance. It is implemented-verified at
`2a5ac6c38ac979b8acda189d7cb07c0ae0b6db45`; exact-head push run
`49586671744` and pull-request run `49586691148` completed `success` across
all five required jobs. Coordinator receipt `49ae4bb96a569ca7edf40bd3c439432d951df9ef`
is documentation/lock-only; its exact-head PR run `49602442264` is green across
all five required jobs, while push run `49602423873` is retained as an external
Ubuntu 26.04/Microsoft apt HTTP 403 failure during Playwright dependency
installation. It adds no runtime authority and does not authorize
PF4.2, PF5+, database/DDL, credentials, venue access, Docker, deployment,
release, strategy qualification or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `CHANGELOG.md`; `README.md` only for one canonical PF4.1 specification link; `config/v4/fleet.lock.yaml` only for exact PF4.1 and closeout hashes. `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` remains read-only because discovery found no required edit. |
| `V4-PF4.1` admission seam | `ntv4/risk_admission.py`; pure immutable request/decision validation, disabled by default, exact identity and PF1.2 lease evidence, fail-closed lifecycle/reconciliation/native-risk gates, PF5 evidence prerequisite, and no venue-dispatch capability. |
| `V4-PF4.1` contract evidence | `tests/v4/test_pf4_risk_admission.py`; `tests/v4/fixtures/risk_admission_cases.json`; `docs/superpowers/specs/2026-12-15-v4-pf4-account-admission-contract.md`. Static adversarial fixture only; no credentials, database, order submission or accounting authority. |
| `V4-PF4.1` governance binding | `.github/workflows/ci.yml` only to select `tests/v4/test_pf4_risk_admission.py` in the existing non-live governance lane. |

The accepted seam must keep NautilusTrader as the sole execution/order/
position/portfolio/native-risk authority. Any future financial enablement is
blocked until PF5 evidence and later runtime gates exist; no current caller
enables the seam.

### 20.12 Approved PF4.2 batch

The user approved the bounded static/non-live `V4-PF4.2` risk-stop and
terminal-protection implementation after PF4.1 acceptance. The approved
surface is limited to pure decision/evidence helpers, an adversarial fixture,
their specification and the proven coordinator bindings. It does not authorize
PF5+, schema/DDL, database access, credentials, venue/demo/paper/live access,
Docker/Compose, deployment, release, strategy qualification or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `CHANGELOG.md`; `README.md` only for one canonical PF4.2 specification link; `config/v4/fleet.lock.yaml` only for exact PF4.2 and closeout hashes. `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` remains read-only unless discovery proves a required edit. |
| `V4-PF4.2` risk-stop decision seam | `nui/manager/commands.py`; add only the pure persistent stop/KILLED/reset/entry-size/reduce-only/protection decision evaluator. It must fail closed on unavailable or malformed stop evidence, retain the terminal latch, keep native risk/order authority, and never persist or dispatch. |
| `V4-PF4.2` native protection seam | `nui/manager/order_reconciler.py`; add only native per-leg protection coverage evidence using native identifiers, statuses, explicit position correlation and reconciliation generation. It must not calculate quantities/PnL, create a parallel position book, or mutate a venue. |
| `V4-PF4.2` contract evidence | `tests/v4/test_pf4_risk_stops.py`; `tests/v4/fixtures/risk_stop_protection_cases.json`; `docs/superpowers/specs/2026-12-15-v4-pf4-risk-stop-protection-contract.md`. The fixture/tests cover persistent operator/risk/KILLED states, oversize denial, reduce/protection continuation, authorized reset, supervisor fencing, malformed evidence and every native protection leg. |
| `V4-PF4.2` governance bindings | `.github/workflows/ci.yml` only to conditionally select `tests/v4/test_pf4_risk_stops.py` in the existing non-live governance lane; `config/v4/fleet.lock.yaml` only for exact hashes after byte freeze; `README.md` only for the canonical specification link. Existing `strategies_2.py` terminal-latch guards are reused and source-audited; no route wiring is added. |

PF4.2 is implemented-verified static/non-live at correction/acceptance commit
`9f77c02f5992fab99be78b34261daf6edae8bc20`; focused GREEN is `27 passed`, the
final bounded local gate is `1390 passed`, independent review findings were
corrected and re-audited, and exact-head push/PR runs `49689420380`/`49689427750`
are terminal-success across all five required jobs. Documentation/lock-only
receipt commit `0824becd53d6971567cbbbfc520ae3e6184779cf` is accepted by
exact-head push run `49700653834` and pull-request run `49700662258`, also
terminal-success across all five required jobs. The preceding candidate
failure at `a8f2b3bfafb55a640c3d5199e97a8f3e49ad4e30` is retained in the
coordinator evidence as a dependency-light test-loader defect. Even after
acceptance, `G-CONTRACT` authorizes no runtime effect.

### 20.13 Approved PF5.1 batch

The user approved the bounded static/non-live `V4-PF5.1` financial-journal
implementation after PF4.2 acceptance. The implementation candidate defines immutable
economic-root and exact-Decimal values, source-backed composite identity,
strict event/method binding, versioned missing-venue-ID fallback, balanced
transfer groups, manual/unmatched suspense restrictions, replay/conflict
semantics and append-only correction/reclassification lineage. It does not
add a database writer, migration, credential, venue, process, runtime,
deployment, release or cutover effect. NautilusTrader remains the sole
execution/order/position/portfolio/native-risk authority, and the existing
protected accounting repository remains the only persistence boundary.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `CHANGELOG.md`; `README.md` only for the canonical PF5.1 specification link; `config/v4/fleet.lock.yaml` only for exact PF5.1 and closeout hashes. `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` remains read-only because discovery found no required edit. |
| `V4-PF5.1` pure financial-root seam | `ops/accounting-coordinator/ledger.py`; add only immutable `ExactAmount`/`EconomicRoot` values, deterministic source-identity fallback, exact replay/conflict dedupe, balanced transfer validation and append-only lineage validation. No persistence, venue or runtime caller is added. |
| `V4-PF5.1` contract evidence | `tests/v4/test_pf5_financial_journal.py`; `tests/v4/fixtures/financial_journal_cases.json`; `docs/superpowers/specs/2026-12-16-v4-pf5-financial-journal-contract.md`. The fixture and tests cover all root classes, empty/unknown/known-zero amounts, strict event and source evidence, replay/epoch/endpoint conflicts, balanced/unpaired transfers, manual suspense, source-ID fallback and correction/reclassification cycles. |
| `V4-PF5.1` coordinator boundaries | `.github/workflows/ci.yml` only to select the focused contract test in the existing governance lane; `config/v4/fleet.lock.yaml` only to bind the frozen exact bytes; `README.md` only for one canonical specification link. Existing `attribution.py`, `main.py` and `repository.py` are read-only boundary evidence and remain the only existing accounting writer path. |
| `V4-PF5.1` exact release-lane amendment | `scripts/test-accounting-release.sh` only to replace the existing `ops/accounting-coordinator/ledger.py` Task 4.7 build-input hash with the current frozen SHA-256 `0335f5eca0b6b4fac373fa6a6a45b21b301420f3b56a0c1c7716d7dce728809e`. No image build, Docker/Compose startup, deployment or production action is authorized. |

PF5.1 is implemented-verified at correction/acceptance commit
`ef3726c06398b259a9b9d16fac99d39e48c2a8ac`. Focused PF5.1 evidence is `15
passed`, the corrected Task 4.7 manifest assertion is `1 passed`, the bounded
accounting/PF3/PF4 regression is `213 passed`; the final broader regression is
`237 passed` with four separately maintained strategy-source cases deselected;
source-lock is `156 passed`, and documentation/traceability/governance is `29 passed`. Exact-head push run
`49763872104` and pull-request run `49763882828` are terminal-success across
all five required jobs. The earlier candidate runs `49743216514` and
`49743225893` remain retained as the real stale-manifest finding. PF5.1 is
static/non-live only; PF5.2+, database/DDL, runtime accounting, release,
strategy qualification and cutover remain separately authorized work.

### 20.14 Approved PF5.2 batch

The user approved the bounded static/non-live `V4-PF5.2` versioned PnL
calculator batch after PF5.1 acceptance. This batch is limited to pure
journal-derived calculation, read-only report/export adaptation, fixture-based
contract evidence and proven coordinator bindings. It does not authorize a
database reader/writer, schema change, `live_trades` financial authority,
credentials, venue access, runtime activation, Docker, deployment, release,
strategy qualification or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `CHANGELOG.md`; `README.md` only for one canonical PF5.2 specification link; `config/v4/fleet.lock.yaml` only for exact PF5.2 and closeout hashes. `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` remains read-only unless discovery proves a required edit. |
| `V4-PF5.2` pure calculator | `nui/sdk/pnl_calculator.py`; immutable journal/valuation/capital input values, versioned exact-Decimal realised/unrealised/gross/net PnL, basis, valuation/conversion, capital/margin/leverage/notional, drawdown and return metrics; deterministic replay; explicit `KNOWN`/`UNKNOWN`/`STALE` states; no DB, `live_trades`, JS, venue or writer access. |
| `V4-PF5.2` report/export adapter | `nui/manager/routers/reports.py`; add only read-only pure adapters that call the shared calculator and canonical API/export serializers. Do not edit legacy frontend/UI or wire a new database/runtime source in this static batch. PF7.1 later binds durable projections to this seam. |
| `V4-PF5.2` contract evidence | `tests/v4/test_pf5_pnl_calculator.py`; `tests/v4/fixtures/pnl_calculator_cases.json`; `docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md`. Fixture cases cover complete exact PnL, replay/order independence, stale valuation, incomplete attribution, duplicate conflict and API/export equality. |
| `V4-PF5.2` governance bindings | `.github/workflows/ci.yml` only to conditionally select the focused test in the existing non-live governance lane; `config/v4/fleet.lock.yaml` only to bind exact frozen hashes; `README.md` only for the specification link. |
| `V4-PF5.2` exact release-lane amendment | `scripts/test-accounting-release.sh` only to replace the existing `nui/manager/routers/reports.py` Task 4.5 source-manifest hash with the current frozen SHA-256 `b36784de9663f35ad27e194f93116b86f59b053e7620038d681cd3922a8abe4d`. No other script, image, Docker/Compose, deployment or production action is authorized. |

PF5.2 is `implemented-verified` after independent review, broader static
regression, the approved one-line release-manifest correction and exact-head
push/PR CI acceptance. Final coordinator receipt
`bd2062716e2c3b9237789d49439e1bf44ec84d87` is accepted by exact-head push/PR
runs `49843242883`/`49843258718`, with all five required jobs green in each.
The same-SHA PR Playwright incident is retained as external evidence and was
not hidden by a CI change. PF5.2 contributes only bounded static evidence;
`G-CONTRACT` does not authorize runtime effects. PF5.3 is now approved only
for the exact static/non-live batch in section 20.15.

### 20.15 Approved PF5.3 batch

The user approved the bounded static/non-live `V4-PF5.3` financial-admission
proof after PF5.2 acceptance. This batch is limited to a pure PF4.1 extension,
machine-readable adversarial evidence, a contract specification and proven
governance bindings. It does not authorize a runtime caller, database reader or
writer, schema change, credentials, venue access, Docker, deployment, release,
strategy qualification or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `CHANGELOG.md`; `README.md` only for one canonical PF5.3 specification link; `config/v4/fleet.lock.yaml` only for exact PF5.3 and closeout hashes. `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md` remains read-only because discovery found no required edit. |
| `V4-PF5.3` pure financial admission seam | `ntv4/risk_admission.py`; extend the existing pure PF4.1 admission seam with exact signal→intent→native filled-order→fill/fee/funding→position→journal→projection identity checks, canonical calculator/binding checks, exact Decimal metric evidence and fail-closed typed reasons. Preserve `venue_dispatch=false`; do not add persistence, dispatch, process control or external I/O. |
| `V4-PF5.3` contract evidence | `tests/v4/test_pf5_financial_admission.py`; `tests/v4/fixtures/financial_admission_cases.json`; `docs/superpowers/specs/2026-12-16-v4-pf5-financial-admission-contract.md`. The fixture/test covers complete evidence, same-epoch replay, wrong identity/epoch, missing economic events, non-filled orders, position/journal/projection ties, unknown metrics/sources, signature/calculator/generation mismatch, state/database/reconciliation/uncertainty denials and duplicate identities. |
| `V4-PF5.3` governance bindings | `.github/workflows/ci.yml` only to conditionally select the focused test in the existing non-live governance lane; `config/v4/fleet.lock.yaml` only to bind exact frozen hashes; `README.md` only for the specification link. |

PF5.3 is `implemented-verified` for bounded static/non-live evidence at
`9155139339cac0bf4a5ba1bf6c5173b52638fa7e`. Focused PF5.3/PF4/PF5 and
documentation/traceability checks pass `88`; the final bounded governance/static
gate passes `419`; the pure seam has no external I/O or venue dispatch and the
first independent review findings were converted to RED coverage, corrected and
re-audited in the frozen snapshot. Exact-head push run `49938590980`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/49938590980`)
and pull-request run `49938599158`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/49938599158`)
are terminal `success` with exact `headSha` and all five required jobs green:
`m2b-fixture-contract`, `Classify baseline v2 CI route`, `Lint scripts +
compose`, `Migration test suite` and `Accounting release contract`. The
delegated second read-only reviewer did not return; the coordinator completed
the final scope, side-effect and identity audit, and no remaining blocker was
found. The prior exact-head failures at `f05f79e` remain retained transparently:
the accounting lane hit Docker Hub `401 Unauthorized` on the push event and
`429 Too Many Requests` on the pull-request event while fetching the pinned
`postgres:16-alpine` token; the other four required jobs were green and no
repository assertion failed. No CI change was made to hide that external
incident. PF5.4+ and all runtime, release, deployment, strategy qualification
and cutover work remain separately unauthorized.

### 20.16 Approved PF6.1 batch

The user approved the bounded static/non-live `V4-PF6.1` native
reconciliation and typed-completeness batch after PF5.3 acceptance. This
amendment is limited to a pure evidence evaluator, adversarial fixture/test,
machine-readable contract specification and the governance/source-lock and
coordinator bindings proven necessary by discovery. It does not authorize
PF6.2+, accounting recovery, database/DDL/restore, credentials, venue access,
Docker, runtime activation, release, strategy qualification, deployment,
production mutation or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `config/v4/fleet.lock.yaml` only for exact frozen hashes. |
| `V4-PF6.1` pure reconciliation seam | `nui/manager/order_reconciler.py`; add only the pure `evaluate_reconciliation_completeness` evidence evaluator. It validates exact account UID/mode/native authority, one observed generation, complete pagination/gap coverage, non-empty watermarks, retry evidence and deterministic identity/replay/conflict handling. It preserves manual/external activity, fails closed on uncertainty and is unconditionally observe-only with no database, venue, accounting calculation, cancellation or recovery dispatch. |
| `V4-PF6.1` contract evidence | `tests/v4/test_pf6_reconciliation.py`; `tests/v4/fixtures/reconciliation_cases.json`; `docs/superpowers/specs/2026-12-17-v4-pf6-reconciliation-contract.md`. The fixture/test covers complete evidence, missing streams, page gaps, stale/crossed generations, wrong context/authority, replay/conflict dedupe, retries, manual/external activity, uncertain commands/orders and observe-only enforcement. |
| `V4-PF6.1` governance bindings | `.github/workflows/ci.yml` only to conditionally select the focused test in the existing non-live governance lane; `config/v4/fleet.lock.yaml` only to bind exact frozen hashes; `README.md` only for one canonical specification link. |

PF6.1 is `implemented-verified` for bounded static/non-live evidence at
implementation SHA `2eec43f6ff12648f02e017cc38bffa0bbc572bfc`. Focused GREEN is
`6 passed`, the PF1.1–PF6.1 adjacent static regression is `240 passed`,
documentation/traceability/governance is `29 passed`, and source-lock contract
tests are `156 passed`. Two delegated read-only review attempts timed out and
were not treated as approvals; the coordinator’s adversarial audit found and
corrected one unsupported-stream-scope gap. Exact-head push run `50659100213`
and pull-request run `50659104120` both target the full SHA, are terminal
`success`, and have all five required jobs green: `m2b-fixture-contract`,
`Classify baseline v2 CI route`, `Lint scripts + compose`, `Migration test
suite` and `Accounting release contract`.

The coordinator documentation/lock-only closeout is `895505f525d6b99ee5b65ff29702393cf0d1970c`; exact-head push run `50665173781`
and pull-request run `50665180051` are terminal `success` across all five
required jobs. The direct `scripts/verify-v4-source-lock.py --check` invocation remains
affected by pre-existing ignored runtime artifacts in shared/external worktrees
(`FAIL[3] ... runtime_dirt`); no artifact was deleted, and the repository
source-lock contract is the accepted `156 passed` gate. `G-CONTRACT` now
includes PF6.1 static evidence only and authorizes no runtime effects. PF6.2+
and all runtime, restore, release, deployment, strategy qualification and
cutover work remain separately unauthorized.

### 20.17 Approved PF6.2 batch

The user approved the bounded static/non-live `V4-PF6.2` durable
recovery/settlement contract after read-only scope discovery. This amendment is
limited to a pure episode evaluator, adversarial fixture/test,
machine-readable specification and the workflow, README, fleet-lock and
coordinator bindings proven necessary. It does not authorize PF6.3/PF6.4,
database/DDL/restore, credentials, venue access, Docker, runtime activation,
release, strategy qualification, deployment, production mutation or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `config/v4/fleet.lock.yaml` only for exact frozen hashes. |
| `V4-PF6.2` pure recovery seam | `nui/manager/recovery_ops.py`; add only `evaluate_recovery_episode`, a pure fail-closed evaluator. It validates episode identity, durable restart evidence, pre-dispatch intent, lease generation, expected-version CAS, idempotency, bounded retry, exact policy/risk identity, explicit mutation scope, postconditions and typed outcomes. It always reports `venue_mutation=false` and performs no persistence, lease acquisition, thread, Docker, credential or venue call. |
| `V4-PF6.2` contract evidence | `tests/v4/test_pf6_recovery.py`; `tests/v4/fixtures/recovery_cases.json`; `docs/superpowers/specs/2026-12-21-v4-pf6-recovery-contract.md`. The fixture/test covers reconcile-only no-mutation, pre-dispatch/durability/restart gaps, stale CAS/lease generations, duplicate no-op/conflict, uncertainty, retry exhaustion, policy/risk denial, explicit scope/postconditions and typed terminal outcomes. |
| `V4-PF6.2` governance bindings | `.github/workflows/ci.yml` only to conditionally select the focused test in the existing non-live governance lane; `config/v4/fleet.lock.yaml` only to bind exact frozen hashes; `README.md` only for one canonical specification link. |

PF6.2 is `implemented-verified` for bounded static/non-live evidence at
correction commit `ca32af998afc640403c7c285e032efce897060a6`; candidate
`bc2651d0f3576a51555c292bb502f632855e75fa` and its dependency-light
`fastapi` collection failure remain retained as a real portability receipt.
Exact-head push run `50714031800` and pull-request run `50714037440` are
terminal-success across all five required jobs. Final local evidence is
focused PF6.2 `24 passed`, forced-missing-fastapi focused `24 passed`, bounded
regression `272 passed`, documentation/governance `53 passed`, and source-lock
`156 passed`; the direct verifier returned only pre-existing ignored
`runtime_dirt`, with no ignored artifact deleted. The fresh delegated
post-correction review timed out and is not treated as approval; the
coordinator’s final audit found no blocker. PF6.3 and any effect-bearing
recovery work remain separately unauthorized.

Documentation/lock-only coordinator receipt `15154c4ea19dd6df092b9197c0279248c4aa1ce8`
is accepted by exact-head push run `50721950590` and pull-request run
`50721954836`, both terminal-success across all five required jobs. No
implementation bytes changed in that receipt.

PF6.2 historical implementation evidence: two independent adversarial review
rounds found concrete fail-open gaps; each was converted to RED coverage and
corrected. The last moving-snapshot review found risk/postcondition
episode-operation binding and restart-safety classification gaps; those are now
covered by RED tests and corrected. Candidate `bc2651d0f3576a51555c292bb502f632855e75fa`
was pushed, but exact-SHA runs `50712834664`/`50712840264` exposed a
dependency-light migration-lane collection failure because `fastapi` was not
installed for `tests/v4/test_pf6_recovery.py`; correction commit
`ca32af998afc640403c7c285e032efce897060a6` adds only a test-local fallback.
Corrected exact-SHA runs `50714031800`/`50714037440` have classifier,
lint/Compose and migration green; fixture/accounting remain active. Local
focused, bounded regression, docs/governance and source-lock gates are green;
the direct verifier returned only pre-existing ignored `runtime_dirt`, with no
ignored artifact deleted. This historical candidate evidence is superseded by
the exact-head acceptance above.

### 20.18 Approved PF6.3 batch

The user approved the exact bounded static/non-live `V4-PF6.3` adversarial
recovery replay amendment after scope discovery. This batch is limited to a
pure in-memory replay evaluator, machine-readable adversarial cases and
contract specification, plus the existing governance lane, README, fleet-lock
and coordinator closeout bindings. It does not authorize PF6.4, database or
restore work, credentials, venue access, Docker, runtime activation, release,
strategy qualification, deployment, production mutation or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `config/v4/fleet.lock.yaml` only for exact frozen hashes. |
| `V4-PF6.3` pure replay seam | `nui/manager/recovery_ops.py`; add only `evaluate_recovery_replay`, a pure fail-closed in-memory evaluator. It records ambiguity, duplicate/conflicting delivery, out-of-order events, cancel/fill races, partial fills, protection, owner and readiness evidence without persistence, dispatch, lease, Docker, credential or venue calls. |
| `V4-PF6.3` contract evidence | `tests/v4/test_pf6_recovery_adversarial.py`; `tests/v4/fixtures/recovery_adversarial_cases.json`; `docs/superpowers/specs/2026-12-21-v4-pf6-recovery-adversarial-contract.md`. The fixture/test covers before/after dispatch/ACK/persistence cuts, disconnect, timeout, duplicate/conflicting delivery, out-of-order delivery, cancel/fill race, partial-fill protection, database failure, unknown owner, typed reconciliation and explicit non-auto-resume readiness. |
| `V4-PF6.3` governance bindings | `.github/workflows/ci.yml` only to conditionally select the focused adversarial test in the existing non-live governance lane; `config/v4/fleet.lock.yaml` only to bind exact frozen hashes; `README.md` only for one canonical specification link. |

PF6.3 is `implemented-verified` for bounded static/non-live evidence at
`25781fccc1697745db9873cd9b52122cfccf5d5f`; exact-head push run `50788380129`
and pull-request run `50788387539` are terminal-success across all five
required jobs. PF6.4 runtime qualification and all effect-bearing recovery
work remain separately unauthorized; PF6.4 static implementation is governed
by section 20.19.

### 20.19 Approved PF6.4 batch

The user approved the exact bounded static/non-live `V4-PF6.4` restore batch
after discovery proved that the existing `scripts/restore.sh` overwrote the
active database, permitted snapshot bypass, ignored writer-stop failures and
automatically restarted services. This amendment is limited to an
evidence-gated isolated-target wrapper, machine-readable restore cases and
contract specification, the existing non-live governance lane, README,
fleet-lock hashes and coordinator records. It does not authorize executing a
restore, DDL/database work, Docker/Compose startup, credentials, venue access,
deployment, release, production mutation or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `config/v4/fleet.lock.yaml` only for exact frozen hashes. |
| `V4-PF6.4` restore wrapper | `scripts/restore.sh`; replace active-database overwrite semantics with mandatory writer inventory/fencing, isolated target validation, mandatory pre-restore snapshot, checksum/schema verification, attempt/target/source/epoch-bound receipt hashes, lifecycle and uncertain-command gates, projection and complete post-backup venue-delta receipt gates, and no automatic service start. |
| `V4-PF6.4` contract evidence | `tests/v4/test_pf6_restore.py`; `tests/v4/fixtures/restore_cases.json`; `docs/superpowers/specs/2026-12-21-v4-pf6-restore-contract.md`. The fixture/test covers every writer, isolated copy, checksum/schema, projection rebuild, uncertain commands, all seven post-backup venue-delta components, `PAUSED`/`KILLED` preservation and `STOPPED`/`REDUCING` entry denial. |
| `V4-PF6.4` governance bindings | `.github/workflows/ci.yml` only to conditionally select the focused restore test in the existing non-live governance lane; `config/v4/fleet.lock.yaml` only to bind exact frozen hashes; `README.md` only for one canonical specification link. |

PF6.4 is `implemented-verified` for bounded static/non-live evidence at
coordinator acceptance commit `da8f78a918c3bd90bafad485f822ada9b8f0d973`.
Focused GREEN is `4 passed`, the final documentation/source-lock/governance
gate is `234 passed in 98.56s`, the final frozen `tests/v4` regression is
`1582 passed in 273.43s`, and `bash -n scripts/restore.sh`, parsing,
secret-shaped, conflict and diff checks are green. Exact-head push run
`50835799429`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/50835799429`)
and pull-request run `50835810253`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/50835810253`)
both target the full SHA, are terminal `success`, and have all five required
jobs green: `m2b-fixture-contract`, `Classify baseline v2 CI route`, `Lint
scripts + compose`, `Migration test suite` and `Accounting release contract`.
The first exact-head candidate at
`40ac89b19386fbb87edb6284c9d3f33f3a0c4374` remains retained as a real
repository assertion failure; its migration selector required the explicit
confirmation marker in `scripts/restore.sh`. That RED was reproduced locally
and corrected with a comment-only compatibility marker while retaining the
non-interactive `NT_V4_RESTORE_APPROVAL` gate; the exact script hash was
repinned in the fleet lock. Lagrange's independent read-only correction review
approved the exact two-file snapshot; the second staged-snapshot review did not
return and is not treated as approval, while the coordinator's final audit
found no blocker. `G-CONTRACT` now includes PF6.4 static evidence only and
authorizes no runtime effect. Runtime-only guarantees remain explicitly
deferred to separately approved qualification; PF6.5+ and all runtime,
database/DDL, credential, venue, Docker, release, deployment, strategy
qualification and cutover work remain separately unauthorized.

### 20.20 Approved PF7.1 batch

The user approved the bounded static/non-live `V4-PF7.1` API, export and
command/recovery receipt contract after discovery proved that the smallest
machine-readable seam needs no route registration, database access or runtime
effect. This amendment is limited to pure envelope/export/receipt validation,
its fixture-backed tests and specification, the existing governance selector,
one README link, exact fleet-lock hashes and coordinator closeout records. It
does not authorize PF7.2/PF7.3, route activation, authentication/RBAC runtime
work, database/DDL, credentials, venue access, Docker, release, deployment,
strategy qualification, production mutation or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `CHANGELOG.md`; `README.md` only for one canonical PF7.1 specification link; `config/v4/fleet.lock.yaml` only for exact frozen hashes. |
| `V4-PF7.1` pure API contract | `nui/sdk/api_contract.py`; build versioned projection envelopes, same-source export rows and typed command/recovery receipts using already-derived PF3–PF6 evidence only. No route, transport, persistence, accounting calculation, dispatch or venue authority. |
| `V4-PF7.1` contract evidence | `tests/v4/test_pf7_api_contract.py`; `tests/v4/fixtures/pf7_api_contract_cases.json`; `docs/superpowers/specs/2026-12-21-v4-pf7-api-contract.md`. The fixture/test covers fresh/stale/unknown/error projections, source rejection and export revalidation, all command lifecycle states, typed recovery outcomes, identity collisions and pure-module boundaries. |
| `V4-PF7.1` governance bindings | `.github/workflows/ci.yml` only to conditionally select the focused test in the existing non-live governance lane; `config/v4/fleet.lock.yaml` only to bind exact frozen hashes; `README.md` only for the specification link. |

PF7.1 is `implemented-verified` for bounded static/non-live evidence at
`0891ca84677dc1a7fce4d4f48eabdd458ea14c5d`. Focused GREEN is `25 passed`, the
final `tests/v4` regression is `1607 passed`, documentation/traceability is `9
passed`, and source-lock is `156 passed`. Exact-head push run `50935250172`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/50935250172`)
and pull-request run `50935257637`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/50935257637`)
are terminal `success` at the full SHA and have all five required jobs green:
`Classify baseline v2 CI route`, `m2b-fixture-contract`, `Lint scripts +
compose`, `Migration test suite` and `Accounting release contract`. The
documentation/lock-only coordinator receipt
`a73b826b97c0c7b5ef1989b220c77362e4776c3f` is also accepted by exact-head push
run `50944421726`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/50944421726`)
and pull-request run `50944429675`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/50944429675`),
terminal `success` across the same five required jobs. The
earlier independent review's export revalidation/source-identity findings
were converted to RED coverage and corrected. A fresh delegated
post-correction review was unavailable because agent-thread capacity was
exhausted; the coordinator's final audit found no blocker and no second
delegated approval is claimed. `G-CONTRACT` now includes PF7.1 static evidence
only and authorizes no runtime effect. PF7.2/PF7.3, PF8 and all runtime,
database, credentials, venue, Docker, release, strategy qualification,
deployment, production and cutover work remain separately unauthorized.

### 20.21 Approved PF7.2/PF7.3 batch

The user approved the bounded static/non-live `V4-PF7.2` and `V4-PF7.3`
security and observability contract batch. Read-only discovery proved that the
smallest evidence seam is a pure SDK module, fixture, focused test and
specification, with one existing governance-lane selector, canonical README
links, exact fleet-lock hashes and coordinator records. This amendment does
not authorize authentication/RBAC middleware, route activation, health-monitor
or alert-handler integration, database/DDL, credentials, process control,
venue access, Docker, release, deployment, strategy qualification, production
mutation or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `CHANGELOG.md`; `README.md` only for canonical PF7.2/PF7.3 links; `config/v4/fleet.lock.yaml` only for exact frozen hashes. |
| `V4-PF7.2` pure security contract | `nui/sdk/operational_controls_contract.py`; evaluate already-observed server-side policy, principal/scope, immutable target, secure session, two-person approval and durable-operation evidence. No authentication, route, persistence, credential or process authority. |
| `V4-PF7.3` pure observability contract | The same pure module builds already-observed liveness/readiness/trading-readiness snapshots and alert receipts for complete inventory, freshness, operational state, delivery, acknowledgement and escalation. No monitoring, delivery, auto-remediation or readiness side effect. |
| Contract evidence | `tests/v4/test_pf7_operational_controls_contract.py`; `tests/v4/fixtures/pf7_operational_controls_cases.json`; `docs/superpowers/specs/2026-12-22-v4-pf7-security-observability-contract.md`; `docs/superpowers/plans/2026-12-22-v4-pf7-security-observability-contract.md`. The cases cover self-approval, action/target-bound approvals, duplicate alert receipts, malformed policy, complete/incomplete inventories, stale/unknown evidence and critical escalation. |
| Governance bindings | `.github/workflows/ci.yml` only to conditionally select the focused PF7.2/PF7.3 test in the existing non-live governance lane; `README.md` only for canonical links; `config/v4/fleet.lock.yaml` only for exact hashes. |

PF7.2/PF7.3 are implemented-verified at implementation commit
`647e727656907a6da83448271a6c339c08b9fbd2`. Focused GREEN is `32 passed`
after the adversarial correction cycle. The pure module remains stdlib-only,
copies accepted evidence, denies self-approval and action/target mismatches,
rejects malformed remediation policy before early readiness denials, rejects
duplicate delivery receipt identities, requires delivered critical escalation
and types known backup age, disk headroom, rate budget and authority lease
evidence. The documentation/traceability/source-lock gate is `222 passed` and
the full `tests/v4` regression is `1639 passed in 272.20s`. The coordinator's
independent frozen-tree audit found no blocker; delegated review capacity was
unavailable and no delegated approval is claimed. Exact-head push run
`50972493174`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/50972493174`)
and pull-request run `50972497819`
(`https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/50972497819`)
are terminal `success` at the full SHA across all five required jobs:
`Classify baseline v2 CI route`, `m2b-fixture-contract`, `Lint scripts +
compose`, `Migration test suite` and `Accounting release contract`.
`G-CONTRACT` now includes PF7.2/PF7.3 static evidence only and authorizes no
runtime effect. At that closeout, PF8 and all runtime,
database, credential, venue, Docker, release, strategy qualification,
deployment, production and cutover work remain separately unauthorized.

Coordinator documentation/lock-only receipt commit
`f0598b9c763e85d28904bb4f22af284e1d52931a` is also accepted at its full SHA.
Push run `50983861981` attempt 1 is retained as a non-deterministic Playwright
failure (`62 passed, 1 failed` at
`tests/ui/identity_repair_db_manager.spec.js:140`, missing `Fresh proof
queued`); same-SHA PR run `50983867885` and authorized push rerun attempt 2
are terminal-success across all five required jobs. No CI or source change
was made to suppress the original failure.

### 20.22 Approved PF8.1 batch

The user approved the bounded static/non-live `V4-PF8.1` supervisor,
onboarding and CLI batch after PF7.2/PF7.3 acceptance. Read-only discovery
proved that the new platform tests must be selected by the existing non-live
governance lane, the specification must be linked from `README.md`, and all
new or modified development-overlay bytes must be recorded in
`config/v4/fleet.lock.yaml`. The amendment authorizes no credentials,
database/DDL, process control, Docker startup, venue access, deployment,
release, strategy qualification, production mutation or cutover.

| Task | Exact approved paths and bounded action |
|---|---|
| Common coordinator closeout | `AGENT_MEMORY.md`; `SESSION_MEMORY.md`; `docs/NT_V4_V3_MODERNISATION_PLAN.md`; `CHANGELOG.md`; `README.md` only for the canonical PF8.1 specification link; `config/v4/fleet.lock.yaml` only for exact frozen hashes. |
| `V4-PF8.1` static evaluator | `nui/sdk/supervisor_onboarding_contract.py`; pure fail-closed evaluation of signed manager URL evidence, exact onboarding manifest/evidence, disabled register/deploy outcomes, durable lifecycle semantics, typed force-exit evidence, exact CLI targets and server-side RBAC evidence. No I/O, credentials, persistence, dispatch or venue authority. |
| Contract evidence | `tests/v4/platform/test_supervisor_lifecycle.py`; `tests/v4/platform/test_cli_lifecycle.py`; `tests/v4/platform/test_onboarding.py`; `tests/v4/fixtures/pf8_supervisor_onboarding_cases.json`; `docs/superpowers/specs/2026-12-22-v4-pf8-supervisor-onboarding-cli-contract.md`. The fixtures cover onboarding failures, disabled commands, supervisor-owned start, pause/stop/resume/restart/remove, typed force-exit, exact target and RBAC denial. |
| Existing CLI URL seam | `ntv3/strategy/_manager_client.py`; `ntv3/strategy/_lifecycle.py`; `tests/test_ntv3_cli_lifecycle.py`. Implicit resolution accepts only a verified signed install config, with explicit operator URL/environment overrides and no hard-coded localhost fallback. |
| Governance binding | `.github/workflows/ci.yml` only to conditionally select the three PF8.1 focused tests in the existing non-live governance lane. |

The original PF8.1 static receipt covers implementation commit
`8f9b8604702ffa9b7fa8076f393eea1aa832ace6` with coordinator receipt
`79ea79574fc91b56ecd0c6edf06831b67ab60e9a`: focused GREEN is `68 passed`,
Ruff/compile/JSON/diff checks are green, and the final candidate-byte
`tests/v4` regression is `1678 passed in 274.44s (0:04:34)`. Exact-head push
run `51213123926` is terminal-success across all five required jobs. The
batch is static evidence only and does not make a supervisor,
onboarding flow, CLI mutating command, manager URL, process, database,
credential, venue, deployment, release or cutover operational.

#### PF8.1 independent review correction

Independent review of the previous receipt found that missing observations
could imply success and a file could assert its own verification. This
correction stays within the table above. It requires a manifest-bound
observation, native risk and mode consistency, explicit persistence, stop
clearance before activation and known reconciled zero counts before flatness
or a hypothetical tombstone. Every queued command denies entry. Restart
fencing and process absence are separate observations. Implicit file selection
fails closed pending trusted installer verification. Explicit URL overrides
remain available. No remove policy has been approved.

Acceptance requires `VC-PF8` plus `tests/test_ntv3_cli_lifecycle.py`,
the broader V4 and documentation gates, independent review and CI at the
pushed revision. Roll back only scoped PF8.1 changes and their lock entries.
Keep implicit manager selection disabled without trusted verification.

PF8.1 correction `bcddfb14fe8779a03d2ae41924d49336491b4cd5` passed
[push 51234558008](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51234558008)
and [PR 51234564969](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51234564969).
Both runs were terminal-success at that exact head across Classify baseline
v2 CI route, Lint scripts + compose, Migration test suite, m2b-fixture-contract
and Accounting release contract. This accepts only the bounded static
correction, not runtime, signing, release or deployment.

### 20.23 Standing development approval and PF9 work plan

**Historical scope; see the [current decision](#development-roadmap).** The documentation hold was lifted for the development work specified there. Retain all exclusions below.

On 2026-12-23 the user approved development through the end of NT-V4
cutover and requested input only on important decisions. This supersedes
earlier task-by-task implementation limits for the planned development work.
Record exact paths at each task start. The existing dependency order,
independent reviews, gate evidence and rollback requirements still apply.
Development includes PF9–PF11 and implementation work supporting SC1 and CO1.
It does not itself approve external acquisition, Task 13 execution, changes
to settings or protection, merges, signing, release, builds or publication
of images, Docker startup, database actions, credentials, exchange access,
deployment, production or actual authority transfer. CO1.4 remains a
separate production decision. Keep V3 in operation until explicit acceptance.

PF9.1 and PF9.2 share the following isolated development boundary.
Use the existing manager static mount, vendored React and V3 theme in a
separate read-only entry point. Preserve V3 routing and avoid loading its
mutating bus. The PF7 projection provider is server-owned and scoped to the
authenticated reader. Fail closed when missing or unauthorized. No synthetic
payload in production. PF10/11 release-topology proof remains outstanding.

GET /api/v4/dashboard returns PF7.1 build_projection_envelope resource "dashboard" schema 1.0.0. Fresh payload.metrics maps snake_case name to {value: exact decimal string or null, state:"KNOWN" or "UNKNOWN", definition: nonempty string, unit: string, reason: string if unknown}. payload.sections maps key to array of flat string-or-null records: strategies (strategy_id, name, state, account, mode), positions, orders, executions, reconciliation (check_id, state, detail), analytics, journal, exchanges, data, health, alerts, deployment, logs, reports, risk, plan, config, metadata. Include strategy_id on all strategy-specific rows. payload.commands and payload.recoveries are arrays of PF7.1 build_command_receipt and build_recovery_receipt dictionaries, each enriched with strategy_id. source.kind "synthetic" in tests, source.read_only true, source.source_generation, source.journal_watermark. as_of_ms must be current UTC epoch ms. Sections can be absent => unknown. No client accounting. No mutation.

The manager requires a server-owned reader returning the authenticated
`subject`, an authorized `strategy_ids` list and an `envelope` from
`signed_journal`. These declarations bind a trusted reader's output. They
are not verification of the underlying signatures. The reader must scope
all aggregates, sanitize fields and verify source evidence before delivery.
Fresh payloads also carry `valuation` (scope, USDT reporting currency,
source, complete coverage, valuation and calculation timestamps) and
`fields` (server-supplied unit and definition for measured table columns).
Missing definitions are explicitly unknown. Only the isolated test boundary
accepts synthetic data. Journal JSON export serializes already visible rows
with provenance, without another calculation. No write controls are enabled.

- [x] PF9.1 RED and GREEN for the authenticated, read-only adapter in
  `nui/manager/routers/dashboard.py`, `nui/manager/v4_dashboard.py` and
  `tests/v4/test_dashboard_projection.py`. Verify identity, denial, staleness,
  absent provider and exact Decimal text without live dependencies.
- [x] PF9.1 test the consumer with `tests/v4/test_dashboard_assets.py`.
  Implement `nui/manager/static/v3/v4.html`, `nui/manager/static/v3/v4.css`
  and `nui/manager/static/v3/v4.js`. Cover all §20.3 surfaces, scoped strategy
  tabs and receipt details. Poll within two seconds and expire stale data at ten.
- [x] PF9.2 use `tests/ui/v4_fixture_server.py`, `tests/ui/v4_dashboard.spec.js`,
  `tests/ui/package.json`, `tests/ui/package-lock.json` and
  `tests/ui/playwright.config.js` for loopback-only verification. Capture
  before and after clicks, after other actions and on errors under
  `tmp/screenshots/NTV4Dashboard/`. Verify keyboard use and narrow screens.
- [x] Run PF9 pytest and the selected Playwright spec in existing
  `.github/workflows/ci.yml` lanes. Update README, operations guide, plan,
  changelog, both memories and exact fleet-lock records. Verify the scoped
  regressions, reviews, lock and exact-SHA runs. Roll back only this read-only
  dashboard, its test bindings and scoped records. V3 remains independent.

PF9.1/PF9.2 `3395da4f36b5d252c1a7f9ef8b6c960796020e0b` passed
[push 51244933572](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51244933572)
and [PR 51244942990](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51244942990).
Both events completed successfully at that head across Classify baseline
v2 CI route, Lint scripts + compose, Migration test suite, m2b-fixture-contract
and Accounting release contract, including the loopback dashboard and
synthetic evidence retention steps. This accepts the read-only dashboard
and isolated browser coverage only. The deployed reader, live data,
mutating controls and all release and operational gates remain unqualified.

### 20.24 PF10.1 development boundary

On 2026-12-23 the user designated `msaineelesh` as the NT-V4 release
reviewer **only if independent of both the release author and signer**.
Verify this separation for every release; if it fails, require another
designated independent reviewer. The user designated `neelesh` as the
offline signing custodian. Distribute the public verification key through
a separate trusted channel. A name does not establish independence or a
trusted fingerprint. An embedded key cannot authenticate itself. The
trusted key remains unprovisioned. Online installation comes
first. The offline bundle must be ready before the final cutover rehearsal.
These decisions do not authorize key access, signing, publication, GitHub
settings changes, deployment or production actions.

Under §20.23, the first PF10.1 batch is offline integrity checking for the
generic synthetic core. Trace, dependencies, risks and rollback remain as
in §20.3. No signed build or release claim is possible in this batch.
Preserve PF9 read-only isolation. Test untrusted artifacts in a disposable
local copy before integrating on the approved branch.

- RED first in `tests/v4/test_release_manifest.py` and
  `tests/v4/test_release_compose.py`. Assert specific image/trust rejection
  reasons in `tests/v4/test_source_lock.py` so the final unsigned-tag refusal
  cannot mask ignored tampering.
- Bind canonical bytes in `schemas/v4/release-manifest.schema.json` and
  `scripts/v4/verify-release-manifest.py` to an independent digest and the
  actual payload. Reject missing, substituted and undeclared artifacts.
  Separate artifact integrity from signer authentication. Do not issue
  eligibility, sign anything, or change the existing trust verifier.
- Check the standalone synthetic topology in
  `deploy/v4/compose.release.yml`. Require immutable image references,
  complete service and PF6.4 writer inventory, internal networks, health
  and storage contracts. No builds, socket access, source mounts, real
  strategy artifacts or automatic activation. No real images or credentials.
- Select the focused tests in `.github/workflows/ci.yml`. Maintain only
  the canonical plan, operations guide, both memories and development fleet
  lock for this batch. Run the two PF10.1 tests plus source-lock tests
  using the VC-PF10 pytest prefix, V4 regressions, governance, documentation,
  offline Compose rendering with synthetic digest inputs and exact-head CI.
  Revert only these scoped additions and corresponding lock records.
  Runtime implementation of the service entry points, actual build inputs,
  approved signing and independent review, clean-host verification and
  publication remain separate work. No change to V3 fallback or release.

The offline integrity subset is **implemented-verified**. An independent
verifier checks the exact synthetic inventory against an externally supplied
digest. Success in integrity-only mode cannot grant trust or installation.
The Compose draft expresses required role, network and storage boundaries;
its entry points are not implemented or qualified by this check. Full
PF10.1 remains in progress pending packaging and trust evidence.

PF10.1 offline integrity subset: implemented-verified at
`5fbf2676bd1a5fbcbbbc256d1e78a28bb91b70c1`. Both
[push 51255281655](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51255281655)
and [pull_request 51255289411](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51255289411)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This covers the
synthetic context, manifest, detached verification and digest-only Compose
checks only. No release artifacts were signed, built, published or deployed.

Follow-up review found two limits at that revision: explicit packaged
imports were not yet checked, and installer material could differ from
the reviewed preflight even with internally consistent provenance.
Keep release blocked pending separate fixes. The runner's /app/sdk
layout does not satisfy manager imports of nui.sdk.

### 20.25 PF10.1 offline package checks

Under §20.23 continue §20.24 in the same offline PF10.1 batch, with the
same IDs, dependencies, critical supply-chain risk, coordinator paths,
rollback, CI and prohibitions. §§12.5–12.6 require verifying package
contents as well as names. Keep all input synthetic and non-executable.
There is no operational trust or release effect.

- In `tests/v4/test_release_manifest.py` first reproduce a substituted wheel
  whose outer inventory and subject records agree. Extend
  `scripts/v4/verify-release-manifest.py` to validate wheel path/mode,
  distribution, version, platform tag, native module and RECORD consistency.
  No compilation, installation, import, extraction or wheel-version edits.
- Add `tests/v4/test_release_context.py` before
  `scripts/v4/assemble-release-context.py`. Check the platform-only
  synthetic context against an independently pinned canonical allow-list,
  remote, commit, tree, clean status, archive paths, modes and bytes;
  produce deterministic inventory and a deny-by-default build context.
  Reject unexpected/missing/unsafe paths. This is not strategy packaging,
  complete runtime import closure, release eligibility or an image build.
  Exercise only with isolated local Git fixtures and in-memory archives.
- Run both tests and the §20.24 checks, include the context test in the
  same ordinary CI selection, repeat independent review and re-freeze all
  PF10.1 files after integration. Do not alter V3 or any release workflow.
- Coordinator: in the same manifest schema, verifier and tests, bind the
  canonical fleet digest and actual locked material identities, distinguishing
  the full patch delta from the Markdown register digest. Enforce PF1.1's
  no-adoption constraint and a closed, non-trading synthetic configuration.
  Reuse the trusted local fleet parser. No actual migration or build.

### 20.26 PF10.1 detached verification development

Under §§20.23–25, use the same PF10.1 requirement IDs, critical risk,
dependencies and exclusions. The user designated `neelesh` for offline
custody and `msaineelesh` for conditional independent review. Neither a
name nor a verification result is approval. No operation with user keys
or credentials, signing, publication, tag verification or trust enrollment.

- In `tests/v4/test_release_manifest.py` record RED for detached public
  verification, including wrong pin, input mismatch and incomplete evidence.
  Test only public verification examples and synthetic inputs; no private
  material, generated keys, signing, or use of the real key store.
- In `scripts/v4/verify-release-manifest.py` add a verification-only
  Ed25519 profile using the existing cryptography library, not a decision
  about the eventual key. Bind the exact checked manifest bytes to a
  detached signature and independently supplied public-key fingerprint.
  The default CLI must still refuse release. Explicit integrity inspection
  must not imply a signature. Reject ambiguous input combinations.
- `.github/workflows/ci.yml` may install the existing runtime lock's
  cryptography version for this lane. Keep all existing development lock
  trust blockers. Same coordinator paths, checks, independent re-review
  and rollback as §20.24. No changes to the fleet trust verifier.

This development subset verifies the digest-substituted Compose input as
well as the template, ELF/PE target declarations, Python constraints,
archive inventory and source context. It does not establish origin trust,
approve a signer, qualify a real wheel or provide a signed platform.
The verifier's two inspection modes cannot grant release eligibility.
Runtime and governance gates remain open.

### 20.27 PF10.2 preflight development boundary

Under §20.23 and §20.3 (INF-01, REL-01, DB-01, REC-01, FND-019/024),
prepare a source-free, non-mutating preflight against §20.26 in an
isolated disposable copy. No operational installer or startup authority.
PF10.1 packaging, signing and real host acceptance remain prerequisites;
do not integrate prior to the PF10.1 offline batch. Protect all existing
PF1.1/PF6.4 constraints and the unchanged V3 fallback.

- `tests/v4/test_installer.py` before `scripts/v4/install.sh`: support
  explicit local preflight only. Test exact tag, independent pin, detached
  verification and hashes before parsing, selected manifest and disabled
  configuration constraints, OS/architecture, client prerequisites and
  the larger of declared and proposed minimum free space. Use only
  fixtures, a public verification example and isolated host simulations.
  Success means only preflight; never report installed, eligible or ready.
- Use common coordinator `CHANGELOG.md` for the accepted PF10.1 milestone.
  Preserve §20.24 coordinator path set (plan, guide, both memories, lock
  development entries only). Select focused suite in `.github/workflows/ci.yml`.
  Run `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_installer.py`,
  `bash -n scripts/v4/install.sh`, PF10 suites, V4 regression, documentation,
  lock checks, independent review and exact-SHA CI on integration.
- No downloads, real trust files, credential discovery, extraction, writes
  to host state, Docker daemon, DB, activation, installer execution from
  candidate files, deployment or release. No upgrade or rollback effects.
  Revert only scoped files and lock entries; no state rollback exists.

### 20.28 PF10.2 offline stop evidence

Under §§20.23, 20.27 and the same §20.3 trace, risk and dependencies,
prepare a read-only check of quiescence evidence before upgrade, rollback,
backup or shutdown. PF6.4 requires every writer stopped. No customer
account, credentials, engine query, actual process control, restore,
selection switch or migration is authorized by this development step.

- `tests/v4/test_upgrade_rollback.py` first, then
  `scripts/v4/check-quiescence.sh`, for source-free offline comparison of
  independently pinned, secret-free inventory snapshots. Reject incomplete
  or ambiguous canonical evidence, another project, attempt, manifest,
  container ID or image, missing writers/consumers, unexpected services,
  live/restarting containers and enabled restart policies. Require every
  service stopped for shutdown. Permit only healthy PostgreSQL for backup.
- This does not authorize rollback: the current synthetic profile explicitly
  admits no predecessor, schema adoption, upgrade or rollback. A matching
  report cannot prove the host was surveyed correctly or is still stopped.
  Require authenticated fresh captures, operational fences, independent
  evidence and preservation of all post-backup facts at the real gate.
- Reuse §20.27 coordinator/CI paths and checks. Add `bash -n` on the new
  script and the same pytest prefix for the new suite. Roll back only
  scoped scripts, tests, selection, docs and development hashes. No V3 edits.

#### 20.28.1 PF10.2 offline restore-delta comparison

§§20.3, 20.23, 20.27–28; REC-01, DB-01, ACCT-01, FND-019/024.
PF6.4 requires all post-backup facts, not an old snapshot alone.
The existing restore script checks receipt text. Keep that script
untouched and unexecuted. Prepare a pure comparison of redacted source
and restored record identities for the future image, not a host Python
dependency. A false match risks losing facts or clearing durable stops.

- `tests/v4/test_restore_delta.py` first, then `nui/sdk/restore_delta.py`.
  Independently pin the attempt, environment and boundaries, backup
  inventory and complete delta, preserved lifecycle and rebuilt target.
  Reject wrong identity, missing groups, changed or duplicated postings,
  gaps, lost boundary facts, ambiguous commands and cleared durable stops.
  Verify every PF6.4 component, retaining same-millisecond facts exactly
  once. Keep entries denied even on a match.
- CI selection, coordinator and rollback paths as in §20.27. Run the same
  pytest prefix on the comparison suite, PF10 and PF6.4 tests, broader
  V4 regression, Ruff, docs, source-lock, review and exact-head CI.
  No real capture, DB, backup, restore, query or operational actions.
  Authenticated capture and source pagination, writer and credential
  fences, schema compatibility, rebuilding and independent financial
  reconciliation, including balances and valuation, remain separate gates.

PF10.2 offline preflight, quiescence and restore-delta subset: implemented-verified at
`c5b2a53219ca10ea20f02ed7e8857ffab5f332b2`. Both
[push 51265939049](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51265939049)
and [pull_request 51265948193](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51265948193)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This covers the
synthetic offline checks only, not a backup, restore, host, upgrade or
rollback. No release artifacts were signed, built, published or deployed.

#### 20.28.2 PF10.1 declared platform imports

Under §§12.5, 20.23–25 (REL-01, INF-01, GIT-01, FND-012),
check the remaining static platform-import gap in the synthetic build
context. A policy can omit a required module, or place SDK bytes under
app/sdk while the importer references nui.sdk. Risk: broken RC despite
correct hashes. No widening of the allow-list, aliasing, source rewriting,
release workflow, signing, checkout acquisition, build or deployment.

- RED in `tests/v4/test_release_context.py`, then change only
  `scripts/v4/assemble-release-context.py` plus §20.27 coordinator paths.
  Already selected by governance CI. Exercise assembly and independent
  archive verification against local synthetic repositories only.
- Parse static Python imports without executing candidate code. Resolve
  explicit packaged ntv4, sdk, nui and ops paths and relative module
  references at their archive destinations. Reject missing dependencies
  including nested imports and undeclared production strategy imports.
  No dependency inference, automatic file collection or host path fallback.
  This check cannot prove symbol existence, external dependencies, dynamic
  imports, runtime layout outside /app, or complete executable closure.
- Preserve source and archive policy, canonical inventory, earlier tests,
  and disabled release. Run both context and manifest suites, Ruff, docs,
  development lock, full V4, reviews and exact-SHA CI on integration.
  Roll back only these changes; keep failed contexts ineligible.

#### 20.28.3 PF10.1 installer identity

Under §§20.23–27 (INF-01, REL-01, SEC-01, FND-012/019), bind the
synthetic installer artifact to the reviewed PF10.2 preflight. A payload
and its own attestation can agree on the wrong installer. Keep the trusted
verifier checkout independent and never execute payload code.

- Add an internally consistent substitution to
  `tests/v4/test_release_manifest.py` before changing
  `scripts/v4/verify-release-manifest.py`. Preserve the §20.27 source-free
  interface and the existing CI selection, source lock and release refusal.
- Run manifest, preflight, PF10, V4 regressions and §20.27 coordinator
  checks. Review and roll back these scoped changes only. No actual
  signing, acquisition, installation, image or host operations.

Both pairs are accepted offline checks, not evidence of runtime packaging
or a deployable release. The assembler rejects absent explicit product
imports; that is not proof of full import closure. The verifier also
compares installer bytes to the reviewed preflight. Neither can qualify
trust, governance, a signed RC or a host.

PF10.1 §§20.28.2–3 offline correction: implemented-verified at
`fb69b45050355c7bef725c22f63c812e35abff33`. Both
[push 51277451047](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51277451047)
and [pull_request 51277458554](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51277458554)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This covers the
static product import and installer identity checks only. It does not
qualify the manager SDK layout or authorize any build, signature,
publication, installation or deployment.

### 20.29 PF10.3 synthetic monitoring boundary

Under §§20.3 and 20.23, prepare INF-01, OBS-01, DATA-01, FND-020
monitoring against the frozen offline PF10.1 and PF10.2 inputs. Depend on
PF7.3 controls. No integration ahead of those batches. High risk of missed
failures or false operational readiness. Do not modify V3.

- `tests/v4/test_release_monitoring.py` first, then
  `nui/sdk/release_monitoring.py`: compare supplied evidence to an
  independently pinned synthetic manifest and project inventory. Cover
  every service, self, logs, restarts, completion of the migration job,
  backup, storage, rate, data/command/recovery/accounting freshness,
  disabled strategy and authority, and correlated local delivery,
  acknowledgement and escalation. Proxy must be absent in this profile.
  Never enable entries, remediation, delivery, restarts or venue actions.
- Add suite to `.github/workflows/ci.yml`. Reuse §20.27 coordinator
  paths. Run `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_release_monitoring.py`,
  PF10 regression, V4, documentation and lock checks, independent review
  and exact-SHA CI on integration. Roll back scoped changes only.
- No clean-host, live monitoring, backup, restore, alert dispatch or
  deployment authority. Real authenticated capture, interruption,
  delivery drills and performance qualification remain outstanding.

#### 20.29.1 PF10.3 role-local readiness probe

In the same isolated boundary, prepare the missing probe interface for
§20.24. INF-01/OBS-01, FND-020. No installation, real process management,
service startup or actual DB/host checks. Linux-only development profile.
No changes to the Compose bytes. Retain all §20.29 checks and rollback.

- `tests/v4/test_role_health.py` first, then `ntv4/runtime/health.py`.
  Implement the role-local readiness client and single-request handler for
  a future image-owned `ntv4-health` command. Require exact service and
  probe type, fixed local-only endpoint, bounded time and response, matching
  PID 1 non-root peer and a current role-provided result. Never accept
  migration readiness in place of successful exit. No entry/trading probe,
  socket proxy, auto-restart, remote endpoint, secrets or status file.
- Test the CLI and handler with isolated socket pairs and synthetic
  observations only. Include the suite in the same CI selection and run
  §20.29 checks plus Ruff. No live peers. PID 1 role integration, substantive
  per-role dependency checks, image packaging and clean-host failure
  injection are still required. Roll back client, tests and selection only.

#### 20.29.2 PF10.3 synthetic delivery exercise

Under the same §20.29 boundary and §20.3 trace, test incident delivery
without a bot, credentials, network, service, real operator or remediation.
Use the PF7.3 receipt and §20.29 findings. Risk: reporting a queued or
unrelated alert as delivered. No changes to V3.

- `tests/v4/test_synthetic_alerts.py` first, then
  `nui/sdk/synthetic_alerts.py` for the local synthetic sink. Exercise
  delivery to two distinct local recipients, explicit acknowledgement,
  deadline handling, escalation, suppression of replay and missing evidence.
  Correlate the returned receipt to the same capture and alert. Only
  redacted identities, timestamps and outcomes may leave the evaluator.
- Select the suite in the same CI lane. Reuse §20.29 coordinator paths,
  checks, reviews, lock controls and exact-head acceptance requirements.
  Roll back the scoped SDK, tests and integration records. An in-process
  exercise cannot qualify transport availability, paging, persistence,
  authorization, operator identity, alert delivery or trading activation.

#### 20.29.3 PF10.3 consumer-side interruption evidence

Under §§20.23 and 20.29 (INF-01, OBS-01, FND-020), test the case
where healthy containers cannot reach one another. A service's own
readiness does not prove the consumer path. Keep the migration's
successful exit separate from current database reachability. For the
synthetic graph require fresh local observations from every long-lived
consumer of a service_healthy dependency, and PostgreSQL access evidence
for every writer. Bind both container IDs, not only names. Missing, old,
contradictory or failed link observations deny readiness, not process
liveness. Preserve disabled authority and existing alert correlation.

- RED in `tests/v4/test_release_monitoring.py`, then extend only
  `nui/sdk/release_monitoring.py` within the existing PF10.3 selection.
  Use the same coordinator paths, reviews, regression, exact-SHA gates
  and rollback as §20.29. Compare against the pinned Compose graph.
  Synthetic data only. No collection, DB, network, Docker, credential,
  deployment or runtime action. No claim of host or transport evidence.

PF10.3 §§20.29–20.29.3 synthetic monitoring: implemented-verified at
`a946814cbf0500b8e9450d4c3b61f35ca8368f86`. Both
[push 51289272245](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51289272245)
and [pull_request 51289284225](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51289284225)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This covers the
synthetic service and dependency checks, the role-local readiness probe
and simulated delivery only. No installed probe, host or external paging
was verified. Trading, activation and release remain disabled.

### 20.38 PF10.2 synthetic online distribution

Under §§12.5–7, 20.23, 20.27 and 20.28.2–3. INF-01, REL-01,
SEC-01, FND-019/024. The full verifier inspects source context and wheels.
Do not require build materials on the deployment host. Keep the full
verification prerequisite on a separate trusted system. Do not authorize
installation, download, signing, release or use of an untrusted installer.

- First test `tests/v4/test_installer.py`, then add an explicit online
  preflight to `scripts/v4/install.sh`. Check already staged synthetic
  evidence using independent pins and the existing strict manifest,
  template, host and disabled-state guards. Retain full inspection mode.
- First test `tests/v4/test_online_bundle.py`, then build deterministic
  in-memory synthetic bytes in `scripts/v4/assemble-online-bundle.py`
  after detached and integrity verification. No archive output to disk.
  Select the new test in `.github/workflows/ci.yml`. Exercise host-side
  compatibility using synthetic fixture bytes and mocked system probes.
- Use §20.27 coordinator paths, acceptance checks and reviews. Test
  missing, extra, altered or untrusted materials. Roll back only these
  offline changes. No effect-bearing wrapper, publisher or workflow.

Synthetic online Linux amd64 profile. Exact relative file names:
release-manifest.json (canonical raw bytes), release-manifest.sig (64 raw bytes),
release-verification.pub (32 public bytes matching separate trusted key),
SHA256SUMS, and payload/ followed by precisely each of installer,
compose.release.yml, compose.pinned.yml, config.schema.json, synthetic-config.json,
migration-compatibility.json, release-notes.md and the 11 <image>.spdx.json files
for every manifest image. SHA256SUMS is sorted by relative path in ASCII order; for
every regular file except SHA256SUMS, exactly lowercase SHA256, two ASCII spaces,
relative path, LF. No unlisted paths, no host trust from bundled key, no sources,
wheels, binaries, environment, archives or directories other than payload/. Per-file
limit 1 MiB, 16 MiB aggregate file content. Only preverified stationary immutable
staging, canonical full prior PF10.1 verification and independent tag, manifest
digest, public key and fingerprint. No signing, extraction, credentials, host
actions or installation.

#### 20.38.1 PF10.2 compressed archive identity

Under §§12.5–7, 20.23 and 20.38 (INF-01, REL-01, SEC-01, FND-024),
check a received archive before any staging. The inner checksums and
manifest digest cannot attest the compressed bytes. Require the exact
named Linux amd64 RC archive, a separately trusted SHA-256 of the
previously verified gzip bytes and canonical stationary local input.
Limit compressed size to 17 MiB, allowing framing over the 16 MiB file
content bound. This extra comparison is not signature verification.

- First `tests/v4/test_installer.py` and `tests/v4/test_online_bundle.py`,
  then `scripts/v4/install.sh`. Compare exact producer output; test
  malformed names, changed bytes, aliases, special files and failure.
  Reuse existing CI selections, coordinator paths and §20.38 gates.
- No extraction, writes to host state, downloads, host probes, signature
  operations, image, installation or release actions. Trusted pin delivery,
  safe staging, detached verification and full host preflight remain
  separate requirements. Roll back only this check and its tests/docs.

### 20.45 PF10.2 offline part inventory

Under §§12.5, 12.7–8, 20.23–24 and 20.38, INF-01, REL-01, SEC-01,
FND-019/024. Online first; offline bundle before final cutover rehearsal.
An outer archive digest alone cannot detect a missing component or prove
its relationship to an architecture in an exact release candidate.

- Verification-side trial only: RED in `tests/v4/test_offline_bundle.py`,
  add `scripts/v4/verify-offline-bundle.py`; select that suite beside the
  online bundle tests in `.github/workflows/ci.yml`. Maintain plan, guide,
  memories and exact development lock. No publishing workflow.
- Use synthetic byte parts in a stationary directory. Require independent
  pins for the fully inspected synthetic RC manifest and canonical index.
  Bind all eleven Linux amd64 images to their exact repositories, index
  and platform digests. Check contiguous part01–part99 naming, exact
  inventory, lengths strictly below 1,900,000,000 bytes, per-part and
  ordered component hashes. Reject missing, ambiguous or extra evidence.
- Run focused, adjacent PF10, broad, documentation, lock and independent
  checks. Revert only these additions and corresponding pins. No real
  image bytes, OCI or zstd content validation, extraction, credential,
  signing, installation, external action or authority. Actual packaging,
  authenticated delivery and host qualification remain separate gates.

PF10.2 §§20.38, 20.38.1 and 20.45 synthetic transport: implemented-verified at
`2bdc39b23ea9eafcd0a8d55c0060cde639121255`. Both
[push 51301956777](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51301956777)
and [pull_request 51301964984](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51301964984)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This covers the
synthetic online archive, independently pinned outer identity and staged
preflight, and the offline multipart inventory only. No OCI contents,
installer execution on a target, release or deployment were qualified.

### 20.42 PF10.1 synthetic review binding

Under §§20.23–24 and §12.6 (GIT-01, SEC-01, REL-01), check offline
whether an independently pinned review record matches one exact candidate
and the designated reviewer and offline custodian. Require independently
resolved principal IDs in a common namespace and an external key fingerprint.
Deny self-review even under aliases. A name, key digest or lock-review
designation alone cannot establish independence. Do not confuse checking
these bindings with authenticating the record or granting release authority.

- RED in `tests/v4/test_release_manifest.py` for missing, mismatched or
  replayed evidence and conflicted identities. Add only a pure check to
  `scripts/v4/verify-release-manifest.py`, reusing manifest integrity.
  Existing CI selection, signature verifier, schema, installer, trust
  records and release workflows remain unchanged.
- Run manifest, adjacent PF10 and documentation suites, V4 regression
  and offline lock checks. Maintain plan, guide, memories and exact
  development pins. Revert only this check, tests and corresponding
  records. No identity lookup, key material, signing or publication.

#### 20.42.1 PF10.1 synthetic CI evidence binding

Under §§12.6, 20.23 and 20.42 (GIT-01, REL-01, SEC-01), checking the
manifest's CI URL does not demonstrate successful jobs. Separately bind
a normalized, independently pinned synthetic receipt for the existing
ordinary CI profile to the exact candidate. Require distinct push and
pull-request runs, positive attempt numbers, one matching the manifest
run and both at the platform SHA. Verify the exact five successful jobs
and selected mandatory steps, including retained evidence. Reject missing,
repeated, malformed, skipped, mixed, substituted or incomplete evidence.

- Same two implementation/test paths as §20.42, same gates and rollback.
  First RED in `tests/v4/test_release_manifest.py`. Add a pure synthetic
  check in `scripts/v4/verify-release-manifest.py`. No workflow changes.
  Strictly offline: normalized input is not a GitHub response or a
  substitute for independent exact-head queries, current attempt checks,
  governance, CI workflow review, release qualification or authentication.

PF10.1 §§20.42–20.42.1 synthetic review and CI evidence: implemented-verified at
`4b1bd46e37309cbcd49cae9a1203121a02fd4f91`. Both
[push 51314583370](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51314583370)
and [pull_request 51314595618](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51314595618)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This covers only
synthetic consistency with independent pins. No actual signature,
identity verification, publication, release or installation was qualified.

### 20.44 PF2.1 native configuration isolation

Under §§20.23 and 20.6, PF2.1 (ENG-01, EXCH-01, EXEC-01, SEC-01,
FND-017). The frozen host kept a writable strategy dictionary, shallow
copies of caller data and only a top-level credential-field check.
Post-validation drift could change a future native configuration.

- First add mutation and nested-field tests in
  `tests/v4/test_pf2_native_host.py`. Update only
  `ntv4/runtime/native_host.py`. Snapshot ordinary configuration trees,
  deny nested credential fields and ambiguous mutable input, and give
  each native config assembly an independent plain copy. Preserve disabled
  boot, native risk and the existing execution boundary.
- Run PF2, onboarding, V4 regressions, documentation, source lock and
  independent review. Maintain plan, guide, both memories and exact
  development overlay; reuse existing CI test selection. Revert only
  these edits and their pins. Configuration objects only. No node
  construction, live activation, secret retrieval, DB or venue action.
  File identity and runtime equivalence remain separate evidence.

PF2.1 §20.44 native configuration isolation: implemented-verified at
`bb7569f418ddfe13162553c63241ce0fd6fc256d`. Both
[push 51326460421](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51326460421)
and [pull_request 51326470679](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51326470679)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This covers frozen
configuration trees and detached native configuration copies only.
It does not establish credential safety for arbitrary content, file
identity, a running node or execution authority.

### 20.40 PF2.2 evidence corrections for native integration

Under §§20.3 and 20.23, DATA-01, STR-01, OBS-01 and FND-015. PF11.1
discovery showed that matching subscription IDs could conceal an
unsubscribed required stream, and a matching cursor could still fall
between valid opens. Risk: a false positive before native execution.

- Test `tests/v4/test_pf2_data_readiness.py` before modifying the pure
  evaluator `ntv4/marketdata/readiness.py`. Retain the v1 single-stream
  format and fixture. For more than one required stream, require an
  independent subscription-to-stream map at evaluation. Never infer it
  from list order or the observed evidence. Cover every stream, check
  exact associations and bind them to the decision fingerprint.
- Align fixed-duration windows to both endpoints. Require substantiated
  warm-up counts, in-window backfill opens and aligned restart boundaries.
  Do not allocate an expected history proportional to an unverified
  requested duration. Preserve the existing negative fixture reasons.
- Reuse the current PF2.2 CI selection and coordinator paths (plan,
  guide, both memories and development lock). Focused readiness, PF2,
  M2B and V4 regressions, docs, Ruff, lock, independent review and exact
  SHA acceptance apply. Roll back only these paths. No catalog or data
  acquisition, credentials, venue, database, node or live effects.
  Readiness is not authority to trade.

PF2.2 §20.40 fixed-window readiness: implemented-verified at
`237a22f24854f494d751a5135ea20451619e39ca`. Both
[push 51337353534](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51337353534)
and [pull_request 51337361088](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51337361088)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This covers offline
fixed-duration data checks and explicit subscription bindings only.
It cannot prove data provenance, enable acquisition, attest a live
subscription or authorize trading.

### 20.31 PF3.1 native-field correction discovered during PF11.1

Under §§20.8, 20.23 and the PF11 synthetic exercise, address two observed
NautilusTrader v1.224.0 mismatches (EXEC-01, POS-01, ATTR-01). Native
OrderFilled exposes trade_id, not venue_trade_id. Native Order exposes
is_reduce_only, not reduce_only. The accepted §20.8 static evidence did
not cover these concrete bindings. Risk: lost trade correlation or missing
protection classification. No new authority or producer, no database,
credentials, live orders, venue operations or strategy repository edits.

- Test first in `tests/v4/platform/test_synthetic_native_execution.py`
  with real native fills, including a partially filled IOC, and an unsubmitted
  native reduce-only order. In `tests/v4/test_pf3_execution_events.py`
  test compatibility fields, contradictions and immutable replay. Both
  suites are already selected by their respective CI lanes.
- Amend only `nui/sdk/execution_events.py` and the §20.8 contract at
  `docs/superpowers/specs/2026-12-11-v4-pf3-execution-event-journal-contract.md`.
  Preserve event.id and the existing payload vocabulary, fail closed on
  conflicting evidence, and never upgrade previously recorded events.
  A protection classification does not prove active per-position coverage.
- Same coordinator paths as §20.27. Run both tests with its pytest prefix,
  Ruff, broader regressions, lock, docs, independent reviews and exact-head
  CI. Roll back only the scoped correction, keeping all journal history.
  Stop on conflicting old fingerprints; no adoption or backfill approved.

#### 20.31.2 PF3.1 execution journal transaction boundary

§§20.8, 20.23, 20.31; EXEC-01, ATTR-01, DB-01. The pinned strategy
bridge passes a serialized autocommit connection to the journal. A
statement-only advisory lock cannot protect the later lookup and insert.
A stale transaction snapshot or multiple existing identities can also
hide a conflict. Test with simulated cursors only; no database or
strategy edits, DDL, migration, connection, production or backfill.

- First `tests/v4/test_pf3_execution_events.py`, then
  `nui/sdk/execution_events.py` and the same contract as §20.31. No
  changes to native event IDs, schema, journal payload or table. Require
  the lock, lookup and append to be one serialized transaction. Never
  claim a duplicate on ambiguous rows. Never take ownership of an
  already active transaction. Reuse the bridge cursor lock. No retry
  after uncertain commit. Run §20.31 checks, independent adversarial
  review and exact-SHA CI. Revert only scoped code, tests and records.
  Live durability and contention still require separately approved drills.

#### 20.31.3 PF3.1 execution replay identity and envelope

Under §§20.8, 20.23 and 20.31–20.31.2, EXEC-01, ATTR-01, REC-01.
Offline probes accepted unknown versions, unknown fields, whitespace
aliases and Boolean replay IDs. A conflicting payload ID was silently
replaced during journal serialization. Fail closed before persistence.
Preserve the exact v1 canonical mapping and original unversioned full
fixture shape, native UUID, fingerprints and payload layout. Never
silently upgrade unknown records or shadow envelope fields. Exact text
for replay IDs; accept the pinned native UUID type at the adapter.

Test first in `tests/v4/test_pf3_execution_events.py`. Change only
`nui/sdk/execution_events.py`, the §20.31 execution contract, that
test, plan, guide, memories and exact development pins. Rerun existing
synthetic native checks unchanged, execution/recovery regressions, docs,
lock and broad checks; independent review and exact CI at integration.
Revert only this delta and pins. No DB access, historical edits, schema
or writer change, external acquisition, strategy edit, service or venue
action. Approved; in progress.

#### 20.31.4 PF3.1 exact replay field values

Under §§20.8, 20.23 and 20.31.3, EXEC-01, ATTR-01, REC-01.
The native adapter accepts native identifier objects. Reusing that
conversion for replay permitted Boolean identities and treated whitespace
around account, strategy, instrument, order or position as identical.
This can hide conflicting provenance behind a matching fingerprint.

Within the same scope, test first in `tests/v4/test_pf3_execution_events.py`,
then tighten only the v1 mapping ingress in `nui/sdk/execution_events.py`.
Require exact canonical top-level text and nonnegative integer timestamps;
preserve explicit nulls, native adapter behavior, fixture fingerprints,
payload layout and existing transaction boundaries. No new enum semantics.
Maintain the execution journal spec, plan, guide, memories and exact pins.
Repeat native and dependency-isolated checks, broad, docs, lock, reviews
and exact CI at integration. Roll back only these changes. No connection,
schema, history, credential, live or operational action. Approved; in progress.

PF3.1 §§20.31 and 20.31.2–4 execution journal correction: implemented-verified at
`8d46b1b866432724a0220bde3fd85073c5a2dc27`. Both
[push 51348303124](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51348303124)
and [pull_request 51348316375](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51348316375)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This verifies the native
field mapping and exact replay model with simulated cursor and transaction
tests, not database concurrency, durability or runtime qualification.

### 20.59 PF3.2 — truthful offline lifecycle decisions

Under §§20.9 and 20.23, STR-02, API-01, REC-01, FND-010/018.
Static probes: a failed-persistence Resume and non-supervisor Restart
both reported entry-ready. Reconcile without evidence said verified;
Start from running targeted a stopped runner. The old fixture itself
treated a queued Restart as entry-ready. Correct that unsafe expectation
and retain all case IDs. No change to V3 commands or runtime wiring.

Only `nui/manager/commands.py`, `tests/v4/platform/test_lifecycle_commands.py`, `tests/v4/platform/test_restart_state.py`, `tests/v4/fixtures/lifecycle_command_cases.json`, `docs/superpowers/specs/2026-12-11-v4-pf3-lifecycle-command-contract.md`
plus plan, operations guide (operators must distinguish intent from
verification), memories and exact development pins. Reuse CI selection.

- RED first. Require explicit typed evidence before positive decisions,
  durable intent, supervisor ownership for process start/restart and a
  proven stop fence. Never manufacture a current reconciliation, clear a
  safety stop or report entry readiness from an intent or reconciliation.
  Bind verification to the command and independently expected generation.
- Run PF3.2, restart, supervisor, risk and broader regression, docs,
  source lock, independent review and exact-head CI. Revert only the
  scoped changes and pins. No database, credentials, Docker, process or
  venue effect. No activation, remove decision or production authority.
  Approved; in progress.

PF3.2 §20.59 lifecycle evidence correction: implemented-verified at
`6e61d7cb87a5b29912f6e54e4e68407c971c8176`. Both
[push 51362183832](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51362183832)
and [pull_request 51362196888](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51362196888)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This verifies the pure
intent and receipt checks, including claimant CAS, persistence evidence and
reconciliation identity. It proves no live supervisor, database persistence,
process transition, venue effect or deployment.

### 20.32 PF3.3 missing restart evidence correction

Under §§20.10 and 20.23 (POS-01, STR-02, REC-01, FND-018), follow up
the missing-evidence discovery during PF11 preparation. A partial
snapshot could be treated as proof of no exposure, or an uncertain
command hidden behind a zero count. Critical unsafe re-entry risk.

- In `tests/v4/platform/test_restart_state.py`, reproduce incomplete,
  malformed and contradictory evidence first. Keep explicit empty
  inventories supported. Test both restart and resume.
- Change only the pure PF3.3 evidence and restart assessment in
  `nui/manager/order_reconciler.py` and `nui/manager/commands.py`.
  Require complete typed inventories, unique native identities, status,
  generation and consistent pending/uncertain evidence; never grant
  entries on missing proof. Preserve persisted stops, per-leg protection,
  supervisor ownership, and the existing positive nine-phase fixture.
- Maintain `docs/superpowers/specs/2026-12-12-v4-pf3-native-state-restart-contract.md`
  and §20.27 coordinator paths. Already selected by governance CI.
  Run focused restart and risk, PF6, documentation, lock, broader tests,
  reviews and exact-head CI. Roll back only the scoped files, keeping
  entries disabled if evidence cannot be proved. No V3 runtime change,
  DB, service, actual restart, credentials, venue action or release.

#### 20.32.1 PF3.3 native restart and lifecycle consistency

Under §§20.10, 20.23, 20.32, 20.59; POS-01, STR-02, REC-01,
FND-018. Review found conflicting stop observations. With explicit false
stop flags and valid native evidence, both actions queued and reported
entry-ready for all six states including KILLED and REDUCING. The prior
fixture and spec incorrectly equated a queued intent with readiness.

Only `nui/manager/commands.py`, `tests/v4/platform/test_restart_state.py`, `tests/v4/fixtures/native_state_restart_cases.json`, `docs/superpowers/specs/2026-12-12-v4-pf3-native-state-restart-contract.md`,
plan, guide, memories and development pins. Test first across the action
and observation matrix. Require compatible source states, preserve
persisted fences, protection and all nine positive phase cases. Native
evidence may qualify preservation, never grant entry. Strengthen negative
tests to reject a queued result even with entry disabled. Existing CI,
independent review, isolated regression, docs, lock and exact CI at
integration. Revert only these deltas and pins. No runtime, credentials,
DB, venue or process changes. Approved; in progress.

PF3.3 §§20.32 and 20.32.1 native restart correction: implemented-verified at
`4473f251dd98c73a8a625c073a772a7d926648a4`. Both
[push 51376753514](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51376753514)
and [pull_request 51376771149](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51376771149)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This verifies the pure
restart and preservation checks, including explicit inventories, protective
leg coverage and stop latches. A queued intent does not grant entry.
No native process, live protection or database persistence is qualified.

#### 20.32.2 PF3.3 — unresolved protection during restart and resume

Under §§20.10, 20.23, 20.32–20.32.1 and 20.46.1; POS-01, STR-02,
REC-01, RISK-01, FND-018. A pending native stop could disappear from
the active-link comparison, allowing a queued restart even when flat
or when a different stop covered the leg. Risk: unresolved venue state
survives an apparent preservation decision.

- [x] Reproduce both actions in `tests/v4/platform/test_restart_state.py`.
  Reject PENDING protection in the pure native restart evaluator in
  `nui/manager/commands.py` without changing earlier denials, order phases,
  empty cuts or settled replacement history. Clarify
  `docs/superpowers/specs/2026-12-12-v4-pf3-native-state-restart-contract.md`,
  operator guide, memories and matching development pins. Existing CI.
- [x] Independent review, isolated regression, restart, lifecycle, risk,
  reconciliation, documentation, Ruff, lock, diff and exact-head CI.
  Commands in SESSION_MEMORY. Preserve §20.103 on integration. Revert
  only this correction, its tests, records and pins. Implemented-verified.
  No actual restart, order action, strategy, DB or runtime effects.

### 20.46 PF4.2 strict static stop evidence

Within §§20.23 and PF4.2 (RISK-01, POS-01, REC-01), correct coercion
at the pure control boundary. A truthy non-Boolean can resemble reset
or supervisor authority, and converting floats to text can conceal lost
precision. An ACTIVE snapshot cannot override observed or desired stops.
Do not infer valid protection from duplicated or empty leg identity.

- Test first in `tests/v4/test_pf4_risk_stops.py`. Limit code to
  `nui/manager/commands.py:evaluate_risk_stop_control` and necessary
  imports. Clarify
  `docs/superpowers/specs/2026-12-15-v4-pf4-risk-stop-protection-contract.md`.
  Keep the existing fixture, CI selection, native execution authority and
  reduction/protection semantics. Maintain coordinator plan, guide,
  memories and development pins.
- Run PF4.2, adjacent lifecycle, restart, risk and supervisor suites, broad
  regression and documentation/lock checks. Independent review and exact
  CI required. Revert only the scoped delta and matching pins; leave every
  stop and latch intact. No reset, persistence, route, DB, dispatch, actual
  command or venue access.

#### 20.46.1 PF4.2 terminal-protection evidence origin

Under §§20.12, 20.23, 20.32, 20.46 (POS-01, RISK-01, REC-01),
a valid leg plus a stray active stop, a closed position, a coerced
identifier or generation, and Unicode-confusable status could produce
a positive protection decision. Risk: false assurance during a stop.

Test first in `tests/v4/test_pf4_risk_stops.py`. Restrict production
edits to the pure `evaluate_native_protection_coverage` helper in
`nui/manager/order_reconciler.py` and exact evidence text in
`nui/manager/commands.py:evaluate_risk_stop_control`. Reuse PF3.3
inventory validation. Keep exact text reconciliation generations and
positive integer stop generations distinct from arbitrary coercion.
Only attest an explicit, nonempty open-leg inventory covered exactly
by current native protection. Allow distinct stops on the same leg.
Clarify `docs/superpowers/specs/2026-12-15-v4-pf4-risk-stop-protection-contract.md`
and operator guide because this narrows accepted inputs. Same plan,
memory, pin, regression, review, exact CI and rollback rules as §20.46.
No state change, venue action, calculation, route or service.
Implemented-verified in the offline scope below.

PF4.2 §§20.46 and 20.46.1 risk stop correction: implemented-verified at
`ea2552e7df1db36d4b10a3b90caabad1844876b7`. Both
[push 51388012100](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51388012100)
and [pull_request 51388024342](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51388024342)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This verifies the pure
stop, latch, reset and native protection checks, including evidence for
each open leg. A reset request never clears a latch. No actual stop
persistence, process control, order protection or trading is qualified.

### 20.47 PF4.1/PF5.3 exact LiveNode identity

Under §§20.23, PF4.1 and PF5.3 (RISK-01, ACCT-01, EXEC-01, SEC-01),
align the static admission tuple with PF1.2. LiveNode and deployment
are distinct. A lease and deployment digest cannot substitute for the
missing node ID. An old proof must not follow another node or epoch.

- RED in `tests/v4/test_pf4_risk_admission.py` and
  `tests/v4/test_pf5_financial_admission.py`. Update the versioned
  request in `tests/v4/fixtures/risk_admission_cases.json` and require
  one exact identity in the proof and all request contexts through
  `ntv4/risk_admission.py`. Reject old requests and proofs; no inference,
  fallback or change to the calculator or native runtime. The static
  financial case operations are unchanged.
- Update `docs/superpowers/specs/2026-12-15-v4-pf4-account-admission-contract.md`
  and `docs/superpowers/specs/2026-12-16-v4-pf5-financial-admission-contract.md`,
  plan, guide, memories and exact development lock. Existing CI selection.
  Run PF1.2, PF2.1, PF4/PF5, V4, docs and lock checks; independent review.
  Roll back these changes together with admission disabled. No leases,
  signed evidence, credential access, real account, order or database action.

### 20.48 PF5.3 projection consistency

Under §§7.2, 20.23 and 20.47 (ACCT-02, RISK-01, FND-008), a
projection cannot omit or double the loss haircut, credit an unrealized
gain, claim negative used margin or supply non-calculator decimal text.
Compare existing proof values only. Do not compute capital, collateral,
PnL or a gross limit, infer missing facts or change the PF5.2 output.

- RED in `tests/v4/test_pf5_financial_admission.py`. Narrow
  `ntv4/risk_admission.py` and clarify
  `docs/superpowers/specs/2026-12-16-v4-pf5-financial-admission-contract.md`.
  Keep the same proof shape and existing CI selection. Maintain plan,
  operations guide, memories and matching development pins.
- Run PF4 admission, PF5 calculator and admission, broader regression,
  docs, lock and independent reviews. Revert only this change and its
  pins; keep entry disabled. No authentication, signing, DB, dispatch,
  venue, installation or deployment. No synthetic funding for Spot.

### 20.50 PF4.1/PF5.3 exact expiry boundary

Under §20.23 (ACCT-02, RISK-01), follow the approved signed account
evidence stale-at-30-seconds target. Deny at equality, not one tick
afterwards. Keep lease expiry, clock direction, authority and existing
reason codes unchanged. The calculator's independent check at the cut
does not replace checking evidence age at admission.

- RED first in `tests/v4/test_pf5_financial_admission.py` through both
  gates; restrict the correction to `ntv4/risk_admission.py` and
  `docs/superpowers/specs/2026-12-15-v4-pf4-account-admission-contract.md`.
  Keep existing selection, maintain plan, guide, memories and exact
  development lock. Use the §20.47 reviews and regression gates.
  Revert this delta with runtime disabled. No authority or lease change.

### 20.55 PF4.1/PF5.3 product-bound financial lineage

Under §§20.23, 20.47–48 and 20.50, ACCT-01/02, EXCH-01, EXEC-01,
RISK-01, FND-008. A signal can relabel every instrument in an otherwise
consistent chain. A funding-bearing proof even passes for NETTING.
Risk: false authorization on the wrong product. This correction applies
only to offline, hypothetical evidence; preserve disabled runtime.

- [x] First test the three inconsistent combinations and a coherent
  instrument substitution. Extend the same six paths as §20.47 and
  coordinator records only. Retain the existing futures fixture. Bind
  independently supplied product and instrument in financial evidence
  to the approved launch modes, and the exact proof instrument to that
  evidence. Reject legacy and ambiguous inputs. Require fill, fee and
  order-independent funding in the USDT perpetual proof. Cash Spot
  requires fill and fee, zero margin, and no funding. No invented events.
- [x] Test both modes, negative/replay cases, prior precedence and
  non-dispatch. Run the §20.47 local gates, independent review and exact
  CI at integration. Revert only this delta and development pins. No
  product discovery, real signature or account check, credentials, live
  client, order, lease, DB, strategy port, admission activation or grant.

### 20.69 PF4.1/PF5.3 common admission reference integrity

§§20.23, 20.47, 20.55, 20.58; RISK-01, EXEC-01, ACCT-01, SEC-01,
FND-008. Matching copies of invalid identities previously passed both
structural and calculator-bound examples. A null Git object cannot
identify source. Reject all-zero placeholder digests and non-printable
text, including embedded controls, format characters and lone surrogates.
Keep printable identifiers exact, never normalize or infer authenticity.
Risk: unreliable command attribution or unusable proof.

Only `tests/v4/test_pf5_financial_admission.py` first (exercise both
admission gates), `ntv4/risk_admission.py` shared text and reference
validators, `docs/superpowers/specs/2026-12-15-v4-pf4-account-admission-contract.md`
and `docs/superpowers/specs/2026-12-16-v4-pf5-financial-admission-contract.md`,
plan, operations guide, memories and development pins. Retain request
shapes, reason codes, product rules, disabled defaults, existing CI and
no venue dispatch. Regress PF4, PF5, authority, broad, docs, lock,
independent review and exact-head CI at integration. Roll back scoped
changes and pins only; leave admission off. No accounts, secrets, venue,
network acquisition, DB, release or production actions. Implemented-verified.

#### 20.69.1 PF5.3 distinct position event evidence

§§20.23 and 20.69, POS-01, RISK-01, ACCT-01, FND-008. The position
could reuse an upstream event identity in both product profiles and
still be admitted in the offline fixture. Risk: false lineage proof.
Test first in `tests/v4/test_pf5_financial_admission.py`, then guard
`ntv4/risk_admission.py` and clarify
`docs/superpowers/specs/2026-12-16-v4-pf5-financial-admission-contract.md`.
Require distinct event_identity values for signal, intent, order and
position. Preserve separate economic, journal and native ID namespaces,
denial precedence and the existing contract versions. Include leading
zero and malformed-proof controls. Same coordinator paths, checks,
review, CI and rollback as §20.69. No runtime effect. Implemented-verified.

PF4.1/PF5.3 §§20.47–48, 50, 55, 69 and 69.1 structural admission correction: implemented-verified at
`d471a11a79b27c3095d862b9c33eaadf56f80deb`. Both
[push 51402449829](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51402449829)
and [pull_request 51402463148](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51402463148)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This verifies the
static v3 request and proof, evidence age, product/mode and loss consistency,
reference integrity and distinct position events. It does not verify a
signature, calculator provenance, an active lease or runtime admission.
Follow-up probes found that matching identity copies could still pair
S11 with futures or S2/S7 with either product. These receipts do not
cover launch-roster enforcement. Keep activation blocked.

### 20.72 PF5.1 context-independent economic roots

Under §§20.13, 20.23 (ACCT-01/02, ATTR-01, RECON-01), synthetic
cancellation at default precision returned 0.10 rather than 0.01.
Unary negation rejected the true inverse and accepted a rounded one.
Ambient rounding also affects the two-leg transfer check. Critical false
balance risk. Only the three pure PF5.1 checks, no existing writer call.

- RED first in `tests/v4/test_pf5_financial_journal.py`. Check exact
  totals, transfers and corrections under small precision and traps,
  preserving known zero, unknown and the caller's context. Only change
  PF5.1 aggregation and inverse comparisons (plus needed imports) in
  `ops/accounting-coordinator/ledger.py`. No other ledger or writer change.
- Update `docs/superpowers/specs/2026-12-16-v4-pf5-financial-journal-contract.md`,
  plan, both memories and matching development pins. Per §20.13 only
  the single Task 4.7 ledger input digest in
  `scripts/test-accounting-release.sh` must follow the exact reviewed file.
  Prove stale and current pins with the existing list-only unit assertion.
  No other script delta. No operational guide/CI selection change.
- Focused and related static tests, documentation, broad regression, lock,
  independent review and exact CI at integration. Revert only those deltas
  and matching pins; hold on unreliable evidence. No database, Docker,
  image, deployment, credentials, exchange or actual release action.
  Implemented-verified.

PF5.1 §20.72 journal arithmetic correction: implemented-verified at
`e868c388dc0f279a0d5137026e2170bef2b0bea8`. Both
[push 51413953423](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51413953423)
and [pull_request 51413963745](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51413963745)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This verifies exact
synthetic journal sums and sign inversions under restrictive Decimal
contexts. The single Task 4.7 ledger input digest follows the reviewed
bytes. No writer, database, actual financial reconciliation or runtime
accounting is qualified.

### 20.49 PF5.2 exact as-of and position inventory

Under §§7.2 and 20.23 (ACCT-02, ATTR-01, RISK-01, FND-008), prevent
a complete projection using an impossible cut, stale balances or repeated
native positions. Preserve the single PF5.2 calculator, versioned payload,
formulas and journal-event replay semantics. This is a validation correction
to the pre-release calculator, not a new method or financial authority.

- RED first in `tests/v4/test_pf5_pnl_calculator.py`, then correct
  `nui/sdk/pnl_calculator.py`. Reject future journal events and repeated
  position IDs, including identical rows. Native IDs distinguish hedge
  legs, not the symbol alone. Mark future capital unknown and age at
  least 30 seconds stale independently of the market mark age setting.
  Do not propagate such balances to leverage, return or drawdown.
- Update `docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md`,
  plan, guide, memories, matching development pins. Existing selection.
  Test known, unknown and stale evidence, API/export agreement, repeated
  and distinct identities, PF4/5, broad regression, docs and lock.
  Independent review and exact CI required. Revert only these changes
  and pins; keep runtime admission disabled. No journal writes, signing,
  credentials, DB, venue, host or deployment action.

#### 20.49.1 PF5.2 unsupported flow evidence

Same §20.49 paths and gates. Independent review identified unsupported
performance on suspense transfers. Under §§7.2 and 7.6, suppress return and
all drawdown fields when the selected journal has a capital transfer but
no classified, paired and marked flow-boundary evidence. The current
JournalFact has no such fields. Attribution alone cannot determine
whether a transfer is internal. Also suppress performance on unresolved
or unvalued opening allocations. Keep independent trading PnL separate
and do not infer flows from deposits, balances or matching amounts. No
change to method or authority. Segmented performance remains outstanding.

### 20.51 PF5.2 segmented marked-equity method

Under §§7.2, 7.5–6, 20.23 and 20.49 (ACCT-02, RISK-01), implement
the worked deposit, withdrawal and loss examples in the same calculator.
Test first in `tests/v4/test_pf5_pnl_calculator.py`; only
`nui/sdk/pnl_calculator.py` and
`docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md`
plus plan, guide, memories and matching development pins. Existing
selection. No new API method, legacy formula replacement or UI work.

- Pure offline method, separate version. Require a trusted scope, epoch,
  reference balance, generation, watermark, expected ordered cut IDs,
  clock and complete mark/flow coverage. Only upstream-classified and
  valued USDT flows; a confirmed in-scope match is a zero-flow mark.
  Never infer matching from amounts, timestamps or attribution. Require
  exact pre/post identity, every marked peak and the terminal mark.
  Reject ambiguous chronology, duplicate, mixed or stale evidence. No
  percentage recovery after a proven loss; bad evidence is not a breach.
- Synthetic profile only: up to 128 ordered observations. Strictly
  increasing millisecond cuts. Decimal inputs representable in
  NUMERIC(38,18); retain exact ratios until a single half-even rounding
  at 18 places for each reported scalar. No rounding policy for live
  evidence or implicit support for gaps, overlapping or longer histories.
- Run plan examples and adversarial precision/replay/coverage tests,
  PF4–5, broad, documentation and development lock gates. Independent
  review and exact-head CI. Roll back method, tests, docs and pins only;
  leave unsupported flows unavailable. No signing, DB, live data,
  credential, activation, release, host or venue actions.

### 20.56 V4-PF5.2 — deterministic monetary arithmetic (§20.23, static only)

ACCT-01/ACCT-02, RISK-01, DOC-01. Follow §§20.49–20.49.1 and 20.51.
The ordinary report silently rounded a NUMERIC(38,18) realized loss under
the default Decimal context and changed again at precision 3 while COMPLETE.
Isolate monetary sums, valuation products and drawdowns from mutable caller
and default contexts. Reject inexact money; pin final ratio rounding without
altering report schema, leverage policy, segmented performance or authority.
Owned: `nui/sdk/pnl_calculator.py`, `tests/v4/test_pf5_pnl_calculator.py`,
`docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md`, plan, guide, both memories and affected fleet
pins only. Require calculator pytest (monetary_context then full file),
related static PF4/PF5, docs, lock, broad regression, independent review
and exact-SHA CI. Rollback only this correction, its tests, docs and pins;
no persisted data or runtime effect. Implemented-verified.

### 20.57 PF5.2 — values for PF5.3 comparisons

Under §§7.2, 20.23, 20.48 and 20.56 (ACCT-02, ATTR-01, RISK-01,
FND-008), PF5.3 checks a loss value that ordinary v1 reports do not
supply. Risk: credit gains, independently haircut legs or lose precision.
Keep the existing report and export unchanged. Add a pure six-value view
on one canonical calculation, with strategy and cut metadata. For this
bounded example require supplied journal and marked inventory for the
expected strategy. Only COMPLETE, known evidence; no mixed generations,
stale values, fabricated zero position, identity inference or double haircut.
Compare aggregate U to zero. No source-ID synthesis, signature, admission
decision, API route, storage, live client, credential or activation.

Test first in `tests/v4/test_pf5_pnl_calculator.py`. Only change
`nui/sdk/pnl_calculator.py`, the PF5.2 calculator spec in §20.56,
that test and the same coordinator paths and development pins. Run
focused, calculator, adjacent, docs, lock and broad tests; independent
review and exact CI at integration. Roll back only this view, tests,
docs and pins. Keep runtime entry disabled. Implemented-verified.

### 20.74 PF5.2 replay-stable decimal text

§§7.2, 20.23, 20.56–58, ACCT-01/02, ATTR-01, API-01, RISK-01.
Replaying the same fact with an equivalent Decimal scale changed the
text of known API and CSV metrics according to arrival order. This can
also break exact admission comparisons. PF5.1 treats these amounts as
the same economic content. Do not count them twice or recalculate PnL.

Test first in `tests/v4/test_pf5_pnl_calculator.py`. Resolve scale ties
only in `nui/sdk/pnl_calculator.py` for otherwise identical replays.
Keep the least fractional scale supplied, preserve single observations
and reject actual conflicts. No rounding, new method, change to valid
single-cut output, authority or schema. Update
`docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md`,
plan, guide, memories and scoped development pins. Reuse CI selection.
Check replay permutations, cancellation, API/export, admission values,
PF4/5, broad regression, docs, lock, independent review and exact-head
CI on integration. Roll back just these deltas and pins. No DB, service,
venue, network, deployment or live admission. Implemented-verified.

#### 20.74.1 PF5.2 replay of equivalent-looking evidence tokens

Same authority, path set, checks and rollback as §20.74. A review found
that a string enum equal to a plain currency or attribution value
failed exact token validation alone but could be hidden by replay.
Distinguish these types in identity conflict checks before resolving
scale. Preserve single-record validation. Cover equal and mixed scales
in both orders, plus mixed signed zero. No other changes to the contract.

### 20.77 PF5.2 exact calculator evidence records

Under §§20.23, 20.49, 20.57–58 (ACCT-01/02, ATTR-01, API-01, RISK-01,
FND-008), a substitute object without source identity or payload hash
could yield COMPLETE and match a PF5.3 projection. Mutable inventories
also passed the ordinary report. Risk: false evidence of completeness.

Test first in `tests/v4/test_pf5_pnl_calculator.py`. At the common pure
calculation boundary in `nui/sdk/pnl_calculator.py`, require the declared
immutable request, inventories and row types including nested capital,
valuation and conversion. Distinguish invalid input types from legitimately
absent observations. Preserve known and unknown results, exact values,
versions and disabled activation. No new source or trust authority.
Update `docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md`,
plan, guide, memories and development pins only. Keep CI selection. Check
calculator, API/export, PF4/5, synthetic integration, docs, broad regression,
lock, independent review and exact CI at integration. Roll back these
changes and pins, retaining the admission hold. No DB, service, trading,
signing, image, deployment or credential actions. Implemented-verified.

### 20.78 PF5.2 contemporaneous replay peaks

Under §§7.6, 20.23, 20.49, 20.51 and 20.56 (ACCT-02, RISK-01,
API-01, FND-008), the ordinary event replay divided its worst loss
by the final peak and omitted terminal unrealized losses from both
maxima. Example: 100 → 50 → 200 reported −25%, not −50%. Ordinary
replay is a diagnostic and cannot prove complete marked performance.

Test first in `tests/v4/test_pf5_pnl_calculator.py`. Compare worst amount
and percentage independently at each applicable peak, including the
terminal net mark, in `nui/sdk/pnl_calculator.py`. Keep exact comparison,
the v1 final rounding boundary and existing positive controls. Do not
alter segmented performance. Update only the existing PF5.2 contract
`docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md`,
plan, guide, memories and development pins. No extra CI selection.
Run focused, API/CSV, PF4/5, core, docs, lock, broad regression, independent
review and exact CI at integration. Revert only the scoped deltas and
pins. No real inputs, writer, credential, DB, deployment or runtime action.
No signed breach or replacement epoch inferred from an ordinary replay.
Implemented-verified.

#### 20.78.1 PF5.2 percentage recovery hold

Same scope, evidence and rollback as §20.78. §7.6 prohibits a return
to percentage performance after zero or negative equity in an epoch.
A nonpositive opening, intermediate replay or terminal mark blocks
return and drawdown percentages. Require INCOMPLETE and preserve
independent known PnL. Do not infer an authenticated capital-loss breach
from these diagnostic observations. The existing arithmetic stress test
must continue to prove exact money under loss, not percentage eligibility.
Amount presentation after crossing remains a separate user decision.

PF5.2 §§20.49, 20.49.1, 20.51, 20.56–57, 20.74, 20.74.1, 20.77, 20.78 and 20.78.1 calculator: implemented-verified at
`990ea51615439a04aa578b80b2365df101372d9a`. Both
[push 51427362266](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51427362266)
and [pull_request 51427373651](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51427373651)
completed successfully at that head. All five jobs passed on both events:
Classify baseline v2 CI route, Lint scripts + compose, Migration test suite,
m2b-fixture-contract and Accounting release contract. This verifies exact
offline calculator values, marked equity, typed observations, replay
ordering and percentage holds. It does not qualify source completeness,
post-loss display policy, a live balance or operational admission.

### 20.58 PF5.3 — calculator cross-check on synthetic filled-order evidence

Under §§20.15, 20.23, 20.55 and 20.57, ACCT-02, ATTR-01, RISK-01,
FND-008. A structurally coherent proof can substitute plausible values.
For the offline single-position example add an explicit stricter check
using a trusted, independently supplied PF5.2 input cut and its account,
epoch and journal-root context. Require PF4 and structural proof first.
Bind exact native instrument and position, strategy, generation, watermark,
time without truncation, event/fact membership and all six values. Fail
closed on unavailable, stale, inconsistent or inexact calculator results.
Structural checks alone never establish calculator provenance. No change
to the existing fixture format, default disabled state or live caller.
No signing, import-layout decision, runtime packaging or authority.

Only `tests/v4/test_pf5_financial_admission.py` (RED first),
`ntv4/risk_admission.py`, `docs/superpowers/specs/2026-12-16-v4-pf5-financial-admission-contract.md`,
plan, guide, memories and matching development pins. Run PF4/5, docs,
lock and broader gates, independent review and exact CI at integration.
Rollback only the added offline check, tests, docs and pins. Keep entry
unavailable. Implemented-verified.

### 20.82 PF4.1/PF5.3 exact launch strategy binding

Under §§20.23, 20.11, 20.15 and 20.55, PF1.2, EXCH-01, EXEC-01,
RISK-01, SEC-01 and FND-008. Coherently substituting a strategy in all
copies of a valid identity and synthetic financial proof admitted every
one of 18 strategy/product combinations, including S11 on futures and
excluded S2/S7 on either product. No dispatch occurred.

- First test every PF1.2 launch pair in both modes, excluded and
  unrecognized IDs, typed denial and non-dispatch in
  `tests/v4/test_pf5_financial_admission.py`. Keep product-only tests
  sensitive to incorrect instruments independently of strategy denial.
- Enforce the exact PF1.2 roster in the existing offline launch product
  check in `ntv4/risk_admission.py`. Never change the generic host,
  infer the account, introduce a test exception or enable operation.
  Update only the PF4.1 and PF5.3 specifications, plan, guide,
  memories and scoped development hashes. Reuse existing CI selectors.
- Run both admission suites, PF1.2, related lifecycle, controls, broad
  regression, lock, docs, independent reviews and exact CI at integration.
  Roll back only this check, test, documentation and development pins.
  No strategy port or qualification, real identity, signature, DB,
  lease operation, key, order, venue, deployment or runtime effect.
  Implemented-verified.

PF4.1/PF5.3 §§20.58, 20.69.1 and 20.82: implemented-verified at
`1f8f9e2643980b1c2e295a7055f8a9276fda8316`. Both
[push 51440639630](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51440639630)
and [pull_request 51440651598](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51440651598)
completed successfully on attempt 1 at that head. Each passed all 16
selected steps across five jobs: Classify baseline v2 CI route,
Lint scripts + compose, Migration test suite, m2b-fixture-contract and
Accounting release contract. Offline only: bind launch strategy and
product to PF1.2 and cross-check six calculator values for one marked
USDT perpetual position against independently supplied account context.
No signed proof, Spot qualification, dispatch or activation.

### 20.61 PF6.1 — exact native reconciliation observations

Under §§20.16 and 20.23; RECON-01, ACCT-01, EXCH-01, POS-01.
Eight probes attested malformed contexts, identities, stale/uncertain
evidence or flags. An identical replay appeared twice in the supposedly
deduplicated output. Page gaps also expanded an untrusted page count.

- First `tests/v4/test_pf6_reconciliation.py`, then only the pure PF6.1
  evaluator in `nui/manager/order_reconciler.py` and its contract
  `docs/superpowers/specs/2026-12-17-v4-pf6-reconciliation-contract.md`;
  plan, guide, memories and exact development pins. Existing CI selection.
- Require exact identity, compatible native modes and typed evidence.
  Reject stale or unknown scope; preserve explicit stream subsets as
  subset evidence only. Deduplicate identical rows without hiding
  conflicts. Snapshot nested data and bind ordered page indexes to
  watermarks. Bound gap diagnostics without attesting missing pages.
- Run focused, restart/recovery, PF11 synthetic, broad, docs, lock,
  independent review and exact CI at integration. Revert only this delta.
  No V3 behavior, reconciliation action, venue access, recovery dispatch,
  database, deployment, cancellation or execution authority. Implemented-verified.

### 20.88 PF6.1 manual and external observation context

Under §§9.3, 20.16, 20.23 and 20.61; RECON-01, ACCT-01, EXCH-01,
POS-01. Eight contradictory activity observations still produced a
complete reconciliation in isolated probes. Apply the same optional
top-level context checks to manual and external observations as to
stream records. Preserve the observations, history and page diagnostics.

- First `tests/v4/test_pf6_reconciliation.py`, then only the pure
  evaluator in `nui/manager/order_reconciler.py` and
  `docs/superpowers/specs/2026-12-17-v4-pf6-reconciliation-contract.md`,
  plan, guide, memories and scoped development hashes. Reuse CI selection.
- Require unknown for explicitly wrong, padded, invalid or null account
  UID, mode, authority or generation. Preserve omitted fields, exact
  context, nested metadata and successive observations. No new rules
  for history, duplicate activity or actor identity. Run focused, related,
  synthetic compatibility, docs, lock, broad, independent review and
  exact CI at integration. Rollback only these changes and pins. No V3
  behavior change, real reconciliation, DB, strategy, credential, service,
  venue, deployment, cancellation or execution. Implemented-verified.

#### 20.88.1 PF6.1 retention under partial observation

Same RECON-01 paths, controls, tests and rollback as §§20.61 and 20.88.
Malformed pagination for a requested stream cannot supply coverage or
watermarks. Still examine context and staleness, and retain valid record
observations and conflicts. An interrupted observation iterator invalidates
the cut without discarding the prefix already consumed. Neither case is
authority to act. Implemented-verified.

PF6.1 §§20.61, 20.88 and 20.88.1: implemented-verified at
`e6166aa163d02389861f7034904b55f745426cf0`. Both
[push 51486001310](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51486001310)
and [pull_request 51486006803](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51486006803)
completed successfully on attempt 1 at that head. Each passed all 16
selected steps across five jobs: Classify baseline v2 CI route,
Lint scripts + compose, Migration test suite, m2b-fixture-contract and
Accounting release contract. Offline only: bind observations to the
same account and generation, check ordered page coverage and retain
observed evidence even on malformed or interrupted input. No live
reconciliation, cancellation, recovery dispatch or trading authority.

### 20.62 PF6.2 — truthful recovery readiness

Under §§20.17 and 20.23, REC-01, RECON-01, EXCH-01. A matched
unknown mode and a source with embedded NUL both passed dispatch
checks. Malformed action and outcome raised instead of denying.
Missing operation IDs across every binding, missing persisted intent,
stale CAS and uncertainty could still return restart_safe true.

- First `tests/v4/test_pf6_recovery.py`, then only the pure
  evaluate_recovery_episode in `nui/manager/recovery_ops.py` and
  `docs/superpowers/specs/2026-12-21-v4-pf6-recovery-contract.md`;
  coordinator plan, guide, memories and exact development lock entries.
- Require supported modes, printable identities, typed selectors,
  valid declared postconditions and unambiguous recovery evidence.
  No affirmative restart evidence for uncertain or denied episodes.
  No new policy or action. Preserve valid v1 outcomes and retry rules.
- Focused and dependency-light recovery, adjacent and broad regression,
  docs, pins, review and exact CI on integration. Roll back only this
  delta. No effect on V3, runtime, venue, lease, DB or actual recovery.
  Implemented-verified.

#### 20.62.1 PF6.2 contradictory record identities

Same scope, tests, risk and rollback as §20.62. Required pair checks
alone ignored explicit account and operation contradictions in supplied
evidence. Fail closed on any conflicting v1 identity on a named evidence
record or policy.identity. Do not require new fields, interpret arbitrary
metadata as bindings or grant dispatch authority. Implemented-verified.

PF6.2 §§20.62 and 20.62.1: implemented-verified at
`e9f58d158c5288506ec3baa5bae22898124344e5`. Both
[push 51496176004](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51496176004)
and [pull_request 51496181576](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51496181576)
completed successfully on attempt 1 at that head. Each passed all 16
selected steps across five jobs: Classify baseline v2 CI route,
Lint scripts + compose, Migration test suite, m2b-fixture-contract and
Accounting release contract. Offline only: conflicting evidence, missing
intent, stale claims and uncertain outcomes cannot establish recovery
readiness. No live recovery, database, lease, dispatch or trading authority.

### 20.34 PF6.3 recovery proof and resume freshness

Under §§20.18, 20.23 and PF11.1 exercise (REC-01, STR-02, OBS-01),
correct false READY after unknown protection, non-boolean uncertainty or
a stale approval. Critical restart risk. First add negative and positive
cases in `tests/v4/test_pf6_recovery_adversarial.py`. Only the pure
`evaluate_recovery_replay` in `nui/manager/recovery_ops.py` may change.
Require explicit approval after the latest valid reconciliation; do not
carry approval across any new state-changing evidence. Fail closed on
unproved protection and malformed control fields. Preserve existing
duplicate suppression and no runtime, automatic or venue actions.

Maintain `docs/superpowers/specs/2026-12-21-v4-pf6-recovery-adversarial-contract.md`
and §20.27 coordinator paths. Existing governance selection suffices.
Run focused replay, PF6, broader V4, docs, lock, reviews and exact-head
CI; revert only scoped bytes and leave the consumer disabled. No live
recovery, Docker, service, credentials, exchange or DB access.

### 20.65 PF6.3 — bind recovery replay to one context

Under §§20.18, 20.23, 20.34 and 20.62, REC-01, EXEC-01, STR-02,
RECON-01. An explicitly different account on a reconciliation, owner
on an approval, unknown mode or nonprintable identity could produce
READY. A sparse sequence also expanded every absent index.

- First `tests/v4/test_pf6_recovery_adversarial.py`, then only
  evaluate_recovery_replay in `nui/manager/recovery_ops.py` and
  `docs/superpowers/specs/2026-12-21-v4-pf6-recovery-adversarial-contract.md`.
  Coordinator plan, guide, memories and exact development hashes.
- Require supported mode and printable identity. Bind any explicit
  replay identity on events to its enclosing observation. Check
  sequence continuity from 1 without allocating absent indexes. All
  13 existing fixtures start at 1; v1 has no trusted prefix cursor. Preserve
  v1 projections and duplicate semantics for valid evidence.
- Run RED first, focused replay with and without optional dependencies,
  adjacent, core, docs, lock, broad, independent review and exact CI
  on integration. Revert these deltas only. No V3 behavior change,
  live resume, venue, DB, service, mutating command or real authority.
  Implemented-verified.

### 20.79 PF6.3 causal dispatch evidence

§§20.18, 20.23, 20.34, 20.62 and 20.65; REC-01, EXEC-01, STR-02,
OBS-01. A complete, ordered v1 history could claim persistence with
no preceding command intent, or show two distinct dispatch attempts,
yet converge after reconciliation and operator approval. Critical risk:
false readiness despite an unbound or repeated dispatch.

Test first in `tests/v4/test_pf6_recovery_adversarial.py`. Limit the
correction to `evaluate_recovery_replay` in `nui/manager/recovery_ops.py`,
the existing `docs/superpowers/specs/2026-12-21-v4-pf6-recovery-adversarial-contract.md`,
plan, guide, memories and exact development pins. Preserve identical
redelivery suppression, observation-only histories, stopped outcomes,
and the absence of automatic or real effects. No contract for executing
a retry. Run PF6.3, adjacent recovery and core suites, documentation,
lock and broad regression, independent review and exact CI at integration.
Roll back only these deltas and pins; remain stopped on ambiguity. No
writer, database, credential, exchange, process control or deployment.
Implemented-verified.

#### 20.79.1 PF6.3 monotonic command observations

Same paths, tests, review and rollback as §20.79. Apply the §7.8
monotonicity rule after duplicate suppression. Repeated identical
command content within intent, or repeated persistence within that
phase, does not move the operation backwards. Reject an intent after
persistence or either phase after dispatch. Distinct attempts are
observations, not proven suppression. V1 supplies no retry proof.

#### 20.79.2 PF6.3 repeated venue acknowledgements

REC-01, EXEC-01. Same scope, isolation, review and rollback as §20.79.
Differing acknowledgement content must not be suppressed as redelivery.
Test distinct event identities, nested values, conflicts and malformed
evidence before changing the evaluator. Implemented-verified.

#### 20.79.3 PF6.3 duplicate event evidence

Same scope, dependency, tests, independent review and rollback as §20.79.
Validate explicit operation identities before redelivery suppression.
Duplicate comparison must not alias distinct Unicode strings, coerce
keys or serialize unbounded sequence integers. Use the same guarded,
type-preserving comparator for all event payloads. Preserve exact duplicate
counts, ACK semantics and conflicting intent suppression. No runtime
effects. Implemented-verified.

#### 20.79.4 PF6.3 delayed fill after cancellation acknowledgement

REC-01, STR-02, OBS-01; §§20.18, 20.23 and 20.79. Same replay paths,
tests, dependencies, review and rollback as §20.79. The fill-first
ordering stopped, but an acknowledgement preceding a fill could permit
READY without any remaining-goal proof when no request was recorded.
Test both event orders, full and partial fills and the request control
before changing the pure replay evaluator. Remember the cancellation
observation without inventing a request. Require reconciliation and
preserve verified protection; no automatic or actual action. Implemented-verified.

#### 20.79.5 PF6.3 terminal observations during reconciliation

REC-01, STR-02, OBS-01; §§20.18, 20.23 and 20.79.4. Same eight paths,
tests, dependencies, risk, review and rollback. With a missing delivery,
a fill followed by CANCELED reconciliation and approval could return
READY. So could cancellation followed by FILLED. Test those histories,
contradictory reconciliation cuts and matching controls before changing
only the pure replay evaluator. Keep both facts across observations.
Distinguish a canceled remainder from a separate cancel message. Retain
confirmed protection without authorizing action. No DB, execution
or runtime effects. Implemented-verified.

PF6.3 §§20.34, 20.65 and 20.79–20.79.5: implemented-verified at
`fca19c7e433e25cee3329ec760626c32132fd192`. Both
[push 51506066570](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51506066570)
and [pull_request 51506072777](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51506072777)
completed successfully on attempt 1 at that head. Each passed all 16
selected steps across five jobs: Classify baseline v2 CI route,
Lint scripts + compose, Migration test suite, m2b-fixture-contract and
Accounting release contract. Offline only: replay preserves missing
cancel and reconciliation evidence. Fills and a cancelled remainder
alone cannot establish an IOC cancellation race. An unverified goal
cannot establish convergence. No dispatch, protection change, live
reconciliation, database, lease or trading authority.

### 20.66 PF6.4 unambiguous restore evidence

§§20.19, 20.23; REC-01, DB-01, ACCT-01, FND-019. In isolation the
previous text predicates accepted conflicting lifecycle, pending command,
projection and delta statements in either order. A hash does not make
a contradictory receipt true. Critical false preservation/tie-out risk.

Only `tests/v4/test_pf6_restore.py` first, `scripts/restore.sh` receipt
predicates and `docs/superpowers/specs/2026-12-21-v4-pf6-restore-contract.md`,
plus plan, operations guide, memories and development hashes. Exercise
only the text parser with synthetic stdin, static call-site checks and
`bash -n`. Reject missing, malformed and duplicate keys; require one
PAUSED or KILLED, exact values and all existing bindings. Retain all
writer fences, snapshot and denial semantics. No execution or sourcing
of the wrapper. No DB, restore, Docker, secrets, service or venue effects.
Existing CI selection. Run restore, recovery, documentation, lock and
broad tests, independent review and exact CI at integration. Roll back
only these files and development pins; keep restores unauthorized.
Implemented-verified; offline only.

#### 20.66.1 PF6.4 writer inventory comparison

§§20.19, 20.23 and 20.66, DB-01, REC-01, FND-019. Review found the
writer check treated comparison-process errors as proof of absence.
A synthetic branch probe accepted statuses 2, 126 and 127. Critical
restore risk. Test first in `tests/v4/test_pf6_restore.py`. Replace
only that membership check in `scripts/restore.sh` with literal,
line-delimited shell matching of the captured service list. Keep failed
inventory queries fatal, existing labels and all declared writers.
Update the same spec, coordinator files and pins as §20.66. Same checks,
review and rollback. Synthetic strings and static syntax only. Never run
or source the wrapper. No service, Docker, database or restore action.
Implemented-verified; offline only.

#### 20.66.2 PF6.4 exact query evidence

DB-01, REC-01, FND-019. Under §§20.19, 20.23, 20.66–20.66.1, use the
same files, review, rollback and static-only tests. Stripping whitespace
from schema output merges multiple rows. An unexpected target result
cannot prove absence. Test the text guards first. Require successful empty
output for the target and one exact nonblank revision token for the schema.
Preserve all query strings, writer and lifecycle fences, approval, snapshot
and denial semantics. Do not execute or source the wrapper; synthetic
stdin and syntax only. No DB or operational effects. Implemented-verified; offline only.

#### 20.66.3 PF6.4 retain snapshots across attempts

DB-01, REC-01, FND-019. §§20.19, 20.23, 20.66. Same restore wrapper,
tests, spec, coordinator paths and development pins. Second-resolution
pre-dump names can collide. A repeated attempt can overwrite the
input copy. Test first in tests/v4/test_pf6_restore.py. Require an
exclusive private directory per attempt under the existing trusted
backup root, before writer stop. Refuse reuse, preserve failures and
separate the dump and input copy. Keep all earlier fences and no-start
rules. Test only text, syntax and a fixed directory primitive on empty
pytest paths, never execute or source scripts/restore.sh. Same review,
regressions, exact CI, exclusions and scoped rollback as §20.66. No
real backup, database, host, restore or activation. Implemented-verified; offline only.

PF6.4 §§20.66–20.66.3: implemented-verified at
`b20f635876abfad49fa79a18a7c105568f1fa285`. Both
[push 51513767629](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51513767629)
and [pull_request 51513776684](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51513776684)
completed successfully on attempt 1 at that head. Each passed all 16
selected steps across five jobs: Classify baseline v2 CI route,
Lint scripts + compose, Migration test suite, m2b-fixture-contract and
Accounting release contract. Offline only: reject ambiguous receipts
and query evidence; compare whole writer names and reserve private
per-attempt snapshot destinations before stopping writers. No execution
of the restore wrapper, backup, database, service or restore authority.

### 20.63 PF7.1 — enforce a single projection cut

Under §§20.20 and 20.23, API-01, ACCT-02, RECON-01. Static export
probes admitted missing or mixed timestamps and source generations,
missing watermark, legacy lineage, mismatched calculator, numeric
unknowns, binary floats and null known values.

- First `tests/v4/test_pf7_api_contract.py`, then only the pure SDK
  `nui/sdk/api_contract.py` and its existing specification
  `docs/superpowers/specs/2026-12-21-v4-pf7-api-contract.md`.
  Coordinator plan, guide, memories and exact development pins only.
- Validate one detached snapshot. Require fresh time and source
  evidence. Bind embedded PF5.2 provenance to that same cut and
  revalidate on export. Keep fixed-point metric strings intact;
  retain unavailable metrics as explicit null with reason. Preserve
  existing v1 receipts, non-fresh diagnostics and valid fixtures.
- Run focused, adjacent PF5/PF7 and synthetic core, broad regression,
  docs, lock, independent review and exact CI at integration. Revert
  only this change. No UI or routing changes, accounting calculation,
  DB, service, external calls or operational actions. Implemented-verified; offline only.

#### 20.63.1 PF7.1 receipt identities

API-01, EXEC-01, REC-01. Under §§20.20 and 20.23, same three task
paths, coordinator records and pins, checks, independent review and
rollback as §20.63. Test first. Command, recovery and correlation IDs,
idempotency keys and the command verb must be exact printable text.
A padded alias must not evade collision checks. Reject invalid input;
do not normalize it. Preserve case, valid v1 fixtures and human-readable
reason text. No change to authority, role, transport, runtime or UI.
Implemented-verified; offline only.

#### 20.63.2 PF7.1 report status on export

API-01, ACCT-02, RECON-01. Under §§20.20, 20.23 and 20.63, a fresh
observation may include an incomplete or stale report. All five PF5.2
fixtures lost report status on PF7.1 export even when individual values
were correct. Risk: a known metric misread as a complete report.
Test first in tests/v4/test_pf7_api_contract.py. Only change the pure
projection_to_export_rows in nui/sdk/api_contract.py, its existing PF7.1
specification, coordinator records and development hashes. Carry status
and detached reasons from validated PF5.2 reports on every metric row.
Preserve plain v1 and diagnostic shapes. No new accounting or authority.
Run focused, cross-calculator, adjacent, synthetic core, documentation,
lock, broad and independent review checks, then exact CI at integration.
Roll back only this delta and pins. No route, UI, database, exchange,
runtime or deployment action. Implemented-verified; offline only.

#### 20.63.3 PF7.1 distinct envelope fields

API-01, ACCT-02, RECON-01; same scope, dependencies, checks, review,
exclusions and rollback as §20.63. A set of keys masked repeated fields
on export, including a second source or payload. Test each outer field
first, identical and conflicting duplicates. Capture the supplied pairs
once; require distinct string keys and the exact v1 schema. No transport
or decoder change. Implemented-verified; offline only.

#### 20.63.4 PF7.1 shared evidence snapshot

API-01, ACCT-02, RECON-01. Same paths, dependencies, tests, scope and
rollback as §20.63. Independent review reproduced mutable evidence
changing after pair delivery (P1) and differing repeated observations
of shared data (P2). Test both before the fix. Detach nested values
as supplied, preserving one capture per shared mapping/list across
source and payload. Reject cycles. No new transport or synchronization.
Require independent re-review, full frozen regression and exact CI.
Implemented-verified; offline only.

#### 20.63.5 PF7.1 exact scalar comparisons

API-01, ACCT-02, REC-01. Same scope, authority, dependencies, verification
and rollback as §20.63. Independent review reproduced Python scalar
subclasses contradicting serialized evidence: stale observations appeared
fresh, timestamps or versions disagreed and uncertain receipts appeared
verified. Require plain strings and integers before checking the outer
projection, export and receipt fields. Preserve ordinary JSON and reason
text. Test both P2 findings before changing the SDK and require independent
re-review. Implemented-verified; no transport or operational effects.

PF7.1 §§20.63–20.63.5: implemented-verified at
`994d2c2b5aca5dbcfb6c505495f6b5fd856f2183`. Both
[push 51524710383](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51524710383)
and [pull_request 51524716904](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51524716904)
completed successfully on attempt 1 at that head. Each passed all 16
selected steps across five jobs: Classify baseline v2 CI route,
Lint scripts + compose, Migration test suite, m2b-fixture-contract and
Accounting release contract. Offline only: one projection observation,
exact receipt and scalar identities, report status and reasons preserved
on export. No route, accounting calculation, dispatch or live authority.

### 20.53 PF7.2 offline policy evidence correction

Within §§20.23 and 20.21 (SEC-01, API-01, INF-01), enforce the PF1.3
role/scope/action matrix and exact immutable target before returning a
positive fixture decision. A boolean match alone cannot establish either.
Bind two-person records to requester identity, operation and complete
target, not a project/container shorthand. Keep all protected actions
under their existing two-person policy; no lifecycle decision or effect.

- RED first in `tests/v4/test_pf7_operational_controls_contract.py`.
  Update `nui/sdk/operational_controls_contract.py`,
  `tests/v4/fixtures/pf7_operational_controls_cases.json` and
  `docs/superpowers/specs/2026-12-22-v4-pf7-security-observability-contract.md`.
  Exact coordinator scope: plan, operations guide, memories and development
  hashes. Reuse existing selectors. No PF7.3 behavior or UI changes.
- Check positive fixtures, actor/scope and target substitutions, replay,
  missing evidence and PF1.3 parity. Run PF7, RBAC, PF8, docs, V4 broad,
  offline lock, independent review and exact-head CI on integration.
  Revert only the scoped delta and pins. No authentication, principal
  lookup, real grants, secrets, DB, runtime, proxy, Docker or venue access.

### 20.54 PF7.3 offline readiness correction

Under §§20.21, 20.23 and 20.53 (OBS-01, EXEC-01, INF-01), a known
lease can be expired and a fresh label can contradict the observed age.
Use the same four implementation/test/fixture/spec paths and coordinator
records as §20.53. Only PF7.3 health behavior changes. Reuse existing CI.

- Test first in `tests/v4/test_pf7_operational_controls_contract.py`.
  Require nonempty inventory for positive trading readiness. Enforce
  PF1.3 synthetic freshness and operational design bounds, current lease
  state, independently expected positive generation and unexpired lease
  at the capture. Verify both sides of each boundary. Keep disabled
  service-only PF10.3 probe denials intact. No new operation or grant.
- Run operational controls, PF1.3 health, release monitoring, dashboard
  contract dependencies, docs, lock and broad gates, independent review
  and exact-head CI. Roll back these health checks and their records
  only. No changes to actual monitoring, SLOs, release eligibility,
  venue budgets, credential, DB, process or execution authority.

### 20.64 PF7.3 — alert receipt chronology

Under §§20.21, 20.23, 20.53–54 (OBS-01, INF-01). Four static
probes verified a future alert, a deadline before the alert existed,
an aliased delivery receipt or an invalid escalation target.

- First `tests/v4/test_pf7_operational_controls_contract.py`, then only
  build_alert_receipt in `nui/sdk/operational_controls_contract.py`
  and `docs/superpowers/specs/2026-12-22-v4-pf7-security-observability-contract.md`.
  Plan, guide, memories, exact development pins. Reuse CI selectors.
- Verify chronology, explicit identifiers and critical escalation
  evidence before returning a positive observation. No invented
  delivery timestamps or assumption about acknowledgement timeliness.
- Run PF7, PF1.3, PF8, synthetic alerts and release monitoring,
  docs, lock and broad gates; independent review, exact CI on
  integration. Roll back only this delta. No delivery, escalation,
  service, runtime, handler, deployment or external action.
  Implemented-verified; offline only.

#### 20.53.1 PF7.2 nonzero target identities

§§20.21, 20.23 and 20.53; SEC-01, API-01, INF-01. Syntactic length
checks accepted placeholder targets. An immutable target requires a
nonzero full container ID and nonzero image digest even when a trusted
record and approvals contain the same placeholder. Test both single-
and two-person cases first. Only change the existing immutable target
predicate, test, spec and coordinator files and pins. Same dependencies,
review, regression, rollback and exclusions as §20.53. No real grant,
container inspection, actuator, proxy or credential use. Implemented-verified; offline only.

#### 20.54.2 PF7.3 inventory and probe consistency

OBS-01, EXEC-01. §§20.21, 20.23, 20.54. Same files, evidence,
exclusions and rollback as §20.53.1; only the health evaluator is in
scope for this correction. Malformed names can agree across inventories
and an unexpected failed probe was ignored. Test first. Require exact
printable unpadded identities and exactly the declared three v1 probe
dimensions before readiness. Keep independent lease and freshness checks,
disabled service-only monitoring and all non-effect boundaries intact.
Implemented-verified; offline only.

#### 20.54.3 PF7.3 consistent health evidence

OBS-01, EXEC-01, INF-01. §§20.21, 20.23, 20.54 and 20.54.2.
The evaluator read a changing capture time three times and allowed
entry at the expiry printed in its own receipt. Independent generation,
freshness, headroom, authority and nested lease observations also
changed between validation and use. Critical false-readiness risk.

Test first in tests/v4/test_pf7_operational_controls_contract.py.
Only build_health_snapshot in nui/sdk/operational_controls_contract.py,
its existing security/observability contract, coordinator records and
development hashes. Capture each mapping field before validation and
derive the receipt and decision from the same values. Reject repeated
fields and cyclic mappings. Preserve expiry and age inequalities,
independent expected generations, existing denials and service-only
monitoring. No new lease, clock, process, venue or runtime authority.
Run PF7, PF1.3, PF8, monitoring, synthetic core, docs, lock, broad,
independent review and exact CI at integration. Revert only this delta
and pins. Implemented-verified; offline only.

§20.54.3 review: snapshot each distinct mapping and sequence once.
Reject active cycles, detach inventories as read and count reused
subtrees against the v1 depth limit. Bound work by the captured
containers and their fields, not the number of paths through aliases.
Same paths and exclusions. Use matching and mismatched lease generations
and inventory mutation tests before re-review.

#### 20.64.1 PF7.2/PF7.3 policy and alert observation consistency

SEC-01, API-01, OBS-01, INF-01; FND-011/020/021/024. §§20.21, 20.23,
20.53–20.54.3 and 20.64. A synthetic ALLOW carried failed CSRF evidence
after a second read. A critical alert with contradictory acknowledgement
states was reported VERIFIED. High risk of misleading audit evidence.

Test first in tests/v4/test_pf7_operational_controls_contract.py.
Reuse the health snapshot logic in the existing pure controls module
for policy and alert evidence. Detach nested observations before reading
the next pair; reject repeated fields and cycles. Preserve immutable
target type constraints, all policy denials and service-only readiness.
Same paths, checks, independent review, rollback and exclusions as
§§20.53–20.54 and 20.64; exact-head CI on integration. No route,
authentication, operations, delivery or runtime effect.
Implemented-verified; offline only.

§20.64.1 review correction: also require the plain immutable target
shape on both approvals. A mapping view used as the request or approval
target or its labels must remain ineligible after receipt projection
and JSON serialization. Preserve identifying fields; do not promote
a denied binding. Test both approval positions and both replay forms.
No change to ordinary JSON records, trusted inputs or authority.

§20.64.1 receipt projection: copy the observed target and approvals
together. Do not multiply shared subtrees when projecting a denial.
Test repeated and distinct plain/view targets, isolation and replay.
Same scope, checks, rollback and exclusions.

#### 20.64.2 PF7.2/PF7.3 closed evidence records

SEC-01, API-01, OBS-01, INF-01; FND-011/020/021/024. Same §§20.21,
20.23, 20.53–20.54.3 and 20.64–20.64.1 paths, dependencies, checks
and rollback. A request could contradict its independently supplied
target, operation or generations, or claim active auto-remediation,
yet the projected decision silently discarded those fields.

Test ordinary JSON mutations first. Reject unsupported policy request,
session, operation and health request fields before projecting a result.
Keep the existing missing-actor denial and typed probe denial. Exercise
both scoped pause and the two-person restore fixture, PF10.3 service-only
probes and the synthetic core. No additional grant, dependency, adapter,
monitor or delivery. Require independent review, frozen regression and
exact-head CI on integration. Implemented-verified; offline only.

PF7.2/PF7.3 §§20.53–20.54.3 and 20.64–20.64.2: implemented-verified at
`71b4b973e1f15aa5a75f69c10811607778727ef9`. Both
[push 51534950882](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51534950882)
and [pull_request 51534957884](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51534957884)
completed successfully on attempt 1 at that head. Each passed all 16
selected steps across five jobs: Classify baseline v2 CI route,
Lint scripts + compose, Migration test suite, m2b-fixture-contract and
Accounting release contract. Offline only: bind immutable targets, approval,
lease, freshness and alert chronology to one evidence snapshot. No
actuator, dispatch, external alert delivery or live authority.

### 20.87 PF2.2 reserve all-zero readiness digests

Under §§20.3, 20.23, 20.40; DATA-01, STR-01, OBS-01, FND-015.
Matching zero catalog or metadata references produced READY in both
synthetic probes. Reserve exactly 64 zeros for expected and observed
catalog and metadata references only. Reject malformed input before a decision, retain valid
leading zeros and integrity_mismatch for different nonzero digests.
Syntax is not provenance. No change to M2B or shared validation rules.

- Test first in `tests/v4/test_pf2_data_readiness.py`, change only
  `ntv4/marketdata/readiness.py`, plan, guide, both memories and
  matching development hashes. Preserve the 23-case fixture and v1
  receipt shape. Cover direct construction, parsing, revalidation,
  complete and resumed evidence, and leading zeros.
- Existing CI selection, PF2 and related tests, broad regressions,
  documentation, lock, review and exact-SHA CI at integration. Roll
  back only these edits and pins. No file acquisition, catalog write,
  strategy, network, credential, DB, Docker, venue, execution, release
  or deployment action. Implemented-verified; offline only.

PF2.2 §20.87: implemented-verified at
`7f7f1d7f440d4803965b960a92c15319a7ac6b58`. Both
[push 51544155323](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51544155323)
and [pull_request 51544161437](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/51544161437)
completed successfully on attempt 1 at that head. Each passed all 16
selected steps across five jobs: Classify baseline v2 CI route,
Lint scripts + compose, Migration test suite, m2b-fixture-contract and
Accounting release contract. Offline only: reject missing catalog or metadata
identities represented as all zeroes even when both sides agree. No
acquisition, catalog mutation, trading or release authority.

### 20.67 PF8.1 supervisor preservation checks

Under §§20.22–23, 20.32.1 and 20.59, STR-02, API-01, REC-01,
FND-010/018. Six probes showed queued offline Restart, Pause
superseding risk or operator stops, Stop superseding REDUCING, and
acceptance of noncanonical states or command IDs. Critical authority risk.

Test first in `tests/v4/platform/test_supervisor_lifecycle.py`. Limit
code to the pure lifecycle evaluator in
`nui/sdk/supervisor_onboarding_contract.py`. Preserve observed safety
states and explicit fences, reject noncanonical actions, states and IDs,
reserve offline for supervisor Start. Do not expand accepted transitions.
No decision on Remove. Update
`docs/superpowers/specs/2026-12-22-v4-pf8-supervisor-onboarding-cli-contract.md`,
plan, guide, memories and development pins. Reuse CI selection. Run
PF8, PF3, PF4 stops, legacy lifecycle, docs, lock, broader regression,
independent review and exact-head CI at integration. Roll back only
these deltas and pins. No CLI dispatch, process, persistence, credential,
DB, strategy, release or venue effect. Implemented-verified; offline only.

### 20.71 PF8.1 synthetic onboarding evidence boundary

Under §§20.22, 20.23 and 20.67, STR-01, STR-02, RISK-01, API-01,
SEC-01. Rehashed manifests containing risk bypass, live activation, a
production target or an unresolved data gap could validate. An unknown
stop field, padded action and nonprintable command ID also passed.
Entry and dispatch stayed disabled. High false qualification risk.

Only `nui/sdk/supervisor_onboarding_contract.py`, `tests/v4/platform/test_onboarding.py`, `docs/superpowers/specs/2026-12-22-v4-pf8-supervisor-onboarding-cli-contract.md`,
plan, guide, memories and development hashes. Test the exact nested v1
shape and bound evidence first, plus identity, dependency and command
tokens. Preserve the existing fixture, disabled register/deploy, CLI
and supervisor behavior. No path lookup, installs, activation,
authority creation, service, credentials, database, Docker or venue.
Run onboarding and adjacent suites, static broad regression, docs, lock,
independent review and exact CI at integration. Revert only scoped deltas
and matching pins. Implemented-verified; offline only.

#### 20.71.1 PF8.1 onboarding reference parity

Under §§20.23, 20.69 and 20.71, STR-01, SEC-01, RISK-01. A fresh
manifest binding let all-zero config and deployment references validate,
although the PF4.1 identity gate rejects them. Prevent false qualification.
Reject these placeholders within synthetic onboarding, not in unrelated
installer or CLI handling. Retain leading zeros on genuine nonzero
references and the v1 wire formats. A well-formed reference is still not
proof of a file, signature or authority. Test direct and command paths
in `tests/v4/platform/test_onboarding.py` before the manifest check in
`nui/sdk/supervisor_onboarding_contract.py`. Same specification, plan,
guide, memories, pins, regression, review, CI and rollback as §20.71.
Keep deployment disabled. No external or runtime action.

### 20.90 PF8.1 data-bound synthetic onboarding

Under §§20.23, 20.40, 20.67, 20.71–71.1 and 20.87; STR-01, STR-02,
DATA-01, RISK-01, API-01, FND-015. Structural onboarding accepts
asserted readiness and warm-up flags. Two different PF2.2 observations
can have the same decision fingerprint. High false qualification risk.

- First `tests/v4/platform/test_onboarding.py`, then
  `nui/sdk/supervisor_onboarding_contract.py` and
  `docs/superpowers/specs/2026-12-22-v4-pf8-supervisor-onboarding-cli-contract.md`.
  Also plan, operations guide, memories and matching development pins.
  Use a distinct pure command check. Preserve structural denials and
  require a full PF2.2 re-evaluation with independent request and
  evidence pins, bound to one synthetic manifest, dependency list,
  instrument, closed minute stream, subscription and positive warm-up.
- No changes to the legacy structural wire format, readiness evaluator,
  source policy or CI selection. Verify the static import closure.
  Reject missing, conflicting, stale, interrupted and replayed data.
  Never issue deployment, activation, entry or dispatch authority.
  No external data, runtime, credential, DB, actual registration, strategy
  or release actions. Check PF8 and PF2, packaging, related, broad,
  docs, lock and independent reviews. Exact CI on integration. Roll
  back only these changes and matching pins. Implemented-verified; offline only.

#### 20.90.1 PF8.1 observation dependency order

Within §20.90's exact paths, checks and rollback, review found PF2.2
correctly treats general dependency IDs as a set, while the synthetic
onboarding profile promises an ordered declaration. A re-pinned reversed
observation survived even though the request matched. Test all three
commands with two dependencies before enforcing observation order at
this boundary only. Add a coherently changed BID bar control. Verify
sensitivity of both checks in memory. Do not change PF2.2 semantics.

#### 20.90.2 PF8.1 one onboarding observation

STR-01, STR-02, DATA-01, RISK-01, API-01, FND-015. Same authority,
paths, dependencies, checks and rollback as §20.90. Mutable mappings
could repair a failed flag or substitute a different manifest pin for
the independently supplied request and observation. High false-positive
risk even with correct PF2.2 replay.

Test the direct and command paths in tests/v4/platform/test_onboarding.py
before changing the pure onboarding functions. Capture structural inputs
as supplied. Never hash or compare against a second producer read.
Preserve non-JSON denials, native risk checks and disabled registration
and deployment. PF2.2 §20.87 is the accepted prerequisite. No PF2.2 logic change
here. Run scoped, related, docs, lock, full offline regression
and independent review. Exact-head CI required on integration.
Implemented-verified; no data, execution or deployment authority.

§20.90.2 integration review (test coverage only): re-pin matching
request and observation values for both catalog and metadata. At the
onboarding boundary, reject all-zero references and preserve nonzero
references with leading zeroes for initial and resumed checks through
all three commands. No evaluator, receipt or PF2.2 change.

#### PF8.1 exact-head acceptance

PF8.1 §§20.67, 20.71–20.71.1 and 20.90–20.90.2: implemented-verified at
`d090b25289bb0fe0a72db228d7836ba722651f54`. Both
[pull_request 52553785422](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52553785422) (attempt 1)
and [push 52553775589](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52553775589) (attempt 1)
completed successfully at that exact head. Each passed all 16 selected
steps across five jobs: Classify baseline v2 CI route, Lint scripts +
compose, Migration test suite, m2b-fixture-contract and Accounting release
contract. Offline only: preserve supervisor stops and reduction intent,
reserve offline Start for the supervisor and bind onboarding to one
replayed PF2.2 observation. No execution or deployment authority.

### 20.76 PF2.1 nonzero native host references

Within §§20.23, 20.44 and the PF2.1 paths in §20.6; ENG-01, EXEC-01,
STR-01, SEC-01, FND-017. Configuration constructors accepted null Git
objects and all-zero executable, config and deployment references.
Risk: false source binding and inconsistent admission evidence.

Test `tests/v4/test_pf2_native_host.py` first, then narrow just the
Git object and SHA-256 validators in `ntv4/runtime/native_host.py`.
Keep nonzero leading-zero values exact. Maintain the plan, operations
guide, memories and development pins. Same CI selection. Check PF2,
onboarding, admission, authority, V4, docs, lock, review and exact CI.
Revert just these changes with activation disabled. No lookup, source
or file attestation, node construction, credential, DB, network, venue,
release or deployment action. Implemented-verified; offline only.

### 20.84 PF2.1 exact host identity spelling

Under §§20.23, 20.44, 20.76 and PF1.2 (ENG-01, STR-01, EXEC-01,
SEC-01, FND-017). PF2.1 accepted path aliases that PF8.1 denies and
padded or non-printable identities denied by PF4.1. A string supplied
as the instrument inventory became separate characters. Medium risk:
different identities or inventories across validation boundaries.

- Test first in `tests/v4/test_pf2_native_host.py`. Only update the
  constructors' checks in `ntv4/runtime/native_host.py` and §20.76
  coordinator records and pins. No normalization: preserve printable
  non-padded text, exact relative source paths and unambiguous dotted
  module:Class references. No assumption about module availability.
  Accept plain list/tuple instrument sequences, preserve order, duplicate
  rejection and empty default. Reject accidental mappings or iterables.
- Same tests, review, CI selection, gates, risks and rollback as §20.76.
  Check aliases, empty components, controls, duplicates and detached
  inputs. Keep generic Spot and futures profiles, disabled boot and
  non-bypassed native risk. No roster or import resolution, path lookup,
  account inference, strategy rewrite, credential, live node, service,
  deployment, DB or venue action. Implemented-verified; offline only.

### 20.94 PF2.1 exact Binance instrument selection

Under §§20.6, 20.23, 20.44, 20.76 and 20.84, ENG-01, EXCH-01,
EXEC-01, RECON-01, RISK-01 and FND-017. Previously both providers
had load_ids=None even for a declared inventory. Loading the wrong
universe, or restricting reconciliation to a subset, could hide exposure.

- Test first in `tests/v4/test_pf2_native_host.py`. In
  `ntv4/runtime/native_host.py` pass the same frozen native InstrumentId
  set to the Binance data and execution configurations. Keep load_all
  false, reconciliation account-wide and native risk enabled.
- Reject empty, aliased, foreign and wrong-product inventory at live
  configuration assembly. Preserve generic backtest and disabled inputs.
  Use §20.84 coordinator paths. Check the host, adjacent suites, docs,
  Ruff, lock, broad regression, independent review and exact-head CI.
  Revert only scoped changes and pins; keep activation disabled.
- Implemented-verified, offline only. No client or live node construction,
  credentials, venue, market data, deployment or release. Configuration
  does not prove instrument availability, reconciliation or authority.

#### PF2.1 §20.94 activation constraint — unloaded instruments

RECON-01, REC-01, RISK-01. The pinned native implementation can
return success for an uncached instrument without reconciling the
associated order, fill or position. See
`nautilus_core/nautilus_trader/live/execution_engine.py`
(filtered-instrument branches for missing hedge, net and order reports).
Leaving native reconciliation unfiltered is necessary but not sufficient.

Before G-CORE or activation, PF6.1/PF11 must demonstrate account-wide
report coverage against independent evidence. Include an order, fill
and position outside the selected inventory and a missing cached
instrument. Native success alone must not clear either case. Keep
entries blocked until completeness and attribution are established.
Do not replace the native engine or filter account evidence to the
selected inventory. Static PF2.1 tests do not close this gate.

PF2.1 §§20.76, 20.84 and 20.94: implemented-verified at
`8370035754d79774911f4418340e9abde956b912`. Both
[pull_request 52642700210](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52642700210) (attempt 1)
and [push 52642691039](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52642691039) (attempt 1)
completed successfully at that exact head. Each passed all 16 selected
steps across five jobs: Classify baseline v2 CI route, Lint scripts +
compose, Migration test suite, m2b-fixture-contract and Accounting release
contract. Offline only: both native providers share the declared
instrument inventory. Account-wide reconciliation is not filtered.
Independent coverage of uncached instruments is still required before
activation. No execution or deployment authority.

### 20.85 PF5.2 synthetic policy-equity diagnostic

Under §§6.5, 7.1, 7.2.1, 7.5, 20.23 and 20.57; ACCT-02, ATTR-01,
RISK-01, FND-008. Report capital, margin and net PnL cannot establish
entitlement. Treating the v1 report ratio as admission leverage could
overstate available funds. Keep §20.48 proof comparison unchanged.

- Test first in `tests/v4/test_pf5_pnl_calculator.py`; then only
  `nui/sdk/pnl_calculator.py` and
  `docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md`
  plus plan, guide, both memories and exact development pins.
- Calculate C_policy and E_policy only, at one exact synthetic cut,
  from independently supplied complete entitlement and policy evidence
  and PF5.2 aggregate negative unrealized PnL once. Separate version;
  no v1 report, API, export, six-value or PF4/PF5.3 changes. Missing,
  mixed, stale or unrepresentable inputs cannot produce a partial result.
- Test bounds, aggregate loss and gain, source and policy mismatches,
  precision, replay and unchanged consumers. Existing CI selection;
  calculator, admission, broader, docs, lock, independent review and
  exact-SHA gates. Roll back only this view, tests, records and pins.
  No entitlement booking, collateral calculation, E_admit, gross limit,
  admission decision, live data, credential, database, order, service,
  release, deployment or execution authority. Implemented-verified for intact records only; see the exact revision and §20.105 limitation below.

### 20.91 PF5.2 synthetic capital and gross ceilings

Separate follow-on to §20.85 under §§6.5, 7.2.1 and 20.23. ACCT-02,
RISK-01, ATTR-01, FND-008. Policy equity may exceed usable collateral;
a second loss adjustment to already inclusive collateral is also wrong.
High false capacity risk. Do not infer collateral from wallet or margin.

- First `tests/v4/test_pf5_pnl_calculator.py`, then only
  `nui/sdk/pnl_calculator.py`,
  `docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md`,
  plan, guide, both memories and matching development pins. Reuse
  §20.85 once. Independently pin the exact normalized synthetic USDT
  collateral record and policy limits at that cut. Require explicit
  complete coverage including pending orders, freshness and unrealized
  PnL already included. Compute only E_admit and the gross ceiling.
- Require exact Decimal replay, nonnegative inputs, valid zeros and
  fail-closed missing, stale, mixed or rehashed substitutions. Run
  focused, related, broad, docs, lock, review and exact CI at integration;
  same existing selection and scoped rollback as §20.85. No venue
  field mapping, leverage choice, G, headroom, order size, admission
  decision, v1 change, runtime, database, credential or live operation.
  Implemented-verified for intact records only; see the exact revision and §20.105 limitation below.

#### 20.91.1 PF5.2 precision and time guard coverage

Same synthetic-only scope, owned paths, gates and rollback. Two
out-of-profile calculations leaked Decimal exceptions instead of the
documented ValueError. Translate arithmetic failure only at the new
boundary. Test zero, Boolean and negative timestamps on a young cut:
the ordinary stale cutoff must not mask a missing timestamp check.

#### 20.91.2 PF5.2 direct policy precision

Same paths, scope and gates. Reject inexact direct policy arithmetic as
unavailable and retain its cause. Do not change reporting precision.

#### 20.91.3 PF5.2 original generation binding

Same boundaries. Require exact generation text on every journal,
capital, valuation and FX record before deduplication. A matching
string subclass or a hidden mismatched replay cannot establish identity.

### 20.99 PF5.2 synthetic gross inventory comparison

Under §§7.2.1, 20.23, 20.85 and 20.91; ACCT-02, RISK-01, ATTR-01,
FND-008. An unsupported entry basis, missing increase, duplicated order
or netting of opposing legs can misstate exposure. Require a third
independent pin covering complete linear USDT positions and pending
increases, including the unassigned proposed client identity. Use v1
unsigned notional plus unique conservative remaining order values.
Reject zero entry on either side, stale or ambiguous rows and conflicts.
Compare to §20.91 without rounding. No admission, account proof, sizing,
PF4/PF5.3, API, operational or v1 change. Implemented-verified for intact records only; see the exact revision and §20.105 limitation below.

Same owned files, rollback and acceptance gates as §20.85. Test first:
`PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_pf5_pnl_calculator.py`.
Require exact equality and either side, duplicate, contradiction,
repinned zero-entry and incompleteness controls.

#### 20.99.1 PF5.2 coherent hedge marks

Same scope, paths, gates and rollback. Review reproduced contradictory
prices on opposing legs turning a failing gross comparison into a pass.
Require one consistent valuation record per instrument and validate both
asset codes. Retain both leg notionals. Test both directions, coherent
controls and repinned malformed assets. No change to v1 reporting.

#### 20.99.2 PF5.2 standalone policy valuation consistency

Same risk, paths and gates as §20.99.1. Contradictory hedge observations
could erase the loss in the standalone calculation. Enforce one mark per
instrument and one conversion per quote asset before calculating policy
equity. Cover both orderings, standalone policy and capital ceilings,
nonpositive entry prices and malformed source references. Gross-specific
product restrictions remain local to that view.

#### 20.99.3 PF5.2 conversion identity

Same gates and rollback. Group original FX records across instruments
by ASCII uppercase quote currency and compare the records exactly.
Case variants must not hide contradictory conversions or erase losses.

#### PF5.2 synthetic arithmetic — bounded acceptance

PF5.2 §§20.85, 20.91 and 20.99: implemented-verified for the bounded
synthetic arithmetic on intact records at
`d80c386767bea2285e15d9081a0692a5b1979848`. Both
[pull_request 52657686571](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52657686571) (attempt 1)
and [push 52657679355](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52657679355) (attempt 1)
completed successfully at that exact head. Each passed all 16 selected
steps across five jobs: Classify baseline v2 CI route, Lint scripts +
compose, Migration test suite, m2b-fixture-contract and Accounting release
contract. Later review reproduced malformed records that could omit
economic fields from serialization. The original tests did not cover
that case. Require the separate §§20.105–105.1 correction before use.
No trading, deployment or release authority.

#### 20.105 PF5.2 — complete gross evidence pin serialization

Under §§7.2.1, 20.23, 20.85/91/99 and 20.15 (ACCT-02, RISK-01,
ATTR-01, FND-008). Implemented-verified. With malformed instance
metadata hiding the pending price, the same incomplete digest accompanied
both a failing 1141 and passing 1140 gross amount. This was a record
serialization error, not substitution against a valid full digest.
Correct it in the common calculator before relying on these pins.

- First tests/v4/test_pf5_pnl_calculator.py; only nui/sdk/pnl_calculator.py,
  docs/superpowers/specs/2026-12-16-v4-pf5-pnl-calculator-contract.md,
  plan, guide, memories and development pins. Preserve version, fixed-point
  encoding, supported records, comparison arithmetic and CI selection.
- Require complete typed records across collateral, limits and gross
  inventory, including separate policy copies and nested marks. Test
  re-pinned omissions and unchanged valid bytes. Use §20.99 regressions,
  review, exact-SHA CI and rollback. No entry, venue, release, production
  or account effects. Keep all operational gates closed.

#### 20.105.1 PF5.2 — physical field removal

Same scope, checks and rollback. Independent review found missing
attributes raised AttributeError before the pin check. Test every field
of the input, journal, capital, position, valuation, policy, checkpoint,
collateral, limits and pending records at the affected public diagnostic
boundaries. Reject incomplete records as unavailable with ValueError.

PF5.2 §§20.105–105.1: implemented-verified for bounded synthetic
record completeness at
`49166ed100be8096faf153c0d0de2135639b9559`. Both
[pull_request 52667377666](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52667377666) (attempt 1)
and [push 52667372358](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52667372358) (attempt 1)
passed at that exact head. Each passed all 16 selected steps across
five jobs: Classify baseline v2 CI route, Lint scripts + compose,
Migration test suite, m2b-fixture-contract and Accounting release
contract. Huygens approved the unchanged nine-file snapshot; all
5830 isolated regression tests passed. The correction checks the
fields serialized in the three gross evidence pins. It does not
authenticate the underlying records or authorize admission, deployment
or release. The caller must separately verify consistent values.

### 20.97 PF4.1/PF5.3 disabled host comparison

Under §§20.23, 20.48, 20.69, 20.82 and PF2.1, ENG-01, RISK-01,
ACCT-01, EXEC-01, SEC-01. A consistent request and projection alone
could pass with no independent intended host. Test first in
`tests/v4/test_pf5_financial_admission.py`; change only
`ntv4/risk_admission.py`, `docs/superpowers/specs/2026-12-16-v4-pf5-financial-admission-contract.md`,
plan, guide, both memories and matching development pins.

Require an independently supplied disabled PF2.1 LIVE-mode configuration
matching the 15 PF1.2 identity fields, product, and containing the exact
instrument with no mixed-product IDs. Preserve earlier denials and both
structural contracts; never dispatch. This is not evidence of current
deployment, executable or credential equivalence, or full account coverage.
Reject missing, malformed, substituted, enabled and bypassed hosts.
Test printable Unicode and non-null leading-zero references.
`PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_pf5_financial_admission.py --tb=short`.
Run PF4/5, host, broad, docs, lock, independent review and exact CI.
Rollback only the comparator, tests, docs and matching pins. Implemented-verified. No host construction, boot, venue or operational action.

#### 20.97.1 PF4.1/PF5.3 immutable input revalidation

Same scope and gates. Adversarial review found forged typed input
could pass with a numeric alias, mutable host settings or an unreadable
mapping. Revalidate the typed request, require deeply frozen host
settings and contain malformed evidence as typed denials. No change
to either structural evaluator. These remain insufficient for admission.

#### 20.97.2 PF4.1/PF5.3 request snapshots

Same scope, paths and gates. Adversarial mapping views concealed extra
fields and mutable settings. Validate one consistent copy of every
request record; compare original host settings to the bounded PF2.1 copy.
Contain unreadable mappings before calculator replay.

#### 20.97.3 PF4.1/PF5.3 direct lookup and defensive copies

Same scope, gates and rollback. Check direct field lookup, keys and the
other views against the request snapshot. Reject contradictory types
and hidden flags while preserving the outcome for consistent defensive
copies, including disabled, stale lease and risk bypass denials.

#### 20.97.4 PF4.1/PF5.3 nested evidence copies

Same scope, gates, rollback and risk. A separate copy could hide a
contradictory risk or fencing value behind consistent dictionary storage.
Check both mappings at each allowed request depth, including the financial
identity. Require matching typed values in every view before replay.

### 20.100 PF4.1/PF5.3 — bind the PF5.2 gross comparison

§§7.2.1, 20.23, 20.97.4 and 20.99.3. RISK-01, ACCT-02, EXEC-01,
ATTR-01, FND-008. Implemented-verified. A synthetic proof with correct
report values and a positive gross-coverage flag could pass even when
the proposed increase exceeded the independently replayed ceiling.

- First `tests/v4/test_pf5_financial_admission.py`, then only the
  comparator and its binding in `ntv4/risk_admission.py` and
  `docs/superpowers/specs/2026-12-16-v4-pf5-financial-admission-contract.md`;
  plan, guide, memories and exact pins. Preserve structural semantics.
- Fail closed unless the same single marked USDT futures position,
  execution identity, journal and pending inventory satisfy the shared
  calculator at the exact cut and the evidence remains fresh at decision.
  Test equality, ±1e-18, freshness ±1 ns, substitutions, prior denials
  and retention of the inventory and result on both sides of the bound.
- Run focused, adjacent, broad, docs, lock, Ruff, diff, independent
  review and exact-head CI per SESSION_MEMORY. Roll back only this
  comparison, tests, contract, records and pins. No signed verification,
  flat/Spot/hedged portfolio support, authorization or runtime effects.

#### 20.100.1 PF4.1/PF5.3 — classify expiry at the calculation cut

Same scope, gates and rollback. A valid but expired observation at
the cut was reported as incomplete. Check typed observation times
before gross replay; use the same stale reason at the cut and at
decision time. Exercise the mark, collateral, proposal and another
working order with independently recomputed pins. No dispatch.

#### 20.104 PF4.1/PF5.3 — independently supplied proposal

Under §§7.2.1, 20.15/23/48/97/100; RISK-01, EXEC-01, ACCT-02,
FND-008. Implemented-verified. A correctly pinned but cheaper proposal
could pass instead of the intended increase. Require a separate normalized
proposal for this synthetic comparison. Compare the selected client,
instrument, quantity, conservative price and complete typed evidence;
fail closed on hidden fields or inconsistent precision on replay.

Test first in tests/v4/test_pf5_financial_admission.py. Change only
ntv4/risk_admission.py, the §20.100 contract, plan, guide, memories
and matching development pins. Same checks, reviews, CI and rollback
as §20.100. Test substitutions, wrong selection, missing proposal,
precision and malformed inventory in both replay orders. No sizing,
price determination, native authority, live intent or submission.

#### 20.104.1 PF4.1/PF5.3 — preserve complete pinned records

Same offline scope, checks and rollback. Review showed that malformed
record metadata could hide quantity, collateral or limits from the
gross pins. Check every nested record in the supported comparison
before gross replay. Isolate instrument, historical order, journal and
working-order substitutions from the independent proposal check.
Demonstrate that removing each corresponding check breaks its test.

#### 20.104.2 PF4.1/PF5.3 — incomplete position and journal links

Same offline scope, gates and rollback. A complete six-value report
does not require every identity used to link positions and journal
facts. Require complete records to establish those links. Test
removal of the instrument, base asset and each economic root: deny
with a typed reason, never an exception or admission.

#### 20.104.3 PF4.1/PF5.3 — exact link text and denial precedence

Same §20.104 scope, gates and rollback. Review reproduced an incorrect
synthetic admission with an unequal economic root whose custom equality
folded case. An unreadable link could also raise, and early shape checks
could mask stale evidence or a projection mismatch. Validate plain text
before hashing report keys or comparing links. Defer incomplete-record
denials until independent report checks finish. Test all three roots,
both position links, non-plain report keys and combined faults. No
dispatch, operational caller or authentication added.

#### 20.104.4 PF4.1/PF5.3 — report replay inputs

Same scope and gates. Re-review exposed exceptions comparing non-plain
watermark and generation values and duplicate journal roots during
replay. Check exact report operand types and reject duplicate journal
IDs before PF5.2 deduplication. Exercise each source and both duplicate
orders, with ordinary controls. Do not change PF5.2 replay semantics.

#### 20.104.5 PF4.1/PF5.3 — restore constructor invariants

Same scope, gates and rollback. Review reproduced a matching six-value
report and a gross total of 1140 for a mark of 99 despite valuation
evidence of 100. A coherent 100 mark yields 1142 against 1140. Require
the existing PF5.2 constructors to accept the complete input graph before
admission. Exercise independently repinned contradictions, invalid dates,
source omissions and valid zero-time, equality and over-limit controls.
No live or standalone PF5.2 behavior change.

PF4.1/PF5.3 §§20.97, 20.100 and 20.104–104.5: implemented-verified
for the bounded synthetic host and proposal comparison at
`aa911ba2f0fc947943ce9ddf3e30f41cd7d42e57`. Both
[pull_request 52676371043](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52676371043) (attempt 1)
and [push 52676366749](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52676366749) (attempt 1)
passed at that exact head. Each passed all 16 selected steps across
five jobs: Classify baseline v2 CI route, Lint scripts + compose,
Migration test suite, m2b-fixture-contract and Accounting release
contract. Rawls approved all nine unchanged paths. The isolated suite
passed 6046 tests. Host, proposal and gross comparisons rely on the
caller for provenance and completeness. No runtime equivalence,
account qualification, order submission or release is established.

Intervening documentation only, preserved without operational effect:

- Host bootstrap and pre-upload wheel validation: `afebb6796b732665be4b3c4fb4ee90d98a9ae5e0`, [pull_request 52682188458](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52682188458) (attempt 1) and [push 52682183120](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52682183120) (attempt 1). Both passed all five jobs and 16 required steps at this exact head.

- Upgrade, verified backup and rollback: `0d63db9ff60ae0ebd2f3f791f0d33533190f16b1`, [pull_request 52682427457](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52682427457) (attempt 1) and [push 52682421099](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52682421099) (attempt 1). Both passed all five jobs and 16 required steps at this exact head.

### 20.83 PF10.1 reject unavailable synthetic material identities

Under §§12.5–6, 20.23–24, 20.42 and 20.76; REL-01, GIT-01,
INF-01, SEC-01, FND-012. Recomputed synthetic payloads with an all-zero
Git commit, tree, base image or architecture digest passed integrity.
Risk: internally consistent references to unavailable material.

- Test first in `tests/v4/test_release_manifest.py`, then narrow only
  `schemas/v4/release-manifest.schema.json` for the existing synthetic
  RC integrity profile. Cover every Git ID, SHA-256 and image reference.
  Preserve leading zeroes on nonzero identities. Require rejection by
  schema, not incidental downstream hash disagreement.
- Keep §20.24 coordination paths, existing CI selection, review, source
  lock, adjacent PF10, broad, docs and exact-head gates. Roll back only
  the schema, tests, corresponding records and pins. No standalone
  context, installer, build, signing, authentication, credential, release,
  publication, image, DB, host, venue or strategy changes. This cannot
  prove source or content availability. Implemented-verified.

#### 20.83.1 PF10.1 same candidate payload after a synthetic copy

Under §§12.6, 20.23, 20.24, 20.83 (REL-01, GIT-01, INF-01),
recheck a second directory of exact synthetic candidate files against
the original manifest bytes and independent pin. Risk: substitute an
internally consistent new build for the candidate that was inspected.

- Test only in `tests/v4/test_release_manifest.py` plus §20.83 records
  and development pins. Prove sensitivity to missing rechecks in memory.
  Include actual fixture byte copies, changed wheels, runtime payload,
  Compose, installer, index, missing/extra entries and a replacement
  with matching updated provenance. Reuse the existing verifier.
- Same tests, review, rollback and integration gates as §20.83. No new
  release format, workflow or executable change. No signing, builds,
  image actions or actual promotion. This cannot attest a tag, establish
  absence of rebuilding, verify registry contents, validate a stable
  metadata wrapper or qualify a candidate. Implemented-verified.

### 20.89 PF10.1 platform metadata binding

Under §§12.5–6, 20.23–24, 20.42 and 20.83 (INF-01, REL-01, SEC-01,
GIT-01, FND-012/020). The synthetic index and SBOM checks cannot tell
whether each platform descriptor points to the declared architecture,
non-root user and platform material. A matching index alone could mask
a substituted config. High impact on later runtime equivalence checks.

- First test `tests/v4/test_release_manifest.py`, then extend only
  `scripts/v4/verify-release-manifest.py` and coordinator plan, guide,
  memories and development pins. Keep the existing CLI's limited claim.
  Use a separate offline verifier over exact bounded synthetic metadata.
  Require existing full integrity and independent manifest pin, all eleven
  roles and both Linux targets, exact descriptor lengths, hashes, source
  and user binding. Check coherent rehashes as well as missing evidence.
- Same CI selection, independent review, relevant PF10, broader regression,
  docs, lock, exact-head checks and scoped rollback as §20.24. No actual
  images, layers, builds, pulls, registry or engine calls, credentials,
  signing, host operations, installer changes, deployment or release.
  Metadata consistency is not authentication or runtime proof.
  Implemented-verified.

### 20.95 PF10.1 synthetic host wheel inventory

Under §§20.23–25, 20.83, 20.89 and PF2.1, REL-01, ENG-01,
INF-01, FND-012. Coherent RECORD, archive and manifest hashes did not
exclude a package missing the TradingNode module. Same scope, gates,
rollback and prohibitions as §20.25. Test first in
`tests/v4/test_release_manifest.py`, then
`scripts/v4/verify-release-manifest.py` and coordinator records and pins.
Require nonempty exact-case PF2.1 entry modules, package initializers
and selected defining modules, including target-specific compiled
identifiers, backtest and risk extensions on all three tags. Deny each
omission and empty Python module, and rehashed full-manifest omission.
Run `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_release_manifest.py --tb=short -k missing_host_module`, the manifest and adjacent synthetic
contracts, broad, docs, lock, independent review and exact CI. Implemented-verified. No extraction, compilation, module loading, signature,
publication, installation or runtime proof.

### 20.109 PF10.1 — fork Python inventory before upload

Under §§12.5–6, 20.23–25 and 20.95 (ENG-01, INF-01, REL-01, FND-003/012).
All three synthetic wheels with matching RECORD, subjects and patch
version could omit 14 of 15 modified Python files. An upstream wheel and
the fork can share a base version. Implemented-verified. High risk of silently losing account,
execution, reconciliation and risk changes.

- [x] Test omissions, empty entries and coherent substitutions first in
  `tests/v4/test_release_manifest.py`. Keep fixtures non-executable.
- [x] In `scripts/v4/verify-release-manifest.py` require the registered
  Python paths and consistent bytes across all three tags. Add a distinct
  comparison to the trusted, independently checked fork. Identical
  placeholders are not parity. Keep ordinary integrity non-authorizing.
- [x] Run `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_release_manifest.py --tb=short`, adjacent PF10, broad, docs, Ruff, development lock,
  independent review and exact CI. Roll back only this comparison,
  tests, coordinator records and matching pins. No real wheel, native
  verification, executable import, build, upload, signing or host action.
  The full dependency inventory and actual upload gate remain required.

### 20.110 PF10.1 — pre-upload runtime wheel inventory

Per §§12.5–6, 20.23–25 and installer checklist B (INF-01, REL-01,
FND-012/019). A pinned dependency list alone cannot show that the
required binaries are staged. Missing or wrong-target dependencies risk
an unusable release or an unexpected build on the target machine.
Implemented-verified.

- [x] First test missing wheels, hash, metadata, target and inventory
  errors in `tests/v4/test_release_manifest.py`.
- [x] In `scripts/v4/verify-release-manifest.py` compare separate
  stationary amd64 and arm64 sets to the independently pinned runner
  runtime lock. Record filenames, hashes and compatibility tags.
  Keep the synthetic archive inventory unchanged. No upload permission.
- [x] Run `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_release_manifest.py --tb=short -k runtime_wheel`, manifest, adjacent PF10, docs, Ruff,
  development lock, broad regression, independent review and exact CI.
  Revert only this comparison, tests and associated records and pins.
  No network acquisition, installation, executable fixture, package build,
  real wheel operation or release workflow. Actual installation, compiled
  core checks, qualification and publication enforcement remain separate.

#### 20.110.1 PF10.1 — preserve original tag components

Same scope, checks and rollback. Expanded tag sets hid malformed or
repeated atoms. Reject them before matching. Require one supported
metadata version, ASCII identity headers and controlled denial for
invalid Python constraints. Keep multi-interpreter and compressed
manylinux tags supported. No binary compatibility or install claim.

#### 20.110.2 PF10.1 — empty specifier sets

Same scope, checks and rollback. Reject draft metadata 2.0 and supplied
Python constraints which parse to zero specifiers. A missing optional
constraint is distinct from an explicitly empty set. Preserve compressed
manylinux tags and valid universal wheels. Implemented-verified.

PF10.1 §§20.83, 20.83.1, 20.89, 20.95, 20.109 and 20.110–110.2:
implemented-verified
for the bounded synthetic manifest and dependency comparison at
`8a6e654b73cc964a188c5e2e923440a2eed3a7f2`. Both
[pull_request 52691470448](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52691470448) (attempt 1)
and [push 52691465441](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52691465441) (attempt 1)
passed at that exact head. Each passed all 16 selected steps across
five jobs: Classify baseline v2 CI route, Lint scripts + compose,
Migration test suite, m2b-fixture-contract and Accounting release
contract. Nietzsche approved all nine unchanged paths. The isolated suite
passed 6394 tests. Local checks covered 560 manifest cases and 656
related cases. These comparisons do not qualify a host, compiled
modules, images, installation, upload, release or runtime.

### 20.86 PF10.2 synthetic online archive and manifest pairing

Under §§12.5–7, 20.23, 20.27 and 20.38–20.38.1; INF-01, REL-01,
SEC-01, FND-019/024. The separate compressed identity and staged checks
cannot prove two independently matching inputs are one RC. Same version
does not imply same bytes. Retain both existing checks.

- Test first in `tests/v4/test_online_bundle.py`, implement only in
  `scripts/v4/assemble-online-bundle.py` with plan, operations guide,
  both memories and development pins. Existing CI selection.
- Trusted verifier only: require independently pinned tag, archive and
  manifest digests, independent public verification material and the full
  stationary synthetic PF10.1 staging tree. Compare the bounded received
  bytes and exact basename to the existing in-memory assembly after
  rechecking the signed-input and integrity requirements. No parsing or
  decompression of the received bytes, extraction, artifact rebuild,
  download, host change, authorization or promotion. Fail on toolchain drift.
- Test substitution with coherent replacement pins, changed or extra
  data, wrong tag, limits and detached verification; run adjacent PF10,
  broader, docs, lock, independent review and exact-SHA CI at integration.
  Roll back only the diagnostic, tests, records and pins. No signing,
  credentials, image, database, venue, service, deployment, installation
  or release action. Implemented-verified.

#### 20.86.1 PF10.2 literal inputs and trusted fingerprint forwarding

Review of §20.86 found that omitting strict archive pin, tag and name
type checks still passed all 17 diagnostic cases. Change only
`tests/v4/test_online_bundle.py` and the same records and development
pins. Test exact-value string subclasses and require failure on a wrong
independent fingerprint before signature matching. Demonstrate sensitivity
with in-memory type-check omissions only. No cryptographic changes, no
real keys and no runtime authority. Same gates and rollback as §20.86.

### 20.93 PF10.2 offline stop evidence identities

INF-01, REL-01, REC-01, FND-019/024; §§20.23, 20.28, 20.83.
The comparison accepted a missing operation identity or image digest
when repeated throughout pinned evidence. Require a nonzero attempt and
configured OCI digests in scripts/v4/check-quiescence.sh for backup and
shutdown. Test first in tests/v4/test_upgrade_rollback.py with re-pinned
observations, shared manager roles and PostgreSQL. Preserve leading zeroes
and the host-unverified, unauthorized result. Same stop prerequisites,
VC-PF10 offline checks, exclusions and rollback as §20.28. No image,
process, upgrade or backup operation. Implemented-verified.

#### 20.93.1 PF10.2 platform references in stop evidence

Same risk, paths, gates, rollback and prohibitions as §20.93. Re-pinned
synthetic evidence still matched with missing platform targets, repeated
image identities or a runtime image used as base. Require exactly the
§20.89 roles and image fields, synthetic UID 10001, Linux amd64 and arm64,
nonzero canonical base, index and platform digests, distinct runtime
identities and no runtime/base overlap. Shared bases remain allowed.
Check both backup and shutdown, including manager aliases and PostgreSQL.
A passing offline comparison does not link an observed local image ID
to its actual bytes or attest a host. Still require independent verification
of the full manifest and target. Implemented-verified.
Run `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_online_bundle.py tests/v4/test_upgrade_rollback.py --tb=short`, adjacent PF10, broad regression, docs,
development lock, review and exact CI before acceptance.

#### 20.93.2 PF10.2 isolate the exact-role guard

Under §§20.23/27/93.1 (INF-01, REL-01, FND-019), a duplicate runtime
identity hid removal of the role check. In tests/v4/test_upgrade_rollback.py
give the extra role its own repository, index and two distinct platform
digests. Verify that all four manager/PostgreSQL × backup/shutdown cases
detect omission of just that check. No verifier changes. Same regression,
review, exact-CI and rollback gates as §20.93.1. Implemented-verified.

#### 20.93.3 PF10.2 — distinct observed images across synthetic roles

Under §§20.23/28/89/93.1 (INF-01, REL-01, FND-019/024), each
synthetic image config binds a distinct role. Re-pinned backup and
shutdown evidence could nevertheless reuse one local image ID across
different configured images. In `tests/v4/test_upgrade_rollback.py`
exercise single services and entire alias groups before requiring the
inverse mapping in `scripts/v4/check-quiescence.sh`. Keep valid aliases
and denial of host verification and operational authority. Same gates,
commands, exclusions and rollback as §20.93.1. Implemented-verified.

### 20.107 PF10.2 — bind online transport to the platform inventory

Under §§20.23, 20.86–86.1 and 20.89 (INF-01, REL-01, SEC-01,
FND-012/019/020). Seven synthetic archives matched their pinned
manifest and payload despite conflicting platform metadata. A matching
transport receipt cannot substitute for verifying the image descriptors.

- [x] Reproduce with tests in `tests/v4/test_online_bundle.py`.
  Exercise missing evidence, wrong target or role, extra entries and
  coherent descriptor changes, including a non-selected architecture.
- [x] In `scripts/v4/assemble-online-bundle.py`, require the existing
  PF10.1 image comparison for the same manifest bytes, independent pin
  and stationary staging directory after archive pairing. Return that
  comparison with the receipt; require all 22 pairs. No partial result,
  alternate verifier, production image, layer or runtime inference.
- [x] Require adjacent PF10 and broad tests, Ruff, docs, development
  lock, independent review and exact CI. Same commands and prohibitions
  as §20.86. Roll back only these two paths and matching coordinator
  records and pins. Implemented-verified.

#### 20.107.1 PF10.2 — transport denial precedence

Same scope, commands and rollback. Moving the platform comparison
ahead of the final tag, name and byte comparisons passed all 33 prior
receipt tests. In `tests/v4/test_online_bundle.py` require every
transport rejection to leave the platform verifier uncalled. Demonstrate
that reordering in memory breaks the test. No verifier change.

### 20.102 PF10.2 — synthetic client version evidence

Implemented-verified. §§20.23/27, INF-01, REL-01, FND-019/024.
A zero exit with no output passed the client prerequisite despite
missing evidence. First `tests/v4/test_installer.py`, then
`scripts/v4/install.sh`, plan, guide, memories and development
pins. Existing governance selection suffices.

- Require successful client-only probes and recognizable Docker and
  Compose version output. Reject empty, diagnostic-only and conflicting
  multiline values. Test both staged profiles with private shell
  functions; no real client calls or daemon contact. Keep CLIENT denial,
  immutable verification, preflight-only outputs and V3 unchanged.
- Run `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_installer.py --tb=short`,
  shell syntax, PF10 and broader tests, docs, lock, Ruff, independent
  review and exact-head CI after prerequisites. Roll back only this
  scoped delta and pins. Not version qualification, engine health,
  installation, startup, activation or release authority.

#### 20.102.1 PF10.2 — preserve malformed client evidence

Same paths, dependencies, regression gates and rollback. Reject binary
NUL before Bash can discard it. Keep client diagnostics out of the typed
CLIENT rejection and retain nonzero probe status under pipefail. Check
both version probes and both staged profiles via private test functions.
No real client call, compatibility approval or operational effect.

### 20.111 PF10.2 — upgrade preservation comparison

Under §§20.23, 20.27–28.1 and single-command upgrade checklist B;
INF-01, REC-01, DB-01, REL-01, STR-02, FND-019/024. A correct financial
replay alone could conceal changed custom packages or lost settings.
Compare redacted evidence of the same pre-change state, archived copy
and recovered backup contents, independently of later venue deltas.

- [x] Test strict preservation, denial and delta replay together first
  in `tests/v4/test_restore_delta.py`.
- [x] Reuse the PF6.4 record comparison in `nui/sdk/restore_delta.py`.
  Require the exact stopped strategy set, distinct account bindings
  and unchanged settings, code, version, parameters, checkpoints and
  permission inventory. Never relax the original two-document profile.
- [x] Run `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_restore_delta.py --tb=short`, adjacent PF6/PF10 tests, broad,
  docs, Ruff, lock, independent review and exact CI. Revert only these
  checks, tests, records and pins. No host, account, backup, DB, restore,
  credential, strategy code, operational upgrade or automatic rollback.
  The check cannot approve a migration, rollback or trading restart.
  Implemented-verified.

#### 20.111.1 PF10.2 — one independently pinned fleet cut

Same §§20.23, 20.27–28.1 and 20.111 paths, dependencies and rollback;
REC-01, ACCT-01, REL-01, STR-02, DB-01, FND-019/024. Per-account
comparisons can each match while describing different backups or stop
attempts. An omitted account could hide lost financial facts.

- [x] Test first in `tests/v4/test_restore_delta.py`. Cover partial,
  duplicate and mixed cuts, changed stops, swapped or omitted facts,
  independent reference drift and malformed inputs.
- [x] In `nui/sdk/restore_delta.py` require one exact account set, common
  backup, quiescence and inventory, and each account's source, epoch
  and two independent document pins. Reuse §20.111 on every pair.
  A successful comparison still denies restore, upgrade and entry.
- [x] Run `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_restore_delta.py --tb=short -k upgrade_fleet`, §20.111
  regressions, independent review and exact-head CI. No operational
  recovery, new database path, signing or runtime qualification.
  Implemented-verified.

PF10.2 §§20.86–86.1, 20.93–93.3, 20.102–102.1, 20.107–107.1 and 20.111–111.1:
implemented-verified
for the bounded offline archive, stop, client and preservation checks at
`357d479c4583c753b51c0510fb416a76b104fc72`. Both
[pull_request 52701634725](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52701634725) (attempt 1)
and [push 52701629199](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52701629199) (attempt 1)
passed at that exact head. Each passed all 16 selected steps across
five jobs: Classify baseline v2 CI route, Lint scripts + compose,
Migration test suite, m2b-fixture-contract and Accounting release
contract. Huygens approved all 14 unchanged paths. The isolated regression
passed 6677 tests. The shared worktree reproduced all 268 expected
failures and 16 controls before implementation, then passed all 284
selected checks. No installation, host, real backup, upgrade, rollback,
restore or runtime qualification is established.

### 20.92 PF10.3 bind synthetic monitoring to the selected platform

Under §§12.5, 20.23, 20.29 and 20.89; INF-01, OBS-01, REL-01,
FND-020. A synthetic baseline and observations could agree on an arm64
config ID for an amd64 target. All eleven whole-role substitutions
reported service readiness; trading remained denied. The original check
only compares to a supplied inventory. High risk of false equivalence.

- First `tests/v4/test_release_monitoring.py`, then only
  `nui/sdk/release_monitoring.py` and §20.29 coordinator records and pins.
  Compare a trusted, independently supplied §20.89 result for the same
  manifest to the pinned baseline on one explicit Linux target. Require
  every role, platform and alias. Preserve existing probe and alert
  semantics; never fall back to ordinary inventory on mismatch.
- Use existing CI selection; run monitoring and PF10 suites, broader
  regression, docs, lock, independent review and exact-head gates at
  integration. Roll back only this change, tests, records and pins.
  No host inference, runtime identity decision, operational readiness,
  image operations, deployment, notifications, credentials, signing,
  venue, database or release authority. Implemented-verified.

### 20.98 PF10.3 local relay evidence

Under §§20.23, 20.29 and 20.92 (INF-01, OBS-01, FND-020).
The general PF7.3 delivery history can represent repeated deliveries
and equal opening/deadline times. None can originate from the one-shot
synthetic relay. All three incorrectly reported VERIFIED. High risk of
false delivery evidence, even though trading remains denied.

- First tests/v4/test_release_monitoring.py, then only
  nui/sdk/release_monitoring.py and §20.29 coordinator records and pins.
  Reject more than one primary or escalation, or a deadline no later
  than opening, with DENY_INVALID_ALERT. Preserve missing delivery,
  pending acknowledgement and missing escalation outcomes, incident
  correlation, findings and denied entry. Leave PF7.3 unchanged.
- Run PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_release_monitoring.py --tb=short -k relay_profile, the full suite
  for this module, synthetic relay, PF7.3, PF10, broad, documentation,
  lock, review and exact-head gates at integration. Roll back just
  these changes and pins. Implemented-verified. No actual delivery,
  operational readiness, remediation, activation or release authority.

### 20.108 PF10.3 — role-local consumer readiness

Under §§20.23, 20.29.1 and 20.29.3, INF-01, OBS-01, DATA-01,
FND-020. A local Boolean alone does not show whether a consumer can
reach its dependencies. Waiting for the entire graph to become ready
would instead make the local result depend on downstream consumers.

- [x] First test `tests/v4/test_release_monitoring.py` against the
  Compose inventory and the existing responder over private synthetic
  socket pairs. Exercise all 14 long-running services and 16 links,
  migration exclusion, identity, malformed data, repeated requests,
  interruption, clock failure, capture chronology and the receive limit.
- [x] In `nui/sdk/release_monitoring.py` prepare a per-role callback
  from the checked inventory. Keep only the pinned role and endpoint
  identities. Require a new observation and all and only that consumer's
  links. Reuse aggregate dependency validation. Do not cache a result,
  change the aggregate ten-second age limit or infer trading readiness.
- [x] Apply §20.29 checks including `tests/v4/test_role_health.py`,
  related alerts, synthetic PF10, broader regression, Ruff, docs, lock,
  independent review and exact CI. Roll back only these SDK and test
  changes and matching coordinator records and pins. Implemented-verified.
  No service, listener, real dependency collector, DB, deployment,
  release, venue, process management or host qualification.

#### 20.108.1 PF10.3 — role clock sensitivity

Same scope and gates. Both moving collection before the initial clock
reading and omitting the final exact-integer bound passed the previous
role tests. In `tests/v4/test_release_monitoring.py` advance a controlled
clock during collection. Require the correct call order, 499/500 ms
boundary and adjacent one-millisecond intervals ending at and above
the largest permitted timestamp. Check each omission independently.
No implementation change.

### 20.112 PF10.3 — distinct local image IDs for different roles

Implemented-verified. Under §§20.23, 20.29, 20.89, 20.92 and 20.108 (INF-01, OBS-01,
REL-01, FND-020), reject contradictory role identities before evaluating
service readiness. A re-pinned baseline and capture could otherwise
agree that separate synthetic roles use the same local config, even
though each config contains its role label. Entry remains denied.

- [x] First reproduce whole-role substitutions and invalid role-probe
  construction in `tests/v4/test_release_monitoring.py`.
- [x] Require one distinct observed image ID per configured role in
  `nui/sdk/release_monitoring.py`. Preserve aliases and independent
  platform verification for unique but incorrect image IDs.
- [x] Run `PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests/v4/test_release_monitoring.py --tb=short -k 'distinct_role_images or platform_inventory_coherent_substitutions'`, the full monitoring
  suite, §20.29 regressions, docs, Ruff, lock, review and exact CI.
  Roll back only this comparison, tests, coordinator notes and pins.
  No service, host inspection, image action, installation or release.

PF10.3 §§20.92, 20.98, 20.108–108.1 and 20.112: implemented-verified
for offline synthetic monitoring only at
`d84b75430c705d7f20f96ee07266e6e51e8a27a9`. Both
[pull_request 52711932664](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52711932664) (attempt 1)
and [push 52711925185](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52711925185) (attempt 1)
passed at that exact head. Each passed all 16 selected steps across
five jobs: Classify baseline v2 CI route, Lint scripts + compose,
Migration test suite, m2b-fixture-contract and Accounting release
contract. Curie approved the eight frozen files. The isolated
regression passed 6935 tests. On the validation branch 258 expected
failures and 352 controls preceded 610 passing monitoring cases. All
nine comparison commands matched isolation. No host verification,
external alert delivery, entry, deployment or release is implied.

#### 20.31.5 PF3.1 — exercise the relocated strategy bridge

Implemented-verified under §§20.8/20.23. EXEC-01, POS-01, ATTR-01, GIT-01.
The governance lane moves provenance out of the workspace and exports
`NTV4_FLEET_STRATEGY_REPO`. Ignoring that root in
`tests/v4/test_pf3_execution_events.py` could silently omit the journal
bridge check or inspect a different checkout. When set, require an absolute
root and the expected file without redirection beneath it. Fail on invalid
configuration. Keep local discovery only when unset. Source identity is
still established separately by the fleet verifier.

Acceptance: run the PF3.1 module, including the real relocated bridge
without a home fallback, governance and source-lock tests, broader offline
regressions, docs, Ruff, lock and diff checks (commands in SESSION_MEMORY).
Require independent review and exact-head CI before acceptance. Roll back
only this test change, its coordinator records and pins. No production,
strategy checkout, workflow or runtime changes.

#### 20.31.6 PF3.1 — external attribution before suppression

Same §20.31.5 paths, authority, checks and rollback; EXEC-01, POS-01,
ATTR-01, GIT-01. The previous source check could pass when either
foreign journal write marked an event as locally owned. The pinned
actor itself has not changed.

- [x] In `tests/v4/test_pf3_execution_events.py` first reproduce both
  altered external flags on order and position callbacks. Reject
  false and numeric truth substitutes. Retain the unmodified control.
- [x] Parse the pinned actor without executing it. Check its foreign
  branch immediately before suppression for the direct journal call
  on the same event with literal `external=True`. An earlier external
  echo, unrelated call or comment cannot stand in for that write.
- [x] Repeat §20.31.5 gates and the read-only source perturbations.
  This checks a specific source shape, not runtime attribution or
  persistence. No change to the strategy repo or V3. Implemented-verified.

The source check also matches the client-ID expressions on the foreign
and suppression guards, the position non-null condition, and the
suppression return. Test mismatched IDs, disabled predicates and
missing returns on both handlers. Perturb the parsed external keyword
rather than relying on its spelling. This is specific to the pinned
actor, not a general control-flow or runtime proof.

PF3.1 §§20.31.5–6: implemented-verified for the static bridge check at
`47bab248e2be3d22ef2922c70567084418fdd9a7`. Both
[pull_request 52721059847](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52721059847) (attempt 1)
and [push 52721052089](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52721052089) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved the seven frozen paths. The isolated regression passed
6954 tests. On the validation branch the three stages reproduced 5, 4
and 10 failures, then 254 module tests passed, including 20 bridge
cases. All seven comparison commands matched isolation. No strategy
source change, execution, persistence or runtime attribution claim.

#### 20.94.1 PF6.1 synthetic account report coverage

Implemented-verified under §§20.16/23/61/88/94; RECON-01, REC-01,
RISK-01, POS-01, EXCH-01, V4-4.1. Native success or complete pagination
may conceal missing exposure. Test first in
`tests/v4/test_pf6_reconciliation.py`, then only the pure evaluator in
`nui/manager/order_reconciler.py` and
`docs/superpowers/specs/2026-12-17-v4-pf6-reconciliation-contract.md`;
plan, guide, memories and exact development pins. Existing CI selection.

- Require an independent complete account cut for the additional
  account coverage result. Preserve the narrower legacy page contract.
  Compare all five normalized streams at the same identity and generation.
  Fail on missing orders, fills, positions, protection, unselected or
  uncached instruments, duplicate authority rows, conflicts or uncertainty.
- Acceptance: focused reconciliation, restart/recovery and host integration
  tests, broad offline regression, docs, Ruff, lock, diff, independent
  review and exact-head CI. Commands in SESSION_MEMORY. Roll back only
  this change, tests, records and pins. No native/V3 behavior changes.
- This is a synthetic comparison, not evidence collection. PF11 still
  needs independent capture and integration, including the real cache
  and complete account inventory. No attribution, activation, recovery
  action or runtime permission follows from this result.

#### 20.94.2 PF6.1 whole native pages and exact replay

Same scope, paths, acceptance and rollback as §20.94.1. Review found
false matches on partial or skipped pages and on a malformed second
instrument record whose ASCII-escaped form equals a valid identifier.
For inventory-backed observations only, close the page field set,
require exact completeness flags when present and distinguish different
Unicode strings before deduplication. Test negative qualifiers on all
streams and both replay orders, including an identical replay control.
No change to legacy page-only semantics. Implemented-verified.

PF6.1 §§20.94.1–2: implemented-verified for synthetic account coverage at
`b107bad47ef7c4abad1dc4f5b5372f0dd7224596`. Both
[pull_request 52731989434](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52731989434) (attempt 1)
and [push 52731980044](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52731980044) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Rawls approved the nine frozen paths, including 3542 independent
comparisons. The isolated regression passed 7059 tests. The validation
branch reproduced 106 expected failures and 114 controls before 220
module tests passed. Seven comparison commands matched isolation.
No claim of live capture, source authentication or activation authority.

### 20.103 PF3.2/PF8.1 — supervisor-owned Resume

Implemented-verified, offline only. §§20.9–10, 20.22–23, 20.32.1,
20.59 and 20.67. STR-02, API-01, REC-01, FND-010/018. The manager
and supervisor could queue a Resume with absent or false ownership
that PF3.3 already rejects. Require literal supervisor ownership on
both pure intent paths. Preserve safety latches, persistence failures,
reconciliation and uncertainty denials. No process dispatch on Resume.

- Test first in `tests/v4/platform/test_lifecycle_commands.py` and
  `tests/v4/platform/test_supervisor_lifecycle.py`. Change only
  `nui/manager/commands.py`, `nui/sdk/supervisor_onboarding_contract.py`,
  `docs/superpowers/specs/2026-12-11-v4-pf3-lifecycle-command-contract.md`,
  `docs/superpowers/specs/2026-12-22-v4-pf8-supervisor-onboarding-cli-contract.md`,
  plan, guide, memories and matching development pins. Existing CI
  and README coverage suffice.
- Run the lifecycle, native restart, supervisor, CLI, onboarding, risk
  stop, docs, lock, Ruff and broader offline checks in SESSION_MEMORY.
  Require independent review and exact-head CI. Roll back only these
  files and pins. No change to V3 runtime, storage, authority, dispatch,
  removal policy, admission, release or deployment.

PF3.2/PF8.1 §20.103: implemented-verified for supervisor-owned Resume at
`d545697a638f1692755097661648974bd52bf7c7`. Both
[pull_request 52742938182](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52742938182) (attempt 1)
and [push 52742931898](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52742931898) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved the twelve frozen paths, including 75264 independent
comparisons. The isolated regression passed 7084 tests. The validation
branch reproduced seven expected failures and 249 controls before 256
module tests passed. Eight comparison commands matched isolation.
A queued Resume does not dispatch, establish persistence or grant entry.

### 20.113 PF4.1/PF5.3 — bind account coverage to financial admission

Under §§20.15–16, 20.23, 20.94–94.2, 20.97, 20.100 and 20.104–104.5.
RECON-01, RISK-01, EXEC-01, POS-01, ACCT-01/02, ATTR-01, FND-008/017.
Page completion could admit a synthetic proposal despite an uncached
instrument, omitted exposure or a partial report. High false-admission risk.

- [x] Test first in `tests/v4/test_pf5_financial_admission.py`. Reproduce
  missing evidence, incomplete cuts and internally consistent but unrelated
  reports on the single-position futures example.
- [x] In `ntv4/risk_admission.py` replay PF6.1 against the independent
  account inventory. Match the proof cut, disabled host selection and
  exact normalized order, fill and position IDs. Preserve structural
  contracts and all earlier denials. Update the PF5 admission specification,
  guide, both memories and exact development pins. No CI selection change.
- [x] Integrate only after PF6.1 §§20.94.1–2 acceptance. Run PF4/5/6,
  host, broader offline suite, traceability, Ruff, fleet lock, diff,
  independent review and exact-head CI. Commands in SESSION_MEMORY.
  Roll back only these changes and their pins. Implemented-verified.
  No authenticated capture, host qualification, native submission or
  venue, strategy, DB, deployment or release effect.

#### 20.113.1 PF4.1/PF5.3 — bind the intended host source record

Under §§20.23, 20.97 and 20.113. Same paths, dependencies, checks,
status and rollback. STR-01, RISK-01, EXEC-01, SEC-01, FND-008/015.
All 15 shared identity fields can match after a change to either file
path, either import path or the executable digest. Test those five
substitutions and absence of a pin before changing the comparator.
Require an independently supplied pin of the entire 11-field PF2.1
source identity at the disabled-host check. Keep executable and config
paths distinct. Preserve prior denials and both structural contracts.
No comparison can establish that the intended source was actually loaded.

PF3.3 §20.32.2: implemented-verified for pending native protection at
`ddf32bc8fc7514e10c6e44270521cbf6bcfbc367`. Both
[pull_request 52753873118](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52753873118) (attempt 1)
and [push 52753865228](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52753865228) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Curie approved the nine frozen paths. The isolated regression passed
7106 tests. Of 20736 synthetic comparisons, 54 previously queued
decisions now block. The validation branch reproduced 12 failures and
266 controls before 278 module tests passed. Eight commands matched
isolation. No venue state, actual restart or protection was verified.

### 20.115 PF10.2 — check offline platform metadata with transport

Under §§20.23, 20.45, 20.89 and 20.107 (INF-01, REL-01, SEC-01,
FND-019/024). A transport receipt alone did not compare the detached
platform metadata. Keep the part bytes opaque. Implemented-verified.

- Test `tests/v4/test_offline_bundle.py` before changing
  `scripts/v4/verify-offline-bundle.py`. Require the existing PF10.1
  comparison after all part and component checks. Use the same stationary
  payload, manifest bytes and independent manifest pin. Require the exact
  22 pairs, including arm64 even though the transport targets amd64.
- Reject missing, crossed, extra and inconsistent pairs; keep transport
  failures first. Return the nested comparison with the receipt. No
  fallback to transport alone. Run the offline, adjacent PF10, broad,
  docs and lock checks, independent review and exact-head CI. Existing
  workflow selection. Roll back only these two paths, records and pins.
- No signing, real images, decompression, installation or runtime proof.
  This checks two sets of evidence against one manifest. It cannot prove
  the opaque parts encode the declared images.

#### 20.115.1 PF10.2 — check invocation order independently of error order

Same scope and rollback. An early platform check that deferred its error
still passed the original transport assertions. In the offline test module
fail immediately if the shared comparison runs for an invalid transport,
with or without detached evidence. Demonstrate sensitivity to the reordered
in-memory version. No change to the verifier for this correction.

PF4.1/PF5.3 §§20.113–113.1: implemented-verified for the synthetic
account coverage and source identity comparison at
`7901ef576c73a0c11c02365354db6552b08d9ff6`. Both
[pull_request 52765309079](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52765309079) (attempt 1)
and [push 52765300722](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52765300722) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Rawls approved the nine frozen paths after test correction M1.
The isolated regression passed 7155 tests. The validation branch
reproduced seven failures and 380 controls before all 429 module
tests passed. Nine commands matched isolation. No evidence of real
account coverage, loaded source identity or operational authority.

### 20.116 PF8.1 — bind synthetic onboarding to source and config bytes

Implemented-verified, offline only. §§20.22–23, 20.44, 20.84, 20.90–90.2.
STR-01/02, DATA-01, API-01, SEC-01, FND-015. Declared presence and
binding flags plus ready data do not prove the supplied bytes match.
Extend `nui/sdk/supervisor_onboarding_contract.py` with a stricter
comparison using the PF2.1 identity and an independent whole-record pin.
Require PF2.2 replay, manifest agreement and both raw hashes. Reject
missing, substituted, ambiguous or stale evidence. Keep existing callers
unchanged and return no activation, entry or venue permission.

- Test first in `tests/v4/platform/test_onboarding.py`; update
  `docs/superpowers/specs/2026-12-22-v4-pf8-supervisor-onboarding-cli-contract.md`,
  plan, guide, memories and matching development pins only. Existing
  README and CI cover these files.
- Require onboarding, native host, data readiness, lifecycle, release
  context, governance, docs, lock, Ruff, offline regression, independent
  review and exact-head CI per SESSION_MEMORY. Roll back only this
  comparison, tests, docs and pins. No runtime or strategy qualification.

#### 20.116.1 PF8.1 — interrupted indexed observations

Same IDs, paths and rollback. During review a shrinking indexed mapping
raised IndexError instead of the §20.90.2 denial. Handle IndexError
alongside RuntimeError only while capturing the observation. Test both
outer mappings across all onboarding entry points, stable and interrupted,
with and without supplied source evidence. No retry or change to valid
input or public signatures.

PF10.2 §§20.115–115.1: implemented-verified for the synthetic offline
transport and detached platform comparison at
`34db058323bdc7b88bd45b66000c6d7e992efbc6`. Both
[pull_request 52774848274](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52774848274) (attempt 1)
and [push 52774839436](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52774839436) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Curie approved the eight frozen paths. The isolated regression passed
7202 tests. The validation branch reproduced six missing-evidence
failures before all 93 module tests passed. Six commands matched
isolation. No image contents, installation, runtime or release authority
were established.

### 20.117 PF10.3 — bind the readiness request to the consumer probe

Implemented-verified offline under §§20.23, 20.29.1, 20.108 and 20.112.
INF-01, OBS-01, DATA-01, FND-020. A probe validated its own consumer,
but the responder could report that result under another service name.
A healthy service could therefore mask an unavailable dependency.

- Test first in `tests/v4/test_role_health.py` and
  `tests/v4/test_release_monitoring.py`. Exercise all ordered pairs of
  long-running roles, including those sharing an image. Keep migration
  exit-only. Require DENY without observation when the roles differ.
- In `ntv4/runtime/health.py`, pass the exact matched role once.
  In `nui/sdk/release_monitoring.py`, compare it against the
  pinned consumer before using the clock or observer. Keep the existing
  observer shape and standalone probe checks. No zero-argument retry.
- Maintain the guide, memories and development lock. Existing CI covers
  both modules. Require PF10, controls, governance, docs, lock, Ruff,
  offline regression, review and exact-head CI per SESSION_MEMORY.
  Roll back the responder and callback together with these tests,
  documentation and pins. No listener, service, image, dependency
  collection, release, host qualification or trading authority.

#### 20.117.1 PF10.3 — prove early rejection and exact labels

Same scope, gates and rollback. Isolated review found that the tests
missed an early clock read and accepted substitutions that relaxed
role types or treated explicitly false-like labels as omitted. Record
all clock and observation calls per request. Exercise explicit invalid
labels separately from a standalone call. No further responder or SDK
change.

PF8.1 §§20.116–116.1: implemented-verified for comparing synthetic
source and configuration bytes with a pinned native identity at
`667483b2b8c540f1631f15449fb77ae380194dcf`. Both
[pull_request 52787537988](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52787537988) (attempt 1)
and [push 52787529565](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52787529565) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Rawls approved the nine frozen paths, including the indexed observation
correction. Isolated regression passed 7294 tests. Validation reproduced
40 failures and 262 controls before 354 onboarding tests passed. Nine
commands matched isolation. This does not attest installed source or
authorize registration, deployment, entry or execution.

### 20.118 PF10.1 — separate manager projection package layout

Under §§12.5, 20.23–25 and 20.28.2. REL-01, INF-01, GIT-01,
FND-012. The existing manager projection imports nui.sdk.api_contract.
Even with the right files the runner destination app/sdk cannot satisfy
that import. Using an alias would hide a broken package.

- [x] Reproduce first in `tests/v4/test_release_context.py`. In
  `scripts/v4/assemble-release-context.py` support a separately pinned
  manager-projection-v1 layout, exactly the projection and API contract
  at their original package names under app/. Preserve runner bytes,
  allow-list and strict import checks. Reject policy, path, inventory,
  content and import substitutions in assembly and archive inspection.
- [x] Run context, manifest, Compose, Ruff, documentation, development
  lock, diff and broader regressions, independent review and exact CI.
  Commands in SESSION_MEMORY. Roll back only this profile, tests,
  records and pins. Implemented-verified, synthetic packaging only.
  No change to platform.tar, image subjects or release eligibility.
  Manager startup, full imports and role-specific release material
  binding remain separate gates. No build, deployment or V3 effect.

PF10.3 §§20.117–117.1: implemented-verified offline for synthetic
responder and probe role comparison at
`cedcaa1124a2e2950da55c25de29bff69c8a69e7`. Both
[pull_request 52801161487](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52801161487) (attempt 1)
and [push 52801151278](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52801151278) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved ten frozen paths after the transfer-count correction.
Isolated regression passed 7323 tests. Validation reproduced 48 failures
and 640 controls before 688 passed. Eight commands matched isolation.
All 182 cross-role pairs denied without collecting evidence. Keep the
responder and SDK paired. No listener, live collection or host qualification.

### 20.120 PF10.3 — own the role-local readiness listener

Implemented-verified offline under §§20.23, 20.29.1, 20.108 and 20.117–117.1.
INF-01, OBS-01, FND-020. The client needs a PID 1 peer. The handler
alone neither owns the listening endpoint nor closes accepted connections.
A missing, crossed or stopping peer must not report availability.

- Test first in `tests/v4/test_role_health.py`, then implement the Linux
  lifecycle in `ntv4/runtime/health.py`. Use a fixed sequenced-packet
  endpoint, bounded accept polling, matching non-root identities, and
  fresh role-aware observations. Reject migration and other unknown roles.
  Stop on request and close sockets, never replace a filesystem entry.
- Maintain plan, guide, memories and matching development pins. Use the
  existing CI selection. Require monitoring, PF10, docs, Ruff, lock,
  broad regression, independent review and exact-head CI. Roll back only
  this listener, its tests, documentation and pins, retaining §20.117.
- Anonymous socket pairs with simulated listener and process identities
  only. No service starts, real bind, dependency collection or deployment.
  The image entry points, bounded collectors and clean-host proof remain
  outstanding. No trading, migration or release authority.

#### 20.120.1 PF10.3 — accepted socket timeout and PID coverage

Same scope and rollback. Removing the accepted socket timeout or
weakening owner or peer PID checks still passed the original suite.
Check the accepted socket timeout at the actual read. Reject owner
PID 42 before creating the socket and peer PID zero before observing.
No change to the implementation for this correction.

PF10.1 §20.118: implemented-verified offline for separate manager
projection packaging at
`28c1e1181a7385687feae593e755c3346a20b792`. Both
[pull_request 52814022338](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52814022338) (attempt 1)
and [push 52814012587](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52814012587) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved eight frozen paths. Isolated regression passed 7344
tests. Validation reproduced 10 failures and 11 controls before 21
focused, 73 context and 638 adjacent tests passed. All six commands
matched isolation. The separately pinned projection preserves nui.sdk;
it does not replace the runner archive or qualify manager startup,
release material binding or deployment.

### 20.30 PF11.1 isolated native-to-journal test harness

Under §§20.23 and 20.3, prepare the synthetic financial slice of PF11.1
only, not platform qualification. Trace ENG-01, STR-01, EXEC-01, POS-01,
RISK-01, ACCT-01/02, ATTR-01, RECON-01, API-01. Depend on PF0–PF10;
do not integrate ahead of them. Critical false-completion/double-count
risk. All remaining PF11 acceptance and rollback requirements still apply.

- First `tests/v4/platform/test_core_platform_e2e.py` and
  `tests/v4/platform/test_core_platform_adversarial.py`, then
  `tests/v4/platform/fixtures/synthetic_accounting.py`. Use only the
  existing synthetic order actor and native engine; no production strategy,
  DB, venue, network, secret, service, image, release or deployment.
- Exercise native full/partial and risk-denied orders through existing
  Spot projections, exact journal, ownership, one calculator and API/export.
  Reject ambiguity, replay conflicts, stale marks and missing FX. Check
  native balances, quantities and no duplicate fees. No synthetic evidence
  may count as signed venue evidence or be exposed in production.
- Add VC-PF11 targets to the network-isolated native fixture lane of
  `.github/workflows/ci.yml`. Reuse §20.27 coordinator paths, reviews,
  V4, docs, lock and exact-SHA gates. Roll back only scoped test, CI and
  documentation/overlay changes. Do not touch the V3 fallback.

#### 20.31.1 PF11.1 native journal correlation

In the three §20.30 test files only, check §20.31 execution identity
against the independently summarized native fill before financial
attribution. Require one owned, non-reconciliation OrderFilled record,
exact account, strategy, order, instrument, position, quantity, price,
time and venue trade identity; distinguish full from partial IOC.
Missing, repeated, conflicting or unowned evidence must stop replay.
Keep the native event UUID outside deterministic summary and journal
watermarks. Denials stay visible without creating a fill. Same checks,
rollback and isolated boundaries as §20.30. No durable writer or live
claim. Integrate only after §20.31 and PF10 dependencies.

### 20.33 PF11.1 synthetic restart and reconciliation exercise

Under §§20.23, 20.30–32 and §20.3, use the three §20.30 paths to
verify the PF6.1 five-stream observe-only assessment from the same
synthetic Spot run, then the PF3.3 restart gate and PF4.2 protection
assessment. POS-01, REC-01, RECON-01, RISK-01, EXEC-01. An unprotected
position must never be treated as flat or ready, even after complete
reconciliation. Require exact content, not solely a complete page set;
test interrupted, stale, conflicting and missing evidence. Preserve
denials and pending uncertainty. Include an isolated identical duplicate
balance regression. Same offline test, dependency, CI and rollback
boundaries as §20.30. No actual restart, protection order, DB or venue.

### 20.35 PF11.1 synthetic interrupted-recovery receipt

Under §§20.30–34 with the same three platform test paths, CI selection,
rollback and dependencies, exercise REC-01, POS-01, RECON-01 and API-01.
Bind a process interruption after a native fill to the same operation,
capture and protection assessment; run PF6.3 pure replay and project its
uncertainty through the existing PF7 recovery receipt. Test both fill
sizes, missing evidence, no automatic redispatch/cancel/resume and
stable replay. No real dispatch, DB, service, venue or startup. This
synthetic observation cannot substitute for durable recovery or G-CORE.

### 20.39 PF11.1 native synthetic hedged-leg isolation

Under §§20.23, 20.30–35 and the same §20.3 acceptance and rollback
boundaries (ENG-01, POS-01, EXEC-01, RISK-01, RECON-01), cover the
opposing-leg case absent from the native cash NETTING fixture. The
synthetic XEUR linear perpetual uses Nautilus HEDGING and a native
MARGIN account for futures simulation only. No launch of margin trading,
Binance connection, production strategy, live leverage or venue proof.

- Tests first: `tests/v4/platform/test_core_platform_e2e.py` and
  `tests/v4/platform/test_core_platform_adversarial.py`. Implement only
  `tests/v4/platform/fixtures/synthetic_hedging.py` for this fixture.
  Use real pinned BacktestEngine through the existing deterministic
  simulation runner, native risk and native order/position IDs. Verify
  opposing fills and targeted reduce-only against the same instrument,
  the other leg survives, native event linkage and no false protection.
  Never construct a second book, risk model or authoritative PnL.
- Keep §20.30 CI targets and add fixture lint under the same native lane.
  Use the same coordinator paths, native/no-adapter, PF3/PF4/PF6 tests,
  V4, docs, lock, independent review and exact-head gates. Keep real
  adapter, account, release and host qualification blocked.

### 20.41 PF11.1 synthetic native input admission

Under §§20.23, 20.30–35, 20.39–40; DATA-01, ENG-01, STR-01,
EXEC-01, OBS-01, FND-015. Risk: filling an order on missing, stale or
mislabelled data. The existing bar-only execution tests exercise a
specific native behavior, not PF2 readiness. Preserve them as such.

- First test `tests/v4/platform/test_core_platform_e2e.py` and
  `tests/v4/platform/test_core_platform_adversarial.py`. Extend only
  `tests/v4/platform/fixtures/synthetic_accounting.py` for the new
  fixture. Use the existing §20.30 CI selection, coordinator paths,
  reviews, regression, exact-SHA and rollback requirements.
- Bind the actual typed, ordered ALPHAUSD.XEUR quote and bar to the
  pinned native test requirements and independent synthetic digests.
  Evaluate PF2.2 before calling the native runner, with independently
  declared subscription bindings. Use the same accepted inputs through
  execution and PF3/PF5/PF7 projection. Mismatched timestamps, instrument,
  stream, payload, dependency, finality, warm-up or stale evidence must
  prevent native invocation. No readiness claim for any other path.
- This checks a fixed fixture, not a provider, authenticated catalog,
  account, strategy, venue, activation policy, live node or host. No
  change to M2B, acquisition, production code or runtime behavior.

#### 20.41.1 PF11.1 strategy-free fixture process

Within §§20.23, 20.30 and 20.41 (ENG-01, STR-01, GIT-01), address a
review finding: sharing an interpreter with M2B can carry strategy imports
into PF11 evidence. Keep the existing M2B and native tests, pinned sources,
job, non-eligibility and network isolation. Run the two PF11 modules in
a fresh Python process, deny external strategy imports and use a separate
temporary test directory. Preserve lint targets and propagate failures.

- First extend the existing native-lane assertion in
  `tests/v4/test_github_governance.py`, then adjust only that invocation
  in `.github/workflows/ci.yml`. Same coordinator paths and checks as
  §20.41, plus M2B CI contract and isolated shell syntax/selection probes.
  No settings changes, workflow dispatch, dependency acquisition or
  execution outside the approved fixture lane. Revert these changes
  only. This is import separation, not proof of a clean deployment.

### 20.43 PF11.1 native capture to restore inventory

Under §§20.23, 20.30–35, 20.41 (REC-01, ACCT-01, RECON-01, EXEC-01),
compare a synthetic backup boundary and independently replayed target
using the existing PF10.2/PF6.4 inventory comparator. Preserve exact
trade, order, fee, postings, attribution and balances. Reject missing
or duplicate facts, economic drift, uncertain commands and stop loss.
A synthetic checkpoint explicitly supplies PAUSED/KILLED and command
evidence. Never convert interrupted recovery to a safe checkpoint.

- RED first in `tests/v4/platform/test_core_platform_e2e.py` and
  `tests/v4/platform/test_core_platform_adversarial.py`. Extend only
  `tests/v4/platform/fixtures/synthetic_accounting.py`. Existing core
  CI selection, coordinator records, regressions and rollback as §20.30.
  No database, backup, live collection or restore. Matching inventories
  deny admission and restore authority; no host or G-CORE qualification.

### 20.52 PF11.1 native equity and performance cross-check

Under §§7.6, 20.23, 20.30 and 20.51 (ACCT-02, RECON-01, RISK-01),
connect fixed synthetic full and partial XEUR fills to the existing
segmented calculator. Require native wallet equity in USDT to tie to the
journal export before reporting this single synthetic mark. Verify a
fee-only drawdown as well as a gain. Reject detached or uncertain results.

- Test first in `tests/v4/platform/test_core_platform_e2e.py` and
  `tests/v4/platform/test_core_platform_adversarial.py`. Only extend
  `tests/v4/platform/fixtures/synthetic_accounting.py` plus coordinator
  documents and matching development pins. Existing core CI selection.
- No external flows, signed evidence, venue/account actions, extra
  calculator, API change or admission. Fresh fixed price and FX only.
  Use §20.30 regressions, independent review and exact-head checks;
  roll back only this test seam and its docs/pins. Not host qualification.

#### 20.54.1 PF11.1 native host test selection

Under §§20.23, 20.41.1 and 20.44 (GIT-01, ENG-01, EXEC-01), the
ordinary governance job can skip PF2.1's native configuration assertions
when Nautilus is missing. Select the PF2.1 module as well as the two
PF11 modules in the already native-enabled, network-isolated second
interpreter. Keep original selection, independent failure propagation,
pinned dependencies, lint and disabled strategy imports. Require the
native package in that process. This tests configuration, not node boot.

- First add active selection and disabled-line checks in
  `tests/v4/test_github_governance.py`, then extend only the existing
  fixture step in `.github/workflows/ci.yml`. Same coordinator paths,
  checks, review, CI and rollback as §20.41.1. Do not change job
  permissions, routing, settings, credentials, or execution authority.

### 20.60 PF11.1 — synthetic reconciliation command receipts

Under §§20.23, 20.30, 20.32–35, 20.59; EXEC-01, STR-02, RECON-01,
REC-01, API-01. The interrupted-recovery exercise does not join a
native full/partial fill, PF6 evidence, PF3.2 lifecycle CAS and PF7.1
command receipt. Risk: treating observation as permission to restart,
mistaking a terminal order for an open order, or losing open exposure.

Only `tests/v4/platform/test_core_platform_e2e.py`,
`tests/v4/platform/test_core_platform_adversarial.py`, then
`tests/v4/platform/fixtures/synthetic_accounting.py`, plan, guide, both
memories and development pins. Reuse existing native isolated CI targets.
Test first; require generation, account and native identity agreement,
stable command identity and no blind retry. Observe complete/uncertain
outcomes and retain the PF3.3 restart denial. Regress native, recovery,
receipt, docs and source gates, independent review and exact-head CI
at integration. Roll back only these test and documentation deltas and
pins. No runtime adapter, DB, actual commands, venue, new authority,
credentials, service, deployment or G-CORE claim. Approved; in progress.

### 20.68 PF11.1 unprotected native exposure through supervisor and alert checks

§§20.23, 20.30, 20.32–35, 20.60–65 and 20.67; POS-01, STR-02,
RISK-01, RECON-01, OBS-01, REC-01, API-01, FND-018. The native
synthetic interruption ends at a denied restart. Verify the same simulated
open exposure keeps entries denied through the supervisor
and a critical alert, including when the channel evidence passes.
Critical false restart or lost protection risk.

Only `tests/v4/platform/test_core_platform_e2e.py` and
`tests/v4/platform/test_core_platform_adversarial.py` first, then
`tests/v4/platform/fixtures/synthetic_accounting.py`, plan, operations
guide, memories and development pins. Same isolated native CI selection.
Check both IOC sizes, missing or conflicting pages, pending intent,
kill precedence and alert identity, failure and escalation. No fabricated
authority, signature, real delivery, collector, runtime supervisor,
activation or production exposure. Exercise only existing synthetic
fixtures, PF3/6/7/8 evaluators, browser-free offline regressions, source
lock, review, docs and exact CI at integration. Roll back only these test,
record and pin deltas. Not a host test or G-CORE gate. Approved; in progress.

### 20.70 PF11.1 synthetic capture boundary

Under §§20.23, 20.30, 20.41 and 20.52; ACCT-01, ACCT-02, ATTR-01,
RECON-01, DATA-01, REC-01. The fixed native replay accepted a different
commission corroborated by changed balances and realized PnL, producing
a different KNOWN net result. It also accepted detached inputs, an unknown
summary version and impossible order times. Critical false qualification risk.

Only `tests/v4/platform/test_core_platform_adversarial.py` and
`tests/v4/platform/test_core_platform_e2e.py` first, then
`tests/v4/platform/fixtures/synthetic_accounting.py`, plan, guide,
memories and development pins. Bind the two fixed IOC profiles and
admitted input shapes to existing native observations. Use known fixture
values, not a fee engine or new financial authority. Validate negative
recaptures, both positive profiles, focused and related suites, broad
regressions, docs, source lock, independent review and exact CI at
integration. Rollback only those test, record and pin changes. No live
source, execution, API, release, strategy or database changes. No runtime
qualification or G-CORE. Approved; in progress.

### 20.73 PF11.1 bind synthetic export to its journal

Under §§20.23, 20.30, 20.41, 20.52, 20.70; ACCT-01, ACCT-02,
ATTR-01, RECON-01, API-01. High false-positive risk: a balanced but
detached fee could change a known net projection with the same generation
and watermark. Missing events and mismatched ownership were accepted.

Only `tests/v4/platform/test_core_platform_e2e.py` and
`tests/v4/platform/test_core_platform_adversarial.py` first, then
`tests/v4/platform/fixtures/synthetic_accounting.py`, plan, guide,
memories and development pins. Check both fixed IOC profiles against a
fresh journal replay before projection. Use existing source capture,
journal, attribution, exact amount and calculator adapters. No signed
Spot root is inferred from a synthetic commission. Validate substituted
and missing evidence, rehashed drift, exact fee conservation, full and
partial controls, related tests, broad regression, docs, lock and
independent review. Exact CI at integration. Rollback just this fixture,
tests, records and pins. No production ledger, services, trading,
database or release actions. Approved; in progress.

### 20.75 PF11.1 native hedge commission attribution

Under §§20.23, 20.30, 20.39, 20.73–74; POS-01, ACCT-01/02,
ATTR-01, RECON-01, RISK-01. The opposing-leg smoke checks native
commissions but not the link to the journal. A closing buy belongs
to the short leg, not the long leg. Double posting, swapping trades or
counting the native fee-inclusive PnL as income would misstate costs.

First test `tests/v4/platform/test_core_platform_e2e.py` and
`tests/v4/platform/test_core_platform_adversarial.py`. Implement only
`tests/v4/platform/fixtures/synthetic_hedging.py` plus plan, guide,
memories and scoped development pins. Use the existing fixed simulated
perpetual only. Match native OrderFilled, execution observation and
position ID before passing the observed fee to the existing synthetic
futures journal and attribution functions. Compare rebuilt fees to native
wallet and PF5.2. No second book, independent rate calculation, fabricated
funding, signed source, full projection, trade admission or protection
claim. Reuse existing isolated native CI targets. Prove both reductions,
deterministic replay, mismatched leg/trade/cost and missing evidence
denial; run native, PF3–5, broader, docs, lock, independent reviews and
exact-head CI on integration. Roll back only these fixture, test, record
and pin deltas. No DB, venue, service, release, host, strategy port or
cutover actions. Not G-CORE. Approved; in progress.

#### 20.75.1 PF11.1 consistent duplicate trade replay

Within §20.75, test-only. Integration review showed the duplicate
summary case passed even without the pre-attribution duplicate guard;
the separate native mismatch was sufficient. In
`tests/v4/platform/test_core_platform_adversarial.py` require denial
before journal rebuild even when the reduction trade ID is repeated
consistently across the native fill, execution and summary. Keep the
existing disagreement test. Prove sensitivity with isolated in-memory
guard removal. Same checks, review, coordinator record and rollback as
§20.75. No change to the native runner, journal, fixture or authority.

### 20.80 PF11.1 native open hedge protection observation

§§20.23, 20.39, 20.46 and 20.75; ENG-01, EXEC-01, POS-01, RISK-01,
REC-01. A filled reduction does not establish resting protection. Exercise
accepted, untriggered native stop-market orders on the synthetic perpetual
in the offline BacktestEngine. Critical risk: attributing one stop to two
opposite legs. No strategy port, TradingNode, venue or durable operation.

- Test first in `tests/v4/platform/test_core_platform_e2e.py` and
  `tests/v4/platform/test_core_platform_adversarial.py`. Extend only
  `tests/v4/platform/fixtures/synthetic_hedging.py` and coordinator plan,
  guide, memories and development hashes. Existing selection. Keep the
  previous fills, reductions and accounting cases unchanged.
- Require a separate native cache binding to each open PositionId, correct
  closing side, reduce-only, matched quantity, trigger and acceptance.
  Use actual observations with the pure PF4.2 helper for both, one or
  neither leg. Preserve non-bypassed risk and no fabricated stop fills.
  Test exact duplicate and incomplete evidence. Compare independent
  repeat captures. This tests resting state in an isolated simulator,
  not stop execution, protection persistence, venue behavior or restart
  authority. No parallel order book or risk calculation.
- Run focused, related, core, dependency-light, docs, lock and broader
  regressions. Independent reviews and exact CI at integration. Revert
  only these changes and development pins. No database, service, live
  data, credential, exchange, deployment or external action.
  Approved; in progress.

#### 20.80.1 PF11.1 bind the observed stop target

Same authority, paths, rollback and checks as §20.80. The baseline
native order summary has position_id null for an unfilled accepted
stop, even with an actual cache link. Preserve that native value. Include
the native cache link, trigger and reduce-only state in the synthetic
actor projection before hashing. Require the matching capture before
projecting coverage; a changed or missing binding cannot qualify. Do
not change runner serialization, infer a target or construct protection
from reduction history.

#### 20.80.2 PF11.1 stop evidence consistency

Same test-only paths, review, checks and rollback. Independent reviewers
confirmed reduced native positions, altered side or quantity, missing or
canceled order evidence and even rehashed contradictions could inherit
the same synthetic result. Bind the exact run and the complete native
inventory to the recorded cache cut before consuming stop_links. Keep
the original simulator and PF4.2 helper unchanged. No authentication
or real-world protection claim.

#### 20.80.3 PF11.1 cross-check both native opening fills

Same scope as §20.80.2. A rehashed single-stop capture omitting the
opposite open position could hide exposure even with two opening fills.
Require exactly two distinct opening fill position IDs covering the
two open legs, LONG and SHORT. No assumption of a net position. Reject
missing or repeated opening evidence even after consistent rehash.

#### 20.80.4 PF11.1 fixed unreduced exposure cut

Same test-only paths, checks and rollback. Review confirmed a hidden
duplicate stop in the opening-order tuple and a smaller unprotected leg
without a reduction. For this fixed protection exercise require exactly
two opening orders, disjoint unique stop orders and complete fills equal
to the open quantities. Bind the capture generation before disposal.
Keep the independent market-reduction and fee cases separate.

#### 20.80.5 PF11.1 matching-generation negative controls

Test-only follow-up under §§20.23 and 20.80.2. Replacing the native
order and position projections with declared rows in memory still
passed nine negative cases because the digest guard ran first. In
`tests/v4/platform/test_core_platform_adversarial.py` only, supply the
new generation as well and assert the specific inventory or link
denial. Keep the separate generation test. No fixture or runtime edits.
Maintain plan, session log and matching pins. Repeat §20.80 checks,
reviews and rollback. No new operational authority.

### 20.81 PF11.1 capture native stop fills

Under §§20.23, 20.39 and 20.80; EXEC-01, POS-01, RISK-01, REC-01.
In a fourth synthetic bar crossing one or both resting stops the native
engine recorded three or four fills, yet the fixture projected only the
two opening executions. Missing a stop fill can obscure a closed leg.

- Test first in `tests/v4/platform/test_core_platform_e2e.py`. Limit
  the correction to `tests/v4/platform/fixtures/synthetic_hedging.py`,
  plan, guide, memories and exact development pins. Reuse selectors.
- Capture native fills by order identity. Prove opposite-leg isolation,
  one event per fill, remaining accepted protection, no risk bypass and
  deterministic repetition. Exercise both leg directions, both crossings
  and near misses. Do not infer fill order from serialized row order.
  The open-only protection and fee profiles must reject a closed leg.
- Check focused, platform, adjacent, core, dependency-light, broad, docs,
  lock, diff, independent review and exact CI at integration. Roll back
  only this fixture, test, documentation and pins. Test only. No new
  trigger policy, production or strategy change, TradingNode, DB, venue,
  credentials, runtime protection or real-world execution claim.
  Approved; in progress.

#### 20.81.1 PF11.1 surviving position and native event identity

Same test paths and gates. A repeated native event ID and a detached
position on the remaining side survived the first trigger assertions.
Check event ID equality against the native fill and uniqueness within
one run, exact surviving opening position ID, quantity, binding and
absence of a fill on each remaining stop. No change to the adapter.

#### 20.35.1 PF11.1 recovery receipt identity

REC-01, RECON-01, API-01. Under §§20.23, 20.30 and 20.35, test first
in `tests/v4/platform/test_core_platform_adversarial.py` and change only
`tests/v4/platform/fixtures/synthetic_accounting.py` plus the existing
guide, plan, memories and development pins. The same interruption must
not acquire a different idempotency key when its reconciliation evidence
changes. Bind to the original synthetic capture and native event, separate
from command and journal identities. Preserve the evolving replay and
uncertainty; no restart, dispatch or deduplication of observations.
Focused, native, documentation, lock, broad tests and independent review,
exact CI on later integration only. Same dependencies, risks, rollback
and exclusions as §20.35. Approved; in progress.

#### 20.35.2 PF11.1 synthetic recovery episode

REC-01, RECON-01, API-01. Same paths, CI, isolation, dependencies,
checks and rollback as §§20.35–20.35.1. Exercise PF6.2 between replay
and receipt, tying the synthetic observe-only intent to the original
native operation and event. Use synthetic restart/lease/CAS evidence
only. Complete inventory cannot resolve an unprotected exposure.
Reject a contradictory recovery result. Test both fill sizes, gaps,
receipt identity and no action. No actual durability, runtime, order
path, policy, lease or deployment. Approved; in progress.

#### 20.35.3 PF11.1 native cancellation evidence

Under §§20.23/30/35/79.4, EXEC-01, REC-01, RECON-01. In
tests/v4/platform/test_core_platform_adversarial.py distinguish a terminal
cancelled IOC remainder from a local race. Inject an earlier synthetic
CANCEL_ACK on the same operation before full and partial fills. Neither
proves the goal satisfied; retain STOPPED, no effects or redispatch.
No change to the PF6 replay policy. Same checks and rollback as §20.96.

#### 20.73.1 PF11.1 report completeness at the export boundary

Under §§20.23/30/73, ACCT-02, API-01. Test full and partial captures
with ordinary, stale and missing conversion evidence. Require all 19
rows to carry report status and detached reasons separately from
envelope freshness and individual metric state. Test-only in
tests/v4/platform/test_core_platform_e2e.py. Same checks as §20.96.

### 20.96 PF11.1 closed minute inputs through native synthetic execution

Under §§20.23/30/41/90.2, DATA-01, STR-01, ENG-01, EXEC-01, RISK-01,
ACCT-01/02, API-01, OBS-01. Critical false-admission risk. Before
integration require all PF0–PF10 corrections. Only the two §20.30
test suites, then their synthetic_accounting.py fixture. Bind one
fixed ALPHAUSD.XEUR observation to PF8 static validation with independent
request and evidence pins. Check every closed minute, including type,
timestamps, order, revisions and precise native values. Require native
BarBuilder to aggregate those five inputs into the actual §20.41 bar.
Require one synthetic fill, no risk bypass, 19 exports and 0.2244 net.
No live activation; the PF8 manifest is a data exercise, not attestation
of an installed strategy or deployed node.

Use the existing offline core fixture lane with production strategy
imports blocked. Execute:
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 NT_V3_NS_STRATEGIES_DIR=/dev/null python3 -B -c 'import sys; sys.modules["strategies"] = None; import nautilus_trader; import pytest; raise SystemExit(pytest.main())' -q -p no:cacheprovider tests/v4/platform/test_core_platform_e2e.py tests/v4/platform/test_core_platform_adversarial.py tests/v4/test_pf2_native_host.py --tb=short
Run Ruff, governance incl. selector mutations, shell syntax, documentation,
development lock, broad, independent review and exact-SHA CI. Revert
only the six scoped PF11 test/CI files and coordinator deltas/pins.
Approved; in progress. The synthetic slice cannot qualify G-CORE.
No real data acquisition, host, images, DB, exchange, credentials,
installation, strategy qualification, release, deployment or cutover.

#### 20.96.1 PF11.1 capture and test sensitivity

Under §§20.23/30/31.1/35.1/54.1/60/70/73.1/96; EXEC-01, REC-01,
ACCT-02, API-01, GIT-01. High risk of contradictory synthetic evidence.
Review found changed native initialization or protection could alter
recovery and lifecycle identity but leave PnL and correlation unchanged.

- First tests/v4/platform/test_core_platform_adversarial.py then
  tests/v4/platform/fixtures/synthetic_accounting.py. Require this
  fixed IOC profile's initialization at the interval end and NONE
  protection before attribution for both full and partial execution.
- In tests/v4/platform/test_core_platform_e2e.py check independent
  reason lists for the payload and every exported row. Demonstrate that
  an exporter sharing a list across rows after the first is detected.
- In tests/v4/test_github_governance.py require the reviewed fixture
  shell block as a whole: detect early exit, suppressed Ruff and
  PYTEST_ADDOPTS narrowing the run. No workflow change for this fix.
  Same verification and rollback as §20.96. Approved; in progress.

#### 20.96.2 PF11.1 untagged order event identity

Under §§20.23/31.1/35.1/60/70/96.1, EXEC-01, ATTR-01, REC-01.
High risk: a managed-protection tag on a NONE record or a position
side inferred after the fill can change a recovery key even when the
native correlation and financial results are unchanged.

- First tests/v4/platform/test_core_platform_adversarial.py, then
  tests/v4/platform/fixtures/synthetic_accounting.py. Require the exact
  seven-field native payload for this untagged spot IOC before attribution,
  and no position side on the order execution. Keep the observed LONG
  position distinct. Exercise both full and partial executions, including
  canonical reconstruction and additional or contradictory fields.
- Run PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 NT_V3_NS_STRATEGIES_DIR=/dev/null python3 -B -c 'import sys; sys.modules["strategies"] = None; import nautilus_trader; import pytest; raise SystemExit(pytest.main())' -q -p no:cacheprovider tests/v4/platform/test_core_platform_e2e.py tests/v4/platform/test_core_platform_adversarial.py tests/v4/test_pf2_native_host.py --tb=short -k fixed_ioc_payload, then
  the same regression, review, exact-CI and rollback gates as §20.96.
  Approved; in progress. No change to the adapter, hedge profile,
  native event IDs, operational controls or execution authority.

#### 20.94.3 PF11.1 — fixed hedged account inventory

Approved; in progress. §§20.23, 20.30, 20.81, 20.94–94.2; RECON-01,
REC-01, RISK-01, EXEC-01, POS-01, EXCH-01, V4-4.1. A comparison that
derives both sides from one capture can agree despite missing exposure.
Use the existing synthetic hedge script and an independently declared
expectation for this one deterministic two-leg scenario.

- Test first in `tests/v4/platform/test_core_platform_e2e.py` and
  `tests/v4/platform/test_core_platform_adversarial.py`. Only change
  `tests/v4/platform/fixtures/synthetic_hedging.py` for the fixture
  delta. Preserve the previous PF11 selection; update only the plan,
  guide, memories and matching pins. No new workflow job or runtime.
- Capture instrument IDs from the real native cache before disposal.
  Compare one account report, four orders, two fills, both positions
  and two protective links to fixed synthetic expectations. Reject
  unobserved, changed or foreign rows, missing cache and detached
  account state. Observe only; no inference of live protection.
- Run the hedge, platform, reconciliation, governance, broad, docs,
  Ruff, lock and diff checks in SESSION_MEMORY. Independent review
  and exact-head CI required after prerequisites. Roll back this
  fixture delta and scoped records only. No live venue or account
  evidence, authorization, release or G-CORE qualification.

#### 20.94.4 PF11.1 — native account and cache identity

Same scope, paths, gates and rollback as §20.94.3. Adversarial review
showed foreign-account native objects could preserve the normalized
reports. Check account IDs on opening and protection orders, order
events after initialization, positions and position events before
projecting the cut. Require an exact immutable tuple of cache strings.
Exercise both legs, foreign fills on otherwise unchanged orders and
same-account controls. Seed a second real instrument in the synthetic
cache and recompute every expected and observed report digest directly
to detect substitution. Synthetic comparison only; no activation.

#### 20.101 PF11.1 — synthetic hedged gross replay

Approved; in progress. §§7.2.1, 20.23, 20.94.4 and 20.99.3. ENG-01,
EXEC-01, POS-01, RISK-01, ACCT-01/02, ATTR-01, RECON-01. Equal and
opposite PnL must not hide absolute exposure. Test first in
`tests/v4/platform/test_core_platform_e2e.py` and
`tests/v4/platform/test_core_platform_adversarial.py`, then
`tests/v4/platform/fixtures/synthetic_hedging.py`. Update plan,
guide, memories and matching development pins only.

- Require the fixed independent account comparison and both native
  reduce-only stops. Tie the two opening fills, journal commissions,
  positions and wallet to one PF5.2 comparison. Supply a separate
  synthetic mark, policy, collateral assumption and proposed increase.
  Check below, equal and above the ceiling and detached evidence.
- Run the hedge, platform, PF5, governance, broad, docs, lock, Ruff,
  diff and independent review gates. Require exact CI after dependencies.
  Roll back only this fixture delta, records and pins. No PF5.3 admission,
  signed venue proof, margin model, risk mutation or G-CORE qualification.

#### 20.101.1 PF11.1 — wallet and fee provenance

Same scope, gates and rollback. Test-only correction in
`tests/v4/platform/test_core_platform_e2e.py`. Check opening and
observed balances, locked amount, native wallet identity, observation
time and independently recomputed payload digest. Tie both commission
times and payloads to the actual fills. Require sensitivity to six
in-memory substitutions; the three frozen policy pins alone cannot
authenticate the enclosing evidence. No calculator or fixture change.

#### 20.106 PF11.1 — initialized native proposal against PF5.3

Under §§20.23, 20.30 and 20.104–104.5, ENG-01, EXEC-01, RISK-01,
ACCT-02 and FND-008. Synthetic test only; depends on PF5.3 and the
§20.30 native fixture selection. A numeric conversion can erase order
precision and a local flag change can disagree with initialization.

- First tests/v4/platform/test_core_platform_e2e.py and
  tests/v4/platform/test_core_platform_adversarial.py, then
  tests/v4/platform/fixtures/synthetic_accounting.py. Same guide,
  plan, memory, development pins and rollback as §20.30.
- Observe initialized Nautilus limit orders against an independent
  fixed synthetic profile (one trader and strategy, plain GTC BUY,
  base quantity, 19 ms). Check original and current order state.
  Bind exact client, instrument, price and remaining quantity including
  scale to the existing PF5.3 comparison. No submission or mutation
  by the observer. Test client/product substitutions, numeric and
  precision changes, foreign profile, flags, altered events and denial.
- Run native and adjacent regressions, governance, docs, broad, lock,
  Ruff, independent review and exact CI after prerequisites. The test
  checks a fixture mapping, not conservative live pricing, strategy
  activation, a native risk decision or platform qualification.

#### 20.106.1 PF11.1 — exact native units and initialization evidence

Same scope, prerequisites, acceptance and rollback. Review reproduced
initialized quantities and prices whose raw units differ but format
to identical text. Require an exact raw and precision round trip for
current, remaining and initial quantities and price. Reject non-plain
initialization options. Independently snapshot order and event data
and raw units on success and rejection. Test fractional and one-unit
drift, near-zero values, type aliases and observer mutation. No claim
of authentication, executable pricing or permission to trade.

#### 20.106.2 PF11.1 — native type and identity fidelity

Same scope, prerequisites, acceptance and rollback. A numeric subtype
can control formatting and decoding; an identifier subtype can hide a
different event client. Require exact native types before comparison,
use native decoders and compare original and current identifiers
directly. Exercise price, quantity, combined and client substitutions;
observe client identity independently of the serialized display.
This is a test-only observer of a fixed initialized synthetic order.

PF10.3 §§20.120–120.1: implemented-verified offline for the role-owned
readiness listener at
`5498e2e92c03ef6040dade8a4a9bd2bd7426ceb8`. Both
[pull_request 52826215460](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52826215460) (attempt 1)
and [push 52826210025](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52826210025) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Curie approved eight frozen paths. Validation reproduced the 39
missing-listener failures before 39 focused, 727 combined and 2433
adjacent cases passed. All six validation checks matched isolation.
Isolated regression passed 7383 tests. Anonymous socket pairs and
simulated process identities do not qualify a real listener, service
startup, clean host, release or deployment.

#### 20.114 PF11.1 — require account coverage for synthetic Spot reconciliation

Under §§20.23, 20.30, 20.33, 20.35, 20.60, 20.68, 20.94–94.4 and
the same three §20.30 fixture/test paths. RECON-01, EXEC-01, POS-01,
RISK-01, REC-01, API-01. The Spot receipt could verify a page set while
account_coverage_complete was false. Entry stayed blocked, but that
receipt could conceal unrelated exposure.

- [x] Test both IOC profiles with and without quotes. Before the run
  build a separate fixed NETTING account script; compare normalized
  native account, order, fill and position records plus empty protection.
  Bind the fixed selection, generation and observed instrument cache.
- [x] A missing, different or incomplete account cut must not verify
  the receipt or restart. Preserve exposure and interruption evidence.
  No dispatch or authorization; an unprotected fill still blocks entry.
- [x] Integrate only after PF6.1 and prior PF11.1 prerequisites. Run
  strategy-free native and adversarial tests, governance, broader V4,
  docs, Ruff, lock, independent review and exact-head CI. Commands
  in SESSION_MEMORY. Roll back only this fixture/test change, records
  and pins. Implemented-verified offline. This does not prove live capture,
  source independence, authentication or cache freshness in production.

#### 20.114.1 PF11.1 — bind both sides to the fixed Spot profile

Same three paths, checks, scope and rollback. The first comparison
could accept a rewritten capture paired with a replacement inventory.
Rebuild the independent fixed script for the declared IOC size and feed
profile. Require exact types, generation and content before comparison.
Reject coherent replacement even when both sides agree. Recompute all
normalized native report digests in tests, and check a second real
unselected cache entry. No claim of authenticating arbitrary sources.

PF11.1 §20.30 and related synthetic harness through §20.106.2:
implemented-verified offline for the fixed native test profiles at
`73e3b40e8f428352b76ffbeb580239fb491f2849`. Both
[pull_request 52835894267](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52835894267) (attempt 1)
and [push 52835887773](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52835887773) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved twelve frozen paths. Isolated regression passed 8033
tests. Each hosted fixture job passed separate 1247 and 761 test
selections. Spot reconciliation here is page-only and minute data
uses a placeholder. These checks do not establish account coverage,
installed strategy identity, G-CORE, release or deployment.

#### 20.119 PF11.1 — source-bound synthetic minute validation

Under §§20.23, 20.30, 20.96, 20.114 and 20.116, ENG-01, STR-01/02,
DATA-01, EXEC-01, RISK-01, SEC-01, FND-008/015. The PF11 minute
exercise validated a PF8 data-only placeholder, not the PF0.4 actor
that produced the fill. Keep the real native engine and actor unchanged.

- [x] Test first in `tests/v4/platform/test_core_platform_e2e.py`
  and `tests/v4/platform/test_core_platform_adversarial.py`.
  Pin the synthetic actor source, constructor document, manifest and
  data cut. Reject substitutions before aggregation and check the
  actor factory and constructed inputs before the native simulation.
- [x] In `tests/v4/platform/fixtures/synthetic_accounting.py`
  pass the fixed actor file and in-memory constructor document to PF8
  source-bound validation. Use the checked quantity and require the
  actual bar type and instrument. No dynamic source import or new
  actor. Retain the single native fill and 19-row export tie-out.
- [x] Only after preceding corrections and PF11 fixtures: rerun native,
  adversarial, governance, docs, broad, Ruff, lock, independent review
  and exact-head CI. See SESSION_MEMORY for commands. Revert only these
  three task deltas, records and pins. Implemented-verified offline. This is
  test material, not installed config, runtime attestation, live entry,
  deployment or platform qualification.

#### 20.119.1 PF11.1 — guard sensitivity for the actor comparison

Same scope, checks and rollback. Test-only change in the adversarial
module. Substituting a recomputed identity pin, omitting the exact
quantity type, ignoring entry permission or skipping the target interval
comparison survived the original tests. Require all four regressions to
fail independently. Exercise matched replacements of both source records,
including coherent file and digest changes. The implementation is unchanged.

PF11.1 §§20.114–114.1 fixed Spot account reconciliation:
implemented-verified offline for the fixed native test profiles at
`ccd7af55e25a3e03338e0fa0901ca6bb6c4d24cd`. Both
[pull_request 52847346645](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52847346645) (attempt 1)
and [push 52847339665](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52847339665) (attempt 1)
passed at that exact head. Each passed all 16 selected steps in five
jobs: Classify baseline v2 CI route, Lint scripts + compose, Migration
test suite, m2b-fixture-contract and Accounting release contract.
Fermat approved nine frozen paths. Isolated regression passed 8075
tests. Each hosted fixture job passed separate 1247 and 803 test
selections. The four fixed Spot profiles compare native reports to an
independent script. This does not establish venue authentication,
installed strategy identity, G-CORE, release or deployment.

## GAP-01 evidence register

[Mandatory disposition and acceptance](#gap-01-follow-up-acceptance) govern this frozen audit snapshot.
All entries remain open for qualification. File IDs refer to the audited revision.
Use the path and case together for identity. Preserve mappings across renames.
The following excerpts record the original audit environment and findings.

The push ran at `2d0725c63cd4ec8061fd1da66ba37a95bbb4261e`. The PR accounting checkout used merge `04d16578d5dbd0b5ea4e67d5f53da6246d5004f7`. I checked [push job 164044410080](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52982280574/job/164044410080), [PR job 164044615525](https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/52982285999/job/164044615525) and their accounting evidence archives 18340157529 and 18340220005. The Python groups used quiet output. Both archives retain totals without per-node skip messages.

I recomputed ordinary-route selection from .github/workflows/ci.yml:759–917,1348–1374 and the Phase 1 commands in scripts/test-accounting-release.sh:20–46,2145–2153. Of 312 tracked platform Python test files, 144 have direct targets and 168 do not. The latter are 161 top-level, five migration and two V4 files. All 168 matched the earlier inventory. Tests, workflow and accounting lane script were unchanged since 1b00ada. This method counts directory targets. It does not establish absence of indirect coverage or include every native-core, browser or companion test.

I parsed all 168 source files (37,441 lines and 1,485 static test definitions) and attempted each separately with Python 3.12 and pytest 9.0.2 in disposable Linux namespaces. The project, pinned strategy checkout bb498649f9ecee152c397d2d7f8a731496609905 and legacy companion 6459d02e87c91940a77d3e11556e36595e1b28d8 were isolated from production. No network, live accounts, operator credentials or Docker socket were available. I supplied the pinned strategy import paths, temporary caches and isolated Python dependencies, including Alembic 1.20.1 and SQLAlchemy 2.1.10. The CLI deployment test used disposable writable overlay/log destinations and an empty synthetic home file. All 16 CLI cases passed on that rerun. Earlier setup failures are excluded from final totals. These are local file-level diagnostics. They do not prove production container compatibility, full-suite order independence, UI behavior or database correctness.

| Required primary gate | Files | Fully passing | Failed files | Partial | Only skips | Local pass / fail / skip records |
|---|---:|---:|---:|---:|---:|---|
| Required PR | 99 | 88 | 11 | 0 | 0 | 930 / 17 / 0 |
| Required isolated integration | 18 | 2 | 2 | 8 | 6 | 85 / 6 / 93 |
| Required release | 15 | 10 | 2 | 1 | 2 | 107 / 2 / 7 |
| Conditional on signed feature or product scope | 27 | 21 | 3 | 3 | 0 | 334 / 5 / 15 |
| Historical or replacement | 9 | 6 | 1 | 1 | 1 | 61 / 1 / 4 |
| **Total** | **168** | **127** | **19** | **13** | **9** | **1,517 / 31 / 119** |

Source SHA-256 values for the audit exports follow. The tables below carry the requirements directly.

- `168-files.csv` · `929e1043ef24a234d2e405d874b06ea60bdea5db39d35e569ac5185a00892a4f`
- `223-database-cases.csv` · `ab7f9c1c23cf870820f91a1f017b461750b6afb7c259ec063d0142550bb638c2`
- `NT-V4-CI-audit.md` · `7e6e0faeae33f46ed51e3338d83c1147aac749a07922ed30b2d6d7e7add7d1f1`
- `file-results.csv` · `09038bcd2ca97d5ef8146c5894d67a5ac7411ff9015fa0cfb5b5a641fc60f0e3`

### GAP-01 file register

P/F/S counts isolated pass, failure and skip records. Lines locate non-passing definitions or module skips.
The phase names the responsible acceptance checkpoint. The gate sets execution frequency.

| ID | File | Phase · gate | P/F/S | Lines | Observation | Mandatory disposition |
|---|---|---|---|---|---|---|
| 001 | `tests/migration/test_catalog_matches_generator.py` | A3 · Required PR | 1/0/0 | — | Passed | Regenerate the synthetic catalog and compare every committed input digest. |
| 002 | `tests/migration/test_demo_strategy_parity.py` | A3 · Required release | 1/0/0 | — | Passed | Run deterministic self-parity before accepting each strategy-specific replay. |
| 003 | `tests/migration/test_parity_artifact.py` | A3 · Required PR | 5/0/0 | — | Passed | Verify the parity artifact captures discrepancies and binds both versions. |
| 004 | `tests/migration/test_parity_harness_failure_modes.py` | A3 · Required PR | 19/0/0 | — | Passed | Reject incomplete, divergent or failing replays before accepting parity. |
| 005 | `tests/migration/test_template_placeholders.py` | A3 · Conditional | 2/0/0 | — | Passed | Run when publishing a strategy test template. Require a usable generated test. |
| 006 | `tests/test_a3_t1_7_chunks_2_5_router_carves.py` | A4 · Historical | 10/1/0 | 166 | The Manager line count exceeded the legacy 800-line ceiling. This measures layout, not behavior. | Retire the legacy file length ceiling only after route ownership and behavior are checked independently. |
| 007 | `tests/test_a3_t1_7_reports_router_carve.py` | A4 · Historical | 9/0/0 | — | Passed | Replace router placement assertions with complete report route and authorization coverage. |
| 008 | `tests/test_a3_t2_3_operator_marker_lock.py` | A2 · Required PR | 5/0/0 | — | Passed | Preserve the single writer policy including operator cleanup. Update the writer inventory deliberately. |
| 009 | `tests/test_a4_t1_v2_dashboard_removed.py` | A4 · Historical | 9/0/0 | — | Passed | Keep V2 removal evidence in migration history. Verify no retired entry point ships. |
| 010 | `tests/test_a4_t2_instrument_provider_sidecar.py` | A3 · Conditional | 10/0/0 | — | Passed | Require sidecar client and service contracts if that provider is selected. |
| 011 | `tests/test_a4_t4_overlay_helper.py` | A5 · Conditional | 9/0/0 | — | Passed | Validate deterministic overlay arguments where the release still consumes overlays. |
| 012 | `tests/test_a4_t6_health_monitor_internal_restart_alert.py` | A4 · Required release | 14/0/0 | — | Passed | Prove internal restarts generate an independent operator alert. |
| 013 | `tests/test_a4_t7_ops_runbook_v2.py` | A5 · Historical | 6/0/0 | — | Passed | Replace V2 runbook string checks with executable V4 recovery instructions. |
| 014 | `tests/test_a6_audit_remediation.py` | A4 · Required PR | 16/0/0 | — | Passed | Retain trust, fallback and secret isolation assertions for enabled services. Split retired structure checks. |
| 015 | `tests/test_a6_sidecar_mtls.py` | A4 · Conditional | 9/0/4 | 65, 80, 89, 102 | Synthetic sidecar certificates were not provisioned. | For an enabled sidecar, generate disposable certificates and require mutual authentication plus negative cases. |
| 016 | `tests/test_admin_runtime_probe_columns.py` | A2 · Required PR | 2/0/0 | — | Passed | Verify administrative metrics query current schema columns. |
| 017 | `tests/test_alembic_baseline_exists.py` | A2 · Required PR | 3/0/0 | — | Passed | Preserve baseline migration identity and immutable lineage. |
| 018 | `tests/test_assert_alembic_head_messages.py` | A2 · Required PR | 0/3/0 | 85, 118, 154 | An unresolved test DSN stopped the current SQLAlchemy probe before the three expected diagnostics. The fixtures patch psycopg2. | Supply a disposable test DSN and isolate the current SQLAlchemy connection boundary. Verify all three head diagnostics. |
| 019 | `tests/test_auto_remediation_killed_guard.py` | A3 · Required PR | 3/0/0 | — | Passed | A terminal kill must survive attempted automatic recovery. |
| 020 | `tests/test_auto_remediation_restart_baselines.py` | A3 · Required PR | 11/0/0 | — | Passed | Restart automation must preserve the trusted drawdown baseline. |
| 021 | `tests/test_b002_settings_load_bearing.py` | A4 · Required PR | 4/0/0 | — | Passed | Verify runtime settings actually govern the intended code path. |
| 022 | `tests/test_b003_gate_truth.py` | A3 · Required PR | 17/0/0 | — | Passed | Reject active configuration controls with no effective reader. |
| 023 | `tests/test_b0_safety_first_boot.py` | A3 · Required release | 20/0/0 | — | The earlier missing-module skips resolved with the pinned companion at the expected path. | Require fail-closed initial boot and check the installed strategy boot implementation. |
| 024 | `tests/test_b1_telegram_relay.py` | A4 · Conditional | 19/0/0 | — | Passed with a separate bytecode cache outside the source checkout. | If the relay ships, prove command authority, event integrity and kill behavior with synthetic messages. |
| 025 | `tests/test_backup_scheduler_cron_runtime.py` | A5 · Required release | 6/0/0 | — | Passed | Test that the scheduled backup runs and produces a restorable artifact. |
| 026 | `tests/test_binance_fetcher_settle_buffer.py` | A3 · Required PR | 5/0/0 | — | Passed | Exclude candles still inside the settlement buffer. |
| 027 | `tests/test_build_provenance.py` | A5 · Required PR | 7/0/0 | — | Passed | Require build identifiers and provenance on every supported image. |
| 028 | `tests/test_command_lifecycle_proof_tool.py` | A3 · Required PR | 2/0/0 | — | Passed | Exercise the command lifecycle proof against complete and incomplete evidence. |
| 029 | `tests/test_command_norm_vendor_sync.py` | A4 · Conditional | 3/0/0 | — | Passed | Require identical normalization semantics when a vendored relay copy ships. |
| 030 | `tests/test_command_projection_pg.py` | A2 · Required integration | 0/0/24 | 152, 171, 192, 209, 223, 236, 253, 266, 274, 313, 328, 363, 373, 407, 424, 444, 452, 461, 474, 486, 530, 546, 556, 567 | No Docker daemon for the command projection database. | Verify legal command projection transitions against a migrated disposable database. |
| 031 | `tests/test_command_projection_vocab_sync.py` | A2 · Required PR | 4/0/0 | — | Passed | Check command vocabulary compatibility across platform and strategy revisions. |
| 032 | `tests/test_core_log_query.py` | A4 · Required PR | 8/0/0 | — | Passed | Verify authorized log selection and bounded access to approved paths. |
| 033 | `tests/test_data_updater_funding_schedule.py` | A3 · Required PR | 2/0/0 | — | Passed | Match the funding schedule to the approved product configuration. |
| 034 | `tests/test_data_updater_startup_catchup.py` | A3 · Required PR | 11/0/0 | — | Passed | Recover missed updates without silently accepting stale observations. |
| 035 | `tests/test_dsn_provisioning.py` | A2 · Required PR | 10/0/0 | — | Passed | Check service-specific database configuration and identity separation. |
| 036 | `tests/test_dsn_resolver_drift.py` | A2 · Required PR | 6/0/0 | — | Passed | Detect resolver drift across deployed copies or use one verified implementation. |
| 037 | `tests/test_enqueue_command_behavioral.py` | A2 · Required integration | 0/0/3 | 114, 132, 141 | No Docker daemon for durable command tests. | Verify durable enqueue, validation and exactly one downstream intent. |
| 038 | `tests/test_enqueue_durable_command_nui_commands.py` | A2 · Required PR | 6/0/0 | — | Passed | Preserve the durable command write contract at Manager ingress. |
| 039 | `tests/test_enqueue_ensure_reducible_strip.py` | A3 · Required PR | 0/3/0 | 22, 31, 39 | The enqueue double rejects require_terminal_latch_reset. All three tests stop before the intended payload assertion. | Align the test double to the reviewed latch interface and verify external payloads cannot set internal reduction authority. |
| 040 | `tests/test_f001_portfolio_stats_upsert.py` | A2 · Required integration | 3/0/1 | 108 | No isolated PostgreSQL container reachable. | Prove idempotent portfolio snapshot updates under replay. |
| 041 | `tests/test_f003_atomic_command_claim.py` | A2 · Required integration | 3/0/2 | 121, 137 | No isolated PostgreSQL container reachable. | Race two consumers and require one successful claim. |
| 042 | `tests/test_f004b_positions_report_entry_ts.py` | A2 · Required integration | 3/0/1 | 79 | No isolated PostgreSQL container reachable. | Check positions reporting against current entry timestamps. |
| 043 | `tests/test_f005_query_indexes.py` | A2 · Required integration | 7/0/4 | 170, 197, 221, 238 | No isolated PostgreSQL container reachable. | Verify deployed read-path indexes on the candidate schema. |
| 044 | `tests/test_f006_operational_retention.py` | A2 · Required integration | 7/0/1 | 169 | No isolated PostgreSQL container reachable. | Verify retention boundaries preserve required financial and audit records. |
| 045 | `tests/test_fetch_data_catchup_grace.py` | A3 · Required PR | 7/0/0 | — | Passed | Exercise stale candle boundaries and startup catch-up. |
| 046 | `tests/test_fleet_restart_reboot_recovery.py` | A3 · Required release | 1/0/0 | — | Passed | Restart the isolated fleet and require explicit intent before activity. |
| 047 | `tests/test_fleet_restart_target_selection.py` | A3 · Required PR | 11/0/0 | — | Passed | Ensure restart targets cannot include unrelated strategies or accounts. |
| 048 | `tests/test_forbid_unknown_fields_coverage.py` | A4 · Required PR | 11/0/0 | — | Passed | Reject unsupported configuration fields on every active schema. |
| 049 | `tests/test_force_exit_command_routing.py` | A3 · Required PR | 8/0/0 | — | Passed | Require one active recipient for each authorized exit request. |
| 050 | `tests/test_force_exit_endpoint_nt_position_id.py` | A3 · Required PR | 6/0/0 | — | Passed | Require the correct native position identity on every exit. |
| 051 | `tests/test_front_page_table_sorting.py` | A4 · Conditional | 3/0/0 | — | Passed | Keep sorting checks for supported dashboard tables. |
| 052 | `tests/test_frontend_build.py` | A5 · Required release | 25/0/1 | 102 | Font directory absent. | Build the distributable UI and verify its asset inventory. Decide whether fonts are required. |
| 053 | `tests/test_http_errors.py` | A4 · Required PR | 6/0/0 | — | Passed | Require sanitized HTTP errors for operational failures. |
| 054 | `tests/test_i4_h1_order_events_tags.py` | A3 · Required PR | 18/0/0 | — | Passed | Preserve protective-order identity through order event projection. |
| 055 | `tests/test_identity_repair_manager_ui.py` | A4 · Required PR | 3/0/0 | — | Passed | Restrict identity repair to the authorized API and scoped records. |
| 056 | `tests/test_identity_repair_operator_runbook.py` | A6 · Required release | 7/0/0 | — | Passed | Require an independently usable recovery procedure with isolated evidence. |
| 057 | `tests/test_individual_strategy_pause_contract.py` | A3 · Required PR | 8/0/0 | — | Passed | Preserve per-strategy pause scope and pending order policy. |
| 058 | `tests/test_init_file_count.py` | A2 · Required PR | 1/0/0 | — | Passed | Replace counts alone with a versioned init inventory and approved changes. |
| 059 | `tests/test_initdb_bootstrap_invariants.py` | A2 · Required PR | 2/0/0 | — | Passed | Verify bootstrap prerequisites and migration order. |
| 060 | `tests/test_initdb_replay.py` | A2 · Required integration | 0/0/8 | 185, 239, 334, 394, 413, 434, 461, 488 | No Docker daemon for fresh database replay. | Rebuild each supported database path and compare constraints, roles and data. |
| 061 | `tests/test_int001_int002_mock_files_removed.py` | A4 · Historical | 5/0/0 | — | Passed | Replace old mock-file deletion checks with release asset provenance. |
| 062 | `tests/test_int005_v3tweakspanel_removed.py` | A4 · Historical | 5/0/0 | — | Passed | Preserve the retired panel record and verify obsolete controls remain unavailable. |
| 063 | `tests/test_int006_no_mock_logs.py` | A4 · Required PR | 3/0/0 | — | Passed | Require real log provenance and clear unavailable states. |
| 064 | `tests/test_int007_btc_regime_card_live.py` | A4 · Conditional | 2/1/0 | 31 | Regime display source no longer matches the literal store expression. | Verify accurate live regime display where supported. Avoid hard-coded component structure. |
| 065 | `tests/test_int008_heartbeat_chip_live.py` | A4 · Conditional | 3/0/0 | — | Passed | Test heartbeat and stale-state display for enabled dashboards. |
| 066 | `tests/test_int009_metadata_schema_wired.py` | A4 · Required PR | 4/0/0 | — | Passed | Show only settings actually editable in the active runtime. |
| 067 | `tests/test_int010_how_it_trades_live.py` | A4 · Conditional | 4/0/0 | — | Passed | Require correct strategy metadata if the explanation panel ships. |
| 068 | `tests/test_int012_error_boundary.py` | A4 · Required PR | 9/0/0 | — | Passed | Fail safely and visibly on component rendering errors. |
| 069 | `tests/test_int013_self_healing.py` | A2 · Required integration | 15/0/0 | — | Passed | Prove only authorized recovery preserves authoritative database facts. |
| 070 | `tests/test_int014_int016_self_heal_completion.py` | A4 · Required release | 12/1/0 | 63 | Expected watchdog thread name was absent. Thread liveness is unverified. | Verify freshness watchdog behavior and alerting independently of the thread name. |
| 071 | `tests/test_int015_promise_allsettled.py` | A4 · Required PR | 9/0/0 | — | Passed | Partial data failure must not produce a false healthy dashboard. |
| 072 | `tests/test_int016a_session_ttls.py` | A4 · Required PR | 9/0/0 | — | Passed | Validate bounded session lifetimes and revocation independently of configuration. |
| 073 | `tests/test_j_public_endpoints_smoke.py` | A4 · Required release | 0/0/5 | 48, 58, 65, 72, 86 | No isolated Manager or dev endpoint running. | Run public endpoint smoke checks only against an isolated candidate. |
| 074 | `tests/test_k_cutover_decommission.py` | A6 · Historical | 16/0/0 | — | Passed | Keep V2 retirement history separate. Require a dedicated V3 to V4 ownership rehearsal. |
| 075 | `tests/test_kill_switch_daemon_force_exit_payload.py` | A3 · Required PR | 52/0/0 | — | Passed | Verify kill daemon payload and target identity for every protective command. |
| 076 | `tests/test_kill_switch_flatten_mode.py` | A3 · Required PR | 7/0/0 | — | Passed | Preserve approved flatten semantics without implicit exposure changes. |
| 077 | `tests/test_kill_switch_pnl_units.py` | A3 · Required PR | 22/0/0 | — | Passed | Validate kill thresholds against correctly scaled PnL units. |
| 078 | `tests/test_kill_switch_recon_cleanup_exclusion.py` | A3 · Required integration | 6/0/1 | 221 | No isolated PostgreSQL container reachable. | Ensure cleanup trades do not distort the kill calculation. |
| 079 | `tests/test_kill_switch_restart_baselines.py` | A3 · Required PR | 11/0/0 | — | Passed | Protect lifetime loss limits across restarts. |
| 080 | `tests/test_kill_switch_terminal_state.py` | A3 · Required PR | 3/0/0 | — | Passed | Require safe handling of terminal and uncertain kill states. |
| 081 | `tests/test_log_dirs_match_strategies.py` | A5 · Required release | 2/1/0 | 77 | The fresh snapshot lacks the ns4dca-ctl log directory. Provisioning was not run. | Test fresh-host provisioning of writable log directories for the signed fleet. |
| 082 | `tests/test_manager_boot.py` | A4 · Required release | 0/0/1 | 47 | Module skipped during collection. No Manager endpoint running. | Replace whole-module unreachable skips with required isolated Manager boot and endpoint checks. |
| 083 | `tests/test_manager_image_structure.py` | A5 · Required PR | 8/0/0 | — | Passed | Verify the Manager image includes all required runtime packages. |
| 084 | `tests/test_manager_operator_commands.py` | A3 · Required PR | 4/0/0 | — | Passed | Bind reductions to the exact current position and authorized owner. |
| 085 | `tests/test_manager_paused_positions_managed.py` | A3 · Required PR | 2/0/0 | — | Passed | Preserve reconciliation and protection while entries are paused. |
| 086 | `tests/test_mixin_mro_canonical.py` | A3 · Conditional | 9/0/0 | — | Passed | Verify mixin order for strategies using that composition model. |
| 087 | `tests/test_nautilus_core_log_rotation.py` | A5 · Required release | 1/0/0 | — | Passed | Verify log rotation limits under sustained writes. |
| 088 | `tests/test_no_orphan_imports.py` | A5 · Required PR | 3/0/0 | — | Passed | Reject orphaned production imports at build time. |
| 089 | `tests/test_no_silent_import_error.py` | A5 · Required PR | 1/1/0 | 56 | The source scanner reported 13 untagged import fallbacks. Review each for required versus optional semantics. | Review each fallback and require required runtime imports to fail visibly. |
| 090 | `tests/test_no_stub_downgrades.py` | A2 · Required PR | 18/0/0 | — | Passed | Require supported rollback or explicit forward-only recovery evidence. |
| 091 | `tests/test_notifications_silence.py` | A4 · Required PR | 12/0/0 | — | Passed | Verify notification silencing cannot suppress required safety escalation. |
| 092 | `tests/test_ns4dca_marketdata_overlay.py` | A3 · Conditional | 2/0/0 | — | Passed | Require correct market-data mounts and authority for the selected S11 deployment. |
| 093 | `tests/test_nt_core_portfolio_projection_schema.py` | A2 · Required PR | 3/0/0 | — | Passed | Check portfolio projection keys and schema identity. |
| 094 | `tests/test_ntv3_cli.py` | A4 · Conditional | 22/0/0 | — | Passed | Verify current CLI target resolution where V3 management remains supported. |
| 095 | `tests/test_ntv3_cli_deploy.py` | A5 · Conditional | 16/0/0 | — | Passed with disposable overlay and log destinations and an empty synthetic home file. Earlier read-only attempt lacked these fixture prerequisites. | Exercise deployment validation and rollback using isolated temporary overlays and reviewed companion fixtures. |
| 096 | `tests/test_ntv3_cli_gen_template.py` | A5 · Conditional | 10/0/0 | — | Passed | Require valid generated templates when the generator is shipped. |
| 097 | `tests/test_ntv3_cli_lifecycle.py` | A4 · Conditional | 29/0/0 | — | Passed | Require authorized lifecycle operations and denial behavior for an enabled CLI. |
| 098 | `tests/test_ntv3_cli_list.py` | A4 · Conditional | 9/0/0 | — | Passed | Validate scoped fleet enumeration for enabled CLI access. |
| 099 | `tests/test_ntv3_cli_logs.py` | A4 · Conditional | 18/0/0 | — | Passed | Verify log redaction and scope for enabled CLI access. |
| 100 | `tests/test_ntv3_cli_status.py` | A4 · Conditional | 17/0/0 | — | Passed | Validate CLI health and freshness against authoritative evidence. |
| 101 | `tests/test_ntv3_cli_validate.py` | A3 · Conditional | 7/0/0 | — | Passed | Reject invalid strategy configurations through every supported CLI. |
| 102 | `tests/test_ntv3_dev.py` | A5 · Conditional | 29/0/0 | — | Passed | Require development mode isolation when development tooling is distributed. |
| 103 | `tests/test_nui_bridge_race_guard.py` | A3 · Required integration | 18/2/0 | 253, 451 | Source checks for conflict handling and mass status readiness disagree. Actual concurrent behavior remains unproved. | Race the bridge and trade writer and test native readiness. Prove one open record with no lost facts. |
| 104 | `tests/test_nui_capital_trade_journal.py` | A4 · Required PR | 9/0/0 | — | Passed | Tie dashboard capital and trade history to journal truth. |
| 105 | `tests/test_nui_core_log_display.py` | A4 · Conditional | 3/0/0 | — | Passed | Check asset-specific log presentation if the core log view ships. |
| 106 | `tests/test_nui_recovery_ops.py` | A3 · Required PR | 17/0/0 | — | Passed | Enforce allowlisted recovery and durable command decisions. |
| 107 | `tests/test_nui_recovery_ui_static.py` | A4 · Required PR | 5/0/0 | — | Passed | Verify UI recovery actions only target approved recovery endpoints. |
| 108 | `tests/test_nui_unknown_pnl_display.py` | A4 · Required PR | 2/1/0 | 33 | Expected unknown-PnL coverage literal was absent. Verify unknown versus zero using projections. | Unknown PnL must stay visibly unknown in all supported projections. |
| 109 | `tests/test_operator_drawdown_surfaces.py` | A3 · Required PR | 5/0/0 | — | Passed | Distinguish operator and lifetime drawdown in every risk surface. |
| 110 | `tests/test_operator_restart_baselines.py` | A3 · Required PR | 6/0/0 | — | Passed | Require independently established restart baselines for operator actions. |
| 111 | `tests/test_ops_hot_tier_trim_failloud.py` | A5 · Required release | 8/0/0 | — | Passed | Alert on failed hot-data trimming and preserve recoverability. |
| 112 | `tests/test_ops_operational_log_trim_failloud.py` | A5 · Required release | 4/0/0 | — | Passed | Verify operator alerts and retention when log trimming fails. |
| 113 | `tests/test_order_reconciler_classification.py` | A3 · Required PR | 14/0/0 | — | Passed | Classify protective, missing and foreign orders before taking action. |
| 114 | `tests/test_p1_05_role_separation_grants.py` | A2 · Required integration | 12/0/0 | — | Passed | Exercise permissions using each real candidate role on disposable data. |
| 115 | `tests/test_p1_jti_revoke_failclosed.py` | A4 · Required PR | 10/0/0 | — | Passed | Deny unauthorized decisions when revocation evidence is stale or unavailable. |
| 116 | `tests/test_p1_least_privilege.py` | A4 · Required PR | 9/1/0 | 79 | Legacy base Compose secret policy flagged Manager. Validate effective mounted roles separately. No credential inspection or exposure established. | Reconcile Manager secret references with signed role policy and verify effective permissions without reading secrets. |
| 117 | `tests/test_p1_safety_event_reject.py` | A4 · Required PR | 12/0/0 | — | Passed | Reject malformed safety events and preserve the prior stop state. |
| 118 | `tests/test_p1_trust_boundaries.py` | A4 · Required PR | 12/0/0 | — | Passed | Validate resolved network, storage and execution trust boundaries. |
| 119 | `tests/test_p1_wave_2_3.py` | A2 · Required PR | 18/1/0 | 70 | The expected Venue margin label changed. Split this check from the database and identity checks. | Separate seed idempotency and accounting semantics from legacy presentation assertions. |
| 120 | `tests/test_p2_02a_funding_adjustments_idempotent.py` | A2 · Required integration | 2/0/1 | 106 | No isolated PostgreSQL container reachable. | Replay funding adjustments and verify one economic effect. |
| 121 | `tests/test_p2_03_live_trades_numeric.py` | A2 · Required PR | 8/0/0 | — | Passed | Verify exact monetary values and numeric migration parity for trades. |
| 122 | `tests/test_p2_04_operational_numeric.py` | A2 · Required PR | 6/0/0 | — | Passed | Preserve numeric precision in operational tables and conversions. |
| 123 | `tests/test_p2_data_domain_conformance.py` | A2 · Required PR | 7/0/0 | — | Passed | Validate each active domain against the authoritative schema register. |
| 124 | `tests/test_p2_p3_polish_batch.py` | A4 · Historical | 1/0/3 | 87, 105, 127 | Legacy signing module was removed. Retire or replace its three stale assertions. | Replace deleted signing-module assertions with maintained signer conformance and approved error semantics. |
| 125 | `tests/test_pg_healer_portfolio_drift.py` | A2 · Required PR | 2/0/0 | — | Passed | Reject portfolio drift during cache rebuild and reconciliation. |
| 126 | `tests/test_pg_indexes_present.py` | A2 · Required integration | 0/0/21 | 116 | No isolated PostgreSQL DSN supplied. | Resolve the disposable database explicitly and check every required index. |
| 127 | `tests/test_pg_trade_writer.py` | A2 · Required PR | 27/0/0 | — | Passed | Preserve ownership, quantities and accounting integrity in trade persistence. |
| 128 | `tests/test_phase_i2_caseinsensitive_claim.py` | A3 · Required PR | 2/0/0 | — | Passed | Require exactly one command owner across daemon and actor delivery. |
| 129 | `tests/test_phase_i3_force_exit_404_guard.py` | A3 · Required PR | 3/0/0 | — | Passed | An unavailable target must never be treated as a successful exit. |
| 130 | `tests/test_phase_i_safety_tag_contract.py` | A3 · Required PR | 2/0/0 | — | Passed | Preserve safety order classification across execution and UI. |
| 131 | `tests/test_pnl_graph_truth_contract.py` | A4 · Required PR | 12/0/0 | — | Passed | Ensure graph values have authoritative scope, provenance and freshness. |
| 132 | `tests/test_portfolio_realized_pnl_graph.py` | A4 · Required PR | 6/0/0 | — | Passed | Reconcile realized PnL series to the financial journal. |
| 133 | `tests/test_pytest_baseline_health.py` | A1 · Required PR | 7/0/0 | — | Passed | Enforce collection health, dependency readiness and transparent skip handling. |
| 134 | `tests/test_rc001_instrument_provider_healthcheck.py` | A3 · Conditional | 10/0/0 | — | Passed | Require genuine data provider health if the sidecar is enabled. |
| 135 | `tests/test_reconciliation_report_health.py` | A3 · Required PR | 1/0/0 | — | Passed | Report incomplete open-order reconciliation as unready. |
| 136 | `tests/test_redis_aof_recovery.py` | A2 · Required integration | 1/4/0 | 98, 119, 131 | Docker was inaccessible in isolation. Four Redis recovery cases could not exercise the service. | Exercise Redis recovery in disposable storage and verify bounded repair or safe hold. |
| 137 | `tests/test_restart_drawdown_baseline_integration.py` | A3 · Required integration | 0/0/24 | 179, 224, 276, 323, 363, 410, 449, 477, 501, 526, 559, 582, 626, 707, 741, 886, 936 | No Docker daemon for restart drawdown tests. | Reconstruct drawdown across database restart without weakening lifetime controls. |
| 138 | `tests/test_restart_drawdown_baseline_provenance_integration.py` | A3 · Required integration | 0/0/1 | 226 | No Docker daemon for restart provenance. | Require provenance for every restored drawdown baseline. |
| 139 | `tests/test_restart_drawdown_baseline_schema.py` | A2 · Required PR | 9/0/0 | — | Passed | Validate migration constraints on restart risk state. |
| 140 | `tests/test_risk_engine_source_contract.py` | A3 · Required PR | 13/0/0 | — | Passed | Require native risk admission, identity and safety behavior on every path. |
| 141 | `tests/test_s3_event_log.py` | A3 · Conditional | 13/0/1 | 199 | No PostgreSQL DSN for event persistence. | Test real event persistence on an isolated database for an approved S3 deployment. |
| 142 | `tests/test_schema_migrations_drift.py` | A2 · Required PR | 58/0/0 | — | Passed | Reconcile the migration ledger against a reviewed version inventory. |
| 143 | `tests/test_sdk_command_lifecycle_helpers.py` | A3 · Required PR | 26/0/0 | — | Passed | Verify each command has an authorized lifecycle and terminal disposition. |
| 144 | `tests/test_sdk_ensure_reducible_for_force_exit.py` | A3 · Required PR | 5/0/0 | — | Passed | Recheck reduction constraints for emergency exits. |
| 145 | `tests/test_sdk_equity_drawdown_reporting.py` | A3 · Required PR | 7/0/0 | — | Passed | Preserve trusted equity and drawdown telemetry across sessions. |
| 146 | `tests/test_sdk_force_exit_cache_authoritative.py` | A3 · Required PR | 13/0/0 | — | Passed | Reconcile authoritative positions before issuing forced exits. |
| 147 | `tests/test_sdk_operator_retry.py` | A3 · Required PR | 13/0/0 | — | Passed | Authorize each retry and guard against repeated economic effects. |
| 148 | `tests/test_sdk_pause_persistence.py` | A3 · Required PR | 17/0/0 | — | Passed | Preserve pause state across reconnect and restart. |
| 149 | `tests/test_sdk_pnl_carryover.py` | A2 · Required PR | 5/0/0 | — | Passed | Verify exact PnL carryover from canonical numeric fields. |
| 150 | `tests/test_sdk_pre_session_pnl_source.py` | A2 · Required PR | 1/0/0 | — | Passed | Bind pre-session PnL to the shared trusted source. |
| 151 | `tests/test_sdk_smoke.py` | A4 · Historical | 0/0/1 | 34 | Module skipped at collection because the SDK client API was retired. | Supersede obsolete NTClient smoke expectations with a required current SDK client smoke test. |
| 152 | `tests/test_sdk_structured_command_logging.py` | A4 · Required PR | 2/0/0 | — | Passed | Retain structured, redacted command receipts with stable identity. |
| 153 | `tests/test_sec005_no_response_leakage.py` | A4 · Required PR | 2/1/0 | 55 | The response hygiene scanner flagged source matches. Confirm external response behavior on synthetic fixtures before classifying impact. | Verify generic response contracts on synthetic errors and review reported source matches. |
| 154 | `tests/test_sec007_audit_hash_chain.py` | A2 · Required integration | 8/0/1 | 148 | No Docker daemon for the audit chain integration. | Verify hash chain continuity, immutable history and independently retained checkpoints. |
| 155 | `tests/test_setup_host_dirs.py` | A5 · Required release | 6/0/0 | — | Passed | Prove host directories, ownership and permissions on both clean targets. |
| 156 | `tests/test_single_writer_live_trades.py` | A2 · Required PR | 2/0/0 | — | Passed | Preserve one authorized writer for economic records. |
| 157 | `tests/test_subaccount_baseline_v2_governance.py` | A1 · Required PR | 19/1/0 | 2121 | Current fleet pin bb49864 conflicts with historical expectation dabda68. Compare frozen and current workflows independently. | Restore full-history governance on both routes and separate historical from approved runtime pins. |
| 158 | `tests/test_sync_schema_migrations_stability.py` | A2 · Required PR | 3/0/0 | — | Passed | Require deterministic migration synchronization without modifying history. |
| 159 | `tests/test_telegram_strategy_config_nonsparse.py` | A4 · Conditional | 1/0/10 | 121 | No test PostgreSQL DSN for Telegram configuration. | With Telegram enabled, validate complete strategy configuration against isolated PostgreSQL. |
| 160 | `tests/test_trade_exit_schema_fix.py` | A2 · Required PR | 77/0/0 | — | Passed | Validate exit attribution, fees and realized values across supported schemas. |
| 161 | `tests/test_trade_utils_live_truth.py` | A2 · Required PR | 2/0/0 | — | Passed | Reject stale or synthetic trade facts from authoritative financial views. |
| 162 | `tests/test_w_gate_registry_uniformity.py` | A3 · Required PR | 9/3/0 | 71, 94 | Tests reference absent S2 and S7 strategy configurations. Resolve against signed release membership. | Derive gate coverage from the approved fleet and preserve negative cases for absent configurations. |
| 163 | `tests/test_w_strategy_id_agreement.py` | A3 · Required PR | 1/1/0 | 62 | The test expects ten active overlays and found one. Overlay count is not fleet authority. | Match strategy identity across all release inputs without assuming ten active overlays. |
| 164 | `tests/test_wave4_cleanup.py` | A4 · Conditional | 10/2/0 | 57, 82 | Two legacy source substrings could not be located. Verify telemetry behavior in the current implementation. | Test current telemetry and safe null handling for shipped views. Retire obsolete function-name assumptions. |
| 165 | `tests/test_yaml_from_dataclass.py` | A3 · Conditional | 65/2/0 | 948 | Two generation cases expect S2 and S7 modules absent at the selected strategy revision. | Validate generated YAML against each approved strategy class if generation remains supported. |
| 166 | `tests/test_yaml_matches_dataclass.py` | A3 · Required PR | 8/1/0 | 73 | Discovered seven strategy tags instead of the expected roster. Use signed fleet membership and per-version schema checks. | Require complete configuration-to-class parity on the signed roster and reject undeclared entries. |
| 167 | `tests/v4/test_compose_safety.py` | A5 · Required PR | 10/0/0 | — | Passed | Run Compose isolation and production-safety assertions on every relevant change. |
| 168 | `tests/v4/test_nautilus_patch_audit.py` | A5 · Required PR | 18/0/0 | — | Passed | Bind the native patch register to the exact pristine baseline and verified build. |

### GAP-01 failure register

**GAP-07 identity rule.** Reserve bare F01–F11 for the original audit. The table maps each
historical failure alias from the ca4e853 GAP-01 register to its unique canonical ID.
Import an alias only with that register identity and matching file, line and case.
Require 31 unique mappings and independent disposition of all 11 original findings.
Reject ambiguous aliases, missing rows and substituted receipts. A Manager line-count
result cannot close the original F01 writer-exclusivity finding.

Apply the family requirements together with each file's disposition. Register IDs in the first table are file IDs.

| Register IDs | What was observed | Required next evidence |
|---|---|---|
| 157 | The historical governance test still expects dabda68 at line 2304 and fails at 2312. V4 checks and the actual lock use bb49864. | Preserve historical authority in a frozen fixture. Test current pins, checkout and tree against independent policy. Run both suites with full history on both routes, including the assertions following the first failure. |
| 39, 103 | The enqueue double rejects a newer latch argument. Bridge source assertions for conflict handling and native readiness disagree. | Restore a faithful test interface. Exercise concurrent writer delivery and incomplete native evidence in isolation. Require one durable effect, no unauthorized reset and no approval on unknown state. A source string mismatch does not demonstrate a duplicate order. |
| 89, 116, 153 | Source checks flagged unclassified import fallbacks, Manager in a legacy Compose secret policy, and potential error serialization. | Independently check required import failure behavior, resolved service grants and sanitized responses with synthetic data. No credential exposure or exploit was established. |
| 18, 81, 136 | Three Alembic tests stopped at the missing DSN before the intended diagnostics. A fresh snapshot lacked a log directory. Four Redis cases could not reach Docker. | Test the current connection boundary with disposable fixtures. Provision clean-host directories and run Redis recovery with throwaway storage. Do not weaken readiness on failure. |
| 162, 163, 165, 166 | S2/S7 expectations, a ten-overlay assertion and the roster differ from the selected companion and active overlay set. | Use an independently approved versioned fleet, rendered deployment and per-strategy hashes. Test missing/extra identities and mismatched configs. Never accept the discovered roster solely because tests would then pass. |
| 6, 64, 70, 108, 119, 164 | Legacy line count, label, thread name and source-fragment checks failed. | Separate implementation trivia from the real contract. Verify endpoint behavior, unknown versus zero PnL, independent watchdog alerting, telemetry and financial projections. Preserve safety assertions while replacing obsolete literals. |

Of 119 skip records, two are entire modules, IDs 82 and 151. The former needs an isolated running Manager. The latter targets a retired SDK surface and needs a current client smoke test. Missing disposable databases, certificates and endpoints explain additional skips. Provision synthetic fixtures instead of live credentials. IDs 167–168 and 27 passed locally but remain foundation-route-only in the reviewed CI. All five migration files passed locally. Add their applicable contracts to ordinary CI.

| Failure | Legacy alias | File ID | Line | Case |
|---|---|---|---|---|
| GAP-01/FAIL-01 | ca4e853/GAP-01/F01 | 006 | 166 | `test_manager_loc_below_canonical_target` |
| GAP-01/FAIL-02 | ca4e853/GAP-01/F02 | 018 | 85 | `test_case_a_db_head_none_says_run_stamp` |
| GAP-01/FAIL-03 | ca4e853/GAP-01/F03 | 018 | 118 | `test_case_b_db_head_unknown_says_rolled_back` |
| GAP-01/FAIL-04 | ca4e853/GAP-01/F04 | 018 | 154 | `test_case_c_db_head_mismatch_says_upgrade` |
| GAP-01/FAIL-05 | ca4e853/GAP-01/F05 | 039 | 22 | `test_external_payload_flag_is_stripped` |
| GAP-01/FAIL-06 | ca4e853/GAP-01/F06 | 039 | 31 | `test_kwarg_sets_the_flag` |
| GAP-01/FAIL-07 | ca4e853/GAP-01/F07 | 039 | 39 | `test_external_flag_stripped_even_when_kwarg_false` |
| GAP-01/FAIL-08 | ca4e853/GAP-01/F08 | 064 | 31 | `test_aggkpi_reads_live_regime` |
| GAP-01/FAIL-09 | ca4e853/GAP-01/F09 | 070 | 63 | `test_014_manager_starts_watchdog_thread` |
| GAP-01/FAIL-10 | ca4e853/GAP-01/F10 | 081 | 77 | `test_overlay_set_matches_logs_dirs` |
| GAP-01/FAIL-11 | ca4e853/GAP-01/F11 | 089 | 56 | `test_no_silent_import_error_grep_gate` |
| GAP-01/FAIL-12 | ca4e853/GAP-01/F12 | 103 | 253 | `test_phase_2_5_pg_trade_writer_log_trade_open_uses_on_conflict` |
| GAP-01/FAIL-13 | ca4e853/GAP-01/F13 | 103 | 451 | `test_cold_start_guard_time_escape_uses_mass_status_signal` |
| GAP-01/FAIL-14 | ca4e853/GAP-01/F14 | 108 | 33 | `test_capital_and_portfolio_pnl_ui_labels_usdt_limit_and_coverage` |
| GAP-01/FAIL-15 | ca4e853/GAP-01/F15 | 116 | 79 | `test_no_binance_secret_on_any_base_compose_service` |
| GAP-01/FAIL-16 | ca4e853/GAP-01/F16 | 119 | 70 | `test_019_aggkpi_renamed_labels` |
| GAP-01/FAIL-17 | ca4e853/GAP-01/F17 | 136 | 98 | `test_guard_repairs_only_small_invalid_tail_after_preserving_copy[truncated-resp]` |
| GAP-01/FAIL-18 | ca4e853/GAP-01/F18 | 136 | 98 | `test_guard_repairs_only_small_invalid_tail_after_preserving_copy[format-error]` |
| GAP-01/FAIL-19 | ca4e853/GAP-01/F19 | 136 | 119 | `test_guard_refuses_oversized_tail_without_mutating_aof` |
| GAP-01/FAIL-20 | ca4e853/GAP-01/F20 | 136 | 131 | `test_guard_holds_unhealthy_process_instead_of_crash_looping` |
| GAP-01/FAIL-21 | ca4e853/GAP-01/F21 | 153 | 55 | `test_no_raw_exception_in_manager_responses` |
| GAP-01/FAIL-22 | ca4e853/GAP-01/F22 | 157 | 2121 | `test_baseline_pr_route_is_static_and_candidate_main_push_is_blocked` |
| GAP-01/FAIL-23 | ca4e853/GAP-01/F23 | 162 | 71 | `test_strategy_yaml_declares_all_canonical_gate_toggles[S2_ZvwapStrategy_Binance]` |
| GAP-01/FAIL-24 | ca4e853/GAP-01/F24 | 162 | 71 | `test_strategy_yaml_declares_all_canonical_gate_toggles[S7_VisionDonchianChand_Binance]` |
| GAP-01/FAIL-25 | ca4e853/GAP-01/F25 | 162 | 94 | `test_all_ten_production_yamls_discovered` |
| GAP-01/FAIL-26 | ca4e853/GAP-01/F26 | 163 | 62 | `test_all_ten_overlays_discovered` |
| GAP-01/FAIL-27 | ca4e853/GAP-01/F27 | 164 | 57 | `test_030_per_container_stats_concurrent_with_timeout` |
| GAP-01/FAIL-28 | ca4e853/GAP-01/F28 | 164 | 82 | `test_030_list_containers_includes_cpu_and_ram` |
| GAP-01/FAIL-29 | ca4e853/GAP-01/F29 | 165 | 948 | `test_real_strategy_config_extracts_per_strategy_field_floor[S2-path3-ZvwapStrategyConfig-30]` |
| GAP-01/FAIL-30 | ca4e853/GAP-01/F30 | 165 | 948 | `test_real_strategy_config_extracts_per_strategy_field_floor[S7-path8-VisionDonchianV1_2_Chand_NTConfig-30]` |
| GAP-01/FAIL-31 | ca4e853/GAP-01/F31 | 166 | 73 | `test_fleet_discovery_matches_expected_roster` |

### GAP-01 database register

**Confirmed mechanism.** [tests/test_initdb_replay.py:49–75](https://github.com/neelmusic11/Nautilus_Trader_V3/blob/2d0725c/tests/test_initdb_replay.py#L49-L75) selects NT_V3_PG_IMAGE or defaults to nt-v3-postgres:16-pgbr. The shared prerequisite helper skips if the Docker CLI is absent (line 67), daemon version check fails (69), or PostgreSQL image inspection returns nonzero (71). A separate Manager image check can skip at lines 108–112. For example, tests/accounting/test_012_accounting_journal.py:537–540 checks prerequisites before reaching the journal fixture. A skipped fixture gives no verdict on its underlying assertions.

**Strongest runner explanation.** The accounting runner built Manager before Python. [scripts/test-accounting-release.sh:2145–2153](https://github.com/neelmusic11/Nautilus_Trader_V3/blob/2d0725c/scripts/test-accounting-release.sh#L2145-L2153) runs the Phase 1 Python groups before the PostgreSQL build at lines 2263–2274. The script uses nt-v3-accounting-postgres-test with the short revision tag. NT_V3_PG_IMAGE is scoped to the UI subprocess. Phase 2 Python runs at 2109–2128 before its own build at 2129–2139. Even when a Phase 1 image remains on the runner, the default Python lookup uses another tag. No build or selection of the default tag appears in either accounting log. The runner's other Docker builds succeeded. A missing or unselected PostgreSQL image is therefore the most likely common cause. The archived output cannot conclusively distinguish it from another prerequisite failure at the time of the tests.

| Group | CI passed | CI skipped | Push log lines | PR log lines |
|---|---:|---:|---|---|
| Phase 1 Manager, SDK and schema | 974 | 200 | 2361–2384 | 2372–2395 |
| Phase 1 safety | 287 | 23 | 2393–2398 | 2404–2409 |
| Phase 2 journal | 10 | 27 | 3506–3507 | 3514–3515 |
| Phase 2 calendar | 16 | 5 | 3521–3522 | 3529–3530 |
| Phase 2 coordinator | 85 | 1 | 3526–3528 | 3534–3536 |

The push log shows Manager at 2292, the PostgreSQL build command at 3295 and the scoped UI override at 3376. The PR lines are 2303, 3303 and 3384. Phase 2 overrides occur at 3568 and 3576 respectively. The seven deliberate Phase 1 deselections were excluded from the comparison.

**Controlled verification.** I ran the same Phase 1 selection and three repeated Phase 2 groups twice. Without a Docker daemon all 223 distinct nodes reported the line 69 guard. In a second diagnostic run a temporary Docker command double acknowledged only the version probe and rejected inspection of the default PostgreSQL tag. All 223 reported the line 71 image guard. This simulation reached no database. The same 33 repeated Phase 2 cases matched in both comparisons. I compared the position of every pass and skip marker with the two raw logs. All 1,628 result positions per event agreed in order. Both conditions yielded an identical pattern, which is why the specific historical runner message cannot be recovered from that pattern alone.

The earlier inventory's 223 IDs matched exactly. The two events each contain **256 database skip occurrences** spanning 223 distinct reproduced cases. The other 20 of the previously reported 276 occurrences concern native dependencies and secret fixtures. The 119 skip records from the separate 168-file exercise must not be added to those CI figures.

### Database scope that must pass

Require all 223 cases or independently approved equivalent replacements on isolated PostgreSQL. The inventory covers 16 files. The largest groups are 80 reservation and concurrency cases, 27 journal cases, 23 identity-repair cases, 20 PnL attribution cases, 18 strategy accounting cases, 13 fixed-capital cases and 12 reset-allocation cases. The remaining 30 cover observation, transfer schema and atomicity, epoch ingestion and progress, fill and funding attribution, calendar and coordinator behavior. Run the 33 repetitions in their assigned phase and retain distinct receipts. No live account, production database or exchange permission is necessary.

Use the file heading followed by `::` and the exact case below to reconstruct the pytest node.
All rows require isolated integration evidence. The phase column refers to accounting script phases.


**`tests/accounting/test_011_accounting_observation.py` · Initial observation and legacy adoption**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB001 | 466 | `test_live_approved_epoch_bootstrap_is_only_coordinator_epoch_write` | 1 |
| DB002 | 532 | `test_live_catalog_constraints_privileges_and_safe_downgrade` | 1 |
| DB003 | 421 | `test_live_marketdata_reader_has_no_accounting_privileges` | 1 |
| DB004 | 444 | `test_live_pool_identity_is_immutable_but_health_is_mutable` | 1 |
| DB005 | 338 | `test_live_rejects_cross_pool_epoch_and_baseline_links` | 1 |
| DB006 | 432 | `test_live_retains_repeated_unchanged_observations` | 1 |
| DB007 | 179 | `test_live_upgrade_refuses_hostile_preexisting_accounting_role` | 1 |
| DB008 | 369 | `test_live_validates_exact_baseline_snapshot_evidence` | 1 |

**`tests/accounting/test_012_accounting_journal.py` · Financial journal, startup, ownership and upgrade**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB009 | 422 | `test_live_012_upgrade_binds_legacy_epoch_from_confirmed_environment[Asia/Dubai]` | 1 + 2 |
| DB010 | 422 | `test_live_012_upgrade_binds_legacy_epoch_from_confirmed_environment[UTC]` | 1 + 2 |
| DB011 | 504 | `test_live_012_upgrade_preserves_protected_metadata_over_environment_mismatch` | 1 + 2 |
| DB012 | 473 | `test_live_012_upgrade_refuses_missing_or_invalid_environment_atomically` | 1 + 2 |
| DB013 | 2091 | `test_live_all_accounting_money_rejects_nonfinite_and_preserves_zero` | 1 + 2 |
| DB014 | 1192 | `test_live_compensation_is_unique_and_exact_posting_inverse` | 1 + 2 |
| DB015 | 1794 | `test_live_concurrent_source_replay_is_idempotent_and_event_time_immutable` | 1 + 2 |
| DB016 | 1017 | `test_live_downgrade_refuses_environment_bound_rebind_and_is_atomic` | 1 + 2 |
| DB017 | 953 | `test_live_downgrade_refuses_fresh_environment_bound_pool_and_is_atomic` | 1 + 2 |
| DB018 | 1955 | `test_live_entry_authorization_locks_epoch_against_block_or_close_race` | 1 + 2 |
| DB019 | 1834 | `test_live_entry_authorization_requires_healthy_exact_active_epoch` | 1 + 2 |
| DB020 | 1093 | `test_live_hostile_default_acls_are_scrubbed_and_membership_fails_closed` | 1 + 2 |
| DB021 | 2292 | `test_live_journal_invariants_catalog_grants_and_safe_downgrade` | 1 + 2 |
| DB022 | 1573 | `test_live_manager_reads_only_durable_complete_spot_universe_coverage` | 1 + 2 |
| DB023 | 2265 | `test_live_postings_have_journal_event_lookup_index` | 1 + 2 |
| DB024 | 1866 | `test_live_reconciliation_binds_fresh_exact_signed_snapshot_evidence` | 1 + 2 |
| DB025 | 1374 | `test_live_reset_activation_is_one_transaction_and_starts_blocked` | 1 + 2 |
| DB026 | 2198 | `test_live_reset_preview_expiry_is_finite_future_and_bounded` | 1 + 2 |
| DB027 | 1305 | `test_live_reset_preview_state_machine_binds_single_use_cas` | 1 + 2 |
| DB028 | 1238 | `test_live_spot_bootstrap_accepts_cash_and_creates_only_null_reconstruction` | 1 + 2 |
| DB029 | 2015 | `test_live_spot_non_usdt_snapshot_reconciliation_preserves_asset_domain` | 1 + 2 |
| DB030 | 1613 | `test_live_spot_reset_loads_immediately_with_exact_quantities_and_unknown_basis` | 1 + 2 |
| DB031 | 1715 | `test_live_spot_reset_rejects_nonconserving_signed_balance_before_epoch_change` | 1 + 2 |
| DB032 | 2044 | `test_live_stale_snapshot_is_evidence_but_never_healthy_or_authorizing` | 1 + 2 |
| DB033 | 708 | `test_live_uid_rebind_is_limited_to_empty_reconstructing_legacy_pool` | 1 + 2 |
| DB034 | 888 | `test_live_v1_uid_rebind_rejects_active_baseline_authority` | 1 + 2 |
| DB035 | 787 | `test_live_v1_uid_rebind_retires_raw_reconstruction_without_mixing` | 1 + 2 |

**`tests/accounting/test_013_accounting_transfer_event_type.py` · Transfer event schema**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB036 | 67 | `test_live_downgrade_restores_literal_cash_type_guard` | 1 |
| DB037 | 31 | `test_live_transfer_source_authorizes_only_pool_transfer` | 1 |

**`tests/accounting/test_014_strategy_accounting.py` · Strategy accounting and attribution**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB038 | 874 | `test_live_accounting_manager_can_execute_both_projection_modes` | 1 |
| DB039 | 1371 | `test_live_active_allocation_requires_display_prerequisites` | 1 |
| DB040 | 1293 | `test_live_active_allocation_uses_epoch_baseline_and_rounding_residual` | 1 |
| DB041 | 993 | `test_live_allocations_claim_conflicts_and_populated_downgrade_refusal` | 1 |
| DB042 | 575 | `test_live_attribution_compensation_requires_commit_time_state_parity` | 1 |
| DB043 | 893 | `test_live_capital_transfer_correction_does_not_rank_as_strategy_loss` | 1 |
| DB044 | 1435 | `test_live_claim_conflicts_normalize_pool_and_instrument_case` | 1 |
| DB045 | 1571 | `test_live_empty_downgrade_restores_legacy_contract_and_reupgrade` | 1 |
| DB046 | 406 | `test_live_fill_evidence_and_attribution_are_exact_idempotent_and_least_privilege` | 1 |
| DB047 | 344 | `test_live_funding_adjustment_merges_after_exact_and_fails_on_conflict` | 1 |
| DB048 | 305 | `test_live_funding_evidence_enriches_legacy_row_without_losing_pnl` | 1 |
| DB049 | 254 | `test_live_funding_fee_leg_append_is_exact_protected_and_idempotent` | 1 |
| DB050 | 944 | `test_live_legacy_order_insert_survives_but_financial_columns_are_guarded` | 1 |
| DB051 | 1462 | `test_live_replay_identity_is_pool_and_instrument_scoped` | 1 |
| DB052 | 690 | `test_live_strategy_role_records_idempotent_decimal_intent_and_reads_shadow_snapshot` | 1 |
| DB053 | 1689 | `test_live_upgrade_backfills_pre014_spot_sibling_source_evidence` | 1 |
| DB054 | 1647 | `test_live_upgrade_maps_legacy_claim_to_both_wildcard_without_losing_audit_fields` | 1 |
| DB055 | 1728 | `test_live_upgrade_rejects_pre014_spot_sibling_without_exact_source` | 1 |

**`tests/accounting/test_015_nui_pnl_misattribution.py` · PnL attribution and projection bounds**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB056 | 772 | `test_live_core_sources_are_classified_but_never_strategy_authority` | 1 |
| DB057 | 620 | `test_live_date_override_uses_all_time_ownership_for_conflict_only` | 1 |
| DB058 | 574 | `test_live_exact_core_mismatch_is_diagnostic_only_and_keeps_owned_value` | 1 |
| DB059 | 756 | `test_live_latest_core_tie_is_broken_by_snapshot_id` | 1 |
| DB060 | 816 | `test_live_legacy_projection_ignores_signed_account_tables` | 1 |
| DB061 | 694 | `test_live_mixed_open_rows_never_expose_partial_arithmetic_subtotals[mixed-missing-cost-False-expected_mark_notional1-missing entry/stake cost basis]` | 1 |
| DB062 | 694 | `test_live_mixed_open_rows_never_expose_partial_arithmetic_subtotals[mixed-missing-quantity-True-None-missing quantity]` | 1 |
| DB063 | 418 | `test_live_nonzero_core_open_values_with_zero_open_evidence_names_open_trades` | 1 |
| DB064 | 396 | `test_live_nonzero_core_realized_with_zero_closed_evidence_names_closed_trades` | 1 |
| DB065 | 441 | `test_live_nonzero_core_values_with_zero_evidence_names_open_and_closed_trades` | 1 |
| DB066 | 739 | `test_live_null_exit_timestamp_makes_rolling_window_membership_unknown` | 1 |
| DB067 | 648 | `test_live_open_missing_arithmetic_inputs_never_become_known_zero[missing-cost-2-None-missing entry/stake cost basis]` | 1 |
| DB068 | 648 | `test_live_open_missing_arithmetic_inputs_never_become_known_zero[missing-quantity-None-10-missing quantity]` | 1 |
| DB069 | 597 | `test_live_rolling_window_unknown_count_matches_the_pnl_7d_predicate` | 1 |
| DB070 | 469 | `test_live_shared_core_amount_is_never_counted_for_two_strategies` | 1 |
| DB071 | 497 | `test_live_unknown_closed_preserves_verified_subtotal_but_nulls_totals` | 1 |
| DB072 | 520 | `test_live_unpriced_open_nulls_mark_dependent_economics` | 1 |
| DB073 | 537 | `test_live_zero_current_price_is_unpriced_and_never_a_known_zero_mark` | 1 |
| DB074 | 273 | `test_trade_journal_unknowns_survive_real_postgres_json_and_csv` | 1 |
| DB075 | 849 | `test_z_live_downgrade_restores_revision_014_shape_behavior_and_grants` | 1 |

**`tests/accounting/test_016_fixed_capital_reservations.py` · Capital reservations and grants**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB076 | 519 | `test_empty_downgrade_restores_exact_015_unknown_semantics_then_reupgrades` | 1 |
| DB077 | 1322 | `test_live_database_rejects_noncanonical_target_types_before_cast` | 1 |
| DB078 | 1342 | `test_live_empty_downgrade_restores_mutable_015_contract_and_reupgrades` | 1 |
| DB079 | 1314 | `test_live_lifecycle_identity_index_supports_trigger_predicate` | 1 |
| DB080 | 1289 | `test_live_revision_016_catalog_and_direct_dml_are_fail_closed` | 1 |
| DB081 | 306 | `test_present_reservation_health_blocks_when_max_deployable_is_unavailable` | 1 |
| DB082 | 358 | `test_reservation_health_requires_the_same_fixed_capital_authority[entry_authorization_disabled-fresh entry-authorizing reconciliation is missing]` | 1 |
| DB083 | 358 | `test_reservation_health_requires_the_same_fixed_capital_authority[inactive_epoch-accounting epoch is not ACTIVE]` | 1 |
| DB084 | 358 | `test_reservation_health_requires_the_same_fixed_capital_authority[ineligible_pool-accounting pool is not ELIGIBLE]` | 1 |
| DB085 | 358 | `test_reservation_health_requires_the_same_fixed_capital_authority[insufficient_house-HOUSE reserve is below required floor]` | 1 |
| DB086 | 358 | `test_reservation_health_requires_the_same_fixed_capital_authority[invalid_policy-capital risk policy evidence is missing or invalid]` | 1 |
| DB087 | 358 | `test_reservation_health_requires_the_same_fixed_capital_authority[shadow_allocation-active fixed allocation authority is missing]` | 1 |
| DB088 | 94 | `test_revision_016_normalizes_only_legacy_binance_pool_keys_in_place` | 1 |

**`tests/accounting/test_017_epoch_scoped_accounting_ingestion.py` · Epoch isolation of ingestion**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB089 | 43 | `test_live_same_venue_identity_is_allowed_only_across_epochs` | 1 |

**`tests/accounting/test_018_epoch_owned_accounting_progress.py` · Epoch ownership of progress**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB090 | 51 | `test_live_same_journal_key_and_watermark_are_isolated_by_epoch` | 1 |

**`tests/accounting/test_capital_transfers_atomic.py` · Atomic capital transfers**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB091 | 239 | `test_live_capital_transfer_is_one_zero_sum_batch_and_replays_exactly` | 1 |
| DB092 | 124 | `test_live_fixed_allocation_binds_its_exact_opening_event` | 1 |
| DB093 | 163 | `test_live_house_floor_requires_deposit_excess_before_allocation` | 1 |

**`tests/accounting/test_fill_attribution.py` · Fill ownership and attribution**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB094 | 325 | `test_live_exit_fill_resolves_owner_through_exact_open_position_identity` | 1 |
| DB095 | 694 | `test_live_spot_lot_buy_sell_is_exact_idempotent_and_same_owner_only` | 1 |
| DB096 | 1178 | `test_live_spot_multi_lot_sale_assigns_18dp_residual_within_capacity[lot_quantities0-lot_costs0-0.1-1]` | 1 |
| DB097 | 1178 | `test_live_spot_multi_lot_sale_assigns_18dp_residual_within_capacity[lot_quantities1-lot_costs1-0.000000000000000017-0.000000000000000122]` | 1 |
| DB098 | 1178 | `test_live_spot_multi_lot_sale_assigns_18dp_residual_within_capacity[lot_quantities2-lot_costs2-0.000000000000000010-0.000000000000000002]` | 1 |
| DB099 | 1178 | `test_live_spot_multi_lot_sale_assigns_18dp_residual_within_capacity[lot_quantities3-lot_costs3-0.000000000000000001-0]` | 1 |
| DB100 | 1272 | `test_live_spot_siblings_realized_and_fee_reclassify_from_one_source` | 1 |
| DB101 | 1030 | `test_repository_atomically_compensates_attributed_root_pair` | 1 |

**`tests/accounting/test_funding_attribution.py` · Funding attribution**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB102 | 325 | `test_live_repository_correlates_funding_leg_to_exact_opening_owner` | 1 |

**`tests/accounting/test_observation_coordinator.py` · Coordinator persistence and recovery**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB103 | 162 | `test_live_postgres_single_writer_restart_transaction_and_notification` | 1 + 2 |

**`tests/accounting/test_reservation_concurrency_pg.py` · Concurrency, identity and capital invariants**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB104 | 2423 | `test_live_acquire_whitespace_alias_contends_on_canonical_decision_key` | 1 |
| DB105 | 7601 | `test_live_bridge_route_attempt_blocks_cleanup_and_invalidates_late_replay` | 1 |
| DB106 | 1331 | `test_live_claim_recovery_is_closed_over_every_linked_reservation[recovery_order0]` | 1 |
| DB107 | 1331 | `test_live_claim_recovery_is_closed_over_every_linked_reservation[recovery_order1]` | 1 |
| DB108 | 2282 | `test_live_claim_release_rechecks_linked_reservations_and_pending_orders` | 1 |
| DB109 | 3849 | `test_live_concurrent_reservations_materialize_only_one_claim_decision` | 1 |
| DB110 | 6207 | `test_live_concurrent_spot_sell_reservations_cannot_cumulatively_oversell` | 1 |
| DB111 | 4728 | `test_live_conflicting_zero_and_nonzero_position_rows_never_finalize_reservation` | 1 |
| DB112 | 4832 | `test_live_conflicting_zero_and_nonzero_position_rows_never_release_lease` | 1 |
| DB113 | 4580 | `test_live_coordinator_finalizes_only_terminal_flat_reservations` | 1 |
| DB114 | 8904 | `test_live_coordinator_sweeps_held_and_mutating_expiry_before_durable_recovery` | 1 |
| DB115 | 7395 | `test_live_denial_cleanup_first_blocks_late_route_phantom_insert` | 1 |
| DB116 | 304 | `test_live_direct_economic_insert_serializes_on_pool_epoch_lock` | 1 |
| DB117 | 7058 | `test_live_direct_strategy_lifecycle_insert_requires_protected_writer` | 1 |
| DB118 | 929 | `test_live_entry_claim_authority_creates_reuses_and_denies_stale_or_other_owner` | 1 |
| DB119 | 714 | `test_live_entry_intent_rechecks_active_epoch_after_waiting_on_rollover_lock` | 1 |
| DB120 | 663 | `test_live_entry_intent_rejects_colliding_prior_epoch_authority_without_residue` | 1 |
| DB121 | 819 | `test_live_evaluate_and_reserve_deny_claim_conflicts_but_allow_opposite_side` | 1 |
| DB122 | 3918 | `test_live_evaluate_and_reserve_share_headroom_and_lease_denials` | 1 |
| DB123 | 413 | `test_live_evaluate_and_reserve_share_identity_decision_and_explicit_units` | 1 |
| DB124 | 5744 | `test_live_exact_spot_reduction_releases_linked_buy_commitment_once` | 1 |
| DB125 | 3439 | `test_live_expired_reservation_blocks_existing_lease_before_and_after_sweep` | 1 |
| DB126 | 3549 | `test_live_expiry_sweep_serializes_against_pre_route_authorization[acquire]` | 1 |
| DB127 | 3549 | `test_live_expiry_sweep_serializes_against_pre_route_authorization[activate]` | 1 |
| DB128 | 3549 | `test_live_expiry_sweep_serializes_against_pre_route_authorization[validate]` | 1 |
| DB129 | 7722 | `test_live_fill_consumption_accepts_exact_bridge_native_strategy_identity` | 1 |
| DB130 | 7825 | `test_live_fill_consumption_is_cumulative_exact_and_replay_identity_precedes_replay` | 1 |
| DB131 | 7963 | `test_live_fill_consumption_rejects_nonpositive_overfill_and_unrepresentable_deltas[overfill-1-10-10-1.000000000000000001]` | 1 |
| DB132 | 7963 | `test_live_fill_consumption_rejects_nonpositive_overfill_and_unrepresentable_deltas[tiny-rounds-zero-3-0.000000000000000001-1-1]` | 1 |
| DB133 | 7963 | `test_live_fill_consumption_rejects_nonpositive_overfill_and_unrepresentable_deltas[unrepresentable-2-10-10-1.0000000000000000001]` | 1 |
| DB134 | 4253 | `test_live_frozen_nonzero_buffer_increases_hold_and_protects_free_capital` | 1 |
| DB135 | 3069 | `test_live_future_signed_exposure_denies_initial_acquire_and_held_replay` | 1 |
| DB136 | 5049 | `test_live_futures_fill_between_order_and_account_reads_cannot_release_early` | 1 |
| DB137 | 3202 | `test_live_lease_after_reservation_race_denies_opposite_side_request` | 1 |
| DB138 | 7264 | `test_live_lifecycle_route_writer_first_serializes_before_denial_cleanup` | 1 |
| DB139 | 6933 | `test_live_lifecycle_writer_rejects_noncanonical_denial_identity_and_provenance` | 1 |
| DB140 | 7205 | `test_live_local_denial_cleanup_rejects_mismatched_intent_client` | 1 |
| DB141 | 8482 | `test_live_null_generation_rejects_every_lease_state_without_mutation` | 1 |
| DB142 | 3145 | `test_live_null_order_class_evaluate_reserve_parity_has_no_residue` | 1 |
| DB143 | 5430 | `test_live_partial_spot_buy_terminal_releases_only_obsolete_held_remainder` | 1 |
| DB144 | 6736 | `test_live_proven_unsubmitted_local_denial_releases_only_exact_no_route` | 1 |
| DB145 | 7528 | `test_live_proven_unsubmitted_release_accepts_exact_bridge_denial_identity` | 1 |
| DB146 | 7116 | `test_live_released_reservation_rejects_late_direct_route_evidence` | 1 |
| DB147 | 8548 | `test_live_repository_cross_alias_release_recovery_and_replay` | 1 |
| DB148 | 2783 | `test_live_repository_signed_exposure_scientific_notation_is_target_scoped` | 1 |
| DB149 | 352 | `test_live_reservation_derives_risk_from_intent_and_rejects_unknown_leverage` | 1 |
| DB150 | 6700 | `test_live_reservation_expiry_must_be_finite_future_and_bounded['infinity'::timestamptz]` | 1 |
| DB151 | 6700 | `test_live_reservation_expiry_must_be_finite_future_and_bounded[clock_timestamp()+interval '1 day']` | 1 |
| DB152 | 6700 | `test_live_reservation_expiry_must_be_finite_future_and_bounded[clock_timestamp()-interval '1 second']` | 1 |
| DB153 | 3715 | `test_live_reservation_first_race_denies_waiting_lease_without_materializing[False]` | 1 |
| DB154 | 3715 | `test_live_reservation_first_race_denies_waiting_lease_without_materializing[True]` | 1 |
| DB155 | 6270 | `test_live_reservation_oversubscription_and_lease_fencing_fail_closed` | 1 |
| DB156 | 4378 | `test_live_reservation_rejects_two_day_old_authoritative_snapshot` | 1 |
| DB157 | 563 | `test_live_reserve_denies_same_epoch_authority_change_without_residue` | 1 |
| DB158 | 8706 | `test_live_reused_active_claim_accepts_case_varied_pool_alias_through_mutation` | 1 |
| DB159 | 1087 | `test_live_reused_reservation_persists_claim_and_recovers_only_reused_hold` | 1 |
| DB160 | 4438 | `test_live_runner_cannot_spoof_reflection_and_signed_evidence_is_required` | 1 |
| DB161 | 2861 | `test_live_signed_exposure_validation_is_strict_only_for_requested_symbol` | 1 |
| DB162 | 4918 | `test_live_signed_futures_observation_drives_reflection_finalization_and_replay` | 1 |
| DB163 | 8785 | `test_live_signed_reconciliation_releases_lease_through_repository_after_restart` | 1 |
| DB164 | 5260 | `test_live_signed_spot_buy_fill_retains_commitment_but_no_fill_cancel_releases` | 1 |
| DB165 | 5145 | `test_live_signed_spot_observation_drives_reflection_and_terminal_release` | 1 |
| DB166 | 5937 | `test_live_split_spot_reductions_exhaust_exact_linked_commitment_without_residue` | 1 |
| DB167 | 5554 | `test_live_spot_buy_reflection_requires_account_wide_asset_conservation` | 1 |
| DB168 | 6099 | `test_live_spot_reduction_over_release_conflict_is_atomic` | 1 |
| DB169 | 4545 | `test_live_spot_sell_rejects_native_oversell_without_owned_lot` | 1 |
| DB170 | 8328 | `test_live_strategy_foreground_completion_releases_exact_owned_lease_before_activation` | 1 |
| DB171 | 2502 | `test_live_symbol_lease_acquire_denies_distinct_claim_order_and_exposure` | 1 |
| DB172 | 8028 | `test_live_symbol_lease_release_requires_durable_post_mutation_readback` | 1 |
| DB173 | 2602 | `test_live_symbol_lease_requires_current_exact_signed_exposure_and_replay` | 1 |
| DB174 | 3998 | `test_live_symbol_mutation_validator_binds_plan_order_identity_and_values` | 1 |
| DB175 | 3378 | `test_live_wall_clock_expiry_fences_activation_before_evidence[new]` | 1 |
| DB176 | 3378 | `test_live_wall_clock_expiry_fences_activation_before_evidence[replay]` | 1 |
| DB177 | 3310 | `test_live_wall_clock_expiry_fences_lease_authorization[expired]` | 1 |
| DB178 | 3310 | `test_live_wall_clock_expiry_fences_lease_authorization[lease_bound]` | 1 |
| DB179 | 3310 | `test_live_wall_clock_expiry_fences_lease_authorization[partial_hold]` | 1 |
| DB180 | 1640 | `test_orphan_recovery_requires_exact_fresh_signed_flat_proof` | 1 |
| DB181 | 2170 | `test_orphan_recovery_serializes_authority_writers_in_both_orders[epoch]` | 1 |
| DB182 | 2170 | `test_orphan_recovery_serializes_authority_writers_in_both_orders[pool]` | 1 |
| DB183 | 2170 | `test_orphan_recovery_serializes_authority_writers_in_both_orders[reconciliation]` | 1 |

**`tests/accounting/test_reset_allocations_atomic.py` · Atomic reset, allocation and permissions**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB184 | 259 | `test_live_allocation_reset_rolls_back_each_insert_boundary_then_retries_once` | 1 |
| DB185 | 460 | `test_live_fixed_reset_binds_execution_reason_to_preview[blank]` | 1 |
| DB186 | 460 | `test_live_fixed_reset_binds_execution_reason_to_preview[different]` | 1 |
| DB187 | 460 | `test_live_fixed_reset_binds_execution_reason_to_preview[empty]` | 1 |
| DB188 | 460 | `test_live_fixed_reset_binds_execution_reason_to_preview[null]` | 1 |
| DB189 | 172 | `test_live_reset_rejects_noncanonical_sql_allocation_aliases[boolean-id-allocations4-hash_allocations4]` | 1 |
| DB190 | 172 | `test_live_reset_rejects_noncanonical_sql_allocation_aliases[decimal-alias-allocations0-None]` | 1 |
| DB191 | 172 | `test_live_reset_rejects_noncanonical_sql_allocation_aliases[numeric-id-allocations3-hash_allocations3]` | 1 |
| DB192 | 172 | `test_live_reset_rejects_noncanonical_sql_allocation_aliases[numeric-pct-allocations2-hash_allocations2]` | 1 |
| DB193 | 172 | `test_live_reset_rejects_noncanonical_sql_allocation_aliases[unicode-id-allocations1-None]` | 1 |
| DB194 | 665 | `test_live_reset_role_can_only_execute_allocation_bound_overload` | 1 |
| DB195 | 565 | `test_live_spot_allocation_reset_keeps_non_usdt_inventory_in_house` | 1 |

**`tests/accounting/test_risk_calendar.py` · Calendar and risk-day persistence**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB196 | 371 | `test_live_fresh_coordinator_startup_persists_timezone_before_pool_and_epoch[Asia/Dubai]` | 1 + 2 |
| DB197 | 371 | `test_live_fresh_coordinator_startup_persists_timezone_before_pool_and_epoch[UTC]` | 1 + 2 |
| DB198 | 404 | `test_live_missing_metadata_refuses_direct_epoch_bootstrap` | 1 + 2 |
| DB199 | 427 | `test_live_startup_mismatch_warns_without_mutation_and_dual_race_is_idempotent` | 1 + 2 |
| DB200 | 283 | `test_live_typed_timezone_capability_trigger_and_role_boundaries` | 1 + 2 |

**`tests/test_reconciliation_identity_repair_pg.py` · Reconciliation identity and repair**

| ID | Line | Case | Phases |
|---|---|---|---|
| DB201 | 887 | `test_apply_is_db_owned_exactly_once_and_replayable` | 1 |
| DB202 | 1016 | `test_apply_rechecks_receipt_and_lease_after_scope_lock_wait` | 1 |
| DB203 | 985 | `test_apply_rejects_expired_command_lease_without_mutation` | 1 |
| DB204 | 830 | `test_apply_rejects_noncanonical_receipt_shape_before_mutation` | 1 |
| DB205 | 1121 | `test_committed_result_replays_after_database_reconnect` | 1 |
| DB206 | 1075 | `test_concurrent_apply_converges_on_one_commit_and_one_replay` | 1 |
| DB207 | 1658 | `test_concurrent_command_creation_blocks_owner_disposition` | 1 |
| DB208 | 853 | `test_expired_claim_is_reclaimed_and_old_lease_cannot_apply` | 1 |
| DB209 | 1206 | `test_expired_verification_lease_is_reclaimed_and_old_finalizer_is_rejected` | 1 |
| DB210 | 1298 | `test_identity_repair_manager_login_is_limited_to_read_model_and_versioned_intent` | 1 |
| DB211 | 728 | `test_manager_intent_and_bridge_execution_are_separate_capabilities` | 1 |
| DB212 | 1621 | `test_manager_intent_cannot_disposition_an_active_repair_command` | 1 |
| DB213 | 388 | `test_non_authoritative_mode_source_is_quarantine_only` | 1 |
| DB214 | 352 | `test_observation_api_rejects_malformed_numeric_shape_before_any_cast_or_write` | 1 |
| DB215 | 280 | `test_observation_api_upserts_recurrence_and_material_change_without_enqueuing` | 1 |
| DB216 | 1433 | `test_recurrence_material_version_and_rollback_replay` | 1 |
| DB217 | 1376 | `test_rollback_accepts_fully_verified_operator_repair_audit_chain` | 1 |
| DB218 | 1398 | `test_rollback_refuses_legacy_open_scope_collision_then_succeeds` | 1 |
| DB219 | 1353 | `test_rollback_refuses_repaired_candidate_without_verified_terminal_audit` | 1 |
| DB220 | 815 | `test_scope_complete_cannot_hide_a_null_journal_revision` | 1 |
| DB221 | 417 | `test_sdk_mutators_require_one_complete_opening_identity` | 1 |
| DB222 | 1511 | `test_terminal_transition_serializes_null_predecessor_successor_insert` | 1 |
| DB223 | 1134 | `test_verified_repair_finalizes_once_and_replays_exactly_after_reconnect` | 1 |
