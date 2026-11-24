#!/usr/bin/env bash
# provision-db-credentials.sh — one entry point to register per-role Postgres
# credentials and place them in every location the platform needs.
#
# WHY THIS EXISTS
#   init-secrets.sh composes EVERY DSN as the superuser `nt_trading_ops` with a
#   single `pg_password` (init-secrets.sh:68-74). Role separation (T-P1-05)
#   needs each service to connect as a distinct, least-privilege role with its
#   own password. Doing that by hand means editing N password files + N DSN
#   files + running ad-hoc `ALTER ROLE` per role and hoping the DSN string
#   matches — drift-prone and outage-prone. This tool does all of it from one
#   command, and VERIFIES each credential authenticates BEFORE any service is
#   repointed onto it.
#
# WHAT IT TOUCHES (per role in the ROLES table below)
#   1. secrets/pg_<role>_password.secret   — the raw password (0600)
#   2. secrets/<dsn_slot>.secret           — postgresql://<role>:<pw>@host/db
#   3. (with --apply) live DB              — ALTER ROLE <role> LOGIN PASSWORD
#   4. (verify)                            — connect AS <role> → SELECT 1
#
# MODES / FLAGS
#   (default)          stage: write secret + DSN files, print the ALTER ROLE
#                      SQL, then verify any roles whose password is already live.
#   --apply            also run the ALTER ROLE ... LOGIN PASSWORD live (use at
#                      the drain-checked window), then verify every role.
#   --verify           only auth-test each role's credential against the live DB.
#   --rotate <role>    MODIFIER: force-regenerate ONE role's password + files.
#                      Composes with --apply (regenerate + push live) or runs
#                      in stage mode alone (regenerate files only).
#   --help
#
# SAFETY
#   The password never appears in any process's argv: --apply feeds it to psql
#   via an environment variable read with \getenv (env is in /proc/<pid>/environ,
#   not `ps`), and PASSWORD :'pw' lets psql quote it (no dollar-quote breakout);
#   --verify authenticates with PGPASSWORD (env), not an inline DSN. Residual:
#   ALTER ROLE ... PASSWORD sends a quoted literal to the server, so it can land
#   in the server log IF log_statement is 'ddl'/'all' (default 'none' → clear).
#   Secret files are 0600; ./secrets is gitignored. The tool only ensures
#   LOGIN + password (creating the role with LOGIN if missing). GRANTs are owned
#   by the role-separation migration, not here.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
log()  { echo -e "${BLU}[cred]${RST} $*" >&2; }
ok()   { echo -e "${GRN}[ ok ]${RST} $*" >&2; }
warn() { echo -e "${YEL}[warn]${RST} $*" >&2; }
die()  { echo -e "${RED}[fail]${RST} $*" >&2; exit 1; }

PG_CONTAINER="${PG_CONTAINER:-nt-v3-postgres}"
PG_HOST="${PG_HOST:-postgres}"       # hostname services use on nautilus-net
PG_PORT="${PG_PORT:-5432}"
PG_DB="${PG_DB:-nt_trading}"
PG_BOOTSTRAP_USER="${PG_BOOTSTRAP_USER:-nt_trading_ops}"

# ── ROLES table — role | dsn_slot (secret filename base) | description ────────
# dsn_slot is the secrets/<slot>.secret file that the service's *_DSN_FILE env
# points at. Add a role by adding one line here.
ROLES=(
  "strategy_user|pg_strategy_dsn|6 strategy runners (POSTGRES_DSN_FILE/TRADING_OPS_DSN_FILE)"
  "marketdata_writer|pg_marketdata_dsn|binance-data-updater (PG_MARKETDATA_DSN_FILE)"
  "marketdata_reader|pg_reader_dsn|health-monitor (read-only)"
  "relay_rw|pg_relay_dsn|telegram-relay (scoped read + relay_state/command writes)"
  "identity_repair_manager|identity_repair_manager_dsn|manager identity-repair read + intent capability only"
  "identity_repair_executor|pg_identity_repair_executor_dsn|audited Futures bridge claim/apply/verification capability only"
  "accounting_coordinator|accounting_dsn|Phase-1 signed observation writer only"
  "accounting_manager|accounting_manager_dsn|manager accounting reads + approved reset/reconciliation functions only"
)

