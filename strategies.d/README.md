# strategies.d/ — strategy plugin overlays

This directory holds **per-strategy Docker Compose overlay files**. Each overlay
is a `services:` definition that the platform merges with `docker-compose.yml`
at runtime via `docker compose -f docker-compose.yml -f strategies.d/<name>.yml ...`.

The platform itself ships with **zero strategy services**. Strategies are plugins
that you, the operator, plug in here.

## Directory contract

- `*.yml` files in this directory **are gitignored** by default — they're operator-specific.
- `ns4dca-ctl.yml` is the one committed exception: it ships the maintained
  S11 ns4dca overlay and expects `STRATEGIES_DIR` to point at a clone of
  `https://github.com/neelmusic11/Nautilus_Strategies`.
- This `README.md` is committed.
- An empty `_TEMPLATE_DO_NOT_RUN.yml.example` may be added as a copy-paste starter
  (see [examples/strategies/](../examples/strategies/) once Section S3 lands).

## Shipped ns4dca CTL overlay

The repository includes `strategies.d/ns4dca-ctl.yml` so a fresh machine can run
the maintained S11 spot strategy without recreating the compose overlay by hand.

Minimum setup:

```bash
git clone https://github.com/neelmusic11/Nautilus_Trader_V3.git NT-V3
git clone https://github.com/neelmusic11/Nautilus_Strategies.git Nautilus_Strategies
cd NT-V3
./scripts/init-secrets.sh
printf 'STRATEGIES_DIR=%s\n' "$(cd ../Nautilus_Strategies/strategies && pwd)" >> .env
./scripts/install-from-release.sh
```

The overlay mounts `pg_marketdata_dsn` and sets
`PG_MARKETDATA_DSN_FILE=/run/secrets/pg_marketdata_dsn`, which lets S11 load the
data-updater's historical BTC and pair candles on every restart. Keep custom
strategy overlays in separate ignored `strategies.d/*.yml` files.

## Adding a new strategy — minimum viable overlay

Create `strategies.d/my_btc_long.yml`:

```yaml
services:
  my_btc_long:
    image: ${NT_V3_RUNNER_IMAGE:-nt-v3-nautilus-runner:latest}  # local default, or GHCR canonical runner in production
    container_name: nt-v3-my_btc_long
    restart: unless-stopped
    networks: [nautilus-net, strategy-net]
    depends_on:
      postgres:
        condition: service_healthy
    command: >-
      python /app/strategies/run.py
      --config /app/strategies/my_strategies/my_btc_long.yaml
    volumes:
      - ${STRATEGIES_DIR}:/app/strategies:ro    # path to YOUR strategy code
      - ./nui/sdk:/app/sdk:ro                   # platform SDK (do not change) — also brings the canonical PG DSN resolver in scope as `sdk.dsn`
      - ./logs/my_btc_long:/app/logs:rw
    tmpfs:
      - /tmp:size=64m
      - /app/nui_db:size=16m
    environment:
      PYTHONPATH:              /app
      PYTHONUNBUFFERED:        "1"
      NAUTILUS_UI_STRATEGY_ID: my_btc_long       # unique key — also used in PG `strategies` table
      STRATEGY_MODE:           ${BINANCE_MODE:-demo}
      POSTGRES_DSN_FILE:       /run/secrets/pg_dsn
      TRADING_OPS_DSN_FILE:    /run/secrets/trading_ops_dsn
    secrets:
      - source: binance_${BINANCE_MODE:-demo}_api_key
        target: binance_api_key
      - source: binance_${BINANCE_MODE:-demo}_api_secret
        target: binance_api_secret
      - source: pg_dsn
        target: pg_strategy_dsn
      - pg_dsn
      - trading_ops_dsn
      - telegram_bot_token
    labels:
      nautilus.monitor:     "true"
      nautilus.strategy_id: "my_btc_long"
      nautilus.venue:       "BINANCE"
    security_opt: [no-new-privileges:true]
    cap_drop: [ALL]
    read_only: true
```

### Nautilus core logs

Every strategy overlay must keep `./logs/<strategy>:/app/logs:rw`. Strategy
YAML should write Nautilus core logs under `/app/logs/nautilus` so the host path
is predictable:

```yaml
nt:
  logging:
    log_level: INFO
    log_level_file: DEBUG
    log_file_format: json
    log_directory: /app/logs/nautilus
    log_file_name: my_btc_long
    log_file_max_size: 104857600
    log_file_max_backup_count: 10
    log_colors: false
    log_component_levels:
      RiskEngine: INFO
      ExecEngine: INFO
      Portfolio: INFO
      DataEngine: WARNING
      NUIBridgeActor: INFO
```

This keeps Docker stdout readable while preserving structured JSONL core logs
for risk, execution, portfolio, and bridge trace audits.

