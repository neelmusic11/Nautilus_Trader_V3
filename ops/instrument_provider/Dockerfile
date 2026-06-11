FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf

RUN apt-get update && apt-get install -y --no-install-recommends gcc \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    "fastapi>=0.110" \
    "uvicorn[standard]>=0.27" \
    "requests>=2.31"

WORKDIR /app
COPY server.py /app/server.py
COPY client.py /app/client.py
COPY healthcheck.py /app/healthcheck.py

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Non-root runtime user. Pinned UID 1000 matches the strategy + manager
# containers so volume permissions align if /app gets mounted.
RUN useradd -m -u 1000 sidecar && chown -R sidecar:sidecar /app
USER sidecar

EXPOSE 8765

# Sidecar exposes /health for the docker healthcheck. 30s is generous —
# the refresh thread populates the cache in <2s under normal conditions.
# RC-001: probe over mTLS via healthcheck.py (the server mandates mTLS per
# §9.6.2; the prior plaintext urllib probe and the compose curl probe both
# failed — curl is absent from this image). Reused by the compose
# healthcheck. requests is already installed; no OS package is added.
# timeout=10s gives headroom over the probe's worst case (~6s: requests
# applies the 3s timeout independently to connect and read) + interpreter
# start, so the script returns its operator-readable failure before Docker
# SIGKILLs it.
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD ["python", "/app/healthcheck.py"]

CMD ["python", "server.py"]
