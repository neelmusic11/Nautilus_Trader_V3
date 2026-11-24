# Accounting Coordinator Runbook

## Purpose and authority boundary

The Phase 1 accounting coordinator is a read-only Binance observer and a
single PostgreSQL writer for signed account evidence. Binance supplies the
Futures USDT evidence, but Phase 1 keeps the read model in `RECONSTRUCTING` and
does not publish an authoritative account headline. The coordinator does not
place/cancel orders, size entries, allocate capital, reserve funds, compound
profits, reset accounting, or change a strategy's execution behavior.

This runbook does not authorize a signed canary, container rollout/restart,
venue-mode change, epoch activation, accounting reset, tie-out, or
`observe → display` transition. Those remain operator gates outside the
Phase 1 implementation. The only epoch-creation path in Phase 1 is the
coordinator's idempotent, database-owned bootstrap described below; it is not
an operator action.

## Data contract

- Wallet, margin, available, and unrealized values come from the signed
  Futures account observation and retain Decimal precision.
- Binance `REALIZED_PNL`, `FUNDING_FEE`, and `COMMISSION` events are retained
  with exchange signs. Phase 1 does not expose their sum as realized headline
  PnL because the approved epoch never becomes `ACTIVE`.
- Source event time and local fetch time remain separate.
- Valid zero is preserved as evidence and never treated as missing. It is not
  an authoritative Phase 1 headline.
- NT/core/per-strategy values are diagnostic: `legacy journal estimate — not
  account authority`.
- A USDT asset row and Futures Single-Asset Mode must both be proven.

The existing `/api/v1/account-state`, `/api/v1/reports/capital-summary`,
component-health/admin-health surfaces, Account/Portfolio UI, and Telegram
summary are extended. Phase 1 adds no parallel account or health endpoint.

## Modes and state transitions

| `ACCOUNTING_MODE` | Signed reads/writes | Headline authority |
|---|---|---|
| `off` | Disabled; coordinator writes only its local `off` health heartbeat | None |
| `observe` | Enabled | Diagnostic/shadow only |
| `display` | Enabled | Still withheld in Phase 1 because the read model remains `reconstructing` |

The default is `off`. An approved Phase 1 rollout may move `off → observe`
for evidence collection. After the signed canary and soak, `observe → display`
remains a separate explicit operator gate; while the epoch is
`RECONSTRUCTING`, that mode continues to withhold authoritative values and
does not activate or tie out the epoch.

| Read-model status | Meaning |
|---|---|
| `fresh` | Reserved for a later active-epoch phase; the Phase 1 coordinator cannot produce it |
| `stale` | Old/failed observation, failed income read, blocked epoch, or stale pool |
| `reconstructing` | Expected Phase 1 state while the fixed-cutoff replay evidence is collected |
| `missing` | Pool/snapshot/required amount is absent |
| `invalid_mode` | Futures USDT Single-Asset eligibility is unproven |

Only `display + fresh` sets `display_authoritative=true`. Because Phase 1 does
not activate or tie out an epoch, its normal result is
`display_authoritative=false` even when the signed snapshot and income cursor
are current.

## Leader and follower behavior

One coordinator per pool holds a session-scoped PostgreSQL advisory lock. The
64-bit key is deterministically derived from `ACCOUNTING_POOL_KEY`. The leader
performs signed reads and database writes. A follower is passive: it performs
neither.

For an eligible Binance Futures USDT pool without an open epoch, the leader
calls `public.ensure_approved_accounting_epoch(pool_id)`. This
`SECURITY DEFINER` function is owned by `accounting_owner`, executable by
`accounting_coordinator`, and can only create or return the approved
`RECONSTRUCTING` / `VENUE_INCOME_REPLAY` epoch at the fixed cutoff
`2026-10-22 19:11:53+00`. It rejects a different open epoch and supplies no
baseline wallet, activation, reset, or tie-out operation. The coordinator has
no direct insert or update privilege on `accounting_epochs`.

The Spot shadow coordinator follows the same evidence-only boundary through
`public.ensure_approved_spot_accounting_epoch(pool_id)`. The protected function
accepts only the canonical Binance Spot USDT pool identity (`pool_kind=SPOT`,
`account_mode=CASH`) and can only create or return the fixed-cutoff
`RECONSTRUCTING` / `VENUE_TRADE_REPLAY` epoch with every baseline, tie-out and
activation field null. Task 2.2 may ingest and journal immutable evidence in
that epoch, but it never derives a baseline or activates it. Task 2.3 owns the
fresh signed baseline snapshot/hash, tie-out, and atomic activation described
in the phased implementation plan's Task 2.3 Steps 2–6.

When the leader's database session closes, PostgreSQL releases the lock. A
successor resumes that same reconstruction epoch, starts income ingestion from
the covered-through cursor minus a five-minute overlap (never before the fixed
cutoff), deduplicates by stable venue identity, and advances the cursor in the
same transaction as event persistence. A successful empty income window also
advances `cursor_event_time` to the window end; otherwise an account with no
events would repeatedly replay the same range.

## Prerequisites, secrets, and roles

Required configuration when enabled:

- `ACCOUNTING_ACCOUNT_NAMESPACE`: stable non-secret account label; only its
  SHA-256 fingerprint is persisted.
- `ACCOUNTING_POOL_KEY`: stable pool/lock identity (default
  `binance-futures-usdt`).
- `ACCOUNTING_BINANCE_MODE` and `ACCOUNTING_BINANCE_FAPI_BASE_URL`: must match
  the separately approved demo/live read target.
