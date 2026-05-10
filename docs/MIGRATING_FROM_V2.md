# Migrating from V2 to V3

**DP-40 · INT-AUDIT-038**

This guide covers the complete V2→V3 migration for a single operator from first data import
through strategy go-live and V2 decommission. Follow sections in order.

For the exhaustive audit checklist (200+ items, tier-by-tier), see
[`MIGRATION/MASTER_CHECKLIST.md`](MIGRATION/MASTER_CHECKLIST.md).

> **V2 data is never auto-deleted.** All three migration scripts leave V2 volumes and
> databases intact so you can inspect or roll back at any stage.

---

## Section 1 — Overview

The V2→V3 migration runs in three phases:

| Phase | Script | What it does |
|-------|--------|--------------|
| 1 — Data import | `migrate-v2-data.sh` | Copies candles, funding rates, market caps from V2 PG into V3 PG. Strategy and trade tables are **not** migrated — they start fresh in V3. |
| 2 — Cutover gate | `cutover-from-v2.sh` | 5-point readiness check (container health, strategy overlays, candle freshness, data currency, soak hours). Must exit 0 before decommission. |
| 3 — Decommission | `decommission-v2.sh` | Stops V2 containers, dumps V2 PG to `backups/v2-final/`, optionally removes images. |

Strategies are deployed fresh in V3. V2 strategy positions close naturally or are
force-exited before decommission — there is no automated position migration.

---

## Section 2 — Pre-flight: Phase 1 — Data Import

Run this once after V3 is initially deployed and healthy. The script is **idempotent** —
safe to re-run if interrupted.

```bash
bash scripts/migrate-v2-data.sh
```

What it migrates:
- **Candles** — OHLCV data from V2's `candles` table into V3's `candles` table.
- **Funding rates** — V2 `funding_rates` → V3 `funding_rates`.
- **Market caps** — V2 `market_caps` → V3 `market_caps` (if present).

What it does **not** migrate:
- `live_trades`, `order_events`, `equity_snapshots` — all start fresh in V3.
- Strategy state (open positions, locks, commands) — strategies are re-deployed.

**Minimum soak before cutover:** Run V3 strategies in parallel with V2 for at least
**72 hours** before proceeding to Phase 2. This ensures V3 candle freshness, funding
rate coverage, and strategy health baselines are established.

---

## Section 3 — Cutover Gate: Phase 2

When V3 has been stable for ≥ 72 h, run the cutover gate:

```bash
bash scripts/cutover-from-v2.sh
```

The script checks 5 conditions and exits 0 only when all pass:

1. V3 containers healthy (`docker compose ps` — all services Up/healthy).
2. Strategy overlays confirmed — all V3 strategies active and reporting positions.
3. Candle freshness — most-recent candle for each instrument < 5 min old.
4. Data import currency — V3 funding rates within 1 h of V2.
5. Soak hours — V3 uptime meets the configured minimum (default 72 h).

If any check fails, the script prints the failing condition and exits 1. Fix the
issue and re-run. Do **not** proceed to decommission until exit 0.

---

## Section 4 — Decommission: Phase 3

After cutover gate passes:

```bash
# Dry-run first (shows what would happen, makes no changes)
bash scripts/decommission-v2.sh

# Full decommission — stops V2 containers, writes final dump
bash scripts/decommission-v2.sh --remove
```

`--remove` flag additionally removes V2 containers and images. V2 data **volumes are
left intact** in `./data/` for operator review.

What the script does:
1. Takes a final V2 PG dump to `backups/v2-final/v2_final_<timestamp>.dump`.
2. Stops all V2 Docker services (`docker compose -f docker-compose.v2.yml stop`).
3. With `--remove`: removes V2 containers and images.
4. Writes an audit log entry to V3's `nui_audit_log`.

After decommission, confirm:

```bash
ls backups/v2-final/              # final dump present
docker ps | grep nautilus         # V2 containers gone (if --remove used)
```

---

## Section 5 — Rollback

If V3 becomes unhealthy after cutover gate (Phase 2), before you have decommissioned V2:

```bash
# Re-start V2 containers (data was never modified)
docker compose -f docker-compose.v2.yml up -d

# V3 can remain running — both can operate in parallel during assessment.
# Strategies will resume from V2 when its containers are live.
```

If you have already run decommission (Phase 3) and need to recover V2:

```bash
# V2 volumes are intact — only containers/images were removed.
# Re-pull or rebuild V2 images, then restore from the final dump:
DUMP=$(ls -1t backups/v2-final/*.dump | head -1)
docker exec -i <v2-postgres-container> pg_restore -U nt_trading_ops \
    -d <v2-db> --clean --if-exists < "$DUMP"
docker compose -f docker-compose.v2.yml up -d
```

---

## Section 6 — Verification Checklist

Run these checks at each phase boundary:

```bash
# After migrate-v2-data.sh (Phase 1)
docker exec -i nt-v3-postgres psql -U nt_trading_ops -d nt_trading \
    -c "SELECT COUNT(*) FROM candles;"
# Expect: count matches or exceeds V2 candle count

# After cutover gate (Phase 2) — must exit 0
bash scripts/cutover-from-v2.sh

# After decommission (Phase 3)
ls backups/v2-final/              # final dump present
docker ps | grep nautilus         # V2 containers gone (if --remove used)

# V3 health post-decommission
bash scripts/smoke-test.sh
docker compose ps                 # all V3 services healthy
```

For the full 200+ item audit checklist, see
[`MIGRATION/MASTER_CHECKLIST.md`](MIGRATION/MASTER_CHECKLIST.md).
