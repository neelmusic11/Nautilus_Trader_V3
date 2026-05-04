# DR Drill — Disaster Recovery against canonical schema

> **Audience**: operator (you) executing the disaster-recovery rehearsal.
>
> **Frequency**: required to close the `[3.1.16]` production-hardened gate; recommended quarterly thereafter.
>
> **Estimated wall time**: 4 hours (active operator attention) + 2 hours soak observation.
>
> **Scope**: validates pgBackRest restore + canonical NT-core schema reconstruction via translator replay. Does NOT touch live trading containers — DR is performed against a parallel PG instance.
>
> **Risk profile**: low (side-by-side test; live trading uninterrupted). Hard guardrail: at no point do you `DROP DATABASE` on the live PG.

---

## 1. Pre-flight

```bash
✅ Live fleet healthy (4 strategies running, lag=0, no -2015 errors)
✅ At least one full pgBackRest backup exists in cold archive
   ls -la backups/cold-archive/ | head -5
✅ Disk space: ≥10 GB free for the parallel restore
✅ Operator has 4 hours of uninterrupted time
✅ Live trading is in a "safe-to-observe" window
   (no high-volatility events, no manual restarts planned)
```

If anything is unchecked: defer.

---

## 2. Phase 1 — Inventory the canonical state on live PG

```bash
docker exec nt-v3-postgres bash -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "\dt" -c "SELECT count(*) FROM \"position\"" \
    -c "SELECT count(*) FROM \"order\"" \
    -c "SELECT count(*) FROM trade" \
    -c "SELECT count(*) FROM order_event" \
    -c "SELECT count(*) FROM live_trades"' \
  | tee /tmp/dr_drill_pre.txt
```

Record the row counts. The DR restore must reach these (or higher, if trading happens during the drill — that's fine).

---

## 3. Phase 2 — pgBackRest restore to a parallel container

```bash
# Choose a parallel port (5434 — adjust if taken)
DR_PORT=5434
DR_NAME=nt-v3-postgres-dr

# Restore from the latest pgBackRest backup into a parallel container.
# The script handles standing up the parallel PG, pointing it at a
# disposable data dir, and running pgbackrest restore.
./scripts/pgbackrest-restore.sh \
  --target-port "$DR_PORT" \
  --target-name "$DR_NAME" \
  --data-dir /tmp/dr-pgdata-$(date +%s) \
  | tee /tmp/dr_drill_phase2.txt

# Confirm the parallel PG is up
docker logs --since 1m "$DR_NAME" 2>&1 | grep -E 'database system is ready|listening on' | head -3
```

**Pass criteria for Phase 2**:
- pgbackrest-restore.sh exits 0
- DR container is healthy
- All canonical tables exist (run `\dt` in the parallel PG)

---

## 4. Phase 3 — Verify canonical row counts on DR vs live

```bash
DR_PORT=5434
DR_NAME=nt-v3-postgres-dr

docker exec "$DR_NAME" bash -c \
  'psql -p '"$DR_PORT"' -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "SELECT count(*) FROM \"position\"" \
    -c "SELECT count(*) FROM \"order\"" \
    -c "SELECT count(*) FROM trade" \
    -c "SELECT count(*) FROM order_event" \
    -c "SELECT count(*) FROM live_trades"' \
  | tee /tmp/dr_drill_post.txt

# Diff
diff /tmp/dr_drill_pre.txt /tmp/dr_drill_post.txt | tee /tmp/dr_drill_diff.txt
```

**Pass criteria for Phase 3**:
- Row counts on DR match (or are close to) live
- Acceptable drift: + new rows from trading happening during the drill, never -

If counts differ negatively: pgBackRest restored an older snapshot. Either backup is stale (operational issue) or a recent table truncation happened. Investigate.

---

## 5. Phase 4 — Translator replay against DR (sanity test)

This is the load-bearing check: **can we rebuild canonical state from Redis stream replay alone?**

```bash
# Start a temporary translator pointed at DR PG
docker run --rm -d \
  --name nt-v3-cdc-translator-dr \
  --network nt-v3_nautilus-net \
  -e POSTGRES_DSN_FILE=/run/secrets/pg_dsn \
  -e REDIS_HOST=nt-v3-redis \
  -e POSTGRES_PORT=$DR_PORT \
  -v /run/secrets:/run/secrets:ro \
  ghcr.io/neelmusic11/nt-v3-cdc-translator:latest

# Reset its consumer group to offset 0 so it replays from beginning
docker exec nt-v3-redis redis-cli \
  XGROUP DESTROY trader-NS4DCA-CTL-BINANCE-NT:nautilus_msgbus cdc-translator-dr
docker exec nt-v3-redis redis-cli \
  XGROUP CREATE trader-NS4DCA-CTL-BINANCE-NT:nautilus_msgbus cdc-translator-dr 0

# Watch replay progress
docker logs --since 5m -f nt-v3-cdc-translator-dr 2>&1 | grep -E '\[cdc\] batch'
```

**Pass criteria for Phase 4**:
- Translator processes the entire backlog within 5 min (translator is idempotent; ON CONFLICT DO NOTHING / DO UPDATE)
- `failed=0` throughout
- Final canonical row counts on DR match (or exceed by replay-recreated rows) the originals

---

## 6. Phase 5 — Cleanup

```bash
docker stop nt-v3-cdc-translator-dr
docker stop "$DR_NAME"
docker rm "$DR_NAME"
rm -rf /tmp/dr-pgdata-*  # disposable data dir from Phase 2

# Live PG and translator are unaffected by the drill.
docker ps | grep -E 'nt-v3-' | head  # confirm normal fleet still running
```

---

## 7. Pass/fail decision

DR drill PASSES `[3.1.16]` gate item if all four of:
1. ✅ pgBackRest restore produces a usable PG
2. ✅ Restored canonical row counts match live (modulo drift)
3. ✅ Translator replay succeeds against DR with `failed=0`
4. ✅ Live trading remained healthy throughout the drill

Document the outcome:
```bash
# Append to the [3.1.16] DRAFT entry under "Pending for finalization":
echo "DR drill: PASSED 2026-05-XX — pgBackRest + translator replay verified" \
  >> /tmp/dr_drill_outcome.md
```

If any check fails: do NOT promote `[3.1.16]` from DRAFT. Investigate the failure; fix; rerun. The gate is "DR is provably operational", not "DR was attempted."

---

## 8. Verification helper

`scripts/verify-dr-drill.sh` (next to this doc) automates §3, §4, and §6 once §2 has run successfully. Run it as the last step:

```bash
./scripts/verify-dr-drill.sh \
  --dr-port 5434 \
  --dr-name nt-v3-postgres-dr
```

It exits 0 if all pass criteria are met; non-zero otherwise.
