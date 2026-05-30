# NT-V3 Production Deployment Guide

> **Audience:** SREs and platform operators deploying NT-V3 beyond a developer
> laptop. If you are bringing the stack up locally for the first time, start
> with [QUICKSTART.md](QUICKSTART.md) instead — this document assumes you have
> already walked the quickstart at least once.

> **Recent updates (3.1.0, 2026-04-27):** Tier-A durability is on by default.
> PG data and WAL archive live on host bind-mounts (`./data/postgres/`,
> `./data/postgres-wal/`) — no more named volumes for primary data. The
> manager image ships `postgresql-client-16` so `/api/v1/admin/pg/backup`
> works without `docker exec`. New deploy step: run
> `bash scripts/setup-host-dirs.sh` after secrets, before `start.sh`.
> Backup/DR section (§12) has been rewritten around the rolling
> hourly/daily/weekly cron driver. Full delta in
> [CHANGELOG.md §3.1.0](../CHANGELOG.md).

This document covers the full journey from bare hardware to a production-grade
NT-V3 dashboard: hardware sizing, a pre-deploy checklist, the standard
procedure, reverse-proxy examples (Caddy / Nginx / Traefik), secrets
management, DB topology, network diagrams, scaling, rolling updates,
monitoring, backup, and hardening.

Cross-references:

| Doc | When to read |
|-----|--------------|
| [QUICKSTART.md](QUICKSTART.md)           | First time bringing the stack up |
| `docs/sys_docs/OPERATIONS.md`                     | Day-2 ops: runbook, on-call, failovers |
| `docs/TROUBLESHOOTING.md`                | Specific error signatures → fixes |
| `docs/sys_docs/DOCKER_COMMANDS.md`                | Copy-pasteable debug command reference |

---

## 1. Deployment Targets

NT-V3 is primarily designed as a single-host Docker Compose stack. Other
topologies are technically possible but receive varying levels of support.

| Scenario                               | Status       | Notes |
|----------------------------------------|--------------|-------|
| Single-host dev (laptop, `make dev`)   | Supported    | Reference target for contributors |
| Single-host prod (VM / bare metal)     | Supported    | Reference target for operators |
| Two-host prod (manager + PG split)     | Works        | Requires external PG DSN, private network; tested internally |
| Cloud VM + managed PG (AWS/GCP)        | Works        | RDS + EC2 or CloudSQL + GCE validated |
| Bare metal (on-prem rack)              | Works        | Same as single-host prod; add LUKS/RAID per site policy |
| Kubernetes                             | Untested     | No Helm chart shipped; compose is the source of truth |

**Cost of picking the wrong target:** Running NT-V3 on Kubernetes without a
maintained Helm chart means you inherit the full burden of translating the
security contract (`read_only: true`, `cap_drop: ALL`, Docker secrets) into
your own manifests. Expect to lose a week and discover subtle differences the
first time you do a secret rotation. For most operators, a well-sized single
VM is the right answer.

---

## 2. Hardware Sizing

Numbers below assume Linux x86_64, SSD storage, and standard OS overhead.
Manager memory is hard-capped at 512 MB (see `docker-compose.yml:139`).

| Profile                             | vCPU (min / rec) | RAM (min / rec) | Disk (min / rec) | Notes |
|-------------------------------------|------------------|-----------------|------------------|-------|
| Dev (laptop, `make dev`)            | 2 / 4            | 4 GB / 8 GB     | 20 GB / 40 GB    | SQLite only; no PG |
| Prod single-strategy                | 2 / 4            | 4 GB / 8 GB     | 40 GB / 100 GB   | Manager + PG + 1 strategy container |
| Prod multi-strategy (5+ strategies) | 4 / 8            | 8 GB / 16 GB    | 100 GB / 250 GB  | Linear RAM growth per strategy container (~256 MB each) |

Disk budget — rule of thumb:

- Manager image build cache:            ~2 GB
- Postgres data (`nt-v3-postgres-data`):  grows with trade volume; plan 20–40 GB/yr for 5 active strategies
- Docker log ring buffer:               capped at `10m × 3 files` per container (see `docker-compose.yml:81`)
- OS + Docker engine:                   ~10 GB

**Cost of under-sizing:** If PG runs out of disk, writes fail and the manager
starts returning 500s on any endpoint that touches the trade ledger.
Healthcheck at `/api/v1/ping` (the simplest route) may still pass, so
external monitors can show green while trades silently drop. Always alert
on disk free <15%.

---

## 3. Pre-Deployment Checklist

Confirm **every item** before running `./scripts/start.sh` in production.

- [ ] 3.1  **OS version:** Ubuntu 22.04 LTS or 24.04 LTS / Debian 12 / RHEL 9.
  Older kernels may miss features required by `read_only: true` + overlay2.
- [ ] 3.2  **Docker Engine:** `>= 24.0` with the Compose v2 plugin.
  Verify: `docker --version && docker compose version`
- [ ] 3.3  **cgroups v2 enabled:** `stat -fc %T /sys/fs/cgroup` returns
  `cgroup2fs`. Required for reliable `mem_limit`.
- [ ] 3.4  **Swap disabled (PG host):** `sudo swapoff -a && sudo sed -i '/ swap / s/^/#/' /etc/fstab`.
  Postgres hates swap — latency spikes and WAL tails.
- [ ] 3.5  **Filesystem on SSD:** `/var/lib/docker` must be on SSD (ext4 or xfs).
  HDD will silently ruin PG throughput.
- [ ] 3.6  **Firewall:** ports 22 (SSH, rate-limited) and 443 (TLS) open;
  8095 **NOT** exposed externally (reverse proxy sits in front).
- [ ] 3.7  **DNS:** A/AAAA record for `nt-v3.example.com` pointed at the host,
  propagated (`dig +short nt-v3.example.com`).
- [ ] 3.8  **TLS cert plan:** Caddy auto-LE / Nginx + certbot / Cloudflare
  origin cert — decide now, not during incident.
- [ ] 3.9  **Secret vault choice:** `./secrets/` files vs Docker Swarm secrets
  vs HashiCorp Vault vs AWS Secrets Manager vs GCP Secret Manager — see §6.
- [ ] 3.10 **NTP sync:** `timedatectl status` shows `System clock synchronized: yes`.
  Trade timestamps drift → reconciliation pain.
- [ ] 3.11 **Dedicated OS user:** a non-root `nautilus` user with membership in the `docker` group.
- [ ] 3.12 **SSH hardened:** key-only auth, no root login, fail2ban or equivalent.
- [ ] 3.13 **Backup plan:** target + cadence + retention for `nt-v3-postgres-data`,
  `nt-v3-manager-data`, and `./secrets/` — see §12.
- [ ] 3.14 **Monitoring plan:** who watches the healthcheck, what pages them,
  and where the dashboard lives — see §11.
- [ ] 3.15 **On-call rota:** written rota with at least two humans, escalation
  contacts, and a runbook link in the pager text.
