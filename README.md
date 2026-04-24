# NT-V3

> Production-ready operations dashboard for [NautilusTrader](https://nautilustrader.io) —
> real-time P&L, risk monitoring, and remote command gateway via a React 18 web interface.

---

## What is this?

NT-V3 is a **self-hosted dashboard** for NautilusTrader crypto futures strategies.
It provides:

- **Live P&L** — positions update every 250 ms via Server-Sent Events
- **Risk circuit breaker** — armed/tripped states with portfolio-level stop
- **Remote commands** — force exit, modify stop, reduce position from the browser
- **Strategy management** — start/stop, heartbeat monitoring, orphan reconciliation
- **Analytics** — Sharpe, drawdown, daily/weekly PnL, equity curve
- **Python SDK** — automate any dashboard action from external scripts

The stack is two Docker containers (manager + postgres) plus your existing
NautilusTrader strategy processes.

**Where is the NUI (dashboard)?**

```
nui/
├── manager/       ← FastAPI backend (REST API + SSE stream)
│   └── static/v3/ ← React 18 frontend (JSX → precompiled JS)
└── sdk/
    └── client.py  ← Python SDK (wraps all REST endpoints)
```

---

## Quick start

```bash
git clone https://github.com/your-org/NT-V3.git
cd NT-V3
./scripts/bootstrap.sh        # install Docker (Linux)
./scripts/preflight.sh        # verify requirements
./scripts/init-secrets.sh     # generate JWT + postgres secrets
./scripts/start.sh            # pull images, build, start
```

Open **http://localhost:8095** → log in with the password from
`secrets/nautilus_ui_password.secret`.

Full walkthrough: [docs/QUICKSTART.md](docs/QUICKSTART.md)

---

## Requirements

| Requirement | Minimum |
|-------------|---------|
| OS | Ubuntu 20.04 / Debian 11 / Fedora 37 / macOS 13 / Windows 10 (WSL2) |
| Docker | 24+ with Compose plugin |
| Free disk | 20 GB |
| RAM | 4 GB |
| CPU | 2 cores |
| Port | 8095 (configurable via `.env`) |

---

## Documentation

| Document | Contents |
|----------|----------|
| [docs/QUICKSTART.md](docs/QUICKSTART.md) | 0 → running in 10 minutes |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Component map, data flows, trust zones |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Production deploy: TLS, reverse proxy, HA |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | Day-2 ops: runbooks, backups, upgrades |
| [docs/SDK_INTEGRATION.md](docs/SDK_INTEGRATION.md) | Python SDK + bridge actor guide |
| [docs/API.md](docs/API.md) | Full REST + SSE endpoint reference |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Symptom → fix reference |
| [docs/DOCKER_COMMANDS.md](docs/DOCKER_COMMANDS.md) | Docker / Compose quick reference |
| [docs/NAUTILUS_CORE.md](docs/NAUTILUS_CORE.md) | Vendored NT core: rationale + upgrade |

---

## Integration

### Connect your NautilusTrader strategy

Add `nui_bridge_actor.py` to your strategy's actors list:

```python
from shared.nui_bridge_actor import NuiBridgeActor, NuiBridgeActorConfig

bridge_config = NuiBridgeActorConfig(
    pg_dsn="postgresql://nautilus:password@localhost:5432/nautilus",
    strategy_id="my_strategy",
    heartbeat_interval_secs=30,
)

# Add to TradingNodeConfig:
node_config = TradingNodeConfig(
    actors=[bridge_config],
    ...
)
```

The bridge actor publishes live P&L, heartbeats, and risk state to the
dashboard via PostgreSQL NOTIFY. See [docs/SDK_INTEGRATION.md](docs/SDK_INTEGRATION.md).

### Automate with the Python SDK

```python
from nui.sdk.client import NTClient

client = NTClient(base_url="http://localhost:8095", password="your_password")

# Read state
strategies = client.list_strategies()
trades = client.get_trades("my_strategy-001")

# Issue commands
client.modify_stop("my_strategy-001", "trade_abc123", new_sl=42000.0)
client.force_exit("my_strategy-001", "trade_abc123")

# Stream events
for event_type, payload in client.stream_events():
    if event_type == "upnl_tick":
        print(payload["upnl_usdt"])
```

Full example: [examples/integration_example.py](examples/integration_example.py)  
Minimal runnable strategy: [examples/minimal_strategy.py](examples/minimal_strategy.py)

---

## Vendored NautilusTrader

This repo includes NautilusTrader **v1.224.0** in `nautilus_core/` (Python
source, no `.git`). Strategies install it via:

```bash
pip install -e ./nautilus_core
```

To check for and apply upstream updates:

```bash
./scripts/check-upstream.sh         # shows latest available version
./scripts/upgrade-nautilus-core.sh 1.225.0  # upgrades with auto-rollback
```

See [docs/NAUTILUS_CORE.md](docs/NAUTILUS_CORE.md) for details.

---

## Make targets

```bash
make start     # start the stack
make stop      # stop the stack (data preserved)
make restart   # stop + start
make status    # show container health
make logs      # tail all logs
make health    # GET /api/v1/admin/health
make smoke     # run smoke test suite
make build     # rebuild Docker images
make pg-backup # backup postgres
make pg-vacuum # VACUUM ANALYZE
make shell-manager   # bash shell in manager
make shell-postgres  # psql shell in postgres
```

---

## Project structure

```
NT-V3/
├── nui/                      ← Dashboard (manager + SDK)
├── strategy_actor/shared/    ← 22 shared Python modules including bridge actor
├── nautilus_core/            ← Vendored NautilusTrader 1.224.0
├── postgres/init/            ← 21 SQL migrations
├── scripts/                  ← Operational scripts
├── installer/                ← Cross-platform install wrappers
├── examples/                 ← integration_example.py, minimal_strategy.py
├── tests/                    ← pytest test suite
├── docs/                     ← All documentation
├── docker-compose.yml        ← Production stack
├── Makefile                  ← Operational shortcuts
└── VERSION                   ← 3.0.0
```

---

## License

NT-V3 is MIT licensed. See [LICENSE](LICENSE).

The vendored NautilusTrader core is LGPL-3.0. See `nautilus_core/LICENSE`.
