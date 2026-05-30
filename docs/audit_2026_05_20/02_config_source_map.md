# 02 — Config Source Map (Phase 0, Agent A1e)

**Scope:** `/home/neelesh/NT-V3/` and `/home/neelesh/Nautilus_Strategies/`.
**Mode:** Read-only. All file:line citations are unmodified at audit time
(2026-05-20).
**Purpose:** Feed the Change-Amplification headline metric — count every
place that must be touched to make behavior changes, especially "add one
strategy."

The user complaint we are sizing: *"too many small scattered components,
too many places to touch to add a strategy."*

---

## 1. Stated canonical source-of-truth (per the README/contract docs)

Two documents declare what "should" be authoritative:

- `strategies.d/README.md` lines 1-10 — platform claim: the platform has
  "**zero strategy services**" and strategies are pure plugins. The
  *overlay file* is the single artifact an operator adds.

  ```
  strategies.d/ — strategy plugin overlays
  ...
  The platform itself ships with zero strategy services. Strategies are
  plugins that you, the operator, plug in here.
  ```

- `strategies/run.py:5-17` — strategy claim: each strategy is **two**
  files — a Python module plus a YAML config with 3 runner fields.

  ```
  ONE runner for ALL NautilusTrader strategies. Each strategy is defined by:
    1. A Python module (.py) with a Strategy subclass + StrategyConfig
    2. A YAML config file with 3 runner fields + all strategy params
  ```

**Audit verdict (refuted below in §4 and §5):** adding one strategy
touches **≥9 distinct config sources**, not 1 overlay + 1 module + 1 YAML.

---

## 2. Per-category enumeration of config sources

### 2.1 YAML files (NT-V3 — platform side)

| # | Path | Format | Controls | Loader (path:line) |
|---|------|--------|----------|--------------------|
| 1 | `/home/neelesh/NT-V3/docker-compose.yml` | YAML (compose v2) | Platform services: postgres, manager, redis, telegram-relay, health-monitor, binance-data-updater, cdc-translator, docker-socket-proxy, backup-scheduler. Defines networks, secrets enumeration, volumes. | Docker Engine (compose interpreter); auto-loaded by `scripts/start.sh:50-67`. |
| 2 | `/home/neelesh/NT-V3/docker-compose.prod.yml` | YAML | Production overlay: swaps every `build:` for GHCR `image:` reference, requires `GHCR_OWNER` + `NT_V3_VERSION`. | Docker Engine; opt-in via `-f docker-compose.prod.yml` (no script auto-includes this — operator-driven). |
| 3 | `/home/neelesh/NT-V3/docker-compose.dev.yml` | YAML | Dev-mode: manager only, no postgres (SQLite fallback), source bind-mounted, DEBUG log level. | `docker compose -f docker-compose.dev.yml up --build` (per file header lines 7-9). |
| 4 | `/home/neelesh/NT-V3/strategies.d/<name>.yml` (10 in tree: at-v11-ho, ns4dca-ctl, s1-vd, s1-vd-v12-bidir, s2-zvwap-strategy, s3-machete-v8b, s4-ralli-v1, s5-elliot-v5ho-30m, s7-visiondonchand, s8-elliotv5ho-5m) | YAML (compose overlay) | Per-strategy container: image, name, mounts, env vars, secrets, healthcheck, resource limits, labels. Drives `--config` arg passed to `run.py`. | Auto-included by `scripts/start.sh:60-67`, `scripts/stop.sh:13`, `scripts/restore.sh:54`, `scripts/emergency-restart.sh:39` (one glob each — divergent loader sites). |
| 5 | `/home/neelesh/NT-V3/strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example` | YAML | Copy-paste skeleton. Not loaded at runtime. | Operator (manual). |
| 6 | `/home/neelesh/NT-V3/.github/workflows/release.yml`, `ci.yml` | YAML (GH Actions) | Build pipeline. | GitHub runners. |
| 7 | `/home/neelesh/NT-V3/.coderabbit.yaml` | YAML | PR-review automation. | CodeRabbit external service. |

### 2.2 YAML files (Nautilus_Strategies — strategy side)

