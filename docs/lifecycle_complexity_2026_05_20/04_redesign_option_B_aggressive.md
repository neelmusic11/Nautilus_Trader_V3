# Option B — Aggressive but Compatible

**Date:** 2026-05-20
**Mode:** Redesign Architect — read-only on existing files, write-only on this artifact.
**Constraint envelope (preserved):** NT-core runtime; PostgreSQL; Redis; NUIBridgeActor permanent (per `WS3_OPTION_E_PLAN.md §0.2`); BYOS plug-in mandate; container-per-strategy topology; all 10 live strategies continue running during and after migration.
**Inputs:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md` (54 findings), `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md`, `00_journey_today.md` (median 13 follow-up commits per add), `01_complexity_inventory.md` (22 ACCIDENTAL + 7 SUNK + 8 ESSENTIAL items), `02_failure_modes_history.md` (17 distinct failure families, 10 firing right now).
**Philosophy delta vs Option A:** Option A patches each seam (singleton DSN, `forbid_unknown_fields=True`, CI tests). Option B **reshapes the seams** so the drift sources cease to exist. If 22 DSN resolvers is the bug, the fix is not 1 canonical resolver — it's a `Settings` singleton injected via DI such that **there is no other resolver to call**. If `strategy_id` lives in 5 places, the fix is 1 slug (the overlay filename) from which 4 others are derived. If `setup-host-dirs.sh` hardcodes 4 strategies, the script is **deleted** and the runner image self-mounts.

---

## 1. Vision

A new strategy is added by **one CLI invocation**, produces **one merge-request**, and a **median of 1–2 fix-up commits** before reaching a 7-day fix-free window. The single source of truth for any strategy fact is exactly one file (`strategies/<slot>/<name>/config.py` for params, `strategies.d/<alias>.yml` for the deploy slug, `nautilus_sdk.lifecycle` for shared behaviour). Drift between sources is **structurally impossible** — not merely caught by CI tests — because the drift seams have been removed.

Concretely, this means:

- **One dataclass schema per strategy.** YAML is generated from the dataclass; overrides re-validate against the dataclass; YAML keys that are not in the dataclass cause a loud boot failure. (kills FM-01 silent YAML drift; AUD-035 P0; complexity L3-02 + L3-04)
- **One DSN.** A `Settings` singleton constructed once at boot via dependency injection. Every PG-using callable receives `Settings` or `Settings.pg_dsn` — there is no `os.environ.get("POSTGRES_DSN")` anywhere in the platform tree (banned by lint). (kills FM-02; AUD-025; complexity L2-01)
- **One strategy_id.** The slug `strategies.d/<alias>.yml` (without `.yml`) IS the id; the dataclass `nui_strategy_id`, the env var, the PG row, the docker label are all derived at boot. (kills FM-03; AUD-040; complexity L3-01)
- **Two lifecycle layers, not five.** `from nautilus_sdk import StrategyBase` replaces the 5-mixin MRO. SLGate, DailyPnLKill, FuturesRisk, PositionMetadata become **composed** sub-services on `StrategyBase`, configured by the dataclass. (kills FM-08 + FM-11; AUD-006 + AUD-047; complexity L3-11)
- **Six manager sub-apps.** `manager.py` becomes `app.py` (~150 LoC, lifespan + middleware only). Six FastAPI sub-apps (`manager-auth`, `manager-strategies`, `manager-trades`, `manager-admin`, `manager-sse`, `manager-system`) mounted at the top level. (kills FM-13 monolith blast radius; AUD-002; complexity L1-01)
- **Shared instrument-provider sidecar.** One `nt-v3-instrument-provider` container loads Binance instruments once at boot, serves them via gRPC. Strategy containers never call `InstrumentProviderConfig(load_all=True)`. (kills FM-06 cold-start -1003 storms; AUD-046; complexity L4-04 cost-side)
- **One command socket.** Delete the dead `pg_notify('force_exit')` LISTEN handler and the `ARCHITECTURE.md §3.2` doc-fiction; SDK PG-polling of `nui_commands` is the single canonical path. (kills FM-10; AUD-007; complexity L1-04)
- **Alembic migrations with boot-time freshness gate.** Container refuses to start if `head` ≠ applied. Replaces silent `init-db.sh`. (kills FM-12; AUD-021 + AUD-023; complexity L2-04 + L2-05)
- **`ntv3` CLI.** `ntv3 strategy new`, `ntv3 strategy validate`, `ntv3 strategy deploy` replace 8-file manual scaffold + 6 CI tests + `setup-host-dirs.sh` + `start.sh` ramp. (kills FM-05 and the 8 → ~4 file delta; AUD-037; complexity L3-07 + L3-09)

These nine moves together convert the median "13 follow-up commits in 4 days" (per `00_journey_today.md §1.1`) into "1–2 follow-up commits within one day".

---

## 2. Constraint envelope — what stays vs. what changes

### 2.1 Kept (non-negotiable)

| Element | Why preserved | Cite |
|---|---|---|
| NT-core runtime (vendored 1.224.0) | Replacing = writing a trading platform from scratch | `01_complexity_inventory.md` L4-03 ESSENTIAL |
| PostgreSQL as state backbone | All trade history, ownership, audit logs live there | `WS3_OPTION_E_PLAN.md §0.2` |
| Redis MsgBus | NT-core CDC translator publishes via Redis; bridge consumes from Redis | `WS3_OPTION_E_PLAN.md §0.2` rationale 4 |
| NUIBridgeActor permanent | Phase 7 cancelled 2026-05-03; 6-reason architectural decision | `01_complexity_inventory.md` L4-02 ESSENTIAL |
| BYOS plug-in mandate | Zero platform commits per strategy add | `01_complexity_inventory.md` L3-07 ESSENTIAL |
| Container-per-strategy | Independent failure domains; user-mandated | `01_complexity_inventory.md` L4-04 ESSENTIAL |
| Two-repo split (NT-V3 + Nautilus_Strategies) | Independent git lifecycles; explicit user mandate | `feedback_strategies_separate_repo.md`; L4-05 ESSENTIAL |
| Bind-mount strategies into runner image | Strategy code never enters the platform image; live reload | `STRATEGY_DEPLOYMENT.md` |
| 5 universe-input union (explicit + PG-discovered + symbol_map + reconciliation + market_cap) | Each serves a distinct product requirement | L3-06 ESSENTIAL |

### 2.2 Reshaped (Option B scope)

| Today | Option B | Audit/FM linkage |
|---|---|---|
| YAML + dataclass + PG seed + runtime UPSERT (4 declarations of per-strategy params) | Dataclass-as-source-of-truth; YAML auto-generated, validated against dataclass at boot | L3-02 / AUD-039 / FM-01 |
| `nui_strategy_id` declared in 5 sources | One slug = `strategies.d/<alias>.yml` filename; runner derives env + dataclass + PG row + label | L3-01 / AUD-040 / FM-03 |
| ≥22 PG-DSN resolvers across services | `Settings` singleton injected via DI; lint-banned bare resolvers | L2-01 / AUD-025 / FM-02 |
| 5-mixin MRO (`OrderLifecycleMixin + PositionMetadataMixin + SLGateMixin + DailyPnLKillMixin + Strategy`) | `class S2(StrategyBase)` — 2-layer chain; mixins absorbed into composed sub-services | L3-11 / AUD-006 + AUD-047 / FM-08 + FM-11 |
| `manager.py` 5,327 LoC / 118 routes / 144 functions in one file | `nui/manager/app.py` (~150 LoC) + 6 sub-app packages | L1-01 / AUD-002 / FM-13 |
| `InstrumentProviderConfig(load_all=True)` × 10 containers on cold restart | One `nt-v3-instrument-provider` sidecar; strategies fetch via gRPC | L4-04 cost / AUD-046 / FM-06 |
| Dual command sockets (dead PG LISTEN + live SDK polling) | Single PG `nui_commands` queue; LISTEN handler deleted | L1-04 / AUD-007 / FM-10 |
| 33 init scripts + `ON_ERROR_STOP=0` swallow + no per-file ledger | Alembic migrations + boot-time `alembic current == head` gate | L2-04 + L2-05 / AUD-021 + AUD-023 / FM-12 |
| `setup-host-dirs.sh` hardcoded 4-strategy list | Deleted. Runner self-mounts via overlay-glob. `ntv3 strategy deploy` handles UID/GID. | L3-09 / AUD-037 / FM-05 |
| `strategy_actor/shared/` orphan tree | Deleted (11,330 LoC) + 4 docs updated in same PR | L4-09 / AUD-001 + AUD-NEW-A / FM-07 |
| 76 silent `except ImportError` sites | Lint-banned outside `tests/`; one canonical `python -m` import shape | L4-06 / AUD-048 / FM-16 |
| 4 OS writers on `live_trades` | Bridge becomes sole writer; SDK / manager / pg_healer queue via `nui_commands` | L2-02 / AUD-019 / FM-15 |

### 2.3 What Option B does **not** touch

- The 5-universe-input union (each input is product-essential per L3-06 ESSENTIAL).
- The bind-mount + two-repo split (user mandate).
- NT-core's `ImportableStrategyConfig` `Module:Class` indirection (NT-core contract; L3-08 ESSENTIAL).
- Strategy-internal trading logic (gates, signals, indicators) — Option B redesigns the platform seams, not the strategies.

---

## 3. Today's lifecycle vs. Option B's lifecycle — step-by-step diff

### 3.1 Today (from `00_journey_today.md §1.1`, S2/S3/S7/S8 batch on `298b8cf`)

```
Day 0  | git commit -m "feat: production port for S2/S3/S7/S8" (8 files × 4 strategies = 32 strategy files,
       |   plus +1 NT-V3 platform `run.py` edit forced by load_all=True)
       | Total touched files: 32 strategy + 5 platform (run.py, pg_marketdata.py, fetch_listing_dates.py,
       |   2 docs)
Day 0  | Health files + Phase 3b fill routing (commit 64916d9)
Day 0  | Universe + initial_equity config (commit 1f8eb0c)
Day 1  | Framework fix: run.py load_all=True (commit c9e45e8)
Day 1  | Feature add: G9+G1+REG-V11+G7 dynamic universe (commit 7841c71)
Day 1  | CRASH FIX: `_sl_on_btc_bar` 4→2 args (commit 3161081) — TypeError on every BTC bar
       |    (FM-11 / AUD-047; root cause: no signature snapshot test)
