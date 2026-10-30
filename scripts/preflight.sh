#!/usr/bin/env bash
# preflight.sh — verifies system can run the stack
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# Pick up operator port overrides from .env (NT_V3_MANAGER_PORT, NT_V3_POSTGRES_PORT, …)
[[ -f .env ]] && set -a && source .env && set +a

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
PASS=0; WARN=0; FAIL=0
chk()  { echo -e "${GRN}[ ok ]${RST} $*"; PASS=$((PASS+1)); }
warn() { echo -e "${YEL}[warn]${RST} $*"; WARN=$((WARN+1)); }
fail() { echo -e "${RED}[FAIL]${RST} $*"; FAIL=$((FAIL+1)); }

validate_strategy_accounting_runner_envs() {
  local expected_accounting_mode=$1
  local expected_reservation_mode=$2
  shift 2
  "$@" config --format json | python3 -c '
# BEGIN_STRATEGY_ACCOUNTING_COMPOSE_VALIDATOR
import json
import sys


def as_mapping(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, list):
        result = {}
        for item in value:
            if isinstance(item, str) and "=" in item:
                key, resolved = item.split("=", 1)
                result[key] = resolved
        return result
    return {}


expected_accounting = sys.argv[1]
expected_reservation = sys.argv[2]
if expected_accounting not in {"off", "shadow", "display"}:
    print("STRATEGY_ACCOUNTING_MODE expectation is invalid", file=sys.stderr)
    raise SystemExit(1)
if expected_reservation not in {"off", "observe", "enforce"}:
    print("CAPITAL_RESERVATION_MODE expectation is invalid", file=sys.stderr)
    raise SystemExit(1)
try:
    model = json.load(sys.stdin)
except json.JSONDecodeError:
    print("unable to parse rendered Compose model", file=sys.stderr)
    raise SystemExit(1)
runner_services = []
for name, service in model.get("services", {}).items():
    labels = as_mapping(service.get("labels", {}))
    image = str(service.get("image", ""))
    if "nautilus.strategy_id" in labels or "nt-v3-nautilus-runner" in image:
        runner_services.append((name, as_mapping(service.get("environment", {}))))

if not runner_services:
    print("no runnable strategy service found in rendered Compose model", file=sys.stderr)
    raise SystemExit(1)

invalid = []
for name, environment in runner_services:
    actual_accounting = environment.get("STRATEGY_ACCOUNTING_MODE")
    actual_reservation = environment.get("CAPITAL_RESERVATION_MODE")
    if (
        actual_accounting not in {"off", "shadow", "display"}
        or actual_reservation not in {"off", "observe", "enforce"}
        or actual_accounting != expected_accounting
        or actual_reservation != expected_reservation
    ):
        invalid.append(name)

if invalid:
    print(
        "rendered runner service has missing/empty/invalid STRATEGY_ACCOUNTING_MODE or CAPITAL_RESERVATION_MODE: "
        + ", ".join(sorted(invalid)),
        file=sys.stderr,
    )
    raise SystemExit(1)
# END_STRATEGY_ACCOUNTING_COMPOSE_VALIDATOR
' "$expected_accounting_mode" "$expected_reservation_mode"
}

echo -e "${BLU}NT-V3 preflight${RST}"
echo ""

# ── Toolchain ───────────────────────────────────────────────────────────────
echo "── Toolchain ──"
command -v docker         >/dev/null 2>&1 && chk "docker installed"           || fail "docker not found — run ./scripts/bootstrap.sh"
docker compose version    >/dev/null 2>&1 && chk "docker compose plugin"      || fail "docker compose plugin not found"
command -v curl           >/dev/null 2>&1 && chk "curl installed"             || fail "curl not found"
command -v git            >/dev/null 2>&1 && chk "git installed"              || warn "git not found (only needed for upgrades)"

# ── Daemon reachable ────────────────────────────────────────────────────────
echo ""
echo "── Docker daemon ──"
if docker ps >/dev/null 2>&1; then
  chk "docker daemon reachable as $(id -un)"
else
  fail "docker daemon not reachable. Either:"
  echo "       (a) Daemon is not running: sudo systemctl start docker"
  echo "       (b) User '$(id -un)' is not in 'docker' group: sudo usermod -aG docker $(id -un) && newgrp docker"
