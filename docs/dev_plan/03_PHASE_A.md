# Phase A — Stabilise Foundations  [SIGNED OFF / v0.A]

> Per-phase split of the canonical plan. Status SoT: `00_INDEX.md`. Governed by `CLAUDE.md` §1/§5/§6.

## Execution header
- **Status:** DONE — Phase A engineering signed off, tag `v0.A` cut. This file is the reference spec + acceptance record. Do not re-open without a new signed decision.
- **Residual carried into the active queue:** RC-006 (data-updater host-dir provisioning, `setup-host-dirs.sh`) is the working-tree completion of A's W1.T2/FM-14 — tracked in `02_PRE_B_P0_RUNTIME_GATES.md`. A4.T3 `op_id UNIQUE` on `nui_commands` relates to F-003 (idempotent commands) in `09_PHASE_F.md`.
- **Locked decisions:** LD-5…LD-8, LD-17…LD-20 (+ cross-cutting LD-1…LD-4, LD-29…LD-44). Carried below.
- **Why retained:** the Phase A spec defines the gates (CI gates LD-18, single-writer LD-6, Alembic ledger LD-17, sidecar LD-8) that later phases build on; needed for full context per "lose no context."

---

## Carried verbatim from canonical master — Phase A LD ledger (§3.2) + Phase A spec (§4, all sub-phases + acceptance)

### 3.2 Phase A — Stabilise foundations (LD-5 … LD-8, LD-17 … LD-20)

- **LD-5 (Manager carve depth):** 6 APIRouter modules in same process (`nui/manager/routers/{auth,strategies,trades,admin,sse,system}.py`). ~5 dev-days.
- **LD-6 (Single-writer enforcement):** Bridge-primary + lint-enforced exception allowlist. Documented exceptions tagged `# OK: writer:<reason>`; CI lint fails if undocumented writers added. ~7 dev-days.
- **LD-7 (Telegram-relay metadata gap):** Drop `_load_strategy_yaml` entirely; read from PG `metadata` table same as manager. ~1 dev-day + tests.
- **LD-8 (Sidecar timing):** Ship shared-instrument-provider sidecar in Phase A.4 polish (eliminates the `-1003` storm before Phase B). ~3 dev-days.
- **LD-17 (Migration tool):** Alembic + `schema_migrations` ledger + boot-time freshness gate. Migration files in Python.
- **LD-18 (CI gates — all mandatory):** (a) `forbid_unknown_fields` coverage, (b) strategy_id 5-source agreement, (c) GATE_REGISTRY uniformity, (d) Mixin MRO + signature snapshot. All four block merge.
- **LD-19 (Orphan deletion order):** Same PR, docs updated first (commit 1), then code deleted (commit 2). Git blame shows intent before deletion.
- **LD-20 (V2 dashboard sunset):** Delete in Phase A.4 polish (~1 dev-day; -6,290 LoC + 4.3 MB image).

**Rationale.** LD-5–LD-8 are the four "anti-scatter" investments in Phase A. LD-17 closes FM-12. LD-18's four gates are the regression net for FM-01, FM-03, FM-04, FM-08+FM-11. LD-19 enforces "doc-before-code" so git history reads correctly. LD-20 removes the largest single dead-code mass after the orphan tree.



<!-- ───────── carried section ───────── -->

## 4. Phase A — Stabilise foundations (~7.5 dev weeks @ 100% FTE; ~10–12 calendar weeks @ shared FTE per LD-1)

**Phase A invariant.** Every PR is independently shippable and reversible (`06_comparison_matrix.md §3 Cost/benefit Option A`). The live fleet keeps trading throughout. The four CI gates in LD-18 flip from "off" → "warn" → "block-merge" as their backfill-sweeps complete.

**Phase A entry tag:** `v0.A.0` (cut on day 0).
**Phase A exit tag:** `v0.A` (cut at LD-40 Phase A done acceptance).

### 4.1 Week 1 — Stop the bleeding (the 3 currently-firing P0s per LD-43)

These 3 items are time-locked to Week 1. They are the predicate for everything below: Phase A.1 cannot begin until LD-43's three items are merged.

**Per IMP-1, Week 1 contains LD-43 only.**

> Footnote (IMP-1, `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §9`): *"Week 1 capacity = 3 dev-days; LD-43 = 2.5 dev-days; LD-36 sweep parallelizable across Weeks 2-3 alongside A1.T4/T5/T6."*

LD-43's three P0s remain time-locked to Week 1. The LD-36 retroactive sweep moves into Phase A.1 (Weeks 2-3): MRO + gate-uniformity retrofit via A1.T6 (§4.2.3) and the cross-fleet `forbid_unknown_fields` sweep via A1.T7 (§4.2.4).

#### 4.1.1 W1.T1 — AUD-035 `forbid_unknown_fields=True` (1 dev-day)

