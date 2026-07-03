# NT-V3 Redesign Active Roadmap Audit - 2026-06-10

Audit owner: Codex  
Scope: NT-V3 complexity redesign roadmap, remaining Phases B, B+, E, F, and requested Phase G status.  
Mode: Audit-first. No runtime/source code fixes were made in this audit.  
Primary companion files:

- `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`
- `docs/PHASE_B_README.md`
- `docs/sys_docs/_audit/NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_2026_06_10.md`
- `docs/sys_docs/_audit/NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_MEMORY_2026_06_10.md`
- `postgres/audits/PG_AUDIT_01_2026-06-07.md`

Runtime/test evidence note: Runtime, Docker, and pytest evidence in this report is taken from the 2026-06-10 full-system audit run recorded in `NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_2026_06_10.md`. This roadmap audit did not restart containers or modify runtime state.

Validation labels used:

- Verified in code and runtime
- Verified in code but not runtime
- Documented but not implemented
- Implemented but not wired
- Implemented but duplicated
- Implemented but over-engineered
- Implemented but incorrect
- Contradicted by runtime evidence
- Evidence incomplete
- Unable to validate from current repository evidence

---

## 1. Executive Summary

### Confirmed working or useful areas

| Area | Validation | Evidence | Notes |
|---|---|---|---|
| Manager route carve-out reduced one major monolith | Verified in code but not runtime | `docs/PHASE_B_README.md:24-27`; `nui/manager/manager.py` current file length 764 lines from full audit | This supports the original simplification intent, although manager still has late-bound globals and router sprawl. |
| Settings singleton exists | Verified in code but not runtime | `docs/PHASE_B_README.md:56`; `nui/sdk/settings.py:96-118`, `nui/sdk/settings.py:307-318` | Useful foundation, but not load-bearing across the strategy runtime yet. |
| DSN resolver exists and centralizes legacy mirrors | Verified in code but not runtime | `nui/sdk/dsn.py:1-13`, `nui/sdk/dsn.py:95-120` | Supports Phase B centralization intent. |
| `ntv3 strategy new/validate/deploy` files exist | Verified in code but not runtime | `docs/PHASE_B_README.md:58`; `ntv3/strategy/new.py`; `ntv3/strategy/validate.py`; `ntv3/strategy/deploy.py` | Existence is real; acceptance is blocked because current CLI tests fail. |
| Phase E.2 pause persistence was implemented | Verified in code but not runtime | `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:867`, `:891`; commit `3f81fda`; `nui/sdk/client.py:490`, `nui/sdk/client.py:716`; `tests/test_sdk_pause_persistence.py:113` | Correct direction, but risk-state persistence is still false in strategy configs and broader E findings remain. |
| Trade exit schema fix tests pass | Verified in code but not runtime | 2026-06-10 test evidence: `tests/test_trade_exit_schema_fix.py` = 71 passed | Relevant to earlier trade entry/exit schema work; still needs deployment/runtime validation. |
| Forbid-unknown-fields coverage passes | Verified in code but not runtime | 2026-06-10 test evidence: `tests/test_forbid_unknown_fields_coverage.py` = 14 passed | Supports config typo prevention. |

### Confirmed broken, incomplete, or contradicted areas

| Area | Validation | Evidence | Impact |
|---|---|---|---|
| Current active plan says B.1 is done, but CLI validation is red | Contradicted by runtime evidence | `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:1826`; `docs/PHASE_B_README.md:66`; 2026-06-10 pytest: `tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py` = 5 failed, 18 passed | B.2/B.3 migrations must not start until B.1 acceptance is green. |
| `ntv3 strategy validate s2-zvwap-strategy` fails due shared-mixin signature drift | Verified in code and runtime | Runtime command exits 1: `FAIL mixin signature snapshot`; added method from `strategies.shared.sl_gate_mixin:SLGateMixin::_sl_reg_warn_warmup(...)`; NS commit `15ccbb2` | Blocks B.1 acceptance and any migration ceremony that depends on validate. |
| Migration drift gates are broken | Verified in code and runtime | `postgres/audits/PG_AUDIT_01_2026-06-07.md:269-288`; pytest: `test_schema_migrations_drift.py` and `test_init_file_count.py` = 2 failed, 37 passed | Blocks Phase F and any DB-change work that depends on trustworthy migrations. |
| Instrument-provider health is false-negative | Contradicted by runtime evidence | Docker inspect: unhealthy due `/bin/sh: 1: curl: not found`; instrument-provider logs show `GET /health 200 OK` | Monitoring cannot be trusted; hides real vs healthcheck-only failures. |
| S4 RalliV1 runtime state is unsafe | Verified in code and runtime | S4 logs: `Cannot reconcile execution state`, malformed JSON decode, `cached_qty=0`, `venue_qty=578`, inferred fill/open; `/tmp/ralliv1_5m_health` missing while TradingNode logs `RUNNING` | Blocks treating Ralli as healthy; affects live correctness and operator trust. |
| Five strategy containers are unhealthy by health file assertion | Verified in code and runtime | Docker ps/inspect: S2, S3, S4, S7, S8 healthchecks fail on health files | Health path is not a reliable strategy-liveness model. |
| Phase B composed-service migration has not started in runtime | Documented but not implemented | `docs/PHASE_B_README.md:68-92`, `:125-137`; no `nautilus_sdk/services` tree; live strategies still inherit shared mixins | Core complexity-reduction promise remains unfulfilled. |
| Phase B+ should remain gated | Documented but not implemented | `docs/PHASE_B_README.md:94-104`; B.1/B.2/B.3 incomplete | Starting B+ SDK helpers now would add abstraction before removing old mixins. |
| Phase E remains mostly unresolved | Verified in code but not runtime | `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:855-870`; config evidence: S1/S6/S8/S11 gates/risk/persistence issues | Zero-trade and silent-strategy risks remain. |
| Phase F is valid but its source audit is uncommitted working-tree evidence | Verified in code but not runtime | `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:896-936`; `postgres/audits/PG_AUDIT_01_2026-06-07.md:1-5` | Must become canonical/committed before implementation series. |
| Phase G is not an active NT-V3 phase | Evidence incomplete | Active Phase list has A/B/B+/D and cancelled C: `docs/PHASE_B_README.md:9-18`; only stale SLBT Phase G3 found in lifecycle history | User-requested G must be resolved as missing/stale before roadmap work. |

### Complexity regressions and over-engineered areas

| Area | Validation | Evidence | Why it violates redesign intent |
|---|---|---|---|
| Strategy runtime remains mixin-chain based | Implemented but over-engineered | S1/S2/S3/S4/S5/S6/S7/S8/S11 strategy files all import shared mixins and use multi-mixin MRO, e.g. `RalliV1_NT.py:41-57`, `:113-116`; `AdaptiveTrendV11_NT.py:229-234`, `:1799-1803` | The redesign was meant to replace fragile MRO behavior with explicit composed services. |
| `strategies/shared/nui_bridge_actor.py` remains a very large black-box bridge | Implemented but over-engineered | Full audit: `strategies/shared/nui_bridge_actor.py` 5826 lines; portfolio stats write path referenced by `postgres/audits/PG_AUDIT_01_2026-06-07.md:67-79` | It owns DB writes, bridge state, PnL/status, and command handling surfaces that are hard to isolate. |
| `strategies/run.py` is still a large orchestration surface | Implemented but over-engineered | Full audit: `strategies/run.py` 2370 lines; config injection `858-909`, supervisor wrapper `1554-1588`, TradingNode build `1601-1888`, gates `2242-2328` | Runtime startup, config, gates, supervisor, and NT construction are still concentrated in one file. |
| Strategy health uses per-strategy temp files and Docker assertions | Implemented but incorrect | S4 `_HEALTH_FILE` at `RalliV1_NT.py:75-80`; S4 health file missing while TradingNode running; Docker inspect assertions fail | Health can show stopped while code is active, or active while the bridge/execution path is broken. |
| Single-writer claim is incomplete | Implemented but duplicated | `nui/sdk/pg_trade_writer.py:279-290`, `:345-370`; `nui/sdk/pg_healer.py:138-153`; `nui/manager/routers/trades.py:364-380`; `nui/manager/routers/admin.py:1121-1131`, `:1164-1173`; `tests/test_single_writer_live_trades.py:37-49`, `:60-78`, `:211-238` | Multiple write paths remain explicitly allowed by tests, so the architecture claim is weaker than the runtime. |
| Config still contains no-op/unwired fields | Verified in code but not runtime | S1 configs no-op gates: `s1_vd_nt_config.yaml:178-183`, `s1_vd_v12_config.yaml:197-202`; S11 no-op toggles: `ns4dca_ctl_nt_config.yaml:304-330`; S6 no-op daily kill threshold: `at_v11_ho_nt_config.yaml:158` | Config centralization is incomplete and can mislead operators. |

### High-risk dependencies before continuing B/B+

| Dependency | Evidence | Blocking effect |
|---|---|---|
| Runtime health and reconciliation credibility | S4 reconciliation incident; unhealthy S2/S3/S4/S7/S8; instrument provider false-negative health | B migrations require one-day soak and equivalence checks; current health data cannot prove them. |
| CLI validate/deploy test health | 2026-06-10 `ntv3` CLI tests red; direct S2 validate fails | B migration ceremony requires `ntv3 strategy validate` before parity/soak. |
| PostgreSQL migration gate health | PG audit SCH-004; pytest migration drift failures | Phase F and later DB fixes need reliable migration ledger and init-count tests. |
| Strategy configs and no-op fields | Multiple strategy YAMLs contain disabled/unwired gates and false persistence | Strategy migration parity can compare against a misleading baseline unless the intended behavior is documented first. |
| Command bus atomicity and retention | PG audit C3/PERF-002 at `postgres/audits/PG_AUDIT_01_2026-06-07.md:292-313`, `:383-395` | B+ lifecycle CLI must not add more actions on top of a non-atomic command claim path. |

---

## 2. Full NT-V3 System Map

