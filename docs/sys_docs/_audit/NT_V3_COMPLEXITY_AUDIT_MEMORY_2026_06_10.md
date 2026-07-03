# NT-V3 Complexity Audit Memory - 2026-06-10

Purpose: checkpoint file for the evidence-based architecture, complexity, and bug-fix audit requested on 2026-06-10. Keep this updated before context-heavy steps so work can resume after compaction.

## Scope

- Primary repo: `/home/neelesh/NT-V3`
- Runtime strategy repo: `/home/neelesh/Nautilus_Strategies`
- Audit mode: read-only analysis except for this memory file and final audit document.
- User constraint: do not rewrite code yet.

## Startup Classification

- gate_mode: default
- project_type: live trading platform audit
- risk_level: high
- repo_state: dirty/active
- selected_workflow: systematic audit with runtime evidence
- implementation_allowed: no

## Current Known Evidence

- NT-V3 git status includes modified docs, telegram relay schema/formatter tests, setup script, and several untracked docs/tests.
- Nautilus_Strategies git status includes modified S4 RalliV1 strategy, S4 rejection tests, and shared NUI bridge actor from the prior Ralli price/entry notification fix.
- Prior verified runtime issue: Ralli NT-native `TRADE_ENTRY` notifications omitted price, and relay rendered missing price as `0`.
- Prior verified runtime issue during S4 restart: `_dispatch_order_failure` accessed `_hard_floor_stops` before initialization after a Binance `-4131` rejection.
- Prior verified active warning: S4 startup reconciliation can hit `DecodeError(JSON is malformed: invalid character (byte 0))` in Nautilus Binance `query_user_trades`; strategy continued to `RUNNING`.

## Evidence To Gather

- Architecture source docs and line references.
- Complexity Redesign phase goals and implementation notes.
- Last 3 weeks of commits in NT-V3 and Nautilus_Strategies.
- Source code paths for runtime services, wrappers, managers, adapters, and orchestration.
- Current Docker health/log evidence.
- Current test evidence that can be collected non-invasively.

## Working Findings

