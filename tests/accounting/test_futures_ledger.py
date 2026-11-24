from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from nui.sdk.accounting_types import FuturesIncomeEvent


ROOT = Path(__file__).resolve().parents[2]
COORDINATOR = ROOT / "ops" / "accounting-coordinator"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, COORDINATOR / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ledger = _load("ledger")
reconciliation = _load("reconciliation")
repository = _load("repository")


def _income(kind, amount, identity="event-1"):
    return FuturesIncomeEvent(
        source="binance_fapi_v1_income", account_namespace="acct",
        income_type=kind, asset="USDT", symbol="BTCUSDT",
        venue_transaction_id=identity, venue_identity=identity,
        event_time_ms=1_000, fetched_at_ms=2_000, amount=Decimal(amount),
        raw_payload_hash=f"hash-{identity}-{amount}",
    )


@pytest.mark.parametrize(
    ("kind", "component"),
    [("REALIZED_PNL", "TRADE_REALIZED_PNL"), ("COMMISSION", "COMMISSION"), ("FUNDING_FEE", "FUNDING")],
)
def test_futures_economics_keep_original_sign_once_in_house(kind, component):
    event = ledger.futures_income_journal_event(_income(kind, "-0.123456789012345678"))
    assert event.event_type == component
    assert event.amount == Decimal("-0.123456789012345678")
    assert event.idempotency_key == "venue:event-1"
    assert event.postings == (
        ledger.Posting("HOUSE", "HOUSE/UNATTRIBUTED", component, Decimal("-0.123456789012345678"), "USDT", "USDT"),
    )
    assert sum(p.amount for p in event.postings) == event.amount


def test_unapproved_income_is_explicit_unattributed_not_trading_pnl():
    event = ledger.futures_income_journal_event(_income("INSURANCE_CLEAR", "2"))
    assert event.event_type == "UNATTRIBUTED"
    assert event.postings[0].component == "UNATTRIBUTED"
    assert ledger.futures_realized_total([event]) == Decimal("0")


def test_known_futures_transfer_is_capital_movement_not_trading_pnl():
    event = ledger.futures_income_journal_event(_income("TRANSFER", "3"))
    assert event.event_type == "POOL_TRANSFER"
    assert event.postings[0].component == "POOL_TRANSFER"
    assert event.postings[0].account_key == "HOUSE/RESERVE"
    assert ledger.futures_realized_total([event]) == Decimal("0")


def test_internal_transfer_direction_is_explicit_for_each_pool():
    inbound = type("Cash", (), {
        "venue_identity": "transfer-1", "event_type": "POOL_TRANSFER",
        "asset": "USDT", "amount": Decimal("5"), "event_time_ms": 1,
        "raw_payload_hash": "hash", "transfer_type": "MAIN_UMFUTURE",
    })()
    assert ledger.cashflow_journal_event(inbound, pool_kind="FUTURES").amount == Decimal("5")
    assert ledger.cashflow_journal_event(inbound, pool_kind="SPOT").amount == Decimal("-5")


def test_unsettled_cash_movement_cannot_enter_journal():
    pending = type("Cash", (), {
        "venue_identity": "pending", "event_type": "DEPOSIT",
        "asset": "USDT", "amount": Decimal("5"), "event_time_ms": 1,
        "raw_payload_hash": "hash", "transfer_type": None,
        "is_settled": False,
    })()
    with pytest.raises(ValueError, match="settled"):
        ledger.cashflow_journal_event(pending, pool_kind="SPOT")


