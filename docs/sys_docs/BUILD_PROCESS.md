# NT-V3 Build Process — Active Workstreams

_Last updated: 2026-05-01_

This document is the **single entry point** for all in-flight NT-V3 development work. Every active workstream is listed here with status, branch, and next action. New work should be added as a new workstream section before starting.

---

## Active workstreams

### WS-1 — Storage Tiering

| Property | Value |
| --- | --- |
| Goal | Replace pg_dump with pgBackRest (live mirror) + CSV+zstd cold tier (per STORAGE_TIERING_PLAN.md v3 decision); enforce hot-tier retention |
| Architecture | [STORAGE_TIERING.md](STORAGE_TIERING.md) |
| Plan | [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md) |
| Branch | `Test` |
| State | Stage 1 ✅ committed at `a2eceba` (WAL kill, 15 GB reclaimed). **Resume at Stage 2.** |
| Owner | Operator (handed off 2026-04-30 evening) |
| Hard dependency | ~~WS-2 Stage 5 must land before WS-1 Stage 2~~ — **gate REMOVED 2026-05-01.** WS-2 Stage 5 was re-scoped after verification revealed all four tables are still live; see [`STORAGE_TIERING_PLAN.md`](STORAGE_TIERING_PLAN.md) (Handover state) and [`RECONCILIATION_PLAN.md`](RECONCILIATION_PLAN.md) for details. WS-1 Stage 2 is now unblocked. |
| Forward note | Stage 2 retention rules and Stage 4 CSV+zstd writer must include the `nautilus_*` tables created in WS-3 Phase 1 — see WS-3 forward dependencies |

### WS-2 — Reconciliation Refactor (NT-core-native, INTERIM)

| Property | Value |
| --- | --- |
| Goal | Replace custom DB-driven reconciler with NT Cache projection; eliminate the re-latch bug; add stablecoin guard |
| Architecture | [_archive/RECONCILIATION_ARCHITECTURE.md](_archive/RECONCILIATION_ARCHITECTURE.md) (archived) |
| Plan | [RECONCILIATION_PLAN.md](RECONCILIATION_PLAN.md) |
| Branch | NT-V3 `Test` (docs); Strategies `feature/week1-audit-fixes` (bridge code) |
| State (2026-05-01) | **WS-2 COMPLETE.** Stages 0-4 shipped + verified (5h+ production soak: 4/4 strategies healthy, zero MISSED_INSERTED, zero stablecoins). Stage 5 RE-SCOPED (4 "dead" tables dormant-but-live; drops deferred to WS-3 Phase 6). Stage 6 wrap shipped. WS-3 Phase 1 unblocked. |
| Trigger | Production bug observed 2026-04-30: ZRO and 8 other symbols re-latch-looped on `ns4dca`; stablecoins (USDC, USDTUSD) adopted as positions |
| Status | **Interim architecture — succeeded by WS-3.** The `_project_cache_to_pg` method introduced in Stage 3b becomes redundant once WS-3 ships and is deleted in WS-3 Phase 5. |
| Commits | NT-V3 `Test`: 7699d38 docs · 167ae70 venue-fix · 3ad60c3 WS-3 docs · 298443c 3c-deferral. Strategies `feature/week1-audit-fixes`: cec9329 venue-fix · 6087659 NT-core-native projection · b75b6cc stablecoin filter hotfix |

### WS-2.1 — Log-truth migration (post-WS-2 hardening, in flight)

