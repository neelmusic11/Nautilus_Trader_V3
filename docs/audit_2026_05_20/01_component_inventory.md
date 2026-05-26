# Phase 0 — Component Inventory & Dependency Graph (A1c)
_Read-only audit. Date: 2026-05-20._

Scope:
- `/home/neelesh/NT-V3/` — platform/runtime
- `/home/neelesh/Nautilus_Strategies/` — strategies

Files tallied (project-internal source only; vendored `nautilus_core/`, `runner/wheelhouse/`, `backups/`, `data/`, `logs/`, `tmp/`, `Obsidian_Knowledgebase/`, `docs/` excluded):
- NT-V3 Python files: **129**, total **51,781 LoC**.
- NT-V3 NUI JS/JSX/CSS source (`nui/manager/static/v3/`): **5** files, **7,555 LoC** (excludes `dist/`, `vendor/`).
- NT-V3 shell scripts (`scripts/`, `installer/`): **39** files, **4,924 LoC** for `scripts/`.
- NT-V3 SQL (`postgres/init` + `rollback`): **62** files (31 forward, 30 rollback, 1 README).
- Nautilus_Strategies Python files (excl. `archived/`): **201**, total **82,998 LoC**.

Layer counts (Python only, both repos, archived/copy files excluded):

| Layer | Files | LoC |
|---|---:|---:|
| entry (run.py, manager.py, relay.py, translator.py, runner scripts, install/ops scripts) | ~10 py | ~9,800 |
| strategy (concrete strategies under S1…S11, demo, _template, strategy_league, research/s11b/s1) | 27 py | ~32,500 |
| shared (mixins, helpers under `strategies/shared/` and `NT-V3/strategy_actor/shared/`) | 41 py | ~14,000 |
| infra (PG persistence, MsgBus bridge, exchange adapters, cdc-translator, ops/binance-data-updater, telegram-relay services) | 41 py | ~13,800 |
| nui (`nui/manager/*.py`, `nui/sdk/*.py`, frontend jsx/js/css) | 23 py + 5 web | ~16,500 |
| test (`tests/`, per-strategy `tests/`, `strategies/shared/tests/`) | ~80 py | ~17,800 |
| build/ops (`scripts/*.sh`, `installer/*.sh`, `Dockerfile`s, `postgres/init/*.sql`, `crontab`) | ~110 files | ~6,500 |
| other (examples, conftest, ML/research notebooks) | ~20 py | ~2,000 |

---

## A) Per-repo component table

### A.1 NT-V3 (platform/runtime)

