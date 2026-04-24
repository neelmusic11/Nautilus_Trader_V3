# NT-V3 Quickstart — 0 to running in 10 minutes

> **Target:** you have a fresh Ubuntu/Debian/Fedora machine (or macOS 13+, or Windows 10/11 with WSL2), a password, and 10 minutes. At the end: a running NT-V3 dashboard on `http://localhost:8095`.

---

## Step 1 — Clone the repo (30 s)

```bash
git clone https://github.com/neelmusic11/NT-V3.git
cd NT-V3
```

## Step 2 — Install Docker + deps (3-5 min)

**Linux (Ubuntu / Debian / Fedora):**
```bash
./scripts/bootstrap.sh
```
Follow the prompts. If you were just added to the `docker` group, log out + back in (or run `newgrp docker`) before the next step.

**Other platforms:**
```bash
./installer/install.sh          # auto-detects OS and dispatches
```
| OS | Alternative direct install |
|----|---------------------------|
| macOS | `./installer/macos.sh` |
| Windows | PowerShell as Administrator → `.\installer\windows.ps1` |

## Step 3 — Verify your machine is ready (10 s)

```bash
./scripts/preflight.sh
```
Expected:
```
[ ok ] docker installed
[ ok ] docker compose plugin
[ ok ] docker daemon reachable as <you>
[ ok ] 152 GB free on /home/<you>/NT-V3
[ ok ] Port 8095 free (manager)
[FAIL] secrets/*.secret missing  ← expected before step 4
```

## Step 4 — Generate secrets (2 min, one-time)

```bash
./scripts/init-secrets.sh
```

You'll be prompted for a dashboard password; press Enter to accept random defaults for JWT + Postgres. Optional: Telegram token for alerts.

## Step 5 — Start the stack (3-5 min first time, 10 s after)

```bash
./scripts/start.sh
```
This runs preflight again, then `docker compose up -d --build`. First time builds:
- `node:20-alpine` (~50 MB pull) — compiles V3 frontend JSX → JS
- `python:3.12-slim` (~120 MB pull) — installs manager deps
- `postgres:16-alpine` (~230 MB pull) — runs 21 init SQL migrations
- **Total**: ~400 MB pull + ~5 min of compile on a modern machine

When complete:
```
✓ Manager healthy after 8s

NT-V3 is up.
  Dashboard:  http://localhost:8095
  Login:      Use the password from secrets/nautilus_ui_password.secret
```

## Step 6 — Open the dashboard (10 s)

Browse to **http://localhost:8095** → enter the password → you should see the V3 dashboard with no strategies registered yet.

## Step 7 — Smoke test (optional, 5 s)

```bash
./scripts/smoke-test.sh
```
Verifies every endpoint: `/ping`, `/login`, `/strategies`, static assets, PostgreSQL, font serving.

---

## What next?

| Goal | Read this |
|------|-----------|
| Understand the architecture | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Deploy to production (TLS, reverse proxy, HA) | [DEPLOYMENT.md](DEPLOYMENT.md) |
| Day-2 operations (backups, upgrades, restarts) | [OPERATIONS.md](OPERATIONS.md) |
| Integrate a trading strategy | [SDK_INTEGRATION.md](SDK_INTEGRATION.md) |
| Look up a REST endpoint or SSE event | [API.md](API.md) |
| Debug a problem | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| Useful `docker` commands | [DOCKER_COMMANDS.md](DOCKER_COMMANDS.md) |
| Vendored NautilusTrader engine | [NAUTILUS_CORE.md](NAUTILUS_CORE.md) |

---

## Common first-run issues

### "docker: command not found"

Bootstrap didn't complete. Verify: `which docker`. If empty, re-run `./scripts/bootstrap.sh` and watch for errors.

### "permission denied" talking to docker

You're not in the `docker` group. Fix:
```bash
sudo usermod -aG docker $USER
newgrp docker          # refresh group in current shell
```
Verify: `docker ps` should now print the empty container list without sudo.

### Port 8095 already bound

Another service is using the port. Change it via `.env`:
```bash
echo 'NT_V3_MANAGER_PORT=9095' >> .env
./scripts/start.sh
```

### Frontend doesn't load (blank page)

The pre-compiled `dist/` is in the repo, and the Dockerfile re-builds it on every image build. If both paths fail somehow, build manually:
```bash
./scripts/build-frontend.sh
docker compose -f docker-compose.yml restart manager
```

### Can't connect to dashboard from another machine on the LAN

Default binding is `0.0.0.0:8095` → reachable from LAN. If blocked: check firewall (`sudo ufw status` on Ubuntu).

### More issues

→ [TROUBLESHOOTING.md](TROUBLESHOOTING.md) has a full symptom → fix reference.
