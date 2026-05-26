# NT-V3 + Nautilus_Strategies — Prioritized TODO

**Companion to:** `AUDIT_NT-V3_2026_05_20.md`
**Date:** 2026-05-20
**Total items:** 28 (P0=6, P1=14, P2=8). Each is independently shippable AND reversible.

Tier definitions:
- **P0** — Unblocks safe wiring/deployment (latent production bug or silent-failure mode).
- **P1** — Removes scatter/coupling (canonical resolvers, single-writer, monolith carve).
- **P2** — Polish (doc cleanup, dead-code outside critical path, cosmetic drift).

---

## P0 — Unblock safe wiring / deployment

- [ ] **[P0] Apply migration 36 (`uniq_live_trades_open`) to production PG** (refs: AUD-020, AUD-024)
      Acceptance: `psql -c "SELECT indexname FROM pg_indexes WHERE tablename='live_trades' AND indexname='uniq_live_trades_open'"` returns one row; `pg_trade_writer.log_trade_open` succeeds for a non-ns4dca strategy without raising `InvalidColumnReference`. Boot-time gate test `tests/test_pg_indexes_present.py` asserts the index is present and fails the container otherwise.
      Effort: S   Risk: Stale idle-in-tx sessions blocked the original migration 4h; mitigation = `pg_cancel_backend(pid)` on the server side for any `idle in transaction > 60s` before issuing `CREATE UNIQUE INDEX CONCURRENTLY` (per `feedback_pg_drain_check_before_ddl.md`).

- [ ] **[P0] Set `forbid_unknown_fields=True` on every `StrategyConfig` subclass (or enforce in `run.py:634`)** (refs: AUD-035)
      Acceptance: A misspelled YAML key (`g1_enable: true` for `g1_enabled`) under `strategy:` raises at strategy boot with a message naming the offending key; `tests/test_yaml_typo_loud_fail.py` parametrizes this for all 8+ strategies.
      Effort: S   Risk: Existing YAMLs may have latent typos that were silently dropped; mitigation = run the validator across all live YAMLs in a dry-run first; fix any uncovered typos before flipping the flag.

- [ ] **[P0] Replace `setup-host-dirs.sh` hardcoded 4-tuple with overlay-glob autodiscovery; chown 6 missing dirs** (refs: AUD-037)
      Acceptance: `stat -c '%U:%G' logs/*` shows `neelesh:neelesh` (or configured `$MGR_UID:$MGR_GID`) for every overlay alias; `tests/test_log_dirs_match_strategies.py` fails if the YAML set diverges from the on-disk dir set.
      Effort: S   Risk: Wrong chown leaves logs unwritable; mitigation = autodiscovery mirrors `start.sh:60-63`, so semantics match the rest of the start path.

- [ ] **[P0] Delete `/home/neelesh/NT-V3/strategy_actor/` recursively** (refs: AUD-001, AUD-004, AUD-021/C-06, AUD-053)
      Acceptance: `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` returns 0 hits (manager fallback replaced, test moved). `manager.py:91-100` is a single direct `from strategies.shared.symbol_normalization import normalize_logical_symbol` with one ImportError handler dropping to `_fallback_normalize_logical_symbol`. `tests/test_nui_bridge_race_guard.py` moved to `Nautilus_Strategies/strategies/shared/tests/` (or rewritten against the live bridge module).
      Effort: S   Risk: A live caller might exist that the grep misses; mitigation = run unit + integration suites + a Playwright/UI smoke before merging; orphan tree has fan-in 1 by Phase 0 inventory so blast radius is bounded.

- [ ] **[P0] Add CI test `tests/test_w_strategy_id_agreement.py`** (refs: AUD-040)
      Acceptance: Test iterates `strategies.d/*.yml`, extracts `services.*.environment.NAUTILUS_UI_STRATEGY_ID` + `services.*.labels.nautilus.strategy_id`, loads the strategy YAML's `nui.strategy_id`, imports the dataclass to read its `nui_strategy_id` default, and asserts all 4 match. Fails any mismatch with the offending source identified.
      Effort: S   Risk: Test may surface existing drift the audit didn't spot; mitigation = audit verified live-PG agreement for all 10 strategies, so the first run should be green.

