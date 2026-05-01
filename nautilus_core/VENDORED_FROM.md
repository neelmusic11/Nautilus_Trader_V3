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
| `03-native-report-adoption` | `nautilus_trader/live/execution_engine.py` | +94 | Active in production. Introduced 2026-04-29 in commit `9301bb8` ("Canonicalize NT core release-wheel pipeline") but not surfaced as a discrete patch until 2026-05-01 audit. Adds `_query_position_status_report_for_instrument` helper plus native-report adoption branches in `_process_cached_position_discrepancies` and `_process_venue_reported_positions`. Required for post-restart own-position recovery (AT-V11 self-heal). Identified as the cross-strategy phantom adoption vector for the 2026-05-01 incident; mitigated architecturally via log-truth (bridge L3 + central SDK L4) instead of being reverted. See [`PATCHES.md` §03](PATCHES.md). |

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

The runner image (`runner/Dockerfile`) builds the local vendored
`nautilus_core/` into a wheel and installs it into the strategy runtime by
default (`NT_CORE_BUILD_MODE=local`). CI also produces canonical wheels via
`runner/Dockerfile.ntcore-wheel` and bakes them into the GHCR-published
`nt-v3-nautilus-runner` image (`NT_CORE_BUILD_MODE=release-wheel`). The
manager image does NOT include `nautilus_trader` — manager talks to PG only.
See [docs/NAUTILUS_CORE.md](../docs/NAUTILUS_CORE.md) for the end-to-end
runner build/deploy flow.

## Support

Questions about NautilusTrader engine behavior itself (not NT-V3 integration)
should go to upstream channels:

- Docs: <https://nautilustrader.io/docs>
- GitHub: <https://github.com/nautechsystems/nautilus_trader/issues>
- Discord: <https://discord.gg/AUWVs3XaCS>
