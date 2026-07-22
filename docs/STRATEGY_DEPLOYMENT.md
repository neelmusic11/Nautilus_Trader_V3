# Strategy deployment — full reference

The complete reference for adding, configuring, deploying, operating, and
debugging strategies on NT-V3. Read [QUICKSTART.md §4.5](QUICKSTART.md) first
for the 10-minute first-strategy walkthrough; this doc covers everything that
walkthrough delegates here.

NT-V3 is a **plug-in platform**: zero strategy code ships with it. Operators
keep their own strategies in their own repository (or directory) on the host,
then point the platform at it via `STRATEGIES_DIR` in `.env`. Each strategy is
attached as a small Docker Compose overlay file dropped into `strategies.d/`.

---

## 1. The BYOS contract — what each side owns

| Platform owns (this repo) | Operator owns (your strategy repo) |
|---|---|
| `nt-v3-nautilus-runner` Docker image (`runner/Dockerfile`) | Strategy `.py` modules |
| Vendored NautilusTrader 1.224.0 | YAML config files (one per strategy) |
| Postgres schema + market-data tables | Strategy params |
| Manager API + dashboard UI | Compose overlays in `strategies.d/*.yml` |
| SDK at `nui/sdk/` (mounted at `/app/sdk`) | Per-strategy `NAUTILUS_UI_STRATEGY_ID` |
| Docker secrets: `pg_dsn`, `trading_ops_dsn`, `binance_{demo,live}_api_*`, `telegram_bot_token` | The shared helpers `run.py`, `_binance_error_classifier.py`, `pg_marketdata.py`, `shared/` |
| Health-monitor + watchdog auto-discovery (via `nautilus.monitor=true` label) | `nautilus.strategy_id` label on the container |
| PG NOTIFY command channel (force-exit, pause, set-risk-state) | Handlers that call `_UI.handle_command()` |
| Telegram alert routing (auto via `notification_log` rows) | Optionally publish custom alerts via SDK |

**Boundary:** the platform never imports operator strategy code. It runs your
code via the universal runner inside a sandboxed container.

> **Critical checkpoint:** operator-managed `reduce_position` and native
> reconciliation are supported only on trusted NT runtimes (`local` or
> `release-wheel`) built from this repo's vendored `nautilus_core/`. If an
> operator explicitly falls back to a vendor NT runtime, those workflows are
> disabled by design. A direct vendor-image deployment must leave
> reduce/reconciliation switched off until the runner returns to a trusted
> runtime.

---

## 2. Where strategy code lives

`STRATEGIES_DIR` in [.env](../.env.example) is an **absolute host path** that
gets bind-mounted **read-only** into every strategy container at
`/app/strategies`. Pick whatever you want — a dedicated git repo, a flat
directory, anything readable by the user that runs Docker.

Required structure inside `${STRATEGIES_DIR}/`:

```
${STRATEGIES_DIR}/
├── run.py                          ← universal entry point (one shared file)
├── _binance_error_classifier.py    ← REQUIRED helper — classifies OrderDenied reasons
├── pg_marketdata.py                ← REQUIRED helper — PG candle/funding reader
├── shared/                         ← shared mixins; per-strategy code imports from here
│   ├── __init__.py
│   ├── nui_bridge_actor.py         ← canonical bridge actor (source of truth)
│   ├── futures_risk.py
│   ├── gates.py
│   ├── halt_detection_gate.py
│   ├── hard_floor_stop.py
│   ├── lifecycle_preflight.py
│   ├── order_lifecycle_mixin.py
│   ├── position_id.py
│   ├── position_metadata_mixin.py
│   ├── position_reconciler.py
│   ├── position_recovery.py
│   ├── risk_state.py
│   ├── seq_recovery.py
│   ├── sl_gate_mixin.py
│   ├── state_persistence_mixin.py
│   ├── symbol_normalization.py
│   ├── trade_logging.py
│   └── upnl_preflight.py
└── <YourStrategy>/                 ← one directory per strategy
    ├── __init__.py
    ├── YourStrategy_NT.py          ← Strategy + StrategyConfig classes
    └── your_strategy_config.yaml   ← runner config (§4)
```

> **Why `_binance_error_classifier.py` is REQUIRED:** any time the
> RiskEngine emits `OrderDenied`, the strategy's `on_order_denied()` handler
> needs to classify the reason (insufficient margin vs. invalid price vs.
> exchange-side throttling). If this module is missing, an OrderDenied
> instantly tears down the TradingNode and the strategy container goes into
> a CrashLoopBackoff. The platform cannot detect this without rebuilding —
> it's an import-time failure before any health write hits.
> See §11 for the symptom and the fix.

