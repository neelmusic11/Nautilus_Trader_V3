# A3 — NUI / Interface Auditor — Findings (2026-05-20)

Scope: `nui/manager/`, `nui/sdk/`, `nui/manager/static/`, `ops/telegram-relay/`,
plus the strategy-side bridge (`strategies/shared/nui_bridge_actor.py`,
`strategies/shared/nui_pg_wiring.py`).

Thesis under test (per the brief): the NUI control surface should be
**business-logic only** (strategy name, P&L, status, simple commands).
Infrastructure (container names, endpoints, Docker labels, raw SQL,
service internals) should NOT leak into the user-facing surface.

The audit confirms the thesis is **comprehensively violated**. Infra
leaks are not occasional — the dashboard, the JSON API, and the
Telegram bot are all built around exposing Docker / Postgres / SQLite
primitives directly to the operator.

## Scope inventory (verify-don't-derive)

- `manager.py` 5,327 LoC, **118 HTTP route decorators** (`grep -nE "@app.(get|post|put|delete|patch)"` → 118).
  267 top-level `def`/`class` declarations.
- `ui_assets.py` 6,727 LoC: `_get_dashboard_html_v3` (398 LoC, lines 32-429)
  + `_get_dashboard_html_v2` (6,297 LoC, lines 430-6727). V3 is a thin shell
  that loads `/static/v3/components/*.js`; V2 is a single inlined HTML +
  CSS + JS string.
- `nui/manager/static/v3`: `styles.css` 618 LoC, `v3_app.jsx` 2,782 LoC,
  `v3_ext.jsx` 1,339 LoC; dist bundles total 4,119 LoC (built by stage-1
  Dockerfile and overlaid into `/app/static/v3/dist`).
- `nui_bridge_actor.py` 5,621 LoC, `nui_pg_wiring.py` 353 LoC.
- `ops/telegram-relay/bot_handler.py` 2,116 LoC, `queries.py` 1,036 LoC.
- Sibling helpers ARE imported (Phase-0 seed claim is **wrong**):
  `manager.py:107-194` does an explicit relative-import chain for
  `auth.py`, `db.py`, `pg_endpoints.py`, `commands.py`, `upnl_stream.py`,
  `pg_trades.py`, `ui_assets.py`. They are not dead code. The monolith
  problem is the **remaining 5,000 LoC** of routes + handlers that did
  not get extracted.

---

## CRITICAL

### [N-C1] Critical · Abstraction · NUI · manager.py
**Evidence:** `nui/manager/manager.py:4151-4509`, esp. 4231-4509, plus
`ui_assets.py` v3_app.jsx references to `/admin/containers`,
`/admin/container/{name}/restart`, `/admin/container/{name}/stop`,
`/admin/container-logs`, `/admin/logs/archive`.
```
4151:# Container operations (via docker-socket-proxy)
4154:_DOCKER_HOST_ENV = os.environ.get("DOCKER_HOST", "tcp://docker-socket-proxy:2375")
4231:@app.get("/api/v1/admin/containers")
4232:def list_containers(_=Depends(_require_authed)):
4287:            "image":    c.get("Image") or "",
4296:        "containers": out,
4298:        "docker_host": _DOCKER_HOST,
4299:        "compose_project": project,
4393:@app.post("/api/v1/admin/container/{name}/restart")
4405:@app.post("/api/v1/admin/container/{name}/stop")
```
**Issue:** The dashboard surfaces raw Docker container names, image refs,
compose-project labels, container IDs, and exposes restart/stop/`exec`
verbs straight to the browser. There are 9 endpoints whose contract is
literally "Docker daemon REST passed through" (paths under
`/api/v1/admin/container*`, `/admin/logs/archive`). `list_containers`
returns `docker_host` and `compose_project` in its JSON body — the UI
**knows** the user is talking to docker-socket-proxy. This violates the
business-logic-only thesis at the wire format.
**Wiring/Deploy impact:** Coupling the user-facing API to Docker means
any non-Docker deployment (k8s, systemd, bare-metal) requires a new UI
contract. The "graceful restart" in Telegram (`bot_handler.py:1774-1913`)
hardwires the same coupling — it falls back to `_q.restart_container`
which calls the Docker proxy.
**Fix:** Move all container ops behind a strategy-keyed `/strategies/{sid}/lifecycle`
abstraction (`restart`, `pause`, `resume`, `logs?lines=N`). Manager
translates `sid → container_name → docker proxy`. The browser/Telegram
never sees `nt-v3-s11-spot-bidir` or `docker_host`.
Effort: M   Impact: Removes 5 endpoints from the user-facing contract.

