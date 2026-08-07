# NUI Manual Recovery Controls Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add allowlisted Manual Recovery controls to the NUI Health page so an authenticated operator can run safe PG, Redis, data-updater, strategy restart, and fleet recovery actions after a crash or automation failure.

**Architecture:** Add a small backend recovery operations module with a fixed action registry, bounded in-memory operation status, a Redis DB 0 external mutating-operation lease, stale-only startup-slot helpers, Docker lifecycle helpers, and PG freshness checks. Add admin routes under `/api/v1/admin/recovery/*`, NTBus client methods, and a compact Health-page recovery panel matching the existing NUI layout.

**Tech Stack:** FastAPI, Python stdlib threading, redis-py already loaded by manager, Docker socket proxy lifecycle API, PostgreSQL manager pool, React classic JSX compiled by Babel, pytest source/behavior tests.

---

## Startup Classification

- `gate_mode`: standard
- `project_type`: live trading web-ops UI/API
- `risk_level`: high
- `repo_state`: dirty existing NT-V3 workspace; do not revert unrelated user changes
- `selected_workflow`: evidence-based plan -> adversarial plan audits -> TDD -> implementation -> frontend build -> UI verification -> deployment
- `implementation_allowed`: yes, user explicitly requested planning, audits, sequential execution, and deployment

Live-system boundary:

- `current_supported_cadence`: existing data-updater handles scheduled 5m, 1h, 6h, 1d, funding jobs.
- `consumer_required_cadence`: strategies require fresh PG marketdata and serialized restarts to avoid Binance rate-limit pressure.
- `canonical_data_source`: PG marketdata tables and Redis DB 0 `fleet:startup:slot`.
- `known_boundary_gaps`: the dashboard cannot Docker-exec into containers because the main socket proxy has `EXEC=0`; direct one-shot `fetch_data.py` from NUI is intentionally not available. Restarting the data-updater triggers only its existing startup catch-up path and does not directly run 5m/1h backfills.

## Evidence From Current Codebase

### Existing Admin Auth / CSRF Pattern

`nui/manager/routers/admin.py` defines the admin router and auth wrapper:

```python
router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    from nui.manager.manager import _require_authed as _impl
    return _impl(credentials=credentials, session_token=session_token)
```

Existing state-changing admin endpoints use both `_require_authed_local` and `require_csrf_token`:

```python
@router.post("/container/{name}/restart")
def restart_container(
    name: Annotated[str, FPath(pattern=r"^[A-Za-z0-9_.\\-]{1,128}$")],
    _=Depends(_require_authed_local),
    _csrf=Depends(require_csrf_token),
):
    ...
```

New recovery POST endpoints must follow this exact pattern.

### Existing Docker Lifecycle Surface

`nui/manager/docker_helpers.py` already supports POST bodies/headers but routes through `docker-socket-proxy`:

```python
def _docker_request(
    method: str,
    path: str,
    timeout: int = 5,
    body: bytes | None = None,
    headers: dict | None = None,
) -> tuple[int, bytes]:
    url = f"http://{_DOCKER_HOST}{path}"
```

`docker-compose.yml` deliberately allows lifecycle operations but forbids shell exec:

```yaml
POST:       1        # required for restart/start/stop endpoints
EXEC:       0        # NO shell execution
ALLOW_RESTARTS: 1
ALLOW_START:    1
ALLOW_STOP:     1
```

`tests/test_b4_docker_socket_proxy.py` makes `EXEC=0` non-negotiable:

```python
must_be_zero = (
    "EXEC:       0",       # NON-NEGOTIABLE — no shell exec via proxy
    "BUILD:      0",
    "COMMIT:     0",
    "NETWORKS:   0",
    "VOLUMES:    0",
    "IMAGES:     0",
    "SWARM:      0",
)
```

Therefore, this implementation must not add generic command execution or Docker exec from NUI.

### Existing Fleet Discovery / Restart Semantics

`scripts/fleet-restart.sh` discovers strategy containers by `nautilus.monitor=true`, excludes infra, and restarts sequentially:

```bash
docker ps -a --filter "label=nautilus.monitor=true" --format '{{.Names}}' \
  | grep -E '^nt-v3-' \
  | grep -vE '^nt-v3-(postgres|manager|health-monitor|binance-data-updater|docker-socket-proxy|redis|backup-scheduler|telegram-relay)$' \
  | sort
```

The NUI recovery backend should mirror this discovery through Docker API labels instead of accepting arbitrary container names.

### Existing Redis Startup Slot

`runner/wait_fleet_slot.py` owns the startup throttle key:

```python
_LOCK_KEY = "fleet:startup:slot"
```

It uses Redis DB 0 and fail-open startup semantics. NUI recovery may inspect and delete only this fixed key.

### Existing Data-Updater Catch-Up

The data-updater startup loop already performs low-cadence catch-up:

```bash
_run_optional "Startup catch-up: 6h futures candles" scripts/fetch_data.py candles --venue binance -t 6h --all --catchup
_run_optional "Startup catch-up: 1d futures candles" scripts/fetch_data.py candles --venue binance -t 1d --all --days 365 --catchup
_run_optional "Startup catch-up: funding rates"      scripts/fetch_data.py funding --venue binance --all
```

Because Docker exec is forbidden, the NUI updater button will restart `nt-v3-binance-data-updater` to trigger this existing startup catch-up. It must be labeled clearly as `Restart updater: startup catch-up`, with copy stating that startup catch-up covers 6h, 1d, and funding only.

### Existing Health Page / NTBus Locations

Health page:

```jsx
function HealthPage({onAction}){
  ...
  <button className="ibtn" onClick={()=>onAction({title:"Reconcile all strategies", ...})}>Reconcile all</button>
  ...
  <div className="sect">Docker containers · {NTStore.containers.length}</div>
```

Action dispatcher:

```jsx
if (title === "restart container" && (action._container || scope)) {
  const name = action._container || scope.trim();
  return NTBus.restartContainer(name);
}
```

NTBus client methods:

```javascript
restartContainer: function (name) {
  return apiFetch("/api/v1/admin/container/" + encodeURIComponent(name) + "/restart",
                  {method: "POST"})
    .then(function () { _toast("Container restart", name + " restarted", "info"); fetchAllData(); });
},
```

New NUI controls should use these patterns, not introduce a separate command channel.

## Design Decisions

1. **No generic command runner.**
   - Only server-side enum action IDs are accepted.
   - No raw shell text, no browser-supplied command arrays, no Docker exec.

2. **Use backend-native Redis and PG checks.**
   - Redis: connect to Redis DB 0 using the existing manager `redis` dependency and inspect/delete only `fleet:startup:slot`.
   - PG: use `_pg_marketdata_conn` / `_pg_conn` with parameterized or static SQL.

3. **Use Docker lifecycle API only.**
   - Strategy restart actions use `/containers/{name}/restart`, `/stop`, `/start`, and `/json`.
   - Discovery uses `/containers/json?all=1` and labels.

4. **Async operation runner.**
   - Mutating operations start in a background thread and return `{op_id, status}`.
   - UI polls `/api/v1/admin/recovery/ops/{op_id}` for status/log.
   - Read-only checks may complete quickly but still use the same status shape.

5. **Concurrency gate.**
   - Only one mutating recovery operation runs at a time.
   - A concurrent mutating POST returns HTTP 409 with current operation ID.
   - Read-only `pg_freshness` and `redis_startup_slot_status` are allowed anytime.

6. **Clear operator labels.**
   - `Restart updater: startup catch-up` explains the true behavior.
   - `Clean restart` means clear the Redis startup slot only if it is stale, restart, and wait for health.
   - `Direct restart` in the recovery panel still goes through backend strategy-target validation, not the generic container restart endpoint.

7. **Dedicated recovery authorization.**
   - Current NUI tokens carry `sub=admin` and no role model.
   - Add `require_recovery_admin(payload)` as a separate server-side enforcement point.
   - Default allowed subjects: `admin`.
   - Optional env override: `NUI_RECOVERY_ADMINS=admin,ops_lead`.

8. **Sanitized operation status only.**
   - Operation logs must not include raw Docker inspect bodies, env vars, mounts, networks, host paths, or raw Redis values.
   - Redis slot status returns `{exists, ttl, stale, key}` only.

9. **Explicit health semantics.**
   - If Docker inspect has `.State.Health.Status`, require `healthy`.
   - If health is `starting`, wait until timeout and return `starting_timeout`.
   - If health is `unhealthy`, return `unhealthy`.
   - If container exits, return `exited`.
   - If no healthcheck exists, return `missing_healthcheck` for strategy recovery actions.

10. **External mutating-operation lease.**
    - Use Redis DB 0 key `nui:recovery:mutating_lease`.
    - Mutating operations acquire `SET key op_id NX EX 1800`.
    - Long operations renew the lease during waits.
    - Release in `finally` only if owned by the current op.
    - A manager restart while an operation is in progress leaves the lease in Redis; future mutating actions return 409 until expiry or explicit stale recovery logic.

## Files To Modify Or Create

