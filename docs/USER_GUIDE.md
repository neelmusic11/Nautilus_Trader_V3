# NT-V3 Operator Guide

Day-2 operations playbook for `[3.1.16]` (production-hardened).
For first-time install see [QUICKSTART.md](QUICKSTART.md). For production
hardening see [DEPLOYMENT.md](DEPLOYMENT.md). For symptom→fix lookups see
[TROUBLESHOOTING.md](TROUBLESHOOTING.md). For the full release history see
[CHANGELOG.md](../CHANGELOG.md).

This guide describes only the current architecture (`[3.1.16]`).
Historical operator notes for older workstreams are in
[`_archive/`](_archive/).

---

## What's in the platform (`[3.1.16]`)

10 platform containers + N strategy containers (the deployment shown to the operator):

| Container | Purpose |
|---|---|
| `nt-v3-postgres` | Authoritative trade store. Two schemas: WS-2 (bridge writes — `live_trades`, `order_events`) + WS-3 canonical NT-core (translator writes — `"order"`, `"position"`, `"trade"`, `"account"`, `"instrument"`, `"currency"`). |
| `nt-v3-manager` | FastAPI dashboard, REST API, SSE stream. |
| `nt-v3-redis` | NT-core MessageBus stream broker (AOF, noeviction). 1 stream per strategy. |
| `nt-v3-cdc-translator` | Out-of-process Redis consumer; projects MsgBus events into the canonical PG schema. |
| `nt-v3-binance-data-updater` | UTC-scheduled candle/funding refresh. |
| `nt-v3-health-monitor` | Container health watch + translator-lag + Redis disk-growth + stablecoin canary alerts. Routes to telegram-relay. |
| `nt-v3-telegram-relay` | Outbound Telegram alert gateway. |
| `nt-v3-backup-scheduler` | All scheduled work (pgBackRest full/diff, pg_dump tiers, cold-archive, hot-tier-trim, disk-watch, freshness probe, logrotate). |
| `nt-v3-docker-socket-proxy` | Strict-mode (`EXEC: 0`) Docker API gateway for health-monitor. |
| `nt-v3-backup-socket-proxy` | Compartmentalized (`EXEC: 1`) proxy on private `nt-v3-backup-net`; only the scheduler can use it. |

**Two-writer model**: bridge writes WS-2 in-process per strategy; CDC translator writes WS-3 canonical out-of-process. Disjoint table sets. Both stay permanent (Phase 7 bridge retirement was cancelled — see [CHANGELOG.md](../CHANGELOG.md) `[3.1.13]`–`[3.1.16]`).

---

## Common workflows

### Start / stop the stack

```bash
./scripts/start.sh         # builds, brings platform up, includes strategies.d/*.yml overlays
./scripts/stop.sh          # graceful stop (volumes preserved)
make restart               # stop + start
```

### Add a new strategy (BYOS)

1. Have your strategy code on the host (any path).
2. Set `STRATEGIES_DIR=/abs/path/to/your/strategies` in `.env`.
3. Copy the template overlay and customize:

   ```bash
   cp examples/strategies/strategy_compose_template.yml.example \
      strategies.d/my_strategy.yml
   $EDITOR strategies.d/my_strategy.yml
   # edit: container_name, command (config path), strategy_id, secrets
   ```

4. Bring it up:

   ```bash
   ./scripts/start.sh
   ```

5. Confirm registration:

   ```bash
   docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
     -c "SELECT id, status, last_heartbeat FROM strategies WHERE id='my_strategy';"
   ```

6. Visit the dashboard — your strategy appears once it sends its first heartbeat.

### Remove a strategy

```bash
# Stop it first (graceful — strategy flushes positions via PG commands queue)
docker compose -f docker-compose.yml -f strategies.d/my_strategy.yml stop my_strategy

# Then remove the overlay
rm strategies.d/my_strategy.yml
```

The strategy's row stays in the `strategies` table for audit history; manually
delete with `DELETE FROM strategies WHERE id='my_strategy'` if needed.

### Switch demo ↔ live

Set `BINANCE_MODE=live` in `.env`, ensure
`secrets/binance_live_api_{key,secret}.secret` are populated, and recreate
strategies:

```bash
docker compose -f docker-compose.yml -f strategies.d/*.yml \
  up -d --force-recreate $(ls strategies.d/*.yml | sed 's|strategies.d/||;s|\.yml||' | tr '\n' ' ')
```

**Default is `demo` so a misconfigured deploy can't accidentally place
live trades.**

---

## Initial historical marketdata seed (3.1.18+)

On a brand-new deployment, the data-updater container automatically loads
~38M rows of historical OHLCV + funding rate data spanning 2 years (90
days for 5m candles) before entering its hourly refresh loop. This takes
30-90 minutes on first boot and is a sub-second no-op on every subsequent
restart. **Strategies should not be brought online until the seed completes.**

Self-gated by a sentinel row in the `initial_backfill_log` table:

| Sentinel state | Behaviour at next data-updater startup |
|---|---|
| Row absent (fresh deploy) | Run the full backfill (if marketdata tables are also empty) |
| Marketdata populated, no sentinel | Refuse — operator must explicitly `FORCE=1` (defends against accidental reseeds against live data) |
| `status='in_progress'` | Refuse — assumes another process is mid-run; `FORCE=1` to override after a confirmed crash |
| `status='completed'` | Exit no-op |
| `status='failed'` | Refuse without `FORCE=1` — operator inspects the `notes` column and re-runs after addressing the failure |

**Manual triggers (rare — automatic path covers fresh deploys):**

```bash
./scripts/initial-backfill.sh                 # standard
FORCE=1 ./scripts/initial-backfill.sh         # retry after partial failure
INITIAL_BACKFILL_DAYS_5M=180 ./scripts/initial-backfill.sh   # tune one target
INITIAL_BACKFILL_SKIP_5M=1   ./scripts/initial-backfill.sh   # skip 5m on small disks
```

**Inspect sentinel state:**

```bash
docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "SELECT name, status, started_ts, completed_ts, operator FROM initial_backfill_log;"
```

**Where the script lives:** `ops/binance-data-updater/scripts/initial_historical_backfill.py` — module docstring documents every tunable env var, each target's row count estimate, and the three-gate idempotency design.

After the seed, the daily 04:30 UTC `scan_marketdata_gaps.py` job (also inside the data-updater container) detects any subsequent gaps from missed cron fires and re-runs the targeted fetch. Together the seed + hourly cron + daily safety-net give marketdata a self-healing pipeline with three independent recovery layers.

## Backups (3.1.0+)

The Tier-A durability layer installs a tiered backup pipeline. PG data and
WAL archive live on host bind-mounts (`./data/postgres/`,
`./data/postgres-wal/`) so they survive `docker volume rm`.

### Install the backup cron (one-time)

```bash
bash scripts/install-backup-cron.sh
```

Registers three host crontab entries (UTC):

| Schedule | Tier | Retention |
|----------|------|-----------|
| `0 * * * *` | hourly | newest 24 |
| `30 0 * * *` | daily | newest 7 |
| `0 2 * * 0` | weekly | newest 4 |

Idempotent — re-running replaces tagged lines, never duplicates. Logs land
in `./logs/backups/{pg-backup.log, cron.log}`.

### Manual on-demand backup

```bash
bash scripts/pg-backup.sh hourly
bash scripts/pg-backup.sh daily
bash scripts/pg-backup.sh weekly
```

The script auths against the manager via the dashboard password file →
CSRF cookie → `POST /api/v1/admin/pg/backup`, then moves the resulting
`pg_dump --format=custom --compress=6` file into the appropriate tier
dir and rotates.

### Restore — three named paths

| Path | Loss | Time | When |
|------|------|------|------|
| A | 0 | ~30 s | Container died, `./data/postgres/` intact |
| B | ≤ 1 h | ~2-5 min | Data dir corrupted, restore newest hourly dump |
| C | ≤ 5 min | ~5 min | Specific point-in-time required (replay WAL) |

Quick Path B (most common):

```bash
docker compose down
sudo rm -rf data/postgres/*           # only if dir is corrupted
bash scripts/setup-host-dirs.sh       # re-create with right perms
docker compose up -d postgres

LATEST=$(ls -1t backups/hourly/*.dump | head -1)
docker exec -i nt-v3-postgres pg_restore -U nt_trading_ops -d nt_trading \
    --clean --if-exists < "$LATEST"

docker compose up -d
./scripts/smoke-test.sh
```