### [N-C2] Critical · Bridge contract · NUI · nui_bridge_actor.py + sdk/client.py
**Evidence:** `strategies/shared/nui_bridge_actor.py:1026-1156` (LISTEN
side) vs `nui/sdk/client.py:1091-1208`, `1503-1768`, `2161-2254`
(command-poll side).
```
nui_bridge_actor.py:1042-1044:
                cur.execute("LISTEN kill_switch")
                cur.execute("LISTEN force_exit")
...
nui_bridge_actor.py:1112-1143:
def _handle_pg_command(self, channel: str, payload: str) -> None:
    if channel == "kill_switch":
        for order in self.cache.orders_open():
            self._msgbus.publish(topic=f"commands.cancel.{order.strategy_id}", msg=order)
        self._pg_notify("KILL_SWITCH_ACK", ...)
    elif channel == "force_exit":
        self.log.warning(f"FORCE EXIT via PG NOTIFY: symbol={symbol} ...")
        self._pg_notify("FORCE_EXIT_ACK", {...})   # ← ACK ONLY, no close
```
**Issue:** The handover doc and `WS3_OPTION_E_PLAN.md §3` claim
`NUIBridgeActor` wraps PG LISTEN/NOTIFY as the "only external command
socket into NT". The contract is **broken**: the LISTEN branch for
`force_exit` only emits an ACK NOTIFY; it does not actually cancel
orders or close positions. The real force_exit consumer is the SDK
poller (`client.py:2161-2254` `_command_poll_loop` → `check_commands` →
SQLite `nui_commands` table). So there are **two parallel command
sockets** alive: (a) PG NOTIFY `kill_switch`/`force_exit` →
NUIBridgeActor (ack-only for force_exit, real for kill_switch),
(b) SQLite `nui_commands` → SDK `start_command_poller` → registered
callback. The manager's `force_exit` endpoint mirrors into (b) via
`_mirror_to_runtime_bus` (`manager.py:2638-2680`); only `kill_switch`
goes through (a).
**Wiring/Deploy impact:** Operator clicks "Force Exit" → manager writes
both the PG `commands` row AND the SQLite `nui_commands` row → strategy
polls SQLite (1s interval default) → SDK fires the callback registered
by `nui_pg_wiring.register_force_exit_callback`. The PG LISTEN path is
a no-op for force_exit despite all the wiring noise. Documentation lies.
**Fix:** Pick one. Either (a) make `NUIBridgeActor._handle_pg_command`
actually drive `_nui_client.close_*` and retire `start_command_poller`,
or (b) delete the LISTEN `force_exit` channel and update
`WS3_OPTION_E_PLAN.md` to match reality.
Effort: M   Impact: Cuts the command-flow story from 2 sockets to 1,
removes ~60 LoC of dead bridge handler + dead doc claims.

### [N-C3] Critical · Abstraction · NUI · queries.py
**Evidence:** `ops/telegram-relay/queries.py:547-575`, 1-19, 451-522.
```
547:def _load_strategy_yaml(strategy_id: str, config_dir: str = CONFIG_DIR) -> dict:
551:    import yaml as _yaml
556:    candidates = [direct] if direct.exists() else sorted(config_root.glob("*.yaml"))
560:            raw = _yaml.safe_load(f) or {}
```
plus the file header:
```
13:Data sources:
14:  Docker API   — container status, CPU, memory, logs, image info
15:                 (via DOCKER_HOST=tcp://docker-socket-proxy:2375 in V3)
16:  PostgreSQL   — every state read; DSN from POSTGRES_DSN_FILE (default)
```
**Issue:** The telegram-relay parses raw strategy YAMLs out of
`/app/configs/*.yaml` independently of the manager. This is the
**7th strategy-metadata source** in the platform (PG `strategies`, PG
`metadata`, manager SQLite `strategies`, manager SQLite `metadata`,
strategy-side `cfg`, NUI client `register()` POST, telegram-relay
yaml). Every operator question "what is the version of S11?" or
"what's the strategy_id of foo?" can answer differently depending on
which surface you ask. `strategy_capability_enabled` is duplicated:
`commands.py:231-249` reads SQLite `metadata`; `queries.py:451-472`
reads PG `metadata`. They can disagree.
**Wiring/Deploy impact:** When telegram-relay is deployed in a separate
container without the live `configs/` mount, its YAML fallback silently
returns `{}` and every per-strategy command falls back to defaults.
**Fix:** Single canonical read path: telegram-relay must call the
manager's `/api/v1/strategies/{sid}/metadata` (or PG `metadata` directly,
since manager itself is just a passthrough). Delete `_load_strategy_yaml`
and `_flatten_strategy_yaml_config` in `queries.py:525-585`. The manager
becomes the only YAML reader.
Effort: M   Impact: Removes ~120 LoC + a class of "which surface is
right" support questions.

