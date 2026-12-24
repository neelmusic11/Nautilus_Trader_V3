#!/usr/bin/env bash
# V4-PF6.4 evidence-gated isolated restore wrapper.
#
# This wrapper never overwrites the active database and never starts services.
# It is an operator-facing implementation seam; this task does not execute it.
# A future runtime qualification must provide the required receipt files and
# separately authorize the database/venue/deployment effects.

set -euo pipefail
shopt -u nocasematch

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'

ACTIVE_DB="${V4_PG_DB:-nt_trading}"
TARGET_DB="${NT_V4_RESTORE_TARGET_DB:-}"
PG_CONTAINER="${V4_PG_CONTAINER:-nt-v4-postgres}"
PG_USER="${V4_PG_USER:-nt_v4_ops}"
BACKUP_DIR="${NT_V4_BACKUP_DIR:-${REPO_ROOT}/backups}"
BACKUP_FILE="${1:-}"
ORIGINAL_BACKUP_FILE=""
BACKUP_DIGEST=""
BACKUP_MANIFEST="${NT_V4_RESTORE_BACKUP_MANIFEST:-}"
SCHEMA_MANIFEST="${NT_V4_RESTORE_SCHEMA_MANIFEST:-}"
LIFECYCLE_STATE="${NT_V4_RESTORE_LIFECYCLE_STATE:-}"
UNCERTAIN_COMMANDS="${NT_V4_RESTORE_UNCERTAIN_COMMANDS:-}"
PROJECTION_RECEIPT="${NT_V4_RESTORE_PROJECTION_RECEIPT:-}"
VENUE_DELTA_RECEIPT="${NT_V4_RESTORE_VENUE_DELTA_RECEIPT:-}"
WRITER_INVENTORY="${NT_V4_RESTORE_WRITER_INVENTORY:-}"
RECEIPT_BINDING="${NT_V4_RESTORE_RECEIPT_BINDING:-}"
RESTORE_RECEIPT="${NT_V4_RESTORE_RECEIPT:-}"
RESTORE_ATTEMPT_ID="${NT_V4_RESTORE_ATTEMPT_ID:-}"
SOURCE_IDENTITY="${NT_V4_RESTORE_SOURCE_IDENTITY:-}"
ACCOUNTING_EPOCH="${NT_V4_RESTORE_ACCOUNTING_EPOCH:-}"
EXPECTED_SCHEMA_REVISION="${NT_V4_EXPECTED_SCHEMA_REVISION:-018_epoch_owned_progress}"
RESTORE_APPROVAL="${NT_V4_RESTORE_APPROVAL:-}"
OPEN_STATE="${NT_V4_RESTORE_OPEN_STATE:-UNKNOWN}"
WRITERS_FENCED=false

# Legacy safety marker: a future human-facing wrapper may display
# "Type 'restore' to proceed"; this bounded non-live seam intentionally uses
# the auditable NT_V4_RESTORE_APPROVAL gate below and never reads stdin.

fail_restore() {
  local reason="$1"
  local failure_state="STOPPED"
  case "$OPEN_STATE" in
    FLAT) failure_state="STOPPED" ;;
    OPEN|PROTECTED|UNCERTAIN) failure_state="REDUCING" ;;
    *) failure_state="REDUCING" ;;
  esac
  echo -e "${RED}[restore] denied: ${reason}${RST}" >&2
  echo "RESTORE_OUTCOME=DENIED"
  echo "ENTRY_ADMISSION=DENY"
  echo "FAILURE_STATE=${failure_state}"
  if [[ "$WRITERS_FENCED" == "true" ]]; then
    echo "SERVICES_REMAIN_STOPPED=true"
  else
    echo "SERVICES_REMAIN_STOPPED=UNPROVEN"
  fi
  exit 1
}

require_file() {
  local path="$1"
  local label="$2"
  [[ -n "$path" && -f "$path" ]] || fail_restore "missing ${label}: ${path:-unset}"
}

