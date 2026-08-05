# TICKET: Nautilus Core Logging Integration for NT-V3

Date: 2026-08-05
Status: LOG-001 through LOG-009 implemented; S8/S3/S4/S5/S6-AT/S11 runtime canaries passed; controlled size-rotation/retention validation passed
Risk: Critical live-trading infrastructure; scoped to observability/config only
Repos:
- NT-V3: `/home/neelesh/NT-V3`
- Strategy runner: `/home/neelesh/Nautilus_Strategies`

## Goal

Integrate NT-V3 more tightly with NautilusTrader core logging so live strategy runs produce durable, queryable, component-filterable traces without changing order-path behavior.

## Official Nautilus Logging Contract

Checked against official docs:
- https://nautilustrader.io/docs/latest/concepts/logging/
- https://nautilustrader.io/docs/latest/concepts/live/

Nautilus core provides:
- Async Rust-backed Nautilus logger for Python and Nautilus components.
- Separate stdout and file log levels.
- Persistent file logging through `log_directory` and `log_file_name`.
- Structured `json` log file output.
- Size-based log rotation using `log_file_max_size` and `log_file_max_backup_count`.
- Per-component filters through `log_component_levels`.
- Components-only mode through `log_components_only`.
- Color control through `log_colors`.
- Core config printing through `print_config`.
- External Rust tracing through `use_tracing=True` and `RUST_LOG`.
- Emergency environment override through `NAUTILUS_LOG`.

Important constraints from the docs:
- `log_component_levels` matches component IDs exactly.
- Python `log_component_levels` handles component filtering only; Rust module path filtering is available only through `NAUTILUS_LOG`.
- Tracing output is separate from Nautilus log files and goes to stdout.
- `shutdown_on_error=True` watches Rust `log` records, not arbitrary Python `logging.error(...)` calls.

## Verified Local Code Locations

### Nautilus Core LoggingConfig

File: `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/common/config.py`

Relevant local class:

```python
class LoggingConfig(NautilusConfig, frozen=True):
    log_level: str = "INFO"
    log_level_file: str | None = None
    log_directory: str | None = None
    log_file_name: str | None = None
    log_file_format: str | None = None
    log_file_max_size: PositiveInt | None = None
    log_file_max_backup_count: NonNegativeInt = 5
    log_colors: bool = True
    log_component_levels: dict[str, str] | None = None
    log_components_only: bool = False
    bypass_logging: bool = False
    print_config: bool = False
    use_tracing: bool = False
    use_pyo3: bool = False
    clear_log_file: bool = False
```

Integration implication:
- NT-V3 should expose all safe fields above through strategy YAML.
- `bypass_logging` must not be enabled for live strategy runs.

### Nautilus Kernel Logging Initialization

File: `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/system/kernel.py`

Observed behavior:

```python
logging: LoggingConfig = config.logging or LoggingConfig()

if not is_logging_initialized():
    if not logging.bypass_logging:
        if logging.use_pyo3:
            self._log_guard = nautilus_pyo3.init_logging(
                level_stdout=nautilus_pyo3.LogLevel(logging.log_level),
                level_file=nautilus_pyo3.LogLevel(logging.log_level_file or "OFF"),
                component_levels=logging.log_component_levels,
                directory=logging.log_directory,
                file_name=logging.log_file_name,
                file_format=logging.log_file_format,
                file_rotate=(
                    (logging.log_file_max_size, logging.log_file_max_backup_count)
                    if logging.log_file_max_size
                    else None
                ),
                is_colored=logging.log_colors,
                print_config=logging.print_config,
                log_components_only=logging.log_components_only,
            )
        else:
            self._log_guard = init_logging(
                level_stdout=log_level_from_str(logging.log_level),
                level_file=(
                    log_level_from_str(logging.log_level_file)
                    if logging.log_level_file is not None
                    else LogLevel.OFF
                ),
                directory=logging.log_directory,
                file_name=logging.log_file_name,
                file_format=logging.log_file_format,
                component_levels=logging.log_component_levels,
                colors=logging.log_colors,
                print_config=logging.print_config,
                log_components_only=logging.log_components_only,
                max_file_size=logging.log_file_max_size or 0,
                max_backup_count=logging.log_file_max_backup_count,
            )
elif self._environment == Environment.LIVE:
    raise InvalidConfiguration(
        "`LoggingConfig.bypass_logging` was set `True` "
        "when not safe to bypass logging in a LIVE context",
    )

if logging.use_tracing and not nautilus_pyo3.tracing_is_initialized():
    nautilus_pyo3.init_tracing()
```

Integration implication:
- NT-V3 does not need core changes for full logging. The core already accepts the required fields.
- The missing integration point is runner/YAML wiring.

### Current Strategy Runner Logging Wiring

File: `/home/neelesh/Nautilus_Strategies/strategies/run.py`