- Create `nui/manager/recovery_ops.py`
  - Fixed action registry.
  - Operation store.
  - Redis DB 0 startup-slot check/clear.
  - Docker strategy discovery and lifecycle helpers.
  - PG marketdata freshness helper.

- Modify `nui/manager/routers/admin.py`
  - Add routes:
    - `GET /api/v1/admin/recovery/actions`
    - `POST /api/v1/admin/recovery/actions/{action_id}`
    - `GET /api/v1/admin/recovery/ops/{op_id}`

- Modify `nui/manager/static/v3/data/nt_data.js`
  - Add `NTStore.recovery`.
  - Add `NTBus.listRecoveryActions`, `NTBus.runRecoveryAction`, `NTBus.getRecoveryOp`, `NTBus.pollRecoveryOp`.

- Modify `nui/manager/static/v3/components/v3_app.jsx`
  - Add Health page Manual Recovery section.
  - Add per-strategy recovery table/buttons.
  - Add action dispatcher branches for recovery actions.

- Modify generated `nui/manager/static/v3/dist/v3_app.js`
  - Produced by `npm run build` from `static/v3`.

- Add `tests/test_nui_recovery_ops.py`
  - Backend behavior/security tests.

- Add `tests/test_nui_recovery_ui_static.py`
  - Source-level UI wiring tests.

- Update this ticket file after each task.

## Chunk 1: Backend Contract And Tests

### Task 1: Write Failing Backend Tests

**Files:**
- Create: `tests/test_nui_recovery_ops.py`
- Expected future implementation: `nui/manager/recovery_ops.py`
- Expected future routes: `nui/manager/routers/admin.py`

- [x] **Step 1: Add tests for allowlisted actions**

```python
def test_recovery_action_registry_is_allowlisted():
    from nui.manager.recovery_ops import ACTIONS

    assert "fleet_quiet_restart" in ACTIONS
    assert "strategy_clean_restart" in ACTIONS
    assert "redis_startup_slot_clear" in ACTIONS
    assert "shell" not in ACTIONS
    assert "exec" not in ACTIONS
```

- [x] **Step 2: Add tests for Redis startup slot limited to fixed key**

```python
def test_redis_clear_only_uses_fleet_startup_slot(monkeypatch):
    from nui.manager import recovery_ops

    calls = []
    class FakeRedis:
        def delete(self, key):
            calls.append(("delete", key))
            return 1
    monkeypatch.setattr(recovery_ops, "_redis_db0", lambda: FakeRedis())

    result = recovery_ops.clear_startup_slot()

    assert result["deleted"] == 1
    assert calls == [("delete", "fleet:startup:slot")]
```

Replace this initial guard during implementation with stale-only behavior:

```python
def test_clear_stale_slot_refuses_active_slot(monkeypatch):
    from nui.manager import recovery_ops

    class FakeRedis:
        def exists(self, key): return 1
        def ttl(self, key): return 120
        def delete(self, key): raise AssertionError("must not delete active slot")
    monkeypatch.setattr(recovery_ops, "_redis_db0", lambda: FakeRedis())

    result = recovery_ops.clear_stale_startup_slot()

    assert result["deleted"] == 0
    assert result["stale"] is False
```

- [x] **Step 3: Add tests for strategy container validation**

```python
def test_strategy_action_rejects_non_strategy_container(monkeypatch):
    from nui.manager import recovery_ops

    monkeypatch.setattr(recovery_ops, "discover_strategy_containers", lambda: ["nt-v3-s3-machete-v8b"])

    with pytest.raises(ValueError, match="not a strategy container"):
        recovery_ops.validate_strategy_container("nt-v3-manager")
```

- [x] **Step 4: Add tests for clean restart sequence**

```python
def test_strategy_clean_restart_clears_stale_slot_before_restart(monkeypatch):
    from nui.manager import recovery_ops

    events = []
    monkeypatch.setattr(recovery_ops, "validate_strategy_container", lambda name: name)
    monkeypatch.setattr(recovery_ops, "clear_stale_startup_slot", lambda: events.append("clear-stale-slot") or {"deleted": 1, "stale": True})
    monkeypatch.setattr(recovery_ops, "docker_restart", lambda name: events.append(("restart", name)))
    monkeypatch.setattr(recovery_ops, "wait_container_healthy", lambda name, timeout_s=900: events.append(("wait", name)) or "healthy")

    recovery_ops.run_strategy_clean_restart("nt-v3-s3-machete-v8b")

    assert events == ["clear-stale-slot", ("restart", "nt-v3-s3-machete-v8b"), ("wait", "nt-v3-s3-machete-v8b")]
```

