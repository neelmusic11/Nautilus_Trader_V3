#!/usr/bin/env bash
set -Eeuo pipefail
shopt -s nullglob

ORIGINAL_ARGS=("$@")
PROCESS_ARGS=()
if [[ -r "/proc/$$/cmdline" ]]; then
  while IFS= read -r -d '' arg; do
    PROCESS_ARGS+=("$arg")
  done < "/proc/$$/cmdline"
fi
if [[ ${#PROCESS_ARGS[@]} -eq 0 ]]; then
  PROCESS_ARGS=("$0" "${ORIGINAL_ARGS[@]}")
fi
printf -v ACTUAL_COMMAND '%q ' "${PROCESS_ARGS[@]}"
ACTUAL_COMMAND="${ACTUAL_COMMAND% }"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

MANAGER_SDK_SCHEMA_TESTS=(
  tests/accounting
  tests/test_account_state_core_projection.py
  tests/test_accounting_drift_report.py
  tests/test_capital_summary_core_projection.py
  tests/test_dsn_resolver.py
  tests/test_sdk_settings.py
  tests/test_strategy_capital_pnl_migrations.py
  tests/test_venue_binance_signing.py
)

SAFETY_TESTS=(
  tests/test_identity_repair_executor.py
  tests/test_identity_repair_manager_api.py
  tests/test_identity_repair_manager_schema.py
  tests/test_identity_repair_observation.py
  tests/test_reconciliation_identity_repair_pg.py
  tests/test_reconciliation_identity_repair_schema.py
  tests/test_terminal_kill_latch_remediation.py
  tests/test_terminal_kill_latch_schema.py
  tests/test_terminal_latch_boot_guard.py
  tests/test_terminal_latch_command_consumption.py
  tests/test_terminal_latch_p0_atomicity.py
  tests/test_terminal_latch_restart_hardening.py
)

CORE_TESTS=(
  nautilus_core/tests/unit_tests/accounting
  nautilus_core/tests/integration_tests/test_option_accounting.py
  nautilus_core/tests/unit_tests/live/test_position_readiness_envelope.py
)

STRATEGY_TESTS=(
  tests/test_btc_regime.py
  tests/test_futures_risk.py
  tests/test_s8_health_startup_regression.py
  tests/test_s8_pause_entry_guard_regressions.py
)

UI_TESTS=(
  tests/ui/identity_repair_manager.spec.js
  tests/ui/identity_repair_db_manager.spec.js
  tests/ui/accounting_*.spec.js
)

PHASE2_SCHEMA_TESTS=(
  tests/accounting/test_012_accounting_journal.py
)

PHASE2_LEDGER_TESTS=(
  tests/accounting/test_binance_cashflow_sources.py
  tests/accounting/test_futures_ledger.py
  tests/accounting/test_spot_ledger.py
  tests/accounting/test_rounding_and_compensation.py
)

PHASE2_RESET_RESTART_TESTS=(
  tests/accounting/test_accounting_reset_api.py
  tests/accounting/test_restart_same_epoch.py
)

PHASE2_CALENDAR_TESTS=(
  tests/accounting/test_risk_calendar.py
)

PHASE2_REBUILD_RECONCILIATION_TESTS=(
  tests/accounting/test_observation_coordinator.py
)

PHASE3_SCHEMA_TESTS=(
  alembic/versions/014_extend_strategy_accounting.py
  tests/accounting/test_014_strategy_accounting.py
  alembic/versions/015_fix_nui_pnl_misattribution.py
  tests/accounting/test_015_nui_pnl_misattribution.py
  tests/test_p1_05_role_separation_grants.py
)

PHASE3_CLIENT_SDK_TESTS=(
  tests/accounting/test_strategy_accounting_client.py
  tests/test_sdk_equity_drawdown_reporting.py
  tests/test_sdk_pre_session_pnl_source.py
)

PHASE3_ATTRIBUTION_TESTS=(
  tests/accounting/test_fill_attribution.py
  tests/accounting/test_funding_attribution.py
  tests/accounting/test_external_activity.py
)

PHASE3_WALLET_TESTS=(
  tests/accounting/test_015_nui_pnl_misattribution.py
  tests/accounting/test_strategy_wallet_api.py
  tests/accounting/test_accounting_account_api.py
  tests/test_capital_summary_core_projection.py
)

PHASE3_RESET_TESTS=(
  tests/accounting/test_accounting_reset_api.py
  tests/accounting/test_reset_allocations_atomic.py
)

PHASE3_CORE_TESTS=(
  nautilus_core/tests/unit_tests/execution/test_engine.py
  nautilus_core/tests/unit_tests/live/test_execution_engine.py
  nautilus_core/tests/integration_tests/adapters/binance/test_parsing_common.py
  nautilus_core/tests/integration_tests/adapters/binance/test_parsing_ws.py
  nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py
)

PHASE3_STRATEGIES_TESTS=(
  tests/test_strategy_accounting_runner.py
  tests/test_strategy_capital_config.py
  tests/test_strategy_accounting_entry_paths.py
  tests/test_phase3_fill_funding_evidence.py
)

PHASE3_STRATEGIES_PLANNED=(
  tests/accounting/test_fleet_allocation_config.py
)

PHASE3_UI_TESTS=(
  tests/ui/accounting_strategy_wallets_manager.spec.js
)

PHASE3_UI_CONTRACT_TESTS=(
  tests/test_frontend_build.py
  tests/test_sdk_settings.py
)

PHASE3_CHECKPOINT_ABSENT=(
  tests/accounting/test_fleet_allocation_config.py
)

PHASE3_CHECKPOINT_EXISTING_SHA256=()

PHASE3_STRATEGIES_CHECKPOINT_ABSENT=()

usage() {
  echo "usage: $0 [--list|--check-planned] phase1|phase2|phase3" >&2
}

print_command() {
  printf '  '
  printf '%q ' "$@"
  printf '\n'
}

list_phase1() {
  echo "manager-sdk-schema"
  print_command python3 -m pytest -q "${MANAGER_SDK_SCHEMA_TESTS[@]}"
  echo "source-schema-reuse"
  print_command python3 -m pytest -q tests/accounting/test_release_lane.py -k \
    "hard_do_not_create_registry or designated_reuse_seams_remain_canonical"
  echo "safety-regressions"
  print_command python3 -m pytest -q "${SAFETY_TESTS[@]}"
  echo "strategy-safety-regressions (when STRATEGIES_REPO is set)"
  print_command python3 -m pytest -q "${STRATEGY_TESTS[@]}"
  echo "vendored-core (runner build: NT_CORE_BUILD_MODE=local)"
  print_command docker build --build-arg NT_CORE_BUILD_MODE=local \
    -f runner/Dockerfile .
  print_command python -m pytest -q --import-mode=importlib "${CORE_TESTS[@]}"
  echo "selected-ui"
  print_command docker build -t nt-v3-accounting-postgres-test -f postgres/Dockerfile .
  print_command npx playwright test --config tests/ui/playwright.config.js "${UI_TESTS[@]}"
}

list_phase2() {
  echo "phase2-schema"
  print_command python3 -m pytest -q "${PHASE2_SCHEMA_TESTS[@]}"
  echo "phase2-ledger"
  print_command python3 -m pytest -q "${PHASE2_LEDGER_TESTS[@]}"
  echo "phase2-reset-restart"
  print_command python3 -m pytest -q "${PHASE2_RESET_RESTART_TESTS[@]}"
  echo "phase2-calendar"
  print_command python3 -m pytest -q "${PHASE2_CALENDAR_TESTS[@]}"
  echo "phase2-rebuild-reconciliation"
  print_command python3 -m pytest -q "${PHASE2_REBUILD_RECONCILIATION_TESTS[@]}"
  echo "phase2-reuse-do-not-create"
  print_command python3 -m pytest -q tests/accounting/test_release_lane.py -k \
    "hard_do_not_create_registry or designated_reuse_seams_remain_canonical"
  echo "phase2-ui-screenshot-chain"
  echo "  patterns: tests/ui/accounting_*.spec.js tests/ui/identity_repair*_manager.spec.js"
  print_command docker build -t nt-v3-accounting-postgres-test -f postgres/Dockerfile .
  print_command npx playwright test --config tests/ui/playwright.config.js "${UI_TESTS[@]}"
}

print_phase3_planned_section() {
  local section=$1
  shift
  echo "$section (planned; not collected at Task 3.5 checkpoint)"
  local path
  for path in "$@"; do
    printf '  path: %s\n' "$path"
  done
}

list_phase3() {
  echo "phase3-schema (Task 3.1 collected)"
  printf '  path: %s\n' "${PHASE3_SCHEMA_TESTS[@]}"
  print_command python3 -m pytest -q \
    tests/accounting/test_014_strategy_accounting.py \
    tests/accounting/test_015_nui_pnl_misattribution.py \
    tests/test_p1_05_role_separation_grants.py
  echo "  revision: 014_extend_strategy_accounting; down_revision: 013_accounting_transfer_type"
  echo "  revision: 015_fix_nui_pnl_misattribution; down_revision: 014_extend_strategy_accounting"
  echo "phase3-client-sdk (Task 3.2 collected)"
  printf '  path: %s\n' "${PHASE3_CLIENT_SDK_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE3_CLIENT_SDK_TESTS[@]}"
  echo "phase3-attribution (Task 3.3 collected)"
  printf '  path: %s\n' "${PHASE3_ATTRIBUTION_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE3_ATTRIBUTION_TESTS[@]}"
  echo "phase3-wallet (Task 3.4 collected)"
  printf '  path: %s\n' "${PHASE3_WALLET_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE3_WALLET_TESTS[@]}"
  echo "phase3-reset (Task 3.5 collected)"
  printf '  path: %s\n' "${PHASE3_RESET_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE3_RESET_TESTS[@]}"
  echo "phase3-core (Task 3.1 collected; runner build: NT_CORE_BUILD_MODE=release-wheel)"
  printf '  path: %s\n' "${PHASE3_CORE_TESTS[@]}"
  print_command ./scripts/build-nautilus-wheel.sh
  print_command docker build --build-arg NT_CORE_BUILD_MODE=release-wheel \
    -f runner/Dockerfile .
  print_command python -m pytest -q --import-mode=importlib "${PHASE3_CORE_TESTS[@]}"
  echo "phase3-strategies (Tasks 3.2+3.3 paths/evidence collected; STRATEGIES_REPO required)"
  printf '  path: Nautilus_Strategies/%s\n' "${PHASE3_STRATEGIES_TESTS[@]}"
  print_command env PYTHONPATH='${STRATEGIES_REPO}' python3 -m pytest -q \
    "${PHASE3_STRATEGIES_TESTS[@]}"
  print_phase3_planned_section phase3-strategies-later "${PHASE3_STRATEGIES_PLANNED[@]}"
  echo "phase3-ui (Task 3.4 collected)"
  printf '  path: %s\n' "${PHASE3_UI_TESTS[@]}"
  printf '  path: %s\n' "${PHASE3_UI_CONTRACT_TESTS[@]}"
  print_command npm --prefix nui/manager/static/v3 run build
  print_command python3 -m pytest -q "${PHASE3_UI_CONTRACT_TESTS[@]}"
  print_command npx playwright test --config tests/ui/playwright.config.js \
    "${PHASE3_UI_TESTS[@]}"
  echo "phase3-later-task-checkpoint"
  print_command bash scripts/test-accounting-release.sh --check-planned phase3
  echo "phase3-settings-reuse-contract"
  print_command python3 -m pytest -q \
    tests/accounting/test_release_lane.py::test_phase3_plan_is_explicitly_scoped \
    tests/accounting/test_release_lane.py::test_phase3_checkpoint_is_clear_before_feature_artifacts_exist \
    tests/accounting/test_release_lane.py::test_phase3_checkpoint_rejects_materialized_planned_artifact \
    tests/accounting/test_release_lane.py::test_phase3_checkpoint_accepts_collected_reset_artifacts \
    tests/accounting/test_release_lane.py::test_preflight_validates_resolved_runner_environment_not_raw_occurrences \
    tests/accounting/test_release_lane.py::test_phase3_platform_and_runner_mode_wiring_defaults_off \
    tests/accounting/test_release_lane.py::test_hard_do_not_create_registry \
    tests/accounting/test_release_lane.py::test_phase3_hard_do_not_create_registry \
    tests/accounting/test_release_lane.py::test_phase3_wallet_route_guard_catches_decorator_bypass_forms \
    tests/accounting/test_release_lane.py::test_designated_reuse_seams_remain_canonical \
    tests/test_sdk_settings.py::test_from_env_defaults_when_unset \
    tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_accepts_only_supported_values \
    tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_defaults_off_and_is_immutable \
    tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_rejects_unsupported_values \
    tests/test_sdk_settings.py::test_settings_imports_from_runner_sdk_bind_mount_topology \
    tests/test_sdk_settings.py::test_settings_uses_unambiguous_package_relative_risk_calendar_import
}

check_phase3_planned_artifacts() {
  local materialized=()
  local changed=()
  local checkpoint
  local digest_output
  local expected
  local actual
  local relative
  for relative in "${PHASE3_CHECKPOINT_ABSENT[@]}"; do
    [[ -e "$ROOT_DIR/$relative" ]] && materialized+=("$relative")
  done
  for checkpoint in "${PHASE3_CHECKPOINT_EXISTING_SHA256[@]}"; do
    relative="${checkpoint%%=*}"
    expected="${checkpoint#*=}"
    if [[ ! -f "$ROOT_DIR/$relative" ]]; then
      changed+=("$relative (missing)")
      continue
    fi
    if ! digest_output="$(sha256sum -- "$ROOT_DIR/$relative")"; then
      changed+=("$relative (unreadable)")
      continue
    fi
    actual="${digest_output%% *}"
    [[ "$actual" != "$expected" ]] && changed+=("$relative")
  done
  if [[ -n "${STRATEGIES_REPO:-}" ]]; then
    for relative in "${PHASE3_STRATEGIES_CHECKPOINT_ABSENT[@]}"; do
      if [[ -e "$STRATEGIES_REPO/$relative" ]]; then
        materialized+=("Nautilus_Strategies/$relative")
      fi
    done
  fi
  if [[ ${#materialized[@]} -eq 0 && ${#changed[@]} -eq 0 ]]; then
    return 0
  fi
  if [[ ${#materialized[@]} -ne 0 ]]; then
    echo "Phase 3 Task 3.5 checkpoint is stale; integrate planned later-task artifact into lane before claiming the lane passes:" >&2
    printf '  %s\n' "${materialized[@]}" >&2
  fi
  if [[ ${#changed[@]} -ne 0 ]]; then
    echo "Phase 3 Task 3.5 checkpoint is stale; integrate changed planned later-task artifact into lane before claiming the lane passes:" >&2
    printf '  %s\n' "${changed[@]}" >&2
  fi
  return 5
}

LIST_ONLY=0
CHECK_PLANNED_ONLY=0
if [[ "${1:-}" == "--list" ]]; then
  LIST_ONLY=1
  shift
elif [[ "${1:-}" == "--check-planned" ]]; then
  CHECK_PLANNED_ONLY=1
  shift
fi

PHASE="${1:-}"
if [[ $# -ne 1 ]]; then
  usage
  exit 2
fi
case "$PHASE" in
  phase1|phase2|phase3) ;;
  *)
    echo "unknown accounting release phase: $PHASE" >&2
    exit 2
    ;;
esac
if [[ "$CHECK_PLANNED_ONLY" -eq 1 ]]; then
  if [[ "$PHASE" != "phase3" ]]; then
    echo "planned-artifact checkpoint is only defined for phase3" >&2
    exit 2
  fi
  check_phase3_planned_artifacts
  exit $?
fi
if [[ "$LIST_ONLY" -eq 1 ]]; then
  case "$PHASE" in
    phase1) list_phase1 ;;
    phase2) list_phase2 ;;
    phase3) list_phase3 ;;
  esac
  exit 0
fi

if [[ "$PHASE" == "phase3" ]]; then
  check_phase3_planned_artifacts
  if [[ -z "${STRATEGIES_REPO:-}" ]]; then
    echo "STRATEGIES_REPO is required for phase3" >&2
    exit 3
  fi
fi

NT_COMMIT="$(git rev-parse HEAD)"
SHORT_COMMIT="$(git rev-parse --short=12 HEAD)"
RUN_UTC="${ACCOUNTING_RELEASE_UTC:-$(date -u +%Y-%m-%dT%H:%M:%SZ)}"
FILE_UTC="${RUN_UTC//:/-}"
EVIDENCE_ROOT="${ACCOUNTING_EVIDENCE_ROOT:-$ROOT_DIR/docs/sys_docs/_forensics/accounting}"
EVIDENCE_DIR="$EVIDENCE_ROOT/$PHASE"
EVIDENCE_FILE="$EVIDENCE_DIR/${FILE_UTC}-${SHORT_COMMIT}.md"
STRATEGIES_REFERENCE_SHA=""
STRATEGIES_TESTED_SHA="not-exercised"
STRATEGY_SECTION_RESULT="SKIP (reference-only; STRATEGIES_REPO not set)"
if [[ -n "${STRATEGIES_REPO:-}" ]]; then
  if ! STRATEGIES_REFERENCE_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD 2>/dev/null)"; then
    echo "STRATEGIES_REPO is not a readable git checkout: $STRATEGIES_REPO" >&2
    exit 3
  fi
  if [[ -n "${STRATEGIES_COMMIT:-}" && "$STRATEGIES_COMMIT" != "$STRATEGIES_REFERENCE_SHA" ]]; then
    echo "STRATEGIES_COMMIT $STRATEGIES_COMMIT does not match checkout HEAD $STRATEGIES_REFERENCE_SHA" >&2
    exit 3
  fi
  if [[ "$PHASE" == "phase3" ]]; then
    STRATEGIES_INITIAL_STATUS=""
    if STRATEGIES_INITIAL_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
      STRATEGIES_INITIAL_STATUS_CODE=0
    else
      STRATEGIES_INITIAL_STATUS_CODE=$?
    fi
    if [[ "$STRATEGIES_INITIAL_STATUS_CODE" -ne 0 ]]; then
      echo "Unable to verify Strategies checkout status for phase3: $STRATEGIES_REPO" >&2
      exit 3
    fi
    if [[ -n "$STRATEGIES_INITIAL_STATUS" ]]; then
      echo "Strategies checkout must be clean for phase3: $STRATEGIES_REPO" >&2
      exit 3
    fi
  fi
  STRATEGY_SECTION_RESULT="NOT EXERCISED (lane ended before section)"
fi
IMAGE_REVISION="not-participating"

mkdir -p "$EVIDENCE_DIR"
{
  echo "# Accounting release evidence — $PHASE"
  echo
  echo "- NT-V3 commit: \`$NT_COMMIT\`"
  if [[ -n "$STRATEGIES_REFERENCE_SHA" ]]; then
    echo "- Strategies initial reference commit: \`$STRATEGIES_REFERENCE_SHA\` (not yet tested)"
  else
    echo "- Strategies reference-only commit: \`${STRATEGIES_COMMIT:-not-provided}\` (not exercised)"
    echo "- Strategy section: \`$STRATEGY_SECTION_RESULT\`"
  fi
  echo "- UTC run time: \`$RUN_UTC\`"
  echo "- Exact command: \`$ACTUAL_COMMAND\`"
  if [[ "$PHASE" == "phase2" || "$PHASE" == "phase3" ]]; then
    if [[ "$PHASE" == "phase2" ]]; then
      echo "- Runner build mode: \`not-participating\`"
      echo "- Init schema count: \`57 (verified; no deselection)\`"
      echo "- Demo accounting reset: \`NOT EXERCISED (authorization-gated)\`"
      echo "- Operator canary: \`NOT EXERCISED (authorization-gated)\`"
      echo "- Soak: \`NOT EXERCISED (out of scope)\`"
    else
      echo "- Runner build mode: \`NT_CORE_BUILD_MODE=release-wheel\`"
      echo "- Phase 3 Task 3.1 schema/core: \`COLLECTED\`"
      echo "- Phase 3 Task 3.2 client/SDK and strategy entry paths: \`COLLECTED\` (\`tests/accounting/test_strategy_accounting_client.py\`; \`Nautilus_Strategies/tests/test_strategy_accounting_entry_paths.py\`)"
      echo "- Phase 3 Task 3.3 fill/fee/funding attribution: \`COLLECTED\` (\`tests/accounting/test_fill_attribution.py\`; \`Nautilus_Strategies/tests/test_phase3_fill_funding_evidence.py\`)"
      echo "- Phase 3 Task 3.4 strategy wallets/UI: \`COLLECTED\` (\`tests/accounting/test_strategy_wallet_api.py\`; \`tests/ui/accounting_strategy_wallets_manager.spec.js\`)"
      echo "- Phase 3 Task 3.5 reset allocations: \`COLLECTED\` (\`tests/accounting/test_accounting_reset_api.py\`; \`tests/accounting/test_reset_allocations_atomic.py\`)"
    fi
  else
    echo "- Runner build mode: \`NT_CORE_BUILD_MODE=local\`"
    echo "- Init schema count: \`57 (verified; no deselection)\`"
  fi
  echo
  echo "## Output"
  echo
  echo '```text'
} > "$EVIDENCE_FILE"

TEE_PID=""
finish_evidence() {
  local status=$?
  local tee_status=0
  trap - EXIT
  set +e
  if [[ -n "$TEE_PID" ]]; then
    exec 1>&3 2>&4
    if wait "$TEE_PID"; then
      tee_status=0
    else
      tee_status=$?
    fi
  fi
  if [[ "$status" -eq 0 && "$tee_status" -ne 0 ]]; then
    status=$tee_status
  fi
  {
    echo '```'
    echo
    if [[ "$status" -eq 0 ]]; then
      echo "- Result: \`PASS\`"
    else
      echo "- Result: \`FAIL (exit $status)\`"
    fi
    echo "- Strategies tested commit: \`$STRATEGIES_TESTED_SHA\`"
    echo "- Strategy section: \`$STRATEGY_SECTION_RESULT\`"
    echo "- Image revision: \`$IMAGE_REVISION\`"
  } >> "$EVIDENCE_FILE"
  echo "accounting release evidence: $EVIDENCE_FILE"
  exec 3>&- 4>&-
  exit "$status"
}
trap finish_evidence EXIT
exec 3>&1 4>&2
exec > >(tee -a "$EVIDENCE_FILE") 2>&1
TEE_PID=$!

run_child() {
  local section=$1
  shift
  echo
  echo "== $section =="
  print_command "$@"
  if [[ "${ACCOUNTING_RELEASE_INJECT_FAIL_SECTION:-}" == "$section" ]]; then
    echo "injecting deliberate test failure in $section"
    local trailing_lines="${ACCOUNTING_RELEASE_INJECT_TRAILING_LINES:-0}"
    if [[ ! "$trailing_lines" =~ ^[0-9]+$ ]]; then
      echo "ACCOUNTING_RELEASE_INJECT_TRAILING_LINES must be numeric"
      return 2
    fi
    local line_number
    for ((line_number = 1; line_number <= trailing_lines; line_number++)); do
      printf 'trailing-child-line-%04d\n' "$line_number"
    done
    return 97
  fi
  "$@"
}

if [[ "$PHASE" == "phase3" ]]; then
  run_child phase3-settings-reuse-contract \
    python3 -m pytest -q \
      tests/accounting/test_release_lane.py::test_phase3_plan_is_explicitly_scoped \
      tests/accounting/test_release_lane.py::test_phase3_checkpoint_is_clear_before_feature_artifacts_exist \
      tests/accounting/test_release_lane.py::test_phase3_checkpoint_rejects_materialized_planned_artifact \
      tests/accounting/test_release_lane.py::test_phase3_checkpoint_accepts_collected_reset_artifacts \
      tests/accounting/test_release_lane.py::test_preflight_validates_resolved_runner_environment_not_raw_occurrences \
      tests/accounting/test_release_lane.py::test_phase3_platform_and_runner_mode_wiring_defaults_off \
      tests/accounting/test_release_lane.py::test_hard_do_not_create_registry \
      tests/accounting/test_release_lane.py::test_phase3_hard_do_not_create_registry \
      tests/accounting/test_release_lane.py::test_phase3_wallet_route_guard_catches_decorator_bypass_forms \
      tests/accounting/test_release_lane.py::test_designated_reuse_seams_remain_canonical \
      tests/test_sdk_settings.py::test_from_env_defaults_when_unset \
      tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_accepts_only_supported_values \
      tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_defaults_off_and_is_immutable \
      tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_rejects_unsupported_values \
      tests/test_sdk_settings.py::test_settings_imports_from_runner_sdk_bind_mount_topology \
      tests/test_sdk_settings.py::test_settings_uses_unambiguous_package_relative_risk_calendar_import

  run_child phase3-schema \
    python3 -m pytest -q \
      tests/accounting/test_014_strategy_accounting.py \
      tests/accounting/test_015_nui_pnl_misattribution.py \
      tests/test_p1_05_role_separation_grants.py

  run_child phase3-client-sdk \
    python3 -m pytest -q "${PHASE3_CLIENT_SDK_TESTS[@]}"

  run_child phase3-attribution \
    python3 -m pytest -q "${PHASE3_ATTRIBUTION_TESTS[@]}"

  run_child phase3-wallet \
    python3 -m pytest -q "${PHASE3_WALLET_TESTS[@]}"

  run_child phase3-reset \
    python3 -m pytest -q "${PHASE3_RESET_TESTS[@]}"

  run_child phase3-ui-build \
    npm --prefix nui/manager/static/v3 run build

  run_child phase3-ui-contract \
    python3 -m pytest -q "${PHASE3_UI_CONTRACT_TESTS[@]}"

  run_child phase3-ui \
    npx playwright test --config tests/ui/playwright.config.js \
      "${PHASE3_UI_TESTS[@]}"

  run_child phase3-core-wheel \
    ./scripts/build-nautilus-wheel.sh

  CORE_IMAGE="nt-v3-accounting-phase3-core:$SHORT_COMMIT"
  run_child phase3-core-image \
    docker build \
      --build-arg NT_CORE_BUILD_MODE=release-wheel \
      --build-arg NTV3_BUILD_COMMIT="$NT_COMMIT" \
      --build-arg NTV3_BUILD_DATE="$RUN_UTC" \
      --build-arg NTV3_BUILD_SOURCE=accounting-phase3 \
      --tag "$CORE_IMAGE" \
      --file runner/Dockerfile \
      .
  IMAGE_REVISION="$(docker image inspect --format '{{.Id}}' "$CORE_IMAGE")"

  PHASE3_CORE_PATHS=()
  for test_path in "${PHASE3_CORE_TESTS[@]}"; do
    PHASE3_CORE_PATHS+=(
      "/opt/ntv3-venv/lib/python3.12/site-packages/tests/${test_path#nautilus_core/tests/}"
    )
  done
  run_child phase3-core-tests \
    docker run --rm --user 0 \
      --volume "$ROOT_DIR:/work:ro" \
      --volume "$ROOT_DIR/nautilus_core/tests:/opt/ntv3-venv/lib/python3.12/site-packages/tests:ro" \
      --workdir /tmp \
      --entrypoint /bin/sh \
      "$CORE_IMAGE" \
      -c 'python -m pip install --quiet "pytest>=7.4.4,<8.0.0" pytest-asyncio==0.23.8 pytest-timeout "pytest-mock>=3.15.1,<4.0.0" "aiohttp>=3.13.3,<4.0.0" "pytest-aiohttp>=1.1.0,<2.0.0" && exec python -m pytest -q -p no:cacheprovider --import-mode=importlib "$@"' \
      accounting-phase3-core-tests "${PHASE3_CORE_PATHS[@]}"

  if [[ -n "${STRATEGIES_REPO:-}" ]]; then
    if ! STRATEGIES_PRETEST_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"; then
      STRATEGY_SECTION_RESULT="UNVERIFIED (pre-test HEAD unreadable)"
      echo "Unable to verify Strategies checkout HEAD before Phase 3 tests" >&2
      exit 4
    fi
    if [[ "$STRATEGIES_PRETEST_SHA" != "$STRATEGIES_REFERENCE_SHA" ]]; then
      echo "Strategies checkout HEAD changed before Phase 3 tests" >&2
      exit 4
    fi
    STRATEGIES_PRETEST_STATUS=""
    if STRATEGIES_PRETEST_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
      STRATEGIES_PRETEST_STATUS_CODE=0
    else
      STRATEGIES_PRETEST_STATUS_CODE=$?
    fi
    if [[ "$STRATEGIES_PRETEST_STATUS_CODE" -ne 0 ]]; then
      STRATEGY_SECTION_RESULT="UNVERIFIED (pre-test status unreadable)"
      echo "Unable to verify Strategies checkout status before Phase 3 tests" >&2
      exit 4
    fi
    if [[ -n "$STRATEGIES_PRETEST_STATUS" ]]; then
      echo "Strategies checkout must be clean before Phase 3 tests" >&2
      exit 4
    fi
    pushd "$STRATEGIES_REPO" >/dev/null
    STRATEGY_SECTION_RESULT="STARTED (Phase 3 Tasks 3.2+3.3 strategy paths/evidence)"
    if run_child phase3-strategies \
      env PYTHONPATH="$STRATEGIES_REPO" python3 -m pytest -q \
        "${PHASE3_STRATEGIES_TESTS[@]}"; then
      STRATEGY_TEST_STATUS=0
    else
      STRATEGY_TEST_STATUS=$?
    fi
    popd >/dev/null
    if ! STRATEGIES_POSTTEST_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"; then
      STRATEGY_SECTION_RESULT="UNVERIFIED (post-test HEAD unreadable)"
      exit 4
    fi
    STRATEGIES_POSTTEST_STATUS=""
    if STRATEGIES_POSTTEST_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
      STRATEGIES_POSTTEST_STATUS_CODE=0
    else
      STRATEGIES_POSTTEST_STATUS_CODE=$?
    fi
    if [[ "$STRATEGIES_POSTTEST_STATUS_CODE" -ne 0 ]]; then
      STRATEGY_SECTION_RESULT="UNVERIFIED (post-test status unreadable)"
      exit 4
    fi
    if [[ "$STRATEGIES_POSTTEST_SHA" != "$STRATEGIES_PRETEST_SHA" ]] \
       || [[ -n "$STRATEGIES_POSTTEST_STATUS" ]]; then
      STRATEGY_SECTION_RESULT="UNSTABLE (checkout changed during Phase 3 tests)"
      exit 4
    fi
    STRATEGIES_TESTED_SHA="$STRATEGIES_POSTTEST_SHA"
    if [[ "$STRATEGY_TEST_STATUS" -ne 0 ]]; then
      STRATEGY_SECTION_RESULT="FAILED (exit $STRATEGY_TEST_STATUS)"
      exit "$STRATEGY_TEST_STATUS"
    fi
    STRATEGY_SECTION_RESULT="PASSED (Phase 3 Tasks 3.2+3.3 strategy paths/evidence; clean stable checkout)"
  else
    echo
    echo "== phase3-strategies =="
    echo "SKIP: set STRATEGIES_REPO to collect the external Phase 3 strategy tests"
  fi
  exit 0
fi

if [[ "$PHASE" == "phase2" ]]; then
  run_child phase2-schema \
    python3 -m pytest -q "${PHASE2_SCHEMA_TESTS[@]}"

  run_child phase2-ledger \
    python3 -m pytest -q "${PHASE2_LEDGER_TESTS[@]}"

  run_child phase2-reset-restart \
    python3 -m pytest -q "${PHASE2_RESET_RESTART_TESTS[@]}"

  run_child phase2-calendar \
    python3 -m pytest -q "${PHASE2_CALENDAR_TESTS[@]}"

  run_child phase2-rebuild-reconciliation \
    python3 -m pytest -q "${PHASE2_REBUILD_RECONCILIATION_TESTS[@]}"

  run_child phase2-reuse-do-not-create \
    python3 -m pytest -q tests/accounting/test_release_lane.py -k \
      "hard_do_not_create_registry or designated_reuse_seams_remain_canonical"

  PG_IMAGE="nt-v3-accounting-postgres-test:$SHORT_COMMIT"
  run_child phase2-ui-postgres-build \
    docker build \
    --tag "$PG_IMAGE" \
    --file postgres/Dockerfile \
    .
  PG_IMAGE_REVISION="$(docker image inspect --format '{{.Id}}' "$PG_IMAGE")"
  IMAGE_REVISION="postgres=$PG_IMAGE_REVISION"

  run_child phase2-ui-screenshot-chain \
    env NT_V3_PG_IMAGE="$PG_IMAGE" \
    npx playwright test --config tests/ui/playwright.config.js "${UI_TESTS[@]}"

  exit 0
fi

run_child manager-sdk-schema \
  python3 -m pytest -q "${MANAGER_SDK_SCHEMA_TESTS[@]}"

run_child source-schema-reuse \
  python3 -m pytest -q tests/accounting/test_release_lane.py -k \
  "hard_do_not_create_registry or designated_reuse_seams_remain_canonical"

run_child safety-regressions \
  python3 -m pytest -q "${SAFETY_TESTS[@]}"

if [[ -n "${STRATEGIES_REPO:-}" ]]; then
  if ! STRATEGIES_PRETEST_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"; then
    STRATEGY_SECTION_RESULT="UNVERIFIED (pre-test HEAD unreadable)"
    echo "Unable to verify Strategies checkout HEAD before tests: $STRATEGIES_REPO" >&2
    exit 4
  fi
  STRATEGIES_PRETEST_STATUS=""
  if STRATEGIES_PRETEST_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
    STRATEGIES_PRETEST_STATUS_CODE=0
  else
    STRATEGIES_PRETEST_STATUS_CODE=$?
  fi
  if [[ "$STRATEGIES_PRETEST_STATUS_CODE" -ne 0 ]]; then
    STRATEGY_SECTION_RESULT="UNVERIFIED (pre-test status unreadable)"
    echo "Unable to verify Strategies checkout status before tests: $STRATEGIES_REPO" >&2
    exit 4
  fi
  if [[ -n "$STRATEGIES_PRETEST_STATUS" ]]; then
    STRATEGY_SECTION_RESULT="DIRTY (checkout dirty before tests)"
    echo "Strategies checkout must be clean before tests: $STRATEGIES_REPO" >&2
    exit 4
  fi
  if [[ "$STRATEGIES_PRETEST_SHA" != "$STRATEGIES_REFERENCE_SHA" ]]; then
    STRATEGY_SECTION_RESULT="UNSTABLE (HEAD changed before tests)"
    echo "Strategies checkout HEAD changed before tests: $STRATEGIES_REFERENCE_SHA -> $STRATEGIES_PRETEST_SHA" >&2
    exit 4
  fi
  if [[ -n "${STRATEGIES_COMMIT:-}" && "$STRATEGIES_COMMIT" != "$STRATEGIES_PRETEST_SHA" ]]; then
    STRATEGY_SECTION_RESULT="UNVERIFIED (STRATEGIES_COMMIT mismatch before tests)"
    echo "STRATEGIES_COMMIT $STRATEGIES_COMMIT does not match pre-test checkout HEAD $STRATEGIES_PRETEST_SHA" >&2
    exit 4
  fi
  pushd "$STRATEGIES_REPO" >/dev/null
  STRATEGY_SECTION_RESULT="STARTED (see section output and lane result)"
  if run_child strategy-safety-regressions \
    env PYTHONPATH="$STRATEGIES_REPO" python3 -m pytest -q "${STRATEGY_TESTS[@]}"; then
    STRATEGY_TEST_STATUS=0
  else
    STRATEGY_TEST_STATUS=$?
  fi
  popd >/dev/null
  if ! STRATEGIES_POSTTEST_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"; then
    STRATEGIES_TESTED_SHA="unverified (post-test HEAD unreadable)"
    STRATEGY_SECTION_RESULT="UNVERIFIED (post-test HEAD unreadable; test exit $STRATEGY_TEST_STATUS)"
    exit 4
  fi
  if [[ "$STRATEGIES_POSTTEST_SHA" != "$STRATEGIES_PRETEST_SHA" ]]; then
    STRATEGIES_TESTED_SHA="unverified (started $STRATEGIES_PRETEST_SHA; ended $STRATEGIES_POSTTEST_SHA)"
    STRATEGY_SECTION_RESULT="UNSTABLE (HEAD changed during tests; test exit $STRATEGY_TEST_STATUS)"
    echo "Strategies checkout HEAD changed during tests: $STRATEGIES_PRETEST_SHA -> $STRATEGIES_POSTTEST_SHA" >&2
    exit 4
  fi
  if STRATEGIES_POSTTEST_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
    STRATEGIES_POSTTEST_STATUS_CODE=0
  else
    STRATEGIES_POSTTEST_STATUS_CODE=$?
  fi
  if [[ "$STRATEGIES_POSTTEST_STATUS_CODE" -ne 0 ]]; then
    STRATEGIES_TESTED_SHA="unverified ($STRATEGIES_POSTTEST_SHA; post-test status unreadable)"
    STRATEGY_SECTION_RESULT="UNVERIFIED (post-test status unreadable; test exit $STRATEGY_TEST_STATUS)"
    exit 4
  fi
  if [[ -n "$STRATEGIES_POSTTEST_STATUS" ]]; then
    STRATEGIES_TESTED_SHA="unverified ($STRATEGIES_POSTTEST_SHA; checkout dirty after tests)"
    STRATEGY_SECTION_RESULT="DIRTY (checkout changed during tests; test exit $STRATEGY_TEST_STATUS)"
    echo "Strategies checkout became dirty during tests: $STRATEGIES_REPO" >&2
    exit 4
  fi
  STRATEGIES_TESTED_SHA="$STRATEGIES_POSTTEST_SHA"
  if [[ "$STRATEGY_TEST_STATUS" -eq 0 ]]; then
    STRATEGY_SECTION_RESULT="PASSED (clean, stable checkout verified)"
  else
    STRATEGY_SECTION_RESULT="FAILED (exit $STRATEGY_TEST_STATUS; clean, stable checkout verified)"
    exit "$STRATEGY_TEST_STATUS"
  fi
else
  echo
  echo "== strategy-safety-regressions =="
  echo "SKIP: set STRATEGIES_REPO to run the reference-repository gate"
fi

CORE_IMAGE="nt-v3-accounting-core-test:$SHORT_COMMIT"
IMAGE_REVISION="pending:$CORE_IMAGE"
run_child vendored-core-build \
  docker build \
  --build-arg NT_CORE_BUILD_MODE=local \
  --build-arg NTV3_BUILD_COMMIT="$NT_COMMIT" \
  --build-arg NTV3_BUILD_DATE="$RUN_UTC" \
  --build-arg NTV3_BUILD_SOURCE=accounting-release \
  --tag "$CORE_IMAGE" \
  --file runner/Dockerfile \
  .
IMAGE_REVISION="$(docker image inspect --format '{{.Id}}' "$CORE_IMAGE")"

CORE_TEST_PATHS=()
for test_path in "${CORE_TESTS[@]}"; do
  CORE_TEST_PATHS+=("/work/$test_path")
done
run_child vendored-core-tests \
  docker run --rm --user 0 \
  --volume "$ROOT_DIR:/work:ro" \
  --volume "$ROOT_DIR/nautilus_core/tests/test_data:/opt/ntv3-venv/lib/python3.12/site-packages/tests/test_data:ro" \
  --workdir /tmp \
  --entrypoint /bin/sh \
  "$CORE_IMAGE" \
  -c 'python -m pip install --quiet "pytest>=7.4.4,<8.0.0" pytest-asyncio==0.23.8 pytest-timeout && exec python -m pytest -q --import-mode=importlib "$@"' \
  accounting-core-tests "${CORE_TEST_PATHS[@]}"

PG_IMAGE="nt-v3-accounting-postgres-test:$SHORT_COMMIT"
run_child selected-ui-postgres-build \
  docker build \
  --tag "$PG_IMAGE" \
  --file postgres/Dockerfile \
  .
PG_IMAGE_REVISION="$(docker image inspect --format '{{.Id}}' "$PG_IMAGE")"
IMAGE_REVISION="runner=$IMAGE_REVISION; postgres=$PG_IMAGE_REVISION"

run_child selected-ui \
  env NT_V3_PG_IMAGE="$PG_IMAGE" \
  npx playwright test --config tests/ui/playwright.config.js "${UI_TESTS[@]}"
