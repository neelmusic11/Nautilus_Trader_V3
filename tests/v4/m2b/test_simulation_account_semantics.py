from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import yaml
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Currency, Price, Quantity

from ntv4.validation.adapters.synthetic import SyntheticValidationAdapter
from ntv4.validation.adapters.s11_ns4dca import S11Ns4dcaAdapter
from ntv4.validation.simulation import DeterministicSimulationRunner


REPO = Path(__file__).resolve().parents[3]
STRATEGY_ROOT = Path("/home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-observer")


def _spot_pair() -> CurrencyPair:
    return CurrencyPair(
        instrument_id=InstrumentId(Symbol("ALPHAEUR"), Venue("XEUR")),
        raw_symbol=Symbol("ALPHA-EUR"),
        base_currency=Currency.from_str("ALPHA"),
        quote_currency=Currency.from_str("EUR"),
        price_precision=2,
        size_precision=3,
        price_increment=Price.from_str("0.01"),
        size_increment=Quantity.from_str("0.001"),
        lot_size=None,
        max_quantity=None,
        min_quantity=Quantity.from_str("0.001"),
        max_notional=None,
        min_notional=None,
        max_price=None,
        min_price=None,
        margin_init=Decimal("0"),
        margin_maint=Decimal("0"),
        maker_fee=Decimal("0"),
        taker_fee=Decimal("0"),
        ts_event=0,
        ts_init=0,
    )


def _s11_adapter() -> S11Ns4dcaAdapter:
    lock = yaml.safe_load((REPO / "config/v4/fleet.lock.yaml").read_text())
    target = lock["validation_targets"]["s11_ns4dca"]
    source_files = {
        record["path"]: (STRATEGY_ROOT / record["path"]).read_bytes()
        for record in target["component_files"].values()
    }
    return S11Ns4dcaAdapter.from_source_files(target, source_files)


def _s11_spot_pair() -> CurrencyPair:
    return CurrencyPair(
        instrument_id=InstrumentId(Symbol("BTCUSDT"), Venue("BINANCE")),
        raw_symbol=Symbol("BTCUSDT"),
        base_currency=Currency.from_str("BTC"),
        quote_currency=Currency.from_str("USDT"),
        price_precision=2,
        size_precision=6,
        price_increment=Price.from_str("0.01"),
        size_increment=Quantity.from_str("0.000001"),
        lot_size=None,
        max_quantity=None,
        min_quantity=Quantity.from_str("0.000001"),
        max_notional=None,
        min_notional=None,
        max_price=None,
        min_price=None,
        margin_init=Decimal("0"),
        margin_maint=Decimal("0"),
        maker_fee=Decimal("0.001"),
        taker_fee=Decimal("0.001"),
        ts_event=0,
        ts_init=0,
    )


def test_spot_cash_uses_native_multi_currency_without_losing_quote_authority() -> None:
    adapter = SyntheticValidationAdapter()
    runner = DeterministicSimulationRunner(
        adapter.simulation_requirements(), adapter.data_requirements()
    )

    settings = runner.settings_document
    assert settings["simulation_requirements"]["account"]["base_currency"] == "EUR"
    assert settings["native_account_configuration"] == {
        "account_type": "CASH",
        "allow_cash_borrowing": False,
        "base_currency": None,
        "default_leverage": "1",
        "frozen_account": False,
        "market_type": "spot",
        "oms_type": "NETTING",
        "starting_balance": "10000.00 EUR",
        "starting_balance_currency": "EUR",
    }

    runner.add_instrument(_spot_pair())
    native_client = next(iter(runner.engine.kernel.exec_engine._clients.values()))
    assert native_client.base_currency is None
    runner.dispose()


def test_s11_runner_records_exact_account_engine_fee_fill_and_latency_authority() -> (
    None
):
    adapter = _s11_adapter()
    runner = DeterministicSimulationRunner(
        adapter.simulation_requirements(), adapter.data_requirements()
    )

    settings = runner.settings_document
    requirements = settings["simulation_requirements"]
    assert requirements["account"] == {
        "account_type": "CASH",
        "allow_cash_borrowing": False,
        "base_currency": "USDT",
        "frozen_account": False,
        "leverage": "1",
        "oms_type": "NETTING",
        "starting_balance": "400",
        "venue": "BINANCE",
    }
    assert requirements["engine"] == {
        "adaptive_high_low_ordering": False,
        "bar_execution": True,
        "honor_reduce_only": True,
        "internal_message_queue": True,
        "liquidity_consumption": False,
        "queue_position": False,
        "routing": False,
        "trade_execution": False,
        "use_position_ids": True,
        "use_random_ids": False,
    }
    assert requirements["fill_model"] == {
        "price_protection": False,
        "probability_fill_on_limit": "1",
        "probability_slippage": "0",
        "random_seed": 0,
        "use_market_order_acks": False,
    }
    assert requirements["fee_model"] == {
        "maker_fee": "0.001",
        "model_id": "maker_taker",
        "taker_fee": "0.001",
    }
    assert requirements["latency"] == {
        "base_ns": "0",
        "cancel_ns": "0",
        "insert_ns": "0",
        "update_ns": "0",
    }
    assert settings["native_account_configuration"] == {
        "account_type": "CASH",
        "allow_cash_borrowing": False,
        "base_currency": None,
        "default_leverage": "1",
        "frozen_account": False,
        "market_type": "spot",
        "oms_type": "NETTING",
        "starting_balance": "400.00000000 USDT",
        "starting_balance_currency": "USDT",
    }

    runner.add_instrument(_s11_spot_pair())
    native_client = next(iter(runner.engine.kernel.exec_engine._clients.values()))
    assert native_client.base_currency is None
    assert native_client.account_type.name == "CASH"
    assert native_client.oms_type.name == "NETTING"
    runner.dispose()
