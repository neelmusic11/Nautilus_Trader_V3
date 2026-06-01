# NT-V3 Redesign — Where We Are, Where We're Going

A plain-English README for the multi-month redesign of the trading platform. No alphabet soup if I can help it. Companion to the dense canonical plan at `COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` — read this one when you want orientation; read the canonical plan when you want spec language and locked decisions.

## The Problem We're Solving

A year of organic growth left us with a trading stack where adding a new strategy takes about 13 follow-up commits before it actually stays up for a week. Roughly one in three commits across the codebase is a bug fix, not new work. Ten different failure modes are firing in production at any given time. Strategies are written by gluing five different "mixin" classes together in a precise order — get it wrong and the strategy boots, looks healthy, and silently does the wrong thing. Configuration lives in 22 different places, and they don't always agree.

We laid out a three-phase program to fix this without ripping the whole thing up:

- **Phase A** — Stop the bleeding. Land the boring foundations.
- **Phase B** — Replace the painful seams with something an author can reason about.
- **Phase B+** — Polish the ergonomics so writing a new strategy is a one-day job.

There was originally a Phase C ("rewrite the whole strategy layer above NT-core") but we cancelled it — too expensive, too risky, and Phase B+ captures most of the benefit.

## Where We Are: Phase A is done

Phase A finished its engineering work over the last few weeks. The headline things it did:

- **Deleted a lot of dead code.** About 18,000 lines of an old "strategy_actor" tree that no live code imported, the entire V2 dashboard (6,000 lines + 4 MB image), and a Telegram config-reparse path that hadn't worked in months. The repo is meaningfully smaller and easier to navigate.

- **Carved the manager monolith.** The `manager.py` file used to be 5,300 lines and 118 routes. It's now 764 lines with the routes split across 12 focused router files. Adding a new endpoint is no longer a navigation exercise.

- **Installed real database migrations.** Schema changes used to ride on shell scripts with no record-keeping. Now there's an Alembic ledger that knows what has and hasn't been applied, and the system refuses to start if the schema is at the wrong version.

- **Built the shared instrument-provider sidecar.** Every strategy used to hammer Binance's `/exchangeInfo` endpoint on every restart. Ten strategies × frequent restarts = constant rate-limit storms. Now they share one sidecar service that holds the data and refreshes once an hour. The fleet went from ~1,500 rate-limit errors per restart to nearly zero.

- **Locked in four CI gates** that catch the four classes of bug that caused the most grief: config files with typo'd field names that silently get ignored; mixin chains that drift from the canonical order; strategy IDs that don't agree between configs; gate-registry entries that don't match what the code actually checks.

- **Single-writer for trade records.** Before, four different processes could write to the trade table. Now only one does, and CI grep-checks any new code that tries to bypass it.

- **Cleaned up Redis.** A long-running cleanup dropped Redis memory from 1 GB down to about 100 MB by removing 1,530 orphaned per-instrument streams that had accumulated from earlier topology changes.

The fleet has been running clean for 18+ hours on the post-Phase-A topology: ten strategies, all healthy, no unplanned restarts, demo trading active.

There's one outstanding ceremonial step: a sign-off document (the "digest") that says "yes, Phase A is done." It exists as a draft PR; the operator signs it; we cut a `v0.A` tag.

## Where We Are: Phase B starting

Phase B is the meat of the redesign — about 60 dev-days of work over 15-17 weeks. It does three big things:

1. **Centralizes configuration** so there's one place to set a value, not 22.
2. **Builds a command-line tool** so creating, validating, and deploying a strategy is one command, not a wiki article.
3. **Replaces the 5-mixin chain** with composed services that you can actually unit-test.

It splits into four sub-phases, with one new piece bolted on at the front:

### B.0 — Safety-first boot sequence (newly added 2026-06-01)

This wasn't in the original plan. We added it because real-money trading is approaching and there's currently a 30 to 60-second window after every container restart where the strategy is "alive" but doesn't yet know it owns positions. During that window, the strategy has not yet armed its hard-floor stops, hasn't subscribed to mark-price for its open instruments, and can't accept a force-exit command from the operator. A position can move catastrophically and the strategy will just sit there.

B.0 closes this window to under 5 seconds by booting strategies in four phases:

- **Phase 0** — Before the strategy starts: check that PostgreSQL is reachable. If it isn't, refuse to start (we can't safely run without knowing which positions we own).
- **Phase 1 (first 5 seconds)** — Load the strategy's own open positions from the database, subscribe to mark-price for just those instruments, arm hard-floor stops, register the force-exit handler. New entries are DISABLED.
- **Phase 2 (5 to 60 seconds)** — Let NT-core finish loading the full instrument list in the background. Honor existing positions and stops. Rebuild indicators from local cached data. Entries still DISABLED.
- **Phase 3 (60 seconds+)** — Full functionality. New entries permitted. Universe subscriptions go live.

