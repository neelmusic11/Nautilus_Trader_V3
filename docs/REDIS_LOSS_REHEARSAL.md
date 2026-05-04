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

## 1. Pre-flight

```bash
✅ Live fleet healthy (4 strategies running, lag=0, no -2015 / -1022)
✅ All open positions are in known-good state
   docker exec nt-v3-postgres bash -c \
     'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
       -c "SELECT count(*) FROM live_trades WHERE status='\''open'\''"'
✅ No high-volatility events in the next 2 hours
✅ Operator has 2 hours of uninterrupted attention
✅ Telegram alerts are wired and you'll see them fire (this rehearsal SHOULD trigger lag alerts; that proves alerts work)
```

---

## 2. Phase 1 — Snapshot baseline

```bash
# Capture pre-rehearsal state for comparison
docker exec nt-v3-redis redis-cli XLEN trader-NS4DCA-CTL-BINANCE-NT:nautilus_msgbus \
  | tee /tmp/redis_loss_pre.txt
docker exec nt-v3-redis redis-cli INFO memory \
  | grep -E 'used_memory_dataset' | tee -a /tmp/redis_loss_pre.txt
date -u "+pre %Y-%m-%d %H:%M:%S UTC" >> /tmp/redis_loss_pre.txt

# Confirm translator is steady
docker logs --since 1m nt-v3-cdc-translator 2>&1 | grep -c 'failed=0'
# Should be high (1+/sec); failed=0 confirms baseline is clean
```

---

## 3. Phase 2 — Stop Redis (the outage)

```bash
date -u "+stop_at %Y-%m-%d %H:%M:%S UTC" | tee /tmp/redis_loss_outage.txt
docker stop nt-v3-redis

# Immediately, verify the strategies don't crash
sleep 5
for c in nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho; do
  printf "%s: %s\n" "$c" "$(docker inspect $c --format '{{.State.Status}}/{{.State.Health.Status}}')"
done
```

**Pass criteria for Phase 2**:
- All 4 strategies stay `running/healthy` (NOT crashed, NOT restarting)
- Strategy logs show `MessageBus publish failed` warnings (expected; Redis is down) but NOT panics or unhandled exceptions

```bash
# Watch for crash signatures (should produce no output)
for c in nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho; do
  docker logs --since 30s $c 2>&1 | grep -iE 'panic|fatal|unhandled|crash' | head -3
done
```

If any strategy crashed: **abort the rehearsal**. `docker start nt-v3-redis` immediately and investigate.

---

## 4. Phase 3 — Hold the outage (30 seconds; simulates a real Redis restart)

