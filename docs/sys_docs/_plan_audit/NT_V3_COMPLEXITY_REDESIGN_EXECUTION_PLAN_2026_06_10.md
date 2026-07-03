# NT-V3 Complexity Redesign Execution Plan - 2026-06-10

> **⛔ SUPERSEDED 2026-06-11 — frozen forensic reference.** Absorbed verbatim as PART 3 of the canonical **`docs/NT_V3_CANONICAL_DEVELOPMENT_PLAN_2026_06_11.md`**, which applies four corrections on top (Milestone 0 blackout+capture / Re-Arm milestone per LD-RD-1; per-strategy preserve-vs-fix per LD-RD-2; bounded delete-in-same-window cutover for B-006; Phase G reclassified phantom→defined-but-unsigned + Track 1/2/3 + `-1109` cap folded in). Execute from the canonical doc, not this file.

> **For agentic workers:** REQUIRED: use an execution workflow with checkpointed tasks. Do not implement multiple items in one pass. For every item, complete: audit -> Nautilus core cross-check -> adversarial pre-fix audit -> fix -> tests -> post-fix audit -> adversarial post-fix audit -> documentation update.

**Goal:** Complete the NT-V3 complexity redesign safely while reducing complexity, preserving traceability, and improving live-trading correctness.  
**Architecture:** Execute the corrected roadmap from the 2026-06-10 audit in dependency order. Prefer direct Nautilus Trader behavior and explicit NT-V3 code paths over new generic wrappers. Block migrations and B+ polish until runtime correctness, health, command, and database gates are green.  
**Tech Stack:** Python, Nautilus Trader strategies, Docker Compose, PostgreSQL migrations, FastAPI manager/UI, NT-V3 `ntv3` CLI, pytest.

---

## 1. Executive Summary

This is an implementation plan, not a new broad audit. It uses these sources as the starting point and revalidates the current code locations before any task can be executed:

- `docs/sys_docs/_audit/NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md`
- `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:1816-1898`
- `docs/PHASE_B_README.md`
- `postgres/audits/PG_AUDIT_01_2026-06-07.md`
- Current source under `/home/neelesh/NT-V3` and `/home/neelesh/Nautilus_Strategies`

### Items That Must Be Fixed Before Further Development

| ID | Priority | Why It Blocks | Revalidated Evidence |
|---|---|---|---|
| RC-001 | P0 | Sidecar monitoring is false-negative; strategy readiness cannot be trusted. | `docker-compose.yml:587-618` still uses `curl` in healthcheck. |
| RC-002 / F-004 | P0 | Migration trust and reports API are broken. | `postgres/init/36_nui_commands_status_check.sql:1-38` has no ledger insert; `tests/test_init_file_count.py:27` still expects 37; `nui/manager/routers/reports.py:229` still uses `opened_at`. |
| RC-003 | P0 | B.1 CLI acceptance and all B migrations are blocked. | `ntv3/strategy/validate.py:13`, `:147-148`; `tests/test_ntv3_cli_validate.py:35`; `strategies/shared/sl_gate_mixin.py:536` defines `_sl_reg_warn_warmup`. |
| RC-004 / ST-001 | P0 | S4 Ralli has unsafe reconciliation and misleading health. | `RalliV1_NT.py:75-80`, `:482-487`, `:883`; runtime audit logs showed cache/venue mismatch and missing `/tmp/ralliv1_5m_health`. |
| RC-005 / CR-002 | P0 | Health is not a truthful runtime path. | S2/S3/S4/S7/S8 use per-strategy `_HEALTH_FILE`; Docker assertions failed in runtime audit. |
| F-001 | P0 | `portfolio_stats` threatens DB CPU/disk and UI responsiveness. | `nui_bridge_actor.py:5538-5576`; `diagnostics.py:431-449`; `risk.py:240-301`; PG audit `:65-110`. |
| F-002 / ST-003 | P0 | Kill-switch correctness is compromised. | PG audit `:17-18`; S11 config `ns4dca_ctl_nt_config.yaml:288`; futures config `:59`. |
| F-003 / BP-002 | P0 | Mutating CLI would be unsafe over non-atomic commands. | `nui/sdk/client.py:1290-1309` SELECT then UPDATE; PG audit `:383-395`. |
| RC-006 | P0 | Data-updater host log provisioning must be shipped before treating runtime infra as stable. | `scripts/setup-host-dirs.sh:58`, `tests/test_setup_host_dirs.py:17`, `docs/sys_docs/ARCHITECTURE.md:648`. |

### Items That Can Be Simplified Safely

| ID | Priority | Safe Simplification | Guardrail |
|---|---|---|---|
| DOC-001 / G-001 | P3 | Keep roadmap explicit and remove phantom Phase G ambiguity. | Documentation-only; no runtime path. |
| B-001 | P1 | Reclassify B.1 as incomplete and prevent unsafe migration sequencing. | Documentation/planning gate; no runtime path. |
| B-003 | P1 | Add validation for no-op/unwired config fields. | Validator must report, not silently mutate strategy behavior. |
| BP-001 | P1 | Add read-only lifecycle CLI before mutating verbs. | Must read existing status paths; no new command execution layer. |
| DOC-002 / DOC-003 | P1/P3 | Correct stale docs and Phase F source status. | Documentation must cite current code and audit evidence. |

### Items Requiring Nautilus Core Cross-Check Before Implementation

| ID | Responsibility | Nautilus Cross-Check Required |
|---|---|---|
| RC-004 / ST-001 | Execution reconciliation and cache/venue state | Check Nautilus `Strategy.cache`, positions, `ExecutionEngine`, native reconciliation events, and event handlers before adding custom reconciliation logic. |
| RC-005 / CR-002 | Strategy liveness/health | Check Nautilus lifecycle hooks (`on_start`, `on_stop`, `on_bar`, event callbacks) and cache/event state before adding health layers. |
| B-006 / B-007 | Composed-service strategy migration | Prefer direct `Strategy`, `order_factory`, `submit_order`, `cache.positions_open`, `subscribe_bars`, timers, and native event callbacks. |
| BP-003 / BP-004 | SDK helpers and deprecation gates | Helpers are allowed only if they remove repeated custom mixin code and preserve direct Nautilus semantics. |
| E-005 / ST-002 | Fill-to-`live_trades` path | Check Nautilus `OrderFilled`, position IDs, cache position state, and strategy IDs before custom writer changes. |
| F-003 / BP-002 | Command handling for lifecycle actions | Nautilus does not own NT-V3 operator command persistence; custom code remains required, but must not duplicate native execution state. |

### Items Blocked By Dependencies

| Blocked Item | Blocked By |
|---|---|
| B-006 S6 migration | RC-001, RC-002/F-004, RC-003, RC-005, B-004 |
| B-007 remaining migrations | B-006, E-001/E-004/E-005, F-002, S4 remediation |
| BP-002 mutating lifecycle CLI | F-003 command atomicity/idempotency |
| BP-003 SDK helpers | B-006 first composed-service strategy proof |
| BP-004 deprecation warnings | B-006 + BP-003 |
| BP-005 `ntv3 dev` | B.1 green + first migration stable |
| F-005/F-006 | F-004 migration gate fixed; F-001 informs retention/index design |
| F-007/F-008 | F-004 plus operator/security decisions |

### Items That Must Not Be Touched Until Tests Exist

| Item | Required Test First |
|---|---|
| RC-004 / ST-001 S4 reconciliation | Reproduction test for cached-flat + venue-open mismatch or malformed persisted payload. |
| F-001 `portfolio_stats` semantics | Writer test and query-plan regression before changing insert/upsert behavior. |
| F-002 risk/PnL | Close logging test for non-null `pnl_usdt`; restart persistence test. |
| F-003 commands | Duplicate consumer concurrency test and idempotency retry test. |
| B-006/B-007 migrations | 30-day parity harness artifact and one-day soak checklist. |
| E-005 Elliot writer gap | Fill event -> `record_open` -> `live_trades` regression test. |
| BP-003 helpers | Before/after code-size and behavior tests showing removed duplication. |

