# NT-V3 Full System Complexity Audit Memory - 2026-06-10

Purpose: checkpoint file for the full NT-V3 + Nautilus_Strategies architecture, runtime, strategy, complexity, documentation, TODO, and git audit.

## Scope

- Primary repo: `/home/neelesh/NT-V3`
- Strategy repo: `/home/neelesh/Nautilus_Strategies`
- Audit mode: no source rewrites. Only audit artifacts and this memory file may be written.
- Final report target: `/home/neelesh/NT-V3/docs/sys_docs/_audit/NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_2026_06_10.md`
- Prior evidence inputs:
  - `/home/neelesh/NT-V3/docs/sys_docs/_audit/NT_V3_COMPLEXITY_ARCHITECTURE_AUDIT_2026_06_10.md`
  - `/home/neelesh/NT-V3/docs/sys_docs/_audit/NT_V3_COMPLEXITY_ARCHITECTURE_AUDIT_ADVERSARIAL_REVIEW_2026_06_10.md`

## Method

- Treat documents, commit messages, and prior audits as claims, not truth.
- Verify each major claim against source, tests, runtime, and git history.
- Prioritize complexity-control evidence: wrappers, duplication, hidden state, stale docs, disconnected fixes, and runtime ambiguity.
- For incomplete evidence, write `Unable to validate from current repository evidence.`

## Working Findings

- Final audit written to:
  `/home/neelesh/NT-V3/docs/sys_docs/_audit/NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_2026_06_10.md`
- Current runtime state on 2026-06-10:
  - Healthy platform containers: manager, postgres, redis, cdc-translator, telegram-relay, health-monitor, data-updater, backup-scheduler.
  - Healthy strategy containers: S1 v12, S5, S6, S11.
  - Unhealthy strategy containers: S2, S3, S4 RalliV1, S7, S8.
  - Instrument-provider is unhealthy only because its Docker healthcheck calls `curl`, but the built image lacks `curl`; logs prove the service still returns `GET /health 200 OK` and serves instrument data.
- Highest-risk confirmed runtime issue:
  - S4 RalliV1 logs show `Cannot reconcile execution state` caused by `DecodeError(JSON is malformed: invalid character (byte 0))`, then `Execution state could not be reconciled`, then venue/cache mismatch `cached_qty=0 (flat), venue_qty=578`, followed by native cache adoption and inferred `OrderFilled`/`PositionOpened`.
  - `docker exec nt-v3-s4-ralli-v1` confirmed `/tmp/ralliv1_5m_health` is missing while the TradingNode logs show `RUNNING`.
- Key architecture/document contradictions:
  - `docs/sys_docs/ARCHITECTURE.md:113-117` still describes `manager.py` as a `~4 600-line monolith`; real file is 764 LoC.
  - Phase B composition target requires `nautilus_sdk/services/*`, but `/home/neelesh/NT-V3/nautilus_sdk` does not exist.
  - All live strategies still use the mixin chain.
  - Single-writer target is incomplete: non-bridge `live_trades` writers remain in `nui/sdk/pg_trade_writer.py`, `nui/sdk/pg_healer.py`, `nui/manager/routers/trades.py`, and `nui/manager/routers/admin.py`.
- Key test results:
  - `tests/test_schema_migrations_drift.py tests/test_init_file_count.py`: 2 failed, 37 passed.
  - `tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py`: 5 failed, 18 passed.
  - `tests/test_trade_exit_schema_fix.py`: 71 passed.
  - `tests/test_forbid_unknown_fields_coverage.py`: 14 passed.
- CLI root cause:
  - `python3 -B -m ntv3 strategy validate s2-zvwap-strategy` fails because NS commit `15ccbb2` added `SLGateMixin::_sl_reg_warn_warmup(...)`, but the NT-V3 mixin signature snapshot was not updated.
- Main conclusion:
  - The redesign improved guardrails and reduced some file-size/dead-code complexity, but the intended simpler architecture is incomplete. Phase B composition and final single-writer state are not connected to runtime, and current live health/reconciliation behavior remains ambiguous.

## Commands Run

