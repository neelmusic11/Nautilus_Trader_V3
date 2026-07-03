---
title: Dependency graph
category: moc
date: 2026-05-17
---

# Custom-layer dependency graph

AST-extracted from all .py files in `strategy_actor/shared/`, `nui/sdk/`, `nui/manager/`, `ops/`, `services/`, `ops_cli/`, `examples/`, `tests/`. Tests are processed last.

## Processing order (leaf → root)

Files with no local imports are processed first; dependents after.

## Module table

| Module | Path | Layer | Local imports | NT surface |
|---|---|---|---|---|
| `environment_loader` | `strategy_actor/shared/environment_loader.py` | strategy | — | — |
| `symbol_normalization` | `strategy_actor/shared/symbol_normalization.py` | strategy | — | — |
| `signing` | `strategy_actor/shared/signing.py` | strategy | — | — |
| `risk_state` | `strategy_actor/shared/risk_state.py` | strategy | — | — |
| `gates` | `strategy_actor/shared/gates.py` | strategy | — | — |
| `halt_detection_gate` | `strategy_actor/shared/halt_detection_gate.py` | strategy | — | — |
| `lifecycle_preflight` | `strategy_actor/shared/lifecycle_preflight.py` | strategy | — | — |
| `log_truth` | `strategy_actor/shared/log_truth.py` | strategy | — | — |
| `sl_gate_mixin` | `strategy_actor/shared/sl_gate_mixin.py` | strategy | — | — |
| `state_persistence_mixin` | `strategy_actor/shared/state_persistence_mixin.py` | strategy | — | — |
| `position_metadata_mixin` | `strategy_actor/shared/position_metadata_mixin.py` | strategy | — | — |
| `order_lifecycle_mixin` | `strategy_actor/shared/order_lifecycle_mixin.py` | strategy | — | `model.events.order` |
| `position_id` | `strategy_actor/shared/position_id.py` | strategy | — | `model.enums`, `model.identifiers` |
| `trade_logging` | `strategy_actor/shared/trade_logging.py` | strategy | — | — |
| `upnl_preflight` | `strategy_actor/shared/upnl_preflight.py` | strategy | — | — |
| `custom_statistics` | `strategy_actor/shared/custom_statistics.py` | strategy | — | `analysis.statistic` |
| `circuit_breaker` | `strategy_actor/shared/circuit_breaker.py` | strategy | — | `core.rust.model` |
| `futures_risk` | `strategy_actor/shared/futures_risk.py` | strategy | — | `trading.strategy` |
| `catalog_utils` | `strategy_actor/shared/catalog_utils.py` | strategy | — | `core.message`, `model.data`, `persistence.catalog` |
| `hard_floor_stop` | `strategy_actor/shared/hard_floor_stop.py` | strategy | — | `model.enums`, `model.identifiers`, `trading.strategy` |
| `position_recovery` | `strategy_actor/shared/position_recovery.py` | strategy | — | `model.identifiers` |
| `seq_recovery` | `strategy_actor/shared/seq_recovery.py` | strategy | — | — |
| `position_reconciler` | `strategy_actor/shared/position_reconciler.py` | strategy | `symbol_normalization` | — |
| `nui_bridge_actor` | `strategy_actor/shared/nui_bridge_actor.py` | strategy | `custom_statistics`, `log_truth`, `position_reconciler`, `symbol_normalization` | `adapters.binance.futures.types`, `analysis`, `analysis.analyzer` |
| `nui/sdk/db` | `nui/sdk/db.py` | ui-sdk | — | — |
| `nui/sdk/liveness` | `nui/sdk/liveness.py` | ui-sdk | — | — |
| `nui/sdk/order_sizing` | `nui/sdk/order_sizing.py` | ui-sdk | — | — |
| `nui/sdk/pg_healer` | `nui/sdk/pg_healer.py` | ui-sdk | — | — |
| `nui/sdk/pg_marketdata` | `nui/sdk/pg_marketdata.py` | ui-sdk | — | — |
| `nui/sdk/pg_trade_writer` | `nui/sdk/pg_trade_writer.py` | ui-sdk | — | — |
| `nui/sdk/venue_binance` | `nui/sdk/venue_binance.py` | ui-sdk | — | — |
| `nui/sdk/pg_dual_write` | `nui/sdk/pg_dual_write.py` | ui-sdk | `pg_trade_writer` | — |
| `nui/sdk/client` | `nui/sdk/client.py` | ui-sdk | `db`, `order_sizing`, `pg_healer`, `pg_trade_writer`, `venue_binance` | `model.enums`, `model.identifiers` |
| `nui/manager/auth` | `nui/manager/auth.py` | ui-backend | — | — |
| `nui/manager/db` | `nui/manager/db.py` | ui-backend | — | — |
| `nui/manager/notifications` | `nui/manager/notifications.py` | ui-backend | `db` | — |
| `nui/manager/pg_endpoints` | `nui/manager/pg_endpoints.py` | ui-backend | `db` | — |
| `nui/manager/pg_trades` | `nui/manager/pg_trades.py` | ui-backend | — | — |
| `nui/manager/pnl_decomposition` | `nui/manager/pnl_decomposition.py` | ui-backend | — | — |
| `nui/manager/regime_timeline` | `nui/manager/regime_timeline.py` | ui-backend | — | — |
| `nui/manager/ui_assets` | `nui/manager/ui_assets.py` | ui-backend | — | — |
| `nui/manager/upnl_stream` | `nui/manager/upnl_stream.py` | ui-backend | — | — |
| `nui/manager/commands` | `nui/manager/commands.py` | ui-backend | `db` | — |
| `nui/manager/manager` | `nui/manager/manager.py` | ui-backend | `auth`, `commands`, `db`, `notifications`, `pg_endpoints`, `pg_trades`, `pnl_decomposition`, `regime_timeline`, `ui_assets`, `upnl_stream` | — |
| `event_schema` | `ops/telegram-relay/event_schema.py` | ops | — | — |
| `chat_id_store` | `ops/telegram-relay/chat_id_store.py` | ops | — | — |
| `commands_writer` | `ops/telegram-relay/commands_writer.py` | ops | — | — |
| `data_staleness_poller` | `ops/telegram-relay/data_staleness_poller.py` | ops | — | — |
| `docker_listener` | `ops/telegram-relay/docker_listener.py` | ops | — | — |
| `margin_poller` | `ops/telegram-relay/margin_poller.py` | ops | — | — |
| `mute_state` | `ops/telegram-relay/mute_state.py` | ops | — | — |
| `pg_live_trades` | `ops/telegram-relay/pg_live_trades.py` | ops | — | — |
| `pg_subscriber` | `ops/telegram-relay/pg_subscriber.py` | ops | — | — |
| `rate_limiter` | `ops/telegram-relay/rate_limiter.py` | ops | — | — |
| `sender` | `ops/telegram-relay/sender.py` | ops | — | — |
| `queries` | `ops/telegram-relay/queries.py` | ops | `pg_live_trades` | — |
| `formatter` | `ops/telegram-relay/formatter.py` | ops | `queries` | — |
| `stats_poller` | `ops/telegram-relay/stats_poller.py` | ops | `docker_listener` | — |
| `kill_switch_daemon` | `ops/telegram-relay/kill_switch_daemon.py` | ops | `commands_writer`, `queries` | — |
| `auto_remediation` | `ops/telegram-relay/auto_remediation.py` | ops | `queries` | — |
| `daily_summary` | `ops/telegram-relay/daily_summary.py` | ops | `formatter`, `kill_switch_daemon`, `queries`, `sender` | — |
| `bot_handler` | `ops/telegram-relay/bot_handler.py` | ops | `auto_remediation`, `commands_writer`, `formatter`, `queries` | — |
| `relay` | `ops/telegram-relay/relay.py` | ops | `auto_remediation`, `bot_handler`, `chat_id_store`, `commands_writer`, `daily_summary`, `data_staleness_poller`, `docker_listener`, `event_schema`, `formatter`, `kill_switch_daemon`, `margin_poller`, `mute_state`, `pg_subscriber`, `rate_limiter`, `sender`, `stats_poller` | — |
| `health_monitor` | `ops/health-monitor/health_monitor.py` | ops | — | — |
| `pg_sync` | `ops/binance-data-updater/scripts/pg_sync.py` | ops | — | — |
| `binance_fetcher` | `ops/binance-data-updater/scripts/binance_fetcher.py` | ops | — | — |
| `fetch_live_mcap_cmc` | `ops/binance-data-updater/scripts/fetch_live_mcap_cmc.py` | ops | — | — |
| `initial_historical_backfill` | `ops/binance-data-updater/scripts/initial_historical_backfill.py` | ops | — | — |
| `scan_marketdata_gaps` | `ops/binance-data-updater/scripts/scan_marketdata_gaps.py` | ops | — | — |
| `fetch_daily_mcap` | `ops/binance-data-updater/scripts/fetch_daily_mcap.py` | ops | `fetch_live_mcap_cmc`, `pg_sync` | — |
| `fetch_daily_mcap_cg` | `ops/binance-data-updater/scripts/fetch_daily_mcap_cg.py` | ops | `pg_sync` | — |
| `import_mcap` | `ops/binance-data-updater/scripts/import_mcap.py` | ops | `fetch_live_mcap_cmc` | — |
| `pg_backfill` | `ops/binance-data-updater/scripts/pg_backfill.py` | ops | `pg_sync` | — |
| `fetch_data` | `ops/binance-data-updater/scripts/fetch_data.py` | ops | `binance_fetcher`, `fetch_daily_mcap`, `fetch_daily_mcap_cg`, `pg_sync` | — |
| `ack` | `ops_cli/ack.py` | utility | — | — |
| `encoding` | `services/cdc-translator/encoding.py` | data-pipeline | — | — |
| `pg` | `services/cdc-translator/pg.py` | data-pipeline | — | — |
| `_fk` | `services/cdc-translator/handlers/_fk.py` | data-pipeline | — | — |
| `account_events` | `services/cdc-translator/handlers/account_events.py` | data-pipeline | — | — |
| `instrument_events` | `services/cdc-translator/handlers/instrument_events.py` | data-pipeline | — | — |
| `order_events` | `services/cdc-translator/handlers/order_events.py` | data-pipeline | — | — |
| `position_events` | `services/cdc-translator/handlers/position_events.py` | data-pipeline | — | — |
| `translator` | `services/cdc-translator/translator.py` | data-pipeline | `encoding`, `pg` | — |
| `integration_example` | `examples/integration_example.py` | example | — | `config` |
| `minimal_strategy` | `examples/minimal_strategy.py` | example | — | `config`, `live.node`, `model.data` |
| _(test modules — 39 files)_ | `tests/` | test | _(see tests/)_ | — |

## Dependency cycles

None detected in the custom layer. ✓

## Hotspot modules (most-imported)

| Module | Imported by |
|---|---|
| `db` (nui/manager) | commands, manager, notifications, pg_endpoints |
| `pg_live_trades` | queries |
| `queries` | auto_remediation, bot_handler, daily_summary, formatter, kill_switch_daemon |
| `symbol_normalization` | position_reconciler, nui_bridge_actor |
| `log_truth` | nui_bridge_actor |
| `position_reconciler` | nui_bridge_actor |
