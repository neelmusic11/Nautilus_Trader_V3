# Fleet Capacity Phase 6: Ownership Repair and Rollout Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Repair current ownership, apply the tested migration, redeploy all six paused strategies, restart them safely, and return the Demo fleet to live operation through sequential canaries.

**Architecture:** A read-only evidence report precedes every mutation. Migration and image/config rollout occur with entries paused. Ownership is seeded from immutable order/fill/position-side evidence, then strategies are resumed one at a time only after their authoritative capacity snapshot matches Binance Demo.

**Tech Stack:** Docker Compose, PostgreSQL, Binance Demo APIs, NT-V3 manager command bus, pytest, shell runbooks

---

## Chunk 1: Repair Tooling and Deployment

### Task 1: Build evidence-only ownership repair tooling

**Files:**
- Create: `scripts/audit_strategy_position_ownership.py`
- Create: `scripts/seed_strategy_position_claims.py`
- Create: `tests/test_strategy_position_ownership_tools.py`
- Create: `docs/sys_docs/runbooks/fleet-position-capacity-rollout.md`

- [ ] Freeze CLI contracts in tests. Audit: `--dsn-file --account-namespace --mode demo --account-type futures|spot --strategy-id <repeatable> --output <json>`; exit 0 clean, 2 ambiguity/quarantine, 3 unavailable evidence, 4 invalid input. Seed: the same identity inputs plus `--audit <json> --audit-sha256 <64hex> --confirm 'SEED CAPACITY CLAIMS <first12>'`; exit 0 applied/idempotent, 2 evidence block, 4 confirmation/hash/input failure.
- [ ] Write failing tests for deterministic canonical JSON (sorted keys, Decimal strings, UTC timestamps, schema version, read-only transaction marker), refusal on ambiguous QNT/REZ evidence, typed confirmation, idempotent seeding, and no claim mutation without venue/order identity.
- [ ] Implement the audit tool with `SET TRANSACTION READ ONLY`, DSN from the named file only, credentials through existing Docker secrets, and the deployed-runner venue fallback (`nautilus_ui.sdk.venue_binance`, then `sdk.venue_binance`; never `nui.sdk`). Use no mutation-capable connection. Join claims, `live_trades`, `order_events`, open/recent venue orders, and position-side truth without guessing; include evidence IDs and ambiguity reasons in canonical JSON.
- [ ] Implement seeding in one transaction through revision-014 reserve/advance/quarantine functions only; re-read venue evidence and audit hash under the same pool/instrument lock, write same-transaction capacity audit events, and make retries idempotent by request ID.
- [ ] Run `pytest -q tests/test_strategy_position_ownership_tools.py`; expect pass.
- [ ] Commit with `feat: add position ownership repair tooling`.

### Task 2: Pre-deployment gate

- [ ] Before the first live mutation, create the evidence manifest and record the user's explicit current-task authorization to finish through Demo-live redeployment; stop if authorization is absent, withdrawn, or superseded.
- [ ] Assign `ARTIFACT_DIR` to the explicit absolute rollout-evidence path, reject empty/root/out-of-worktree values, and create it with `mkdir -p -- "$ARTIFACT_DIR"`; record the resolved path before any redirected command.
- [ ] Create an append-only evidence directory `artifacts/fleet-capacity/<UTC-YYYYMMDDTHHMMSSZ>/`; every mutation step writes a preceding canonical JSON/text checkpoint plus SHA-256 manifest.
- [ ] Verify all six strategies remain `status=paused` and metadata `paused=1` using `docker exec nt-v3-postgres sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -P pager=off -c "SELECT s.id,s.status,m.value AS paused FROM strategies s JOIN metadata m ON m.strategy_id=s.id AND m.key='\''paused'\'' WHERE s.id IN ('\''s3_machete_v8b_binance_nt'\'','\''s4_ralli_v1_binance_nt'\'','\''s5_elliotv5ho_30m_binance_nt'\'','\''at_v11_ho_binance_nt'\'','\''s8_elliotv5ho_5m_binance_nt'\'','\''ns4dca_ctl_binance_nt'\'') ORDER BY s.id;"'`; require six `paused|1` rows.
- [ ] Capture `docker inspect` image IDs/labels, both repository commits/statuses, open venue positions/orders, and journal counts. Stream a logical backup to the host evidence directory with `docker exec nt-v3-postgres sh -lc 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$ARTIFACT_DIR/fleet_capacity_pre014.dump"`; require a zero exit, non-zero file, SHA-256 entry, and successful host `pg_restore --list "$ARTIFACT_DIR/fleet_capacity_pre014.dump"` before any migration.
- [ ] Run the ownership audit and resolve QNT/REZ only from immutable evidence; if evidence is insufficient, keep S3/S5 paused and continue only with independently safe strategies.
- [ ] Run every exact pytest command listed in Phases 1–5; require zero failures and zero skips for PG/claim/venue safety tests. Save outputs in the evidence directory.
- [ ] Build one versioned shared runner from the repository contract: `docker build --build-arg NT_CORE_BUILD_MODE=local --build-arg NTV3_BUILD_COMMIT=<exact-ntv3-sha> -t nt-v3-nautilus-runner:fleet-capacity-<short-sha> -f runner/Dockerfile .`; separately build the manager only if its image-baked code changed. Do not invoke overlay service builds because the overlays declare only `image:`. Inspect labels, smoke-test the new runner, capture its digest, and record the exact mounted Nautilus_Strategies commit in the manifest.
- [ ] Persist/export `NT_V3_RUNNER_IMAGE` as that exact verified versioned tag (or immutable digest) before every compose render and recreation. Assert each rendered strategy service image equals the recorded value; refuse deployment if any overlay resolves to the default `nt-v3-nautilus-runner:latest` or another image.

