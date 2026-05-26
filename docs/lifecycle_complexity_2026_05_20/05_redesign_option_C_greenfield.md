# Option C — Greenfield within Compatibility Envelope

**Date:** 2026-05-20
**Status:** Architectural proposal
**Inputs:** `AUDIT_NT-V3_2026_05_20_VERIFIED.md`, `AUDIT_NT-V3_2026_05_20_TODO_VERIFIED.md`, `00_journey_today.md`, `01_complexity_inventory.md`, `02_failure_modes_history.md`
**Compatibility envelope (preserved, UNCHANGED):** NT-core runtime · PostgreSQL system-of-record · Redis MsgBus · container-per-strategy · Binance adapter · all 10 live strategies keep trading

---

## 1. Vision (one paragraph)

**Treat NT-V3 v3.0 as a working v1 prototype, then write v2 from scratch with everything we've learned — same NT-core engine underneath, but a single declarative `strategy.toml` plus one signal file is all an author writes, and one `ntv3 deploy <name>` command provisions the overlay, log dir, PG row, bridge wiring, and manager registration atomically.** New strategies stabilise on first boot because the 8 silent-failure surfaces we shipped in v1 (FM-01 unknown-field drop, FM-03 strategy_id 5-place agreement, FM-04 gate non-uniformity, FM-05 hardcoded log dirs, FM-08/FM-11 mixin drift, FM-09 unmounted configs, FM-16 silent ImportError) are eliminated by construction, not by patch. The 10 v1 strategies keep trading through a thin `LegacyStrategyAdapter` — the only piece of v1 code that survives in v2 — until each is migrated one at a time. This is a 3-4 month investment for one engineer, not 3 weeks, and the cost is honestly named: we are deleting ~135K → ~90K platform LoC, retiring the 5-mixin stack, retiring `manager.py`'s 5,327-LoC monolith, retiring `nui_bridge_actor.py`'s 5,621-LoC monolith, and replacing them with ~10,500 LoC of opinionated, schema-driven, single-responsibility components.

---

## 2. What survives from v1 + what gets rebuilt

### 2.1 SURVIVES (compatibility envelope)

| Component | Why it survives | Source-of-truth in v2 |
|---|---|---|
| NT-core runtime (Rust/Python `nautilus_trader`) | The trading engine itself; OMS, OrderBook, MessageBus, Cache, exec. Replacing is years of work (L4-03 ESSENTIAL). | Vendored at the same locked version; v2 wraps but never patches. |
| PostgreSQL as system-of-record | Persistence + cross-process truth; works well at current scale. | New schema namespace `v2.*`; v1 tables coexist during migration (`live_trades` → `v2.trades`, etc.). |
| Redis MsgBus | NT-core's external MsgBus; Phase 7 cancellation made this permanent (L4-02 ESSENTIAL). | Unchanged. |
| Container-per-strategy topology | Independent failure domains; OOM isolation; per-strategy secret scoping (L4-04 ESSENTIAL). | Unchanged. Overlay files now generated. |
| Binance adapter | NT-core's `BinanceLiveExecClient` + `BinanceLiveDataClient`. | Unchanged. Credential resolution centralised through `ntv3.runtime.Settings`. |
| Label-based fleet discovery | `docker ps --filter label=nautilus.strategy_id` (L4-07 ESSENTIAL). | Unchanged. Labels now generated, not hand-written. |
| The 10 live strategies' signal logic | The actual edge — entries, exits, sizing, indicators. | Hosted unmodified inside `LegacyStrategyAdapter` until migrated. |

### 2.2 GETS REBUILT

| Component | v1 LoC | v2 LoC target | What it absorbs |
|---|---:|---:|---|
| **`ntv3` CLI** (NEW) | 0 | ~2,000 | All operator-facing surface — replaces docker-passthrough endpoints (AUD-008), Telegram raw container names, scattered scripts (`start.sh`, `stop.sh`, `restore.sh`, `emergency-restart.sh`, `preflight.sh`, `setup-host-dirs.sh`, `cutover-from-v2.sh`). |
| **`ntv3.sdk` (StrategyBase + hooks)** | ~4,250 LoC (S6 AT-V11) per strategy; 5-mixin stack ~11,330 LoC of shared mixins | ~3,000 (framework) + ~200–500 per strategy | Replaces `OrderLifecycleMixin` + `PositionMetadataMixin` + `SLGateMixin` + `DailyPnLKillMixin` + `init_nui_and_pg` + `register_force_exit_callback` + `_run_pg6_bootstrap` + `nui_pg_wiring.py` + `boot_checks.py` + half of `nui_bridge_actor.py`. Hand-rolled per-strategy framework boilerplate dies. |
| **`ntv3.manager`** | `manager.py` 5,327 LoC (118 routes, 144 functions, 0 APIRouter) + `ui_assets.py` 6,727 LoC (6,290 dead V2) + 7 sibling files | ~1,500 (FastAPI app w/ proper APIRouter modules) | Absorbs AUD-002 (monolith), AUD-003 (V2 dashboard rollback), AUD-008 (docker passthrough → strategy-keyed `/lifecycle`), AUD-019 manager-as-PG-writer (operator writes route through bridge), AUD-048 17 ImportError sites in `manager.py`. |
| **`ntv3.bridge`** | `nui_bridge_actor.py` 5,621 LoC (live) + 5,622 LoC (orphan) = 11,243 LoC across 2 copies | ~2,000 (single copy, single class per concern) | Absorbs the live actor (single command socket, single writer per table); kills the orphan tree (AUD-001, 11,330 LoC) and AUD-004 dual-copy drift. Documents the ARCHITECTURE.md §3.2 fiction (AUD-007, D-6) away by making it match reality. |
| **`ntv3.runtime.Settings`** | ≥22 DSN resolvers (L2-01, AUD-025) + 5 Binance credential sources (L3-05) + 76 silent `except ImportError` sites (L4-06, AUD-048) | ~400 | One Pydantic-v2 settings model, one resolver, loud failure on misconfig. Kills FM-02 + FM-16 by construction. |
| **`ntv3.cli.deploy` generator** | `setup-host-dirs.sh` hardcoded 4-tuple (FM-05/AUD-037 firing now) + per-strategy YAML hand-edits + `_TEMPLATE_DO_NOT_RUN.yml.example` rename trap (AUD-045/AUD-052) | ~600 | All overlay/log-dir/PG-row/bridge-wiring/manager-registry creation happens in one atomic operation. |
| **Schema-driven config (`ntv3.config`)** | `NautilusConfig` no `forbid_unknown_fields=True` (AUD-035, FM-01 P0 critical) + msgspec.Struct + YAML overlay + `GATE_REGISTRY.md` paper contract + dataclass defaults | ~500 | Pydantic v2 models with `model_config = {"extra": "forbid"}` everywhere. AUD-035 silent-drop class **eliminated by construction**. AUD-036 gate-registry uniformity becomes a model field, not a doc. |
| **`LegacyStrategyAdapter`** | (none — invented for migration) | ~1,000 | The one piece of v1 code that survives. Wraps each v1 strategy's 5-mixin stack into a v2-compatible boot path so the fleet keeps trading during migration. |

**Net platform LoC trajectory:** v1 ~135K total (NT-V3 51,781 + Strategies 82,998 across both `.py` trees) → v2 ~90K (delete orphan ~11.3K, V2 dashboard ~6.3K, mixin stack consolidation ~8K, manager monolith net move + ~4K of dead routes, ~5K of dead init/SQL/shims, ~5K of converged DSN resolvers + credential paths + ImportError fallbacks, ~6K of converged strategy framework hand-rolls across 10 strategies).

---

## 3. The new strategy lifecycle (CLI + single-file)

### 3.1 Three commands. Idea → running.

```bash
# 1. Scaffold a new strategy slot.
$ ntv3 init S9 --kind futures --label "S9 BollingerSqueeze"
  created strategies/S9/strategy.toml      (50 lines)
  created strategies/S9/signal.py          (40 lines stub)
  created strategies/S9/tests/test_signal.py
  next: edit signal.py, then 'ntv3 dev S9'

# 2. Local dry-run with simulated market data + hot reload.
$ ntv3 dev S9
  [dev] hot-reload watching strategies/S9/
  [dev] feeding synthetic BTC/ETH/SOL 1h bars at 100x
  [dev] gates evaluated: 14/14 passing
  [dev] simulated entry: BUY 0.012 BTC @ 67431.20 (paper)
  ^C clean shutdown

# 3. Atomic deploy to demo. One command. One transaction.
$ ntv3 deploy S9 --env demo
  [deploy] validating strategy.toml ... ok
  [deploy] generating strategies.d/s9-bbsqueeze.yml ... ok
  [deploy] creating logs/s9-bbsqueeze/ (neelesh:neelesh) ... ok
  [deploy] inserting v2.strategies(s9-bbsqueeze) row ... ok
  [deploy] registering with bridge (PG NOTIFY v2_register) ... ok
  [deploy] registering with manager (POST /api/v2/strategies) ... ok
  [deploy] starting container nt-v3-s9-bbsqueeze ... ok
  [deploy] waiting for /health ... ok (3.2s)
  [deploy] first BTC bar received, gates evaluating ... ok (12.4s)
  S9 deployed. Status: https://nt-v3.local:8095/v2/strategies/s9-bbsqueeze
```

**Total: 1 file authored (`signal.py`) + 1 file edited (`strategy.toml`) + 3 commands.**

### 3.2 What this kills

