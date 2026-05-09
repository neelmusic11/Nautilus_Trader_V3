# NT-V3 Release Process — maintainer's runbook

> **Audience**: the maintainer (you) cutting a tagged release.
>
> **Frequency**: ~quarterly, at NT-core upgrades or major feature ships.
>
> **First-run note**: the `release.yml` pipeline has been authored but never executed end-to-end against a real GHCR push. The first tag is itself a smoke test — see §6.

---

## 1. Pre-flight checklist (before tagging)

```text
✅ All [3.1.x] gate items satisfied (CHANGELOG.md "DRAFT" promoted to evidence)
✅ Local test suite green (cd NT-V3 && pytest tests/)
✅ Fleet running clean for ≥6h (or whatever the soak gate requires)
✅ CHANGELOG entry written, dated, signed off
✅ git status -s == empty
✅ git push origin main && origin/main tracking matches local
✅ Operator has acknowledged the tag is about to fire (avoids surprising
   destructive ops mid-rehearsal)
```

If anything above is unchecked: stop. Fix first.

---

## 2. Tag and push

```bash
cd /path/to/NT-V3
TAG=v3.1.16              # match CHANGELOG; semver
git tag -a "$TAG" -m "Release $TAG: <one-line summary>"
git push origin "$TAG"
```

Pushing the tag triggers `.github/workflows/release.yml`. Watch:

```bash
gh run list --workflow=release.yml --limit 5
gh run watch  # follows the latest run
```

The pipeline does these jobs in order:

```text
prepare            ← computes version + tags, validates
publish-nt-core-wheels  ← builds amd64+arm64 wheels via cibuildwheel,
                          uploads to GitHub Release as assets, with
                          SHA256SUMS.txt
build-images       ← builds 5 images (manager, runner, postgres, ...)
                     using the just-built wheels for runner;
                     pushes to ghcr.io/<owner>/nt-v3-*:<tag>
                     with linux/amd64,linux/arm64 multi-arch
                     and build-provenance attestation
finalize           ← updates the GitHub Release page; marks ready
```

Total wall time: typically 30-50 minutes (Rust compile + image multi-arch build).

---

## 3. End-to-end verification (do this once, on the FIRST tag, then every release)

After CI says ✅:

```bash
# 1. Confirm wheels are attached to the GitHub Release
gh release view "$TAG" --json assets --jq '.assets[].name'
# Expected: nautilus_trader-*.whl (amd64 + arm64), SHA256SUMS.txt

# 2. Confirm GHCR images exist (replace <owner> if not neelmusic11)
for img in manager runner postgres health-monitor cdc-translator; do
  printf "%-20s " "$img"
  docker manifest inspect "ghcr.io/neelmusic11/nt-v3-$img:$TAG" \
    | jq -r '.manifests[].platform | "\(.os)/\(.architecture)"' \
    | tr '\n' ' '
  echo
done
# Expected: each image shows linux/amd64 linux/arm64

# 3. Smoke-test the GHCR pull from a clean checkout
git clone https://github.com/neelmusic11/Nautilus_Trader_V3.git /tmp/nt-v3-smoke
cd /tmp/nt-v3-smoke
cp /path/to/secrets/.env .env  # or generate fresh per QUICKSTART
echo "GHCR_OWNER=neelmusic11" >> .env
echo "NT_V3_VERSION=$TAG" >> .env
docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml config -q  # syntax
# Don't `up -d` here — the smoke test is just the pull working
echo "✅ Smoke test passed for $TAG"
rm -rf /tmp/nt-v3-smoke
```

If any of the three checks fail: **do not promote the CHANGELOG entry from DRAFT to SHIPPED**. The pipeline produced a broken release. Fix the workflow, re-tag with a `-rc1` suffix, retry.

---

## 4. Promote CHANGELOG entry

After verification passes:

```bash
# Edit CHANGELOG.md — change "## [3.1.x] — DRAFT (...)" to "## [3.1.x] — SHIPPED — <one-line summary>"
# Update the "Pending for finalization" section to reflect what's done
# Commit + push
git add CHANGELOG.md
git commit -m "docs(changelog): promote [$TAG] from DRAFT to SHIPPED"
git push origin main
```

---

## 5. Post-release operator handoff

If you and the operator are different people, send a single message:

```
NT-V3 [3.1.x] is shipped.
GHCR images: ghcr.io/<owner>/nt-v3-*:[3.1.x]
GitHub Release: <link>
Production deploy:
  cd /path/to/NT-V3
  git pull
  docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
  docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
Watch: docker logs -f nt-v3-manager  (5 min for warmup)
```

Operator should confirm pull succeeds + dashboard reachable + `[cdc.lag]` lines steady before closing the release.

---

## 6. First-tag risk register

The `release.yml` workflow has been authored but never executed end-to-end. The first real tag is itself a smoke test. Watch for:

| Failure mode | Likely cause | Fix |
|---|---|---|
| GHCR push fails with 403 | Repo's GitHub Actions doesn't have `packages: write` permission | Settings → Actions → General → Workflow permissions → "Read and write permissions" |
| `cibuildwheel` errors on arm64 | QEMU emulation slow / OOM on free-tier runner | Either: split arm64 into a dedicated runner (`runs-on: ubuntu-latest-arm64`) OR increase timeout; OR build only amd64 first release |
| Provenance attestation step fails | `id-token: write` permission missing | Same fix as 403 (workflow permissions) |
| Image push hits rate limits | Free-tier GHCR pulls/pushes throttled | Authenticate via `GITHUB_TOKEN`; not a real concern at our scale |
| Wheel SHA mismatch in GitHub Release | `actions/upload-release-asset` clobbered an in-flight asset | Re-run with `--clobber` (already in workflow) |

If the first tag fails: **keep the failed tag immutable** — deleting and re-pushing the same tag rewrites history and confuses consumers that already fetched it. Fix the workflow, then publish a new patch or rc tag instead.

```bash
# fix release.yml, commit, push to main
git tag -a v3.1.16-rc1 -m "retry: fix release workflow"
git push origin v3.1.16-rc1
```

The DRAFT CHANGELOG entry is your safety net — it stays DRAFT until a successful release end-to-end.

---

## 7. Image inventory

Every release publishes:

1. canonical `nautilus_trader` wheels built from this repo's vendored `nautilus_core/`
2. `SHA256SUMS.txt` for those wheels
3. 5 platform images to `ghcr.io/<owner>/`

| Image | Source |
|---|---|
| `nt-v3-manager` | `nui/manager/Dockerfile` |
| `nt-v3-binance-data-updater` | `ops/binance-data-updater/Dockerfile` |
| `nt-v3-health-monitor` | `ops/health-monitor/Dockerfile` |
| `nt-v3-postgres` | `postgres/Dockerfile` |
| `nt-v3-nautilus-runner` | `runner/Dockerfile` (used by every strategy plugin) |

Wheels and images are built for `linux/amd64` and `linux/arm64`.

---

## 8. Tag scheme (semver)

| Channel | Trigger | Tags applied |
|---|---|---|
| **stable** | tag matches `vX.Y.Z` (no suffix) | `vX.Y.Z`, `vX.Y`, `vX`, `stable` |
| **develop** | tag includes a pre-release suffix (`v3.0.0-rc1`, `v3.1.0-beta`) | `vX.Y.Z-rc1`, `develop` |

The "rolling" tags (`stable`, `develop`, `vX`, `vX.Y`) are convenience references; pin to `vX.Y.Z` for reproducible production deploys.

---

## 9. Operator deploy / upgrade / rollback

### Initial deploy from GHCR

Once images are published, operators switch from local-build to pre-built via the prod override:

```bash
# In .env
GHCR_OWNER=neelmusic11
NT_V3_VERSION=v3.1.17
NT_V3_RUNNER_IMAGE=ghcr.io/neelmusic11/nt-v3-nautilus-runner:v3.1.17

docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

Or use the fast-install script for end users (`./scripts/install-from-release.sh`) — see [QUICKSTART.md](../QUICKSTART.md) §6.

### Upgrade

```bash
git pull
# Bump NT_V3_VERSION (and the matching runner image tag) in .env.
# Both env vars must move together — the runner image tag is part of the pin.
docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

The upgrade is staged: `pull` downloads new images while the old ones keep running; `up -d` then replaces containers one at a time, respecting healthcheck dependencies.

### Rollback

```bash
# Revert NT_V3_VERSION (and the matching runner image tag) in .env to the
# previous version. Both env vars must be reverted together.
NT_V3_VERSION=v3.1.16 \
NT_V3_RUNNER_IMAGE=ghcr.io/neelmusic11/nt-v3-nautilus-runner:v3.1.16 \
  docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

Image rollback is instant (image SHAs are immutable). Schema rollbacks are separate — see [postgres/rollback/](../postgres/rollback/).

---

## 10. Verifying a published image

```bash
docker pull ghcr.io/neelmusic11/nt-v3-manager:v3.1.17
docker image inspect ghcr.io/neelmusic11/nt-v3-manager:v3.1.17

# Verify build provenance (proves it came from this repo's CI)
gh attestation verify oci://ghcr.io/neelmusic11/nt-v3-manager:v3.1.17 \
  --owner neelmusic11
```

---

## 11. Manual re-build

If a CI run fails partway and you've already pushed the tag, use the `workflow_dispatch` trigger:

```bash
gh workflow run release.yml -f tag=v3.1.17
```

This re-runs the build pipeline against the existing tag's commit.

---

## 12. Cross-reference

- `.github/workflows/release.yml` — the pipeline this runbook drives
- `docker-compose.prod.yml` — the operator's deployment compose file (pulls from GHCR)
- `docs/DISTRIBUTION_MODEL.md` — why this design is the right one for NT-V3
- `docs/NT_CORE_RELEASE_CHECKLIST.md` — canonical NT-core wheel-publication checklist
- `nautilus_core/PATCHES.md` — the custom patches that prevent vanilla PyPI install
- `CHANGELOG.md` — the release log; promote entries DRAFT → SHIPPED here only after §3 passes