| Path | Responsibility (from code) | LoC | Layer |
|---|---|---:|---|
| `nui/manager/manager.py` | FastAPI dashboard server: routes, SSE, JWT auth, command dispatch | 5327 | nui (entry) |
| `nui/manager/ui_assets.py` | Inline-string HTML dashboard shell + cache-bust hash | 6727 | nui |
| `nui/manager/pg_trades.py` | PG queries for `live_trades` / `closed_trades` REST endpoints | 901 | nui |
| `nui/manager/pg_endpoints.py` | PG NOTIFY listener + position/order REST endpoints | 520 | nui |
| `nui/manager/upnl_stream.py` | uPnL SSE stream multiplexer | 445 | nui |
| `nui/manager/db.py` | psycopg2 connection helpers + DSN loaders for manager | 441 | nui |
| `nui/manager/notifications.py` | Telegram push helper for manager alerts | 344 | nui |
| `nui/manager/commands.py` | Operator command POST endpoint helpers | 249 | nui |
| `nui/manager/auth.py` | HMAC JWT + password file auth | 199 | nui |
| `nui/manager/pnl_decomposition.py` | Trade-attribution math for `/pnl_decomposition` | 170 | nui |
| `nui/manager/regime_timeline.py` | Regime card timeline for UI | (small) | nui |
| `nui/sdk/client.py` | `NautilusUIClient` — strategy-side dashboard SDK + cmd poller | 2499 | nui (sdk) |
| `nui/sdk/venue_binance.py` | Binance REST/WS thin wrapper used by SDK | 751 | nui (sdk) / infra |
| `nui/sdk/pg_trade_writer.py` | PG dual-write of live/closed trades | 709 | nui (sdk) / infra |
| `nui/sdk/pg_marketdata.py` | PG candle/funding loaders for strategies (`load_candles_*`) | 693 | infra |
| `nui/sdk/pg_healer.py` | PG row reconciliation/healing helper | 220 | infra |
| `nui/sdk/db.py` | SDK PG connection wrapper | 173 | nui (sdk) |
| `nui/sdk/order_sizing.py` | Quantity/step quantization (`quantize_qty_to_step`) | (small) | nui (sdk) |
| `nui/sdk/pg_dual_write.py` | Re-export shim over `pg_trade_writer` | (small) | nui (sdk) |
| `nui/sdk/liveness.py` | Liveness/heartbeat helper | (small) | nui (sdk) |
| `nui/sdk/__init__.py` | Package marker | (small) | nui (sdk) |
| `nui/manager/static/v3/components/v3_app.jsx` | React dashboard component (positions, orders, pnl, controls) | 2782 | nui (frontend) |
| `nui/manager/static/v3/components/v3_ext.jsx` | React extension panels (analytics, regime, settings) | 1339 | nui (frontend) |
| `nui/manager/static/v3/data/nt_data.js` | Frontend data/api client for manager REST + SSE | 2671 | nui (frontend) |
| `nui/manager/static/v3/data/helpers.js` | Frontend formatting/utility helpers | 145 | nui (frontend) |
| `nui/manager/static/v3/styles.css` | Multi-theme dashboard styles | 618 | nui (frontend) |
| `strategy_actor/shared/nui_bridge_actor.py` | NT MessageBus → PG NOTIFY bridge actor (DUPLICATE of NS copy) | 5622 | shared (orphan) |
| `strategy_actor/shared/sl_gate_mixin.py` | SL-strategy gate mixin (G2/S13/S14/REG-V11/G9-LIQ/G2-HO/VSCORE) | 600 | shared (orphan) |
| `strategy_actor/shared/futures_risk.py` | Notional/leverage/margin computations + Binance REST helpers | 534 | shared (orphan) |
| `strategy_actor/shared/gates.py` | Standalone entry-gate functions | 506 | shared (orphan, fan-in=0) |
| `strategy_actor/shared/position_metadata_mixin.py` | Per-position metadata write/read mixin | 362 | shared (orphan) |
| `strategy_actor/shared/position_reconciler.py` | NT Cache → PG live_trades projection | 359 | shared (orphan) |
| `strategy_actor/shared/circuit_breaker.py` | Universe-level circuit breaker | 352 | shared (orphan) |
| `strategy_actor/shared/catalog_utils.py` | NT catalog write helpers | 311 | shared (orphan) |
| `strategy_actor/shared/position_recovery.py` | Cold-start position recovery from cache | 302 | shared (orphan) |
| `strategy_actor/shared/environment_loader.py` | Env-vars/secrets/file loader | 291 | shared (orphan) |
| `strategy_actor/shared/risk_state.py` | Peak-equity persistence | 284 | shared (orphan) |
| `strategy_actor/shared/state_persistence_mixin.py` | Strategy state pickle to disk + PG | 267 | shared (orphan) |
| `strategy_actor/shared/log_truth.py` | Log-truth filter (admit/deny rule a/b) | 250 | shared (orphan) |
| `strategy_actor/shared/hard_floor_stop.py` | Hard-floor SL helper | 178 | shared (orphan) |
| `strategy_actor/shared/order_lifecycle_mixin.py` | Pending/accepted/filled state mixin | 160 | shared (orphan) |
| `strategy_actor/shared/seq_recovery.py` | Sequence-number recovery | 145 | shared (orphan) |
| `strategy_actor/shared/halt_detection_gate.py` | Exchange-halt detection gate | (small) | shared (orphan) |
| `strategy_actor/shared/lifecycle_preflight.py` | Lifecycle preflight checks | (small) | shared (orphan) |
| `strategy_actor/shared/symbol_normalization.py` | Symbol → futures-ticker mapping | (small) | shared (orphan) |
| `strategy_actor/shared/trade_logging.py` | `record_open` helper | (small) | shared (orphan) |
| `strategy_actor/shared/upnl_preflight.py` | uPnL preflight | (small) | shared (orphan) |
| `strategy_actor/shared/custom_statistics.py` | NT-core custom statistic types | (small) | shared (orphan) |
| `strategy_actor/shared/position_id.py` | `build_hedging_position_id` | (small) | shared (orphan) |
| `strategy_actor/shared/signing.py` | HMAC/ED25519 Binance signing | (small) | shared (orphan) |
| `strategy_actor/shared/__init__.py` | empty (1 line) | 1 | shared (orphan) |
| `ops/telegram-relay/bot_handler.py` | Telegram bot command/callback handler — biggest single relay file | 2082 | infra (entry) |
| `ops/telegram-relay/queries.py` | PG SELECT helpers for relay (status/PnL/positions) | 1072 | infra |
| `ops/telegram-relay/formatter.py` | Telegram message formatters | 810 | infra |
| `ops/telegram-relay/relay.py` | Relay process entry: spawns pollers + bot | 406 | infra (entry) |
| `ops/telegram-relay/pg_live_trades.py` | PG live-trades poll for relay | 381 | infra |
| `ops/telegram-relay/commands_writer.py` | Writes ops commands into PG | 343 | infra |
| `ops/telegram-relay/data_staleness_poller.py` | Detects stale market data | 309 | infra |
| `ops/telegram-relay/auto_remediation.py` | Auto-fix actions for known incidents | 284 | infra |
| `ops/telegram-relay/event_schema.py` | TypedDict event schema for relay | 272 | infra |
| `ops/telegram-relay/kill_switch_daemon.py` | Kill-switch daemon | 263 | infra |
| `ops/telegram-relay/stats_poller.py` | Periodic stats publisher | 248 | infra |
| `ops/telegram-relay/daily_summary.py` | Daily PnL summary task | 226 | infra |
| `ops/telegram-relay/docker_listener.py` | Docker events listener (via socket proxy) | 209 | infra |
| `ops/telegram-relay/sender.py` | HTTP send to Telegram | 187 | infra |
| `ops/telegram-relay/margin_poller.py` | Margin ratio poller | 164 | infra |
| `ops/telegram-relay/pg_subscriber.py` | PG NOTIFY listener for relay | 160 | infra |
| `ops/telegram-relay/chat_id_store.py` | JSON-file chat-id persistence | (small) | infra |
| `ops/telegram-relay/mute_state.py` | Mute state machine | (small) | infra |
| `ops/telegram-relay/rate_limiter.py` | Token bucket | (small) | infra |
| `ops/health-monitor/health_monitor.py` | Container health monitor service | 701 | infra (entry) |
| `ops/binance-data-updater/scripts/binance_fetcher.py` | Binance OHLCV fetcher | 511 | infra |
| `ops/binance-data-updater/scripts/fetch_data.py` | Daily fetch driver | 454 | infra |
| `ops/binance-data-updater/scripts/scan_marketdata_gaps.py` | Gap detector | 416 | infra |
| `ops/binance-data-updater/scripts/initial_historical_backfill.py` | Initial backfill | 363 | infra |
| `ops/binance-data-updater/scripts/fetch_live_mcap_cmc.py` | CMC live market cap | 323 | infra |
| `ops/binance-data-updater/scripts/pg_sync.py` | PG sync | 286 | infra |
| `ops/binance-data-updater/scripts/fetch_daily_mcap_cg.py` | CoinGecko daily mcap | 220 | infra |
| `ops/binance-data-updater/scripts/import_mcap.py` | mcap importer | 218 | infra |
| `ops/binance-data-updater/scripts/pg_backfill.py` | PG backfill | 191 | infra |
| `ops/binance-data-updater/scripts/fetch_listing_dates.py` | Listing-date fetch | (small) | infra |
| `ops/binance-data-updater/scripts/fetch_daily_mcap.py` | Legacy daily mcap | (small) | infra |
| `services/cdc-translator/translator.py` | NT CDC log → PG translator process | 391 | infra (entry) |
| `services/cdc-translator/handlers/order_events.py` | Order event handler | 376 | infra |
| `services/cdc-translator/handlers/position_events.py` | Position event handler | 255 | infra |
| `services/cdc-translator/handlers/account_events.py` | Account event handler | (small) | infra |
| `services/cdc-translator/handlers/instrument_events.py` | Instrument event handler | (small) | infra |
| `services/cdc-translator/handlers/_fk.py` | FK-cache for translator handlers | (small) | infra |
| `services/cdc-translator/handlers/__init__.py` | Handler dispatch | (small) | infra |
| `services/cdc-translator/encoding.py` | NT enum/bytes decode helpers | (small) | infra |
| `services/cdc-translator/pg.py` | PG connection helper | (small) | infra |
| `examples/integration_example.py` | Sample strategy showing NUI SDK integration | 441 | other |
| `examples/minimal_strategy.py` | Minimal strategy template | 569 | other |
| `tests/test_*.py` (35 files) | Pytest suites for manager/SDK/relay/migrations | 357 max | test |
| `runner/Dockerfile`, `runner/Dockerfile.ntcore-wheel` | Strategy-runner images | n/a | build/ops |
| `postgres/Dockerfile`, `postgres/scheduler/Dockerfile` | PG + cron images | n/a | build/ops |
| `postgres/init/0[0-9]*.sql` + `1[0-9]*.sql` + `2[0-9]*.sql` + `3[0-6]_*.sql` | 31 forward migrations | n/a | build/ops |
| `postgres/rollback/*.rollback.sql` | 30 rollback scripts | n/a | build/ops |
| `postgres/scheduler/crontab`, `scheduler-run.sh`, `entrypoint.sh`, `logrotate.conf` | Scheduler container artifacts | n/a | build/ops |
| `scripts/*.sh` (39) | Backup/restore/install/cold-archive/preflight scripts (`cold-archive.sh` 833 LoC) | 4924 total | build/ops |
| `installer/*.sh`, `windows.ps1`, `install.sh` | OS bootstrap installers | n/a | build/ops |
| `strategies.d/*.yml` | Strategy launch configs (10 active + template) | n/a | build/ops |
| `secrets/*.secret` | Docker secret stubs (15 files) | n/a | build/ops |