| Family / Audit ID | How it dies in v2 |
|---|---|
| **FM-01** (AUD-035) silent YAML drift | `strategy.toml` validated by Pydantic v2 with `extra="forbid"`. Unknown key → boot fails loudly. CI lints all `strategy.toml` files on every push. |
| **FM-03** (AUD-040) strategy_id 5-place agreement | The TOML filename is the slug. Everything else (env var, label, PG row, dataclass field, NUI display) is derived from it at deploy time by the generator. **5 sources → 1.** |
| **FM-04** (AUD-036) gate registry non-uniformity | `gates` is a typed list in `strategy.toml`; the registry is a Python enum (`ntv3.gates.GateId`); unknown IDs error at validation. No more "S4 missing `gvwap_macro_enabled`" because the model demands a complete list. |
| **FM-05** (AUD-037) hardcoded log-dir 4-tuple | `ntv3 deploy` creates `logs/<slug>/` with `$MGR_UID:$MGR_GID`. `setup-host-dirs.sh` deleted. |
| **FM-08** (AUD-006) mixin MRO drift | No mixins. `StrategyBase` is one class with typed hooks. MRO is no longer authoring surface. |
| **FM-09** (AUD-009) telegram-relay unmounted configs | Telegram-relay deleted; replaced by `ntv3 telegram-bot` subcommand that calls the same internal `/api/v2/strategies/{slug}` the manager UI does. One source of metadata. |
| **FM-11** (AUD-047) `_sl_on_btc_bar` signature breakage | No public method-level mixin contract; SDK hooks are typed and snapshot-tested in the SDK CI, not per-strategy. |
| **FM-13** (AUD-002) manager monolith | New manager is 1,500 LoC across 6 APIRouter files. No route exceeds 30 lines. |
| **FM-15** (AUD-019) live_trades multi-writer fan-in | Bridge is the **only** writer to `v2.trades`. Manager + SDK + healer queue commands; bridge dequeues. One writer per table is enforced by a CI grep test. |
| **FM-16** (AUD-048) 76 silent `except ImportError` | `ntv3.runtime.Settings` is the import root. Modules import normally. Lint rule (`ruff` `S110` + project-local `no-silent-import`) bans bare `except ImportError`. |

### 3.3 Accidentals from the inventory eliminated

| Inventory ID | v1 cost | v2 disposition |
|---|---|---|
| L1-01 manager monolith | 5,327 LoC | New 1,500 LoC FastAPI w/ APIRouter |
| L1-02 V2 dashboard rollback | 6,290 LoC + 4.3 MB | Not ported. Rollback is git tag. |
| L1-03 docker passthrough | 5 endpoints | Replaced by `/api/v2/strategies/{slug}/lifecycle` + CLI |
| L1-04 dual command sockets | ~60 LoC dead + 25 LoC doc fiction | Single PG NOTIFY `v2_cmd` channel; ARCHITECTURE.md rewritten |
| L1-05 / L4-06 / L3-03 silent ImportError | 76 sites | `ntv3.runtime` is single import root; bare `except ImportError` lint-banned |
| L1-06 manager-as-PG-writer | 3 manager UPDATE/DELETE sites | Manager writes to `v2.commands`; bridge dequeues |
| L1-07 telegram-relay reparse | ~120 LoC | telegram-relay retired; `ntv3 telegram-bot` consumes same API |
| L1-08 ARCHITECTURE.md §3.2 fiction | 25 LoC doc | Rewritten in v2 architecture doc; old doc deleted |
| L2-01 22+ DSN resolvers | ~250 LoC scattered | `ntv3.runtime.Settings.pg_dsn(kind)` |
| L2-02 / FM-15 4-writer live_trades | 57 mutation sites | Bridge sole writer; v2.trades schema |
| L2-03 metadata KV bag | 12 writers | Per-feature typed tables in `v2.*` namespace |
| L2-04/05 ON_ERROR_STOP=0 + no ledger | 33 init scripts | Alembic with applied-versions ledger |
| L2-06 39 raw conn.commit() | 39 sites | `with conn:` transactions; non-autocommit by default |
| L2-07 / L4-09 orphan tree | 11,330 LoC | DELETED. Not ported. |
| L2-08 50-col live_trades drift | 6 ALTERs | Single Pydantic model + Alembic migration |
| L2-10 metadata seed asymmetry | 7/1 row split | All strategies UPSERT the same key set at boot |
| L3-01 strategy_id 5-place | 5 sources | 1 source (TOML filename) |
| L3-02 YAML+dataclass dual | 11/36 fields silently default | TOML is sole declaration |
| L3-04 missing forbid_unknown_fields | every Config subclass | Pydantic `extra="forbid"` everywhere |
| L3-05 5 Binance credential sources | 5 sources | `ntv3.runtime.Settings.binance` |
| L3-09 setup-host-dirs.sh hardcoded | FIRING NOW | Generator creates dirs at deploy |
| L3-10 gate registry violated | 4 cardinalities | Enum-driven, validated at boot |
| L3-11 mixin MRO drifted | 4 strategies missing mixins | No mixin stack — single base class |
| L4-08 health-monitor static list | 1 env var | Label-driven discovery for everything |
| L4-10 WS-1/2/3 interim leftovers | LISTEN dead code, pg_dual_write shim | Not ported |

