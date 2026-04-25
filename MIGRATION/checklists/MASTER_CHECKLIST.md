# NT-V3 Master Migration & Hardening Checklist

**Goal**: Ship V3 as a production-grade, real-world-deployable trading platform with full V2 functional parity, V3-canonical schema, V2 historical data migrated, and zero `/home/neelesh/` references anywhere.

**Total estimated effort**: 4–5 weeks (1 engineer, full-time).

**Source documents** (read these before implementing any item):
- `MIGRATION/component_audits/01_telegram_relay.md` — 22 files, 35+ commands, kill switch, auto-remediation
- `MIGRATION/component_audits/02_health_data_redis.md` — health monitor, binance-data-updater, Redis decision
- `MIGRATION/component_audits/03_ops_scripts_migrations.md` — 16 ops scripts, 2 backfill migrations, system compose
- `MIGRATION/schema_audit/schema_and_data_migration.md` — 41 IDENTICAL_SCHEMA + 3 TIMESCALEDB + 9 V3-only manager tables
- `MIGRATION/schema_audit/MIGRATION_SQL_COMMANDS.sql` — executable SQL reference

---

## Summary

| Section | Count | P0 | P1 | P2 | P3 | Effort |
|---------|-------|----|----|----|----|--------|
| A — Launch Blockers (decouple from V2) | 7 | 6 | 1 | 0 | 0 | 2–3 days |
| B — Operational Services Port | 4 | 0 | 4 | 0 | 0 | 8–10 days |
| C — Data Migration | 3 | 1 | 2 | 0 | 0 | 2–3 days |
| D — Strategy Code Consolidation | 2 | 1 | 1 | 0 | 0 | 1–2 days |
| E — Operational Scripts & Lifecycle | 9 | 1 | 5 | 3 | 0 | 3–4 days |
| F — Backend Audit Fixes | 5 | 1 | 3 | 1 | 0 | 1–2 days |
| G — Frontend / UI Fixes | 4 | 1 | 2 | 1 | 0 | 1 day |
| H — Schema & Migration Tooling | 4 | 0 | 2 | 2 | 0 | 1 day |
| I — Documentation & Installer | 5 | 0 | 2 | 3 | 0 | 1–2 days |
| J — Test Suite Expansion | 4 | 0 | 1 | 2 | 1 | 2 days |
| K — Cutover & Decommission | 5 | 1 | 4 | 0 | 0 | 3 days |
| **TOTAL** | **51** | **12** | **26** | **12** | **1** | **23–32 days** |

**Sprint plan**:
- **Sprint 0** (week 1): Section A (decouple), F.1, G.1 — get V3 standalone-ready
- **Sprint 1** (week 2): Section B (ops services port — telegram, health, data)
- **Sprint 2** (week 3): Section C (data migration), D (strategies), E (ops scripts)
- **Sprint 3** (week 4): Sections F, G, H, I, J (hardening + docs + tests)
- **Sprint 4** (week 5): Section K (cutover + decommission)

---

## Section A — Launch Blockers (decouple V3 from V2)

These must complete before V3 can run on a fresh machine. Until A is done, V3 is not portable.

### Sprint 0 + 1 status (Apr 25, 2026)
- [x] **A1** ✅ Apr 25 — commit be73497 (V2 secret paths decoupled, dual demo/live)
- [x] **S1** ✅ Apr 25 — commit 592287c (strategies as plugins; subsumes A2)
- [x] **B3** ✅ Apr 25 — commit 15483a0 (binance-data-updater port — V3 PG now self-refreshing)
- [x] **S2** ✅ Apr 25 — commit 15483a0 (nt-v3-nautilus-runner image; fresh-clone build works)
- [x] **Portability lock-in** ✅ Apr 25 — commit a68f51c (6 regression tests; fresh-clone simulation passing)
- [x] **B2** ✅ Apr 25 — commit d8f446d (health-monitor + auto-discovery via nautilus.monitor=true label)
- [x] **B4** ✅ Apr 25 — commit 9b1227d (docker-socket-proxy Strict mode + B2 refactor onto proxy + psycopg2)
- [x] **A6** ✅ Apr 25 — commit 762c842 (public /api/v1/health endpoint, Docker HEALTHCHECK switched)
- [x] **A7** ✅ Apr 25 — commit 762c842 (postgres host port + bind env-driven)
- [x] **A4** ✅ implicitly satisfied — portability test suite proves V3_ROOT independence
- [x] **A5** ✅ implicitly satisfied — portability test guarantees zero V2 paths in non-test files
- [x] **C** ✅ Apr 25 — commit 27f92f0 (migrate-v2-data.sh + MIGRATING_FROM_V2 doc)
- [x] **L1+L2+L3** ✅ Apr 25 — commit c1eb282 (GHCR CI workflow + prod compose override + RELEASING)
- [x] **E** ✅ Apr 25 — commit aeb2f71 (6 ops scripts: watchdog/backup/restore/daily-health/security-audit/emergency-restart)
- [x] **H** ✅ Apr 25 — commit 20e8e41 (22 schema rollback files + README)
- [x] **I** ✅ Apr 25 — commit f0c6f92 (README rewrite + USER_GUIDE)
- [x] **J** ✅ Apr 25 — commit 8fbd6dc (public-endpoint smoke + CI workflow + tests/README)
- [x] **K** ✅ Apr 25 — commit 29e980d (cutover-from-v2 gate + decommission-v2 + CUTOVER_PLAYBOOK)
- [x] **B1** ✅ Apr 25 — commit 0a30d5f (V3-native telegram-relay: zero SQLite, Strict proxy, full features)
- [ ] **A3** — frontend auth flow (operator-deferred)

