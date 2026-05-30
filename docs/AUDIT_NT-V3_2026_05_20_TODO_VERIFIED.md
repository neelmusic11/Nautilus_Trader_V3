# NT-V3 + Nautilus_Strategies — Prioritized TODO (Verified)

> **⚠️ SUPERSEDED 2026-05-20 (later same day).** This TODO covered the original A→B→C scope. Phase C is now DEFERRED per `lifecycle_complexity_2026_05_20/08_phase_b_endpoint_analysis.md`. The canonical execution TODO is [`AUDIT_NT-V3_2026_05_20_TODO_A_B_BPLUS.md`](AUDIT_NT-V3_2026_05_20_TODO_A_B_BPLUS.md) covering A → B → B+ only. This file remains as forensic record. Do NOT act on it directly.

**Companion to:** [`AUDIT_NT-V3_2026_05_20_VERIFIED.md`](AUDIT_NT-V3_2026_05_20_VERIFIED.md)
**Predecessor:** [`AUDIT_NT-V3_2026_05_20_TODO.md`](AUDIT_NT-V3_2026_05_20_TODO.md) (28 items; this list is the verification-adjusted successor)
**Date:** 2026-05-20
**Status:** Forensic record. Superseded by `AUDIT_NT-V3_2026_05_20_TODO_A_B_BPLUS.md` later same day after Phase C deferral.

**Phase-3 verification matrix (54 findings):** 40 VERIFIED · 11 PARTIALLY-VERIFIED · 1 DOWNGRADED · 1 REFUTED.

**Total items: 28 (P0=5, P1=15, P2=8).** Each is independently shippable AND reversible.

Tier definitions:
- **P0** — Unblocks safe wiring/deployment (latent production bug or silent-failure mode firing now).
- **P1** — Removes scatter/coupling (canonical resolvers, single-writer, monolith carve).
- **P2** — Polish (doc cleanup, dead-code outside critical path, cosmetic drift).