| System Area | Intended Design | Actual Runtime Path | Main Files / Functions | Current Status | Complexity Issues | Correctness Issues | Robustness Issues | Evidence |
|---|---|---|---|---|---|---|---|---|
| Startup and container orchestration | Docker starts manager, data services, sidecars, and strategy containers with truthful health | `docker-compose.yml` overlays plus `strategies/run.py` supervisor/TradingNode build | `docker-compose.yml:1-8`, `:587-618`, `:664-666`; `strategies/run.py:1554-1588`, `:1601-1888` | Partially working | Many startup responsibilities in `run.py` | Health does not match runtime for S4 and instrument-provider | False health can block or mislead rollout | Verified in code and runtime |
| Config loading | Single validated Settings plus generated strategy configs | `nui/sdk/settings.py`, strategy YAMLs, config injection in `strategies/run.py` | `nui/sdk/settings.py:96-118`, `:307-318`; `strategies/run.py:858-909` | Partially working | Multiple config sources still exist | No-op/unwired keys remain in YAML | Operators can believe disabled fields are active | Verified in code but not runtime |
| Strategy discovery and registration | `ntv3` CLI validates and deploys predictable strategies | CLI exists but tests red; live strategies still launched via runtime scripts/compose | `ntv3/strategy/validate.py`; `ntv3/strategy/deploy.py`; `strategies/run.py` | Failing acceptance | Migration ceremony depends on red validator | Signature snapshot drift blocks validate | Future migrations can bypass broken gates | Contradicted by runtime evidence |
| Nautilus strategy initialization | Strategy class initializes explicit composed services | Strategies inherit mixins and create per-strategy bridge/health paths | Strategy files listed in section 5 | Not aligned with Phase B | MRO and shared mixins still dominate | Init code can be strategy-specific and inconsistent | Hard to reason about silent failures | Verified in code but not runtime |
| Market data ingestion | Shared sidecar reduces Binance rate limit load and feeds strategies | Instrument-provider sidecar returns `/health` but healthcheck command is broken; PG marketdata queries remain expensive | `docker-compose.yml:587-618`; `nui/sdk/pg_marketdata.py:132-144`, `:173-185`, `:263-269`, `:355-371` | Partially working | Sidecar plus direct PG queries plus strategy local logic | Health false-negative; candles/funding scans high | Rate limit and DB saturation still affect strategies | Contradicted by runtime evidence |
| Indicator calculation | Strategy-specific indicators with parity harness before migration | Indicators remain embedded in strategy files, especially S6 | `AdaptiveTrendV11_NT.py:441-1642`; strategy files section 5 | Existing behavior present | Large embedded calculation blocks | Calibration can produce zero trades under insufficient history | Hard to unit-test per indicator | Verified in code but not runtime |
| Signal generation | Explicit per-strategy signal logic, equivalent after migration | Current signal/gate logic lives inside strategy methods and mixins | `on_bar` methods in section 5; YAML gate configs | Partially working | Gates duplicated in code/config | Disabled/unwired gates and no-op fields | Silent no-trade possible | Verified in code and runtime for failures |
| Risk checks | Persistent risk state and daily kill-switch correctness | Risk persistence implemented in SDK but configs still false for S11/futures; PG audit says false across fleet | `nui/sdk/client.py:490`, `:716`; `ns4dca_ctl_nt_config.yaml:288`; `ns4dca_ctl_nt_futures_config.yaml:59`; PG audit `:17-18` | Incomplete | Risk lives across SDK/config/strategy | Restart can reset halted state | Kill-switch can be defeated | Verified in code but not runtime |
| Position sizing | Strategy-specific and SDK helpers later | Current strategy-specific position sizing remains | Strategy files section 5 | Evidence incomplete | Duplicated strategy logic likely | Unable to validate all sizing behavior from current repository evidence | Needs parity tests before simplification | Evidence incomplete |
| Order creation/execution | NT-native execution with bridge recording and reconciliation | NT-core runs; bridge/writer records; S4 reconciliation diverged from venue | S4 logs; `nui_bridge_actor.py`; strategy fill handlers | Partially working with active S4 failure | Multiple recording/reconciliation paths | Cached vs venue qty mismatch in S4 | Silent divergence risk | Verified in code and runtime |
| Exchange synchronization | Reconcile venue and cached state safely | S4 could not reconcile; S5/S8 noted in Phase E rate-limit/reconcile stack | Phase E `docs/...:859-860`; S4 logs | Failing for S4 | Hidden bridge/reconcile state | Malformed JSON and inferred fills | Live state can diverge from exchange | Verified in code and runtime |
| Position tracking | Single source of truth in DB/bridge | `live_trades` has multiple writers and healer/admin paths | `pg_trade_writer.py`; `pg_healer.py`; manager routers | Incomplete | Single-writer abstraction not fully true | Admin/healer can mutate same table | Services can disagree | Verified in code but not runtime |
| PnL calculation | `pnl_usdt` must be present for closed trades and kill-switch | PG audit says `pnl_usdt` NULL for NS4DCA closed trades | PG audit `:17`, `:919` | Failing for NS4DCA per audit | PnL derived across strategy/writer paths | Kill-switch daily threshold defeated | Strategy-specific but safety critical | Verified in runtime evidence from PG audit |
| Strategy health reporting | One truthful health/status model | Temp files, Docker checks, manager status, NT logs can disagree | Strategy `_HEALTH_FILE` lines; S4 runtime evidence | Failing for several containers | Parallel health paths | Missing file while NT running | Silent or misleading health | Verified in code and runtime |
| Error handling | Errors visible and rooted to source | S4 malformed JSON decode and reconciliation errors visible in logs but health model poor | S4 logs | Partially working | Error symptoms span NT-core/bridge/health | Root cause not isolated | Can continue with unsafe inferred state | Verified in runtime |
| Logging | Operator-facing plain-English logs and structured diagnostics | Logs exist; some errors are not tied to status | Strategy logs; Telegram formatter changes in dirty tree | Partially working | Multiple log sinks | Health not promoted from errors | Root cause can be hidden behind wrapper | Evidence incomplete |
| UI/API bridge | Manager API/dashboard reflects live DB accurately | Manager routers query large tables and status data; `/reports/positions` broken per PG audit | `nui/manager/routers/diagnostics.py:439-447`; `risk.py:241-251`, `:292-302`; PG audit `:21`, `:265` | Partially broken | DB polling and bridge query paths coupled | Broken reports endpoint; expensive polling | UI can show stale/slow/wrong data | Verified in code and runtime via PG audit |
| Monitoring/dashboard | Health monitor auto-discovers services and UI polls every 30s | Docker health false-negative; UI polling triggers expensive portfolio_stats scans | `docker-compose.yml:664-666`; PG audit `:96-106` | Partially broken | Monitor, Docker health, strategy files, UI state overlap | False status and DB load | Monitor can worsen database pressure | Verified in code and runtime |
| Shutdown/restart behavior | Sequential, safe restarts honoring open positions quickly | Phase D moved after B+ due S6 deadlock; B/D ceremonies distinct | `docs/PHASE_B_README.md:18`, `:125-137`; commit `9826fc1` reverted by `9db9be8` | Not ready for new rollout | Boot safety is separate but related | Open positions can be mishandled after restart | Rework must remain blocked until after B+ or explicit dependency change | Verified in docs and git evidence |

---

## 3. Architecture and Complexity Redesign Plan Correctness Audit

| Document / Phase | Original Intent | Planned Change | Actual Code Evidence | Runtime Evidence | Complexity Result | Correctness Result | Robustness Result | Verdict | Required Plan Update |
|---|---|---|---|---|---|---|---|---|---|
| `PHASE_B_README.md:9-18` | Four-phase active program A/B/B+/D; Phase C cancelled | Do not greenfield rewrite | Active plan still references B/B+/D/E/F; user requested G but docs do not define active G | No runtime relevance | Supports avoiding big rewrite | Correct | Robust if enforced | Keep but clarify | Add explicit statement: no active Phase G exists. |
| `PHASE_B_README.md:52-66` B.1 | Build settings, CLI, generated configs, parity, guides | B.1 acceptance before B.2 | Settings/CLI files exist; no `nautilus_sdk/services`; CLI tests red | CLI pytest red; S2 validate fails | Partial reduction, but not complete | Acceptance not met | Migration gate unsafe | Modify before implementation | Mark B.1 incomplete; block B.2/B.3. |
| `PHASE_B_README.md:68-81` B.2 | Migrate first 5 strategies to composed services | S6, S1V1, S2, S7, S8 with parity and soak | Live strategies still import mixins | Unhealthy S2/S7/S8; S6 healthy but not migrated | No simplification yet | Not started | Unsafe to start before B.1/RC gates | Blocked by dependency | Add blocker checklist. |
| `PHASE_B_README.md:83-92` B.3 | Migrate remaining 5 | S3, S5, S4, S1V12, S11 | Still mixin-based | S3/S4/S8 unhealthy; S4 state divergence | No simplification yet | Not started | Ralli/S4 must be corrected first | Blocked by dependency | Reorder S4 to last or carve out until reconciliation clean. |
| `PHASE_B_README.md:94-104` B+ | Ergonomic polish after structural work | lifecycle CLI, SDK helpers, warnings, dev workflow | CLI pieces exist only for B.1; no lifecycle verbs evidence found | Command bus non-atomic and B incomplete | Starting now would add wrappers | Not ready | Force-exit on non-atomic command bus is high risk | Modify before implementation | Gate B+ on B.1 green + first migrated strategy. |
| `COMPLEXITY_REDESIGN_PLAN...:851-872` Phase E | Resolve chronic zero trades | E.1-E.5 | E.2 committed; E.1/E.3/E.4/E.5 incomplete | Config evidence and unhealthy services remain | Adds necessary runtime investigation | Partially correct | Still high silent-failure risk | Keep but clarify | Convert E items to concrete per-strategy tasks and tests. |
| `COMPLEXITY_REDESIGN_PLAN...:896-936` Phase F | PostgreSQL hardening after production DB crisis | F.1-F.8 | Audit exists in working tree | Pytest migration drift red; PG audit runtime evidence | Necessary complexity reduction in data path | Correctness-critical | Time-critical disk/CPU/risk issues | Keep as planned but preempt | Promote F.4/F.2/F.1 before B migrations. |
| Section 20 old roadmap `:1816-1834` | Consolidated remaining work | Mixed old A/B/B+/D/E/F/C items | Says B.1 done; lacks G status and P0 blockers | Contradicted by current runtime/test failures | Too coarse | Incorrect sequencing | Unsafe if followed literally | Replace with simpler design | Replace with corrected active roadmap. |

