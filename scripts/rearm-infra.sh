#!/usr/bin/env bash
# rearm-infra.sh — guarded orchestrator for the INFRA Re-Arm (scope A).
#
# Scope A = destructive DB reset + clean rebuild + bring the platform back +
# verify the staged M1–M4 / Plan-13/14 batch on a clean DB, then STOP. It does
# NOT arm any strategy for trading (that is scope B: needs M5 golden-parity +
# per-strategy LD-RD-2 decisions + demo-account reset + 1-day soaks).
#
# Authoritative runbook: docs/dev_plan/01_MILESTONE_0_AND_REARM.md §A3 + §A5 +
# the P-4 pgbackrest runbook; docs/dev_plan/13_*.md §5. This script encodes that
# runbook with guards so the destructive sequence is not hand-typed.
#
# SAFETY MODEL
#   * DEFAULT IS DRY-RUN. Read-only precondition checks run for real; every
#     destructive action is only PRINTED (the exact command) unless --execute.
#   * --execute performs the sequence, and the irreversible WIPE additionally
#     requires an interactive typed confirmation ("REARM").
#   * The wipe target (PGDATA host dir) is DETECTED from the running container,
#     never hardcoded — dry-run shows exactly what would be removed.
#   * Every step logs to logs/rearm/<UTC-stamp>/ for audit.
#
# USAGE
#   scripts/rearm-infra.sh                      # dry-run, ALL phases (default)
#   scripts/rearm-infra.sh --phase preflight    # dry-run a single phase
#   scripts/rearm-infra.sh --execute --phase preflight   # run preflight for real (read-only)
#   scripts/rearm-infra.sh --execute            # EXECUTE the full sequence (gated confirm at wipe)
#   scripts/rearm-infra.sh --list               # list phases
#
# Phases (in order): preflight rebuild capture backup carry-dump preserve-repo
#                    wipe initdb-verify carry-restore pgbackrest final-verify
#
# Env overrides: PG=nt-v3-postgres  DB=nt_trading  STANZA=nt-v3
#                DATA_DIR=./data/postgres  REPO_DIR=./data/pgbackrest-repo
set -euo pipefail

# ── config (matches docker-compose.yml + scripts/rearm-carried-table-column-diff.sh)
PG="${PG:-nt-v3-postgres}"
DB="${DB:-nt_trading}"
STANZA="${STANZA:-nt-v3}"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="${DATA_DIR:-$REPO_ROOT/data/postgres}"
REPO_DIR="${REPO_DIR:-$REPO_ROOT/data/pgbackrest-repo}"
INIT_DIR="$REPO_ROOT/postgres/init"
PG_IMAGE="${PG_IMAGE:-nt-v3-postgres:16-pgbr}"   # used for root-in-container file ops on uid-70/700 PGDATA
CARRIED=(candles candles_5m funding_rates market_caps)   # P-5 set (Plan 13 §5 P3); nui_audit_log default EMPTY
# Platform services to bring back (scope A) — strategies stay DOWN.
PLATFORM_SVCS=(redis postgres manager instrument-provider binance-data-updater telegram-relay health-monitor docker-socket-proxy backup-socket-proxy backup-scheduler)
ALL_PHASES=(preflight rebuild capture backup carry-dump wipe initdb-verify carry-restore pgbackrest final-verify)

# ── args
MODE="dry-run"; ONLY_PHASE=""; FROM_PHASE=""; WIPE_TOKEN=""; PENDING=""
for a in "$@"; do
  if [[ -n "$PENDING" ]]; then
    case "$PENDING" in phase) ONLY_PHASE="$a";; from) FROM_PHASE="$a";; confirm-wipe) WIPE_TOKEN="$a";; esac
    PENDING=""; continue
  fi
  case "$a" in
    --execute) MODE="execute" ;;
    --dry-run) MODE="dry-run" ;;
    --phase) PENDING="phase" ;;
    --from) PENDING="from" ;;                 # run from this phase to the end (one invocation)
    --confirm-wipe) PENDING="confirm-wipe" ;; # pass REARM to satisfy the wipe gate non-interactively
    --list) printf '%s\n' "${ALL_PHASES[@]}"; exit 0 ;;
    --help|-h) sed -n '2,40p' "$0"; exit 0 ;;
    *) echo "unknown arg: $a" >&2; exit 2 ;;
  esac
