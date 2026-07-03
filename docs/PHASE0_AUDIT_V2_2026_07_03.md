# Phase 0 — Discovery & Audit (v2 engagement)

**Date:** 2026-07-03 (session started 2026-07-02 ~8pm GT)
**Status:** COMPLETE — all 8 audit sections done; committed for operator review (Phase 1 blocked on review per execution protocol).
**Engagement:** "NT-V3 — System Hardening, Auto-Healing & Live-Readiness Audit (v2)" — Phase 0 read-only discovery audit, blocking, pause-for-review before Phase 1.

---

## 0. Session / repo state notes (read first on resume)

- **Session-limit event:** the first 7-agent fan-out was killed mid-flight by a usage limit (reset 10:40pm Asia/Dubai 2026-07-02). Only the docker-services inventory survived wave 0. Wave 1 (3 agents, relaunched) completed 2 of 3 before operator pause; the third (restart-resilience baseline) was still running in background at pause time — its output file: `/tmp/claude-1000/-home-neelesh/8c52603b-9c12-4b41-a277-1cfb04040c1a/tasks/a790930a5a63ff625.output`.
- **Git-state drift during audit (concurrent session):** at session start the tree was on `phase-g0-margin-safety-impl` with *uncommitted* edits to `nautilus_core/nautilus_trader/adapters/binance/{config.py,futures/execution.py}`. During the audit a concurrent session committed that work: tree is now on **`deploy/g0-orphan-close`**, clean, with:
  - `baa4f6e` feat(binance-core): G0 margin safety — account-wide ISOLATED default (**flag OFF**)
  - `4d7ce7f` docs(phase-g): mark G0 IMPLEMENTED + §8 implementation status (flag OFF)
  - `1f8e3dd` feat(live-exec): add ExecEngine.generate_position_report endpoint (publish-only)
  - Untracked: `docs/sys_docs/_forensics/2026-07-02/{g0-orphan-close-deploy,runner-recompile-trading-halt}/`
  - **G0 is NOT on main; flag defaults OFF; fleet not opted in — sibling-liquidation CROSS-margin risk still live today.**
- **Completed Phase-0 deliverable sections:** §1 (docker services), §2 (edge cases: reconciliation & restart), §3 (edge cases: safety net + futures mechanics).
- **NOT yet done (wave 2, on hold per operator):** system map (strategies / data sources / PG tables / NUI wiring / command surface), NT Core redundancy cross-check, restart-resilience baseline (agent in flight at pause), edge cases: order correctness + data & connectivity, edge cases: risk & multi-strategy + deployment & ops, synthesis, living-docs update (`NUI_INTEGRATION_MAP.md` live in sys_docs; `INTEGRATION_CHECKLIST.md` / `SESSION_STATE.md` / `OPEN_QUESTIONS.md` archived in `docs/_archive/` — to be revived), commit on dedicated branch + PR.

### Headline findings so far (capital-safety ranked)

1. **Recon success on swallowed venue errors + zombie node (UNHANDLED)** — Binance adapter swallows per-endpoint errors (incl. -1003) and returns `[]` (orders `adapters/binance/execution.py:548-550`, fills `:619-621`, positions `:670-672`); `generate_mass_status` still returns a mass status → engine reports reconciliation **success against unknown venue state**. On genuine recon failure the kernel aborts trader start (`system/kernel.py:1025-1027`) but the node keeps running as a **silent zombie** — no exit code, no alert (`live/node.py:349-366`). Confirms `feedback-nt-core-recon-swallows-venue-errors`.
2. **No gap-through-stop boot check (PARTIAL)** — nothing compares mark vs stop level at restart and market-closes already-breached positions; `-2021` is alert-only (`_binance_error_classifier.py:78-81`); B0 Phase 1 (safety-first boot arming) is **dead code** (`shared/b0_boot_phase.py:10-11`, only consumer S99/doomed).
3. **Hard floors trigger on LAST price, Binance liquidates on MARK (PARTIAL)** — `hard_floor_stop.py:85` defaults `TriggerType.LAST_PRICE` → `workingType=CONTRACT_PRICE`. One-line fix per call site in `entry_finalize.py:337-346,485-494`; adapter fully supports MARK_PRICE (`futures/enums.py:75,192-195`).
4. **Crash window = 12–20% venue floor only (PARTIAL by design)** — all tight protection (trailing/TP/custom SL) is in-process bar-close logic; a crash leaves only the catastrophic StopMarket floor until restart.
5. **Funding PnL dormant confirmed (UNHANDLED)** — `funding_adjustments` has DDL + readers, **zero writers** anywhere; per-strategy equity ignores funding entirely (`futures_risk.py:357-437`).
6. **Leverage & liquidation-price unmonitored (PARTIAL)** — only S6 pins leverage; S4/S5/S8 ride venue defaults; per-position `liquidationPrice` monitored nowhere; `margin_ratio_ok` dead.
7. **In-flight-order crash recovery depends entirely on claims coverage (PARTIAL)** — prod runs **in-memory NT cache only** (no `nt.cache` block in any prod strategy YAML); an unacked order on an instrument outside universe+PG-recent rows lands EXTERNAL, unmanaged.
8. **No flatten-before-restart runbook; recon order query hard-capped at 1000/symbol unpaginated** (`adapters/binance/execution.py:538-546`).
9. **instrument-provider has no restart policy** in docker-compose (all other services `unless-stopped`) — post-crash it stays down and the -1003 cold-start shield is lost.
10. **Float-on-finance pervasive in the NS sizing/PnL layer (PARTIAL/defect)** — step rounding in binary float (`shared/order_sizing.py:110-125`), close-PnL returns `Tuple[float,str]` (`fill_handlers.py:64,105-122`), equity/uPnL floats (`futures_risk.py:357-419`). Per mission rules this is a first-class defect.
11. **Futures depth-stream `pu` field parsed but never checked (PARTIAL)** — mid-stream order-book sequence gaps undetected until reconnect (`adapters/binance/data.py:952` area; `common/schemas/market.py:407`).
12. **`listenKeyExpired` push event only logs a warning — no recreation** (`adapters/binance/futures/execution.py:831-832`); keepalive failure also log-only (`websocket/user.py:566-567`) → silent user-stream death possible.
13. **Futures market entries/exits have no slippage cap** — MARKET IOC with no protective limit (`S8 ElliotV5HO_5m_NT.py:789-791,814-816`); slippage buffer exists only for the SPOT stop-limit floor path.
14. **DR restore never re-proven post-Re-Arm** — the one passing DR drill (2026-05-06) predates both the 2026-06-12 DB rebuild and the CDC-translator deletion; the tested restore path no longer exists (§7 item 11).
15. **User-stream re-auth failure is terminal** — after WS reconnect, a failed re-auth sets `_is_recovery_failed` and the client disconnects and gives up (`websocket/user.py:264-270`); recovery requires process restart.
16. **Telegram relay loses PG NOTIFY events during its downtime** — no backlog replay on startup; kill-switch cooldown clock is in-memory (§7 item 8).
17. **Risk-state persistence (F-002) still OFF fleet-wide** — RiskEngine HALT state and equity peaks die with the process; a crashed-while-halted strategy reboots un-halted (warn-only gate, `halt_detection_gate.py:41-73`).
18. **Zero kill-9/chaos/WS-reconnect tests** — no restart test exists for Binance WS/listenKey, relay downtime, SSE reconnect, data-updater crash-resume, or Redis loss (script exists, never run).
19. **Dead command surface + dead tables (bulk)** — modify_stop/cancel_order/reload_trade fail on every invocation (no handler registered, `client.py:3072-3087`); Telegram `/kill` can't target 4 of 5 live strategies; 10 zero-writer/zero-reader tables incl. legacy `commands` still read by the status endpoint (§6).
20. **Shelved S2/S7 overlays point at deleted sources; UI command history reads the dead `commands` table** (§5 drift).
21. **No notional cap is active today** — the fat-finger config gate only runs in live mode; the fleet runs `--demo` so the required-keys check is skipped and S5/S3 carry no `max_notional_per_order` (§8 R6).
22. **The external watchdog (`scripts/watchdog.sh`) was written but never scheduled** — no cron entry, no systemd timer; whole-stack-down goes unalerted (§8 R2).
23. **PG outage silently severs operator control while trading continues** — PgTradeWriter swallows all failures; no fail-closed "pause entries on PG unreachable" gate (§8 P9).
24. **Fleet runs mutable `:latest` images with no deployed-image↔repo drift check**; NT cache purge keys allowed but unset → unbounded closed-order cache growth (§8 P1/P13/P12).

---

## 1. Docker Compose services inventory (production baseline)

### Primary services (docker-compose.yml)

