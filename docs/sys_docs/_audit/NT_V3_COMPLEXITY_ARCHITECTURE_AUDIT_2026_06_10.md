# NT-V3 Complexity, Architecture, and Bug-Fix Audit - 2026-06-10

Audit mode: evidence-based, no source rewrites. Primary repo: `/home/neelesh/NT-V3`. Runtime strategy repo: `/home/neelesh/Nautilus_Strategies`.

Scope note: I reviewed the major architecture/redesign claims, relevant phase documents, relevant commits from the last 3 weeks, current source, tests, Docker health, runtime logs, and live DB checks. NT-V3 has 201 commits and Nautilus_Strategies has 115 commits since 2026-05-20; the commit table below covers the relevant architecture/runtime commits, not every cosmetic or documentation-only commit.

## Executive Summary

### Top 10 Confirmed Issues

1. **Phase B composition collapse is not implemented.** Live S4 still inherits the four mixins plus `Strategy` (`Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py:112-118`), and NT-V3 validation still enforces canonical mixin MRO/signatures (`nui/sdk/strategy_checks.py:120-135`).
2. **Phase B.1 Settings singleton is not load-bearing.** `get_settings()` exists (`nui/sdk/settings.py:306-318`), but runtime callers still use copied `dsn.py` modules (`nui/sdk/dsn.py:1-13`, `ops/telegram-relay/dsn.py:1-13`) and `rg get_settings` found no production call sites outside `settings.py`.
3. **Single-writer remains partially fictional.** Architecture says manager never writes WS-2 (`docs/sys_docs/ARCHITECTURE.md:573-575`), but NT-V3 still writes `live_trades` from SDK, manager, and healer paths (`nui/sdk/pg_trade_writer.py:279-290`, `nui/sdk/pg_healer.py:138-153`, `nui/manager/routers/trades.py:364-373`, `nui/manager/routers/admin.py:1121-1131`, `1164-1173`).
4. **The single-writer test allows the drift.** `tests/test_single_writer_live_trades.py:47-49` says the gate locks in the current set; `211-233` expects manager, trades, `pg_trade_writer`, and `pg_healer` writers.
5. **Manager carve reduced `manager.py`, but left a black-box global topology.** `manager.py` is 764 lines, but routers late-bind to `nui.manager.manager` globals (`routers/admin.py:39-44`, `routers/strategies_2.py:56-60`, `routers/trades.py:50-54`) and actual router count is 13, not the planned 6.
6. **Migration ledger drift is active.** `postgres/init/36_nui_commands_status_check.sql:22-38` has no schema_migrations tail; `tests/test_schema_migrations_drift.py:67-75` fails; `tests/test_init_file_count.py:22-27` expects 37 files while the repo has 38.
7. **B.1 CLI validate/deploy are currently failing.** `ntv3 strategy validate s2-zvwap-strategy` fails due mixin signature snapshot drift after NS commit `15ccbb2`; `tests/test_ntv3_cli_validate.py` and `tests/test_ntv3_cli_deploy.py` fail.
8. **Legacy `force_exit` NOTIFY path still exists alongside `nui_commands`.** Plan requires removal (`docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:446-450`), but bridge still listens and handles `force_exit` (`nui_bridge_actor.py:1043-1044`, `1137-1143`) and also polls `nui_commands` (`4738-4764`).
9. **Strategy Docker health is wired to local ignored overlays and currently failing.** Health files are missing inside S2/S3/S4/S7/S8 containers; overlays are ignored by git (`.gitignore:10-15`), so CI cannot protect these runtime healthcheck definitions.
10. **Instrument-provider is functionally alive but Docker-unhealthy.** Its healthcheck uses `curl` (`docker-compose.yml:615-618`), but the image lacks curl; Docker health logs show `/bin/sh: 1: curl: not found`.

### Top 10 Working Fixes

