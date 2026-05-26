# Phase 0 — Docs Inventory + Intended Design (Read-Only)

Author: agent A1a · Date: 2026-05-20 · Read-only audit, no source edits made.
Scope: `/home/neelesh/NT-V3/` (platform) + `/home/neelesh/Nautilus_Strategies/` (strategies).

The vendored `nautilus_core/docs/nautilus_core_docs/**` tree (upstream NT
documentation) and `docs/_archive/**` (frozen historical plans) are listed
only as "skim-only" — they are not the source of truth for current intended
design.

---

## 1. Doc enumeration — NT-V3 platform repo

### 1.1 Top-level + `docs/` (canonical user + system docs)

| Path | ~LoC | Topic |
|---|---:|---|
| `/home/neelesh/NT-V3/README.md` | 338 | Project pitch + platform-services table + "BYOS" overview |
| `/home/neelesh/NT-V3/CHANGELOG.md` | 1268 | Release history `[3.0.0]` → `[3.1.18]` |
| `/home/neelesh/NT-V3/docs/QUICKSTART.md` | 748 | 0→running install walkthrough |
| `/home/neelesh/NT-V3/docs/USER_GUIDE.md` | 389 | Day-to-day operator guide |
| `/home/neelesh/NT-V3/docs/DEPLOYMENT.md` | 1141 | Production deploy (TLS, HA, sizing) |
| `/home/neelesh/NT-V3/docs/STRATEGY_DEPLOYMENT.md` | 581 | Full BYOS reference (`strategies.d/`, overlays, demo↔live) |
| `/home/neelesh/NT-V3/docs/API.md` | 1027 | REST + SSE reference |
| `/home/neelesh/NT-V3/docs/SDK_INTEGRATION.md` | 838 | Python SDK + bridge actor wiring |
| `/home/neelesh/NT-V3/docs/SESSION_AND_PASSWORD.md` | 177 | Auth/JWT/password reset |
| `/home/neelesh/NT-V3/docs/MULTI_EXCHANGE_PLAN.md` | 1224 | Future-state plan beyond Binance |
| `/home/neelesh/NT-V3/docs/MIGRATING_FROM_V2.md` | 154 | V2 historical-data import |
| `/home/neelesh/NT-V3/docs/BINANCE_API_SETUP.md` | 221 | Binance demo+live key setup |
| `/home/neelesh/NT-V3/docs/TROUBLESHOOTING.md` | 1227 | Symptom → fix runbook |

### 1.2 `docs/sys_docs/` (system / on-call / maintainer)

| Path | ~LoC | Topic |
|---|---:|---|
| `docs/sys_docs/README.md` | 70 | Index of sys_docs/ |
| `docs/sys_docs/ARCHITECTURE.md` | 1220 | **Master architecture (two-writer model, persistence, NUI, trust zones)** |
| `docs/sys_docs/BUILD_PROCESS.md` | 403 | Active workstreams WS-1 / WS-2 / WS-2.1 / WS-3 + sync gates |
| `docs/sys_docs/NAUTILUS_CORE.md` | 397 | Vendored NT core overview |
| `docs/sys_docs/DISTRIBUTION_MODEL.md` | 178 | GHCR + custom-wheel rationale; PyPI rejected |
| `docs/sys_docs/STORAGE_TIERING.md` | 798 | WS-1 hot/warm/cold tier (pgBackRest + Parquet) |
| `docs/sys_docs/NUI_INTEGRATION_MAP.md` | 247 | REST + SSE endpoint↔UI mapping (36/36, 38/38) |
| `docs/sys_docs/NUI_WAVE5_IMPL_PLAN.md` | 4436 | Wave-5 UI build plan (44 DPs) |
| `docs/sys_docs/OPERATIONS.md` | 713 | Day-2 ops playbook |
| `docs/sys_docs/SIGNING_UNIFICATION_PLAN.md` | 229 | [3.1.17] HTTP-signing unification |
| `docs/sys_docs/POSITION_INJECTION_PLAN.md` | 381 | Operator manual-injection flow |
| `docs/sys_docs/CDC_TRANSLATOR_RUNBOOK.md` | 325 | CDC translator on-call runbook |
| `docs/sys_docs/DR_DRILL_RUNBOOK.md` | (—) | DR drill (pgBackRest restore + replay) |
| `docs/sys_docs/REDIS_LOSS_REHEARSAL.md` | (—) | Redis outage rehearsal |
| `docs/sys_docs/RELEASE_PROCESS.md` | (—) | Tag→GHCR runbook |
| `docs/sys_docs/NT_CORE_RELEASE_CHECKLIST.md` | (—) | NT-core bump checklist |
| `docs/sys_docs/DOCKER_COMMANDS.md` | (—) | Docker / Compose reference |
| `docs/sys_docs/NUI_*` (5 audit + fix-plan files) | (—) | NUI 2026-05-09 multi-agent review snapshots |
| `docs/sys_docs/_audit/L-{1..8}-*.md` | (—) | 8 lens reviews (security, concurrency, financial, chaos, trading, frontend, api, ops) |
| `docs/sys_docs/_plan_audit/*.md` | (—) | Plan-adversarial audit shards (PA-1..PA-4 + NUI plan audit) |