def test_repository_reuses_revision_012_protected_append_function():
    class Cursor:
        def __init__(self, connection):
            self.connection = connection
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def execute(self, sql, params): self.connection.call = (" ".join(sql.split()), params)
        def fetchone(self): return ("journal-id",)
    class Connection:
        def __init__(self): self.call = None
        def cursor(self): return Cursor(self)
        def __enter__(self): return self
        def __exit__(self, *_): return False

    connection = Connection()
    repo = repository.AccountingRepository(connection, revision="task-2.2")
    event = ledger.futures_income_journal_event(_income("COMMISSION", "-0.25"))
    result = repo.append_journal_event(
        epoch_id="epoch-id", source_event_id=17, event=event,
    )
    sql, params = connection.call
    assert "public.append_accounting_journal_event" in sql
    assert result == "journal-id"
    assert params[:7] == (
        "epoch-id", 17, "COMMISSION", "USDT", "USDT",
        Decimal("-0.25"), "venue:event-1",
    )


def test_spot_outbound_transfer_reaches_protected_append_as_exact_debit():
    class Cursor:
        def __init__(self, connection): self.connection = connection
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def execute(self, sql, params):
            self.connection.call = (" ".join(sql.split()), params)
        def fetchone(self): return ("transfer-journal-id",)
    class Connection:
        def __init__(self): self.call = None
        def cursor(self): return Cursor(self)
        def __enter__(self): return self
        def __exit__(self, *_): return False

    source = type("Cash", (), {
        "venue_identity": "main-to-futures-5", "event_type": "POOL_TRANSFER",
        "asset": "USDT", "amount": Decimal("-5"), "event_time_ms": 1,
        "raw_payload_hash": "unsigned-binance-row-hash",
        "transfer_type": "MAIN_UMFUTURE", "is_settled": True,
    })()
    event = ledger.cashflow_journal_event(source, pool_kind="SPOT")
    assert event.amount == Decimal("-5")
    connection = Connection()
    result = repository.AccountingRepository(
        connection, revision="task-2.2",
    ).append_journal_event(
        epoch_id="spot-epoch", source_event_id=29, event=event,
    )
    sql, params = connection.call
    assert "public.append_accounting_journal_event" in sql
    assert params[:7] == (
        "spot-epoch", 29, "POOL_TRANSFER", "USDT", "USDT",
        Decimal("-5"), "venue:main-to-futures-5",
    )
    assert result == "transfer-journal-id"