---

## 4. Remaining Phase Audit: B, B+, E, F, and G

| Phase | Task | Original Goal | Current Status | Evidence | Problem Found | Dependency / Co-dependency | Blast Radius | Corrected Action | Development Instruction |
|---|---|---|---|---|---|---|---|---|---|
| B | B1.T1 Settings singleton | Centralize runtime settings | Partially implemented | `PHASE_B_README.md:56`; `nui/sdk/settings.py:96-118`, `:307-318` | Exists but not proven load-bearing for strategies | Config injection in `strategies/run.py`; strategy YAMLs | Whole system config | Keep and extend only after CLI gates are green | Audit every runtime env/YAML read and move only new Phase B code paths first. |
| B | B1.T2 CLI new/validate/deploy | Replace manual workflow | Implemented but failing | `PHASE_B_README.md:58`; CLI pytest red; S2 validate fails | Signature snapshot drift breaks validate | NS commit `15ccbb2`; mixin snapshot tests | All strategy migrations | Fix before any B.2/B.3 work | Update snapshot/validator intentionally, then rerun CLI tests and direct `ntv3 strategy validate` on all fleet aliases. |
| B | B1.T3 generated configs | Keep dataclass/YAML in sync | Partially implemented | `PHASE_B_README.md:60`; `39c11c0`; no-op YAML keys listed in section 1 | Generated config does not eliminate stale/no-op config | Strategy config files | All strategies | Modify | Add explicit no-op/unwired-field detection before migration. |
| B | B1.T4 parity harness | Prove behavior equivalence | Evidence incomplete | `PHASE_B_README.md:62`, `:134`; commit `ef6b5b7` | No current evidence that harness runs end-to-end clean | Historical data, configs, strategy loaders | All migrated strategies | Needs evidence | Add one demo parity run artifact before B.2. |
| B | B1.T5 guides | Update author/operator docs | Partially implemented | `PHASE_B_README.md:64`; commit `977fc61`; stale architecture line `ARCHITECTURE.md:113-117` | Docs contradict current runtime | Architecture docs, operator docs | Developers/operators | Modify | Correct docs after the new active roadmap is accepted. |
| B | B.2 first 5 migrations | Replace mixins with composed services | Not started | `PHASE_B_README.md:68-81`; no `nautilus_sdk/services`; strategies still use mixins | Core simplification not delivered | B.1 CLI/parity, health, PG gates | S6/S1/S2/S7/S8 | Blocked | Start only after RC and B1 gates pass; migrate S6 first as proof. |
| B | B.3 remaining migrations | Finish all strategies | Not started | `PHASE_B_README.md:83-92`; strategies still use mixins | S4 has active reconciliation/health incident | B.2 success, S4 fix | S3/S5/S4/S1V12/S11 | Blocked | Keep S4 last or carve out until reconciliation is clean. |
| B+ | B+.1 lifecycle CLI | CLI primary for lifecycle actions | Needs redesign | `PHASE_B_README.md:98`; PG audit C3 `:383-395` | Force-exit/pause on non-atomic command bus is risky | F.3 command atomicity; B.1 CLI | All strategies | Split | Implement read-only `status/logs` first; block mutating verbs until F.3. |
| B+ | B+.2 SDK helpers | Shrink strategy class size | Needs redesign | `PHASE_B_README.md:100`; no composed services | Helpers before migration would add another wrapper layer | B.2 first migrated strategy | All future strategies | Modify | Build helpers only from repeated code extracted during B.2, not before. |
| B+ | B+.3 deprec warnings/NT004 | Prevent new v1 imports | Not started | `PHASE_B_README.md:102` | Cannot deprecate until v2 path exists | B.2 first migrated strategy | CI and strategies | Blocked | Add warning after first composed-service strategy passes parity. |
| B+ | B+.4 `ntv3 dev` | Local synthetic market workflow | Not started | `PHASE_B_README.md:104` | Not blocking correctness; could distract from B/F | CLI baseline | Dev workflow | Defer | Keep after B.1 green; do not block runtime fixes. |
| E | E.1 candles/filter | Fix insufficient history/filter blocking | Partially implemented/needs evidence | `COMPLEXITY_REDESIGN_PLAN...:857`, `:866`; S1 configs `min_history_months: 12` | S1 filters still 12 months; data depth issue remains | PG marketdata/candles; Binance backfill | S1V1C/S1V1_2/S6 | Modify | Decide backfill vs relax with behavior disclosure and tests. |
| E | E.2 pause persistence | Persist pause/resume state | Implemented but needs fleet validation | `COMPLEXITY_REDESIGN_PLAN...:867`, `:891`; commit `3f81fda` | Risk-state persistence still false in configs per F | F.2, strategy configs | All strategies | Keep with validation | Add runtime proof that pause state survives restart for one demo strategy. |
| E | E.3 rate-limit partitioning | Resolve Binance `-1003` | Not started/evidence incomplete | `COMPLEXITY_REDESIGN_PLAN...:859`, `:868`; instrument-provider health false-negative | Network/venue/operator dependency | Sidecar, strategy startup | S3/S5/S8 and fleet restarts | Blocked by operator choice | Separate healthcheck fix from venue/IP plan. |
| E | E.4 per-strategy gate validation | Explain zero-trade gates | Not started | `COMPLEXITY_REDESIGN_PLAN...:860`, `:869`; strategy config no-op/unwired gates | Gates disabled/unwired/no-op across configs | B config work, strategy parity | S5/S6/S7/S8/S1 | Keep but rewrite | Produce per-strategy gate truth table with code + config evidence. |
| E | E.5 Elliot writer gap | Fix S5/S8 strategy-id and live_trades writer gap | Not started | `COMPLEXITY_REDESIGN_PLAN...:860`, `:870`; S5/S8 same class naming risk | Fills can exist without `live_trades` rows | Bridge writer, NT strategy ID | S5/S8, PnL/UI | Keep | Trace NT fill -> bridge -> `record_open` for S8; add regression test. |
| F | F.1 portfolio_stats | Stop disk/CPU bomb | Not started | PG audit `:65-88`, `:92-110` | 6.5M rows, 1.35GB, 11.8s scans | Manager risk/diagnostics, UI polling, bridge writer | Whole system | P0 | Ship index/upsert/retention plan with rollback. |
| F | F.2 safety data | Fix `pnl_usdt` and risk persistence | Not started | PG audit `:17-18`, plan `:919`; S11 configs false | Kill-switch can be defeated | Strategy close logging, YAML | All strategies, NS4DCA critical | P0 | Audit all `log_trade_close` call sites and set persistence true sequentially. |
| F | F.3 concurrency | Fix command/healer TOCTOU | Not started | PG audit `:383-395`; F plan `:910` | B+ lifecycle CLI unsafe until fixed | Command bus, healer, bridge | Whole system | P0 before B+ mutating CLI | Use transactional claims and tests for duplicate container overlap. |
| F | F.4 schema drift | Fix reports endpoint and migration ledger | Failing | PG audit `:269-288`; pytest red | CI gates broken | DB init, tests, reports API | Whole system/API | P0 | Append ledger row, fix expected count, decide stale ledger rename. |
| F | F.5 indexes | Remove DB CPU/IO hotspots | Not started | PG audit `:292-361`, `:365-379`, `:985-999` | Missing covering/partial indexes | Manager queries, marketdata | UI/strategies | P1 | Add concurrent index migrations after F.4. |
| F | F.6 retention sweep | Bound table growth | Not started | PG audit `:39-42`, `:292-313` | Several tables never deleted | Hot-tier trim/cron | DB/UI | P1 | Add explicit retention jobs and tests. |
| F | F.7 security hardening | Reduce cross-strategy exposure | Not started | PG audit `:52-57`, plan `:914` | Requires operator decision | DB privileges/RLS/API | Whole system | P2 | Do after correctness-critical F.1-F.6. |
| F | F.8 schema hardening | Long-term constraints/types/FKs | Not started | PG audit `:45-49`, plan `:915` | High blast radius | Migrations, code type assumptions | Whole system | P2/high risk | Break into small migrations with rollback. |
| G | Active Phase G | User requested B/B+/E/F/G audit | Missing/stale | Active phases A/B/B+/D; Phase C cancelled: `PHASE_B_README.md:9-18`; old SLBT Phase G3 only in lifecycle history | No active NT-V3 Phase G spec exists | Documentation governance | Roadmap clarity | Needs deletion/definition | Mark no active Phase G; require a signed plan before scheduling any G work. |

---

## 5. Strategy-by-Strategy Audit

