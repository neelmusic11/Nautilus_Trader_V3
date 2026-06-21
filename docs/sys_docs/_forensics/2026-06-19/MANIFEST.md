# Forensic capture 2026-06-19 — pre-deploy (M-CL3 3g)

Read-only capture before the operator-authorized M-CL3 deploy (bring-down → build →
restart → live force_exit e2e). Captured by Claude (Phase 15 M-CL3 session).

## ⚠ DISCREPANCY — fleet is UP, not in the documented LD-RD-1 blackout
The memory + NT-V3 CLAUDE.md §6 describe **LD-RD-1 FULL BLACKOUT (fleet DOWN)**. Reality
at capture time: **5 strategy containers UP + healthy 2–3 days** (`docker_ps.txt`):
- S4 ralli-v1, S8 elliotv5ho-5m, S5 elliot-v5ho-30m, S6 at-v11-ho, S11 ns4dca-ctl.
- S2 (zvwap) and S3 (machete) are NOT running (5 of 7 runnable up).
All platform services UP (manager, postgres, redis, instrument-provider, data-updater,
health-monitor, backups, telegram-relay). So the deploy = bring down a **LIVE trading
fleet**, not a down one.

## Open positions at risk (`open_positions.txt`)
- **1 open: S11 ns4dca — RIF long, qty 987.012**, nt_position_id
  `RIFUSDT.BINANCE-Newstrategy4dcaCTL_NTStrategy-000`. (Demo account.)

## Live schema vs the deploy (`mcl3_schema_check.txt`)
- **init 48/49 NOT applied** — `nui_commands` has none of `lifecycle_state` /
  `target_position_ids` / `failure_stage` / `next_action`.
- **init 47 (SEC-007) NOT applied** — `nui_audit_log.hash_version` absent (only the v1
  `row_hash`). The deploy must apply init **47 + 48 + 49**.
- `nui_commands` is empty (`recent_commands.txt`).

## Running images (OLD — pre-Phase-15) (`image_versions.txt`)
- `nt-v3-manager:latest` f87660cbf967 (6 days) — no 3f reaper.
- `nt-v3-nautilus-runner:latest` 02a516f40bb0 (2 weeks) — no command-lifecycle code.
- Phase-15 is now on **origin/main** (NS `6e61477`, NT-V3 `4cb66c4`); images must be
  rebuilt from main to carry it.

## Deploy mechanics available (`deploy_scripts.txt`)
`scripts/`: `fleet-restart.sh` (sequential, rate-aware), `init-db.sh`,
`rearm-infra.sh` (destructive DB wipe+rebuild), `rearm-carried-table-column-diff.sh`,
`apply_pg_cluster_config.sh`, `sync_schema_migrations_checksums.sh`.
- init 47/48/49 are **additive** (new columns/tables) → can apply via `psql -f` without a
  wipe (preserves the RIF position + history). init 46 FK + init 47 SEC-007 carry
  per-file pre-apply checks + NOT VALID/VALIDATE live-apply runbooks (do NOT skip).
- `rearm-infra.sh` is destructive (wipes the DB) → would lose the open RIF row + all
  live_trades/audit history. Avoid unless a full Re-Arm is intended.
