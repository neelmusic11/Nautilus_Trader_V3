# NT-V3 Complexity Redesign TODO — A + B + B+ (Phase C Deferred)

**Date:** 2026-05-20
**Status:** AUTHORITATIVE. Supersedes `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md` (which covered A+B+C).
**Sources:** `COMPLEXITY_REDESIGN_PLAN_2026_05_20.md`, `08_phase_b_endpoint_analysis.md`, `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md`, `AUDIT_NT-V3_2026_05_20_VERIFIED.md`
**Phase C status:** DEFERRED — see §End for revisit triggers + dropped items.

**Total active items: 40 (P0-pre=3, P0=5, P1=24, P2=8).** Pre-execution close before Week 1 kickoff.

Tier definitions:

- **P0-pre** — Plan-audit gap that must close before Week 1 kickoff.
- **P0** — Unblocks safe wiring/deployment (latent production bug or silent-failure mode firing now).
- **P1** — Removes scatter/coupling (canonical resolvers, single-writer, monolith carve, B+ ergonomics).
- **P2** — Polish (doc cleanup, dead-code outside critical path, cosmetic drift).

---

## Pre-execution (close before Week 1 kickoff)

- [x] [P0-pre] **IMP-1 — Resolve Week 1 capacity gap (LD-43 + LD-36 vs LD-1)** (refs: IMP-1, LD-43, LD-36, LD-1) — CLOSED 2026-05-21 (user-approved). Plan §4.1 line 217-221 carries audit's exact footnote arithmetic; TODO acceptance pointer corrected to canonical plan filename. LD-43 W1 time-lock + LD-36 sweep moved to A1.T6 + A1.T7 confirmed across plan lines 215, 222, 245, 247, 249, 270, 275.
      Acceptance: §4.1 of `COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` updated with footnote "Week 1 capacity = 3 dev-days; LD-43 = 2.5 dev-days; LD-36 sweep parallelizable across Weeks 2-3 alongside A1.T4/T5/T6." LD-43's three P0s remain time-locked to Week 1; LD-36 retroactive sweep moves to A.1 window (A1.T6 + A1.T7).
      Effort: S (1 hour audit + 30 min plan edit)
      Risk: Sliding LD-36 leaves a 2-week window where new strategies could be added without gates retroactively applied; mitigation = freeze new-strategy adds until A.1 closes.
      Sequence: independent; must close before Week 1 starts.

- [x] [P0-pre] **IMP-2 — Add §9.6 cross-cutting concerns section to plan + budget implementation** (refs: IMP-2, LD-8, LD-12, LD-24) — CLOSED 2026-05-21 (user-approved). §9.6 authored covering 5 concerns with explicit acceptance criteria + Prometheus metrics catalogue + alert thresholds. New §4.5.7 A4.T7 line item adds `OPS_RUNBOOK_v2.md` (~1 dev-day). New Week-0 pre-exec deliverable `scripts/ops/host_capacity_baseline.sh` (~0.5 dev-day). Phase C deferral savings drop budget from ~5 → ~4 dev-days impl.
      Acceptance: New plan section §9.6 covers (a) `ntv3` CLI auth (Argon2 + per-action role), (b) sidecar TLS mutual cert, (c) Prometheus metrics per new component, (d) on-call runbook v2, (e) host capacity baseline. ~5 dev-days budgeted across A.4 (sidecar TLS) + B.1 (CLI auth) + B+.1 (CLI lifecycle verbs auth).
      Effort: M (2 dev-days authoring + ~5 dev-days implementation absorbed by A.4/B.1/B+.1)
      Risk: Without this, sidecar opens unauthenticated gRPC, CLI deploys production with no auth model; mitigation = auth model must ship in same PR as the verb it gates.
      Sequence: authoring independent; implementation rides on A.4/B.1/B+.1.