### Items Requiring Documentation Updates

All items require a TODO/redesign document update after completion. Specific docs:

- `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:1816-1898`
- `docs/sys_docs/_audit/NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md`
- `docs/sys_docs/ARCHITECTURE.md:113-117`, `:648`
- `docs/PHASE_B_README.md`
- `postgres/audits/PG_AUDIT_01_2026-06-07.md` if it becomes canonical/committed
- Strategy architecture docs under `/home/neelesh/Nautilus_Strategies/strategies/**`

### Items That Could Make NT-V3 More Black-Box-Like If Handled Incorrectly

| Item | Failure Mode |
|---|---|
| RC-005 | Adding another health manager instead of replacing health-file-only ambiguity with explicit state. |
| F-003 | Adding a command service wrapper without fixing atomic claim semantics. |
| BP-003 | Adding SDK helpers before real repeated code is proven. |
| B-006/B-007 | Migrating to composed services that hide Nautilus event handling behind generic managers. |
| E-005 | Adding a second writer path instead of making fill-to-record ownership explicit. |
| CR-003 | Rebranding multiple writers as "single writer" without removing or constraining duplicates. |

---

## 2. Redesign Intent Guardrails

Every task must pass these guardrails before implementation:

1. Prefer direct Nautilus Trader constructs when they already represent the responsibility: `Strategy`, `StrategyConfig`, `subscribe_bars`, `cache`, `order_factory`, `submit_order`, event callbacks, and position/order events.
2. Do not add a manager, adapter, helper, or service unless it removes more concrete code and failure surface than it adds.
3. Do not hide state transitions. Health, order state, position state, PnL, and command status must remain traceable from code to DB/log/UI/runtime output.
4. Do not migrate a strategy while its current health, reconciliation, PnL, config, or command path has a P0 issue.
5. Do not let B+ polish paper over Phase B migration gaps or Phase F correctness failures.
6. Do not use documentation or commit messages as proof of completion. Completion requires code, runtime wiring, tests, and post-fix audit evidence.
7. Do not change trading behavior accidentally. Strategy migration tasks require parity or explicit operator-approved behavioral disclosure.
8. Do not run fleet restarts in parallel. Runtime validation requiring restarts must be sequential and logged.

---

## 3. Master Execution Order

| Order | ID | Priority | Phase | Area | Task | Why This Comes Now | Dependencies | Blast Radius | Expected Complexity Impact | Validation Gate |
|---:|---|---|---|---|---|---|---|---|---|---|
| 1 | DOC-001 | P0 | Docs | Roadmap | Confirm Section 20 corrected roadmap is active | Establishes execution contract | None | Docs | Reduces planning ambiguity | Section 20 present at `:1816-1898` |
| 2 | G-001 | P3 | G | Roadmap | Keep Phase G marked missing/stale | Prevent phantom work | DOC-001 | Docs | Reduces roadmap ambiguity | No G tasks scheduled without signed source |
| 3 | RC-001 | P0 | Pre-B | Docker/health | Fix instrument-provider healthcheck | Monitoring truth before rollout | None | Sidecar/monitoring | Reduces false status | Docker health matches `/health` |
| 4 | RC-002 / F-004a | P0 | F | DB migrations | Fix migration 36 ledger/init-count drift | DB changes need trusted gates | None | Postgres CI/init | Reduces schema ambiguity | Drift/init tests pass |
| 5 | F-004b | P0 | F | UI/API | Fix reports `opened_at` schema drift | API correctness and easy contained fix | RC-002 | Reports API | Reduces UI false failure | `/reports/positions` test passes |
| 6 | RC-003 / TV-001 | P0 | B.1 | CLI | Fix mixin signature snapshot drift | All migrations require validate | None | CLI/all strategies | Preserves explicit gate | CLI tests + all aliases validate |
| 7 | RC-006 | P0 | Pre-B | Docker/deploy | Ship host-dir provisioning fix | Runtime infra stability | None | data-updater | Reduces crash-loop fragility | setup-host-dirs test + runtime log dir |
| 8 | RC-004 / ST-001 | P0 | Pre-B | S4/execution | Root-cause S4 reconciliation/health | Live state safety before migration | RC-005 design can proceed in parallel after audit only | S4, shared recon if touched | Reduces hidden state divergence | S4 soak has no recon/health mismatch |
| 9 | RC-005 / CR-002 | P0 | Pre-B | Health | Replace health-file-only model with structured health | Soak validation depends on truthful health | RC-004 evidence | Fleet health/monitoring | Reduces parallel health paths | Docker/UI/log health agree |
| 10 | F-002 / ST-003 | P0 | F | Risk/PnL | Fix `pnl_usdt` and risk-state persistence | Safety before migrations/restarts | RC-002 | Whole fleet, NS4DCA | Reduces safety ambiguity | Close PnL + restart persistence tests |
| 11 | F-001 | P0 | F | DB/UI | Fix `portfolio_stats` upsert/index/retention | DB CPU/disk can poison runtime validation | RC-002 | Whole UI/DB/bridge | Reduces unbounded data path | Query plan + row growth bounded |
| 12 | F-003 / BP-002 | P0 | F/B+ | Commands | Atomic/idempotent command claims | Required before mutating CLI | RC-002 | Whole fleet commands | Reduces duplicate command path risk | Duplicate consumer executes once |
| 13 | F-005 | P1 | F | DB indexes | Add missing concurrent indexes | Removes known scan hotspots | F-004 | DB/UI/marketdata | Reduces hidden performance drag | Query plans use indexes |
| 14 | F-006 | P1 | F | DB retention | Add retention jobs | Bounds table growth | F-001/F-004 | DB/UI | Reduces unbounded state | Retention tests pass |
| 15 | B-001 | P1 | B.1 | Governance | Keep B.1 incomplete until proof | Prevent unsafe B.2 start | RC-003 | Roadmap | Reduces false completion | Docs reflect gate status |
| 16 | B-002 | P1 | B.1 | Config | Make Settings load-bearing for new paths only | Avoid broad rewrite | B-001 | CLI/new paths | Reduces duplicate config gradually | One tested path uses Settings |
| 17 | B-003 / E-004 | P1 | B/E | Config/gates | Detect no-op/unwired config fields and gate truth | Prevent silent no-trade | RC-003 | All strategies | Reduces misleading config | Validator/gate table clean |
| 18 | B-004 / TV-003 | P1 | B.1 | Parity | Produce demo parity artifact | Required before migration | RC-003 | Migration process | Reduces behavioral uncertainty | Artifact stored |
| 19 | E-001 | P1 | E | Marketdata/signals | Decide S1/S6 history/filter policy | Migration baseline must be known | B-003 | S1/S6 | Clarifies signal path | Candidate/filter tests pass |
| 20 | E-002 | P1 | E | Pause state | Runtime-validate pause persistence | E.2 code exists but runtime proof absent | F-002 helps risk state | All strategies | Reduces hidden pause state | Pause survives restart |
| 21 | E-003 | P1 | E | Rate limits | Separate health false-negative from real `-1003` | Avoid wrong root cause | RC-001 | S3/S5/S8 | Clarifies runtime cause | Real venue evidence collected |
| 22 | E-005 / ST-002 | P1 | E | Fill writer | Trace S5/S8 fill-to-live_trades | PnL/UI correctness before migration | F-002/F-003 | S5/S8/Elliot | Reduces writer ambiguity | Fill creates expected row |
| 23 | B-005 / DOC-002 | P1 | B/docs | Docs | Correct strategy/operator/architecture docs | Docs must match B.1 truth | B-001..B-004 | Developers/operators | Reduces stale docs | Docs cite current code |
| 24 | B-006 | P1 | B.2 | S6 migration | Migrate S6 first to composed services | First proof of Phase B simplification | RC/F/B/E gates | S6 | Should reduce mixin complexity | Validate + parity + one-day soak |
| 25 | B-007 | P1 | B.2/B.3 | Strategy migrations | Re-sequence and migrate remaining strategies | Depends on S6 proof | B-006, E/F blockers | Fleet | Reduces mixin chain progressively | Per-strategy parity/soak |
| 26 | BP-001 | P1 | B+ | CLI | Implement read-only lifecycle CLI | Safe B+ first step | RC-003, health model | CLI/monitoring | Clarifies status access | Output matches Docker/manager/runtime |
| 27 | BP-002 | P1 | B+ | CLI commands | Implement mutating lifecycle verbs | Only after command safety | F-003 | Whole fleet | Adds functionality; must stay explicit | Idempotency + runtime smoke |
| 28 | BP-003 / CR-001 | P2 | B+ | SDK helpers | Derive helpers from proven duplicated code | Avoid premature abstraction | B-006 | Future strategies | Complexity reduction only if net deletion | Helper removes more code than adds |
| 29 | BP-004 | P2 | B+ | Lint/deprecation | Add warnings and `NT004` | Only after v2 path exists | BP-003 | CI/all strategies | Prevents regression | Lint gate passes |
| 30 | BP-005 | P3 | B+ | Dev workflow | Add `ntv3 dev` | Not runtime-critical | BP-001, B-006 | Developer workflow | Adds functionality; must not affect live | Local smoke |
| 31 | F-007 | P2 | F | Security | Stage RLS/privilege/NOTIFY/API hardening | After correctness-critical DB work | F-004 | DB/API/strategies | Reduces exposure | Security tests |
| 32 | F-008 | P2 | F | Schema | Long-term schema constraints/types/pooling | Highest migration risk; later | F-005/F-006 | Whole system | Reduces data ambiguity | Migration/app tests |
| 33 | CR-003 | P1 | Cross | Writer ownership | Re-audit and constrain `live_trades` writers | After PnL/commands are stable | F-002/F-003/E-005 | DB/PnL/UI | Reduces duplicate write paths | Single-writer tests updated |
| 34 | DOC-003 | P3 | Docs | Phase F source | Mark PG audit canonical/committed or draft | Governance after F planning | F tasks | Docs | Reduces source ambiguity | Docs status explicit |