### [N-C4] Critical · Monolith · NUI · manager.py
**Evidence:** `manager.py:1` line count = 5,327. **118 HTTP route
decorators** in a single file (verified via `grep -nE "@app\.(get|post|put|delete|patch)" | wc -l`).
Endpoint table — `/api/v1/admin/*` (29 routes — infra), `/strategies/{sid}/*`
(45 routes — business), `/risk/*`/`/account-state`/`/adapter-config`
(15 routes — business), `/reports/*` (5 routes — business), other
(24 routes).
**Issue:** Even after the NT-AUDIT-P2-002 extractions (auth, db, commands,
ui_assets, upnl_stream, pg_endpoints, pg_trades all imported at
`manager.py:107-194`), the residual file is a 5,327-LoC monolith. The
extracted helpers are real (Phase-0 seed claim "doesn't even reuse its
sibling helpers" is **false** — `try/except ImportError` blocks at
`manager.py:107, 113, 131, 137, 149, 165, 183` confirm imports). But
**all 118 routes** still live in `manager.py` itself. Three sample
handlers, each violating SRP:
  - `force_exit` (`L1460-1583`, 124 LoC): auth check + body parsing +
    HTTP 422/400/409/422 validation + symbol normalization fallback
    chain + audit-log write + PG `commands` insert + SQLite
    `nui_commands` insert + response shaping.
  - `pg_backup` (`L4546-4699`, 154 LoC): auth + DSN resolution (re-parses
    Docker secrets) + `urlparse` + subprocess `pg_dump` invocation +
    advisory-lock acquisition + tar-gz packing — does ~6 distinct
    concerns inline.
  - `list_containers` (`L4231-4300`, 70 LoC): auth + Docker daemon
    REST call + compose-project label filter + bounded-concurrency
    stats collection + JSON shape.
**Wiring/Deploy impact:** Single-file scale problem. The "what does the
manager do?" answer requires reading 5K LoC every time. Code review
diff-volume per change is amplified. Test surface is
`tests/test_j_public_endpoints_smoke.py` — covers only public endpoints.
**Fix:** Split routes into `nui/manager/routes/*.py` modules:
`routes/strategies.py`, `routes/trades.py`, `routes/admin_docker.py`,
`routes/admin_pg.py`, `routes/risk.py`, `routes/reports.py`. Each
mounted under a single `APIRouter`. Force the manager.py top-level
to ≤300 LoC of wiring only.
Effort: L   Impact: 5,327 LoC → ~300 LoC + 8 route files of ~400 LoC each.

---

## HIGH

### [N-H1] High · Abstraction · NUI · manager.py
**Evidence:** `manager.py:91-100`.
```
91:def _normalize_operator_retry_symbol(value: str) -> str:
92:    """Normalize failed-entry instrument IDs to strategy logical symbols."""
93:    try:
94:        from strategies.shared.symbol_normalization import normalize_logical_symbol
95:    except ImportError:
96:        try:
97:            from strategy_actor.shared.symbol_normalization import normalize_logical_symbol
98:        except ImportError:
99:            normalize_logical_symbol = _fallback_normalize_logical_symbol
100:    return normalize_logical_symbol(value)
```
Runtime verification inside `nt-v3-manager`:
```
$ docker exec nt-v3-manager python -c "from strategies.shared.symbol_normalization import normalize_logical_symbol"
ModuleNotFoundError: No module named 'strategies'
$ docker exec nt-v3-manager python -c "from strategy_actor.shared.symbol_normalization import normalize_logical_symbol"
ModuleNotFoundError: No module named 'strategy_actor'
```
**Issue:** The manager imports a strategy-side symbol normalizer via a
2-tier `try/except` and **both branches fail at runtime in production**
because neither `strategies/` nor `strategy_actor/` is on the manager
container's PYTHONPATH. The fallback `_fallback_normalize_logical_symbol`
(`L60-88`) is what actually runs. The fallback is a hand-maintained
copy that drifts from the canonical strategy module — verified by
`grep` showing the strategy mapping at
`Nautilus_Strategies/strategies/shared/symbol_normalization.py` is the
source of truth, but the fallback only covers 11 special cases hardcoded
in `manager.py`. (Phase-0 seed described 3 tiers; actual code has 2.
Either way, the production result is the same: fallback wins.)
**Wiring/Deploy impact:** Any new `1000FOO` futures symbol added to the
strategy normalizer is silently NOT applied in the manager (e.g.
failed-entry retry UI, NUI logs). The user sees inconsistent symbols
across views.
**Fix:** Bake the canonical normalizer into a shared package shipped to
BOTH containers (e.g. `nui/sdk/symbol_normalization.py` imported by
both manager and SDK), or just delete the strategy import attempt and
move the canonical implementation into manager+SDK. Update the
strategy side to import from there.
Effort: S   Impact: One source of truth; removes ~20 LoC dead try/except.

