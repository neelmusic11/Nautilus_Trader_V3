FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends gcc \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir docker requests

WORKDIR /app
COPY health_monitor.py /app/health_monitor.py

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Non-root runtime user. The container's `group_add` (set in compose, value
# from $DOCKER_GID in .env) joins the running container to the host's docker
# group so the read-only socket mount is accessible without giving the
# process root.
RUN useradd -m -u 1000 monitor && chown -R monitor:monitor /app
USER monitor

CMD ["python", "health_monitor.py"]
