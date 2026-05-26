# Option A — Incremental Within Current Architecture

**Date:** 2026-05-20
**Author hat:** Redesign Architect — Option A (incremental)
**Inputs read:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md`, `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md`, `00_journey_today.md`, `01_complexity_inventory.md`, `02_failure_modes_history.md`.
**Philosophy in one line:** *Fix the 22 accidentals without reshaping the architecture.* Pay down the silent-failure debt; preserve the BYOS plug-in mandate, the container-per-strategy topology, the 5-mixin canonical stack, and the `strategies.d/*.yml` overlay seam.

---

## 1. Vision (one paragraph)

After Option A, adding a strategy is **a quiet, deterministic 4-step copy-edit-overlay-start ritual** that either succeeds in <10 minutes or fails LOUDLY on the first boot with a single named error (typed YAML key, missing gate toggle, drifted mixin signature, mismatched strategy_id, or pending migration). The 8-file mandatory touch-set shrinks to ~7. The lifecycle stays "8 files to add", but **every one of the 17 historic failure families becomes a CI gate or a loud boot error instead of a silent runtime degradation**. The 13-follow-up-commit median tail collapses to ~2–3 (just scaffold steps; no firefighting). Operators stop memorising the 16-step canonical journey because the build/start pipeline encodes it. The user's complaint "too many places to touch" becomes "the YAML, the dataclass, and one overlay env — the rest is derived or asserted".

---

## 2. Constraint envelope (what stays untouched)

| Preserved | Reason |
|---|---|
| BYOS plug-in model — zero NT-V3 platform commits to add a strategy | Per `CLAUDE.md` user mandate + `feedback_strategies_separate_repo.md`; produces the 0-platform-commit property confirmed in `00_journey_today.md §1.1` (the 4-strategy 2026-05-17 batch landed without NT-V3 commits). |
| Container-per-strategy topology | `01_complexity_inventory.md L4-04` ESSENTIAL — independent OOM/restart/secrets domains are non-negotiable for live trading. |
| PG / Redis / NUIBridgeActor / NT-core runtime | All four are essential (`L4-03`, `L4-02` bridge half, `reference_nui_command_flow_architecture.md`). Phase 7 cancelled — bridge stays permanent. |
| 5-mixin canonical stack (`OrderLifecycleMixin → PositionMetadataMixin → SLGateMixin → DailyPnLKillMixin → Strategy`) | Stabilised via tests, not rewritten. `MIXIN_ORDER.md:94-99` becomes the canonical contract; signature snapshot tests prevent drift (FM-08/FM-11). |
| `strategies.d/*.yml` overlay registration mechanism | `L3-07` ESSENTIAL — declarative, glob-discoverable, label-based fleet discovery (`L4-07`). |
| YAML + dataclass per-strategy params | Kept; but `forbid_unknown_fields=True` + auto-derivation rules eliminate silent drift (`L3-02/L3-04`, AUD-035, AUD-039). |
| Manager + Bridge as separate processes | Per `WS3_OPTION_E_PLAN.md §0.2` — independent failure domains, different cadences, forensic redundancy. |
| Operational continuity | Migrations land incrementally; no strategy downtime; each PR is independently shippable AND reversible (per `AUDIT_..._TODO_VERIFIED.md` line 9). |

**Out-of-scope by design (Option A does NOT do):**
- Replacing NT-core or rewriting the bridge.
- Collapsing containers into a single process.
- Inventing a strategy-scaffolding CLI/wizard (Option B/C territory).
- Switching strategy params from YAML+dataclass to a single declarative source.
- Replacing PG with anything else.

---

## 3. Today's lifecycle vs. Option A's lifecycle (step-by-step diff)

The "Today" column is the 16-step journey from `00_journey_today.md §2 a-p`. The "Option A" column collapses or makes loud the steps that today cause the 17 failure families to fire silently.

| # | Today (steps a-p, `00_journey_today.md`) | Option A | Eliminates accidental | Defends against failure-mode |
|---:|---|---|---|---|
| 1 | **a** Create slot dir + 4-5 files (manual `cp` from a previous strategy) | Same — copy `strategies/demo_strategy/` (per `STRATEGY_AUDIT_2026_05_18.md`) into `strategies/S<N>/` | — (essential) | — |
| 2 | **b** Wire mixin MRO by hand; remember to add entry to `tests/test_mixin_mro.py` | MRO inherited from `demo_strategy/`; signature snapshot test (`tests/test_shared_mixin_signatures.py`, AUD-047) auto-detects regression | L3-11, L1-09 (sunk extraction) | FM-08, FM-11 |
| 3 | **c** Create `strategies.d/<alias>.yml` overlay by hand | Same (`cat strategies.d/_TEMPLATE.yml.example > strategies.d/<alias>.yml` + edit alias) | — (essential `L3-07`) | — |
| 4 | **d** Create logs dir on host manually | DELETED — `setup-host-dirs.sh` now globs `strategies.d/*.yml` and chowns automatically (AUD-037) | L3-09 | **FM-05 firing now** |
| 5 | **e** Update host setup script (implicit operator knowledge) | DELETED — autodiscovery removes the operator's mental burden | L3-09 | FM-05 |
| 6 | **f** Confirm 16-gate registry compliance by reading `GATE_REGISTRY.md` and cross-checking YAML | CI gate (`tests/test_w_gate_registry_uniformity.py`) fails the PR if any gate key is absent (AUD-036) | L3-10 | FM-04 |
| 7 | **g** Confirm 5-mixin MRO compliance by reading `MIXIN_ORDER.md` | CI gate (`tests/test_shared_mixin_signatures.py`) parametrized over all live strategies (AUD-006/047) | L3-11 | FM-08 |
| 8 | **h** Confirm 5 `strategy_id` locations agree (env / YAML / dataclass / PG seed / runtime UPSERT) | CI gate (`tests/test_w_strategy_id_agreement.py`, AUD-040) + `strategy_id` collapsed to **2 sources** (overlay env + PG runtime UPSERT) — YAML key + dataclass default + init SQL seed dropped | **L3-01** | **FM-03 firing now** (AUD-051 health divergence) |
| 9 | **i** Boot the container; any step f-h failure surfaces as runtime crash hours later | `start.sh` runs preflight that validates: forbid_unknown_fields, gate registry, mixin signatures, strategy_id agreement, pending migrations. Loud-fail at boot. | L3-04 | **FM-01 firing now** + FM-04 + FM-08 + FM-11 |
| 10 | **j** Watch for crash-loop / ImportError / DSN error / log-dir permission / gate misconfig / -1003 storm | Six of these become impossible (forbid_unknown_fields, autodiscovery, signature snapshot, strategy_id CI, DSN single-resolver-raises-on-empty, gate uniformity); -1003 mitigated by shared instrument provider sidecar (optional Phase A.4) | L2-01, L3-03, L3-04, L3-09, L3-10, L4-06 | FM-01, FM-02, FM-05, FM-06 (partial), FM-08, FM-11, FM-16 |
| 11 | **k** Fix each failure, restart, repeat (median 13 follow-up commits) | Target median: **2–3** commits (essentially: typo-fix, value-tune, optional gate-toggle). The 9 firing-now failure modes collapse to 0. | All 22 accidentals | All 11 write-time-preventable families |
| 12 | **l** Verify PG `live_trades` row appears | Same (bridge owns writes after AUD-019 fix; single-writer contract enforced by CI grep) | L2-02 (sunk) | FM-15 (smaller blast radius) |
| 13 | **m** Verify NUI dashboard shows the strategy | Same; ARCHITECTURE.md §3.2 rewritten to match actual flow (AUD-007, D-6) | L1-04, L1-08 | FM-10 |
| 14 | **n** Verify Telegram `/strategy_config` returns non-empty | `_load_strategy_yaml` deleted; relay reads PG `metadata` via `/api/v1/strategies/{sid}/metadata`. Single source of truth. | L1-07 | **FM-09 firing now** |
| 15 | **o** Verify `force_exit` works on SPOT and Futures | Same code path; `/strategies/{sid}/lifecycle/force_exit` replaces raw docker passthrough; idempotency `op_id` UNIQUE on `nui_commands` (AUD-049) | L1-03 (docker passthrough) + L2-09 partial (op_id idempotency) | FM-10 (partial) |
| 16 | **p** Tune until stable (no 7-day fix-free window achieved across 3 cohorts) | Tuning is value-tuning only — no framework-vs-strategy contract failures forced into the strategy author's PR | All 22 accidentals collectively | All 11 preventable families |

**Step-count delta:** 16 steps today → **~10 effective steps** in Option A (steps d, e, f, g, h, j become assertion gates rather than operator vigilance). The N_total = 8-files-to-add headline is unchanged because the overlay/YAML/code split is essential to BYOS; what changes is the **silent-to-loud conversion** of every gate.

---

## 4. Concrete changes by layer

### 4.1 NUI changes

#### 4.1.1 Carve `nui/manager/manager.py` (5,327 LoC / 118 routes / 144 functions) into 6 APIRouter modules

**Citation:** AUD-002 CRITICAL VERIFIED (line counts reproduced exactly: 5327 / 118 / 144); FM-13 ranked #1 by blast radius.

**Target layout in `nui/manager/`:**

| New file | Approx LoC | Routes moved (line ranges from `manager.py`) | Concern |
|---|---:|---|---|
| `routes_auth.py` | ~400 | `manager.py:684-1080` (login, refresh, JTI revoke, secret rotation) | Auth + session lifecycle |
| `routes_strategies.py` | ~900 | `manager.py:1490-2270, 2500-2700, 5100-5320` (per-strategy CRUD, force-exit queue, capability flags, lifecycle alias `/strategies/{sid}/lifecycle/*`) | Per-strategy read/write surface |
| `routes_trades.py` | ~600 | `manager.py:2750-3350` (`/trades`, `/live_trades`, dismiss, audit) | Trade reads + dismissals |
| `routes_admin.py` | ~700 | `manager.py:4150-4615` (docker passthrough — to be REMOVED per AUD-008 in same phase, see §4.1.5) | Admin / ops (post-AUD-008 trim) |
| `routes_sse.py` | ~500 | `manager.py:3800-4150` (`/sse/*`, `_sse_queues`, upnl_stream wiring) | SSE event streams |
| `routes_system.py` | ~400 | `manager.py:4615-5100` (`/admin/system-stats`, `/admin/pg/*`, `/admin/migrate` to be sidecar'd per AUD-012) | System metrics + PG admin |
| `manager.py` (residual) | ~800 | lifespan, `app.include_router(...)`, module-scope `_sse_queues` / `_pg_conn` / `_redis_revoke` re-exports until all globals move | App-object + bootstrapping |

**Approach:**
1. One PR per router (6 PRs sequenced); each PR ships its router + a slim `app.include_router()` call + moves any shared state into a `nui/manager/_app_state.py` re-export until the carve is complete.
2. Smoke tests run on every PR (existing public + admin endpoint test suite).
3. Sibling helpers (`auth.py`, `db.py`, `commands.py`, `upnl_stream.py`, `pg_endpoints.py`, `pg_trades.py`, `notifications.py`) stay where they are — these are already extracted and net-positive (per `L1-09` ACCIDENTAL-BUT-SUNK verdict).

**Acceptance:** `wc -l nui/manager/manager.py` ≤ 800; each routes file ≤ 30 endpoints; `grep -c "APIRouter" nui/manager/routes_*.py` = 6.

**Effort: 5d** (1d per router × 5 + 1d residual app-state cleanup). Justification: each router PR is `git mv` + add `router = APIRouter(prefix=...)` + replace `@app.foo` with `@router.foo` + update one `include_router` call. The slow path is regression-testing each router's endpoints against the existing snapshot.

#### 4.1.2 Delete V2 dashboard + `static/vendor/` (`ui_assets.py` 6,290 LoC + 4.3 MB)

**Citation:** AUD-003 HIGH VERIFIED; L1-02 ACCIDENTAL. V3 has been live since 2026-04-25 without ever needing V2 fallback. `manager.py:2852-2857` carries the dead `/v2` route.

**Steps:**
1. Capture rollback SHA in `CHANGELOG.md` (e.g. "to restore V2: `git checkout <SHA> -- nui/manager/ui_assets.py nui/manager/static/vendor/`").
2. Delete `_get_dashboard_html_v2()` from `ui_assets.py`.
3. Delete `/v2` route from `manager.py:2852-2857`.
4. Delete `nui/manager/static/vendor/` directory (4.3 MB of inlined Babel + React unminified).
5. Verify v3 bundle still loads (`docker exec nt-v3-manager curl -s localhost:8095/ | grep v3_app.js`).

**Acceptance:** `ui_assets.py` ≤ 430 LoC; `du -sh nui/manager/static/vendor/` returns 0; CHANGELOG cites rollback SHA.

**Effort: 1d.** Justification: pure deletion with one grep verification.

#### 4.1.3 Drop the dead `pg_notify('force_exit')` LISTEN handler in `nui_bridge_actor.py`

**Citation:** AUD-007 CRITICAL VERIFIED; `nui_bridge_actor.py:1112-1143` is ACK-only; **zero `pg_notify('force_exit')` producers in code** (grep verified). Confirmed via `01_complexity_inventory.md L1-04`.

**Steps:**
1. Remove `LISTEN force_exit` from the actor's startup `LISTEN` set.
2. Delete the `_handle_pg_command(channel="force_exit", ...)` branch (lines 1112-1143).
3. Drop the doc claim in `WS3_OPTION_E_PLAN.md §3` (or rewrite to match actual SDK-PG-poll flow).
4. Rewrite `ARCHITECTURE.md:220-245` §3.2 (D-6: describes a `pg_notify("manager_command", ...)` → `_on_manager_command` flow that has zero source matches via grep).
5. Update `~/.claude/projects/-home-neelesh/memory/reference_nui_command_flow_architecture.md` to reflect actual SDK-PG-polling architecture (post AL-P2-CTRL-001 cutover).

**Acceptance:** `grep -rn "force_exit" nui_bridge_actor.py` returns hits only in actual force_exit-via-`nui_commands` consumer path; ARCHITECTURE.md §3.2 no longer references `_on_manager_command`.

**Effort: 1d.** Code change is ~60 LoC delete; doc rewrites are the slow path.

#### 4.1.4 Drop the dead SDK SQLite poller scaffolding

**Citation:** AUD-007 verification "The 'SDK SQLite poller' label in the original audit is **stale** — the SDK migrated to PG (AL-P2-CTRL-001)" — but vestigial label-based docstrings remain. Cross-references `commands.py:235` docstring "Source of truth: NUI SQLite `metadata` table".

**Steps:**
1. Grep for residual SQLite poller references in `nui/sdk/client.py:2161-2254`; verify the loop now uses `PGConnection`.
2. Update the stale docstring at `commands.py:235` to "PG `metadata` table via `PGConnection` placeholder translation (post AL-P2-CTRL-001)".
3. Delete any remaining SQLite shim code (the regex `_translate_sql` shim in AUD-028 is a separate item — see §4.2.4).

**Acceptance:** `grep -rn "SQLite" nui/sdk/ nui/manager/commands.py` returns only the legitimate `_translate_sql` shim line (which is deprecated separately).

**Effort: 0.5d.**

#### 4.1.5 Telegram-relay: drop `_load_strategy_yaml` reparse path

**Citation:** AUD-009 PARTIALLY-VERIFIED HIGH **FIRING NOW** (9/10 strategies return sparse 1-row PG metadata); FM-09; L1-07 ACCIDENTAL.

**Approach: option (b) per AUD-009 long-term direction:**
1. Delete `_load_strategy_yaml` + `_flatten_strategy_yaml_config` (~120 LoC) from `ops/telegram-relay/queries.py:547-575`.
2. Make `/strategy_config <sid>` route through `nui/manager`'s new `/api/v1/strategies/{sid}/metadata` endpoint (already exists; see `routes_strategies.py` in §4.1.1).
3. Ensure the manager endpoint returns the same 7-key shape AT-V11 currently emits (account, dry_run, initial_equity, max_long_trades, max_short_trades, timeframe, venue — per AUD-050).
4. Backfill the 7 keys for the 9 strategies missing them (combines with `L2-10 metadata seed asymmetry` fix).
5. Smoke test: `tests/test_telegram_strategy_config_nonsparse.py`.

**Acceptance:** `/strategy_config s2_zvwap_strategy` returns 7 keys (not 1); same for every other strategy.

**Effort: 1d** for the relay-side rewrite; +0.5d for the manager-side endpoint normalisation; +0.5d for the backfill.

**Why option (b) not (a):** Mounting `/app/configs` keeps the 7th metadata source alive and re-introduces the failure mode whenever the bind-mount accidentally breaks (which is exactly how AUD-009 fired). Single source of truth is the correct end-state.

#### 4.1.6 Remove docker-passthrough endpoints; introduce `/strategies/{sid}/lifecycle/*`

**Citation:** AUD-008 PARTIALLY-VERIFIED CRITICAL (count revised 9 → **5** docker-passthrough endpoints: `/api/v1/admin/containers`, `/admin/container-logs`, `/admin/container/{n}/restart`, `/admin/container/{n}/stop`, `/admin/logs/archive`); 34 strategy-side `/api/v1/admin/*` references in v3 JSX; L1-03 ACCIDENTAL.

**New endpoint family (`routes_strategies.py`):**

```
POST  /api/v1/strategies/{sid}/lifecycle/restart
POST  /api/v1/strategies/{sid}/lifecycle/pause
POST  /api/v1/strategies/{sid}/lifecycle/resume
GET   /api/v1/strategies/{sid}/lifecycle/logs?lines=N
```

**Steps:**
1. Add `StrategyNameResolver` in `nui/sdk/strategy_resolver.py` (sid → container_name lookup via PG `strategies.id` → labels).
2. Build the 4 lifecycle endpoints; each calls the existing docker-socket-proxy under the hood, but `docker_host` / `compose_project` are scrubbed from response bodies.
3. Move `auto_remediation._INFRA_BLACKLIST` to a `strategies.metadata` capability flag (`auto_remediation_blocked: bool`).
4. Update the 34 v3 JSX call-sites to use the strategy-keyed verbs.
5. Update Telegram bot (`bot_handler.py`) — `/restart <strategy-alias>` resolves via `StrategyNameResolver` (not raw container name).
6. Mark the 5 docker-passthrough endpoints as deprecated for 1 release behind a feature flag; delete in the following release.

**Acceptance:** `grep -rn "/api/v1/admin/container" nui/manager/static/v3/` returns 0 hits; Telegram `/restart s2_zvwap_strategy` works.

**Effort: 4d.** Justification: 1d for resolver + endpoints; 1d for JSX migration; 1d for Telegram bot; 1d for feature-flag + deprecation cycle.

### 4.2 DB changes

#### 4.2.1 ONE canonical DSN resolver: `nui/sdk/dsn.py::resolve_dsn(kind)`

**Citation:** AUD-025 VERIFIED HIGH — **≥22 distinct resolvers** (audit underclaimed; was 13). L2-01; FM-02. Incident already fired (2026-05-18 S3 restart loop, `feedback_pg_dsn_resolution.md`).

**Design:**

```python
# nui/sdk/dsn.py
from typing import Literal

DsnKind = Literal["strategy", "trading_ops", "marketdata"]

def resolve_dsn(kind: DsnKind) -> str:
    """Resolve PG DSN for the given purpose. Raises RuntimeError on empty/missing."""
    # 1. Try kind-specific *_DSN_FILE secret-mount.
    # 2. Try kind-specific *_DSN env var.
    # 3. Try generic POSTGRES_DSN_FILE / DATABASE_URL as last resort.
    # 4. Validate format (postgres://...).
    # 5. RAISE on empty/missing. NEVER return "".
```

**Steps:**
1. Ship `nui/sdk/dsn.py` with `resolve_dsn()` + unit tests + the deprecation shim re-exports for back-compat (`read_pg_dsn = resolve_dsn` for the in-flight callers in `strategies/shared/universe_discovery.py:31-53`).
2. Migrate the 22 callers one by one (single-line PR per caller, or batch by service):
   - **NT-V3:** `nui/manager/db.py:48-49`, `nui/manager/upnl_stream.py`, `nui/manager/pg_endpoints.py`, `nui/manager/pg_trades.py`, `nui/sdk/pg_healer.py`, `nui/sdk/pg_trade_writer.py`, `ops/telegram-relay/queries.py`, `ops/telegram-relay/commands_writer.py`, `ops/telegram-relay/pg_live_trades.py`, `ops/health-monitor/health_monitor.py`, `ops/binance-data-updater/scripts/scan_marketdata_gaps.py` (per NT-V3 `df6d418`).
   - **Strategies repo:** `strategies/shared/universe_discovery.py`, `strategies/shared/circuit_breaker.py`, `strategies/shared/log_truth.py`, per-strategy local `_read_pg_dsn()` shims in S1/S6/S7/S11.
3. CI test asserting only ONE function named `resolve_dsn` (or its sanctioned aliases) exists in non-test source:
   ```
   tests/test_dsn_canonical.py:
     assert len(grep_resolve_dsn_definitions()) == 1
   ```
4. CI test asserting no module-local `_read_pg_dsn` / `_get_dsn` / `_pg_strategy_dsn` definitions outside `nui/sdk/dsn.py`.

**Acceptance:** `grep -rn "POSTGRES_DSN_FILE\|TRADING_OPS_DSN_FILE\|pg_strategy_dsn" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"` shows uses confined to `dsn.py` + its tests; `resolve_dsn` raises `RuntimeError` on empty.

**Effort: 2d.** Justification: 0.5d ship the resolver + tests; 1d migrate the 22 callers (mechanical); 0.5d CI guard.

#### 4.2.2 Real migrations: install Alembic + `schema_migrations` ledger

**Citation:** AUD-021 HIGH (init-db.sh swallows failures) + AUD-023 HIGH (no applied-versions ledger; 33 init scripts confirmed live, audit said 36, docs say 28); FM-12; L2-04, L2-05 ACCIDENTAL.

**Steps:**
1. Add `postgres/init/00a_schema_migrations.sql`:
   ```sql
   CREATE TABLE IF NOT EXISTS schema_migrations (
     filename     TEXT PRIMARY KEY,
     applied_ts   TIMESTAMPTZ NOT NULL DEFAULT now(),
     checksum     TEXT NOT NULL
   );
   ```
2. Append to every existing init file:
   ```sql
   INSERT INTO schema_migrations(filename, checksum)
   VALUES ('NN_<name>.sql', md5(pg_read_file_at_init_time))
   ON CONFLICT (filename) DO NOTHING;
   ```
3. Harden `init-db.sh`:
   - Switch to `-v ON_ERROR_STOP=1`.
   - Drop `> /dev/null 2>&1` and the `|| { echo warning; }` swallow block.
   - Bubble errors via `set -e` so docker-compose surfaces them as a fail-up.
4. Add Alembic skeleton at `nui/db/alembic/` for new schema changes going forward. Bake `001_baseline.py` from the current state via `alembic revision --autogenerate`. Existing 33 SQL files remain the canonical history; Alembic is forward-only.
5. Gate boot on migration freshness:
   - Add a startup check in `nui/manager/db.py:on_lifespan_start` that runs `alembic current` and refuses to boot if there are unapplied migrations (`alembic heads` ≠ `alembic current`).
   - Add `tests/test_pg_indexes_present.py` boot gate (defense-in-depth — verifies `uniq_live_trades_open` + other critical indexes exist).
6. Update `docs/sys_docs/ARCHITECTURE.md:694` "28 init scripts" → dynamic count (currently 33).

**Acceptance:** Re-running `init-db.sh` against a pristine PG produces a `schema_migrations` row per init file. A deliberately-broken migration causes `docker-compose up postgres` to exit non-zero. `alembic current` on a fresh deploy returns `001_baseline`.

**Effort: 3d.** Justification: 1d ledger + retrofit existing inits; 1d Alembic skeleton + baseline; 0.5d boot-time gate; 0.5d CI + docs.

#### 4.2.3 Single-writer-per-table for `live_trades`, `order_events`, `metadata`

**Citation:** AUD-019 CRITICAL VERIFIED (4 OS processes, 57 mutation sites on `live_trades`); AUD-022 (50-column table; column-drift); FM-15 #4 ranked. L2-02 ACCIDENTAL-BUT-SUNK.

**Design end-state:** Bridge owns `INSERT/UPDATE/DELETE` on `live_trades`, `order_events`, `metadata`. SDK `PgTradeWriter` becomes a MessageBus publisher that enqueues a `nui_commands` row. Manager force-close + dismissal + capability-flag endpoints queue too. `pg_healer` retires (its cleanup logic moves into the bridge's `_reconcile_open_pg_against_canonical` cycle).

**The 27 sites to redirect** (enumerated from AUD-019 + L1-06 + L2-02):

| # | Site | Current operation | New routing |
|---:|---|---|---|
| 1-3 | `manager.py:1649, :5271, :5308` | `UPDATE / DELETE live_trades` | Queue `nui_commands(op='update_live_trade', payload=...)` |
| 4-7 | `manager.py:2275, 2656` + 2 helpers | force_exit, dismissal | Already queued via `nui_commands` — keep |
| 8-10 | `manager.py: ~5 metadata UPDATEs` | `UPDATE metadata` for capability flags | Queue `nui_commands(op='upsert_metadata', ...)` |
| 11-15 | `nui/sdk/pg_trade_writer.py: log_trade_open/close/cancel` (5 mutation sites) | Direct INSERT/UPDATE | MessageBus publish → bridge `_on_pg_trade_event` handler |
| 16-19 | `nui/sdk/pg_healer.py` (4 healing sites) | Direct UPDATE of orphans | Bridge `_reconcile_open_pg_against_canonical` already covers this — DELETE pg_healer entirely |
| 20-21 | `ops/telegram-relay/commands_writer.py:109, 137` | `INSERT nui_commands` | Keep — telegram writes commands, bridge consumes |
| 22-24 | CDC handler `order_events.py`, `position_events.py` ad-hoc inserts (AUD-033) | Direct INSERT | Route through bridge `_on_cdc_event` |
| 25-27 | Per-strategy `live_trades` writes in shared mixins (`sl_gate_mixin.py`, etc.) | Mostly already-via-bridge; audit verify | Confirm via grep + tests |

**Steps:**
1. Land the `nui_commands` consumer side-effects in the bridge for `update_live_trade` and `upsert_metadata` ops (new handler methods).
2. Migrate manager writes to queue (3 manager sites + 5 metadata UPDATEs).
3. Migrate SDK `PgTradeWriter` to MessageBus publisher (the highest-risk move — hot path).
4. Delete `pg_healer.py` (consolidated into bridge cycle).
5. CI grep gate: `tests/test_single_writer_live_trades.py`:
   ```
   assert grep_count("INSERT INTO live_trades|UPDATE live_trades|DELETE FROM live_trades",
                     exclude=["strategies/shared/nui_bridge_actor.py", "tests/"]) == 0
   ```
6. Migration: backfill any in-flight `nui_commands` rows; soak for 24h before retiring pg_healer.

**Acceptance:** Grep returns hits only inside `strategies/shared/nui_bridge_actor.py`. SDK no longer holds a write connection. `docker stop nt-v3-pg-healer` (if it existed as separate container) succeeds without trade impact.

**Effort: 5d.** Justification: 1d new bridge handlers + tests; 1d manager migration; 1d SDK MessageBus migration; 1d pg_healer retirement + soak; 1d CI + docs. **This is the riskiest item in Option A** — it touches the hot path and requires the soak. Acknowledged as L effort in AUD-019.

#### 4.2.4 Delete unused `pg_notify('force_exit')` channel definition

**Citation:** AUD-007 + L2-09 partial (the queue is essential; the dead LISTEN side is accidental). Already implicit in §4.1.3 but called out separately because it touches the DB layer (channel registration in initial SQL).

**Steps:**
1. Drop any `LISTEN`-channel registration SQL from init scripts.
2. Drop any pg_notify trigger functions that reference `force_exit` channel name.
3. Confirm via `psql -c "SELECT * FROM pg_listening_channels()" \pset format=unaligned`.

**Effort: 0.5d.** Bundled with §4.1.3.

#### 4.2.5 Add `op_id` UNIQUE constraint to `nui_commands` (idempotency)

**Citation:** AUD-049 MED VERIFIED (3 INSERT sites, no UNIQUE constraint, no `op_id`); L2-09; FM-10 partial.

**Steps:**
1. Migration: `ALTER TABLE nui_commands ADD COLUMN op_id TEXT; CREATE UNIQUE INDEX uniq_nui_commands_op_id ON nui_commands(op_id) WHERE status IN ('pending', 'processing');`
2. Backfill existing rows with random `op_id` suffix.
3. Both writers compute `op_id = sha256(strategy_id + command + sorted_payload_json + floor(ts / 5_seconds))` — 5-second collision window matches the operator "double-click within 5s" reproducer.
4. Reproducer test: `tests/test_nui_commands_idempotency.py`.

**Acceptance:** Operator double-click within 5s produces one `nui_commands` row, not two.

**Effort: 1d.**

### 4.3 Strategy wiring changes

#### 4.3.1 `forbid_unknown_fields=True` on every Config subclass — **the highest-leverage fix in the audit**

**Citation:** AUD-035 CRITICAL VERIFIED ("single highest-leverage fix in the audit"); L3-04 ACCIDENTAL; FM-01 #2 ranked. Zero subclasses across both repos currently set this.

**Files to edit (every `StrategyConfig` subclass):**

| File | Class | Current declaration |
|---|---|---|
| `strategies/S1/S1_V1C_Binance/VisionDonchian_NT.py` | `VisionDonchianConfig` | `class VisionDonchianConfig(NautilusConfig): ...` |
| `strategies/S1/S1_V12_Bidir_Binance/VisionDonchianV12Bidir_NT.py` | `VisionDonchianV12BidirConfig` | same |
| `strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py` | `ZvwapStrategyConfig` | same |
| `strategies/S3/S3_MacheteV8B_Binance/MacheteV8B_NT.py` | `MacheteV8BConfig` | same |
| `strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py` | `RalliV1Config` | same |
| `strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py` | `ElliotV5HO_30mConfig` | same |
| `strategies/S6/S6_AdaptiveTrendV11_HO_Binance/AdaptiveTrendV11_NT.py` | `AdaptiveTrendV11Config` | same |
| `strategies/S7/S7_VisionDonchand_Binance/VisionDonchand_NT.py` | `VisionDonchandConfig` | same |
| `strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py` | `ElliotV5HO_5mConfig` | same |
| `strategies/S11/S11_ns4dca_Binance/NS4DCA_NT.py` | `NS4DCAConfig` | same |

**Per-file edit (1-line change):**

```python
# Before:
class ZvwapStrategyConfig(NautilusConfig):
    ...

# After:
class ZvwapStrategyConfig(NautilusConfig, forbid_unknown_fields=True):
    ...
```

**Pre-flight (mandatory before flipping the flag):**
1. Dry-run validator against all 10 live YAMLs to surface latent typos: `python -m strategies.shared.validate_yamls --strict`.
2. Fix any uncovered typos before merging the `forbid_unknown_fields` PR (so the merge doesn't crash live strategies).

**CI guard:** `tests/test_yaml_typo_loud_fail.py` — parametrized over all 10 strategies; injects a known typo (e.g. `g1_enable: true` for `g1_enabled: true`); asserts boot raises with a message naming the offending key.

**Acceptance:** Misspelling any YAML key under `strategy:` raises at strategy boot with a message naming the field; CI catches future drift.

**Effort: 1d** (0.5d dry-run sweep + fix; 0.5d flag flip + CI gate).

#### 4.3.2 Collapse `strategy_id` from 5 places to 2

**Citation:** AUD-040 HIGH VERIFIED; L3-01; FM-03 (AUD-051 firing now via health divergence).

**Today's 5 sources (must agree):**
1. Compose `environment.NAUTILUS_UI_STRATEGY_ID` (overlay env)
2. Compose `labels.nautilus.strategy_id`
3. Strategy YAML `nui.strategy_id`
4. Dataclass `nui_strategy_id` default
5. PG `strategies.id` row (initial SQL seed + runtime UPSERT)

**Option A's 2 sources (collapsed):**
1. **Overlay env `NAUTILUS_UI_STRATEGY_ID`** (canonical; set once per strategy in `strategies.d/<alias>.yml`)
2. **PG `strategies` row** (UPSERTed at runtime by the strategy on boot; derived from the env)

**Dropped:**
- YAML `nui.strategy_id` — removed from `strategy_config.yaml` for all 10 strategies; runner overrides via env at config-build time.
- Dataclass `nui_strategy_id` default — removed; field is now non-default (required from env-injected overlay).
- Init SQL seed of `strategies.id` rows — strategies UPSERT on `on_start`.

**Label** stays (it's the discovery mechanism per `L4-07`), but it's set from the same env var in the overlay file (one `${NAUTILUS_UI_STRATEGY_ID}` substitution).

**Steps:**
1. Add CI test `tests/test_w_strategy_id_agreement.py`:
   ```python
   for overlay in glob("strategies.d/*.yml"):
       y = yaml.safe_load(overlay)
       sid_env = y["services"][...]["environment"]["NAUTILUS_UI_STRATEGY_ID"]
       sid_lbl = y["services"][...]["labels"]["nautilus.strategy_id"]
       assert sid_env == sid_lbl, f"{overlay}: env={sid_env} != label={sid_lbl}"
   ```
2. Drop the 3 redundant sources strategy-by-strategy (1 commit per strategy or one batch commit).
3. Test the runner overrides the dataclass `nui_strategy_id` from env even when the YAML doesn't carry the key.

**Acceptance:** CI passes; live PG `strategies.id` matches overlay env for all 10 strategies; deleting YAML key + dataclass default does not break boot.

**Effort: 1d** (0.5d CI test; 0.5d migration across strategies + dataclasses).

#### 4.3.3 Auto-derive YAML keys from dataclass

**Citation:** AUD-039 HIGH VERIFIED (S2 dataclass 36 fields, YAML 25, runner reassigns 7, 11 silent on defaults); L3-02 ACCIDENTAL.

**Design:**
- Dataclass remains the source of truth.
- YAML is human-edited but auto-derivable: `python -m strategies.shared.dump_defaults strategies.S2.S2_ZvwapStrategy_Binance.ZvwapStrategy_NT:ZvwapStrategyConfig` emits a YAML snippet with every field + default + type comment.
- CI test asserts `set(yaml_keys_under_strategy) ⊆ set(dataclass_fields)` for every live strategy. Combined with `forbid_unknown_fields=True` (§4.3.1), this gives bidirectional equivalence.

**Steps:**
1. Ship `strategies/shared/dump_defaults.py` with `python -m` entrypoint.
2. Ship `tests/test_yaml_dataclass_equivalence.py` (per-strategy parametrized).
3. Run the dump tool to regenerate each `strategy_config.yaml` (operator review per strategy — diff should be small if YAMLs are already well-formed).

**Acceptance:** YAML key set ⊆ dataclass field set for every strategy; CI fails on drift.

**Effort: 2d** (1d tool + tests; 1d sweep + per-strategy review).

#### 4.3.4 Rewrite `setup-host-dirs.sh` as overlay-glob autodiscovery

**Citation:** AUD-037 CRITICAL VERIFIED **FIRING NOW** (6 of 10 strategy log dirs `root:root`; `logs/s2-zvwap-strategy/` empty after 4 days); L3-09; FM-05.

**Today:** `scripts/setup-host-dirs.sh:68-71` hardcodes `s1-vd s1-vd-v12-bidir at-v11-ho ns4dca`.

**Option A rewrite:**

```bash
# scripts/setup-host-dirs.sh (after rewrite)
source "$(dirname "$0")/lib/_overlay_args.sh"
overlays=$(collect_overlay_args --exclude-example)

for overlay in $overlays; do
  alias=$(yq -r '.services | keys[0]' "$overlay" | sed 's/^nt-v3-//')
  mkdir -p "./logs/${alias}/"
  chown -R "${MGR_UID:-1000}:${MGR_GID:-1000}" "./logs/${alias}/"
done
```

**Pairs with §4.3.7 extraction of `_overlay_args.sh`** (AUD-038) — single source of overlay-glob across the 5 scripts.

**Backfill:** `sudo chown -R "$MGR_UID:$MGR_GID" logs/s{2,3,4,5,7,8}*` on the live host.

**CI test:** `tests/test_log_dirs_match_strategies.py` — fails if the YAML overlay set diverges from the on-disk dir set.

**Acceptance:** `stat -c '%U:%G' logs/*` shows `neelesh:neelesh` (or configured UID:GID) for every overlay alias; `logs/s2-zvwap-strategy/` accumulates log lines (verified by `wc -l logs/s2*/strategy.log` > 0 after 60s of strategy uptime).

**Effort: 0.5d** (script rewrite) + 0.1d (one-time chown).

#### 4.3.5 GATE_REGISTRY uniformity — CI gate

**Citation:** AUD-036 CRITICAL VERIFIED (gate cardinalities `{12, 14, 15, 16}` across 12 YAMLs; **S4 + S5 both missing `gvwap_macro_enabled`**, audit listed only S5); L3-10; FM-04.

**CI test `tests/test_w_gate_registry_uniformity.py`:**

```python
import yaml
from pathlib import Path