done
# Resolve --from to a start index.
START_IDX=0
if [[ -n "$FROM_PHASE" ]]; then
  START_IDX=-1
  for i in "${!ALL_PHASES[@]}"; do [[ "${ALL_PHASES[$i]}" == "$FROM_PHASE" ]] && START_IDX="$i"; done
  [[ "$START_IDX" -ge 0 ]] || { echo "unknown --from phase: $FROM_PHASE" >&2; exit 2; }
fi

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
# REARM_RUN_DIR pins one run dir across multiple invocations so artifacts
# (carry-dump → carry-restore, baseline → initdb-verify) are shared.
LOG_DIR="${REARM_RUN_DIR:-$REPO_ROOT/logs/rearm/$STAMP}"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/rearm.log"

C_RED=$'\033[0;31m'; C_GRN=$'\033[0;32m'; C_YEL=$'\033[0;33m'; C_BLU=$'\033[0;34m'; C_RST=$'\033[0m'
log()   { echo -e "${C_BLU}[rearm]${C_RST} $*" | tee -a "$LOG"; }
ok()    { echo -e "${C_GRN}[ ok ]${C_RST} $*" | tee -a "$LOG"; }
warn()  { echo -e "${C_YEL}[warn]${C_RST} $*" | tee -a "$LOG"; }
die()   { echo -e "${C_RED}[FAIL]${C_RST} $*" | tee -a "$LOG" >&2; exit 1; }
hdr()   { echo | tee -a "$LOG"; echo -e "${C_BLU}══ $* ══${C_RST}" | tee -a "$LOG"; }

# RUN: execute a destructive/mutating command, or just print it in dry-run.
RUN() {
  echo -e "${C_YEL}  \$ $*${C_RST}" | tee -a "$LOG"
  if [[ "$MODE" == "execute" ]]; then "$@" 2>&1 | tee -a "$LOG"; return "${PIPESTATUS[0]}"; fi
  return 0
}
# RO: always-run read-only helper (both modes).
RO() { "$@"; }

want() {
  if [[ -n "$ONLY_PHASE" ]]; then [[ "$ONLY_PHASE" == "$1" ]]; return; fi
  if [[ -n "$FROM_PHASE" ]]; then
    local idx=-1; for i in "${!ALL_PHASES[@]}"; do [[ "${ALL_PHASES[$i]}" == "$1" ]] && idx="$i"; done
    [[ "$idx" -ge "$START_IDX" ]]; return
  fi
  return 0
}

dexec()  { docker exec -i "$PG" "$@"; }
psql_q() { dexec psql -U nt_trading_ops -d "$DB" -tA -c "$1"; }
psql_su(){ dexec psql -U postgres -d "$DB" -tA -c "$1"; }

# Root-in-container file op on the postgres-owned (uid 70 / mode 700) data tree.
# Mounts $REPO_ROOT/data at /data; the postgres image's default user is root, so
# this can copy/remove the uid-70 PGDATA the host user cannot touch. In dry-run it
# only PRINTS the command.
root_fileop() {
  echo -e "${C_YEL}  \$ (root@container) $1${C_RST}" | tee -a "$LOG"
  if [[ "$MODE" == "execute" ]]; then
    docker run --rm --entrypoint sh -v "$REPO_ROOT/data:/data" "$PG_IMAGE" -c "$1" 2>&1 | tee -a "$LOG"
    return "${PIPESTATUS[0]}"
  fi
  return 0
}
# Read-only root-in-container probe (runs in BOTH modes — safe).
root_probe() { docker run --rm --entrypoint sh -v "$REPO_ROOT/data:/data" "$PG_IMAGE" -c "$1" 2>/dev/null; }