### Operational state notes (as of B3 + S2 completion)
- V3 PG **now self-refreshes** via nt-v3-binance-data-updater (4× daily 6h, 8× daily 1h, 8× daily 5m, daily funding rates). Strategy restarts no longer hit 4h freshness gate.
- **V2-leftover Binance demo positions** (APTUSDT 132.1, 1000PEPEUSDT 32496, BNBUSDT 0.87, BTCUSDT 0.0016) still orphan; visible to V3 strategies, not in V3 PG. Strategies abandon reconciliation after 3 attempts and continue. **Section C** data migration will resolve.
- All 4 strategies now run on `nt-v3-nautilus-runner:latest` image (built from V3 source). Old `nautilus-runner:latest` image can be safely removed after 24h confidence soak.

### Build-anywhere status (per user requirement)
- All Dockerfiles use only repo-relative `COPY`/`ADD` paths.
- All compose `build: { context: ... }` use repo-relative paths.
- `scripts/start.sh` builds nt-v3-nautilus-runner first, then `docker compose up -d --build` builds the rest.
- Test guard: `tests/test_b3_s2_build_anywhere.py` (12 tests, all green) catches future regressions.

- [x] **A1** `Launch-Blocker` — **Decouple V3 secrets from V2 + dual demo/live binance keys** ✅ COMPLETE 2026-04-25
      Commit: be73497
      Files modified: docker-compose.yml, .env.example, scripts/init-secrets.sh, tests/test_a1_no_v2_paths.py (new)
      Tests: 4/4 passing
      Notes: V2 binance_demo_api_{key,secret} (64+119 bytes) byte-copied with cp -p to V3's ./secrets/.
      binance_live_api_{key,secret} created as empty-but-permissioned placeholders.
      BINANCE_MODE=demo added to .env.example (consumed by future strategies.d/ overlays).
      Live system unchanged — strategy containers still use boot-time handles.
      Pre-existing fails in test_sdk_smoke (NTClient import) and test_manager_boot (auth) unrelated; tracked under A3 + J.

- [ ] **A2** `Launch-Blocker` — **Make strategy mount path configurable**
      Priority: P0 | Effort: S | Component: deployment | Phase: 0
      Current State: docker-compose.yml:168,235,302,370 mount `/home/neelesh/Nautilus_Strategies/strategies:/app/strategies:ro` for all 4 strategy containers.
      Target State: Mount source comes from `STRATEGIES_DIR` env var with default `./strategies`. See A2-companion item D1 for whether strategies live in-repo.
      Gap: V3 cannot launch on any machine that doesn't have `/home/neelesh/Nautilus_Strategies/` at exact path.
      Steps:
        1. Add `STRATEGIES_DIR=./strategies` to `.env.example` (with comment explaining the contract)
        2. Replace 4 hardcoded mount lines with `${STRATEGIES_DIR}:/app/strategies:ro`
        3. Coordinate with D1 (decide whether to in-line strategies or keep external)
      Files: docker-compose.yml, .env.example, .env (developer machine)
      Acceptance: `grep '/home/neelesh' docker-compose.yml` returns nothing; `STRATEGIES_DIR=/some/path docker compose up` works
      Depends on: D1 (strategy code consolidation decision)
      Rollback: revert mount lines

- [ ] **A3** `Launch-Blocker` — **Frontend authentication flow audit and fix**
      Priority: P0 | Effort: M | Component: frontend+backend | Phase: 3
      Current State: Live `nt-v3-manager` logs show every browser API call returning `401 Unauthorized`. Token-based auth is implemented at backend (manager.py:479 `/token/login`, 527 `/token/refresh`) but frontend is not sending the JWT.
      Target State: Browser successfully obtains and uses JWT for every protected API call; SSE connection includes auth.
      Gap: Dashboard data is invisible until user clicks login; on session expiry the entire UI silently breaks.
      Steps:
        1. Read `nui/manager/static/v3/components/v3_app.jsx` and find all `fetch(` / `EventSource(` calls — confirm whether `Authorization` header is being sent
        2. Read `nui/manager/auth.py` to understand the JWT flow
        3. Reproduce in browser DevTools: log in, watch Network tab, confirm token storage (cookie? localStorage? sessionStorage?)
        4. Identify mismatch (missing header? cookie not flowing? CORS preflight blocking?)
        5. Fix and verify in browser
        6. Add a smoke test that hits a protected endpoint with valid token and asserts 200
      Files: nui/manager/static/v3/components/v3_app.jsx, nui/manager/static/v3/components/v3_ext.jsx, nui/manager/manager.py, nui/manager/auth.py, tests/test_manager_boot.py
      Acceptance: Dashboard loads strategies, trades, equity charts on hard refresh without re-login (within session lifetime); zero 401s in `docker logs nt-v3-manager` over 5 min of browsing
      Rollback: revert frontend bundle (already in git)

