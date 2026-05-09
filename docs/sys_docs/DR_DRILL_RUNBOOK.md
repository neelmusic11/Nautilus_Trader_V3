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

Manual checklist:

- ✅ Live fleet healthy (4 strategies running, lag=0, no -2015 errors)
- ✅ Disk space: ≥10 GB free for the parallel restore
- ✅ Operator has 4 hours of uninterrupted time
- ✅ Live trading is in a "safe-to-observe" window (no high-volatility events, no manual restarts planned)

Backup-presence check (the pgBackRest repo is at `data/pgbackrest-repo/` — NOT `backups/cold-archive/`; the latter is `pg_dump` rolling backups, a separate tier):

```bash
docker exec -i nt-v3-postgres pgbackrest --stanza=nt-v3 info 2>&1 | head -30
```

Pass criteria: at least one `full backup` line with a recent timestamp.

If anything is unchecked or `pgbackrest info` shows no backups: defer.

---

## 2. Phase 1 — Inventory the canonical state on live PG

Single copy-paste block (no shell-escaping issues; pulls user/db straight from the running container's env):

```bash
docker exec -i nt-v3-postgres psql \
  -U "$(docker exec nt-v3-postgres printenv POSTGRES_USER)" \
  -d "$(docker exec nt-v3-postgres printenv POSTGRES_DB)" \
  <<'SQL' 2>&1 | tee /tmp/dr_drill_pre.txt
\dt
SELECT 'position'    AS tbl, count(*) FROM "position"
UNION ALL SELECT 'order',         count(*) FROM "order"
UNION ALL SELECT 'trade',         count(*) FROM trade
UNION ALL SELECT 'order_event',   count(*) FROM order_event
UNION ALL SELECT 'live_trades',   count(*) FROM live_trades
ORDER BY tbl;
SQL
```

> **Heredoc placement matters.** In a pipeline `cmd1 | cmd2 <<EOF`, bash binds the heredoc to the *last* command (`cmd2`), not the first. So `psql ... | tee FILE <<'SQL'` would attach the heredoc to `tee` — `psql` gets EOF immediately and runs nothing. Place the heredoc on `psql` *before* the `|`, as above.

Record the row counts. The DR restore must reach these (or higher, if trading happens during the drill — that's fine).

---

## 3. Phase 2 — pgBackRest restore + parallel PG container

The `pgbackrest-restore.sh` script restores into a host directory (`--target`); it does NOT manage container lifecycle. So Phase 2 is two steps: (a) restore the data dir, (b) spin up a parallel PG container pointing at it. Both are chained below.

The DR container uses the **same custom image** as live (`nt-v3-postgres:16-pgbr`) so the PG version, locale, and pgBackRest binary match exactly.

Single copy-paste block:

```bash
DR_PORT=5434
DR_NAME=nt-v3-postgres-dr
NT_V3=$(git rev-parse --show-toplevel)
DR_DATA="$NT_V3/data/pg-restore-dr-$(date +%s)"

cd "$NT_V3" \
  && ./scripts/pgbackrest-restore.sh --target "$DR_DATA" 2>&1 \
       | tee /tmp/dr_drill_phase2_restore.txt \
  && docker run --rm --user 70:70 \
       -v "$DR_DATA":/d \
       alpine:3 sh -c "sed -i '/^restore_command/d; /^recovery_target/d' /d/postgresql.auto.conf && touch /d/recovery.signal" \
  && docker run -d \
       --name "$DR_NAME" \
       --network nt-v3-nautilus-net \
       -p "$DR_PORT":5432 \
       -v "$DR_DATA":/var/lib/postgresql/data \
       -e POSTGRES_USER="$(docker exec nt-v3-postgres printenv POSTGRES_USER)" \
       -e POSTGRES_PASSWORD_FILE=/run/secrets/pg_password \
       -e POSTGRES_DB="$(docker exec nt-v3-postgres printenv POSTGRES_DB)" \
       -v "$NT_V3/secrets/pg_password.secret:/run/secrets/pg_password:ro" \
       nt-v3-postgres:16-pgbr 2>&1 \
       | tee /tmp/dr_drill_phase2_container.txt \
  && sleep 12 \
  && docker logs --since 30s "$DR_NAME" 2>&1 | grep -E 'database system is ready|archive recovery complete|listening on' | head -5 \
  && docker inspect "$DR_NAME" --format 'Status: {{.State.Status}} | Health: {{if .State.Health}}{{.State.Health.Status}}{{else}}none (image has no healthcheck — OK){{end}}'
```

What each step does:

1. **`DR_PORT / DR_NAME / DR_DATA`** — three vars; data dir is timestamped so reruns don't collide
2. **`cd "$NT_V3"`** — anchor cwd (script + docker-compose network are repo-relative; `NT_V3` was set above via `git rev-parse --show-toplevel`)
3. **`pgbackrest-restore.sh --target "$DR_DATA"`** — restores latest backup into the DR data dir; tee'd for audit log
4. **`docker run --rm alpine:3 sed ... + touch recovery.signal`** — strip `restore_command` from `postgresql.auto.conf` (writes `--pg1-path=/restore-target` and stanza `nt-v3` which exist only in the restore container, not in the DR container) and drop a `recovery.signal` so PG performs **immediate** crash recovery and finishes WAL replay locally. Without this step the DR PG aborts with `could not locate required checkpoint record`.
5. **`docker run -d ... nt-v3-postgres:16-pgbr`** — parallel PG on port 5434, mounting the restored+patched data dir
6. **`sleep 12`** — wait for archive recovery + socket open (slightly longer than naked startup because of crash-recovery)
7. **`docker logs ... grep`** — confirms `database system is ready to accept connections`
8. **`docker inspect`** — final status snapshot; the `{{if .State.Health}}` guard handles the no-healthcheck case cleanly

**Pass criteria for Phase 2**:

- `pgbackrest-restore.sh` exits 0 (chain stops on failure thanks to `&&`)
- DR container reaches `Status: running` (Health prints `none (image has no healthcheck — OK)` — that's correct, not an error)
- `docker logs` shows `database system is ready to accept connections`
- All canonical tables exist (verified in Phase 3 below)

**If anything fails**:

- Restore failed → check `/tmp/dr_drill_phase2_restore.txt` for pgBackRest error; if it says `no backup` you have no recoverable state
- DR container exits within seconds → check `docker logs nt-v3-postgres-dr` for `could not locate required checkpoint record` (means the `restore_command` strip step didn't run; verify Step 4 in the chain executed)
- Port 5434 taken → set `DR_PORT=5435` (or any free high port) at the top
- `database system is ready` not in logs → PG is still in archive recovery; wait 30s and retry the `docker logs` line

---

## 4. Phase 3 — Verify canonical row counts on DR vs live

Inside the DR container, PG listens on its default port 5432 (the 5434 is only the HOST-side mapping for external connections). So `psql` invoked via `docker exec` uses the default port — no `-p` flag needed.

Single copy-paste block (same shape as Phase 1 — heredoc on `psql`, not on `tee`):

```bash
DR_NAME=nt-v3-postgres-dr

docker exec -i "$DR_NAME" psql \
  -U "$(docker exec "$DR_NAME" printenv POSTGRES_USER)" \
  -d "$(docker exec "$DR_NAME" printenv POSTGRES_DB)" \
  <<'SQL' 2>&1 | tee /tmp/dr_drill_post.txt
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

NT_V3=$(git rev-parse --show-toplevel)
docker run --rm -d \
  --name nt-v3-cdc-translator-dr \
  --network nt-v3-nautilus-net \
  -e POSTGRES_HOST="$DR_NAME" \
  -e POSTGRES_PORT=5432 \
  -e POSTGRES_USERNAME="$(docker exec "$DR_NAME" printenv POSTGRES_USER)" \
  -e POSTGRES_DATABASE="$(docker exec "$DR_NAME" printenv POSTGRES_DB)" \
  -e POSTGRES_PASSWORD="$(cat "$NT_V3/secrets/pg_password.secret")" \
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
  && docker run --rm -v "$(git rev-parse --show-toplevel)/data:/d" alpine:3 \
       sh -c 'rm -rf /d/pg-restore-dr-*' \
  && docker ps --format '{{.Names}}\t{{.Status}}' | grep -E 'nt-v3-' | head -10
```

Why a chown-trick container instead of `sudo rm -rf`: the DR data dir was created with `postgres` UID 70 inside the container, owned by that UID on the host. Plain `rm` from the host (as user `neelesh`) gets EACCES. `sudo` works on most setups but **hangs silently** on hosts where sudo prompts for a password in a non-interactive shell. The throwaway alpine container has full FS access to the bind-mount and just deletes the dir cleanly. No password, no hang. Live PG, translator, and the rest of the fleet are unaffected by the drill — the final `docker ps | grep nt-v3-` line confirms.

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
} | tee -a "$(git rev-parse --show-toplevel)/docs/_archive/_OPS_LOG.md"
```

Then paste the same one-liner from `_OPS_LOG.md` into the `[3.1.16]` DRAFT entry's "Pending for finalization" → "DR drill" line in `CHANGELOG.md` before promoting DRAFT to SHIPPED.

If any check fails: do NOT promote `[3.1.16]` from DRAFT. Investigate the failure; fix; rerun. The gate is "DR is provably operational", not "DR was attempted."

---

## 8. Verification helper

`scripts/verify-dr-drill.sh` (next to this doc) automates §3 and §4 once §2 has run successfully. Run it as the last step before cleanup (§6):

```bash
cd "$(git rev-parse --show-toplevel)" && ./scripts/verify-dr-drill.sh --dr-name nt-v3-postgres-dr
```

To skip the translator-replay check (e.g., if you didn't run Phase 4):

```bash
cd "$(git rev-parse --show-toplevel)" && ./scripts/verify-dr-drill.sh --dr-name nt-v3-postgres-dr --skip-translator-replay
```

Exits 0 if all pass criteria are met; non-zero otherwise. Output goes to stdout — capture with `tee` if you want a permanent record:

```bash
cd "$(git rev-parse --show-toplevel)" \
  && ./scripts/verify-dr-drill.sh --dr-name nt-v3-postgres-dr 2>&1 \
       | tee /tmp/dr_drill_verify_$(date -u +%Y%m%dT%H%M%SZ).txt
```
