#!/usr/bin/env bash
# pgbackrest-restore.sh — host-side wrapper for pgBackRest restore.
# Calls into the postgres container as user postgres (UID 70).
#
# WARNING: this is a DESTRUCTIVE operation. It will overwrite a PG data dir.
# By default refuses to restore over the live cluster at data/postgres/.
# Use --force to override (only do this if PG is stopped and you really
# want to overwrite).
#
# Usage:
#   pgbackrest-restore.sh --target /path/to/restore-target [--type=time|name|...] [--target-time=...]
#   pgbackrest-restore.sh --help

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LIVE_DATA="$SCRIPT_DIR/data/postgres/pgdata"
DEFAULT_SCRATCH="$SCRIPT_DIR/data/pg-restore-scratch"

usage() {
    cat <<EOF
pgbackrest-restore.sh — restore a pgBackRest backup to a host directory.

USAGE:
  $0 --target <path> [pgbackrest restore options...]
  $0 --help

OPTIONS:
  --target <path>     Host path to restore into (must be empty or use --force).
                      Defaults to data/pg-restore-scratch/ if omitted.
  --force             Allow overwriting non-empty targets. NEVER targets the
                      live cluster ($LIVE_DATA) without explicit operator
                      confirmation prompt.
  --help              Show this help.

  All other arguments are passed to pgbackrest restore (e.g. --type=time,
  --target-time=...).

EXAMPLES:
  # Restore to scratch dir for inspection (default)
  $0

  # Restore to specific path
  $0 --target /tmp/restore-test

  # Point-in-time restore to scratch
  $0 --type=time --target-time='2026-05-01 12:00:00+00'
EOF
}

TARGET=""
FORCE=0
PGBACKREST_ARGS=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --target)
            if [[ $# -lt 2 ]] || [[ -z "$2" ]] || [[ "$2" == -* ]]; then
                echo "ERROR: --target requires a non-empty path argument" >&2
                usage
                exit 1
            fi
            TARGET="$2"
            shift 2
            ;;
        --force)         FORCE=1; shift ;;
        --help|-h)       usage; exit 0 ;;
        *)               PGBACKREST_ARGS+=("$1"); shift ;;
    esac
done

if [[ -z "$TARGET" ]]; then
    TARGET="$DEFAULT_SCRATCH"
    echo "==> --target not specified, defaulting to scratch: $TARGET"
fi

# Resolve to absolute
TARGET="$(realpath -m "$TARGET")"

# Hard guard: never silently overwrite the live cluster
if [[ "$TARGET" == "$LIVE_DATA" ]] || [[ "$TARGET" == "$LIVE_DATA"/* ]]; then
    if [[ $FORCE -eq 0 ]]; then
        echo "REFUSING: target is inside the live cluster directory: $LIVE_DATA"
        echo "This would destroy production data. To restore to the live cluster:"
        echo "  1. docker compose stop postgres"
        echo "  2. Move data/postgres/ aside as a safety copy"
        echo "  3. Re-run this script with --target data/postgres/pgdata --force"
        exit 2
    fi
    echo "WARNING: --force on live cluster path. Confirm by typing 'overwrite-live-cluster':"
    read -r confirm
    if [[ "$confirm" != "overwrite-live-cluster" ]]; then
        echo "Aborted (confirmation phrase not entered)."
        exit 2
    fi
    echo "==> Forced live-cluster restore proceeding. PG MUST be stopped before this."
fi

# Empty target check
if [[ -d "$TARGET" ]] && [[ -n "$(ls -A "$TARGET" 2>/dev/null)" ]]; then
    if [[ $FORCE -eq 0 ]]; then
        echo "REFUSING: target $TARGET is not empty. Use --force to overwrite."
        exit 3
    fi
    echo "==> --force: existing contents of $TARGET will be overwritten by pgbackrest"
fi

# Create + chown to postgres UID inside container
# Guard: refuse root-level paths. We mount $(dirname $TARGET) into the
# chown container, so a TARGET of "/" or "/foo" would mount the host
# root into the container — a privilege-escalation surface.
if [[ "$TARGET" == "/" ]] || [[ "$(dirname "$TARGET")" == "/" ]]; then
    echo "ERROR: refusing to operate on root-level path $TARGET (parent dir is /)" >&2
    echo "       Pick a target inside a subdirectory (e.g. /tmp/restore-test or /home/.../data/...)" >&2
    exit 5
fi
mkdir -p "$TARGET"
docker run --rm -v "$(dirname "$TARGET"):/parent" alpine chown -R 70:70 "/parent/$(basename "$TARGET")"

# Verify pgBackRest repo exists
REPO="$SCRIPT_DIR/data/pgbackrest-repo"
if [[ ! -d "$REPO" ]]; then
    echo "ERROR: pgBackRest repo not found at $REPO"
    echo "Has Stage 3 been completed?"
    exit 4
fi

echo "==> Restoring pgBackRest backup to $TARGET"
echo "    Repo:   $REPO"
echo "    Args:   ${PGBACKREST_ARGS[*]:-(default: latest full)}"

docker run --rm --user 70:70 \
    -v "$REPO:/var/lib/pgbackrest:ro" \
    -v "$SCRIPT_DIR/postgres/pgbackrest.conf:/etc/pgbackrest/pgbackrest.conf:ro" \
    -v "$TARGET:/restore-target" \
    nt-v3-postgres:16-pgbr \
    pgbackrest --stanza=nt-v3 --pg1-path=/restore-target restore ${PGBACKREST_ARGS[@]+"${PGBACKREST_ARGS[@]}"}

echo
echo "==> Restore complete. Inspect with:"
echo "    docker run --rm --user 70:70 -v $TARGET:/r alpine ls /r/"
echo
echo "    To start a temporary PG cluster against this dir:"
echo "    (consult pgBackRest docs — this script does not auto-start PG)"