**Changes vs original TODO:**
- **DROPPED:** "Apply migration 36 (`uniq_live_trades_open`)" — Phase 3 verification (live `\di live_trades*`) shows the index **IS present** with predicate `WHERE (status = 'open'::text)`. Refutes AUD-020; no migration action needed. See [Adversarial annex §AUD-020](audit_2026_05_20/24_adversarial_verification.md#aud-020-a-01).
- **DOWNGRADED:** "Bake canonical symbol_normalization into manager image" demoted P0 → P1 — the AUD-001 1000WHY/1000X miscall claim is not reachable through the fallback's prefix-strip clause (per [Adversarial annex §AUD-001](audit_2026_05_20/24_adversarial_verification.md#aud-001-a-02)); orphan deletion still warranted, but immediate fire is downstream of AUD-NEW-A doc fix.
- **PROMOTED (new):** Three Phase-3-surfaced doc items (AUD-NEW-A / D-6 / D-7) added at P1/P2.
- **REPRIORITIZED P0 cluster (top 3 most-urgent):**
  1. AUD-035 — `forbid_unknown_fields=True` on every `StrategyConfig` (VERIFIED CRITICAL).
  2. AUD-037 — `setup-host-dirs.sh` autodiscovery + chown 6 root:root dirs (VERIFIED CRITICAL, MANIFESTS NOW).
  3. AUD-009 — Mount `telegram-relay /app/configs` AND drop `_load_strategy_yaml` reparse path (PARTIALLY-VERIFIED HIGH, MANIFESTS NOW — A-04 sub-claim live in production).

---

## P0 — Unblock safe wiring / deployment

- [ ] **[P0] Set `forbid_unknown_fields=True` on every `StrategyConfig` subclass (or enforce in `run.py:634`)** (refs: AUD-035)
      Acceptance: A misspelled YAML key (`g1_enable: true` for `g1_enabled`) under `strategy:` raises at strategy boot with a message naming the offending key; `tests/test_yaml_typo_loud_fail.py` parametrizes this for all 8+ strategies.
      Effort: S   Risk: Existing YAMLs may have latent typos that were silently dropped; mitigation = run the validator across all live YAMLs in a dry-run first; fix any uncovered typos before flipping the flag.
      *Verification: VERIFIED CRITICAL — see [Wiring annex §AUD-035](audit_2026_05_20/22_wiring_verification.md#aud-035-nautilusconfigforbid_unknown_fields-missing--silent-yaml-key-drop). Single highest-leverage fix in the audit.*

- [ ] **[P0] Replace `setup-host-dirs.sh` hardcoded 4-tuple with overlay-glob autodiscovery; chown 6 missing dirs** (refs: AUD-037)
      Acceptance: `stat -c '%U:%G' logs/*` shows `neelesh:neelesh` (or configured `$MGR_UID:$MGR_GID`) for every overlay alias; `tests/test_log_dirs_match_strategies.py` fails if the YAML set diverges from the on-disk dir set. Backfill: `sudo chown -R "$MGR_UID:$MGR_GID" logs/s{2,3,4,5,7,8}*`.
      Effort: S   Risk: Wrong chown leaves logs unwritable; mitigation = autodiscovery mirrors `start.sh:60-63`, so semantics match the rest of the start path.
      *Verification: VERIFIED CRITICAL · MANIFESTS NOW — `logs/s2-zvwap-strategy/` empty after 4 days. See [Adversarial annex §AUD-037](audit_2026_05_20/24_adversarial_verification.md#aud-037-a-03), [Wiring annex §AUD-037](audit_2026_05_20/22_wiring_verification.md#aud-037-setup-host-dirssh-hardcodes-4-strategies-611-live-log-dirs-rootroot-w-3--w-9).*

- [ ] **[P0] Mount `${STRATEGIES_DIR}:/app/configs:ro` in telegram-relay OR drop `_load_strategy_yaml` reparse path entirely** (refs: AUD-009/N-C3, AUD-009/A-04)
      Acceptance: Either (a) `docker exec nt-v3-telegram-relay ls /app/configs` returns the live YAML directory AND `/strategy_config <sid>` returns the same fields as the manager UI; OR (b) `_load_strategy_yaml` + `_flatten_strategy_yaml_config` deleted (~120 LoC) and Telegram bot reads strategy metadata via `/api/v1/strategies/{sid}/metadata`. Prefer (b) per AUD-009 long-term direction.
      Effort: S (mount) or M (rewrite)   Risk: Telegram may surface metadata before the strategy has UPSERTed its row; mitigation = relay falls back to a sane "registering…" message instead of `{}`.
      *Verification: PARTIALLY-VERIFIED HIGH · MANIFESTS NOW — 9/10 strategies return 1-key sparse PG metadata; SQLite-vs-PG substrate divergence is REFUTED but the YAML-reparse path is reachable dead-code. See [NUI annex §AUD-009](audit_2026_05_20/21_nui_verification.md#aud-009-n-c3-a-04), [Adversarial annex §AUD-009](audit_2026_05_20/24_adversarial_verification.md#aud-009-a-04).*

- [ ] **[P0] Delete `/home/neelesh/NT-V3/strategy_actor/` recursively + update 4 platform docs in same PR** (refs: AUD-001, AUD-004, AUD-021/C-06, AUD-053, **AUD-NEW-A**)
      Acceptance: `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` returns 0 hits. `manager.py:91-100` collapses to a single direct `from strategies.shared.symbol_normalization import normalize_logical_symbol` with one ImportError handler dropping to `_fallback_normalize_logical_symbol`. `tests/test_nui_bridge_race_guard.py` moved to `Nautilus_Strategies/strategies/shared/tests/`. **AUD-NEW-A: same PR updates ARCHITECTURE.md:141-145 (remove `strategy_actor/` from the tree diagram), STRATEGY_DEPLOYMENT.md:58 and :92 (remove "must agree" with orphan), SDK_INTEGRATION.md:658.**
      Effort: S   Risk: A live caller might exist that the grep misses; mitigation = run unit + integration suites + a Playwright/UI smoke before merging; orphan tree has fan-in 1 by Phase 0 inventory; AUD-NEW-A doc PR removes runbook reasons to recreate it.
      *Verification: VERIFIED CRITICAL — counts corrected (25 files, 10 differ, 12 live-only in NS). 4 docs block safe deletion. See [Complexity annex §AUD-001](audit_2026_05_20/23_complexity_verification.md#aud-001-c-01).*

- [ ] **[P0] Add CI test `tests/test_w_strategy_id_agreement.py`** (refs: AUD-040)
      Acceptance: Test iterates `strategies.d/*.yml`, extracts `services.*.environment.NAUTILUS_UI_STRATEGY_ID` + `services.*.labels.nautilus.strategy_id`, loads the strategy YAML's `nui.strategy_id`, imports the dataclass to read its `nui_strategy_id` default, and asserts all 4 match. Fails any mismatch with the offending source identified.
      Effort: S   Risk: Test may surface existing drift the audit didn't spot; mitigation = audit verified live-PG agreement for all 10 strategies, so the first run should be green.
      *Verification: VERIFIED HIGH — 5-source agreement holds for all 10 live strategies but is enforced only by operator vigilance. See [Wiring annex §AUD-040](audit_2026_05_20/22_wiring_verification.md#aud-040-strategy_id-5-place-agreement-is-manual-convention-zero-tests-w-6--w-8).*

---

## P1 — Remove scatter / coupling

- [ ] **[P1] Bake canonical symbol_normalization into the manager image (or add WARNING log on fallback)** (refs: AUD-001/N-H1, AUD-048)
      Acceptance: `docker exec nt-v3-manager python -c "from nui.sdk.symbol_normalization import normalize_logical_symbol; print(normalize_logical_symbol('1000PEPEUSDT'))"` returns the canonical strategy-side answer for every `1000X` prefix. When the legacy fallback path fires anywhere in the codebase, a `WARNING` log line `fell back to _fallback_normalize_logical_symbol for value=…` is emitted.
      Effort: S   Risk: Moving the canonical module into the manager image creates a new sync point; mitigation = the strategies-repo module becomes the source of truth and the manager image COPYs it at build time (one Dockerfile line).
      *Verification: VERIFIED — silent fallback IS load-bearing in manager today, but the 1000WHY/1000X miscall is not actually reachable via the prefix-strip clause; demoted from P0 → P1. Subsumed by AUD-001 once the orphan is gone. See [Adversarial annex §AUD-001](audit_2026_05_20/24_adversarial_verification.md#aud-001-a-02).*

- [ ] **[P1] Land canonical `nui/sdk/dsn.py::resolve_dsn(kind)` and delete ≥21 of ≥22 callers** (refs: AUD-025)
      Acceptance: `grep -rn "POSTGRES_DSN_FILE\|TRADING_OPS_DSN_FILE\|pg_strategy_dsn" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` shows uses confined to `dsn.py` + its tests. `resolve_dsn` raises `RuntimeError` on empty/missing DSN (never returns `""`). All sites listed in AUD-025 import from `dsn.py`.
      Effort: M   Risk: Different sites today use different secret preferences (`trading_ops_dsn` vs `pg_strategy_dsn`); mitigation = the `kind` arg encodes the historical preference per site and a back-compat shim documents deprecated alias names.
      *Verification: VERIFIED HIGH — ≥22 resolvers in actual count (audit said 13). See [DB annex §AUD-025](audit_2026_05_20/20_db_verification.md#aud-025).*

- [ ] **[P1] Make bridge the sole `live_trades` writer; demote SDK + manager + healer writes to `nui_commands`** (refs: AUD-019, AUD-024, AUD-022)
      Acceptance: `grep -rn "INSERT INTO live_trades\|UPDATE live_trades\|DELETE FROM live_trades" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` returns hits only inside `strategies/shared/nui_bridge_actor.py`. SDK `PgTradeWriter.log_trade_open/close` and `pg_healer` move into bridge MessageBus handlers. Manager force-close endpoints write to `nui_commands` and the bridge consumes (mirrors existing FORCE_EXIT path at `manager.py:2275`).
      Effort: L   Risk: Loss of the SDK advisory-lock optimization on `(strategy_id, nt_position_id)`; mitigation = bridge already runs `_reconcile_open_pg_against_canonical` every cycle; the `uniq_live_trades_open` partial index IS already present (per Phase-3 verification, originally thought missing) so the at-INSERT race-guard is in place.
      *Verification: PARTIALLY-VERIFIED CRITICAL — bridge citations point at NT-V3 orphan line numbers; substance correct. See [DB annex §AUD-019](audit_2026_05_20/20_db_verification.md#aud-019).*

- [ ] **[P1] Carve `manager.py` into APIRouter sub-modules** (refs: AUD-002)
      Acceptance: `wc -l nui/manager/manager.py` ≤ 800. `nui/manager/routes_{auth,admin,strategies,risk,reports,dashboard}.py` exist; each registers an `APIRouter`; `manager.py` only calls `app.include_router()`. Endpoint count per file ≤30. Existing public + admin endpoint smoke tests still pass.
      Effort: L   Risk: Route ordering / global-state references (`_sse_queues`, `_pg_conn`, `_redis_revoke`) bleed across modules; mitigation = single-PR per router with shared globals re-exported from `manager.py` until all routes are moved.
      *Verification: VERIFIED CRITICAL — 5,327 LoC, 118 routes, 144 functions reproduced exactly. See [Complexity annex §AUD-002](audit_2026_05_20/23_complexity_verification.md#aud-002-c-03).*

- [ ] **[P1] Delete `_get_dashboard_html_v2` + the `/v2` route + `static/vendor/`** (refs: AUD-003)
      Acceptance: `ui_assets.py` ≤ 430 LoC; `manager.py` has no `/v2` route or V2 import. `du -sh nui/manager/static/vendor/` returns 0 (directory removed or empty). CHANGELOG anchors a git SHA for "V2 dashboard rollback (deprecated)".
      Effort: S   Risk: A team somewhere consumes `/v2`; mitigation = grep external runbooks + ops docs first.
      *Verification: VERIFIED HIGH — 6,727 LoC reproduced. See [NUI annex §AUD-003](audit_2026_05_20/21_nui_verification.md#aud-003-n-h3-n-m1).*

- [ ] **[P1] Pick one command socket — make PG LISTEN do force_exit OR delete the LISTEN handler; update ARCHITECTURE.md §3.2** (refs: AUD-007, **D-6**)
      Acceptance: Either (option A — preferred per user mandate) `nui_bridge_actor._handle_pg_command(channel="force_exit", ...)` actually drives `_nui_client.close_*` AND `nui/sdk/client.py:2161-2254 _command_poll_loop` is retired; PG `nui_commands` table dropped or repurposed; OR (option B — minimal) `LISTEN force_exit` branch removed from `nui_bridge_actor.py:1112-1143`. Either way, `ARCHITECTURE.md:220-245` §3.2 is updated to remove the non-existent `pg_notify("manager_command", …)` → `_on_manager_command` flow (Phase 3 verified zero source matches via grep) and either match §3.2.1's correct description or describe option A's new flow. User-memory `reference_nui_command_flow_architecture.md` also updated.
      Effort: M   Risk: SDK poll latency (currently PG-poll, not SQLite-poll per AL-P2-CTRL-001) is the existing UX baseline; mitigation = option A preserves or improves latency since PG NOTIFY is sub-second.
      *Verification: VERIFIED CRITICAL — `LISTEN force_exit` is dead at both ends (no producer, ACK-only consumer). "SDK SQLite" label in audit is stale (now PG). See [NUI annex §AUD-007](audit_2026_05_20/21_nui_verification.md#aud-007-n-c2).*

- [ ] **[P1] Adopt `/strategies/{sid}/lifecycle` abstraction; retire 5 docker-passthrough endpoints + Telegram raw container commands** (refs: AUD-008)
      Acceptance: New endpoint family `/api/v1/strategies/{sid}/lifecycle` with `restart`, `pause`, `resume`, `logs?lines=N`. The 5 docker-passthrough endpoints (`/api/v1/admin/containers`, `/admin/container-logs`, `/admin/container/{n}/restart`, `/admin/container/{n}/stop`, `/admin/logs/archive`) removed or behind a strict ops-RBAC tier. Telegram `/restart <strategy-alias>` resolves via `StrategyNameResolver`. `auto_remediation._INFRA_BLACKLIST` becomes a capability flag on `strategies.metadata`. V3 JSX (34 references — corrected from audit's 9) consumes strategy-keyed verbs only.
      Effort: M   Risk: Container-naming runbooks break; mitigation = doc the alias↔container mapping during transition; keep the docker endpoints under feature flag for one release.
      *Verification: PARTIALLY-VERIFIED CRITICAL — endpoint count revised 9→5 docker-passthrough; v3 JSX 34 references (was 9). See [NUI annex §AUD-008](audit_2026_05_20/21_nui_verification.md#aud-008-n-c1).*

- [ ] **[P1] Add `op_id TEXT UNIQUE WHERE status IN ('pending','processing')` to `nui_commands`; both writers compute it** (refs: AUD-049)
      Acceptance: Schema migration adds the partial-unique index. `manager.py:2275, 2656` and `ops/telegram-relay/commands_writer.py:109` all compute `op_id = sha256(strategy_id + command + sorted_payload_json + floor(ts/window))`. A "click force_exit twice within 5s" reproducer ends up with one row in `nui_commands` and one SDK callback firing.
      Effort: M   Risk: Existing rows have no `op_id`; mitigation = backfill with a random suffix during the migration so the unique partial index can be created safely.
      *Verification: VERIFIED MED — 3 INSERT sites confirmed; no UNIQUE constraint live. See [Adversarial annex §AUD-049](audit_2026_05_20/24_adversarial_verification.md#aud-049-a-11).*

- [ ] **[P1] Add unit test `tests/test_w_gate_registry_uniformity.py`; fill S4 + S5 missing gates** (refs: AUD-036)
      Acceptance: For each `strategies/<Sxx>/.../strategy_config.yaml`, every key in `GATE_REGISTRY.md` is present; `grep -c '_enabled' strategy_config.yaml` returns the same number for every live strategy. **S5 needs 4 gates added** (g7_volume_sort, gvwap_macro_enabled, gvwap_dev_enabled, gvwap_width_enabled — per Phase-3 grep); **S4 needs 2 gates added** (g7_volume_sort, gvwap_macro_enabled — the latter was missed in the original audit).
      Effort: S   Risk: Filling in `false` for a previously-absent gate must not enable the wired path; mitigation = `false` keeps the gate inert; existing `_enabled` gate-stack code interprets missing-key and `false` identically.
      *Verification: PARTIALLY-VERIFIED CRITICAL — drift is worse on `gvwap_macro_enabled` (S4 also missing — audit underreported). See [Wiring annex §AUD-036](audit_2026_05_20/22_wiring_verification.md#aud-036-gate_registry-17-gate-uniformity-is-fictional-w-2).*

- [ ] **[P1] Extract `scripts/lib/_overlay_args.sh::collect_overlay_args()`; source from 5 callers** (refs: AUD-038)
      Acceptance: `start.sh`, `stop.sh`, `restore.sh`, `emergency-restart.sh`, `preflight.sh` all `source scripts/lib/_overlay_args.sh` and call `collect_overlay_args`. No raw `for f in strategies.d/*.yml` loops remain in those 5 scripts.
      Effort: S   Risk: Subtle behavior diffs across the 5 scripts today (preflight excludes `.example`; others don't); mitigation = the helper is parameterized to include or exclude `.example` via a flag.
      *Verification: VERIFIED HIGH — 5 sites confirmed exactly. See [Wiring annex §AUD-038](audit_2026_05_20/22_wiring_verification.md#aud-038-five-copy-pasted-strategiesdyml-glob-loaders-w-4).*

- [ ] **[P1] Add `tests/test_shared_mixin_signatures.py` snapshot-testing every public mixin signature** (refs: AUD-047)
      Acceptance: Test snapshots `(name, signature)` for every public method in `strategies/shared/{sl_gate_mixin,position_metadata_mixin,order_lifecycle_mixin,daily_pnl_kill_mixin}.py` and every `NUIBridgeConfig.__init__` arg. Snapshot stored in `tests/snapshots/mixin_signatures.json`. Pre-commit hook fails if a signature changes without an explicit snapshot-bump in the same PR.
      Effort: S   Risk: Signature changes that are intentional are slowed by a snapshot-bump PR step; mitigation = that's the desired UX (signature changes are cross-strategy events).
      *Verification: VERIFIED HIGH — 7 call sites all 2-arg today; contract lives only in prose. See [Adversarial annex §AUD-047](audit_2026_05_20/24_adversarial_verification.md#aud-047-a-07).*

- [ ] **[P1] Replace `_ALLOWED_*` frozensets in `strategies/run.py:73-141` with NT-core msgspec introspection** (refs: AUD-042)
      Acceptance: 6 `_ALLOWED_*` frozensets are computed at runtime from `msgspec.inspect.type_info(<NT-core class>).fields`. NT-core upgrade no longer requires editing these frozensets.
      Effort: M   Risk: NT-core may not expose every field via msgspec introspection; mitigation = fall back to the hand-maintained set for any field that introspection misses, with a TODO to upstream.
      *Verification: VERIFIED HIGH — six frozensets totaling ~50 keys hand-mirror NT-core. See [Wiring annex §AUD-042](audit_2026_05_20/22_wiring_verification.md#aud-042-_allowed_-whitelists-drift-against-nt-core-upgrades-w-11).*

- [ ] **[P1] Generate per-strategy YAML `strategy:` block from dataclass** (refs: AUD-039)
      Acceptance: `python -m strategies.shared.dump_defaults strategies.S2.S2_ZvwapStrategy_Binance.ZvwapStrategy_NT:ZvwapStrategyConfig` emits a YAML snippet with every dataclass field + default + type-derived comment. Unit test asserts `set(yaml_keys_under_strategy) ⊆ set(dataclass_fields)` for every live strategy.
      Effort: M   Risk: Tooling drift if the dataclass evolves and the YAML isn't re-generated; mitigation = `forbid_unknown_fields=True` from P0 catches any drift loudly.
      *Verification: VERIFIED HIGH — 11/36 S2 fields live silently on dataclass defaults. See [Wiring annex §AUD-039](audit_2026_05_20/22_wiring_verification.md#aud-039-yamldataclass-dual-declaration-with-no-validator-w-5).*

- [ ] **[P1] Standardize manager + telegram-relay on a single `_strategy_capability_enabled` reader; fix stale docstring** (refs: AUD-009/N-M3)
      Acceptance: `_strategy_capability_enabled` defined once in `nui/sdk/` (or shared module) and called from both `nui/manager/commands.py` and `ops/telegram-relay/queries.py`. The stale `commands.py:235` docstring "Source of truth: NUI SQLite `metadata` table" is corrected to "PG `metadata` table via `PGConnection` placeholder translation" (cutover happened in AL-P2-CTRL-001).
      Effort: S   Risk: Latency added if both surfaces now hit PG instead of local SQLite; mitigation = the manager is already on PG; the relay's already-PG access pattern remains.
      *Verification: PARTIALLY-VERIFIED — SQLite-vs-PG divergence claim REFUTED (both read PG post-AL-P2); duplication observation retained. See [NUI annex §N-M3](audit_2026_05_20/21_nui_verification.md#n-m3-_strategy_capability_enabled-sqlite-vs-pg-dup).*

- [ ] **[P1] Add `nautilus.monitor=true` label to platform services; drop `HEALTH_MONITOR_CONTAINERS`** (refs: AUD-041)
      Acceptance: `docker-compose.yml` removes `HEALTH_MONITOR_CONTAINERS` env. Every platform service block (postgres, manager, binance-data-updater, docker-socket-proxy, redis, cdc-translator, backup-scheduler) has a `labels:` entry `nautilus.monitor: "true"`. `ops/health-monitor/health_monitor.py` enumerates by label only.
      Effort: S   Risk: Platform service-name renames now affect the label space; mitigation = label is fixed regardless of container name.
      *Verification: VERIFIED HIGH — asymmetric add-flow confirmed. See [Wiring annex §AUD-041](audit_2026_05_20/22_wiring_verification.md#aud-041-health_monitor_containers-hardcoded-platform-list-w-10).*

- [ ] **[P1] Update 4 platform docs to drop orphan-tree references (subsumed by P0 AUD-001 PR but tracked here for visibility)** (refs: **AUD-NEW-A**, D-5, D-8)
      Acceptance: ARCHITECTURE.md:141-145 tree diagram no longer mentions `strategy_actor/`. STRATEGY_DEPLOYMENT.md:58 and :92-93 no longer instructs operators to keep both copies in sync. SDK_INTEGRATION.md:658 updated to point at canonical strategies-repo path. Land in the same PR as the orphan delete.
      Effort: S   Risk: An old runbook elsewhere references the orphan; mitigation = grep-and-fix all `strategy_actor/` references at the same time.
      *Verification: PHASE-3 SURFACED · HIGH — see [Complexity annex §AUD-001 doc cross-reference](audit_2026_05_20/23_complexity_verification.md#aud-001-c-01).*

- [ ] **[P1] Refresh ARCHITECTURE.md §3.2 to describe the real command flow (not the non-existent `manager_command` channel)** (refs: AUD-007, **D-6**)
      Acceptance: ARCHITECTURE.md:220-245 (§3.2) no longer describes `pg_notify("manager_command", …)` → `_on_manager_command` (zero source matches via grep). Section either matches §3.2.1's correct SDK-poll description OR matches option A's new flow if AUD-007 is resolved via PG LISTEN. User-memory `reference_nui_command_flow_architecture.md` also updated.
      Effort: S   Risk: None (doc-only).
      *Verification: PHASE-3 SURFACED · HIGH — see [NUI annex §AUD-007](audit_2026_05_20/21_nui_verification.md#aud-007-n-c2).*

---

## P2 — Polish

- [ ] **[P2] Sweep `docs/` for stale `8096` port references; replace with `8095`** (refs: AUD-010)
      Acceptance: `grep -rn "8096" docs/ --include="*.md"` returns only the legitimate `NT_V3_DEV_PORT` references at `docs/USER_GUIDE.md:302` (table row). The **5 stale sites** (per Phase-3 verification — `USER_GUIDE.md:323` is **already correct**, contrary to the audit) are updated to `8095`: `SESSION_AND_PASSWORD.md:54`, `STRATEGY_DEPLOYMENT.md:515`, `sys_docs/NUI_INTEGRATION_MAP.md:13`, `sys_docs/DOCKER_COMMANDS.md:233`, `sys_docs/NUI_REVIEW_2026-05-09.md:1`. (Audit logs `_audit/L-6-frontend-deep.md` left as frozen historical artifacts.) `BACKUP_ADVISORY_KEY = 8096_8096` at `manager.py:4614` renamed to e.g. `0xBACEBACE`.
      Effort: S   Risk: None (doc-only).
      *Verification: PARTIALLY-VERIFIED MED (severity DOWNGRADED HIGH → MED) — 5 of 6 cited sites still stale; one cite is wrong. See [NUI annex §AUD-010](audit_2026_05_20/21_nui_verification.md#aud-010-n-h2).*

- [ ] **[P2] Persist auth rate-limiter in Redis; loud-fail on missing `NAUTILUS_UI_SECRET_FILE`; trust-proxy header** (refs: AUD-011)
      Acceptance: `nui/manager/auth.py:77-93` state stored in Redis (already running for JTI revocation). A manager restart no longer wipes the rate limit. If `NAUTILUS_UI_SECRET_FILE` is unset and `NAUTILUS_UI_HTTPS=true`, manager startup fails with a clear error. Trust-proxy header logic added to extract real client IP behind L7 proxy. `/admin/manager/restart` endpoint moved to a stricter ops-RBAC tier (or out of HTTP entirely).
      Effort: M   Risk: Redis outage could disable login rate-limit; mitigation = degrade to in-process limiter on Redis failure with a WARNING.
      *Verification: VERIFIED HIGH — restart-bypass vector live; secret file is mounted but loud-fail guard absent. See [NUI annex §AUD-011](audit_2026_05_20/21_nui_verification.md#aud-011-n-h5).*

- [ ] **[P2] Move `/admin/pg/{vacuum,migrate}` behind sidecar cron; rate-limit `pg_backup`** (refs: AUD-012)
      Acceptance: `/api/v1/admin/pg/vacuum` and `/api/v1/admin/pg/migrate` removed from manager (run from a sidecar cron). `/api/v1/admin/pg/backup` retained with an explicit per-day rate limit (e.g. via Redis token bucket). `/admin/sse_clients`, `/admin/pg_subscribers` demoted to ops-only tier.
      Effort: M   Risk: Operators lose ad-hoc verb; mitigation = surface scheduled backup metadata + manual-trigger button with the rate limit in dashboard.
      *Verification: VERIFIED MED. See [NUI annex §AUD-012](audit_2026_05_20/21_nui_verification.md#aud-012-n-m2).*

- [ ] **[P2] Build `schema_migrations(filename TEXT PK, applied_ts TIMESTAMPTZ, checksum TEXT)` ledger; harden `init-db.sh`** (refs: AUD-021, AUD-023, **D-7**)
      Acceptance: `postgres/init/00a_schema_migrations.sql` creates the table. Every existing init file ends with `INSERT INTO schema_migrations(filename, checksum) VALUES ('NN_*.sql', md5(file_contents)) ON CONFLICT DO NOTHING`. `init-db.sh` runs with `-v ON_ERROR_STOP=1`, drops `> /dev/null 2>&1`, removes the swallow `||{}` block, and checks `schema_migrations` before re-running a file. ARCHITECTURE.md:694 "28 init scripts" updated to dynamic count (currently 33).
      Effort: M   Risk: First run after the change may re-apply a few files in the wrong order; mitigation = seed the ledger with the current state via a one-shot migration verifying current schema matches an expected hash.
      *Verification: AUD-021 VERIFIED HIGH (downgraded from CRITICAL because AUD-020 refuted); AUD-023 PARTIALLY-VERIFIED HIGH (init=33 not 36). See [DB annex §AUD-021](audit_2026_05_20/20_db_verification.md#aud-021), [DB annex §AUD-023](audit_2026_05_20/20_db_verification.md#aud-023).*

- [ ] **[P2] Rewrite manager SQL to native `%s` placeholders; delete `_translate_sql` + `nui/db/init_db.sql`** (refs: AUD-028)
      Acceptance: `grep -rn "?\W" nui/manager/*.py` returns only legitimate `?` in regexes / Python operators, never SQL placeholders. `_translate_sql` removed (~30 LoC). `nui/db/init_db.sql` (185 LoC live, audit said 133) deleted (verified by `grep -rn "init_db.sql" /home/neelesh/NT-V3 --include="*.py"` → 0 hits).
      Effort: S   Risk: A library or test depends on the `?` style; mitigation = grep first; convert in one PR.
      *Verification: VERIFIED MED — file is 185 LoC live. See [DB annex §AUD-028](audit_2026_05_20/20_db_verification.md#aud-028).*

- [ ] **[P2] Add `NOT NULL` constraint + inverse partial index on `live_trades.nt_position_id`** (refs: AUD-026)
      Acceptance: One-time NULL→backfill via `UPDATE live_trades SET nt_position_id = <derived from venue_order_id> WHERE nt_position_id IS NULL` (with manual review of derivation logic). Migration adds `ALTER TABLE live_trades ALTER COLUMN nt_position_id SET NOT NULL`. Inverse partial index `CREATE INDEX idx_live_trades_null_pid ON live_trades(strategy_id) WHERE nt_position_id IS NULL`. Two fallback UPDATEs at `pg_trade_writer.py:353, 365` deleted.
      Effort: M   Risk: Legacy NULL rows that can't be backfilled may exist; mitigation = **Phase-3 verification confirms 0 NULL-pid rows in production today** — backfill is empty so the NOT NULL migration is safe to apply immediately.
      *Verification: VERIFIED HIGH · LATENT (no NULL-pid rows live). See [DB annex §AUD-026](audit_2026_05_20/20_db_verification.md#aud-026).*

- [ ] **[P2] Wrap each bridge `_project_cache_to_pg` cycle in a single `with conn:` block; remove `hasattr` probes** (refs: AUD-027)
      Acceptance: `nui_bridge_actor._project_cache_to_pg` uses `with self._pg_conn:` for atomicity. The **5** `hasattr(self._pg_conn, "commit")` / `rollback` probes (Phase-3 corrected count, was 2; live lines `:2188, :2196, :3258, :3321, :3325`) are removed. Connection is non-autocommit for write paths. ARCHITECTURE.md §4.1 documents the invariant "one PG cycle = one transaction."
      Effort: M   Risk: A mid-cycle failure rolls back more than today; mitigation = idempotent INSERTs / UPDATEs (per AUD-019 fix + the now-confirmed `uniq_live_trades_open` index) make this safe.
      *Verification: PARTIALLY-VERIFIED HIGH — count 39 (was 33); 5 hasattr sites (was 2); live lines shifted. See [DB annex §AUD-027](audit_2026_05_20/20_db_verification.md#aud-027).*

- [ ] **[P2] Move template to `strategies.d/_examples/`; rename to remove `.yml.example` footgun** (refs: AUD-052)
      Acceptance: `_TEMPLATE_DO_NOT_RUN.yml.example` moved to `strategies.d/_examples/TEMPLATE.yml.disabled` (or out of the globbed directory entirely). `strategies.d/README.md` updated to point at the new path.
      Effort: S   Risk: None (cosmetic).
      *Verification: VERIFIED LOW. See [Adversarial annex §AUD-052](audit_2026_05_20/24_adversarial_verification.md#aud-052-a-12).*

---

## Sequencing notes (post-verification)

- **P0 cluster is parallel-safe.** All 5 items can ship in any order; AUD-001 (orphan delete) bundles AUD-NEW-A doc updates.
- **Drop migration 36 item** — index IS present in live PG; original P0 item is retracted (AUD-020 REFUTED).
- **T2 (single-writer)** no longer depends on applying migration 36 — the partial unique index is already there.
- **T4 (carve manager.py)** is most safely done after P1 force-exit decision (AUD-007) so the routes you're moving are the routes you're keeping.
- **AUD-019 (single-writer) and AUD-002 (carve manager.py) are both L; do them in series, not parallel** — both touch the manager and the bridge.
- **AUD-035 (`forbid_unknown_fields`) and AUD-036 (GATE_REGISTRY test)** should ship in the same PR cluster — the latter is the regression net for the former. Note AUD-036 fix scope: 4 gates on S5 + **2 gates on S4** (audit underreported — S4 also missing `gvwap_macro_enabled`).
- **AUD-021 + AUD-023 ledger work** stays HIGH but no longer chases a fire (the linked AUD-020 critical didn't materialize).

---

*Verification annex links resolve relative to `NT-V3/docs/`. Original (unverified) TODO preserved at `AUDIT_NT-V3_2026_05_20_TODO.md`.*
