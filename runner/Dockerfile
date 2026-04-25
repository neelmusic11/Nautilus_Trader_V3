# nt-v3-nautilus-runner — shared image for ALL strategy containers.
#
# ONE image, N containers. Every strategy plugin in strategies.d/*.yml
# references this image. When you add a strategy you do NOT add a Dockerfile
# — the contract is: provide strategy code + YAML config, the platform
# provides this runtime.
#
# Built automatically by ./scripts/start.sh (compose --profile build), or
# manually:
#   docker build -t nt-v3-nautilus-runner:latest -f runner/Dockerfile runner/
#
# Volume mounts at runtime (declared per-strategy in strategies.d/<name>.yml):
#   /app/strategies  ← ${STRATEGIES_DIR}    (read-only — operator's strategy code)
#   /app/sdk         ← ./nui/sdk/            (read-only — platform SDK)
#   /app/logs        ← ./logs/<strategy>/   (read-write)
#
# Secrets injected at /run/secrets/ (binance API keys, pg_dsn, etc.).
# No hardcoded paths — works from any clone location.

FROM python:3.12-slim-bookworm AS runtime

# Build deps (gcc for wheel builds on ARM hosts)
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# NautilusTrader + common deps. Pinned to match upstream NT core submodule.
# Splitting into a separate RUN preserves the layer cache when only the SDK changes.
RUN pip install --no-cache-dir \
    nautilus_trader==1.224.0 \
    pandas==2.3.3 \
    numpy==1.26.4 \
    scipy==1.11.4 \
    "PyYAML>=6.0" \
    "psycopg2-binary>=2.9.9" \
    "requests>=2.31.0" \
    "cryptography>=42.0.0"

# Non-root user (security baseline — strategies run unprivileged)
RUN useradd -m -u 1000 strategy \
    && mkdir -p /app/catalog /app/trades /app/logs \
    && chown -R strategy:strategy /app
USER strategy

ENV PYTHONPATH=/app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Health: any strategy must write a *_health timestamp file in /tmp within TTL.
# 9-hour TTL covers the longest legitimate gap (8h funding + 1h buffer).
HEALTHCHECK --interval=15m --start-period=15m --timeout=10s \
    CMD python3 -c "\
import time, pathlib, sys; \
files = list(pathlib.Path('/tmp').glob('*_health')); \
sys.exit(1) if not files else None; \
ages = [time.time() - float(f.read_text().strip()) for f in files]; \
sys.exit(0 if min(ages) < 32400 else 1)" || exit 1

# No default CMD — every overlay supplies its own:
#   command: python /app/strategies/run.py --config /app/strategies/foo.yaml
CMD ["sh", "-c", "echo 'ERROR: No CMD provided. Override in your strategies.d/<name>.yml.' && exit 1"]