### A.2 Nautilus_Strategies (strategies)

| Path | Responsibility | LoC | Layer |
|---|---|---:|---|
| `strategies/run.py` | Universal NT runner — reads YAML, builds TradingNode, launches Strategy | 1920 | entry |
| `strategies/pg_marketdata.py` | Compat shim re-exporting `sdk.pg_marketdata` loaders | 50 | infra |
| `strategies/_binance_error_classifier.py` | Binance error-code classifier | (small) | shared |
| `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py` | AT-V11 regime-guard strategy | 4250 | strategy |
| `strategies/S7/S7_VisionDonchianChand_Binance/VisionDonchianChand_NT.py` | S7 Vision-Donchian+Chandelier | 2885 | strategy |
| `strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py` | S1 V1C VisionDonchian | 2844 | strategy |
| `strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1_2_NT.py` | S1 V1.2 VisionDonchian (bidir variant) | 2615 | strategy |
| `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py` | S11 ns4dca spot (CTL) | 2329 | strategy |
| `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT_Futures.py` | S11 ns4dca futures variant (near-duplicate of spot) | 2311 | strategy |
| `strategies/S11/S11_ns4dca_Binance/core/indicators.py` | S11 indicators | 1048 | strategy |
| `strategies/S11/S11_ns4dca_Binance/core/Copy_indicators.py` | Near-duplicate of indicators.py | 1052 | strategy (dup) |
| `strategies/S11/S11_ns4dca_Binance/core/signals.py` | S11 signals | 986 | strategy |
| `strategies/S11/S11_ns4dca_Binance/core/Copy_signals.py` | Near-duplicate of signals.py | 987 | strategy (dup) |
| `strategies/S11/S11_ns4dca_Binance/core/config.py` | S11 config | 285 | strategy |
| `strategies/S11/S11_ns4dca_Binance/core/Copy_config.py` | Near-duplicate of config.py | 284 | strategy (dup) |
| `strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py` | S3 MacheteV8b | 1375 | strategy |
| `strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py` | S5 Elliot HO 30m | 1016 | strategy |
| `strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py` | S2 ZVWAP | 872 | strategy |
| `strategies/demo_strategy/DemoStrategy_NT.py` | Canonical template strategy | 856 | strategy (template) |
| `strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py` | S4 RalliV1 | 741 | strategy |
| `strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py` | S8 Elliot HO 5m | 664 | strategy |
| `strategies/_template/MyStrategy_NT.py` | Strategy scaffolding template | 504 | strategy (template) |
| `strategies/strategy_league/MacheteV8b_NT.py` | League backtest port (drifted from S3) | 1146 | strategy (research) |
| `strategies/strategy_league/ElliotV5HO_30m_NT.py` | League port (drifted from S5) | 802 | strategy (research) |
| `strategies/strategy_league/ZvwapStrategy_NT.py` | League port (drifted from S2) | 646 | strategy (research) |
| `strategies/strategy_league/RollingWeekdaySharpe_NT.py` | League: rolling weekday sharpe | 633 | strategy (research) |
| `strategies/strategy_league/VigorTrendStrategy_NT.py` | League: VigorTrend | 632 | strategy (research) |
| `strategies/strategy_league/PowerMACD_NT.py` | League: PowerMACD | 609 | strategy (research) |
| `strategies/strategy_league/RalliV1_NT.py` | League port (drifted from S4) | 566 | strategy (research) |
| `strategies/strategy_league/ElliotV8Ichi_NT.py` | League: ElliotV8Ichi | 499 | strategy (research) |
| `strategies/strategy_league/SMAOffsetProtectOptV1_NT.py` | League: SMAOffset | 485 | strategy (research) |
| `strategies/strategy_league/E0V1E_NT.py` | League: E0V1E | 469 | strategy (research) |
| `strategies/strategy_league/ElliotV5HO_NT.py` | League: ElliotV5HO base | 435 | strategy (research) |
| `strategies/shared/nui_bridge_actor.py` | MsgBus → PG NOTIFY bridge actor (canonical for live strategies) | 5621 | shared |
| `strategies/shared/sl_gate_mixin.py` | Same as NT-V3 copy, with tunable cfg fallbacks | 610 | shared |
| `strategies/shared/custom_indicators.py` | EWO/HVI/STC indicators | 544 | shared |
| `strategies/shared/futures_risk.py` | Same as NT-V3 copy (modulo Content-Type hdr) | 530 | shared |
| `strategies/shared/gates.py` | Standalone entry-gate functions (UNUSED in live) | 506 | shared (dead) |
| `strategies/shared/position_reconciler.py` | Cache→PG projection (drifted from NT-V3 copy) | 428 | shared |
| `strategies/shared/circuit_breaker.py` | Universe breaker (drifted from NT-V3 copy) | 408 | shared |
| `strategies/shared/position_metadata_mixin.py` | Position metadata mixin | 362 | shared |
| `strategies/shared/fill_handlers.py` | Pluggable fill-event handlers | 355 | shared |
| `strategies/shared/nui_pg_wiring.py` | `init_nui_and_pg`, `register_force_exit_callback` | 353 | shared |
| `strategies/shared/universe_discovery.py` | PG-discovered universe + `read_pg_dsn()` | 330 | shared |
| `strategies/shared/catalog_utils.py` | NT catalog write helpers | 311 | shared |
| `strategies/shared/position_recovery.py` | Cold-start position recovery | 302 | shared |
| `strategies/shared/environment_loader.py` | Env loader | 291 | shared |
| `strategies/shared/risk_state.py` | Peak persistence (load_peak/save_peak) | 284 | shared |
| `strategies/shared/state_persistence_mixin.py` | State pickle + PG | 267 | shared |
| `strategies/shared/log_truth.py` | Log-truth filter (drifted from NT-V3 copy) | 250 | shared |
| `strategies/shared/hard_floor_stop.py` | Hard-floor SL helper | 178 | shared |
| `strategies/shared/order_lifecycle_mixin.py` | Order lifecycle mixin | 160 | shared |
| `strategies/shared/daily_pnl_kill_mixin.py` | Daily PnL kill switch | (small) | shared |
| `strategies/shared/daily_kill.py` | `get_strategy_realized_pnl_today` helper | (small) | shared |
| `strategies/shared/boot_checks.py` | `assert_bnb_burn_disabled` etc. | (small) | shared |
| `strategies/shared/indicator_health.py` | `IndicatorRegistry` for health checks | (small) | shared |
| `strategies/shared/indicator_helpers.py` | Indicator helper functions | (small) | shared |
| `strategies/shared/cold_start_preload.py` / `pg_cold_start_preload.py` | Cold-start preload | (small) | shared |
| `strategies/shared/order_sizing.py` | `quantize_qty_to_step` | (small) | shared |
| `strategies/shared/symbol_normalization.py` | Symbol normalization (drifted from NT-V3 copy) | (small) | shared |
| `strategies/shared/trade_logging.py` | `record_open` | (small) | shared |
| `strategies/shared/position_id.py` | `build_hedging_position_id` | (small) | shared |
| `strategies/shared/signing.py` | Binance HMAC/Ed25519 signing (drifted from NT-V3 copy) | (small) | shared |
| `strategies/shared/seq_recovery.py` | Sequence-number recovery | (small) | shared |
| `strategies/shared/halt_detection_gate.py` | Halt detection | (small) | shared |
| `strategies/shared/upnl_preflight.py` | uPnL preflight | (small) | shared |
| `strategies/shared/lifecycle_preflight.py` | Lifecycle preflight | (small) | shared |
| `strategies/shared/custom_statistics.py` | NT custom-statistic registrations | (small) | shared |
| `strategies/shared/tests/*.py` (14) | Shared module unit tests | up to 1037 | test |
| `tests/*.py` (33, excl. archived) | Strategy-level regression + smoke tests | up to 2187 | test |
| `research/strategy_league/scripts/sl_backtest_run.py` | SL backtest harness | 1457 | other |
| `research/s11b/Ns4dcaBidir_NT.py` | S11B bear-shorts research strategy | 1342 | strategy (research) |
| `research/s11b/core/{config,indicators,signals,__init__}.py` | S11B core (drifted from S11 production core) | 1039+977+280 | strategy (research) |
| `research/s1/s1_backtest_run.py` | S1 backtest harness | 1074 | other |
| `research/s1/s1_v12_short_filter_sweep.py` | S1 V1.2 sweep harness | 744 | other |
| `research/s1/s1_v12_bear_backtest.py` | S1 V1.2 bear backtest | 416 | other |
| `research/v6_hyperliquid_alpha_first/hl_*.py` (14 files) | Hyperliquid alpha-research crawlers + normalizers | up to 417 | other |
| `research/s7/ab_test.py` | S7 A/B test harness | (small) | other |
| `strategies/archived/S7/S7_FundingCarryP1/*.py` | Archived S7 funding-carry P1 (excluded from LoC totals) | n/a | archived |