| Property | Value |
| --- | --- |
| Goal | Close cross-strategy cache pollution and make the log (`live_trades` + `order_events`) the single source of strategy entry truth. Layered defense: L1 spot-adapter stablecoin filter (already shipped) + L2 NT-core auto-adoption ON + L3 bridge log-truth filter + L4 central SDK API. |
| Architecture | [_archive/RECONCILIATION_ARCHITECTURE.md §13](_archive/RECONCILIATION_ARCHITECTURE.md#13-log-truth-principle-post-2026-05-01-incident-learning) (archived) |
| Plan | [LOG_TRUTH_MIGRATION_PLAN.md](LOG_TRUTH_MIGRATION_PLAN.md) — 7 stages, 22 audit findings traced |
| CHANGELOG | [`[3.1.10]`](../CHANGELOG.md) (shipped) |
| Branch | NT-V3 `Test` (docs + NT-core revert); Strategies `feature/week1-audit-fixes` (bridge + strategy migrations) |
| Scope | 4 live strategies only — `ns4dca-ctl` (S11), `s1-vd` (S1 V1), `s1-vd-v12-bidir` (S1 V1.2), `at-v11-ho` (S6 AT-V11). `strategy_league/` and `*_Futures.py` variants out of scope. |
| State (2026-05-01) | **Pre-deploy.** Patch-02 attempt (commit `5d252e0`) shipped earlier today and introduced a regression on at-v11-ho (row 477 wrongly closed because NT-core gate prevented venue rediscovery of own DOGE-PERP). Manual recovery applied; bridge re-closed it on next cycle. Decision: revert patch 02 and ship the log-truth principle instead. AT_V11 is currently in degraded state (DOGE on venue, no cache, no log). Demo mode allows aggressive deploy. |
| Trigger | 2026-05-01 06:01 UTC: AT_V11 opened DOGE-PERP on shared futures account; S1_VD and S1_VD_V12_bidir adopted phantom DOGE-PERP positions into their caches via NT-core's `_check_positions_consistency` (PG rows 478, 479). Immediate venue-trade risk if any S1_VD exit signal had fired for DOGE. |
| Audit findings | [LOG_TRUTH_MIGRATION_PLAN.md "Audit findings traceability"](LOG_TRUTH_MIGRATION_PLAN.md) — D1, D1b, D2, D3, D4, A1-A10 each mapped to a stage |
| Next action | Stage 0 — pre-flight verification (read-only inventory). See plan doc. |

### WS-3 — NT-core canonical PG persistence via Redis MessageBus + CDC translator (END-STATE)

| Property | Value |
| --- | --- |
| Goal | Populate NT-core's canonical PG schema (`"order"`, `"order_event"`, `"position"`, `"trade"`, `"account"`, `"account_event"`, …) by consuming events from NT-core's Redis MessageBus stream via a small out-of-process CDC translator service. Provides the same end-state visibility (NT-core canonical schema queryable in PG) without patching NT-core's incomplete `CachePostgresAdapter`. |
| Architecture | [`WS3_OPTION_E_PLAN.md`](WS3_OPTION_E_PLAN.md) — canonical plan as of 2026-05-02 pivot. [_archive/RECONCILIATION_ARCHITECTURE.md](_archive/RECONCILIATION_ARCHITECTURE.md) (archived) — bridge actor + translator role. |
| Branch | `main` (Phase 1 was attempted directly on `main` after PR #2 merge; Patch 05 reverted; pivot lands on `main`). |
| State | **Phase 5 (fleet-wide rollout) SHIPPED 2026-05-03** in `[3.1.14]`. All 4 strategies on Redis MsgBus. Phase 6 (cache=redis) and Phase 7 (bridge retirement) **formally CANCELLED** as production-readiness work — see [`WS3_OPTION_E_PLAN.md`](WS3_OPTION_E_PLAN.md) §0 final-state decision log. Original pivot context: 2026-05-02 boot smoke uncovered `CachePostgresAdapter` partial (15 of 41 methods); upstream v1.225.0/v1.226.0 byte-identical. |
| Trigger | NT-core-native mandate + canonical-schema visibility for analytics, while staying on NT-core's officially-maintained code paths (`RedisMessageBusDatabase` is complete and kernel-wired natively). |
| Forward note | **End-state architecture (decided 2026-05-03)**: two writers permanent. Bridge actor (`NUIBridgeActor`, in-process per strategy) writes WS-2 schema (`live_trades`, `order_events`); CDC translator (out-of-process, single instance) writes WS-3 canonical NT-core schema. Disjoint table sets, no contention, ~zero operational cost of running both. Bridge retirement is **off the roadmap** — see WS3_OPTION_E_PLAN §0.1-0.2 for the rationale (independent failure domains, different update cadences, forensic redundancy, strategy-friendly schema, log-truth filter ownership). |

---

## Sequencing & sync gates

```text
   timeline →                                                  
   ┌───────────────────────── 2026-04-30 → 2026-05-XX → 2026-06-XX ─────────┐
   │                                                                        │
   │  WS-1   Stage 1 ✅ → Stage 2 → 3 → 4 → 5 → 6                           │
   │  (Test)                                                                │
   │                                                                        │
   │                                              │                         │
   │  WS-2   Stage 0 → 1 → 2 → 3 → 4 → 5 → 6 ────┘                          │
   │  (new branch)                          │                               │
   │                                        │ ─── HAND-OFF ───              │
   │                                        ▼                               │
   │  WS-3 (Option E — REVISED 2026-05-02)                                   │
   │                                                                         │
   │  Phase 1 → 2 → 3 → 4 → 5 ✅  |  Phase 6 ❌ CANCELLED  |  Phase 7 ❌      │
   │                                                                         │
   │  • Phase 1 — Redis infra (zero strategy touch)               SHIPPED    │
   │  • Phase 2 — CDC translator service                          SHIPPED    │
   │  • Phase 3 — Strategy YAML wiring (canary first)             SHIPPED    │
   │  • Phase 4 — Smoke + soak (canary acceptance)                SHIPPED    │
   │  • Phase 5 — Extend to remaining 3 strategies                SHIPPED    │
   │  • Phase 6 — Cache backing on Redis (optional)               CANCELLED  │
   │  • Phase 7 — Bridge retirement (DROP TABLE live_trades)      CANCELLED  │
   │                                                                         │
   │  End-state: bridge writes WS-2 schema; translator writes canonical.     │
   │  Two writers permanent. See WS3_OPTION_E_PLAN.md §0 for full rationale. │
   │                                                                         │
   │  Soft coordination: WS-2 Stage 4 (deploy) and WS-1 Stage 3              │
   │  (pgBackRest) both touched prod infra — staggered by ≥24h.              │
   │  WS-3 Phase 1 landed AFTER WS-1 Stage 3 so pgBackRest covered           │
   │  the new nautilus_* tables from day one.                                │
   └────────────────────────────────────────────────────────────────────────┘
```

| Gate | From | To | Reason |
| --- | --- | --- | --- |
| ~~**Hard sync gate (WS-1↔WS-2)**~~ | ~~WS-2 Stage 5 (drop dead tables)~~ | ~~WS-1 Stage 2 (hot-tier retention)~~ | **REMOVED 2026-05-01.** Stage 5 verification revealed the four "dead" tables (`fills`, `position_snapshots`, `position_check_events`, `reconciliation_events`) are still actively populated. Stage 5 was re-scoped to a no-op for WS-2 (drops deferred to WS-3 Phase 6). Retention plan treats these as zero-row audit tables (no-op). See [`STORAGE_TIERING_PLAN.md`](STORAGE_TIERING_PLAN.md) Handover state. |
| **Hand-off gate (WS-2→WS-3)** | WS-2 Stage 6 (final commits) | WS-3 Phase 1 (parallel writes) | WS-3 builds on WS-2's Cache-as-truth model. Stage 3b's `_project_cache_to_pg` must exist and be stable so WS-3 Phase 2 can verify equivalence between projection and `nautilus_positions`. |
| **Coverage gate (WS-1→WS-3)** | WS-1 Stage 3 (pgBackRest live) | WS-3 Phase 1 (enable CachePostgresDatabase) | New `nautilus_*` tables should be covered by pgBackRest WAL stream from creation. If WS-3 Phase 1 lands first, pgBackRest will pick them up automatically once Stage 3 enables — but better ordering: WS-1 Stage 3 first, then WS-3 Phase 1. |
| Soft coordination | WS-2 Stage 4 (deploy) | WS-1 Stage 3 (pgBackRest) | Both touch production infra; avoid two simultaneous prod changes. Stagger by ≥24 h. |
| Independent | All other stages | All other stages | No coupling — work in parallel. |

## Branching rules

- **`main`** — always green. All three workstreams merge here at completion.
- **`Test`** — reserved for WS-1 Storage Tiering. Stage 1 already committed there.
- **WS-2 branch** — new branch off `main`, name `recon-refactor` (or as preferred). Do NOT branch off `Test`.
- **WS-3 branch** — new branch off `main`, name `ws3-nt-canonical` (or as preferred). Do NOT branch off `Test` or the WS-2 branch.
- Never cross-merge between branches directly. All three workstreams merge to `main` at completion of their final stage/phase.

## Table ownership zones (target state under WS-3 Option E)

```text
   ┌─── ONE PG CLUSTER, THREE OWNERSHIP ZONES (REVISED 2026-05-02) ──────────┐
   │                                                                        │
   │  ZONE                  WRITER                    READS                 │
   │  ────────────────────  ────────────────────────  ────────────────────  │
   │  Marketdata            nt-v3-binance-data-       Strategies (boot      │
   │  candles, candles_5m,  updater container         warmup), DBV3         │
   │  funding_rates,        (REST polls)              freshness check       │
   │  market_caps                                                           │
   │                                                                        │
   │  NT-core canonical     nt-v3-cdc-translator      Manager (UI),         │
   │  "order"               container — consumes      strategy restart      │
   │  "order_event"         from Redis MessageBus     (future Phase 6,      │
   │  "position"            stream that NT-core       Cache rebuild from    │
   │  "trade"               publishes natively from   Redis-cache backing), │
   │  "account"             every running strategy.   Telegram relay,       │
   │  "account_event"       Idempotent INSERTs +      analytics             │
   │  + reference data      ON CONFLICT updates.                            │
   │  ("currency",          SINGLE WRITER             READ-ONLY for         │
   │  "instrument", ...)    per table                 everyone else         │
   │                                                                        │
   │  NUI metadata + WS-2   NUIBridgeActor (in-       Manager (UI),         │
   │  projection            process per strategy)     audit / analytics,    │
   │  live_trades,          subscribed to NT-core's   Telegram relay,       │
   │  order_events,         in-memory MessageBus —    bridge reconcile      │
   │  reconciliation_log,   _project_cache_to_pg.     loop                  │
   │  equity_snapshots,     STAYS RUNNING through                           │
   │  live_trades_metadata, all WS-3 phases as the                          │
   │  nui_*, portfolio_stats WS-2 truth source.                             │
   │                                                                        │
   │  ALL THREE ZONES PROTECTED BY:                                         │
   │    • pgBackRest WAL stream  (covers entire PG cluster automatically)   │
   │    • CSV+zstd cold writer   (NT-core canonical tables included from    │
   │                              Phase 1; the 6-table active set is the    │
   │                              same one the translator writes)           │
   │    • WS-1 Stage 2 retention (rules per table; canonical tables get     │
   │                              their own retention windows)              │
   │                                                                        │
   │  REDIS PROTECTED BY:                                                   │
   │    • AOF persistence (everysec fsync) — survives Redis restart         │
   │    • In-host volume bind-mount; backed up via host-level snapshot      │
   │    • NT-core auto-trim of stream entries > 60 min keeps disk bounded   │
   └────────────────────────────────────────────────────────────────────────┘
```

## WS-3 — phased migration plan (Option E, REVISED 2026-05-02)

The original 6-phase plan assumed `CachePostgresAdapter` was complete in pristine NT-core. The 2026-05-02 boot smoke falsified that assumption (see [`WS3_OPTION_E_PLAN.md`](WS3_OPTION_E_PLAN.md) §1). The revised plan uses NT-core's complete, kernel-wired `RedisMessageBusDatabase` as a publish channel and a small CDC translator service to consume + project to canonical PG tables. Bridge stays running as the WS-2 truth source through all phases.

```text
   PHASE 1 — Redis infra + CDC translator + canary  (LOW RISK · 24h soak)
   ────────────────────────────────────────────────────────────────────
   • Add nt-v3-redis service (redis:7-alpine, AOF persistence,
     noeviction policy, no RDB)
   • Add nt-v3-cdc-translator service (Python, ~400 LOC)
     - Consumes from Redis msgbus stream as XREAD consumer group
     - Idempotent INSERTs / ON CONFLICT updates into canonical PG
       tables ("order", "position", "trade", "account", ...)
   • One canary strategy (ns4dca-ctl) gets:
       nt.message_bus.database.type: redis
   • All other strategies stay in-memory MessageBus (no change)
   • Bridge KEEPS writing live_trades on canary AND others — unchanged
   • Soak: 24h. Verify translator lag < 60s, canonical row counts
     populate, bridge↔canonical position-count convergence.
   • Rollback: set nt.message_bus.database: null in canary YAML, restart.
     Strategy returns to in-memory MsgBus. Bridge unaffected.


   PHASE 2 — Extend Redis MsgBus to remaining strategies  (~6h/strategy)
   ────────────────────────────────────────────────────────────────────
   • One at a time, with a 6-h soak between each:
       s1-vd, s1-vd-v12-bidir, at-v11-ho
   • Each gets the same nt.message_bus.database.type: redis stanza
   • Translator (single instance) handles all 4 traders' streams via
     consumer group — no service scaling needed at this volume
   • Soak: 6h per strategy, 24h after the last one is added


   PHASE 3 — Backfill historical canonical schema (optional)
   ────────────────────────────────────────────────────────────────────
   • If we want the canonical tables to have full history (not just
     events from Phase 1+ onward), backfill from live_trades using a
     one-shot migration script.
   • Or: accept that canonical tables only have data from Phase 1
     onward and treat live_trades as the historical record.
   • This phase is OPTIONAL — the system works either way.


   PHASE 4 — Migrate read consumers to canonical tables  (incremental)
   ────────────────────────────────────────────────────────────────────
   • Migrate one read consumer at a time:
       Manager UI position list:    live_trades → "position"
       Telegram alerts:             order_events → "order_event"
       Analytics queries:           live_trades → "position" + "order"
   • Each migration is a code change in the read consumer; live_trades
     stays as a fallback for the migration window.
   • Soak: 1 week per consumer.
   • Rollback: revert the consumer's query.


   PHASE 5 (OPTIONAL) — Cache backing on Redis
   ────────────────────────────────────────────────────────────────────
   • Add nt.cache.database.type: redis to strategy configs (per-canary
     rollout, same pattern as Phase 1/2).
   • NT-core's CacheDatabaseAdapter (Redis variant — fully implemented
     in redis/cache.rs, unlike the partial CachePostgresAdapter) handles
     cache state persistence.
   • Strategy boot becomes ~10s faster on cold start (no Binance
     re-query for instrument list / open positions).
   • Optional — Phase 1 works with cache=in-memory.


   PHASE 6 (OPTIONAL, MUCH LATER) — Bridge retirement
   ────────────────────────────────────────────────────────────────────
   • Once translator has been writing canonical schema cleanly for
     weeks/months and all consumers have migrated (Phase 4 complete):
       - Retire NUIBridgeActor (in-process subscriber)
       - DROP TABLE live_trades, order_events (legacy WS-2 schema)
   • Optional — the bridge is well-audited and there's no urgency.
     Many production systems will choose to keep it indefinitely as a
     safety net.
```

## No-regression scorecard (WS-3 end-state)

```text
   ┌────────────────────────────────────────────────────────────────────┐
   │ NUI capability before/after WS-3 — every existing function audited │
   ├────────────────────────────────────────────────────────────────────┤
   │ Same UI screens (12)                          ✅ all preserved     │
   │ Same column names (via VIEW)                  ✅ no UI rewrite     │
   │ Same SSE event types (17)                     ✅ all preserved     │
   │ Same controls (start/pause/exit/etc)          ✅ all preserved     │
   │ Same audit / risk / heartbeats                ✅ all preserved     │
   │ Same Telegram integrations                    ✅ all preserved     │
   │ Same persistence (every datum saved)          ✅ all preserved     │
   │ Same backup (pgBackRest + Parquet)            ✅ all preserved     │
   │ Same recovery scenarios                       ✅ all preserved     │
   │ Account balance display (currently broken)    🟢 FIXED             │
   │ Order audit completeness                      🟢 IMPROVED          │
   │ Strategy restart speed (60s → ~5s)            🟢 ~12× faster       │
   │ Bridge code complexity                        🟢 ~30% smaller      │
   │ Schema drift between Cache & projection       🟢 ELIMINATED        │
   │                                                                    │
   │ Regressions: ZERO    Net improvements: 5                           │
   └────────────────────────────────────────────────────────────────────┘
```

## NUI read source map (WS-3 end-state)

```text
   UI PANEL                     CANONICAL SOURCE        ENRICHED WITH
   ───────────────────────────  ──────────────────────  ────────────────────
   Open positions table         nautilus_positions      live_trades_metadata
   Position symbol/side/qty     nautilus_positions      —
   Entry / exit price           nautilus_positions      —
                                .avg_px_open/close
   Realized PnL                 nautilus_positions      —
                                .realized_pnl
   uPnL (live)                  UPNL_TICK NOTIFY        —
                                (strategy-driven)
   entry_tag, regime_state,     —                       live_trades_metadata
     hold_bars, recon_status                             (NUI-owned)
   Order audit / Failed entries nautilus_orders         order_events
                                                         .dismissed_at
   Fill history                 nautilus_trades         —
   Account balance / wallet     nautilus_accounts       —
                                .balances_*
   Equity curve                 equity_snapshots        —
                                (already NUI-owned)
   Recon audit timeline         reconciliation_log      —
                                (NUI-owned)
   Heartbeats / risk / cmds     nui_*                   —
   Charts (candles, funding)    candles, funding_rates  —
                                (marketdata zone)
```

## Risk management

```text
                ┌─── PRODUCTION SAFETY MATRIX ─────────────────┐
                │                                              │
   Risky stages │  WS-1 Stage 1 (✅ done — disk I/O change)    │
                │  WS-1 Stage 5 (pg_dump decommission)         │
                │  WS-2 Stage 2 (hard delete from live_trades) │
                │  WS-2 Stage 4 (production deploy of recon)   │
                │                                              │
   Mitigation   │  • Each has a verify-before-destroy gate     │
                │  • Pre-action snapshot for restore           │
                │  • One stage in flight at a time across      │
                │    both workstreams — never two prod         │
                │    changes simultaneously                    │
                │  • Both plans have rollback sections         │
                └──────────────────────────────────────────────┘
```

---

## Deferred follow-ups (track to closure POST-WS-1+WS-2)

These are known, defensible-to-defer issues uncovered while scoping the active workstreams. They are explicitly **out of scope** for both WS-1 and WS-2 to keep blast radius bounded. After both ship, work through this list.

### F-1 — Tighten data-updater 1h schedule

| Field | Value |
| --- | --- |
| Identified | 2026-04-30 |
| Source | Reconciliation refactor scoping; documented in [_archive/RECONCILIATION_ARCHITECTURE.md §5.7](_archive/RECONCILIATION_ARCHITECTURE.md) (archived) |
| Symptom | After 2026-04-30 12:00 UTC system reboot, all 4 strategy containers BLOCK_START-looped 10 times each. Root cause: data-updater fixed-slot 1h schedule has 2h40m+ gaps (e.g. `09:10 → 12:10`); DBV3 startup safety check rejects when 1h candles are >4h stale. Reboot at 12:00 hit the gap. |
| Why deferred | Fix touches the marketdata-ingestion path which is unrelated to either active workstream. Mixing it in would balloon WS-2 scope and risk the cleaner refactor. |
| Resolution options | (a) Tighten 1h schedule to every hour. (b) Drive 1h aggregation off NT's WS bar stream (continuous). (c) Lower DBV3 freshness tolerance to match schedule. Pick during follow-up triage. |
| Tracking | This entry is the canonical record. Open a ticket when starting. |

### F-2 — `fills` / `position_snapshots` / etc. — already addressed by WS-2 Stage 5

Originally a deferred follow-up but folded into WS-2 plan. No separate action needed.

---

## Status board (quick reference)

```text
              ┌─── WS-1 Storage ───┬─── WS-2 Reconciliation ──┬─── WS-3 NT-canonical PG ────┐
   Doc       │ ✅ STORAGE_TIERING  │ ✅ RECONCILIATION_         │ ✅ WS3_OPTION_E_PLAN.md      │
             │ ✅ STORAGE_TIERING_ │    ARCHITECTURE §1-13      │    (canonical, restructured  │
             │    PLAN             │ ✅ RECONCILIATION_PLAN     │     2026-05-03 with §0 final-│
             │                     │                            │     state decision log)      │
   Stage     │ Stage 1 ✅          │ Stage 0 ✅ json.dumps      │ Phase 1 ✅ Redis infra       │
             │ ✅ WAL kill          │ Stage 1 ✅ classify        │ Phase 2 ✅ CDC translator    │
             │   (a2eceba)         │ Stage 2 ✅ delete + close  │ Phase 3 ✅ canary YAML       │
             │                     │ Stage 3 ✅ NT-Cache→PG     │ Phase 4 ✅ smoke + soak       │
             │ Stage 2 ⏳ hot-tier  │   3a ✅ stablecoin guard   │ Phase 5 ✅ fleet rollout      │
             │   retention (real    │   3b ✅ Cache→PG project   │   ([3.1.14] 2026-05-03)      │
             │   trim verifying     │   3c ⏭ deferred / moot     │ Phase 6 ❌ CANCELLED         │
             │   2026-05-04+)       │   3d ✅ startup sweep      │   (cache=redis was opt-in)   │
             │ Stage 3 ✅ pgBackRest│   3e ✅ tests + wire-up    │ Phase 7 ❌ CANCELLED         │
             │   live mirror        │ Stage 4 ✅ deploy + soak    │   (bridge stays permanent)   │
             │ Stage 4 ✅ CSV+zstd  │   regression caught + fix  │                              │
             │   cold writer        │   committed (b75b6cc)      │ Production-readiness gate    │
             │ Stage 5 ⏭ no-op      │ Stage 5 ⏭ RE-SCOPED        │   5/10 items shipped today;  │
             │   (re-scoped)        │   verification: 4 tables   │   5 remain (24h soak, DR     │
             │ Stage 6 ✅ DR drills  │   dormant-but-live; bridge │   drill, Redis-loss, hot-    │
             │   (5/5 PASS — re-    │   keeps reading them per   │   tier-trim verify,          │
             │   run vs canonical   │   final-state decision)    │   [3.1.16] gate close).      │
             │   pending post-soak) │ Stage 6 ✅ wrap shipped     │ Target: 2026-05-07.          │
   ─────────────────────────────────────────────────────────────────────────────────────────────
   Branch    │ main (Test merged)  │ Strategies feature/        │ main (post-pivot, no         │
             │                     │  week1-audit-fixes;        │  separate branch)            │
             │                     │  merged via PR #2          │                              │
   Risk      │ Low (post-shipping) │ DEPLOYED — clean since     │ Low (Phase 5 shipped clean;  │
             │                     │   2026-04-30 21:42 UTC     │  2 regressions caught +      │
             │                     │                            │  fixed during rollout)       │
   ───────────┴─────────────────────┴────────────────────────────┴──────────────────────────────┘

   Legend:  ✅ done   🔄 in flight   ⏳ pending   ⏭ deferred / re-scoped   ❌ cancelled
```

### Status board addendum — WS-2.1 (log-truth migration)

| Stage | State | Notes |
| --- | --- | --- |
| 0 — Pre-flight verification | ⏳ pending | Read-only; awaits operator GO |
| 1 — Revert NT-core patch 02 | ⏳ pending | Source revert + 4 test removals + PATCHES.md/VENDORED_FROM.md cleanup |
| 2 — Bridge log-truth filter | ⏳ pending | Replaces NETTING-default skip in `_project_cache_to_pg` (commit `9b03c6d`) |
| 3a — Strategy `close_position` migration | ⏳ pending | 2 sites: `VisionDonchianV1C_NT.py:1639`, `VisionDonchianV1_2_NT.py:1636` |
| 3b — Strategy cache-read filter | ⏳ pending | 4 strategies, 1 site each + new `strategies/shared/log_truth.py` helper |
| 4 — Build runner image `:log-truth` | ⏳ pending | ~10-15 min Cython + Rust |
| 5a — Stranded-position diff (venue ↔ PG) | ⏳ pending | Operator-driven; row 477 + any others |
| 5b — Promote + recreate at-v11-ho | ⏳ pending | Restores DOGE management; 90s healthy + verify |
| 6 — Roll s1-vd, s1-vd-v12, ns4dca-ctl | ⏳ pending | Sequential restarts |
| 7 — Soak (24h or shorter) + finalize | ⏳ pending | Push commits; finalize CHANGELOG `[3.1.10]`; future-strategy onboarding rule |

Plan doc: [LOG_TRUTH_MIGRATION_PLAN.md](LOG_TRUTH_MIGRATION_PLAN.md). Architecture: [_archive/RECONCILIATION_ARCHITECTURE.md §13](_archive/RECONCILIATION_ARCHITECTURE.md#13-log-truth-principle-post-2026-05-01-incident-learning) (archived).

---

## Cross-references

- [ARCHITECTURE.md](ARCHITECTURE.md) — overall NT-V3 system architecture
- [STORAGE_TIERING.md](STORAGE_TIERING.md) — WS-1 architecture
- [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md) — WS-1 staged plan
- [_archive/RECONCILIATION_ARCHITECTURE.md](_archive/RECONCILIATION_ARCHITECTURE.md) (archived) — WS-2 architecture (§13 also covers WS-3 end-state succession)
- [RECONCILIATION_PLAN.md](RECONCILIATION_PLAN.md) — WS-2 staged plan
- the NT-core-native architecture mandate (V2 dev repo, internal audit doc) — NT-core-native directive that both WS-2 (interim) and WS-3 (end-state) honor
- NT-core source: `nautilus_trader/cache/database.py` (`CachePostgresDatabase`) — the WS-3 enabler
