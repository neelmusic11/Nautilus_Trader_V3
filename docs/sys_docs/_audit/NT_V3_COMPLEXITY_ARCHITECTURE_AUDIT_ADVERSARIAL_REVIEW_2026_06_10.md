# NT-V3 Adversarial Review of Complexity Architecture Audit - 2026-06-10

Target reviewed: `docs/sys_docs/_audit/NT_V3_COMPLEXITY_ARCHITECTURE_AUDIT_2026_06_10.md`

Mode: adversarial, evidence-based, no source rewrites. Primary codebase: `/home/neelesh/NT-V3`. Runtime strategy repo: `/home/neelesh/Nautilus_Strategies`.

## Executive Verdict

The prior audit is directionally correct on the major architecture gaps. The strongest supported findings are Phase B composition not being implemented, `Settings` not being load-bearing, single-writer being an aspirational end-state rather than current reality, migration drift, CLI validation failure, duplicated command buses, and sidecar/strategy health false negatives.

The prior audit also needs corrections and sharper causality:

1. It sometimes treats staged scaffolds as failed final architecture. Example: Phase A's single-writer design explicitly allowed marked exceptions (`docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:173-175`, `432-438`), while Phase B was supposed to eliminate them (`184-195`, `616-620`).
2. It under-reports architecture doc staleness. `ARCHITECTURE.md` still says `manager.py` is a `~4 600-line monolith` (`docs/sys_docs/ARCHITECTURE.md:115-117`) and `postgres/init` has 37 frozen files (`153-156`), while current evidence is 764 LoC and 38 init files.
3. It over-simplifies strategy health failures. S2/S3/S8 are bar-coupled, but S4 has a shared timer heartbeat path (`RalliV1_NT.py:443-452`, `nui_pg_wiring.py:409-432`). Current S4 health still fails because the health file is missing in the running container, meaning the runtime instance did not execute or sustain the heartbeat path after restart.
4. It says the sidecar path was deleted under `ops/instrument-provider`; commit `90446d8` actually renamed it to `ops/instrument_provider`. The health failure is real, but the origin is compose using `curl` without installing it, not sidecar deletion.
5. It says Ralli `Price: 0` is fixed. Source/tests support this, but the fix is dirty/uncommitted and runtime correctness requires relay/S4 rebuild/restart. There is still a schema inconsistency: `TradeEntryNTNativeEvent.price` is declared required (`ops/telegram-relay/event_schema.py:159-165`) while the alternate key shape permits NT-native entries without `price` (`329-335`).

## Step-by-Step Method

1. Parsed every substantive claim in the prior audit document, especially lines `11-20`, `22-33`, `35-61`, `63-205`.
2. Cross-checked each claim against the authoritative architecture document and the redesign plan.
3. Verified source paths, function/class names, and current line evidence in NT-V3 and Nautilus_Strategies.
4. Ran targeted non-invasive tests and health checks:
   - `tests/test_schema_migrations_drift.py tests/test_init_file_count.py`: 37 passed, 2 failed.
   - `tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py`: 18 passed, 5 failed.
   - `tests/test_forbid_unknown_fields_coverage.py`: 14 passed.
   - `tests/test_ntv3_cli_gen_template.py tests/test_yaml_from_dataclass.py`: 77 passed.
   - `tests/test_trade_exit_schema_fix.py`: 71 passed.
5. Used `git blame` and `git show` to trace origin commits for high-impact errors.
6. Checked current Docker runtime:
   - `nt-v3-instrument-provider` remains unhealthy with `/bin/sh: 1: curl: not found`.
   - S2/S3/S7/S8 remain unhealthy.
   - S4 is `health: starting`; `/tmp/ralliv1_5m_health` is absent inside the container.
7. Classified each prior claim as supported, partially supported, overstated, corrected, or evidence not found.

## Claim-by-Claim Adjudication