> **Where `shared/` lives:** the canonical source of truth for the bridge
> actor and shared mixins is `Nautilus_Strategies/strategies/shared/`
> (the strategies repo, bind-mounted into every runner container at
> `/app/strategies`). The 2026-05-23 A2.T1 orphan-tree deletion
> consolidated the prior dual-tree pattern (`NT-V3/strategy_actor/shared/`
> + `Nautilus_Strategies/strategies/shared/`) into the single NS
> canonical copy. Strategy code should import via
> `from strategies.shared.X import Y`; the runner image's PYTHONPATH
> already includes the NS root.

---

## 3. The universal runner (`run.py`)

Every strategy container runs the same entry point — the platform never has
per-strategy entry scripts. The runner lives in your repo because it imports
your strategy modules directly.

```bash
python /app/strategies/run.py --config <abs-path-to-yaml> [--dry-run|--demo|--live|--testnet]
```

| Flag | Trading | Data source | Use when |
|---|---|---|---|
| `--dry-run` | none — zero orders, in-process simulation | Binance live websocket | Smoke-testing wiring on a fresh deploy |
| `--demo` | demo (paper money) | demo-api.binance.com / demo-fapi.binance.com | Default — gated by `BINANCE_MODE=demo` |
| `--live` | **REAL FUNDS** | api.binance.com / fapi.binance.com | Production — gated by `BINANCE_MODE=live` |
| `--testnet` | legacy testnet (paper money) | testnet.binance.vision / testnet.binancefuture.com | Legacy sandbox — prefer `--demo` |

The mode flag in the overlay's `command:` line is **optional** when
`STRATEGY_MODE=${BINANCE_MODE:-demo}` is set in the env block — `run.py`
falls back to `STRATEGY_MODE` if no flag is present, so a single
`BINANCE_MODE=live` flip in `.env` switches every strategy at once.

---

## 4. Strategy config YAML — what fields the runner reads

```yaml
# ${STRATEGIES_DIR}/<YourStrategy>/your_strategy_config.yaml

# ── runner-required fields ──────────────────────────────────────────────
strategy_path: "<YourStrategy>.YourStrategy_NT:YourStrategyNT"
config_path:   "<YourStrategy>.YourStrategy_NT:YourStrategyNTConfig"
account:       futures           # 'futures' | 'spot' | 'dual'

# ── NUI registration block ──────────────────────────────────────────────
nui:
  strategy_id:  "your_strategy_id"     # MUST match NAUTILUS_UI_STRATEGY_ID env
  display_name: "Your Strategy v1"
  version:      "1.0.0"

# ── strategy-specific params (free-form; passed straight to StrategyConfig) ─
strategy:
  symbols:         ["BTCUSDT", "ETHUSDT"]
  timeframe:       "1h"
  max_long_trades: 5
  trade_size_usdt: 50
  stop_loss_pct:   2.5
  # … whatever your StrategyConfig declares
```

`strategy_path` and `config_path` use the Python `module.path:ClassName`
syntax. They are resolved from `/app/strategies` inside the container, so
the path corresponds to a real `.py` file there. Example:

```
strategy_path: "S11.S11_ns4dca_Binance.Newstrategy4dcaCTL_NT:Newstrategy4dcaCTLStrategy"
                ↑ folder    ↑ folder              ↑ file       ↑ class
```

resolves to
`${STRATEGIES_DIR}/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py` →
`Newstrategy4dcaCTLStrategy` class.

### 4.1 Strategy ID propagation (CI-gated)

A strategy's identifier is referenced from **five** sources. All four
**in-tree** sources MUST agree; the fifth (PG) is a runtime derivative
populated by the SDK's UPSERT at boot.

| # | Source | Where | Owner |
|---|---|---|---|
| 1 | Overlay env `NAUTILUS_UI_STRATEGY_ID` | `strategies.d/<alias>.yml` `services.<svc>.environment` | Ops |
| 2 | Overlay label `nautilus.strategy_id` | `strategies.d/<alias>.yml` `services.<svc>.labels` | Ops |
| 3 | Strategy YAML `nui.strategy_id` | `<strategy>/strategy_config.yaml` `nui:` block | Strategy author |
| 4 | Dataclass default `nui_strategy_id` | `<Strategy>_NT.py` `class <Config>(StrategyConfig)` | Strategy author |
| 5 | PG `strategies.id` row | populated by SDK UPSERT at boot from sources 1+3 | Runtime |

