"""Phase-3 strategy-wallet projection/API/Telegram contracts."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import importlib
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
REVISION_014 = ROOT / "alembic/versions/014_extend_strategy_accounting.py"
MIGRATION = ROOT / "alembic/versions/015_fix_nui_pnl_misattribution.py"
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
        "coverage_status": "COMPLETE",
        "projection_display_ready": True,
        "projection_unavailable_reason": None,
        "projection_as_of": datetime.now(timezone.utc).isoformat(),
        "report_currency": "USDT",
    }
    row.update(overrides)
    return row


def test_payload_keeps_account_truth_separate_and_money_decimal_exact():
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    payload = _build_strategy_accounting_payload(
        [_projection_row()],
        strategy_accounting_mode="display",
        capital_reservation_mode="observe",
    )

    assert payload["strategy_accounting"] == {
        "mode": "display",
        "reservation_mode": "observe",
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
        "coverage_status": "COMPLETE",
        "unattributed_balance": "0.000000000000000000",
        "rounding_balance": "0.000400000000000000",
        "projection_as_of": payload["strategy_accounting"]["projection_as_of"],
        "display_max_age_seconds": 30,
        "reservation_health": None,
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


def test_missing_or_stale_projection_timestamp_fails_closed() -> None:
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    now = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)
    for projection_as_of, expected_reason in (
        (None, "strategy accounting projection timestamp is unavailable"),
        (
            (now - timedelta(seconds=31)).isoformat(),
            "strategy accounting projection is stale",
        ),
    ):
        payload = _build_strategy_accounting_payload(
            [_projection_row(projection_as_of=projection_as_of)],
            strategy_accounting_mode="display",
            display_max_age_seconds=30,
            now=now,
        )
        authority = payload["strategy_accounting"]
        assert authority["authoritative"] is False
        assert authority["display_ready"] is False
        assert authority["reason"] == expected_reason
        assert payload["summary"]["realized_wallet"] is None


def test_fresh_projection_carries_bounded_reservation_health_without_float() -> None:
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    now = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)
    health = {
        "source_fresh_at": now.isoformat(),
        "strategies": [{
            "strategy_id": "S3", "opening_allocation": "600.000",
            "net_transfers": "10.000", "net_contributed_capital": "610.000",
            "trading_contribution": "-11.970", "realized_wallet": "598.030",
            "downside_unrealized_pnl": "-2.000", "held": "3.000",
            "committed": "4.000", "max_deployable": "500.000",
            "block_reason": None, "reservations": [],
        }],
    }
    payload = _build_strategy_accounting_payload(
        [_projection_row(projection_as_of=now.isoformat())],
        strategy_accounting_mode="display",
        display_max_age_seconds=30,
        reservation_health=health,
        now=now,
    )
    row = payload["strategies"][0]
    assert payload["strategy_accounting"]["reservation_health"] == health
    assert row["held_capital"] == "3.000"
    assert row["committed_capital"] == "4.000"
    assert row["max_deployable"] == "500.000"


def _task47_reservation_health(*, reason: str | None, now: datetime) -> dict:
    return {
        "source_fresh_at": now.isoformat(),
        "block_reason": reason,
        "strategies": [{
            "strategy_id": "S3", "opening_allocation": "600.000",
            "net_transfers": "10.000", "net_contributed_capital": "610.000",
            "trading_contribution": "-11.970", "realized_wallet": "598.030",
            "downside_unrealized_pnl": "-2.000", "held": "3.000",
            "committed": "4.000", "max_deployable": "500.000",
            "block_reason": reason, "reservations": [{
                "reservation_id": "reservation-1",
                "state": "HELD",
                "held": "3.000",
                "committed": "4.000",
                "block_reason": reason,
            }],
        }],
    }


@pytest.mark.parametrize(
    "settlement_reason",
    [
        "source settlement evidence pending",
        "source settlement deadline expired",
        "signed margin evidence contradicts wallet state",
    ],
)
def test_task47_settlement_state_masks_authoritative_money_with_exact_precedence(
    settlement_reason: str,
) -> None:
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
    source_health = _task47_reservation_health(
        reason=settlement_reason,
        now=now,
    )
    payload = _build_strategy_accounting_payload(
        [_projection_row(
            projection_as_of=now.isoformat(),
            projection_display_ready=False,
            projection_unavailable_reason="strategy attribution coverage is incomplete",
        )],
        strategy_accounting_mode="display",
        display_max_age_seconds=30,
        reservation_health=source_health,
        now=now,
    )

    accounting = payload["strategy_accounting"]
    assert accounting["status"] == "unavailable"
    assert accounting["authoritative"] is False
    assert accounting["display_ready"] is False
    assert accounting["reason"] == settlement_reason
    assert accounting["unattributed_balance"] is None
    assert accounting["rounding_balance"] is None
    assert payload["summary"]["allocated_capital"] is None
    assert payload["summary"]["realized_wallet"] is None
    nested_health = accounting["reservation_health"]["strategies"][0]
    for field in (
        "opening_allocation", "net_transfers", "net_contributed_capital",
        "trading_contribution", "realized_wallet", "downside_unrealized_pnl",
        "held", "committed", "max_deployable",
    ):
        assert nested_health[field] is None, field
    assert nested_health["block_reason"] == settlement_reason
    nested_reservation = nested_health["reservations"][0]
    assert nested_reservation["reservation_id"] == "reservation-1"
    assert nested_reservation["state"] == "HELD"
    assert nested_reservation["block_reason"] == settlement_reason
    assert nested_reservation["held"] is None
    assert nested_reservation["committed"] is None
    strategy = payload["strategies"][0]
    for field in (
        "opening_allocation", "frozen_allocated_budget", "realized_wallet",
        "net_transfers", "net_contributed_capital", "trading_contribution",
        "downside_unrealized_pnl", "held_capital", "committed_capital",
        "max_deployable",
    ):
        assert strategy[field] is None, field
    row_reservation = strategy["reservation_health"][0]
    assert row_reservation["reservation_id"] == "reservation-1"
    assert row_reservation["state"] == "HELD"
    assert row_reservation["block_reason"] == settlement_reason
    assert row_reservation["held"] is None
    assert row_reservation["committed"] is None
    assert source_health["strategies"][0]["realized_wallet"] == "598.030"
    assert source_health["strategies"][0]["reservations"][0]["held"] == "3.000"
    assert source_health["strategies"][0]["reservations"][0]["committed"] == "4.000"


def test_task47_cold_start_healthy_settlement_preserves_authoritative_money() -> None:
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
    payload = _build_strategy_accounting_payload(
        [_projection_row(projection_as_of=now.isoformat())],
        strategy_accounting_mode="display",
        display_max_age_seconds=30,
        reservation_health=_task47_reservation_health(reason=None, now=now),
        now=now,
    )

    assert payload["strategy_accounting"]["status"] == "available"
    assert payload["strategy_accounting"]["authoritative"] is True
    assert payload["summary"]["realized_wallet"] == "598.030000000000000000"
    assert payload["strategies"][0]["held_capital"] == "3.000"


def test_task47_healthy_settlement_keeps_attribution_incomplete_reason() -> None:
    from nui.manager.routers.reports import _build_strategy_accounting_payload

    now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
    reason = "strategy attribution coverage is incomplete"
    payload = _build_strategy_accounting_payload(
        [_projection_row(
            projection_as_of=now.isoformat(),
            projection_display_ready=False,
            projection_unavailable_reason=reason,
        )],
        strategy_accounting_mode="display",
        display_max_age_seconds=30,
        reservation_health=_task47_reservation_health(reason=None, now=now),
        now=now,
    )

    accounting = payload["strategy_accounting"]
    assert accounting["status"] == "unavailable"
    assert accounting["authoritative"] is False
    assert accounting["reason"] == reason
    assert payload["summary"]["realized_wallet"] is None
    assert payload["strategies"][0]["held_capital"] is None


def test_capital_summary_reads_projection_clock_and_health_through_named_capabilities() -> None:
    source = REPORTS.read_text(encoding="utf-8")
    handler = source[source.index("def get_capital_summary("):]
    assert "read_accounting_manager_health()" in handler
    assert "read_capital_reservation_health(%s::uuid)" in handler
    assert 'getattr(settings, "capital_reservation_mode", "off")' in handler


def test_telegram_query_and_formatter_expose_bounded_reservation_health() -> None:
    queries = TELEGRAM_QUERIES.read_text(encoding="utf-8")
    handler = TELEGRAM_HANDLER.read_text(encoding="utf-8")
    statement_query = queries[queries.index("def get_pnl_statement("):]
    assert "read_accounting_manager_health()" in statement_query
    assert "read_capital_reservation_health" in statement_query
    assert '"reservation_health"' in statement_query
    formatter = handler[handler.index("def _build_pnl_statement_message("):]
    for marker in (
        "Opening", "Net contributed", "Trading contribution",
        "Held", "Committed", "Max deployable", "Recovery blocked",
    ):
        assert marker in formatter
    assert "strategy_accounting_display_max_age_seconds" in handler
    assert "SELECT * FROM public.accounting_pools" not in handler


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


def test_revision_015_replaces_projection_in_place_and_preserves_grants():
    assert MIGRATION.exists()
    source = MIGRATION.read_text(encoding="utf-8")
    compact = re.sub(r"\s+", " ", source.lower())

    assert 'revision = "015_fix_nui_pnl_misattribution"' in source
    assert 'down_revision = "014_extend_strategy_accounting"' in source
    assert "drop function if exists " in compact
    assert "public.strategy_capital_pnl_summary(text,date,text,boolean)" in compact
    assert "create function public.strategy_capital_pnl_summary(" in compact
    assert "p_pool_key text default null" in compact
    assert "p_strategy_accounting boolean default false" in compact
    for appended in (
        "pnl_7d_unknown_count", "diagnostic_core_realized_pnl",
        "diagnostic_core_unrealized_pnl", "diagnostic_core_net_exposure",
        "diagnostic_core_source", "core_scope_status",
        "core_consistency_status", "attribution_conflict",
    ):
        assert appended in compact
    assert "grant execute on function public.strategy_capital_pnl_summary" in compact
    assert "to accounting_manager" in compact
    assert "rolname = 'relay_rw'" in compact
    assert "to relay_rw" in compact
    assert "postgres/init/55_strategy_capital_pnl_summary.sql" not in source


def test_revision_015_legacy_off_mode_uses_only_strategy_owned_economics():
    source = MIGRATION.read_text(encoding="utf-8")
    upgrade = source.split('_REVISION_015_FUNCTION = r"""', 1)[1].split(
        '"""\n\n\n_REVISION_014_FUNCTION', 1
    )[0]
    compact = re.sub(r"\s+", " ", upgrade.lower())

    assert "live_trades_strategy_owned" in compact
    assert "coalesce(core.realized_pnl,t.realized_pnl,0)" not in compact
    assert "coalesce(core.unrealized_pnl,t.unrealized_pnl,0)" not in compact
    assert "closed_unknown_count" in compact
    assert "open_unpriced_count" in compact
    assert "pnl_7d_unknown_count" in compact
    assert (
        "p_trade_date_override is null or (coalesce(lt.exit_ts,lt.created_ts,lt.entry_ts) "
        "at time zone 'asia/dubai')::date=p_trade_date_override"
    ) in compact