### 1.3 Sibling READMEs

| Path | ~LoC | Topic |
|---|---:|---|
| `strategies.d/README.md` | 121 | **strategies.d plugin contract** (overlay template, contract table) |
| `tests/README.md` | 70 | Test layout |
| `MIGRATION/README.md` | 127 | One-shot V2→V3 migration |
| `installer/README.md` | 78 | Cross-platform install wrapper |
| `postgres/rollback/README.md` | (—) | Reverse migrations |

### 1.4 Archive (skim-only, frozen)

`docs/_archive/` (RECONCILIATION_ARCHITECTURE, WS3_OPTION_E_PLAN,
LOG_TRUTH_MIGRATION_PLAN, HANDOVER_2026-05-01/03, …) — historical record;
not authoritative for current intended design (per
`docs/sys_docs/README.md:69` and `BUILD_PROCESS.md:81-92`).

### 1.5 Vendored NT-core docs (skim-only)

`docs/nautilus_core_docs/{api_reference,concepts,...}` — upstream NT
documentation; describes NT itself, not NT-V3's intended architecture.

---

## 2. Doc enumeration — Nautilus_Strategies repo

| Path | ~LoC | Topic |
|---|---:|---|
| `/home/neelesh/Nautilus_Strategies/README.md` | 261 | Portfolio overview (S6/S1/S7/S11) + SL ports |
| `/home/neelesh/Nautilus_Strategies/STRATEGY_CHECKLIST.md` | 50 | High-level strategy gating |
| `docs/STRATEGY_DEVELOPMENT_GUIDE.md` | 820 | How-to for writing a new strategy |
| `docs/SLBT_GATE3_REMEDIATION_2026-05-15.md` | 1287 | SLBT remediation (active workstream) |
| `docs/HANDOVER_SLBT_PHASE2_2026-05-16.md` | 214 | SLBT phase-2 handover |
| `docs/HANDOVER_SLBT_PHASE3A_PG6_2026-05-16.md` | 243 | SLBT phase-3A handover |
| `strategies/STRATEGY_ARCHITECTURE.md` | 1308 | **Three-layer reference (L1/L2/L3 + SDK)** |
| `strategies/STRATEGY_AUDIT_2026_05_18.md` | 482 | Audit 2026-05-18 |
| `strategies/FLEET_AUDIT_COMPLETE_2026_05_18.md` | 954 | Fleet audit (full) |
| `strategies/FLEET_FIX_PLAN_2026_05_19.md` | 1939 | Fleet fix-plan registry (TODOs by tier) |
| `strategies/REAUDIT_2026_05_18.md` | 536 | Re-audit pass |
| `strategies/HANDOVER_2026_05_20.md` | 192 | Latest session handover — fleet stopped, 7 unpushed commits |
| `strategies/GATE_REGISTRY.md` | 114 | **Canonical 16-gate registry + per-strategy wired matrix** |
| `strategies/OPS_GATE_CHECKLIST.md` | 151 | 10-item pre-live ops gate |
| `strategies/shared/MIXIN_ORDER.md` | 133 | **Canonical MRO + per-strategy registry** |
| `strategies/shared/UNIVERSE_DISCOVERY.md` | 235 | PG-backed dynamic universe (FUTURES + SPOT) |
| `strategies/demo_strategy/README.md` | 138 | DemoStrategy canonical template |
| `strategies/_template/README.md` | 26 | Older template (now superseded by demo_strategy) |
| `strategies/S{1..11}/.../STRATEGY.md` (×9 active) | 88..592 | Per-strategy reference docs |
| `strategies/archived/S7/S7_FundingCarryP1/STRATEGY.md` | (—) | Archived strategy |

