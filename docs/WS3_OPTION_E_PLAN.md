# WS-3 Option E — Redis MessageBus + CDC translator (canonical plan)

_Status: ACTIVE. Supersedes the original `WS3_PHASE1_RUNBOOK.md` (now historical)._
_Authored 2026-05-02 after the Patch 05 canary attempt uncovered a deeper NT-core gap._

---

## 1. Why we pivoted

The original WS-3 Phase 1 runbook assumed pristine NT-core `v1.224.0`'s `CachePostgresAdapter` was a complete drop-in replacement for the in-memory cache. The 2026-05-02 canary boot smoke against `nt-v3-ns4dca-ctl` falsified that assumption:

- Patch 05 (kernel dispatch for `cache.database.type == "postgres"`) **fired correctly**: `CachePostgresAdapter: READY` appeared in the strategy log.
- The adapter then called `Cache.cache_instruments()` during boot, which delegated to `adapter.load_instruments()` (plural) — **unimplemented in pristine v1.224.0**, raising `NotImplementedError: method 'load_instruments' must be implemented in the subclass`.
- Strategy entered restart-loop. We rolled back the YAML stanza, canary returned to WS-2 mode, 7 open `live_trades` rows preserved, no data loss.

Subsequent forensic audit (see [`nautilus_core/PATCHES.md`](../nautilus_core/PATCHES.md) §05 "Forward-blocker for Phase 1 deploy: Patch 06+ scope") found:

- `CachePostgresAdapter` overrides only **15 of 41 abstract methods** declared on `CacheDatabaseFacade`.
- 6 of the 26 missing methods fire during boot (`load_instruments`, `load_synthetics`, `load_accounts`, `load_positions`, `load_index_order_position`, `load_index_order_client`).
- 3 fire on the runtime hot-path (`add_position`, `update_position`, `delete_order`).
- Upstream `v1.225.0` and `v1.226.0` (latest as of 2026-05-02) ship a **byte-identical** `cache/adapter.py` and a **byte-identical** kernel cache-dispatch block. Bumping NT-core does not close the gap.
- Zero release-note or commit-message hits for `postgres|CachePostgres|cache.database` in the v1.224.0→v1.226.0 window (250 commits). The cache-postgres path is not on upstream's active roadmap visible to us.

A "Patch 06" approach (complete the adapter ourselves: ~500 LOC across Rust impl, pyo3 bindings, Python adapter) was scoped but rejected as the primary path because:

1. It puts hot-path Rust changes on a live-trading container.
2. It maintains a fork of NT-core's cache layer indefinitely.
3. It requires cargo + image rebuilds for every iteration.

Investigating what the Rust crate does support natively at v1.224.0 (`crates/infrastructure/Cargo.toml:23-41` + `redis/cache.rs` + `redis/msgbus.rs`) revealed the alternative this document plans:

> NT-core's **`RedisMessageBusDatabase`** is complete, kernel-wired, and publishes every domain event (`OrderFilled`, `PositionOpened`, `AccountState`, …) to a Redis stream as it happens. We can run a small out-of-process subscriber that consumes from the stream and projects events into the canonical NT-core PG tables ourselves, on our schedule, without touching NT-core source.

That is Option E. This document is its plan of record.

---

## 2. Architecture

