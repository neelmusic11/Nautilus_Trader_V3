# Plan 14 · P-3 — Base-image digest pins (Re-Arm prerequisite)

> DONE 2026-06-11. All third-party base images are now pinned by immutable
> `@sha256` digest so a Re-Arm rebuild (§A3 "rebuild images from pinned bases")
> reproduces byte-identical bases. Status SoT: `00_INDEX.md`.

## Why
Before this, every `FROM` used a *floating* tag (`python:3.12-slim-bookworm`,
`postgres:16-alpine`, …). A rebuild weeks apart could silently pull a different
base — the exact failure class behind the manager-rebuild incident (a base/layout
drift that only surfaced on rebuild). For a frozen Re-Arm we want to rebuild the
*same bytes we validate*, then bump deliberately. Digest pinning guarantees that.

## The pins (resolved & verified locally 2026-06-11)

| base image | pinned digest |
|---|---|
| `python:3.12-slim-bookworm` | `sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf` |
| `node:20-alpine` | `sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293` |
| `postgres:16-alpine` | `sha256:4e6e670bb069649261c9c18031f0aded7bb249a5b6664ddec29c013a89310d50` |
| `alpine:3.20` | `sha256:d9e853e87e55526f6b2917df91a2115c36dd7c696a35be12163d44e6e2a4b6bc` |
| `redis:7-alpine` | `sha256:7aec734b2bb298a1d769fd8729f13b8514a41bf90fcdd1f38ec52267fbaa8ee6` |
| `tecnativa/docker-socket-proxy:0.3` | `sha256:9e4b9e7517a6b660f2cc903a19b257b1852d5b3344794e3ea334ff00ae677ac2` |

The human-readable `tag` is retained alongside the digest (`img:tag@sha256:…`);
Docker resolves by digest, the tag stays legible. Dockerfiles do **not** support
inline `#` comments after `FROM`, which is why provenance lives here, not in-line.

## Where pinned (15 sites)

**Dockerfile `FROM` / `ARG PYTHON_IMAGE` (12):**
- `runner/Dockerfile` ×2 (nt-core-builder, runtime) — python
- `runner/Dockerfile.ntcore-wheel` ARG default — python
- `ops/binance-data-updater/Dockerfile` — python
- `ops/health-monitor/Dockerfile` — python
- `ops/telegram-relay/Dockerfile` — python
- `ops/instrument_provider/Dockerfile` — python
- `nui/manager/Dockerfile` ×2 — node (frontend-builder) + python (base)
- `services/cdc-translator/Dockerfile` — python
- `postgres/Dockerfile` — postgres
- `postgres/scheduler/Dockerfile` — alpine

**`docker-compose.yml` pulled images (3):**
- `redis` service — redis
- two `tecnativa/docker-socket-proxy:0.3` services (lines 314, 367)

**Deliberately NOT pinned:** our own built images
(`nt-v3-*`, `ghcr.io/${GHCR_OWNER}/nt-v3-*:${NT_V3_VERSION}`) — those are build
*outputs*, versioned at release, not bases. `FROM scratch` (ntcore-wheel final
stage) has no digest.

## Validation performed
1. Each referenced digest matches a locally-present base RepoDigest (no typo, base
   available offline) — 6/6 OK.
2. `docker build --check` on `postgres/`, `ops/health-monitor/`, `nui/manager/`
   loaded the pinned-digest metadata and reported "Check complete, no warnings".

## Re-pinning procedure (when bumping a base deliberately)
```bash
# 1. pull the current floating tag to get the new digest
docker pull python:3.12-slim-bookworm
docker image inspect python:3.12-slim-bookworm --format '{{index .RepoDigests 0}}'
# 2. replace the @sha256:… in every site for that base (see table above)
# 3. update this file's table + date; rebuild + re-validate (docker build --check)
```
A future hardening: a small `scripts/pin-bases.sh` to automate steps 1–2 and a CI
gate asserting no floating `FROM` tag remains. Out of scope for P-3 (manual pin is
sufficient to unblock Re-Arm); noted for the events/CI work.

## Return to track
P-3 is a self-contained Re-Arm prerequisite — no live-runtime change (Dockerfiles +
compose only; nothing rebuilt/redeployed). Verified at Re-Arm when §A3 rebuilds all
images. Resume pointer unchanged: `00_INDEX.md` → next staged item (S3).
