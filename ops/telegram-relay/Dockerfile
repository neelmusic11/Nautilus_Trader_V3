FROM python:3.12-slim-bookworm@sha256:76d4b7b6305788c6b4c6a19d6a22a3921bf802e9af4d5e1e5bd771208dba74bf

WORKDIR /app

# Install dependencies in a separate layer for caching
COPY ops/telegram-relay/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy relay source
COPY ops/telegram-relay/*.py ./
COPY nui /app/nui

# Run as non-root. Docker API access is via DOCKER_HOST=tcp://docker-socket-proxy:2375
# (Strict mode read-only proxy — no socket mount in this container).
# Secrets are consumed via /run/secrets/* (Docker Compose secrets), not env vars.
RUN useradd -m -u 1000 relay && chown -R relay:relay /app
USER relay

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Writable path for chat_id — must match the bind-mount target in docker-compose.
# relay_state/ is chmod 700 and owned by the service user; secrets/ is host-only.
# The compose file ALSO sets this env var — these MUST always match.
ENV TELEGRAM_CHAT_ID_WRITE_PATH=/relay_state/telegram_chat_id.secret

# Health check: verify the bot token is structurally valid and Telegram is reachable.
# This is a real check — not "is Python importable?" which always passes.
# Fails fast if: token is missing, token has wrong format, or network is down.
HEALTHCHECK --interval=5m --start-period=30s --timeout=10s \
  CMD ["python3", "-c", "\nimport os, sys, urllib.request, json\ntoken_file = os.environ.get('TELEGRAM_BOT_TOKEN_FILE','')\ntoken = open(token_file).read().strip() if token_file and os.path.exists(token_file) else os.environ.get('TELEGRAM_BOT_TOKEN','')\nparts = token.split(':',1)\nsys.exit(1) if len(parts)!=2 or not parts[0].isdigit() else None\nr = urllib.request.urlopen(f'https://api.telegram.org/bot{token}/getMe', timeout=8)\nd = json.loads(r.read())\nsys.exit(0 if d.get('ok') else 1)\n"]

CMD ["python", "relay.py"]
