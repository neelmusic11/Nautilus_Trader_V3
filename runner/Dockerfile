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
# Default build mode is LOCAL vendored NT core. Trusted modes are:
#   - local         : build from the vendored nautilus_core tree
#   - release-wheel : install a CI-built wheel from runner/wheelhouse/
# Vendor mode exists solely as an explicit fallback and disables those
# workflows at runtime.

ARG NT_CORE_BUILD_MODE=local

FROM python:3.12-slim-bookworm AS nt-core-builder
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
      python -m pip install --no-cache-dir --upgrade pip setuptools wheel \
        "numpy>=1.26.4" "cython==3.2.4" "poetry-core==2.3.1" && \
      python -m pip install --no-cache-dir --no-build-isolation /build/nautilus_core ; \
    elif [ "$NT_CORE_BUILD_MODE" = "release-wheel" ]; then \
      python -m pip install --no-cache-dir --upgrade pip && \
      case "${TARGETARCH}" in \
        amd64) wheel_dir=/tmp/nt-core-wheel/amd64 ;; \
        arm64) wheel_dir=/tmp/nt-core-wheel/arm64 ;; \
        *) echo "Unsupported TARGETARCH=${TARGETARCH} for release-wheel mode" >&2; exit 1 ;; \
      esac && \
      find "${wheel_dir}" -maxdepth 1 -name 'nautilus_trader-*.whl' | grep -q . && \
      python -m pip install --no-cache-dir "${wheel_dir}"/nautilus_trader-*.whl ; \
    else \
      python -m pip install --no-cache-dir --upgrade pip && \
      python -m pip install --no-cache-dir nautilus_trader==1.224.0 ; \
    fi \
    && python -m pip install --no-cache-dir \
      pandas==2.3.3 \
      numpy==1.26.4 \
      scipy==1.11.4 \
      "PyYAML>=6.0" \
      "psycopg2-binary>=2.9.9" \
      "requests>=2.31.0" \
      "cryptography>=42.0.0"

FROM python:3.12-slim-bookworm AS runtime
ARG NT_CORE_BUILD_MODE

WORKDIR /app
COPY --from=nt-core-builder /opt/ntv3-venv /opt/ntv3-venv

ENV NTV3_NT_CORE_BUILD_MODE=${NT_CORE_BUILD_MODE}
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

CMD ["sh", "-c", "echo 'ERROR: No CMD provided. Override in your strategies.d/<name>.yml.' && exit 1"]
