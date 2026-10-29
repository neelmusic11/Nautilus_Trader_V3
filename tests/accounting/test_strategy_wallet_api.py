"""Phase-3 strategy-wallet projection/API/Telegram contracts."""
from __future__ import annotations

from decimal import Decimal
import importlib
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/014_extend_strategy_accounting.py"
REPORTS = ROOT / "nui/manager/routers/reports.py"
STRATEGIES = ROOT / "nui/manager/routers/strategies.py"
TELEGRAM_QUERIES = ROOT / "ops/telegram-relay/queries.py"
TELEGRAM_HANDLER = ROOT / "ops/telegram-relay/bot_handler.py"


def _projection_row(**overrides):
    row = {
        "row_kind": "STRATEGY",
        "strategy_id": "S3",
        "strategy_name": "Strategy 3",
        "pool_key": "binance_usdtm_futures",
        "pool_kind": "FUTURES",
        "epoch_id": "epoch-1",
        "epoch_state": "ACTIVE",
        "pool_eligibility": "ELIGIBLE",
        "allocation_version": 7,
        "allocation_config_hash": "sha256:allocation",
        "allocation_state": "ACTIVE",
        "allocation_pct": Decimal("60.000000"),
        "opening_allocation": Decimal("600.000000000000000000"),
        "capital_transfers": Decimal("10.000000000000000000"),
        "frozen_allocated_budget": Decimal("610.000000000000000000"),
        "trade_realized_pnl": Decimal("-12.345000000000000000"),
        "fee_pnl": Decimal("-0.125000000000000000"),
        "funding_pnl": Decimal("0.500000000000000000"),
        "correction_pnl": Decimal("0.000000000000000000"),
        "realized_wallet": Decimal("598.030000000000000000"),
        "unrealized_pnl": None,
        "marked_equity": None,
        "capital_deployed": None,
        "capital_available": None,
        "unattributed_balance": Decimal("0E-18"),
        "rounding_balance": Decimal("0.000400000000000000"),
        "loss_contribution": Decimal("-11.970000000000000000"),
        "loss_contribution_rank": 1,
        "coverage_status": "UNREALIZED_AND_DEPLOYED_UNAVAILABLE",
        "projection_display_ready": True,
        "projection_unavailable_reason": None,
        "report_currency": "USDT",
    }
    row.update(overrides)
    return row


def test_payload_keeps_account_truth_separate_and_money_decimal_exact():
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    payload = _build_strategy_accounting_payload(
        [_projection_row()], strategy_accounting_mode="display"
    )

    assert payload["strategy_accounting"] == {
        "mode": "display",
        "status": "available",
        "reason": None,
        "display_ready": True,
        "authoritative": True,
        "pool": {
            "key": "binance_usdtm_futures",
            "kind": "FUTURES",
            "eligibility_state": "ELIGIBLE",
        },
        "epoch": {"id": "epoch-1", "state": "ACTIVE"},
        "coverage_status": "UNREALIZED_AND_DEPLOYED_UNAVAILABLE",
        "unattributed_balance": "0.000000000000000000",
        "rounding_balance": "0.000400000000000000",
    }
    strategy = payload["strategies"][0]
    assert strategy["opening_allocation"] == "600.000000000000000000"
    assert strategy["trade_realized_pnl"] == "-12.345000000000000000"
    assert strategy["loss_contribution_rank"] == 1
    assert strategy["unrealized_pnl"] is None
    assert strategy["capital_deployed"] is None
    assert strategy["marked_equity"] is None
    assert strategy["capital_available"] is None
    assert payload["summary"]["realized_wallet"] == "598.030000000000000000"
    assert "account_headline" not in payload


def test_shadow_never_claims_display_authority_even_with_ready_projection():
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    payload = _build_strategy_accounting_payload(
        [_projection_row()], strategy_accounting_mode="shadow"
    )

    assert payload["strategy_accounting"]["status"] == "shadow"
    assert payload["strategy_accounting"]["display_ready"] is False
    assert payload["strategy_accounting"]["authoritative"] is False
    assert payload["strategies"][0]["authority"] == "shadow_only"


def test_off_mode_is_explicit_and_never_exposes_strategy_wallets():
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    payload = _build_strategy_accounting_payload(
        [_projection_row()], strategy_accounting_mode="off"
    )

    assert payload["strategy_accounting"]["status"] == "off"
    assert payload["strategy_accounting"]["display_ready"] is False
    assert payload["strategy_accounting"]["authoritative"] is False