# Read one exact field, rejecting malformed lines or duplicate keys anywhere.
receipt_value() {
  local path="$1"
  local key="$2"
  LC_ALL=C awk -F= -v expected_key="$key" '
    !/^[a-z][a-z0-9_]*=[!-~]([ -~]*[!-~])?$/ || seen[$1]++ { invalid=1 }
    $1 == expected_key { found=1; value=substr($0, index($0, "=") + 1) }
    END { if (invalid || !found) exit 1; print value }
' < "$path"
}

require_receipt_line() {
  local path="$1"
  local line="$2"
  local actual
  if ! actual="$(receipt_value "$path" "${line%%=*}")"; then
    fail_restore "missing or ambiguous receipt field ${line%%=*} in ${path}"
  fi
  [[ "$actual" == "${line#*=}" ]] || \
    fail_restore "receipt mismatch for ${line%%=*} in ${path}"
}

require_binding_value() {
  local key="$1"
  local expected="$2"
  local actual
  if ! actual="$(receipt_value "$RECEIPT_BINDING" "$key")"; then
    fail_restore "missing or duplicate receipt-binding key: ${key}"
  fi
  [[ "$actual" == "$expected" ]] || \
    fail_restore "receipt-binding mismatch for ${key}"
}

require_bound_hash() {
  local key="$1"
  local path="$2"
  local actual
  if ! actual="$(sha256sum "$path" | awk '{print $1}')"; then
    fail_restore "could not hash bound receipt: ${path}"
  fi
  require_binding_value "$key" "$actual"
}

if [[ "$RESTORE_APPROVAL" != "PF6.4-ISOLATED-RESTORE" ]]; then
  fail_restore "explicit PF6.4 isolated-restore approval is required"
fi

[[ -n "$BACKUP_FILE" ]] || fail_restore "pass one explicit backup path"
[[ -f "$BACKUP_FILE" ]] || fail_restore "backup not found: $BACKUP_FILE"
[[ "$BACKUP_FILE" == *.sql.gz ]] || fail_restore "backup must be a .sql.gz file"
ORIGINAL_BACKUP_FILE="$BACKUP_FILE"