Sources 1+2 ship together in the overlay; sources 3+4 ship together in the
strategy repo. The runner overlays source 3 onto source 4 at boot
(`run.py:660-672`), so a drift in source 4 is silent in production but is
exactly the latent default the audit (AUD-040) warned about — any future
code path that reads `cfg.nui_strategy_id` before the overlay applies, or
a test fixture that loads the Config directly, will see the wrong value.

**CI gate:** `tests/test_w_strategy_id_agreement.py` (per plan §4.2.1 /
LD-18 (b)) parametrizes over `strategies.d/*.yml` and asserts sources
1-4 are identical for every overlay. First run was green for all 10
production overlays after the 2026-05-22 S1V12 default fix
(`s1_vd_v12_binance_nt` → `s1_vd_v12_bidir_binance_nt`).

The fifth source (PG row) is verified out-of-band by the audit
(`AUDIT_NT-V3_2026_05_20_VERIFIED.md:362-370`) and will move into a
testcontainers-based gate when LD-33 lands in Phase A.1.

### 4.2 Client order ID namespace (deployment-gated)

Every live/demo strategy must have a unique `order_id_tag` in its effective
runner config before deployment. NT-core client order IDs use this namespace
inside the generated format:

```
O-YYYYMMDD-HHMMSS-NT-<TAG>-<SEQ>
```

The 2026-07-15 hardening pass verified this for the six active deployed
strategies: `AT`, `N4`, `S3`, `S4`, `S5`, and `S8`. The runner also derives
tags for future `sNN_...` strategy ids from the leading slot token, but any new
nonstandard strategy id must still be checked for a unique explicit or derived
`order_id_tag` before deployment. Reject the deployment if the effective tag is
missing, duplicated, or falls back to the legacy shared `000` namespace.

---

## 5. Wiring the strategy as an overlay

Create `strategies.d/<alias>.yml`. The file name (minus `.yml`) becomes the
operator-facing alias used by `docker compose ... <alias>`. Make it lowercase
+ hyphenated (`my-btc-long.yml`, not `My_BTC_Long.yml`) — Compose service
names follow DNS rules.

A complete annotated overlay (this is the production-grade template, not the
minimum):

```yaml
# strategies.d/my-btc-long.yml
services:
  my-btc-long:                        # ← service name, also the docker compose alias
    image: ${NT_V3_RUNNER_IMAGE:-nt-v3-nautilus-runner:latest}
    container_name: nt-v3-my-btc-long
    restart: unless-stopped           # respawns on crash, NOT on clean exit
    networks: [nautilus-net, strategy-net]
    depends_on:
      postgres:
        condition: service_healthy

    command: >-
      python /app/strategies/run.py
      --config /app/strategies/MyBtcLong/my_btc_long.yaml
      # Mode flag intentionally omitted — STRATEGY_MODE env drives it.

    volumes:
      - ${STRATEGIES_DIR}:/app/strategies:ro    # YOUR strategy repo (read-only)
      - ./nui/sdk:/app/sdk:ro                   # platform SDK (read-only — DO NOT change)
      - ./logs/my-btc-long:/app/logs:rw         # writable log dir (created by setup-host-dirs.sh)

    tmpfs:
      - /tmp:size=64m                            # health-write file lives here
      - /app/nui_db:size=16m                     # SDK's local cache (ephemeral)

    environment:
      PYTHONPATH:              /app
      PYTHONUNBUFFERED:        "1"
      NAUTILUS_UI_STRATEGY_ID: my_btc_long       # MUST match nui.strategy_id in YAML
      STRATEGY_MODE:           ${BINANCE_MODE:-demo}
      POSTGRES_DSN_FILE:       /run/secrets/pg_dsn
      TRADING_OPS_DSN_FILE:    /run/secrets/trading_ops_dsn
      PG_MARKETDATA_DSN_FILE:  /run/secrets/pg_marketdata_dsn
      BINANCE_API_KEY_FILE:    /run/secrets/binance_api_key
      BINANCE_API_SECRET_FILE: /run/secrets/binance_api_secret

    secrets:
      - source: binance_${BINANCE_MODE:-demo}_api_key
        target: binance_api_key                  # strategy reads /run/secrets/binance_api_key
      - source: binance_${BINANCE_MODE:-demo}_api_secret
        target: binance_api_secret
      - pg_dsn
      - trading_ops_dsn
      - pg_marketdata_dsn
      - telegram_bot_token

    labels:
      nautilus.monitor:     "true"               # health-monitor + watchdog auto-discover
      nautilus.strategy_id: "my_btc_long"        # MUST match NAUTILUS_UI_STRATEGY_ID
      nautilus.venue:       "BINANCE"

    deploy:
      resources:
        limits:   { cpus: "1.5", memory: 2048M } # tighten in production once profiled
        reservations: { cpus: "0.25", memory: 256M }

    security_opt: [no-new-privileges:true]
    cap_drop:    [ALL]
    read_only:   true                            # rootfs read-only — only tmpfs + log mount writable

    healthcheck:
      # /tmp/<strategy_id>_health is a unix-timestamp file the SDK refreshes on every heartbeat.
      # 7200s = 2h TTL; the runner image's default is 9h to cover 8h funding cycles + buffer.
      test: ["CMD-SHELL", "python3 -c \"import time,pathlib; f=pathlib.Path('/tmp/my_btc_long_health'); assert f.exists() and (time.time()-float(f.read_text().strip()))<7200\""]
      interval: 15m
      start_period: 15m
      timeout: 10s
      retries: 3

    logging:
      driver: "json-file"
      options: { max-size: "20m", max-file: "5" }
```

