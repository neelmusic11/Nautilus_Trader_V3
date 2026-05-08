#!/usr/bin/env bash
# build-nautilus-wheel.sh — build the vendored nautilus_core into a binary
# wheel and drop it into runner/wheelhouse/<arch>/, ready for the runner
# image's release-wheel build mode.
#
# Maintainers run this once per NT-core upgrade; the resulting wheel(s) are
# committed (or attached to the GitHub release) so end-users get a no-Rust,
# no-compile clone-and-run experience via:
#
#   docker compose build --build-arg NT_CORE_BUILD_MODE=release-wheel runner
#
# Usage:
#   ./scripts/build-nautilus-wheel.sh                 # builds for current arch
#   ARCH=arm64 ./scripts/build-nautilus-wheel.sh      # cross-build for arm64
#   RUSTUP_INIT_SHA256=<hex> ./scripts/build-nautilus-wheel.sh   # pinned rustup
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

ARCH="${ARCH:-$(dpkg --print-architecture 2>/dev/null || uname -m)}"
case "$ARCH" in
  x86_64|amd64) ARCH=amd64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) echo "Unsupported arch: $ARCH" >&2; exit 1 ;;
esac

OUT_DIR="$REPO_ROOT/runner/wheelhouse/$ARCH"
mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR"/nautilus_trader-*.whl

echo "[wheel] Building nautilus_trader wheel for arch=$ARCH"
echo "[wheel] Output: $OUT_DIR/"

DOCKER_BUILD_ARGS=()

# rustup-init SHA256 pin — Dockerfile.ntcore-wheel requires this for a
# verifiable build (no TOFU). Caller can pin via env var; otherwise we
# fetch the upstream-published SHA256 once and use it. The fetch is over
# https from the canonical static.rust-lang.org host; if you don't trust
# this auto-fetch, override with RUSTUP_INIT_SHA256=<hex> before invoking.
if [ -z "${RUSTUP_INIT_SHA256:-}" ]; then
  case "$ARCH" in
    amd64) rust_arch='x86_64-unknown-linux-gnu' ;;
    arm64) rust_arch='aarch64-unknown-linux-gnu' ;;
  esac
  RUSTUP_INIT_SHA256_URL="https://static.rust-lang.org/rustup/dist/${rust_arch}/rustup-init.sha256"
  echo "[wheel] fetching rustup-init SHA256 from $RUSTUP_INIT_SHA256_URL"
  RUSTUP_INIT_SHA256="$(curl -sSL --proto '=https' --tlsv1.2 "$RUSTUP_INIT_SHA256_URL" | awk '{print $1}')"
  if [ -z "$RUSTUP_INIT_SHA256" ] || ! [[ "$RUSTUP_INIT_SHA256" =~ ^[a-f0-9]{64}$ ]]; then
    echo "[wheel] ERROR: failed to fetch valid rustup-init SHA256" >&2
    exit 1
  fi
  echo "[wheel] rustup-init SHA256 = $RUSTUP_INIT_SHA256"
fi
DOCKER_BUILD_ARGS+=(--build-arg "RUSTUP_INIT_SHA256=$RUSTUP_INIT_SHA256")
[ -n "${RUST_TOOLCHAIN_VERSION:-}" ] && DOCKER_BUILD_ARGS+=(--build-arg "RUST_TOOLCHAIN_VERSION=$RUST_TOOLCHAIN_VERSION")

# Use buildx with --output=type=local so the artifact materializes directly
# on the host filesystem. The Dockerfile.ntcore-wheel's final stage
# (FROM scratch + COPY /dist/ /) places the wheel at the image root, which
# buildx then unpacks into our destination dir.
EXTRACT_DIR="/tmp/_wheelhouse-$ARCH"
rm -rf "$EXTRACT_DIR" && mkdir -p "$EXTRACT_DIR"
docker buildx build \
  --platform "linux/$ARCH" \
  -f runner/Dockerfile.ntcore-wheel \
  "${DOCKER_BUILD_ARGS[@]}" \
  --output "type=local,dest=$EXTRACT_DIR" \
  .

# Move only the nautilus_trader-*.whl artifact into the wheelhouse dir.
shopt -s nullglob
moved=0
for w in "$EXTRACT_DIR"/nautilus_trader-*.whl; do
  [ -f "$w" ] || continue
  mv "$w" "$OUT_DIR/"
  echo "[wheel] $(basename "$w") → $OUT_DIR/"
  moved=$((moved + 1))
done
rm -rf "$EXTRACT_DIR"

if [ "$moved" -eq 0 ]; then
  echo "[wheel] ERROR: no nautilus_trader-*.whl produced" >&2
  exit 1
fi

echo "[wheel] Done. To use this wheel in the runner image:"
echo "    docker compose build --build-arg NT_CORE_BUILD_MODE=release-wheel"
echo ""
echo "[wheel] To commit the wheel(s) for distribution:"
echo "    git add runner/wheelhouse/$ARCH/nautilus_trader-*.whl"
echo "    git commit -m 'build(nt-core): refresh wheel for $ARCH (NT-core <version>)'"