---

## 4. Dependency and Co-dependency Map

| Item | Direct Dependencies | Co-dependencies | Downstream Unblocked |
|---|---|---|---|
| DOC-001 | Existing Section 20 | G-001, DOC-002 | All execution governance |
| RC-001 | Docker image/compose | E-003, RC-005 | Runtime health trust, E.3 root-cause clarity |
| RC-002 / F-004a | Postgres migration files, tests | F-001/F-003/F-005/F-006/F-008 | All DB migration work |
| F-004b | Reports router, live_trades schema | UI/API tests | Reports correctness, docs |
| RC-003 | NS shared mixins, NT-V3 validator/tests | B-001/B-003/B-004/B-006 | Phase B migration ceremony |
| RC-004 | S4 strategy, NT cache, bridge actor, venue state | RC-005, ST-001 | S4 migration safety |
| RC-005 | Strategy health files, Docker health, manager/health-monitor | RC-004, BP-001 | Soak validation, status CLI |
| F-002 | Strategy configs, close log call sites, risk_state | E-002, ST-003 | Safe restarts, kill-switch correctness |
| F-001 | Bridge portfolio stats writer, manager risk/diagnostics, DB indexes | F-005/F-006 | UI/DB performance |
| F-003 | `nui_commands`, SDK client, manager command writers | BP-002, CR-003 | Mutating lifecycle CLI |
| B-003 | Validator, strategy YAMLs, gate registry | E-004 | Migration baseline clarity |
| E-005 | S5/S8 strategy IDs, fill handlers, bridge writer | F-002, CR-003 | Elliot migration readiness |
| B-006 | RC/F/B/E gates | BP-003/BP-004 | First composed-service proof |

---

## 5. Phase-by-Phase Execution Plan

### Phase B

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| B-001 | Reclassify B.1 as incomplete | Plan updated, still needs post-fix status tracking | Keep as active gate until CLI/parity/settings/docs pass. |
| B-002 | Settings load-bearing for new paths only | Settings exists; runtime not fully load-bearing | Implement incrementally; no broad config rewrite. |
| B-003 | No-op/unwired config validation | Not implemented | Report-only first; do not mutate strategy configs. |
| B-004 | Demo parity artifact | Evidence incomplete | Produce artifact before B.2. |
| B-005 | Docs correction | Partially stale | Update after B.1 gates are true. |
| B-006 | S6 composed-service migration | Blocked | First strategy only after P0/P1 gates. |
| B-007 | Remaining migrations | Blocked | Re-sequence based on health/E/F evidence after S6. |

### Phase B+

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| BP-001 | Read-only lifecycle CLI | Not started | Must use existing status sources; no command execution. |
| BP-002 | Mutating lifecycle CLI | Blocked | Requires F-003 command atomicity and idempotency. |
| BP-003 | SDK helpers | Blocked | Derive only from repeated code discovered during B-006. |
| BP-004 | Deprecation warnings/NT004 | Blocked | Only after v2 composed-service path exists. |
| BP-005 | `ntv3 dev` | Deferred | After CLI and first migration stable. |

### Phase E

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| E-001 | S1/S6 history/filter decision | Open | Decide policy before S1/S6 migration baselines. |
| E-002 | Pause persistence runtime proof | Code exists, runtime proof missing | Validate restart behavior after risk persistence work. |
| E-003 | Binance `-1003` vs sidecar health | Open | Fix sidecar false health first. |
| E-004 | Per-strategy gate truth table | Open | Build code+config truth before migrations. |
| E-005 | S5/S8 Elliot writer gap | Open | Trace fill path before Elliot migrations. |

### Phase F

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| F-001 | `portfolio_stats` upsert/index/retention | Open | P0 after migration drift is fixed. |
| F-002 | `pnl_usdt` and risk persistence | Open | P0 before restarts/migrations. |
| F-003 | Atomic/idempotent commands | Open | P0 before mutating lifecycle CLI. |
| F-004 | Reports endpoint + migration drift | Open | First F implementation item. |
| F-005 | Missing indexes | Open | After migration gate. |
| F-006 | Retention sweep | Open | After F-001/F-005 design is known. |
| F-007 | Security hardening | Open | After correctness-critical DB work. |
| F-008 | Schema hardening | Open | Split into small migrations; high-risk. |

### Phase G

| ID | Task | Current Status | Execution Rule |
|---|---|---|---|
| G-001 | Mark Phase G missing/stale | Documentation done in Section 20 | Do not schedule any G implementation without a new signed source plan. |

---

## 6. System-Area Execution Plan

| System Area | Relevant Items | Execution Notes |
|---|---|---|
| Runtime/orchestration | RC-001, RC-006, RC-005, BP-001 | Fix false health and host provisioning before migrations. |
| Strategy loading/registration | RC-003, B-001, B-004, B-006/B-007 | CLI validation and parity are mandatory gates. |
| Nautilus strategies | RC-004, B-006/B-007, ST-001/ST-002/ST-003 | Prefer native Strategy/cache/order/event hooks. |
| Market data/indicators | E-001, E-003, F-005 | Decide history/filter policy and index marketdata queries. |
| Signal generation | E-004, B-003, B-006/B-007 | Gate truth table before strategy migration. |
| Risk/position sizing | F-002, ST-003, B-006/B-007 | Do not alter sizing without parity. |
| Orders/execution | RC-004, E-005, B-006/B-007 | Native NT events first; custom bridge only where UI/DB needs it. |
| Exchange synchronization | RC-004, E-003, RC-005 | Do not mask venue/internal divergence with health-only fixes. |
| Position tracking | E-005, CR-003, F-002 | Clarify writer ownership before migration. |
| PnL | F-002, F-001, E-005 | Non-null close PnL and bounded stats are mandatory. |
| Health/monitoring | RC-001, RC-005, BP-001 | Health must separate process, NT node, bridge, data, execution. |
| Logging/errors | RC-004, E-003, F-007 | Errors must promote to status where needed. |
| UI/API bridge | F-001, F-004, F-005, F-006 | Fix broken endpoint and DB pressure before relying on UI status. |
| Config/environment | B-002, B-003, E-004, F-002 | No-op/unwired config must be visible. |
| Docker/deployment | RC-001, RC-006, B-006/B-007 | Sequential restart and rollback only. |
| Tests | TV-001, TV-002, TV-003 | Red tests are gates, not advisory. |
| Documentation | DOC-001, DOC-002, DOC-003, G-001 | Docs update after each item, not at the end. |

