# Reconciliation identity-repair operator runbook

Status: implementation evidence only. This runbook does not authorize a deployment, migration, repair, container restart, or release.

## Safety boundary

Automatic enqueue remains off. There is no manager API or UI control that enables it. The only operator action queues one versioned command so the Strategies actor can acquire a fresh Nautilus Core readiness envelope. Fresh proof queued is not a repaired state: the database compare-and-swap and post-commit verification are still required.

The manager accepts only a repair ID and the candidate version displayed to the operator. The authenticated JWT subject becomes the audit actor. It cannot supply a PositionId, symbol, direction, venue, account, mode, instrument, opening order, evidence hash, lifecycle state, or automatic-repair flag.

The manager login is `identity_repair_manager`. It inherits only `identity_repair_intent`, connects through `identity_repair_manager_dsn.secret`, and has no direct table rights. Its supported database surface is limited to:

- `read_reconciliation_identity_repair_model`
- `create_reconciliation_identity_repair_command`

If the secret, role, migration, function grant, or authenticated manager session is unavailable, only the identity-repair panel fails closed.

## States shown to the operator

| Displayed state | Meaning | Operator action |
|---|---|---|
| Needs decision | Candidate is complete but requires explicit approval | Review exact scope and evidence, then queue fresh proof if eligible |
| Fresh proof queued | Command is durable; Core proof and apply have not completed | Observe; do not submit another candidate version |
| Pending verification | The identity CAS committed and fresh post-commit verification is required | Observe durable retries |
| Manual review required | Five verification attempts did not prove a terminal result | Stop and escalate |
| `operator_repaired` | Fresh native verification proved the committed identity | Record evidence; no further action |
| `verification_failed` | Fresh native proof established a contradictory same-side identity | Stop and escalate |
| Hard blocked or unavailable | Scope/evidence/capability is not eligible | Do not bypass the block |

## Mandatory preflight

Run these checks only in an approved maintenance/rehearsal environment with the correct read-only or migration role. Capture the complete output. Do not infer migration state from source files.

Before the forward migration, require an absent migration-58 ledger row and no prerelease identity-repair roles, relations, functions, triggers, constraints, or migration-owned columns on `live_trades`/`nui_commands`. Migration 58 repeats this ownership preflight inside its transaction and refuses to adopt any existing object. After an approved forward application, rerun the checks below and require the exact checked-in checksum and role topology.

```sql
SELECT filename, checksum FROM schema_migrations
 WHERE filename = '58_reconciliation_identity_repair.sql';

SELECT singleton, auto_enqueue_enabled, approved_dry_run_digest,
       reviewed_by, reviewed_at, enabled_by, enabled_at
  FROM reconciliation_identity_repair_control;

SELECT rolname, rolcanlogin, rolinherit
  FROM pg_roles
 WHERE rolname IN (
   'identity_repair_owner', 'identity_repair_intent',
   'identity_repair_executor', 'identity_repair_manager'
 );
```

Fail the preflight if migration 58 is absent or its checksum differs from the checked-in ledger tail; if any pre-release migration-58 object exists without the ledger row; if automatic enqueue is true; or if the role/grant topology differs from the migration. Never repair those conditions by hand in a live database.

Before a future approved rollout, stage the dedicated secret with the existing credential workflow and verify the generated DSN names `identity_repair_manager`, not an admin, strategy, market-data, or executor login:

```bash
./scripts/provision-db-credentials.sh          # stage secret files only
./scripts/provision-db-credentials.sh --verify # future approved live auth check
```

The default stage mode writes local secret files and must itself be run only during an approved rollout preparation. The `--verify` mode connects to the target database, and `--apply` changes the target role; both are separate privileged rollout actions and are not authorized by this runbook.

## Manual operator flow

1. Open **Health → Position identity repair** and confirm the banner reads **AUTO ENQUEUE OFF**.
2. Select **Review**. Compare manager StrategyId, NT StrategyId, venue, account, position mode and source, canonical instrument, journal PositionId, current cache PositionId, native reported PositionId, opening ClientOrderId, direction, and quantities. Keep the three PositionId roles distinct: the journal ID is the stale value, while the current-cache and native-reported IDs must identify the same replacement target.
3. Every invariant evidence check must pass: native readiness, identity, position mode and source, opening order, direction, quantity, entry price, freshness, and conflict ownership. In this release boundary, `quantity_matches` and `entry_price_matches` must both pass. Any mismatch is a hard blocker and must remain non-actionable. Database-enforced tolerance policy is deferred; do not substitute operator judgement or a runbook-only threshold.
4. Select **Queue fresh proof**, type the displayed confirmation text, and submit once. The request contains only `repair_id` and `expected_candidate_version`; CSRF and authenticated subject are server enforced.
5. Record the returned command ID and candidate version. A stale version or ineligible candidate must return a conflict and requires a fresh review.
6. Observe the durable lifecycle. Do not report success at queued, processing, or `pending_verification`. Success exists only at `operator_repaired`; contradictory native proof ends at `verification_failed`; exhausted unproven attempts end at `manual_review_required`.

