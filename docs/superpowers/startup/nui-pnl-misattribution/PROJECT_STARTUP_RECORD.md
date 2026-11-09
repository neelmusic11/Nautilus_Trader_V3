# Project Startup Record

## Project

- Name: NUI PnL misattribution fix
- Date: 2026-11-07
- Requested by: Operator

## Startup Decision

- Gate mode: hard-gate
- Project type: bugfix
- Risk level: critical
- Repo state: clean isolated worktrees created from the committed incident heads
- NT-V3 fix worktree: `codex/fix-nui-pnl-misattribution` at base
  `741efbecf7e71e9b50724aaacacbb310389762f4`
- Nautilus_Strategies fix worktree: `codex/fix-nui-pnl-misattribution` at base
  `cf404b42d04101d4c67b7a1b71c612acc691a0d7`
- Selected workflow: systematic-debugging -> using-git-worktrees ->
  test-driven-development -> subagent-driven-development ->
  verification-before-completion
- Implementation boundary: local only
- Implementation allowed: yes, only in the two clean isolated fix worktrees after the
  Task 1 startup-record commit and its required reviews are complete; otherwise no

## Scope Snapshot

- Requested outcome: correct NUI PnL attribution without fabricating strategy ownership or
  collapsing account truth into strategy/allocation truth.
- In scope: local diagnosis, RED behavioral tests, the minimum reviewed code changes in the two
  fix worktrees, SQL/API/UI propagation of explicit unknown PnL, local verification, review, and
  documentation required by the reviewed execution plan.
- In scope for this startup task only: create the two isolated fix worktrees, freeze the
  acknowledged incident baseline in these three startup artifacts, and commit only those
  artifacts in the NT-V3 fix worktree.
- Out of scope: restarting containers; signed reads; accounting reset; allocation or baseline
  changes; enabling display mode; deployment; order submission or cancellation; position
  closure; coordinator activation or mutation; Phase 4 work; changes to either dirty runtime
  worktree; and edits to the external reviewed plan.

## Truth Boundaries

- Canonical strategy source: the `live_trades`/epoch journal.
- Canonical account source: signed account observation.
- Account truth is separate from strategy/allocation truth. Account-level observations must not
  be assigned to a strategy without canonical strategy evidence.
- Unknown PnL remains unknown through SQL, API, and UI. No layer may convert missing attribution
  into zero or another apparently known value.
- Coordinator lane: separately authorization-gated. Chunk 2 remains blocked and is not made
  executable by this startup record.

## Runtime and Data Boundary

- User-approved baseline: the current 2026-11-07 restart and image state. It is recorded as the
  working incident baseline, not treated as permission to mutate the runtime.
- Manager: image
  `sha256:a0ab4e818341f21ccc22c877137eea0364bb5b87cda0ed3ea675f6a61920eda3`,
  running and healthy with `ACCOUNTING_MODE=observe` and
  `STRATEGY_ACCOUNTING_MODE=off`.
- Runners: six containers on image
  `sha256:3fdcf7ab80359cb51f319524646c696017ccf022e482b33bed355416e8446925`,
  running with health `starting` under the 15-minute start-period/check interval; all have
  `STRATEGY_ACCOUNTING_MODE=off`.
- Coordinator: remains exited 137, `oom=false`, on image
  `sha256:ae71627a81ce85136e675c0c399198dd2f72de72834919bc5deda0864666bedb`,
  with repeated income identity conflict warnings.
- Current supported cadence: the observed restart/runtime state and its existing scheduled
  snapshot production; no stronger freshness or fitness claim is established by liveness.
- Consumer-required cadence: attribution must remain correct on every SQL/API/UI read and at
  each journal epoch used to identify strategy ownership.
- Known boundary gap: core snapshots are stale and unscoped, so container health does not prove
  strategy-level fitness. The latest observed S4 row is from `nt_core_portfolio`, created at
  `2026-10-30 18:06:35.735512+00`, with realized PnL `-497.474086440000`, unrealized PnL
  `-9.260047000000`, net exposure `240.300466000000`, and both open/closed counts at zero.

## Required Artifacts

- This `PROJECT_STARTUP_RECORD.md`.
- `RISK_SNAPSHOT.md` with critical controls, known unknowns, and stop conditions.
- `INITIAL_EXECUTION_CHECKLIST.md` with gate, scope, evidence, review, and implementation
  permission checkpoints.
- Downstream RED tests, focused implementation commits, review findings, and verification
  evidence required by the reviewed execution plan. TDD begins with behavioral implementation
  tasks; this documentation/worktree task does not invent a RED test.

## Startup Assumptions

- The operator has acknowledged the hard-gate classification and accepted the 2026-11-07
  restart/image state as the current baseline.
- The controller's fresh read-only baseline evidence is authoritative for this startup freeze;
  this task does not broaden probes or make signed calls.
- Dirty runtime-worktree changes belong to ongoing runtime work and remain immutable to this fix.

## Immediate Next Step

- Next action: review and accept the Task 1 startup-record commit, then begin the first planned
  behavioral task in the clean fix worktrees with a failing test.
- Owner: controller and assigned implementation/review agents under the reviewed plan.
