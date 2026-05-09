> **⚠️ ARCHIVED — frozen historical record. Do not act on this document.**
> Current canonical sources: [`docs/sys_docs/ARCHITECTURE.md`](../ARCHITECTURE.md) +
> [`CHANGELOG.md`](../../CHANGELOG.md). See
> [`docs/_archive/README.md`](README.md) for the archive index.

# WS-3 Option E — Redis MessageBus + CDC translator (canonical plan)

> **Status — 2026-05-03**: Phase 5 (fleet-wide rollout) SHIPPED in `[3.1.14]`. All 4 live strategies on Redis MsgBus. Phase 6 (cache=redis) and Phase 7 (bridge retirement) **formally cancelled** as production-readiness work — see [§0 Final-state decision log](#0-final-state-decision-log). Bridge stays permanently as the WS-2 truth source; CDC translator runs in parallel as the canonical-schema observability layer.

_Single canonical document for WS-3. Supersedes:_
- `WS3_PHASE1_RUNBOOK.md` (CachePostgresAdapter approach — abandoned 2026-05-02)
- All Phase A/B/2-6 nomenclature in `HANDOVER_2026-05-03.md` §3-§5 (operational shorthand only; the §4 Phase 1-7 numbering below is canonical)
- The "WS-3 Phase 1-6" table in `BUILD_PROCESS.md` line ~340 (CachePostgresAdapter roadmap; superseded by §4 of this doc)

_Authored 2026-05-02 after the Patch 05 canary attempt uncovered a deeper NT-core gap. Restructured 2026-05-03 with §0 decision log + production-readiness gate after fleet rollout shipped. Updated 2026-05-04 with §0.3.1 logging operational fixes shipped during the soak window. Updated 2026-05-06 with OPS-BACKUP-001 after `nt-v3-backup-scheduler` cron silence was reported, and OPS-CDC-LAG-001 after a CDC translator lag/error check was requested._

---

## 0. Final-state decision log

_This section is the load-bearing one. Read it before §1-9._

### 0.1 — End-state architecture (decision: bridge stays permanently)

**Decision (2026-05-03)**: Two writers run permanently, each writing to a disjoint table set in the same PostgreSQL database.

| Writer | Process | Subscribes to | PG tables (write) | Status |
|---|---|---|---|---|
| **Bridge actor** (`NUIBridgeActor`) | in-process per strategy (×4) | NT-core in-memory MessageBus | `live_trades`, `order_events` (WS-2 schema) | permanent |
| **CDC translator** (`nt-v3-cdc-translator`) | out-of-process, single instance | NT-core Redis stream MessageBus (publishes from all 4 strategies) | `"order"`, `"order_event"`, `"position"`, `"trade"`, `"account"`, `"account_event"`, `"instrument"`, `"currency"`, `"trader"`, `"strategy"` (WS-3 canonical NT-core schema) | permanent |

The two writers do not contend for the same rows — bridge writes WS-2 tables, translator writes WS-3 canonical tables. Both run indefinitely in parallel. Bridge retirement (formerly Phase 7) is **not on the roadmap**.

### 0.2 — Why the bridge stays (rationale)

The original Phase 7 plan ("after weeks of canonical schema running clean, migrate read consumers from `live_trades` to canonical, then `DROP TABLE live_trades`") is **rejected** for these reasons:

| Reason | Detail |
|---|---|
| **Independent failure domains** | Translator can crash, restart, fall behind, or be dropped entirely without affecting the path that drives trading. Removing the bridge welds previously-independent failure domains together. |
| **Different update cadences** | Bridge is in-process — it sees events in microseconds, before the strategy responds. Translator processes in ~5s batches with PG round-trips. Different perf profiles, different consumers want different things. |
| **Forensic redundancy** | If canonical schema gets corrupted (bad migration, bad replay, FK constraint violation cascade), `live_trades` is the second copy of position truth — written by a completely different code path. |
| **Strategy-friendly schema** | `live_trades` carries strategy-meaningful columns (`entry_tag`, `entry_carry_mult`, `regime_state`, `pnl_pct`) that NT-core's normalized schema doesn't carry. Re-implementing those as PG VIEWs or extra canonical columns is ~1 week of work. |
| **Log-truth filter ownership** | Bridge owns the rule-a/rule-b log-truth filter (per `[3.1.10]`). Moving that into the translator OR each consumer is ~3 days of work. |
| **Operational cost of keeping it** | ~zero. Bridge is in-process — no extra container, no extra socket, no extra disk. |
| **Operational cost of dropping it** | 6-8 weeks: Phase 3 (backfill) + Phase 4 (migrate every consumer: manager UI, telegram-relay, analytics, strategy mixins) + Phase 5 (cache=redis) + Phase 7 (drop tables). Net work removes a working safety net. |

The CDC translator + canonical schema is the **observability + future-portability** layer: any new consumer that wants the NT-core-shaped view (manager UI v3, third-party analytics, NT Cloud sync) can read it. The bridge + `live_trades` is the **production trading data plane**: every strategy queries it, every alert reads it, every dashboard renders from it.

### 0.3 — Production-readiness gate (final readiness checkpoint)

These 10 items define "production-hardened across the full fleet". 5 shipped today; 5 remain:

| Gate item | Status as of 2026-05-03 | Remaining work |
|---|---|---|
| All 4 strategies on Redis MsgBus | ✅ Phase 5 shipped | 0 |
| 24h fleet-wide soak with parity holding for every strategy | ⏳ in progress (closes 2026-05-04 11:02 UTC) | passive observation |
| Stablecoin filter returns 0 rows continuously | ✅ verified | 0 |
| Translator lag < 60s sustained | ✅ verified (lag=0 across all 4 streams) | 0 |
| Telegram alerts wired (translator-lag, stablecoin) | ✅ shipped | drift alert intentionally deferred (see §0.5) |
| DR drills re-run against canonical schema | ⏳ post-soak operational task | ~4h |
| Redis-loss recovery rehearsal completed and documented | ⏳ post-soak operational task | ~2h |
| WS-1 Stage 2 hot-tier real-trim cron fired and verified | 🚨 BLOCKED — `nt-v3-backup-scheduler` cron not firing since 2026-05-02 19:12 UTC | Restore scheduler cron, recover/verify missed backups, then verify hot-tier trim |
| F-3 Ed25519 signing fix shipped | ✅ shipped (Strategies `81d5bb0`) | 0 |
| CHANGELOG `[3.1.14]` entry documenting fleet-wide Phase 2 graduation | ✅ shipped | `[3.1.16]` will document gate-closure |

**Total remaining work to declare production-hardened**: blocked on OPS-BACKUP-001 recovery, then DR drill + Redis-loss rehearsal. Target date must be reset after scheduler recovery and backfill verification.

### 0.3.1 — Operational fixes shipped during the soak window (2026-05-04)

The 24h Phase 5 soak (opened 2026-05-03 11:02 UTC) uncovered four production-relevant defects on the live fleet that had to be fixed before the gate could close. None of these are gating items per §0.3 — they're operational repairs the soak surfaced — but they're shipped and should be documented in `[3.1.15]` alongside the soak-passed declaration.

| # | Fix | Symptom uncovered during soak | Commits | Effort | Outcome |
|---|---|---|---|---|---|
| 1 | **Cold-start adoption — managed-format `nt_position_id` is sufficient proof** | After exit-side fix restart, BABY/LA fell into permanent EXTERNAL classification because the bridge's `_project_cache_to_pg` UPSERT had erased the audit-trail proof fields (`reason`, `entry_tag`, `opening_order_id`) that `_pg_claim_symbols_for_strategy`'s `EXISTS` subquery required. SQL split: `status='open'` uses format-only proof (managed nt_position_id is itself NT-core's ownership claim); `status='reconciled_closed'` keeps the audit-trail `EXISTS` requirement. | Strategies `b24500a` | ~2h | 7/8 ns4dca positions re-claimed as MANAGED on next restart; verified end-to-end |
| 2 | **LOT_SIZE entry-side step quantizer (universal)** | BABYUSDT-class entries were occasionally rejected with `-1013 LOT_SIZE` because `instrument.make_qty()` only enforces `size_precision` (decimal places), not `size_increment` (LOT_SIZE step). New helper `quantize_qty_to_step()` floors to step, enforces min_quantity + min_notional, ALWAYS rounds DOWN to never cross intended budget. | Strategies `748248a`, NT-V3 SDK mirror; demo `examples/minimal_strategy.py` | ~3h | All 4 strategies pick up the helper at deploy; no entry-side LOT_SIZE rejections post-deploy |
| 3 | **LOT_SIZE exit-side step quantizer (universal)** | BABYUSDT stoploss spammed 171 LOT_SIZE rejections in 24h because the exit path used `instrument.make_qty()` not the step-quantizer. SDK central close API (`client.close_position` / `reduce_position` / `resubmit_order`) and S6/S11 direct exit paths now route through the step-aware helper. | Strategies `e4f171b`, NT-V3 `189d91c` | ~2h | Zero new LOT_SIZE rejections post-deploy |
| 4 | **Position-check scoping — universal Path B silencer** | NT-core's continuous position-check loop walked every venue position every `position_check_interval_secs` and trip Path B (`_process_venue_reported_positions`, `live/execution_engine.py:1091`), which skips the `is_within_single_unit_tolerance` check applied in Path A. Result: ~85 errors/hour fleet-wide on commission-net cache vs step-rounded venue dust deltas. Runner now wires `reconciliation_instrument_ids` from the same source as `external_order_claims` (universe ∪ live PG claims). Universal fallback: when no managed instruments to scope to, set `position_check_interval_secs=None` (continuous loop disabled; startup recon + open-order checks + own-books audits remain). | Strategies `31afbf0`, NT-V3 `69db35f` | ~3h | Fleet-wide: ~85 errors/hour → 0 sustained. Boot-time blip on ns4dca-ctl AAVE/LA exhausts after 3 retries (NT-core `position_check_retries=3` ceiling) then permanent silence. |
| 5 | **Bridge↔canonical cross-writer reconciliation** | at-v11-ho's DOGE close at 08:50:00 UTC was a `PositionClosed` event that fired ~388ms AFTER the bridge actor stopped on graceful shutdown — bridge missed it, but the out-of-process CDC translator captured it via Redis and updated canonical correctly. On restart the cold-start guard refused to clean up the stale `live_trades` row (correctly defending against EXTERNAL row-id churn), creating a 60×/hour orphan-close-skipped warning. Fix: bridge's `_project_cache_to_pg` now runs an idempotent `UPDATE...FROM "position"` pre-fetch step that closes `live_trades` rows where canonical knows them as flat (`signed_qty=0` + `ts_closed > 0`) — gated by a freshness check (`live_trades.created_ts < canonical.ts_closed`) to prevent re-open races. Same philosophy as NT-core's `_check_position_discrepancy`, but applied between the two writers rather than between cache and venue. See `ARCHITECTURE.md` §4.1.G. | Strategies `d5a6f44`, NT-V3 `a050925` | ~2h | Stale at-v11-ho row id=505 closed automatically on restart at 10:29:00.99 UTC; cold-start guard goes silent; bridge↔canonical parity restored. Eventual consistency on translator lag preserved. |

**Why these mattered for production-readiness**: items 2 and 3 are LOT_SIZE rejections (real fills failing); item 1 unblocked auto-recovery of orphaned positions on restart; item 4 eliminated alert noise that was masking the real translator/health-monitor signals during the soak. Without these fixes the soak gate would have been declared "passed but flapping" — items 1-3 are bugs, item 4 is signal-to-noise hygiene.

**Memory**: `project_nt_v3_position_check_scoping.md` documents item 4 in detail (RCA, audit trail, fallback rationale).

### 0.3.2 — OPS-BACKUP-001: backup-scheduler cron outage (added 2026-05-06)

| Field | Value |
|---|---|
| Severity | P0/P1 production-hardening blocker |
| Reported fact | `nt-v3-backup-scheduler` cron has not fired since 2026-05-02 19:12 UTC |
| Impact | ~3 days of missed backups plus missed `hot-tier-trim` execution |
| Gate effect | Supersedes the prior "cosmetic unhealthy" classification; `[3.1.16]` cannot be finalized until recovery is verified |
| Status | FIXED 2026-05-07 — scheduler restored; hourly/daily backups, disk-watch, and cold-archive firing again; hot-tier-trim next scheduled verification still pending |

RCA:

1. `postgres/scheduler/crontab` was bind-mounted directly onto BusyBox's spool as a host-owned `1000:1000` / `0664` file. BusyBox `crond` silently ignored it; it only fired when the crontab was root-owned and mode `0600`.
2. `scripts/validate-scheduler-crontab.sh` only checked that `crond` started. It did not prove the crontab was accepted and executed.
3. The healthcheck correctly detected missing `/tmp/crond.alive`, but Docker does not restart containers merely because they are `unhealthy`; `restart: unless-stopped` only reacts to process exit.
4. After the crontab started firing, the first hourly job still failed because critical network env (`NUI_HOST`, `NUI_PORT`, `DOCKER_HOST`, `DISK_WATCH_MOUNT`) was not safely available to every cron job. The crontab now prefixes each affected command with the env it needs.
5. The first recovered cold-archive cron run at 2026-05-07 02:00 UTC fired but failed 23/24 partitions because existing archive directories were owned by `nobody:nogroup`. The root write-probe only checked `$COLD_ROOT`, not existing partition directories. Live ownership was repaired to `1000:1000`, and `cold-archive.sh` now fails fast with rc=4 if any existing archive directory is not writable by the scheduler runtime user.

Recovery evidence:

- Live scheduler runtime crontab is copied into `/var/spool/cron/crontabs/root` as `root:root` / `0600`.
- `/tmp/crond.alive` is fresh and the container healthcheck is `healthy`.
- `pg-backup-hourly` succeeded from cron every hour through 2026-05-07 03:00:59 UTC.
- `pg-backup-daily` succeeded from cron at 2026-05-07 00:30:58 UTC.
- `disk-watch` succeeded from cron every 30 minutes through 2026-05-07 03:00 UTC.
- `cold-archive` succeeded through the scheduler wrapper at 2026-05-07 02:53:44 UTC with `attempted=24 succeeded=24 failed=0 rc=0` after ownership repair.

Required work queue:

1. DONE — Confirm scheduler container/process health, cron daemon status, and last successful job timestamps.
2. DONE — Identify why cron stopped firing after 2026-05-02 19:12 UTC.
3. DONE — Restore scheduled backup execution.
4. DONE — Produce a fresh backup artifact after recovery.
5. TODO — Verify the next scheduled `hot-tier-trim` completes after recovery (next scheduled 2026-05-07 05:30 UTC).
6. DONE — Harden monitoring/self-heal path so stale heartbeat exits PID 1 and `restart: unless-stopped` can recover the container.
7. DONE — Repair cold-archive bind-mount ownership and add fail-fast detection for non-writable existing archive directories.

### 0.3.3 — OPS-CDC-LAG-001: CDC translator lag/error audit (added 2026-05-06)

| Field | Value |
|---|---|
| Severity | P1 production observability / recovery-confidence blocker until scoped |
| Reported fact | CDC translator lag/error check requested; exact error window, affected streams, and recovery state must be established from runtime evidence |
| Impact | Canonical NT-core tables can lag or miss events, weakening bridge-vs-canonical reconciliation, DR replay confidence, and translator-lag alert credibility |
| Gate effect | `[3.1.16]` cannot be finalized with an unexplained active translator lag/error; if historical and recovered, document RCA + bounded impact |
| Status | ACTIVE INCIDENT FIXED 2026-05-07 — translator PG reconnect + Redis pending replay shipped; all production streams verified `pending=0` / `lag=0`; alert-path rehearsal still pending |

2026-05-07 RCA + recovery:

1. `nt-v3-cdc-translator` held one long-lived psycopg2 connection. Postgres restarted during the backup-scheduler recovery window, leaving the translator process alive with a closed PG connection.
2. The main loop caught `psycopg2.InterfaceError: connection already closed`, slept 5s, then reused the same dead connection. This created the repeated CDC error loop reported from AT-V11.
3. Messages delivered by `XREADGROUP` before commit/XACK remained in Redis' pending-entry list. The old loop only read `">"` new messages, so those pending entries were not replayed after a restart.
4. Fix: `services/cdc-translator/translator.py` now reconnects closed PG connections, rolls back quietly when rollback itself hits a closed connection, drains this consumer's pending entries with stream id `0` before reading new `">"` messages, and debug-logs tombstoned pending entries without log flooding.
5. Live mitigation: `nt-v3-cdc-translator` was restarted, then rebuilt/recreated with the patch. AT-V11 recovered from `pending=1,449,336` / `lag=0` after initial restart to `pending=0` / `lag=0` after the patched replay. NS4DCA, S1, and S1 V12 were also verified `pending=0` / `lag=0`.
6. Canonical freshness after recovery: `"account_event"` updated at 2026-05-07 08:00:03 UTC. `"order"`, `"order_event"`, `"trade"`, and `"position"` had older max `created_at` values because no newer order/position lifecycle activity was observed in the bridge tables during the incident window (`live_trades` max activity 2026-05-06 09:03:22 UTC, `order_events` max 2026-05-05 06:00:02 UTC).

Required work queue:

1. DONE — Capture `nt-v3-cdc-translator` health, restart history, and logs around the reported lag/error window.
2. DONE — Measure Redis stream lag and pending/acked state for every live strategy stream, not just container health.
3. DONE — Query translator failure markers and canonical table max timestamps for `"order"`, `"order_event"`, `"position"`, `"trade"`, and account tables.
4. DONE — Cross-check canonical freshness against bridge tables (`live_trades`, `order_events`) for recent strategy activity.
5. TODO — Verify the health-monitor translator-lag alert threshold/path fires on real lag and clears after catch-up.
6. DONE — Record RCA, affected time range, missed/delayed rows if any, and recovery verification evidence.

### 0.4 — Phase status table (canonical 1-7 numbering)

| Phase | Description | Status | Disposition |
|---|---|---|---|
| **1** — Redis infra | `nt-v3-redis` container with AOF + noeviction | ✅ shipped 2026-05-02 | done |
| **2** — CDC translator service | `services/cdc-translator/` consumer + handlers + idempotent UPSERT writers | ✅ shipped 2026-05-02 | done |
| **3** — Strategy YAML wiring (canary first) | `nt.message_bus.database.type: redis` on ns4dca-ctl | ✅ shipped 2026-05-02 (`[3.1.13]` Phase A) | done |
| **4** — Smoke + soak (canary acceptance) | 7≡7 bridge↔canonical parity, handler-schema alignment | ✅ shipped 2026-05-03 (`[3.1.13]` Phase B) | done |
| **5** — Extend to remaining strategies | s1-vd, s1-vd-v12-bidir, at-v11-ho on Redis MsgBus | ✅ shipped 2026-05-03 (`[3.1.14]`) | done |
| **6** — Cache backing on Redis (optional) | `nt.cache.database.type: redis` for boot-state persistence | ❌ **CANCELLED** as production-readiness work | available as ~1-day opt-in if boot latency becomes a concern |
| **7** — Bridge retirement (optional) | Migrate read consumers, `DROP TABLE live_trades` | ❌ **CANCELLED** | bridge stays permanently; see §0.1-0.2 |

The "Phase A / Phase B / Phase 2 / Phase 5 / Phase 6" nomenclature in `HANDOVER_2026-05-03.md` is operational shorthand from the session that shipped Phases 3-5; it maps onto the canonical 1-7 table above. Going forward, use 1-7.

### 0.5 — KEEP/DROP triage (production-hardening scope)

The remaining work fits into three buckets — KEEP (gate items + cheap wins), KEEP-LIGHT (bundle into other commits), or DROP (don't ship until concrete demand arrives).

**KEEP — must ship before declaring production-hardened (§0.3 gate)**

| Item | Why kept | Effort |
|---|---|---|
| 24h fleet-wide soak | Without it, slow leaks (memory growth, stale connections) go undetected | passive (running) |
| DR drill against canonical schema | Untested backup = no backup. Canonical tables are now part of production state | ~4h |
| Backup-scheduler cron outage remediation + missed-backup recovery | Missed backups are a data-protection incident; missed hot-tier trim can become a disk-fill outage | ~1-2h diagnosis + backfill; verify before gate |
| CDC translator lag/error audit + recovery verification | Canonical tables are the recovery/reconciliation evidence layer; unexplained lag breaks trust in replay and alerts | ~1h diagnosis + evidence capture |
| Translator handler-failure metric/alert | Soak watcher caught two silent-drop bugs today (heartbeat, CryptoPerpetual). Without this, future drops go undetected | ~1.5h |
| Redis disk-growth alert | `autotrim_mins=60` not foolproof; AOF rewrite can balloon. Disk-fill = outage | ~1h |
| 7 pre-existing test failures triage | Red CI = broken quality gate | ~4h |
| Binance recvWindow tuning (5000→10000ms) | Saw real production -1021 today at 04:45 UTC; 30-min fix | ~30 min |
| Translator crash rehearsal — single verification | Confirm idempotency on restart (one run, not a full DR plan) | ~30 min |

**KEEP-LIGHT — bundle into other commits, no standalone work**

| Item | Bundle with |
|---|---|
| `ARCHITECTURE.md` end-to-end diagram update (add Redis + CDC translator) | Same commit as `[3.1.16]` gate-confirmation entry |
| Redis AOF backup policy doc | Same commit as DR drills doc update |
| `candles_5m` staleness workaround documented in runbook | Add 1 paragraph to existing `OPERATIONS.md` or `CDC_TRANSLATOR_RUNBOOK.md` |

**DROP — explicitly out of scope for production-readiness**

| Item | Why dropped |
|---|---|
| Bridge↔canonical drift alert | The lag alert (already shipped) catches translator failure. Drift is a Phase 4-style consumer-migration concern. Re-evaluate only if a downstream consumer ever reads canonical |
| Long Redis outage simulation (>1h) | Theoretical mpsc OOM scenario. Real outages are sub-minute (NT-core auto-reconnect). YAGNI |
| Translator throughput baseline + scaling plan | ~10 events/sec aggregate today, lag=0. Re-measure only if lag grows |
| F-17 (at-v11-ho DOGE 499/500 duplicate) | 4 rows of historical clutter. Doesn't affect trading. Investigate when bored |
| M-tier cosmetic cache reads (`_current_equity`, `_compute_open_upnl`, `_publish_nui_leg_overlays`) | "Cannot drive a venue order" per the description. Pure UI display drift |
| Exit-path step-quantizer apply | Each strategy's exit code already has a defensive iterative loop. Refactor for consistency, not a bug fix. YAGNI |
| CodeRabbit nits from PR #2 | Cosmetic. Address opportunistically when touching the same file |
| Item 52 — Modify-stop UI re-enable | Operator decision was to remove. Product decision, not quality gate |
| Index/basis/funding panels refinement | Feature work, not readiness |
| `CUTOVER_PORT_LOG.md` backlog | Backlog-of-backlogs |
| **Phase 3** — historical canonical backfill | Optional. Bridge has the history. Only matters if a consumer demands canonical-only |
| **Phase 4** — read-consumer migration | Strictly optional. Bridge can stay forever |
| **Phase 6** — `cache.database.type: redis` | ~10s boot speedup. Not a readiness concern. Latency optimization |
| **Phase 7** — bridge retirement / `DROP TABLE live_trades` | See §0.1-0.2 — formally cancelled |
| Patch 04 standalone retirement | Dead code, harmless. Drops in next NT-core bump diff naturally |
| `SDK_INTEGRATION.md` refresh | Defer with Phase 4 itself (which won't happen) |
| Phase 4 read-consumer migration playbook | Defer with Phase 4 itself |
| `pg_password.secret` rotation policy update | Edit-in-place at next rotation |
| ~~`nt-v3-backup-scheduler` cosmetic unhealthy~~ | **SUPERSEDED 2026-05-06**: cron silence is real (`nt-v3-backup-scheduler` not firing since 2026-05-02 19:12 UTC); moved to KEEP blocker OPS-BACKUP-001 |

### 0.6 — Final-state suggested shipping order

Updated 2026-05-04: AM block was consumed by the operational fixes in §0.3.1 (cold-start adoption, LOT_SIZE entry+exit, position-check scoping). Subsequent days are unchanged.

```text
2026-05-03 11:02 → 24h fleet soak opened
2026-05-04 AM    → ✅ §0.3.1 operational fixes shipped (4 commits across 2 repos);
                   ⏳ soak gate still closes 2026-05-04 11:02 UTC; [3.1.15] entry
                     drafts at 11:07 UTC wakeup (soak-passed + §0.3.1 fixes)
2026-05-04 PM    → recvWindow tuning ✅ shipped + 7 test-failures triage ✅ resolved
                   (one Strategies-repo + NT-V3 commit batch)
                   ALSO completed today (compressed schedule):
                   • translator handler-failure alert ✅ shipped + verified firing
                   • Redis disk-growth alert ✅ shipped + verified firing
                   • translator-crash rehearsal ✅ done (idempotent recovery)
                   • API key Ed25519 rotation ✅ resolved (operator incident)
                   • [3.1.16] DRAFT entry ✅ written
2026-05-05       → Hot-tier-trim cron observation FAILED/BLOCKED:
                   scheduler cron not firing since 2026-05-02 19:12 UTC
2026-05-06       → FIRST: OPS-BACKUP-001 recovery — restore scheduler cron,
                   backfill/verify missed backups, verify hot-tier trim.
                   ALSO: OPS-CDC-LAG-001 — scope CDC translator lag/error,
                   verify Redis stream lag, canonical freshness, and alert clear.
                   THEN: DR drill against canonical + Redis-loss verification
                   (~6h ops session) after backup recovery is clean.
2026-05-07 PM    → Promote [3.1.16] from DRAFT to SHIPPED only after
                   OPS-BACKUP-001 + OPS-CDC-LAG-001 + DR drill +
                   Redis-loss verification pass

POST-[3.1.16] roadmap:
2026-05-12 →    [3.1.17] Stage 1+2 — Binance signing unification through NT-core's
                BinanceHttpClient. Migrate position_recovery.py + futures_risk.py
                to accept injected http_client. ~1 day. See SIGNING_UNIFICATION_PLAN.md.
2026-05-19 →    [3.1.17] Stage 3 — delete strategies/shared/signing.py +
                nui/sdk/venue_binance.py. Final cleanup + canary verification.
2026-05-26 →    [3.1.17] Stage 4 (manager unification) — decide Option A (RPC
                delegation) vs Option B (manager-side helper); ship accordingly.
```

After `[3.1.16]`, the WS-3 workstream is **done**. Phases 3-7 stay in §4 below as historical reference, formally cancelled, available as opt-in if a future need arrives.

---

## 1. Why we pivoted

The original WS-3 Phase 1 runbook assumed pristine NT-core `v1.224.0`'s `CachePostgresAdapter` was a complete drop-in replacement for the in-memory cache. The 2026-05-02 canary boot smoke against `nt-v3-ns4dca-ctl` falsified that assumption:

- Patch 05 (kernel dispatch for `cache.database.type == "postgres"`) **fired correctly**: `CachePostgresAdapter: READY` appeared in the strategy log.
- The adapter then called `Cache.cache_instruments()` during boot, which delegated to `adapter.load_instruments()` (plural) — **unimplemented in pristine v1.224.0**, raising `NotImplementedError: method 'load_instruments' must be implemented in the subclass`.
- Strategy entered restart-loop. We rolled back the YAML stanza, canary returned to WS-2 mode, 7 open `live_trades` rows preserved, no data loss.

Subsequent forensic audit (see [`nautilus_core/PATCHES.md`](../nautilus_core/PATCHES.md) §05 "Forward-blocker for Phase 1 deploy: Patch 06+ scope") found:

- `CachePostgresAdapter` overrides only **15 of 41 abstract methods** declared on `CacheDatabaseFacade`.
- 6 of the 26 missing methods fire during boot (`load_instruments`, `load_synthetics`, `load_accounts`, `load_positions`, `load_index_order_position`, `load_index_order_client`).
- 3 fire on the runtime hot-path (`add_position`, `update_position`, `delete_order`).
- Upstream `v1.225.0` and `v1.226.0` (latest as of 2026-05-02) ship a **byte-identical** `cache/adapter.py` and a **byte-identical** kernel cache-dispatch block. Bumping NT-core does not close the gap.
- Zero release-note or commit-message hits for `postgres|CachePostgres|cache.database` in the v1.224.0→v1.226.0 window (250 commits). The cache-postgres path is not on upstream's active roadmap visible to us.

A "Patch 06" approach (complete the adapter ourselves: ~500 LOC across Rust impl, pyo3 bindings, Python adapter) was scoped but rejected as the primary path because:

1. It puts hot-path Rust changes on a live-trading container.
2. It maintains a fork of NT-core's cache layer indefinitely.
3. It requires cargo + image rebuilds for every iteration.

Investigating what the Rust crate does support natively at v1.224.0 (`crates/infrastructure/Cargo.toml:23-41` + `redis/cache.rs` + `redis/msgbus.rs`) revealed the alternative this document plans:

> NT-core's **`RedisMessageBusDatabase`** is complete, kernel-wired, and publishes every domain event (`OrderFilled`, `PositionOpened`, `AccountState`, …) to a Redis stream as it happens. We can run a small out-of-process subscriber that consumes from the stream and projects events into the canonical NT-core PG tables ourselves, on our schedule, without touching NT-core source.

That is Option E. This document is its plan of record.

---

## 2. Architecture

```
                                                          ┌─────────────────────────┐
   ┌───────────────────────────┐                          │  nt-v3-postgres         │
   │  nt-v3-ns4dca-ctl         │                          │                         │
   │                           │                          │  WS-2 schema (existing) │
   │  NT-core                  │                          │  ├ live_trades          │
   │  ├ Cache (in-memory)      │                          │  ├ order_events         │
   │  │  default — UNCHANGED   │                          │  └ account_snapshots    │
   │  ├ MessageBus(Redis) ◄────┤── new                    │                         │
   │  ├ NUIBridgeActor         │                          │  WS-3 canonical schema  │
   │  │  in-process            │                          │  (NT-core layout)       │
   │  │  (subscribes to        │                          │  ├ "order"              │
   │  │   in-memory MsgBus,    │                          │  ├ "order_event"        │
   │  │   writes live_trades)  │                          │  ├ "position"           │
   │  └ strategy code          │                          │  ├ "trade"              │
   └───────────────┬───────────┘                          │  ├ "account"            │
                   │                                      │  └ "account_event"      │
                   │ NT-core's Rust mpsc → tokio task     │                         │
                   │ XADD <trader>:msgbus:stream          └────────▲────────▲───────┘
                   ▼                                                │        │
   ┌───────────────────────────┐                                    │        │
   │  nt-v3-redis              │                                    │        │
   │                           │  XREADGROUP "cdc-translator"       │        │
   │  AOF persistence          │  per stream                        │        │
   │  no eviction              │  ──────────────────────────────────┴─────► │
   │  msgbus streams (7 d TTL) │                                             │
   │  (cache state — Phase 6)  │                                             │
   └───────────────────────────┘                                             │
                                                                             │
                                                          ┌──────────────────┴──────┐
                                                          │  nt-v3-cdc-translator   │
                                                          │                         │
                                                          │  Python consumer        │
                                                          │  topic→handler dispatch │
                                                          │  idempotent INSERTs +   │
                                                          │  ON CONFLICT updates    │
                                                          └─────────────────────────┘
```

### Two writers, disjoint scope

| Writer | Process | Subscribes to | Writes to PG | Status |
|---|---|---|---|---|
| **NUIBridgeActor** | in-process, one per strategy (×4) | NT-core in-memory MessageBus | `live_trades`, `order_events`, `reconciliation_log` (WS-2 schema) | unchanged from `[3.1.10]` |
| **nt-v3-cdc-translator** | out-of-process, single | NT-core Redis stream MessageBus (publishes from all 4 strategies) | `"order"`, `"position"`, `"trade"`, `"account"`, `"account_event"`, `"order_event"` (WS-3 canonical schema) | NEW |

The two writers do not contend for the same rows — bridge writes WS-2 tables, translator writes WS-3 canonical tables. Both can run indefinitely in parallel; bridge retirement (former WS-3 Phase 6) becomes optional rather than required.

### NT-core patches under Option E

| Patch | Status under Option E |
|---|---|
| 01 — Spot wallet → PositionStatusReport | unchanged (still required) |
| 02 — REVERTED previously | unchanged |
| 03 — Native-report adoption flow | unchanged (still required) |
| 04 — CachePostgresAdapter init retry + drop log | **OBSOLETE** (we no longer use CachePostgresAdapter) — keeping for now in case we ever revisit Cache=Postgres; documented as "applied but unused" in PATCHES.md |
| 05 — Kernel cache dispatch for `type: postgres` | **OBSOLETE** — reverted from kernel.py; PATCHES.md entry marked as such |

Patches 01 and 03 carry independent of cache strategy. Patch 04 stays in the tree for now (its hunks are small and don't conflict with anything) but its operational rationale is moot — when we eventually retire it depends on whether Patch 06 (complete CachePostgresAdapter) ever becomes attractive again.

---

## 3. Why Option E over the alternatives

| Option | Time | Risk | NT-core patches | Forward-port debt | Bridge retirable | Recommended? |
|---|---|---|---|---|---|---|
| A — Patch 06 (complete CachePostgresAdapter) | 3-5 days | HIGH | 5 (incl. hot-path Rust) | high | yes | ✗ — too much surface for marginal gain |
| B — stub-and-bridge + views | ~4 hours | low-medium | 1 (Patch 05 + Python no-ops) | medium | partially | ✗ — leaves CachePostgresAdapter half-broken in the tree |
| C — pure SQL views over `live_trades` | ~2 hours | near-zero | 0 (drop Patch 05) | none | no | viable for read-only canonical-schema visibility |
| D — custom Python adapter | 1-2 days | medium | 1 (Patch 05) | medium | yes | reinvents NT-core's Rust crate in Python |
| **E — Redis msgbus + CDC translator** | **~3 days** | **LOW** | **0 (drop Patch 05)** | **none** | **n/a — bridge stays** | ✓ this plan |

Option E uses NT-core's officially-maintained, kernel-wired Redis path. The translator is small (~400 LOC of our own code we already understand from the bridge), and the bridge stays in place as a safety net throughout. If translator development hits any unforeseen blocker, the strategy keeps trading on WS-2 infrastructure while we debug.

> **Note (2026-05-03)**: the "Bridge retirable" column for Option E originally said "yes (eventually)". Updated to "n/a — bridge stays" after the Phase 5 fleet-wide rollout shipped and the §0 final-state decision was recorded. Bridge retirement is no longer on the WS-3 roadmap.

---

## 4. Phased rollout

### Phase 1 — Redis infra (zero strategy touch)

```yaml
# docker-compose.yml (additive)
nt-v3-redis:
  image: redis:7-alpine
  container_name: nt-v3-redis
  restart: unless-stopped
  networks:
    - nautilus-net
  volumes:
    - ./data/redis:/data
  command:
    - redis-server
    - --appendonly
    - "yes"
    - --appendfsync
    - everysec
    - --maxmemory
    - 1gb
    - --maxmemory-policy
    - noeviction
    - --save
    - ""
  healthcheck:
    test: ["CMD", "redis-cli", "ping"]
    interval: 10s
    timeout: 3s
    retries: 5
  deploy:
    resources:
      limits:
        cpus: "1.0"
        memory: 1280M
  user: "999:999"   # redis image's standard UID
  read_only: true
  tmpfs:
    - /tmp:size=16m
  security_opt:
    - no-new-privileges:true
  cap_drop: [ALL]
```

**`maxmemory-policy: noeviction`** is critical. NT-core's MessageBus stream entries are not safe to evict — losing one means losing a trading event. NT-core auto-trims old entries via `autotrim_mins` config (default 60 min); on overflow Redis returns OOM error, the publisher's mpsc buffers, and we get a structured signal rather than silent loss.

**`appendfsync everysec`** trades at-most-1-second of write loss on Redis crash for a 10× write-throughput improvement vs `always`. For a CDC stream where the producer is local (same host) this is the right balance.

**`save ""`** disables RDB snapshots; AOF is the single source of persistence. RDB on top of AOF is redundant for our use case and competes for disk I/O during AOF rewrites.

**Smoke**: `docker exec nt-v3-redis redis-cli ping` returns `PONG`. `ls -la data/redis/` shows `appendonlydir/` after first write.

### Phase 2 — CDC translator service

```
   services/cdc-translator/
   ├── Dockerfile
   ├── translator.py          ← main consume loop + topic dispatch
   ├── handlers/
   │   ├── __init__.py
   │   ├── order_events.py    ← OrderAccepted, OrderFilled, OrderCanceled, OrderRejected, OrderExpired, OrderModified
   │   ├── position_events.py ← PositionOpened, PositionChanged, PositionClosed
   │   ├── account_events.py  ← AccountState
   │   └── trade_events.py    ← (TradeTick from order fills, projected into "trade" table)
   ├── pg.py                  ← psycopg2 connection pool + idempotent UPSERT helpers
   ├── encoding.py            ← msgpack/json decode wrapping NT-core's MessageBus payload format
   └── tests/
       └── test_handlers.py
```

```yaml
# docker-compose.yml (additive)
cdc-translator:
  build: ./services/cdc-translator
  image: nt-v3-cdc-translator:latest
  container_name: nt-v3-cdc-translator
  restart: unless-stopped
  networks:
    - nautilus-net
  depends_on:
    nt-v3-redis: {condition: service_healthy}
    nt-v3-postgres: {condition: service_healthy}
  environment:
    REDIS_HOST: nt-v3-redis
    REDIS_PORT: "6379"
    POSTGRES_HOST: nt-v3-postgres
    POSTGRES_PORT: "5432"
    POSTGRES_USERNAME: nt_trading_ops
    POSTGRES_DATABASE: nt_trading
    CDC_CONSUMER_GROUP: cdc-translator
    CDC_CONSUMER_NAME: translator-1
    CDC_LAG_ALERT_SECS: "60"
  secrets:
    - pg_password
  command:
    - sh
    - -c
    - |
      if [ -f /run/secrets/pg_password ]; then
        export POSTGRES_PASSWORD="$$(cat /run/secrets/pg_password)"
      fi
      exec python /app/translator.py
  healthcheck:
    test: ["CMD-SHELL", "python -c 'import time,pathlib,sys; f=pathlib.Path(\"/tmp/cdc_translator_alive\"); sys.exit(0 if f.exists() and (time.time()-float(f.read_text().strip()))<120 else 1)'"]
    interval: 30s
    timeout: 5s
    retries: 3
    start_period: 30s
  deploy:
    resources:
      limits:
        cpus: "0.5"
        memory: 512M
  read_only: true
  tmpfs:
    - /tmp:size=16m
  security_opt:
    - no-new-privileges:true
  cap_drop: [ALL]
```

The translator's main loop is straightforward (see Phase 3 in this doc; translator.py outline below).

### Phase 3 — Strategy YAML wiring (canary first)

```yaml
# Nautilus_Strategies/strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml
nt:
  # ... existing exec_engine / risk_engine / data_engine ...

  # WS-3 Phase 1 (Option E): publish all MessageBus events to Redis stream
  # so the out-of-process CDC translator can consume + project to canonical
  # PG schema. NT-core's Rust-side RedisMessageBusDatabase is the publisher
  # (kernel.py:290 dispatches type=redis to nautilus_pyo3.RedisMessageBusDatabase).
  # The in-process NUIBridgeActor's existing in-memory MessageBus subscription
  # is unaffected — both subscribers receive every event.
  message_bus:
    database:
      type: redis
    encoding: msgpack
    autotrim_mins: 60
    use_trader_prefix: true
    use_instance_id: false
    streams_prefix: nautilus_msgbus
```

```yaml
# strategies.d/ns4dca-ctl.yml (operator overlay)
services:
  ns4dca-ctl:
    # ... existing fields ...
    environment:
      # ... existing strategy env ...
      # WS-3 Phase 1 (Option E): Redis MessageBus connection.
      # NT-core's RedisMessageBusDatabase reads these env vars at boot.
      REDIS_HOST: nt-v3-redis
      REDIS_PORT: "6379"
    # `command:` reverts to plain `python ...` — no POSTGRES_PASSWORD shim
    # is needed because the strategy no longer talks directly to PG for
    # cache state.
    command: >-
      python /app/strategies/run.py
      --demo
      --config /app/strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml
```

Note the simplifications from the old Patch 05 attempt:

- No `POSTGRES_HOST/PORT/USERNAME/DATABASE` env vars (NT-core doesn't talk to PG under Option E)
- No `pg_password` secret mount (not needed)
- No command shim (no env-var sourcing needed)
- No `cache.database.type: postgres` stanza in strategy YAML (cache stays in-memory)

### Phase 4 — Smoke + soak

**T+0 boot smoke**:

```bash
# 1. Restart canary
docker compose -f docker-compose.yml -f strategies.d/ns4dca-ctl.yml up -d --force-recreate ns4dca-ctl

# 2. Verify NT-core publishing to Redis
docker exec nt-v3-redis redis-cli --no-auth-warning XINFO STREAM \
  "nautilus_msgbus:trader-NS4DCA-CTL-BINANCE-NT:msgbus:stream" 2>&1 | head -5
# expected: `length` increasing, `last-entry` recent

# 3. Verify translator consumer group
docker exec nt-v3-redis redis-cli XINFO GROUPS \
  "nautilus_msgbus:trader-NS4DCA-CTL-BINANCE-NT:msgbus:stream"
# expected: cdc-translator group present, lag dropping toward 0

# 4. Verify translator writing canonical schema
docker exec nt-v3-postgres psql -U nt_trading_ops -d nt_trading -c \
  'SELECT count(*) FROM "order_event"'
# expected: count > 0 within 60s

# 5. Translator heartbeat
docker exec nt-v3-cdc-translator ls -la /tmp/cdc_translator_alive
# expected: mtime fresh (<120s old)
```

**24-h soak** — observation queries (run every 30 min):

```sql
-- Canonical schema population
SELECT
  (SELECT count(*) FROM "order")        AS canonical_orders,
  (SELECT count(*) FROM "position")     AS canonical_positions,
  (SELECT count(*) FROM "trade")        AS canonical_trades,
  (SELECT count(*) FROM "order_event")  AS canonical_order_events;

-- Translator lag (event-time vs now)
SELECT
  max(created_at) AS latest_canonical_event,
  now() - max(created_at) AS lag
FROM "order_event";

-- Bridge ↔ canonical convergence (positions specifically)
SELECT
  (SELECT count(*) FROM live_trades WHERE strategy_id='ns4dca_ctl_binance_nt' AND status='open') AS bridge_open,
  (SELECT count(*) FROM "position" WHERE closing_order_id IS NULL) AS canonical_open;
-- expected: tracking within ±1 row (transient mid-event delta acceptable)

-- Stablecoin verification (carryover from original runbook)
SELECT instrument_id FROM "position"
 WHERE instrument_id ~* '(USDT|USDC|BUSD|FDUSD|TUSD)$';
-- expected: 0 rows
```

**Acceptance criteria for graduation**:

- [ ] Translator lag < 60 s sustained for 24 h
- [ ] Zero `XADD` failures on the publisher side (check strategy log for `MessageBus publish failed`)
- [ ] Zero translator handler exceptions (check `nt-v3-cdc-translator` log)
- [ ] Canonical row counts match expected event volume (one `OrderFilled` event → one `"trade"` row + one `"order_event"` row)
- [ ] Bridge ↔ canonical position-count convergence within tolerance
- [ ] Stablecoin filter returns 0 rows
- [ ] No strategy log `panic` lines

### Phase 5 — Extend to remaining strategies — ✅ SHIPPED 2026-05-03 (`[3.1.14]`)

Repeated Phase 3 (YAML stanza + overlay env) for s1-vd, s1-vd-v12-bidir, at-v11-ho one at a time. Translator handles all 4 traders' streams via the single `cdc-translator` consumer group; horizontal scale not needed at current throughput (~10 events/sec aggregate, lag=0 sustained).

Two regressions surfaced + fixed during the rollout:

- `health:heartbeat` non-msgpack payload (s1-vd's `heartbeat_interval_secs: 30` AL-P2-DENG-004) — fix at NT-V3 main `450612f` (`SKIP_TOPIC_PREFIXES`)
- `CryptoPerpetual` missing from `TYPE_ROUTES` (at-v11-ho futures) — fix at NT-V3 main `30ca471`

See [`CHANGELOG.md`](../CHANGELOG.md) `[3.1.14]` for the full rollout report.

### Phase 6 — Cache backing on Redis — ❌ CANCELLED as production-readiness work

> **Status (2026-05-03)**: Removed from the production-readiness roadmap. Available as opt-in if a future need arises (e.g. boot latency becomes user-visible, or a CI farm with frequent restarts demands faster cold starts).

Original plan (recorded for reference):

- Add `nt.cache.database.type: redis` to each strategy config
- NT-core's `CacheDatabaseAdapter` (Redis variant — fully implemented in `redis/cache.rs`, unlike CachePostgresAdapter) handles cache state persistence
- Benefit: container restart no longer requires re-querying Binance for instrument list / open positions
- Strategy boot becomes ~10 s faster per cold start

**Why cancelled**: A latency optimization, not a production-readiness concern. The current cold-start is acceptable. Adding Redis as a cache dependency increases the blast radius of a Redis outage (today: only canonical-schema population stops; with cache=redis: strategies can't cold-start). Net trade — small latency win for larger failure surface — is unattractive at current scale.

**Re-evaluate**: if (a) frequent restarts become routine, OR (b) Binance instrument-list queries become rate-limited, OR (c) a planned migration requires faster cold starts. Effort: ~1 day per strategy when activated.

### Phase 7 — Bridge retirement — ❌ CANCELLED (formal)

> **Status (2026-05-03)**: Formally cancelled. Bridge stays permanently as the WS-2 truth source. See [§0.1-0.2](#0-final-state-decision-log) for full rationale.

Original plan (recorded for reference):

- Migrate dashboards from `live_trades` → `"position"`
- Migrate Telegram alerts from `order_events` → `"order_event"`
- Migrate analytics from WS-2 schema → WS-3 canonical schema
- Retire NUIBridgeActor (in-process subscriber)
- `DROP TABLE live_trades`

**Why cancelled**: 6-8 weeks of consumer-migration work that removes a working safety net. Two writers running permanently with disjoint table sets is the recommended end state — bridge handles WS-2 schema (production trading data plane), translator handles WS-3 canonical schema (observability + future-portability). See [§0.2 Why the bridge stays](#02--why-the-bridge-stays-rationale) for the full reason set: independent failure domains, different update cadences, forensic redundancy, strategy-friendly schema columns, log-truth filter ownership, and ~zero operational cost.

**This decision is final unless a concrete consumer demands canonical-only data**. If that ever happens, revisit by first running Phase 4 (consumer migration to canonical) for that consumer alone; only consider `DROP TABLE live_trades` after all four (manager UI, telegram-relay, analytics scripts, strategy mixins) have been migrated and soaked for ≥2 weeks each.

---

## 5. Translator implementation outline

### `translator.py` main loop

```python
import os, sys, signal, time, logging, pathlib
import redis
import msgspec
import psycopg2
from psycopg2.extras import RealDictCursor
from handlers import dispatch

log = logging.getLogger("cdc-translator")

REDIS = redis.Redis(
    host=os.environ["REDIS_HOST"],
    port=int(os.environ["REDIS_PORT"]),
    decode_responses=False,
    socket_keepalive=True,
    socket_timeout=10,
    health_check_interval=30,
)

PG = psycopg2.connect(
    host=os.environ["POSTGRES_HOST"],
    port=int(os.environ["POSTGRES_PORT"]),
    user=os.environ["POSTGRES_USERNAME"],
    password=os.environ["POSTGRES_PASSWORD"],
    dbname=os.environ["POSTGRES_DATABASE"],
)
PG.autocommit = False  # one tx per batch

GROUP = os.environ["CDC_CONSUMER_GROUP"]
CONSUMER = os.environ["CDC_CONSUMER_NAME"]
HEARTBEAT_PATH = pathlib.Path("/tmp/cdc_translator_alive")

decoder = msgspec.msgpack.Decoder()

def discover_streams() -> list[bytes]:
    """Find all NT-core MessageBus streams in Redis (one per running strategy)."""
    return REDIS.keys(b"nautilus_msgbus:*:msgbus:stream")

def ensure_consumer_groups(streams: list[bytes]) -> None:
    for s in streams:
        try:
            REDIS.xgroup_create(s, GROUP, id="0", mkstream=True)
        except redis.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise

def consume_loop():
    streams = discover_streams()
    if not streams:
        log.warning("[cdc] no msgbus streams found yet; will retry in 5s")
        time.sleep(5)
        return
    ensure_consumer_groups(streams)
    streams_arg = {s: ">" for s in streams}

    while True:
        try:
            entries = REDIS.xreadgroup(
                GROUP, CONSUMER, streams_arg,
                block=5000, count=100,
            )
            if not entries:
                HEARTBEAT_PATH.write_text(str(time.time()))
                # rediscover streams in case a new strategy came up
                new_streams = discover_streams()
                if set(new_streams) != set(streams):
                    streams = new_streams
                    ensure_consumer_groups(streams)
                    streams_arg = {s: ">" for s in streams}
                continue

            with PG.cursor(cursor_factory=RealDictCursor) as cur:
                ack_ids: dict[bytes, list[bytes]] = {}
                for stream, msgs in entries:
                    ack_ids.setdefault(stream, [])
                    for msg_id, fields in msgs:
                        topic = fields[b"topic"].decode()
                        payload = decoder.decode(fields[b"payload"])
                        try:
                            dispatch(topic, payload, cur)
                            ack_ids[stream].append(msg_id)
                        except Exception:
                            log.exception(
                                "[cdc] handler failed for topic=%s msg_id=%s",
                                topic, msg_id,
                            )
                            # Don't ack failed messages — they'll be redelivered
                            # to a dead-letter consumer group (Phase 5+ enhancement)
                            # or to this consumer on next loop. Halt batch on
                            # first failure to preserve ordering.
                            break
                PG.commit()

            for stream, ids in ack_ids.items():
                if ids:
                    REDIS.xack(stream, GROUP, *ids)

            HEARTBEAT_PATH.write_text(str(time.time()))
        except redis.ConnectionError:
            log.exception("[cdc] redis connection error; retrying in 5s")
            PG.rollback()
            time.sleep(5)
        except psycopg2.Error:
            log.exception("[cdc] postgres error; retrying in 5s")
            PG.rollback()
            time.sleep(5)

def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    log.info("[cdc] starting CDC translator (group=%s consumer=%s)", GROUP, CONSUMER)
    consume_loop()

if __name__ == "__main__":
    main()
```

### Handler dispatch (`handlers/__init__.py`)

```python
from . import order_events, position_events, account_events, trade_events

# Topic prefix → handler module
ROUTES = {
    "events.order.": order_events.handle,
    "events.position.": position_events.handle,
    "events.account.": account_events.handle,
    "data.trade.": trade_events.handle,
}

def dispatch(topic: str, payload: dict, cur) -> None:
    for prefix, handler in ROUTES.items():
        if topic.startswith(prefix):
            handler(topic, payload, cur)
            return
    # unknown topic → log + skip (don't fail)
```

### Example handler (`handlers/position_events.py`)

```python
def handle(topic: str, payload: dict, cur) -> None:
    """
    Maps NT-core position events to "position" + "position_event" rows.

    Payload shape (msgpack-decoded from RedisMessageBusDatabase):
      {"event_type": "PositionOpened", "trader_id": "...", "strategy_id": "...",
       "instrument_id": "...", "position_id": "...", "side": "LONG|SHORT",
       "quantity": "1.5", "avg_px_open": "1.2345", "ts_event": 1234567890,
       ...}
    """
    event_type = topic.rsplit(".", 1)[-1]  # "opened", "changed", "closed"
    if event_type == "opened":
        cur.execute(
            """
            INSERT INTO "position" (
              id, instrument_id, account_id, strategy_id,
              side, quantity, avg_px_open, ts_init, ts_opened,
              created_at
            ) VALUES (
              %(position_id)s, %(instrument_id)s, %(account_id)s, %(strategy_id)s,
              %(side)s, %(quantity)s, %(avg_px_open)s, %(ts_event)s, %(ts_event)s,
              now()
            )
            ON CONFLICT (id) DO NOTHING
            """,
            payload,
        )
    elif event_type == "changed":
        cur.execute(
            """
            UPDATE "position"
               SET quantity = %(quantity)s,
                   avg_px_open = %(avg_px_open)s,
                   ts_event = %(ts_event)s
             WHERE id = %(position_id)s
            """,
            payload,
        )
    elif event_type == "closed":
        cur.execute(
            """
            UPDATE "position"
               SET ts_closed = %(ts_event)s,
                   closing_order_id = %(closing_order_id)s,
                   realized_pnl = %(realized_pnl)s
             WHERE id = %(position_id)s
            """,
            payload,
        )
```

---

## 6. Risk register

| Risk | Severity | Mitigation |
|---|---|---|
| Redis container down | LOW (msgbus only) | Strategy `RedisMessageBusDatabase` reconnects on flap; events buffer in mpsc channel; on extended outage, NT-core falls back to in-memory MsgBus and the in-process bridge keeps WS-2 truth flowing. |
| Redis disk fills (AOF growth) | MEDIUM | `autotrim_mins: 60` caps stream length; AOF rewrite handles compaction; existing `disk-watch.sh` alert at 10 GB free. |
| Translator lag grows under load | MEDIUM | Single Python consumer; can scale by adding `translator-2` to the same consumer group; Redis stream parallelism is per-consumer. |
| Translator crashes mid-batch | LOW | `XACK` happens after PG commit; failed messages remain `pending` and are redelivered on restart. |
| Schema mapping drift between NT-core event and PG canonical schema | MEDIUM | Idempotent INSERTs (`ON CONFLICT DO NOTHING`); soak validation queries run hourly; can replay from stream offset 0 to rebuild from scratch. |
| New container increases failure surface | LOW-MEDIUM | Existing `nt-v3-health-monitor` extended to alert on Redis health and translator heartbeat staleness. |
| Bridge and translator double-write to same row | NONE | Disjoint table sets — bridge writes WS-2 (`live_trades`, `order_events` legacy), translator writes WS-3 canonical (`"order"`, `"position"`, `"trade"`). |

**Critical rollback path**: Set `nt.message_bus.database: null` in YAML, restart strategy. NT-core falls back to in-memory MessageBus, in-process bridge keeps working, translator stops receiving events. Zero data loss to live trading.

---

## 7. Schema mapping reference

The translator targets the 17 NT-core canonical tables already applied to `nt_trading` DB (idempotent `CREATE TABLE IF NOT EXISTS` from prior Phase 1 prep). Of these, the translator actively writes 6 tables; the remaining 11 are reference data (currency, instrument, etc.) populated by NT-core via the existing `add_currency`/`add_instrument` working bindings if cache=Redis is later enabled (Phase 6).

| Canonical table | Source event(s) | Translator handler |
|---|---|---|
| `"order"` | `OrderInitialized`, `OrderAccepted`, `OrderFilled`, `OrderCanceled`, `OrderExpired`, `OrderRejected`, `OrderModified` | `order_events.handle` |
| `"order_event"` | (every order event above) | `order_events.handle` |
| `"position"` | `PositionOpened`, `PositionChanged`, `PositionClosed` | `position_events.handle` |
| `"trade"` | `OrderFilled` (one trade row per fill) | `order_events.handle` (fan-out) |
| `"account"` | `AccountState` (initial) | `account_events.handle` |
| `"account_event"` | `AccountState` (per update) | `account_events.handle` |

---

## 8. Cross-references

- [`nautilus_core/PATCHES.md`](../nautilus_core/PATCHES.md) — patches 01, 03, 04 (active); 05 (OBSOLETE under Option E)
- [`docs/RECONCILIATION_ARCHITECTURE.md`](RECONCILIATION_ARCHITECTURE.md) — bridge actor design, log-truth (§13), translator role (added)
- [`docs/STORAGE_TIERING_PLAN.md`](STORAGE_TIERING_PLAN.md) — pgBackRest covers PG; Redis AOF needs separate backup policy (added)
- [`docs/sys_docs/BUILD_PROCESS.md`](BUILD_PROCESS.md) — WS-3 phase plan rewritten
- [`docs/WS3_PHASE1_RUNBOOK.md`](WS3_PHASE1_RUNBOOK.md) — historical record of the Patch 05 attempt; superseded by this document

---

## 9. Decision log

| Date | Decision | Rationale |
|---|---|---|
| 2026-05-02 | Pivot from Patch 05 (cache=postgres) to Option E (msgbus=redis + CDC translator) | Patch 05 boot smoke uncovered 26 missing methods on `CachePostgresAdapter`; upstream v1.226.0 ships byte-identical adapter; full Patch 06 surface (~500 LOC across Rust + pyo3 + Python) too large for live-trading hot path. |
| 2026-05-02 | Cache backing stays in-memory for Phase 1 | Lower-risk first step; persistence-on-Redis is a Phase 6 follow-on, not a Phase 1 dependency. |
| 2026-05-02 | Translator is one out-of-process service, not per-strategy | Single consumer group sufficient for ~10 events/sec aggregate across 4 strategies; horizontal scale is trivial if needed. |
| 2026-05-02 | Bridge stays running through all phases | Provides safety net during translator development; retirement (former Phase 6 of WS-3) becomes optional. |
| 2026-05-03 | Phase 5 (fleet rollout) SHIPPED; canonical phase numbering pinned to 1-7 | All 4 strategies on Redis MsgBus per `[3.1.14]`. The "Phase A/B/2-6" nomenclature in `HANDOVER_2026-05-03.md` is operational shorthand; `WS3_OPTION_E_PLAN.md` §4 is canonical going forward. |
| 2026-05-03 | Phase 6 (cache=redis) CANCELLED as production-readiness work | Boot-latency optimization, not a readiness concern. Adding Redis as a cache dependency increases blast radius of a Redis outage. Re-evaluate only on concrete demand (frequent restarts, Binance rate-limits, planned migration). |
| 2026-05-03 | Phase 7 (bridge retirement / `DROP TABLE live_trades`) CANCELLED — formal | Two writers permanent: bridge handles WS-2 schema (production data plane), translator handles WS-3 canonical (observability). Reasons: independent failure domains, different update cadences, forensic redundancy, strategy-friendly columns, log-truth filter ownership, ~zero operational cost. Cost-benefit of dropping bridge is 6-8 weeks of work that removes a working safety net. See §0.1-0.2. |
| 2026-05-03 | Production-hardened gate defined (10 items, §0.3) | 5 items shipped today (`[3.1.14]`); 5 remain (24h soak passive, DR drill, Redis-loss rehearsal, hot-tier-trim verification, `[3.1.16]` gate-closure entry). Target: declare hardened 2026-05-07. |
| 2026-05-04 | NT-core continuous position-check scoping is universal: scope to `external_order_claims` set if non-empty, else disable `position_check_interval_secs` entirely | Production observation during the soak revealed Path B (`_process_venue_reported_positions`) bypasses NT-core's tolerance check, producing ~85 errors/hour on cross-strategy holdings (multi-strategy single-account fleet). Considered: per-strategy YAML setting (rejected — duplicate per-strategy state), source-patching the tolerance check (rejected — NT-core fork burden), `position_check_interval_secs=null` blanket disable (rejected — auditor caught loss of safety properties for managed positions). Final: hybrid scoping in runner. Strategies with managed positions get scoped continuous checks; those without (dynamic universe, no holdings) get the loop disabled entirely. Other safety nets remain: startup reconciliation, in-flight checks, open-order polls, own-books audits. See §0.3.1 item 4 + memory `project_nt_v3_position_check_scoping.md`. |
| 2026-05-03 | KEEP/DROP triage (§0.5) — drop ~60% of HANDOVER §13.7 backlog | Items kept gate against known failure modes (silent translator drops, disk fill, untested backups, transient Binance -1021 blips). Items dropped were YAGNI / cosmetic / theoretical edge cases / consumer-migration prerequisites that won't happen because Phase 7 is cancelled. |
