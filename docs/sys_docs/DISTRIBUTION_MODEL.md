# NT-V3 Distribution Model

> **Audience**: maintainer (you) deciding how releases ship; operator deploying.
>
> **Status**: canonical decision as of `[3.1.16]`. Revisit when the project's scale or audience changes meaningfully.

---

## 1. Project context (read this first — it drives everything below)

NT-V3 is **NOT** an open-source framework like Freqtrade or NautilusTrader (the upstream NautilusTrader project, which this repo vendors). The distribution problem is fundamentally different:

| Dimension | NT-V3 | Freqtrade / NautilusTrader (upstream) |
|---|---|---|
| Audience | One operator (the maintainer themselves), maybe a few collaborators | Thousands of public users |
| Repo | Personal GitHub (`neelmusic11/Nautilus_Trader_V3`) | Public open-source orgs (10k+ stars) |
| Custom code | Vendored `nautilus_core/` with **5 custom patches** documented in `nautilus_core/PATCHES.md` (734 LOC) — production-critical (BinanceSpot wallet→PositionStatusReport synthesis, native-report adoption, etc.) | Pristine source; users get unmodified upstream |
| Distribution audience | Self-hosted private deploys | PyPI + Docker Hub for global access |
| Deploy frequency | ~quarterly (NT-core upgrades) | Continuous via package managers |
| Scale | N=1, M=1-2 machines | N=thousands, M=many machines |

**Key implication**: NT-V3 **cannot** distribute via `pip install nautilus_trader` from PyPI. The custom patches force shipping a custom-built wheel from this repo's vendored source. This is the core constraint that drives the rest of the design.

---

## 2. The decision: GHCR images as primary, GitHub Release wheels as fallback

### Three explicit deployment paths

```text
┌──────────────┬─────────────────────────────────────────┬──────────────────────────────────┐
│ ROLE          │ COMMAND                                  │ USE WHEN                          │
├──────────────┼─────────────────────────────────────────┼──────────────────────────────────┤
│ Developer     │ git clone                                │ Modifying nautilus_core source,   │
│               │ docker compose build                     │ testing a new patch in PATCHES.md │
│               │ ./scripts/start.sh                       │                                   │
│               │ (NT_CORE_BUILD_MODE=local default)       │                                   │
├──────────────┼─────────────────────────────────────────┼──────────────────────────────────┤
│ Maintainer    │ git tag v3.x.y && git push --tags        │ Cutting a new release             │
│               │ → CI: build wheels (amd64+arm64)         │                                   │
│               │ → CI: push 5 images to GHCR with         │                                   │
│               │       provenance attestation             │                                   │
│               │ → CI: attach wheels to GitHub Release    │                                   │
│               │       with SHA256SUMS.txt                │                                   │
├──────────────┼─────────────────────────────────────────┼──────────────────────────────────┤
│ Operator      │ git clone                                │ Production deploy from a tagged  │
│ (online)      │ export GHCR_OWNER=neelmusic11            │ release. Fastest path; layered    │
│               │ docker compose                           │ image cache only re-pulls         │
│               │   -f docker-compose.yml                  │ changed layers.                   │
│               │   -f docker-compose.prod.yml             │                                   │
│               │   pull && up -d                          │                                   │
├──────────────┼─────────────────────────────────────────┼──────────────────────────────────┤
│ Operator      │ gh release download v3.x.y               │ GHCR unreachable (firewall,       │
│ (restricted)  │   --pattern '*.whl'                      │ corporate policy, etc.).          │
│               │   --dir runner/wheelhouse/amd64/         │ Operator builds runner image      │
│               │ docker compose build                      │ locally from the wheel; other     │
│               │   --build-arg                            │ images still build locally too    │
│               │   NT_CORE_BUILD_MODE=release-wheel       │ (acceptable since they don't      │
│               │   runner                                 │ have the heavy Rust compile).     │
├──────────────┼─────────────────────────────────────────┼──────────────────────────────────┤
│ Operator      │ Maintainer pre-stages tarball:           │ Truly air-gapped (regulated       │
│ (air-gapped)  │   docker save ghcr.io/.../...:v3.x.y     │ trading floor, etc.).             │
│               │     | gzip > nt-v3-v3.x.y.tar.gz         │ Operator transfers tarball via    │
│               │ Operator loads + brings up:              │ approved channel (USB, SFTP,      │
│               │   gunzip -c ... | docker load            │ etc.) and `docker load`s it.      │
│               │   docker compose up -d                   │ NOT in scope for [3.1.16]; add    │
│               │                                          │ if needed.                        │
└──────────────┴─────────────────────────────────────────┴──────────────────────────────────┘
```

### Why GHCR images (not wheels in git)

**Pros:**
- Already implemented — `release.yml` builds + pushes 5 images with provenance attestations. Uses `cibuildwheel` for amd64+arm64.
- Layered Docker images mean only the changed layer (~230MB wheel) re-pulls. Full image is ~1.5GB but cached after first pull.
- **Build provenance attestation** = the strongest supply-chain story for a custom-built wheel. Cryptographic proof that "this wheel was produced by THIS git SHA via THIS workflow."
- Zero git repo bloat. Operator clones a slim repo (~50MB), pulls heavy artifacts on demand from registry.
- ~$1/mo total infrastructure cost (GHCR free tier covers most of N=1 usage).