| Service | Image/Build | Entrypoint/Command | Key env | Restart | Purpose | Lines |
|---------|-------------|--------------------|---------|---------|---------|-------|
| **redis** | `redis:7-alpine@sha256:7aec...` (105) | `redis-server --appendonly yes --appendfsync everysec --maxmemory 2gb --maxmemory-policy noeviction --save ""` (112-123) | none (internal) | `unless-stopped` (107) | NT-core MessageBus stream broker; AOF persistence; 60-min auto-trim | 104–148 |
| **postgres** | build `./postgres` (155); `nt-v3-postgres:16-pgbr` (156) | `postgres -c wal_level=replica -c max_wal_senders=3` (190–214) | `POSTGRES_DB=nt_trading`, `POSTGRES_USER=nt_trading_ops`, `POSTGRES_PASSWORD_FILE`, `PGDATA` (162–165) | `unless-stopped` (158) | Authoritative trade/event/market-data store; pgBackRest + WAL-replication ready | 150–227 |
| **manager** | build `.` (240), Dockerfile `nui/manager/Dockerfile` (241); `nt-v3-manager:latest` (242) | FastAPI/Uvicorn (implicit); health `curl /api/v1/healthz` (282) | `NAUTILUS_UI_PORT=8095`, `POSTGRES_DSN_FILE`, `PG_MARKETDATA_DSN_FILE`, `TELEGRAM_TOKEN_FILE`, `TELEGRAM_CHAT_ID_FILE`, `TRADING_OPS_DSN_FILE`, `NAUTILUS_UI_UPNL_STREAM_ENABLED=true`, `NAUTILUS_UI_UPNL_SSE_HZ=1`, `REDIS_HOST=nt-v3-redis`, `REDIS_REVOKE_DB=1` (267–280) | `unless-stopped` (244) | NautilusUI V3 dashboard :8095; PG/Redis command queue + live-pnl SSE | 230–307 |
| **docker-socket-proxy** | `tecnativa/docker-socket-proxy:0.3` (316) | proxy; health wget `_ping` (345) | `CONTAINERS=1, INFO=1, EVENTS=1, POST=1, ALLOW_RESTARTS=1, ALLOW_START=1, ALLOW_STOP=1`; `EXEC=0`, volumes/images/build/swarm off (324–343) | `unless-stopped` (318) | Strict Docker API proxy — lifecycle ops only, no EXEC | 315–357 |
| **backup-socket-proxy** | `tecnativa/docker-socket-proxy:0.3` (369) | proxy; health wget `_ping` (409) | `CONTAINERS=1, EXEC=1, POST=1, EVENTS=1, PING=1`, rest OFF (377–407) | `unless-stopped` (371) | Dedicated EXEC=1 proxy on private backup-net; only backup-scheduler → `docker exec` pgBackRest | 368–421 |
| **backup-scheduler** | build `./postgres/scheduler` (435); `nt-v3-backup-scheduler:latest` (437) | `crond -f -l 8 -L /dev/stdout` (scheduler/Dockerfile:75); jobs via `scheduler-run.sh` (Dockerfile:62), flock + su-exec UID 1000 | `DOCKER_HOST=tcp://nt-v3-backup-socket-proxy:2375`, `TZ=UTC`, `DISK_WATCH_MOUNT=/opt/nt-v3` (449–456) | `unless-stopped` (439) | pgBackRest full+diff, pg_dump tiers, disk-watch, backup-freshness, logrotate | 433–510 |
| **telegram-relay** | build `./ops/telegram-relay` (518); `nt-v3-telegram-relay:latest` (520) | `python relay.py` (Dockerfile:32) | `TELEGRAM_BOT_TOKEN_FILE`, `TELEGRAM_CHAT_ID_FILE`, `TRADING_OPS_DSN_FILE`, `POSTGRES_DSN_FILE`, `PG_MARKETDATA_DSN_FILE`, `DOCKER_HOST=tcp://docker-socket-proxy:2375`, `TELEGRAM_CHAT_ID_WRITE_PATH` (536–551) | `unless-stopped` (522) | PG NOTIFY `nautilus_events` → Telegram; kill-switch daemon; bot commands | 516–566 |
| **instrument-provider** | build `./ops/instrument_provider` (591); `nt-v3-instrument-provider:latest` (593) | `python server.py` (Dockerfile:39); mTLS health `python /app/healthcheck.py` (629) | `REFRESH_INTERVAL_S=3600`, `BINANCE_API_BASE=https://fapi.binance.com`, `BINANCE_SPOT_API_BASE`, `HTTP_TIMEOUT_S=10`, `SIDECAR_SSL_*`, health URL :8765 (599–610) | **NONE — no restart policy (finding #9)** | mTLS sidecar: 1× shared exchangeInfo refresh replaces N× cold-start calls; -1003 shield | 589–641 |
| **health-monitor** | build `./ops/health-monitor` (649); `nt-v3-health-monitor:latest` (651) | `python health_monitor.py` (Dockerfile:20) | `CHECK_INTERVAL_SECS=30`, `DOCKER_HOST=tcp://docker-socket-proxy:2375`, `POSTGRES_DSN_FILE`, `HEALTH_MONITOR_CONTAINERS=nt-v3-postgres,nt-v3-manager,nt-v3-binance-data-updater,nt-v3-docker-socket-proxy,nt-v3-redis,nt-v3-backup-scheduler`, `REDIS_MEM_WARN_BYTES=1.5GiB`, `REDIS_MEM_CRIT_BYTES=1.8GiB` (668–694) | `unless-stopped` (653) | Crash monitor for platform + auto-discovered strategy containers; PG staleness + Redis memory; Telegram alerts | 647–713 |
| **binance-data-updater** | build `./ops/binance-data-updater` (718); `nt-v3-binance-data-updater:latest` (720) | `bash /app/scripts/binance_data_refresh_loop.sh` (Dockerfile:37): 1h/5m candles hourly, funding every 8h, health stamp `/tmp/data_updater_health` | `PG_MARKETDATA_DSN_FILE` (735); optional `cmc_api_key`, `cg_api_key` | `unless-stopped` (722) | Keeps PG candles + funding fresh (UTC schedule, Binance REST); mcap data | 716–752 |

### Overlays
- **prod (docker-compose.prod.yml):** swaps builds for GHCR pulls — manager (31–33), binance-data-updater (35–37), health-monitor (39–41), postgres (43–45). Requires `GHCR_OWNER` (error if unset), `NT_V3_VERSION` (default `stable`); optional `NT_V3_RUNNER_IMAGE`.
- **dev (docker-compose.dev.yml):** manager only, SQLite (`NAUTILUS_UI_DB=/data/nautilus_ui.sqlite`), hot-reload bind-mount `./nui/manager:/app/manager-src:ro` (36), LOG_LEVEL=DEBUG, no restart policy (26–60).

### depends_on (health-conditioned)
manager ← postgres(250)+redis(252) · backup-scheduler ← postgres(445)+backup-socket-proxy(447) · telegram-relay ← postgres(527)+docker-socket-proxy(529) · health-monitor ← postgres(658)+manager(660)+docker-socket-proxy(662) · binance-data-updater ← postgres(727).

### Networks
| Network | Type | Services | Purpose |
|---|---|---|---|
| nautilus-net (31) | bridge | redis, postgres, manager, docker-socket-proxy, telegram-relay, health-monitor, binance-data-updater, instrument-provider | main internal trust zone |
| strategy-net (34) | **external** (operator-provisioned) | manager only (247) | strategy ↔ manager IPC |
| backup-net (43–46) | bridge, internal:true | backup-socket-proxy, backup-scheduler | compartmentalizes EXEC=1 trust |

### Notes / UNKNOWNs (§1)
1. `strategy-net` must pre-exist (`docker network create strategy-net`).
2. **instrument-provider: no restart policy** — intentional? (finding #9).
3. Manager entrypoint implicit in `nui/manager/Dockerfile` — confirm beyond line 50.
4. Cron jobs: `postgres/scheduler/crontab` (mounted 461) → `scripts/` (463): pg-backup.sh, cold-archive.sh, disk-watch.sh, hot-tier-trim.sh.
5. `postgres/init/` (176, ro) applied via `/docker-entrypoint-initdb.d` lexicographic order.
6. 9 secrets (49–86) as `/run/secrets/` files.
7. Manager build ARGs (`NTV3_BUILD_*`) not passed at compose build time.

---

## 2. Edge-case matrix — Reconciliation & restart (NT-Core)

**Prod config baseline** (all 5 live strategies; verified S8/S5/S3): `reconciliation: true`, `reconciliation_lookback_mins: 0`, `open_check_interval_secs: 5.0`, `position_check_interval_secs: 30.0`, `own_books_audit_interval_secs: 30`, `position_check_lookback_mins: 14400`, `filter_position_reports: true` — e.g. `Nautilus_Strategies/strategies/S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml:22-28`. **No `nt.cache:` block in any prod YAML → NT cache is in-memory only** (persistence wired only via `nt.cache.database.type: postgres`, `strategies/run.py:1953-1955`).

| # | Item | Verdict | Evidence (file:line) | Fix recommendation |
|---|------|---------|----------------------|--------------------|
| 1 | Duplicate orders on restart w/ persistent cache | HANDLED | No persistent NT cache in prod; core dedup: exact-match cached-order skip + closed `RECONCILIATION`-tagged synthetic orders skipped, `nautilus_core/nautilus_trader/live/execution_engine.py:2229-2270` (tag skip 2240-2251); random `ClientOrderId(UUID4)` only when venue report lacks clientOrderId, `:3200-3202`; Binance reports carry it, `adapters/binance/common/schemas/account.py:218` | Monitor logs for UUID-named orders (empty clientOrderId, e.g. liquidations, triggers the 3202 fallback) |
| 2 | Deterministic client_order_id reuse on reattach | HANDLED | `_resolve_client_order_id`: report id → cache lookup by venue_order_id → existing-external scan → UUID last resort, `execution_engine.py:3176-3207`; claimed orders keep original IDs `:3632-3636`; new-session IDs timestamped `O-<datetime>-...-<count>`, `common/generators.pyx:144-151` (clock tag :43-52) | Fine; enable NT cache persistence if cross-crash determinism needed |
| 3 | external_order_claims per strategy; EXTERNAL/RECONCILIATION never strategy-managed | HANDLED | Claims from YAML universe + PG `live_trades` ownership, `run.py:578-780`; cross-strategy conflicts fail closed `:728-780`; injected via `nt.capabilities` `:957-966` (declared in all prod YAMLs, e.g. S8 `strategy_config.yaml:15-18`); engine claims `execution_engine.py:3599-3621`, unclaimed → `StrategyId("EXTERNAL")` + VENUE/RECONCILIATION tags 3603-3612; strategies scope `strategy_id=self.id` (`AdaptiveTrendV11_NT.py:3362-3365`, `Newstrategy4dcaCTL_NT.py:1313-1317`); bridge filters external (`nui_bridge_actor.py:1329-1335`) | Optionally set `filter_unclaimed_external_orders` explicitly (NT default False, `live/config.py:202`) |
| 4 | Mid-session out-of-band sync | HANDLED (one gap) | Continuous loop: inflight 2s / open 5s / position 30s, `execution_engine.py:657-784` (orders :1396, positions :886); own-books audit 30s `:411-414`; bridge independent 60s venue-truth cycle `nui_bridge_actor.py:868-901`. **Gap:** `position_check_interval_secs` forced `None` when claim list empty (dynamic-universe cold boot), `run.py:505-509` — stays off until next restart | Re-arm position-check loop on first fill for dynamic-universe strategies |
| 5 | Lookback width; flatten-before-restart fallback | PARTIAL | `reconciliation_lookback_mins: 0` → `None` = max venue lookback, `execution_engine.py:1888-1890`, `live/config.py:88-90`; Binance queries ALL orders/symbol, **hard `limit=1_000`, no pagination**, `adapters/binance/execution.py:538-546`; flatten-before-restart NOT documented (zero hits in `docs/OPS_RUNBOOK_v2.md`) | Paginate past 1000-order cap (or alert when hit); add runbook section |
| 6 | startup_delay_secs ≥ 10s in prod | HANDLED | Key not in runner allowlist (`run.py:185-202`) → cannot be lowered; NT default 10.0 `live/config.py:221`; applied `execution_engine.py:706-713` | None |
| 7 | Duplicate-fill race (WS vs poll) at startup | HANDLED | trade_id dedup via `order.trade_ids` + event scan + inferred-fill predate skip, `execution_engine.py:3459-3542`; continuous checks only after startup recon + 10s `:697-713`; thresholds 5000ms ≫ RTT (`live/config.py:207,213,219`). Note: `reconciliation_active` flag is **write-only/dead** (`live/execution_client.py:136,451,500`) | Don't rely on `reconciliation_active` in future bridge logic |
| 8 | Recon failure BLOCKS startup | **UNHANDLED** | Adapter swallows `BinanceError` per endpoint → `[]`: orders `adapters/binance/execution.py:548-550`, fills :619-621, positions :670-672; `generate_mass_status` still returns mass status (`live/execution_client.py:489-505`); engine marks False only on exception/None (`execution_engine.py:1897-1909`) → **recon True on swallowed venue errors**. Genuine failure: kernel aborts trader start (`system/kernel.py:1025-1027`, log-only :1337-1341) but node runs on as zombie (`live/node.py:349-366`); bridge native-recon trigger returns True on cooldown unverified (`nui_bridge_actor.py:2649-2656`) | Propagate report-generation failures (raise or `mass_status.partial`) → engine False; on recon False exit non-zero (supervisor restart + alert) |
| 9 | In-flight order (no ack) crash recovery | PARTIAL | In-session: `QueryOrder` probes after 5s, 5 retries, resolve SUBMITTED→REJECTED / PENDING→CANCELED, `execution_engine.py:788-884`. Across crash: in-memory cache → recovery only as venue external order via claims (`:3599-3621`); instrument outside universe+PG rows → EXTERNAL, unmanaged | Enable NT persistent cache, or extend claim derivation with venue open orders at boot |
| 10 | Partial-fill reconciliation across restart | HANDLED | Order rebuilt from status report, fills replayed per-trade with dedup `execution_engine.py:3166-3168`; filled_qty > cached → inferred fill `:3261-3292`; < cached → forensic error + recon failure `:3237-3259`; truncated windows via `adjust_fills_for_partial_window` (`:56,2171`; `live/reconciliation.py`) | Keep lookback 0 (full history) |

**UNKNOWNs (§2):** `_get_datetime_tag` resolution (`generators.pyx:43-52`) vs restart-collision — low risk, unverified · zombie-node detection by any external monitor (ops/ not verified) · frequency of empty clientOrderId (liquidation/ADL) triggering UUID fallback · G0 branch adapter edits vs item-8 evidence — re-check post-merge.

---

## 3. Edge-case matrix — Safety net + Futures mechanics

| # | Item | Verdict | Evidence (file:line) | Fix rec |
|---|------|---------|----------------------|---------|
| S1 | Gap-through-stop at restart → close at market | **PARTIAL** | Venue-resting hard floor (GTC) fires while down: `NS/strategies/shared/hard_floor_stop.py:4-6,165`. NO boot-time "price beyond stop → market-close" check; `-2021` alert-only `_binance_error_classifier.py:78-81`; trailing exits resume only at next bar close (`S8/.../ElliotV5HO_5m_NT.py:503-508`); **B0 Phase 1 is dead code** `shared/b0_boot_phase.py:10-11` | Boot (and on `-2021`): compare mark vs stop per recovered position; reduce-side MARKET when breached — B0 Phase 1 is the designed home |
| S2 | Exchange-resting vs system-managed stops | **PARTIAL (by design)** | One exchange-resting catastrophic StopMarket floor per position (12% S4/S5/S8/S11, 20% S6): `hard_floor_stop.py:159-168`, wired on entry fill `entry_finalize.py:335-346,483-494` + `fill_handlers.py:52-53`. All tight protection in-process bar-close (`S8:491-539`, `S5/core/signals.py:83-96`) → crash leaves only the 12–20% floor | Document per-strategy crash-window exposure, or mirror tight stop as venue STOP_MARKET updated on trail moves |
| S3 | Trailing/TP/partial-close state across restart | **PARTIAL** | Trailing peak in-memory, re-seeds from post-restart close (stop loosens): `S8:343,491-494`. Equity-HWM/halt persistence exists but default-OFF: `shared/risk_state.py:46`, `S4/core/config.py:111`; no live strategy uses `StatePersistenceMixin`. Partial-entry qty IS persisted (PG `live_trades` via `entry_finalize.py` record_open); floor survives restart but tracking dict empty post-restart (`hard_floor_stop.py:236-239`; cache-enumeration cancel covers force_exit only `:246-338`) | Flip `risk_state_persistence_enabled` fleet-wide (F-002) + persist trailing peak (PG or on_save), restore on boot |
| S4 | Stops verified BEFORE other restart activity | **PARTIAL** | Only B0 Phase 0 (PG-health loud-fail) live: `NS/strategies/run.py:2388-2392`; Phase 1 not wired (`b0_boot_phase.py:10-11`, only S99/doomed). Mitigations: floors venue-resting GTC; NT recon precedes strategy trading; I-1b never-drop safety lane in vendored core `nautilus_core/nautilus_trader/risk/config.py:31-57`, `risk/engine.pyx:162-184`. **No boot step verifies each open position HAS a resting stop** | Ship B0 Phase 1-3; minimum: boot sweep "every open position has a live floor, else submit" before enabling entries |
| S5 | Managed-GTD vs venue-GTD | **HANDLED (moot)** | `use_gtd: True` (venue-native): `adapters/binance/config.py:161,211`; GTD→GTC downgrade when disabled `adapters/binance/execution.py:692-701`; zero GTD/expire_time usage in fleet; floors GTC (`hard_floor_stop.py:154,165`) | None; decide managed-vs-venue explicitly if GTD ever introduced |
| F1 | Liquidation detection + recon | **HANDLED (adapter) / PARTIAL (attribution)** | `autoclose-` client-order-id + `x=CALCULATED` → OrderStatusReport + synthesized FillReport (taker-fee fallback, hedge positionSide-aware): `adapters/binance/futures/schemas/user.py:283-402`; `LIQUIDATION` type mapped, excluded outbound `futures/enums.py:148-155`. Downstream: no strategy_id → EXTERNAL; PG row closed by bridge recon `cache_says_closed`/orphan pass `shared/nui_bridge_actor.py:3558-3620` | Add explicit LIQUIDATION event type in PG/Telegram (now WARN log + generic close) |
| F2 | ADL detection | **HANDLED (adapter) / PARTIAL (attribution)** | `adl_autoclose` prefix + `NEW_ADL` status same path: `futures/schemas/user.py:285,298-303,337-341`; `NEW_ADL→FILLED` `common/enums.py:245,539` | Surface ADL distinctly to operator |
| F3 | Reduce-only/closePosition on stops & TPs | **PARTIAL** | Strategies set `reduce_only=True` (`hard_floor_stop.py:166`, `entry_finalize.py:203`) but exec client strips it: `use_reduce_only=False` fleet-wide (HEDGE mode; `run.py:1506-1511,1554-1556`; `_determine_reduce_only`→False `adapters/binance/execution.py:720-721`). Flip-safety = hedge positionSide from position_id (`execution.py:729-758`, `use_position_ids=True` `config.py:218`; `oms_type: HEDGING` YAMLs) + NT RiskEngine reduce-only deny (`risk/engine.pyx:~430`; ref `_binance_error_classifier.py:107-113`). `closePosition=true` never used (schema only: `http/account.py:183,236`) | Correct for hedge mode (venue rejects reduceOnly there — `execution.py:251-254`); document flip-safety=positionSide; consider `closePosition=true` for floors vs qty drift |
| F4 | "No position to reduce" on reattach | **PARTIAL** | `-2022/-2024` → `REDUCE_ONLY_REJECTED` `_binance_error_classifier.py:32-46`. S4 handles properly (flat→silent cleanup; open→alert): `S4/RalliV1_NT.py:830-851,1090-1174`. Others → generic `handle_rejection` (alert only) `shared/fill_handlers.py:459-522`; no boot sweep cancels stale resting stops for now-flat positions (durable orphan-close fix deferred per Phase I) | Promote S4's `_handle_hard_floor_rejection` into shared; boot-time stale-protective-order sweep |
| F5 | Position mode consistency | **HANDLED** | Venue hedge-mode queried at connect + asserted vs config (hard connect failure): `adapters/binance/futures/execution.py:244-255`; positionSide per order from position_id `execution.py:729-758`; fleet `oms_type: HEDGING` + `use_position_ids=True` | Keep connect assertion — it is the gate |
| F6 | Margin mode consistency | **PARTIAL — verified** | Fleet on venue-default shared CROSS: only S6 sets ISOLATED per-symbol (`S6/AdaptiveTrendV11_NT.py:153,2630-2642` via `shared/futures_risk.py:177-236`); S4/S5/S8 never; `margin_ratio_ok` DEAD (zero call sites beyond `futures_risk.py:490`). **G0 now IMPLEMENTED+COMMITTED on `deploy/g0-orphan-close` (`baa4f6e`): `futures_default_margin_type` (`adapters/binance/config.py:190-193,227`) + guarded connect enforcement + first-touch switch (`futures/execution.py:175-184,259-349`) — flag OFF, not on main, fleet not opted in → sibling-liquidation risk live today** | Merge G0 to main; set `futures_default_margin_type=ISOLATED` per node; recompile wheel; operator-gated G0-C migration for positioned symbols (`docs/dev_plan/10d_PHASE_G0_MARGIN_SAFETY.md`, PR #106) |
| F7 | Leverage + liq-price monitoring + margin buffer | **PARTIAL** | Adapter syncs venue leverage at connect `futures/execution.py:230-242`. Only S6 pins leverage (`:2630-2642,3632-3638`); S4/S5/S8 never set it; sizing ignores leverage (`shared/order_sizing.py` zero hits) → venue default silently governs liq distance. `liquidationPrice` (`futures/schemas/account.py:152`) monitored NOWHERE. Account-level margin alerts exist: `ops/telegram-relay/margin_poller.py:10-17` (70/85% via `nui/sdk/client.py:337-375`). Pre-submit `margin_ratio_ok` dead (F6) | Pin leverage at connect per traded symbol (extend G0 pattern); poll positionRisk.liquidationPrice vs mark w/ per-position buffer alert; resurrect margin gate in entry path |
| F8 | Mark vs last price | **PARTIAL** | Floors trigger LAST: `hard_floor_stop.py:85` (`TriggerType.LAST_PRICE` default), not overridden in `entry_finalize.py:337-346,485-494` → `workingType=CONTRACT_PRICE`, while **Binance liquidates on MARK**. Adapter supports MARK_PRICE: `futures/enums.py:75,192-195`, validated `adapters/binance/execution.py:901-915`. uPnL/equity uses mark correctly `futures_risk.py:378-381,399` | Pass `trigger_type=TriggerType.MARK_PRICE` for futures floors in entry_finalize (one line each) |
| F9 | Funding-rate accounting in PnL | **UNHANDLED (dormant confirmed)** | `funding_adjustments` DDL (`postgres/init/18_funding_adjustments.sql:7`) + readers (`nui/manager/routers/risk.py:172-202`; bridge funding-adjusted Sharpe `nui_bridge_actor.py:1926-1927,6145-6168`) but **zero writers** repo-wide; equity ignores funding `futures_risk.py:357-437` | Poll `/fapi/v1/income?incomeType=FUNDING_FEE` per owned symbol into `funding_adjustments`; fold into `get_strategy_equity` / close PnL |

**UNKNOWNs (§3):** live venue leverage per symbol (runtime state, F7) · liquidation/ADL round-trip lacks runtime artifact (needs demo repro per anti-drift rule) · deployed-image flag state for I-1b safety lane vs S4/S8 YAML `max_order_submit_rate: 30/s` stopgap comments · G0 was committed mid-audit (prompt said uncommitted); verdicts reflect `deploy/g0-orphan-close` head; **main still has no G0**.

---

## 4. Edge-case matrix — Order correctness + Data & connectivity

(branch `deploy/g0-orphan-close` @ baa4f6e)

| # | Item | Verdict | Evidence (file:line) | Fix rec |
|---|------|---------|----------------------|---------|
| O1 | LOT_SIZE/PRICE_FILTER/MIN_NOTIONAL + step rounding w/ correct direction | PARTIAL | `Nautilus_Strategies/strategies/shared/order_sizing.py:110-125` (floor-to-`size_increment`, `min_quantity`, `min_notional` gates → `make_qty`); filters parsed at `nautilus_core/nautilus_trader/adapters/binance/futures/providers.py:373-399`. Defect: all in binary float (`math.floor(qty_raw/step)*step`, `_to_float` :46-63) — ulp risk at step boundaries; notional check silently skipped when `price=None` (:118); `make_price` (`hard_floor_stop.py:127`) has no buy-floor/sell-ceil direction control | Rewrite `quantize_qty_to_step` on `Decimal(str(...)).quantize(step, ROUND_DOWN)`; make `price` mandatory; direction-aware tick rounding |
| O2 | Price bands rejected pre-submit | PARTIAL | `max_price`/`min_price` parsed into instrument (`futures/providers.py:398-399,437-438`) but RiskEngine `_check_price` validates only precision+positivity (`risk/engine.pyx:1048-1060`) — no band/PERCENT_PRICE check; `-4131`/`-1013` reactive only via `handle_rejection` (`shared/fill_handlers.py:459`); `-4131` absent from classifier maps (`_binance_error_classifier.py:57-90`) | Pre-check `min_price<=p<=max_price` + percent band in sizing helper; map `-4131` |
| O3 | Max open-order limit per symbol | PARTIAL | No local MAX_NUM_ORDERS tracking (filter not parsed, `futures/providers.py:373-391`); reactive: `-2025`/`-1111` → tier-1 `MAX_OPEN_ORDERS` (`_binance_error_classifier.py:51-52`); local submit-rate throttle exists (`risk/engine.pyx:1096-1099`) | Pre-submit guard vs exchangeInfo MAX_NUM_ORDERS |
| O4 | Every rejection/expiry/cancel path handled | HANDLED | Transient codes retried w/ backoff: `BINANCE_RETRY_ERRORS` (`common/constants.py:34-42`) via `RetryManagerPool` (`adapters/binance/execution.py:277-286`), exhaustion → `generate_order_rejected` (:858-862); strategy layer: `handle_rejection` (`fill_handlers.py:459`), `handle_cancel_or_expire` (:525), entry-state cleanup (:288-344), `_on_entry_rejected` hook (:369-414); fail-closed classifier tiers; cancel/modify rejects forwarded (`shared/services/forwarders.py`) | Add `-4131` mapping (O2) |
| O5 | Idempotent client order IDs | HANDLED | COID → `newClientOrderId` venue-side dedup (`adapters/binance/execution.py:993,1020,1076`); deterministic generator (`common/generators.pyx:63`); retries reuse same COID (:838-848); structured-CID strategies reseed counters post-restart (`shared/seq_recovery.py:1-16`) | None |
| O6 | Slippage & market-vs-limit policy | PARTIAL | Entries+exits MARKET IOC, no slippage cap (`S8 ElliotV5HO_5m_NT.py:789-791,814-816`); slippage buffer only for SPOT stop-limit floor (`hard_floor_stop.py:87-145`, 0.5%) | Marketable LIMIT IOC at `price*(1±max_slip)` or Binance `priceMatch` |
| O7 | recvWindow/timestamp rejection + float-on-finance | PARTIAL | recvWindow explicit per-request (`execution.py:994,1021`, default `config.py:221`); NS signer 10 000 ms post-incident (`shared/signing.py:52-57`); −1021/−5028 retried (`constants.py:39,41`) + `CLOCK_DRIFT` classify + NTP operator hint (`ops/telegram-relay/formatter.py:885`). **Float-on-finance pervasive**: sizing (`order_sizing.py:110-122`), close-PnL `Tuple[float,str]` (`fill_handlers.py:64,105-122`), equity/uPnL (`futures_risk.py:357-419`), entry_price `float(bar.close)` (`ElliotV5HO_5m_NT.py:800`) | Migrate money/qty math to `Decimal`/NT `Money`/`Quantity` (sizing + PnL first) |
| D1 | WS disconnect/reconnect (market data) | HANDLED | `post_reconnection` → resubscribe all (`adapters/binance/websocket/client.py:236,267-283`); data client `_reconnect` rebuilds books snapshot-then-deltas (`data.py:273-278,414-441`) | None |
| D2 | Sequence-gap detection | PARTIAL | Only initial-sync guard (deltas ≤ snapshot seq skipped, `data.py:434`); futures `pu` parsed (`common/schemas/market.py:407`) but **never checked** — mid-stream depth gaps undetected until reconnect | Enforce `pu == last_u` in `_handle_book_diff_update` (`data.py:952`); on mismatch re-snapshot |
| D3 | Out-of-order / duplicate messages | PARTIAL | Duplicate fills rejected by order FSM (`execution/engine.pyx:1298-1302`; `model/orders/base.pyx:1113`) + closed-position dup trade-id guard (engine.pyx:1653-1656); market-data side has no dedup/monotonicity beyond snapshot-rebuild skip | Monotonic update-id drop (same `pu`/`u` fix as D2) |
| D4 | listenKey expiry & recreation | PARTIAL | 30-min keepalive loop (`websocket/user.py:93,553-569`, started :457,482); stream reconnect mints NEW listenKey (:515-517). Gaps: `listenKeyExpired` push → warning only, no recreation (`futures/execution.py:831-832`, mapped :165); keepalive failure log-only (:566-567) → silent user-stream death while TCP up. Phase G 1-listenKey/account co-host is design-only | On `listenKeyExpired`/keepalive failure: force disconnect → `_resubscribe()` (new key) |
| D5 | Half-open heartbeat/ping | HANDLED | `WebSocketConfig(heartbeat=60)` market (`websocket/client.py:228`) + user stream (`user.py:497`); server-ping auto-reply (`client.py:235,250`) | None |
| D6 | Rate-limit/weight, backoff, 429→418 | PARTIAL | Proactive client quotas (`factories.py:130-146`: 2400/min futures + keyed order quotas); −1003 retried w/ exp backoff (`constants.py:36`; `data.py:225-233`; pool `execution.py:277-286`); sidecar caps /exchangeInfo (`ops/instrument_provider/server.py:41,121-131`; `NS shared/sidecar_instrument_provider.py:1-37`); rate-aware restart gates on `X-MBX-USED-WEIGHT-1M` ≤1000 (`scripts/fleet-restart.sh:22-25,41`) + boot throttle (:13-15). Gaps: adapter never reads used-weight headers at runtime; no 418/ban-state or `Retry-After` handling (`http/error.py:33-48`) | Parse used-weight + `Retry-After` in `BinanceHttpClient.send_request`; hard-pause on 418 |
| D7 | exchangeInfo drift re-pull | HANDLED | Periodic instrument reload ON, 60 min (`adapters/binance/config.py:123`; task `data.py:239-253` → `initialize(reload=True)`); filters/bands re-parsed each pass (`futures/providers.py:373-399`); sidecar cache refreshes hourly (`server.py:41,121`) | Verify reload flows through sidecar-patched provider in prod logs |
| D8 | Delisting / halt / maintenance | PARTIAL | d88a20d adds `TRADING_HALT` enum so parse/`_connect` no longer freezes (`futures/enums.py:61-67`); but halted symbols still loaded as tradable — only `PENDING_TRADING` skipped (`futures/providers.py:349-354`); venue rejects reactive: −1121/−4141 → `SYMBOL_DELISTED` (`_binance_error_classifier.py:76-77`); NS `halt_detection_gate.py:1-32` gates on NT HALTED state, not venue symbol status | Gate new submits on contract status == TRADING |
| D9 | Act only on CLOSED bars | HANDLED | Adapter drops unclosed klines (`data.py:993-994` `if not msg.data.k.x: return`); external aggregation enforced (`data.py:457-460`); strategies subscribe `-EXTERNAL` bars (`ElliotV5HO_5m_NT.py:409,420`) | None |
| D10 | Clock/NTP drift; UTC everywhere | PARTIAL | Trade-path timestamps tz-aware UTC (`shared/daily_kill.py:32-40`; `nui_bridge_actor.py:885-888`); NT ns-epoch clocks; drift reactive only (−1021 retry, `CLOCK_DRIFT` classify, `timedatectl` hint `formatter.py:885`); no proactive serverTime-offset probe or NTP healthcheck in ops/runner | Boot + periodic `/fapi/v1/time` offset check (alert >1s) or chrony healthcheck |

**UNKNOWNs (§4):** Rust WS reconnect backoff params (`nautilus_core/crates/network`) unaudited · whether any strategy YAML sets `max_notional_per_order` (engine supports, `risk/engine.pyx:691-695`) · runtime confirmation that periodic reload routes through sidecar-patched provider · exec-client instrument staleness (loads at `_connect` only; shared-Cache refresh not traced end-to-end).

---

## 5. System map (strategies, data sources, PG tables, NUI wiring, command surface)

NS = `/home/neelesh/Nautilus_Strategies`. Live-DB facts via read-only SELECTs against running `nt-v3-postgres` (db `nt_trading`, role `nt_trading_ops`).

### 5.1 Strategies

Container generation: ONE shared image `nt-v3-nautilus-runner` for ALL strategies (`runner/Dockerfile:1-9`; build modes local/release-wheel :30). `scripts/start.sh:56-77` composes `docker-compose.yml` + every `strategies.d/*.yml` overlay (glob in `scripts/lib/_overlay_args.sh`). Each overlay runs `python /app/strategies/run.py --demo --config <yaml>` with NS bind-mounted read-only and `nui/sdk` at `/app/sdk`. `runner/wait_fleet_slot.py` for startup slotting.

**Deployed (6 containers confirmed running via docker ps):**

| Slot | strategy_id | Overlay (strategies.d/) | Source (NS/strategies/) | Config |
|---|---|---|---|---|
| S6 | `at_v11_ho_binance_nt` | at-v11-ho.yml:8 | `S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py` | `at_v11_ho_nt_config.yaml` |
| S11 | `ns4dca_ctl_binance_nt` | ns4dca-ctl.yml:9 | `S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py` | `ns4dca_ctl_nt_config.yaml` |
| S3 | `s3_machete_v8b_binance_nt` | s3-machete-v8b.yml:8 | `S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py` | `strategy_config.yaml` |
| S4 | `s4_ralli_v1_binance_nt` | s4-ralli-v1.yml:8 | `S4/S4_RalliV1_Binance/RalliV1_NT.py` | `strategy_config.yaml` |
| S5 | `s5_elliotv5ho_30m_binance_nt` | s5-elliot-v5ho-30m.yml:8 | `S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py` | `strategy_config.yaml` |
| S8 | `s8_elliotv5ho_5m_binance_nt` | s8-elliotv5ho-5m.yml:9 | `S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py` | `strategy_config.yaml` |

**Deployable-not-deployed:** S1-VD V1C (`.yml.disabled`, source present) · S1-VD-V12 bidir (`.yml.shelved`, source present) · **S2 ZVWAP + S7 VisionDonChand (`.yml.shelved`) — source .py DELETED from working tree, lives only in `NS/retired/strategies/` (BP-004 `eba5a91`); "rename back to .yml" re-enable instruction in overlay banners would FAIL** · S99 doomed + demo templates (no overlays). Retired counts: NT-V3/retired = legacy parity gates; NS/retired/strategies = 11; NS/strategies/archived = 1.

### 5.2 Data sources

- **Binance adapter URLs** (`nautilus_core/nautilus_trader/adapters/binance/common/urls.py`): live REST `api./fapi./dapi.binance.{tld}` (:51-57); **DEMO env (fleet runs `--demo`) → futures demo = testnet URLs** `https://testnet.binancefuture.com` (:43), WS `wss://testnet.binancefuture.com/ws-fapi/v1` (:92), streams `wss://stream.binancefuture.com` (:135).
- **ops/binance-data-updater**: `/fapi/v1/klines|fundingRate|exchangeInfo`, `/api/v3/klines|exchangeInfo` (`scripts/binance_fetcher.py:58-62`); CoinGecko + CMC mcap (`fetch_daily_mcap_cg.py:58`); PG writes candles/candles_5m/funding_rates/market_caps/instruments (`pg_sync.py:159/189/228/264/289`); hourly loop redesigned to kill 00:25 staleness window (`binance_data_refresh_loop.sh:11-16`); strategies warm up from PG via `NS/strategies/pg_marketdata.py:4-26` → `sdk.pg_marketdata`.
- **instrument-provider sidecar**: cached exchangeInfo, mTLS client (`ops/instrument_provider/client.py:15-22`), endpoints /health /instruments /metrics (`server.py:148/171/225`).
- **Redis**: NT MessageBus publishes domain events to streams (`NS run.py:230-238,1016-1027`) — **CDC translator DELETED (Plan 14 S6) → streams UN-CONSUMED, autotrimmed ~60min; disabling publish is a deferred follow-up** (`docker-compose.yml:90-101`). Manager JTI revocation on Redis DB 1 (`nui/manager/manager.py:172`); health-monitor memory checks; telegram-relay uses PG LISTEN, no Redis (`pg_subscriber.py:4-20`).

### 5.3 PG tables (live-verified: exactly 38 in `public`; NO nautilus.* schema, zero engine-owned tables)

| Table | Purpose | Created at |
|---|---|---|
| schema_migrations | init-file ledger | `00_cluster_config.sql:29` + `00a:27` |
| alembic_version | alembic baseline stamp | `02c:18` |
| commands | **legacy** command channel (vestigial vs nui_commands) | `01_schema.sql:6` / `11:118` |
| order_attempts | per-order submit attempts | `01:27` / `11:47` |
| position_snapshots | periodic position snapshots | `01:56` / `11:95` |
| fills | fill records | `01:85` / `11:153` |
| audit_log | **legacy** audit (vestigial vs nui_audit_log) | `01:116` / `11:135` |
| ab_test_results | ML A/B (dead candidate) | `01:147` / `06:24` / `11:174` |
| live_trades | canonical trade ledger (+NUI cols `13_nui_consolidation.sql`) | `11_trading_ops_schema.sql:12` |
| strategy_state | per-strategy KV | `11:109` |
| candles / candles_5m | 1h/5m OHLCV | `10:14` / `10:32` |
| funding_rates | funding history | `10:49` |
| market_caps | daily mcaps | `10:61` |
| instruments | ours: symbol+listing_date (≠ engine `instrument`) | `10:71` |
| dba_migration_log | SQLite→PG checkpoints | `12:7` |
| risk_state | replaces Redis risk:{sid} (peak/halted) | `14_event_system.sql:23` + `shared/risk_state.py:30` |
| order_events | ours: order event stream incl. I-4 safety tags | `17:8` |
| funding_adjustments | per-position funding (dormant) | `18:7` |
| quote_snapshots | latest quote upsert | `20:9` |
| portfolio_stats | per-strategy stats (F-001) | `20:25` |
| order_book_snapshots | book snapshots (drop candidate) | `21:19` |
| queue_fill_alerts | queue-fill alerting | `21:75` |
| reconciliation_log | recon cycle results | `22:10` |
| strategies | strategy registry | `27_manager_tables.sql:20` |
| equity_snapshots | equity series (90d) | `27:38` |
| metadata | KV incl. config_* + kill-switch state | `27:51` |
| nui_commands | **canonical durable command bus** (+`48/49/50` lifecycle/targets/lowercase) | `27:60` |
| pair_locks | pair locks | `27:77` |
| notification_events | notification feed | `27:90` |
| nui_logs | raw app log | `27:105` |
| nui_audit_log | immutable hash-chained audit (`35`, `47`) | `27:115` |
| command_log | relay durable operator-command record | `28:16` |
| relay_state | relay KV (getUpdates offset) | `28:33` |
| cold_archive_log | cold-tier bookkeeping / verify-before-destroy | `31:16` |
| initial_backfill_log | one-shot sentinel | `34:19` |
| events | **unified event table** (Plan 14 S3 collapsed 11 tables) | `43_events_unified.sql:4-8,35` |
| strategy_instrument_claims | durable external_order_claims ledger, fail-closed | `50:10` |

Alembic: `001_baseline.py` + `002_drop_dead_tables.py` (8 dead tables dropped). Views: `v_audit_log` (`35:116`), `execution_quality` (`01:100`).

### 5.4 NUI wiring

FastAPI manager; routers registered `nui/manager/manager.py:655-747`; **119 routes across 12 routers**: auth (3; JTI revoke `routers/auth.py:232-239`), system (5), strategies (28), strategies_2 (17; start/stop/pause/resume/reload/reset_halt :126-159, **kill-switch halt/halt_flat M-CL5** :192, locks :318-365, generic durable command bus :468/:502), trades (13; force_exit :170, modify_stop :496, reduce :541, resubmit :648, recon :680-723), reports (8), risk (5), audit (1), diagnostics (8), admin (28; container restart/stop :400/:415, pg maintenance :529-710, kill_switch/reset :741, orphans :1112-1188), sse (1; `GET /api/v1/events` :51), dashboard (2). SSE: PG `LISTEN nautilus_events` (`upnl_stream.py:39,234`) → 33-entry NOTIFY→SSE map (:45-77) + coalesced upnl_tick + 4 direct broadcasts (`background.py:67-121`). Frontend `static/v3/`: 3 nav pages (`v3_app.jsx:239-241`), StrategyPage tabs :1009-1736, ext panels `v3_ext.jsx` (ReconPanel :638, OrphanPanel :1174, RunbooksPage :1284), adapter `data/nt_data.js`.

### 5.5 Command surface

Canonical vocabulary: `nui/manager/commands.py` — aliases :118-125, 22 canonical verbs :126-137, `enqueue_command()` (correlation/idempotency/lifecycle/audit/NOTIFY). Transports: PG=`nui_commands` row; HTTP=manager direct; Docker=socket-proxy; Relay=telegram-relay state.

- **Both surfaces:** force_exit, reload_config, pause/stop_entries + resume, cancel_open_order, container restart/stop, kill-switch (NUI halt/halt_flat ≈ Telegram /kill_all).
- **NUI-only:** modify_stop, reduce, resubmit_order, recon adopt/accept/reconcile, trade delete/reload/open-order delete, set_risk_state, kill-switch reset, locks, orphans, pg maintenance, nui_metadata, notifications config, failed-entries dismiss, manager restart, reset_halt, per-strategy start.
- **Telegram-only:** /set, /blacklist(_delete), /whitelist, /marketdir, /mute*/unmute, /auto_on/off, /pause_all, /kill_all, /kill, /diagnose, /recover, /startc, all reporting verbs (/status /pnl /balance ... direct PG SELECT via `queries.py`).
- Telegram safety fast-lane `_handle_safety_command` `bot_handler.py:324` (I-1b): /kill_all → per-strategy FORCE_EXIT{all}+PAUSE_ENTRIES via `commands_writer.py:111,155`; **/kill hardcoded to s6|s7 only — STALE vs 6-strategy fleet** (`bot_handler.py:330-335`); lowercase normalization :119 (I-2).

### 5.6 DOC DRIFT (system-map scope)

1. **`dev_plan/14a_DB_TABLE_INVENTORY.md`** — frozen 2026-06-11 snapshot of 87 tables; live = **38**. DROP-candidates `commands`, `audit_log`, `ab_test_results`, `order_book_snapshots` (14a:53-55) still in init AND live; `command_log` MERGE→events proposed but shipped merge covers only 11 tables (`43_events_unified.sql:4-8`); `nautilus.*` namespace never implemented (live DB simply has 0 engine tables). Re-stamp doc as historical or update.
2. **`sys_docs/NUI_INTEGRATION_MAP.md`** (2026-04-25) — cites `@app.METHOD` in manager.py (111 routes); reality: split into `routers/*`, now 119 routes; cited line numbers dead; kill-switch/halt_flat, kill_switch/reset, failed-entries dismiss, dashboard/overview, orphan shapes missing. "36/36 REST, 38/38 SSE CONNECTED" claims not re-verifiable.
3. **`dev_plan/15_UNIVERSAL_COMMAND_LIFECYCLE.md` P3 still true today:** `GET /api/v1/strategies/{sid}/commands` reads **legacy `commands` table** (`routers/strategies_2.py:517-521`) while writes go to `nui_commands` → UI command history reads the wrong table. M-CL4/6/7/8/9 open per doc header.
4. **`NT-V3/CLAUDE.md` §6** says S3 HELD/down; S3 container is running with active overlay — stale.
5. **Shelved S2/S7 overlays reference deleted sources** (see 5.1) — re-enable instructions invalid.

**UNKNOWNs (§5):** Redis stream publish disable state (compose comment says deferred) · `schema_migrations` ledger rows for init 48/49/50 not `\d`-verified · exhaustive nt_data.js ↔ 119-route coverage · `kill_switch_daemon.py` runtime arming semantics vs `metadata` kill state · which NOTIFY categories the events triggers forward · `strategy_league/`, `maintenance/` NS dirs uninspected.

---

## 6. NT Core cross-check — commands + tables (redundancy hunt)

Verified at source 2026-07-03, branch `deploy/g0-orphan-close`. Prior rationalization honored: Plan 14 S2/S4 drops, S3 events cutover, 14f canonical-projection deletion all **confirmed live** (38 user tables, 0 engine tables, `events` populated 488 rows) — not re-flagged. Below is the residual bulk.

### 6.1 Command surface classification

Canonical vocabulary = `CANONICAL_COMMANDS` (`nui/manager/commands.py:126-136`); all NUI + Telegram producers funnel through `enqueue_command()` single ingress (Phase 15 M-CL1).

| Command | Classification | NT Core mapping / gap | Evidence | Removal? |
|---|---|---|---|---|
| force_exit | NATIVE exec + CUSTOM-JUSTIFIED lifecycle | `Strategy.close_position/close_all_positions` (`trading/strategy.pyx:1351,1418`); durable queue/idempotency/audit fills real msgbus gap | `15_*.md:199-233`; `shared/command_lifecycle.py:52-56` | No |
| reduce_position | NATIVE (wrapped) | `Strategy.submit_order` (`strategy.pyx:805`) via SDK daemon — **off the NT loop** (M-CL4 open) | `client.py:1555,2454` | No — M-CL4 owed |
| resubmit_order | NATIVE (wrapped) | `Strategy.submit_order` via `client.py:1552,2560` | — | No |
| **cancel_order** (UI + TG /cancel_open_order) | **REDUNDANT-as-shipped (dead UI)** | NT `Strategy.cancel_order` (`strategy.pyx:1089`) exists but **no consumer anywhere** — SDK rejects "no handler registered" (`client.py:3072-3087`), no strategy registers it | `15_*.md:484` HIGH | Yes — wire in M-CL4 or drop |
| **modify_stop** | **REDUNDANT-as-shipped (dead UI)** | NT `Strategy.modify_order` (`strategy.pyx:1011`); same no-consumer state | `client.py:3074` | Yes — wire or drop |
| **reload_trade** | **Dead UI** | Custom (live_trades reload); SDK rejects, none registered | only shelved S1 ever used `set_command_callback` | Yes — wire or drop |
| pause / resume | CUSTOM-JUSTIFIED | No NT "pause entries, keep managing exits" concept | `strategies_2.py:141` | No |
| start / stop | CUSTOM-JUSTIFIED | NT `Trader.start_strategy/stop_strategy` (`trading/trader.py:554,610`) is in-process only; ours is cross-process container stop | — | No |
| set_risk_state | NATIVE | `RiskEngine.set_trading_state` (`risk/engine.pyx:257`) | — | No |
| kill_switch (+TG /kill_all) | NATIVE core + custom fan-out | Same trading-state; `halt_flat` uses REDUCING because HALTED denies reduce-only close (`engine.pyx:292-294,576-582`) | `strategies_2.py:192-215` | No |
| reset_halt | NATIVE-adjacent | Trading-state + circuit-breaker persistence (`risk_state.py:93-101`) | — | No |
| reconcile_now / recon_adopt / recon_accept | CUSTOM-JUSTIFIED | NT `reconcile_execution_state` (`live/execution_engine.py:1852`) reconciles cache↔venue; ours diffs PG↔venue — needed since engine never writes PG (14f) | `admin.py:307-311` | No |
| reload_config / set_param / blacklist* / locks / trigger_calibration | CUSTOM-JUSTIFIED | No NT hot-reload / pair-lock / calibration concepts | `strategies_2.py:336-380` | No |
| Admin infra (container/pg/orphans/heartbeats/manager) | CUSTOM-JUSTIFIED (infra) | Outside NT scope | `admin.py:400-1188` | No |
| TG read-only verbs | CUSTOM-JUSTIFIED | Overlap NT `ReportProvider`/`PortfolioAnalyzer` (`analysis/reporter.py:32-171`, `analyzer.py:33,234`) but those are in-process; PG projections are the only out-of-process source (14f) | `reports.py:81-84` | No |
| **TG /status_s6, /status_s7** | **REDUNDANT (stale)** | Hard-coded aliases of /details; S7 shelved | `bot_handler.py:177-180` | Yes |
| **TG /kill s6\|s7** | **Stale target list** | Target validation hard-codes ("s6","s7") — cannot kill 4 of 5 live strategies individually | `bot_handler.py:330-333` | Yes — fix or fold into /kill_all |
| TG docker/relay ops | CUSTOM-JUSTIFIED | /restart duplicates NUI container restart in second transport (same backend, acceptable) | `bot_handler.py:286-355` | No |

### 6.2 PG tables classification (live rows in parens)

CUSTOM-JUSTIFIED (kept, evidence in agent record): live_trades(128), order_events(1117), nui_commands(2), notification_events(1544), events(488), nui_audit_log(52), nui_logs(6052), portfolio_stats(8149), equity_snapshots(2017), quote_snapshots(42), candles/candles_5m/funding_rates/market_caps, instruments(0 — see UNKNOWN), risk_state, pair_locks, reconciliation_log, strategy_instrument_claims (feeds NT-native `external_order_claims`, `trading/config.py:90`), strategies/metadata/relay_state, infra ledgers.

**REDUNDANT / dead (all verified zero-writer or zero-reader at source):**

| Table | Why | Evidence |
|---|---|---|
| `commands` (0) | Superseded by nui_commands; zero writers; only consumer is the stale status endpoint reading it (always empty) + run.py boot check | `strategies_2.py:513-524`; `run.py:2211`; Plan 15 M-CL6 mandate `15_*.md:343` |
| `audit_log` (0) | Superseded by hash-chained nui_audit_log; ONE leftover write site still targets it | writer `routers/trades.py:445`; defined 2× (`01:116`, `11:135`) |
| `fills` (0) | NT owns fills natively (projected into order_events); **no writer anywhere**, readers always empty | readers `pg_endpoints.py:429-438`, `db.py:502` |
| `order_attempts` (0) | Duplicates NT order FSM already projected; no writer; sole reader `pnl_decomposition.py:82-109` permanently empty | — |
| `position_snapshots` (0) | NT-native `Cache.position_snapshots` is what our code actually uses (`shared/seq_recovery.py:235`); PG table unused | — |
| `strategy_state` (0) | NT `Cache.update_strategy` (`cache/cache.pyx:2612`); no writer/reader | telegram reads `strategies` instead (`queries.py:289-299`) |
| `ab_test_results` (0) | Zero refs; defined **3×** in init | `01:147`,`06:24`,`11:174` |
| `order_book_snapshots` (0) | Write-only copy of NT `Cache.order_book` (writer `nui_bridge_actor.py:6338`); zero readers | 14a DROP-candidate confirmed |
| `command_log` (0) | Lifecycle superseded by `nui_commands.lifecycle_state` (init 48); zero readers (14b's KEEP rationale no longer holds) | writer `commands_writer.py:301-327` |
| `queue_fill_alerts` (0) | Writer only (`nui_bridge_actor.py:6437`); alert duplicated to log.warning; no reader | MERGE→events row |

**Init-file redundancy:** `commands`, `audit_log`, `fills`, `order_attempts`, `position_snapshots` each defined **twice** (`01_schema.sql` + `11_trading_ops_schema.sql`), `ab_test_results` **three times** — dropping the dead cluster removes ~11 CREATE blocks.

### 6.3 Top removal candidates (ranked)

1. **Dead 01/11 table cluster** — fills, order_attempts, position_snapshots, strategy_state, ab_test_results, legacy audit_log (6 tables, 0 rows, 0 writers). Prereqs: repoint `trades.py:445` → nui_audit_log; delete dead readers (`pg_endpoints.py:429-438`, pnl_decomposition endpoint); trim `run.py:2210-2220` boot checks.
2. **Legacy `commands` table + endpoint repoint** — Plan 15 M-CL1/M-CL6 mandate, still present; endpoint returns permanently empty history.
3. **`command_log`** — kill `_write_command_log` + `28_telegram_relay_tables.sql:16`.
4. **`order_book_snapshots`** + bridge writer (`nui_bridge_actor.py:2160-2192,6338-6435`).
5. **Dead-UI commands: modify_stop, cancel_order, reload_trade** — every invocation fails; wire in M-CL4 or remove endpoints + TG /cancel_open_order (false operator affordances, HIGH).
6. **Telegram stale hard-codes** — /status_s6, /status_s7, /kill target list (`bot_handler.py:177-180,330-333`).
7. **queue_fill_alerts** → fold into events.
8. **funding_adjustments** — dormant by design; operator-gated.

**UNKNOWNs (§6):** `instruments` writer exists but 0 live rows — listing-date sync run state unverified · SDK `_execute_standard_command` internals not line-traced (classification from `client.py:1279-1432` + capability gates) · `schema_migrations` pg_stat 0-rows likely estimate artifact · `admin.py:741` kill_switch/reset internals unread · `commands` boot check (`run.py:2211`) removal must be edited in same PR (anti-drift rule).

---

## 7. Restart-resilience baseline

| # | Subsystem | Verdict | Recovery path (file:line) | Gaps | Restart-test coverage |
|---|-----------|---------|---------------------------|------|----------------------|
| 1 | Trading node / runner boot | **AUTO** (fail-closed) | Fleet-slot throttle pre-boot `runner/wait_fleet_slot.py:1-19` (fail-open ceiling :34,41); fail-closed PG/data gates `NS run.py:2075-2194`; B0 Phase-0 PG round-trip, exit 2 → Docker recreate `run.py:2378-2407` + `shared/b0_boot_phase.py:117-178,248`; RX-6 supervisor exits after 3 on_start attempts/60s `run.py:2448-2457`; auto-remediation restarts unhealthy containers `ops/telegram-relay/auto_remediation.py:1-27` | **Phased safety-first boot state machine NOT wired into any live strategy** (`b0_boot_phase.py:5-11`; only S99/demo import it) — live boot = gates + NT recon, no Phase-1 SL-arming window; `--live` adds blind 10s sleep (`run.py:2443-2446`) | `NT-V3/tests/test_b0_safety_first_boot.py:55-99` (doc/AST-level only); `NS/tests/test_runner_nt_core_build_mode.py` |
| 2 | NT startup recon ordering | **AUTO** | Recon completes BEFORE strategies start: `system/kernel.py:1025-1037` (`_await_execution_reconciliation` :1330-1343 → `_trader.start()` :1037); runner defaults recon on `run.py:459-507`; bridge native-recon + 30s delayed claim timer `nui_bridge_actor.py:938-963,1051-1069` | Recon success can mask swallowed venue errors (§2 item 8) | `test_shared_reconciliation_regressions.py`, `test_s6_restart_recovery_regressions.py:89-120` |
| 3 | Bridge recon lane / PG persistence | **AUTO** | Actor `on_start` re-runs on any restart: `_connect_pg` `nui_bridge_actor.py:706` (def :5724), startup replay + immediate recon `:868-901`, 60s jittered timer `:873-893`; write error → `_reconnect_pg` `:6453-6486`; LISTEN reconnect 30s cooldown `:1203-1241`; `_LockedPgConn` `:487-594` | Durable orphan-close fix DEFERRED (fails safe); NOTIFYs emitted while its own PG conn is down are dropped (warning only `:6471-6473`) | `test_bridge_pg_connection_isolation.py`, `test_nui_bridge_isolation.py`, `test_rc004_recon_health.py`, `test_f003_recon_adopt_atomic_claim.py`, `test_orphan_close_venue_flat_gate.py` |
| 4 | Data updater / backfill / gap healing | **AUTO** | Fetch resumes from `MAX(ts)+1` (`fetch_data.py:87-93,254-260`); loop fail-closed exit non-zero (`binance_data_refresh_loop.sh:28-30`); daily 04:30 gap scan + idempotent re-fetch `:228-244` + `scan_marketdata_gaps.py:11-33`; strategy freshness gates (6h/1h/5m) block boot `run.py:2122-2194`; PG cold-start warmup e.g. S8 `:917-984` via `shared/pg_cold_start_preload.py` | Gap scan 1×/day — intra-day gap smaller than 4h staleness window passes boot gate; in-session staleness relies on health-monitor alert + R2, not strategy-side gate | preload tests; `test_data_updater_funding_schedule.py`; **no updater-restart test** |
| 5 | WebSocket lifecycle | **AUTO** | Market: `post_reconnection` → resubscribe all (`websocket/client.py:236,267-286`). User: `listenKeyExpired` msg → `_resubscribe` fresh listenKey + reconnect (`websocket/user.py:212-216,272-283,472-483`); keepalive :553-569; reconnect → `_reauth_and_resubscribe` :251-263; bridge reconnect-storm alerts `nui_bridge_actor.py:1629-1714`. (Note: WS-layer handles listenKeyExpired; the futures exec-client's own handler is log-only — §4 D4 gap is narrower than first assessed but keepalive-failure path still log-only) | Re-auth failure after reconnect → `_is_recovery_failed`, client **disconnects and gives up** (`user.py:264-270`) — needs process restart | **NONE in either repo** |
| 6 | Safety net + halt/kill state | **PARTIAL** | Position reattach via claims + PG fallback `shared/position_recovery.py:1-40,241`; hard floors venue-resident, survive restart (`hard_floor_stop.py:237-243`), cancel path cache-derived :246; pause state persisted+reloaded `nui/sdk/client.py:500-506,725,776`; daily-kill budget PG-primary `shared/daily_kill.py:10-15`; kill-switch daemon recomputes from PG each cycle `kill_switch_daemon.py:31,78-98`; I-1b lane re-applied every boot `run.py:206-209,1154-1156` + `risk/config.py:54-57` | **Halted flag + equity peak NOT persisted at strategy level** (`risk_state_persistence_enabled` default False, S8 `:218`, S11 yaml false — F-002 pending) → RiskEngine HALT dies with process (`halt_detection_gate.py:41-73` warns only); floor tracking dict empties on restart; trailing peaks reset; **no operator-halt persistence** (TRADING_HALT d88a20d is a contract-status enum, unrelated) | `test_f002_pnl_and_risk_persist.py`, `test_risk_state.py`, `test_hard_floor_force_exit_cancel.py`, `test_kill_switch_flatten_mode.py`, `test_kill_switch_recon_cleanup_exclusion.py` |
| 7 | NUI manager + SSE | **AUTO** | Stateless; `lifespan()` reconnects PG/Redis + restarts threads `manager.py:265-295`; SSE `retry:` + Last-Event-ID bounded replay (DP-37) `sse_state.py:61,126-146`; durable `nui_commands` queue + stuck-command detection `commands.py:49-87`; bridge atomic claim (F-003) + NOTIFY wake + poll fallback `nui_bridge_actor.py:1185-1259,5052-5056`; UPNL subscriber reconnects indefinitely `upnl_stream.py:195-198,317` | SSE replay buffer in-memory → events during manager downtime not replayed (data still in PG); Redis session-revoke fail-open (`manager.py:180`) | command-queue tests; **no SSE-reconnect test** |
| 8 | Telegram relay | **PARTIAL** | LISTEN + 5s reconnect loop `pg_subscriber.py:33,44-79`; getUpdates offset persisted (NTI-073) `relay.py:114-119`; pollers recompute from PG each cycle | **PG NOTIFY during relay downtime LOST** — no backlog replay (notification_events is write-only outbound log `commands_writer.py:365-403`); mute state not persisted (`mute_state.py:5`); kill-switch cooldown clock in-memory → restart clears cooldown | `test_b1_telegram_relay.py`; **no missed-NOTIFY test** |
| 9 | PG initdb replay + Redis | **AUTO** (fix landed + exercised) | Plan-13 initdb-replay fix LANDED (`00a_schema_migrations.sql`/`00_cluster_config.sql`), gated by behavioral `test_initdb_replay.py:74` + invariants test; exercised by 2026-06-12 Re-Arm. Redis AOF everysec, noeviction, RDB off (`docker-compose.yml:112-123`) | Redis crash loses ≤1s AOF — consequence small (CDC deleted → streams un-consumed; stale compose comment :90-100); dependents fail-open (fleet slot, session revoke). **Redis-loss rehearsal script exists (`scripts/verify-redis-loss.sh`) but NO evidence it ever ran** | `test_initdb_replay.py` (behavioral); Redis-loss never run |
| 10 | Graceful shutdown vs kill -9 | **AUTO** (recovery-by-reboot) | SIGTERM/INT/ABRT handlers `system/kernel.py:566-570` → `node.stop()` `live/node.py:491-493`; `finally: node.dispose()` `run.py:2493-2498`; python PID 1 so docker stop reaches it. SIGKILL skips: strategy on_stop, bridge unsubscribe, listenKey close (expires ~60min server-side), final PG flush — recovery = next-boot NT recon + bridge recon; durability = PG WAL + Redis AOF; no corruption path found | In-memory class of item 6 (peaks, halt, floor dict) lost identically on SIGKILL and graceful stop — persistence is the gap, not shutdown handling; no `on_save`/`load_state` in live configs (`run.py:1934-1938`, defaults False :1881-1882) | **NONE (no kill-9/chaos test in either repo)** |
| 11 | Backups + restore verification | **PARTIAL** | Crontab: weekly pgBackRest full Sun 03:00, daily diff w/ auto-escalate, pg_dump hourly/daily/weekly, cold-archive 02:00, hot-tier-trim 05:30 (verify-before-destroy gated), backup-freshness daily 04:00 + Telegram, disk-watch */30; restore tooling `pgbackrest-restore.sh`, `restore.sh`, `verify-dr-drill.sh`. **DR drill PASSED once, 2026-05-06** (`docs/_archive/_OPS_LOG.md:1-6`) | **The passed drill predates BOTH the 2026-06-12 Re-Arm (new stanza/full `20260612-112529F`) and the CDC deletion — the tested restore path no longer exists.** `verify-dr-drill.sh` updated (`--skip-translator-replay` no-op :37) but **no post-Re-Arm drill executed** (quarterly per runbook; CHANGELOG:99 defers) | `test_backup_scheduler_cron_runtime.py`, `test_e_ops_scripts.py`; live restore: 1 pre-Re-Arm drill only |

**Restart-test coverage summary — subsystems with NO restart/crash tests:** Binance WS reconnect + listenKey recreation (zero local tests) · telegram-relay missed-NOTIFY/downtime · NUI SSE reconnect/replay · data-updater crash-resume · Redis-loss (script never run) · kill -9 / chaos of any container · DR restore post-Re-Arm.

**UNKNOWNs (§7):** whether 2026-07-02 rate-aware fleet restart counts as bridge-PG-fix deploy verification · Redis-loss rehearsal execution (treated never-run) · `_KEEPALIVE_INTERVAL_SECS` value not read · S4/S5/S6/S11 trailing/peak restart semantics traced only via shared pattern (S8 deep-verified) · `depends_on: postgres healthy` verified for S5 overlay only · health-monitor duplicate-alert burst after its own restart.

---

## 8. Edge-case matrix — Risk & multi-strategy + Deployment & ops

| # | Item | Verdict | Evidence (file:line) | Fix rec |
|---|------|---------|----------------------|---------|
| R1 | Global kill switch e2e | **HANDLED** | Daemon fires PAUSE_ENTRIES + canonical force_exit w/ `ensure_reducible=True` (`kill_switch_daemon.py:198-217`, legacy-bypass fixed, routes through Phase-15 lifecycle); operator halt/halt_flat `strategies_2.py:192,200-226` (M-CL5); strategy consumes via RiskEngine trading-state (`shared/circuit_breaker.py:100`, `halt_detection_gate.py:41-73`, HALTED→REDUCING `command_lifecycle.py:182-187`) | Periodic e2e drill (destructive re-prove operator-gated per Phase I) |
| R2 | Dead-man's switch / who watches the watcher | **PARTIAL** | health-monitor alerts restarts/exits + stale data (`health_monitor.py:201-215,262-348`); relay data_staleness_poller; **external watcher `scripts/watchdog.sh:1-13` exists but is NOT SCHEDULED anywhere** (user crontab empty, /etc/cron.d only anacron/e2scrub/sysstat, no systemd timer; scheduler crontab has disk-watch/backup only `postgres/scheduler/crontab:62,66`); heartbeat age surfaced passively only (`queries.py:276`, `bot_handler.py:858`) | Install watchdog.sh in host cron/systemd; proactive last_heartbeat age alert |
| R3 | Daily-loss & max-drawdown auto-halt | **HANDLED** | Daemon: daily_loss < −5%, drawdown < −15% (`kill_switch_daemon.py:8-9,106-107`); corrected Σpnl/initial_equity + >50%-NULL data-quality skip (:313-373, `pg_live_trades.py:281-306`); drawdown branch :440-502; per-strategy `shared/daily_kill.py` + circuit-breaker −25% w/ operator reset (`strategies_2.py:159-171`, `circuit_breaker.py:190-215`) | Keep fraction-vs-percent unit contract under test |
| R4 | Exposure & margin caps | **PARTIAL** | Per-strategy: local equity-pool sizing (`futures_risk.py:18-49`), per-order notional cap **live-mode only** (`run.py:382-405`). System-wide: **alert-only** margin poller 70/85% (`margin_poller.py:6-12,34-36`) — no hard account-level cap or auto-reduce | Account-level margin-utilization hard gate (block entries >X%) |
| R5 | Balance/margin check before entry | **PARTIAL** | `margin_ratio_ok` confirmed DEAD (defined `futures_risk.py:490-534`, zero callers outside module/_template); existing pre-entry gate = pre-sizing budget reducer over LOCAL per-strategy equity — never reads venue free margin | Wire margin_ratio_ok (or venue free-margin read) into shared entry path; or delete if superseded |
| R6 | Fat-finger sanity checks | **PARTIAL** | Live-mode gate requires `max_order_submit_rate`+`max_notional_per_order` (`run.py:382-405`, RR-W0-002), `bypass:false` enforced (:375); RiskEngine 30/s. **BUT fleet runs `--demo` (`strategies.d/*.yml:18`, `.env BINANCE_MODE=demo`) so the required-keys gate is SKIPPED; S5/S3 configs carry no max_notional_per_order → no notional cap active today** | Require max_notional_per_order in every YAML regardless of mode (drop the `not demo` carve-out) |
| R7 | Shared-capital race / CROSS-margin fiction | **PARTIAL** (design done, runtime UNCHANGED) | 10c verdict confirmed (`docs/dev_plan/10c_PHASE_G_AUDIT.md:18`); G0 implemented in core, **flag OFF** (`binance/config.py:227` default None; `futures/execution.py:176-235`; baa4f6e); no margin_type in any prod YAML/overlay (grep empty) → all positions venue-default CROSS; sibling-liquidation risk live | Execute G0 rollout per `dev_plan/10d` (recompile + flag ON + H3 sizing sign-off) before G3 |
| R8 | Strategy isolation / bulkheading | **PARTIAL** | One container/strategy, restart policy, CPU/mem limits (`s5-...yml:9,70-71`), no-new-privileges + cap_drop ALL (:73-76). Shared SPOFs: single PG, single Redis (noeviction drops writes at 2GiB), shared instrument-provider sidecar — **froze the whole futures fleet twice** (NS `4331415`, `e221cd8`) | Health-gate + circuit-break strategies to safe mode on shared-service failure |
| R9 | Same-symbol collision | **HANDLED** | Forced HEDGING OMS (`run.py:250-255,412-419`); per-strategy PositionId prefixes w/ LONG/SHORT contract (`shared/position_id.py:1-25`); claims scoping (`run.py:183,559`); cross-strategy phantom filtering (`shared/log_truth.py:1-8`); kill-switch ownership tokens fixed NS #57 (`pg_live_trades.py:46-90`) | Keep STRATEGY_PREFIX_TOKENS updated when adding strategies |
| P1 | Staged rollout / canary / rollback | **PARTIAL** | GHCR pin flow exists (`docker-compose.prod.yml:33-45`, VERSION 3.1.17, RELEASE_PROCESS.md, SHA-256 `install-from-release.sh:1-15`) but **running fleet uses locally-built `:latest`** (docker ps all 6); rollback = manual retag; no canary | Pinned GHCR digests + one-strategy canary window in fleet-restart.sh |
| P2 | Testnet/mainnet + dry-run guard | **PARTIAL** | Venue env from CLI flag only (`run.py:1774-1779`); `--demo` hardcoded in all overlays; keys selected independently via `binance_${BINANCE_MODE:-demo}_api_key`; run.py:660-class bug FIXED (`shared/nui_pg_wiring.py:80-117` dry_run > STRATEGY_MODE > BINANCE_MODE); paper→real requires two independent edits; single-var flip fails -2015. **No cross-check that STRATEGY_MODE label matches --demo flag → silent label/venue drift possible** | Fail-loud assertion: resolved BinanceEnvironment == STRATEGY_MODE, abort on mismatch |
| P3 | Config + schema validation on load | **HANDLED** (config) / PARTIAL (messages) | Strict unknown-key rejection + required-section fail-fast (`run.py:282-285,341-405`); OMS contract validation (:412-435); claim-literal rejection (:640-660). Relay event contract TypedDict, warnings-only (`event_schema.py:29`) | Promote `_EVENT_REQUIRED_KEYS` warnings to reject/quarantine for safety events |
| P4 | Immutable audit trail | **PARTIAL** | order_events + bridge persists every OrderEvent + NOTIFY (`nui_bridge_actor.py:1321`) + recon fill backfill (:4349-4406); command lifecycle w/ correlation + idempotency (`commands.py:109-120`). Gap: **no `tags` column in 17_order_events.sql** — I-4 H1 (safety-tag→tags) PR'd (#105/#66) but merge operator-gated → protective-order attribution not yet DB-reconstructable | Merge+apply I-4 H1 + tags migration |
| P5 | Secrets hygiene | **HANDLED** (w/ UNKNOWNs) | File-based Docker secrets throughout (compose :75-81, overlay remap :52-59); `_read_secret`/`*_DSN_FILE` (`run.py:731,1321,1794-1795`); gitignored (verified); least-privilege scheduler mounts; dsn.py drift guarded by SHA256 CI test (`sync_dsn_resolver.sh:14-15`, `test_dsn_resolver_drift.py`); no secrets in Dockerfiles | Key scope needs live apiRestrictions check (UNKNOWN) |
| P6 | Auth line-1 + parameterized SQL | **HANDLED** | All routers auth-Depends except intentional public liveness (`system.py:5-9`) and SSE (HttpOnly session cookie, `sse.py:5-6,43-60`); CSRF on mutating endpoints (`strategies_2.py:160`); f-string SQL identifier-only from hardcoded lists (`admin.py:985-996`) or parameterized (`reports.py:104-115,421-425`) — no injectable interpolation in spot-check | Keep conventions on new endpoints |
| P7 | Single TradingNode/process | **HANDLED** | Exactly one `TradingNode(` (`run.py:2010`); one process/container; fixed container_name uniqueness; staggered boot (`wait_fleet_slot.py`) | None |
| P8 | DB concurrency / pooling | **HANDLED** | `_LockedPgConn` in deployed path (`nui_bridge_actor.py:487,5751-5752`; repo bind-mounted :ro = deployed); recon holds lock across txn (:584); idle_in_transaction 5min cluster / 60s strategy_user (`00_cluster_config.sql:37,60`) | Verify live idle relief (memory open item); F1 dedicated autocommit io-conn |
| P9 | Network partition (PG / venue) | **PARTIAL** | PG down: PgTradeWriter swallows all failures, never blocks strategy (`pg_trade_writer.py:112-113,144-145`) → **trading continues while operator command channel is dead** (LISTEN reconnect 30s cooldown); daily_kill falls back to cache (`daily_kill.py:183`). Venue: NT WS reconnect + burst monitoring + continuous recon | Fail-closed gate: "PG unreachable > N min ⇒ pause new entries" (per fail-closed-on-outage rule) |
| P10 | Graceful vs kill -9 (brief) | **PARTIAL** | KeyboardInterrupt → stop/dispose (`run.py:2494-2497`); no explicit SIGTERM trap in run.py (NT internals + compose grace apply); kill-9 order state recovered by startup recon; residual: in-flight submit at kill moment | Confirm SIGTERM path under compose stop (deep dive in §7) |
| P11 | Disk-full / log rotation | **HANDLED** | disk-watch */30 (`crontab:62`, `disk-watch.sh:1-22`, 10GB threshold); json-file max-size 10m; logrotate weekly; strategies stdout-only | None material |
| P12 | Memory/cache bounding | **PARTIAL** | Redis 2GiB noeviction + autotrim 60m; container mem limits. **NT cache purge keys ALLOWED (`run.py:195-196`) but not set in any prod YAML → closed-order/position cache grows unbounded over long uptime** | Set `purge_closed_*_interval_mins` fleet-wide |
| P13 | Config/live drift detection | **PARTIAL** | Venue drift: continuous recon + own-books audit; dsn drift CI test; restore-time schema gate (`cold-restore.sh:13-14,160`). **No deployed-image↔repo check — fleet runs mutable `:latest`**, nothing compares running digest to pinned version | Image-digest + git-SHA label check in daily-health/watchdog; pin images |

**UNKNOWNs (§8):** Binance key scope (needs live `GET /sapi/v1/account/apiRestrictions`) · exhaustive log-corpus secret audit not performed · root crontab not readable (watchdog treated not-installed) · live `SHOW idle_in_transaction_session_timeout` unverified · whether VERSION 3.1.17 images exist in GHCR.

---

## 9. Phase 0 status — ALL AUDIT SECTIONS COMPLETE (2026-07-03)

All eight deliverable sections are done: §1 docker services, §2 recon/restart, §3 safety+futures, §4 orders+data, §5 system map, §6 NT Core cross-check, §7 restart baseline, §8 risk+ops. Remaining mechanical steps: living-docs update (revive `INTEGRATION_CHECKLIST.md`, `SESSION_STATE.md`, `OPEN_QUESTIONS.md`; drift addendum on `sys_docs/NUI_INTEGRATION_MAP.md`), commit on dedicated audit branch (NOT `deploy/g0-orphan-close`), PR, **pause for operator review before Phase 1**.
