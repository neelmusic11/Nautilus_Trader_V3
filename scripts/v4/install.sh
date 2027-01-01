#!/bin/bash -p
# PF10.2: local inspection only. Never run a candidate installer, even on success.
# The script, pin and public key are supplied out of band by a trusted operator.
set -euo pipefail
export PATH=/usr/bin:/bin LC_ALL=C
unset CDPATH GLOBIGNORE
set +f

nt_fail() {
    printf 'PREFLIGHT_DENIED %s\n' "$1" >&2
    exit 2
}

nt_verify_signature() {
    local message=$1 sig=$2 pub=$3 pin=$4 encoded actual pub_size sig_size
    [[ $pin =~ ^[0-9a-f]{64}$ && -f $message && ! -L $message &&
        -f $sig && ! -L $sig && -f $pub && ! -L $pub ]] || return 1
    pub_size=$(stat -c %s -- "$pub") || return 1
    sig_size=$(stat -c %s -- "$sig") || return 1
    [[ $pub_size == 32 && $sig_size == 64 ]] || return 1
    encoded=$(base64 -w0 < "$pub") || return 1
    actual=$(printf '%s' "$encoded" | base64 -d | sha256sum) || return 1
    [[ $actual == "$pin  -" ]] || return 1
    # DER SubjectPublicKeyInfo header for a raw 32-byte Ed25519 public value.
    openssl pkeyutl -verify -rawin -pubin -keyform DER \
        -inkey <(printf '\x30\x2a\x30\x05\x06\x03\x2b\x65\x70\x03\x21\x00'; printf '%s' "$encoded" | base64 -d) \
        -in "$message" -sigfile "$sig" >/dev/null 2>&1
}

nt_os() {
    # Parse the two required fields without evaluating os-release as code.
    awk -F= '
        $1=="ID" {id++; ok_id = ($2=="ubuntu" || $2=="\"ubuntu\"") && NF==2}
        $1=="VERSION_ID" {v++; ok_v = ($2=="24.04" || $2=="\"24.04\"") && NF==2}
        END {if (id!=1 || v!=1 || !ok_id || !ok_v) exit 1; print "ubuntu-24.04"}
    ' /etc/os-release
}

nt_arch() {
    local system
    system=$(uname -s) || return 1
    [[ $system == Linux ]] && uname -m
}

nt_client() {
    # Local client commands only. No daemon version query.
    # A successful exit without version evidence is not a client check.
    # This checks output shape only, not supported versions or daemon health.
    local cli compose version='[0-9]+[.][0-9]+[.][0-9]+([-+][[:alnum:]][[:alnum:].+~-]*)?'
    # Bash strips NUL during command substitution. Preserve it as a
    # forbidden control byte first; pipefail retains probe failures.
    cli=$(docker --version 2>/dev/null | tr '\000' '\001' 2>/dev/null) || return 1
    [[ $cli =~ ^Docker\ version\ ${version}(,\ build\ [[:graph:]]+)?$ ]] || return 1
    compose=$(docker compose version --short 2>/dev/null | tr '\000' '\001' 2>/dev/null) || return 1
    [[ $compose =~ ^v?${version}$ ]]
}

nt_available() {
    df -B1 --output=avail /opt /var/lib /var/log /var/backups |
        awk 'NR>1 {if (NF!=1 || $1 !~ /^[0-9]+$/) exit 1; if (NR==2 || $1+0<min+0) min=$1}
             END {if (NR!=5) exit 1; print min}'
}

nt_hash_matches() {
    local observed
    observed=$(sha256sum < "$1") || return 1
    [[ $observed == "$2  -" ]]
}

nt_payload() {
    local root=$1 rows=$2 work=$3 file digest source size
    [[ -d $root && ! -L $root && -r $root && -x $root ]] || return 1
    local -A remaining=()
    while read -r file digest; do
        source=$root/$file
        [[ -f $source && ! -L $source ]] || return 1
        if [[ $file == compose.release.yml || $file == compose.pinned.yml ]]; then
            head -c 1048577 < "$source" > "$work/$file" || return 1
            source=$work/$file
            size=$(stat -c %s -- "$source") || return 1
            [[ $size =~ ^[1-9][0-9]{0,6}$ && $size -le 1048576 ]] || return 1
        fi
        nt_hash_matches "$source" "$digest" || return 1
        remaining["$file"]=1
    done <<< "$rows"
    local item
    for item in "$root"/* "$root"/.[!.]* "$root"/..?*; do
        [[ -e $item || -L $item ]] || continue
        file=${item##*/}
        [[ $file =~ ^[a-zA-Z0-9][a-zA-Z0-9.+_-]*$ && -v remaining[$file] ]] || return 1
    done
}

