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

Single copy-paste block (no shell-escaping issues; pulls user/db straight from the running container's env):

```bash
docker exec -i nt-v3-postgres psql \
  -U "$(docker exec nt-v3-postgres printenv POSTGRES_USER)" \
  -d "$(docker exec nt-v3-postgres printenv POSTGRES_DB)" 2>&1 \
  | tee /tmp/dr_drill_pre.txt <<'SQL'
\dt
SELECT 'position'    AS tbl, count(*) FROM "position"
UNION ALL SELECT 'order',         count(*) FROM "order"
UNION ALL SELECT 'trade',         count(*) FROM trade
UNION ALL SELECT 'order_event',   count(*) FROM order_event
UNION ALL SELECT 'live_trades',   count(*) FROM live_trades
ORDER BY tbl;
SQL
```

(One Docker exec, one psql session, one heredoc — `position` and `order` are reserved words so the quotes around them are essential.)

Record the row counts. The DR restore must reach these (or higher, if trading happens during the drill — that's fine).

---

## 3. Phase 2 — pgBackRest restore + parallel PG container

The `pgbackrest-restore.sh` script restores into a host directory (`--target`); it does NOT manage container lifecycle. So Phase 2 is two steps: (a) restore the data dir, (b) spin up a parallel PG container pointing at it. Both are chained below.

The DR container uses the **same custom image** as live (`nt-v3-postgres:16-pgbr`) so the PG version, locale, and pgBackRest binary match exactly.

Single copy-paste block:

```bash
DR_PORT=5434
DR_NAME=nt-v3-postgres-dr
DR_DATA=/home/neelesh/NT-V3/data/pg-restore-dr-$(date +%s)

cd /home/neelesh/NT-V3 \
  && ./scripts/pgbackrest-restore.sh --target "$DR_DATA" 2>&1 \
       | tee /tmp/dr_drill_phase2_restore.txt \
  && docker run -d \
       --name "$DR_NAME" \
       --network nt-v3_nautilus-net \
       -p "$DR_PORT":5432 \
       -v "$DR_DATA":/var/lib/postgresql/data \
       -e POSTGRES_USER="$(docker exec nt-v3-postgres printenv POSTGRES_USER)" \
       -e POSTGRES_PASSWORD="$(docker exec nt-v3-postgres printenv POSTGRES_PASSWORD)" \
       -e POSTGRES_DB="$(docker exec nt-v3-postgres printenv POSTGRES_DB)" \
       nt-v3-postgres:16-pgbr 2>&1 \
       | tee /tmp/dr_drill_phase2_container.txt \
  && sleep 8 \
  && docker logs --since 30s "$DR_NAME" 2>&1 | grep -E 'database system is ready|listening on' | head -3 \
  && docker inspect "$DR_NAME" --format 'Status: {{.State.Status}} | Health: {{.State.Health.Status}}'
```

What each step does:
1. **`DR_PORT / DR_NAME / DR_DATA`** — three vars; data dir is timestamped so reruns don't collide
2. **`cd /home/neelesh/NT-V3`** — anchor cwd (the script + docker-compose network are repo-relative)
3. **`pgbackrest-restore.sh --target "$DR_DATA"`** — restores latest backup into the DR data dir; tee'd for the audit log
4. **`docker run -d ... nt-v3-postgres:16-pgbr`** — spins up a parallel PG container on port 5434, mounting the just-restored data dir; reuses the live PG's user/password/db env so `psql` from anywhere works the same as live
5. **`sleep 8`** — short wait for PG to finish opening sockets
6. **`docker logs ... grep`** — confirms `database system is ready to accept connections`
7. **`docker inspect`** — final status/health snapshot

**Pass criteria for Phase 2**:
- `pgbackrest-restore.sh` exits 0 (chain stops on failure thanks to `&&`)
- DR container reaches `Status: running` (Health may show `none` since `nt-v3-postgres:16-pgbr` has no healthcheck baked into the image; that's OK)
- `docker logs` shows `database system is ready to accept connections`
- All canonical tables exist (verified in Phase 3 below)

**If anything fails:**
- Restore failed → check `/tmp/dr_drill_phase2_restore.txt` for pgBackRest error; common cause is the cold-archive backup is missing or older than expected
- Container won't start → check `/tmp/dr_drill_phase2_container.txt` for image/mount/port errors; port 5434 may already be taken (try `DR_PORT=5435`)
- `database system is ready` not in logs → PG is still starting; wait 20s and retry the `docker logs` line

---

## 4. Phase 3 — Verify canonical row counts on DR vs live

Inside the DR container, PG listens on its default port 5432 (the 5434 is only the HOST-side mapping for external connections). So `psql` invoked via `docker exec` uses the default port — no `-p` flag needed.

Single copy-paste block (same shape as Phase 1):

```bash
DR_NAME=nt-v3-postgres-dr

docker exec -i "$DR_NAME" psql \
  -U "$(docker exec "$DR_NAME" printenv POSTGRES_USER)" \
  -d "$(docker exec "$DR_NAME" printenv POSTGRES_DB)" 2>&1 \
  | tee /tmp/dr_drill_post.txt <<'SQL'
\dt
SELECT 'position'    AS tbl, count(*) FROM "position"
UNION ALL SELECT 'order',         count(*) FROM "order"
UNION ALL SELECT 'trade',         count(*) FROM trade
UNION ALL SELECT 'order_event',   count(*) FROM order_event
UNION ALL SELECT 'live_trades',   count(*) FROM live_trades
ORDER BY tbl;
SQL

diff /tmp/dr_drill_pre.txt /tmp/dr_drill_post.txt | tee /tmp/dr_drill_diff.txt
```

**Pass criteria for Phase 3**:
- Row counts on DR match (or are close to) live
- Acceptable drift: + new rows from trading happening during the drill, never -

If counts differ negatively: pgBackRest restored an older snapshot. Either backup is stale (operational issue) or a recent table truncation happened. Investigate.

---

## 5. Phase 4 — Translator replay against DR (sanity test)

This is the load-bearing check: **can we rebuild canonical state from Redis stream replay alone?**

The translator container talks to PG over the docker network using the DR container's hostname (`nt-v3-postgres-dr`) on its INTERNAL port 5432 — not the 5434 host-side mapping. We use the **local** image (`nt-v3-cdc-translator:latest`), not GHCR, since the GHCR pipeline hasn't been triggered yet.

We reset all 4 strategy streams' consumer groups (`cdc-translator-dr`) to offset 0 so the replay rebuilds canonical state from the beginning. `XGROUP DESTROY` is wrapped in `|| true` so a non-existent group doesn't kill the chain.

Single copy-paste block:

```bash
DR_NAME=nt-v3-postgres-dr

docker run --rm -d \
  --name nt-v3-cdc-translator-dr \
  --network nt-v3-nautilus-net \
  -e POSTGRES_HOST="$DR_NAME" \
  -e POSTGRES_PORT=5432 \
  -e POSTGRES_USER="$(docker exec "$DR_NAME" printenv POSTGRES_USER)" \
  -e POSTGRES_DB="$(docker exec "$DR_NAME" printenv POSTGRES_DB)" \
  -e POSTGRES_PASSWORD="$(docker exec "$DR_NAME" printenv POSTGRES_PASSWORD)" \
  -e REDIS_HOST=nt-v3-redis \
  -e CDC_GROUP_NAME=cdc-translator-dr \
  nt-v3-cdc-translator:latest \
  && for stream in \
       trader-NS4DCA-CTL-BINANCE-NT:nautilus_msgbus \
       trader-S1-VD-BINANCE-NT:nautilus_msgbus \
       trader-S1-VD-V12-BIDIR-BINANCE-NT:nautilus_msgbus \
       trader-AT-V11-HO-BINANCE-NT:nautilus_msgbus; do \
       docker exec nt-v3-redis redis-cli XGROUP DESTROY "$stream" cdc-translator-dr 2>/dev/null || true; \
       docker exec nt-v3-redis redis-cli XGROUP CREATE "$stream" cdc-translator-dr 0 MKSTREAM; \
     done \
  && sleep 30 \
  && docker logs --since 60s nt-v3-cdc-translator-dr 2>&1 | grep -E '\[cdc\] batch' | tail -10
```

To watch the full replay live (don't paste this — it tails forever; run in a separate terminal):

```bash
docker logs --since 5m -f nt-v3-cdc-translator-dr 2>&1 | grep -E '\[cdc\] batch'
```

Pass criteria for Phase 4:

- Translator processes the entire backlog within 5 min (translator is idempotent: `ON CONFLICT DO NOTHING` for inserts, `DO UPDATE` for changes)
- `failed=0` throughout — any non-zero indicates a handler bug
- Final canonical row counts on DR ≥ pre-rehearsal counts (replay reproduces every event)

**Pass criteria for Phase 4**:
- Translator processes the entire backlog within 5 min (translator is idempotent; ON CONFLICT DO NOTHING / DO UPDATE)
- `failed=0` throughout
- Final canonical row counts on DR match (or exceed by replay-recreated rows) the originals

---

## 6. Phase 5 — Cleanup

The DR data dir was timestamped (`pg-restore-dr-<unix-ts>` under `data/`), so a glob is enough to clean up after this drill. Also tear down the per-stream Redis consumer groups created in Phase 4 so future drills start fresh.

Single copy-paste block:

```bash
DR_NAME=nt-v3-postgres-dr

docker stop nt-v3-cdc-translator-dr 2>/dev/null || true \
  && docker stop "$DR_NAME" 2>/dev/null || true \
  && docker rm "$DR_NAME" 2>/dev/null || true \
  && for stream in \
       trader-NS4DCA-CTL-BINANCE-NT:nautilus_msgbus \
       trader-S1-VD-BINANCE-NT:nautilus_msgbus \
       trader-S1-VD-V12-BIDIR-BINANCE-NT:nautilus_msgbus \
       trader-AT-V11-HO-BINANCE-NT:nautilus_msgbus; do \
       docker exec nt-v3-redis redis-cli XGROUP DESTROY "$stream" cdc-translator-dr 2>/dev/null || true; \
     done \
  && sudo rm -rf /home/neelesh/NT-V3/data/pg-restore-dr-* \
  && docker ps --format '{{.Names}}\t{{.Status}}' | grep -E 'nt-v3-' | head -10
```

The `sudo rm -rf` is needed because the data dir was created with `postgres` UID 70 inside the container, owned by that UID on the host. Live PG, translator, and the rest of the fleet are unaffected by the drill — the final `docker ps | grep nt-v3-` line confirms.

---

## 7. Pass/fail decision

DR drill PASSES `[3.1.16]` gate item if all four of:
1. ✅ pgBackRest restore produces a usable PG
2. ✅ Restored canonical row counts match live (modulo drift)
3. ✅ Translator replay succeeds against DR with `failed=0`
4. ✅ Live trading remained healthy throughout the drill

Document the outcome:

```bash
{ echo "## DR drill outcome";
  echo "Date:    $(date -u +%Y-%m-%d)";
  echo "Outcome: PASSED";
  echo "Notes:   pgBackRest restore + translator replay verified against DR-PG.";
  echo "         All canonical row counts ≥ live; failed=0 throughout replay.";
  echo "Operator: $(whoami)@$(hostname)";
  echo;
} | tee -a /home/neelesh/NT-V3/docs/_OPS_LOG.md
```

Then paste the same one-liner from `_OPS_LOG.md` into the `[3.1.16]` DRAFT entry's "Pending for finalization" → "DR drill" line in `CHANGELOG.md` before promoting DRAFT to SHIPPED.

If any check fails: do NOT promote `[3.1.16]` from DRAFT. Investigate the failure; fix; rerun. The gate is "DR is provably operational", not "DR was attempted."

---

## 8. Verification helper

`scripts/verify-dr-drill.sh` (next to this doc) automates §3 and §4 once §2 has run successfully. Run it as the last step before cleanup (§6):

```bash
cd /home/neelesh/NT-V3 && ./scripts/verify-dr-drill.sh --dr-name nt-v3-postgres-dr
```

To skip the translator-replay check (e.g., if you didn't run Phase 4):

```bash
cd /home/neelesh/NT-V3 && ./scripts/verify-dr-drill.sh --dr-name nt-v3-postgres-dr --skip-translator-replay
```

Exits 0 if all pass criteria are met; non-zero otherwise. Output goes to stdout — capture with `tee` if you want a permanent record:

```bash
cd /home/neelesh/NT-V3 \
  && ./scripts/verify-dr-drill.sh --dr-name nt-v3-postgres-dr 2>&1 \
       | tee /tmp/dr_drill_verify_$(date -u +%Y%m%dT%H%M%SZ).txt
```
