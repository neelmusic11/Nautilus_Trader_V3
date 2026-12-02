# AGENT_MEMORY

## Authority and safety

- NT V4 is an incremental migration of the existing platform; NautilusTrader remains the sole execution engine and internal order/position authority.
- Current authority is exactly `V4-2A.1` through `V4-2A.6`, M2A non-live foundation work.
- `V4-2A.7`, all `V4-2B`/`V4-2C` tasks, later phases, PR/merge, repository settings, tags/releases/images, deployment, V4 DDL, exchange/account/credential access, and production service/data actions require separate approval.
- Never modify or switch an existing checkout/worktree, operate the running `nt-v3` project, inspect secret contents, access an exchange, or delete/prune existing resources.
- M2A may use only explicitly isolated, disposable validation resources under Compose project `ntv4-m2a-validation`; it must create no execution-capable service or external network.

## Approved architecture and stable decisions

- Platform authority: `https://github.com/neelmusic11/Nautilus_Trader_V3.git`; strategy authority remains the separate read-only `https://github.com/neelmusic11/Nautilus_Strategies.git` repository.
- Product identity binds full platform and strategy commits/trees, exact strategy variant/files/config, Nautilus upstream plus project patchset, migration/config/lock hashes, and immutable image evidence where available.
- Approved Nautilus base: upstream `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb`; no core upgrade or native build in M2A.
- One strategy/LiveNode/exclusive account/accounting epoch is the target ownership model; one execution, position, reconciliation, and financial authority applies to each consequential fact.
- S1 V1C is the selected future variant. Strategy behavior, sizing, risk, lifecycle, order, position, and execution changes are outside M2A.
- Signed venue evidence and the append-only journal are financial authority; Nautilus cache is operational state; strategy records intent/attribution; UI is projection only.
- Missing/incomplete external evidence remains unknown. Time, process health, or container health never manufactures completeness, settlement, or trading readiness.

## Canonical paths and documents

- M2A worktree: `/home/neelesh/Workspace/nt-v4-development/nt-v4-foundation`.
- M2A branch: `codex/nt-v4-foundation`; the coordinating `/root` agent is the sole Git writer.
- Planning evidence (immutable): `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941`.
- Canonical repository plan: `docs/NT_V4_V3_MODERNISATION_PLAN.md`.
- Canonical repository operations guide: `docs/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md`.
- Current operational handoff: `SESSION_MEMORY.md`; verified milestone ledger: `CHANGELOG.md`.
- Protected checkouts: `/home/neelesh/NT-V3`, `/home/neelesh/Nautilus_Strategies`, and all pre-existing worktrees.
- M2A-owned build cache, if required: `/home/neelesh/Workspace/nt-v4-build-cache/m2a` only.

## Durable Git and resource conventions

- Start from freshly verified `origin/main`; a branch name is navigation, never provenance.
- Do not rebase, amend, reset, rewrite, force-push, stage broadly, or configure `origin/main` as this branch's upstream.
- Stage exact reviewed paths. Every M2A commit carries `V4-Task`, `Platform-Base`, `Strategy-Source`, and `Plan-SHA256` trailers.
- Before push, re-query/fetch current main and target refs, inspect drift, merge verified main without rebasing if safe, rerun affected checks/review, and push only the explicit task ref.
- Accept CI evidence only when the workflow `headSha` equals the pushed full HEAD and every required job succeeds.
- Never run broad Docker/Git/Cargo/cache cleanup. Only uniquely identified resources created by M2A may be removed after label/path verification.
- Stop disk-heavy actions below 20,000,000,000 free bytes and nonessential writes below 15,000,000,000; a full Rust/Nautilus build is prohibited.

## Long-lived hazards

- Private `main` branches are currently unprotected; ruleset/protection APIs are unavailable under the observed GitHub plan.
- Release eligibility remains blocked without protected refs, an independent reviewer, a verified manifest signer, and OCI/SBOM/attestation trust roots.
- The vendored fork contains materially more changes than its legacy provenance prose; the generated patch register is the required parity inventory.
- Platform CI currently binds an unmerged strategy candidate while canonical strategy main remains distinct; locks must label these roles explicitly.
- Exchange connectivity, account bindings, applied schema head, resolved production configuration, data fitness, and any separate live host remain unverified.