- [ ] **A4** `Launch-Blocker` — **Move strategy & ops paths to env-driven config (V3 base path)**
      Priority: P0 | Effort: S | Component: deployment | Phase: 0
      Current State: docker-compose.yml has bind mounts assuming the repo root is the cwd; this is fragile when invoked from cron, systemd, or other shells.
      Target State: All bind mounts use a `${V3_ROOT}` variable (default `.`) so the compose file is location-independent. Same for log paths.
      Steps:
        1. Add `V3_ROOT` to `.env.example` with default `.`
        2. Replace bind mounts: `./logs/...` → `${V3_ROOT}/logs/...`, `./nui/sdk` → `${V3_ROOT}/nui/sdk`, etc.
        3. Test with `cd /tmp && V3_ROOT=/home/neelesh/NT-V3 docker compose -f $V3_ROOT/docker-compose.yml up`
      Files: docker-compose.yml, .env.example
      Acceptance: compose starts cleanly from any cwd

- [ ] **A5** `Launch-Blocker` — **Replace personal references in scripts/configs with config**
      Priority: P0 | Effort: S | Component: deployment | Phase: 0
      Current State: Scan reveals personal paths only in docker-compose.yml lines 22 (comment), 59, 61, 168, 235, 302, 370. Comments at line 22 reference V2 repo path.
      Target State: Zero `/home/neelesh/` references in V3 source tree (excluding `MIGRATION/` audit notes).
      Steps:
        1. After A1 + A2 + A4, run `grep -r '/home/neelesh' /home/neelesh/NT-V3 --exclude-dir=nautilus_core --exclude-dir=docs --exclude-dir=.git --exclude-dir=MIGRATION` and verify empty
        2. Update comment at docker-compose.yml:22 to read `Strategy code: ${STRATEGIES_DIR}`
      Acceptance: grep returns zero hits

- [ ] **A6** `Launch-Blocker` — **`/api/v1/health` endpoint missing (404)**
      Priority: P0 | Effort: S | Component: backend | Phase: 2
      Current State: `curl http://localhost:8096/api/v1/health` returns 404. V2 manager exposes `/api/v1/admin/health` but the frontend or external monitoring may be looking for `/api/v1/health`.
      Target State: `/api/v1/health` returns a public unauth health probe (no JWT required) returning 200 + JSON `{ "status": "ok", "timestamp": …, "version": … }`.
      Steps:
        1. Read manager.py around line 540 (`/api/v1/ping`) and line 598 (`/api/v1/admin/health`)
        2. Add public `/api/v1/health` endpoint between ping and admin/health
        3. Wire Docker HEALTHCHECK to use it
        4. Verify `curl /api/v1/health` returns 200 without auth
      Files: nui/manager/manager.py, docker-compose.yml (HEALTHCHECK)
      Acceptance: 200 OK + JSON without auth header

- [ ] **A7** `Launch-Blocker` — **Make all exposed ports configurable via `.env`**
      Priority: P1 | Effort: S | Component: deployment | Phase: 0
      Current State: Manager port is parameterized (`NT_V3_MANAGER_PORT`, default 8095). Postgres port is hardcoded at `127.0.0.1:5433:5432` (docker-compose.yml:82). Future services (telegram-relay, health-monitor, data-updater, docker-socket-proxy) have no port parameters yet.
      Target State: Every host-bound port and every host-bind interface in docker-compose.yml is driven by an env var with a sensible default. `.env.example` documents every port with a comment explaining when a user would change it (port conflict, multi-instance on one host, exposing to LAN, etc.).
      Steps:
        1. Replace docker-compose.yml:82 `"127.0.0.1:5433:5432"` with `"${NT_V3_POSTGRES_HOST_BIND:-127.0.0.1}:${NT_V3_POSTGRES_PORT:-5433}:5432"`
        2. Add to `.env.example`:
           ```
           # Manager
           NT_V3_MANAGER_HOST_BIND=0.0.0.0
           NT_V3_MANAGER_PORT=8095
           NT_V3_DEV_PORT=8096

           # Postgres (host port → container 5432)
           NT_V3_POSTGRES_HOST_BIND=127.0.0.1   # 127.0.0.1=local-only, 0.0.0.0=LAN
           NT_V3_POSTGRES_PORT=5433             # change if 5433 is taken on host

           # docker-socket-proxy (added in Section B)
           NT_V3_DOCKER_PROXY_PORT=2375         # internal-network-only by default

           # telegram-relay (no host port — internal-only)
           # health-monitor (no host port — internal-only)
           # binance-data-updater (no host port — internal-only)
           ```
        3. As each new service lands in Section B, add its env vars at port-introduction time (telegram-relay, health-monitor, data-updater are internal — no host ports needed; docker-socket-proxy uses an internal port too)
        4. Update README.md "Configuration" section with the port table + a note that ports must be free on the host before `up -d`
        5. `scripts/preflight.sh` should `nc -z` each configured host port and refuse to start if anything is bound
      Files: docker-compose.yml, .env.example, README.md, scripts/preflight.sh
      Acceptance: With `NT_V3_MANAGER_PORT=18095 NT_V3_POSTGRES_PORT=15433` in `.env`, V3 starts cleanly and binds to those ports; `grep -E '"\d+:' docker-compose.yml` returns zero hardcoded host-side ports
      Rollback: revert two compose edits (1-line each)

