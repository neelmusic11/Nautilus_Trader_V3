# NT-V3 Release Process

**Audience:** maintainers cutting a release; operators upgrading or rolling back a deployment.

This document covers the release pipeline for the NT-V3 platform images,
including the safety-critical `nt-v3-telegram-relay`, and the strategy runner
image (`nt-v3-nautilus-runner`).

---

## Tag scheme

NT-V3 follows a two-channel tag scheme:

- **`stable`** — production-ready releases. Operators on `latest` get this. Format: `v<major>.<minor>.<patch>` (e.g. `v0.A.0`, `v0.A`, `v0.B`).
- **`develop`** — bleeding-edge of the `main` branch. Format: `develop` (mutable) or `develop-<sha>` (immutable per push). Auto-promoted from every `main` push.

Tag-to-channel mapping:

| Channel | Source | Format | Example |
|---|---|---|---|
| stable | annotated tag on `main` | `vX.Y.Z` | `v0.A.0` |
| develop | every `main` push | `develop`, `develop-<sha>` | `develop`, `develop-abc1234` |
| RC | annotated tag on release-candidate branch | `vX.Y.Z-rc.N` | `v0.A.0-rc.1` |

Production fleet pins to a specific `vX.Y.Z` tag, never to mutable channels.

---

## Registry

All images publish to **GHCR** (GitHub Container Registry):

- `ghcr.io/neelmusic11/nt-v3-manager:<tag>`
- `ghcr.io/neelmusic11/nt-v3-nautilus-runner:<tag>`
- `ghcr.io/neelmusic11/nt-v3-instrument-provider:<tag>` (post-A4.T2 enablement)
- `ghcr.io/neelmusic11/nt-v3-health-monitor:<tag>`
- `ghcr.io/neelmusic11/nt-v3-telegram-relay:<tag>`

Pull access: public for `develop` channel; org-only for `stable` releases.

---

## Provenance

Every image build attaches a **provenance attestation** via GitHub Actions:

- Built with `actions/attest-build-provenance@v1`
- Attestation includes: workflow file, commit SHA, runner identity, build inputs
- Verify before deploy:
  ```bash
  gh attestation verify oci://ghcr.io/neelmusic11/nt-v3-manager:vX.Y.Z \
      --owner neelmusic11
  ```
- Production deploys MUST run the verify step before `docker pull`.

Supply-chain controls:
- Vendored dependencies (`nautilus_core/`) are git-pinned; SHA matches CI build inputs
- Python deps are pinned to exact versions in `requirements.txt`
- Base images pinned to immutable SHA, not `:latest`

---

## Cutting a release

1. Verify CI green on `main` (lint + migration suite + CDC translator + frontend build).
2. Tag and push:
   ```bash
   git tag -a v0.A.0 -m "Phase A done"
   git push origin v0.A.0
   ```
3. GitHub Actions release workflow:
   - Builds release-wheel for `nt-v3-nautilus-runner` (multi-arch: linux/amd64 + linux/arm64)
   - Publishes to GHCR
   - Attaches provenance attestation
   - Writes `digests/digest_<DATE>_phase_<PHASE>_done.md` with KPI snapshot
4. Smoke-test the published image on a staging operator host before promoting to production.

### Restart-drawdown release gate

Any release containing migration 57 or restart/drawdown changes must complete
[the restart drawdown baseline rollout runbook](sys_docs/runbooks/restart-drawdown-baseline-rollout.md)
before migration or service restart.

- [ ] The reviewed checkout is clean and its full SHA equals the approved tag.
- [ ] Manager, Postgres, Telegram relay, and runner manifests/digests are recorded.
- [ ] The production Compose override resolves `telegram-relay` to the same
      immutable release tag; no local or mutable `:latest` relay is permitted.
- [ ] Migration 56 terminal-latch and migration 57 ledger/object/privilege checks
      match the runbook.
- [ ] The disposable end-to-end rollout test and focused safety suites pass.
- [ ] Robustness and adversarial review evidence is attached.

**Stop:** if running relay source/image identity differs from the reviewed
release SHA, do not apply migrations and do not restart services.

---

## Upgrade procedure (operators)

Standard upgrade path for a production fleet on tag `vX.Y.Z` moving to `vA.B.C`:

```bash
# 1. Pull new tag locally
cd /home/neelesh/NT-V3
git fetch --tags
git checkout vA.B.C

# 2. Verify image provenance BEFORE pull (see Provenance section)
gh attestation verify oci://ghcr.io/neelmusic11/nt-v3-manager:vA.B.C --owner neelmusic11

# 3. Pull images
docker compose pull

# 4. Apply Alembic migrations if any (manager image boot-assert catches drift)
docker compose run --rm manager alembic upgrade head

# 5. Rolling restart with fleet-startup throttle (per fleet-startup-throttle rule)
bash scripts/fleet-restart.sh --recreate --gap 150

# 6. Verify
curl -s http://localhost:8095/api/v1/health | jq
docker ps --filter "label=nautilus.monitor=true" --format "{{.Names}} {{.Status}}"
```

Key constraint: **never parallel-restart strategy containers**. The fleet-startup-throttle rule (`scripts/fleet-restart.sh --gap 150`) sequences container recreates so the shared Binance IP rate-limit doesn't trip.

---

## Rollback procedure

Roll back from `vA.B.C` to a prior `vX.Y.Z`:

```bash
# 1. Check Alembic head expected by the prior tag
git checkout vX.Y.Z
expected=$(grep -E "^expected_alembic_head" docs/ALEMBIC_NOTES.md | awk '{print $2}')
docker compose exec postgres psql -U nt_trading_ops -d nt_trading \
    -c "SELECT version_num FROM alembic_version;"

# 2. If the live alembic_version > prior tag's expected head, run downgrade FIRST:
docker compose run --rm manager alembic downgrade <prior_expected_head>

# 3. Switch the tag
git checkout vX.Y.Z
docker compose pull
bash scripts/fleet-restart.sh --recreate --gap 150
```

**Rollback constraints:**
- Schema downgrade is required if the newer tag added Alembic revisions; the manager image's boot-time `assert_alembic_at_head()` will refuse to start otherwise.
- Some migrations (e.g. `35_audit_log_immutability`) have rollback files in `postgres/rollback/` that require explicit operator consent (a session GUC `SET nui.audit_rollback_explicit = 'I_KNOW_WHAT_I_AM_DOING';`). These are intentionally hard to run by accident.
- Data integrity is preserved through PG WAL + pgBackRest snapshots (Storage Tiering Layer 2). A rollback that requires data restore is a separate procedure — see `docs/sys_docs/STORAGE_TIERING.md`.

---

## Channel promotion

`develop` → `stable` promotion criteria (Phase A acceptance applies):

- All 11 Phase A acceptance criteria PASS against the candidate tag (`docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` §4.7)
- 7-day soak on staging with zero rollback-triggering incidents
- KPI-A/B/C in their canonical bounds (`scripts/kpi/kpi_*.sh` outputs)
- Operator sign-off in writing (per LD-30)

`stable` patches:

- Hotfix branches cut from the stable tag (e.g. `hotfix/v0.A.1` from `v0.A.0`)
- Cherry-pick the fix from `main`, tag, publish, attest
- No new features; only the targeted fix

---

## Verification matrix

After every release, operators verify:

| Check | Command | Expected |
|---|---|---|
| Image provenance | `gh attestation verify oci://ghcr.io/...` | passes |
| Alembic head | `docker compose run manager alembic current` | matches tag's expected head |
| Manager `/health` | `curl -s :8095/api/v1/health` | `status=ok` |
| Strategy fleet | `docker ps --filter "label=nautilus.monitor=true"` | all `Up`, none `Restarting` |
| KPI-A | `bash scripts/kpi/kpi_a_followup_commits.sh` | ≤5 |
| Backup pipeline | `ls -lh backups/hourly/ | tail -3` | recent dump within last hour |

---

## References

- `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` §4.7 — Phase A acceptance criteria + LD-30 sign-off
- `docs/OPS_RUNBOOK_v2.md` — on-call triage for post-deploy alerts
- `docs/sys_docs/STORAGE_TIERING.md` — backup architecture
- `scripts/fleet-restart.sh` — sequential fleet recreate (operational rule)
- `scripts/sync_schema_migrations_checksums.sh` — A2.T3 schema_migrations ledger sync