- **Files touched:** Every `class FooConfig(NautilusConfig, ...)` site across `Nautilus_Strategies/strategies/S{1,2,3,4,5,6,7,8,11}/.../core/config.py` (8 strategy subclasses; 2 internal Config subclasses in `strategies/shared/`). Plus `tests/test_yaml_typo_loud_fail.py` (new file).
- **Sweep step (LD-36 — deferred to W2-3 per IMP-1):** Run `python -m strategies.shared.validate_yamls --strict` across every live YAML on the dev host **before** flipping the flag in any one Config subclass. Fix uncovered typos in the same PR.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:365-370` (AUD-035 CRITICAL VERIFIED — "single highest-leverage fix in the audit"); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:29-32`.
- **Acceptance assertion:** A misspelled YAML key (`g1_enable: true` for `g1_enabled`) under `strategy:` raises at strategy boot with a message naming the offending key. `tests/test_yaml_typo_loud_fail.py` parametrizes this across all 10 live strategies. Live boot of all 10 containers post-flag must succeed with no typo-induced regression.
- **Rollback note (LD-31):** If a previously-silently-dropped typo creates a real behaviour change on flag flip, revert that single Config class's flag, ticket the underlying typo, redeploy. Per-PR rollback granularity.
- **Doc update (LD-37):** `STRATEGY_ARCHITECTURE.md` "Config Validation" section in same PR; `GATE_REGISTRY.md:14-15` "silent-drop acknowledgement" replaced with "loud-fail enforced".

#### 4.1.2 W1.T2 — AUD-037 setup-host-dirs autodiscovery + chown (0.5 dev-day)

- **Files touched:** `scripts/setup-host-dirs.sh` (rewrite lines 68-71 to glob `strategies.d/*.yml`, mirroring `start.sh:60-63`); `tests/test_log_dirs_match_strategies.py` (new).
- **One-shot backfill:** `sudo chown -R "$MGR_UID:$MGR_GID" logs/s{2,3,4,5,7,8}*` to remediate the 6 currently-`root:root` dirs (FM-05 firing now; `00_journey_today.md §1.1` step d).
- **2026-06-08 follow-up (FM-14 live recurrence):** `nt-v3-binance-data-updater` hit 1,283 Docker restarts because `/app/logs` was bind-mounted from `logs/binance-data-updater`, owned by UID 65534, while the container runs as UID 1000 with `read_only: true`. `_log()` uses `tee`; `tee` failed with `Permission denied`, and `set -euo pipefail` turned the logging failure into process exit code 1. W1.T2 scope therefore includes explicit platform-service log dirs that are not discoverable from `strategies.d/*.yml`: add `_create_owned ./logs/binance-data-updater "$MGR_UID" "$MGR_GID" 755` to `scripts/setup-host-dirs.sh`, add `tests/test_setup_host_dirs.py`, and document the ownership contract in `docs/sys_docs/ARCHITECTURE.md` marketdata bootstrap section.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:377-381` (AUD-037 CRITICAL VERIFIED MANIFESTS NOW; `logs/s2-zvwap-strategy/` empty after 4 days); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:34-37`.
- **Acceptance assertion:** `stat -c '%U:%G' logs/*` shows `$MGR_UID:$MGR_GID` for every overlay alias and for explicit UID-1000 platform log dirs such as `logs/binance-data-updater`. `tests/test_log_dirs_match_strategies.py` fails if the YAML set diverges from the on-disk dir set. `tests/test_setup_host_dirs.py` fails if the updater log dir drops out of host-dir provisioning. After 60s of strategy uptime, every overlay alias has a non-empty `strategy.log`; after updater restart, `docker inspect nt-v3-binance-data-updater` must show `Restarting=false` and `Health.Status=healthy`.
- **Rollback note (LD-31):** If the new glob discovers a stray `_TEMPLATE.yml.example` and mis-creates a directory, the one-line revert restores the hardcoded 4-tuple; the chown backfill is idempotent.
- **Doc update (LD-37):** `DEPLOYMENT.md` "Host setup" section in same PR.

#### 4.1.3 W1.T3 — AUD-009 telegram-relay metadata reroute (1 dev-day, LD-7)

