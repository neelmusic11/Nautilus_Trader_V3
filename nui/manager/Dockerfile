# ── Stage 1: V3 frontend builder ─────────────────────────────────────────────
# Pre-compiles v3_app.jsx + v3_ext.jsx into /app/nui/manager/static/v3/dist/*.js
# so the browser doesn't need @babel/standalone. The committed dist/ under
# static/v3/dist/ is a fallback for no-Docker deploys; this stage re-builds
# from source during every image build so the image is always current.
#
# A3.T5-β.1 finding #7: build context changed from `./nui` to `.` (project
# root) so the image can preserve the `nui/manager/...` package hierarchy.
# Future router carve-out PRs (A3.T1.*) introduce sibling modules at
# `nui/manager/routers/X.py` that import via `from nui.manager.X import …`
# (the canonical full-package form). Flat-layout images that COPY individual
# files into /app/ break those imports at boot. Package layout is the fix.
FROM node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293 AS frontend-builder
WORKDIR /src
# Build context is repo root (compose: context: .). Paths are relative
# to the repo root. (Changed from ./nui in A2.T3 / AUD-023 so the
# Dockerfile can also COPY alembic/ at the repo root.)
COPY nui/manager/static/v3/package.json         ./
COPY nui/manager/static/v3/package-lock.json    ./
COPY nui/manager/static/v3/.babelrc.json        ./
RUN npm ci --no-audit --no-fund --omit=optional
COPY nui/manager/static/v3/components           ./components
RUN npm run build


# ── Stage 2: Python runtime ──────────────────────────────────────────────────
FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf AS base
ARG NTV3_BUILD_COMMIT=unknown
ARG NTV3_BUILD_BRANCH=unknown
ARG NTV3_BUILD_DATE=unknown
ARG NTV3_BUILD_SOURCE=local

LABEL org.opencontainers.image.title="nt-v3-manager" \
      org.opencontainers.image.description="NT-V3 manager dashboard and API" \
      org.opencontainers.image.revision="${NTV3_BUILD_COMMIT}" \
      org.opencontainers.image.created="${NTV3_BUILD_DATE}" \
      org.opencontainers.image.source="${NTV3_BUILD_SOURCE}" \
      ntv3.build.branch="${NTV3_BUILD_BRANCH}"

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

# A3.T5-β.1 finding #7: COPY the full `nui` package so import paths like
# `from nui.manager.X import …` (used by carved routers + sdk modules)
# resolve correctly at runtime. PYTHONPATH=/app means `nui` is on the
# import path. PEP 420 namespace packages mean no `__init__.py` is
# required for the `nui` or `nui/manager` directories. Supersedes the
# pre-PR-#22 per-file `COPY nui/manager/X.py .` flat-layout pattern.
COPY nui /app/nui
# Overlay freshly-compiled V3 bundles from the builder stage.
COPY --from=frontend-builder /src/dist      /app/nui/manager/static/v3/dist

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
ENV NTV3_COMPONENT=manager
ENV NTV3_IMAGE=nt-v3-manager:latest
ENV NTV3_BUILD_COMMIT=${NTV3_BUILD_COMMIT}
ENV NTV3_BUILD_BRANCH=${NTV3_BUILD_BRANCH}
ENV NTV3_BUILD_DATE=${NTV3_BUILD_DATE}

EXPOSE 8095

USER nautilusui

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -sf http://localhost:8095/api/v1/healthz || exit 1

# A3.T5-β.1 finding #7: run as module under the package path so
# `from .routers.X import …` (relative) resolves correctly. Running as
# `python manager.py` would re-load it as the top-level module `manager`
# (no parent package) — relative-import fallbacks would still work via
# the except-flat clause, but `from nui.manager.X` paths used by routers
# would not.
CMD ["python", "-m", "nui.manager.manager"]