1. `forbid_unknown_fields=True` coverage is working: source coverage exists across live configs (`Nautilus_Strategies/.../RalliV1_NTConfig` at `core/config.py:9`, fleet refs in `tests/test_forbid_unknown_fields_coverage.py:57-86`) and test run passed 14/14.
2. Telegram relay no longer reparses strategy YAML at runtime: `ops/telegram-relay/queries.py:46-47`, `510-521`.
3. Ralli TRADE_ENTRY `price:0` formatting is fixed in the dirty working tree: formatter uses `_coerce_useful_price` and only renders useful price (`ops/telegram-relay/formatter.py:296-317`); tests passed 71/71.
4. NUI bridge now sends entry price in NT-native `TRADE_ENTRY` payloads (`Nautilus_Strategies/strategies/shared/nui_bridge_actor.py:1278-1288`).
5. Phase A manager file-size target is met: plan expected `manager.py <=800` (`docs/...REDESIGN...:424-429`), actual `nui/manager/manager.py` is 764 lines.
6. V2 dashboard removal is reflected in `manager.py` comments (`nui/manager/manager.py:482-485`) and `ui_assets.py` is small enough at 430 lines.
7. Superset config generator works: design documents the replacement of `regen-yaml` with `gen-template` (`docs/CANONICAL_CONFIG_SUPERSET_DESIGN.md:52-69`); tests passed 22/22.
8. CLI `strategy new/validate/deploy/gen-template` exists (`ntv3/cli.py:32-45`); it is incomplete but not just a stub.
9. Phase D pre-start PG reachability gate is connected: `strategies/run.py:2242-2260`.
10. Sidecar is serving real instrument requests despite healthcheck false-negative: logs show `/health 200 OK` and futures/spot cache refresh; S4 loaded 780 futures symbols from sidecar.

### Top 10 Broken or Incomplete Fixes

1. Composition collapse: not working / not connected.
2. Settings singleton: exists but not connected.
3. Single-writer migration: partially working as allowlist only.
4. Dead `force_exit` NOTIFY removal: not completed.
5. Alembic/schema ledger: partially present, current drift failing.
6. CLI validate/deploy: implemented but currently red due NS/NT-V3 snapshot drift.
7. B+ lifecycle CLI: absent.
8. Full Phase D safety boot state machine: present but only Phase 0 is on live path.
9. Strategy healthchecks: fail in current runtime because heartbeat files are missing.
10. Instrument-provider healthcheck: false-negative due missing `curl`.

### Top 10 Simplification Opportunities

1. Replace copied DSN modules with one importable package or one mounted module; remove local mirror copies.
2. Make `Settings` either load-bearing or delete it until Phase B actually uses it.
3. Split manager state ownership properly; stop routers late-binding to `manager.py` globals.
4. Collapse 13 manager routers into clear ownership groups or accept the new topology and update docs/tests.
5. Replace single-writer allowlist with migration tickets and real enforcement.
6. Delete or fully route the legacy `force_exit` NOTIFY path.
7. Make healthcheck heartbeat a shared SDK helper that is called from timers, not only from bar handlers.
8. Track deployment overlay templates or add a validator for ignored local overlays.
9. Remove stale `PyYAML` relay dependency/comment once YAML reparse is gone.
10. Retire unused `yaml_from_dataclass.py` or clearly mark it as historical because `config_superset.py` supersedes it.

Highest-risk black-box areas: `nui/manager` router/global topology, `strategies/shared/nui_bridge_actor.py`, `nui/sdk/client.py` command handling, duplicated DSN/settings stack, and the overlapping command buses (`force_exit` NOTIFY plus `nui_commands`).

## Phase-by-Phase Redesign Audit

