# NT-V3 Full System Complexity Audit - 2026-06-10

Audit mode: read-only source/runtime audit. No source code was modified.

Primary repos:
- `/home/neelesh/NT-V3`
- `/home/neelesh/Nautilus_Strategies`

Primary runtime evidence:
- `docker ps` on 2026-06-10
- `docker inspect` healthchecks on 2026-06-10
- `docker logs` for `nt-v3-s4-ralli-v1`, `nt-v3-health-monitor`, `nt-v3-instrument-provider`
- Targeted pytest suites listed in section 8

## 1. Executive Summary

Direct answer: the complexity redesign made some parts of NT-V3 clearer, but the full redesign has not made the system simpler end-to-end. Phase A produced real improvements: schema/config gates, manager file-size reduction, DSN resolver mirrors, sidecar-backed instrument loading, command queue movement, and formatter fixes. Phase B and later work then added new surfaces without migrating the runtime strategies onto the intended composition architecture. The result is a mixed system: better tests and some better operational gates, but still many wrappers, stale docs, duplicate command/data writers, no-op config toggles, and runtime uncertainty.

Top confirmed working areas:

| Area | Evidence | Runtime Status | Supports Redesign Intent? |
|---|---|---|---|
| Core platform containers | `docker ps`: manager, postgres, redis, cdc-translator, telegram-relay, health-monitor, data-updater are healthy | Working | Yes |
| Forbid-unknown-fields gate | `/home/neelesh/NT-V3/tests/test_forbid_unknown_fields_coverage.py`; current run: `14 passed` | Working | Yes |
| Trade-exit formatter no longer prints `Price: 0` for NT-native entry payloads | `/home/neelesh/NT-V3/tests/test_trade_exit_schema_fix.py:118-135`; current run: `71 passed` | Working | Yes |
| Manager monolith reduction | `/home/neelesh/NT-V3/nui/manager/manager.py` is 764 LoC; routers included at lines 651-747 | Working but still coupled | Partially |
| Instrument sidecar serves traffic | `/home/neelesh/NT-V3/docker-compose.yml:587-618`; logs show `GET /health 200 OK` and `GET /instruments ... 200 OK` | Functionally working | Yes, but health false-negative |
| CDC/Redis observability | Health-monitor logs show `streams=10 lag=0` repeatedly and `cdc.fail healthy` | Working | Yes |
| Settings singleton exists | `/home/neelesh/NT-V3/nui/sdk/settings.py:96-118`, `307-318` | Exists | Partially; not load-bearing everywhere |
| `ntv3` CLI files exist | Commit `2960392`, `e702344`; `/home/neelesh/NT-V3/ntv3/strategy/validate.py`, `deploy.py` | Exists but currently red | Partially |
| Sidecar-backed strategy provider is used | S4 logs: `SidecarBackedFuturesInstrumentProvider`, loaded 780 symbols from sidecar | Working path | Yes |
| S1/S5/S6/S11 containers are healthy | `docker ps` on 2026-06-10 | Working at container health level | Yes, with caveat that logic correctness is not proven by health alone |

Top confirmed broken or incomplete areas:

| Issue | Evidence | Impact |
|---|---|---|
| Five strategy containers unhealthy | `docker inspect` on `nt-v3-s2-zvwap-strategy`, `nt-v3-s3-machete-v8b`, `nt-v3-s4-ralli-v1`, `nt-v3-s7-visiondonchand`, `nt-v3-s8-elliotv5ho-5m`: each healthcheck fails with `AssertionError` on missing/stale `/tmp/*_health` | Live monitoring ambiguity across S2/S3/S4/S7/S8 |
| Instrument-provider unhealthy while serving traffic | `/home/neelesh/NT-V3/docker-compose.yml:614-618` uses `curl`; `docker inspect` health log: `/bin/sh: 1: curl: not found`; service logs still return HTTP 200 | False-negative platform health |
| Migration ledger drift | Current test run: `/home/neelesh/NT-V3/tests/test_schema_migrations_drift.py` and `test_init_file_count.py`: 2 failed, 37 passed; failure says `36_nui_commands_status_check.sql` missing ledger tail and `postgres/init` has 38 files expected 37 | DB bootstrap/Alembic discipline broken |
| CLI validate/deploy red | Current run of `tests/test_ntv3_cli_validate.py` and `tests/test_ntv3_cli_deploy.py`: 5 failed, 18 passed | Phase B CLI not currently reliable |
| CLI validate root cause | `python -m ntv3 strategy validate s2-zvwap-strategy`: `ADDED strategies.shared.sl_gate_mixin:SLGateMixin::_sl_reg_warn_warmup(...)` | NT-V3 snapshot not synced after NS commit `15ccbb2` |
| Phase B composition not implemented | Plan requires `nautilus_sdk/services/*` at `/home/neelesh/NT-V3/docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:616-622`; `find /home/neelesh/NT-V3/nautilus_sdk` returns no files | Runtime strategies still use mixins |
| Single-writer target incomplete | Plan target at `/home/neelesh/NT-V3/docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:432-438`; live writers still in `pg_trade_writer.py:279-290`, `pg_healer.py:148-153`, `routers/trades.py:364-380`, `routers/admin.py:1121-1131`, `1164-1173` | Data ownership still split |
| Architecture doc stale | Architecture says manager is `~4 600-line monolith` at `/home/neelesh/NT-V3/docs/sys_docs/ARCHITECTURE.md:113-117`; real file is 764 LoC and 11 routers | Docs contradict code |
| Ralli S4 execution state failed to reconcile | S4 logs: `Cannot reconcile execution state DecodeError(JSON is malformed...)`, then `Execution state could not be reconciled`; later venue position discrepancy `cached_qty=0`, `venue_qty=578` | High trading-state risk |
| S4 health file absent while process running | `docker exec nt-v3-s4-ralli-v1`: `ls: cannot access '/tmp/ralliv1_5m_health': No such file or directory`; same container logs show `TradingNode: RUNNING` | Health status and runtime activity diverge |

Top over-engineered or black-box-like areas:

| Area | Evidence | Why It Matters |
|---|---|---|
| Universal runner | `/home/neelesh/Nautilus_Strategies/strategies/run.py` is 2370 LoC; injects config at `858-909`, wraps strategy class at `1554-1588`, builds TradingNode at `1601-1888`, runs many gates at `2242-2328` | Central black-box startup path around Nautilus |
| Bridge actor | `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` is 5826 LoC | Too much command, PG, reconciliation, heartbeat, price, and fallback behavior in one class |
| Manager router carve | `/home/neelesh/NT-V3/nui/manager/manager.py:224-227` keeps late-binding globals; routers included at `651-747` | File-size improved, coupling remains |
| DSN resolver mirrors | `/home/neelesh/NT-V3/nui/sdk/dsn.py:1-13` says one source plus mirrors; copies exist in manager, telegram-relay, health-monitor, data-updater | Better than ad hoc env reads, but still copied code |
| Settings + DSN overlap | Settings at `settings.py:96-118`, `307-318`; DSN resolver still direct in many services, e.g. `/home/neelesh/NT-V3/nui/manager/dsn.py:95`, `/home/neelesh/NT-V3/ops/telegram-relay/dsn.py:95` | Phase B claim "Settings load-bearing" not true system-wide |
| Per-strategy health files | S1 `VisionDonchianV1_2_NT.py:53-61`; S2 `ZvwapStrategy_NT.py:81,399`; S4 `RalliV1_NT.py:75-80,883`; S11 `Newstrategy4dcaCTL_NT.py:50-61` | Multiple local heartbeat implementations with inconsistent liveness semantics |
| Canonical config toggles that are no-op | S1 config `s1_vd_v12_config.yaml:193-203`; S6 `at_v11_ho_nt_config.yaml:138-158`; S11 `ns4dca_ctl_nt_config.yaml:304-329` | UI/operator config can imply control that does not exist |
| Single-writer allowlist test | `/home/neelesh/NT-V3/tests/test_single_writer_live_trades.py:37-49`, `211-238` intentionally locks current non-bridge writers | Prevents new drift, but also blesses current drift |
| Command transition layers | `nui_commands` path in NT-V3 plus legacy/branch `force_exit` removal not on current NS HEAD; branch evidence: NS `chore/a3-t4-remove-dead-pg-listen` at `d8cc442`, current branch `fix-reg-v11-silent-no-trade` at `15ccbb2` | Parallel command implementations remain a risk |
| Shared fill/finalize stack | `fill_handlers.handle_entry_fill` used by S2/S3/S4/S5/S6/S8/S11; `entry_finalize.py` has multi-slice state machine at lines `198-353` | Fixes real bugs, but adds cross-strategy hidden behavior |