Full procedures (including Path C point-in-time recovery) in
[OPERATIONS.md §4](sys_docs/OPERATIONS.md#4-runbook-postgres-recovery).

---

## Monitoring

### In-stack: health-monitor

The `nt-v3-health-monitor` container watches every platform container plus
every container labeled `nautilus.monitor=true` (auto-discovers strategies).
Sends Telegram alerts on:

- Container down / unhealthy / crashloop
- PG candle freshness gaps (1h/5m/6h)
- Accounting coordinator unhealthy or signed account evidence stale when
  accounting is enabled

Telegram is **optional**. If `secrets/telegram_bot_token.secret` is empty,
alerts are logged but not sent.

### External: cron watchdog

For when the in-stack monitor itself dies (e.g., disk full → docker daemon
hung), use the cron-friendly external check:

```cron
*/5 * * * *  /home/operator/NT-V3/scripts/watchdog.sh >> /var/log/nt-v3-watchdog.log 2>&1
```

Exits non-zero if any expected container is missing or unhealthy. Pair
with cron's MAILTO or any monitoring tool that watches log lines / exit
codes (Nagios, Healthchecks.io, Uptime Kuma).

### Daily DBA report

```cron
0 9 * * *  /home/operator/NT-V3/scripts/daily-health.sh > /home/operator/NT-V3/logs/daily-health-$(date +\%Y-\%m-\%d).log 2>&1
```

Captures: container status, top-10 PG tables by size, last-24h activity
counts, postgres volume disk usage.

## Binance account observation (Phase 1)

Phase 1 collects Binance-signed evidence for the shared Futures USDT account
without changing strategy behavior. It deliberately remains
`RECONSTRUCTING`, so the account page and Telegram summary withhold an
authoritative headline even when the latest wallet, margin, available, and
unrealized observations are current. Binance `REALIZED_PNL`, `FUNDING_FEE`,
and `COMMISSION` events are retained for the approved reconstruction epoch,
but their sum is not exposed as realized headline PnL until a later phase can
activate the epoch. Per-strategy/core rows remain labelled
`legacy journal estimate — not account authority`.

The status badge is part of the value contract:

| Status | Meaning | Operator response |
|---|---|---|
| `FRESH` | Reserved for a later active-epoch phase; the Phase 1 coordinator cannot produce it | Do not treat current snapshots alone as an authoritative headline |
| `STALE` | Observation/income fetch is late, failed, or the epoch is blocked | Do not use displayed diagnostic values as account truth; follow the runbook |
| `RECONSTRUCTING` | Expected Phase 1 state while the fixed-cutoff venue replay is collected | Check snapshot and covered-through freshness; do not activate, reset, or tie out the epoch |
| `MISSING` | No complete signed observation is available | Check mode, credentials, namespace, DSN, and coordinator health |
| `INVALID MODE` | Futures USDT Single-Asset Mode could not be proven | Correct the Binance account configuration under operator control; do not bypass the gate |

`ACCOUNTING_MODE` has three immutable startup values:

- `off` is the default and performs no signed accounting reads.
- `observe` stores signed observations but does not make them the headline.
- `display` would use the Binance headline only while status is `fresh`; Phase
  1 never reaches that state, so it remains fail-closed.

Treat `off → observe` and `observe → display` as separate operator-approved
rollouts. This code-complete checkpoint authorizes neither transition. In
Phase 1, `display` still fails closed while the epoch is `RECONSTRUCTING`; it
does not activate or tie out the epoch. Before enabling observation, apply
Alembic revision 011, run the standard role-separation grant workflow, separately provision both
`accounting_coordinator` and `accounting_manager` through
`scripts/provision-db-credentials.sh`, and populate the selected Binance
key/secret plus a stable, non-secret `ACCOUNTING_ACCOUNT_NAMESPACE`. The
coordinator calls only signed read endpoints and uses
`secrets/accounting_dsn.secret`. The manager uses the separately generated
`secrets/accounting_manager_dsn.secret` for its dedicated read-only accounting
pool; its accounting health probe reads only the five accounting tables.

On the first eligible cycle, the coordinator invokes the database-owned
`SECURITY DEFINER` function `ensure_approved_accounting_epoch`. The function
can only create or return the approved `RECONSTRUCTING` Binance Futures USDT
epoch with `VENUE_INCOME_REPLAY` cutoff `2026-10-22 19:11:53+00`; it does not
seed a wallet or expose activation, reset, or tie-out. Income coverage is
recorded in `accounting_ingestion_watermarks.cursor_event_time`. A successful
empty window advances that covered-through cursor to the window end, so empty
accounts do not replay the same history forever.

Safe application rollback is forward-operational: return the approved
configuration to `ACCOUNTING_MODE=off` in a controlled rollout and keep the
observation tables. Revision 011 downgrades only when all five accounting
tables are empty; once evidence exists it refuses downgrade rather than erase
signed history. Do not delete rows, manually create or activate an epoch,
record tie-out evidence, or reset a wallet to make rollback succeed. The
constrained automatic bootstrap above is the only Phase 1 epoch-creation path.

This phase does **not** size orders, allocate strategy capital, reserve funds,
compound PnL, change entries/exits, activate an epoch, perform tie-out, or
implement accounting reset. See the
[accounting coordinator runbook](sys_docs/runbooks/accounting-coordinator.md)
for health and incident procedures.

---

## Account journal, reset, and risk calendar (Phase 2)

Phase 2 adds an append-only account journal, balanced `HOUSE` postings, exact
Futures/Spot reconciliation, explicit reset controls, and a persisted local
risk calendar. It does not attribute strategy wallets or change strategy
sizing. Start with `ACCOUNTING_LEDGER_MODE=shadow`; `active` may authorize
entries only when the active epoch and fresh reconciliation independently pass
their gates.

The deployment-local day is configured by `RISK_TIMEZONE`, using an IANA name
such as `UTC`, `Asia/Dubai`, or `America/New_York`. On a fresh install,
`scripts/init-secrets.sh` detects the server zone and requires confirmation.
Risk-day boundaries are local midnight to the next local midnight converted to
UTC, so daylight-saving days may be 23 or 25 hours.

### Timezone migration for existing deployments

1. Re-run `./scripts/init-secrets.sh` and confirm the intended IANA timezone.
2. Run `./scripts/preflight.sh`; invalid or missing timezone configuration is a
   startup failure.
3. Compare `.env` with protected `accounting.risk_timezone` metadata. An
   environment mismatch produces a warning and continues using the persisted
   value; it never changes the calendar implicitly.
4. If the persisted value must change, an authenticated recovery administrator
   uses `PUT /api/v1/accounting/risk-timezone`. Direct metadata writes are
   blocked. Record the old value, new value, operator, and response.
5. Existing epoch calendars are immutable. Applying the changed zone therefore
   requires a separately authorized explicit reset while the pool is flat and
   orderless. Loading changed immutable settings also requires a reviewed
   process restart; a restart alone resumes the same epoch and is not a reset.

Never use `UTC+4`, `GST`, `EST`, or another abbreviation. Never edit an epoch
or protected metadata row to resolve an environment mismatch.

Reset preview and execution are available only to authenticated local recovery
administrators through the existing CSRF-protected Accounting UI. Preview
shows signed baseline, inventory, opening `HOUSE` amounts, source hashes,
expiry, and fresh/flat/orderless preconditions. Execution re-fetches signed
Binance truth; drift or expiry creates no epoch. See the
[accounting reset runbook](sys_docs/runbooks/accounting-reset.md) and
[reconciliation runbook](sys_docs/runbooks/accounting-reconciliation.md).

---

## Upgrades

### From source (development / small deploys)

```bash
git pull
./scripts/start.sh                         # rebuilds images on top of new source
```

### From GHCR (production)

```bash
git pull
# Optionally pin a specific version
export NT_V3_VERSION=v3.1.0
export NT_V3_RUNNER_IMAGE=ghcr.io/<your-org>/nt-v3-nautilus-runner:${NT_V3_VERSION}
docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

The `pull` is staged: old containers keep running while new images
download. `up -d` then replaces containers one at a time, healthcheck-gated.

### Rollback

```bash
export NT_V3_VERSION=v3.0.0
export NT_V3_RUNNER_IMAGE=ghcr.io/<your-org>/nt-v3-nautilus-runner:${NT_V3_VERSION}
docker compose -f docker-compose.yml -f docker-compose.prod.yml pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

Image rollbacks are instant (image SHAs are immutable). For schema
rollbacks see [postgres/rollback/README.md](../postgres/rollback/README.md).

---

## Security

```bash
./scripts/security-audit.sh
```

Checks per-container hardening (non-root, read_only, cap_drop ALL,
no-new-privileges, only the proxy holds docker.sock) and host-level
secret/`.env` permissions (700 / 600).

After running `init-secrets.sh` for the first time, **always** run the
audit and resolve any warnings.

---

## Configuration knobs (.env)

| Variable | Default | Purpose |
|---|---|---|
| `NT_V3_MANAGER_HOST_BIND` | `0.0.0.0` | Manager bind interface |
| `NT_V3_MANAGER_PORT` | `8095` | Manager host port |
| `NT_V3_DEV_PORT` | `8096` | Dev-compose port (avoid prod conflict) |
| `NT_V3_POSTGRES_HOST_BIND` | `127.0.0.1` | Postgres bind interface (LAN if `0.0.0.0`) |
| `NT_V3_POSTGRES_PORT` | `5433` | Postgres host port |
| `BINANCE_MODE` | `demo` | `demo` or `live` — drives which keys strategy overlays mount |
| `BINANCE_FUTURES_API_BASE` | `https://demo-fapi.binance.com` | Futures `/exchangeInfo` source for `instrument-provider`; use `https://fapi.binance.com` when `BINANCE_MODE=live` |
| `ACCOUNTING_MODE` | `off` | `off`, `observe`, or `display`; operator-approved observation/display gate |
| `ACCOUNTING_BINANCE_MODE` | `demo` | Selects the accounting coordinator's demo/live read credentials independently of strategy mode |
| `ACCOUNTING_ACCOUNT_NAMESPACE` | (unset) | Required stable, non-secret account label when accounting is enabled; stored only as a hash |
| `ACCOUNTING_POOL_KEY` | `binance-futures-usdt` | Stable advisory-lock and accounting-pool identity |
| `ACCOUNTING_BINANCE_FAPI_BASE_URL` | `https://demo-fapi.binance.com` | Signed Futures accounting endpoint; must match the approved accounting venue mode |
| `ACCOUNTING_LEDGER_MODE` | `shadow` | `shadow` or `active`; keep `shadow` until reconciliation and operator gates pass |
| `RISK_TIMEZONE` | `UTC` | Confirmed IANA timezone for the persisted deployment-local risk calendar |
| `STRATEGIES_DIR` | (unset) | Absolute host path to your strategies repo |
| `LOG_LEVEL` | `INFO` | Manager log verbosity |
| `NT_V3_BACKUP_DIR` | `./backups` | Where `backup.sh` writes |
| `NT_V3_BACKUP_RETAIN` | `7` | Number of backup files to keep |
| `EMERGENCY_GRACE_SEC` | `30` | Strategy SIGTERM grace in `emergency-restart.sh` |
| `GHCR_OWNER` | (unset) | Required to use `docker-compose.prod.yml` |
| `NT_V3_VERSION` | `stable` | Image tag pulled when using prod override |
| `NT_V3_RUNNER_IMAGE` | (unset) | Docker image for the strategy runner. Set when using `docker-compose.prod.yml` to pull from GHCR (e.g. `ghcr.io/${GHCR_OWNER}/nt-v3-nautilus-runner:${NT_V3_VERSION}`). Local builds use the default `nt-v3-nautilus-runner:latest`. |

---

## Troubleshooting quick reference

| Symptom | First check |
|---|---|
| Dashboard 401 on every request | Token expired — log out + back in. If persistent, [TROUBLESHOOTING.md#auth](TROUBLESHOOTING.md) |
| Strategies in restart loop | `docker logs <strategy>` — likely PG candle staleness gate (B3 down? run `docker logs nt-v3-binance-data-updater`) |
| Manager unhealthy | `curl http://localhost:8095/api/v1/health` (public, no auth needed); then `docker logs nt-v3-manager` |
| Account headline stale/reconstructing/missing | Inspect `/api/v1/account-state`, then follow the [accounting runbook](sys_docs/runbooks/accounting-coordinator.md) |
| `compose config` errors | `./scripts/preflight.sh` checks ports, secret files, compose syntax |
| docker.sock 403 from manager | Expected — Strict mode docker-socket-proxy denies writes; lifecycle ops go through PG `commands` table |
| Telegram alerts missing | `cat secrets/telegram_bot_token.secret` — empty file is the operator opting out |

Full table: [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

---

## Where everything lives (3.1.0+)

| Concern | Path |
|---|---|
| Platform code | `nui/`, `ops/`, `runner/` |
| Operator strategies | `${STRATEGIES_DIR}` (host), `strategies.d/*.yml` (mount config) |
| Secrets | `secrets/*.secret` (gitignored, mode 600) |
| PG cluster data | `./data/postgres/` (host bind-mount, UID 70) |
| WAL archive | `./data/postgres-wal/` (host bind-mount, UID 70) |
| Rolling backups | `./backups/{hourly,daily,weekly}/` (host bind-mount, UID 1000) |
| Logs | `./logs/<service>/`, container logs via `docker logs` |
| Backup logs | `./logs/backups/{pg-backup.log, cron.log}` |
| Schema migrations | `postgres/init/` (31 files in 3.1.0), `postgres/rollback/` |
| Test suite | `tests/` (pytest) |

All paths are RELATIVE to the compose project root → identical layout on
any deployment host.

---

## Dashboard tour — what's new in 3.1.0

| Feature | Where | What it does |
|---------|-------|--------------|
| OVER-LEV $X badge | KPI tile "In positions" | Red chip when `sum(notional) > sum(equity)` — surfaces leverage drift |
| Capital · slice column | Open Positions tables | Shows `\|qty × LTP\|` notional + % of strategy equity (warns yellow > 50%) |
| SL · dist + ATR(14) | Open Positions tables | Per-leg stop distance and Wilder-14 ATR populated from metadata |
| Failed Entries → Skip | Failed Entries panel | Server-side durable dismissal (survives reload, cross-browser) |
| Failed Entries → Clear queue | Failed Entries panel | Bulk-dismiss every visible row in one click |
| BTC Regime panel | Right rail | Live state + long/short multipliers + 12-cycle history + ATR-rank percentile |
| Risk Engine table | Health page | Deduped by (strategy, symbol, reason); occurrence chip + Refresh button |
| Live Logs panel | Bottom strip | Now seeded from `/api/v1/logs?limit=200` on boot — has history immediately |
| Strategy descriptions | Strategy header | Algorithmic blurb sourced from `metadata.logic_summary` (was just version string) |
| EXIT ALL action | Strategy actions | Sends `tradeid:"all"` (Freqtrade convention) — works against backend |
| KILL SWITCH reset | Strategy actions | Functional now that strategies advertise `cap_reset_halt=true` |
| Position row highlight | Strategy page navigation | "Jump from positions" click now visually pulses the matching row |
| PnL by period graph | Strategy Performance tab | Daily/weekly/monthly bars are realized PnL buckets from backend `live_trades` closed/reconciled rows. |
| Realized equity curve | Strategy overview | Historical curve is realized equity snapshots; footer shows current live marked equity as realized equity plus live uPnL. |
| Themes | Settings | Three options: Paper Black (paper-dark), Paper, Sakura |

### Removed / deferred in 3.1.0

- **Modify-stop button** — UI removed because no V3 strategy ships a handler. Cap-gate logic preserved so re-enabling is a one-line change once handlers exist (item 52, deferred).
- **Manager self-restart button** — hidden because the manager's own restart would always 502 the request that asked for it.

---

## Operator alerting (Telegram)

If `secrets/telegram_bot_token.secret` and `secrets/telegram_chat_id.secret`
are populated, the relay container forwards:

| Event | Trigger |
|-------|---------|
| `OPERATOR_COMMAND` | Every `cmd_executed:*` audit row (PAUSE, RESUME, EXIT ALL, etc.) — 3.1.0+ |
| `STALE_DATA` | Candles/funding rows older than threshold (3.1.0 thresholds bumped +15 min for buffer) |
| `RISK_STATE_CHANGE` | Strategy circuit transitions ACTIVE↔HALTED↔REDUCING |
| `HEARTBEAT_MISSING` | Strategy stops heartbeating past startup grace |
| `KILL_SWITCH_TRIGGERED` | Relay-side safety guard fired: daily loss, max drawdown, or consecutive losing closed trades. Consecutive-loss alerts include `pnl_window=[...]` so repeated unchanged windows can be distinguished from new loss windows. |

Telegram `/pnl`, `/status`, `/details`, `/expert`, and daily summary output
report realized PnL, open uPnL, and known net PnL in **USDT** from
`live_trades`. Closed rows without `pnl_usdt` and open rows without a live mark
are reported as unknown/unpriced, not as zero. Strategy lines and the portfolio
line use the same calculation path so Telegram and NUI should agree on known
strategy-wise and net figures.

In the dashboard, the **PnL by period** bars are realized-only and use the same
closed/reconciled trade ledger. They do not include currently open uPnL. The
**Realized equity curve** is historical realized equity from `equity_snapshots`;
the `open_pnl` value written beside each snapshot now comes from the same
`live_trades` open-row uPnL aggregate used by Telegram. The footer adds the live
mark-to-market state (`realized equity + live uPnL`) so the current open
position state is visible without rewriting historical realized samples.

For futures strategies, open-position uPnL is only complete when every open row
has a fresh mark and the DB aggregate `qty`/weighted `entry_price` has reconciled
to the current Binance position. When Binance venue reconciliation supplies
`markPrice` and `unRealizedProfit`, NUI and Telegram open uPnL use those
exchange-confirmed fields for the matching strategy row after DB qty and entry
match the Binance aggregate; otherwise they fall back to local mark-to-market
calculation. If the dashboard or Telegram shows
`known net`, `priced N/M`, `unpriced open`, or `unknown mark missing`, treat the
number as a priced subset, not full account PnL. Binance `REALIZED_PNL`,
`COMMISSION`, and `FUNDING_FEE` income rows remain the exchange ledger for final
settlement checks; `live_trades.pnl_usdt` is the strategy/NT realized trade
ledger and may exclude funding unless it was separately captured.

On a shared Binance futures account, one broker symbol/direction has one
aggregate position. If NUI detects two strategies claiming the same current
aggregate, the older strategy row is closed in PG as
`cross_strategy_duplicate_owner` without sending any broker order. That row is
then excluded from open uPnL so strategy-wise and net PnL do not double-count
one Binance position.

### Broker open-order reconciliation

The manager runs a broker open-order reconciliation loop for regular and
conditional orders. Binance USD-M futures conditional stops are fetched from
`/fapi/v1/openAlgoOrders` and cancelled through `/fapi/v1/algoOrder`; regular
orders use `/fapi/v1/openOrders` and `/fapi/v1/order`. Each cycle is recorded
in `reconciliation_log` and exposed at:

```bash
GET /api/v1/reports/open-order-reconciliation
```

Operational SQL:

```bash
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
  -c "SELECT cycle_id, action_type, severity, symbol, direction, reason, created_at
      FROM reconciliation_log
      WHERE action_type LIKE 'OPEN_ORDER_%'
      ORDER BY created_at DESC
      LIMIT 50;"
```

The live compose deployment runs with `ORDER_RECONCILE_CANCEL_ENABLED=true`.
The manager cancels only deterministic `OWNED_ORPHAN_CONDITIONAL` orders:
orders with no matching active position and older duplicate protective stops
for the same owner/symbol/direction/type. Unknown-owner, conflicting-owner, and
ordinary working orders stay in manual review. To dry-run a future rollout, set
`ORDER_RECONCILE_CANCEL_ENABLED=false`; the same cycle records broker open
orders, owner classification, and proposed actions without sending cancel
requests.

Relay troubleshooting: see [OPERATIONS.md §11](sys_docs/OPERATIONS.md#11-telegram-relay-alerting).
