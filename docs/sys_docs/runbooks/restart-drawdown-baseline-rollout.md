# Restart Drawdown Baseline Rollout

This runbook controls rollout of migration 57 and the matching manager,
Telegram relay, and strategy-runner code. It is intentionally separate from a
normal fleet restart: a mixed release can create a restart event that no
replacement process is allowed to establish.

## Non-negotiable stop condition

> If the intended checkout SHA, resolved image digests, running container image
> IDs, or `org.opencontainers.image.revision` labels do not all identify the
> reviewed release, stop. Do not apply migrations and do not restart any
> service. In particular, the running `telegram-relay` must not be a locally
> built or mutable `:latest` image when the rest of the release is pinned.

All commands below are scoped to one explicitly selected checkout and Compose
project. They are read-only until **Approved change window**.

## 1. Select the one intended checkout

Open a new shell on the deployment host. Replace the example values with the
approved release values; do not infer them from the currently running stack.

```bash
export NTV3_CHECKOUT=/home/nautilus/NT-V3
export NTV3_EXPECTED_SHA=<reviewed-40-character-git-sha>
export NTV3_EXPECTED_TAG=<approved-immutable-tag>
export COMPOSE_PROJECT_NAME=<approved-compose-project>
export GHCR_OWNER=<approved-registry-owner>
export NT_V3_VERSION="$NTV3_EXPECTED_TAG"

cd "$NTV3_CHECKOUT"
test "$(pwd -P)" = "$(readlink -f "$NTV3_CHECKOUT")"
test "$(git rev-parse HEAD)" = "$NTV3_EXPECTED_SHA"
test "$(git rev-parse "$NTV3_EXPECTED_TAG^{commit}")" = "$NTV3_EXPECTED_SHA"
git status --porcelain=v1 --untracked-files=all
git submodule status --recursive
```

Expected: the `test` commands exit zero, `git status` prints nothing, and every
submodule line begins with a space. Any modified or untracked runtime source is
a stop condition; do not use `git clean`, `git reset`, or an ad-hoc copy to hide
it.

Define the exact Compose command once:

```bash
compose=(docker compose --project-name "$COMPOSE_PROJECT_NAME" \
  -f "$NTV3_CHECKOUT/docker-compose.yml" \
  -f "$NTV3_CHECKOUT/docker-compose.prod.yml")
"${compose[@]}" config -q
"${compose[@]}" config --images | sort
```

Expected: `manager`, `postgres`, and `telegram-relay` resolve to
`ghcr.io/$GHCR_OWNER/nt-v3-…:$NTV3_EXPECTED_TAG`. A local
`nt-v3-telegram-relay:latest` result is a stop condition.

## 2. Verify published and local image identity

Verify provenance before pulling. A release without a successful attestation
requires a documented release exception and a separately recorded digest;
never silently skip this step.

```bash
for image in nt-v3-manager nt-v3-postgres nt-v3-telegram-relay nt-v3-nautilus-runner; do
  gh attestation verify \
    "oci://ghcr.io/$GHCR_OWNER/$image:$NTV3_EXPECTED_TAG" \
    --owner "$GHCR_OWNER"
  docker buildx imagetools inspect \
    "ghcr.io/$GHCR_OWNER/$image:$NTV3_EXPECTED_TAG"
done
```

Record the platform-specific digest selected for this host. After the images
are pulled during the approved window, compare it with the local immutable
image ID and revision label:

```bash
for service in manager postgres telegram-relay; do
  container_id=$("${compose[@]}" ps -q "$service")
  test -n "$container_id"
  image_id=$(docker inspect --format '{{.Image}}' "$container_id")
  docker image inspect "$image_id" --format \
    "$service image={{.Id}} repo_digests={{json .RepoDigests}} revision={{index .Config.Labels \"org.opencontainers.image.revision\"}}"
done
```

Expected: each revision equals `NTV3_EXPECTED_SHA`; each recorded repo digest
matches the reviewed manifest. A missing or `unknown` relay revision is a stop
condition unless the release record explicitly binds its immutable digest to
the reviewed SHA.