- [x] **Step 5: Add tests for external mutating lease**

```python
def test_mutating_operation_busy_when_redis_lease_exists(monkeypatch):
    from nui.manager import recovery_ops

    class FakeRedis:
        def set(self, key, value, nx=False, ex=None): return False
        def get(self, key): return "existing-op"
    monkeypatch.setattr(recovery_ops, "_redis_db0", lambda: FakeRedis())

    with pytest.raises(recovery_ops.RecoveryBusy) as exc:
        recovery_ops.acquire_mutating_lease("new-op")

    assert exc.value.current_op_id == "existing-op"
```

- [x] **Step 6: Add tests for Docker path validation and encoding**

```python
@pytest.mark.parametrize("bad", ["../x", "nt-v3-good/../../bad", "nt-v3-good%2fbad", "nt v3 bad", "x" * 129])
def test_container_validation_rejects_pathlike_names(monkeypatch, bad):
    from nui.manager import recovery_ops
    monkeypatch.setattr(recovery_ops, "discover_strategy_containers", lambda: ["nt-v3-s3-machete-v8b"])
    with pytest.raises(ValueError):
        recovery_ops.validate_strategy_container(bad)
```

- [x] **Step 7: Run failing backend tests**

Run:

```bash
pytest tests/test_nui_recovery_ops.py -v
```

Expected before implementation: import errors or missing symbols for `nui.manager.recovery_ops`.

## Chunk 2: Backend Implementation

### Task 2: Implement Recovery Operations Module

**Files:**
- Create: `nui/manager/recovery_ops.py`

- [x] **Step 1: Add action registry**

```python
@dataclass(frozen=True)
class RecoveryAction:
    id: str
    label: str
    severity: str
    mutates: bool
    requires_container: bool = False

ACTIONS = {
    "pg_freshness": RecoveryAction("pg_freshness", "PG freshness", "low", False),
    "redis_startup_slot_status": RecoveryAction("redis_startup_slot_status", "Check Redis startup slot", "low", False),
    "redis_startup_slot_clear": RecoveryAction("redis_startup_slot_clear", "Clear stale Redis startup slot", "med", True),
    "data_updater_startup_catchup": RecoveryAction("data_updater_startup_catchup", "Restart updater: startup catch-up", "med", True),
    "strategy_clean_restart": RecoveryAction("strategy_clean_restart", "Clean restart strategy", "high", True, True),
    "strategy_direct_restart": RecoveryAction("strategy_direct_restart", "Direct restart strategy", "high", True, True),
    "fleet_quiet_restart": RecoveryAction("fleet_quiet_restart", "Quiet fleet restart", "high", True),
    "fleet_restart_reconcile": RecoveryAction("fleet_restart_reconcile", "Restart + reconcile all", "high", True),
}
```

- [x] **Step 2: Add Redis DB 0 helpers**

```python
STARTUP_SLOT_KEY = "fleet:startup:slot"
RECOVERY_LEASE_KEY = "nui:recovery:mutating_lease"

def _redis_db0():
    from nui.manager import manager as _mgr
    if not _mgr._REDIS_AVAILABLE:
        raise RuntimeError("redis client library unavailable")
    return _mgr._redis_lib.Redis(
        host=os.environ.get("REDIS_HOST", "nt-v3-redis"),
        port=int(os.environ.get("REDIS_PORT", 6379)),
        db=0,
        socket_connect_timeout=2,
        socket_timeout=2,
        decode_responses=True,
    )
```

Add stale-only startup slot operations:

```python
def startup_slot_status() -> dict:
    r = _redis_db0()
    exists = bool(r.exists(STARTUP_SLOT_KEY))
    ttl = int(r.ttl(STARTUP_SLOT_KEY)) if exists else -2
    stale = exists and ttl <= 0
    return {"key": STARTUP_SLOT_KEY, "exists": exists, "ttl": ttl, "stale": stale}

def clear_stale_startup_slot() -> dict:
    status = startup_slot_status()
    if not status["exists"] or not status["stale"]:
        return {**status, "deleted": 0}
    deleted = int(_redis_db0().delete(STARTUP_SLOT_KEY))
    return {**status, "deleted": deleted}
```

Do not return raw Redis values.

- [x] **Step 3: Add Docker discovery/lifecycle helpers**

```python
PLATFORM_CONTAINERS = {
    "nt-v3-postgres", "nt-v3-manager", "nt-v3-health-monitor",
    "nt-v3-binance-data-updater", "nt-v3-docker-socket-proxy",
    "nt-v3-redis", "nt-v3-backup-scheduler", "nt-v3-telegram-relay",
}

def discover_strategy_containers() -> list[str]:
    from nui.manager import manager as _mgr
    code, body = _mgr._docker_request("GET", "/containers/json?all=1", timeout=10)
    ...
    return sorted(names)
```

