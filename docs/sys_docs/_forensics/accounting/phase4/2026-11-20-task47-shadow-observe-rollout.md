# Task 4.7 shadow/observe demo rollout

## Outcome and current boundary

The reviewed Binance demo-account reset rollout is active in `shadow` / `observe` at exact NT revision
`4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6` (tree
`8e30117f9974fb59b35c587cd131dcca64252c17`) and Strategies revision
`0aa85dae7a3764c57eda2b80b9249b105c8dabec` (tree
`2a350f7351397bdc22f96a7e935d3c5fdb703f2a`). All six strategy runners and the four accounting platform services were healthy at the initial rollout audit on
`2026-11-19T22:51:18Z`. A later coordinator grant defect interrupted valid observation; the correction and restarted observation boundary are recorded below.

This is not authorization to enter reservation `enforce`. The valid observation baseline was restarted from fresh post-correction evidence at
`2026-11-19T23:38:47.535Z`; the earliest observation completion is therefore
`2026-11-20T23:38:47.535Z`. A funding event observed after the restarted baseline is also mandatory. At this checkpoint the post-baseline funding-event count is zero.

## Backup and rollback packet

- PostgreSQL backup: protected runtime path
  `backups/nautilus_pg_1795127566.dump`, 281,341,895 bytes, SHA-256
  `38cf52cf99074b64f2c06e015c74b8db80c8bc33b155bc7454c6aa4e6e2145cc`.
- Exact-image/runtime override: protected runtime path
  `backups/task47-demo-rollout-20261119T135848Z/task47-exact-images.override.yml`, 3,175 bytes, SHA-256
  `b93c13dd2fd93762825f8d061fa1f86d185d8bb06593b8b8343f7be5aa231839`.
- The override is ignored/protected runtime state. It pins the reviewed images and replaces the six stale `/app/sdk` mounts with the exact final NT SDK read-only mount. No operational `latest` tag was changed.

## Database and capital state

- Alembic head: `018_epoch_owned_progress`.
- Active Spot epoch: `0e59cc34-d254-4248-a0ae-a177bfdb379b`, cutoff
  `2026-11-19T07:18:16.133Z`, baseline wallet `5000 USDT`.
- Active Futures epoch: `13684387-bc5a-4a12-bc09-6227f5813cff`, cutoff
  `2026-11-19T07:18:44.719Z`, baseline wallet `5000 USDT`.
- Active fixed allocations are exactly `400 USDT` for S3, S4, S5, S6, S8, and S11. The five Futures strategies remain bounded to `3x` / `1200 USDT` gross each; S11 remains unleveraged Spot.
- Futures pool is `ELIGIBLE`. Spot remains fail-closed `INELIGIBLE` with reason `Spot opening cost basis unknown`; S11 is therefore running for observation but cannot gain entry authority.
- The default `5000 USDC` Spot balance is not in the allocation vector. It remains HOUSE / unallocated inventory and is eligible for strategy use only after an explicit future user market selection and reviewed allocation.

## Historical operational-state cleanup

Fresh signed exchange evidence after the demo reset proved zero Futures exposure, zero Futures orders, and zero Spot orders. Startup then exposed 52 pre-reset `live_trades` rows that still appeared open in the operational database: S6 1, S11 12, S3 16, S5 15, and S8 8; S4 had none. Every row predated the reset epoch cutoff.

The authenticated `/api/v1/admin/orphans/mark-closed` call reported `updated=52` but failed to commit. The database was verified unchanged after that response. This is a product defect to correct with TDD before a future release; its response was not accepted as evidence.

After taking the PostgreSQL backup above, one bounded transaction locked and revalidated the exact row IDs, strategy IDs, and reset cutoff, then soft-closed only those rows as `closed_orphan`. It deleted nothing and inserted one hash-chained `nui_audit_log` record per affected strategy in the same transaction:

- audit 687: S6, 1 row;
- audit 688: S11, 12 rows;
- audit 689: S3, 16 rows;
- audit 690: S5, 15 rows;
- audit 691: S8, 8 rows.

All five records use actor `codex-demo-reset-rollout`, action `orphan_mark_closed`, have previous and row hashes, and identify the signed flat/orderless reset evidence. Final operational open-row count for the six reviewed strategy IDs is zero.

The transaction defect was subsequently reproduced with two failing unit cases
(soft-close and purge), then corrected offline in commit `b03f3ad` by committing
the PostgreSQL transaction before emitting the success audit/response. The
focused manager/writer boundary is `25 passed`; syntax, scoped Ruff, release
manifest and diff checks pass. The running manager was not rebuilt or replaced
during observation, so the fix remains an offline input to the next reviewed
artifact rather than an unreviewed runtime mutation.

That correction was then incorporated into an offline exact-head artifact set at
NT revision `9f11a7ebd2c81b8276b5a1156f9b32a6fea03576`, input-tree SHA-256
`b2cd3cc16d9d99e90b896c8ef392388bede7270de177bfdba05fc72e86e7d7fe`:

- runner `sha256:2fb300c2227ec6db470dac47a6ea8e6ff181cdab96ae7afc9bb6d213b894c0c1`;
- manager `sha256:6cf2abf8b85964082c6f44242f9f76ecf32ed1a935dc0d8d6ca3e29acc514c7f`;
- Telegram relay `sha256:4af32ebb379c707984a40ac8808b3b4094b52806adb436c6743ba3c6b0c02cbd`;
- accounting coordinator `sha256:93c044a017b4db11280b2431de928bd9ef63ced22a5848b470a4cf9166045169`.

