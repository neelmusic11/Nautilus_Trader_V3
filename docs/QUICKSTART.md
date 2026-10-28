# NT-V3 Quickstart — 0 to running in 10 minutes

> **Current version:** `[3.1.17]` (audit-hardened, shipped 2026-05-08). See [CHANGELOG.md](../CHANGELOG.md) for the full release history.
>
> **Target:** you have a fresh Ubuntu/Debian/Fedora machine (or macOS 13+, or Windows 10/11 with WSL2), a password, and 10 minutes. At the end: a running NT-V3 dashboard on `http://localhost:8095` with **durability hardening installed by default** (host bind-mount, WAL archiving via pgBackRest, hourly/daily/weekly rolling backups, hot-tier-trim retention enforcement, cold-tier CSV+zstd archive, and the WS-3 Option E observability layer — Redis MsgBus + CDC translator).
>
> **Fast path:** for a typical end-user deploy on a fresh VPS or workstation, run `./scripts/install-from-release.sh` after Step 4 — it downloads the pre-built `nautilus_trader-*.whl` from the latest GitHub Release, verifies its SHA-256, and brings up the stack with `NT_CORE_BUILD_MODE=release-wheel`. **No Rust toolchain or Cython compile required.** Steps 5 + 6 below remain valid for the developer-mode `local` build path.

---

## Step 1 — Clone the repo (30 s)