Areas requiring immediate tests:
- Strategy heartbeat/liveness must prove bar receipt, NT lifecycle, bridge heartbeat, and execution connectivity separately. Current `/tmp/*_health` file checks do not tell which layer failed.
- S4 Ralli must have a regression test for malformed Binance `query_user_trades` response during startup reconciliation and for venue-position adoption while health remains unhealthy.
- NT-V3 CLI validate/deploy must pin NS mixin-signature snapshot updates to NS commits, or the CLI will fail whenever strategy repo moves first.
- Migration ledger drift must be fixed before any schema work.
- Instrument-provider image healthcheck must be validated against the built image, not just compose command text.

## 2. Full NT-V3 System Map

| Area | Entry Point | Main Files | Main Classes/Functions | Runtime Status | Evidence |
|---|---|---|---|---|---|
| Platform startup | `/home/neelesh/NT-V3/scripts/start.sh` via compose overlays | `/home/neelesh/NT-V3/docker-compose.yml` | Compose services and `strategies.d/*.yml` overlays | Working platform, partial strategies | Compose says strategies are operator overlays at `docker-compose.yml:1-8`; health-monitor auto-discovers labels at `664-666` |
| Strategy runner | `python /app/strategies/run.py --config ... --demo/--live` | `/home/neelesh/Nautilus_Strategies/strategies/run.py` | `_build_strategy_config_dict`, `install_supervisor_wrapper`, `build_trading_node`, `main` | Runtime path used by strategy containers | `run.py:858-909`, `1554-1588`, `1601-1888`, `2111-2335` |
| Nautilus TradingNode | Runner builds node | `/home/neelesh/Nautilus_Strategies/strategies/run.py` | `TradingNode(config=node_config)` | Working but wrapped | `run.py:1881-1888` |
| Strategy loading | `ImportableStrategyConfig` | Strategy files under S1/S2/S3/S4/S5/S6/S7/S8/S11 | `*NTStrategy`, config classes | Present; 5 unhealthy | Strategy class/mixin evidence in section 3 |
| Indicator path | Strategy-local + shared helpers | e.g. S4 `core/indicators.py`, shared `custom_indicators.py`, S6 inline indicator classes | Per-strategy signal code | Mixed | S6 inline signal stack `AdaptiveTrendV11_NT.py:441-1642`; S4 fixed by commits `fe9afb8` |
| Entry/fill path | NT events to strategy `on_order_filled` | Strategy files + `strategies/shared/fill_handlers.py`, `entry_finalize.py` | `handle_entry_fill`, `finalize_entry` | Working for migrated shared path; complex | S4 `RalliV1_NT.py:482-487`; S6 `AdaptiveTrendV11_NT.py:2196-2211`; S11 `Newstrategy4dcaCTL_NT.py:1375-1381` |
| Exit path | Strategy logic + reduce-only/fallback handlers | S4/S5 local exit logic + shared handlers | `_close_position`, reduce-only retry/fallback | S4 risky | S4 code `RalliV1_NT.py:523-737`; tests in `test_p7_l_exit_rejection.py` |
| Risk path | Nautilus RiskEngine + shared risk mixins | `daily_pnl_kill_mixin.py`, `risk_state.py`, runner circuit binding | Daily PnL, SL gate, hard floor | Mixed | S6/S1/S11 comments say mixins dormant in places; configs contain NO-OP thresholds |
| Position/PnL path | NT cache, bridge, PG `live_trades`, CDC canonical | `nui_bridge_actor.py`, `pg_trade_writer.py`, `pg_healer.py`, manager routers | Multiple writers/readers | Partially working, duplicated | Single-writer evidence in section 5 |
| Health/status path | Docker healthcheck + health-monitor + `/tmp/*_health` | `strategies.d/*.yml`, strategy health writes, `ops/health-monitor/health_monitor.py` | Per-container file checks | Broken for S2/S3/S4/S7/S8; sidecar false-negative | Docker inspect evidence in section 8 |
| Logging path | Docker logs + strategy logs + relay formatting | Runner, strategies, telegram-relay | Formatter, logs | Mixed | S4 logs prove reconciliation failure; trade formatter tests pass |
| UI/API path | FastAPI manager | `/home/neelesh/NT-V3/nui/manager/manager.py`, routers | REST/SSE routers | Working with coupling | Router registration `manager.py:651-747` |
| Config loading | YAML + runner injection + dataclasses | Strategy config YAMLs, `run.py`, `nui/sdk/config_superset.py`, `yaml_from_dataclass.py` | Config dataclass + YAML overlay | Partially working | CLI validate red; no-op config evidence in section 3 |
| Docker/container path | Compose + overlays | `docker-compose.yml`, `strategies.d/*.yml` | Platform + strategy services | Mixed | Current `docker ps`: platform healthy, 5 strategies unhealthy |

## 3. Strategy-by-Strategy Audit

