# Nautilus Core Logging Integration Evidence

Date: 2026-08-05

## Official Docs Checked

- https://nautilustrader.io/docs/latest/concepts/logging/
- https://nautilustrader.io/docs/latest/concepts/live/

Verified documentation points:
- `LoggingConfig` supports stdout/file level split, JSON file format, log directory/name, rotation, colors, component levels, components-only mode, `print_config`, `use_tracing`, `use_pyo3`, and `clear_log_file`.
- `NAUTILUS_LOG` supports emergency component/module filtering, with module-path filtering for Rust only.
- `use_tracing=True` initializes tracing output separately from Nautilus log files and uses `RUST_LOG`.
- Live `shutdown_on_error` observes Rust `log` records, not arbitrary Python logging calls.

## Local Code Evidence

Nautilus core config:
- `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/common/config.py`
- `LoggingConfig` fields verified locally: `log_level`, `log_level_file`, `log_directory`, `log_file_name`, `log_file_format`, `log_file_max_size`, `log_file_max_backup_count`, `log_colors`, `log_component_levels`, `log_components_only`, `bypass_logging`, `print_config`, `use_tracing`, `use_pyo3`, `clear_log_file`.

Nautilus kernel:
- `/home/neelesh/NT-V3/nautilus_core/nautilus_trader/system/kernel.py`
- Kernel passes the same fields into either `nautilus_pyo3.init_logging(...)` or `init_logging(...)`.
- Kernel raises for `bypass_logging=True` in live context.
- Kernel initializes tracing when `logging.use_tracing` is true and tracing is not already initialized.

NT-V3 strategy runner:
- `/home/neelesh/Nautilus_Strategies/strategies/run.py`
- Added `_build_logging_config_values(nt_cfg)` to map `nt.logging` and legacy `nt.log_level` / `nt.log_component_levels` into `LoggingConfig` kwargs.
- `build_trading_node()` now constructs `LoggingConfig(**logging_values)` once.

## Files Changed In This Pass

NT-V3:
- `/home/neelesh/NT-V3/docs/TICKET_2026_08_05_NAUTILUS_CORE_LOGGING_INTEGRATION.md`
- `/home/neelesh/NT-V3/docs/sys_docs/_forensics/2026-08-04/risk-engine-core-integration/logging/EVIDENCE.md`
- `/home/neelesh/NT-V3/strategies.d/README.md`
- `/home/neelesh/NT-V3/nui/manager/routers/strategies.py`
- `/home/neelesh/NT-V3/nui/sdk/structured_logging.py`
- `/home/neelesh/NT-V3/nui/sdk/client.py`
- `/home/neelesh/NT-V3/tests/test_core_log_query.py`
- `/home/neelesh/NT-V3/tests/test_sdk_structured_command_logging.py`

Nautilus_Strategies:
- `/home/neelesh/Nautilus_Strategies/strategies/run.py`
- `/home/neelesh/Nautilus_Strategies/tests/test_runner_nt_core_build_mode.py`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/structured_logging.py`
- `/home/neelesh/Nautilus_Strategies/tests/test_structured_logging.py`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/command_projection.py`
- `/home/neelesh/Nautilus_Strategies/tests/test_command_projection.py`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/services/order_log_service.py`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/tests/test_order_log_service.py`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/fill_handlers.py`
- `/home/neelesh/Nautilus_Strategies/strategies/shared/tests/test_fill_handlers.py`
- `/home/neelesh/Nautilus_Strategies/strategies/S3/S3_MacheteV8b_Binance/strategy_config.yaml`
- `/home/neelesh/Nautilus_Strategies/strategies/S4/S4_RalliV1_Binance/strategy_config.yaml`
- `/home/neelesh/Nautilus_Strategies/strategies/S5/S5_ElliotV5HO_30m_Binance/strategy_config.yaml`
- `/home/neelesh/Nautilus_Strategies/strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/at_v11_ho_nt_config.yaml`
- `/home/neelesh/Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml`
- `/home/neelesh/Nautilus_Strategies/strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml`

## Verification Commands

Runner focused tests:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_runner_nt_core_build_mode.py -q
...............................................                          [100%]
47 passed in 0.58s
```

