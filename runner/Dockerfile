# nt-v3-nautilus-runner — shared image for ALL strategy containers.
#
# ONE image, N containers. Every strategy plugin in strategies.d/*.yml
# references this image. When you add a strategy you do NOT add a Dockerfile
# — the contract is: provide strategy code + YAML config, the platform
# provides this runtime.
#
# Built automatically by ./scripts/start.sh, or manually from the repo root:
#   docker build -t nt-v3-nautilus-runner:latest -f runner/Dockerfile .
#
# Default build mode is `local` (compile from vendored nautilus_core source).
# Reason: `release-wheel` mode requires a wheel in runner/wheelhouse/<arch>/,
# which we deliberately do NOT commit to git (see docs/DISTRIBUTION_MODEL.md).
# CI's release.yml workflow overrides to `release-wheel` after building the
# wheel in a prior job; operators using docker-compose.prod.yml pull the
# pre-built image from GHCR (which was built with release-wheel mode).
#
# Trusted modes:
#   - local         : build from the vendored nautilus_core tree (Rust toolchain required)  ← DEFAULT
#                     Used by: developer first-clone, CI dev branch, fallback if release-wheel unavailable.
#                     ~5-10 min Rust compile on first build; cached afterwards.
#   - release-wheel : install a pre-built wheel from runner/wheelhouse/<arch>/
#                     Used by: CI release pipeline (release.yml), operators staging wheels via
#                     `gh release download` for restricted-network deploys.
#                     Override via: docker compose build --build-arg NT_CORE_BUILD_MODE=release-wheel
# Vendor mode exists solely as an explicit fallback and disables managed
# reduce / reconciliation workflows at runtime.

ARG NT_CORE_BUILD_MODE=local

FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf AS nt-core-base
RUN python -m venv /opt/ntv3-venv && mkdir -p /opt/ntv3-build
ENV PATH=/opt/ntv3-venv/bin:${PATH}