| Prior Audit Claim | Verdict | Evidence | Adversarial Notes |
|---|---|---|---|
| Phase B composition collapse is not implemented | Supported | Plan requires `StrategyBase` + services (`docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:616-620`); current S4 still uses mixin chain (`Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py:112-118` in prior audit); validator enforces mixins (`nui/sdk/strategy_checks.py:120-135`) | This is not a failed migration in code; it is a not-started Phase B.2 migration. Commit `2960392` intentionally added a v1 mixin guard, not composition. |
| Settings singleton is not load-bearing | Supported | Plan requires all callers migrate to Settings (`docs/...:557-561`); `get_settings()` added at `nui/sdk/settings.py:306-318`; `rg get_settings` finds no production call sites outside settings | Origin is staged B1 scaffold. Current real config path is still DSN resolver copies. |
| DSN has "one resolver" but many copies | Supported with nuance | Canonical source comments in `nui/sdk/dsn.py:1-15`; drift test lists deployment copies (`tests/test_dsn_resolver_drift.py:1-15`, `25-32`, `58-61`); sync script explains narrow Docker contexts (`scripts/sync_dsn_resolver.sh:4-19`) | This was designed to solve Docker build-context import constraints. It is overcomplicated but intentional, not accidental duplication. |
| Single-writer remains partially fictional | Supported | Architecture says manager never writes WS-2 (`docs/sys_docs/ARCHITECTURE.md:573-575`); actual writers: `nui/sdk/pg_trade_writer.py:279-290`, `nui/sdk/pg_healer.py:138-153`, `nui/manager/routers/trades.py:364-373`, `nui/manager/routers/admin.py:1121-1131`, `1164-1173` | Strong claim. Architecture is wrong for current code. But Phase A LD-6 allowed temporary tagged exceptions (`docs/...:173-175`); Phase B was supposed to remove them. |
| Single-writer test allows drift | Supported | Test says it does not enforce zero unallowlisted writers (`tests/test_single_writer_live_trades.py:37-49`); expected current writers include manager, trades, SDK writer, healer (`211-233`) | The test is a scaffold, not an end-state gate. Its name overstates enforcement. |
| Manager carve met file-size but left global topology | Supported | Plan wanted 6 routers and <=800 LoC (`docs/...:424-429`); current `manager.py` is 764 lines; routers late-bind globals (`nui/manager/routers/admin.py:39-44`, `trades.py:50-54`) | The plan itself permitted temporary `manager.py` re-exports (`docs/...:426`). The unresolved part is that it never graduated to explicit dependencies. |
| Architecture doc still matches manager topology | Contradicted | Architecture says `manager.py` is `~4 600-line monolith` (`docs/sys_docs/ARCHITECTURE.md:115-117`); current `wc -l` is 764 | Prior audit missed this stale architecture evidence. |
| Migration ledger drift is active | Supported | Test run: `36_nui_commands_status_check.sql` lacks schema_migrations tail; count expected 37 but repo has 38; architecture freezes init at 37 (`docs/sys_docs/ARCHITECTURE.md:153-156`) | Origin commit `e8dc5357` added the post-baseline CHECK file. This violates the Alembic-after-baseline rule. |
| CLI validate/deploy fail | Supported | Test run: 18 passed, 5 failed; validate fails because NS commit `15ccbb2` added `_sl_reg_warn_warmup` and snapshot was not updated | This is a useful guard catching cross-repo drift, not a broken CLI design by itself. Deploy fails because it gates on validate. |
| Legacy `force_exit` NOTIFY path remains | Supported, origin corrected | Plan requires delete of `LISTEN force_exit` branch (`docs/...:446-450`); current bridge still `LISTEN force_exit` and handles it; it also polls `nui_commands` | Removal commit `d8cc442` exists only on branch `chore/a3-t4-remove-dead-pg-listen`, not current HEAD. Current branch later added durable polling in `f51b076`. |
| Strategy healthchecks are failing due ignored overlays | Supported with nuance | `.gitignore` ignores `strategies.d/*.yml`; Docker reports S2/S3/S7/S8 unhealthy and S4 starting; healthchecks expect `/tmp/*_health` files | Overlays are not the only cause. Current containers lack the heartbeat files. For S2/S3/S8 writes are bar-coupled; S4 has a timer path but file is still absent. |
| Instrument-provider is alive but Docker-unhealthy | Supported | Compose healthcheck uses curl (`docker-compose.yml:615-618`); Docker health log says `/bin/sh: 1: curl: not found`; logs show `GET /health 200 OK` and instrument requests | Origin is mTLS healthcheck commit `90446d8`. Tests checked the compose cert command, not image binary availability. |
| Ralli `Price: 0` message fixed | Partially supported | Formatter omits missing/zero price (`ops/telegram-relay/formatter.py:296-317`); bridge sends price from `avg_px_open or last_px` (`Nautilus_Strategies/.../nui_bridge_actor.py:1278-1288`); test passes (`tests/test_trade_exit_schema_fix.py:117-135`) | Fix is working-tree evidence, not committed. `TradeEntryNTNativeEvent.price` still conflicts with alternate schema optionality (`event_schema.py:159-165`, `329-335`). |
| Ralli entry/exit follows system | Partially supported | Decision engine states it reproduces SLBT lines 348-447 (`strategies/S4/.../core/decisions.py:1-8`); entry/exit are centralized in `evaluate_entry` and `evaluate_exit` | Runtime evidence shows entries and exits happen, but exit rejection/restart reconciliation failures remain active. Need one clean live entry-exit cycle after restart to validate fully. |
| Forbid unknown fields coverage works | Supported | Test run: 14 passed; config evidence includes `RalliV1_NTConfig(... forbid_unknown_fields=True)` (`Nautilus_Strategies/.../core/config.py:9`) | This is one of the stronger working fixes. |
| Telegram relay no longer reparses YAML | Supported | `queries.py` says CONFIG_DIR removed and PG metadata only (`ops/telegram-relay/queries.py:46-47`, `510-526`); structural test rejects `_load_strategy_yaml` (`tests/test_telegram_strategy_config_nonsparse.py:142-156`) | Stale dependency/comment remains: `ops/telegram-relay/requirements.txt:3` still says PyYAML is for strategy YAML parsing. |
| Config generator works | Supported | Test run: 77 passed; design supersedes regen-yaml with gen-template; generator tests pass | Prior audit originally said 22/22; the current targeted run covered 77 tests across generator and YAML helper. |
| Phase D pre-start PG reachability connected | Supported with repo-path correction | Runtime strategy runner calls `run_dbv3_startup_gates` and `b0_phase0_pg_health_check` (`Nautilus_Strategies/strategies/run.py:2242-2260`) | Prior audit path omitted the sibling repo context. This is in Nautilus_Strategies, not NT-V3. |
| B+ lifecycle CLI absent | Supported | Plan requires lifecycle verbs (`docs/...:694-710`); current `ntv3` tree has only `new`, `validate`, `deploy`, `gen_template` | Evidence not found for `restart`, `pause`, `resume`, `logs`, `force-exit`, `status`, or `ntv3 dev`. |