def test_revision_015_embeds_revision_014_downgrade_without_mutating_predecessor():
    source = MIGRATION.read_text(encoding="utf-8")
    predecessor = REVISION_014.read_text(encoding="utf-8")
    compact = re.sub(r"\s+", " ", source.lower())

    assert "def downgrade()" in source
    assert "nt_core_portfolio_pnl_live_trades_deployed" in compact
    assert "coalesce(core.realized_pnl,t.realized_pnl,0)" in compact
    assert 'revision = "014_extend_strategy_accounting"' in predecessor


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


def test_strategy_profit_all_authoritative_wallet_replaces_only_all_profit(monkeypatch):
    from nui.manager.routers import strategies

    legacy = {
        "all": {"profit_abs": 7.5, "trade_count": 4},
        "long": {"profit_abs": 5.0},
        "short": {"profit_abs": 2.5},
    }
    monkeypatch.setattr(
        strategies,
        "_read_strategy_wallet_for_profit",
        lambda _sid: {
            "loss_contribution": "-12.000000000000000000",
            "accounting_source": "strategy_capital_pnl_summary:epoch_journal",
            "authority": "strategy_allocation_truth",
        },
    )

    result = strategies._with_strategy_wallet_profit_all("S3", legacy)

    assert result["all"]["profit_abs"] == "-12.000000000000000000"
    assert result["all"]["trade_count"] == 4
    assert result["long"] == legacy["long"]
    assert result["short"] == legacy["short"]
    assert result["strategy_wallet"]["authority"] == "strategy_allocation_truth"