| Strategy | File | Runtime Status | Shared Dependencies | Phase Dependencies | Complexity Issues | Correctness Issues | Robustness Issues | Blast Radius | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| S1 V1C VisionDonchian | `VisionDonchianV1C_NT.py` | Healthy in prior Docker status but not Phase B migrated | Mixins at `:313-316`; MRO `:504-507`; health `:75-86`; fills `:1922`; events `:2026` | B.2, E.1, E.4 | Mixin chain; no-op config gates | `min_history_months: 12` can block candidates | Health/file path separate from actual signals | S1 family, filters, UI | Do not migrate until E.1 decision. |
| S1 V1.2 VisionDonchian | `VisionDonchianV1_2_NT.py` | Healthy in prior Docker status but not Phase B migrated | Mixins `:301-305`; MRO `:469-472`; health `:53-61`; fills `:1899`; events `:2002` | B.2/B.3, E.1, E.4 | Same family duplication | 12-month filter issue | Same health split | S1 family | Pair with S1 V1C filter decision. |
| S2 Zvwap | `ZvwapStrategy_NT.py` | Unhealthy; CLI validate target fails | Mixins `:72-77`; health `:81`; config `:165`; MRO `:317-320`; duplicate `init_nui_and_pg` at `:359` and `:722` | B.2, B1.T2, E.4 | Duplicate init method evidence | REG-V11 disabled, G-VWAP unwired in config | Health assertion failing | B.2 migration gate | Fix CLI/health before migration. |
| S3 Machete | `MacheteV8b_NT.py` | Unhealthy | Mixins `:50-55`; health `:59`; MRO `:294-297`; init `:350` and `:1022` | B.3, E.3 | Duplicate init; mixin chain | Rate-limit `_connect` history | Health assertion failing | B.3 | Defer until rate-limit/health path clean. |
| S4 RalliV1 | `RalliV1_NT.py` | Unhealthy and active reconciliation incident | Mixins/wiring `:41-57`; health `:75-80`; MRO `:113-116`; heartbeat `:444`; init `:473`; fill `:482-487`; on_bar `:883` | B.3, RC-004 | Mixin chain, health file, bridge state | Cached flat vs venue qty 578; malformed JSON; inferred fill/open | Can look running while health file missing | High, live execution | Block migration; fix state/health first. |
| S5 Elliot 30m | `ElliotV5HO_30m_NT.py` | Healthy/dry_run true in config | Mixins `:49-59`; health `:84-89`; MRO `:176-179`; heartbeat `:438-515`; fill `:686-693` | B.3, E.5 | Shared class-name risk with S8 | `startup_bars=400`; unwired gates; dry_run true | Writer-gap family risk | Elliot family | Audit with S8 before migration. |
| S6 AdaptiveTrend | `AdaptiveTrendV11_NT.py` | Healthy but not migrated | Mixins `:229-234`; huge signal classes `:441-1642`; MRO `:1799-1803`; fills `:2196-2211`; events `:2578` | B.2 first candidate, E.1/E.4 | Very large embedded indicator/signal area | Calibration can produce zero longs/shorts with insufficient data | Prior safety-first boot deadlock commit/revert | First B.2 proof | Use only after RC/B1 gates; high-value simplification candidate. |
| S7 VisionDonchianD | `VisionDonchianChand_NT.py` | Unhealthy | Mixins `:344-347`; MRO `:488-491`; health `:74-82`; fill `:2094`; event `:2224` | B.2, E.4 | Mixin chain | Phantom-position noise; min_history_months 0 deferred | Health assertion failing | S7 | Fix phantom/health before B.2. |
| S8 Elliot 5m | `ElliotV5HO_5m_NT.py` | Unhealthy | Mixins `:63-68`; health `:72`; config `:102`; MRO `:203-207`; fill `:474-479` | B.2, E.3/E.5 | Same family as S5 | NT fills but no `live_trades` rows per Phase E | Health assertion; rate-limit/reconcile stack | Elliot family, PnL/UI | Fix E.5 before migration. |
| S11 NS4DCA | `Newstrategy4dcaCTL_NT.py` | Healthy but PnL/risk config critical | Mixins `:115-119`; health `:50-61`; config `:188`; MRO `:345-348`; recovery guard `:1043`; fills `:1375-1381`; state load `:1607` | B.3, F.2 | Complex strategy saved last in plan | `risk_state_persistence_enabled: false`; `pnl_usdt` NULL for closed trades per PG audit | Restart can reset halt; kill-switch defeated | High safety | Fix F.2 before migration. |

---

## 6. Complexity, Wrapper, and Over-Engineering Audit

| File / Function | Lines | Current Design | Why It Is Too Complex | Runtime Risk | Simpler Design | Dependencies | Blast Radius | Evidence |
|---|---:|---|---|---|---|---|---|---|
| `strategies/shared/nui_bridge_actor.py` | 5826 LoC | Bridge actor combines DB writes, stats, recon, command polling, PnL/status | Too many responsibilities behind one runtime object | A bridge bug can affect UI, PnL, stats, live_trades, commands | During Phase B/F, split by proven seams only after tests; first stabilize writer/command paths | DB, manager, strategies | Whole system | Full audit; PG audit `:67-79`, `:96-106`, F.3 |
| `strategies/run.py` | 2370 LoC | Startup, config injection, supervisor, TradingNode build, gates | Hard to trace startup and failure ownership | Misconfiguration or hidden gate changes affect all strategies | Keep launcher but move only validated Phase B config paths, no new wrapper layer | Docker, strategies, settings | Whole fleet | Full audit `:858-909`, `:1554-1588`, `:1601-1888`, `:2242-2328` |
| Strategy mixin MRO | Strategy files | Strategies inherit multiple shared mixins | Fragile order; validator snapshot drift blocks CLI | Strategy boots can silently do wrong thing | Replace with explicit composed services via B.2/B.3 | Shared mixins, parity harness | All strategies | `PHASE_B_README.md:7`, `:79`; strategy evidence section 5 |
| Per-strategy health temp files | Strategy files + Docker | Health status depends on local files | Health can disagree with NT runtime and bridge state | S4 running with missing health file; unhealthy containers maybe active | Emit structured health states: process, NT node, bridge, last bar, execution state | Docker health, manager, health-monitor | Fleet monitoring | S4 evidence; `_HEALTH_FILE` lines section 5 |
| `nui_commands` command claim path | `nui/sdk/client.py:1282-1326` | SELECT then UPDATE commands | Non-atomic; unsafe for rolling overlap | Duplicate force-exit/pause/resume execution | Transactional `FOR UPDATE SKIP LOCKED` claim | B+ lifecycle CLI, manager | Whole fleet | PG audit `:383-395` |
| `portfolio_stats` plain insert path | Bridge actor `_insert_portfolio_stats_batch` | Inserts stats forever | Data model stores latest-value stats as unbounded history | DB CPU/disk saturation | Unique latest-value upsert plus retention if history needed | UI risk/diagnostics, bridge | Whole system | PG audit `:65-88`, `:92-110` |
| Single-writer tests allow multiple writers | Trade writer/healer/manager | Tests encode exceptions | Architecture claim is not true enough | Parallel final-state writes can diverge | Make writer ownership explicit; mark admin/healer as exceptional with transactional constraints | Manager/admin/healer | Trade state/PnL/UI | Writer evidence section 1 |

---

## 7. Codependency and Blast Radius Audit

| Proposed Change / TODO | Source Location | Direct Dependencies | Indirect Dependencies | Strategies Affected | Runtime Services Affected | UI / Monitoring Impact | Config / Docker Impact | Tests Required | Regression Risk | Rollback Plan |
|---|---|---|---|---|---|---|---|---|---|---|
| RC-001 instrument-provider health fix | `docker-compose.yml:587-618` | Image tools/health command | Health monitor, strategy startup | All strategies that depend on sidecar | instrument-provider, health-monitor | Removes false unhealthy | Dockerfile/compose | Container health smoke | Low | Revert healthcheck command/image change |
| RC-002 migration drift fix | `postgres/init/36_nui_commands_status_check.sql`; `tests/test_init_file_count.py` | DB ledger | Fresh init, schema drift CI | Whole fleet | Postgres | API stability via schema trust | Postgres init | Drift + init count tests | Medium | Revert migration file/test and restore ledger backup |
| RC-003 CLI snapshot fix | `ntv3/strategy/validate.py`, snapshot test fixtures | NS shared mixin signature | Migration ceremony | All strategies | CLI | None direct | None | CLI validate/deploy tests; all aliases validate | Medium | Revert snapshot/validator change |
| RC-004 S4 reconciliation/health root-cause | `RalliV1_NT.py`, bridge actor, health file | NT execution cache, venue state | PnL, live_trades | S4 first, pattern applies fleet | S4 container, DB | UI positions/trades | S4 config/container | Reconciliation scenario test | High | Stop S4, restore previous config/image; reconcile manually |
| F.1 portfolio_stats upsert/index | Bridge actor + migration | DB indexes/retention | UI polling, dashboard risk | Whole fleet | Postgres, manager, bridge | Large positive impact | Migration | Query plan + regression tests | High | Drop new index, disable upsert path, restore insert if needed |
| F.2 risk/PnL config fix | Strategy YAMLs, close log call sites | Strategy close paths | Kill-switch, risk state | All; NS4DCA critical | Strategy containers | Risk UI | YAML restart sequence | Unit tests for close logging and risk restart | High | Sequentially revert one strategy config at a time |
| F.3 atomic commands | `nui/sdk/client.py:1282-1326`, bridge/manager command paths | DB transaction semantics | B+ lifecycle CLI | All | SDK, manager | Command status UI | None | Concurrency test with duplicate consumers | High | Feature flag old command claim temporarily |
| B.2 S6 migration | `AdaptiveTrendV11_NT.py`; future services | B1 CLI, parity harness | Health, config, indicators | S6 | S6 container, DB | Strategy status/equity | S6 YAML/compose | 30-day parity + 1-day soak | High | `--legacy-on`, stop v2, resume v1 |
| E.5 Elliot writer gap | S5/S8 strategy files + bridge writer | NT strategy ID, fills | live_trades, PnL | S5/S8 | Strategy containers, DB | Trades/PnL UI | S5/S8 config | Fill-to-record regression test | High | Revert strategy_id override and bridge change |
| G-001 Phase G resolution | Docs only | Roadmap docs | None | None | None | None | None | Docs review | Low | Restore old text |

---

## 8. Git Commit and Push Cross-Check