Current node config path:

```python
nt_cfg = cfg.get("nt", {})
log_level = str(nt_cfg.get("log_level", "INFO")).upper()

node_config_kwargs = dict(
    ...
    logging=LoggingConfig(log_level=log_level),
)
```

Current component-level override:

```python
raw_log_levels = nt_cfg.get("log_component_levels") or {}
if isinstance(raw_log_levels, dict) and raw_log_levels:
    _valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
    validated = {}
    for comp, level in raw_log_levels.items():
        level_upper = str(level).upper()
        if level_upper in _valid_levels:
            validated[str(comp)] = level_upper
        else:
            log.warning(f"[runner] Invalid log level '{level}' for component '{comp}', skipping")
    if validated:
        node_config_kwargs["logging"] = LoggingConfig(
            log_level=log_level,
            log_component_levels=validated,
        )
```

Gap:
- This drops `log_level_file`, `log_file_format`, `log_directory`, `log_file_name`, rotation, colors, components-only mode, tracing, `use_pyo3`, and `print_config`.
- It also rebuilds `LoggingConfig` later, so any future base logging fields would be lost if only legacy `nt.log_component_levels` is configured.

### Active Strategy YAMLs

Files:
- `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml`
- `/home/neelesh/Nautilus_Strategies/strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml`

Current state:
- Both have `nt.risk_engine`, `nt.exec_engine`, `nt.data_engine`, and message bus settings.
- Neither declares core file logging or JSON logging.

Integration implication:
- Add `nt.logging` defaults to live configs only after the runner can parse them.

### Compose Strategy Runtime Mounts

File: `/home/neelesh/NT-V3/strategies.d/ns4dca-ctl.yml`

Current mount:

```yaml
volumes:
  - ${STRATEGIES_DIR}:/app/strategies:ro
  - ./nui/sdk:/app/sdk:ro
  - ./logs/ns4dca-ctl:/app/logs:rw
```

Integration implication:
- If YAML sets `log_directory: /app/logs/nautilus`, no extra mount is required because `/app/logs` is already writable.
- Prefer per-strategy subdirectory under the existing log mount:

```yaml
nt:
  logging:
    log_directory: /app/logs/nautilus
```

### Existing NT-V3 Trace Surfaces

Important files:
- `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`
- `/home/neelesh/NT-V3/nui/sdk/client.py`
- `/home/neelesh/NT-V3/nui/manager/routers/strategies.py`

Observed surfaces:
- `NUIBridgeActor` writes operational data to PG tables such as `order_events`, `events`, `reconciliation_log`, `metadata`, `live_trades`, and `portfolio_stats`.
- The SDK already writes some structured payloads into `events`.
- The manager has log-reader behavior, but it is primarily Docker/stdout oriented, not Nautilus JSONL-core-log oriented.

Integration implication:
- Phase 1 should create structured Nautilus JSONL logs.
- Later phases should link PG order/command/reconciliation rows to core JSONL slices by `strategy_id`, `component`, `command_id`, `client_order_id`, `position_id`, and `instrument_id`.

## Proposed Runtime YAML Contract

Preferred new schema:

```yaml
nt:
  logging:
    log_level: INFO
    log_level_file: DEBUG
    log_file_format: json
    log_directory: /app/logs/nautilus
    log_file_name: ns4dca-ctl
    log_file_max_size: 104857600
    log_file_max_backup_count: 10
    clear_log_file: false
    log_colors: false
    log_components_only: false
    print_config: false
    use_tracing: false
    use_pyo3: false
    log_component_levels:
      RiskEngine: INFO
      ExecEngine: INFO
      Portfolio: INFO
      DataEngine: WARNING
      NUIBridgeActor: INFO
```

Backward-compatible legacy schema remains supported:

```yaml
nt:
  log_level: INFO
  log_component_levels:
    RiskEngine: INFO
```

Precedence:
1. `nt.logging.*`
2. legacy `nt.log_level` and `nt.log_component_levels`
3. Nautilus defaults

Forbidden:
- `nt.logging.bypass_logging: true`

Allowed but incident-only:
- `nt.logging.log_components_only: true`
- `nt.logging.use_tracing: true`
- `nt.logging.use_pyo3: true`

## Tickets

### TICKET LOG-001: Runner Full LoggingConfig Builder

Status: Implemented

Files:
- Modify: `/home/neelesh/Nautilus_Strategies/strategies/run.py`
- Test: `/home/neelesh/Nautilus_Strategies/tests/test_runner_nt_core_build_mode.py`