[[ -n "$TARGET_DB" ]] || fail_restore "NT_V4_RESTORE_TARGET_DB is required"
[[ "$TARGET_DB" != "$ACTIVE_DB" ]] || fail_restore "restore target must differ from active database"
[[ "$TARGET_DB" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || fail_restore "restore target is not a safe database identifier"
[[ "$RESTORE_ATTEMPT_ID" =~ ^[A-Za-z0-9._:-]+$ ]] || fail_restore "restore attempt identity is required"
[[ -n "$SOURCE_IDENTITY" ]] || fail_restore "source identity is required"
[[ -n "$ACCOUNTING_EPOCH" ]] || fail_restore "accounting epoch is required"

BACKUP_MANIFEST="${BACKUP_MANIFEST:-${BACKUP_FILE}.sha256}"
SCHEMA_MANIFEST="${SCHEMA_MANIFEST:-${BACKUP_FILE}.schema}"
LIFECYCLE_STATE="${LIFECYCLE_STATE:-${BACKUP_FILE}.lifecycle}"
UNCERTAIN_COMMANDS="${UNCERTAIN_COMMANDS:-${BACKUP_FILE}.uncertain}"
PROJECTION_RECEIPT="${PROJECTION_RECEIPT:-${BACKUP_FILE}.projection}"
VENUE_DELTA_RECEIPT="${VENUE_DELTA_RECEIPT:-${BACKUP_FILE}.venue-delta}"
WRITER_INVENTORY="${WRITER_INVENTORY:-${BACKUP_FILE}.writers}"
RECEIPT_BINDING="${RECEIPT_BINDING:-${BACKUP_FILE}.binding}"
RESTORE_RECEIPT="${RESTORE_RECEIPT:-${BACKUP_FILE}.receipt}"

require_file "$BACKUP_MANIFEST" "backup checksum manifest"
require_file "$SCHEMA_MANIFEST" "schema/migration manifest"
require_file "$LIFECYCLE_STATE" "durable lifecycle state"
require_file "$UNCERTAIN_COMMANDS" "uncertain-command receipt"
require_file "$PROJECTION_RECEIPT" "projection rebuild receipt"
require_file "$VENUE_DELTA_RECEIPT" "post-backup venue-delta receipt"
require_file "$WRITER_INVENTORY" "writer inventory"
require_file "$RECEIPT_BINDING" "receipt binding"
require_file "$RESTORE_RECEIPT" "restore receipt"

if ! source "$REPO_ROOT/scripts/lib/_overlay_args.sh"; then
  fail_restore "compose overlay helper could not be loaded"
fi
COMPOSE_ARGS=(-f docker-compose.yml)
if ! collect_overlay_args COMPOSE_ARGS; then
  fail_restore "compose overlay resolution failed"
fi
RESTORE_WRITERS=(
  manager
  supervisor
  strategy
  recovery-worker
  ingestion
  accounting-coordinator
  spot-accounting-coordinator
  backup-scheduler
)

if ! declared_writers="$(LC_ALL=C sort "$WRITER_INVENTORY")"; then
  fail_restore "writer inventory could not be read"
fi
if ! expected_writers="$(printf '%s\n' "${RESTORE_WRITERS[@]}" | LC_ALL=C sort)"; then
  fail_restore "expected writer inventory could not be built"
fi
[[ "$declared_writers" == "$expected_writers" ]] || \
  fail_restore "writer inventory is incomplete or contains an unknown writer"

require_binding_value "binding_integrity" "verified"
require_binding_value "restore_attempt_id" "$RESTORE_ATTEMPT_ID"
require_binding_value "active_database" "$ACTIVE_DB"
require_binding_value "target_database" "$TARGET_DB"
require_binding_value "source_identity" "$SOURCE_IDENTITY"
require_binding_value "accounting_epoch" "$ACCOUNTING_EPOCH"
require_binding_value "v3_processes" "absent"
require_binding_value "restart_policy_fenced" "verified"
require_binding_value "credential_revocation" "verified"
if ! BACKUP_DIGEST="$(sha256sum "$ORIGINAL_BACKUP_FILE" | awk '{print $1}')"; then
  fail_restore "backup could not be hashed"
fi
require_binding_value "backup_file_sha256" "$BACKUP_DIGEST"
require_bound_hash "backup_manifest_sha256" "$BACKUP_MANIFEST"
require_bound_hash "writer_inventory_sha256" "$WRITER_INVENTORY"
require_bound_hash "schema_manifest_sha256" "$SCHEMA_MANIFEST"
require_bound_hash "lifecycle_state_sha256" "$LIFECYCLE_STATE"
require_bound_hash "uncertain_commands_sha256" "$UNCERTAIN_COMMANDS"
require_bound_hash "projection_receipt_sha256" "$PROJECTION_RECEIPT"
require_bound_hash "venue_delta_receipt_sha256" "$VENUE_DELTA_RECEIPT"
require_bound_hash "receipt_sha256" "$RESTORE_RECEIPT"
require_receipt_line "$RESTORE_RECEIPT" "restore_attempt_id=${RESTORE_ATTEMPT_ID}"
require_receipt_line "$RESTORE_RECEIPT" "target_database=${TARGET_DB}"
require_receipt_line "$RESTORE_RECEIPT" "backup_boundary=verified"

# Reserve both outputs before stopping writers. A failed attempt keeps
# its directory; a retry must have a new, independently bound identity.
umask 077
PRE_DUMP_DIR="${BACKUP_DIR}/pre-restore"
if ! mkdir -p -- "$PRE_DUMP_DIR" || [[ -L "$PRE_DUMP_DIR" ]]; then
  fail_restore "pre-restore snapshot directory is unavailable"
fi
ATTEMPT_DIR="${PRE_DUMP_DIR}/restore-${RESTORE_ATTEMPT_ID}"
if ! mkdir -m 700 -- "$ATTEMPT_DIR"; then
  fail_restore "restore attempt directory is not new or cannot be reserved"
fi

echo -e "${BLU}[restore]${RST} stopping every V4 writer before inspection..."
if ! docker compose "${COMPOSE_ARGS[@]}" stop "${RESTORE_WRITERS[@]}"; then
  fail_restore "one or more writers could not be stopped"
fi
if ! running_writers="$(docker compose "${COMPOSE_ARGS[@]}" ps --status running --services)"; then
  fail_restore "writer stop state could not be verified"
fi
for writer in "${RESTORE_WRITERS[@]}"; do
  if [[ $'\n'"$running_writers"$'\n' == *$'\n'"$writer"$'\n'* ]]; then
    fail_restore "writer remains running: $writer"
  fi
done
if ! labeled_running_writers="$(docker ps --filter 'label=nt.v4.restore.writer' --filter status=running \
    --format '{{.ID}}|{{.Label "com.docker.compose.service"}}')"; then
  fail_restore "labeled writer inventory could not be verified"
fi
[[ -z "$labeled_running_writers" ]] || \
  fail_restore "unknown or declared writer remains running"
WRITERS_FENCED=true

PRE_DUMP_FILE="${ATTEMPT_DIR}/pre-restore.sql.gz"
echo -e "${BLU}[restore]${RST} taking mandatory pre-restore snapshot..."
if ! docker exec -i "$PG_CONTAINER" pg_dump -U "$PG_USER" -d "$ACTIVE_DB" 2>/dev/null \
    | gzip -6 > "$PRE_DUMP_FILE"; then
  fail_restore "mandatory pre-restore snapshot failed"
fi

echo -e "${BLU}[restore]${RST} verifying immutable backup and schema evidence..."
if ! sha256sum --check --strict "$BACKUP_MANIFEST"; then
  fail_restore "backup checksum verification failed"
fi
if ! grep -Fqx "${BACKUP_DIGEST}  ${ORIGINAL_BACKUP_FILE}" "$BACKUP_MANIFEST"; then
  fail_restore "backup checksum manifest does not bind the requested backup path"
fi
BACKUP_SNAPSHOT="${ATTEMPT_DIR}/source.sql.gz"
if ! cp -- "$ORIGINAL_BACKUP_FILE" "$BACKUP_SNAPSHOT"; then
  fail_restore "immutable backup snapshot could not be created"
fi
if ! snapshot_digest="$(sha256sum "$BACKUP_SNAPSHOT" | awk '{print $1}')"; then
  fail_restore "immutable backup snapshot could not be hashed"
fi
[[ "$snapshot_digest" == "$BACKUP_DIGEST" ]] || \
  fail_restore "immutable backup snapshot changed during capture"
require_binding_value "backup_snapshot_sha256" "$snapshot_digest"
BACKUP_FILE="$BACKUP_SNAPSHOT"
require_receipt_line "$SCHEMA_MANIFEST" "source_immutable=verified"
require_receipt_line "$SCHEMA_MANIFEST" "schema_revision=${EXPECTED_SCHEMA_REVISION}"
require_receipt_line "$SCHEMA_MANIFEST" "migration_compatibility=verified"

echo -e "${BLU}[restore]${RST} checking durable lifecycle and uncertain-command evidence..."
if ! preserved_state="$(receipt_value "$LIFECYCLE_STATE" "state")"; then
  fail_restore "missing or ambiguous lifecycle state"
fi
[[ "$preserved_state" == PAUSED || "$preserved_state" == KILLED ]] || \
  fail_restore "PAUSED/KILLED lifecycle state is not preserved"
require_receipt_line "$LIFECYCLE_STATE" "state_hash_or_version=verified"
require_receipt_line "$UNCERTAIN_COMMANDS" "uncertain_commands=0"

echo -e "${BLU}[restore]${RST} creating isolated restore target ${TARGET_DB}..."
if ! docker exec -i "$PG_CONTAINER" psql -U "$PG_USER" -d postgres -Atqc \
    "SELECT 1 FROM pg_database WHERE datname='${TARGET_DB}'" | LC_ALL=C awk 'END { exit (NR != 0) }'; then
  fail_restore "isolated target existence could not be verified"
fi
if ! docker exec -i "$PG_CONTAINER" psql -U "$PG_USER" -d postgres -v ON_ERROR_STOP=1 \
    -c "CREATE DATABASE \"${TARGET_DB}\" OWNER \"${PG_USER}\";"; then
  fail_restore "isolated target database creation failed"
fi

echo -e "${BLU}[restore]${RST} loading backup into isolated target only..."
if ! final_snapshot_digest="$(sha256sum "$BACKUP_SNAPSHOT" | awk '{print $1}')"; then
  fail_restore "immutable backup snapshot could not be revalidated"
fi
[[ "$final_snapshot_digest" == "$snapshot_digest" ]] || \
  fail_restore "immutable backup snapshot changed before load"
require_binding_value "backup_snapshot_sha256" "$final_snapshot_digest"
if ! gunzip -c "$BACKUP_FILE" \
    | docker exec -i "$PG_CONTAINER" psql -U "$PG_USER" -d "$TARGET_DB" -v ON_ERROR_STOP=1 >/dev/null; then
  fail_restore "isolated backup load failed"
fi

echo -e "${BLU}[restore]${RST} verifying restored schema revision..."
if ! restored_revision="$(docker exec -i "$PG_CONTAINER" psql -U "$PG_USER" -d "$TARGET_DB" -Atqc \
    "SELECT version_num FROM alembic_version" | LC_ALL=C awk '{ rev=$0 } END { if (NR != 1 || rev !~ /^[!-~]+$/) exit 1; print rev }')"; then
  fail_restore "restored schema revision could not be read"
fi
[[ "$restored_revision" == "$EXPECTED_SCHEMA_REVISION" ]] || \
  fail_restore "restored schema revision mismatch: ${restored_revision:-missing}"

require_receipt_line "$PROJECTION_RECEIPT" "projection_rebuild_receipt=verified"
require_receipt_line "$PROJECTION_RECEIPT" "projection_checksum=verified"
require_receipt_line "$PROJECTION_RECEIPT" "row_or_event_counts=verified"
require_receipt_line "$VENUE_DELTA_RECEIPT" "backup_boundary=verified"
require_receipt_line "$VENUE_DELTA_RECEIPT" "complete_venue_delta=verified"
require_receipt_line "$VENUE_DELTA_RECEIPT" "journal_ingestion=verified"
require_receipt_line "$VENUE_DELTA_RECEIPT" "venue_delta_tieout=verified"
for component in orders fills fees funding cashflows assets wallets; do
  require_receipt_line "$VENUE_DELTA_RECEIPT" "venue_delta_${component}=verified"
done

echo "RESTORE_OUTCOME=ISOLATED_COPY_RECEIPTS_VERIFIED"
echo "ENTRY_ADMISSION=DENY"
echo "READINESS=DENY"
echo "FAILURE_STATE=STOPPED_OR_REDUCING_UNTIL_SEPARATE_READINESS_GATE"
echo "LIFECYCLE_STATE_PRESERVED=true"
echo "UNCERTAIN_COMMANDS=0"
echo "PROJECTION_REBUILD=VERIFIED_BY_RECEIPT"
echo "COMPLETE_VENUE_DELTA=VERIFIED_BY_RECEIPT"
echo "POST_BACKUP_DELTA_TIEOUT=VERIFIED"
echo "SERVICES_REMAIN_STOPPED=true"
echo -e "${GRN}[restore]${RST} isolated restore evidence verified; services remain stopped and entry admission remains denied."