| Phase | Intended Goal | Implementation Evidence | Runtime Status | Issues Found | Verdict |
| ----- | ------------- | ----------------------- | -------------- | ------------ | ------- |
| A1 gates | Loud-fail config drift, MRO, strategy_id, gate uniformity | Plan lines `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:343-370`; forbid test `tests/test_forbid_unknown_fields_coverage.py:1-23`; config refs `Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/core/config.py:9` | Partially working | Forbid coverage passed. Mixin signature gate is currently failing because NS commit `15ccbb2` added `_sl_reg_warn_warmup` without updating `tests/snapshots/mixin_signatures.json`; failure enforced by `tests/test_shared_mixin_signatures.py:103-112`. | Partially working |
| A2 orphan/DSN/Alembic | Delete orphan `strategy_actor`; one DSN resolver; Alembic + ledger | Plan `394-415`; `find strategy_actor` found no directory; `nui/sdk/dsn.py:1-13`; `alembic/versions/001_baseline.py`; `nui/manager/db.py:237-250` | Partially working | Orphan delete appears done. DSN is mirrored in 5 files, not one runtime import. Migration ledger drift is active. | Partially working / over-engineered |
| A3 manager carve | 6 APIRouter modules, manager <=800 LoC | Plan `424-429`; commits `327c1f3`, `5ab35fe`, `39c1fc4`, `27849d2`, `e4aaa42`; `manager.py` 764 lines | Partially working | 13 router files, large routers, late-bound globals (`admin.py:39-44`, `strategies_2.py:56-60`, `trades.py:50-54`). | Partially working / over-engineered |
| A3 single-writer | Bridge sole writer; others queue via `nui_commands` | Plan `432-438`; architecture `docs/sys_docs/ARCHITECTURE.md:573-590`; test `tests/test_single_writer_live_trades.py:1-79` | Not working as stated | Current writers remain in SDK/healer/manager. Test allowlists them instead of eliminating them. | Duplicated / conflicting |
| A3 dead force_exit removal | Remove legacy PG NOTIFY `force_exit` | Plan `446-450`; bridge code `nui_bridge_actor.py:1043-1044`, `1137-1143`, `4738-4764` | Not working | Legacy LISTEN/handler and `nui_commands` polling both exist. | Duplicated / conflicting |
| A4 dashboard/sidecar/overlay | Delete V2 dashboard, ship sidecar, helper extraction | Plan `462-506`; V2 comment `manager.py:482-485`; sidecar commits `2c8f4cc`, `fdafc36`, `90446d8` | Partially working | Sidecar serves data, but Docker health is false-negative due `curl` missing. Live strategy overlays are ignored by git. | Partially working |
| B1 Settings | Load-once immutable Settings; all callers migrated | Plan `557-561`; code `nui/sdk/settings.py:96-110`, `306-318` | Not connected to runtime | `get_settings()` has no production call sites outside `settings.py`; DSN callers still import local `dsn`. | Not connected / over-engineered |
| B1 CLI MVP | `ntv3 strategy new/validate/deploy`, six checks | Plan `563-567`; `ntv3/cli.py:32-45`; `ntv3/strategy/validate.py:1-18`, `137-150`; commits `2960392`, `e702344` | Implemented but currently failing | `validate` fails due mixin signature drift; `deploy` happy path fails because deploy gates on validate. | Partially working |
| B1 config generation | Dataclass/superset config generation | Plan `569-572`; updated design `docs/CANONICAL_CONFIG_SUPERSET_DESIGN.md:52-69`; `nui/sdk/config_superset.py:1-17` | Working | Original `regen-yaml` requirement was superseded by `gen-template`; tests passed. | Working |
| B2 composition collapse | StrategyBase + composed services; deprecated mixins | Plan `591-620`; current S4 inheritance `RalliV1_NT.py:112-118`; `nui/sdk/strategy_checks.py:120-135` | Not working | No `nautilus_sdk/strategy_base.py` or service modules found; validation still enforces mixins. | Not connected |
| B+ lifecycle CLI | Full lifecycle CLI + `ntv3 dev` | Plan `694-749`; current `ntv3/cli.py:67-68` says `dev` lands later | Not implemented | No lifecycle verbs, no `dev` area. | Not working |
| D safety boot | Safety-first boot phases, fail-closed | Plan `777-829`; `b0_boot_phase.py:1-17`; `strategies/run.py:2242-2260` | Partially connected | Phase 0 PG reachability is live. Full phase machine states `not invoked by any live strategy` (`b0_boot_phase.py:8-10`). | Partially working |
| E zero-trade sources | Fix chronic zero-trades sources | Plan `851-872`; NS commit `15ccbb2` | Partially working | Useful REG-V11 warmup fix caused active CLI snapshot drift. Runtime still shows health/heartbeat failures. | Partially working |
| F PG hardening | Address PG audit findings | Plan `896-936`; PG audit and tests | Incomplete | Migration drift tests fail; live ledger missing new migration. | Not working |