Acceptance criteria:
- Add helper `_build_logging_config_values(nt_cfg: dict) -> dict[str, Any]`.
- Helper supports all safe `LoggingConfig` fields.
- Helper normalizes log levels to uppercase.
- Helper accepts `WARN` as a legacy alias and converts it to `WARNING`.
- Helper rejects unsupported keys under `nt.logging`.
- Helper rejects `bypass_logging=true`.
- Helper rejects `log_components_only=true` with empty component filters.
- `build_node()` calls `LoggingConfig(**_build_logging_config_values(nt_cfg))` once.
- Legacy `nt.log_level` and `nt.log_component_levels` still work.

Test command:

```bash
cd /home/neelesh/Nautilus_Strategies
PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_runner_nt_core_build_mode.py -q
```

### TICKET LOG-002: Live Strategy YAML Core Logging Defaults

Status: Implemented

Files:
- Modify: `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml`
- Modify: `/home/neelesh/Nautilus_Strategies/strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml`

Acceptance criteria:
- Add `nt.logging` blocks using JSON file logs under `/app/logs/nautilus`.
- Keep stdout `INFO`.
- Use file `DEBUG`.
- Disable colors for parseable logs.
- Configure core components: `RiskEngine`, `ExecEngine`, `Portfolio`, `DataEngine`.
- Configure bridge component candidate `NUIBridgeActor`; exact runtime ID can be refined from observed logs.

### TICKET LOG-003: Compose/Operations Log Path Contract

Status: Implemented as documentation/validation; no compose behavior change required

Files:
- Inspect: `/home/neelesh/NT-V3/strategies.d/ns4dca-ctl.yml`
- Inspect/update if needed: active strategy overlays under `/home/neelesh/NT-V3/strategies.d/*.yml`
- Update docs: `/home/neelesh/NT-V3/strategies.d/README.md`

Acceptance criteria:
- Confirm all active strategy overlays mount `./logs/<strategy>:/app/logs:rw`.
- Document `/app/logs/nautilus` as the canonical Nautilus core-log directory.
- Do not restart or rebuild containers in this ticket.

### TICKET LOG-004: Structured Trace Helper

Status: Implemented for ticketed live integration points and fill-handler cleanup

Files:
- Created: `/home/neelesh/Nautilus_Strategies/strategies/shared/structured_logging.py`
- Created: `/home/neelesh/NT-V3/nui/sdk/structured_logging.py`
- Modified high-value paths:
  - `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`
  - `/home/neelesh/Nautilus_Strategies/strategies/shared/command_projection.py`
  - `/home/neelesh/Nautilus_Strategies/strategies/shared/services/order_log_service.py`
  - `/home/neelesh/Nautilus_Strategies/strategies/shared/fill_handlers.py`
  - `/home/neelesh/NT-V3/nui/sdk/client.py`
- Not modified: `/home/neelesh/Nautilus_Strategies/strategies/shared/order_lifecycle_mixin.py`
  because it is no longer an active live file; its active composed replacement is
  `/home/neelesh/Nautilus_Strategies/strategies/shared/services/order_log_service.py`.

Acceptance criteria:
- Provide one helper that renders stable key/value log lines.
- Include these fields where available: `strategy_id`, `nt_strategy_id`, `component`, `event`, `command_id`, `corr_id`, `client_order_id`, `venue_order_id`, `position_id`, `instrument_id`, `error_code`, `severity`.
- Do not mirror high-volume logs to PG.
- Persist only important events to existing PG event surfaces.

Implemented structured events:
- `kill_switch_activated` from `NUIBridgeActor`.
- `command_projection_failed` and `command_position_projection_failed` from
  `CommandProjection`.
- `order_lifecycle_event` and `order_lifecycle_denial` from `OrderLogService`,
  the active replacement for the retired order lifecycle mixin.
- `pnl_divergence`, `entry_fill_cache_order_missing`,
  `exit_fill_metadata_missing`, `rejected_entry_shadow_cleared`,
  `entry_failed_hook_exception`, `order_rejection`,
  `order_terminal_cleanup`, and `entry_state_restoration_failed` from
  `fill_handlers.py`.
- `command_received`, `command_completed`, and `command_exception` from
  `NautilusUIClient._poll_and_dispatch()`.

Current follow-on:
- Runtime canary after approved strategy restart must prove actual Nautilus JSONL
  files are written under `/app/logs/nautilus` and searchable through LOG-005.

### TICKET LOG-005: Manager Core Log Query Endpoint

Status: Implemented

Files:
- Modified: `/home/neelesh/NT-V3/nui/manager/routers/strategies.py`
- Tested: `/home/neelesh/NT-V3/tests/test_core_log_query.py`

Acceptance criteria:
- Add a read-only endpoint to query Nautilus JSONL logs by strategy/component/order/command fields.
- Bound reads by byte window.
- Never follow arbitrary paths; resolve only under `./logs/<strategy>/nautilus`.
- Link future UI traces from Commands, Failed Entries, Reconciliation, and Order Events.

### TICKET LOG-006: NUI Core Log Display Integration

Status: Implemented and deployed to `nt-v3-manager`

