# NT-V3 Complexity Redesign Audit Log

Generated: 2026-06-08

Re-audited: 2026-06-09

Primary file: `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`

Creation commit on current ancestry: `8dcbae92e2f9273dcd1253f62818c4dbcdbe8f7e` — `feat: Phase A.1+A.2 redesign closure + ops hardening (25 commits, 223 files) (#5)` — 2026-05-30 22:07:22 +0400.

Note on setup command: `git log --all --follow --diff-filter=A -- "**COMPLEXITY*" "**complexity*" "**redesign*"` fails because `--follow` requires exactly one pathspec. I resolved the exact file path first, then used `git log --follow --diff-filter=A -- docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`.

Full diff artifacts: `/tmp/complexity_full_diffs/<commit>.diff` and `/tmp/complexity_full_diffs/<commit>.stat` for all 37 local commits in `8dcbae92..HEAD`; total diff lines: 27,999.

GitHub/merge verification, refreshed with `git fetch --prune origin` on 2026-06-09:

- `origin/main` contains 36 post-creation commits, ending at `072d846`.
- Local `HEAD` contains 37 post-creation commits; the extra commit is `77408b0`.
- `git branch -r --contains 77408b0` returns no remote-tracking branch, so `77408b0` is local-only evidence until pushed/merged.
- `git rev-list --count --merges 8dcbae92..HEAD` returns `0`; every audited commit is single-parent. PR numbers in commit subjects are GitHub PR references, not merge commits.
- Original-plan external hashes `298b8cf`, `4197a30`, and `9bea785` are not NT-V3 commits in this repository; they are treated as external/unverified-from-this-repo references.

Working-tree rule applied: uncommitted code/docs do not count as `DONE`. This matters for the data-updater host-dir provisioning patch, which is present in the working tree but not yet committed.

## Phase 1 — Commit Chronology Since Creation

