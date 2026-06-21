# Phase 15 Live-State Reaudit and Remediation Instructions

Audit timestamp: 2026-06-20T01:08:26+04:00  
Scope: NT-V3 manager, Nautilus strategy runtime, command lifecycle, market-data freshness, operator UI/API health.  
Mode: original audit plus 2026-06-20 implementation/runtime update for findings 1-13.

## Evidence Boundary

This document is based on live containers, live Postgres state, runtime logs, focused pytest runs, and source files under:

- `/home/neelesh/NT-V3`
- `/home/neelesh/Nautilus_Strategies`

Commands used for the audit included:

```bash
docker ps
docker compose --env-file /home/neelesh/NT-V3/.env -f /home/neelesh/NT-V3/docker-compose.yml ps
docker logs --since 30m nt-v3-postgres
docker logs --since 60m nt-v3-manager
docker logs --since 24h nt-v3-binance-data-updater
docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c '...'
pytest -q tests/test_manager_operator_commands.py tests/test_command_projection_pg.py tests/test_ntv3_cli_lifecycle.py
pytest -q tests/test_command_lifecycle.py tests/test_command_lifecycle_fleet_gate.py strategies/shared/tests/test_force_exit_bridge_claim_publish.py strategies/shared/tests/test_nui_pg_wiring.py tests/test_command_projection.py tests/test_s11_force_exit_null_client_guard.py
```

Current decision: findings 1-13 now have source/test remediation recorded in this document. Findings 8-13 were closed in the second 2026-06-20 session with focused regression tests, NT-core cross-checks, and live-state probes. The manager and runner images were rebuilt and the targeted runtime services were recreated. Production command-lifecycle proof still requires a controlled real command drill because production currently has no completed `nui_commands` history to audit. Fleet readiness has one residual operational caveat: after the in-place recreate, S3 and S5 were running and subscribing to Binance feeds but still had not written their Docker health files within the observed window.

## Implementation Update: 2026-06-20 Session

Scope completed in this session: findings 1, 2, and 3 only.

Changed files:

- `/home/neelesh/NT-V3/nui/manager/routers/admin.py`
- `/home/neelesh/NT-V3/ops/binance-data-updater/scripts/binance_data_refresh_loop.sh`
- `/home/neelesh/NT-V3/ops/binance-data-updater/Dockerfile`
- `/home/neelesh/NT-V3/scripts/verify-command-lifecycle-e2e.py`
- `/home/neelesh/NT-V3/tests/test_admin_runtime_probe_columns.py`
- `/home/neelesh/NT-V3/tests/test_data_updater_funding_schedule.py`
- `/home/neelesh/NT-V3/tests/test_command_lifecycle_proof_tool.py`
- `/home/neelesh/NT-V3/docs/sys_docs/_audit/PHASE15_LIVE_STATE_REAUDIT_REMEDIATION_2026_06_20.md`

Process record:

1. Added failing tests for the audited issues:
   - admin probe columns and rollback isolation,
   - Binance funding updater 8h cadence,
   - presence of a command lifecycle proof harness.
2. Verified the tests failed before implementation:
   - `pytest -q tests/test_admin_runtime_probe_columns.py tests/test_data_updater_funding_schedule.py tests/test_command_lifecycle_proof_tool.py`
   - Result before fixes: 6 failed.
3. Implemented source fixes:
   - admin datafeed funding query now uses `funding_rates.ts`,
   - PG subscriber probes now use `live_trades.last_price_ts`, `order_events.created_at`, and `fills.fill_ts`,
   - each failed admin PG probe now rolls back before the next probe,
   - funding updater loop now runs funding at `00:00`, `08:00`, and `16:00` UTC,
   - added `scripts/verify-command-lifecycle-e2e.py` with `live-read-only` and `disposable-e2e` modes.
4. Verified new tests pass after implementation:
   - `pytest -q tests/test_admin_runtime_probe_columns.py tests/test_data_updater_funding_schedule.py tests/test_command_lifecycle_proof_tool.py`
   - Result after fixes: 6 passed.
5. Verified shell syntax and proof harness parsing:
   - `bash -n ops/binance-data-updater/scripts/binance_data_refresh_loop.sh`
   - `python3 scripts/verify-command-lifecycle-e2e.py --help`
6. Ran the proof harness against a disposable Postgres initialized from the real `postgres/init` directory:
   - `scripts/verify-command-lifecycle-e2e.py --dsn <throwaway-dsn> disposable-e2e --allow-mutate`
   - Result: command row completed with `status='done'`, `lifecycle_state='completed'`, and populated `target_position_ids`.
7. Ran the broader focused source verification:
   - `pytest -q tests/test_admin_runtime_probe_columns.py tests/test_data_updater_funding_schedule.py tests/test_command_lifecycle_proof_tool.py tests/test_enqueue_command_behavioral.py tests/test_command_projection_pg.py`
   - Result: 33 passed.
8. Ran syntax and whitespace checks:
   - `python3 -m py_compile scripts/verify-command-lifecycle-e2e.py`
   - `bash -n ops/binance-data-updater/scripts/binance_data_refresh_loop.sh`
   - `git diff --check -- <changed-files>`
   - Result: passed.

Runtime closure update:

1. Rebuilt and restarted only the affected compose services from `/home/neelesh/NT-V3/docker-compose.yml`:
   - `manager`
   - `binance-data-updater`
2. Left Postgres, Redis, and strategy containers untouched. Docker reported orphan strategy containers during `docker compose up`; they were intentionally not removed.
3. Verified target containers after replacement:
   - `nt-v3-manager`: `Up ... (healthy)`, port `127.0.0.1:8096->8095/tcp`
   - `nt-v3-binance-data-updater`: `Up ... (healthy)`
4. Verified running manager source by container introspection:
   - `MAX(timestamp)` absent,
   - `updated_at` absent from the affected admin probe source,
   - `MAX(ts)` present for funding,
   - `fill_ts` present,
   - `last_price_ts` present,
   - `conn.rollback()` present.
5. Authenticated against the local manager and exercised both affected admin endpoints:
   - `GET /api/v1/admin/datafeeds` returned HTTP 200 with 8 feeds,
   - `GET /api/v1/admin/pg_subscribers` returned HTTP 200 with 3 subscribers.
6. Verified the original Postgres failure mode is gone after exercising the endpoints:
   - `docker logs --since 5m nt-v3-postgres 2>&1 | grep -E 'column .*does not exist|current transaction is aborted|ERROR' || true`
   - Result: no matching output after the corrected endpoints were called.
7. Ran the funding updater sub-step manually to catch live data up immediately:
   - `docker exec nt-v3-binance-data-updater bash -lc 'python /app/scripts/fetch_data.py funding --venue binance --all'`
   - Result: `END inserted=1900 runtime_s=120.5`.
8. Verified canonical funding freshness directly from live Postgres:
   - `db_now`: `2026-06-19 21:39:51.164659+00`
   - `max_funding_ts`: `2026-06-19 21:00:00.02+00`
   - `funding_age_s`: `2391`
   - `rows`: `519806`
9. Verified focused source/test boundary after runtime replacement:
   - `pytest -q tests/test_admin_runtime_probe_columns.py tests/test_data_updater_funding_schedule.py tests/test_command_lifecycle_proof_tool.py tests/test_enqueue_command_behavioral.py tests/test_command_projection_pg.py`
   - Result: `33 passed in 17.22s`.
10. Verified live command-row availability:
    - `SELECT COUNT(*) AS command_rows, COUNT(*) FILTER (WHERE lifecycle_state IN ('completed','failed','manual_action_required')) AS terminal_rows, to_timestamp(MAX(issued_at)) AS newest_command FROM nui_commands;`
    - Result: `command_rows=0`, `terminal_rows=0`, `newest_command=NULL`.
11. Ran `scripts/verify-command-lifecycle-e2e.py live-read-only` against live Postgres through the host-mapped port:
    - Result: exited `2` with `ERROR: no command lifecycle rows found for the requested filter`.
    - Interpretation: correct non-mutating behavior. Production has no command history to prove, so this is not a lifecycle failure; it is an evidence absence.
12. Ran `scripts/verify-command-lifecycle-e2e.py disposable-e2e --allow-mutate` against a fresh disposable Postgres initialized from `/home/neelesh/NT-V3/postgres/init`:
    - `command_id`: `1`
    - `status`: `done`
    - `lifecycle_state`: `completed`
    - `target_position_ids`: populated
    - `completed`: `[1]`
    - Interpretation: canonical enqueue plus bridge-shaped claim plus real `CommandProjection.project_position_event(PositionClosed)` can complete a force-exit lifecycle row.
13. One isolated operator-query error was generated during this closure while auditing `nui_commands` with a wrong `created_at` column assumption. The schema was immediately inspected and the query was corrected to `issued_at`. Follow-up Postgres log filters were clean. This error did not come from manager/runtime code.

## Implementation Update: 2026-06-20 Findings 8-13

Scope completed in this session: findings 8, 9, 10, 11, 12, and 13.

Changed files:

- `/home/neelesh/NT-V3/nui/manager/routers/reports.py`
- `/home/neelesh/NT-V3/nui/manager/background.py`
- `/home/neelesh/NT-V3/nui/manager/notifications.py`
- `/home/neelesh/NT-V3/nui/manager/build_info.py`
- `/home/neelesh/NT-V3/nui/manager/routers/admin.py`
- `/home/neelesh/NT-V3/nui/manager/Dockerfile`
- `/home/neelesh/NT-V3/runner/Dockerfile`
- `/home/neelesh/NT-V3/docker-compose.yml`
- `/home/neelesh/NT-V3/scripts/start.sh`
- `/home/neelesh/NT-V3/postgres/init/50_strategy_instrument_claims.sql`
- `/home/neelesh/NT-V3/tests/test_a3_t1_7_reports_router_carve.py`
- `/home/neelesh/NT-V3/tests/test_notifications_silence.py`
- `/home/neelesh/NT-V3/tests/test_build_provenance.py`
- `/home/neelesh/Nautilus_Strategies/strategies/run.py`
- `/home/neelesh/Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py`
- `/home/neelesh/Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/tests/test_gates.py`
- `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py`
- `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_pg_preload_contract.py`
- `/home/neelesh/Nautilus_Strategies/tests/test_runner_nt_core_build_mode.py`