def test_strategy_profit_all_shadow_does_not_replace_legacy(monkeypatch):
    from nui.manager.routers import strategies

    legacy = {"all": {"profit_abs": 7.5}}
    monkeypatch.setattr(
        strategies,
        "_read_strategy_wallet_for_profit",
        lambda _sid: {
            "loss_contribution": "-12.000000000000000000",
            "authority": "shadow_only",
        },
    )

    result = strategies._with_strategy_wallet_profit_all("S3", legacy)

    assert result["all"]["profit_abs"] == 7.5
    assert result["strategy_wallet"]["authority"] == "shadow_only"


def test_strategy_profit_nonoff_missing_accounting_pool_is_explicit(monkeypatch):
    from nui.manager import manager
    from nui.manager.routers import strategies
    from nui.sdk import settings

    monkeypatch.setattr(
        settings,
        "get_settings",
        lambda: SimpleNamespace(strategy_accounting_mode="display"),
    )
    monkeypatch.setattr(manager, "_pg_accounting_conn", None)

    wallet = strategies._read_strategy_wallet_for_profit("S3")

    assert wallet["status"] == "unavailable"
    assert wallet["availability_status"] == "unavailable"
    assert wallet["authority"] == "shadow_only"


def test_strategy_profit_queries_futures_and_spot_before_selecting_wallet(monkeypatch):
    from nui.manager import manager
    from nui.manager.routers import strategies
    from nui.sdk import settings

    calls = []

    class _Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _sql, params):
            calls.append(params[2])

        def fetchall(self):
            pool_key = calls[-1]
            if pool_key == "binance_spot":
                return [_projection_row(
                    strategy_id="S11", pool_key="binance_spot", pool_kind="SPOT"
                )]
            return []

    class _Connection:
        def cursor(self, **_kwargs):
            return _Cursor()

    class _ConnectionContext:
        def __enter__(self):
            return _Connection()

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(
        settings,
        "get_settings",
        lambda: SimpleNamespace(strategy_accounting_mode="shadow"),
    )
    monkeypatch.setattr(
        manager, "_pg_accounting_conn",
        SimpleNamespace(connection=lambda: _ConnectionContext()),
    )

    wallet = strategies._read_strategy_wallet_for_profit("S11")

    assert calls == ["binance_usdtm_futures", "binance_spot"]
    assert wallet["strategy_id"] == "S11"
    assert wallet["pool_key"] == "binance_spot"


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
    assert "pool binance_spot" in bot_handler._build_pnl_statement_message(
        {
            "binance_spot:S11": {
                "strategy_id": "S11",
                "realized_pnl": "1.000000000000000000",
                "coverage_status": "UNREALIZED_AND_DEPLOYED_UNAVAILABLE",
                "pool_key": "binance_spot",
                "loss_contribution_rank": 1,
                "strategy_accounting_status": "shadow",
            }
        },
        n_days=1,
        resolve_name=lambda sid: sid,
    )