---

## B) God-modules (≥1000 LoC OR fan-in ≥10)

| # | Path | LoC | Fan-in | Top importers (file:line cited where available) |
|---|---|---:|---:|---|
| 1 | `nui/manager/ui_assets.py` | 6727 | 1 | `nui/manager/manager.py:?` (single consumer; inlined HTML/JS string blob) |
| 2 | `strategy_actor/shared/nui_bridge_actor.py` | 5622 | 1 | `tests/test_nui_bridge_race_guard.py:33` `from strategy_actor.shared.nui_bridge_actor import NUIBridgeActor` — orphan in NT-V3; live copy is `strategies/shared/nui_bridge_actor.py` |
| 3 | `strategies/shared/nui_bridge_actor.py` | 5621 | ≥6 | live config injects via `ImportableActorConfig`; 6 strategies (S2/S3/S5/S7/S8/demo) wire it through `nui_pg_wiring` |
| 4 | `nui/manager/manager.py` | 5327 | 1 | Process entry — no other module imports it except `tests/test_manager_operator_commands.py:4` `from nui.manager import manager` |
| 5 | `strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py` | 4250 | 0 (entry) | Listed in `strategies.d/at-v11-ho.yml`; loaded by `strategies/run.py` |
| 6 | `strategies/S7/S7_VisionDonchianChand_Binance/VisionDonchianChand_NT.py` | 2885 | 0 (entry) | `strategies.d/s7-visiondonchand.yml` |
| 7 | `strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py` | 2844 | 0 (entry) | `strategies.d/s1-vd.yml` |
| 8 | `nui/manager/static/v3/components/v3_app.jsx` | 2782 | (compiled to v3_app.js) | `nui/manager/static/v3/components/v3_ext.jsx` references shared globals |
| 9 | `nui/manager/static/v3/data/nt_data.js` | 2671 | 2 | `v3_app.jsx`, `v3_ext.jsx` |
| 10 | `strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1_2_NT.py` | 2615 | 0 (entry) | `strategies.d/s1-vd-v12-bidir.yml` |
| 11 | `nui/sdk/client.py` | 2499 | ≥5 | `examples/integration_example.py:57`, `examples/minimal_strategy.py:69`, `tests/test_sdk_smoke.py`, `tests/test_sdk_operator_retry.py:6`, `tests/test_int016a_session_ttls.py` |
| 12 | `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py` | 2329 | 0 (entry) | `strategies.d/ns4dca-ctl.yml` |
| 13 | `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT_Futures.py` | 2311 | 0 (entry) | (planned futures variant) |
| 14 | `tests/test_shared_reconciliation_regressions.py` | 2187 | 0 (test) | n/a |
| 15 | `ops/telegram-relay/bot_handler.py` | 2082 | 1 | `ops/telegram-relay/relay.py:?` `from bot_handler import BotHandler` |
| 16 | `strategies/run.py` | 1920 | 0 (entry) | Container CMD `python /app/strategies/run.py --config ... --live` |
| 17 | `research/strategy_league/scripts/sl_backtest_run.py` | 1457 | 0 (entry) | Manual harness |
| 18 | `strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py` | 1375 | 0 (entry) | `strategies.d/s3-machete-v8b.yml` |
| 19 | `research/s11b/Ns4dcaBidir_NT.py` | 1342 | 0 (entry) | Research harness |
| 20 | `nui/manager/static/v3/components/v3_ext.jsx` | 1339 | (compiled) | n/a |
| 21 | `strategies/strategy_league/MacheteV8b_NT.py` | 1146 | 0 (research) | Drifted port of S3 |
| 22 | `ops/telegram-relay/queries.py` | 1072 | 5 | imported by `bot_handler.py`, `relay.py`, `daily_summary.py`, `stats_poller.py`, `pg_live_trades.py` |
| 23 | `research/s1/s1_backtest_run.py` | 1074 | 0 (entry) | Research harness |
| 24 | `strategies/S11/S11_ns4dca_Binance/core/{Copy_,}indicators.py` | 1052 / 1048 | 0 / 1 | Live: `Newstrategy4dcaCTL_NT*.py:130/135` `from core.indicators import compute_all_5m, compute_all_1h, ema` |
| 25 | `research/s11b/core/indicators.py` | 1039 | 1 | `research/s11b/Ns4dcaBidir_NT.py:90` |
| 26 | `strategies/shared/tests/test_custom_indicators.py` | 1037 | 0 (test) | n/a |
| 27 | `strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py` | 1016 | 5 | `tests/test_pending_state_registration.py:52`, `tests/test_cold_start_preload_branch.py:23`, `tests/test_daily_kill_pg_primary.py:38`, `tests/test_l1_event_hook_dispatch.py:21`, `tests/test_on_start_pg6_boot.py:43` |