### [N-H2] High · Drift · NUI · docs vs runtime ports
**Evidence:**
- Runtime canonical port `8095`: `Dockerfile:63,68,73`,
  `docker-compose.yml:247,257,272`, `manager.py:714,5325`,
  `docker-compose.dev.yml:38,44,51`.
- Scripts already fixed (DP-23): `scripts/pg-backup.sh:51` =
  `${NUI_PORT:-8095}`, `scripts/rotate_nui_password.sh:30` =
  `${NT_V3_MANAGER_PORT:-8095}`.
- Stale doc references to `8096`:
  - `docs/SESSION_AND_PASSWORD.md:54`
  - `docs/USER_GUIDE.md:302,323` (note: USER_GUIDE legitimately says
    NT_V3_DEV_PORT defaults to 8096, but other lines mix in
    8095/8096 in confusing ways)
  - `docs/STRATEGY_DEPLOYMENT.md:515`
  - `docs/sys_docs/NUI_INTEGRATION_MAP.md:13` (says `8096` while
    README and code agree `8095`)
  - `docs/sys_docs/DOCKER_COMMANDS.md:233`
  - `docs/sys_docs/_audit/L-6-frontend-deep.md:4,15,17`
  - `docs/sys_docs/NUI_REVIEW_2026-05-09.md:1`
- `tests/test_j_public_endpoints_smoke.py:20` reads `NT_V3_DEV_PORT`
  defaulting to `8096` — correct (this is the dev-compose host port).
- `manager.py:4614`: `BACKUP_ADVISORY_KEY = 8096_8096` — not a port,
  just a numeric advisory-lock key that happens to repeat `8096`.
  Cosmetically confusing.
**Issue:** Production listens on `8095`. The dev-compose host-port
default is `8096` (per `docker-compose.dev.yml:38`). Several `docs/`
documents still describe the production port as `8096`. New operators
following these docs hit the wrong port.
**Wiring/Deploy impact:** First-time operator runs `curl
http://localhost:8096/api/v1/token/login` (from `SESSION_AND_PASSWORD.md`)
against a production deploy → connection refused → wastes time.
**Fix:** Sweep `docs/` for `8096` and replace with `8095` everywhere
except the two `NT_V3_DEV_PORT` references (legitimate dev-compose
host-port default). Add a banner to `NUI_INTEGRATION_MAP.md`.
Effort: S   Impact: Removes ~6 doc drift sites.

### [N-H3] High · Abstraction · NUI · ui_assets.py
**Evidence:** `nui/manager/ui_assets.py` 6,727 LoC. Function breakdown:
- `_v3_cache_bust` L14-24
- `_get_dashboard_html` L27-29 (dispatch shim)
- `_get_dashboard_html_v3` L32-429 (398 LoC — V3 HTML shell that
  references external `/static/v3/components/*.js`).
- `_get_dashboard_html_v2` L430-6727 (**6,297 LoC** — one r-string
  containing inlined CSS + inlined JSX + Babel + React refs).
Routing: `manager.py:2852-2857` keeps the `/v2` endpoint live;
`_get_dashboard_html()` (production root `/`) returns V3 only.
Dockerfile stage 1 builds V3 JSX → `static/v3/dist/*.js` and overlays
into the image, then stage 2 still copies `ui_assets.py` (`Dockerfile:46`).
**Issue:** V2 is documented as a "rollback" path but it's a 6.3K LoC
liability that nobody is maintaining (CSS variables for themes that
the V3 shell doesn't even use, copy-pasted React component code,
inlined Babel-standalone runtime references). It's been kept because
nobody bit the bullet to delete it. V3 itself is properly extracted
(JSX in `static/v3/components/`, built bundles in `static/v3/dist/`).
**Wiring/Deploy impact:** Any developer pulling up `ui_assets.py` to
make a one-line fix has to scroll past 6K LoC of dead V2. Image build
time wastes seconds re-copying the file.
**Fix:** Delete `_get_dashboard_html_v2`, remove `/v2` route at
`manager.py:2852`. Add a CHANGELOG entry referencing the git SHA for
anyone who needs the V2 shell back.
Effort: S   Impact: 6,727 LoC → ~430 LoC (94% reduction).