## Phase-by-Phase Redesign Audit

| Phase | Intended Goal | Implementation Evidence | Runtime Status | Origin / Why Designed | Verdict |
|---|---|---|---|---|---|
| A1 gates | Loud-fail config/mixin/strategy drift | `tests/test_forbid_unknown_fields_coverage.py` passed 14/14; mixin checks in `nui/sdk/strategy_checks.py:120-135` | Partially working | Designed to freeze unstable v1 strategy contracts before deeper migration | Working for forbid fields; mixin gate currently red due real NS drift |
| A2 DSN/Alembic/orphan | Delete orphan tree, one DSN resolver, ledger | DSN canonical/mirrors in `tests/test_dsn_resolver_drift.py:1-15`; sync script `scripts/sync_dsn_resolver.sh:4-19` | Partially working | Mirrors solve container build-context import boundaries | DSN is controlled duplication; ledger drift is active |
| A3 manager carve | Six routers, manager <=800 LoC | `manager.py` 764 LoC; plan allowed temporary globals (`docs/...:426`) | Partially working | Fastest safe carve without breaking lifespan-assigned state | File-size success, dependency ownership incomplete |
| A3 single-writer | Bridge sole writer via `nui_commands` | Test allowlist documents scaffold (`tests/test_single_writer_live_trades.py:60-78`) | Not final-state working | Designed as staged migration because live write path touches fills/reconciliation/operator repair | Rename/reframe as scaffold or finish migration |
| A3 force_exit removal | Delete dead NOTIFY path | Plan lines `446-450`; current code still has LISTEN and durable polling | Not working | Old direct command bus was retained while new durable bus shipped | Choose one command path or document emergency dual-path with tests |
| A4 sidecar | Avoid Binance storms with shared sidecar | Sidecar serves 200 OK; Docker health fails because no curl | Functionally working, operationally unhealthy | mTLS healthcheck chose curl for simple cert/key handling | Fix image/healthcheck and add image-level test |
| B1 Settings | Load-once immutable settings used by all callers | `nui/sdk/settings.py:306-318`; no production call sites | Not connected | Staged scaffold added before caller migration | Migrate one subsystem or remove/defer |
| B1 CLI | `new/validate/deploy` | CLI files exist; tests currently fail validate/deploy | Partially working | CLI validation is intentionally strict and caught drift | Update snapshot or hide helper from contract |
| B1 config generation | Dataclass/superset template generation | Targeted tests passed 77/77 | Working | Reduces hand-edited YAML drift | Keep |
| B2 composition | StrategyBase + services | Plan lines `616-620`; current validation enforces v1 mixins | Not started | Composition migration was deferred behind B1 | Do not mark complete; create migration branch/gates |
| B+ lifecycle/dev | Full CLI lifecycle + `ntv3 dev` | Plan lines `694-750`; no files found | Not started | Explicitly future ergonomic phase | Mark remaining |
| D safety boot | Fail-closed boot phases | `Nautilus_Strategies/strategies/run.py:2242-2260` | Partially connected | Safety-first boot was reclassified after production deadlock | Phase 0 connected; full phase machine deferred |
| E zero-trade | Remove chronic no-trade causes | NS commit `15ccbb2` added loud REG-V11 warmup | Partially working | Fix made silent no-trade visible | Useful, but broke NT-V3 mixin snapshot |
| F PG hardening | Fix PG audit findings | Migration tests fail | Not working | Hardening exists as audit intent, not fully implemented | Repair migration path first |