### PG access from strategy code

The overlay's `./nui/sdk:/app/sdk:ro` mount + `POSTGRES_DSN_FILE` env var
+ `pg_dsn` secret (all in the template above) are everything you need.
Inside your strategy:

```python
from sdk.dsn import resolve_dsn_or_none
dsn = resolve_dsn_or_none("strategy") or ""
```

No Dockerfile, no extra secrets, no env vars. See
[docs/STRATEGY_DEPLOYMENT.md §15](../docs/STRATEGY_DEPLOYMENT.md#15-pg-dsn-access-from-strategy-code-aud-025-closure-2026-05-25)
for the full pattern (3 kinds, troubleshooting links, legacy `read_pg_dsn()`
wrapper notes).

### Identity-repair executor capability

The executor credential is an explicit opt-in for audited Binance Futures overlays only.
Do not mount it into Spot, multi-client, other-broker, or readiness-disabled strategies. For an
admitted Futures overlay, add both:

```yaml
environment:
  IDENTITY_REPAIR_EXECUTOR_DSN_FILE: /run/secrets/pg_identity_repair_executor_dsn
secrets:
  - pg_identity_repair_executor_dsn
```

The top-level secret must already be provisioned by
`scripts/provision-db-credentials.sh --apply`. The bridge must fail closed when the secret or
the exact Core readiness capability is unavailable; never substitute `trading_ops_dsn` or the
manager intent credential. Mounting the secret grants capability only—it does not enable
automatic enqueue, which remains database-controlled and default-off.

### Adding a new ops container (not a strategy)

Strategy overlays only need this README. If you're adding a **new ops
service** to docker-compose.yml (analytics sidecar, custom poller,
etc.) that needs PG access, see the 7-step procedure in
[docs/DEPLOYMENT.md §15](../docs/DEPLOYMENT.md#15-adding-a-new-ops-service-that-needs-pg-access-aud-025-2026-05-25).
That's a heavier process (Dockerfile COPY + 2 CI gate updates + sync
script update) because each ops container has its own narrow build
context — unlike strategy containers which all share the same runner image.

Then start it:

```bash
docker compose -f docker-compose.yml -f strategies.d/my_btc_long.yml up -d my_btc_long
```

Or use the convenience script which auto-discovers all overlays:

```bash
./scripts/start.sh
```

## What the platform provides (the contract)

| Platform provides | Strategy provides |
|---|---|
| `nt-v3-nautilus-runner` Docker image (built locally from runner/Dockerfile) | Your strategy `.py` files |
| `./nui/sdk/` mount (Python package) | Strategy YAML config |
| Postgres networks (`nautilus-net`) | Unique `NAUTILUS_UI_STRATEGY_ID` |
| Docker secrets: `pg_dsn`, `trading_ops_dsn`, `telegram_bot_token`, `binance_{demo,live}_api_*` | Compose overlay using this template |
| Manager API for lifecycle commands | — |
| Telegram alert routing (auto, via PG `notification_log`) | — |
| Market data in PG `candles` / `funding_rates` | — |

The strategy registers itself in the PG `strategies` table on first boot via the
NUI SDK, and the manager UI auto-discovers it.

> **Critical checkpoint:** trusted runner modes are `local` and
> `release-wheel`. If you build a runner from a vendor NT runtime instead of
> the vendored `nautilus_core/`, managed `reduce_position` and native
> reconciliation are disabled. Keep a trusted build for any strategy that
> needs operator reductions or reconciliation healing. If a user deploys a
> direct vendor image, those workflows must stay switched off.

## Demo vs live trading

Set `BINANCE_MODE=demo` (default) or `BINANCE_MODE=live` in `.env`. Every overlay
that uses the templated `binance_${BINANCE_MODE:-demo}_api_*` secret references will
pick up the right keys without any compose edit.

Only `BINANCE_MODE=live` if `./secrets/binance_live_api_key.secret` and
`binance_live_api_secret.secret` are populated and you have read+understood the
production checklist in [DEPLOYMENT.md](../docs/DEPLOYMENT.md).

## Lifecycle

- **Start a strategy**: `./scripts/start.sh` (auto-includes all overlays) or
  `docker compose -f docker-compose.yml -f strategies.d/foo.yml up -d foo`
- **Stop a strategy gracefully**: send a stop command via the manager API or
  Telegram bot — the strategy reads the PG `commands` table and exits cleanly,
  flushing positions. Docker's `restart: unless-stopped` does NOT bring it back
  if the strategy exits cleanly via command.
- **Force-stop a strategy**: `docker compose -f docker-compose.yml -f strategies.d/foo.yml stop foo`
  (only use for stuck containers — bypasses graceful shutdown)
- **Remove a strategy**: stop it, then delete `strategies.d/foo.yml`.