Discovery requirements:

- Include only containers whose Docker label `nautilus.monitor` is exactly `"true"`.
- Include only names matching `^[A-Za-z0-9_.-]{1,128}$`.
- Include only names beginning `nt-v3-`.
- Exclude `PLATFORM_CONTAINERS`.
- Treat frontend container lists as display-only; backend discovery is authoritative.

All Docker path segments must use `urllib.parse.quote(name, safe="")` after validation:

```python
def _container_path(name: str, suffix: str) -> str:
    return "/containers/" + quote(name, safe="") + suffix
```

- [x] **Step 4: Add operation runner**

```python
_ops: dict[str, RecoveryOperation] = {}
_ops_lock = threading.Lock()
MAX_OPS = 100
MAX_LOG_LINES = 200
TERMINAL_OP_TTL_S = 86400

def start_operation(action_id: str, payload: dict | None, actor: str) -> dict:
    action = ACTIONS.get(action_id)
    if action is None:
        raise ValueError("unknown recovery action")
    if action.mutates:
        acquire_mutating_lease(op_id)
    ...
```

The in-process operation store is only for display. The Redis lease is the authority for mutating-operation concurrency.

- [x] **Step 5: Add actual action dispatch**

```python
def run_action(action_id: str, payload: dict | None, log: Callable[[str], None]) -> dict:
    if action_id == "strategy_clean_restart":
        return run_strategy_clean_restart(_payload_container(payload), log=log)
    if action_id == "fleet_quiet_restart":
        return run_fleet_quiet_restart(reconcile=False, log=log)
    if action_id == "fleet_restart_reconcile":
        return run_fleet_quiet_restart(reconcile=True, log=log)
    ...
```

`fleet_restart_reconcile` sequencing:

1. Discover validated strategy targets.
2. For each strategy: clear stale startup slot only, restart, wait for health.
3. After all restart attempts finish, enqueue `reconcile_now` for each registered strategy using the existing `_queue_command` path.
4. Return `completed` only if every restart and every queue enqueue succeeds.
5. Return `partial_failed` with per-strategy failures if any restart or reconcile enqueue fails.

- [x] **Step 6: Run backend tests**

Run:

```bash
pytest tests/test_nui_recovery_ops.py -v
```

Expected after implementation: pass.

### Task 3: Wire Admin Routes

**Files:**
- Modify: `nui/manager/routers/admin.py`

- [x] **Step 1: Add route imports**

```python
from nui.manager import recovery_ops
```

- [x] **Step 2: Add read-only routes**

```python
@router.get("/recovery/actions")
def recovery_actions(_=Depends(_require_authed_local)):
    recovery_ops.require_recovery_admin(_)
    return {"actions": recovery_ops.list_actions()}

@router.get("/recovery/ops/{op_id}")
def recovery_op_status(op_id: str, _=Depends(_require_authed_local)):
    recovery_ops.require_recovery_admin(_)
    return recovery_ops.get_operation(op_id)
```

- [x] **Step 3: Add CSRF-protected action route**

```python
@router.post("/recovery/actions/{action_id}")
def recovery_run_action(
    action_id: Annotated[str, FPath(pattern=r"^[a-z0-9_]{1,64}$")],
    request: Request,
    _=Depends(_require_authed_local),
    _csrf=Depends(require_csrf_token),
):
    recovery_ops.require_recovery_admin(_)
    payload = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    return recovery_ops.start_operation(action_id, payload, actor=_.get("sub", "web_ui"))
```

Implementation note: route should be `async def` if awaiting `request.json()`.

- [x] **Step 4: Add route tests if endpoint import supports lightweight FastAPI testing**

Minimum static/behavior tests:

```python
def test_admin_recovery_routes_require_csrf():
    text = (REPO_ROOT / "nui/manager/routers/admin.py").read_text()
    block = text[text.index('@router.post("/recovery/actions/{action_id}")'):]
    assert "require_csrf_token" in block[:800]
```

Add behavior tests where feasible:

- Authenticated POST without CSRF fails.
- Authenticated POST with CSRF reaches `start_operation`.
- Unknown JSON fields are rejected.
- Payload schema accepts only `{container?: string}`.

- [x] **Step 5: Add recovery targets route**

```python
@router.get("/recovery/targets")
def recovery_targets(_=Depends(_require_authed_local)):
    recovery_ops.require_recovery_admin(_)
    return {"targets": recovery_ops.list_targets()}
```