## Codebase Co-Dependency Map

| Area | Primary Code | Co-Dependencies | Failure Propagation |
|---|---|---|---|
| Settings vs DSN | `nui/sdk/settings.py`, `nui/sdk/dsn.py` | `nui/manager/dsn.py`, `ops/telegram-relay/dsn.py`, `ops/health-monitor/dsn.py`, `ops/binance-data-updater/scripts/dsn.py`, NS `strategies/shared/dsn.py` | Two canonical-looking systems mean fixes can land in Settings but runtime still uses DSN copies |
| Single-writer | `nui/sdk/pg_trade_writer.py`, `nui/sdk/pg_healer.py`, manager routers, NS bridge | `live_trades`, `nui_commands`, operator reconciliation, tests | Architecture says bridge-only, but operator/SDK/healer still mutate rows; green test can mask unfinished migration |
| Command bus | `nui/manager/commands.py`, NS `nui_bridge_actor.py`, SDK client | `nui_commands`, `pg_notify`, dashboard, telegram relay | `force_exit` can exist in legacy LISTEN and durable queue; correctness depends on claim/idempotency |
| Migration ledger | `postgres/init/*`, `alembic/versions`, `schema_migrations` tests | manager boot assertion, PG audit, Docker init | Post-baseline SQL bypasses Alembic and breaks drift tests/count invariant |
| Strategy health | ignored `strategies.d/*.yml`, strategy heartbeat code, Docker healthchecks | `nui_pg_wiring.py`, bar subscriptions, timers, `/tmp` files | Container health can be red while strategy partially functions, or green depends on market data cadence |
| Sidecar health | `docker-compose.yml`, `ops/instrument_provider/Dockerfile`, sidecar server | cert scripts, compose mounts, tests | Functional sidecar can be marked unhealthy and trigger false operational alarms |
| Ralli entry/exit | `core/decisions.py`, `RalliV1_NT.py`, shared fill handlers, bridge actor | Binance adapter, Telegram relay schema/formatter, order lifecycle mixin | Entry path works; exit rejection/reconciliation can leave venue/cache mismatch and stale notifications |

## Point of Origin and Design Logic

