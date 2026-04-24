# ── Stage 1: V3 frontend builder ─────────────────────────────────────────────
# Pre-compiles v3_app.jsx + v3_ext.jsx into /app/static/v3/dist/*.js so the
# browser doesn't need @babel/standalone. The committed dist/ under
# static/v3/dist/ is a fallback for no-Docker deploys; this stage re-builds
# from source during every image build so the image is always current.
FROM node:20-alpine AS frontend-builder
WORKDIR /src
COPY manager/static/v3/package.json         ./
COPY manager/static/v3/package-lock.json    ./
COPY manager/static/v3/.babelrc.json        ./
RUN npm ci --no-audit --no-fund --omit=optional
COPY manager/static/v3/components           ./components
RUN npm run build


# ── Stage 2: Python runtime ──────────────────────────────────────────────────
FROM python:3.12-slim-bookworm AS base

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 nautilusui

COPY manager/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY manager/manager.py            .
COPY manager/auth.py               .
COPY manager/ui_assets.py          .
COPY manager/db.py                 .
COPY manager/commands.py           .
COPY manager/upnl_stream.py        .
COPY manager/pg_endpoints.py       .
COPY manager/notifications.py      .
COPY manager/pg_trades.py          .
COPY manager/pnl_decomposition.py  .
COPY manager/regime_timeline.py    .
COPY manager/static                /app/static
# Overlay freshly-compiled V3 bundles from the builder stage.
# If this COPY silently no-ops (shouldn't — builder stage guarantees these
# files exist), the image still boots because static/v3/dist/ from the
# previous COPY has the committed fallback bundles.
COPY --from=frontend-builder /src/dist      /app/static/v3/dist
COPY db/init_db.sql                /app/db/init_db.sql

# ── Runtime environment ────────────────────────────────────────────────────────
# Path defaults only — no credentials baked into the image.
# NAUTILUS_UI_PASSWORD and NAUTILUS_UI_SECRET must be supplied at runtime via
# Docker secrets (NAUTILUS_UI_SECRET_FILE) or compose environment.
# The image deliberately ships with NO password so a misconfigured deployment
# fails closed (random unusable password) rather than open with a known default.
ENV NAUTILUS_UI_DB=/data/nautilus_ui.sqlite
ENV NAUTILUS_UI_PORT=8095
ENV PYTHONPATH=/app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Pre-create /data owned by nautilusui so the named volume inherits correct
# permissions on first mount (Docker copies image directory ownership to
# fresh named volumes).
RUN mkdir -p /data && chown nautilusui:nautilusui /data

EXPOSE 8095

USER nautilusui

HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
  CMD curl -f http://localhost:8095/api/v1/ping || exit 1

CMD ["python", "manager.py"]
