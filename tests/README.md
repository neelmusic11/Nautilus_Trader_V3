# Tests

The pytest suite has three tiers:

## 1. Static migration tests (no stack required)

These verify file structure, configuration, and contracts without needing
Docker or a running manager. CI runs them on every PR.

| File | Coverage |
|---|---|
| `test_a1_no_v2_paths.py` | V2 secret paths gone from compose |
| `test_s1_strategy_plugin_layout.py` | `strategies.d/` plugin pattern |
| `test_b2_health_monitor.py` | health-monitor V3 PG defaults + label discovery |
| `test_b3_s2_build_anywhere.py` | data-updater + nautilus-runner build-anywhere |
| `test_b4_docker_socket_proxy.py` | Strict-mode proxy + B2 refactor |
| `test_a6_a7_endpoints_ports.py` | `/api/v1/health` + port configurability |
| `test_c_migrate_v2_data.py` | V2→V3 migration script |
| `test_l_release_pipeline.py` | GHCR CI workflow + prod override + RELEASING |
| `test_e_ops_scripts.py` | watchdog/backup/restore/daily-health/security-audit |
| `test_h_schema_rollbacks.py` | Per-migration rollback files |
| `test_i_installer_and_docs.py` | README/USER_GUIDE coverage |
| `test_portability_fresh_clone.py` | Build-anywhere regression guard |

Run all static tests:

```bash
pytest tests/ --ignore=tests/test_manager_boot.py --ignore=tests/test_sdk_smoke.py --ignore=tests/test_j_public_endpoints_smoke.py
```

## 2. Live-stack smoke tests (auto-skip if stack not reachable)

| File | Coverage |
|---|---|
| `test_j_public_endpoints_smoke.py` | `/api/v1/{health,ping,version}` + auth probe |
| `test_frontend_build.py` | Frontend dist bundles produced correctly |

These hit `localhost:${NT_V3_MANAGER_PORT:-8095}` and skip with a clean
message if the manager isn't running.

## 3. Auth-gated tests (need credentials)

| File | Coverage |
|---|---|
| `test_manager_boot.py` | Per-endpoint auth flow + token refresh |
| `test_sdk_smoke.py` | SDK client wrappers around every endpoint |

Run with credentials:

```bash
NT_V3_URL=http://localhost:8095 \
NT_V3_PASSWORD="$(cat secrets/nautilus_ui_password.secret)" \
pytest tests/test_manager_boot.py tests/test_sdk_smoke.py
```

## Pre-existing failures

`test_sdk_smoke.py` currently fails because `NTClient` isn't exported from
`nui/sdk/client.py` under that name — tracked in master checklist as part
of the J / B1 follow-up work. Static tier is 100% green.

## Running the full suite

```bash
# Static only (CI mode)
make test

# Everything against a live stack
NT_V3_PASSWORD="$(cat secrets/nautilus_ui_password.secret)" pytest tests/
```
