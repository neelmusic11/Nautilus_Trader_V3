# Releasing NT-V3

This document covers how to cut a release: tagging, automated multi-arch
image builds, GHCR publication, and rollback. The release pipeline is
defined in [.github/workflows/release.yml](../.github/workflows/release.yml).

## Image inventory

Every release publishes 4 images to `ghcr.io/<your-org>/`:

| Image | Source |
|---|---|
| `nt-v3-manager` | `nui/manager/Dockerfile` |
| `nt-v3-binance-data-updater` | `ops/binance-data-updater/Dockerfile` |
| `nt-v3-health-monitor` | `ops/health-monitor/Dockerfile` |
| `nt-v3-nautilus-runner` | `runner/Dockerfile` (used by every strategy plugin) |

Each is built for `linux/amd64` and `linux/arm64` (Raspberry Pi support
can be added later by extending the workflow's `platforms:` field).

## Tag scheme (semver)

| Channel | Trigger | Tags applied |
|---|---|---|
| **stable** | tag matches `vX.Y.Z` (no suffix) | `vX.Y.Z`, `vX.Y`, `vX`, `stable` |
| **develop** | tag includes a pre-release suffix (`v3.0.0-rc1`, `v3.1.0-beta`) | `vX.Y.Z-rc1`, `develop` |

The "rolling" tags (`stable`, `develop`, `vX`, `vX.Y`) are convenience
references; pin to `vX.Y.Z` for reproducible production deploys.

## Cutting a release

```bash
# 1. Make sure main is green
make test          # or: pytest tests/

# 2. Tag the commit
git tag -a v3.1.0 -m "Release v3.1.0 — <one-line summary>"

# 3. Push the tag — GitHub Actions takes over from here
git push origin v3.1.0

# 4. Watch it
gh run watch
```

CI will:
1. Set up QEMU + buildx for multi-arch
2. Log into GHCR with `GITHUB_TOKEN`
3. Build all 4 images in parallel (`fail-fast: false` — one image's failure
   doesn't block the others)
4. Push every applicable tag to `ghcr.io/<owner>/nt-v3-*`
5. Generate and push a build-provenance attestation per image
   (verifiable via `gh attestation verify`)

For pre-releases, suffix the tag: `v3.1.0-rc1`. CI tags it under `develop`
and the version-specific name only — no `stable`/`vX.Y`/`vX` aliases.

## Manual re-build

If a CI run fails partway and you've already pushed the tag, use the
`workflow_dispatch` trigger:

```bash
gh workflow run release.yml -f tag=v3.1.0
```

This re-runs the build pipeline against the existing tag's commit.

## Operator deploy flow (using GHCR images)

Once images are published, operators switch from local-build to
pre-built via the prod override:

```bash
# In .env
GHCR_OWNER=<your-github-org>
NT_V3_VERSION=v3.1.0

# Pull + start
docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d

# Convenience: start.sh auto-includes prod override if it sees both env vars set.
./scripts/start.sh
```

Power users / contributors patching source still run the default
(local-build) flow:

```bash
./scripts/start.sh    # uses docker-compose.yml only — local builds
```

## Upgrade flow

```bash
git pull
# Bump NT_V3_VERSION in .env if pinning to a specific version
docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

The upgrade is staged: `pull` downloads the new images while the old ones
keep running; `up -d` then replaces containers one at a time, respecting
healthcheck dependencies.

## Rollback

```bash
# Revert NT_V3_VERSION in .env to the previous version
NT_V3_VERSION=v3.0.0 \
  docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

Image rollback is instant (image SHAs are immutable). Schema rollbacks
are separate — see [postgres/rollback/](../postgres/rollback/) once H1
ships.

## Verifying a published image

```bash
# Pull + inspect
docker pull ghcr.io/<owner>/nt-v3-manager:v3.1.0
docker image inspect ghcr.io/<owner>/nt-v3-manager:v3.1.0

# Verify build provenance (proves it came from this repo's CI)
gh attestation verify oci://ghcr.io/<owner>/nt-v3-manager:v3.1.0 \
  --owner <owner>
```