---

## Section B — Operational Services Port

Each service spec is in its corresponding component_audit doc. Items below are sprint-sized.

- [ ] **B1** `Port-From-V2` — **Port telegram-relay (full functionality)**
      Priority: P1 | Effort: XL (10 days) | Component: integration | Phase: 1
      Source: `/home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/ops/telegram-relay/` (22 files)
      Target: `/home/neelesh/NT-V3/ops/telegram-relay/` (new dir)
      Spec: `MIGRATION/component_audits/01_telegram_relay.md` (755 lines — read all of it before starting)
      Sub-items (each becomes its own commit):
        - B1.1 Port relay.py + pg_subscriber.py (event consumer core)
        - B1.2 Port bot_handler.py (35+ commands)
        - B1.3 Port formatter.py + sender.py + rate_limiter.py + mute_state.py
        - B1.4 Port chat_id_store.py (move SQLite store to V3 PG `chat_id_store` table — schema increment)
        - B1.5 Port pollers (data_staleness, stats, margin)
        - B1.6 Port docker_listener.py (requires docker-socket-proxy in V3)
        - B1.7 Port auto_remediation.py + kill_switch_daemon.py (the safety guards)
        - B1.8 Port commands_writer.py (writes to V3 commands table — verify schema match)
        - B1.9 Port daily_summary.py
        - B1.10 Add docker-socket-proxy service to V3 docker-compose.yml (graceful-fail already in place per recent commit; now make it actually present)
        - B1.11 Update telegram-relay Dockerfile + compose for V3 paths/secrets
        - B1.12 Port + adapt tests/ subfolder
      Acceptance: Telegram bot responds to `/status`, `/positions`, `/pnl_today`, `/silence 1h`, `/kill` (and recovery), event types `trade_entry`/`trade_exit`/`alert` deliver to chat within 5s, kill-switch trips on −5% daily loss in dry-run test
      Depends on: A1, A2, A3, B4 (docker-socket-proxy port)

- [ ] **B2** `Port-From-V2` — **Port health-monitor**
      Priority: P1 | Effort: S (3 hours) | Component: deployment | Phase: 1
      Source: `ops/health-monitor/` (3 files: health_monitor.py, Dockerfile, docker-compose.yml)
      Target: `NT-V3/ops/health-monitor/`
      Spec: `MIGRATION/component_audits/02_health_data_redis.md` Section A
      Steps:
        1. Copy health_monitor.py verbatim
        2. Update `STRATEGY_CONTAINERS` list to V3 names (nt-v3-postgres, nt-v3-manager, …)
        3. Make container list config-driven via env var `HEALTH_MONITOR_CONTAINERS=` (comma-separated)
        4. Update PG exec query to use V3 DB name (`nt_trading` per V3 schema)
        5. Copy Dockerfile + compose; reference V3 secrets (./secrets/telegram_bot_token.secret)
        6. Add to V3 docker-compose.yml as a service with `depends_on: manager + postgres`
      Acceptance: `nt-v3-health-monitor` reports container restarts to Telegram within 60s of an induced container kill; PG staleness alerts fire after 4h+ of no candle ingestion
      Depends on: A1 (secrets)

- [ ] **B3** `Port-From-V2` — **Port binance-data-updater**
      Priority: P1 | Effort: M (5 hours) | Component: data | Phase: 1
      Source: `ops/binance-data-updater/` + `ops/scripts/binance_data_refresh_loop.sh` + `user_data/scripts/{fetch_data,binance_fetcher,pg_sync,fetch_daily_mcap*}.py`
      Target: `NT-V3/ops/binance-data-updater/`
      Spec: `MIGRATION/component_audits/02_health_data_redis.md` Section B
      Steps:
        1. Copy Dockerfile + compose + requirements.txt
        2. Copy all fetch scripts to `NT-V3/ops/binance-data-updater/scripts/`
        3. Drop the unused redis dependency from compose `depends_on`
        4. Drop the `/app/db/` mount (unused SQLite)
        5. Update DSN secret references to V3 paths
        6. Add to V3 docker-compose.yml
      Acceptance: After 1h of running, V3 PG `candles` and `funding_rates` tables have rows ≤30min old; `docker logs nt-v3-binance-data-updater` shows successful fetches at scheduled UTC times
      Depends on: A1 (secrets), C2 (V3 PG has candles/funding_rates schema — already true)