def test_telegram_wallet_query_retains_same_strategy_in_both_pools(monkeypatch):
    relay_dir = str(ROOT / "ops/telegram-relay")
    if relay_dir not in sys.path:
        sys.path.insert(0, relay_dir)
    queries = importlib.import_module("queries")

    class _Context:
        def __init__(self, value):
            self.value = value

        def __enter__(self):
            return self.value

        def __exit__(self, *_args):
            return False

    class _Cursor:
        pool_key = None
        statement = ""

        def execute(self, sql, params=None):
            self.statement = sql
            if "strategy_capital_pnl_summary" in sql:
                self.pool_key = params[2]

        def fetchall(self):
            if "read_accounting_manager_health" in self.statement:
                return []
            return [
                {
                    "row_kind": "POOL_STATUS",
                    "pool_key": self.pool_key,
                    "coverage_status": "UNREALIZED_AND_DEPLOYED_UNAVAILABLE",
                    "projection_display_ready": True,
                    "projection_unavailable_reason": "coverage unavailable",
                },
                _projection_row(
                    pool_key=self.pool_key,
                    pool_kind=("SPOT" if self.pool_key == "binance_spot" else "FUTURES"),
                    coverage_status="UNREALIZED_AND_DEPLOYED_UNAVAILABLE",
                    projection_display_ready=False,
                ),
            ]

    cursor = _Cursor()
    monkeypatch.setenv("STRATEGY_ACCOUNTING_MODE", "display")
    monkeypatch.setattr(queries, "_pg", lambda: _Context(object()))
    monkeypatch.setattr(queries, "_dict_cursor", lambda _conn: _Context(cursor))

    statement = queries.get_pnl_statement(1)

    assert set(statement) == {
        "binance_usdtm_futures:S3",
        "binance_spot:S3",
    }
    assert {row["pool_key"] for row in statement.values()} == {
        "binance_usdtm_futures",
        "binance_spot",
    }
    assert {row["strategy_accounting_status"] for row in statement.values()} == {
        "unavailable"
    }
    assert not any(
        row["strategy_accounting_authoritative"] for row in statement.values()
    )

    selected = queries.get_strategy_pnl_statement_row(statement, "S3")
    assert selected["strategy_accounting_status"] == "unavailable"
    assert selected["strategy_accounting_ambiguous"] is True
    assert selected["accounting_pool_keys"] == [
        "binance_spot",
        "binance_usdtm_futures",
    ]
    assert "realized_pnl" not in selected
    bot_handler = importlib.import_module("bot_handler")
    bot_selected = bot_handler._pnl_statement_row(statement, "S3")
    assert bot_handler._pnl_statement_is_unavailable(bot_selected) is True
    assert "realized_pnl_usdt" not in bot_selected