**Tally:** 22 ACCIDENTAL items from the inventory eliminated by construction. 7 ACCIDENTAL-BUT-SUNK items relieved by replacement (you don't pay to remove them; the replacement absorbs the role). 8 ESSENTIAL items preserved.

---

## 4. The 4 new components built from scratch

### 4.1 `ntv3` CLI — ~2,000 LoC Python (Typer + Rich)

**Module layout:**
```
ntv3/
├── cli/
│   ├── __init__.py
│   ├── main.py          ~150  entry, top-level argparser via Typer
│   ├── init.py          ~250  'ntv3 init' — scaffolding
│   ├── dev.py           ~350  'ntv3 dev' — hot-reload + simulated bars
│   ├── validate.py      ~200  'ntv3 validate' — lint + schema check
│   ├── deploy.py        ~400  'ntv3 deploy' — overlay/dir/PG/bridge/manager
│   ├── status.py        ~150  'ntv3 status'
│   ├── logs.py          ~120  'ntv3 logs' — tail + filter, via docker SDK
│   ├── force_exit.py    ~80   'ntv3 force-exit'
│   ├── rollback.py      ~150  'ntv3 rollback'
│   └── telegram_bot.py  ~150  'ntv3 telegram-bot' — same API the manager uses
└── tests/cli/           ~400  pytest, no docker dependency in CI
```

**Verbs:**

| Command | Action | What it absorbs from v1 |
|---|---|---|
| `ntv3 init <slug> [--kind futures\|spot] [--label …]` | Generate `strategies/<slug>/{strategy.toml,signal.py,tests/}` | Replaces the operator's mental checklist + `demo_strategy/` copy-paste template (FM ranking #4 §5 in 00_journey_today.md). |
| `ntv3 dev <slug>` | Local boot; hot-reload `signal.py`; simulated bars from PG market-data tier or `/tmp/synthetic`; no Binance | Replaces "deploy + watch crash + edit + rebuild" loop. Kills steps i, j, k in the canonical journey (00_journey_today.md §2). |
| `ntv3 validate <slug>` | Pydantic validate `strategy.toml`, lint `signal.py`, check gate IDs against registry, dry-import the SDK contract | Replaces ad-hoc grep-driven checks. Hook into pre-commit + CI. |
| `ntv3 deploy <slug> --env {demo,prod}` | Atomic: render overlay → create log dir → UPSERT `v2.strategies` row → PG NOTIFY `v2_register` → POST `/api/v2/strategies` → `docker compose up -d` → poll `/health` | Replaces 8-file touch-point dance + setup-host-dirs.sh + manual PG seed + manual bridge wiring. Transaction-rolls-back on any failure. |
| `ntv3 status [--all\|<slug>]` | Rich-formatted: container health + PG row state + bridge connection + last bar + last trade | Replaces `docker ps` + `psql` + dashboard click-through. One screen. |
| `ntv3 logs <slug> [--since 10m] [--grep PATTERN]` | docker SDK + structlog parse; coloured | Replaces 5 telegram-relay endpoints + `docker logs` ergonomics gap. |
| `ntv3 force-exit <slug> <symbol> [--all]` | PG NOTIFY `v2_cmd` with idempotent `op_id` | Replaces both AUD-007 LISTEN dead path + AUD-049 missing UNIQUE on nui_commands. |
| `ntv3 rollback <slug>` | Stop container → revert PG row → tombstone overlay → bridge deregister; all atomic | Replaces the 3-7 manual steps in emergency-restart.sh. |
| `ntv3 telegram-bot serve` | Long-running process; consumes `/api/v2/strategies/<slug>` and `/lifecycle`; never reads YAML | Replaces telegram-relay's `_load_strategy_yaml` (FM-09 firing now). |

**Sample session:** see §12.3 below.

### 4.2 New SDK — ~3,000 LoC; replaces 5-mixin stack + manual scaffolding

**Module layout:**
```
ntv3/sdk/
├── __init__.py                  re-exports StrategyBase, hook types, errors
├── base.py                ~400  StrategyBase — single class, no mixins
├── hooks.py               ~150  TypedDict / dataclass types for on_bar/on_trade/on_signal/on_kill
├── gates.py               ~600  GateId enum + GateRegistry; all 16+ gates as composable callables
├── risk.py                ~350  RiskEnvelope, daily kill, circuit breaker
├── lifecycle.py           ~400  on_start/on_stop, NT Cache hydration, PG warm-load
├── persistence.py         ~300  fill_handlers, on_save/on_load, atomic transitions
├── signing.py             ~150  thin wrapper over NT-core BinanceHttpClient; no `strategies/shared/signing.py`
├── instruments.py         ~200  shared instrument provider client (sidecar, see §4.5)
├── telemetry.py           ~150  structlog + Redis metrics; no per-strategy log-dir contracts
└── tests/sdk/             ~400  signature-snapshot tests, hook-contract tests
```

**Strategy author surface (the only Python they write):**

```python
# strategies/S9/signal.py — total file <200 LoC for typical strategy
from ntv3.sdk import StrategyBase, OnBar, Signal, Side
from ntv3.sdk.hooks import register

class S9_BBSqueeze(StrategyBase):
    """Bollinger squeeze break-out, futures, 1h."""

    @register("on_bar", timeframe="1h")
    def on_1h_bar(self, bar: OnBar) -> Signal | None:
        st = self.state[bar.symbol]
        st.bb_upper, st.bb_lower, st.bb_mid = self.indicators.bbands(
            bar.close_series, period=self.cfg.bb_period, std=self.cfg.bb_std
        )
        if st.bb_squeeze_just_broke_out_up(bar):
            return Signal(side=Side.LONG, size=self.size_from_risk_envelope(bar))
        if st.bb_squeeze_just_broke_out_down(bar):
            return Signal(side=Side.SHORT, size=self.size_from_risk_envelope(bar))
        return None

    @register("on_signal")
    def filter_signal(self, sig: Signal) -> Signal | None:
        # Optional. Gates are declarative in strategy.toml; this hook is for
        # strategy-specific extras the gates can't express.
        return sig
```

**No mixins.** No `super().__init__()` chain. No `_run_pg6_bootstrap`. No `assert_bnb_burn_disabled`. No `init_nui_and_pg`. No `register_force_exit_callback`. No `on_order_filled` + `on_order_rejected` + `on_order_canceled` + `on_order_expired` boilerplate. All of that lives in `StrategyBase`, configured by `strategy.toml`.

**Hook contract is typed and CI-snapshot-tested in the SDK itself** (kills AUD-047 / FM-11 by construction — the snapshot test lives next to the canonical type, not next to each consumer).

**Gate composition is declarative** (kills AUD-036 / FM-04):
```toml
[gates]
order = ["g1_btc_regime", "g9_volume_burst", "g7_volume_sort", "gvwap_dev"]
g1_btc_regime = { rc1_window_days = 30, ema_fast = 12, ema_slow = 26 }
g9_volume_burst = { multiplier = 2.5 }
g7_volume_sort = { top_n = 30 }
gvwap_dev = { min_pct = 0.4, max_pct = 4.0 }
```

The SDK resolves these into a chain at boot; missing IDs error loudly; unknown IDs error loudly; the registry is a Python enum, not a markdown file.

### 4.3 New manager — ~1,500 LoC FastAPI app

**Module layout:**
```
ntv3/manager/
├── __init__.py
├── app.py                 ~150  FastAPI()+lifespan+CORS+auth wiring only
├── routes/
│   ├── auth.py            ~200  login, refresh, revoke (Redis-backed rate limiter)
│   ├── strategies.py      ~300  GET/POST /api/v2/strategies, /<slug>/{state,trades,pnl,lifecycle}
│   ├── system.py          ~150  /api/v2/system/{health,metrics}
│   ├── risk.py            ~150  /api/v2/risk/{portfolio,exposure,kill}
│   ├── reports.py         ~150  /api/v2/reports/* (read-only PG views)
│   └── dashboard.py       ~100  serves static dist/ + SSE bus only
├── auth/                  ~150  JWT issue/verify; Redis-backed revocation + rate-limit
├── ntbus.py               ~100  Two-queue SSE → NTBus front-end protocol (from NUI Wave 5)
└── tests/manager/         ~400
```

**What it absorbs from v1:**

| v1 surface | v2 disposition |
|---|---|
| `manager.py` 5,327 LoC, 118 routes (AUD-002) | Partitioned across 6 APIRouter files, each ≤30 routes (per `AUDIT_..._TODO_VERIFIED.md:73-76` acceptance criteria). |
| `ui_assets.py` 6,727 LoC (V2 dashboard, AUD-003) | NOT ported. `/v2` rollback path retired. Static dist served from one route. |
| 5 docker-passthrough endpoints (AUD-008) | Replaced by `/api/v2/strategies/{slug}/lifecycle` with verbs `{restart,pause,resume,logs,force_exit,rollback}`. Manager translates slug → container internally; UI never sees container names. |
| 3 manager UPDATE/DELETE sites on `live_trades` (AUD-019) | Manager writes to `v2.commands`; bridge dequeues. Single-writer-per-table contract holds. |
| `_strategy_capability_enabled` duplicated across commands.py + queries.py (AUD-009 / N-M3) | Single reader in `routes/strategies.py`; telegram-bot calls the same endpoint. |
| Auth in-process rate-limiter + ephemeral secret fallback (AUD-011) | Redis-backed rate limit + loud-fail on missing `NAUTILUS_UI_SECRET_FILE`. |
| 17 ImportError-suppression sites in `manager.py` (AUD-048) | Zero. `ntv3.runtime` is the import root; lint rule bans bare `except ImportError`. |
| `/admin/pg/{vacuum,migrate}` on user surface (AUD-012) | Moved to a sidecar cron; manager has no PG-admin verbs. |
| SQLite-era `?` placeholder shim (AUD-028) | Not ported. Native `%s` everywhere. |

### 4.4 New bridge — ~2,000 LoC; v2 replacement of `nui_bridge_actor.py`

**Module layout:**
```
ntv3/bridge/
├── __init__.py
├── actor.py               ~300  v2 BridgeActor (single Actor subclass, NT-core compatible)
├── command_socket.py      ~250  PG LISTEN/NOTIFY 'v2_cmd' — the ONLY external command socket
├── writers/
│   ├── trades.py          ~250  SOLE writer for v2.trades — INSERT…ON CONFLICT DO UPDATE
│   ├── order_events.py    ~150  SOLE writer for v2.order_events
│   ├── metadata.py        ~150  SOLE writer for v2.strategy_metadata
│   └── reconciliation.py  ~250  cache→PG projection, idempotent
├── log_truth_filter.py    ~250  log-truth admit rules (rule a/b from v1, preserved)
├── pg_listener.py         ~150  reconnect logic; one notify channel only
└── tests/bridge/          ~400  single-writer-per-table assertion test, idempotency test
```

**What it absorbs from v1:**

| v1 surface | v2 disposition |
|---|---|
| `nui_bridge_actor.py` 5,621 LoC live (AUD-005, 111 methods on one class) | Partitioned into 6 modules by concern. No single file >300 LoC. |
| `nui_bridge_actor.py` 5,622 LoC orphan (AUD-001) | DELETED. Not ported. |
| Two command sockets — LISTEN `force_exit` (dead) + SDK PG poll (live) (AUD-007, L1-04, D-6) | One channel: `v2_cmd`. Bridge LISTENs, SDK does not poll, manager NOTIFYs. ARCHITECTURE.md §3.2 fiction deleted. |
| 4-writer fan-in on `live_trades` (AUD-019, FM-15) | Bridge is sole writer; SDK + manager + healer queue to `v2.commands`. CI grep test enforces. |
| Bridge INSERT without ON CONFLICT (AUD-024) | Every writer uses ON CONFLICT DO UPDATE or ON CONFLICT DO NOTHING; idempotency by construction. |
| 5 `hasattr(self._pg_conn, "commit")` probes (AUD-027) | One `with conn:` block per cycle; non-autocommit. |
| Bridge cited at wrong line numbers in audit (AUD-019 line drift) | Single canonical copy; no orphan to confuse cites. |

### 4.5 (Sidecar) Shared Instrument Provider — built-in from day 1

**Why now, not later:** FM-06 (AUD-046) is **firing right now** on 3 containers (s4-ralli-v1, s1-vd-v12-bidir, ns4dca-ctl) because each container does its own `InstrumentProviderConfig(load_all=True)` → -1003 storms. The "design-change family" fix in §FM-06 conclusion is a shared instrument provider. v2 ships this from day 1.

**Module layout:**
```
ntv3/instruments/
├── service.py             ~250  long-running sidecar; polls Binance exchangeInfo; publishes to v2.instruments
├── client.py              ~150  SDK-side client; reads v2.instruments + optional websocket update
└── tests/                 ~150
```

The strategy SDK's `instruments.py` imports `client.py`. No strategy makes its own Binance exchangeInfo call. -1003 storms cannot happen by construction; the sidecar is one IP, one rate limit, one cache.

---

## 5. Schema-driven config — sample `strategy.toml` shown in full

**This is the entire authoring surface of a v2 strategy except for `signal.py`.**

```toml
# strategies/S9/strategy.toml
#
# Single-file declarative strategy spec. Validated by Pydantic v2 with
# extra="forbid" — every typo is a boot error, not a silent default.
# Kills AUD-035 / FM-01 by construction.

[id]
slug = "s9-bbsqueeze"          # one source of truth; filename = label = container = PG row
label = "S9 Bollinger Squeeze"
kind = "futures"                # futures | spot — chooses execution adapter
venue = "BINANCE"
strategy_class = "S9_BBSqueeze" # symbol in signal.py
                                # kills AUD-040 / FM-03 5-place agreement

[schedule]
timeframes = ["1h", "5m"]       # SDK aggregates from NT-core bar feed
btc_anchor = "1h"               # for cross-symbol gates (G1)
warmup_bars = 250               # SDK preloads, no manual preload code
                                # supersedes _run_pg6_bootstrap, _preload_from_db

[universe]
mode = "pg_discovery"           # pg_discovery | explicit
filters = { min_market_cap_rank = 100, exclude = ["LUNAUSDT", "USTCUSDT", "LUNCUSDT"] }
                                # kills 5-input universe runtime union into 1 declarative
                                # (L3-06 stays ESSENTIAL conceptually but declarative here)

[risk]
max_position_usdt = 250.0
max_concurrent_long = 4
max_concurrent_short = 2
daily_kill_pct = -3.0           # SDK wires DailyPnLKillMixin equivalent
circuit_breaker_pct = -8.0      # portfolio-level; per quant principle #8
                                # absorbs DailyPnLKillMixin entirely

[gates]
# Declarative gate composition. Each gate is a Python callable in ntv3.sdk.gates;
# the registry is the GateId enum, NOT a markdown file.
# Kills AUD-036 / FM-04 by construction — unknown gate IDs error at validation.
order = [
    "g1_btc_regime",
    "g9_volume_burst",
    "g7_volume_sort",
    "gvwap_dev",
    "gvwap_macro",              # never silently absent again
]

[gates.g1_btc_regime]
rc1_window_days = 30            # used to be 30 vs 30.44 silently — now declared
ema_fast = 12
ema_slow = 26
mode = "block_longs_in_bear"

[gates.g9_volume_burst]
multiplier = 2.5
lookback_bars = 20

[gates.g7_volume_sort]
top_n = 30

[gates.gvwap_dev]
min_pct = 0.4
max_pct = 4.0

[gates.gvwap_macro]
enabled = true                  # if you want it off, set false explicitly — never omit

[signal]
# Strategy-specific parameters consumed by signal.py via self.cfg.
bb_period = 20
bb_std = 2.0
squeeze_lookback = 6
breakout_atr_multiplier = 1.5

[execution]
order_type = "MARKET"           # MARKET | LIMIT | STOP_LIMIT
post_only = false
reduce_only_on_close = true     # SDK handles SPOT vs futures dispatch; absorbs N-23/N-24 SPOT bugs

[telemetry]
log_level = "INFO"
metrics_prefix = "ntv3.s9"
nui_display_name = "S9 BBSqueeze"  # derived if absent; explicit if you care

[live]
mode = "demo"                   # demo | paper | live
binance_account_alias = "demo_futures_1"   # resolved via ntv3.runtime.Settings.binance
                                # kills L3-05 5-source credential mess
```

**That's the file.** Every field is typed, every key is required-or-defaulted-explicitly, every gate ID is enumerated, every silent failure surface from §3.2 above is closed.

**v1 → v2 field mapping (1:1 audit accidentals killed):**

| TOML field | v1 source | Audit / FM killed |
|---|---|---|
| `id.slug` | `nui_strategy_id` in YAML + dataclass default + env `NAUTILUS_UI_STRATEGY_ID` + label + container name + PG row | **AUD-040 / FM-03** |
| `[gates]` typed list | `GATE_REGISTRY.md` (paper contract) + 12 YAMLs with `{12,14,15,16}` cardinalities | **AUD-036 / FM-04** |
| `live.binance_account_alias` | 5 env-var sources + `strategies/shared/signing.py` + `BinanceHttpClient` parallel paths | **L3-05** |
| `risk.daily_kill_pct` + `circuit_breaker_pct` | `DailyPnLKillMixin` + `boot_checks.py` + per-strategy retrofit | **FM-08, AUD-006** |
| `schedule.warmup_bars` | `_run_pg6_bootstrap` + `_preload_from_db` (per-strategy hand roll) | journey step 'h' silent breakage |
| `universe.mode` + `filters` | 5-source runtime union | declarative replacement of L3-06 |
| Pydantic `extra="forbid"` model | `NautilusConfig` (silent unknown-field drop) | **AUD-035 / FM-01** — the highest-leverage audit fix becomes "the way the system works" |

---

## 6. Migration plan with intermediate states

> **Constraint:** All 10 live strategies keep trading throughout. No big-bang cutover. Always-on production.

### Month 1 — v2 skeleton, brand-new strategy proves the loop

**Week 1-2: scaffolding**
- Build `ntv3.runtime.Settings` (Pydantic v2 settings, Binance + PG + Redis + paths).
- Build `ntv3 init` + `ntv3 validate`.
- Build minimal `StrategyBase` with `on_bar` + `on_signal` hooks.
- Write `strategy.toml` Pydantic model with full gate enum.
- CI: lint, type check, schema validation.

**Week 3: dev loop**
- `ntv3 dev` with hot-reload + synthetic bars (Faker-style + PG market-data tier replay).
- Sample strategy "S99-canary" — pure SDK, doesn't touch live PG/Binance.
- Acceptance: `ntv3 init S99 && ntv3 dev S99` runs end-to-end on a developer laptop in <60 s.

**Week 4: deploy generator**
- `ntv3 deploy --env demo` — overlay generation, log dir creation, PG seed.
- New `v2.*` schema namespace in PG (Alembic-managed, separate from v1 tables).
- Acceptance: S99 deployed to demo, healthy, no v1 code path touched.

**Deliverable Month 1:** A brand-new strategy goes from `ntv3 init` to first paper trade in **<1 hour** on demo. Zero v1 strategies touched. (Verifies acceptance criterion §11.1.)

### Month 2 — bridge + manager + legacy adapter

**Week 5-6: new bridge**
- `ntv3.bridge` with `v2_cmd` PG NOTIFY channel.
- New `v2.trades` table; bridge as sole writer; idempotent ON CONFLICT.
- Single-writer-per-table CI grep test.
- Acceptance: S99 trades flow through v2.bridge to v2.trades; v1 strategies still on v1 bridge + v1 live_trades.

**Week 7: new manager**
- `ntv3.manager` FastAPI app on a new port (8097, distinct from v1's 8095).
- `/api/v2/*` namespace; v1's `/api/v1/*` keeps running on the old manager.
- Both managers read live state from PG (different schema namespaces).
- Acceptance: ops can see S99 in either UI; v1 strategies only in v1 UI.

**Week 8: LegacyStrategyAdapter**
- One adapter class that wraps a v1 strategy's 5-mixin stack:
  - Translates v1 mixin hooks → v2 `StrategyBase` hooks.
  - Bridges v1 `nui_pg_wiring.py` writes → v2 `v2.commands` queue.
  - Reads v1 `strategy_config.yaml` (one-time, at boot).
- Run AT-V11 (S6) under the adapter as a smoke test (most stable, simplest mixin profile).
- Acceptance: AT-V11 trades on v2 bridge + v2 manager without code changes; PG dual-writes during a 1-week observation window.

**Deliverable Month 2:** v2 stack live alongside v1; 1 v1 strategy (AT-V11) trading via adapter. v1 stack still authoritative for the remaining 9.

### Month 3 — migrate the first 3 strategies natively

**Week 9-10: AT-V11 → native v2**
- Author `strategies/S6/strategy.toml` + `strategies/S6/signal.py` from scratch.
- Backtest equivalence: run v1 strategy and v2 strategy on the same period; assert PnL/trade-count delta <1% across 90 days of historical bars.
- Cut over: `ntv3 deploy S6 --env demo`; observe 3 days; cut over to live.
- Adapter retired for S6.

**Week 11: S2-ZvwapStrategy → native v2**
- Same pattern. (S2 chosen as second migration because its dataclass — 36 fields with 11 silently defaulting — is exactly the audit's poster child for AUD-039 / FM-01.)

**Week 12: S11-NS4DCA → native v2** (SPOT path — exercises `execution.reduce_only_on_close` correctly first time)

**Deliverable Month 3:** 3 strategies on native v2; 7 still on `LegacyStrategyAdapter`. Backtest-equivalence checks pass for all 3.

### Month 4 — migrate the remaining 7, retire v1

**Week 13-14: migrate S1V1C, S1V12, S3, S7, S8** (the SLBT cohort).
**Week 15: migrate S4-RalliV1, S5-ElliotV5HO_30m** (the late-port cohort).
**Week 16: retire v1**
- Stop v1 manager (port 8095 redirects to 8097).
- Stop v1 bridge.
- Drop `LegacyStrategyAdapter`.
- Delete v1 mixin stack, v1 `nui_bridge_actor.py`, v1 `manager.py`, v1 `ui_assets.py`, orphan `strategy_actor/` tree.
- Migrate `live_trades` → `v2.trades` (one-shot, ledger-tracked).

**Deliverable Month 4:** v2 only. ~135K LoC → ~90K LoC. Zero v1 code.

### Migration safety net

| Mechanism | Purpose |
|---|---|
| PG dual-write (v1 `live_trades` + v2 `v2.trades`) during weeks 5-15 | Either system can be source of truth during a per-strategy cutover. |
| `ntv3 rollback <slug>` | Per-strategy revert; restores v1 row, restarts v1 container. |
| Backtest equivalence test | Per strategy, before live cutover, 90-day historical replay; <1% delta gate. |
| Feature flag `STRATEGY_V2=true\|false` per overlay | Either stack handles a given strategy; toggle at deploy. |
| Manager dashboards for both v1 and v2 stacks | Ops can see both during transition. |

---

## 7. What this preserves

### 7.1 NT-core runtime (UNCHANGED)
v2's `StrategyBase` subclasses `nautilus_trader.trading.strategy.Strategy`. All `on_order_filled`, `on_position_changed`, `on_data`, `on_bar` semantics are exactly NT-core's. v2 wraps but never patches NT-core.

### 7.2 PostgreSQL as system-of-record (UNCHANGED in role; new schema)
v1 tables stay live during migration. v2 lives in the `v2.*` schema namespace:
- `v2.strategies` (replaces `strategies`)
- `v2.trades` (replaces `live_trades`)
- `v2.order_events` (replaces `order_events`)
- `v2.commands` (replaces `nui_commands`; now with required `op_id UNIQUE`)
- `v2.strategy_metadata` (replaces the metadata KV bag)
- `v2.alembic_version` (the per-file ledger v1 never had — kills AUD-021/AUD-023)

Alembic-managed; `ON_ERROR_STOP=1`; init scripts deleted.

### 7.3 Redis MsgBus (UNCHANGED)
Phase 5 of WS-3 made Redis MsgBus permanent. v2 keeps it. The two-queue SSE → NTBus front-end protocol from NUI Wave 5 (`ntv3.manager.ntbus`) is ported verbatim.

### 7.4 Container-per-strategy (UNCHANGED)
v2 still spawns one container per strategy; the overlay file is now generated, not hand-edited. Label-based discovery (`nautilus.strategy_id`, `nautilus.monitor=true` on all platform services — kills AUD-041 / L4-08) drives health-monitor and CLI status.

### 7.5 Binance adapter (UNCHANGED)
v2 routes all Binance HTTP through NT-core's `BinanceHttpClient` (the `[3.1.17]` signing-unification epic that v1 had scheduled but not landed). `strategies/shared/signing.py` retired. One credential resolver in `ntv3.runtime.Settings.binance`.

### 7.6 BYOS plug-in mandate (UNCHANGED; cost dropped)
Strategies still live in their own repo. The 8 touchpoints become 2 (`strategy.toml` + `signal.py`). The 15-source agreement collapses to 1 (the TOML filename).

---

## 8. What this sacrifices

### 8.1 3-month minimum investment for one engineer (honestly 4 months)
Given the v1 audit's count of fix-the-framework commits (≥10/month per `00_journey_today.md §7`) and the 6 design-change-family items in FM-06/FM-10/FM-13/FM-15, the realistic envelope is 4 months. Option A's 4-8 week and Option B's 6-10 week timelines do not apply.

### 8.2 The 10 live strategies need per-strategy migration
Even with `LegacyStrategyAdapter` absorbing the boot path, each strategy needs:
- A clean-room `strategy.toml` authored from the v1 dataclass + YAML.
- A `signal.py` extracted from the v1 strategy class (typically a 4,250 LoC → 200-500 LoC reduction).
- A backtest-equivalence check (≤1% PnL delta over 90 days).
- A 3-day demo observation window before live cutover.

Effort: 1-2 weeks per strategy after the adapter is built (Month 2). Months 3-4 budget for 10 strategies.

### 8.3 Knowledge investment in v1 mixin/manager/bridge becomes legacy
The auditor familiarity with `nui_bridge_actor.py:2828-2845`, `manager.py:91-100`, `sl_gate_mixin.py:257`, the `MIXIN_ORDER.md` canonical chain, the `nui_pg_wiring.py` init contract — all of this becomes historical. Operator runbooks ("how to add a strategy"), feedback memory files (`feedback_sl_on_btc_bar_signature.md`, `feedback_pg_dsn_resolution.md`, `feedback_cfg_dry_run_pitfall.md`) — all the lessons survive as **lessons**, but the **lines** they reference are gone.

### 8.4 The audit's P0/P1 TODO list partially becomes moot
`AUDIT_..._TODO_VERIFIED.md` items P0-AUD-035, P0-AUD-037, P0-AUD-009, P0-AUD-040, P1-AUD-001/004/007/019/025/049/036 (~12 of 28 items) are absorbed by the v2 rewrite rather than fixed in v1. Items P0-AUD-001 (orphan delete) and the platform-doc updates AUD-NEW-A still need to land in v1 during the migration to keep audit-vs-code coherent during months 1-4.

### 8.5 Two managers + two bridges running side-by-side during months 2-4
Operational overhead during the transition: two FastAPI apps (8095 + 8097), two bridge actors, two PG schema namespaces. Mitigated by ops dashboards that read both. Real but bounded.

---

## 9. Risk register (detailed)

### R1 — "Big rewrite" trap (HIGHEST)

**Risk:** v2 takes 6 months instead of 3. The team gets caught between "v1 needs P0 fixes" (firing AUD-046, AUD-037, AUD-009) and "v2 needs Month 1 milestones", and neither ships clean.

**Mitigation:**
- **Strict month-by-month gates.** Month 1 demo of S99-canary on real demo Binance OR cancel and revert to Option B. Month 2 demo of AT-V11 under LegacyStrategyAdapter OR pause and ship v1 P0 patches first.
- **One-engineer constraint.** No team scaling; complexity is bounded by a single mind.
- **No new v1 features during months 1-3.** Strategy adds get blocked. Operator agrees up-front.

**Residual risk:** MEDIUM — this is the single most likely cause of slipping. Track via two metrics: (a) cumulative v2 LoC trajectory vs plan, (b) v1 firing-now bug count.

### R2 — Behaviour drift on migrated strategies (HIGH)

**Risk:** v2 strategy produces materially different trades than v1 (e.g. gate ordering different, indicator initialisation different, bar warmup different). Result: live PnL diverges; the migration causes losses.

**Mitigation:**
- **Per-strategy backtest equivalence gate** (≤1% PnL delta over 90 days, ≤2% trade-count delta). Acceptance criterion §11.4.
- **Replay test harness** that runs the same NT-core bar sequence through v1-with-adapter vs v2-native; asserts identical trade lists.
- **Shadow run for 3 days** on demo before live cutover.

**Residual risk:** MEDIUM — backtest equivalence catches systematic drift; live drift from order-routing micro-timing is harder to bound.

### R3 — PG schema co-existence during migration (HIGH)

**Risk:** v1 `live_trades` and v2 `v2.trades` get out of sync during dual-write; reconciliation cycles race; either schema becomes corrupted.

**Mitigation:**
- **Strict namespace separation**: v1 tables in `public.*`, v2 tables in `v2.*`. No FK across namespaces.
- **One-way dual-write**: during transition, v1 writes to `public.live_trades` AND v2 mirrors via the adapter — v2 never writes to `public.live_trades` directly.
- **`v2.alembic_version` ledger** from week 1 — every v2 migration recorded.
- **One-shot final migration** in Month 4 Week 16: `INSERT INTO v2.trades SELECT … FROM public.live_trades` for historical, then drop the public table.
- **Pre-flight drain check** before any v2-namespace DDL (per `feedback_pg_drain_check_before_ddl.md`).

**Residual risk:** LOW — namespace separation is mechanical; dual-write semantics are well-understood.

### R4 — Bridge cutover (HIGH)

**Risk:** Per-strategy cutover from v1 bridge to v2 bridge produces a window where commands or trades are dropped or duplicated.

**Mitigation:**
- **Strict cutover sequence per strategy**, scripted in `ntv3 deploy --migrate-from-v1`:
  1. Stop v1 strategy container.
  2. Wait for v1 bridge `_reconcile_open_pg_against_canonical` cycle to drain (≤30 s).
  3. Confirm zero rows in v1 `nui_commands` for this strategy.
  4. Insert v2 strategy row in `v2.strategies`.
  5. Start v2 strategy container.
  6. v2 bridge picks up the new strategy via PG LISTEN.
  7. Confirm first trade via v2 bridge within 1 bar.
- **Per-strategy `op_id UNIQUE` partial index on `v2.commands`** (kills AUD-049 by construction).
- **Rollback in one command:** `ntv3 rollback <slug>` reverses the 7 steps atomically.

**Residual risk:** LOW with the scripted cutover; HIGH if done by hand.

### R5 — Adapter scope creep (MEDIUM)

**Risk:** `LegacyStrategyAdapter` grows to absorb v1's worst quirks (silent ImportError fallbacks, SQLite shim translations, the `__system__` metadata key), becoming a permanent fixture rather than a temporary bridge.

**Mitigation:**
- **Hard LoC cap: ~1,000 lines.** If the adapter exceeds 1,000 LoC, that's a signal to migrate the offending strategy natively rather than expand the adapter.
- **Sunset deadline: Month 4 Week 16.** Adapter deleted with v1.
- **No feature work in the adapter.** It only translates; it does not extend.

**Residual risk:** MEDIUM — every "let's just patch the adapter" decision risks pushing the sunset.

### R6 — Operator cognitive load during transition (MEDIUM)

**Risk:** Two control surfaces (v1 manager port 8095 + v2 manager port 8097), two CLIs (legacy scripts + `ntv3`), two PG schemas — the operator gets confused and misroutes a critical command.

**Mitigation:**
- **`ntv3 status --all` shows both stacks in one screen** during transition.
- **Per-strategy capability flag**: `v2_native: bool` on `v2.strategies` — if false, `ntv3` proxies the command to v1.
- **Single operator playbook updated weekly** in `docs/v2_OPERATING.md`.

**Residual risk:** LOW with the unified CLI shim.

### R7 — NT-core upgrade contention (MEDIUM)

**Risk:** A required NT-core upgrade lands during months 1-4 and v2's SDK is not yet able to absorb the change (e.g. msgspec descriptor changes, new bar feed semantics).

**Mitigation:**
- **NT-core version pinned** for the duration of months 1-4. Pin in `pyproject.toml` to current 1.224.0.
- **NT-core upgrade gated** until v2 ships (Month 5+).

**Residual risk:** LOW — NT-core 1.224.0 has been stable since 2026-04.

### R8 — Backtest-equivalence gate too strict / too lax (LOW)

**Risk:** ≤1% PnL delta is either too strict (no strategy can pass without identical floating-point arithmetic) or too lax (a 1% drift over 90 days is real money).

**Mitigation:**
- **Pilot with AT-V11 in Month 3 Week 9-10.** If 1% is too strict, calibrate to 2% with rationale before migrating the next 9.
- **Trade-count delta < 2%** is a second gate — catches order-routing differences that PnL might mask.

**Residual risk:** LOW — pilot reveals the right number.

---

## 10. Expected outcome (quantified)

> Where v1 numbers come from: `00_journey_today.md` §3 + `01_complexity_inventory.md` §5.B + `02_failure_modes_history.md` Summary Table A.

| Metric | v1 (today) | v2 (post-migration) | Source |
|---|---:|---:|---|
| **Files-to-add per new strategy** | 8 (mandatory; up to 15 with conditionals) | **2** (strategy.toml + signal.py) | `00_journey_today.md §1` + `AUDIT_..._VERIFIED.md §3.1` |
| **Config sources that must agree** | 15 (9 mandatory + 6 conditional) | **1** (the TOML; everything else generated) | `01_complexity_inventory.md L4-01` |
| **Median follow-up commits per strategy add** | 13 | **0–1** | `00_journey_today.md §6` |
| **Distinct production failure modes per add (median)** | 6 (worst 10) | **<2** projected | `00_journey_today.md §6` |
| **"Fix the framework, not the strategy" commits / month** | ≥10 | **~0** (framework is stable; only deliberate releases) | `00_journey_today.md §7` |
| **Manager LoC** | 5,327 (118 routes, 144 functions in one file) | **~1,500** (6 APIRouter modules) | AUD-002 |
| **Bridge LoC** | 5,621 live + 5,622 orphan = 11,243 total | **~2,000** (one copy, 6 modules) | AUD-001/AUD-004/AUD-005 |
| **ui_assets LoC** | 6,727 (6,290 dead V2) | **0** (V2 not ported; rollback is git tag) | AUD-003 |
| **DSN resolvers** | ≥22 across 15+ modules | **1** (`ntv3.runtime.Settings.pg_dsn(kind)`) | AUD-025 |
| **Silent `except ImportError` sites** | 76 (17 in manager.py alone) | **0** (lint rule bans bare `except ImportError`) | AUD-048 |
| **Strategy class LoC (median)** | ~3,500 (S6 AT-V11 is 4,250) | **<500** (200-500 typical) | `AUDIT_..._VERIFIED.md §2.2` god-module table |
| **Mixins in MRO** | 5 (canonical) — 4 outliers drift | **0** (single StrategyBase) | AUD-006 |
| **Time-to-first-paper-trade for new strategy** | days (S5: ~7d; S4: never; S2/3/7/8: 4d+ counting) | **<1 hour** (acceptance criterion §11.1) | `00_journey_today.md §1` |
| **Stabilisation tail (days to no-fix window)** | ∞ so far (none of 3 recent adds reached 7d clean) | **0 days** (first boot is stable) | `00_journey_today.md §1.1` |
| **Total platform LoC (NT-V3 + Strategies .py)** | ~135K | **~90K** | `AUDIT_..._VERIFIED.md §2.1` table |
| **Containers on v2-native by end of Month 4** | 0 | **10/10** | This plan §6 |

---

## 11. Verifiable acceptance criteria

These must each be testable with a single command and a deterministic pass/fail.

### 11.1 Time-to-first-trade for a brand-new strategy
```bash
$ time (ntv3 init S99 --kind futures --label "S99 Canary" \
        && ntv3 dev S99 --duration 60s \
        && ntv3 deploy S99 --env demo \
        && ntv3 wait-for-trade S99 --timeout 1h)
```
**Pass condition:** wall-clock ≤ 1 hour, exit code 0.

### 11.2 Zero fix-the-framework commits in trailing 30 days
```bash
$ git log --since='30 days ago' --oneline --grep='^fix' \
    -- '*ntv3/sdk/*' '*ntv3/bridge/*' '*ntv3/manager/*' '*ntv3/cli/*' \
    | wc -l
```
**Pass condition (Month 5 onward):** ≤ 2 (allows real bug fixes; not the v1 baseline of ≥10/month).

### 11.3 Zero silent-fallback ImportError sites in v2 codebase
```bash
$ grep -rn "except ImportError" ntv3/ --include='*.py' \
    | grep -v "# noqa: NTV3-SILENT-IMPORT-ALLOWED" \
    | wc -l
```
**Pass condition:** 0.

### 11.4 All 10 v1 strategies migrated and trading
```bash
$ psql -c "SELECT slug, v2_native, status FROM v2.strategies ORDER BY slug"
```
**Pass condition:** 10 rows, all `v2_native=true`, all `status='running'`, for 7 consecutive days. Plus backtest equivalence stored in `v2.migration_equivalence` table with `pnl_delta_pct < 1.0` and `trade_count_delta_pct < 2.0` per strategy.

### 11.5 Single-writer-per-table contract holds for all v2 tables
```bash
$ ntv3 audit single-writer
```
which under the hood runs:
```bash
grep -rn "INSERT INTO v2\.\(trades\|order_events\|strategy_metadata\)\
\|UPDATE v2\.\(trades\|order_events\|strategy_metadata\)" \
    ntv3/ strategies/ --include='*.py' \
    | grep -v "ntv3/bridge/writers/"
```
**Pass condition:** 0 matches outside `ntv3/bridge/writers/`.

### 11.6 Schema-driven config — unknown key fails loudly
```bash
$ echo '[id]\nslug="test"\nlabe="typo"' > /tmp/bad.toml \
    && ntv3 validate --file /tmp/bad.toml
```
**Pass condition:** exit code != 0, stderr contains `extra fields not permitted: labe (did you mean: label?)`.

### 11.7 Gate registry uniformity by construction
```bash
$ ntv3 audit gates
```
**Pass condition:** every `strategies/*/strategy.toml` lists every gate in `ntv3.sdk.gates.GateId` (either `enabled=true` or `enabled=false` — never absent).

### 11.8 The legacy adapter is gone by Month 4
```bash
$ test ! -d ntv3/legacy_adapter
```
**Pass condition:** directory does not exist after Month 4 Week 16 cutover commit.

### 11.9 v1 LoC retired
```bash
$ test ! -f nui/manager/manager.py \
    && test ! -f nui/manager/ui_assets.py \
    && test ! -d strategy_actor/ \
    && test ! -f strategies/shared/nui_bridge_actor.py \
    && test ! -f strategies/shared/sl_gate_mixin.py
```
**Pass condition:** all five removed.

---

## 12. Concrete sample artifacts (appendix)

### 12.1 Full sample `strategy.toml` for S2 ZvwapStrategy port

(Real-looking; matches `strategies/S2/S2_ZvwapStrategy_Binance/strategy_config.yaml` semantics from `01_complexity_inventory.md L3-02` evidence.)

```toml
# strategies/S2/strategy.toml
# Ported from v1 strategy_config.yaml (25 fields) + ZvwapStrategyConfig dataclass
# (36 fields, 11 of which silently lived on defaults — AUD-039 / FM-01).
# In v2, every field below is explicit. Pydantic extra="forbid" catches typos.

[id]
slug = "s2-zvwap-strategy"
label = "S2 ZVWAP"
kind = "futures"
venue = "BINANCE"
strategy_class = "S2_ZvwapStrategy"

[schedule]
timeframes = ["1h"]
btc_anchor = "1h"
warmup_bars = 250                    # was _run_pg6_bootstrap manual preload

[universe]
mode = "pg_discovery"                # was: nui_pg_wiring + symbol_map + reconciliation union (5 sources)
filters = {
    min_market_cap_rank = 100,
    rc1_window_days = 30,            # canonical 30, not the silently-drifted 30.44
    exclude = ["LUNAUSDT", "USTCUSDT", "LUNCUSDT"]
}

[risk]
max_position_usdt = 250.0            # was initial_equity * fraction in dataclass default
max_concurrent_long = 4
max_concurrent_short = 2
daily_kill_pct = -3.0
circuit_breaker_pct = -8.0

[gates]
order = [
    "g1_btc_regime",
    "g9_volume_burst",
    "g7_volume_sort",
    "reg_v11",
    "gvwap_macro",                   # never silently absent again (was AUD-036)
    "gvwap_dev",
    "gvwap_width",
    "vscore",
    "s13_breadth",
    "s14_dispersion",
    "rc1_history",
    "sl_entry_gate",
    "daily_pnl_kill",
    "circuit_breaker",
]

[gates.g1_btc_regime]
rc1_window_days = 30
ema_fast = 12
ema_slow = 26
mode = "block_longs_in_bear"

[gates.g9_volume_burst]
multiplier = 2.5
lookback_bars = 20

[gates.g7_volume_sort]
top_n = 30
refresh_every_bars = 1

[gates.reg_v11]
enabled = true
state_blocklist = ["D"]              # State D = bear+chaotic, flat always (quant principle #7)

[gates.gvwap_macro]
enabled = true
slope_lookback_bars = 48

[gates.gvwap_dev]
min_pct = 0.4
max_pct = 4.0

[gates.gvwap_width]
min_pct = 0.5

[gates.vscore]
threshold = 0.6

[gates.s13_breadth]
ema_period = 12
min_value = 0.45

[gates.s14_dispersion]
ema_period = 12
min_value = 0.3

[gates.rc1_history]
min_history_days = 60

[gates.sl_entry_gate]
enabled = true

[gates.daily_pnl_kill]
enabled = true
threshold_pct = -3.0

[gates.circuit_breaker]
enabled = true
threshold_pct = -8.0
lookback_hours = 24

[signal]
# ZVWAP-specific parameters consumed by signal.py via self.cfg
zvwap_window = 96                    # was zvwap_window in dataclass
zvwap_std_threshold = 2.0
entry_atr_multiplier = 1.5
exit_atr_multiplier = 2.5
position_pyramid_levels = 1

[execution]
order_type = "MARKET"
post_only = false
reduce_only_on_close = true          # SDK handles SPOT vs futures dispatch internally

[telemetry]
log_level = "INFO"
metrics_prefix = "ntv3.s2"
nui_display_name = "S2 ZVWAP"

[live]
mode = "demo"
binance_account_alias = "demo_futures_1"
```

### 12.2 Full sample `signal.py` for S2 ZvwapStrategy (~200 LoC vs current 739)

```python
# strategies/S2/signal.py
# v1 equivalent: strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py (739 LoC)
# v2: 195 LoC. Difference = framework boilerplate now lives in ntv3.sdk.

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ntv3.sdk import StrategyBase, Side, Signal
from ntv3.sdk.hooks import register, OnBar, OnTrade, OnSignal
from ntv3.sdk.indicators import zvwap, atr


@dataclass
class _SymbolState:
    """Per-symbol mutable state. Persisted via SDK on_save/on_load automatically."""
    last_zvwap: float = 0.0
    last_zvwap_std: float = 0.0
    last_atr: float = 0.0
    bars_since_signal: int = 0
    open_long_id: Optional[str] = None
    open_short_id: Optional[str] = None


class S2_ZvwapStrategy(StrategyBase):
    """
    Z-VWAP mean-reversion + trend filter, futures, 1h.
    Entry: |zvwap_zscore| > threshold AND gates pass.
    Exit: zvwap reverts to band centre OR ATR-stop OR daily kill.
    """

    state_cls = _SymbolState

    # ----------------------------------------------------------------- hooks

    @register("on_bar", timeframe="1h")
    def on_1h_bar(self, bar: OnBar) -> Signal | None:
        st = self.state[bar.symbol]

        # 1. Recompute indicators (NT-core series, not pandas — zero-copy).
        st.last_zvwap, st.last_zvwap_std = zvwap(
            bar.high_series, bar.low_series, bar.close_series, bar.volume_series,
            window=self.cfg.zvwap_window,
        )
        st.last_atr = atr(bar.high_series, bar.low_series, bar.close_series, period=14)

        # 2. Compute z-score.
        if st.last_zvwap_std == 0:
            return None
        z = (bar.close - st.last_zvwap) / st.last_zvwap_std

        # 3. Exit logic (no gates — exits always run).
        exit_sig = self._maybe_exit(bar, z, st)
        if exit_sig is not None:
            return exit_sig

        # 4. Entry candidate.
        if z >= self.cfg.zvwap_std_threshold and st.open_short_id is None:
            return Signal(
                side=Side.SHORT,
                symbol=bar.symbol,
                size=self.size_from_risk_envelope(bar),
                stop_price=bar.close + self.cfg.entry_atr_multiplier * st.last_atr,
            )
        if z <= -self.cfg.zvwap_std_threshold and st.open_long_id is None:
            return Signal(
                side=Side.LONG,
                symbol=bar.symbol,
                size=self.size_from_risk_envelope(bar),
                stop_price=bar.close - self.cfg.entry_atr_multiplier * st.last_atr,
            )
        return None

    @register("on_signal")
    def filter_signal(self, sig: Signal) -> Signal | None:
        """Optional. Gates from strategy.toml run BEFORE this; this is for strategy-specific extras."""
        # No extras for S2 — gate stack is sufficient.
        return sig

    @register("on_trade")
    def on_trade_filled(self, trade: OnTrade) -> None:
        st = self.state[trade.symbol]
        if trade.side == Side.LONG:
            st.open_long_id = trade.position_id
        else:
            st.open_short_id = trade.position_id
        st.bars_since_signal = 0
        # SDK persists state via on_save automatically; no manual PG write.

    # -------------------------------------------------------------- internals

    def _maybe_exit(self, bar: OnBar, z: float, st: _SymbolState) -> Signal | None:
        # Long exit: z reverts to 0 or above
        if st.open_long_id is not None:
            if z >= 0.0:
                return Signal.exit(position_id=st.open_long_id, reason="zvwap_revert")
            if bar.close <= bar.open - self.cfg.exit_atr_multiplier * st.last_atr:
                return Signal.exit(position_id=st.open_long_id, reason="atr_stop")
        # Short exit: z reverts to 0 or below
        if st.open_short_id is not None:
            if z <= 0.0:
                return Signal.exit(position_id=st.open_short_id, reason="zvwap_revert")
            if bar.close >= bar.open + self.cfg.exit_atr_multiplier * st.last_atr:
                return Signal.exit(position_id=st.open_short_id, reason="atr_stop")
        return None
```

**195 LoC total** for the strategy class, vs **739 LoC** in v1. The framework boilerplate — `on_start` setup, `_run_pg6_bootstrap`, `init_nui_and_pg`, `register_force_exit_callback`, mixin `super().__init__()` chains, `on_order_filled`/`on_order_rejected`/`on_order_canceled`/`on_order_expired` boilerplate, `_preload_from_db`, PG fill handlers, gate stack wiring — all of that is **gone** because the SDK owns it.

### 12.3 Sample `ntv3` CLI session: init → dev → validate → deploy

```
$ ntv3 init S9 --kind futures --label "S9 Bollinger Squeeze"
ntv3 init: creating strategy 's9-bbsqueeze'
  + strategies/S9/strategy.toml         (50 lines, defaults filled)
  + strategies/S9/signal.py             (40 lines stub)
  + strategies/S9/tests/test_signal.py  (15 lines)
  + strategies/S9/README.md             (10 lines, optional)
done. next steps:
  1. edit strategies/S9/signal.py to implement on_bar
  2. edit strategies/S9/strategy.toml to set gates + risk
  3. run 'ntv3 dev s9-bbsqueeze' to test locally
  4. run 'ntv3 deploy s9-bbsqueeze --env demo' when ready

$ vim strategies/S9/signal.py
$ vim strategies/S9/strategy.toml

$ ntv3 validate s9-bbsqueeze
ntv3 validate: strategies/S9
  schema       strategy.toml ............................. ok
  imports      signal.py ................................. ok
  gates        14 gates declared, all present in registry  ok
  contracts    StrategyBase hooks signature snapshot ..... ok
  risk         max_position_usdt=250.0 <= account_cap ..... ok
all checks passed (5/5).

$ ntv3 dev s9-bbsqueeze
ntv3 dev: starting local boot for 's9-bbsqueeze'
  [info] env=local, mode=paper, synthetic bars enabled
  [info] hot-reload watching strategies/S9/
  [info] PG: local (v2.* schema), Binance: stub
  [info] StrategyBase initialised, gates ready
  [bar] BTC/USDT 1h @ 67430.20 (synthetic, 100x speed)
  [bar] ETH/USDT 1h @ 3712.40
  [gates] g1_btc_regime=pass g9_volume_burst=pass g7_volume_sort=pass ...
  [signal] BTC LONG size=0.012 stop=66830.50
  [trade] simulated fill: BTC LONG 0.012 @ 67431.50 (paper)
  [bar] BTC/USDT 1h @ 67890.10
  [trade] simulated exit: BTC LONG closed @ 67889.00 pnl=+5.49 USDT
  ^C
ntv3 dev: clean shutdown. 3 signals, 2 trades, 1 round-trip in 60s.
  next: ntv3 deploy s9-bbsqueeze --env demo

$ ntv3 deploy s9-bbsqueeze --env demo
ntv3 deploy: 's9-bbsqueeze' to env=demo
  [1/8] validating strategy.toml ............................ ok
  [2/8] rendering strategies.d/s9-bbsqueeze.yml ............. ok (overlay generated)
  [3/8] creating logs/s9-bbsqueeze/ (neelesh:neelesh) ....... ok
  [4/8] UPSERT v2.strategies row ............................ ok (slug=s9-bbsqueeze, v2_native=true)
  [5/8] PG NOTIFY v2_register (bridge picks up) ............. ok
  [6/8] POST /api/v2/strategies (manager registers) ......... ok
  [7/8] docker compose -f strategies.d/s9-bbsqueeze.yml up -d ok
  [8/8] waiting for /health (timeout 60s) ................... ok (3.2s)
  [done] container running; first bar in ~12s; status:
         https://nt-v3.local:8095/v2/strategies/s9-bbsqueeze
all 8 steps succeeded. wall clock: 18.7s.

$ ntv3 status s9-bbsqueeze
slug              s9-bbsqueeze
label             S9 Bollinger Squeeze
env               demo  (mode=demo)
container         nt-v3-s9-bbsqueeze  Up 47s (healthy)
bridge            connected via v2_cmd channel
last_bar          BTC/USDT 1h, 12s ago, gate stack passed
trades_today      0 (paper)
pnl_today         +0.00 USDT

$ ntv3 force-exit s9-bbsqueeze BTCUSDT
ntv3 force-exit: queueing v2.commands op_id=fe-s9-BTCUSDT-1716220812
  [ok] bridge ACK'd within 850ms; position close submitted to NT-core ExecEngine
```

### 12.4 Sample v2 manager `app.py` structure

```
ntv3/manager/
├── app.py                 ~150 LoC
├── routes/
│   ├── __init__.py
│   ├── auth.py            ~200 LoC
│   ├── strategies.py      ~300 LoC
│   ├── system.py          ~150 LoC
│   ├── risk.py            ~150 LoC
│   ├── reports.py         ~150 LoC
│   └── dashboard.py       ~100 LoC
├── auth/
│   ├── __init__.py
│   ├── jwt.py             ~100 LoC
│   └── redis_state.py     ~50 LoC
├── ntbus.py               ~100 LoC
├── static/                (built v3 dist/, no V2 vendored JS)
└── tests/
```

```python
# ntv3/manager/app.py — ~150 LoC entry point
from __future__ import annotations

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ntv3.runtime import Settings
from ntv3.manager.auth import RedisAuthState
from ntv3.manager.routes import (
    auth as auth_routes,
    strategies as strategy_routes,
    system as system_routes,
    risk as risk_routes,
    reports as report_routes,
    dashboard as dashboard_routes,
)
from ntv3.manager.ntbus import NTBusBroadcaster

log = logging.getLogger("ntv3.manager")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings()                  # loud-fails if misconfigured
    app.state.settings = settings

    app.state.pg = settings.pg_pool(kind="trading_ops")
    app.state.redis = settings.redis()
    app.state.auth_state = RedisAuthState(app.state.redis)
    app.state.ntbus = NTBusBroadcaster(app.state.redis)
    await app.state.ntbus.start()

    log.info("manager started; v2 routes ready on port %s", settings.manager_port)
    try:
        yield
    finally:
        await app.state.ntbus.stop()
        await app.state.pg.close()
        await app.state.redis.close()
        log.info("manager stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="NT-V3 v2 Manager",
        version="2.0.0",
        lifespan=lifespan,
        docs_url="/api/v2/docs",
        openapi_url="/api/v2/openapi.json",
    )

    # CORS — single source, no comma-split-whitespace bug (AUD-016 killed).
    settings = Settings()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,    # already a List[str], stripped at model level
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # APIRouter inclusion — every route lives in a module.
    app.include_router(auth_routes.router,      prefix="/api/v2/auth",       tags=["auth"])
    app.include_router(strategy_routes.router,  prefix="/api/v2/strategies", tags=["strategies"])
    app.include_router(system_routes.router,    prefix="/api/v2/system",     tags=["system"])
    app.include_router(risk_routes.router,      prefix="/api/v2/risk",       tags=["risk"])
    app.include_router(report_routes.router,    prefix="/api/v2/reports",    tags=["reports"])
    app.include_router(dashboard_routes.router, prefix="/v2",                tags=["ui"])

    return app


app = create_app()
```

The entry point is **~150 LoC** vs `manager.py`'s **5,327 LoC**. Each router module is independently testable, independently deployable in principle, and never exceeds 300 LoC.

### 12.5 Sample `LegacyStrategyAdapter` showing how an unmigrated v1 strategy still works in v2 runtime

```python
# ntv3/legacy_adapter/adapter.py — ~600 LoC; deleted at Month 4 Week 16

from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import Any

import yaml

from ntv3.sdk import StrategyBase, Side, Signal
from ntv3.sdk.hooks import register, OnBar, OnTrade
from ntv3.runtime import Settings

log = logging.getLogger("ntv3.legacy_adapter")


class LegacyStrategyAdapter(StrategyBase):
    """
    Wraps a v1 5-mixin strategy class so it can run in the v2 runtime.

    Translates:
      - v1 strategy_config.yaml             → v2 strategy.toml shape
      - v1 5-mixin __init__ chain           → v2 StrategyBase.__init__
      - v1 on_bar() + nui_pg_wiring writes  → v2 on_bar() + v2.commands queue
      - v1 _sl_on_btc_bar(self, h, l)       → v2 BTC anchor hook
      - v1 fill_handlers + on_order_filled  → v2 on_trade hook
      - v1 force_exit_callback              → v2 on_kill hook
      - v1 init_nui_and_pg                  → v2 SDK lifecycle (no-op)

    HARD CONSTRAINT: This adapter is deleted in Month 4 Week 16. Do not
    extend; if a strategy needs features the adapter cannot translate,
    migrate it natively to v2 instead of patching the adapter.
    """

    def __init__(self, legacy_yaml_path: Path, legacy_module: str, legacy_class: str):
        super().__init__()
        self._legacy_yaml = yaml.safe_load(legacy_yaml_path.read_text())
        self._legacy_strategy = self._instantiate_legacy(legacy_module, legacy_class)
        self._wire_legacy_lifecycle()

    def _instantiate_legacy(self, module: str, cls: str) -> Any:
        # Import the v1 strategy class WITHOUT importing its 5-mixin stack
        # into the v2 runtime — adapter quarantines the legacy MRO.
        mod = importlib.import_module(module)
        klass = getattr(mod, cls)
        cfg = self._build_v1_config_dict()
        return klass(config=cfg)

    def _build_v1_config_dict(self) -> dict:
        # Translate v2 settings into the v1 dataclass kwargs the strategy expects.
        # Kills AUD-035 by funnelling: unknown v1 keys still drop silently
        # (it's a v1 quirk), but adapter is the ONLY v1 dataclass touchpoint.
        return {
            **self._legacy_yaml.get("strategy", {}),
            "nui_strategy_id": self.id.slug,                # forced from v2 source
            "pg_dsn":            Settings().pg_dsn("strategy"),    # forced canonical
            "pg_marketdata_dsn": Settings().pg_dsn("marketdata"),  # forced canonical
            "binance_api_key":   Settings().binance.api_key,
            # ... and so on — adapter is the canonical translator
        }

    def _wire_legacy_lifecycle(self) -> None:
        # The v1 strategy's on_start expects a TradingNode + Cache; v2 provides
        # both via NT-core (same runtime). Adapter just calls v1.on_start once.
        try:
            self._legacy_strategy.on_start()
        except NotImplementedError as e:
            log.warning("legacy strategy %s on_start: %s (BNB-burn? UPL-1?)",
                        self.id.slug, e)
            # Adapter does NOT swallow other errors.

    # ------------------- v2 hooks → v1 method translation ------------------

    @register("on_bar", timeframe="1h")
    def on_1h_bar(self, bar: OnBar) -> Signal | None:
        # Translate v2 OnBar to v1 (NT-core Bar) and dispatch.
        v1_bar = bar.to_nt_core_bar()
        if bar.symbol == "BTCUSDT":
            # v1's SLGateMixin contract: _sl_on_btc_bar(self, high, low)
            if hasattr(self._legacy_strategy, "_sl_on_btc_bar"):
                self._legacy_strategy._sl_on_btc_bar(v1_bar.high, v1_bar.low)
        # General on_bar
        self._legacy_strategy.on_bar(v1_bar)
        # v1 strategies write directly to PG; adapter intercepts and queues
        # to v2.commands instead. See _intercept_pg_writes below.
        return self._collect_pending_signal()

    @register("on_trade")
    def on_trade_filled(self, trade: OnTrade) -> None:
        if hasattr(self._legacy_strategy, "on_order_filled"):
            self._legacy_strategy.on_order_filled(trade.to_nt_core_event())

    @register("on_kill")
    def on_kill(self, reason: str) -> None:
        if hasattr(self._legacy_strategy, "force_exit_callback"):
            self._legacy_strategy.force_exit_callback(reason=reason)

    # ------------------- PG write interception ----------------------------

    def _collect_pending_signal(self) -> Signal | None:
        """v1 strategies enqueue their orders via NT-core ExecEngine directly;
        adapter taps into v2's on_signal hook by polling pending v1 orders
        and translating one cycle's worth to a v2 Signal. Idempotent."""
        pending = self._legacy_strategy.cache.orders_pending(strategy_id=self.id.slug)
        if not pending:
            return None
        # Translate the first pending v1 order to a v2 Signal.
        order = pending[0]
        return Signal(
            side=Side.LONG if order.side.name == "BUY" else Side.SHORT,
            symbol=order.instrument_id.symbol.value,
            size=float(order.quantity),
            origin="legacy_adapter",
            v1_order_id=str(order.client_order_id),
        )
```

The adapter is **~600 LoC** (with full lifecycle translation, PG write interception, error-handling boilerplate elided in this sample). Each migrated strategy *drops* its adapter wrapping — by Month 4 Week 16, all 10 are native and the adapter file is `git rm`'d.

---

## End of Option C — Greenfield within Compatibility Envelope

**Read-only on existing files. One new file written:** `/home/neelesh/NT-V3/docs/lifecycle_complexity_2026_05_20/05_redesign_option_C_greenfield.md`.