---

## 7. Detailed Instruction for Each Item

Every item below must use this exact loop:

1. Pre-fix audit table.
2. Nautilus core cross-check table.
3. Adversarial pre-fix audit table.
4. Implementation instruction.
5. Testing plan.
6. Post-fix audit checklist.
7. Adversarial post-fix audit checklist.
8. TODO/redesign document update.

### Shared Post-Fix Audit Checklist Template

| Check | Status | Evidence |
|---|---|---|
| Code changed correctly | Pending | Fill with file/line refs. |
| Runtime path uses new code | Pending | Fill with runtime command/log/API evidence. |
| Old path removed or disabled | Pending | Fill with grep/test evidence. |
| No duplicate implementation remains | Pending | Fill with dependency search evidence. |
| Complexity reduced | Pending | Explain net deletion/simplification. |
| Correctness improved | Pending | Link original issue to test/runtime result. |
| Robustness improved | Pending | Show failure mode removed/reduced. |
| Tests passed | Pending | Paste command + result. |
| Logs confirm expected behavior | Pending | Paste log excerpt or state not applicable. |
| Documentation updated | Pending | Link Section 20/status update. |

### Shared Adversarial Post-Fix Checklist Template

| Adversarial Question | Result | Evidence | Follow-Up Required |
|---|---|---|---|
| Did this make the system simpler or more complex? | Pending |  |  |
| Did this make the runtime path clearer or more hidden? | Pending |  |  |
| Did this introduce another dependency? | Pending |  |  |
| Did this create another manager/wrapper/adapter? | Pending |  |  |
| Did this make debugging easier or harder? | Pending |  |  |
| Can this fail silently? | Pending |  |  |
| Can this create disagreement between strategy, execution, health, PnL, UI, or exchange state? | Pending |  |  |
| Are there remaining edge cases? | Pending |  |  |
| Are there untested paths? | Pending |  |  |

### RC-001 - Instrument-Provider Healthcheck

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-001 |
| Audit Finding Source | `NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md`, Section 11 |
| Current Code Location | `docker-compose.yml:587-618`; `ops/instrument_provider/Dockerfile` |
| Current Runtime Path | Docker healthcheck calls sidecar `/health`; health-monitor reads container health. |
| Current Behavior | Compose healthcheck uses `curl`; runtime audit found container lacks `curl` while `/health` returns 200. |
| Expected Behavior | Healthcheck uses an installed binary or image includes `curl`; Docker health matches endpoint truth. |
| Complexity Problem | False health creates parallel truth: endpoint healthy, container unhealthy. |
| Correctness Problem | Monitoring misclassifies a working dependency. |
| Robustness Problem | Rollouts and E.3 rate-limit diagnosis can chase a false sidecar failure. |
| Evidence | Revalidated `docker-compose.yml:614-618`. |

#### 2. Nautilus Core Engine Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. Docker health for NT-V3 sidecar is outside Nautilus core. |
| Which Nautilus class/function/component is relevant? | None directly. Strategies consume instrument data after startup. |
| Is current NT-V3 code duplicating Nautilus behavior? | No; this is deployment health. |
| Can the wrapper be removed? | No wrapper; fix the direct healthcheck. |
| Can the code path be made more direct? | Yes, use a health command available in the container or install `curl`. |
| Is custom functionality truly required? | Yes, deployment healthcheck. |
| Final decision | Keep custom Docker health, make it truthful and minimal. |

#### 3. Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Installing `curl` increases image surface | Dockerfile change | Medium | Low | Prefer existing binary if available; otherwise document why `curl` is required for mTLS cert probe. |
| Simplifying to plaintext health breaks mTLS intent | Compose comments `:615-618` | Medium | High | Keep TLS cert validation. |
| Health passes but sidecar instrument endpoint fails | `/health` only validates process | Medium | Medium | Add optional runtime smoke for `/instruments` separately; do not overload healthcheck. |

#### 4. Implementation Instruction - RC-001

**Goal:** Make instrument-provider Docker health truthful without changing strategy behavior.

**Files to Inspect**
- `docker-compose.yml:587-618`
- `ops/instrument_provider/Dockerfile`
- `ops/instrument_provider` application health route

**Files to Modify**
- Either `ops/instrument_provider/Dockerfile` or `docker-compose.yml:614-618`

**Required Code Changes**
- Confirm what HTTP/TLS tools are present in the built image.
- If a suitable tool exists, replace `curl` with that tool while preserving CA/client cert validation.
- If not, install `curl` in the Dockerfile.
- Do not change `/health` response shape.

**Code to Remove**
- Remove only the broken `curl` dependency if replacing it.

**Code to Keep**
- Keep mTLS healthcheck cert usage.
- Keep `restart: unless-stopped`, network, and sidecar environment.

**Nautilus Core Alignment**
- Not Nautilus-owned. This augments deployment reliability around a sidecar used by Nautilus strategies.

**Complexity Impact**
- Reduces complexity by eliminating contradictory health sources.

**Correctness Impact**
- Docker health reflects actual endpoint availability.

**Robustness Impact**
- Prevents false outage classification during strategy rollout.

**Dependencies and Co-dependencies**
- Docker image build, sidecar cert mounts, health-monitor, E-003.

**Blast Radius**
- instrument-provider container, health-monitor, deployment docs. No strategy logic change.

**Rollback Plan**
- Revert Dockerfile/compose change and rebuild sidecar.

#### 5. Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Static | `docker compose config instrument-provider` | Validate compose syntax | Success | Compose edit invalid |
| Runtime smoke | `docker compose build instrument-provider && docker compose up -d instrument-provider` | Rebuild sidecar | Container starts | Image/health command broken |
| Health | `docker ps --filter name=nt-v3-instrument-provider` | Verify Docker health | `healthy` after interval | Health still false |
| Endpoint | `docker logs --tail 80 nt-v3-instrument-provider` | Verify `/health` access | 200 health logs | Endpoint unavailable |

### RC-002 / F-004a - Migration 36 Ledger and Init Count

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-002 / F-004a |
| Audit Finding Source | PG audit SCH-004; roadmap audit Section 11 |
| Current Code Location | `postgres/init/36_nui_commands_status_check.sql:1-38`; `tests/test_init_file_count.py:27` |
| Current Runtime Path | Postgres init/migration drift CI gates before DB changes. |
| Current Behavior | Migration 36 ends at `COMMIT;` without schema ledger row; expected count remains 37. |
| Expected Behavior | Migration file records itself and init-count test matches actual files. |
| Complexity Problem | Schema truth is split between file execution and ledger state. |
| Correctness Problem | Drift tests fail and cannot prove DB state. |
| Robustness Problem | Future migrations can be applied on an untrustworthy baseline. |
| Evidence | Revalidated exact lines with `nl`/`rg`. |

#### 2. Nautilus Core Engine Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. This is NT-V3 PostgreSQL schema governance. |
| Which Nautilus class/function/component is relevant? | None. |
| Is current NT-V3 code duplicating Nautilus behavior? | No. |
| Can the wrapper be removed? | No wrapper. |
| Can the code path be made more direct? | Yes, one migration ledger pattern across all migrations. |
| Is custom functionality truly required? | Yes, NT-V3 DB schema state. |
| Final decision | Keep migration ledger, repair drift directly. |