| # | Path | Format | Controls | Loader (path:line) |
|---|------|--------|----------|--------------------|
| 8 | `strategies/<Sxx>/<Sxx_*_Binance>/strategy_config.yaml` (or `*_nt_config.yaml`, `*_nt_futures_config.yaml`) — 13 active YAMLs across S1..S8/S11 | YAML | Per-strategy runtime params: `strategy_path`, `config_path`, `account`, `nt.*` (oms_type, capabilities, exec_engine, risk_engine, message_bus, adapter, data_engine, portfolio), `symbol_map`, `strategy.*` (universe, dry_run, all signal params + gate toggles + thresholds), `nui.*` (db_path, strategy_id, display_name, version, heartbeat). | `strategies/run.py:1745-1747` (`yaml.safe_load(f)`); strategy dir then auto-added to sys.path at `run.py:1754-1756`. Also loaded a **second time** by Telegram relay at `ops/telegram-relay/queries.py:559-560` (independent reload of the same YAMLs from `/app/configs`). |
| 9 | `strategies/_template/config.yaml`, `strategies/demo_strategy/strategy_config.yaml` | YAML | Canonical templates (per `MEMORY.md` note about demo_strategy/). Not started by overlays today. | None (template-only). |
| 10 | `strategies/.coderabbit.yaml` | YAML | PR-review automation. | CodeRabbit external service. |

### 2.3 `.env` / `.envrc`

| # | Path | Format | Controls | Loader |
|---|------|--------|----------|--------|
| 11 | `/home/neelesh/NT-V3/.env` | KEY=VAL | Operator-supplied runtime: `STRATEGIES_DIR` (mandatory; mount source for every strategy container), `BINANCE_MODE` (controls which secret file is mounted in every overlay via `${BINANCE_MODE:-demo}` interpolation in `strategies.d/*.yml`), `NT_V3_MANAGER_HOST_BIND`, `NT_V3_POSTGRES_HOST_BIND`, `NT_V3_POSTGRES_PORT`, `NT_V3_DEV_PORT`, `NAUTILUS_UI_ACCESS_TTL_S`, `NAUTILUS_UI_REFRESH_TTL_S`, `LOG_LEVEL`, `NT_CORE_UPGRADE_TARGET`, `NT_V3_RUNNER_IMAGE`. | Docker Compose env-var interpolation (every compose+overlay); `scripts/preflight.sh:99-101` (gates on `STRATEGIES_DIR`). |
| 12 | `/home/neelesh/NT-V3/.env.example` | KEY=VAL (template) | Copy-paste skeleton with the same keys as `.env`. | None (template-only). |

### 2.4 Docker secrets (a third config plane)

| # | Path | Format | Controls | Loader |
|---|------|--------|----------|--------|
| 13 | `/home/neelesh/NT-V3/secrets/*.secret` (16 files: binance_demo_api_key, binance_demo_api_secret, binance_live_api_key, binance_live_api_secret, cg_api_key, cmc_api_key, nautilus_ui_password, nautilus_ui_secret, pg_dsn, pg_marketdata_dsn, pg_password, pg_strategy_dsn, telegram_bot_token, telegram_chat_id, telegram_token, trading_ops_dsn) | Plaintext file | Credentials + DSNs. **Required by every strategy overlay (5+ secrets minimum)** + manager + relay + scheduler. Each secret has to be (a) declared in `docker-compose.yml:48-91` `secrets:` block, (b) referenced in *every* overlay's `secrets:` list, (c) read by Python code via `os.environ["…_FILE"]` or `/run/secrets/<name>`. | `scripts/init-secrets.sh` generates; `nui/manager/db.py:40-43`, `nui/manager/auth.py:29-32,54-66`, `nui/manager/pg_endpoints.py:298-300`, `nui/manager/upnl_stream.py:125-136`, `strategies/run.py:956-981` (`_read_secret`), `strategies/shared/environment_loader.py:87-94` (`SECRETS` dict — canonical, but parallel to the compose declaration), `strategies/shared/environment_loader.py:99-102` (`LEGACY_SECRETS` — yet another fallback layer). |

### 2.5 Dockerfiles (build-time config)

| # | Path | What it controls |
|---|------|------------------|
| 14 | `runner/Dockerfile` | Strategy runner image — base image, deps, copies `nui/sdk`, etc. |
| 15 | `runner/Dockerfile.ntcore-wheel` | Alternate build path (wheel-based). |
| 16 | `nui/manager/Dockerfile` | Manager image. |
| 17 | `postgres/Dockerfile` | Custom PG image with extensions. |
| 18 | `postgres/scheduler/Dockerfile` | Backup scheduler. |
| 19 | `ops/binance-data-updater/Dockerfile` | Data updater. |
| 20 | `ops/health-monitor/Dockerfile` | Health monitor. |
| 21 | `ops/telegram-relay/Dockerfile` | Relay + healthcheck inlined as a here-script (Dockerfile:30). |
| 22 | `services/cdc-translator/Dockerfile` | CDC translator. |

### 2.6 PostgreSQL init / migration files (schema-as-config + seed rows)

