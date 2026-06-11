# nt-v3-cdc-translator — out-of-process CDC consumer for NT-core's Redis
# MessageBus stream. Projects domain events into the canonical NT-core PG
# schema. See docs/WS3_OPTION_E_PLAN.md.

FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf AS runtime

# Pinned versions, no surprises:
#   redis     5.x — XREADGROUP / XACK / XINFO support, hiredis acceleration
#   psycopg2  2.9 — same as health-monitor and bridge actor use elsewhere
#   msgspec   0.18 — fast msgpack/json decoder; matches NT-core's
#                    MessageBusConfig.encoding default (msgpack)
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir \
       "redis==5.0.8" \
       "hiredis==2.3.2" \
       "psycopg2-binary==2.9.12" \
       "msgspec==0.18.6"

WORKDIR /app
COPY translator.py pg.py encoding.py /app/
COPY handlers/ /app/handlers/
COPY tests/ /app/tests/

RUN useradd -m -u 1000 translator && chown -R translator:translator /app
USER translator

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

CMD ["python", "/app/translator.py"]