---

## 3. Intended-design summary (≤10 lines each)

### 3.1 NT-V3 platform — intended design

NT-V3 is a "BYOS" plug-in operations platform that wraps but does not contain
a trading engine (`docs/sys_docs/ARCHITECTURE.md:40-42`). It ships zero
strategy services; operators drop Compose overlays into `strategies.d/`
(`README.md:122-134`, `strategies.d/README.md:5-9`). PG is the authoritative
trade/event store with two writers on disjoint tables: an in-process bridge
actor (WS-2 schema) and a single out-of-process CDC translator (WS-3
canonical NT-core schema), with the bridge as the production data plane and
the translator as observability (`ARCHITECTURE.md:104`, `:548-588`). NT
Cache (in-memory per strategy) is the truth source; PG is downstream
projection (`ARCHITECTURE.md:552-557`). The manager is a read-heavy
FastAPI/SSE observer that issues commands via PG NOTIFY (`ARCHITECTURE.md:101-102`,
`:218-249`). Redis 7 backs NT-core's `RedisMessageBusDatabase` with AOF
persistence + noeviction (`ARCHITECTURE.md:735-776`). Distribution is GHCR
images built from this repo's 5 custom-patched vendored
`nautilus_core/` — vanilla PyPI is forbidden (`README.md:116-119`,
`DISTRIBUTION_MODEL.md:11-23`).

### 3.2 Nautilus_Strategies — intended design

Strategies live in their own repo, organised as a three-layer stack
(`strategies/STRATEGY_ARCHITECTURE.md:33-101`): L1 per-strategy class with
canonical 5-mixin MRO, L2 shared helpers (`shared/*.py`), L3 SDK-wiring
helpers (`shared/nui_pg_wiring.py`), with NT-V3's `nui/sdk/` bind-mounted
into containers at `/app/sdk` (`STRATEGY_ARCHITECTURE.md:84-111`). The MRO
is fixed by `shared/MIXIN_ORDER.md:18-35` and enforced by
`test_mixin_mro.py`. Every strategy YAML must carry the full canonical
16-toggle gate registry + 2 risk thresholds, even where unwired, so the
schema is uniform across the fleet (`strategies/GATE_REGISTRY.md:21-58`,
`:108-115`). Universe discovery is PG-backed for futures
(S2/S3/S7/S8) and explicit-list (with optional dynamic discovery via
candles_5m + market_caps) for S11 SPOT
(`shared/UNIVERSE_DISCOVERY.md:13-26`, `HANDOVER_2026_05_20.md:79-103`).
`demo_strategy/` is the gold-standard template; `_template/` is
deprecated (`demo_strategy/README.md:4-5`).

---

## 4. Intended design per audit target (≤10 lines each)

### 4.1 DB (persistence layout, ownership, migrations)

> "The strategy process is the only writer for the WS-2 schema (via the
> in-process bridge actor). The CDC translator is the only writer for the
> WS-3 canonical schema. The manager **reads** from both schemas (plus
> issuing NOTIFY commands); it never writes to either."
> — `docs/sys_docs/ARCHITECTURE.md:550`.

PG is one cluster with three ownership zones (`BUILD_PROCESS.md:119-160`):
marketdata (binance-data-updater), NT-core canonical
(`"order"/"position"/"trade"/...`, written by `cdc-translator`), and NUI
metadata + WS-2 projection (`live_trades`, `order_events`,
`reconciliation_log`, `equity_snapshots`, …, written by NUIBridgeActor).
28 idempotent init scripts live in `postgres/init/`
(`ARCHITECTURE.md:151-152`, `:693-705`). Storage layout is host
bind-mount (`./data/postgres/`, `./data/postgres-wal/`,
`./data/redis/appendonlydir/`) — survives `docker volume rm`
(`ARCHITECTURE.md:706-720`, `:741-744`). Translator inserts are
idempotent via `ON CONFLICT DO NOTHING/UPDATE`
(`ARCHITECTURE.md:644-652`). End-state per BUILD_PROCESS.md §"Status
board": Phase 7 bridge retirement formally CANCELLED — bridge stays
permanent (`BUILD_PROCESS.md:61`, `ARCHITECTURE.md:1190`).