## Architecture Compliance Audit

| Architecture Requirement | Document Source | Code Evidence | Match Status | Notes |
| ------------------------ | --------------- | ------------- | ------------ | ----- |
| Strategy repo is sibling and bind-mounted as source of truth | `docs/sys_docs/ARCHITECTURE.md:141-146` | Docker mount shows `/home/neelesh/Nautilus_Strategies/strategies -> /app/strategies`; S4 container file matches host lines `539-543` | Matches | Runtime source is bind-mounted, not baked into image. |
| Manager never writes WS-2 | `docs/sys_docs/ARCHITECTURE.md:573-575` | Manager writes `live_trades` at `routers/trades.py:364-373`, `routers/admin.py:1121-1131`, `1164-1173` | Does not match | Architecture is too strong for current code. |
| `live_trades` owner is bridge actor | `docs/sys_docs/ARCHITECTURE.md:583-590` | Bridge writes many rows, but SDK/healer/manager also write | Partial | Bridge-primary, not bridge-only. |
| Six-router manager carve | Redesign `424-429`, summary `136` | 13 router files, `admin.py` 1180 LoC, `strategies.py` 829, `trades.py` 731 | Does not match | File-size target met; ownership target not met. |
| Telegram relay uses PG metadata, not YAML | Redesign `139`, `ops/telegram-relay/queries.py:46-47`, `510-521` | No `_load_strategy_yaml` in relay | Matches with stale dependency | `requirements.txt:3` still lists PyYAML for YAML parsing. |
| Sidecar should be mandatory to avoid Binance storms | Redesign `140`, `A4` docs | S4 logs loaded 780 symbols from sidecar; instrument-provider served 200 OK | Partial | Functional but Docker health false-negative. |
| Schema changes post-baseline via Alembic | Architecture `153-156`, plan `141` | `alembic/versions/001_baseline.py`; but `postgres/init/36...sql` was added and tests fail | Does not match | Post-baseline init file addition violates frozen init count. |
| CLI for new/validate/deploy | Redesign `143`, `563-567` | `ntv3/cli.py:32-45`, `validate.py:137-150`, `deploy.py:123-133` | Partial | Exists, but validate/deploy currently fail. |
| Full lifecycle CLI in B+ | Redesign `694-710`, `143` | No lifecycle verbs in `ntv3` file tree | Missing | Evidence not found. |
| Composition services replace mixins | Redesign `616-620` | Mixins still inherited/enforced | Missing | Evidence not found. |

## Over-Engineering Audit