Direct answer:
- Correct core logging mechanism at source: yes, partially. The runner/YAML work configures Nautilus `LoggingConfig` for JSON file logs under `/app/logs/nautilus`, and the manager has a bounded read-only `/api/v1/strategies/{sid}/core_logs` endpoint.
- Correct NUI display mechanism: now yes for the operator UI path. The current NUI "Live logs" panel still displays SDK/UI rows from the `nui_logs` Postgres table via `/api/v1/logs` and SSE `log` events, but a separate "Core logs" tab now fetches and displays Nautilus core JSONL rows through `/api/v1/strategies/{sid}/core_logs`.

Official Nautilus evidence:
- Logging is Rust-backed, asynchronous, and receives Python/Nautilus component log events through an MPSC channel, keeping file I/O off the main thread.
- `LoggingConfig` supports separate stdout/file levels, persistent file logging, JSON file format, rotation, and component-level filters.
- `log_file_format="json"` writes JSONL logs suitable for log aggregation.
- `log_component_levels` uses exact component names; Rust module path filtering is only available through `NAUTILUS_LOG`.
- External `tracing` output is separate from Nautilus log files, so NUI should not treat `RUST_LOG` tracing stdout as the canonical core-log source.
- Reference: https://nautilustrader.io/docs/latest/concepts/logging/

Implemented backend evidence:

File: `/home/neelesh/NT-V3/nui/manager/routers/strategies.py:100`

```python
_CORE_LOG_FILTER_KEYS = (
    "component",
    "command_id",
    "client_order_id",
    "venue_order_id",
    "position_id",
    "instrument_id",
    "level",
    "contains",
)
```

File: `/home/neelesh/NT-V3/nui/manager/routers/strategies.py:135`

```python
def _resolve_core_log_dir(
    sid: str,
    *,
    logs_root: Path | None = None,
    overlays_dir: Path | None = None,
) -> Path:
    ...
    if volume_match:
        return _safe_child(logs_root, volume_match.group(1), "nautilus")
```

File: `/home/neelesh/NT-V3/nui/manager/routers/strategies.py:870`

```python
@router.get("/strategies/{sid}/core_logs")
def get_core_logs(
    limit: int = Query(200, ge=1, le=1000),
    max_bytes: int = Query(1048576, ge=4096, le=5242880),
    component: Optional[str] = Query(None),
    command_id: Optional[str] = Query(None),
    client_order_id: Optional[str] = Query(None),
    venue_order_id: Optional[str] = Query(None),
    position_id: Optional[str] = Query(None),
    instrument_id: Optional[str] = Query(None),
    level: Optional[str] = Query(None),
    contains: Optional[str] = Query(None),
    sid: str = Depends(_check_strategy_exists_local),
):
    ...
    rows = _read_core_json_logs(log_dir, limit=limit, max_bytes=max_bytes, filters=filters)
    return {"logs": rows, "log_count": len(rows), "log_dir": str(log_dir)}
```

Backend safety properties already implemented:
- Strategy IDs are validated with `^[A-Za-z0-9_-]{1,64}$`.
- Path resolution is constrained by `_safe_child(...)`.
- Read size is bounded by `max_bytes`.
- Result count is bounded by `limit`.
- JSON and raw-line logs are preserved; newest files are searched first.
- Tests exist in `/home/neelesh/NT-V3/tests/test_core_log_query.py`.

Current NUI display evidence:

File: `/home/neelesh/NT-V3/nui/sdk/client.py:902`

```python
def log(self, level: str, message: str):
    ...
    conn.execute(
        "INSERT INTO nui_logs (strategy_id, ts, level, message) VALUES (?,?,?,?)",
        (self.strategy_id, datetime.now(timezone.utc), level.upper(), message)
    )
```

This is a UI/SDK log table write, not a Nautilus core JSONL read.

File: `/home/neelesh/NT-V3/nui/manager/background.py:113`

```python
new_logs = conn.execute(
    "SELECT * FROM nui_logs WHERE id > ? ORDER BY id LIMIT 50",
    (_last_log_id,),
).fetchall()
for log_row in new_logs:
    _mgr._broadcast_sse("log", _lr)
```

SSE streams `nui_logs`; it does not stream files from `/logs/<overlay>/nautilus`.

File: `/home/neelesh/NT-V3/nui/manager/static/v3/data/nt_data.js:651`

```javascript
// normalize a PG nui_logs row {id, strategy_id, ts, level, message}
function _normalizeLogRow(row) {
  ...
  return {
    _id:   row.id,
    t:     tMs,
    strat: _sidToCode[sid] || sid,
    lv:    lvl,
    msg:   row.message || row.msg || "",
  };
}
```

File: `/home/neelesh/NT-V3/nui/manager/static/v3/data/nt_data.js:2855`

