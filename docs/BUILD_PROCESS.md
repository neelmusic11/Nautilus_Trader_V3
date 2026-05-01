# NT-V3 Build Process — Active Workstreams

_Last updated: 2026-05-01_

This document is the **single entry point** for all in-flight NT-V3 development work. Every active workstream is listed here with status, branch, and next action. New work should be added as a new workstream section before starting.

---

## Active workstreams

### WS-1 — Storage Tiering

| Property | Value |
| --- | --- |
| Goal | Replace pg_dump with pgBackRest (live mirror) + Parquet cold tier; enforce hot-tier retention |
| Architecture | [STORAGE_TIERING.md](STORAGE_TIERING.md) |
| Plan | [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md) |
| Branch | `Test` |
| State | Stage 1 ✅ committed at `a2eceba` (WAL kill, 15 GB reclaimed). **Resume at Stage 2.** |
| Owner | Operator (handed off 2026-04-30 evening) |
| Hard dependency | ~~WS-2 Stage 5 must land before WS-1 Stage 2~~ — **gate REMOVED 2026-05-01.** WS-2 Stage 5 was re-scoped after verification revealed all four tables are still live; see [`STORAGE_TIERING_PLAN.md`](STORAGE_TIERING_PLAN.md) (Handover state) and [`RECONCILIATION_PLAN.md`](RECONCILIATION_PLAN.md) for details. WS-1 Stage 2 is now unblocked. |
| Forward note | Stage 2 retention rules and Stage 4 Parquet writer must include the `nautilus_*` tables created in WS-3 Phase 1 — see WS-3 forward dependencies |

### WS-2 — Reconciliation Refactor (NT-core-native, INTERIM)