Phase 3 promotion is an AND-gate: the shared instrument sidecar must report fresh data (cache age under 5 minutes), the execution engine must have completed one clean reconciliation cycle, indicators must have rebuilt from local data, and at least 60 seconds must have elapsed. All four conditions, no shortcuts.

**Status:**
- B.0 (design): memo + behavioural test scaffold — DONE
- B.0.1 (implementation): shared module + runner PG-health-check + demo template — DONE
- B.0.2.\<strategy\>: per-strategy 4-edit migrations applied in lowest-failure-first order (S6 first, S11 last) — NEXT, one PR per strategy

### B.1 — The tooling foundation (weeks 1 to 4, about 14 dev-days)

This is the canonical "first build task" of Phase B. It has five sub-tasks:

**B1.T1 — Settings singleton.** One Pydantic-validated class that holds every runtime configuration value: the trading mode, the sidecar URL, Redis thresholds, log levels. It loads once at process startup, is immutable after that, and refuses to construct if there's a typo in a known field. Today's confusion where five different files read the same environment variable with five different defaults disappears.

**B1.T2 — The `ntv3` command-line tool.** Replaces today's "edit four files, regenerate the YAML, copy the secrets, hope" workflow with `ntv3 strategy new`, `ntv3 strategy validate`, `ntv3 strategy deploy`. Built on Python's Typer library.

**B1.T3 — Auto-generated config files.** Right now the strategy's Python dataclass and its YAML config file have to be kept in sync by hand. After this, the YAML is generated from the dataclass and a CI lint check catches any drift.

**B1.T4 — The parity harness.** The mandatory gate before any strategy migration ships. It runs the old and new version of the same strategy against 30 days of historical data and checks that every gate decision, every entry, every exit, and every PnL number matches within 1 basis point. If it doesn't match, the migration doesn't merge.

**B1.T5 — Updated guides.** Rewrite the strategy-authoring guide and operator guide to reflect the new workflow.

Phase B.1 has its own mini-acceptance gate before B.2 can start: the CLI has to actually work on a demo strategy, the parity harness has to run end-to-end clean, and the Settings singleton has to be load-bearing for at least the new code paths.

### B.2 — Migrate the first 5 strategies (weeks 5 to 10, about 25 dev-days)

In order, lowest-pain-to-highest:
1. S6 (AdaptiveTrend V11) — chosen first because it's the most stable today.
2. S1V1 (VisionDonchian)
3. S2 (Zvwap)
4. S7 (VisionDonchanD)
5. S8 (ElliotV5HO 5-minute)

Each strategy goes through eight steps: branch, generate the migration diff with `ntv3`, manual review, validate, run the parity harness on 30 days of data, deploy as a `-v2` container on a demo Binance account with a cloned database, one-day soak comparing old vs new, cut over once equivalence is proven. Every strategy carries a `--legacy-on` flag throughout this phase that flips it back to the old code path instantly if something goes wrong.

In parallel during weeks 5 to 9, the mixin chain gets replaced by composed services. The five existing mixins (SLGateMixin, DailyPnLKillMixin, OrderLifecycleMixin, PositionMetadataMixin) stay in the tree as deprecated re-exports — nothing breaks immediately, but new strategies use the composed services.

**Checkpoint at end of week 10:** 5 of 10 strategies on v2 with proven backtest equivalence and a one-day live soak.

### B.3 — Migrate the remaining 5 (weeks 11 to 12, about 12 dev-days)

Same per-strategy process, in increasing-difficulty order:
6. S3 (Machete v8b)
7. S5 (ElliotV5HO 30-minute)
8. S4 (RalliV1)
9. S1V12 (the bidirectional variant)
10. S11 (NS4DCA) — saved for last because it's the most complex: spot trading, dollar-cost averaging, dynamic universe.

At the end of B.3, all ten strategies are on the new platform, the old mixins are still in the tree as deprecated, and we cut a `v0.B` tag.

## Phase B+ — Ergonomic polish (weeks 13 to 14, about 12-14 dev-days)

Now that the structural work is done, B+ makes the day-to-day developer experience pleasant:

- **Full lifecycle CLI:** `ntv3 strategy start / stop / pause / resume / restart / force-exit / status`. The dashboard stays for observation; the CLI is primary for actions.

- **Thin SDK helpers** that shrink the average strategy class from ~1,500 lines to ~700-900 lines. Implemented as opt-in convenience modules — no forced migration, but two strategies refactored as proof of concept.