def test_daily_summary_marks_cross_pool_strategy_unavailable(monkeypatch):
    relay_dir = str(ROOT / "ops/telegram-relay")
    if relay_dir not in sys.path:
        sys.path.insert(0, relay_dir)
    queries = importlib.import_module("queries")
    daily_summary = importlib.import_module("daily_summary")

    statement = {
        "binance_usdtm_futures:S3": {
            "strategy_id": "S3", "pool_key": "binance_usdtm_futures",
            "realized_pnl": "1.000000000000000000",
        },
        "binance_spot:S3": {
            "strategy_id": "S3", "pool_key": "binance_spot",
            "realized_pnl": "2.000000000000000000",
        },
    }
    monkeypatch.setattr(
        queries, "get_all_strategies",
        lambda: [{"id": "S3", "display_name": "Strategy 3", "mode": "live"}],
    )
    monkeypatch.setattr(queries, "get_open_positions", lambda: [])
    monkeypatch.setattr(queries, "get_pnl_statement", lambda _days: statement)
    monkeypatch.setattr(queries, "get_pnl_today", lambda: {})
    monkeypatch.setattr(queries, "get_unrealized_pnl_open", lambda: {})
    monkeypatch.setattr(queries, "get_nui_equity", lambda: {})
    monkeypatch.setattr(queries, "get_nui_equity_with_peak", lambda: {})
    monkeypatch.setattr(
        queries, "get_data_freshness",
        lambda: {
            "candles_age_h": 0, "funding_age_h": 0,
            "candles_ok": True, "funding_ok": True,
        },
    )

    message = daily_summary._build_daily_summary(
        SimpleNamespace(_kill_switch_state=None)
    )

    assert "PnL: unavailable — multiple accounting pools" in message
    strategy_block = message.split("<b>Strategy 3</b>", 1)[1].split("\n<b>Portfolio</b>", 1)[0]
    assert "Realized: $+0.00" not in strategy_block


def test_telegram_money_statement_never_converts_authoritative_money_to_float():
    source = TELEGRAM_HANDLER.read_text(encoding="utf-8")
    block = source[
        source.index("def _build_pnl_statement_message("):
        source.index("def _pnl_statement_row(")
    ]

    assert 'float(row.get("realized_pnl"' not in block
    assert "total_realized = Decimal(\"0\")" in block