- **Files touched:** `ops/telegram-relay/queries.py:547-575` (delete `_load_strategy_yaml` + `_flatten_strategy_yaml_config`, ~120 LoC removed); `ops/telegram-relay/commands.py:240` (route `/strategy_config <sid>` through manager's `/api/v1/strategies/{sid}/metadata`); `tests/test_telegram_strategy_config_nonsparse.py` (new). Backfill 7 metadata keys (`account`, `dry_run`, `initial_equity`, `max_long_trades`, `max_short_trades`, `timeframe`, `venue`) for the 9 strategies that today have a 1-row sparse `metadata` per AUD-050.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:223-227` (AUD-009 PARTIALLY-VERIFIED HIGH MANIFESTS NOW; CONFIG_DIR not mounted); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:39-42`. Per LD-7, the explicit user decision is "drop `_load_strategy_yaml` entirely" — the rewrite path, not the simpler mount path.
- **Acceptance assertion:** `/strategy_config s2_zvwap_strategy` (and 8 other strategies) returns 7-key metadata (not 1). `tests/test_telegram_strategy_config_nonsparse.py` parametrized over all 10 strategies asserts `len(reply) >= 7`. AUD-050 PG asymmetry resolved (live `psql` query returns 7 rows per strategy).
- **Rollback note (LD-31):** Per-PR git revert restores the YAML reparse path; the seed migration for the 9 strategies is idempotent and survives.
- **Doc update (LD-37):** `sys_docs/NUI_INTEGRATION_MAP.md` "Telegram relay metadata" section in same PR.

**Week 1 checkpoint @ end of week 1:** 3 firing-now incidents (FM-01 silent drift, FM-05 log loss, FM-09 telegram sparse) resolved live. AUD-051 health divergence indirectly addressed via the strategy_id collapse coming in A.1. **At the close of Week 1, AUD-035 / AUD-037 / AUD-009 are SHIPPED but the rest of LD-18's CI gates are still off.** (Per IMP-1, the LD-36 retroactive sweep across all 10 strategies is sequenced into Weeks 2-3, not Week 1.)

### 4.2 Phase A.1 (weeks 2-3) — Day-1 sweep + foundational gates (LD-18, LD-36)

Total ~8.5 dev-days, ~2 calendar weeks at shared FTE. Phase A.1 introduces the four CI gates from LD-18, enforces them retroactively per LD-36, and budgets the KPI instrumentation per IMP-3.

#### 4.2.1 A1.T4 — AUD-040 strategy_id 5-source agreement gate (LD-18 (b); 1 dev-day)

- **Files touched:** `tests/test_w_strategy_id_agreement.py` (new — iterates `strategies.d/*.yml`, extracts `services.*.environment.NAUTILUS_UI_STRATEGY_ID` + `services.*.labels.nautilus.strategy_id`, loads the strategy YAML's `nui.strategy_id`, imports the dataclass to read its `nui_strategy_id` default, and asserts all 4 match). Optionally drop YAML `nui.strategy_id` key + dataclass `nui_strategy_id` default + init SQL seed and rely on overlay env + PG runtime UPSERT (2 sources, per `06_comparison_matrix.md §1`).
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:391-393` (AUD-040 VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:49-52`.
- **Acceptance assertion:** Test runs in CI; first run is green (audit verified live-PG agreement for all 10 strategies as of 2026-05-20). Any future strategy add or rename that drifts the 5 sources fails this test.
- **Doc update (LD-37):** `STRATEGY_DEPLOYMENT.md` "Strategy ID propagation" section.

#### 4.2.2 A1.T5 — AUD-036 GATE_REGISTRY uniformity gate (LD-18 (c); 1 dev-day)

- **Files touched:** `tests/test_w_gate_registry_uniformity.py` (new); `strategies/S4/.../strategy_config.yaml` (add 2 gates: `g7_volume_sort_enabled`, `gvwap_macro_enabled`); `strategies/S5/.../strategy_config.yaml` (add 4 gates: `g7_volume_sort_enabled`, `gvwap_macro_enabled`, `gvwap_dev_enabled`, `gvwap_width_enabled`). Per the verified audit, all added gates default `false` to preserve current behaviour.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:371-375` (AUD-036 PARTIALLY-VERIFIED CRITICAL; S4 also missing `gvwap_macro_enabled`); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:98-101`.
- **Acceptance assertion:** For each `strategies/<Sxx>/.../strategy_config.yaml`, every key in `GATE_REGISTRY.md` is present. `grep -c '_enabled' strategy_config.yaml` returns the same count for every live strategy.
- **Doc update (LD-37):** `GATE_REGISTRY.md` updated to reflect the canonical 16 keys (correction from the audit's prior 17 over-claim, which double-counted `upnl_stream_enabled`).

#### 4.2.3 A1.T6 — AUD-006 + AUD-047 mixin MRO + signature snapshot gate (LD-18 (d); 2 dev-days)

- **Files touched:** `tests/test_mixin_mro_canonical.py` (new — parametrized over all live strategy classes; asserts `(OrderLifecycleMixin, PositionMetadataMixin, SLGateMixin, DailyPnLKillMixin, Strategy)` MRO order); `tests/test_shared_mixin_signatures.py` (new); `tests/snapshots/mixin_signatures.json` (new — snapshot of every public method signature in `strategies/shared/{sl_gate_mixin,position_metadata_mixin,order_lifecycle_mixin,daily_pnl_kill_mixin}.py`); pre-commit hook in `.pre-commit-config.yaml` to fail if snapshot drifts without explicit bump.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:181-185` (AUD-006 PARTIALLY-VERIFIED MED); `AUDIT_NT-V3_2026_05_20_VERIFIED.md:421-423` (AUD-047 VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:108-111`.
- **Acceptance assertion:** Test passes on `main`. A deliberate `_sl_on_btc_bar` rename to `_sl_on_btc_bar_v2` without bumping the snapshot fails CI. (This is the gate that would have caught FM-11's 18h S3 outage at write-time per `02_failure_modes_history.md` line 287.)
- **Sweep step (LD-36, per IMP-1):** Retrofit S1V1/S1V1C/S6/S11 to add `SLGateMixin` + `DailyPnLKillMixin` to their MRO if not already present (the canonical 5-mixin chain is `OrderLifecycleMixin + PositionMetadataMixin + SLGateMixin + DailyPnLKillMixin + Strategy`; current outliers gained `OrderLifecycleMixin` but per `AUDIT_NT-V3_2026_05_20_VERIFIED.md:185` "current gap is now `SLGateMixin` + `DailyPnLKillMixin`"). This sweep runs across Weeks 2-3 in parallel with A1.T4/T5/T6.
- **Doc update (LD-37):** `strategies/shared/MIXIN_ORDER.md:94-99` updated to canonical 4 (was 3) and "Current MRO" column refreshed.

#### 4.2.4 A1.T7 — `forbid_unknown_fields` enforcement gate (LD-18 (a); covered by W1.T1; 0.5 dev-day for the CI gate itself)

W1.T1 ships the coverage; this Phase A.1 task adds the CI gate that asserts every Config subclass has the flag set. Per IMP-1, the cross-fleet sweep that ensures every strategy YAML's keys are known to the dataclass also lands here (it could not fit in Week 1).

- **Files touched:** `tests/test_forbid_unknown_fields_coverage.py` (new).
- **Acceptance assertion:** `find Nautilus_Strategies/strategies -name "config.py" -exec grep -L "forbid_unknown_fields" {} +` returns 0 hits. Test parametrized over each Config subclass asserts `getattr(cls, "__msgspec_config__", {}).get("forbid_unknown_fields") is True` (or the equivalent post-Pydantic-v2 marker once LD-9 lands in Phase B). Combined sweep: all 10 strategies have `test_yaml_typo_loud_fail[s<N>]` green.

#### 4.2.5 A1.T8 — KPI instrumentation (per IMP-3; 3.5 dev-days)

Per `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §6.5 + §9 IMP-3`, the 4 KPI scripts named in LD-38 are budgeted as a Phase A.1 line item. Without them, LD-40 A-4 acceptance ("Median follow-up commits drops below 5") cannot be mechanically measured.

- **Files touched:**
  - `scripts/kpi/kpi_a_followup_commits.sh` (~50 LoC; 0.5 dev-day) — `git log --since=$ADD_COMMIT --grep="fix:" strategies/S<N>/` median over 14 days.
  - `scripts/kpi/kpi_b_fm_firing.py` (~200 LoC; 1.5 dev-days) — presence-test against this week's live logs + commits per `02_failure_modes_history.md` Summary Table A; reads `tests/fm_patterns.yaml`.
  - `scripts/kpi/kpi_c_remediation_ratio.sh` (~80 LoC; 0.5 dev-day) — `fix:` vs `feat:` commit ratio + weekly engineer log column.
  - `scripts/kpi/kpi_d_first_stable_trade.sql` (~100 LoC; 1.0 dev-day) — joins `git log` add commit timestamps against PG `live_trades` rows surviving a 7-day fix-free window.
  - `tests/fm_patterns.yaml` (NEW) — per-FM-family regex (FM-01 through FM-18). Authoring effort included in `kpi_b` budget above.
- **Acceptance assertion:** All 4 scripts run successfully against current week's data; KPI-A returns 13 (today's baseline); KPI-B returns 10 of 17; KPI-C returns ~33%; KPI-D returns "4–7 days" against the last 30 days of adds.

**Phase A.1 checkpoint @ end of week 3:**
- 4 of 4 CI gates per LD-18 are **shipped and green retroactively** on `main`.
- All 10 live strategies have been swept-into-compliance per LD-36 (no outstanding MRO drift; no missing gate fields in S4 or S5; no `forbid_unknown_fields` gap; no strategy_id 5-source drift).
- KPI instrumentation live; weekly digest now data-driven.
- Live-fleet behavior unchanged: no PnL deviation > 1σ from prior 30-day window.

### 4.3 Phase A.2 (weeks 4-5) — Orphan deletion + DSN consolidation + Alembic (LD-17, LD-19)

Total ~7 dev-days, ~2 calendar weeks at shared FTE.

#### 4.3.1 A2.T1 — AUD-001 + AUD-NEW-A orphan tree deletion (1 dev-day, LD-19)

**Per LD-19, this lands as TWO commits in the SAME PR. The doc-update commit must precede the code-deletion commit so git blame reads `intent → execution`.**

- **PR commit 1 (docs first):** Update `docs/sys_docs/ARCHITECTURE.md:141-145` (remove `strategy_actor/` from the tree diagram), `docs/STRATEGY_DEPLOYMENT.md:58` and `:92-93` (remove "must agree with orphan" copy), `docs/SDK_INTEGRATION.md:658` (point at canonical strategies-repo path).
- **PR commit 2 (code deletion):** `rm -rf /home/neelesh/NT-V3/strategy_actor/` (11,330 LoC, 25 .py files). `nui/manager/manager.py:91-100` collapses from the 2-tier `try/except` to a single canonical `from strategies.shared.symbol_normalization import normalize_logical_symbol` with one guarded ImportError handler falling to `_fallback_normalize_logical_symbol` + a `log.warning(...)` line. Move `tests/test_nui_bridge_race_guard.py` to `Nautilus_Strategies/strategies/shared/tests/`. Add `tests/test_no_orphan_imports.py` (asserts `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` returns 0).
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:114-146` (AUD-001 VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_VERIFIED.md:187-207` (AUD-NEW-A VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:44-47`; `01_complexity_inventory.md L4-09`.
- **Acceptance assertion:** `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` returns 0 hits. `du -sh /home/neelesh/NT-V3/strategy_actor` returns "No such file or directory". Manager UI symbol normalization still renders correctly (Playwright smoke).
- **Rollback note:** Single PR revert restores the orphan tree AND the 4 doc cites. The git history records "doc updated first, then code deleted" — intent is provable.

#### 4.3.2 A2.T2 — AUD-025 canonical DSN resolver (2 dev-days)

- **Files touched:** `nui/sdk/dsn.py` (new — `resolve_dsn(kind: Literal["strategy","trading_ops","marketdata"]) -> str` raises `RuntimeError` on empty/missing); ~21 caller migrations across `nui/manager/{db,upnl_stream,pg_endpoints,pg_trades}.py`, `nui/sdk/{pg_healer,pg_trade_writer}.py`, `ops/telegram-relay/{queries,commands_writer,pg_live_trades}.py`, `ops/health-monitor/health_monitor.py`, `strategies/shared/{universe_discovery,circuit_breaker}.py`, S1/S6/S7/S11 local `_read_pg_dsn()` instances. Per LD-31, exceptions are documented inline with `# OK: writer:<reason>` comments (e.g. a test fixture that mocks PG); CI lint asserts no new bare resolver is added without that comment.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:315-319` (AUD-025 VERIFIED HIGH — ≥22 resolvers, audit underclaimed by ~9); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:63-66`; `01_complexity_inventory.md L2-01`.
- **Acceptance assertion:** `grep -rn "POSTGRES_DSN_FILE\|TRADING_OPS_DSN_FILE\|pg_strategy_dsn" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` shows uses confined to `dsn.py` + tests. `resolve_dsn` raises on empty (verified by unit test). The S3 18h crash class (`feedback_pg_dsn_resolution.md`) cannot recur.
- **Doc update (LD-37):** `sys_docs/ARCHITECTURE.md` "DSN resolution" section + `DEPLOYMENT.md` "Secrets" section, same PR.

#### 4.3.3 A2.T3 — AUD-021 + AUD-023 Alembic + ledger (LD-17; 3 dev-days)

- **Files touched:** `postgres/init/00a_schema_migrations.sql` (new — creates `schema_migrations(filename TEXT PK, applied_ts TIMESTAMPTZ, checksum TEXT)`); every existing init file gets an appended `INSERT INTO schema_migrations(filename, checksum) VALUES ('NN_*.sql', md5(file_contents)) ON CONFLICT DO NOTHING`; `scripts/init-db.sh` flipped to `-v ON_ERROR_STOP=1` and `||{}` swallow blocks removed; `alembic/` (new directory; baseline `001_baseline.py` matches current schema state); `tests/test_pg_indexes_present.py` (new — boot-time freshness gate per LD-17); `nui/manager/db.py` (boot-time `assert_alembic_at_head()` check that refuses to serve if Alembic head ≠ DB head).
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:291-307` (AUD-021 + AUD-023 PARTIALLY-VERIFIED HIGH; ledger absent; init=33 not 36); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:162-165`; `01_complexity_inventory.md L2-04, L2-05`. Note the audit's AUD-020 was REFUTED; we do NOT have an "apply migration 36" task in A.2 because the index is already present in production per `AUDIT_NT-V3_2026_05_20_VERIFIED.md:279-289`.
- **Acceptance assertion:** Fresh PG bootstrap from a clean volume produces a `schema_migrations` row per init file with matching checksum. A deliberately broken migration (`INSERT INTO nonexistent_table ...`) causes `docker compose up postgres` to exit non-zero. `alembic current` matches the expected head. `ARCHITECTURE.md:694` "28 init scripts" updated to dynamic count (live: 33).
- **Doc update (LD-37):** `sys_docs/ARCHITECTURE.md` "PG schema management" section + `BUILD_PROCESS.md` migration section.

**Phase A.2 checkpoint @ end of week 5:** Orphan tree gone (-11,330 LoC); one canonical DSN resolver in `nui/sdk/dsn.py`; Alembic ledger live; deliberately-broken migrations fail loudly. Sources-must-agree count drops 15 → ~12.

### 4.4 Phase A.3 (weeks 6-8) — Manager carve + single-writer + dead code (LD-5, LD-6)

Total ~13 dev-days, ~3 calendar weeks at shared FTE. Tightest stretch of Phase A.

#### 4.4.1 A3.T1 — AUD-002 manager carve into 6 APIRouter modules (LD-5; 5 dev-days)

- **Files touched:** `nui/manager/routers/__init__.py` (new); `nui/manager/routers/auth.py` (new, ≤30 endpoints), `routers/strategies.py`, `routers/trades.py`, `routers/admin.py`, `routers/sse.py`, `routers/system.py` (each new, all ≤30 endpoints). `nui/manager/manager.py` shrinks from 5,327 LoC to ≤800 LoC of lifespan + SSE wiring + `app.include_router()` calls. Module-scope globals (`_sse_queues`, `_sse_metrics`, `_pg_conn`, `_redis_revoke`) re-exported from `manager.py` until all routes are moved (per `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:75` risk mitigation).
- **Sequence:** One PR per router, sequenced (auth → admin → sse → system → strategies → trades). Trades last because it touches the bridge contract that A.3 T2 also refactors.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:148-160` (AUD-002 VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:73-76`; `01_complexity_inventory.md L1-01`.
- **Acceptance assertion:** `wc -l nui/manager/manager.py` ≤ 800. `grep -c "APIRouter" nui/manager/routers/*.py` = 6. Endpoint count per file ≤ 30. Public + admin endpoint smoke tests still pass (`tests/test_manager_smoke.py`). Playwright auto-screenshot verification of v3 dashboard per `~/.claude/skills/ui-designer/assets/playwright-verification.md`.
- **Rollback note:** Per-router revert. If carving `routers/strategies.py` breaks the SSE event handler that lives in `manager.py`, revert that one router; the previous 5 stay shipped.

#### 4.4.2 A3.T2 — AUD-019 + AUD-024 single-writer enforcement (LD-6; 5 dev-days)

- **Files touched:** All `INSERT INTO live_trades`/`UPDATE live_trades`/`DELETE FROM live_trades`/`INSERT INTO order_events`/`INSERT INTO metadata` writes outside `strategies/shared/nui_bridge_actor.py` get migrated to a `nui_commands` queue entry, with the bridge dequeuing and writing. The 3 `manager.py` UPDATE/DELETE sites on `live_trades` (`:1649, :5271, :5308`), the SDK `PgTradeWriter` (`nui/sdk/pg_trade_writer.py`), the `pg_healer.py` (consolidated into the bridge cycle), and the 12 metadata writers all become `nui_commands` producers. `tests/test_single_writer_live_trades.py` adds a CI grep gate: `grep -rn "INSERT INTO live_trades\|UPDATE live_trades\|DELETE FROM live_trades" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` must return hits only inside `strategies/shared/nui_bridge_actor.py` OR be tagged with `# OK: writer:<reason>` (per LD-6).
- **Mandatory 24h soak after deploy.** Run on the demo Binance environment (LD-42) first; if fill-latency p95 holds within 1σ of baseline, promote to live.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:273-277` (AUD-019 PARTIALLY-VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_VERIFIED.md:309-313` (AUD-024 PARTIALLY-VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:68-71`; `01_complexity_inventory.md L1-06, L2-02`. LD-29 cancel rule: if soak shows latency regression >1σ, defer A3.T2 to Phase B; the carve in A3.T1 and the signature tests in A1.T6 stay shipped.
- **Acceptance assertion:** Grep test returns no untagged writers outside the bridge. Live PG dual-write soak shows zero divergence over 24h. Fill-latency p95 unchanged. `tests/test_w_single_writer_audit.py` re-runs nightly.
- **Doc update (LD-37):** `sys_docs/ARCHITECTURE.md:550` "manager never writes" line corrected to "bridge is sole writer; all other producers go via `nui_commands`."

#### 4.4.3 A3.T3 — AUD-048 silent ImportError lint sweep (1 dev-day)

- **Files touched:** Custom ruff rule (`tools/ruff_rules/nt001_no_silent_import_error.py`); sweep across 76 sites (orphan delete in A.2 already removed 17+ in `manager.py`). Surviving necessary `except ImportError` handlers tagged `# OK: import-tolerance:<reason>` per LD-6's "documented exceptions" pattern.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:425-427` (AUD-048 VERIFIED MED); `01_complexity_inventory.md L1-05, L4-06`.
- **Acceptance assertion:** `grep -c "except ImportError" $(find . -name "*.py" -not -path "*/nautilus_core/*" -not -path "*/__pycache__/*" -not -path "*/tests/*")` ≤ 5 documented sites with `# OK:` annotations.

#### 4.4.4 A3.T4 — AUD-007 dead `pg_notify('force_exit')` handler removal + ARCHITECTURE.md §3.2 rewrite (1 dev-day)

> **DRIFT CORRECTION 2026-06-16 (forensics: `docs/sys_docs/_forensics/2026-06-16/FINDING_force_exit_bridge_silent_noop_drift.md`).** A3.T4's "delete the dead `force_exit` handler" never executed on the **consumer** side: the producer grep gate below passed, but `LISTEN force_exit` (`:1044`,`:1080`), the `_handle_pg_command` `force_exit` branch (`:1137-1143`), and the N-22 fallback claim (`:4706`) all remained live in the bridge — and they are **not dead**: the later N-22 fallback poll keeps them reachable. The bridge cannot submit orders, so a `force_exit` it claimed was ACK'd as **`success=True` with no order submitted** (silent no-op). F-003's R1 audit blessed this routing as "safe (CAS = exactly-once)" — verifying the wrong invariant. **Fixed 2026-06-16 (CANONICAL — bridge EXECUTES, supersedes same-day interim "bridge refuses"):** `LISTEN force_exit` removed (dead); but rather than delete the bridge force_exit path, it is WIRED to execute — `_handle_pg_command('force_exit')` resolves the strategy via `cache.strategy()` and calls `_handle_force_exit_command()` synchronously on the node loop, marking the row done/failed from the result. SDK excludes force_exit from its claim (bridge-exclusive); `LISTEN nui_cmd_pending` added for fast wake; dead msgbus ACK path rejects. This satisfies A3.T4's de-fragmentation intent (FM-10) the RIGHT way: the bridge (in-process, loop-safe, lifecycle-coupled) is the single executor, not the fragile SDK daemon thread. See forensics + `09_PHASE_F.md` F-003.

- **Files touched:** Delete the `LISTEN force_exit` branch from `strategies/shared/nui_bridge_actor.py:1112-1143` (~60 LoC of dead code); rewrite `docs/sys_docs/ARCHITECTURE.md:220-245` §3.2 to reflect the actual SDK PG-polling flow (the documented `pg_notify("manager_command", …)` → `_on_manager_command` path does not exist in code — D-6 in `AUDIT_NT-V3_2026_05_20_VERIFIED.md:90`). Per LD-37, doc update lands in the same PR.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:211-215` (AUD-007 VERIFIED CRITICAL); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:83-86`; `01_complexity_inventory.md L1-04`. Also updates user-memory `reference_nui_command_flow_architecture.md`.
- **Acceptance assertion:** `grep -rn "pg_notify('force_exit')" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` returns 0. `grep -rn "_on_manager_command" /home/neelesh/NT-V3 --include="*.py"` returns 0 (was always 0; now the doc agrees). **ADDED 2026-06-16:** the bridge fallback claim (`_poll_pending_nui_commands`) must NOT include `force_exit`, and `_handle_pg_command` must raise (never ACK) on `force_exit` — pinned by `strategies/shared/tests/test_force_exit_bridge_refusal.py`.

**Phase A.3 checkpoint @ end of week 8:**
- `nui/manager/manager.py` ≤ 800 LoC; 6 routers in place.
- Bridge is sole writer of `live_trades`/`order_events`/`metadata` (LD-6 lint enforced; 24h soak validated).
- Dead `pg_notify('force_exit')` handler removed; ARCHITECTURE.md §3.2 corrected.
- Silent ImportError sites down from 76 → ≤5 (documented).

### 4.5 Phase A.4 (weeks 9-10) — Polish: sidecar + V2 dashboard + dead handlers + supervisor wrapper (LD-8, LD-20, IMP-4)

Total ~7 dev-days, ~2 calendar weeks at shared FTE (parallelisable items).

#### 4.5.1 A4.T1 — AUD-003 V2 dashboard deletion (LD-20; 1 dev-day)

- **Files touched:** `nui/manager/ui_assets.py` (delete `_get_dashboard_html_v2` — ~6,290 LoC); `nui/manager/manager.py:2852-2857` (delete `/v2` route); `nui/manager/static/vendor/` (delete entire directory; 4.3 MB of vendored Babel/React); `CHANGELOG.md` records the rollback SHA "V2 dashboard rollback (deprecated)".
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:162-167` (AUD-003 VERIFIED HIGH); `01_complexity_inventory.md L1-02`.
- **Acceptance assertion:** `ui_assets.py` ≤ 430 LoC; `manager.py` has no `/v2` route or V2 import; `du -sh nui/manager/static/vendor/` returns "No such file or directory"; manager Docker image rebuilds smaller by ~4.3 MB.

#### 4.5.2 A4.T2 — AUD-046 shared instrument-provider sidecar (LD-8; 3 dev-days)

- **Files touched:** `docker-compose.yml` adds `nt-v3-instrument-provider` service; `ops/instrument-provider/{Dockerfile,server.py,client.py}` (new); strategy runner `strategies/run.py` swaps `InstrumentProviderConfig(load_all=True)` for `load_ids=[<universe>]` against the sidecar's published cache; loose-coupled fallback to direct Binance when sidecar down, with a `log.warning(...)` and `prometheus_counter.inc()`.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:417-419` (AUD-046 VERIFIED HIGH MANIFESTS NOW — s4-ralli-v1, s1-vd-v12-bidir zombies); `01_complexity_inventory.md L4-04`. Per LD-8, this lands in A.4 (not A.1) to eliminate the -1003 storm before Phase B begins.
- **Acceptance assertion:** Across all 10 strategies in any 24h window, total Binance `/exchangeInfo` requests ≤ 24 (was 10+ per restart). `nt-v3-s4-ralli-v1` exits zombie state. `docker logs nt-v3-s4-ralli-v1 --since 1h | grep -c -1003` < 5.
- **Cross-cutting note (IMP-2):** Sidecar adds new in-cluster network surface; per §11 RX-1 (security), the sidecar requires TLS + mutual cert auth (per-container cert provisioned by manager); add ~0.5 dev-day to T2.

#### 4.5.3 A4.T3 — AUD-049 `op_id UNIQUE` on `nui_commands` (1 dev-day)

- **Files touched:** Alembic migration `002_nui_commands_op_id_unique.py` (adds `op_id TEXT` column + partial unique index `WHERE status IN ('pending','processing')`); both writers (`manager.py:2275, 2656` and `ops/telegram-relay/commands_writer.py:109`) compute `op_id = sha256(strategy_id + command + sorted_payload_json + floor(ts/window))` with a 5-second window.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:429-431` (AUD-049 VERIFIED MED); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:93-96`; `01_complexity_inventory.md L2-09`.
- **Acceptance assertion:** Test scenario "operator double-clicks force_exit within 5s" results in 1 row in `nui_commands`, 1 SDK callback firing.

#### 4.5.4 A4.T4 — AUD-038 overlay-glob helper extraction (0.5 dev-day)

- **Files touched:** `scripts/lib/_overlay_args.sh::collect_overlay_args()` (new helper); `start.sh:60-63`, `stop.sh:13`, `restore.sh:54`, `emergency-restart.sh:39`, `preflight.sh:99-101` all replaced with `source scripts/lib/_overlay_args.sh; collect_overlay_args [--include-examples|--exclude-examples]`.
- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:383-385` (AUD-038 VERIFIED HIGH); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:103-106`.

#### 4.5.5 A4.T5 — AUD-008 strategy-keyed lifecycle endpoints (0.5 dev-day for the API; manager carve A3.T1 already did the route extraction)

Defer the bulk of the lifecycle-endpoint work to Phase B's CLI build (LD-12) where the `ntv3 strategy {restart,pause,resume,logs}` verbs flow into a new strategy-keyed API — those verbs ship in Phase B+ via LD-B+1. In A.4, only the V3 JSX client gets a thin shim that maps strategy aliases → docker container names internally, keeping the docker-passthrough endpoints behind a feature flag for one release.

- **Citation:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md:218-221` (AUD-008 PARTIALLY-VERIFIED CRITICAL — endpoint count revised 9→5); `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md:88-91`.

#### 4.5.6 A4.T6 — RX-6 in-container supervisor wrapper (IMP-4; 1 dev-day)

Per `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §6.4 + §9 IMP-4`, today's strategy containers restart `Strategy.on_start` internally; `docker inspect RestartCount=0` lies (per `00_journey_today.md §1 NB`). Visibility gap on current fleet.

- **Files touched:** `strategies/run.py` wraps `Strategy.on_start` to: (a) increment `strategy_internal_restarts_total{strategy=<alias>}` Prometheus counter on every internal restart; (b) exit container after 3 failures in 60s window so `docker inspect RestartCount` reflects truth. `ops/health-monitor/health_monitor.py` queries the counter and alerts if > 0 in any 1h window.
- **Citation:** `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §6.4` (RX-6 risk); `00_journey_today.md §1 NB` (firing behavior).
- **Acceptance assertion:** Deliberate `Strategy.on_start` crash on a demo strategy: container exits within 60s of 3rd retry; Prometheus counter is non-zero; health monitor alert fires.

#### 4.5.7 A4.T7 — `OPS_RUNBOOK_v2.md` authoring (IMP-2 concern (d) per §10.6.4; 1 dev-day)

Per §10.6.4, on-call rotation needs a runbook v2 mapping the new failure modes introduced by A.4's sidecar (A4.T2), `nui_commands` idempotency (A4.T3), and supervisor wrapper (A4.T6) — plus forward-looking entries for Phase B's `ntv3` CLI auth — to concrete triage steps.

- **Files touched:** `docs/OPS_RUNBOOK_v2.md` (new — one page per new component per §10.6.4; ~30 pages total); cross-links added to `docs/STRATEGY_AUTHORING_GUIDE.md` and `docs/OPERATOR_GUIDE.md` v1 (Phase A versions per LD-44).
- **Citation:** `COMPLEXITY_REDESIGN_PLAN_AUDIT_2026_05_20.md §6.9` "On-call" + §10.6.4 above.
- **Acceptance assertion:** `docs/OPS_RUNBOOK_v2.md` exists and contains the 5 minimum sections from §10.6.4. Each new alert in §10.6.3 has a matching runbook entry. Operator can answer "what do I do when KPI-A > 5 pages me at 3am?" in ≤30 seconds by `grep`ping the runbook.
- **Doc update (LD-37):** Updates to `STRATEGY_AUTHORING_GUIDE.md` + `OPERATOR_GUIDE.md` v1 in same PR per LD-37.
- **Sequence:** Drafted alongside A4.T2 + A4.T6 implementation; sign-off requirement is "alerts and triage steps agree" — runbook lands in the same PR cluster as the components it documents.

**Phase A.4 checkpoint @ end of week 10:** V2 dashboard + vendored JS gone; shared instrument sidecar eliminating cold-start -1003 storms with TLS + mutual cert auth (per §10.6.2); `nui_commands` idempotent; overlay-glob helper consolidated; dashboard reads strategy-keyed lifecycle (Telegram still backward-compatible); in-container supervisor masking is no longer silent; new Prometheus metrics live (per §10.6.3); `OPS_RUNBOOK_v2.md` shipped (per §10.6.4).

### 4.6 Phase A cancel/pivot gate (week 6 check) — LD-29

**Verifiable assertion (cited verbatim from LD-29):**

> If at week 6, `forbid_unknown_fields` is NOT shipped OR migration tool is NOT applied, STOP and triage.

Concretely:
1. By end of week 6, `tests/test_forbid_unknown_fields_coverage.py` must be green on `main` AND each of the 10 strategy Config subclasses must have `forbid_unknown_fields=True` set AND `tests/test_yaml_typo_loud_fail.py` parametrized across all 10 strategies must be green (per W1.T1 / A1.T7).
2. By end of week 6, `alembic current` against live PG must equal the expected head AND `tests/test_pg_indexes_present.py` must be green AND `init-db.sh` runs with `ON_ERROR_STOP=1` (per A2.T3).

If either assertion fails at week 6, the engineer writes a 1-page triage memo to the user. The user decides: (a) extend Phase A by 2 weeks; (b) keep going on weeks 7–8 polish in parallel with triage; (c) pause Phase A entirely.

### 4.7 Phase A acceptance criteria (sign-off gate per LD-30, LD-40)

**Phase A is "done" when all of the following are true:**

| # | Criterion | Source / measurement |
|---|---|---|
| A-1 | All 4 CI gates from LD-18 green retroactively | `tests/test_yaml_typo_loud_fail.py`, `tests/test_w_strategy_id_agreement.py`, `tests/test_w_gate_registry_uniformity.py`, `tests/test_mixin_mro_canonical.py` + `tests/test_shared_mixin_signatures.py` |
| A-2 | Alembic ledger applied; `001_baseline.py` matches current schema | `alembic current` == expected head; `psql -c "SELECT count(*) FROM schema_migrations"` matches init-file count (33 currently) |
| A-3 | Orphan tree (`strategy_actor/`) deleted; 4 docs updated | `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` = 0; ARCHITECTURE.md/STRATEGY_DEPLOYMENT.md/SDK_INTEGRATION.md updated |
| A-4 | Median follow-up commits drops below 5 on next new-strategy add (measured 2 weeks post-A) | `scripts/kpi/kpi_a_followup_commits.sh` (from A1.T8) returns ≤5 |
| A-5 | V2 dashboard + vendor JS deleted | `ui_assets.py` ≤ 430 LoC; no `/v2` route |
| A-6 | Sidecar live; `/exchangeInfo` total requests ≤ 24/24h | Prometheus query against sidecar metrics |
| A-7 | Manager carved to 6 routers; `manager.py` ≤ 800 LoC | `wc -l` |
| A-8 | Bridge is sole writer; CI grep test green | `tests/test_single_writer_live_trades.py` green for ≥7 days |
| A-9 | Dead `pg_notify('force_exit')` handler gone; ARCHITECTURE.md §3.2 rewritten | grep + doc-stale-section CI gate |
| A-10 | KPI snapshot at A-done captured in weekly digest | `lifecycle_complexity_2026_05_20/digest_<DATE>_phase_A_done.md` |
| A-11 | In-container supervisor wrapper live; counter non-zero on deliberate crash | A4.T6 acceptance test green |

The engineer writes "Phase A Done" summary; user signs off in writing (per LD-30). On sign-off, cut tag `v0.A` per LD-41. Phase B begins at the next sprint boundary.

---