### Task 3: Apply migration and seed claims

- [ ] Run `docker compose run --rm --no-deps --entrypoint sh manager -c 'alembic -c /app/alembic/alembic.ini upgrade 014_position_capacity_claims'`; stop on non-zero.
- [ ] Query `alembic_version`, `information_schema`, `pg_proc`, `information_schema.role_table_grants`, and `information_schema.role_routine_grants`; require one head, all lifecycle columns/functions, no direct strategy-user DML, and intended EXECUTE grants.
- [ ] Start a one-off container from the exact previous runner image against the migrated database and execute its legacy `SELECT ... WHERE active IS TRUE`; require success and conservative visibility of quarantined/flat-retained rows before retaining revision 014 for rollback compatibility.
- [ ] Run the evidence audit again against migrated data; expect legacy active rows quarantined and no silent flat claims.
- [ ] Seed unambiguous current ownership; leave ambiguous keys quarantined and their strategies paused.
- [ ] Compare seeded claims to Binance Demo positions and open orders; require exact pool/instrument/side coverage.

### Task 4: Redeploy and restart all six strategies paused

- [ ] Set `POSITION_CAPACITY_MODE=observe` in all six overlays, render compose, and recreate S3, S11, S4, S5, S8, then S6 one at a time with `docker compose -f docker-compose.yml -f strategies.d/<overlay>.yml up -d --no-deps --force-recreate <service>`; do not resume entries.
- [ ] For each restart, wait at most 120 s for Docker healthy, then require persisted pause, expected image/source commit, `expected_mode=demo`, pool metadata, worker/repository healthy, and an authority snapshot. Compare snapshot to venue/orders/journal and record parity before setting that service to `POSITION_CAPACITY_MODE=enforce` and recreating it still paused.
- [ ] Restart the manager only if its deployed code/config changed; verify command bus and health endpoint afterward.
- [ ] Confirm no increasing order was submitted during migration/restarts.

### Task 5: Sequential Demo canaries and live return

- [ ] Resolve the configured manager port from `.env` without printing secrets and set `NTV3_MANAGER_URL="http://127.0.0.1:${NT_V3_MANAGER_PORT:-8095}"`. Immediately before each resume require durable pause readback, exact snapshot-to-venue equality, zero `QUARANTINED`/unresolved claims for that strategy, worker/repository health, mode/pool metadata, and an audit checkpoint. Resume with `python -m ntv3 strategy resume <alias>` using `NTV3_TOKEN` without printing it; require exit 0 and a completed audited command acknowledgement.
- [ ] Immediately before the first resume, confirm no later user instruction revoked or superseded the recorded authorization; stop rather than resume if it has.
- [ ] Resume S3 first for Futures only after QNT/REZ are unambiguous; separately resume S11 first for Spot. Observe one actual Demo entry and one actual exit lifecycle for each before any next strategy.
- [ ] Then resume S4, S5, S8, and S6 one at a time, observing one entry and exit lifecycle for each. Any failed canary causes immediate durable re-pause and stops further resumes in that account pool; S3/S5 never resume while their collision remains unresolved. Ambiguous containers may restart paused solely to manage proven exits.
- [ ] Verify no strategy exceeds its total or side-specific cap including pending entries/exits.
- [ ] Verify all intended strategies report online, `paused=0`, healthy heartbeats, Demo mode, and authoritative ownership/capacity metadata.
- [ ] Record final venue positions/orders, claims, container digests, commits, test evidence, and rollback points in the rollout runbook.

### Task 6: Rollback drill and final verification

- [ ] Before final declaration, choose a flat/low-risk canary, durably pause it, recreate it once with the exact previous image/config, prove pause persists and exit handling remains available against retained revision 014/claims, then restore the new image still paused and re-audit/re-register ownership before resume.
- [ ] Run fresh: all Phase 1–5 pytest commands; six compose renders; six Docker health checks; command-bus status; pause metadata; capacity metadata; claim/venue/order equality; open/pending cap assertions; image digest/commit checks; and last-heartbeat freshness. Require zero safety skips and store output hashes.
- [ ] Declare live only when all six intended strategies have audited resume completion and every fresh verification passes; otherwise report the exact paused subset and blocker.
- [ ] Commit the completed rollout evidence with `ops: record fleet capacity rollout`.