| Commit / Push | Date | Claimed Purpose | Files Changed | Phase Affected | Runtime Used? | Later Conflict? | Complexity Impact | Verdict | Follow-up Required |
|---|---|---|---|---|---|---|---|---|---|
| `77408b0` | 2026-06 range | Data-updater log crash-loop best-effort | `ops/binance-data-updater/...`, follow-up `scripts/setup-host-dirs.sh` | Runtime correctness / A | Evidence incomplete | Not on origin/main in full audit | Reduces crash-loop fragility | Keep with tests | Commit/ship host-dir provisioning and test. |
| `072d846` | 2026-06 range | Demo forbid gate | Tests/demo config | B1 config quality | Yes in tests | None found | Reduces typo risk | Keep | Keep coverage green. |
| `39c11c0` | 2026-06 range | Config superset generator | CLI/config tooling | B1.T3 | Partial | No-op configs remain | Partial reduction | Modify | Add no-op/unwired detection. |
| `e702344` | 2026-06 range | `ntv3 strategy deploy` | CLI | B1.T2 | Test red | CLI failures | Intended simplification but incomplete | Modify | Fix failing deploy tests. |
| `2960392` | 2026-06 range | `ntv3 strategy validate` | CLI | B1.T2 | Test red | Broken by `15ccbb2` snapshot drift | Useful gate but currently blocks | Modify | Update snapshot/validator intentionally. |
| `ef6b5b7` | 2026-06 range | Parity harness | Test/tooling | B1.T4 | Unable to validate | No current run artifact found | Supports simplification if working | Investigate further | Produce demo parity evidence. |
| `3f81fda` | 2026-06 range | Pause persistence | `nui/sdk/client.py`, tests | E.2 | Code/test evidence | F.2 risk persistence still false | Correct fix, incomplete fleet effect | Keep with tests | Add restart runtime validation. |
| `57b6d89` | 2026-06 range | `pg_trade_writer` symbol normalization | SDK writer/tests | Runtime correctness | Code/test evidence | Single-writer still incomplete | Reduces boundary inconsistency | Keep | Include in writer ownership audit. |
| `1bdd534` | 2026-06 range | Kill-switch PnL units | Risk/PnL | F.2-related | Evidence incomplete | `pnl_usdt` still NULL for NS4DCA per PG audit | Fix did not close all PnL risk | Modify | Audit all close call sites. |
| `1a28586` | 2026-06 range | Phase D reclassification | Docs | D/B ordering | Yes in docs | None | Reduces unsafe sequencing | Keep | Keep D gated behind B+. |
| `3f87eb8` | 2026-06 range | Settings singleton | `nui/sdk/settings.py` | B1.T1 | Partial | Strategy runtime not fully load-bearing | Good foundation | Keep with tests | Extend only through explicit Phase B paths. |
| `90446d8` | 2026-06 range | Sidecar health/audit remediation | Sidecar/docker | A/E | Runtime false-negative remains | Healthcheck lacks curl | Intended simplification contradicted by runtime | Modify | Fix actual health command/image. |
| `15ccbb2` (NS) | 2026-06 range | REG-V11 disabled/warmup loud | Shared mixin/config | E/B1 | Yes; direct validate failure | Breaks NT-V3 signature snapshot | Adds useful logging but breaks gate | Modify | Update validator snapshot and review gate intent. |
| `9826fc1` then `9db9be8` (NS) | 2026-06 range | B0-2 S6 applied then reverted | S6 boot safety | D | Reverted | Demonstrates safety-first deadlock | Correctly blocked from B | Keep history | Do not restart D before B+. |

---

## 9. Runtime Failure and Robustness Audit

| Failure / Risk | Evidence | Source Location | Root Cause | Previous Fix Attempt | Why It Failed / Risk Remains | Blast Radius | Recommended Fix |
|---|---|---|---|---|---|---|---|
| S4 `ralliv1` price/state messages and reconciliation failure | Logs: `Cannot reconcile execution state`, malformed JSON decode, `cached_qty=0`, `venue_qty=578`, inferred fill/open; missing `/tmp/ralliv1_5m_health` | `RalliV1_NT.py:75-80`, `:482-487`, `:883`; bridge/reconcile path | Execution cache and venue state diverged; health file does not model this | Prior S4 commits `fe9afb8`, `d19911f`, `8ed84e3` addressed strategy logic/exit fallback, not current reconciliation root | Runtime still contradicts health and cached state | S4 live execution, DB, UI | Root-cause S4 before migration; add health state for reconciliation status. |
| Instrument-provider unhealthy while HTTP `/health` works | Docker inspect: `/bin/sh: 1: curl: not found`; logs show `GET /health 200 OK` | `docker-compose.yml:587-618` | Healthcheck command missing dependency | `90446d8` sidecar remediation | Healthcheck still false-negative | Whole fleet monitoring | Replace healthcheck with available binary or install curl; add test. |
| CLI validate red | Pytest red; `ntv3 strategy validate s2-zvwap-strategy` fails snapshot | `ntv3/strategy/validate.py`; shared mixin snapshots | NS shared mixin gained `_sl_reg_warn_warmup` | `2960392` introduced validator; `15ccbb2` changed shared mixin | Snapshot/gate not updated intentionally | All migrations | Fix validator/snapshot after reviewing whether method is desired. |
| Migration drift red | Pytest: migration 36 ledger row missing and expected count stale | `postgres/init/36_nui_commands_status_check.sql`; `test_init_file_count.py` | Migration inserted without ledger row | Phase F documented it | Not yet fixed | DB CI, all migrations | Fix F.4 first. |
| `portfolio_stats` DB pressure | PG audit: 6.5M rows, 1.35GB, 11.8s scans every 30s | `nui_bridge_actor.py` writer; manager risk/diagnostics routers | Latest-value stats stored as unbounded inserts | None complete | Ongoing CPU/disk risk | Whole system | F.1 before B migrations. |
| `pnl_usdt` NULL/risk reset | PG audit DB-001/DB-002 | Close logging call sites; strategy YAML risk persistence | Missing `pnl_abs`, persistence false | `1bdd534` partial PnL units; `3f81fda` pause persistence | Does not cover all strategies/risk state | Kill-switch | F.2 immediate. |
| Command double execution risk | PG audit C3 | `nui/sdk/client.py:1282-1326` | Non-atomic SELECT then UPDATE | None complete | B+ mutating CLI would amplify risk | All strategies | F.3 before lifecycle mutating verbs. |
| Reports positions endpoint broken | PG audit SCH-003 | `nui/manager/routers/reports.py:229` | `opened_at` column does not exist; should be `entry_ts` | None complete | Every call 500 per audit | UI/API | F.4 with test. |

---

## 10. Existing TODO Audit

| Existing TODO | Source | Phase | Current Status | Evidence | Issue With Current TODO | Corrected Version | Dependencies | Blast Radius | Development Instruction |
|---|---|---|---|---|---|---|---|---|---|
| Data-updater host-dir provisioning | Section 20 item 1 | Runtime correctness | Keep | `COMPLEXITY_REDESIGN...:1818`; `scripts/setup-host-dirs.sh:58`; `tests/test_setup_host_dirs.py:17` | Good item but not B/B+ completion; must be P0/RC if crash-loop still active | RC-006: ship host-dir provisioning fix with test and architecture note | Docker/log dirs | data-updater | Commit docs/test/code together. |
| A2.T3 ledger drift | Section 20 item 2 | F.4 | Modify | `COMPLEXITY_REDESIGN...:1819`; PG audit `:269-288` | Must be promoted to P0 before any DB work | RC-002/F.4 migration drift fix | Postgres | Whole system | Append ledger row, update expected count, handle stale rows. |
| A3.T3 import error target | Section 20 item 3 | B1 quality | Modify | `COMPLEXITY_REDESIGN...:1820`; `tests/test_no_silent_import_error.py:13` | Less urgent than red CLI and runtime health | Fold into B1 acceptance gate after CLI green | CI | Strategies | Do not block P0 fixes. |
| A3.T2 single-writer hardening | Section 20 item 4 | F.3/F.6 | Modify | `COMPLEXITY_REDESIGN...:1821`; PG audit `:292`, `:383`, `:997` | Mixed command retention/TOCTOU and trade writer ownership | Split into F.3 command atomicity, F.6 retention, CR-003 writer ownership | DB/SDK/manager | Whole system | Split and test separately. |
| A4.T3 `op_id UNIQUE` | Section 20 item 5 | F.3/B+ | Modify | `COMPLEXITY_REDESIGN...:1822`; `postgres/init/27_manager_tables.sql:60`; `docs/OPS_RUNBOOK_v2.md:355` | Should be part of command idempotency design, not standalone schema tweak | Include in F.3 command atomicity package | `nui_commands` | Lifecycle CLI | Add idempotency tests. |
| Phase A signoff/smoke | Section 20 item 6 | Governance | Keep | `COMPLEXITY_REDESIGN...:1823` | Not a technical B blocker if runtime is red | DOC-003: mark Phase A signoff status with runtime caveat | Docs | Governance | Do after P0 audit corrections. |
| B.2 migrations | Section 20 item 7 | B | Blocked | `COMPLEXITY_REDESIGN...:1824`; B1 red | Missing blocker checklist | B-006: start B.2 only after RC/B1 gates | Strategies | First 5 | Add preflight gate. |
| B.3 migrations | Section 20 item 8 | B | Blocked | `COMPLEXITY_REDESIGN...:1825`; S4 incident | Missing carve-out for unsafe S4 | B-007: start B.3 only after B.2 and S4/Elliot fixes | Strategies | Last 5 | Reorder/cutover plan. |
| Phase B acceptance | Section 20 item 9 | B | Modify | `COMPLEXITY_REDESIGN...:1826`; CLI red | Says B.1 done incorrectly | B-001..B-005 acceptance tasks | CLI/parity/docs | All migrations | Replace. |
| B+.1 lifecycle CLI | Section 20 item 10 | B+ | Split | `COMPLEXITY_REDESIGN...:1827`; PG audit C3 | Mutating verbs unsafe before command atomicity | BP-001 read-only first, BP-002 mutating after F.3 | Command bus | All strategies | Split by risk. |
| B+.2 SDK helpers | Section 20 item 11 | B+ | Modify | `COMPLEXITY_REDESIGN...:1828` | Would add wrappers before services exist | BP-003 derive helpers after first migration | B.2 | Strategies | Build from extracted duplication only. |
| B+.3 warnings | Section 20 item 12 | B+ | Blocked | `COMPLEXITY_REDESIGN...:1829` | Cannot warn on old APIs before v2 exists | BP-004 after first v2 strategy | CI | Strategies | Gate after B.2 proof. |
| B+.4 `ntv3 dev` | Section 20 item 13 | B+ | Defer | `COMPLEXITY_REDESIGN...:1830` | Useful but not correctness-critical | BP-005 after CLI baseline | CLI/dev | Dev only | Defer behind P0/P1. |
| Phase D | Section 20 item 14 | D | Keep deferred | `COMPLEXITY_REDESIGN...:1831`; `PHASE_B_README.md:18` | User asked B/B+/E/F/G; D should remain out of active cycle | DOC-004: state D remains after B+ | Docs | Strategy boot | No implementation now. |
| Phase E | Section 20 item 15 | E | Modify | `COMPLEXITY_REDESIGN...:1832`; E doc `:851-872` | Needs per-strategy corrected tasks | E-001..E-005 | Data/config/strategies | Silent-trade stack | Split into testable tasks. |
| Phase F | Section 20 item 16 | F | Keep/promote | `COMPLEXITY_REDESIGN...:1833`; PG audit | Some F tasks are P0 blockers before B | F-001..F-008 | Postgres | Whole system | Promote F.1-F.4/F.2. |
| Phase C deferred | Section 20 item 17 | C | Keep | `COMPLEXITY_REDESIGN...:1834`; `PHASE_B_README.md:106-108` | Correct but missing G status | DOC-005 include C deferred and G absent | Docs | Roadmap | Add explicit G resolution. |