REGISTRY = parse_gate_registry("strategies/GATE_REGISTRY.md")  # 16 gate keys

def test_every_yaml_has_every_gate():
    for path in Path("strategies").glob("*/*/strategy_config.yaml"):
        cfg = yaml.safe_load(path.read_text())
        present = {k for k in cfg.get("strategy", {}) if k.endswith("_enabled")}
        missing = set(REGISTRY) - present
        assert not missing, f"{path}: missing {missing}"
```

**Backfill scope (per Phase-3 verification):**
- **S5 needs 4 gates added:** `g7_volume_sort_enabled`, `gvwap_macro_enabled`, `gvwap_dev_enabled`, `gvwap_width_enabled` (all `false` defaults preserve current behavior).
- **S4 needs 2 gates added:** `g7_volume_sort_enabled`, `gvwap_macro_enabled` (the latter was missed in the original audit).

**Acceptance:** `grep -c '_enabled' strategy_config.yaml` returns the same number for every live strategy.

**Effort: 1d** (0.5d test; 0.5d backfill + per-strategy review).

#### 4.3.6 MRO + signature snapshot tests

**Citation:** AUD-006 PARTIALLY-VERIFIED MED + AUD-047 HIGH VERIFIED; L3-11; FM-08 + FM-11.

**Two tests in one PR:**

**Test 1: `tests/test_mixin_mro_canonical.py`** — extends the existing `test_mixin_mro.py`:
```python
CANONICAL_MRO = (
    "OrderLifecycleMixin",
    "PositionMetadataMixin",
    "SLGateMixin",
    "DailyPnLKillMixin",
    "Strategy",
)

