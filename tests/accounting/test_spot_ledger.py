from __future__ import annotations

import importlib.util
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest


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


def _trade(
    identity, *, buyer, qty, quote, fee="0", fee_asset="USDT", price="1",
    fee_quote_value=None, symbol="BTCUSDT", base_asset="BTC",
    quote_asset="USDT", quote_usdt_value=None,
):
    return SimpleNamespace(
        venue_identity=identity, raw_payload_hash=f"hash-{identity}",
        symbol=symbol, base_asset=base_asset, quote_asset=quote_asset,
        is_buyer=buyer, quantity=Decimal(qty), quote_quantity=Decimal(quote),
        price=Decimal(price), commission=Decimal(fee), commission_asset=fee_asset,
        quote_usdt_value=(
            Decimal(quote_usdt_value) if quote_usdt_value is not None else None
        ),
        quote_valuation_time_ms=(1_000 if quote_usdt_value is not None else None),
        quote_valuation_hash=("quote-valuation-hash" if quote_usdt_value is not None else None),
        commission_quote_value=(
            Decimal(fee_quote_value) if fee_quote_value is not None else None
        ),
        commission_valuation_time_ms=(1_000 if fee_quote_value is not None else None),
        commission_valuation_hash=("valuation-hash" if fee_quote_value is not None else None),
        event_time_ms=1_000, trade_id=identity,
    )


def test_spot_weighted_average_basis_cash_inventory_and_native_fee():
    projection = ledger.SpotProjection()
    projection.apply_trade(_trade("buy-1", buyer=True, qty="2", quote="20", fee="0.1", fee_asset="BTC", price="10"))
    projection.apply_trade(_trade("buy-2", buyer=True, qty="1", quote="20", fee="1", fee_asset="USDT", price="20"))

    assert projection.usdt_cash_change == Decimal("-41")
    assert projection.asset_quantity("BTC") == Decimal("2.9")
    assert projection.cost_quantity("BTC") == Decimal("2.9")
    assert projection.cost_basis("BTC") == Decimal("41")

    projection.apply_trade(_trade("sell-1", buyer=False, qty="1.45", quote="21.75", fee="0.25", fee_asset="USDT", price="15"))
    assert projection.asset_quantity("BTC") == Decimal("1.45")
    assert projection.usdt_cash_change == Decimal("-19.50")
    assert projection.realized_pnl == Decimal("1.00")
    assert projection.cost_basis("BTC") == Decimal("20.5")


def test_spot_base_and_third_asset_fees_are_native_inventory_economics():
    base_fee = ledger.SpotProjection()
    base_fee.apply_trade(_trade(
        "base-buy", buyer=True, qty="2", quote="20", fee="0.1",
        fee_asset="BTC", price="10",
    ))
    base_fee.apply_trade(_trade(
        "base-sell", buyer=False, qty="1", quote="15", fee="0.1",
        fee_asset="BTC", price="15",
    ))
    assert base_fee.asset_quantity("BTC") == Decimal("0.8")
    assert base_fee.cost_basis("BTC") == Decimal("8.42105263157894736842105263")
    assert base_fee.realized_pnl == Decimal("3.42105263157894736842105263")

    third_fee = ledger.SpotProjection(
        opening_assets={"BNB": Decimal("1")},
        opening_costs={"BNB": Decimal("4")},
    )
    before = third_fee.canonical_bytes()
    with pytest.raises(ValueError, match="valuation evidence"):
        third_fee.apply_trade(_trade(
            "third", buyer=True, qty="1", quote="10", fee="0.25",
            fee_asset="BNB", price="10",
        ))
    assert third_fee.asset_quantity("BNB") == Decimal("1")
    assert third_fee.cost_basis("BNB") == Decimal("4")
    assert third_fee.canonical_bytes() == before


def test_external_manual_spot_trade_is_not_filtered_by_core_fills():
    trades = [
        _trade("core-correlated", buyer=True, qty="1", quote="10"),
        _trade("manual-external", buyer=False, qty="0.5", quote="6"),
    ]
    projection = ledger.rebuild_spot_projection(trades)
    assert projection.applied_identities == ("core-correlated", "manual-external")
    assert projection.asset_quantity("BTC") == Decimal("0.5")
    assert projection.realized_pnl == Decimal("1")


def test_spot_projection_rebuild_equals_incremental_decimal_for_decimal():
    trades = [
        _trade("a", buyer=True, qty="1.00000001", quote="10.000000001", fee="0.00000001", fee_asset="BTC"),
        _trade("b", buyer=False, qty="0.5", quote="6.123456789", fee="0.000000001", fee_asset="USDT"),
    ]
    incremental = ledger.SpotProjection()
    for trade in trades:
        incremental.apply_trade(trade)
    rebuilt = ledger.rebuild_spot_projection(reversed(trades))
    assert rebuilt.canonical_bytes() == incremental.canonical_bytes()


