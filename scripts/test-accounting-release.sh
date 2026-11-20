#!/usr/bin/env bash
set -Eeuo pipefail
shopt -s nullglob

ORIGINAL_ARGS=("$@")
PROCESS_ARGS=()
if [[ -r "/proc/$$/cmdline" ]]; then
  while IFS= read -r -d '' arg; do
    PROCESS_ARGS+=("$arg")
  done < "/proc/$$/cmdline"
fi
if [[ ${#PROCESS_ARGS[@]} -eq 0 ]]; then
  PROCESS_ARGS=("$0" "${ORIGINAL_ARGS[@]}")
fi
printf -v ACTUAL_COMMAND '%q ' "${PROCESS_ARGS[@]}"
ACTUAL_COMMAND="${ACTUAL_COMMAND% }"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

MANAGER_SDK_SCHEMA_TESTS=(
  tests/accounting
  tests/test_account_state_core_projection.py
  tests/test_accounting_drift_report.py
  tests/test_capital_summary_core_projection.py
  tests/test_dsn_resolver.py
  tests/test_sdk_settings.py
  tests/test_strategy_capital_pnl_migrations.py
  tests/test_venue_binance_signing.py
)

SAFETY_TESTS=(
  tests/test_identity_repair_executor.py
  tests/test_identity_repair_manager_api.py
  tests/test_identity_repair_manager_schema.py
  tests/test_identity_repair_observation.py
  tests/test_reconciliation_identity_repair_pg.py
  tests/test_reconciliation_identity_repair_schema.py
  tests/test_terminal_kill_latch_remediation.py
  tests/test_terminal_kill_latch_schema.py
  tests/test_terminal_latch_boot_guard.py
  tests/test_terminal_latch_command_consumption.py
  tests/test_terminal_latch_p0_atomicity.py
  tests/test_terminal_latch_restart_hardening.py
)

CORE_TESTS=(
  nautilus_core/tests/unit_tests/accounting
  nautilus_core/tests/integration_tests/test_option_accounting.py
  nautilus_core/tests/unit_tests/live/test_position_readiness_envelope.py
)

STRATEGY_TESTS=(
  tests/test_btc_regime.py
  tests/test_futures_risk.py
  tests/test_s8_health_startup_regression.py
  tests/test_s8_pause_entry_guard_regressions.py
)

UI_TESTS=(
  tests/ui/identity_repair_manager.spec.js
  tests/ui/identity_repair_db_manager.spec.js
  tests/ui/accounting_*.spec.js
)

PHASE2_SCHEMA_TESTS=(
  tests/accounting/test_012_accounting_journal.py
)

PHASE2_LEDGER_TESTS=(
  tests/accounting/test_binance_cashflow_sources.py
  tests/accounting/test_futures_ledger.py
  tests/accounting/test_spot_ledger.py
  tests/accounting/test_rounding_and_compensation.py
)

PHASE2_RESET_RESTART_TESTS=(
  tests/accounting/test_accounting_reset_api.py
  tests/accounting/test_restart_same_epoch.py
)

PHASE2_CALENDAR_TESTS=(
  tests/accounting/test_risk_calendar.py
)

PHASE2_REBUILD_RECONCILIATION_TESTS=(
  tests/accounting/test_observation_coordinator.py
)

PHASE3_SCHEMA_TESTS=(
  alembic/versions/014_extend_strategy_accounting.py
  tests/accounting/test_014_strategy_accounting.py
  alembic/versions/015_fix_nui_pnl_misattribution.py
  tests/accounting/test_015_nui_pnl_misattribution.py
  tests/test_p1_05_role_separation_grants.py
)

PHASE3_CLIENT_SDK_TESTS=(
  tests/accounting/test_strategy_accounting_client.py
  tests/test_sdk_equity_drawdown_reporting.py
  tests/test_sdk_pre_session_pnl_source.py
)

PHASE3_ATTRIBUTION_TESTS=(
  tests/accounting/test_fill_attribution.py
  tests/accounting/test_funding_attribution.py
  tests/accounting/test_external_activity.py
)

PHASE3_WALLET_TESTS=(
  tests/accounting/test_015_nui_pnl_misattribution.py
  tests/accounting/test_strategy_wallet_api.py
  tests/accounting/test_accounting_account_api.py
  tests/test_capital_summary_core_projection.py
)

PHASE3_RESET_TESTS=(
  tests/accounting/test_accounting_reset_api.py
  tests/accounting/test_reset_allocations_atomic.py
)

PHASE3_CORE_TESTS=(
  nautilus_core/tests/unit_tests/execution/test_engine.py
  nautilus_core/tests/unit_tests/live/test_execution_engine.py
  nautilus_core/tests/integration_tests/adapters/binance/test_parsing_common.py
  nautilus_core/tests/integration_tests/adapters/binance/test_parsing_ws.py
  nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py
)

PHASE3_STRATEGIES_TESTS=(
  tests/test_strategy_accounting_runner.py
  tests/test_strategy_capital_config.py
  tests/test_strategy_accounting_entry_paths.py
  tests/test_phase3_fill_funding_evidence.py
)

PHASE3_STRATEGIES_PLANNED=(
  tests/accounting/test_fleet_allocation_config.py
)

PHASE3_UI_TESTS=(
  tests/ui/accounting_strategy_wallets_manager.spec.js
)

PHASE3_UI_CONTRACT_TESTS=(
  tests/test_frontend_build.py
  tests/test_sdk_settings.py
)

PHASE3_CHECKPOINT_ABSENT=(
  tests/accounting/test_fleet_allocation_config.py
)

PHASE3_CHECKPOINT_EXISTING_SHA256=()

PHASE3_STRATEGIES_CHECKPOINT_ABSENT=()

PHASE4_SETTINGS_TESTS=(
  tests/test_sdk_settings.py
  tests/accounting/test_release_lane.py
)

PHASE4_TASK44_STRATEGIES_TESTS=(
  tests/test_fixed_capital_authorization.py
  tests/test_capital_reservation_lifecycle.py
  tests/test_futures_risk.py
  tests/test_order_sizing.py
  tests/test_phase3_fill_funding_evidence.py
  tests/test_s11_order_cancel_coverage.py
  tests/test_s6_live_stop_regressions.py
  tests/test_strategy_accounting_runner.py
  tests/test_strategy_capital_config.py
  tests/test_strategy_accounting_entry_paths.py
  strategies/shared/tests/test_fill_handlers.py
  strategies/S4/S4_RalliV1_Binance/tests/test_pending_state_registration.py
  strategies/S5/S5_ElliotV5HO_30m_Binance/tests/test_pending_state_registration.py
  strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_integration.py
  strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_leverage.py
)

PHASE4_TASK47_S3_TESTS=(
  strategies/S3/S3_MacheteV8b_Binance/tests/test_capacity_drift_guard.py
)

PHASE4_TASK42_TESTS=(
  tests/accounting/test_016_fixed_capital_reservations.py
  tests/accounting/test_017_epoch_scoped_accounting_ingestion.py
  tests/accounting/test_018_epoch_owned_accounting_progress.py
  tests/accounting/test_capital_transfers_atomic.py
  tests/accounting/test_reservation_concurrency_pg.py
  tests/accounting/test_capital_adjustment_api.py
  tests/test_p1_05_role_separation_grants.py
)

PHASE4_TASK43_SDK_TESTS=(
  tests/accounting/test_strategy_accounting_client.py
)

PHASE4_TASK8_IDENTITY_TESTS=(
  tests/accounting/test_binance_income_identity_evidence.py
  tests/accounting/test_binance_income_source.py
  tests/accounting/test_observation_coordinator.py
  tests/accounting/test_futures_ledger.py
)

PHASE4_TASK43_CORE_TESTS=(
  nautilus_core/tests/unit_tests/execution/test_engine.py
  nautilus_core/tests/unit_tests/live/test_execution_engine.py
  nautilus_core/tests/integration_tests/adapters/binance/test_config_validation.py
  nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py
  nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py
  nautilus_core/tests/integration_tests/adapters/binance/test_execution_spot.py
)

PHASE4_TASK45_MANAGER_TESTS=(
  tests/accounting/test_capital_adjustment_api.py
  tests/accounting/test_strategy_wallet_api.py
  tests/test_capital_summary_core_projection.py
  tests/test_sdk_settings.py
  tests/test_p1_05_role_separation_grants.py
)

PHASE4_TASK45_FRONTEND_TESTS=(
  tests/test_frontend_build.py
  tests/test_capital_summary_core_projection.py
  tests/test_sdk_settings.py
)

PHASE4_TASK47_REPAIR_TESTS=(
  tests/accounting/test_012_accounting_journal.py
  tests/accounting/test_019_accounting_source_settlement.py
  tests/accounting/test_observation_coordinator.py
  tests/accounting/test_reservation_concurrency_pg.py
  tests/accounting/test_restart_same_epoch.py
  tests/accounting/test_strategy_wallet_api.py
  tests/test_capital_summary_core_projection.py
  tests/accounting/test_release_lane.py
)

PHASE4_TASK47_REPAIR_FRONTEND_TESTS=(
  tests/test_frontend_build.py
  tests/test_capital_summary_core_projection.py
  tests/test_sdk_settings.py
)

PHASE4_TASK47_REPAIR_STRATEGIES_TESTS=(
  tests/test_fixed_capital_authorization.py
  tests/test_capital_reservation_lifecycle.py
  tests/test_futures_risk.py
  tests/test_order_sizing.py
  tests/test_phase3_fill_funding_evidence.py
  tests/test_s11_order_cancel_coverage.py
  tests/test_s6_live_stop_regressions.py
  tests/test_strategy_accounting_runner.py
  tests/test_strategy_capital_config.py
  tests/test_strategy_accounting_entry_paths.py
  strategies/shared/tests/test_fill_handlers.py
  strategies/S4/S4_RalliV1_Binance/tests/test_pending_state_registration.py
  strategies/S5/S5_ElliotV5HO_30m_Binance/tests/test_pending_state_registration.py
  strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_integration.py
  strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_leverage.py
  strategies/S3/S3_MacheteV8b_Binance/tests/test_capacity_drift_guard.py
)

PHASE4_TASK47_REPAIR_STRATEGIES_HEAD="1f40e1b779cff9789bec382081040adf329f483e"

PHASE4_TASK44_NT_SOURCE_SHA256=(
  "nui/sdk/client.py=e1bac4f628b47766c3979aed38ddd94637adb1b6cbac1a442dc9bbd6dd49427f"
  "tests/accounting/test_strategy_accounting_client.py=6254c942b22f14b01d6579969a04306493b5663079b4ac6b3fc80f2202f0f8d7"
  "nautilus_core/nautilus_trader/adapters/binance/config.py=3bffc78ea74b6713d58f81a888d4c598390da4c243994a13c679c21b09efa778"
  "nautilus_core/nautilus_trader/adapters/binance/execution.py=de8205c493814d86d8599310de7474b42d9c8d797461c6c5dbfe2d1533f14c7f"
  "nautilus_core/nautilus_trader/adapters/binance/futures/execution.py=7c6bd0a2d8ce4d5501c69ab5fdaff4b68240ae5866d2682b8246cf58d5b65132"
  "nautilus_core/nautilus_trader/execution/engine.pyx=1f64d73bce05c6dce7f113c1e90b41cf813dde9d6e6a955b11814250db1ace07"
  "nautilus_core/nautilus_trader/live/execution_engine.py=81f211fc3f6d0784d4f93559c9ec325e2bedcc3621c133b2ceaa027f2f39c988"
  "nautilus_core/tests/integration_tests/adapters/binance/test_config_validation.py=6db78e1c47978c8af975dc55c7f38919dab6f85364c785b9d27d8a9eafa3609b"
  "nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures.py=f4194a332d4c7626045fd276f64acbdd6d2c80266c5c4c9268780f5c3ce85e3e"
  "nautilus_core/tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py=0ba7a914f3092fdbcd4f65b88c84bcdd2baa2496cad3a969e698e1e2526740a9"
  "nautilus_core/tests/integration_tests/adapters/binance/test_execution_spot.py=6b6fcdaa4c0e2639405f371a80b2d4a707ef6038b6ca6285d812a32922260003"
  "nautilus_core/tests/unit_tests/execution/test_engine.py=6ac144c1cc2838511ca72016662f463bd4d006cc330d7410f27a07de92a5a198"
  "nautilus_core/tests/unit_tests/live/test_execution_engine.py=3567edbc8a81709c15f5fab2265a32ffc1646a9d10974dcffcd5744cc2ec0b53"
  "tests/test_sdk_force_exit_cache_authoritative.py=d32ec3699f0bbeede1cf843f3a1030d8af1802638a41f4ffa91868f63342afbf"
  "scripts/build-nautilus-wheel.sh=52fbd6aa3f6fed1c36ac682f900c16b754f97bed8ba12d6b4148543a88a1a15f"
  "runner/Dockerfile=b23551af733257779769c4ce1e13ea8131fcebab38c140a92f3c3e917be48563"
  "runner/Dockerfile.ntcore-wheel=227929117bea01df740ccdefa071c21e1bcac322b67bd10727ae0172cbf7a90d"
  "nautilus_core/rust-toolchain.toml=b1de581368035db80c693eda64567b0e59252e3584d3749361d837c757b809e7"
  "runner/release-build-materials.env=d927d1db429bffd2c4678ee202af02c1b85b9c21dcfac66ad1931bed8a0d70ad"
  "runner/requirements-ntcore-build.lock=7665be65696c360377b97df8299cd50102ee749ecefb573a054436c84f4877ab"
  "runner/requirements-runtime.lock=751f20946565aadb3d7e5d309b26545f2a7f9c54cb6704b78ccd11d7c4c0790f"
)

PHASE4_TASK44_STRATEGIES_SOURCE_SHA256=(
  "strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py=0aa3308e5e8178ea71c40573a05f83de074f7a4ddbe64a07c9ad6f7825048000"
  "strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py=578e8ff5d456b98005942e4ad100c63fb24b903121cf7b849cc1ff3b860e4834"
  "strategies/S3/S3_MacheteV8b_Binance/tests/test_capacity_drift_guard.py=87b58d5f73746bd16ecbdac4e842c529eaea466c27a26f4d829fc9e99f59605d"
  "strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py=fd843c051f4aeb1e86288260779a9a0e0ead5a867490f0dd5d5eb35882fd09ed"
  "strategies/S4/S4_RalliV1_Binance/tests/test_pending_state_registration.py=bbaa8a7e1e70ad15ae3227cb813d3506250cfb301b57310034da0ff19bb9385a"
  "strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py=fc353a0e6c5343dac85679cc00401a89f619e1b69b52bb830daab2dd35df30bd"
  "strategies/S5/S5_ElliotV5HO_30m_Binance/tests/test_pending_state_registration.py=013fce7fa2adfad95484ff78fd0c4ee8e739c8c3da25a00d741b45661bac09d2"
  "strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py=10a951fa680719e49bf913ea5a99b4f416a6d42e422b84b50191908f5a86825c"
  "strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py=d10760888b5f9392d380bb580cf1f933d2551d2567de0303b119d8bc3f2ef81a"
  "strategies/S8/S8_ElliotV5HO_5m_Binance/tests/test_regime_integration.py=0799884f880a670d1009be1a47cbda9d9a81b7aeb6602eb621b3785d9a4b6b90"
  "strategies/run.py=a785c64467ec849579bbc2ec26b19d478248ca893535f6f76f4c1dc7f2a1ee35"
  "strategies/shared/fill_handlers.py=f7d5ea716ab3abfab6c3f78981b6102c7d6a1903d2dd9e71fb112837017a8544"
  "strategies/shared/futures_risk.py=043bf4798cb976810b71632b4828d98458e59685cd0f609ecd00540ad7c81734"
  "strategies/shared/nui_bridge_actor.py=c1b30587c8c8bf23baea72d6abfe170be7350b2c15d82943588737a9c3d26c14"
  "strategies/shared/order_sizing.py=e041bd3ee2d8c42f9f5a3c069b43d85c38550823e9d2264fbd89ed8e0d43274c"
  "strategies/shared/strategy_capital.py=ba76568b3337268bad90ab52574d663d41c0318d83f6d50fcfa51304b6876ae7"
  "strategies/shared/tests/test_fill_handlers.py=86897afc9e61e809cbedbe785a1b824824435ed1660c039d3c59bfc3fe4a050a"
  "tests/test_capital_reservation_lifecycle.py=3d034b73ae45a5fe4f64837e2afb908ff00cc4e90691ea21e14cc7a887676fd1"
  "tests/test_fixed_capital_authorization.py=35a9797e7828ef99398824d0c1887a113e0e9920d8a28da6e919ede04db00428"
  "tests/test_futures_risk.py=1409eafd6b15369d57a6519f07f730ddd440ac050dfff35fe4883e793d7c385f"
  "tests/test_order_sizing.py=546ebfa9b04f41df0463b964113286b4557d6215a8432cbc202d37882d63fa32"
  "tests/test_phase3_fill_funding_evidence.py=1725f857d65c4b0673f1e4b219ccb29c395d6473be5a7c3e52810805b9df4157"
  "tests/test_s11_order_cancel_coverage.py=cb18eaf5bb11af494007c0dc43be7e4fd991ed98a6cb0f30fb7afaac0006924c"
  "tests/test_s6_live_stop_regressions.py=65115e9ec9664477dbaca9ac269082be60b91c73c2f0f65a7be72bdc90fd6072"
  "tests/test_strategy_accounting_entry_paths.py=567da48f5e033fde9e5fba936bab63943bfcf6c3aedf62c90fd83e64c4f0071e"
  "tests/test_strategy_accounting_runner.py=9bbfec5910d4bd999854803a40729d3526ae1b054989527783da08ab55f57995"
)

PHASE4_CHECKPOINT_ABSENT=()

PHASE4_TASK45_NT_SOURCE_SHA256=(
  "alembic/versions/016_fixed_capital_reservations.py=2d6d98a5fe7017d90e91c278682d0a0f01ca15bd884e8a47a0e1c89456e8e330"
  "scripts/role-separation-grants.sql=bde9c26a5d681a53a05f9a5c3e0aa56651e9147b79d6184d318086152fde45ae"
  "nui/sdk/settings.py=cd100fcfd35e998474ba51e1d5a8dd3f385f7bc5da66da3d961f9f3f587f481c"
  "nui/manager/accounting_admin.py=e2de8b6f5efd0cbc14939b445be38317221ae24ac42a94e47b7f35df1fbeaeaa"
  "nui/manager/routers/accounting.py=f13c3a4061e1bb92581ede281664d5c883bf85053ffc2721dd226375ef8fe3eb"
  "nui/manager/routers/reports.py=692d13353e3e1382003d4b886838dfae75353a3eb2364dce334f5935f2bf129a"
  "nui/manager/static/v3/data/nt_data.js=b6e561e91907b044396c5b6e07839e1b209bda91a43dc70dbf5e1536d048a10d"
  "nui/manager/static/v3/components/v3_app.jsx=d3e66f0a0a9a8b03dddf2a884a770304bc654350d4ce834dbf92e0457b34c1a0"
  "nui/manager/static/v3/components/v3_ext.jsx=38607ef79b9538fbdbe87f779f6c754829a61390eca46c6dd05c4eb5b53516c8"
  "nui/manager/static/v3/dist/v3_app.js=ea78ec31ff53bc7e977cabff36dde47104171df97cf8bba881c32aa8b83f8e51"
  "nui/manager/static/v3/dist/v3_ext.js=4dd54097debb119f877f1a5ae2c2bfdfea438c2398b41eecbac92da56674d11b"
  "ops/telegram-relay/queries.py=021f0fe813867df61c92b34beca907004f6b5d882ab1effdb88b4d01a411e736"
  "ops/telegram-relay/bot_handler.py=79cabdc9a3ebb91d9a33c219fb4d958aadcf473d6cfe4b57421a44ffb29c8296"
  "tests/accounting/test_016_fixed_capital_reservations.py=5c6a5887399c64b86326d54a24a4c38c5f8db56cf0a45bbfb62ab865eb4ac768"
  "tests/accounting/test_capital_adjustment_api.py=d4816b82682d4ae7c3957d1faf5d5e53310980d3ecf2bfc48ccaca371e620d2e"
  "tests/accounting/test_capital_transfers_atomic.py=c1b0e1ba8c65916adeb01cb1bf573f7dbe52e2c9e61008d2b7fedc8842a8885b"
  "tests/accounting/test_reservation_concurrency_pg.py=10d39bf62a7045edd5d42126bd52281bac8dedd963c627bf1a3194edf685bb5c"
  "tests/accounting/test_strategy_wallet_api.py=473671a6b97e9b0213cd66f3b4ee5f7e862c0ef220e86d6244459bb607f4744c"
  "tests/test_capital_summary_core_projection.py=ad8e1bf4f29f0ca7f96db9af3a9ea6741d88e163ba2331841a615b2a958ca34b"
  "tests/test_frontend_build.py=ee9d9f8ec65f0c26b58c94647fe227b2ddc0e137805875b057e2b9aca62fe898"
  "tests/test_p1_05_role_separation_grants.py=610ddf29d010568f75d69b4754b719b93d154425c3af6faaa2215f8c0a1a8a13"
  "tests/test_sdk_settings.py=685bf59a4e06fd288adbc413af2988ae369f90c345c3d4ce247ad1c51e6fd71c"
  "tests/ui/accounting_strategy_wallets_manager.spec.js=47624297b5978a0323b074194a026e81010e95b626416366cb46ba0eb8413abb"
  "tests/ui/manager_db_fixture_server.py=179951d949eea3cb5db716a1ac1d80fbb9b815779d8b4a5afa09cf199d564a15"
)

PHASE4_TASK46_NT_BUILD_INPUT_SHA256=(
  ".dockerignore=bc2b60c2ce7f6a255d7c5daec5bf4a7f2f603a816de49011b43e84e852abe915"
  "runner/Dockerfile=b23551af733257779769c4ce1e13ea8131fcebab38c140a92f3c3e917be48563"
  "nui/manager/Dockerfile=79eddbb0f2b43b3ba8716fc2918e82a3087342c910124591d56ebfcb6d2626cf"
  "nui/manager/requirements.txt=4f03b67827f95b64dd2c11eb166f8c9bd5fa6c979753c89f4693b9cce595ac6a"
  "nui/manager/static/v3/package.json=b3dd3cc6bb726ffb0b2bf751b43158abab8318193eba0f747809b8c1bebbf712"
  "nui/manager/static/v3/package-lock.json=8af32064ab363e5538fa9daf2451c66e70ef11f5f223a646a32b7f841d4b7377"
  "nui/manager/static/v3/.babelrc.json=da49b2f14c2e3c1c4724968d2db920861557065ab7f76c7db947659a9684773c"
  "ops/telegram-relay/Dockerfile=7da52970abe72216ddefab39f426d8955aded87474e8d8b18c3bc5c5951894d0"
  "ops/telegram-relay/requirements.txt=fe9e7f0e6fcb2f9051e0813c8beb2e1f4878c665d497826dcbc8d97414a7850c"
)

PHASE4_TASK47_COORDINATOR_BUILD_INPUT_SHA256=(
  ".dockerignore=bc2b60c2ce7f6a255d7c5daec5bf4a7f2f603a816de49011b43e84e852abe915"
  "docker-compose.yml=352f847ccefe9beca4f91c9fb259b1ed5038138250ad21d397ec74e7c8ac542f"
  "nui/manager/accounting_admin.py=e2de8b6f5efd0cbc14939b445be38317221ae24ac42a94e47b7f35df1fbeaeaa"
  "nui/manager/routers/accounting.py=f13c3a4061e1bb92581ede281664d5c883bf85053ffc2721dd226375ef8fe3eb"
  "ops/accounting-coordinator/Dockerfile=7594bac1ff4d9b5c31c96aed86c3e579f719677f770ea00cde2e404f56918a2b"
  "ops/accounting-coordinator/Dockerfile.dockerignore=5deb53be8bee58b74c555b477a48647a8d2d44e0a92551558fa3b3037f1c99e5"
  "ops/accounting-coordinator/requirements.txt=85d24bf1d03f2a12469e8c6497a0c4b65744c466551174e56cb46100082ce377"
  "ops/accounting-coordinator/main.py=578b60ff5a7f511d70d21982c600dbb62398491c4108956615c8a1112f5c507d"
  "ops/accounting-coordinator/repository.py=bdb9a9c16e1d329adf70e11655e703f30825dd61111ad8c2b1d029c356f70da8"
  "alembic/versions/011_accounting_observation.py=c9ff12f6beb258cd72cd46e951443d46317e7bbe77ee142f37cfc71be294771c"
  "alembic/versions/017_epoch_scoped_accounting_ingestion.py=2300d5217a9042dbfe457478d2fa05fad86f3d2ad7c8554e1fe4165e21e85145"
  "alembic/versions/018_epoch_owned_accounting_progress.py=536fe83f71cc5e8b7e96b0435e6688e9f873a63e30dfccc8f0a5d329e6641c2e"
  "ops/accounting-coordinator/ledger.py=4d7ac5d5a43d1328de55ef9d250817d3b35c30151902cce21a298acda17416c0"
  "ops/accounting-coordinator/reconciliation.py=8899a2a89831390374d6e52dfdd2765ce2f21d8582192cbad731f5f50ae27383"
  "ops/accounting-coordinator/attribution.py=3de060636c3b3bf7ea0e6f2d10e67acc05dbf0b939086c7f0b9e91c892428907"
  "nui/sdk/accounting_types.py=30bc5073a209e6c08d50e858e072a5bb50fa488b0d07fbac833c576681fd4b69"
  "nui/sdk/dsn.py=6f9ad4c3cf3d2c701c0e1d6e820fde76f16077cd42b4d8fbb25e72ec634b595f"
  "nui/sdk/risk_calendar.py=e87047bfa559a25a0d65e0be16653db0884ad220ac4afc05bd74f5d89fa87704"
  "nui/sdk/settings.py=cd100fcfd35e998474ba51e1d5a8dd3f385f7bc5da66da3d961f9f3f587f481c"
  "nui/sdk/venue_binance.py=9770f66a97100a2c5497312e85aa331ef856fc73ba6761884f32265522d3f5d1"
  "tests/accounting/test_accounting_reset_api.py=ba070a25d5dcab56f8f0d8bb230914d16e3fc197c5340c1f2f8639d3e76f2a3b"
  "tests/accounting/test_011_accounting_observation.py=0a314b98ee3b9673be3c8382cbd1fc3c71b84b5cb67787386932817f1826190c"
  "tests/accounting/test_012_accounting_journal.py=92beaeda1702fb9f6bda0f0c16c4779649bf0e4264ac25858647733823b87e3f"
  "tests/accounting/test_014_strategy_accounting.py=cc518bef9eb90753199a288b3e5fee060573400105735d80f5e3ed3ddb5de864"
  "tests/accounting/test_015_nui_pnl_misattribution.py=63e8da5d1f31e1b3c51c6ffd4beeb98dfbad9652f1e1120da29e4105222cd574"
  "tests/accounting/test_capital_transfers_atomic.py=c1b0e1ba8c65916adeb01cb1bf573f7dbe52e2c9e61008d2b7fedc8842a8885b"
  "tests/accounting/test_observation_coordinator.py=018e23df18eaec87541a6537b5149045a2d03358925cabf4ba771096217f651e"
  "tests/accounting/test_restart_same_epoch.py=0ccedfb41e5245124abfbbba4c8a49c64e646bb06631c5dfba5476eb36fdd0dc"
  "tests/accounting/test_017_epoch_scoped_accounting_ingestion.py=023f9b9cc445108deab53cc07a7d9e1028858423888000dbd1589bcd147b08f3"
  "tests/accounting/test_018_epoch_owned_accounting_progress.py=2f6683b4a323ff0b17760afea6474c3e0910f72e4535f42dc93d6807d5b6c66d"
)

PHASE4_TASK47_REPAIR_NT_SOURCE_SHA256=(
  "alembic/versions/019_accounting_source_settlement.py=b04d4fcdd50cc4b0adb340632406ad7cad98d0291a56786955ba41b61896bc4f"
  "ops/accounting-coordinator/main.py=58b254ab0ade1835b1885d7c9062811f0d7d82fe4d56f467b382674dd9301fde"
  "ops/accounting-coordinator/repository.py=ef7326bc7832bd1912da45e755b0844ecfa31d94b6fe4c8414ffcd1edf554c90"
  "nui/manager/routers/reports.py=7f254faa2c32ac3f9d61e44983652e1e96b533d7f44032fc5a9607cea9b7280a"
  "nui/manager/static/v3/components/v3_app.jsx=264350478bdbf73adbbdf6594e310745bccebeb8b5fe4dcf52def9d97d3c2b13"
  "nui/manager/static/v3/dist/v3_app.js=3d7a7b51b7461a01978b30cab0ca5deea099e83396d60829c10aebd03ab30c6b"
  "tests/accounting/test_011_accounting_observation.py=539cc430be8a7777b2f690aa236decb9c9dec8d0b7d92bc4ea0e6936e3a9bf08"
  "tests/accounting/test_012_accounting_journal.py=c1c8e1f4ef08020c204e2f7f80d581de0129872d7f1481ebd26f50bbdeace0fa"
  "tests/accounting/test_014_strategy_accounting.py=8fc688bdf5bc463eba830cb354bf288f7f46880b97d6917165f5d0f419d44412"
  "tests/accounting/test_015_nui_pnl_misattribution.py=3b7802be57cfe6d11a7e5b427cce233de1c2d406a0c81e55152dea985f10911f"
  "tests/accounting/test_017_epoch_scoped_accounting_ingestion.py=d517fa9bff43b71bfba663bb138ef1d0950919ec1a0aaf0ac90e0849de0946fb"
  "tests/accounting/test_018_epoch_owned_accounting_progress.py=2a800ad9b4cbb78607a48ad6b70721701d608259fc28c2ca3b4a5a0ef9b4b37a"
  "tests/accounting/test_019_accounting_source_settlement.py=454a7aa008e2a570441f99fe1dd2c58488454c136fb9d381da539449383399e9"
  "tests/accounting/test_capital_transfers_atomic.py=d4706f15f87299f278f03e0297fa366c3980887c0c1a0ee066c0ab045cf2917a"
  "tests/accounting/test_observation_coordinator.py=72099b0c45ee4023d9ef2c24d21da0715672b8218d9ed59c4f3e9377ae9c5400"
  "tests/accounting/test_reservation_concurrency_pg.py=bd8c18f26935c91917f17d89ff7af8aba459fce7a7ad159bc0583789462c5842"
  "tests/accounting/test_restart_same_epoch.py=60d3d428047a3203785e0cf5f090e3956c47bf883aacf560c9180bcf498a34a2"
  "tests/accounting/test_strategy_wallet_api.py=51fcd6da6c830d5c49836acb61908d4b389e48d1f6ede66736900dd8a784b5ab"
  "tests/test_capital_summary_core_projection.py=e7b795ec1150d5f74b23d813686b09a0267ee608204795d43892562cbd6abd79"
  "tests/ui/accounting_strategy_wallets_manager.spec.js=5b728a5d1c9d0394e30416a43ceac867f3b58316d60171a777c8949b56c451e8"
)

PHASE4_TASK47_REPAIR_STRATEGIES_SOURCE_SHA256=(
  "strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py=3341119a9a39d80845c3347be970b5e5d963bbb2334e2d8eab56baeb06f16972"
  "strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py=ff666094170980052d3dcc5d39172fdd41ecbc7db8803284744fe39a318fb4cc"
  "strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py=9f1141ddf9406445decdeb7965ee030cc4d1d20b3f041912b0fbeffddea90534"
  "strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py=caa2b58b09610659a69954217f1c45ea3814dd61fc2ee58d0f2e923ede0d8a74"
  "strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py=fa580c33eda27ec01f516cf00f022ee36a776ecae9c9c65eb6d930896f74016b"
  "strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py=584eaf85d1a00049c6282dcdd8a56b1d54aaefb9aa47ca1993eb11e8a8e0f4ef"
  "strategies/shared/strategy_capital.py=de7accafcaddab09e3a222e743b7d0293b5cc906238f3daca8fba53eb5eac42f"
  "tests/test_fixed_capital_authorization.py=49dd181edf71a99671e04446264f70bffe2d9a6aecb396aa3f594a2deabfd4c8"
  "tests/test_strategy_accounting_entry_paths.py=71877998d6d6569b9400d4217a4cedfe024c76e7b8ac3336eb35bf68386d4b24"
)

PHASE4_TASK47_IMMUTABLE_NT_SOURCE_SHA256=(
  "alembic/versions/014_extend_strategy_accounting.py=17ff8bd3145c6ac1465c5c02d72ad18d2f5b3e9f25c2ca74aaffc701a1c79312"
  "alembic/versions/015_fix_nui_pnl_misattribution.py=f0cbf7368ad78c803c0a116eeb28e142f42464aa92e309285d51f0a6485c3685"
  "alembic/versions/016_fixed_capital_reservations.py=2d6d98a5fe7017d90e91c278682d0a0f01ca15bd884e8a47a0e1c89456e8e330"
)

PHASE4_OPERATOR_OVERLAY_CHECKPOINTS=(
  at-v11-ho.yml
  s3-machete-v8b.yml
  s4-ralli-v1.yml
  s5-elliot-v5ho-30m.yml
  s8-elliotv5ho-5m.yml
)

usage() {
  echo "usage: $0 [--list|--check-planned|--verify-build-inputs|--build-task47-coordinator] phase1|phase2|phase3|phase4" >&2
}

release_tree_sha256() {
  git -C "$ROOT_DIR" ls-tree -r -z --full-tree HEAD \
    | sha256sum \
    | awk '{print $1}'
}

verify_nt_release_source() {
  local expected_head="${1:-}"
  local actual_head status_record status_code relative
  local dirty=()
  local unexpected_build_material=()

  if ! git -C "$ROOT_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "NT-V3 release source is not a readable git checkout: $ROOT_DIR" >&2
    return 3
  fi
  actual_head="$(git -C "$ROOT_DIR" rev-parse HEAD)"
  if [[ -n "$expected_head" && "$actual_head" != "$expected_head" ]]; then
    echo "NT-V3 release source HEAD changed: expected=$expected_head actual=$actual_head" >&2
    return 3
  fi
  if ! git -C "$ROOT_DIR" status --porcelain=v1 -z --untracked-files=all >/dev/null; then
    echo "Unable to verify NT-V3 release source status: $ROOT_DIR" >&2
    return 3
  fi
  while IFS= read -r -d '' status_record; do
    status_code="${status_record:0:2}"
    relative="${status_record:3}"
    if [[ "$status_code" == "??" ]]; then
      case "$relative" in
        docs/sys_docs/_forensics/accounting/phase3/*.md | \
        docs/sys_docs/_forensics/accounting/phase4/*.md | \
        docs/sys_docs/_forensics/accounting/phase4/task46-local-verification/* | \
        test-results/*)
          continue
          ;;
      esac
    fi
    dirty+=("$relative")
  done < <(git -C "$ROOT_DIR" status --porcelain=v1 -z --untracked-files=all)

  if [[ ${#dirty[@]} -ne 0 ]]; then
    echo "NT-V3 release source must be clean before provenance or build:" >&2
    printf '  %s\n' "${dirty[@]}" >&2
    return 3
  fi

  while IFS= read -r -d '' relative; do
    relative="${relative#"$ROOT_DIR/"}"
    case "$relative" in
      runner/wheelhouse/.gitkeep | \
      runner/wheelhouse/amd64/nautilus_trader-*.whl | \
      runner/wheelhouse/arm64/nautilus_trader-*.whl | \
      runner/wheelhouse/amd64/ntcore-build-materials.txt | \
      runner/wheelhouse/arm64/ntcore-build-materials.txt)
        continue
        ;;
    esac
    unexpected_build_material+=("$relative")
  done < <(find "$ROOT_DIR/runner/wheelhouse" -type f -print0 2>/dev/null || true)
  if [[ ${#unexpected_build_material[@]} -ne 0 ]]; then
    echo "NT-V3 release source contains unexpected pre-existing build material:" >&2
    printf '  %s\n' "${unexpected_build_material[@]}" >&2
    return 3
  fi

  BUILD_INPUT_TREE_SHA256="$(release_tree_sha256)"
  if [[ ! "$BUILD_INPUT_TREE_SHA256" =~ ^[a-f0-9]{64}$ ]]; then
    echo "Unable to calculate NT-V3 build input tree SHA-256" >&2
    return 3
  fi
  echo "build input tree sha256: $BUILD_INPUT_TREE_SHA256"
}

print_command() {
  printf '  '
  printf '%q ' "$@"
  printf '\n'
}

list_phase1() {
  echo "manager-sdk-schema"
  print_command python3 -m pytest -q "${MANAGER_SDK_SCHEMA_TESTS[@]}"
  echo "source-schema-reuse"
  print_command python3 -m pytest -q tests/accounting/test_release_lane.py -k \
    "hard_do_not_create_registry or designated_reuse_seams_remain_canonical"
  echo "safety-regressions"
  print_command python3 -m pytest -q "${SAFETY_TESTS[@]}"
  echo "strategy-safety-regressions (when STRATEGIES_REPO is set)"
  print_command python3 -m pytest -q "${STRATEGY_TESTS[@]}"
  echo "vendored-core (runner build: NT_CORE_BUILD_MODE=local)"
  print_command docker build --build-arg NT_CORE_BUILD_MODE=local \
    -f runner/Dockerfile .
  print_command python -m pytest -q --import-mode=importlib "${CORE_TESTS[@]}"
  echo "selected-ui"
  print_command docker build -t nt-v3-accounting-postgres-test -f postgres/Dockerfile .
  print_command npx playwright test --config tests/ui/playwright.config.js "${UI_TESTS[@]}"
}

list_phase2() {
  echo "phase2-schema"
  print_command python3 -m pytest -q "${PHASE2_SCHEMA_TESTS[@]}"
  echo "phase2-ledger"
  print_command python3 -m pytest -q "${PHASE2_LEDGER_TESTS[@]}"
  echo "phase2-reset-restart"
  print_command python3 -m pytest -q "${PHASE2_RESET_RESTART_TESTS[@]}"
  echo "phase2-calendar"
  print_command python3 -m pytest -q "${PHASE2_CALENDAR_TESTS[@]}"
  echo "phase2-rebuild-reconciliation"
  print_command python3 -m pytest -q "${PHASE2_REBUILD_RECONCILIATION_TESTS[@]}"
  echo "phase2-reuse-do-not-create"
  print_command python3 -m pytest -q tests/accounting/test_release_lane.py -k \
    "hard_do_not_create_registry or designated_reuse_seams_remain_canonical"
  echo "phase2-ui-screenshot-chain"
  echo "  patterns: tests/ui/accounting_*.spec.js tests/ui/identity_repair*_manager.spec.js"
  print_command docker build -t nt-v3-accounting-postgres-test -f postgres/Dockerfile .
  print_command npx playwright test --config tests/ui/playwright.config.js "${UI_TESTS[@]}"
}

print_phase3_planned_section() {
  local section=$1
  shift
  echo "$section (planned; not collected at Task 3.5 checkpoint)"
  local path
  for path in "$@"; do
    printf '  path: %s\n' "$path"
  done
}

list_phase3() {
  echo "phase3-schema (Task 3.1 collected)"
  printf '  path: %s\n' "${PHASE3_SCHEMA_TESTS[@]}"
  print_command python3 -m pytest -q \
    tests/accounting/test_014_strategy_accounting.py \
    tests/accounting/test_015_nui_pnl_misattribution.py \
    tests/test_p1_05_role_separation_grants.py
  echo "  revision: 014_extend_strategy_accounting; down_revision: 013_accounting_transfer_type"
  echo "  revision: 015_fix_nui_pnl_misattribution; down_revision: 014_extend_strategy_accounting"
  echo "phase3-client-sdk (Task 3.2 collected)"
  printf '  path: %s\n' "${PHASE3_CLIENT_SDK_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE3_CLIENT_SDK_TESTS[@]}"
  echo "phase3-attribution (Task 3.3 collected)"
  printf '  path: %s\n' "${PHASE3_ATTRIBUTION_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE3_ATTRIBUTION_TESTS[@]}"
  echo "phase3-wallet (Task 3.4 collected)"
  printf '  path: %s\n' "${PHASE3_WALLET_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE3_WALLET_TESTS[@]}"
  echo "phase3-reset (Task 3.5 collected)"
  printf '  path: %s\n' "${PHASE3_RESET_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE3_RESET_TESTS[@]}"
  echo "phase3-core (Task 3.1 collected; runner build: NT_CORE_BUILD_MODE=release-wheel)"
  printf '  path: %s\n' "${PHASE3_CORE_TESTS[@]}"
  echo "phase3-task46-runner-reuse (same HEAD and validated provenance labels)"
  print_command docker image inspect nt-v3-accounting-task46-runner:current-NT-short-head
  echo "  standalone fallback only when the exact Task 4.6 runner is absent"
  print_command ./scripts/build-nautilus-wheel.sh
  print_command docker build --build-arg NT_CORE_BUILD_MODE=release-wheel \
    -f runner/Dockerfile .
  print_command python -m pytest -q --import-mode=importlib "${PHASE3_CORE_TESTS[@]}"
  echo "phase3-strategies (Tasks 3.2+3.3 paths/evidence collected; STRATEGIES_REPO required)"
  printf '  path: Nautilus_Strategies/%s\n' "${PHASE3_STRATEGIES_TESTS[@]}"
  print_command env PYTHONPATH='${STRATEGIES_REPO}' python3 -m pytest -q \
    "${PHASE3_STRATEGIES_TESTS[@]}"
  print_phase3_planned_section phase3-strategies-later "${PHASE3_STRATEGIES_PLANNED[@]}"
  echo "phase3-ui (Task 3.4 collected)"
  printf '  path: %s\n' "${PHASE3_UI_TESTS[@]}"
  printf '  path: %s\n' "${PHASE3_UI_CONTRACT_TESTS[@]}"
  print_command npm --prefix nui/manager/static/v3 run build
  print_command python3 -m pytest -q "${PHASE3_UI_CONTRACT_TESTS[@]}"
  print_command npx playwright test --config tests/ui/playwright.config.js \
    "${PHASE3_UI_TESTS[@]}"
  echo "phase3-later-task-checkpoint"
  print_command bash scripts/test-accounting-release.sh --check-planned phase3
  echo "phase3-settings-reuse-contract"
  print_command python3 -m pytest -q \
    tests/accounting/test_release_lane.py::test_phase3_plan_is_explicitly_scoped \
    tests/accounting/test_release_lane.py::test_phase3_checkpoint_is_clear_before_feature_artifacts_exist \
    tests/accounting/test_release_lane.py::test_phase3_checkpoint_rejects_materialized_planned_artifact \
    tests/accounting/test_release_lane.py::test_phase3_checkpoint_accepts_collected_reset_artifacts \
    tests/accounting/test_release_lane.py::test_preflight_validates_resolved_runner_environment_not_raw_occurrences \
    tests/accounting/test_release_lane.py::test_phase3_platform_and_runner_mode_wiring_defaults_off \
    tests/accounting/test_release_lane.py::test_hard_do_not_create_registry \
    tests/accounting/test_release_lane.py::test_phase3_hard_do_not_create_registry \
    tests/accounting/test_release_lane.py::test_phase3_wallet_route_guard_catches_decorator_bypass_forms \
    tests/accounting/test_release_lane.py::test_designated_reuse_seams_remain_canonical \
    tests/test_sdk_settings.py::test_from_env_defaults_when_unset \
    tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_accepts_only_supported_values \
    tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_defaults_off_and_is_immutable \
    tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_rejects_unsupported_values \
    tests/test_sdk_settings.py::test_settings_imports_from_runner_sdk_bind_mount_topology \
    tests/test_sdk_settings.py::test_settings_uses_unambiguous_package_relative_risk_calendar_import
}

list_phase4() {
  echo "phase4-settings (Task 4.1 collected; CAPITAL_RESERVATION_MODE default off)"
  printf '  path: %s\n' nui/sdk/settings.py "${PHASE4_SETTINGS_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE4_SETTINGS_TESTS[@]}"
  echo "phase4-compose (Task 4.1 tracked evidence only: base services + tracked S11/template)"
  printf '  path: %s\n' docker-compose.yml scripts/preflight.sh \
    strategies.d/ns4dca-ctl.yml strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example
  print_command docker compose config
  echo "phase4-compose-tracked-s11 (Task 4.1 tracked evidence only)"
  print_command env STRATEGIES_DIR='${STRATEGIES_REPO}' docker compose \
    -f docker-compose.yml -f strategies.d/ns4dca-ctl.yml config
  echo "phase4-compose-runner-template (Task 4.1 tracked evidence only)"
  print_command env STRATEGIES_DIR='${STRATEGIES_REPO}' docker compose \
    -f docker-compose.yml -f strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example config
  echo "  fleet propagation is Task 4.7 deployment work"
  local operator_overlay
  for operator_overlay in "${PHASE4_OPERATOR_OVERLAY_CHECKPOINTS[@]}"; do
    printf '  operator overlay checkpoint: %s\n' "$operator_overlay"
  done
  echo "phase4-task44-strategies (Task 4.4 shared/fill/risk/six-path; STRATEGIES_REPO required)"
  printf '  path: Nautilus_Strategies/%s\n' "${PHASE4_TASK44_STRATEGIES_TESTS[@]}"
  print_command env PYTHONPATH='${STRATEGIES_REPO}' python3 -m pytest -q \
    "${PHASE4_TASK44_STRATEGIES_TESTS[@]}"
  echo "phase4-reuse-do-not-create (Task 4.1 collected)"
  print_command python3 -m pytest -q \
    tests/accounting/test_release_lane.py::test_phase4_reuses_existing_capabilities_without_parallel_owners
  echo "phase4-fixed-capital-reservations (Task 4.2 collected; Task 4.3P collected)"
  printf '  path: %s\n' alembic/versions/015_fix_nui_pnl_misattribution.py \
    alembic/versions/016_fixed_capital_reservations.py \
    alembic/versions/017_epoch_scoped_accounting_ingestion.py \
    alembic/versions/018_epoch_owned_accounting_progress.py \
    scripts/role-separation-grants.sql nui/manager/accounting_admin.py \
    nui/manager/routers/accounting.py "${PHASE4_TASK42_TESTS[@]}"
  echo "  revision: 015_fix_nui_pnl_misattribution; down_revision: 014_extend_strategy_accounting"
  echo "  revision: 016_fixed_capital_reservations; down_revision: 015_fix_nui_pnl_misattribution"
  echo "  revision: 017_epoch_scoped_ingestion; down_revision: 016_fixed_capital_reservations"
  echo "  revision: 018_epoch_owned_progress; down_revision: 017_epoch_scoped_ingestion"
  print_command python3 -m pytest -q "${PHASE4_TASK42_TESTS[@]}"
  echo "phase4-task43-sdk (Task 4.3A collected)"
  printf '  path: %s\n' nui/sdk/client.py "${PHASE4_TASK43_SDK_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE4_TASK43_SDK_TESTS[@]}"
  echo "phase4-task45-manager-backend (Task 4.5 API/Telegram contracts)"
  printf '  path: %s\n' "${PHASE4_TASK45_MANAGER_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE4_TASK45_MANAGER_TESTS[@]}"
  echo "phase4-task45-frontend-build (Task 4.5 deterministic dist)"
  print_command npm --prefix nui/manager/static/v3 run build
  echo "phase4-task45-frontend-contract (Task 4.5 source/dist/settings)"
  printf '  path: %s\n' "${PHASE4_TASK45_FRONTEND_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE4_TASK45_FRONTEND_TESTS[@]}"
  echo "phase4-task45-ui (Task 4.5 full mandatory screenshot protocol)"
  printf '  path: %s\n' tests/ui/accounting_strategy_wallets_manager.spec.js
  print_command npx playwright test --config tests/ui/playwright.config.js \
    tests/ui/accounting_strategy_wallets_manager.spec.js
  echo "phase4-task8-income-identity (account namespace + incomeType + tranId)"
  printf '  path: %s\n' "${PHASE4_TASK8_IDENTITY_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE4_TASK8_IDENTITY_TESTS[@]}"
  echo "phase4-task46-manager-image (Task 4.6; one exact manager/NUI image)"
  print_command docker build \
    --build-arg NTV3_BUILD_COMMIT=current-NT-HEAD \
    --build-arg NTV3_BUILD_BRANCH=codex/binance-accounting-phase4-integration \
    --build-arg NTV3_BUILD_DATE=current-release-UTC \
    --build-arg NTV3_BUILD_SOURCE=accounting-phase4-task46 \
    --label ntv3.build.input_tree_sha256=current-clean-HEAD-tree-sha256 \
    --label ntv3.release.component=manager \
    --tag nt-v3-accounting-task46-manager:current-NT-short-head \
    --file nui/manager/Dockerfile .
  echo "phase4-task46-telegram-relay-image (Task 4.6; one exact relay image)"
  print_command docker build \
    --label org.opencontainers.image.revision=current-NT-HEAD \
    --label org.opencontainers.image.source=accounting-phase4-task46 \
    --label ntv3.build.input_tree_sha256=current-clean-HEAD-tree-sha256 \
    --label ntv3.release.component=telegram-relay \
    --tag nt-v3-accounting-task46-telegram-relay:current-NT-short-head \
    --file ops/telegram-relay/Dockerfile .
  echo "phase4-task46-runner-wheel (Task 4.6; exactly one final wheel)"
  printf '  build input: %s\n' \
    scripts/build-nautilus-wheel.sh runner/Dockerfile \
    runner/Dockerfile.ntcore-wheel runner/release-build-materials.env \
    runner/requirements-ntcore-build.lock runner/requirements-runtime.lock \
    nautilus_core
  print_command bash scripts/test-accounting-release.sh --verify-build-inputs phase4
  print_command ./scripts/build-nautilus-wheel.sh
  echo "phase4-task46-runner-image (Task 4.6; exact release wheel image)"
  print_command docker build \
    --build-arg NT_CORE_BUILD_MODE=release-wheel \
    --build-arg NTV3_BUILD_COMMIT=current-NT-HEAD \
    --build-arg NTV3_BUILD_INPUT_TREE_SHA256=current-clean-HEAD-tree-sha256 \
    --build-arg NTV3_BUILD_MATERIALS_SHA256=current-materials-sha256 \
    --build-arg NTV3_BUILD_WHEEL_SHA256=current-wheel-sha256 \
    --build-arg NTV3_BUILD_SOURCE=accounting-phase4-task46 \
    --label ntv3.release.component=runner \
    --tag nt-v3-accounting-task46-runner:current-NT-short-head \
    --file runner/Dockerfile .
  echo "phase4-task46-installed-wheel (Task 4.3B collected; Task 4.6 /tmp importlib origin proof)"
  print_command docker run --rm --user 0 \
    --volume "${ROOT_DIR}/nautilus_core/tests:/opt/ntv3-venv/lib/python3.12/site-packages/tests:ro" \
    --volume "${ROOT_DIR}/nui:/release-test-deps/nui:ro" \
    --workdir /tmp --entrypoint /bin/sh \
    nt-v3-accounting-task46-runner:current-NT-short-head \
    -c 'python -c "import nautilus_trader.adapters.binance.config; import nautilus_trader.adapters.binance.execution; import nautilus_trader.adapters.binance.futures.execution; import nautilus_trader.execution.messages" && python -m pytest -q -p no:cacheprovider --import-mode=importlib /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_config_validation.py /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_execution_futures.py /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_execution_spot.py'
  echo "phase4-task46-component-content (exact manager/NUI and relay hashes/imports)"
  printf '  manager image path: %s\n' \
    /app/alembic/versions/016_fixed_capital_reservations.py \
    /app/alembic/versions/017_epoch_scoped_accounting_ingestion.py \
    /app/alembic/versions/018_epoch_owned_accounting_progress.py \
    /app/nui/manager/accounting_admin.py \
    /app/nui/manager/routers/accounting.py \
    /app/nui/manager/routers/reports.py \
    /app/nui/sdk/settings.py \
    /app/nui/manager/static/v3/data/nt_data.js \
    /app/nui/manager/static/v3/components/v3_app.jsx \
    /app/nui/manager/static/v3/components/v3_ext.jsx \
    /app/nui/manager/static/v3/dist/v3_app.js \
    /app/nui/manager/static/v3/dist/v3_ext.js
  printf '  relay image path: %s\n' /app/queries.py /app/bot_handler.py \
    /app/nui/sdk/settings.py
  print_command docker run --rm --workdir /tmp --env PYTHONPATH=/app \
    --entrypoint python \
    nt-v3-accounting-task46-telegram-relay:current-NT-short-head \
    -c 'import bot_handler, queries; assert bot_handler._fmt_usdt("0") == "$+0.00"; print(queries.__file__)'
  echo "phase4-task46-component-runtime-smokes (offline startup/import/dependency closure)"
  print_command verify_task46_component_runtime
  echo "phase4-task44-source-manifest (Task 4.4 NT-V3 immutable source identities)"
  for checkpoint in "${PHASE4_TASK44_NT_SOURCE_SHA256[@]}"; do
    printf '  sha256: %s\n' "$checkpoint"
  done
  echo "phase4-task44-strategies-source-manifest (Task 4.4 Strategies immutable source identities)"
  for checkpoint in "${PHASE4_TASK44_STRATEGIES_SOURCE_SHA256[@]}"; do
    printf '  sha256: Nautilus_Strategies/%s\n' "$checkpoint"
  done
  echo "phase4-task45-source-manifest (Task 4.5 collected)"
  for checkpoint in "${PHASE4_TASK45_NT_SOURCE_SHA256[@]}"; do
    printf '  sha256: %s\n' "$checkpoint"
  done
  echo "phase4-task46-source-manifest (Task 4.6 collected)"
  for checkpoint in "${PHASE4_TASK46_NT_BUILD_INPUT_SHA256[@]}"; do
    printf '  sha256: %s\n' "$checkpoint"
  done
  echo "phase4-task47-coordinator-image (Task 4.7 preparation; one isolated exact-head image)"
  print_command docker build \
    --label org.opencontainers.image.revision=current-NT-HEAD \
    --label org.opencontainers.image.source=accounting-phase4-task47 \
    --label ntv3.build.input_tree_sha256=current-clean-HEAD-tree-sha256 \
    --label ntv3.release.component=accounting-coordinator \
    --tag nt-v3-accounting-task47-coordinator:current-NT-short-head \
    --file ops/accounting-coordinator/Dockerfile .
  echo "phase4-task47-coordinator-content (exact embedded coordinator and SDK hashes)"
  printf '  coordinator image path: %s\n' \
    /app/main.py /app/repository.py /app/ledger.py /app/reconciliation.py \
    /app/attribution.py /app/nui/sdk/accounting_types.py /app/nui/sdk/dsn.py \
    /app/nui/sdk/risk_calendar.py /app/nui/sdk/settings.py \
    /app/nui/sdk/venue_binance.py
  echo "phase4-task47-coordinator-runtime-smoke (offline/read-only construction and dependency closure)"
  print_command verify_task47_coordinator_runtime
  echo "phase4-task47-coordinator-source-manifest (Task 4.7 preparation)"
  for checkpoint in "${PHASE4_TASK47_COORDINATOR_BUILD_INPUT_SHA256[@]}"; do
    printf '  sha256: %s\n' "$checkpoint"
  done
  print_command bash scripts/test-accounting-release.sh \
    --build-task47-coordinator phase4
  echo "phase4-task47-repair-backend (Task 4.7 offline source-settlement repair)"
  printf '  path: %s\n' "${PHASE4_TASK47_REPAIR_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE4_TASK47_REPAIR_TESTS[@]}"
  echo "phase4-task47-repair-frontend (deterministic source/dist and consumer contracts)"
  print_command npm --prefix nui/manager/static/v3 run build
  printf '  path: %s\n' "${PHASE4_TASK47_REPAIR_FRONTEND_TESTS[@]}"
  print_command python3 -m pytest -q "${PHASE4_TASK47_REPAIR_FRONTEND_TESTS[@]}"
  echo "phase4-task47-repair-ui (47-test mandatory screenshot protocol)"
  printf '  path: %s\n' tests/ui/accounting_strategy_wallets_manager.spec.js
  print_command npx playwright test --config tests/ui/playwright.config.js \
    tests/ui/accounting_strategy_wallets_manager.spec.js
  echo "phase4-task47-repair-strategies (exact final reviewed Strategies head)"
  printf '  reviewed head: %s\n' "$PHASE4_TASK47_REPAIR_STRATEGIES_HEAD"
  printf '  path: Nautilus_Strategies/%s\n' \
    "${PHASE4_TASK47_REPAIR_STRATEGIES_TESTS[@]}"
  print_command env PYTHONPATH='${STRATEGIES_REPO}' python3 -m pytest -q \
    "${PHASE4_TASK47_REPAIR_STRATEGIES_TESTS[@]}"
  echo "phase4-task47-repair-source-manifest (Task 4.7 offline repair)"
  for checkpoint in "${PHASE4_TASK47_REPAIR_NT_SOURCE_SHA256[@]}"; do
    printf '  sha256: %s\n' "$checkpoint"
  done
  echo "phase4-task47-repair-strategies-source-manifest (Task 4.7 offline repair)"
  for checkpoint in "${PHASE4_TASK47_REPAIR_STRATEGIES_SOURCE_SHA256[@]}"; do
    printf '  sha256: Nautilus_Strategies/%s\n' "$checkpoint"
  done
  echo "phase4-task47-immutable-migration-manifest (014/015/016 byte immutable)"
  for checkpoint in "${PHASE4_TASK47_IMMUTABLE_NT_SOURCE_SHA256[@]}"; do
    printf '  sha256: %s\n' "$checkpoint"
  done
  echo "Task 4.7 deployed observation images remain historical; no build, retag, latest-tag, or runtime action belongs to this repair contract"
  print_command bash scripts/test-accounting-release.sh --check-planned phase4
}

check_phase3_planned_artifacts() {
  local materialized=()
  local changed=()
  local checkpoint
  local digest_output
  local expected
  local actual
  local relative
  for relative in "${PHASE3_CHECKPOINT_ABSENT[@]}"; do
    [[ -e "$ROOT_DIR/$relative" ]] && materialized+=("$relative")
  done
  for checkpoint in "${PHASE3_CHECKPOINT_EXISTING_SHA256[@]}"; do
    relative="${checkpoint%%=*}"
    expected="${checkpoint#*=}"
    if [[ ! -f "$ROOT_DIR/$relative" ]]; then
      changed+=("$relative (missing)")
      continue
    fi
    if ! digest_output="$(sha256sum -- "$ROOT_DIR/$relative")"; then
      changed+=("$relative (unreadable)")
      continue
    fi
    actual="${digest_output%% *}"
    [[ "$actual" != "$expected" ]] && changed+=("$relative")
  done
  if [[ -n "${STRATEGIES_REPO:-}" ]]; then
    for relative in "${PHASE3_STRATEGIES_CHECKPOINT_ABSENT[@]}"; do
      if [[ -e "$STRATEGIES_REPO/$relative" ]]; then
        materialized+=("Nautilus_Strategies/$relative")
      fi
    done
  fi
  if [[ ${#materialized[@]} -eq 0 && ${#changed[@]} -eq 0 ]]; then
    return 0
  fi
  if [[ ${#materialized[@]} -ne 0 ]]; then
    echo "Phase 3 Task 3.5 checkpoint is stale; integrate planned later-task artifact into lane before claiming the lane passes:" >&2
    printf '  %s\n' "${materialized[@]}" >&2
  fi
  if [[ ${#changed[@]} -ne 0 ]]; then
    echo "Phase 3 Task 3.5 checkpoint is stale; integrate changed planned later-task artifact into lane before claiming the lane passes:" >&2
    printf '  %s\n' "${changed[@]}" >&2
  fi
  return 5
}

checkpoint_list_contains() {
  local needle="$1"
  shift
  local checkpoint
  for checkpoint in "$@"; do
    if [[ "${checkpoint%%=*}" == "$needle" ]]; then
      return 0
    fi
  done
  return 1
}

check_phase4_planned_artifacts() {
  local materialized=()
  local changed=()
  local task44_changed=()
  local task46_changed=()
  local task47_changed=()
  local task47_repair_changed=()
  local checkpoint relative expected actual digest_output
  local strategies_status strategies_head
  if [[ -z "${STRATEGIES_REPO:-}" ]]; then
    echo "STRATEGIES_REPO is required for the Phase 4 checkpoint" >&2
    return 3
  fi
  if ! git -C "$STRATEGIES_REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "STRATEGIES_REPO is not a readable git checkout: $STRATEGIES_REPO" >&2
    return 3
  fi
  if ! strategies_status="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
    echo "Unable to verify Strategies checkout status for Phase 4: $STRATEGIES_REPO" >&2
    return 3
  fi
  if [[ -n "$strategies_status" ]]; then
    echo "Strategies checkout must be clean for the Phase 4 checkpoint: $STRATEGIES_REPO" >&2
    return 3
  fi
  for relative in "${PHASE4_CHECKPOINT_ABSENT[@]}"; do
    [[ -e "$ROOT_DIR/$relative" ]] && materialized+=("$relative")
  done
  for checkpoint in "${PHASE4_TASK44_NT_SOURCE_SHA256[@]}"; do
    relative="${checkpoint%%=*}"
    expected="${checkpoint#*=}"
    if [[ ! -f "$ROOT_DIR/$relative" ]]; then
      task44_changed+=("$relative (missing)")
      continue
    fi
    digest_output="$(sha256sum -- "$ROOT_DIR/$relative")"
    actual="${digest_output%% *}"
    [[ "$actual" != "$expected" ]] && task44_changed+=("$relative")
  done
  for checkpoint in "${PHASE4_TASK44_STRATEGIES_SOURCE_SHA256[@]}"; do
    relative="${checkpoint%%=*}"
    if checkpoint_list_contains "$relative" \
      "${PHASE4_TASK47_REPAIR_STRATEGIES_SOURCE_SHA256[@]}"; then
      continue
    fi
    expected="${checkpoint#*=}"
    if [[ ! -f "$STRATEGIES_REPO/$relative" ]]; then
      task44_changed+=("Nautilus_Strategies/$relative (missing)")
      continue
    fi
    digest_output="$(sha256sum -- "$STRATEGIES_REPO/$relative")"
    actual="${digest_output%% *}"
    [[ "$actual" != "$expected" ]] \
      && task44_changed+=("Nautilus_Strategies/$relative")
  done
  for checkpoint in "${PHASE4_TASK45_NT_SOURCE_SHA256[@]}"; do
    relative="${checkpoint%%=*}"
    if checkpoint_list_contains "$relative" \
      "${PHASE4_TASK47_REPAIR_NT_SOURCE_SHA256[@]}"; then
      continue
    fi
    expected="${checkpoint#*=}"
    if [[ ! -f "$ROOT_DIR/$relative" ]]; then
      changed+=("$relative (missing)")
      continue
    fi
    digest_output="$(sha256sum -- "$ROOT_DIR/$relative")"
    actual="${digest_output%% *}"
    [[ "$actual" != "$expected" ]] && changed+=("$relative")
  done
  for checkpoint in "${PHASE4_TASK46_NT_BUILD_INPUT_SHA256[@]}"; do
    relative="${checkpoint%%=*}"
    expected="${checkpoint#*=}"
    if [[ ! -f "$ROOT_DIR/$relative" ]]; then
      task46_changed+=("$relative (missing)")
      continue
    fi
    digest_output="$(sha256sum -- "$ROOT_DIR/$relative")"
    actual="${digest_output%% *}"
    [[ "$actual" != "$expected" ]] && task46_changed+=("$relative")
  done
  for checkpoint in "${PHASE4_TASK47_COORDINATOR_BUILD_INPUT_SHA256[@]}"; do
    relative="${checkpoint%%=*}"
    if checkpoint_list_contains "$relative" \
      "${PHASE4_TASK47_REPAIR_NT_SOURCE_SHA256[@]}"; then
      continue
    fi
    expected="${checkpoint#*=}"
    if [[ ! -f "$ROOT_DIR/$relative" ]]; then
      task47_changed+=("$relative (missing)")
      continue
    fi
    digest_output="$(sha256sum -- "$ROOT_DIR/$relative")"
    actual="${digest_output%% *}"
    [[ "$actual" != "$expected" ]] && task47_changed+=("$relative")
  done
  for checkpoint in "${PHASE4_TASK47_REPAIR_NT_SOURCE_SHA256[@]}" \
    "${PHASE4_TASK47_IMMUTABLE_NT_SOURCE_SHA256[@]}"; do
    relative="${checkpoint%%=*}"
    expected="${checkpoint#*=}"
    if [[ ! -f "$ROOT_DIR/$relative" ]]; then
      task47_repair_changed+=("$relative (missing)")
      continue
    fi
    digest_output="$(sha256sum -- "$ROOT_DIR/$relative")"
    actual="${digest_output%% *}"
    [[ "$actual" != "$expected" ]] && task47_repair_changed+=("$relative")
  done
  for checkpoint in "${PHASE4_TASK47_REPAIR_STRATEGIES_SOURCE_SHA256[@]}"; do
    relative="${checkpoint%%=*}"
    expected="${checkpoint#*=}"
    if [[ ! -f "$STRATEGIES_REPO/$relative" ]]; then
      task47_repair_changed+=("Nautilus_Strategies/$relative (missing)")
      continue
    fi
    digest_output="$(sha256sum -- "$STRATEGIES_REPO/$relative")"
    actual="${digest_output%% *}"
    [[ "$actual" != "$expected" ]] \
      && task47_repair_changed+=("Nautilus_Strategies/$relative")
  done
  strategies_head="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"
  if [[ "$strategies_head" != "$PHASE4_TASK47_REPAIR_STRATEGIES_HEAD" ]]; then
    task47_repair_changed+=(
      "Nautilus_Strategies HEAD $strategies_head (expected $PHASE4_TASK47_REPAIR_STRATEGIES_HEAD)"
    )
  fi
  if [[ ${#task44_changed[@]} -eq 0 \
     && ${#materialized[@]} -eq 0 \
     && ${#changed[@]} -eq 0 \
     && ${#task46_changed[@]} -eq 0 \
     && ${#task47_changed[@]} -eq 0 \
     && ${#task47_repair_changed[@]} -eq 0 ]]; then
    return 0
  fi
  if [[ ${#task44_changed[@]} -ne 0 ]]; then
    echo "Phase 4 Task 4.4 source manifest is stale; review source drift before claiming it passes:" >&2
    printf '  %s\n' "${task44_changed[@]}" >&2
  fi
  if [[ ${#materialized[@]} -ne 0 || ${#changed[@]} -ne 0 ]]; then
    echo "Phase 4 Task 4.5 source manifest is stale; review source drift before claiming it passes:" >&2
    printf '  %s\n' "${materialized[@]}" "${changed[@]}" >&2
  fi
  if [[ ${#task46_changed[@]} -ne 0 ]]; then
    echo "Phase 4 Task 4.6 build-input manifest is stale; review source drift before claiming it passes:" >&2
    printf '  %s\n' "${task46_changed[@]}" >&2
  fi
  if [[ ${#task47_changed[@]} -ne 0 ]]; then
    echo "Phase 4 Task 4.7 coordinator build-input manifest is stale; review source drift before claiming it passes:" >&2
    printf '  %s\n' "${task47_changed[@]}" >&2
  fi
  if [[ ${#task47_repair_changed[@]} -ne 0 ]]; then
    echo "Phase 4 Task 4.7 repair manifest is stale; review final cross-repository source drift before claiming it passes:" >&2
    printf '  %s\n' "${task47_repair_changed[@]}" >&2
  fi
  return 5
}

LIST_ONLY=0
CHECK_PLANNED_ONLY=0
VERIFY_BUILD_INPUTS_ONLY=0
BUILD_TASK47_COORDINATOR_ONLY=0
ACTION="${1:-}"
if [[ "$ACTION" == "--list" ]]; then
  LIST_ONLY=1
  shift
elif [[ "$ACTION" == "--check-planned" ]]; then
  CHECK_PLANNED_ONLY=1
  shift
elif [[ "$ACTION" == "--verify-build-inputs" ]]; then
  VERIFY_BUILD_INPUTS_ONLY=1
  shift
elif [[ "$ACTION" == "--build-task47-coordinator" ]]; then
  BUILD_TASK47_COORDINATOR_ONLY=1
  shift
fi

PHASE="${1:-}"
if [[ $# -ne 1 ]]; then
  usage
  exit 2
fi
case "$PHASE" in
  phase1|phase2|phase3|phase4) ;;
  *)
    echo "unknown accounting release phase: $PHASE" >&2
    exit 2
    ;;
esac
if [[ "$VERIFY_BUILD_INPUTS_ONLY" -eq 1 ]]; then
  if [[ "$PHASE" != "phase4" ]]; then
    echo "build-input verification is only defined for phase4" >&2
    exit 2
  fi
  verify_nt_release_source
  exit $?
fi
if [[ "$BUILD_TASK47_COORDINATOR_ONLY" -eq 1 && "$PHASE" != "phase4" ]]; then
  echo "Task 4.7 coordinator preparation is only defined for phase4" >&2
  exit 2
fi
if [[ "$CHECK_PLANNED_ONLY" -eq 1 ]]; then
  case "$PHASE" in
    phase3) check_phase3_planned_artifacts ;;
    phase4) check_phase4_planned_artifacts ;;
    *)
      echo "planned-artifact checkpoint is only defined for phase3 or phase4" >&2
      exit 2
      ;;
  esac
  exit $?
fi
if [[ "$LIST_ONLY" -eq 1 ]]; then
  case "$PHASE" in
    phase1) list_phase1 ;;
    phase2) list_phase2 ;;
    phase3) list_phase3 ;;
    phase4) list_phase4 ;;
  esac
  exit 0
fi

if [[ "$PHASE" == "phase3" || "$PHASE" == "phase4" ]]; then
  if [[ "$PHASE" == "phase4" ]]; then
    verify_nt_release_source
    INITIAL_BUILD_INPUT_TREE_SHA256="$BUILD_INPUT_TREE_SHA256"
  fi
  if [[ "$PHASE" == "phase3" ]]; then
    check_phase3_planned_artifacts
  else
    check_phase4_planned_artifacts
  fi
  if [[ -z "${STRATEGIES_REPO:-}" ]]; then
    echo "STRATEGIES_REPO is required for $PHASE" >&2
    exit 3
  fi
fi

NT_COMMIT="$(git rev-parse HEAD)"
SHORT_COMMIT="$(git rev-parse --short=12 HEAD)"
RUN_UTC="${ACCOUNTING_RELEASE_UTC:-$(date -u +%Y-%m-%dT%H:%M:%SZ)}"
FILE_UTC="${RUN_UTC//:/-}"
EVIDENCE_ROOT="${ACCOUNTING_EVIDENCE_ROOT:-$ROOT_DIR/docs/sys_docs/_forensics/accounting}"
EVIDENCE_DIR="$EVIDENCE_ROOT/$PHASE"
EVIDENCE_FILE="$EVIDENCE_DIR/${FILE_UTC}-${SHORT_COMMIT}.md"
STRATEGIES_REFERENCE_SHA=""
STRATEGIES_TESTED_SHA="not-exercised"
STRATEGY_SECTION_RESULT="SKIP (reference-only; STRATEGIES_REPO not set)"
if [[ -n "${STRATEGIES_REPO:-}" ]]; then
  if ! STRATEGIES_REFERENCE_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD 2>/dev/null)"; then
    echo "STRATEGIES_REPO is not a readable git checkout: $STRATEGIES_REPO" >&2
    exit 3
  fi
  if [[ -n "${STRATEGIES_COMMIT:-}" && "$STRATEGIES_COMMIT" != "$STRATEGIES_REFERENCE_SHA" ]]; then
    echo "STRATEGIES_COMMIT $STRATEGIES_COMMIT does not match checkout HEAD $STRATEGIES_REFERENCE_SHA" >&2
    exit 3
  fi
  if [[ "$PHASE" == "phase3" || "$PHASE" == "phase4" ]]; then
    STRATEGIES_INITIAL_STATUS=""
    if STRATEGIES_INITIAL_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
      STRATEGIES_INITIAL_STATUS_CODE=0
    else
      STRATEGIES_INITIAL_STATUS_CODE=$?
    fi
    if [[ "$STRATEGIES_INITIAL_STATUS_CODE" -ne 0 ]]; then
      echo "Unable to verify Strategies checkout status for $PHASE: $STRATEGIES_REPO" >&2
      exit 3
    fi
    if [[ -n "$STRATEGIES_INITIAL_STATUS" ]]; then
      echo "Strategies checkout must be clean for $PHASE: $STRATEGIES_REPO" >&2
      exit 3
    fi
  fi
  STRATEGY_SECTION_RESULT="NOT EXERCISED (lane ended before section)"
fi
IMAGE_REVISION="not-participating"
IMAGE_SOURCE="not-participating"
WHEEL_ARTIFACT="not-participating"
WHEEL_SHA256="not-participating"
BUILD_INPUT_TREE_SHA256="${BUILD_INPUT_TREE_SHA256:-not-participating}"
BUILD_MATERIALS_SHA256="not-participating"
RELEASE_CONTEXT=""
CORE_RELEASE_RESULT="not-participating"
MANAGER_IMAGE="not-participating"
MANAGER_IMAGE_ID="not-participating"
RELAY_IMAGE="not-participating"
RELAY_IMAGE_ID="not-participating"
MANAGER_RUNTIME_SMOKE_IMAGE_ID="not-participating"
RELAY_RUNTIME_SMOKE_IMAGE_ID="not-participating"
MANAGER_PIP_FREEZE_SHA256="not-participating"
MANAGER_DPKG_QUERY_SHA256="not-participating"
RELAY_PIP_FREEZE_SHA256="not-participating"
TASK47_COORDINATOR_IMAGE="not-participating"
TASK47_COORDINATOR_IMAGE_ID="not-participating"
TASK47_COORDINATOR_PIP_FREEZE_SHA256="not-participating"
TASK47_COORDINATOR_DPKG_QUERY_SHA256="not-participating"
TASK47_COORDINATOR_RUNTIME_IMAGE_BEFORE="not-participating"
TASK47_COORDINATOR_RUNTIME_IMAGE_AFTER="not-participating"
TASK47_COORDINATOR_CONTAINER_REFS="not-participating"

mkdir -p "$EVIDENCE_DIR"
{
  echo "# Accounting release evidence — $PHASE"
  echo
  echo "- NT-V3 commit: \`$NT_COMMIT\`"
  if [[ -n "$STRATEGIES_REFERENCE_SHA" ]]; then
    echo "- Strategies initial reference commit: \`$STRATEGIES_REFERENCE_SHA\` (not yet tested)"
  else
    echo "- Strategies reference-only commit: \`${STRATEGIES_COMMIT:-not-provided}\` (not exercised)"
    echo "- Strategy section: \`$STRATEGY_SECTION_RESULT\`"
  fi
  echo "- UTC run time: \`$RUN_UTC\`"
  echo "- Exact command: \`$ACTUAL_COMMAND\`"
  if [[ "$PHASE" == "phase4" ]]; then
    echo "- Build input tree SHA-256: \`$BUILD_INPUT_TREE_SHA256\`"
  fi
  if [[ "$PHASE" == "phase2" || "$PHASE" == "phase3" || "$PHASE" == "phase4" ]]; then
    if [[ "$PHASE" == "phase2" ]]; then
      echo "- Runner build mode: \`not-participating\`"
      echo "- Init schema count: \`57 (verified; no deselection)\`"
      echo "- Demo accounting reset: \`NOT EXERCISED (authorization-gated)\`"
      echo "- Operator canary: \`NOT EXERCISED (authorization-gated)\`"
      echo "- Soak: \`NOT EXERCISED (out of scope)\`"
    elif [[ "$PHASE" == "phase3" ]]; then
      echo "- Runner build mode: \`NT_CORE_BUILD_MODE=release-wheel\`"
      echo "- Phase 3 Task 3.1 schema/core: \`COLLECTED\`"
      echo "- Phase 3 Task 3.2 client/SDK and strategy entry paths: \`COLLECTED\` (\`tests/accounting/test_strategy_accounting_client.py\`; \`Nautilus_Strategies/tests/test_strategy_accounting_entry_paths.py\`)"
      echo "- Phase 3 Task 3.3 fill/fee/funding attribution: \`COLLECTED\` (\`tests/accounting/test_fill_attribution.py\`; \`Nautilus_Strategies/tests/test_phase3_fill_funding_evidence.py\`)"
      echo "- Phase 3 Task 3.4 strategy wallets/UI: \`COLLECTED\` (\`tests/accounting/test_strategy_wallet_api.py\`; \`tests/ui/accounting_strategy_wallets_manager.spec.js\`)"
      echo "- Phase 3 Task 3.5 reset allocations: \`COLLECTED\` (\`tests/accounting/test_accounting_reset_api.py\`; \`tests/accounting/test_reset_allocations_atomic.py\`)"
      echo "- Phase 4 prerequisite NUI PnL repair: \`COLLECTED\` (\`alembic/versions/015_fix_nui_pnl_misattribution.py\`; \`tests/accounting/test_015_nui_pnl_misattribution.py\`)"
    else
      echo "- Runner build mode: \`NT_CORE_BUILD_MODE=release-wheel\`"
      echo "- Phase 4 Task 4.1 immutable reservation lane: \`COLLECTED\`"
      echo "- Phase 4 Task 4.2 fixed capital/reservations: \`COLLECTED\`"
      echo "- Phase 4 Task 4.3P lease validation interface: \`COLLECTED\`"
      echo "- Phase 4 Task 4.3A reservation SDK: \`COLLECTED\`"
      echo "- Phase 4 Task 4.3B compiled Binance fence: \`COLLECTED\`"
      echo "- Phase 4 Task 4.3C wheel/image proof: \`COLLECTED\`"
      echo "- Phase 4 Task 4.4 entry/lifecycle/release integration: \`COLLECTED\`"
      echo "- Phase 4 Task 4.5 manager/NUI/Telegram controls: \`COLLECTED\`"
      echo "- Phase 4 Task 4.6 exact-head release artifacts: \`COLLECTED\`"
    fi
  else
    echo "- Runner build mode: \`NT_CORE_BUILD_MODE=local\`"
    echo "- Init schema count: \`57 (verified; no deselection)\`"
  fi
  echo
  echo "## Output"
  echo
  echo '```text'
} > "$EVIDENCE_FILE"

TEE_PID=""
finish_evidence() {
  local status=$?
  local tee_status=0
  trap - EXIT
  set +e
  if [[ -n "$RELEASE_CONTEXT" \
     && ( "$RELEASE_CONTEXT" == /tmp/ntv3-task46-release.* \
       || "$RELEASE_CONTEXT" == /tmp/ntv3-task47-coordinator.* ) \
     && -d "$RELEASE_CONTEXT" ]]; then
    rm -rf -- "$RELEASE_CONTEXT"
  fi
  if [[ -n "$TEE_PID" ]]; then
    exec 1>&3 2>&4
    if wait "$TEE_PID"; then
      tee_status=0
    else
      tee_status=$?
    fi
  fi
  if [[ "$status" -eq 0 && "$tee_status" -ne 0 ]]; then
    status=$tee_status
  fi
  {
    echo '```'
    echo
    if [[ "$status" -eq 0 ]]; then
      echo "- Result: \`PASS\`"
    else
      echo "- Result: \`FAIL (exit $status)\`"
    fi
    echo "- Strategies tested commit: \`$STRATEGIES_TESTED_SHA\`"
    echo "- Strategy section: \`$STRATEGY_SECTION_RESULT\`"
    if [[ "$PHASE" == "phase4" ]]; then
      echo "- Wheel artifact: \`$WHEEL_ARTIFACT\`"
      echo "- Wheel SHA-256: \`$WHEEL_SHA256\`"
      echo "- Build input tree SHA-256: \`$BUILD_INPUT_TREE_SHA256\`"
      echo "- Build materials SHA-256: \`$BUILD_MATERIALS_SHA256\`"
      echo "- Image source label: \`$IMAGE_SOURCE\`"
      echo "- Manager image: \`$MANAGER_IMAGE\`"
      echo "- Manager image ID: \`$MANAGER_IMAGE_ID\`"
      echo "- Telegram relay image: \`$RELAY_IMAGE\`"
      echo "- Telegram relay image ID: \`$RELAY_IMAGE_ID\`"
      echo "- Manager runtime-smoke image ID: \`$MANAGER_RUNTIME_SMOKE_IMAGE_ID\`"
      echo "- Manager pip-freeze SHA-256: \`$MANAGER_PIP_FREEZE_SHA256\`"
      echo "- Manager dpkg-query SHA-256: \`$MANAGER_DPKG_QUERY_SHA256\`"
      echo "- Telegram relay runtime-smoke image ID: \`$RELAY_RUNTIME_SMOKE_IMAGE_ID\`"
      echo "- Telegram relay pip-freeze SHA-256: \`$RELAY_PIP_FREEZE_SHA256\`"
      echo "- Task 4.7 coordinator image: \`$TASK47_COORDINATOR_IMAGE\`"
      echo "- Task 4.7 coordinator image ID: \`$TASK47_COORDINATOR_IMAGE_ID\`"
      echo "- Task 4.7 coordinator runtime image before: \`$TASK47_COORDINATOR_RUNTIME_IMAGE_BEFORE\`"
      echo "- Task 4.7 coordinator runtime image after: \`$TASK47_COORDINATOR_RUNTIME_IMAGE_AFTER\`"
      echo "- Task 4.7 coordinator pip-freeze SHA-256: \`$TASK47_COORDINATOR_PIP_FREEZE_SHA256\`"
      echo "- Task 4.7 coordinator dpkg-query SHA-256: \`$TASK47_COORDINATOR_DPKG_QUERY_SHA256\`"
      echo "- Task 4.7 coordinator container references: \`$TASK47_COORDINATOR_CONTAINER_REFS\`"
    fi
    echo "- Core release provenance: \`$CORE_RELEASE_RESULT\`"
    echo "- Image revision: \`$IMAGE_REVISION\`"
  } >> "$EVIDENCE_FILE"
  echo "accounting release evidence: $EVIDENCE_FILE"
  exec 3>&- 4>&-
  exit "$status"
}
trap finish_evidence EXIT
exec 3>&1 4>&2
exec > >(tee -a "$EVIDENCE_FILE") 2>&1
TEE_PID=$!

run_child() {
  local section=$1
  shift
  echo
  echo "== $section =="
  print_command "$@"
  if [[ "${ACCOUNTING_RELEASE_INJECT_FAIL_SECTION:-}" == "$section" ]]; then
    echo "injecting deliberate test failure in $section"
    local trailing_lines="${ACCOUNTING_RELEASE_INJECT_TRAILING_LINES:-0}"
    if [[ ! "$trailing_lines" =~ ^[0-9]+$ ]]; then
      echo "ACCOUNTING_RELEASE_INJECT_TRAILING_LINES must be numeric"
      return 2
    fi
    local line_number
    for ((line_number = 1; line_number <= trailing_lines; line_number++)); do
      printf 'trailing-child-line-%04d\n' "$line_number"
    done
    return 97
  fi
  "$@"
}

run_phase4_task44_strategies() {
  if ! STRATEGIES_PRETEST_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"; then
    STRATEGY_SECTION_RESULT="UNVERIFIED (pre-test HEAD unreadable)"
    return 4
  fi
  if [[ "$STRATEGIES_PRETEST_SHA" != "$STRATEGIES_REFERENCE_SHA" ]]; then
    STRATEGY_SECTION_RESULT="UNSTABLE (HEAD changed before tests)"
    return 4
  fi
  STRATEGIES_PRETEST_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"
  if [[ -n "$STRATEGIES_PRETEST_STATUS" ]]; then
    STRATEGY_SECTION_RESULT="DIRTY (checkout dirty before tests)"
    return 4
  fi
  pushd "$STRATEGIES_REPO" >/dev/null
  STRATEGY_SECTION_RESULT="STARTED (Phase 4 Task 4.4 shared/fill/risk/six-path lane)"
  if run_child phase4-task44-strategies \
    env PYTHONPATH="$STRATEGIES_REPO" python3 -m pytest -q \
      "${PHASE4_TASK44_STRATEGIES_TESTS[@]}"; then
    if run_child phase4-task47-s3-isolated \
      env PYTHONPATH="$STRATEGIES_REPO" python3 -m pytest -q \
        "${PHASE4_TASK47_S3_TESTS[@]}"; then
      STRATEGY_TEST_STATUS=0
    else
      STRATEGY_TEST_STATUS=$?
    fi
  else
    STRATEGY_TEST_STATUS=$?
  fi
  popd >/dev/null
  STRATEGIES_POSTTEST_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"
  STRATEGIES_POSTTEST_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"
  if [[ "$STRATEGIES_POSTTEST_SHA" != "$STRATEGIES_PRETEST_SHA" ]] \
     || [[ -n "$STRATEGIES_POSTTEST_STATUS" ]]; then
    STRATEGY_SECTION_RESULT="UNSTABLE (checkout changed during Phase 4 tests)"
    return 4
  fi
  STRATEGIES_TESTED_SHA="$STRATEGIES_POSTTEST_SHA"
  if [[ "$STRATEGY_TEST_STATUS" -ne 0 ]]; then
    STRATEGY_SECTION_RESULT="FAILED (exit $STRATEGY_TEST_STATUS)"
    return "$STRATEGY_TEST_STATUS"
  fi
  STRATEGY_SECTION_RESULT="PASSED (Phase 4 Task 4.4; clean stable checkout)"
}

arrays_match_exactly() {
  local left_name="$1"
  local right_name="$2"
  local -n left="$left_name"
  local -n right="$right_name"
  local index
  if [[ ${#left[@]} -ne ${#right[@]} ]]; then
    return 1
  fi
  for ((index = 0; index < ${#left[@]}; index++)); do
    if [[ "${left[$index]}" != "${right[$index]}" ]]; then
      return 1
    fi
  done
}

verify_task47_repair_prebuild_coverage() {
  local combined_strategy_tests=(
    "${PHASE4_TASK44_STRATEGIES_TESTS[@]}"
    "${PHASE4_TASK47_S3_TESTS[@]}"
  )
  if ! arrays_match_exactly PHASE4_TASK45_FRONTEND_TESTS \
    PHASE4_TASK47_REPAIR_FRONTEND_TESTS; then
    echo "Task 4.7 frontend repair boundary diverges from the executed prebuild lane" >&2
    return 6
  fi
  if ! arrays_match_exactly combined_strategy_tests \
    PHASE4_TASK47_REPAIR_STRATEGIES_TESTS; then
    echo "Task 4.7 Strategies repair boundary diverges from the executed prebuild lane" >&2
    return 6
  fi
  if [[ "$STRATEGIES_TESTED_SHA" != "$PHASE4_TASK47_REPAIR_STRATEGIES_HEAD" ]]; then
    echo "Task 4.7 Strategies prebuild head mismatch: tested=$STRATEGIES_TESTED_SHA expected=$PHASE4_TASK47_REPAIR_STRATEGIES_HEAD" >&2
    return 6
  fi
  echo "Task 4.7 frontend/UI/Strategies repair boundaries reuse exact passed prebuild lanes"
  echo "Task 4.7 Strategies tested head: $STRATEGIES_TESTED_SHA"
}

run_task47_repair_prebuild_gates() {
  local mode="$1"
  run_child phase4-task47-repair-backend \
    python3 -m pytest -q "${PHASE4_TASK47_REPAIR_TESTS[@]}"
  if [[ "$mode" == "execute" ]]; then
    run_child phase4-task47-repair-frontend-build \
      npm --prefix nui/manager/static/v3 run build
    run_child phase4-task47-repair-frontend-contract \
      python3 -m pytest -q "${PHASE4_TASK47_REPAIR_FRONTEND_TESTS[@]}"
    run_child phase4-task47-repair-ui \
      npx playwright test --config tests/ui/playwright.config.js \
        tests/ui/accounting_strategy_wallets_manager.spec.js
    run_phase4_task44_strategies
  elif [[ "$mode" != "reuse" ]]; then
    echo "Unknown Task 4.7 repair prebuild mode: $mode" >&2
    return 6
  fi
  run_child phase4-task47-repair-equivalence \
    verify_task47_repair_prebuild_coverage
}

reuse_phase4_task46_runner() {
  local candidate="nt-v3-accounting-task46-runner:$SHORT_COMMIT"
  local inspect_output expected_tree
  local image_id image_source image_commit image_mode image_tree
  local image_materials image_wheel image_component

  if ! inspect_output="$(docker image inspect --format \
    '{{.Id}}|{{ index .Config.Labels "org.opencontainers.image.source" }}|{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ index .Config.Labels "ntv3.nt_core.build_mode" }}|{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}|{{ index .Config.Labels "ntv3.build.materials_sha256" }}|{{ index .Config.Labels "ntv3.build.wheel_sha256" }}|{{ index .Config.Labels "ntv3.release.component" }}' \
    "$candidate" 2>&1)"; then
    if [[ "$inspect_output" == *"No such image"* ]]; then
      return 1
    fi
    echo "Unable to inspect candidate Task 4.6 runner $candidate: $inspect_output" >&2
    return 6
  fi

  IFS='|' read -r image_id image_source image_commit image_mode image_tree \
    image_materials image_wheel image_component <<< "$inspect_output"
  expected_tree="$(release_tree_sha256)"
  if [[ ! "$expected_tree" =~ ^[a-f0-9]{64}$ ]]; then
    echo "Unable to calculate the Phase 3 input tree for Task 4.6 runner reuse" >&2
    return 6
  fi
  if [[ ! "$image_id" =~ ^sha256:[a-f0-9]{64}$ \
     || "$image_source" != "accounting-phase4-task46" \
     || "$image_commit" != "$NT_COMMIT" \
     || "$image_mode" != "release-wheel" \
     || "$image_tree" != "$expected_tree" \
     || ! "$image_materials" =~ ^[a-f0-9]{64}$ \
     || ! "$image_wheel" =~ ^[a-f0-9]{64}$ \
     || "$image_component" != "runner" ]]; then
    echo "Phase 3 found Task 4.6 runner with invalid provenance: image=$candidate id=$image_id source=$image_source commit=$image_commit mode=$image_mode tree=$image_tree expected_tree=$expected_tree materials=$image_materials wheel=$image_wheel component=$image_component" >&2
    return 6
  fi

  CORE_IMAGE="$candidate"
  IMAGE_REVISION="$image_id"
  IMAGE_SOURCE="$image_source"
  BUILD_INPUT_TREE_SHA256="$image_tree"
  BUILD_MATERIALS_SHA256="$image_materials"
  WHEEL_SHA256="$image_wheel"
  CORE_RELEASE_RESULT="REUSED (validated Task 4.6 runner image)"
  echo "reused release image: $CORE_IMAGE"
  echo "reused release image digest: $IMAGE_REVISION"
  echo "reused release image source: $IMAGE_SOURCE"
  echo "reused release image commit: $image_commit"
  echo "reused release image core mode: $image_mode"
  echo "reused release image input tree sha256: $BUILD_INPUT_TREE_SHA256"
  echo "reused release image materials sha256: $BUILD_MATERIALS_SHA256"
  echo "reused release image wheel sha256: $WHEEL_SHA256"
}

verify_task46_image_file() {
  local image="$1"
  local source_path="$2"
  local image_path="$3"
  local expected_output expected actual_output actual

  expected_output="$(sha256sum -- "$ROOT_DIR/$source_path")"
  expected="${expected_output%% *}"
  actual_output="$(docker run --rm --entrypoint sha256sum "$image" "$image_path")"
  actual="${actual_output%% *}"
  if [[ "$actual" != "$expected" ]]; then
    echo "Task 4.6 image content mismatch: image=$image path=$image_path expected=$expected actual=$actual" >&2
    return 6
  fi
  echo "verified image content: $image $image_path $actual"
}

verify_task46_component_content() {
  local relative
  local manager_paths=(
    alembic/versions/016_fixed_capital_reservations.py
    alembic/versions/017_epoch_scoped_accounting_ingestion.py
    alembic/versions/018_epoch_owned_accounting_progress.py
    nui/manager/accounting_admin.py
    nui/manager/routers/accounting.py
    nui/manager/routers/reports.py
    nui/sdk/settings.py
    nui/manager/static/v3/data/nt_data.js
    nui/manager/static/v3/components/v3_app.jsx
    nui/manager/static/v3/components/v3_ext.jsx
    nui/manager/static/v3/dist/v3_app.js
    nui/manager/static/v3/dist/v3_ext.js
  )
  for relative in "${manager_paths[@]}"; do
    verify_task46_image_file "$MANAGER_IMAGE" "$relative" "/app/$relative"
  done
  verify_task46_image_file "$RELAY_IMAGE" \
    ops/telegram-relay/queries.py /app/queries.py
  verify_task46_image_file "$RELAY_IMAGE" \
    ops/telegram-relay/bot_handler.py /app/bot_handler.py
  verify_task46_image_file "$RELAY_IMAGE" \
    nui/sdk/settings.py /app/nui/sdk/settings.py
  docker run --rm --workdir /tmp --env PYTHONPATH=/app \
    --entrypoint python "$RELAY_IMAGE" -c '
import bot_handler
import queries

assert bot_handler.__file__ == "/app/bot_handler.py", bot_handler.__file__
assert queries.__file__ == "/app/queries.py", queries.__file__
assert bot_handler._fmt_usdt("0") == "$+0.00"
print(bot_handler.__file__)
print(queries.__file__)
'
}

verify_task46_component_runtime() {
  local manager_before manager_after relay_before relay_after
  local manager_pip manager_dpkg relay_pip digest_output
  local manager_runtime_script relay_runtime_script

  manager_before="$(docker image inspect --format \
    '{{.Id}}|{{ index .Config.Labels "org.opencontainers.image.source" }}|{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}|{{ index .Config.Labels "ntv3.release.component" }}' \
    "$MANAGER_IMAGE")"
  relay_before="$(docker image inspect --format \
    '{{.Id}}|{{ index .Config.Labels "org.opencontainers.image.source" }}|{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}|{{ index .Config.Labels "ntv3.release.component" }}' \
    "$RELAY_IMAGE")"
  echo "manager runtime smoke image before: $manager_before"
  echo "relay runtime smoke image before: $relay_before"

  manager_runtime_script='
import hashlib
import importlib.util
from pathlib import Path

import nui.manager.accounting_admin as accounting_admin
import nui.manager.manager as manager
import nui.manager.routers.accounting as accounting_router
import nui.manager.routers.reports as reports_router
import nui.sdk.settings as settings

assert manager.app is not None
paths = {route.path for route in manager.app.routes}
assert "/api/v1/accounting/pools/{pool_id}/capital-adjustments/preview" in paths
assert "/api/v1/reports/capital-summary" in paths
assert accounting_admin.AccountingAdminService is not None
assert accounting_router.router is not None
assert callable(reports_router.get_capital_summary)
snapshot = settings.get_settings()
assert (snapshot.accounting_mode, snapshot.strategy_accounting_mode, snapshot.capital_reservation_mode) == ("off", "off", "off")

revision_016_path = Path("/app/alembic/versions/016_fixed_capital_reservations.py")
spec = importlib.util.spec_from_file_location("task46_rev016", revision_016_path)
revision_016 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(revision_016)
assert revision_016.revision == "016_fixed_capital_reservations"
assert revision_016.down_revision == "015_fix_nui_pnl_misattribution"

revision_017_path = Path("/app/alembic/versions/017_epoch_scoped_accounting_ingestion.py")
spec = importlib.util.spec_from_file_location("task47_rev017", revision_017_path)
revision_017 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(revision_017)
assert revision_017.revision == "017_epoch_scoped_ingestion"
assert revision_017.down_revision == "016_fixed_capital_reservations"

revision_018_path = Path("/app/alembic/versions/018_epoch_owned_accounting_progress.py")
spec = importlib.util.spec_from_file_location("task47_rev018", revision_018_path)
revision_018 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(revision_018)
assert revision_018.revision == "018_epoch_owned_progress"
assert revision_018.down_revision == "017_epoch_scoped_ingestion"

assets = (
    revision_016_path,
    revision_017_path,
    revision_018_path,
    Path("/app/nui/manager/accounting_admin.py"),
    Path("/app/nui/manager/routers/accounting.py"),
    Path("/app/nui/manager/routers/reports.py"),
    Path("/app/nui/sdk/settings.py"),
    Path("/app/nui/manager/static/v3/data/nt_data.js"),
    Path("/app/nui/manager/static/v3/components/v3_app.jsx"),
    Path("/app/nui/manager/static/v3/components/v3_ext.jsx"),
    Path("/app/nui/manager/static/v3/dist/v3_app.js"),
    Path("/app/nui/manager/static/v3/dist/v3_ext.js"),
)
for asset in assets:
    assert asset.is_file(), asset
    print("ASSET", asset, hashlib.sha256(asset.read_bytes()).hexdigest())
for module in (settings, accounting_admin, accounting_router, reports_router, manager):
    print("IMPORT", module.__name__, module.__file__)
print("MANAGER_OFFLINE_SMOKE=PASS")
'
  docker run --pull=never --rm --network none --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,size=16m \
    --env PYTHONDONTWRITEBYTECODE=1 \
    --env NAUTILUS_UI_SECRET=offline-task46-smoke-secret \
    --env NAUTILUS_UI_PASSWORD=offline-task46-smoke-password \
    --env ACCOUNTING_MODE=off --env STRATEGY_ACCOUNTING_MODE=off \
    --env CAPITAL_RESERVATION_MODE=off --env RISK_TIMEZONE=UTC \
    --entrypoint python "$MANAGER_IMAGE" -c "$manager_runtime_script"

  manager_pip="$RELEASE_CONTEXT/task46-manager-pip-freeze.txt"
  docker run --pull=never --rm --network none --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,size=8m --entrypoint /bin/sh \
    "$MANAGER_IMAGE" -c \
    'python --version 2>&1; python -m pip freeze --all | LC_ALL=C sort' \
    > "$manager_pip"
  echo "manager Python/pip closure:"
  cat "$manager_pip"
  digest_output="$(sha256sum -- "$manager_pip")"
  MANAGER_PIP_FREEZE_SHA256="${digest_output%% *}"

  manager_dpkg="$RELEASE_CONTEXT/task46-manager-dpkg-query.txt"
  docker run --pull=never --rm --network none --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,size=8m --entrypoint /bin/sh \
    "$MANAGER_IMAGE" -c \
    "dpkg-query -W -f='\${binary:Package}\\t\${Version}\\n' | LC_ALL=C sort" \
    > "$manager_dpkg"
  echo "manager dpkg closure:"
  cat "$manager_dpkg"
  digest_output="$(sha256sum -- "$manager_dpkg")"
  MANAGER_DPKG_QUERY_SHA256="${digest_output%% *}"

  relay_runtime_script='
import bot_handler
import formatter
import queries
import relay
import nui.sdk.settings as settings

instance = relay.Relay()
assert instance._settings.accounting_mode == "off"
assert instance._settings.strategy_accounting_mode == "off"
assert instance._settings.capital_reservation_mode == "off"
assert instance._token == ""
assert instance._trading_ops_dsn == ""
assert instance._handler.get_token() == ""
instance._executor.shutdown(wait=True)
assert callable(queries.get_pnl_statement)
assert bot_handler._fmt_usdt("0") == "$+0.00"
message = formatter.format_event("ONLINE", {"strategy_id": "S1", "name": "S1", "mode": "demo", "equity": 1, "open_positions": 0, "regime": "1"})
assert isinstance(message, str) and "S1" in message
for module in (relay, bot_handler, queries, formatter, settings):
    print("IMPORT", module.__name__, module.__file__)
print("FORMATTER", message.replace("\\n", " | "))
print("RELAY_OFFLINE_SMOKE=PASS")
'
  docker run --pull=never --rm --network none --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,size=16m \
    --env PYTHONDONTWRITEBYTECODE=1 --env TELEGRAM_BOT_TOKEN= \
    --env TELEGRAM_BOT_TOKEN_FILE= --env TRADING_OPS_DSN= \
    --env TRADING_OPS_DSN_FILE= --env POSTGRES_DSN= \
    --env POSTGRES_DSN_FILE= \
    --env TELEGRAM_CHAT_ID_WRITE_PATH=/tmp/task46-offline-chat-id \
    --env ACCOUNTING_MODE=off --env STRATEGY_ACCOUNTING_MODE=off \
    --env CAPITAL_RESERVATION_MODE=off --env RISK_TIMEZONE=UTC \
    --entrypoint python "$RELAY_IMAGE" -c "$relay_runtime_script"

  relay_pip="$RELEASE_CONTEXT/task46-relay-pip-freeze.txt"
  docker run --pull=never --rm --network none --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,size=8m --entrypoint /bin/sh \
    "$RELAY_IMAGE" -c \
    'python --version 2>&1; python -m pip freeze --all | LC_ALL=C sort' \
    > "$relay_pip"
  echo "relay Python/pip closure:"
  cat "$relay_pip"
  digest_output="$(sha256sum -- "$relay_pip")"
  RELAY_PIP_FREEZE_SHA256="${digest_output%% *}"

  manager_after="$(docker image inspect --format \
    '{{.Id}}|{{ index .Config.Labels "org.opencontainers.image.source" }}|{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}|{{ index .Config.Labels "ntv3.release.component" }}' \
    "$MANAGER_IMAGE")"
  relay_after="$(docker image inspect --format \
    '{{.Id}}|{{ index .Config.Labels "org.opencontainers.image.source" }}|{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}|{{ index .Config.Labels "ntv3.release.component" }}' \
    "$RELAY_IMAGE")"
  [[ "$manager_after" == "$manager_before" ]] || return 6
  [[ "$relay_after" == "$relay_before" ]] || return 6
  MANAGER_RUNTIME_SMOKE_IMAGE_ID="${manager_after%%|*}"
  RELAY_RUNTIME_SMOKE_IMAGE_ID="${relay_after%%|*}"
  [[ "$MANAGER_RUNTIME_SMOKE_IMAGE_ID" == "$MANAGER_IMAGE_ID" ]] || return 6
  [[ "$RELAY_RUNTIME_SMOKE_IMAGE_ID" == "$RELAY_IMAGE_ID" ]] || return 6
  [[ -z "$(docker ps -aq --filter ancestor="$MANAGER_IMAGE")" ]] || return 6
  [[ -z "$(docker ps -aq --filter ancestor="$RELAY_IMAGE")" ]] || return 6
  echo "manager runtime smoke image after: $manager_after"
  echo "relay runtime smoke image after: $relay_after"
  echo "manager pip-freeze sha256: $MANAGER_PIP_FREEZE_SHA256"
  echo "manager dpkg-query sha256: $MANAGER_DPKG_QUERY_SHA256"
  echo "relay pip-freeze sha256: $RELAY_PIP_FREEZE_SHA256"
  echo "Task 4.6 component runtime container references: manager=0 relay=0"
}

verify_task47_coordinator_image_file() {
  local relative="$1"
  local embedded="$2"
  local expected actual
  expected="$(sha256sum -- "$ROOT_DIR/$relative")"
  expected="${expected%% *}"
  actual="$(docker run --pull=never --rm --network none --read-only \
    --entrypoint sha256sum "$TASK47_COORDINATOR_IMAGE" "$embedded")"
  actual="${actual%% *}"
  if [[ "$actual" != "$expected" ]]; then
    echo "Task 4.7 coordinator content mismatch: $relative expected=$expected actual=$actual" >&2
    return 6
  fi
  echo "Task 4.7 coordinator content sha256: $relative=$actual"
}

verify_task47_coordinator_content() {
  local relative embedded
  local paths=(
    ops/accounting-coordinator/main.py:/app/main.py
    ops/accounting-coordinator/repository.py:/app/repository.py
    ops/accounting-coordinator/ledger.py:/app/ledger.py
    ops/accounting-coordinator/reconciliation.py:/app/reconciliation.py
    ops/accounting-coordinator/attribution.py:/app/attribution.py
    nui/sdk/accounting_types.py:/app/nui/sdk/accounting_types.py
    nui/sdk/dsn.py:/app/nui/sdk/dsn.py
    nui/sdk/risk_calendar.py:/app/nui/sdk/risk_calendar.py
    nui/sdk/settings.py:/app/nui/sdk/settings.py
    nui/sdk/venue_binance.py:/app/nui/sdk/venue_binance.py
  )
  for relative in "${paths[@]}"; do
    embedded="${relative#*:}"
    relative="${relative%%:*}"
    verify_task47_coordinator_image_file "$relative" "$embedded"
  done
}

verify_task47_coordinator_runtime() {
  local coordinator_runtime_script coordinator_pip coordinator_dpkg
  local digest_output

  TASK47_COORDINATOR_RUNTIME_IMAGE_BEFORE="$(docker image inspect --format \
    '{{.Id}}|{{ index .Config.Labels "org.opencontainers.image.source" }}|{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}|{{ index .Config.Labels "ntv3.release.component" }}' \
    "$TASK47_COORDINATOR_IMAGE")"
  echo "Task 4.7 coordinator runtime image before: $TASK47_COORDINATOR_RUNTIME_IMAGE_BEFORE"

  coordinator_runtime_script='
import attribution
import ledger
import main
import reconciliation
import repository

settings = main.get_settings()
assert settings.accounting_mode == "off"
assert settings.strategy_accounting_mode == "off"
assert settings.capital_reservation_mode == "off"
assert main.ObservationCoordinator is not None
assert main.SpotObservationCoordinator is not None
assert repository.AccountingRepository is not None
assert callable(ledger.rebuild_projection)
assert callable(reconciliation.reconcile_futures)
assert callable(attribution.attribute_fill)

runtime = main.ReconnectingCoordinatorRuntime(
    connection_factory=lambda: (_ for _ in ()).throw(
        AssertionError("offline smoke must not connect")
    ),
    revision="task47-offline-smoke",
    account_namespace="demo-offline",
    pool_key="binance-futures-usdt",
    health_writer=lambda _state: None,
    strategy_accounting_mode="off",
)
assert runtime.connection is None
assert runtime.repository is None
assert runtime.coordinator is None
runtime.close()
for module in (main, repository, ledger, reconciliation, attribution):
    print("IMPORT", module.__name__, module.__file__)
print("COORDINATOR_OFFLINE_SMOKE=PASS")
'
  docker run --pull=never --rm --network none --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,size=16m \
    --env PYTHONDONTWRITEBYTECODE=1 \
    --env ACCOUNTING_MODE=off --env STRATEGY_ACCOUNTING_MODE=off \
    --env CAPITAL_RESERVATION_MODE=off --env RISK_TIMEZONE=UTC \
    --entrypoint python "$TASK47_COORDINATOR_IMAGE" \
    -c "$coordinator_runtime_script"

  coordinator_pip="$RELEASE_CONTEXT/task47-coordinator-pip-freeze.txt"
  docker run --pull=never --rm --network none --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,size=8m --entrypoint /bin/sh \
    "$TASK47_COORDINATOR_IMAGE" -c \
    'python --version 2>&1; python -m pip freeze --all | LC_ALL=C sort' \
    > "$coordinator_pip"
  echo "Task 4.7 coordinator Python/pip closure:"
  cat "$coordinator_pip"
  digest_output="$(sha256sum -- "$coordinator_pip")"
  TASK47_COORDINATOR_PIP_FREEZE_SHA256="${digest_output%% *}"

  coordinator_dpkg="$RELEASE_CONTEXT/task47-coordinator-dpkg-query.txt"
  docker run --pull=never --rm --network none --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,size=8m --entrypoint /bin/sh \
    "$TASK47_COORDINATOR_IMAGE" -c \
    "dpkg-query -W -f='\${binary:Package}\\t\${Version}\\n' | LC_ALL=C sort" \
    > "$coordinator_dpkg"
  echo "Task 4.7 coordinator dpkg closure:"
  cat "$coordinator_dpkg"
  digest_output="$(sha256sum -- "$coordinator_dpkg")"
  TASK47_COORDINATOR_DPKG_QUERY_SHA256="${digest_output%% *}"

  TASK47_COORDINATOR_RUNTIME_IMAGE_AFTER="$(docker image inspect --format \
    '{{.Id}}|{{ index .Config.Labels "org.opencontainers.image.source" }}|{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}|{{ index .Config.Labels "ntv3.release.component" }}' \
    "$TASK47_COORDINATOR_IMAGE")"
  if [[ "$TASK47_COORDINATOR_RUNTIME_IMAGE_AFTER" != "$TASK47_COORDINATOR_RUNTIME_IMAGE_BEFORE" ]]; then
    echo "Task 4.7 coordinator image identity changed during offline proof" >&2
    return 6
  fi
  TASK47_COORDINATOR_CONTAINER_REFS="$(docker ps -aq \
    --filter ancestor="$TASK47_COORDINATOR_IMAGE" | wc -l | tr -d ' ')"
  if [[ "$TASK47_COORDINATOR_CONTAINER_REFS" != "0" ]]; then
    echo "Task 4.7 coordinator image still has container references: $TASK47_COORDINATOR_CONTAINER_REFS" >&2
    return 6
  fi
  echo "Task 4.7 coordinator runtime image after: $TASK47_COORDINATOR_RUNTIME_IMAGE_AFTER"
  echo "Task 4.7 coordinator pip-freeze sha256: $TASK47_COORDINATOR_PIP_FREEZE_SHA256"
  echo "Task 4.7 coordinator dpkg-query sha256: $TASK47_COORDINATOR_DPKG_QUERY_SHA256"
  echo "Task 4.7 coordinator container references: $TASK47_COORDINATOR_CONTAINER_REFS"
}

build_task47_coordinator() {
  local inspect source revision input_tree component operational_before operational_after

  verify_nt_release_source "$NT_COMMIT"
  if docker image inspect "nt-v3-accounting-task47-coordinator:$SHORT_COMMIT" \
      >/dev/null 2>&1; then
    echo "Task 4.7 coordinator tag already exists; refusing to overwrite it" >&2
    return 6
  fi
  operational_before="$(docker image inspect --format '{{.Id}}' \
    nt-v3-accounting-coordinator:latest 2>/dev/null || true)"
  RELEASE_CONTEXT="$(mktemp -d /tmp/ntv3-task47-coordinator.XXXXXX)"
  git archive --format=tar "$NT_COMMIT" | tar -xf - -C "$RELEASE_CONTEXT"
  TASK47_COORDINATOR_IMAGE="nt-v3-accounting-task47-coordinator:$SHORT_COMMIT"

  run_child phase4-task47-coordinator-image \
    docker build \
      --label org.opencontainers.image.revision="$NT_COMMIT" \
      --label org.opencontainers.image.created="$RUN_UTC" \
      --label org.opencontainers.image.source=accounting-phase4-task47 \
      --label ntv3.build.input_tree_sha256="$BUILD_INPUT_TREE_SHA256" \
      --label ntv3.release.component=accounting-coordinator \
      --tag "$TASK47_COORDINATOR_IMAGE" \
      --file "$RELEASE_CONTEXT/ops/accounting-coordinator/Dockerfile" \
      "$RELEASE_CONTEXT"

  inspect="$(docker image inspect --format \
    '{{.Id}}|{{ index .Config.Labels "org.opencontainers.image.source" }}|{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}|{{ index .Config.Labels "ntv3.release.component" }}' \
    "$TASK47_COORDINATOR_IMAGE")"
  IFS='|' read -r TASK47_COORDINATOR_IMAGE_ID source revision input_tree component \
    <<< "$inspect"
  if [[ ! "$TASK47_COORDINATOR_IMAGE_ID" =~ ^sha256:[a-f0-9]{64}$ \
     || "$source" != "accounting-phase4-task47" \
     || "$revision" != "$NT_COMMIT" \
     || "$input_tree" != "$BUILD_INPUT_TREE_SHA256" \
     || "$component" != "accounting-coordinator" ]]; then
    echo "Task 4.7 coordinator provenance mismatch: $inspect" >&2
    return 6
  fi
  run_child phase4-task47-coordinator-content \
    verify_task47_coordinator_content
  run_child phase4-task47-coordinator-runtime-smoke \
    verify_task47_coordinator_runtime

  operational_after="$(docker image inspect --format '{{.Id}}' \
    nt-v3-accounting-coordinator:latest 2>/dev/null || true)"
  if [[ "$operational_after" != "$operational_before" ]]; then
    echo "Operational coordinator latest tag changed during Task 4.7 preparation" >&2
    return 6
  fi
  IMAGE_REVISION="$TASK47_COORDINATOR_IMAGE_ID"
  IMAGE_SOURCE=accounting-phase4-task47
  CORE_RELEASE_RESULT="BUILT (Task 4.7 isolated coordinator only)"
  echo "Task 4.7 coordinator image: $TASK47_COORDINATOR_IMAGE"
  echo "Task 4.7 coordinator image ID: $TASK47_COORDINATOR_IMAGE_ID"
  echo "Task 4.7 operational latest preserved: ${operational_after:-absent}"
}

if [[ "$ACTION" == "--build-task47-coordinator" ]]; then
  run_task47_repair_prebuild_gates execute
  build_task47_coordinator
  exit 0
fi

if [[ "$PHASE" == "phase4" ]]; then
  run_child phase4-settings \
    python3 -m pytest -q "${PHASE4_SETTINGS_TESTS[@]}"

  run_child phase4-compose docker compose config

  run_child phase4-compose-tracked-s11 \
    env STRATEGIES_DIR="$STRATEGIES_REPO" docker compose \
      -f docker-compose.yml -f strategies.d/ns4dca-ctl.yml config

  run_child phase4-compose-runner-template \
    env STRATEGIES_DIR="$STRATEGIES_REPO" docker compose \
      -f docker-compose.yml -f strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example config

  run_child phase4-reuse-do-not-create \
    python3 -m pytest -q \
      tests/accounting/test_release_lane.py::test_phase4_reuses_existing_capabilities_without_parallel_owners

  run_child phase4-fixed-capital-reservations \
    python3 -m pytest -q "${PHASE4_TASK42_TESTS[@]}"

  run_child phase4-task43-sdk \
    python3 -m pytest -q "${PHASE4_TASK43_SDK_TESTS[@]}"

  run_child phase4-task45-manager-backend \
    python3 -m pytest -q "${PHASE4_TASK45_MANAGER_TESTS[@]}"

  run_child phase4-task45-frontend-build \
    npm --prefix nui/manager/static/v3 run build

  run_child phase4-task45-frontend-contract \
    python3 -m pytest -q "${PHASE4_TASK45_FRONTEND_TESTS[@]}"

  run_child phase4-task45-ui \
    npx playwright test --config tests/ui/playwright.config.js \
      tests/ui/accounting_strategy_wallets_manager.spec.js

  run_phase4_task44_strategies

  run_child phase4-task8-income-identity \
    python3 -m pytest -q "${PHASE4_TASK8_IDENTITY_TESTS[@]}"

  run_task47_repair_prebuild_gates reuse

  verify_nt_release_source "$NT_COMMIT"
  if [[ "$BUILD_INPUT_TREE_SHA256" != "$INITIAL_BUILD_INPUT_TREE_SHA256" ]]; then
    echo "NT-V3 build input tree changed before wheel build" >&2
    exit 6
  fi
  RELEASE_CONTEXT="$(mktemp -d /tmp/ntv3-task46-release.XXXXXX)"
  git archive --format=tar "$NT_COMMIT" | tar -xf - -C "$RELEASE_CONTEXT"

  MANAGER_IMAGE="nt-v3-accounting-task46-manager:$SHORT_COMMIT"
  run_child phase4-task46-manager-image \
    docker build \
      --build-arg NTV3_BUILD_COMMIT="$NT_COMMIT" \
      --build-arg NTV3_BUILD_BRANCH=codex/binance-accounting-phase4-integration \
      --build-arg NTV3_BUILD_DATE="$RUN_UTC" \
      --build-arg NTV3_BUILD_SOURCE=accounting-phase4-task46 \
      --label ntv3.build.input_tree_sha256="$BUILD_INPUT_TREE_SHA256" \
      --label ntv3.release.component=manager \
      --tag "$MANAGER_IMAGE" \
      --file "$RELEASE_CONTEXT/nui/manager/Dockerfile" \
      "$RELEASE_CONTEXT"
  MANAGER_INSPECT="$(docker image inspect --format \
    '{{.Id}}|{{ index .Config.Labels "org.opencontainers.image.source" }}|{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}|{{ index .Config.Labels "ntv3.release.component" }}' \
    "$MANAGER_IMAGE")"
  IFS='|' read -r MANAGER_IMAGE_ID MANAGER_SOURCE MANAGER_COMMIT \
    MANAGER_INPUT_TREE MANAGER_COMPONENT <<< "$MANAGER_INSPECT"
  if [[ ! "$MANAGER_IMAGE_ID" =~ ^sha256:[a-f0-9]{64}$ \
     || "$MANAGER_SOURCE" != "accounting-phase4-task46" \
     || "$MANAGER_COMMIT" != "$NT_COMMIT" \
     || "$MANAGER_INPUT_TREE" != "$BUILD_INPUT_TREE_SHA256" \
     || "$MANAGER_COMPONENT" != "manager" ]]; then
    echo "Task 4.6 manager image provenance mismatch: id=$MANAGER_IMAGE_ID source=$MANAGER_SOURCE commit=$MANAGER_COMMIT tree=$MANAGER_INPUT_TREE component=$MANAGER_COMPONENT" >&2
    exit 6
  fi

  RELAY_IMAGE="nt-v3-accounting-task46-telegram-relay:$SHORT_COMMIT"
  run_child phase4-task46-telegram-relay-image \
    docker build \
      --label org.opencontainers.image.revision="$NT_COMMIT" \
      --label org.opencontainers.image.created="$RUN_UTC" \
      --label org.opencontainers.image.source=accounting-phase4-task46 \
      --label ntv3.build.branch=codex/binance-accounting-phase4-integration \
      --label ntv3.build.input_tree_sha256="$BUILD_INPUT_TREE_SHA256" \
      --label ntv3.release.component=telegram-relay \
      --tag "$RELAY_IMAGE" \
      --file "$RELEASE_CONTEXT/ops/telegram-relay/Dockerfile" \
      "$RELEASE_CONTEXT"
  RELAY_INSPECT="$(docker image inspect --format \
    '{{.Id}}|{{ index .Config.Labels "org.opencontainers.image.source" }}|{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}|{{ index .Config.Labels "ntv3.release.component" }}' \
    "$RELAY_IMAGE")"
  IFS='|' read -r RELAY_IMAGE_ID RELAY_SOURCE RELAY_COMMIT \
    RELAY_INPUT_TREE RELAY_COMPONENT <<< "$RELAY_INSPECT"
  if [[ ! "$RELAY_IMAGE_ID" =~ ^sha256:[a-f0-9]{64}$ \
     || "$RELAY_SOURCE" != "accounting-phase4-task46" \
     || "$RELAY_COMMIT" != "$NT_COMMIT" \
     || "$RELAY_INPUT_TREE" != "$BUILD_INPUT_TREE_SHA256" \
     || "$RELAY_COMPONENT" != "telegram-relay" ]]; then
    echo "Task 4.6 relay image provenance mismatch: id=$RELAY_IMAGE_ID source=$RELAY_SOURCE commit=$RELAY_COMMIT tree=$RELAY_INPUT_TREE component=$RELAY_COMPONENT" >&2
    exit 6
  fi

  RELEASE_ARCH="$(dpkg --print-architecture 2>/dev/null || uname -m)"
  case "$RELEASE_ARCH" in
    x86_64|amd64) RELEASE_ARCH=amd64 ;;
    aarch64|arm64) RELEASE_ARCH=arm64 ;;
    *)
      echo "Unsupported release wheel architecture: $RELEASE_ARCH" >&2
      exit 6
      ;;
  esac
  RELEASE_OUTPUT_DIR="$RELEASE_CONTEXT/runner/wheelhouse/$RELEASE_ARCH"
  RELEASE_BUILD_MATERIAL=()
  while IFS= read -r -d '' BUILD_MATERIAL; do
    [[ "$BUILD_MATERIAL" == "$RELEASE_CONTEXT/runner/wheelhouse/.gitkeep" ]] \
      || RELEASE_BUILD_MATERIAL+=("${BUILD_MATERIAL#"$RELEASE_CONTEXT/"}")
  done < <(find "$RELEASE_CONTEXT/runner/wheelhouse" -type f -print0 2>/dev/null || true)
  if [[ ${#RELEASE_BUILD_MATERIAL[@]} -ne 0 ]]; then
    echo "Clean release context contains unexpected pre-existing build material:" >&2
    printf '  %s\n' "${RELEASE_BUILD_MATERIAL[@]}" >&2
    exit 6
  fi
  run_child phase4-task46-runner-wheel \
    "$RELEASE_CONTEXT/scripts/build-nautilus-wheel.sh"

  WHEEL_FILES=("$RELEASE_OUTPUT_DIR"/nautilus_trader-*.whl)
  if [[ ${#WHEEL_FILES[@]} -ne 1 || ! -f "${WHEEL_FILES[0]}" ]]; then
    echo "Expected exactly one final release wheel for $RELEASE_ARCH; found ${#WHEEL_FILES[@]}" >&2
    exit 6
  fi
  WHEEL_ARTIFACT="release-context/runner/wheelhouse/$RELEASE_ARCH/$(basename -- "${WHEEL_FILES[0]}")"
  WHEEL_DIGEST_OUTPUT="$(sha256sum -- "${WHEEL_FILES[0]}")"
  WHEEL_SHA256="${WHEEL_DIGEST_OUTPUT%% *}"
  BUILD_MATERIALS_FILE="$RELEASE_OUTPUT_DIR/ntcore-build-materials.txt"
  if [[ ! -f "$BUILD_MATERIALS_FILE" ]]; then
    echo "Expected NT-core build materials report: $BUILD_MATERIALS_FILE" >&2
    exit 6
  fi
  # shellcheck disable=SC1091
  source "$RELEASE_CONTEXT/runner/release-build-materials.env"
  if ! grep -Fq "rustc $RUST_TOOLCHAIN_VERSION (" "$BUILD_MATERIALS_FILE" \
     || ! grep -Fqx "release: $RUST_TOOLCHAIN_VERSION" "$BUILD_MATERIALS_FILE" \
     || ! grep -Fq "cargo $RUST_TOOLCHAIN_VERSION (" "$BUILD_MATERIALS_FILE"; then
    echo "NT-core build materials do not prove Rust/Cargo $RUST_TOOLCHAIN_VERSION" >&2
    exit 6
  fi
  BUILD_MATERIALS_DIGEST_OUTPUT="$(sha256sum -- "$BUILD_MATERIALS_FILE")"
  BUILD_MATERIALS_SHA256="${BUILD_MATERIALS_DIGEST_OUTPUT%% *}"
  echo "final release wheel: $WHEEL_ARTIFACT"
  echo "final release wheel sha256: $WHEEL_SHA256"
  echo "final build materials sha256: $BUILD_MATERIALS_SHA256"

  verify_nt_release_source "$NT_COMMIT"
  if [[ "$BUILD_INPUT_TREE_SHA256" != "$INITIAL_BUILD_INPUT_TREE_SHA256" ]]; then
    echo "NT-V3 build input tree changed before image build" >&2
    exit 6
  fi

  CORE_IMAGE="nt-v3-accounting-task46-runner:$SHORT_COMMIT"
  IMAGE_REVISION="pending:$CORE_IMAGE"
  run_child phase4-task46-runner-image \
    docker build \
      --build-arg NT_CORE_BUILD_MODE=release-wheel \
      --build-arg NTV3_BUILD_COMMIT="$NT_COMMIT" \
      --build-arg NTV3_BUILD_BRANCH=codex/binance-accounting-phase4-integration \
      --build-arg NTV3_BUILD_DATE="$RUN_UTC" \
      --build-arg NTV3_BUILD_SOURCE=accounting-phase4-task46 \
      --build-arg NTV3_BUILD_INPUT_TREE_SHA256="$BUILD_INPUT_TREE_SHA256" \
      --build-arg NTV3_BUILD_MATERIALS_SHA256="$BUILD_MATERIALS_SHA256" \
      --build-arg NTV3_BUILD_WHEEL_SHA256="$WHEEL_SHA256" \
      --label ntv3.release.component=runner \
      --tag "$CORE_IMAGE" \
      --file "$RELEASE_CONTEXT/runner/Dockerfile" \
      "$RELEASE_CONTEXT"
  IMAGE_REVISION="$(docker image inspect --format '{{.Id}}' "$CORE_IMAGE")"
  IMAGE_SOURCE="$(docker image inspect --format '{{ index .Config.Labels "org.opencontainers.image.source" }}' "$CORE_IMAGE")"
  IMAGE_COMMIT="$(docker image inspect --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' "$CORE_IMAGE")"
  IMAGE_BUILD_MODE="$(docker image inspect --format '{{ index .Config.Labels "ntv3.nt_core.build_mode" }}' "$CORE_IMAGE")"
  IMAGE_INPUT_TREE="$(docker image inspect --format '{{ index .Config.Labels "ntv3.build.input_tree_sha256" }}' "$CORE_IMAGE")"
  IMAGE_MATERIALS="$(docker image inspect --format '{{ index .Config.Labels "ntv3.build.materials_sha256" }}' "$CORE_IMAGE")"
  IMAGE_WHEEL="$(docker image inspect --format '{{ index .Config.Labels "ntv3.build.wheel_sha256" }}' "$CORE_IMAGE")"
  IMAGE_COMPONENT="$(docker image inspect --format '{{ index .Config.Labels "ntv3.release.component" }}' "$CORE_IMAGE")"
  if [[ "$IMAGE_SOURCE" != "accounting-phase4-task46" \
     || "$IMAGE_COMMIT" != "$NT_COMMIT" \
     || "$IMAGE_BUILD_MODE" != "release-wheel" \
     || "$IMAGE_INPUT_TREE" != "$BUILD_INPUT_TREE_SHA256" \
     || "$IMAGE_MATERIALS" != "$BUILD_MATERIALS_SHA256" \
     || "$IMAGE_WHEEL" != "$WHEEL_SHA256" \
     || "$IMAGE_COMPONENT" != "runner" ]]; then
    echo "Task 4.6 runner image provenance mismatch: source=$IMAGE_SOURCE commit=$IMAGE_COMMIT mode=$IMAGE_BUILD_MODE tree=$IMAGE_INPUT_TREE materials=$IMAGE_MATERIALS wheel=$IMAGE_WHEEL component=$IMAGE_COMPONENT" >&2
    exit 6
  fi
  echo "release image: $CORE_IMAGE"
  echo "release image digest: $IMAGE_REVISION"
  echo "release image source: $IMAGE_SOURCE"
  echo "release image commit: $IMAGE_COMMIT"
  echo "release image core mode: $IMAGE_BUILD_MODE"
  echo "release image input tree sha256: $IMAGE_INPUT_TREE"
  echo "release image materials sha256: $IMAGE_MATERIALS"
  echo "release image wheel sha256: $IMAGE_WHEEL"
  CORE_RELEASE_RESULT="BUILT (Task 4.6 exact runner/manager/relay images)"

  PHASE4_INSTALLED_WHEEL_SCRIPT='
export PYTHONPATH=/release-test-deps:/release-test-deps/nui
python -m pip install --quiet "pytest>=7.4.4,<8.0.0" pytest-asyncio==0.23.8 pytest-timeout "pytest-mock>=3.15.1,<4.0.0" "aiohttp>=3.13.3,<4.0.0" "pytest-aiohttp>=1.1.0,<2.0.0"
python - <<"PY"
import pydantic
import nautilus_trader.adapters.binance.config as config
import nautilus_trader.adapters.binance.execution as common_execution
import nautilus_trader.adapters.binance.futures.execution as futures_execution
import nautilus_trader.execution.messages as messages
import nui.sdk.settings as settings
import sdk.settings as runner_settings

for module in (config, common_execution, futures_execution):
    assert "/site-packages/" in module.__file__, module.__file__
    assert "/work/" not in module.__file__, module.__file__
assert messages.__file__.endswith(".so"), messages.__file__
assert "/site-packages/" in messages.__file__, messages.__file__
assert "/work/" not in messages.__file__, messages.__file__
assert pydantic.__version__ == "2.14.3"
assert settings.get_settings().strategy_accounting_mode == "off"
assert runner_settings.get_settings().capital_reservation_mode == "off"
print(config.__file__)
print(common_execution.__file__)
print(futures_execution.__file__)
print(messages.__file__)
print(pydantic.__file__)
print(settings.__file__)
print(runner_settings.__file__)
PY
exec python -m pytest -q -p no:cacheprovider --import-mode=importlib \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/unit_tests/execution/test_engine.py \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/unit_tests/live/test_execution_engine.py \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_config_validation.py \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_execution_futures.py \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_execution_futures_margin_type.py \
  /opt/ntv3-venv/lib/python3.12/site-packages/tests/integration_tests/adapters/binance/test_execution_spot.py
'
  run_child phase4-task46-installed-wheel \
    docker run --rm --user 0 \
      --volume "$ROOT_DIR/nautilus_core/tests:/opt/ntv3-venv/lib/python3.12/site-packages/tests:ro" \
      --volume "$ROOT_DIR/nui:/release-test-deps/nui:ro" \
      --workdir /tmp \
      --entrypoint /bin/sh \
      "$CORE_IMAGE" \
      -c "$PHASE4_INSTALLED_WHEEL_SCRIPT"

  verify_nt_release_source "$NT_COMMIT"
  run_child phase4-task46-component-content \
    verify_task46_component_content

  run_child phase4-task46-component-runtime-smokes \
    verify_task46_component_runtime

  exit 0
fi

if [[ "$PHASE" == "phase3" ]]; then
  run_child phase3-settings-reuse-contract \
    python3 -m pytest -q \
      tests/accounting/test_release_lane.py::test_phase3_plan_is_explicitly_scoped \
      tests/accounting/test_release_lane.py::test_phase3_checkpoint_is_clear_before_feature_artifacts_exist \
      tests/accounting/test_release_lane.py::test_phase3_checkpoint_rejects_materialized_planned_artifact \
      tests/accounting/test_release_lane.py::test_phase3_checkpoint_accepts_collected_reset_artifacts \
      tests/accounting/test_release_lane.py::test_preflight_validates_resolved_runner_environment_not_raw_occurrences \
      tests/accounting/test_release_lane.py::test_phase3_platform_and_runner_mode_wiring_defaults_off \
      tests/accounting/test_release_lane.py::test_hard_do_not_create_registry \
      tests/accounting/test_release_lane.py::test_phase3_hard_do_not_create_registry \
      tests/accounting/test_release_lane.py::test_phase3_wallet_route_guard_catches_decorator_bypass_forms \
      tests/accounting/test_release_lane.py::test_designated_reuse_seams_remain_canonical \
      tests/test_sdk_settings.py::test_from_env_defaults_when_unset \
      tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_accepts_only_supported_values \
      tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_defaults_off_and_is_immutable \
      tests/test_sdk_settings.py::test_phase3_strategy_accounting_mode_rejects_unsupported_values \
      tests/test_sdk_settings.py::test_settings_imports_from_runner_sdk_bind_mount_topology \
      tests/test_sdk_settings.py::test_settings_uses_unambiguous_package_relative_risk_calendar_import

  run_child phase3-schema \
    python3 -m pytest -q \
      tests/accounting/test_014_strategy_accounting.py \
      tests/accounting/test_015_nui_pnl_misattribution.py \
      tests/test_p1_05_role_separation_grants.py

  run_child phase3-client-sdk \
    python3 -m pytest -q "${PHASE3_CLIENT_SDK_TESTS[@]}"

  run_child phase3-attribution \
    python3 -m pytest -q "${PHASE3_ATTRIBUTION_TESTS[@]}"

  run_child phase3-wallet \
    python3 -m pytest -q "${PHASE3_WALLET_TESTS[@]}"

  run_child phase3-reset \
    python3 -m pytest -q "${PHASE3_RESET_TESTS[@]}"

  run_child phase3-ui-build \
    npm --prefix nui/manager/static/v3 run build

  run_child phase3-ui-contract \
    python3 -m pytest -q "${PHASE3_UI_CONTRACT_TESTS[@]}"

  run_child phase3-ui \
    npx playwright test --config tests/ui/playwright.config.js \
      "${PHASE3_UI_TESTS[@]}"

  echo
  echo "== phase3-task46-runner-reuse =="
  print_command docker image inspect "nt-v3-accounting-task46-runner:$SHORT_COMMIT"
  if reuse_phase4_task46_runner; then
    PHASE3_REUSED_TASK46=1
  else
    PHASE3_REUSE_STATUS=$?
    if [[ "$PHASE3_REUSE_STATUS" -ne 1 ]]; then
      exit "$PHASE3_REUSE_STATUS"
    fi
    PHASE3_REUSED_TASK46=0
    echo "exact Task 4.6 runner is absent; using standalone Phase 3 fallback"
  fi

  if [[ "$PHASE3_REUSED_TASK46" -eq 0 ]]; then
    run_child phase3-core-wheel \
      ./scripts/build-nautilus-wheel.sh

    CORE_IMAGE="nt-v3-accounting-phase3-core:$SHORT_COMMIT"
    run_child phase3-core-image \
      docker build \
        --build-arg NT_CORE_BUILD_MODE=release-wheel \
        --build-arg NTV3_BUILD_COMMIT="$NT_COMMIT" \
        --build-arg NTV3_BUILD_DATE="$RUN_UTC" \
        --build-arg NTV3_BUILD_SOURCE=accounting-phase3 \
        --tag "$CORE_IMAGE" \
        --file runner/Dockerfile \
        .
    IMAGE_REVISION="$(docker image inspect --format '{{.Id}}' "$CORE_IMAGE")"
    IMAGE_SOURCE="accounting-phase3"
    CORE_RELEASE_RESULT="BUILT (standalone Phase 3 fallback)"
  fi

  PHASE3_CORE_PATHS=()
  for test_path in "${PHASE3_CORE_TESTS[@]}"; do
    PHASE3_CORE_PATHS+=(
      "/opt/ntv3-venv/lib/python3.12/site-packages/tests/${test_path#nautilus_core/tests/}"
    )
  done
  run_child phase3-core-tests \
    docker run --rm --user 0 \
      --volume "$ROOT_DIR/nautilus_core/tests:/opt/ntv3-venv/lib/python3.12/site-packages/tests:ro" \
      --volume "$ROOT_DIR/nui:/release-test-deps/nui:ro" \
      --workdir /tmp \
      --entrypoint /bin/sh \
      "$CORE_IMAGE" \
      -c 'export PYTHONPATH=/release-test-deps && python -m pip install --quiet "pytest>=7.4.4,<8.0.0" pytest-asyncio==0.23.8 pytest-timeout "pytest-mock>=3.15.1,<4.0.0" "aiohttp>=3.13.3,<4.0.0" "pytest-aiohttp>=1.1.0,<2.0.0" && exec python -m pytest -q -p no:cacheprovider --import-mode=importlib "$@"' \
      accounting-phase3-core-tests "${PHASE3_CORE_PATHS[@]}"

  if [[ -n "${STRATEGIES_REPO:-}" ]]; then
    if ! STRATEGIES_PRETEST_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"; then
      STRATEGY_SECTION_RESULT="UNVERIFIED (pre-test HEAD unreadable)"
      echo "Unable to verify Strategies checkout HEAD before Phase 3 tests" >&2
      exit 4
    fi
    if [[ "$STRATEGIES_PRETEST_SHA" != "$STRATEGIES_REFERENCE_SHA" ]]; then
      echo "Strategies checkout HEAD changed before Phase 3 tests" >&2
      exit 4
    fi
    STRATEGIES_PRETEST_STATUS=""
    if STRATEGIES_PRETEST_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
      STRATEGIES_PRETEST_STATUS_CODE=0
    else
      STRATEGIES_PRETEST_STATUS_CODE=$?
    fi
    if [[ "$STRATEGIES_PRETEST_STATUS_CODE" -ne 0 ]]; then
      STRATEGY_SECTION_RESULT="UNVERIFIED (pre-test status unreadable)"
      echo "Unable to verify Strategies checkout status before Phase 3 tests" >&2
      exit 4
    fi
    if [[ -n "$STRATEGIES_PRETEST_STATUS" ]]; then
      echo "Strategies checkout must be clean before Phase 3 tests" >&2
      exit 4
    fi
    pushd "$STRATEGIES_REPO" >/dev/null
    STRATEGY_SECTION_RESULT="STARTED (Phase 3 Tasks 3.2+3.3 strategy paths/evidence)"
    if run_child phase3-strategies \
      env PYTHONPATH="$STRATEGIES_REPO" python3 -m pytest -q \
        "${PHASE3_STRATEGIES_TESTS[@]}"; then
      STRATEGY_TEST_STATUS=0
    else
      STRATEGY_TEST_STATUS=$?
    fi
    popd >/dev/null
    if ! STRATEGIES_POSTTEST_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"; then
      STRATEGY_SECTION_RESULT="UNVERIFIED (post-test HEAD unreadable)"
      exit 4
    fi
    STRATEGIES_POSTTEST_STATUS=""
    if STRATEGIES_POSTTEST_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
      STRATEGIES_POSTTEST_STATUS_CODE=0
    else
      STRATEGIES_POSTTEST_STATUS_CODE=$?
    fi
    if [[ "$STRATEGIES_POSTTEST_STATUS_CODE" -ne 0 ]]; then
      STRATEGY_SECTION_RESULT="UNVERIFIED (post-test status unreadable)"
      exit 4
    fi
    if [[ "$STRATEGIES_POSTTEST_SHA" != "$STRATEGIES_PRETEST_SHA" ]] \
       || [[ -n "$STRATEGIES_POSTTEST_STATUS" ]]; then
      STRATEGY_SECTION_RESULT="UNSTABLE (checkout changed during Phase 3 tests)"
      exit 4
    fi
    STRATEGIES_TESTED_SHA="$STRATEGIES_POSTTEST_SHA"
    if [[ "$STRATEGY_TEST_STATUS" -ne 0 ]]; then
      STRATEGY_SECTION_RESULT="FAILED (exit $STRATEGY_TEST_STATUS)"
      exit "$STRATEGY_TEST_STATUS"
    fi
    STRATEGY_SECTION_RESULT="PASSED (Phase 3 Tasks 3.2+3.3 strategy paths/evidence; clean stable checkout)"
  else
    echo
    echo "== phase3-strategies =="
    echo "SKIP: set STRATEGIES_REPO to collect the external Phase 3 strategy tests"
  fi
  exit 0
fi

if [[ "$PHASE" == "phase2" ]]; then
  run_child phase2-schema \
    python3 -m pytest -q "${PHASE2_SCHEMA_TESTS[@]}"

  run_child phase2-ledger \
    python3 -m pytest -q "${PHASE2_LEDGER_TESTS[@]}"

  run_child phase2-reset-restart \
    python3 -m pytest -q "${PHASE2_RESET_RESTART_TESTS[@]}"

  run_child phase2-calendar \
    python3 -m pytest -q "${PHASE2_CALENDAR_TESTS[@]}"

  run_child phase2-rebuild-reconciliation \
    python3 -m pytest -q "${PHASE2_REBUILD_RECONCILIATION_TESTS[@]}"

  run_child phase2-reuse-do-not-create \
    python3 -m pytest -q tests/accounting/test_release_lane.py -k \
      "hard_do_not_create_registry or designated_reuse_seams_remain_canonical"

  PG_IMAGE="nt-v3-accounting-postgres-test:$SHORT_COMMIT"
  run_child phase2-ui-postgres-build \
    docker build \
    --tag "$PG_IMAGE" \
    --file postgres/Dockerfile \
    .
  PG_IMAGE_REVISION="$(docker image inspect --format '{{.Id}}' "$PG_IMAGE")"
  IMAGE_REVISION="postgres=$PG_IMAGE_REVISION"

  run_child phase2-ui-screenshot-chain \
    env NT_V3_PG_IMAGE="$PG_IMAGE" \
    npx playwright test --config tests/ui/playwright.config.js "${UI_TESTS[@]}"

  exit 0
fi

run_child manager-sdk-schema \
  python3 -m pytest -q "${MANAGER_SDK_SCHEMA_TESTS[@]}"

run_child source-schema-reuse \
  python3 -m pytest -q tests/accounting/test_release_lane.py -k \
  "hard_do_not_create_registry or designated_reuse_seams_remain_canonical"

run_child safety-regressions \
  python3 -m pytest -q "${SAFETY_TESTS[@]}"

if [[ -n "${STRATEGIES_REPO:-}" ]]; then
  if ! STRATEGIES_PRETEST_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"; then
    STRATEGY_SECTION_RESULT="UNVERIFIED (pre-test HEAD unreadable)"
    echo "Unable to verify Strategies checkout HEAD before tests: $STRATEGIES_REPO" >&2
    exit 4
  fi
  STRATEGIES_PRETEST_STATUS=""
  if STRATEGIES_PRETEST_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
    STRATEGIES_PRETEST_STATUS_CODE=0
  else
    STRATEGIES_PRETEST_STATUS_CODE=$?
  fi
  if [[ "$STRATEGIES_PRETEST_STATUS_CODE" -ne 0 ]]; then
    STRATEGY_SECTION_RESULT="UNVERIFIED (pre-test status unreadable)"
    echo "Unable to verify Strategies checkout status before tests: $STRATEGIES_REPO" >&2
    exit 4
  fi
  if [[ -n "$STRATEGIES_PRETEST_STATUS" ]]; then
    STRATEGY_SECTION_RESULT="DIRTY (checkout dirty before tests)"
    echo "Strategies checkout must be clean before tests: $STRATEGIES_REPO" >&2
    exit 4
  fi
  if [[ "$STRATEGIES_PRETEST_SHA" != "$STRATEGIES_REFERENCE_SHA" ]]; then
    STRATEGY_SECTION_RESULT="UNSTABLE (HEAD changed before tests)"
    echo "Strategies checkout HEAD changed before tests: $STRATEGIES_REFERENCE_SHA -> $STRATEGIES_PRETEST_SHA" >&2
    exit 4
  fi
  if [[ -n "${STRATEGIES_COMMIT:-}" && "$STRATEGIES_COMMIT" != "$STRATEGIES_PRETEST_SHA" ]]; then
    STRATEGY_SECTION_RESULT="UNVERIFIED (STRATEGIES_COMMIT mismatch before tests)"
    echo "STRATEGIES_COMMIT $STRATEGIES_COMMIT does not match pre-test checkout HEAD $STRATEGIES_PRETEST_SHA" >&2
    exit 4
  fi
  pushd "$STRATEGIES_REPO" >/dev/null
  STRATEGY_SECTION_RESULT="STARTED (see section output and lane result)"
  if run_child strategy-safety-regressions \
    env PYTHONPATH="$STRATEGIES_REPO" python3 -m pytest -q "${STRATEGY_TESTS[@]}"; then
    STRATEGY_TEST_STATUS=0
  else
    STRATEGY_TEST_STATUS=$?
  fi
  popd >/dev/null
  if ! STRATEGIES_POSTTEST_SHA="$(git -C "$STRATEGIES_REPO" rev-parse HEAD)"; then
    STRATEGIES_TESTED_SHA="unverified (post-test HEAD unreadable)"
    STRATEGY_SECTION_RESULT="UNVERIFIED (post-test HEAD unreadable; test exit $STRATEGY_TEST_STATUS)"
    exit 4
  fi
  if [[ "$STRATEGIES_POSTTEST_SHA" != "$STRATEGIES_PRETEST_SHA" ]]; then
    STRATEGIES_TESTED_SHA="unverified (started $STRATEGIES_PRETEST_SHA; ended $STRATEGIES_POSTTEST_SHA)"
    STRATEGY_SECTION_RESULT="UNSTABLE (HEAD changed during tests; test exit $STRATEGY_TEST_STATUS)"
    echo "Strategies checkout HEAD changed during tests: $STRATEGIES_PRETEST_SHA -> $STRATEGIES_POSTTEST_SHA" >&2
    exit 4
  fi
  if STRATEGIES_POSTTEST_STATUS="$(git -C "$STRATEGIES_REPO" status --porcelain)"; then
    STRATEGIES_POSTTEST_STATUS_CODE=0
  else
    STRATEGIES_POSTTEST_STATUS_CODE=$?
  fi
  if [[ "$STRATEGIES_POSTTEST_STATUS_CODE" -ne 0 ]]; then
    STRATEGIES_TESTED_SHA="unverified ($STRATEGIES_POSTTEST_SHA; post-test status unreadable)"
    STRATEGY_SECTION_RESULT="UNVERIFIED (post-test status unreadable; test exit $STRATEGY_TEST_STATUS)"
    exit 4
  fi
  if [[ -n "$STRATEGIES_POSTTEST_STATUS" ]]; then
    STRATEGIES_TESTED_SHA="unverified ($STRATEGIES_POSTTEST_SHA; checkout dirty after tests)"
    STRATEGY_SECTION_RESULT="DIRTY (checkout changed during tests; test exit $STRATEGY_TEST_STATUS)"
    echo "Strategies checkout became dirty during tests: $STRATEGIES_REPO" >&2
    exit 4
  fi
  STRATEGIES_TESTED_SHA="$STRATEGIES_POSTTEST_SHA"
  if [[ "$STRATEGY_TEST_STATUS" -eq 0 ]]; then
    STRATEGY_SECTION_RESULT="PASSED (clean, stable checkout verified)"
  else
    STRATEGY_SECTION_RESULT="FAILED (exit $STRATEGY_TEST_STATUS; clean, stable checkout verified)"
    exit "$STRATEGY_TEST_STATUS"
  fi
else
  echo
  echo "== strategy-safety-regressions =="
  echo "SKIP: set STRATEGIES_REPO to run the reference-repository gate"
fi

CORE_IMAGE="nt-v3-accounting-core-test:$SHORT_COMMIT"
IMAGE_REVISION="pending:$CORE_IMAGE"
run_child vendored-core-build \
  docker build \
  --build-arg NT_CORE_BUILD_MODE=local \
  --build-arg NTV3_BUILD_COMMIT="$NT_COMMIT" \
  --build-arg NTV3_BUILD_DATE="$RUN_UTC" \
  --build-arg NTV3_BUILD_SOURCE=accounting-release \
  --tag "$CORE_IMAGE" \
  --file runner/Dockerfile \
  .
IMAGE_REVISION="$(docker image inspect --format '{{.Id}}' "$CORE_IMAGE")"

CORE_TEST_PATHS=()
for test_path in "${CORE_TESTS[@]}"; do
  CORE_TEST_PATHS+=("/work/$test_path")
done
run_child vendored-core-tests \
  docker run --rm --user 0 \
  --volume "$ROOT_DIR:/work:ro" \
  --volume "$ROOT_DIR/nautilus_core/tests/test_data:/opt/ntv3-venv/lib/python3.12/site-packages/tests/test_data:ro" \
  --workdir /tmp \
  --entrypoint /bin/sh \
  "$CORE_IMAGE" \
  -c 'python -m pip install --quiet "pytest>=7.4.4,<8.0.0" pytest-asyncio==0.23.8 pytest-timeout && exec python -m pytest -q --import-mode=importlib "$@"' \
  accounting-core-tests "${CORE_TEST_PATHS[@]}"

PG_IMAGE="nt-v3-accounting-postgres-test:$SHORT_COMMIT"
run_child selected-ui-postgres-build \
  docker build \
  --tag "$PG_IMAGE" \
  --file postgres/Dockerfile \
  .
PG_IMAGE_REVISION="$(docker image inspect --format '{{.Id}}' "$PG_IMAGE")"
IMAGE_REVISION="runner=$IMAGE_REVISION; postgres=$PG_IMAGE_REVISION"

run_child selected-ui \
  env NT_V3_PG_IMAGE="$PG_IMAGE" \
  npx playwright test --config tests/ui/playwright.config.js "${UI_TESTS[@]}"