| Property | Value |
| --- | --- |
| Goal | Replace custom DB-driven reconciler with NT Cache projection; eliminate the re-latch bug; add stablecoin guard |
| Architecture | [RECONCILIATION_ARCHITECTURE.md](RECONCILIATION_ARCHITECTURE.md) |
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
| Architecture | [RECONCILIATION_ARCHITECTURE.md §13](RECONCILIATION_ARCHITECTURE.md#13-log-truth-principle-post-2026-05-01-incident-learning) |
| Plan | [LOG_TRUTH_MIGRATION_PLAN.md](LOG_TRUTH_MIGRATION_PLAN.md) — 7 stages, 22 audit findings traced |
| CHANGELOG | [`[3.1.10]`](../CHANGELOG.md) (planned, not yet shipped) |
| Branch | NT-V3 `Test` (docs + NT-core revert); Strategies `feature/week1-audit-fixes` (bridge + strategy migrations) |
| Scope | 4 live strategies only — `ns4dca-ctl` (S11), `s1-vd` (S1 V1), `s1-vd-v12-bidir` (S1 V1.2), `at-v11-ho` (S6 AT-V11). `strategy_league/` and `*_Futures.py` variants out of scope. |
| State (2026-05-01) | **Pre-deploy.** Patch-02 attempt (commit `5d252e0`) shipped earlier today and introduced a regression on at-v11-ho (row 477 wrongly closed because NT-core gate prevented venue rediscovery of own DOGE-PERP). Manual recovery applied; bridge re-closed it on next cycle. Decision: revert patch 02 and ship the log-truth principle instead. AT_V11 is currently in degraded state (DOGE on venue, no cache, no log). Demo mode allows aggressive deploy. |
| Trigger | 2026-05-01 06:01 UTC: AT_V11 opened DOGE-PERP on shared futures account; S1_VD and S1_VD_V12_bidir adopted phantom DOGE-PERP positions into their caches via NT-core's `_check_positions_consistency` (PG rows 478, 479). Immediate venue-trade risk if any S1_VD exit signal had fired for DOGE. |
| Audit findings | [LOG_TRUTH_MIGRATION_PLAN.md "Audit findings traceability"](LOG_TRUTH_MIGRATION_PLAN.md) — D1, D1b, D2, D3, D4, A1-A10 each mapped to a stage |
| Next action | Stage 0 — pre-flight verification (read-only inventory). See plan doc. |

### WS-3 — NT-core canonical PG persistence (END-STATE) — proposed

| Property | Value |
| --- | --- |
| Goal | Enable NT-core's `CachePostgresDatabase` so NT itself owns its tables (`nautilus_orders`, `nautilus_trades`, `nautilus_positions`, `nautilus_accounts`, `nautilus_instruments`). NUI manager reads them directly (read-only) JOINed with our `live_trades_metadata` table for business context. Eliminates `live_trades` projection drift permanently. |
| Architecture | [RECONCILIATION_ARCHITECTURE.md §12](RECONCILIATION_ARCHITECTURE.md#12-end-state-succession--ws-3-nt-core-canonical-pg-persistence) — end-state succession |
| Branch | new branch off `master` (do NOT use `Test` or WS-2 branch); name suggested `ws3-nt-canonical` |
| State | Confirmed 2026-05-01 by operator. **Starts after WS-2.1 ships** (log-truth principle must hold under WS-3 too). |
| Trigger | "real money, no silly mistakes" + NT-core-native mandate: WS-2 leaves a projection table (`live_trades`) that duplicates NT-state. WS-3 removes that duplication by routing NT-state to NT's own tables and limiting our writes to business metadata only. |
| Forward note | Log-truth principle from WS-2.1 carries forward — `nautilus_positions` table will be filtered through the same log-truth check (or replaced with VIEW that JOINs against the `live_trades_metadata` log truth). |

---

## Sequencing & sync gates

```text
   timeline →                                                  
   ┌───────────────────────── 2026-04-30 → 2026-05-XX → 2026-06-XX ─────────┐
   │                                                                        │
   │  WS-1   Stage 1 ✅                                                     │
   │  (Test)              │                                                 │
   │                      │ ─── HARD SYNC GATE ─── (WS-2 Stage 5            │
   │                      │     drops dead tables before retention designed)│
   │                      ▼                                                 │
   │                      Stage 2 → 3 → 4 → 5 → 6                           │
   │                                                                        │
   │                                              │                         │
   │  WS-2   Stage 0 → 1 → 2 → 3 → 4 → 5 → 6 ────┘                          │
   │  (new branch)                          │                               │
   │                                        │ ─── HAND-OFF ───              │
   │                                        ▼                               │
   │  WS-3                                  Phase 1 → 2 → 3 → 4 → 5 → 6     │
   │  (new branch)                                                          │
   │                                          • parallel writes             │
   │                                          • verify equivalence          │
   │                                          • split metadata table        │
   │                                          • VIEW + manager reads        │
   │                                          • stop bridge live_trades     │
   │                                          • cleanup                     │
   │                                                                        │
   │  Soft coordination: WS-2 Stage 4 (deploy) and WS-1 Stage 3              │
   │  (pgBackRest) both touch prod infra — stagger by ≥24h.                 │
   │  WS-3 Phase 1 should land AFTER WS-1 Stage 3 so pgBackRest covers      │
   │  the new nautilus_* tables from day one.                               │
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

- **`master`** — always green. All three workstreams merge here at completion.
- **`Test`** — reserved for WS-1 Storage Tiering. Stage 1 already committed there.
- **WS-2 branch** — new branch off `master`, name `recon-refactor` (or as preferred). Do NOT branch off `Test`.
- **WS-3 branch** — new branch off `master`, name `ws3-nt-canonical` (or as preferred). Do NOT branch off `Test` or the WS-2 branch.
- Never cross-merge between branches directly. All three workstreams merge to `master` at completion of their final stage/phase.

## Table ownership zones (target state under WS-3)

```text
   ┌─── ONE PG CLUSTER, THREE OWNERSHIP ZONES ────────────────────────────┐
   │                                                                      │
   │  ZONE                  WRITER                    READS               │
   │  ────────────────────  ────────────────────────  ──────────────────  │
   │  Marketdata            nt-v3-binance-data-       Strategies (boot    │
   │  candles, candles_5m,  updater container         warmup), DBV3       │
   │  funding_rates,        (REST polls)              freshness check     │
   │  market_caps                                                         │
   │                                                                      │
   │  NT-core canonical     NT-core's                 Manager (UI),       │
   │  nautilus_orders,      CachePostgresDatabase     strategy restart    │
   │  nautilus_trades,      (auto-persist Cache       (Cache rebuild      │
   │  nautilus_positions,   mutations atomically)     from PG, fast)      │
   │  nautilus_accounts,    SINGLE WRITER             READ-ONLY for       │
   │  nautilus_instruments  per table                 everyone else       │
   │                                                                      │
   │  NUI metadata + audit  Bridge (events.position.* Manager (UI),       │
   │  live_trades_metadata, → metadata)               audit / analytics,  │
   │  order_events extras,                            Telegram relay      │
   │  reconciliation_log,                                                 │
   │  equity_snapshots,                                                   │
   │  nui_*, portfolio_stats                                              │
   │                                                                      │
   │  ALL THREE ZONES PROTECTED BY:                                       │
   │    • pgBackRest WAL stream  (covers entire cluster automatically)    │
   │    • Parquet cold writer    (config lists tables; add nautilus_* in  │
   │                              WS-3 Phase 1 — 5 line change)           │
   │    • WS-1 Stage 2 retention (rules per table; nautilus_* added in    │
   │                              WS-3 Phase 1)                           │
   └──────────────────────────────────────────────────────────────────────┘
```

## WS-3 — 6-phase migration plan

Each phase is one focused commit with rollback path. Soak windows between phases.

```text
   PHASE 1 — Enable parallel writes  (LOW RISK · 24h soak)
   ────────────────────────────────────────────────────────────────────
   • Add cache_database_config=PostgresDatabase to ONE strategy
     (ns4dca-ctl) TradingNodeConfig
   • NT-core auto-creates nautilus_* tables on first start
   • Bridge KEEPS writing live_trades (no change yet)
   • NT-core writes nautilus_* in PARALLEL — both populated from same Cache
   • Add nautilus_* to Parquet writer table list (WS-1 Stage 4 dep)
   • Soak: 24h. Verify both sources agree.
   • Rollback: remove cache_database_config; nautilus_* tables sit empty
   
                         Bridge      NT-core
                          │           │
                          ▼           ▼
                  live_trades  nautilus_positions
                  (existing)   (NEW, populated by NT)


   PHASE 2 — Verify equivalence  (READ-ONLY · 1-2 weeks)
   ────────────────────────────────────────────────────────────────────
   • Daily reconciliation query per strategy:
       SELECT COUNT(*) FROM live_trades WHERE status='open' AND strategy_id=X
       vs
       SELECT COUNT(*) FROM nautilus_positions WHERE quantity != 0
                                                AND strategy_id=X
       → must agree (within sub-second timing tolerance)
   • If divergence: bug in bridge OR in NT-core, investigate
   • Roll Phase 1 to all 4 strategies once first soak passes
   • Soak: 1-2 weeks of clean parallel writes across all strategies
   • Rollback: still safe — both sources still being populated independently


   PHASE 3 — Split into live_trades_metadata  (1 week soak)
   ────────────────────────────────────────────────────────────────────
   • New table:
       CREATE TABLE live_trades_metadata (
           nt_position_id   TEXT PRIMARY KEY,
           strategy_id      TEXT NOT NULL,
           entry_tag        TEXT,
           regime_state     TEXT,
           entry_carry_mult DOUBLE PRECISION,
           hold_bars        INTEGER,
           recon_status     TEXT,
           reason           TEXT,
           opening_order_id TEXT,
           closing_order_id TEXT,
           ...   -- every UI/audit field that's not in nautilus_positions
           FOREIGN KEY (nt_position_id) REFERENCES nautilus_positions(position_id)
       );
   • Backfill from existing live_trades (one-time migration script)
   • Bridge writes BOTH live_trades AND live_trades_metadata
     (triple-write: nautilus_* + live_trades + live_trades_metadata)
   • Soak: 1 week
   • Rollback: drop metadata table; bridge stops writing it


   PHASE 4 — Switch reads via VIEW  (1 week soak)
   ────────────────────────────────────────────────────────────────────
   • Create VIEW live_trades_v AS
       SELECT
           p.position_id    AS nt_position_id,
           p.strategy_id,
           p.instrument_id,
           p.position_side  AS direction,
           p.quantity       AS qty,
           p.avg_px_open    AS entry_price,
           p.avg_px_close   AS exit_price,
           p.realized_pnl   AS pnl_usdt,
           p.ts_opened      AS entry_ts,
           p.ts_closed      AS exit_ts,
           m.entry_tag, m.regime_state, m.entry_carry_mult,
           m.hold_bars, m.recon_status, m.reason
       FROM nautilus_positions p
       LEFT JOIN live_trades_metadata m
         ON p.position_id = m.nt_position_id
       WHERE p.quantity != 0;
   • Manager queries point at live_trades_v (rename existing
     live_trades → live_trades_legacy; create VIEW with the NAME live_trades)
   • Dashboard JOIN signatures unchanged (same column names via VIEW)
   • Compare: live_trades_v output vs live_trades_legacy → must agree
   • Soak: 1 week
   • Rollback: drop VIEW, point manager back at live_trades_legacy


   PHASE 5 — Stop writing live_trades  (THE CUTOVER · 30 day soak)
   ────────────────────────────────────────────────────────────────────
   • Bridge stops writing live_trades_legacy (events.position.* writes
     ONLY to live_trades_metadata going forward)
   • Bridge's _project_cache_to_pg method DELETED (NT-core handles it)
   • Bridge's _apply_reconciliation_actions DELETED
   • Bridge code shrinks ~30%
   • live_trades_legacy preserved for 30 days as historical snapshot
   • Manager keeps querying via live_trades VIEW (no change)
   • Soak: 30 days of pure VIEW-based reads
   • Rollback: re-enable bridge writes to live_trades_legacy (code
     preserved behind feature flag for rollback window)


   PHASE 6 — Cleanup
   ────────────────────────────────────────────────────────────────────
   • DROP TABLE live_trades_legacy (30 days post Phase 5)
   • Remove feature flag for bridge writes (code paths deleted)
   • Bridge: minimal — events → metadata, NOTIFY for SSE, that's it
   • Update RECONCILIATION_ARCHITECTURE.md to flag Architecture 2
     as historical
   • Done.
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
| Source | Reconciliation refactor scoping; documented in [RECONCILIATION_ARCHITECTURE.md §5.7](RECONCILIATION_ARCHITECTURE.md) |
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
   Doc       │ ✅ STORAGE_TIERING  │ ✅ RECONCILIATION_         │ ✅ in BUILD_PROCESS,         │
             │ ✅ STORAGE_TIERING_ │    ARCHITECTURE §1-13      │    RECONCILIATION_           │
             │    PLAN             │ ✅ RECONCILIATION_PLAN     │    ARCHITECTURE §12          │
             │                     │                            │                              │
   Stage     │ Stage 1 ✅          │ Stage 0 ✅ json.dumps      │ Phase 1 ⏳ enable           │
             │ ✅ WAL kill          │ Stage 1 ✅ classify        │    CachePostgresDatabase     │
             │   (a2eceba)         │ Stage 2 ✅ delete + close  │ Phase 2 ⏳ verify equiv      │
             │                     │ Stage 3 ✅ NT-Cache→PG     │ Phase 3 ⏳ split metadata    │
             │ Stage 2 ⏳ hot-tier  │   3a ✅ stablecoin guard   │ Phase 4 ⏳ VIEW + reads      │
             │   retention         │   3b ✅ Cache→PG project   │ Phase 5 ⏳ stop bridge       │
             │   no longer gated   │   3c ⏭ deferred to WS-3 P4 │    live_trades writes        │
             │   by WS-2 (re-      │   3d ✅ startup sweep      │ Phase 6 ⏳ cleanup +         │
             │   scoped)           │   3e ✅ tests + wire-up    │    drop dead tables          │
             │ Stage 3 ⏳           │ Stage 4 ✅ deploy + soak    │                              │
             │   pgBackRest        │   regression caught + fix  │ Starts AFTER WS-2 Stage 6.   │
             │   ← Coverage gate   │   committed (b75b6cc)      │ Phase 1 lands AFTER          │
             │     into WS-3       │ Stage 5 ⏭ RE-SCOPED        │ WS-1 Stage 3 (pgBackRest    │
             │     Phase 1         │   verification: 4 tables   │ covers nautilus_* from       │
             │ Stage 4 ⏳ Parquet   │   are dormant-but-live;    │ day 1).                      │
             │   cold writer       │   drops deferred to WS-3   │                              │
             │ Stage 5 ⏳ pg_dump   │   Phase 6                  │                              │
             │   decommission      │ Stage 6 ✅ wrap shipped     │                              │
             │ Stage 6 ⏳ restore   │   (CHANGELOG [3.1.8],      │                              │
             │   drills            │                            │                              │
   ─────────────────────────────────────────────────────────────────────────────────────────────
   Branch    │ Test                │ Strategies feature/        │ (new, off master)            │
             │                     │  week1-audit-fixes;        │                              │
             │                     │  NT-V3 Test (docs)         │                              │
   Risk      │ Medium              │ DEPLOYED — 5h soak clean   │ Medium (phased + rollback   │
             │                     │   (2026-04-30 21:42 UTC)   │   gates per phase)           │
             │                     │                            │                              │
   ───────────┴─────────────────────┴────────────────────────────┴──────────────────────────────┘

   Legend:  ✅ done   🔄 in flight   ⏳ pending   ⏭ deferred / re-scoped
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

Plan doc: [LOG_TRUTH_MIGRATION_PLAN.md](LOG_TRUTH_MIGRATION_PLAN.md). Architecture: [RECONCILIATION_ARCHITECTURE.md §13](RECONCILIATION_ARCHITECTURE.md#13-log-truth-principle-post-2026-05-01-incident-learning).

---

## Cross-references

- [ARCHITECTURE.md](ARCHITECTURE.md) — overall NT-V3 system architecture
- [STORAGE_TIERING.md](STORAGE_TIERING.md) — WS-1 architecture
- [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md) — WS-1 staged plan
- [RECONCILIATION_ARCHITECTURE.md](RECONCILIATION_ARCHITECTURE.md) — WS-2 architecture (§13 also covers WS-3 end-state succession)
- [RECONCILIATION_PLAN.md](RECONCILIATION_PLAN.md) — WS-2 staged plan
- [Development/audits/ARCHITECTURE_MANDATE_NT_CORE.md](../../Nautilus_Trader_V2_Dev_nt_core_integration/Development/audits/ARCHITECTURE_MANDATE_NT_CORE.md) — NT-core-native directive that both WS-2 (interim) and WS-3 (end-state) honor
- NT-core source: `nautilus_trader/cache/database.py` (`CachePostgresDatabase`) — the WS-3 enabler
