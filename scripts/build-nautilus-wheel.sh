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

echo "[wheel] Building nautilus_trader wheel for arch=$ARCH"
echo "[wheel] Output: $OUT_DIR/"

DOCKER_BUILD_ARGS=()
[ -n "${RUSTUP_INIT_SHA256:-}" ] && DOCKER_BUILD_ARGS+=(--build-arg "RUSTUP_INIT_SHA256=$RUSTUP_INIT_SHA256")
[ -n "${RUST_TOOLCHAIN_VERSION:-}" ] && DOCKER_BUILD_ARGS+=(--build-arg "RUST_TOOLCHAIN_VERSION=$RUST_TOOLCHAIN_VERSION")

# Build the wheel inside a throw-away builder image, then copy the artifact
# out via a temporary container.
IMG="nt-v3-wheel-builder-$ARCH"
docker build \
  --platform "linux/$ARCH" \
  -f runner/Dockerfile.ntcore-wheel \
  "${DOCKER_BUILD_ARGS[@]}" \
  -t "$IMG" \
  .

CID="$(docker create --platform "linux/$ARCH" "$IMG" /bin/true)"
trap 'docker rm -f "$CID" >/dev/null 2>&1 || true' EXIT
docker cp "$CID:/wheelhouse/" "/tmp/_wheelhouse-$ARCH"
docker rm -f "$CID" >/dev/null

# Move only the nautilus_trader-*.whl artifact (skip pip/setuptools wheels)
shopt -s nullglob
moved=0
for w in /tmp/_wheelhouse-$ARCH/nautilus_trader-*.whl; do
  [ -f "$w" ] || continue
  mv "$w" "$OUT_DIR/"
  echo "[wheel] $(basename "$w") → $OUT_DIR/"
  moved=$((moved + 1))
done
rm -rf "/tmp/_wheelhouse-$ARCH"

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