- `docker ps` on 2026-06-10 showed healthy: `nt-v3-telegram-relay`, `nt-v3-binance-data-updater`, `nt-v3-manager`, `nt-v3-postgres`, Redis, CDC, backup scheduler, health-monitor. Unhealthy: `nt-v3-s2-zvwap-strategy`, `nt-v3-s3-machete-v8b`, `nt-v3-s7-visiondonchand`, `nt-v3-s8-elliotv5ho-5m`, `nt-v3-instrument-provider`. `nt-v3-s4-ralli-v1` was `health: starting`.
- DB runtime check: `SELECT count(*) FROM live_trades WHERE COALESCE(entry_price,0)=0` returned `0`, so current Ralli `price:0` symptom is not stored `live_trades.entry_price=0`.
- Live DB `schema_migrations` query returned `36_live_trades_unique_open.sql` and `37_aud009_backfill_strategy_config_metadata.sql`; it did not return `36_nui_commands_status_check.sql`.
- S4 logs showed old runtime crash at `2026-06-09T19:55:17Z`: `AttributeError('RalliV1_NTStrategy' object has no attribute '_hard_floor_stops')` at `/app/strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py:539`. Host and running container now both show the guarded `getattr(self, "_hard_floor_stops", {})` at lines 539-543, so that crash is pre-current-mounted-source evidence.
- S4 current logs still show `DecodeError(JSON is malformed: invalid character (byte 0))` during Binance `query_user_trades`, `Execution state could not be reconciled`, then `Startup reconciliation completed` and `TradingNode: RUNNING`.
- S4 current logs show a position discrepancy after restart: `cached_qty=0 (flat), venue_qty=578` for `HUSDT-PERP.BINANCE`, followed by native cache adoption/external-order claim.
- Strategy healthchecks fail because expected `/tmp/*_health` files are missing inside S2/S3/S4/S7/S8 containers. Docker health logs are bare Python `AssertionError`. Configured healthchecks read these files from local ignored overlays.
- `nt-v3-instrument-provider` is functionally serving `/health` and `/instruments`, but Docker health is unhealthy because the healthcheck command uses `curl` and the image lacks `curl` (`/bin/sh: 1: curl: not found`).
- `tests/test_schema_migrations_drift.py tests/test_init_file_count.py`: 37 passed, 2 failed. Failures: `36_nui_commands_status_check.sql` missing schema_migrations tail; `postgres/init/` has 38 files while expected count is 37.
- `tests/test_ntv3_cli.py tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py`: 40 passed, 5 failed. Root cause: `ntv3 strategy validate s2-zvwap-strategy` fails shared mixin signature snapshot after NS commit `15ccbb2` added `SLGateMixin::_sl_reg_warn_warmup(...)`; deploy happy path fails because deploy gates on validate.
- `tests/test_single_writer_live_trades.py`: 2 passed, but the test docstring says it allowlists current non-bridge writers and does not enforce true bridge-only writer.
- `tests/test_forbid_unknown_fields_coverage.py`: 14 passed. Phase A forbid-unknown coverage is working.
- `tests/test_ntv3_cli_gen_template.py tests/test_yaml_matches_dataclass.py`: 22 passed. Superset generator/lint works.
- `tests/test_mixin_mro_canonical.py tests/test_shared_mixin_signatures.py`: failed due mixin signature snapshot drift.
- Manager carve: `nui/manager/manager.py` is 764 lines, meeting the <=800 target, but router count is 13 files not the planned 6. Large routers include `routers/admin.py` 1180 lines, `routers/strategies.py` 829, `routers/trades.py` 731. `manager.py:468-470` says SSE state remains in manager because external helpers/background threads are too numerous to migrate; `manager.py:570-573` re-exports Docker helpers for `routers/admin.py` late-binding. Router docstrings explicitly late-bind to `nui.manager.manager` globals.
- Single-writer: architecture says manager never writes WS-2 schema; redesign says all non-bridge writes migrate to `nui_commands`. Current code still writes `live_trades` from `nui/sdk/pg_trade_writer.py`, `nui/sdk/pg_healer.py`, `nui/manager/routers/trades.py`, `nui/manager/routers/admin.py`. Test explicitly allowlists these.
- DSN/Settings: `nui/sdk/settings.py` exists and `get_settings()` is cached at lines 306-318, but `rg get_settings` finds no runtime call sites outside that file. DSN resolution remains via copied `dsn.py` modules in SDK, manager, telegram-relay, health-monitor, data-updater.
- Phase B composition collapse is not implemented: live S4 still inherits `OrderLifecycleMixin`, `PositionMetadataMixin`, `SLGateMixin`, `DailyPnLKillMixin`, `Strategy` at `RalliV1_NT.py:112-118`; `nui/sdk/strategy_checks.py:120-135` enforces canonical mixin MRO/signatures.
- B+ CLI lifecycle not implemented: `ntv3/cli.py` only registers `strategy new/validate/deploy/gen-template`; comments say `dev` and lifecycle verbs land later.
- Phase D/B.0: `strategies/shared/b0_boot_phase.py:8-10` says full phase machine remains on main as best-effort and is not invoked by live strategy. `strategies/run.py:2242-2260` only calls Phase 0 PG reachability before build.
- Legacy `force_exit` PG NOTIFY path not removed: `nui_bridge_actor.py:1043-1044` listens on `kill_switch` and `force_exit`; `1137-1143` handles `force_exit`; `4738-4764` also polls `nui_commands` for `kill_switch`/`force_exit`, so command paths are duplicated.
- Telegram relay YAML fallback is removed in code: `ops/telegram-relay/queries.py:46-47` and `510-521`. Residual stale dependency/comment remains: `ops/telegram-relay/requirements.txt:3` still says `PyYAML` for strategy config YAML parsing.
- Live overlays under `strategies.d/*.yml` are ignored by git per `.gitignore:10-15`; only README/template are tracked. Runtime healthcheck behavior is therefore local deployment config, not CI-protected source.

## Commit Links

- Manager carve commits: `327c1f3`, `5ab35fe`, `39c1fc4`, `27849d2`, `e4aaa42`.
- DSN/Settings commits: `8dcbae9` and `3f87eb8`.
- Migration drift source: `e8dc535` added `36_nui_commands_status_check.sql` without ledger tail; tests now fail.
- CLI validate/deploy/gen-template commits: `2960392`, `e702344`, `39c11c0`; active validation failure caused by NS commit `15ccbb2`.
- S4 P7 fixes: `ccb1089`, `e0602d8`, `9b29821`, `d19911f`, `8ed84e3`, `f3620e1`, `5a04fd6`, plus current dirty host edits for `_hard_floor_stops` and TRADE_ENTRY price payload.
- Instrument-provider commits: `2c8f4cc`, `fdafc36`, `90446d8`; current health failure traces to `docker-compose.yml:615-618` healthcheck using curl.

## Commands Run

- `git -C /home/neelesh/NT-V3 status --short`
- `git -C /home/neelesh/Nautilus_Strategies status --short`
- `find /home/neelesh -maxdepth 3 -type d -name .git -print`
- `ls -la /home/neelesh/NT-V3/docs`
- `find /home/neelesh/NT-V3/docs -maxdepth 2 -type d -print`
- `docker ps --format '{{.Names}}\t{{.Status}}\t{{.Image}}'`
- `docker inspect --format '{{json .State.Health}}' ...`
- `docker logs --since 30m ...`
- `docker compose exec -T postgres psql ...`
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider ...`

## Next Step

Draft the final audit document under `docs/sys_docs/_audit/` using the verified evidence above.