| File / Function | Lines | Current Design | Problem | Simplified Design |
| --------------- | ----: | -------------- | ------- | ----------------- |
| `nui/manager/routers/admin.py` import topology | 39-44 | Router late-binds `_mgr.X` globals at request time | Black-box runtime dependency on `manager.py` mutable globals | Move state into explicit dependency object passed via FastAPI app state. |
| `nui/manager/routers/strategies_2.py` import topology | 56-60 | Inline imports `manager as _mgr` for helpers | Carve is structural, not ownership-based | Extract strategy lifecycle service with explicit dependencies. |
| `nui/manager/routers/trades.py` import topology | 50-54 | Uses `_mgr.pg_trades`, `_mgr._pg_conn`, `_mgr._audit_v3` | Hidden coupling makes route tests lie about independence | Inject `TradeService`/`PgPool`/`AuditLogger`. |
| `nui/sdk/dsn.py` + copied mirrors | 1-13 | One canonical file plus byte-identical deployment copies | “One resolver” is implemented as multiple files and sync discipline | Install/mount one resolver package; remove copies. |
| `nui/sdk/settings.py` | 306-318 | Cached Settings singleton | No runtime call sites; extra abstraction with no load-bearing role | Either migrate DSN/env callers to Settings or delete until needed. |
| `tests/test_single_writer_live_trades.py` | 47-78, 211-233 | Grep gate with current-writer allowlist | Gives green CI while target architecture is not achieved | Convert to denylist shrink plan with failing threshold or explicit TODO test. |
| `nui_bridge_actor.py` command paths | 1043-1044, 1137-1143, 4738-4764 | LISTEN `force_exit` plus `nui_commands` fallback | Parallel command implementations complicate correctness | Keep one durable command path; delete legacy NOTIFY handler. |
| `yaml_from_dataclass.py` vs `config_superset.py` | `yaml_from_dataclass.py:24`, `config_superset.py:1-17` | Old helper remains after replacement design | Two config-generation stories | Mark old helper deprecated or delete once no tests depend on it. |
| Strategy healthchecks in ignored overlays | `.gitignore:10-15`, template `strategies.d/_TEMPLATE...:104-108` | Runtime overlay healthchecks are local ignored files | CI cannot validate live fleet health semantics | Add `ntv3 strategy validate-overlay` or commit sanitized overlay specs. |
| S4 exit rejection handler | `RalliV1_NT.py:551-650` | Large multi-branch recovery logic in strategy | Correctness logic is dense and fragile | Move rejection classification/retry policy to shared tested service. |

## Active Failures and Root Cause Analysis

| Failure / Error | Evidence | Root Cause | Previous Fix Attempt | Why It Failed | Recommended Fix |
| --------------- | -------- | ---------- | -------------------- | ------------- | --------------- |
| Ralli `price:0` TRADE_ENTRY messages | DB `entry_price=0` count returned 0; formatter tests `test_trade_entry_nt_native_omits_missing_price_not_zero` lines `117-124` and `renders_real_price` lines `127-135` pass | Relay treated missing NT-native entry price as zero / schema shape mismatch | Dirty local changes in `formatter.py`, `event_schema.py`, `nui_bridge_actor.py` | Not committed yet; old runtime notifications may predate fix | Commit relay + bridge tests; rebuild/restart relay and S4 after commit. |
| S4 `_hard_floor_stops` AttributeError | S4 logs at `2026-06-09T19:55:17Z`; host/container now show guarded `getattr` at `RalliV1_NT.py:539-543` | Runtime executed old path before mounted source had fix | Dirty local S4 guard and test | Current code fixed; evidence was stale runtime crash before restart | Keep test; monitor for recurrence after next exit rejection. |
| S4 execution reconciliation `DecodeError` | S4 logs show Binance `query_user_trades` DecodeError and `Execution state could not be reconciled` | Binance demo endpoint returned malformed/empty JSON to Nautilus adapter | Evidence not found for prior local fix | Strategy continues RUNNING but reconciliation is degraded | Add adapter-level response guard/retry or configure reconciliation to tolerate this endpoint failure with clear alert. |
| S4 cache/venue discrepancy | Logs show `cached_qty=0 (flat), venue_qty=578` for `HUSDT-PERP.BINANCE` | Restart after rejected market exit left venue position not in NT cache | P7-I sequence recovery / external claims (`f3620e1`, `5a04fd6`) | Adoption happens, but startup still enters discrepancy state | Treat as active risk; test restart after rejected reduce-only/market exit. |
| S2/S3/S4/S7/S8 unhealthy | Docker health output: Python AssertionError; `docker exec` showed health files missing | Heartbeat files are not created under current running state; S2/S3/S8 write only on bar (`S2:398-399`, `S3:429-430`, `S8:300-301`); S7 writes from timer event (`S7:2224-2228`) | Overlay healthchecks | Healthcheck assumes heartbeat file independent of bar flow; actual runtime may not tick/write | Shared SDK heartbeat timer that writes file on startup and periodically; validate overlays. |
| Instrument-provider unhealthy | Docker health logs `/bin/sh: 1: curl: not found`; healthcheck at `docker-compose.yml:615-618` | Image lacks `curl` | A6 mTLS healthcheck commit `90446d8` | Functional service marked unhealthy | Use Python/aiohttp healthcheck or install curl in image. |
| Migration drift tests fail | Pytest: `36_nui_commands_status_check.sql` missing tail; count 38 vs 37 | Commit `e8dc535` added post-baseline init SQL without ledger tail/count update | A2 ledger gate | Gate caught the issue, but code remains red | Convert migration to Alembic or add canonical tail + resolve frozen count intentionally. |
| CLI validate/deploy fail | `ntv3 strategy validate s2-zvwap-strategy` fails shared mixin signature drift | NS commit `15ccbb2` added `_sl_reg_warn_warmup` | Snapshot gate | Snapshot not regenerated with intentional change | Regenerate snapshot in same PR or move method outside public mixin contract. |
| Single-writer drift still active | Test expects current writers (`tests/test_single_writer_live_trades.py:228-233`) | Migration deferred behind allowlist | A3.T2 scaffold | Green test is not final architecture | Migrate `pg_trade_writer`/`pg_healer`/manager writes or update architecture to “controlled exceptions.” |
| B+ absent | No `dev` area or lifecycle verbs in `ntv3` tree | Not implemented | Evidence not found | Docs describe future state | Mark B+ not started; avoid saying complete. |