Day 2  | CRASH FIX: `_sl_observe_bar` → `_sl_observe_close` rename (commit f489b2d) — AttributeError
Day 2  | Bug: g2_thresholds default + daily-kill wiring (commit c8c7e5e)
Day 2  | Silent bug: awesome_macd dead (commit 6f06f7b)
Day 2  | Silent bug: S7 G7 queue-flush bypasses 3 safety gates (commit bd02ef8)
Day 2  | Silent bug: empty DSN → filter_by_rc1 fail-opens RC1 (commit 43d4cd9) — FM-02 / AUD-025
Day 2  | Gate-schema standardisation (commit b0ac28b) — FM-04 / AUD-036
Day 3  | Single equity snapshot fix (commit 43b4767)
Day 4+ | STILL NOT STABLE. Open TIER-2 items: N-10, N-14, N-06, N-13, N-21.

= 13 follow-up commits in 4 days. 9 of 17 failure families involved.
```

### 3.2 Option B (target)

```
Day 0 | Operator: `ntv3 strategy new s9/my_zvwap --slot=futures-long`
      |   → scaffolds 4 files (config.py, NT.py, STRATEGY.md, __init__.py).
      |   No YAML edited by hand (overlay generated from `deploy.toml` + dataclass).
      |   No strategies.d/ entry — `ntv3 strategy deploy` generates it.
Day 0 | Operator implements strategy logic in NT.py (the only real work).
Day 0 | `ntv3 strategy validate s9/my_zvwap`
      |   Runs locally: gate-uniformity, MRO snapshot, mixin signature snapshot,
      |   strategy_id derivation, forbid-unknown-fields parse, DSN-banned-import lint.
      |   FAILS LOUDLY if any drift. Operator fixes before push.
Day 0 | git commit; CI re-runs the 6 checks; PR opens.
Day 0 | `ntv3 strategy deploy s9-my-zvwap`
      |   → generates strategies.d/s9-my-zvwap.yml from deploy.toml + dataclass.
      |   → creates ./logs/s9-my-zvwap with $MGR_UID:$MGR_GID (no setup-host-dirs.sh).
      |   → alembic upgrade head (boot gate refuses to start if drifted).
      |   → docker compose up s9-my-zvwap.
Day 1 | Operator observes 1 minor signal-tuning fix (commit 1).
Day 1 | Operator observes 1 universe-list refinement (commit 2).
Day 2+| Fix-free. Strategy stable.

= 1–2 follow-up commits in 1 day. 0 of 17 failure families involved
  (FM-01/02/03/04/05/08/11/12/16 are structurally impossible now;
   FM-06/10/13/15 already eliminated by the platform shape).
```

The 4 framework-side crash families that dominated the journey (FM-01, FM-02, FM-08, FM-11) cannot fire because the seams that produced them no longer exist.

---

## 4. Concrete changes by layer

### 4.1 NUI (control surface)

#### B-NUI-1 · Carve `manager.py` into 6 sub-apps (AUD-002 / L1-01 / FM-13)

**Today:** `nui/manager/manager.py` = 5,327 LoC, 118 `@app.*` routes, 144 functions, 0 `APIRouter` usage (audit verified — see `AUDIT_..._VERIFIED.md:148-160`). Every NUI fix touches the same monolith. `manager.py` alone carries **17** `except ImportError` sites (AUD-048).

**Option B:**

```
nui/manager/
├── app.py                          # ~150 LoC: app factory, lifespan, mount sub-apps, middleware
├── auth/
│   ├── __init__.py
│   ├── router.py                   # ~700 LoC: /auth/login, /auth/refresh, /auth/logout
│   └── jwt.py                      # HMAC JWT (existing logic moved verbatim)
├── strategies/
│   ├── __init__.py
│   ├── router.py                   # ~700 LoC: /strategies, /strategies/{sid}/*, /strategies/{sid}/lifecycle
│   └── lifecycle.py                # restart/pause/resume; container resolution via StrategyNameResolver
├── trades/
│   ├── __init__.py
│   └── router.py                   # ~700 LoC: /api/v1/live-trades, /api/v1/trade-history
├── admin/
│   ├── __init__.py
│   ├── router.py                   # ~700 LoC: /admin/pg/*, /admin/system-stats, /admin/logs/*
│   └── docker_proxy.py             # 5 docker-passthrough endpoints kept (AUD-008 verified count: 5)
├── sse/
│   ├── __init__.py
│   ├── router.py                   # ~700 LoC: /api/v1/sse, /api/v1/events
│   └── queues.py                   # Replace module-scope `_sse_queues` global with DI-injected QueueRegistry
└── system/
    ├── __init__.py
    └── router.py                   # ~700 LoC: /api/v1/sysinfo, /api/v1/health