- [ ] 3.16 **Incident channel:** Slack/Matrix/PagerDuty channel decided.
- [ ] 3.17 **Change window:** documented deploy window and rollback criteria.
- [ ] 3.18 **Out-of-band access:** serial console / IPMI / cloud console
  tested — do not discover during an incident that SSH was the only way in.
- [ ] 3.19 **Minimum free disk:** `df -BG /var/lib/docker` shows ≥10 GB
  (preflight enforces this at `scripts/preflight.sh:38`).
- [ ] 3.20 **Network egress:** host can reach `registry-1.docker.io`,
  `ghcr.io`, and `pypi.org` (image build pulls wheels).

**Cost of skipping the TLS plan (3.8):** You will bind the manager to 0.0.0.0
"just for the demo" and never come back. The manager password will cross the
LAN in cleartext the first time someone logs in. Do not skip.

---

## 4. Standard Deployment Procedure

The reference target: a single Ubuntu 22.04/24.04 LTS VM with 4 vCPU / 8 GB
RAM / 100 GB SSD running the full `docker-compose.yml` stack behind a reverse
proxy.

### 4a. OS Preparation

```bash
# 1. Create unprivileged service user
sudo adduser --disabled-password --gecos "NT-V3 operator" nautilus
sudo usermod -aG docker nautilus   # docker group added after bootstrap
sudo mkdir -p /home/nautilus/.ssh
sudo cp ~/.ssh/authorized_keys /home/nautilus/.ssh/
sudo chown -R nautilus:nautilus /home/nautilus/.ssh
sudo chmod 700 /home/nautilus/.ssh && sudo chmod 600 /home/nautilus/.ssh/authorized_keys

# 2. Disk layout — put Docker on SSD. If /var/lib/docker is already there,
#    skip. Otherwise move it:
sudo systemctl stop docker docker.socket 2>/dev/null || true
sudo mv /var/lib/docker /srv/docker       # assuming /srv is the SSD
sudo ln -s /srv/docker /var/lib/docker
sudo systemctl start docker

# 3. Disable swap (required on the PG host)
sudo swapoff -a
sudo sed -i.bak '/ swap / s/^/#/' /etc/fstab
free -h       # Swap row should read 0B

# 4. Kernel tuning for PG
echo 'vm.swappiness = 1'       | sudo tee -a /etc/sysctl.d/99-nt-v3.conf
echo 'vm.overcommit_memory = 2' | sudo tee -a /etc/sysctl.d/99-nt-v3.conf
sudo sysctl --system

# 5. Open firewall for SSH + HTTPS only
sudo ufw allow 22/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
```

**Cost of leaving swap on:** Postgres page cache gets evicted under memory
pressure, WAL fsyncs stall for seconds, and the manager healthcheck flaps.
`swapoff -a` is mandatory on the PG host.

### 4b. Install via `./scripts/bootstrap.sh`

`bootstrap.sh` is idempotent — safe to re-run. It installs the Docker Engine,
the Compose v2 plugin, curl, and git. It does **not** log you into any
registry or create secrets.

```bash
sudo su - nautilus
git clone https://github.com/YOUR-ORG/NT-V3.git ~/NT-V3
cd ~/NT-V3
./scripts/bootstrap.sh
```

**Verify after bootstrap:**

```bash
docker --version                    # expect: Docker version 24.x or newer
docker compose version              # expect: Docker Compose version v2.x
docker run --rm hello-world         # proves the daemon + user permissions
id | grep -o docker                 # must print: docker
```

If the last line is empty, your shell has not picked up the new group. Log
out and back in, or run `newgrp docker`.

### 4c. Clone Repo + Fetch the Correct Tag

Never deploy `main` to production — pin a tag.

```bash
cd ~/NT-V3
git fetch --tags
git tag -l | tail -10               # list recent tags
git checkout v3.0.0                 # or the version you have approved
cat VERSION                         # confirms the version baked into the tree
```

If you are upgrading an existing host, see §10 for the rolling-update
procedure — **do not** `git checkout` on a running deployment without
stopping containers first.

### 4d. Secret Generation

```bash
./scripts/init-secrets.sh
```

The script writes eight files (all listed in `docker-compose.yml:32-48`):

```
secrets/
├── nautilus_ui_password.secret    # dashboard login password
├── nautilus_ui_secret.secret      # Flask/FastAPI session signing key
├── pg_password.secret             # Postgres superuser password
├── pg_dsn.secret                  # manager → PG (trade store)
├── pg_marketdata_dsn.secret       # manager → PG (market data)
├── trading_ops_dsn.secret         # strategy runtime DSN
├── telegram_bot_token.secret      # optional: Telegram alerts
└── telegram_chat_id.secret        # optional: Telegram alerts
```

**Permissions:** the script chmods these to `600`. Verify:

```bash
ls -l secrets/ | awk '{print $1, $NF}'
# Every file must read: -rw------- *.secret
```

**Multi-host secret distribution:** For a two-host split (§8b) or any
scenario where multiple boxes need the same secret material, do NOT rsync
`./secrets/` over SSH long-term. Pick one of:

- **HashiCorp Vault** (`vault kv get secret/nt-v3/pg_dsn`) — render files at
  boot via `vault agent template`, then mount into the container. Example
  compose override in §6.
- **AWS Secrets Manager** (`aws secretsmanager get-secret-value`) — use the
  `secrets-manager-sidecar` pattern or systemd unit that renders
  `./secrets/*.secret` on boot.
- **GCP Secret Manager** (`gcloud secrets versions access`) — same pattern,
  plus Workload Identity if on GKE/GCE.

**Cost of committing `./secrets/`:** If you ever do `git add secrets/` by
accident, rotate every file listed above *and* the PG data volume (the
PG password is baked into the on-disk cluster at first boot). Budget a full
maintenance window.

### 4e. `.env` Customization

Copy the example file and edit only what you need.

```bash
cp .env.example .env
$EDITOR .env
```

Production-relevant knobs (all defined in `.env.example`):

| Var                         | Prod recommendation | Why |
|-----------------------------|---------------------|-----|
| `NT_V3_MANAGER_HOST_BIND`   | `127.0.0.1`         | Force traffic through the reverse proxy. `0.0.0.0` is only correct if you trust your LAN and are not terminating TLS. |
| `NT_V3_MANAGER_PORT`        | `8095` (default)    | Change if port is already taken; reverse-proxy upstream must match. |
| `NT_V3_DEV_PORT`            | `8096`              | Only used by `docker-compose.dev.yml` — avoid clashing with prod. |
| `LOG_LEVEL`                 | `INFO`              | `DEBUG` only when diagnosing a specific incident; it is chatty. |
| `NT_CORE_UPGRADE_TARGET`    | blank               | Only set when pinning an NT core upgrade (see §10). |

The compose file reads `NT_V3_MANAGER_HOST_BIND` and `NT_V3_MANAGER_PORT` at
`docker-compose.yml:102`. Verify with:

```bash
docker compose config | grep -A1 '^\s*ports:' | head -4
```