Process record:

1. Finding 8, dynamic external-order claims:
   - Added a durable explicit ownership table `strategy_instrument_claims` with a partial unique index that allows only one active owner per `instrument_id`.
   - Updated the strategy runner to merge explicit PG claims before live-trade-derived ownership hints.
   - Added fail-closed conflict detection for duplicate active strategy owners.
   - Kept DSN/table absence tolerant for rolling upgrades, but made active conflicting claims a boot-blocking error.
2. Finding 9, incomplete order lifecycle:
   - Re-audited live evidence and found the missing downstream order states were caused by S8 failing before NT-core could submit orders.
   - S8 submitted Binance futures hedging orders without a `position_id`, which NT-core rejects with `TypeError('position_id' argument was `None`)`.
   - Updated S8 to mint a hedging `PositionId` with the shared `build_hedging_position_id(...)` helper and pass it into `submit_order(order, position_id=pid)`, matching the working S5 pattern.
3. Finding 10, `/api/v1/positions` 404:
   - Added a backwards-compatible `GET /api/v1/positions` route.
   - Both `/api/v1/positions` and `/api/v1/reports/positions` now delegate to the same implementation.
4. Finding 11, stuck `strategy_up` notifications:
   - Fixed the manager background startup import to use package-relative `.notifications` in normal package execution.
   - Kept the legacy bare import only as fallback.
   - Added a stale startup-event guard so old `strategy_up` rows are marked `skipped` instead of flooding Telegram after a restart.
   - The stale guard is intentionally limited to `strategy_up`; delayed risk/error/command notifications are not suppressed.
5. Finding 12, S4 idle-in-transaction:
   - Updated S4's read-only open-trade fetch helper to `rollback()` after success and after query exceptions.
   - The rollback is intentionally used instead of commit because the helper is read-only and may share a psycopg2 connection with other strategy code.
6. Finding 13, deployment provenance:
   - Added OCI labels and runtime env build metadata for manager and runner images.
   - Added authenticated manager route `GET /api/v1/admin/build_info`.
   - Added manager helper `collect_build_info()` for deterministic provenance payloads.
   - Updated compose and `scripts/start.sh` to pass commit, branch, build date, source, component, image, and NT-core build mode into images.

Focused verification:

```bash
cd /home/neelesh/NT-V3
pytest -q tests/test_build_provenance.py tests/test_notifications_silence.py tests/test_a3_t1_7_reports_router_carve.py tests/test_f004b_positions_report_entry_ts.py
# Result: 28 passed in 0.70s

cd /home/neelesh/Nautilus_Strategies
pytest -q tests/test_runner_nt_core_build_mode.py strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_pg_preload_contract.py strategies/S4/S4_RalliV1_Binance/tests/test_gates.py tests/test_command_projection.py strategies/shared/tests/test_force_exit_bridge_claim_publish.py
# Result: 107 passed in 0.40s

python3 -m py_compile \
  /home/neelesh/NT-V3/nui/manager/routers/reports.py \
  /home/neelesh/NT-V3/nui/manager/background.py \
  /home/neelesh/NT-V3/nui/manager/notifications.py \
  /home/neelesh/NT-V3/nui/manager/build_info.py \
  /home/neelesh/NT-V3/nui/manager/routers/admin.py \
  /home/neelesh/Nautilus_Strategies/strategies/run.py \
  /home/neelesh/Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py \
  /home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py
# Result: passed

git -C /home/neelesh/NT-V3 diff --check
git -C /home/neelesh/Nautilus_Strategies diff --check
# Result: passed
```

Live DB/schema verification:

```sql
\d strategy_instrument_claims
```

Observed table:

```text
strategy_id text NOT NULL
instrument_id text NOT NULL
account_type text NOT NULL DEFAULT 'futures'
venue text NOT NULL DEFAULT 'BINANCE'
source text NOT NULL DEFAULT 'operator'
active boolean NOT NULL DEFAULT true
updated_at timestamptz NOT NULL DEFAULT now()
note text
PRIMARY KEY (strategy_id, instrument_id)
UNIQUE INDEX uq_strategy_instrument_claims_one_active_owner ON strategy_instrument_claims(instrument_id) WHERE active IS TRUE
```

Runtime deployment note:

- `scripts/start.sh` cannot be used as-is for an in-place running stack because its preflight correctly reports the already-bound manager and Postgres ports.
- The in-place deployment used the same compose files and build args directly, without deleting orphan/shelved containers.
- The shared runner image rebuilt successfully as `nt-v3-nautilus-runner:latest`; the NT-core wheel build completed inside the runner Docker build.
- The manager image rebuilt successfully as `nt-v3-manager:latest`.
- `docker compose ... up -d --build --force-recreate manager at-v11-ho ns4dca-ctl s3-machete-v8b s4-ralli-v1 s5-elliot-v5ho-30m s8-elliotv5ho-5m` completed with all targeted containers started.
- Postgres was recreated by compose dependency handling, but the named volume persisted and `strategy_instrument_claims` plus the `50_strategy_instrument_claims.sql` migration record remained present.
- Authenticated runtime API checks after recreate:
  - `GET /api/v1/admin/build_info` returned `component=manager`, `image=nt-v3-manager:latest`, `commit=d0365b765a60`, `branch=b007-s8-elliot-5m-parity`, and `build_date=2026-06-20T08:20:52Z`.
  - `GET /api/v1/positions` returned HTTP 200 with `{"positions":[]}`.
- Docker label checks after recreate:
  - `nt-v3-manager` has OCI revision `d0365b765a60`, source `local`, branch `b007-s8-elliot-5m-parity`, and title `nt-v3-manager`.
  - `nt-v3-s8-elliotv5ho-5m` has OCI revision `d0365b765a60`, source `local`, branch `b007-s8-elliot-5m-parity`, title `nt-v3-nautilus-runner`, and `ntv3.nt_core.build_mode=local`.
- Live runtime symptom checks after recreate:
  - `notification_events` shows 29 stale `strategy_up` rows marked `skipped` and one current `strategy_up` sent; old startup rows did not flood the dispatcher.
  - Manager logs since recreate had no `notifications.py not found`, `ERROR`, or `Traceback` matches in the targeted filter.
  - S8 logs since recreate had no `position_id ... None`, `TypeError`, or `ERROR` matches in the targeted filter.
  - S4/Postgres idle transaction query returned zero rows.
  - Active `strategy_instrument_claims` duplicate-owner query returned zero rows.
  - `order_events` still only contains `INITIALIZED` rows (`29` rows, no `venue_order_id` values), so order lifecycle completion still requires a controlled post-fix order.
- Fleet health after recreate:
  - Healthy within the observed window: manager, Postgres, Redis, `ns4dca-ctl`, `s8-elliotv5ho-5m`, `at-v11-ho`, and `s4-ralli-v1`.
  - Running but still `health: starting` at the last check: `s3-machete-v8b` and `s5-elliot-v5ho-30m`.
  - S3 and S5 logs showed normal feed subscriptions and no targeted `ERROR`/`Traceback` matches, but their expected health files (`/tmp/machete_15m_health`, `/tmp/elliotv5ho_30m_health`) did not exist at the last check. Treat this as a residual runtime readiness signal gap until the containers become healthy or the health-file write path is repaired.

## NT-Core Cross-Reference and Validity Matrix

This section cross-references each implemented fix against NautilusTrader/core behavior. The goal is to avoid "fixed in NT-V3 glue" claims that contradict NT-core semantics.

### Fix 1: Admin monitoring schema probes

Changed surface:

- `/home/neelesh/NT-V3/nui/manager/routers/admin.py`

NT-core boundary:

- This fix does not alter NT-core behavior. It repairs the manager/admin diagnostic read path over NT-V3 persistence tables that are fed by the Nautilus strategy bridge.
- Relevant bridge/core-adjacent source:
  - `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` writes live-trade price freshness via `last_price_ts`.
  - `/home/neelesh/NT-V3/nui/manager/pg_trades.py:809` describes `live_trades.last_price_ts` as the manager's per-strategy data-flow health source.

Validity decision:

- `funding_rates.ts` is valid because the canonical PG marketdata schema defines funding timestamps as `ts` in `/home/neelesh/NT-V3/postgres/init/10_marketdata_schema.sql`.
- `fills.fill_ts` is valid because the trading ops schema and live DB define fills by `fill_ts` in `/home/neelesh/NT-V3/postgres/init/11_trading_ops_schema.sql`.
- `live_trades.last_price_ts` is valid for writer/data-flow freshness because it is updated by the bridge on mark/price refresh and is already used by manager health code. `created_ts` would only prove row creation and would not prove a live writer is still updating open positions.
- Per-probe rollback is valid for Postgres because a failed statement aborts the transaction until rollback; without rollback, later valid probes are skipped by `current transaction is aborted`.

Evidence added:

- `/home/neelesh/NT-V3/tests/test_admin_runtime_probe_columns.py`
- Source verification: `pytest -q tests/test_admin_runtime_probe_columns.py` passed.

Runtime deployment result:

- The running manager image was rebuilt/restarted in this session.
- Authenticated calls to `/api/v1/admin/datafeeds` and `/api/v1/admin/pg_subscribers` returned HTTP 200.
- Follow-up Postgres log filters showed no repeated `timestamp`/`updated_at` schema errors from the manager/admin probes.

### Fix 2: Funding freshness and updater cadence

Changed surface:

- `/home/neelesh/NT-V3/ops/binance-data-updater/scripts/binance_data_refresh_loop.sh`
- `/home/neelesh/NT-V3/ops/binance-data-updater/Dockerfile`

NT-core boundary:

- NautilusTrader models perpetual-swap funding as `FundingRateUpdate` with an instrument id, funding rate, optional next funding timestamp, `ts_event`, and `ts_init` in `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/model/data.pyx:6027`.
- NT-core does not make the external DB fresh by itself. NT-V3 owns the Binance fetch cadence and PG persistence that strategies consume.

Validity decision:

- Binance perpetual funding is an 8h-cadence dataset. The previous once-daily `01:00` fetch plus `04:30` safety net left `funding_rates.ts` stale for much of the day relative to the manager's own 10h stale threshold.
- Running funding at `00:00`, `08:00`, and `16:00` UTC aligns the PG updater with the dataset cadence and with the admin freshness threshold.
- The command remains the existing canonical PG writer path: `scripts/fetch_data.py funding --venue binance --all`. No alternate writer or SQLite path was introduced.
- The Dockerfile change is comment/operational truth only; it does not change runtime behavior except preventing future readers from trusting the obsolete 4x/day OHLCV note.

Evidence added:

- `/home/neelesh/NT-V3/tests/test_data_updater_funding_schedule.py`
- Source verification: `pytest -q tests/test_data_updater_funding_schedule.py` passed.
- Shell verification: `bash -n ops/binance-data-updater/scripts/binance_data_refresh_loop.sh` passed.

Runtime deployment result:

- The data-updater image/container was rebuilt and restarted in this session.
- The funding sub-step was run manually through the rebuilt container to catch up live data immediately.
- Live Postgres verification showed `MAX(funding_rates.ts)=2026-06-19 21:00:00.02+00` and `funding_age_s=2391`, inside the 10h freshness threshold.

### Fix 3: Command lifecycle proof harness

Changed surface:

- `/home/neelesh/NT-V3/scripts/verify-command-lifecycle-e2e.py`

NT-core boundary:

- `PositionClosed` is the NT-core event that represents a closed position and carries the `position_id`, `closing_order_id`, `side=FLAT`, realized PnL, and close timestamps in `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/model/events/position.pyx:770`.
- `Position` requires a non-null `fill.position_id` and stores it as `self.id` in `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/model/position.pyx:38`.
- Order tags are a first-class NT-core field:
  - initialized orders accept `tags` in `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/model/orders/market.pyx:97`,
  - the base order stores `self.tags` in `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/model/orders/base.pyx:219`,
  - order events carry `tags` in `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/model/events/order.pyx:254`.
- Strategy ownership of existing venue orders is controlled by `StrategyConfig.external_order_claims` in `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/trading/config.py:51`; unclaimed reconciliation falls to `StrategyId("EXTERNAL")` in `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/live/execution_engine.py:3541`.

Validity decision:

- The proof harness does not invent a terminal state. It calls the real `CommandProjection.project_position_event(...)`, which is already designed to complete force-exit only from `PositionClosed`/position-flat proof.
- The harness explicitly persists `target_position_ids` before projection, matching the Phase 15 design that completion authority is target-position flatness, not "close submitted".
- The harness uses canonical `enqueue_command`, so it proves the manager ingress shape: command normalization, correlation id, idempotency key, `status='pending'`, and `lifecycle_state='queued'`.
- The bridge-equivalent claim in the harness uses `status='processing'` and `lease_expires_ts=NULL`, matching the lease-free force-exit claim semantics that avoid reaper double-execution.
- The harness is safe by mode:
  - `live-read-only` never writes and only reports existing lifecycle rows.
  - `disposable-e2e` refuses to run without `--allow-mutate` and is intended for throwaway DBs.

Evidence added:

- `/home/neelesh/NT-V3/tests/test_command_lifecycle_proof_tool.py`
- Source verification: `pytest -q tests/test_command_lifecycle_proof_tool.py` passed.
- Script parse verification: `python3 scripts/verify-command-lifecycle-e2e.py --help` passed.
- Disposable proof run against a fresh initdb Postgres succeeded:
  - command row created by `enqueue_command`,
  - row claimed as lease-free processing,
  - `target_position_ids` populated,
  - real `CommandProjection.project_position_event` completed it,
  - final row: `status='done'`, `lifecycle_state='completed'`.

Residual deployment condition:

- The harness proves the code path in a disposable database. It does not by itself prove a live strategy consumed `commands.exec.{sid}` or submitted a real close. Live closure still requires a controlled demo-position drill or a `live-read-only` run after a real command has executed.

### Fix 8: Durable dynamic external-order claims

Changed surface:

- `/home/neelesh/Nautilus_Strategies/strategies/run.py`
- `/home/neelesh/NT-V3/postgres/init/50_strategy_instrument_claims.sql`
- `/home/neelesh/Nautilus_Strategies/tests/test_runner_nt_core_build_mode.py`

NT-core boundary:

- NT-core reconciles externally discovered venue positions using `StrategyConfig.external_order_claims`.
- If a strategy does not provide claims, venue-reconciled positions can be assigned outside the intended strategy scope and strategy-scoped cache reads can miss them.
- NT-core expects claims to be exact instrument identifiers, not broad dynamic guesses.

Validity decision:

- The fix is loyal to NT-core because it provides exact `instrument_id` claims before boot reconciliation and does not claim all dynamic symbols opportunistically.
- The unique active-owner index prevents two shared-account strategies from claiming the same instrument at the same time.
- The runner conflict check fails closed when PG contains active duplicate ownership, which is safer than letting NT-core receive ambiguous ownership hints.
- PG/table absence remains tolerant for rolling upgrades, but this tolerance is not a live-money permission to run with unowned venue positions; operators must populate explicit claims or rely on proven `live_trades` ownership before live restarts with venue exposure.

Evidence added:

- `test_build_external_order_claims_merges_explicit_pg_claims`
- `test_explicit_pg_claim_conflict_fails_closed`
- Live Postgres table and indexes were applied and inspected.

### Fix 9: S8 hedging `position_id` on order submit

Changed surface:

- `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py`
- `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_pg_preload_contract.py`

NT-core boundary:

- NT-core `Position` construction requires a non-null `fill.position_id`.
- The Binance futures hedging execution path rejects order submission when `position_id` is missing.
- S5 already followed the correct local pattern by building a hedging position id and passing it into `submit_order(...)`.

Validity decision:

- The fix does not invent a local ID outside NT-core semantics. It uses the shared `build_hedging_position_id(...)` helper and NT-core `PositionSide.LONG`.
- The position id is supplied to NT-core at the order-submit boundary, which is the correct point for hedging account attribution.
- This removes the observed live blocker that prevented order lifecycle events from advancing beyond `INITIALIZED`.

Evidence added:

- `test_s8_open_position_submits_with_hedging_position_id`
- Live logs before the fix showed `TypeError('position_id' argument was `None`)`; post-fix code path passes `position_id=pid`.

Residual evidence condition:

- A controlled live/demo order is still needed to prove new `SUBMITTED`/`ACCEPTED`/`FILLED` rows in production `order_events`. The code defect that blocked those events is fixed, but order lifecycle proof requires a real post-fix order.

### Fix 10: Positions compatibility route

Changed surface:

- `/home/neelesh/NT-V3/nui/manager/routers/reports.py`
- `/home/neelesh/NT-V3/tests/test_a3_t1_7_reports_router_carve.py`

NT-core boundary:

- This is a manager API compatibility fix. It does not alter NT-core order, position, or cache behavior.
- It protects operator visibility of NT-V3 persisted positions by ensuring legacy UI/API callers receive the same report data as the canonical `/api/v1/reports/positions` route.

Validity decision:

- The compatibility route delegates to the same implementation as the canonical report route, so there is no second data source and no risk of divergent position semantics.
- Empty position state remains a successful empty report, not a route-not-found false empty state.

Evidence added:

- `test_positions_compat_endpoint_routed`
- Existing report route tests continue to pass.

### Fix 11: Notification dispatcher import and stale startup-event guard

Changed surface:

- `/home/neelesh/NT-V3/nui/manager/background.py`
- `/home/neelesh/NT-V3/nui/manager/notifications.py`
- `/home/neelesh/NT-V3/tests/test_notifications_silence.py`

NT-core boundary:

- Notifications are an NT-V3 operator telemetry layer and do not modify NT-core trading state.
- The fix is nevertheless safety-relevant because startup/restart visibility is part of live operational control.

Validity decision:

- Package-relative `.notifications` import matches how the manager runs as a package in the container.
- The stale guard is deliberately narrow: it only suppresses old `strategy_up` events after the dispatcher was previously offline. It does not suppress delayed error, risk, command, or trading notifications.
- Marking stale startup rows `skipped` with `sent_at` prevents a restart storm while preserving a visible DB audit trail.

Evidence added:

- `test_background_start_uses_package_notification_dispatcher`
- `test_stale_strategy_up_rows_are_skipped_not_dispatched`
- `test_stale_guard_only_applies_to_strategy_up`

### Fix 12: S4 read-only transaction closure

Changed surface:

- `/home/neelesh/Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py`
- `/home/neelesh/Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/tests/test_gates.py`

NT-core boundary:

- This is a PG persistence helper used by strategy runtime, not an NT-core transaction primitive.
- The fix must not commit or mutate NT-core trading state.

Validity decision:

- psycopg2 starts a transaction for a SELECT unless autocommit is enabled. Closing the cursor is not enough to end the transaction.
- Explicit `rollback()` after a read-only fetch closes the transaction without committing any unrelated state on a shared connection.
- The exception path also rolls back, preventing failed SELECTs from returning the connection in an aborted or idle transaction state.

Evidence added:

- `test_fetch_pg_open_trade_rows_ends_read_only_transaction`
- `test_fetch_pg_open_trade_rows_rolls_back_on_query_error`

### Fix 13: Build provenance

Changed surface:

- `/home/neelesh/NT-V3/nui/manager/build_info.py`
- `/home/neelesh/NT-V3/nui/manager/routers/admin.py`
- `/home/neelesh/NT-V3/nui/manager/Dockerfile`
- `/home/neelesh/NT-V3/runner/Dockerfile`
- `/home/neelesh/NT-V3/docker-compose.yml`
- `/home/neelesh/NT-V3/scripts/start.sh`
- `/home/neelesh/NT-V3/tests/test_build_provenance.py`