Listed by table that holds runtime / per-strategy data:

| # | Path:line | Table | What it stores |
|---|-----------|-------|----------------|
| 23 | `postgres/init/27_manager_tables.sql:20-35` | `strategies` | Per-strategy registry row: `id`, `display_name`, `version`, `status`, `mode`, `venue`, `initial_equity`, `equity_peak`, `last_heartbeat`, `registered_at`, `poll_interval_s`, `data_interval_s`. UPSERTed at runtime by `nui/sdk/client.py:432-455`. |
| 24 | `postgres/init/27_manager_tables.sql:51-57` | `metadata` | Free-form `(strategy_id, key, value)` per-strategy KV. |
| 25 | `postgres/init/01_schema.sql:89-98` | `capital_pool_config` | Capital-pool-level operating limits. Seeded by `03_capital_pool_seed.sql:15`. |
| 26 | `postgres/init/11_trading_ops_schema.sql:92-100` | `strategy_state` | Per-strategy persisted state blob. |
| 27 | `postgres/init/11_trading_ops_schema.sql:12-36` | `live_trades` | **Doubles as universe source** — `_pg_claim_symbols_for_strategy` at `strategies/run.py:479-590` rebuilds the reconciliation universe from open + recently-closed rows here. Universe is therefore partly YAML-declared and partly PG-discovered (see §4 row "universe"). |
| 28 | `postgres/init/14_event_system.sql:20-33` | `strategy_events` | Event sink (referenced by RBAC in `23_strategy_events_permissions.sql`). |
| 29 | `postgres/init/14_event_system.sql:81-…` | `risk_state` | Per-strategy risk state. |
| 30 | `postgres/init/02_permissions.sql`, `02a_pgbackrest_role.sql`, `23_strategy_events_permissions.sql` | RBAC roles | Strategy DB user permissions. |
| 31 | `postgres/init/{10,06,12-22,24-36}_*.sql` (33 init files total) | many | Marketdata candles, instruments, market_caps, funding_rates, reconciliation_log, order_events, position_snapshots, etc. — read by both strategies and manager. |

### 2.7 Default constants in code (dataclasses + module-level dicts)

| # | Path:line | Format | Default for | Overlap with |
|---|-----------|--------|-------------|--------------|
| 32 | `strategies/S2/.../ZvwapStrategy_NT.py:165-229` (`ZvwapStrategyConfig`) | `StrategyConfig`, frozen msgspec.Struct | Every S2 param: `startup_bars=168`, `stoploss=0.39`, `g1_enabled=False`, `min_daily_notional_usdt=5_000_000.0`, `daily_kill_threshold=0.08`, `position_id_prefix="S2-ZVWAP-"`, etc. | Same names re-declared (and re-defaulted) in `strategies/S2/.../strategy_config.yaml:65-115`. YAML wins via `_build_strategy_config_dict` at `run.py:622-673`. |
| 33 | `strategies/S3/.../MacheteV8b_NT.py:90-…` (`MacheteV8bConfig`) | StrategyConfig frozen | S3 params + gate toggles. | `strategies/S3/.../strategy_config.yaml`. |
| 34 | `strategies/S5/S5_ElliotV5HO_30m_Binance/core/config.py:1-50` (`ElliotV5HO_30m_NTConfig`) | `@dataclass` + StrategyConfig | S5 params; explicitly says "Defaults match SLBT verbatim". | `strategies/S5/.../strategy_config.yaml`. |
| 35 | `strategies/S4/.../core/config.py`, `strategies/S11/.../core/config.py`, `Copy_config.py` | dataclass/StrategyConfig | Per-strategy. | Matching YAML. |
| 36 | `strategies/S7/.../VisionDonchianChand_NT.py:95-…` (`VisionDonchianV1_2_Chand_NTConfig`) | StrategyConfig frozen | S7 params. | `strategies/S7/.../strategy_config.yaml`. |
| 37 | `strategies/S8/.../ElliotV5HO_5m_NT.py:102-…` (`ElliotV5HOConfig`) | StrategyConfig frozen | S8 params. | `strategies/S8/.../strategy_config.yaml`. |
| 38 | `strategies/shared/environment_loader.py:59-149` | module-level dicts (`BINANCE_ENVS`, `SECRETS`, `LEGACY_SECRETS`, `ENV_VARS`, `DEFAULTS`, `SYMBOL_TEMPLATES`) | Cross-strategy defaults (heartbeat 3m, batch 50, healthcheck 900s, UPnL 5000ms, all 6 Binance URLs by mode). | Overlaps `.env` (`BINANCE_MODE` selects which `BINANCE_ENVS` row is used) AND every per-strategy YAML's `nui.heartbeat_interval_m`/`upnl_stream_interval_ms`. |
| 39 | `strategies/shared/futures_risk.py:139-141` | module constants | `_DEFAULT_BASE_URL`, `_DEFAULT_TIMEOUT_S=10`, `_DEFAULT_MAX_RETRIES=3` for the Binance signed-REST helper. | Overlaps `BINANCE_ENVS` in `environment_loader.py` — two parallel sources for the same URL. |
| 40 | `strategies/shared/signing.py:51,139` | module constant | `_DEFAULT_RECV_WINDOW_MS=10000`. | `MEMORY.md` notes this entire file is scheduled for retirement (`feedback_pg_dsn_resolution.md` + signing-unification plan). |
| 41 | `strategies/run.py:73-149` | module-level `frozenset`s | **Whitelists** of allowed YAML keys per `nt.*` section (`_ALLOWED_NT_CAPABILITIES`, `_ALLOWED_EXEC_ENGINE_KEYS`, `_ALLOWED_RISK_ENGINE_KEYS`, `_ALLOWED_ADAPTER_KEYS`, `_ALLOWED_MESSAGE_BUS_KEYS`, `_ALLOWED_DATA_ENGINE_KEYS`). | Itself a config-of-config: changes to NT-core's `LiveExecEngineConfig` must be mirrored here or the YAML is rejected. |
| 42 | `nui/manager/manager.py:655-657,714,1176,3399,4154,4209,4576` etc. | inline `os.environ.get(..., default)` calls | Redis host/port, BTC symbol, NUI CORS, live-trade stale threshold, Docker host, compose project. **~30+ env-var defaults scattered across `nui/manager/*.py`.** | Overlaps `.env` (operator may or may not export them; defaults take effect silently otherwise). |
| 43 | `nui/manager/pg_endpoints.py:51-52,166-167` | `os.environ.get("NAUTILUS_UI_PG_POOL_MAX", "32")` etc. | PG pool sizing. | Same as above. |
| 44 | `services/cdc-translator/translator.py:31-53`, `pg.py:36-66`, `encoding.py:23` | `os.environ.get` defaults | Redis host, consumer group, batch size, lag-alert threshold, poison-retry limit, encoding. | Operator override via overlay `environment:`; otherwise defaults bake in. |