```

`app.py` mounts each sub-app via `app.include_router(auth.router, prefix="/api/v1/auth")` etc. Module-scope globals (`_sse_queues`, `_sse_metrics`, `_redis_revoke`) become `Settings` / DI-attached objects.

**Impact:**
- Manager.py: 5,327 → 150 + 6 × ~700 = ~4,350 LoC total (similar net but now 7 reviewable surfaces).
- ImportError sites in manager.py: 17 → 0 (lint-banned; one canonical import shape).
- Per-fix-wave commit count: from ~3 fix waves/wk × 5-15 commits each (per `02_failure_modes_history.md` FM-13) to ≤1 wave/wk × ≤2 commits.
- Restart blast-radius unchanged (still one process) but **diff blast-radius** isolated to one sub-app.

**Addresses:** complexity L1-01 (ACCIDENTAL) + L1-05 (17 ImportError sites) + L4-06 (76 sites platform-wide); failure family FM-13.

#### B-NUI-2 · Delete dead command-socket branch (AUD-007 / L1-04 / FM-10)

**Today:** `pg_notify('force_exit')` LISTEN handler at `strategies/shared/nui_bridge_actor.py:1042-1156` is ACK-only; **zero producers** in code (grep verified). `ARCHITECTURE.md §3.2` describes a `manager_command` flow that does not exist (D-6 in `AUDIT_..._VERIFIED.md:90`).

**Option B:**
- Delete the LISTEN handler (~60 LoC) and its reconnect path in the bridge.
- Rewrite `ARCHITECTURE.md §3.2` as 3 sentences describing the actual SDK PG-poll of `nui_commands`.
- Add `op_id TEXT UNIQUE` to `nui_commands` (`postgres/init/41_nui_commands_op_id.sql`) to close AUD-049.
- The bridge LISTEN handler that remains is for **schema-versioned-data events only**, not commands.

**Impact:** 2 sockets → 1; AUD-007 closed; AUD-049 closed; 60 LoC + 25 LoC of stale docs deleted. Auditors stop landing on the wrong path.

**Addresses:** complexity L1-04 (ACCIDENTAL HIGH) + L2-09 (idempotency); failure family FM-10.

#### B-NUI-3 · Strategy-keyed lifecycle endpoint (AUD-008 / L1-03)

**Today:** 5 docker-passthrough endpoints leak `docker_host` + `compose_project` literally in the response JSON. Telegram operators must memorise container names like `nt-v3-s11-spot-bidir`.

**Option B:** Single endpoint `POST /api/v1/strategies/{sid}/lifecycle { "action": "restart" | "pause" | "resume" | "logs", "lines": 200 }`. Manager translates `sid → container_name` via a `StrategyNameResolver` populated from `strategies.d/*.yml` at lifespan start. The legacy 5 endpoints retained behind `/admin/docker/*` for debug only (not in v3 JSX).

**Impact:** Operators reason about strategies (`sid`), not infra (`container_name`). Decouples the UI contract from Docker — if the platform later moves to k8s, the wire format doesn't change.

**Addresses:** complexity L1-03 (ACCIDENTAL MEDIUM).

#### B-NUI-4 · Manager-as-PG-writer demoted to queue-only (AUD-019 / L1-06 / FM-15)

**Today:** 3 manager UPDATE/DELETE sites on `live_trades` (`manager.py:1649, :5271, :5308`) plus writes to `metadata`, `nui_audit_log`, `pair_locks`, etc. — refutes `ARCHITECTURE.md:550` "manager never writes". 4-process writer fan-in on `live_trades`.

**Option B:** Operator endpoints write a row to `nui_commands` (action='force_exit_position', 'mark_dismissed', etc.) and return 202 ACCEPTED with the `op_id`. Bridge dequeues and mutates `live_trades`. Operator UI polls `/api/v1/commands/{op_id}/status` for terminal state. Pattern already proven for `force_exit` (`manager.py:2275` queues, bridge dequeues).

**Impact:** Writer count on `live_trades` drops from 4 → 1 (bridge). The `_project_cache_to_pg` INSERT race (AUD-024) becomes moot once bridge is the sole writer. Schema migrations on `live_trades` touch one writer instead of four.

**Addresses:** complexity L2-02 (ACCIDENTAL-BUT-SUNK) + L1-06 (HIGH); failure family FM-15.

---

### 4.2 DB (persistence)

#### B-DB-1 · `Settings` singleton, DI-injected (AUD-025 / L2-01 / FM-02)

**Today:** ≥22 distinct PG DSN resolver functions across NT-V3 + Strategies (`AUDIT_..._VERIFIED.md:317-319`). Three different resolution chains: secret-first vs env-first vs file-only. 21 of 22 return `""` on miss → local Unix socket fallback → strategy boot crash. **2026-05-18 S3 18h crash loop** caused by exactly this (`feedback_pg_dsn_resolution.md`).

**Option B:**

```python
# nui/sdk/settings.py — the ONLY module that reads env or secret files.
from msgspec import Struct
from pathlib import Path
import os

class Settings(Struct, frozen=True):
    pg_dsn: str
    trading_ops_dsn: str
    marketdata_dsn: str
    redis_host: str
    redis_port: int
    binance_api_key: str
    binance_api_secret: str
    strategy_id: str
    strategy_mode: str

    @classmethod
    def load(cls) -> "Settings":
        return cls(
            pg_dsn=cls._req("POSTGRES_DSN", "POSTGRES_DSN_FILE"),
            trading_ops_dsn=cls._req("TRADING_OPS_DSN", "TRADING_OPS_DSN_FILE"),
            marketdata_dsn=cls._req("PG_MARKETDATA_DSN", "PG_MARKETDATA_DSN_FILE"),
            redis_host=os.environ["REDIS_HOST"],
            redis_port=int(os.environ.get("REDIS_PORT", "6379")),
            binance_api_key=cls._read_file("/run/secrets/binance_api_key"),
            binance_api_secret=cls._read_file("/run/secrets/binance_api_secret"),
            strategy_id=os.environ["NAUTILUS_UI_STRATEGY_ID"],
            strategy_mode=os.environ.get("STRATEGY_MODE", "demo"),
        )

    @staticmethod
    def _req(env_var: str, file_env_var: str) -> str:
        if (v := os.environ.get(env_var, "").strip()):
            return v
        path = os.environ.get(file_env_var, "").strip()
        if path and Path(path).is_file():
            if (content := Path(path).read_text("utf-8").strip()):
                return content
        raise RuntimeError(
            f"REFUSE_TO_BOOT: required DSN missing (env={env_var!r}, file_env={file_env_var!r}). "
            f"No silent local-socket fallback. See `01_complexity_inventory.md` L2-01 / AUD-025."
        )
```

Every other module that needs PG receives `Settings` via constructor (or `app.state.settings` in FastAPI), never reads env directly. Enforced by a lint rule:

```
# .pre-commit / ruff custom rule
A new platform-side module MUST NOT contain:
  - `os.environ.get("POSTGRES_DSN"` (or any PG-related env key)
  - `def _read_pg_dsn(`
  - `def read_pg_dsn(`
  - `def resolve_dsn(` (except in nui/sdk/settings.py)
  - `/var/run/postgresql/.s.PGSQL` (the empty-DSN fallback substring)
Failing this lint blocks the PR.
```

**Impact:** 22 → 1 resolver. Empty DSN → loud `RuntimeError` at boot (never returns to caller). The 2026-05-18 S3 incident class is structurally extinct.

**Migration:** 21 callers mechanically rewritten in B.1.3; each `dsn = self.cfg.pg_dsn or os.environ.get(...) or ""` → `dsn = self.settings.pg_dsn` (injected by `StrategyBase.__init__`). Live values resolve identically.

**Addresses:** complexity L2-01 (ACCIDENTAL HIGH); failure family FM-02.

#### B-DB-2 · Alembic migrations + boot-time freshness gate (AUD-021 + AUD-023 / L2-04 + L2-05 / FM-12)

**Today:** 33 init scripts in `postgres/init/` (audit count corrected from 36 → 33 in `AUDIT_..._VERIFIED.md:305`), run via `init-db.sh` with `ON_ERROR_STOP=0`, failures silently swallowed. No applied-versions ledger (`dba_migration_log` tracks WS-2 cutover only). 2026-05-16 NEW-1 migration blocked 4h+ behind 8.5-day-old idle-in-tx sessions (`feedback_pg_drain_check_before_ddl.md`).

**Option B:**

```
postgres/
├── alembic/
│   ├── env.py
│   ├── alembic.ini
│   └── versions/
│       ├── 0001_initial_baseline.py                  # Squash current init/01..init/35 here
│       ├── 0002_live_trades_unique_open.py           # Was init/36 (already applied; idempotent)
│       ├── 0003_nui_commands_op_id_unique.py         # NEW (closes AUD-049)
│       └── 0004_schema_migrations_replaces_dba_log.py
└── init.sh                                            # 4 lines: `alembic upgrade head` or die
```

Strategy container boot gate (new helper `nui/sdk/db_gate.py`):

```python
def assert_alembic_at_head(settings: Settings) -> None:
    from alembic.script import ScriptDirectory
    from alembic.runtime.migration import MigrationContext
    ...
    current = ctx.get_current_revision()
    head = script.get_current_head()
    if current != head:
        raise RuntimeError(
            f"REFUSE_TO_BOOT: Alembic migrations out of date. "
            f"current={current!r} head={head!r}. "
            f"Run `ntv3 db migrate` or `alembic upgrade head` before starting the fleet."
        )
```

Called from `run.py` after `Settings.load()` and before `TradingNode.build()`.

Plus a `pg_drain_check.py` pre-flight that runs `SELECT pid FROM pg_stat_activity WHERE state='idle in transaction' AND now()-xact_start > interval '60 seconds'`; if any rows, refuses to apply DDL and emits the offending pids. Captures the 2026-05-16 incident class.

**Impact:** Silent migration failure is structurally impossible. Boot loudly refuses if schema drifted. Adding a column = one Alembic revision file; existing init/*.sql tree retired. `dba_migration_log` retained for forensic value only.

**Addresses:** complexity L2-04 + L2-05 (ACCIDENTAL); failure family FM-12. Also closes AUD-049 by adding `op_id UNIQUE` in `0003`.

#### B-DB-3 · Bridge as sole `live_trades` writer (AUD-019 + AUD-024 / L2-02 / FM-15)

**Today:** 4 OS writers × 57 mutation sites; 39 raw `conn.commit()` calls (AUD-027 count corrected from 33 → 39); `_project_cache_to_pg` INSERT had no ON CONFLICT (AUD-024). Migration 36 partial unique index closes the phantom-row race but the architecture is still wrong.

**Option B:**
- `PgTradeWriter` (SDK), manager, `pg_healer` all retire their direct `live_trades` writes.
- New write path: `nui_commands` row `{ action: "live_trades_upsert", payload: {...}, op_id }`.
- Bridge dequeues `nui_commands`, applies via the existing `_project_cache_to_pg` flow (now amended with `ON CONFLICT (strategy_id, symbol, pos_dir) WHERE status='open' DO UPDATE`).
- Single transaction per bridge cycle: `with conn: with conn.cursor() as cur:` — eliminate the 39 raw commits + 5 `hasattr(self._pg_conn, "commit")` probes (`AUDIT_..._VERIFIED.md:329`).
- Centralized column manifest in `nui/sdk/live_trades_schema.py` — every writer (now just bridge) calls `LiveTradesRow.build(...)` and gets a typed tuple.

**Impact:** 57 mutation sites → ~6 (all bridge-internal). 4 writers → 1. Schema migrations against `live_trades` touch one module instead of four. The 2-week "carry-over" ON CONFLICT patches (NS commits `f7d25c2`, `5dfeccc`, `89746a7`, `a06aeda`, `b75b6cc`, `9b03c6d`) become structurally unnecessary.

**Risk:** PgTradeWriter is hot-path (every fill). Demoting to a queue adds <5ms latency per fill, but the fill is asynchronous from the order ack, so user-visible latency is unchanged. Validated in Phase B.2 Week 5 via the soak in section 6.2.

**Addresses:** complexity L2-02 (ACCIDENTAL-BUT-SUNK); failure family FM-15.

#### B-DB-4 · Delete the orphan `strategy_actor/shared/` tree (AUD-001 + AUD-NEW-A / L4-09 / FM-07)

Already covered in Option A. Option B retains exactly the same scope here: delete `/home/neelesh/NT-V3/strategy_actor/` (11,330 LoC, 25 .py files, 0 production importers), update 4 platform docs (ARCHITECTURE.md:141-145, STRATEGY_DEPLOYMENT.md:58/92, SDK_INTEGRATION.md:658) in the **same PR**. Replace `manager.py:91-100` 2-tier ImportError block with a single canonical import; the new lint rule (B-DB-1) bans regression.

**Addresses:** complexity L4-09 (ACCIDENTAL HIGH) + L2-07; failure family FM-07.

#### B-DB-5 · `metadata` KV-bag deprecated; per-feature typed tables (AUD-029 + AUD-050 / L2-03)

**Today:** 12 INSERT sites in 6 modules; AT-V11 = 7 rows, every other strategy = 1 row (AUD-050 FIRING NOW). KV-bag with no schema.

**Option B:**
- Mark `metadata` deprecated (Alembic revision `0005_metadata_freeze.py` with `CHECK` constraint blocking writes from outside a single allowed `op_id`).
- Per-feature typed tables (`strategy_config_v2`, `risk_state` already exists) absorb the keys.
- `ntv3 strategy deploy` writes the canonical 7-key row for every strategy from `deploy.toml` (no asymmetric seed).

**Addresses:** complexity L2-03 (ACCIDENTAL); failure family closes AUD-050 firing-now.

---

### 4.3 Wiring (config + registration)

#### B-WIRE-1 · Dataclass-as-source-of-truth; YAML generated (AUD-035 + AUD-039 / L3-02 + L3-04 / FM-01)

**Today:** S2 dataclass has 36 fields, YAML overrides 25, runner reassigns 7 more via `nui_*` — 11 fields silently live on dataclass defaults. `forbid_unknown_fields=True` is NOT set on any `NautilusConfig` subclass. Any YAML typo silently parses, the dataclass default applies, no warning. **Single highest-leverage fix in the entire audit** (`AUDIT_..._VERIFIED.md:369`).

**Option B:**

```python
# strategies/S9/my_zvwap_strategy/config.py — THE source of truth
from msgspec import Struct, field
from typing import Literal

class MyZvwapConfig(
    Struct,
    forbid_unknown_fields=True,  # MANDATORY — banned without it via lint
    frozen=True, kw_only=True,
):
    # Identity (derived from slug at boot — do not set manually)
    nui_strategy_id: str = ""
    nui_display_name: str = ""
    nui_mode: Literal["live", "demo", "paper"] = "demo"
    # Universe
    universe: list[str] = field(default_factory=list)
    symbol_map: dict[str, str] = field(default_factory=dict)
    # Risk
    initial_equity: float = 450.0
    max_long_trades: int = 4
    daily_pnl_kill_pct: float = -0.08
    # Gates (full 16-key canonical set — abridged here, full set in §12.1 expanded form)
    g1_enabled: bool = True
    g9_enabled: bool = True
    gvwap_macro_enabled: bool = True
    # ...13 more gate flags
```

YAML overlay (`strategies/S9/my_zvwap_strategy/strategy_config.yaml`) is **generated by `ntv3 strategy generate-yaml`** from the dataclass and committed alongside. Operator edits it freely. At boot, `run.py:_load_strategy_config()`:

1. Reads the YAML.
2. Calls `msgspec.convert(yaml_dict, MyZvwapConfig)` — `forbid_unknown_fields=True` raises on any typo (loud).
3. The resulting `MyZvwapConfig` instance is the strategy's `cfg`. **There is no runtime overlay** other than this single conversion.

A pre-commit hook re-generates the YAML and fails the commit if the YAML drifted from the dataclass:

```
ntv3 strategy generate-yaml --check  # diff regenerated vs committed; non-zero on drift
```

**Impact:**
- FM-01 silent YAML drift: structurally extinct. Every typo raises at boot.
- AUD-039's "11 of 36 fields live silently on dataclass defaults" becomes a property: defaults are visible in the YAML (generated), no silent fields.
- The 6 recurring `cfg.*` drift incidents in 30d (`feedback_cfg_dry_run_pitfall.md`) become structurally impossible.

**Addresses:** complexity L3-02 + L3-04 (ACCIDENTAL HIGH + CRITICAL); failure family FM-01.

#### B-WIRE-2 · One slug = `strategies.d/<alias>.yml` filename → strategy_id (AUD-040 / L3-01 / FM-03)

**Today:** `strategy_id` must agree across 5 sources (compose env, compose label, YAML `nui.strategy_id`, dataclass default, PG seed row). 0 CI tests assert it. AUD-051 firing now — `nt-v3-ns4dca-ctl` has Docker=`(unhealthy)` while PG `strategies.status='offline'`.

**Option B:**

```
strategies.d/s9-my-zvwap.yml   # THE single source for the slug "s9-my-zvwap"
                                # `nautilus.strategy_id` label = "s9_my_zvwap_binance_nt" derived
                                # NAUTILUS_UI_STRATEGY_ID env = "s9_my_zvwap_binance_nt" derived
                                # dataclass nui_strategy_id default = "" (filled at boot)
                                # PG row strategies.id = "s9_my_zvwap_binance_nt" UPSERTed at boot
```

Derivation:

```python
# nui/sdk/strategy_id.py
import re
def derive_strategy_id(overlay_filename: str) -> str:
    """
    `strategies.d/s9-my-zvwap.yml` -> `s9_my_zvwap_binance_nt`
    (slug-to-id rule is one regex documented here; identical in CI, runner, manager.)
    """
    slug = overlay_filename.removesuffix(".yml").removeprefix("strategies.d/")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug):
        raise ValueError(f"invalid slug: {slug!r}")
    return slug.replace("-", "_") + "_binance_nt"
```

The runner's `Settings.load()` reads `NAUTILUS_UI_STRATEGY_ID` from env; the env is set by **`ntv3 strategy deploy`** at overlay-generation time from the slug. The dataclass `nui_strategy_id` is filled by `StrategyBase.__init__` from `settings.strategy_id`. The PG row is UPSERTed at boot by `StrategyBase._register_strategy_row()`. The Docker label is generated into the overlay by `ntv3 strategy deploy`.

**Total sources operators write:** 1 (the overlay filename). All 4 others derived.

**Impact:** Drift impossible by construction. AUD-051 root cause (PG row disagreeing with Docker label) cannot occur because both are derived from the same slug.

**Addresses:** complexity L3-01 (ACCIDENTAL HIGH); failure family FM-03.

#### B-WIRE-3 · GATE_REGISTRY uniformity enforced by dataclass (AUD-036 / L3-10 / FM-04)

**Today:** `GATE_REGISTRY.md` declares 17 gates; live YAMLs have `{12, 14, 15, 16}` distinct gate-counts; S4 + S5 both missing `gvwap_macro_enabled`. No CI test.

**Option B:** Move the gate set out of `GATE_REGISTRY.md` (prose) into a Python source-of-truth:

```python
# nui/sdk/gates.py
CANONICAL_GATES = frozenset({
    "g1_enabled", "g2_enabled", "g3_enabled", "g7_enabled", "g8_enabled", "g9_enabled",
    "g_macro_enabled", "gvwap_macro_enabled", "sl_enabled", "daily_pnl_kill_enabled",
    "reg_v11_enabled", "s13_enabled", "s14_enabled", "olm_enabled",
    "futures_risk_enabled", "position_metadata_enabled",
})
```

The strategy dataclass declares all 16. `forbid_unknown_fields=True` (from B-WIRE-1) catches additions to the YAML; a CI assertion in `ntv3 strategy validate` checks every dataclass declares the 16 fields:

```python
def assert_gate_uniformity(cfg_class: type[Struct]) -> None:
    declared = set(cfg_class.__struct_fields__)
    missing = CANONICAL_GATES - declared
    if missing:
        raise AssertionError(f"{cfg_class.__name__} missing gates: {sorted(missing)}")
```

**Impact:** S4 + S5 backfilled at migration time; new strategies cannot omit. FM-04 + AUD-036 closed.

**Addresses:** complexity L3-10 (ACCIDENTAL MEDIUM); failure family FM-04.

#### B-WIRE-4 · `setup-host-dirs.sh` deleted; `ntv3 strategy deploy` handles it (AUD-037 / L3-09 / FM-05)

**Today:** `scripts/setup-host-dirs.sh:68-71` hardcodes 4 strategies; 6 of 10 strategy log dirs are `root:root` right now; `logs/s2-zvwap-strategy/` has been empty for 4 days (AUD-037 CRITICAL FIRING NOW).

**Option B:**
- **Delete** `scripts/setup-host-dirs.sh` entirely (-87 LoC).
- `ntv3 strategy deploy <alias>` creates `./logs/<alias>/` with the runner's `$MGR_UID:$MGR_GID` ownership atomically before `docker compose up`.
- `ntv3 fleet check` (run in CI + by `start.sh`) verifies set(`strategies.d/*.yml` aliases) == set(`./logs/*` dirs) with correct ownership; emits one fix line per drift.

**Impact:** Silent log loss impossible. Adding a strategy via `ntv3 strategy deploy` cannot skip the log-dir step (it's atomic with the overlay generation).

**Addresses:** complexity L3-09 (ACCIDENTAL CRITICAL FIRING NOW); failure family FM-05.

#### B-WIRE-5 · 5-mixin MRO collapsed into `StrategyBase` composition (AUD-006 + AUD-047 / L3-11 / FM-08 + FM-11)

**Today:** Canonical 5-mixin chain is `OrderLifecycleMixin + PositionMetadataMixin + SLGateMixin + DailyPnLKillMixin + Strategy`. S1/S6/S11 historically diverged; current gap is `SLGateMixin` + `DailyPnLKillMixin` (AUD-006). `_sl_on_btc_bar` 4-arg vs 2-arg crashed S2/S3/S7/S8 (AUD-047, FM-11, S3 down 18h).

**Option B:**

```python
# nautilus_sdk/__init__.py (NEW package — vendored into runner image)
from .lifecycle import StrategyBase
from .lifecycle.sl_gate import SLGate
from .lifecycle.daily_pnl_kill import DailyPnLKill
from .lifecycle.futures_risk import FuturesRisk
from .lifecycle.position_metadata import PositionMetadata
from .settings import Settings

# strategies/S9/my_zvwap_strategy/MyZvwap_NT.py
from nautilus_sdk import StrategyBase

class MyZvwap_NT(StrategyBase):
    def __init__(self, config: MyZvwapConfig, *, sdk_handles):
        super().__init__(config=config, sdk_handles=sdk_handles)
        # No mixin chain. StrategyBase composes sub-services internally
        # based on cfg flags:
        #   - if cfg.sl_enabled: self._sl_gate = SLGate(cfg=cfg, ...)
        #   - if cfg.daily_pnl_kill_enabled: self._daily_kill = DailyPnLKill(cfg=cfg, ...)
        #   - etc.
        # Strategy code calls self._sl_gate.observe_bar(...) (composition);
        # the methods have ONE owner.

    def on_bar(self, bar):
        if not self._sl_gate.allow_entry(bar):
            return
        ...
```

`StrategyBase` is implemented as:

```python
# nautilus_sdk/lifecycle/__init__.py
class StrategyBase(Strategy):
    def __init__(self, *, config, sdk_handles):
        super().__init__(config)
        self.cfg = config
        self.settings = sdk_handles.settings           # DI-injected Settings
        self.pg = sdk_handles.pg                       # PG connection pool
        self.bridge_client = sdk_handles.bridge_client
        # Composed sub-services (configured by cfg flags)
        self._sl_gate = SLGate(cfg=config, ...) if config.sl_enabled else _NullGate()
        self._daily_kill = DailyPnLKill(cfg=config, ...) if config.daily_pnl_kill_enabled else _NullGate()
        self._olm = OrderLifecycle(cfg=config, ...)    # always on
        self._pos_meta = PositionMetadata(cfg=config, ...)  # always on
        # ...
```

**Impact:**
- 5-layer MRO → 2 layers (`MyZvwap_NT(StrategyBase)`).
- Method-resolution ambiguity (MRO drift FM-08, ~3 retrofit commits in 30d) becomes impossible — each sub-service owns its methods.
- Signature breakage (FM-11) becomes impossible — `self._sl_gate.observe_bar(high, low)` has one signature owned by one class; any call-site error is a `TypeError` caught by `ntv3 strategy validate` running unit tests against `_sl_gate.observe_bar`.
- Optional behaviour controlled by `cfg.<feature>_enabled` flag → `_NullGate` shim → no `if hasattr(...)` probes.

**Migration:** Existing strategies keep their 5-mixin form (back-compat shim — see Section 6.1). Migrated strategies are explicitly listed in `ntv3 fleet status --schema-version`.

**Addresses:** complexity L3-11 (ACCIDENTAL-BUT-SUNK); failure families FM-08 + FM-11.

#### B-WIRE-6 · `_TEMPLATE_DO_NOT_RUN.yml.example` retired; `ntv3 strategy new` is the template (AUD-045 / L3-09 sister)

**Today:** Template file with `.example` extension is a rename-footgun (AUD-045). Five copy-pasted glob loaders look for `*.yml` (AUD-038).

**Option B:** Delete the template file. `ntv3 strategy new` scaffolds the overlay during deploy (never sits in the tree as a temptation). One canonical glob loader in `nui/sdk/strategies_d.py` (~30 LoC); 5 callers import it.

**Addresses:** complexity L4-08 (ACCIDENTAL); AUD-038 + AUD-045.

---

### 4.4 Architecture

#### B-ARCH-1 · Shared instrument-provider sidecar (AUD-046 / L4-04 cost / FM-06)

**Today:** Each strategy container instantiates `InstrumentProviderConfig(load_all=True)`. 10 containers × 3,584 instruments → -1003 Binance IP rate limit. **s4-ralli-v1 + s1-vd-v12-bidir zombie right now** (4,287 -1003 lines in 24h, `02_failure_modes_history.md` FM-06).

**Option B:**

```yaml
# docker-compose.yml — new platform service
services:
  nt-v3-instrument-provider:
    image: nt-v3-instrument-provider:latest
    container_name: nt-v3-instrument-provider
    networks: [nautilus-net]
    ports:
      - "9301:9301"          # gRPC InstrumentService
    environment:
      INSTRUMENT_REFRESH_INTERVAL_SECS: "3600"
      BINANCE_API_KEY_FILE: /run/secrets/binance_demo_api_key
    secrets: [binance_demo_api_key]
    healthcheck:
      test: ["CMD", "grpc_health_probe", "-addr=:9301"]
      interval: 30s
```

The sidecar:
- Loads Binance instruments once at boot (cold start ~90s, ONE -1003 risk).
- Refreshes hourly (post-launch period for new pairs).
- Exposes a gRPC `InstrumentService` (`GetInstrument`, `ListInstruments`, `StreamUpdates`).

Strategy `run.py:_build_engine_config()` no longer sets `InstrumentProviderConfig(load_all=True)`. Instead a custom `SidecarInstrumentProvider` is injected:

```python
from nautilus_sdk.instrument_sidecar import SidecarInstrumentProvider
provider = SidecarInstrumentProvider(
    sidecar_addr=settings.instrument_provider_addr,  # "nt-v3-instrument-provider:9301"
    venue=Venue("BINANCE"),
)
```

Each strategy still has its own NT-core `InstrumentProvider` instance (NT-core contract), but its `load_all_async()` calls into the sidecar over gRPC instead of `BinanceHttpClient`. The sidecar fans out one Binance request and serves N strategy responses.

**Impact:**
- 10 × `/exchangeInfo` per cold restart → 1.
- Binance -1003 storm becomes impossible (one IP request per restart cycle).
- Per `02_failure_modes_history.md` FM-06: 4,287 -1003 lines/24h → 0.
- Cold-start time per strategy reduced from ~90s (instrument load) to ~5s (gRPC fetch).

**Risk:** Sidecar becomes new SPOF. Mitigated by (a) instrument refresh is hourly, not real-time; (b) strategies cache `Instrument` objects in memory; (c) sidecar restart < 60s; (d) Binance instruments are stable schema (new pairs are additive, never removed in <24h).

**Addresses:** complexity L4-04 cost-side (the container model itself stays ESSENTIAL); failure family FM-06.

#### B-ARCH-2 · Lint rule banning `except ImportError: pass` outside `tests/` (AUD-048 / L4-06 / FM-16)

**Today:** 76 silent `except ImportError` sites; 17 in `manager.py` alone.

**Option B:** Custom ruff plugin (`nt-v3-lint`) with rule `NT001`:

```
NT001: bare `except ImportError` outside tests/ is banned
  Use:
    from .foo import bar              # canonical
  NOT:
    try:
        from .foo import bar
    except ImportError:
        from foo import bar           # banned
  Rationale: silent fallback hides production import failures (AUD-001).
```

Migration: 76 sites mechanically rewritten in Phase B.1 Week 3. The `manager.py:91-100` symbol-normalisation fallback becomes a single `from strategies.shared.symbol_normalization import normalize_logical_symbol` (live bind-mount makes the import valid; lint enforces no fallback).

**Impact:** AUD-001 silent-fallback class extinct.

**Addresses:** complexity L4-06 (ACCIDENTAL); failure family FM-16.

#### B-ARCH-3 · `ntv3` CLI as the operator's single tool

Replaces ~10 ad-hoc scripts (`setup-host-dirs.sh`, parts of `start.sh`, `restore.sh`, `emergency-restart.sh`, `cutover-from-v2.sh`, `preflight.sh`) with one cohesive CLI:

```
ntv3 strategy new <slot>/<name>    # scaffold 4 files
ntv3 strategy validate <slot>/<name>
ntv3 strategy generate-yaml <slot>/<name> [--check]
ntv3 strategy deploy <alias>       # overlay-gen + log-dir + alembic upgrade + compose up
ntv3 strategy retire <alias>       # graceful close + remove overlay + archive logs
ntv3 fleet status                  # all 10 strategies + sidecar + manager + bridge
ntv3 fleet check                   # invariants (log dirs, gate uniformity, MRO, signatures)
ntv3 fleet restart [--stagger=30s] # safe restart with sidecar-aware ordering
ntv3 db migrate
ntv3 db drain-check                # pg_stat_activity idle-in-tx check before DDL
```

Implemented as a single Python entry-point `ntv3` (~1,500 LoC across 6 sub-modules) using Click. Distributed as part of the `nt-v3-nautilus-runner` image so it's available wherever the platform is.

**Impact:** New operator onboarding: read one `ntv3 --help`, not 5 shell scripts + 12 ARCHITECTURE sections + 4 STRATEGY_DEPLOYMENT sub-procedures.

**Addresses:** complexity L3-07 (BYOS surface) + L3-09 + L1-09; user complaint "too many places to touch".

---

## 5. New lifecycle (CLI-driven, end-to-end)

```
$ ntv3 strategy new s9/my_zvwap --slot=futures-long --venue=binance
[1/4] Creating /home/neelesh/Nautilus_Strategies/strategies/S9/my_zvwap_strategy/
[2/4] Writing __init__.py
[3/4] Writing config.py (msgspec.Struct with forbid_unknown_fields=True)
[4/4] Writing MyZvwap_NT.py (extends StrategyBase)
       Writing STRATEGY.md (template with TODO blocks)
       Writing PR_TEMPLATE.md
Done. Edit MyZvwap_NT.py and config.py to implement your strategy.
Next: ntv3 strategy validate s9/my_zvwap

$ cd ~/Nautilus_Strategies && $EDITOR strategies/S9/my_zvwap_strategy/MyZvwap_NT.py
  (operator implements signals + on_bar logic — the only real work)

$ ntv3 strategy validate s9/my_zvwap
[1/6] gate uniformity ............. ok (16/16 gates declared)
[2/6] MRO snapshot ................ ok (StrategyBase 2-layer)
[3/6] mixin signature snapshot .... ok (no SLGate sigs used directly)
[4/6] strategy_id derivation ...... ok (slug 's9-my-zvwap' -> 's9_my_zvwap_binance_nt')
[5/6] forbid_unknown_fields ....... ok (cfg.MyZvwapConfig)
[6/6] dsn-loader uniqueness ....... ok (no bare resolve_dsn/_read_pg_dsn outside settings.py)
Validation: PASS

$ ntv3 strategy generate-yaml s9/my_zvwap
Generated: strategies/S9/my_zvwap_strategy/strategy_config.yaml (43 keys, all derived from MyZvwapConfig defaults)
Generated: strategies/S9/my_zvwap_strategy/deploy.toml (5 fields: alias, slot, image_tag, cpu_limit, mem_limit)

$ git add strategies/S9/ && git commit -m "feat(s9): new zvwap strategy"
$ git push && gh pr create

  ...PR review + merge...

$ ntv3 strategy deploy s9-my-zvwap
[1/8] Reading strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example ... (deleted in B; using internal template)
[2/8] Generating strategies.d/s9-my-zvwap.yml from deploy.toml + dataclass
[3/8] Creating ./logs/s9-my-zvwap (owner $MGR_UID:$MGR_GID = 1000:1000)
[4/8] ntv3 db migrate (alembic current = 0004, head = 0004) ok
[5/8] ntv3 db drain-check (0 idle-in-tx sessions > 60s) ok
[6/8] ntv3 fleet check (12 invariants) ok
[7/8] docker compose up -d s9-my-zvwap
[8/8] Watching health endpoint... healthy in 7s (sidecar instrument cache hit).
Strategy s9-my-zvwap is live. Operator dashboard: https://localhost:8095/strategies/s9_my_zvwap_binance_nt

   ... 1 day later: operator notices a signal-tuning bug ...

$ vim strategies/S9/my_zvwap_strategy/MyZvwap_NT.py
$ ntv3 strategy validate s9/my_zvwap
$ git commit -m "fix(s9): correct AwesomeOscillator persistence" && git push
$ ntv3 strategy reload s9-my-zvwap     # live-reload (bind-mount + SIGHUP) — no container restart
Reloaded s9-my-zvwap. Tail: 2026-05-25T11:32:08 INFO MyZvwap_NT: reload applied; AO state preserved.

= 1 follow-up commit; 1 day. Stable.
```

**Target metrics:**
- Median follow-up commits: **13 → 1–2** (vs. `00_journey_today.md §1.1` baseline).
- Files-to-add: **8 → 4** (config.py, NT.py, STRATEGY.md, __init__.py).
- Sources-must-agree: **15 → 3** (the slug, the dataclass, the deploy.toml).
- Median PR-to-stable: **4+ days (still not stable) → 1 day**.

---

## 6. Migration plan with intermediate states (3 months, all 10 strategies live throughout)

### 6.1 Phase B.1 — Scaffolding (Month 1, weeks 1–4)

**Invariant:** all 10 existing strategies keep running unchanged. Option B's new tooling is built **alongside** the old shape and gated behind a feature flag (`NT_V3_SCHEMA_VERSION=v2`).

| Week | Tasks | Verification |
|---|---|---|
| **B.1.1** | (a) `Settings` singleton + lint rule (B-DB-1). (b) Delete orphan tree + 4 doc updates (B-DB-4 / AUD-001). (c) Alembic skeleton — squash existing 33 init scripts into `0001_initial_baseline.py` (B-DB-2). | Fresh PG bootstrap from Alembic == fresh PG from init/*.sql; 10 strategies start unchanged. |
| **B.1.2** | (a) Manager.py 6-app carve (B-NUI-1). (b) Delete dead command-socket branch + ARCHITECTURE.md §3.2 rewrite (B-NUI-2). (c) Strategy-keyed lifecycle endpoint (B-NUI-3) — keep `/admin/docker/*` for back-compat. | All v3-JSX dashboard surfaces still work. Playwright smoke green. |
| **B.1.3** | (a) Migrate 22 DSN-resolver call sites to `Settings.pg_dsn` (mechanical refactor; covered by lint). (b) Migrate 76 `except ImportError` sites (lint rule on). | `ntv3 fleet check` reports zero lint violations across the platform. |
| **B.1.4** | (a) `nautilus_sdk` package skeleton + `StrategyBase` (B-WIRE-5). (b) Instrument-provider sidecar (B-ARCH-1) — opt-in; existing strategies still use `load_all=True`. (c) `ntv3` CLI skeleton + 4 commands (`new`, `validate`, `deploy`, `fleet check`). | Sidecar serves gRPC; one canary strategy (S11) opts in via `cfg.use_instrument_sidecar=true`; -1003 line count drops for that strategy. |

**Phase B.1 deliverables:**
- New tooling exists and is verified end-to-end on one canary (`s9-canary-demo`, not part of the 10 live).
- Live strategies unchanged.
- 11,330 LoC of orphan deleted, 76 ImportError sites cleaned, 22 DSN resolvers collapsed, manager.py carved.

**Rollback condition:** any live strategy degrades a measured metric (PG heartbeat, trade volume, P&L) by > 1 std-dev → revert the offending change. Each change above is independent and rollback-tractable.

### 6.2 Phase B.2 — Migrate 5 strategies (Month 2, weeks 5–8)

**Invariant:** 5 strategies remain on the old shape while 5 migrate. Both shapes run simultaneously.

| Week | Migrated strategy | Why this order |
|---|---|---|
| **B.2.1** | **S11 ns4dca-ctl** (currently offline anyway per AUD-051) | Lowest blast radius (already offline; SPOT venue uses different code paths than the futures cluster). Validates Option B end-to-end on a quiet target. |
| **B.2.2** | **S2 s2-zvwap-strategy** | Newest add (`298b8cf` 2026-05-17); recent enough that mental model is current; dynamic universe already in place. |
| **B.2.3** | **S7 s7-visiondonchand** + **S8 s8-elliotv5ho-5m** | Co-located in the SLBT batch; identical mixin chain; can share `nautilus_sdk` validation. |
| **B.2.4** | **S3 s3-machete-v8b** | Last of the SLBT batch; finishes the post-`298b8cf` cohort. |

For each migration:
1. Branch `migrate/<alias>` in `Nautilus_Strategies`.
2. `ntv3 strategy migrate <alias>` (new tool) — produces a diff: old YAML/dataclass → new dataclass-as-truth + auto-generated YAML.
3. Manual review of diff (typically <40 lines per strategy).
4. Validate: `ntv3 strategy validate s2/zvwap` (6 checks).
5. Deploy in parallel as `<alias>-v2` container (e.g. `s2-zvwap-strategy-v2`); both run; trades route via `nui_strategy_id` (still unique).
6. **48-hour soak**: compare per-bar decisions, signal hits, gate evaluations between old and new via `nui_audit_log` (each version writes with its `nui_strategy_id`).
7. Once equivalence proven (matching decisions on > 99% of bars), cut over: stop old container, rename new container, reconcile open positions via existing `_project_cache_to_pg`.
8. Per `feedback_backtest_before_indicator_swap.md`: any indicator/signal change requires copy → backtest → compare (95% threshold) → swap. Option B preserves this — the migration is a **shape change**, not a logic change; backtest equivalence is the verification gate.

**Phase B.2 deliverables:** 5 of 10 strategies migrated; all running on `nautilus_sdk.StrategyBase`; all reporting via the new `Settings` singleton; all using the instrument sidecar.

### 6.3 Phase B.3 — Migrate remaining 5 + retire old shim (Month 3, weeks 9–12)

| Week | Migrated strategy / cleanup |
|---|---|
| **B.3.1** | **S1V1C s1-vd** (oldest production strategy; bears every cutover scar) |
| **B.3.2** | **S1V12 s1-vd-v12-bidir** (zombie now; lowest risk to disrupt) |
| **B.3.3** | **S6 at-v11-ho** + **S4 s4-ralli-v1** (4-step BNB-burn unwiring in S4 alongside) |
| **B.3.4** | **S5 s5-elliot-v5ho-30m**; retire `OrderLifecycleMixin/PositionMetadataMixin/SLGateMixin/DailyPnLKillMixin` packages from `strategies/shared/` (kept as deprecated re-exports for one release); delete `setup-host-dirs.sh`; flip `NT_V3_SCHEMA_VERSION=v2` to default; retire `manager.py` legacy code paths. |

**Phase B.3 deliverables:** 10 of 10 strategies migrated. Old shim retired. Failure families FM-01/02/03/04/05/08/11/12/16 structurally extinct; FM-06/10/13/15 retired by new shape.

### 6.4 Migration risk register

| Risk | Mitigation |
|---|---|
| Equivalence soak misses a subtle behaviour change | Both versions write to `nui_audit_log` with separate strategy IDs; 48h side-by-side comparison required before cutover; backtest verification gate (per `feedback_backtest_before_indicator_swap.md`). |
| Sidecar SPOF takes down all 10 strategies | Health-check + 60s restart; strategies cache instruments in memory (90s grace before degraded state); add `--instrument-sidecar-fallback=load_all` per-strategy emergency flag. |
| Bridge-as-sole-writer adds latency | Hot-path PgTradeWriter writes <5ms; user-visible order ack is upstream of PG persistence; soak-validate in B.2.1 (S11 canary). |
| Operator panic during multi-month migration | `ntv3 fleet status --schema-version` shows which strategies are on v1 vs v2; `ntv3 fleet rollback <alias>` reverts one strategy to v1 in <60s. |
| 4 platform docs (ARCHITECTURE / STRATEGY_DEPLOYMENT / SDK_INTEGRATION) drift during migration | Each phase ends with a doc-sync PR mandatory before next phase starts; `ntv3 docs check` greps known doc paths for stale claims. |

---

## 7. What this preserves

- **All 10 live strategies trade continuously** through 3-month migration.
- **BYOS plug-in mandate**: strategies still live in `Nautilus_Strategies/`; zero NT-V3 platform commits per strategy add (the original headline product feature, now genuinely true — currently violated 5 of 5 recent adds per `00_journey_today.md §7`).
- **Two-repo split** (user mandate via `feedback_strategies_separate_repo.md`).
- **Container-per-strategy** topology — independent failure domains preserved.
- **NUIBridgeActor permanent** — Phase 7 cancellation stands.
- **5-universe-input union** — each input is ESSENTIAL per L3-06.
- **NT-core 1.224.0 vendored** — no fork.
- **Redis MsgBus** as CDC fanout — bridge consumer pattern unchanged.
- **PG as canonical state** — `live_trades` schema preserved (just one writer).

---

## 8. What this sacrifices

### 8.1 Existing mental model

Operators must learn `ntv3 <verb> <noun>` instead of 5 shell scripts + 12 ARCHITECTURE sections + 4 STRATEGY_DEPLOYMENT sub-procedures. Once-learned, fewer surfaces; during learning, friction.

### 8.2 YAML-as-edited-truth

YAML overlay is now **generated**; manual edits are re-validated against the dataclass at boot. Operators accept either (a) edit dataclass + regenerate, or (b) edit YAML + `ntv3 strategy validate` catches dataclass-incompat keys. Silently parsed typos no longer available — by design.

### 8.3 Multiple inheritance for shared lifecycle behaviour

5-mixin MRO retires. `class Foo(StrategyBase)` replaces `class Foo(OLM, PMM, SLG, DPK, Strategy)`. Access via `self._sl_gate.*`, `self._daily_kill.*` — composition over inheritance; slightly more verbose at call sites but unambiguous in method resolution.

### 8.4 In-process operator latency on `live_trades` mutations

`force_exit` / orphan-purge / dismiss-event round-trip rises from <50ms (manager → PG) to <500ms (`nui_commands` → bridge dequeue → mutation). Acceptable per audit (original choice "cheated for latency" per L1-06).

### 8.5 The 4 platform docs people have memorised

ARCHITECTURE.md, STRATEGY_DEPLOYMENT.md, SDK_INTEGRATION.md, STRATEGY_ARCHITECTURE.md all materially rewritten during B.1.1 + B.3.4. Existing operators must re-read.

### 8.6 `init-db.sh` and ~10 ad-hoc scripts

`setup-host-dirs.sh`, parts of `start.sh`, `restore.sh`, `emergency-restart.sh`, `cutover-from-v2.sh`, `preflight.sh` retire. External cron jobs/monitors switch to `ntv3 <verb>`.

### 8.7 6-12 weeks of platform-team focus

The migration is the budget. Realistic delay to next new-strategy onboarding: ~4 weeks vs. instant. Phase B.1.4 + B.3.4 are full migration focus; the rest are parallel-track.

---

## 9. Risk register

### 9.1 All 10 live strategies must keep running

**Plan:** old-shape (5-mixin + dataclass + YAML + per-strategy resolvers) runs alongside new-shape (`StrategyBase` + dataclass-as-truth + `Settings`) for the entire 3-month window. The bridge actor accepts both via a thin shim (`bridge_compat.py`); the manager queries both via a union view on `strategies` table; the SDK polls `nui_commands` for both (table is shape-agnostic).

**Failure mode:** a v2 strategy diverges silently in production. **Mitigation:** mandatory 48-hour side-by-side soak before cutover; equivalence asserted via `nui_audit_log` per-bar decision comparison + backtest verification gate (per `feedback_backtest_before_indicator_swap.md`).

### 9.2 Bridge actor contract change

`StrategyBase`'s use of `nautilus_sdk.bridge_client` differs from the current `nui_bridge_actor` direct method calls. **Mitigation:** keep `bridge_client` as a thin RPC shim over the existing bridge actor's PG `nui_commands` queue + Redis MsgBus subscriptions. Bridge actor code is unchanged in Phase B.1 + B.2; only in B.3.4 does the bridge gain `live_trades` sole-writer status (B-DB-3). The contract surface is purely additive until that final step.

### 9.3 Mixin collapse — semantic equivalence proof per absorbed mixin

Each of 5 mixins (`OrderLifecycleMixin`, `PositionMetadataMixin`, `SLGateMixin`, `DailyPnLKillMixin`, `Strategy`) absorbs into a `StrategyBase` sub-service. **Mitigation per mixin:**

| Mixin | Equivalence proof |
|---|---|
| `OrderLifecycleMixin` | `nautilus_sdk.lifecycle.OrderLifecycle` is built from the same `on_order_filled/rejected/canceled/expired` handlers. Unit tests: every existing OLM unit test runs against the new class. |
| `PositionMetadataMixin` | Direct port; identical methods. Soak-validate via `nui_audit_log` PositionId prefix tokens. |
| `SLGateMixin` | This is the riskiest absorb (16 gates + 7 strategies). Soak per-strategy via 48h side-by-side; assert identical gate decisions on > 99% of bars. |
| `DailyPnLKillMixin` | Direct port. Soak: assert identical realised-pnl computation matches the old chain. |
| `Strategy` (NT-core base) | Unchanged. `StrategyBase(Strategy)` adds composition, doesn't change the NT-core contract. |

### 9.4 The single `Settings` singleton becomes a contract surface for everything

`Settings` is `frozen=True` + `msgspec.Struct`; new fields default; lint rule `NT002` requires every field to have a default OR explicit ctor argument. `ntv3 settings validate` checks every field is reachable from the 9 known callers.

### 9.5 Instrument-provider sidecar becomes new SPOF

If the sidecar dies mid-trade, strategies fall back to cached in-memory instruments (valid for ~1h). After 1h, strategies degrade gracefully — they refuse to open NEW positions on instruments not cached but continue to manage existing positions. **Mitigation:** `nt-v3-instrument-provider` runs with `restart: always`; health-check every 30s; the manager dashboard surfaces sidecar state. Worst case: 1h of no-new-trades while sidecar is fixed.

### 9.6 Alembic squash mismatch

The `0001_initial_baseline.py` squash must produce a schema identical to the cumulative apply of init/01..init/35. **Mitigation:** generate `0001` via `pg_dump --schema-only` of a freshly-bootstrapped PG; round-trip test in CI compares the dump to a fresh Alembic apply; differences fail the build.

### 9.7 The `ntv3` CLI becomes a single point of operator failure

Every subcommand non-destructive by default; destructive ops require `--yes`; `ntv3 strategy retire` requires `--confirm-strategy-id=<id>`; every invocation logged to `nui_audit_log`.

### 9.8 The 4 platform docs

ARCHITECTURE / STRATEGY_DEPLOYMENT / SDK_INTEGRATION / STRATEGY_ARCHITECTURE all need rewriting. Each phase ends with a docs-sync mandatory PR; `ntv3 docs check` greps known doc paths for stale claims; failing blocks next phase.

### 9.9 Fleet not at steady state at migration start

S4 is in a crash loop now (`02_failure_modes_history.md` §1.2); three containers unhealthy. **Mitigation:** Phase B.1.1's first move is fixing firing-now incidents (AUD-035 `forbid_unknown_fields`, AUD-037 log dirs, AUD-046 sidecar). Migration begins only when fleet is in steady state.

### 9.10 Live trading P&L exposure during migration

Every migrated strategy runs DEMO for first 48h post-cutover. `ntv3 strategy promote-to-live <alias>` is a separate, manual, audited step.

---

## 10. Expected outcome (quantified)

| Metric | Today | Option B target | Source |
|---|---:|---:|---|
| Median follow-up commits per strategy add | **13** | **1–2** | `00_journey_today.md` headline |
| Files-to-add per new strategy | **8** (read-me) / **15** (counting all sources that must agree) | **4** (config.py, NT.py, STRATEGY.md, __init__.py) | `AUDIT_..._VERIFIED.md:20` (15 sources) → 3 sources |
| Distinct sources-must-agree | **15** | **3** (slug, dataclass, deploy.toml) | `AUDIT_..._VERIFIED.md:26` |
| `manager.py` top-level LoC | **5,327** | **~150** | AUD-002 |
| `manager.py` route count | **118** in one file | **6 × ~700 LoC sub-apps** | AUD-002 |
| PG DSN resolvers | **≥22** | **1** (`Settings.pg_dsn`) | AUD-025 |
| `except ImportError` sites platform-wide | **76** (17 in manager.py) | **0** outside `tests/` (lint-enforced) | AUD-048 |
| Mixin MRO layers per strategy | **5** | **2** | AUD-006 |
| `live_trades` writer processes | **4** | **1** (bridge) | AUD-019 |
| Init scripts | **33** (`ON_ERROR_STOP=0`) | **N Alembic revisions** with applied-versions ledger | AUD-021 + AUD-023 |
| Cold-start `/exchangeInfo` requests across fleet | **10** simultaneous | **1** (sidecar) | AUD-046 |
| Failure families firing | **10 of 17** (`02_failure_modes_history.md`) | **~0–2** (FM-17 audit churn + FM-18 cold-start BLOCK_START remain — but FM-18 is operational tuning, not a failure family) | `02_failure_modes_history.md` §A |
| Manager.py ImportError-suppression sites | **17** | **0** | AUD-048 |
| Strategy `cfg.*` silent-drop incidents per 30d | **6** distinct fields | **0** (forbid_unknown_fields=True structural) | FM-01 |
| Time from `git push` to "stable for 7 days" | **infinite-so-far for S2/S3/S7/S8** (4+ days, still not stable) | **≤7 days end-to-end** | `00_journey_today.md §1.1` |
| Lines of code deletable (one-shot at end of B.3) | — | **~18,200** (orphan tree 11,330 + V2 dashboard 6,290 + gates.py dead 506 + scripts ~80) | `01_complexity_inventory.md` §5.A |

---

## 11. Verifiable acceptance criteria

1. **`ntv3 strategy new` produces a strategy that runs without any post-edits to the platform.** Specifically: run `ntv3 strategy new s9/acceptance_demo`, implement only `on_bar` returning no-op, run `ntv3 strategy deploy`. Container reaches `(healthy)` within 90s. **Zero edits** to NT-V3 platform code required.

2. **All 10 existing strategies migrated and still trading.** `ntv3 fleet status --schema-version` shows 10/10 on `v2`. PnL per strategy in the 30d post-migration window deviates ≤ 1 std-dev from the 30d pre-migration window (no behavioural regression).

3. **Zero fix-the-framework commits in the 30 days after migration completes.** Defined as: no commit to NT-V3 platform repo OR `Nautilus_Strategies/shared/` matching `fix\(.*\):` that was caused by adding a new strategy in that 30-day window. (Strategy-internal fixes are still allowed.)

4. **Median PR-to-stable for a new strategy ≤ 2 days.** Measured by: time from PR open on a `feat(<slot>):` commit to a 7-day fix-free window on the strategy.

5. **Failure families FM-01, FM-02, FM-03, FM-04, FM-05, FM-08, FM-11, FM-12, FM-16 must not fire** in any 30d window after Phase B.3 completes. Each of these has a structural prevention (per §4) — if any fires, the prevention has a hole and Phase B.3 is incomplete.

6. **Manager.py top-level LoC ≤ 200.** Verified by `wc -l nui/manager/app.py`.

7. **PG DSN resolvers = 1.** Verified by `git grep -nE "def (resolve|read|_read)_(pg_)?dsn" -- '*.py' ':!nui/sdk/settings.py' ':!tests/'` returns zero hits.

8. **`except ImportError` outside `tests/` = 0.** Verified by `git grep -nE "except\s+ImportError" -- '*.py' ':!tests/'` returns zero hits.

9. **Orphan tree deleted.** `test -d /home/neelesh/NT-V3/strategy_actor` returns non-zero.

10. **Alembic at head on every boot.** Every container's startup log contains a line `assert_alembic_at_head: current == head == 'NNNN'`.

11. **`ntv3 strategy validate` passes on every strategy on `main`.** `for s in strategies.d/*.yml; do ntv3 strategy validate "$(basename $s .yml)"; done` returns 0.

12. **Instrument-sidecar metric:** Across all 10 strategies in any 24h window, total Binance `/exchangeInfo` requests = 24 ± 1 (one per hour from sidecar; previously 10+/restart).

---

## 12. Concrete sample artifacts (appendix)

### 12.1 Sample `strategies/S9/my_zvwap_strategy/config.py`

```python
"""S9 / MyZvwap — futures long z-score VWAP-revert. Dataclass IS the source of truth.
YAML is auto-generated; run `ntv3 strategy generate-yaml s9/my_zvwap` to refresh."""
from msgspec import Struct, field
from typing import Literal


class MyZvwapConfig(Struct, forbid_unknown_fields=True, frozen=True, kw_only=True):
    # identity (derived from strategies.d/<slug>.yml at boot)
    nui_strategy_id: str = ""
    nui_display_name: str = ""
    nui_mode: Literal["live", "demo", "paper"] = "demo"
    nui_venue: Literal["BINANCE"] = "BINANCE"
    # universe
    universe: list[str] = field(default_factory=list)
    symbol_map: dict[str, str] = field(default_factory=dict)
    # risk
    initial_equity: float = 450.0
    max_long_trades: int = 4
    max_short_trades: int = 0
    daily_pnl_kill_pct: float = -0.08
    futures_leverage: int = 5
    # gates (16 canonical — `ntv3 strategy validate` asserts set equality with CANONICAL_GATES)
    g1_enabled: bool = True
    g2_enabled: bool = True
    g3_enabled: bool = False
    g7_enabled: bool = True
    g8_enabled: bool = False
    g9_enabled: bool = True
    g_macro_enabled: bool = True
    gvwap_macro_enabled: bool = True
    sl_enabled: bool = True
    daily_pnl_kill_enabled: bool = True
    reg_v11_enabled: bool = True
    s13_enabled: bool = True
    s14_enabled: bool = True
    olm_enabled: bool = True
    futures_risk_enabled: bool = True
    position_metadata_enabled: bool = True
    # signal params
    zvwap_lookback_bars: int = 96
    zvwap_zscore_entry: float = -2.0
    zvwap_zscore_exit: float = 0.5
    # hot-reload knobs
    reload_safe_fields: tuple[str, ...] = ("zvwap_zscore_entry", "zvwap_zscore_exit", "max_long_trades")
```

### 12.2 Sample `deploy.toml` — the only hand-edited deploy knob

```toml
# strategies/S9/my_zvwap_strategy/deploy.toml
[deploy]
alias        = "s9-my-zvwap"             # the slug; THE source-of-truth identifier
slot         = "S9"
image_tag    = "nt-v3-nautilus-runner:latest"
cpu_limit    = "1.5"
mem_limit    = "1024M"

[strategy]
class_path   = "S9.my_zvwap_strategy.MyZvwap_NT:MyZvwap_NT"
config_class = "S9.my_zvwap_strategy.config:MyZvwapConfig"

[venue]
binance_mode = "${BINANCE_MODE}"          # demo | live ; from env at deploy time
```

`strategies.d/s9-my-zvwap.yml` is generated from this + `MyZvwapConfig` defaults. Operators do not edit it.

### 12.3 Sample CLI session: `ntv3 strategy new → validate → deploy`

```
$ ntv3 strategy new s9/my_zvwap --slot=futures-long --venue=binance
 Scaffolding strategies/S9/my_zvwap_strategy/
  + __init__.py
  + config.py            (MyZvwapConfig, msgspec.Struct, forbid_unknown_fields=True)
  + MyZvwap_NT.py        (extends nautilus_sdk.StrategyBase)
  + STRATEGY.md          (TODO blocks for: identity, universe, gates, signal logic)
  + deploy.toml          (alias=s9-my-zvwap, slot=S9, image=runner:latest)
 Next: implement on_bar in MyZvwap_NT.py, then `ntv3 strategy validate s9/my_zvwap`

$ $EDITOR strategies/S9/my_zvwap_strategy/MyZvwap_NT.py
  ... operator implements the z-score VWAP-revert signal in 60 lines ...

$ ntv3 strategy validate s9/my_zvwap
[1/6] gate uniformity ............. ok (16/16 canonical gates declared)
[2/6] MRO snapshot ................ ok (StrategyBase 2-layer; no extra mixins)
[3/6] mixin signature snapshot .... ok (composed sub-services use canonical signatures)
[4/6] strategy_id derivation ...... ok (slug=s9-my-zvwap, derived=s9_my_zvwap_binance_nt)
[5/6] forbid_unknown_fields ....... ok (MyZvwapConfig)
[6/6] dsn-loader uniqueness ....... ok (no bare DSN reads in MyZvwap_NT.py)

  Smoke test: ntv3 strategy smoke-test s9/my_zvwap
  Backtest:   ntv3 strategy backtest s9/my_zvwap --since=2026-01-01

$ ntv3 strategy generate-yaml s9/my_zvwap
 Generated strategies/S9/my_zvwap_strategy/strategy_config.yaml (51 keys, 0 drift)
 Generated strategies.d/_internal/s9-my-zvwap.yml.template (committed)

$ git add . && git commit -m "feat(s9): new MyZvwap futures long strategy" && git push
$ gh pr create  # ... review + merge ...

$ ntv3 strategy deploy s9-my-zvwap
[1/8] Read deploy.toml: alias=s9-my-zvwap slot=S9 image=runner:latest
[2/8] Generated strategies.d/s9-my-zvwap.yml (derived label, env, dsn-file refs)
[3/8] Created ./logs/s9-my-zvwap (1000:1000)
[4/8] ntv3 db migrate (current=0004, head=0004) ok
[5/8] ntv3 db drain-check ok (0 idle-in-tx sessions > 60s)
[6/8] ntv3 fleet check ok (12 invariants)
[7/8] docker compose up -d s9-my-zvwap
[8/8] Health probe: starting... healthy (7s; sidecar instrument cache hit; 0 -1003 lines)

 strategy 's9-my-zvwap' is live (DEMO mode)
 dashboard: https://localhost:8095/strategies/s9_my_zvwap_binance_nt
 promote to live (after 48h soak): ntv3 strategy promote-to-live s9-my-zvwap
```

### 12.4 Sample manager `app.py` (~150 LoC)

```python
# nui/manager/app.py
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app

from nui.sdk.settings import Settings
from nui.manager.auth.router import router as auth_router
from nui.manager.strategies.router import router as strategies_router
from nui.manager.trades.router import router as trades_router
from nui.manager.admin.router import router as admin_router
from nui.manager.sse.router import router as sse_router
from nui.manager.system.router import router as system_router
from nui.manager.sse.queues import QueueRegistry
from nui.manager.db import PGPool
from nui.manager.redis_client import RedisRevoke
from nui.manager.strategies.resolver import StrategyNameResolver


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.load()
    app.state.settings   = settings
    app.state.pg         = await PGPool.connect(settings.trading_ops_dsn)
    app.state.redis      = await RedisRevoke.connect(settings.redis_host, settings.redis_port)
    app.state.sse_queues = QueueRegistry()
    app.state.resolver   = StrategyNameResolver.load()
    try:
        yield
    finally:
        await app.state.pg.close()
        await app.state.redis.close()
        app.state.sse_queues.shutdown()


def make_app() -> FastAPI:
    settings = Settings.load()
    app = FastAPI(title="NT-V3 NUI Manager", version="3.2.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in (settings.cors_origins or "").split(",") if o.strip()],
        allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
    )
    app.include_router(auth_router,       prefix="/api/v1/auth",       tags=["auth"])
    app.include_router(strategies_router, prefix="/api/v1/strategies", tags=["strategies"])
    app.include_router(trades_router,     prefix="/api/v1",            tags=["trades"])
    app.include_router(admin_router,      prefix="/api/v1/admin",      tags=["admin"])
    app.include_router(sse_router,        prefix="/api/v1/sse",        tags=["sse"])
    app.include_router(system_router,     prefix="/api/v1",            tags=["system"])
    app.mount("/metrics", make_asgi_app())
    from fastapi.staticfiles import StaticFiles
    app.mount("/static/v3", StaticFiles(directory="nui/manager/static/v3/dist"), name="v3")
    return app


app = make_app()
```

### 12.5 Sample sub-app file: `nui/manager/strategies/router.py` (shape only)

```python
# nui/manager/strategies/router.py (~700 LoC total; top + 1 route shown)
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from typing import Literal
from nui.manager.auth.dependencies import require_operator
from nui.manager.strategies.lifecycle import LifecycleService

router = APIRouter()

def get_lifecycle(request: Request) -> LifecycleService:
    return LifecycleService(
        pg=request.app.state.pg,
        resolver=request.app.state.resolver,
        settings=request.app.state.settings,
    )

class LifecycleAction(BaseModel):
    action: Literal["restart", "pause", "resume", "logs"]
    lines: int = 200

@router.post("/{sid}/lifecycle", dependencies=[Depends(require_operator)])
async def strategy_lifecycle(sid: str, action: LifecycleAction,
                             lifecycle: LifecycleService = Depends(get_lifecycle)):
    # AUD-008 / B-NUI-3: operators reason about strategy IDs, not container names.
    op_id = await lifecycle.queue_action(sid=sid, action=action.action, lines=action.lines)
    return {"op_id": op_id, "status": "queued"}
# ... ~25 more routes, all sharing the same DI pattern; no module-scope globals ...
```

### 12.6 Sample boot-time migration-freshness error

```
$ docker compose up -d s2-zvwap-strategy
$ docker logs nt-v3-s2-zvwap-strategy 2>&1 | head -30
2026-05-22T10:14:01 INFO  S2-ZVWAP-BINANCE-NT.boot: nautilus_sdk version 3.2.0
2026-05-22T10:14:01 INFO  S2-ZVWAP-BINANCE-NT.boot: Settings.load() ok (pg_dsn=********, ...)
2026-05-22T10:14:01 INFO  S2-ZVWAP-BINANCE-NT.boot: alembic.current = 0003
2026-05-22T10:14:01 INFO  S2-ZVWAP-BINANCE-NT.boot: alembic.head    = 0004
2026-05-22T10:14:01 CRITICAL S2-ZVWAP-BINANCE-NT.boot: REFUSE_TO_BOOT: Alembic migrations out of date.
                            current=0003 head=0004.
                            On this node, applied:
                              0001_initial_baseline (2026-04-25)
                              0002_live_trades_unique_open (2026-05-16)
                              0003_nui_commands_op_id_unique (2026-05-19)
                            Pending:
                              0004_schema_migrations_replaces_dba_log (NEW)
                            Run on the manager:  ntv3 db migrate  (then restart this strategy).
                            See `01_complexity_inventory.md` L2-04 / AUD-021.
2026-05-22T10:14:01 INFO  S2-ZVWAP-BINANCE-NT.boot: exit code 78 (CONFIG_ERROR)
```

The strategy refuses to start. No silent partial-schema operation. Compare to today: a missing migration could let the strategy boot and silently misbehave for days (`feedback_pg_drain_check_before_ddl.md`).

### 12.7 Sample `ntv3 fleet check` output

```
$ ntv3 fleet check
[invariant  1/12] all strategies.d/*.yml aliases have matching ./logs/<alias>/ dirs
                  10/10 dirs present; ownership 1000:1000 for all  ........ ok
[invariant  2/12] no `except ImportError` outside tests/ (lint NT001)
                  0 violations across 184 .py files  ........................ ok
[invariant  3/12] no bare DSN resolver outside nui/sdk/settings.py (lint NT003)
                  0 violations across 184 .py files  ........................ ok
[invariant  4/12] strategy_id agreement: slug == env == label == PG == dataclass
                  10/10 strategies; all 5 derived from slug  .................. ok
[invariant  5/12] GATE_REGISTRY uniformity: every dataclass declares all 16 gates
                  10/10 strategies  .......................................... ok
[invariant  6/12] forbid_unknown_fields=True on every StrategyConfig subclass
                  10/10 strategies  .......................................... ok
[invariant  7/12] StrategyBase MRO: no strategy inherits >2 layers
                  10/10 strategies (all on v2)  .............................. ok
[invariant  8/12] live_trades writer: only bridge process has INSERT/UPDATE/DELETE
                  1 writer (bridge); 0 from manager/SDK/healer  .............. ok
[invariant  9/12] Alembic at head on every container
                  10/10 strategies + manager + bridge  ....................... ok
[invariant 10/12] instrument-sidecar: 1 container, healthy, last refresh < 1h
                  ok (refreshed 14m ago, 3,584 instruments)  ................. ok
[invariant 11/12] no `pg_notify('force_exit')` LISTEN/producer code
                  0 grep hits (handler deleted in B.1.2)  .................... ok
[invariant 12/12] docs sync: 0 references to strategy_actor/shared/ in docs/sys_docs/
                  ok (deleted in B.1.1)  ..................................... ok
Fleet: HEALTHY (12/12 invariants)
```

---

*Read-only on existing files. One new file written: `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/04_redesign_option_B_aggressive.md` (this document).*