Active YAML logging contract validation:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ python3 - <<'PY'
... load six active strategy YAMLs and call _build_logging_config_values(...)
... assert INFO stdout, DEBUG JSON file logs, /app/logs/nautilus, rotation,
... colors disabled, and component filters for RiskEngine/ExecEngine/Portfolio/DataEngine/NUIBridgeActor
PY
OK strategies/S3/S3_MacheteV8b_Binance/strategy_config.yaml -> s3-machete-v8b
OK strategies/S4/S4_RalliV1_Binance/strategy_config.yaml -> s4-ralli-v1
OK strategies/S5/S5_ElliotV5HO_30m_Binance/strategy_config.yaml -> s5-elliot-v5ho-30m
OK strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/at_v11_ho_nt_config.yaml -> at-v11-ho
OK strategies/S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml -> s8-elliotv5ho-5m
OK strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml -> ns4dca-ctl
```

Active compose overlay mount validation:

```text
$ cd /home/neelesh/NT-V3
$ for f in /home/neelesh/NT-V3/strategies.d/*.yml; do ...; done
OK at-v11-ho.yml
OK ns4dca-ctl.yml
OK s3-machete-v8b.yml
OK s4-ralli-v1.yml
OK s5-elliot-v5ho-30m.yml
OK s8-elliotv5ho-5m.yml
```

Structured logging helper tests:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_structured_logging.py tests/test_runner_nt_core_build_mode.py -q
...................................................                      [100%]
51 passed in 0.79s
```

CommandProjection structured logging red check:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_command_projection.py::test_projection_logs_structured_order_projection_failure tests/test_command_projection.py::test_projection_logs_structured_position_projection_failure -q
FF                                                                       [100%]
FAILED tests/test_command_projection.py::test_projection_logs_structured_order_projection_failure
FAILED tests/test_command_projection.py::test_projection_logs_structured_position_projection_failure
```

CommandProjection structured logging green check:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_command_projection.py::test_projection_logs_structured_order_projection_failure tests/test_command_projection.py::test_projection_logs_structured_position_projection_failure tests/test_structured_logging.py -q
......                                                                   [100%]
6 passed in 0.06s
```

CommandProjection full focused regression:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_command_projection.py -q
...................................................................      [100%]
67 passed in 0.06s
```

SDK command-loop structured logging red check:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_sdk_structured_command_logging.py -q
FF                                                                       [100%]
FAILED tests/test_sdk_structured_command_logging.py::test_poll_and_dispatch_logs_structured_command_success
FAILED tests/test_sdk_structured_command_logging.py::test_poll_and_dispatch_logs_structured_command_exception
```

SDK command-loop structured logging green check:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_sdk_structured_command_logging.py -q
..                                                                       [100%]
2 passed in 0.07s
```

OrderLogService structured logging red check:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest strategies/shared/tests/test_order_log_service.py -q
FF                                                                       [100%]
FAILED strategies/shared/tests/test_order_log_service.py::test_order_log_service_emits_structured_order_event
FAILED strategies/shared/tests/test_order_log_service.py::test_order_log_service_emits_structured_order_denial
```

OrderLogService structured logging green check:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest strategies/shared/tests/test_order_log_service.py strategies/shared/tests/test_forwarders.py -q
.......................................                                  [100%]
39 passed in 0.05s
```

Fill-handler structured logging red check:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest strategies/shared/tests/test_fill_handlers.py::test_resolve_close_pnl_warns_on_divergence_above_05_percent strategies/shared/tests/test_fill_handlers.py::test_handle_entry_fill_cache_order_none_logs_error_and_returns_none strategies/shared/tests/test_fill_handlers.py::test_handle_rejection_clears_pending_and_notifies strategies/shared/tests/test_fill_handlers.py::test_handle_cancel_or_expire_clears_pending_without_notifying strategies/shared/tests/test_fill_handlers.py::test_n13_rejection_clears_stuck_positions_canon_on_entry_rejection strategies/shared/tests/test_fill_handlers.py::test_p7e_hook_exception_caught_and_rest_of_cleanup_runs strategies/shared/tests/test_fill_handlers.py::test_handle_exit_fill_no_metadata_returns_none_no_metadata_source -q
FFFFFFF                                                                  [100%]
FAILED strategies/shared/tests/test_fill_handlers.py::test_resolve_close_pnl_warns_on_divergence_above_05_percent
FAILED strategies/shared/tests/test_fill_handlers.py::test_handle_entry_fill_cache_order_none_logs_error_and_returns_none
FAILED strategies/shared/tests/test_fill_handlers.py::test_handle_rejection_clears_pending_and_notifies
FAILED strategies/shared/tests/test_fill_handlers.py::test_handle_cancel_or_expire_clears_pending_without_notifying
FAILED strategies/shared/tests/test_fill_handlers.py::test_n13_rejection_clears_stuck_positions_canon_on_entry_rejection
FAILED strategies/shared/tests/test_fill_handlers.py::test_p7e_hook_exception_caught_and_rest_of_cleanup_runs
FAILED strategies/shared/tests/test_fill_handlers.py::test_handle_exit_fill_no_metadata_returns_none_no_metadata_source
```

Fill-handler structured logging green checks:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest strategies/shared/tests/test_fill_handlers.py::test_resolve_close_pnl_warns_on_divergence_above_05_percent strategies/shared/tests/test_fill_handlers.py::test_handle_entry_fill_cache_order_none_logs_error_and_returns_none strategies/shared/tests/test_fill_handlers.py::test_handle_rejection_clears_pending_and_notifies strategies/shared/tests/test_fill_handlers.py::test_handle_cancel_or_expire_clears_pending_without_notifying strategies/shared/tests/test_fill_handlers.py::test_n13_rejection_clears_stuck_positions_canon_on_entry_rejection strategies/shared/tests/test_fill_handlers.py::test_p7e_hook_exception_caught_and_rest_of_cleanup_runs strategies/shared/tests/test_fill_handlers.py::test_handle_exit_fill_no_metadata_returns_none_no_metadata_source -q
.......                                                                  [100%]
7 passed in 0.04s

$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest strategies/shared/tests/test_fill_handlers.py -q
..........................................................               [100%]
58 passed in 0.20s
```

Manager core-log query tests:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_core_log_query.py -q
....                                                                     [100%]
4 passed in 0.37s
```

Focused cross-repo regression checks:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_structured_logging.py tests/test_command_projection.py strategies/shared/tests/test_order_log_service.py strategies/shared/tests/test_forwarders.py tests/test_runner_nt_core_build_mode.py -q
........................................................................ [ 45%]
........................................................................ [ 91%]
.............                                                            [100%]
157 passed in 0.26s

$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_structured_logging.py tests/test_command_projection.py strategies/shared/tests/test_order_log_service.py strategies/shared/tests/test_forwarders.py strategies/shared/tests/test_fill_handlers.py tests/test_runner_nt_core_build_mode.py -q
........................................................................ [ 33%]
........................................................................ [ 66%]
.......................................................................  [100%]
215 passed in 0.40s

$ cd /home/neelesh/NT-V3
$ pytest tests/test_sdk_structured_command_logging.py tests/test_core_log_query.py tests/test_sdk_operator_retry.py tests/test_sdk_command_lifecycle_helpers.py -q
..........................................                               [100%]
42 passed in 1.13s
```

Syntax check:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ python3 -m py_compile strategies/shared/structured_logging.py strategies/shared/nui_bridge_actor.py strategies/shared/command_projection.py strategies/shared/services/order_log_service.py
# exit 0

$ cd /home/neelesh/Nautilus_Strategies
$ python3 -m py_compile strategies/shared/fill_handlers.py strategies/shared/structured_logging.py strategies/shared/command_projection.py strategies/shared/services/order_log_service.py
# exit 0

$ cd /home/neelesh/NT-V3
$ python3 -m py_compile nui/sdk/structured_logging.py nui/sdk/client.py nui/manager/routers/strategies.py
# exit 0
```

Diff whitespace checks:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ git diff --check -- strategies/shared/structured_logging.py strategies/shared/nui_bridge_actor.py strategies/shared/command_projection.py strategies/shared/services/order_log_service.py tests/test_structured_logging.py tests/test_command_projection.py strategies/shared/tests/test_order_log_service.py tests/test_runner_nt_core_build_mode.py
# exit 0

$ cd /home/neelesh/Nautilus_Strategies
$ git diff --check -- strategies/shared/fill_handlers.py strategies/shared/tests/test_fill_handlers.py strategies/shared/structured_logging.py strategies/shared/command_projection.py strategies/shared/services/order_log_service.py tests/test_structured_logging.py tests/test_command_projection.py strategies/shared/tests/test_order_log_service.py tests/test_runner_nt_core_build_mode.py
# exit 0

$ cd /home/neelesh/NT-V3
$ git diff --check -- nui/sdk/structured_logging.py nui/sdk/client.py nui/manager/routers/strategies.py tests/test_sdk_structured_command_logging.py tests/test_core_log_query.py docs/TICKET_2026_08_05_NAUTILUS_CORE_LOGGING_INTEGRATION.md docs/sys_docs/_forensics/2026-08-04/risk-engine-core-integration/logging/EVIDENCE.md strategies.d/README.md
# exit 0
```

## Runtime Boundary Not Exercised

No containers were rebuilt or restarted. Runtime creation of actual Nautilus JSONL files under `/app/logs/nautilus` remains a canary verification step after the operator permits restart/redeploy.

## NUI Display Integration Audit

Date: 2026-08-05

User question:
- Is NUI integrated with the correct logging mechanism?
- Add NUI integration and proper display details to the ticket document with evidence, real snippets, and locations.

Conclusion:
- Backend/source integration is partially correct: NT-V3 now has a manager endpoint that reads Nautilus core JSON/JSONL files from the per-strategy `/logs/<overlay>/nautilus` directory.
- Frontend display integration is not complete: the NUI "Live logs" panel still reads the UI/SDK `nui_logs` stream from Postgres/SSE and does not call `/api/v1/strategies/{sid}/core_logs`.

Official docs checked:
- https://nautilustrader.io/docs/latest/concepts/logging/

Relevant official contract:
- NautilusTrader uses a Rust-backed async logging subsystem for Python/Nautilus components.
- `LoggingConfig` supports `log_level`, `log_level_file`, `log_directory`, `log_file_name`, `log_file_format="json"`, rotation, `log_component_levels`, and `log_components_only`.
- JSON file logging produces `.jsonl` files for durable aggregation/querying.
- `tracing` output is separate from Nautilus log files and should not be treated as the canonical core-log display source.

Backend code evidence:

```text
$ cd /home/neelesh/NT-V3
$ rg -n "core_logs" nui/manager/routers tests; printf 'exit=%s\n' "$?"
nui/manager/routers/strategies.py:870:@router.get("/strategies/{sid}/core_logs")
nui/manager/routers/strategies.py:871:def get_core_logs(
exit=0
```

Core log filter keys:

```text
$ nl -ba nui/manager/routers/strategies.py | sed -n '100,109p'
   100	_CORE_LOG_FILTER_KEYS = (
   101	    "component",
   102	    "command_id",
   103	    "client_order_id",
   104	    "venue_order_id",
   105	    "position_id",
   106	    "instrument_id",
   107	    "level",
   108	    "contains",
   109	)
```

Core log endpoint:

```text
$ nl -ba nui/manager/routers/strategies.py | sed -n '870,912p'
   870	@router.get("/strategies/{sid}/core_logs")
   871	def get_core_logs(
   872	    limit: int = Query(200, ge=1, le=1000),
   873	    max_bytes: int = Query(1048576, ge=4096, le=5242880),
   874	    component: Optional[str] = Query(None),
   875	    command_id: Optional[str] = Query(None),
   876	    client_order_id: Optional[str] = Query(None),
   877	    venue_order_id: Optional[str] = Query(None),
   878	    position_id: Optional[str] = Query(None),
   879	    instrument_id: Optional[str] = Query(None),
   880	    level: Optional[str] = Query(None),
   881	    contains: Optional[str] = Query(None),
   882	    sid: str = Depends(_check_strategy_exists_local),
   883	):
   884	    filters = {
   885	        key: value for key, value in {
   886	            "component": component,
   887	            "command_id": command_id,
   888	            "client_order_id": client_order_id,
   889	            "venue_order_id": venue_order_id,
   890	            "position_id": position_id,
   891	            "instrument_id": instrument_id,
   892	            "level": level,
   893	            "contains": contains,
   894	        }.items()
   895	        if value
   896	    }
   897	    unknown_filters = sorted(set(filters) - set(_CORE_LOG_FILTER_KEYS))
   898	    if unknown_filters:
   899	        raise HTTPException(422, f"Invalid core log filters: {unknown_filters}")
   900
   901	    log_dir = _resolve_core_log_dir(sid)
   902	    rows = _read_core_json_logs(
   903	        log_dir,
   904	        limit=limit,
   905	        max_bytes=max_bytes,
   906	        filters=filters,
   907	    )
   908	    return {
   909	        "logs": rows,
   910	        "log_count": len(rows),
   911	        "log_dir": str(log_dir),
   912	    }
```

Frontend negative evidence:

```text
$ cd /home/neelesh/NT-V3
$ rg -n "core_logs|Core logs|Nautilus core" nui/manager/static/v3/components nui/manager/static/v3/data; printf 'exit=%s\n' "$?"
exit=1
```

Current NUI log source evidence:

```text
$ nl -ba nui/sdk/client.py | sed -n '902,926p'
   902	    def log(self, level: str, message: str):
   903	        """
   904	        level: INFO | WARN | ERROR | DEBUG
   905	        Ring buffer: only the most recent log_buffer_size entries are kept per strategy.
   906	        """
   907	        with self._lock:
   908	            conn = self._conn()
   909	            conn.execute(
   910	                "INSERT INTO nui_logs (strategy_id, ts, level, message) VALUES (?,?,?,?)",
   911	                # T-P2-05: timestamptz (nui_logs.ts)
   912	                (self.strategy_id, datetime.now(timezone.utc), level.upper(), message)
   913	            )
```

```text
$ nl -ba nui/manager/background.py | sed -n '113,128p'
   113	                new_logs = conn.execute(
   114	                    "SELECT * FROM nui_logs WHERE id > ? ORDER BY id LIMIT 50",
   115	                    (_last_log_id,),
   116	                ).fetchall()
   117	                for log_row in new_logs:
   118	                    # T-P2-05: nui_logs.ts is timestamptz post-migration 005 →
   119	                    # datetime; the SSE JSON encoder (_sse_json_default) only handles
   120	                    # Decimal and raises TypeError otherwise, which would kill the
   121	                    # whole event stream. Launder ts to float epoch seconds (also keeps
   122	                    # nt_data.js _normalizeLogRow's numeric branch working).
   123	                    _lr = dict(log_row)
   124	                    _ts = _lr.get("ts")
   125	                    if hasattr(_ts, "timestamp"):
   126	                        _lr["ts"] = _ts.timestamp()
   127	                    _mgr._broadcast_sse("log", _lr)
   128	                    _last_log_id = log_row["id"]
```

```text
$ nl -ba nui/manager/static/v3/components/v3_app.jsx | sed -n '2160,2171p'
  2160	function LogsTable({defaultStrat}={}){
  2161	  const [lv,setLv] = useState("all");
  2162	  const [strat,setStrat] = useState(defaultStrat || "all");
  2163	  const [q,setQ] = useState("");
  2164	  // Item 46/48: re-seed the buffer on mount so navigating to Logs from
  2165	  // another tab shows historical context, not an empty list waiting for
  2166	  // the next SSE push (3-min gap between heartbeats).
  2167	  useEffect(() => {
  2168	    if (window.NTBus && NTBus.refreshLogs) NTBus.refreshLogs();
  2169	  }, []);
  2170	  const liveRows = NTData._logBuffer || [];
  2171	  const rows = useMemo(()=>liveRows.filter(r => (lv==="all"||r.lv===lv) && (strat==="all"||r.strat===strat) && (!q||r.msg.toLowerCase().includes(q.toLowerCase()))),[lv,strat,q,liveRows]);
```

Ticket updated:
- `/home/neelesh/NT-V3/docs/TICKET_2026_08_05_NAUTILUS_CORE_LOGGING_INTEGRATION.md`
- Added `TICKET LOG-006: NUI Core Log Display Integration`.
- Documented required data-layer API call, `CoreLogsTable`, filters, columns, cross-links, and acceptance criteria.

Verification after documentation update:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_core_log_query.py -q
....                                                                     [100%]
4 passed in 0.34s
```

Note:
- The two documentation files are currently untracked in git, so `git diff --check -- <docs>` has no tracked baseline to inspect.
- Direct content inspection verified LOG-006 and this evidence section are present.

## LOG-006 NUI Core Log Display Implementation And Deployment

Date: 2026-08-05

Files changed:
- `/home/neelesh/NT-V3/nui/manager/static/v3/data/nt_data.js`
- `/home/neelesh/NT-V3/nui/manager/static/v3/components/v3_app.jsx`
- `/home/neelesh/NT-V3/nui/manager/static/v3/dist/v3_app.js`
- `/home/neelesh/NT-V3/tests/test_nui_core_log_display.py`
- `/home/neelesh/NT-V3/tests/test_ntv3_cli_deploy.py`
- `/home/neelesh/NT-V3/tests/test_log_dirs_match_strategies.py`

TDD red check:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_nui_core_log_display.py -q
FFF                                                                      [100%]
FAILED tests/test_nui_core_log_display.py::test_data_layer_fetches_core_logs_from_strategy_endpoint
FAILED tests/test_nui_core_log_display.py::test_logs_reports_page_has_separate_core_logs_tab_and_table
FAILED tests/test_nui_core_log_display.py::test_compiled_bundle_contains_core_logs_display
3 failed in 0.05s
```

Source green before bundle rebuild:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_nui_core_log_display.py -q
..F                                                                      [100%]
FAILED tests/test_nui_core_log_display.py::test_compiled_bundle_contains_core_logs_display
1 failed, 2 passed in 0.04s
```

Frontend build:

```text
$ cd /home/neelesh/NT-V3/nui/manager/static/v3
$ npm run build
Successfully compiled 2 files with Babel (679ms).
```

Focused frontend/backend green check:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_nui_core_log_display.py tests/test_frontend_build.py tests/test_int006_no_mock_logs.py tests/test_core_log_query.py -q
.............s..........                                                 [100%]
23 passed, 1 skipped in 0.45s
```

Broader deployment/NUI/risk-log slice:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_nui_core_log_display.py tests/test_frontend_build.py tests/test_int006_no_mock_logs.py tests/test_core_log_query.py tests/test_sdk_structured_command_logging.py tests/test_sdk_operator_retry.py tests/test_sdk_command_lifecycle_helpers.py tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py tests/test_log_dirs_match_strategies.py -q
.............s.......................................................... [ 81%]
................                                                         [100%]
87 passed, 1 skipped in 1.75s
```

Cross-repo strategy logging/risk focused regression:

```text
$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_structured_logging.py tests/test_command_projection.py strategies/shared/tests/test_order_log_service.py strategies/shared/tests/test_forwarders.py strategies/shared/tests/test_fill_handlers.py tests/test_runner_nt_core_build_mode.py -q
........................................................................ [ 33%]
........................................................................ [ 66%]
.......................................................................  [100%]
215 passed in 0.39s
```

Deployment readiness checks:

```text
$ cd /home/neelesh/NT-V3
$ docker compose config --quiet
# exit 0

$ docker compose build manager
Image nt-v3-manager:latest Built

$ docker compose up -d --no-deps manager
Container nt-v3-manager Recreated
Container nt-v3-manager Started
```

Post-deploy verification:

```text
$ docker inspect nt-v3-manager --format '{{.State.Status}} {{.State.Health.Status}} {{.Config.Image}} {{.Image}}'
running healthy nt-v3-manager:latest sha256:f7b7b45c9a288b3f20e07075232feee54979c6d969e7219e2a4fb21b85105a4a

$ docker exec nt-v3-manager sh -lc "grep -n 'Core logs\|fetchCoreLogs\|No Nautilus core logs found' /app/nui/manager/static/v3/dist/v3_app.js | head -20"
2131:  React.createElement("button", { className: tab === "core_logs" ? "on" : "", onClick: () => setTab("core_logs") }, "Core logs"), /*#__PURE__*/
2210:    if (!sid || !NTBus.fetchCoreLogs) return;
2213:    NTBus.fetchCoreLogs(sid, filters()).
2216:      if (NTBus.toast) NTBus.toast("Core logs", String(e && e.message || e), "warn");
2267:  rows.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "10", style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, error || "No Nautilus core logs found for this filter."))

