# Plan 14 · S6 — Delete the canonical projection (cdc-translator + 30 engine tables)

> DESIGN + EXECUTION PLAN (2026-06-12). Operator chose **Option C — delete the
> projection (max simplify)** after the 2026-06-12 ground-truth audit
> (memory `project_canonical_projection_truth_2026_06_12.md`). Fleet is in
> LD-RD-1 blackout → all changes are stage-before-Re-Arm; nothing applied live.
> Status SoT: `00_INDEX.md`. Supersedes S5 (14e) — namespacing is moot once the
> engine tables are gone.

## 1. Why (the audit truth, code-proven)
- The NT-core engine **never writes PG** — every strategy runs in-memory cache
  (`NS/strategies/run.py:1004-1024`); the postgres cache adapter was tried in
  WS-3 Phase-1, crashed, reverted 2026-05-02. Data reaches the engine tables
  ONLY via Redis MessageBus → out-of-process **cdc-translator** projection.
- The 30 engine tables (16 trading + 14 dormant DeFi) were created by a
  **one-time manual `psql -f` loop** (`WS3_PHASE1_RUNBOOK.md §B`); nothing in the
  running system creates them → a **HIGH latent Re-Arm blocker** (fresh initdb
  lacks them; the plan falsely assumed "engine recreates on boot").
- **Usage is almost nil:** of ~16 engine tables, exactly ONE (`"position"`) has a
  real consumer — the bridge shutdown-race reconcile + the health-monitor
  stablecoin canary. The other ~10 are write-only; the 14 DeFi are 0-row dead.
- Production trading does NOT depend on it (`CDC_TRANSLATOR_RUNBOOK.md:33-35`:
  "production trading is unaffected… observability and future-direction").

Deleting it removes a whole service + 30 tables + a Redis consumer group AND
**eliminates the Re-Arm blocker outright** (the Re-Arm wipe drops the engine
tables; with no consumer, nothing needs them recreated — no live DB op required).

## 2. The one judgment call — re-sourcing the shutdown-race backstop (RESOLVED: option b)
The only load-bearing read is `_reconcile_open_pg_against_canonical`
(`NS/.../nui_bridge_actor.py:2138-2215`, called at on_start :2975): it closes
`live_trades` open rows when canonical `"position"` says flat — the case where a
`PositionClosed` fired AFTER the in-process bridge stopped on graceful shutdown.

**Decision: drop the backstop (option b), no re-source code.** Evidence: the
bridge's **orphan-close pass (4b, :3272-3400)** already closes `live_trades` open
rows when the NT-core cache says flat, and the cache is populated from **venue
truth** — NT-core's `ExecutionMassStatus` reconciliation against the exchange,
gated on `_native_mass_status_ts_ns > 0` (it actually queried Binance). That is
**strictly more authoritative** than the canonical mirror (a projection of the
same event stream). The shutdown-race position is flat at the venue at next boot,
so the venue-truth orphan-close closes it.
- **Behavioural delta (accepted):** shutdown-race rows now close after the
  cold-start guard releases (≥`heartbeat_startup_grace_secs` ~300s + venue
  mass-status) instead of immediately at boot, and are labelled
  `cache_says_closed` rather than `reconciled_closed`. More correct (venue >
  event-stream projection), marginally later. No row is left permanently stale.

## 3. Deletion scope (atomic cross-repo — CLAUDE.md §5 rule 10)

### NT-V3 (branch `redesign-db-cleanup-plan13-14`)
1. **`services/cdc-translator/`** — delete the entire service (translator.py,
   pg.py, encoding.py, handlers/, tests/, Dockerfile).
2. **`docker-compose.yml`** — remove the `cdc-translator` service block + drop
   `nt-v3-cdc-translator` from `HEALTH_MONITOR_CONTAINERS`.
3. **`postgres/init/33_canonical_trade_idempotency.sql`** (+ rollback) — delete
   (dead: no `"trade"` table). EXPECTED_COUNT −1, re-sync ledger, chmod 644.