Quick start with this overlay:

```bash
# Overlays are auto-included — no flags needed:
./scripts/start.sh

# Or explicit (debugging compose merge):
docker compose -f docker-compose.yml -f strategies.d/my-btc-long.yml up -d my-btc-long
```

---

## 6. Demo vs live trading — the BINANCE_MODE switch

Every overlay uses `binance_${BINANCE_MODE:-demo}_api_key` as its secret
source. Flipping `.env` rewires every strategy at once:

```bash
# .env
BINANCE_MODE=demo                  # paper trading, testnet keys
BINANCE_MODE=live                  # REAL FUNDS, live keys
BINANCE_FUTURES_API_BASE=https://demo-fapi.binance.com  # demo exchangeInfo
```

Keep `BINANCE_FUTURES_API_BASE` aligned with `BINANCE_MODE`. The
`instrument-provider` sidecar uses it for futures `/exchangeInfo`; if it reads
production rules while strategies execute against demo-futures, order sizes can
pass NT instrument rounding but fail at Binance with lot-size errors. For live
mode, set `BINANCE_FUTURES_API_BASE=https://fapi.binance.com`.

Apply by recreating the strategy containers:

```bash
docker compose -f docker-compose.yml -f strategies.d/my-btc-long.yml up -d --force-recreate my-btc-long
# or for all strategies at once:
./scripts/start.sh
```

**Partial rollout** (one strategy live, rest on demo) — hardcode the secret
source in that one overlay:

```yaml
secrets:
  - source: binance_live_api_key      # explicit, ignores BINANCE_MODE
    target: binance_api_key
  - source: binance_live_api_secret
    target: binance_api_secret
```

> **Production safety:** keep `BINANCE_MODE=demo` until you've validated the
> strategy on testnet for at least one week. The `${BINANCE_MODE:-demo}`
> default ensures a misconfigured deploy never accidentally trades live.

---

## 7. Multiple strategies

One overlay file per strategy. Strategies are independent — no orchestration
between them. The platform allocates one container, one log dir, one
`strategies` PG row, and one health record per overlay.

```bash
ls strategies.d/
# README.md
# ns4dca-ctl.yml
# s1-vd.yml
# at-v11.yml
# my-btc-long.yml
```

`./scripts/start.sh` automatically merges all `strategies.d/*.yml` files into
the compose command. Container names are unique because each overlay sets its
own `container_name:`.

---

## 8. Lifecycle commands

| Action | Command |
|---|---|
| Start one strategy | `docker compose -f docker-compose.yml -f strategies.d/<alias>.yml up -d <alias>` |
| Start all strategies (auto-discovers overlays) | `./scripts/start.sh` |
| Restart one strategy (no rebuild — picks up new code) | `docker compose -f docker-compose.yml -f strategies.d/<alias>.yml restart <alias>` |
| Stop gracefully (flushes positions if strategy supports it) | Send `stop` via dashboard or Telegram bot — strategy reads from PG `commands` and exits cleanly |
| Force-stop (stuck container) | `docker compose -f docker-compose.yml -f strategies.d/<alias>.yml stop <alias>` |
| Tail logs | `docker logs -f nt-v3-<alias>` |
| Remove a strategy entirely | Stop it, then `rm strategies.d/<alias>.yml` |

> The platform's docker-socket-proxy is in **lifecycle mode** (POST=1,
> ALLOW_RESTARTS=1, ALLOW_START=1, ALLOW_STOP=1, EXEC=0). The dashboard's
> Health-page restart/stop buttons go through this proxy and respect the
> same allow-list. Operators don't need any extra docker permissions.