$ curl -fsS http://127.0.0.1:8096/api/v1/healthz
{"ok":true,"pg_poll_age_s":0.6}

$ curl -fsS http://127.0.0.1:8096/api/v1/ping
{"status":"pong"}

$ curl -fsS http://127.0.0.1:8096/static/v3/dist/v3_app.js | rg -n "Core logs|fetchCoreLogs|No Nautilus core logs found" | head -20
2131:  React.createElement("button", { className: tab === "core_logs" ? "on" : "", onClick: () => setTab("core_logs") }, "Core logs"), /*#__PURE__*/
2210:    if (!sid || !NTBus.fetchCoreLogs) return;
2213:    NTBus.fetchCoreLogs(sid, filters()).
2216:      if (NTBus.toast) NTBus.toast("Core logs", String(e && e.message || e), "warn");
2267:  rows.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "10", style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, error || "No Nautilus core logs found for this filter."))
```

Runtime boundary:
- Recreated only `nt-v3-manager`.
- Strategy containers were not rebuilt or restarted; their uptime remained 16-17 hours after the manager deployment.
- Actual strategy-side Nautilus JSONL file generation remains the next canary after a controlled strategy restart.

## S8 Runtime Core-Log Canary

Date: 2026-08-05

Canary target:
- `nt-v3-s8-elliotv5ho-5m`
- Strategy ID: `s8_elliotv5ho_5m_binance_nt`
- Host log path: `/home/neelesh/NT-V3/logs/s8-elliotv5ho-5m/nautilus`

Preflight:

```text
$ find logs/s8-elliotv5ho-5m -maxdepth 4 -type f \( -name '*.jsonl' -o -name '*.json' -o -name '*.log' \) -printf '%p %s %TY-%Tm-%TdT%TH:%TM:%TS\n' | sort
# no output

$ curl -sS 'http://127.0.0.1:8096/api/v1/strategies/s8_elliotv5ho_5m_binance_nt/core_logs?limit=5&max_bytes=65536' -D - | sed -n '1,80p'
HTTP/1.1 401 Unauthorized
{"detail":"Missing token"}
```

Controlled restart:

```text
$ FLEET_RESTART_FIRST_SETTLE=45 FLEET_RESTART_HEALTH_TIMEOUT=420 FLEET_RESTART_RATE_MAX_WAIT=120 FLEET_RESTART_RATE_POLL_EVERY=10 bash scripts/fleet-restart.sh --rate-aware nt-v3-s8-elliotv5ho-5m
fleet-restart: 1 container(s), gap=150s, first-settle=45s, rate-aware (threshold=1000, max-wait=120s)
  targets:
    - nt-v3-s8-elliotv5ho-5m

  [rate-aware] fut=200/w=431 spot=200/w=201 (max=431<1000) → proceeding with nt-v3-s8-elliotv5ho-5m

[1/1] restart nt-v3-s8-elliotv5ho-5m ...
  first-settle: 45s
  polling health... HEALTHY
  imports OK

=== fleet-restart summary ===
nt-v3-s8-elliotv5ho-5m     Up 46 seconds (healthy)
...
All 1 container(s) reached healthy.
```

Runtime file evidence:

```text
$ find logs/s8-elliotv5ho-5m/nautilus -maxdepth 1 -type f -printf '%f %s %TY-%Tm-%TdT%TH:%TM:%TS\n' | sort
s8-elliotv5ho-5m_2026-08-05_071920:784.json 2722777 2026-08-05T11:20:30.6583195630

