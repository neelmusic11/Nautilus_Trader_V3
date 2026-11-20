from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone
import json

import pytest


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "nui/manager/routers/reports.py"
REVISION_014 = ROOT / "alembic/versions/014_extend_strategy_accounting.py"
MIGRATION = ROOT / "alembic/versions/015_fix_nui_pnl_misattribution.py"


def _legacy_projection_row(**overrides):
    row = {
        "row_kind": "STRATEGY",
        "strategy_id": "S1",
        "strategy_name": "Strategy 1",
        "allocated_capital": Decimal("100.000000000000000000"),
        "capital_deployed": Decimal("20.000000000000000000"),
        "open_reserved_entry_capital": Decimal("18.000000000000000000"),
        "open_mark_notional": Decimal("22.000000000000000000"),
        "realized_pnl": None,
        "trade_realized_pnl": Decimal("12.345678900000000000"),
        "unrealized_pnl": Decimal("4.000000000000000000"),
        "net_pnl": None,
        "pnl_7d": Decimal("2.000000000000000000"),
        "current_capital": None,
        "marked_equity": None,
        "capital_available": None,
        "closed_total_count": 2,
        "closed_verified_count": 1,
        "closed_unknown_count": 1,
        "pnl_7d_unknown_count": 0,
        "accounting_source": "live_trades_strategy_owned",
        "coverage_status": "INCOMPLETE",
        "projection_unavailable_reason": (
            "one or more strategy-owned closed trades have unknown realized PnL"
        ),
        "diagnostic_core_realized_pnl": Decimal("500.000000000000000000"),
        "diagnostic_core_unrealized_pnl": Decimal("25.000000000000000000"),
        "diagnostic_core_net_exposure": Decimal("80.000000000000000000"),
        "diagnostic_core_source": "nt_core_portfolio",
        "core_scope_status": "UNSCOPED",
        "core_consistency_status": "NOT_COMPARABLE",
        "attribution_conflict": False,
    }
    row.update(overrides)
    return row


def _complete_legacy_projection_row(**overrides):
    row = _legacy_projection_row(
        realized_pnl=Decimal("1.000000000000000000"),
        trade_realized_pnl=Decimal("1.000000000000000000"),
        net_pnl=Decimal("5.000000000000000000"),
        current_capital=Decimal("101.000000000000000000"),
        marked_equity=Decimal("105.000000000000000000"),
        capital_available=Decimal("85.000000000000000000"),
        closed_total_count=1,
        closed_verified_count=1,
        closed_unknown_count=0,
        coverage_status="COMPLETE",
        projection_unavailable_reason=None,
    )
    row.update(overrides)
    return row


def test_capital_summary_reuses_the_single_database_projection():
    src = REPORTS.read_text()
    handler = src[
        src.index("def get_capital_summary"):
        src.index('@router.get("/reports/accounting-drift")')
    ]

    assert "def _capital_summary_sql" not in src
    assert handler.count("strategy_capital_pnl_summary") == 2
    assert ",false)" in handler
    assert ",true)" in handler


def test_capital_summary_keeps_legacy_and_strategy_authority_pools_separate():
    src = REPORTS.read_text()
    handler = src[
        src.index("def get_capital_summary"):
        src.index('@router.get("/reports/accounting-drift")')
    ]

    assert "_read_capital_summary_trade_date_override(cur)" in handler
    assert "with _mgr._pg_conn.connection()" in handler
    assert "with _mgr._pg_accounting_conn.connection()" in handler
    assert "account and allocation truth never share" in handler


@pytest.mark.parametrize("reservation_mode", ["off", "observe", "enforce"])
def test_task45_reservation_mode_never_elevates_strategy_display_authority(
    reservation_mode,
):
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    payload = _build_strategy_accounting_payload(
        [{
            "row_kind": "STRATEGY",
            "strategy_id": "S3",
            "strategy_name": "S3",
            "pool_key": "binance_usdtm_futures",
            "pool_kind": "FUTURES",
            "epoch_id": "epoch-1",
            "epoch_state": "ACTIVE",
            "pool_eligibility": "ELIGIBLE",
            "coverage_status": "COMPLETE",
            "projection_display_ready": True,
            "projection_as_of": datetime.now(timezone.utc).isoformat(),
        }],
        strategy_accounting_mode="shadow",
        capital_reservation_mode=reservation_mode,
    )

    accounting = payload["strategy_accounting"]
    assert accounting["reservation_mode"] == reservation_mode
    assert accounting["mode"] == "shadow"
    assert accounting["authoritative"] is False
    assert accounting["display_ready"] is False
    assert payload["summary"]["realized_wallet"] is None