Wait 30 seconds. Translator is offline (consumer can't read from a dead Redis), strategies are buffering MessageBus events in-memory.

Watch:
```bash
# Translator log: should show connection errors, not crashes
docker logs --since 30s nt-v3-cdc-translator 2>&1 | tail -10

# Strategy logs: should show "MessageBus publish failed" warnings or similar
docker logs --since 30s nt-v3-ns4dca-ctl 2>&1 | grep -iE 'redis|messagebus' | tail -5
```

**Pass criteria for Phase 3**:
- Translator stays running (connection-retry mode); no panic
- Strategy main loops still ticking (look for `[INFO]` heartbeats in the log)

---

## 5. Phase 4 — Restart Redis (recovery)

```bash
date -u "+restart_at %Y-%m-%d %H:%M:%S UTC" | tee -a /tmp/redis_loss_outage.txt
docker start nt-v3-redis

# Watch translator reconnect
sleep 10
docker logs --since 30s nt-v3-cdc-translator 2>&1 | grep -E 'connected|XREAD' | head -3

# Watch strategies resume publishing
sleep 30
for c in nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho; do
  printf "%s: %s\n" "$c" "$(docker logs --since 1m $c 2>&1 | grep -c 'MessageBus publish failed')"
done
```

**Pass criteria for Phase 4**:
- Redis container starts cleanly (`docker logs nt-v3-redis | grep "Ready to accept connections"`)
- Translator reconnects within 10 seconds (NT-core's RedisMessageBusDatabase has built-in retry)
- Strategy `MessageBus publish failed` count stops growing within 30 seconds

---

## 6. Phase 5 — Verify canonical state caught up

```bash
# Wait 2-3 min for translator to drain any backlog from the outage window
sleep 180

# Check translator lag
docker logs --since 30s nt-v3-cdc-translator 2>&1 | grep '\[cdc\] batch' | tail -5
# Should show acked=N failed=0 with N > 0 (still processing) or steady-state

# Check Telegram-side: lag alert SHOULD have fired during the outage,
# and recovered after Redis came back. Verify your phone got 2 messages.

# Compare canonical row counts pre and post
docker exec nt-v3-postgres bash -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "SELECT count(*) FROM \"position\"" \
    -c "SELECT count(*) FROM \"order\"" \
    -c "SELECT count(*) FROM trade"' \
  | tee /tmp/redis_loss_post.txt

# Compare against pre-rehearsal counts (should be ≥ pre)
diff /tmp/redis_loss_pre.txt /tmp/redis_loss_post.txt
```

**Pass criteria for Phase 5**:
- Translator returns to `failed=0` steady state
- Canonical row counts ≥ pre-rehearsal (any new rows from trading during the outage are catch-up; never fewer)
- Telegram lag alert fired during outage AND recovered after — proves alerting works
- Health-monitor's `[cdc.lag]` log line returns to `lag=0` for all 4 streams within 5 min of Redis restart

---

## 7. Phase 6 — Bridge↔canonical reconciliation check

The fix shipped in `[3.1.16]` (commit `5fc88b6` / `d5a6f44`) handles the case where a `PositionClosed` fires while bridge is unreachable. Verify:

```bash
# Any stale live_trades rows that canonical knows are closed?
docker exec nt-v3-postgres bash -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "SELECT wt.id, wt.symbol, wt.status, c.signed_qty, c.ts_closed
        FROM live_trades wt
        JOIN \"position\" c ON c.id = wt.nt_position_id
        WHERE wt.status = '\''open'\''
          AND c.signed_qty = 0
          AND c.ts_closed IS NOT NULL"'
# Expected: zero rows (the bridge↔canonical reconcile handler closes these)
```

If non-zero: the bridge↔canonical reconciliation didn't fire, OR the rehearsal triggered a real divergence. Investigate before declaring pass.

---

## 8. Pass/fail decision

Redis-loss rehearsal PASSES `[3.1.16]` gate item if all of:
1. ✅ Strategies stayed running through the outage (no crashes)
2. ✅ Translator reconnected without manual intervention
3. ✅ Canonical row counts unchanged or larger after recovery
4. ✅ Telegram lag alert fired during outage and cleared after
5. ✅ Bridge↔canonical reconciliation caught any stale rows

Document the outcome:
```bash
echo "Redis-loss rehearsal: PASSED 2026-05-XX — outage 30s, translator caught up in Ns" \
  >> /tmp/redis_loss_outcome.md
```

---

## 9. Verification helper

`scripts/verify-redis-loss.sh` automates the pre/post snapshot diff. Run it before and after the rehearsal:

```bash
./scripts/verify-redis-loss.sh --phase pre
# (perform the outage)
./scripts/verify-redis-loss.sh --phase post
```

It compares the two snapshots and reports pass/fail.

---

## 10. What this rehearsal does NOT cover

- Long Redis outages (>5 min) — out of scope (would require disk-spillover testing)
- Redis OOM scenarios — separate rehearsal if needed
- Redis disk corruption — pgBackRest of Redis AOF is a separate ops concern
- Network partition (Redis up but unreachable) — would test the same paths; if you want to be thorough, simulate via `iptables -A OUTPUT -p tcp --dport 6379 -j DROP` instead of `docker stop`