$ python3 - <<'PY'
... parse first five lines with json.loads(...)
file logs/s8-elliotv5ho-5m/nautilus/s8-elliotv5ho-5m_2026-08-05_071920:784.json
size 2722777
0 ['color', 'component', 'level', 'message', 'timestamp', 'trader_id'] INFO TradingNode =================================================================
1 ['color', 'component', 'level', 'message', 'timestamp', 'trader_id'] INFO TradingNode  NAUTILUS TRADER - Automated Algorithmic Trading Platform
2 ['color', 'component', 'level', 'message', 'timestamp', 'trader_id'] INFO TradingNode  by Nautech Systems Pty Ltd.
3 ['color', 'component', 'level', 'message', 'timestamp', 'trader_id'] INFO TradingNode  Copyright (C) 2015-2026. All rights reserved.
4 ['color', 'component', 'level', 'message', 'timestamp', 'trader_id'] INFO TradingNode =================================================================
parsed_rows 5
```

Initial NUI query gap found:

```text
$ authenticated GET /api/v1/strategies/s8_elliotv5ho_5m_binance_nt/core_logs?limit=5&max_bytes=1048576
log_count=0
log_dir=/app/logs/s8_elliotv5ho_5m_binance_nt/nautilus
```

Root cause:
- `nt-v3-manager` did not mount host `./logs` or `./strategies.d`.
- The manager endpoint could not read runtime-created strategy files or map strategy IDs through overlay labels.

Fix:
- Added to `docker-compose.yml` manager volumes:
  - `./logs:/app/logs:ro`
  - `./strategies.d:/app/strategies.d:ro`
- Added regression: `tests/test_manager_image_structure.py::test_compose_manager_mounts_core_log_sources_readonly`.
- Recreated only `nt-v3-manager`.

Post-mount verification:

```text
$ docker inspect nt-v3-manager --format '{{.State.Status}} {{.State.Health.Status}} {{range .Mounts}}{{println .Source "->" .Destination "(" .RW ")"}}{{end}}'
running healthy
/home/neelesh/NT-V3/strategies.d -> /app/strategies.d ( false )
/home/neelesh/NT-V3/logs -> /app/logs ( false )

$ docker exec nt-v3-manager sh -lc "ls -l /app/logs/s8-elliotv5ho-5m/nautilus | tail -5 && ls -l /app/strategies.d/s8-elliotv5ho-5m.yml"
total 2744
-rw-r--r-- 1 nautilusui nautilusui 2809776 Aug  5 07:22 s8-elliotv5ho-5m_2026-08-05_071920:784.json
-rw-rw-r-- 1 nautilusui nautilusui 3845 Jul 14 06:15 /app/strategies.d/s8-elliotv5ho-5m.yml
```

Filter-quality issue found and fixed:
- `component=RiskEngine` initially matched a `MessageBus` row whose message mentioned `RiskEngine`.
- Fixed `_row_matches_filters` so JSON fields match exactly when present; raw text keeps `key=value` fallback.
- Added regression: `tests/test_core_log_query.py::test_core_log_component_filter_is_exact_for_json_rows`.

Response redaction issue found and fixed:
- Generic core-log query output included signed Binance request URLs with `signature=...`.
- Added redaction for `signature=...`, `apiKey=...`, and `X-MBX-APIKEY=...` before returning rows.
- Added regression: `tests/test_core_log_query.py::test_core_log_reader_redacts_sensitive_query_values`.

Final authenticated endpoint verification:

```text
$ authenticated GET /api/v1/strategies/s8_elliotv5ho_5m_binance_nt/core_logs?limit=5&max_bytes=1048576
log_count=5 log_dir=/app/logs/s8-elliotv5ho-5m/nautilus leaked_signature=False

$ authenticated GET /api/v1/strategies/s8_elliotv5ho_5m_binance_nt/core_logs?limit=3&max_bytes=5242880&component=RiskEngine
log_count=3 log_dir=/app/logs/s8-elliotv5ho-5m/nautilus leaked_signature=False
  INFO RiskEngine ... :: Set MAX_ORDER_MODIFY_RATE: 30/00:00:01

$ authenticated GET /api/v1/strategies/s8_elliotv5ho_5m_binance_nt/core_logs?limit=3&max_bytes=5242880&component=NUIBridgeActor
log_count=3 log_dir=/app/logs/s8-elliotv5ho-5m/nautilus leaked_signature=False
  INFO NUIBridgeActor ... :: [CMD]--> SubscribeTradeTicks(...)

$ authenticated GET /api/v1/strategies/s8_elliotv5ho_5m_binance_nt/core_logs?limit=3&max_bytes=5242880&contains=ORDER_SUBMIT_SAFETY_THROTTLER
log_count=1 log_dir=/app/logs/s8-elliotv5ho-5m/nautilus leaked_signature=False
  INFO Throttler-ORDER_SUBMIT_SAFETY_THROTTLER ... :: READY

$ authenticated GET /api/v1/strategies/s8_elliotv5ho_5m_binance_nt/core_logs?limit=3&max_bytes=5242880&client_order_id=O-20260805-062500-NT-S8-75
log_count=3 log_dir=/app/logs/s8-elliotv5ho-5m/nautilus leaked_signature=False
  DEBUG ExecClient-BINANCE ... :: Received algo OrderStatusReport(... client_order_id=O-20260805-062500-NT-S8-75 ...)
```

Final verification after canary fixes:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_nui_core_log_display.py tests/test_frontend_build.py tests/test_int006_no_mock_logs.py tests/test_core_log_query.py tests/test_manager_image_structure.py tests/test_sdk_structured_command_logging.py tests/test_sdk_operator_retry.py tests/test_sdk_command_lifecycle_helpers.py tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py tests/test_log_dirs_match_strategies.py -q
.............s.......................................................... [ 73%]
..........................                                               [100%]
97 passed, 1 skipped in 2.32s

$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_structured_logging.py tests/test_command_projection.py strategies/shared/tests/test_order_log_service.py strategies/shared/tests/test_forwarders.py strategies/shared/tests/test_fill_handlers.py tests/test_runner_nt_core_build_mode.py -q
........................................................................ [ 33%]
........................................................................ [ 66%]
.......................................................................  [100%]
215 passed in 0.46s

$ cd /home/neelesh/NT-V3
$ docker compose config --quiet
# exit 0
```

Fleet status after canary:

```text
nt-v3-manager Up 16 seconds (healthy)
nt-v3-s8-elliotv5ho-5m Up 6 minutes (healthy)
nt-v3-s3-machete-v8b Up 17 hours (healthy)
nt-v3-s4-ralli-v1 Up 17 hours (healthy)
nt-v3-s5-elliot-v5ho-30m Up 17 hours (healthy)
nt-v3-at-v11-ho Up 17 hours (healthy)
nt-v3-ns4dca-ctl Up 17 hours (healthy)
```

Remaining runtime rollout:
- Repeat controlled core-log canaries for S3, S4, S5, S6/AT, and S11/ns4dca.
- Verify rotation/retention after enough runtime for date or size rotation.

## S3 Runtime Core-Log Canary

Date: 2026-08-05

Pre-restart verification:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_nui_core_log_display.py tests/test_frontend_build.py tests/test_int006_no_mock_logs.py tests/test_core_log_query.py tests/test_manager_image_structure.py tests/test_sdk_structured_command_logging.py tests/test_sdk_operator_retry.py tests/test_sdk_command_lifecycle_helpers.py tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py tests/test_log_dirs_match_strategies.py -q
.............s.......................................................... [ 73%]
..........................                                               [100%]
97 passed, 1 skipped in 1.87s

$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_structured_logging.py tests/test_command_projection.py strategies/shared/tests/test_order_log_service.py strategies/shared/tests/test_forwarders.py strategies/shared/tests/test_fill_handlers.py tests/test_runner_nt_core_build_mode.py -q
........................................................................ [ 33%]
........................................................................ [ 66%]
.......................................................................  [100%]
215 passed in 0.34s

$ cd /home/neelesh/NT-V3
$ docker compose config --quiet
# exit 0
```

Restart command:

```text
$ FLEET_RESTART_FIRST_SETTLE=45 FLEET_RESTART_HEALTH_TIMEOUT=420 FLEET_RESTART_RATE_MAX_WAIT=120 FLEET_RESTART_RATE_POLL_EVERY=10 bash scripts/fleet-restart.sh --rate-aware nt-v3-s3-machete-v8b
fleet-restart: 1 container(s), gap=150s, first-settle=45s, rate-aware (threshold=1000, max-wait=120s)
  targets:
    - nt-v3-s3-machete-v8b

  [rate-aware] probing demo-fapi + demo-api
   fut=200/w=1201 spot=200/w=301
   fut=200/w=2107 spot=200/w=502
   fut=200/w=2963 spot=200/w=703
   fut=200/w=3794 spot=200/w=904
  [rate-aware] fut=200/w=561 spot=200/w=101 (max=561<1000) -> proceeding with nt-v3-s3-machete-v8b

[1/1] restart nt-v3-s3-machete-v8b ...
  first-settle: 45s
  polling health... HEALTHY
  imports OK

=== fleet-restart summary ===
nt-v3-s3-machete-v8b       Up 46 seconds (healthy)

All 1 container(s) reached healthy.
```

Runtime file evidence:

```text
$ find logs/s3-machete-v8b -maxdepth 3 -type f -printf '%T@ %p %s\n' | sort -nr | head -20
1785915050.7342135900 logs/s3-machete-v8b/nautilus/s3-machete-v8b_2026-08-05_073020:890.json 1626053

$ docker inspect nt-v3-s3-machete-v8b --format '{{.State.Status}} {{.State.Health.Status}} {{.State.StartedAt}} {{index .Config.Labels "nautilus.strategy_id"}}'
running healthy 2026-08-05T07:30:19.146752448Z s3_machete_v8b_binance_nt
```

Core row evidence from the JSON file:

```text
RiskEngine INFO READY
RiskEngine INFO TradingState is ACTIVE
RiskEngine INFO Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
RiskEngine INFO Set MAX_ORDER_SUBMIT_SAFETY_RATE (buffering never-drop lane): 50/00:00:01; throttle_exempt_reduce_only=False; safety_backlog_warning_threshold
RiskEngine INFO Set MAX_ORDER_MODIFY_RATE: 30/00:00:01