## Git Commit Audit

| Commit | Date | Intended Change | Files Changed | Result | Verdict |
| ------ | ---- | --------------- | ------------- | ------ | ------- |
| `8dcbae9` | 2026-05-30 | Phase A.1/A.2 closure: orphan delete, DSN, gates | Many files | Orphan delete and some gates work; DSN still copied mirrors | Keep, simplify DSN |
| `327c1f3` | 2026-05-30 | Architecture rewrite + manager routers + single-writer tests | manager/docs/tests | Started carve and docs | Keep, but docs now overclaim |
| `5ab35fe` | 2026-05-30 | Reports router carve | `nui/manager/routers/reports.py` | Useful carve | Keep |
| `39c1fc4` | 2026-05-31 | More manager endpoint carve | routers | Reduced monolith | Keep, but ownership incomplete |
| `27849d2` | 2026-05-31 | Extract helpers | manager/helpers | Reduced LoC | Keep |
| `e4aaa42` | 2026-05-31 | Manager 914 -> 764 LoC | manager | Meets file-size target | Keep, simplify topology |
| `e8dc535` | 2026-05-30 | Canonicalize `nui_commands`; retire legacy command writes | `36_nui_commands_status_check.sql`, command code | Introduced migration drift; legacy `force_exit` path still present | Revise |
| `f7b3eb3` | 2026-05-30 | Drop V2 dashboard | manager/ui | Appears done | Keep |
| `2c8f4cc` | 2026-05-31 | Sidecar scaffold | sidecar | Functional base | Keep |
| `fdafc36` | 2026-05-31 | Sidecar mTLS infrastructure | sidecar/compose | Functional but healthcheck later broken | Keep |
| `90446d8` | 2026-05-31 | A6 audit remediation | sidecar/compose | Healthcheck uses missing curl | Revise |
| `3f87eb8` | 2026-06-02 | Settings singleton | `nui/sdk/settings.py` | Exists, not load-bearing | Revise or defer |
| `46ed7b4` | 2026-06-02 | CLI MVP stubs | `ntv3` | Foundation | Keep |
| `2960392` | 2026-06-08 | `ntv3 strategy validate` | CLI/checks/tests | Implemented but now red from NS drift | Keep, fix snapshot |
| `e702344` | 2026-06-08 | `ntv3 strategy deploy` | CLI/tests | Deploy gates on validate; currently red | Keep, fix validate |
| `39c11c0` | 2026-06-08 | Config superset generator | `config_superset.py`, `gen_template.py`, tests | Tests pass | Keep |
| `4637300` | 2026-06-05 | Relay TRADE_EXIT formatter widening | relay/tests | Working for exits | Keep |
| dirty NT-V3 | 2026-06-10 | Ralli TRADE_ENTRY price/schema fix | `formatter.py`, `event_schema.py`, tests | Tests pass 71/71 | Commit after review |
| `15ccbb2` (NS) | 2026-06-08 | REG-V11 no-trade warmup visibility | `sl_gate_mixin.py` | Useful fix but broke NT-V3 mixin snapshot | Revise with snapshot |
| `d19911f` (NS) | 2026-06-06 | S4 exit rejection guard/retry | S4 tests/code | Useful, but current runtime still hit old `_hard_floor_stops` before dirty fix | Keep with new guard |
| `8ed84e3` (NS) | 2026-06-06 | S4 P7-L polish | S4 | Helpful | Keep |
| `f3620e1` / `5a04fd6` (NS) | 2026-06-07 | Position ID sequence recovery | shared/S4/S5 | Helps adoption, but discrepancy still active | Keep, add restart tests |