| Strategy | File | Runtime Status | Shared Dependencies | Issues | Over-Engineering | Blast Radius | Verdict |
|---|---|---|---|---|---|---|---|
| S1 VisionDonchian V1.2 | `/home/neelesh/Nautilus_Strategies/strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1_2_NT.py` | Container healthy (`nt-v3-s1-vd-v12-bidir`) | Mixins at `301-305`; class MRO at `468-472`; health file at `53-61` | Config says many canonical toggles are NO-OP at `s1_vd_v12_config.yaml:193-203` | Large strategy with inline gate logic plus dormant mixins | S1 only, UI gate display | Working but config surface is misleading |
| S2 Zvwap | `/home/neelesh/Nautilus_Strategies/strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py` | Unhealthy | Mixins `72-77`; class MRO `316-320`; `init_nui_and_pg` at `359` and `722`; health write `399` | Docker healthcheck asserts `/tmp/zvwap_5m_health`; current inspect shows AssertionError. Config disables REG-V11 at `strategy_config.yaml:92`; G-VWAP unwired at `99` | Shared mixin chain plus local heartbeat | S2, CLI validate alias, dashboard health | Partially working/unhealthy |
| S3 Machete | `/home/neelesh/Nautilus_Strategies/strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py` | Unhealthy | Mixins `50-55`; MRO `293-297`; health write `430` | Docker healthcheck asserts `/tmp/machete_15m_health`; inspect shows AssertionError. REG-V11 disabled at `strategy_config.yaml:79`; G-VWAP unwired at `86` | Same retrofit pattern as S2/S8 | S3 dashboard/health | Partially working/unhealthy |
| S4 RalliV1 | `/home/neelesh/Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py` | Unhealthy and trading-state risky | Mixins `41-57`; MRO `112-116`; shared fill handler `482-487`; health file `75-80`, `883` | S4 logs: malformed JSON in Binance user-trades response, execution state not reconciled, then venue position `578` adopted from flat cache; `/tmp/ralliv1_5m_health` absent | Many fallback layers: reduce-only retry, `_close_position` fallback, reconciliation fallback `1269+`, pending state | S4 live position/execution, UI/PnL/health | Highest risk strategy |
| S5 Elliot 30m | `/home/neelesh/Nautilus_Strategies/strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py` | Container healthy | Mixins `49-59`; MRO `175-179`; heartbeat callback `438-515`; fill handler `686-693` | Config dry_run true at `strategy_config.yaml:64`, G7/GVWAP unwired `123-129`, UPNL off `154` | Complex but better modularized with core files | S5 only, shared fill path | Working at health level; needs behavior validation |
| S6 AdaptiveTrend | `/home/neelesh/Nautilus_Strategies/strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py` | Container healthy | Mixins `229-234`; MRO `1799-1803`; fill path `2196-2211`; health file `38-49` | B0 safety boot was applied then reverted by NS commits `9826fc1` and `9db9be8`. Config says all canonical toggles are NO-OP at `at_v11_ho_nt_config.yaml:138-158` | Very large inline signal stack `441-1642` plus mixins | S6, Phase B migration target | Working but not simplified |
| S7 VisionDonchianChand | `/home/neelesh/Nautilus_Strategies/strategies/S7/S7_VisionDonchianChand_Binance/VisionDonchianChand_NT.py` | Unhealthy | Mixins `344-347`; MRO `487-491`; health file `74-82`; event heartbeat `2224` | Docker healthcheck asserts `/tmp/vdc_chand_1h_health`; inspect shows AssertionError. REG-V11 disabled at `strategy_config.yaml:99` | Inline Donchian/Chand logic plus retrofitted mixins | S7 dashboard/health | Partially working/unhealthy |
| S8 Elliot 5m | `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py` | Unhealthy | Mixins `63-68`; MRO `203-207`; health write `300-301`; fill handler `474-479` | Docker healthcheck asserts `/tmp/elliotv5ho_5m_health`; inspect shows AssertionError. REG-V11 disabled at `strategy_config.yaml:93`; G-VWAP unwired at `100` | Same retrofit pattern as S2/S3 | S8 dashboard/health | Partially working/unhealthy |
| S11 NS4DCA | `/home/neelesh/Nautilus_Strategies/strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py` | Container healthy | Mixins `115-119`; MRO `344-348`; health file `50-61`; fill handler `1375-1381` | Config says some toggles are wired but many below are unwired/no-op at `ns4dca_ctl_nt_config.yaml:304-329` | Large strategy with shared entry-finalization and local universe rules | S11, shared fill path | Working at health level; needs simplification |

## 4. Architecture Documentation vs Real Code Audit

| Architecture Requirement | Document Source | Real Code Evidence | Runtime Match | Complexity Problem | Verdict |
|---|---|---|---|---|---|
| Manager is operations dashboard, not trading engine | `/home/neelesh/NT-V3/docs/sys_docs/ARCHITECTURE.md:38-43`, `101-104` | Strategies run through `/home/neelesh/Nautilus_Strategies/strategies/run.py`; TradingNode built at `run.py:1881` | Match | None | Valid and working |
| Strategy bridge writes WS-2, CDC writes WS-3 | `ARCHITECTURE.md:63-104` | Bridge actor exists at `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`; CDC container healthy; health-monitor logs show 10 streams lag mostly 0 | Match | Bridge actor is 5826 LoC black box | Valid but over-engineered |
| Strategy containers are not in base compose | `ARCHITECTURE.md:177-179`; `docker-compose.yml:1-8` | Overlays exist in `/home/neelesh/NT-V3/strategies.d/*.yml` and are ignored/untracked by design | Match | Exact runtime strategy wiring is outside committed base compose | Valid but operationally opaque |
| Manager file layout | `ARCHITECTURE.md:113-117` says `manager.py` is `~4 600-line monolith` | `wc -l` shows `manager.py` is 764 LoC; routers at `manager.py:651-747` | Contradicted | Stale architecture doc | Should be rewritten |
| PostgreSQL init files frozen post-baseline | `ARCHITECTURE.md:153-156` | Current test says `postgres/init` has 38 files expected 37; file `36_nui_commands_status_check.sql` missing ledger tail | Contradicted | Migration discipline drift | Fix immediately |
| Bridge as sole `live_trades` writer target | Redesign plan `/home/neelesh/NT-V3/docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:432-438` | Non-bridge writers still present in `pg_trade_writer.py`, `pg_healer.py`, manager routers | No | Allowlist locks drift | Valid goal, incomplete |
| Phase B composed service architecture | Plan `COMPLEXITY_REDESIGN_PLAN...md:616-622`, acceptance `659-667` | No `/home/neelesh/NT-V3/nautilus_sdk` tree; all live strategies still import mixins | No | Documents describe future architecture as if phases are underway | Not implemented |
| `Settings` singleton load-bearing | Plan `COMPLEXITY_REDESIGN_PLAN...md:557-561`, `583-589` | Settings exists, but DSN resolver mirrors are still used directly in manager/ops copies | Partial | Settings plus DSN mirrors overlap | Valid but incomplete |
| Full CLI lifecycle | Plan `COMPLEXITY_REDESIGN_PLAN...md:694-708` | Only `new/validate/deploy/gen-template` present; lifecycle verbs not found | No | Partial CLI surface | Remaining |

## 5. Complexity Redesign Phases Audit