#### 3. Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Ledger row checksum expression differs from existing pattern | Existing migrations vary | Medium | Medium | Match established `schema_migrations` insert pattern exactly. |
| Live DB has stale renamed rows | PG audit `:273-286` | High | Medium | Separate on-disk fix from live ledger reconciliation; document operator step. |
| Updating count hides unintended extra init files | `EXPECTED_COUNT` gate | Low | Medium | Inspect file list before bump. |

#### 4. Implementation Instruction - RC-002 / F-004a

**Goal:** Restore migration trust before any Phase F database implementation.

**Files to Inspect**
- `postgres/init/36_nui_commands_status_check.sql:1-38`
- `postgres/init/*.sql`
- `tests/test_init_file_count.py:1-50`
- `tests/test_schema_migrations_drift.py`

**Files to Modify**
- `postgres/init/36_nui_commands_status_check.sql`
- `tests/test_init_file_count.py`
- Possibly docs/runbook for live ledger reconciliation

**Required Code Changes**
- Append the same `INSERT INTO schema_migrations(filename, checksum) ... ON CONFLICT DO NOTHING` pattern used by other migrations.
- Bump `EXPECTED_COUNT` only after confirming current init SQL count.
- Add or update test expectations for migration 36 ledger row.
- Document live DB remediation separately from code change.

**Code to Remove**
- None unless stale comments incorrectly describe A2.T3 count.

**Code to Keep**
- Keep the existing idempotent CHECK constraint body.

**Nautilus Core Alignment**
- Not Nautilus-owned. This is NT-V3 persistence governance.

**Complexity Impact**
- Reduces schema-state ambiguity.

**Correctness Impact**
- Makes migration gates trustworthy.

**Robustness Impact**
- Prevents future DB changes from stacking on a broken baseline.

**Dependencies and Co-dependencies**
- F-001/F-003/F-005/F-006/F-008 all depend on this.

**Blast Radius**
- Postgres init, CI, deployment runbooks. No strategy behavior change.

**Rollback Plan**
- Revert migration/test changes; do not alter live ledger until tested.

#### 5. Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Unit/CI | `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_schema_migrations_drift.py tests/test_init_file_count.py` | Validate migration gates | Pass | DB schema governance still broken |
| Static | `rg -n "36_nui_commands_status_check.sql|schema_migrations" postgres/init/36_nui_commands_status_check.sql` | Confirm ledger insert | Row present | Migration still untracked |

### F-004b - Reports Endpoint Schema Drift

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | F-004b |
| Audit Finding Source | PG audit SCH-003 |
| Current Code Location | `nui/manager/routers/reports.py:229` |
| Current Runtime Path | Manager `/reports/positions` API queries `live_trades`. |
| Current Behavior | Query orders by `opened_at`, a non-existent `live_trades` column per PG audit. |
| Expected Behavior | Query orders by existing `entry_ts`. |
| Complexity Problem | API assumes stale schema vocabulary. |
| Correctness Problem | Endpoint returns 500. |
| Robustness Problem | UI/report consumers lose position visibility. |
| Evidence | Revalidated `reports.py:229`. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. This is UI/reporting over NT-V3 DB. |
| Relevant Nautilus component | None directly; data originates from strategy/order events. |
| Is NT-V3 duplicating Nautilus behavior? | Reporting duplicates visibility, not execution. It remains custom. |
| Can wrapper be removed? | No; manager API is custom UI bridge. |
| Can code path be made more direct? | Yes, use current `live_trades.entry_ts`. |
| Is custom functionality required? | Yes for UI/reporting. |
| Final decision | Minimal schema-name fix plus regression test. |

#### Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Other reports still use stale columns | One confirmed line | Medium | Medium | Search reports/router code for `opened_at`. |
| Sorting changes behavior | `entry_ts` is intended entry timestamp | Low | Low | Confirm API expected newest positions first. |

#### Implementation Instruction - F-004b

Modify `nui/manager/routers/reports.py:229` to use `entry_ts`. Add or update a reports endpoint test that builds a row with `entry_ts` and asserts the endpoint/query does not reference `opened_at`. Keep route shape unchanged. Roll back by reverting the one-line query change.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Static regression | New test in manager reports tests | Ensure no `opened_at` in positions query | Pass | Stale schema remains |
| API smoke | `/reports/positions` against test DB | Endpoint works | 200 | Query still broken |

### RC-003 / TV-001 - CLI Signature Snapshot Drift

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-003 / TV-001 |
| Audit Finding Source | Roadmap audit, direct CLI failure |
| Current Code Location | `ntv3/strategy/validate.py:13`, `:147-148`; `tests/test_ntv3_cli_validate.py:35`; `strategies/shared/sl_gate_mixin.py:536` |
| Current Runtime Path | `ntv3 strategy validate <alias>` checks shared mixin signature snapshot before B migration. |
| Current Behavior | New `_sl_reg_warn_warmup` method exists in NS shared mixin but NT-V3 snapshot is stale. |
| Expected Behavior | Validator intentionally accepts or rejects the shared mixin API. |
| Complexity Problem | Snapshot drift blocks CLI and exposes cross-repo coupling. |
| Correctness Problem | B.1 acceptance cannot be proven. |
| Robustness Problem | Migrations can bypass or fail a stale gate. |
| Evidence | Revalidated via `rg`; prior command failed direct S2 validation. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | No. This gate validates NT-V3 custom mixins, which Phase B intends to remove. |
| Relevant Nautilus component | Native `Strategy` inheritance eventually replaces mixin complexity. |
| Is current NT-V3 code duplicating Nautilus behavior? | The mixin chain augments strategy lifecycle and order handling beyond Nautilus, but some behavior may duplicate native hooks. |
| Can wrapper be removed? | Not in this item; Phase B migration removes it later. |
| Can code path be made more direct? | Yes: keep validator explicit and snapshot intentional; do not add auto-updating black-box behavior. |
| Is custom functionality required? | Temporarily yes until B migrations remove mixins. |
| Final decision | Fix the explicit gate, do not bypass it. |

#### Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Blind snapshot update approves unwanted API growth | New method in mixin | Medium | Medium | Review `_sl_reg_warn_warmup` body and call sites before accepting. |
| Removing method breaks warmup logging | Call sites at `sl_gate_mixin.py:497`, `:502`, `:507` | Medium | Low | If removal chosen, replace call sites intentionally. |
| Validator becomes less strict | `validate.py:147-148` | Low | High | Keep failure-on-drift semantics. |

#### Implementation Instruction - RC-003

Inspect `_sl_reg_warn_warmup` in `/home/neelesh/Nautilus_Strategies/strategies/shared/sl_gate_mixin.py:497-536`. Decide if it is intended. If intended, update NT-V3 snapshot fixtures/tests so `check_mixin_signatures` passes. If not intended, remove/replace the method in the strategy repo in a dedicated change. Do not relax validation. Run CLI tests and direct validation for every live alias.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| CLI tests | `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py` | B.1 CLI gate | Pass | CLI still blocked |
| Direct validation | `PYTHONDONTWRITEBYTECODE=1 python3 -B -m ntv3 strategy validate s2-zvwap-strategy` plus all aliases | Runtime-like validate | All pass | Alias-specific validation gap |

### RC-004 / ST-001 - S4 Ralli Reconciliation and Health

