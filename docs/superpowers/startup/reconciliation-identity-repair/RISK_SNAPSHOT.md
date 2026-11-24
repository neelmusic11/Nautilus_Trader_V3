# Risk Snapshot

## Risk Classification

- Level: critical
- Reason: the workflow touches ownership identity for live futures positions.

## Required Controls

- Repair must require immutable evidence: strategy ownership marker plus a matching
  opening client/venue order identity, and exactly matching instrument, direction,
  quantity, and entry price. Non-zero tolerance is deferred until the database can
  persist and enforce a separately reviewed policy.
- A repair must be one position at a time, previewed, explicitly confirmed, atomic,
  idempotent, and fully audited with before/after snapshots.
- Ambiguous, missing, stale, or conflicting evidence must be read-only and escalated.
- No repair may submit, cancel, reduce, close, adopt, or purge a position.
- Telegram suppression must reduce duplicate notices only; it must not hide a newly
  distinct identity mismatch or repair failure.

## Live-System Boundary

- Environment: demo-only Binance account and demo platform deployment. Mainnet/live endpoints
  are forbidden for this reset.
- Current supported cadence: scheduled reconciliation every 300 seconds, with event-driven
  readiness evidence for identity mismatches.
- Consumer-required cadence: on-demand operator inspection and repair; alerts must
  coalesce an unchanged problem between scheduled cycles.
- Canonical evidence sources: exchange execution/position status reports, Nautilus cache,
  and the strategy-owned `live_trades` journal.
- Known boundary gap: restored cache positions can have generic exchange-derived IDs
  while valid journal rows retain strategy-generated IDs; no reviewed remapping command exists.

## Authorized Demo Reset

- The operator authorized a recoverable full reset of demo venue orders/positions, strategy
  runtime state, PostgreSQL journal/control data, and Redis transport state.
- Venue mutation begins only after signed read-only inventory proves both Spot and USD-M Futures
  requests target Binance demo hosts. Credentials and secret values must never be printed.
- Futures flattening is side-aware (`LONG`, `SHORT`, or `BOTH`). Spot inventory is not treated
  as a futures position; unsupported assets/dust remain an explicit operator exception.
- PostgreSQL and Redis are archived before reset. Canonical Git roots and protected forensic
  snapshots are not part of the disposable demo-state boundary.
- Automatic identity repair remains default-off after deployment. A clean demo reset is not
  permission to enqueue or execute a repair.
- Post-reset venue verification found no Futures positions/orders and no Spot orders or material
  non-cash asset at or above 1 USDT. Forty-eight below-minimum Spot dust assets remain and are not
  eligible for strategy ownership or forced market liquidation.

## Stop Conditions

- Any candidate has more than one possible journal owner.
- Venue/execution provenance is unavailable or does not prove the proposed mapping.
- Any concurrent state change is observed between preview and commit.
- Any endpoint is not an exact demo endpoint, any strategy/container is unexpectedly running,
  the recovery snapshot cannot be verified, or the stopped-stack schema/role checks fail.
- Any canary creates unexpected orders, fails identity readiness, or observes non-empty legacy
  state; stop before starting the next strategy.
