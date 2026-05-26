# 13 — Complexity & Coupling Findings (Agent A5)

**Scope:** custom NT-V3 platform layer + Nautilus_Strategies live repo. Read-only.
**Inputs:** Phase 0 deliverables (`00_docs_inventory.md`, `01_component_inventory.md`,
`02_config_source_map.md`, `03_change_amplification_trace.md`) plus live filesystem
inspection at audit time (2026-05-20).
**Lens:** Complexity & Coupling — dependency cycles, god-modules, duplicate
abstractions, dead code, configuration source-of-truth fan-out.

Findings are grouped by severity. Each is a specific, actionable defect — not a
restatement of Phase 0 inventory.

---

## Severity legend

- **HIGH** — change-amplifying, ships in production today, plausibly causes
  incidents (silent drift, dead fallback masking failure, audit fatigue).
- **MED** — concrete dead/duplicate code or boundary leak; safe to remove but
  not actively misbehaving.
- **LOW** — clean-up / hygiene; affects only readability and onboarding cost.

---

## HIGH

### [C-01] HIGH · Complexity · Orphan tree `strategy_actor/shared/` is a 11,330-LoC silent fork of live code

Evidence:
```
$ wc -l /home/neelesh/NT-V3/strategy_actor/shared/*.py | tail -1
 11330 total
$ diff -q /home/neelesh/NT-V3/strategy_actor/shared/ \
          /home/neelesh/Nautilus_Strategies/strategies/shared/
Only in Nautilus_Strategies/strategies/shared/: boot_checks.py
Files NT-V3/strategy_actor/shared/circuit_breaker.py and …/strategies/shared/circuit_breaker.py differ
Only in Nautilus_Strategies/strategies/shared/: cold_start_preload.py
Only in Nautilus_Strategies/strategies/shared/: custom_indicators.py
Only in Nautilus_Strategies/strategies/shared/: daily_kill.py
Only in Nautilus_Strategies/strategies/shared/: daily_pnl_kill_mixin.py
Only in Nautilus_Strategies/strategies/shared/: fill_handlers.py
Files NT-V3/strategy_actor/shared/futures_risk.py … differ
Files …/gates.py … differ
Files …/hard_floor_stop.py … differ
Only in …/strategies/shared/: indicator_health.py
Only in …/strategies/shared/: indicator_helpers.py
Files …/log_truth.py … differ
Files …/nui_bridge_actor.py … differ
Only in …/strategies/shared/: nui_pg_wiring.py
Only in …/strategies/shared/: order_sizing.py
Only in …/strategies/shared/: pg_cold_start_preload.py
Files …/position_reconciler.py … differ
Files …/signing.py … differ
Files …/sl_gate_mixin.py … differ
Files …/symbol_normalization.py … differ
Only in …/strategies/shared/: universe_discovery.py
```
And only one production import exists:
```
nui/manager/manager.py:91-100
def _normalize_operator_retry_symbol(value: str) -> str:
    """Normalize failed-entry instrument IDs to strategy logical symbols."""
    try:
        from strategies.shared.symbol_normalization import normalize_logical_symbol
    except ImportError:
        try:
            from strategy_actor.shared.symbol_normalization import normalize_logical_symbol
        except ImportError:
            normalize_logical_symbol = _fallback_normalize_logical_symbol
    return normalize_logical_symbol(value)
```
Grep across the whole NT-V3 platform (excluding `tests/`, `examples/`,
`__pycache__/`, `nautilus_core/`) confirms **`manager.py:97` is the only
non-test, non-self importer of `strategy_actor.shared`** (`grep -rn
"from strategy_actor"` → 1 hit).

Issue: `strategy_actor/shared/` is a hard fork of `strategies/shared/`. 16
of 25 files are byte-identical to live; 9 have drifted (so the operator
cannot even point at the orphan as "the older copy"). The runner image
does not COPY `strategy_actor/`, and the manager container's `/app` does
not contain it (Phase 0 confirmed via live container inspection). The
only call-site that names it is a 3-tier fallback that first tries
`strategies.shared`, then orphan, then a local `_fallback_normalize_logical_symbol`
defined 30 lines above — so even on the host where the orphan exists on
disk, the production import always resolves to `strategies.shared` first
(strategies are bind-mounted at `/app/strategies/` per the strategies-deploy
docs in MEMORY.md).