**Cons:**
- Requires GitHub access at deploy time (mitigated by GitHub Release wheel fallback).
- The `release.yml` pipeline has never published a real artifact (only `v3.0.0` tag exists, no images in GHCR yet). **Untested code is the biggest risk** — see §5 below.

### Why NOT git-LFS for the wheel

Considered and rejected:
- Adds friction (operator must `apt install git-lfs` before clone).
- Slower clone (must download wheel even if not deploying).
- Doesn't compose with Docker layer caching.
- LFS bandwidth cost ($0.36/mo for our scale) is not the issue — the friction is.

Acceptable as a backup if GHCR ever becomes unreliable, but not the primary.

### Why NOT direct git commit of the wheel

Considered and rejected:
- 229MB per wheel, per arch, per release = repo bloats by ~500MB/year minimum.
- Every clone forever pays the bandwidth.
- No supply-chain provenance — git just stores opaque bytes.
- Defeats the "git tracks source, registry tracks binaries" pattern that the wider ecosystem follows.

---

## 3. The role of `nautilus_core/PATCHES.md`

Five custom patches are applied to the vendored `nautilus_core/` source. Documented in `nautilus_core/PATCHES.md`:

| # | Patch | Severity | Why it matters for distribution |
|---|---|---|---|
| 01 | Spot wallet → PositionStatusReport synthesis | Production-critical | NT-V3 trades spot positions; vanilla NautilusTrader doesn't synthesize PositionStatusReports for spot accounts |
| 03 | Native-report adoption | Load-bearing | Required for post-restart position recovery |
| 04 | CachePostgresAdapter init retry | High | Prevents boot-time race with PG container start |
| 05 | (reverted; superseded by Option E) | — | — |
| 06+ | (forward roadmap) | — | — |

**Implication for distribution**: a user who runs `pip install nautilus_trader` from PyPI gets the upstream wheel WITHOUT these patches. They will hit production failures within hours of starting any spot-trading strategy (BinanceSpot won't report positions correctly).

The custom-built wheel from this repo's CI is the only supported distribution. Document this prominently in README + `BINANCE_API_SETUP.md`.

---

## 4. Default Dockerfile build mode: `local`

```
runner/Dockerfile:
  ARG NT_CORE_BUILD_MODE=local
```

Why not `release-wheel` as default:
- `release-wheel` mode requires a wheel in `runner/wheelhouse/<arch>/`
- We deliberately don't commit wheels to git
- Therefore default `release-wheel` would FAIL for any developer cloning the repo
- CI overrides to `release-wheel` at image-build time (after the wheel job populates `wheelhouse/`)
- Operator overrides to `release-wheel` only when they've staged a wheel via `gh release download`

The default optimizes for the developer first-time-clone experience: `git clone && docker compose build` succeeds without surprises. Local mode requires the Rust toolchain to be downloadable inside the builder image (~5 min extra), which is acceptable for the developer persona.

---

## 5. Untested risk: `release.yml` has never published

Per audit Q3, the workflow exists and is well-designed but has only been triggered once (the `v3.0.0` tag) and produced no GHCR artifacts as far as we can verify.

**Mitigation plan**:
1. Ops session passes `[3.1.16]` gate (DR drill + Redis-loss rehearsal)
2. Maintainer cuts `v3.1.16` tag → CI runs end-to-end → first real GHCR images materialize
3. Maintainer (with operator) verifies: `docker pull ghcr.io/neelmusic11/nt-v3-nautilus-runner:v3.1.16` works from a clean machine
4. If anything fails (token, secrets, build errors) — fix BEFORE promoting `[3.1.16]` from DRAFT to SHIPPED
5. Promote in CHANGELOG only after the first end-to-end release succeeds

---

## 6. Maintainer's release process

See [`RELEASE_PROCESS.md`](RELEASE_PROCESS.md) for the step-by-step runbook.

TL;DR: tag → push → wait for CI → smoke-test the GHCR pull → declare release.

---

## 7. Operator-in-loop activities not covered here

The distribution model is independent of:
- DR drill ([`DR_DRILL_RUNBOOK.md`](DR_DRILL_RUNBOOK.md))
- Redis-loss rehearsal ([`REDIS_LOSS_REHEARSAL.md`](REDIS_LOSS_REHEARSAL.md))
- Hot-tier-trim cron observation (passive, see [`USER_GUIDE.md`](../USER_GUIDE.md))

These are the remaining `[3.1.16]` gate items.

---

## 8. Decision log

| Date | Decision | Rationale |
|---|---|---|
| 2026-05-04 | GHCR images as primary distribution; default Dockerfile mode stays `local` | Audited: matches existing `release.yml` infrastructure; doesn't bloat repo with binaries; provenance attestation provides strongest supply-chain story for our custom-built wheels. Direct git commit of 229MB wheel rejected (repo bloat); git-LFS rejected (friction); upstream PyPI rejected (custom patches incompatible). |
| 2026-05-04 | First production tag deferred until after `[3.1.16]` ops session | The `release.yml` pipeline has never published. Cutting the first tag is itself a smoke test; do it AFTER the soak gate passes so a release-pipeline failure doesn't muddle the gate-closure declaration. |
| 2026-05-04 | Air-gapped distribution out of scope for `[3.1.16]` | No current operator requirement. Add `docker save | docker load` flow if needed in `[3.1.17]+`. |
