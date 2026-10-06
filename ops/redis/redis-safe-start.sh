#!/bin/sh
# Validate Redis 7's multipart AOF before startup.  A small malformed tail is
# recoverable only after preserving every manifest-referenced file.  Anything
# else fails closed for operator review instead of entering an infinite loop.
set -eu

manifest=${REDIS_AOF_MANIFEST:-/data/appendonlydir/appendonly.aof.manifest}
max_repair_bytes=${REDIS_AOF_AUTO_REPAIR_MAX_BYTES:-1048576}
recovery_root=${REDIS_AOF_RECOVERY_DIR:-/data/aof-recovery}
failure_mode=${REDIS_AOF_FAILURE_MODE:-hold}

log() {
    printf '[redis-aof-guard] %s\n' "$*"
}

fail_closed() {
    failure_message=$1
    failure_code=$2
    log "$failure_message" >&2
    case "$failure_mode" in
        exit)
            exit "$failure_code"
            ;;
        hold)
            log "holding container unhealthy for operator recovery" >&2
            exec sleep 2147483647
            ;;
        *)
            log "invalid REDIS_AOF_FAILURE_MODE=$failure_mode" >&2
            exit 64
            ;;
    esac
}

case "$max_repair_bytes" in
    ''|*[!0-9]*)
        log "invalid REDIS_AOF_AUTO_REPAIR_MAX_BYTES=$max_repair_bytes" >&2
        exit 64
        ;;
esac

if [ "$#" -eq 0 ]; then
    log "no Redis command supplied" >&2
    exit 64
fi

if [ ! -f "$manifest" ]; then
    log "no multipart AOF manifest found; starting Redis"
    exec "$@"
fi

check_output=$(mktemp /tmp/redis-aof-check.XXXXXX)
fix_output=$(mktemp /tmp/redis-aof-fix.XXXXXX)
trap 'rm -f "$check_output" "$fix_output"' EXIT HUP INT TERM

if redis-check-aof "$manifest" >"$check_output" 2>&1; then
    log "multipart AOF validation passed"
    exec "$@"
fi

cat "$check_output" >&2

analysis=$(sed -n \
    's/^AOF analyzed: filename=\([^,]*\), size=\([0-9][0-9]*\), ok_up_to=\([0-9][0-9]*\),.*diff=\([0-9][0-9]*\)$/\1 \2 \3 \4/p' \
    "$check_output" | tail -n 1)
old_ifs=$IFS
IFS=' '
read -r corrupt_file file_size ok_up_to repair_bytes extra <<EOF
$analysis
EOF
IFS=$old_ifs

if [ -z "${corrupt_file:-}" ] || [ -z "${file_size:-}" ] \
   || [ -z "${ok_up_to:-}" ] || [ -z "${repair_bytes:-}" ] \
   || [ -n "${extra:-}" ]; then
    fail_closed "refusing automatic repair: checker output was not a recognized tail failure" 65
fi

tail_errors=$(grep -Ec \
    ' format error$|Expected to read [0-9]+ bytes, got [0-9]+ bytes$' \
    "$check_output" || true)
invalid_files=$(grep -c ' is not valid\.' "$check_output" || true)

case "$corrupt_file" in
    */*|''|*[!A-Za-z0-9._-]*|*.base.rdb|*.manifest)
        fail_closed "refusing automatic repair: unsafe or non-incremental file $corrupt_file" 65
        ;;
    *.incr.aof)
        ;;
    *)
        fail_closed "refusing automatic repair: failure is not an incremental AOF tail" 65
        ;;
esac

if [ "$tail_errors" -ne 1 ] || [ "$invalid_files" -ne 1 ] \
   || [ "$repair_bytes" -le 0 ] \
   || [ "$repair_bytes" -gt "$max_repair_bytes" ] \
   || [ $((ok_up_to + repair_bytes)) -ne "$file_size" ]; then
    fail_closed "refusing automatic repair: corruption is not one bounded terminal tail (file=$corrupt_file diff=$repair_bytes limit=$max_repair_bytes)" 65
fi

aof_dir=$(dirname "$manifest")
recovery_id=$(date -u +%Y%m%dT%H%M%SZ)-$$
recovery_dir=$recovery_root/$recovery_id
mkdir -p "$recovery_dir"
chmod 700 "$recovery_root" "$recovery_dir"

while IFS=' ' read -r keyword filename remainder; do
    if [ "$keyword" != "file" ]; then
        fail_closed "refusing automatic repair: malformed manifest entry" 65
    fi
    case "$filename" in
        ''|*/*|*[!A-Za-z0-9._-]*)
            fail_closed "refusing automatic repair: unsafe manifest filename" 65
            ;;
    esac
    cp -p "$aof_dir/$filename" "$recovery_dir/$filename"
done < "$manifest"
cp -p "$manifest" "$recovery_dir/appendonly.aof.manifest"
(
    cd "$recovery_dir"
    sha256sum ./* > SHA256SUMS
)

if ! printf 'y\n' | redis-check-aof --fix "$manifest" >"$fix_output" 2>&1; then
    cat "$fix_output" >&2
    fail_closed "automatic repair failed; preserved originals at $recovery_dir" 66
fi
cat "$fix_output"

if ! redis-check-aof "$manifest" >"$check_output" 2>&1; then
    cat "$check_output" >&2
    fail_closed "post-repair validation failed; preserved originals at $recovery_dir" 66
fi

log "recovered incremental AOF tail file=$corrupt_file repaired_bytes=$repair_bytes backup=$recovery_dir"
exec "$@"