```
                                                          ┌─────────────────────────┐
   ┌───────────────────────────┐                          │  nt-v3-postgres         │
   │  nt-v3-ns4dca-ctl         │                          │                         │
   │                           │                          │  WS-2 schema (existing) │
   │  NT-core                  │                          │  ├ live_trades          │
   │  ├ Cache (in-memory)      │                          │  ├ order_events         │
   │  │  default — UNCHANGED   │                          │  └ account_snapshots    │
   │  ├ MessageBus(Redis) ◄────┤── new                    │                         │
   │  ├ NUIBridgeActor         │                          │  WS-3 canonical schema  │
   │  │  in-process            │                          │  (NT-core layout)       │
   │  │  (subscribes to        │                          │  ├ "order"              │
   │  │   in-memory MsgBus,    │                          │  ├ "order_event"        │
   │  │   writes live_trades)  │                          │  ├ "position"           │
   │  └ strategy code          │                          │  ├ "trade"              │
   └───────────────┬───────────┘                          │  ├ "account"            │
                   │                                      │  └ "account_event"      │
                   │ NT-core's Rust mpsc → tokio task     │                         │
                   │ XADD <trader>:msgbus:stream          └────────▲────────▲───────┘
                   ▼                                                │        │
   ┌───────────────────────────┐                                    │        │
   │  nt-v3-redis              │                                    │        │
   │                           │  XREADGROUP "cdc-translator"       │        │
   │  AOF persistence          │  per stream                        │        │
   │  no eviction              │  ──────────────────────────────────┴─────► │
   │  msgbus streams (7 d TTL) │                                             │
   │  (cache state — Phase 6)  │                                             │
   └───────────────────────────┘                                             │
                                                                             │
                                                          ┌──────────────────┴──────┐
                                                          │  nt-v3-cdc-translator   │
                                                          │                         │
                                                          │  Python consumer        │
                                                          │  topic→handler dispatch │
                                                          │  idempotent INSERTs +   │
                                                          │  ON CONFLICT updates    │
                                                          └─────────────────────────┘
```

### Two writers, disjoint scope

| Writer | Process | Subscribes to | Writes to PG | Status |
|---|---|---|---|---|
| **NUIBridgeActor** | in-process, one per strategy (×4) | NT-core in-memory MessageBus | `live_trades`, `order_events`, `reconciliation_log` (WS-2 schema) | unchanged from `[3.1.10]` |
| **nt-v3-cdc-translator** | out-of-process, single | NT-core Redis stream MessageBus (publishes from all 4 strategies) | `"order"`, `"position"`, `"trade"`, `"account"`, `"account_event"`, `"order_event"` (WS-3 canonical schema) | NEW |

The two writers do not contend for the same rows — bridge writes WS-2 tables, translator writes WS-3 canonical tables. Both can run indefinitely in parallel; bridge retirement (former WS-3 Phase 6) becomes optional rather than required.

### NT-core patches under Option E

| Patch | Status under Option E |
|---|---|
| 01 — Spot wallet → PositionStatusReport | unchanged (still required) |
| 02 — REVERTED previously | unchanged |
| 03 — Native-report adoption flow | unchanged (still required) |
| 04 — CachePostgresAdapter init retry + drop log | **OBSOLETE** (we no longer use CachePostgresAdapter) — keeping for now in case we ever revisit Cache=Postgres; documented as "applied but unused" in PATCHES.md |
| 05 — Kernel cache dispatch for `type: postgres` | **OBSOLETE** — reverted from kernel.py; PATCHES.md entry marked as such |