#### 1. Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-004 / ST-001 |
| Audit Finding Source | Runtime audit S4 logs and roadmap audit |
| Current Code Location | `RalliV1_NT.py:75-80`, `:178-179`, `:444-473`, `:482-487`, `:883`; bridge actor reconciliation paths |
| Current Runtime Path | Nautilus TradingNode -> S4 strategy callbacks -> bridge/reconcile -> health file/Docker. |
| Current Behavior | Runtime audit saw malformed JSON, failed execution reconciliation, cached flat vs venue qty 578, inferred fill/open, missing health file. |
| Expected Behavior | S4 cached state, venue state, DB state, and health agree or fail loudly. |
| Complexity Problem | Strategy health, NT cache, bridge recon, and Docker health are separate truth sources. |
| Correctness Problem | Position state divergence can affect entries/exits and PnL. |
| Robustness Problem | Strategy can be active but reported unhealthy or unreconciled. |
| Evidence | Revalidated code locations; runtime evidence from audit memory. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | Nautilus provides cache positions, execution events, order/position state, and strategy lifecycle hooks; it does not own NT-V3 DB/UI reconciliation. |
| Relevant Nautilus component | `Strategy.cache`, order/position events, `ExecutionEngine`, `OrderFilled`, `PositionOpened/Closed`, `on_start`, `on_event`. |
| Is current NT-V3 code duplicating Nautilus behavior? | Potentially. Custom reconciliation and inferred fill/open may duplicate or override native execution state. |
| Can wrapper be removed? | Not before root cause; first trace where custom recon diverges from Nautilus cache. |
| Can code path be made more direct? | Yes, prefer reading Nautilus cache/event state directly and only write DB/UI projection after state is known. |
| Is custom functionality required? | Yes for DB/UI projection and operator reconciliation commands. |
| Final decision | Audit and test before any code change; do not add a new recon wrapper. |

#### Adversarial Pre-Fix Audit

| Risk | Evidence | Likelihood | Severity | Required Mitigation |
|---|---|---:|---:|---|
| Fix masks venue/internal divergence | Existing inferred fill/open | Medium | Critical | Require explicit mismatch state in health/logs. |
| Changing reconciliation changes live trading behavior | S4 has live venue position evidence | Medium | Critical | Stop or isolate S4 before applying behavior change; manual operator checkpoint. |
| New health model hides the original error | Health file missing | Medium | High | Health must include reconciliation status and error detail. |

#### Implementation Instruction - RC-004

Do not begin by editing entry/exit logic. First create a reproduction around the malformed JSON or cached-flat/venue-open mismatch. Inspect the persisted execution-state source, bridge recon-adopt code, S4 `on_order_filled`, and Nautilus cache state. Add a health field for reconciliation error if missing. Only after reproduction, make the smallest fix that prevents invalid adoption/inference or surfaces a blocking health state.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| New regression | S4 reconciliation malformed-payload test | Reproduce JSON decode path | Fails before fix, passes after | Root cause not captured |
| New regression | S4 cached-flat/venue-open mismatch test | Prevent unsafe silent adoption | Explicit health/error state | Divergence still hidden |
| Runtime soak | Sequential S4 restart/soak after operator approval | Validate live path | No recon errors; health present | S4 still unsafe |

### RC-005 / CR-002 - Structured Health Model

#### Pre-Fix Audit

| Field | Details |
|---|---|
| Issue ID | RC-005 / CR-002 |
| Audit Finding Source | Runtime audit and roadmap audit |
| Current Code Location | Per-strategy `_HEALTH_FILE`, e.g. S2 `:81`, S3 `:59`, S4 `:75-80`, S8 `:72`; Docker health checks; health-monitor |
| Current Runtime Path | Strategy writes temp file on bar/heartbeat; Docker checks file; manager/health-monitor also infer state. |
| Current Behavior | Multiple health paths disagree. |
| Expected Behavior | Health reports separate process, NT node, bridge, data freshness, and execution/reconciliation status. |
| Complexity Problem | Parallel health truths create black-box diagnosis. |
| Correctness Problem | Soak validation cannot prove strategy safety. |
| Robustness Problem | Strategies can silently fail or falsely fail health. |
| Evidence | Revalidated health file code; runtime audit unhealthy containers. |

#### Nautilus Core Cross-Check

| Question | Answer |
|---|---|
| Does Nautilus core already solve this? | Nautilus exposes lifecycle/events/cache but not Docker/manager health aggregation. |
| Relevant Nautilus component | `on_start`, `on_stop`, `on_bar`, cache/event callbacks. |
| Is current NT-V3 code duplicating Nautilus behavior? | Health file partially duplicates lifecycle/bar activity but loses detail. |
| Can wrapper be removed? | Health-file-only path should be replaced or downgraded to one signal. |
| Can code path be made more direct? | Yes, health states should map directly to lifecycle, last data, bridge, and execution status. |
| Is custom functionality required? | Yes for Docker/UI health, but minimal and explicit. |
| Final decision | Add structured health as an explicit data contract, not another opaque manager. |

#### Implementation Instruction - RC-005

Design the health state schema first. Required fields: process alive, NT node started, last bar timestamp by subscribed timeframe, bridge connected, command poll status, DB writer status, reconciliation status, last critical error. Modify one strategy health path first, then generalize only if duplicated. Update Docker health to read a clear state. Do not remove old health files until the new path is validated.

#### Testing Plan

| Test Type | Test Name / Command | Purpose | Expected Result | Failure Meaning |
|---|---|---|---|---|
| Unit | Health-state serialization test | Schema stable | Pass | UI/Docker cannot rely on fields |
| Strategy smoke | One strategy writes all fields | Prove source wiring | Fields present | Hidden path remains |
| Runtime | Docker + manager + logs compare | Truth agreement | Same status | Health still split |

### RC-006 - Data-Updater Host Directory Provisioning

Pre-fix audit: current evidence is working-tree-only at `scripts/setup-host-dirs.sh:58`, `tests/test_setup_host_dirs.py:17`, and `docs/sys_docs/ARCHITECTURE.md:648`. This is deployment custom code, not Nautilus core. Inspect current dirty changes before editing; do not overwrite user changes. The fix should create/own `./logs/binance-data-updater` with the manager UID/GID and preserve existing setup semantics. Test with `tests/test_setup_host_dirs.py` and a data-updater container/log smoke. Rollback by reverting setup script/test/doc.

### F-001 - `portfolio_stats` Upsert, Index, and Retention

Pre-fix audit: `nui_bridge_actor.py:5538-5576` still plain-inserts portfolio stats; `diagnostics.py:431-449` and `risk.py:240-301` still use latest-value `DISTINCT ON` query shapes; PG audit `:65-110` confirms live CPU/disk impact.

Nautilus cross-check: Nautilus does not own UI portfolio stats. Custom DB projection remains required, but it should be an explicit latest-value projection, not unbounded history hidden behind the bridge actor.

Implementation instruction: add a migration with concurrent indexes suitable for the three query shapes; convert `_insert_portfolio_stat` and `_insert_portfolio_stats_batch` to upsert against the selected unique key; add retention only if historical stats remain. Do not change strategy trading behavior. Add writer tests and query-plan tests. Runtime validation must prove bounded row growth and lower query latency. Rollback: disable upsert change, drop new indexes if needed, restore insert path from backup.

### F-002 / ST-003 - PnL and Risk-State Persistence

Pre-fix audit: PG audit `:17-18` reports `pnl_usdt` NULL and false risk persistence; S11 config evidence includes `ns4dca_ctl_nt_config.yaml:288` and `ns4dca_ctl_nt_futures_config.yaml:59`; strategy code has persistence branches such as `Newstrategy4dcaCTL_NT_Futures.py:691`, `:1126`, `:1419`, `:1442`.

Nautilus cross-check: Nautilus can expose account/position state, but NT-V3 kill-switch persistence and `live_trades.pnl_usdt` are custom safety projections. Keep custom code, but make it direct and testable.

Implementation instruction: audit all `log_trade_close()` and close writer call sites for missing `pnl_abs`; set risk persistence true in configs sequentially with operator approval; add restart persistence test and close PnL test. Do not alter strategy sizing or exits. Rollback one strategy config at a time and restore risk_state row if needed.

### F-003 / BP-002 - Atomic and Idempotent Commands

Pre-fix audit: `nui/sdk/client.py:1290-1309` selects pending commands then updates rows without `status='pending'` guard or row lock; manager command queries/updates exist in `nui/manager/commands.py:55-66`, `:332`, `:431`, `:463`; bridge command updates exist in `nui_bridge_actor.py:4756`, `:5103`, `:5120`.

Nautilus cross-check: Nautilus does not own NT-V3 operator command persistence. Custom command bus remains required, but lifecycle commands must map explicitly to Nautilus strategy actions and not duplicate execution state.