NUIBridgeActor INFO READY
NUIBridgeActor INFO [NUIBridge] PG connected (autocommit=True for NOTIFY)
NUIBridgeActor INFO [NUIBridge] Cache integrity check: SKIP -- shared-account bootstrap
NUIBridgeActor INFO [NUIBridge] PG LISTEN connected (kill_switch, nui_cmd_pending)
NUIBridgeActor INFO [NUIBridge] PortfolioAnalyzer: 22 statistics registered
```

Authenticated NUI endpoint verification:

```text
$ authenticated GET /api/v1/strategies/s3_machete_v8b_binance_nt/core_logs?limit=5&max_bytes=5242880
unfiltered count=5 dir=/app/logs/s3-machete-v8b/nautilus components=['ExecEngine', 'ExecEngine', 'Cache', 'Cache', 'MacheteV8b_NT'] leaked_signature=False

$ authenticated GET /api/v1/strategies/s3_machete_v8b_binance_nt/core_logs?limit=5&max_bytes=5242880&component=RiskEngine
risk count=5 dir=/app/logs/s3-machete-v8b/nautilus components=['RiskEngine', 'RiskEngine', 'RiskEngine', 'RiskEngine', 'RiskEngine'] leaked_signature=False

$ authenticated GET /api/v1/strategies/s3_machete_v8b_binance_nt/core_logs?limit=5&max_bytes=5242880&component=NUIBridgeActor
bridge count=5 dir=/app/logs/s3-machete-v8b/nautilus components=['NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor'] leaked_signature=False

$ authenticated GET /api/v1/strategies/s3_machete_v8b_binance_nt/core_logs?limit=5&max_bytes=5242880&contains=MAX_ORDER_SUBMIT_SAFETY_RATE
safety-rate count=1 dir=/app/logs/s3-machete-v8b/nautilus components=['RiskEngine'] leaked_signature=False
```

Observed non-blocking venue condition:
- Startup logs contained Binance demo `502 Bad Gateway` responses while generating `FillReport` and `OrderStatusReport`.
- The canary did not show `-1003`, safety-lane throttle denial, safety backlog critical/max escalation, or missing risk metadata.
- S3 remained `running healthy`; rollout continued to the next serialized target.

## S4 Runtime Core-Log Canary

Date: 2026-08-05

Restart command:

```text
$ FLEET_RESTART_FIRST_SETTLE=45 FLEET_RESTART_HEALTH_TIMEOUT=420 FLEET_RESTART_RATE_MAX_WAIT=120 FLEET_RESTART_RATE_POLL_EVERY=10 bash scripts/fleet-restart.sh --rate-aware nt-v3-s4-ralli-v1
fleet-restart: 1 container(s), gap=150s, first-settle=45s, rate-aware (threshold=1000, max-wait=120s)
  targets:
    - nt-v3-s4-ralli-v1

  [rate-aware] probing demo-fapi + demo-api
   fut=200/w=3357 spot=200/w=921
  [rate-aware] fut=200/w=181 spot=200/w=101 (max=181<1000) -> proceeding with nt-v3-s4-ralli-v1

[1/1] restart nt-v3-s4-ralli-v1 ...
  first-settle: 45s
  polling health............... HEALTHY
  imports OK

All 1 container(s) reached healthy.
```

Runtime file evidence:

```text
$ find logs/s4-ralli-v1 -maxdepth 3 -type f -printf '%T@ %p %s\n' | sort -nr | head -20
1785915311.3325440850 logs/s4-ralli-v1/nautilus/s4-ralli-v1_2026-08-05_073316:225.json 1625631

$ docker inspect nt-v3-s4-ralli-v1 --format '{{.State.Status}} {{.State.Health.Status}} {{.State.StartedAt}} {{index .Config.Labels "nautilus.strategy_id"}}'
running healthy 2026-08-05T07:33:14.512049954Z s4_ralli_v1_binance_nt
```

Core row evidence from startup logs:

```text
2026-08-05T07:33:16 INFO [runner] log_component_levels: {'RiskEngine': 'INFO', 'ExecEngine': 'INFO', 'Portfolio': 'INFO', 'DataEngine': 'WARNING', 'NUIBridgeActor': 'INFO'}
RiskEngine: READY
RiskEngine: TradingState is ACTIVE
RiskEngine: Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
RiskEngine: Set MAX_ORDER_SUBMIT_SAFETY_RATE (buffering never-drop lane): 50/00:00:01; throttle_exempt_reduce_only=False; safety_backlog_warning_threshold=50; safety_backlog_critical_threshold=100; safety_backlog_max_threshold=250; safety_backlog_block_non_safety_at_max=True
RiskEngine: Set MAX_ORDER_MODIFY_RATE: 30/00:00:01
NUIBridgeActor: READY
NUIBridgeActor: [NUIBridge] PG connected (autocommit=True for NOTIFY)
NUIBridgeActor: [NUIBridge] PG LISTEN connected (kill_switch, nui_cmd_pending)
NUIBridgeActor: RUNNING
```

Authenticated NUI endpoint verification:

```text
$ authenticated GET /api/v1/strategies/s4_ralli_v1_binance_nt/core_logs?limit=5&max_bytes=5242880
unfiltered count=5 dir=/app/logs/s4-ralli-v1/nautilus components=['BinanceHttpClient', 'ExecClient-BINANCE', 'BinanceHttpClient', 'ExecClient-BINANCE', 'ExecClient-BINANCE']
sample redacted path: /fapi/v1/openOrders?timestamp=1785915310907&signature=<redacted> None

$ authenticated GET /api/v1/strategies/s4_ralli_v1_binance_nt/core_logs?limit=5&max_bytes=5242880&component=RiskEngine
risk count=5 dir=/app/logs/s4-ralli-v1/nautilus components=['RiskEngine', 'RiskEngine', 'RiskEngine', 'RiskEngine', 'RiskEngine']

$ authenticated GET /api/v1/strategies/s4_ralli_v1_binance_nt/core_logs?limit=5&max_bytes=5242880&component=NUIBridgeActor
bridge count=5 dir=/app/logs/s4-ralli-v1/nautilus components=['NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor']

$ authenticated GET /api/v1/strategies/s4_ralli_v1_binance_nt/core_logs?limit=5&max_bytes=5242880&contains=MAX_ORDER_SUBMIT_SAFETY_RATE
safety-rate count=1 dir=/app/logs/s4-ralli-v1/nautilus components=['RiskEngine']

$ authenticated unredacted-sensitive-value audit over limit=20
unredacted_sensitive_value=False redacted_fields=6
```

Observed non-blocking venue condition:
- Startup logs contained Binance demo `502 Bad Gateway` responses while generating `FillReport` and `OrderStatusReport`.
- The canary did not show `-1003`, safety-lane throttle denial, safety backlog critical/max escalation, or missing risk metadata.
- S4 remained `running healthy`; rollout continued to the next serialized target.

## S5 Runtime Core-Log Canary

Date: 2026-08-05

Restart command:

```text
$ FLEET_RESTART_FIRST_SETTLE=45 FLEET_RESTART_HEALTH_TIMEOUT=420 FLEET_RESTART_RATE_MAX_WAIT=120 FLEET_RESTART_RATE_POLL_EVERY=10 bash scripts/fleet-restart.sh --rate-aware nt-v3-s5-elliot-v5ho-30m
fleet-restart: 1 container(s), gap=150s, first-settle=45s, rate-aware (threshold=1000, max-wait=120s)
  targets:
    - nt-v3-s5-elliot-v5ho-30m

  [rate-aware] probing demo-fapi + demo-api
   fut=200/w=1721 spot=200/w=401
   fut=200/w=2542 spot=200/w=626
   fut=200/w=3193 spot=200/w=827
  [rate-aware] fut=200/w=1 spot=200/w=101 (max=101<1000) -> proceeding with nt-v3-s5-elliot-v5ho-30m

[1/1] restart nt-v3-s5-elliot-v5ho-30m ...
  first-settle: 45s
  polling health... HEALTHY
  imports OK

All 1 container(s) reached healthy.
```

Runtime file evidence:

```text
$ find logs/s5-elliot-v5ho-30m -maxdepth 3 -type f -printf '%T@ %p %s\n' | sort -nr | head -20
1785915496.9255966350 logs/s5-elliot-v5ho-30m/nautilus/s5-elliot-v5ho-30m_2026-08-05_073713:767.json 2674474

