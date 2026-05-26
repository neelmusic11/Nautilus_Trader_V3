# ── Stage 1: V3 frontend builder ─────────────────────────────────────────────
# Pre-compiles v3_app.jsx + v3_ext.jsx into /app/static/v3/dist/*.js so the
# browser doesn't need @babel/standalone. The committed dist/ under
# static/v3/dist/ is a fallback for no-Docker deploys; this stage re-builds
# from source during every image build so the image is always current.
FROM node:20-alpine AS frontend-builder
WORKDIR /src
# Build context is repo root (compose: context: .). Paths are relative
# to /home/neelesh/NT-V3/. (Changed from ./nui in A2.T3 / AUD-023 so the
# Dockerfile can also COPY alembic/ at the repo root.)
COPY nui/manager/static/v3/package.json         ./
COPY nui/manager/static/v3/package-lock.json    ./
COPY nui/manager/static/v3/.babelrc.json        ./
RUN npm ci --no-audit --no-fund --omit=optional
COPY nui/manager/static/v3/components           ./components
RUN npm run build


# ── Stage 2: Python runtime ──────────────────────────────────────────────────
FROM python:3.12-slim-bookworm AS base

WORKDIR /app

# Item 51-C/c (2026-04-26): postgresql-client-16 provides pg_dump for
# the /admin/pg/backup endpoint. Pulled from PostgreSQL's official
# apt repo because Debian 12's stock postgresql-client is v15 and
# pg_dump rejects servers newer than itself ("server version: 16.13;
# pg_dump version: 15.16"). Server is PG 16; client must match.
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates gnupg lsb-release \
    && install -d -m 0755 /usr/share/postgresql-common/pgdg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get install -y --no-install-recommends postgresql-client-16 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 nautilusui

COPY nui/manager/requirements.txt .
# psutil==5.9.8 ships no manylinux_aarch64 wheel for cp312, so pip falls back
# to a from-source build. Install gcc transiently for the pip step, then purge
# to keep the image lean. Image grows ~5MB after purge vs ~150MB if we kept gcc.
RUN apt-get update && apt-get install -y --no-install-recommends gcc python3-dev \
    && pip install --no-cache-dir -r requirements.txt \
    && apt-get purge -y gcc python3-dev \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

COPY nui/manager/manager.py            .
COPY nui/manager/auth.py               .
COPY nui/manager/ui_assets.py          .
COPY nui/manager/db.py                 .
COPY nui/manager/commands.py           .
COPY nui/manager/upnl_stream.py        .
COPY nui/manager/pg_endpoints.py       .
COPY nui/manager/notifications.py      .
COPY nui/manager/pg_trades.py          .
COPY nui/manager/pnl_decomposition.py  .
COPY nui/manager/regime_timeline.py    .
COPY nui/manager/dsn.py                .
COPY nui/manager/static                /app/static
# Overlay freshly-compiled V3 bundles from the builder stage.
COPY --from=frontend-builder /src/dist      /app/static/v3/dist

# A2.T3 / AUD-023: bundle the Alembic baseline so manager's boot-time
# assert_alembic_at_head() can resolve script.get_current_head() from
# the image-baked alembic/versions/ directory (NOT from a host bind-
# mount, which would couple the manager image to whatever's on the
# host filesystem). docker-compose.yml does NOT mount alembic/ — every
# manager image has its own frozen copy.
COPY alembic/                      /app/alembic/

# ── Runtime environment ────────────────────────────────────────────────────────
# No credentials baked into the image.
# NAUTILUS_UI_PASSWORD and NAUTILUS_UI_SECRET must be supplied at runtime via
# Docker secrets. POSTGRES_DSN_FILE must point to the PG connection string secret.
ENV NAUTILUS_UI_PORT=8095
ENV PYTHONPATH=/app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV ALEMBIC_CONFIG_PATH=/app/alembic/alembic.ini

EXPOSE 8095

USER nautilusui

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -sf http://localhost:8095/api/v1/healthz || exit 1

CMD ["python", "manager.py"]