### High-fan-in shared mixins (Nautilus_Strategies, `strategies/shared/`)

| Module | LoC | Fan-in | Top 5 importers (file:line) |
|---|---:|---:|---|
| `position_metadata_mixin.py` | 362 | 15 | `S5/ElliotV5HO_30m_NT.py:57`, `S2/ZvwapStrategy_NT.py:76`, `S8/ElliotV5HO_5m_NT.py:67`, `S3/MacheteV8b_NT.py:54`, `S7/VisionDonchianChand_NT.py:341`, `S1/V1C:309`, `S1/V1_2:298`, `S4/RalliV1_NT.py:54`, `S6/AdaptiveTrendV11_NT.py:226`, `S11/CTL.py:115`, `S11/CTL_Futures.py:120`, `demo:88`, `_template:?`, plus tests |
| `futures_risk.py` | 530 | 13 | `S5:46`, `S2:73`, `S8:64`, `S3:51`, `S7:328`, `S1/V1C:310`, `S1/V1_2:299`, `S4:42`, `S6:202`, `demo:85`, `tests/test_futures_risk.py:20`, `strategy_actor/shared/futures_risk.py:89` (cross-repo reach!), plus league copy |
| `boot_checks.py` | (small) | 11 | S2:71, S3:49, S5:40, S7:338, S8:62, S4:36, demo:83, plus shared/tests + S5/tests |
| `order_lifecycle_mixin.py` | 160 | 11 | S5:56, S2:75, S8:66, S3:53, S7:340, S4:52, S1/V1C:308, S1/V1_2:296, S6:223, demo:87 (+tests) |
| `position_metadata_mixin.py` (tied) | see above | 15 | (above) |
| `trade_logging.py` | (small) | 9 | S7:336, S6:237, S1/V1C:318, S1/V1_2:311, S11/CTL:117, S11/CTL_Futures:122, `shared/fill_handlers.py:43`, plus tests |
| `position_id.py` | (small) | 10 | S5:38, S7:334, S1/V1C:316, S1/V1_2:305, S4:53, S6:225, `_fixtures.py:65`, tests/test_position_id_helper.py:20 |
| `hard_floor_stop.py` | 178 | 9 | S5:47, S1/V1C:293, S1/V1_2:?, S4:43, S6:208, S11/CTL:99, S11/CTL_Futures:116, `shared/fill_handlers.py:39`, `shared/nui_pg_wiring.py:67` |
| `sl_gate_mixin.py` | 610 | 9 | S5:58, S2:77, S8:68, S3:55, S7:342, S4:56, demo:89, `tests/test_sl_gate_mixin_g2_fail_closed.py`, `tests/test_sl_gate_percentile_cache.py` |
| `risk_state.py` | 284 | 11 | S7:335, S1/V1C:317, S1/V1_2:306, S4:55, S6:227, S11/CTL:116, S11/CTL_Futures:121, `tests/test_risk_state.py`, plus league copies |
| `daily_pnl_kill_mixin.py` | (small) | 10 | S5:45, S2:72, S8:63, S3:50, S7:339, S4:41, demo:84 + tests |
| `nui_pg_wiring.py` | 353 | 7 | S5:52, S2:74, S8:65, S3:52, S4:48, demo:86, `tests/test_nui_pg_wiring.py:19` |
| `order_sizing.py` | (small) | 7 | S7:327, S1/V1C:307, S1/V1_2:297, S6:224, S11/CTL:114, `tests/test_order_sizing.py:26`, `nui/sdk/order_sizing.py` (separate copy) |
| `log_truth.py` | 250 | 6 | S7:317, S1/V1C:297, S1/V1_2:286, S6:212, S11/CTL:103, `tests/test_log_truth_helpers.py:17` |
| `gates.py` | 506 | 0 | **DEAD CODE — no live importer found** (NT-V3 copy also fan-in 0) |