$ docker inspect nt-v3-s5-elliot-v5ho-30m --format '{{.State.Status}} {{.State.Health.Status}} {{.State.StartedAt}} {{index .Config.Labels "nautilus.strategy_id"}}'
running healthy 2026-08-05T07:37:11.99872934Z s5_elliotv5ho_30m_binance_nt
```

Core row evidence from startup logs:

```text
2026-08-05T07:37:13 INFO [runner] log_component_levels: {'RiskEngine': 'INFO', 'ExecEngine': 'INFO', 'Portfolio': 'INFO', 'DataEngine': 'WARNING', 'NUIBridgeActor': 'INFO'}
RiskEngine: READY
RiskEngine: TradingState is ACTIVE
RiskEngine: Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
RiskEngine: Set MAX_ORDER_SUBMIT_SAFETY_RATE (buffering never-drop lane): 50/00:00:01; throttle_exempt_reduce_only=False; safety_backlog_warning_threshold=50; safety_backlog_critical_threshold=100; safety_backlog_max_threshold=250; safety_backlog_block_non_safety_at_max=True
RiskEngine: Set MAX_ORDER_MODIFY_RATE: 30/00:00:01
NUIBridgeActor: READY
NUIBridgeActor: [NUIBridge] PG connected (autocommit=True for NOTIFY)
NUIBridgeActor: [NUIBridge] PG LISTEN connected (kill_switch, nui_cmd_pending)
NUIBridgeActor: RUNNING
```

Authenticated NUI endpoint verification:

```text
$ authenticated GET /api/v1/strategies/s5_elliotv5ho_30m_binance_nt/core_logs?limit=5&max_bytes=5242880
unfiltered count=5 dir=/app/logs/s5-elliot-v5ho-30m/nautilus components=['BinanceWebSocketClient', 'BinanceWebSocketClient', 'BinanceWebSocketClient', 'BinanceWebSocketClient', 'BinanceWebSocketClient'] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/s5_elliotv5ho_30m_binance_nt/core_logs?limit=5&max_bytes=5242880&component=RiskEngine
risk count=5 dir=/app/logs/s5-elliot-v5ho-30m/nautilus components=['RiskEngine', 'RiskEngine', 'RiskEngine', 'RiskEngine', 'RiskEngine'] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/s5_elliotv5ho_30m_binance_nt/core_logs?limit=5&max_bytes=5242880&component=NUIBridgeActor
bridge count=5 dir=/app/logs/s5-elliot-v5ho-30m/nautilus components=['NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor'] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/s5_elliotv5ho_30m_binance_nt/core_logs?limit=5&max_bytes=5242880&contains=MAX_ORDER_SUBMIT_SAFETY_RATE
safety-rate count=1 dir=/app/logs/s5-elliot-v5ho-30m/nautilus components=['RiskEngine'] unredacted_sensitive_value=False
```

Observed non-blocking venue condition:
- Startup logs contained Binance demo `502 Bad Gateway` responses while generating `FillReport` and `OrderStatusReport`.
- The canary did not show `-1003`, safety-lane throttle denial, safety backlog critical/max escalation, or missing risk metadata.
- S5 remained `running healthy`; rollout continued to the next serialized target.

## S6 / AT Runtime Core-Log Canary

Date: 2026-08-05

Restart command:

```text
$ FLEET_RESTART_FIRST_SETTLE=45 FLEET_RESTART_HEALTH_TIMEOUT=420 FLEET_RESTART_RATE_MAX_WAIT=120 FLEET_RESTART_RATE_POLL_EVERY=10 bash scripts/fleet-restart.sh --rate-aware nt-v3-at-v11-ho
fleet-restart: 1 container(s), gap=150s, first-settle=45s, rate-aware (threshold=1000, max-wait=120s)
  targets:
    - nt-v3-at-v11-ho

  [rate-aware] probing demo-fapi + demo-api
  [rate-aware] fut=200/w=436 spot=200/w=101 (max=436<1000) -> proceeding with nt-v3-at-v11-ho

[1/1] restart nt-v3-at-v11-ho ...
  first-settle: 45s
  polling health....... HEALTHY
  imports OK

All 1 container(s) reached healthy.
```

Runtime file evidence:

```text
$ find logs/at-v11-ho -maxdepth 3 -type f -printf '%T@ %p %s\n' | sort -nr | head -20
1785915640.5944842720 logs/at-v11-ho/nautilus/at-v11-ho_2026-08-05_073948:405.json 793093

$ docker inspect nt-v3-at-v11-ho --format '{{.State.Status}} {{.State.Health.Status}} {{.State.StartedAt}} {{index .Config.Labels "nautilus.strategy_id"}}'
running healthy 2026-08-05T07:39:16.695574696Z at_v11_ho_binance_nt
```

Core row evidence from startup logs:

```text
2026-08-05T07:39:48 INFO [runner] log_component_levels: {'RiskEngine': 'INFO', 'ExecEngine': 'INFO', 'Portfolio': 'INFO', 'DataEngine': 'WARNING', 'NUIBridgeActor': 'INFO'}
RiskEngine: READY
RiskEngine: TradingState is ACTIVE
RiskEngine: Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
RiskEngine: Set MAX_ORDER_SUBMIT_SAFETY_RATE (buffering never-drop lane): 50/00:00:01; throttle_exempt_reduce_only=False; safety_backlog_warning_threshold=50; safety_backlog_critical_threshold=100; safety_backlog_max_threshold=250; safety_backlog_block_non_safety_at_max=True
RiskEngine: Set MAX_ORDER_MODIFY_RATE: 30/00:00:01
NUIBridgeActor: READY
NUIBridgeActor: [NUIBridge] PG connected (autocommit=True for NOTIFY)
NUIBridgeActor: [NUIBridge] PG LISTEN connected (kill_switch, nui_cmd_pending)
NUIBridgeActor: RUNNING
```

Authenticated NUI endpoint verification:

```text
$ authenticated GET /api/v1/strategies/at_v11_ho_binance_nt/core_logs?limit=5&max_bytes=5242880
unfiltered count=5 dir=/app/logs/at-v11-ho/nautilus components=['DataClient-BINANCE', 'DataClient-BINANCE', 'DataClient-BINANCE', 'DataClient-BINANCE', 'DataClient-BINANCE'] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/at_v11_ho_binance_nt/core_logs?limit=5&max_bytes=5242880&component=RiskEngine
risk count=5 dir=/app/logs/at-v11-ho/nautilus components=['RiskEngine', 'RiskEngine', 'RiskEngine', 'RiskEngine', 'RiskEngine'] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/at_v11_ho_binance_nt/core_logs?limit=5&max_bytes=5242880&component=NUIBridgeActor
bridge count=5 dir=/app/logs/at-v11-ho/nautilus components=['NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor'] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/at_v11_ho_binance_nt/core_logs?limit=5&max_bytes=5242880&contains=MAX_ORDER_SUBMIT_SAFETY_RATE
safety-rate count=1 dir=/app/logs/at-v11-ho/nautilus components=['RiskEngine'] unredacted_sensitive_value=False
```

Observed non-blocking runtime conditions:
- Old-process shutdown emitted `DataClient-BINANCE` unsubscribe errors for mark-price streams during restart teardown.
- Startup logs contained Binance demo `502 Bad Gateway` responses while generating `FillReport` and `OrderStatusReport`.
- The canary did not show `-1003`, safety-lane throttle denial, safety backlog critical/max escalation, or missing risk metadata.
- AT remained `running healthy`; rollout continued to the final serialized target.

## S11 / ns4dca Runtime Core-Log Canary And Spot Subscription Fix

Date: 2026-08-05

Initial restart command:

```text
$ FLEET_RESTART_FIRST_SETTLE=45 FLEET_RESTART_HEALTH_TIMEOUT=420 FLEET_RESTART_RATE_MAX_WAIT=120 FLEET_RESTART_RATE_POLL_EVERY=10 bash scripts/fleet-restart.sh --rate-aware nt-v3-ns4dca-ctl
fleet-restart: 1 container(s), gap=150s, first-settle=45s, rate-aware (threshold=1000, max-wait=120s)
  targets:
    - nt-v3-ns4dca-ctl

  [rate-aware] probing demo-fapi + demo-api
   fut=200/w=1656 spot=200/w=401
   fut=200/w=2427 spot=200/w=602
   fut=200/w=3118 spot=200/w=803
   fut=200/w=3804 spot=200/w=81
  [rate-aware] fut=200/w=766 spot=200/w=182 (max=766<1000) -> proceeding with nt-v3-ns4dca-ctl

[1/1] restart nt-v3-ns4dca-ctl ...
  first-settle: 45s
  polling health... HEALTHY
  imports OK

All 1 container(s) reached healthy.
```

Initial runtime file evidence:

```text
$ find logs/ns4dca-ctl -maxdepth 3 -type f -printf '%T@ %p %s\n' | sort -nr | head -20
1785915804.2728955860 logs/ns4dca-ctl/nautilus/ns4dca-ctl_2026-08-05_074224:175.json 4241199

