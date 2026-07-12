# T-P2-05 LIVE APPLY evidence (2026-07-12)

## BEFORE
```
alembic: 004_operational_money_numeric
-- target column types (expect double precision / bigint):
  equity_snapshots.ts = double precision
  equity_snapshots.ts_ns = bigint
  metadata.updated_at = double precision
  notification_events.created_at = double precision
  notification_events.sent_at = double precision
  nui_commands.acked_at = double precision
  nui_commands.completed_at = double precision
  nui_commands.issued_at = double precision
  nui_commands.lease_expires_ts = double precision
  nui_logs.ts = double precision
  pair_locks.created_at = double precision
  strategies.last_data_ts = double precision
  strategies.last_heartbeat = double precision
  strategies.peak_seeded_at = double precision
  strategies.registered_at = double precision
-- row counts:
  equity_snapshots=50022 (ts_ns NULL=0)
  metadata=505
  notification_events=3125
  nui_commands=152
  nui_logs=6501
  pair_locks=0
  strategies=6
-- equity_snapshots indexes:
  equity_snapshots_pkey
  idx_equity_strategy_ts
```

## AFTER (deploy complete + verified 2026-07-12 ~06:43Z)
```
alembic: 005_timestamp_convention   (was 004)
-- 13 target cols now timestamptz:
  metadata.updated_at = timestamp with time zone
  nui_commands.issued_at = timestamp with time zone
  nui_logs.ts = timestamp with time zone
  strategies.last_heartbeat = timestamp with time zone
  strategies.peak_seeded_at = timestamp with time zone
-- equity_snapshots: ts_present=0  ts_ns_nullable=NO  ts_ns_NULL=0
-- indexes: equity_snapshots_pkey, idx_equity_strategy_ts_ns
-- carve-out nui_audit_log.ts = double precision (unchanged, audit-hash preimage)

-- RUNTIME VERIFICATION:
   fleet-wide timestamp-related errors since restart: 0 (all 8 app containers)
   writers post-migration: strategies.last_heartbeat + nui_logs.ts = fresh timestamptz; 10 equity_snapshots rows via ts_ns (0 NULL)
   SAFETY: relay get_nui_capital_state() returns peak_seeded_at as FLOAT epoch (laundered from timestamptz) — kill-switch grace math intact
   get_strategy_states() hb_age_s/data_age_h = float (age math OK)
   manager boot-gate: 'DB head matches expected: 005_timestamp_convention'
   all 16 containers healthy (6 runners + manager + relay + 8 infra)

-- ROLLBACK NET: relay :pre-t-p2-05-rollback image; manager rollback = git 0166b31 rebuild (old img GC'd by session gate-rebuilds); symmetric migration downgrade (round-trip tested); pgbackrest.
```