## Simplification Plan

### 1. Immediate Fixes

1. Fix migration drift: either convert `36_nui_commands_status_check.sql` to Alembic or add the canonical schema_migrations tail and intentionally handle the frozen count.
2. Fix CLI validation by updating `tests/snapshots/mixin_signatures.json` for `15ccbb2` or moving `_sl_reg_warn_warmup` outside the public mixin contract.
3. Fix instrument-provider healthcheck to avoid `curl` or include curl in the image.
4. Fix strategy health heartbeat so containers create/update health files independent of bar arrival.
5. Commit and deploy the Ralli TRADE_ENTRY price/schema fixes after review.

### 2. Safe Simplifications

1. Make `Settings` load-bearing in one subsystem first, then migrate all DSN callers.
2. Replace copied `dsn.py` files with a single packaged resolver.
3. Extract manager dependencies into explicit service objects rather than `_mgr` late-binding.
4. Move S4 exit rejection policy into a shared tested helper.
5. Update architecture docs to say “bridge-primary with allowlisted exceptions” until single-writer is actually complete.

### 3. Code Paths to Delete

1. Legacy `force_exit` PG NOTIFY handler after `nui_commands` parity is verified.
2. Stale relay `PyYAML` dependency/comment if no YAML parsing remains.
3. Unused config generation helper (`yaml_from_dataclass.py`) if `gen-template` fully supersedes it.

### 4. Wrappers to Remove

1. Manager re-export wrappers for Docker/helpers once routers get explicit dependencies.
2. DSN mirror wrappers once one resolver package is importable everywhere.
3. `_require_authed_local` style wrappers if FastAPI dependencies can reference a stable auth module directly.

### 5. Duplicated Logic to Merge

1. Command handling: one durable command path for `force_exit`/`kill_switch`.
2. Live-trade writes: bridge-only or documented service-owned exceptions.
3. Health heartbeat: one SDK helper used by all strategies and overlay template.
4. Config generation story: `gen-template` only, with per-strategy lint.

### 6. Tests to Add

1. Runtime health heartbeat tests for each strategy overlay/strategy pair.
2. S4 restart-after-exit-rejection test covering venue position adoption.
3. Single-writer test that fails if allowlist does not shrink by planned milestones.
4. Instrument-provider image healthcheck test in CI.
5. `ntv3 strategy validate` cross-repo drift test after NS changes.

### 7. Runtime Validation Steps

1. Rebuild/restart relay and S4 after committing Ralli price fixes.
2. Confirm `docker inspect .State.Health` for S4 becomes healthy after heartbeat fix.
3. Query `schema_migrations` after migration repair.
4. Re-run targeted tests listed above.
5. Watch S4 logs through one entry and one exit cycle; verify no `Price: 0`, no `_hard_floor_stops` crash, and no stuck venue/cache discrepancy.