| Error / Drift | Point of Origin | Why It Was Designed That Way | Why It Became a Problem | Remediation |
|---|---|---|---|---|
| v1 mixin gate blocks CLI | NT-V3 commit `2960392` added canonical MRO/signature validation | Freeze fragile inherited strategy surface before composition migration | NS commit `15ccbb2` added `_sl_reg_warn_warmup`, changing public snapshot | Update snapshot intentionally or rename/move helper out of public `_sl_` contract |
| Settings unused | NT-V3 commit `3f87eb8` added cached Settings | Build Phase B.1 primitive before caller migration | Runtime callers still use DSN copies; docs imply more completion than code | Migrate one process at a time or mark Settings as scaffold only |
| DSN mirrors | NT-V3 commit `8dcbae9` canonicalized resolver and sync | Narrow Docker build contexts cannot import one central file | Mirror/sync pattern is not the same as one runtime resolver | Package/mount one resolver module; until then keep drift tests |
| Manager global routers | NT-V3 commit `327c1f3` carved routers | Preserve lifespan-created globals and avoid circular imports during large carve | Routers look separate but depend on hidden `_mgr` state | Introduce app-state dependency container or service modules |
| Single-writer exceptions | NT-V3 commits around `327c1f3` and later allowlisted writers | Avoid high-risk migration of fill/recon/operator repair writes in one step | Architecture was updated to final-state wording while exceptions stayed | Rewrite architecture as bridge-primary with exceptions or finish A3.T2.1-.3 |
| Migration 36 drift | NT-V3 commit `e8dc5357` added `36_nui_commands_status_check.sql` | Lock command status vocabulary for durable queue | Added post-baseline init SQL without Alembic/ledger tail/count update | Convert to Alembic or add canonical ledger tail and update frozen count intentionally |
| Legacy `force_exit` remains | Old LISTEN path from `99f646e7`; deletion commit `d8cc442` never merged; durable poller from `f51b076` | LISTEN gave direct emergency command path; durable queue later solved restart safety | Two buses now coexist with unclear ownership | Delete LISTEN branch after parity or document emergency path + at-most-once tests |
| Instrument-provider unhealthy | Commit `90446d8` mTLS healthcheck | `curl` made client cert/key healthcheck easy in compose | Image never installed curl; tests only inspected compose strings | Install curl or implement Python mTLS healthcheck; add image test |
| Strategy health files missing | Overlay healthchecks rely on `/tmp/*_health` | File heartbeat is simple and side-effect-free | Some strategies write on bars; S4 timer exists but current runtime did not create file | Shared startup write + timer heartbeat; validate health file within container after start |
| Ralli `Price: 0` | Relay schema/formatter treated missing price as zero; bridge omitted useful price | Legacy PG trigger shape had a price, NT-native shape did not | User notifications rendered meaningless `Price: 0` | Commit current formatter/schema/bridge changes; align `TradeEntryNTNativeEvent.price` optionality |
| S4 exit/restart discrepancy | Binance `-4131` rejection followed by restart/reconciliation | Recovery logic tries to classify rejection and retry/fallback safely | Current runtime still shows `DecodeError`, venue/cache discrepancy, inferred adoption | Add restart-after-rejected-exit test and adapter response guard |

## Active Runtime Failures

| Failure | Current Evidence | Root Cause | Previous Fix Attempt | Why It Failed / Gap | Recommended Correction |
|---|---|---|---|---|---|
| `nt-v3-instrument-provider` unhealthy | Docker health log: `/bin/sh: 1: curl: not found`; logs show `GET /health 200 OK` | Compose healthcheck binary missing from image | mTLS healthcheck in commit `90446d8` | Tests checked healthcheck command semantics, not image execution | Replace with Python mTLS healthcheck or install curl; add image smoke |
| S2/S3/S7/S8 unhealthy | `docker ps` reports unhealthy; healthcheck outputs `AssertionError`; health files absent in S2/S7 via `docker exec` | Health files not created/refreshed | Per-strategy heartbeat writes | Bar-coupled and/or timer lifecycle not guaranteed | Write file at startup and via common timer independent of bars |
| S4 health starting/failing | `docker inspect nt-v3-s4-ralli-v1` health `AssertionError`; `/tmp/ralliv1_5m_health` absent | Running S4 has heartbeat code mounted, but current instance did not create file | Dirty S4 heartbeat path at `RalliV1_NT.py:443-452`; shared timer at `nui_pg_wiring.py:409-432` | Restarted runtime shows `universe=0`, reconciliation/adoption events, no health file | Add startup `_heartbeat()` before `init_nui_and_pg`; log timer scheduling; assert file in smoke |
| CLI validate/deploy red | Targeted tests: 5 failures; known mixin snapshot drift | NS method addition not reflected in NT-V3 snapshot | Snapshot gate | Cross-repo change not updated atomically | Update snapshot or make method private to implementation |
| Migration tests red | 37 passed, 2 failed: migration 36 missing ledger, count 38 vs 37 | Post-baseline init SQL bypassed ledger/Alembic | A2 ledger gate exists | Gate caught drift but repo remains red | Alembic migration or canonical ledger tail/count update |
| Ralli exit/reconciliation risk | S4 logs show Binance `DecodeError`, `Execution state could not be reconciled`, venue/cache discrepancy, inferred adoption | Demo Binance malformed JSON and restart with venue position not in cache | P7-I/P7-L recovery commits and dirty hard-floor guard | Recovery exists but has not proven a clean rejected-exit restart cycle | Add adapter guard and restart-after-exit-rejection integration test |
| Ralli `Price: 0` old messages | Tests pass now; current relay source omits missing price | Old runtime emitted missing price as zero | Dirty relay/schema/bridge fix | Not committed and may not be deployed everywhere | Commit, rebuild/restart relay + S4, observe next entry notification |