## 3. Read-only database preflight

Use the running Postgres container selected by the same Compose project. Do
not substitute a hostname or container from another checkout.

```bash
pg=("${compose[@]}" exec -T postgres \
  psql -X -v ON_ERROR_STOP=1 -U nt_trading_ops -d nt_trading)

"${pg[@]}" -c "
SELECT filename, checksum, applied_ts
  FROM public.schema_migrations
 WHERE filename IN (
   '56_terminal_kill_latch.sql',
   '57_restart_drawdown_baselines.sql'
 )
 ORDER BY filename;"

"${pg[@]}" -c "
SELECT to_regclass('public.strategy_terminal_kill_latch') AS terminal_latch,
       to_regclass('public.strategy_restart_drawdown_events') AS restart_events,
       to_regclass('public.idx_strategy_restart_drawdown_events_newest') AS newest_index;"

"${pg[@]}" -c "
SELECT tgname, tgrelid::regclass
  FROM pg_catalog.pg_trigger
 WHERE NOT tgisinternal
   AND tgname IN (
     'trg_capture_restart_registration',
     'trg_finalize_restart_drawdown_baseline'
   )
 ORDER BY tgname;"
```

Before migration, migration 56 must be present and valid. Migration 57 may be
absent; a partial row/object state is a stop condition requiring review, not a
reason to continue. After migration, both ledger rows and all named objects
must be present.

Check the active privilege boundary:

```bash
"${pg[@]}" -c "
SELECT
  has_table_privilege('strategy_user',
    to_regclass('public.strategy_restart_drawdown_events'), 'SELECT') AS strategy_can_select_events,
  has_table_privilege('strategy_user',
    to_regclass('public.strategy_restart_drawdown_events'), 'INSERT') AS strategy_can_insert_events,
  has_table_privilege('nt_trading_ops',
    to_regclass('public.strategy_restart_drawdown_events'), 'SELECT,INSERT,UPDATE,DELETE') AS ops_owns_event_dml,
  has_function_privilege('strategy_user',
    to_regprocedure('public.capture_restart_registration_from_strategy()'), 'EXECUTE') AS strategy_can_call_capture,
  has_function_privilege('strategy_user',
    to_regprocedure('public.finalize_restart_drawdown_baseline_from_snapshot()'), 'EXECUTE') AS strategy_can_call_finalize;"
```

Expected after migration: both strategy table privileges and both direct
function privileges are `false`; the operations-role DML result is `true`.
The trusted trigger path runs as its owner and is the only establishment path.

## 4. Offline release gates

Run these against the reviewed checkout before scheduling the change window:

```bash
python3 -m pytest -q \
  tests/test_restart_drawdown_baseline_schema.py \
  tests/test_restart_drawdown_baseline_integration.py \
  tests/test_auto_remediation_restart_baselines.py \
  tests/test_operator_restart_baselines.py \
  tests/test_sdk_equity_drawdown_reporting.py \
  tests/test_kill_switch_restart_baselines.py \
  tests/test_terminal_kill_latch_remediation.py \
  tests/test_terminal_latch_restart_hardening.py \
  tests/test_operator_drawdown_surfaces.py \
  tests/test_l_release_pipeline.py
python3 -m compileall -q nui/sdk ops/telegram-relay nui/manager
./scripts/sync_schema_migrations_checksums.sh --check
git diff --check
```

The integration suite uses disposable PostgreSQL containers and tmpfs-backed
clients. It must prove `ACTUATED → registered → ESTABLISHED`, immutable first
snapshot selection, the next evaluation, and its operator notification. Never
point this test at the live database.
The explicit release-path gate is
`test_disposable_rollout_reaches_next_evaluation_and_notification`.

## 5. Approved change window

Only continue after sections 1–4 are recorded and signed off.

