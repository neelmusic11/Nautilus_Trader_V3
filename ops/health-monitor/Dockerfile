FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf

RUN apt-get update && apt-get install -y --no-install-recommends gcc \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir docker requests psycopg2-binary redis

WORKDIR /app
COPY health_monitor.py /app/health_monitor.py
COPY dsn.py            /app/dsn.py

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Non-root runtime user. No docker socket access in this container — Docker API
# calls go through the docker-socket-proxy via DOCKER_HOST=tcp://...:2375.
RUN useradd -m -u 1000 monitor && chown -R monitor:monitor /app
USER monitor

CMD ["python", "health_monitor.py"]