role_known() {  # is $1 a role in the ROLES table?
  local e; for e in "${ROLES[@]}"; do [[ "${e%%|*}" == "$1" ]] && return 0; done; return 1
}

# ── helpers ──────────────────────────────────────────────────────────────────
urlencode() {  # RFC3986 for DSN userinfo. LC_ALL=C so ${s:i:1} iterates BYTES
  local LC_ALL=C s="$1" out="" c i
  for (( i=0; i<${#s}; i++ )); do
    c="${s:$i:1}"
    case "$c" in
      [a-zA-Z0-9.~_-]) out+="$c" ;;
      *) printf -v c '%%%02X' "'$c"; out+="$c" ;;
    esac
  done
  printf '%s' "$out"
}

write_file() {  # write_file <path> <value> [mode]
  local path="$1" value="$2" mode="${3:-600}"
  printf '%s' "$value" > "$path"
  chmod "$mode" "$path"
}

ensure_password() {  # ensure secrets/pg_<role>_password.secret exists; echo it to stdout
  local role="$1" force="${2:-}" pwfile="secrets/pg_${role}_password.secret" value
  if [[ -s "$pwfile" && -z "$force" ]]; then
    cat "$pwfile"; return
  fi
  local prompt="? Password for role '${role}' [Enter = random 32-byte hex]: "
  read -rsp "$prompt" value </dev/tty; echo >&2
  [[ -z "$value" ]] && value="$(openssl rand -hex 32)"
  # Custom passwords must be ASCII (urlencode is byte-safe, but a non-ASCII pw
  # is a footgun across the file/DSN/DB round-trip); hex defaults are ASCII.
  LC_ALL=C; case "$value" in *[!$'\x20'-$'\x7e']*) die "password for ${role} has non-ASCII/control chars — use ASCII";; esac
  write_file "$pwfile" "$value"
  ok "wrote ${pwfile}"
  printf '%s' "$value"
}

compose_dsn() {  # compose_dsn <role> <password> <dsn_slot>  (always (re)writes the slot)
  local role="$1" pw="$2" slot="$3" enc; enc="$(urlencode "$pw")"
  write_file "secrets/${slot}.secret" "postgresql://${role}:${enc}@${PG_HOST}:${PG_PORT}/${PG_DB}"
  ok "wrote secrets/${slot}.secret  (${role}@${PG_HOST}/${PG_DB})"
}

apply_role() {  # ensure LOGIN + set password live. Password via env+\getenv (never argv),
                # PASSWORD :'pw' so psql quotes it (no dollar-quote breakout).
  local role="$1" pw="$2"
  ROLE_NEW_PW="$pw" docker exec -i -e ROLE_NEW_PW -u postgres "$PG_CONTAINER" \
    psql -U "$PG_BOOTSTRAP_USER" -v ON_ERROR_STOP=1 -q "$PG_DB" <<SQL
\getenv rolepw ROLE_NEW_PW
DO \$do\$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${role}') THEN
    EXECUTE format('CREATE ROLE %I LOGIN', '${role}');
  ELSE
    EXECUTE format('ALTER ROLE %I LOGIN', '${role}');
  END IF;
END
\$do\$;
ALTER ROLE ${role} PASSWORD :'rolepw';
SQL
  ok "applied LOGIN + password for ${role} on ${PG_CONTAINER}"
}