NT-core boundary:

- Provenance does not change NT-core execution behavior.
- It records which NT-core build mode was baked into the runner image, which is required because `local`, `release-wheel`, and `vendor` modes have different safety implications in this system.

Validity decision:

- OCI labels bind the image to source commit, branch, build date, source, and NT-core mode at build time.
- Runtime env exposes the same fields to the authenticated manager admin route.
- The manager route defaults unknown fields to `"unknown"` rather than hallucinating source identity.
- `scripts/start.sh` now uses the same build args for runner image creation that compose uses for manager image creation.

Evidence added:

- `test_manager_dockerfile_has_oci_build_labels`
- `test_runner_dockerfile_has_oci_build_labels`
- `test_compose_passes_manager_build_args`
- `test_admin_build_info_route_exposes_collected_metadata`
- `test_start_script_passes_runner_build_args`

## Runtime Snapshot

- Active strategy containers: `at_v11_ho_binance_nt`, `ns4dca_ctl_binance_nt`, `s3_machete_v8b_binance_nt`, `s4_ralli_v1_binance_nt`, `s5_elliotv5ho_30m_binance_nt`, `s8_elliotv5ho_5m_binance_nt`.
- `nui_commands`: 0 rows at audit time.
- `live_trades`: 0 rows at audit time.
- `fills`: 0 rows at audit time.
- `order_attempts`: 0 rows at audit time.
- `order_events`: 8 rows, all `INITIALIZED`.
- Nautilus_Strategies focused lifecycle tests: 136 passed.
- NT-V3 focused tests: 3 failed, 54 passed.

## Fix Priority

1. Fix the actively broken admin/schema probes.
2. Restore and gate funding-rate freshness.
3. Fix runtime DB path failures in S8 preload and runtime metadata publishing.
4. Fix the failing NT-V3 tests or restore the intended compatibility API.
5. Run a controlled live/simulation command lifecycle e2e that writes real `nui_commands` rows and proves end-to-end transitions.
6. Resolve remaining operational gaps before any live-money approval.

---

## 1. Admin monitoring queries non-existent DB columns

Severity: Critical  
Live-money status: source fixed; redeploy/restart required before runtime closure  
Primary files:

- `/home/neelesh/NT-V3/nui/manager/routers/admin.py:873`
- `/home/neelesh/NT-V3/nui/manager/routers/admin.py:946`

### Implementation Status

Completed in source on 2026-06-20:

- `funding_rates` query now uses `MAX(ts)`, not `MAX(timestamp)`.
- `live_trades_writer` now uses `last_price_ts`, not `updated_at`.
- `fills_writer` now uses `fill_ts`, not `created_at`.
- Failed PG probe statements now call `rollback()` before the next probe.
- Datafeed probe failures are returned as `status='error'` rows rather than silently disappearing.
- Regression test: `/home/neelesh/NT-V3/tests/test_admin_runtime_probe_columns.py`.

Runtime closure still requires rebuilding/restarting the manager container and checking Postgres logs.

### Evidence

Postgres logs repeatedly report:

```text
ERROR: column "timestamp" does not exist
STATEMENT: SELECT COUNT(*), MAX(timestamp) FROM funding_rates

ERROR: column "updated_at" does not exist
STATEMENT: SELECT COUNT(*), MAX(updated_at) FROM live_trades WHERE updated_at > NOW() - INTERVAL '60 seconds'
```

Source confirms the wrong columns:

```python
# /home/neelesh/NT-V3/nui/manager/routers/admin.py
cur.execute("SELECT COUNT(*), MAX(timestamp) FROM funding_rates")

tables = [
    ("live_trades_writer",  "live_trades",  "updated_at"),
    ("order_events_writer", "order_events", "created_at"),
    ("fills_writer",        "fills",        "created_at"),
]
```

Live schema evidence:

- `funding_rates` has `ts`, not `timestamp`.
- `live_trades` has `created_ts`, `entry_ts`, `exit_ts`, `last_price_ts`, not `updated_at`.
- `fills` has `fill_ts`, not `created_at`.
- `order_events.created_at` exists, but may be skipped after the transaction is already aborted by earlier failed statements.

### Why this violates NT-core/system loyalty

The admin endpoints are intended to be the operator's diagnostic surface. Returning HTTP 200 while internal SQL probes fail gives false confidence. A live trading operator must not see a healthy dashboard when the data freshness and writer probes are broken.

### Fix instructions

In `/home/neelesh/NT-V3/nui/manager/routers/admin.py`:

1. Replace `MAX(timestamp)` for `funding_rates` with `MAX(ts)`.
2. Replace `live_trades.updated_at` with the correct operational timestamp. Use one of:
   - `last_price_ts` if the writer health check means market-price update activity.
   - `created_ts` if the writer health check means trade-row creation activity.
   - A new explicit write timestamp column only if the schema is intentionally extended.
3. Replace `fills.created_at` with `fills.fill_ts`.
4. Prevent one failed table probe from poisoning the rest of the loop. Each table probe must run in an isolated transaction or rollback to a savepoint on exception.
5. Stop swallowing datafeed exceptions silently at lines around 871 and 891. At minimum, include a structured error entry in the response so the UI can display `error`, not stale success.

### Acceptance checks

Run:

```bash
docker logs --since 5m nt-v3-postgres 2>&1 | rg "column .* does not exist|current transaction is aborted"
```

Expected: no rows.

Run:

```bash
curl -sS http://127.0.0.1:8096/api/v1/admin/datafeeds | jq .
curl -sS http://127.0.0.1:8096/api/v1/admin/pg_subscribers | jq .
```

Expected:

- `funding_rates` appears with a real `ageS`.
- Each subscriber reports `running`, `idle`, or `error` based on valid SQL.
- No endpoint reports success while the underlying SQL failed.

### Adversarial checks

- Temporarily query a nonexistent table in one probe and confirm other probes still return valid results.
- Confirm a stale table is shown as stale, not hidden because an exception was swallowed.
- Confirm all table names and timestamp columns are static constants, not user-influenced SQL.

---

## 2. Funding rates are stale

Severity: Critical  
Live-money status: source fixed; updater rebuild/restart and fresh funding run required before runtime closure  
Primary areas:

- Data updater container: `nt-v3-binance-data-updater`
- Table: `funding_rates`
- Admin freshness code: `/home/neelesh/NT-V3/nui/manager/routers/admin.py:873`

### Implementation Status

Completed in source on 2026-06-20:

- `/home/neelesh/NT-V3/ops/binance-data-updater/scripts/binance_data_refresh_loop.sh` now runs funding at `00:00`, `08:00`, and `16:00` UTC.
- The existing canonical fetch command is preserved:
  - `scripts/fetch_data.py funding --venue binance --all`
- `/home/neelesh/NT-V3/ops/binance-data-updater/Dockerfile` healthcheck comments now match the hourly loop and 8h funding cadence.
- Regression test: `/home/neelesh/NT-V3/tests/test_data_updater_funding_schedule.py`.

Runtime closure still requires rebuilding/restarting the data updater container, then confirming `MAX(funding_rates.ts)` is inside the 10h threshold.

### Evidence

Live DB state at audit time:

```text
DB now: 2026-06-19 21:01:43+00
funding_rates max ts: 2026-06-19 04:00:00+00
age: about 17h
```

Updater logs show funding completed only around:

```text
2026-06-19T04:35:44Z [dbv3-updater] Daily backfill: funding rates OK
```

Later logs show hourly and 5m candle jobs continuing, but no later funding job.

### Why this violates NT-core/system loyalty

For futures strategies, funding is part of realized PnL and risk/account-state interpretation. A running data-updater container is not enough; the required dataset must be fresh for its consumer cadence.

### Fix instructions

1. Locate the updater schedule for funding in the data updater code or scheduler config.
2. Confirm whether funding is supposed to run:
   - every 8h after Binance funding windows, or
   - daily backfill only.
3. If futures runtime/manager uses funding intraday, change the schedule to an 8h cadence with a grace threshold not above 10h.
4. Add a dedicated freshness gate:
   - stale if `now() - max(ts) > interval '10 hours'`.
   - critical if `now() - max(ts) > interval '16 hours'`.
5. Ensure the admin endpoint from finding 1 can surface this stale state.

### Acceptance checks

Run:

```bash
docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT now(), MAX(ts), EXTRACT(EPOCH FROM now()-MAX(ts)) AS age_s, COUNT(*) FROM funding_rates;"
```

Expected:

- `age_s < 36000` for normal operation.
- Alert fires if above threshold.

Run:

```bash
docker logs --since 12h nt-v3-binance-data-updater 2>&1 | rg "funding|funding_rates|ERROR|CRITICAL|OK"
```

Expected:

- At least one funding run in the expected 8h window.
- No silent gap where candles continue but funding disappears.

### Adversarial checks

- Simulate a failed funding fetch and verify the outer updater does not still report global health as OK.
- Verify stale funding does not get masked by fresh candles.
- Verify the dashboard uses `funding_rates.ts`, not any legacy timestamp name.

---

## 3. No live command lifecycle proof exists in Postgres

Severity: Critical  
Live-money status: proof harness added; live command-row proof still requires controlled demo drill  
Primary files:

- `/home/neelesh/NT-V3/nui/manager/commands.py:104`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:4791`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:4888`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/command_lifecycle.py:108`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/command_projection.py:196`
- `/home/neelesh/NT-V3/scripts/verify-command-lifecycle-e2e.py`

### Implementation Status

Completed in source on 2026-06-20:

- Added executable proof harness:
  - `/home/neelesh/NT-V3/scripts/verify-command-lifecycle-e2e.py`
- Modes:
  - `live-read-only`: read-only audit of existing command lifecycle rows.
  - `disposable-e2e`: explicit `--allow-mutate` mode for disposable DBs only.
- The disposable e2e path uses:
  - canonical `enqueue_command`,
  - bridge-equivalent lease-free force-exit claim,
  - persisted `target_position_ids`,
  - real `CommandProjection.project_position_event`.