---

## 9. Updating strategy code in production

`${STRATEGIES_DIR}` is bind-mounted **read-only but live**. Editing a `.py`
file on the host doesn't trigger a hot reload (Python only loads modules
once), but a container **restart** picks up the new code without an image
rebuild:

```bash
# 1. Edit your strategy code in ${STRATEGIES_DIR}/...
$EDITOR ${STRATEGIES_DIR}/MyBtcLong/MyBtcLong_NT.py

# 2. Restart just that strategy
docker compose -f docker-compose.yml -f strategies.d/my-btc-long.yml restart my-btc-long

# 3. Verify it picked up the new code
docker logs --tail 100 nt-v3-my-btc-long
```

YAML config changes (params, symbols, timeframes) follow the same restart-only
flow.

**Rolling back** is just a `git checkout` (or `git revert`) inside
`${STRATEGIES_DIR}` — that's the operator's own repo — followed by a restart.

> **What does NOT need a restart:** dashboard params (set via the UI), Risk
> state changes (`set_risk_state` command via Telegram or PG NOTIFY), and
> anything driven by the `commands` queue. The strategy reacts in real time.

---

## 10. Verifying a strategy is alive

After `./scripts/start.sh`:

```bash
# 1. Container running
docker ps --filter "label=nautilus.strategy_id=my_btc_long"
#   STATUS column should say "Up X minutes (healthy)"

# 2. Registered in PG (within ~30s of boot)
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT id, status, last_heartbeat FROM strategies WHERE id='my_btc_long';"
#   status='running', last_heartbeat within last 60s

# 3. Heartbeat ping
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT id, EXTRACT(EPOCH FROM NOW()-last_heartbeat) AS stale_seconds
     FROM strategies WHERE id='my_btc_long';"
#   stale_seconds < 90 (heartbeat interval is 30s by default)

# 4. Visible in dashboard
#   Open http://localhost:8095 → Strategies tab → your strategy listed

# 5. Streaming logs
docker logs -f --tail 50 nt-v3-my-btc-long
#   Should show on_bar, on_quote, signal evals — not stack traces
```

If all five pass, the strategy is fully wired.

---

## 11. Troubleshooting

### Symptom → fix table

| Symptom | Likely cause | Fix |
|---|---|---|
| Container in CrashLoopBackoff (restart count climbing every ~30s) | Import error in strategy code | `docker logs nt-v3-<alias>` — top of log shows the `ModuleNotFoundError` or `ImportError`. Most common: missing `_binance_error_classifier.py` in `${STRATEGIES_DIR}/` (every strategy that handles `OrderDenied` imports it). Copy the byte-identical file from your reference repo, then `docker restart`. |
| `on_start` runs, then container exits with code 0 (clean exit, no restart) | Strategy received a `stop` command from the dashboard / Telegram | Check `nui_audit_log`: `SELECT * FROM nui_audit_log WHERE strategy_id='<id>' ORDER BY ts DESC LIMIT 5;`. If user-initiated, that's expected. If unexpected, check `nui_commands` for who sent it. |
| Strategy registered but `last_heartbeat` is stale | Strategy crashed mid-loop without exiting; or PG NOTIFY connection lost | Tail logs for stack trace. If Postgres NOTIFY connection error, check `data pipeline` events in `notification_log` — the SDK auto-reconnects on read but a wedged write needs a restart. |
| Dashboard shows strategy in red, "stale heartbeat" alert | Same as above | Same as above |
| Telegram /status shows 0 positions even though strategy has open trades | `pg_live_trades.py` can't resolve the DSN | `docker exec nt-v3-telegram-relay env \| grep DSN` — must include either `TRADING_OPS_DSN_FILE=/run/secrets/trading_ops_dsn` (V3 native) or `TRADING_OPS_DSN=postgresql://...` (legacy). The fix is in `ops/telegram-relay/pg_live_trades.py:_read_dsn()` (commit 2a93d7c). |
| NUI or Telegram shows `unknown` / unpriced open PnL instead of a USDT value | `live_trades` has an open row but the bridge has not received a current mark for that instrument | Check NUI Data Flow Health and bridge logs for `supplemental PG-open mark price subscriptions`. After deploying bridge changes, restart the affected strategy container so `NUIBridgeActor` seeds cache-open plus PG-open mark subscriptions. |
| Telegram `/pnl` differs from NUI Portfolio PnL | One surface is using stale code, or some closed/open rows are unknown | Rebuild/recreate `manager` and `telegram-relay`, then compare `/pnl` against `live_trades`: closed rows require `pnl_usdt`; open rows require `current_price` and `upnl_usdt`. Unknown rows are intentionally excluded from known net and counted separately. |
| OrderDenied on every entry, no trade ever opens | Insufficient margin / wrong account type / symbol-rules violation | Tail logs — the classifier emits `OrderDenied (reason=...)`. For `INSUFFICIENT_MARGIN`, top up demo wallet via Binance.com → Demo Trading dashboard; for `INVALID_LOT_SIZE`, your `trade_size` doesn't match symbol step size. |
| `connection already closed` warnings flooding manager logs | SDK cached PG connection went stale | Already fixed in `nui/sdk/client.py:_conn_alive()` (commit 03bdd15) — pre-checks on every `_conn()` call. If you see this on a recent build, restart the manager: `docker compose restart manager`. |
| Strategy's bridge actor never publishes uPnL | `nautilus.monitor=true` label missing OR `NUIBridgeActor` not in `actors=[...]` of `TradingNodeConfig` | Check overlay labels first. Then check the strategy module's `TradingNodeConfig` block — `actors` must include an `ImportableActorConfig` for `nui_bridge_actor`. See `examples/minimal_strategy.py:357-385`. |
| Force-exit from dashboard does nothing | Strategy isn't draining `commands` queue | Strategy must call `_UI.check_commands()` on every bar/tick and dispatch via `_UI.handle_command()` — see `examples/minimal_strategy.py:198-205`. |
| Can't switch from demo to live — strategies still using demo URL | Forgot to recreate after `.env` change | `docker compose ... up -d --force-recreate <alias>` (a `restart` re-uses the same env). |
| Health-monitor flags strategy as "missing" but `docker ps` shows it running | Label mismatch — `nautilus.strategy_id` overlay label ≠ `nui.strategy_id` in YAML | Reconcile the three values: overlay `nautilus.strategy_id` label, overlay `NAUTILUS_UI_STRATEGY_ID` env, YAML `nui.strategy_id`. All three MUST match. |
| `read_only: true` causes runtime errors writing to `/app/...` | Strategy writes outside the explicitly-allowed mounts | The only writable paths are `/app/logs` (mount), `/tmp` (tmpfs), `/app/nui_db` (tmpfs). Move any file write into one of these. |