| Phase | Goal | Commit(s) | Files Changed | Actual Result | Complexity Change | Runtime Status | Verdict |
|---|---|---|---|---|---|---|---|
| W1/A1 gates | Stop typo/config/mixin drift | `8dcbae9`, `072d846` | Tests under `/home/neelesh/NT-V3/tests` | Forbid gate green; mixin snapshot caught real NS drift | Reduced hidden errors | Working | Keep |
| A2 orphan/DSN/Alembic | Delete orphan imports; canonical DSN; migration ledger | `8dcbae9` | `nui/sdk/dsn.py`, mirrors, migration tests | DSN mirrors work; migration ledger now red | Mixed | Partially working | Fix ledger |
| A3.T1 manager carve | Reduce monolith to routers | `5ab35fe`, `39c1fc4`, `27849d2`, `e4aaa42` | `manager.py`, routers | File reduced to 764 LoC | Reduced size, kept late-binding globals | Working but coupled | Keep and simplify late binding |
| A3.T2 single-writer | Bridge writes `live_trades`; others enqueue commands | `4d768be`, `e8dc535`, `5ce51ff` | Commands, routers, tests | Current test allowlists current writers | Increased clarity in tests, not architecture | Partial | Continue or revise |
| A3.T3 import fallback sweep | Reduce silent import fallbacks to <=5 | `327c1f3`, `8dcbae9` | safe-import tests | Gate exists but plan itself says reduction target unverified | Partial | Unknown | Re-audit count |
| A3.T4 remove dead `force_exit` LISTEN | Delete stale `pg_notify('force_exit')` | NT commit `327c1f3`; NS branch `d8cc442` | Architecture docs, bridge branch | Removal exists on NS branch, not current NS HEAD | Conflicting branch state | Not fully connected | Merge/remove or re-document |
| A4.T1 V2 dashboard delete | Remove legacy UI rollback | `f7b3eb3`, `8dcbae9` | `ui_assets.py`, tests | Gate present | Reduced dead UI | Working | Keep |
| A4.T2 instrument sidecar | Stop Binance cold-start storms | `2c8f4cc`, `fdafc36`, `90446d8`; NS `4197a30` | Compose, sidecar server/client, runner provider | Functionally used; healthcheck false-negative missing curl | Reduced API load, added service | Runtime used but health broken | Fix image/health |
| A4.T6 supervisor wrapper | Restart on repeated `on_start` failures | NT `16ca520`; NS `f51b076` | health monitor, `run.py` | Wrapper installed at `run.py:1554-1588`, `2325` | Adds safety wrapper | Used | Keep with tests |
| B1 Settings | Immutable runtime settings | `3f87eb8` | `nui/sdk/settings.py` | Exists but not load-bearing everywhere | Added API, incomplete adoption | Partial | Either finish or narrow claim |
| B1 CLI | `new/validate/deploy` | `46ed7b4`, `2960392`, `e702344` | `ntv3/strategy/*` | Current validate/deploy tests red from NS signature drift | Helpful but brittle cross-repo dependency | Broken today | Fix snapshot workflow |
| B1 YAML generation | Dataclass-as-truth | `e8227c1`, `39c11c0`; NS `9b5c616` | `yaml_from_dataclass.py`, `config_superset.py` | Tests not rerun here except CLI templates in prior audit; configs still contain no-op toggles | May add operator-visible keys not wired | Partial | Keep with no-op cleanup |
| B2/B3 strategy migration | Migrate all strategies to composition | No implementation commits found | No `nautilus_sdk/services` tree | Not implemented | No simplification realized | Not connected | Remaining |
| B+ lifecycle/helpers/dev | Full lifecycle CLI and helper ergonomics | No implementation found | No lifecycle helper files | Not implemented | N/A | Not connected | Remaining |
| D safety-first boot | Cold-start state safety | NT `7c1fb0b`, `1a28586`; NS `9826fc1` then `9db9be8` revert | Design/tests, runner, S6 revert | Phase 0 PG check in runner; full strategy rollout deferred/reverted | Partial safety wrapper | Partial | Treat as Phase D not done |
| E chronic zero trades | Avoid silent no-trade | NT `3f81fda`; NS `15ccbb2` | pause persistence; REG-V11 disabled/warmup loud | REG-V11 fix works by disabling gate but broke NT-V3 signature snapshot | Fixed symptom, created cross-repo red CLI | Partial | Keep, sync snapshot |
| F PG hardening | Postgres audit fixes | No implementation found | Audit docs only | Remaining | N/A | Not connected | Remaining |

## 6. Parallel Development and Tracking Documents Audit

| Parallel Work Item | Tracking Source | Commit / Push Evidence | Code Location | Intended Purpose | Actual Result | Conflict / Duplication | Required Action |
|---|---|---|---|---|---|---|---|
| A3.T5 `nui_commands` canonicalization | `/home/neelesh/NT-V3/docs/HANDOVER_2026_05_29_A3T5_BETA1.md` | NT commits `e8dc535`, `5ce51ff`; branches `feat/a3-t5-*` | `nui/manager/commands.py`, `nui/manager/routers/strategies_2.py` | Durable command queue | Partially present | Old direct writers remain | Re-test and finish |
| Force-exit LISTEN removal | Plan `COMPLEXITY_REDESIGN...:446-450` | NS branch `chore/a3-t4-remove-dead-pg-listen` at `d8cc442`, not current branch `15ccbb2` | `strategies/shared/nui_bridge_actor.py` | Remove dead command path | Not on current runtime branch | Branch drift | Merge or delete stale claim |
| Sidecar provider | NT `90446d8`, NS `4197a30`, `650a08e`, `94581b7`, `e00dd86` | Runtime logs confirm use | `ops/instrument_provider/*`, `strategies/shared/sidecar_instrument_provider.py`, `run.py` | Reduce cold-start Binance API storms | Functionally working | Healthcheck broken | Modify healthcheck/image |
| B0 safety boot | NT `7c1fb0b`, `1a28586`; NS `9826fc1`, revert `9db9be8` | `run.py`, `b0_boot_phase.py`, S6 files | Fail-closed on stale/unknown positions | Phase 0 remains, S6 rollout reverted | Design and runtime diverge | Re-document and retest |
| P7 shared entry finalization | NS `9b29821`, `b7b84e5`, `58d4555` | `entry_finalize.py`, `fill_handlers.py`, S6/S11 | Fix multi-slice finalization | Present and used | Adds shared hidden state | Keep with parity tests |
| Ralli exit rejection fallback | NS `d19911f`, `8ed84e3` | `RalliV1_NT.py`, `test_p7_l_exit_rejection.py` | Handle reduce-only rejections | Present | Current S4 has reconciliation/health risk unrelated to this fix | Re-test live path |
| REG-V11 silent no-trade fix | NS `15ccbb2` | S2/S3/S7/S8 YAML and `sl_gate_mixin.py` | Disable unseeded gate, warn loudly | Prevents silent gate block | Breaks NT-V3 mixin snapshot until updated | Keep and sync NT-V3 |
| Config superset generator | NT `39c11c0`, NS `9b5c616` | `nui/sdk/config_superset.py`, `CANONICAL_CONFIG_SUPERSET.yaml` | Dataclass/YAML consistency | Useful, but many keys are explicitly no-op | Operator confusion | Modify wording and validation |
| Setup-host-dirs autodiscovery | NT `7610f8f`; local changes in `scripts/setup-host-dirs.sh` and tests | `scripts/setup-host-dirs.sh` | Avoid missed overlay host dirs | Partial | Working tree-only pieces | Commit or drop |

## 7. Git Commit and Push Cross-Check