## Chunk 3: Frontend Data Layer And UI Tests

### Task 4: Write Failing Frontend Static Tests

**Files:**
- Create: `tests/test_nui_recovery_ui_static.py`

- [x] **Step 1: Add tests for NTBus methods**

```python
def test_ntbus_recovery_methods_exist():
    body = (REPO_ROOT / "nui/manager/static/v3/data/nt_data.js").read_text()
    assert "runRecoveryAction" in body
    assert "/api/v1/admin/recovery/actions/" in body
    assert "pollRecoveryOp" in body
```

- [x] **Step 2: Add tests for Health panel**

```python
def test_health_page_manual_recovery_panel():
    body = (REPO_ROOT / "nui/manager/static/v3/components/v3_app.jsx").read_text()
    assert "Manual recovery" in body
    assert "Restart updater: startup catch-up" in body
    assert "Quiet fleet restart" in body
    assert "Clean restart" in body
```

- [x] **Step 3: Add tests forbidding generic command UI**

```python
def test_recovery_ui_has_no_arbitrary_command_input():
    body = (REPO_ROOT / "nui/manager/static/v3/components/v3_app.jsx").read_text()
    assert "command textarea" not in body.lower()
    assert "shell command" not in body.lower()
```

- [x] **Step 4: Run failing frontend tests**

Run:

```bash
pytest tests/test_nui_recovery_ui_static.py -v
```

Expected before UI implementation: fail on missing strings/methods.

## Chunk 4: Frontend Implementation

### Task 5: Add NTStore And NTBus Recovery Methods

**Files:**
- Modify: `nui/manager/static/v3/data/nt_data.js`

- [x] **Step 1: Add recovery store default**

```javascript
recovery: {
  actions: [],
  activeOp: null,
  lastOps: [],
  targets: [],
},
```

- [x] **Step 2: Add NTBus methods**

```javascript
listRecoveryActions: function () {
  return apiFetch("/api/v1/admin/recovery/actions")
    .then(function (r) { return r.json(); })
    .then(function (d) {
      NTStore.recovery.actions = (d && d.actions) || [];
      if (window._ntForceUpdate) window._ntForceUpdate();
      return d;
    });
},
listRecoveryTargets: function () {
  return apiFetch("/api/v1/admin/recovery/targets")
    .then(function (r) { return r.json(); })
    .then(function (d) {
      NTStore.recovery.targets = (d && d.targets) || [];
      if (window._ntForceUpdate) window._ntForceUpdate();
      return d;
    });
},
runRecoveryAction: function (actionId, payload) {
  return apiFetch("/api/v1/admin/recovery/actions/" + encodeURIComponent(actionId), {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload || {}),
    timeout: 60000,
  }).then(function (r) { return r.json(); })
    .then(function (d) {
      NTStore.recovery.activeOp = d;
      _toast("Recovery started", actionId, "warn", 7000);
      return NTBus.pollRecoveryOp(d.op_id);
    });
},
pollRecoveryOp: function (opId) {
  ...
},
```

- [x] **Step 3: Fetch action list during full refresh**

Add a safe `apiFetch("/api/v1/admin/recovery/actions")` branch to `fetchAllData()` or lazy-load it on Health page action usage.

### Task 6: Add Health Page Manual Recovery Panel

**Files:**
- Modify: `nui/manager/static/v3/components/v3_app.jsx`

- [x] **Step 1: Use backend-provided strategy recovery targets**

```jsx
const strategyTargets = (NTStore.recovery && NTStore.recovery.targets) || [];
```

- [x] **Step 2: Add Manual Recovery section after Live services**

```jsx
<div className="sect">Manual recovery</div>
<div className="ctl-grid">
  <div className="ctl-card">
    <h4>Diagnostics</h4>
    ...
  </div>
  <div className="ctl-card">
    <h4>Recovery actions</h4>
    ...
  </div>
</div>
```

- [x] **Step 3: Add buttons**

Buttons:

- `PG freshness`
- `Check Redis slot`
- `Clear stale Redis slot`
- `Restart updater: startup catch-up`
- `Quiet fleet restart`
- `Restart + reconcile`

Example action object:

```jsx
onClick={()=>onAction({
  title:"Recovery: quiet fleet restart",
  scope:strategyTargets.length+" strategy container(s)",
  severity:"high",
  description:"Clear the Redis startup slot only if stale, restart strategy containers sequentially, wait for Docker health.",
  effects:["Clear fleet:startup:slot only if stale","Docker restart strategy containers one at a time","Poll health until healthy or timeout"],
  confirmWord:"RESTART",
  _recoveryAction:"fleet_quiet_restart"
})}
```