### 4.2 NUI (control surface architecture, command flow)

> "NTStore is the only object JSX reads from. NTData is an intermediate
> buffer. NTBus is write-only from JSX's perspective."
> — `ARCHITECTURE.md:824-825`.

Manager is a FastAPI monolith (`manager.py` ~4600 LoC) with REST + SSE +
PG LISTEN/NOTIFY (`ARCHITECTURE.md:114-135`). 111 routes total; 82
auth-gated, 34 CSRF-gated, 6 public (`NUI_INTEGRATION_MAP.md:209-212`).
Commands flow Browser → NTBus → POST → `commands.dispatch` →
`pg_notify("manager_command", …)` → bridge actor → NT OMS, with the
result returning asynchronously via SSE (`ARCHITECTURE.md:218-249`).
SSE event types: 38 unique, all wired (`NUI_INTEGRATION_MAP.md:160-191`).
"No mocks, anywhere" policy with carve-out for static reference content
flagged `// STATIC-DOC:` (`NUI_INTEGRATION_MAP.md:20-38`). Force-exit /
reduce flow is routed through SDK's central `_submit_close_via_pg` —
`live_trades.pos_dir` is truth, never NT cache (`ARCHITECTURE.md:255-321`).

### 4.3 Wiring (strategy registration + deployment integration seams)

> "V3 ships with **zero strategy services**. Add yours by dropping a
> docker-compose overlay into `strategies.d/`"
> — `README.md:123-124`.

Operator-owned strategy code at host path `STRATEGIES_DIR` is bind-mounted
read-only into containers at `/app/strategies`
(`STRATEGY_DEPLOYMENT.md:43-47`, `strategies.d/README.md:34-35`); the
platform's SDK at `./nui/sdk` is bind-mounted at `/app/sdk` read-only
(`strategies.d/README.md:36`). Required structure includes `run.py`,
`_binance_error_classifier.py`, `pg_marketdata.py`, `shared/`, and
per-strategy directories (`STRATEGY_DEPLOYMENT.md:49-80`). YAML carries
`strategy_path`/`config_path` (module:class), `nui.strategy_id` (must
match `NAUTILUS_UI_STRATEGY_ID` env), and free-form `strategy:` params
(`STRATEGY_DEPLOYMENT.md:130-149`). Overlays carry labels
`nautilus.monitor=true` + `nautilus.strategy_id` for auto-discovery and
mandatory hardening: `read_only: true`, `cap_drop: [ALL]`,
`no-new-privileges:true` (`strategies.d/README.md:58-65`,
`OPS_GATE_CHECKLIST.md:69-77`). The strategy registers itself in PG
`strategies` table on first boot via the NUI SDK; the manager UI
auto-discovers it (`strategies.d/README.md:91-92`).

### 4.4 Architecture (module boundaries, config SoT, dependency rules)

> "The platform never imports operator strategy code. It runs your code
> via the universal runner inside a sandboxed container."
> — `docs/STRATEGY_DEPLOYMENT.md:30-31`.

Repository layout split: NT-V3 owns `nui/`, `runner/`, `ops/`,
`strategy_actor/shared/` (the bridge), `nautilus_core/` (vendored),
`postgres/init/`, and Compose files; strategies repo owns L1/L2/L3
under `strategies/` (`README.md:307-330`, `STRATEGY_ARCHITECTURE.md:33-101`).
Trust boundary: L2/L3 are in the strategies repo; the SDK lives in
`NT-V3/nui/sdk/` and is mount-only into strategy containers
(`STRATEGY_ARCHITECTURE.md:111`). Mixin MRO is the single source of truth
in `shared/MIXIN_ORDER.md` and is enforced by `tests/test_mixin_mro.py`
(`MIXIN_ORDER.md:14-16`, `:108-110`). The 16-gate registry is the
canonical schema every strategy YAML must list (`GATE_REGISTRY.md:21-58`).
Trusted runner modes are `local` and `release-wheel` only; vendor-NT
fallback intentionally disables managed `reduce_position` + native
reconciliation (`README.md:228-237`, `strategies.d/README.md:94-99`).

---