### 4f. Bootstrap Host Bind-Mount Dirs (3.1.0+)

```bash
bash scripts/setup-host-dirs.sh
```

Idempotent. Creates `./data/postgres/` (chowned UID 70 via a throwaway
Docker container so no host root needed), `./data/postgres-wal/` (UID 70),
`./backups/{hourly,daily,weekly}/` (UID 1000), `./relay_state/` (UID 1000),
`./logs/` (UID 1000). Re-run safely if perms drifted.

**Strategy log dirs are autodiscovered from `strategies.d/*.yml`** (since
W1.T2 / AUD-037, 2026-05-22). Adding a new strategy overlay → re-running
`setup-host-dirs.sh` creates `./logs/<alias>/` owned by `MGR_UID:MGR_GID`.
This replaces the previous hardcoded 4-tuple that silently left every
new strategy beyond the original 4 with a `root:root` log dir → container
log writes failed silently under `read_only: true`. The CI gate
`tests/test_log_dirs_match_strategies.py` fails if the overlay set and
on-disk `logs/` set diverge.

All paths are RELATIVE to the compose project root → identical layout on
any deployment host. No host-specific paths in `docker-compose.yml`.

**If this step is skipped**, `docker compose up -d` will still create the
directories, but Postgres will fail with "permission denied on data
directory" because the container's UID 70 won't match the host owner.
Strategy containers running with `read_only: true` will instead start
cleanly but **silently lose every log line** until ownership is repaired
(this was the AUD-037 incident class). Always re-run after adding a
strategy overlay.

### 4g. Preflight + Start

```bash
./scripts/preflight.sh          # refuses if anything is wrong
./scripts/start.sh              # builds + starts + waits for health (60s timeout)
```

`preflight.sh` (`scripts/preflight.sh:13-89`) checks:

1. Docker daemon reachable as the current user
2. Disk has ≥10 GB free (warns at 5–10 GB)
3. Manager port is not already bound
4. All eight secret files exist + non-empty
5. Both compose files parse without error

`start.sh` (`scripts/start.sh:10-38`) runs preflight, then
`docker compose up -d --build`, then polls `GET /api/v1/ping` until it
returns 200 or 60 s elapses.

**Cost of skipping preflight:** You get ambiguous "container exited with
code 1" failures 45 s into boot. Preflight gives named failures you can fix
in seconds.

### 4g.1. Initial Historical Marketdata Seed (3.1.18+, automatic on fresh deploy)

Brand-new deployments have empty marketdata tables, but every shipped
strategy needs at least 30 days (5m intraday) and up to 2+ years (BTC
SMA200 / ATR-rank) of history to make any decision. The data-updater
container detects this on first boot and runs
`initial_historical_backfill.py` **before** entering its hourly loop.

**Wall time on a fresh deploy: 30-90 minutes.** Watch:

```bash
docker logs -f nt-v3-binance-data-updater
# look for:
#   --- STARTUP: initial historical backfill check ---
#   INFO initial_backfill: [1d  futures candles ...] starting (days=730)
#   INFO initial_backfill: Initial historical backfill completed in NNNNs.
```

On every subsequent restart this is a sub-second no-op (sentinel row in
`initial_backfill_log` table → exit 0 immediately). Strategies should
not be brought online until this step completes.

**Tunable env (set in `.env` BEFORE first start; ignored thereafter):**

```bash
INITIAL_BACKFILL_DAYS_5M=180        # default 90; ~26M rows at 90d
INITIAL_BACKFILL_DAYS_1H=1095       # default 730
INITIAL_BACKFILL_DAYS_6H=730
INITIAL_BACKFILL_DAYS_1D=730
INITIAL_BACKFILL_DAYS_FUNDING=730
INITIAL_BACKFILL_SKIP_5M=1          # skip the largest target (constrained-disk hosts)
```

**Manual retry after partial failure:**

```bash
FORCE=1 ./scripts/initial-backfill.sh
# or to inspect what the worker considered:
docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "SELECT * FROM initial_backfill_log;"
```