- [ ] **[P0] Bake canonical symbol_normalization into the manager image (or add WARNING log on fallback)** (refs: AUD-001/N-H1, AUD-048)
      Acceptance: `docker exec nt-v3-manager python -c "from nui.sdk.symbol_normalization import normalize_logical_symbol; print(normalize_logical_symbol('1000PEPEUSDT'))"` returns the canonical strategy-side answer for every `1000X` prefix. When the legacy fallback path fires anywhere in the codebase, a `WARNING` log line `fell back to _fallback_normalize_logical_symbol for value=…` is emitted.
      Effort: S   Risk: Moving the canonical module into the manager image creates a new sync point; mitigation = the strategies-repo module becomes the source of truth and the manager image COPYs it at build time (one Dockerfile line).

---

## P1 — Remove scatter / coupling

- [ ] **[P1] Land canonical `nui/sdk/dsn.py::resolve_dsn(kind)` and delete 12 of 13 callers** (refs: AUD-025)
      Acceptance: `grep -rn "POSTGRES_DSN_FILE\|TRADING_OPS_DSN_FILE\|pg_strategy_dsn" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` shows uses confined to `dsn.py` + its tests. `resolve_dsn` raises `RuntimeError` on empty/missing DSN (never returns `""`). All 13 sites listed in AUD-025 import from `dsn.py`.
      Effort: M   Risk: Different sites today use different secret preferences (`trading_ops_dsn` vs `pg_strategy_dsn`); mitigation = the `kind` arg encodes the historical preference per site and a back-compat shim documents deprecated alias names.

- [ ] **[P1] Make bridge the sole `live_trades` writer; demote SDK + manager + healer writes to `nui_commands`** (refs: AUD-019, AUD-024, AUD-022)
      Acceptance: `grep -rn "INSERT INTO live_trades\|UPDATE live_trades\|DELETE FROM live_trades" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` returns hits only inside `strategies/shared/nui_bridge_actor.py`. SDK `PgTradeWriter.log_trade_open/close` and `pg_healer` move into bridge MessageBus handlers. Manager force-close endpoints write to `nui_commands` and the bridge consumes (mirrors existing FORCE_EXIT path at `manager.py:2275`).
      Effort: L   Risk: Loss of the SDK advisory-lock optimization on `(strategy_id, nt_position_id)`; mitigation = bridge already runs `_reconcile_open_pg_against_canonical` every cycle and now has the `uniq_live_trades_open` partial index (P0) closing the race window at the DB level.

- [ ] **[P1] Carve `manager.py` into APIRouter sub-modules** (refs: AUD-002)
      Acceptance: `wc -l nui/manager/manager.py` ≤ 800. `nui/manager/routes_{auth,admin,strategies,risk,reports,dashboard}.py` exist; each registers an `APIRouter`; `manager.py` only calls `app.include_router()`. Endpoint count per file ≤30. Existing public + admin endpoint smoke tests still pass.
      Effort: L   Risk: Route ordering / global-state references (`_sse_queues`, `_pg_conn`, `_redis_revoke`) bleed across modules; mitigation = single-PR per router with shared globals re-exported from `manager.py` until all routes are moved.

- [ ] **[P1] Delete `_get_dashboard_html_v2` + the `/v2` route + `static/vendor/`** (refs: AUD-003)
      Acceptance: `ui_assets.py` ≤ 430 LoC; `manager.py` has no `/v2` route or V2 import. `du -sh nui/manager/static/vendor/` returns 0 (directory removed or empty). CHANGELOG anchors a git SHA for "V2 dashboard rollback (deprecated)".
      Effort: S   Risk: A team somewhere consumes `/v2`; mitigation = grep external runbooks + ops docs first; if any reference remains, deprecate behind a feature flag for one release before deletion.

- [ ] **[P1] Pick one command socket — make PG LISTEN do force_exit OR delete the LISTEN handler** (refs: AUD-007)
      Acceptance: Either (option A — preferred per user mandate) `nui_bridge_actor._handle_pg_command(channel="force_exit", ...)` actually drives `_nui_client.close_*` and `nui/sdk/client.py:2161-2254 _command_poll_loop` is retired; SDK SQLite `nui_commands` table dropped; `WS3_OPTION_E_PLAN.md §3` updated to reflect "PG LISTEN is the only path". OR (option B — minimal change) `LISTEN force_exit` branch removed from `nui_bridge_actor.py:1112-1143` and `WS3_OPTION_E_PLAN.md §3` is updated to reflect "SDK poll is the only force-exit path".
      Effort: M   Risk: SDK poll latency (1s) is the existing UX baseline; mitigation = option A preserves or improves latency since PG NOTIFY is sub-second.