```javascript
function _seedLogBuffer() {
  return apiFetch("/api/v1/logs?limit=5000").then(function (r) { return r.json(); })
    .then(function (d) {
      var rows = (d && d.logs) || [];
      NTData._logBuffer = rows.map(_normalizeLogRow).filter(Boolean);
    })
}
```

File: `/home/neelesh/NT-V3/nui/manager/static/v3/components/v3_app.jsx:2160`

```javascript
function LogsTable({defaultStrat}={}){
  ...
  useEffect(() => {
    if (window.NTBus && NTBus.refreshLogs) NTBus.refreshLogs();
  }, []);
  const liveRows = NTData._logBuffer || [];
  const rows = useMemo(()=>liveRows.filter(r => ...),[lv,strat,q,liveRows]);
```

Evidence command:

```text
$ cd /home/neelesh/NT-V3
$ rg -n "core_logs|Core logs|Nautilus core" nui/manager/static/v3/components nui/manager/static/v3/data
# exit 1, no frontend matches
```

Implemented display integration:
- Added `coreLogs` ownership to `/home/neelesh/NT-V3/nui/manager/static/v3/data/nt_data.js`.
- Added `NTBus.fetchCoreLogs(strategyId, filters)` that calls `/api/v1/strategies/${sid}/core_logs` with `limit`, `max_bytes`, `level`, `component`, `command_id`, `client_order_id`, `venue_order_id`, `position_id`, `instrument_id`, and `contains`.
- Added a "Core logs" tab in `/home/neelesh/NT-V3/nui/manager/static/v3/components/v3_app.jsx` near the existing Logs & Reports tabs.
- Built `CoreLogsTable` separate from `LogsTable`; it does not use `NTData._logBuffer`.
- Display columns: time, level, component, file, event/message, command_id, client_order_id, venue_order_id, position_id, instrument_id.
- Display filter controls: strategy, level, component, contains, command_id, client_order_id, venue_order_id, position_id, instrument_id, refresh, export.
- Shows the returned `log_dir` as muted operator evidence so the user can confirm the on-disk source.
- Does not synthesize core logs when no JSONL rows exist; empty state is "No Nautilus core logs found for this filter."

Cross-link integration points:
- Commands view -> filtered Core logs by `command_id` and `component=CommandProcessor`.
- Failed Entries view -> filtered Core logs by `client_order_id`, `instrument_id`, and `contains=order_rejection`.
- Order Events view -> filtered Core logs by `client_order_id` or `venue_order_id`.
- Reconciliation view -> filtered Core logs by `position_id`, `instrument_id`, and `component=NUIBridgeActor`.
- Risk status/rejections view -> filtered Core logs by `component=RiskEngine`, `instrument_id`, and `contains` matching the rejection reason.

Acceptance criteria:
- NUI frontend contains a real `core_logs` API call.
- Core logs are displayed in their own table with the fields above.
- Existing Live logs continue to display `nui_logs` from Postgres/SSE.
- Backend `tests/test_core_log_query.py` remains green.
- Added `/home/neelesh/NT-V3/tests/test_nui_core_log_display.py`, which fails if the UI loses the `core_logs` API call, the Core logs tab, or the compiled bundle display.
- Rebuilt `nt-v3-manager:latest` and recreated only `nt-v3-manager` with `docker compose up -d --no-deps manager`.
- S8 runtime canary proved strategy-side JSON core-log creation and authenticated NUI query path.

### TICKET LOG-007: NUIBridge Spot/Futures Data Subscription Guard

Status: Implemented and deployed to `nt-v3-ns4dca-ctl`

Problem found during S11 runtime canary:
- S11/ns4dca is a Binance SPOT strategy (`strategy_id=ns4dca_ctl_binance_nt`), but `NUIBridgeActor._subscribe_instrument_data()` attempted raw Binance futures index-price custom data:

```text
NUIBridgeActor: [CMD]--> SubscribeData(... data_type=BinanceFuturesMarkPriceUpdate{'instrument_id': InstrumentId('RIFUSDT.BINANCE')} ...)
DataClient-BINANCE: Cannot subscribe to `BinanceFuturesMarkPriceUpdate` for SPOT account types
```

Root cause:
- `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` guarded the custom index-price path only by `_BINANCE_INDEX_PRICE_AVAILABLE`.
- Adapter import availability does not mean the current strategy account supports futures-only data types.

Implemented fix:

```python
account_type = str(getattr(self.config, "account_type", "futures") or "futures").lower()
supports_futures_index_data = _BINANCE_INDEX_PRICE_AVAILABLE and account_type != "spot"
```