Implementation instruction: write a failing duplicate-consumer test first. Replace select-then-update with transactional claim semantics. In PostgreSQL, prefer `SELECT ... FOR UPDATE SKIP LOCKED` or atomic `UPDATE ... WHERE status='pending' RETURNING`. If SQLite compatibility is required in tests, implement equivalent guarded update behavior without hiding DB differences. Add `op_id` uniqueness only with an idempotency test and migration. Block BP-002 until this passes.

### F-005 - Missing Concurrent Indexes

Pre-fix audit: PG audit lines `:292-361`, `:365-379`, `:985-999` identify missing indexes for `nui_commands`, `equity_snapshots`, `candles`, `funding_rates`, and `live_trades`. Revalidate each query shape before implementation with `rg` and, if safe, `EXPLAIN`.

Nautilus cross-check: DB indexes are NT-V3 persistence concerns, not Nautilus core.

Implementation instruction: after F-004, add migrations using `CREATE INDEX CONCURRENTLY` where live DB requires it. Do not bundle all high-risk schema constraints with index-only changes. Tests must verify SQL files, migration ledger rows, and query plan usage where available.

### F-006 - Retention Sweep

Pre-fix audit: PG audit says `nui_commands`, `equity_snapshots`, `strategy_events`, notification/audit/component logs lack retention. Revalidate current scripts (`scripts/hot-tier-trim.sh`, `postgres/init/32_retention_policy.sql`) before modifying.

Nautilus cross-check: Not Nautilus-owned.

Implementation instruction: add explicit retention jobs/windows per table, with conservative defaults and operator-configured periods. Never delete open trades or active command rows. Tests must seed old/new rows and prove only eligible rows are pruned.

### F-007 - DB Security Hardening

Pre-fix audit: PG audit `:52-57` covers RLS, NOTIFY payload sensitivity, privileges, raw exception leakage, audit hash chain. Revalidate each file before implementation.

Nautilus cross-check: Security around NT-V3 DB/API is custom; Nautilus does not solve cross-strategy DB exposure.

Implementation instruction: split into separate PRs: API exception sanitization, NOTIFY payload reduction, privilege scope, RLS, audit hash-chain fix. Operator decision required for RLS rollout. Tests must prove no cross-strategy leakage and no live write breakage.

### F-008 - Long-Term Schema Hardening

Pre-fix audit: PG audit `:45-49` covers financial `NUMERIC`, FK constraints, CHECK constraints, uniqueness, pooling. These are high-risk migrations.

Implementation instruction: do not start until F-004/F-005/F-006 are green. Split by table/constraint family. Each migration needs rollback, test data, and live write compatibility validation.

### B-001 - B.1 Gate Status

Pre-fix audit: Section 20 now says B.1 is not accepted at `COMPLEXITY_REDESIGN...:1822-1824`; this must remain until RC-003/B-004/B-005 are green.

Implementation instruction: no code change. Update the TODO status only after tests and artifacts exist. This prevents accidental B.2 start.

### B-002 - Settings Load-Bearing for New Paths

Pre-fix audit: `nui/sdk/settings.py:96-118`, `:307-318` exists; runtime config injection still lives in `strategies/run.py:858-909`. Nautilus uses `StrategyConfig` for strategy parameters; global deployment settings remain NT-V3 custom.

Implementation instruction: choose one new Phase B code path, preferably CLI/deploy config, and make it read the Settings singleton. Do not rewrite live strategy YAML parsing. Add tests proving one value has one source in that path.

### B-003 / E-004 - No-Op Config and Gate Truth

Pre-fix audit: no-op/unwired evidence includes S1 config comments/fields, S3 `strategy_config.yaml:79`, `:86`, S11 configs, S6 no-op daily kill doc, and strategy dataclass comments. Revalidate exact current YAML paths before implementing because path names differ between NT-V3 and Nautilus_Strategies.

Nautilus cross-check: Strategy configs use Nautilus `StrategyConfig`, but gate semantics are custom. Keep validation explicit.

Implementation instruction: add validator reporting that maps config key -> dataclass field -> code read -> gate active/no-op. First version should fail only on unknown misleading active fields; use warnings for documented no-ops until operator accepts stricter gating.

### B-004 / TV-003 - Parity Harness Artifact

Pre-fix audit: Phase B README requires parity at `PHASE_B_README.md:62`, `:134`; evidence of an end-to-end current artifact is incomplete.

Nautilus cross-check: Nautilus backtesting/catalog tools may be usable for parity; use core catalog/backtest support directly where possible rather than inventing a second simulator.

Implementation instruction: run one demo old/new strategy parity flow and save artifact under an audit/digest path. The artifact must include data range, strategy alias, gate decisions, entries/exits, PnL delta, and command used.

### B-005 / DOC-002 - Documentation Correction

Pre-fix audit: `docs/sys_docs/ARCHITECTURE.md:113-117` is stale about manager monolith size; Section 20 is corrected but architecture docs still need alignment.

Implementation instruction: update docs after B.1 gates are true. Cite exact code line evidence. Do not document aspirational services as implemented.

### B-006 - S6 First Composed-Service Migration

Pre-fix audit: S6 still imports shared mixins and contains large signal classes (`AdaptiveTrendV11_NT.py:229-234`, `:441-1642`, `:1799-1803` in prior audit). No `nautilus_sdk/services` composed-service tree was found; current source has `nui/sdk/*` helpers but not Phase B composed services.

Nautilus cross-check: Use native `Strategy`, `StrategyConfig`, `subscribe_bars`, `cache`, `order_factory`, and event callbacks directly. Services may wrap only NT-V3 concerns such as NUI reporting, risk persistence, and config validation.

Implementation instruction: create S6 v2 behind a separate alias/container. Extract one responsibility at a time from mixins into explicit composed collaborators only where they remove MRO ambiguity. Preserve signal behavior. Run validate, 30-day parity, and one-day soak before cutover.

### B-007 - Remaining Strategy Migration Sequence

Implementation instruction: after B-006, produce a migration order memo. Current default blockers: S4 waits on RC-004/ST-001; S5/S8 wait on E-005/ST-002; S11 waits on F-002/ST-003; S1 waits on E-001; S2/S3/S7/S8 wait on health and CLI validation. Each migration repeats B-006 gates.

### BP-001 - Read-Only Lifecycle CLI

Nautilus cross-check: Read-only CLI should not call strategy methods directly. It should read existing manager/Docker/runtime status. Avoid a new lifecycle manager.

Implementation instruction: add `status` and `logs` first after RC-003 and health model. Tests compare CLI output to known manager/Docker fixtures.

### BP-002 - Mutating Lifecycle CLI

Blocked by F-003. After command bus is atomic, implement one mutating verb at a time. Each verb must write an idempotent command row with `op_id`, show status, and validate execution exactly once. `force-exit` requires extra Nautilus/order-state validation and operator checkpoint.

### BP-003 / CR-001 - SDK Helpers

Blocked by B-006. Helpers must be extracted from repeated code found during S6 migration. The acceptance rule is net deletion plus clearer call path. Reject helpers that simply wrap one function call or hide Nautilus semantics.

### BP-004 - Deprecation Warnings and `NT004`

Blocked by v2 path. Add warnings to old mixin imports and CI lint preventing new imports only after a replacement exists. Existing live code must still run until migrations complete.

### BP-005 - `ntv3 dev`

Deferred. Build only after CLI status/logs and one migrated strategy are stable. It must use a synthetic feed or Nautilus-supported local backtest/development path, not live services.

### E-001 - S1/S6 History and Filter Policy

Nautilus cross-check: Nautilus data catalog/backtest can help validate history requirements, but the policy is strategy-specific. Revalidate current candles depth and S1/S6 config/code. Pick one: backfill, relax, or hybrid. Any relax is a behavioral change and requires disclosure plus parity/backtest comparison.

### E-002 - Pause Persistence Runtime Validation