def test_same_millisecond_spot_trades_order_by_numeric_trade_id():
    buy = _trade(
        "binance_spot_trade:acct:BTCUSDT:9",
        buyer=True, qty="1", quote="10", price="10",
    )
    sell = _trade(
        "binance_spot_trade:acct:BTCUSDT:10",
        buyer=False, qty="1", quote="12", price="12",
    )
    buy.trade_id = "9"
    sell.trade_id = "10"

    rebuilt = ledger.rebuild_spot_projection((sell, buy))

    assert rebuilt.applied_identities == (
        "binance_spot_trade:acct:BTCUSDT:9",
        "binance_spot_trade:acct:BTCUSDT:10",
    )
    assert rebuilt.asset_quantity("BTC") == 0
    assert rebuilt.realized_pnl == Decimal("2")


def test_same_millisecond_same_trade_id_is_canonical_across_symbols():
    acquire_btc = _trade(
        "binance_spot_trade:acct:BTCUSDT:9",
        buyer=True, qty="1", quote="10", price="10",
        symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT",
    )
    acquire_eth = _trade(
        "binance_spot_trade:acct:ETHBTC:9",
        buyer=True, qty="1", quote="1", price="1",
        symbol="ETHBTC", base_asset="ETH", quote_asset="BTC",
        quote_usdt_value="10",
    )
    acquire_btc.trade_id = acquire_eth.trade_id = "9"

    forward = ledger.rebuild_spot_projection((acquire_btc, acquire_eth))
    reverse = ledger.rebuild_spot_projection((acquire_eth, acquire_btc))

    assert reverse.canonical_bytes() == forward.canonical_bytes()
    assert reverse.applied_identities == forward.applied_identities == (
        "binance_spot_trade:acct:BTCUSDT:9",
        "binance_spot_trade:acct:ETHBTC:9",
    )
    assert reverse.asset_quantity("BTC") == 0
    assert reverse.asset_quantity("ETH") == 1


def test_spot_trade_postings_conserve_usdt_inventory_and_fee_assets():
    events = ledger.spot_trade_journal_events(
        _trade("buy", buyer=True, qty="2", quote="20", fee="0.1", fee_asset="BTC")
    )
    domains = {(event.currency, event.asset, event.amount) for event in events}
    assert ("USDT", "USDT", Decimal("-20")) in domains
    assert ("USDT", "BTC", Decimal("2")) in domains
    assert ("USDT", "BTC", Decimal("-0.1")) in domains
    assert all(sum(post.amount for post in event.postings) == event.amount for event in events)


def test_spot_reconciliation_usdt_tolerance_and_exact_native_asset_match():
    healthy = reconciliation.reconcile_spot(
        opening_usdt=Decimal("100"), opening_assets={"BTC": Decimal("1")},
        projection=ledger.rebuild_spot_projection([
            _trade("buy", buyer=True, qty="0.5", quote="10", fee="0.001", fee_asset="BTC"),
        ]),
        observed_usdt=Decimal("90.0009"),
        observed_assets={"BTC": Decimal("1.499")},
    )
    assert healthy.blocked is False
    assert healthy.asset_differences == {"BTC": Decimal("0.000")}

    asset_broken = reconciliation.reconcile_spot(
        opening_usdt=Decimal("100"), opening_assets={"BTC": Decimal("1")},
        projection=ledger.SpotProjection(), observed_usdt=Decimal("100"),
        observed_assets={"BTC": Decimal("1.00000001")},
    )
    assert asset_broken.blocked is True
    assert asset_broken.status == "BROKEN"


def test_seeded_spot_opening_inventory_reconciles_once_not_twice():
    projection = ledger.SpotProjection(
        opening_assets={"BTC": Decimal("1")},
        opening_costs={"BTC": Decimal("10")},
    )
    projection.apply_trade(_trade(
        "sell", buyer=False, qty="0.5", quote="6", fee="0",
        fee_asset="USDT", price="12",
    ))
    result = reconciliation.reconcile_spot(
        opening_usdt=Decimal("100"), opening_assets={"BTC": Decimal("1")},
        projection=projection, observed_usdt=Decimal("106"),
        observed_assets={"BTC": Decimal("0.5")},
    )
    assert result.blocked is False
    assert result.asset_differences == {"BTC": Decimal("0.0")}


def test_spot_reconciliation_includes_explicit_cash_and_native_asset_movements():
    projection = ledger.SpotProjection()
    deposit = SimpleNamespace(
        venue_identity="deposit", event_type="DEPOSIT", asset="USDT",
        amount=Decimal("5"), event_time_ms=1, raw_payload_hash="deposit-hash",
        transfer_type=None, is_settled=True,
    )
    withdrawal = SimpleNamespace(
        venue_identity="withdraw", event_type="WITHDRAWAL", asset="BTC",
        amount=Decimal("-0.1"), event_time_ms=2, raw_payload_hash="withdraw-hash",
        transfer_type=None, is_settled=True,
    )
    transfer = SimpleNamespace(
        venue_identity="transfer", event_type="POOL_TRANSFER", asset="USDT",
        amount=Decimal("3"), event_time_ms=3, raw_payload_hash="transfer-hash",
        transfer_type="MAIN_UMFUTURE", is_settled=True,
    )
    for movement in (deposit, withdrawal, transfer):
        projection.apply_cashflow(movement, pool_kind="SPOT")
    result = reconciliation.reconcile_spot(
        opening_usdt=Decimal("100"), opening_assets={"BTC": Decimal("1")},
        projection=projection, observed_usdt=Decimal("102"),
        observed_assets={"BTC": Decimal("0.9")},
    )
    assert result.blocked is False