def test_task47_settlement_block_reason_precedes_attribution_and_masks_health_money():
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
    settlement_reason = "source settlement evidence pending"
    payload = _build_strategy_accounting_payload(
        [{
            "row_kind": "STRATEGY",
            "strategy_id": "S3",
            "strategy_name": "S3",
            "pool_key": "binance_usdtm_futures",
            "pool_kind": "FUTURES",
            "epoch_id": "epoch-1",
            "epoch_state": "ACTIVE",
            "pool_eligibility": "STALE",
            "coverage_status": "COMPLETE",
            "projection_display_ready": False,
            "projection_unavailable_reason": "strategy attribution coverage is incomplete",
            "projection_as_of": now.isoformat(),
            "frozen_allocated_budget": Decimal("400"),
            "realized_wallet": Decimal("400"),
        }],
        strategy_accounting_mode="display",
        reservation_health={
            "source_fresh_at": now.isoformat(),
            "block_reason": settlement_reason,
            "strategies": [{
                "strategy_id": "S3",
                "held": "12",
                "committed": "24",
                "max_deployable": None,
                "block_reason": settlement_reason,
                "reservations": [{
                    "reservation_id": "reservation-1",
                    "state": "HELD",
                    "held": "12",
                    "committed": "24",
                    "block_reason": settlement_reason,
                }],
            }],
        },
        now=now,
    )

    assert payload["strategy_accounting"]["reason"] == settlement_reason
    assert payload["strategy_accounting"]["authoritative"] is False
    assert payload["summary"]["allocated_capital"] is None
    strategy = payload["strategies"][0]
    assert strategy["frozen_allocated_budget"] is None
    assert strategy["held_capital"] is None
    assert strategy["committed_capital"] is None
    assert strategy["max_deployable"] is None
    nested = payload["strategy_accounting"]["reservation_health"]["strategies"][0]
    for field in (
        "held", "committed", "max_deployable",
    ):
        assert nested[field] is None
    assert nested["block_reason"] == settlement_reason
    nested_reservation = nested["reservations"][0]
    assert nested_reservation["reservation_id"] == "reservation-1"
    assert nested_reservation["state"] == "HELD"
    assert nested_reservation["held"] is None
    assert nested_reservation["committed"] is None
    row_reservation = strategy["reservation_health"][0]
    assert row_reservation["reservation_id"] == "reservation-1"
    assert row_reservation["state"] == "HELD"
    assert row_reservation["held"] is None
    assert row_reservation["committed"] is None


def test_capital_summary_trade_date_override_remains_strategy_owned_and_fail_closed():
    assert MIGRATION.exists()
    migration = MIGRATION.read_text()
    upgrade_sql = migration.split('_REVISION_015_FUNCTION = r"""', 1)[1].split(
        '"""\n\n\n_REVISION_014_FUNCTION', 1
    )[0]

    assert "p_trade_date_override" in upgrade_sql
    assert "AT TIME ZONE 'Asia/Dubai'" in upgrade_sql
    assert "live_trades_strategy_owned" in upgrade_sql
    assert "diagnostic_core_realized_pnl" in upgrade_sql
    assert "diagnostic_core_unrealized_pnl" in upgrade_sql
    assert "diagnostic_core_net_exposure" in upgrade_sql
    assert "COALESCE(core.realized_pnl,t.realized_pnl,0)" not in upgrade_sql
    assert "COALESCE(core.unrealized_pnl,t.unrealized_pnl,0)" not in upgrade_sql
    assert "attribution_conflict" in upgrade_sql


