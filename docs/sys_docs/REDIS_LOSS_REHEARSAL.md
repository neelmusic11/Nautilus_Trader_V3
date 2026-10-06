# Redis-Loss Recovery Rehearsal

> **Audience**: operator (you) executing the rehearsal.
>
> **Frequency**: required to close the `[3.1.16]` production-hardened gate; recommended annually thereafter.
>
> **Estimated wall time**: 2 hours (active operator) + 30 min observation.
>
> **Scope**: validates that NT-V3 strategies survive a transient Redis outage gracefully. Redis is the WS-3 Option E MessageBus; if it dies, strategies should buffer events in-memory until it returns, and the CDC translator should resume from the right offset on reconnection.
>
> **Risk profile**: medium. Stopping `nt-v3-redis` halts MessageBus event publication for ALL 4 strategies temporarily. Trading itself does NOT stop (strategies trade via NT-core's HTTP exec client, not via Redis), but observability + canonical schema lag for the duration. Rehearse during a quiet trading window.

---

## Automatic AOF startup recovery

Redis starts through `ops/redis/redis-safe-start.sh`. Before launching the
server, the guard validates the complete Redis 7 multipart AOF manifest with
the checker from the same pinned Redis image.

- A valid AOF starts normally.
- One malformed terminal tail in the final incremental AOF may be repaired
  automatically only when Redis reports an exact last-good byte boundary and
  the discarded tail is at most 1 MiB.
- Before repair, every manifest-referenced AOF file is copied to
  `data/redis/aof-recovery/<UTC>-<pid>/` with `SHA256SUMS`.
- Base-RDB corruption, multiple invalid files, unsafe manifest paths,
  non-terminal damage, or an oversized tail fails closed without modifying
  the AOF.
- Corruption that requires an operator holds the container in a stable
  unhealthy state instead of exiting, preventing an unbounded crash-loop
  while preserving `unless-stopped` reboot recovery.

After an automatic repair, preserve the recovery directory for incident
analysis and run the post-recovery checks in Phases 5–7 below. Do not delete
the recovery evidence until PostgreSQL canonical state and venue state agree.

---

## 1. Pre-flight

Manual checklist (operator confirms each):

- ✅ Live fleet healthy (4 strategies running, lag=0, no -2015 / -1022)
- ✅ All open positions are in known-good state
- ✅ No high-volatility events in the next 2 hours
- ✅ Operator has 2 hours of uninterrupted attention
- ✅ Telegram alerts are wired and you'll see them fire (this rehearsal SHOULD trigger lag alerts; that proves alerts work)

Open-position check (single copy-paste, heredoc avoids quote-escaping):

```bash
docker exec -i nt-v3-postgres psql \
  -U "$(docker exec nt-v3-postgres printenv POSTGRES_USER)" \
  -d "$(docker exec nt-v3-postgres printenv POSTGRES_DB)" <<'SQL'
SELECT strategy_id, count(*) AS open_rows
FROM live_trades
WHERE status = 'open'
GROUP BY 1
ORDER BY 1;
SQL
```

---

## 2. Phase 1 — Snapshot baseline

Captures all 4 stream lengths + Redis memory + translator-heartbeat count in one block:

```bash
{ echo "=== ts: $(date -u +%Y-%m-%dT%H:%M:%SZ) ===";
  echo "--- stream lengths ---";
  for stream in \
    trader-NS4DCA-CTL-BINANCE-NT:nautilus_msgbus \
    trader-S1-VD-BINANCE-NT:nautilus_msgbus \
    trader-S1-VD-V12-BIDIR-BINANCE-NT:nautilus_msgbus \
    trader-AT-V11-HO-BINANCE-NT:nautilus_msgbus; do
      printf "  %-50s xlen=%s\n" "$stream" \
        "$(docker exec nt-v3-redis redis-cli XLEN "$stream")";
  done;
  echo "--- redis memory ---";
  docker exec nt-v3-redis redis-cli INFO memory | grep -E 'used_memory_dataset|used_memory_human';
  echo "--- translator heartbeat ---";
  echo "  failed=0 lines in last 1m: $(docker logs --since 1m nt-v3-cdc-translator 2>&1 | grep -c 'failed=0')";
  echo "  failed>0 lines in last 1m: $(docker logs --since 1m nt-v3-cdc-translator 2>&1 | grep -cE 'failed=[1-9]')";
} | tee /tmp/redis_loss_pre.txt
```

Pass criteria for Phase 1 (baseline must be clean before starting):

- All 4 stream xlen values are non-zero
- Translator `failed=0` count is high (≥30 over 1 min ≈ 1+/sec)
- Translator `failed>0` count is exactly 0

---

## 3. Phase 2 — Stop Redis (the outage)

Single block: stop Redis, wait for graceful shutdown to complete, snapshot strategy + crash-signature state. `docker stop` waits up to 10s for SIGTERM cleanup; we add 5s after for handlers to settle.

```bash
{ date -u "+stop_at  %Y-%m-%dT%H:%M:%SZ";
  docker stop nt-v3-redis 2>&1 | sed 's/^/  stop: /';
  date -u "+stopped  %Y-%m-%dT%H:%M:%SZ";
  sleep 5;
  echo "--- strategy status (5s after stop) ---";
  for c in nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho; do
    printf "  %-26s %s\n" "$c" \
      "$(docker inspect $c --format '{{.State.Status}}/{{.State.Health.Status}}')";
  done;
  echo "--- crash signatures (last 30s, should be empty) ---";
  for c in nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho; do
    hits=$(docker logs --since 30s $c 2>&1 | grep -ciE 'panic|fatal|unhandled|crash');
    printf "  %-26s panic_hits=%s\n" "$c" "$hits";
  done;
} | tee /tmp/redis_loss_outage.txt
```

**Pass criteria for Phase 2**:

- All 4 strategies stay `running/healthy` (NOT crashed, NOT restarting — `Restarting` status is a regression)
- All 4 `panic_hits` are 0 (`MessageBus publish failed` WARN lines are expected and not counted as panics)

If any strategy crashed: **abort the rehearsal immediately**:

```bash
docker start nt-v3-redis && \
  for c in nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho; do
    docker inspect $c --format "{{.Name}} {{.State.Status}}";
  done
```

Then investigate before retrying.

---

## 4. Phase 3 — Hold the outage (30 seconds)

Wait 30 seconds. Translator is offline (consumer can't read from a dead Redis), strategies are buffering MessageBus events in-memory. Single block performs the wait + observation snapshot:

```bash
{ echo "=== holding outage 30s ===";
  sleep 30;
  echo "--- translator state (last 30s) ---";
  docker inspect nt-v3-cdc-translator --format '  status={{.State.Status}}/{{.State.Health.Status}}';
  docker logs --since 30s nt-v3-cdc-translator 2>&1 | tail -5 | sed 's/^/  /';
  echo "--- strategy MessageBus signals (last 30s) ---";
  for c in nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho; do
    publish_failed=$(docker logs --since 30s $c 2>&1 | grep -c 'MessageBus publish failed');
    panic_hits=$(docker logs --since 30s $c 2>&1 | grep -ciE 'panic|fatal|unhandled');
    printf "  %-26s publish_failed=%-5s panic_hits=%s\n" "$c" "$publish_failed" "$panic_hits";
  done;
} | tee -a /tmp/redis_loss_outage.txt
```

**Pass criteria for Phase 3**:

- Translator container `status=running` (connection-retry mode; no panic)
- All 4 strategies `panic_hits=0`
- `publish_failed` count grows on each strategy (proves they're trying and Redis is genuinely down — counter-intuitive but the right signal)

---

## 5. Phase 4 — Restart Redis (recovery)

Single block: start Redis, wait for full reconnect cascade, snapshot recovery state.

```bash
{ date -u "+restart_at %Y-%m-%dT%H:%M:%SZ";
  docker start nt-v3-redis 2>&1 | sed 's/^/  start: /';
  sleep 10;
  echo "--- redis ready ---";
  docker logs --since 30s nt-v3-redis 2>&1 | grep -i 'ready to accept' | tail -1 | sed 's/^/  /';
  echo "--- translator reconnect (last 30s) ---";
  docker logs --since 30s nt-v3-cdc-translator 2>&1 | grep -E 'connected|XREAD|cdc.*batch' | tail -5 | sed 's/^/  /';
  sleep 30;
  echo "--- strategy publish_failed deltas (early vs +30s after start) ---";
  for c in nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho; do
    early=$(docker logs --since 1m  $c 2>&1 | grep -c 'MessageBus publish failed');
    recent=$(docker logs --since 30s $c 2>&1 | grep -c 'MessageBus publish failed');
    printf "  %-26s last_1m_total=%-5s last_30s=%s\n" "$c" "$early" "$recent";
  done;
} | tee -a /tmp/redis_loss_outage.txt
```

**Pass criteria for Phase 4**:

- Redis log contains `Ready to accept connections` (proves clean start)
- Translator log contains a fresh `[cdc] batch ack=N failed=0` line within 30s of restart
- Per strategy: `last_30s` count of `MessageBus publish failed` is 0 (proves strategies have reconnected)

---

## 6. Phase 5 — Verify canonical state caught up

Single block: wait for backlog drain, snapshot translator + canonical state, diff against Phase 1 baseline. Uses heredoc for psql to avoid quote-escaping issues.

```bash
{ echo "=== draining backlog (sleep 180s) ===";
  sleep 180;
  echo "--- translator last 30s ---";
  docker logs --since 30s nt-v3-cdc-translator 2>&1 | grep '\[cdc\] batch' | tail -5 | sed 's/^/  /';
  echo "--- failed counter sums (last 5m) ---";
  acked_5m=$(docker logs --since 5m nt-v3-cdc-translator 2>&1 | grep -oE 'acked=[0-9]+'  | awk -F= '{s+=$2} END{print s+0}');
  failed_5m=$(docker logs --since 5m nt-v3-cdc-translator 2>&1 | grep -oE 'failed=[0-9]+' | awk -F= '{s+=$2} END{print s+0}');
  echo "  acked=$acked_5m failed=$failed_5m";
  echo "--- canonical row counts ---";
  docker exec -i nt-v3-postgres psql \
    -U "$(docker exec nt-v3-postgres printenv POSTGRES_USER)" \
    -d "$(docker exec nt-v3-postgres printenv POSTGRES_DB)" <<'SQL'
SELECT 'position'    AS tbl, count(*) FROM "position"
UNION ALL SELECT 'order',         count(*) FROM "order"
UNION ALL SELECT 'trade',         count(*) FROM trade
UNION ALL SELECT 'order_event',   count(*) FROM order_event
UNION ALL SELECT 'live_trades',   count(*) FROM live_trades
ORDER BY tbl;
SQL
} | tee /tmp/redis_loss_post.txt
```

Then compare against the pre-snapshot:

```bash
diff /tmp/redis_loss_pre.txt /tmp/redis_loss_post.txt | tee /tmp/redis_loss_diff.txt
```

**Pass criteria for Phase 5**:

- `failed=0` over 5m (no handler errors during recovery — `failed_5m=0` exactly)
- Canonical row counts on `/tmp/redis_loss_post.txt` ≥ corresponding values on `/tmp/redis_loss_pre.txt` (replay never loses rows)
- Telegram lag alert fired during outage AND recovered after — proves alerting works (verify on your phone)
- Health-monitor's `[cdc.lag]` log line shows `lag=0` for all 4 streams within 5 min of Redis restart:

```bash
docker logs --since 5m nt-v3-health-monitor 2>&1 | grep '\[cdc.lag\]' | tail -5
```

---

## 7. Phase 6 — Bridge↔canonical reconciliation check

The fix shipped in `[3.1.16]` (NT-V3 `5fc88b6` + Strategies `d5a6f44`) handles the case where a `PositionClosed` fires while bridge is unreachable. Verify with a single heredoc query — should return ZERO rows.

```bash
docker exec -i nt-v3-postgres psql \
  -U "$(docker exec nt-v3-postgres printenv POSTGRES_USER)" \
  -d "$(docker exec nt-v3-postgres printenv POSTGRES_DB)" <<'SQL'
SELECT wt.id, wt.symbol, wt.status,
       c.signed_qty AS canonical_qty,
       c.ts_closed  AS canonical_ts_closed
FROM live_trades wt
JOIN "position" c ON c.id = wt.nt_position_id
WHERE wt.status = 'open'
  AND c.signed_qty = 0
  AND c.ts_closed IS NOT NULL;
SQL
```

**Pass criteria for Phase 6**: zero rows returned. The bridge's `_reconcile_open_pg_against_canonical` projection (added in `[3.1.16]`) closes any `live_trades` row that canonical reports as flat.

If non-zero rows return: either the bridge↔canonical reconciliation didn't fire (regression — investigate `nui_bridge_actor._project_cache_to_pg` logs) OR the rehearsal triggered a real divergence (rare — usually fixed by waiting 60s for the next bridge cycle). Investigate before declaring pass.

---

## 8. Pass/fail decision

Redis-loss rehearsal PASSES `[3.1.16]` gate item if all of:

1. ✅ Strategies stayed running through the outage (no crashes — Phase 2)
2. ✅ Translator reconnected without manual intervention (Phase 4)
3. ✅ Canonical row counts on post snapshot ≥ pre snapshot (Phase 5)
4. ✅ Telegram lag alert fired during outage and cleared after (operator visual)
5. ✅ Bridge↔canonical reconciliation: zero stale rows (Phase 6)

Document the outcome (consistent with DR drill format — appends to `_OPS_LOG.md`):

```bash
{ echo "## Redis-loss rehearsal outcome";
  echo "Date:    $(date -u +%Y-%m-%d)";
  echo "Outcome: PASSED";
  echo "Notes:   30s outage. Strategies stayed healthy. Translator failed=0";
  echo "         post-recovery. Canonical row counts ≥ pre. Bridge↔canonical";
  echo "         reconcile: zero stale rows.";
  echo "Operator: $(whoami)@$(hostname)";
  echo;
} | tee -a "$(git rev-parse --show-toplevel)/docs/_archive/_OPS_LOG.md"
```

Then paste the same one-liner from `_OPS_LOG.md` into the `[3.1.16]` DRAFT entry's "Pending for finalization" → "Redis-loss rehearsal" line in `CHANGELOG.md` before promoting DRAFT to SHIPPED.

---

## 9. Verification helper

`scripts/verify-redis-loss.sh` automates the pre/post snapshot diff. Run it before and after the rehearsal:

```bash
cd "$(git rev-parse --show-toplevel)" && ./scripts/verify-redis-loss.sh --phase pre
```

(perform Phases 2-7 above)

```bash
cd "$(git rev-parse --show-toplevel)" && ./scripts/verify-redis-loss.sh --phase post
```

It compares the two snapshots and reports pass/fail. To capture the full output:

```bash
cd /home/neelesh/NT-V3 \
  && ./scripts/verify-redis-loss.sh --phase post 2>&1 \
       | tee /tmp/redis_loss_verify_$(date -u +%Y%m%dT%H%M%SZ).txt
```

---

## 10. What this rehearsal does NOT cover

- Long Redis outages (>5 min) — out of scope (would require disk-spillover testing)
- Redis OOM scenarios — separate rehearsal if needed
- Redis disk corruption — pgBackRest of Redis AOF is a separate ops concern
- Network partition (Redis up but unreachable) — would test the same paths; if you want to be thorough, simulate via `iptables -A OUTPUT -p tcp --dport 6379 -j DROP` instead of `docker stop`
