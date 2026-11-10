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
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

ARCH="${ARCH:-$(dpkg --print-architecture 2>/dev/null || uname -m)}"
case "$ARCH" in
  x86_64|amd64) ARCH=amd64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) echo "Unsupported arch: $ARCH" >&2; exit 1 ;;
esac

OUT_DIR="${NTCORE_WHEEL_OUTPUT_DIR:-$REPO_ROOT/runner/wheelhouse/$ARCH}"
mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR"/nautilus_trader-*.whl

echo "[wheel] Building nautilus_trader wheel for arch=$ARCH"
echo "[wheel] Output: $OUT_DIR/"

# The toolchain, rustup binary digests and top-level Debian build packages are
# reviewed source inputs. Do not discover or override them during the build.
# shellcheck disable=SC1091
source "$REPO_ROOT/runner/release-build-materials.env"
case "$ARCH" in
  amd64) RUSTUP_INIT_SHA256="$RUSTUP_INIT_SHA256_AMD64" ;;
  arm64) RUSTUP_INIT_SHA256="$RUSTUP_INIT_SHA256_ARM64" ;;
esac
for required in \
  RUST_TOOLCHAIN_VERSION RUSTUP_INIT_VERSION RUSTUP_INIT_SHA256 \
  DEBIAN_BUILD_ESSENTIAL_VERSION DEBIAN_CLANG_VERSION \
  DEBIAN_CURL_VERSION DEBIAN_GCC_VERSION DEBIAN_LIBSSL_DEV_VERSION \
  DEBIAN_PKG_CONFIG_VERSION; do
  if [ -z "${!required:-}" ]; then
    echo "[wheel] ERROR: missing pinned build material $required" >&2
    exit 1
  fi
done

DOCKER_BUILD_ARGS=(
  --build-arg "RUST_TOOLCHAIN_VERSION=$RUST_TOOLCHAIN_VERSION"
  --build-arg "RUSTUP_INIT_VERSION=$RUSTUP_INIT_VERSION"
  --build-arg "RUSTUP_INIT_SHA256=$RUSTUP_INIT_SHA256"
  --build-arg "DEBIAN_BUILD_ESSENTIAL_VERSION=$DEBIAN_BUILD_ESSENTIAL_VERSION"
  --build-arg "DEBIAN_CLANG_VERSION=$DEBIAN_CLANG_VERSION"
  --build-arg "DEBIAN_CURL_VERSION=$DEBIAN_CURL_VERSION"
  --build-arg "DEBIAN_GCC_VERSION=$DEBIAN_GCC_VERSION"
  --build-arg "DEBIAN_LIBSSL_DEV_VERSION=$DEBIAN_LIBSSL_DEV_VERSION"
  --build-arg "DEBIAN_PKG_CONFIG_VERSION=$DEBIAN_PKG_CONFIG_VERSION"
)

# Use buildx with --output=type=local so the artifact materializes directly
# on the host filesystem. The Dockerfile.ntcore-wheel's final stage
# (FROM scratch + COPY /dist/ /) places the wheel at the image root, which
# buildx then unpacks into our destination dir.
EXTRACT_DIR="$(mktemp -d "${TMPDIR:-/tmp}/ntcore-wheel-${ARCH}.XXXXXX")"
cleanup_extract() {
  rm -rf -- "$EXTRACT_DIR"
}
trap cleanup_extract EXIT
DOCKER_BIN="${NTCORE_DOCKER_BIN:-docker}"
"$DOCKER_BIN" buildx build \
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
if [ ! -f "$EXTRACT_DIR/ntcore-build-materials.txt" ]; then
  echo "[wheel] ERROR: build materials report is missing" >&2
  exit 1
fi
mv "$EXTRACT_DIR/ntcore-build-materials.txt" "$OUT_DIR/"
echo "[wheel] ntcore-build-materials.txt → $OUT_DIR/"

if [ "$moved" -eq 0 ]; then
  echo "[wheel] ERROR: no nautilus_trader-*.whl produced" >&2
  exit 1
fi

echo "[wheel] materials sha256: $(sha256sum "$OUT_DIR/ntcore-build-materials.txt" | awk '{print $1}')"

echo "[wheel] Done. To use this wheel in the runner image:"
echo "    docker compose build --build-arg NT_CORE_BUILD_MODE=release-wheel"
echo ""
echo "[wheel] To commit the wheel(s) for distribution:"
echo "    git add runner/wheelhouse/$ARCH/nautilus_trader-*.whl"
echo "    git commit -m 'build(nt-core): refresh wheel for $ARCH (NT-core <version>)'"