def test_native_transfer_in_has_unknown_basis_and_blocks_sale_until_evidenced():
    projection = ledger.SpotProjection()
    projection.apply_cashflow(SimpleNamespace(
        venue_identity="native-in", event_type="DEPOSIT", asset="BTC",
        amount=Decimal("1"), event_time_ms=1, raw_payload_hash="native-in",
        transfer_type=None, is_settled=True,
    ))
    event = ledger.cashflow_journal_event(SimpleNamespace(
        venue_identity="native-in", event_type="DEPOSIT", asset="BTC",
        amount=Decimal("1"), event_time_ms=1, raw_payload_hash="native-in",
        transfer_type=None, is_settled=True,
    ), pool_kind="SPOT")
    assert event.postings[0].account_key == "HOUSE/UNALLOCATED_ASSETS"
    with pytest.raises(ValueError, match="basis evidence"):
        projection.apply_trade(_trade(
            "sale", buyer=False, qty="0.5", quote="6", fee_asset="USDT",
        ))


def test_third_asset_fee_consumes_quantity_and_proportional_basis_explicitly():
    projection = ledger.SpotProjection(
        opening_assets={"BNB": Decimal("2")},
        opening_costs={"BNB": Decimal("20")},
    )
    projection.apply_trade(_trade(
        "fee", buyer=True, qty="1", quote="10", fee="0.25",
        fee_asset="BNB", price="10", fee_quote_value="3.00",
    ))
    assert projection.asset_quantity("BNB") == Decimal("1.75")
    assert projection.cost_basis("BNB") == Decimal("17.50")
    assert projection.native_fee_cost_basis == {"BNB": Decimal("2.50")}
    assert projection.native_fee_quote_value == {"BNB": Decimal("3.00")}
    assert projection.native_fee_disposal_pnl == Decimal("0.50")
    assert projection.realized_pnl == Decimal("-2.50")
    assert projection.cost_basis("BTC") == Decimal("10")
    projection.apply_trade(_trade(
        "sell-after-fee", buyer=False, qty="1", quote="20",
        fee_asset="USDT", price="20",
    ))
    assert projection.realized_pnl == Decimal("7.50")
    events = ledger.spot_trade_journal_events(_trade(
        "fee-events", buyer=True, qty="1", quote="10", fee="0.25",
        fee_asset="BNB", fee_quote_value="3.00",
    ), fee_disposal_pnl=Decimal("0.50"))
    assert {event.idempotency_key.rsplit(":", 1)[-1] for event in events} >= {
        "fee", "fee_value", "fee_disposal",
    }
    assert sum(
        event.amount for event in events
        if event.event_type in {"COMMISSION", "REALIZED_PNL"}
        and event.asset == "USDT"
    ) == Decimal("-2.50")


def test_non_usdt_quote_requires_exact_valuation_before_usdt_projection_or_journal():
    unresolved = _trade(
        "eth-btc-missing", buyer=True, qty="1", quote="0.01",
        symbol="ETHBTC", base_asset="ETH", quote_asset="BTC",
    )
    projection = ledger.SpotProjection()
    assert projection.apply_trade(unresolved) is True
    assert projection.unresolved_identities == ("eth-btc-missing",)
    assert projection.usdt_cash_change == Decimal("0")
    assert projection.asset_quantity("ETH") == Decimal("0")
    assert ledger.spot_trade_journal_events(unresolved) == ()

    valued = _trade(
        "eth-btc-valued", buyer=True, qty="1", quote="0.01",
        symbol="ETHBTC", base_asset="ETH", quote_asset="BTC",
        quote_usdt_value="600",
    )
    valued_projection = ledger.SpotProjection(
        opening_assets={"BTC": Decimal("0.01")},
        opening_costs={"BTC": Decimal("590")},
    )
    assert valued_projection.apply_trade(valued) is True
    assert valued_projection.unresolved_identities == ()
    assert valued_projection.usdt_cash_change == Decimal("0")
    assert valued_projection.asset_quantity("BTC") == Decimal("0")
    assert valued_projection.asset_quantity("ETH") == Decimal("1")
    assert valued_projection.cost_basis("ETH") == Decimal("600")
    assert valued_projection.realized_pnl == Decimal("10")
    events = ledger.spot_trade_journal_events(
        valued, quote_disposal_pnl=Decimal("10"),
    )
    assert {event.currency for event in events} == {"USDT"}
    assert any(
        event.asset == "USDT" and event.amount == Decimal("-600")
        for event in events
    )
    assert any(
        event.idempotency_key.endswith(":quote_disposal")
        and event.event_type == "REALIZED_PNL"
        and event.amount == Decimal("10")
        for event in events
    )