- [ ] **[P1] Add `op_id TEXT UNIQUE WHERE status IN ('pending','processing')` to `nui_commands`; both writers compute it** (refs: AUD-049)
      Acceptance: Schema migration adds the partial-unique index. `manager.py:2275, 2656` and `ops/telegram-relay/commands_writer.py:109` all compute `op_id = sha256(strategy_id + command + sorted_payload_json + floor(ts/window))`. A "click force_exit twice within 5s" reproducer ends up with one row in `nui_commands` and one SDK callback firing.
      Effort: M   Risk: Existing rows have no `op_id`; mitigation = backfill with a random suffix during the migration so the unique partial index can be created safely.

- [ ] **[P1] Add unit test `tests/test_w_gate_registry_uniformity.py`; fill S4 + S5 missing gates** (refs: AUD-036)
      Acceptance: For each `strategies/<Sxx>/.../strategy_config.yaml`, every key in `GATE_REGISTRY.md` is present; `grep -c '_enabled' strategy_config.yaml` returns the same number for every live strategy. S4 + S5 YAMLs include all 17 gates (missing ones set to `false`).
      Effort: S   Risk: Filling in `false` for a previously-absent gate must not enable the wired path; mitigation = `false` keeps the gate inert; existing `_enabled` gate-stack code interprets missing-key and `false` identically.