---

## 11. Corrected Development TODO Section

| ID | Priority | Phase | Category | Corrected TODO | Reason | Evidence | Dependencies | Co-dependencies | Blast Radius | Detailed Development Instruction | Tests Required | Runtime Validation | Definition of Done |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| RC-001 | P0 | Pre-B | Runtime Correctness | Fix instrument-provider health false-negative | Monitoring is currently untrustworthy | `docker-compose.yml:587-618`; logs `/health 200`, Docker `curl: not found` | Docker image/compose | Health monitor | Whole fleet monitoring | Replace healthcheck with available command or install curl; keep endpoint unchanged | Container health smoke | `docker ps` shows healthy and `/health` returns 200 | Sidecar health reflects endpoint truth. |
| RC-002 | P0 | F.4 | Runtime Correctness | Repair migration 36 ledger and init-count drift | DB migration gate is red | PG audit `:269-288`; pytest drift failures | Postgres init | F.4 | Whole system | Append ledger row, update expected count, decide stale ledger rename | `test_schema_migrations_drift.py`, `test_init_file_count.py` | Fresh init and live ledger check | Migration tests pass. |
| RC-003 | P0 | B.1 | Runtime Correctness | Fix `ntv3 strategy validate` snapshot drift | B migration ceremony is blocked | CLI red; `15ccbb2` added `_sl_reg_warn_warmup` | NS shared mixin | B1.T2 | All strategies | Review method intent, update snapshot/validator, rerun all aliases | CLI validate/deploy tests | All fleet aliases validate | B.1 CLI gate green. |
| RC-004 | P0 | Pre-B | Runtime Correctness | Root-cause S4 Ralli reconciliation and missing health | Live strategy state is unsafe | S4 logs and health file evidence; `RalliV1_NT.py:75-80` | NT execution cache, bridge | Health model | S4, trade state | Trace venue/cached state divergence; do not migrate S4 until clean | Reconciliation regression test | S4 health file/status/reconciliation agree | No discrepancy or malformed JSON over soak. |
| RC-005 | P0 | Pre-B | Runtime Correctness | Define structured strategy health states | Current health files hide real failure modes | S2/S3/S4/S7/S8 health failures; S4 running with missing file | Strategy files, health-monitor | B migrations | Whole fleet | Document and then implement process/NT/bridge/bar/execution health states | Health tests | Health endpoint matches Docker and logs | Health is actionable and non-misleading. |
| RC-006 | P0 | Pre-B | Runtime Correctness | Ship data-updater host-dir provisioning fix | Prevent log permission crash-loop recurrence | Section 20 old item; `scripts/setup-host-dirs.sh:58`; `tests/test_setup_host_dirs.py:17` | Host dirs | Docker | data-updater | Commit setup script, test, architecture note | `tests/test_setup_host_dirs.py` | data-updater starts with writable log dir | Fix present in repo and runtime. |
| B-001 | P1 | B.1 | Phase B | Reclassify B.1 as incomplete until CLI/parity/settings evidence is green | Current plan incorrectly says B.1 done | `COMPLEXITY_REDESIGN...:1826`; CLI red | RC-003 | B-002..B-005 | All migrations | Update plan/docs and block B.2 | Docs review | None | Plan no longer permits migration on red B.1. |
| B-002 | P1 | B.1 | Phase B | Make Settings load-bearing only for new Phase B paths first | Avoid broad hidden config rewrite | `nui/sdk/settings.py:96-118`, `:307-318`; `strategies/run.py:858-909` | CLI green | Config audit | New code paths | Move one explicit path at a time with tests | Settings tests | New code path reads Settings | No duplicate env default in migrated path. |
| B-003 | P1 | B.1 | Phase B | Add no-op/unwired config detection to validation | Config centralization is incomplete | S1 no-op gates, S11 no-op toggles, S6 no-op threshold | RC-003 | E.4 | All strategies | Extend validator to report documented no-op fields | Validator fixture tests | Fleet validate reports zero unknown active fields | Operators are not misled by config. |
| B-004 | P1 | B.1 | Phase B | Produce a demo parity-harness run artifact | Harness is required but current evidence is incomplete | `PHASE_B_README.md:62`, `:134`; commit `ef6b5b7` | Historical data | B.2 | All migrations | Run old/new demo through 30-day harness and save output | Parity harness test | Artifact checked into audit/digest | Parity gate proven. |
| B-005 | P1 | B.1 | Phase B | Correct strategy-author/operator docs after gates | Docs currently stale/contradict runtime | `ARCHITECTURE.md:113-117`; plan section 20 | B-001..B-004 | DOC tasks | Developers/operators | Update docs only after truth is established | Docs lint if available | None | Docs match current runtime. |
| B-006 | P1 | B.2 | Phase B | Migrate S6 first only after RC/B1 gates | S6 is planned first but not safe while gates are red | `PHASE_B_README.md:70-81`; S6 evidence | RC-001..RC-005, B-001..B-004 | E.1/E.4 | S6 and shared services | Generate v2, parity, demo container, one-day soak, legacy rollback | Parity + validate + soak checks | S6 v2 matches v1 | First composed-service strategy proven. |
| B-007 | P1 | B.2/B.3 | Phase B | Re-sequence remaining strategy migrations based on health and E/F blockers | Old order ignores current unhealthy/risky state | Docker health; S4/S8/S11 risks | B-006 | E/F tasks | All strategies | Produce migration order with explicit carve-outs | Validate each alias | One-day soak per strategy | No strategy migrates with unresolved P0 issue. |
| BP-001 | P1 | B+ | Phase B+ | Split lifecycle CLI into read-only and mutating verbs | Mutating verbs unsafe with command TOCTOU | `PHASE_B_README.md:98`; PG audit `:383-395` | RC-003 | F-003 | All strategies | Implement/status/logs first after CLI green; block pause/resume/restart/force-exit | CLI tests | Status matches manager/Docker | Read-only lifecycle commands green. |
| BP-002 | P1 | B+ | Phase B+ | Block mutating lifecycle verbs until command atomicity and idempotency are fixed | Prevent duplicate force-exit/pause | PG audit C3; old `op_id` TODO | F-003 | F-006 | Whole fleet | Implement after F.3 with idempotent `op_id` semantics | Concurrency/idempotency tests | Duplicate consumer simulation safe | Mutating commands execute once. |
| BP-003 | P2 | B+ | Phase B+ | Derive SDK helpers only after first composed-service migration | Avoid helper abstraction before knowing real duplication | `PHASE_B_README.md:100`; no composed service exists | B-006 | B-007 | Future strategies | Extract repeated code from S6 migration; do not create generic helpers upfront | Unit tests for extracted helpers | S6/S1 proof | Helpers remove more code than they add. |
| BP-004 | P2 | B+ | Phase B+ | Add deprecation warnings and `NT004` only after v2 path exists | Prevent warning-only churn | `PHASE_B_README.md:102` | B-006 | BP-003 | CI/all strategies | Warn on old mixin imports after v2 proof | Lint test | None | New code cannot import v1 modules. |
| BP-005 | P3 | B+ | Phase B+ | Defer `ntv3 dev` until CLI and first migration are stable | Not live-correctness critical | `PHASE_B_README.md:104` | RC/B gates | BP-001 | Dev workflow | Keep out of P0/P1 cycle | CLI tests later | Local smoke later | Dev workflow does not distract from runtime fixes. |
| E-001 | P1 | E.1 | Phase E | Decide S1/S6 history fix: backfill, filter relax, or hybrid | Current 12-month filters conflict with 6-month data | `COMPLEXITY_REDESIGN...:857`, `:866`; S1 YAMLs | PG marketdata | B-007 | S1/S6 | Create behavior memo, then implement chosen path | Candidate filter tests | Candidates pass expected history gate | Zero-trade root cause closed or documented. |
| E-002 | P1 | E.2 | Phase E | Validate pause persistence across restart | Code exists but runtime proof missing | commit `3f81fda`; `nui/sdk/client.py:490`, `:716` | Strategy restart | F-002 | All | Run demo pause/restart/resume scenario | Existing + restart test | Pause survives restart | E.2 signed off with runtime proof. |
| E-003 | P1 | E.3 | Phase E | Separate sidecar health fix from Binance IP/rate-limit plan | Avoid conflating false health with venue limit | `COMPLEXITY_REDESIGN...:859`, `:868`; RC-001 | RC-001 | Operator network decision | S3/S5/S8 | After RC-001, collect real `-1003` evidence and choose proxy/key/limit plan | Log-based test where possible | No rate-limit wedge during restart | E.3 plan evidence-backed. |
| E-004 | P1 | E.4 | Phase E | Build per-strategy gate truth table | Gates/no-op fields can silently block trades | `COMPLEXITY_REDESIGN...:860`, `:869`; configs section 1 | B-003 | E-001 | S1/S5/S6/S7/S8 | For each strategy, map code gate, config key, active/no-op, expected backtest state | Gate registry tests | Gate status visible in health/UI | No hidden gate blocks. |
| E-005 | P1 | E.5 | Phase E | Trace S8/S5 fill-to-`live_trades` writer gap | NT fills without DB rows breaks PnL/UI | `COMPLEXITY_REDESIGN...:860`, `:870` | Writer ownership | F-002/F-003 | S5/S8 | Trace fill event path to `record_open`; fix strategy_id collision or writer path after proof | Fill-to-row regression | New fill creates row | Elliot writer gap closed. |
| F-001 | P0 | F.1 | Phase F | Fix `portfolio_stats` upsert/index/retention | DB CPU/disk bomb | PG audit `:65-110` | RC-002 | F-005/F-006 | Whole system | Add concurrent unique/covering indexes, change insert to upsert, define retention | Query plan/unit tests | Query time and row growth bounded | CPU/disk pressure resolved. |
| F-002 | P0 | F.2 | Phase F | Fix `pnl_usdt` NULL and enable risk-state persistence | Kill-switch can be defeated | PG audit `:17-18`, plan `:919`; S11 YAML false | Strategy configs/call sites | E-002 | All, NS4DCA critical | Audit all close calls for `pnl_abs`; set persistence true sequentially | Close logging tests | Restart retains halt/HWM | Kill-switch data complete. |
| F-003 | P0 | F.3 | Phase F | Make command claiming atomic and idempotent | Required before mutating lifecycle CLI | PG audit `:383-395`; old `op_id` TODO | `nui_commands` schema | BP-002 | Whole fleet | Use transaction and `FOR UPDATE SKIP LOCKED`; add `op_id` uniqueness if needed | Concurrency tests | Duplicate consumers execute once | Command bus safe. |
| F-004 | P0 | F.4 | Phase F | Fix reports endpoint and migration CI drift | API and CI broken | PG audit `:21`, `:265`, `:269-288` | RC-002 | F-005 | API/DB | Fix `opened_at` to `entry_ts`; migration ledger/count | API + migration tests | `/reports/positions` returns 200 | F.4 green. |
| F-005 | P1 | F.5 | Phase F | Add missing concurrent indexes | Reduce persistent scans | PG audit `:292-361`, `:365-379`, `:985-999` | F-004 | F-001 | DB/UI/strategies | Add concurrent migrations only | Query plan tests | Lower seq scans/latency | Indexes used by target queries. |
| F-006 | P1 | F.6 | Phase F | Add retention for command/events/equity tables | Prevent unbounded growth | PG audit `:39-42`, `:292-313` | F-004 | F-001/F-005 | DB/UI | Add explicit delete jobs/windows | Retention tests | Rows age out as expected | Growth bounded. |
| F-007 | P2 | F.7 | Phase F | Stage DB security hardening | Cross-strategy exposure risk | PG audit `:52-57`, plan `:914` | Operator decision | F-004 | Whole system | Split RLS/privileges/notify/API errors into separate PRs | Security tests | No cross-strategy leakage | Hardened without breaking runtime. |
| F-008 | P2 | F.8 | Phase F | Break schema hardening into small migrations | High blast radius structural fixes | PG audit `:45-49`, plan `:915` | F-004 | F-005 | Whole system | One constraint/type/FK group at a time with rollback | Migration + app tests | No write failures | Structural constraints enforced. |
| G-001 | P3 | G | Documentation | Resolve Phase G as missing/stale | No active NT-V3 Phase G exists | `PHASE_B_README.md:9-18`; old SLBT Phase G only | Roadmap owner | DOC tasks | Docs | State no active Phase G; require signed plan to create one | Docs review | None | Roadmap has no phantom G tasks. |
| CR-001 | P1 | Cross | Complexity Reduction | Do not create SDK helpers before removing a real repeated pattern | Prevent new wrappers | B+ helper evidence | B-006 | BP-003 | Strategies | Add rule to plan | Docs review | None | Abstractions justified by deletion. |
| CR-002 | P1 | Cross | Complexity Reduction | Replace health-file-only model with structured health | Current health path misleading | S4/S2/S3/S7/S8 evidence | RC-005 | B migrations | Whole fleet | Implement after health design | Health tests | Docker/UI/log agreement | Health path traceable. |
| CR-003 | P1 | Cross | Complexity Reduction | Re-audit live_trades writer ownership | Single-writer claim incomplete | Writer evidence section 1 | F-002/F-003 | E-005 | DB/PnL/UI | Mark canonical writer and constrain exceptions | Writer tests | No duplicate final-state writes | Ownership explicit. |
| ST-001 | P1 | Strategy | Strategy Cleanup | S4 remediation before any migration | Active runtime discrepancy | S4 evidence | RC-004 | B-007 | S4 | Root cause then re-soak | Reconciliation test | Clean logs/health | S4 safe or carved out. |
| ST-002 | P1 | Strategy | Strategy Cleanup | S8/S5 Elliot writer and strategy-id audit | Fill-to-row gap | E.5 evidence | E-005 | F-002 | S5/S8 | Trace and test writer path | Fill regression | Fill appears in DB/UI | Elliot path reliable. |
| ST-003 | P1 | Strategy | Strategy Cleanup | S11 risk/PnL correction before B.3 | Kill-switch risk | S11 config false; PG audit PnL | F-002 | B-007 | S11 | Fix config/call sites | Risk/PnL tests | Restart risk state intact | NS4DCA safety restored. |
| TV-001 | P0 | Tests | Testing | Keep CLI tests in B.1 required gate | Current tests red | CLI pytest | RC-003 | B-001 | All strategies | Make test command part of DoD | CLI tests | All aliases validate | No B migration with red CLI. |
| TV-002 | P0 | Tests | Testing | Keep migration drift tests in F.4 required gate | Current tests red | PG audit/pytest | RC-002 | F-004 | DB | Make tests mandatory | Drift/init tests | Fresh init works | No DB work on broken gate. |
| TV-003 | P1 | Tests | Testing | Add parity artifact requirement for each migration | Prevent unvalidated behavior change | `PHASE_B_README.md:134` | B-004 | B-006/B-007 | Strategies | Store artifact per strategy | Parity harness | 1-day soak | Equivalence proven. |
| DOC-001 | P0 | Docs | Documentation | Replace old Section 20 with corrected roadmap | Old TODOs are stale/unsafe | `COMPLEXITY_REDESIGN...:1816-1834` | This audit | All phases | Roadmap | Patch active plan section | Docs review | None | Active roadmap matches evidence. |
| DOC-002 | P1 | Docs | Documentation | Correct architecture doc stale claims | Architecture says manager monolith ~4,600 lines | `ARCHITECTURE.md:113-117`; actual 764 lines | DOC-001 | B docs | Developers | Update after roadmap accepted | Docs review | None | Docs no longer contradict code. |
| DOC-003 | P3 | Docs | Documentation | Mark Phase F audit as canonical or uncommitted | Source audit currently working-tree-only | `postgres/audits/PG_AUDIT_01_2026-06-07.md` | Repo owner | F tasks | F roadmap | Commit or explicitly mark draft | Docs review | None | Phase F source status clear. |