---

## C) Package-level dependency graph

Edges aggregated from 2,190 import statements across both repos (project-internal lines only, after stripping stdlib + `nautilus_trader.*`). 190 of these are cross-package internal edges.

### C.1 Total counts

- Distinct package-to-package edges: **23**
- Total weighted import statements (internal only): **190**
- Project-internal packages observed: 17

### C.2 Top 20 highest-traffic edges (count = unique import statements)

| Weight | From | To |
|---:|---|---|
| 23 | `NS/strategies/S5/S5_ElliotV5HO_30m_Binance` | `NS/strategies/shared` |
| 20 | `NS/strategies/S1/S1_VisionDonchian_Binance` | `NS/strategies/shared` |
| 17 | `NS/strategies/S6/S6_AdaptiveTrend_V11_HO_Binance` | `NS/strategies/shared` |
| 15 | `NS/strategies/S4/S4_RalliV1_Binance` | `NS/strategies/shared` |
| 11 | `NS/strategies/S7/S7_VisionDonchianChand_Binance` | `NS/strategies/shared` |
| 10 | `NS/strategies/S11/S11_ns4dca_Binance` | `NS/strategies/shared` |
| 9  | `NS/strategies/shared/tests` | `NS/strategies/shared` |
| 8  | `NS/strategies/S3/S3_MacheteV8b_Binance` | `NS/strategies/shared` |
| 8  | `NS/strategies/S2/S2_ZvwapStrategy_Binance` | `NS/strategies/shared` |
| 8  | `NS/strategies/demo_strategy` | `NS/strategies/shared` |
| 8  | `NS/strategies/S11/S11_ns4dca_Binance` | `<core_local>` (`from core.config/indicators/signals`) |
| 7  | `NS/research/v6_hyperliquid_alpha_first` | `NS/research/v6_hyperliquid_alpha_first` (self via flat `hl_common`) |
| 6  | `NS/tests` | `NS/strategies/shared` |
| 6  | `NS/strategies/S5/S5_ElliotV5HO_30m_Binance/tests` | `NS/strategies/S5/S5_ElliotV5HO_30m_Binance` |
| 5  | `NS/strategies/S4/S4_RalliV1_Binance` | `NS/strategies/S4/S4_RalliV1_Binance` (self core subpkg) |
| 5  | `NT-V3/tests` | `NT-V3/nui/sdk` |
| 4  | `NS/strategies/S4/S4_RalliV1_Binance/tests` | `NS/strategies/S4/S4_RalliV1_Binance` |
| 3  | `NS/research/s11b` | `<core_local>` |
| 3  | `NT-V3/examples` | `NT-V3/nui/sdk` |
| 2  | `NS/strategies/S11/S11_ns4dca_Binance/archived` | `<core_local>` |

Additional notable edges (below top 20 but architecturally significant):

