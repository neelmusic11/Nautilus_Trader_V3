FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends gcc \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    "fastapi>=0.110" \
    "uvicorn[standard]>=0.27" \
    "requests>=2.31"

WORKDIR /app
COPY server.py /app/server.py
COPY client.py /app/client.py

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Non-root runtime user. Pinned UID 1000 matches the strategy + manager
# containers so volume permissions align if /app gets mounted.
RUN useradd -m -u 1000 sidecar && chown -R sidecar:sidecar /app
USER sidecar

EXPOSE 8765

# Sidecar exposes /health for the docker healthcheck. 30s is generous —
# the refresh thread populates the cache in <2s under normal conditions.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8765/health', timeout=3)" || exit 1

CMD ["python", "server.py"]