- **Deprecation warnings on the old APIs.** A new CI lint (`NT004`) prevents new code from importing the v1 modules. Existing live code keeps working with a warning.

- **`ntv3 dev <strategy>`** — a local development workflow with a synthetic market feed and hot-reload on signal-code edits. Lets you iterate on a strategy without touching the live fleet.

## Phase C — Cancelled

The original plan had a fourth phase that would have rewritten the entire strategy layer above NT-core into a greenfield SDK. We cancelled it: too expensive (about 80 dev-days), too risky (four new high-stakes surfaces simultaneously), and analysis showed Phase B+ captures 70-80% of the developer-ergonomics benefit at 15% of the cost. The constraint "most stable and robust without complete redesign" rules C out. If we ever revisit, the entry point is documented in the canonical plan (`COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` §6 + `WIKI/audits/08_phase_b_endpoint_analysis.md`); the trigger conditions are spelled out.

## How Success Gets Measured

Four KPIs, tracked weekly:

- **KPI-A — Median follow-up commits per new strategy add.** Today: 13. After Phase B: ≤3. After B+: ≤2.
- **KPI-B — Number of failure-mode families firing per week.** Today: 10 out of 17. After Phase B: ≤4. After B+: ≤2.
- **KPI-C — Remediation hours as a fraction of feature work.** Today: about 33%. After Phase B: ≤15%. After B+: ≤10%.
- **KPI-D — Median time from "first commit" to "first stable 7-day window" on a new strategy.** Today: 4 to 7 days. After Phase B: about 1 day. After B+: about 1 day.

The current trailing 30-day KPI-C reading is 32.1% — within a percentage point of baseline. That's expected: the 30-day window still includes the audit-driven fix burst from late May. The real measurement starts after Phase A sign-off, when KPI-A and KPI-D begin their two-week measurement windows.

## How Per-Strategy Migrations Work in Practice

Whether it's the B.0.2 boot-sequence migration or the B.2/B.3 composition migration, the per-strategy ceremony is the same:

1. **Branch.** `migrate/<alias>` (composition) or `b0-2-<alias>` (boot sequence) in `Nautilus_Strategies`.
2. **Generate the diff.** For composition migrations, `ntv3 strategy migrate <alias>` writes the new version. For B.0.2 migrations, apply the 4-edit pattern from `demo_strategy/DemoStrategy_NT.py` by hand. Typical diff: 30-40 lines per strategy.
3. **Manual review.** Diffs are small; an operator scans for surprises.
4. **Validate.** `ntv3 strategy validate <alias>` runs the 6 checks (importability, dataclass field parity, gate registry agreement, MRO conformance, signature checks, smoke import).
5. **Backtest equivalence.** The parity harness runs both old and new strategy against 30 days of historical data. Every gate decision matches per-bar; every entry/exit timestamp/symbol/side matches; PnL matches within 1 basis point.
6. **Deploy as v2.** A separate container (`<alias>-v2`) runs on a demo Binance account against a clone of live PostgreSQL. Zero risk to live PnL.
7. **One-day soak.** v2 runs alongside v1 for 24 hours. Operator compares heartbeats, equity snapshots, trade activity.
8. **Cut over.** v1 container stops, v2 takes its slot. The `--legacy-on` flag remains available for instant rollback.

Every step is gated; nothing ships without proof.

## Where Everything Lives

- **Canonical plan** (dense, with locked decisions): `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`
- **Phase B+C handover** (operational pickup brief): the memory file at `~/.claude/projects/-home-neelesh/memory/project_phase_b_c_handover_2026_06_01.md`
- **B.0 design** (what the safety-first boot looks like in detail): `docs/B0_SAFETY_FIRST_BOOT_DESIGN.md`
- **Phase A audit memos** (forensic record of what got built): the `project_phase_a_audit_*` files in the same memory directory
- **Live tracker** (one-glance status table for every phase): `project_redesign_execution_2026_05_21.md` in memory
- **This README**: orientation for anyone joining the work or revisiting after time away

## Open Pull Requests (snapshot at write time, may be stale)

- NT-V3 PR #37 — B.0 design + behavioural test scaffold
- NT-V3 PR #38 — Phase A sign-off digest draft
- NS PR #16 — B.0.1 implementation (shared module + runner gate + demo template)
- NT-V3 PR for B.1.T1 — Settings singleton (this PR)

The next moves once those clear: open per-strategy B.0.2 migration PRs in LD-21 order, push B.1.T2 (`ntv3` CLI MVP), continue through B.1.T3-T5, then B.2.