## Prior Audit Corrections

1. Correct: Phase B composition is not implemented.
2. Correct: Settings is not load-bearing.
3. Correct but incomplete: Single-writer is not current reality; however Phase A intentionally used an allowlist scaffold.
4. Correct: Migration drift is active.
5. Correct: CLI validate/deploy are red.
6. Correct but origin incomplete: `force_exit` removal was attempted on an unmerged branch.
7. Correct but source path nuance: sidecar was renamed to `ops/instrument_provider`; the health bug is missing `curl`, not missing sidecar code.
8. Correct but needs deployment qualifier: Ralli `Price: 0` fix is verified by dirty working tree tests, not committed runtime evidence.
9. Overstated: strategy health is not only "ignored overlay" drift. Current root is absent health files and incomplete lifecycle-independent heartbeat.
10. Missing from prior audit: architecture doc component map is stale after manager carve and migration count drift.

## Remediation Plan

### Immediate Fixes

1. Repair migration drift first because it is an objective red gate:
   - Preferred: convert `postgres/init/36_nui_commands_status_check.sql` to Alembic.
   - Alternative: add canonical `schema_migrations` tail and intentionally update the frozen init count with architecture docs.
2. Fix instrument-provider health:
   - Install `curl` in `ops/instrument_provider/Dockerfile`, or replace compose healthcheck with Python stdlib SSL client using mounted certs.
   - Add an image-level test that executes the actual healthcheck command.
3. Fix CLI validate/deploy:
   - Decide whether `_sl_reg_warn_warmup` is public mixin contract.
   - If yes, update `tests/snapshots/mixin_signatures.json`.
   - If no, move/rename the helper so snapshot remains stable.
4. Commit and deploy the Ralli relay/bridge notification fix:
   - Align `TradeEntryNTNativeEvent.price` optionality with the alternate key shape.
   - Rebuild/restart `telegram-relay` and S4.
   - Watch one real entry notification for absence of `Price: 0`.
5. Make health files lifecycle-independent:
   - For every strategy, write health file once during `on_start` before market subscriptions.
   - Keep timer heartbeat independent of bar arrival.
   - Validate actual container file exists after start.

### Safe Simplifications

1. Reframe or finish single-writer:
   - Short term: architecture says "bridge-primary with tagged exceptions."
   - Long term: migrate `pg_trade_writer`, `pg_healer`, manager orphan/venue repair to `nui_commands`.
2. Replace `_mgr` late-binding with explicit dependencies:
   - Put PG pool, audit logger, SSE registry, Docker client, and strategy services on `app.state`.
   - Router imports should depend on interfaces, not `manager.py` globals.
3. Make Settings either real or remove the illusion:
   - Migrate one service to Settings and delete one DSN mirror.
   - Do not keep both as "canonical" without a migration owner.
4. Delete or document legacy `force_exit`:
   - If durable queue is canonical, remove `LISTEN force_exit`.
   - If emergency NOTIFY remains, add tests proving duplicate command paths cannot double-close.
5. Consolidate health:
   - One shared `health_file_heartbeat(path, max_age)` helper in the strategy shared layer.
   - Overlay validator checks health path matches strategy config/code.

### Tests To Add

1. Docker image healthcheck execution test for instrument-provider.
2. Container-level strategy heartbeat smoke: after start, assert expected `/tmp/*_health` exists.
3. S4 rejected-exit restart test: simulate Binance `-4131`, restart, verify venue/cache adoption and no stuck position.
4. Cross-repo mixin snapshot update workflow test.
5. Single-writer milestone test that fails if allowlist does not shrink by explicit phase.
6. Command bus at-most-once test covering simultaneous LISTEN and `nui_commands` delivery if dual-path is retained.

## Final Assessment

The prior audit is reliable enough to act on, but it should not be treated as a final architecture truth table. Its high-level findings are mostly supported. The adversarial corrections mainly change priority and remediation shape:

- First fix objectively failing gates: migration drift, CLI validate/deploy, instrument-provider health.
- Then fix live operational false negatives: strategy health files and Ralli notification deployment.
- Then simplify architecture honestly: either finish single-writer/composition/Settings, or update docs to describe the real staged state.

The highest-risk black-box areas remain `nui/manager` router/global state, `strategies/shared/nui_bridge_actor.py`, the duplicated DSN/Settings stack, the overlapping command buses, and S4 exit/restart reconciliation.
