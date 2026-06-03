# NT-V3 Redesign — Where We Are, Where We're Going

A plain-English README for the multi-month redesign of the trading platform. No alphabet soup if I can help it. Companion to the dense canonical plan at `COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` — read this one when you want orientation; read the canonical plan when you want spec language and locked decisions.

## The Problem We're Solving

A year of organic growth left us with a trading stack where adding a new strategy takes about 13 follow-up commits before it actually stays up for a week. Roughly one in three commits across the codebase is a bug fix, not new work. Ten different failure modes are firing in production at any given time. Strategies are written by gluing five different "mixin" classes together in a precise order — get it wrong and the strategy boots, looks healthy, and silently does the wrong thing. Configuration lives in 22 different places, and they don't always agree.

We now have a four-phase program (the fourth, Phase D, was added 2026-06-04 after the B.0.2.S6 deadlock revealed that safety-first-boot needed its own envelope and shouldn't sit inside Phase B):

- **Phase A** — Stop the bleeding. Land the boring foundations.
- **Phase B** — Replace the painful seams with something an author can reason about.
- **Phase B+** — Polish the ergonomics so writing a new strategy is a one-day job.
- **Phase D** — Safety-first strategy boot (boot order rework so a freshly-started strategy honours its open positions within five seconds instead of sixty). Was inserted as "B.0" between A and B in the original plan; reclassified as a separate final phase on 2026-06-04.

There was originally a Phase C ("rewrite the whole strategy layer above NT-core") but we cancelled it — too expensive, too risky, and Phase B+ captures most of the benefit.

**2026-06-04 note on Phase D.** The safety-first-boot work was originally inserted between Phase A and Phase B as "B.0". On 2026-06-02 the first per-strategy retrofit (AT-V11) deadlocked production within ninety seconds of restart; it was reverted the same day. The follow-up review surfaced five named fixes the shared module needs before any per-strategy retrofit can re-ship safely. Per operator decision on 2026-06-04, the entire endeavour — research memo, shared-module rewrite, per-strategy migrations — was reclassified as **Phase D** and moved to AFTER Phase B+. Rationale: Phase B's composition collapse and Phase B+'s operator-experience polish address larger failure surfaces and shouldn't be gated behind the safety-first-boot rework. Phase D applies the safety wins as the final shoring-up pass.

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

Phase B splits into three sub-phases (B.1, B.2, B.3). The safety-first-boot work that briefly lived here as "B.0" between 2026-06-01 and 2026-06-04 has been reclassified as **Phase D** and moved to AFTER Phase B+ — see the dedicated Phase D paragraph above + `B0_SAFETY_FIRST_BOOT_DESIGN.md` for the 4-phase state-machine design.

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

The original plan had a fourth phase that would have rewritten the entire strategy layer above NT-core into a greenfield SDK. We cancelled it: too expensive (about 80 dev-days), too risky (four new high-stakes surfaces simultaneously), and analysis showed Phase B+ captures 70-80% of the developer-ergonomics benefit at 15% of the cost. The constraint "most stable and robust without complete redesign" rules C out. If we ever revisit, the entry point is documented in the canonical plan (`COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md` §8 — Phase C deferred section, specifically §8.4 trigger conditions; renumbered from §6 during the 2026-06-04 reorganisation cascade); the trigger conditions are spelled out.

## How Success Gets Measured

Four KPIs, tracked weekly:

- **KPI-A — Median follow-up commits per new strategy add.** Today: 13. After Phase B: ≤3. After B+: ≤2.
- **KPI-B — Number of failure-mode families firing per week.** Today: 10 out of 17. After Phase B: ≤4. After B+: ≤2.
- **KPI-C — Remediation hours as a fraction of feature work.** Today: about 33%. After Phase B: ≤15%. After B+: ≤10%.
- **KPI-D — Median time from "first commit" to "first stable 7-day window" on a new strategy.** Today: 4 to 7 days. After Phase B: about 1 day. After B+: about 1 day.

The current trailing 30-day KPI-C reading is 32.1% — within a percentage point of baseline. That's expected: the 30-day window still includes the audit-driven fix burst from late May. The real measurement starts after Phase A sign-off, when KPI-A and KPI-D begin their two-week measurement windows.

## How Per-Strategy Migrations Work in Practice

Two distinct per-strategy migration ceremonies exist on the roadmap, each shipping in its own phase:

- **B.2 / B.3 composition migrations** (Phase B). Convert a strategy from the 5-mixin chain to composed services.
- **D.0.2 boot-sequence migrations** (Phase D — post-B+). Apply the safety-first-boot 4-edit pattern from `demo_strategy/DemoStrategy_NT.py` after the shared `b0_boot_phase` module rewrite ships in Phase D.

The ceremony is the same either way:

1. **Branch.** `migrate/<alias>` (composition, Phase B) or `b0-2-<alias>` (boot sequence, Phase D — sub-task IDs preserved across the reclassification per CLAUDE.md §1) in `Nautilus_Strategies`.
2. **Generate the diff.** For composition migrations, `ntv3 strategy migrate <alias>` writes the new version. For D.0.2 migrations, apply the 4-edit pattern from `demo_strategy/DemoStrategy_NT.py` by hand. Typical diff: 30-40 lines per strategy.
3. **Manual review.** Diffs are small; an operator scans for surprises.
4. **Validate.** `ntv3 strategy validate <alias>` runs the 6 checks (importability, dataclass field parity, gate registry agreement, MRO conformance, signature checks, smoke import).
5. **Backtest equivalence.** The parity harness runs both old and new strategy against 30 days of historical data. Every gate decision matches per-bar; every entry/exit timestamp/symbol/side matches; PnL matches within 1 basis point.
6. **Deploy as v2.** A separate container (`<alias>-v2`) runs on a demo Binance account against a clone of live PostgreSQL. Zero risk to live PnL.
7. **One-day soak.** v2 runs alongside v1 for 24 hours. Operator compares heartbeats, equity snapshots, trade activity.
8. **Cut over.** v1 container stops, v2 takes its slot. The `--legacy-on` flag remains available for instant rollback.

Every step is gated; nothing ships without proof.

## Where Everything Lives

- **Canonical plan** (dense, with locked decisions; Phase D spec at §7): `docs/COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md`
- **2026-06-03 handover** (operational pickup brief — READ FIRST every session): `~/.claude/projects/-home-neelesh/memory/project_phase_b_handover_2026_06_03.md`
- **Phase D canonical memory** (post-2026-06-04 reclassification): `~/.claude/projects/-home-neelesh/memory/project_phase_d_safety_first_boot.md`
- **Phase A baseline reference** (SUPERSEDED for next-pickup; useful for Phase A history): `~/.claude/projects/-home-neelesh/memory/project_phase_b_c_handover_2026_06_01.md`
- **Phase D / B.0 design memo** (what the safety-first boot looks like in detail): `docs/B0_SAFETY_FIRST_BOOT_DESIGN.md`
- **Phase A audit memos** (forensic record of what got built): the `project_phase_a_audit_*` files in the same memory directory
- **Live tracker** (one-glance status table for every phase): `project_redesign_execution_2026_05_21.md` in memory
- **This README**: orientation for anyone joining the work or revisiting after time away

## Live Status

Snapshot lists are not kept in this README — they age too fast. For current PR + issue state, see GitHub directly or the live tracker at `~/.claude/projects/-home-neelesh/memory/MEMORY.md`.
