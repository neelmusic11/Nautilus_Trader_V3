"""
test_frontend_build.py — verify the compiled frontend JS exists and is valid.

Does NOT require the stack to be running. Runs against the local filesystem.

Run:
    pytest tests/test_frontend_build.py -v
"""

import os
import re
import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_DIR = os.path.join(REPO_ROOT, "nui", "manager", "static", "v3", "dist")
SRC_DIR = os.path.join(REPO_ROOT, "nui", "manager", "static", "v3")


class TestDistFiles:
    def test_dist_directory_exists(self):
        assert os.path.isdir(DIST_DIR), (
            f"dist/ directory not found at {DIST_DIR}. "
            "Run: ./scripts/build-frontend.sh"
        )

    def test_app_js_exists(self):
        path = os.path.join(DIST_DIR, "v3_app.js")
        assert os.path.exists(path), f"v3_app.js not found: {path}"

    def test_ext_js_exists(self):
        path = os.path.join(DIST_DIR, "v3_ext.js")
        assert os.path.exists(path), f"v3_ext.js not found: {path}"

    def test_app_js_non_empty(self):
        path = os.path.join(DIST_DIR, "v3_app.js")
        size = os.path.getsize(path)
        assert size > 10_000, f"v3_app.js is suspiciously small ({size} bytes)"

    def test_ext_js_non_empty(self):
        path = os.path.join(DIST_DIR, "v3_ext.js")
        size = os.path.getsize(path)
        assert size > 5_000, f"v3_ext.js is suspiciously small ({size} bytes)"

    def test_app_js_not_jsx(self):
        """Ensure JSX syntax is compiled away (no <Component/>-style tags)."""
        path = os.path.join(DIST_DIR, "v3_app.js")
        with open(path) as f:
            content = f.read(4096)  # check first 4 KB
        # JSX would still have React.createElement if compiled correctly
        assert "React.createElement" in content or "jsx" in content.lower(), (
            "v3_app.js does not look like compiled React output"
        )