- [ ] **B4** `Port-From-V2` — **Add docker-socket-proxy service**
      Priority: P1 | Effort: S (1h) | Component: deployment | Phase: 1
      Current State: V3 manager has graceful-degradation for missing docker-socket-proxy (per session memory note 5687/5688). But the actual feature (container management from manager UI, log streaming) only works if the proxy is present.
      Target State: V3 docker-compose.yml has `docker-socket-proxy` service, manager API endpoints `/api/v1/admin/container-logs` (manager.py:691) work end-to-end.
      Source: `ops/system.docker-compose.yml` `docker-socket-proxy` service (`tecnativa/docker-socket-proxy:0.3` image)
      Steps:
        1. Copy service definition into V3 docker-compose.yml under `services:`
        2. Set `CONTAINERS=1`, `INFO=1`, `EXEC=0`, `POST=0` (read-only by default for safety)
        3. Mount `/var/run/docker.sock:ro`
        4. Manager talks to it via `tcp://docker-socket-proxy:2375`
      Acceptance: `/api/v1/admin/container-logs?container=nt-v3-s1-vd&tail=20` returns log lines

---

## Section C — Data Migration (V2 → V3 with V3-canonical schema)

Spec: `MIGRATION/schema_audit/schema_and_data_migration.md` (1012 lines)