@pytest.mark.parametrize("strategy_class", LIVE_STRATEGY_CLASSES)
def test_canonical_mro(strategy_class):
    mro_names = [c.__name__ for c in strategy_class.__mro__]
    for canonical in CANONICAL_MRO:
        assert canonical in mro_names, f"{strategy_class}: missing {canonical}"
    # Check order
    indices = [mro_names.index(c) for c in CANONICAL_MRO]
    assert indices == sorted(indices), f"{strategy_class}: MRO order wrong"
```

**Test 2: `tests/test_shared_mixin_signatures.py`** — snapshot signatures:
```python
SNAPSHOT_PATH = Path("tests/snapshots/mixin_signatures.json")

def test_signature_snapshot():
    actual = {}
    for cls in (SLGateMixin, PositionMetadataMixin, OrderLifecycleMixin, DailyPnLKillMixin):
        for name, method in inspect.getmembers(cls, predicate=inspect.isfunction):
            if not name.startswith("_") or name in PUBLIC_HOOKS:
                actual[f"{cls.__name__}.{name}"] = str(inspect.signature(method))
    expected = json.loads(SNAPSHOT_PATH.read_text())
    assert actual == expected, "Mixin signature drift — bump snapshot or fix callers"
```

**`PUBLIC_HOOKS`** explicitly includes `_sl_on_btc_bar`, `_sl_observe_close`, `_force_exit`, `_daily_kill_check`, `_olm_on_order_*` — the cross-strategy contract surface (per `feedback_sl_on_btc_bar_signature.md`).

Pre-commit hook fails if a signature changes without an explicit snapshot-bump.

**Acceptance:** Renaming `_sl_observe_close` → `_sl_observe_X` without bumping the snapshot fails CI in the mixin PR (catches FM-11 before it ships).

**Effort: 2d** (1d MRO test + retrofits across 4 outlier strategies; 1d signature snapshot + pre-commit hook).

#### 4.3.7 Extract `scripts/lib/_overlay_args.sh::collect_overlay_args`

**Citation:** AUD-038 HIGH VERIFIED (5 copy-pasted glob loaders); L3-09 adjacent.

**Steps:**
1. Create `scripts/lib/_overlay_args.sh` with `collect_overlay_args(--exclude-example|--include-example)`.
2. Source from `start.sh:60-63`, `stop.sh:13`, `restore.sh:54`, `emergency-restart.sh:39`, `preflight.sh:99-101`, and the rewritten `setup-host-dirs.sh` (§4.3.4).
3. Remove the raw `for f in strategies.d/*.yml` loops from those 5 scripts.

**Acceptance:** `grep -rn 'strategies\.d/\*\.yml' scripts/` returns only `scripts/lib/_overlay_args.sh`.

**Effort: 1d.**

### 4.4 System architecture changes

#### 4.4.1 Delete `NT-V3/strategy_actor/shared/` orphan tree (11,330 LoC) + update 4 platform docs

**Citation:** AUD-001 CRITICAL VERIFIED + AUD-NEW-A HIGH VERIFIED; L4-09 / L2-07 ACCIDENTAL (biggest pure dead-code mass).

**Steps (single PR, atomically):**
1. Delete `/home/neelesh/NT-V3/strategy_actor/` recursively (25 .py files, 11,330 LoC).
2. Collapse `manager.py:91-100`:
   ```python
   # Before (2-tier try/except that both fail in production):
   try:
       from strategies.shared.symbol_normalization import normalize_logical_symbol
   except ImportError:
       try:
           from strategy_actor.shared.symbol_normalization import normalize_logical_symbol
       except ImportError:
           normalize_logical_symbol = _fallback_normalize_logical_symbol

   # After (single import; one ImportError handler with WARNING log):
   try:
       from strategies.shared.symbol_normalization import normalize_logical_symbol
   except ImportError as e:
       log.warning("falling back to inline _fallback_normalize_logical_symbol: %s", e)
       normalize_logical_symbol = _fallback_normalize_logical_symbol
   ```
3. Bake `strategies/shared/symbol_normalization.py` into the manager image at build time:
   - Dockerfile: `COPY ../Nautilus_Strategies/strategies/shared/symbol_normalization.py /app/nui/sdk/symbol_normalization.py`
   - Or use the bind-mount that already exists for runtime (manager container has `/app/strategies/` mounted; the only-import-from-strategies path then resolves at runtime — confirm via `docker exec`).
4. Move `tests/test_nui_bridge_race_guard.py` to `Nautilus_Strategies/strategies/shared/tests/` (where the real bridge lives).
5. Update 4 platform docs in the same PR:
   - `docs/sys_docs/ARCHITECTURE.md:141-145` — remove `strategy_actor/` from the tree diagram.
   - `docs/STRATEGY_DEPLOYMENT.md:58, :92-93` — remove "must agree" with orphan; describe bind-mount as the single sync.
   - `docs/SDK_INTEGRATION.md:658` — point at canonical `Nautilus_Strategies/strategies/shared/` path.
6. CI gate: `tests/test_no_orphan_imports.py`:
   ```python
   assert grep_count("from strategy_actor", root="/home/neelesh/NT-V3") == 0
   ```

**Acceptance:** `grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"` returns 0 hits; manager UI still renders symbol-normalized names correctly; no audit cite refers to `strategy_actor/`.

**Effort: 1d** (atomic PR; majority of the work is verifying the 4 doc edits + the test move). Acknowledged as S effort in AUD-001.

#### 4.4.2 Lint banning bare `except ImportError: pass`

**Citation:** AUD-048 MED VERIFIED (**76 silent fallback sites**; **17 in `manager.py` alone**, audit said 13, grew by 4); L1-05 / L4-06 ACCIDENTAL; FM-16.

**Design:**
- Add a custom Ruff rule (`ANN_IMPORT_LOG_REQUIRED`) or a simple pre-commit check that disallows `except ImportError: pass` and `except ImportError: <variable> = <fallback>` without a `log.warning(...)` accompanying call within the except block.
- 76 sites become explicit fall-through with a WARNING log, OR get replaced by a single canonical import (the §4.4.1 orphan deletion eliminates the largest cluster — the dual-tier `strategies.shared.X` vs `strategy_actor.shared.X` fallbacks).

**Steps:**
1. Ship the lint rule.
2. Run a one-shot sweep over the 76 sites. For each:
   - If the ImportError is a real layout-tolerance hedge (e.g. `from .auth import X` vs `from auth import X`): collapse to one canonical shape; delete the fallback.
   - If the ImportError is a feature-flag (e.g. optional plugin): add a `log.warning(f"{plugin} unavailable: {e}")` companion.
3. CI enforces going forward.

**Acceptance:** `grep -c "except ImportError" $(find . -name "*.py" -not -path "*/nautilus_core/*" -not -path "*/__pycache__/*" -not -path "*/tests/*")` ≤ 5 (or 0 if the orphan delete + canonical import collapse all 17 manager sites).

**Effort: 1d** (0.25d lint rule; 0.75d sweep + verify).

#### 4.4.3 Shared instrument provider sidecar — Phase A.4 optional

**Citation:** AUD-046 HIGH VERIFIED **FIRING NOW** (`s4-ralli-v1` + `s1-vd-v12-bidir` zombies; 4,287 `-1003` lines in 24h); FM-06 #3 ranked; L4-04 ESSENTIAL container model + ACCIDENTAL fan-out.

**Design:**
- One container (`nt-v3-instrument-provider`) loads Binance instruments once via `InstrumentProviderConfig(load_all=True)`.
- Serves to N strategy containers via either:
  - **gRPC** (`instrument_provider.proto` with `GetInstrument(sid) → Instrument`); strategies use a thin client.
  - **Local socket / shared volume** (writes `instruments.parquet` periodically; strategies `load_ids=[]` and read from parquet).
- Strategy containers start with `InstrumentProviderConfig(load_ids=[<their universe>])` against a local cache, eliminating the simultaneous /exchangeInfo fan-out.

**Trade-offs:**
- Adds 1 new container to manage (small cost).
- Eliminates the cold-restart -1003 storm class entirely.
- Loose-coupling: if the sidecar is down, strategies fall back to direct `load_ids` against Binance (today's behavior post-`a0df29d`).

**Recommendation:** Land in Phase A.4 (optional, week 7). The interim mitigation already in place (per-strategy stagger 60s→300s, `load_ids` scoping per NS `2bb2a62`/`2dbc5e9`) is sufficient to keep the fleet operational; the sidecar is the long-term fix.

**Effort: 3d** (1.5d sidecar build + parquet writer; 0.5d strategy client integration; 1d soak).

---

## 5. New lifecycle (after Option A) — concrete walk-through

Adding a new strategy `sX_my_new_thing`:

1. **Copy template**
   ```
   cp -r strategies/demo_strategy strategies/S<N>/S<N>_MyNewThing_Binance/
   ```
   — 1 step; per `STRATEGY_AUDIT_2026_05_18.md`, `demo_strategy/` is the canonical template post-2026-05-18.

2. **Edit code + YAML**
   - Rename class in `MyNewThing_NT.py`.
   - Edit `strategy_config.yaml` values (universe, gates, timeframe).
   - 1 step; mechanical search-replace.

3. **Add overlay**
   ```
   cat strategies.d/_TEMPLATE.yml.example > strategies.d/sX-my-new-thing.yml
   ```
   - Edit `<alias>` to `sX-my-new-thing`.
   - Edit `NAUTILUS_UI_STRATEGY_ID` and `labels.nautilus.strategy_id` to the same value.
   - 1 step.

4. **Start**
   ```
   ./scripts/start.sh sX-my-new-thing
   ```
   The script (post-Option A):
   - `setup-host-dirs.sh` autodiscovers the overlay; creates `logs/sX-my-new-thing/` with correct ownership.
   - `preflight.sh` validates:
     - YAML against dataclass (`forbid_unknown_fields=True` errors loudly on typos).
     - 5-mixin MRO snapshot test passes.
     - Mixin signature snapshot test passes.
     - GATE_REGISTRY uniformity (all 16 gate toggles present in the new YAML).
     - `strategy_id` agreement (overlay env == label == PG row after UPSERT).
     - Alembic `current` is at head; no pending migrations.
   - `docker compose up -d nt-v3-sX-my-new-thing` ramps the container.

5. **Crash? Loud error, single root cause:**
   - `forbid_unknown_fields=True` raised on YAML typo, OR
   - Mixin signature snapshot caught the drift (calling `_sl_on_btc_bar(h, l, v, ts)` instead of `(h, l)`), OR
   - Gate-registry CI rejected the PR with missing toggle, OR
   - Alembic refused boot because a pending migration wasn't applied.
   Fix → restart. Median follow-up commits: **2–3** (not 13).

**Target invariant:** Every failure mode from FM-01, FM-03, FM-04, FM-05, FM-08, FM-09, FM-11 is now a CI gate or a loud boot error. The remaining failure modes (FM-06 instrument storms, FM-13 manager refactor pace, FM-15 single-writer migration) are either design-change-family or active migration work, and are largely orthogonal to a new strategy add.

---

## 6. Migration plan — concrete tasks ordered for incremental rollout

Each phase is parallel-safe within itself; phases are sequenced where dependencies exist. Every item is independently shippable AND reversible per the `AUDIT_..._TODO_VERIFIED.md` mandate.

### Phase A.1 (week 1–2) — Loud-fail nets and quick wins

| AUD | Item | Effort | Risk | Justification |
|---|---|---:|---|---|
| AUD-035 | `forbid_unknown_fields=True` on every Config subclass + dry-run sweep + `tests/test_yaml_typo_loud_fail.py` | 1d | LOW (mitigated by dry-run sweep) | Highest leverage in the entire audit |
| AUD-037 | `setup-host-dirs.sh` overlay autodiscovery + chown 6 dirs | 0.5d | LOW (autodiscovery mirrors `start.sh:60-63`) | Stops live log loss within one deploy |
| AUD-009 | Drop telegram-relay `_load_strategy_yaml`; route through manager `/api/v1/strategies/{sid}/metadata` | 1d | MED (relay metadata source change) | Fixes operator-visible Telegram sparse-config bug |
| AUD-040 | `tests/test_w_strategy_id_agreement.py` + drop YAML/dataclass/init-SQL sources | 1d | LOW (first run should be green per Phase 3 verification) | Removes the user's "too many places" complaint |

**Phase A.1 total: 3.5 dev-days.** Result: 3 firing-now incidents resolved (FM-01 silent drift, FM-05 log loss, FM-09 telegram sparse).

### Phase A.2 (week 3–4) — Canonical resolvers and orphan deletion

| AUD | Item | Effort | Risk |
|---|---|---:|---|
| AUD-001 + AUD-NEW-A | Delete `NT-V3/strategy_actor/` + update 4 platform docs in same PR | 1d | MED (live caller might exist; mitigation = grep + integration smoke) |
| AUD-025 | `nui/sdk/dsn.py::resolve_dsn(kind)` + migrate 22 callers + CI gate | 2d | MED (existing-callers' preference encoded via `kind` arg) |
| AUD-024 | Alembic + `schema_migrations` ledger + boot-time gate | 3d | MED (first run reapply scenario; mitigation = baseline migration verifying schema hash) |
| AUD-036 | `tests/test_w_gate_registry_uniformity.py` + add 4 gates to S5 + 2 to S4 | 1d | LOW (false defaults preserve behavior) |

**Phase A.2 total: 7 dev-days.** Result: -11,330 LoC dead code; canonical DSN; migration ledger; gate uniformity.

### Phase A.3 (week 5–6) — Manager carve + single-writer + signature tests

| AUD | Item | Effort | Risk |
|---|---|---:|---|
| AUD-002 | `manager.py` → 6 APIRouter modules (sequenced PRs) | 5d | MED (shared globals bleed; mitigation = re-export shim until carve complete) |
| AUD-019 / 021 | Single-writer-per-table for `live_trades`/`order_events`/`metadata`; 27 sites migrated | 5d | HIGH (touches hot path; SDK MessageBus migration; 24h soak required) |
| AUD-006/047 | MRO + signature snapshot tests | 2d | LOW (signature snapshot bumps may slow legitimate mixin changes — desired UX) |
| AUD-048 | Lint banning silent `except ImportError`; 76 sites swept | 1d | LOW (orphan delete cleared the largest cluster in Phase A.2) |

**Phase A.3 total: 13 dev-days.** Result: monolith → 7 files; bridge as sole writer; mixin drift caught at PR-time; silent ImportError fallbacks eliminated.

### Phase A.4 (week 7, optional) — Polish

| AUD | Item | Effort | Risk |
|---|---|---:|---|
| AUD-003 | Delete V2 dashboard + `static/vendor/` (6,290 LoC + 4.3 MB) | 1d | LOW (V3 live 4+ weeks; git is the rollback) |
| Shared instrument provider sidecar | Eliminate cold-start -1003 storm class (FM-06) | 3d | MED (new container; loose-coupled fallback to today's behavior) |
| AUD-007 | Drop dead `pg_notify('force_exit')` LISTEN + rewrite ARCHITECTURE.md §3.2 | 1d | LOW (doc + dead-code only) |
| AUD-008 | `/strategies/{sid}/lifecycle/*` + retire docker-passthrough | 4d | MED (34 v3 JSX call-sites + Telegram bot to update) |
| AUD-049 | `op_id` UNIQUE on `nui_commands` + idempotency reproducer | 1d | LOW |
| AUD-039 | `dump_defaults` tool + YAML/dataclass equivalence test | 2d | LOW (per-strategy YAML regen is mechanical) |
| AUD-038 | Extract `_overlay_args.sh` (5 callers) | 1d | LOW |
| AUD-028 | Rewrite manager SQL to native `%s` placeholders; delete `_translate_sql` | 1d | LOW |

**Phase A.4 total: 14 dev-days.** Result: polish, dead-code, design-cleanups, instrument storm fix.

**Grand total: 37 dev-days = ~7.5 calendar weeks for one engineer at sustainable pace** (close to the prompt's "~30 dev-days = ~6 calendar weeks" target — adds Phase A.4 polish and the instrument provider sidecar). Cut Phase A.4 entirely if budget-constrained: core Option A delivers in **~24 dev-days = ~5 weeks**.

---

## 7. What this preserves

| Preserved invariant | Evidence |
|---|---|
| BYOS plug-in mandate intact | Zero NT-V3 platform commits required to add a strategy after Phase A.1; the 4-strategy 2026-05-17 add (`00_journey_today.md §1.1`) would today land with 0 follow-up framework commits. |
| Container-per-strategy topology unchanged | No changes to `docker-compose.yml` strategy service blocks (only adds optional `nautilus.monitor=true` label per AUD-041). |
| Mixin stack unchanged (only stabilised) | 5-mixin MRO canonical contract unchanged; signature snapshot test only enforces today's contract. |
| Operator's existing mental model survives | The 4-step `cp → edit → overlay → start` ritual is what operators already do; Option A removes the firefighting tail, not the ritual. |
| Manager + bridge as separate processes | Per `WS3_OPTION_E_PLAN.md §0.2`; manager carve into 6 routers does not collapse processes. |
| PG / Redis / NUIBridgeActor / NT-core runtime | None of these are touched except for bug fixes (bridge gets new write-handlers; PG gets `schema_migrations` + `op_id`). |
| `strategies.d/` overlay seam | Used more (autodiscovery sources from it); not removed. |
| YAML + dataclass param model | Both kept; bidirectional equivalence enforced. |

---

## 8. What this sacrifices

| Sacrifice | Why acceptable |
|---|---|
| Per-strategy params still in 2 places (YAML + dataclass) | The duplication is enforced equivalent at CI-time + `forbid_unknown_fields` makes drift loud at boot-time. The cost-of-fix (collapse to a single source) is Option B/C scope. |
| Strategy code still copies an existing one; no CLI wizard | A scaffolding CLI is Option C territory; Option A's ROI is in making the existing copy-paste safe, not in eliminating copy-paste. |
| 8-files-to-add stays 8 (or 7 after telegram-relay simplification) | Each file maps to a distinct concern (strategy code, params, overlay, metadata, etc.); collapsing them requires inventing a higher-level descriptor (Option B/C). |
| The 5-input universe union (`_build_reconciliation_instrument_ids`) stays | L3-06 ESSENTIAL — each input serves a distinct product requirement (S11 SPOT explicit, dynamic discovery, symbol_map, reconciliation, market_cap filter). |
| The 4-OS-process platform topology (manager + bridge + SDK + cdc-translator) stays | Phase 7 was cancelled deliberately; multi-process gives independent failure domains per `WS3_OPTION_E_PLAN.md §0.2`. |
| The instrument-load fan-out is mitigated, not eliminated, in Phase A.1–A.3 | The shared-provider sidecar (Phase A.4) is the structural fix; interim is per-strategy stagger + `load_ids` scoping. |
| Cold-start DBV3 BLOCK_START churn (FM-18) stays | Operational tuning territory (data-updater pre-fetch); not write-time-preventable. |
| The 4 routes still use docker-socket-proxy under the hood | The abstraction is strategy-keyed; the implementation is still Docker. K8s portability is Option B/C scope. |

---

## 9. Risk register

| Change | Could break | Mitigation | Acceptance test |
|---|---|---|---|
| AUD-035 `forbid_unknown_fields=True` | Existing YAMLs with latent typos crash at boot on the merge | Dry-run validator across all 10 live YAMLs first; fix uncovered typos before flag flip | `python -m strategies.shared.validate_yamls --strict` green pre-merge |
| AUD-037 setup-host-dirs autodiscovery | Wrong chown leaves logs unwritable | Mirror semantics from `start.sh:60-63` (already trusted by operator) | `tests/test_log_dirs_match_strategies.py` + manual `stat` verification |
| AUD-009 drop `_load_strategy_yaml` | Relay surfaces metadata before strategy UPSERTs PG row | Relay falls back to "registering..." message; per-strategy backfill of 7 metadata keys before flip | `tests/test_telegram_strategy_config_nonsparse.py` |
| AUD-040 collapse strategy_id 5→2 | Mid-migration mismatch between live PG and new sources | One strategy at a time; CI test enforces; rollback = re-add the YAML key (5-min revert) | `tests/test_w_strategy_id_agreement.py` |
| AUD-001 delete orphan + update 4 docs | A live caller that grep missed | Run full unit + integration suites + Playwright UI smoke before merge | `tests/test_no_orphan_imports.py` + 24h post-merge soak |
| AUD-025 single DSN resolver | Different sites had different secret preferences | `kind` arg encodes the historical preference per site; back-compat aliases for 1 release | `tests/test_dsn_canonical.py` |
| AUD-024 Alembic + ledger | First run after install may try to re-apply files in wrong order | Baseline migration verifies current schema matches expected hash before marking ledger | Soak on staging cluster before prod; `alembic current` matches expected head |
| AUD-002 manager.py carve | Route ordering / global-state references bleed across modules | Single-PR-per-router; shared globals re-exported from `manager.py` until all routes moved | Existing public + admin endpoint smoke suite per PR |
| AUD-019 single-writer-per-table | Loss of SDK advisory-lock optimization on hot path | Bridge already runs `_reconcile_open_pg_against_canonical`; `uniq_live_trades_open` partial index is in place; 24h soak before retiring pg_healer | `tests/test_single_writer_live_trades.py` + 24h post-deploy fill latency p95 |
| AUD-006/047 signature snapshot | Slows legitimate mixin signature changes by 1 snapshot-bump PR | That's the desired UX (cross-strategy contract changes deserve explicit attention) | `tests/test_shared_mixin_signatures.py` |
| AUD-048 lint silent ImportError | Banning the pattern may surface real broken imports | Sweep first; convert to explicit fall-through with WARNING log before enabling lint | One-shot sweep PR + lint enabled in follow-up |
| AUD-003 delete V2 dashboard | A team consumes `/v2` | Grep external runbooks + ops docs; git is the rollback (SHA in CHANGELOG) | `manager.py` has no `/v2` route post-merge |
| Shared instrument provider sidecar | Sidecar down → strategies can't load instruments | Strategies fall back to direct `load_ids` against Binance (today's behavior) on sidecar timeout | Sidecar 99% uptime soak; strategies boot green when sidecar is down |
| AUD-008 retire docker-passthrough | Container-naming runbooks break | Document alias↔container mapping during transition; keep docker endpoints under feature flag for 1 release | All 34 v3 JSX call-sites migrated; Telegram bot resolves alias |

**Highest-risk item:** AUD-019 single-writer-per-table (Phase A.3) — touches the hot path. Mitigation: stage on test cluster; 24h soak; fill-latency p95 must not regress.

---

## 10. Expected outcome (quantified)

| Metric | Today | After Option A | Source |
|---|---:|---:|---|
| Median follow-up commits per strategy add | 13 | **2–3** | `00_journey_today.md §6` baseline; target derived from removing 11 of 17 write-time-preventable families |
| Failure families firing | 17 (10 currently live) | ~4 (only design-change residuals: FM-06 partial, FM-13 active migration, FM-15 active migration, FM-18 operational) | `02_failure_modes_history.md` Top-5 table |
| `manager.py` LoC | 5,327 | ~800 + 6 × ~600 routers (~4,400 total, distributed) | AUD-002 |
| Total LoC deletion | — | **~18,200 LoC** (orphan 11,330 + V2 dashboard 6,290 + dead bridge handler 60 + zero-fan-in `gates.py` 506 + dead doc ~25 + telegram YAML ~120) | `01_complexity_inventory.md §5.B` |
| Strategy stabilisation tail (PR-to-stable) | 30+ days (none of 3 cohorts reached 7-day fix-free window) | **~3 days** (only value-tuning remains; framework-vs-strategy contract failures eliminated) | Derived: 11 preventable families × ~2.7d each |
| "Fix the framework, not the strategy" commits per add | ≥3 (e.g. `00_journey_today.md §7` lists ≥10 in 7 days for 3 cohorts) | **~0** (framework drift caught at PR-time by CI) | Direct consequence of FM-01/03/04/05/08/11 gates |
| PG DSN resolvers | ≥22 | 1 | AUD-025 |
| Silent `except ImportError` sites | 76 | ≤5 (lint enforced) | AUD-048 |
| Init SQL ledger | none | `schema_migrations` + Alembic | AUD-023 |
| Docker-passthrough endpoints | 5 | 0 (replaced by `/strategies/{sid}/lifecycle/*`) | AUD-008 |
| Live-trade writer processes | 4 | 1 (bridge) | AUD-019 |
| `nui_commands` idempotency | none | `op_id` UNIQUE | AUD-049 |

---

## 11. Verifiable acceptance criteria

The whole of Option A is "done" when ALL of the following pass:

1. **Adding a new strategy touches ≤7 files.** Demonstrable by running through §5 end-to-end on a fresh `sX` slot and counting files modified in the resulting PR.

2. **`forbid_unknown_fields=True` covers 100% of Config subclasses (CI gate).** `tests/test_yaml_typo_loud_fail.py` green; manual inspection of every `class XxxConfig(NautilusConfig, ...)` declaration.

3. **`pytest tests/test_strategy_lifecycle.py` covers all 5 invariants:**
   - YAML ⊆ dataclass field set
   - 5-mixin canonical MRO
   - Mixin signature snapshot
   - `strategy_id` 2-source agreement (overlay env == label; PG UPSERT matches)
   - GATE_REGISTRY uniformity (every gate toggle present in every YAML)

4. **Median PR-to-stable for a new strategy ≤ 7 days** (measured via git timestamps over the next 3 adds; "stable" = 7-day fix-free window with no `fix:` commits touching the strategy or shared/framework code attributable to the add).

5. **CI gates listed below are green and required for merge:**
   - `tests/test_yaml_typo_loud_fail.py`
   - `tests/test_log_dirs_match_strategies.py`
   - `tests/test_w_strategy_id_agreement.py`
   - `tests/test_w_gate_registry_uniformity.py`
   - `tests/test_shared_mixin_signatures.py`
   - `tests/test_mixin_mro_canonical.py`
   - `tests/test_dsn_canonical.py`
   - `tests/test_no_orphan_imports.py`
   - `tests/test_single_writer_live_trades.py`
   - `tests/test_pg_indexes_present.py`
   - `tests/test_nui_commands_idempotency.py`
   - `tests/test_telegram_strategy_config_nonsparse.py`
   - `tests/test_yaml_dataclass_equivalence.py`

6. **Zero `firing-now` failures from the audit's 13-row register (`AUDIT_..._VERIFIED.md §5`).** Specifically: AUD-037, AUD-009, AUD-050 resolved by Phase A.1; AUD-001, AUD-NEW-A by Phase A.2; AUD-051 indirectly by Phase A.2 (strategy_id collapse means health divergence becomes detectable).

7. **`grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py"`** returns 0 hits.

8. **`grep -rn "INSERT INTO live_trades\|UPDATE live_trades\|DELETE FROM live_trades" /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies --include="*.py"`** returns hits only inside `strategies/shared/nui_bridge_actor.py`.

---

## 12. Concrete sample artifacts (appendix)

### 12.1 Sample new strategy YAML (post-Option A)

`strategies/S12/S12_DemoStrat_Binance/strategy_config.yaml`:

```yaml
# Auto-derived from DemoStratConfig dataclass via `python -m strategies.shared.dump_defaults`.
# DO NOT add keys outside the dataclass — forbid_unknown_fields=True will raise at boot.

strategy_path: "strategies.S12.S12_DemoStrat_Binance.DemoStrat_NT:DemoStrat_NTStrategy"
config_path:   "strategies.S12.S12_DemoStrat_Binance.DemoStrat_NT:DemoStratConfig"

strategy:
  # Universe + venue
  venue: BINANCE
  universe: []                # empty → PG-discovered for futures; explicit list for SPOT
  symbol_map: {}
  timeframe: "1h"

  # Production fields (no nui_strategy_id here — set in overlay env)
  nui_mode: "live"
  dry_run: false
  initial_equity: 450.0
  max_long_trades: 3
  max_short_trades: 0

  # All 16 gates — required by GATE_REGISTRY uniformity CI test
  g1_enabled: true
  g2_enabled: false
  g7_enabled: true
  g7_volume_sort_enabled: false
  g9_enabled: true
  reg_v11_enabled: true
  rc1_enabled: true
  daily_kill_enabled: true
  sl_gate_enabled: true
  s13_enabled: false
  s14_enabled: false
  gvwap_macro_enabled: false
  gvwap_dev_enabled: false
  gvwap_width_enabled: false
  hard_floor_enabled: true
  upnl_stream_enabled: false   # AUD-009 wave: opt-in only

  # Strategy-specific tunables (these MUST match dataclass fields)
  ewo_low_divisor: 100.0
  ewo_high_divisor: 50.0
  awesome_period_short: 5
  awesome_period_long: 34
  # ... (every other dataclass field; CI fails if any field is absent)

  # G2 thresholds — typed dict with non-empty default
  g2_thresholds:
    bull: 0.65
    bear: 0.35
```

### 12.2 Sample new strategies.d/*.yml overlay

`strategies.d/s12-demo-strat.yml`:

```yaml
services:
  nt-v3-s12-demo-strat:
    image: nt-v3-nautilus-runner:latest
    container_name: nt-v3-s12-demo-strat
    restart: unless-stopped
    read_only: true
    environment:
      NAUTILUS_UI_STRATEGY_ID: "s12_demo_strat_binance_nt"
      STRATEGY_CONFIG_PATH: "/app/strategies/S12/S12_DemoStrat_Binance/strategy_config.yaml"
      BINANCE_MODE: "demo"
      STRATEGY_MODE: "live"
    labels:
      nautilus.strategy_id: "s12_demo_strat_binance_nt"   # CI: must match NAUTILUS_UI_STRATEGY_ID
      nautilus.monitor: "true"                            # post-AUD-041
    volumes:
      - "/home/neelesh/Nautilus_Strategies/strategies:/app/strategies:ro"
      - "./logs/s12-demo-strat:/app/logs:rw"              # autodiscovered by setup-host-dirs.sh
    secrets:
      - binance_api_key
      - binance_api_secret
      - postgres_dsn_strategy
```

### 12.3 Sample failing CI run that catches a silent-drift defect

(Scenario: developer renames `_sl_observe_close` → `_sl_observe_close_v2` in `sl_gate_mixin.py` without updating callers, identical to the FM-11 `_sl_on_btc_bar` 4-arg crash that took down S2/S3/S7/S8 for 18 hours.)

```
$ pytest tests/test_shared_mixin_signatures.py -v

============================ test session starts =============================
tests/test_shared_mixin_signatures.py::test_signature_snapshot FAILED

================================ FAILURES ====================================
___________________ test_signature_snapshot __________________________________

    def test_signature_snapshot():
>       assert actual == expected, "Mixin signature drift — bump snapshot or fix callers"
E       AssertionError: Mixin signature drift — bump snapshot or fix callers
E       assert {
E         'SLGateMixin._sl_observe_close': "(self, canon: str, close: float) -> None",
E      -  'SLGateMixin._sl_observe_close_v2': "(self, canon: str, close: float) -> None",
E      +  'SLGateMixin._sl_observe_close': "(self, canon: str, close: float) -> None",
E         ...
E       }
E       Hint: callers in S7 (preload + on_bar), S2/S3/S8 (preload) reference _sl_observe_close.
E       Either:
E         (a) bump tests/snapshots/mixin_signatures.json AND update all callers in same PR, or
E         (b) revert the rename.

============================ 1 failed in 0.43s ==============================
```

(Without this test, the rename ships and the next strategy boot raises `AttributeError: 'X' object has no attribute '_sl_observe_close'` exactly as `f489b2d` recorded on 2026-05-18.)

### 12.4 Sample boot log showing forbid_unknown_fields errors loudly

(Scenario: operator typos `g1_enable: true` instead of `g1_enabled: true` in `strategy_config.yaml`.)

```
$ docker compose up nt-v3-s12-demo-strat

nt-v3-s12-demo-strat | 2026-05-22T10:14:03Z INFO  S12-DEMO-STRAT-BINANCE-NT: starting...
nt-v3-s12-demo-strat | 2026-05-22T10:14:03Z INFO  S12-DEMO-STRAT-BINANCE-NT: loading YAML /app/strategies/S12/S12_DemoStrat_Binance/strategy_config.yaml
nt-v3-s12-demo-strat | 2026-05-22T10:14:03Z ERROR S12-DEMO-STRAT-BINANCE-NT: msgspec.ValidationError:
nt-v3-s12-demo-strat |   Object contains unknown field `g1_enable` (did you mean `g1_enabled`?)
nt-v3-s12-demo-strat |   at $.strategy
nt-v3-s12-demo-strat |   in DemoStratConfig (forbid_unknown_fields=True)
nt-v3-s12-demo-strat | 2026-05-22T10:14:03Z ERROR S12-DEMO-STRAT-BINANCE-NT.Strategy: Boot aborted — fix YAML and restart.
nt-v3-s12-demo-strat | 2026-05-22T10:14:03Z INFO  S12-DEMO-STRAT-BINANCE-NT.TradingNode: DISPOSE
nt-v3-s12-demo-strat exited with code 1
```

Compared to today's behaviour: `g1_enable: true` silently parses, `cfg.g1_enabled` falls to dataclass default (False), G1 gate silently disabled. Strategy enters during BTC bear. Discovered weeks later via backtest attribution analysis. FM-04 firing.

### 12.5 Sample passing preflight gate before strategy ramp

```
$ ./scripts/start.sh s12-demo-strat

[setup-host-dirs] discovering overlays in strategies.d/...
[setup-host-dirs] ensuring ./logs/s12-demo-strat (1000:1000)
[preflight] validating strategies.d/s12-demo-strat.yml...
[preflight]   ✓ NAUTILUS_UI_STRATEGY_ID == labels.nautilus.strategy_id
[preflight]   ✓ image tag matches running runner
[preflight] validating strategy_config.yaml...
[preflight]   ✓ YAML key set ⊆ DemoStratConfig field set
[preflight]   ✓ all 16 gates present
[preflight]   ✓ forbid_unknown_fields dry-run green
[preflight] validating mixin contract...
[preflight]   ✓ 5-mixin canonical MRO
[preflight]   ✓ mixin signature snapshot matches
[preflight] validating PG state...
[preflight]   ✓ alembic current == head (no pending migrations)
[preflight]   ✓ uniq_live_trades_open index present
[preflight] starting nt-v3-s12-demo-strat...
[+] Running 1/1
 ✔ Container nt-v3-s12-demo-strat  Started
```

---

*End of Option A redesign.*

**Cross-reference:** Option B (Strategy DSL with codegen) and Option C (Single-binary multi-strategy runtime with declarative registration) live in their own redesign docs, parallel to this one. Option A is the conservative anchor that the comparison rests against.