def test_capital_summary_exposes_usdt_only_coverage_and_unavailable_reporting_guard():
    src = REPORTS.read_text()
    handler = src[src.index("def get_capital_summary") : src.index('@router.get("/reports/accounting-drift")')]

    assert "currency: str = Query(default=\"USDT\")" in handler
    assert "_require_usdt_currency(currency)" in handler
    assert '"currency": "USDT"' in src
    assert '"conversion_applied": False' in src
    assert '"coverage"' in src
    assert '"closed_total"' in src
    assert '"closed_verified"' in src
    assert '"closed_unknown"' in src
    assert '"unavailable"' in src
    assert '"risk_capital_complete": False' in src
    assert '"reporting_only_not_risk_capital"' in src
    migration = MIGRATION.read_text()
    assert "INCOMPLETE" in migration
    assert "ATTRIBUTION_CONFLICT" in migration
    assert "pnl_7d_unknown_count" in migration


def test_legacy_projection_does_not_consume_account_truth_surfaces():
    migration = MIGRATION.read_text()
    upgrade = migration.split('_REVISION_015_FUNCTION = r"""', 1)[1].split(
        '"""\n\n\n_REVISION_014_FUNCTION', 1
    )[0]

    for forbidden in (
        "venue_account_snapshots",
        "venue_account_events",
        "read_accounting_manager_account_model",
        "account_reconciliation_runs",
    ):
        assert forbidden not in upgrade


def test_revision_014_is_left_as_the_immutable_downgrade_contract():
    source = REVISION_014.read_text()
    assert 'revision = "014_extend_strategy_accounting"' in source
    assert "COALESCE(core.realized_pnl,t.realized_pnl,0)" in source
    assert "nt_core_portfolio_pnl_live_trades_deployed" in source


def test_legacy_payload_preserves_fieldwise_unknowns_and_verified_subtotals():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    rows = [
        _legacy_projection_row(),
        _legacy_projection_row(
            strategy_id="S2",
            strategy_name="Strategy 2",
            allocated_capital=Decimal("200.000000000000000000"),
            capital_deployed=Decimal("50.000000000000000000"),
            open_reserved_entry_capital=Decimal("40.000000000000000000"),
            open_mark_notional=Decimal("55.000000000000000000"),
            realized_pnl=Decimal("3.000000000000000000"),
            trade_realized_pnl=Decimal("3.000000000000000000"),
            unrealized_pnl=Decimal("2.000000000000000000"),
            net_pnl=Decimal("5.000000000000000000"),
            pnl_7d=Decimal("3.000000000000000000"),
            current_capital=Decimal("203.000000000000000000"),
            marked_equity=Decimal("205.000000000000000000"),
            capital_available=Decimal("155.000000000000000000"),
            closed_total_count=1,
            closed_verified_count=1,
            closed_unknown_count=0,
            coverage_status="COMPLETE",
            projection_unavailable_reason=None,
            diagnostic_core_realized_pnl=None,
            diagnostic_core_unrealized_pnl=None,
            diagnostic_core_net_exposure=None,
            diagnostic_core_source=None,
            core_scope_status="MISSING",
            core_consistency_status="NOT_AVAILABLE",
        ),
    ]

    payload = _build_legacy_capital_payload(rows)
    first = payload["strategies"][0]
    summary = payload["summary"]

    assert first["realized_pnl"] is None
    assert first["known_realized_pnl"] == 12.3456789
    assert first["unrealized_pnl"] is None
    assert first["net_pnl"] is None
    assert first["current_capital"] is None
    assert first["marked_equity"] is None
    assert first["capital_available"] is None
    assert first["authority"] == "diagnostic_only"
    assert first["coverage_status"] == "INCOMPLETE"
    assert "unknown realized PnL" in first["projection_unavailable_reason"]
    assert first["consistency"] == {
        "core_realized_pnl": 500.0,
        "core_unrealized_pnl": 25.0,
        "core_net_exposure": 80.0,
        "core_source": "nt_core_portfolio",
        "core_scope_status": "UNSCOPED",
        "core_consistency_status": "NOT_COMPARABLE",
        "attribution_conflict": False,
    }

    assert summary["allocated_capital"] == 300.0
    assert summary["capital_deployed"] == 70.0
    assert summary["open_reserved_entry_capital"] == 58.0
    assert summary["open_mark_notional"] == 77.0
    assert summary["realized_pnl"] is None
    assert summary["known_realized_pnl"] == 15.3456789
    assert summary["unrealized_pnl"] is None
    assert summary["net_pnl"] is None
    assert summary["pnl_7d"] is None
    assert summary["current_capital"] is None
    assert summary["marked_equity"] is None
    assert summary["capital_available"] is None
    assert summary["status"] == "unavailable"
    assert summary["authority"] == "diagnostic_only"
    assert summary["consistency"]["attribution_conflict"] is False
    assert summary["consistency"]["attribution_conflict_count"] == 0
    assert summary["consistency"]["core_scope_status_counts"] == {
        "MISSING": 1,
        "UNSCOPED": 1,
    }
    assert summary["consistency"]["core_consistency_status_counts"] == {
        "NOT_AVAILABLE": 1,
        "NOT_COMPARABLE": 1,
    }


