# AFTER — Part A bridge connection-isolation deploy VERIFIED (2026-06-22)

NS #58 (_LockedPgConn + RLock) deployed via `fleet-restart.sh --rate-aware`
(bind-mounted bridge; all 6 strategies sequential, rate-aware, reached HEALTHY).

BEFORE (pre-deploy, contention spiral):
- 1 blocking chain (S5 idle-in-txn 3-5min); recon/conn errors S8=138 S6=81 S3=165 /10m;
  quote_snapshot upserts hitting lock_timeout; external-position claim log ~hundreds/cycle
  from the recon-failure retry loop.

AFTER (post-deploy, ~2min settle):
- 0 blocking chains. 0 idle-in-transaction stuck txns.
- 0 recon/connection errors across ALL 6 strategies (/3m).
- 0 quote_snapshot write failures.
- 0 external-position claim log lines (S8 /3m) — the Telegram spam is STOPPED at source.
- S8 positions intact, 0 new cross_strategy_orphan mislabels.
- Held WITHOUT the DB relief (idle_in_transaction_session_timeout still 5min) — the fix
  removes the root cause so no txn gets stuck; the 30s relief is now moot/defense-in-depth.

Root cause was cross-thread concurrent use of one psycopg2 connection (asyncio-loop tick
path vs Tokio-thread recon); the RLock + _LockedPgConn proxy serialise all _pg_conn access.