- [x] **Step 4: Add per-strategy recovery table**

```jsx
<button className="ibtn warn" onClick={()=>onAction({
  title:"Recovery: clean restart strategy",
  scope:c.name,
  severity:"high",
  description:"Clear the Redis startup slot only if stale, restart this strategy, and wait for health.",
  effects:["Clear fleet:startup:slot only if stale","Docker restart "+c.name,"Poll health"],
  confirmWord:"RESTART",
  _recoveryAction:"strategy_clean_restart",
  _container:c.name
})}>Clean restart</button>
```

- [x] **Step 5: Add dispatcher branch**

```jsx
if (action._recoveryAction) {
  return NTBus.runRecoveryAction(action._recoveryAction, action._container ? {container: action._container} : {});
}
```

### Task 7: Build Compiled JS

**Files:**
- Modify generated: `nui/manager/static/v3/dist/v3_app.js`

- [x] **Step 1: Run frontend build**

Run:

```bash
cd nui/manager/static/v3 && npm run build
```

Expected: Babel compiles `components/*` into `dist/*`.

- [x] **Step 2: Run frontend static tests**

Run:

```bash
pytest tests/test_nui_recovery_ui_static.py tests/test_frontend_build.py -v
```

Expected: pass, or document any pre-existing unrelated failure.

## Chunk 5: Adversarial Audits

### Task 8: Adversarial Audit 1 - Security

- [x] **Step 1: Audit plan and implementation for command injection / auth / CSRF / privilege expansion**

Checklist:

- No raw command input reaches backend.
- `action_id` matches `^[a-z0-9_]{1,64}$`.
- POST route uses `require_csrf_token`.
- Container payload is validated against discovered strategy containers for strategy actions.
- Redis operation can only touch `fleet:startup:slot` in DB 0.
- Docker exec remains unused and `EXEC=0` remains unchanged.

- [x] **Step 2: Fix findings**

Record findings in this ticket under `Audit Results`.

### Task 9: Adversarial Audit 2 - Reliability / Ops

- [x] **Step 1: Audit plan and implementation for stuck operations, race conditions, stale UI, and misleading operator labels**

Checklist:

- Mutating operation lock prevents overlapping restarts.
- Operation logs are bounded.
- Docker waits time out.
- Updater action label states it restarts the updater to trigger catch-up.
- Fleet restart action does not claim compose recreate/import smoke-test parity with `scripts/fleet-restart.sh`.
- Manager restart losing in-memory op status is documented and acceptable.

- [x] **Step 2: Fix findings**

Record findings in this ticket under `Audit Results`.

## Chunk 6: Verification And Deployment

### Task 10: Backend + Frontend Verification

- [x] **Step 1: Run targeted backend tests**

```bash
pytest tests/test_nui_recovery_ops.py -v
```

- [x] **Step 2: Run targeted frontend/static tests**

```bash
pytest tests/test_nui_recovery_ui_static.py tests/test_frontend_build.py -v
```

- [x] **Step 3: Run existing safety regression around Docker proxy**

```bash
pytest tests/test_b4_docker_socket_proxy.py -v
```

- [x] **Step 4: Run a broader relevant test slice**

```bash
pytest tests/test_p1_wave_2_3.py tests/test_data_updater_startup_catchup.py tests/test_fleet_restart_reboot_recovery.py -v
```

### Task 11: UI Verification

Required by AGENTS.md for UI work.

- [x] **Step 1: Read Playwright verification protocol**

Read: `/home/neelesh/.Codex/skills/ui-designer/assets/playwright-verification.md` or the available equivalent path.

- [x] **Step 2: Start/rebuild manager if needed**

If this is a deployed compose stack:

```bash
docker compose build manager
docker compose up -d --force-recreate manager
```

If local dev is preferred, use the repository's existing manager startup path.

- [x] **Step 3: Capture Health page screenshots**

Capture:

- Health page loaded.
- Before and after opening a low-risk confirmation (`PG freshness`).
- Before and after opening a high-risk confirmation (`Quiet fleet restart`), cancel before execution.

Do not click final confirmation for destructive restart actions during screenshot verification unless explicitly intended.

### Task 12: Deployment

- [x] **Step 1: Build manager image**

```bash
docker compose build manager
```

- [x] **Step 2: Recreate manager**

```bash
docker compose up -d --force-recreate manager
```

- [x] **Step 3: Verify manager and NUI health**

```bash
docker ps --filter name=nt-v3-manager --format 'table {{.Names}}\t{{.Status}}'
curl -fsS http://127.0.0.1:8096/api/v1/healthz
```