| Commit / Push | Date | Claimed Purpose | Files Changed | Still Present? | Runtime Used? | Later Conflict? | Complexity Impact | Verdict |
|---|---:|---|---|---|---|---|---|---|
| NT `77408b0` | 2026-06-08 | Data-updater log crash-loop best-effort | `ops/binance-data-updater/scripts/binance_data_refresh_loop.sh` | Yes | Data-updater healthy | None found | Simplifies failure mode | Keep |
| NT `072d846` | 2026-06-08 | Demo config forbid gate | tests | Yes | Test green | None | Strengthens gate | Keep |
| NT `39c11c0` | 2026-06-08 | Config superset generator | `config_superset.py`, CLI | Yes | Partly | No-op configs remain | Mixed | Keep with cleanup |
| NT `e702344` | 2026-06-08 | `ntv3 strategy deploy` | `ntv3/strategy/deploy.py` | Yes | Current tests red | Broken by NS snapshot drift | Adds operator surface, brittle | Modify |
| NT `2960392` | 2026-06-08 | `ntv3 strategy validate` | `strategy_checks.py`, tests | Yes | Current CLI red | NS `15ccbb2` | Good gate caught drift | Keep with snapshot workflow |
| NS `15ccbb2` | 2026-06-08 | Disable unseeded REG-V11 and add warmup warning | S2/S3/S7/S8 YAML, `sl_gate_mixin.py` | Yes | Strategy configs use it | Breaks NT-V3 mixin snapshot | Fixes silent no-trade but creates cross-repo red CI | Keep with NT-V3 update |
| NS `5a04fd6`/`f3620e1` | 2026-06-07 | Position-id sequence recovery for S4/S5 | S4/S5, `seq_recovery.py` | Yes | Used by S4/S5 code | None found | Adds safety but more state | Keep with tests |
| NS `fe9afb8` | 2026-06-07 | S4 indicator parity fixes | S4 indicators | Yes | S4 source | None found | Improves correctness | Keep |
| NS `d19911f`/`8ed84e3` | 2026-06-06 | S4 reduce-only rejection fallback | S4, classifier, tests | Yes | S4 source | Current S4 separate recon issue | Adds fallback complexity for real exchange failure | Keep with live validation |
| NS `9b29821` | 2026-06-06 | Systemwide multi-slice entry finalization | `fill_handlers.py`, `entry_finalize.py` | Yes | S4/S6/S11 call it | More hidden shared behavior | Centralizes repeated bug fixes | Keep with parity |
| NT `57b6d89` | 2026-06-05 | SDK symbol normalization | `pg_trade_writer.py` | Yes | Non-bridge writer still used | Single-writer target conflict | Fixes leak while keeping writer | Modify later |
| NT `4637300` | 2026-06-05 | TRADE_EXIT formatter widening | relay schema/formatter/tests | Yes | Test green | `event_schema.py` still requires `TradeEntryNTNativeEvent.price` at `159-164` | Fix partial | Keep with schema cleanup |
| NT `1bdd534` | 2026-06-04 | Kill-switch PnL unit mismatch | relay files | Yes | Not fully runtime-tested here | None found | Reduces false firing | Keep with tests |
| NT `3f87eb8` | 2026-06-02 | Settings singleton | `settings.py` | Yes | Not widely load-bearing | DSN resolver mirrors remain | Adds parallel config API | Modify/adopt or narrow docs |
| NT `90446d8` | 2026-05-31 | Sidecar audit remediation | Dockerfile, compose, tests | Yes | Used | Healthcheck misses `curl` | Adds service, reduces API storms | Modify |
| NS `4197a30` | 2026-05-31 | Sidecar-backed provider | `run.py`, sidecar provider | Yes | S4 logs prove use | None | Good runtime value | Keep |
| NT `e4aaa42` | 2026-05-31 | Manager <=800 LoC | `manager.py` | Yes | Used | Late-binding globals remain | Reduced file size | Keep with cleanup |
| NT `e8dc535`/`5ce51ff` | 2026-05-30 | Canonicalize commands on `nui_commands` | commands, routers | Yes | Used | Old writers remain | Partial simplification | Modify |
| NT `8dcbae9` | 2026-05-30 | Phase A closure | Many files | Yes | Mixed | Some claims now stale | Huge useful baseline, not final | Keep/re-audit |

Branch/push evidence:
- NT current branch is `fix-data-updater-log-crashloop` at `77408b0`; `main` and `origin/main` are at `072d846`.
- NS current branch is `fix-reg-v11-silent-no-trade` at `15ccbb2`; `main` and `origin/main` are at `c3f2777`.
- Several feature branches from the last three weeks are marked `gone` locally. Treat branch history as evidence of parallel work, not as current runtime truth.

## 8. Runtime Failure and Error Audit

| Failure / Error | Evidence | Source Location | Root Cause | Previous Fix Attempt | Why It Failed | Blast Radius | Recommended Fix |
|---|---|---|---|---|---|---|---|
| S2/S3/S4/S7/S8 unhealthy | `docker inspect`: health log `AssertionError` for `/tmp/zvwap_5m_health`, `/tmp/machete_15m_health`, `/tmp/ralliv1_5m_health`, `/tmp/vdc_chand_1h_health`, `/tmp/elliotv5ho_5m_health` | Health writes in S2 `ZvwapStrategy_NT.py:399`, S3 `MacheteV8b_NT.py:430`, S4 `RalliV1_NT.py:883`, S7 `VisionDonchianChand_NT.py:74-82`, S8 `ElliotV5HO_5m_NT.py:300-301` | Containers run, but health file missing/stale; health tied to bar path and local callbacks | A4.T6 health-monitor/supervisor | Does not guarantee health file is written before/without bar lifecycle | Dashboard, ops alerts, live confidence | Replace single timestamp file with structured status: process, NT node running, bridge heartbeat, last bar, last execution event |
| Instrument-provider unhealthy | `docker inspect`: `/bin/sh: 1: curl: not found`; compose healthcheck at `docker-compose.yml:614-618` | `ops/instrument_provider/Dockerfile`, compose healthcheck | Image lacks healthcheck binary | `90446d8` sidecar remediation | Tests did not verify built image has `curl`; service itself works | Platform health false-negative | Install curl or use Python stdlib healthcheck in image |
| S4 execution state not reconciled | S4 logs: `Cannot reconcile execution state DecodeError(JSON is malformed...)`, `Execution state could not be reconciled` | Nautilus Binance adapter path in log; S4 runtime container | Binance user-trades query returned malformed/empty response decoded as JSON | Sidecar/reconciliation hardening, external_order_claims | External order claim can adopt position after failed mass status, but root reconciliation error remains | S4 live execution state, PnL, exits | Add adapter guard and strategy/runner fail policy for mass-status failure; expose as health-critical |
| S4 venue/cache divergence | S4 logs: `Position discrepancy detected ... cached_qty=0 (flat), venue_qty=578`; inferred `OrderFilled` and `PositionOpened` generated | NT ExecEngine reconciliation, S4 strategy `on_order_filled` | Cache started flat while venue had position | External order claims and seq recovery | It adopted later, but health remains unhealthy and initial mass status failed | S4 position ownership | Make adoption event write health/root-cause status and verify PG row reconciliation |
| S4 health absent while running | `docker exec`: `/tmp/ralliv1_5m_health` missing; logs show `TradingNode: RUNNING` | `RalliV1_NT.py:75-80`, `883` | Health write bound to strategy/bar path, not node running | Heartbeat callback exists at `RalliV1_NT.py:443-452` | Callback not writing file in current runtime | Ops may think stopped while strategy active | Split health into lifecycle and bar freshness |
| Migration drift | Current pytest failure | `/home/neelesh/NT-V3/postgres/init/36_nui_commands_status_check.sql`; `/home/neelesh/NT-V3/tests/test_init_file_count.py:44` | Init file count and ledger tail not synced | A2.T3 ledger gate | Later commit added/changed init file without ledger sync | New DB bootstrap | Run ledger sync or move post-baseline change to Alembic |
| CLI validate/deploy red | Current pytest: 5 failed; direct CLI shows `SLGateMixin::_sl_reg_warn_warmup` added | NT-V3 `tests/snapshots/mixin_signatures.json`; NS `sl_gate_mixin.py` | Cross-repo snapshot stale after NS commit `15ccbb2` | CLI validation gate | Gate works but repos not updated atomically | `ntv3 strategy deploy` blocked | Update snapshot in NT-V3 with commit reference, add cross-repo release checklist |
| `Price: 0` notifications | User symptom; current formatter test green | `ops/telegram-relay/formatter.py:296-317`, `event_schema.py:159-164`, `tests/test_trade_exit_schema_fix.py:118-135` | Formatter previously rendered zero/absent price; test now protects output | Commit `4637300`; local modified relay schema/formatter | Formatter fixed; schema still has required price for `TradeEntryNTNativeEvent` | Telegram entry messages | Commit/redeploy dirty relay changes and make schema price optional for NT-native entry |