def test_futures_projection_exactly_once_and_conflicting_identity_rejected():
    source = _income("COMMISSION", "-1", "same")
    projection = ledger.LedgerProjection()
    event = ledger.futures_income_journal_event(source)
    assert projection.apply(event) is True
    assert projection.apply(event) is False
    assert projection.balance("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "USDT", "USDT") == Decimal("-1")
    conflict = ledger.futures_income_journal_event(replace(source, amount=Decimal("-2"), raw_payload_hash="other"))
    with pytest.raises(ledger.IdentityConflict):
        projection.apply(conflict)


def test_canonical_decimal_text_ignores_scale_without_losing_value_or_sign():
    compact = ledger.futures_income_journal_event(
        _income("COMMISSION", "-0.01600531", "scaled")
    )
    database_scaled = replace(
        compact,
        amount=Decimal("-0.016005310000000000"),
        postings=(replace(
            compact.postings[0], amount=Decimal("-0.016005310000000000")
        ),),
    )

    assert compact.canonical_bytes() == database_scaled.canonical_bytes()

    incremental = ledger.LedgerProjection()
    incremental.apply(compact)
    rebuilt = ledger.LedgerProjection()
    rebuilt.apply(database_scaled)
    assert incremental.canonical_bytes() == rebuilt.canonical_bytes()

    assert ledger._decimal_text(Decimal("123456789012345678.000000000000000001")) == (
        "123456789012345678.000000000000000001"
    )
    assert ledger._decimal_text(Decimal("-1.2300")) == "-1.23"
    assert ledger._decimal_text(Decimal("0E-18")) == "0"
    assert ledger._decimal_text(Decimal("-0E-18")) == "0"


def test_futures_wallet_and_margin_conservation_threshold():
    result = reconciliation.reconcile_futures(
        baseline_wallet=Decimal("100"),
        journal_events=[
            ledger.futures_income_journal_event(_income("REALIZED_PNL", "2.0004", "a")),
            ledger.futures_income_journal_event(_income("COMMISSION", "-0.1004", "b")),
            ledger.cash_movement_journal_event(
                identity="deposit-1", event_type="DEPOSIT", asset="USDT",
                amount=Decimal("5"), event_time_ms=1_500,
            ),
        ],
        observed_wallet=Decimal("106.9005"),
        unrealized_pnl=Decimal("-1.25"),
        observed_margin_balance=Decimal("105.6505"),
    )
    assert result.expected_wallet == Decimal("106.9000")
    assert result.expected_margin_balance == Decimal("105.6500")
    assert result.wallet_difference == Decimal("0.0005")
    assert result.blocked is False

    broken = reconciliation.reconcile_futures(
        baseline_wallet=Decimal("100"), journal_events=[],
        observed_wallet=Decimal("100.001"), unrealized_pnl=Decimal("0"),
        observed_margin_balance=Decimal("100.001"),
    )
    assert broken.blocked is True
    assert broken.status == "BROKEN"


def test_opening_allocation_establishes_ledger_but_is_not_post_baseline_movement():
    opening = ledger.JournalEvent(
        idempotency_key="reset-opening", event_type="OPENING_ALLOCATION",
        currency="USDT", asset="USDT", amount=Decimal("100"), event_time_ms=1,
        postings=(ledger.Posting(
            "HOUSE", "HOUSE/UNATTRIBUTED", "OPENING_ALLOCATION",
            Decimal("100"), "USDT", "USDT",
        ),),
    )
    pnl = ledger.futures_income_journal_event(
        _income("REALIZED_PNL", "5", "after-reset")
    )
    rebuilt = ledger.rebuild_projection((opening, pnl))
    incremental = ledger.LedgerProjection()
    incremental.apply(opening)
    incremental.apply(pnl)
    assert incremental.canonical_bytes() == rebuilt.canonical_bytes()
    assert rebuilt.balance(
        "HOUSE", "HOUSE/UNATTRIBUTED", "OPENING_ALLOCATION", "USDT", "USDT",
    ) == Decimal("100")
    result = reconciliation.reconcile_futures(
        baseline_wallet=Decimal("100"), journal_events=(opening, pnl),
        observed_wallet=Decimal("105"), unrealized_pnl=Decimal("0"),
        observed_margin_balance=Decimal("105"),
    )
    assert result.expected_wallet == Decimal("105")
    assert result.status == "HEALTHY"


def test_futures_wallet_does_not_net_non_usdt_asset_movement():
    bnb = ledger.cash_movement_journal_event(
        identity="bnb-deposit", event_type="DEPOSIT", asset="BNB",
        amount=Decimal("2"), event_time_ms=1,
    )
    result = reconciliation.reconcile_futures(
        baseline_wallet=Decimal("100"), journal_events=[bnb],
        observed_wallet=Decimal("100"), unrealized_pnl=Decimal("0"),
        observed_margin_balance=Decimal("100"),
    )
    assert result.blocked is False
    assert result.expected_wallet == Decimal("100")


def test_non_usdt_commission_reconciles_native_and_usdt_unattributed_moves_wallet():
    bnb_fee = ledger.futures_income_journal_event(
        replace(_income("COMMISSION", "-0.01", "bnb-fee"), asset="BNB")
    )
    unknown = ledger.futures_income_journal_event(
        _income("INSURANCE_CLEAR", "2", "unknown")
    )
    result = reconciliation.reconcile_futures(
        baseline_wallet=Decimal("100"), journal_events=[bnb_fee, unknown],
        observed_wallet=Decimal("102"), unrealized_pnl=Decimal("0"),
        observed_margin_balance=Decimal("102"),
        opening_assets={"BNB": Decimal("1")},
        observed_assets={"BNB": Decimal("0.99")},
    )
    assert ledger.futures_realized_total([bnb_fee, unknown]) == Decimal("0")
    assert result.expected_wallet == Decimal("102")
    assert result.asset_differences == {"BNB": Decimal("0.00")}
    assert result.blocked is False