- [x] **Step 4: Mark ticket complete only after fresh verification output is read**

## Deployment Evidence

- Deployed manager stack: `docker compose build manager && docker compose up -d --force-recreate manager`.
- Live manager status: `nt-v3-manager` is `Up ... (healthy)` with `127.0.0.1:8096->8095/tcp`.
- Live health endpoint: `curl -fsS http://127.0.0.1:8096/api/v1/healthz` returned `{"ok":true,...}`.
- Recovery action catalog returned all 8 allowlisted actions: `pg_freshness`, `redis_startup_slot_status`, `redis_startup_slot_clear`, `data_updater_startup_catchup`, `strategy_clean_restart`, `strategy_direct_restart`, `fleet_quiet_restart`, `fleet_restart_reconcile`.
- Recovery targets returned 6 backend-validated strategy containers: `nt-v3-at-v11-ho`, `nt-v3-ns4dca-ctl`, `nt-v3-s3-machete-v8b`, `nt-v3-s4-ralli-v1`, `nt-v3-s5-elliot-v5ho-30m`, `nt-v3-s8-elliotv5ho-5m`.
- Authenticated read-only `pg_freshness` completed after deploy with populated PG marketdata checks: `candles_5m` 5m count `19,591,203`, `candles` 1h count `3,187,827`, `candles` 6h count `577,292`, `candles` 1d count `128,997`, `funding_rates` count `512,033`.
- Final focused suite: `pytest tests/test_nui_recovery_ops.py tests/test_nui_recovery_ui_static.py tests/test_frontend_build.py tests/test_b4_docker_socket_proxy.py tests/test_data_updater_startup_catchup.py tests/test_fleet_restart_reboot_recovery.py -v` returned `49 passed, 1 skipped`.
- UI verification screenshots: `/home/neelesh/NT-V3/tmp/screenshots/NuiHealthRecoveryControls/manual_recovery_panel_after_deploy/001_error_missing_screenshot_dir.png` through `/home/neelesh/NT-V3/tmp/screenshots/NuiHealthRecoveryControls/manual_recovery_panel_after_deploy/017_after_click_cancel_quiet_fleet_restart.png`.
- UI verification notes: Health page manual recovery controls render on desktop and mobile. `PG health check` ran to completion. `Quiet fleet restart` opened a typed-token confirmation requiring `RESTART`; verification clicked `Cancel` and did not run the destructive restart.
- Known unrelated residual test risk: `tests/test_p1_wave_2_3.py` still has pre-existing P1 metadata/KPI assertion failures unrelated to the manual recovery controls.

## Audit Results

### Security Audit

- [x] Completed

Findings reconciled into this plan:

- Added dedicated `require_recovery_admin` gate.
- Recovery direct restart must go through strategy validation, not generic restart endpoint.
- Docker path segments must be encoded with `quote(name, safe="")`.
- Backend strategy discovery must enforce `nautilus.monitor=true`.
- Operation logs and Redis status must be sanitized.
- Backend action registry and payload schema are authoritative.
- Route tests must include behavior-level CSRF coverage where feasible.

### Reliability / Ops Audit

- [x] Completed

Findings reconciled into this plan:

- Redis startup slot clearing is stale-only, never unconditional.
- Mutating recovery actions use a Redis lease, not only process memory.
- Docker health states are explicit.
- Docker restart timeout must be longer than Docker's own restart timeout, and state must be inspected after ambiguous errors.
- Data-updater button is renamed to `Restart updater: startup catch-up` and followed by PG freshness.
- Restart+reconcile sequencing and partial failure behavior are specified.
- Operation retention/log bounds are explicit.
- Frontend strategy targets come from backend validation.
- Clear-slot action is renamed `Clear stale Redis startup slot`.
- Reliability tests are expanded for concurrency, stale slot refusal, missing healthcheck, and partial failures.

## Execution Tracking

- [x] Evidence gathered from existing admin routes, Docker proxy config, data-updater startup catch-up, fleet restart script, Redis startup throttle, Health page, and NTBus.
- [x] Initial plan/ticket document created.
- [x] Security adversarial audit completed and findings reconciled.
- [x] Reliability adversarial audit completed and findings reconciled.
- [x] Backend failing tests written and observed.
- [x] Backend implementation completed.
- [x] Backend tests passing.
- [x] Frontend failing tests written and observed.
- [x] Frontend implementation completed.
- [x] Frontend build completed.
- [x] UI verification completed.
- [x] Manager deployment completed.
- [x] Post-deploy verification completed.
