# NT-V3 Build Process — Active Workstreams

_Last updated: 2026-04-30_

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
| Hard dependency | WS-2 Stage 5 must land before WS-1 Stage 2 — see sync gate below |

### WS-2 — Reconciliation Refactor (NT-core-native)

| Property | Value |
| --- | --- |
| Goal | Replace custom DB-driven reconciler with NT Cache projection; eliminate the re-latch bug; add stablecoin guard |
| Architecture | [RECONCILIATION_ARCHITECTURE.md](RECONCILIATION_ARCHITECTURE.md) |
| Plan | [RECONCILIATION_PLAN.md](RECONCILIATION_PLAN.md) |
| Branch | new branch off `master` (do NOT use `Test`) |
| State | Architecture and plan written; Stage 0 (HTTP 400 fix) is the next concrete step |
| Trigger | Production bug observed 2026-04-30: ZRO and 8 other symbols re-latch-looped on `ns4dca`; stablecoins (USDC, USDTUSD) adopted as positions |

---

## Sequencing & sync gates

```text
                       ┌──────────────── 2026-04-30 ─────────────────┐
                       │                                             │
   WS-1  (branch Test)  Stage 1 ✅
                                   │
                                   │  WS-2 Stage 5 must land before
                                   │  WS-1 Stage 2 (no point designing
                                   │  retention for tables about to be
                                   │  dropped).
                                   ▼
                                  ┌─── HARD SYNC GATE ───┐
                                  ▼                       ▼
   WS-1  (branch Test)            └ Stage 2 → 3 → 4 → 5 → 6
                                                           │
   WS-2  (new branch)              Stage 0 → 1 → 2 → 3 → 4 → 5 → 6
                                                          ▲
                                                          │
                                                          └ converge here
```

| Gate | From | To | Reason |
| --- | --- | --- | --- |
| **Hard sync gate** | WS-2 Stage 5 (drop dead tables) | WS-1 Stage 2 (hot-tier retention) | Don't design retention windows for tables about to be dropped. Drop first, then design retention for what remains. |
| Soft coordination | WS-2 Stage 4 (deploy) | WS-1 Stage 3 (pgBackRest) | Both touch production infra; avoid two simultaneous prod changes. Stagger by ≥24 h. |
| Independent | All other stages | All other stages | No coupling — work in parallel. |

## Branching rules

- **`master`** — always green. Both workstreams merge here at the end.
- **`Test`** — reserved for WS-1 Storage Tiering. Stage 1 already committed there.
- **WS-2 branch** — new branch off `master`, name it `recon-refactor` or similar. Do NOT branch off `Test`.
- Never merge between `Test` and the WS-2 branch directly. Both merge to `master` at completion of their final stage.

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
                    ┌──── WS-1 Storage Tiering ────┬──── WS-2 Reconciliation ────┐
   Architecture     │ ✅ STORAGE_TIERING.md         │ ✅ RECONCILIATION_           │
                    │                               │    ARCHITECTURE.md           │
                    │                               │                              │
   Plan             │ ✅ STORAGE_TIERING_PLAN.md    │ ✅ RECONCILIATION_PLAN.md    │
                    │                               │                              │
   Stage 0          │ N/A                           │ ⏳ Diagnose & fix HTTP 400   │
   Stage 1          │ ✅ WAL kill (a2eceba)         │ ⏳ Classify wrong-adopted    │
   Stage 2          │ ⏳ Hot-tier retention         │ ⏳ Hard delete (gated)       │
                    │   ← gated by WS-2 Stage 5     │                              │
   Stage 3          │ ⏳ pgBackRest on host         │ ⏳ NT Cache projection +     │
                    │                               │    stablecoin guard          │
   Stage 4          │ ⏳ Parquet cold writer        │ ⏳ Deploy + verify           │
   Stage 5          │ ⏳ Decommission pg_dump       │ ⏳ Drop dead PG tables       │
                    │                               │   ← unblocks WS-1 Stage 2    │
   Stage 6          │ ⏳ Restore drills             │ ⏳ Final commit + repo sync  │
   ────────────────────────────────────────────────────────────────────────────────
   Branch           │ Test                          │ (new, off master)            │
   Risk             │ Medium                        │ High (touches all 4          │
                    │                               │   live strategies)           │
└────────────────────────────────────────────────────────────────────────────────────┘

   Legend:  ✅ done   ⏳ pending
```

---

## Cross-references

- [ARCHITECTURE.md](ARCHITECTURE.md) — overall NT-V3 system architecture
- [STORAGE_TIERING.md](STORAGE_TIERING.md) — WS-1 architecture
- [STORAGE_TIERING_PLAN.md](STORAGE_TIERING_PLAN.md) — WS-1 staged plan
- [RECONCILIATION_ARCHITECTURE.md](RECONCILIATION_ARCHITECTURE.md) — WS-2 architecture
- [RECONCILIATION_PLAN.md](RECONCILIATION_PLAN.md) — WS-2 staged plan
- [Development/audits/ARCHITECTURE_MANDATE_NT_CORE.md](../../Nautilus_Trader_V2_Dev_nt_core_integration/Development/audits/ARCHITECTURE_MANDATE_NT_CORE.md) — NT-core-native directive that WS-2 honors