### 2.8 Hard-coded registries / factory dicts

| # | Path:line | Pattern | Notes |
|---|-----------|---------|-------|
| 45 | `docker-compose.yml:591` | `HEALTH_MONITOR_CONTAINERS: "nt-v3-postgres,nt-v3-manager,nt-v3-binance-data-updater,nt-v3-docker-socket-proxy,nt-v3-redis,nt-v3-cdc-translator,nt-v3-backup-scheduler"` | **Explicit static list** of containers the health monitor watches. Adding a strategy container does **not** append here automatically — the health monitor relies on label-based discovery for strategies, but platform containers are hard-coded. |
| 46 | `strategies/run.py:73-149` | `_ALLOWED_*` frozensets | Effectively the registry of valid YAML key vocabulary. |
| 47 | `strategies/shared/environment_loader.py:59-149` | per-environment dicts | Implicit registry: every supported mode/account/symbol-template combination. |
| 48 | `nui/manager/manager.py:239,1194,1322,…` (≥18 SELECTs from `strategies` table) + `nui/sdk/client.py:432-455` (the only INSERT/UPSERT) | dynamic SQL registry | The PG `strategies` table is the runtime registry. Rows materialise when each strategy's `client.register()` runs. |

### 2.9 Python entry points / `pyproject.toml`

| # | Path | Notes |
|---|------|-------|
| 49 | `nautilus_core/pyproject.toml`, `nautilus_core/python/pyproject.toml`, `nautilus_core/Cargo.toml`, `nautilus_core/crates/Cargo.toml`, `nautilus_core/rust-toolchain.toml`, `nautilus_core/clippy.toml`, `nautilus_core/.taplo.toml`, `nautilus_core/deny.toml`, `nautilus_core/.typos.toml`, `nautilus_core/.codecov.yml`, `nautilus_core/.yamllint.yaml`, `nautilus_core/osv-scanner.toml`, `nautilus_core/version.json`, `nautilus_core/rustfmt.toml`, `nautilus_core/.docker/docker-compose.yml`, `nautilus_core/.config/nextest.toml`, `nautilus_core/.cargo/audit.toml`, `nautilus_core/.cargo/config.toml`, `nautilus_core/.github/zizmor.yml`, `nautilus_core/.supply-chain/audits.toml`, `nautilus_core/.supply-chain/config.toml`, `nautilus_core/.pre-commit-config.yaml`, `nautilus_core/.env.example` | NT-core vendor tree (vendored — not edited by operator). 23 more config files. |
| 50 | NT-V3 repo root | No `pyproject.toml` or `setup.py`. **There are no Python entry-point registrations** — strategies are loaded by `ImportableStrategyConfig` via `strategy_path: "Module:Class"` strings in YAML (`run.py:14`), not via setuptools entry points. |
| 51 | Nautilus_Strategies repo root | Same — no setup.py, no pyproject.toml. Pure source-mount via `STRATEGIES_DIR` bind. |

