# AGENT_MEMORY

## Authority and safety

- NT V4 is an incremental migration of the existing platform; NautilusTrader remains the sole execution engine and internal order/position authority.
- `V4-2A.1` through `V4-2A.6` are complete. Current authority is the separately approved `V4-2A.7` GitHub-governance milestone: reviewed CI/CODEOWNERS/policy source, protected-branch/tag/release controls, exact evidence, a bounded governance drill, and their necessary PR/merge workflow.
- `V4-2B`, every `V4-2C` task, later phases, product tags/releases/images/wheels, deployment, V4 DDL, exchange/account/credential access, and production service/data actions remain unauthorized.
- Governance authority does not imply release eligibility. Keep it false until the checked trust contract is satisfied; never create a real `v3.*`/`v4.*` tag during governance validation.
- Never modify or switch an existing checkout/worktree, operate the running `nt-v3` project, inspect secret contents, access an exchange, or delete/prune existing resources.
- Use only isolated worktrees and disposable, uniquely identified validation resources. No governance task may start execution-capable services or an external exchange network.

## Approved architecture and stable decisions

- Platform authority: `https://github.com/neelmusic11/Nautilus_Trader_V3.git`; strategy authority remains the separate read-only `https://github.com/neelmusic11/Nautilus_Strategies.git` repository.
- Product identity binds full platform and strategy commits/trees, exact strategy variant/files/config, Nautilus upstream plus project patchset, migration/config/lock hashes, and immutable image evidence where available.
- Approved Nautilus base: upstream `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb`; no core upgrade or native build in M2A.
- One strategy/LiveNode/exclusive account/accounting epoch is the target ownership model; one execution, position, reconciliation, and financial authority applies to each consequential fact.
- S1 V1C is the selected future variant. Strategy behavior, sizing, risk, lifecycle, order, position, and execution changes are outside M2A.
- Signed venue evidence and the append-only journal are financial authority; Nautilus cache is operational state; strategy records intent/attribution; UI is projection only.
- Missing/incomplete external evidence remains unknown. Time, process health, or container health never manufactures completeness, settlement, or trading readiness.

## Canonical paths and documents

- Current platform worktree: `/home/neelesh/.config/superpowers/worktrees/NT-V3/nt-v4-github-governance-finalize`.
- Current platform branch: `codex/nt-v4-github-governance-finalize`; base is protected merge `maintenance/v3@d68654aa328a0f9445b8b2926b1f37630a091e4a`; coordinating `/root` is the sole Git writer.
- Strategy governance source accepted on main remains `69db9b679cea0276ddbf13fb6698cf4cd9ca93fa`; protected strategy PR `#98` merged normally to `maintenance/v3@f3a6429f727a638028903244aacf3c619032609c` after exact-head independent approval and green exact-SHA checks.
- Planning evidence (immutable): `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941`.
- Canonical repository plan: `docs/NT_V4_V3_MODERNISATION_PLAN.md`.
- Canonical repository operations guide: `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md`.
- Current operational handoff: `SESSION_MEMORY.md`; verified milestone ledger: `CHANGELOG.md`.
- Protected checkouts: `/home/neelesh/NT-V3`, `/home/neelesh/Nautilus_Strategies`, and all pre-existing worktrees.
- Bootstrap governance evidence: `docs/sys_docs/_evidence/2026-12-03-v4-2a7/github-governance-bootstrap-after.json`.
- Strict final governance evidence: `.github/governance/evidence/github-governance-after.json`.
- Dated platform and strategy handoffs: `docs/sys_docs/_evidence/2026-12-03-v4-2a7/github-governance-final-after.json` and `docs/sys_docs/_evidence/2026-12-03-v4-2a7/strategy-github-governance-after.json`.

## Durable Git and resource conventions

- Start from freshly verified `origin/main`; a branch name is navigation, never provenance.
- Do not rebase, amend, reset, rewrite, force-push, stage broadly, or configure `origin/main` as this branch's upstream.
- Stage exact reviewed paths. Every governance commit carries `V4-Task`, `Platform-Base`, `Strategy-Source`, and `Plan-SHA256` trailers; CI-fix commits also carry the exact failed-run reference when applicable.
- Before push, re-query/fetch current main and target refs, inspect drift, merge verified main without rebasing if safe, rerun affected checks/review, and push only the explicit task ref.
- Accept CI evidence only when the workflow `headSha` equals the pushed full HEAD and every required job succeeds.
- Never run broad Docker/Git/Cargo/cache cleanup. Only uniquely identified task-created resources may be removed after label/path verification.
- Stop disk-heavy actions below 20,000,000,000 free bytes and nonessential writes below 15,000,000,000; a full Rust/Nautilus build is prohibited.

## Long-lived hazards

- Both repositories are public. Platform branch ruleset `28648676` is finalized and protects `main`, `maintenance/v3`, `release/v3.*`, and `release/v4.*`; tag creation `28659982`, tag integrity `28659991`, release environment `29436650470`, deployment policy `69355297`, immutable Releases, Actions restrictions, merge policy, and security settings are applied and read back. The release environment must remain `can_admins_bypass=false`; admin bypass would invalidate the independent-review gate and the fleet verifier rejects that state even if policy and evidence are resealed together.
- Independent reviewer `msaineelesh` (`360517431`) has write access; designated deployer `neelmusic11` (`212898828`) has admin. A real GitHub approval is still required where policy says so and cannot be simulated by the coordinating agent.
- The bounded drill is complete and cleaned: reviewer creation was denied, exact deployer creation to a verified commit succeeded, and the exact drill ref/ruleset were deleted. Never reuse drill ID `28660045` or its deleted ref as a live resource.
- Protected-ref evidence and lock authorities are configured. Release eligibility still remains blocked by annotated-tag signature proof, a verified manifest signer, built OCI images, and OCI SBOM/attestation trust roots.
- The vendored fork contains materially more changes than its legacy provenance prose; the generated patch register is the required parity inventory.
- Platform CI's legacy accounting lane and V4 governance source have distinct pinned strategy identities; locks and CI must label and verify the role of each rather than treating them as interchangeable.
- Exchange connectivity, account bindings, applied schema head, resolved production configuration, data fitness, and any separate live host remain unverified.