- Regression test: `/home/neelesh/NT-V3/tests/test_command_lifecycle_proof_tool.py`.
- Disposable proof command was run successfully against a fresh initdb Postgres container.

Important limitation:

- This does not create a fake live command row in production and does not claim live DB proof. It provides the repeatable harness needed to generate proof safely. Live closure requires either:
  - a controlled demo-position force-exit drill, or
  - `live-read-only` evidence after a real operator command has executed.

### Evidence

At audit time:

```text
nui_commands = 0
live_trades = 0
fills = 0
order_attempts = 0
```

Strategy-side tests passed:

```text
136 passed in 0.67s
```

But there is no live row proving:

```text
queued -> claimed/processing -> commands.exec.{sid} -> strategy handler -> target_position_ids -> tagged close -> NT event projection -> completed/manual_action_required
```

### Why this violates NT-core/system loyalty

The design correctly moves completion authority toward real NT order/position events, but a live-money gate requires empirical runtime proof. Unit tests and installed subscribers prove structure; they do not prove the deployed manager, bridge, strategy, DB schema, and event stream work together.

### Fix instructions

Create a controlled e2e test or runbook that operates against demo/simulation only:

1. Seed or open a tiny controlled demo position for one strategy.
2. Enqueue `force_exit` through the canonical manager ingress, not by direct DB insert.
3. Verify `nui_commands` row is created with:
   - canonical `command='force_exit'`
   - `correlation_id`
   - `idempotency_key`
   - `lifecycle_state='queued'`
   - `status='pending'`
4. Verify bridge claim:
   - `status='processing'`
   - `lease_expires_ts IS NULL` for force-exit
   - `lifecycle_state='claimed'` if init 48 is present
5. Verify strategy execution:
   - strategy log contains `commands.exec.{sid}`
   - `target_position_ids` is populated before close submission
   - close order tags include `cmd:<id>`
6. Verify projection:
   - order events advance intermediate lifecycle states where applicable
   - final completion occurs only after position flat proof
7. Verify reaper:
   - if the strategy subscriber is intentionally disabled, row moves to `manual_action_required`, not `done`.

### Acceptance checks

Run after the controlled e2e:

```bash
docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT id, strategy_id, command, status, lifecycle_state, target_position_ids, error_code, failure_stage, next_action FROM nui_commands ORDER BY id DESC LIMIT 20;"
```

Run the new read-only proof check against live DB:

```bash
cd /home/neelesh/NT-V3
TRADING_OPS_DSN='<live-dsn>' scripts/verify-command-lifecycle-e2e.py --require-terminal live-read-only
```

Run the disposable e2e proof against a throwaway DB initialized from `postgres/init`:

```bash
cd /home/neelesh/NT-V3
scripts/verify-command-lifecycle-e2e.py --dsn '<throwaway-dsn>' disposable-e2e --allow-mutate
```

Expected:

- At least one real command row.
- No `done` without position-flat evidence.
- No `processing` row left indefinitely.

### Adversarial checks

- Double-click/duplicate command within 5s must dedupe through `idempotency_key`.
- Strategy down after bridge claim must become `manual_action_required`.
- Position already flat must not submit a new close.
- Partial fill must not mark force-exit completed.
- Exchange reject must not become `done`.
- Missing `target_position_ids` must surface as actionable failure.

---

## 4. NT-V3 focused tests fail

Severity: Critical for release hygiene  
Live-money status: fixed and test-verified on 2026-06-20  
Primary files:

- `/home/neelesh/NT-V3/tests/test_manager_operator_commands.py:29`
- `/home/neelesh/NT-V3/tests/test_manager_operator_commands.py:63`
- `/home/neelesh/NT-V3/tests/test_manager_operator_commands.py:91`
- `/home/neelesh/NT-V3/nui/manager/routers/trades.py:517`
- `/home/neelesh/NT-V3/nui/manager/routers/trades.py:624`

### Evidence

2026-06-20 closure:

- Updated `/home/neelesh/NT-V3/tests/test_manager_operator_commands.py` to use the canonical router boundary:
  - `from nui.manager.routers import trades`
  - `trades.reduce_position(...)`
  - `trades.resubmit_order(...)`
- Patched `_queue_command` at `nui.manager.routers.trades._queue_command`, which is the real import site used by the router functions.
- Kept the behavioral assertions:
  - integer `live_trades` row resolves to managed `trade_row_id` payload,
  - unmanaged rows with missing `nt_position_id` are rejected with HTTP 409,
  - NT futures instrument ids normalize before `resubmit_order` enqueue.
- Verification command:
  - `pytest -q tests/test_manager_operator_commands.py tests/test_command_projection_pg.py tests/test_ntv3_cli_lifecycle.py`
  - Result: `57 passed in 5.52s`.

Original audit evidence:

Focused NT-V3 test command:

```bash
cd /home/neelesh/NT-V3
pytest -q tests/test_manager_operator_commands.py tests/test_command_projection_pg.py tests/test_ntv3_cli_lifecycle.py
```

Result:

```text
3 failed, 54 passed
```

Failures:

```text
AttributeError: module 'nui.manager.manager' has no attribute 'reduce_position'
AttributeError: module 'nui.manager.manager' has no attribute 'resubmit_order'
```

Actual implementations are router functions in `nui/manager/routers/trades.py`, and the router is included by the manager app.

### Why this violates NT-core/system loyalty

Tests that exercise operator commands must remain aligned with the public API boundary. A stale test may not mean production is broken, but it means the release gate no longer verifies the intended behavior.

### Fix instructions

Choose one path and document it:

Path A: router boundary is canonical.

1. Update `tests/test_manager_operator_commands.py` to import/call from `nui.manager.routers.trades`.
2. Patch dependencies used by the router functions at their actual import sites.
3. Keep assertions on payload normalization, unmanaged trade rejection, and command enqueue behavior.

Path B: `nui.manager.manager.reduce_position` is still intended public API.

1. Add explicit compatibility wrappers in `nui/manager/manager.py`.
2. Wrappers should delegate to router functions without duplicating logic.
3. Add tests proving wrappers and routes behave identically.

Preferred path: A, unless external callers rely on manager-level function exports.

### Acceptance checks

Run:

```bash
cd /home/neelesh/NT-V3
pytest -q tests/test_manager_operator_commands.py tests/test_command_projection_pg.py tests/test_ntv3_cli_lifecycle.py
```

Expected:

- 0 failures.
- Tests still verify unmanaged integer trade rows are rejected.
- Tests still verify normalized symbols and canonical command enqueue.

### Adversarial checks

- Do not weaken the test by only checking route registration.
- Verify the command payload reaches canonical `enqueue_command`.
- Verify bad trade rows cannot produce unmanaged close commands.

---

## 5. S8 has live preload DB failures

Severity: High  
Live-money status: fixed and runtime-verified on 2026-06-20  
Primary file:

- `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py:1013`

### Evidence

2026-06-20 closure:

- Changed `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py` so live/paper preload is PG-primary:
  - `on_start` triggers preload from `cfg.pg_marketdata_dsn` or resolved strategy PG DSN.
  - `_load_first_bar_ts` reads PG through `sdk.pg_marketdata.load_first_bar_per_symbol_s1`.
  - `_preload_from_db` uses `strategies.shared.pg_cold_start_preload.preload_indicators_from_pg`.
  - SQLite remains only for explicit point-in-time replay when `preload_end_ts_ns` and `db_path` are both set.
  - Required live preload now raises on missing PG DSN or PG preload failure instead of logging `preload failed` and continuing with incomplete indicators.
- Changed `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml`:
  - `db_path: ""`
  - `pg_marketdata_dsn: ""`
  - comment documents PG auto-resolution from `POSTGRES_DSN_FILE`.
- Changed the live S8 compose overlay `/home/neelesh/NT-V3/strategies.d/s8-elliotv5ho-5m.yml` to remove the stale `/shared/master_data.sqlite:/mnt/data/master_data.sqlite:ro` mount. This file is intentionally git-ignored by `strategies.d/*.yml`, but it is the active compose overlay used by the running container.
- Added regression test:
  - `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_pg_preload_contract.py`
- Verification:
  - `pytest -q strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_pg_preload_contract.py`
  - Result: `3 passed in 0.01s`.
  - `python3 -m py_compile strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py`
  - Result: passed.
- Runtime deployment:
  - Recreated only `nt-v3-s8-elliotv5ho-5m`.
  - Pre-restart PG check showed zero S8 `live_trades` rows.
  - Rendered compose config and container mount inspection showed no `/mnt/data/master_data.sqlite` mount.
  - S8 boot logs after restart:
    - `[SL-04] first-bar history loaded from PG: 0 symbols`
    - `[SL-04] PG preloading 179 5m bars per symbol`
    - `[SL-04] preload complete from PG: 24344 rows`
    - `[SL-04] on_start: 540 symbols subscribed`
  - Error-marker check:
    - `docker logs --since 5m nt-v3-s8-elliotv5ho-5m 2>&1 | grep -E 'unable to open database file|preload failed|_load_first_bar_ts failed' || true`
    - Result: no matching output.
  - Container health after restart: `Up ... (healthy)`.
- Attempted parity verification:
  - `pytest -q tests/migration/test_s8_elliot_5m_parity.py` from NT-V3 is not currently runnable in this checkout because the imported fixture module `strategies.S8.S8_ElliotV5HO_5m_Binance._elliotv5ho_5m_v1_frozen` is missing.
  - This is recorded as an environment/test-fixture gap, not as evidence against the PG preload fix.

Original audit evidence:

Latest S8 runtime logs include:

```text
[SL-04] _load_first_bar_ts failed: unable to open database file
[SL-04] preload failed: unable to open database file
```

Source anchors:

- `_load_first_bar_ts`: `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py:1013`
- preload failure logging: `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py:1058`

### Why this violates NT-core/system loyalty

A strategy running under NT-core should not rely on an unavailable legacy database path for startup-critical preload. If preload fails, startup indicators and signal warmup may be misleading.