## 5. Testable claims for later audit phases (≥5, all citation-backed)

Each claim ↔ one or more code-side seams. Phase ≥1 should verify
implementation against the citing file:line.

### C1 — Two writers, disjoint tables, manager never writes

Citation: `/home/neelesh/NT-V3/docs/sys_docs/ARCHITECTURE.md:550`

> "The strategy process is the only writer for the WS-2 schema (via the
> in-process bridge actor). The CDC translator is the only writer for the
> WS-3 canonical schema. The manager **reads** from both schemas (plus
> issuing NOTIFY commands); it never writes to either."

Test: grep `nui/manager/**` for any `INSERT|UPDATE|DELETE` against
`live_trades`, `order_events`, `reconciliation_log`, `equity_snapshots`,
`"order"`, `"order_event"`, `"position"`, `"trade"`, `"account"`,
`"account_event"`, `"instrument"`, `"currency"`, `"trader"`,
`"strategy"`. Any hit is a violation.

### C2 — NT Cache is truth; PG is projection; reconciler reads NT Cache

Citation: `/home/neelesh/NT-V3/docs/sys_docs/ARCHITECTURE.md:554-557`

> "NT Cache (in-memory, inside each strategy process) is the truth source
> for position state, fill history, and order linkage. PostgreSQL is
> downstream projection — never authoritative for strategy ownership
> decisions."

Test: confirm `strategy_actor/shared/nui_bridge_actor.py` reads from
`self.cache.*` for size/direction and that `live_trades.qty` is never
overwritten by heartbeat / mark-price paths (`ARCHITECTURE.md:381-388`,
"`live_trades.qty` is venue/reconciliation owned"). Any path that
writes `qty` from `PositionChanged` or cache snapshot is a violation
(`ARCHITECTURE.md:393-407`).

### C3 — `live_trades.nt_position_id` is the ownership key for every managed exit

Citation: `/home/neelesh/NT-V3/docs/sys_docs/ARCHITECTURE.md:298-303`

> "PG `live_trades.nt_position_id` must be the NT `position_id` on both
> operator entries and operator exits/reductions."
> … "Operator command routing uses `live_trades.id` as the stable
> per-position identifier."

Test: confirm `nui/sdk/.../_submit_close_via_pg` fails closed when
`nt_position_id` is empty; confirm strategy-local close paths
(`VisionDonchian*`, `Newstrategy4dcaCTL_NT.py`, `AdaptiveTrendV11_NT.py`)
bind `position_id=PositionId(<live_trades.nt_position_id>)` on every
managed exit. Any spot SELL without `position_id` is a violation
(`ARCHITECTURE.md:321-329`).

### C4 — strategies.d/ is the only registration seam; `nautilus.strategy_id` label is the auto-discovery key

Citation: `/home/neelesh/NT-V3/strategies.d/README.md:58-61`

> "labels:
>   nautilus.monitor:     \"true\"
>   nautilus.strategy_id: \"my_btc_long\"
>   nautilus.venue:       \"BINANCE\""

And `/home/neelesh/NT-V3/docs/STRATEGY_DEPLOYMENT.md:225-226`:

> "nautilus.monitor:     \"true\"               # health-monitor + watchdog auto-discover
>  nautilus.strategy_id: \"my_btc_long\"        # MUST match NAUTILUS_UI_STRATEGY_ID"

Test: grep `ops/health-monitor/**` and `nui/manager/**` for the actual
label key(s) used for container discovery. Confirm `NAUTILUS_UI_STRATEGY_ID`
env, `nautilus.strategy_id` label, and `nui.strategy_id` YAML are
strictly equal at runtime — any divergence breaks heartbeats /
commands. Also: confirm `strategies.d/*.yml` is the *only* discovery
seam (no other `docker-compose.*.yml` referenced for strategies in
`scripts/start.sh`).

### C5 — Canonical 5-mixin MRO is the strategy contract; enforced by test

Citation: `/home/neelesh/Nautilus_Strategies/strategies/shared/MIXIN_ORDER.md:19-35`

> "class MyNTStrategy(
>     OrderLifecycleMixin,    # 1. event-hook chain (super() requires front)
>     PositionMetadataMixin,  # 2. metadata helpers (attach/detach keyed by PositionId)
>     SLGateMixin,            # 3. SL gate-stack helpers (G1/S13/S14/etc.)
>     DailyPnLKillMixin,      # 4. daily-kill arithmetic
>     Strategy,               # 5. NT-core base — always last
> ):"