def test_legacy_payload_preserves_explicit_none_without_erasing_other_totals():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _legacy_projection_row(
            realized_pnl=Decimal("1.000000000000000000"),
            trade_realized_pnl=Decimal("1.000000000000000000"),
            net_pnl=Decimal("5.000000000000000000"),
            current_capital=Decimal("101.000000000000000000"),
            marked_equity=Decimal("105.000000000000000000"),
            capital_available=Decimal("85.000000000000000000"),
            open_reserved_entry_capital=None,
            closed_total_count=1,
            closed_verified_count=1,
            closed_unknown_count=0,
            coverage_status="INCOMPLETE",
            projection_unavailable_reason="reserved entry capital is unavailable",
        ),
        _legacy_projection_row(
            strategy_id="S2",
            realized_pnl=Decimal("2.000000000000000000"),
            trade_realized_pnl=Decimal("2.000000000000000000"),
            net_pnl=Decimal("6.000000000000000000"),
            current_capital=Decimal("102.000000000000000000"),
            marked_equity=Decimal("106.000000000000000000"),
            capital_available=Decimal("86.000000000000000000"),
            closed_total_count=1,
            closed_verified_count=1,
            closed_unknown_count=0,
            coverage_status="COMPLETE",
            projection_unavailable_reason=None,
        ),
    ])

    assert payload["strategies"][0]["open_reserved_entry_capital"] is None
    assert payload["summary"]["open_reserved_entry_capital"] is None
    assert payload["summary"]["capital_deployed"] == 40.0
    assert payload["summary"]["open_mark_notional"] == 44.0
    assert payload["summary"]["realized_pnl"] is None
    assert payload["summary"]["unrealized_pnl"] is None


def test_legacy_payload_nulls_rolling_pnl_and_surfaces_unknown_and_conflict_counts():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _legacy_projection_row(
            pnl_7d=Decimal("7.500000000000000000"),
            pnl_7d_unknown_count=2,
            attribution_conflict=True,
            coverage_status="ATTRIBUTION_CONFLICT",
            core_consistency_status="IMPOSSIBLE_ATTRIBUTION",
        ),
        _legacy_projection_row(
            strategy_id="S2",
            pnl_7d=Decimal("3.000000000000000000"),
            pnl_7d_unknown_count=0,
        ),
    ])

    first = payload["strategies"][0]
    summary = payload["summary"]
    assert first["pnl_7d"] is None
    assert first["coverage"]["pnl_7d_unknown"] == 2
    assert summary["pnl_7d"] is None
    assert summary["coverage"]["pnl_7d_unknown"] == 2
    assert first["consistency"]["attribution_conflict"] is True
    assert summary["consistency"]["attribution_conflict"] is True
    assert summary["consistency"]["attribution_conflict_count"] == 1


@pytest.mark.parametrize("coverage_status", [None, "", "UNKNOWN"])
def test_legacy_payload_only_accepts_exact_complete_coverage(coverage_status):
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(coverage_status=coverage_status)
    ])

    assert payload["strategies"][0]["status"] == "unavailable"
    assert payload["summary"]["status"] == "unavailable"
    assert payload["summary"]["coverage_status"] == "INCOMPLETE"
    assert "coverage" in payload["summary"]["projection_unavailable_reason"]