Targeted tests run on 2026-06-10:

| Command | Result |
|---|---|
| `python3 -B -m pytest -q -p no:cacheprovider tests/test_schema_migrations_drift.py tests/test_init_file_count.py` | `2 failed, 37 passed` |
| `python3 -B -m pytest -q -p no:cacheprovider tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py` | `5 failed, 18 passed` |
| `python3 -B -m pytest -q -p no:cacheprovider tests/test_trade_exit_schema_fix.py` | `71 passed` |
| `python3 -B -m pytest -q -p no:cacheprovider tests/test_forbid_unknown_fields_coverage.py` | `14 passed` |

## 9. Complexity, Wrapper, and Over-Engineering Audit

| File / Function | Lines | Current Design | Why It Is Overcomplicated | Runtime Risk | Safer Simplified Design | Evidence |
|---|---:|---|---|---|---|---|
| `strategies/run.py` | 858-909, 1554-1588, 1601-1888, 2242-2328 | Universal config injector, safety gate runner, supervisor wrapper, TradingNode builder | Many responsibilities around Nautilus startup in one file | Config/runtime behavior hard to predict | Keep runner, but extract read-only diagnostics map and remove duplicate config injection after Phase B | `/home/neelesh/Nautilus_Strategies/strategies/run.py` |
| `nui_bridge_actor.py` | whole file, 5826 LoC | Bridge, command bus, PG projection, reconciliation, fallback poll, mark-price persistence | Too many hidden states in one actor | Bugs are hard to localize | Keep as sole bridge but split only by explicit responsibilities after tests | `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` |
| `manager.py` router carve | 224-227, 651-747 | Smaller manager re-exports globals for routers via late binding | Reduces LoC but keeps hidden global coupling | Router behavior depends on import topology | Move shared state into explicit app state container | `/home/neelesh/NT-V3/nui/manager/manager.py` |
| DSN resolver mirrors | `dsn.py:1-13`, `95-120` | Canonical file copied into service-specific paths | Copy-sync pattern can drift | Different services can resolve differently if sync fails | Either package one importable resolver into images or keep mirrors with drift tests | `/home/neelesh/NT-V3/nui/sdk/dsn.py` |
| Settings singleton | `settings.py:96-118`, `307-318` | Immutable settings API exists beside DSN mirror system | Not load-bearing enough to justify docs claim | Developers may use wrong config source | Adopt for non-secret config only; do not claim DSN centralization until migrated | `/home/neelesh/NT-V3/nui/sdk/settings.py` |
| Single-writer allowlist | `test_single_writer_live_trades.py:37-78`, `211-238` | Test allows current non-bridge writers | It prevents new drift but preserves existing drift | Data ownership still unclear | Convert roadmap bullets to failing TODO tests one writer at a time | `/home/neelesh/NT-V3/tests/test_single_writer_live_trades.py` |
| Per-strategy health files | S1/S2/S3/S4/S7/S8/S11 line refs in section 3 | Each strategy writes a timestamp in custom locations | Same responsibility repeated with different semantics | Health can be missing while node is running | Shared health service with structured fields | Strategy files |
| Config no-op gate keys | S1/S6/S11 configs | Uniform schema contains no-op/unwired toggles | Operator sees switches that do nothing | False sense of control | Split `declared_but_unwired` from real runtime config | YAML evidence in section 3 |
| Shared `fill_handlers`/`entry_finalize` | `entry_finalize.py:198-353`; strategy call sites in section 3 | Centralized fill/entry finalization | Needed for multi-slice bug, but hides behavior from strategies | One shared bug affects multiple strategies | Keep, add per-strategy contract tests and explicit event trace logs | NS shared files |
| S4 reduce-only retry/fallback | `RalliV1_NT.py:523-737` | Local retry, notification, fallback close path | Real exchange issue, but many branches | Exit can silently take unexpected fallback | Keep but expose state transitions to structured log and health | S4 file/tests |

## 10. Blast Radius and Dependency Map

| Issue | Source Location | Direct Dependencies | Indirect Dependencies | Strategies Affected | Runtime Impact | UI/Monitoring Impact | Risk Level |
|---|---|---|---|---|---|---|---|
| Health timestamp failures | Strategy health write lines; `strategies.d/*.yml` healthchecks | Docker healthcheck, health-monitor | Manager dashboard, Telegram alerts | S2/S3/S4/S7/S8 currently | Running containers marked unhealthy | Misleading health | High |
| Sidecar health false-negative | `docker-compose.yml:614-618` | Docker healthcheck | Health-monitor, ops dashboards | All strategies using sidecar | Service works but platform unhealthy | False incident noise | Medium |
| S4 reconciliation failure | S4 logs + NT adapter | ExecEngine, Binance adapter, S4 fill path | Bridge PG, PnL, UI | S4 | Live position/cache divergence | PnL/positions can be wrong until adoption | Critical |
| Single-writer incomplete | `pg_trade_writer.py`, `pg_healer.py`, manager routers | Bridge, manager, SDK, admin UI | PG live_trades, Telegram status | Whole system | Multiple state owners | UI/PG can diverge | High |
| CLI snapshot drift | NT-V3 snapshot + NS `sl_gate_mixin.py` | CLI validate/deploy | Strategy deployment pipeline | All strategies | Deploy blocked | Operator tooling red | Medium |
| No-op config toggles | Strategy YAMLs | Runner config injection, UI config display | Gate registry tests | S1/S4/S5/S6/S11 plus S2/S3/S8 G-VWAP | Config drift | Operator misconfiguration | Medium |
| Missing Phase B composition | Plan vs code | All strategy classes | CLI guides, TODOs | All strategies | Complexity remains | Docs overstate progress | High |

## 11. Adversarial Audit Findings