1. Take and verify the normal database backup.
2. Freeze automatic remediation and operator restart commands for the rollout.
3. Pull the approved immutable tag with the exact `compose` command above.
4. Re-run image identity checks before any database mutation.
5. Preview migrations with `./scripts/init-db.sh --dry-run`.
6. Apply through the repository migration driver: `./scripts/init-db.sh`.
7. Repeat the ledger, object, trigger, and privilege queries from section 3.
8. Recreate manager and relay from pinned images. Roll strategies one at a
   time under the existing fleet throttle; never parallel restart them.
9. For one canary strategy, perform one approved restart and record: event ID,
   exact old/new container IDs, expected client address, `ACTUATED` timestamp,
   replacement registration timestamp, first snapshot ID, `ESTABLISHED`
   timestamp/baseline, and the next `/pnl`/manager rendering.
10. Confirm lifetime high-water is unchanged and the restart basis is separately
    labelled before unfreezing automatic remediation.

No step should delete a restart event. Migration 57 rollback refuses to delete
event history without explicit transaction-local operator consent; preserving
the evidence is the default.

## 6. Abort and rollback

Abort if any event stays `PENDING`/`ACTUATED` past its configured window, a
replacement registers from a different address, the first valid snapshot does
not establish exactly one baseline, or an operator surface renders an
unavailable basis as zero.

- Freeze automatic remediation for the affected strategy.
- Preserve the event row and relevant audit/Telegram evidence.
- Do not edit generic metadata or `equity_peak` to manufacture a baseline.
- If an incorrect baseline was established, use only a reviewed administrative
  repair procedure; do not use the normal rollback to erase evidence.
- Roll back application images to recorded immutable digests. Database rollback
  requires separate approval because migration 57 owns durable event records
  and has explicit data-deletion guards.

## 7. Release evidence record

Attach the following to the change or pull request:

- reviewed SHA/tag and clean-checkout output;
- resolved Compose images, registry manifests, local IDs, digests, and revision
  labels, especially `telegram-relay`;
- before/after migration 56/57 ledger rows and privilege query output;
- focused pytest/compile/checksum results and disposable volume-count check;
- robustness review covering calculations, transaction locks, idempotency,
  permissions, migration/rollback provenance, and release parity;
- adversarial review covering stale writers, duplicate requests, Docker
  failure, remapping, pre-restart/non-finite snapshots, expiry, direct role
  mutation, and terminal-latch races;
- canary event ID and operator screenshots/messages.

## 8. Candidate implementation evidence (2026-10-05)

This is development evidence only; it does not authorize or claim a live
rollout.

- Focused schema, lifecycle, provenance, initdb/Alembic, restart-path, SDK,
  kill-switch, terminal-latch, operator-surface, and release tests: **169
  passed**. The only warning is the pre-existing `datetime.utcfromtimestamp`
  deprecation in `nui/sdk/client.py`.
- Disposable Docker volume count remained **2 before / 2 after** the focused
  run.
- `compileall`, schema checksum check, production Compose config validation,
  and `git diff --check` passed.
- Playwright verified the isolated manager preview with click-before/after
  screenshots. Missing drawdown renders `Unavailable`; all three bases and the
  restart event/source/state are visible; browser console errors: zero. No
  approved reference image exists for this new state.

Review pass A — robustness/accuracy — rechecked calculations, parent-row lock
scope, PENDING/ACTUATED transaction ordering, first-snapshot immutability,
trigger/index provenance, role privileges, rollback guards, and release image
parity. It found one release-blocking gap: the tagged workflow and production
override omitted `telegram-relay`. The candidate fixes both and adds a gate.
No P0/P1 finding remains in this pass.

Review pass B — adversarial — covered stale/unregistered/wrong-address writers,
newer FAILED/EXPIRED no-fallback, duplicate requests, Docker actuation failure,
container remapping, pre-restart and non-finite snapshots, expiry, direct
`strategy_user` mutation, downstream transaction rollback, and terminal-latch
lock races. No P0/P1 finding remains. The documented trust boundary remains:
another process inside the exact restarted container/network namespace shares
the same source address; operators must treat that namespace as the trusted
replacement-process boundary.