Pre-fix audit: E.2 code exists in `nui/sdk/client.py:490`, `:716` per audit. Validate restart behavior with a demo strategy after F-002 risk persistence is understood. Do not conflate pause state with risk halt state.

### E-003 - Binance `-1003` vs Health

After RC-001, collect fresh logs for S3/S5/S8 and sidecar. If `-1003` remains, decide operator-side network/key/proxy/limit plan. Do not solve with another retry wrapper until the actual egress/rate source is proven.

### E-005 / ST-002 - Elliot Fill-to-`live_trades` Writer Gap

Nautilus cross-check: Start from native `OrderFilled` and strategy ID/event fields. Trace from S5/S8 fill callback to bridge/writer `record_open` and `live_trades`. Do not add a second writer. Add fill-to-row regression and strategy-id uniqueness proof.

### CR-003 - `live_trades` Writer Ownership

Pre-fix audit evidence: `pg_trade_writer.py`, `pg_healer.py`, manager `trades.py`, and manager `admin.py` all mutate `live_trades`; tests allow exceptions. After F-002/F-003/E-005, re-audit writers and mark canonical writer plus constrained admin/healer exceptions. Update tests to prevent new uncontrolled writers.

### DOC-003 - Phase F Audit Canonical Status

Document whether `postgres/audits/PG_AUDIT_01_2026-06-07.md` is committed canonical evidence or working-tree draft. Do this before Phase F signoff.

---

## 8. Testing and Runtime Validation Matrix

| ID | Existing Tests to Run | New Tests to Add | Runtime Validation |
|---|---|---|---|
| RC-001 | Compose config validation | Optional sidecar health command test | Docker health + `/health` 200 |
| RC-002/F-004 | `test_schema_migrations_drift.py`, `test_init_file_count.py` | Migration 36 ledger assertion if absent | Fresh init/live ledger check |
| F-004b | Reports tests if present | `/reports/positions` regression | API returns 200 |
| RC-003 | `test_ntv3_cli_validate.py`, `test_ntv3_cli_deploy.py` | All-alias validate smoke | Direct CLI validate all aliases |
| RC-004 | S4 tests | Reconciliation mismatch/malformed payload tests | S4 soak no mismatch |
| RC-005 | Health tests if present | Structured health serialization + strategy smoke | Docker/UI/log health agree |
| F-001 | Migration tests | Writer upsert + query plan tests | Row growth bounded, latency down |
| F-002 | Risk/PnL tests | Close PnL non-null + restart persistence | Halt/HWM survives restart |
| F-003 | Command tests | Duplicate consumer/idempotency tests | Duplicate consumers execute once |
| F-005 | Migration tests | Query plan/index existence tests | Query plans use indexes |
| F-006 | Retention tests | Old/new row pruning tests | Retention job prunes eligible rows |
| B-003/E-004 | CLI validate tests | Config key -> code gate truth tests | Fleet validation reports no hidden gates |
| B-004 | Parity harness tests | Artifact verification test | Demo parity artifact produced |
| B-006/B-007 | CLI + parity + strategy unit tests | Per-strategy migration regression | One-day v1/v2 soak |
| BP-001 | CLI tests | Status/logs output fixture tests | CLI matches manager/Docker |
| BP-002 | Command tests | Per-verb idempotency tests | Mutating command executes once |
| BP-003/BP-004 | Lint/unit tests | Helper behavior and import lint tests | Existing live code still runs |

---

## 9. Post-Fix Audit Checklist

Use the shared checklist in Section 7 after each item. Minimum evidence required before moving on:

- File/line diff evidence.
- Search evidence showing old broken path removed or disabled.
- Test command and result.
- Runtime validation command/log/API evidence, or explicit "not applicable" with reason.
- Documentation status update.
- Dependency list updated if the fix changes downstream order.

---

## 10. Post-Fix Adversarial Audit Checklist

Use the shared adversarial checklist in Section 7 after each item. The item is not complete if the answer to any of these is unresolved:

- The fix introduced a new wrapper/manager/adapter without deleting more complexity.
- Runtime path became harder to trace.
- Health, PnL, UI, execution, or exchange state can now disagree silently.
- A test passes while the live path is not wired.
- Documentation says complete without runtime proof.
- The fix conflicts with Phase B, B+, E, F, or G status.

---

## 11. TODO Document Update Instructions

After each item completes:

1. Update `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:1816-1898`.
2. Add a completion row or status note with:
   - TODO ID
   - Previous status
   - Change made
   - Complexity result
   - Nautilus core alignment
   - Tests passed
   - Runtime validation
   - New status
   - Remaining follow-up
3. Update the relevant audit/memory file:
   - `docs/sys_docs/_audit/NT_V3_FULL_SYSTEM_COMPLEXITY_AUDIT_MEMORY_2026_06_10.md`
   - `docs/sys_docs/_audit/NT_V3_REDESIGN_ACTIVE_ROADMAP_AUDIT_2026_06_10.md` if the finding status changes materially
4. Update subsystem docs only when code/runtime evidence exists.
5. Do not mark done if validation is code-only and the item requires runtime proof.

Completion table template:

| TODO ID | Previous Status | Change Made | Complexity Result | Nautilus Core Alignment | Tests Passed | Runtime Validation | New Status | Remaining Follow-Up |
|---|---|---|---|---|---|---|---|---|
|  |  |  |  |  |  |  |  |  |

---

## 12. Rollback and Safety Plan

| Change Type | Rollback Plan | Safety Notes |
|---|---|---|
| Docker health/deploy | Revert compose/Dockerfile, rebuild affected service only | No fleet restart unless required. |
| Postgres migration | Ship rollback SQL where schema changes are non-trivial; backup before live apply | Use `CREATE INDEX CONCURRENTLY` for live indexes. |
| Command bus | Feature flag old claim path only for emergency; preserve command rows | Do not enable mutating CLI until proven. |
| Strategy config | Sequential per-strategy revert; preserve previous YAML | No parallel restarts. |
| Strategy code migration | Keep v1 running; deploy v2 side-by-side; use `--legacy-on` rollback | One-day soak before cutover. |
| UI/API | Revert route/query change; keep API shape stable | Add regression before live change. |
| Docs | Revert doc section only | Docs must not claim runtime success early. |

---

## 13. Final Development Roadmap

### Milestone 1 - Restore Truthful Gates

- Complete DOC-001/G-001 verification.
- Complete RC-001, RC-002/F-004a, F-004b, RC-003, RC-006.
- Gate: Docker sidecar health truthful, migration tests green, reports endpoint fixed, CLI validation green.

### Milestone 2 - Stabilize Runtime Safety

- Complete RC-004/ST-001 and RC-005/CR-002.
- Complete F-002, F-001, F-003.
- Gate: S4 safe or carved out, structured health works, PnL/risk persistence correct, commands atomic.

### Milestone 3 - Remove Database Pressure and Ambiguity

- Complete F-005, F-006.
- Stage F-007/F-008 only after operator/security decisions.
- Gate: target query plans use indexes, retention jobs tested, no live DB pressure blocking migrations.

### Milestone 4 - Prove Phase B.1

- Complete B-001 through B-005, B-003/E-004, B-004/TV-003.
- Gate: Settings path proof, no-op config validation, parity artifact, docs accurate.

### Milestone 5 - First Strategy Migration

- Complete E-001/E-002/E-003/E-005 as needed for baselines.
- Complete B-006 for S6 only.
- Gate: S6 v2 validates, matches parity, and soaks one day beside v1.

### Milestone 6 - Fleet Migration and B+ Start

- Complete B-007 per strategy with explicit blockers.
- Complete BP-001.
- Complete BP-002 only after F-003 proof.
- Complete BP-003/BP-004 only after composed-service duplication is proven.
- Defer BP-005 until this milestone is stable.

Final rule: do not proceed to the next item or milestone unless the current item has completed all eight gates: pre-fix audit, Nautilus core cross-check, adversarial pre-fix audit, implementation, tests, post-fix audit, adversarial post-fix audit, and documentation update.