# Check each component before descending. Never substitute a resolved path.
nt_online_path() {
    local rest=$1 prefix= part
    [[ $rest == /* ]] || return 1
    while [[ -n $rest ]]; do
        rest=${rest#/}
        part=${rest%%/*}
        [[ -n $part && $part != . && $part != .. ]] || return 1
        prefix+=/$part
        [[ ! -L $prefix && -e $prefix ]] || return 1
        rest=${rest#"$part"}
    done
}

# Stationary, preverified inputs only. Bound the entire stage before reading it.
nt_online_stage() (
    local stage=$1 path
    for path in "$stage" "$stage/payload"; do
        [[ -d $path && ! -L $path && -r $path && -x $path ]] || return 1
    done
    shopt -s dotglob nullglob
    local -a top=("$stage"/*) files=(
        "$stage/release-manifest.json" "$stage/release-manifest.sig"
        "$stage/release-verification.pub" "$stage/SHA256SUMS" "$stage"/payload/*
    )
    [[ ${#top[@]} == 5 && ${#files[@]} == 22 ]] || return 1
    for path in "${files[@]}"; do
        [[ -f $path && ! -L $path ]] || return 1
    done
    stat -c %s -- "${files[@]}" |
        awk '$0 !~ /^[1-9][0-9]*$/ || $1>1048576 {exit 1}
             {total+=$1} END {if (NR!=22 || total>16777216) exit 1}'
)

# Reproduce the list from verified digests. Never interpret paths in SHA256SUMS.
nt_online_sums() {
    local stage=$1 rows=$2 manifest_hash=$3 public_hash=$4 signature file digest
    signature=$(sha256sum < "$stage/release-manifest.sig") || return 1
    {
        printf '%s  release-manifest.json\n' "$manifest_hash" || return 1
        printf '%s  release-manifest.sig\n' "${signature%% *}" || return 1
        printf '%s  release-verification.pub\n' "$public_hash" || return 1
        while read -r file digest; do
            printf '%s  payload/%s\n' "$digest" "$file" || return 1
        done <<< "$rows" || return 1
    } | sort -k2 | awk '{print} END {if (NR!=21) exit 1}' | cmp -s -- - "$stage/SHA256SUMS"
}

nt_preflight() (
    local tag manifest expected sig pub pin root stage
    local rc_tag='^v4\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-rc\.[1-9][0-9]*$'
    if [[ ${1-} == --archive-identity-only ]]; then
        # Compare stationary compressed bytes only, before staging or host checks.
        [[ $# == 4 ]] || nt_fail ARCHIVE
        local archive=$4 info
        tag=$2 expected=$3
        [[ $tag =~ $rc_tag && $expected =~ ^[0-9a-f]{64}$ &&
           ${archive##*/} == "nt-v4-${tag#v}-online-linux-amd64.tar.gz" ]] || nt_fail ARCHIVE
        nt_online_path "$archive" && [[ -f $archive && -r $archive ]] || nt_fail ARCHIVE
        info=$(stat -c '%h:%s' -- "$archive" 2>/dev/null) || nt_fail ARCHIVE
        [[ $info =~ ^1:([1-9][0-9]{0,7})$ ]] &&
            (( BASH_REMATCH[1] >= 20 && BASH_REMATCH[1] <= 17 * 1024 * 1024 )) || nt_fail ARCHIVE
        printf '\x1f\x8b\x08' | cmp -s -n 3 -- - "$archive" || nt_fail ARCHIVE
        nt_hash_matches "$archive" "$expected" 2>/dev/null || nt_fail ARCHIVE
        printf '%s\n' 'ARCHIVE_MATCH installed=false release_eligible=false'
        return
    fi
    if [[ $# == 8 && $1 == --preflight-only ]]; then
        tag=$2 manifest=$3 expected=$4 sig=$5 pub=$6 pin=$7 root=$8
    elif [[ $# == 6 && $1 == --online-preflight-only ]]; then
        tag=$2 expected=$3 pub=$4 pin=$5 stage=$6
        nt_online_path "${BASH_SOURCE[0]}" || nt_fail INSTALLER
        nt_online_path "$pub" || nt_fail SIGNATURE
        nt_online_path "$stage" && nt_online_stage "$stage" || nt_fail STAGE
        manifest=$stage/release-manifest.json sig=$stage/release-manifest.sig root=$stage/payload
        [[ -f $pub && ! -L $pub && ! $pub -ef $stage/release-verification.pub ]] &&
            cmp -s -- "$pub" "$stage/release-verification.pub" || nt_fail SIGNATURE
    else
        nt_fail USAGE
    fi
    local raw canonical rows minimum available work os arch
    [[ $expected =~ ^[0-9a-f]{64}$ && -f $manifest && ! -L $manifest ]] || nt_fail MANIFEST
    # Bounded private copies in volatile storage. No extraction or persistent state.
    umask 077
    work=$(mktemp -d /dev/shm/ntv4-check.XXXXXXXXXX) || nt_fail SNAPSHOT
    trap 'rm -f -- "$work/manifest" "$work/compose.release.yml" "$work/compose.pinned.yml"; rmdir -- "$work"' EXIT
    head -c 1048577 < "$manifest" > "$work/manifest" || nt_fail MANIFEST
    manifest=$work/manifest
    nt_hash_matches "$manifest" "$expected" || nt_fail MANIFEST
    raw=$(<"$manifest") || nt_fail MANIFEST
    [[ -n $raw && ${#raw} -le 1048576 ]] || nt_fail MANIFEST
    local observed
    observed=$(printf '%s' "$raw" | sha256sum) || nt_fail MANIFEST
    [[ $observed == "$expected  -" ]] || nt_fail MANIFEST
    nt_verify_signature "$manifest" "$sig" "$pub" "$pin" || nt_fail SIGNATURE

    # Only the independently pinned compact ASCII profile is admitted here.
    canonical=$(jq -eScs 'if length==1 then .[0] else error("count") end' <<< "$raw" 2>/dev/null) || nt_fail MANIFEST
    [[ $canonical == "$raw" ]] || nt_fail MANIFEST
    [[ $tag =~ $rc_tag ]] || nt_fail TAG
    jq -e --arg tag "$tag" '("v" + .version) == $tag' <<< "$raw" >/dev/null 2>&1 || nt_fail TAG
    rows=$(jq -er --arg mode "$1" '
        def digest: type=="string" and test("^[0-9a-f]{64}\\z");
        def image: type=="string" and test("^sha256:[a-f0-9]{64}\\z");
        def inventory:
          ["platform.tar","PATCH_REGISTER.md","Cargo.lock","requirements-ntcore-build.lock",
           "requirements-runtime.lock","release-build-materials.env","toolchain.json",
           "installer","config.schema.json","synthetic-config.json","migration-compatibility.json",
           "release-notes.md","platform-payload.tar","payload.intoto.json",
           "compose.release.yml","compose.pinned.yml"] +
          [.core.wheel_version as $v | ("manylinux_2_36_x86_64","manylinux_2_36_aarch64","win_amd64") |
            "nautilus_trader-"+$v+"-cp312-cp312-"+.+".whl"] +
          [(.images|keys[]) as $i | $i+(".index.json",".spdx.json",".intoto.json")] | sort;
        . as $m |
        select(
          (keys == (["schema","version","channel","created_at","scope","strategies","source",
            "core","host","installer_version","schema_head","upgrade_from","rollback_to",
            "allow_downgrade","ci","builder","qualification","files","images"]|sort)) and
          (.core.patch_delta_sha256 | digest) and
          .core.wheel_version==("1.224.0+ntv4.p"+.core.patch_delta_sha256[0:12]) and
          (.files|keys)==inventory and
          .schema=="nt-v4-core-integrity/1" and .channel=="rc" and
          .scope=="synthetic-core" and .strategies==[] and .qualification=="pending" and
          .schema_head=="018_epoch_owned_progress" and .upgrade_from==[] and
          .rollback_to==[] and .allow_downgrade==false and
          .core.commit=="076fe374f769ab65654aa5d472f8970ae47607eb" and
          (.source.fleet_lock_sha256 | digest) and
          (.images | keys == ["accounting-coordinator","backup-scheduler","binance-data-updater",
            "health-monitor","ingestion","instrument-provider","manager","postgres","redis","runner","telegram-relay"]) and
          all(.images | to_entries[];
            .value.repository==("ghcr.io/neelmusic11/nt-v4-"+.key) and
            (.value.digest | image) and .value.runtime_uid==10001 and
            .value.digest==("sha256:"+$m.files[.key+".index.json"]) and
            (.value.platforms|keys)==["linux/amd64","linux/arm64"] and
            all(.value.platforms[]; image)) and
          (.files | type=="object" and has("installer") and has("compose.pinned.yml") and
            has("synthetic-config.json") and has("migration-compatibility.json")) and
          all(.files | to_entries[];
            (.key|test("^[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,254}\\z")) and (.value|digest))
        ) | .files | to_entries[] |
        select($mode=="--preflight-only" or (.key | endswith(".spdx.json") or
          IN("installer","compose.release.yml","compose.pinned.yml","config.schema.json",
             "synthetic-config.json","migration-compatibility.json","release-notes.md"))) |
        .key+" "+.value' <<< "$raw" 2>/dev/null) || nt_fail PROFILE

    os=$(nt_os) || nt_fail HOST
    arch=$(nt_arch) || nt_fail HOST
    [[ $os == ubuntu-24.04 && $arch == x86_64 ]] || nt_fail HOST
    minimum=$(jq -er 'select(.host.os=="ubuntu-24.04" and
        .host.architectures==["amd64","arm64"]) | .host.minimum_free_bytes |
        select(type=="number" and .>0 and .==floor and .<=9007199254740991)' <<< "$raw" 2>/dev/null) || nt_fail HOST
    nt_client || nt_fail CLIENT
    available=$(nt_available) || nt_fail SPACE
    [[ $available =~ ^[1-9][0-9]{0,17}$ && $minimum =~ ^[1-9][0-9]{0,15}$ ]] || nt_fail SPACE
    (( available >= 50000000000 && available >= minimum )) || nt_fail SPACE
    nt_payload "$root" "$rows" "$work" || nt_fail PAYLOAD
    if [[ $1 == --online-preflight-only ]]; then
        [[ ! ${BASH_SOURCE[0]} -ef $root/installer ]] &&
            cmp -s -- "${BASH_SOURCE[0]}" "$root/installer" || nt_fail INSTALLER
        nt_online_sums "$stage" "$rows" "$expected" "$pin" || nt_fail CHECKSUMS
    fi
    # Pin the exact reviewed PF10.1 synthetic templates, including every
    # migration identity. Never parse an untrusted adoption document.
    jq -e '.files["synthetic-config.json"]=="1ce96ea3737e956eb0d235d1ae4b1156be07d0e136cb02c296cf60f885659ca2" and
        .files["config.schema.json"]=="a9617f55a94f2aa9247b1ae88a6479b5a9ef3f7023c61fe4ab208f67d200f5d4" and
        .files["migration-compatibility.json"]=="c0f209ec9b5e37dce8445dfdd1e8673d1c78edc3ffd344723a3b617b5f4ef3d4" and
        .files["compose.release.yml"]=="2bcff7503ee805e9fea4a9c266ce35f1f03209ac950ab716bbad1c92f661a9a3"' \
        <<< "$raw" >/dev/null 2>&1 || nt_fail CONFIG
    jq -e --rawfile template "$work/compose.release.yml" --rawfile pinned "$work/compose.pinned.yml" '
        (reduce (.images|to_entries[]) as $i ($template;
            ($i.key|ascii_upcase|gsub("-";"_")) as $var |
            ($i.value.repository+"@") as $prefix |
            split($prefix+"sha256:${NTV4_"+$var+"_SHA256:?required}") |
            if length<2 then error("image") else join($prefix+$i.value.digest) end
        )) == $pinned and ($pinned | contains("$") | not)' <<< "$raw" >/dev/null 2>&1 || nt_fail CONFIG
    printf '%s\n' 'PREFLIGHT_ONLY installed=false release_eligible=false'
)

if [[ $0 == "$BASH_SOURCE" ]]; then
    nt_preflight "$@"
fi
