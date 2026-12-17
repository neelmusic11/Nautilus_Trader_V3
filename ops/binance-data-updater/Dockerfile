FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf

# gcc: numpy C extensions
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc g++ \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ── Python deps ───────────────────────────────────────────────────────────────
COPY ops/binance-data-updater/requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# ── Data scripts (zero ccxt deps; fetch_data.py uses stdlib urllib) ──────────
COPY ops/binance-data-updater/scripts/ /app/scripts/
COPY ntv4/__init__.py /app/ntv4/__init__.py
COPY ntv4/marketdata/ /app/ntv4/marketdata/
RUN chmod +x /app/scripts/binance_data_refresh_loop.sh

# ── Non-root user ─────────────────────────────────────────────────────────────
RUN useradd -m -u 1000 strategy \
    && mkdir -p /app/logs \
    && chown -R strategy:strategy /app
USER strategy

ENV PYTHONPATH=/app:/app/scripts
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# ── Health: refresh loop writes /tmp/data_updater_health each cycle ───────────
# 1h/5m candles run hourly; funding runs every 8h. Health stamps are written
# after every sub-step. Max gap between health stamps is under 2h during normal operation,
# so TTL=21600s (6h) leaves restart grace while still catching a wedged updater.
HEALTHCHECK --interval=30m --start-period=5m --timeout=10s \
    CMD python3 -c "import time,pathlib; f=pathlib.Path('/tmp/data_updater_health'); \
    assert (time.time()-float(f.read_text().strip()))<21600" || exit 1

# ── Entry: scheduled refresh loop ─────────────────────────────────────────────
CMD ["bash", "/app/scripts/binance_data_refresh_loop.sh"]