- [ ] **[P1] Extract `scripts/lib/_overlay_args.sh::collect_overlay_args()`; source from 5 callers** (refs: AUD-038)
      Acceptance: `start.sh`, `stop.sh`, `restore.sh`, `emergency-restart.sh`, `preflight.sh` all `source scripts/lib/_overlay_args.sh` and call `collect_overlay_args`. No raw `for f in strategies.d/*.yml` loops remain in those 5 scripts.
      Effort: S   Risk: Subtle behavior diffs across the 5 scripts today (preflight excludes `.example`; others don't); mitigation = the helper is parameterized to include or exclude `.example` via a flag, mirroring existing behavior per call site.

- [ ] **[P1] Add `tests/test_shared_mixin_signatures.py` snapshot-testing every public mixin signature** (refs: AUD-047)
      Acceptance: Test snapshots `(name, signature)` for every public method in `strategies/shared/{sl_gate_mixin,position_metadata_mixin,order_lifecycle_mixin,daily_pnl_kill_mixin}.py` and every `NUIBridgeConfig.__init__` arg. Snapshot stored in `tests/snapshots/mixin_signatures.json`. Pre-commit hook fails if a signature changes without an explicit snapshot-bump in the same PR.
      Effort: S   Risk: Signature changes that are intentional are slowed by a snapshot-bump PR step; mitigation = that's the desired UX (signature changes are cross-strategy events).

- [ ] **[P1] Replace `_ALLOWED_*` frozensets in `strategies/run.py:73-141` with NT-core msgspec introspection** (refs: AUD-042)
      Acceptance: `_ALLOWED_NT_CAPABILITIES`, `_ALLOWED_EXEC_ENGINE_KEYS`, `_ALLOWED_RISK_ENGINE_KEYS`, `_ALLOWED_ADAPTER_KEYS`, `_ALLOWED_MESSAGE_BUS_KEYS`, `_ALLOWED_DATA_ENGINE_KEYS` are computed at runtime from `msgspec.inspect.type_info(<NT-core class>).fields`. NT-core upgrade no longer requires editing these frozensets.
      Effort: M   Risk: NT-core may not expose every field via msgspec introspection; mitigation = fall back to the hand-maintained set for any field that introspection misses, with a TODO to upstream.

- [ ] **[P1] Generate per-strategy YAML `strategy:` block from dataclass** (refs: AUD-039)
      Acceptance: `python -m strategies.shared.dump_defaults strategies.S2.S2_ZvwapStrategy_Binance.ZvwapStrategy_NT:ZvwapStrategyConfig` emits a YAML snippet with every dataclass field + default + type-derived comment. Unit test asserts `set(yaml_keys_under_strategy) ⊆ set(dataclass_fields)` for every live strategy.
      Effort: M   Risk: Tooling drift if the dataclass evolves and the YAML isn't re-generated; mitigation = `forbid_unknown_fields=True` from P0 catches any drift loudly.

- [ ] **[P1] Standardize manager + telegram-relay on a single PG `_strategy_capability_enabled` reader** (refs: AUD-009)
      Acceptance: `_strategy_capability_enabled` is defined once in `nui/sdk/dsn.py` (or a sibling) and called from both `nui/manager/commands.py` and `ops/telegram-relay/queries.py`. SQLite-backed implementation deleted. Dashboard + Telegram return the same gate decision for every (strategy, capability) pair.
      Effort: S   Risk: Latency added if both surfaces now hit PG instead of local SQLite; mitigation = PG row is already cached for the manager; the relay's small added latency is acceptable per Phase 1's `02_config_source_map.md` §5.

- [ ] **[P1] Retire telegram-relay YAML reparse path; route metadata through manager API or PG** (refs: AUD-009/N-C3, AUD-009/A-04)
      Acceptance: `ops/telegram-relay/queries.py:547-575 _load_strategy_yaml` deleted; `_flatten_strategy_yaml_config` deleted (~120 LoC). Telegram bot reads strategy metadata via `/api/v1/strategies/{sid}/metadata` (or PG `metadata` directly with the canonical resolver). `docker exec nt-v3-telegram-relay ls /app/configs` no longer matters; `/strategy_config <sid>` returns the same answer as the manager UI.
      Effort: M   Risk: Telegram may surface metadata before the strategy has UPSERTed its row; mitigation = relay falls back to a sane "registering…" message instead of `{}`.

- [ ] **[P1] Add `nautilus.monitor=true` label to platform services; drop `HEALTH_MONITOR_CONTAINERS`** (refs: AUD-041)
      Acceptance: `docker-compose.yml` removes `HEALTH_MONITOR_CONTAINERS` env. Every platform service block (postgres, manager, binance-data-updater, docker-socket-proxy, redis, cdc-translator, backup-scheduler) has a `labels:` entry `nautilus.monitor: "true"`. `ops/health-monitor/health_monitor.py` enumerates by label only.
      Effort: S   Risk: Platform service-name renames now affect the label space; mitigation = label is fixed (`nautilus.monitor=true`) regardless of container name.

---

## P2 — Polish

- [ ] **[P2] Sweep `docs/` for stale `8096` port references; replace with `8095`** (refs: AUD-010)
      Acceptance: `grep -rn "8096" docs/ --include="*.md"` returns only the legitimate `NT_V3_DEV_PORT` references at `docs/USER_GUIDE.md:323` and `docker-compose.dev.yml`-related docs. The 6 stale sites listed in AUD-010 are updated to `8095`. `BACKUP_ADVISORY_KEY = 8096_8096` at `manager.py:4614` is renamed (e.g. `0xBACE_BACE`).
      Effort: S   Risk: None (doc-only).

- [ ] **[P2] Persist auth rate-limiter in Redis; loud-fail on missing `NAUTILUS_UI_SECRET_FILE`** (refs: AUD-011)
      Acceptance: `nui/manager/auth.py:77-93` state stored in Redis (already running for JTI revocation). A manager restart no longer wipes the rate limit. If `NAUTILUS_UI_SECRET_FILE` is unset and `NAUTILUS_UI_HTTPS=true`, manager startup fails with a clear error. Trust-proxy header logic added to extract real client IP behind L7 proxy.
      Effort: M   Risk: Redis outage could disable login rate-limit; mitigation = degrade to in-process limiter on Redis failure with a WARNING.

- [ ] **[P2] Move `/admin/pg/{vacuum,migrate}` behind sidecar cron; rate-limit `pg_backup`** (refs: AUD-012)
      Acceptance: `/api/v1/admin/pg/vacuum` and `/api/v1/admin/pg/migrate` removed from manager (run from a sidecar cron). `/api/v1/admin/pg/backup` retained with an explicit per-day rate limit (e.g. via Redis token bucket).
      Effort: M   Risk: Operators lose ad-hoc verb; mitigation = surface scheduled backup metadata + manual-trigger button with the rate limit in dashboard.

- [ ] **[P2] Build `schema_migrations(filename TEXT PK, applied_ts TIMESTAMPTZ, checksum TEXT)` ledger; harden `init-db.sh`** (refs: AUD-021, AUD-023)
      Acceptance: `postgres/init/00a_schema_migrations.sql` creates the table. Every existing init file ends with `INSERT INTO schema_migrations(filename, checksum) VALUES ('NN_*.sql', md5(file_contents)) ON CONFLICT DO NOTHING`. `init-db.sh` runs with `-v ON_ERROR_STOP=1`, drops `> /dev/null 2>&1`, removes the swallow `||{}` block, and checks `schema_migrations` before re-running a file.
      Effort: M   Risk: First run after the change may re-apply a few files in the wrong order; mitigation = seed the ledger with the current state via a one-shot migration verifying current schema matches an expected hash.

- [ ] **[P2] Rewrite manager SQL to native `%s` placeholders; delete `_translate_sql` + `nui/db/init_db.sql`** (refs: AUD-028)
      Acceptance: `grep -rn "?\W" nui/manager/*.py` returns only legitimate `?` in regexes / Python operators, never SQL placeholders. `_translate_sql` removed (~30 LoC). `nui/db/init_db.sql` deleted (verified by `grep -rn "init_db.sql" /home/neelesh/NT-V3 --include="*.py"` → 0 hits).
      Effort: S   Risk: A library or test depends on the `?` style; mitigation = grep first; convert in one PR.

- [ ] **[P2] Add `NOT NULL` constraint + inverse partial index on `live_trades.nt_position_id`** (refs: AUD-026)
      Acceptance: One-time NULL→backfill via `UPDATE live_trades SET nt_position_id = <derived from venue_order_id> WHERE nt_position_id IS NULL` (with manual review of derivation logic). Migration adds `ALTER TABLE live_trades ALTER COLUMN nt_position_id SET NOT NULL`. Inverse partial index `CREATE INDEX idx_live_trades_null_pid ON live_trades(strategy_id) WHERE nt_position_id IS NULL` to detect regressions. Two fallback UPDATEs at `pg_trade_writer.py:353, 365` deleted.
      Effort: M   Risk: Legacy NULL rows that can't be backfilled may exist; mitigation = report + manual triage, then `DELETE` after confirming the position is closed at venue.

- [ ] **[P2] Wrap each bridge `_project_cache_to_pg` cycle in a single `with conn:` block; remove `hasattr` probes** (refs: AUD-027)
      Acceptance: `nui_bridge_actor._project_cache_to_pg` uses `with self._pg_conn:` for atomicity. The two `hasattr(self._pg_conn, "commit")` / `rollback` probes at L2166, L2174 are removed. Connection is non-autocommit for write paths. ARCHITECTURE.md §4.1 documents the invariant "one PG cycle = one transaction."
      Effort: M   Risk: A mid-cycle failure rolls back more than today; mitigation = idempotent INSERTs / UPDATEs (per AUD-019 fix) make this safe.

- [ ] **[P2] Move template to `strategies.d/_examples/`; rename to remove `.yml.example` footgun** (refs: AUD-052)
      Acceptance: `_TEMPLATE_DO_NOT_RUN.yml.example` moved to `strategies.d/_examples/TEMPLATE.yml.disabled` (or out of the globbed directory entirely). `strategies.d/README.md` updated to point at the new path.
      Effort: S   Risk: None (cosmetic).

---

## Sequencing notes

- **P0 is parallel-safe** — all 6 items can ship in any order.
- **T2 (single-writer)** depends on P0 migration 36; do that first.
- **T4 (carve manager.py)** is most safely done after P1 force-exit decision (T7) so the routes you're moving are the routes you're keeping.
- **AUD-019 (single-writer) and AUD-002 (carve manager.py) are both L; do them in series, not parallel** — both touch the manager and the bridge.
- **AUD-035 (`forbid_unknown_fields`) and AUD-036 (GATE_REGISTRY test)** should ship in the same PR cluster — the latter is the regression net for the former.