| # | Commit | Date | Git form / remote status | Message |
|---|---|---|---|---|
| 1 | `f689de7` | 2026-05-30 22:34:09 +0400 | single-parent; origin/main | fix(p2-23,system): /debug/msgbus must acquire connection from pool first (#27) |
| 2 | `e8dc535` | 2026-05-30 22:34:17 +0400 | single-parent; origin/main | feat(a3-t5-beta): canonicalize on nui_commands; retire legacy commands writes (#18) |
| 3 | `5ce51ff` | 2026-05-30 22:35:59 +0400 | single-parent; origin/main | fix(commands): finding #17 — retarget enqueue_durable_command at nui_commands (#34) |
| 4 | `5ab35fe` | 2026-05-30 22:49:13 +0400 | single-parent; origin/main | feat(a3-t1-7): carve /api/v1/reports/* into routers/reports.py + fix manager.py API mismatch (#35) |
| 5 | `4d768be` | 2026-05-30 22:55:20 +0400 | single-parent; origin/main | feat(a3-t2-3): close operator endpoints via LD-6 tag-and-allowlist (#36) |
| 6 | `b41102b` | 2026-05-30 23:04:09 +0400 | single-parent; origin/main | kpi(d): 2026-06-19 baseline — first-stable-trade snapshot |
| 7 | `7610f8f` | 2026-05-31 07:31:28 +0400 | single-parent; origin/main | fix(a4-t4): route setup-host-dirs.sh through collect_overlay_names |
| 8 | `39c1fc4` | 2026-05-31 08:28:09 +0400 | single-parent; origin/main | feat(a3-t1-7): chunks 2-5 — carve 16 endpoints into 4 routers |
| 9 | `27849d2` | 2026-05-31 08:39:29 +0400 | single-parent; origin/main | refactor(a3-t1-7): extract helpers — manager.py 1469 -> 914 LoC |
| 10 | `e4aaa42` | 2026-05-31 08:43:06 +0400 | single-parent; origin/main | refactor(a3-t1-7): A-7 DONE — manager.py 914 -> 764 LoC |
| 11 | `fdafc36` | 2026-05-31 08:57:25 +0400 | single-parent; origin/main | feat(a4-t2,a-6): instrument-provider sidecar mTLS — infrastructure live |
| 12 | `8a03a17` | 2026-05-31 09:11:57 +0400 | single-parent; origin/main | docs(a-6): mark A-6 DONE — subclass landed in NS PR #11 (4197a30) |
| 13 | `90446d8` | 2026-05-31 13:04:20 +0400 | single-parent; origin/main | fix(a-6): remediate 7 audit findings from 2026-05-31 adversarial review |
| 14 | `dc65495` | 2026-05-31 16:17:19 +0400 | single-parent; origin/main | fix(redis): raise WARN->1.5GiB, CRIT->1.8GiB + audit memo identifying S4/S5 hogs |
| 15 | `5a6bedd` | 2026-05-31 18:08:45 +0400 | single-parent; origin/main | fix(redis): compose env now sets WARN 1.5 GiB / CRIT 1.8 GiB |
| 16 | `2de7fc7` | 2026-06-02 00:52:31 +0400 | single-parent; origin/main | fix(runner): rewrite [fleet-slot] entrypoint messages to operator-readable form |
| 17 | `f5bca7a` | 2026-06-02 19:51:23 +0400 | single-parent; origin/main | chore(ci): unblock migration suite — instrument-provider whitelist + 6 doc README links (#42) |
| 18 | `c825413` | 2026-06-02 19:53:14 +0400 | single-parent; origin/main | docs(a-10): Phase A sign-off digest draft (for operator signature) (#38) |
| 19 | `7c1fb0b` | 2026-06-02 19:53:42 +0400 | single-parent; origin/main | feat(b0): safety-first boot sequence — DESIGN + behavioural test scaffold (#37) |
| 20 | `3f87eb8` | 2026-06-02 19:53:47 +0400 | single-parent; origin/main | feat(b1-t1,docs): Settings singleton + Phase B plain-English README (#39) |
| 21 | `46ed7b4` | 2026-06-02 19:53:51 +0400 | single-parent; origin/main | feat(b1-t2): ntv3 CLI MVP — strategy new + validate/deploy stubs (#41) |
| 22 | `e8227c1` | 2026-06-03 06:47:15 +0400 | single-parent; origin/main | feat(b1-t3): yaml_from_dataclass helper — first ship (#43) |
| 23 | `19e8383` | 2026-06-03 09:46:25 +0400 | single-parent; origin/main | fix(telegram-relay): FORCE_EXIT canonical payload + operator-readable messages + behavioural tests |
| 24 | `fc760e7` | 2026-06-03 13:32:21 +0400 | single-parent; origin/main | fix(kill_switch_daemon): V3 PG-native consec-loss + restore drawdown reachability (#45, #46) (#48) |
| 25 | `25fef92` | 2026-06-03 20:57:51 +0400 | single-parent; origin/main | fix(kill_switch_daemon): per-branch isolation + true delegation test + AST evasion hardening (#49) |
| 26 | `1a28586` | 2026-06-04 06:25:21 +0400 | single-parent; origin/main | docs(phase-d): reclassify B.0 safety-first-boot as Phase D + add 2x2 audit discipline contract (#51) |
| 27 | `ef6b5b7` | 2026-06-04 17:19:41 +0400 | single-parent; origin/main | feat(b1-t4): parity test harness for Phase B.1 mini-acceptance gate (#52) |
| 28 | `1bdd534` | 2026-06-04 21:31:15 +0400 | single-parent; origin/main | fix(kill_switch): PnL units mismatch — daemon false-firing on noise (#53) |
| 29 | `4637300` | 2026-06-05 04:57:02 +0400 | single-parent; origin/main | fix(telegram-relay): widen TRADE_EXIT formatter to accept NT-native + legacy payload shapes (#55) |
| 30 | `57b6d89` | 2026-06-05 14:43:36 +0400 | single-parent; origin/main | fix(P7-D-1): pg_trade_writer symbol normalisation at SDK boundary (#56) |
| 31 | `3f81fda` | 2026-06-07 17:01:59 +0400 | single-parent; origin/main | feat(Phase E.2): persist NautilusUIClient pause flag to PG metadata table (#57) |
| 32 | `2960392` | 2026-06-08 13:03:18 +0400 | single-parent; origin/main | feat(B.1.T2.b): implement `ntv3 strategy validate` + extract 6 authoring checks to nui/sdk (#58) |
| 33 | `977fc61` | 2026-06-08 13:10:26 +0400 | single-parent; origin/main | docs(B.1.T5): STRATEGY_AUTHORING_GUIDE v2 + OPERATOR_GUIDE v2 (#61) |
| 34 | `e702344` | 2026-06-08 13:10:30 +0400 | single-parent; origin/main | feat(B.1.T2.c): implement `ntv3 strategy deploy` (overlay generation + validate gate) (#62) |
| 35 | `39c11c0` | 2026-06-08 13:18:45 +0400 | single-parent; origin/main | feat(B.1.T3): canonical config superset generator + per-strategy YAML lint (#63) |
| 36 | `072d846` | 2026-06-08 13:41:13 +0400 | single-parent; origin/main | fix(demo-coverage): add DemoStrategyConfig to forbid gate + repoint deploy rollback test (#64) |
| 37 | `77408b0` | 2026-06-08 22:38:38 +0400 | single-parent; local-only | fix(data-updater): stop the log-write crash-loop — make file logging best-effort |

## Phase 2 — Per-Commit Diff Analysis

| Commit | Files changed | What changed from the diff | Document section | Status |
|---|---|---|---|---|
| `f689de7` | `nui/manager/routers/system.py` | `/debug/msgbus` now acquires a real pool connection before opening a cursor, preventing the manager endpoint from calling `.cursor()` on the pool object (`nui/manager/routers/system.py:103`, `nui/manager/routers/system.py:110`). | NONE; parallel system fix | EXTERNAL |
| `e8dc535` | `nui/manager/commands.py`; `nui/manager/routers/strategies_2.py`; `nui/sdk/client.py`; `ops/telegram-relay/commands_writer.py`; `postgres/init/36_nui_commands_status_check.sql`; rollback | Canonical command writes move to `nui_commands` and status vocabulary is constrained (`nui/manager/commands.py:231`, `nui/manager/commands.py:304`, `postgres/init/36_nui_commands_status_check.sql:1`). | A3.T2 / command bus | PARTIAL |
| `5ce51ff` | `nui/manager/commands.py`; `tests/test_enqueue_durable_command_nui_commands.py` | `enqueue_durable_command` insert/update paths are retargeted to `nui_commands` and locked by tests (`tests/test_enqueue_durable_command_nui_commands.py:98`, `tests/test_enqueue_durable_command_nui_commands.py:127`). | A3.T2 | COMPLETED |
| `5ab35fe` | `nui/manager/db.py`; `nui/manager/manager.py`; `nui/manager/routers/reports.py`; reports router test | Reports endpoints are carved into `routers/reports.py`, reducing manager coupling (`nui/manager/routers/reports.py:44`, `tests/test_a3_t1_7_reports_router_carve.py:109`). | A3.T1 | COMPLETED |
| `4d768be` | `README.md`; `docs/A3_T2_3_OPERATOR_ENDPOINTS_CLOSURE_2026_05_30.md`; `tests/test_a3_t2_3_operator_marker_lock.py` | Operator write exceptions are explicitly tagged and counted so new operator writer markers require review (`tests/test_a3_t2_3_operator_marker_lock.py:53`, `tests/test_a3_t2_3_operator_marker_lock.py:102`). | A3.T2 / A4.T5 | COMPLETED |
| `b41102b` | `docs/digests/digest_2026_05_30.md` | Adds KPI-D first-stable-trade baseline snapshot as digest evidence. | A1.T8 / KPI dashboard | COMPLETED |
| `7610f8f` | `scripts/setup-host-dirs.sh` | Host-dir provisioning now calls shared overlay discovery instead of duplicating static overlay names (`scripts/setup-host-dirs.sh:76`, `scripts/setup-host-dirs.sh:82`). | W1.T2 / A4.T4 | COMPLETED |
| `39c1fc4` | `manager.py`; `routers/audit.py`; `routers/dashboard.py`; `routers/diagnostics.py`; `routers/risk.py`; tests | Four router slices are extracted and manager includes them (`nui/manager/manager.py:675`, `nui/manager/manager.py:685`, `tests/test_a3_t1_7_chunks_2_5_router_carves.py:108`). | A3.T1 | COMPLETED |
| `27849d2` | helper modules and `manager.py` | Shared manager helpers move into sibling modules, reducing manager.py from 1469 to 914 LoC. | A3.T1 | COMPLETED |
| `e4aaa42` | `manager.py`; `sse_state.py`; router-carve test | SSE state is extracted and manager.py reaches the <=800 LoC target. | A3.T1 | COMPLETED |
| `fdafc36` | compose; A6 doc; sidecar client/server; cert script; template; mTLS tests | Instrument-provider sidecar infrastructure, cert bootstrap, and strategy-template wiring land (`docker-compose.yml:569`, `scripts/init-sidecar-certs.sh:63`, `tests/test_a6_sidecar_mtls.py:159`). | A4.T2 | COMPLETED |
| `8a03a17` | `docs/A6_SIDECAR_INTEGRATION_2026_05_31.md` | A6 sidecar document is updated to mark external NS subclass integration done (`docs/A6_SIDECAR_INTEGRATION_2026_05_31.md:75`). | A4.T2 | COMPLETED |
| `90446d8` | compose; instrument provider package rename/readme; sidecar client/server; certs; tests | Seven A6 audit findings are remediated with canonical package path, README, tests, and sidecar hardening (`ops/instrument_provider/server.py:145`, `tests/test_a6_audit_remediation.py:41`). | A4.T2 | COMPLETED |
| `dc65495` | `docs/REDIS_MEMORY_AUDIT_2026_05_31.md`; `ops/health-monitor/health_monitor.py` | Redis memory thresholds are raised in health monitor and the memory root cause is documented (`ops/health-monitor/health_monitor.py:131`, `docs/REDIS_MEMORY_AUDIT_2026_05_31.md:34`). | External capacity hardening | EXTERNAL |
| `5a6bedd` | `docker-compose.yml` | Compose env now supplies the raised Redis WARN/CRIT thresholds (`docker-compose.yml:667`). | External capacity hardening | EXTERNAL |
| `2de7fc7` | `runner/wait_fleet_slot.py` | Fleet-startup throttle messages are rewritten as operator-readable status/failure text (`runner/wait_fleet_slot.py:58`, `runner/wait_fleet_slot.py:243`). | External operator-message style | EXTERNAL |
| `f5bca7a` | `README.md`; `tests/test_s1_strategy_plugin_layout.py` | CI/docs are adjusted so migration suite is not blocked by instrument-provider and README link expectations. | A4.T2 support / external CI | EXTERNAL |
| `c825413` | `docs/digests/digest_2026_06_01_phase_A_done.md` | Phase A sign-off digest draft is added, including scorecard and open operator-gated items (`docs/digests/digest_2026_06_01_phase_A_done.md:32`, `docs/digests/digest_2026_06_01_phase_A_done.md:45`). | Phase A acceptance | PARTIAL |
| `7c1fb0b` | `docs/B0_SAFETY_FIRST_BOOT_DESIGN.md`; `tests/test_b0_safety_first_boot.py` | Safety-first boot design and static behavioural scaffold are added (`docs/B0_SAFETY_FIRST_BOOT_DESIGN.md:1`, `tests/test_b0_safety_first_boot.py:1`). | Phase D predecessor | PARTIAL |
| `3f87eb8` | `docs/PHASE_B_README.md`; `nui/sdk/settings.py`; settings tests | Settings singleton lands with Phase B README context (`nui/sdk/settings.py:96`, `nui/sdk/settings.py:307`, `tests/test_sdk_settings.py:1`). | B1.T1 | COMPLETED |
| `46ed7b4` | `ntv3` package/CLI; strategy new/validate/deploy stubs; CLI tests | Typer CLI skeleton and `strategy new` path land (`ntv3/strategy/new.py:53`, `tests/test_ntv3_cli.py:81`). | B1.T2 | PARTIAL |
| `e8227c1` | `nui/sdk/yaml_from_dataclass.py`; YAML tests | First YAML-from-dataclass helper lands (`nui/sdk/yaml_from_dataclass.py:28`, `tests/test_yaml_from_dataclass.py:1`). | B1.T3 | PARTIAL |
| `19e8383` | relay bot/commands/daemon; force-exit tests | Kill-switch fan-out now sends canonical `FORCE_EXIT {"tradeid":"all"}` and logs operator-readable fan-out messages (`ops/telegram-relay/kill_switch_daemon.py:199`, `ops/telegram-relay/kill_switch_daemon.py:217`). | External command safety | EXTERNAL |
| `fc760e7` | kill-switch daemon; PG live trades; queries; tests | V3 PG-native consecutive-loss checks replace removed V2 SQLite paths and restore drawdown reachability (`ops/telegram-relay/kill_switch_daemon.py:318`, `ops/telegram-relay/pg_live_trades.py:185`). | External kill-switch hardening | EXTERNAL |
| `25fef92` | kill-switch daemon; tests | Kill-switch threshold branches are isolated so one branch failure cannot skip the rest (`ops/telegram-relay/kill_switch_daemon.py:285`, `ops/telegram-relay/kill_switch_daemon.py:328`). | External kill-switch hardening | EXTERNAL |
| `1a28586` | `CLAUDE.md`; B0 design; complexity plan; Phase B README; digest | B.0 is reclassified as Phase D and 2x2 audit discipline is made explicit (`docs/B0_SAFETY_FIRST_BOOT_DESIGN.md:343`, current plan §7). | Phase D | PARTIAL |
| `ef6b5b7` | migration harness/readme/catalog/tests | Phase B.1 parity harness, synthetic catalog, and template tests land (`tests/migration/_parity_harness.py:155`, `tests/migration/test_demo_strategy_parity.py:51`, `tests/migration/README.md:1`). | B1.T4 | COMPLETED |
| `1bdd534` | relay bot/schema/daemon/PG live trades; PnL tests | Daily-loss math is corrected to fractional-return units so small losses no longer false-fire the kill switch (`ops/telegram-relay/pg_live_trades.py:185`, `ops/telegram-relay/pg_live_trades.py:196`). | External kill-switch hardening | EXTERNAL |
| `4637300` | relay schema/formatter; trade-exit tests | TRADE_EXIT formatter accepts both legacy and NT-native close payloads (`ops/telegram-relay/event_schema.py:159`, `ops/telegram-relay/event_schema.py:184`). | External relay formatting | EXTERNAL |
| `57b6d89` | `nui/sdk/pg_trade_writer.py`; tests | Symbol normalization is enforced at the PG writer SDK boundary (`nui/sdk/pg_trade_writer.py:69`, `tests/test_pg_trade_writer.py:284`). | External P7-D / trade writer | EXTERNAL |
| `3f81fda` | `nui/sdk/client.py`; pause persistence tests | Pause/resume state is persisted in PG metadata and reloaded by the client (`nui/sdk/client.py:490`, `nui/sdk/client.py:716`, `tests/test_sdk_pause_persistence.py:113`). | Phase E.2 | COMPLETED |
| `2960392` | validate CLI; SDK strategy checks; authoring gate tests | `ntv3 strategy validate` becomes real and reuses six SDK authoring checks (`ntv3/strategy/validate.py:85`, `nui/sdk/strategy_checks.py`, `tests/test_ntv3_cli_validate.py:17`). | B1.T2 | COMPLETED |
| `977fc61` | README; author/operator guides | Authoring and operator guides v2 are added (`docs/STRATEGY_AUTHORING_GUIDE.md:1`, `docs/STRATEGY_AUTHORING_GUIDE.md:95`, `docs/OPERATOR_GUIDE.md:41`). | B1.T5 | COMPLETED |
| `e702344` | deploy CLI; template; deploy tests | `ntv3 strategy deploy` generates overlays, runs validation, and adds rollback tests (`ntv3/strategy/deploy.py:110`, `tests/test_ntv3_cli_deploy.py:84`). | B1.T2 | COMPLETED |
| `39c11c0` | README; config design; gen-template CLI; superset generator; tests | Canonical config superset generator and per-strategy YAML lint land (`nui/sdk/config_superset.py:311`, `ntv3/strategy/gen_template.py:48`, `docs/CANONICAL_CONFIG_SUPERSET_DESIGN.md:1`). | B1.T3 | COMPLETED |
| `072d846` | forbid coverage test; deploy test | Demo config is included in forbid-unknown-fields coverage and rollback test is repointed (`tests/test_forbid_unknown_fields_coverage.py:95`). | B1 support / A1.T7 support | EXTERNAL |
| `77408b0` | data-updater refresh loop | Data-updater file logging becomes best-effort so `tee` permission failure cannot crash-loop the container (`ops/binance-data-updater/scripts/binance_data_refresh_loop.sh:36`, `ops/binance-data-updater/scripts/binance_data_refresh_loop.sh:49`). This commit is local-only after refreshing `origin`; it is evidence for the branch, not for GitHub `origin/main`. | W1.T2/FM-14 follow-up | PARTIAL |

## Phase 3 — Document vs Evidence Summary

The updated plan file contains the full item-by-item reconciliation table in the 2026-06-08 read-first section. Key findings:

- A1/A2 foundation gates are mostly `DONE`, but A2.T3 is `PARTIAL` because later PostgreSQL audit evidence shows migration 36 ledger drift (`postgres/audits/PG_AUDIT_01_2026-06-07.md:271`).
- A3.T1 manager carve is `DONE` through commits `5ab35fe`, `39c1fc4`, `27849d2`, and `e4aaa42`.
- A3.T2 is `PARTIAL`: command-bus canonicalization and operator allowlists landed, but later PostgreSQL audit identifies remaining `nui_commands` TOCTOU/index/retention work.
- A3.T3 is `PARTIAL`: the CI gate exists (`tests/test_no_silent_import_error.py:56`), but it explicitly does not enforce the original `<=5` target (`tests/test_no_silent_import_error.py:13`).
- A4.T3 is `REMAINING`: no `op_id` column/unique index exists in `postgres/init/27_manager_tables.sql:60` or `postgres/init/36_nui_commands_status_check.sql:1`; runbook text still says "When A4.T3 ships" at `docs/OPS_RUNBOOK_v2.md:355`.
- B.1 is effectively `DONE`: Settings, CLI new/validate/deploy, YAML generation, parity scaffold, and guides all have committed evidence.
- B.2/B.3/B+ remain `REMAINING`: no strategy migration or lifecycle-helper/dev CLI commits were found in `8dcbae92..HEAD`.
- Phase D is `PARTIAL`: design and reclassification are committed; rewrite and per-strategy migrations remain deferred.
- Phase E is `PARTIAL`: E.2 is committed; E.1/E.3/E.4/E.5 remain open.
- Phase F is `REMAINING`: the PostgreSQL audit exists in the working tree, but implementation commits were not found.

## Phase 4 — Updated Document Output

Updated in place:

- `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`

Additions made:

- 2026-06-08 read-first audit reconciliation table with status/evidence for every major plan item.
- §19 `Undocumented Changes (Discovered in Audit)` covering external/parallel commits and other documents.
- §20 `Remaining Work (Consolidated)` with deduplicated partial/remaining items.

## Discrepancies / UNCERTAIN Items

1. `--follow` setup command discrepancy: the exact user command cannot run with multiple pathspecs; the equivalent exact-path follow was used.
2. Data-updater host-dir fix: working tree contains the correct provisioning test and docs, but only best-effort logging is committed, and that commit (`77408b0`) is local-only after refreshing `origin`. Status stays `PARTIAL`.
3. A4.T3 `op_id UNIQUE`: original plan claims it as an A4 item, but current committed code lacks `op_id`; status is `REMAINING`.
4. A2.T3 ledger: creation-era evidence exists, but later PG audit identifies migration 36 ledger drift; status is `PARTIAL`.
5. Phase F audit file is uncommitted in this worktree. It is included as user-requested external/parallel context but does not count as implemented work.
6. Automated `file:line` validation found stale or sample-only citations in the original plan body: missing paths `ops/telegram-relay/commands.py:240`, `strategies/shared/MIXIN_ORDER.md:94`, `sys_docs/ARCHITECTURE.md:550`, `strategies/shared/nui_bridge_actor.py:1112`, `strategies/S12/.../strategy_config.yaml:8`, `strategies/S99_NewStrategy/core/strategy.py:12`; and stale line `nui/manager/manager.py:2852` after the manager carve reduced the file to 764 lines. These are not used as `DONE` evidence in the 2026-06-08/09 audit tables.
7. Commit reference validation found three external hashes in original plan prose that are not NT-V3 commits in this repository: `298b8cf`, `4197a30`, and `9bea785`. Treat them as external Nautilus_Strategies/context references unless separately verified in that repository.