| Weight | From | To |
|---:|---|---|
| 1 | `NT-V3/strategy_actor/shared` | `NS/strategies/shared` (`strategy_actor/shared/futures_risk.py:89` reaches into the other repo) |
| 1 | `NT-V3/tests` | `NT-V3/strategy_actor` (`tests/test_nui_bridge_race_guard.py:33`) |
| 1 | `NT-V3/tests` | `NT-V3/nui/manager` (`tests/test_manager_operator_commands.py:4`) |
| 4 | `NT-V3/services/cdc-translator` | `NT-V3/services/cdc-translator` (self via `from . import _fk` / `account_events` etc.) |
| 14 | `NT-V3/ops/telegram-relay` | `NT-V3/ops/telegram-relay` (`bot_handler`, `formatter`, `queries`, `sender`, etc. as flat sibling imports — `relay.py` orchestrates) |

### C.3 Notable graph properties

- `NS/strategies/shared` is the single highest-fan-in package (≥119 inbound edges; sum of weights from rows 1–10, 13, 6 = ~134 import statements). It is the central hub for the strategy fleet.
- `NT-V3/strategy_actor/shared` has fan-in 1 inside NT-V3 (`tests/test_nui_bridge_race_guard.py`). It is functionally **orphaned** in the platform repo because strategies live in `Nautilus_Strategies/`. Yet it contains 26 .py files mirroring `strategies/shared/`.
- `<core_local>` (`from core.X` — package-relative inside each S11/S4/S5 strategy folder) is used **only** by the S11 family + research/s11b, indicating each strategy folder is meant to be its own importable package at container runtime.
- One cross-repo edge exists: `NT-V3/strategy_actor/shared/futures_risk.py:89 from strategies.shared.signing import binance_headers, sign_query` — NT-V3 code reaches into the other repo's `strategies.shared.signing`, breaking the repo boundary.
- `NT-V3/ops/telegram-relay/` is internally cyclic-ish: 14 flat sibling imports (`from bot_handler import …`, `from queries import …`) — works only because `relay.py` runs in the relay container with `WORKDIR=/app/ops/telegram-relay`.
- `NT-V3/nui/manager/manager.py` is a monolith: it does NOT import its siblings (`auth.py`, `db.py`, `pg_endpoints.py`, etc.) — those siblings are imported by `commands.py`, `pg_endpoints.py`, `notifications.py`, and `manager.py` independently of each other, indicating the helper files were carved out but `manager.py` was never refactored to consume them.

---

## D) Duplicate-abstraction candidates

Pairs (or triples) where two/more files clearly perform the same job, cited path + LoC. Drift status from `diff -q`.