fi

# ── Disk ────────────────────────────────────────────────────────────────────
echo ""
echo "── Disk ──"
AVAIL_GB=$(df -BG --output=avail "$REPO_ROOT" | tail -1 | tr -d ' G')
if [[ $AVAIL_GB -ge 10 ]]; then
  chk "${AVAIL_GB} GB free on $REPO_ROOT"
elif [[ $AVAIL_GB -ge 5 ]]; then
  warn "Only ${AVAIL_GB} GB free on $REPO_ROOT (need ~5 GB for image build + PG data)"
else
  fail "Only ${AVAIL_GB} GB free — too tight. Free space first."
fi

# ── Ports ───────────────────────────────────────────────────────────────────
echo ""
echo "── Ports ──"
check_port() {
  local port=$1 desc=$2
  if ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE ":${port}$"; then
    fail "Port $port already bound — $desc will conflict. Free it or change the env var."
  else
    chk "Port $port free ($desc)"
  fi
}
PORT_MGR="${NT_V3_MANAGER_PORT:-8095}"
PORT_PG="${NT_V3_POSTGRES_PORT:-5433}"
check_port "$PORT_MGR" "manager"
check_port "$PORT_PG"  "postgres"

# ── Secrets ─────────────────────────────────────────────────────────────────
echo ""
echo "── Secrets ──"
SECRETS=(
  nautilus_ui_password
  nautilus_ui_secret
  pg_password
  pg_dsn
  pg_marketdata_dsn
  trading_ops_dsn
)
ACCOUNTING_MODE="${ACCOUNTING_MODE:-off}"
STRATEGY_ACCOUNTING_MODE="${STRATEGY_ACCOUNTING_MODE-off}"
CAPITAL_RESERVATION_MODE="${CAPITAL_RESERVATION_MODE-off}"
if [[ -z "${RISK_TIMEZONE:-}" ]]; then
  fail "RISK_TIMEZONE is required; rerun ./scripts/init-secrets.sh"
elif ! python3 - "${RISK_TIMEZONE}" <<'PY'
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
try:
    ZoneInfo(sys.argv[1])
except (ZoneInfoNotFoundError, ValueError):
    raise SystemExit(1)
PY
then
  fail "RISK_TIMEZONE=${RISK_TIMEZONE} is an invalid IANA timezone"
else
  chk "RISK_TIMEZONE=${RISK_TIMEZONE} is a valid IANA timezone"
  SERVER_RISK_TIMEZONE="$(./scripts/init-secrets.sh --detect-risk-timezone)"
  if [[ "${SERVER_RISK_TIMEZONE}" != "${RISK_TIMEZONE}" ]]; then
    warn "Persisted RISK_TIMEZONE=${RISK_TIMEZONE} differs from server timezone ${SERVER_RISK_TIMEZONE}; the persisted risk day remains unchanged"
  fi
fi
case "$ACCOUNTING_MODE" in
  off|observe|display) ;;
  *) fail "ACCOUNTING_MODE=${ACCOUNTING_MODE} is invalid (expected off|observe|display)" ;;
esac
case "$STRATEGY_ACCOUNTING_MODE" in
  off|shadow|display) ;;
  *) fail "STRATEGY_ACCOUNTING_MODE=${STRATEGY_ACCOUNTING_MODE} is invalid (expected off|shadow|display)" ;;
esac
case "$CAPITAL_RESERVATION_MODE" in
  off|observe|enforce) ;;
  *) fail "CAPITAL_RESERVATION_MODE=${CAPITAL_RESERVATION_MODE} is invalid (expected off|observe|enforce)" ;;
esac
if [[ "$ACCOUNTING_MODE" != "off" ]]; then
  SECRETS+=(accounting_dsn accounting_manager_dsn "binance_${ACCOUNTING_BINANCE_MODE:-demo}_api_key" "binance_${ACCOUNTING_BINANCE_MODE:-demo}_api_secret")
  [[ -n "${ACCOUNTING_ACCOUNT_NAMESPACE:-}" ]] \
    || fail "ACCOUNTING_ACCOUNT_NAMESPACE is required when ACCOUNTING_MODE=${ACCOUNTING_MODE}"