### Common log patterns

| Log line | What it means | Action |
|---|---|---|
| `RiskEngine: OrderDenied — INSUFFICIENT_MARGIN` | Order rejected before send | Top up wallet via Binance.com → Demo Trading (or live wallet for `BINANCE_MODE=live`). |
| `RiskEngine: OrderDenied — DUPLICATE_CLIENT_ID` | Strategy sent same `client_order_id` twice | Strategy is buggy — `client_order_id` must be unique. Check entry helper. |
| `OrderRejected — Reduce only order is rejected` | Trying to reduce a position that's already 0 | Position-state out of sync between strategy memory and exchange. Restart picks up fresh state. |
| `WS reconnected (attempt N)` | Binance websocket dropped, NT auto-reconnected | Informational — only worry if N keeps climbing without recovery. |
| `[NUI-BRIDGE] heartbeat failed: ...` | PG NOTIFY/connection issue | SDK auto-recovers; persistent → restart manager. |
| `Component XXX is not initialized` | Actor not registered before `start()` | Check `TradingNodeConfig.actors` list. |

### Where to look when nothing else helps

```bash
# Manager-side view of the strategy
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT * FROM strategies WHERE id='<id>';"
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT ts, level, message FROM nui_audit_log
    WHERE strategy_id='<id>' ORDER BY ts DESC LIMIT 20;"

# Pending commands the strategy hasn't processed
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  "SELECT * FROM nui_commands
    WHERE strategy_id='<id>' AND status='pending' ORDER BY id DESC LIMIT 10;"

# Strategy-side view (inside the container)
docker exec nt-v3-<alias> ls -lh /tmp/                 # health file should be < 90s old
docker exec nt-v3-<alias> cat /tmp/<id>_health         # unix timestamp
docker exec nt-v3-<alias> ls -lh /run/secrets/         # all expected secrets present + readable

# Resource pressure
docker stats --no-stream nt-v3-<alias>                 # CPU / RAM / IO
```

If you've exhausted the above, [TROUBLESHOOTING.md](TROUBLESHOOTING.md) has
the platform-wide reference, and the `runbooks` page in the dashboard ships
with built-in remediation cards.

---

## 12. Production hardening checklist

Before flipping a strategy to `BINANCE_MODE=live`:

- [ ] One full week of testnet runtime with no `CrashLoopBackoff` entries
- [ ] Heartbeat freshness < 90s sustained (check 24h history in dashboard)
- [ ] At least one round-trip force-exit from the dashboard succeeded
- [ ] Telegram /status returns the open positions you expect (means
      `pg_live_trades` is wired and DSN resolution works)
- [ ] `cpus:` and `memory:` limits in the overlay are profiled, not just the
      template default — `docker stats` over a session shows steady-state
      well under the cap
- [ ] Healthcheck TTL matches the strategy's bar period × 2 (1m bars → 7200s
      is plenty; 8h funding strategy → 9h TTL)
- [ ] `read_only: true` and `cap_drop: [ALL]` set
- [ ] Risk-state `set_risk_state` command tested (Telegram → halt → resume
      cycle)
- [ ] Position-recovery tested — kill the container mid-trade, restart,
      confirm position is reconciled (the `strategies.shared.position_recovery`
      module handles this if you import it)
- [ ] Effective `order_id_tag` is unique for the strategy and appears in the
      runner boot metadata / PG strategy metadata. The active six deployed
      strategies are verified as `AT`, `N4`, `S3`, `S4`, `S5`, and `S8`; future
      `sNN_...` strategies may derive a tag automatically, but nonstandard ids
      must be explicitly checked before deploy.