Canonical Phase 4 passed with the exact runner/manager/relay set and canonical
Phase 3 reused the runner without rebuilding: UI `43/43`, installed-wheel core
`486 passed / 1 skipped`, reused-image core `453 passed`, and Strategies
`187 passed`. The isolated coordinator passed exact embedded-source hashes,
offline construction, and dependency-closure checks. All four images have zero
container references and have not replaced the deployed `4c4a7fd` runtime.

## Observation interruption and coordinator grant correction

At `2026-11-19T22:59:51Z`, after exact-fill attribution became active, the
Futures accounting coordinator began failing closed with
`permission denied for table order_events`. The coordinator role had no read
grant for the immutable fill-to-`ENTRY_INTENT` evidence queried by
`load_exact_fill_evidence`; no write permission was missing or added.

The defect was reproduced before editing with two failing contracts: the static
role workflow and a disposable PostgreSQL catalog test both proved the missing
read. Commit `1c7abe7` grants `SELECT` directly to
`accounting_coordinator` only, keeps `accounting_reader`, manager and relay
denied, proves coordinator `INSERT`/`UPDATE`/`DELETE`/`TRUNCATE` remain denied,
and revokes the external top-up before revision-011 downgrade drops the role.
The focused role/schema boundary passed `29` tests and the release/observation
boundary passed `202` tests; Ruff, pycompile, manifests and diff checks passed.

The single reviewed grant was applied transactionally to the demo database.
Catalog proof after commit was: coordinator read `true`, coordinator writes
`false`, reader read `false`, manager read `false`, and relay read `false`.
The existing coordinator recovered automatically without a restart. Its health
returned to `healthy` with failing streak zero, and fresh post-recovery evidence
showed:

- Futures snapshot fetched `2026-11-19T23:38:42.675Z`, `FRESH`, followed by a
  `HEALTHY` zero-difference reconciliation at `23:38:44.129232Z`;
- Spot snapshot fetched `2026-11-19T23:38:47.535Z`, `FRESH`, while reconciliation
  remained intentionally `BROKEN` / entry-authority false because opening cost
  basis is unavailable;
- all ten reviewed services were again healthy; no service recreation or image
  replacement occurred.

Because the coordinator could not complete observation cycles during the
permission failure, the earlier elapsed interval is not counted. The hourly
read-only monitor now uses the restarted baseline above and checks attributed,
capital-bounded demo activity rather than requiring strategies to remain flat.

## Signed post-start venue state

The first signed snapshot after all six runners were healthy was fetched at
`2026-11-19T22:47:40Z`:

- Futures: `5000 USDT` wallet, margin and available; zero non-flat positions among the signed placeholder position rows; zero open orders; `FRESH`.
- Spot: `5000 USDT` free and zero locked; zero open orders; `FRESH`.
- Spot inventory with a non-zero balance: only `5000 USDC` free and zero locked, retained outside strategy capital.
- Latest reconciliation: Futures `HEALTHY`, difference zero, entry authorization false because accounting is `shadow`; Spot `BROKEN`, difference zero, entry authorization false because the opening cost basis is intentionally unavailable.

No probe order, withdrawal, position close, or order cancellation was used.

## Exact runtime inventory

All six runners are healthy on
`sha256:9984fea007ce011e6b8f02be1b28174a963f290bd8fb4bf5f62fdcc246dd7e12`
(`nt-v3-accounting-task46-runner:4c4a7fdca9b7`) with
`STRATEGY_ACCOUNTING_MODE=shadow`, `CAPITAL_RESERVATION_MODE=observe`, and the exact final NT SDK mounted read-only:

- `nt-v3-at-v11-ho` (S6);
- `nt-v3-s3-machete-v8b`;
- `nt-v3-s4-ralli-v1`;
- `nt-v3-s5-elliot-v5ho-30m`;
- `nt-v3-s8-elliotv5ho-5m`;
- `nt-v3-ns4dca-ctl` (S11).

Each runner cached zero orders and positions and reconciled zero venue orders, fills, and positions before its strategy node entered `RUNNING`. Starts were deliberately serialized by the 150-second fleet startup lease.

The platform services are healthy on the exact final images:

- manager `sha256:360404747852de02de6434c8f76d0a20a55e7d811583d0d5cdcf5a78f184221a`;
- Telegram relay `sha256:c81269abb4cd0dbd0e584c12a6dc1fe086205f6c2b24f7609909772ad40bc5d0`;
- Futures and Spot coordinators `sha256:5c271adec43289ad0432b62b525fd8427d3ea6a0c107d4cdc268abafd319bff8`.

The initial 20-minute bounded scan was clean. The subsequent coordinator permission incident is not concealed by that earlier result and is classified above. After the grant correction all ten services returned healthy. The four platform services remain in `shadow` / `observe`; coordinators retain ledger `shadow`.

## Cleanup and next gate

- The temporary four-link Playwright shim and `/tmp/task47-playwright-final2.ehEape` runtime are absent; frontend `node_modules` is preserved.
- Builder cache is `0B`; dangling image prune reclaimed `0B` after the offline
  `9f11a7e` artifact verification.
- Final images, Task 4.4 historical image, operational images, and running container identities are preserved.
- Release and Strategies repositories were tracked/index clean apart from previously protected untracked generated evidence and test results.

The next runtime action is observation only. Do not enable reservation enforcement until both 24 hours from `2026-11-19T23:38:47.535Z` and a funding event after that baseline are durably proved, the final release head includes both operational corrections in reviewed artifacts, and the final canary preflight remains clean.
