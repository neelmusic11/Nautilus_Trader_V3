# NT-V3 Migration — Design Decisions Log

Decisions made during planning (Apr 25, 2026). These are binding for the migration unless explicitly revisited.

| # | Decision | Choice | Reasoning |
|---|---|---|---|
| D1 | Strategy code location | **Option B — external repo** | Users bring their own strategies; V3 is platform, not bundle |
| Plugin | Strategy integration | **Plugin via `strategies.d/*.yml` compose overlays** | Standard Docker primitives; zero platform changes per new strategy; strategies register themselves in PG `strategies` table on startup; manager UI auto-discovers |
| A1+ | Binance keys | **Dual demo+live with `BINANCE_MODE` switch** | Real-world users need to ship to live |
| B4 | docker-socket-proxy | **Strict: CONTAINERS=1, INFO=1, EVENTS=1, EXEC=0, POST=0, ALLOW_RESTARTS=0** | Zero docker write surface from platform; lifecycle ops via PG `commands` queue (graceful); `restart: unless-stopped` + Docker native restart policy handles auto-restart on crash; trade-off: telegram `/start <stopped_strategy>` requires shell access (acceptable) |
| I1 | Install delivery | **Hybrid C+A on GHCR** — pre-built images default + commented build block escape hatch | Freqtrade pattern (proven at scale); user install in 2–3 min; bit-reproducible; multi-arch via CI; docs/scripts cloned via git |
| K3 | Cutover soak duration | **72 hours** | Standard for production cutovers |
| GHCR | Image namespace | **Stub `ghcr.io/REPLACE_ME/...` for now** | Final namespace decided when Section L is implemented |

## Direct implications captured in master checklist

- **A1 update**: Now includes BINANCE_MODE switch + dual demo/live secret slots
- **A2 → replaced by S1**: Strategy mount parameterization is moot once strategy services leave the shipped compose
- **D2 → DROPPED**: No bundling
- **B4 spec**: Strict mode, kill switch via PG `commands` table (already wired in V2 SDK; verify in V3 SDK)
- **Section S added**: Strategy Plugin Architecture (S1–S7)
- **Section L added**: Release Engineering (L1–L3) for GHCR pre-built image pipeline

## Section S — Strategy Plugin Architecture (added to master checklist)

| ID | Item | Priority | Effort |
|---|---|---|---|
| S1 | Move user's 4 personal strategy services out of shipped `docker-compose.yml` into `strategies.d/*.yml` overlays | P0 | S |
| S2 | Build & ship `nautilus-runner` image from V3 (identify source Dockerfile, move to V3, build via CI, tag versioned) | P0 | M |
| S3 | `examples/strategies/strategy_compose_template.yml.example` — documented compose snippet | P1 | S |
| S4 | `examples/strategies/sample_strategy/` — minimal working strategy + compose for new users to copy | P1 | M |
| S5 | `nt-v3 strategy {add,list,start,stop}` CLI helper (optional sugar) | P2 | M |
| S6 | Manager UI: "Register a Strategy" wizard (emits compose snippet, doesn't spawn) | P2 | M |
| S7 | `docs/STRATEGY_DEVELOPMENT.md` — platform/strategy contract + BYOS workflow | P1 | M |

## Section L — Release Engineering (added to master checklist)

| ID | Item | Priority | Effort |
|---|---|---|---|
| L1 | GitHub Actions release workflow — on tag, build multi-arch images, push to `ghcr.io/<org>/nt-v3-*:vX.Y.Z` + `:stable`, generate provenance attestation | P1 | M |
| L2 | Compose pinning: `image: ghcr.io/<org>/nt-v3-manager:${NT_V3_VERSION:-stable}`; `docker-compose.dev.yml` override with `build:` blocks | P1 | S |
| L3 | `RELEASING.md` — release procedure, semver scheme, rollback steps | P2 | S |

## Updated checklist totals after these additions

Section S adds 7 items (2 P0, 3 P1, 2 P2).
Section L adds 3 items (0 P0, 2 P1, 1 P2).
Section A grew from 6 to 7 items (the A7 ports item added in prior turn).

| | items | P0 | P1 | P2 | P3 |
|---|---|---|---|---|---|
| Original total | 51 | 12 | 26 | 12 | 1 |
| + Section S | +7 | +2 | +3 | +2 | 0 |
| + Section L | +3 | 0 | +2 | +1 | 0 |
| − D2 (dropped) | -1 | 0 | -1 | 0 | 0 |
| **Revised total** | **60** | **14** | **30** | **15** | **1** |

Effort revised to **~5 weeks** (was 4–5).