Integration points:
- Subscribe guard: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py::_subscribe_instrument_data`
- Unsubscribe guard: `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py::_maybe_unsubscribe_instrument_data`
- Regression tests: `/home/neelesh/Nautilus_Strategies/strategies/shared/tests/test_nui_bridge_pg_mark_subscriptions.py`

Verification:
- Red/green regression:
  - Before patch: `test_spot_subscriptions_skip_futures_index_price_custom_data` failed because spot called `subscribe_data`.
  - After patch: `3 passed in 0.19s`.
- Focused strategy slice after patch: `218 passed in 0.50s`.
- Patched S11 controlled restart reached `healthy`.
- Post-fix S11 logs show `SubscribeMarkPrices`, `SubscribeQuoteTicks`, and `SubscribeTradeTicks` for the spot instrument, with no `SubscribeData(...BinanceFuturesMarkPriceUpdate...)` line.
- Post-fix NUI core-log query `contains=BinanceFuturesMarkPriceUpdate` returned `count=0`.

### TICKET LOG-008: Core Log Large-File Head/Tail Query Window

Status: Implemented and deployed to `nt-v3-manager`

Problem found during final endpoint sweep:
- S11/ns4dca core log grew beyond the manager endpoint's `max_bytes=5242880` cap:

```text
logs/ns4dca-ctl/nautilus/ns4dca-ctl_2026-08-05_074523:695.json 9690083
```

- The file contained startup rows at the head:

```text
RiskEngine INFO READY
RiskEngine INFO Set MAX_ORDER_SUBMIT_SAFETY_RATE ...
NUIBridgeActor INFO READY
```

- The tail-only reader missed those rows once the file exceeded the byte cap, so endpoint queries for `component=RiskEngine` and `component=NUIBridgeActor` returned `0` even though the rows existed.

Implemented fix:
- Replaced tail-only `_read_file_tail()` with `_read_file_window()` in `/home/neelesh/NT-V3/nui/manager/routers/strategies.py`.
- Large files now use the same byte budget but sample both:
  - the head, where startup config and component initialization rows live;
  - the tail, where recent operational rows live.

Regression:
- Added `/home/neelesh/NT-V3/tests/test_core_log_query.py::test_core_log_reader_samples_head_and_tail_for_large_files`.
- Red/green evidence:
  - Before patch: test failed with `assert [] == ['RiskEngine']`.
  - After patch: `7 passed in 0.56s` for `tests/test_core_log_query.py`.

Deployment verification:
- Rebuilt `nt-v3-manager:latest` and recreated only `nt-v3-manager`.
- Authenticated cross-strategy sweep after rebuild:

```text
s8_elliotv5ho_5m_binance_nt risk=7 bridge=10 safety-rate=1 unredacted_sensitive_value=False
s3_machete_v8b_binance_nt risk=7 bridge=10 safety-rate=1 unredacted_sensitive_value=False
s4_ralli_v1_binance_nt risk=7 bridge=10 safety-rate=1 unredacted_sensitive_value=False
s5_elliotv5ho_30m_binance_nt risk=7 bridge=10 safety-rate=1 unredacted_sensitive_value=False
at_v11_ho_binance_nt risk=7 bridge=10 safety-rate=1 unredacted_sensitive_value=False
ns4dca_ctl_binance_nt risk=7 bridge=10 safety-rate=1 unredacted_sensitive_value=False
```

### TICKET LOG-009: Core Log Rotation/Retention Validation

Status: Implemented and validated with a controlled non-live Nautilus logger probe

Official Nautilus contract checked:
- Size rotation is enabled with `log_file_max_size`.
- Backup cleanup is controlled with `log_file_max_backup_count`.
- Date rotation is the default naming behavior when no size limit and no custom `log_file_name` are configured.
- In NT-V3 live configs, every active strategy uses both `log_file_name` and `log_file_max_size`, so size-based rotation is the applicable mode and date-boundary rotation is not the active runtime path.

Active config evidence:
- S3/S4/S5/S6/S8/S11 configs all set:
  - `log_file_format: json`
  - `log_directory: /app/logs/nautilus`
  - `log_file_name: <strategy alias>`
  - `log_file_max_size: 104857600`
  - `log_file_max_backup_count: 10`
  - `clear_log_file: false`

Controlled core rotation probe:
- Added `/home/neelesh/NT-V3/tests/test_nautilus_core_log_rotation.py`.
- The test initializes the real Nautilus Rust-backed logger in a subprocess with:
  - `file_format="json"`
  - `max_file_size=2048`
  - `max_backup_count=2`
  - `file_name="rotation-probe"`
- It emits enough DEBUG rows to force rotation, drops the `LogGuard` to flush, then verifies:
  - multiple retained files exist;
  - retained files use the local runtime JSON suffix (`.json`);
  - retention is bounded to active file plus configured backups (`<= 3` files for `max_backup_count=2`);
  - retained rows parse as JSON and contain `component=RotationProbe`, `level=DEBUG`.

Manager rotated-file query guard:
- Added `/home/neelesh/NT-V3/tests/test_core_log_query.py::test_core_log_reader_samples_multiple_rotated_files_within_budget`.
- The regression failed before the fix because the manager spent the entire byte budget on the newest rotated file and missed startup rows in an older retained file.
- `/home/neelesh/NT-V3/nui/manager/routers/strategies.py::_read_core_json_logs` now distributes the bounded read window across up to the newest ten retained JSON/JSONL files and still applies head/tail sampling per file.

Verification:

```text
$ pytest tests/test_nautilus_core_log_rotation.py -q
.                                                                        [100%]
1 passed in 0.91s