### [N-H4] High · Abstraction · NUI · telegram-relay container surface
**Evidence:** `ops/telegram-relay/bot_handler.py:18,287-305,649-650,
775,897-930,1007-1019,1094-1108,1561-1693,1720-1913`.
The file header states the design intent:
```
4:Institutional-grade UX redesign:
5:  - Business-level display names (not container names)
```
…and the same file then ships:
```
286:            if cmd == "/restart":
291:                await self._cmd_docker_action(chat_id, "restart", target)
299:                await self._cmd_docker_action(chat_id, "stop", target)
305:                await self._cmd_docker_action(chat_id, "start", target)
649:            "/stop <name> — Stop a container\n"
650:            "/startc <name> — Start a stopped container\n"
775:        lines.append("\n<i>Use /details &lt;name&gt; for drill-down · /expert for containers</i>")
1007:    async def _cmd_logs(self, chat_id: str, n: int) -> None:
1019:                None, _q.get_container_logs, c["id"], n
1094:        containers = await loop.run_in_executor(None, _get_containers)
1102:            img = await loop.run_in_executor(None, _q.get_container_image, c["id"])
```
**Issue:** Despite the header claiming "business-level display names",
the bot has user-facing commands `/restart`, `/stop`, `/startc`, `/logs`,
`/expert`, `/diagnose` that take **container names** as arguments. The
"display names" are decoration; the operator still has to type `nt-v3-s11-spot-bidir`
to restart S11. The auto-remediation module
(`ops/telegram-relay/auto_remediation.py:51-57`) has a hardcoded
`_INFRA_BLACKLIST` containing `nautilus-postgres`, `nautilus-redis`,
`docker-socket-proxy` — Telegram operators are expected to know these
names.
**Wiring/Deploy impact:** Rename a container (e.g. `nt-v3-s11`
→ `nt-v3-s11-spot`) and every operator runbook breaks. Rebuild the
strategy under a new compose project name and the Telegram bot loses
all container-targeted commands.
**Fix:** Replace `/restart <container-name>` with `/restart <strategy-alias>`.
StrategyNameResolver should map `s11` → container; operator never types
`nt-v3-s11`. Same for `/logs`, `/expert`, `/stop`. Then
auto-remediation hardcoded blacklist becomes a config-driven
**capability** rather than a literal container name list.
Effort: M   Impact: Telegram surface drops from container-aware to
strategy-aware.

### [N-H5] High · Auth · NUI · auth.py
**Evidence:** `nui/manager/auth.py:77-93`.
```
77:# ── Login rate limiter — max 5 attempts per IP per 5 minutes ─────────────────
78:_login_attempts: dict[str, list[float]] = defaultdict(list)
79:_LOGIN_WINDOW = 300
80:_LOGIN_MAX_ATTEMPTS = 5
82:def _check_login_rate_limit(ip: str) -> None:
```
plus `manager.py:758-817`, JWT signing (`auth.py:127-161`) is custom
HMAC-SHA256 over a `header.body.sig` string — no external JWT library.
**Issue:** Rate limiter is **in-process Python dict**; one container
restart wipes the limit table — an attacker can side-step by causing a
manager restart (which is itself a one-click admin endpoint at
`manager.py:4448-4462`, requires only auth). Also: the limit is keyed
on `ip` which is read from `request.client.host` — behind any L7 proxy
without `X-Forwarded-For` parsing, all logins look like they come from
the proxy IP and one IP DOSes the dashboard. JWT verification at
`L145-161` does the right thing (`hmac.compare_digest`), but the
ephemeral-secret fallback (`L38-44`) means restarting the manager
invalidates every session — operationally annoying and indicates the
production deploy MUST mount `NAUTILUS_UI_SECRET_FILE`. There is no
hard check that prevents the manager from starting up without a
persistent secret.
**Wiring/Deploy impact:** A rotating-restart in CI silently invalidates
all live tokens (cosmetic for ops, but also defeats the rate limit).
The CSRF cookie (`L171-188`) is double-submit, which is fine.
**Fix:** Persist rate-limiter state in Redis (already running for JTI
revocation — `manager.py:206-214,652-666`). Fail the manager startup
loudly if `NAUTILUS_UI_SECRET_FILE` is unset in production
(detect via `NAUTILUS_UI_HTTPS=true` proxy). Trust-proxy header.
Effort: M   Impact: Restart-resilient rate limit + session continuity.

