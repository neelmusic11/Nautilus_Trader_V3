# Redis memory audit (2026-05-31 12:00 UTC)

## Live state at audit time

```
used_memory_human:        945.21M
used_memory_dataset:      989,996,617 (944 MiB, dataset_perc 99.98%)
maxmemory:                2 GiB
maxmemory_policy:         noeviction
total_system_memory:      31.08 GiB (32 GB host)
db0 keys:                 1,606
```

**Threshold change (this PR):**
- WARN: 512 MiB → **1.5 GiB** (was constantly tripped at 945 MiB steady state)
- CRIT: 1 GiB → **1.8 GiB** (still 200 MiB below maxmemory so we alert
  before `noeviction` starts dropping writes)

## Per-strategy memory breakdown

| Strategy | Keys | Total MiB | Per-key avg |
|---|---|---|---|
| **S4 RalliV1** | 777 | **470** | ~600 KiB |
| **S5 Elliot 30m** | 777 | **501** | ~640 KiB |
| NS4DCA-CTL | 1 | 30 | 30 MiB |
| S2 ZVWAP | 12 | 6 | 0.5 MiB |
| S3 Machete V8b | 12 | 5 | 0.4 MiB |
| S7 VisionDonchand | 12 | 5 | 0.4 MiB |
| S8 Elliot 5m | 12 | 6 | 0.5 MiB |

**S4 + S5 alone are 971 MiB** — they dominate the dataset. Everything else
is small fry.

## Root cause + the actionable fix

S4 + S5 both use `universe: []` (empty) → NT-core loads ALL ~777 Binance
USDT-M Futures instruments. NT-core's `RedisMessageBusDatabase` publishes
each instrument-load event to its own per-symbol stream
(`trader-<sid>:stream:data.instrument.BINANCE.<SYMBOL>-PERP`). The stream
list grew to 142 entries × ~5.6 KB each per symbol because **neither
config had `autotrim_mins` set** — so the streams grew unbounded.

S11 had the same pressure pattern (quote_ticks volume) and was fixed
2026-05-23 by adding `autotrim_mins: 15`. S2/S3/S7/S8 already have
`autotrim_mins: 60` and don't show the bloat because their universes
are bounded.

**This PR adds `autotrim_mins: 15` to S4 + S5** (15 min matches S11; 60
min would also work since these don't have S11's quote-tick rate, but
15 leaves a tighter ceiling). After a fleet recreate the per-instrument
streams will trim within 15 min — projecting the dataset down from
~970 MiB → **~50-100 MiB combined**, freeing >800 MiB headroom.

## Further optimisation options (ranked by leverage)

### Tier 1 — quick wins (compose-config, no NT-core change)

1. **Drop `autotrim_mins` to 30-60 across the board** (currently 15-60).
   Operating window stays well within the 200 MiB headroom and gives
   forensic value during incident triage. _Net effect: small._
2. **Verify NS4DCA's `autotrim_mins: 15` is still right** — at 30 MiB
   on one stream it's the second-biggest single allocation. Could be
   tightened to 10 min if the operator doesn't replay history.
3. **Set `maxmemory-policy: allkeys-lru`** if the CDC translator can
   re-fetch dropped state from PG — converts a hard fail at 2 GiB into
   silent eviction of the oldest streams. **Caution:** this is a
   correctness/durability trade — only if the translator is robust to
   missed events. Today it's `noeviction` which preserves correctness.

### Tier 2 — strategy-config changes

4. **Bound S4 + S5 universes** — empty `universe: []` triggers 777-symbol
   load. If the strategies actually trade ≤50 symbols, set
   `universe: [...]` explicitly. Cuts instrument streams 15x. (Need
   strategy author input on whether dynamic discovery is required.)
5. **Disable `stream_per_topic`** — set `false` in message_bus config.
   _Caveat_: NT-core v1.224.0 publishes per-topic regardless of this
   flag (per the comment in `ns4dca_ctl_nt_config.yaml:105`). Worth
   re-verifying on the current pinned NT-core version.

### Tier 3 — NT-core / infra changes

6. **MessageBus topic exclusions** — if NT-core exposes a "do not publish
   these topics" config, drop `data.instrument.*` since it's never
   actually consumed by the CDC translator (the translator works from
   `command.*`, `order.*`, `position.*` topics). Need to read NT-core
   `MessageBusConfig` to confirm whether a `subscribe_topics` allowlist
   or `exclude_topics` is available.
7. **Compress stream values** — NT-core's `encoding: msgpack` is already
   set; the next step would be value compression (Snappy / LZ4). Likely
   needs an NT-core change since `XADD` doesn't support per-stream
   compression natively.
8. **Per-topic autotrim** — current `autotrim_mins` is one number per
   strategy. Could be per-topic (instrument streams trim aggressively,
   order-event streams keep 60min for replay). Needs NT-core change.

### Tier 4 — architecture

9. **Move per-instrument data off Redis** — the
   `data.instrument.<SYMBOL>` stream pattern is a poor fit for Redis
   Streams (one stream per symbol → tens of thousands of keys at scale).
   A single keyspace under HSET would be denser. But this is an NT-core
   architectural change, out of scope for Phase A.

## Rollout for this PR's changes

```bash
# 1. NT-V3 health-monitor picks up new thresholds on restart
docker compose up -d health-monitor

# 2. Fleet recreate so S4 + S5 pick up the new strategy_config.yaml
cd /home/neelesh/NT-V3
bash scripts/fleet-restart.sh --recreate --gap 150 \
     --only s4-ralli-v1,s5-elliot-v5ho-30m

# 3. Wait 15-30 minutes for autotrim to settle
sleep 1800

# 4. Verify
docker exec nt-v3-redis redis-cli INFO memory | grep -E "used_memory_human|used_memory_dataset"
# Expected: used_memory_human drops from ~945M to ~150M (S4+S5 ~50M each)
```