### 2.10 Shell-script config (additional fan-out)

| # | Path:line | Notes |
|---|-----------|-------|
| 52 | `scripts/start.sh:50-67` | Iterates `strategies.d/*.yml` and `docker compose -f` each. |
| 53 | `scripts/stop.sh:13`, `scripts/restore.sh:54`, `scripts/emergency-restart.sh:39` | Three independent re-implementations of the same glob — each could drift. |
| 54 | `scripts/preflight.sh:89-101` | Gates `STRATEGIES_DIR` + overlay count. Independent validator. |
| 55 | `Makefile` | `.PHONY: bootstrap install secrets preflight up down restart dev dev-down build build-frontend test validate logs logs-pg ps shell psql` — convenience wrappers around the scripts. |

---

## 3. "Same concern, multiple sources" overlap table

Each row below is one operational concern. Columns list every source that
contributes to it.

| Concern | Source 1 | Source 2 | Source 3 | Source 4 | Source 5 | Resolution rule (who wins) |
|---------|----------|----------|----------|----------|----------|----------------------------|
| **Per-strategy parameters (e.g. `stoploss`)** | YAML at `strategies/S2/.../strategy_config.yaml:65-115` (`stoploss: 0.39`) | Code default at `strategies/S2/.../ZvwapStrategy_NT.py:179` (`stoploss: float = 0.39`) | (For gate flags, also `strategies/shared/sl_gate_mixin.py:31-35` reads `self.cfg.<gate>_enabled` — depends on YAML reaching the frozen msgspec dataclass) | — | — | YAML overrides code default. `run.py:622-673` (`_build_strategy_config_dict`) builds the dict; `ImportableStrategyConfig` hydrates `StrategyConfig` from it. Risk: dataclass defaults silently take effect if the YAML key is missing or misspelled (no failure). |
| **Strategy registration (a row in PG `strategies`)** | `strategies.d/<name>.yml` (declares container + env `NAUTILUS_UI_STRATEGY_ID`) | `strategies/<Sxx>/.../strategy_config.yaml` `nui.strategy_id`+`nui.display_name`+`nui.version` (lines 117-122 in S2 YAML) | Code constant `nui_strategy_id: str = "s2_zvwap_binance_nt"` in `ZvwapStrategy_NT.py:214` | `nui/sdk/client.py:432-455` UPSERT into `strategies` table at runtime | `postgres/init/27_manager_tables.sql:20-35` CREATE TABLE schema | YAML `nui.strategy_id` flows through `run.py:662` into the config dict → into `self._nui_client.register()` (e.g. `Newstrategy4dcaCTL_NT.py:1886`) → UPSERT. **All three string sources must agree**, or the manager's containers vs PG rows vs healthcheck files diverge. |
| **Binance credentials / mode** | `.env` `BINANCE_MODE=demo` line 12 | `docker-compose.yml:88-91` declares secret sources `binance_demo_api_key`, `binance_live_api_key` (etc.) | `strategies.d/<name>.yml:39-44` per-overlay `secrets: - source: binance_${BINANCE_MODE:-demo}_api_key target: binance_api_key` | `strategies/shared/environment_loader.py:87-102` `SECRETS` + `LEGACY_SECRETS` dicts | `strategies/run.py:956-981` `_read_secret` reader; ALSO `strategies/shared/signing.py` parallel signing path (per `MEMORY.md` retirement plan) | All five must agree. The legacy fallback in `environment_loader.py:99-102` exists precisely because a previous migration drifted between sources. |
| **PG DSN resolution** | `.env` (operator export of `POSTGRES_DSN`) | `secrets/pg_dsn.secret`, `secrets/pg_strategy_dsn.secret`, `secrets/trading_ops_dsn.secret`, `secrets/pg_marketdata_dsn.secret` | `docker-compose.yml:55-66` declares each as a secret | Per-overlay `environment.POSTGRES_DSN_FILE=/run/secrets/pg_dsn` (e.g. `strategies.d/s2-zvwap-strategy.yml:33-34`) | `strategies/run.py:1487-1503` `_read_dsn_from_file_env` + `strategies/shared/universe_discovery.py:read_pg_dsn` + `nui/manager/db.py:40-43` + `nui/manager/pg_endpoints.py:298-300` + `nui/manager/upnl_stream.py:125-136` (≥5 independent loaders, **per** `MEMORY.md:feedback_pg_dsn_resolution.md` — incident already documented) | Loaders return `""` silently on failure → strategies fall back to local socket → crash. `MEMORY.md` already flags this as a recurring incident class. |
| **Universe / symbol set** | YAML `strategy.universe: []` or explicit list (e.g. S11) | `symbol_map:` in same YAML (overrides per-base ticker, e.g. `PEPE: 1000PEPE` in S2 line 49-50) | `strategies/shared/universe_discovery.py:88` PG discovery via `candles`/`candles_5m` table | `strategies/shared/universe_discovery.py:171,258` filters (market_cap, RC1) reading `market_caps` + `instruments` PG tables | `strategies/run.py:479-590` `_pg_claim_symbols_for_strategy` from `live_trades` (ownership rows) → reconciliation universe | `_build_reconciliation_instrument_ids` at `run.py:593-619` unions YAML universe ∪ symbol_map ∪ PG claims (per docstring "exactly: strategy YAML universe (∪ symbol_map) ∪ live PG"). Five distinct inputs collapse into one runtime set. |
| **Health-monitor scope** | `docker-compose.yml:591` static list `HEALTH_MONITOR_CONTAINERS` | Strategy container `labels: nautilus.monitor: "true"` (e.g. `strategies.d/s2-zvwap-strategy.yml:48`) | Per-strategy `healthcheck:` block in each overlay (`s2-zvwap-strategy.yml:65-71`) + per-strategy heartbeat file path baked into strategy code (e.g. `/tmp/zvwap_5m_health` written by S2 every 5m bar) | `strategies/shared/environment_loader.py:134` `healthcheck_path_fmt: "/tmp/{strategy_id}_health"` (canonical template — but each overlay overrides the path literally) | `strategies/shared/environment_loader.py:133` `healthcheck_max_age_s: 900` default | Three independent locations specify the timeout (overlay healthcheck cmd inlines 600s; env_loader DEFAULTS says 900s; strategy code chooses its own staleness threshold). |
| **NUI heartbeat / UPnL stream interval** | `.env` (`NAUTILUS_UI_UPNL_STREAM_ENABLED`, `NAUTILUS_UI_UPNL_SSE_HZ` — manager-side) | Overlay `environment` (per-strategy: not declared today but possible) | YAML `nui.heartbeat_interval_m: 3` + `nui.upnl_stream_enabled: true` (every strategy YAML) | Code default in `strategies/shared/environment_loader.py:130,135` (`heartbeat_interval_min: 3`, `upnl_stream_interval_ms: 5000`) | Code default in `nui/manager/upnl_stream.py:27,32` (manager-side enable + flush Hz) | Strategy YAML `nui.*` flows through `run.py:660-672` into the strategy config; manager side reads `os.environ`. Two independent halves of the same feature, configured in different files. |
| **Container restart / resource limits** | `strategies.d/<name>.yml` `restart`, `deploy.resources.limits.cpus/memory` (lines 56-61 in s2) | `docker-compose.yml` global defaults on platform services | — | — | — | Overlay wins. Each new strategy must redeclare. |
| **Telegram-relay strategy view** | `ops/telegram-relay/queries.py:559-560` independently re-loads strategy YAMLs from `/app/configs` | `strategies/<Sxx>/.../strategy_config.yaml` (the same YAML again) | PG `strategies` table | — | — | Two parsers of the same file, plus PG — three views of one strategy from the relay alone. |
| **"Mode" / dry-run** | `.env` `BINANCE_MODE=demo` | Overlay `environment.STRATEGY_MODE: ${BINANCE_MODE:-demo}` (`s2-zvwap-strategy.yml:35`) | Overlay `command:` flag (`--demo`, `--live`, `--testnet`, `--dry-run` in `s2-zvwap-strategy.yml:19`) | YAML `strategy.dry_run: false` (`s2-zvwap-strategy.yml`/`strategy_config.yaml:54`) | Runtime check `os.environ.get("STRATEGY_MODE", "demo")` (e.g. `strategies/S2/.../ZvwapStrategy_NT.py:726`) | CLI flag wins for venue routing (`run.py:1719-1736`); YAML `dry_run` controls order placement; env var controls strategy-internal behaviour. Three sources can disagree silently (a `--live` flag with `STRATEGY_MODE=demo` set in the environment is internally inconsistent and not validated). |