```bash
git clone https://github.com/neelmusic11/Nautilus_Trader_V3.git NT-V3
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

## Step 4 — Generate secrets + configure inputs (5–10 min, one-time)

```bash
./scripts/init-secrets.sh
```

The script asks **14 questions** in this exact order. Press Enter to accept the
default for any prompt. Every value lands either in `./secrets/<name>.secret`
(mode 0600) or `./.env`. The table below is the canonical reference for every
input — what's required, what's optional, and where to get each value.

| # | Prompt | Required? | Default | Where to get it / write file |
|---|---|---|---|---|
| 1 | Dashboard password | **required** | `admin` (Enter) | accept the default `admin` for fast first-login, or set your own. **`./scripts/start.sh` will prompt you to change `admin` before the stack is exposed** — the nag re-fires on every start until you pick something else. |
| 2 | JWT signing secret | **required** | random hex (Enter) | accept random — invalidates active sessions when regenerated |
| 3 | Postgres password | **required** | random hex (Enter) | accept random — DSNs (pg_dsn, pg_marketdata_dsn, trading_ops_dsn) are auto-built from it |
| 4 | Telegram bot token | optional | blank | create a bot via [@BotFather](https://t.me/BotFather) → `/newbot` → paste the token |
| 5 | Telegram chat ID | optional | blank | message your bot once, then `https://api.telegram.org/bot<TOKEN>/getUpdates` → copy the `"id"` from the first `chat` object |
| 6 | Binance **demo** API key | **required to trade demo** | blank | Binance.com → Demo Trading → API Management → Create API. **Full walkthrough including Ed25519 keypair generation: [BINANCE_API_SETUP.md](BINANCE_API_SETUP.md)** |
| 7 | Binance **demo** API secret | **required to trade demo** | blank | (same as #6 — HMAC string OR Ed25519 PEM private key, auto-detected at runtime) |
| 8 | Binance **live** API key | optional | blank | https://www.binance.com/en/my/settings/api-management — **only set if `BINANCE_MODE=live`** |
| 9 | Binance **live** API secret | optional | blank | (same as #8) |
| 10 | CoinMarketCap API key | optional | blank | https://coinmarketcap.com/api/ → free Basic tier — only used by the data-updater for daily market-cap snapshots |
| 11 | CoinGecko API key | optional | blank | https://www.coingecko.com/en/api → free demo tier — fallback for #10 |
| 12 | (auto) `.env` created | — | copied from `.env.example` | edit later if you need to change ports, log level, or `BINANCE_MODE` |
| 13 | Risk calendar timezone | **required** | detected server IANA timezone | confirm or enter an IANA name such as `UTC` or `Asia/Dubai`; persisted as `RISK_TIMEZONE` in `.env` |
| 14 | `STRATEGIES_DIR` host path | **required for any strategy to start** | blank | absolute path to the directory holding YOUR strategy code (read-only mounted into every strategy container at `/app/strategies`) |

`NTV3_ACCOUNT_NAMESPACE` is also required before a capacity-aware runner can
start, but the current 14-question setup script does not prompt for it yet. Edit
the generated `.env` and assign a stable, non-secret deployment label such as
`demo-primary`. It must match `^[a-z0-9][a-z0-9_-]{2,63}$`; blank and the
literal `default` are invalid. Use the same value for every runner sharing one
Binance credential set and environment, and different values for separate
credential sets. Never use an API key, account number, secret, container name,
or strategy ID.

Capacity ownership derives, rather than accepts, its pool key:

```text
binance:<demo|live>:<namespace>:<usdt_futures|spot>
```

For example, Demo Futures runners using `demo-primary` share
`binance:demo:demo-primary:usdt_futures`; Spot is a separate
`binance:demo:demo-primary:spot` pool. Phase 1 adds the durable schema contract
but does not activate it on the fleet. Later runner overlays map the canonical
namespace into each process; until then, an accounting process that still reads
`ACCOUNTING_ACCOUNT_NAMESPACE` must receive the same label, not an independent
ownership identity.

For an existing install, adopt the already configured identity: copy the exact
current `ACCOUNTING_ACCOUNT_NAMESPACE` value to `NTV3_ACCOUNT_NAMESPACE`. Do
not invent or rotate a label during adoption. `ACCOUNTING_POOL_KEY` is a legacy
accounting identifier, not the derived capacity pool key; leave it unchanged
until a separately approved accounting migration explicitly replaces it.

> **Multi-line PEM keys** (Ed25519): if your Binance API key is a multi-line
> PEM file rather than a single-line HMAC string, press Enter at the prompt to
> skip, then write the file directly:
> ```bash
> cat ~/Downloads/binance_demo_key.pem > secrets/binance_demo_api_key.secret
> chmod 600 secrets/binance_demo_api_key.secret
> ```

> **Idempotent**: existing files are kept as-is. Re-run `./scripts/init-secrets.sh`
> any time to fill in slots you skipped — already-set fields are skipped silently.
> To regenerate one slot: `rm secrets/<name>.secret && ./scripts/init-secrets.sh`.

After the script completes, you'll see a summary listing every secret file with `set` or `(empty — opt-out)`.

### Verify what you provided

```bash
# Required — non-empty:
ls -lh secrets/nautilus_ui_password.secret \
       secrets/nautilus_ui_secret.secret \
       secrets/pg_password.secret \
       secrets/pg_dsn.secret \
       secrets/binance_demo_api_key.secret \
       secrets/binance_demo_api_secret.secret

# Required env other than the namespace:
grep -E '^(STRATEGIES_DIR|BINANCE_MODE|NT_V3_MANAGER_PORT|RISK_TIMEZONE)=' .env

# Validate the non-secret namespace value without printing it:
NTV3_ACCOUNT_NAMESPACE_VALUE=$(
  sed -n 's/^NTV3_ACCOUNT_NAMESPACE=//p' .env | tail -n 1
)
case "$NTV3_ACCOUNT_NAMESPACE_VALUE" in
  ""|default) echo "invalid NTV3_ACCOUNT_NAMESPACE" >&2; exit 1 ;;
esac
printf '%s\n' "$NTV3_ACCOUNT_NAMESPACE_VALUE" \
  | grep -Eq '^[a-z0-9][a-z0-9_-]{2,63}$' \
  || { echo "invalid NTV3_ACCOUNT_NAMESPACE" >&2; exit 1; }
unset NTV3_ACCOUNT_NAMESPACE_VALUE
```

### Existing-install timezone migration

`RISK_TIMEZONE` defines the deployment-local risk day. It must be an IANA name;
an abbreviation such as `GST`, `EST`, or `PST` is invalid. Existing installs
should re-run `./scripts/init-secrets.sh`, confirm the intended zone, then run
`./scripts/preflight.sh`. Settings are immutable after process start, so loading
the new environment requires a separately reviewed restart.

The first accounting coordinator initialization protects the chosen zone in
`accounting.risk_timezone`. If `.env` later differs from protected metadata,
startup reports an **environment mismatch** and keeps the persisted calendar;
it never changes a risk day implicitly. Migrating an already persisted calendar
requires an authenticated recovery administrator to update the protected value
through `PUT /api/v1/accounting/risk-timezone`. Existing epoch timezones remain
immutable, so applying the new zone to accounting requires a new explicit reset
with separate authorization while the pool is flat and orderless. Do not edit
the metadata row or epoch directly. See the
[accounting reset runbook](sys_docs/runbooks/accounting-reset.md).

### Mandatory minimum to start trading on demo

The base strategy requirement is a valid absolute `STRATEGIES_DIR` from **#14**.
In addition, the capacity-aware runner rollout requires **#6 + #7 + #13 + a
valid `NTV3_ACCOUNT_NAMESPACE`** before the first Demo paper order. Telegram,
CMC, CG, and Binance live can stay blank and be added later by re-running
`init-secrets.sh` or writing the file directly.

## Step 4.5 — Add and deploy your strategies (5–15 min per strategy)

NT-V3 ships with **zero strategies** — operator-supplied plugins live in
`./strategies.d/*.yml`. Without an overlay the platform comes up but no
strategy trades. Skip this step if you want platform-only first; you can
add strategies later and re-run `./scripts/start.sh` — overlays are
auto-discovered.

The full reference (BYOS contract, lifecycle commands, debugging) is in
[STRATEGY_DEPLOYMENT.md](STRATEGY_DEPLOYMENT.md). What follows is the
minimum to ship a first strategy.

### 4.5a — Where strategy code physically lives

NT-V3 does not contain strategy code. Operators put their NautilusTrader
strategy modules in **a directory of their choice** on the host, then point
the platform at it via `STRATEGIES_DIR` in `.env` (set in step 4 question
13). That directory is mounted **read-only** into every strategy container
at `/app/strategies`.

Required layout inside `${STRATEGIES_DIR}/`:

```
${STRATEGIES_DIR}/
├── run.py                          ← universal runner (one file, shared by every strategy)
├── _binance_error_classifier.py    ← shared helper (REQUIRED — every strategy that handles OrderDenied imports it)
├── pg_marketdata.py                ← shared helper (REQUIRED — read PG candles)
├── shared/                         ← shared mixins, gates, recovery (per-strategy directories import these)
│   ├── __init__.py
│   ├── nui_bridge_actor.py
│   └── …
└── <YourStrategy>/                 ← one directory per strategy
    ├── YourStrategy_NT.py          ← Strategy + StrategyConfig classes
    └── your_strategy_config.yaml   ← runner config (see 4.5c)
```

You can clone an existing strategy repo (e.g. the `Nautilus_Strategies`
repo if you have one), or write your own. The minimum your strategy
module needs to expose:

- A class extending `nautilus_trader.trading.strategy.Strategy`
- A class extending `nautilus_trader.config.StrategyConfig`
- An `OrderDenied` handler that calls `notify_rejection` from
  `strategies._binance_error_classifier` (or NT will terminate the
  container on any RiskEngine deny — see `TROUBLESHOOTING.md` §X)

A minimal working example:
[../examples/minimal_strategy.py](../examples/minimal_strategy.py).

### 4.5b — The universal runner (`run.py`)

Every strategy container runs the same entry point:

```bash
python /app/strategies/run.py --config <path-to-yaml> --<mode>
```

Modes:

| Flag | Trading | Data source | Use for |
|---|---|---|---|
| `--dry-run` | none — zero orders | Binance live websocket | Sanity check on fresh deploy, no API key needed |
| `--demo` | demo (paper) | demo-api.binance.com / demo-fapi.binance.com | Default — gated by `BINANCE_MODE=demo` |
| `--live` | **REAL FUNDS** | api.binance.com / fapi.binance.com | Production — gated by `BINANCE_MODE=live` |
| `--testnet` | legacy testnet | testnet.binance.vision / testnet.binancefuture.com | Legacy sandbox — prefer `--demo` for new deploys |

The mode flag in the overlay's `command:` should generally be omitted —
let `BINANCE_MODE` in `.env` drive it via the secret-source switch (see
4.5d).

### 4.5c — Strategy config YAML structure

The runner reads three top-level fields plus a free-form `strategy:` block.
Place this file alongside your strategy `.py`:

```yaml
# ${STRATEGIES_DIR}/<YourStrategy>/your_strategy_config.yaml

# Required runner fields
strategy_path: "<YourStrategy>.YourStrategy_NT:YourStrategyNT"
config_path:   "<YourStrategy>.YourStrategy_NT:YourStrategyNTConfig"
account:       futures            # or 'spot' or 'dual'

# NUI registration — used to register/identify the strategy in the V3 dashboard
nui:
  strategy_id:  "your_strategy_id"
  display_name: "Your Strategy (display)"
  version:      "1.0"

# Strategy-specific params (whatever your StrategyConfig accepts)
strategy:
  symbols:    ["BTCUSDT", "ETHUSDT"]
  timeframe:  "1h"
  max_long_trades: 5
  # … your params
```

`strategy_path` and `config_path` are Python `Module:Class` paths resolved
relative to `/app/strategies` inside the container. So
`"S11.S11_ns4dca_Binance.Newstrategy4dcaCTL_NT:Newstrategy4dcaCTL_NTStrategy"`
loads the class from
`${STRATEGIES_DIR}/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py`.

### 4.5d — Wire it as a strategies.d/ overlay

Create one Compose overlay file per strategy you want running. **The file
name (minus `.yml`) is the operator-visible strategy alias**; it does not
have to match `nui.strategy_id` but they're easier to track if they
correspond.

```bash
$EDITOR strategies.d/your_strategy.yml
```

```yaml
# strategies.d/your_strategy.yml
services:
  your-strategy:                      # service name — appears as the container name
    image: ${NT_V3_RUNNER_IMAGE:-nt-v3-nautilus-runner:latest}
    container_name: nt-v3-your-strategy
    restart: unless-stopped
    networks: [nautilus-net, strategy-net]
    depends_on:
      postgres:
        condition: service_healthy
    command: >-
      python /app/strategies/run.py
      --config /app/strategies/<YourStrategy>/your_strategy_config.yaml
      --demo                          # or omit and let env drive it
    volumes:
      - ${STRATEGIES_DIR}:/app/strategies:ro     # YOUR strategy code (read-only)
      - ./nui/sdk:/app/sdk:ro                    # platform SDK (read-only)
      - ./logs/your_strategy:/app/logs:rw        # writable log dir (created by setup-host-dirs.sh)
    tmpfs:
      - /tmp:size=64m
      - /app/nui_db:size=16m
    environment:
      PYTHONPATH:              /app
      PYTHONUNBUFFERED:        "1"
      NAUTILUS_UI_STRATEGY_ID: your_strategy_id   # MUST match nui.strategy_id in the YAML
      STRATEGY_MODE:           ${BINANCE_MODE:-demo}
      POSTGRES_DSN_FILE:       /run/secrets/pg_dsn
      TRADING_OPS_DSN_FILE:    /run/secrets/trading_ops_dsn
    secrets:
      - source: binance_${BINANCE_MODE:-demo}_api_key
        target: binance_api_key                  # strategy reads from /run/secrets/binance_api_key
      - source: binance_${BINANCE_MODE:-demo}_api_secret
        target: binance_api_secret
      - pg_dsn
      - trading_ops_dsn
      - telegram_bot_token
    labels:
      nautilus.monitor:     "true"               # health-monitor + watchdog auto-discover
      nautilus.strategy_id: "your_strategy_id"
      nautilus.venue:       "BINANCE"
    deploy:
      resources:
        limits: { cpus: "1.5", memory: 2048M }
    security_opt: [no-new-privileges:true]
    cap_drop: [ALL]
    read_only: true
    healthcheck:
      test: ["CMD-SHELL", "python3 -c \"import time,pathlib; f=pathlib.Path('/tmp/your_strategy_health'); assert f.exists() and (time.time()-float(f.read_text().strip()))<7200\""]
      interval: 15m
      start_period: 15m
      timeout: 10s
      retries: 3
    logging:
      driver: "json-file"
      options: { max-size: "20m", max-file: "5" }
```

The full annotated template — including how to wire kill switch, position
lock recovery, telegram alert tags, etc. — is in
[../strategies.d/README.md](../strategies.d/README.md).

### 4.5e — Demo vs live (production) trading

Switch globally via `.env`:

```bash
# in .env
BINANCE_MODE=demo            # paper trading (Binance Demo keys mounted)
# or
BINANCE_MODE=live            # REAL FUNDS (live keys mounted)
```

Demo is paper **execution**, not the runner's no-order dry-run mode. The
runner's required CLI mode flag is authoritative: `--demo` connects to Binance
Demo and submits paper orders so rejection, fill, position, and reconciliation
paths are exercised. A Demo strategy YAML must agree with that selected mode:

```yaml
strategy:
  dry_run: false
```

The distinct `--dry-run` CLI mode submits no venue orders. The strategy field
does not select the venue mode; setting `strategy.dry_run: true` for a
`--demo` rollout contradicts the Demo contract and would bypass behavior that
the rollout is meant to verify.

Every strategy overlay's `secrets:` block uses
`binance_${BINANCE_MODE:-demo}_api_key` so all strategies switch atomically
on next `./scripts/start.sh`. **No per-strategy edit needed.**

For partial rollouts (e.g. test one strategy live while keeping others on
demo), hard-code the secret source in that strategy's overlay:

```yaml
secrets:
  - source: binance_live_api_key       # explicit, ignores BINANCE_MODE
    target: binance_api_key
  - source: binance_live_api_secret
    target: binance_api_secret
```

> **Production safety**: leave `BINANCE_MODE=demo` until you have validated
> the strategy on testnet for at least 1 week. The default
> `${BINANCE_MODE:-demo}` ensures a misconfigured deploy never accidentally
> places live trades.

### 4.5f — Capacity ownership identity

Treat `NTV3_ACCOUNT_NAMESPACE` as immutable once capacity claims exist. It may
not change while any claim in that ownership domain is not `RELEASED`; a
restart or `.env` edit does not transfer ownership. Cross-strategy ownership
transfer is maintenance-only: pause new entries for the account fleet, prove
the instrument flat with no open orders, stop both the old and candidate owner
processes, and retain the claim. Phase 1 provides no executable release,
reassignment, or namespace-transfer command. Keep the affected entries paused
until Fleet Capacity Phase 6 supplies audited repair tooling and a reviewed
runbook; do not directly edit the claim table or restart a candidate owner
under a new namespace. See
[Operator Guide §4.1](OPERATOR_GUIDE.md#41-durable-capacity-ownership).

### 4.5g — Multiple strategies

One overlay file per strategy. They run independently — no orchestration
between them.

```bash
ls strategies.d/
# README.md
# strategy_a.yml
# strategy_b.yml
# strategy_c.yml
```

`./scripts/start.sh` includes them all automatically. Each gets its own
container, its own log dir, and its own row in the `strategies` PG table.

### 4.5h — Verify the strategy is alive after Step 6

After the platform comes up, your strategy should:

1. Appear in `docker compose ps`:
   ```bash
   docker ps --filter "label=nautilus.strategy_id=your_strategy_id"
   ```
2. Register in PG within ~30 s of boot:
   ```bash
   docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
     "SELECT id, status, last_heartbeat FROM strategies WHERE id='your_strategy_id';"
   ```
3. Show in the dashboard UI at `http://localhost:8095` (Strategies tab).
4. Stream logs: `docker logs -f nt-v3-your-strategy`.

If any of these fail, the recovery path + symptom→fix table is in
[STRATEGY_DEPLOYMENT.md](STRATEGY_DEPLOYMENT.md#troubleshooting) and
[TROUBLESHOOTING.md](TROUBLESHOOTING.md).

### 4.5i — Updating strategy code in production

`${STRATEGIES_DIR}` is bind-mounted **read-only** but **live** — Python
import order means a code change requires only a container restart, no
image rebuild:

```bash
# Edit strategy code in ${STRATEGIES_DIR}/...
docker compose -f docker-compose.yml -f strategies.d/your_strategy.yml \
  restart your-strategy
```

For YAML config changes, same restart picks them up. To roll back to the
prior code: `git checkout` in `${STRATEGIES_DIR}` (it's the operator's
own repo) + restart.

## Step 5 — Bootstrap host bind-mount dirs (10 s, one-time)

```bash
bash scripts/setup-host-dirs.sh
```

This creates the runtime directories that the stack mounts in:

| Dir | Purpose | Owner |
|-----|---------|-------|
| `./data/postgres/` | PG cluster data — survives `docker volume rm` | UID 70 (postgres image) |
| `./data/postgres-wal/` | WAL archive for point-in-time recovery | UID 70 |
| `./backups/{hourly,daily,weekly}/` | Rolling pg_dump output | UID 1000 (manager image) |
| `./relay_state/` | Telegram-relay's persisted chat-id | UID 1000 |
| `./logs/<strategy>/` | Per-strategy log files | UID 1000 |

The script is idempotent — safe to re-run if anything's missing or perms drifted.

## Step 6 — Start the stack (3-10 min first time, 10 s after)

### Recommended: pre-built wheel (no Rust compile)

```bash
gh auth login                          # one-time — release assets are private
./scripts/install-from-release.sh
```
This is the fast path for end users on fresh machines. The script:
1. Resolves a GitHub auth token (in order: `gh auth token`, `$GH_TOKEN`, `$GITHUB_TOKEN`).
2. Resolves the latest release tag from `github.com/neelmusic11/Nautilus_Trader_V3` (or honours `TAG=vX.Y.Z`).
3. Downloads `nautilus_trader-*-manylinux_2_36_<arch>.whl` (~115 MB) into `runner/wheelhouse/<arch>/` via the authenticated GitHub asset endpoint.
4. Verifies the wheel against the release's `SHA256SUMS.txt`.
5. Sets `NT_CORE_BUILD_MODE=release-wheel` and runs `./scripts/start.sh`.

Total cost: ~30-60 s wheel download + ~3-5 min image builds (no Rust/Cython compile). Re-running the script no-ops the download if the wheel is already on disk and its SHA still matches.

**On a fresh VPS without `gh` CLI**:
```bash
export GH_TOKEN=ghp_xxxx               # GitHub PAT with `repo:read` scope
./scripts/install-from-release.sh
```

### Native Windows wheel download (no Rust compile)

For native Windows Python environments, use the PowerShell helper to fetch the
`win_amd64` wheel from the same GitHub Release assets and verify it before
install:

```powershell
gh auth login                          # one-time — release assets are private
.\scripts\install-wheel-from-release.ps1 -Install
```

On a fresh Windows machine without `gh`:

```powershell
$env:GH_TOKEN = "ghp_xxxx"             # GitHub PAT with repo:read scope
.\scripts\install-wheel-from-release.ps1 -Install
```

### Alternative: build from vendored source (developer path)

```bash
./scripts/start.sh
```
Direct call uses `NT_CORE_BUILD_MODE=local` by default and compiles `nautilus_core/` from the vendored Rust source on the host. First time builds:
- `node:20-alpine` (~50 MB pull) — compiles V3 frontend JSX → JS
- `python:3.12-slim` (~120 MB pull) — installs manager deps
- local `nautilus_core/` source install — builds the strategy runner against the vendored NT core (~5-10 min Rust compile, cached afterwards)
- `postgres:16-alpine` (~230 MB pull) — runs 32 init SQL migrations
- **Total**: ~400 MB pull + ~5-10 min of compile on a modern machine

Use this when you're iterating on `nautilus_core/` patches.

> **GHCR-pulled images** (skip every local build): once a release tag exists and the GHCR packages are public/authed:
> ```
> export GHCR_OWNER=neelmusic11
> export NT_V3_VERSION=v3.1.17
> docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
> docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
> ```
> See [DISTRIBUTION_MODEL.md](sys_docs/DISTRIBUTION_MODEL.md) for the four deployment paths
> (end user / developer / maintainer / GHCR operator) and [RELEASE_PROCESS.md](sys_docs/RELEASE_PROCESS.md) for
> the maintainer's tag-and-publish flow.

> **Critical checkpoint:** trusted NT core runtimes are the local NT core build
> (`local`) and `release-wheel`. If you force `NT_CORE_BUILD_MODE=vendor`, the
> platform disables managed reduce and execution reconciliation at runtime. Do
> not use vendor mode for live/demo strategies that need operator reductions or
> reconciliation healing. If a user deploys from a pre-built vendor image instead
> of a trusted runtime, they must keep reduce/reconciliation workflows switched
> off.

When complete:
```
✓ Manager healthy after 8s

⚠  Dashboard password is still the default 'admin'.
   Anyone who can reach http://localhost:8095 can log in.
   Change it now (recommended) or skip with N (NOT for production).
Change password now? [Y/n]:
```

Press **Y** (default), then enter a new password twice. Manager restarts
automatically and reloads it. After that:

```
NT-V3 is up.
  Dashboard:  http://localhost:8095
  Login:      password from secrets/nautilus_ui_password.secret
```

If you skipped (N), you'll see:
```
  Login:      admin  (default — change with ./scripts/start.sh next time)
```
The prompt re-fires every time you run `./scripts/start.sh` until you pick a
real password. **Do not leave `admin` in place for any deploy reachable by
anyone but yourself on a private machine.**

> **Non-interactive shell (CI / ansible / `nohup`)?** start.sh skips the
> prompt and prints a one-liner you can run instead:
> `echo 'NEWPASS' > secrets/nautilus_ui_password.secret && chmod 600 secrets/nautilus_ui_password.secret && docker compose restart manager`

## Step 6.5 — Initial historical marketdata seed (automatic on fresh deploy, 30-90 min)

On a brand-new deployment the marketdata tables are empty, but every strategy in this stack relies on lookback windows ranging from 30 days (5m intraday signals) to 200+ days (BTC SMA200 / ATR rank). The data-updater container detects this on first boot and runs `initial_historical_backfill.py` **before** entering its hourly loop, so the regular cron never sees an empty PG.

**What happens automatically when the stack first comes up:**

| Target | Default window | Rows |
|---|---|---|
| 1d futures candles (BTC regime + ATR rank) | 730 days | ~400k |
| 6h futures candles | 730 days | ~1.6M |
| 8h funding rates | 730 days | ~1.2M |
| 1h futures candles | 730 days | ~9M |
| 5m spot candles | **90 days** (tighter — 730d would be ~210M rows) | ~26M |

Total ~38M rows / ~6-8 GB compressed. Order is cheapest-first so an early failure leaves something useful (1d done means BTC regime works even if 5m never finishes).

**Expected log output during the seed** (visible via `docker logs -f nt-v3-binance-data-updater`):

```
[dbv3-updater] --- STARTUP: initial historical backfill check ---
INFO initial_backfill: Starting initial historical backfill (operator=data-updater-startup, …)
INFO initial_backfill: [1d  futures candles (BTC regime + ATR-rank)] starting (days=730)
…
INFO initial_backfill: Initial historical backfill completed in 3247s.
[dbv3-updater] initial historical backfill check OK
```

**Idempotency:** the worker writes a sentinel row in `initial_backfill_log` when it finishes. Every subsequent restart of the data-updater is a sub-second no-op (`Sentinel says initial_historical_backfill is already completed — nothing to do.`). Strategies should be deferred until this completes, since their gates and filters need the historical data.

**Tunable env** (set in `.env` *before* first start; ignored thereafter):

```bash
INITIAL_BACKFILL_DAYS_5M=180        # default 90; raise for 5m-heavy strategies
INITIAL_BACKFILL_DAYS_1H=1095       # default 730; raise for multi-year regime studies
INITIAL_BACKFILL_DAYS_6H=730
INITIAL_BACKFILL_DAYS_1D=730
INITIAL_BACKFILL_DAYS_FUNDING=730
INITIAL_BACKFILL_SKIP_5M=1          # skip the largest target on constrained-disk hosts
```

**Manual trigger / retry** (rarely needed — the automatic path covers fresh deploys):

```bash
./scripts/initial-backfill.sh                    # standard manual invocation
FORCE=1 ./scripts/initial-backfill.sh            # retry after partial failure
INITIAL_BACKFILL_DAYS_5M=180 ./scripts/initial-backfill.sh   # tune individual targets
```

`FORCE=1` is the only way to re-run on a populated DB — the worker refuses by default to avoid accidentally touching live data. See `docs/USER_GUIDE.md` for the three-gate idempotency model.

After the seed completes, the daily safety-net job (04:30 UTC, `scan_marketdata_gaps.py` + targeted re-fetch) handles any subsequent gaps from missed cron fires.

## Step 7 — Install the host backup cron (10 s, one-time)

```bash
bash scripts/install-backup-cron.sh
```

Registers three host-side cron entries (UTC):

| Schedule | Tier | Retention |
|---|---|---|
| `0 * * * *` (top of hour) | hourly | keep newest 24 |
| `30 0 * * *` (00:30 daily) | daily | keep newest 7 |
| `0 2 * * 0` (Sunday 02:00) | weekly | keep newest 4 |

Cron entries are tagged `# nt-v3-pg-backup` — re-running the installer replaces them, never duplicates. Daily run also prunes WAL archive segments older than the oldest daily dump.

## Step 8 — Smoke test (optional, 5 s)

```bash
./scripts/smoke-test.sh                    # full endpoint check
bash scripts/pg-backup.sh hourly           # verify pg_dump path works (writes 1 dump now)
```

`pg_dump` should report `ok: <bytes> → backups/hourly/hourly_<TS>.dump`. WAL archive: `ls data/postgres-wal/` should show one or more numbered segment files (e.g. `000000010000000000000003`).

## Step 9 — Open the dashboard (10 s)

Browse to **http://localhost:8095** → enter the password → you should see the V3 dashboard with no strategies registered yet.

---

## What next?

| Goal | Read this |
|------|-----------|
| Understand the architecture | [ARCHITECTURE.md](sys_docs/ARCHITECTURE.md) |
| Deploy to production (TLS, reverse proxy, HA) | [DEPLOYMENT.md](DEPLOYMENT.md) |
| Day-2 operations (backups, upgrades, restarts) | [OPERATIONS.md](sys_docs/OPERATIONS.md) |
| Integrate a trading strategy | [SDK_INTEGRATION.md](SDK_INTEGRATION.md) |
| Look up a REST endpoint or SSE event | [API.md](API.md) |
| Debug a problem | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| Useful `docker` commands | [DOCKER_COMMANDS.md](sys_docs/DOCKER_COMMANDS.md) |
| Vendored NautilusTrader engine | [NAUTILUS_CORE.md](sys_docs/NAUTILUS_CORE.md) |

---

## Daily-driver cheatsheet

```bash
# Check overall stack health
docker compose ps
curl -fsS http://localhost:8095/api/v1/ping

# Tail logs (manager + all strategies)
docker compose logs -f --tail=20 manager
docker compose logs -f --tail=20 ns4dca-ctl

# Manual backup right now (lands in ./backups/hourly/)
bash scripts/pg-backup.sh hourly

# Restart one container (no data loss — bind-mount survives)
docker compose restart manager
docker compose --file docker-compose.yml --file strategies.d/ns4dca-ctl.yml restart ns4dca-ctl

# Restart the whole stack
./scripts/start.sh                # graceful
docker compose down && docker compose up -d   # full cycle

# Check disk + backup state
df -h .
du -sh data/postgres data/postgres-wal backups/
ls -lh backups/hourly/ | tail -5
```

---

## Recovery cheatsheet

The durability layer (host bind-mount + WAL archive + rolling pg_dump) gives three recovery paths:

### Path A: container died, data intact (most common)
```bash
docker compose up -d postgres
```
Up in ~30 s. PG replays its own WAL on boot.

### Path B: data dir lost or corrupted, restore from latest dump (~2-5 min)
```bash
docker compose down
sudo rm -rf data/postgres/*       # only if dir is corrupted
bash scripts/setup-host-dirs.sh   # re-creates with right perms
docker compose up -d postgres

# Restore newest hourly dump
LATEST=$(ls -1t backups/hourly/*.dump | head -1)
docker exec -i nt-v3-postgres pg_restore -U nt_trading_ops -d nt_trading --clean --if-exists < "$LATEST"
```
You lose at most 1 hour of data.

### Path C: point-in-time recovery (~5 min)
Restore from a dump older than your target time, then replay WAL up to the target timestamp:
```bash
# 1. Pick the most-recent backup BEFORE your target moment
TARGET="2026-04-26 14:00:00 UTC"
DUMP=$(ls -1 backups/{hourly,daily,weekly}/*.dump | xargs -I{} stat -c '%Y {}' {} \
       | awk -v t="$(date -u -d "$TARGET" +%s)" '$1<=t' | sort -n | tail -1 | cut -d' ' -f2-)
echo "Restoring from: $DUMP"

# 2. Restore + apply WAL archive
docker exec -i nt-v3-postgres pg_restore -U nt_trading_ops -d nt_trading --clean --if-exists < "$DUMP"
# (then point recovery_target_time at $TARGET in postgresql.conf and restart;
# full procedure in OPERATIONS.md → Point-in-time recovery section)
```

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

### `setup-host-dirs.sh` fails: "permission denied"

The script chowns via Docker so it doesn't need root on the host. If Docker isn't running yet, start it first (`sudo systemctl start docker`) and retry.

### `pg-backup.sh` fails: "ERROR: login failed HTTP 401"

The script reads the dashboard password from `secrets/nautilus_ui_password.secret`. If that file doesn't match what you set: regenerate via `./scripts/init-secrets.sh` or edit the file in place. Re-run after.

### Cron entries from `install-backup-cron.sh` not firing

```bash
crontab -l | grep nt-v3-pg-backup        # confirm registered
tail -50 logs/backups/cron.log            # check most recent run output
ps aux | grep cron                        # is the cron daemon running?
sudo systemctl status cron                # Linux — should be active
```

### Can't connect to dashboard from another machine on the LAN

Default binding is `0.0.0.0:8095` → reachable from LAN. If blocked: check firewall (`sudo ufw status` on Ubuntu).

### Disk filling up faster than expected

Check what grew:
```bash
du -sh data/postgres data/postgres-wal backups/
```
- `data/postgres-wal/` should stay under ~2 GB (daily prune trims old segments)
- `backups/` should stay under ~10 GB (24×450MB hourly + 7 daily + 4 weekly)
- `data/postgres/` only grows with actual write volume (~50 MB/day under typical load)

If WAL archive is bloated, the daily pruner may not be running — check `tail logs/backups/pg-backup.log`.

### More issues

→ [TROUBLESHOOTING.md](TROUBLESHOOTING.md) has a full symptom → fix reference.

---

## Durability checklist (verify before walking away)

After step 7, run all four to confirm the durability layer is live:

```bash
# 1. Host bind-mount in use (not a Docker named volume)
docker inspect nt-v3-postgres --format='{{range .Mounts}}{{.Type}} {{.Source}}{{"\n"}}{{end}}' \
  | grep -E "bind .*data/postgres$" && echo "✓ A1 bind-mount" || echo "✗ A1"

# 2. WAL archiving on
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -tAc "SHOW archive_mode" \
  | grep -q "^on$" && echo "✓ A4 archive_mode=on" || echo "✗ A4"

# 3. Manual backup writes a real file
bash scripts/pg-backup.sh hourly && \
  ls -1t backups/hourly/*.dump | head -1 | xargs ls -lh \
  | grep -q "[0-9]M" && echo "✓ A3 backup script works" || echo "✗ A3"

# 4. Cron entries registered
crontab -l 2>/dev/null | grep -c "nt-v3-pg-backup" \
  | grep -q "^[34]$" && echo "✓ A3 cron installed" || echo "✗ cron missing"
```

All four `✓` = durability layer is live.

---

## Tier B / Tier C — to be developed

The Tier-A layer above protects against the most common failure modes (Docker volume accident, disk corruption, recovery to a recent point). Two further tiers exist as design but are not yet built:

- **Tier B** — off-site backup (rclone/restic to B2/S3), trade-shadow JSON files, local PG warm-standby replica
- **Tier C** — ZFS/Btrfs filesystem snapshots, off-site PG replica, pgBackRest

When you need them, see the "Durability layer" section in [CUTOVER_PORT_LOG.md](_archive/CUTOVER_PORT_LOG.md) for the design notes.