def test_legacy_payload_mixed_missing_and_complete_coverage_fails_closed():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    rows = [
        _complete_legacy_projection_row(strategy_id="missing", coverage_status=None),
        _complete_legacy_projection_row(strategy_id="complete"),
    ]
    payload = _build_legacy_capital_payload(rows)

    assert payload["strategies"][0]["status"] == "unavailable"
    assert payload["strategies"][1]["status"] == "ok"
    assert payload["summary"]["status"] == "unavailable"
    assert payload["summary"]["coverage_status"] == "INCOMPLETE"


def test_legacy_payload_empty_rows_fail_closed_without_inventing_money():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([])

    assert payload["strategies"] == []
    assert payload["summary"]["status"] == "unavailable"
    assert payload["summary"]["coverage_status"] == "INCOMPLETE"
    assert payload["summary"]["projection_unavailable_reason"] == (
        "strategy coverage is unavailable: no strategy rows were returned"
    )
    for field in (
        "allocated_capital", "capital_deployed", "open_reserved_entry_capital",
        "open_mark_notional", "capital_available", "realized_pnl",
        "known_realized_pnl", "unrealized_pnl", "net_pnl", "pnl_7d",
        "current_capital", "marked_equity",
    ):
        assert payload["summary"][field] is None


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("allocated_capital", "not-a-number"),
        ("capital_deployed", True),
        ("unrealized_pnl", Decimal("NaN")),
        ("pnl_7d", Decimal("Infinity")),
        ("marked_equity", float("nan")),
        ("capital_available", float("inf")),
        ("allocated_capital", Decimal("1e-5000")),
        ("allocated_capital", Decimal("-1e-5000")),
        ("allocated_capital", "1e-5000"),
        ("allocated_capital", "-1e-5000"),
        ("allocated_capital", Decimal("1e5000")),
        ("allocated_capital", Decimal("-1e5000")),
    ],
)
def test_legacy_payload_rejects_invalid_and_non_finite_money(field, invalid_value):
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(**{field: invalid_value})
    ])

    assert payload["strategies"][0][field] is None
    assert payload["strategies"][0]["status"] == "unavailable"
    assert payload["summary"][field] is None
    assert payload["summary"]["status"] == "unavailable"
    json.dumps(payload, allow_nan=False)


def test_legacy_payload_accepts_supported_finite_numeric_types():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(
            allocated_capital="100.25",
            capital_deployed=20,
            open_reserved_entry_capital=18.5,
            open_mark_notional=Decimal("22.125"),
        )
    ])

    strategy = payload["strategies"][0]
    assert strategy["allocated_capital"] == 100.25
    assert strategy["capital_deployed"] == 20.0
    assert strategy["open_reserved_entry_capital"] == 18.5
    assert strategy["open_mark_notional"] == 22.125
    assert strategy["status"] == "ok"
    json.dumps(payload, allow_nan=False)


def test_complete_zero_closed_trades_keep_unknown_subtotal_none_without_degrading():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(
            realized_pnl=Decimal("0"),
            trade_realized_pnl=None,
            net_pnl=Decimal("4"),
            pnl_7d=Decimal("0"),
            current_capital=Decimal("100"),
            marked_equity=Decimal("104"),
            capital_available=Decimal("84"),
            closed_total_count=0,
            closed_verified_count=0,
        )
    ])

    assert payload["strategies"][0]["known_realized_pnl"] is None
    assert payload["strategies"][0]["status"] == "ok"
    assert payload["summary"]["known_realized_pnl"] is None
    assert payload["summary"]["status"] == "ok"
    assert payload["summary"]["coverage_status"] == "COMPLETE"