$ docker inspect nt-v3-ns4dca-ctl --format '{{.State.Status}} {{.State.Health.Status}} {{.State.StartedAt}} {{index .Config.Labels "nautilus.strategy_id"}}'
running healthy 2026-08-05T07:42:22.103065386Z ns4dca_ctl_binance_nt
```

Initial core row evidence:

```text
2026-08-05T07:42:24 INFO [runner] log_component_levels: {'RiskEngine': 'INFO', 'ExecEngine': 'INFO', 'Portfolio': 'INFO', 'DataEngine': 'WARNING', 'NUIBridgeActor': 'INFO'}
RiskEngine: READY
RiskEngine: TradingState is ACTIVE
RiskEngine: Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01
RiskEngine: Set MAX_ORDER_SUBMIT_SAFETY_RATE (buffering never-drop lane): 50/00:00:01; throttle_exempt_reduce_only=False; safety_backlog_warning_threshold=50; safety_backlog_critical_threshold=100; safety_backlog_max_threshold=250; safety_backlog_block_non_safety_at_max=True
RiskEngine: Set MAX_ORDER_MODIFY_RATE: 30/00:00:01
NUIBridgeActor: READY
NUIBridgeActor: [NUIBridge] Cache integrity check: PASS -- integrity=True, residuals=True
NUIBridgeActor: [NUIBridge] PG LISTEN connected (kill_switch, nui_cmd_pending)
NUIBridgeActor: RUNNING
```

Initial authenticated NUI endpoint verification:

```text
$ authenticated GET /api/v1/strategies/ns4dca_ctl_binance_nt/core_logs?limit=5&max_bytes=5242880
unfiltered count=5 dir=/app/logs/ns4dca-ctl/nautilus components=['ExecClient-BINANCE', 'ExecClient-BINANCE', 'ExecClient-BINANCE', 'ExecClient-BINANCE', 'ExecClient-BINANCE'] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/ns4dca_ctl_binance_nt/core_logs?limit=5&max_bytes=5242880&component=RiskEngine
risk count=5 dir=/app/logs/ns4dca-ctl/nautilus components=['RiskEngine', 'RiskEngine', 'RiskEngine', 'RiskEngine', 'RiskEngine'] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/ns4dca_ctl_binance_nt/core_logs?limit=5&max_bytes=5242880&component=NUIBridgeActor
bridge count=5 dir=/app/logs/ns4dca-ctl/nautilus components=['NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor', 'NUIBridgeActor'] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/ns4dca_ctl_binance_nt/core_logs?limit=5&max_bytes=5242880&contains=MAX_ORDER_SUBMIT_SAFETY_RATE
safety-rate count=1 dir=/app/logs/ns4dca-ctl/nautilus components=['RiskEngine'] unredacted_sensitive_value=False
```

Defect found during canary:

```text
2026-08-05T07:42:59.775656213Z [INFO] NS4DCA-CTL-BINANCE-NT.NUIBridgeActor: [CMD]--> SubscribeMarkPrices(instrument_id=RIFUSDT.BINANCE, client_id=None, venue=BINANCE)
2026-08-05T07:42:59.776713449Z [INFO] NS4DCA-CTL-BINANCE-NT.NUIBridgeActor: [CMD]--> SubscribeData(client_id=None, venue=BINANCE, data_type=BinanceFuturesMarkPriceUpdate{'instrument_id': InstrumentId('RIFUSDT.BINANCE')}, params={'update_catalog': False})
2026-08-05T07:42:59.777789926Z [INFO] NS4DCA-CTL-BINANCE-NT.NUIBridgeActor: [CMD]--> SubscribeQuoteTicks(instrument_id=RIFUSDT.BINANCE, client_id=None, venue=BINANCE)
2026-08-05T07:42:59.780598955Z [ERROR] NS4DCA-CTL-BINANCE-NT.DataClient-BINANCE: Cannot subscribe to `BinanceFuturesMarkPriceUpdate` for SPOT account types
```

Root cause:
- `NUIBridgeActor._subscribe_instrument_data()` always attempted the raw Binance futures index-price custom data subscription whenever `_BINANCE_INDEX_PRICE_AVAILABLE` was true.
- S11/ns4dca runs with `account_type=spot`, where `BinanceFuturesMarkPriceUpdate` is not valid.
- Quote/trade subscriptions are still valid and must remain for spot NUI freshness.

Fix:
- Patched `/home/neelesh/Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` to guard raw futures index-price subscribe/unsubscribe with `account_type != "spot"`.
- Added focused regression tests in `/home/neelesh/Nautilus_Strategies/strategies/shared/tests/test_nui_bridge_pg_mark_subscriptions.py`:
  - `test_spot_subscriptions_skip_futures_index_price_custom_data`
  - `test_futures_subscriptions_keep_index_price_custom_data`

Red/green evidence:

```text
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest strategies/shared/tests/test_nui_bridge_pg_mark_subscriptions.py -q
.F.                                                                      [100%]
FAILED test_spot_subscriptions_skip_futures_index_price_custom_data

# after patch
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest strategies/shared/tests/test_nui_bridge_pg_mark_subscriptions.py -q
...                                                                      [100%]
3 passed in 0.19s

$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_structured_logging.py tests/test_command_projection.py strategies/shared/tests/test_order_log_service.py strategies/shared/tests/test_forwarders.py strategies/shared/tests/test_fill_handlers.py tests/test_runner_nt_core_build_mode.py strategies/shared/tests/test_nui_bridge_pg_mark_subscriptions.py -q
........................................................................ [ 33%]
........................................................................ [ 66%]
........................................................................ [ 99%]
..                                                                       [100%]
218 passed in 0.50s
```

Patched S11 restart command:

```text
$ FLEET_RESTART_FIRST_SETTLE=45 FLEET_RESTART_HEALTH_TIMEOUT=420 FLEET_RESTART_RATE_MAX_WAIT=120 FLEET_RESTART_RATE_POLL_EVERY=10 bash scripts/fleet-restart.sh --rate-aware nt-v3-ns4dca-ctl
fleet-restart: 1 container(s), gap=150s, first-settle=45s, rate-aware (threshold=1000, max-wait=120s)
  targets:
    - nt-v3-ns4dca-ctl

  [rate-aware] probing demo-fapi + demo-api
   fut=200/w=3861 spot=200/w=81
  [rate-aware] fut=200/w=801 spot=200/w=182 (max=801<1000) -> proceeding with nt-v3-ns4dca-ctl

[1/1] restart nt-v3-ns4dca-ctl ...
  first-settle: 45s
  polling health... HEALTHY
  imports OK

All 1 container(s) reached healthy.
```

Post-fix runtime evidence:

```text
$ find logs/ns4dca-ctl/nautilus -maxdepth 1 -type f -printf '%T@ %p %s\n' | sort -nr | head -5
1785915983.2824759190 logs/ns4dca-ctl/nautilus/ns4dca-ctl_2026-08-05_074523:695.json 4244410
1785915921.8718164440 logs/ns4dca-ctl/nautilus/ns4dca-ctl_2026-08-05_074224:175.json 8217102

$ docker inspect nt-v3-ns4dca-ctl --format '{{.State.Status}} {{.State.Health.Status}} {{.State.StartedAt}} {{index .Config.Labels "nautilus.strategy_id"}}'
running healthy 2026-08-05T07:45:22.079709291Z ns4dca_ctl_binance_nt
```

Post-fix log scan:

```text
2026-08-05T07:45:59.181580713Z [INFO] NS4DCA-CTL-BINANCE-NT.NUIBridgeActor: [CMD]--> SubscribeMarkPrices(instrument_id=RIFUSDT.BINANCE, client_id=None, venue=BINANCE)
2026-08-05T07:45:59.181985810Z [INFO] NS4DCA-CTL-BINANCE-NT.NUIBridgeActor: [CMD]--> SubscribeQuoteTicks(instrument_id=RIFUSDT.BINANCE, client_id=None, venue=BINANCE)
2026-08-05T07:45:59.182273643Z [INFO] NS4DCA-CTL-BINANCE-NT.NUIBridgeActor: [CMD]--> SubscribeTradeTicks(instrument_id=RIFUSDT.BINANCE, client_id=None, venue=BINANCE)
2026-08-05T07:46:00.133548594Z [INFO] NS4DCA-CTL-BINANCE-NT.NUIBridgeActor: [NUIBridge] Seeded mark price subs for 1 instruments with open positions

# No post-fix SubscribeData(...BinanceFuturesMarkPriceUpdate...) line observed.
# No post-fix "Cannot subscribe to `BinanceFuturesMarkPriceUpdate` for SPOT account types" line observed.
```

Post-fix authenticated NUI endpoint verification:

```text
$ authenticated GET /api/v1/strategies/ns4dca_ctl_binance_nt/core_logs?limit=10&max_bytes=5242880&component=RiskEngine
risk count=7 dir=/app/logs/ns4dca-ctl/nautilus components=['RiskEngine', ...] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/ns4dca_ctl_binance_nt/core_logs?limit=10&max_bytes=5242880&component=NUIBridgeActor
bridge count=10 dir=/app/logs/ns4dca-ctl/nautilus components=['NUIBridgeActor', ...] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/ns4dca_ctl_binance_nt/core_logs?limit=10&max_bytes=5242880&contains=MAX_ORDER_SUBMIT_SAFETY_RATE
safety-rate count=1 dir=/app/logs/ns4dca-ctl/nautilus components=['RiskEngine'] unredacted_sensitive_value=False

$ authenticated GET /api/v1/strategies/ns4dca_ctl_binance_nt/core_logs?limit=10&max_bytes=5242880&contains=BinanceFuturesMarkPriceUpdate
futures-index count=0 dir=/app/logs/ns4dca-ctl/nautilus
```

Stop-condition scan:
- The canary did not show `-1003`, safety-lane throttle denial, safety backlog critical/max escalation, or missing risk metadata.
- After the spot-subscription fix, S11 remained `running healthy`.

## Final Cross-Strategy Endpoint Sweep And Large-File Reader Fix

Date: 2026-08-05

Problem found after S11 had additional runtime:
- `logs/ns4dca-ctl/nautilus/ns4dca-ctl_2026-08-05_074523:695.json` grew to `9690083` bytes.
- Startup `RiskEngine` and `NUIBridgeActor` rows were present at the head of the file, but the manager endpoint capped reads at `max_bytes=5242880` and used a tail-only reader.
- Result before fix:

```text
max_bytes 5242880 component=RiskEngine count 0 dir /app/logs/ns4dca-ctl/nautilus
max_bytes 5242880 component=NUIBridgeActor count 0 dir /app/logs/ns4dca-ctl/nautilus
max_bytes 5242880 contains=MAX_ORDER_SUBMIT_SAFETY_RATE count 0 dir /app/logs/ns4dca-ctl/nautilus
```

Local file proof that rows existed:

```text
logs/ns4dca-ctl/nautilus/ns4dca-ctl_2026-08-05_074523:695.json 9690083 total 41355 RiskEngine 7 NUIBridgeActor 19
  ('RiskEngine', 'INFO', 'READY')
  ('RiskEngine', 'INFO', 'TradingState is ACTIVE')
  ('RiskEngine', 'INFO', 'Set MAX_ORDER_SUBMIT_RATE: 30/00:00:01')
  ('RiskEngine', 'INFO', 'Set MAX_ORDER_SUBMIT_SAFETY_RATE ...')
  ('NUIBridgeActor', 'INFO', 'READY')