| # | Files | LoC | Status |
|---|---|---:|---|
| 1 | `NT-V3/strategy_actor/shared/nui_bridge_actor.py` ↔ `Nautilus_Strategies/strategies/shared/nui_bridge_actor.py` | 5622 / 5621 | **DRIFTED** (md5 differs) — both have the same `AL-P0-ARCH-001` docstring header (`strategy_actor/shared/nui_bridge_actor.py:1-20` vs `strategies/shared/nui_bridge_actor.py:1-20`); only NS copy is wired into live `run.py` via `ImportableActorConfig` |
| 2 | `NT-V3/strategy_actor/shared/sl_gate_mixin.py` ↔ `Nautilus_Strategies/strategies/shared/sl_gate_mixin.py` | 600 / 610 | **DRIFTED** — same docstring `shared/sl_gate_mixin.py — Gate mixin for Strategy League strategies.` (line 2 in both). NS copy has `getattr(self.cfg, ...)` configurability that NT-V3 copy lacks (e.g. `NS:470 liq_mult = getattr(self.cfg, "g9_liq_mult", 10.0)` vs `NT-V3:470 liq_mult = 10.0`) |
| 3 | `NT-V3/strategy_actor/shared/futures_risk.py` ↔ `Nautilus_Strategies/strategies/shared/futures_risk.py` | 534 / 530 | **DRIFTED** — NT-V3 copy has `Content-Type: application/x-www-form-urlencoded` header (`NT-V3:243-246`) that NS copy lacks |
| 4 | `NT-V3/strategy_actor/shared/circuit_breaker.py` ↔ `Nautilus_Strategies/strategies/shared/circuit_breaker.py` | 352 / 408 | **DRIFTED** — NS copy is 56 lines longer |
| 5 | `NT-V3/strategy_actor/shared/gates.py` ↔ `Nautilus_Strategies/strategies/shared/gates.py` | 506 / 506 | **DRIFTED** (md5 differs) — and fan-in 0 in both repos (dead code in both) |
| 6 | `NT-V3/strategy_actor/shared/hard_floor_stop.py` ↔ `Nautilus_Strategies/strategies/shared/hard_floor_stop.py` | 178 / 178 | **DRIFTED** |
| 7 | `NT-V3/strategy_actor/shared/log_truth.py` ↔ `Nautilus_Strategies/strategies/shared/log_truth.py` | 250 / 250 | **DRIFTED** |
| 8 | `NT-V3/strategy_actor/shared/position_reconciler.py` ↔ `Nautilus_Strategies/strategies/shared/position_reconciler.py` | 359 / 428 | **DRIFTED** — NS copy 69 lines longer |
| 9 | `NT-V3/strategy_actor/shared/signing.py` ↔ `Nautilus_Strategies/strategies/shared/signing.py` | (small)/(small) | **DRIFTED** |
| 10 | `NT-V3/strategy_actor/shared/symbol_normalization.py` ↔ `Nautilus_Strategies/strategies/shared/symbol_normalization.py` | (small)/(small) | **DRIFTED** |
| 11 | `NT-V3/strategy_actor/shared/{catalog_utils,custom_statistics,environment_loader,halt_detection_gate,lifecycle_preflight,order_lifecycle_mixin,position_id,position_metadata_mixin,position_recovery,risk_state,seq_recovery,state_persistence_mixin,trade_logging,upnl_preflight}.py` ↔ same filenames under `Nautilus_Strategies/strategies/shared/` | 14 pairs, mixed LoC | Diff did NOT print "differ" for these → likely byte-identical (silent) duplicates. (Verified subset: `catalog_utils`, `custom_statistics`, `environment_loader`, `position_metadata_mixin` returned no diff output.) |
| 12 | `Nautilus_Strategies/strategies/strategy_league/MacheteV8b_NT.py` (1146 LoC) ↔ `Nautilus_Strategies/strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py` (1375 LoC) | 1146 / 1375 | **DRIFTED** — league copy is research/backtest port, S3 is live |
| 13 | `strategies/strategy_league/ElliotV5HO_30m_NT.py` (802) ↔ `strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py` (1016) | 802 / 1016 | **DRIFTED** |
| 14 | `strategies/strategy_league/ZvwapStrategy_NT.py` (646) ↔ `strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py` (872) | 646 / 872 | **DRIFTED** |
| 15 | `strategies/strategy_league/RalliV1_NT.py` (566) ↔ `strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py` (741) | 566 / 741 | **DRIFTED** |
| 16 | `strategies/S11/S11_ns4dca_Binance/core/Copy_indicators.py` (1052) ↔ `…/core/indicators.py` (1048) | 1052 / 1048 | **DRIFTED** (intentional WIP copy) |
| 17 | `strategies/S11/S11_ns4dca_Binance/core/Copy_signals.py` (987) ↔ `…/core/signals.py` (986) | 987 / 986 | **DRIFTED** |
| 18 | `strategies/S11/S11_ns4dca_Binance/core/Copy_config.py` (284) ↔ `…/core/config.py` (285) | 284 / 285 | **DRIFTED** |
| 19 | `research/s11b/core/{config,indicators,signals}.py` ↔ `strategies/S11/S11_ns4dca_Binance/core/{config,indicators,signals}.py` | 280/1039/977 ↔ 285/1048/986 | **DRIFTED** — research s11b reuses the same package layout as production S11 with the same module names |
| 20 | `strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py` (2329) ↔ `…/Newstrategy4dcaCTL_NT_Futures.py` (2311) | 2329 / 2311 | **DRIFTED** — futures-account variant duplicates the spot strategy |
| 21 | `strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py` (2844) ↔ `VisionDonchianV1_2_NT.py` (2615) | 2844 / 2615 | Likely partial duplication (long → V1_2 bidir variant) |
| 22 | `NT-V3/nui/sdk/pg_marketdata.py` (693, full implementation) ↔ `Nautilus_Strategies/strategies/pg_marketdata.py` (50-line shim that re-exports) | 693 / 50 | NOT a duplicate — shim is intentional. Cited for completeness (`strategies/pg_marketdata.py:13 from sdk.pg_marketdata import …`). |
| 23 | `NT-V3/nui/sdk/order_sizing.py` ↔ `Nautilus_Strategies/strategies/shared/order_sizing.py` | (small)/(small) | Both expose `quantize_qty_to_step`; live strategies import the NS one (`S7:327`, `S1:307`, `S6:224`), examples import the NT-V3 one (`examples/minimal_strategy.py:70`) |
| 24 | `NT-V3/nui/sdk/pg_dual_write.py` ↔ `NT-V3/nui/sdk/pg_trade_writer.py` | (small)/709 | `pg_dual_write.py:?` is a re-export shim around `pg_trade_writer.PgTradeWriter` (`from .pg_trade_writer import PgTradeWriter as PgDualWriter`) |
| 25 | `Nautilus_Strategies/strategies/shared/cold_start_preload.py` ↔ `Nautilus_Strategies/strategies/shared/pg_cold_start_preload.py` | (small)/(small) | Two cold-start preload implementations side-by-side — investigate whether one supersedes the other |
| 26 | `Nautilus_Strategies/strategies/shared/daily_kill.py` ↔ `Nautilus_Strategies/strategies/shared/daily_pnl_kill_mixin.py` | (small)/(small) | One is the realized-PnL fetch helper, the other is the mixin — same conceptual domain (daily kill switch) split across two files |
| 27 | `Nautilus_Strategies/strategies/shared/indicator_health.py` ↔ `Nautilus_Strategies/strategies/shared/indicator_helpers.py` | (small)/(small) | Possibly related but distinct purposes (registry vs computation) — flagged for Phase 1 confirmation |

---

## E) Phase-0-only notes (no Phase-1 recommendations)

- `strategy_actor/shared/` (NT-V3) appears to be a stale/parallel copy of `strategies/shared/` (NS). 25/26 filenames match exactly. 10 of those have drifted on content; the remainder appear byte-identical based on `diff -q`. Only one file (`nui_bridge_actor.py`) is referenced by an NT-V3 test (`tests/test_nui_bridge_race_guard.py:33`); the rest are not imported anywhere in NT-V3.
- One concrete cross-repo coupling exists today: `NT-V3/strategy_actor/shared/futures_risk.py:89 from strategies.shared.signing import binance_headers, sign_query`. This will fail in NT-V3 standalone (NS not on PYTHONPATH) and exists because the NT-V3 file was copied from NS without rewriting the import.
- `gates.py` (both repos) has fan-in 0 — neither live strategies nor tests import it.
- `ops/telegram-relay/` modules use flat sibling imports (`from bot_handler import BotHandler`, not `from .bot_handler`); this works only when the relay's CWD is the relay directory.
- The NUI frontend `dist/` (`v3_app.js`, `v3_ext.js`) is committed and is the production-served version; the `.jsx` sources are compiled by `scripts/build-frontend.sh`. (Confirmed by `tests/test_frontend_build.py`.)
