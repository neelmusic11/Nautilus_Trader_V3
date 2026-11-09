# Risk Snapshot

## Risk Classification

- Level: critical
- Reason: the bug crosses live-trading account observations, strategy ownership, allocation,
  accounting persistence, API semantics, and operator-facing PnL. A false attribution can
  present account PnL as strategy PnL and can influence later operational decisions.

## Primary Risk Areas

- Production impact: incorrect PnL attribution can misstate strategy performance and expose an
  operator to unsafe decisions. Runtime mutation is not authorized.
- Data or schema risk: stale/unscoped snapshots and rows whose position counts contradict their
  exposure can be mistaken for canonical strategy evidence. Missing attribution may be silently
  coerced to zero across SQL/API/UI boundaries.
- Deployment/runtime risk: the manager is healthy, but all six runners are still in health
  `starting`; the coordinator is exited 137 with identity-conflict warnings. This task does not
  restart, deploy, or alter those processes.
- Security or secrets risk: signed account observations require credentials and are explicitly
  forbidden in this task. No secret values may be read or printed.
- User-facing regression risk: the NUI may display plausible but false known PnL, or regress when
  receiving the explicit unknown state required by the fix.

## Canonical Evidence and Separation Rules

- Canonical strategy source: `live_trades`/epoch journal.
- Canonical account source: signed account observation.
- Account truth and strategy/allocation truth are separate domains. Account evidence may confirm
  account totals but may not establish strategy ownership.
- Unknown PnL must remain unknown through SQL, API, and UI. It must not become zero, a stale
  snapshot value, or an inferred allocation.
- Coordinator work is a separately authorization-gated lane. Chunk 2 remains blocked.

## Required Controls

- Planning required: yes; follow the existing reviewed execution plan without editing it in this
  task.
- Tests required: yes; behavioral implementation starts from focused RED tests, followed by
  repository-appropriate regression tests. No synthetic RED test is required for Task 1 docs.
- Runtime verification required: yes before any later runtime conclusion, but only when separately
  authorized. Container liveness, data freshness, and consumer fitness must be evaluated as
  distinct checks.
- Deployment verification required: yes before any later deployment claim; deployment itself is
  out of scope now.
- Independent review required: yes, for the startup-record commit and each later implementation
  boundary before completion is claimed.
- Repository isolation required: yes; changes are permitted only in the two clean
  `codex/fix-nui-pnl-misattribution` worktrees. Dirty runtime worktrees are read-only and must not
  be modified, staged, cleaned, reset, overwritten, or incorporated.
- Minimality required: yes; fix the proven attribution path without changing allocations,
  baselines, accounting modes, or unrelated runtime behavior.

## Verified Cause and Remaining Unknowns

- The incident root cause is verified: the bridge publishes shared reconciled `Portfolio`
  aggregates under observer strategy IDs, deployed revision 014 prefers those aggregates, and
  the reports layer sums and coerces them. Task 2 onward preserves systematic-debugging
  discipline by adding executable RED coverage for this proven path before applying the planned
  corrections; it does not reopen the established root cause.
- The six runners' eventual health after their 15-minute start-period/check interval is not
  established by the startup snapshot.
- The fitness and scope of core snapshots for strategy consumers are not established; currently
  observed snapshots are stale/unscoped.
- The cause and safe disposition of the coordinator's repeated income identity conflicts remains
  outside this lane pending separate authorization.
- The database contradiction between non-zero exposure/PnL and zero open/closed counts must not be
  resolved by assumption.

## Stop Conditions

- Any required edit would touch a dirty runtime worktree, Phase 4, or the external reviewed plan.
- Before Task 2 or any task implementation, either fix worktree is not clean or either branch
  does not descend from its recorded incident head. The reviewed NT-V3 Task 1 startup-record
  commit above its incident head is explicitly expected; any other unexplained file or commit is
  a stop.
- Evidence would require a signed read, secret access, container restart, deployment, accounting
  reset, allocation/baseline mutation, display-mode enablement, order mutation, or position
  closure without fresh explicit authorization.
- A proposed change conflates signed account truth with journal strategy/allocation truth.
- Any SQL, API, or UI layer converts unknown PnL to zero or another known value.
- Work enters the coordinator lane or Chunk 2 without its separate authorization gate.
- A liveness observation is being used as proof of snapshot freshness or consumer fitness.
- A test or implementation result conflicts with the acknowledged incident baseline and the
  conflict cannot be explained without broadening the authorized boundary.