def test_complete_without_explicit_coverage_counts_fails_closed_without_zero_fill():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    row = _complete_legacy_projection_row()
    for field in (
        "closed_total_count",
        "closed_verified_count",
        "closed_unknown_count",
        "pnl_7d_unknown_count",
    ):
        row.pop(field, None)
    payload = _build_legacy_capital_payload([row])

    strategy = payload["strategies"][0]
    summary = payload["summary"]
    assert strategy["coverage"] == {
        "closed_total": None,
        "closed_verified": None,
        "closed_unknown": None,
        "pnl_7d_unknown": None,
    }
    assert strategy["allocated_capital"] == 100.0
    assert strategy["status"] == "unavailable"
    assert summary["coverage"] == strategy["coverage"]
    assert summary["allocated_capital"] == 100.0
    assert summary["status"] == "unavailable"
    assert summary["coverage_status"] == "INCOMPLETE"
    assert "coverage counts are unavailable" in summary["projection_unavailable_reason"]


def test_complete_with_unknown_closed_pnl_count_fails_closed():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(
            closed_total_count=2,
            closed_verified_count=1,
            closed_unknown_count=1,
        )
    ])

    strategy = payload["strategies"][0]
    assert strategy["coverage"]["closed_unknown"] == 1
    assert strategy["status"] == "unavailable"
    assert "closed_unknown_count=1" in strategy["projection_unavailable_reason"]
    assert payload["summary"]["coverage_status"] == "INCOMPLETE"
    assert payload["summary"]["status"] == "unavailable"


def test_complete_with_rolling_unknown_count_nulls_pnl_and_fails_closed():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(
            pnl_7d=Decimal("9"),
            pnl_7d_unknown_count=1,
        )
    ])

    strategy = payload["strategies"][0]
    assert strategy["pnl_7d"] is None
    assert strategy["coverage"]["pnl_7d_unknown"] == 1
    assert strategy["status"] == "unavailable"
    assert "pnl_7d_unknown_count=1" in strategy["projection_unavailable_reason"]
    assert payload["summary"]["coverage_status"] == "INCOMPLETE"
    assert payload["summary"]["status"] == "unavailable"


def test_complete_with_incoherent_closed_coverage_counts_fails_closed():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(
            closed_total_count=2,
            closed_verified_count=1,
            closed_unknown_count=0,
        )
    ])

    strategy = payload["strategies"][0]
    assert strategy["status"] == "unavailable"
    assert "closed coverage counts are inconsistent" in (
        strategy["projection_unavailable_reason"]
    )
    assert payload["summary"]["coverage_status"] == "INCOMPLETE"


def test_unknown_closed_pnl_nulls_dependents_but_preserves_verified_subtotal():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    rows = [
        _complete_legacy_projection_row(
            strategy_id="unknown",
            coverage_status="INCOMPLETE",
            projection_unavailable_reason="closed PnL coverage is incomplete",
            closed_total_count=2,
            closed_verified_count=1,
            closed_unknown_count=1,
            trade_realized_pnl=Decimal("12.5"),
            realized_pnl=Decimal("99"),
            net_pnl=Decimal("103"),
            current_capital=Decimal("199"),
            marked_equity=Decimal("203"),
            capital_available=Decimal("183"),
        ),
        _complete_legacy_projection_row(
            strategy_id="complete",
            allocated_capital=Decimal("200"),
            capital_deployed=Decimal("50"),
            open_reserved_entry_capital=Decimal("40"),
            open_mark_notional=Decimal("55"),
            trade_realized_pnl=Decimal("3"),
            realized_pnl=Decimal("3"),
            unrealized_pnl=Decimal("2"),
            net_pnl=Decimal("5"),
            current_capital=Decimal("203"),
            marked_equity=Decimal("205"),
            capital_available=Decimal("155"),
        ),
    ]
    payload = _build_legacy_capital_payload(rows)

    first = payload["strategies"][0]
    summary = payload["summary"]
    assert first["realized_pnl"] is None
    assert first["known_realized_pnl"] == 12.5
    assert first["unrealized_pnl"] is None
    assert first["net_pnl"] is None
    assert first["current_capital"] is None
    assert first["marked_equity"] is None
    assert first["capital_available"] is None
    assert first["capital_deployed"] == 20.0
    assert first["open_reserved_entry_capital"] == 18.0
    assert first["open_mark_notional"] == 22.0
    assert summary["realized_pnl"] is None
    assert summary["known_realized_pnl"] == 15.5
    assert summary["unrealized_pnl"] is None
    assert summary["net_pnl"] is None
    assert summary["current_capital"] is None
    assert summary["marked_equity"] is None
    assert summary["capital_available"] is None
    assert summary["capital_deployed"] == 70.0