```

Fix:
- Replaced manager tail-only `_read_file_tail()` with `_read_file_window()` in `/home/neelesh/NT-V3/nui/manager/routers/strategies.py`.
- The bounded reader now samples head and tail for oversized files, preserving startup config visibility and recent operational log visibility under the same API cap.
- Added regression: `/home/neelesh/NT-V3/tests/test_core_log_query.py::test_core_log_reader_samples_head_and_tail_for_large_files`.

Red/green evidence:

```text
$ pytest tests/test_core_log_query.py::test_core_log_reader_samples_head_and_tail_for_large_files -q
F                                                                        [100%]
FAILED tests/test_core_log_query.py::test_core_log_reader_samples_head_and_tail_for_large_files
E       AssertionError: assert [] == ['RiskEngine']

# after patch
$ pytest tests/test_core_log_query.py::test_core_log_reader_samples_head_and_tail_for_large_files -q
.                                                                        [100%]
1 passed in 0.35s

$ pytest tests/test_core_log_query.py -q
.......                                                                  [100%]
7 passed in 0.56s
```

Manager deployment:

```text
$ docker compose build manager && docker compose up -d --no-deps manager
Image nt-v3-manager:latest Built
Container nt-v3-manager Recreated
Container nt-v3-manager Started

$ docker inspect nt-v3-manager --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}'
running healthy
```

Authenticated cross-strategy endpoint sweep after manager rebuild:

```text
s8_elliotv5ho_5m_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s8-elliotv5ho-5m/nautilus unredacted_sensitive_value=False
s3_machete_v8b_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s3-machete-v8b/nautilus unredacted_sensitive_value=False
s4_ralli_v1_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s4-ralli-v1/nautilus unredacted_sensitive_value=False
s5_elliotv5ho_30m_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s5-elliot-v5ho-30m/nautilus unredacted_sensitive_value=False
at_v11_ho_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/at-v11-ho/nautilus unredacted_sensitive_value=False
ns4dca_ctl_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/ns4dca-ctl/nautilus unredacted_sensitive_value=False
```

Final focused verification:

```text
$ cd /home/neelesh/NT-V3
$ pytest tests/test_nui_core_log_display.py tests/test_frontend_build.py tests/test_int006_no_mock_logs.py tests/test_core_log_query.py tests/test_manager_image_structure.py tests/test_sdk_structured_command_logging.py tests/test_sdk_operator_retry.py tests/test_sdk_command_lifecycle_helpers.py tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py tests/test_log_dirs_match_strategies.py -q
.............s.......................................................... [ 72%]
...........................                                              [100%]
98 passed, 1 skipped in 2.04s

$ cd /home/neelesh/Nautilus_Strategies
$ PYTHONPATH=/home/neelesh/Nautilus_Strategies pytest tests/test_structured_logging.py tests/test_command_projection.py strategies/shared/tests/test_order_log_service.py strategies/shared/tests/test_forwarders.py strategies/shared/tests/test_fill_handlers.py tests/test_runner_nt_core_build_mode.py strategies/shared/tests/test_nui_bridge_pg_mark_subscriptions.py -q
........................................................................ [ 33%]
........................................................................ [ 66%]
........................................................................ [ 99%]
..                                                                       [100%]
218 passed in 0.52s

$ cd /home/neelesh/NT-V3
$ docker compose config --quiet
# exit 0

$ git diff --check
# exit 0

$ cd /home/neelesh/Nautilus_Strategies
$ git diff --check
# exit 0
```

Final fleet health:

```text
nt-v3-manager Up 37 seconds (healthy)
nt-v3-s8-elliotv5ho-5m Up 32 minutes (healthy)
nt-v3-at-v11-ho Up 12 minutes (healthy)
nt-v3-s5-elliot-v5ho-30m Up 14 minutes (healthy)
nt-v3-s4-ralli-v1 Up 18 minutes (healthy)
nt-v3-s3-machete-v8b Up 21 minutes (healthy)
nt-v3-ns4dca-ctl Up 6 minutes (healthy)
```

Rotation/retention follow-up:
- File creation and queryability are verified across all active strategy containers.
- Closed below with a controlled non-live Nautilus size-rotation test and manager rotated-file query regression.

## Controlled Rotation/Retention Validation

Date: 2026-08-05

Official Nautilus docs checked:
- URL: https://nautilustrader.io/docs/latest/concepts/logging/
- Size-based rotation is enabled with `log_file_max_size`.
- Backup cleanup is controlled by `log_file_max_backup_count`.
- Date rotation applies to default naming when no `log_file_max_size` and no custom `log_file_name` are configured.
- NT-V3 live configs use custom `log_file_name` plus `log_file_max_size`, so the active validation target is size-based rotation and backup retention.

Active config evidence:

```text
$ rg -n "log_file_max_size|log_file_max_backup_count|log_file_format|log_directory|log_file_name|clear_log_file" /home/neelesh/Nautilus_Strategies/strategies/{S3,S4,S5,S6,S8,S11}
S3/S4/S5/S6/S8/S11 all set:
  log_file_format: json
  log_directory: /app/logs/nautilus
  log_file_name: <strategy alias>
  log_file_max_size: 104857600
  log_file_max_backup_count: 10
  clear_log_file: false
```

Manual controlled Nautilus logger probe:

```text
$ tmp=$(mktemp -d /tmp/ntv3-rotation-probe.XXXXXX); python3 - <<'PY' "$tmp"
... init_logging(... file_name='rotation-probe', file_format='json',
...              max_file_size=2048, max_backup_count=2) ...
... write 100 DEBUG rows through Logger('RotationProbe') ...
PY
[NAUTILUS] Rotated log file, now logging to: /tmp/ntv3-rotation-probe.7E54Kr/rotation-probe_2026-08-05_075529:924.json
...
SUMMARY={"count": 3, "names": ["rotation-probe_2026-08-05_075529:947.json", "rotation-probe_2026-08-05_075529:948.json", "rotation-probe_2026-08-05_075529:949.json"], "sizes": [1875, 1875, 1875], "suffixes": [".json"]}
```

Finding:
- Real Nautilus size rotation occurred.
- With `max_backup_count=2`, the local Nautilus build retained active file plus two backups: 3 files.
- The local build writes JSON line files with `.json` suffix; manager support for both `.json` and `.jsonl` remains required.

Automated tests added:
- `/home/neelesh/NT-V3/tests/test_nautilus_core_log_rotation.py`
  - Runs the real Nautilus logger in a subprocess.
  - Forces size rotation in a temp directory.
  - Verifies retained count, `.json` suffix, positive sizes, and parseable JSON rows with `component=RotationProbe`, `level=DEBUG`.
- `/home/neelesh/NT-V3/tests/test_core_log_query.py::test_core_log_reader_samples_multiple_rotated_files_within_budget`
  - Proves manager `/core_logs` samples more than the newest rotated file and can still find startup `RiskEngine` rows in an older retained file.

Red/green evidence for manager rotated-file query:

```text
$ pytest tests/test_core_log_query.py::test_core_log_reader_samples_multiple_rotated_files_within_budget -q
F                                                                        [100%]
FAILED tests/test_core_log_query.py::test_core_log_reader_samples_multiple_rotated_files_within_budget
E       AssertionError: assert [] == ['RiskEngine']

# after patch
$ pytest tests/test_core_log_query.py::test_core_log_reader_samples_multiple_rotated_files_within_budget -q
.                                                                        [100%]
1 passed in 0.55s
```

Focused rotation verification:

```text
$ pytest tests/test_nautilus_core_log_rotation.py -q
.                                                                        [100%]
1 passed in 0.91s

$ pytest tests/test_core_log_query.py tests/test_nautilus_core_log_rotation.py -q
.........                                                                [100%]
9 passed in 1.67s
```

Manager deployment:

```text
$ docker compose build manager && docker compose up -d --no-deps manager
Image nt-v3-manager:latest Built
Container nt-v3-manager Recreated
Container nt-v3-manager Started

$ docker inspect nt-v3-manager --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}'
running healthy
```

Post-deploy authenticated endpoint sweep:

```text
s8_elliotv5ho_5m_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s8-elliotv5ho-5m/nautilus unredacted_sensitive_value=False
s3_machete_v8b_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s3-machete-v8b/nautilus unredacted_sensitive_value=False
s4_ralli_v1_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s4-ralli-v1/nautilus unredacted_sensitive_value=False
s5_elliotv5ho_30m_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/s5-elliot-v5ho-30m/nautilus unredacted_sensitive_value=False
at_v11_ho_binance_nt risk=7 bridge=10 safety-rate=1 dirs=/app/logs/at-v11-ho/nautilus unredacted_sensitive_value=False
ns4dca_ctl_binance_nt risk=10 bridge=7 safety-rate=2 dirs=/app/logs/ns4dca-ctl/nautilus unredacted_sensitive_value=False
```

Fleet status after manager-only redeploy:

```text
nt-v3-manager Up healthy
nt-v3-s8-elliotv5ho-5m Up 38 minutes (healthy)
nt-v3-at-v11-ho Up 18 minutes (healthy)
nt-v3-s5-elliot-v5ho-30m Up 20 minutes (healthy)
nt-v3-s4-ralli-v1 Up 24 minutes (healthy)
nt-v3-s3-machete-v8b Up 27 minutes (healthy)
nt-v3-ns4dca-ctl Up 12 minutes (healthy)
```

Conclusion:
- Rotation/retention is validated by a controlled non-live Nautilus size-rotation probe.
- Live strategy containers were not restarted for this validation.
- Date-boundary rotation remains intentionally out of scope for active NT-V3 configs because size-based rotation is configured and takes precedence.