- [ ] **C1** `Schema` — **Verify V3 schema is the canonical / target schema**
      Priority: P0 | Effort: S | Phase: 1
      Steps:
        1. Compare V2 `ops/postgresql/init/01..26.sql` against V3 `postgres/init/01..27.sql` per the schema audit doc
        2. Confirm 26/27 V2 schema files are bit-identical with V3 (per audit)
        3. Confirm V3 `27_manager_tables.sql` adds 9 NUI manager tables not in V2
        4. Document any remaining drift; resolve by patching V3 (canonical) only
      Acceptance: schema_and_data_migration.md "Section 6 Migration Classification" matches actual diff; zero unexpected drift
      Files: postgres/init/*.sql

- [ ] **C2** `Schema` — **Add chat_id_store + telegram-relay tables to V3 schema if not already present**
      Priority: P1 | Effort: S | Phase: 1
      Current State: V2 `ops/telegram-relay/chat_id_store.py` writes to a SQLite file. V3 should consolidate into PG.
      Target State: New migration `28_telegram_relay_tables.sql` adds `chat_id_store`, `notification_log`, `mute_state`, `rate_limit_buckets` tables with proper permissions.
      Steps:
        1. Read chat_id_store.py to understand schema
        2. Read pg_subscriber.py to understand `notification_log` writes
        3. Create `postgres/init/28_telegram_relay_tables.sql` + rollback
      Acceptance: Telegram relay can persist chat IDs and notification log to V3 PG
      Depends on: B1.4 (relay port)

- [ ] **C3** `Migration` — **Execute V2 → V3 historical data migration**
      Priority: P1 | Effort: M (1 day including verification) | Phase: 5
      Spec: `MIGRATION/schema_audit/schema_and_data_migration.md` Sections 7–10 (cutover procedure)
      Pre-condition: Sprints 0–3 complete; V3 has full feature parity except live data
      Steps (high level — see audit doc for full procedure):
        1. Stop all 4 V3 strategy containers (and pause V2 strategies)
        2. Stop V2 telegram/health/data-updater (no new writes)
        3. `pg_dump --data-only --table=candles --table=candles_5m --table=funding_rates ... ` from V2 PG
        4. Restore into V3 PG (handle TimescaleDB → BRIN conversion for the 3 hypertable cases)
        5. Run verification queries (row counts, date ranges match)
        6. Restart V3 strategies
        7. Stop V2 stack permanently after 24h soak
      Acceptance: V3 PG row counts match V2 within ±1% for all 41 IDENTICAL_SCHEMA tables; no strategy reports a data gap on startup
      Depends on: A1–A6, B1–B4, D1, E1–E5
      Rollback: Restart V2 stack; V3 reverts to its own data — see audit doc Section 9
      Estimated downtime: 90–160 min per audit (2026-04-25 schema_audit)

---

## Section D — Strategy Code Consolidation

- [ ] **D1** `Decision` — **Decide: bundle strategies into V3 vs keep `Nautilus_Strategies` as separate repo**
      Priority: P0 | Effort: S (decision + execution) | Phase: 1
      Context: For a "real-world deployable" V3, strategy code must be installable. Two paths:
        - **Option A — Bundle**: Copy `/home/neelesh/Nautilus_Strategies/strategies/` into `NT-V3/strategies/` and treat NT-V3 as the unified repo. Pros: single-repo install. Cons: strategy IP coupled to platform.
        - **Option B — Separate**: Document `Nautilus_Strategies` as an external dependency; users provide their own strategies via `STRATEGIES_DIR` env var. Pros: clean separation; competing strategy authors can ship strategies separately. Cons: real-world users need to install two repos.
      Recommendation: **Option A** for first ship (bundle). Easier to install, single source of truth. Can split later.
      Decision required from user. Default below assumes Option A.
      Acceptance: Decision recorded in `MIGRATION/checklists/MASTER_CHECKLIST.md` and execution proceeds.

- [ ] **D2** `Port-From-V2` — **Bundle strategies into V3 (assuming D1 = Option A)**
      Priority: P1 | Effort: M (1 day) | Phase: 1
      Source: `/home/neelesh/Nautilus_Strategies/strategies/{S1,S6,S11,strategy_league,shared,_template}/` + `run.py`
      Target: `NT-V3/strategies/`
      Steps:
        1. Confirm `Nautilus_Strategies` is the canonical strategy repo (per memory: "source of truth")
        2. Copy strategies tree to `NT-V3/strategies/`; preserve git history via subtree merge if desired
        3. Move `strategy_actor/shared/` symlink/import path to `strategies/shared/` for unified layout (or alias)
        4. Update docker-compose.yml mounts: `./strategies:/app/strategies:ro` (depends on A2)
        5. Verify all 4 live strategies still launch and trade
      Acceptance: Fresh checkout of NT-V3 contains all strategy code; live strategies trade unchanged
      Depends on: A2, D1=A
      Rollback: Revert mount changes; re-mount external `Nautilus_Strategies`

---

## Section E — Operational Scripts & Lifecycle

Spec: `MIGRATION/component_audits/03_ops_scripts_migrations.md` Section A

- [ ] **E1** `Port-From-V2` — **Port `setup_secrets.sh` (rewrite as `init-secrets.sh` extension)**
      Priority: P0 | Effort: S | Phase: 1
      Current State: V3 has `scripts/init-secrets.sh` (basic). V2 has interactive `setup_secrets.sh` covering CMC, CoinGecko, Telegram, PG creds, NUI password, Binance API.
      Target State: `init-secrets.sh` prompts for ALL secrets needed by full V3 stack: pg_user, pg_password, pg_dsn, pg_marketdata_dsn, pg_strategy_dsn, trading_ops_dsn, nautilus_ui_password, nautilus_ui_secret, telegram_bot_token, telegram_chat_id, cmc_api_key, cg_api_key, binance_demo_api_key, binance_demo_api_secret, binance_live_api_key, binance_live_api_secret
      Steps:
        1. Read V2's setup_secrets.sh
        2. Extend V3's init-secrets.sh with all missing prompts (with sensible defaults / skip options for optional secrets)
        3. Set 0600 perms on all generated secret files
        4. Make script idempotent (don't overwrite existing secrets without `--force`)
      Files: scripts/init-secrets.sh
      Acceptance: Fresh user runs `./scripts/init-secrets.sh`, answers prompts, V3 stack starts cleanly

- [ ] **E2** `Port-From-V2` — **Port `start_stack.sh` / `stop.sh` (already mostly present)**
      Priority: P1 | Effort: S | Phase: 1
      Current: V3 has `scripts/start.sh`, `stop.sh`, `bootstrap.sh`. V2 has `system_start.sh`, `start_stack.sh`, `start_dev_stack.sh`, `strategy_start.sh`, `emergency_restart.sh`.
      Target: Consolidate into V3's existing scripts/, parameterize, document each.
      Steps:
        1. Compare V2 vs V3 startup logic; ensure V3 covers: network creation, volume creation, secret permission enforcement, image build, compose up, healthcheck wait
        2. Add `scripts/emergency-restart.sh` (graceful SIGTERM → 30s flush → restart)
        3. Add `scripts/strategy.sh start|stop|restart <strategy_id>` for individual strategy lifecycle
      Acceptance: All V2 lifecycle workflows reproducible in V3

- [ ] **E3** `Port-From-V2` — **Port `watchdog.sh` (cron monitoring)**
      Priority: P1 | Effort: S | Phase: 1
      Source: `ops/scripts/watchdog.sh` (5-min cron checks 9 expected containers)
      Target: `NT-V3/scripts/watchdog.sh`
      Steps:
        1. Replace hardcoded path in cron header with `${V3_ROOT:-$(dirname "$0")/..}`
        2. Make container list config-driven (`WATCHDOG_CONTAINERS` env var)
        3. Document cron install: `*/5 * * * * V3_ROOT=/path/to/NT-V3 bash $V3_ROOT/scripts/watchdog.sh`
      Acceptance: Cron-installed watchdog detects induced container kill within 5 min

- [ ] **E4** `Port-From-V2` — **Port `c4_daily_health.sh` (DBA reporting)**
      Priority: P1 | Effort: S | Phase: 1
      Source: `ops/scripts/c4_daily_health.sh`
      Target: `NT-V3/scripts/daily-health.sh`

- [ ] **E5** `Port-From-V2` — **Port `security_audit.sh`**
      Priority: P1 | Effort: S | Phase: 1
      Source: `ops/scripts/security_audit.sh` (checks non-root user, read-only rootfs, cap_drop, secret perms)
      Target: `NT-V3/scripts/security-audit.sh`

- [ ] **E6** `Port-From-V2` — **Port `verify_strategy_liveness.py`**
      Priority: P1 | Effort: S | Phase: 1
      Target: `NT-V3/scripts/verify-strategy-liveness.py`

- [ ] **E7** `Port-From-V2` — **Port `backup.sh` (PG backup)**
      Priority: P2 | Effort: S | Phase: 1
      Source: `ops/postgresql/backup.sh` (cron-triggered pg_dump → gzip → 7-day retention)
      Target: `NT-V3/scripts/backup.sh` (parameterize all paths)

- [ ] **E8** `Add` — **New: `restore_backup.sh`**
      Priority: P2 | Effort: S | Phase: 1
      Target: `NT-V3/scripts/restore.sh` (interactive: prompt for backup file, validate, stop containers, pg_restore, restart)

- [ ] **E9** `Port-From-V2` — **Port `cron_wrapper.sh` (failure logging)**
      Priority: P2 | Effort: S | Phase: 1

---

## Section F — Backend Audit Fixes

- [ ] **F1** `Fix` — **`/api/v1/health` returns 404** — duplicate of A6 (consolidated there)
- [ ] **F2** `Fix` — **Audit V3 manager.py for any remaining SQLite references**
      Priority: P1 | Effort: S | Phase: 2
      Steps: `grep -n 'sqlite\|SQLite\|\.sqlite' /home/neelesh/NT-V3/nui/manager/*.py` — confirm only doc strings remain
- [ ] **F3** `Add` — **Add `/api/v1/admin/migration_status` endpoint**
      Priority: P1 | Effort: S | Phase: 2
      Reports schema migration log + V2→V3 data migration status
- [ ] **F4** `Fix` — **Bare `except` audit in manager.py + sdk/**
      Priority: P1 | Effort: S | Phase: 2
      `grep -nE 'except:|except Exception:' /home/neelesh/NT-V3/nui/**/*.py` — replace with specific exceptions and full traceback logging per "Security Standards"
- [ ] **F5** `Fix` — **Background worker audit**
      Priority: P2 | Effort: S | Phase: 2
      My grep returned empty for `threading.Thread|asyncio.create_task|@app.on_event` in manager.py — strange. Confirm SSE broadcaster, log poller, equity poller actually start. Verify against V2's worker list.

---

## Section G — Frontend / UI Fixes

- [ ] **G1** `Fix` — **Frontend auth flow** — duplicate of A3 (consolidated there)
- [ ] **G2** `UI` — **Verify recent bugfixes hold (sparkline NaN, AlertBanner, 502)**
      Priority: P1 | Effort: S | Phase: 3
      Per session memory: bugs fixed today (5681–5701). Run regression: load dashboard with empty data, with full data, hit each panel.
- [ ] **G3** `UI` — **SSE event handler completeness**
      Priority: P1 | Effort: S | Phase: 3
      Backend emits via `_broadcast_sse(event_type, payload)` (manager.py:186). Audit every event_type emitted by backend; confirm frontend has handler for each. List event types via `grep -n '_broadcast_sse' nui/manager/*.py`.
- [ ] **G4** `UI` — **Dark mode flicker / asset loading edge cases**
      Priority: P2 | Effort: S | Phase: 3
      Per session memory: dark fallback CSS implemented today. Verify on all routes.

---

## Section H — Schema & Migration Tooling

- [ ] **H1** `Schema` — **Port V2 schema rollback scripts**
      Priority: P1 | Effort: S | Phase: 1
      Source: `ops/postgresql/rollback/{17,18,20,21,22,23}.rollback.sql`
      Target: `NT-V3/postgres/rollback/` (new dir; create rollbacks for all 27 forward migrations)
- [ ] **H2** `Port-From-V2` — **Port C2/C3 backfill scripts**
      Priority: P1 | Effort: S | Phase: 1
      Source: `ops/migrations/{C2_backfill_market_data,C3_backfill_trading_state}.py`
      Target: `NT-V3/scripts/migrations/`
- [ ] **H3** `Add` — **Schema migration runner**
      Priority: P2 | Effort: S | Phase: 1
      Target: `NT-V3/scripts/migrate-schema.sh` — applies init/*.sql in order, tracks state in `migration_log` table
- [ ] **H4** `Add` — **`migrate-v2-data.sh` (the C3 cutover script)**
      Priority: P2 | Effort: M | Phase: 5
      Target: `NT-V3/scripts/migrate-v2-data.sh` — wraps the audit's Section 7 cutover procedure

---

## Section I — Documentation & Installer

- [ ] **I1** `Add` — **Polish `installer/install.sh` for real-world users**
      Priority: P1 | Effort: M | Phase: 1
      Current: V3 has `installer/install.sh`, `linux-debian.sh`, `linux-fedora.sh`, `macos.sh`. Audit each for assumptions (e.g., docker installed, port availability).
      Target: One-command install on a clean Ubuntu 22.04 / Debian 12 / Fedora 40 / macOS 14 host: clones repo, runs init-secrets, runs init-db, starts stack, opens dashboard.
      Acceptance: `curl -sSL https://example.com/install.sh | bash` provisions a working V3 instance on a fresh VPS
- [ ] **I2** `Add` — **Update README.md for production users**
      Priority: P1 | Effort: S | Phase: 1
      Sections: prerequisites, install, configure, run, secure, monitor, backup, upgrade, troubleshoot
- [ ] **I3** `Add` — **Update DEPLOYMENT.md with full ops procedures**
      Priority: P2 | Effort: S | Phase: 1
- [ ] **I4** `Add` — **Add CONFIGURATION.md (every env var + secret documented)**
      Priority: P2 | Effort: S | Phase: 1
- [ ] **I5** `Cleanup` — **Remove `docs/nautilus_core_docs/` from repo (vendored upstream docs)**
      Priority: P2 | Effort: S | Phase: 1
      342KB of vendored upstream docs; serve via link instead. Reduces repo size and noise.

---

## Section J — Test Suite Expansion

- [ ] **J1** `Add` — **Expand backend test suite**
      Priority: P1 | Effort: M | Phase: 2
      Current: 3 tests. Add: per-endpoint smoke tests (60+ endpoints), auth flow E2E, SSE round-trip, PG migration smoke
- [ ] **J2** `Add` — **Frontend smoke tests (playwright)**
      Priority: P2 | Effort: M | Phase: 3
      Login → dashboard renders → all panels populate → at least one trade visible → SSE update animates
- [ ] **J3** `Add` — **Telegram-relay test port**
      Priority: P2 | Effort: S | Phase: 1
      Source: `ops/telegram-relay/tests/`
- [ ] **J4** `Cleanup` — **CI integration**
      Priority: P3 | Effort: M | Phase: 1
      GitHub Actions workflow: lint, test, docker build, smoke test against ephemeral compose stack

---

## Section K — Cutover & Decommission

- [ ] **K1** `Add` — **Pre-cutover verification report**
      Priority: P1 | Effort: S | Phase: 5
      Run a full feature checklist: every V2 feature reachable in V3, every endpoint returning 200 with auth, every alert firing in tests
- [ ] **K2** `Migration` — **Execute data migration** — duplicate of C3 (consolidated there)
- [ ] **K3** `Add` — **Run V3 standalone for 72-hour soak**
      Priority: P1 | Effort: 3 days (mostly waiting) | Phase: 5
      Stop V2 (after data migration). Run V3 alone. Watch every alert channel + manually verify daily.
- [ ] **K4** `Remove` — **Stop and remove V2 containers**
      Priority: P0 | Effort: S | Phase: 5
      Stop all V2 services after K3 passes
- [ ] **K5** `Remove` — **Archive V2 repo**
      Priority: P1 | Effort: S | Phase: 5
      Tag V2 final commit, push, mark repo archived. Document V2's location in V3's README as historical reference.

---

## Definition of Complete

V3 is complete when:

- [ ] Section A all checked → V3 boots on a fresh machine with zero `/home/neelesh/` references
- [ ] Section B all checked → telegram, health, data services run from V3 with full V2 feature set
- [ ] Section C all checked → V2 historical data migrated into V3 with row count parity
- [ ] Section D all checked → strategies bundled or properly externalized (per D1 decision)
- [ ] Section E all checked → all V2 ops scripts have V3 equivalents
- [ ] Section F all checked → backend audit findings fixed
- [ ] Section G all checked → frontend audit findings fixed
- [ ] Section H all checked → schema migration tooling complete
- [ ] Section I all checked → installer, README, DEPLOYMENT, CONFIGURATION, USER_GUIDE all production-grade
- [ ] Section J all checked → test suite covers all endpoints, frontend, ops
- [ ] Section K all checked → V2 decommissioned; V3 standalone for 72h soak with no incidents
- [ ] `grep -r '/home/neelesh' /home/neelesh/NT-V3 --exclude-dir=nautilus_core --exclude-dir=docs --exclude-dir=.git --exclude-dir=MIGRATION` returns zero hits
- [ ] Fresh clone + `./installer/install.sh` on a fresh VPS produces a working V3 instance with sample config in <30 min
- [ ] `pytest /home/neelesh/NT-V3/tests/` passes 100%
- [ ] All 51 checklist items marked `[x]` with commit hash

---

## Risk Register

| Risk | Mitigation |
|------|-----------|
| Data migration corrupts V2 data | V2 PG data dir is bind-mounted; pg_dump is read-only; rollback = restart V2 stack |
| Telegram bot port breaks live alerts | Run V2 + V3 telegram in parallel for 24h before cutover; compare alert volumes |
| Docker socket proxy adds attack surface | Use `tecnativa/docker-socket-proxy` with READ_ONLY=1 + minimum capabilities |
| Schema rollback not tested | Section H1 must include a tested rollback for every forward migration before production |
| Strategy code drift between Nautilus_Strategies and bundled copy | Decision D1 + lock to a specific Nautilus_Strategies SHA in the V3 commit message |
| Real-world users on different OS/arch | Section I install scripts cover Debian/Fedora/macOS; document Docker requirement |

---

## Open Questions for User

1. **D1 — bundle strategies into V3?** Default: Option A (bundle). Confirm or override.
2. **B4 — docker-socket-proxy: read-only mode?** Default: READ_ONLY=1 (CONTAINERS=1, INFO=1, EXEC=0, POST=0). Strategy lifecycle (start/stop) would then go through the manager API + commands_writer, not direct docker. Confirm.
3. **A1 — Binance demo + live API key co-existence?** V3 currently only has demo secrets. Real-world users will want both. Add `BINANCE_MODE={demo,live}` switch?
4. **K3 — soak duration?** Default: 72h. Some shops want 7 days. Confirm.
5. **I1 — install delivery mechanism?** Local install only (clone+install.sh) or also published Docker image / Homebrew formula / .deb package?