- [x] [P0-pre] **IMP-3 — Budget A1.T8 KPI instrumentation (4 scripts + fm_patterns.yaml)** (refs: IMP-3, LD-38, LD-40 A-4) — CLOSED 2026-05-21 (user-approved).
      Acceptance: A.1 task list adds A1.T8 with `scripts/kpi/kpi_a_followup_commits.sh` (~50 LoC), `scripts/kpi/kpi_b_fm_firing.py` (~200 LoC), `scripts/kpi/kpi_c_remediation_ratio.sh` (~80 LoC), `scripts/kpi/kpi_d_first_stable_trade.sql` (~100 LoC), and `tests/fm_patterns.yaml` with per-FM regex. LD-40 A-4 mechanically measurable via `bash scripts/kpi/kpi_a_followup_commits.sh`.
      Effort: M (~3.5 dev-days during A.1)
      Risk: Without instrumentation, "median follow-up commits <5" claim is unverifiable; mitigation = land scripts before A.1 cancel-gate review.
      Sequence: in A.1 alongside A1.T6 + A1.T7.
      **Closure note (2026-05-21):** All 5 deliverables shipped (4 scripts + `fm_patterns.yaml` + bonus `kpi_d_wrapper.sh` for end-to-end UX). Smoke-run baselines: KPI-A=13 ✓, KPI-B=10/17 ✓ (exact FM set match), KPI-C=32.0% ✓ (within audit's 30–31% baseline neighbourhood). **KPI-D baseline confirmation DEFERRED to ~2026-06-19** (30d post demo-account reset of 2026-05-20) per user-approved option (b); SQL + wrapper machinery verified green, but `live_trades` post-reset substrate has only `ns4dca_ctl_binance_nt` rows so a measurable median can't reproduce the audit's "4–7 days" baseline until cohort accrues. Open follow-up (non-blocking): `scripts/kpi/alias_map.yaml` for overlay↔commit-alias mismatches (e.g. `ns4dca-ctl`↔`s11`).

---

## Week 1 — P0 firing-now sprint (time-locked by LD-43)

- [ ] [P0] **AUD-035 — `forbid_unknown_fields=True` on every `StrategyConfig` subclass (or enforced in `run.py:634`)** (refs: AUD-035, LD-18 (a), LD-43 W1.T1)
      Acceptance: A misspelled YAML key (`g1_enable: true` for `g1_enabled`) under `strategy:` raises at strategy boot with a message naming the offending key. `tests/test_yaml_typo_loud_fail.py` parametrizes this for all 8+ strategies.
      Effort: S
      Risk: Existing YAMLs may have latent typos silently dropped; mitigation = run validator across all live YAMLs in dry-run first; fix uncovered typos before flipping the flag.
      Sequence: independent; ship in same PR cluster as AUD-036 (regression net).

- [ ] [P0] **AUD-037 — Replace `setup-host-dirs.sh` hardcoded 4-tuple with overlay-glob autodiscovery; chown 6 missing dirs** (refs: AUD-037, LD-43 W1.T2)
      Acceptance: `stat -c '%U:%G' logs/*` shows `neelesh:neelesh` (or `$MGR_UID:$MGR_GID`) for every overlay alias. `tests/test_log_dirs_match_strategies.py` fails if YAML overlay set diverges from on-disk dir set. Backfill via `sudo chown -R "$MGR_UID:$MGR_GID" logs/s{2,3,4,5,7,8}*`.
      Effort: S
      Risk: Wrong chown leaves logs unwritable; mitigation = autodiscovery mirrors `start.sh:60-63`, semantics match the rest of the start path.
      Sequence: independent.

- [ ] [P0] **AUD-009 — Mount `${STRATEGIES_DIR}:/app/configs:ro` in telegram-relay OR drop `_load_strategy_yaml` reparse path** (refs: AUD-009/N-C3, AUD-009/A-04, LD-7, LD-43 W1.T3)
      Acceptance: Option (b) preferred per LD-7: `_load_strategy_yaml` + `_flatten_strategy_yaml_config` deleted (~120 LoC) and Telegram bot reads strategy metadata via `/api/v1/strategies/{sid}/metadata`. Otherwise (a) `docker exec nt-v3-telegram-relay ls /app/configs` returns live YAML directory AND `/strategy_config <sid>` returns same fields as manager UI.
      Effort: S (mount) or M (rewrite)
      Risk: Relay may surface metadata before strategy UPSERTed its row; mitigation = relay falls back to "registering…" message instead of `{}`.
      Sequence: independent.

---

## Phase A — Stabilise foundations

- [ ] [P0] **AUD-001 — Delete `/home/neelesh/NT-V3/strategy_actor/` recursively + update 4 platform docs in same PR** (refs: AUD-001, AUD-004, AUD-021/C-06, AUD-053, AUD-NEW-A, LD-19, LD-37)
      Acceptance: `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` returns 0 hits. `manager.py:91-100` collapses to direct `from strategies.shared.symbol_normalization import normalize_logical_symbol` with one ImportError handler. `tests/test_nui_bridge_race_guard.py` moved to `Nautilus_Strategies/strategies/shared/tests/`. Same PR updates ARCHITECTURE.md:141-145, STRATEGY_DEPLOYMENT.md:58 & :92, SDK_INTEGRATION.md:658.
      Effort: S
      Risk: Live caller missed by grep; mitigation = unit + integration suites + Playwright smoke before merge; orphan tree has fan-in 1.
      Sequence: independent; runs alongside Week 1 cluster.

- [ ] [P0] **AUD-040 — Add CI test `tests/test_w_strategy_id_agreement.py`** (refs: AUD-040, LD-18 (b))
      Acceptance: Test iterates `strategies.d/*.yml`, extracts `services.*.environment.NAUTILUS_UI_STRATEGY_ID` + `services.*.labels.nautilus.strategy_id`, loads strategy YAML's `nui.strategy_id`, imports dataclass to read `nui_strategy_id` default, asserts all 4 match.
      Effort: S
      Risk: Test surfaces drift audit didn't spot; mitigation = live PG agreement verified for all 10 strategies, first run should be green.
      Sequence: independent; ships alongside other A.1 CI gates.

- [ ] [P1] **AUD-001/N-H1 — Bake canonical symbol_normalization into the manager image; WARNING log on fallback** (refs: AUD-001/N-H1, AUD-048)
      Acceptance: `docker exec nt-v3-manager python -c "from nui.sdk.symbol_normalization import normalize_logical_symbol; print(normalize_logical_symbol('1000PEPEUSDT'))"` returns canonical strategy-side answer for every `1000X` prefix. Fallback path emits WARNING `fell back to _fallback_normalize_logical_symbol for value=…`.
      Effort: S
      Risk: New build-time sync point; mitigation = strategies-repo module is source of truth; manager image COPYs at build (one Dockerfile line).
      Sequence: after AUD-001 orphan delete.

- [ ] [P1] **AUD-025 — Land canonical `nui/sdk/dsn.py::resolve_dsn(kind)` and delete ≥21 of ≥22 callers** (refs: AUD-025, LD-24)
      Acceptance: `grep -rn "POSTGRES_DSN_FILE\|TRADING_OPS_DSN_FILE\|pg_strategy_dsn" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` shows uses confined to `dsn.py` + tests. `resolve_dsn` raises `RuntimeError` on empty/missing DSN.
      Effort: M
      Risk: Sites use different secret preferences (`trading_ops_dsn` vs `pg_strategy_dsn`); mitigation = `kind` arg encodes historical preference per site; back-compat shim documents deprecated aliases.
      Sequence: independent; A.2 work.

- [ ] [P1] **AUD-002 — Carve `manager.py` into APIRouter sub-modules** (refs: AUD-002, LD-5)
      Acceptance: `wc -l nui/manager/manager.py` ≤ 800. `nui/manager/routes_{auth,admin,strategies,risk,reports,dashboard}.py` exist; each registers an `APIRouter`. Endpoint count per file ≤30. Existing public + admin endpoint smoke tests pass.
      Effort: L
      Risk: Route ordering / global-state references (`_sse_queues`, `_pg_conn`, `_redis_revoke`) bleed across modules; mitigation = single-PR per router with shared globals re-exported from `manager.py` until all routes moved.
      Sequence: after AUD-007 force-exit decision (so routes you move are routes you keep). Serial with AUD-019 (both touch manager + bridge).

- [ ] [P1] **AUD-019 — Make bridge the sole `live_trades` writer; demote SDK + manager + healer writes to `nui_commands`** (refs: AUD-019, AUD-024, AUD-022, LD-6)
      Acceptance: `grep -rn "INSERT INTO live_trades\|UPDATE live_trades\|DELETE FROM live_trades" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` returns hits only inside `strategies/shared/nui_bridge_actor.py`. SDK `PgTradeWriter` and `pg_healer` move into bridge MessageBus handlers. Manager force-close endpoints write to `nui_commands` and the bridge consumes.
      Effort: L
      Risk: Loss of SDK advisory-lock optimization on `(strategy_id, nt_position_id)`; mitigation = bridge `_reconcile_open_pg_against_canonical` runs every cycle; `uniq_live_trades_open` already present.
      Sequence: serial with AUD-002; both touch manager + bridge.

- [ ] [P1] **AUD-007 — Pick one command socket; update ARCHITECTURE.md §3.2** (refs: AUD-007, D-6, LD-6)
      Acceptance: Option A (preferred): `nui_bridge_actor._handle_pg_command(channel="force_exit", ...)` drives `_nui_client.close_*` AND `nui/sdk/client.py:2161-2254 _command_poll_loop` retired. OR Option B (minimal): `LISTEN force_exit` branch removed from `nui_bridge_actor.py:1112-1143`. Either way `ARCHITECTURE.md:220-245 §3.2` updated; user-memory `reference_nui_command_flow_architecture.md` updated.
      Effort: M
      Risk: SDK poll latency baseline; mitigation = option A preserves/improves since PG NOTIFY is sub-second.
      Sequence: before AUD-002 carve (so routes moved are routes kept).

- [ ] [P1] **AUD-049 — Add `op_id TEXT UNIQUE WHERE status IN ('pending','processing')` to `nui_commands`; both writers compute it** (refs: AUD-049)
      Acceptance: Schema migration adds partial-unique index. `manager.py:2275, 2656` and `ops/telegram-relay/commands_writer.py:109` compute `op_id = sha256(strategy_id + command + sorted_payload_json + floor(ts/window))`. "Click force_exit twice within 5s" reproducer yields one row in `nui_commands` and one SDK callback.
      Effort: M
      Risk: Existing rows have no `op_id`; mitigation = backfill with random suffix during migration so unique partial index creates safely.
      Sequence: independent; lands as part of A.2 schema work.

- [ ] [P1] **AUD-036 — Add unit test `tests/test_w_gate_registry_uniformity.py`; fill S4 + S5 missing gates** (refs: AUD-036, LD-18 (c), LD-36)
      Acceptance: For each `strategies/<Sxx>/.../strategy_config.yaml`, every key in `GATE_REGISTRY.md` is present. **S5 needs 4 gates added** (g7_volume_sort, gvwap_macro_enabled, gvwap_dev_enabled, gvwap_width_enabled); **S4 needs 2 gates added** (g7_volume_sort, gvwap_macro_enabled).
      Effort: S
      Risk: Filling `false` for previously-absent gate must not enable wired path; mitigation = `false` keeps gate inert.
      Sequence: same PR cluster as AUD-035 (regression net).

- [ ] [P1] **AUD-038 — Extract `scripts/lib/_overlay_args.sh::collect_overlay_args()`; source from 5 callers** (refs: AUD-038)
      Acceptance: `start.sh`, `stop.sh`, `restore.sh`, `emergency-restart.sh`, `preflight.sh` source `_overlay_args.sh` and call `collect_overlay_args`. No raw `for f in strategies.d/*.yml` loops remain in those 5 scripts.
      Effort: S
      Risk: Subtle behavior diffs (preflight excludes `.example`; others don't); mitigation = helper parameterized via flag.
      Sequence: independent.

- [ ] [P1] **AUD-042 — Replace `_ALLOWED_*` frozensets in `strategies/run.py:73-141` with NT-core msgspec introspection** (refs: AUD-042)
      Acceptance: 6 `_ALLOWED_*` frozensets computed at runtime from `msgspec.inspect.type_info(<NT-core class>).fields`. NT-core upgrade no longer requires editing frozensets.
      Effort: M
      Risk: NT-core may not expose every field via msgspec; mitigation = fall back to hand-maintained set for missed fields with TODO to upstream.
      Sequence: independent; A.2 work.

- [ ] [P1] **AUD-041 — Add `nautilus.monitor=true` label to platform services; drop `HEALTH_MONITOR_CONTAINERS`** (refs: AUD-041)
      Acceptance: `docker-compose.yml` removes `HEALTH_MONITOR_CONTAINERS` env. Every platform service block (postgres, manager, binance-data-updater, docker-socket-proxy, redis, cdc-translator, backup-scheduler) has `labels: nautilus.monitor: "true"`. `ops/health-monitor/health_monitor.py` enumerates by label only.
      Effort: S
      Risk: Service renames affect label space; mitigation = label is fixed regardless of container name.
      Sequence: independent.

- [ ] [P1] **IMP-4 — Add RX-6 risk: in-container supervisor masks crash loops** (refs: IMP-4, RX-6, LD-8)
      Acceptance: A.4 task adds runner-image wrapper around `Strategy.on_start`: either (a) exit container after N failures in 60s, or (b) increment Prometheus counter `strategy_internal_restarts_total{strategy=...}`. Plan §9.4 adds RX-6 entry. `docker inspect RestartCount` becomes a true signal again.
      Effort: S (~1 dev-day)
      Risk: Wrapper miscounts transient `on_start` retries as crashes; mitigation = N=3 failures within 60s threshold; document in OPS_RUNBOOK_v2.
      Sequence: A.4 alongside sidecar work (LD-8).

- [ ] [P1] **AUD-NEW-A — Update 4 platform docs to drop orphan-tree references (visibility tracker for the AUD-001 PR)** (refs: AUD-NEW-A, D-5, D-8, LD-19)
      Acceptance: ARCHITECTURE.md:141-145 tree diagram drops `strategy_actor/`. STRATEGY_DEPLOYMENT.md:58 + :92-93 stops instructing operators to keep both copies in sync. SDK_INTEGRATION.md:658 points at canonical strategies-repo path. Lands in same PR as orphan delete.
      Effort: S
      Risk: An old runbook references orphan; mitigation = grep-and-fix all `strategy_actor/` references at the same time.
      Sequence: same PR as AUD-001.

- [ ] [P1] **AUD-007/D-6 — Refresh ARCHITECTURE.md §3.2 to describe real command flow** (refs: AUD-007, D-6, LD-37)
      Acceptance: ARCHITECTURE.md:220-245 no longer describes `pg_notify("manager_command", …)` → `_on_manager_command` (zero source matches). Section matches §3.2.1's correct SDK-poll description OR option A's new flow if AUD-007 resolved via PG LISTEN. User-memory `reference_nui_command_flow_architecture.md` updated.
      Effort: S
      Risk: None (doc-only).
      Sequence: same PR as AUD-007 decision.

---

## Phase B — Reshape the seams

- [ ] [P1] **AUD-008 — Adopt `/strategies/{sid}/lifecycle` abstraction; retire 5 docker-passthrough endpoints + Telegram raw container commands** (refs: AUD-008, LD-12, LD-25 partial)
      Acceptance: New endpoint family `/api/v1/strategies/{sid}/lifecycle` with `restart`, `pause`, `resume`, `logs?lines=N`. 5 docker-passthrough endpoints removed or behind strict ops-RBAC tier. Telegram `/restart <strategy-alias>` resolves via `StrategyNameResolver`. `auto_remediation._INFRA_BLACKLIST` becomes capability flag on `strategies.metadata`. V3 JSX (34 references) consumes strategy-keyed verbs only.
      Effort: M
      Risk: Container-naming runbooks break; mitigation = doc alias↔container mapping during transition; keep docker endpoints under feature flag for one release.
      Sequence: prerequisite for B+.1.

- [ ] [P1] **AUD-003 — Delete `_get_dashboard_html_v2` + the `/v2` route + `static/vendor/`** (refs: AUD-003, LD-20)
      Acceptance: `ui_assets.py` ≤ 430 LoC; `manager.py` has no `/v2` route or V2 import. `du -sh nui/manager/static/vendor/` returns 0. CHANGELOG anchors git SHA for "V2 dashboard rollback (deprecated)".
      Effort: S
      Risk: A team consumes `/v2`; mitigation = grep external runbooks + ops docs first.
      Sequence: independent; B.1 prep work.

- [ ] [P1] **AUD-047 — Add `tests/test_shared_mixin_signatures.py` snapshot-testing every public mixin signature** (refs: AUD-047, LD-18 (d))
      Acceptance: Test snapshots `(name, signature)` for every public method in `strategies/shared/{sl_gate_mixin,position_metadata_mixin,order_lifecycle_mixin,daily_pnl_kill_mixin}.py` and `NUIBridgeConfig.__init__` args. Snapshot in `tests/snapshots/mixin_signatures.json`. Pre-commit hook fails on signature change without explicit snapshot-bump.
      Effort: S
      Risk: Intentional signature changes slowed by snapshot-bump PR step; mitigation = that's the desired UX (signature changes are cross-strategy events). Becomes legacy net once LD-11 retires mixins in B.2.
      Sequence: ships in B.1 alongside CLI MVP; supersedes itself once LD-11 lands.

- [ ] [P1] **AUD-039 — Generate per-strategy YAML `strategy:` block from dataclass** (refs: AUD-039, LD-9, LD-10)
      Acceptance: `python -m strategies.shared.dump_defaults strategies.S2.S2_ZvwapStrategy_Binance.ZvwapStrategy_NT:ZvwapStrategyConfig` emits YAML snippet with every dataclass field + default + type-derived comment. Unit test asserts `set(yaml_keys_under_strategy) ⊆ set(dataclass_fields)` for every live strategy.
      Effort: M
      Risk: Tooling drift if dataclass evolves and YAML not re-generated; mitigation = `forbid_unknown_fields=True` from P0 catches drift loudly.
      Sequence: in B.1 as foundation for Pydantic v2 swap.

- [ ] [P1] **AUD-009/N-M3 — Standardize manager + telegram-relay on single `_strategy_capability_enabled` reader; fix stale docstring** (refs: AUD-009/N-M3)
      Acceptance: `_strategy_capability_enabled` defined once in `nui/sdk/` (or shared module), called from both `nui/manager/commands.py` and `ops/telegram-relay/queries.py`. `commands.py:235` docstring corrected to "PG `metadata` table via `PGConnection` placeholder translation."
      Effort: S
      Risk: Latency added if surfaces now hit PG instead of local SQLite; mitigation = manager already on PG; relay's already-PG access pattern remains.
      Sequence: independent.

- [ ] [P2] **IMP-5 — Reconcile B-5 acceptance with KPI-A post-B target** (refs: IMP-5, LD-40 B-5, LD-38)
      Acceptance: Plan §5.5 B-5 and §7.1 KPI-A trajectory both state ≤3 follow-up commits post-B. The two-number conflict ("B-5 ≤5" vs "KPI-A ≤3") is removed.
      Effort: S (~15 min)
      Risk: None (numeric reconciliation only).
      Sequence: independent.

- [ ] [P2] **IMP-7 — Add B.1 mini-acceptance gate** (refs: IMP-7, §6.7)
      Acceptance: Plan adds B.1 gate before B.2 kickoff: "CLI MVP works for `ntv3 strategy new --template demo`; Settings singleton load-bearing; parity harness scaffolded on demo strategy." Signed off before B.2 begins.
      Effort: S (~30 min)
      Risk: Gate adds calendar drag; mitigation = gate is verifiable in <1 hour by re-running A.1 CLI session sample.
      Sequence: independent; plan edit.

- [ ] [P1] **IMP-10 — Define "1-day soak passes" for LD-3 with concrete metrics** (refs: IMP-10, LD-3, LD-22)
      Acceptance: Plan + `STRATEGY_AUTHORING_GUIDE.md v2` state soak passes iff (a) live PnL within 0.5bp of v1 reference over 24h, (b) no ERROR/CRITICAL log lines from v2 path, (c) all 4 KPIs hold post-phase target. Backtest parity (LD-22 ≤1bp) and live soak gate documented as distinct.
      Effort: S (~1 hour)
      Risk: Stricter soak gate may extend B.2 per-strategy migration window; mitigation = covered by IMP-1 capacity replan.
      Sequence: before B.2 first per-strategy migration.

- [ ] [P1] **IMP-9 (reshaped) — Decide S4 RalliV1 + Phase 3.1.17 signing-unification dependency** (refs: IMP-9, LD-21, RB-4, project_nt_v3_signing_unification.md)
      Acceptance: Plan §B.3 explicitly declares one of: (a) "Phase 3.1.17 OUT OF SCOPE for A+B+B+; if not shipped by Week 14 of B, S4 stays on v1 path with user sign-off" OR (b) "Phase 3.1.17 scheduled as hard B.3 predecessor at ~5-7 dev-days." Brought into B scope (was previously C-coupled in original audit).
      Effort: S (30 minutes to decide)
      Risk: Option (b) extends B by ~1 week; mitigation = covered by IMP-1 capacity replan if chosen.
      Sequence: must decide before B.2 ordering finalised.

---

## Phase B+ — Ergonomic polish

- [ ] [P1] **B+.1 — Extend `ntv3` CLI to full lifecycle verbs (`restart`, `pause`, `resume`, `logs`, `force-exit`, `status`)** (refs: LD-B+1, LD-25 partial, LD-4)
      Acceptance: `ntv3 strategy restart <sid>`, `pause`, `resume`, `logs --follow`, `force-exit`, `status` all functional against B.1 manager. Each verb wraps the AUD-008 lifecycle endpoint family. Dashboard becomes observation-only; 7 operator runbooks updated to cite `ntv3` CLI for lifecycle. IMP-2 auth model (Argon2 + per-action role) gates `force-exit` and `--env live` invocations.
      Effort: L (~4-5 dev-days)
      Risk: CLI/UI duplication of state until dashboard cleanup; mitigation = CLI calls same endpoints as dashboard; no new state path.
      Sequence: depends on AUD-008 lifecycle abstraction + IMP-2 auth.

- [ ] [P1] **B+.2 — SDK helpers `nautilus_sdk.helpers.{lifecycle,gates,risk}` (without full new SDK)** (refs: LD-B+2, LD-14 partial, LD-11)
      Acceptance: New module trio wraps Phase B composed-services so strategy authors don't repeat scaffold. Strategy class boilerplate shrinks from ~1,500-2,000 LoC to ~700-900 LoC (2x reduction). NOT a new SDK — thin skin on Phase B composed services. Demo strategy reference updated; `STRATEGY_AUTHORING_GUIDE.md v2` shows old-vs-new diff.
      Effort: L (~5 dev-days)
      Risk: Helpers misalign with Phase B composed-service API once mixins retire; mitigation = land AFTER LD-11 mixin collapse in B.2; helpers consume LD-11 surface, not v1 mixins.
      Sequence: after B.2 LD-11 composition collapse.

- [ ] [P1] **B+.3 — Mark v1 APIs `@deprecated`** (refs: LD-B+3, LD-28 partial)
      Acceptance: All v1 SDK entry points (`PgTradeWriter`, `NUIBridgeConfig` legacy fields, mixin shim re-exports surviving from B) emit `DeprecationWarning` via `warnings.warn(..., DeprecationWarning, stacklevel=2)`. CI captures warnings; new v2 callers get zero deprecation noise. No removal — warnings only.
      Effort: S (~1 dev-day)
      Risk: Existing test suites may treat `DeprecationWarning` as failure; mitigation = `pytest.ini` filterwarnings policy explicit; runtime apps unchanged.
      Sequence: after LD-11 mixin shim retirement decision.

- [ ] [P1] **B+.4 — `ntv3 dev <strategy>` with simulated market + hot-reload** (refs: LD-B+4, LD-35)
      Acceptance: `ntv3 dev s99/mystrategy` boots strategy against a simulated market feed (replay from cloned PG, configurable speed), hot-reloads `signal.py` on file change, prints synthetic Signal events to stdout. New-strategy local iteration time drops from edit→rsync→restart→watch (~5 min) to edit→save→reload (~5-10 sec). NOT tied to v2 SDK — builds on Phase B composed services + B+.2 helpers.
      Effort: M (~2-3 dev-days)
      Risk: Simulated market may diverge from live Binance behaviour; mitigation = clearly labelled "demo only"; LD-22 parity harness remains the real gate before deploy.
      Sequence: after B+.2 helpers; independent of B+.1/B+.3.

---

## Phase A/B P2 polish

- [ ] [P2] **AUD-010 — Sweep `docs/` for stale `8096` port references; replace with `8095`** (refs: AUD-010)
      Acceptance: `grep -rn "8096" docs/ --include="*.md"` returns only legitimate `NT_V3_DEV_PORT` at `docs/USER_GUIDE.md:302`. 5 stale sites updated: `SESSION_AND_PASSWORD.md:54`, `STRATEGY_DEPLOYMENT.md:515`, `sys_docs/NUI_INTEGRATION_MAP.md:13`, `sys_docs/DOCKER_COMMANDS.md:233`, `sys_docs/NUI_REVIEW_2026-05-09.md:1`. `BACKUP_ADVISORY_KEY = 8096_8096` at `manager.py:4614` renamed to e.g. `0xBACEBACE`.
      Effort: S
      Risk: None (doc-only).
      Sequence: independent.

- [ ] [P2] **AUD-011 — Persist auth rate-limiter in Redis; loud-fail on missing `NAUTILUS_UI_SECRET_FILE`; trust-proxy header** (refs: AUD-011)
      Acceptance: `nui/manager/auth.py:77-93` state in Redis. Manager restart no longer wipes rate limit. If `NAUTILUS_UI_SECRET_FILE` unset and `NAUTILUS_UI_HTTPS=true`, manager startup fails clearly. Trust-proxy header logic extracts real client IP. `/admin/manager/restart` moved to stricter ops-RBAC tier.
      Effort: M
      Risk: Redis outage disables login rate-limit; mitigation = degrade to in-process limiter on Redis failure with WARNING.
      Sequence: independent; A.3 polish.

- [ ] [P2] **AUD-012 — Move `/admin/pg/{vacuum,migrate}` behind sidecar cron; rate-limit `pg_backup`** (refs: AUD-012)
      Acceptance: `/api/v1/admin/pg/vacuum` and `.../migrate` removed from manager (run from sidecar cron). `/api/v1/admin/pg/backup` retained with explicit per-day rate limit (Redis token bucket). `/admin/sse_clients`, `/admin/pg_subscribers` demoted to ops-only tier.
      Effort: M
      Risk: Operators lose ad-hoc verb; mitigation = surface scheduled backup metadata + manual-trigger button with rate limit in dashboard.
      Sequence: after AUD-002 manager carve.

- [ ] [P2] **AUD-021 + AUD-023 — Build `schema_migrations` ledger; harden `init-db.sh`** (refs: AUD-021, AUD-023, D-7, LD-17)
      Acceptance: `postgres/init/00a_schema_migrations.sql` creates `schema_migrations(filename TEXT PK, applied_ts TIMESTAMPTZ, checksum TEXT)`. Every init file ends with `INSERT INTO schema_migrations(filename, checksum) VALUES (…) ON CONFLICT DO NOTHING`. `init-db.sh` runs `-v ON_ERROR_STOP=1`, removes swallow `||{}` block, checks ledger before re-running. ARCHITECTURE.md:694 updated to dynamic count (currently 33).
      Effort: M
      Risk: First run may re-apply files wrong order; mitigation = seed ledger with current state via one-shot migration verifying expected hash.
      Sequence: independent; A.2 work.

- [ ] [P2] **AUD-026 — Add `NOT NULL` constraint + inverse partial index on `live_trades.nt_position_id`** (refs: AUD-026)
      Acceptance: Migration adds `ALTER TABLE live_trades ALTER COLUMN nt_position_id SET NOT NULL`. Inverse partial index `idx_live_trades_null_pid ON live_trades(strategy_id) WHERE nt_position_id IS NULL`. Two fallback UPDATEs at `pg_trade_writer.py:353, 365` deleted.
      Effort: M
      Risk: Legacy NULL rows; mitigation = Phase-3 verification confirms 0 NULL-pid rows live — backfill empty, migration safe to apply immediately.
      Sequence: after AUD-019 single-writer (so writes funnel through bridge before NOT NULL applies).

- [ ] [P2] **AUD-052 — Move template to `strategies.d/_examples/`; rename to remove `.yml.example` footgun** (refs: AUD-052)
      Acceptance: `_TEMPLATE_DO_NOT_RUN.yml.example` moved to `strategies.d/_examples/TEMPLATE.yml.disabled` (or out of globbed directory). `strategies.d/README.md` updated.
      Effort: S
      Risk: None (cosmetic).
      Sequence: independent.

---

## Sequencing notes

- **Pre-execution items must close before Week 1 kickoff.** IMP-1 reorders Week 1 vs LD-36; IMP-2 budgets cross-cutting auth/observability; IMP-3 budgets KPI scripts as A1.T8.
- **Week 1 P0 cluster is parallel-safe.** AUD-035, AUD-037, AUD-009 ship in any order; AUD-001 orphan delete + AUD-040 CI test ship alongside in same week.
- **AUD-035 + AUD-036 ship in same PR cluster** — gate-registry test is the regression net for `forbid_unknown_fields`. Scope: 4 gates on S5 + 2 gates on S4.
- **AUD-007 force-exit decision precedes AUD-002 carve** so the routes moved are the routes kept.
- **AUD-019 (single-writer) and AUD-002 (carve manager.py) are L; serial not parallel** — both touch manager + bridge.
- **AUD-021 + AUD-023 ledger** stays P2 (no longer chases a fire; AUD-020 REFUTED, partial index already present).
- **AUD-008 lifecycle abstraction is a prerequisite for B+.1 CLI lifecycle verbs.**
- **B+.2 helpers come AFTER LD-11 mixin collapse in B.2** so helpers consume composed-service surface, not v1 mixins.
- **B+.3 deprecation warnings come AFTER LD-11 mixin shim retirement decision.**

---

## End — Deferred items (Phase C revisit triggers)

**DROPPED FROM ACTIVE TODO** (Phase C-only; would re-add if revisit triggers fire):

- v2 SDK rewrite (`ntv3/sdk/`) — net-new ~3,000 LoC; depends on LD-14 single-file declarative spec.
- v2 bridge rewrite (`ntv3/bridge/`) — depends on v2 SDK; supersedes the in-progress v1 bridge hardening from AUD-019.
- v2 manager rewrite (`ntv3/manager/`) — depends on v2 bridge; the LD-26 "one-router-at-a-time port" only fires post-B if C is committed.
- `LegacyStrategyAdapter` (LD-15) — transition machinery for the 10-strategy v1→v2 native migration; meaningless without C.
- 10 native strategy migrations (LD-13, LD-14) — each strategy rewritten to 2-file `strategy.yaml` + `signal.py` spec.
- Full `ntv3` CLI primary-surface mandate (LD-25 full) — B+.1 covers the operator verbs needed for stability; the "CLI as the only surface" mandate is C-only.
- Hard sunset of v1 stack at Month 6 (LD-15) — would only schedule once C is committed.

**C-revisit triggers (from `08_phase_b_endpoint_analysis.md §7`):**

| Trigger | Threshold |
| --- | --- |
| Strategy addition velocity | ≥10 new strategies/year for 2 consecutive years |
| Operator team grows | ≥2 dedicated operators (CLI-primary surface matters for parallel work) |
| v1 stack accumulates new tech debt | B+.2 composed-service helpers start needing breaking changes |
| Strategy class LoC reduction strategically valuable | E.g., external contribution model where <100-LoC strategies are a published API |
| Mixin shim retirement window opens | If the team wants to retire `OrderLifecycleMixin/PositionMetadataMixin/SLGateMixin/DailyPnLKillMixin` re-exports entirely AND simplify composed-service helpers, C is the natural next step |

If none fire within 2-3 years of B+ done, Phase C is probably never needed. Per `08_phase_b_endpoint_analysis.md §5`: *"A → B → B+ is the highest plan-wide score-per-dev-day"*.

**DROPPED from §9 of plan audit:**

- IMP-6 (C-1 reword) — Phase C only; no longer relevant.
- IMP-8 (A.10-A.13 samples) — partially still relevant: the migration-diff (A.10) and parity-test-output (A.11) samples should be authored as part of B.2 LD-22 work; the system-health (A.13) sample becomes part of B+.1 `ntv3 status` deliverable. The 1-day soak digest (A.12) is covered by IMP-10. Reshaping IMP-8 into existing items; no separate TODO item.

---

*Items use refs to `AUD-###` (verified-audit finding), `LD-##` (locked decision in plan), `IMP-#` (plan-audit improvement), `LD-B+#` (B+ phase decisions added by `08_phase_b_endpoint_analysis.md §6`). Verification annexes resolve relative to `NT-V3/docs/`.*