def test_verified_closed_count_requires_known_realized_subtotal():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(
            closed_total_count=1,
            closed_verified_count=1,
            closed_unknown_count=0,
            trade_realized_pnl=None,
        )
    ])

    strategy = payload["strategies"][0]
    assert strategy["known_realized_pnl"] is None
    assert strategy["realized_pnl"] is None
    assert strategy["net_pnl"] is None
    assert strategy["current_capital"] is None
    assert strategy["marked_equity"] is None
    assert strategy["capital_available"] is None
    assert strategy["status"] == "unavailable"
    assert "known_realized_pnl" in strategy["projection_unavailable_reason"]
    assert payload["summary"]["coverage_status"] == "INCOMPLETE"


def test_unavailability_reason_cannot_coexist_with_ok_complete_status():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    reason = "upstream marked this projection unavailable"
    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(projection_unavailable_reason=reason)
    ])

    assert payload["strategies"][0]["projection_unavailable_reason"] == reason
    assert payload["strategies"][0]["status"] == "unavailable"
    assert payload["summary"]["projection_unavailable_reason"] == reason
    assert payload["summary"]["status"] == "unavailable"
    assert payload["summary"]["coverage_status"] == "INCOMPLETE"


@pytest.mark.parametrize(
    "overrides",
    [
        {"coverage_status": "INCOMPLETE"},
        {
            "coverage_status": "COMPLETE",
            "attribution_conflict": True,
        },
        {
            "coverage_status": "COMPLETE",
            "projection_unavailable_reason": "upstream projection is unavailable",
        },
    ],
    ids=("incomplete-coverage", "attribution-conflict", "unavailable-reason"),
)
def test_unavailable_projection_masks_all_completeness_dependent_money(overrides):
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(
            realized_pnl=Decimal("11"),
            trade_realized_pnl=Decimal("7"),
            unrealized_pnl=Decimal("13"),
            net_pnl=Decimal("24"),
            current_capital=Decimal("111"),
            marked_equity=Decimal("124"),
            capital_available=Decimal("91"),
            **overrides,
        )
    ])

    strategy = payload["strategies"][0]
    summary = payload["summary"]
    assert strategy["status"] == "unavailable"
    assert summary["status"] == "unavailable"
    for field in (
        "realized_pnl",
        "unrealized_pnl",
        "net_pnl",
        "pnl_7d",
        "current_capital",
        "marked_equity",
        "capital_available",
    ):
        assert strategy[field] is None
        assert summary[field] is None
    assert strategy["known_realized_pnl"] == 7.0
    assert strategy["capital_deployed"] == 20.0
    assert summary["known_realized_pnl"] == 7.0
    assert summary["capital_deployed"] == 20.0


def test_legacy_payload_parses_diagnostic_booleans_explicitly_and_fails_closed():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(
            strategy_id="false", attribution_conflict="false"
        ),
        _complete_legacy_projection_row(
            strategy_id="true", attribution_conflict="true"
        ),
        _complete_legacy_projection_row(
            strategy_id="unknown", attribution_conflict="not-a-boolean"
        ),
    ])

    assert payload["strategies"][0]["consistency"]["attribution_conflict"] is False
    assert payload["strategies"][0]["status"] == "ok"
    assert payload["strategies"][1]["consistency"]["attribution_conflict"] is True
    assert payload["strategies"][1]["status"] == "unavailable"
    assert payload["strategies"][2]["consistency"]["attribution_conflict"] is None
    assert payload["strategies"][2]["status"] == "unavailable"
    assert payload["summary"]["consistency"]["attribution_conflict"] is True
    assert payload["summary"]["consistency"]["attribution_conflict_count"] == 1
    assert payload["summary"]["coverage_status"] == "ATTRIBUTION_CONFLICT"


def test_explicit_zero_closed_unknown_count_does_not_use_legacy_alias():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(
            closed_unknown_count=0,
            unknown_pnl_rows=7,
        )
    ])

    assert payload["strategies"][0]["coverage"]["closed_unknown"] == 0
    assert payload["summary"]["coverage"]["closed_unknown"] == 0