verify_role() {  # auth-test AS the role via the SAME host + auth path services use.
  # Must NOT use localhost/127.0.0.1: pg_hba trusts those (no password check),
  # so a localhost probe passes even with a wrong password — a false-positive
  # gate. Host PG_HOST (`postgres` → the container's nautilus-net IP) hits the
  # `host all all all scram-sha-256` rule, which validates the password.
  # PGPASSWORD (env), not an inline DSN, so the password is never in argv.
  local role="$1" pw="$2"
  if docker exec -e PGPASSWORD="$pw" "$PG_CONTAINER" \
       psql "host=${PG_HOST} port=${PG_PORT} dbname=${PG_DB} user=${role}" \
       -tAc 'select 1' >/dev/null 2>&1; then
    ok "verify ${role}: authentication OK"
  else
    warn "verify ${role}: FAILED (role missing, wrong password, or LOGIN not set — run with --apply)"
    return 1
  fi
}

# ── arg parse ─────────────────────────────────────────────────────────────────
MODE="stage"; ROTATE_ROLE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply)  MODE="apply" ;;
    --verify) MODE="verify" ;;
    --rotate)
      ROTATE_ROLE="${2:-}"
      [[ -n "$ROTATE_ROLE" && "$ROTATE_ROLE" != --* ]] || die "usage: --rotate <role>"
      role_known "$ROTATE_ROLE" || die "--rotate: unknown role '${ROTATE_ROLE}' (see ROLES table)"
      shift ;;
    --help|-h) sed -n '2,45p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown arg: $1 (see --help)" ;;
  esac
  shift
done
[[ "$MODE" == "verify" && -n "$ROTATE_ROLE" ]] && die "--rotate cannot combine with --verify"

mkdir -p secrets && chmod 700 secrets
docker inspect "$PG_CONTAINER" >/dev/null 2>&1 || die "container ${PG_CONTAINER} not found"

echo -e "${BLU}NT-V3 DB credential provisioning${RST}  (mode: ${MODE}${ROTATE_ROLE:+, rotate ${ROTATE_ROLE}})" >&2
echo "DB target: ${PG_HOST}:${PG_PORT}/${PG_DB} via container ${PG_CONTAINER}" >&2
echo >&2

RC=0
for entry in "${ROLES[@]}"; do
  IFS='|' read -r role slot desc <<<"$entry"
  # --rotate scopes the run to a single role.
  [[ -n "$ROTATE_ROLE" && "$role" != "$ROTATE_ROLE" ]] && continue
  # force-regenerate only the rotated role.
  role_force=""; [[ -n "$ROTATE_ROLE" && "$role" == "$ROTATE_ROLE" ]] && role_force="force"

  log "role ${role}  — ${desc}"
  case "$MODE" in
    verify)
      pw="$(cat "secrets/pg_${role}_password.secret" 2>/dev/null || true)"
      [[ -z "$pw" ]] && { warn "  no password file yet for ${role} — skip"; echo >&2; continue; }
      verify_role "$role" "$pw" || RC=1
      ;;
    stage)
      pw="$(ensure_password "$role" "$role_force")"
      compose_dsn "$role" "$pw" "$slot"
      echo "  would apply:  ALTER ROLE ${role} LOGIN PASSWORD '<secrets/pg_${role}_password.secret>';" >&2
      verify_role "$role" "$pw" 2>/dev/null || warn "  ${role} not yet live — apply at the window (--apply)"
      ;;
    apply)
      pw="$(ensure_password "$role" "$role_force")"
      compose_dsn "$role" "$pw" "$slot"
      apply_role "$role" "$pw"
      verify_role "$role" "$pw" || RC=1
      ;;
  esac
  echo >&2
done

if [[ $RC -eq 0 ]]; then ok "done (mode: ${MODE})"
else warn "done with warnings — some roles not live yet (expected before --apply / the window)"; fi
echo >&2
echo "Next: role grants are applied by the role-separation migration/SQL, then" >&2
echo "repoint each service's *_DSN_FILE onto its slot and recreate at the window." >&2
exit $RC