The script's three-gate idempotency (sentinel completed → empty-tables →
in_progress) is documented in
[ARCHITECTURE.md §4.1.D](sys_docs/ARCHITECTURE.md#41d--marketdata-separate-writer).

### 4h. Install Backup Cron (3.1.0+)

```bash
bash scripts/install-backup-cron.sh
```

Registers three host crontab entries (tagged `# nt-v3-pg-backup`):

| Schedule (UTC) | Tier | Retention |
|----------------|------|-----------|
| `0 * * * *` | hourly | 24 |
| `30 0 * * *` | daily | 7 |
| `0 2 * * 0` | weekly | 4 |

Idempotent — re-running replaces tagged lines, never duplicates. Logs at
`./logs/backups/{pg-backup.log, cron.log}`. Full design in
[ARCHITECTURE.md §9](sys_docs/ARCHITECTURE.md#9-durability-layer-tier-a).

### 4i. Post-Start Validation

```bash
# 1. Smoke test — exercises ping, login, SSE, a PG round-trip
make test

# 2. Dashboard login — confirms the password secret was wired through
curl -s http://127.0.0.1:8095/api/v1/ping         # expect: {"status":"ok",...}

# 3. Initial config write — proves the manager can write to SQLite (/data)
curl -s -u admin:"$(cat secrets/nautilus_ui_password.secret)" \
     -X POST http://127.0.0.1:8095/api/v1/config/test \
     -H 'Content-Type: application/json' \
     -d '{"k":"deployed_at","v":"'"$(date -Iseconds)"'"}'

# 4. PG reachable from the manager container
docker compose exec manager python -c \
  "import os,psycopg;print(psycopg.connect(open(os.environ['POSTGRES_DSN_FILE']).read().strip()).execute('select 1').fetchone())"

# 5. Log sample — should show 0 ERROR lines
docker compose logs manager | grep -c ERROR    # expect: 0
```

If any step fails, consult `docs/TROUBLESHOOTING.md` — the symptom-to-fix
table is indexed by log line.

---

## 5. Reverse Proxy + TLS

NT-V3 binds to HTTP on 8095. **Always** terminate TLS at a reverse proxy in
production.

**Critical caveat — SSE:** the manager streams micro-P&L at 1 Hz via
Server-Sent Events (`NAUTILUS_UI_UPNL_SSE_HZ=1`, see
`docker-compose.yml:123`). SSE connections will hang forever if the reverse
proxy buffers responses or times out idle connections aggressively. You
**must** disable response buffering and raise `read_timeout`.

### 5a. Caddy (recommended — 5 lines)

Caddy handles Let's Encrypt automatically.

```caddy
# /etc/caddy/Caddyfile
nt-v3.example.com {
    reverse_proxy 127.0.0.1:8095 {
        flush_interval -1        # disable buffering — required for SSE
    }
}
```

Reload: `sudo systemctl reload caddy`. TLS cert is provisioned on first
request. Done.

### 5b. Nginx

```nginx
# /etc/nginx/sites-available/nt-v3.conf
upstream nt_v3_manager {
    server 127.0.0.1:8095;
    keepalive 16;
}

server {
    listen 443 ssl http2;
    server_name nt-v3.example.com;

    ssl_certificate     /etc/letsencrypt/live/nt-v3.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/nt-v3.example.com/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    ssl_ciphers         HIGH:!aNULL:!MD5;

    client_max_body_size 10m;

    # Root — serves both API and static assets
    location / {
        proxy_pass              http://nt_v3_manager;
        proxy_http_version      1.1;
        proxy_set_header        Host              $host;
        proxy_set_header        X-Real-IP         $remote_addr;
        proxy_set_header        X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header        X-Forwarded-Proto $scheme;

        # WebSocket upgrade (manager uses WS for live command channel)
        proxy_set_header        Upgrade    $http_upgrade;
        proxy_set_header        Connection "upgrade";

        # SSE — these three are mandatory. Skip them and connections hang.
        proxy_buffering         off;
        proxy_cache             off;
        proxy_read_timeout      3600s;
    }
}

# HTTP → HTTPS redirect
server {
    listen 80;
    server_name nt-v3.example.com;
    return 301 https://$host$request_uri;
}
```

Reload: `sudo nginx -t && sudo systemctl reload nginx`.

### 5c. Traefik (compose labels)

Drop this override next to `docker-compose.yml` (as
`docker-compose.traefik.yml`) and start with
`docker compose -f docker-compose.yml -f docker-compose.traefik.yml up -d`:

```yaml
services:
  manager:
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.ntv3.rule=Host(`nt-v3.example.com`)"
      - "traefik.http.routers.ntv3.entrypoints=websecure"
      - "traefik.http.routers.ntv3.tls.certresolver=letsencrypt"
      - "traefik.http.services.ntv3.loadbalancer.server.port=8095"
      # SSE/WebSocket — disable response buffering
      - "traefik.http.services.ntv3.loadbalancer.responseforwarding.flushinterval=1ms"

  traefik:
    image: traefik:v3.1
    command:
      - --entrypoints.web.address=:80
      - --entrypoints.websecure.address=:443
      - --providers.docker=true
      - --providers.docker.exposedbydefault=false
      - --certificatesresolvers.letsencrypt.acme.email=ops@example.com
      - --certificatesresolvers.letsencrypt.acme.storage=/letsencrypt/acme.json
      - --certificatesresolvers.letsencrypt.acme.tlschallenge=true
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
      - letsencrypt:/letsencrypt
    networks:
      - nautilus-net

volumes:
  letsencrypt:
```

**Cost of forgetting `proxy_buffering off`:** Dashboard appears to load, but
the live-P&L panel is stuck on "Connecting...". Nginx holds the SSE response
in its 8 KB output buffer until full or until 60 s `proxy_read_timeout`
fires, then closes the connection. The browser auto-reconnects, and you
loop forever. Symptom: constant `/api/v1/upnl/stream` connects in the log.

---

## 6. Secrets Management

### Decision Tree

```
Single-host dev?
  └─ ./secrets/*.secret files (what init-secrets.sh produces)

Single-host prod, one operator?
  └─ ./secrets/*.secret files + strict 600 perms + encrypted backup

Multiple operators OR compliance regime (SOC2, PCI, ISO 27001)?
  ├─ Self-hosted cluster?
  │    └─ HashiCorp Vault (KV v2 engine) + vault-agent sidecar
  ├─ AWS?
  │    └─ AWS Secrets Manager + IAM role for EC2/ECS
  ├─ GCP?
  │    └─ GCP Secret Manager + Workload Identity
  └─ Docker Swarm?
       └─ Swarm secrets (`docker secret create`) — upgrade path from Compose
```

### Compose Override — HashiCorp Vault Example

Vault Agent renders files from templates, then compose mounts them as
secrets. Create `docker-compose.vault.yml`:

```yaml
services:
  vault-agent:
    image: hashicorp/vault:1.15
    restart: unless-stopped
    command: ["agent", "-config=/etc/vault/agent.hcl"]
    volumes:
      - ./vault/agent.hcl:/etc/vault/agent.hcl:ro
      - vault-rendered:/rendered     # templates write here
    environment:
      VAULT_ADDR: https://vault.internal:8200
    networks:
      - nautilus-net

  manager:
    depends_on:
      vault-agent:
        condition: service_started
    secrets:
      - source: pg_dsn
        target: pg_dsn

secrets:
  # Override: point compose at rendered files instead of ./secrets/
  pg_dsn:
    file: /var/lib/nt-v3/vault-rendered/pg_dsn.secret

volumes:
  vault-rendered:
```

Example `vault/agent.hcl` snippet:

```hcl
template {
  source      = "/etc/vault/templates/pg_dsn.tpl"
  destination = "/rendered/pg_dsn.secret"
  perms       = "0600"
}
```

Start with `docker compose -f docker-compose.yml -f docker-compose.vault.yml up -d`.

**Cost of storing secrets in env vars instead of files:** They leak to
`ps auxe`, container inspect, and logs. The manager Dockerfile at
`nui/manager/Dockerfile:47-52` deliberately does not accept a password via
env var precisely to prevent this. Do not "fix" that for convenience.

---

## 7. Database Options

The bundled Postgres (`docker-compose.yml:53-84`) is production-grade and
fine for most deployments. Use an external managed Postgres when:

- You need point-in-time recovery beyond what `pg_dump` cron provides
- You need read replicas / HA failover
- Compliance requires a managed DB with audited access

### Switching to External Postgres

1. Provision the external DB (AWS RDS PG 16, GCP CloudSQL PG 16, or
   self-hosted streaming-replicated cluster).

2. Disable the bundled `postgres` service. Create `docker-compose.external-db.yml`:

   ```yaml
   services:
     postgres:
       deploy:
         replicas: 0         # Compose v2 honors this via --scale=0 too
       profiles: ["disabled"]

     manager:
       depends_on:
         postgres:
           condition: service_started
         # Remove the service_healthy dependency on the bundled PG
   ```

   Start: `docker compose -f docker-compose.yml -f docker-compose.external-db.yml up -d`

3. Rewrite DSN secrets to point at the external host:

   ```bash
   echo -n 'postgresql://nt_trading_ops:PW@rds.example.com:5432/nt_trading' > secrets/pg_dsn.secret
   echo -n 'postgresql://nt_trading_ops:PW@rds.example.com:5432/nt_marketdata' > secrets/pg_marketdata_dsn.secret
   echo -n 'postgresql://nt_trading_ops:PW@rds.example.com:5432/nt_trading' > secrets/trading_ops_dsn.secret
   chmod 600 secrets/*.secret
   ```

4. Apply the 21 init SQL migrations to the external database:

   ```bash
   ./scripts/init-db.sh          # idempotent; reads pg_dsn.secret
   ```

5. Restart the manager: `make restart`.

**Cost of skipping step 4:** Manager boots, healthcheck passes, but the
first API call that touches a table returns `relation "trades" does not
exist`. The 21 migrations under `postgres/init/` (`docker-compose.yml:70`)
are auto-applied **only** on first boot of the bundled PG; an external DB
has no such hook.

---

## 8. Network Topology Diagrams

### 8a. Single-Host Prod (minimal)

```
                        ┌────────────────────────────────────────────┐
                        │                 Linux VM                   │
                        │                                            │
  Internet ──TLS:443──► │  ┌──────────────┐    ┌──────────────────┐  │
                        │  │  reverse     │    │  nt-v3-manager   │  │
                        │  │  proxy       ├───►│  :8095 (http)    │  │
                        │  │  (Caddy)     │    │  read_only: true │  │
                        │  └──────────────┘    │  cap_drop: ALL   │  │
                        │                      └────────┬─────────┘  │
                        │                               │            │
                        │                               │ nautilus-  │
                        │                               │   net      │
                        │                               │            │
                        │                      ┌────────▼─────────┐  │
                        │                      │ nt-v3-postgres   │  │
                        │                      │ :5432 (loopback) │  │
                        │                      │ pgdata volume    │  │
                        │                      └──────────────────┘  │
                        │                                            │
                        │  Volumes: nt-v3-postgres-data              │
                        │           nt-v3-manager-data               │
                        └────────────────────────────────────────────┘
```

Footprint: 1 VM, 2 containers, 2 named volumes, 1 Docker network.

### 8b. Two-Host Split (manager + PG on host A, strategies on host B)

```
             ┌─────────────────────────────┐            ┌─────────────────────────┐
             │          Host A             │            │         Host B          │
             │    (manager + storage)      │            │   (strategy runners)    │
             │                             │            │                         │
  Internet   │  ┌───────────┐  ┌────────┐  │  private   │  ┌──────────────────┐   │
  ──TLS 443─►│  │ reverse   ├─►│manager │◄─┼────VLAN────┼──┤ strategy-S1 (1.2)│   │
             │  │ proxy     │  │ :8095  │  │    :5432   │  ├──────────────────┤   │
             │  └───────────┘  └────┬───┘  │            │  │ strategy-S11     │   │
             │                      │      │            │  ├──────────────────┤   │
             │               ┌──────▼─────┐│            │  │ strategy-AT-V11  │   │
             │               │ postgres   ││            │  └──────────────────┘   │
             │               │ :5432      ││            │                         │
             │               └────────────┘│            │  All three read         │
             │                             │            │  trading_ops_dsn        │
             │  Backup tier (S3/Backblaze) │            │  from shared secret     │
             └─────────────────────────────┘            └─────────────────────────┘
                                    ▲                                  ▲
                                    │                                  │
                                    └──────── Vault (HCP or OSS) ──────┘
                                       renders secrets on each host
```

Private network: use Tailscale / WireGuard / cloud VPC peering. **Never**
expose PG :5432 to the public internet — bind to the private interface only
and allowlist via security group.

### 8c. Cloud VM + Managed PG (EC2 + RDS)

```
            ┌────────────────────── AWS VPC ──────────────────────────────┐
            │                                                             │
            │   ┌──── public subnet ────┐      ┌──── private subnet ───┐  │
            │   │                       │      │                       │  │
  Internet ─┼──►│  ALB (TLS term)       │      │  RDS Postgres 16      │  │
            │   │  HTTPS:443            │      │  Multi-AZ, encrypted  │  │
            │   │                       │      │  automated backups    │  │
            │   │  EC2: nt-v3-manager   ├─5432─►                       │  │
            │   │  (t3.medium, 4 GB)    │      │  SG: allow 5432 from  │  │
            │   │  SG: allow 443 from   │      │      manager SG only  │  │
            │   │      ALB SG only      │      │                       │  │
            │   │                       │      │                       │  │
            │   │  IAM role:            │      │                       │  │
            │   │   secretsmanager:Get  │      │                       │  │
            │   │                       │      │                       │  │
            │   └───────────────────────┘      └───────────────────────┘  │
            │                                                             │
            │   Secrets Manager: nt-v3/pg-dsn, nt-v3/ui-password, ...     │
            │                                                             │
            └─────────────────────────────────────────────────────────────┘
```

EC2 user-data renders `./secrets/` from Secrets Manager at boot. ALB is
configured with idle timeout ≥3600 s for SSE.

---

## 9. Horizontal Scaling + HA

### What scales

| Component   | Stateless? | Scale strategy |
|-------------|------------|----------------|
| Manager     | Yes        | Run N replicas behind a load balancer with **sticky sessions** (SSE requires affinity). Each replica mounts its own `manager_data` for SQLite-backed session state; or shift session state into PG and share nothing. |
| Postgres    | No         | Use managed streaming replication (RDS Multi-AZ, CloudSQL HA) or a self-hosted Patroni cluster. The manager is unaware of the topology — it talks to a single DSN endpoint. |
| Strategies  | Yes        | One process per strategy. Scale by adding more containers on the same or additional hosts. |

### Sample multi-manager compose (behind Nginx with sticky session)

```yaml
services:
  manager:
    deploy:
      replicas: 3
    # Remove the fixed container_name and host-bound port so replicas don't collide
```

Nginx upstream block:

```nginx
upstream nt_v3_manager {
    ip_hash;              # sticky by client IP — required for SSE continuity
    server manager-1:8095;
    server manager-2:8095;
    server manager-3:8095;
}
```

### HA failure modes

- **Manager crash:** `restart: unless-stopped` (`docker-compose.yml:56,92`)
  brings it back in <5 s. Sticky-sessioned SSE clients reconnect
  automatically — that's a <2 s gap in the live P&L panel.
- **PG crash:** with bundled PG, manager returns 500 on trade endpoints
  until PG is back. With managed PG + Multi-AZ, failover is 30–90 s.
- **Host crash:** DNS must repoint within your RTO. Bring up the
  replacement host, `git checkout` the same tag, re-render secrets, run
  `make up`, point DNS. A practiced run takes ~20 minutes.

**Cost of skipping stickiness:** SSE stream hops between managers on
reconnect and every reconnect re-sends the full initial snapshot. UI flickers,
network usage triples. `ip_hash` or cookie-based affinity is mandatory.

---

## 10. Rolling Updates

### Manager-only restart (~8 s downtime)

```bash
make restart
# equivalent to: docker compose -f docker-compose.yml restart manager
```

The healthcheck at `docker-compose.yml:124-129` has a 15 s `start_period`
and 30 s `interval`. Real measured downtime on a warm host: 6–9 s from SIGTERM
to first successful `/api/v1/ping`.

### Blue/green (zero downtime for the user)

1. Bring up a second host (green) pointing at the same PG.
2. Warm it: `./scripts/start.sh && make test`.
3. Flip DNS/load-balancer weight 100 → 0 blue, 0 → 100 green. Sticky sessions
   expire within 30 s.
4. Keep blue running for 10 min as an instant rollback target.
5. `make down` on blue.

### NT Core Upgrade

```bash
make nt-check                        # Check upstream for newer releases
make nt-upgrade NT_VERSION=1.225.0   # Pin a specific version
# or: NT_CORE_UPGRADE_TARGET=1.225.0 in .env, then make nt-upgrade
```

`scripts/upgrade-nautilus-core.sh` (referenced at `Makefile:109`) vendors the
target NT core version into the tree, rebuilds the manager image, and runs
the smoke test. If smoke fails, git-revert the vendored directory and
restart.

**Cost of live-upgrading the vendored NT core without a smoke test:** API
shape changes between NT core minor versions have broken the manager in the
past. The `make test` step after upgrade is non-negotiable.

---

## 11. Monitoring + Observability

### Ships in-box

- **Container healthchecks:** `/api/v1/ping` every 30 s (manager) and
  `pg_isready` every 10 s (postgres). See `docker-compose.yml:74-79` and
  `:124-129`.
- **JSON-formatted container logs:** Docker `json-file` driver with
  `max-size=10m, max-file=3` per container (`docker-compose.yml:80-84, 140-144`).
  Ring buffer: 30 MB per container, then rotate.
- **`make ps` / `make logs` / `make logs-pg`** for operator inspection.

### What you add

**Prometheus scrape targets (recommended):**

```yaml
# prometheus.yml
scrape_configs:
  - job_name: 'nt-v3-manager'
    metrics_path: /metrics            # exposed when NAUTILUS_UI_METRICS_ENABLED=true
    static_configs:
      - targets: ['nt-v3.internal:8095']

  - job_name: 'node-exporter'
    static_configs:
      - targets: ['nt-v3.internal:9100']

  - job_name: 'postgres-exporter'
    static_configs:
      - targets: ['nt-v3.internal:9187']
```

**Grafana dashboards:** community IDs to import as a starting point:

- Node Exporter Full (ID `1860`) — host metrics
- PostgreSQL Database (ID `9628`) — bundled PG health
- Docker Container & Host Metrics (ID `10619`) — cadvisor

Then build an NT-V3 custom dashboard panel set (SSE connection count, active
strategies, trade-ledger insert rate) on top.

**Alerting floor — minimum rules:**

- `up{job="nt-v3-manager"} == 0` for 2 m → page
- `disk_free_percent < 15` → page
- `pg_up == 0` for 1 m → page
- `rate(http_requests_total{status=~"5.."}[5m]) > 0.1` → ticket

---

## 12. Backup + Disaster Recovery

### What to back up

| Artifact                          | Location                              | Tier-A handles | RPO target |
|-----------------------------------|---------------------------------------|----------------|------------|
| `./data/postgres/`                | Host bind-mount (3.1.0+)              | survives `docker volume rm` | n/a |
| `./data/postgres-wal/`            | Host bind-mount, archived WAL segments | RPO ≤ 5 min via PITR | 5 min |
| `./backups/{hourly,daily,weekly}/`| Rolling pg_dump output, host          | RPO ≤ 1 h via dump | 1 h |
| `./secrets/`                      | Host filesystem (encrypted off-site)  | not durable; you ship | On change |
| `.env`                            | Host filesystem                       | not durable; you ship | On change |
| `docker-compose*.yml` + overrides | Version control                       | git              | On commit |

### Tier-A backup pipeline (3.1.0+, default)

`scripts/install-backup-cron.sh` registers three host crontab entries that
invoke `scripts/pg-backup.sh hourly|daily|weekly`. The script auths against
the manager via the dashboard password file → CSRF cookie →
`POST /api/v1/admin/pg/backup`, then moves the dump into the right tier dir
and rotates. The daily run additionally prunes WAL archive segments older
than the oldest daily dump.

```bash
# Manual on-demand:
bash scripts/pg-backup.sh hourly       # → ./backups/hourly/, rotates 24
bash scripts/pg-backup.sh daily        # → ./backups/daily/, rotates 7
bash scripts/pg-backup.sh weekly       # → ./backups/weekly/, rotates 4
```

Verify the cron is healthy after deploy:

```bash
crontab -l | grep nt-v3-pg-backup        # 3 entries expected
tail -50 logs/backups/cron.log           # most recent run output
ls -lh backups/hourly/ | tail -5         # sized dumps present
```

### Tier B (off-site backup — deferred design)

Out of the box Tier A is local-only. For off-site DR, ship `./backups/` and
`./secrets/` (encrypted) to S3/B2/GCS via rclone on cron:

```bash
# Encrypt secrets and ship to S3
TS=$(date -u +%Y%m%dT%H%M%SZ)
tar czf - secrets/ .env | age -r age1...pubkey... \
    > /tmp/secrets_${TS}.tar.gz.age
aws s3 cp /tmp/secrets_${TS}.tar.gz.age s3://your-bucket/nt-v3/secrets/
rm /tmp/secrets_${TS}.tar.gz.age

# Mirror backups (already encrypted dumps are fine via rclone server-side)
rclone sync ./backups/ b2:your-bucket/nt-v3/backups/
```

### Restore procedure (3.1.0+)

Three named paths — use the one matching the failure:

#### Path A — container died, data dir intact

```bash
docker compose up -d postgres        # ~30 s; PG replays WAL
docker compose restart manager
```

#### Path B — data dir lost, restore newest dump (≤1 h loss)

```bash
docker compose down
sudo rm -rf data/postgres/*          # if dir is corrupted
bash scripts/setup-host-dirs.sh      # re-create bind-mount perms
docker compose up -d postgres

LATEST=$(ls -1t backups/hourly/*.dump | head -1)
docker exec -i nt-v3-postgres pg_restore -U nt_trading_ops -d nt_trading \
    --clean --if-exists < "$LATEST"

docker compose up -d
make test
```

#### Path C — point-in-time recovery (≤5 min loss)

Restore an older dump + replay WAL archive up to the target timestamp.
Full procedure in [OPERATIONS.md §4 Path C](sys_docs/OPERATIONS.md#path-c--point-in-time-recovery).

### RPO/RTO assumptions (3.1.0+)

| Scenario              | RPO | RTO |
|-----------------------|-----|-----|
| Manager crash         | 0 (PG durable) | <1 min (`restart: unless-stopped`) |
| PG container crash    | 0 (on-disk WAL) | <1 min, Path A |
| PG named-volume removed | 0 (3.1.0 host bind-mount) | <1 min, Path A |
| Data dir corrupted    | ≤1 h (newest hourly dump) | ~2-5 min, Path B |
| Need specific point-in-time | ≤5 min (`archive_timeout=300`) | ~5 min, Path C |
| Host loss (full DR)   | ≤1 h (Tier A) / ≤24 h (Tier B off-site) | ≤60 min practiced |
| Region loss           | ≤24 h (Tier B off-site) | ≤4 h with cross-region mirror |

**Cost of not practicing the restore:** You discover during the incident
that `pg_restore` needs `--clean --if-exists` against an already-initialized
cluster, and you spend 40 minutes debugging while trading is down. Practice
the restore quarterly.

---

## 13. Security Hardening

### Enabled by default (audit against your deployment)

| Control                     | Where it's set                              |
|-----------------------------|---------------------------------------------|
| Non-root container user     | `nui/manager/Dockerfile:23` (uid 1000 `nautilusui`) |
| Read-only root filesystem   | `docker-compose.yml:135` (`read_only: true`) |
| All Linux caps dropped      | `docker-compose.yml:133-134` (`cap_drop: ALL`) |
| No-new-privileges           | `docker-compose.yml:131-132` |
| Memory limit (manager)      | `docker-compose.yml:139` (`mem_limit: 512m`) |
| Writable tmpfs only         | `docker-compose.yml:136-138` (`/tmp`, `/app/data`) |
| Docker secrets, not env     | `docker-compose.yml:32-48,103-110` |
| Fail-closed password        | `nui/manager/Dockerfile:47-52` (no default) |
| PG loopback-only by default | `docker-compose.yml:71-73` |
| Log rotation                | `docker-compose.yml:80-84,140-144` |

### Additional recommendations

1. **Network policies / firewalling:** deny all egress from the manager
   container except to PG (`5432`), your Telegram webhook (if enabled), and
   your strategy hosts. Use Docker's `--internal` network + an egress
   allowlist proxy.
2. **SELinux / AppArmor:** run Docker with the default AppArmor profile on
   Ubuntu, or `docker-default` SELinux context on RHEL. Verify:
   `docker inspect nt-v3-manager | grep -i apparmor`.
3. **Image scanning:** run Trivy or Grype before each release:
   `trivy image --severity HIGH,CRITICAL nt-v3-manager:v3.0.0`. Gate
   releases on zero HIGH+.
4. **Read-only PG user for read-path:** create a second PG role with
   `SELECT`-only privileges for the manager's read endpoints. Mitigates
   blast radius of an RCE in the manager.
5. **Rotate the UI password every 90 days:** `./scripts/rotate-secrets.sh --only ui_password`
   (if shipped) or manually:

   ```bash
   openssl rand -base64 24 > secrets/nautilus_ui_password.secret
   chmod 600 secrets/nautilus_ui_password.secret
   make restart
   ```
6. **TLS-only admin endpoints:** reverse proxy should enforce `X-Forwarded-Proto: https`;
   reject HTTP at the LB.
7. **Audit logs off-host:** ship `docker compose logs` to a log aggregator
   (Loki, CloudWatch, Elastic). Never rely solely on the local ring buffer.

**Cost of leaving PG on 0.0.0.0:** Your PG password is the only thing
between the internet and the trade ledger. Internet-wide scanners hit 5432
within minutes of an IP going public. Keep the default `127.0.0.1:5432:5432`.

---

## 14. First 24-Hour Checklist

Pages the on-call engineer validates after the first production deploy.

- [ ] 14.1 **Logs clean for 1 hour:** `docker compose logs manager --since 1h | grep -iE 'error|traceback|exception' | wc -l` → must be `0`.
- [ ] 14.2 **Healthcheck stable:** `docker inspect nt-v3-manager --format '{{.State.Health.Status}}'` → `healthy` (sampled over 15 min without flip to `unhealthy`).
- [ ] 14.3 **First strategy registers:** one real strategy connects to `nautilus-net`, appears in `/api/v1/strategies`, and logs at least one heartbeat.
- [ ] 14.4 **No credential leaks:** `docker compose logs | grep -iE 'password|secret|token' | grep -v FILE=` → must be empty (env variables ending `_FILE` are paths, not values — grep for bare strings).
- [ ] 14.5 **Backup job ran:** first nightly `pg_dump` completed, artifact exists in `/srv/backups/`, size is non-zero.
- [ ] 14.6 **Reverse-proxy TLS:** `curl -sI https://nt-v3.example.com | head -1` → `HTTP/2 200`, `ssl_protocols` shows TLS 1.2/1.3 only.
- [ ] 14.7 **SSE works end-to-end:** `curl -N -u admin:PW https://nt-v3.example.com/api/v1/upnl/stream` shows events at ≥1 Hz, no buffering stalls.
- [ ] 14.8 **Preflight still clean:** `./scripts/preflight.sh` exits 0 against the running host.
- [ ] 14.9 **Resource usage within budget:** `docker stats --no-stream` shows manager <256 MB, PG <512 MB on an idle system.
- [ ] 14.10 **Alert rules firing on synthetic failure:** deliberately stop PG (`docker compose stop postgres`), confirm page fires within 2 min, restart PG.
- [ ] 14.11 **On-call rota acknowledged:** at least one person has been paged (even if via test) and confirmed ack.
- [ ] 14.12 **Runbook link tested:** the URL in the pager template resolves to `docs/TROUBLESHOOTING.md` (or your copy of it).
- [ ] 14.13 **Secrets off-host:** `secrets_*.tar.gz.age` exists in S3/B2/GCS; `age -d` tested against the backup key.
- [ ] 14.14 **Smoke test passes at hour 6 and hour 24:** `make test` run twice more in the first day.

**Cost of skipping the 24-hour checklist:** You find out that the SSE stream
is buffered on day 3 when a trader complains their P&L stalls. By then the
first week of trade data is collected. Run every check on day 0.

---

## 15. Adding a new ops service that needs PG access (AUD-025, 2026-05-25)

NT-V3's 4 ops containers (manager, telegram-relay, health-monitor,
binance-data-updater) each have a narrow Docker build context. The
canonical PG DSN resolver at [nui/sdk/dsn.py](../nui/sdk/dsn.py) is
unreachable from those build contexts via `COPY`, so we maintain
byte-identical deployment copies — one per ops container — sync'd from
the canonical via [scripts/sync_dsn_resolver.sh](../scripts/sync_dsn_resolver.sh)
and enforced by [tests/test_dsn_resolver_drift.py](../tests/test_dsn_resolver_drift.py).
A pre-commit hook auto-regenerates the copies on every commit touching
the canonical.

If you add a 5th ops service that needs PG access (e.g. a custom analytics
sidecar, a new poller), follow these **6 steps** in one PR:

### Step 1 — declare the secret + env var in `docker-compose.yml`

```yaml
services:
  my-new-service:
    # ... existing build/image/etc ...
    environment:
      POSTGRES_DSN_FILE: /run/secrets/pg_dsn    # canonical pattern
    secrets:
      - pg_dsn                                  # must already be in top-level secrets:
```

### Step 2 — update the Dockerfile to COPY the resolver

If your service's Dockerfile uses **wildcard COPY** (e.g. `COPY *.py /app/`):
nothing to do — the sync step below will create the file in the build
context and the wildcard picks it up.

If your service's Dockerfile uses **per-file COPY** (e.g. `COPY my_service.py /app/`):
add an explicit line:

```dockerfile
COPY my_service.py /app/
COPY dsn.py        /app/         # ← add this
```

### Step 3 — add your service to `scripts/sync_dsn_resolver.sh`

Edit the `DEPLOY_PATHS=(...)` array:

```bash
DEPLOY_PATHS=(
  "${REPO_ROOT}/nui/manager/dsn.py"
  "${REPO_ROOT}/ops/telegram-relay/dsn.py"
  "${REPO_ROOT}/ops/health-monitor/dsn.py"
  "${REPO_ROOT}/ops/binance-data-updater/scripts/dsn.py"
  "${REPO_ROOT}/ops/my-new-service/dsn.py"      # ← add this
)
```

### Step 4 — run the sync script

```bash
bash scripts/sync_dsn_resolver.sh
# expected output: synced: ops/my-new-service/dsn.py
git add ops/my-new-service/dsn.py
```

### Step 5 — register the service in the 2 CI gates

Edit [tests/test_dsn_resolver_drift.py](../tests/test_dsn_resolver_drift.py):

```python
DEPLOYMENT_COPIES = [
    REPO_ROOT / "nui" / "manager" / "dsn.py",
    REPO_ROOT / "ops" / "telegram-relay" / "dsn.py",
    REPO_ROOT / "ops" / "health-monitor" / "dsn.py",
    REPO_ROOT / "ops" / "binance-data-updater" / "scripts" / "dsn.py",
    REPO_ROOT / "ops" / "my-new-service" / "dsn.py",        # ← add
]
# ... and update the assertion:
def test_deployment_copy_count_is_4():    # rename → test_deployment_copy_count_is_5
    assert len(DEPLOYMENT_COPIES) == 5    # ← update count
```

Edit [tests/test_dsn_provisioning.py](../tests/test_dsn_provisioning.py):

```python
EXPECTED: list[tuple[str, str, str]] = [
    ("manager",              "POSTGRES_DSN_FILE",      "pg_dsn"),
    ("telegram-relay",       "TRADING_OPS_DSN_FILE",   "pg_dsn"),
    ("health-monitor",       "POSTGRES_DSN_FILE",      "pg_dsn"),
    ("binance-data-updater", "PG_MARKETDATA_DSN_FILE", "pg_dsn"),
    ("my-new-service",       "POSTGRES_DSN_FILE",      "pg_dsn"),  # ← add
]
```

### Step 6 — use the resolver in your service code

```python
from dsn import resolve_dsn         # raises DSNUnresolvedError on miss
from dsn import resolve_dsn_or_none  # returns None on miss (graceful-degrade)

# Pick one based on whether your service should hard-fail on no DSN
# or skip the PG path:
dsn = resolve_dsn("trading_ops")
# OR
dsn = resolve_dsn_or_none("trading_ops") or ""
```

### Step 7 — verify before push

```bash
# All 3 DSN-related CI gates must pass
python3 -m pytest tests/test_dsn_resolver.py \
                  tests/test_dsn_resolver_drift.py \
                  tests/test_dsn_provisioning.py -q

# Build + restart your new container
docker compose build my-new-service
docker compose up -d --no-deps my-new-service

# Confirm DSN resolution works inside the container
docker exec nt-v3-my-new-service python3 -c \
    "from dsn import resolve_dsn; print(resolve_dsn('trading_ops')[:30])"
# Expected: postgresql://nt_trading_ops:...
```

### Common mistakes

- **Forgot Step 5** (CI gate registration) → drift test passes locally because
  the new file matches canonical, but provisioning test fails because the
  new service isn't in EXPECTED. CI catches it.
- **Forgot Step 2** (Dockerfile COPY) → dsn.py exists in build context but
  doesn't make it into the image. Container crashes on first `from dsn import`.
  Fix: add the explicit COPY line.
- **Used `from nui.sdk.dsn import resolve_dsn` instead of `from dsn import resolve_dsn`** →
  fails at runtime because `nui/sdk/` is not in the ops container's
  PYTHONPATH. The flat `from dsn import` works because Step 2 puts dsn.py
  at `/app/dsn.py` (or `/app/scripts/dsn.py` for the binance-updater style).
- **Edited the deployment copy directly** (e.g. `ops/my-new-service/dsn.py`)
  → next pre-commit run will overwrite it from the canonical. Always edit
  [nui/sdk/dsn.py](../nui/sdk/dsn.py).

### Adding a 6th DSN kind (future)

If a future PG split requires a new logical kind (e.g. `"reporting"`):
edit only [nui/sdk/dsn.py](../nui/sdk/dsn.py) — add entries to
`_KIND_SECRETS`, `_KIND_ENV_FILES`, `_KIND_ENVS`, and the `Kind` Literal
type. The pre-commit hook regenerates the 4 (or 5) deployment copies.
Add parametrized cases to [tests/test_dsn_resolver.py](../tests/test_dsn_resolver.py).

For troubleshooting DSN failures see [TROUBLESHOOTING.md §17](TROUBLESHOOTING.md#17-dsn-resolution-failures).

---

## Appendix A — Quick Reference

```bash
# First time on a new host
./scripts/bootstrap.sh          # install Docker + deps
git checkout v3.0.0             # pin a version
./scripts/init-secrets.sh       # generate ./secrets/
cp .env.example .env && $EDITOR .env
./scripts/preflight.sh          # verify
./scripts/start.sh              # build + up + wait for health

# Daily operations
make ps                         # running containers
make logs                       # tail manager
make logs-pg                    # tail postgres
make restart                    # rolling manager restart
make test                       # smoke test
make psql                       # interactive PG shell

# Upgrade path
git fetch --tags && git checkout v3.1.0
make build
make restart

# Emergency
make down                       # graceful stop (keeps data)
make nuke                       # DESTRUCTIVE — confirms YES then wipes
```

## Appendix B — File → Behavior Index

| File                                   | Defines                                      |
|----------------------------------------|----------------------------------------------|
| `docker-compose.yml`                   | Production stack: manager + postgres, secrets, hardening |
| `docker-compose.dev.yml`               | Dev stack: manager only, SQLite, hot-reload  |
| `.env.example`                         | Env var schema + defaults                    |
| `scripts/bootstrap.sh`                 | Installs Docker + deps on Linux              |
| `scripts/init-secrets.sh`              | Generates the eight `./secrets/*.secret`     |
| `scripts/preflight.sh`                 | Pre-start sanity check (toolchain, disk, ports, secrets) |
| `scripts/start.sh`                     | Preflight + build + up + health-wait         |
| `scripts/stop.sh`                      | Graceful shutdown (keeps volumes)            |
| `scripts/smoke-test.sh`                | Post-start validation suite                  |
| `scripts/upgrade-nautilus-core.sh`     | Vendored NT core upgrade                     |
| `nui/manager/Dockerfile`               | Manager image: frontend builder + Python runtime |
| `Makefile`                             | All operator shortcuts (`make help`)         |
| `postgres/init/*.sql`                  | 21 init migrations, applied on first PG boot |

---

*Last reviewed against `v3.0.0`. When upgrading NT-V3, re-verify all
`file:line` citations and the `.env.example` column in §4e.*
