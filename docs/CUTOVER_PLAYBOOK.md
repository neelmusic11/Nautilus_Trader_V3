# V2 → V3 Cutover Playbook

Step-by-step procedure for operators decommissioning a V2 deployment in
favor of V3. Read [MIGRATING_FROM_V2.md](MIGRATING_FROM_V2.md) first
(historical data import) — that's a prerequisite of this playbook.

## Cutover state machine

```
┌─────────────┐   migrate-v2-data.sh    ┌─────────────────┐
│ V2 only     │ ───────────────────►   │ V2 + V3 parallel │
└─────────────┘                         └─────────────────┘
                                                 │
                                                 │ ≥72h soak
                                                 ▼
                                         ┌─────────────────┐
                                         │ cutover-from-v2 │
                                         │   (gate: PASS)  │
                                         └─────────────────┘
                                                 │
                                                 │ decommission-v2
                                                 ▼
                                         ┌─────────────────┐
                                         │ V3 only         │
                                         └─────────────────┘
```

## Step 1 — Stand up V3 in parallel

Already done if you've followed [QUICKSTART.md](QUICKSTART.md). V3 runs
alongside V2 indefinitely; both can coexist on the same host.

## Step 2 — Backfill historical data into V3

```bash
./scripts/migrate-v2-data.sh --dry-run         # preview
./scripts/migrate-v2-data.sh                   # interactive run
```

Idempotent — re-run anytime. See
[MIGRATING_FROM_V2.md](MIGRATING_FROM_V2.md) for details.

## Step 3 — Soak

Run **V3 in production** for at least **72 hours** while V2 stays warm.
During soak, watch:

- `./scripts/daily-health.sh` daily output — strategy heartbeats,
  candle freshness, table growth match expectations
- `./scripts/security-audit.sh` — confirm zero unexpected docker.sock
  mounts, all containers hardened
- Telegram alerts (or `docker logs nt-v3-health-monitor`) — no
  unresolved CRITICAL alerts in the soak window
- V3 dashboard — strategies trading, equity curve advancing, no zombie
  positions

If anything goes wrong, you can fall back to V2 instantly because both
stacks are still running. Document any failures, fix in V3, restart soak.

## Step 4 — Run the cutover gate

```bash
./scripts/cutover-from-v2.sh
```

This is a **read-only check** that verifies:

| Check | What it gates |
|---|---|
| V3 platform health | postgres + manager + data-updater + health-monitor + proxy all healthy |
| V3 strategies (label-discovered) | every overlay's container is healthy |
| V3 candle freshness | 1h candles < 4h old (the strategy startup gate) |
| V2 ↔ V3 data parity | candles, funding_rates, market_caps in V3 match V2 within tolerance |
| Soak duration | manager up ≥ `SOAK_HOURS` hours (default 72) |

Exits non-zero if anything is off — proceed only on green.

To override the soak window during testing: `SOAK_HOURS=1 ./scripts/cutover-from-v2.sh`.

## Step 5 — Decommission V2

```bash
# Stops V2 containers gracefully (does not remove)
./scripts/decommission-v2.sh

# Stops + removes V2 containers
./scripts/decommission-v2.sh --remove

# Stops + removes V2 containers + V2-specific images
./scripts/decommission-v2.sh --remove-images
```

What it does:

1. Confirms with the operator (type `decommission`)
2. Takes a **final V2 PG dump** to `./backups/v2-final/v2-final-<UTC>.sql.gz`
3. Stops every V2 container (graceful, 30s timeout each)
4. Optionally removes containers (`--remove`) and/or images
   (`--remove-images`)
5. Records the decommission event in V3's `audit_log` table

V2 **volumes** (the actual data files) are intentionally left untouched.
After a comfortable additional waiting window (1–2 weeks of confident
V3 operation), the operator removes them manually:

```bash
docker volume ls | grep -E 'nautilus|v2'
docker volume rm <each-v2-volume>
```

## Step 6 — Archive the V2 repo

If V2 was a separate git repo / fork:

```bash
cd ~/v2-repo
git tag -a v2-final -m "Final V2 state at decommission $(date -u)"
git push --tags
# Mark archived on GitHub UI: Settings → Archive this repository
```

## Rollback during cutover

If `cutover-from-v2.sh` fails mid-process: nothing is changed yet, so
just re-run after fixing the issue.

If `decommission-v2.sh` was started but you change your mind before
`--remove`:

```bash
docker start <v2-container-name>
```

V2 containers come back to their pre-stop state because nothing
destructive (volume removal) happens until the operator does it
manually.

## Post-cutover checklist

- [ ] V3 dashboard reachable, healthy, strategies trading
- [ ] V3 candle freshness < 4h
- [ ] V3 strategy heartbeats all current
- [ ] Final V2 dump in `./backups/v2-final/` (size > 0)
- [ ] V3 `audit_log` has a `v2_decommissioned` row
- [ ] No V2 containers in `docker ps -a` (or only stopped ones if
      you ran without `--remove`)
- [ ] At least one V3 backup taken since cutover
- [ ] V2 volumes documented for later removal