---

## 12. Detailed Development Instructions for Each TODO

The table in section 11 is the active execution contract. The detailed instruction pattern for every item is:

1. Change only the files named in the TODO evidence/dependencies.
2. Remove or simplify only the behavior named in the TODO.
3. Keep live trading behavior unchanged unless the TODO explicitly calls for a runtime correctness fix.
4. Run the tests listed in the TODO before claiming completion.
5. Perform the runtime validation listed in the TODO before rollout/signoff.
6. Use the rollback plan in section 7 for all P0/P1 runtime or database changes.

### TODO ID: RC-001

Goal: Make instrument-provider health truthful.  
Evidence: `docker-compose.yml:587-618`; Docker healthcheck fails with `curl: not found` while logs show `/health 200`.  
Required change: Update the healthcheck to use a binary present in the image, or install `curl` in the image. Do not change the `/health` API shape.  
Dependencies and co-dependencies: health-monitor, Docker compose, strategy sidecar consumers.  
Blast radius: Fleet monitoring only; low strategy behavior risk.  
Tests required: Container health smoke; compose config validation.  
Runtime validation: `docker ps` shows instrument-provider healthy and direct `/health` returns 200.  
Definition of done: Docker health and endpoint agree for one full health interval.  
Rollback: Revert healthcheck/image change.

### TODO ID: RC-002 / F-004

Goal: Restore migration gate trust.  
Evidence: `postgres/audits/PG_AUDIT_01_2026-06-07.md:269-288`; pytest migration drift failures.  
Required change: Append the missing `schema_migrations` insert to migration 36, update `EXPECTED_COUNT` to match actual init files, and decide how to reconcile stale live ledger rows. Fix `reports.py` `opened_at` -> `entry_ts` as part of F.4.  
Dependencies: Postgres init, schema drift tests, reports API.  
Blast radius: Whole DB governance and API reports endpoint.  
Tests required: `test_schema_migrations_drift.py`, `test_init_file_count.py`, reports endpoint regression.  
Runtime validation: Fresh init passes and `/reports/positions` returns 200.  
Definition of done: CI migration gates green and live ledger policy documented.  
Rollback: Revert SQL/test/API changes and restore DB backup/ledger state if applied live.

### TODO ID: RC-003 / B-001

Goal: Restore B.1 CLI acceptance.  
Evidence: CLI tests red; direct `ntv3 strategy validate s2-zvwap-strategy` fails on `SLGateMixin::_sl_reg_warn_warmup`; NS commit `15ccbb2`.  
Required change: Review whether `_sl_reg_warn_warmup` is an intended stable API. If yes, update the signature snapshot and validator expectation. If no, remove/rename it in the strategy repo in a separate implementation cycle.  
Dependencies: NS shared mixins, NT-V3 validator fixtures, migration ceremony.  
Blast radius: All strategy migration validation.  
Tests required: `tests/test_ntv3_cli_validate.py`, `tests/test_ntv3_cli_deploy.py`, direct validate for all aliases.  
Runtime validation: None required before code rollout, but migration remains blocked until all aliases validate.  
Definition of done: CLI tests green and Section 20 no longer says B.1 is done until this evidence exists.  
Rollback: Revert snapshot/validator update.

### TODO ID: RC-004 / ST-001

Goal: Make S4 Ralli state safe and diagnosable before migration.  
Evidence: S4 logs show reconciliation failure, malformed JSON, cached flat vs venue quantity 578, inferred fill/open; `RalliV1_NT.py:75-80`, `:482-487`, `:883`.  
Required change: Trace the point of origin: malformed persisted/exchange payload, NT execution cache, bridge reconcile adopt, or strategy fill handling. Do not change entry/exit logic until the state divergence is isolated.  
Dependencies: NT execution state, bridge actor, health file, live_trades, venue state.  
Blast radius: S4 live trading and any shared reconciliation code.  
Tests required: Reconciliation scenario test using cached flat + venue open mismatch.  
Runtime validation: S4 health, NT logs, DB position, and venue position agree over soak.  
Definition of done: No reconciliation errors or missing health file across the soak window.  
Rollback: Stop S4, restore previous image/config, and manually reconcile venue position.