$ pytest tests/test_core_log_query.py tests/test_nautilus_core_log_rotation.py -q
.........                                                                [100%]
9 passed in 1.67s
```

Deployment verification:
- Rebuilt and recreated only `nt-v3-manager`.
- Authenticated cross-strategy sweep after rebuild:

```text
s8_elliotv5ho_5m_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s8-elliotv5ho-5m/nautilus unredacted_sensitive_value=False
s3_machete_v8b_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s3-machete-v8b/nautilus unredacted_sensitive_value=False
s4_ralli_v1_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s4-ralli-v1/nautilus unredacted_sensitive_value=False
s5_elliotv5ho_30m_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s5-elliot-v5ho-30m/nautilus unredacted_sensitive_value=False
at_v11_ho_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/at-v11-ho/nautilus unredacted_sensitive_value=False
ns4dca_ctl_binance_nt risk=10 bridge=7 safety-rate=2 dirs=/app/logs/ns4dca-ctl/nautilus unredacted_sensitive_value=False
```

Runtime canary evidence:
- Canary strategy: `nt-v3-s8-elliotv5ho-5m`.
- Restart command:

```bash
FLEET_RESTART_FIRST_SETTLE=45 FLEET_RESTART_HEALTH_TIMEOUT=420 FLEET_RESTART_RATE_MAX_WAIT=120 FLEET_RESTART_RATE_POLL_EVERY=10 \
  bash scripts/fleet-restart.sh --rate-aware nt-v3-s8-elliotv5ho-5m