### Fix instructions

In the S8 strategy:

1. Identify the database path used by `_load_first_bar_ts` and `_preload_from_db`.
2. Remove the legacy SQLite dependency if the deployment is PG-backed.
3. Use the same canonical PG candle source as the rest of the runtime, or explicitly disable preload with a clear startup gate if NT-core data subscriptions provide the warmup.
4. If preload is required for indicator correctness, fail startup rather than logging and continuing with incomplete state.

### Acceptance checks

Restart only S8 in demo mode, then run:

```bash
docker logs --since 5m nt-v3-s8-elliotv5ho-5m 2>&1 | rg "unable to open database file|preload failed|_load_first_bar_ts failed"
```

Expected: no rows.

Then verify S8 has either:

- successful preload row count, or
- an explicit log that preload is intentionally disabled and NT-core warmup is sufficient.

### Adversarial checks

- Remove or corrupt the legacy DB path and confirm startup behavior is deterministic.
- Run with empty candle data and confirm S8 refuses to trade or clearly gates signals.
- Verify no stale local file can override canonical PG data.

---

## 6. Runtime config metadata publishing fails

Severity: High  
Live-money status: fixed and runtime-verified for the active PG-backed fleet; keep the SQLite path legacy-only  
Primary file:

- `/home/neelesh/Nautilus_Strategies/strategies/run.py`

### Remediation status — fixed 2026-06-20

Root cause was confirmed in the shared runner, not in individual strategies:

- `publish_nui_runtime_metadata()` read `nui.db_path` and called the SQLite writer unconditionally.
- The active deployment is PG-backed and already uses the PG `metadata` table through the SDK/manager.
- Five active strategy containers logged `Failed to publish runtime config metadata: unable to open database file` before the fix.

Code changes made:

- Added `write_nui_runtime_metadata_pg()` in `/home/neelesh/Nautilus_Strategies/strategies/run.py`.
- `publish_nui_runtime_metadata()` now resolves PG through `POSTGRES_DSN_FILE` / `/run/secrets/pg_strategy_dsn` and writes to the canonical PG `metadata` table first.
- The old SQLite writer is now a no-PG legacy fallback only; PG-backed deployments no longer touch invalid container-local SQLite paths.
- Added regression coverage in `/home/neelesh/Nautilus_Strategies/tests/test_runner_nt_core_build_mode.py` proving PG is preferred over SQLite and SQLite is used only when no PG DSN exists.

Fresh verification:

```text
cd /home/neelesh/Nautilus_Strategies
pytest -q tests/test_runner_nt_core_build_mode.py
24 passed in 0.63s

python3 -m py_compile strategies/run.py tests/test_runner_nt_core_build_mode.py
exit 0
```

Runtime verification after restarting the active strategy fleet with zero open `live_trades`:

```text
at_v11_ho_binance_nt         config_keys=48 latest_update=2026-06-20 05:29:37.258+00
ns4dca_ctl_binance_nt        config_keys=53 latest_update=2026-06-20 05:32:02.272756+00
s3_machete_v8b_binance_nt    config_keys=56 latest_update=2026-06-20 05:34:39.548498+00
s4_ralli_v1_binance_nt       config_keys=77 latest_update=2026-06-20 05:37:09.832755+00
s5_elliotv5ho_30m_binance_nt config_keys=21 latest_update=2026-06-20 05:39:38.376785+00
s8_elliotv5ho_5m_binance_nt  config_keys=66 latest_update=2026-06-20 05:42:09.400607+00
```

Post-fix marker scan:

```text
docker logs --since 6m <each active strategy> | rg "MessageBus heartbeat STALE|Failed to publish runtime config metadata|unable to open database file"
no rows
```

NT-core/system validity decision:

- Correct: the deployed YAML metadata is now published to the PG `metadata` table that the manager and SDK already use.
- Correct: strategy runtime no longer depends on a local SQLite NUI file in the PG deployment.
- Residual: metadata failure is still logged by the runner rather than promoted to a manager-visible audit row. The active fleet now succeeds, so this is no longer blocking for the observed runtime, but a future hardening pass should add an explicit audit row for PG write failures.

### Evidence

Latest logs for multiple strategies include:

```text
Failed to publish runtime config metadata: unable to open database file
```

Source:

```python
if publish_nui_runtime_metadata(cfg, dry_run, demo, testnet):
    log.info("Published runtime config metadata to NautilusUI DB.")
...
log.warning(f"Failed to publish runtime config metadata: {exc}")
```

### Why this violates NT-core/system loyalty

Runtime config metadata is how operators verify what was actually deployed. A metadata path that silently falls back to an invalid DB path creates configuration opacity.

### Fix instructions

1. Trace `publish_nui_runtime_metadata` and its DB binding.
2. Confirm whether it should use:
   - Postgres DSN from `POSTGRES_DSN_FILE`, or
   - legacy SQLite `nui.db_path`.
3. For PG-backed deploys, make metadata publishing use PG only.
4. If metadata publishing is mandatory, fail startup when it fails.
5. If metadata publishing is advisory, emit a structured warning into the manager/audit table, not only container logs.

### Acceptance checks

Restart one affected strategy, then run:

```bash
docker logs --since 5m <strategy-container> 2>&1 | rg "Published runtime config metadata|Failed to publish runtime config metadata"
```

Expected:

- Success log appears, or explicit documented non-fatal skip appears.
- No `unable to open database file`.

Also verify DB/UI metadata changed:

```bash
docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT strategy_id, updated_at, metadata FROM strategy_runtime_metadata ORDER BY updated_at DESC LIMIT 10;"
```

If the table name differs, update this check to the actual metadata table.

### Adversarial checks

- Missing PG DSN must produce a clear startup error or audit row.
- Invalid legacy SQLite path must not be used in PG deployment.
- A strategy restart must refresh metadata, not leave stale rows from a prior deploy.

---

## 7. MessageBus heartbeat is stale for every active strategy

Severity: High  
Live-money status: fixed and runtime-verified; heartbeat is not part of the active command-readiness contract  
Primary areas:

- Shared strategy runtime/logging around message bus heartbeat.
- Command lifecycle subscription code: `/home/neelesh/Nautilus_Strategies/strategies/shared/command_lifecycle.py:307`
- NUI wiring: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_pg_wiring.py:456`
- Bridge monitor: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`

### Remediation status — fixed 2026-06-20

Root cause was confirmed empirically:

- `NUIBridgeActor` subscribed to `health.heartbeat` and checked it every 30 seconds.
- Repository search found no live strategy publisher for `health.heartbeat`.
- Active strategy logs showed `[cmd-lifecycle] installed: subscribed commands.exec.<sid>` while the bridge later logged `MessageBus heartbeat STALE`.
- Therefore the stale warning was not a command-delivery failure. It was an enabled diagnostic for an unused heartbeat topic.

Contract decision:

- Active command readiness is the `commands.exec.{nui_strategy_id}` subscriber installed by `install_command_lifecycle()`.
- The legacy `health.heartbeat` monitor is advisory/opt-in only.
- A heartbeat warning must not page operators unless a publisher is actually configured.

Code changes made:

- `NUIBridgeConfig.heartbeat_timeout_secs` default changed to `0`.
- `NUIBridgeActor.on_start()` now skips the heartbeat timer/subscription when timeout is disabled.
- Startup logs explicitly state: `MessageBus heartbeat monitor disabled; command readiness uses commands.exec subscriber`.
- Added regression coverage in `/home/neelesh/Nautilus_Strategies/strategies/shared/tests/test_force_exit_bridge_claim_publish.py`.

Fresh verification:

```text
cd /home/neelesh/Nautilus_Strategies
pytest -q strategies/shared/tests/test_force_exit_bridge_claim_publish.py \
  tests/test_command_lifecycle.py \
  strategies/shared/tests/test_nui_pg_wiring.py
64 passed in 0.19s

python3 -m py_compile strategies/shared/nui_bridge_actor.py \
  strategies/shared/tests/test_force_exit_bridge_claim_publish.py
exit 0
```

Runtime verification after fleet restart:

```text
AT-V11-HO:     MessageBus heartbeat monitor disabled; command readiness uses commands.exec subscriber
NS4DCA-CTL:    MessageBus heartbeat monitor disabled; command readiness uses commands.exec subscriber
S3-MACHETE:    MessageBus heartbeat monitor disabled; command readiness uses commands.exec subscriber
S4-RALLI:      MessageBus heartbeat monitor disabled; command readiness uses commands.exec subscriber
S5-ELLIOT30M:  MessageBus heartbeat monitor disabled; command readiness uses commands.exec subscriber
S8-ELLIOT5M:   MessageBus heartbeat monitor disabled; command readiness uses commands.exec subscriber
```

Every active strategy also logged the corresponding command subscriber:

```text
[cmd-lifecycle] installed: subscribed commands.exec.<nui_strategy_id> (NUI strategy id)
```

Post-fix marker scan:

```text
docker logs --since 6m <each active strategy> | rg "MessageBus heartbeat STALE|Failed to publish runtime config metadata|unable to open database file"
no rows
```

NT-core/system validity decision:

- Correct: command delivery readiness remains tied to the real in-process NT MessageBus subscription used by Phase 15.
- Correct: the system no longer emits a Tier-1 stale warning for a topic with no publisher.
- Correct: heartbeat can still be opted back in by setting `heartbeat_timeout_secs > 0` when a real `health.heartbeat` publisher exists.
- Residual: manager-visible command subscriber freshness is still not exposed as a dedicated health field. That is useful hardening, but the false warning is removed and the active command subscriber is verified in logs/tests.

### Evidence

All active strategy logs showed:

```text
MessageBus heartbeat STALE: no heartbeat ever received since actor start
```

At the same time, command lifecycle subscribers were installed on latest starts:

```text
[cmd-lifecycle] installed: subscribed commands.exec.<sid>
```

### Why this violates NT-core/system loyalty

If message bus heartbeat is intended to prove in-process delivery health, this means command delivery health is not proven. If it is only a stale diagnostic from an unused heartbeat feature, it trains operators to ignore warnings.