# Developer/local builds retain the compiler path, but use the same committed
# exact toolchain and Python build inputs as the audited wheel builder.
FROM nt-core-base AS nt-core-local
COPY runner/release-build-materials.env /tmp/release-build-materials.env
COPY runner/requirements-ntcore-build.lock /tmp/requirements-ntcore-build.lock
COPY runner/requirements-runtime.lock /tmp/requirements-runtime.lock
RUN set -eux; \
  . /tmp/release-build-materials.env; \
  apt-get update; \
  apt-get install -y --no-install-recommends \
    "build-essential=${DEBIAN_BUILD_ESSENTIAL_VERSION}" \
    "clang=${DEBIAN_CLANG_VERSION}" \
    "curl=${DEBIAN_CURL_VERSION}" \
    "gcc=${DEBIAN_GCC_VERSION}" \
    "libssl-dev=${DEBIAN_LIBSSL_DEV_VERSION}" \
    "pkg-config=${DEBIAN_PKG_CONFIG_VERSION}"; \
  rm -rf /var/lib/apt/lists/*; \
  arch="$(dpkg --print-architecture)"; \
  case "$arch" in \
    amd64) rust_arch=x86_64-unknown-linux-gnu; expected="$RUSTUP_INIT_SHA256_AMD64" ;; \
    arm64) rust_arch=aarch64-unknown-linux-gnu; expected="$RUSTUP_INIT_SHA256_ARM64" ;; \
    *) echo "Unsupported architecture: $arch" >&2; exit 1 ;; \
  esac; \
  url="https://static.rust-lang.org/rustup/archive/${RUSTUP_INIT_VERSION}/${rust_arch}/rustup-init"; \
  curl --proto '=https' --tlsv1.2 -fsSLo /tmp/rustup-init "$url"; \
  test "$(sha256sum /tmp/rustup-init | awk '{print $1}')" = "$expected"; \
  chmod +x /tmp/rustup-init; \
  /tmp/rustup-init -y --profile minimal --default-toolchain "$RUST_TOOLCHAIN_VERSION"; \
  rm -f /tmp/rustup-init; \
  /root/.cargo/bin/rustc --version | grep -F "rustc $RUST_TOOLCHAIN_VERSION "
ENV PATH=/opt/ntv3-venv/bin:/root/.cargo/bin:${PATH}

WORKDIR /build/nautilus_core
COPY nautilus_core/ /build/nautilus_core/
RUN python -m pip install --no-cache-dir --require-hashes \
    -r /tmp/requirements-ntcore-build.lock \
  && python -m pip install --no-cache-dir --no-deps --no-build-isolation \
    /build/nautilus_core \
  && python -m pip install --no-cache-dir --only-binary=:all: --require-hashes \
    -r /tmp/requirements-runtime.lock

# Production release-wheel builds begin from the Python base and install only
# the prebuilt audited wheel plus hash-locked runtime wheels. No compiler,
# Rust installer, Rust toolchain or OS build package exists in this stage.
FROM nt-core-base AS nt-core-release-wheel
ARG TARGETARCH
COPY runner/wheelhouse/ /tmp/nt-core-wheel/
COPY runner/requirements-runtime.lock /tmp/requirements-runtime.lock
RUN set -eux; \
  case "${TARGETARCH}" in \
    amd64) wheel_dir=/tmp/nt-core-wheel/amd64 ;; \
    arm64) wheel_dir=/tmp/nt-core-wheel/arm64 ;; \
    *) echo "Unsupported TARGETARCH=${TARGETARCH} for release-wheel mode" >&2; exit 1 ;; \
  esac; \
  set -- "${wheel_dir}"/nautilus_trader-*.whl; \
  test "$#" -eq 1 && test -f "$1"; \
  python -m pip install --no-cache-dir --no-deps "$1"; \
  python -m pip install --no-cache-dir --only-binary=:all: --require-hashes \
    -r /tmp/requirements-runtime.lock; \
  mkdir -p /opt/ntv3-build; \
  if [ -f "${wheel_dir}/ntcore-build-materials.txt" ]; then \
    cp "${wheel_dir}/ntcore-build-materials.txt" /opt/ntv3-build/; \
  else \
    printf '%s\n' "uncollected" > /opt/ntv3-build/ntcore-build-materials.txt; \
  fi

FROM nt-core-base AS nt-core-vendor
COPY runner/requirements-runtime.lock /tmp/requirements-runtime.lock
RUN python -m pip install --no-cache-dir --no-deps nautilus_trader==1.224.0 \
  && python -m pip install --no-cache-dir --only-binary=:all: --require-hashes \
    -r /tmp/requirements-runtime.lock

FROM nt-core-${NT_CORE_BUILD_MODE} AS nt-core-builder

FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf AS runtime
ARG NT_CORE_BUILD_MODE
ARG NTV3_BUILD_COMMIT=unknown
ARG NTV3_BUILD_BRANCH=unknown
ARG NTV3_BUILD_DATE=unknown
ARG NTV3_BUILD_SOURCE=local
ARG NTV3_BUILD_INPUT_TREE_SHA256=unknown
ARG NTV3_BUILD_MATERIALS_SHA256=unknown
ARG NTV3_BUILD_WHEEL_SHA256=unknown

LABEL org.opencontainers.image.title="nt-v3-nautilus-runner" \
      org.opencontainers.image.description="NT-V3 shared Nautilus strategy runtime" \
      org.opencontainers.image.revision="${NTV3_BUILD_COMMIT}" \
      org.opencontainers.image.created="${NTV3_BUILD_DATE}" \
      org.opencontainers.image.source="${NTV3_BUILD_SOURCE}" \
      ntv3.build.branch="${NTV3_BUILD_BRANCH}" \
      ntv3.nt_core.build_mode="${NT_CORE_BUILD_MODE}" \
      ntv3.build.input_tree_sha256="${NTV3_BUILD_INPUT_TREE_SHA256}" \
      ntv3.build.materials_sha256="${NTV3_BUILD_MATERIALS_SHA256}" \
      ntv3.build.wheel_sha256="${NTV3_BUILD_WHEEL_SHA256}"

WORKDIR /app
COPY --from=nt-core-builder /opt/ntv3-venv /opt/ntv3-venv
COPY --from=nt-core-builder /opt/ntv3-build /opt/ntv3-build

ENV NTV3_NT_CORE_BUILD_MODE=${NT_CORE_BUILD_MODE}
ENV NTV3_COMPONENT=runner
ENV NTV3_IMAGE=nt-v3-nautilus-runner:latest
ENV NTV3_BUILD_COMMIT=${NTV3_BUILD_COMMIT}
ENV NTV3_BUILD_BRANCH=${NTV3_BUILD_BRANCH}
ENV NTV3_BUILD_DATE=${NTV3_BUILD_DATE}
ENV PATH=/opt/ntv3-venv/bin:${PATH}

RUN useradd -m -u 1000 strategy \
  && mkdir -p /app/catalog /app/trades /app/logs \
  && chown -R strategy:strategy /app
USER strategy

ENV PYTHONPATH=/app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

HEALTHCHECK --interval=15m --start-period=15m --timeout=10s \
  CMD python3 -c "\
  import time, pathlib, sys; \
  files = list(pathlib.Path('/tmp').glob('*_health')); \
  sys.exit(1) if not files else None; \
  ages = [time.time() - float(f.read_text().strip()) for f in files]; \
  sys.exit(0 if min(ages) < 32400 else 1)" || exit 1

# Fleet startup throttle — wraps every strategy CMD with a Redis SETNX
# lock acquire so simultaneous restarts (fleet cold start, operator-
# initiated `make restart-fleet`, crash-loop recovery after multiple
# strategies fail at once) cannot hammer the Binance REST API IP rate-
# limit (6000 req/min, fleet-shared) during NT-core's startup mass-
# position-status reconciliation. See runner/wait_fleet_slot.py for the
# full design + env knobs (FLEET_STARTUP_THROTTLE_SECONDS, …,
# FLEET_STARTUP_DISABLE=1 for the escape hatch). Fail-open: Redis
# unreachable / exception / max-wait-exceeded → proceed without throttle
# so the script can never permanently block a strategy boot.
USER root
COPY runner/wait_fleet_slot.py /usr/local/bin/wait-fleet-slot
RUN chmod +x /usr/local/bin/wait-fleet-slot
USER strategy

ENTRYPOINT ["/usr/local/bin/wait-fleet-slot"]

CMD ["sh", "-c", "echo 'ERROR: No CMD provided. Override in your strategies.d/<name>.yml.' && exit 1"]