| Risk Scenario | Evidence | How It Can Happen | Affected Components | Severity | Detection Method | Fix |
|---|---|---|---|---|---|---|
| Strategy silently runs while health is red | S4 logs show `TradingNode: RUNNING`; `/tmp/ralliv1_5m_health` missing | Health file tied to bar/heartbeat, not process/bridge/execution | S4 now; any strategy with file health | High | Compare Docker health with NT logs and bridge events | Structured multi-layer health |
| Strategy registered but not actually trading | REG-V11 configs disabled after silent year-long no-trade risk; CLI caught mixin drift | Gate warmup can size entries to zero if unseeded | S2/S3/S7/S8 | High | Gate decision logs and validate checks | Warmup-health gate before enabling REG-V11 |
| Health shows misleading platform failure | Instrument-provider unhealthy due missing curl, but logs show HTTP 200 | Healthcheck dependency absent from image | Sidecar, health-monitor | Medium | Docker inspect + service logs | Python healthcheck or install curl |
| PnL/position diverges from exchange | S4 `cached_qty=0`, `venue_qty=578` | Failed mass status then delayed adoption | S4, PG live_trades, UI | Critical | Reconciliation log and venue comparison | Fail health-critical on mass-status decode error |
| Config drift causes wrong behavior | YAML says no-op/unwired toggles | Uniform schema backfilled without wiring logic | Multiple strategies | Medium | Static config audit | Separate real runtime keys from schema placeholders |
| Duplicate writers produce inconsistent rows | Non-bridge writers still update/insert/delete `live_trades` | A3.T2 stopped at allowlist scaffold | Whole system | High | Grep + runtime row provenance | Migrate one writer at a time to commands |
| Fix passes tests but fails image runtime | Sidecar test did not catch missing `curl` | Tests assert command/design, not built image contents | Instrument-provider | Medium | Docker inspect health log | Add image-level smoke test |
| Stale branch fix not live | NS `d8cc442` removes dead LISTEN on branch, current runtime branch `15ccbb2` | Parallel feature branches not merged | Bridge command handling | Medium | Branch `-vv` + current source grep | Merge or delete stale branch and docs |

## 12. Dead Code / Duplicate Code / Parallel Implementation List

| Item | Evidence | Status | Action |
|---|---|---|---|
| `strategy_actor/shared` legacy/orphan tree references | Prior audit and NT commit `8dcbae9` include deletion/gates; architecture still references live NS shared mount | Verify current tree before deletion because branch log shows files in historical commit | Keep gate, do not resurrect |
| DSN resolver mirrors | `nui/sdk/dsn.py:1-13` lists mirrors | Intentional duplication | Keep with drift tests or package resolver |
| Manager state late-binding | `manager.py:224-227`, `651-747` | Transitional coupling | Replace with explicit app state |
| `live_trades` non-bridge writers | Evidence in section 5 | Active duplication | Migrate or explicitly retain only with architecture rewrite |
| No-op gate YAML | YAML evidence in section 3 | Active misleading config | Remove from operator-editable configs or mark generated/unwired |
| `nautilus_sdk/services` planned tree | Plan `616-622`; no files found | Missing, not dead | Either implement Phase B or rewrite docs/TODO as future |
| Force-exit LISTEN removal branch | NS branch `d8cc442` not current | Parallel incomplete work | Merge/delete/re-document |

## 13. Existing TODO List Audit

| Existing TODO | Source Document | Current Status | Evidence | Problem With Current Wording | Corrected TODO | Priority | Dependencies | Validation Required |
|---|---|---|---|---|---|---|---|---|
| A4.T3 `op_id UNIQUE` on `nui_commands` | `COMPLEXITY_REDESIGN...md:76`, `A4.T3 REMAINING` | Still valid | Plan says `postgres/init/27_manager_tables.sql` lacks `op_id`; not revalidated line-by-line here | Needs Alembic/ledger discipline first | Add `op_id` uniqueness via Alembic or documented init exception; sync ledger | P1 | Migration drift fix | Migration tests green |
| Phase B.2 migrate first 5 strategies | `COMPLEXITY_REDESIGN...md:87`, `591-622` | Still valid but too broad | No `nautilus_sdk/services` tree; strategies still use mixins | Too large and abstract | Migrate one healthy low-risk strategy only after parity harness proves decisions | P2 | CLI green, parity data | Per-strategy parity + demo soak |
| Phase B.3 migrate remaining strategies | `COMPLEXITY_REDESIGN...md:88`, `624-642` | Blocked | Phase B.2 not started | Premature | Defer until one migrated strategy passes | P3 | B.2 first | User sign-off |
| B+.1 CLI lifecycle | `COMPLEXITY_REDESIGN...md:90`, `694-708` | Still valid but blocked | Current CLI validate/deploy red | Extending red CLI adds surface | Fix validate/deploy before lifecycle verbs | P2 | CLI tests green | CLI lifecycle tests |
| B+.2 SDK helpers | `COMPLEXITY_REDESIGN...md:91`, `713-723` | Misaligned now | Phase B composition not present | Helpers before services add abstraction | Delete from near-term TODO; revisit after one composition migration | P4 | Phase B migration | Parity |
| Phase D safety-first boot | `COMPLEXITY_REDESIGN...md:94` | Partially completed | Runner Phase 0 at `run.py:2242-2275`; S6 rollout reverted by NS `9db9be8` | Needs exact scope | Finish design as one strategy opt-in, not fleet flip | P1 | S4/S6 tests | Restart/reconcile test |
| Phase F PG hardening | `COMPLEXITY_REDESIGN...md:96` | Still valid | Migration tests red | Needs immediate subset | Fix ledger before additional hardening | P0 | None | Migration suite green |
| REG-V11 seeding/backfill | Strategy YAML comments S2/S3/S7/S8 | Still valid | Comments say ~365d BTC 1h history and boot seeding needed | Needs precise data/health gates | Add REG-V11 readiness check before enabling per strategy | P2 | Marketdata backfill | Gate logs show seeded |
| Instrument-provider sidecar | `COMPLEXITY_REDESIGN...md:75` says done | Needs correction | Docker health false-negative | Done label hides health bug | Fix image healthcheck and update docs | P0 | Docker build | Docker inspect healthy |

## 14. Corrected Remaining TODO List