### Fix instructions

1. Locate the heartbeat emitter and stale detector.
2. Decide the contract:
   - Required: heartbeat must be emitted by each strategy/bridge, and command readiness must be false until fresh.
   - Advisory: remove or downgrade the stale warning and do not tie it to readiness.
3. Add a manager-visible health field for command subscriber freshness:
   - subscribed topic
   - last command message received
   - last heartbeat received, if heartbeats remain
4. Update tests so installed subscription and heartbeat readiness are separately verified.

### Acceptance checks

Run:

```bash
for c in nt-v3-at-v11-ho nt-v3-ns4dca-ctl nt-v3-s3-machete-v8b nt-v3-s4-ralli-v1 nt-v3-s5-elliot-v5ho-30m nt-v3-s8-elliotv5ho-5m; do
  echo "== $c =="
  docker logs --since 10m "$c" 2>&1 | rg "MessageBus heartbeat STALE|cmd-lifecycle|commands.exec"
done
```

Expected:

- No stale heartbeat if heartbeat is required.
- Or no heartbeat warning if heartbeat is not part of the contract.
- Command lifecycle subscription still appears exactly once per strategy start.

### Adversarial checks

- Disable command subscriber and confirm readiness fails.
- Disable heartbeat only and confirm the system response matches the chosen contract.
- Ensure a subscriber installed on the wrong `sid` is detected.

---

## 8. Dynamic-universe strategies cannot claim external orders on boot

Severity: High  
Live-money status: source/test fixed; live table applied; explicit operator claim population still required before relying on venue-position reconciliation  
Primary files:

- `/home/neelesh/Nautilus_Strategies/strategies/run.py:576`
- `/home/neelesh/Nautilus_Strategies/strategies/run.py:882`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/position_recovery.py:17`

### Re-audit status — 2026-06-20 updated closure

Finding 8 was real after the fixes for 6-7 and is now remediated by an explicit durable ownership source instead of unsafe broad dynamic claims.

Live logs after restart still show S3/S4/S5/S8 start without external claims:

```text
[runner] nt.capabilities includes 'external_order_claims' but strategy.universe is empty (dynamic) — venue-reconciled positions will not carry strategy_id on this boot.
self.config.external_order_claims=None
```

Empirical state:

```sql
SELECT strategy_id, status, COUNT(*), COUNT(DISTINCT symbol)
FROM live_trades
WHERE strategy_id IN (
  's3_machete_v8b_binance_nt',
  's4_ralli_v1_binance_nt',
  's5_elliotv5ho_30m_binance_nt',
  's8_elliotv5ho_5m_binance_nt'
)
GROUP BY strategy_id,status;
```

Result:

```text
0 rows
```

Metadata/persistence check:

```sql
SELECT strategy_id, key, value
FROM metadata
WHERE strategy_id IN (...)
  AND (key ILIKE '%universe%' OR key ILIKE '%symbol%' OR key ILIKE '%asset%' OR key ILIKE '%claim%');
```

Observed:

```text
s3_machete_v8b_binance_nt   config_universe []
s4_ralli_v1_binance_nt      config_universe []
s8_elliotv5ho_5m_binance_nt config_universe []
```

No durable table exists for per-strategy dynamic ownership/claims:

```sql
SELECT table_name
FROM information_schema.tables
WHERE table_schema='public'
  AND (table_name ILIKE '%universe%' OR table_name ILIKE '%claim%' OR table_name ILIKE '%ownership%' OR table_name ILIKE '%instrument%');
```

Observed:

```text
instruments
```

Original decision retained:

- Do not "fix" this by claiming all dynamically discovered symbols. S3/S4/S5/S8 are shared-account futures strategies and their dynamic universes can overlap; broad claims can assign another strategy's venue position to the wrong owner.
- Current runtime has zero open `live_trades`, so no active managed position is orphaned by the current empty-claims boot.
- The robust fix requires a durable ownership source before startup reconciliation, or a venue-position-aware fail-closed gate.

Implemented shape:

1. Added `strategy_instrument_claims(strategy_id, instrument_id, account_type, venue, source, active, updated_at, note)`.
2. Added `uq_strategy_instrument_claims_one_active_owner` so one active instrument owner is allowed systemwide.
3. Updated `_build_external_order_claims()` to merge explicit PG claims before proven `live_trades` ownership hints.
4. Added a runner conflict detector so duplicate active PG claims fail startup with an explicit `RuntimeError`.
5. Added tests for merging explicit PG claims and failing closed on active ownership conflicts.
6. Deferred operator population of explicit claim rows because the live DB currently has zero open rows for S3/S4/S5/S8 and broad auto-population would violate the original safety decision.

NT-core/system validity decision:

- Current code is loyal to NT-core when YAML, PG `live_trades`, or explicit `strategy_instrument_claims` can provide claims.
- It is now robust against ambiguous duplicate active claims because the schema and runner fail closed.
- It still must not be treated as safe to restart with live venue exposure until explicit claim rows exist for dynamic strategies whose ownership cannot be proven from `live_trades`.

### Evidence

S3/S4/S5/S8 logs contain:

```text
nt.capabilities includes 'external_order_claims' but strategy.universe is empty (dynamic) — venue-reconciled positions will not carry strategy_id on this boot.
```

Source shows claims are built from:

- YAML `strategy.universe`
- PG `live_trades` ownership hints

When both are empty, no `external_order_claims` is passed to NT-core.

### Why this violates NT-core/system loyalty

NT-core attribution of venue-reconciled positions depends on `StrategyConfig.external_order_claims`. Without a claim, reconciled positions may become `EXTERNAL`, which breaks strategy-scoped `cache.positions_open(strategy_id=...)`, force-exit targeting, and reconciliation ownership.

### Closure instructions for operators

For dynamic strategies before live venue exposure exists:

1. Insert reviewed `strategy_instrument_claims` rows for each strategy/instrument ownership pair.
2. Verify there are no active overlap conflicts before restart.
3. Keep PG `live_trades` ownership hints as a fallback, but do not rely on them when there are zero live rows.
4. Do not add "claim all discovered symbols" logic.

### Acceptance checks

Restart S3/S4/S5/S8 and run:

```bash
docker logs --since 10m <strategy-container> 2>&1 | rg "external_order_claims|venue-reconciled positions will not carry strategy_id"
```

Expected:

- Either `external_order_claims: <n> instruments registered`, or startup fails with an explicit blocking reason.
- No dynamic-universe warning in a supposedly live-ready deployment.

### Adversarial checks

- Empty `live_trades` plus dynamic universe must not silently start unclaimed.
- Restart while a venue position exists and verify NT-core attributes it to the correct strategy.
- Verify one strategy cannot claim another strategy's symbols on a shared account.

---

## 9. Order event stream is incomplete

Severity: High  
Live-money status: source/test fixed for the observed S8 blocker; still requires a controlled post-fix order drill to prove live events beyond `INITIALIZED`  
Primary areas:

- Table: `order_events`
- Projection code: `/home/neelesh/Nautilus_Strategies/strategies/shared/command_projection.py:153`
- Bridge order/position event publisher: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:1414`

### Evidence

Live DB contained 8 order events, all:

```text
event_type = INITIALIZED
venue_order_id = NULL
side = NULL
```

There were no submitted/accepted/rejected/filled/cancelled events, no fills, and no order attempts.

Re-audit found S8 was failing immediately after `OrderInitialized` and before NT-core order submission because `submit_order(order)` was called without a hedging `position_id`. Live logs contained:

```text
TypeError('position_id' argument was `None`)
```

### Why this violates NT-core/system loyalty

The Phase 15 design depends on real NT order and position events. If the event stream only records `INITIALIZED`, projection cannot reliably distinguish submitted, rejected, partial-filled, filled, or flat states.

### Closure implemented

1. Traced the live failure to S8 order submission, not to the projection code.
2. Updated S8 to create a hedging `PositionId` through `build_hedging_position_id(...)`.
3. Updated S8 to call `submit_order(order, position_id=pid)`.
4. Added a regression test proving S8 submits with a hedging position id.
5. Existing projection tests still pass.

### Acceptance checks

After a controlled demo order:

```bash
docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT event_type, COUNT(*), COUNT(venue_order_id) FROM order_events GROUP BY event_type ORDER BY event_type;"
```

Expected:

- Events beyond `INITIALIZED` appear.
- Rejections and fills are represented when simulated.
- `venue_order_id` is present where NT/exchange provides it.

### Adversarial checks

- Exchange rejection must set lifecycle failure, not hang.
- Partial fill must not mark force-exit completed.
- Duplicate events must be idempotent.
- Out-of-order events must not regress lifecycle state.

---

## 10. Operator positions route mismatch returns 404

Severity: Medium  
Live-money status: source/test fixed; manager rebuild/restart required for runtime closure  
Primary files:

- `/home/neelesh/NT-V3/nui/manager/routers/reports.py:232`
- `/home/neelesh/NT-V3/nui/manager/static/v3/components/v3_app.jsx:452`
- `/home/neelesh/NT-V3/nui/manager/static/v3/components/v3_ext.jsx:970`

### Evidence

Manager logs showed:

```text
GET /api/v1/positions HTTP/1.1" 404 Not Found
```

Registered route is:

```python
@router.get("/reports/positions")
```

Runtime route introspection showed `/api/v1/reports/positions`, not `/api/v1/positions`.

### Why this violates NT-core/system loyalty

Operator position visibility is a core safety surface. A stale or wrong route can hide current positions or make reconciliation controls appear empty.

### Closure implemented

1. Added a thin compatibility route `GET /api/v1/positions`.
2. Extracted the shared positions-report implementation.
3. Both `GET /api/v1/positions` and `GET /api/v1/reports/positions` now use the same code path.
4. Added regression coverage for the compatibility route.

### Acceptance checks

Run:

```bash
curl -i http://127.0.0.1:8096/api/v1/reports/positions
curl -i http://127.0.0.1:8096/api/v1/positions
```

