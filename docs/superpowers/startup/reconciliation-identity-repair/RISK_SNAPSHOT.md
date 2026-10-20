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

- Current supported cadence: scheduled reconciliation every 300 seconds.
- Consumer-required cadence: on-demand operator inspection and repair; alerts must
  coalesce an unchanged problem between scheduled cycles.
- Canonical evidence sources: exchange execution/position status reports, Nautilus cache,
  and the strategy-owned `live_trades` journal.
- Known boundary gap: restored cache positions can have generic exchange-derived IDs
  while valid journal rows retain strategy-generated IDs; no reviewed remapping command exists.

## Stop Conditions

- Any candidate has more than one possible journal owner.
- Venue/execution provenance is unavailable or does not prove the proposed mapping.
- Any concurrent state change is observed between preview and commit.
