# CDC Translator + Redis MsgBus — Operator Runbook

_Audience: on-call. Use when a Telegram alert fires for translator lag,
translator handler failures, Redis crashes, or canonical-schema rows
stop appearing._

For architecture / why-it-exists context see
[`docs/WS3_OPTION_E_PLAN.md`](WS3_OPTION_E_PLAN.md). For session-specific
state and rollback paths see
[`docs/HANDOVER_2026-05-03.md`](HANDOVER_2026-05-03.md).

---

## TL;DR — what these systems are

- **`nt-v3-redis`**: single Redis 7 instance on `nautilus-net`. Receives
  every NT-core `MessageBus` event from each strategy that has
  `nt.message_bus.database.type: redis` in its YAML. AOF persistence,
  `noeviction` (overflow ⇒ OOM error, not silent loss), `autotrim_mins: 60`
  caps stream length.
- **`nt-v3-cdc-translator`**: out-of-process Python consumer. Reads each
  strategy's stream via `XREADGROUP` consumer group `cdc-translator`,
  decodes msgpack payloads, projects events into the canonical NT-core
  PG schema (`"order"`, `"position"`, `"trade"`, `"account_event"`).
  Idempotent (`ON CONFLICT`); decode/validation failures are ack'd to
  skip (non-retriable); DB/handler failures are left pending and replayed
  on the next reconnect cycle.
- **The bridge actor (in-process, per strategy)** keeps writing
  `live_trades` / WS-2 schema independently. Disjoint from the
  translator — no contention, no double-write. Either can fail without
  affecting the other.

If any of this fails, **production trading is unaffected**: the in-process
bridge is the trade-management path. Translator + canonical schema is
observability and future-direction. Time to act is hours, not minutes.

---

## Alerts you may see

| Severity | Signal | Meaning |
|---|---|---|
| HIGH | "CDC translator lag on ⟨stream⟩" | Consumer-group unread entries > 100 sustained 5 min. Translator can't keep up. |
| CRITICAL | "Stablecoin canary BREACHED" | Stablecoin instrument(s) appearing in canonical `"position"`. Reconciliation filter regression. |
| CRITICAL | "nt-v3-cdc-translator UNHEALTHY × 2" | Translator container's heartbeat file `/tmp/cdc_translator_alive` stale > 120s. Process likely wedged or crashed. |
| CRITICAL | "nt-v3-redis NOT FOUND" / "not running" | Redis container is down. Strategies' MessageBus publishes will buffer in NT-core's mpsc until reconnect. |

---

## 1. Triage — first 60 seconds, regardless of which alert fired

```bash
# Where am I?
docker ps --format '{{.Names}}\t{{.Status}}' | grep -E 'redis|cdc-translator|s1-vd|ns4dca-ctl|s1-vd-v12-bidir|at-v11-ho'

# Is the bridge still healthy? (production-trading proof of life)
NT_V3=$(git rev-parse --show-toplevel)
PGPASS=$(python3 -c "import urllib.parse as u; print(u.urlparse(open('$NT_V3/secrets/trading_ops_dsn.secret').read().strip()).password)")
PGPASSWORD="$PGPASS" docker exec -i -e PGPASSWORD="$PGPASS" nt-v3-postgres \
  psql -U nt_trading_ops -d nt_trading -c "
    SELECT count(*) FROM live_trades WHERE status='open';"
```

If `live_trades.open` count is non-zero and stable, **bridge is doing its
job — production trading is fine.** You have time. Continue with the
relevant runbook below.

If `live_trades.open` count is also stuck or regressing in a way that
matches strategy intent, that's a separate (more severe) incident — the
bridge actor and PG availability take precedence over CDC concerns.

---

## 2. "CDC translator lag on ⟨stream⟩" alert

### Diagnose

```bash
STREAM='trader-S1-VD-BINANCE-NT:nautilus_msgbus'   # from the alert message

# How far behind is the translator?
docker exec nt-v3-redis redis-cli XINFO GROUPS "$STREAM"
# Look at: lag (unread), pending (delivered-but-not-acked),
# entries-read (lifetime processed)

# Is it making any progress?
docker logs --since 60s --tail 50 nt-v3-cdc-translator | grep -E "acked|failed|ERROR"
# Expected steady-state: many `batch acked=N failed=0` lines

# Is the source publisher healthy?
STRAT_CONTAINER='nt-v3-s1-vd'
docker logs --since 60s --tail 20 "$STRAT_CONTAINER" | grep -iE "msgbus|panic|error"
```

### Common causes + fixes

