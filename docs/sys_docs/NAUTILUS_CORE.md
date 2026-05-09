# NautilusTrader Core — Vendoring, Integration, and Upgrade Guide

> This document covers: what is vendored, why it is vendored, how NT-V3
> integrates with it, and how to upgrade the vendored version safely.

---

## Table of Contents

1. [What is Vendored](#1-what-is-vendored)
2. [Why Vendored (not pip install)](#2-why-vendored-not-pip-install)
3. [How NT-V3 Uses the Core](#3-how-nt-v3-uses-the-core)
4. [Directory Structure](#4-directory-structure)
5. [Key Concepts for Strategy Developers](#5-key-concepts-for-strategy-developers)
6. [Checking the Current Version](#6-checking-the-current-version)
7. [Checking for Upstream Updates](#7-checking-for-upstream-updates)
8. [Upgrade Procedure](#8-upgrade-procedure)
9. [Manual Upgrade (fallback)](#9-manual-upgrade-fallback)
10. [Documentation](#10-documentation)

---

## 1. What is Vendored

The `nautilus_core/` directory contains **NautilusTrader v1.224.0** — the
**full upstream source tree** (Python + Rust crates + build system), without
its `.git` history. The local-build runner compiles the Rust extensions, so
both Python packages **and** Rust manifests/crates must be vendored.

```
nautilus_core/
├── nautilus_trader/          ← Python packages (actors, data, execution, …)
│   ├── common/
│   ├── core/
│   ├── data/
│   ├── execution/
│   ├── model/
│   ├── portfolio/
│   ├── risk/
│   ├── trading/
│   └── …
├── crates/                   ← Rust workspace crates (compiled into PyO3 ext)
├── Cargo.toml                ← Rust workspace manifest
├── Cargo.lock                ← Pinned Rust dependency graph
├── build.py                  ← Maturin/PyO3 build orchestrator
├── pyproject.toml            ← Original package metadata
├── rust-toolchain.toml       ← Pinned Rust toolchain
├── VERSION                   ← "1.224.0" (managed by NT-V3)
└── VENDORED_FROM.md          ← Provenance: source URL, commit hash, date
```

The strategy runner now builds and installs the vendored NT core from local
source by default. Strategies therefore get exactly the NT core version and fixes
that NT-V3 was tested against — not whatever `pip install nautilus-trader`
resolves to at build time.

---

## 2. Why Vendored (not pip install)

| Concern | Vendoring solution |
|---------|-------------------|
| PyPI releases lag behind bugfixes | Ship the exact tested commit |
| `pip install` output changes over time | Reproducible: same bytes every build |
| Rust extension binaries are pre-built in NT releases | Vendoring builds the local NT core inside the runner image so Python and Rust changes stay in sync |
| Network availability during image builds | Source is in the repo; no PyPI needed |
| Audit trail | `VENDORED_FROM.md` records source URL, commit, and date |

**Rust extensions:** the runner Docker build compiles and installs the local
vendored `nautilus_core/` from source into the runner image, so Python and Rust
changes ship together as one runtime artifact.

Vendor fallback still exists as an explicit emergency path, but it is not
feature-equivalent. Trusted runtimes are:

- `local` — local source build from vendored `nautilus_core/`
- `release-wheel` — CI-built canonical wheel from vendored `nautilus_core/`

In `vendor` mode the platform disables managed `reduce_position` and native
execution reconciliation.

---

## 3. How NT-V3 Uses the Core

NT-V3 manager **does not import NautilusTrader** directly. The manager is a
FastAPI process that reads from Postgres and issues pg_notify commands.

NautilusTrader is used by:

1. **Strategy processes** — which run inside separate containers and are
   not part of this repo. They import `nautilus_trader.*` normally.

2. **`nui_bridge_actor.py`** — which runs inside the strategy process and
   uses the NT Actor API to subscribe to events and issue commands.

3. **`nautilus_core/`** in NT-V3 is provided as a convenience for:
   - Strategy developers who want to develop strategies alongside the
     dashboard without a separate NT checkout.
   - Ensuring the `shared/` modules (which do import from `nautilus_trader`)
     are importable without a PyPI install.

```
Strategy runner image
  │
  ├── build local nautilus_core from this repo
  ├── install it into the runtime image during docker build
  └── run strategies against the exact vendored NT core
```

Two trusted runtime modes: `local` (shown above — builds from vendored
source at image-build time) and `release-wheel` (CI-built canonical wheel
from the same vendored source, downloaded into the runner image during
release builds). Both produce identical runtime behavior. `vendor` mode is
fail-soft fallback (managed reduce_position and native execution
reconciliation disabled).

> **Critical checkpoint:** if a user cannot use a trusted NT core runtime
> (`local` or `release-wheel`) and explicitly falls back to a vendor NT
> runtime, they must not expect managed `reduce_position` or native
> reconciliation to work. NT-V3 disables those workflows in vendor mode.

---

## 4. Directory Structure

Key paths within `nautilus_core/`:

| Path | Contents |
|------|----------|
| `nautilus_trader/common/actor.py` | `Actor` base class |
| `nautilus_trader/common/config.py` | Config base classes |
| `nautilus_trader/model/` | All domain model types (Order, Position, …) |
| `nautilus_trader/execution/` | OMS, ExecutionEngine |
| `nautilus_trader/risk/` | RiskEngine, circuit breakers |
| `nautilus_trader/data/` | DataEngine, DataClient |
| `nautilus_trader/trading/strategy.py` | `Strategy` base class |
| `nautilus_trader/backtest/` | BacktestEngine |
| `nautilus_trader/portfolio/` | Portfolio manager |
| `nautilus_trader/persistence/` | Parquet + DB adapters |
| `nautilus_trader/adapters/binance/` | Binance live adapter |

Full documentation is mirrored in `docs/nautilus_core_docs/`.

---

## 5. Key Concepts for Strategy Developers

### Actor vs Strategy

```python
from nautilus_trader.common.actor import Actor           # pure data/event actor
from nautilus_trader.trading.strategy import Strategy    # full trading strategy

# nui_bridge_actor inherits from Actor (no order submission of its own)
# Your strategy inherits from Strategy
```

### Message bus subscription

The Actor/Strategy uses `self.subscribe_*` methods to receive events:

```python
class MyActor(Actor):
    def on_start(self):
        self.subscribe_order_book_deltas(InstrumentId.from_str("BTC/USDT.BINANCE"))
        self.subscribe_trade_ticks(InstrumentId.from_str("BTC/USDT.BINANCE"))

    def on_order_book_delta(self, delta):
        ...   # called every time a delta arrives
```

### Config system

```python
from nautilus_trader.config import ActorConfig

class MyActorConfig(ActorConfig):
    instrument_id: str = "BTC/USDT.BINANCE"
    max_position_size: float = 1.0

# Pass to TradingNodeConfig:
node_config = TradingNodeConfig(
    actors=[MyActorConfig(instrument_id="BTC/USDT.BINANCE")]
)
```

### PostgreSQL cache backend

NautilusTrader persists all orders, positions, and fills to Postgres
automatically when configured with:

```python
from nautilus_trader.infrastructure import PostgresCacheDatabase

cache_db = PostgresCacheDatabase(
    host="localhost", port=5432,
    username="nautilus", password="...", database="nautilus"
)
```

NT-V3 manager reads from the same database. The `postgres/init/` SQL scripts
create NT-V3-specific tables alongside the NT-managed tables.

### Key model types

| Type | Import |
|------|--------|
| `InstrumentId` | `nautilus_trader.model.identifiers` |
| `Order`, `MarketOrder`, `LimitOrder` | `nautilus_trader.model.orders` |
| `Position` | `nautilus_trader.model.position` |
| `OrderFilled`, `OrderRejected` | `nautilus_trader.model.events` |
| `QuoteTick`, `TradeTick` | `nautilus_trader.model.data` |
| `Bar` | `nautilus_trader.model.data` |
| `Quantity`, `Price` | `nautilus_trader.model.objects` |

---

## 6. Checking the Current Version

```bash
cat nautilus_core/VERSION
# 1.224.0

cat nautilus_core/VENDORED_FROM.md
# Shows: source repository, git commit hash, date, and NT-V3 version that
# integrated it.
```

---

## 7. Checking for Upstream Updates

```bash
./scripts/check-upstream.sh
```

This script:
1. Reads `nautilus_core/VERSION`.
2. Queries the NautilusTrader GitHub API for the latest release tag.
3. Reports whether you are behind and what changed.

Example output:

```
Current vendored:  1.224.0
Latest upstream:   1.225.0

Changelog since 1.224.0:
  • Fix: Binance futures PnL calculation on partial fills
  • Feature: New RiskEngine circuit breaker levels
  • Breaking: ActorConfig.component_id renamed to actor_id

Run:  ./scripts/upgrade-nautilus-core.sh 1.225.0  to upgrade.
```

---

## 8. Upgrade Procedure

### Automated upgrade with auto-rollback

```bash
./scripts/upgrade-nautilus-core.sh 1.225.0
```

The script:

1. **Backs up** the current `nautilus_core/` to
   `.backups/nautilus_core-1.224.0-<timestamp>.tar.gz`.
2. **Shallow-clones** NautilusTrader at the target tag.
3. **Rsyncs** the new Python source over `nautilus_core/` (preserves
   `VERSION` and `VENDORED_FROM.md` temporarily).
4. **Updates** `nautilus_core/VERSION` and `VENDORED_FROM.md`.
5. **Rebuilds** the Docker images with the new source.
6. **Runs** `./scripts/smoke-test.sh`.
7. **Rolls back** automatically if smoke test fails — restores the backup
   and rebuilds with the previous version.

### On success

```
✓ Upgraded nautilus_core to 1.225.0
✓ Smoke test passed

  Commit with:
    git add nautilus_core/ nautilus_core/VERSION nautilus_core/VENDORED_FROM.md
    git commit -m "chore: upgrade nautilus_core to 1.225.0"
```

### On failure (auto-rollback)

```
✗ Smoke test failed after upgrade to 1.225.0.
  Rolled back to 1.224.0 automatically.
  Reason: [smoke test output]

  Investigate the breaking change before retrying.
```

---

## 9. Manual Upgrade (fallback)

Use this if the automated script fails or if you need to apply a specific
git commit rather than a release tag.

```bash
# 1. Backup current
tar czf .backups/nautilus_core-$(cat nautilus_core/VERSION)-manual.tar.gz \
    nautilus_core/

# 2. Clone target version
git clone --depth=1 --branch 1.225.0 \
    https://github.com/nautechsystems/nautilus_trader.git \
    /tmp/nautilus_trader_new

# 3. Remove .git history, keep source
rm -rf /tmp/nautilus_trader_new/.git

# 4. Overlay the WHOLE upstream tree (Python + Rust crates + build system).
#    The local-build runner compiles Rust extensions, so Cargo.toml,
#    Cargo.lock, crates/, build.py, rust-toolchain.toml, etc. MUST be
#    included. (Optional: --exclude tests/ examples/ if size matters.)
rsync -a --delete \
    --exclude 'VENDORED_FROM.md' \
    --exclude 'VERSION' \
    /tmp/nautilus_trader_new/ nautilus_core/

# 4a. Verify the Rust build inputs landed — the local build will fail
#     without these.
test -f nautilus_core/Cargo.toml || { echo "FAIL: Cargo.toml missing"; exit 1; }
test -f nautilus_core/Cargo.lock || { echo "FAIL: Cargo.lock missing"; exit 1; }
test -d nautilus_core/crates     || { echo "FAIL: crates/ missing";    exit 1; }

# 5. Update version tracking
echo "1.225.0" > nautilus_core/VERSION
cat > nautilus_core/VENDORED_FROM.md << 'EOF'
# Vendored NautilusTrader

Source: https://github.com/nautechsystems/nautilus_trader
Tag:    1.225.0
Date:   $(date -u +%Y-%m-%d)
EOF

# 6. Rebuild and test
docker compose build
./scripts/smoke-test.sh

# 7. If smoke test passes, commit
git add nautilus_core/
git commit -m "chore: upgrade nautilus_core to 1.225.0 (manual)"

# 8. Clean up
rm -rf /tmp/nautilus_trader_new
```

---

## 10. Documentation

Full NautilusTrader documentation is mirrored in `docs/nautilus_core_docs/`:

```
docs/nautilus_core_docs/
├── getting_started/      ← Installation and quickstart
├── concepts/             ← Core concepts (actors, strategies, data, …)
├── api_reference/        ← Full API reference (all classes and methods)
├── developer_guide/      ← Contributing, testing, building Rust extensions
└── dev_templates/        ← Strategy and actor templates
```

Key files to read first:

| File | Topic |
|------|-------|
| `concepts/architecture.md` | NT component topology |
| `concepts/actors.md` | Actor lifecycle and message bus |
| `concepts/strategies.md` | Strategy lifecycle |
| `concepts/orders.md` | Order types and states |
| `concepts/risk.md` | Risk engine and circuit breakers |
| `api_reference/actor.md` | Actor class full API |
| `api_reference/strategy.md` | Strategy class full API |
| `getting_started/installation.md` | Environment setup |

Online documentation: https://nautilustrader.io/docs/

---

## Version compatibility matrix

| NT-V3 version | Vendored NT core | Python | Postgres |
|---------------|-----------------|--------|----------|
| 3.0.0 | 1.224.0 | 3.12+ | 16 |

When upgrading NT core, verify the Python and Postgres version requirements
in `nautilus_core/pyproject.toml` did not change.