| Priority | Category | Corrected TODO | Reason | Evidence | Files Affected | Dependencies | Definition of Done |
|---|---|---|---|---|---|---|---|
| P0 | A. Runtime correctness | Fix instrument-provider healthcheck by installing `curl` or replacing with Python stdlib mTLS probe | Current service is useful but health is false-negative | `docker-compose.yml:614-618`; inspect `/bin/sh: 1: curl: not found`; logs `GET /health 200 OK` | `ops/instrument_provider/Dockerfile`, `docker-compose.yml`, tests | Docker build | `docker inspect nt-v3-instrument-provider` reports healthy |
| P0 | A. Runtime correctness | Fix PostgreSQL migration ledger drift | DB bootstrap gate is red | Current pytest: 2 failed, 37 passed | `postgres/init/36_nui_commands_status_check.sql`, `tests/test_init_file_count.py`, maybe Alembic | None | Migration drift tests pass |
| P0 | A. Runtime correctness | Resolve S4 reconciliation health-critical failure | S4 had cache/venue divergence and missing health while running | S4 logs in section 8 | S4 strategy, runner health, possibly NT adapter guard | Runtime reproduction | S4 either reconciles cleanly or container health fails with explicit reason before trading |
| P0 | A. Runtime correctness | Commit/redeploy Ralli `Price: 0` relay fix and make NT-native entry price optional if source omits it | Test green but working tree dirty; schema still requires price | `tests/test_trade_exit_schema_fix.py:118-135`; `event_schema.py:159-164` | `ops/telegram-relay/event_schema.py`, `formatter.py` | Relay rebuild | Telegram no longer emits `Price: 0`; test green in image |
| P1 | A. Runtime correctness | Redesign strategy health as structured status: process, NT running, bridge heartbeat, last bar, exec connected | Current timestamp file loses root cause | Five unhealthy strategies from inspect | Shared health helper + overlays | None | Health endpoint shows which layer failed |
| P1 | B. Complexity reduction | Finish or explicitly cancel A3.T2 single-writer migration for `live_trades` | Current architecture target incomplete | Writers in section 5 | `pg_trade_writer.py`, `pg_healer.py`, manager routers, bridge | 24h soak | Grep has no non-bridge writes, or architecture says exceptions are permanent |
| P1 | B. Complexity reduction | Replace manager late-binding router globals with explicit app state | Carve reduced LoC but kept hidden coupling | `manager.py:224-227`, `651-747` | manager and routers | Router tests | Router imports no longer depend on `_mgr.X` late binding |
| P1 | C. Architecture alignment | Rewrite architecture doc to current manager/router/sidecar/command reality | Doc contradicts real code | `ARCHITECTURE.md:113-117`; real 764 LoC | `docs/sys_docs/ARCHITECTURE.md` | Code evidence | Architecture doc line items match source |
| P1 | C. Architecture alignment | Mark Phase B composition as not implemented until `nautilus_sdk/services` exists and one strategy is migrated | Current docs imply future final-state | Plan `616-622`; no tree found | Redesign docs, TODO docs | None | Docs use "remaining", not "done" language |
| P1 | D. Strategy cleanup | Sync NT-V3 mixin signature snapshot after NS `15ccbb2` or make CLI pull strategy repo snapshot dynamically | CLI validate/deploy red | CLI output shows added `_sl_reg_warn_warmup` | `tests/snapshots/mixin_signatures.json`, `strategy_checks.py` | NS commit pinned | CLI validate/deploy tests pass |
| P2 | D. Strategy cleanup | Remove or clearly segregate no-op/unwired gate toggles from operator configs | Prevent false operator confidence | S1/S6/S11/S2/S3/S8 YAML evidence | Strategy YAMLs, config generator | CLI config tests | Operator-editable YAML contains only wired controls or labels no-op keys as generated/read-only |
| P2 | D. Strategy cleanup | Run per-strategy parity/entry-exit tests before any Phase B migration | Simplification can alter trading behavior | Strategies still mixin-based | Strategy tests, parity harness | CLI green | Per-strategy decision and PnL parity green |
| P2 | E. Testing | Add image-level sidecar health test | Current tests missed missing curl | Runtime inspect | Dockerfile tests | Docker build | Built image healthcheck executable exists |
| P2 | E. Testing | Add S4 malformed user-trades response regression | Current runtime error | S4 logs | S4/runner/adapter tests | Mock Binance response | Test proves explicit health-critical failure or recovery |
| P2 | F. Docs | Clean stale branch/TODO references for force-exit LISTEN removal | Branch fix not current | Branch `d8cc442`, current `15ccbb2` | Docs and branch tracking | Source grep | Docs reflect current runtime path |

## 15. Simplification Plan

| Priority | Area | Current Problem | Simplified Design | Files Affected | Dependencies | Tests Required | Runtime Validation |
|---|---|---|---|---|---|---|---|
| Immediate | Sidecar health | Health uses missing `curl` | Python healthcheck or installed curl | Dockerfile/compose | None | Image smoke test | Container healthy |
| Immediate | Migration ledger | Init file drift red | Sync ledger or move change to Alembic | `postgres/init`, tests | None | Migration tests | Fresh DB boot |
| Immediate | CLI snapshot | Cross-repo mixin drift | Pin NS commit and update snapshot in same release | `tests/snapshots`, CLI checks | NS `15ccbb2` | CLI tests | `ntv3 strategy validate s2-zvwap-strategy` exits 0 |
| Immediate | S4 health/recon | Process running while health missing and recon failed | Split health layers and fail health-critical on recon decode errors | S4, runner health | Runtime repro | S4 tests | No hidden cache/venue divergence |
| Safe | Docs | Architecture stale | Update doc from code evidence | Architecture/redesign docs | None | Docs lint | Owner can trace real path |
| Safe | No-op config labels | Operator controls are misleading | Move unwired keys to generated/non-operator section | YAML/config generator | CLI green | YAML tests | UI config shows only live controls |
| Medium | Manager globals | Late binding hides ownership | App state object passed to routers | manager/routers | Router tests | Manager smoke | No import-topology fallbacks |
| Medium | Single writer | Multiple live_trades writers | Migrate one writer per PR to commands | SDK, routers, bridge | Soak | Grep + integration | 24h no divergence |
| High | Phase B composition | Strategies still mixin-based | Migrate one low-risk strategy first, not fleet | Strategy + new services | Parity harness | Per-bar parity | Demo soak |
| High | Bridge actor split | 5826 LoC black box | Split only after command/write ownership tests exist | `nui_bridge_actor.py` | Single-writer complete | Regression suite | Live soak |

## 16. Highest-Risk Areas

1. S4 Ralli execution state: malformed reconciliation response plus venue/cache mismatch plus missing health file is the highest-risk confirmed live issue.
2. Health semantics: Docker health and actual trading activity disagree; this affects operator trust.
3. Incomplete single-writer: multiple code paths still write `live_trades`; this undermines state ownership.
4. Migration ledger drift: schema control is red and must be fixed before more DB work.
5. Phase B documentation drift: docs describe a composition architecture that does not exist in runtime code.
6. Cross-repo CI coupling: NS can break NT-V3 CLI gates without atomic update.
7. No-op config keys: operator-facing controls can be present but ineffective.
8. Bridge actor size and scope: one 5826 LoC actor hides too much behavior.
9. Runner size and scope: one 2370 LoC runner controls config, gates, node construction, and safety wrappers.
10. Sidecar false-negative: health noise can mask real incidents.

## 17. Final Alignment: Did Complexity Redesign Make NT-V3 Simpler?

| Finding | Evidence | Supports Original Intent? | Why / Why Not | Required Correction |
|---|---|---|---|---|
| Forbid config gate works | Current `14 passed`; tests in NT-V3 | Yes | Catches real config/schema drift | Keep |
| Manager file shrank to 764 LoC | `wc -l`; routers at `manager.py:651-747` | Partially | File smaller, but globals/late binding remain | Replace late binding with explicit app state |
| Sidecar works but health is red | S4/provider logs HTTP 200; inspect missing curl | Mixed | Reduces API storms but adds false-negative service | Fix image health |
| Single-writer incomplete | Multiple `live_trades` writers | No | Target not achieved; tests allow current drift | Finish migration or rewrite architecture |
| Phase B composition absent | No `nautilus_sdk/services`; all strategies use mixins | No | Core simplification was not implemented | Re-scope docs and migrate one strategy at a time |
| CLI catches drift but is red | `ntv3 validate` fails on NS signature change | Partially | Useful gate, operationally brittle | Cross-repo snapshot process |
| Strategy health files fail | Five unhealthy strategy containers | No | Health path is duplicated and not diagnostic | Structured shared health |
| No-op config toggles | YAML comments explicitly say NO-OP/unwired | No | Standardization added apparent controls | Remove/segregate no-op controls |
| Trade formatter Price: 0 fixed | `71 passed`; formatter lines `296-317` | Yes | Direct user symptom addressed | Commit/redeploy and schema-cleanup |
| S4 fallback complexity | S4 code/tests around P7-L | Mixed | Addresses exchange behavior, but increases hidden branches | Expose state transitions and health-critical errors |

Final answer: the redesign has improved guardrails and deleted/reduced some old complexity, but it has not yet delivered the intended simpler architecture. The current system is safer in some narrow areas because tests catch more drift, but it is not yet clearer or easier to operate live. The largest simplification claims, especially Phase B composition and single-writer final state, are incomplete or not connected to runtime.