- `docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}'`
- `docker inspect nt-v3-s2-zvwap-strategy nt-v3-s3-machete-v8b nt-v3-s4-ralli-v1 nt-v3-s7-visiondonchand nt-v3-s8-elliotv5ho-5m nt-v3-instrument-provider --format ...`
- `docker logs --tail 200 nt-v3-s4-ralli-v1`
- `docker logs --tail 120 nt-v3-health-monitor`
- `docker logs --tail 80 nt-v3-instrument-provider`
- `docker exec nt-v3-s4-ralli-v1 sh -lc 'ls -l /tmp/ralliv1_5m_health 2>&1 || true; ps -ef | head -20'`
- `git -C /home/neelesh/NT-V3 log --since='2026-05-20' --date=short --pretty=format:'%h|%ad|%an|%s' --name-only --no-merges`
- `git -C /home/neelesh/Nautilus_Strategies log --since='2026-05-20' --date=short --pretty=format:'%h|%ad|%an|%s' --name-only --no-merges`
- `git -C /home/neelesh/NT-V3 branch -vv --all`
- `git -C /home/neelesh/Nautilus_Strategies branch -vv --all`
- `wc -l /home/neelesh/NT-V3/nui/manager/manager.py /home/neelesh/Nautilus_Strategies/strategies/run.py /home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`
- Multiple `rg`/`nl -ba` source evidence commands for architecture docs, redesign docs, runner, manager, strategy files, strategy YAMLs, DSN/settings, single-writer writers, and Ralli/formatter code.
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider /home/neelesh/NT-V3/tests/test_schema_migrations_drift.py /home/neelesh/NT-V3/tests/test_init_file_count.py`
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider /home/neelesh/NT-V3/tests/test_ntv3_cli_validate.py /home/neelesh/NT-V3/tests/test_ntv3_cli_deploy.py`
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider /home/neelesh/NT-V3/tests/test_trade_exit_schema_fix.py`
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider /home/neelesh/NT-V3/tests/test_forbid_unknown_fields_coverage.py`
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m ntv3 strategy validate s2-zvwap-strategy`

## Resume Notes

If compacted, resume by reading this file and the final report. The next practical step is not code rewriting unless the user asks for it. Recommended follow-up order if implementation is requested:
1. Fix instrument-provider healthcheck.
2. Fix migration ledger drift.
3. Sync NT-V3 mixin signature snapshot for NS `15ccbb2`.
4. Rebuild/restart relay/strategy containers after confirming dirty working-tree changes are intended.
5. Investigate S4 Ralli reconciliation/health as a runtime-critical incident.

## Roadmap Update - 2026-06-10

User then requested an audit-first update of the active NT-V3 redesign plan, focused on incomplete phases B, B+, E, F, and requested Phase G status. No source/runtime fixes were allowed.

Artifacts created/updated:

- Added roadmap audit:
  `/home/neelesh/NT-V3/docs/sys_docs/_audit/NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md`
- Updated canonical plan Section 20 only:
  `/home/neelesh/NT-V3/docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`

Main roadmap conclusions:

- Phase B remains directionally correct, but B.1 is not accepted while `ntv3` CLI validation/deploy tests are red and direct S2 validation fails on shared-mixin signature drift.
- Phase B.2/B.3 migrations are blocked behind P0 runtime and validation gates:
  - RC-001 instrument-provider healthcheck false-negative
  - RC-002/F-004 migration 36 ledger/init-count drift
  - RC-003 CLI signature snapshot drift from NS commit `15ccbb2`
  - RC-004 S4 Ralli reconciliation and health-file incident
  - RC-005 structured health model
  - RC-006 data-updater host-dir provisioning
- Phase B+ must stay gated until at least one composed-service strategy migration is proven. Mutating lifecycle CLI verbs are blocked until `nui_commands` claiming is atomic/idempotent.
- Phase E remains active but must be rewritten into concrete tasks:
  - E-001 history/filter decision for S1/S6
  - E-002 runtime validation of pause persistence
  - E-003 separate sidecar false health from real Binance `-1003`
  - E-004 per-strategy gate truth tables
  - E-005 S5/S8 Elliot fill-to-`live_trades` writer-gap trace
- Phase F is promoted ahead of B migrations where it protects live correctness:
  - F-001 `portfolio_stats` upsert/index/retention
  - F-002 `pnl_usdt` + risk-state persistence
  - F-003 command atomicity/idempotency
  - F-004 reports endpoint + migration drift
  - F-005/F-006 indexes and retention
  - F-007/F-008 security and long-term schema hardening
- No active NT-V3 Phase G plan was found. Active docs list A/B/B+/D and cancelled C. Phase G is now marked as missing/stale/phantom until a new signed plan defines it.

Corrected execution order:

1. Patch roadmap/docs.
2. Clear P0 runtime/gate failures.
3. Clear Phase F safety/DB blockers.
4. Revalidate Phase B.1.
5. Complete Phase E baseline root-cause tasks that affect migrations.
6. Migrate S6 first as the only initial B.2 proof.
7. Re-sequence remaining B.2/B.3 based on current health/E/F blockers.
8. Start B+ read-only lifecycle CLI.
9. Add mutating lifecycle CLI only after command bus proof.
10. Add helpers/deprecation warnings only after real composed-service duplication is proven.

## Execution Plan - 2026-06-10

User requested conversion of the recent audit into a detailed step-by-step execution plan, with every item following this loop before moving to the next item:

1. Pre-fix audit.
2. Nautilus core cross-check.
3. Adversarial pre-fix audit.
4. Implementation.
5. Tests.
6. Post-fix audit.
7. Adversarial post-fix audit.
8. Documentation update.

Plan artifact created:

- `/home/neelesh/NT-V3/docs/sys_docs/_plan_audit/NT_V3_COMPLEXITY_REDESIGN_EXECUTION_PLAN_2026_06_10.md`

Revalidated current evidence before writing the plan:

- `docker-compose.yml:587-618` still uses `curl` in instrument-provider healthcheck.
- `postgres/init/36_nui_commands_status_check.sql:1-38` still lacks a `schema_migrations` insert.
- `tests/test_init_file_count.py:27` still has `EXPECTED_COUNT = 37`.
- `nui/manager/routers/reports.py:229` still orders by `opened_at`.
- `ntv3/strategy/validate.py:13`, `:147-148` still checks mixin signatures.
- `tests/test_ntv3_cli_validate.py:35` still expects the mixin signature snapshot gate.
- `/home/neelesh/Nautilus_Strategies/strategies/shared/sl_gate_mixin.py:536` still defines `_sl_reg_warn_warmup`.
- `nui/sdk/client.py:1290-1309` still performs SELECT pending commands followed by UPDATE.
- `strategies/shared/nui_bridge_actor.py:5538-5576` still plain-inserts `portfolio_stats`.
- `nui/manager/routers/diagnostics.py:431-449` and `nui/manager/routers/risk.py:240-301` still query `portfolio_stats` with latest-value `DISTINCT ON` patterns.
- Strategy files still use shared mixin MRO and per-strategy `_HEALTH_FILE` paths.

Important execution rule now captured in the plan:

- Do not implement multiple items in one pass.
- Do not start B.2 migration until RC/F/B.1 gates are green.
- Do not start B+ mutating lifecycle CLI until F-003 command atomicity/idempotency is proven.
- Do not add SDK helpers until B-006 proves repeated code worth extracting.
