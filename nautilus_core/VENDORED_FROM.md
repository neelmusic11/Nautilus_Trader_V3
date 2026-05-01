# Vendored from nautechsystems/nautilus_trader

This directory is a **source-only vendored copy** of the NautilusTrader engine.
The upstream `.git/` has been stripped — this is a snapshot, not a working git
tree. If you need git history, clone the upstream repo separately.

## Provenance

| Field | Value |
|-------|-------|
| Upstream | <https://github.com/nautechsystems/nautilus_trader> |
| Version  | **1.224.0** |
| Upstream tag | `v1.224.0` |
| Upstream commit SHA | `076fe374f769ab65654aa5d472f8970ae47607eb` |
| Vendored on | 2026-04-24 |
| Vendored into NT-V3 at | `nautilus_core/` |
| License | LGPL-3.0 (see `LICENSE` in this directory) |

## Modifications from upstream

This vendored copy carries **two out-of-tree patches** versus pristine
`v1.224.0`. See [`PATCHES.md`](PATCHES.md) for the full audit, rationale,
and forward-port plan.

| Patch | Files touched | Lines | Status |
|-------|---------------|------:|--------|
| `01-spot-wallet-position-reports` | `nautilus_trader/adapters/binance/spot/execution.py`, `crates/adapters/binance/src/spot/execution.rs` | +359 | Active in production; required for SPOT reconciliation. Includes stablecoin-base filter (2026-05-01). |
| `02-filter-position-reports-end-to-end` | `nautilus_trader/live/execution_engine.py` | +24 | **PENDING REVERT (2026-05-01).** Shipped 2026-05-01 (commit `5d252e0`) but introduced a regression on at-v11-ho — closed AT_V11's legitimate DOGE-PERP position because the gate prevented post-restart venue-to-cache rediscovery. Replaced by a log-truth bridge filter + existing central SDK API. See [`PATCHES.md`](PATCHES.md) and [`docs/LOG_TRUTH_MIGRATION_PLAN.md`](../docs/LOG_TRUTH_MIGRATION_PLAN.md). After the revert ships in `[3.1.10]`, this row will be removed. |

Pristine v1.224.0 returns empty for `_get_binance_position_status_reports`
on SPOT accounts (upstream design treats spot balances as cash, not
positions). NT-V3 strategies require venue position truth for spot, so the
patch implements wallet-balance → `PositionStatusReport` synthesis. The
patch has known gaps that are mitigated by the bridge (`live_trades`
projection filters); see `PATCHES.md` for the full chain and remaining
tech debt.

## Upgrading to a newer NautilusTrader release

Run the upgrade script from the repo root:

```bash
# Check for newer releases
./scripts/check-nautilus-updates.sh

# Upgrade to a specific version (auto-backup, test, rollback on failure)
./scripts/upgrade-nautilus-core.sh 1.225.0

# Or upgrade to the latest stable release
./scripts/upgrade-nautilus-core.sh
```

The upgrade script:

1. Snapshots the current `nautilus_core/` to `.backups/nautilus_core-<version>-<ts>.tar.gz`
2. Shallow-clones the target tag from upstream
3. Strips the inner `.git/` and rsyncs into `nautilus_core/` (atomic overwrite)
4. Updates `nautilus_core/VERSION` and `nui/manager/requirements.txt`
5. Rebuilds the manager Docker image
6. Runs `scripts/smoke-test.sh`
7. On failure: auto-rollback from the backup tarball
8. Creates a commit `chore(nautilus_core): upgrade <old> → <new>` for you to review

## Building from vendored source

The manager's Dockerfile builds an image that installs the Python wheel built
from this source tree via `pip install -e ./nautilus_core`. This compiles the
Rust components on first build — expect ~5-10 minutes on the first image
build, cached thereafter.

If the Rust toolchain is unavailable on your build host, the Dockerfile falls
back to `pip install nautilus-trader==1.224.0` from PyPI (pure Python wheel
build).

## Support

Questions about NautilusTrader engine behavior itself (not NT-V3 integration)
should go to upstream channels:

- Docs: <https://nautilustrader.io/docs>
- GitHub: <https://github.com/nautechsystems/nautilus_trader/issues>
- Discord: <https://discord.gg/AUWVs3XaCS>