Wiring/Deploy impact: every git pull and grep across NT-V3 returns these
11,330 LoC as live signal. Future audits, refactors and AI assistants
must continuously distinguish the live `strategies/shared/` copy from
the dead orphan. The drift extent (9 files including `nui_bridge_actor.py`
which is 5,622 LoC) means any IDE "go-to-definition" without precise
path filtering lands in the wrong tree.

Fix:
1. Delete `/home/neelesh/NT-V3/strategy_actor/` recursively after
   replacing `manager.py:96-97` with a direct `from strategies.shared.
   symbol_normalization import …` (no fallback — the live mount is
   mandatory per `preflight.sh:99-101`). The pre-existing
   `_fallback_normalize_logical_symbol` already covers the ImportError
   branch.
2. Add a regression test: `grep -r "from strategy_actor" nui/` → empty.

Effort: **S** (delete + 4-line manager.py edit + grep test).
Impact: **11,330 LoC removed**, 1 import-fallback layer collapsed,
24 ghost modules removed from grep noise.

---

### [C-02] HIGH · Architecture · `ui_assets.py` carries 6,290 LoC of dead V2 dashboard for a `/v2` rollback endpoint

Evidence:
```
nui/manager/ui_assets.py  total 6,727 LoC
  L14-29   _v3_cache_bust()              (16 LoC)
  L27-29   _get_dashboard_html()         alias → v3
  L32-427  _get_dashboard_html_v3()      396 LoC (small shell + <script src=…>)
  L430-6727 _get_dashboard_html_v2()    6,298 LoC inline HTML/CSS/JS
$ grep -n "_get_dashboard_html_v2" nui/manager/manager.py
132:    from .ui_assets import _get_dashboard_html, _get_dashboard_html_v2
134:    from ui_assets import _get_dashboard_html, _get_dashboard_html_v2
2855:        _get_dashboard_html_v2(),

nui/manager/manager.py:2852-2857
    @app.get("/v2", response_class=HTMLResponse)
    def dashboard_v2():
        return HTMLResponse(
            _get_dashboard_html_v2(),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )
```
V3 is the active dashboard (`ui_assets.py:5-10` docstring: "V3 (current),
served from static/v3/", "V2 (rollback): Available at /v2"). V3's HTML
shell is only ~395 LoC; the rest of the 6,727-LoC file is the legacy
inline V2 dashboard kept behind a single `/v2` route. The compiled React
bundle for the production UI lives at `nui/manager/static/v3/dist/v3_app.js`
(200K) — V2 is genuinely dead-end rollback weight.

Issue: 93% of the largest module in the manager is a legacy rollback
shim with no expiry policy. Every git diff, IDE load, search, and
auto-format pass touches it.

Wiring/Deploy impact: the file's sheer size is the primary reason
Phase 0 flagged `ui_assets.py` as the highest-LoC module in the
manager (6,727 LoC). Deleting V2 reduces the manager package by ~6.3K LoC
and removes the `_get_dashboard_html_v2` symbol that is currently part of
`manager.py`'s 8-line import block (lines 130-134).

Fix:
1. Delete the `/v2` route (`manager.py:2852-2857`).
2. Delete `_get_dashboard_html_v2()` (`ui_assets.py:430-6727`).
3. Remove the symbol from the import in `manager.py:132-134`.
4. Drop the V2 reference from the `ui_assets.py` module docstring.

Effort: **S** (single PR, no behaviour change for any user not typing /v2).
Impact: **~6,300 LoC removed**, ui_assets.py drops from 6,727 → ~430 LoC.

---

### [C-03] HIGH · Complexity · Manager monolith — 5,327 LoC, 118 FastAPI routes, 144 functions in a single file

Evidence:
```
$ wc -l /home/neelesh/NT-V3/nui/manager/*.py
   5327  manager.py
    901  pg_trades.py
    520  pg_endpoints.py
    445  upnl_stream.py
    441  db.py
    344  notifications.py
    249  commands.py
    199  auth.py
    170  pnl_decomposition.py
     40  regime_timeline.py
$ grep -cE "^@app\." nui/manager/manager.py
118
$ grep -cE "^(async )?def "  nui/manager/manager.py
144
```
`manager.py` registers 118 distinct FastAPI routes spanning, by URL
prefix: `/api/v1/token/{login,refresh,logout}` (auth), `/api/v1/admin/*`
(20+ ops endpoints incl. container restart, pg/vacuum, pg/backup,
pg/migrate, container-logs, sse_clients), `/api/v1/strategies/{sid}/*`
(40+ per-strategy GETs and POSTs — trades, profit, equity, locks,
commands, reconcile, modify_stop, reduce, force-exit), `/api/v1/risk/*`
(rejections, funding, rate-utilization, max-notionals), `/api/v1/reports/*`
(orders, order-events, fills, positions, account, failed-entries),
`/api/v1/dashboard/overview`, `/api/v1/regime`, `/api/v1/quotes`,
`/api/v1/account-state`, `/api/v1/adapter-config`,
`/api/v1/component-{state,health}`, plus the dashboard HTML routes and
SSE generator.

Issue: a single file owns 118 routes covering auth, admin/ops,
per-strategy reads, risk read-models, reports, container control, PG
admin (vacuum/backup/migrate from a web endpoint), system stats, SSE
fan-out, and dashboard delivery — **eight orthogonal product surfaces**
in one module. Phase 0's seed evidence over-stated this ("doesn't reuse
its siblings"): manager.py *does* import `auth/db/commands/upnl_stream/
pg_endpoints/ui_assets/pg_trades` (`manager.py:107-194`). The problem
is not fan-in — it is that the surface area inside `manager.py` itself
is too big to bound. Adding (or audit-reading) a single endpoint
requires re-scanning the 5,327-LoC file because route order, shared
globals (`_sse_queues`, `_sse_metrics`, `_pg_conn`, `_redis_revoke`),
and authn dependencies (`_require_authed`, `_check_strategy_exists`)
all live at module scope.

Wiring/Deploy impact: every change to any endpoint requires touching
`manager.py`, defeating the partial extraction that already exists in
sibling files. The 7 extractions already done (`auth.py`, `db.py`,
`commands.py`, `upnl_stream.py`, `pg_endpoints.py`, `ui_assets.py`,
`pg_trades.py`) have **stopped at the seam**: routes were not moved
out, only helpers.

Fix: Move route registrations into APIRouter sub-modules grouped by
surface. Cite lines:
- `nui/manager/routes_auth.py`         ← `manager.py:758-921`   (3 routes)
- `nui/manager/routes_admin.py`        ← `manager.py:1014-1121, 4053-4732, 5041-5283` (≈30 routes)
- `nui/manager/routes_strategies.py`   ← `manager.py:1319-2353, 2590-2842, 3872-4116` (≈55 routes)
- `nui/manager/routes_risk.py`         ← `manager.py:2248-2292, 2896-3198` (≈8 routes)
- `nui/manager/routes_reports.py`      ← `manager.py:3613-3819, 4753-4894` (≈9 routes)
- `nui/manager/routes_dashboard.py`    ← `manager.py:2844-2857` (2 routes)
- `manager.py` retains: lifespan, SSE generator, app construction, route mounting.

Each new module attaches its `APIRouter` via `app.include_router()` in
the lifespan section. Target: `manager.py` ≤ 800 LoC.

Effort: **L** (118 routes; gated by per-router test coverage; each
move is a 1-commit refactor).
Impact: **5,327 → ~800 LoC** for `manager.py`; each surface becomes
independently auditable.

---

### [C-04] HIGH · Coupling · 5 independent PG-DSN loaders silently fail to `""` and crash on local socket

Evidence: documented in `02_config_source_map.md` §2.7 and §3 "PG DSN
resolution" row, and as a recurring incident class in
`MEMORY.md:feedback_pg_dsn_resolution.md`. The five loaders are:
```
nui/manager/db.py:40-43
    dsn = os.environ.get("POSTGRES_DSN", "")
    if not dsn:
        file_path = os.environ.get("POSTGRES_DSN_FILE", "")
        if file_path and Path(file_path).exists():
            dsn = Path(file_path).read_text().strip()

nui/manager/pg_endpoints.py:298-300
    dsn = os.environ.get("POSTGRES_DSN", "").strip()
    if not dsn:
        dsn_file = os.environ.get("POSTGRES_DSN_FILE", "").strip()

nui/manager/upnl_stream.py:125-136
    direct = os.environ.get("POSTGRES_DSN", "").strip()
    (independent reload that does not call db.py)

strategies/shared/circuit_breaker.py:273-276
    dsn = (os.environ.get("POSTGRES_DSN") or "").strip()
    if not dsn:
        secret = (os.environ.get("POSTGRES_DSN_FILE") or "").strip()

strategies/shared/universe_discovery.py:45-53
    def read_pg_dsn(...):
        dsn_file = os.environ.get("POSTGRES_DSN_FILE", "")
        ...
        return os.environ.get("POSTGRES_DSN", "")
```
The MEMORY.md feedback file records that `self.cfg.pg_dsn` /
`self.cfg.pg_marketdata_dsn` "default to `""`" — empty DSN routes
psycopg2 to the local unix socket and crashes a strategy on startup.
The incident-reference event is S3 restart loop 2026-05-18.

Issue: five different functions reimplement the same env+file fallback
with slightly different shapes (`os.environ.get`, `or ""`, `.strip()`,
`Path(...).exists()` vs raw `open()`). Each is its own bug surface.

Wiring/Deploy impact: a single new secret (or a typo'd env var) must
be propagated to **5 call-sites** + the compose secrets block
(`docker-compose.yml:55-66`) + every per-strategy overlay
(`strategies.d/*.yml`) before the system is consistent.

Fix:
1. Canonicalise `read_pg_dsn` in `strategies/shared/universe_discovery.py`
   (already exists at L45-53; widen its docstring contract).
2. Replace the four other implementations with `from
   strategies.shared.universe_discovery import read_pg_dsn` (the
   manager containers already mount that module via the strategies
   bind, per Phase 0).
3. Raise `RuntimeError` on empty DSN — never return `""`. Currently
   every loader silently returns empty, which is what enables the
   incident class.
4. Add a unit test that imports each former call-site and asserts
   it raises on empty env.

Effort: **M** (one canonical function + 4 call-site replacements +
explicit-raise change + test).
Impact: **5 sources → 1 canonical**; one feedback file's incident
class closed.

---

## MED

### [C-05] MED · Dead code · `strategies/shared/gates.py` (506 LoC) has zero importers

Evidence:
```
$ grep -rn "from strategies\.shared\.gates\|from strategy_actor\.shared\.gates\|from\s*\.gates\|import gates" \
        /home/neelesh/NT-V3 /home/neelesh/Nautilus_Strategies \
        --include="*.py" | grep -v __pycache__ | grep -v /tests/
(empty)
$ grep -n "^class\|^def" /home/neelesh/Nautilus_Strategies/strategies/shared/gates.py
45:class GateStack:
```
Single class `GateStack`, no caller. Both copies (live + orphan) sit
unused. Live = 506 LoC, orphan = 506 LoC (identical-ish; orphan is in
the `Files … differ` set per [C-01], so any deletion must take the
orphan first).

Issue: Phase 0 flagged `gates.py` as 0 fan-in dead code. Confirmed.

Wiring/Deploy impact: clean-up only; no runtime behaviour changes.

Fix: delete `strategies/shared/gates.py`. The orphan goes with [C-01].
Search for any string-based dynamic import (`importlib.import_module(
"strategies.shared.gates")`) before delete — grep returns zero hits.

Effort: **S** (single-file delete + grep gate).
Impact: **506 LoC removed** in live tree; total dead from
[C-01]+[C-02]+[C-05] = **~18,140 LoC** out of the platform repo.

---

### [C-06] MED · Boundary leak · Orphan `strategy_actor/shared/futures_risk.py` imports from live `strategies.shared.signing` at module scope

Evidence:
```
strategy_actor/shared/futures_risk.py:80-89
from __future__ import annotations

import random
import threading
import time
from typing import TYPE_CHECKING, Optional

import requests

from strategies.shared.signing import binance_headers, sign_query   # ← cross-repo, top-level
```
The orphan tree is structurally inside the NT-V3 platform repo, but
line 89 reaches into the live `strategies/` namespace (which lives at
`Nautilus_Strategies/strategies/`, mounted via `STRATEGIES_DIR`). This
is a **module-scope, unconditional** import — not a `try/except`
fallback — meaning import of the orphan's `futures_risk` will fail
hard the instant the live mount goes missing.

Issue: the same orphan tree that Phase 0 calls dead and unused contains
a hard dependency on the live tree. If anyone *did* re-add a
`from strategy_actor.shared.futures_risk` somewhere (e.g. by mistakenly
copying a docstring example), they would import-chain into the live
namespace from inside a directory whose deploy contract says it does
not exist on the runner image (`Dockerfile` does not COPY `strategy_actor/`,
per Phase 0).

Wiring/Deploy impact: silent on production today (no importer), but
the dependency exists and is grep-discoverable, which is exactly the
kind of footgun that makes future audits land on the wrong answer.

Fix: deletion under [C-01] removes this leak. If [C-01] is delayed,
at minimum delete `strategy_actor/shared/futures_risk.py:89` (turn into
a TYPE_CHECKING-gated import or drop the function entirely).

Effort: **S** (subset of [C-01]).
Impact: **1 cross-repo top-level import removed**.

---

### [C-07] MED · Duplicate · `strategy_actor/shared/environment_loader.py` and `strategies/shared/environment_loader.py` are both authoritative-looking copies of the secret/env registry

Evidence:
```
$ grep -rn "BINANCE_API_KEY|BINANCE_API_SECRET" \
        /home/neelesh/Nautilus_Strategies/strategies/shared/ \
        /home/neelesh/NT-V3/strategy_actor/shared/ --include="*.py"
strategies/shared/environment_loader.py:110:    "binance_api_key":         "BINANCE_API_KEY",
strategies/shared/environment_loader.py:111:    "binance_api_secret":      "BINANCE_API_SECRET",
strategy_actor/shared/environment_loader.py:110:    "binance_api_key":         "BINANCE_API_KEY",
strategy_actor/shared/environment_loader.py:111:    "binance_api_secret":      "BINANCE_API_SECRET",
```
Both files contain a `SECRETS` dict, `LEGACY_SECRETS` dict, `ENV_VARS`
dict, `DEFAULTS` dict, and `SYMBOL_TEMPLATES` dict. They are
byte-identical per the Phase 0 diff (both fall into the "16
identical" bucket of [C-01]). The orphan file is unused; the live
file is the actual config registry (`02_config_source_map.md` row 38,
row 47). But to an auditor or AI assistant grepping for
"BINANCE_API_KEY", both copies appear with equal weight.

Issue: a single source of truth for the platform's secret vocabulary is
diluted by an unused identical copy. This is the smallest-impact
member of the [C-01] bundle but the highest-risk for future drift —
because they are currently byte-identical, a future edit to live
`environment_loader.py` will not flag the orphan as stale, and the
orphan's content will silently fall behind the moment the next secret
is added.

Wiring/Deploy impact: zero today; non-zero the next time `SECRETS`
adds an entry.

Fix: subsumed by [C-01]. Until then, add a CI grep that fails if the
two files diverge (`diff strategy_actor/shared/environment_loader.py
strategies/shared/environment_loader.py` must be empty).

Effort: **S** (subset of [C-01]).
Impact: closes one drift window.

---

### [C-08] MED · Coupling · "Register one strategy" touches **15** distinct config sources (vs. the README's stated 3)

Evidence: `02_config_source_map.md` §4.2 enumerates 15 sources;
`03_change_amplification_trace.md` §0 reports an 8-file floor for the
recent `298b8cf` 4-strategy add. The discrepancy between 8 and 15 is
real: 8 is "files-edited-by-the-author" (the BYOS plugin payload), 15
is "places-that-must-be-in-agreement" (incl. platform compose secrets
block, compose env, secret files, PG init, SDK register UPSERT,
template glob, health-monitor static list).

Specific touch-points from §4.2 (single strategy):
```
1. <Strategy>_NT.py
2. StrategyConfig dataclass defaults (same file)
3. strategy_config.yaml
4. strategies.d/<name>.yml
5. .env STRATEGIES_DIR
6. .env BINANCE_MODE
7. secrets/*.secret (≥5 files)
8. docker-compose.yml:48-91 secrets: block
9. PG strategies table row (UPSERT at SDK runtime)
10. healthcheck heartbeat path (in overlay + strategy code)
11. register_force_exit_callback (per-strategy code)
12. SLGateMixin gate_enabled fields (config + YAML)
13. ops/telegram-relay/queries.py reload (configs dir mount)
14. capital pool seed (optional)
15. labels: nautilus.monitor: "true"
```

Issue: rows #1-9 are mandatory; #10-15 are conditional but contract-
driven (you cannot opt out of #10 if you want healthchecks, etc.).
README claims "3"; reality is 9 mandatory minimum.

Wiring/Deploy impact: every new strategy multiplies coordination cost
across these 9-15 sites. Phase 0 estimates a 5K-LoC strategy
commit (cf. `298b8cf` 21-file add) plus an out-of-tree gitignored
overlay file plus PG row UPSERT.

Fix (collapse candidates):
- **#5 + #6** consolidate into a single `runtime.yaml` per host (or
  inline in each overlay with `${VAR:-default}` — already partially
  done).
- **#2** (dataclass default) and **#3** (YAML field): generate the
  dataclass from the YAML schema, or use msgspec.Struct with
  `frozen=True, kw_only=True` and load YAML directly (eliminate
  duplicate default).
- **#10 + #15** consolidate into a single declarative health spec
  that auto-emits both the overlay healthcheck and the label.
- **#11** auto-wire `register_force_exit_callback` from `run.py`
  via convention (already half-done in `nui_pg_wiring.init_nui_and_pg`).
- **#13** retire the telegram-relay YAML reloader and have it read
  the same PG `strategies` row that #9 UPSERTs.
- **#8** make the platform compose secrets block enumerate from the
  union of overlay-declared secrets at build time (small script).

Effort: **L** (incremental, 6 sub-tasks, each one PR).
Impact: target 9 → 5 mandatory sources, removes the silent-disagreement
class of bug.

---

### [C-09] MED · Complexity · `nui_bridge_actor.py` is a 5,621-LoC actor with 111 methods on a single class

Evidence:
```
strategies/shared/nui_bridge_actor.py
  Total LoC: 5,621
  Top-level classes: NUIBridgeConfig (L399), NUIBridgeActor (L456)
  Methods on NUIBridgeActor (grep "^    def "): 111
  Module-level helpers (grep "^def "): 9

Selected method sequence (line numbers):
  468 __init__                       (88 LoC)
  571 on_start                       (262 LoC)
  833 on_stop                        (75 LoC)
  908 _seed_mark_price_subscriptions (118 LoC)
 1026 _setup_pg_listen, _reconnect_pg_listen, _poll_pg_listen, _handle_pg_command, _close_pg_listen
 1160 _on_order_event, _on_position_event, _on_account_event, _purge_account_events
 1373 _on_component_state_changed   (56 LoC)
 1429 _handle_ws_component_health
 1538 on_quote_tick, on_trade_tick, on_instrument_status
 1637 _setup_portfolio_analyzer, _calc_portfolio_stats, _persist_stat_rows,
      _publish_rate_stats, _publish_max_notionals, _publish_emulator_stats
 1854 get_msgbus_snapshot
 1894 _publish_adapter_config
 1925 on_order_book_deltas
 1990 _on_signal_data, _on_reconciliation_event
 2076 _snapshot_nt_positions, _fetch_pg_open_trades,
      _reconcile_open_pg_against_canonical, _prepare_reconciliation_open_rows,
      _fetch_other_strategy_symbols, _fetch_recent_reconciled_closures,
      _fetch_proven_managed_keys
```

Issue: One NT-core `Actor` subclass owns at minimum 6 distinct
concerns: (1) PG LISTEN/NOTIFY command socket, (2) Order/Position/
Account event projection to PG (`_on_*_event`), (3) Component-state
+ WS health monitoring, (4) Portfolio analyzer + custom-statistic
emission, (5) Adapter config / rate-stats / max-notional publication,
(6) Reconciliation read-models against canonical PG `live_trades`.

Wiring/Deploy impact: any change to (e.g.) the reconciliation
projection routes risks a regression in PG LISTEN, because both
ride on the same `__init__` initialised globals and event loop
dispatch. The `on_start` method alone is 262 LoC.

Fix: split by extracting helper classes that the Actor *composes*:
- `nui_bridge_pg_listen.py` ← lines 1026-1158 (PG command socket)
- `nui_bridge_projection.py` ← lines 1160-1370 (order/position/account → PG)
- `nui_bridge_health.py`     ← lines 1373-1537 (component-state + WS health)
- `nui_bridge_portfolio.py`  ← lines 1637-1853 (analyzer + stats publish)
- `nui_bridge_reconcile.py`  ← lines 2076-2700 (PG reconciliation reads)
- `nui_bridge_actor.py` retains: `NUIBridgeConfig`, `NUIBridgeActor` glue,
  the on_start/on_stop sequence, msgbus subscribes.

Each extracted file is a plain class instantiated from the actor's
`__init__`, with the actor holding a reference. No NT-core inheritance
contract is broken.

Effort: **L** (5 extractions; integration tests on each).
Impact: 5,621 → ~1,500 LoC for the actor file; each concern is
independently unit-testable.

---

## LOW

### [C-10] LOW · Dead code · 9 of 25 orphan files have drifted from live but still exist on disk

Evidence: from the `diff -q` in [C-01]:
```
Files differ (orphan vs live):
  circuit_breaker.py
  futures_risk.py
  gates.py
  hard_floor_stop.py
  log_truth.py
  nui_bridge_actor.py
  position_reconciler.py
  signing.py
  sl_gate_mixin.py
  symbol_normalization.py
```
Issue: the drifted copies are not just dead, they actively misrepresent
the live behaviour. If a developer reads orphan `sl_gate_mixin.py` and
believes it is the working version, they will design fixes against
old logic. (E.g. the live `sl_gate_mixin.py:257` is the canonical
`_sl_on_btc_bar(high, low)` signature per
`MEMORY.md:feedback_sl_on_btc_bar_signature.md`; the orphan might differ.)

Wiring/Deploy impact: pure cognitive cost. Zero runtime impact.

Fix: subsumed by [C-01].

Effort: **S**.
Impact: removes 9 drifted look-alikes.

---

### [C-11] LOW · Convention · Most "shared" modules use docstring-only self-imports that look like dependencies in grep

Evidence:
```
$ grep -nE "from\s+(strategies)\.shared\.[a-z_]+\s+import" \
       Nautilus_Strategies/strategies/shared/*.py
shared/circuit_breaker.py:9      ← docstring example
shared/circuit_breaker.py:14     ← docstring example
shared/halt_detection_gate.py:9  ← docstring example
shared/halt_detection_gate.py:20 ← docstring example
shared/halt_detection_gate.py:57 ← actual top-level import (cycle candidate, see below)
shared/hard_floor_stop.py:10     ← docstring example
shared/position_metadata_mixin.py:30 ← docstring example
shared/position_id.py:22         ← docstring example
shared/risk_state.py:52          ← docstring example
shared/lifecycle_preflight.py:25 ← docstring example
shared/catalog_utils.py:24       ← docstring example
shared/upnl_preflight.py:13      ← docstring example
shared/seq_recovery.py:35        ← docstring example
shared/order_sizing.py:26        ← docstring example
shared/circuit_breaker.py self-references in docstring at lines 9, 14
```
Issue: dependency analysers and AI assistants that grep for `from
strategies.shared.foo import` get a false positive on the docstring
imports, inflating the apparent fan-in. The single real cycle candidate
is `halt_detection_gate.py:57` → `circuit_breaker.py` (function-body
import — runtime, not module-level), and `nui_pg_wiring.py:67` →
`hard_floor_stop.py` (top-level).

Wiring/Deploy impact: false-positive cycle reports during audits.

Fix: convert all in-docstring code samples to be enclosed in
`>>> ` prompts or fenced ```python` blocks so static analysers can
skip them. (sphinx-style doctests are already partially used —
standardise.)

Effort: **S** (mass-edit, ~20 files).
Impact: cleaner cycle/coupling graphs in future audits.

---

### [C-12] LOW · Convention drift · Mixin MRO is consistent across S2/S3/S7/S5 but **not** S1/S6/S11

Evidence (verified at audit time):
```
S2  ZvwapStrategy_NT.py:310-316
class ZvwapStrategy_NT(
    OrderLifecycleMixin,
    PositionMetadataMixin,
    SLGateMixin,
    DailyPnLKillMixin,
    Strategy,
):

S3  MacheteV8b_NT.py:287-293
class MacheteV8b_NT(
    OrderLifecycleMixin,
    PositionMetadataMixin,
    SLGateMixin,
    DailyPnLKillMixin,
    Strategy,
):

S7  VisionDonchianChand_NT.py:489-495
class VisionDonchianV1_2_Chand_NTStrategy(
    OrderLifecycleMixin,
    PositionMetadataMixin,
    SLGateMixin,
    DailyPnLKillMixin,
    Strategy,
):
```
Identical canonical MRO confirmed for S2, S3, S7 (and per MIXIN_ORDER.md
also for S4 and S5). `MIXIN_ORDER.md:94-99` documents the deferred-MRO
state for S1, S6, S11:
```
| VisionDonchianV1C_NTStrategy   | [PositionMetadataMixin, Strategy]            target: +OrderLifecycleMixin
| VisionDonchianV1_2_NTStrategy  | [Strategy]                                   target: +OrderLifecycleMixin +PositionMetadataMixin
| AdaptiveTrendV11_NTStrategy    | [PositionMetadataMixin, Strategy]            target: +OrderLifecycleMixin
| Newstrategy4dcaCTL_NTStrategy  | [PositionMetadataMixin, Strategy]            target: +OrderLifecycleMixin
```

Issue: 4 of the 7 live strategies have an MRO that explicitly diverges
from the canonical 4-mixin stack. This is acknowledged in
`MIXIN_ORDER.md` as "target: G7" but no PR has landed. Until it does,
two camps of strategies exist with different lifecycle event semantics.

Wiring/Deploy impact: any cross-strategy fix that assumes
`OrderLifecycleMixin` is present (e.g. `on_order_denied` logging)
silently no-ops on S1/S6/S11.

Fix: ship the G7 retrofit per `MIXIN_ORDER.md:94-99` — add the missing
mixins to all 4 strategies. Adversarial test: parametrise
`test_mixin_mro.py` over **all** live strategy classes (not just the
SLBT cohort), asserting the canonical MRO is present.

Effort: **M** (4 strategies × small edits, but each requires backtest
re-validation per `MEMORY.md:feedback_backtest_before_indicator_swap.md`).
Impact: 4 MRO outliers → 0; one cross-cutting bug class closed.

---

## Cycle candidates examined and rejected

For completeness, the audit chased the following potential cycles and
found them to be **non-cycles**:

| Suspected edge | Verdict |
|---|---|
| `halt_detection_gate.py:57 → circuit_breaker.py` (live) | Single-direction; `circuit_breaker.py` does not import back. Not a cycle. |
| `nui_pg_wiring.py:67 → hard_floor_stop.py` (live) | Single-direction. Not a cycle. |
| `fill_handlers.py:38-43 → boot_checks + hard_floor_stop + trade_logging` | Three-way fan-out, but no return edges. Not a cycle. |
| `nui_bridge_actor.py:88,100,176,192,208 → circuit_breaker, log_truth, position_reconciler, symbol_normalization, custom_statistics` | All function-scope imports; analyzed for cycles back to `nui_bridge_actor` — none found. |
| Manager `manager.py → auth/db/commands/pg_endpoints/upnl_stream/ui_assets/pg_trades` | Tree, not cycle. siblings import each other only via `commands.py:21 → db` and `pg_endpoints.py:26 → db`. |

The platform has god-modules but does not have import cycles. The single
cross-repo top-level import (the only one in the whole audit) is
documented in [C-06].

---

## Summary table

| # | Sev | LoC delete | Sources collapsed | Edges cut | Effort |
|---|-----|-----------:|------------------:|----------:|--------|
| C-01 | HIGH | 11,330 | 1 import-fallback | 24 ghost modules removed from grep | S |
| C-02 | HIGH | 6,290  | — | 1 dead route | S |
| C-03 | HIGH | (net 0 — moved) | — | 118 routes → 6 routers | L |
| C-04 | HIGH | — | 5 PG-DSN loaders → 1 | 4 import sites collapsed | M |
| C-05 | MED  | 506    | — | — | S |
| C-06 | MED  | (subset C-01) | — | 1 cross-repo top-level import | S |
| C-07 | MED  | (subset C-01) | 1 SECRETS registry duplicate | — | S |
| C-08 | MED  | — | 15 → 5–9 strategy-add sources | ≈10 places | L |
| C-09 | HIGH-adj/MED | (net 0 — moved) | — | 111 methods → 6 classes | L |
| C-10 | LOW  | (subset C-01) | — | — | S |
| C-11 | LOW  | ≈40 | — | False-positive cycle edges | S |
| C-12 | LOW  | — | — | 4 MRO outliers → 0 | M |

**Total LoC deletion proposed (excluding moves):** ≈18,166 LoC
(11,330 [C-01] + 6,290 [C-02] + 506 [C-05] + 40 [C-11]).

**Total config sources collapsed:** 5 DSN loaders → 1 (C-04); 15 strategy-
add sites → 5-9 (C-08); 1 duplicate SECRETS registry (C-07).

**Total dead/unused imports removed:** 1 cross-repo top-level import
(C-06); 24 ghost modules dropped from the module index (C-01); ~17
docstring "false" imports normalised (C-11).