class TestSourceFiles:
    def test_jsx_files_exist(self):
        for name in ("v3_app.jsx", "v3_ext.jsx"):
            path = os.path.join(SRC_DIR, "components", name)
            assert os.path.exists(path), f"Source JSX not found: {path}"

    def test_data_files_exist(self):
        # Updated 2026-05-04: nt_store.js / nt_bus.js were planned but the
        # refactor was consolidated into nt_data.js + helpers.js. Track
        # what actually ships.
        for name in ("nt_data.js", "helpers.js"):
            path = os.path.join(SRC_DIR, "data", name)
            assert os.path.exists(path), f"Data module not found: {path}"

    def test_no_google_fonts_cdn_in_ui_assets(self):
        """Self-hosted fonts: Google Fonts CDN must not appear in ui_assets.py."""
        path = os.path.join(REPO_ROOT, "nui", "manager", "ui_assets.py")
        if not os.path.exists(path):
            pytest.skip("ui_assets.py not found")
        with open(path) as f:
            content = f.read()
        assert "fonts.googleapis.com" not in content, (
            "Google Fonts CDN found in ui_assets.py — should use self-hosted fonts"
        )
        assert "fonts.gstatic.com" not in content, (
            "Google Fonts CDN (gstatic) found in ui_assets.py"
        )

    def test_no_babel_standalone_cdn_in_ui_assets(self):
        """Precompiled JSX: @babel/standalone <script> must not be loaded
        at runtime in ui_assets.py. Matches actual <script src> patterns,
        ignoring bare strings in historical comments.
        """
        path = os.path.join(REPO_ROOT, "nui", "manager", "ui_assets.py")
        if not os.path.exists(path):
            pytest.skip("ui_assets.py not found")
        with open(path) as f:
            content = f.read()
        import re as _re
        live_babel_script = _re.search(
            r'<script[^>]+src=[\'"][^\'"]*babel[^\'"]*[\'"][^>]*>',
            content,
        )
        assert live_babel_script is None, (
            "Live @babel/standalone <script> still in ui_assets.py — JSX should be precompiled"
        )

    def test_font_files_present(self):
        fonts_dir = os.path.join(REPO_ROOT, "nui", "manager", "static", "fonts")
        if not os.path.isdir(fonts_dir):
            pytest.skip("fonts/ directory not found")
        font_files = os.listdir(fonts_dir)
        assert any("woff2" in f for f in font_files), (
            "No .woff2 font files found in static/fonts/"
        )

    def test_phase3_strategy_wallets_extend_existing_portfolio_store(self):
        """Phase 3 reuses Portfolio + NTStore.capitalSummary for wallet display."""
        app_path = os.path.join(SRC_DIR, "components", "v3_app.jsx")
        data_path = os.path.join(SRC_DIR, "data", "nt_data.js")
        with open(app_path) as f:
            app = f.read()
        with open(data_path) as f:
            data = f.read()

        assert "function StrategyWalletsPanel" in app
        assert 'data-testid="strategy-wallets"' in app
        assert 'data-testid="strategy-wallets-unavailable"' in app
        assert "loss_contribution_rank" in app
        assert 'if (mode === "off" || status === "off") return null;' in app
        assert "cap.legacy_diagnostics.summary" in app
        assert "NTStore.capitalSummary" in app
        assert 'data-testid="legacy-pnl-unavailable"' in app
        assert 'value == null ? "—"' in app
        assert "legacySummary != null" in app
        assert "NTStore.capitalSummary != null" in app
        assert "Capital summary diagnostic payload is unavailable" in app
        assert "Known realized subtotal" in app
        assert "strategyWallet" not in data
        assert "_fetchCapitalSummaryPayload(10000)" in data

    def test_capital_summary_loading_and_failure_never_enable_legacy_fallback(self):
        app_path = os.path.join(SRC_DIR, "components", "v3_app.jsx")
        dist_path = os.path.join(DIST_DIR, "v3_app.js")
        data_path = os.path.join(SRC_DIR, "data", "nt_data.js")
        with open(app_path) as f:
            app = f.read()
        with open(dist_path) as f:
            dist = f.read()
        with open(data_path) as f:
            data = f.read()

        assert "capitalSummary: null" in data
        assert "Null means no capital-summary response object is retained" in data
        assert "Strategy-money cards never use legacy store fallback" in data
        assert "capitalSummaryLoading: true" in data
        assert "window.NTStore.capitalSummaryLoading = true;" in data
        assert data.count("window.NTStore.capitalSummaryLoading = false;") >= 1
        assert "window.NTStore.capitalSummaryLoading = preserveLoading;" in data
        assert "_markCapitalSummaryUnavailable" in data
        assert "[NTData] capital-summary:" in data
        assert "allowLegacyStoreFallback" not in app
        assert "allowLegacyStoreFallback" not in dist

    def test_task45_capital_summary_authority_is_monotonic_bounded_and_ages_client_side(self):
        """Task 4.5 keeps one store/poller while making authority revocable."""
        app_path = os.path.join(SRC_DIR, "components", "v3_app.jsx")
        app_dist_path = os.path.join(DIST_DIR, "v3_app.js")
        data_path = os.path.join(SRC_DIR, "data", "nt_data.js")
        with open(app_path) as f:
            app = f.read()
        with open(app_dist_path) as f:
            app_dist = f.read()
        with open(data_path) as f:
            data = f.read()

        for contract in (
            "capitalSummaryGeneration: 0",
            "capitalSummaryReceivedAt: null",
            "capitalSummaryUnavailableReason:",
            "_capitalSummaryRequestGeneration",
            "_capitalSummaryExpiryTimer",
            "_clearCapitalSummaryExpiryTimer",
            "_armCapitalSummaryExpiryTimer",
            "_fetchCapitalSummaryPayload",
            "_capitalSummaryIsFresh",
            "_markCapitalSummaryUnavailable",
            "_fetchCapitalSummaryPayload(10000)",
            "projection_as_of",
            "display_max_age_seconds",
        ):
            assert contract in data
        assert "requestGeneration !== _capitalSummaryRequestGeneration" in data
        assert "capitalSummaryGeneration = requestGeneration" in data
        assert 'window.addEventListener("pagehide", _clearCapitalSummaryExpiryTimer)' in data
        assert "window.NTStore.capitalSummary !== capitalSummary" in data
        assert "window.NTStore.capitalSummary !== acceptedCapitalSummary" in data
        assert "var preserveLoading = expiringAccepted" in data
        fetch_start = data[data.index("function _fetchCapitalSummary()"):
                           data.index("return _fetchCapitalSummaryPayload(10000)")]
        assert "_clearCapitalSummaryExpiryTimer()" not in fetch_start
        assert "capitalSummaryGeneration = requestGeneration" not in fetch_start
        assert "setInterval(_capitalSummary" not in data
        assert "Promise.race([request, timeout])" in data
        assert "timeout: 0" in data
        assert "signal: ctrl ? ctrl.signal : undefined" in data
        assert "window._ntForceUpdate" in data
        assert "NTData._capitalSummaryIsFresh = _capitalSummaryIsFresh" in data

        agg = app[app.index("function AggKpi"):app.index("function StrategyWalletsPanel")]
        assert "allowLegacyStoreFallback" not in agg
        for unsafe in (
            "NTStore.strategies.reduce((a,s)=>a+s.pnlUnrealised,0)",
            "NTStore.strategies.reduce((a,s)=>a+s.pnlRealisedToday,0)",
            "agg.aggPnl7d",
            "s.initEquity",
            "usedByStrat",
        ):
            assert unsafe not in agg
        for contract in (
            "_capitalSummaryIsFresh",
            "display_ready",
            "authoritative",
            "projection_as_of",
        ):
            assert contract in app
            assert contract in app_dist

    def test_task45_reuses_existing_accounting_panel_and_confirm_dialog(self):
        app_path = os.path.join(SRC_DIR, "components", "v3_app.jsx")
        ext_path = os.path.join(SRC_DIR, "components", "v3_ext.jsx")
        ext_dist_path = os.path.join(DIST_DIR, "v3_ext.js")
        data_path = os.path.join(SRC_DIR, "data", "nt_data.js")
        with open(app_path) as f:
            app = f.read()
        with open(ext_path) as f:
            ext = f.read()
        with open(ext_dist_path) as f:
            ext_dist = f.read()
        with open(data_path) as f:
            data = f.read()

        assert app.count("function ConfirmDialog") == 1
        assert "function CapitalAdjustmentModal" not in app + ext
        assert "capitalAdjustmentStore" not in data
        for contract in (
            "previewCapitalAdjustment",
            "executeCapitalAdjustment",
            "recoverCapitalReservation",
            "/capital-adjustments/preview",
            "/capital-adjustments/execute",
            "/reservations/",
        ):
            assert contract in data
        for contract in (
            'data-testid="capital-adjustment-controls"',
            'data-testid="reservation-health"',
            "Fixed opening",
            "Net contributed",
            "Trading contribution",
            "Held",
            "Committed",
            "Max deployable",
            "Prepare HOUSE capital",
            "manual external withdrawal",
            "reservation_mode",
            "Reservation health unavailable",
        ):
            assert contract in ext
            assert contract.replace('data-testid="', '').replace('"', '') in ext_dist
        for contract in ('reservationMode === "enforce"', "capitalOperationsReady"):
            assert contract in ext
            assert contract in ext_dist
        for contract in (
            "accountingResetPoolId",
            "capitalPoolId = reservationHealth && reservationHealth.pool_id",
            "capitalPanelPoolId = capitalPoolId || accountingResetPoolId",
            "strategyAccounting.pool && strategyAccounting.pool.key",
        ):
            assert contract in ext
            assert contract in ext_dist
        assert "_accountingPoolId:capitalPoolId" in ext
        assert "_accountingPoolId: capitalPoolId" in ext_dist
        assert "_capitalAdjustmentAction" in app
        assert "_reservationRecoveryAction" in app

    def test_task45_capital_operations_require_every_health_row_to_be_actionable(self):
        ext_path = os.path.join(SRC_DIR, "components", "v3_ext.jsx")
        with open(ext_path) as f:
            ext = f.read()

        assert "capitalRows.every(row =>" in ext
        assert "reservationStrategiesValid" in ext
        assert "capitalRows.length > 0" in ext
        assert "row.block_reason == null" in ext
        assert "exactMaxDeployable(row.max_deployable)" in ext

    def test_accounting_reset_requires_a_complete_sorted_fixed_capital_vector(self):
        ext_path = os.path.join(SRC_DIR, "components", "v3_ext.jsx")
        with open(ext_path) as f:
            ext = f.read()

        reset_controls = ext[
            ext.index('data-testid="accounting-reset-controls"'):
            ext.index('data-testid="capital-adjustment-controls"')
        ]
        reset_readiness = ext[
            ext.index("const resetRowsReady"):
            ext.index("const accountingResetReady")
        ]
        assert 'disabled={!accountingResetReady}' in reset_controls
        assert 'capitalPoolId === accountingResetPoolId' in ext
        assert "canonicalStrategyId(row.strategy_id)" in reset_readiness
        assert "exactMaxDeployable(row.realized_wallet)" in reset_readiness
        assert "fixed3(row.realized_wallet)" not in reset_readiness
        assert 'String(strategyAccounting.mode || "").toLowerCase() === "display"' in ext
        assert 'reservationHealth.epoch_state === "ACTIVE"' in ext
        assert 'reservationHealth.pool_eligibility === "ELIGIBLE"' in ext
        assert 'new Set(resetStrategyIds).size === capitalRows.length' in ext
        assert 'reservationHealth.epoch_id === accountingRecon.epoch_id' in ext
        assert 'testId:"accounting-reset-target-"+row.strategy_id' in reset_controls
        assert 'default:fixed3(row.realized_wallet)' in reset_controls
        assert '_accountingStrategyIds:resetStrategyIds' in reset_controls
        assert 'key:"reason"' in reset_controls
        assert '_accountingReason:' not in reset_controls

    def test_accounting_reset_preserves_reason_and_targets_through_execution(self):
        app_path = os.path.join(SRC_DIR, "components", "v3_app.jsx")
        data_path = os.path.join(SRC_DIR, "data", "nt_data.js")
        with open(app_path) as f:
            app = f.read()
        with open(data_path) as f:
            data = f.read()

        assert "function _accountingTargetsFromAction(action)" in app
        assert "_accountingTargets:prior._accountingTargets" in app
        assert "action._accountingTargets = targets" in app
        assert "action._accountingReason = reason" in app
        assert "action._accountingReason,\n        action._accountingTargets" in app
        assert "previewAccountingReset: function (poolId, reason, targets)" in data
        assert "JSON.stringify({reason: reason, targets: targets})" in data
        execute = data[
            data.index("executeAccountingReset: function"):
            data.index("previewCapitalAdjustment: function")
        ]
        assert "reason: action._accountingReason" in execute
        assert "targets: action._accountingTargets" in execute
        assert '_invalidateCapitalSummary("Accounting reset is refreshing capital authority")' in execute
        assert "_fetchCapitalSummary()" in execute
        assert execute.index("_invalidateCapitalSummary") < execute.index("apiFetch(")

        invalidate = data[
            data.index("function _invalidateCapitalSummary"):
            data.index("function _fetchCapitalSummaryPayload")
        ]
        assert "++_capitalSummaryRequestGeneration" in invalidate
        assert "_markCapitalSummaryUnavailable" in invalidate

    def test_accounting_reset_ui_fixture_proves_the_real_target_vector_contract(self):
        fixture_path = os.path.join(
            REPO_ROOT, "tests", "ui", "manager_db_fixture_server.py"
        )
        spec_path = os.path.join(
            REPO_ROOT, "tests", "ui", "accounting_reset_manager.spec.js"
        )
        with open(fixture_path) as f:
            fixture = f.read()
        with open(spec_path) as f:
            spec = f.read()

        assert "def _seed_reset_capital_authority(" in fixture
        assert 'STRATEGY_ACCOUNTING_MODE: "display"' in spec
        assert 'CAPITAL_RESERVATION_MODE: "enforce"' in spec
        assert 'getByTestId("accounting-reset-target-RESET-COMPAT")' in spec
        assert "previewRequest.postDataJSON()" in spec
        assert "resetRequest.postDataJSON()" in spec
        assert 'strategy_id: "RESET-COMPAT"' in spec
        assert 'target_realized_wallet: "125.000"' in spec
        assert 'toHaveValue("125.000")' in spec

    def test_task45_db_ui_fixture_pins_bounded_reservation_contract(self):
        fixture_path = os.path.join(REPO_ROOT, "tests", "ui", "manager_db_fixture_server.py")
        spec_path = os.path.join(REPO_ROOT, "tests", "ui", "accounting_strategy_wallets_manager.spec.js")
        with open(fixture_path) as f:
            fixture = f.read()
        with open(spec_path) as f:
            spec = f.read()

        assert '"capital_reservation_mode": settings.capital_reservation_mode' in fixture
        assert '"strategy_accounting_display_max_age_seconds"' in fixture
        assert "settings.strategy_accounting_display_max_age_seconds" in fixture
        assert 'CAPITAL_RESERVATION_MODE: "enforce"' in spec
        assert 'STRATEGY_ACCOUNTING_DISPLAY_MAX_AGE_SECONDS: "30"' in spec

    def test_legacy_diagnostics_fail_closed_independently_of_api_normalization(self):
        app_path = os.path.join(SRC_DIR, "components", "v3_app.jsx")
        with open(app_path) as f:
            app = f.read()

        assert "const coverageCountOrNull" in app
        assert 'typeof value !== "number" && typeof value !== "string"' in app
        assert "const capNum = (k) => strategyCardsAvailable" in app
        assert "const candidateReal = capReal;" in app
        assert "Closed PnL coverage unavailable" in app
        assert "Unknown closed count unavailable" in app
        assert "Rolling 7d unknown count unavailable" in app
        for unsafe in (
            "Number(coverage.closed_total) || 0",
            "Number(coverage.closed_verified) || 0",
            "Number(coverage.closed_unknown) || 0",
            "Number(coverage.pnl_7d_unknown) || 0",
        ):
            assert unsafe not in app

    def test_trade_journal_does_not_coerce_unknown_pnl_to_zero(self):
        app_path = os.path.join(SRC_DIR, "components", "v3_app.jsx")
        with open(app_path) as f:
            app = f.read()

        journal = app[app.index("function TradeJournalTable"):app.index("function ReportsTable")]
        assert "const journalPnlOrNull" in journal
        assert 'title="UNAVAILABLE"' in journal
        assert "Number(t.realized_pnl) || 0" not in journal
        assert "Number(t.unrealized_pnl) || 0" not in journal

    def test_nui_pnl_misattribution_fixture_is_explicitly_environment_gated(self):
        fixture_path = os.path.join(REPO_ROOT, "tests", "ui", "manager_db_fixture_server.py")
        with open(fixture_path) as f:
            fixture = f.read()

        assert 'os.environ.get("NUI_PNL_MISATTRIBUTION_FIXTURE") == "1"' in fixture
        assert "_insert_pnl_misattribution_scenario(admin)" in fixture
        assert '_insert_accounting_scenario(admin, "stale")' in fixture
        assert "nt_core_reconciled_portfolio_unscoped" in fixture


class TestPackageFiles:
    def test_package_json_exists(self):
        path = os.path.join(SRC_DIR, "package.json")
        assert os.path.exists(path), "package.json not found"

    def test_package_json_valid(self):
        import json
        path = os.path.join(SRC_DIR, "package.json")
        with open(path) as f:
            data = json.load(f)
        assert "scripts" in data
        assert "build" in data["scripts"]

    def test_version_file_exists(self):
        path = os.path.join(REPO_ROOT, "VERSION")
        assert os.path.exists(path), "VERSION file not found"
        with open(path) as f:
            version = f.read().strip()
        assert re.match(r"^\d+\.\d+\.\d+$", version), (
            f"VERSION file should contain semver, got: {version!r}"
        )