---

## 4. Counts

### 4.1 Total distinct config sources

Combining categories §2.1–§2.10 and counting **types/locations operators
must reason about** (collapsing per-strategy duplicates into a single
"per-strategy YAML" type but keeping each platform-level file separate):

| Bucket | Count |
|--------|-------|
| Platform compose files | 3 (`docker-compose.yml`, `.dev.yml`, `.prod.yml`) |
| Strategy overlay files (one per live strategy, plus template) | 11 instances of 1 template type |
| Strategy runtime YAMLs (one per strategy, plus templates) | 13 instances of 1 template type (plus 2 template-only) |
| `.env` / `.env.example` | 2 (one used, one template) |
| Docker secrets (file-per-secret) | 16 |
| Dockerfiles (build-time) | 9 (excluding nautilus_core vendor) |
| PG init SQL (schema-as-config + seed rows) | 33 |
| Code-default sites (per-strategy `StrategyConfig` subclass + `core/config.py` + shared dicts) | 9 (7 live strategies × 1 dataclass + `environment_loader.py` + `futures_risk.py`/`signing.py` constants) |
| Inline `os.environ.get(..., default)` defaults | ≥30 across `nui/manager/*.py`, `services/cdc-translator/*.py`, `ops/*/`*.py — each one is an independent default-bearing config site (sampled: 14 in `manager.py` alone, 4 in `pg_endpoints.py`, 7 in `translator.py`, 3 in `upnl_stream.py`, ≥3 in `auth.py`) |
| Shell-script config readers (overlay-glob + preflight) | 5 (`start.sh`, `stop.sh`, `restore.sh`, `emergency-restart.sh`, `preflight.sh`) |
| Makefile | 1 (wraps the above) |
| GitHub Actions workflows | 2 |
| Per-repo `.coderabbit.yaml` | 2 |
| Vendored `nautilus_core` config files | 23 (read-only from operator's POV) |
| Examples / templates (`_template/config.yaml`, `demo_strategy/`, `_TEMPLATE_DO_NOT_RUN.yml.example`) | 3 |
| **Total distinct config source types/files (excluding per-strategy duplicates and vendored NT-core)** | **≈140 files; ≈20 distinct *types* of config plane** |

### 4.2 Distinct sources that contribute to registering ONE strategy

To add one strategy end-to-end, the operator must touch or align all of
the following — every entry is an independently-edited location:

| # | Source | Path | Why |
|---|--------|------|-----|
| 1 | Strategy Python module | `strategies/<Sxx>/.../<Strategy>_NT.py` | The Strategy + StrategyConfig classes themselves (`run.py:14-15`). |
| 2 | StrategyConfig dataclass defaults | same file (e.g. `ZvwapStrategy_NT.py:165-229`) | Frozen msgspec.Struct that hydrates from the YAML — every field must be declared here OR the runner-built dict will be dropped during hydration (per `nui_pg_wiring.py:88-92` comment). |
| 3 | Strategy YAML config | `strategies/<Sxx>/.../strategy_config.yaml` | `strategy_path`, `config_path`, `account`, `nt.*`, `strategy.*`, `symbol_map`, `nui.*`. |
| 4 | Compose overlay | `strategies.d/<name>.yml` | Container, mounts, env, secrets, healthcheck, labels, resources. |
| 5 | `.env` `STRATEGIES_DIR` | `.env:62` | Must point at the strategies repo or the mount silently goes empty (preflight catches this — `preflight.sh:99-101`). |
| 6 | `.env` `BINANCE_MODE` | `.env:11-12` | Selects which secret name the overlay's `${BINANCE_MODE:-demo}` interpolation resolves to. |
| 7 | Docker secrets | `secrets/binance_{demo,live}_api_{key,secret}.secret`, `pg_dsn.secret`, `pg_strategy_dsn.secret`, `trading_ops_dsn.secret`, `telegram_bot_token.secret` | At least 5 secrets must exist before the container can start. |
| 8 | `docker-compose.yml:48-91` global `secrets:` block | already in tree | The overlay can only reference secrets that the platform compose declares. Adding a new logical secret requires editing the platform compose. |
| 9 | PG `strategies` table row | `postgres/init/27_manager_tables.sql:20-35` (schema) + UPSERT at `nui/sdk/client.py:432-455` (runtime row) | The strategy must call `self._nui_client.register(actor=self)` at startup; the row materialises lazily. |
| 10 | Strategy heartbeat / healthcheck wiring | inline in `strategies.d/<name>.yml` healthcheck cmd + strategy code that writes the heartbeat file | Independent in every overlay (no shared template applied). |
| 11 | Strategy-side `register_force_exit_callback` / actor wiring | per-strategy code (e.g. `ZvwapStrategy_NT.py:354,717`) calling into `strategies/shared/nui_pg_wiring.py:284` | Each strategy must register its actor with the bridge — not factored out. |
| 12 | (If using SLGateMixin) sl_gate_mixin contract | `strategies/shared/sl_gate_mixin.py:31-35` — strategy must declare every `<gate>_enabled` field in its config dataclass *and* in the YAML | Discovered as the cause of multiple silent-disable bugs (per `MEMORY.md:project_sl_btc_aggregation_bug.md` + `feedback_sl_on_btc_bar_signature.md`). |
| 13 | (Optional but typical) Telegram relay configs dir mount | so `ops/telegram-relay/queries.py:559-560` can find the YAML | The relay independently re-parses strategy YAMLs from `/app/configs`. |
| 14 | (Optional) capital pool seed | `postgres/init/03_capital_pool_seed.sql:15` — only if the strategy joins a managed capital pool. | — |
| 15 | Health-monitor labels | `labels: nautilus.monitor: "true"` in overlay | Label-based discovery; platform-side `HEALTH_MONITOR_CONTAINERS` static list at `docker-compose.yml:591` does *not* include strategies but does enumerate platform containers (mismatch in mental model). |

**Count for "register one strategy": 15 distinct config sources, of
which 9 are mandatory (#1–#9) and 6 are conditional/contract-driven
(#10–#15).** The README's stated answer was effectively three
(`strategies.d/<name>.yml` + module + YAML).

### 4.3 Confirm / refute the canonical SoT claim (§1)

- `strategies.d/README.md`'s claim "strategies are plugins, the
  platform has zero strategy services" is **structurally true** (no
  `docker-compose.yml` block per strategy) but **operationally
  misleading** — the platform contributes 6+ load-bearing
  sources (compose secrets block, PG schema, SDK register UPSERT,
  scheduler/relay re-parsers, env mode flag, scripts' overlay glob)
  to every strategy.

- `run.py`'s "2 files per strategy" claim is **refuted** —
  per §4.2, 15 distinct config sources must align for one strategy
  to come up correctly. The dataclass-vs-YAML duplication alone
  (Source 1 in §3) doubles every strategy parameter declaration.

---

## 5. Risk hotspots feeding the Change-Amplification metric

1. **Two declarations per strategy parameter** (YAML + frozen
   StrategyConfig dataclass) — `run.py:622-673` silently drops keys
   the dataclass doesn't declare (per `nui_pg_wiring.py:88-92` comment).
   Adding a parameter requires editing two files. Renaming requires
   three (both files + every YAML using the old name).
2. **Five overlay-glob loaders** (`start.sh`, `stop.sh`, `restore.sh`,
   `emergency-restart.sh`, `preflight.sh`) — any drift causes
   asymmetric start/stop semantics.
3. **Two parallel signing paths** (`run.py` + `strategies/shared/signing.py`)
   — per `MEMORY.md:project_nt_v3_signing_unification.md` already
   scheduled for retirement; cost-of-change is real today.
4. **Five PG DSN loaders** (`run.py`, `universe_discovery`,
   `manager/db.py`, `manager/pg_endpoints.py`, `manager/upnl_stream.py`)
   — `feedback_pg_dsn_resolution.md` already documents an incident.
5. **Five universe inputs** (YAML universe, symbol_map, PG candles
   discovery, PG market_caps filter, PG live_trades claims) — one
   bug in any breaks symbol routing per `MEMORY.md:project_dynamic_universe_plan.md`.
6. **Telegram relay re-parses strategy YAMLs from `/app/configs`** —
   a second consumer of the same file with its own discovery
   heuristic (`queries.py:556-570`). Drift between manager view and
   relay view is structurally possible.
7. **30+ inline `os.environ.get(..., default)` defaults in `nui/manager/*.py`** —
   each is a config site invisible to `.env.example`.

---

## 6. Append-points to feed the headline metric

- **Distinct config sources (types):** ~20.
- **Distinct config files (instances, excluding vendored NT-core):** ~140.
- **Sources to register one strategy:** 15 (9 mandatory + 6
  conditional).
- **Overlap concerns counted:** 10 (see §3 table).

These numbers are the inputs for the Change-Amplification headline.