## Restart, response-loss, and durable state

The durable command/outbox state is the `nui_commands` row plus the candidate and append-only `reconciliation_identity_repair_audit`; the bridge's pending proof is not an outbox. After a manager, bridge, or process restart:

- an unclaimed or expired initial command is eligible for an exact lease reclaim;
- an apply that committed before response loss is replayed from the durable commit audit rather than applied again;
- `pending_verification` is recovered from the database and receives a fresh readiness request;
- a lost verification terminal is retried only after the database verification lease expires;
- the fifth unproven result or expired fifth claim moves to `manual_review_required`;
- generic command reapers and retention must not steal or prune nonterminal identity-repair verification work.

Never edit `nui_commands`, the candidate ledger, audit rows, or `live_trades.nt_position_id` to accelerate recovery.

## Rollback refusal

Rollback is a separately approved maintenance operation. Stop and escalate instead of running it when any of these are true:

- active rebind_position_identity commands exist in queued, processing, claimed, pending, or manual-review verification states;
- any candidate is `repairing` or `pending_verification`;
- any repaired candidate lacks its immutable commit and verification audit chain;
- multiple complete-scope open rows would collide with the legacy `(strategy_id, symbol, pos_dir)` unique index restored by rollback;
- the checked-in rollback has not passed a disposable-PostgreSQL forward/rollback rehearsal on the exact release commit;
- a backup, restore point, maintenance window, or named operator approval is absent.

Rollback must revoke the manager's database/schema privileges and capability membership before dropping its role. It must never use `CASCADE`, delete forensic evidence, or rewrite journal identity to make the legacy index fit.
It also requires the exact migration-58 ledger checksum and every migration-owned `live_trades` column before removing schema. If the legacy `uniq_live_trades_open` index name is already occupied, rollback refuses rather than accepting an unknown definition.

## Offline evidence for this change

The following checks do not touch a deployed database or container:

```bash
pytest -q \
  tests/test_identity_repair_manager_api.py \
  tests/test_identity_repair_manager_schema.py \
  tests/test_identity_repair_manager_ui.py \
  tests/test_identity_repair_operator_runbook.py \
  -o addopts=''

./scripts/sync_schema_migrations_checksums.sh --check
git diff --check

cd nui/manager/static/v3
npm run build

cd ../../..
NODE_PATH=/tmp/ntv3-playwright-deps/node_modules \
  /tmp/ntv3-playwright-deps/node_modules/.bin/playwright test \
  --config=tests/ui/playwright.config.js
```

The screenshot evidence is under `tmp/screenshots/identity-repair/manager-flow/`. The deterministic fixture server serves the checked-in built assets and validates the exact two-field POST; it is not shipped fallback data.

## Isolated runtime evidence

The 2026-10-21 operator-authorized release-gate extension used only uniquely named containers labeled `codex.identity-repair-test=true`, loopback ephemeral ports, and anonymous storage. It proved:

- an actual fresh actor process can reclaim an expired durable command after the first process loses its in-memory Core request, advancing `retry_count` exactly from 1 to 2 and emitting a distinct request ID;
- a committed apply whose child process returns no response is replayed by a new process from one durable commit audit rather than applying again;
- the exact migration-58 file applies to a production-shaped 01–57 schema at checksum `e53761ad6a64b202962a8ec7966e1d1d`, remains default-off, and the checked-in rollback removes its owned objects and restores the canonical legacy open-row index;
- the checked-in manager UI can authenticate, review exact evidence, and queue one versioned intent through the actual restricted `identity_repair_manager` PostgreSQL login, with no direct repair-table access; and
- Automatic enqueue remained false before and after every isolated gate.

The database-backed browser flow passed with the full Playwright suite at `14 passed`. Its thirteen-frame auto-screenshot trail is under `tmp/screenshots/IdentityRepairDB/restricted_role_operator_flow/`. The fixture uses a per-run loopback port and token-authenticated readiness endpoint; teardown force-reaps only disposable containers carrying that exact run token. These disposable results do not authorize running the same operations against a deployed database.

## Read-only live-stack validation — 2026-10-21

This observation used Docker inspection, health endpoints, and one PostgreSQL `READ ONLY` transaction. It did not start, stop, recreate, or rebuild a container; apply a migration; write a secret; change a role; enqueue a command; or mutate application data.

Observed state:

- Every strategy-runner container is stopped and no strategy process is present. PostgreSQL, manager, backup services, data updater, instrument provider, health monitor, Telegram relay, and socket proxies are running and healthy.
- `nt-v3-redis` is stopped. Its existing container cannot start because the bind-mount source `ops/redis/redis-safe-start.sh` is a directory while the container expects a file. Do not restart or recreate it as part of this feature. Platform recovery requires its own approved maintenance action and verification.
- PostgreSQL and manager are healthy with zero recorded restarts since their current start. The manager ping returns HTTP 200. The deployed manager has no identity-repair router and returns HTTP 404 for the identity-repair list endpoint, which confirms this feature is not deployed.
- The highest applied migration is 55. Ledger rows and owned objects for `56_terminal_kill_latch.sql`, `57_restart_drawdown_baselines.sql`, and `58_reconciliation_identity_repair.sql` are all absent. Migration 58 therefore cannot be applied as an isolated next migration.
- The migration-58 fresh-install preflight otherwise passes: no identity-repair roles, relations, functions, `live_trades` columns, or `nui_commands` columns exist; the unsupported identity-scope index is absent; and the canonical legacy `uniq_live_trades_open(strategy_id, symbol, pos_dir) WHERE status = 'open'` index is present.
- The database contains 2,988 journal rows, including 39 open `live_trades` rows. Those legacy open rows have none of migration 58's complete identity tuple. They must remain incomplete and non-repairable unless a separately reviewed evidence workflow handles them; there is no automatic backfill.
- There are no nonterminal commands and no `rebind_position_identity` commands. Automatic enqueue remains `FALSE` as a release invariant; on this pre-migration stack the control table does not exist and no feature path is deployed.
- The deployed manager image has no traceable source revision label. A release must use immutable, reviewable image identifiers rather than the current `unknown` revision metadata.

Current decision: **NO-GO**. Read-only validation is complete, but it does not pass the release gate. Redis recovery, migrations 56/57, the legacy-open-row disposition, immutable image provenance, and named rollout approval remain unresolved.

## Proposed rollout sequence — not approved for execution

The phases below are ordering constraints for a later maintenance plan. Each phase requires its own named operator approval and evidence before the next phase. Failure at any gate stops the rollout; no phase may silently skip or repair an unexpected state.

1. **Phase A — platform recovery.** In a separate platform-maintenance change, reconcile the stale Redis container's file bind mount with the reviewed current Compose definition, preserve the AOF data volume, recreate only the Redis service from that approved definition, verify AOF integrity and health, and confirm all non-strategy platform services are healthy. Do not couple this recovery to identity-repair deployment.
2. **Phase B — schema catch-up rehearsal.** Restore a current production backup into a disposable environment, prove it is at migration 55, then apply 56 and 57 in order. Exercise their role, trigger, restart-latch, drawdown-baseline, backup, and failure/rollback procedures before authorizing any live schema catch-up. Repeat the migration-58 preflight afterward and require no prerelease identity-repair objects.
3. **Phase C — migration-58 maintenance window.** Keep every strategy stopped; capture a named backup/restore point; verify the exact release commits, migration checksums, legacy index, absence of 58-owned objects, and completion of 56/57; then apply migration 58 only through the approved migration process. Verify role topology, function grants, immutable control row, and `auto_enqueue_enabled = FALSE`. Do not create a repair command or backfill legacy identity.
4. **Phase D — application rollout.** Deploy immutable manager and strategy images built from the paired reviewed commits, provision the manager/executor credentials through the existing secret workflow, and verify image digests and source revisions. Keep strategy execution stopped until manager health, restricted-role access, feature-default-off behavior, and database compatibility are proven.
5. **Phase E — read-only observation.** With automatic enqueue still `FALSE` and strategies stopped, run manager/API checks and inspect legacy hard blocks without queueing a command. A later comparison of journal/cache/native identities requires separate approval to start one audited Binance Futures canary. Starting that canary, queueing a manual repair, or enabling automatic enqueue is not part of this rollout sequence.

Rollback is also phased and separately approved. Stop feature consumers before running the checked-in migration-58 rollback; satisfy every rollback-refusal predicate and retain the audit chain; verify the exact legacy index after rollback; then return to the previously proven application images. Do not roll back migrations 56/57 as an implicit part of migration-58 rollback, and do not use identity rollback as a substitute for Redis platform recovery.

## Gates that remain open

Redis platform recovery, production-shaped 55 → 56 → 57 rehearsal, legacy-open-row disposition, immutable release images, reviewed rollout/rollback approval, automatic-enqueue approval, deployment approval, and explicit operator release approval remain mandatory separate gates. No production migration or live repair has been rehearsed or authorized. Passing isolated runtime tests or reviewing screenshots does not establish deployment readiness.