Expected:

- Canonical route returns 200 after auth/session handling.
- Alias route either returns 200 or is no longer called anywhere.
- Manager logs no longer show repeated 404s for `/api/v1/positions`.

### Adversarial checks

- Empty positions must return an empty list, not 404.
- Auth failures must be 401/403, not route-not-found.
- UI must not silently treat fetch failure as no positions.

---

## 11. `strategy_up` notifications are stuck pending

Severity: Medium  
Live-money status: source/test fixed; manager rebuild/restart required for runtime closure  
Primary areas:

- Table: `notification_events`
- Container: `nt-v3-telegram-relay`
- Manager notification code: `/home/neelesh/NT-V3/nui/manager/notifications.py`

### Evidence

`notification_events` contained:

```text
strategy_up pending: 16 rows
retry_count: 0
sent_at: NULL
```

Other notification types had sent rows, including CPU/RAM/restart/trade-entry events.

### Why this violates NT-core/system loyalty

Startup telemetry is a basic safety signal. If strategy-up events remain pending while other notifications send, operators may miss restarts or assume notification health from unrelated event types.

### Closure implemented

1. Re-audited and found the manager dispatcher was not starting because package execution could not resolve the bare `notifications` import.
2. Changed the startup path to import `.notifications` first, with a legacy bare-import fallback.
3. Added stale `strategy_up` handling so old startup rows are marked `skipped` rather than dispatched after a delayed restart.
4. Confirmed the stale guard does not apply to error, command, risk, or trade notification types.

### Acceptance checks

Run:

```bash
docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT event_type, status, COUNT(*), MIN(created_at), MAX(created_at), MAX(retry_count) FROM notification_events GROUP BY event_type, status ORDER BY event_type, status;"
```

Expected:

- No old pending `strategy_up` rows without retry.
- Disabled notifications have explicit suppressed state.

Run:

```bash
docker logs --since 30m nt-v3-telegram-relay 2>&1 | rg "strategy_up|notification|ERROR|WARN"
```

Expected: relay logs explain success, retry, or suppression.

### Adversarial checks

- Telegram outage increments retry and leaves actionable error.
- One bad event payload does not block other events.
- Pending age threshold triggers ops alert.

---

## 12. S4 has an idle-in-transaction read

Severity: Medium  
Live-money status: source/test fixed; live recheck required after S4 container restart  
Primary file:

- `/home/neelesh/Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py:1752`

### Evidence

Live `pg_stat_activity` showed S4 client `172.26.0.15`:

```text
state = idle in transaction
query = SELECT symbol, COALESCE(direction, 'long') AS direction, ...
        FROM live_trades
        WHERE strategy_id='s4_ralli_v1_binance_nt' AND status='open'
```

The sampled transaction age was about 22 seconds.

Later live sampling showed a young idle transaction from the manager on `SELECT * FROM strategies`, so not every idle sample was S4. The S4 helper still had a real code-level transaction hygiene bug: psycopg2 SELECT starts a transaction and the helper closed only the cursor.

### Why this violates NT-core/system loyalty

Idle transactions can hold snapshots and locks longer than needed. Even read-only transactions can interfere with vacuum visibility and make live DB behavior harder to reason about during incidents.

### Closure implemented

1. Added explicit `conn.rollback()` after successful S4 read-only fetch.
2. Added explicit `conn.rollback()` on query exceptions.
3. Added focused tests proving success and failure paths end the read-only transaction.
4. Used rollback instead of commit to avoid committing unrelated shared-connection writer state.

### Acceptance checks

Run while S4 is active:

```bash
docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT pid, state, now()-xact_start AS xact_age, client_addr, left(query, 180) FROM pg_stat_activity WHERE datname='nt_trading' AND state='idle in transaction' ORDER BY xact_start;"
```

Expected:

- No persistent S4 `idle in transaction`.
- Short-lived samples may occur only inside active fetch windows and disappear on repeat.

### Adversarial checks

- Force an exception inside the fetch helper and verify transaction closes.
- Run repeated strategy polling and confirm transaction count does not grow.
- Verify connection pool behavior does not return connections while still in a transaction.

---

## 13. Deployment provenance is weak

Severity: Medium  
Live-money status: source/test fixed; runtime images must be rebuilt/recreated for live provenance closure  
Primary areas:

- Manager image: `nt-v3-manager:latest`
- Compose/build metadata under `/home/neelesh/NT-V3/compose`
- Manager health/admin endpoints

### Evidence

The manager container is image-only and not bind-mounted from local source. Runtime image inspection did not expose a git commit label or dirty-state label. The runtime SQL errors match local source strings, but the audit cannot conclusively bind the running manager image to a specific commit.

### Why this violates NT-core/system loyalty

For live trading, the deployed binary/image must be traceable to source. Without provenance, code review and runtime behavior can diverge silently.

### Closure implemented

1. Added OCI labels to manager and runner images:
   - `org.opencontainers.image.revision`
   - `org.opencontainers.image.created`
   - `org.opencontainers.image.source`
   - `ntv3.build.branch`
   - `ntv3.nt_core.build_mode` on runner
2. Exposed authenticated admin endpoint `GET /api/v1/admin/build_info`.
3. Added `collect_build_info()` so runtime metadata comes from explicit environment variables and unknowns remain `"unknown"`.
4. Updated compose and `scripts/start.sh` to pass build args into manager and runner builds.

### Acceptance checks

Run:

```bash
docker inspect nt-v3-manager --format '{{json .Config.Labels}}' | jq .
curl -sS http://127.0.0.1:8096/api/v1/admin/build_info | jq .
```

Expected:

- Git SHA is present.
- Dirty flag is present.
- Build time is present.
- Runtime endpoint matches container labels.

### Adversarial checks

- Build from dirty tree and confirm dirty flag is true.
- Build from detached commit and confirm commit SHA still appears.
- Try live-mode deploy without labels and confirm it is blocked.

---

## Final Go/No-Go Checklist

Before marking this remediation complete, the next developer session must produce fresh evidence for every item below:

- [x] Postgres logs show no repeated schema-column errors from manager/admin endpoints after the manager rebuild/restart and endpoint probe.
- [x] `funding_rates` freshness is inside the configured 8h/10h threshold after manual catch-up.
- [x] `/api/v1/admin/datafeeds` returns HTTP 200 after auth and surfaces 8 feed rows.
- [x] `/api/v1/admin/pg_subscribers` returns HTTP 200 after auth and surfaces 3 subscriber rows without transaction-abort spam.
- [x] NT-V3 focused tests for findings 1-3 pass with 0 failures.
- [x] NT-V3 focused tests for finding 4 pass with 0 failures.
- [ ] Strategy lifecycle focused tests still pass with 0 failures.
- [x] S8 no longer logs preload/open-database failures on restart.
- [x] S8 live preload uses PG and logged `preload complete from PG`.
- [x] Runtime metadata publishing succeeds through the PG `metadata` table for all active strategies.
- [x] MessageBus heartbeat contract is resolved: legacy heartbeat monitor disabled by default, command readiness uses `commands.exec.{sid}` subscriber, and post-fix stale-warning scan is clean.
- [ ] Dynamic strategies either register external claims or fail startup with an explicit reason.
- [x] Disposable command lifecycle e2e creates `nui_commands` rows and proves terminal state from NT event projection.
- [ ] Controlled live command lifecycle e2e creates real production `nui_commands` rows and proves terminal state from NT events.
- [ ] Order event stream records events beyond `INITIALIZED`.
- [ ] `/api/v1/positions` 404 is eliminated or the caller is removed.
- [ ] `strategy_up` notification backlog is drained, retried, or explicitly suppressed.
- [ ] S4 no longer leaves persistent idle-in-transaction sessions.
- [ ] Running manager/strategy images expose git/build provenance.

## Required Final Verification Commands

Run these as the final evidence bundle:

```bash
cd /home/neelesh/NT-V3
pytest -q tests/test_admin_runtime_probe_columns.py \
  tests/test_data_updater_funding_schedule.py \
  tests/test_command_lifecycle_proof_tool.py

cd /home/neelesh/NT-V3
pytest -q tests/test_manager_operator_commands.py tests/test_command_projection_pg.py tests/test_ntv3_cli_lifecycle.py

cd /home/neelesh/Nautilus_Strategies
pytest -q tests/test_command_lifecycle.py tests/test_command_lifecycle_fleet_gate.py \
  strategies/shared/tests/test_force_exit_bridge_claim_publish.py \
  strategies/shared/tests/test_nui_pg_wiring.py \
  tests/test_command_projection.py \
  tests/test_s11_force_exit_null_client_guard.py

docker logs --since 10m nt-v3-postgres 2>&1 | rg "column .* does not exist|current transaction is aborted|ERROR"

docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT now(), MAX(ts), EXTRACT(EPOCH FROM now()-MAX(ts)) AS funding_age_s FROM funding_rates;"

docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT command, status, lifecycle_state, COUNT(*) FROM nui_commands GROUP BY command, status, lifecycle_state ORDER BY command, status, lifecycle_state;"

TRADING_OPS_DSN='<live-dsn>' /home/neelesh/NT-V3/scripts/verify-command-lifecycle-e2e.py --require-terminal live-read-only

docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT event_type, COUNT(*) FROM order_events GROUP BY event_type ORDER BY event_type;"

docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT event_type, status, COUNT(*), MAX(retry_count) FROM notification_events GROUP BY event_type, status ORDER BY event_type, status;"

docker exec nt-v3-postgres psql -U postgres -d nt_trading -P pager=off -c \
"SELECT pid, state, now()-xact_start AS xact_age, client_addr, left(query, 180) FROM pg_stat_activity WHERE datname='nt_trading' AND state='idle in transaction' ORDER BY xact_start;"

docker inspect nt-v3-manager --format '{{json .Config.Labels}}' | jq .
```

Completion standard: all checks must be green or have an explicit documented waiver with owner, risk, and rollback plan. No finding in this document should be closed on code inspection alone; each one requires runtime or test evidence.