def test_summary_unavailable_reasons_are_deterministic_and_conflicts_first():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    rows = [
        _complete_legacy_projection_row(
            strategy_id="beta",
            coverage_status="INCOMPLETE",
            projection_unavailable_reason="beta incomplete reason",
        ),
        _complete_legacy_projection_row(
            strategy_id="conflict",
            coverage_status="ATTRIBUTION_CONFLICT",
            projection_unavailable_reason="core attribution conflict reason",
            attribution_conflict=True,
        ),
        _complete_legacy_projection_row(
            strategy_id="alpha",
            coverage_status="INCOMPLETE",
            projection_unavailable_reason="alpha incomplete reason",
        ),
        _complete_legacy_projection_row(
            strategy_id="duplicate",
            coverage_status="INCOMPLETE",
            projection_unavailable_reason="beta incomplete reason",
        ),
    ]

    forward = _build_legacy_capital_payload(rows)["summary"]
    reversed_summary = _build_legacy_capital_payload(list(reversed(rows)))["summary"]

    assert forward == reversed_summary
    assert forward["coverage_status"] == "ATTRIBUTION_CONFLICT"
    assert forward["projection_unavailable_reason"] == (
        "core attribution conflict reason; alpha incomplete reason; "
        "beta incomplete reason"
    )


def test_aggregate_numeric_range_failure_names_fields_deterministically():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    rows = [
        _complete_legacy_projection_row(
            strategy_id="first",
            allocated_capital=Decimal("1e308"),
            capital_deployed=Decimal("1e308"),
        ),
        _complete_legacy_projection_row(
            strategy_id="second",
            allocated_capital=Decimal("1e308"),
            capital_deployed=Decimal("1e308"),
        ),
    ]

    forward = _build_legacy_capital_payload(rows)["summary"]
    reversed_summary = _build_legacy_capital_payload(list(reversed(rows)))["summary"]

    assert forward == reversed_summary
    assert forward["allocated_capital"] is None
    assert forward["capital_deployed"] is None
    assert forward["status"] == "unavailable"
    assert forward["coverage_status"] == "INCOMPLETE"
    assert forward["projection_unavailable_reason"] == (
        "strategy aggregate exceeds JSON numeric range: "
        "allocated_capital, capital_deployed"
    )


def test_aggregate_failure_reason_appends_after_existing_conflict_reason():
    from nui.manager.routers.reports import _build_legacy_capital_payload

    payload = _build_legacy_capital_payload([
        _complete_legacy_projection_row(
            strategy_id="conflict",
            allocated_capital=Decimal("1e308"),
            coverage_status="ATTRIBUTION_CONFLICT",
            projection_unavailable_reason="core attribution conflict reason",
            attribution_conflict=True,
        ),
        _complete_legacy_projection_row(
            strategy_id="other",
            allocated_capital=Decimal("1e308"),
        ),
    ])

    assert payload["summary"]["projection_unavailable_reason"] == (
        "core attribution conflict reason; "
        "strategy aggregate exceeds JSON numeric range: allocated_capital"
    )
    assert payload["summary"]["coverage_status"] == "ATTRIBUTION_CONFLICT"


def test_unknown_pnl_candidate_report_is_read_only_and_period_scoped():
    src = REPORTS.read_text()
    block = src[
        src.index("def get_unknown_pnl_candidates")
        : src.index('@router.get("/reports/portfolio-realized-pnl")')
    ]

    assert '@router.get("/reports/pnl-unknown-candidates")' in src
    assert "period: str = Query(default=\"all\")" in block
    assert "_UNKNOWN_PNL_PERIODS" in block
    assert "currency: str = Query(default=\"USDT\")" in block
    assert "_require_usdt_currency(currency)" in block
    assert 'f"({_DERIVED_PNL_SQL}) IS NULL"' in block
    assert "status IN ('closed','reconciled_closed')" in block
    for mutating in ("INSERT ", "UPDATE ", "DELETE ", "REPAIR", "FIX"):
        assert mutating not in block