| Symptom | Likely cause | Fix |
|---|---|---|
| `lag` > 1000 + log shows only `failed=N` lines (no `acked`) | Handler crashing on every message of a new type | Add the offending `payload['type']` to `SKIP_TYPES` in `services/cdc-translator/handlers/__init__.py`, rebuild + restart translator |
| `lag` keeps growing, log shows steady `acked=1 failed=0` lines | Single-instance throughput exceeded by burst | Restart translator (`docker compose restart cdc-translator`); if recurring, scale to 2 consumers — add `translator-2` with same `CDC_CONSUMER_GROUP=cdc-translator` and different `CDC_CONSUMER_NAME` |
| `lag` flat at high value + log silent | Translator process hung | `docker compose restart cdc-translator` — consumer group state survives, restart resumes from last-ack offset |
| `pending` > 0 but `lag` = 0 | Mid-batch crash; messages delivered but not yet ack'd | Should self-heal on next consumer-group connect (via XCLAIM); if persists > 5 min, restart translator |

### Verify recovery

```bash
# After restart / fix, lag should drop toward 0 within minutes
watch -n 5 "docker exec nt-v3-redis redis-cli XINFO GROUPS '$STREAM'"
```

The translator-lag alert will auto-clear (Telegram cooldown 15 min, then
no re-alert if `lag <= 100` sustained again).

---

## 3. "nt-v3-cdc-translator UNHEALTHY" alert

### Diagnose

```bash
docker logs --tail 100 nt-v3-cdc-translator 2>&1 | tail -50
# Look for:
#   - Traceback / Error      → handler regression or PG/Redis connection
#   - "redis connection error" → Redis flap; should self-heal in 5s
#   - silence (no recent log)  → process wedged

docker inspect nt-v3-cdc-translator --format '{{.State.Status}} {{.State.Error}}'
docker inspect nt-v3-cdc-translator --format '{{.RestartCount}}'
```

### Recovery

```bash
# Almost always works:
docker compose restart cdc-translator

# Watch boot:
docker logs --since 30s --follow nt-v3-cdc-translator
# Expected lines, in order:
#   [cdc.pg] connected host=nt-v3-postgres ...
#   [cdc] starting (group=cdc-translator consumer=translator-1 ...)
#   [cdc] discovered N streams: [...]
#   [cdc] batch acked=K failed=0   (within ~10s)
```

If restart loops or fails to boot, escalate — the translator's recovery
contract has been broken (likely a PG schema migration mismatch or a
Python dep regression). See [`HANDOVER_2026-05-03.md`](HANDOVER_2026-05-03.md) §7.2.

---

## 4. Redis crashed / `nt-v3-redis NOT FOUND`

### What's happening to trading right now

NT-core's `RedisMessageBusDatabase` (Rust side, in each strategy
container) buffers events in an unbounded mpsc channel during
disconnect. The strategy's in-process bridge is on the in-memory
MessageBus and is unaffected — it keeps writing `live_trades`. **No
trading event is lost** until Redis comes back; on reconnect the buffer
drains.

The risk: an *extended* outage (hours+) lets the mpsc buffer grow
unboundedly. Track strategy container memory.

### Diagnose

```bash
docker ps -a --format '{{.Names}}\t{{.Status}}' | grep redis
docker logs --tail 100 nt-v3-redis 2>&1 | tail -30
# Look for: OOM, AOF rewrite failure, "Bad file format"
ls -lh data/redis/appendonlydir/   # AOF size — abnormal growth?
df -h data/                        # disk space
```

### Recovery

```bash
# If container is just stopped/missing:
docker compose up -d redis

# If AOF is corrupt and Redis won't start:
docker compose stop redis
docker run --rm -v "$PWD/data/redis:/data" redis:7-alpine \
  redis-check-aof --fix /data/appendonlydir/appendonly.aof.1.incr.aof
docker compose start redis

# Nuclear: discard all Redis state (lose buffered MsgBus history but
# keep AOF backed up just in case):
docker compose stop redis
mv data/redis/appendonlydir data/redis/appendonlydir.bak.$(date +%s)
docker compose start redis
# Strategies will republish all events from their cache on next event.
```

### Verify recovery

```bash
# Strategies reconnect automatically:
docker exec nt-v3-redis redis-cli ping            # PONG
docker exec nt-v3-redis redis-cli --scan --pattern 'trader-*:nautilus_msgbus'
# Expected: one stream per Phase-2-graduated strategy

# Translator picks up where it left off:
docker logs --tail 20 nt-v3-cdc-translator | grep "batch acked"
```

---

## 5. "Stablecoin canary BREACHED"

### What this means