---

## MEDIUM

### [N-M1] Medium · Abstraction · NUI · vendored JS in manager image
**Evidence:** `nui/manager/static/vendor/` contains:
- `babel.min.js` 3,137,752 bytes
- `react.development.js` 109,931 bytes
- `react-dom.development.js` 1,080,227 bytes
Dockerfile stage 1 (`nui/manager/Dockerfile:6-13`) installs npm deps
and runs `npm run build` to produce `static/v3/dist/*.js`. So the
production V3 path does NOT need babel-standalone or react.development
— it uses pre-compiled bundles.
**Issue:** ~4.3 MB of vendored JS shipped with every manager image
for a fallback that's only used when stage-1 hasn't built. With stage-1
running on every `docker build`, the only consumer of vendor/ is the
**V2 rollback** (`_get_dashboard_html_v2`) which also hauls in
`babel.min.js` for in-browser JSX compilation.
**Wiring/Deploy impact:** Image size + initial-page-load. The
`react.development.js` (not `production.min.js`) variant leaks the
unminified React error messages to operators.
**Fix:** Delete `static/vendor/` once V2 is removed (see [N-H3]).
Effort: S   Impact: -4.3MB image size + clean static-files layout.

### [N-M2] Medium · Abstraction · NUI · admin endpoints surface PG internals
**Evidence:** `manager.py:4516-4544,4546-4699,4702-4730,5121-5152,5153-5213`.
```
4516:@app.post("/api/v1/admin/pg/vacuum")
4517:def pg_vacuum(_=Depends(_require_authed), _csrf=Depends(require_csrf_token)):
4525:    tables = ["live_trades", "order_events", "fills"]
...
5121:@app.get("/api/v1/admin/system-stats")
5153:@app.get("/api/v1/admin/db-stats")
```
**Issue:** The UI surfaces PG VACUUM (operator picks "vacuum which
table?" — no, it's hardcoded to 3 — but the verb is exposed),
PG migrate (`/admin/pg/migrate` re-runs SQL init files), table-level
db-stats, container CPU/RAM, SSE client registry (`/admin/sse_clients`),
PG subscriber states (`/admin/pg_subscribers`). These are all PG /
service internals leaking into the user surface. The user shouldn't
have to know what VACUUM is.
**Wiring/Deploy impact:** Operator with valid web_ui creds can trigger
a 30-min `pg_dump` (`manager.py:4546-4699`) at will — there is one
advisory lock (key `8096_8096`) but no cool-down. Cron-based backups
race with operator-triggered ones.
**Fix:** Move VACUUM and migrate behind a single "maintenance" verb
or out of the user-facing API entirely (run from a sidecar cron, never
expose to the web). Keep `pg_backup` but with explicit ops-only RBAC.
Effort: M   Impact: ~6 admin endpoints retire from the user-facing
contract.

### [N-M3] Medium · Bridge contract · NUI · _strategy_capability_enabled duplication
**Evidence:** Two implementations, **same name**, **different stores**:
- `nui/manager/commands.py:231-249`: reads NUI SQLite `metadata` table.
- `ops/telegram-relay/queries.py:451-472`: reads PG `metadata` table.
```
commands.py:240-243:
            row = db.execute(
                "SELECT value FROM metadata WHERE strategy_id=? AND key=?",
                (strategy_id, cap_key),
            ).fetchone()
queries.py:461-463:
                cur.execute(
                    "SELECT value FROM metadata WHERE strategy_id=%s AND key=%s",
                    (sid, key),
                )
```
**Issue:** Two backing stores for the same capability check. The SDK
side writes capability flags via `client.py:1357` `set_metadata` which
goes to PG (verified in `pg_endpoints.py`). The manager's
`commands.py:_strategy_capability_enabled` reads SQLite — wrong store.
If the SDK has never written via the SQLite path, the manager's gate
fails closed (`L244: return False`) for every capability.
**Wiring/Deploy impact:** The dashboard's "Force Exit" button is gated
by `cap_force_exit_all` — that gate reads SQLite via
`commands.py:231-249`. Telegram's same check reads PG. They can disagree;
the dashboard could refuse force_exit while Telegram allows it.
**Fix:** Single PG-backed implementation, callable from both manager
and telegram-relay. Delete the SQLite one.
Effort: S   Impact: Capability checks become deterministic across surfaces.

### [N-M4] Medium · Static UI · NUI · cache-bust uses MD5(mtime)
**Evidence:** `ui_assets.py:14-24`.
```
14:def _v3_cache_bust() -> str:
17:    h = hashlib.md5()
18:    for root, _, files in _os.walk(static_dir):
19:        for fname in sorted(files):
20:            try:
21:                h.update(str(_os.path.getmtime(_os.path.join(root, fname))).encode())
```
**Issue:** Cache-bust key is an MD5 of file mtimes. If two files
are modified within the same FS-mtime resolution window (common when
build-stage `COPY` sets identical timestamps), the bust hash stays
identical and operators see a stale JS bundle. Also the function walks
the **entire** `static/v3/` tree including `node_modules/` (54 dirs)
on every dashboard render — `manager.py:2844-2849` calls it
unconditionally. This is a ~10ms perf hit per `/` GET.
**Wiring/Deploy impact:** Page-load wastes CPU on dir-walks; cache
invalidation can miss simultaneous updates.
**Fix:** Compute once at startup OR base the bust on the file content
hash of `dist/*.js`. Exclude `node_modules/` (shouldn't be in the
image anyway).
Effort: S   Impact: Faster dashboard; correct invalidation.

### [N-M5] Medium · Auth · NUI · sysinfo leaks psutil internals
**Evidence:** `manager.py:2354-2362`.
```
2354:@app.get("/api/v1/sysinfo")
2355:def sysinfo(_=Depends(_require_authed)):
2356:    try:
2357:        import psutil
2358:        return {"cpu_pct": psutil.cpu_percent(interval=0.1), "ram_pct": psutil.virtual_memory().percent}
2359:    except ImportError:
2360:        return {"cpu_pct": None, "ram_pct": None, "note": "install psutil"}
```
**Issue:** Note `"install psutil"` echoes back to the user as if they
should install it on the host. The endpoint name `sysinfo` implies host
info, but psutil inside a container reports **container** CPU/RAM (or
host's, depending on cgroup configuration). Either way, this is infra
leaking into the user-facing API.
**Wiring/Deploy impact:** Operator can't tell which level the numbers
describe. The "install psutil" note is misleading; manager Dockerfile
already installs it (verified at `Dockerfile:34-42`).
**Fix:** Either delete (covered by `/admin/system-stats` already) or
rename to `/admin/manager/process-stats` and document the cgroup
semantics.
Effort: S   Impact: Removes a confusing endpoint or clarifies its scope.

### [N-M6] Medium · Static UI · NUI · CORS allow_origins default
**Evidence:** `manager.py:711-717`.
```
711:app.add_middleware(
712:    CORSMiddleware,
714:    allow_origins=os.environ.get("NAUTILUS_UI_CORS_ORIGINS", "http://localhost:8095").split(","),
715:    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
716:    allow_headers=["Authorization", "Content-Type", _CSRF_HEADER],
```
**Issue:** Default origin `http://localhost:8095` is the **manager's own
port**. Browser-to-same-origin requests don't trigger CORS, so this
default is effectively "no other origins allowed" — sensible. But the
env-var split-on-comma is fragile (`NAUTILUS_UI_CORS_ORIGINS="https://a.com, https://b.com"`
yields `["https://a.com", " https://b.com"]` — the second has a leading
space and won't match). No `.strip()` on entries.
**Wiring/Deploy impact:** Operator who configures a remote allowlist
gets a silent broken CORS for some entries depending on whitespace.
**Fix:** Strip each origin: `[o.strip() for o in os.environ.get(...).split(",") if o.strip()]`.
Effort: S   Impact: Removes a class of "why is CORS still failing" bugs.

---

## LOW

### [N-L1] Low · Drift · NUI · BACKUP_ADVISORY_KEY 8096_8096
**Evidence:** `manager.py:4614`.
```
BACKUP_ADVISORY_KEY = 8096_8096
```
**Issue:** This is a numeric advisory-lock key (PG `pg_try_advisory_lock`)
that uses `8096` as its repeating digit. Cosmetically misleading; an
auditor grepping for `8096` (port drift) hits this and has to discount.
**Fix:** Rename or change the literal (e.g. `0xBACE_BACE`).
Effort: S   Impact: Audit grep noise.

### [N-L2] Low · Static UI · NUI · v3_app.jsx + v3_ext.jsx single-bundle
**Evidence:** `static/v3/components/v3_app.jsx` = 2,782 LoC,
`v3_ext.jsx` = 1,339 LoC; one combined bundle each (`dist/v3_app.js`,
`dist/v3_ext.js`). No code-splitting.
**Issue:** Every page-load downloads the entire 4,119 LoC component
tree even when the operator only wants the Trades tab. Browser cache
mitigates after first load, but the cache-bust strategy (see [N-M4])
forces a full re-download on every backend rebuild.
**Wiring/Deploy impact:** First-paint slower than necessary; CI build
re-bundles everything per change.
**Fix:** Vite or esbuild with route-based code-splitting. Tab-per-bundle.
Effort: L   Impact: Faster first-paint; smaller deltas per change.

### [N-L3] Low · Bridge contract · NUI · doc claim about CachePostgresDatabase
**Evidence:** Memory note in `feedback_*` files and
`WS3_OPTION_E_PLAN.md` claim NUIBridgeActor is the only external
command socket. Plan §3 has been **stale-amended**. The actual
production path (per [N-C2]) uses both SDK SQLite polling AND PG
LISTEN, with force_exit handled exclusively by the SQLite path.
**Issue:** The docs don't match the code; finding [N-C2] tells the
real story, this is just the doc-side echo.
**Fix:** Doc-only — update `WS3_OPTION_E_PLAN.md §3` after deciding
on the [N-C2] resolution.
Effort: S   Impact: Removes audit-team confusion.

### [N-L4] Low · Abstraction · NUI · 9 strategy-side imports of /admin
**Evidence:** `static/v3/components/v3_ext.jsx` — search for any call
that hits `/api/v1/admin/containers` etc. The UI's "Health" tab is
hardwired to the container list shape.
**Issue:** Same root cause as [N-C1]; mentioned separately because the
frontend layer also has Docker concepts baked in (`v3_ext.jsx`
"container" string occurrences).
**Fix:** Once [N-C1] lands, update the JSX to consume the new
`/strategies/{sid}/lifecycle` API and drop the Health-page container
column.
Effort: M (follow-up of [N-C1])

---

## Severity counts

| Severity | Count |
|----------|-------|
| Critical | 4 |
| High     | 5 |
| Medium   | 6 |
| Low      | 4 |
| **Total** | **19** |

## Top 5 headlines

1. **[N-C1]** 9 `/api/v1/admin/container*` endpoints + `docker_host`/
   `compose_project` in JSON: dashboard is a Docker REST passthrough.
2. **[N-C2]** Two parallel command sockets (PG LISTEN + SDK SQLite
   poll) but `force_exit` over PG LISTEN is an ACK-only no-op — the
   "only external command socket" docs lie.
3. **[N-C3]** 7 strategy-metadata sources; telegram-relay re-parses
   YAMLs independently via `queries.py:547-575`; `_strategy_capability_enabled`
   is duplicated across SQLite + PG with no coordination.
4. **[N-C4]** `manager.py` is still 5,327 LoC / 118 routes after Phase-0
   extractions; sibling helpers ARE used, but no route file ever got
   split out.
5. **[N-H1]** `_normalize_operator_retry_symbol`'s 2-tier strategy import
   fails both branches in production; the inline fallback drifts from
   the canonical strategy module.

## 3 biggest simplification proposals

1. **Retire all `/admin/container*` from the user-facing API.** Replace
   with `/strategies/{sid}/lifecycle` (`restart`, `logs`, `pause`,
   `resume`). Manager owns the `sid → container name` translation;
   browser/Telegram never see Docker. Telegram's `/restart`, `/logs`,
   `/expert`, `/diagnose` take strategy aliases only. Removes 9 routes,
   ~600 LoC, and removes `docker_host`/`compose_project` from response
   bodies. Resolves [N-C1] + [N-H4] + [N-L4].
2. **Delete the V2 dashboard, the vendor/ JS dump, and the PG LISTEN
   `force_exit` handler.** Three independent dead-code removals worth
   ~6,400 LoC + 4.3MB image bloat. V3 SPA is the only UI; SDK poller
   is the only command sink. Resolves [N-H3] + [N-M1] + [N-C2] (pick
   the "remove LISTEN" option) + [N-L3].
3. **One canonical strategy-metadata source.** Telegram-relay must call
   the manager (or read PG directly via the same library), never the
   YAML files. Both `_strategy_capability_enabled` implementations
   collapse to one, reading PG `metadata`. Removes ~120 LoC of YAML
   parsing in queries.py plus the SQLite path in commands.py. Resolves
   [N-C3] + [N-M3] + makes [N-H1] easier (single shared package).

The user's thesis holds. Infra is leaking into the user-facing surface
at three layers (Docker → dashboard, PG schema → admin endpoints,
service internals → JSON shape), and the leaks compound because each
surface has its own copy of the strategy-metadata catalogue.