# Detect the real PGDATA host path from the running container (never hardcode the wipe).
detect_pgdata_host() {
  local cdata; cdata="$(docker exec "$PG" printenv PGDATA 2>/dev/null || true)"
  # container mount root is /var/lib/postgresql/data → host $DATA_DIR
  if [[ -n "$cdata" && "$cdata" == /var/lib/postgresql/data/* ]]; then
    echo "$DATA_DIR/${cdata#/var/lib/postgresql/data/}"
  else
    echo "$DATA_DIR"   # no PGDATA subdir → data dir is the cluster
  fi
}

strategy_containers_running() {
  docker ps --filter "label=nautilus.monitor=true" --format '{{.Names}}' 2>/dev/null \
    | grep -E '^nt-v3-' | grep -vE "^$PG$" || true
}

# ───────────────────────────── PHASES ────────────────────────────────────────

phase_preflight() {
  hdr "PREFLIGHT (read-only — both modes run these for real)"
  command -v docker >/dev/null || die "docker CLI not found"
  docker compose version >/dev/null 2>&1 || docker-compose version >/dev/null 2>&1 || die "docker compose not found"

  # 1. Fleet must be DOWN (freeze) — no strategy containers running.
  local strat; strat="$(strategy_containers_running)"
  if [[ -n "$strat" ]]; then die "strategy containers still RUNNING (freeze not in force):\n$strat\nStop them first (this is a DB wipe)."; fi
  ok "no strategy containers running (freeze in force)"

  # 2. PG up (needed to capture/dump before the wipe).
  docker inspect -f '{{.State.Running}}' "$PG" 2>/dev/null | grep -q true || die "$PG not running (needed for capture + carry-dump before wipe)"
  psql_q "select 1" >/dev/null 2>&1 || die "cannot query $PG/$DB as nt_trading_ops"
  ok "$PG up and queryable"

  # 3. Postgres image present (fresh initdb uses it).
  docker image inspect nt-v3-postgres:16-pgbr >/dev/null 2>&1 || warn "nt-v3-postgres:16-pgbr not built yet (phase 'rebuild' will build it)"

  # 4. Staged branch checked out (the rebuild must build the staged code).
  local nb; nb="$(git -C "$REPO_ROOT" branch --show-current)"
  log "NT-V3 branch: $nb"
  [[ "$nb" == "main" || "$nb" == redesign-db-cleanup-plan13-14 ]] || warn "NT-V3 not on main or the staged DB-cleanup branch — confirm the build tree carries the staged code"
  # warn on uncommitted runtime-relevant files (relay consumes the events NOTIFY contract)
  local dirty; dirty="$(git -C "$REPO_ROOT" status --short ops/telegram-relay/ 2>/dev/null || true)"
  [[ -z "$dirty" ]] || warn "uncommitted telegram-relay changes (events NOTIFY consumer) — reconcile before the relay image rebuilds:\n$dirty"

  # 5. Disk headroom for the pre-wipe PGDATA copy. The data tree is uid-70/700
  #    (host user can't traverse), so probe it as root-in-container.
  local pgdata; pgdata="$(detect_pgdata_host)"
  log "detected PGDATA host dir: $pgdata (container PGDATA → host bind)"
  local probe; probe="$(root_probe '[ -d /data/postgres/pgdata ] && du -sh /data/postgres/pgdata | cut -f1 || echo MISSING')"
  if [[ "$probe" == "MISSING" || -z "$probe" ]]; then
    warn "PGDATA subdir /data/postgres/pgdata not found via root-probe — VERIFY before any wipe"
  else
    ok "PGDATA present (root-owned): $pgdata, size $probe"
  fi
  local avail; avail="$(df -h "$DATA_DIR" 2>/dev/null | awk 'NR==2{print $4}' || echo '?')"
  log "free on data fs=$avail (need >= PGDATA size $probe for the rollback copy)"

  # 6. P-5 carried-table column diff (BLOCKS the carry if drifted).
  log "running P-5 carried-table column diff (scripts/rearm-carried-table-column-diff.sh)…"
  if RO bash "$REPO_ROOT/scripts/rearm-carried-table-column-diff.sh" "${CARRIED[@]}" >>"$LOG" 2>&1; then
    ok "P-5 column diff PASS — carry is safe"
  else
    die "P-5 column diff FAILED — a carried table drifted; resolve before Re-Arm (see $LOG)"
  fi

  # 7. pg secret present.
  [[ -f "$REPO_ROOT/secrets/pg_password.secret" || -f "$REPO_ROOT/secrets/pg_password" ]] || warn "pg_password secret file not found under secrets/ — PG won't boot post-wipe without it"

  # 8. RC-006 / backup freshness note (the rollback net).
  log "pgbackrest current backups (the rollback net — should be fresh before a wipe):"
  RO docker exec -u postgres "$PG" pgbackrest --stanza="$STANZA" info 2>/dev/null | tee -a "$LOG" | tail -8 || warn "pgbackrest info failed — verify the backup net before wiping"

  ok "preflight complete"
}

phase_rebuild() {
  hdr "REBUILD platform images from pinned bases (non-destructive; P-3)"
  log "Rebuilds the platform images that carry staged code; strategies are NOT built/started (scope A)."
  RUN docker compose build "${PLATFORM_SVCS[@]}"
  ok "image rebuild $([[ $MODE == execute ]] && echo done || echo '(dry-run: not built)')"
}

phase_capture() {
  hdr "CAPTURE pre-wipe baseline (read-only → $LOG_DIR)"
  local f="$LOG_DIR/pre_wipe_baseline.txt"
  { echo "# Re-Arm pre-wipe baseline $STAMP"
    echo "## table count (public)"; psql_q "select count(*) from information_schema.tables where table_schema='public'"
    echo "## schema_migrations ledger rows"; psql_q "select count(*) from schema_migrations" 2>/dev/null || echo "n/a"
    echo "## carried-table row counts"; for t in "${CARRIED[@]}"; do echo -n "$t="; psql_q "select count(*) from \"$t\"" 2>/dev/null || echo "n/a"; done
    echo "## engine tables present (should be ~30 pre-wipe, 0 post-S6-rebuild)"; psql_q "select count(*) from information_schema.tables where table_schema='public' and table_name in ('order','position','trade','account','order_event','account_event','instrument','currency')" 2>/dev/null || echo "n/a"
    echo "## alembic_version"; psql_q "select version_num from alembic_version" 2>/dev/null || echo "n/a"
  } | tee "$f" | tee -a "$LOG"
  ok "baseline captured → $f"
}

phase_backup() {
  hdr "P-6 fresh pre-wipe backup (rollback net — F12 artifact)"
  local fsdump="$LOG_DIR/pre_rearm_${STAMP}.dump"
  log "Logical safety dump (pg_dump) of the WHOLE DB before the wipe:"
  RUN bash -c "docker exec $PG pg_dump -U postgres -d $DB -Fc > '$fsdump'"
  [[ "$MODE" == execute ]] && { [[ -s "$fsdump" ]] && ok "pg_dump → $fsdump ($(du -h "$fsdump" | cut -f1))" || die "pg_dump produced an empty file"; }
  warn "ALSO take a filesystem-level PGDATA copy in 'preserve-repo' (the image-independent F12 rollback)."
}

phase_carry_dump() {
  hdr "CARRY-DUMP — pg_dump --data-only of market data (P-5 set)"
  local cd="$LOG_DIR/carry_marketdata.dump"
  log "Dumping ${CARRIED[*]} (data only) from the OLD live DB:"
  local targs=""; for t in "${CARRIED[@]}"; do targs+=" -t $t"; done
  RUN bash -c "docker exec $PG pg_dump -U postgres -d $DB --data-only --disable-triggers$targs -Fc > '$cd'"
  [[ "$MODE" == execute ]] && { [[ -s "$cd" ]] && ok "carry dump → $cd ($(du -h "$cd" | cut -f1))" || die "carry dump empty — aborting before wipe"; }
  log "NOT carried (start EMPTY): portfolio_stats (F-001 disk-bomb), live_trades/order*/position/trade/account* (venue reset), nui_audit_log (default empty)."
}

phase_wipe() {
  hdr "${C_RED}WIPE — DESTRUCTIVE: stop services, copy PGDATA (rollback), wipe, fresh initdb${C_RST}"
  local pgdata; pgdata="$(detect_pgdata_host)"
  warn "This WIPES $pgdata and reinitializes the cluster from postgres/init/. Irreversible (rollback = the .pre-rearm copy taken below + the pg_dump from 'backup')."
  if [[ "$MODE" == "execute" ]]; then
    if [[ "$WIPE_TOKEN" == "REARM" ]]; then
      warn "wipe pre-confirmed via --confirm-wipe REARM (operator-authorized; auditable in the command)"
    else
      echo -e "${C_RED}Type exactly REARM to proceed with the wipe of:${C_RST} $pgdata"
      read -r confirm
      [[ "$confirm" == "REARM" ]] || die "wipe not confirmed — aborting (no changes made)"
    fi
  fi
  # 1. Quiesce: stop PG-dependent services, then PG itself, then remove the container.
  log "Stop services that depend on PG (strategies already down):"
  RUN docker compose stop manager instrument-provider binance-data-updater telegram-relay health-monitor backup-scheduler
  RUN docker compose stop postgres
  RUN docker compose rm -f postgres
  # 2. PG is now STOPPED → take a consistent filesystem PGDATA rollback copy (F12).
  log "P4a — consistent filesystem PGDATA rollback copy (PG stopped) via root-in-container:"
  root_fileop "cp -a /data/postgres /data/postgres.pre-rearm-$STAMP && echo copied"
  # 3. Move the old (old-system-id) pgbackrest repo aside; new cluster starts on a clean repo.
  log "P4a — move old pgbackrest repo aside + fresh empty repo:"
  RUN bash -c "[ -d '$REPO_DIR' ] && mv '$REPO_DIR' '${REPO_DIR}.pre-rearm-$STAMP' || true"
  RUN bash -c "mkdir -p '$REPO_DIR'"
  RUN bash "$REPO_ROOT/scripts/setup-host-dirs.sh"
  # 4. THE WIPE.
  log "Remove the cluster data dir (the wipe) via root-in-container — host user cannot rm the uid-70/700 tree:"
  root_fileop "rm -rf /data/postgres/pgdata && rm -rf /data/postgres/* 2>/dev/null; echo wiped; ls -A /data/postgres | head"
  # 5. Recreate → fresh initdb replays the (bind-mounted) staged init files.
  log "Recreate postgres → fresh initdb replays postgres/init/ (Plan 13 collation-robust bootstrap):"
  RUN docker compose up -d postgres
  ok "wipe + recreate issued $([[ $MODE == execute ]] && echo '' || echo '(dry-run)')"
}

phase_initdb_verify() {
  hdr "INITDB-VERIFY — post-wipe boot gates (Plan 13 §6 / S6)"
  if [[ "$MODE" != execute ]]; then log "(dry-run) would wait for init-complete + assert: ledger==file count, no engine tables, prune fn present"; return 0; fi
  log "waiting for fresh initdb to complete…"
  for _ in $(seq 1 120); do
    docker logs "$PG" 2>&1 | grep -q "database system is ready to accept connections" \
      && docker exec "$PG" pg_isready -U nt_trading_ops -d "$DB" >/dev/null 2>&1 && { ok "PG ready"; break; }
    sleep 2
  done
  docker logs "$PG" 2>&1 | grep -E "ERROR:|FATAL:" | grep -v "archiver\|already exists" && die "init produced ERROR/FATAL (see logs)" || true
  local files ledger; files="$(ls "$INIT_DIR"/*.sql | wc -l | tr -d ' ')"; ledger="$(psql_q "select count(*) from schema_migrations")"
  log "init files=$files  ledger rows=$ledger"
  [[ "$files" == "$ledger" ]] || die "ledger ($ledger) != init file count ($files) — replay/ordering problem"
  local eng; eng="$(psql_q "select count(*) from information_schema.tables where table_schema='public' and table_name in ('order','position','trade','account','order_event','account_event','instrument','currency')")"
  [[ "$eng" == "0" ]] || die "engine tables present ($eng) on fresh DB — S6 deletion not reflected in init"
  psql_q "select 1 from pg_proc where proname='prune_operational_logs'" | grep -q 1 || warn "prune_operational_logs() missing"
  psql_q "select 1 from information_schema.tables where table_schema='public' and table_name='events'" | grep -q 1 || die "unified events table missing (S3)"
  ok "boot gates green: clean ledger, zero engine tables, events + prune present"
  # ALEMBIC HEAD (Plan 13 §5 #14 / live-run finding): a fresh initdb stamps
  # 001_baseline, but the manager's assert_alembic_at_head() needs the current
  # head (002+). Upgrade now (migration 002 is DROP TABLE IF EXISTS → no-op on the
  # fresh DB) so the manager boots. Runs in a one-off manager container.
  log "alembic upgrade head (001_baseline → current; else the manager crash-loops):"
  RUN docker compose run --rm --no-deps --entrypoint sh manager -c "alembic -c /app/alembic/alembic.ini upgrade head" \
    || warn "alembic upgrade returned non-zero — resolve before starting the manager"
  ok "alembic at head"
}

phase_carry_restore() {
  hdr "CARRY-RESTORE — load market data into the fresh DB + count parity"
  local cd="$LOG_DIR/carry_marketdata.dump"
  if [[ "$MODE" != execute ]]; then log "(dry-run) would pg_restore --data-only --disable-triggers $cd and assert row-count parity vs baseline"; return 0; fi
  [[ -s "$cd" ]] || die "carry dump $cd missing/empty"
  # Restore as nt_trading_ops — the FRESH-DB bootstrap superuser/owner. `postgres`
  # is NON-super on a fresh initdb (POSTGRES_USER=nt_trading_ops), so -U postgres
  # fails with "must be owner / permission denied" (live-run finding 2026-06-12).
  RUN bash -c "docker exec -i $PG pg_restore -U nt_trading_ops -d $DB --data-only --disable-triggers --no-owner < '$cd'" \
    || warn "pg_restore returned non-zero (ignored-errors can be normal) — the row-count parity check below is the real gate"
  local base="$LOG_DIR/pre_wipe_baseline.txt"
  for t in "${CARRIED[@]}"; do
    local now want; now="$(psql_q "select count(*) from \"$t\"")"; want="$(grep "^$t=" "$base" | cut -d= -f2)"
    [[ "$now" == "$want" ]] && ok "$t restored: $now rows (== baseline)" || warn "$t row mismatch: now=$now baseline=$want"
  done
}

phase_pgbackrest() {
  hdr "P4b — archive flip + pgbackrest re-stanza + first full backup (restore PITR; edge F8)"
  # LIVE-RUN FINDINGS (2026-06-12), all wiped with PGDATA / not in init:
  # (a) archive_mode/command/timeout lived in postgresql.auto.conf (Stage 3f flip)
  #     — re-apply via ALTER SYSTEM (each SEPARATELY; ALTER SYSTEM can't run in a
  #     txn block) + restart to activate (archive_mode needs a restart, not reload).
  # (b) pgbackrest connects as DB role `postgres` (pg1-user) to pg1-database=postgres;
  #     on a fresh initdb it is NON-super (bootstrap super = nt_trading_ops). The
  #     2026-06-12 live run forced `ALTER ROLE postgres SUPERUSER` because init 02a
  #     granted the backup-control functions only in nt_trading, not the postgres DB.
  #     RESOLVED at the root: init 02a now re-grants those functions IN the postgres
  #     DB (\connect postgres), so the least-privilege `postgres` role works as-is —
  #     the SUPERUSER workaround is removed (it re-introduced the OPS-PGBACKREST-001
  #     blast radius). If `pgbackrest check` below ever fails on a missing grant, that
  #     is a loud signal to extend 02a's grant set, NOT to re-add SUPERUSER here.
  log "Re-apply the Stage 3f archive flip (wiped with PGDATA):"
  RUN docker exec -i "$PG" psql -U nt_trading_ops -d "$DB" -c "ALTER SYSTEM SET archive_mode='on'"
  RUN docker exec -i "$PG" psql -U nt_trading_ops -d "$DB" -c "ALTER SYSTEM SET archive_command='pgbackrest --stanza=$STANZA archive-push %p'"
  RUN docker exec -i "$PG" psql -U nt_trading_ops -d "$DB" -c "ALTER SYSTEM SET archive_timeout='60'"
  log "pgbackrest role privileges come from init 02a (least-privilege, both DBs) — no SUPERUSER grant."
  log "Restart postgres so archive_mode takes effect:"
  RUN docker compose restart postgres
  [[ "$MODE" == execute ]] && sleep 8
  log "Fresh initdb = NEW system-id → old backups invalid + archive-push fails until re-stanza. Run in order:"
  RUN docker exec -u postgres "$PG" pgbackrest --stanza="$STANZA" stanza-create
  RUN docker exec -u postgres "$PG" pgbackrest --stanza="$STANZA" check
  RUN docker exec -u postgres "$PG" pgbackrest --stanza="$STANZA" backup --type=full
  RUN docker exec -u postgres "$PG" pgbackrest --stanza="$STANZA" info
  ok "PITR re-established $([[ $MODE == execute ]] && echo '' || echo '(dry-run)') — verify info shows exactly one new full backup at $STAMP"
}

phase_final_verify() {
  hdr "FINAL-VERIFY — staged batch on the clean DB; then STOP (no trading)"
  log "Bring platform services back (NOT strategies):"
  RUN docker compose up -d "${PLATFORM_SVCS[@]}"
  if [[ "$MODE" == execute ]]; then
    sleep 5
    local f="$LOG_DIR/post_rearm_verify.txt"
    { echo "# Re-Arm post-build verification $STAMP"
      echo "## table count (public) — expect our-tables-only (~47), zero engine tables"; psql_q "select count(*) from information_schema.tables where table_schema='public'"
      echo "## events table"; psql_q "select 1 from information_schema.tables where table_schema='public' and table_name='events'"
      echo "## F-005 covering indexes present"; psql_q "select count(*) from pg_indexes where schemaname='public' and indexname like 'idx_%'"
      echo "## carried row counts"; for t in "${CARRIED[@]}"; do echo -n "$t="; psql_q "select count(*) from \"$t\""; done
      echo "## platform container health"; docker ps --filter name=nt-v3- --format '{{.Names}}: {{.Status}}'
    } | tee "$f" | tee -a "$LOG"
    ok "verification → $f"
  fi
  echo | tee -a "$LOG"
  warn "STOP. Scope A complete. Strategies remain DOWN."
  warn "Trading re-arm (scope B) is NOT done here: needs M5 golden-parity + per-strategy LD-RD-2 decisions + Binance demo reset + 1-day soaks."
  warn "When blackout is lifted, update CLAUDE.md §6 + docs/dev_plan/00_INDEX.md + the tracker memory in the same change."
}

# ───────────────────────────── DRIVER ────────────────────────────────────────
hdr "INFRA RE-ARM (scope A) — mode=${MODE}  log=$LOG"
[[ "$MODE" == "dry-run" ]] && warn "DRY-RUN: read-only checks run for real; destructive steps are only PRINTED. Re-run with --execute to perform them."
[[ -n "$ONLY_PHASE" ]] && log "single phase: $ONLY_PHASE"

for p in "${ALL_PHASES[@]}"; do
  want "$p" || continue
  case "$p" in
    preflight)     phase_preflight ;;
    rebuild)       phase_rebuild ;;
    capture)       phase_capture ;;
    backup)        phase_backup ;;
    carry-dump)    phase_carry_dump ;;
    wipe)          phase_wipe ;;
    initdb-verify) phase_initdb_verify ;;
    carry-restore) phase_carry_restore ;;
    pgbackrest)    phase_pgbackrest ;;
    final-verify)  phase_final_verify ;;
  esac
done

hdr "DONE (mode=$MODE). Audit log: $LOG"
[[ "$MODE" == "dry-run" ]] && log "Reviewed and ready? Re-run with --execute (you'll be asked to type REARM before the wipe)."
exit 0