Patches 01 and 03 carry independent of cache strategy. Patch 04 stays in the tree for now (its hunks are small and don't conflict with anything) but its operational rationale is moot — when we eventually retire it depends on whether Patch 06 (complete CachePostgresAdapter) ever becomes attractive again.

---

## 3. Why Option E over the alternatives

| Option | Time | Risk | NT-core patches | Forward-port debt | Bridge retirable | Recommended? |
|---|---|---|---|---|---|---|
| A — Patch 06 (complete CachePostgresAdapter) | 3-5 days | HIGH | 5 (incl. hot-path Rust) | high | yes | ✗ — too much surface for marginal gain |
| B — stub-and-bridge + views | ~4 hours | low-medium | 1 (Patch 05 + Python no-ops) | medium | partially | ✗ — leaves CachePostgresAdapter half-broken in the tree |
| C — pure SQL views over `live_trades` | ~2 hours | near-zero | 0 (drop Patch 05) | none | no | viable for read-only canonical-schema visibility |
| D — custom Python adapter | 1-2 days | medium | 1 (Patch 05) | medium | yes | reinvents NT-core's Rust crate in Python |
| **E — Redis msgbus + CDC translator** | **~3 days** | **LOW** | **0 (drop Patch 05)** | **none** | **yes (eventually)** | ✓ this plan |

Option E uses NT-core's officially-maintained, kernel-wired Redis path. The translator is small (~400 LOC of our own code we already understand from the bridge), and the bridge stays in place as a safety net throughout. If translator development hits any unforeseen blocker, the strategy keeps trading on WS-2 infrastructure while we debug.

---

## 4. Phased rollout

### Phase 1 — Redis infra (zero strategy touch)

```yaml
# docker-compose.yml (additive)
nt-v3-redis:
  image: redis:7-alpine
  container_name: nt-v3-redis
  restart: unless-stopped
  networks:
    - nautilus-net
  volumes:
    - ./data/redis:/data
  command:
    - redis-server
    - --appendonly
    - "yes"
    - --appendfsync
    - everysec
    - --maxmemory
    - 1gb
    - --maxmemory-policy
    - noeviction
    - --save
    - ""
  healthcheck:
    test: ["CMD", "redis-cli", "ping"]
    interval: 10s
    timeout: 3s
    retries: 5
  deploy:
    resources:
      limits:
        cpus: "1.0"
        memory: 1280M
  user: "999:999"   # redis image's standard UID
  read_only: true
  tmpfs:
    - /tmp:size=16m
  security_opt:
    - no-new-privileges:true
  cap_drop: [ALL]
```

**`maxmemory-policy: noeviction`** is critical. NT-core's MessageBus stream entries are not safe to evict — losing one means losing a trading event. NT-core auto-trims old entries via `autotrim_mins` config (default 60 min); on overflow Redis returns OOM error, the publisher's mpsc buffers, and we get a structured signal rather than silent loss.

**`appendfsync everysec`** trades at-most-1-second of write loss on Redis crash for a 10× write-throughput improvement vs `always`. For a CDC stream where the producer is local (same host) this is the right balance.

**`save ""`** disables RDB snapshots; AOF is the single source of persistence. RDB on top of AOF is redundant for our use case and competes for disk I/O during AOF rewrites.

**Smoke**: `docker exec nt-v3-redis redis-cli ping` returns `PONG`. `ls -la data/redis/` shows `appendonlydir/` after first write.

### Phase 2 — CDC translator service

```
   services/cdc-translator/
   ├── Dockerfile
   ├── translator.py          ← main consume loop + topic dispatch
   ├── handlers/
   │   ├── __init__.py
   │   ├── order_events.py    ← OrderAccepted, OrderFilled, OrderCanceled, OrderRejected, OrderExpired, OrderModified
   │   ├── position_events.py ← PositionOpened, PositionChanged, PositionClosed
   │   ├── account_events.py  ← AccountState
   │   └── trade_events.py    ← (TradeTick from order fills, projected into "trade" table)
   ├── pg.py                  ← psycopg2 connection pool + idempotent UPSERT helpers
   ├── encoding.py            ← msgpack/json decode wrapping NT-core's MessageBus payload format
   └── tests/
       └── test_handlers.py
```

```yaml
# docker-compose.yml (additive)
cdc-translator:
  build: ./services/cdc-translator
  image: nt-v3-cdc-translator:latest
  container_name: nt-v3-cdc-translator
  restart: unless-stopped
  networks:
    - nautilus-net
  depends_on:
    nt-v3-redis: {condition: service_healthy}
    nt-v3-postgres: {condition: service_healthy}
  environment:
    REDIS_HOST: nt-v3-redis
    REDIS_PORT: "6379"
    POSTGRES_HOST: nt-v3-postgres
    POSTGRES_PORT: "5432"
    POSTGRES_USERNAME: nt_trading_ops
    POSTGRES_DATABASE: nt_trading
    CDC_CONSUMER_GROUP: cdc-translator
    CDC_CONSUMER_NAME: translator-1
    CDC_LAG_ALERT_SECS: "60"
  secrets:
    - pg_password
  command:
    - sh
    - -c
    - |
      if [ -f /run/secrets/pg_password ]; then
        export POSTGRES_PASSWORD="$$(cat /run/secrets/pg_password)"
      fi
      exec python /app/translator.py
  healthcheck:
    test: ["CMD-SHELL", "python -c 'import time,pathlib,sys; f=pathlib.Path(\"/tmp/cdc_translator_alive\"); sys.exit(0 if f.exists() and (time.time()-float(f.read_text().strip()))<120 else 1)'"]
    interval: 30s
    timeout: 5s
    retries: 3
    start_period: 30s
  deploy:
    resources:
      limits:
        cpus: "0.5"
        memory: 512M
  read_only: true
  tmpfs:
    - /tmp:size=16m
  security_opt:
    - no-new-privileges:true
  cap_drop: [ALL]
```

The translator's main loop is straightforward (see Phase 3 in this doc; translator.py outline below).

### Phase 3 — Strategy YAML wiring (canary first)

```yaml
# Nautilus_Strategies/strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml
nt:
  # ... existing exec_engine / risk_engine / data_engine ...

  # WS-3 Phase 1 (Option E): publish all MessageBus events to Redis stream
  # so the out-of-process CDC translator can consume + project to canonical
  # PG schema. NT-core's Rust-side RedisMessageBusDatabase is the publisher
  # (kernel.py:290 dispatches type=redis to nautilus_pyo3.RedisMessageBusDatabase).
  # The in-process NUIBridgeActor's existing in-memory MessageBus subscription
  # is unaffected — both subscribers receive every event.
  message_bus:
    database:
      type: redis
    encoding: msgpack
    autotrim_mins: 60
    use_trader_prefix: true
    use_instance_id: false
    streams_prefix: nautilus_msgbus
```

```yaml
# strategies.d/ns4dca-ctl.yml (operator overlay)
services:
  ns4dca-ctl:
    # ... existing fields ...
    environment:
      # ... existing strategy env ...
      # WS-3 Phase 1 (Option E): Redis MessageBus connection.
      # NT-core's RedisMessageBusDatabase reads these env vars at boot.
      REDIS_HOST: nt-v3-redis
      REDIS_PORT: "6379"
    # `command:` reverts to plain `python ...` — no POSTGRES_PASSWORD shim
    # is needed because the strategy no longer talks directly to PG for
    # cache state.
    command: >-
      python /app/strategies/run.py
      --demo
      --config /app/strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml
```

Note the simplifications from the old Patch 05 attempt:

- No `POSTGRES_HOST/PORT/USERNAME/DATABASE` env vars (NT-core doesn't talk to PG under Option E)
- No `pg_password` secret mount (not needed)
- No command shim (no env-var sourcing needed)
- No `cache.database.type: postgres` stanza in strategy YAML (cache stays in-memory)

### Phase 4 — Smoke + soak

**T+0 boot smoke**:

```bash
# 1. Restart canary
docker compose -f docker-compose.yml -f strategies.d/ns4dca-ctl.yml up -d --force-recreate ns4dca-ctl

# 2. Verify NT-core publishing to Redis
docker exec nt-v3-redis redis-cli --no-auth-warning XINFO STREAM \
  "nautilus_msgbus:trader-NS4DCA-CTL-BINANCE-NT:msgbus:stream" 2>&1 | head -5
# expected: `length` increasing, `last-entry` recent

# 3. Verify translator consumer group
docker exec nt-v3-redis redis-cli XINFO GROUPS \
  "nautilus_msgbus:trader-NS4DCA-CTL-BINANCE-NT:msgbus:stream"
# expected: cdc-translator group present, lag dropping toward 0

# 4. Verify translator writing canonical schema
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  'SELECT count(*) FROM "order_event"'
# expected: count > 0 within 60s

# 5. Translator heartbeat
docker exec nt-v3-cdc-translator ls -la /tmp/cdc_translator_alive
# expected: mtime fresh (<120s old)
```

**24-h soak** — observation queries (run every 30 min):

```sql
-- Canonical schema population
SELECT
  (SELECT count(*) FROM "order")        AS canonical_orders,
  (SELECT count(*) FROM "position")     AS canonical_positions,
  (SELECT count(*) FROM "trade")        AS canonical_trades,
  (SELECT count(*) FROM "order_event")  AS canonical_order_events;

-- Translator lag (event-time vs now)
SELECT
  max(created_at) AS latest_canonical_event,
  now() - max(created_at) AS lag
FROM "order_event";

-- Bridge ↔ canonical convergence (positions specifically)
SELECT
  (SELECT count(*) FROM live_trades WHERE strategy_id='ns4dca_ctl_binance_nt' AND status='open') AS bridge_open,
  (SELECT count(*) FROM "position" WHERE closing_order_id IS NULL) AS canonical_open;
-- expected: tracking within ±1 row (transient mid-event delta acceptable)

-- Stablecoin verification (carryover from original runbook)
SELECT instrument_id FROM "position"
 WHERE instrument_id ~* '(USDT|USDC|BUSD|FDUSD|TUSD)$';
-- expected: 0 rows
```

**Acceptance criteria for graduation**:

- [ ] Translator lag < 60 s sustained for 24 h
- [ ] Zero `XADD` failures on the publisher side (check strategy log for `MessageBus publish failed`)
- [ ] Zero translator handler exceptions (check `nt-v3-cdc-translator` log)
- [ ] Canonical row counts match expected event volume (one `OrderFilled` event → one `"trade"` row + one `"order_event"` row)
- [ ] Bridge ↔ canonical position-count convergence within tolerance
- [ ] Stablecoin filter returns 0 rows
- [ ] No strategy log `panic` lines

### Phase 5 — Extend to remaining strategies

After canary graduation, repeat Phase 3 (YAML stanza + overlay env) for the other three strategies one at a time, with a 6-h soak between each. Translator scales horizontally only if needed (single instance handles all 4 traders' streams via consumer group).

### Phase 6 (optional, deferred) — Cache backing on Redis

Once translator + Redis msgbus is stable for ≥1 week:

- Add `nt.cache.database.type: redis` to each strategy config
- NT-core's `CacheDatabaseAdapter` (Redis variant — fully implemented in `redis/cache.rs`, unlike CachePostgresAdapter) handles cache state persistence
- Benefit: container restart no longer requires re-querying Binance for instrument list / open positions
- Strategy boot becomes ~10 s faster per cold start
- This is a strategy-side change — canary one strategy, soak, then extend

### Phase 7 (optional, much later) — Bridge retirement

Once translator has been writing canonical schema cleanly for weeks/months:

- Migrate dashboards from `live_trades` → `"position"`
- Migrate Telegram alerts from `order_events` → `"order_event"`
- Migrate analytics from WS-2 schema → WS-3 canonical schema
- Retire NUIBridgeActor (in-process subscriber)
- Drop `live_trades` table

This step is **not required for Option E to be valuable**. Many production systems will choose to keep the bridge as a safety net indefinitely.

---

## 5. Translator implementation outline

### `translator.py` main loop

```python
import os, sys, signal, time, logging, pathlib
import redis
import msgspec
import psycopg2
from psycopg2.extras import RealDictCursor
from handlers import dispatch

log = logging.getLogger("cdc-translator")

REDIS = redis.Redis(
    host=os.environ["REDIS_HOST"],
    port=int(os.environ["REDIS_PORT"]),
    decode_responses=False,
    socket_keepalive=True,
    socket_timeout=10,
    health_check_interval=30,
)

PG = psycopg2.connect(
    host=os.environ["POSTGRES_HOST"],
    port=int(os.environ["POSTGRES_PORT"]),
    user=os.environ["POSTGRES_USERNAME"],
    password=os.environ["POSTGRES_PASSWORD"],
    dbname=os.environ["POSTGRES_DATABASE"],
)
PG.autocommit = False  # one tx per batch

GROUP = os.environ["CDC_CONSUMER_GROUP"]
CONSUMER = os.environ["CDC_CONSUMER_NAME"]
HEARTBEAT_PATH = pathlib.Path("/tmp/cdc_translator_alive")

decoder = msgspec.msgpack.Decoder()

def discover_streams() -> list[bytes]:
    """Find all NT-core MessageBus streams in Redis (one per running strategy)."""
    return REDIS.keys(b"nautilus_msgbus:*:msgbus:stream")

def ensure_consumer_groups(streams: list[bytes]) -> None:
    for s in streams:
        try:
            REDIS.xgroup_create(s, GROUP, id="0", mkstream=True)
        except redis.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise

def consume_loop():
    streams = discover_streams()
    if not streams:
        log.warning("[cdc] no msgbus streams found yet; will retry in 5s")
        time.sleep(5)
        return
    ensure_consumer_groups(streams)
    streams_arg = {s: ">" for s in streams}

    while True:
        try:
            entries = REDIS.xreadgroup(
                GROUP, CONSUMER, streams_arg,
                block=5000, count=100,
            )
            if not entries:
                HEARTBEAT_PATH.write_text(str(time.time()))
                # rediscover streams in case a new strategy came up
                new_streams = discover_streams()
                if set(new_streams) != set(streams):
                    streams = new_streams
                    ensure_consumer_groups(streams)
                    streams_arg = {s: ">" for s in streams}
                continue

            with PG.cursor(cursor_factory=RealDictCursor) as cur:
                ack_ids: dict[bytes, list[bytes]] = {}
                for stream, msgs in entries:
                    ack_ids.setdefault(stream, [])
                    for msg_id, fields in msgs:
                        topic = fields[b"topic"].decode()
                        payload = decoder.decode(fields[b"payload"])
                        try:
                            dispatch(topic, payload, cur)
                            ack_ids[stream].append(msg_id)
                        except Exception:
                            log.exception(
                                "[cdc] handler failed for topic=%s msg_id=%s",
                                topic, msg_id,
                            )
                            # Don't ack failed messages — they'll be redelivered
                            # to a dead-letter consumer group (Phase 5+ enhancement)
                            # or to this consumer on next loop. Halt batch on
                            # first failure to preserve ordering.
                            break
                PG.commit()

            for stream, ids in ack_ids.items():
                if ids:
                    REDIS.xack(stream, GROUP, *ids)

            HEARTBEAT_PATH.write_text(str(time.time()))
        except redis.ConnectionError:
            log.exception("[cdc] redis connection error; retrying in 5s")
            PG.rollback()
            time.sleep(5)
        except psycopg2.Error:
            log.exception("[cdc] postgres error; retrying in 5s")
            PG.rollback()
            time.sleep(5)

def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    log.info("[cdc] starting CDC translator (group=%s consumer=%s)", GROUP, CONSUMER)
    consume_loop()

if __name__ == "__main__":
    main()
```

### Handler dispatch (`handlers/__init__.py`)

```python
from . import order_events, position_events, account_events, trade_events

# Topic prefix → handler module
ROUTES = {
    "events.order.": order_events.handle,
    "events.position.": position_events.handle,
    "events.account.": account_events.handle,
    "data.trade.": trade_events.handle,
}

def dispatch(topic: str, payload: dict, cur) -> None:
    for prefix, handler in ROUTES.items():
        if topic.startswith(prefix):
            handler(topic, payload, cur)
            return
    # unknown topic → log + skip (don't fail)
```

### Example handler (`handlers/position_events.py`)

```python
def handle(topic: str, payload: dict, cur) -> None:
    """
    Maps NT-core position events to "position" + "position_event" rows.

    Payload shape (msgpack-decoded from RedisMessageBusDatabase):
      {"event_type": "PositionOpened", "trader_id": "...", "strategy_id": "...",
       "instrument_id": "...", "position_id": "...", "side": "LONG|SHORT",
       "quantity": "1.5", "avg_px_open": "1.2345", "ts_event": 1234567890,
       ...}
    """
    event_type = topic.rsplit(".", 1)[-1]  # "opened", "changed", "closed"
    if event_type == "opened":
        cur.execute(
            """
            INSERT INTO "position" (
              id, instrument_id, account_id, strategy_id,
              side, quantity, avg_px_open, ts_init, ts_opened,
              created_at
            ) VALUES (
              %(position_id)s, %(instrument_id)s, %(account_id)s, %(strategy_id)s,
              %(side)s, %(quantity)s, %(avg_px_open)s, %(ts_event)s, %(ts_event)s,
              now()
            )
            ON CONFLICT (id) DO NOTHING
            """,
            payload,
        )
    elif event_type == "changed":
        cur.execute(
            """
            UPDATE "position"
               SET quantity = %(quantity)s,
                   avg_px_open = %(avg_px_open)s,
                   ts_event = %(ts_event)s
             WHERE id = %(position_id)s
            """,
            payload,
        )
    elif event_type == "closed":
        cur.execute(
            """
            UPDATE "position"
               SET ts_closed = %(ts_event)s,
                   closing_order_id = %(closing_order_id)s,
                   realized_pnl = %(realized_pnl)s
             WHERE id = %(position_id)s
            """,
            payload,
        )
```

---

## 6. Risk register

| Risk | Severity | Mitigation |
|---|---|---|
| Redis container down | LOW (msgbus only) | Strategy `RedisMessageBusDatabase` reconnects on flap; events buffer in mpsc channel; on extended outage, NT-core falls back to in-memory MsgBus and the in-process bridge keeps WS-2 truth flowing. |
| Redis disk fills (AOF growth) | MEDIUM | `autotrim_mins: 60` caps stream length; AOF rewrite handles compaction; existing `disk-watch.sh` alert at 10 GB free. |
| Translator lag grows under load | MEDIUM | Single Python consumer; can scale by adding `translator-2` to the same consumer group; Redis stream parallelism is per-consumer. |
| Translator crashes mid-batch | LOW | `XACK` happens after PG commit; failed messages remain `pending` and are redelivered on restart. |
| Schema mapping drift between NT-core event and PG canonical schema | MEDIUM | Idempotent INSERTs (`ON CONFLICT DO NOTHING`); soak validation queries run hourly; can replay from stream offset 0 to rebuild from scratch. |
| New container increases failure surface | LOW-MEDIUM | Existing `nt-v3-health-monitor` extended to alert on Redis health and translator heartbeat staleness. |
| Bridge and translator double-write to same row | NONE | Disjoint table sets — bridge writes WS-2 (`live_trades`, `order_events` legacy), translator writes WS-3 canonical (`"order"`, `"position"`, `"trade"`). |

**Critical rollback path**: Set `nt.message_bus.database: null` in YAML, restart strategy. NT-core falls back to in-memory MessageBus, in-process bridge keeps working, translator stops receiving events. Zero data loss to live trading.

---

## 7. Schema mapping reference

The translator targets the 17 NT-core canonical tables already applied to `nt_trading` DB (idempotent `CREATE TABLE IF NOT EXISTS` from prior Phase 1 prep). Of these, the translator actively writes 6 tables; the remaining 11 are reference data (currency, instrument, etc.) populated by NT-core via the existing `add_currency`/`add_instrument` working bindings if cache=Redis is later enabled (Phase 6).

| Canonical table | Source event(s) | Translator handler |
|---|---|---|
| `"order"` | `OrderInitialized`, `OrderAccepted`, `OrderFilled`, `OrderCanceled`, `OrderExpired`, `OrderRejected`, `OrderModified` | `order_events.handle` |
| `"order_event"` | (every order event above) | `order_events.handle` |
| `"position"` | `PositionOpened`, `PositionChanged`, `PositionClosed` | `position_events.handle` |
| `"trade"` | `OrderFilled` (one trade row per fill) | `order_events.handle` (fan-out) |
| `"account"` | `AccountState` (initial) | `account_events.handle` |
| `"account_event"` | `AccountState` (per update) | `account_events.handle` |

---

## 8. Cross-references

- [`nautilus_core/PATCHES.md`](../nautilus_core/PATCHES.md) — patches 01, 03, 04 (active); 05 (OBSOLETE under Option E)
- [`docs/RECONCILIATION_ARCHITECTURE.md`](RECONCILIATION_ARCHITECTURE.md) — bridge actor design, log-truth (§13), translator role (added)
- [`docs/STORAGE_TIERING_PLAN.md`](STORAGE_TIERING_PLAN.md) — pgBackRest covers PG; Redis AOF needs separate backup policy (added)
- [`docs/BUILD_PROCESS.md`](BUILD_PROCESS.md) — WS-3 phase plan rewritten
- [`docs/WS3_PHASE1_RUNBOOK.md`](WS3_PHASE1_RUNBOOK.md) — historical record of the Patch 05 attempt; superseded by this document

---

## 9. Decision log

| Date | Decision | Rationale |
|---|---|---|
| 2026-05-02 | Pivot from Patch 05 (cache=postgres) to Option E (msgbus=redis + CDC translator) | Patch 05 boot smoke uncovered 26 missing methods on `CachePostgresAdapter`; upstream v1.226.0 ships byte-identical adapter; full Patch 06 surface (~500 LOC across Rust + pyo3 + Python) too large for live-trading hot path. |
| 2026-05-02 | Cache backing stays in-memory for Phase 1 | Lower-risk first step; persistence-on-Redis is a Phase 6 follow-on, not a Phase 1 dependency. |
| 2026-05-02 | Translator is one out-of-process service, not per-strategy | Single consumer group sufficient for ~10 events/sec aggregate across 4 strategies; horizontal scale is trivial if needed. |
| 2026-05-02 | Bridge stays running through all phases | Provides safety net during translator development; retirement (former Phase 6 of WS-3) becomes optional. |
