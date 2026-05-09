#!/usr/bin/env bash
# install-from-release.sh — fast install path for end users on a fresh machine.
#
# Downloads the pre-built nautilus_trader wheel from the latest GitHub Release
# (or a specific tag, via TAG=vX.Y.Z), verifies its SHA-256, drops it in
# runner/wheelhouse/<arch>/, and starts the stack with NT_CORE_BUILD_MODE=
# release-wheel — no Rust toolchain or Cython compile required.
#
# End-to-end target: ~5–10 min on a typical VPS with a warm Docker layer cache.
#
# Usage:
#   ./scripts/install-from-release.sh                 # latest tag
#   TAG=v3.1.17 ./scripts/install-from-release.sh     # pinned tag
#   SKIP_START=1 ./scripts/install-from-release.sh    # download + verify only
#
# Auth (this repo is currently PRIVATE):
#   The script auto-discovers a token in this order, stopping at the first hit:
#     1. `gh auth token` (if the GitHub CLI is installed + signed in)
#     2. $GH_TOKEN, $GITHUB_TOKEN env vars
#   If none is found and the repo is private, the GitHub API call returns
#   404 and the script aborts with a clear error.
#
#   To install on a fresh VPS without `gh`:
#     export GH_TOKEN=ghp_xxxx          # PAT with `repo:read` scope
#     ./scripts/install-from-release.sh
#
# Other prerequisites:
#   - Docker + compose plugin (run ./scripts/bootstrap.sh first if not installed)
#   - curl
#   - secrets/ + .env populated (run ./scripts/init-secrets.sh first)
#
# This script is idempotent: re-running with the same TAG no-ops the download.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
log()  { echo -e "${BLU}[install]${RST} $*"; }
ok()   { echo -e "${GRN}[ ok ]${RST} $*"; }
warn() { echo -e "${YEL}[warn]${RST} $*"; }
err()  { echo -e "${RED}[FAIL]${RST} $*" >&2; }

# ── 0. Resolve a GitHub token (private-repo support) ───────────────────────
GH_REPO="${GH_REPO:-neelmusic11/Nautilus_Trader_V3}"
GH_API="https://api.github.com/repos/${GH_REPO}"
GH_AUTH_HEADER=""
GH_AUTH_SOURCE="none"

if [[ -n "${GH_TOKEN:-}" ]]; then
    GH_AUTH_HEADER="Authorization: Bearer ${GH_TOKEN}"
    GH_AUTH_SOURCE="GH_TOKEN env"
elif [[ -n "${GITHUB_TOKEN:-}" ]]; then
    GH_AUTH_HEADER="Authorization: Bearer ${GITHUB_TOKEN}"
    GH_AUTH_SOURCE="GITHUB_TOKEN env"
elif command -v gh >/dev/null 2>&1; then
    if _gh_token="$(gh auth token 2>/dev/null)" && [[ -n "$_gh_token" ]]; then
        GH_AUTH_HEADER="Authorization: Bearer ${_gh_token}"
        GH_AUTH_SOURCE="gh CLI"
        unset _gh_token
    fi
fi

# Wrapper that injects the auth header when one is set. Returns curl's exit
# code so callers can distinguish 404 (auth/missing) from network errors.
gh_curl() {
    if [[ -n "$GH_AUTH_HEADER" ]]; then
        curl --proto '=https' --tlsv1.2 -fsSL \
            -H "$GH_AUTH_HEADER" \
            -H "Accept: application/vnd.github+json" \
            "$@"
    else
        curl --proto '=https' --tlsv1.2 -fsSL \
            -H "Accept: application/vnd.github+json" \
            "$@"
    fi
}

if [[ "$GH_AUTH_SOURCE" != "none" ]]; then
    ok "GitHub auth: ${GH_AUTH_SOURCE}"
else
    warn "no GitHub token detected — public-repo path only"
    warn "  for a private repo, install gh CLI ('gh auth login') OR export GH_TOKEN=…"
