# NT-V3 Complexity Audit Adversarial Memory - 2026-06-10

Purpose: checkpoint file for the adversarial audit of `NT_V3_COMPLEXITY_ARCHITECTURE_AUDIT_2026_06_10.md`. Keep this updated before context-heavy steps.

## Scope

- Target audit document: `/home/neelesh/NT-V3/docs/sys_docs/_audit/NT_V3_COMPLEXITY_ARCHITECTURE_AUDIT_2026_06_10.md`
- Primary repo: `/home/neelesh/NT-V3`
- Runtime strategy repo: `/home/neelesh/Nautilus_Strategies`
- Audit mode: no source rewrites. Only this memory file and final adversarial audit artifact may be written.

## Method

- Treat every claim in the target audit as suspect until verified.
- Cross-check each point against:
  - `docs/sys_docs/ARCHITECTURE.md`
  - `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`
  - current source code in NT-V3 and Nautilus_Strategies
  - current tests and runtime evidence where non-invasive
  - relevant git blame/log for origin and design intent
- For each claim, record verdict: supported, partially supported, overstated, missing evidence, or contradicted.
- Add co-dependencies, likely origin, why it was designed that way, and remediation.

## Working Findings

- Final adversarial review written to:
  `/home/neelesh/NT-V3/docs/sys_docs/_audit/NT_V3_COMPLEXITY_ARCHITECTURE_AUDIT_ADVERSARIAL_REVIEW_2026_06_10.md`
- Scope remained audit-only. No source code rewrites were made.
- Prior audit is directionally correct on largest failures:
  - Phase B composition not implemented.
  - Settings not load-bearing.
  - Single-writer not true in current runtime.
  - Migration drift active.
  - CLI validate/deploy currently red.
  - Legacy `force_exit` NOTIFY path still exists alongside `nui_commands`.
  - Instrument-provider Docker health is false-negative because `curl` is absent.
- Key adversarial corrections:
  - Phase A single-writer was explicitly a staged allowlist scaffold; Phase B was the bridge-only target.
  - `ARCHITECTURE.md` is stale: it still says `manager.py` is a `~4 600-line monolith` and `postgres/init` has 37 frozen files.
  - Strategy health failures are not only ignored overlay drift. Current containers lack expected `/tmp/*_health` files; S4 has heartbeat code but the running instance still did not create `/tmp/ralliv1_5m_health`.
  - Instrument-provider was renamed to `ops/instrument_provider`, not simply deleted; the current bug is compose healthcheck requiring `curl`.
  - Ralli `Price: 0` fix is verified by dirty source/tests, but not committed/deployed evidence. `TradeEntryNTNativeEvent.price` still conflicts with alternate schema optionality.
- Current runtime checks:
  - `docker ps` shows `nt-v3-instrument-provider` unhealthy, S2/S3/S7/S8 unhealthy, S4 health starting.
  - `docker inspect nt-v3-instrument-provider` shows `/bin/sh: 1: curl: not found`.
  - `docker exec` read-only checks found `/tmp/ralliv1_5m_health`, `/tmp/zvwap_5m_health`, and `/tmp/vdc_chand_1h_health` absent.
- Targeted tests:
  - `tests/test_forbid_unknown_fields_coverage.py`: 14 passed.
  - `tests/test_ntv3_cli_gen_template.py tests/test_yaml_from_dataclass.py`: 77 passed.
  - `tests/test_trade_exit_schema_fix.py`: 71 passed.
  - `tests/test_schema_migrations_drift.py tests/test_init_file_count.py`: 37 passed, 2 failed.
  - `tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py`: 18 passed, 5 failed.

## Commands Run

- `git blame` for live-trade writers, settings, strategy checks, manager routers, sidecar healthcheck, command bus paths.
- `git show` for relevant commits including `327c1f3`, `90446d8`, `e8dc535`, and NS `15ccbb2`.
- `nl -ba` source/doc inspections across prior audit, architecture doc, redesign plan, tests, formatter/schema, Ralli, and shared strategy files.
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_forbid_unknown_fields_coverage.py`
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_ntv3_cli_gen_template.py tests/test_yaml_from_dataclass.py`
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_trade_exit_schema_fix.py`
- Earlier targeted red suites from this audit context:
  - `tests/test_schema_migrations_drift.py tests/test_init_file_count.py`
  - `tests/test_ntv3_cli_validate.py tests/test_ntv3_cli_deploy.py`
- `docker ps --format '{{.Names}}\t{{.Status}}'`
- `docker inspect ... --format '{{json .State.Health}}'`
- `docker inspect ... --format '{{json .Config.Healthcheck.Test}}'`
- `docker logs --tail ...` for S4, S2, instrument-provider after escalation approval.
- `docker exec ...` read-only health-file checks after escalation approval.

## Next Step

If the user asks for remediation next, start with:
1. Migration drift.
2. CLI snapshot drift caused by NS `15ccbb2`.
3. Instrument-provider healthcheck missing `curl`.
4. Strategy health files missing, especially S4's absent `/tmp/ralliv1_5m_health`.
5. Commit/deploy Ralli `Price: 0` relay/bridge fixes and align `TradeEntryNTNativeEvent.price` optionality.