```

- Restart result: S8 reached `healthy`; other strategy containers retained their prior uptime.
- File created on the host:

```text
logs/s8-elliotv5ho-5m/nautilus/s8-elliotv5ho-5m_2026-08-05_071920:784.json
```

- File contents parse as line-delimited JSON rows with fields including `timestamp`, `level`, `component`, `message`, and `trader_id`.
- Current local core build writes a `.json` suffix for JSON line output; the manager reader accepts both `.json` and `.jsonl`.
- Authenticated NUI endpoint now returns rows for:
  - unfiltered core logs
  - `component=RiskEngine`
  - `component=NUIBridgeActor`
  - `contains=ORDER_SUBMIT_SAFETY_THROTTLER`
  - `client_order_id=O-20260805-062500-NT-S8-75`

Canary fixes applied:
- Added manager read-only mounts in `/home/neelesh/NT-V3/docker-compose.yml`:
  - `./logs:/app/logs:ro`
  - `./strategies.d:/app/strategies.d:ro`
- Added compose regression in `/home/neelesh/NT-V3/tests/test_manager_image_structure.py`.
- Tightened `/core_logs` filtering in `/home/neelesh/NT-V3/nui/manager/routers/strategies.py` so JSON `component` filters match exact `row["component"]` when present.
- Added output redaction for sensitive query/header values such as `signature=...`, `apiKey=...`, and `X-MBX-APIKEY=...` before returning rows to NUI.
- Added backend regressions in `/home/neelesh/NT-V3/tests/test_core_log_query.py`.

Runtime rollout:
- S3 controlled canary passed after the S8 baseline:
  - Strategy/container: `s3_machete_v8b_binance_nt` / `nt-v3-s3-machete-v8b`
  - Runtime file: `/home/neelesh/NT-V3/logs/s3-machete-v8b/nautilus/s3-machete-v8b_2026-08-05_073020:890.json`
  - Authenticated NUI core-log endpoint returned exact `RiskEngine` and `NUIBridgeActor` component rows from `/app/logs/s3-machete-v8b/nautilus`.
  - Redaction check found no `signature=`, `apiKey=`, or `X-MBX-APIKEY=` leakage in endpoint responses.
  - Startup had Binance demo `502 Bad Gateway` report-generation errors, but no observed `-1003`, safety-throttle denial, safety backlog critical/max escalation, or missing risk metadata.
- S4 controlled canary passed:
  - Strategy/container: `s4_ralli_v1_binance_nt` / `nt-v3-s4-ralli-v1`
  - Runtime file: `/home/neelesh/NT-V3/logs/s4-ralli-v1/nautilus/s4-ralli-v1_2026-08-05_073316:225.json`
  - Authenticated NUI core-log endpoint returned exact `RiskEngine` and `NUIBridgeActor` component rows from `/app/logs/s4-ralli-v1/nautilus`.
  - Signed request path values were redacted (`signature=<redacted>`); adversarial endpoint audit found no unredacted `signature`, `apiKey`, or `X-MBX-APIKEY` values.
  - Startup had Binance demo `502 Bad Gateway` report-generation errors, but no observed `-1003`, safety-throttle denial, safety backlog critical/max escalation, or missing risk metadata.
- S5 controlled canary passed:
  - Strategy/container: `s5_elliotv5ho_30m_binance_nt` / `nt-v3-s5-elliot-v5ho-30m`
  - Runtime file: `/home/neelesh/NT-V3/logs/s5-elliot-v5ho-30m/nautilus/s5-elliot-v5ho-30m_2026-08-05_073713:767.json`
  - Authenticated NUI core-log endpoint returned exact `RiskEngine` and `NUIBridgeActor` component rows from `/app/logs/s5-elliot-v5ho-30m/nautilus`.
  - Adversarial endpoint audit found no unredacted `signature`, `apiKey`, or `X-MBX-APIKEY` values.
  - Startup had Binance demo `502 Bad Gateway` report-generation errors, but no observed `-1003`, safety-throttle denial, safety backlog critical/max escalation, or missing risk metadata.
- S6/AT controlled canary passed:
  - Strategy/container: `at_v11_ho_binance_nt` / `nt-v3-at-v11-ho`
  - Runtime file: `/home/neelesh/NT-V3/logs/at-v11-ho/nautilus/at-v11-ho_2026-08-05_073948:405.json`
  - Authenticated NUI core-log endpoint returned exact `RiskEngine` and `NUIBridgeActor` component rows from `/app/logs/at-v11-ho/nautilus`.
  - Adversarial endpoint audit found no unredacted `signature`, `apiKey`, or `X-MBX-APIKEY` values.
  - Restart teardown had DataClient mark-price unsubscribe errors and startup had Binance demo `502 Bad Gateway` report-generation errors, but no observed `-1003`, safety-throttle denial, safety backlog critical/max escalation, or missing risk metadata.
- S11/ns4dca controlled canary passed after LOG-007 fix:
  - Strategy/container: `ns4dca_ctl_binance_nt` / `nt-v3-ns4dca-ctl`
  - Runtime files:
    - Initial: `/home/neelesh/NT-V3/logs/ns4dca-ctl/nautilus/ns4dca-ctl_2026-08-05_074224:175.json`
    - Post-fix: `/home/neelesh/NT-V3/logs/ns4dca-ctl/nautilus/ns4dca-ctl_2026-08-05_074523:695.json`
  - Authenticated NUI core-log endpoint returned exact `RiskEngine` and `NUIBridgeActor` component rows from `/app/logs/ns4dca-ctl/nautilus`.
  - Adversarial endpoint audit found no unredacted `signature`, `apiKey`, or `X-MBX-APIKEY` values.
  - Initial canary found the LOG-007 spot/futures subscription bug; post-fix restart removed the invalid futures-index subscription and kept S11 healthy.
  - No observed `-1003`, safety-throttle denial, safety backlog critical/max escalation, or missing risk metadata.
- Rotation/retention controlled validation passed under LOG-009:
  - Real Nautilus logger size rotation was forced in a non-live subprocess.
  - Backup retention was bounded to active file plus configured backups.
  - Manager `/core_logs` now queries across retained rotated files within the bounded byte window.
  - UTC date-boundary rotation is not the active NT-V3 mode because the live configs set both `log_file_name` and `log_file_max_size`; size-based rotation applies.

## Incident Presets

Normal:

```yaml
nt:
  logging:
    log_level: INFO
    log_level_file: DEBUG
    log_component_levels:
      RiskEngine: INFO
      ExecEngine: INFO
      Portfolio: INFO
      DataEngine: WARNING
```

Risk incident:

```yaml
nt:
  logging:
    log_level: INFO
    log_level_file: DEBUG
    log_component_levels:
      RiskEngine: DEBUG
      ExecEngine: DEBUG
      Portfolio: DEBUG
      DataEngine: WARNING
```

Focused component-only incident:

```yaml
nt:
  logging:
    log_level: WARNING
    log_level_file: DEBUG
    log_components_only: true
    log_component_levels:
      RiskEngine: DEBUG
      Portfolio: INFO
```

Emergency env override, canary only:

```bash
NAUTILUS_LOG='stdout=Info;fileout=Debug;RiskEngine=Debug;Portfolio=Info'
```

## Verification Evidence To Record

For this development pass, record evidence under:

```text
/home/neelesh/NT-V3/docs/sys_docs/_forensics/2026-08-04/risk-engine-core-integration/logging/
```

Required evidence:
- Official docs URLs checked.
- Local `LoggingConfig` and kernel initialization snippets.
- Focused pytest command output.
- Git diff summary for touched files.