fi

# ── 1. Resolve target tag ──────────────────────────────────────────────────
if [[ -z "${TAG:-}" ]]; then
    log "resolving latest release tag from github.com/${GH_REPO}…"
    if ! TAG="$(gh_curl "${GH_API}/releases/latest" \
        | awk -F'"' '/"tag_name"/{print $4; exit}')"; then
        err "could not fetch /releases/latest from ${GH_REPO}"
        err "  (private repo? set GH_TOKEN or run 'gh auth login')"
        exit 1
    fi
fi
[[ -n "$TAG" ]] || { err "could not resolve a release tag (set TAG=vX.Y.Z)"; exit 1; }
ok "target tag: ${TAG}"

# ── 2. Detect host arch + map to wheel suffix ──────────────────────────────
ARCH_RAW="$(uname -m 2>/dev/null || echo unknown)"
case "$ARCH_RAW" in
    x86_64|amd64)         ARCH=amd64; WHEEL_ARCH=x86_64 ;;
    aarch64|arm64)        ARCH=arm64; WHEEL_ARCH=aarch64 ;;
    *) err "unsupported architecture: ${ARCH_RAW} (need amd64 or arm64)"; exit 1 ;;
esac
ok "detected arch: ${ARCH} (wheel: manylinux_2_36_${WHEEL_ARCH})"

# ── 3. Toolchain sanity ────────────────────────────────────────────────────
command -v curl    >/dev/null 2>&1 || { err "curl is required"; exit 1; }
command -v docker  >/dev/null 2>&1 || { err "docker is required (run ./scripts/bootstrap.sh first)"; exit 1; }
docker compose version >/dev/null 2>&1 || { err "docker compose plugin is required"; exit 1; }
command -v sha256sum >/dev/null 2>&1 || command -v shasum >/dev/null 2>&1 \
    || { err "sha256sum or shasum is required"; exit 1; }

# ── 4. Locate + download wheel ─────────────────────────────────────────────
WHEEL_DIR="${REPO_ROOT}/runner/wheelhouse/${ARCH}"
mkdir -p "$WHEEL_DIR"

log "fetching release manifest for ${TAG}…"
if ! ASSETS_JSON="$(gh_curl "${GH_API}/releases/tags/${TAG}")"; then
    err "could not fetch release ${TAG} from ${GH_REPO}"
    err "  (private repo? set GH_TOKEN or run 'gh auth login')"
    exit 1
fi