### TODO ID: F-001

Goal: Remove `portfolio_stats` CPU/disk bomb.  
Evidence: PG audit `:65-110`: 6.5M rows, 1.35GB, 11.8s scans, no retention, plain insert.  
Required change: Add concurrent covering/unique indexes, convert latest-value stat writes to upsert, and define whether historical stats are retained separately.  
Dependencies: Bridge writer, manager diagnostics/risk queries, frontend 30s polling.  
Blast radius: Whole UI/DB performance; high risk because it changes write semantics.  
Tests required: Query plan regression, writer unit test, migration test.  
Runtime validation: Row count stops linear growth; query latency drops; CPU stabilizes.  
Definition of done: Target queries use indexes and no dashboard poll causes full-table scan.  
Rollback: Drop new index/upsert change, restore insert path, and replay backup if needed.

### TODO ID: F-002 / ST-003

Goal: Restore kill-switch correctness across restarts and closed trades.  
Evidence: PG audit `:17-18`; S11 configs `ns4dca_ctl_nt_config.yaml:288`, `ns4dca_ctl_nt_futures_config.yaml:59`; plan `:919`.  
Required change: Audit all `log_trade_close()` call sites for missing `pnl_abs`; set risk persistence true in fleet YAMLs with sequential restarts only.  
Dependencies: Strategy configs, close logging, risk_state, kill-switch daemon.  
Blast radius: Whole fleet risk behavior; NS4DCA critical.  
Tests required: Close logging writes non-null `pnl_usdt`; risk state survives restart.  
Runtime validation: Strategy restart preserves HWM/halt flag and closed trades have `pnl_usdt`.  
Definition of done: No strategy has false persistence or null close PnL in the validated path.  
Rollback: Revert one strategy config at a time and restore previous risk state row.

### TODO ID: F-003 / BP-002

Goal: Make commands safe before adding mutating lifecycle CLI verbs.  
Evidence: PG audit `:383-395`; old plan item `op_id UNIQUE` at `COMPLEXITY_REDESIGN...:1822`.  
Required change: Replace SELECT-then-UPDATE with transactional claim using row locking; add idempotency key/`op_id` uniqueness if mutating CLI commands can be retried.  
Dependencies: `nui/sdk/client.py`, manager command writers, `nui_commands` schema.  
Blast radius: All pause/resume/force-exit/restart flows.  
Tests required: Duplicate consumer concurrency test; idempotency retry test.  
Runtime validation: Simulated rolling overlap executes a command exactly once.  
Definition of done: Mutating lifecycle verbs are unblocked only after command bus proof.  
Rollback: Feature flag old claim path for emergency, then revert migration/code.

### TODO IDs: B-006 / B-007

Goal: Resume Phase B migrations with proof, not optimism.  
Evidence: `PHASE_B_README.md:68-92`, `:125-137`; strategies still use mixins; health/CLI gates red.  
Required change: After RC/B1 gates, migrate S6 first to composed services with parity, demo v2 container, one-day soak, and `--legacy-on` rollback. Re-sequence later strategies based on active health/E/F blockers.  
Dependencies: RC-001..RC-005, B-001..B-004, E/F blockers.  
Blast radius: Starts with S6; later all strategies.  
Tests required: Validator, parity harness, strategy-specific unit tests.  
Runtime validation: v2 side-by-side soak with matching health/equity/trades.  
Definition of done: One strategy proven on composed services before helpers/deprecation warnings.  
Rollback: Stop v2, flip `--legacy-on`, keep v1 running.

### TODO IDs: E-001 through E-005

Goal: Resolve chronic zero-trade and writer-gap causes with per-strategy evidence.  
Evidence: `COMPLEXITY_REDESIGN...:855-870`; strategy config evidence in section 1; E.2 commit `3f81fda`.  
Required change: Treat each E item as its own root-cause fix: decide history/filter policy, prove pause persistence, separate sidecar health from Binance rate limits, build gate truth tables, and trace Elliot fill-to-row gaps.  
Dependencies: Marketdata DB, configs, bridge writer, health, operator network decision.  
Blast radius: S1/S6/S3/S5/S7/S8 primarily, with fleet-wide config lessons.  
Tests required: Gate tests, pause restart test, fill-to-row test, filter candidate tests.  
Runtime validation: Previously silent strategies show either valid trade candidates or explicit documented blockers.  
Definition of done: No strategy can be silent without a visible reason.  
Rollback: Per-strategy config/code rollback; no fleet-wide restart without sequential plan.

### TODO ID: G-001

Goal: Remove phantom roadmap ambiguity.  
Evidence: Active docs list A/B/B+/D and cancelled C at `PHASE_B_README.md:9-18`, `:106-108`; no active NT-V3 Phase G source was found.  
Required change: Mark Phase G as missing/stale in the roadmap. Do not schedule G work unless a new signed plan defines it.  
Dependencies: Documentation only.  
Blast radius: Roadmap clarity.  
Tests required: Docs review.  
Runtime validation: None.  
Definition of done: Section 20 states Phase G status explicitly.  
Rollback: Restore prior text if a real Phase G source is later provided.

For remaining TODOs in section 11 (`BP-003`, `BP-004`, `BP-005`, `CR-*`, `TV-*`, `DOC-*`), the detailed instruction is exactly the row text plus this rule: do not implement any abstraction or documentation claim until the evidence dependency in the row is green.

---

## 13. Highest-Risk Areas

| Risk Area | Evidence | Why it is high risk | Blocked work |
|---|---|---|---|
| S4 Ralli execution/reconciliation | S4 runtime logs and missing health file | Live state can diverge from venue while health is misleading | B.3 S4 migration, fleet health claims |
| PostgreSQL `portfolio_stats` | PG audit `:65-110` | CPU/disk pressure can starve strategy writes and UI queries | B migrations, runtime reliability |
| Kill-switch PnL/risk persistence | PG audit `:17-18`; S11 config false | Safety controls can reset or miss losses | Live trading correctness, Phase F signoff |
| Command bus atomicity | PG audit `:383-395` | Mutating lifecycle commands can double-execute | B+ mutating CLI |
| CLI validation | CLI tests red; S2 validate fails | Migration ceremony cannot be trusted | B.2/B.3 |
| Health model | Five unhealthy containers plus false sidecar health | Operators cannot distinguish false negative from live failure | Soak validation, rollout decisions |

---

## 14. Recommended Execution Order

1. Patch the active roadmap docs: `DOC-001`, `G-001`.
2. Clear P0 runtime correctness and gate failures: `RC-001`, `RC-002/F-004`, `RC-003`, `RC-004`, `RC-006`.
3. Clear Phase F safety and database blockers: `F-002`, `F-001`, `F-003`, then `F-005/F-006`.
4. Revalidate Phase B.1: `B-001` through `B-005`.
5. Execute Phase E root-cause tasks that affect migration baselines: `E-001`, `E-004`, `E-005`; validate `E-002`; plan `E-003`.
6. Start B.2 with S6 only: `B-006`.
7. Re-sequence and execute remaining B.2/B.3 migrations: `B-007`.
8. Start B+ read-only CLI: `BP-001`; then mutating verbs after `F-003`: `BP-002`.
9. Derive SDK helpers and deprecation warnings only after at least one composed-service migration proves the pattern: `BP-003`, `BP-004`.
10. Defer `ntv3 dev` and Phase D until B/B+ are actually signed off: `BP-005`, Phase D.

---

## 15. Final Verdict

| Question | Verdict | Evidence |
|---|---|---|
| Is the current complexity redesign path still correct? | Yes in direction, no in current sequencing. | Phase B/B+ intent is sound (`PHASE_B_README.md:42-104`), but Section 20 incorrectly says B.1 is done while CLI tests are red. |
| Has the redesign reduced complexity so far? | Partially. | Manager carve-out and Settings/CLI foundations help, but strategies still use mixins and major black-box runtime surfaces remain. |
| Which phases are aligned? | Phase B intent, B+ intent if gated, E root-cause work, F hardening. | B docs `:52-104`; E/F plan `COMPLEXITY_REDESIGN...:851-936`. |
| Which phases are drifting? | B.1 acceptance and B+ sequencing are drifting; Phase G is phantom/stale. | Old Section 20 `:1826-1830`; no active G in `PHASE_B_README.md:9-18`. |
| What must change before continuing implementation? | Fix runtime/gate blockers and replace Section 20 with this corrected roadmap. | RC/F/B tasks in section 11. |
| Which corrected TODO list should be used? | Section 11 of this audit, mirrored into Section 20 of the canonical redesign plan. | This document. |
| Safest execution order? | P0 runtime/gates -> F safety/DB -> B.1 evidence -> E baseline fixes -> B.2 S6 -> remaining migrations -> B+. | Section 14. |
| What should be blocked? | B.2/B.3 migrations; B+ mutating lifecycle CLI; SDK helpers/deprecation warnings until first v2 strategy exists. | CLI red, command TOCTOU, no composed services. |
| What should be removed or clarified? | Phantom Phase G; any TODO that creates helpers before deleting real repeated code; stale claim that B.1 is done. | Section 10/11. |
| What should be re-tested first? | CLI validate/deploy, migration drift/init count, trade exit schema, forbid-unknown-fields, health checks, S4 reconciliation. | Runtime/test evidence in sections 1 and 9. |

Evidence-based answer to the final alignment question: the redesign has not yet made NT-V3 simpler enough at the strategy/runtime layer. It has delivered useful foundations and some simplification around manager routing and config tooling, but the highest-risk live paths still contain abstraction, duplicate ownership, stale docs, red gates, and misleading health. Continuing B/B+ as originally sequenced would add risk. The corrected roadmap keeps the original intent but changes the order: stabilize runtime evidence and database gates first, prove B.1, then migrate one strategy through explicit composed services before adding ergonomic helpers.

