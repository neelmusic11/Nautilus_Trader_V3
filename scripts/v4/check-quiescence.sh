#!/bin/bash -p
# Compare redacted, independently pinned evidence only. No live inspection or control.
set -euo pipefail
export LC_ALL=C PATH=/usr/bin:/bin

deny() {
    printf 'EVIDENCE_DENIED\n' >&2
    exit 2
}

# Compact canonical ASCII documents. Check the exact bytes supplied to jq,
# including any trailing newlines ignored by shell command substitution.
capture() {
    local path=$1 pin=$2 raw digest normalized
    [[ -f $path && ! -L $path && $pin =~ ^[0-9a-f]{64}$ ]] || return 1
    raw=$(head -c 1048577 < "$path" | base64 -w0) || return 1
    digest=$(printf '%s' "$raw" | base64 -d | sha256sum) || return 1
    [[ $digest == "$pin  -" ]] || return 1
    normalized=$(printf '%s' "$raw" | base64 -d |
        jq -csSe 'select(length == 1) | .[0] | select(type == "object") |
            walk(if type == "number" then . + 0 else . end)') || return 1
    [[ ${#normalized} -le 1048576 ]] || return 1
    digest=$(printf '%s' "$normalized" | sha256sum) || return 1
    [[ $digest == "$pin  -" ]] || return 1
    printf '%s\n' "$normalized"
}

[[ $# == 10 && $1 == --check-only && ( $2 == shutdown || $2 == backup ) &&
    $3 =~ ^[a-z0-9][a-z0-9_-]{0,62}$ && $4 =~ ^[0-9a-f]{64}$ ]] || deny
manifest=$(capture "$5" "$6" 2>/dev/null) || deny
baseline=$(capture "$7" "$8" 2>/dev/null) || deny
observed=$(capture "$9" "${10}" 2>/dev/null) || deny

printf '%s\n' "$manifest" "$baseline" "$observed" |
    jq -es --arg project "$3" --arg attempt "$4" --arg purpose "$2" \
       --arg manifest "$6" --arg baseline "$8" '
    def image_digest:
        type == "string" and . != ("sha256:"+("0"*64)) and test("^sha256:[a-f0-9]{64}\\z");
    .[0] as $m | .[1] as $base | .[2] as $seen |
    {"migrate":"manager","supervisor":"manager","recovery-worker":"manager",
     "spot-accounting-coordinator":"accounting-coordinator","strategy":"runner"} as $aliases |
    ["postgres","migrate","redis","manager","supervisor","recovery-worker",
     "instrument-provider","binance-data-updater","ingestion","accounting-coordinator",
     "spot-accounting-coordinator","strategy","backup-scheduler","telegram-relay",
     "health-monitor"] as $services |
    ["manager","supervisor","recovery-worker","strategy","ingestion",
     "accounting-coordinator","spot-accounting-coordinator","backup-scheduler"] as $writers |
    [$services[] | . as $name | ($aliases[$name] // $name)] | unique as $roles |
    [$m.images[] | .digest, .platforms[]] as $runtime |
    ($m.images | keys) == $roles and
    ($runtime | length) == ($runtime | unique | length) and
    all($runtime[]; image_digest) and
    all($m.images[];
        (keys == ["base_digest","digest","platforms","repository","runtime_uid"]) and
        (.platforms | keys == ["linux/amd64","linux/arm64"]) and
        .runtime_uid == 10001 and
        (.base_digest | image_digest) and
        (.base_digest as $base_id | ($runtime | index($base_id)) == null)
    ) and
    $attempt != ("0"*64) and
    ($m.schema=="nt-v4-core-integrity/1" and $m.scope=="synthetic-core" and $m.strategies==[]) and
    ($base | keys == ["manifest_sha256","project","services"]) and
    $base.project==$project and $base.manifest_sha256==$manifest and
    ($base.services|keys)==($services|sort) and
    ([$base.services[].id]|unique|length)==($services|length) and
    all(([$base.services[]] | group_by(.image))[]; (map(.image_id) | unique | length)==1) and
    all(([$base.services[]] | group_by(.image_id))[]; (map(.image) | unique | length)==1) and
    all($services[]; . as $name | ($aliases[$name] // $name) as $role |
        $m.images[$role] as $ref | $base.services[$name] as $row |
        ($row|keys)==["id","image","image_id","writer"] and
        $row.id != ("0"*64) and $row.image_id != ("sha256:"+("0"*64)) and
        ($row.id | test("^[a-f0-9]{64}\\z")) and
        ($row.image_id | test("^sha256:[a-f0-9]{64}\\z")) and
        $row.writer==(($writers | index($name)) != null) and
        $ref.digest != ("sha256:"+("0"*64)) and
        ($ref.digest | test("^sha256:[a-f0-9]{64}\\z")) and
        $ref.repository==("ghcr.io/neelmusic11/nt-v4-"+$role) and
        $row.image==($ref.repository+"@"+$ref.digest)
    ) and
    $seen==($base + {attempt:$attempt, purpose:$purpose, baseline_sha256:$baseline} |
        .services |= with_entries(
            .value += (if .key=="postgres" and $purpose=="backup"
                then {restart:"no",state:"running",health:"healthy",exit_code:0}
                else {restart:"no",state:"exited",health:"none",exit_code:0}
                end)))
    ' >/dev/null 2>&1 || deny
printf '%s\n' 'EVIDENCE_MATCH host_verified=false authorized=false'