Canonical `"position"` table holds a row whose `instrument_id` ends in
USDT/USDC/BUSD/FDUSD/TUSD. The reconciliation pipeline is supposed to
filter these everywhere. A breach means either:

- A new stablecoin symbol slipped past the filter regex (most common)
- The bridge actor stopped applying the filter (regression in the
  bridge's `_recover_open_positions_from_cache` path)
- A handler in `services/cdc-translator/handlers/position_events.py`
  inserted a stablecoin row directly without re-checking the filter

### Investigate

```bash
PGPASSWORD="$PGPASS" docker exec -i -e PGPASSWORD="$PGPASS" nt-v3-postgres \
  psql -U nt_trading_ops -d nt_trading -c "
    SELECT instrument_id, account_id, strategy_id, opening_order_id, ts_init
      FROM \"position\"
     WHERE instrument_id ~* '(USDT|USDC|BUSD|FDUSD|TUSD)\$'
       AND closing_order_id IS NULL;"
```

### Fix

If the symbol is a new stablecoin not in the filter regex, extend the
filter in:

- `services/cdc-translator/handlers/_fk.py` (translator-side)
- `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` (bridge-side
  stablecoin filter)
- `ops/health-monitor/health_monitor.py:check_stablecoin_canary` (alert
  regex — keep all three in sync)

The breach itself is a regression signal but does not require an
immediate trading-side action — the bridge `live_trades` table has its
own filter and is unaffected.

---

## 6. "I just don't trust the canonical schema right now"

Stop the translator and let the bridge handle everything. Canonical
schema rows freeze; bridge keeps writing `live_trades`. Production
trading uninterrupted.

```bash
docker compose stop cdc-translator
```

Restart whenever you're ready:

```bash
docker compose start cdc-translator
# Will resume from last-ack offset; backlog drains within minutes for
# typical loads.
```

If you want to wipe and re-process the last N hours of canonical schema:

```bash
# 1. Stop translator
docker compose stop cdc-translator

# 2. Delete the consumer-group offset (forces re-read from stream start)
for STREAM in $(docker exec nt-v3-redis redis-cli --scan --pattern 'trader-*:nautilus_msgbus'); do
  docker exec nt-v3-redis redis-cli XGROUP DESTROY "$STREAM" cdc-translator
done

# 3. (Optional) Truncate canonical tables you want repopulated
PGPASSWORD="$PGPASS" docker exec -i -e PGPASSWORD="$PGPASS" nt-v3-postgres \
  psql -U nt_trading_ops -d nt_trading -c '
    TRUNCATE "trade", "order_event", "order", "position", "account_event"
      RESTART IDENTITY CASCADE;'

# 4. Start translator — it'll recreate the consumer group from id=0 and
#    process every event still in the streams (autotrim_mins: 60 means
#    last 60 min of events).
docker compose start cdc-translator
```

---

## 7. Escalation

If 1-3 doesn't resolve within 30 minutes, or if `live_trades` parity
starts drifting (bridge counts diverge from strategy intent), this is
a real incident:

1. Snapshot state for forensics:
   ```bash
   docker logs --tail 500 nt-v3-cdc-translator > /tmp/cdc-$(date +%s).log
   docker logs --tail 500 nt-v3-redis > /tmp/redis-$(date +%s).log
   docker exec nt-v3-redis redis-cli XINFO STREAM 'trader-NS4DCA-CTL-BINANCE-NT:nautilus_msgbus' > /tmp/stream-$(date +%s).log
   ```
2. Roll back per [`HANDOVER_2026-05-03.md`](HANDOVER_2026-05-03.md) §7
   (revert any strategy from Redis MsgBus to in-memory MsgBus).
3. Page the on-call human with the snapshot files.

---

## Appendix — quick reference

| Action | Command |
|---|---|
| Translator log tail | `docker logs --since 5m --follow nt-v3-cdc-translator` |
| Translator restart | `docker compose restart cdc-translator` |
| Redis ping | `docker exec nt-v3-redis redis-cli ping` |
| All streams | `docker exec nt-v3-redis redis-cli --scan --pattern 'trader-*:nautilus_msgbus'` |
| Stream lag | `docker exec nt-v3-redis redis-cli XINFO GROUPS '<stream>'` |
| Stream length | `docker exec nt-v3-redis redis-cli XLEN '<stream>'` |
| Bridge open count | `psql -c "SELECT count(*) FROM live_trades WHERE status='open'"` |
| Canonical open count | `psql -c "SELECT count(*) FROM \"position\" WHERE closing_order_id IS NULL"` |
| Translator metrics (heartbeat freshness) | `docker inspect nt-v3-cdc-translator --format '{{.State.Health.Status}}'` |