def test_display_is_unavailable_when_allocations_or_epoch_prerequisites_fail():
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    payload = _build_strategy_accounting_payload(
        [
            _projection_row(
                allocation_state="SHADOW",
                allocation_pct=None,
                projection_display_ready=False,
                projection_unavailable_reason="operator-approved allocations are missing",
            )
        ],
        strategy_accounting_mode="display",
    )

    assert payload["strategy_accounting"]["status"] == "unavailable"
    assert payload["strategy_accounting"]["reason"] == (
        "operator-approved allocations are missing"
    )
    assert payload["strategy_accounting"]["authoritative"] is False
    assert payload["strategies"][0]["availability_status"] == "unavailable"


def test_revision_014_replaces_projection_in_place_and_grants_only_read_surfaces():
    source = MIGRATION.read_text(encoding="utf-8")
    compact = re.sub(r"\s+", " ", source.lower())

    assert "drop function if exists public.strategy_capital_pnl_summary" in compact
    assert "create function public.strategy_capital_pnl_summary(" in compact
    assert "p_pool_key text default null" in compact
    assert "p_strategy_accounting boolean default false" in compact
    assert "dense_rank() over" in compact
    assert "loss_contribution_rank" in compact
    assert "house/unattributed" in compact
    assert "house/rounding" in compact
    assert "unrealized_and_deployed_unavailable" in compact
    assert "grant execute on function public.strategy_capital_pnl_summary" in compact
    assert "to accounting_manager" in compact
    assert "rolname = 'relay_rw'" in compact
    assert "to relay_rw" in compact
    assert "postgres/init/55_strategy_capital_pnl_summary.sql" not in source


def test_revision_014_preserves_legacy_off_mode_projection_formulas():
    compact = re.sub(r"\s+", " ", MIGRATION.read_text(encoding="utf-8").lower())

    assert "coalesce(t.realized_pnl,0) as realized_pnl" in compact
    assert (
        "legacy.allocated_capital+coalesce(legacy.realized_pnl,0)- "
        "legacy.capital_deployed"
    ) in compact
    assert (
        "p_trade_date_override is null or (coalesce(lt.exit_ts,lt.created_ts,lt.entry_ts) "
        "at time zone 'asia/dubai')::date=p_trade_date_override"
    ) in compact


def test_existing_manager_and_telegram_surfaces_delegate_to_same_projection():
    reports = REPORTS.read_text(encoding="utf-8")
    strategies = STRATEGIES.read_text(encoding="utf-8")
    telegram = TELEGRAM_QUERIES.read_text(encoding="utf-8")

    assert "def _capital_summary_sql" not in reports
    assert "strategy_capital_pnl_summary" in reports
    assert 'pool: str | None = Query(default=None' in reports
    assert "_read_strategy_wallet_for_profit" in strategies
    assert "strategy_capital_pnl_summary" in telegram
    assert "STRATEGY_ACCOUNTING_MODE" in telegram


def test_strategy_profit_shadow_attaches_diagnostics_without_replacing_legacy(monkeypatch):
    from nui.manager.routers import strategies

    legacy = {"total_profit_abs": 7.5, "realized_pnl": 6.5}
    monkeypatch.setattr(
        strategies,
        "_read_strategy_wallet_for_profit",
        lambda _sid: {
            "loss_contribution": "-12.000000000000000000",
            "realized_wallet": "588.000000000000000000",
            "authority": "shadow_only",
        },
    )

    result = strategies._with_strategy_wallet_profit("S3", legacy)

    assert result["total_profit_abs"] == 7.5
    assert result["realized_pnl"] == 6.5
    assert result["strategy_wallet"]["authority"] == "shadow_only"


def test_telegram_wallet_statement_renders_unproven_upnl_as_unknown():
    relay_dir = str(ROOT / "ops/telegram-relay")
    if relay_dir not in sys.path:
        sys.path.insert(0, relay_dir)
    bot_handler = importlib.import_module("bot_handler")

    message = bot_handler._build_pnl_statement_message(
        {
            "S3": {
                "realized_pnl": "-11.970000000000000000",
                "open_unrealized_pnl": None,
                "known_net_pnl": None,
                "coverage_status": "UNREALIZED_AND_DEPLOYED_UNAVAILABLE",
                "loss_contribution_rank": 1,
                "strategy_accounting_status": "shadow",
            }
        },
        n_days=1,
        resolve_name=lambda sid: sid,
    )

    assert "uPnL:unknown" in message
    assert "Net:unknown" in message
    assert "loss rank #1" in message
    assert "SHADOW DIAGNOSTIC" in message


def test_telegram_money_statement_never_converts_authoritative_money_to_float():
    source = TELEGRAM_HANDLER.read_text(encoding="utf-8")
    block = source[
        source.index("def _build_pnl_statement_message("):
        source.index("def _pnl_statement_row(")
    ]

    assert 'float(row.get("realized_pnl"' not in block
    assert "total_realized = Decimal(\"0\")" in block