- `secrets/binance_<mode>_api_key.secret` and
  `secrets/binance_<mode>_api_secret.secret`: credentials used by this service
  only for signed read endpoints.
- `secrets/accounting_dsn.secret`: scoped `accounting_coordinator` DSN.
- `secrets/accounting_manager_dsn.secret`: separately provisioned,
  read-only `accounting_manager` DSN mounted into the manager as
  `/run/secrets/accounting_dsn`.

Revision 011 creates:

| Role | Type | Access |
|---|---|---|
| `accounting_owner` | no-login owner | Owns accounting objects/security functions |
| `accounting_ingest` | no-login capability | Narrow observation insert/update privileges |
| `accounting_reader` | no-login capability | Named reads on five accounting tables |
| `accounting_coordinator` | service role; login after standard provisioning | Ingest + read capabilities and component-state emission |
| `accounting_manager` | service role; no-login until separately provisioned | Read capability only |

`relay_rw` receives named reads for Telegram parity. `strategy_user` and
`PUBLIC` are explicitly revoked from every new table and sequence. Provision
both service credentials separately with
`scripts/provision-db-credentials.sh`; apply memberships and named grants with
`scripts/role-separation-grants.sql`. The manager opens a dedicated
`accounting_manager` pool rather than using its general PostgreSQL pool for
these reads. Do not copy the coordinator DSN into the manager or hand-grant
broad rights.

## Observation and health checks

Use read-only checks first:

```bash
docker compose ps accounting-coordinator
docker compose logs --tail=200 accounting-coordinator
curl -sS -H "Authorization: Bearer <token>" \
  http://localhost:8095/api/v1/account-state
curl -sS -H "Authorization: Bearer <token>" \
  http://localhost:8095/api/v1/component-health
curl -sS -H "Authorization: Bearer <token>" \
  http://localhost:8095/api/v1/admin/health
```

Inspect the pool/epoch, `status`, `freshness.age_s`, source event time, fetch
time, reconstruction state, and `display_authoritative`. `reconstructing` is
expected; current snapshot and income coverage show progress but do not
activate the epoch. The coordinator targets a five-second cycle; its container
healthcheck fails when the local heartbeat is over 30 seconds old or the cycle
state is `stale`. The manager's `admin/health` accounting probe uses the
separate `accounting_manager` pool and reads only the five accounting tables;
it does not depend on the coordinator's component-state event. A current
`RECONSTRUCTING` pool/epoch is reported healthy. An unavailable coordinator
makes accounting stale/unknown but does not stop manager or strategy exits.

Useful read-only SQL:

```sql
SELECT pool_key, eligibility_state, ineligibility_reason, updated_at
FROM accounting_pools;

SELECT pool_id, state, cutoff_at, is_reconstructed, reconstruction_method,
       baseline_snapshot_id, baseline_source_hash
FROM accounting_epochs
WHERE state <> 'CLOSED';

SELECT pool_id, source_endpoint,
       cursor_event_time AS income_covered_through, overlap_boundary,
       last_successful_fetch, coordinator_revision
FROM accounting_ingestion_watermarks;
```

Do not query secrets, mutate evidence, or use signed ad-hoc reads during an
unapproved diagnostic session.

## Incident decisions

| Symptom | Check | Action boundary |
|---|---|---|
| `follower` | Confirm another instance is leader | No action when a healthy leader exists |
| `missing` | Mode, namespace, scoped DSN, mounted Binance secrets | Correct configuration only in an approved rollout; never seed a balance |
| `stale` | First account/income error, fetch age, endpoint/mode alignment | Keep the epoch; do not substitute legacy totals |
| `reconstructing` | Fixed cutoff, snapshot freshness, and `income_covered_through` movement | Expected while Phase 1 collects evidence; investigate a stuck cursor, but do not activate, reset, or tie out the epoch |
| `invalid_mode` | USDT asset and Futures Single-Asset Mode | Correct venue configuration under operator control; do not bypass eligibility |
| DB session loss | Logs and component health | Runtime reconnects and re-elects; preserve the epoch and watermark |

## Rollback and schema safety

Application rollback is forward-operational:

1. Obtain approval for a controlled configuration rollout.
2. Set `ACCOUNTING_MODE=off` for coordinator, manager, and relay together.
3. Confirm the headline is no longer authoritative and retain all observation
   tables for audit/recovery.

Revision 011 downgrades only when all five tables are empty. If any pool,
epoch, snapshot, event, or watermark exists, downgrade fails with
`refusing downgrade 011: accounting evidence exists`; this is intentional.
Never truncate/delete evidence, edit baseline provenance, manually create or
activate an epoch, record tie-out evidence, or create a reset to force
downgrade. The constrained automatic bootstrap is the only Phase 1 exception
to the no-epoch-creation operator boundary.

## Release and operator gates

Local release evidence is produced by:

```bash
./scripts/test-accounting-release.sh phase1
```

The artifact is revision-labelled under
`docs/sys_docs/_forensics/accounting/phase1/`. It is test evidence only and
does not authorize deployment.

After code review, an operator must still approve and witness:

1. a signed read-only comparison against the intended Binance account;
2. verify income pagination and covered-through progress from the fixed
   `2026-10-22 19:11:53+00` cutoff, including an empty window;
3. stable deduplication over leader restart/failover;
4. one full funding interval or 24-hour observation soak, whichever is longer;
5. revision-labelled images and evidence; and
6. explicit approval before any `observe → display` transition, with
   confirmation that the epoch remains `RECONSTRUCTING` and no activation,
   reset, or tie-out action was taken.

Phase 2–5 work—journal/reset, strategy attribution/allocation, reservations,
and rolling-wallet sizing—remains out of scope.