4. **`scripts/hot-tier-trim.sh`** — remove the engine-table trim branches
   (`"order"`,`"position"`,`"order_event"`,`"trade"`).
5. **`scripts/verify-redis-loss.sh`** — remove the `JOIN "position"`
   bridge↔canonical assertion (becomes vacuous).
6. **`ops/health-monitor/health_monitor.py`** — (a) **the stablecoin canary was
   DELETED** (not repointed). It read the canonical `"position"` table and was a
   regression detector specific to the now-deleted projection pipeline; the
   bridge's own two-layer stablecoin filter (`nui_bridge_actor.py` `_STABLECOIN_
   LOGICAL_SYMBOLS`, ~:2587 + :3008) remains the PRIMARY guard against a
   stablecoin-as-position. **FOLLOW-UP (optional, operator decision):** add a
   `live_trades`-based secondary canary (`SELECT symbol FROM live_trades WHERE
   status='open' AND upper(symbol) IN (<stablecoins>)`) if a second independent
   detector is wanted — logged, not built (adding a new monitor is beyond "delete
   the projection"). (b) Removed `check_translator_lag` + `check_translator_handler_failures`
   + their CDC constants. **KEPT** the Redis disk-growth alert (`check_redis_disk_growth`)
   — the MessageBus streams still exist; its threshold is memory-based, not
   consumer-lag-based, so it stays correct with no consumer.
7. **Engine tables themselves** — NO live DROP migration needed: the Re-Arm wipe
   removes them and nothing recreates/consumes them. (The vendored
   `nautilus_core/schema/sql/*` files stay on disk, unapplied — harmless.)
8. **Docs** — this file; mark `CDC_TRANSLATOR_RUNBOOK.md` + WS3 plan SUPERSEDED;
   update `14a_DB_TABLE_INVENTORY.md`, `00_INDEX.md`, and `14e` (S5 mooted);
   correct the Re-Arm runbook `01_*.md:94` (delete the false "engine recreates"
   assumption + the now-removed blocker).

### NS (branch `plan14-s3-events-cutover` or a new `plan14-s6-*`)
9. **`nui_bridge_actor.py`** — remove `_reconcile_open_pg_against_canonical`
   (2138-2215) + its on_start call (2974-2980). Venue-truth orphan-close remains
   the sole, more-authoritative path.

### Deferred (separable, NOT blocking S6)
- Disabling the Redis MessageBus **publish** in strategy YAMLs
  (`nt.message_bus.database`) — cdc was its only consumer, so post-deletion the
  `trader-*:nautilus_msgbus` streams accumulate then autotrim at 60 min
  (harmless). Removing the publish is a fleet-wide config change touching every
  strategy + the NT-core node config → its own change with its own gate. Logged
  here as the follow-up; the streams are inert without it.

## 4. Gates / acceptance
- `test_init_file_count` (EXPECTED_COUNT −1), `test_schema_migrations_drift`,
  `test_initdb_replay`, `test_initdb_bootstrap_invariants` green after removing 33.
- cdc-translator test suite deleted with the service; the `cdc-translator-tests`
  CI job removed from `.github/workflows/ci.yml` (else RED on every push).
- health-monitor: no remaining reference to `"position"` / cdc-translator /
  the deleted check functions; `python -m py_compile` clean; the Redis
  disk-growth alert preserved. (Stablecoin canary deleted — see §3.6a.)
- NS: bridge boots without the canonical reconcile; a regression test that a
  shutdown-race stale `live_trades` row is closed by the orphan-close pass under
  venue-truth (`_native_mass_status_ts_ns>0`) — the path that now owns the case.
- grep proof: zero remaining references to `"position"`/`"order"`/`"trade"`/
  cdc-translator across NT-V3 + NS (excluding vendored `nautilus_core/`).
- 2×2 review (2 adversarial rounds) before push; human checkpoint on findings.

## 5. Re-Arm impact
Positive: the HIGH blocker is **eliminated** — no engine schema to recreate, no
out-of-band psql step, one fewer service to start, one fewer Redis consumer group.
Re-Arm `01_*.md` §A loses the (never-written) engine-schema step entirely.