- [ ] Off-host backup of the `${STRATEGIES_DIR}` repo is current (it's
      operator-owned — NT-V3 won't back it up)

---

## 13. Two-deployment patterns

### Pattern A — single host, multiple strategies (default)

```
host
├── /opt/NT-V3/                    ← cloned platform repo
└── /opt/strategies/               ← STRATEGIES_DIR (separate git repo)
    ├── run.py
    ├── _binance_error_classifier.py
    ├── shared/
    └── MyStrategy/
```

`.env`: `STRATEGIES_DIR=/opt/strategies`. All strategies share the platform
postgres + manager.

### Pattern B — multiple isolated environments (testing + prod)

Use two clones of NT-V3 on different ports:

```bash
# /opt/nt-v3-prod/.env
NT_V3_MANAGER_PORT=8095
NT_V3_POSTGRES_PORT=5433
STRATEGIES_DIR=/opt/strategies-prod
BINANCE_MODE=live

# /opt/nt-v3-test/.env
NT_V3_MANAGER_PORT=8096
NT_V3_POSTGRES_PORT=5434
STRATEGIES_DIR=/opt/strategies-test
BINANCE_MODE=demo
```

Each is fully independent — separate PG, separate dashboard, separate
secrets. Useful for green/blue deploys or for keeping a permanent staging
environment alongside production.

> **Health-page container scoping (multi-deploy hosts):** the dashboard's
> `/api/v1/admin/containers` endpoint queries the host's Docker daemon
> via the docker-socket-proxy — the daemon shows every container on the
> machine. To prevent prod and test from leaking into each other's Health
> page, the manager **filters by Compose project label**: it auto-detects
> its own `com.docker.compose.project` value at first call and only
> returns containers carrying the same label. The compose project comes
> from the `name:` field at the top of [docker-compose.yml](../docker-compose.yml)
> — set it to a unique value per clone (e.g. `name: nt-v3-prod` and
> `name: nt-v3-test`). Each dashboard then sees only its own deployment.
>
> Restart/stop buttons inherit this scoping — clicking restart on a
> container from another deployment is impossible because it's not in
> the list.
>
> **Override** (single-host operator who wants to see everything in one
> dashboard): set `NT_V3_COMPOSE_PROJECT=` (empty string) in the manager
> service environment to disable the filter. The endpoint response always
> includes a `compose_project` field so the active scope is visible.

---

## 14. Reference — environment variables your strategy can read

The runner injects these into every container:

| Var | Source | Purpose |
|---|---|---|
| `NAUTILUS_UI_STRATEGY_ID` | overlay `environment:` | Unique strategy id (matches `nui.strategy_id` YAML field and `nautilus.strategy_id` label) |
| `STRATEGY_MODE` | overlay (defaults to `${BINANCE_MODE:-demo}`) | `demo` / `live` / `dry-run` |
| `POSTGRES_DSN_FILE` | overlay → `/run/secrets/pg_dsn` | Path to file holding the manager-pool DSN |
| `TRADING_OPS_DSN_FILE` | overlay → `/run/secrets/trading_ops_dsn` | Path to file holding the trading-ops DSN (writes to `nui_audit_log`, `nui_commands`) |
| `PG_MARKETDATA_DSN_FILE` | overlay → `/run/secrets/pg_marketdata_dsn` | Path to file holding the marketdata DSN (read-only candles + funding) |
| `BINANCE_API_KEY_FILE` | overlay → `/run/secrets/binance_api_key` | Path to file holding the Binance API key for the chosen mode |
| `BINANCE_API_SECRET_FILE` | overlay → `/run/secrets/binance_api_secret` | Path to file holding the Binance API secret for the chosen mode |
| `PYTHONPATH=/app` | runner image | Lets you `from sdk.client import NautilusUIClient` and `from strategies.shared import gates` |
| `PYTHONUNBUFFERED=1` | runner image | Logs flush immediately (visible via `docker logs -f`) |

**The `*_DSN_FILE` pattern**: NT-V3 always points env vars at file paths, not
DSN strings. Code reads the file content. This keeps the actual DSN out of
process listings and `docker inspect` output.

---

## 15. PG DSN access from strategy code (AUD-025 closure, 2026-05-25)

A canonical DSN resolver lives at [nui/sdk/dsn.py](../nui/sdk/dsn.py). NT-V3
mounts that directory into every strategy container as `/app/sdk:ro` via
the `volumes:` block in your overlay (see strategies.d/README.md
template). Inside a strategy you import it as:

```python
from sdk.dsn import resolve_dsn_or_none

dsn = resolve_dsn_or_none("strategy") or ""
if dsn:
    # use dsn with psycopg2.connect(...) etc.
    ...
```

The resolver returns the trading-PG DSN by checking, in order:

1. Fixed Docker secrets: `/run/secrets/pg_strategy_dsn`, `/run/secrets/pg_dsn`
2. Env `*_FILE` pointers: `POSTGRES_DSN_FILE` (set automatically by every
   strategy overlay)
3. Direct env values: `POSTGRES_DSN` (dev fallback)

Use `resolve_dsn_or_none(kind)` (returns `None` on miss, graceful-degrade)
or `resolve_dsn(kind)` (raises `DSNUnresolvedError` on miss, fail-fast).
The three valid `kind` values are:

| Kind | When to use |
|---|---|
| `"strategy"` | Strategy reading its own PG state, gates, regime, live_trades |
| `"trading_ops"` | Strategy writing operational events (rare from strategy code; usually only the SDK does this via `PgTradeWriter`) |
| `"marketdata"` | Strategy reading candles, funding, market caps, or other market-data tables |

Under current single-DB V3 topology all three kinds resolve to the same
`nt_trading` database; the `kind` parameter is forward-compatible for a
future marketdata split.

### Legacy `read_pg_dsn()` is still supported

Existing strategies use `from strategies.shared.universe_discovery import read_pg_dsn`.
That function still works — it's a thin wrapper that resolves the same DSN
chain as `resolve_dsn_or_none("strategy")`. New strategies should prefer
the canonical resolver because its `kind` parameter makes the intent
explicit. The legacy wrapper will be removed in a future cleanup PR.

### What a new strategy must do

**Nothing extra.** The overlay's `volumes:` block already mounts
`./nui/sdk:/app/sdk:ro` (see [strategies.d/README.md](../strategies.d/README.md))
and the platform's `docker-compose.yml` already mounts the `pg_dsn` secret +
sets `POSTGRES_DSN_FILE`. As long as your overlay follows the template,
`from sdk.dsn import resolve_dsn_or_none` works out of the box — no
Dockerfile edits, no secret-mount edits, no env-var additions.

If your strategy's PG read fails, see [TROUBLESHOOTING.md §17](TROUBLESHOOTING.md#17-dsn-resolution-failures).

---

## 16. Further reading

| For | Read |
|---|---|
| The 10-minute first-strategy walkthrough | [QUICKSTART.md §4.5](QUICKSTART.md) |
| Minimum viable overlay (copy-paste-able) | [strategies.d/README.md](../strategies.d/README.md) |
| Working strategy example with full SDK usage | [examples/minimal_strategy.py](../examples/minimal_strategy.py) |
| SDK API surface (every method available to strategies) | [SDK_INTEGRATION.md](SDK_INTEGRATION.md) |
| Bridge actor (uPnL streaming, risk-state commands) | `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` |
| Platform-wide troubleshooting | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| What credentials a fresh deploy needs | [QUICKSTART.md §4](QUICKSTART.md#step-4--generate-secrets--configure-inputs-510-min-one-time) |
| Operator day-2 playbook (backups, upgrades, restarts) | [OPERATIONS.md](sys_docs/OPERATIONS.md) |
| Architecture deep-dive (trust zones, network layout) | [ARCHITECTURE.md](sys_docs/ARCHITECTURE.md) |