Test: run `pytest strategies/shared/tests/test_mixin_mro.py` against the
4 live strategies (S1-V1C, S1-V1.2, S6, S11) — `MIXIN_ORDER.md:88-99`
explicitly says they do *not* yet match the canonical MRO (G7 retrofit
pending). Any drift between the doc's "Current MRO" column and the
actual class definitions is the gap to flag.

### C6 — 16-gate registry uniform across every strategy YAML

Citation: `/home/neelesh/Nautilus_Strategies/strategies/GATE_REGISTRY.md:3-4`

> "**Status:** authoritative — every strategy YAML must list every gate
> in this registry. Where a gate is unwired in a given strategy, the
> YAML key is informational only."

And `GATE_REGISTRY.md:108-113`:

> "**Operator UX:** every YAML reads the same — `grep -c '_enabled'
> strategy_config.yaml` returns the same count for every strategy."

Test: for each strategy YAML in
`Nautilus_Strategies/strategies/S{1,2,3,4,5,6,7,8,11}/.../*config*.yaml`,
count `_enabled` keys + presence of `daily_kill_threshold`,
`hard_floor_pct`, `min_daily_notional_usdt`, `volume_lookback_days`,
`btc_sma_bars`, `g2_thresholds`, `g2_fail_mode`. Any deficit flags a
gate-schema drift. Also verify the wired-status matrix
(`GATE_REGISTRY.md:67-86`) against the actual Config class fields
(msgspec silently drops unknowns, so absent class fields are inert).

### C7 — `_sl_on_btc_bar` signature is `(self, high, low)` — exactly 2 args

Citation: `/home/neelesh/Nautilus_Strategies/strategies/STRATEGY_ARCHITECTURE.md:70`

> "sl_gate_mixin.py      (SL gate-stack: G1/G9/G7/REG-V11)
>   _sl_on_btc_bar(high, low) — 2 args only"

Test: grep all live strategies (`S{1,2,3,6,7,8,11}/**/*_NT*.py`) for
call sites; any call passing >2 positional args (e.g. `volume`,
`ts_event`) crashes the DataEngine on every BTC 1h bar — this was the
2026-05-18 incident captured in the user's memory.

### C8 — Bind-mount contract: STRATEGIES_DIR ↔ /app/strategies (read-only); ./nui/sdk ↔ /app/sdk (read-only)

Citation: `/home/neelesh/NT-V3/strategies.d/README.md:34-36`

> "volumes:
>   - ${STRATEGIES_DIR}:/app/strategies:ro    # path to YOUR strategy code
>   - ./nui/sdk:/app/sdk:ro                   # platform SDK (do not change)"

Test: every overlay under `strategies.d/*.yml.example` and live
overlays in operator deployments must use `:ro` on both. A `:rw`
strategy mount is a sandbox escape. Cross-check claim from
`HANDOVER_2026_05_20.md:185`: "live containers import
`strategies.shared.nui_bridge_actor` from `Nautilus_Strategies/...`,
NOT `NT-V3/strategy_actor/shared/`" — this contradicts
`docs/STRATEGY_DEPLOYMENT.md:58` ("`nui_bridge_actor.py` … (or
symlink the platform's strategy_actor/shared/)") and is itself a
testable divergence to flag.

### C9 — Phase 7 (bridge retirement) is CANCELLED — bridge stays permanent

Citation: `/home/neelesh/NT-V3/docs/sys_docs/ARCHITECTURE.md:1190`

> "**End-state**: two writers permanent. Bridge owns the WS-2 schema
> (production data plane); CDC translator owns the WS-3 canonical
> schema (observability). The 'Phase 7 bridge retirement' was formally
> cancelled."

And `BUILD_PROCESS.md:81-92`: "Phase 6 ❌ CANCELLED | Phase 7 ❌
CANCELLED … End-state: bridge writes WS-2 schema; translator writes
canonical. Two writers permanent."

Test: confirm `live_trades`, `order_events`, `reconciliation_log`,
`equity_snapshots` tables still exist in `postgres/init/*.sql`; no
`DROP TABLE live_trades` migration is present anywhere. Also confirm
`nui_bridge_actor.py` is still imported by the runner and registered
in every live strategy's actors list. Any code/comment still
referring to a Phase 7 drop is stale.

### C10 — Universe discovery: futures via PG (`candles`), SPOT via `candles_5m` + market_caps; LUNA/LUNC/USTC hard-blacklist

Citation: `/home/neelesh/Nautilus_Strategies/strategies/shared/UNIVERSE_DISCOVERY.md:13-15`

> "Scope: FUTURES strategies only (S2, S3, S7, S8). S11 (SPOT) cannot
> use `discover_symbols_from_pg` at startup — see 'Data source' note
> below."

And `UNIVERSE_DISCOVERY.md:46-47`:

> "_HARD_BLACKLIST: frozenset[str] = frozenset({\"LUNA\", \"LUNC\", \"USTC\"})
> # universe_discovery.py:55"

Test: grep `strategies/shared/universe_discovery.py` for the
blacklist; confirm S2/S3/S7/S8 `on_start` calls
`discover_symbols_from_pg()` (no `account_type` for FUTURES, matching
the doc's "FUTURES only" scope); confirm S11's
`Newstrategy4dcaCTL_NT_Futures.py` uses
`account_type="spot"` per `HANDOVER_2026_05_20.md:91`. Also check DSN
resolution chain `read_pg_dsn` priority (Docker secret →
`POSTGRES_DSN_FILE` → `POSTGRES_DSN` → "") — this is the failure mode
captured in user-memory feedback
`feedback_pg_dsn_resolution.md`.

### C11 — Two-writer race: bridge's `_reconcile_open_pg_against_canonical` projects canonical→WS-2 every cycle

Citation: `/home/neelesh/NT-V3/docs/sys_docs/ARCHITECTURE.md:690`

> "Implementation: `nui_bridge_actor._reconcile_open_pg_against_canonical(strategy_id)`
> (see source for full SQL). Called from `_project_cache_to_pg` before
> `_fetch_pg_open_trades`, so the cold-start guard sees the
> post-reconciliation state. Failure is non-fatal (try/except with
> rollback). Idempotent — safe on every cycle, not just startup."

Test: confirm the method exists in
`strategy_actor/shared/nui_bridge_actor.py` AND in
`Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` (the
divergence flagged in `HANDOVER_2026_05_20.md:185`); confirm freshness
guard `live_trades.created_ts < canonical.ts_closed`
(`ARCHITECTURE.md:662`) is present; confirm it's invoked before
`_fetch_pg_open_trades` in every `_project_cache_to_pg` cycle.

---

## 6. Cross-target divergence flags (preview for later phases)

These are doc-vs-doc inconsistencies already visible at Phase 0:

- **D-1** `STRATEGY_DEPLOYMENT.md:58` permits symlinking
  `strategy_actor/shared` into the strategies dir; `HANDOVER_2026_05_20.md:185`
  says the runtime version is in the strategies repo and divergence has
  occurred. Two source-of-truth claims for the same module.
- **D-2** Two docs differ on the manager port: `NUI_INTEGRATION_MAP.md:14`
  says `8096` ("**Manager URL:** … `${NT_V3_MANAGER_PORT:-8096}`"),
  `README.md:61` says `8095` (the canonical port). The map doc is stale
  on this point.
- **D-3** `BUILD_PROCESS.md:80-89` shows WS-3 Phase 5 SHIPPED + Phase 6/7
  CANCELLED; `MIXIN_ORDER.md:88-92` says live strategies still don't
  have the canonical MRO ("G7 workstream pending"). The "shipped"
  message lives at architecture level while concrete strategy code is
  mid-retrofit. Worth verifying which is current.
- **D-4** `README.md:30` says "10 containers + strategies"; `README.md:46`
  lists 4 live strategy containers ("`nt-v3-ns4dca-ctl`, `nt-v3-s1-vd`,
  `nt-v3-s1-vd-v12-bidir`, `nt-v3-at-v11-ho`"); user memory + the
  strategies repo's HANDOVER_2026_05_20.md cite **8** live strategy
  containers (S1/S1-V1.2/AT-V11-HO/S2/S3/S7/S8/S11 in
  `HANDOVER_2026_05_20.md:14`). The NT-V3 README is stale relative to
  the fleet state.

(End of file — read-only; no other artifacts modified.)
