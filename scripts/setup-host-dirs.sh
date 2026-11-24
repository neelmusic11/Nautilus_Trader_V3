#!/usr/bin/env bash
# setup-host-dirs.sh — bootstrap host bind-mount dirs + ownership for first-deploy.
# Idempotent. Run before `docker compose up` on a fresh host.
#
# Why: the docker-compose.yml uses bind-mounts (./data/postgres, ./backups,
# etc.) for durability and operator convenience. On a fresh deploy these dirs
# either don't exist (compose auto-creates as root → wrong UID for postgres)
# or have wrong perms. This script creates each dir with the correct UID:GID.
#
# Tier-A items 1, 3, 4 in CUTOVER_PORT_LOG.md. Run from anywhere — script
# resolves its own location.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$SCRIPT_DIR"

# UID:GID of postgres user inside the timescale image.
PG_UID=70
PG_GID=70

# UID:GID for the manager user. Image uses 1000:1000 (nautilusui).
MGR_UID=1000
MGR_GID=1000

_create_owned() {
    local path="$1" uid="$2" gid="$3" mode="$4"
    mkdir -p "$path"
    docker run --rm -v "$(realpath "$path"):/v" alpine sh -c "chown -R ${uid}:${gid} /v && chmod ${mode} /v"
    echo "  ok: $path  ${uid}:${gid}  mode=${mode}"
}

echo "Creating host bind-mount dirs..."

# A1: PG data dir
_create_owned ./data/postgres            "$PG_UID"  "$PG_GID"  700

# A4 (2026-04-30): the WAL archive dir was retired — see
# docs/sys_docs/STORAGE_TIERING.md. WAL streaming is owned by pgBackRest on the
# host (Stage 3 of the tiering plan), not by an in-container archive_command.

# pgBackRest repo + spool + log dirs (Stage 3 storage tiering). Owned by
# the postgres user (UID 70) because the postgres container runs pgBackRest
# locally against these mounts.
_create_owned ./data/pgbackrest-repo     "$PG_UID"  "$PG_GID"  750
_create_owned ./data/pgbackrest-spool    "$PG_UID"  "$PG_GID"  750
_create_owned ./logs/pgbackrest          "$PG_UID"  "$PG_GID"  750

# A3: Backup dirs
_create_owned ./backups                  "$MGR_UID" "$MGR_GID" 750
_create_owned ./backups/hourly           "$MGR_UID" "$MGR_GID" 750
_create_owned ./backups/daily            "$MGR_UID" "$MGR_GID" 750
_create_owned ./backups/weekly           "$MGR_UID" "$MGR_GID" 750

# Telegram-relay state
_create_owned ./relay_state              "$MGR_UID" "$MGR_GID" 750

# LD-43 / W1.T2 / FM-14: read_only non-root services need host log/data dirs
# pre-owned by UID 1000. Strategy log dirs are discovered below; platform
# services such as binance-data-updater + redis must stay explicit here.
# Without this, Docker auto-creates the bind-mount target as root and the
# non-root (UID 1000) service cannot write → crash-loop / unhealthy.
_create_owned ./logs/binance-data-updater "$MGR_UID" "$MGR_GID" 755
# accounting-coordinator is deliberately read-only and writes only its liveness
# marker to Compose tmpfs; it owns no host bind directory to provision here.
# redis runs as 1000:1000 and writes its AOF/RDB to ./data/redis (RC-006:
# sibling FM-14 — same non-root-writer-on-bind-mount class as data-updater).
_create_owned ./data/redis               "$MGR_UID" "$MGR_GID" 750
# backup-scheduler runs crond as root but drops to UID 1000 via su-exec
# (scheduler-run.sh) before writing per-job logs to ./logs/backups (RC-006:
# the su-exec drop makes the effective writer 1000 → same FM-14 class, even
# though the service has no `user:` directive).
_create_owned ./logs/backups             "$MGR_UID" "$MGR_GID" 755

# WS-1 Stage 4 v3 cold-tier archive (CSV+zstd). Owned by UID 1000:1000
# because cold-archive.sh runs as that UID (scheduler-run.sh su-exec drop).
# Without this, Docker would auto-create the bind-mount target as root on
# first compose up, and cold-archive.sh would silently fail every partition
# with permission denied. The cold-archive.sh pre-flight write-probe (audit-4
# F-BOUND-7) detects this and aborts rc=4 — but pre-creating here means
# the probe never has to fire on a healthy deploy.
COLD_ARCHIVE_PATH="${NT_V3_COLD_ARCHIVE_PATH:-./data/cold-archive}"
_create_owned "$COLD_ARCHIVE_PATH"       "$MGR_UID" "$MGR_GID" 750

# Strategy log dirs — autodiscovered from strategies.d/*.yml overlays.
# Routed through scripts/lib/_overlay_args.sh per A4.T4 (AUD-038) to keep
# the strategies.d glob in one place. Previously inlined the loop here;
# now sources collect_overlay_names from the canonical helper.
# Reference: AUD-037 CRITICAL VERIFIED · MANIFESTS NOW —
# AUDIT_NT-V3_2026_05_20_VERIFIED.md:377-381;
# fleet-side regression net at tests/test_log_dirs_match_strategies.py.
source "$SCRIPT_DIR/scripts/lib/_overlay_args.sh"
overlay_names=()
collect_overlay_names overlay_names

if [[ ${#overlay_names[@]} -eq 0 ]]; then
    echo "  (no strategy overlays in strategies.d/ — skipping strategy log dirs)"
else
    for name in "${overlay_names[@]}"; do
        alias="${name%.yml}"
        _create_owned "./logs/$alias"        "$MGR_UID" "$MGR_GID" 755
    done
fi

echo ""
echo "✓ Host dirs ready. Next:"
echo "    docker compose up -d"
echo ""
echo "WS-1 Stage 4 v3 operator step (audit-2 F-AUDIT2-4 / Item 10):"
echo "  Create the PG password file consumed by cold-archive.sh:"
echo "    install -m 0600 /dev/null secrets/.pgpass.cold-archive"
echo "    echo 'nt-v3-postgres:5432:nt_trading:nt_trading_ops:<PASSWORD>' \\"
echo "         > secrets/.pgpass.cold-archive"
echo "  (replace <PASSWORD> with the value of NT_TRADING_OPS_PG_PASSWORD"
echo "   from .env). Cold-archive.sh's R-1 startup validation refuses to"
echo "   run without this file at mode 0600."
