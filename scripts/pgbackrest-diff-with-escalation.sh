#!/usr/bin/env bash
# pgbackrest-diff-with-escalation.sh — daily differential backup with auto-escalate
# to full if the most recent full is >ESCALATE_DAYS days old.
#
# Called from systemd timer pgbackrest-backup-diff.service. Extracted into
# its own script (F-12 fix, 2026-05-02) because inlining the python parser
# in the systemd unit ExecStart had broken escape semantics — `\n` inside
# a -c "..." string is treated as escape characters in source, not newlines,
# producing NameError on first invocation.
#
# Fail-safe: any error in probing the last-full age defaults to "999 days
# old" → forces a full backup (cheaper than a missing base when in doubt).

set -euo pipefail

CONTAINER="${CONTAINER:-nt-v3-postgres}"
STANZA="${STANZA:-nt-v3}"
ESCALATE_DAYS="${ESCALATE_DAYS:-8}"

# Probe last full backup age. On any failure, return 999 to force escalation.
# Implementation note: we save the JSON to a tmpfile and pass the path to
# python as an argument. Earlier revisions used `docker exec | python3 <<EOF`
# but shell heredocs redirect stdin and take precedence over the pipe — so
# python ended up reading the heredoc source as stdin and json.load() failed,
# silently triggering the 999 fallback.
last_full_days() {
    local tmp_json rc
    tmp_json=$(mktemp)
    if docker exec -u postgres "$CONTAINER" pgbackrest --stanza="$STANZA" info --output=json >"$tmp_json" 2>/dev/null; then
        python3 - "$tmp_json" <<'PYEOF'
import datetime
import json
import sys

try:
    with open(sys.argv[1]) as f:
        data = json.load(f)
    if not data:
        print(999)
    else:
        backups = data[0].get("backup", [])
        fulls = [b for b in backups if b.get("type") == "full"]
        if not fulls:
            print(999)
        else:
            stop_ts = fulls[-1]["timestamp"]["stop"]
            now = datetime.datetime.now(datetime.timezone.utc)
            full_at = datetime.datetime.fromtimestamp(stop_ts, datetime.timezone.utc)
            age = now - full_at
            print(age.days)
except Exception:
    print(999)
PYEOF
        rc=$?
    else
        echo 999
        rc=0
    fi
    rm -f "$tmp_json"
    return $rc
}

DAYS=$(last_full_days)

# Validate numeric (defense in depth — last_full_days should always print an int)
if ! [[ "$DAYS" =~ ^[0-9]+$ ]]; then
    echo "WARN: could not parse last-full age ('$DAYS'), defaulting to 999 (force full)" >&2
    DAYS=999
fi

if (( DAYS > ESCALATE_DAYS )); then
    echo "Last full backup is $DAYS days old (>$ESCALATE_DAYS). Escalating to --type=full."
    exec docker exec -u postgres "$CONTAINER" pgbackrest --stanza="$STANZA" backup --type=full
else
    echo "Last full backup is $DAYS days old (<=$ESCALATE_DAYS). Running --type=diff."
    exec docker exec -u postgres "$CONTAINER" pgbackrest --stanza="$STANZA" backup --type=diff
fi
