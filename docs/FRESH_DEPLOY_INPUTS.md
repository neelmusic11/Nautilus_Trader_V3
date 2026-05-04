# Fresh-deploy inputs — what every new operator must (and may) provide

Single-page reference of every credential, key, and config value a brand-new
NT-V3 operator needs at install time. `./scripts/init-secrets.sh` prompts for
each interactively; this doc is the cheat-sheet for what to gather **before**
running it. Required fields block startup; optional fields gracefully degrade
the affected feature.

---

## 1. Credentials & API keys (stored in `./secrets/*.secret`, mode 0600)

| # | Field | Required? | Where to get it | What breaks if missing |
|---|---|---|---|---|
| **Dashboard** | | | | |
| 1.1 | `nautilus_ui_password` | required | press Enter for **default `admin`** (start.sh nags to change), or paste your own | dashboard login disabled |
| 1.2 | `nautilus_ui_secret` (JWT signing) | required | press Enter for random | sessions invalidated on every restart |
| **Postgres** | | | | |
| 1.3 | `pg_password` | required | press Enter for random | DB won't start |
| 1.4 | `pg_dsn` / `pg_marketdata_dsn` / `trading_ops_dsn` | auto-derived | composed by init-secrets.sh from `pg_password` | platform unable to connect |
| **Telegram alerts (optional)** | | | | |
| 1.5 | `telegram_bot_token` | optional | [@BotFather](https://t.me/BotFather) → `/newbot` | no Telegram alerts; relay logs the events anyway |
| 1.6 | `telegram_chat_id` | optional | message your bot, then `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy the chat id | same as above |
| **Binance demo (paper trading)** | | | | |
| 1.7 | `binance_demo_api_key` | required for demo | https://www.binance.com/en/demo-trading → API Management. **Step-by-step including Ed25519 keypair generation: [BINANCE_API_SETUP.md](BINANCE_API_SETUP.md)** | demo strategies can't trade |
| 1.8 | `binance_demo_api_secret` | required for demo | same — **HMAC string OR Ed25519 PEM private key** (auto-detected) | same |
| **Binance live (real funds, optional)** | | | | |
| 1.9 | `binance_live_api_key` | optional | https://www.binance.com/en/my/settings/api-management. Same Ed25519/HMAC choice as demo | live strategies can't trade — leave blank to stay demo-only |
| 1.10 | `binance_live_api_secret` | optional | same | same |
| **Market-data API keys (optional)** | | | | |
| 1.11 | `cmc_api_key` | optional | https://coinmarketcap.com/api/ → free tier | binance-data-updater skips daily market-cap snapshots |
| 1.12 | `cg_api_key` | optional | https://www.coingecko.com/en/api | fallback market caps disabled — daily snapshot fetch silently no-ops if both 1.11 + 1.12 blank |

> Telegram is **only** for alerts and operator commands. Strategies trade fine without it.
> CMC + CG are only for daily market-cap rows in PG; nothing else uses them.
> Binance demo keys are required to trade in paper mode (which is the default `BINANCE_MODE=demo`).

> **About the default `admin` password (1.1):** `init-secrets.sh` writes
> `admin` when the operator presses Enter so the very first dashboard login
> is friction-free. `start.sh` then refuses to leave it in place silently —
> on every run it detects `admin` in the secret file and **prompts**
> ("Change password now? [Y/n]"), restarting the manager once the operator
> sets a real one. The nag re-fires on every start until a non-default
> value is in the file. In a non-interactive shell (CI / ansible / nohup),
> start.sh prints the one-line replacement command instead of prompting.

---

## 2. Environment variables (stored in `./.env`, copied from `.env.example`)

| # | Variable | Default | Required? | Purpose |
|---|---|---|---|---|
| **Mandatory operator decisions** | | | | |
| 2.1 | `STRATEGIES_DIR` | empty | required for any strategy | absolute host path to your strategy-code repo (mounted read-only into every strategy container) |
| **Mode switch** | | | | |
| 2.2 | `BINANCE_MODE` | `demo` | optional | `demo` paper or `live` real-funds. Strategy overlays read this to pick which key pair to mount |
| **Networking** | | | | |
| 2.3 | `NT_V3_MANAGER_HOST_BIND` | `0.0.0.0` | optional | manager listen interface (`127.0.0.1` for reverse-proxy-in-front) |
| 2.4 | `NT_V3_MANAGER_PORT` | `8095` | optional | manager host port — change if 8095 is taken |
| 2.5 | `NT_V3_DEV_PORT` | `8096` | optional | dev-compose port (avoid prod conflict on the same host) |
| 2.6 | `NT_V3_POSTGRES_HOST_BIND` | `127.0.0.1` | optional | PG bind (`0.0.0.0` for LAN psql access) |
| 2.7 | `NT_V3_POSTGRES_PORT` | `5433` | optional | PG host port |
| **Logging / upgrades** | | | | |
| 2.8 | `LOG_LEVEL` | `INFO` | optional | manager log verbosity |
| 2.9 | `NT_CORE_UPGRADE_TARGET` | empty | optional | pin a NautilusTrader version for `scripts/upgrade-nautilus-core.sh` |
| **Backups (durability tier)** | | | | |
| 2.10 | `NT_V3_BACKUP_DIR` | `./backups` | optional | where `pg-backup.sh` writes |
| 2.11 | `NT_V3_BACKUP_RETAIN` | `7` | optional | daily backup retention count (hourly is hardcoded 24, weekly 4) |
| **Production (GHCR pull)** | | | | |
| 2.12 | `GHCR_OWNER` | empty | required for `docker-compose.prod.yml` | GitHub org/user that hosts the published images. Skip this if building from source |
| 2.13 | `NT_V3_VERSION` | `stable` | optional | image tag to pull (`v3.1.0`, `stable`, `develop`) — only used with prod override |
| 2.14 | `NT_V3_RUNNER_IMAGE` | `nt-v3-nautilus-runner:latest` | optional | canonical strategy runner image. Set to `ghcr.io/<owner>/nt-v3-nautilus-runner:<tag>` for GHCR deployments |

---

## 3. Strategy plugins (stored in `./strategies.d/*.yml`)

NT-V3 ships with **zero** strategies. The operator drops Docker Compose
overlays into `strategies.d/` to plug their own strategies in. See
[../strategies.d/README.md](../strategies.d/README.md) for the contract +
template.

Per strategy you need:
- A unique `strategy_id` (stable across restarts; goes into PG `strategies` table)
- A YAML config file inside `${STRATEGIES_DIR}` (relative to the mount root)
- An overlay `strategies.d/<name>.yml` declaring container name, command,
  resource limits, etc.

Operators with a populated `STRATEGIES_DIR` and at least one overlay file see
their strategy show up in the dashboard within one heartbeat poll.

---

## 4. Host filesystem prerequisites (handled by `scripts/setup-host-dirs.sh`)

The following directories are created automatically with the right ownership
+ permissions on first `setup-host-dirs.sh` run; an operator on a multi-user
host who needs to override paths should set them in `.env` before that step.

| Path | Owner / mode | Purpose |
|---|---|---|
| `./data/postgres/` | uid 70 (postgres), 700 | PG data dir (host bind-mount; survives `docker volume rm`) |
| `./data/postgres-wal/` | uid 70, 700 | WAL archive for point-in-time recovery |
| `./backups/` (`hourly/`, `daily/`, `weekly/`) | operator, 755 | rolling pg_dump tiered backups |
| `./logs/` (per-service subdirs) | operator, 755 | bind-mounted container logs |
| `./relay_state/` | operator, 700 | telegram-relay's persistent chat_id |

---

## 5. The mandatory minimum to start trading on demo

A brand-new operator with NO existing infra needs **only**:

1. **Binance demo API key + secret** (1.7 + 1.8) — log in to Binance.com → enable Demo Trading → create API key. Full walkthrough including Ed25519 keypair generation: [BINANCE_API_SETUP.md](BINANCE_API_SETUP.md).
2. **`STRATEGIES_DIR`** (2.1) — path to a clone of any strategy repo with at least one strategy
3. At least one **`strategies.d/<name>.yml`** overlay pointing at a strategy in that repo

Everything else is either auto-generated (passwords, JWT secret, PG creds,
DSNs) or has working defaults (ports, logging, modes). Telegram, CMC, CG,
Binance live, and GHCR_OWNER can be left blank and added later as needs
expand.

---

## 6. Adding new fields later (post-init)

`init-secrets.sh` is idempotent — re-running it never overwrites existing
secrets. To populate a previously-skipped field:

```bash
# Option A: rerun init-secrets.sh, only blank slots prompt
./scripts/init-secrets.sh

# Option B: write the file directly
echo "your-key-value" > secrets/cmc_api_key.secret
chmod 600 secrets/cmc_api_key.secret

# Option C: regenerate by deleting first, then prompting fresh
rm secrets/cmc_api_key.secret
./scripts/init-secrets.sh
```

For env vars, edit `./.env` directly — values take effect on next
`docker compose up -d` (no rebuild needed for env-only changes; rebuild
required if you changed anything inside an image's `Dockerfile`).
