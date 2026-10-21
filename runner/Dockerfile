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

FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf AS nt-core-builder
ARG NT_CORE_BUILD_MODE
ARG TARGETARCH

RUN apt-get update \
  && apt-get install -y --no-install-recommends \
  build-essential \
  clang \
  curl \
  gcc \
  libssl-dev \
  pkg-config \
  && rm -rf /var/lib/apt/lists/*

ENV PATH=/root/.cargo/bin:${PATH}

RUN curl https://sh.rustup.rs -sSf | sh -s -- -y --profile minimal --default-toolchain stable
RUN python -m venv /opt/ntv3-venv
ENV PATH=/opt/ntv3-venv/bin:/root/.cargo/bin:${PATH}

WORKDIR /build/nautilus_core
COPY nautilus_core/ /build/nautilus_core/
COPY runner/wheelhouse/ /tmp/nt-core-wheel/

RUN if [ "$NT_CORE_BUILD_MODE" = "local" ]; then \
  echo "NT_CORE_BUILD_MODE=local: installing local nautilus_core" && \
  python -m pip install --no-cache-dir --upgrade pip setuptools wheel \
  "numpy>=1.26.4" "cython==3.2.4" "poetry-core==2.3.1" && \
  python -m pip install --no-cache-dir --no-build-isolation /build/nautilus_core || { echo "local install failed" >&2; exit 1; } ; \
  elif [ "$NT_CORE_BUILD_MODE" = "release-wheel" ]; then \
  echo "NT_CORE_BUILD_MODE=release-wheel: installing wheel for TARGETARCH=${TARGETARCH}" && \
  python -m pip install --no-cache-dir --upgrade pip && \
  case "${TARGETARCH}" in \
  amd64) wheel_dir=/tmp/nt-core-wheel/amd64 ;; \
  arm64) wheel_dir=/tmp/nt-core-wheel/arm64 ;; \
  *) echo "Unsupported TARGETARCH=${TARGETARCH} for release-wheel mode" >&2; exit 1 ;; \
  esac && \
  set -- "${wheel_dir}"/nautilus_trader-*.whl; \
  if [ ! -e "$1" ]; then \
  echo "No nautilus_trader-*.whl found in $wheel_dir" >&2; exit 1; \
  fi; \
  if [ "$#" -gt 1 ] || [ -z "$1" ] || [ ! -f "$1" ]; then \
  echo "Multiple or invalid nautilus_trader-*.whl files found in $wheel_dir: $*" >&2; exit 1; \
  fi; \
  echo "Installing wheel: $1"; \
  python -m pip install --no-cache-dir "$1" || { echo "release-wheel install failed" >&2; exit 1; } ; \
  else \
  echo "NT_CORE_BUILD_MODE=vendor: installing nautilus_trader==1.224.0 from PyPI" && \
  python -m pip install --no-cache-dir --upgrade pip && \
  python -m pip install --no-cache-dir nautilus_trader==1.224.0 || { echo "vendor install failed" >&2; exit 1; } ; \
  fi \
  && python -m pip install --no-cache-dir \
  pandas==2.3.3 \
  numpy==1.26.4 \
  scipy==1.11.4 \
  "PyYAML>=6.0" \
  "psycopg2-binary>=2.9.9" \
  "requests>=2.31.0" \
  "cryptography>=42.0.0"

# Nautilus currently permits newer PyArrow releases, but PyArrow 26 requires
# NumPy 2 while this runtime deliberately pins NumPy 1.26 for SciPy 1.11.
# Keep the compatible Arrow wheel in a separate layer so application-only
# dependency corrections do not invalidate the expensive local Core compile.
RUN python -m pip install --no-cache-dir "pyarrow==22.0.0"

FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf AS runtime
ARG NT_CORE_BUILD_MODE
ARG NTV3_BUILD_COMMIT=unknown
ARG NTV3_BUILD_BRANCH=unknown
ARG NTV3_BUILD_DATE=unknown
ARG NTV3_BUILD_SOURCE=local

LABEL org.opencontainers.image.title="nt-v3-nautilus-runner" \
      org.opencontainers.image.description="NT-V3 shared Nautilus strategy runtime" \
      org.opencontainers.image.revision="${NTV3_BUILD_COMMIT}" \
      org.opencontainers.image.created="${NTV3_BUILD_DATE}" \
      org.opencontainers.image.source="${NTV3_BUILD_SOURCE}" \
      ntv3.build.branch="${NTV3_BUILD_BRANCH}" \
      ntv3.nt_core.build_mode="${NT_CORE_BUILD_MODE}"

WORKDIR /app
COPY --from=nt-core-builder /opt/ntv3-venv /opt/ntv3-venv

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