fi
SECRETS_DIR="$REPO_ROOT/secrets"
if [[ ! -d "$SECRETS_DIR" ]]; then
  fail "secrets/ directory missing — run ./scripts/init-secrets.sh"
else
  for s in "${SECRETS[@]}"; do
    if [[ -s "$SECRETS_DIR/${s}.secret" ]]; then
      chk "secrets/${s}.secret present + non-empty"
    else
      fail "secrets/${s}.secret missing or empty — run ./scripts/init-secrets.sh"
    fi
  done
fi

# ── Strategy plugin overlays ────────────────────────────────────────────────
# Validate that operator has provided STRATEGIES_DIR + at least one overlay.
# Without this, start.sh succeeds but no trading occurs (silent failure mode).
echo ""
echo "── Strategy plugins ──"
source "$REPO_ROOT/scripts/lib/_overlay_args.sh"
RUNNER_OVERLAYS=()
collect_overlay_names RUNNER_OVERLAYS
RUNNER_COMPOSE_ARGS=(-f docker-compose.yml)
collect_overlay_args RUNNER_COMPOSE_ARGS
overlay_count=${#RUNNER_OVERLAYS[@]}
if [[ "$overlay_count" -eq 0 ]]; then
  warn "No strategy overlays found in strategies.d/*.yml — platform will run with zero strategies. Copy strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example to <name>.yml to add one."
else
  chk "$overlay_count strategy overlay(s) found in strategies.d/"
  if validate_strategy_accounting_runner_envs \
    "$STRATEGY_ACCOUNTING_MODE" "$CAPITAL_RESERVATION_MODE" \
    docker compose "${RUNNER_COMPOSE_ARGS[@]}"; then
    chk "rendered runner environments set STRATEGY_ACCOUNTING_MODE=${STRATEGY_ACCOUNTING_MODE} and CAPITAL_RESERVATION_MODE=${CAPITAL_RESERVATION_MODE}"
  else
    fail "rendered runner environments must explicitly receive STRATEGY_ACCOUNTING_MODE=${STRATEGY_ACCOUNTING_MODE} and CAPITAL_RESERVATION_MODE=${CAPITAL_RESERVATION_MODE}"
  fi
  if [[ -z "${STRATEGIES_DIR:-}" ]]; then
    fail "STRATEGIES_DIR not set in .env — overlays will fail to mount strategy code. Set STRATEGIES_DIR=<absolute host path to your strategy code repo> in .env."
  elif [[ "${STRATEGIES_DIR}" != /* ]]; then
    # Compose resolves bind-mount sources from the CWD of the `docker compose`
    # invocation, not the compose file location. A relative STRATEGIES_DIR
    # silently mounts the wrong path if compose is ever run from a different
    # directory — fail loudly here instead.
    fail "STRATEGIES_DIR=${STRATEGIES_DIR} is not an absolute path. Compose resolves bind mounts from the invocation CWD; a relative path can silently mount the wrong directory. Use an absolute path."
  elif [[ ! -d "${STRATEGIES_DIR}" ]]; then
    fail "STRATEGIES_DIR=${STRATEGIES_DIR} does not exist on host. Verify path or update .env."
  else
    chk "STRATEGIES_DIR=${STRATEGIES_DIR} exists"
  fi
fi

# ── Compose validation ──────────────────────────────────────────────────────
echo ""
echo "── Compose ──"
docker compose -f docker-compose.yml     config -q 2>/dev/null && chk "docker-compose.yml syntax valid"     || fail "docker-compose.yml syntax error"
docker compose -f docker-compose.dev.yml config -q 2>/dev/null && chk "docker-compose.dev.yml syntax valid" || fail "docker-compose.dev.yml syntax error"

# ── Summary ─────────────────────────────────────────────────────────────────
echo ""
echo "──────────────────────────────────────────"
echo -e "${GRN}${PASS} pass${RST}  ${YEL}${WARN} warn${RST}  ${RED}${FAIL} fail${RST}"
echo "──────────────────────────────────────────"
[[ $FAIL -eq 0 ]] || exit 1