# Asset metadata: collect (name, id) pairs. We download via /releases/assets/<id>
# with `Accept: application/octet-stream` so the same auth header works for
# both public and private repos. Using browser_download_url directly works for
# public repos but redirects through unauthenticated CDNs for private ones.
WHEEL_NAME="$(printf '%s' "$ASSETS_JSON" \
    | awk -v pat="manylinux_2_36_${WHEEL_ARCH}.whl" '
        BEGIN{ inAssets=0; name=""; }
        /"assets":[ \t]*\[/ { inAssets=1 }
        inAssets && /"name":/ {
            n=$0; sub(/.*"name":[ \t]*"/,"",n); sub(/".*/,"",n); name=n;
            if (name ~ pat) { print name; exit }
        }
    ')"
WHEEL_ID="$(printf '%s' "$ASSETS_JSON" \
    | awk -F'[,:{} \t]+' -v pat="manylinux_2_36_${WHEEL_ARCH}.whl" '
        BEGIN{ id=""; }
        /"id":/ { id=$3 }
        /"name":/ {
            n=$0; sub(/.*"name":[ \t]*"/,"",n); sub(/".*/,"",n);
            if (n ~ pat) { print id; exit }
        }
    ')"
SUMS_ID="$(printf '%s' "$ASSETS_JSON" \
    | awk -F'[,:{} \t]+' '
        BEGIN{ id=""; }
        /"id":/ { id=$3 }
        /"name":/ {
            n=$0; sub(/.*"name":[ \t]*"/,"",n); sub(/".*/,"",n);
            if (n == "SHA256SUMS.txt") { print id; exit }
        }
    ')"

[[ -n "$WHEEL_NAME" && -n "$WHEEL_ID" ]] || { err "no manylinux_2_36_${WHEEL_ARCH} wheel in release ${TAG}"; exit 1; }
[[ -n "$SUMS_ID" ]] || { err "no SHA256SUMS.txt in release ${TAG}"; exit 1; }

WHEEL_PATH="${WHEEL_DIR}/${WHEEL_NAME}"

# Asset download helper. Uses the API endpoint with octet-stream Accept so
# the auth header carries through to the CDN — that's what makes private-
# repo asset downloads work.
gh_download() {
    local asset_id="$1" out="$2"
    if [[ -n "$GH_AUTH_HEADER" ]]; then
        curl --proto '=https' --tlsv1.2 -fL --progress-bar \
            -H "$GH_AUTH_HEADER" \
            -H "Accept: application/octet-stream" \
            -o "$out" \
            "${GH_API}/releases/assets/${asset_id}"
    else
        curl --proto '=https' --tlsv1.2 -fL --progress-bar \
            -H "Accept: application/octet-stream" \
            -o "$out" \
            "${GH_API}/releases/assets/${asset_id}"
    fi
}

# Skip download if already present and SHA matches (verified below).
NEED_DOWNLOAD=1
if [[ -f "$WHEEL_PATH" ]]; then
    log "wheel already on disk; verifying existing copy…"
    NEED_DOWNLOAD=0
fi

if [[ "$NEED_DOWNLOAD" == "1" ]]; then
    log "downloading ${WHEEL_NAME} (~115 MB)…"
    rm -f "$WHEEL_DIR"/nautilus_trader-*.whl
    gh_download "$WHEEL_ID" "$WHEEL_PATH"
fi

# ── 5. Verify SHA-256 ──────────────────────────────────────────────────────
log "verifying SHA-256…"
TMP_SUMS="$(mktemp)"
trap 'rm -f "$TMP_SUMS"' EXIT
gh_download "$SUMS_ID" "$TMP_SUMS"

EXPECTED="$(awk -v name="$WHEEL_NAME" '$2 == name || $2 == "*"name { print $1; exit }' "$TMP_SUMS")"
[[ -n "$EXPECTED" ]] || { err "no SHA-256 for ${WHEEL_NAME} in SHA256SUMS.txt"; exit 1; }

if command -v sha256sum >/dev/null 2>&1; then
    ACTUAL="$(sha256sum "$WHEEL_PATH" | awk '{print $1}')"
else
    ACTUAL="$(shasum -a 256 "$WHEEL_PATH" | awk '{print $1}')"
fi

if [[ "$EXPECTED" != "$ACTUAL" ]]; then
    err "SHA-256 mismatch for ${WHEEL_NAME}"
    err "  expected: ${EXPECTED}"
    err "  actual:   ${ACTUAL}"
    rm -f "$WHEEL_PATH"
    exit 1
fi
ok "SHA-256 verified (${EXPECTED:0:16}…)"

# ── 6. Optional early exit ─────────────────────────────────────────────────
if [[ "${SKIP_START:-0}" == "1" ]]; then
    ok "wheel staged at ${WHEEL_PATH}"
    log "SKIP_START=1 — not starting the stack."
    log "next: ./scripts/start.sh   (NT_CORE_BUILD_MODE=release-wheel will be picked up via .env or shell)"
    exit 0
fi

# ── 7. Boot the stack with release-wheel mode ──────────────────────────────
export NT_CORE_BUILD_MODE=release-wheel
log "starting stack with NT_CORE_BUILD_MODE=release-wheel…"
log "(no Rust/Cython compile — wheel will be installed directly)"
echo ""
exec ./scripts/start.sh
